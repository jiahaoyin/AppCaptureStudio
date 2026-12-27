"""Read the local Fusion application catalogue and call its active model configuration."""
import json
import os
import subprocess
import sys
import re
import time
import threading
from queue import Empty, Queue
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .common import run, tool

LOCAL_BASE = 'http://127.0.0.1:12345'
BASE = os.environ.get('APPCAPTURE_FUSION_URL', '').strip().rstrip('/') or LOCAL_BASE
OWNER=Path(os.environ.get('APPCAPTURE_FUSION_ROOT', 'D:/Work/LogoGen-Fusion')).resolve()
CAPTURE_CATALOG_PATH = "/api/platform/whitepack/capture-catalog"
_catalog_lock=threading.Lock()
_snapshot=None
_expires=0.0
CATALOG_REFRESH_SECONDS = 30
_whitepack_sync_lock=threading.Lock()
_whitepack_sync_task=None
_whitepack_sync_started=0.0


class LogoGenHTTPError(ValueError):
    def __init__(self, path, status):
        self.status = status
        super().__init__(f"LogoGen 接口 {path} 读取失败：{status}")


class LogoGenConnectionError(ValueError):
    pass


def get(path, params=None, *, timeout=20):
    url=BASE+path+('?' + urlencode(params) if params else '')
    try:
        with urlopen(url,timeout=timeout) as response:
            return json.load(response)
    except HTTPError as exc:
        exc.close()
        raise LogoGenHTTPError(path, exc.code) from None
    except OSError as exc:
        raise LogoGenConnectionError(f'LogoGen 接口 {path} 读取失败：{type(exc).__name__}') from None
    except ValueError as exc:
        raise ValueError(f'LogoGen 接口 {path} 响应无法解析：{type(exc).__name__}') from None


def owner_call(request, *, timeout=None, on_delta=None):
    """Share explicit quota windows across queued tasks on the same provider only."""
    from . import recovery, workflow

    channel = None
    if request["operation"] in {"analyze", "rank_scenes"} and request.get("route_fingerprint"):
        channel = ("text", request["route_fingerprint"], request.get("model"))
    elif request["operation"] == "illustration":
        channel = ("image", request["provider"], request.get("model"))
    if channel is None or not (workflow.DATA / "studio.sqlite3").is_file():
        return _owner_request(request, timeout=timeout, on_delta=on_delta)
    key = json.dumps(channel)
    with workflow.db() as conn:
        row = conn.execute("SELECT until_epoch FROM model_cooldown WHERE channel=?", (key,)).fetchone()
    remaining = row[0] - int(time.time()) if row else 0
    if remaining > 0:
        raise ValueError(f"模型额度等待 {remaining} 秒")
    try:
        return _owner_request(request, timeout=timeout, on_delta=on_delta)
    except ValueError as exc:
        seconds = recovery.quota_delay(str(exc))
        if seconds:
            with workflow.db() as conn:
                conn.execute("""INSERT INTO model_cooldown VALUES (?,?) ON CONFLICT(channel)
                                DO UPDATE SET until_epoch=max(until_epoch,excluded.until_epoch)""",
                             (key, int(time.time()) + seconds))
        raise


def _owner_request(request, *, timeout=None, on_delta=None):
    if timeout is None:
        from .fusion_runtime import ANALYSIS_REQUEST_TIMEOUT
        timeout = 2 * ANALYSIS_REQUEST_TIMEOUT + 25 if request["operation"] in {"analyze", "agent_chat"} else 345
    python=OWNER/'.venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if not python.is_file(): raise ValueError('请设置 APPCAPTURE_FUSION_ROOT 为当前 LogoGen 项目目录')
    env={**os.environ,'PYTHONIOENCODING':'utf-8'}
    command = [str(python), str(Path(__file__).with_name('fusion_runtime.py'))]
    options = dict(text=True, encoding="utf-8", cwd=OWNER, env=env,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if on_delta:
        deadline = time.monotonic() + timeout
        lines = Queue()
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, **options) as process:
            def receive():
                for line in process.stdout:
                    lines.put(line)
                lines.put(None)

            threading.Thread(target=receive, daemon=True).start()
            try:
                json.dump({**request, "stream_reply": True}, process.stdin)
                process.stdin.close()
                while True:
                    line = lines.get(timeout=max(0, deadline - time.monotonic()))
                    if line is None:
                        raise ValueError("LogoGen 流式请求未收到最终结果")
                    frame = json.loads(line)
                    if "delta" in frame:
                        on_delta(frame["delta"])
                    elif frame.get("ok"):
                        return frame["data"]
                    else:
                        raise ValueError(frame.get("message") or "模型流式响应异常")
            except Empty:
                raise ValueError("LogoGen 模型请求超时") from None
            finally:
                if process.poll() is None:
                    process.terminate()
    try:
        response=subprocess.run(command,input=json.dumps(request),capture_output=True,timeout=timeout,**options)
    except subprocess.TimeoutExpired:
        raise ValueError('LogoGen 模型请求超时') from None
    if response.returncode:raise ValueError('LogoGen 运行环境未能启动')
    try: result=json.loads(response.stdout.strip().splitlines()[-1])
    except (ValueError,IndexError): raise ValueError('LogoGen 运行环境响应格式错误') from None
    if not result.get('ok'):raise ValueError(result.get('message') or '模型响应异常')
    return result['data']


def model_settings(*, catalog_from_local=False):
    if not catalog_from_local or BASE != LOCAL_BASE:
        try:
            return get("/api/settings/apis", timeout=3)
        except (LogoGenConnectionError, LogoGenHTTPError) as exc:
            if BASE != LOCAL_BASE or isinstance(exc, LogoGenHTTPError) and exc.status != 503:
                raise
    return owner_call({"operation": "capture_model_settings"}, timeout=8)


def channels(*, details=None):
    from .fusion_runtime import text_route_fingerprint

    return [
        {**{k: row.get(k) for k in ("key", "label", "model", "ready")},
         "route_fingerprint": text_route_fingerprint(row)}
        for row in (model_settings() if details is None else details).get("text", [])
    ]


def batch_action(action, payload):
    if action not in {"list","create","add","remove"}:
        raise ValueError("未知批次操作")
    request=Request(BASE+"/api/platform/action/batches."+action,
                    data=json.dumps(payload).encode(),headers={"Content-Type":"application/json"})
    try:
        with urlopen(request,timeout=25) as response:
            result=json.load(response)
    except HTTPError as exc:
        try: message=json.loads(exc.read()).get("detail")
        except ValueError: message=None
        raise ValueError(str(message or f"批次服务 HTTP {exc.code}")[:300]) from None
    except (OSError, ValueError):
        raise ValueError("无法连接平台白包批次服务") from None
    return result.get("result",result)


def app_key(name):
    return "".join(name.split()).casefold()


def material_status():
    """Read the same local completeness indicators as the LogoGen material list."""
    result = {}
    for app in get("/api/apps", {"cloud": "no"})["apps"]:
        key = app_key(app["app"])
        result[key] = {
            "status": app["status"],
            "problems": app.get("problems") or [],
            "has_icon": app.get("has_icon"),
        } if key not in result else {"status": "ambiguous"}
    return result


def image_routes(*, details=None):
    from .preferences import current
    if details is None:
        details = model_settings()
    pure=[{k:r.get(k) for k in ('provider','label','model','ready')}
          for r in details.get('image',[]) if r.get('provider') in
          {'responses','openai_images','openai_official','p521403','ark'}]
    default=next((r['provider'] for r in details.get('usage',[]) if r.get('stage')=='LOGO 生成'),'')
    override=current()['image_provider']
    route=next((r for r in pure if r['provider']==(override or default)),None)
    return dict(choices=pure, selected=override, platform_default=default, active=route)


def _read_catalog():
    connection_warning = ""
    catalog_from_local = False
    try:
        snap = get(CAPTURE_CATALOG_PATH, timeout=3)
    except (LogoGenConnectionError, LogoGenHTTPError) as exc:
        if isinstance(exc, LogoGenHTTPError) and exc.status == 404:
            snap = get("/api/platform/whitepack/snapshot")
            try:
                groups = get("/api/platform/month-batches")
            except LogoGenHTTPError as legacy:
                if legacy.status != 404:
                    raise
                groups = {
                    "months": [], "apps": [], "legacy": [], "source_ready": False,
                    "source_warning": "LogoGen 尚未提供批次接口，当前可按白包应用接入；批次选择暂不可用。",
                }
        elif BASE == LOCAL_BASE and (isinstance(exc, LogoGenConnectionError) or exc.status == 503):
            try:
                snap = owner_call({"operation": "capture_catalog"}, timeout=8)
            except (RuntimeError, OSError, ValueError) as fallback:
                raise ValueError(f"{exc}；主站本地目录也未能读取：{fallback}") from None
            groups = snap.get("groups") if isinstance(snap, dict) else None
            connection_warning = "主站 HTTP 暂不可用，已从 LogoGen 本地快照读取"
            catalog_from_local = True
        else:
            raise
    else:
        groups = snap.get("groups") if isinstance(snap, dict) else None
    if not isinstance(snap, dict) or not isinstance(snap.get("rows"), list) or not isinstance(groups, dict) or not all(
        isinstance(groups.get(field), list) for field in ("months", "apps", "legacy")
    ):
        raise ValueError("12345 白包批次返回格式无效")

    batches = groups["legacy"]
    scopes = []
    memberships = {}
    legacy_names = {}
    for batch in batches:
        scopes.append({"id": batch["id"], "name": batch["name"], "group": "历史批次"})
        for app in batch["apps"]:
            key = app_key(app)
            memberships.setdefault(key, []).append(batch["id"])
            legacy_names.setdefault(key, []).append(batch["name"])
    labels = {}
    if groups.get("source_ready"):
        for month in groups["months"]:
            key, label = month["month"], month["label"]
            scopes.append({"id": f"month:{key}", "name": label, "group": "归属月份"})
            if key:
                scopes.append({"id": f"unassigned:{key}", "name": "待分批", "group": label})
            for batch in month["batches"]:
                scopes.append({"id": batch["id"], "name": batch["name"], "group": label})
                labels[batch["id"]] = f"{label} / {batch['name']}"
        for app in groups["apps"]:
            if not app.get("in_whitepack") or app.get("conflict"):
                continue
            month, batch_id = app["month"], app["batch_id"]
            member = memberships.setdefault(app_key(app["app_name"]), [])
            member.append(f"month:{month}")
            if batch_id in labels:
                member.append(batch_id)
            elif month:
                member.append(f"unassigned:{month}")
    rows = []
    counts = dict.fromkeys((scope["id"] for scope in scopes), 0)
    source_mismatch = snap.get("source_mismatch")
    for raw in [] if source_mismatch else snap["rows"]:
        if not raw.get("app_name"):
            continue
        row = {key: raw.get(key) for key in ("app_name", "feishu_record_id", "feishu_duplicate_count",
                                             "code", "package_name", "repo_version", "branch")}
        key = app_key(row["app_name"])
        row["batch_ids"] = memberships.get(key, [])
        row["batches"] = legacy_names.get(key, [])
        row["development_batch"] = next((labels[ident] for ident in row["batch_ids"] if ident in labels), "")
        for ident in row["batch_ids"]:
            if ident in counts:
                counts[ident] += 1
        rows.append(row)
    return {
        "rows": rows, "batches": batches,
        "batch_scopes": [{**scope, "count": counts[scope["id"]]} for scope in scopes],
        "batch_synced_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "batch_warning": "；".join(filter(None, (connection_warning, groups.get("source_warning")))),
        "catalog_from_local": catalog_from_local,
        "built_at": None if source_mismatch else snap.get("built_at"), "stale": snap.get("stale"),
    }


def catalog(fresh=False, *, allow_stale=False):
    global _snapshot, _expires
    with _catalog_lock:
        if _snapshot is not None and not fresh and time.monotonic() < _expires:
            return _snapshot
        try:
            snapshot = _read_catalog()
        except (KeyError, TypeError, ValueError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "12345 白包批次返回格式无效"
            if allow_stale and _snapshot is not None:
                return {**_snapshot, "batch_sync_error": message}
            raise ValueError(message) from exc
        _snapshot = snapshot
        _expires = time.monotonic() + CATALOG_REFRESH_SECONDS
        return _snapshot


def catalog_worker(stop):
    while not stop.is_set():
        try:
            catalog()
        except ValueError:
            # Keep the last complete snapshot available to the page during an outage.
            pass
        stop.wait(CATALOG_REFRESH_SECONDS)


def refresh_whitepack_if_needed(snapshot, *, requested=False):
    """Let LogoGen refresh its own upstream snapshot; keep using its saved rows."""
    global _whitepack_sync_task, _whitepack_sync_started
    with _whitepack_sync_lock:
        now = time.monotonic()
        if _whitepack_sync_task:
            try:
                task = get(f"/api/platform/tasks/{_whitepack_sync_task}")
            except ValueError as exc:
                if not str(exc).endswith("：404"):
                    return "等待主站同步回执"
                task = {}
            if task.get("state") in {"queued", "running"}:
                return "正在同步飞书"
            _whitepack_sync_task = None
        needs_sync = not snapshot.get("built_at") or snapshot.get("stale")
        if not needs_sync and not requested:
            return ""
        interval = 60 if requested else 300
        if _whitepack_sync_started and now - _whitepack_sync_started < interval:
            return "等待下次同步" if needs_sync else ""
        _whitepack_sync_started = now
        request = Request(BASE + "/api/platform/action/whitepack.list",
                          data=b'{"probe_apk":false,"refresh_feishu":true}',
                          headers={"Content-Type":"application/json"})
        try:
            with urlopen(request,timeout=8) as response:
                task = json.load(response)["task"]["id"]
            if not isinstance(task, str) or not re.fullmatch(r"[a-f0-9]{32}", task):
                raise ValueError("白包同步任务编号无效")
        except (OSError, ValueError, KeyError, TypeError):
            return "白包同步未能启动"
        _whitepack_sync_task = task
        return "正在同步飞书"


def identity(record,fresh=False):
    rows=catalog(fresh)['rows']; matches=[r for r in rows if r['feishu_record_id']==record and record]
    if len(matches)!=1: raise ValueError('平台记录缺失或重复，请刷新应用目录')
    row=matches[0]; same=[r for r in rows if r['app_name'].casefold().strip()==row['app_name'].casefold().strip()]
    if len(same)!=1 or int(row.get('feishu_duplicate_count') or 0)>1:raise ValueError('平台中有同名记录，请先消歧')
    return row


def resolve_project(directory):
    if not directory:raise ValueError('此应用尚未绑定本地仓库，请填写 Flutter 应用目录')
    path=Path(directory).expanduser().resolve()
    if not path.is_dir():raise ValueError('本地仓库不存在，请核对路径')
    if (path/'pubspec.yaml').is_file() and (path/'lib/main.dart').is_file():return path
    listed=run([tool('git'),'ls-files','-z','--','*pubspec.yaml'],path).decode().split('\0')
    roots=[(path/p).parent for p in listed if p and ((path/p).parent/'lib/main.dart').is_file() and ((path/p).parent/'android').is_dir()]
    if len(roots)!=1:raise ValueError('无法唯一确定 Flutter 应用，请填写含 lib/main.dart 的子目录')
    return roots[0].resolve()


def context(record,override=''):
    row = identity(record)
    document = owner_call({'operation': 'document', 'name': row['app_name']})
    meta = {}
    if not override or not document.get('text'):
        if BASE == LOCAL_BASE:
            meta = owner_call({'operation': 'capture_metadata', 'name': row['app_name'],
                               'record': record, 'need_directory': not override,
                               'need_document': not document.get('text')}, timeout=12)
        else:
            meta = get('/api/platform/whitepack/results', {'app_name': row['app_name']})
    location=override or meta.get('local_repo_directory')
    if not location:
        roots=os.environ.get('APPCAPTURE_REPOS','D:/Work/target-app;D:/SDK-update').split(';')
        name=re.sub(r'[^a-z0-9]','',row['app_name'].casefold());matches=set()
        for root in (Path(v) for v in roots if v and Path(v).is_dir()):
            for directory in [root,*[p for p in root.iterdir() if p.is_dir() and not p.name.startswith('.')]]:
                for candidate in directory.iterdir():
                    if not candidate.is_dir():continue
                    slug=re.sub(r'[^a-z0-9]','',candidate.name.casefold())
                    if slug not in (name,name+'flutter'):continue
                    try:matches.add(resolve_project(candidate))
                    except (ValueError,OSError):pass
        if len(matches)==1:location=str(matches.pop())
    source=resolve_project(location)
    fallback = meta.get('doc') or {}
    if not document.get('text') and fallback.get('text'):
        document={'text':fallback['text'][:6000],'source':'白包 Android 文档','record':record}
    # Use the per-app SDK selected by Flutter tooling when present.
    sdk=''; props=source/'android/local.properties'
    if props.is_file():
        for line in props.read_text(encoding='utf-8-sig',errors='replace').splitlines():
            if line.startswith('flutter.sdk='):
                value=line.partition('=')[2].strip().replace('\\\\','\\').replace('\\:',':')
                if (Path(value)/'bin/flutter.bat').is_file():sdk=value
    return {'record':row,'source':str(source),'sdk':sdk,'document':document}
