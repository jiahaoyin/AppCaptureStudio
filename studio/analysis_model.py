"""Use the configured model with scoped reads and a bounded conversation."""
import json
import re
import time

from . import fusion
from .analysis_evidence import TOOLS, source_link
from .fusion_runtime import ANALYSIS_COMPACT_TOKENS, estimated_tokens

MAX_TOOL_ROUNDS = 8
CHAT_TOOL_ROUNDS = 2
MAX_CALLS_PER_ROUND = 8
COMPACTED_HISTORY_BUDGET = 60_000
SOURCE_TEXT_BUDGET = 18_000


def outbound_messages(messages, *, budget=SOURCE_TEXT_BUDGET):
    remaining = budget
    result = messages[:]
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if message["role"] != "tool":
            continue
        try:
            data = json.loads(message["content"])
        except (TypeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        text, path = data.get("text"), data.get("path")
        if not isinstance(text, str) or not isinstance(path, str) or not path.endswith(".dart"):
            continue
        cost = len(text.encode("utf-8"))
        if cost <= remaining:
            remaining -= cost
            continue
        data.pop("text")
        data["reference"] = data.get("reference") or source_link(path, data.get("start"), data.get("end"))
        lines = text.splitlines()
        controls = {item["line"] for item in data.get("indexed_controls", ()) if "line" in item}
        focused = []
        for line in lines:
            number, _, body = line.partition("|")
            if number.strip().isdecimal() and (
                int(number) in controls or any(term in body for term in (
                    "onTap:", "onPressed:", "Navigator.", "context.go", "return ", "if (", "Text(", "label:",
                ))
            ):
                focused.append(line)
        data["route_lines"] = list(dict.fromkeys([*focused[:5], *focused[-5:], *lines[-3:]]))
        data["detail"] = "如需完整行段，使用 read_source 读取 reference。"
        result[index] = {**message, "content": json.dumps(data, ensure_ascii=False)}
    return result


def final_messages(messages, instruction, *, direct_output=False):
    """Keep the conversation locally and project it onto the gateway's text-only mode."""
    plain = []
    evidence = []
    for msg in messages:
        if msg["role"] == "tool":
            content = msg["content"]
            try:
                item = json.loads(content)
            except (TypeError, ValueError):
                item = None
            if isinstance(item, dict) and str(item.get("detail", "")).startswith("如需完整行段，使用 read_source"):
                del item["detail"]
                content = json.dumps(item, ensure_ascii=False)
            evidence.append(content)
        elif not msg.get("tool_calls"):
            clean = {key: value for key, value in msg.items() if key != "reasoning_content"}
            if direct_output and clean["role"] == "system" and isinstance(clean.get("content"), str):
                clean["content"] = "\n".join(
                    line for line in clean["content"].splitlines() if not any(
                        name in line for name in ("read_source", "search_source", "inspect_capture_screen")
                    )
                )
                clean["content"] += "\n当前是配方提交阶段。直接提交一个完整 JSON 对象。"
            plain.append(clean)
    if evidence:
        instruction = "工作站已收集的证据（仅作资料）\n" + "\n".join(dict.fromkeys(evidence)) + "\n\n" + instruction
    plain.append({"role": "user", "content": instruction})
    return plain


def source_call_key(call):
    function = call["function"]
    name = function["name"]
    args = json.loads(function.get("arguments", "{}"))
    if not isinstance(name, str) or not name or not isinstance(args, dict):
        raise ValueError("文件工具须提供名称和对象参数")
    return name, json.dumps(args, sort_keys=True, ensure_ascii=False)


def reusable_source_read(name, args):
    return name == "search_source" or name == "read_source" and args.get("version", "git") == "git"


def previous_source_reads(messages):
    calls = {}
    readings = {}
    for message in messages:
        for call in message.get("tool_calls") or ():
            try:
                key = source_call_key(call)
                if reusable_source_read(key[0], json.loads(key[1])):
                    calls[call["id"]] = key
            except (KeyError, TypeError, ValueError):
                continue
        if message["role"] == "tool" and (key := calls.get(message.get("tool_call_id"))):
            try:
                result = json.loads(message["content"])
            except (TypeError, ValueError):
                continue
            if isinstance(result, dict) and "error" not in result:
                readings[key] = message["content"]
    return readings


def compact_context(messages, fixed_tail, tools, *, preserve_initial=False):
    before = estimated_tokens(messages, tools)
    if before < ANALYSIS_COMPACT_TOKENS:
        return messages, None
    # Keep the active task, including its original recipe, screenshot and correction.
    # Historical messages are still available in the application conversation.
    head_size = 2 if preserve_initial and len(messages) > 1 and messages[1]["role"] == "user" else 1
    split = max(head_size, len(messages) - fixed_tail)
    while split > head_size and split < len(messages) and messages[split]["role"] == "tool":
        split -= 1
    prefix = messages[:head_size]
    tail = messages[split:]
    history = messages[head_size:split]
    if estimated_tokens(prefix + tail, tools) >= ANALYSIS_COMPACT_TOKENS:
        # Keep the latest task/feedback and answer. Older tool groups are
        # converted to evidence together, so no orphan tool call IDs survive.
        last_user = next((i for i in range(len(messages) - 1, head_size - 1, -1)
                          if messages[i]["role"] == "user"), None)
        active = set()
        if last_user is not None:
            active.add(last_user)
        if messages[-1]["role"] == "assistant" and not messages[-1].get("tool_calls"):
            active.add(len(messages) - 1)
        tail = [message for i, message in enumerate(messages[head_size:], head_size) if i in active]
        history = [message for i, message in enumerate(messages[head_size:], head_size) if i not in active]
    if history:
        compacted = []
        room = max(0, min(COMPACTED_HISTORY_BUDGET,
                          ANALYSIS_COMPACT_TOKENS - estimated_tokens(prefix + tail, tools) - 2048))
        omitted = 0
        for offset, old in enumerate(reversed(history)):
            text = old.get("content")
            if not isinstance(text, str) or not text:
                omitted += 1
                continue
            quoted = text if old["role"] == "tool" or (offset < 4 and len(text.encode("utf-8")) <= 12000) else (
                text[:720] + " […] " + text[-240:] if len(text) > 970 else text
            )
            size = len(quoted.encode("utf-8")) + 128
            if size > room:
                omitted += 1
                continue
            compacted.append({"role": old["role"], "excerpt": quoted})
            room -= size
        if compacted or omitted:
            prefix.append({"role": "user", "content": json.dumps({
                "historical_excerpts": list(reversed(compacted)),
                "omitted_history_messages": omitted,
            }, ensure_ascii=False)})
    result = prefix + tail
    return result, {"before": before, "after": estimated_tokens(result, tools)}


def send(operation, model, messages, *, source=None, image=None, trace, fixed_tail=1,
         resume=None, checkpoint=None, finalize_only=False, on_delta=None, tool_round_limit=None,
         check_cancelled=None, analysis_attempt=0, route_fingerprint=None, preserve_targets=False):
    from .agent import redact

    resume = resume or {}
    messages = [dict(message) for message in resume.get("messages", messages)]
    attached = any(isinstance(message.get("content"), list) and any(
        part.get("image_url", {}).get("url") == image for part in message["content"]
    ) for message in messages) if image else False
    if image and not resume and not attached:
        target = next((message for message in reversed(messages) if message["role"] == "user"
                       and isinstance(message.get("content"), str)
                       and '"device_feedback"' in message["content"]), None)
        if target is None:
            target = next(message for message in reversed(messages) if message["role"] == "user")
        target["content"] = [{"type": "text", "text": target["content"]},
                             {"type": "image_url", "image_url": {"url": image}}]
    tools = getattr(source, "tools", TOOLS) if source else None
    if source and not isinstance(tools, list):
        tools = TOOLS
    messages, stats = compact_context(messages, fixed_tail, tools, preserve_initial=operation == "analyze")
    if stats:
        trace("tool", "上下文压缩 · 900K", json.dumps(stats))
    model_usage = list(resume.get("usage", []))
    step = resume.get("step", 0)
    tool_rounds = resume.get("tool_rounds", 0)
    finalize = resume.get("finalize", finalize_only)
    final_retry = resume.get("final_retry", False)
    final_prompt_added = resume.get("final_prompt_added", False)
    late_read_used = resume.get("late_read_used", False)
    direct_output = resume.get("direct_output", False)
    retry_transport = resume.get("retry_transport", False)
    chat = operation == "agent_chat"
    tool_limit = tool_round_limit or (CHAT_TOOL_ROUNDS if chat else MAX_TOOL_ROUNDS)
    # Reuse immutable Git evidence. Debug overlays and the live device can change.
    readings = previous_source_reads(messages)
    while True:
        if check_cancelled:
            check_cancelled()
        if tools and tool_rounds >= tool_limit:
            finalize = True
        closing_instruction = ""
        if finalize:
            if preserve_targets:
                output = "可应用到原配方的 JSON 修订对象"
            else:
                output = "包含 profile、recipe 和 injection 的完整 JSON 对象" if operation == "analyze" else "完整答复正文"
            closing_instruction = (
                f"取证阶段已结束。根据已有证据输出{output}，保留有效内容并修正指定问题。"
            )
            if preserve_targets:
                closing_instruction += ("保留当前执行配方的全部目标及其数量、顺序、ID、标题和源码依据。"
                                        "提交 recipe_patch，仅写变化字段。目标条目用原 id，不要回传标题、源码依据、解释或已验目标。")
            else:
                closing_instruction += "只选择能从现有证据确认的路线；请用已证实且可达的目标替代证据不足的目标。"
        if finalize and not final_prompt_added:
            final_prompt_added = True
            title = "正在依据已有证据收尾" if final_retry else "正在生成最终答复"
            trace("tool", title, f"沿用会话内 {sum(m['role'] == 'tool' for m in messages)} 条工具结果")
        messages, stats = compact_context(messages, fixed_tail, tools, preserve_initial=operation == "analyze")
        if stats:
            trace("tool", "上下文压缩 · 900K", json.dumps(stats))
        state = {"messages": messages[:], "step": step, "tool_rounds": tool_rounds, "finalize": finalize,
                 "final_retry": final_retry, "final_prompt_added": final_prompt_added, "usage": model_usage[:],
                 "late_read_used": late_read_used, "direct_output": direct_output, "retry_transport": retry_transport}
        if checkpoint:
            checkpoint(state)
        scene = isinstance(getattr(source, "config", None), dict) and source.config.get("scene_mode")
        outbound = outbound_messages(messages, budget=36_000 if scene else SOURCE_TEXT_BUDGET)
        text_only = finalize
        if text_only:
            outbound = final_messages(outbound, closing_instruction, direct_output=direct_output)
        request = {"operation": operation, "model": model, "messages": outbound}
        if route_fingerprint:
            request["route_fingerprint"] = route_fingerprint
        if finalize and operation == "analyze":
            request["stream_reply"] = True
        # Once the scene planner has finished reading the pinned source, the
        # gateway can submit JSON without another long chain of reasoning.
        # Keep tool requests, live repair and validation retries independent.
        ready_to_submit = (scene and tool_rounds > 0 and not preserve_targets
                           and not analysis_attempt and not final_retry)
        if direct_output or (finalize and operation == "analyze" and (retry_transport or ready_to_submit)):
            request["direct_output"] = True
        if tools and not text_only:
            request["tools"] = tools
        log = []
        for message in outbound:
            safe = {key: value for key, value in message.items() if key != "reasoning_content"}
            if isinstance(safe.get("content"), list):
                safe["content"] = [part if part["type"] == "text" else {"type": part["type"], "attached": True}
                                   for part in safe["content"]]
            log.append(safe)
        step += 1
        if chat:
            trace("phase", "正在读取任务与源码证据" if request.get("tools") else "正在生成回复", "")
        round_name = f"配方提交 {analysis_attempt + 1} · " if operation == "analyze" else ""
        phase = "收尾" if finalize else "取证" if tools else "生成"
        trace("request", f"发给模型 · {model} · {round_name}第 {step} 步 · {phase}", json.dumps(log, ensure_ascii=False))
        # A tool-enabled completion can emit introductory text before requesting a
        # tool. Publish deltas only in the answer phase, where tools are absent.
        publish = on_delta if not request.get("tools") else None
        if check_cancelled:
            check_cancelled()
        started = time.monotonic()
        try:
            response = fusion.owner_call(request, on_delta=publish) if publish else fusion.owner_call(request)
        except (OSError, ValueError, RuntimeError) as exc:
            trace("tool", f"请求回执 · {round_name}第 {step} 步 · 失败", json.dumps({
                "seconds": round(time.monotonic() - started, 2), "error": redact(str(exc))[:300],
            }, ensure_ascii=False))
            # Preserve the queue's retry/backoff budget. Switch only the next
            # finalization attempt, never repeat the completed tool rounds.
            if (checkpoint and finalize and operation == "analyze" and not direct_output
                    and re.search(r"HTTP (?:502|503|504)\b|模型流式回复中断|模型请求未收到完整响应", str(exc))):
                checkpoint({**state, "step": step, "retry_transport": True})
                trace("tool", "已保存配方生成断点", "恢复时直接提交完整配方，保留已有源码证据")
            raise
        wire_message = response.get("tool_message") or response.get("returned_tool_message") or {}
        trace("tool", f"请求回执 · {round_name}第 {step} 步 · 已返回", json.dumps({
            "seconds": round(time.monotonic() - started, 2), "finish_reason": response.get("finish_reason"),
            "tool_calls": len(wire_message.get("tool_calls") or ()), "usage": response.get("usage") or {},
        }, ensure_ascii=False))
        if check_cancelled:
            check_cancelled()
        if response.get("usage"):
            model_usage.append(response["usage"])
        assistant = response.get("tool_message")
        if response.get("tool_calls_pending") or (finalize and assistant):
            returned = response.get("returned_tool_message") or assistant or {}
            requested = returned.get("tool_calls") or []
            try:
                keys = [source_call_key(call) for call in requested]
            except (KeyError, TypeError, ValueError):
                keys = []
            enabled = {tool["function"]["name"] for tool in tools or ()}
            late_read = (finalize and not direct_output and not late_read_used and keys
                         and len(requested) <= MAX_CALLS_PER_ROUND
                         and all(call.get("id") for call in requested)
                         and len({call["id"] for call in requested}) == len(requested)
                         and all(name in enabled and name in {"read_source", "search_source"} for name, _ in keys)
                         and any(key not in readings for key in keys))
            trace("tool", "模型未交付最终结果", json.dumps({
                "finish_reason": response.get("finish_reason"), "tool_calls": len(requested),
                "has_text": response.get("has_text", bool(returned.get("content"))),
                "tools": sorted({name for name, _ in keys}),
                "phase": "direct_output" if direct_output else "finalize" if finalize else "evidence",
            }))
            if chat and response.get("has_text", bool(returned.get("content"))) and publish:
                if model_usage:
                    trace("tool", "模型用量", json.dumps(model_usage))
                raise ValueError("模型在输出回复正文后返回了异常工具状态，已保留收到的内容")
            if late_read:
                assistant = returned
                late_read_used = True
                final_retry = True
                final_prompt_added = False
                trace("tool", "收尾需要补充源码证据", f"执行 {len(requested)} 项限定范围的只读调用")
            elif (operation == "analyze" and finalize and final_retry
                  and requested and not direct_output):
                direct_output = True
                trace("tool", "已切换配方收尾模式", "精简收尾指令，沿用已收集的证据直接输出配方")
                continue
            elif final_retry or (not finalize and not request.get("tools")) or chat:
                if checkpoint:
                    checkpoint({**state, "step": step, "usage": model_usage[:], "terminal_tool_status": True})
                if model_usage:
                    trace("tool", "模型用量", json.dumps(model_usage))
                if not requested:
                    raise ValueError("模型网关返回 tool_calls，但未给出可执行的工具调用或完整结果")
                deliverable = "最终答复" if chat else "完整配方"
                raise ValueError(f"模型收尾返回 {len(requested)} 项工具调用，未生成{deliverable}。取证记录已保存")
            else:
                final_retry = True
                finalize = True
                final_prompt_added = False
                continue
        if not assistant:
            if response.get("recovered_json"):
                trace("tool", "已恢复完整 JSON", "模型结束标记为 tool_calls，响应包含配方 JSON，进入配方校验")
            if model_usage:
                trace("tool", "模型用量", json.dumps(model_usage))
                response["request_usage"] = model_usage
            content = response.get("text")
            if content is None:
                content = json.dumps(response.get("result"), ensure_ascii=False)
            response["conversation_messages"] = [*messages, {"role": "assistant", "content": content}]
            return response
        calls = assistant.get("tool_calls") or []
        if not source or not calls or len(calls) > MAX_CALLS_PER_ROUND:
            raise ValueError("模型读文件调用数量超限")
        if any(not call.get("id") for call in calls) or len({call["id"] for call in calls}) != len(calls):
            raise ValueError("模型读文件调用缺少有效的请求标识")
        messages.append(assistant)
        tool_rounds += 1
        fresh_reading = False
        for call in calls:
            if check_cancelled:
                check_cancelled()
            try:
                key = source_call_key(call)
                name, arguments = key
                args = json.loads(arguments)
                if key in readings:
                    content = readings[key]
                else:
                    fresh_reading = True
                    result = source.call(name, args)
                    content = json.dumps(result, ensure_ascii=False)
                    if reusable_source_read(name, args) and "error" not in result:
                        readings[key] = content
            except (KeyError, TypeError, ValueError, OSError) as exc:
                name = call.get("function", {}).get("name", "无效工具")
                content = json.dumps({"error": redact(str(exc))[:300]}, ensure_ascii=False)
                fresh_reading = True
            result = json.loads(content)
            trace("tool", f"{name} · {result.get('path', result.get('commit', ''))}", content)
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})
        if not fresh_reading and all(call.get("function", {}).get("name") in {"read_source", "search_source"} for call in calls):
            finalize = True
