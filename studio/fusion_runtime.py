"""Runs in the local LogoGen interpreter so credentials stay with their owner."""
from datetime import datetime
from email.utils import parsedate_to_datetime
import math
import time
import hashlib
import json
import re
import sys
from pathlib import Path

ANALYSIS_MAX_TOKENS = 128 * 1024
ANALYSIS_CONTEXT_TOKENS = 1_048_576
ANALYSIS_COMPACT_TOKENS = 900_000
ANALYSIS_REASONING_EFFORT = "max"
ANALYSIS_REQUEST_TIMEOUT = 300


def text_route_fingerprint(route):
    """Identify the effective gateway and setting origins without reading its secret."""
    return hashlib.sha256(json.dumps([route.get("api_base"), route.get("source")], sort_keys=True).encode()).hexdigest()


def estimated_tokens(messages, tools=None):
    """Conservative estimate for unknown gateway tokenizers. Images use a separate allowance."""
    size = len(json.dumps(tools, ensure_ascii=False).encode("utf-8")) if tools else 0
    for message in messages:
        content = message.get("content")
        if isinstance(content, list):
            size += sum(4096 if part.get("type") == "image_url"
                        else len(json.dumps(part, ensure_ascii=False).encode("utf-8")) for part in content)
            message = {**message, "content": None}
        size += len(json.dumps(message, ensure_ascii=False).encode("utf-8")) + 8
    return size


def streamed_completion(response, on_delta):
    message = {"role": "assistant", "content": ""}
    calls = {}
    usage = {}
    finish = None
    for line in response.iter_lines():
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            break
        data = json.loads(payload)
        usage = data.get("usage") or usage
        for choice in data.get("choices", []):
            finish = choice.get("finish_reason") or finish
            delta = choice.get("delta") or {}
            for key in ("content", "reasoning_content"):
                if piece := delta.get(key):
                    message[key] = message.get(key, "") + piece
                    if key == "content":
                        on_delta(piece)
            for call in delta.get("tool_calls") or ():
                entry = calls.setdefault(call["index"], {"type": "function", "function": {"name": "", "arguments": ""}})
                if call.get("id"):
                    entry["id"] = call["id"]
                for key, value in (call.get("function") or {}).items():
                    if key in entry["function"] and value:
                        entry["function"][key] += value
    if finish is None:
        raise ValueError("模型流式回复中断，未收到完整的结束状态")
    if calls:
        message["tool_calls"] = [calls[index] for index in sorted(calls)]
    return {"choices": [{"message": message, "finish_reason": finish}], "usage": usage}


def illustration_error(exc):
    """Describe provider failures without forwarding an upstream response or URL."""
    message = str(exc)
    status = re.search(r"\bHTTP\s+([45]\d\d)\b", message, re.I)
    if status:
        return f"生图渠道返回 HTTP {status[1]}"
    if "超时" in message:
        return "生图渠道请求超时"
    if "无法连接" in message or "网络错误" in message:
        return "生图渠道连接失败"
    if "无图片数据" in message or "提取图片数据" in message:
        return "生图渠道响应缺少可用的图片数据"
    if type(exc).__name__ in {"RemoteProtocolError", "ReadError", "WriteError", "ProxyError"}:
        return f"生图渠道连接失败，未收到完整响应（{type(exc).__name__}）"
    if type(exc).__name__ in {"UnidentifiedImageError", "ImageDecodeError"}:
        return "生图渠道返回的图片无法解码"
    return f"生图渠道调用失败（{type(exc).__name__}）"


def quota_error(response):
    """Only pass a duration across the owner boundary, never an upstream error body."""
    if response.status_code != 429:
        return
    try:
        data = response.json()
    except (ValueError, AttributeError):
        data = {}
    error = data.get("error", data) if isinstance(data, dict) else {}
    if not isinstance(error, dict):
        error = {"message": str(error)}
    code = str(error.get("code") or error.get("type") or "").lower()
    if code in {"insufficient_quota", "billing_hard_limit_reached"}:
        raise ValueError("平台模型计费余额不足，请核对渠道")
    message = str(error.get("message", ""))
    limited = code in {"usage_limit_reached", "usage_limit_exceeded", "quota_window_exceeded"} or re.search(
        r"usage limit|5[- ]?hour|五小时|5\s*小时|额度.*刷新", message, re.I)
    headers = getattr(response, "headers", {})
    retry = headers.get("retry-after") or headers.get("Retry-After")
    reset = (error.get("resets_at") or error.get("reset_at") or headers.get("x-ratelimit-reset")
             or (headers.get("x-codex-primary-reset-at") if limited else None))
    seconds = []
    for value, absolute in ((retry, False), (error.get("resets_in_seconds"), False),
                            (error.get("retry_after"), False), (reset, True)):
        if not value:
            continue
        try:
            delay = float(value)
            if absolute:
                delay = (delay / 1000 if delay > 1e12 else delay) - time.time()
        except (ValueError, TypeError):
            try:
                when = datetime.fromisoformat(str(value).replace("Z", "+00:00")) if absolute else parsedate_to_datetime(str(value))
                delay = when.timestamp() - time.time()
            except (TypeError, ValueError, OverflowError, OSError):
                continue
        if math.isfinite(delay) and 0 < delay <= 31 * 86400:
            seconds.append(math.ceil(delay))
    if limited or seconds:
        delay = max(seconds, default=5 * 3600)
        raise ValueError(f"模型额度等待 {delay} 秒")


def execute(request):
    sys.path.insert(0, str(Path.cwd()))
    if request['operation'] == 'capture_metadata':
        import sqlite3
        from dotenv import load_dotenv

        load_dotenv(Path.cwd() / '.env')
        from fusion.config import DATA
        from fusion.whitepack_store import WhitePackStore
        from fusion.whitepack_workspace import _row, _local_repo_identity

        class ReadOnlyWhitePack(WhitePackStore):
            def _ensure(self):
                pass

            def _c(self):
                conn = sqlite3.connect(self.path.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)
                conn.row_factory = sqlite3.Row
                return conn

        path = DATA / 'whitepack.sqlite3'
        if not path.is_file():
            raise ValueError('LogoGen 白包快照尚未建立')
        store = ReadOnlyWhitePack(path)
        name = request['name']
        snapshot, row = _row(store, name)
        if row.get('feishu_record_id') != request['record']:
            raise ValueError('LogoGen 白包记录已变更，请刷新白包目录')
        return {
            'doc': store.get_doc(name) if request['need_document'] else None,
            'local_repo_directory': store.get_local_repo(_local_repo_identity(snapshot, row)) if request['need_directory'] else '',
        }
    if request["operation"] in {"capture_catalog", "capture_model_settings"}:
        from dotenv import load_dotenv

        load_dotenv(Path.cwd() / ".env")
        if request["operation"] == "capture_model_settings":
            from web.api.settings_api import apis

            details = apis()
            fields = {
                "text": ("key", "label", "model", "ready", "api_base", "source"),
                "image": ("provider", "label", "model", "ready"),
                "usage": ("stage", "provider"),
            }
            return {group: [{key: row.get(key) for key in keys} for row in details[group]]
                    for group, keys in fields.items()}
        try:
            from fusion.month_batches import capture_catalog
        except ModuleNotFoundError as error:
            if error.name != "fusion.month_batches":
                raise
            raise ValueError("当前 LogoGen 不支持离线批次目录；请启动主站以读取白包快照") from error

        return capture_catalog()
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
        try:
            from web.core.capture_sets import install
        except ModuleNotFoundError as error:
            if error.name != "web.core.capture_sets":
                raise
            raise ValueError("当前 LogoGen 版本未提供截图接收模块。截图已本地归档；升级接收端后再同步。") from error
        return install(load_config().source_root_path,request['app'],Path(request['path']),request.get('confirmed',''))
    if request['operation']=='illustration':
        import httpx
        from core.image_generator import ImageGenerator
        from web.api.settings_api import _image_apis, _settings
        from io import BytesIO
        from PIL import Image
        provider=request['provider']
        routes={r['provider']:r for r in _image_apis(_settings())}
        route=routes.get(provider)
        if not route or not route.get('ready') or route['model']!=request['model']:
            raise ValueError('原图模型配置已变化或不可用，请核对平台渠道后重新创建任务')
        try:
            image=ImageGenerator().generate(request['prompt'],size='1024x1024',n=1,provider=provider)
            with Image.open(BytesIO(image.image_bytes)) as decoded:
                output = decoded.convert('RGB')
        except httpx.TimeoutException:
            raise ValueError("生图渠道请求超时") from None
        except httpx.ConnectError:
            raise ValueError("生图渠道连接失败") from None
        except httpx.HTTPStatusError as exc:
            quota_error(exc.response)
            raise ValueError(illustration_error(exc)) from None
        except (RuntimeError, httpx.RequestError, OSError, ValueError) as exc:
            raise ValueError(illustration_error(exc)) from None
        try:
            output.save(request['out'], 'PNG')
        except OSError:
            raise ValueError("生图已完成，写入本批演示图失败，请检查工作站磁盘与目录权限") from None
        actual=image.actual_provider or provider
        return {'provider':actual,'model':routes.get(actual,{}).get('model',''),'size':'1024x1024'}
    import httpx
    from core.api_urls import chat_completions_url
    from web.core.text_apis import effective_text_api
    route = effective_text_api('STYLE_ANALYZER')
    if not route['api_key'] or not route['model']:
        raise ValueError('LogoGen 的 STYLE_ANALYZER 缺少模型或凭据')
    if route['model'] != request['model'] or (
            request.get("route_fingerprint") is not None
            and text_route_fingerprint(route) != request["route_fingerprint"]):
        raise ValueError('分析渠道的模型或网关在排队后已变化，请重新分析')
    if request["operation"] == "repair_agent":
        from core.api_urls import normalize_chat_base
        from dsh_repair import run_agent
        return run_agent(route, normalize_chat_base(route["api_base"]), request)
    messages = request["messages"]
    # Budget UTF-8 bytes conservatively when the gateway exposes no tokenizer.
    tools = request.get("tools")
    prompt_budget = estimated_tokens(messages, tools)
    if prompt_budget + ANALYSIS_MAX_TOKENS + 1024 > ANALYSIS_CONTEXT_TOKENS:
        raise ValueError("模型输入超过 1M 上下文预算，请缩小源码与设备证据范围")
    chat = request["operation"] == "agent_chat"
    body = {
        'model': route['model'],
        'messages': messages,
        'max_tokens': 512 if request['operation'] == 'rank_scenes' else ANALYSIS_MAX_TOKENS,
        'reasoning_effort': ANALYSIS_REASONING_EFFORT,
        'stream': False,
    }
    if not chat:
        body["response_format"] = {"type": "json_object"}
    if tools:
        body.update(tools=tools, tool_choice=request.get("tool_choice", "auto"))
    elif request.get("tool_choice") == "none":
        body["tool_choice"] = "none"
    if 'deepseek' in route['model'].lower():
        if request.get("direct_output") and not tools and not chat:
            body["thinking"] = {"type": "disabled"}
            body.pop("reasoning_effort")
        else:
            body["thinking"] = {"type": "enabled"}
    headers = {'Authorization':'Bearer '+route['api_key']}
    result = None
    if request.get("stream_reply"):
        body["stream"] = True
        stream_started = False

        def emit(delta):
            if chat:
                print(json.dumps({"delta": delta}, ensure_ascii=True), flush=True)

        try:
            with httpx.stream("POST", chat_completions_url(route["api_base"]), json=body, headers=headers,
                              timeout=ANALYSIS_REQUEST_TIMEOUT) as stream:
                stream_started = True
                if stream.status_code == 200:
                    if "text/event-stream" in stream.headers.get("content-type", ""):
                        result = streamed_completion(stream, emit)
                    else:
                        stream.read()
                        result = stream.json()
                elif stream.status_code not in (406, 415):
                    if stream.status_code == 429:
                        stream.read()
                        quota_error(stream)
                    raise ValueError(f'平台模型 HTTP {stream.status_code}，请核对平台渠道配置')
        except (httpx.ConnectError, httpx.ConnectTimeout):
            if stream_started:
                raise ValueError("模型流式回复中断，未收到完整的结束状态") from None
        except (httpx.RequestError, json.JSONDecodeError):
            raise ValueError("模型流式回复中断，未收到完整的结束状态") from None
        body["stream"] = False
    for i in range(2 if result is None else 0):
        try:
            r = httpx.post(chat_completions_url(route['api_base']),json=body,headers=headers,timeout=ANALYSIS_REQUEST_TIMEOUT)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            if i == 0: continue
            raise ValueError('平台模型连接失败：'+type(exc).__name__) from None
        except httpx.RequestError as exc:
            raise ValueError('模型请求未收到完整响应：'+type(exc).__name__) from None
        if r.status_code == 200: break
        quota_error(r)
        raise ValueError(f'平台模型 HTTP {r.status_code}，请核对平台渠道配置')
    if result is None:
        result = r.json()
    choice = result['choices'][0]
    message = choice["message"]
    raw_usage = result.get("usage") or {}
    usage = {k: v for k, v in raw_usage.items() if isinstance(v, int)}
    cached = (raw_usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    if isinstance(cached, int):
        usage["cached_prompt_tokens"] = cached
    finish_reason = choice.get('finish_reason')
    if finish_reason == 'length':
        raise ValueError(f'模型输出已截断（结束原因 length，请求上限 {ANALYSIS_MAX_TOKENS} tokens）')
    content = (message.get('content') or '').strip()
    completion = {"text": content, "model": route["model"], "finish_reason": finish_reason, "usage": usage}
    calls = message.get("tool_calls")
    if (calls or finish_reason == "tool_calls") and finish_reason in (None, "stop", "tool_calls"):
        assistant = {key: message[key] for key in ("content", "reasoning_content", "tool_calls") if key in message}
        if tools and calls and request.get("tool_choice") != "none":
            return {"tool_message": {"role": "assistant", **assistant}, "finish_reason": finish_reason, "usage": usage}
        if not chat and content and (not calls or not tools):
            try:
                parsed = json_object(content)
            except json.JSONDecodeError:
                pass
            else:
                if isinstance(parsed, dict) and ({"profile", "recipe", "injection"} <= parsed.keys()
                                                or isinstance(parsed.get("recipe_patch"), dict)):
                    return {**completion, "result": parsed, "recovered_json": True}
        return {"tool_calls_pending": True, "returned_tool_message": {"role": "assistant", **assistant} if calls else None,
                "finish_reason": finish_reason, "usage": usage, "has_text": bool(content)}
    if finish_reason not in (None, 'stop'):
        raise ValueError(f'模型未正常完成输出（结束原因 {finish_reason}）')
    if not content:
        raise ValueError(f'模型未返回正文（结束原因 {finish_reason}）')
    if chat:
        return completion
    return {**completion, "result": json_object(content)}


def json_object(content):
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise json.JSONDecodeError("配方 JSON 中存在重复字段", "", 0)
            result[key] = value
        return result

    def reject_constant(_):
        raise json.JSONDecodeError("配方 JSON 中存在非有限数值", "", 0)

    def parse(raw):
        return json.loads(raw, object_pairs_hook=unique_pairs, parse_constant=reject_constant)

    try:
        return parse(content)
    except json.JSONDecodeError:
        blocks = re.findall(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n[ \t]*```", content, re.S | re.I)
        if len(blocks) != 1:
            raise
        return parse(blocks[0])


if __name__ == '__main__':
    try:
        result=execute(json.load(sys.stdin))
        print(json.dumps({'ok':True,'data':result},ensure_ascii=True))
    except Exception as exc:
        message=str(exc) if type(exc) is ValueError else type(exc).__name__
        print(json.dumps({'ok':False,'message':message[:500]},ensure_ascii=True))
