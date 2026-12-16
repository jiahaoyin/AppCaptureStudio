"""Compile a model's declarative demo plan into data and a Debug-only adapter."""
import base64
import hashlib
import json
import os
import re
import subprocess
from io import BytesIO
from pathlib import Path

from .common import read, run, save, sha, tool


def storage_backend(source, commit):
    git = tool("git")
    spec = run([git,"show",f"{commit}:./pubspec.yaml"],source).decode()
    if re.search(r"(?m)^\s+shared_preferences\s*:", spec):
        return "shared_preferences"
    if re.search(r"(?m)^name:\s*farlon\s*$", spec) and re.search(r"(?m)^\s+hive_ce_flutter\s*:", spec):
        bootstrap = run([git,"show",f"{commit}:./lib/kx7_store/kx7_hive_bootstrap.dart"],source).decode()
        if all(symbol in bootstrap for symbol in ("Kx7HiveBootstrap", "Kx7MetaBoxAccess", "saveCoachSeen", "AppConfig.kx7CoachSeenKey")):
            return "farlon_hive"
    return "none"


def validate_injection(plan, backend):
    """Check the data contract consumed by the resource and adapter builders."""
    from .analysis_evidence import repository_path

    resources = plan.get("resources", [])
    prefs = plan.get("preferences", [])
    if (not isinstance(resources, list) or not isinstance(prefs, list)
            or len(resources) > 20 or len(prefs) > 30):
        raise ValueError("演示素材或注入数量超出范围")
    if any(not isinstance(item, dict) for item in [*resources, *prefs]):
        raise ValueError("演示素材与首选项需要对象数组")
    if prefs and backend == "none":
        raise ValueError("当前构建器没有该应用的存储适配器，请将 preferences 置空并通过内置样例或界面操作准备数据")
    if backend == "farlon_hive" and prefs and prefs != [{"key": "kx7CoachMarksSeen", "type": "bool", "value": True}]:
        raise ValueError("当前 Hive 适配器仅支持 kx7CoachMarksSeen=true，请通过界面操作准备其他业务数据")
    names = set()
    for resource in resources:
        name = resource.get("name")
        if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", name)
                or name.casefold() in names or Path(name).is_reserved() or name.endswith(".")):
            raise ValueError("演示素材文件名无效或重复，请使用唯一的英文文件名")
        names.add(name.casefold())
        kind = resource.get("kind")
        if not isinstance(kind, str) or kind not in {"repo", "illustration", "speech", "text"}:
            raise ValueError(f"素材 {name} 的 kind 需要 repo、illustration、speech 或 text")
        if kind == "repo":
            path = resource.get("source")
            if (not isinstance(path, str) or not repository_path(path.replace("\\", "/"))
                    or Path(path).suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".wav", ".mp3", ".m4a"}):
                raise ValueError(f"素材 {name} 需要仓库内图片或音频的相对路径")
        suffix = Path(name).suffix.lower()
        text = resource.get("text", "")
        if kind == "repo" and Path(path).suffix.lower().replace(".jpeg", ".jpg") != suffix.replace(".jpeg", ".jpg"):
            raise ValueError(f"仓库素材 {name} 必须保留原文件格式，不能仅改扩展名")
        if kind == "illustration" and (suffix != ".png" or not isinstance(text, str) or not 1 <= len(text.strip()) <= 2000):
            raise ValueError(f"生成插图 {name} 需要 PNG 文件名及 1～2000 字的明确素材描述")
        if kind in ("text", "speech"):
            if not isinstance(text, str) or not text.strip() or len(text) > 5000:
                raise ValueError(f"演示素材 {name} 文本缺失或过长")
            if kind == "text" and suffix not in {".txt", ".json", ".md"}:
                raise ValueError(f"演示文本 {name} 扩展名无效")
            if kind == "speech" and suffix != ".wav":
                raise ValueError(f"语音素材 {name} 须使用 .wav")
        if resource.get("delivery") not in (None, "", "gallery"):
            raise ValueError(f"素材 {name} 仅支持 delivery=gallery 或省略该字段")
        if resource.get("delivery") == "gallery" and suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise ValueError(f"系统相册素材 {name} 必须是图片")
    keys = set()
    types = {"string": str, "int": int, "bool": bool, "double": (int, float), "stringList": list, "file": str}
    for pref in prefs:
        key, kind, value = pref.get("key"), pref.get("type"), pref.get("value")
        if (not isinstance(key, str) or not re.fullmatch(r"[\w.:-]{1,80}", key) or key in keys
                or not isinstance(kind, str) or kind not in types or not isinstance(value, types[kind])
                or (kind in {"double", "int"} and isinstance(value, bool))
                or (kind == "int" and not -(2**63) <= value < 2**63)
                or (kind == "stringList" and not all(isinstance(item, str) for item in value))
                or (kind == "file" and value not in {item["name"] for item in resources})):
            raise ValueError(f"演示首选项 {key} 的键名、type、value 或文件引用无法执行，请按实际类型补正")
        keys.add(key)
    try:
        json.dumps(prefs, allow_nan=False)
    except (ValueError, TypeError):
        raise ValueError("演示首选项 value 需要可序列化的 JSON 值") from None


def reuse_illustration(image_history, dest, out, receipt_key):
    """Reuse an identical same-project request with intact, previously prepared bytes."""
    from PIL import Image

    for prior in sorted(image_history.glob("*/generated"), reverse=True):
        if prior == dest or not (prior / "generated.json").is_file():
            continue
        receipt_path = prior / "image-receipts" / f"{receipt_key}.json"
        if not receipt_path.is_file():
            continue
        try:
            receipt = read(receipt_path)
            data = (prior / "media" / out.name).read_bytes()
            if (read(prior / "generated.json")["media"][out.name] != receipt["sha256"]
                    or hashlib.sha256(data).hexdigest() != receipt["sha256"]):
                continue
            with Image.open(BytesIO(data)) as image:
                if image.format != "PNG":
                    continue
                image.verify()
        except (OSError, KeyError, TypeError, ValueError, SyntaxError):
            continue
        out.write_bytes(data)
        return {**receipt, "reused_from_job": receipt.get("reused_from_job") or prior.parent.name}
    return None


def materialize(plan,source,commit,dest,image_route=None, *, image_history=None):
    resources=plan.get('resources',[]);prefs=plan.get('preferences',[])
    if not isinstance(resources,list) or not isinstance(prefs,list) or len(resources)>20 or len(prefs)>30:
        raise ValueError('演示素材或注入数量超出范围')
    dest=Path(dest);media=dest/'media';media.mkdir(exist_ok=True,parents=True)
    backend = storage_backend(source, commit) if prefs else "none"
    validate_injection(plan, backend)
    if image_route is None and any(item.get('kind')=='illustration' for item in resources):
        from .fusion import image_routes
        image_route=image_routes()['active'] or {}
    signature=hashlib.sha256(json.dumps([3,plan,commit,image_route,backend],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    marker=dest/'generated.json'
    if marker.is_file():
        old=read(marker)
        if old['signature']==signature and all((media/n).is_file() and sha(media/n)==h for n,h in old['media'].items()):return old
    assets={}; receipts=[]; gallery=[]
    for item in resources:
        name=item['name'];kind=item['kind']
        out=media/name
        if kind=='repo':
            rel=item['source'].replace('\\','/')
            obj=f'{commit}:./{rel}';git=tool('git')
            if int(run([git,'cat-file','-s',obj],source))>20*1024*1024:raise ValueError('演示素材大于 20 MiB')
            out.write_bytes(run([git,'show',obj],source))
        elif kind=='illustration':
            from .fusion import owner_call
            prompt=item.get('text','')
            if out.suffix.lower()!='.png' or not isinstance(prompt,str) or not 1<=len(prompt.strip())<=2000:
                raise ValueError('生成插图需要 PNG 文件名及明确的素材描述')
            if not image_route or not image_route.get('provider') or not image_route.get('model'):
                raise ValueError(f'演示图 {name} 需要文生图渠道，请在平台生产中配置')
            key=hashlib.sha256(json.dumps([prompt,image_route['provider'],image_route['model'],name]).encode()).hexdigest()
            stamp=dest/'image-receipts'/(key+'.json')
            receipt=read(stamp) if stamp.is_file() else {}
            if not out.is_file() or receipt.get('sha256')!=sha(out):
                receipt = reuse_illustration(image_history, dest, out, key) if image_history else None
                if not receipt:
                    channel = f"{image_route['provider']} / {image_route['model']}"
                    if not image_route.get('ready'):
                        raise ValueError(f"演示图 {name} 的文生图渠道未就绪（{channel}）")
                    try:
                        actual=owner_call(dict(operation='illustration',out=str(out.resolve()),prompt=prompt,
                                               provider=image_route['provider'],model=image_route['model']))
                        receipt=dict(name=name,requested_provider=image_route['provider'],requested_model=image_route['model'],
                                     **actual,sha256=sha(out))
                    except (OSError, ValueError) as exc:
                        raise ValueError(f"演示图 {name}（{channel}）准备失败：{exc}") from exc
                save(stamp,receipt)
            receipts.append(receipt)
        elif kind in ('text','speech'):
            text=item.get('text','')
            if not isinstance(text,str) or not text.strip() or len(text)>5000:raise ValueError('演示素材文本缺失或过长')
            if kind=='text':
                if out.suffix.lower() not in {'.txt','.json','.md'}:raise ValueError('演示文本扩展名无效')
                out.write_text(text,encoding='utf-8')
            else:
                if out.suffix.lower()!='.wav':raise ValueError('语音素材须使用 .wav')
                script="""$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$s=[System.Speech.Synthesis.SpeechSynthesizer]::new()
try {$s.SetOutputToWaveFile($env:ACS_WAVE); $s.Speak($env:ACS_SPEECH)} finally {$s.Dispose()}"""
                run([tool('powershell'),'-NoProfile','-NonInteractive','-EncodedCommand',base64.b64encode(script.encode('utf-16le')).decode()],timeout=90,env={**os.environ,'ACS_WAVE':str(out.resolve()),'ACS_SPEECH':text})
                if out.stat().st_size<100:raise ValueError('语音合成为空')
        else:raise ValueError('不支持的演示资源类型')
        assets[name]=sha(out)
        if item.get('delivery')=='gallery':
            from PIL import Image
            with Image.open(out) as image:
                if image.format not in ('PNG','JPEG','WEBP'):raise ValueError('系统相册素材必须是图片')
                image.verify()
            gallery.append(name)
    adapter='Future<void> prepareCapture() async {}\n'
    if backend == "farlon_hive":
        adapter = """import 'package:farlon/kx7_store/kx7_hive_bootstrap.dart';

Future<void> prepareCapture() async {
  await Kx7HiveBootstrap.init();
  await Kx7MetaBoxAccess().saveCoachSeen(true);
}
"""
    elif backend == "shared_preferences":
        encoded=base64.b64encode(json.dumps(prefs,allow_nan=False).encode()).decode('ascii')
        adapter="""import 'dart:convert';
import 'dart:io';
import 'package:shared_preferences/shared_preferences.dart';
Future<void> prepareCapture() async {
  final store = await SharedPreferences.getInstance();
  final rows = jsonDecode(utf8.decode(base64Decode('__DATA__'))) as List;
  for (final row in rows) {
    final String k = row['key']; final v = row['value'];
    final current = store.get(k);
    if (current != null && current != v) {
      final replaceDemoPath = row['type'] == 'file' && current is String &&
          current.startsWith('${Directory.systemTemp.parent.path}/files/appcapture_demo/');
      final initializeSamples = current is bool && v == false &&
          RegExp('seed|preset|sample|demo', caseSensitive: false).hasMatch(k);
      if (!replaceDemoPath && !initializeSamples && current != '') continue;
    }
    switch (row['type']) {
      case 'string': await store.setString(k, v as String); break;
      case 'int': await store.setInt(k, v as int); break;
      case 'double': await store.setDouble(k, (v as num).toDouble()); break;
      case 'bool': await store.setBool(k, v as bool); break;
      case 'stringList': await store.setStringList(k, List<String>.from(v)); break;
      case 'file':
        final f = File('${Directory.systemTemp.parent.path}/files/appcapture_demo/$v');
        if (!await f.exists()) throw StateError('Missing capture resource: $v');
        await store.setString(k, f.path); break;
    }
  }
}
""".replace('__DATA__',encoded)
    result=dict(signature=signature,adapter_text=adapter,media=assets,demo=str(media.resolve()),gallery=gallery,
                manifest={'assets':assets,'images':receipts,'gallery':gallery,'preference_keys':[p['key'] for p in prefs],
                          'storage_backend':backend})
    save(marker,result);return result
