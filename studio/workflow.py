import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .build import (FLUTTER_BUILD_COMPATIBILITY, PROBE_SIGNATURE,
                    flutter_path, identify, produce, restore, source_info)
from . import agent, capture, preferences, recovery, scenes, quality, scene_context
from .analysis_evidence import save_failure_frame, source_link
from .capture import Device
from .common import DATA, ROOT, read, save, sha
from .models import DEFAULT_FLUTTER_VERSION, Recipe, feedback_target
from .source_patches import (FRAMEIT_DEFINE, HUEFIX_DEFINE, JOINPIX_DEFINE, JOVELLE_DEFINE, PAWPAL_DEFINE,
                             TICKMO_HOME, capture_source_patch, source_patch)
from .gallery import PickerError

mutex = threading.RLock()
wake = threading.Event()
build_lock = threading.Lock()
device_lock = threading.Lock()
logger = logging.getLogger(__name__)
REPAIR_LIMIT = 3
CAPTURE_EXECUTOR_VERSION = 13
MAX_RESTARTS = 2
PAGE_RETRY_RESERVATION_SECONDS = 10


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def db():
    with closing(sqlite3.connect(DATA / "studio.sqlite3", timeout=15)) as conn:
        conn.row_factory = sqlite3.Row
        with conn:
            yield conn


def init():
    DATA.mkdir(parents=True, exist_ok=True)
    for journal in (DATA / "recovery").glob("*.json"):
        try:
            restore(journal)
        except (ValueError,OSError) as exc:
            # A conflicted snapshot must not prevent independent apps from running.
            save(journal.with_suffix(".issue"),dict(message=str(exc)))
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, config TEXT NOT NULL)")
        c.execute("""CREATE TABLE IF NOT EXISTS jobs (
                  id TEXT PRIMARY KEY, project TEXT, name TEXT, state TEXT, note TEXT,
                  created TEXT, config TEXT, operation TEXT, serial TEXT)""")
        c.execute("CREATE INDEX IF NOT EXISTS queue ON jobs(state,created)")
        c.execute("""CREATE TABLE IF NOT EXISTS job_events (
                  seq INTEGER PRIMARY KEY, job TEXT NOT NULL, at TEXT NOT NULL,
                  stage TEXT NOT NULL, state TEXT NOT NULL, message TEXT NOT NULL)""")
        c.execute("CREATE INDEX IF NOT EXISTS event_job ON job_events(job,seq)")
        c.execute("""CREATE TABLE IF NOT EXISTS job_recovery (
                  job TEXT PRIMARY KEY, attempt INTEGER NOT NULL DEFAULT 0,
                  "limit" INTEGER NOT NULL DEFAULT 0, interruptions INTEGER NOT NULL DEFAULT 0,
                  category TEXT, stage TEXT, message TEXT, retry_at TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS job_retry_budget (
                  job TEXT NOT NULL, category TEXT NOT NULL, attempts INTEGER NOT NULL,
                  PRIMARY KEY (job, category))""")
        c.execute("""CREATE TRIGGER IF NOT EXISTS reset_job_retry_budget AFTER DELETE ON job_recovery
                  BEGIN DELETE FROM job_retry_budget WHERE job=OLD.job; END""")
        # Preserve the last known category on migration. Switching from device to
        # page and back must not create an unlimited sequence of free retries.
        c.execute("""INSERT OR IGNORE INTO job_retry_budget
                  SELECT job, category, attempt FROM job_recovery WHERE category IS NOT NULL AND attempt > 0""")
        agent.init(c)
        agent.interrupt(c)
        # Older builds delayed these jobs even when the API was available.
        # Keep their checkpoints, interruption count and other retry budgets.
        outdated = c.execute("""
            SELECT r.job, r.stage FROM job_recovery r JOIN jobs j ON j.id=r.job
            WHERE r.category='quota' AND j.state='waiting' AND j.operation='auto'
        """).fetchall()
        for row in outdated:
            c.execute("""UPDATE job_recovery SET category=NULL, attempt=0, "limit"=0,
                         message=NULL, retry_at=NULL WHERE job=?""", (row["job"],))
            record_event(c, row["job"], "queued", "已恢复排队，将从已保存的进度继续", row["stage"])
        for row in c.execute("SELECT id, project, config FROM jobs WHERE state IN ('running','cancelling')").fetchall():
            try:
                quality.recover_publish(folder(row), row["config"])
            except (KeyError, TypeError, ValueError, OSError):
                record_event(c, row["id"], "attention", "复核文件恢复未完成，请核对本批原图和备份", "review")
        for row in c.execute("SELECT id FROM jobs WHERE state='cancelling'").fetchall():
            _finish_cancellation(c, row["id"])
        interrupted = c.execute("""
            SELECT j.id, j.project, j.config, j.operation, r.interruptions
            FROM jobs j LEFT JOIN job_recovery r ON j.id=r.job WHERE j.state='running'
        """).fetchall()
        for row in interrupted:
            job_id = row["id"]
            stage = latest_event(c, job_id)["stage"]
            message = "上次运行中断，可继续执行"
            restart = (row["operation"] in {"auto", "visual:review", "visual:resume"} and row["interruptions"] is not None
                       and row["interruptions"] < MAX_RESTARTS)
            if (restart and json.loads(row["config"]).get("scene_policy")
                    and (stage == "review" or quality.needs_resume(folder(row)))):
                c.execute("UPDATE jobs SET operation='visual:resume' WHERE id=?", (job_id,))
            if row["interruptions"] is not None:
                c.execute("""UPDATE job_recovery SET interruptions=interruptions+1,
                             category='interrupted', stage=?, message=?, retry_at=NULL WHERE job=?""",
                          (stage, message, job_id))
            record_event(c, job_id, "queued" if restart else "attention",
                         "上次运行中断，已排队从校验通过的产物恢复" if restart else message, stage)


def inputs(p):
    config = dict(p)
    if p.get("fusion_id"):
        from .fusion import context
        platform=context(p["fusion_id"],p.get("source_override",""))
        config.update(platform=platform,source=platform["source"],sdk=p.get("sdk_override") or platform["sdk"],
                      doc_text=platform["document"].get("text",""))
        if not config.get("scene_mode"):
            from .fusion import image_routes
            config["image_route"]=image_routes()["active"] or {}
    source = Path(config["source"]).expanduser().resolve()
    config["source"] = str(source)
    if p["mode"] == "source":
        config.update(source_info(source))
        config["sdk"] = str(flutter_path(config.get("flutter_version", DEFAULT_FLUTTER_VERSION)).parent.parent)
        if p["adapter"]:
            path = Path(p["adapter"])
            if not path.is_file() or path.suffix.lower() != ".dart":
                raise ValueError("演示适配器必须是本地 .dart 文件")
            config["adapter_text"] = path.read_text(encoding="utf-8-sig")
    else:
        if not source.is_file() or source.suffix.lower() != ".apk":
            raise ValueError("请选择本地 APK 文件")
        identify(source)
        config["input_sha"] = sha(source)
    if p["document"]:
        doc = Path(p["document"])
        if not doc.is_file() or doc.suffix.lower() not in (".md",".txt"):
            raise ValueError("产品说明支持本地 Markdown 或 TXT")
        config["doc_text"] = doc.read_text(encoding="utf-8-sig")
        if config.get("platform"):
            config["platform"]["document"] = {"text": config["doc_text"], "source": "本地产品说明"}
    if config.get("platform"):
        document = config["platform"]["document"]
        document["sha256"] = hashlib.sha256(document.get("text", "").encode()).hexdigest()
    if p.get("demo"):
        directory = Path(p["demo"]).resolve()
        if not directory.is_dir():
            raise ValueError("演示素材需要本地目录")
        recipe=Recipe.model_validate(p["recipe"])
        gallery={a.label for a in [*recipe.startup_steps,*recipe.setup,*(s for t in recipe.targets for s in t.steps)] if a.kind=="pick_image"}
        media = {}
        for file in sorted(directory.iterdir()):
            if not file.is_file() or file.is_symlink() or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,100}",file.name):
                raise ValueError("素材请平铺在目录中，使用英文字母、数字、点、短横线或下划线命名")
            media[file.name] = sha(file)
        config["media"] = media
        if not gallery.issubset(media):raise ValueError("选图步骤引用了演示目录中不存在的文件")
        if media.keys()-gallery and p["mode"]=="apk" and not identify(source)["debug"]:
            raise ValueError("私有演示文件需要 Debug 包，系统相册选图可用于已有 APK")
        config["gallery"]=sorted(gallery)
    return config


def put_project(model, key=None):
    config = model.model_dump()
    inputs(config)
    key = key or uuid.uuid4().hex[:12]
    with db() as c:
        c.execute("INSERT OR REPLACE INTO projects VALUES (?,?)", (key,json.dumps(config)))
    return key


def enqueue(batch):
    keys = list(dict.fromkeys(batch.projects))
    if not keys:
        return []
    from .avd import device_targets

    targets = device_targets(batch.serials or [batch.serial])
    if batch.whitepack_batch or batch.whitepack_batch_id:
        from .fusion import catalog
        snapshot = catalog(fresh=True)
        if batch.whitepack_batch_id:
            scope = next((item for item in snapshot["batch_scopes"] if item["id"] == batch.whitepack_batch_id), None)
            if scope is None:
                raise ValueError("所选白包批次已变化，请刷新平台")
            batch_label = f"{scope['group']} / {scope['name']}"
        else:
            batch_label = batch.whitepack_batch
    with db() as c:
        projects = []
        for key in keys:
            row = c.execute("SELECT config FROM projects WHERE id=?", (key,)).fetchone()
            if not row:
                raise ValueError("项目不存在，请刷新项目库")
            projects.append(json.loads(row[0]))

    def resolve(config):
        # Freeze the policy at enqueue time. Never reinterpret historical jobs.
        if config.get("fusion_id") and config.get("mode") == "source" and not config.get("recipe"):
            config["scene_mode"] = True
        if config.get("mode") == "source":
            config["flutter_version"] = batch.flutter_version
        try:
            config = inputs(config)
            record = config.get("platform", {}).get("record", {})
            selected = batch.whitepack_batch_id or batch.whitepack_batch
            membership_field = "batch_ids" if batch.whitepack_batch_id else "batches"
            if selected and selected not in record.get(membership_field, []):
                raise ValueError("应用已移出所选白包批次，请刷新平台")
            return config, "queued", "等待执行"
        except (ValueError, OSError) as exc:
            return config, "failed", str(exc)

    # Git and LogoGen reads can take seconds. Finish them before opening a write transaction.
    with ThreadPoolExecutor(max_workers=min(4, len(projects))) as preparation:
        resolved = list(preparation.map(resolve, projects))
    result = []
    with db() as c:
        device_index = 0
        for key, (config, initial_state, note) in zip(keys, resolved):
            if batch.whitepack_batch or batch.whitepack_batch_id:
                config["whitepack_batch"] = batch_label
            if batch.whitepack_batch_id:
                config["whitepack_batch_id"] = batch.whitepack_batch_id
            config["rebuild"] = batch.rebuild
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            job_id = stamp + "-" + uuid.uuid4().hex[:8]
            target = targets[device_index % len(targets)]
            if initial_state == "queued":
                device_index += 1
            c.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)",
                      (job_id,key,config["name"],initial_state,note,now(),json.dumps(config),"auto",target))
            record_event(c, job_id, initial_state, note, "queue")
            result.append(job_id)
    wake.set()
    return result


def get(job_id):
    with db() as c:
        row = c.execute("SELECT * FROM jobs WHERE id=?",(job_id,)).fetchone()
    if row is None:
        raise ValueError("任务不存在")
    return dict(row)


def folder(job):
    return DATA / "runs" / job["project"] / job["id"]


def latest_event(conn, job_id):
    event = conn.execute("SELECT seq,stage,state,message FROM job_events WHERE job=? ORDER BY seq DESC LIMIT 1",
                         (job_id,)).fetchone()
    return dict(event) if event else {"seq": None, "stage": "queue", "state": None, "message": ""}


def record_event(conn, job_id, state, note, stage=None):
    previous = latest_event(conn, job_id)
    stage = stage or previous["stage"]
    if (previous["stage"], previous["state"], previous["message"]) != (stage, state, note):
        conn.execute("INSERT INTO job_events(job,at,stage,state,message) VALUES (?,?,?,?,?)",
                     (job_id, now(), stage, state, note))
        job = conn.execute("SELECT project,config FROM jobs WHERE id=?", (job_id,)).fetchone()
        if job and json.loads(job["config"]).get("fusion_id"):
            agent.production_event(conn, job["project"], job_id, stage, state, note)
    conn.execute("UPDATE jobs SET state=?,note=? WHERE id=?", (state,note,job_id))


class JobCancelled(Exception):
    pass


def _finish_cancellation(conn, job_id):
    conn.execute("DELETE FROM job_recovery WHERE job=?", (job_id,))
    record_event(conn, job_id, "cancelled", "任务已取消")


def cancel(job_id):
    with mutex, db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT state FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            raise ValueError("任务不存在")
        state = row["state"]
        if state in {"cancelling", "cancelled"}:
            return state
        if state == "running":
            state = "cancelling"
            record_event(conn, job_id, state, "取消请求已收到，当前操作结束后停止")
        elif state in {"queued", "waiting"}:
            state = "cancelled"
            _finish_cancellation(conn, job_id)
        else:
            raise ValueError("任务已经结束，刷新后查看结果")
    wake.set()
    return state


def mark(job_id, state, note, stage=None):
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT state FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row and row["state"] in {"cancelled", "cancelling"}:
            raise JobCancelled(job_id)
        record_event(c, job_id, state, note, stage)
        if state in {"attention", "review", "ready", "delivered"}:
            c.execute("DELETE FROM job_recovery WHERE job=?", (job_id,))


def check_cancelled(job_id):
    with db() as c:
        row = c.execute("SELECT state FROM jobs WHERE id=?", (job_id,)).fetchone()
    if row and row["state"] in {"cancelled", "cancelling"}:
        raise JobCancelled(job_id)


def job_events(job_id):
    with db() as c:
        return [dict(row) for row in c.execute("SELECT seq,at,stage,state,message FROM job_events WHERE job=? ORDER BY seq",
                                               (job_id,))]


def recovery_status(job_id):
    with db() as c:
        row = c.execute('SELECT attempt,"limit",category,stage,message,retry_at FROM job_recovery WHERE job=?',
                        (job_id,)).fetchone()
        return dict(row) if row and row["category"] else None


def shots(base):
    index = base / "candidates.json"
    return read(index) if index.exists() else []


def is_feedback(item):
    if item.get("device_verified") is True:
        return False
    return feedback_target(item.get("id") or item.get("target", ""), item.get("title", ""),
                           item.get("evidence", ""), item.get("ready", ()))


def _reset_model_retry_budget(base):
    for path in base.rglob("analysis-session.json"):
        session = read(path)
        if session.get("exhausted") or ("retry_counts" not in session and session.get("attempt", 0) >= 4):
            save(path, {**session, "retry_counts": {"response": 0, "format": 0}, "exhausted": False})


def _retake_target(operation):
    """Control verbs are never implicit page IDs. Keep legacy unambiguous requests."""
    if operation in {"auto", "install"}:
        return None
    target = operation.removeprefix("retake:") if isinstance(operation, str) else ""
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", target):
        raise ValueError("未知截图目标")
    return target


def requeue(job_id, operation, serial):
    with mutex, db() as c:
        row = get(job_id)
        if row["state"] not in {"attention","failed","ready","review","waiting","cancelled"}:
            raise ValueError("当前任务状态不支持此操作")
        config = json.loads(row["config"])
        if "commit" not in config and "input_sha" not in config:
            config = inputs(config)
        ids = {t["id"] for t in (config.get("recipe") or {}).get("targets", [])}
        target = _retake_target(operation)
        if target is not None:
            if target not in ids:
                raise ValueError("未知截图目标")
            if not serial or serial != row["serial"] or not (folder(row) / "device.json").is_file():
                raise ValueError("单页补拍仅限原采集设备，换机请整组重新采集")
            operation = "retake:" + target
            # A failed retake must not silently resurrect the rejected version
            # from candidates-before-repair.json on the next automatic resume.
            config.setdefault("capture_revisions", {})[target] = uuid.uuid4().hex
        elif serial != row["serial"]:
            config["device_revision"] = uuid.uuid4().hex
        if operation != "auto" and not serial:
            raise ValueError("请选择设备")
        c.execute("UPDATE jobs SET serial=?,operation=?,config=? WHERE id=?",
                  (serial,operation,json.dumps(config),job_id))
        c.execute("DELETE FROM job_recovery WHERE job=?", (job_id,))
        _reset_model_retry_budget(folder(row))
        record_event(c, job_id, "queued", "已重新加入队列", "queue")
    wake.set()


def recheck(job_id, expected_event):
    with mutex, db() as c:
        c.execute("BEGIN IMMEDIATE")
        job = get(job_id)
        if (job["state"] not in {"review", "attention"} or latest_event(c, job_id)["seq"] != expected_event
                or not json.loads(job["config"]).get("scene_policy") or not delivery_candidates(job)):
            raise ValueError("候选图已变化或本批不支持视觉复查，请刷新任务")
        c.execute("UPDATE jobs SET operation='visual:review' WHERE id=?", (job_id,))
        record_event(c, job_id, "queued", "已安排复查当前实拍，缺图时定向补拍", "queue")
    wake.set()


def review_screenshots(job_id, decision, note="", recipe=None, *, expected_event):
    if decision not in {"reject", "retake", "revise"}:
        raise ValueError("未知审核操作")
    with mutex, db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        job = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not job:
            raise ValueError("任务不存在")
        if job["state"] not in {"review", "attention", "rejected", "failed", "cancelled", "ready"}:
            raise ValueError("当前任务状态不支持调整审核结果")
        if latest_event(conn, job_id)["seq"] != expected_event:
            raise ValueError("任务状态已更新，请刷新后重新确认")
        if decision == "reject" and job["state"] not in {"review", "attention"}:
            raise ValueError("当前批次无法打回")
        base = folder(job)
        config = json.loads(job["config"])
        analysis = (base / "analysis.json").is_file()
        previous = config.get("screenshot_review", {})
        note = agent.redact(note.strip())
        if decision == "revise" and recipe is None and not (note and config.get("fusion_id") and analysis):
            raise ValueError("请填写调整要求，或提交完整的截图配方")
        if decision == "reject" and not review_candidates(base, job["state"], previous.get("revision")):
            raise ValueError("当前批次没有可打回的候选图")
        if not (base / "bundle" / "build_attestation.json").is_file():
            raise ValueError("截图包尚未就绪")
        if decision != "reject" and not job["serial"]:
            raise ValueError("批次尚未配置采集设备")
        if decision == "revise":
            # Explicit operator plans carry mandatory targets.
            config.pop("scene_mode", None)
            config.pop("scene_policy", None)
        if recipe is not None:
            manifest = base / "bundle" / "injection_plan.json"
            if analysis and config.get("fusion_id") and manifest.is_file():
                from .planning import bind_gallery_resources

                bind_gallery_resources(recipe, read(manifest)["decision"])
        preserve_candidates(base)
        config["screenshot_review"] = {"revision": uuid.uuid4().hex, "decision": decision, "note": note,
                                       "recipe": recipe.model_dump() if recipe else None}
        if decision != "reject":
            config["rebuild"] = False
        conn.execute("UPDATE jobs SET operation='auto',config=? WHERE id=?", (json.dumps(config), job_id))
        conn.execute("DELETE FROM job_recovery WHERE job=?", (job_id,))
        _reset_model_retry_budget(folder(job))
        state = "rejected" if decision == "reject" else "queued"
        message = {"reject": "审核已打回，旧图已归档", "revise": "已入队，调整截图计划后重新采集",
                   "retake": "已入队，按当前计划重新采集全部截图"}[decision]
        record_event(conn, job_id, state, f"{message} · {note}" if note else message,
                     "review" if decision == "reject" else "queue")
    if decision != "reject":
        wake.set()
    return state


def _approval_eligible(conn, job_id, expected_event):
    event = latest_event(conn, job_id)
    if event["seq"] != expected_event or event["state"] not in {"failed", "attention"}:
        return False
    job = conn.execute("SELECT state,operation,config FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not job or job["state"] != event["state"] or job["operation"] != "auto":
        return False
    config = json.loads(job["config"])
    if "commit" not in config and "input_sha" not in config:
        return False
    row = conn.execute("SELECT category FROM job_recovery WHERE job=?", (job_id,)).fetchone()
    category = row["category"] if row and row["category"] else recovery.classify(
        ValueError(event["message"]), event["stage"])[0]
    return category in recovery.APPROVAL_RETRY


def approval_retry_available(job_id, expected_event, *, conn=None):
    if conn is not None:
        return _approval_eligible(conn, job_id, expected_event)
    with db() as c:
        return _approval_eligible(c, job_id, expected_event)


def retry_from_approval(job_id, expected_event, *, conn=None):
    """When supplied, the caller owns the transaction and wakes the worker after commit."""
    if conn is not None:
        if not _approval_eligible(conn, job_id, expected_event):
            return False
        conn.execute("DELETE FROM job_recovery WHERE job=?", (job_id,))
        _reset_model_retry_budget(folder(get(job_id)))
        record_event(conn, job_id, "queued", "已通过飞书授权继续执行", "queue")
        return True
    with mutex, db() as c:
        c.execute("BEGIN IMMEDIATE")
        queued = retry_from_approval(job_id, expected_event, conn=c)
    if queued:
        wake.set()
    return queued


def _claim_next(*, only=None, device_retry=False):
    with mutex, db() as c:
        c.execute("BEGIN IMMEDIATE")
        current = int(datetime.fromisoformat(now()).timestamp())
        # A brief page retry reserves this worker so the next serial job cannot
        # run an entire analysis, build and capture before it gets another turn.
        row = c.execute("""
            WITH retry AS (
                SELECT job, category, CAST(strftime('%s', retry_at) AS INTEGER) AS due
                FROM job_recovery
            )
            SELECT j.*, r.due AS retry_due FROM jobs j LEFT JOIN retry r ON j.id=r.job
            WHERE (:only IS NULL OR j.id=:only)
              AND (:device_retry=0 OR (j.state='waiting' AND r.category='device' AND r.due<=:current))
              AND (j.state='queued' OR (j.state='waiting' AND (
                r.due IS NULL OR r.due<=:current OR
                (r.category='page' AND r.due<=:reservation))))
            ORDER BY
                CASE WHEN j.state='waiting' AND r.category IN ('page','device') THEN 0 ELSE 1 END,
                CASE WHEN j.state='waiting' AND r.category IN ('page','device') THEN r.due END,
                j.rowid
            LIMIT 1
        """, {"current": current, "reservation": current + PAGE_RETRY_RESERVATION_SECONDS, "only": only,
              "device_retry": device_retry}).fetchone()
        if row:
            due = row["retry_due"]
            if row["state"] == "waiting" and due is not None and due > current:
                return None
            c.execute("INSERT OR IGNORE INTO job_recovery(job) VALUES (?)", (row["id"],))
            c.execute("UPDATE job_recovery SET retry_at=NULL WHERE job=?", (row["id"],))
            record_event(c, row["id"], "running",
                         "已开始自动重试，正在恢复任务" if row["state"] == "waiting" else "正在校验任务输入")
            job = dict(row)
            job.pop("retry_due")
            return job
    return None


def _record_failure(job, exc):
    job_id = job["id"]
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT state FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row and row["state"] in {"cancelled", "cancelling"}:
            _finish_cancellation(c, job_id)
            return
        stage = latest_event(c, job_id)["stage"]
        category, message = recovery.classify(exc, stage)
        if category == "unexpected":
            logger.error("Unexpected production error in %s / %s", job_id, stage, exc_info=exc)
        exhausted = getattr(exc, "repair_exhausted", False)
        retry = recovery.DELAYS.get(category, ()) if job["operation"] == "auto" and not exhausted else ()
        if exhausted:
            message = "模型修订次数已用完。" + message
        previous = c.execute("SELECT attempts FROM job_retry_budget WHERE job=? AND category=?",
                             (job_id, category)).fetchone()
        attempt = previous["attempts"] if previous else 0
        retry_at = None
        if attempt < len(retry):
            seconds = retry[attempt]
            attempt += 1
            c.execute("INSERT OR REPLACE INTO job_retry_budget VALUES (?,?,?)", (job_id, category, attempt))
            retry_at = (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat(timespec="seconds")
        c.execute("INSERT OR IGNORE INTO job_recovery(job) VALUES (?)", (job_id,))
        c.execute("""
            UPDATE job_recovery SET attempt=?, "limit"=?, category=?, stage=?, message=?, retry_at=? WHERE job=?
        """, (attempt, max(attempt, len(retry)), category, stage, message, retry_at, job_id))
        if retry_at:
            if category == "page" and seconds <= PAGE_RETRY_RESERVATION_SECONDS:
                timing = f"{seconds} 秒后优先重试"
            elif category == "device":
                timing = f"冷却 {seconds} 秒后进入优先重试队列，等待设备调度"
            else:
                timing = f"最早 {seconds} 秒后自动重试"
            record_event(c, job_id, "waiting", f"{message}。{timing}（{attempt}/{len(retry)}）", stage)
            return
        built = (folder(job) / "bundle/build_attestation.json").is_file()
        if attempt and retry:
            message = f"已达到自动重试上限。{message}"
        record_event(c, job_id, "attention" if built else "failed", message, stage)


def _digest(value):
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def _capture_keys(recipe, apk_sha, media, gallery, serial, environment=None, target_revisions=None, policy=None):
    def encoded(value):
        return json.dumps(value, sort_keys=True, ensure_ascii=False).encode()

    execution = hashlib.sha256(encoded([apk_sha, media, sorted(gallery), serial,
                                        [_checkpoint_action(action) for action in recipe.setup]]))
    if environment is not None:
        execution.update(encoded(environment))
    if recipe.entry_ready:
        execution.update(encoded(recipe.entry_ready))
    if recipe.entry_excludes:
        execution.update(encoded(recipe.entry_excludes))
    if recipe.startup_steps:
        execution.update(encoded([_checkpoint_action(action) for action in recipe.startup_steps]))
    if recipe.setup_ready:
        execution.update(encoded(recipe.setup_ready))
    checks = {}
    common = execution.copy()
    for target in recipe.targets:
        if policy and target.id in policy["roots"]:
            execution = common.copy()
            execution.update(encoded(policy["roots"][target.id]))
        record = target.model_dump(exclude={"steps"})
        if not target.skip_steps_if_ready:
            record.pop("skip_steps_if_ready", None)
        if not target.demo_ready:
            record.pop("demo_ready", None)
        record["steps"] = [_checkpoint_action(action) for action in target.steps]
        execution.update(encoded(record))
        key = execution.hexdigest()
        if (target_revisions or {}).get(target.id):
            key = _digest([key, target_revisions[target.id]])
        checks[target.id] = key
    return checks


def _checkpoint_action(action):
    # Recipes saved before indexed selectors already have valid checkpoints.
    record = action.model_dump(exclude={key for key in (
        "before", "match_index", "within", "source_ref", "stable_ref", "skip_if", "reveal",
    ) if getattr(action, key) is None})
    if action.anchor is None:
        record.pop("anchor", None)
    return record


def _checked_candidates(base, recipe, checkpoints, automatic, revision=None):
    target_ids = {target.id for target in recipe.targets}
    matched = {}
    prior = archived_candidates(base) if automatic else []
    for shot in [*prior, *shots(base)]:
        name, target = shot.get("file"), shot.get("target")
        if target not in target_ids or shot.get("review_revision") != revision:
            continue
        if not checkpoints.get(target) or shot.get("checkpoint") != checkpoints[target]:
            continue
        if candidate_path(base, shot):
            matched[target] = shot
    return matched


def candidate_path(base, shot):
    name = shot.get("file")
    if not isinstance(name, str) or not re.fullmatch(r"[\w-]+\.png", name) or is_feedback(shot):
        return None
    path = base / "raw" / name
    if not path.parent.is_symlink() and path.is_file() and not path.is_symlink() and sha(path) == shot.get("sha256"):
        return path
    return None


def archived_candidates(base):
    index = base / "candidates-before-repair.json"
    return read(index) if index.is_file() else []


def preserve_candidates(base):
    active = shots(base)
    if active:
        preserved = {shot["file"]: shot for shot in [*archived_candidates(base), *active] if shot.get("file")}
        save(base / "candidates-before-repair.json", list(preserved.values()))


def review_candidates(base, state, revision=None):
    active = [shot for shot in shots(base) if shot.get("review_revision") == revision and candidate_path(base, shot)]
    if state in {"review", "delivered"}:
        return active
    current = {shot["target"]: shot for shot in active}
    for shot in reversed(archived_candidates(base)):
        if shot.get("review_revision") == revision and shot["target"] not in current and candidate_path(base, shot):
            current[shot["target"]] = shot
    return list(current.values())


def _feedback_for_plan(config, base, device, target, failure, analysis, execution_recipe, route_revision, current,
                       startup_blocker=None, *, live_escalation=False):
    from .planning import SENSITIVE, evidence, recipe_evidence_files
    from .common import run, tool

    proof = evidence(config, extra_files=recipe_evidence_files({"recipe": execution_recipe}))
    observed = {} if getattr(failure, "scene_failure", False) else device.seed_observations(proof)
    known_labels = {label for labels in proof["screens"].values() for label in labels}
    failed_labels = getattr(failure, "screen_labels", ())
    failure_labels = sorted(known_labels.intersection(failed_labels))[:40]
    if getattr(failure, "scene_failure", False):
        observed["visible_labels"] = failure_labels
        observed["verified_scenes"] = sorted(current)
    verified_prefix = []
    if target:
        for earlier in execution_recipe["targets"]:
            if earlier["id"] == target.id or earlier["id"] not in current:
                break
            verified_prefix.append(earlier["id"])
    runtime_sources = set(proof.get("navigation_evidence", ()))
    visible_sources = [row for row in failed_labels if row.startswith("source:")
                       and row[7:].rsplit(":", 2)[0] in runtime_sources]
    # Missing static labels are not absence of runtime evidence. Only retain
    # structural identifiers here, not arbitrary text entered on the device.
    source_refs = [label for label in failed_labels if isinstance(label, str) and len(label) <= 450
                   and re.fullmatch(r"source:lib/(?:[\w.-]+/)*[\w.-]+\.dart:[1-9]\d*:[1-9]\d*", label)
                   and ".." not in label and not SENSITIVE.search(label)]
    stable_refs = [label for label in failed_labels if isinstance(label, str) and len(label) <= 110
                   and re.fullmatch(r"(?:key|semantics):[A-Za-z0-9_.:/-]+", label)
                   and not SENSITIVE.search(label)]
    observed.update(target=getattr(failure, "target", None) or "setup",
                    verified_prefix=verified_prefix,
                    expected_page=list(target.ready_labels) if target else [],
                    expected_demo=list(target.demo_ready) if target else [],
                    missing=list(getattr(failure, "missing", ())),
                    matched=list(getattr(failure, "matched", ())),
                    candidate_count=getattr(failure, "candidate_count", 0),
                    candidates=list(getattr(failure, "candidates", ())),
                    blocked_by=list(getattr(failure, "blocked_by", ())),
                    action=getattr(failure, "action", None),
                    previous_action=getattr(failure, "previous_action", None),
                    failure_labels=failure_labels,
                    visible_sources=list(dict.fromkeys(visible_sources))[:20],
                    observed_source_refs=list(dict.fromkeys(source_refs))[:20],
                    observed_stable_refs=list(dict.fromkeys(stable_refs))[:20],
                    startup_blocker=startup_blocker or capture.Device.startup_blocker(failed_labels),
                    failure_kind=(getattr(failure, "action", None) or {}).get("failure", "page"),
                    observation_available=bool(observed.get("visible_labels") or failure_labels or source_refs
                                               or stable_refs or visible_sources or getattr(failure, "frame", None)))
    if isinstance(failure, capture.DemoNotReady):
        observed["failure_kind"] = "demo_not_ready"
    elif getattr(failure, "unsettled", False):
        observed["failure_kind"] = "capture_not_stable"
    observed["screen_state"] = capture.screen_state(failed_labels)[0]
    if isinstance(failure, capture.CapturePresentationError):
        observed["presentation_issue"] = failure.reason
    observed["foreground"] = getattr(failure, "observed_foreground", None)
    observed["visible_markers"] = list(dict.fromkeys(
        label for label in failed_labels if label in proof.get("stable_refs", {})
    ))[:20]
    expected = [*getattr(failure, "missing", ()), (observed.get("action") or {}).get("label", "")]
    expected_text = {capture.label_text(marker) for marker in expected if marker and ":" not in marker}
    observed["ocr_matches"] = [row for row in getattr(failure, "ocr_rows", ())
                               if capture.label_text(row["text"]) in expected_text][:8]
    if isinstance(failure, PickerError):
        observed["picker"] = {"stage": failure.stage, "foreground_package": failure.foreground}
    if getattr(failure, "frame", None):
        observed["frame"] = failure.frame
    snippets = []
    for file in proof["screens"]:
        if len(snippets) >= 3:
            break
        if not re.search(r'repository|mockdata|seed', file, re.I):
            continue
        text = run([tool("git"), "show", config["commit"]+":./"+file], config["source"]).decode(errors="replace")
        for match in re.finditer(r'if\s*\([^\n]*(?:seed|preset|mock)[^\n]*\)', text, re.I):
            snippet = text[max(0, match.start()-330):match.end()+260]
            if not SENSITIVE.search(snippet):
                line = text.count("\n", 0, match.start()) + 1
                snippets.append(source_link(file, max(1, line - 8), line + 8))
    observed["initialization_evidence"] = snippets[:3]
    marker = base / "device-feedback.json"
    previous = read(marker) if marker.is_file() else {}
    same_route = previous.get("route_revision") == route_revision and previous.get("execution_recipe")
    completed = previous.get("completed_rounds")
    if completed is None:
        completed = previous.get("round", 0) if previous.get("fingerprint") != analysis["fingerprint"] else 0
    completed = completed if same_route else 0
    round_number = completed + int(not live_escalation)
    cycle = previous.get("cycle", 1) + int(bool(previous) and not same_route)
    injection_path = base / "bundle" / "injection_plan.json"
    injection = read(injection_path).get("decision", analysis["injection"]) if injection_path.is_file() else analysis["injection"]
    feedback = {"fingerprint": analysis["fingerprint"], "round": round_number, "observation": observed,
                "completed_rounds": completed,
                "execution_recipe": execution_recipe, "execution_injection": injection,
                "route_revision": route_revision, "cycle": cycle}
    if live_escalation:
        feedback["live_escalation"] = True
    if getattr(failure, "resume_identity", None):
        feedback["resume_identity"] = failure.resume_identity
    suffix = "-device" if live_escalation else ""
    save(base / "repair" / f"feedback-{cycle}-{round_number}{suffix}.json", feedback)
    save(marker, feedback)
    return True


def _same_execution(config, reference, injection, revised):
    from .planning import execution_inputs

    before = Recipe.model_validate(reference).model_dump(exclude={"summary"})
    after = Recipe.model_validate(revised["recipe"]).model_dump(exclude={"summary"})
    # Manual reviews deliberately disable automatic scene adapters. Dropping
    # a previous selection in that mode is not an executable change.
    enabled = bool(config.get("scene_mode") and not config.get("screenshot_review"))
    return (before == after and execution_inputs(injection, include_scenes=enabled)
            == execution_inputs(revised["injection"], include_scenes=enabled))


def _apply_pending_repair(config, base, analysis, analyze, report, *, live_device=None):
    marker = base / "device-feedback.json"
    if not marker.is_file():
        return analysis
    feedback = read(marker)
    if feedback.get("applied_fingerprint") == analysis["fingerprint"]:
        return analysis
    if feedback.get("fingerprint") != analysis["fingerprint"]:
        return analysis
    repair_round = feedback.get("round", 1)
    live_escalation = feedback.get("live_escalation", False)
    if live_escalation or live_device or repair_round > REPAIR_LIMIT:
        report("正在依据设备现场核验结果修订路线", "analysis")
    else:
        report(f"设备路线回修（{repair_round}/{REPAIR_LIMIT}） · 已提交失败动作和设备证据", "analysis")
    repair_dir = base / "repair"
    if "execution_recipe" in feedback:
        suffix = "-device" if live_escalation else ""
        repair_dir /= f"{feedback.get('cycle', 1)}-{repair_round}{suffix}"
    reference = feedback.get("execution_recipe", analysis["recipe"])
    injection = feedback.get("execution_injection", analysis["injection"])
    history = []
    for path in sorted((base / "repair").glob("feedback-*.json"), key=lambda item: item.stat().st_mtime)[-5:]:
        entry = read(path)
        if entry.get("route_revision") != feedback.get("route_revision"):
            continue
        observation = entry.get("observation", {})
        history.append({field: observation.get(field) for field in (
            "target", "action", "missing", "visible_labels", "visible_markers", "visible_sources",
            "screen_state", "ocr_matches", "observed_source_refs", "observed_stable_refs",
        )})
    debug_overlay = None
    try:
        attestation = base / "bundle/build_attestation.json"
        if config.get("mode") == "source" and attestation.is_file():
            signature = read(attestation).get("capture_source_patch")
            if signature:
                overlay = capture_source_patch(dict(config, recipe=reference), source_patch(config))
                if overlay and overlay.signature == signature:
                    debug_overlay = overlay
    except (OSError, ValueError):
        pass
    revised = analyze(dict(config, observations=feedback["observation"], failure_base=base,
                           conversation_base=base, conversation_fingerprint=analysis["fingerprint"],
                           source_debug_overlay=debug_overlay,
                           reference_recipe=reference,
                           reference_profile=analysis.get("profile"),
                           reference_injection=injection,
                           reference_commit=config["commit"],
                           live_device=live_device,
                           capture_requirements=(config.get("capture_requirements") or "") + (
                               "\n设备核验已接管。调用 inspect_capture_screen 检查当前视口，必要时执行一次滚动或收键盘并读取结果。"
                               "从失败步骤继续，移除当前动作不需要的断言，返回可重放的配方修订。"
                               if live_device else ""
                           ),
                           repair_history=history),
                      repair_dir, report)
    if reference.get("targets"):
        _check_target_identity(reference, revised["recipe"])
        if _same_execution(config, reference, injection, revised):
            raise ValueError("回修未改变实际执行路线或数据，拒绝重复执行")
    revision = config.get("screenshot_review", {}).get("revision")
    if revision:
        # Persist before returning even for live escalation. Otherwise a restart
        # would reapply the uncorrected manual draft over this accepted repair.
        revised = dict(revised, screenshot_review_revision=revision)
    save(repair_dir / "previous-analysis.json", analysis)
    save(base/"analysis-before-repair.json", analysis)
    preserve_candidates(base)
    save(base/"analysis.json", revised)
    save(marker, {**feedback, "applied_fingerprint": revised["fingerprint"],
                  "completed_rounds": feedback.get("completed_rounds", max(0, repair_round - 1))})
    report("模型方案已接收，接下来核对 APK 构建输入并从入口重放路线", "analysis")
    return revised


def process(job, prepared=None, *, review_executor=None):
    while True:
        if prepared is None:
            prepared = _prepare(job)
        if not prepared:
            return
        if job["operation"] in {"visual:review", "visual:resume"}:
            result = "rank"
        else:
            with device_lock:
                result = _capture_attempt(job, *prepared)
        if not result:
            return
        if result == "rank":
            mark(job["id"], "running", "正在检查画面内容、遮挡和重复场景", "review")
            if review_executor is None:
                return quality.finish(job)
            review_executor.submit(_finish_visual_review, job)
            return
        job = get(job["id"])
        prepared = None


def _finish_visual_review(job):
    try:
        quality.finish(job)
    except Exception as exc:
        _record_failure(job, exc)
    finally:
        wake.set()


def _verified_path(config):
    """Inspect provenance only. Do not bind any resources until the route wins."""
    name = config.get("name", "").casefold().strip()
    if not re.fullmatch(r"[a-z0-9_-]+", name):
        return None
    path = ROOT / "recipes" / "verified" / f"{name}.json"
    if not path.is_file():
        return None
    entry = read(path)
    return path if entry.get("commit") == config.get("commit") else None


def _verified_recipe(config, injection):
    """Apply a device-verified recipe for the exact application source revision."""
    path = _verified_path(config)
    if not path:
        return None
    entry = read(path)
    if entry.get("commit") != config.get("commit"):
        raise ValueError("采集配方版本已变更，请重新核对")
    recipe = Recipe.model_validate(entry["recipe"])
    resources = [dict(resource) for resource in injection.get("resources", [])]
    names = {resource["name"].casefold() for resource in resources}
    resources.extend(dict(resource) for resource in entry.get("resources", [])
                     if resource["name"].casefold() not in names)
    injection = {**injection, "resources": resources}
    from .planning import bind_gallery_resources
    bind_gallery_resources(recipe, injection, verified_template=True)
    return recipe.model_dump(), injection


def _target_identity(recipe):
    return [[t["id"], t["title"], t.get("evidence") or ""] for t in recipe["targets"]]


def _check_target_identity(before, after):
    if _target_identity(before) != _target_identity(after):
        raise ValueError("自动回修不能更换目标、次序、标题或验收依据，请从审核中明确调整计划")


def _check_package(config, meta):
    record = (config.get("platform") or {}).get("record") or {}
    expected = str(record.get("package_name") or "").strip()
    if expected and meta.get("package") not in {expected, expected + ".debug"}:
        raise ValueError(f"构建包名 {meta.get('package')} 与白包记录 {expected} 不一致，已阻止安装，请核对源码和渠道")


def _execution_contract(config, recipe, meta, injection, origin, policy, route_revision, *,
                        fallback_options=None, fallback=None):
    plan = recipe.model_dump()
    previous = config.get("execution_contract") or {}
    review = config.get("screenshot_review") or {}
    revising = review.get("decision") == "revise" and review.get("revision") != previous.get("review_revision")
    required = [target.id for target in recipe.targets]
    identity = _target_identity(plan)
    if previous and not revising and (
            required != previous["required_targets"] or _digest(identity) != previous["target_sha256"]):
        if (not fallback or previous.get("fallback") or review
                or fallback["from_plan_sha256"] != previous["plan_sha256"]
                or previous.get("fallback_options", {}).get(fallback["from_target"]) != fallback["proposal_sha256"]):
            raise ValueError("本轮目标与第一次执行不一致，请从审核中明确调整计划")
    contract = {
        "schema_version": 1, "executor_version": CAPTURE_EXECUTOR_VERSION,
        "required_targets": required, "original_targets": previous.get("original_targets", required),
        "target_sha256": _digest(identity), "recipe_origin": origin, "repair_policy": policy,
        "plan_sha256": _digest(plan), "injection_sha256": _digest(injection),
        "media_sha256": _digest([config.get("media", {}), sorted(config.get("gallery", []))]),
        "commit": config.get("commit"), "apk_sha256": meta["sha256"], "package": meta["package"],
        "attestation_sha256": _digest(meta),
        "route_revision": route_revision, "review_revision": review.get("revision"),
    }
    if config.get("scene_policy"):
        contract["scene_policy"] = config["scene_policy"]
    if fallback_options:
        contract["fallback_options"] = fallback_options
    if fallback and not revising:
        contract["fallback"] = fallback
    return contract


def _check_contract(config, bundle, *, retake=False):
    contract = config.get("execution_contract")
    if not contract or not (bundle / "execution_contract.json").is_file():
        raise ValueError("缺少本轮执行凭证，请先继续整组采集")
    if read(bundle / "execution_contract.json") != contract:
        raise ValueError("本批执行凭证不匹配，请重新核对")
    recipe = Recipe.model_validate(config["recipe"])
    plan = recipe.model_dump()
    meta = read(bundle / "build_attestation.json")
    decision = read(bundle / "injection_plan.json")["decision"] if config.get("fusion_id") else None
    fallback = contract.get("fallback")
    expected = _execution_contract(
        config, recipe, meta, decision, contract["recipe_origin"], contract["repair_policy"], contract["route_revision"],
        fallback_options=contract.get("fallback_options"), fallback=fallback,
    )
    if retake:
        expected["review_revision"] = contract["review_revision"]
    # A new executor may still export an old, fully attested run; it cannot
    # replay it with changed semantics without first preparing a fresh batch.
    expected["executor_version"] = contract.get("executor_version")
    if expected != contract or _digest(read(bundle / "capture_plan.json")) != contract["plan_sha256"]:
        raise ValueError("本批采集计划、注入或构建凭证已变更，请重新核对")
    if fallback:
        originals = contract["original_targets"]
        index = fallback["index"]
        if (type(index) is not int or not 0 <= index < len(originals)
                or originals[index] != fallback["from_target"]
                or fallback["to_target"] in originals
                or contract["required_targets"] != [*originals[:index], fallback["to_target"], *originals[index + 1:]]
                or fallback["picture_issue"] not in {"near_blank", "duplicate"}):
            raise ValueError("备用页凭证与本批目标不一致")
    elif (contract["required_targets"] != contract["original_targets"] and
          not contract.get("review_revision")):
        raise ValueError("未经审核不能替换原始截图目标")
    _check_package(config, meta)
    return recipe, meta, decision


def _frozen_run(job, config, base, report, *, retake=False):
    """A retake uses exactly what we executed. Never re-select, rebind or re-generate."""
    bundle = base / "bundle"
    recipe, meta, injection = _check_contract(config, bundle, retake=retake)
    contract = config["execution_contract"]
    target = _retake_target(job["operation"])
    if target is not None and target not in contract["required_targets"]:
        raise ValueError("当前配方已更新，请重新选择补拍目标")
    if contract["executor_version"] != CAPTURE_EXECUTOR_VERSION:
        raise ValueError("执行器已更新，请先继续整组采集")
    apk = bundle / "capture.apk"
    if apk.is_symlink() or not apk.is_file() or sha(apk) != meta["sha256"]:
        raise ValueError("原截图包已变更或缺失，请重新构建")
    media = []
    for name, digest in config.get("media", {}).items():
        file = bundle / "demo" / name
        if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,100}", name)
                or file.parent.is_symlink() or file.is_symlink() or not file.is_file() or sha(file) != digest):
            raise ValueError("原演示素材已变更或缺失，请整组重新采集")
        media.append(file)
    analysis = None
    if config.get("fusion_id"):
        analysis = read(base / "analysis.json")
        if (analysis["commit"] != config["commit"] or
                analysis["platform_record"]["feishu_record_id"] != config["fusion_id"] or
                analysis["fingerprint"] != meta.get("analysis_fingerprint")):
            raise ValueError("分析记录与本批构建不一致，不能补拍")
        analysis = dict(analysis, injection=injection)
    patch = capture_source_patch(config, source_patch(config))
    if (patch.signature if patch else None) != meta.get("capture_source_patch"):
        raise ValueError("截图入口与本批构建不一致，请整组重新采集")
    route_revision = contract["route_revision"]
    if retake:
        revision = config["screenshot_review"]["revision"]
        route_revision = _review_route_revision(config, revision)
        contract = dict(contract, review_revision=revision, route_revision=route_revision)
        config["execution_contract"] = contract
        save(bundle / "execution_contract.json", contract)
        with db() as conn:
            conn.execute("UPDATE jobs SET config=? WHERE id=?", (json.dumps(config), job["id"]))
    report("已核对原计划、截图包与演示素材，按原路线采集", "device")
    return config, recipe, meta, media, analysis, patch, route_revision


def _review_route_revision(config, revision):
    return _digest([config.get("commit") or config.get("input_sha"), CAPTURE_EXECUTOR_VERSION, revision])


def _analysis_matches(analysis, document_sha):
    return (analysis.get("compiler_version") == 2 and analysis.get("document_sha256") == document_sha
            and analysis.get("compiled_sha256") == _digest([analysis.get("recipe"), analysis.get("injection")]))


def _pending_matches_execution(config, analysis, feedback, bundle):
    """Keep repair attached to the execution that produced the pending evidence."""
    contract = config.get("execution_contract") or {}
    if (not feedback.get("execution_recipe") or not feedback.get("observation")
            or feedback.get("applied_fingerprint") or not feedback.get("route_revision")
            or feedback.get("fingerprint") != analysis["fingerprint"]
            or feedback["route_revision"] != contract.get("route_revision")
            or contract.get("executor_version") != CAPTURE_EXECUTOR_VERSION
            or contract.get("commit") != config.get("commit")
            or contract.get("plan_sha256") != _digest(feedback["execution_recipe"])
            or contract.get("injection_sha256") != _digest(feedback.get("execution_injection"))):
        return False
    try:
        _, meta, _ = _check_contract(config, bundle)
        apk = bundle / "capture.apk"
        return (meta.get("analysis_fingerprint") == analysis["fingerprint"]
                and meta.get("commit") == config["commit"]
                and meta.get("probe_signature") == PROBE_SIGNATURE
                and meta.get("build_compatibility") == FLUTTER_BUILD_COMPATIBILITY
                and not apk.is_symlink() and apk.is_file() and sha(apk) == meta["sha256"])
    except (OSError, ValueError, KeyError):
        return False


def _prepare_fallback(config, base, analysis, recipe, injection, proof, report):
    from .analysis_evidence import SourceFiles
    from .planning import compile_capture_fallback, compose_capture_fallback, recipe_evidence_files
    from .seeding import storage_backend

    previous = config.get("execution_contract", {})
    applied = previous.get("fallback")
    request_path = base / "capture-fallback.json"
    if not request_path.is_file():
        return recipe, applied
    if applied and _digest(_target_identity(recipe.model_dump())) == previous["target_sha256"]:
        return recipe, applied
    request = read(request_path)
    plan_sha = _digest(recipe.model_dump())
    target_id = request["from_target"]
    proposal = next((item for item in analysis.get("fallbacks", ()) if item["replaces"] == target_id), None)
    if (not proposal or plan_sha != request["from_plan_sha256"]
            or (applied or previous)["from_plan_sha256" if applied else "plan_sha256"] != plan_sha
            or previous.get("fallback_options", {}).get(target_id) != _digest(proposal)
            or previous.get("injection_sha256") != _digest(injection)
            or request["picture_issue"] not in {"near_blank", "duplicate"}):
        raise ValueError("备用页与本批执行凭证或素材不一致，请从审核中调整计划")
    if request.get("proposal_sha256") != _digest(proposal):
        raise ValueError("备用页路线已发生变化")
    if any(shot.get("target") == target_id and candidate_path(base, shot) for shot in shots(base)):
        raise ValueError("原目标已通过采集，停止自动替换")
    if proof is None:
        from .planning import evidence

        proof = evidence(config)
    source = SourceFiles(config, proof)
    index, variant = compose_capture_fallback(recipe, proposal)
    source.index_evidence(recipe_evidence_files({"recipe": variant}))
    storage = storage_backend(config["source"], config["commit"])
    proposal = compile_capture_fallback(recipe, proposal, injection, proof, storage, source)
    _, variant = compose_capture_fallback(recipe, proposal)
    fallback = {**request, "index": index, "to_target": proposal["target"]["id"]}
    report(f"采用已核验备用页 · {recipe.targets[index].title} → {proposal['target']['title']}", "analysis")
    return Recipe.model_validate(variant), fallback


def _prepare(job, *, trial=None):
    job_id = job["id"]
    base = trial or folder(job)
    bundle = base / "bundle"
    if trial is None and (base / "visual-publish.json").exists():
        quality.recover_publish(base, job["config"])
    config = json.loads(job["config"])
    review = config.get("screenshot_review", {})
    reviewing = review.get("decision") in {"retake", "revise"}
    if reviewing and review.get("recipe") and not config.get("fusion_id"):
        config["recipe"] = review["recipe"]
        with db() as conn:
            conn.execute("UPDATE jobs SET config=? WHERE id=?", (json.dumps(config), job_id))
    def report(msg, stage=None):
        mark(job_id,"running",msg,stage)
    if job["operation"] in {"visual:review", "visual:resume"}:
        return (config,)
    if job["operation"] != "auto":
        return _frozen_run(job, config, base, report)
    if review.get("decision") == "retake" and not review.get("recipe"):
        feedback_path = base / "device-feedback.json"
        pending = read(feedback_path) if feedback_path.is_file() else {}
        if (not pending.get("execution_recipe") or
                pending.get("route_revision") != _review_route_revision(config, review["revision"])):
            return _frozen_run(job, config, base, report, retake=True)
    if config["mode"] == "source":
        sdk = str(flutter_path(config.get("flutter_version", DEFAULT_FLUTTER_VERSION)).parent.parent)
        if config.get("sdk") != sdk:
            config["sdk"] = sdk
            if trial is None:
                with db() as c:
                    c.execute("UPDATE jobs SET config=? WHERE id=?", (json.dumps(config), job_id))
    patch = source_patch(config)
    from .source_patches import BRUNCHCIRCLE_SHELL, ZENVO_RECORDER, VLTBX_SHELL, repair_capture_route, repair_obsolete_page_markers
    if patch and patch.path == VLTBX_SHELL:
        config["capture_overlay"] = patch
    config["startup_overlay_present"] = bool(patch and patch.path not in {BRUNCHCIRCLE_SHELL, ZENVO_RECORDER, VLTBX_SHELL})
    analysis=None
    route_revision = None
    origin = "manual"
    policy = "manual"
    injection = None
    fallback_options = None
    fallback = None
    if config.get("fusion_id"):
        origin, policy = "model", "model"
        dedicated = getattr(patch, "dart_define", None)
        from .planning import (
            analyze, document_identity, evidence, recipe_evidence_files,
            validate_route_continuity, validate_tab_coverage,
        )
        using_verified_recipe = False
        route_evidence = None
        cached=base/"analysis.json"
        config["agent_project"] = job["project"]
        config["agent_job"] = job_id
        config["agent_context"] = ({"guidance_id": 0} if config.get("scene_mode") or reviewing else
                                   agent.production_context(job["project"], config["commit"], job=job_id))
        report("正在读取源码和平台产品资料", "analysis")
        if dedicated == JOINPIX_DEFINE:
            config["capture_requirements"] = (
                "截图 Debug 入口已从源码接通首页，无需写入协议状态。"
                "拼贴需要至少两张照片，请准备三张风格统一、主体不同的相册原图。"
                "首页 Gallery 直接打开系统选图器。选完首张后才进入应用内选图页。"
            )
        elif dedicated == JOVELLE_DEFINE:
            config["capture_requirements"] = "截图入口已处理首启浮层，使用自带角色素材与本地页面，无需注入授权或生成素材。"
        analysis=read(cached) if cached.is_file() else None
        guidance_id = config["agent_context"]["guidance_id"]
        document_sha = document_identity(config)["sha256"]
        if analysis and not _analysis_matches(analysis, document_sha):
            if reviewing:
                raise ValueError("已保存分析与本批产品文档或执行契约不一致，请先重新分析")
            report("文档、分析内容或编译规则发生变化，原分析不再适用", "analysis")
            analysis = None
        if (config.get("scene_mode") and not reviewing and not dedicated and analysis is None
                and not config.get("execution_contract")):
            route_evidence = evidence(config)
            analysis = scenes.local_analysis(config, route_evidence, _verified_path(config))
            if analysis:
                save(cached, analysis)
                report("本地已找到可执行的导航，直接准备截图包", "analysis")
        shortage = base / "local-shortfall.json"
        if (config.get("scene_mode") and not reviewing and shortage.is_file() and analysis
                and analysis.get("local_plan") and read(shortage)["fingerprint"] == analysis["fingerprint"]):
            prior = config.get("execution_contract", {})
            report("本地可用画面不足，补充数据和其他功能场景", "analysis")
            requirements = "本地实拍不足，请优先保留可用页面，补充数据和不同功能。实拍记录：" + json.dumps(
                read(shortage)["results"], ensure_ascii=False)
            replacement = analyze(dict(config, source_debug_overlay=patch, capture_requirements=requirements),
                                  base / "supplement", report)
            analysis = dict(replacement, replanned_from=prior.get("plan_sha256"))
            preserve_candidates(base)
            save(cached, analysis)
        if analysis is None:
            analysis = analyze(dict(config, source_debug_overlay=patch), base, report)
        if (config.get("scene_mode") and analysis.get("replanned_from") and not reviewing
                and config.get("execution_contract", {}).get("recipe_origin", "").startswith("local:")
                and analysis["replanned_from"] == config["execution_contract"].get("plan_sha256")):
            # Only a recorded local shortfall can start a different candidate pool.
            config.pop("execution_contract")
            config.pop("scene_policy", None)
        elif not reviewing and guidance_id > analysis.get("guidance_id", 0) and job["operation"] == "auto":
            marker = base / "device-feedback.json"
            feedback = read(marker) if marker.is_file() else {}
            if (feedback.get("fingerprint") == analysis["fingerprint"]
                    and feedback.get("execution_recipe") and feedback.get("observation")
                    and not feedback.get("applied_fingerprint")):
                # A new operator message changes the route key. Consume matching
                # device evidence before that change can classify it as stale.
                analysis = _apply_pending_repair(config, base, analysis, analyze, report)
            else:
                report("正在核对历史批次中的生产要求", "analysis")
                executed = config.get("execution_contract")
                reference = config["recipe"] if executed else analysis["recipe"]
                prior_injection = read(bundle / "injection_plan.json")["decision"] if executed else analysis["injection"]
                revised = analyze(dict(config, reference_recipe=reference, source_debug_overlay=patch,
                                       conversation_base=base, conversation_fingerprint=analysis["fingerprint"],
                                       reference_injection=prior_injection, reference_commit=config["commit"]),
                                  base / "operator-repair", report)
                preserve_candidates(base)
                save(cached, revised)
                analysis = revised
        if analysis["commit"]!=config["commit"] or analysis["platform_record"]["feishu_record_id"]!=config["fusion_id"]:
            raise ValueError("已保存分析与该任务的源码或平台记录不一致")
        if reviewing:
            manifest = bundle / "injection_plan.json"
            recipe_config = config.get("recipe") or analysis["recipe"]
            injection = read(manifest).get("decision", analysis["injection"]) if manifest.is_file() else analysis["injection"]
            route_revision = _review_route_revision(config, review["revision"])
            origin = "operator" if review.get("recipe") else "model:review"
            if review.get("recipe") and analysis.get("screenshot_review_revision") != review["revision"]:
                recipe_config = review["recipe"]
            elif (review["decision"] == "revise" and not review.get("recipe")
                  and analysis.get("screenshot_review_revision") != review["revision"]):
                report("正在根据审核意见修订截图目标与操作路线", "analysis")
                revised = analyze(dict(config, reference_recipe=recipe_config, reference_injection=injection,
                                       reference_commit=config["commit"], source_debug_overlay=patch,
                                       conversation_base=base, conversation_fingerprint=analysis["fingerprint"],
                                       capture_requirements=(config.get("capture_requirements") or "")
                                       + "\n本批截图审核要求：" + review["note"]
                                       + "\n按审核意见调整目标和完整操作路线，核对受影响目标之后的步骤。"),
                                  base / "review-revisions" / review["revision"], report)
                if _same_execution(config, recipe_config, injection, revised):
                    raise ValueError("模型未调整截图目标、执行路线或素材，请补充审核要求或手动编辑配方")
                revised = {**revised, "screenshot_review_revision": review["revision"]}
                save(cached, revised)
                analysis = revised
                recipe_config, injection = analysis["recipe"], analysis["injection"]
            elif analysis.get("screenshot_review_revision") == review["revision"]:
                recipe_config, injection = analysis["recipe"], analysis["injection"]
            feedback_path = base / "device-feedback.json"
            feedback = read(feedback_path) if feedback_path.is_file() else {}
            if feedback.get("route_revision") == route_revision:
                revised = _apply_pending_repair(config, base, analysis, analyze, report)
                if revised is not analysis:
                    analysis = {**revised, "screenshot_review_revision": review["revision"]}
                    save(cached, analysis)
                    recipe_config, injection = analysis["recipe"], analysis["injection"]
        elif analysis.get("local_plan"):
            origin, policy = "local:" + analysis["local_plan"], "local"
            recipe_config, injection = analysis["recipe"], analysis["injection"]
            route_revision = analysis["fingerprint"]
            using_verified_recipe = analysis["local_plan"] == "verified"
        elif not guidance_id and dedicated == PAWPAL_DEFINE:
            origin, policy = "dedicated:pawpal", "dedicated"
            from .pawpal_recipe import capture_recipe
            recipe_config = capture_recipe()
            injection = {"reason":"截图包使用 Pawpal 内存演示数据","resources":[],"preferences":[]}
            report("已启用 Pawpal 业务页采集配方", "analysis")
        elif not guidance_id and dedicated == FRAMEIT_DEFINE:
            origin, policy = "dedicated:frameit", "dedicated"
            from .frameit_recipe import capture_recipe
            injection = analysis["injection"]
            recipe_config = capture_recipe(injection)
            report("已启用 Frameit 源码核对配方 · 系统相册直达编辑页", "analysis")
        elif not guidance_id and dedicated == HUEFIX_DEFINE:
            origin, policy = "dedicated:huefix", "dedicated"
            from .huefix_recipe import capture_recipe
            injection = analysis["injection"]
            recipe_config = capture_recipe(injection)
            report("已启用 Huefix 源码核对配方 · 直接定位导入和滤镜控件", "analysis")
        elif not guidance_id and dedicated == JOINPIX_DEFINE:
            origin, policy = "dedicated:joinpix", "dedicated"
            from .joinpix_recipe import capture_recipe
            injection = {**analysis["injection"], "preferences": [],
                         "reason": "截图专用入口直接进入首页，复用本批拼贴原图。"}
            recipe_config = capture_recipe(injection)
            report("已启用 JoinPix 源码核对配方 · 首页先打开系统选图器", "analysis")
        elif not guidance_id and dedicated == JOVELLE_DEFINE:
            origin, policy = "dedicated:jovelle", "dedicated"
            from .jovelle_recipe import capture_recipe
            injection = {"reason": "截图入口跳过首启浮层，采用自带角色素材与本地页面。",
                         "resources": [], "preferences": []}
            recipe_config = capture_recipe()
            report("已启用 Jovelle 源码核对配方 · 从首页采集五个业务页面", "analysis")
        else:
            injection = analysis["injection"]
            if patch and patch.path == TICKMO_HOME:
                injection = {**injection, "preferences": [],
                             "reason": "截图专用启动跳过首启浮层，复用本批票根原图。"}
            pending_path = base / "device-feedback.json"
            pending = read(pending_path) if pending_path.is_file() else {}
            verified_path = None if guidance_id or analysis.get("replanned_from") or analysis.get("visual_revision") else _verified_path(config)
            route_revision = hashlib.sha256(json.dumps(
                [config["commit"], CAPTURE_EXECUTOR_VERSION, PROBE_SIGNATURE, FLUTTER_BUILD_COMPATIBILITY, patch.signature if patch else None,
                 sha(verified_path) if verified_path else None, guidance_id, document_sha,
                 # A repaired recipe is a new route. Include its compiled plan
                 # so a later failure can receive a fresh local repair instead
                 # of being mistaken for the same route forever.
                 analysis.get("compiled_sha256") if analysis else None],
            ).encode()).hexdigest()
            prior_contract = config.get("execution_contract") or {}
            if (not verified_path and pending.get("route_revision") != route_revision
                    and _pending_matches_execution(config, analysis, pending, bundle)):
                # The next computed revision includes the already executed
                # repair's compiled plan. Consume this failure against its
                # actual execution before another revision is prepared.
                route_revision = prior_contract["route_revision"]
            stale_repair = pending.get("execution_recipe") and pending.get("route_revision") != route_revision
            if stale_repair and verified_path:
                report("采集配方或截图入口已更新，保留历史失败记录并重新验证", "analysis")
            if verified_path and (stale_repair or not pending.get("execution_recipe")):
                recipe_config, injection = _verified_recipe(config, injection)
                origin = "verified"
                using_verified_recipe = True
                for field in ("startup_patch", "startup_steps"):
                    if not recipe_config.get(field) and analysis["recipe"].get(field):
                        recipe_config[field] = analysis["recipe"][field]
                if recipe_config.get("startup_steps") or recipe_config.get("startup_patch"):
                    recipe_config["entry_ready"] = recipe_config.get("entry_ready") or analysis["recipe"].get("entry_ready")
                report("使用已核对且与当前源码提交匹配的采集配方", "analysis")
            else:
                if job["operation"] == "auto":
                    from .planning import review_check, validate_capture_targets

                    previous_warnings = analysis.get("validation_warnings", [])
                    warnings = list(previous_warnings)
                    cached_recipe = Recipe.model_validate(analysis["recipe"])
                    review_check(warnings, "capture_targets", validate_capture_targets, cached_recipe)
                    if config["mode"] == "source":
                        route_evidence = evidence(config, extra_files=recipe_evidence_files(analysis))
                        review_check(warnings, "tab_coverage", validate_tab_coverage,
                                     cached_recipe.model_copy(deep=True), route_evidence)
                        review_check(warnings, "route_continuity", validate_route_continuity, cached_recipe)
                    if warnings != previous_warnings:
                        analysis = {**analysis, "validation_warnings": warnings}
                        save(cached, analysis)
                        report(f"执行前核对发现 {len(warnings)} 项静态提示，继续设备验收", "analysis")
                waiting_for_fallback = ((base / "capture-fallback.json").is_file() and not prior_contract.get("fallback")
                                        and not guidance_id)
                if not stale_repair and not waiting_for_fallback:
                    analysis = _apply_pending_repair(config, base, analysis, analyze, report)
                    if pending.get("execution_recipe") and pending.get("route_revision") == route_revision:
                        origin = "model:repair"
                recipe_config = analysis["recipe"]
                injection = analysis["injection"]
        from .planning import bind_gallery_resources, bind_source_routes, navigation_tab_labels, normalize_root_tab_returns
        bound_recipe = Recipe.model_validate(recipe_config)
        bind_gallery_resources(bound_recipe, injection)
        if config["mode"] == "source":
            files = recipe_evidence_files({"recipe": recipe_config})
            if route_evidence is None:
                route_evidence = evidence(config, extra_files=files)
            else:
                from .analysis_evidence import SourceFiles

                SourceFiles(config, route_evidence).index_evidence(files)
            navigation = route_evidence.get("navigation_evidence", {})
            bind_source_routes(bound_recipe, navigation)
            config["capture_tab_labels"] = navigation_tab_labels(navigation)
        if not reviewing and not guidance_id and origin != "model:repair" and repair_capture_route(config, bound_recipe):
            report("已按设备故障现场修正当前提交的截图路线", "analysis")
        from .startup import apply_supported_startup
        applied = None if reviewing or origin == "model:repair" else apply_supported_startup(config, bound_recipe, patch)
        if applied:
            strategy, removed = applied
            report(f"已匹配通用首启策略 {strategy}，省略 {removed} 步已由源码处理的操作", "analysis")
        if config["name"].casefold() == "soriva" and config["commit"] == "de8ecc1d8241a57d110d7ed5b42fc7b519fb9af5":
            injection = {**injection, "preferences": [
                pref for pref in injection.get("preferences", []) if pref["key"] != "sorbloomdatadisclosurevxhpmwflag"
            ]}
        if not reviewing and policy == "model" and origin in {"model", "model:repair"} and not guidance_id:
            previous = config.get("execution_contract", {})
            fallback_options = {
                item["replaces"]: _digest(item) for item in analysis.get("fallbacks", ())
            }
            bound_recipe, fallback = _prepare_fallback(config, base, analysis, bound_recipe, injection, route_evidence, report)
            if fallback:
                fallback_options = previous.get("fallback_options")
                if route_revision != previous.get("route_revision") or not previous.get("fallback"):
                    route_revision = _digest([route_revision, fallback])
                origin = "model:fallback"
        if route_evidence:
            route_notes = []
            normalize_root_tab_returns(bound_recipe, route_evidence, warnings=route_notes)
            for warning in route_notes:
                report(warning["message"], "analysis")
            if repair_obsolete_page_markers(config, bound_recipe):
                report("已将个人中心旧昵称断言替换为源码中的固定入口", "analysis")
        recipe_config = bound_recipe.model_dump()
        if config.get("scene_mode"):
            scene_policy = scenes.policy(bound_recipe, (route_evidence or {}).get("navigation_evidence", {}), analysis)
            if config.get("scene_policy"):
                scene_policy["core"] = config["scene_policy"]["core"]
                # A repair can change a local plan into a model plan. Keep the
                # same proven custom navigation root only for untouched targets.
                if analysis.get("visual_revision"):
                    previous_targets = {t["id"]: t for t in config["recipe"]["targets"]}
                    for target in recipe_config["targets"]:
                        old_root = config["scene_policy"]["roots"].get(target["id"])
                        if old_root and old_root.get("page") and previous_targets.get(target["id"]) == target:
                            scene_policy["roots"].setdefault(target["id"], old_root)
                if fallback and fallback["from_target"] in scene_policy["core"]:
                    scene_policy["core"] = [fallback["to_target"] if key == fallback["from_target"] else key
                                            for key in scene_policy["core"]]
            config["scene_policy"] = scene_policy
        # Check before expensive generation, not just at delivery. Manual changes
        # are accepted only through one explicit review revision.
        previous = config.get("execution_contract", {})
        if previous and not (review.get("decision") == "revise"
                             and review.get("revision") != previous.get("review_revision")):
            if (_digest(_target_identity(recipe_config)) != previous["target_sha256"]
                    and not (fallback and fallback["from_plan_sha256"] == previous["plan_sha256"])):
                raise ValueError("自动回修改变目标，请从审核中明确调整计划")
        from .seeding import materialize
        report(f"截图计划已确认，共 {len(recipe_config['targets'])} 个功能页面")
        report("正在准备演示资源与临时注入适配器", "resources")
        if using_verified_recipe:
            actions = [*bound_recipe.startup_steps, *bound_recipe.setup,
                       *(step for target in bound_recipe.targets for step in target.steps)]
            referenced = {value for step in actions for value in (step.label, step.value)}
            referenced.update(pref["value"] for pref in injection.get("preferences", []) if pref["type"] == "file")
            resources = injection.get("resources", [])
            used = [resource for resource in resources if resource.get("kind") != "illustration"
                    or resource.get("delivery") != "gallery" or resource["name"] in referenced]
            if len(used) < len(resources):
                injection = {**injection, "resources": used}
                report(f"已跳过 {len(resources) - len(used)} 张执行配方未引用的相册演示图", "resources")
        if (config.get("scene_mode") and "image_route" not in config
                and any(r.get("kind") == "illustration" for r in injection.get("resources", []))):
            from .fusion import image_routes
            config["image_route"] = image_routes()["active"] or {}
        seeds = materialize(injection, Path(config["source"]), config["commit"], base / "generated",
                            config.get("image_route"), image_history=base.parent)
        for receipt in seeds["manifest"]["images"]:
            if receipt.get("reused_from_job"):
                report(f"已核对并复用本应用历史演示图 · {receipt['name']}", "resources")
        backend = seeds["manifest"]["storage_backend"]
        storage = {"farlon_hive":"通过 Hive 准备截图引导", "shared_preferences":"通过 SharedPreferences 写入演示数据",
                   "none":"本次无需写入应用存储"}[backend]
        report(f"已准备 {len(seeds['media'])} 份演示素材 · {storage}")
        config.pop("capture_overlay", None)
        for field in ("agent_project", "agent_job", "agent_context"):
            config.pop(field, None)
        config.update(recipe=recipe_config,demo=seeds["demo"],media=seeds["media"],adapter_text=seeds["adapter_text"],gallery=seeds.get("gallery",[]))
        save(bundle/"injection_plan.json",dict(decision=injection,manifest=seeds["manifest"]))
    recipe = Recipe.model_validate(config["recipe"])
    scene_context.prepare(config, recipe, injection, report)
    patch = capture_source_patch(config, patch)
    if recipe.startup_patch:
        paths = [item.path for item in (patch, *patch.additional) if item.startup_strategy]
        report(f"已核对截图专用首启源码补丁 · {recipe.startup_patch} · {'、'.join(paths)}", "analysis")
    if patch and any(item.demo_strategy for item in (patch, *patch.additional)):
        report("已核对应用内置样例及空数据保护条件，将在设备上验收可见结果", "resources")
    if recipe.startup_steps:
        report(f"已接收 {len(recipe.startup_steps)} 个设备首启步骤，完成后核验业务入口", "analysis")
    album = set(config.get("gallery") or ()) & set(config.get("media") or {})
    picks = dict.fromkeys(action.label for action in [*recipe.startup_steps, *recipe.setup, *(step for target in recipe.targets for step in target.steps)]
                          if action.kind == "pick_image")
    missing = [name for name in picks if name not in album]
    if missing:
        report("选图步骤与本批素材清单不匹配", "resources")
        raise ValueError(f"选图引用缺少已准备的相册素材：{'、'.join(missing)}")
    if picks:
        report(f"已核对 {len(picks)} 张路线引用的相册原图 · {'、'.join(picks)}", "resources")
    attestation = bundle / "build_attestation.json"
    report("正在检查本地构建产物" if config["mode"] == "source" else "正在归档已有 APK", "build")
    if config["mode"] == "apk" and attestation.is_file() and (bundle / "capture.apk").is_file():
        meta = read(attestation)
        if sha(bundle / "capture.apk") != meta.get("sha256"):
            with build_lock:
                meta = produce(config, bundle, report)
        else:
            report("已校验本批归档的 APK，继续设备验收")
    else:
        with build_lock:
            meta = produce(config, bundle, report)
    _check_package(config, meta)
    if config.get("scene_policy"):
        config["scene_policy"].pop("context", None)
        if context := meta.get("scene_context"):
            bypass = analysis.get("scene_bypass", []) if analysis else []
            config["scene_policy"]["context"] = dict(context, bypass=bypass)
            report(f"场景适配器已编入本批 Debug 包 · {len(context['pages'])} 个入口"
                   + (" · " + "、".join(context['storage']) if context["storage"] else ""))
    if analysis and meta.get("analysis_fingerprint") != analysis["fingerprint"]:
        meta["analysis_fingerprint"] = analysis["fingerprint"]
        save(attestation, meta)
    save(bundle / "capture_plan.json",recipe.model_dump())
    media = []
    for name,digest in config.get("media",{}).items():
        file = bundle/"demo"/name
        if not file.exists() or sha(file)!=digest:
            file.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(Path(config["demo"])/name,file)
            if sha(file)!=digest:
                raise ValueError("排队后演示素材已更改，请重新创建任务")
        media.append(file)
    if media:
        save(bundle/"demo_manifest.json",config["media"])
    summary = recipe.summary or ("本轮采集的功能包括" + "、".join(t.title for t in recipe.targets) + "。")
    report("已识别设备安装包 " + meta["package"])
    save(bundle / "product_profile.json",dict(name=config["name"],summary=summary,
         **({"model":analysis["model"],"profile":analysis["profile"],"platform":analysis["platform_record"],"document_source":analysis["document_source"]} if analysis else {}),
         source_commit=config.get("commit"),apk_sha256=meta["sha256"],
         document=config.get("doc_text",""),targets=[dict(id=t.id,title=t.title,evidence=t.evidence) for t in recipe.targets]))
    config["recipe"] = recipe.model_dump()
    contract = _execution_contract(config, recipe, meta, injection, origin, policy, route_revision,
                                   fallback_options=fallback_options, fallback=fallback)
    config["execution_contract"] = contract
    save(bundle / "execution_contract.json", contract)
    if analysis:
        # Keep the model's original plan available for inspection, but never
        # execute stale injection preferences after selecting an alternate route.
        save(base / "execution-diff.json", {
            "recipe_origin": origin, "repair_policy": policy,
            "model_plan_sha256": _digest(analysis["recipe"]), "plan_sha256": contract["plan_sha256"],
            "model_injection_sha256": _digest(analysis["injection"]), "injection_sha256": contract["injection_sha256"],
            "analysis_fingerprint": analysis["fingerprint"],
            **({"fallback": fallback} if fallback else {}),
        })
        analysis = dict(analysis, injection=injection)
    if trial is None:
        with db() as c:
            c.execute("UPDATE jobs SET config=? WHERE id=?", (json.dumps(config, default=str), job_id))
    if not job["serial"]:
        return mark(job_id,"ready","截图包已就绪，可选择设备继续")
    report("截图包已就绪，等待设备", "device")
    return config, recipe, meta, media, analysis, patch, route_revision


def _capture_attempt(job, config, recipe, meta, media, analysis, patch, route_revision, *, trial=None):
    job_id = job["id"]
    base = trial.root if trial else folder(job)
    bundle = (base if not trial or trial.repaired else folder(job)) / "bundle"
    apk = bundle / "capture.apk"

    def report(msg, stage=None):
        mark(job_id, "running", msg, stage)

    operation = job["operation"]
    serial=job["serial"]
    dedicated_avd = preferences.current()["dedicated_capture_avd"].strip()
    revision = config.get("screenshot_review", {}).get("revision")
    eligible = len(recipe.targets)
    scene_policy = config.get("scene_policy")
    device_path = base / "device.json"
    report("正在连接所选设备", "device")
    transport_events = [event for event in job_events(job_id) if event["stage"] in {"device", "capture"}] if serial.startswith("avd:") else []
    recovered_transport = any(recovery.adb_transport_lost(event["message"]) for event in transport_events)
    previous = read(device_path) if device_path.is_file() else {}
    recovered_transport = recovered_transport or bool(
        serial.startswith("avd:") and previous.get("target") == serial and previous.get("software_rendering")
    )
    if (not recovered_transport and previous
            and any(re.fullmatch(r"adb(?:\.exe)? 退出码 255", event["message"], re.I) for event in transport_events)):
        if previous.get("target") == serial and previous.get("serial"):
            try:
                recovered_transport = not any(item["serial"] == previous["serial"] and item["state"] == "device"
                                              for item in capture.devices())
            except (OSError, ValueError):
                pass
    requested_target = serial
    if serial.startswith('avd:'):
        from .avd import ensure
        serial = ensure(serial[4:], report, guard=lambda: check_cancelled(job_id))
    elif dedicated_avd and re.fullmatch(r"emulator-\d+", serial):
        from .avd import device_targets
        requested_target, = device_targets([serial])
    startup_receipt = None
    if dedicated_avd and requested_target == f"avd:{dedicated_avd}":
        startup_receipt = dict(state="pending", mode="owner_clean_install", avd=dedicated_avd,
                               serial=serial, package=meta["package"], sha256=meta["sha256"],
                               entry=recipe.entry_ready, excludes=recipe.entry_excludes)
    software = bool(recovered_transport and meta.get("probe") == 1)
    environment = {
        "executor": CAPTURE_EXECUTOR_VERSION, "target": job["serial"],
        "software_rendering": software, "clean_install": startup_receipt is not None,
        "device_revision": config.get("device_revision"),
        "injection_sha256": config.get("execution_contract", {}).get("injection_sha256"),
    }
    if (_retake_target(operation) is not None or (trial and not trial.repaired)) and (
            previous.get("serial") != serial or previous.get("environment") != environment):
        raise ValueError("原采集设备或渲染环境已变化，单页补拍已停止，请整组重新采集")
    checkpoints = _capture_keys(recipe, meta["sha256"], config.get("media", {}),
                                config.get("gallery", []), serial, environment, config.get("capture_revisions"), config.get("scene_policy"))
    current = _checked_candidates(base, recipe, checkpoints, operation == "auto", revision=revision)
    if config.get("mode") == "source" and config.get("execution_contract"):
        current = {key: shot for key, shot in current.items()
                   if shot.get("serial") == serial and shot.get("device_verified") is True}
    verified = [current[t.id] for t in recipe.targets if t.id in current]
    if shots(base) != verified:
        preserve_candidates(base)
        save(base/"candidates.json", verified)
    save(device_path, dict(target=job["serial"], serial=serial, software_rendering=software,
                           environment=environment))
    if not trial and operation == "auto" and scene_policy and (len(current) == eligible or
            (len(current) >= 5 and analysis.get("local_plan") == "tabs")):
        selected = scenes.choose(scene_policy, verified)
        if scenes.valid_selection(scene_policy, checkpoints, selected):
            return "rank"
    if operation == "auto" and 4 <= len(current) == eligible and not scene_policy:
        return mark(job_id, "review", f"已恢复 {len(current)} 张校验通过的截图，请审核", "review")
    device = Device(serial,meta)
    device.scene_mode = bool(scene_policy)
    device.capture_tab_labels = config.get("capture_tab_labels") or {}
    device.capture_emulator_permissions = (
        operation == "auto" and config.get("mode") == "source" and meta.get("probe") == 1
        and re.fullmatch(r"emulator-\d+", serial) is not None
    )
    device.report_permission = lambda message: report(message, "capture")
    if patch:
        device.source_lines = patch.runtime_locations()
    if recovered_transport and meta.get("probe") == 1:
        device.software_rendering = True
        report("本批已有模拟器掉线记录，截图包改用 Flutter 软件渲染复验", "device")
    try:
        if config.get("gallery"):
            from .gallery import place
            report("正在准备系统相册原图")
            for name in config["gallery"]:
                device.gallery[name]=place(device,bundle/"demo"/name,job_id)
            save(base/"gallery.json",dict(serial=serial,files=device.gallery))
        welcome_recovered = False
        for attempt in range(3):
            try:
                check_cancelled(job_id)
                install_options = {"startup_receipt": startup_receipt} if startup_receipt is not None else {}
                if (attempt == 0 and operation == "auto" and startup_receipt and analysis and not scene_policy
                        and not revision and not config.get("gallery") and not config.get("rebuild")):
                    resume = _resume_capture_repair(base, config, recipe, device, apk, analysis, environment, current)
                    if resume is not None:
                        install_options["resume"] = resume
                if trial:
                    install_options["trial"] = trial
                result = _capture_targets(job, config, base, recipe, device, apk, media, analysis, current,
                                          checkpoints, serial, report, **install_options)
                if result == "rank":
                    return "rank"
                break
            except capture.PageWaitError as exc:
                if (operation != "auto" or config.get("mode") != "source" or not analysis or welcome_recovered
                        or attempt == 2 or not capture.Device.startup_blocker(exc.screen_labels)
                        or device.advance_capture_welcome() is not True):
                    raise
                welcome_recovered = True
                report("已处理延迟出现的首启页，重新验证入口并重放已验路线", "capture")
            except capture.ForegroundLost as exc:
                automatic_route = operation in {"auto", "install"} or _retake_can_replay(recipe, _retake_target(operation))
                if not automatic_route or attempt == 2:
                    raise
                report(f"{exc}。正在切回目标应用并恢复已验截图（{attempt + 1}/2）", "device")
    except (capture.PageWaitError, PickerError) as exc:
        if trial:
            raise
        if (scene_policy and operation == "auto" and analysis.get("local_plan") and not revision
                and isinstance(exc, capture.PageWaitError) and device.foreground_package() == meta["package"]):
            if device.first_launch_terms():
                raise ValueError(capture.FIRST_LAUNCH_TERMS) from exc
            results = {"passed": list(current), "unavailable": [t.title for t in recipe.targets if t.id not in current],
                       "failed_at": getattr(exc, "target", None), "missing": list(exc.missing)}
            save(base / "local-shortfall.json", {"fingerprint": analysis["fingerprint"], "results": results})
            return True
        snapshot = None
        observed_package = exc.foreground if isinstance(exc, PickerError) else None
        try:
            observed_package = device.foreground_package()
            app_permission = (observed_package in capture.PERMISSION_CONTROLLERS
                              and device.permission_request_owner(observed_package) == meta["package"])
            if observed_package == meta["package"] or app_permission:
                snapshot = getattr(exc, "snapshot", None)
                if not snapshot and not getattr(exc, "scene_failure", False):
                    snapshot = device.adb("exec-out", "screencap", "-p", timeout=8)
                if snapshot:
                    exc.frame = save_failure_frame(base, snapshot)
        except (OSError, ValueError) as frame_error:
            logger.info("Failure screenshot unavailable for %s: %s", job_id, type(frame_error).__name__)
        if isinstance(exc, capture.PageWaitError):
            action = getattr(exc, "action", None)
            previous = getattr(exc, "previous_action", None)
            target_id = getattr(exc, "target", None)
            runtime = None
            exc.observed_foreground = None
            try:
                foreground = observed_package
                exc.observed_foreground = foreground if isinstance(foreground, str) else None
                runtime = device.runtime_failure()
            except (ValueError, OSError):
                pass
            screen, state_labels = capture.screen_state(exc.screen_labels)
            incident = {
                    "target": target_id, "state": screen,
                    "foreground": exc.observed_foreground,
                    "presentation_issue": exc.reason if isinstance(exc, capture.CapturePresentationError) else None,
                    "expected": list(exc.labels),
                    "action": {key: action[key] for key in ("kind", "label", "source_ref", "stable_ref", "within", "anchor", "tap_point", "failure", "before", "expect")
                               if action and key in action},
                    "visible_sources": sorted({label for label in exc.screen_labels if label.startswith("source:")})[:20],
                    "visible": sorted({label for label in exc.screen_labels if not label.startswith("source:") and not re.search(r"\d|[\ue000-\uf8ff]", label)})[:20],
            }
            if exc.unsettled:
                incident["unsettled"] = True
            signature = _digest([meta.get("sha256"), environment, revision, route_revision, incident])
            failure_path = base / "navigation-failure.json"
            prior = read(failure_path) if failure_path.is_file() else {}
            repeated = prior.get("signature") == signature and bool(
                incident["visible"] or incident["visible_sources"] or incident["presentation_issue"]
                or isinstance(exc, capture.BackLeftApp)
            )
            if (not hasattr(exc, "ocr_rows") and not isinstance(runtime, dict) and not repeated and not incident["presentation_issue"]
                    and exc.observed_foreground == meta["package"]):
                try:
                    from .ocr import read_screen
                    if snapshot:
                        exc.ocr_rows = read_screen(snapshot)
                except Exception as ocr_error:
                    logger.info("Navigation OCR unavailable for %s: %s", job_id, type(ocr_error).__name__)
            try:
                save(failure_path, {
                    "at": now(), "package": meta["package"], "serial": serial, "target": target_id,
                    "action": action, "previous_action": previous,
                    "expected": list(exc.labels), "matched": list(exc.matched),
                    "missing": list(exc.missing), "blocked_by": list(exc.blocked_by), "unsettled": exc.unsettled,
                    "candidate_count": exc.candidate_count,
                    "candidates": list(exc.candidates),
                    "presentation_issue": incident["presentation_issue"],
                    "picture_issue": getattr(exc, "picture_issue", None),
                    "visible_labels": [label[:180] for label in dict.fromkeys(exc.screen_labels)][:40],
                    "screen_state": screen, "state_labels": state_labels,
                    "foreground": exc.observed_foreground, "signature": signature,
                    "runtime": runtime if isinstance(runtime, dict) else None,
                    "ocr": getattr(exc, "ocr_rows", []),
                    "frame": getattr(exc, "frame", None),
                })
            except OSError:
                logger.warning("Could not persist navigation evidence for %s", job_id, exc_info=True)
            if isinstance(runtime, dict) and (target_id == "setup" or screen == "loading"):
                save(base / "app-runtime-failure.json", {
                    "at": now(), "serial": serial, "package": meta["package"], **runtime
                })
                raise capture.AppRuntimeError(runtime["summary"]) from exc
            if screen in {"loading", "empty"}:
                report(f"设备仍处于{'加载' if screen == 'loading' else '空列表'}状态 · {'、'.join(state_labels)}", "capture")
            blocker = capture.Device.startup_blocker(exc.screen_labels)
            if blocker:
                report(f"设备仍停在{'首启条款' if blocker == 'consent' else '首启介绍'}，尚未进入业务页面", "capture")
            last = action or previous
            if isinstance(exc, capture.CapturePresentationError):
                report(str(exc), "capture")
            elif getattr(exc, "capture_failed", False):
                report(f"截图验收未通过 · {exc}", "capture")
            elif getattr(exc, "startup_failed", False) and not action:
                report(f"启动页面验收未通过 · {exc}", "capture")
            elif isinstance(exc, capture.BackLeftApp) and action:
                report(f"第 {action['index']} 步 · {exc}；按路线错误处理", "capture")
            elif last:
                label = last["label"] or last["kind"]
                if action and action.get("failure") == "selector_ambiguous":
                    detail = f"找到 {exc.candidate_count} 处匹配控件，无法唯一定位"
                elif action and action.get("failure") == "wrong_source_page":
                    detail = "当前页面不满足操作前置条件，未发送点击"
                else:
                    detail = ("未定位到操作控件" if action and action.get("failure") == "selector_missing"
                              else "操作已发送，未观察到目标页面")
                report(f"{detail} · 第 {last['index']} 步 · {label}", "capture")
        if isinstance(exc, PickerError):
            save(base / "picker-failure.json", {
                "at": now(), "frame": getattr(exc, "frame", None),
                "target": getattr(exc, "target", None), "action": getattr(exc, "action", None),
                "stage": exc.stage, "file": exc.asset, "foreground_package": exc.foreground,
                "picker_control_ids": list(exc.controls),
            })
        startup_blocker = None
        if isinstance(exc, capture.PageWaitError) and getattr(exc, "target", None) == "setup":
            startup_blocker = capture.Device.startup_blocker(exc.screen_labels)
            if not startup_blocker and device.first_launch_terms():
                startup_blocker = "consent"
        if isinstance(exc, PickerError) and exc.stage != "not_open":
            raise
        marker = base / "device-feedback.json"
        feedback = read(marker) if marker.is_file() else {}
        # Older feedback used a different executor. Its budget doesn't prevent
        # a fresh repair of the route that actually ran under this executor.
        exhausted = (feedback.get("execution_recipe") and feedback.get("route_revision") == route_revision
                     and feedback.get("completed_rounds", feedback.get("round", 0)) >= REPAIR_LIMIT)
        repeated = isinstance(exc, capture.PageWaitError) and repeated
        repair_policy = config.get("execution_contract", {}).get("repair_policy", "model" if analysis else "manual")
        special_recipe = repair_policy != "model"
        target = next((candidate for candidate in recipe.targets if candidate.id == getattr(exc, "target", None)), None)
        if (analysis and not special_recipe and operation == "auto" and config.get("mode") == "source"
                and target and target.id not in current and not revision and observed_package == meta["package"]
                and _request_capture_fallback(config, base, target, exc, device)):
            report(f"「{target.title}」画面未通过，已锁定备用路线并保留已验截图", "capture")
            return True
        escalation = base / "live-repair.json"
        if scene_policy and (repeated or (feedback.get("applied_fingerprint") and
                                         feedback["applied_fingerprint"] == analysis["fingerprint"])):
            exc.repair_exhausted = True
            raise
        if (analysis and not special_recipe and operation == "auto" and config.get("mode") == "source"
                and isinstance(exc, capture.PageWaitError) and (exhausted or repeated)
                and (not escalation.is_file() or read(escalation).get("route_revision") != route_revision)):
            from .live_repair import verify_visible_action
            from .planning import analyze

            report("正在设备上核验失败动作与当前可见控件", "capture")
            repair = verify_visible_action(device, exc, target) if target else None
            if repair and target.id not in current:
                step_index, markers = repair
                route = recipe.model_copy(deep=True)
                steps = next(item.steps for item in route.targets if item.id == target.id)
                steps[step_index].expect = markers
                steps[step_index + 1].before = markers
                preserve_candidates(base)
                save(base / "analysis-before-repair.json", analysis)
                revised = {**analysis, "recipe": route.model_dump(),
                           "compiled_sha256": _digest([route.model_dump(), analysis["injection"]])}
                if revision:
                    revised["screenshot_review_revision"] = revision
                save(base / "analysis.json", revised)
                # The previous pending repair may have failed on a different target.
                save(marker, {**feedback, "fingerprint": "", "round": REPAIR_LIMIT,
                              "completed_rounds": REPAIR_LIMIT, "route_revision": route_revision,
                              "execution_recipe": recipe.model_dump(), "applied_fingerprint": None, "local_repair": True})
                save(escalation, {"route_revision": route_revision, "target": target.id, "verified": markers})
                report("已在设备上核验下一步入口，从现有截图检查点重放修订路线", "capture")
                return True
            try:
                _feedback_for_plan(config, base, device, target, exc, analysis, recipe.model_dump(),
                                   route_revision, current, startup_blocker, live_escalation=True)
                revised = _apply_pending_repair(
                    {**config, "agent_job": job_id, "agent_project": job["project"]}, base, analysis, analyze, report,
                    live_device=(device, lambda: mark(job_id, "running", "智能体正在核验设备页面", "capture")),
                )
            except (OSError, ValueError) as error:
                save(escalation, {"route_revision": route_revision, "error": str(error)[:300]})
                raise ValueError(f"设备现场修订未通过：{error}") from error
            save(escalation, {"route_revision": route_revision, "analysis": revised["fingerprint"]})
            return True
        if repeated:
            report("同一页面和失败动作再次出现，停止重复修订并保留现场", "capture")
            raise ValueError(f"同一页面和失败动作再次出现。{exc}") from exc
        if not analysis or special_recipe or operation != "auto" or exhausted:
            if exhausted:
                report("模型修订次数已用完，保留设备现场和已验截图", "capture")
                exc.repair_exhausted = True
            if startup_blocker == "consent" and not exhausted:
                raise ValueError(capture.FIRST_LAUNCH_TERMS) from exc
            raise
        action = getattr(exc, "action", None) or {}
        if (startup_receipt and startup_receipt.get("state") == "passed" and not revision and not config.get("gallery")
                and target and target.id not in current and action.get("kind") == "tap"
                and action.get("failure") in {"selector_missing", "selector_ambiguous"}
                and action.get("before") and observed_package == meta["package"]):
            try:
                identity = device.capture_process_identity()
                if isinstance(identity, list):
                    exc.resume_identity = {"process": identity, "serial": serial, "environment": environment,
                                           "apk_sha256": meta["sha256"]}
            except (ValueError, OSError):
                pass
        try:
            saved = _feedback_for_plan(config, base, device, target, exc, analysis,
                                       recipe.model_dump(), route_revision, current, startup_blocker)
        except (ValueError, OSError) as evidence_error:
            logger.info("Could not collect device evidence for %s: %s", job_id, type(evidence_error).__name__)
            raise exc from evidence_error
        if not saved:
            raise
        # The pending repair is durable. If its provider is temporarily down,
        # the next worker attempt resumes it before resource generation.
        return True


def _resume_capture_repair(base, config, recipe, device, apk, analysis, environment, current):
    marker = base / "device-feedback.json"
    feedback = read(marker) if marker.is_file() else {}
    identity = feedback.get("resume_identity") or {}
    if (not identity or feedback.get("applied_fingerprint") != analysis["fingerprint"]
            or feedback.get("completed_rounds", 0) >= feedback.get("round", 0)
            or identity.get("environment") != environment or identity.get("serial") != device.cmd[-1]
            or identity.get("apk_sha256") != device.apk_sha
            or _digest(feedback.get("execution_injection")) != (config.get("execution_contract") or {}).get("injection_sha256")):
        return None
    observation = feedback["observation"]
    failed = observation.get("action") or {}
    if (failed.get("failure") not in {"selector_missing", "selector_ambiguous"}
            or failed.get("tap_point") or failed.get("keyboard_retry")
            or type(failed.get("index")) is not int):
        return None
    prior = Recipe.model_validate(feedback["execution_recipe"])
    if recipe.model_dump(exclude={"summary", "targets"}) != prior.model_dump(exclude={"summary", "targets"}):
        return None
    target_index = next((i for i, target in enumerate(recipe.targets) if target.id == observation.get("target")), -1)
    step_index = failed["index"] - 1
    if (not 0 <= target_index < len(prior.targets) or recipe.targets[:target_index] != prior.targets[:target_index]
            or recipe.targets[target_index].id != prior.targets[target_index].id
            or set(current) != {target.id for target in recipe.targets[:target_index]}):
        return None
    old, new = prior.targets[target_index].steps, recipe.targets[target_index].steps
    if not 0 <= step_index < min(len(old), len(new)) or old[:step_index] != new[:step_index]:
        return None
    before, after = old[step_index], new[step_index]
    selectors = {"label", "source_ref", "stable_ref", "match_index", "within", "anchor"}
    if (before == after or before.kind != "tap" or before.reveal
            or not any(marker.startswith("widget:") for marker in before.before or ())
            or before.model_dump(exclude=selectors) != after.model_dump(exclude=selectors)):
        return None
    try:
        if not identity.get("process") or device.capture_process_identity() != identity["process"] or not device.installed_apk_matches(apk):
            return None
        device.foreground()
        device.wait_page(before.before, for_capture=True, timeout=3)
    except (OSError, ValueError):
        return None
    return target_index, step_index


def _request_capture_fallback(config, base, target, failure, device):
    from io import BytesIO

    from PIL import Image, ImageChops, ImageStat

    contract = config.get("execution_contract") or {}
    proposal_sha = contract.get("fallback_options", {}).get(target.id)
    picture_issue = getattr(failure, "picture_issue", None)
    frame = getattr(failure, "frame", None)
    path = base / "capture-fallback.json"
    if (not proposal_sha or contract.get("fallback") or path.is_file() or not frame
            or picture_issue not in {"near_blank", "duplicate"}):
        return False
    try:
        # photograph() already verified the target. Compare the actual frame
        # with a new capture instead of repeating UI Automator's idle wait.
        # Foreground, keyboard and pixel checks still guard the second frame.
        device.foreground()
        if device.keyboard_visible():
            return False
        second = device.adb("exec-out", "screencap", "-p", timeout=8)
        device.foreground()
        with Image.open(BytesIO(failure.snapshot)) as first, Image.open(BytesIO(second)) as current:
            if first.size != current.size:
                return False
            initial, confirmed = capture.thumbnail(first), capture.thumbnail(current)
            if max(ImageStat.Stat(ImageChops.difference(initial, confirmed)).mean) >= 2:
                return False
            if picture_issue == "near_blank" and max(ImageStat.Stat(confirmed).stddev) >= 5:
                return False
    except (OSError, ValueError):
        return False
    save(path, {"from_plan_sha256": contract["plan_sha256"], "from_target": target.id,
                "proposal_sha256": proposal_sha, "picture_issue": picture_issue,
                "reason": failure.reason, "frame": frame})
    return True


def _retake_can_replay(recipe, target_id):
    for target in recipe.targets:
        if not target.ready_labels:
            return False
        if target.id == target_id:
            return True
    return False


def _private_media(config, media, analysis):
    shared = set(config.get("gallery") or ())
    both = {p["value"] for p in analysis["injection"].get("preferences", ()) if p["type"] == "file"} if analysis else set()
    return [p for p in media if p.name not in shared or p.name in both]


def _reach_entry(recipe, device, base, report, *, startup=False):
    previous_action = None
    try:
        if recipe.startup_steps:
            stages = [action.before for action in recipe.startup_steps] + [recipe.entry_ready]
            staged = all(stages) and all(action.kind != "tap_if_present" for action in recipe.startup_steps)
            index = 0
            while index < len(recipe.startup_steps):
                found = index
                if staged:
                    alternatives = [_startup_control(device, action) for action in recipe.startup_steps[index:]] if startup else []
                    options = {}
                    if any(alternatives):
                        options["alternatives"] = alternatives
                    if recipe.entry_excludes:
                        options["excludes"] = recipe.entry_excludes
                    found += device.wait_startup_stage(stages[index:], **options)
                if found == len(recipe.startup_steps):
                    break
                action = recipe.startup_steps[found]
                report(f"首启处理 {found + 1}/{len(recipe.startup_steps)} · {action.label or action.kind}", "capture")
                previous_action = _capture_step(device, action, found + 1, base, "startup")
                index = found + 1
        if recipe.entry_ready:
            report("正在核验应用启动后的入口页面", "capture")
            options = {"startup": startup}
            if recipe.entry_excludes:
                options["excludes"] = recipe.entry_excludes
            device.wait_page(recipe.entry_ready, **options)
            report("启动入口已验收 · " + "、".join(recipe.entry_ready), "capture")
    except capture.PageWaitError as exc:
        exc.target = "setup"
        exc.previous_action = previous_action
        exc.startup_failed = True
        raise
    return previous_action


def _startup_control(device, action):
    evidence = capture.startup_tap_evidence(action)
    if not evidence:
        return ()
    *labels, reference = evidence
    try:
        return (*labels, device.runtime_source_ref(reference))
    except capture.PageWaitError:
        return ()


def _record_repair_replay(base, analysis, report, detail):
    path = base / "device-feedback.json"
    if not analysis or not path.is_file():
        return
    feedback = read(path)
    if (feedback.get("applied_fingerprint") == analysis["fingerprint"]
            and not feedback.get("live_escalation")
            and feedback.get("completed_rounds", 0) < feedback.get("round", 0)):
        feedback["completed_rounds"] = feedback["round"]
        save(path, feedback)
        report(f"设备正在复验第 {feedback['round']}/{REPAIR_LIMIT} 次模型修订 · {detail}", "capture")


def _capture_targets(job, config, base, recipe, device, apk, media, analysis, current, checkpoints, serial, report,
                     *, startup_receipt=None, resume=None, trial=None):
    job_id, operation = job["id"], job["operation"]
    retake_id = _retake_target(operation)
    retake = next((index for index, target in enumerate(recipe.targets, 1) if target.id == retake_id), None)
    if operation not in {"auto", "install"} and retake is None:
        raise ValueError("当前配方已更新，请重新选择补拍目标")
    required = recipe.targets[:retake] if retake is not None else recipe.targets
    replay = all(target.ready_labels for target in required)
    if resume is not None:
        report("已核对同一设备、安装、应用进程和来源页，直接从失败动作继续", "capture")
        _record_repair_replay(base, analysis, report, "沿用已验收的应用进程")
        if startup_receipt is not None:
            startup_receipt.update(state="passed", resumed=True)
            save(base / "clean-startup.json", startup_receipt)
    elif operation in {"auto", "install"} or replay:
        receipt = base / "forced-install.json"
        installed = read(receipt) if config.get("rebuild") and receipt.is_file() else {}
        batch_apk = {"sha256": device.apk_sha, "serial": serial} if config.get("rebuild") else None
        force_install = operation == "install" or bool(batch_apk and installed != batch_apk)
        startup_path = base / "clean-startup.json"
        install_options = {}
        if startup_receipt is not None:
            if startup_receipt["state"] == "pending":
                install_options["clean_install"] = startup_receipt["avd"]
            force_install = False
            startup_receipt.pop("failure", None)
            startup_receipt["state"] = "installing" if install_options else "relaunching"
            save(startup_path, startup_receipt)
        if install_options:
            report(f"正在卸载截图模拟器上的 {device.package} 并干净安装本批 APK", "device")
        else:
            report("正在重新安装本批 APK 并启动应用" if force_install else "正在核对设备 APK 并启动应用", "device")
        try:
            install_note = device.launch(apk, _private_media(config, media, analysis), force_install=force_install, **install_options)
        except (OSError, ValueError) as exc:
            if startup_receipt is not None:
                startup_receipt.update(state="failed", failure={"message": str(exc), "stage": "launch"})
                save(startup_path, startup_receipt)
            raise
        if batch_apk and (force_install or install_options):
            save(receipt, batch_apk)
        if config.get("mode") and isinstance(device.package, str):
            from .cleanup import record_install
            record_install(base, job["serial"], serial, device)
        report(f"已启动 {device.package} · {serial}" + (f" · {install_note} · 已冷启动进程" if isinstance(install_note, str) else ""))
        if startup_receipt is not None:
            startup_receipt["state"] = "launched"
            save(startup_path, startup_receipt)
        if operation == "install":
            return mark(job_id,"attention","应用已启动，可以选择截图目标补拍")
        _record_repair_replay(base, analysis, report, "已启动本轮应用")
        if (config.get("mode") == "source" and analysis and not recipe.entry_ready
                and device.advance_capture_welcome() is True):
            report("已识别并处理截图包首启 Continue 页面，正在验证业务页面", "capture")
        if not replay:
            return mark(job_id,"attention","请按截图计划切换页面并补拍，或完善配方后新建任务")
        previous_action = None
        try:
            previous_action = _reach_entry(recipe, device, base, report,
                                           startup=config.get("mode") == "source" and bool(analysis))
        except (OSError, ValueError) as exc:
            if startup_receipt is not None:
                startup_receipt.update(state="failed", failure={
                    "message": str(exc), "stage": "entry",
                    "visible": list(getattr(exc, "screen_labels", ()))[:40],
                    "missing": list(getattr(exc, "missing", ())),
                })
                save(startup_path, startup_receipt)
            raise
        if startup_receipt is not None and recipe.entry_ready:
            startup_receipt["state"] = "passed"
            save(startup_path, startup_receipt)
        try:
            setup_steps = recipe.setup
            if recipe.setup_ready and setup_steps:
                try:
                    device.wait_page(recipe.setup_ready, timeout=2)
                except capture.PageWaitError:
                    pass
                else:
                    setup_steps = []
                    report("已核验本批演示数据，跳过重复写入", "capture")
            for index, action in enumerate(setup_steps, 1):
                report(f"启动准备 {index}/{len(recipe.setup)} · {action.label or '返回'}", "capture")
                previous_action = _capture_step(device, action, index, base, "setup")
        except (capture.PageWaitError, PickerError) as exc:
            exc.target = "setup"
            if not getattr(exc, "previous_action", None):
                exc.previous_action = previous_action
            raise
    pending = retake if retake is not None else max(
        (index for index, target in enumerate(recipe.targets, 1)
         if target.id not in current), default=0)
    start, resume_step = resume or (0, 0)
    policy = config.get("scene_policy")
    roots = (policy or {}).get("roots", {})
    context = (policy or {}).get("context", {})
    direct = set(context.get("pages", ())) if replay and resume is None else set()
    direct -= {key for key, root in roots.items() if "page" in root}
    direct.difference_update(context.get("bypass", ()))
    attempted, opened = None, None
    failures = {}
    last_error = None
    blocked = False
    if policy:
        # Replay only the dependency groups containing missing/retaken shots.
        needed, missing_positions = set(), []
        for pos in range(pending, 0, -1):
            item = recipe.targets[pos-1]
            missing = item.id not in current and (not trial or item.id in trial.targets)
            if (item.id == retake_id if retake_id else missing):
                needed.add(pos)
                missing_positions.append(pos)
            if pos in needed and item.id not in roots and pos > 1:
                needed.add(pos-1)
        # For a lone missing scene, try the existing business context first.
        # Collapse its dependency group only after observing the actual page.
        if len(missing_positions) == 1 and len(needed) > 1:
            pos = missing_positions[0]
            item = recipe.targets[pos - 1]
            if item.id in direct:
                attempted = item.id
                report(f"{item.title} · 尝试从当前业务入口直达", "capture")
                if device.open_scene(item) is True:
                    opened = item.id
                    needed = {pos}
                else:
                    report(f"{item.title} · 上下文不匹配，恢复原有导航步骤", "capture")
        save(base / "scene-report.json", {"failures": failures})
    for target_index, target in enumerate(recipe.targets[start:], start + 1):
        if target_index > pending or (not replay and target_index != retake):
            continue
        route = roots.get(target.id)
        if policy:
            if target_index not in needed:
                continue
            if route:
                blocked = False
            if blocked and target.id not in direct:
                failures[target.id] = "前置页面不可用"
                continue
            if (not trial and not retake_id and len(current) >= 5 and analysis.get("local_plan") == "tabs"
                    and scenes.valid_selection(policy, checkpoints, scenes.choose(policy, list(current.values())))):
                break
            device.scene_target = target
            device.direct_tab = bool(route and "page" in route)
        restoring = ((operation == "auto" and (target.id in current or (trial and target.id not in trial.targets)))
                     or (retake is not None and target_index < retake))
        action_text = "重放拍摄路线" if retake is not None else "恢复导航并保留已验截图"
        if not restoring:
            action_text = "补拍" if retake is not None else "采集"
        report(f"{action_text} {target_index}/{len(recipe.targets)} · {target.title}", "capture")
        previous_action = None
        try:
            run_steps = replay
            if route and opened != target.id and context.get("pages"):
                device.restore_scene_root()
            direct_hit = opened == target.id
            if target.id in direct and attempted != target.id:
                direct_hit = device.open_scene(target) is True
                if not direct_hit:
                    report(f"{target.title} · 场景未命中，沿用原有页面操作", "capture")
            if direct_hit:
                report(f"{target.title} · 场景直达已核验", "capture")
                run_steps = blocked = False
            elif blocked:
                failures[target.id] = "前置页面不可用"
                continue
            elif route and replay and "entry" in route:
                try:
                    device.wait_page(route["entry"], excludes=recipe.entry_excludes, timeout=2)
                except capture.PageWaitError:
                    device.foreground()
                    report(f"{target.title} · 从已核验的业务入口恢复", "capture")
                    device.launch(apk)
                    device.wait_page(route["entry"], excludes=recipe.entry_excludes, timeout=10)
            elif route and replay:
                point = device.select_tab(route)
                previous_action = {"kind": "tap", "label": route.get("label") or route["page"], "index": 1}
                report(f"{target.title} · " + ("切换主 Tab" if point else "已在目标 Tab"), "capture")
                run_steps = False
            if run_steps and target.steps and target.skip_steps_if_ready and target.ready_labels:
                try:
                    if target.demo_ready:
                        device.wait_target(target, timeout=3)
                    else:
                        device.wait_page(target.ready_labels, excludes=target.ready_excludes, timeout=3)
                except capture.PageWaitError:
                    pass
                else:
                    run_steps = False
                    report(f"{target.title} · 当前页面已通过验收，跳过重复操作", "capture")
            if run_steps:
                first = resume_step if target_index == start + 1 else 0
                for step_index, action in enumerate(target.steps[first:], first + 1):
                    report(f"{target.title} · 操作 {step_index}/{len(target.steps)} · {action.label or '返回'}")
                    previous_action = _capture_step(device, action, step_index, base, target.id)
            if target.ready_labels:
                report(f"{target.title} · 等待页面显示 {target.ready_description}")
            if target.demo_ready:
                report(f"{target.title} · 验收演示内容 {'、'.join(target.demo_ready)}", "capture")
            if restoring:
                device.hide_keyboard()
                device.foreground()
                if target.demo_ready:
                    device.wait_target(target)
                elif target.ready_excludes:
                    device.wait_page(target.ready_labels, excludes=target.ready_excludes)
                else:
                    device.wait_page(target.ready_labels)
                continue
            if trial:
                trial.settle(target, device, report)
                check_cancelled(job_id)
            shot = device.photograph(target, base/"raw",
                                     comparison_files=[base/"raw"/s["file"] for s in current.values()],
                                     comparison_shots=list(current.values()))
            if target.id in direct:
                shot["scene_path"] = "direct" if direct_hit else "fallback"
            if shot.get("demo_unobserved"):
                report(f"{target.title} · 页面已加载，控件树未提供演示标记，按可见内容继续采集 · "
                       + "、".join(shot["demo_unobserved"]), "capture")
            if shot.get("ocr_verified_tab"):
                report(f"{target.title} · 已在实拍图核验底栏标签「{shot['ocr_verified_tab']}」", "capture")
        except (capture.PageWaitError, PickerError) as exc:
            exc.target = target.id
            exc.previous_action = previous_action
            if not restoring and not getattr(exc, "action", None):
                exc.capture_failed = True
            if (not policy or retake_id or isinstance(exc, PickerError)
                    or capture.Device.startup_blocker(exc.screen_labels)):
                raise
            # Never skip over a transport/foreground issue or a failed permission boundary.
            device.foreground()
            # Save the failing frame before moving on. A later successful page
            # is not evidence for repairing this target.
            if not analysis.get("local_plan") and not getattr(exc, "snapshot", None):
                try:
                    frame = device.adb("exec-out", "screencap", "-p", timeout=8)
                    if device.foreground_package() == device.package:
                        exc.snapshot = frame
                except (OSError, ValueError):
                    pass
            exc.scene_failure = True
            last_error = exc
            failures[target.id] = agent.redact(str(exc))[:220]
            save(base / "scene-report.json", {"failures": failures})
            report(f"{target.title} · 暂不可用，继续其他独立页面", "capture")
            blocked = getattr(exc, "picture_issue", None) != "duplicate"
            continue
        shot["serial"] = serial
        shot["checkpoint"] = checkpoints[target.id]
        if revision := config.get("screenshot_review", {}).get("revision"):
            shot["review_revision"] = revision
        current[target.id] = shot
        save(base/"candidates.json", [current[t.id] for t in recipe.targets if t.id in current])
        report(f"已保存 {target.title} · {shot['width']} × {shot['height']}")
    if policy:
        save(base / "scene-report.json", {"failures": failures})
        selected = scenes.choose(policy, list(current.values()))
        if trial or scenes.valid_selection(policy, checkpoints, selected):
            return "rank"
        if last_error:
            raise last_error
        return mark(job_id, "attention", f"已保留 {len(current)} 张，需补足四张不同画面并覆盖核心功能", "capture")
    complete = set(current) == {target.id for target in recipe.targets}
    mark(job_id,"review" if complete else "attention",f"已采集 {len(current)}/{len(recipe.targets)} 个功能页面",
         "review" if complete else "capture")


def _capture_step(device, action, index, base=None, target=None):
    failure = "selector_missing"
    observed = {"index": index, "kind": action.kind, "label": action.label}
    if action.within:
        observed["within"] = action.within
    if action.source_ref:
        observed["source_ref"] = action.source_ref
    if action.stable_ref:
        observed["stable_ref"] = action.stable_ref
    if action.anchor:
        observed["anchor"] = action.anchor
    result_markers = action.expect or []
    skipped = False
    try:
        if action.skip_if:
            try:
                device.wait_page(action.skip_if, timeout=3)
            except capture.PageWaitError:
                pass
            else:
                skipped = True
                result_markers = action.skip_if
                observed["skipped"] = True
        if not skipped and action.before:
            failure = "wrong_source_page"
            try:
                options = {}
                if target == "startup" and (control := _startup_control(device, action)):
                    options["startup_control"] = control
                device.wait_page(action.before, timeout=3 if action.kind == "tap_if_present" else 8, **options)
            except capture.PageWaitError:
                if action.kind != "tap_if_present":
                    raise
                skipped = True
                result_markers = []
            else:
                observed["before"] = action.before
            failure = "selector_missing"
        point = None if skipped else device.step(action)
        if action.kind == "tap_if_present" and point is None:
            skipped = True
            result_markers = []
        if isinstance(point, tuple):
            observed["tap_point"] = list(point)
        if action.expect and not skipped:
            failure = "import_unconfirmed" if action.kind == "pick_image" else "transition_unconfirmed"
            try:
                device.wait_page(action.expect, timeout=6 if action.retry_on else 10)
            except capture.ForegroundLost as lost:
                if action.kind == "back" and lost.observed in capture.ANDROID_LAUNCHERS:
                    failure = "back_left_app"
                    raise capture.BackLeftApp(action.expect, lost.observed) from lost
                raise
            except capture.PageWaitError as failed:
                # A tap discovered while an editor had focus can still land in
                # the IME dismissal transition on Android. If the source page
                # is unchanged, retry once after the executor has re-resolved
                # the control with the keyboard gone. This is limited to the
                # keyboard-guard path, so ordinary writes and toggles are never
                # repeated automatically.
                if (action.kind in {"tap", "tap_if_present"}
                        and device.keyboard_guard_intervened and action.before):
                    try:
                        device.wait_page(action.before, timeout=2)
                    except capture.PageWaitError:
                        pass
                    else:
                        failure = "transition_unconfirmed"
                        retry_point = device.step(action)
                        observed["keyboard_retry"] = True
                        if isinstance(retry_point, tuple):
                            observed["retry_tap_point"] = list(retry_point)
                        try:
                            device.wait_page(action.expect, timeout=10)
                        except capture.PageWaitError:
                            raise
                        else:
                            result_markers = action.expect
                            failed = None
                if failed is None:
                    pass
                elif not action.retry_on or not all(marker in failed.screen_labels for marker in action.retry_on):
                    raise
                # Never repeat a write, toggle, picker or back operation just
                # because a stale frame still contains one of its old labels.
                if failed is not None and (action.kind not in {"tap", "tap_if_present"} or not action.skip_if):
                    raise
                if failed is not None:
                    try:
                        device.wait_page(action.skip_if, timeout=2)
                    except capture.PageWaitError:
                        failure = "wrong_source_page"
                        device.wait_page(list(dict.fromkeys([*(action.before or ()), *action.retry_on])), timeout=3)
                        failure = "transition_unconfirmed"
                        point = device.step(action)
                        if isinstance(point, tuple):
                            observed["retry_tap_point"] = list(point)
                        device.wait_page(action.expect, timeout=10)
                    else:
                        observed["retry_skipped"] = True
                        result_markers = action.skip_if
        if not skipped and getattr(device, "ocr_fallback_used", False) is True:
            observed["ocr_fallback"] = True
    except (capture.PageWaitError, PickerError) as exc:
        if failure == "selector_missing" and getattr(exc, "candidate_count", 0) > 1:
            failure = "selector_ambiguous"
        exc.action = {**observed, "failure": failure}
        if action.expect:
            exc.action["expect"] = action.expect
        if action.before:
            exc.action["before"] = action.before
        raise
    if action.kind == "tap_if_present":
        observed["skipped"] = point is None
    if base is not None:
        base.mkdir(parents=True, exist_ok=True)
        with (base / "route-trace.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({**observed, "at": now(), "target": target, "verified": result_markers},
                                    ensure_ascii=False) + "\n")
    return observed


def worker(stop):
    pending_failure = None
    next_job = None
    reserved_retry = None
    with (ThreadPoolExecutor(max_workers=2, thread_name_prefix="capture-prepare") as preparation,
          ThreadPoolExecutor(max_workers=2, thread_name_prefix="scene-review") as reviews):
        while not stop.is_set():
            future = None
            try:
                if pending_failure:
                    failed_job, exc = pending_failure
                    _record_failure(failed_job, exc)
                    pending_failure = None
                    status = recovery_status(failed_job["id"])
                    if status and status["category"] == "page" and status["retry_at"]:
                        reserved_retry = failed_job["id"]

                if reserved_retry and get(reserved_retry)["state"] not in {"queued", "waiting"}:
                    reserved_retry = None
                if reserved_retry:
                    row = _claim_next(only=reserved_retry)
                elif next_job:
                    row = _claim_next(device_retry=True)
                    if not row:
                        row, future = next_job
                        next_job = None
                else:
                    row = _claim_next()

                if row:
                    future = future or preparation.submit(_prepare, row)
                    try:
                        if not next_job and not reserved_retry:
                            following = _claim_next()
                            if following:
                                next_job = following, preparation.submit(_prepare, following)
                        result = future.result()
                        if result and not stop.is_set():
                            if isinstance(result[0], dict) and result[0].get("scene_policy"):
                                process(row, result, review_executor=reviews)
                            else:
                                process(row, result)
                    except Exception as exc:
                        pending_failure = row, exc
                    continue
            except sqlite3.Error:
                logger.exception("Workstation queue database is temporarily unavailable")
            wake.wait(1)
            wake.clear()


def delivery_targets(job):
    config = json.loads(job["config"])
    contract = config.get("execution_contract") or {}
    return contract.get("required_targets") or [target["id"] for target in (config.get("recipe") or {}).get("targets", [])]


def _selection_sha(manifest):
    return _digest({
        "plan_sha256": manifest["plan_sha256"],
        "review_revision": manifest.get("review_revision"),
        "screenshots": [[s["target"], s["source_file"], s["sha256"], s["checkpoint"], s["serial"]]
                        for s in manifest["screenshots"]],
    })


def _eligible_shots(job, *, archived=False, trial=None):
    base = trial.root if trial else folder(job)
    config = json.loads(job["config"])
    bundle = (base if not trial or trial.repaired else folder(job)) / ("delivery" if archived else "bundle")
    if bundle.is_symlink():
        raise ValueError("采集目录不能是符号链接")
    recipe, meta, _ = _check_contract(config, bundle)
    contract = config["execution_contract"]
    revision = contract.get("review_revision")
    if archived:
        manifest = read(bundle / "manifest.json")
        if (manifest["run"] != job["id"] or manifest["project"] != job["project"]
                or manifest["plan_sha256"] != contract["plan_sha256"]
                or manifest.get("review_revision") != revision or not manifest.get("approved_at")
                or manifest["selection_sha256"] != _selection_sha(manifest)):
            raise ValueError("已归档清单与本次审核不一致")
        device = {"target": manifest["device_target"], "serial": manifest["serial"],
                  "environment": manifest["environment"]}
        rows = manifest["screenshots"]
    else:
        device = read(base / "device.json")
        rows = shots(base)  # Never include candidates-before-repair.json in the approval pool.
    serial = device.get("serial")
    environment = device.get("environment") or {}
    if (not serial or device.get("target") != job["serial"] or environment.get("target") != job["serial"]
            or environment.get("device_revision") != config.get("device_revision")
            or environment.get("executor") != contract["executor_version"]
            or environment.get("injection_sha256") != contract["injection_sha256"]):
        raise ValueError("采集设备或执行环境已变化，请重新采集")
    keys = _capture_keys(recipe, meta["sha256"], config.get("media", {}), config.get("gallery", []),
                         serial, environment, config.get("capture_revisions"), config.get("scene_policy"))
    targets = {t.id: t for t in recipe.targets}
    seen = set()
    eligible = []
    for index, shot in enumerate(rows, 1):
        target = targets.get(shot.get("target"))
        name = shot.get("source_file" if archived else "file")
        if (not target or shot.get("device_verified") is not True or shot.get("serial") != serial
                or shot.get("review_revision") != revision or shot.get("checkpoint") != keys[target.id]
                or shot.get("title") != target.title or shot.get("evidence", "") != target.evidence
                or not isinstance(name, str) or not re.fullmatch(re.escape(target.id) + r"_[\w-]+\.png", name)):
            continue
        if archived:
            path = f"screenshots/{index:02}-{target.id}.png"
            image = bundle / path
            if (shot["file"] != path or image.parent.is_symlink() or image.is_symlink()
                    or not image.is_file() or sha(image) != shot.get("sha256")):
                raise ValueError("已归档图片校验失败")
            shot = dict(shot, file=name, archived_path=path)
        elif not candidate_path(base, shot):
            continue
        if target.id in seen:
            raise ValueError("同一目标出现多个当前候选，请重新采集")
        seen.add(target.id)
        eligible.append(shot)
    if archived and (len(eligible) != len(rows)
                     or not scenes.valid_selection(contract.get("scene_policy"), targets, eligible)
                     or (contract.get("scene_policy") and
                         manifest.get("required_targets") != [s["target"] for s in eligible])):
        raise ValueError("已归档图未完整覆盖本批目标")
    return eligible


def delivery_candidates(job):
    """Preview/history is deliberately separate from what the operator can approve."""
    if job["state"] not in {"review", "attention", "delivered"}:
        return []
    try:
        return _eligible_shots(job, archived=job["state"] == "delivered")
    except (KeyError, ValueError, OSError, TypeError, AttributeError):
        return []


def _write_delivery_zip(folder_path, tmp):
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as z:
        for path in sorted(folder_path.rglob("*")):
            if path.is_symlink():
                raise ValueError("归档材料不能包含符号链接")
            if path.is_file():
                z.write(path, path.relative_to(folder_path))
    with zipfile.ZipFile(tmp) as z:
        if z.testzip() is not None:
            raise ValueError("素材包压缩校验失败，请重试")


def deliver(job_id, selected, *, confirmed_issues=()):
    with mutex:
        job = get(job_id)
        if job["state"] not in {"review", "attention", "delivered"}:
            raise ValueError("请先完成截图采集")
        base = folder(job)
        config = json.loads(job["config"])
        targets = delivery_targets(job)
        current = delivery_candidates(job)
        items = {s["file"]: s for s in current}
        policy = config.get("execution_contract", {}).get("scene_policy")
        if (not isinstance(selected, (list, tuple))
                or not all(isinstance(name, str) and name in items for name in selected)
                or not scenes.valid_selection(policy, targets, [items[name] for name in selected])):
            if policy:
                raise ValueError("请选取本批 4～5 张不同的已验实拍图，且覆盖核心功能")
            raise ValueError("须选齐本批全部目标，每页一张本轮设备验收通过的不同截图，旧图和缺页不能归档")
        visual = {}
        confirmed = []
        if policy:
            targets = [items[name]["target"] for name in selected]
            if job["state"] != "delivered":
                visual = quality.current(base, current)
                flagged = quality.rejected(visual)
                confirmed = [items[name]["sha256"] for name in selected if items[name]["target"] in flagged]
                if sorted(confirmed) != sorted(confirmed_issues):
                    raise ValueError("选片中有视觉复核标记的问题图，请核对画面后明确确认或改选")
        final = base / "delivery"
        archive = base / "store-assets.zip"
        if job["state"] == "delivered":
            if list(selected) != [s["file"] for s in current]:
                raise ValueError("已归档结果与本次选择不一致，不可覆盖")
            if not archive.is_file() or archive.is_symlink():
                raise ValueError("已归档素材包缺失，请检查存储")
            try:
                with zipfile.ZipFile(archive) as z:
                    if z.read("manifest.json") != (final / "manifest.json").read_bytes() or z.testzip():
                        raise ValueError("已归档素材包与交付目录不一致")
            except (KeyError, zipfile.BadZipFile) as exc:
                raise ValueError("已归档素材包校验失败，请检查存储") from exc
            return
        contract = config["execution_contract"]
        device = read(base / "device.json")
        temp = base / ("export-" + uuid.uuid4().hex)
        tmp = base / ("store-assets-" + uuid.uuid4().hex + ".zip.tmp")
        try:
            (temp / "screenshots").mkdir(parents=True)
            images = []
            for n, name in enumerate(selected, 1):
                shot = items[name]
                src = candidate_path(base, shot)
                if not src:
                    raise ValueError("候选图校验失败，请重新采集")
                rel = f"screenshots/{n:02}-{shot['target']}.png"
                shutil.copyfile(src, temp / rel)
                if sha(temp / rel) != shot["sha256"]:
                    raise ValueError("归档过程中候选图已改变，请重新核对")
                images.append(dict(shot, file=rel, source_file=name))
            for name in ("product_profile.json", "capture_plan.json", "build_attestation.json", "execution_contract.json"):
                shutil.copyfile(base / "bundle" / name, temp / name)
            for name, src in (("demo_manifest.json", base / "bundle/demo_manifest.json"),
                              ("model_analysis.json", base / "analysis.json"),
                              ("injection_plan.json", base / "bundle/injection_plan.json"),
                              ("clean-startup.json", base / "clean-startup.json")):
                if src.is_file() and not src.is_symlink():
                    shutil.copyfile(src, temp / name)
            _check_contract(config, temp)
            if visual:
                save(temp / "visual-review.json", dict(visual, confirmed_issues=confirmed, selected=targets))
            manifest = dict(schema_version=2, project=job["project"], run=job_id,
                            whitepack_batch=config.get("whitepack_batch", ""), approved_at=now(),
                            device_target=job["serial"], serial=device["serial"], environment=device["environment"],
                            review_revision=contract["review_revision"], plan_sha256=contract["plan_sha256"],
                            required_targets=targets, screenshots=images)
            manifest["selection_sha256"] = _selection_sha(manifest)
            save(temp / "manifest.json", manifest)
            _write_delivery_zip(temp, tmp)
            # A crash between publishing the directory and ZIP must never cause
            # the next request to accidentally deliver the previous selection.
            if final.exists():
                if final.is_symlink() or not final.is_dir():
                    raise ValueError("交付目录异常，请人工核对")
                final.rename(base / ("interrupted-delivery-" + uuid.uuid4().hex))
            temp.rename(final)
            os.replace(tmp, archive)
            mark(job_id, "delivered", "素材包已归档", "delivery")
        finally:
            if temp.is_dir() and not temp.is_symlink():
                shutil.rmtree(temp, ignore_errors=True)
            tmp.unlink(missing_ok=True)
        try:
            from .capture_experience import record_delivery
            record_delivery(DATA, base, job_id, config)
        except (ImportError, ValueError, OSError, sqlite3.Error, KeyError, TypeError):
            logger.warning("Could not record approved capture experience for %s", job_id, exc_info=True)
