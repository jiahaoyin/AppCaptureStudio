import hashlib
import json
import os
import re
import shutil
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import Body, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import workflow as flow
from .build import CAPTURE_FLUTTER_VERSION, flutter_path, source_info
from .capture import devices
from .common import DATA, ROOT, read, save
from .models import Batch, Project
from . import notifications

UI_DIR = ROOT / "web"
UI_ASSETS = ("appearance.js", "style.css", "app.js")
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
        stop = threading.Event()
        thread = threading.Thread(target=flow.worker,args=(stop,),daemon=True)
        notice_thread = threading.Thread(target=notifications.worker,args=(stop,),name="capture-feishu",daemon=True)
        thread.start()
        notice_thread.start()
        try:
            yield
        finally:
            stop.set()
            flow.wake.set()
            thread.join()
            notice_thread.join()


app = FastAPI(title="AppCapture Studio",lifespan=lifespan,docs_url=None,redoc_url=None)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=["localhost","127.0.0.1","[::1]"])


@app.middleware("http")
async def local_requests(request: Request, next_handler):
    origin = request.headers.get("origin")
    if request.url.path == "/api/internal/feishu/decision" and request.method == "POST":
        if origin is not None or request.client is None or request.client.host not in {"127.0.0.1","::1"}:
            return JSONResponse({"detail":"审批回调仅接受本地服务"},403)
    elif request.method not in {"GET","HEAD"} and (request.headers.get("x-studio") != "local"
           or (origin and urlparse(origin).netloc != request.headers.get("host"))):
        return JSONResponse({"detail":"请在本机工作站内操作"},403)
    response = await next_handler(request)
    if request.url.path in UI_ASSET_PATHS:
        response.headers["Cache-Control"] = REVALIDATE
    return response


@app.exception_handler(ValueError)
@app.exception_handler(OSError)
def bad_input(request, exc):
    return JSONResponse({"detail":str(exc)},400)


@app.get("/api/state")
def state():
    with flow.db() as c:
        projects = [dict(id=r["id"],**json.loads(r["config"])) for r in c.execute("SELECT * FROM projects ORDER BY rowid DESC")]
        jobs = [dict(r) for r in c.execute("SELECT id,project,name,state,note,created,serial FROM jobs ORDER BY rowid DESC")]
    return dict(projects=projects,jobs=jobs,root=str(DATA))


@app.get("/api/status")
def status():
    return {"service":"appcapture-studio","version":3}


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
    outcome = notifications.decide(job_id,event_id,action,token) if scheme.lower()=="bearer" else "denied"
    if outcome == "denied":
        return JSONResponse({"detail":"审批凭据无效"},403)
    return {"status":outcome}


@app.get("/api/fusion")
def fusion_catalog(fresh: bool=False):
    from . import fusion
    snapshot = fusion.catalog(fresh=True)
    return {**snapshot,"channels":fusion.channels(),"images":fusion.image_routes(),
            "upstream_sync":fusion.refresh_whitepack_if_needed(snapshot,requested=fresh)}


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
                        default_avd: str=Body(default=None)):
    from . import fusion, avd, preferences
    values={}
    if image_provider is not None:
        if image_provider and image_provider not in {r['provider'] for r in fusion.image_routes()['choices'] if r['ready']}:
            raise ValueError("所选文生图渠道不可用")
        values["image_provider"]=image_provider
    if emulator_path is not None or default_avd is not None:
        exe=avd.executable(emulator_path)
        name=preferences.current()['default_avd'] if default_avd is None else default_avd
        if name and name not in avd.saved_names(exe):raise ValueError("指定 AVD 不在本机列表中")
        if emulator_path is not None:values['emulator_path']=emulator_path
        values['default_avd']=name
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
    from . import avd, preferences
    try:
        connected,error = devices(),""
    except (ValueError,OSError) as exc:
        connected,error = [],str(exc)
    try: virtual=avd.inventory(connected)
    except (ValueError,OSError) as exc:virtual={"profiles":[],"error":str(exc)}
    try:
        flutter = str(flutter_path())
    except (ValueError, OSError) as exc:
        flutter = str(exc)
    return dict(devices=connected,error=error,avds=virtual,settings=preferences.current(),
                tools={"git":shutil.which("git"), f"FVM Flutter {CAPTURE_FLUTTER_VERSION}":flutter, "adb":shutil.which("adb")},
                flutter_version=CAPTURE_FLUTTER_VERSION,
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


@app.get("/api/jobs/{key}")
def job_detail(key):
    job = flow.get(key)
    base = flow.folder(job)
    config = json.loads(job.pop("config"))
    candidates = flow.shots(base)
    if job["state"]=="delivered":
        approved = {s["sha256"] for s in read(base/"delivery/manifest.json")["screenshots"]}
        candidates = [s for s in candidates if s["sha256"] in approved]
    analysis = read(base/"analysis.json") if (base/"analysis.json").is_file() else None
    recipe = config.get("recipe") or (analysis or {}).get("recipe") or {}
    targets = recipe.get("targets", [])
    if job["state"] != "delivered":
        excluded = {target["id"] for target in targets if flow.is_feedback(target)}
        candidates = [shot for shot in candidates if shot["target"] not in excluded and not flow.is_feedback(shot)]
        targets = [target for target in targets if target["id"] not in excluded]
    attestation = base/"bundle/build_attestation.json"
    package = read(attestation).get("package") if attestation.is_file() else None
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
    return dict(**job,targets=targets,commit=config.get("commit"),
                summary=recipe.get("summary",""),source=config.get("source",""),dirty=config.get("dirty"),
                platform=config.get("platform",{}).get("record"),analysis=analysis,
                recovery=flow.recovery_status(key),feishu=notifications.latest(key),
                events=events,queue_position=queue_position,build_log=tail,has_build_log=log.is_file(),
                sdk=config.get("sdk"),package=package,
                assets=read(base/"bundle/injection_plan.json").get("manifest",{}) if (base/"bundle/injection_plan.json").is_file() else {},
                source_images=[n for n in read(base/"bundle/demo_manifest.json") if Path(n).suffix.lower() in {".png",".jpg",".jpeg",".webp"}] if (base/"bundle/demo_manifest.json").is_file() else [],
                device=read(base/"device.json") if (base/"device.json").is_file() else None,whitepack_batch=config.get("whitepack_batch",""),
                handoff=read(base/"platform_receipt.json") if (base/"platform_receipt.json").is_file() else None,
                shots=candidates,path=str(base),built=attestation.is_file())


@app.post("/api/jobs/{key}/continue")
def resume(key, operation: str = Body(), serial: str = Body()):
    flow.requeue(key,operation,serial)
    return {"id":key}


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


@app.get("/api/jobs/{key}/file/{name}")
def artifact(key,name):
    job = flow.get(key)
    base = flow.folder(job)
    paths = {s["file"]:base/"raw"/s["file"] for s in flow.shots(base)}
    for file in ("capture.apk","build_attestation.json","capture_plan.json","product_profile.json"):
        paths[file] = base/"bundle"/file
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
