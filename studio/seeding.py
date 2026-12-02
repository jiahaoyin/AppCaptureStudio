"""Compile a model's declarative demo plan into data and a Debug-only adapter."""
import base64
import hashlib
import json
import os
import re
import subprocess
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


def materialize(plan,source,commit,dest,image_route=None):
    resources=plan.get('resources',[]);prefs=plan.get('preferences',[])
    if not isinstance(resources,list) or not isinstance(prefs,list) or len(resources)>20 or len(prefs)>30:
        raise ValueError('演示素材或注入数量超出范围')
    dest=Path(dest);media=dest/'media';media.mkdir(exist_ok=True,parents=True)
    if image_route is None and any(item.get('kind')=='illustration' for item in resources):
        from .fusion import image_routes
        image_route=image_routes()['active'] or {}
    backend = storage_backend(source, commit) if prefs else "none"
    if prefs and backend == "none":
        raise ValueError("源码没有已支持的演示数据存储适配器。请重新分析，使用应用内置样例或通过界面操作准备数据。")
    if backend == "farlon_hive" and prefs != [{"key":"kx7CoachMarksSeen","type":"bool","value":True}]:
        raise ValueError("Farlon 的 Hive 适配器只支持标记截图引导已读。")
    signature=hashlib.sha256(json.dumps([3,plan,commit,image_route,backend],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    marker=dest/'generated.json'
    if marker.is_file():
        old=read(marker)
        if old['signature']==signature and all((media/n).is_file() and sha(media/n)==h for n,h in old['media'].items()):return old
    assets={}; seen=set(); receipts=[]; gallery=[]
    for item in resources:
        name=item['name'];kind=item['kind']
        if (not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}',name) or name.casefold() in seen or Path(name).is_reserved() or name.endswith('.')):
            raise ValueError('演示素材文件名无效或重复')
        seen.add(name.casefold());out=media/name
        if kind=='repo':
            rel=item['source'];parts=rel.replace('\\','/').split('/')
            if not re.fullmatch(r'[\w /.-]+',rel) or any(p in ('.','..','') for p in parts) or Path(rel).suffix.lower() not in {'.png','.jpg','.jpeg','.webp','.wav','.mp3','.m4a'}:raise ValueError('不支持该仓库资源路径')
            obj=f'{commit}:./{rel}';git=tool('git')
            if int(run([git,'cat-file','-s',obj],source))>20*1024*1024:raise ValueError('演示素材大于 20 MiB')
            out.write_bytes(run([git,'show',obj],source))
        elif kind=='illustration':
            from .fusion import owner_call
            prompt=item.get('text','')
            if out.suffix.lower()!='.png' or not isinstance(prompt,str) or not 1<=len(prompt.strip())<=2000:
                raise ValueError('生成插图需要 PNG 文件名及明确的素材描述')
            if not image_route or not image_route.get('ready'):raise ValueError('工具原图需要可用的文生图渠道，请在平台生产中配置')
            key=hashlib.sha256(json.dumps([prompt,image_route['provider'],image_route['model'],name]).encode()).hexdigest()
            stamp=dest/'image-receipts'/(key+'.json')
            receipt=read(stamp) if stamp.is_file() else {}
            if not out.is_file() or receipt.get('sha256')!=sha(out):
                actual=owner_call(dict(operation='illustration',out=str(out.resolve()),prompt=prompt,
                                       provider=image_route['provider'],model=image_route['model']))
                receipt=dict(name=name,requested_provider=image_route['provider'],requested_model=image_route['model'],
                             **actual,sha256=sha(out))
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
        used=set();types={'string':str,'int':int,'bool':bool,'double':(int,float),'stringList':list,'file':str}
        for pref in prefs:
            k,t,v=pref['key'],pref['type'],pref['value']
            if not re.fullmatch(r'[\w.:-]{1,80}',k) or k in used or t not in types or not isinstance(v,types[t]) or (t in ('double','int') and isinstance(v,bool)) or (t=='stringList' and not all(isinstance(x,str) for x in v)) or (t=='file' and v not in assets):raise ValueError('无效的演示键、数据类型或文件引用')
            used.add(k)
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
