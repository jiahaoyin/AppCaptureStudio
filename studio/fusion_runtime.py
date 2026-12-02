"""Runs in the local LogoGen interpreter so credentials stay with their owner."""
import json
import os
import sys
from pathlib import Path

ANALYSIS_MAX_TOKENS = 128 * 1024
ANALYSIS_REASONING_EFFORT = "medium"


def execute(request):
    sys.path.insert(0, str(Path.cwd()))
    if request['operation']=='notify_capture':
        from fusion.dispatch_notify import notifications
        return notifications.queue_capture(request)
    if request['operation']=='capture_notice_status':
        from fusion.dispatch_notify import notifications
        return notifications.capture_notice_status(request)
    if request['operation'] == 'document':
        from fusion.listing_profile import product_profile
        return product_profile(request['name'])
    if request['operation']=='publish':
        from web.config import load_config
        from web.core.capture_sets import install
        return install(load_config().source_root_path,request['app'],Path(request['path']),request.get('confirmed',''))
    if request['operation']=='illustration':
        from core.image_generator import ImageGenerator
        from web.api.settings_api import _image_apis, _settings
        from io import BytesIO
        from PIL import Image
        provider=request['provider']
        routes={r['provider']:r for r in _image_apis(_settings())}
        route=routes.get(provider)
        if not route or not route.get('ready') or route['model']!=request['model']:
            raise ValueError('原图模型配置已变化或不可用，请核对平台渠道后重新创建任务')
        image=ImageGenerator().generate(request['prompt'],size='1024x1024',n=1,provider=provider)
        with Image.open(BytesIO(image.image_bytes)) as decoded:
            decoded.convert('RGB').save(request['out'],'PNG')
        actual=image.actual_provider or provider
        return {'provider':actual,'model':routes.get(actual,{}).get('model',''),'size':'1024x1024'}
    import httpx
    from core.api_urls import chat_completions_url
    from web.core.text_apis import effective_text_api
    route = effective_text_api('STYLE_ANALYZER')
    if not route['api_key'] or not route['model']:
        raise ValueError('LogoGen 的 STYLE_ANALYZER 缺少模型或凭据')
    if route['model'] != request['model']:
        raise ValueError('分析渠道的模型在排队后已变化，请重新分析')
    body = {
        'model': route['model'],
        'messages': request['messages'],
        'max_tokens': ANALYSIS_MAX_TOKENS,
        'reasoning_effort': ANALYSIS_REASONING_EFFORT,
        'stream': False,
        'response_format': {'type': 'json_object'},
    }
    if 'deepseek' in route['model'].lower():
        body['thinking'] = {'type': 'enabled'}
    headers = {'Authorization':'Bearer '+route['api_key']}
    for i in range(2):
        try:
            r = httpx.post(chat_completions_url(route['api_base']),json=body,headers=headers,timeout=160)
        except httpx.RequestError as exc:
            if i == 0: continue
            raise ValueError('平台模型连接失败：'+type(exc).__name__) from None
        if r.status_code == 200: break
        if i == 0 and r.status_code in (408,429,500,502,503,504): continue
        raise ValueError(f'平台模型 HTTP {r.status_code}，请核对平台渠道配置')
    result = r.json()
    choice = result['choices'][0]
    finish_reason = choice.get('finish_reason')
    if finish_reason == 'length':
        raise ValueError(f'模型输出已截断（结束原因 length，请求上限 {ANALYSIS_MAX_TOKENS} tokens）')
    if finish_reason not in (None, 'stop'):
        raise ValueError(f'模型未正常完成输出（结束原因 {finish_reason}）')
    content = (choice['message'].get('content') or '').strip()
    if not content:
        raise ValueError(f'模型未返回正文（结束原因 {finish_reason}）')
    if content.startswith('```'): content=content.split('\n',1)[1].rsplit('```',1)[0].strip()
    return {'result':json.loads(content),'model':route['model'],'finish_reason':finish_reason,
            'usage':{k:v for k,v in (result.get('usage') or {}).items() if isinstance(v,int)}}


if __name__ == '__main__':
    try:
        result=execute(json.load(sys.stdin))
        print(json.dumps({'ok':True,'data':result},ensure_ascii=True))
    except Exception as exc:
        message=str(exc) if type(exc) is ValueError else type(exc).__name__
        print(json.dumps({'ok':False,'message':message[:500]},ensure_ascii=True))
