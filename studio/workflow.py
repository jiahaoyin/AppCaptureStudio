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
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .build import CAPTURE_FLUTTER_VERSION, PROBE_SIGNATURE, flutter_path, identify, produce, restore, source_info
from . import capture, recovery
from .capture import Device
from .common import DATA, ROOT, read, save, sha
from .models import Recipe, feedback_target
from .source_patches import FRAMEIT_SPLASH, HUEFIX_EDITOR, JOINPIX_ENTRY, JOVELLE_ROOT, PAWPAL_APP, TICKMO_HOME, source_patch
from .gallery import PickerError

mutex = threading.RLock()
wake = threading.Event()
logger = logging.getLogger(__name__)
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
        interrupted = c.execute("""
            SELECT j.id, j.operation, r.interruptions
            FROM jobs j LEFT JOIN job_recovery r ON j.id=r.job WHERE j.state='running'
        """).fetchall()
        for row in interrupted:
            job_id = row["id"]
            stage = latest_event(c, job_id)["stage"]
            message = "上次运行中断，可继续执行"
            restart = row["operation"] == "auto" and row["interruptions"] is not None and row["interruptions"] < MAX_RESTARTS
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
        from .fusion import image_routes
        config["image_route"]=image_routes()["active"] or {}
    source = Path(config["source"]).expanduser().resolve()
    config["source"] = str(source)
    if p["mode"] == "source":
        config.update(source_info(source))
        config["sdk"] = str(flutter_path().parent.parent)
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
    if p.get("demo"):
        directory = Path(p["demo"]).resolve()
        if not directory.is_dir():
            raise ValueError("演示素材需要本地目录")
        recipe=Recipe.model_validate(p["recipe"])
        gallery={a.label for a in [*recipe.setup,*(s for t in recipe.targets for s in t.steps)] if a.kind=="pick_image"}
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
    result = []
    if batch.whitepack_batch:
        from .fusion import catalog
        catalog(fresh=True)
    with db() as c:
        for key in keys:
            row = c.execute("SELECT config FROM projects WHERE id=?", (key,)).fetchone()
            if not row:
                raise ValueError("项目不存在，请刷新项目库")
            config = json.loads(row[0])
            initial_state,note = "queued","等待执行"
            try:
                config = inputs(config)
                if batch.whitepack_batch and batch.whitepack_batch not in config.get('platform',{}).get('record',{}).get('batches',[]):
                    raise ValueError("应用已移出所选白包批次，请刷新平台")
            except (ValueError,OSError) as exc:
                initial_state,note = "failed",str(exc)
            if batch.whitepack_batch:config['whitepack_batch']=batch.whitepack_batch
            config["rebuild"] = batch.rebuild
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            job_id = stamp + "-" + uuid.uuid4().hex[:8]
            c.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)",
                      (job_id,key,config["name"],initial_state,note,now(),json.dumps(config),"auto",batch.serial))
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
    conn.execute("UPDATE jobs SET state=?,note=? WHERE id=?", (state,note,job_id))


def mark(job_id, state, note, stage=None):
    with db() as c:
        record_event(c, job_id, state, note, stage)
        if state in {"attention", "review", "ready", "delivered"}:
            c.execute("DELETE FROM job_recovery WHERE job=?", (job_id,))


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
    return feedback_target(item.get("id") or item.get("target", ""), item.get("title", ""),
                           item.get("evidence", ""), item.get("ready", ()))


def requeue(job_id, operation, serial):
    with mutex, db() as c:
        row = get(job_id)
        if row["state"] not in {"attention","failed","ready","review","waiting"}:
            raise ValueError("当前任务状态不支持此操作")
        config = json.loads(row["config"])
        if "commit" not in config and "input_sha" not in config:
            config = inputs(config)
        ids = {t["id"] for t in (config.get("recipe") or {}).get("targets", []) if not is_feedback(t)}
        if operation not in {"auto","install"} and operation not in ids:
            raise ValueError("未知截图目标")
        if operation != "auto" and not serial:
            raise ValueError("请选择设备")
        c.execute("UPDATE jobs SET serial=?,operation=?,config=? WHERE id=?",
                  (serial,operation,json.dumps(config),job_id))
        c.execute("DELETE FROM job_recovery WHERE job=?", (job_id,))
        record_event(c, job_id, "queued", "已重新加入队列", "queue")
    wake.set()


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
        record_event(conn, job_id, "queued", "已通过飞书授权继续执行", "queue")
        return True
    with mutex, db() as c:
        c.execute("BEGIN IMMEDIATE")
        queued = retry_from_approval(job_id, expected_event, conn=c)
    if queued:
        wake.set()
    return queued


def _claim_next():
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
            WHERE j.state='queued' OR (j.state='waiting' AND (
                r.due IS NULL OR r.due<=:current OR
                (r.category='page' AND r.due<=:reservation)))
            ORDER BY
                CASE WHEN j.state='waiting' AND r.category='page' THEN 0 ELSE 1 END,
                CASE WHEN j.state='waiting' AND r.category='page' THEN r.due END,
                j.rowid
            LIMIT 1
        """, {"current": current, "reservation": current + PAGE_RETRY_RESERVATION_SECONDS}).fetchone()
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
        stage = latest_event(c, job_id)["stage"]
        category, message = recovery.classify(exc, stage)
        if category == "unexpected":
            logger.error("Unexpected production error in %s / %s", job_id, stage, exc_info=exc)
        retry = recovery.DELAYS.get(category, ()) if job["operation"] == "auto" else ()
        previous = c.execute("SELECT attempt FROM job_recovery WHERE job=?", (job_id,)).fetchone()
        attempt = previous["attempt"] if previous else 0
        retry_at = None
        if attempt < len(retry):
            seconds = retry[attempt]
            attempt += 1
            retry_at = (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat(timespec="seconds")
        c.execute("INSERT OR IGNORE INTO job_recovery(job) VALUES (?)", (job_id,))
        c.execute("""
            UPDATE job_recovery SET attempt=?, "limit"=?, category=?, stage=?, message=?, retry_at=? WHERE job=?
        """, (attempt, max(attempt, len(retry)), category, stage, message, retry_at, job_id))
        if retry_at:
            if category == "page" and seconds <= PAGE_RETRY_RESERVATION_SECONDS:
                timing = f"{seconds} 秒后优先重试"
            else:
                timing = f"最早 {seconds} 秒后自动重试"
            record_event(c, job_id, "waiting", f"{message}。{timing}（{attempt}/{len(retry)}）", stage)
            return
        built = (folder(job) / "bundle/build_attestation.json").is_file()
        if attempt and retry:
            message = f"已达到自动重试上限。{message}"
        record_event(c, job_id, "attention" if built else "failed", message, stage)


def _capture_keys(recipe, apk_sha, media, gallery, serial):
    def encoded(value):
        return json.dumps(value, sort_keys=True, ensure_ascii=False).encode()

    execution = hashlib.sha256(encoded([apk_sha, media, sorted(gallery), serial,
                                        [action.model_dump() for action in recipe.setup]]))
    checks = {}
    for target in recipe.targets:
        execution.update(encoded(target.model_dump()))
        checks[target.id] = execution.hexdigest()
    return checks


def _checked_candidates(base, recipe, checkpoints, automatic):
    target_ids = {target.id for target in recipe.targets if not is_feedback(target.model_dump())}
    matched = {}
    prior_path = base / "candidates-before-repair.json"
    prior = read(prior_path) if automatic and prior_path.is_file() else []
    for shot in [*prior, *shots(base)]:
        name, target = shot.get("file"), shot.get("target")
        if target not in target_ids or is_feedback(shot) or not isinstance(name, str) or not re.fullmatch(r"[\w-]+\.png", name):
            continue
        if automatic and shot.get("checkpoint") != checkpoints[target]:
            continue
        path = base / "raw" / name
        if not path.is_file() or path.is_symlink() or sha(path) != shot.get("sha256"):
            continue
        matched[target] = shot
    return matched


def _feedback_for_plan(config, base, device, target, failure, analysis):
    from .planning import SENSITIVE, evidence
    from .common import run, tool

    proof = evidence(config)
    observed = device.seed_observations(proof)
    known_labels = {label for labels in proof["screens"].values() for label in labels}
    failure_labels = sorted(known_labels.intersection(getattr(failure, "screen_labels", ())))[:40]
    if not observed["visible_labels"] and not failure_labels and not isinstance(failure, PickerError):
        return False
    observed.update(target=target.id if target else "setup",
                    expected_page=list(target.ready_labels) if target else [],
                    missing=list(getattr(failure, "missing", ())),
                    matched=list(getattr(failure, "matched", ())),
                    blocked_by=list(getattr(failure, "blocked_by", ())),
                    action=getattr(failure, "action", None),
                    previous_action=getattr(failure, "previous_action", None),
                    failure_labels=failure_labels)
    if isinstance(failure, PickerError):
        observed["picker"] = {"stage": failure.stage, "foreground_package": failure.foreground}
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
                snippets.append(snippet[:900])
    observed["initialization_evidence"] = snippets[:3]
    marker = base / "device-feedback.json"
    previous = read(marker) if marker.is_file() else {}
    repair_round = previous.get("round", 1 if previous else 0) + 1
    feedback = {"fingerprint": analysis["fingerprint"], "round": repair_round, "observation": observed}
    save(base / "repair" / f"feedback-{repair_round}.json", feedback)
    save(marker, feedback)
    return True


def _apply_pending_repair(config, base, analysis, analyze, report):
    marker = base / "device-feedback.json"
    if not marker.is_file():
        return analysis
    feedback = read(marker)
    if feedback.get("fingerprint") != analysis["fingerprint"]:
        return analysis
    repair_round = feedback.get("round", 1)
    report(f"根据设备现场与上版配方修正第 {repair_round}/2 轮", "analysis")
    repair_dir = base / "repair" / str(repair_round) if "round" in feedback else base / "repair"
    revised = analyze(dict(config, observations=feedback["observation"],
                           reference_recipe=analysis["recipe"],
                           reference_injection=analysis["injection"],
                           reference_commit=config["commit"]), repair_dir, report)
    if revised["fingerprint"] == analysis["fingerprint"]:
        raise ValueError("模型方案未通过复核：未生成新的配方")
    if revised["recipe"] == analysis["recipe"] and revised["injection"] == analysis["injection"]:
        raise ValueError("模型方案未通过复核：修订结果与当前配方及注入清单相同")
    save(repair_dir / "previous-analysis.json", analysis)
    save(base/"analysis-before-repair.json", analysis)
    active = shots(base)
    backup = base / "candidates-before-repair.json"
    if active:
        previous = read(backup) if backup.is_file() else []
        save(backup, list({shot.get("file", shot.get("target")): shot for shot in [*previous, *active]}.values()))
        save(base/"candidates.json", [])
    save(base/"analysis.json", revised)
    return revised


def process(job):
    while _process_attempt(job):
        job = get(job["id"])


def _verified_recipe(config, injection):
    """Apply a device-verified recipe for the exact application source revision."""
    name = config.get("name", "").casefold().strip()
    if not re.fullmatch(r"[a-z0-9_-]+", name):
        return None
    path = ROOT / "recipes" / "verified" / f"{name}.json"
    if not path.is_file():
        return None
    entry = read(path)
    if entry["commit"] != config.get("commit"):
        return None
    recipe = Recipe.model_validate(entry["recipe"])
    photos = [resource["name"] for resource in injection.get("resources", [])
              if resource.get("delivery") == "gallery"]
    for action in [*recipe.setup, *(step for target in recipe.targets for step in target.steps)]:
        if action.kind == "pick_image" and action.label == "$first_photo":
            if not photos:
                raise ValueError("已核对的截图配方需要一张本批相册原图")
            action.label = photos[0]
    supplemental = entry.get("resources", [])
    if supplemental:
        names = {resource["name"].casefold() for resource in injection.get("resources", [])}
        injection = {**injection, "resources": [*injection.get("resources", []),
                     *(resource for resource in supplemental if resource["name"].casefold() not in names)]}
    return recipe.model_dump(), injection


def _process_attempt(job):
    job_id = job["id"]
    base = folder(job)
    bundle = base / "bundle"
    config = json.loads(job["config"])
    def report(msg, stage=None):
        mark(job_id,"running",msg,stage)
    if config["mode"] == "source":
        config["sdk"] = str(flutter_path().parent.parent)
    patch = source_patch(config)
    analysis=None
    if config.get("fusion_id"):
        from .planning import analyze
        cached=base/"analysis.json"
        report("正在读取源码和平台产品资料", "analysis")
        if patch and patch.path == JOINPIX_ENTRY:
            config["capture_requirements"] = (
                "截图 Debug 入口已从源码接通首页，无需写入协议状态。"
                "拼贴需要至少两张照片，请准备三张风格统一、主体不同的相册原图。"
                "首页 Gallery 直接打开系统选图器。选完首张后才进入应用内选图页。"
            )
        elif patch and patch.path == JOVELLE_ROOT:
            config["capture_requirements"] = "截图入口已处理首启浮层，使用自带角色素材与本地页面，无需注入授权或生成素材。"
        analysis=read(cached) if cached.is_file() else analyze(config,base,report)
        if analysis["commit"]!=config["commit"] or analysis["platform_record"]["feishu_record_id"]!=config["fusion_id"]:
            raise ValueError("已保存分析与该任务的源码或平台记录不一致")
        if patch and patch.path == PAWPAL_APP:
            from .pawpal_recipe import capture_recipe
            recipe_config = capture_recipe()
            injection = {"reason":"截图包使用 Pawpal 内存演示数据","resources":[],"preferences":[]}
            report("已启用 Pawpal 业务页采集配方", "analysis")
        elif patch and patch.path == FRAMEIT_SPLASH:
            from .frameit_recipe import capture_recipe
            injection = analysis["injection"]
            recipe_config = capture_recipe(injection)
            report("已启用 Frameit 源码核对配方 · 系统相册直达编辑页", "analysis")
        elif patch and patch.path == HUEFIX_EDITOR:
            from .huefix_recipe import capture_recipe
            injection = analysis["injection"]
            recipe_config = capture_recipe(injection)
            report("已启用 Huefix 源码核对配方 · 直接定位导入和滤镜控件", "analysis")
        elif patch and patch.path == JOINPIX_ENTRY:
            from .joinpix_recipe import capture_recipe
            injection = {**analysis["injection"], "preferences": [],
                         "reason": "截图专用入口直接进入首页，复用本批拼贴原图。"}
            recipe_config = capture_recipe(injection)
            report("已启用 JoinPix 源码核对配方 · 首页先打开系统选图器", "analysis")
        elif patch and patch.path == JOVELLE_ROOT:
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
            verified = _verified_recipe(config, injection)
            verified_recipe = verified is not None
            if verified_recipe:
                recipe_config, injection = verified
                report("使用已核对且与当前源码提交匹配的采集配方", "analysis")
            else:
                if job["operation"] == "auto" and any(is_feedback(t) for t in analysis["recipe"]["targets"]):
                    report("正在更新旧配方，替换意见反馈截图目标", "analysis")
                    revised = analyze(dict(config, reference_recipe=analysis["recipe"],
                                           reference_injection=analysis["injection"],
                                           reference_commit=config["commit"]), base / "presentation-repair", report)
                    save(base / "presentation-repair" / "previous-analysis.json", analysis)
                    save(cached, revised)
                    analysis = revised
                analysis = _apply_pending_repair(config, base, analysis, analyze, report)
                recipe_config = analysis["recipe"]
                injection = analysis["injection"]
        from .seeding import materialize
        report(f"截图计划已确认，共 {len(recipe_config['targets'])} 个功能页面")
        report("正在准备演示资源与临时注入适配器", "resources")
        seeds=materialize(injection,Path(config["source"]),config["commit"],base/"generated",config.get("image_route"))
        backend = seeds["manifest"]["storage_backend"]
        storage = {"farlon_hive":"通过 Hive 准备截图引导", "shared_preferences":"通过 SharedPreferences 写入演示数据",
                   "none":"本次无需写入应用存储"}[backend]
        report(f"已准备 {len(seeds['media'])} 份演示素材 · {storage}")
        config.update(recipe=recipe_config,demo=seeds["demo"],media=seeds["media"],adapter_text=seeds["adapter_text"],gallery=seeds.get("gallery",[]))
        save(bundle/"injection_plan.json",dict(decision=injection,manifest=seeds["manifest"]))
        with db() as c:
            c.execute("UPDATE jobs SET config=? WHERE id=?",(json.dumps(config,default=str),job_id))
    recipe = Recipe.model_validate(config["recipe"])
    attestation = bundle / "build_attestation.json"
    apk = bundle / "capture.apk"
    report("正在检查本地构建产物" if config["mode"] == "source" else "正在归档已有 APK", "build")
    prior_build = read(attestation) if attestation.is_file() else {}
    patch_signature = patch.signature if patch else None
    if (apk.is_file() and sha(apk) == prior_build.get("sha256")
            and prior_build.get("capture_source_patch") == patch_signature
            and (config["mode"] != "source" or (prior_build.get("probe_signature") == PROBE_SIGNATURE
                 and prior_build.get("flutter", {}).get("frameworkVersion") == CAPTURE_FLUTTER_VERSION))
            and (not analysis or prior_build.get("analysis_fingerprint")==analysis["fingerprint"])):
        meta = prior_build
        report("复用本批次已校验的截图包")
    else:
        meta = produce(config,bundle,report)
        if analysis:
            meta["analysis_fingerprint"]=analysis["fingerprint"]
            save(attestation,meta)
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
    if not job["serial"]:
        return mark(job_id,"ready","截图包已就绪，可选择设备继续")
    operation = job["operation"]
    serial=job["serial"]
    report("正在连接所选设备", "device")
    if serial.startswith('avd:'):
        from .avd import ensure
        serial=ensure(serial[4:],report)
    device = Device(serial,meta)
    save(base/"device.json",dict(target=job["serial"],serial=serial))
    if config.get("gallery"):
        from .gallery import place
        report("正在准备系统相册原图")
        for name in config["gallery"]:
            device.gallery[name]=place(device,bundle/"demo"/name,job_id)
        save(base/"gallery.json",dict(serial=serial,files=device.gallery))
    checkpoints = _capture_keys(recipe, meta["sha256"], config.get("media", {}),
                                config.get("gallery", []), serial)
    current = _checked_candidates(base, recipe, checkpoints, operation == "auto")
    verified = [current[t.id] for t in recipe.targets if t.id in current]
    if shots(base) != verified:
        save(base/"candidates.json", verified)
    eligible = sum(not is_feedback(target.model_dump()) for target in recipe.targets)
    if operation == "auto" and 4 <= len(current) == eligible:
        return mark(job_id, "review", f"已恢复 {len(current)} 张校验通过的截图，请审核", "review")
    try:
        _capture_targets(job, config, base, recipe, device, apk, media, analysis, current, checkpoints, serial, report)
    except (capture.PageWaitError, PickerError) as exc:
        if isinstance(exc, capture.PageWaitError):
            action = getattr(exc, "action", None)
            previous = getattr(exc, "previous_action", None)
            target_id = getattr(exc, "target", None)
            try:
                save(base / "navigation-failure.json", {
                    "at": now(), "package": meta["package"], "serial": serial, "target": target_id,
                    "action": action, "previous_action": previous,
                    "expected": list(exc.labels), "matched": list(exc.matched),
                    "missing": list(exc.missing), "blocked_by": list(exc.blocked_by),
                    "visible_labels": [label[:180] for label in dict.fromkeys(exc.screen_labels)][:40],
                })
            except OSError:
                logger.warning("Could not persist navigation evidence for %s", job_id, exc_info=True)
            last = action or previous
            if last:
                label = last["label"] or last["kind"]
                detail = "未定位到操作控件" if action else "操作已发送，未观察到目标页面"
                report(f"{detail} · 第 {last['index']} 步 · {label}", "capture")
        if isinstance(exc, PickerError):
            save(base / "picker-failure.json", {
                "target": getattr(exc, "target", None), "action": getattr(exc, "action", None),
                "stage": exc.stage, "file": exc.asset, "foreground_package": exc.foreground,
                "picker_control_ids": list(exc.controls),
            })
        if (operation == "auto" and isinstance(exc, capture.PageWaitError)
                and getattr(exc, "target", None) in (None, recipe.targets[0].id)
                and not current and device.first_launch_terms()):
            raise ValueError(capture.FIRST_LAUNCH_TERMS) from exc
        if isinstance(exc, PickerError) and exc.stage != "not_open":
            raise
        marker = base / "device-feedback.json"
        feedback = read(marker) if marker.is_file() else {}
        if patch or not analysis or verified_recipe or operation != "auto" or feedback.get("round", 1 if feedback else 0) >= 2:
            raise
        target = next((candidate for candidate in recipe.targets if candidate.id == getattr(exc, "target", None)), None)
        try:
            saved = _feedback_for_plan(config, base, device, target, exc, analysis)
        except (ValueError, OSError) as evidence_error:
            logger.info("Could not collect device evidence for %s: %s", job_id, type(evidence_error).__name__)
            raise exc from evidence_error
        if not saved:
            raise
        # The pending repair is durable. If its provider is temporarily down,
        # the next worker attempt resumes it before resource generation.
        return True


def _capture_targets(job, config, base, recipe, device, apk, media, analysis, current, checkpoints, serial, report):
    job_id, operation = job["id"], job["operation"]
    retake = next((index for index, target in enumerate(recipe.targets, 1) if target.id == operation), None)
    if retake is not None and is_feedback(recipe.targets[retake - 1].model_dump()):
        raise ValueError("意见反馈页面已从截图目标中排除")
    if operation not in {"auto", "install"} and retake is None:
        raise ValueError("当前配方已更新，请重新选择补拍目标")
    required = recipe.targets[:retake] if retake is not None else recipe.targets
    replay = all(target.ready_labels for target in required)
    if operation in {"auto", "install"} or replay:
        report("正在安装并启动应用")
        private_media=[p for p in media if p.name not in device.gallery]
        if analysis:
            both={p['value'] for p in analysis['injection'].get('preferences',[]) if p['type']=='file'}
            private_media.extend(p for p in media if p.name in device.gallery and p.name in both)
        device.launch(apk,private_media)
        report(f"已启动 {device.package} · {serial}")
        if operation == "install":
            return mark(job_id,"attention","应用已启动，可以选择截图目标补拍")
        if recipe.setup and analysis and device.first_launch_terms():
            raise ValueError(capture.FIRST_LAUNCH_TERMS)
        if not replay:
            return mark(job_id,"attention","请按截图计划切换页面并补拍，或完善配方后新建任务")
        for index, action in enumerate(recipe.setup, 1):
            report(f"启动准备 {index}/{len(recipe.setup)} · {action.label or '返回'}", "capture")
            _capture_step(device, action, index)
    pending = retake if retake is not None else max(
        (index for index, target in enumerate(recipe.targets, 1)
         if target.id not in current and not is_feedback(target.model_dump())), default=0)
    for target_index, target in enumerate(recipe.targets, 1):
        if target_index > pending or (not replay and target_index != retake):
            continue
        excluded = is_feedback(target.model_dump())
        restoring = excluded or (operation == "auto" and target.id in current) or (retake is not None and target_index < retake)
        action_text = "重放拍摄路线" if retake is not None else "恢复导航并保留已验截图"
        if not restoring:
            action_text = "补拍" if retake is not None else "采集"
        report(f"{action_text} {target_index}/{len(recipe.targets)} · {target.title}", "capture")
        previous_action = None
        try:
            if replay:
                for step_index, action in enumerate(target.steps, 1):
                    report(f"{target.title} · 操作 {step_index}/{len(target.steps)} · {action.label or '返回'}")
                    _capture_step(device, action, step_index)
                    previous_action = {"index": step_index, "kind": action.kind, "label": action.label}
            if target.ready_labels:
                report(f"{target.title} · 等待页面显示 {target.ready_description}")
            if restoring:
                device.hide_keyboard()
                if target.ready_excludes:
                    device.wait_page(target.ready_labels, excludes=target.ready_excludes)
                else:
                    device.wait_page(target.ready_labels)
                continue
            shot = device.photograph(target, base/"raw",
                                     comparison_files=[base/"raw"/s["file"] for s in current.values()])
        except (capture.PageWaitError, PickerError) as exc:
            exc.target = target.id
            exc.previous_action = previous_action
            raise
        shot["serial"] = serial
        shot["checkpoint"] = checkpoints[target.id]
        current[target.id] = shot
        save(base/"candidates.json", [current[t.id] for t in recipe.targets if t.id in current])
        report(f"已保存 {target.title} · {shot['width']} × {shot['height']}")
    complete = len(current) >= 4
    mark(job_id,"review" if complete else "attention",f"已采集 {len(current)} 个功能页面",
         "review" if complete else "capture")


def _capture_step(device, action, index):
    try:
        device.step(action)
    except (capture.PageWaitError, PickerError) as exc:
        exc.action = {"index": index, "kind": action.kind, "label": action.label}
        raise


def worker(stop):
    pending_failure = None
    while not stop.is_set():
        try:
            if pending_failure:
                _record_failure(*pending_failure)
                pending_failure = None
            row = _claim_next()
            if row:
                try:
                    process(row)
                except Exception as exc:
                    pending_failure = (row, exc)
                continue
        except sqlite3.Error:
            logger.exception("Workstation queue database is temporarily unavailable")
            wake.wait(1)
            wake.clear()
            continue
        wake.wait(1)
        wake.clear()


def deliver(job_id, selected):
    with mutex:
        job = get(job_id)
        if job["state"] == "delivered":
            return
        if job["state"] not in {"review","attention"}:
            raise ValueError("请先完成截图采集")
        base = folder(job)
        items = {s["file"]:s for s in shots(base) if not is_feedback(s)}
        if len(selected) not in (4,5) or len(set(selected)) != len(selected) or not set(selected)<=items.keys():
            raise ValueError("请选择 4～5 张不同功能或处理效果的当前候选图")
        # Publish a complete folder in a single rename. Interrupted drafts never become deliveries.
        final = base / "delivery"
        if not final.exists():
            temp = base / ("export-" + uuid.uuid4().hex[:8])
            images = temp / "screenshots"
            images.mkdir(parents=True)
            manifest = []
            for n,name in enumerate(selected,1):
                s = items[name]
                src = base / "raw" / name
                if sha(src) != s["sha256"]:
                    raise ValueError("候选图校验失败，请重新采集")
                rel = f"screenshots/{n:02}-{s['target']}.png"
                shutil.copyfile(src,temp/rel)
                manifest.append(dict(s,file=rel))
            for name in ("product_profile.json","capture_plan.json","build_attestation.json"):
                shutil.copyfile(base / "bundle" / name,temp/name)
            if (base/"bundle/demo_manifest.json").exists():
                shutil.copyfile(base/"bundle/demo_manifest.json",temp/"demo_manifest.json")
            for name, src in (("model_analysis.json",base/"analysis.json"),("injection_plan.json",base/"bundle/injection_plan.json")):
                if src.is_file():shutil.copyfile(src,temp/name)
            device=read(base/"device.json") if (base/"device.json").is_file() else {"serial":job["serial"]}
            save(temp/"manifest.json",dict(schema_version=1,project=job["project"],run=job_id,whitepack_batch=json.loads(job["config"]).get("whitepack_batch",""),
                                          device_target=job["serial"],serial=device["serial"],approved_at=now(),screenshots=manifest))
            temp.rename(final)
        archive = base / "store-assets.zip"
        tmp = base / "store-assets.zip.tmp"
        with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_STORED) as z:
            for path in sorted(final.rglob("*")):
                if path.is_file():
                    z.write(path,path.relative_to(final))
        os.replace(tmp,archive)
        mark(job_id,"delivered","素材包已归档", "delivery")
