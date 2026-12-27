import json
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from studio import agent, planning, workflow


class ProductionEvidenceTests(TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp)
        self.enterContext(patch.object(workflow, "DATA", self.root))
        workflow.init()
        with workflow.db() as conn:
            conn.executemany("INSERT INTO projects VALUES (?,?)", [
                (project, json.dumps({"name": project, "fusion_id": project})) for project in ("app-a", "app-b")
            ])

    def test_legacy_guidance_is_readable_for_old_jobs_without_starting_a_chat(self):
        note = "回修时保留首页，优先使用工具页"
        with workflow.db() as conn:
            conn.execute("INSERT INTO agent_turns VALUES (?,?,?,?,?,?,?)",
                         ("t", "app-a", "request", note, 1, "queued", 7))
        workflow.init()
        with workflow.db() as conn:
            self.assertEqual(conn.execute("SELECT state FROM agent_turns").fetchone()[0], "interrupted")
        self.assertEqual(agent.production_context("app-b", "abc")["operator_guidance"], [])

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
        with workflow.db() as conn:
            event = conn.execute("SELECT content FROM agent_events WHERE project='app-a' AND kind='request'").fetchone()
            self.assertEqual(json.loads(event[0]), request["messages"])
        self.assertEqual(agent.production_context("app-a", "abc", job="other")["previous_validated_summaries"],
                         ["工具演示"])
        self.assertEqual(agent.production_context("app-a", "different")["previous_validated_summaries"], [])

    def test_no_chat_routes_or_worker(self):
        from studio.server import app
        self.assertFalse(any(route.path.startswith("/api/agent") for route in app.routes))
        self.assertFalse(hasattr(agent, "worker"))
        self.assertFalse(hasattr(agent, "submit"))

    def test_sensitive_trace_is_redacted(self):
        agent.record("app-a", "job", "", "request", "Token", "Bearer example-test-token")
        with workflow.db() as conn:
            content = conn.execute("SELECT content FROM agent_events WHERE project='app-a'").fetchone()[0]
            self.assertNotIn("example-test-token", content)
