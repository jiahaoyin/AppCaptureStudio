"""Read the local Fusion application catalogue and call its active model configuration."""
import json
import os
import subprocess
import sys
import re
import time
import threading
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .common import run, tool

BASE='http://127.0.0.1:12345'
OWNER=Path(os.environ.get('APPCAPTURE_FUSION_ROOT', 'D:/Work/LogoGen-Fusion')).resolve()
_catalog_lock=threading.Lock()
_snapshot=None
_expires=0.0
_whitepack_sync_lock=threading.Lock()
_whitepack_sync_task=None
_whitepack_sync_started=0.0


def get(path,params=None):
    url=BASE+path+('?' + urlencode(params) if params else '')
    try:
        with urlopen(url,timeout=20) as response:
            return json.load(response)
    except (OSError,ValueError) as exc:
        raise ValueError(f'LogoGen 接口 {path} 读取失败：{getattr(exc,"code",type(exc).__name__)}') from None


def owner_call(request, *, timeout=345):
    python=OWNER/'.venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if not python.is_file(): raise ValueError('请设置 APPCAPTURE_FUSION_ROOT 为当前 LogoGen 项目目录')
    env={**os.environ,'PYTHONIOENCODING':'utf-8'}
    try:
        response=subprocess.run([str(python),str(Path(__file__).with_name('fusion_runtime.py'))],input=json.dumps(request),
              text=True,encoding='utf-8',cwd=OWNER,capture_output=True,env=env,timeout=timeout,
              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except subprocess.TimeoutExpired:
        raise ValueError('LogoGen 模型请求超时') from None
    if response.returncode:raise ValueError('LogoGen 运行环境未能启动')
    try: result=json.loads(response.stdout.strip().splitlines()[-1])
    except (ValueError,IndexError): raise ValueError('LogoGen 运行环境响应格式错误') from None
    if not result.get('ok'):raise ValueError(result.get('message') or '模型响应异常')
    return result['data']


def channels():
    return [{k:r.get(k) for k in ('key','label','model','ready')} for r in get('/api/settings/apis').get('text',[])]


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


def image_routes():
    from .preferences import current
    details=get('/api/settings/apis')
    pure=[{k:r.get(k) for k in ('provider','label','model','ready')}
          for r in details.get('image',[]) if r.get('provider') in
          {'responses','openai_images','openai_official','p521403','ark'}]
    default=next((r['provider'] for r in details.get('usage',[]) if r.get('stage')=='LOGO 生成'),'')
    override=current()['image_provider']
    route=next((r for r in pure if r['provider']==(override or default)),None)
    return dict(choices=pure, selected=override, platform_default=default, active=route)


def catalog(fresh=False):
    global _snapshot,_expires
    with _catalog_lock:
        if _snapshot and not fresh and time.monotonic()<_expires:return _snapshot
        snap=get('/api/platform/whitepack/snapshot'); rows=[]
        for r in snap.get('rows',[]):
            if r.get('app_name'):
                rows.append({k:r.get(k) for k in ('app_name','feishu_record_id','feishu_duplicate_count','code','package_name','repo_version','branch')})
        batches=batch_action('list',{}).get('batches',[])
        memberships={}
        for batch in batches:
            for name in batch.get('apps',[]):
                memberships.setdefault(app_key(name),[]).append(batch['name'])
        for row in rows:
            row['batches']=memberships.get(app_key(row['app_name']),[])
        _snapshot={'rows':rows,'batches':[{k:b.get(k) for k in ('name','apps','count')} for b in batches],
                   'built_at':snap.get('built_at'),'stale':snap.get('stale')}
        _expires=time.monotonic()+30
        return _snapshot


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
    row=identity(record); meta=get('/api/platform/whitepack/results',{'app_name':row['app_name']})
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
    document=owner_call({'operation':'document','name':row['app_name']}); fallback=meta.get('doc') or {}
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
