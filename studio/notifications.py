"""Persist AppCapture notifications before passing them to the existing LogoGen bot."""
import hmac
import logging
import re
import secrets
import time

from . import fusion, workflow as flow
from .common import read

LOGGER = logging.getLogger(__name__)
RETRY_DELAYS = (20, 60, 180)
JOB_ID = re.compile(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}\Z")
EVENT_ID = re.compile(r"[1-9][0-9]{0,18}\Z")
STAGE_NAME = {
    "queue": "排队",
    "analysis": "分析",
    "resources": "准备资源",
    "build": "构建",
    "device": "启动应用",
    "capture": "采集",
    "review": "审核",
    "delivery": "交付",
}
RECOVERY_GUIDANCE = {
    "plan": "可重新生成并校验截图方案。",
    "network": "请核对上游服务连接后重试。",
    "device": "请核对设备状态后重试。",
    "page": "可在工作站查看已采集截图和完整日志。",
    "build_timeout": "请在工作站核对本地 SDK 和构建日志。",
    "interrupted": "可在工作站查看已保存的生产结果。",
    "terms": "请先在模拟器核对并处理应用的首启条款，然后在本卡授权继续采集。",
    "permission": "请核对设备上的系统权限提示，处理后继续采集。",
}
MAX_CARD_DETAIL = 500
MAX_REASON = 380
DELIVERY_RETRY_NOTE = "素材包已归档，LogoGen 入库待重试"
ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
OUTBOUND_URL = re.compile(r"""(?:[a-z][a-z0-9+.-]*://|www\.)[^\s<>"'`，；。！？]+""", re.IGNORECASE)
LOCAL_PATH = re.compile(
    r"""(?<![\w/])["'`]?(?:(?:\\\\\?\\)?[a-z]:[\\/]|\\\\|/(?!\s)|\.{1,2}[\\/])"""
    r"""[^\r\n<>"'`|,，；。！？;:]+["'`]?"""
    r"""|(?<![\w/])(?:[\w.-]+[\\/])+[\w.-]+\.[a-z0-9]{1,12}\b""",
    re.IGNORECASE,
)
CREDENTIAL = re.compile(
    r"""(\b(?:authorization|(?:x[-_])?api[-_ ]?key|private[-_ ]?key|"""
    r"""(?:(?:app|tenant|user)[-_ ]?)?(?:(?:access|refresh|device|api)[-_ ]?)?token|"""
    r"""(?:client[-_ ]?|app[-_ ]?)?secret|password|credential)["']?\s*[:=：]\s*|\bbearer\s+)"""
    r"""(?:bearer\s+|basic\s+)?(?:"[^"]*"|'[^']*'|[^\s,，；;。}\]]+)""",
    re.IGNORECASE,
)
OPAQUE_CREDENTIAL = re.compile(
    r"\b(?:sk-[a-zA-Z0-9_-]{12,}|gh[pousr]_[a-zA-Z0-9_]{16,}|AIza[a-zA-Z0-9_-]{16,}"
    r"|eyJ[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+)\b"
)
BUILD_REASON = re.compile(
    r"\b(?:error:|could not\b|a problem occurred\b|cannot\b|failed to\b)",
    re.IGNORECASE,
)
BUILD_TASK = re.compile(r"\bexecution failed for task\b", re.IGNORECASE)


def init():
    with flow.db() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS feishu_start (id INTEGER PRIMARY KEY, event_seq INTEGER NOT NULL)")
        conn.execute("""INSERT OR IGNORE INTO feishu_start
                     SELECT 1, COALESCE(MAX(seq), 0) FROM job_events""")
        conn.execute("""CREATE TABLE IF NOT EXISTS feishu_notice (
                     event_seq INTEGER PRIMARY KEY, job TEXT NOT NULL, token TEXT NOT NULL DEFAULT '',
                     status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
                     next_at REAL NOT NULL DEFAULT 0, decision TEXT NOT NULL DEFAULT '')""")
        conn.execute("CREATE INDEX IF NOT EXISTS feishu_notice_job ON feishu_notice(job,event_seq)")


def _candidate():
    with flow.db() as conn:
        return conn.execute("""SELECT e.seq,e.job,e.state,e.stage,e.message,j.name,j.project
            FROM jobs j JOIN job_events e
                ON e.seq=(SELECT seq FROM job_events WHERE job=j.id ORDER BY seq DESC LIMIT 1)
            LEFT JOIN feishu_notice n ON n.event_seq=e.seq
            WHERE e.seq>(SELECT event_seq FROM feishu_start WHERE id=1)
              AND (n.event_seq IS NULL OR (n.status='pending' AND n.next_at<=?))
              AND (e.state IN ('review','failed','attention')
                OR (e.state='delivered' AND e.message NOT LIKE '正在%'))
            ORDER BY e.seq LIMIT 1""", (time.time(),)).fetchone()


def _safe_reason(message, stage):
    if not isinstance(message, str):
        return ""
    lines = [line.strip() for line in ANSI_ESCAPE.sub("", message).splitlines() if line.strip()]
    if not lines:
        return ""
    headline = lines[0]
    if stage == "build" and "Flutter 构建失败" in headline:
        diagnostic = next((line for line in lines[1:] if BUILD_REASON.search(line) and not BUILD_TASK.search(line)), "")
        if not diagnostic:
            diagnostic = next((line for line in lines[1:] if BUILD_TASK.search(line)), "")
        if diagnostic:
            headline = f"{headline}。{diagnostic.lstrip('> ')}"
    headline = OUTBOUND_URL.sub("〔链接已隐藏〕", headline)
    headline = CREDENTIAL.sub(lambda match: f"{match[1]}〔凭据已隐藏〕", headline)
    headline = OPAQUE_CREDENTIAL.sub("〔凭据已隐藏〕", headline)
    headline = LOCAL_PATH.sub("〔路径已隐藏〕", headline)
    headline = " ".join(headline.split())
    if len(headline) > MAX_REASON:
        return headline[:MAX_REASON - 1] + "…"
    return headline


def _delivery_failure(event):
    receipt_file = flow.folder({"id": event["job"], "project": event["project"]}) / "platform_receipt.json"
    try:
        receipt = read(receipt_file)
        return receipt.get("message", "") if receipt.get("status") == "failed" else ""
    except (OSError, ValueError, AttributeError):
        return ""


def _detail(event):
    if event["stage"] == "review" and event["state"] == "attention":
        counts = re.fullmatch(r"已保留 (\d+) 张实拍，推荐 (\d+) 张，请核对标记画面、补拍或重新检查", event["message"] or "")
        if counts:
            return (f"已保留 {counts[1]} 张实拍，推荐 {counts[2]} 张。"
                    "请在工作站核对标记画面，或点击「复查并按需补拍」。")
    if event["state"] == "review":
        return "已完成截图采集，请在工作站核对并选择交付截图。"
    if event["state"] == "delivered":
        if event["message"] == DELIVERY_RETRY_NOTE:
            reason = _safe_reason(_delivery_failure(event), event["stage"])
            detail = "截图已本地归档。LogoGen 入库失败，可在工作站重试。"
            return f"{detail}\n最后错误 · {reason}" if reason else detail
        return {
            "LogoGen 目录有旧截图，等待确认替换": "截图已本地归档。LogoGen 有旧截图，请在工作站核对替换。",
            "LogoGen 已回读校验本批次素材": "LogoGen 已回读并校验本批次的截图。",
        }.get(event["message"], "已生成本地交付素材包。")
    recovery = flow.recovery_status(event["job"]) or {}
    reason = _safe_reason(event["message"] or recovery.get("message"), event["stage"])
    guidance = RECOVERY_GUIDANCE.get(recovery.get("category"), "完整日志见工作站。")
    return (f"最后错误 · {reason}\n{guidance}" if reason else guidance)[:MAX_CARD_DETAIL]


def send_pending():
    event = _candidate()
    if event is None:
        return False
    seq, job_id = event["seq"], event["job"]
    with flow.mutex, flow.db() as conn:
        if flow.latest_event(conn, job_id)["seq"] != seq:
            return True
        approval = flow.approval_retry_available(job_id, seq, conn=conn)
        conn.execute("INSERT OR IGNORE INTO feishu_notice(event_seq,job,token) VALUES (?,?,?)",
                     (seq, job_id, secrets.token_urlsafe(32) if approval else ""))
        notice = conn.execute("SELECT * FROM feishu_notice WHERE event_seq=?", (seq,)).fetchone()
    request = dict(operation="notify_capture", job_id=job_id, app=event["name"], event_id=str(seq),
                   state="approval" if approval else event["state"],
                   stage=STAGE_NAME.get(event["stage"], "任务"), detail=_detail(event))
    if approval:
        request["approval_token"] = notice["token"]
    try:
        status = fusion.owner_call(request, timeout=12)["status"]
        if status not in {"queued", "disabled"}:
            raise ValueError("未知飞书投递状态")
    except (ValueError, RuntimeError, OSError, KeyError):
        status = "pending"
    attempt = notice["attempts"] + 1
    retry_at = time.time() + 10 if status == "queued" else 0
    if status == "pending":
        if attempt > len(RETRY_DELAYS):
            status = "failed"
        else:
            retry_at = time.time() + RETRY_DELAYS[attempt - 1]
    with flow.db() as conn:
        conn.execute("UPDATE feishu_notice SET status=?,attempts=?,next_at=? WHERE event_seq=?",
                     (status, attempt, retry_at, seq))
    return True


def check_delivery():
    with flow.db() as conn:
        row = conn.execute("""SELECT n.event_seq,n.job FROM feishu_notice n
            WHERE n.status='queued' AND n.next_at<=?
              AND n.event_seq=(SELECT seq FROM job_events WHERE job=n.job ORDER BY seq DESC LIMIT 1)
            ORDER BY n.next_at LIMIT 1""", (time.time(),)).fetchone()
    if row is None:
        return False
    try:
        outcome = fusion.owner_call(dict(operation="capture_notice_status",
                                         job_id=row["job"],event_id=str(row["event_seq"])), timeout=12)["status"]
    except (ValueError, RuntimeError, OSError, KeyError):
        outcome = "queued"
    status = {"sent":"sent","failed":"failed","disabled":"disabled","missing":"failed"}.get(outcome,"queued")
    with flow.db() as conn:
        conn.execute("UPDATE feishu_notice SET status=?,next_at=? WHERE event_seq=?",
                     (status,time.time()+30 if status=="queued" else 0,row["event_seq"]))
    return True


def worker(stop):
    while not stop.is_set():
        try:
            if send_pending() or check_delivery():
                continue
        except Exception:
            LOGGER.exception("截图通知处理失败")
        stop.wait(3)


def latest(job_id):
    with flow.db() as conn:
        row = conn.execute("""SELECT event_seq,status,decision FROM feishu_notice
                          WHERE job=? ORDER BY event_seq DESC LIMIT 1""", (job_id,)).fetchone()
    return dict(row) if row else None


def decide(job_id, event_id, action, token):
    if (not JOB_ID.fullmatch(job_id) or not EVENT_ID.fullmatch(event_id)
            or action not in {"retry", "hold"} or not re.fullmatch(r"[A-Za-z0-9_-]{32,64}", token)):
        return "denied"
    seq = int(event_id)
    if seq > 2**63 - 1:
        return "denied"
    with flow.mutex, flow.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT token,decision FROM feishu_notice WHERE event_seq=? AND job=?",
                           (seq, job_id)).fetchone()
        if not row or not row["token"] or not hmac.compare_digest(token, row["token"]):
            return "denied"
        if row["decision"]:
            return "applied" if row["decision"] == action else "stale"
        if not flow.approval_retry_available(job_id, seq, conn=conn):
            return "stale"
        if action == "retry" and not flow.retry_from_approval(job_id, seq, conn=conn):
            return "stale"
        conn.execute("UPDATE feishu_notice SET decision=? WHERE event_seq=?", (action, seq))
    if action == "retry":
        flow.wake.set()
    return "applied"
