import json
import tempfile
import threading
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from studio import agent, planning, workflow


class ApplicationConversationTests(TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp)
        self.enterContext(patch.object(workflow, "DATA", self.root))
        workflow.init()
        with workflow.db() as conn:
            conn.executemany("INSERT INTO projects VALUES (?,?)", [
                (project, json.dumps({"name": project, "fusion_id": project})) for project in ("app-a", "app-b")
            ])

    def test_operator_history_is_shared_per_app_and_reaches_the_next_production_plan(self):
        note = "回修时保留首页，优先使用工具页"
        turn = agent.submit("app-a", note, True, "request-a")
        self.assertEqual(agent.submit("app-a", note, True, "request-a"), turn)
        self.assertEqual(agent.events("app-a")["pending"], 1)
        self.assertEqual(agent.events("app-b")["events"], [])

        stop = threading.Event()
        def finish(_):
            stop.set()
            return "已记录，下一次自动采集将读取这条要求。"

        with patch.object(agent, "_answer", side_effect=finish):
            agent.worker(stop)
        self.assertEqual(agent.events("app-a")["pending"], 0)
        workflow.init()
        self.assertEqual([item["kind"] for item in agent.events("app-a")["events"]], ["user", "status", "assistant"])

        screen = "lib/home.dart"
        config = {
            "commit": "abc", "platform": {"record": {"app_name": "A"}, "document": {}},
            "agent_project": "app-a", "agent_job": "new-job",
            "agent_context": agent.production_context("app-a", "abc", job="new-job"),
        }
        channels = [{"key": "STYLE_ANALYZER", "ready": True, "model": "fixture"}]
        raw = {
            "profile": {"positioning": "工具", "features": [{"name": "工具页", "evidence": screen}]},
            "recipe": {"summary": "工具演示", "targets": [
                {"id": f"view-{n}", "title": f"页面 {n}", "ready": "Today", "evidence": screen} for n in range(4)
            ]},
            "injection": {"reason": "内置数据"},
        }
        with patch.object(planning, "evidence", return_value={"screens": {screen: ["Today"]}}), \
             patch.object(planning.fusion, "channels", return_value=channels), \
             patch.object(planning.fusion, "owner_call", return_value={"result": raw}) as send:
            result = planning.analyze(config, self.root / "batch", lambda _: None)
        request = send.call_args.args[0]
        self.assertEqual(request["operation"], "analyze")
        self.assertIn(note, request["messages"][-1]["content"])
        self.assertGreater(result["guidance_id"], 0)
        event = next(item for item in agent.events("app-a")["events"] if item["kind"] == "request")
        self.assertEqual(event["content"], "")
        self.assertEqual(json.loads(agent.event_content("app-a", event["id"])), request["messages"])
        self.assertIsNone(agent.event_content("app-b", event["id"]))
        self.assertEqual(agent.production_context("app-a", "abc", job="other")["previous_validated_summaries"],
                         ["工具演示"])
        self.assertEqual(agent.production_context("app-a", "different")["previous_validated_summaries"], [])

    def test_surfaces_filter_before_pagination_and_keep_guidance_label(self):
        turn = agent.submit("app-a", "以后使用原图", True, "separate-test")
        for i in range(55):
            agent.record("app-a", "capture-1", "auto-not-a-chat-turn", "status", f"自动生产 {i}")
        trace = agent.record("app-a", "capture-1", turn, "request", "模型请求", "instrumentation")
        agent.record("app-a", "", turn, "assistant", "回复", "明白")
        chat = agent.events("app-a", surface="chat")
        self.assertEqual([x["kind"] for x in chat["events"]], ["user", "assistant"])
        self.assertTrue(chat["events"][0]["guidance"])
        self.assertFalse(chat["more"])
        activity = agent.events("app-a", surface="activity")
        self.assertEqual(len(activity["events"]), 40)
        self.assertTrue(activity["more"])
        self.assertEqual([x["id"] for x in agent.events("app-a", surface="trace", turn=turn)["events"]], [trace])
        self.assertEqual(agent.events("app-b", surface="trace", turn=turn)["events"], [])

    def test_reloaded_live_reply_preserves_early_fragments_and_cursor(self):
        turn = agent.submit("app-a", "问一个问题", False, "streaming-test")
        with workflow.db() as conn:
            conn.execute("UPDATE agent_turns SET state='running' WHERE id=?", (turn,))
        for n in range(60):
            agent.record("app-a", "", turn, "delta", "回复", str(n) + ",")
        page = agent.events("app-a", surface="chat")
        self.assertEqual([x["kind"] for x in page["events"]], ["user", "delta"])
        self.assertEqual(page["events"][1]["content"], "".join(str(n) + "," for n in range(60)))
        tail = agent.record("app-a", "", turn, "delta", "回复", "尾")
        self.assertEqual([x["id"] for x in agent.events("app-a", after=page["events"][1]["id"], surface="chat")["events"]], [tail])
