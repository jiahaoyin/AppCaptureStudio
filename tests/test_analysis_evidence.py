import json
import sys
from contextlib import nullcontext
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import httpx
from PIL import Image

from studio import analysis_model, fusion_runtime, planning
from studio.analysis_evidence import SourceFiles, failure_image, save_failure_frame, source_overview
from studio.common import run, tool


class AnalysisEvidenceTests(TestCase):
    def test_device_repair_final_prompt_preserves_the_target_set(self):
        messages = [{"role": "user", "content": "修复返回路线"}]
        with patch.object(analysis_model.fusion, "owner_call", return_value={"result": {}}) as owner:
            analysis_model.send("analyze", "fixture", messages, trace=Mock(), finalize_only=True,
                                preserve_targets=True)
        instruction = owner.call_args.args[0]["messages"][-1]["content"]
        self.assertIn("保留当前执行配方的全部目标", instruction)
        self.assertNotIn("替代证据不足的目标", instruction)

    def test_each_model_request_records_a_receipt_before_next_tool_request(self):
        source = Mock()
        source.call.return_value = {"path": "lib/main.dart", "text": "callback"}
        trace = Mock()
        tool_response = {"finish_reason": "tool_calls", "tool_message": {"role": "assistant", "tool_calls": [
            {"id": "read-1", "function": {"name": "read_source", "arguments": '{"path":"lib/main.dart"}'}},
        ]}}
        with patch.object(analysis_model.fusion, "owner_call", side_effect=[
            tool_response, {"finish_reason": "stop", "result": {"recipe": {}}},
        ]):
            analysis_model.send("analyze", "fixture", [{"role": "user", "content": "配方"}], source=source,
                                trace=trace, analysis_attempt=2)
        phases = [(call.args[0], call.args[1], call.args[2]) for call in trace.call_args_list
                  if call.args[0] == "request" or call.args[1].startswith("请求回执")]
        self.assertEqual([event[0] for event in phases], ["request", "tool", "request", "tool"])
        self.assertIn("配方提交 3 · 第 2 步", phases[2][1])
        self.assertEqual(json.loads(phases[1][2])["finish_reason"], "tool_calls")
        self.assertEqual(json.loads(phases[3][2])["finish_reason"], "stop")

    def test_chat_keeps_tool_preambles_out_of_the_reply_and_folds_repeated_reads(self):
        source = Mock()
        source.call.return_value = {"path": "lib/main.dart", "text": "entry"}
        messages = [{"role": "system", "content": "Answer"}, {"role": "user", "content": "继续修复"}]
        tool_turns = [
            {"tool_message": {"role": "assistant", "content": "我先读一下。", "tool_calls": [
                {"id": f"read-{i}", "function": {"name": "read_source", "arguments": '{"path":"lib/main.dart"}'}},
            ]}} for i in range(2)
        ]
        trace = Mock()
        delta = Mock()
        with patch.object(analysis_model.fusion, "owner_call", side_effect=[
            *tool_turns, {"text": "修订结果"},
        ]) as owner:
            response = analysis_model.send("agent_chat", "fixture", messages, source=source,
                                           trace=trace, on_delta=delta)
        source.call.assert_called_once()
        self.assertEqual(response["text"], "修订结果")
        for request in owner.call_args_list[:2]:
            self.assertIn("tools", request.args[0])
            self.assertNotIn("on_delta", request.kwargs)
        final = owner.call_args
        self.assertNotIn("tools", final.args[0])
        self.assertNotIn("我先读一下", str(final.args[0]["messages"]))
        self.assertIs(final.kwargs["on_delta"], delta)
        self.assertEqual(response["conversation_messages"][-1], {"role": "assistant", "content": "修订结果"})
        trace.assert_any_call("phase", "正在生成回复", "")

    def test_tool_budget_finalizes_with_evidence_and_recovers_gateway_tool_status(self):
        returned = [
            {"tool_message": {"role": "assistant", "content": None, "tool_calls": [
                {"id": f"read-{i}", "function": {"name": "read_source", "arguments": json.dumps({"path": f"lib/part_{i}.dart"})}},
            ]}} for i in range(2)
        ]
        source = Mock()
        source.call.side_effect = [{"text": "first callback"}, {"text": "last callback"}]
        messages = [{"role": "system", "content": "Plan"}, {"role": "user", "content": "Diagnose failed step"}]
        image = "data:image/jpeg;base64,fixture"
        with patch.object(analysis_model, "MAX_TOOL_ROUNDS", 2), patch.object(
            analysis_model.fusion, "owner_call", side_effect=[
                *returned, {"tool_calls_pending": True}, {"result": {"recipe": {}}},
            ]
        ) as owner:
            response = analysis_model.send("analyze", "fixture", messages, source=source, image=image, trace=Mock())
        self.assertEqual(response["result"], {"recipe": {}})
        self.assertEqual(source.call.call_count, 2)
        requests = [item.args[0] for item in owner.call_args_list]
        self.assertTrue(all(request.get("tools") for request in requests[:2]))
        for request in requests[2:]:
            self.assertEqual(request["messages"][1]["content"][1]["image_url"]["url"], image)
        normal, fallback = requests[2:]
        self.assertNotIn("tool_choice", normal)
        self.assertNotIn("tools", normal)
        self.assertNotIn("tools", fallback)
        self.assertNotIn("tool_choice", fallback)
        self.assertFalse(any(m["role"] == "tool" or m.get("tool_calls") for m in fallback["messages"]))
        self.assertIn("first callback", str(fallback["messages"]))
        self.assertIn("last callback", str(fallback["messages"]))
        self.assertIn("first callback", str(response["conversation_messages"]))
        self.assertFalse(any(m["role"] == "tool" or m.get("tool_calls") for m in normal["messages"]))

    def test_finalization_can_answer_one_new_read_only_request(self):
        source = Mock()
        source.call.return_value = {"text": "missing callback"}
        messages = [{"role": "system", "content": "Plan"}, {"role": "user", "content": "修订配方"}]
        tool = {"id": "read-late", "type": "function", "function": {
            "name": "read_source", "arguments": '{"path":"lib/late.dart"}',
        }}
        returned = {"tool_calls_pending": True, "finish_reason": "tool_calls",
                    "returned_tool_message": {"role": "assistant", "content": None, "tool_calls": [tool]}}
        with patch.object(analysis_model.fusion, "owner_call", side_effect=[returned, {"result": {"recipe": {}}}]) as owner:
            response = analysis_model.send("analyze", "fixture", messages, source=source, trace=Mock(), finalize_only=True)
        source.call.assert_called_once_with("read_source", {"path": "lib/late.dart"})
        self.assertIn("missing callback", owner.call_args.args[0]["messages"][-1]["content"])
        self.assertEqual(response["result"], {"recipe": {}})
        self.assertEqual(owner.call_count, 2)

    def test_repeated_tools_after_late_reads_switch_to_direct_output_once(self):
        source = Mock()
        source.call.return_value = {"text": "confirmed callback"}
        messages = [{"role": "system", "content": "Plan"}, {"role": "user", "content": "修订配方"}]
        tool = {"id": "read-late", "type": "function", "function": {
            "name": "read_source", "arguments": '{"path":"lib/late.dart"}',
        }}
        returned = {"tool_calls_pending": True, "finish_reason": "tool_calls",
                    "returned_tool_message": {"role": "assistant", "tool_calls": [tool]}}
        with patch.object(analysis_model.fusion, "owner_call", side_effect=[
            returned, returned, {"result": {"recipe": {}}},
        ]) as owner:
            result = analysis_model.send("analyze", "deepseek-v4.1-flash", messages, source=source,
                                         trace=Mock(), finalize_only=True)
        self.assertEqual(result["result"], {"recipe": {}})
        source.call.assert_called_once()
        requests = [call.args[0] for call in owner.call_args_list]
        self.assertNotIn("direct_output", requests[1])
        self.assertTrue(requests[2]["direct_output"])
        self.assertNotIn("tools", requests[2])
        self.assertIn("confirmed callback", requests[2]["messages"][-1]["content"])

    def test_scene_planner_shortens_only_the_first_submission_after_source_reads(self):
        source = Mock(config={"scene_mode": True})
        source.call.return_value = {"path": "lib/root.dart", "text": "build"}
        tool = {"tool_message": {"role": "assistant", "tool_calls": [
            {"id": "read", "function": {"name": "read_source", "arguments": '{"path":"lib/root.dart"}'}}
        ]}}
        for repair in (False, True):
            with patch.object(analysis_model.fusion, "owner_call", side_effect=[tool, {"result": {}}]) as call:
                analysis_model.send("analyze", "planner", [{"role": "user", "content": "plan"}],
                                    trace=Mock(), source=source, tool_round_limit=1, preserve_targets=repair)
            first, last = [c.args[0] for c in call.call_args_list]
            self.assertNotIn("direct_output", first)
            self.assertTrue(last["stream_reply"])
            self.assertEqual(bool(last.get("direct_output")), not repair)
            self.assertNotIn("tools", last)

    def test_gateway_failure_at_finalization_resumes_directly_at_the_same_evidence(self):
        messages = [{"role": "user", "content": "plan"}, {"role": "tool", "content": "page evidence"}]
        checkpoints = []
        with patch.object(analysis_model.fusion, "owner_call", side_effect=[
            ValueError("平台模型 HTTP 503，服务不可用"), {"result": {"recipe": {}}},
        ]) as call:
            with self.assertRaisesRegex(ValueError, "503"):
                analysis_model.send("analyze", "model", messages, trace=Mock(), finalize_only=True,
                                    checkpoint=checkpoints.append, preserve_targets=True)
            self.assertTrue(call.call_args.args[0]["stream_reply"])
            self.assertEqual(call.call_count, 1)
            result = analysis_model.send("analyze", "model", messages, trace=Mock(),
                                         resume=checkpoints[-1], preserve_targets=True)
        self.assertEqual(result["result"], {"recipe": {}})
        request = call.call_args.args[0]
        self.assertTrue(request["direct_output"])
        self.assertNotIn("tools", request)
        self.assertIn("page evidence", request["messages"][-1]["content"])
        self.assertIn("recipe_patch", request["messages"][-1]["content"])

    def test_direct_output_changes_only_the_recipe_finalization_request(self):
        route = {"model": "deepseek-v4.1-flash", "api_key": "test-key", "api_base": "https://example.invalid"}
        modules = {
            "core.api_urls": SimpleNamespace(chat_completions_url=lambda base: base),
            "web.core.text_apis": SimpleNamespace(effective_text_api=lambda key: route),
        }
        response = SimpleNamespace(status_code=200, json=lambda: {"choices": [
            {"finish_reason": "stop", "message": {"content": '{"recipe":{}}'}},
        ]})
        request = {"operation": "analyze", "model": route["model"], "messages": []}
        with patch.dict(sys.modules, modules), patch("httpx.post", return_value=response) as post:
            fusion_runtime.execute(request)
            fusion_runtime.execute({**request, "direct_output": True})
        regular, final = [call.kwargs["json"] for call in post.call_args_list]
        self.assertEqual(regular["thinking"], {"type": "enabled"})
        self.assertEqual(regular["reasoning_effort"], "max")
        self.assertEqual(final["thinking"], {"type": "disabled"})
        self.assertNotIn("reasoning_effort", final)
        self.assertEqual(final["max_tokens"], 131072)

    def test_text_only_reply_with_bare_tool_status_does_not_repeat_the_request(self):
        response = {"tool_calls_pending": True, "finish_reason": "tool_calls", "usage": {"prompt_tokens": 25}}
        trace = Mock()
        with patch.object(analysis_model.fusion, "owner_call", return_value=response) as owner, \
                self.assertRaisesRegex(ValueError, "未给出可执行的工具调用或完整结果"):
            analysis_model.send("agent_chat", "fixture", [{"role": "user", "content": "继续"}], trace=trace)
        owner.assert_called_once()
        trace.assert_any_call("tool", "模型用量", '[{"prompt_tokens": 25}]')

    def test_resume_after_tool_result_reuses_exact_pending_request(self):
        messages = [{"role": "system", "content": "Plan"}, {"role": "user", "content": "Read fixture"}]
        assistant = {"role": "assistant", "content": None, "reasoning_content": "provider continuity",
                     "tool_calls": [{"id": "read-1", "function": {
                         "name": "read_source", "arguments": '{"path":"lib/main.dart"}',
                     }}]}
        source = Mock()
        source.call.return_value = {"text": "x" * 1600 + "END OF EVIDENCE"}
        checkpoints = []
        with patch.object(analysis_model.fusion, "owner_call", side_effect=[
            {"tool_message": assistant}, ValueError("HTTP 503"), {"result": {"recipe": {}}},
        ]) as owner:
            with self.assertRaisesRegex(ValueError, "HTTP 503"):
                analysis_model.send("analyze", "fixture", messages, source=source, trace=Mock(),
                                    checkpoint=checkpoints.append)
            pending = owner.call_args.args[0]
            response = analysis_model.send("analyze", "fixture", messages, source=source, trace=Mock(),
                                           resume=checkpoints[-1])
        self.assertEqual(owner.call_args.args[0], pending)
        self.assertIn("END OF EVIDENCE", pending["messages"][-1]["content"])
        self.assertEqual(response["conversation_messages"][:-1], pending["messages"])
        source.call.assert_called_once()

    def test_production_validation_and_next_phase_continue_saved_transcript(self):
        path = "lib/main.dart"
        proof = {"screens": {path: ["Home"]}, "assets": [], "preference_keys": []}
        config = {"commit": "fixture", "source": "fixture", "root": "fixture",
                  "platform": {"record": {"app_name": "Fixture"}, "document": {}}}
        raw = {"profile": {"positioning": "工具", "features": [{"name": "首页", "evidence": path}]},
               "recipe": {"summary": "初始方案", "targets": [
                   {"id": f"view-{i}", "title": f"页面 {i}", "ready": "Home", "evidence": path}
                   for i in range(4)]},
               "injection": {"reason": "内置样例"}}
        bad = json.loads(json.dumps(raw))
        bad["recipe"]["targets"][0]["ready"] = {"invalid": "marker"}
        tool_message = {"role": "assistant", "content": None, "tool_calls": [
            {"id": "fixture-read", "function": {"name": "read_source", "arguments": '{"path":"lib/main.dart"}'}}
        ]}
        channel = [{"key": "STYLE_ANALYZER", "ready": True, "model": "fixture"}]
        with TemporaryDirectory() as directory, \
                patch.object(planning, "evidence", return_value=proof), \
                patch("studio.seeding.storage_backend", return_value="none"), \
                patch.object(planning, "SourceFiles") as source, \
                patch.object(planning.fusion, "channels", return_value=channel), \
                patch.object(planning.fusion, "owner_call", side_effect=[
                    {"tool_message": tool_message}, {"result": bad}, {"result": raw}, {"result": raw},
                ]) as owner:
            source.return_value.commit = config["commit"]
            source.return_value.documents = {}
            source.return_value.document.return_value = "[索引](evidence/task/navigation.md)"
            source.return_value.call.return_value = {"text": "x" * 1600 + "Agree & Continue"}
            base = Path(directory)
            first = planning.analyze(config, base, lambda _: None)
            requests = [call.args[0] for call in owner.call_args_list]
            failed_request, correction = requests[1:3]
            self.assertEqual(correction["messages"][:2], failed_request["messages"][:2])
            self.assertNotIn("tools", correction)
            self.assertIn("Agree & Continue", correction["messages"][-1]["content"])
            revised = planning.analyze({
                **config, "reference_recipe": first["recipe"], "reference_injection": first["injection"],
                "reference_commit": config["commit"], "conversation_base": base,
                "conversation_fingerprint": first["fingerprint"], "capture_requirements": "更新要求",
            }, base / "next-phase", lambda _: None)
            next_request = owner.call_args.args[0]
            self.assertEqual(next_request["messages"][1:len(failed_request["messages"])], failed_request["messages"][1:])
            self.assertIn("更新要求", next_request["messages"][-1]["content"])
            self.assertNotEqual(first["fingerprint"], revised["fingerprint"])
            source.return_value.call.assert_called_once()

    def test_api_rate_limits_are_reported_as_http_errors_for_stream_and_post(self):
        route = {"model": "fixture", "api_key": "test-key", "api_base": "https://example.invalid"}
        modules = {
            "core.api_urls": SimpleNamespace(chat_completions_url=lambda base: base),
            "web.core.text_apis": SimpleNamespace(effective_text_api=lambda key: route),
        }
        request = {"operation": "analyze", "model": "fixture", "messages": []}
        with patch.dict(sys.modules, modules):
            for code, expected in (("usage_limit_reached", "平台模型 HTTP 429"), ("rate_limit_exceeded", "平台模型 HTTP 429"),
                                   ("insufficient_quota", "计费余额不足")):
                response = httpx.Response(429, json={"error": {"code": code, "message": "sensitive"}})
                with self.subTest(code=code), patch.object(httpx, "post", return_value=response), \
                        patch.object(httpx, "stream", return_value=nullcontext(response)):
                    for streaming in (False, True):
                        with self.assertRaisesRegex(ValueError, expected) as raised:
                            fusion_runtime.execute(dict(request, stream_reply=streaming))
                        self.assertNotIn("sensitive", str(raised.exception))

    def test_runtime_treats_tool_status_without_calls_as_incomplete(self):
        route = {"model": "fixture", "api_key": "test-key", "api_base": "https://example.invalid"}
        modules = {
            "core.api_urls": SimpleNamespace(chat_completions_url=lambda base: base),
            "web.core.text_apis": SimpleNamespace(effective_text_api=lambda key: route),
        }
        response = SimpleNamespace(status_code=200, json=lambda: {
            "choices": [{"finish_reason": "tool_calls", "message": {"content": None}}],
        })
        request = {"operation": "agent_chat", "model": "fixture", "tool_choice": "none", "messages": []}
        with patch.dict(sys.modules, modules), patch("httpx.post", return_value=response) as post:
            self.assertTrue(fusion_runtime.execute(request)["tool_calls_pending"])
        self.assertEqual(post.call_args.kwargs["json"]["tool_choice"], "none")

    def test_runtime_keeps_valid_json_when_gateway_mislabels_the_finish(self):
        route = {"model": "fixture", "api_key": "test-key", "api_base": "https://example.invalid"}
        modules = {
            "core.api_urls": SimpleNamespace(chat_completions_url=lambda base: base),
            "web.core.text_apis": SimpleNamespace(effective_text_api=lambda key: route),
        }
        plan = {"profile": {}, "recipe": {}, "injection": {}}
        response = SimpleNamespace(status_code=200, json=lambda: {"choices": [
            {"finish_reason": "tool_calls", "message": {"content": json.dumps(plan)}},
        ]})
        request = {"operation": "analyze", "model": "fixture", "tool_choice": "none", "messages": []}
        with patch.dict(sys.modules, modules), patch("httpx.post", return_value=response):
            result = fusion_runtime.execute(request)
        self.assertEqual(result["result"], plan)
        self.assertTrue(result["recovered_json"])

    def test_broken_stream_does_not_resend_a_request_after_receiving_data(self):
        route = {"model": "fixture", "api_key": "test-key", "api_base": "https://example.invalid"}
        modules = {
            "core.api_urls": SimpleNamespace(chat_completions_url=lambda base: base),
            "web.core.text_apis": SimpleNamespace(effective_text_api=lambda key: route),
        }
        response = SimpleNamespace(status_code=200, headers={"content-type": "text/event-stream"},
                                   iter_lines=lambda: ['data: {"choices":[{"delta":{"reasoning_content":"partial"}}]}'])
        request = {"operation": "analyze", "model": "fixture", "stream_reply": True, "messages": []}
        with patch.dict(sys.modules, modules), patch.object(httpx, "stream", return_value=nullcontext(response)), \
                patch.object(httpx, "post") as post, self.assertRaisesRegex(ValueError, "未收到完整的结束状态"):
            fusion_runtime.execute(request)
        post.assert_not_called()

    def test_streamed_chat_assembles_tool_fragments_and_publishes_only_text(self):
        chunks = [
            {"choices": [{"delta": {"reasoning_content": "internal"}}]},
            {"choices": [{"delta": {"tool_calls": [
                {"index": 0, "id": "fixture", "function": {"name": "read_source", "arguments": '{"path":'}},
            ]}}]},
            {"choices": [{"delta": {"tool_calls": [
                {"index": 0, "function": {"arguments": '"lib/main.dart"}'}},
            ]}, "finish_reason": "tool_calls"}]},
            {"usage": {"prompt_tokens": 21}, "choices": []},
        ]
        response = SimpleNamespace(iter_lines=lambda: ["data: " + json.dumps(item) for item in chunks] + ["data: [DONE]"])
        emit = Mock()
        parsed = fusion_runtime.streamed_completion(response, emit)
        self.assertEqual(parsed["choices"][0]["finish_reason"], "tool_calls")
        call = parsed["choices"][0]["message"]["tool_calls"][0]
        self.assertEqual(json.loads(call["function"]["arguments"]), {"path": "lib/main.dart"})
        emit.assert_not_called()

    def test_older_source_stays_in_transcript_and_outbound_keeps_line_reference(self):
        tool = {"role": "tool", "tool_call_id": "fixture", "content": json.dumps({
            "path": "lib/main.dart", "start": 26, "end": 60,
            "text": "   26 | onTap: enterGame,\n" + "x" * 20_000,
        })}
        projected = analysis_model.outbound_messages([tool])[0]
        self.assertIn("evidence/source/lib/main.dart.md#L26-L60", projected["content"])
        self.assertIn("onTap: enterGame", projected["content"])
        self.assertIn("text", json.loads(tool["content"]))

    def test_scene_reads_group_contiguous_dart_lines_without_expanding_file_access(self):
        files = SourceFiles(dict(commit="c", root=Path("."), source=Path("."), scene_mode=True), {"screens": {}})
        path = "lib/root.dart"
        with patch.object(files, "_index", return_value=(None, {path: "id"}, [])), \
             patch.object(files, "_load", return_value=["line"] * 500) as read:
            self.assertEqual(files.call("read_source", dict(path=path))["end"], 120)
            self.assertEqual(files.call("read_source", dict(path=path, start=41, end=400))["end"], 280)
            self.assertEqual(files.call("read_source", dict(path=path, start=41, end=46))["end"], 46)
            self.assertEqual(files.call("read_source", dict(path="repository/" + path))["end"], 40)
            read.return_value = ["a" * 300] * 500
            self.assertLessEqual(files.call("read_source", dict(path=path))["end"], 40)
            with self.assertRaises(ValueError):
                files.call("read_source", dict(path="../private.dart"))

    def test_git_read_is_pinned_and_scoped_and_search_finds_callback(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            git = tool("git")
            run([git, "init", "-q"], root)
            app = root / "apps" / "fixture"
            dart = app / "lib" / "main.dart"
            dart.parent.mkdir(parents=True)
            dart.write_text("void openEditor() {}\nfinal apiKey = 'fixture-secret';\n", encoding="utf-8")
            sibling = root / "lib" / "sibling.dart"
            sibling.parent.mkdir()
            sibling.write_text("void otherApp() {}", encoding="utf-8")
            shared = root / "packages" / "shared" / "lib" / "bridge.dart"
            shared.parent.mkdir(parents=True)
            shared.write_text("void openSharedGallery() {}", encoding="utf-8")
            env_file = app / ".env"
            env_file.write_text("PRIVATE=fixture", encoding="utf-8")
            (app / "pubspec.yaml").write_text("name: fixture\n", encoding="utf-8")
            manifest = app / "android" / "app" / "src" / "main" / "AndroidManifest.xml"
            manifest.parent.mkdir(parents=True)
            manifest.write_text('<uses-permission android:name="android.permission.CAMERA" />\n', encoding="utf-8")
            overlooked = app / "lib" / "generated" / "history.dart"
            overlooked.parent.mkdir()
            overlooked.write_text(
                "class HistoryPage extends StatelessWidget {\n"
                "  Widget build(BuildContext context) => Text('History');\n}\n",
                encoding="utf-8",
            )
            run([git, "add", "."], root)
            run([git, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "fixture"], root)
            commit = run([git, "rev-parse", "HEAD"], root).decode().strip()
            dart.write_text("void uncommitted() {}", encoding="utf-8")
            config = {"root": root, "source": app, "commit": commit}
            sources = SourceFiles(config, {"screens": {}})
            result = sources.call("read_source", {"path": "lib/main.dart", "start": 1, "end": 2})
            self.assertEqual(result["commit"], commit)
            self.assertIn("openEditor", result["text"])
            self.assertNotIn("fixture-secret", result["text"])
            result = sources.call("search_source", {"query": "openEditor"})
            self.assertEqual(result["hits"][0]["line"], 1)
            self.assertFalse(sources.call("search_source", {"query": "uncommitted"})["hits"])
            ref = sources.call("search_source", {"query": "openEditor"})["hits"][0]["reference"]
            self.assertIn("openEditor", sources.call("read_source", {"path": ref.split("(")[1][:-1]})["text"])
            ref = sources.document("failure", "Failed click", {"Expected": "Editor"})
            self.assertIn("Editor", sources.call("read_source", {"path": ref.split("(")[1][:-1]})["text"])
            for path in ("../../lib/sibling.dart", ".env", "lib/sibling.dart", str(dart)):
                with self.assertRaisesRegex(ValueError, "源码范围"):
                    sources.call("read_source", {"path": path})
            self.assertIn("name: fixture", sources.call("read_source", {"path": "pubspec.yaml"})["text"])
            hits = sources.call("search_source", {"query": "android.permission.CAMERA", "directory": "android"})["hits"]
            self.assertEqual([(hit["path"], hit["line"]) for hit in hits],
                             [("android/app/src/main/AndroidManifest.xml", 1)])
            self.assertFalse(sources.call("search_source", {"query": "PRIVATE=fixture"})["hits"])
            self.assertFalse(sources.call("search_source", {"query": "otherApp"})["hits"])
            shared_hits = sources.call("search_source", {"query": "openSharedGallery", "scope": "repository"})["hits"]
            self.assertEqual(shared_hits[0]["path"], "repository/packages/shared/lib/bridge.dart")
            shared_ref = shared_hits[0]["reference"].split("(")[1][:-1]
            self.assertIn("openSharedGallery", sources.call("read_source", {"path": shared_ref})["text"])

            path = "lib/generated/history.dart"
            proof = planning.evidence(config)
            self.assertNotIn(path, proof["screens"])
            broadened = SourceFiles(config, proof)
            self.assertTrue(broadened.call("read_source", {"path": path})["indexed"])
            expected = {"profile": {"positioning": "Demo", "features": [{"name": "History", "evidence": path}]},
                        "recipe": {"summary": "History demo", "targets": [
                            {"id": f"view-{n}", "title": f"Page {n}", "evidence": path,
                             "ready": ["widget:HistoryPage", "History"]} for n in range(4)]},
                        "injection": {"reason": "Built-in evidence"}}
            planning.validate_plan(expected, proof, "none")
            restored = planning.evidence(config, extra_files=planning.recipe_evidence_files(expected))
            planning.validate_plan(expected, restored, "none")

    def test_cancelling_a_running_request_prevents_followup_reads_and_requests(self):
        response = {"tool_message": {"role": "assistant", "tool_calls": [
            {"id": "read-1", "function": {"name": "read_source", "arguments": '{"path":"lib/main.dart"}'}},
        ]}}
        source = Mock()
        cancelled = False

        def finish_request(request):
            nonlocal cancelled
            cancelled = True
            return response

        def check_cancelled():
            if cancelled:
                raise InterruptedError("cancelled")

        with patch.object(analysis_model.fusion, "owner_call", side_effect=finish_request) as owner:
            with self.assertRaises(InterruptedError):
                analysis_model.send("analyze", "fixture", [{"role": "user", "content": "Plan"}],
                                    source=source, trace=Mock(), check_cancelled=check_cancelled)
        owner.assert_called_once()
        source.call.assert_not_called()

    def test_tool_results_and_failure_image_reach_next_model_request(self):
        assistant = {"role": "assistant", "content": None, "reasoning_content": "gateway replay",
                     "tool_calls": [{"id": "read-1", "function": {
                         "name": "read_source", "arguments": '{"path":"lib/main.dart"}',
                     }}]}
        messages = [{"role": "system", "content": "Plan"},
                    {"role": "user", "content": '{"device_feedback":"failed click"}'}]
        source = Mock()
        source.call.return_value = {"path": "lib/main.dart", "text": "onTap: openEditor"}
        trace = Mock()
        with TemporaryDirectory() as directory:
            base = Path(directory)
            png = BytesIO()
            Image.new("RGB", (16, 32), "green").save(png, "PNG")
            frame = save_failure_frame(base, png.getvalue())
            image = failure_image(base, frame)
            self.assertTrue(image.startswith("data:image/jpeg;base64,"))
            with patch.object(analysis_model.fusion, "owner_call", side_effect=[
                {"tool_message": assistant, "usage": {"prompt_tokens": 80}},
                {"result": {"recipe": {}}, "usage": {"prompt_tokens": 150}},
            ]) as send:
                response = analysis_model.send("analyze", "fixture", messages, source=source, image=image, trace=trace)
            self.assertEqual(response["request_usage"], [{"prompt_tokens": 80}, {"prompt_tokens": 150}])
            second = send.call_args.args[0]["messages"]
            self.assertEqual(second[1]["content"][1]["image_url"]["url"], image)
            self.assertEqual(second[2]["reasoning_content"], "gateway replay")
            self.assertEqual(second[3]["tool_call_id"], "read-1")
            self.assertIn("openEditor", second[3]["content"])
            self.assertNotIn(image, str(trace.call_args_list))
            self.assertNotIn("gateway replay", str(trace.call_args_list))
            (base / frame["file"]).write_bytes(b"invalid")
            self.assertIsNone(failure_image(base, frame))

    def test_900k_compaction_preserves_task_and_frame(self):
        task = {"role": "user", "content": [
            {"type": "text", "text": "original recipe + failed action"},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + "a" * 400_000}},
        ]}
        messages = [{"role": "system", "content": "rules"}, {"role": "user", "content": "a" * 920_000},
                    {"role": "assistant", "content": "verified entry"}, task]
        compacted, stats = analysis_model.compact_context(messages, 1, None)
        self.assertGreaterEqual(stats["before"], fusion_runtime.ANALYSIS_COMPACT_TOKENS)
        self.assertLess(stats["after"], fusion_runtime.ANALYSIS_COMPACT_TOKENS)
        self.assertEqual(compacted[0], messages[0])
        self.assertEqual(compacted[-1], task)
        self.assertIn("verified entry", compacted[1]["content"])
        self.assertLess(fusion_runtime.estimated_tokens([task]), 5000)

    def test_overview_keeps_tabs_without_shipping_every_control(self):
        labels = [str(n) for n in range(12)]
        path = "lib/main.dart"
        proof = {"screens": {path: labels}, "navigation_evidence": {path: {
            "controls": [{"line": 17}], "widgets": ["Main"], "main_tabs": [{"label": "Home"}],
        }}}
        overview = source_overview(proof)
        self.assertEqual(overview["screens"][path], labels[:8])
        self.assertEqual(overview["navigation_evidence"][path]["main_tabs"], [{"label": "Home"}])
        self.assertNotIn("controls", overview["navigation_evidence"][path])
        self.assertIn("controls", proof["navigation_evidence"][path])
