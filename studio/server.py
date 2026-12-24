import asyncio
import hashlib
import json
import os
import re
import shutil
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import workflow as flow
from .build import flutter_path, source_info
from .capture import devices
from .common import DATA, ROOT, read, save
from .models import DEFAULT_FLUTTER_VERSION, FLUTTER_VERSIONS, Batch, Project, ScreenshotReview
from . import agent, cleanup, fusion, notifications

UI_DIR = ROOT / "web"
UI_ASSETS = ("appearance.js", "style.css", "app.js", "conversation-components.bundle.js")
UI_ASSET_PATHS = frozenset(f"/{name}" for name in UI_ASSETS)
REVALIDATE = "no-cache, must-revalidate"


@asynccontextmanager
async def lifespan(app):
    DATA.mkdir(parents=True, exist_ok=True)
    with (DATA/"worker.lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        flow.init()
        notifications.init()
        cleanup.init()
        stop = threading.Event()
        thread = threading.Thread(target=flow.worker,args=(stop,),daemon=True)
        notice_thread = threading.Thread(target=notifications.worker,args=(stop,),name="capture-feishu",daemon=True)
        cleanup_thread = threading.Thread(target=cleanup.worker,args=(stop,),name="capture-cleanup",daemon=True)
        catalog_thread = threading.Thread(target=fusion.catalog_worker,args=(stop,),name="capture-catalog",daemon=True)
        agent_thread = threading.Thread(target=agent.worker, args=(stop,), name="capture-agent", daemon=True)
        thread.start()
        notice_thread.start()
        cleanup_thread.start()
        catalog_thread.start()
        agent_thread.start()
        try:
            yield
        finally:
            stop.set()
            flow.wake.set()
            thread.join()
            notice_thread.join()
            cleanup_thread.join()
            catalog_thread.join()
            agent_thread.join()


app = FastAPI(title="AppCapture Studio",lifespan=lifespan,docs_url=None,redoc_url=None)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=["localhost","127.0.0.1","[::1]"])


@app.middleware("http")
async def local_requests(request: Request, next_handler):
    origin = request.headers.get("origin")
    if request.url.path.startswith("/api/agent/") and (
        request.client is None or request.client.host not in {"127.0.0.1", "::1"}
        or request.headers.get("sec-fetch-site") == "cross-site"
    ):
        return JSONResponse({"detail": "应用对话限本机工作站访问"}, 403)
    if request.url.path == "/api/internal/feishu/decision" and request.method == "POST":
        if origin is not None or request.client is None or request.client.host not in {"127.0.0.1","::1"}:
            return JSONResponse({"detail":"审批回调仅接受本地服务"},403)
    elif request.method not in {"GET","HEAD"} and (request.headers.get("x-studio") != "local"
           or (origin and urlparse(origin).netloc != request.headers.get("host"))):
        return JSONResponse({"detail":"请在本机工作站内操作"},403)
    response = await next_handler(request)
    if request.url.path in UI_ASSET_PATHS:
        response.headers["Cache-Control"] = REVALIDATE
    elif request.url.path.startswith("/api/agent/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(ValueError)
@app.exception_handler(OSError)
def bad_input(request, exc):
    return JSONResponse({"detail":str(exc)},400)


@app.get("/api/state")
def state():
    with flow.db() as c:
        projects = [dict(id=r["id"],**json.loads(r["config"])) for r in c.execute("SELECT * FROM projects ORDER BY rowid DESC")]
        jobs = [dict(r) for r in c.execute("""
            SELECT j.id,j.project,j.name,j.state,j.note,j.created,j.serial,
                   COALESCE(e.at,j.created) AS updated_at,e.seq AS event_seq
            FROM jobs j
            LEFT JOIN job_events e ON e.seq=(
                SELECT seq FROM job_events WHERE job=j.id ORDER BY seq DESC LIMIT 1
            )
            ORDER BY j.rowid DESC
        """)]
    return dict(projects=projects,jobs=jobs,root=str(DATA))


@app.get("/api/status")
def status():
    return {"service":"appcapture-studio","version":3}


@app.get("/api/agent/{project}")
def agent_conversation(project: str, after: int = Query(0, ge=0), before: int = Query(0, ge=0),
                       surface: Literal["all", "chat", "activity", "trace"] = "all",
                       turn: str = Query("", max_length=64)):
    result = agent.events(project, after=after, before=before, surface=surface, turn=turn)
    if result is None:
        raise HTTPException(404, "应用不存在")
    return result


@app.get("/api/agent/{project}/events/{event}")
def agent_event(project: str, event: int):
    result = agent.event_content(project, event)
    if result is None:
        raise HTTPException(404, "对话记录不存在")
    return {"content": result}


@app.get("/api/agent/{project}/stream")
async def agent_stream(request: Request, project: str, after: int = Query(0, ge=0),
                       surface: Literal["all", "chat", "activity"] = "all"):
    last = request.headers.get("last-event-id", "")
    if re.fullmatch(r"\d{1,18}", last):
        after = max(after, int(last))
    if await asyncio.to_thread(agent.events, project, after=after, surface=surface) is None:
        raise HTTPException(404, "应用不存在")

    async def events():
        cursor = after
        pending = None
        idle = 0
        while not await request.is_disconnected():
            page = await asyncio.to_thread(agent.events, project, after=cursor, surface=surface)
            if page is None:
                return
            for item in page["events"]:
                cursor = item["id"]
                yield f"id: {cursor}\nevent: message\ndata: {json.dumps(item, ensure_ascii=False)}\n\n"
            if pending != page["pending"]:
                pending = page["pending"]
                yield f"event: pending\ndata: {pending}\n\n"
            idle += 1
            if idle % 10 == 0:
                yield ": heartbeat\n\n"
            if not page["more"]:
                await asyncio.sleep(1)

    return StreamingResponse(events(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


@app.get("/api/agent/{project}/jobs/{job_id}/frame")
def agent_failure_frame(project: str, job_id: str):
    from .common import child, sha

    job = flow.get(job_id)
    if job["project"] != project:
        raise HTTPException(404, "没有本批次的失败截图")
    base = flow.folder(job)
    incident = base / "navigation-failure.json"
    frame = read(incident).get("frame") if incident.is_file() else None
    digest = frame.get("sha256") if isinstance(frame, dict) else None
    if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise HTTPException(404, "没有本批次的失败截图")
    path = child(base, f"failure-frames/{digest}.jpg")
    if not path.is_file() or sha(path) != digest:
        raise HTTPException(404, "失败截图无法校验")
    return FileResponse(path, media_type="image/jpeg")


@app.post("/api/agent/{project}")
def send_agent_message(project: str, message: str = Body(min_length=1, max_length=4000),
                       guidance: bool = Body(False), request_id: str = Body(pattern=r"^[a-zA-Z0-9-]{8,80}$")):
    if not message.strip():
        raise ValueError("请输入消息")
    return {"turn": agent.submit(project, message.strip(), guidance, request_id)}


@app.get("/api/notifications/feishu")
def feishu_settings():
    from . import fusion
    try:
        cfg = fusion.get("/api/platform/dispatch/notifications")
    except ValueError:
        return {"enabled":False,"listener":"unavailable","message":"LogoGen 飞书通知状态暂不可读取。"}
    return {key:cfg[key] for key in ("enabled","listener","message")}


@app.post("/api/internal/feishu/decision", include_in_schema=False)
def feishu_decision(request: Request, job_id: str = Body(), event_id: str = Body(), action: str = Body()):
    scheme, _, token = request.headers.get("Authorization","").partition(" ")
    decision = cleanup.decide if action in {"uninstall", "keep"} else notifications.decide
    outcome = decision(job_id,event_id,action,token) if scheme.lower()=="bearer" else "denied"
    if outcome == "denied":
        return JSONResponse({"detail":"审批凭据无效"},403)
    return {"status":outcome}


@app.get("/api/cleanup")
def cleanup_recent():
    return cleanup.dashboard()


@app.post("/api/cleanup/scan")
def cleanup_scan():
    return {"candidates": cleanup.scan()}


@app.post("/api/cleanup/approve")
def cleanup_approve(ids: list[int] = Body(embed=True)):
    cleanup.approve(ids)
    return {"status": "queued"}


@app.get("/api/fusion")
def fusion_catalog(fresh: bool=False):
    snapshot = fusion.catalog(fresh=fresh, allow_stale=True)
    if snapshot.get("batch_sync_error"):
        return snapshot
    try:
        details = fusion.model_settings(catalog_from_local=snapshot.get("catalog_from_local", False))
        settings = {"channels": fusion.channels(details=details), "images": fusion.image_routes(details=details)}
    except ValueError:
        settings = {"settings_error": "暂时无法读取平台模型配置"}
    upstream = "等待主站连接恢复" if snapshot.get("catalog_from_local") else fusion.refresh_whitepack_if_needed(snapshot, requested=fresh)
    return {**snapshot, **settings, "upstream_sync": upstream}


@app.get("/api/fusion/material-status")
def material_status():
    from .fusion import material_status
    return material_status()


@app.post("/api/fusion/batch")
def manage_batch(action: str=Body(), name: str=Body(), records: list[str]=Body(default=[])):
    from . import fusion
    name=name.strip()
    if action not in ("create","add","remove") or not 1<=len(name)<=80:
        raise ValueError("请填写有效的批次名称和操作")
    before=fusion.catalog(fresh=True)
    if action!="create" and not any(b['name']==name for b in before['batches']):
        raise ValueError("平台批次已变化，请刷新")
    if action!="create" and not records:raise ValueError("请勾选要调整的应用")
    if action=="create" and any(b['name'].casefold()==name.casefold() for b in before['batches']):
        raise ValueError("同名批次已存在")
    names=[fusion.identity(key)['app_name'] for key in dict.fromkeys(records)]
    fusion.batch_action(action,{"name":name,"apps":names})
    after=fusion.catalog(fresh=True)
    item=next((b for b in after['batches'] if b['name']==name),None)
    members={fusion.app_key(v) for v in (item or {}).get('apps',[])}
    if item is None or any((fusion.app_key(n) in members)!=(action!='remove') for n in names):
        raise ValueError("平台批次写后回读不一致，请刷新核对")
    return {"batch":item}


@app.post("/api/settings/production")
def production_settings(image_provider: str=Body(default=None), emulator_path: str=Body(default=None),
                        default_avd: str=Body(default=None), dedicated_capture_avd: str=Body(default=None)):
    from . import fusion, avd, preferences
    values={}
    if image_provider is not None:
        if image_provider and image_provider not in {r['provider'] for r in fusion.image_routes()['choices'] if r['ready']}:
            raise ValueError("所选文生图渠道不可用")
        values["image_provider"]=image_provider
    if any(value is not None for value in (emulator_path, default_avd, dedicated_capture_avd)):
        exe=avd.executable(emulator_path)
        current=preferences.current()
        available=set(avd.saved_names(exe))
        name=current['default_avd'] if default_avd is None else default_avd
        dedicated=current['dedicated_capture_avd'] if dedicated_capture_avd is None else dedicated_capture_avd
        if name and name not in available:raise ValueError("指定 AVD 不在本机列表中")
        if dedicated and dedicated not in available:raise ValueError("专用截图 AVD 不在本机列表中")
        if emulator_path is not None:values['emulator_path']=emulator_path
        values['default_avd']=name
        values['dedicated_capture_avd']=dedicated
    return preferences.update(**values)


@app.post("/api/avds/start")
def start_avd(name: str=Body(embed=True)):
    from .avd import ensure
    return {"name":name,"serial":ensure(name)}


@app.post("/api/fusion/bind")
def bind_record(record: str=Body(),source: str=Body(default=""),sdk: str=Body(default="")):
    from . import fusion
    platform=fusion.context(record,source)
    info=source_info(platform["source"])
    with flow.mutex, flow.db() as c:
        configs=[(r["id"],json.loads(r["config"])) for r in c.execute("SELECT id,config FROM projects")]
        key=next((k for k,p in configs if p.get("fusion_id")==record),None)
        if not key:
            import uuid
            key=uuid.uuid4().hex[:12]
        hint=None
        for row in c.execute("SELECT config FROM jobs WHERE state='delivered' ORDER BY rowid DESC"):
            previous=json.loads(row[0])
            if previous.get("commit")==info["commit"] and Path(previous.get("source","")).resolve()==Path(info["source"]):
                hint=previous.get("recipe")
                break
        config=dict(name=platform["record"]["app_name"],fusion_id=record,mode="source",source=info["source"],
                    source_override=source,sdk_override=sdk,sdk=sdk or platform["sdk"],document="",demo="",adapter="",
                    recipe=None, reference_recipe=hint,reference_commit=info["commit"] if hint else "")
        c.execute("INSERT OR REPLACE INTO projects VALUES (?,?)",(key,json.dumps(config)))
    return {"id":key,"source":info["source"],"document_source":platform["document"].get("source")}


@app.post("/api/import-projects")
def import_projects(projects: list[dict] = Body(embed=True)):
    if not 1 <= len(projects) <= 200:
        raise ValueError("每次导入支持 1～200 项")
    results = []
    with flow.mutex:
        with flow.db() as c:
            known = {os.path.normcase(str(Path(p["source"]).resolve())) for row in c.execute("SELECT config FROM projects")
                     for p in [json.loads(row[0])]}
            linked = {json.loads(row[0]).get("fusion_id") for row in c.execute("SELECT config FROM projects")}
        for item in projects:
            name = str(item.get("name",""))
            try:
                if item.get("fusion_id"):
                    record=item["fusion_id"]
                    if record in linked:
                        results.append(dict(name=name,status="已存在"))
                    else:
                        bind_record(record, str(item.get("source_override") or ""), str(item.get("sdk_override") or ""))
                        linked.add(record)
                        results.append(dict(name=name,status="已接入"))
                    continue
                model = Project.model_validate(item)
                key = os.path.normcase(str(Path(model.source).expanduser().resolve()))
                if key in known:
                    results.append(dict(name=name,status="已存在"))
                    continue
                flow.put_project(model)
                known.add(key)
                results.append(dict(name=name,status="已接入"))
            except (ValueError,OSError) as exc:
                results.append(dict(name=name,status="失败",message=str(exc)))
    return {"results":results}


@app.get("/api/environment")
def environment():
    from . import avd, build_network, preferences
    try:
        connected,error = devices(),""
    except (ValueError,OSError) as exc:
        connected,error = [],str(exc)
    try: virtual=avd.inventory(connected)
    except (ValueError,OSError) as exc:virtual={"profiles":[],"error":str(exc)}
    tools = {"git": shutil.which("git"), "adb": shutil.which("adb"), "构建代理": build_network.status()}
    for version in FLUTTER_VERSIONS:
        try:
            tools[f"Flutter {version}"] = str(flutter_path(version))
        except (ValueError, OSError) as exc:
            tools[f"Flutter {version}"] = str(exc)
    return dict(devices=connected,error=error,avds=virtual,settings=preferences.current(),
                tools=tools,flutter_version=DEFAULT_FLUTTER_VERSION,flutter_versions=FLUTTER_VERSIONS,
                data=str(DATA),free_gb=round(shutil.disk_usage(DATA).free/2**30,1))


@app.post("/api/inspect")
def inspect(source: str = Body(embed=True)):
    info = source_info(source)
    base = Path(info["source"])
    candidates = []
    for path in sorted((base/"lib").rglob("*.dart")):
        if not re.search(r"(?:page|screen)\.dart$", path.name,re.I) or path.stat().st_size > 650000:
            continue
        match = re.search(r"""(?:title|label)\s*:\s*(?:const\s+)?Text\(\s*['"]([^'"\n$]{2,60})['"]""",path.read_text(encoding="utf-8",errors="replace"))
        if match and all(c["title"]!=match[1] for c in candidates):
            candidates.append(dict(id=f"view-{len(candidates)+1}",title=match[1],ready=match[1],
                                   evidence=path.relative_to(base).as_posix(),steps=[]))
        if len(candidates)>=12:
            break
    return dict(**info,candidates=candidates)


@app.post("/api/projects")
def create_project(project: Project):
    return {"id":flow.put_project(project)}


@app.put("/api/projects/{key}")
def edit_project(key: str, project: Project):
    with flow.db() as c:
        if not c.execute("SELECT 1 FROM projects WHERE id=?",(key,)).fetchone():
            raise ValueError("项目不存在")
    return {"id":flow.put_project(project,key)}


@app.post("/api/jobs")
def new_jobs(batch: Batch):
    return {"ids":flow.enqueue(batch)}


def _legacy_archive(job, base):
    """Older approved exports are viewable, never eligible for a new delivery."""
    from .common import child, sha

    directory = base / "delivery"
    if directory.is_symlink():
        return []
    try:
        manifest = read(directory / "manifest.json")
        if (manifest.get("schema_version") != 1 or manifest.get("run") != job["id"]
                or manifest.get("project") != job["project"] or not manifest.get("approved_at")):
            return []
        images = []
        for item in manifest["screenshots"]:
            relative = item["file"]
            if not re.fullmatch(r"screenshots/[0-9]{2}-[a-z][a-z0-9-]{0,39}\.png", relative):
                return []
            image = child(directory, relative)
            original = directory / relative
            if (original.is_symlink() or original.parent.is_symlink()
                    or not image.is_file() or sha(image) != item["sha256"]):
                return []
            images.append(dict(item, file=image.name, archived_path=relative))
        return images
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return []


@app.get("/api/jobs/{key}")
def job_detail(key):
    task = flow.get(key)
    base = flow.folder(task)
    config = json.loads(task["config"])
    job = {k: v for k, v in task.items() if k != "config"}
    review = config.get("screenshot_review", {})
    candidates = flow.delivery_candidates(task)
    legacy_archive = []
    if not candidates and job["state"] == "delivered":
        legacy_archive = _legacy_archive(job, base)
        candidates = legacy_archive
    required = flow.delivery_targets(task)
    progress = [shot for shot in flow.shots(base) if flow.candidate_path(base, shot)] if job["state"] == "running" else []
    candidate_names = {shot.get("file") for shot in candidates}
    previous = []
    if job["state"] != "delivered":
        # A historical image in the UI is evidence to compare, never an
        # interchangeable replacement for a currently deliverable page.
        active_names = candidate_names | {shot.get("file") for shot in progress}
        archived = [shot for shot in [*flow.archived_candidates(base), *flow.shots(base)]
                    if shot.get("file") not in active_names and flow.candidate_path(base, shot)]
        previous = list({shot["target"]: shot for shot in archived}.values())
    eligible = bool(required and job["state"] in {"review", "attention"} and
                    len(required) == len(candidates) == len({shot["sha256"] for shot in candidates}) and
                    set(required) == {shot["target"] for shot in candidates})
    analysis = read(base/"analysis.json") if (base/"analysis.json").is_file() else None
    recipe = config.get("recipe") or (analysis or {}).get("recipe") or {}
    targets = [target for target in recipe.get("targets", []) if not flow.is_feedback(target)]
    attestation = base/"bundle/build_attestation.json"
    build = read(attestation) if attestation.is_file() else {}
    log = base/"build.log"
    tail = ""
    if log.is_file():
        with log.open("rb") as stream:
            size = log.stat().st_size
            stream.seek(max(0,size-32768))
            tail = stream.read(32768).decode("utf-8", errors="replace")
            if size > 32768:
                tail = "仅显示末尾，完整输出见下载文件。\n" + tail.partition("\n")[2]
    with flow.db() as conn:
        queue_position = conn.execute(
            """SELECT count(*) FROM jobs WHERE state='queued' AND rowid <= (SELECT rowid FROM jobs WHERE id=?)""",
            (key,)).fetchone()[0] if job["state"]=="queued" else None
    events = flow.job_events(key)
    receipt = base / "clean-startup.json"
    startup = read(receipt) if receipt.is_file() else {}
    incident = startup.get("failure", {})
    startup_issue = incident.get("message") if startup.get("state") == "failed" else None
    return dict(**job,targets=targets,delivery_targets=required,delivery_eligible=eligible,commit=config.get("commit"),
                summary=recipe.get("summary",""),recipe=recipe,source=config.get("source",""),dirty=config.get("dirty"),
                screenshot_review={k: review[k] for k in ("decision", "note") if k in review},
                previous_shots=previous, progress_shots=progress, legacy_archive=bool(legacy_archive),
                execution_contract=(base / ("delivery" if job["state"] == "delivered" else "bundle") / "execution_contract.json").is_file(),
                has_execution_diff=(base / "execution-diff.json").is_file(),
                startup_issue=startup_issue,
                platform=config.get("platform",{}).get("record"),analysis=analysis,
                recovery=flow.recovery_status(key),feishu=notifications.latest(key),
                events=events,queue_position=queue_position,build_log=tail,has_build_log=log.is_file(),
                sdk=config.get("sdk"),package=build.get("package"),
                flutter_version=config.get("flutter_version", DEFAULT_FLUTTER_VERSION) if config.get("mode") == "source" else None,
                built_flutter_version=(build.get("flutter") or {}).get("frameworkVersion"),
                assets=read(base/"bundle/injection_plan.json").get("manifest",{}) if (base/"bundle/injection_plan.json").is_file() else {},
                source_images=[n for n in read(base/"bundle/demo_manifest.json") if Path(n).suffix.lower() in {".png",".jpg",".jpeg",".webp"}] if (base/"bundle/demo_manifest.json").is_file() else [],
                device=read(base/"device.json") if (base/"device.json").is_file() else None,whitepack_batch=config.get("whitepack_batch",""),
                handoff=read(base/"platform_receipt.json") if (base/"platform_receipt.json").is_file() else None,
                shots=candidates,path=str(base),built=attestation.is_file())


@app.post("/api/jobs/{key}/continue")
def resume(key, operation: str = Body(), serial: str = Body()):
    flow.requeue(key,operation,serial)
    return {"id":key}


@app.post("/api/jobs/{key}/cancel")
def cancel_job(key):
    return {"id": key, "state": flow.cancel(key)}


@app.post("/api/jobs/{key}/review")
def review_job(key: str, review: ScreenshotReview):
    state = flow.review_screenshots(key, review.decision, review.note, review.recipe,
                                   expected_event=review.expected_event)
    return {"id": key, "state": state}


@app.post("/api/jobs/{key}/deliver")
def export(key, files: list[str] = Body(embed=True)):
    flow.deliver(key,files)
    handoff = None
    if json.loads(flow.get(key)["config"]).get("fusion_id"):
        handoff = sync_delivery(key)
    return {"id":key, "handoff":handoff}


@app.post("/api/jobs/{key}/sync")
def sync_delivery(key, confirmed: str = ""):
    from .fusion import app_key, identity
    from .handoff import publish
    job=flow.get(key);cfg=json.loads(job["config"]);base=flow.folder(job)
    if not cfg.get("fusion_id") or job["state"]!="delivered":
        raise ValueError("只有已审核交付的平台任务可以入库")
    with flow.mutex:
        target_ids = flow.delivery_targets(job)
        approved = flow.delivery_candidates(job)
        if (not target_ids or len(approved) != len(target_ids)
                or {shot["target"] for shot in approved} != set(target_ids)):
            raise ValueError("归档缺少完整的本轮执行凭证，旧档仅供查看和下载，不能同步")
        flow.mark(key, "delivered", "正在校验 LogoGen 应用记录", "delivery")
        try:
            row=identity(cfg["fusion_id"],fresh=True)
            if app_key(row["app_name"]) != app_key(cfg["name"]):
                raise ValueError("平台应用名称已变化，请重新核对")
            flow.mark(key, "delivered", "正在将素材交给 LogoGen", "delivery")
            result=publish(job,base,row["app_name"],confirmed)
        except Exception as exc:
            save(base/"platform_receipt.json",{"status":"failed","message":str(exc)[:650]})
            flow.mark(key, "delivered", "素材包已归档，LogoGen 入库待重试", "delivery")
            raise ValueError("本地已交付，平台入库失败："+str(exc)[:500]) from None
        save(base/"platform_receipt.json",result)
        note = "LogoGen 目录有旧截图，等待确认替换" if result["status"] == "conflict" else "LogoGen 已回读校验本批次素材"
        flow.mark(key, "delivered", note, "delivery")
        return result


def _execution_delta(bundle, analysis_path, delta_path):
    from .agent import redact

    record = read(delta_path)
    analyzed = read(analysis_path)
    running = read(bundle / "capture_plan.json")
    if ((record.get("analysis_fingerprint") and record["analysis_fingerprint"] != analyzed.get("fingerprint")) or
            (record.get("plan_sha256") and record["plan_sha256"] != flow._digest(running))):
        raise ValueError("分析或执行计划已更新，请等待新的差异记录")
    decision_path = bundle / "injection_plan.json"
    decision = read(decision_path).get("decision", {}) if decision_path.is_file() else {}
    missing = object()
    changes, omitted = [], 0

    def preview(value):
        if value is missing:
            return "[未设置]"
        text = redact(json.dumps(value, ensure_ascii=False))
        return text if len(text) <= 230 else text[:229] + "…"

    def collect(old, new, path):
        nonlocal omitted
        if old == new:
            return
        if isinstance(old, dict) and isinstance(new, dict):
            for key in sorted(old.keys() | new.keys()):
                collect(old.get(key, missing), new.get(key, missing), path + "." + key)
            return
        if isinstance(old, list) and isinstance(new, list):
            for i in range(max(len(old), len(new))):
                collect(old[i] if i < len(old) else missing, new[i] if i < len(new) else missing, f"{path}[{i}]")
            return
        if len(changes) < 100:
            sensitive_field = re.search(r"(?:api[-_]?key|access[-_]?token|password|secret)$", path, re.I)
            changes.append({"field": redact(path), "analyzed": "[已隐藏]" if sensitive_field else preview(old),
                            "executed": "[已隐藏]" if sensitive_field else preview(new)})
        else:
            omitted += 1

    collect(analyzed.get("recipe", {}), running, "recipe")
    collect(analyzed.get("injection", {}), decision, "injection")
    return {**record, "basis": "校验后的模型方案 → 实际执行方案", "changes": changes, "omitted": omitted}


@app.get("/api/jobs/{key}/file/{name}")
def artifact(key,name):
    job = flow.get(key)
    base = flow.folder(job)
    if name.endswith(".png"):
        if job["state"] == "delivered":
            from .common import child, sha

            for shot in flow.delivery_candidates(job) or _legacy_archive(job, base):
                relative = shot.get("archived_path")
                if relative and name in {shot.get("file"), Path(relative).name}:
                    image = child(base / "delivery", relative)
                    if image.is_file() and sha(image) == shot["sha256"]:
                        return FileResponse(image, media_type="image/png")
            # Do not fall back to mutable working files after approval.
            raise ValueError("归档照片不存在或未通过校验")
        for shot in [*flow.shots(base), *flow.archived_candidates(base)]:
            if shot.get("file") == name and (image := flow.candidate_path(base, shot)):
                return FileResponse(image)
        raise ValueError("产物尚未生成")
    paths = {}
    for file in ("capture.apk", "build_attestation.json", "capture_plan.json",
                 "product_profile.json", "execution_contract.json"):
        location = "delivery" if job["state"] == "delivered" and file != "capture.apk" else "bundle"
        paths[file] = base / location / file
    if name == "execution-diff.json" and (base / name).is_file():
        delivered = job["state"] == "delivered"
        bundle = base / ("delivery" if delivered else "bundle")
        analysis_path = bundle / "model_analysis.json" if delivered else base / "analysis.json"
        return JSONResponse(_execution_delta(bundle, analysis_path, base / name), headers={
            "Content-Disposition": 'attachment; filename="execution-diff.json"', "Cache-Control": "no-store",
        })
    paths["build.log"] = base/"build.log"
    if job["state"]=="delivered":
        paths["store-assets.zip"] = base/"store-assets.zip"
    if name not in paths or not paths[name].is_file():
        raise ValueError("产物尚未生成")
    return FileResponse(paths[name],filename=None if name.endswith(".png") else name)


@app.get("/api/jobs/{key}/source-image/{name}")
def source_image(key: str,name: str):
    from .common import child, sha
    bundle=flow.folder(flow.get(key))/"bundle"
    manifest=bundle/"demo_manifest.json"
    mime={'.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp'}.get(Path(name).suffix.lower())
    if not mime or not manifest.is_file() or name not in read(manifest):
        raise ValueError("本批次没有这张原图")
    file=child(bundle/"demo",name)
    if not file.is_file() or sha(file)!=read(manifest)[name]:
        raise ValueError("批次原图校验失败")
    return FileResponse(file,media_type=mime)


@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/embed", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/index.html", methods=["GET", "HEAD"], include_in_schema=False)
def ui_index():
    html = (UI_DIR / "index.html").read_text(encoding="utf-8-sig")
    for name in UI_ASSETS:
        version = hashlib.sha256((UI_DIR / name).read_bytes()).hexdigest()[:16]
        html = html.replace(f'"/{name}"', f'"/{name}?v={version}"')
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


app.mount("/", StaticFiles(directory=UI_DIR), name="ui")
