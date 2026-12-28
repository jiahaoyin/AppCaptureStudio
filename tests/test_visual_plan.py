"""End-to-end speculative visual fixes on a temporary Git app with fake ADB and model I/O."""
import json
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from PIL import Image, ImageDraw

import test_scenes as fixtures
from studio import fusion, planning, quality, scenes, workflow as flow
from studio.common import read, sha


class VisualRepairPipeline(TestCase):
    def setUp(self):
        analyze = planning.analyze
        with patch.object(fixtures, "NAMES", fixtures.NAMES[:5]):
            fixtures.ScenePipeline.setUp(self)
        # Keep real source analysis, plan composition, checkpoint and archive checks.
        self.analyze.side_effect = analyze
        self.enterContext(patch.object(planning, "DATA", flow.DATA))
        self.enterContext(patch.object(fusion, "channels", return_value=[
            {"key": "STYLE_ANALYZER", "ready": True, "model": "fixture", "route_fingerprint": "route"},
        ]))
        self.enterContext(patch.object(fusion, "owner_call", side_effect=self.model))
        self.bad.clear()
        self.empty = {"Collections", "Statistics"}
        self.improves = True
        self.seed = False
        self.original = {}
        self.requests = []
        self.snap = self.device.photograph.side_effect
        self.device.photograph.side_effect = self.photograph

    def photograph(self, target, folder, **kwargs):
        shot = self.snap(target, folder, **kwargs)
        seed = folder.parent / "bundle" / "demo" / "records.txt"
        if target.steps[-1].kind != "swipe" and not (target.id == "tab-1" and seed.is_file()):
            self.original.setdefault(target.id, shot["sha256"])
            return shot
        path = folder / shot["file"]
        with Image.open(path) as img:
            image = img.convert("RGB")
        text = seed.read_text(encoding="utf-8") if self.seed else "New viewport"
        ImageDraw.Draw(image).text((50, 70), text, fill="blue")
        image.save(path)
        shot["sha256"] = sha(path)
        if self.improves:
            self.empty.discard(target.title)
        return shot

    def model(self, request, **kwargs):
        content = request["messages"][-1]["content"]
        if request["operation"] == "rank_scenes":
            pages = json.loads(content[0]["text"])["pages"]
            issues = [dict(index=item["index"], kind="empty", severity="reject", reason="untrusted reason")
                      for item in pages if item["title"] in self.empty]
            return {"result": {"order": [item["index"] for item in pages], "issues": issues}}
        self.assertEqual(request["operation"], "analyze")
        self.assertIsInstance(content, list, content)
        feedback = json.loads(content[0]["text"])["device_feedback"]
        self.requests.append(feedback)
        self.assertNotIn("untrusted reason", content[0]["text"])
        self.assertTrue(content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
        if self.seed:
            return {"result": {"recipe_patch": {}, "injection": {
                "reason": "Example records", "resources": [{"name": "records.txt", "kind": "text", "text": "Books"}],
                "preferences": [],
            }}}
        targets = json.loads(request["messages"][-2]["content"])["recipe"]["targets"]
        index = next(i for i, t in enumerate(targets) if t["id"] == feedback["target"])
        target = targets[index]
        steps = deepcopy(target["steps"])
        steps[0]["before"] = targets[index - 1]["ready"]
        steps.append(dict(kind="swipe", label="up", before=target["ready"], expect=target["ready"]))
        return {"result": {"recipe_patch": {"targets": [{"id": target["id"], "steps": steps}]}}}

    def test_repair_rechecks_changed_frame_and_delivers_four_without_bad_candidate(self):
        flow.process(self.job)
        rows = flow._eligible_shots(flow.get(self.key))
        review = quality.current(self.base, rows)
        self.assertEqual([h["outcome"] for h in review["history"]], ["accepted"], review)
        self.assertEqual(flow.get(self.key)["state"], "review")
        self.assertEqual(self.requests[0]["target"], "tab-1")
        self.assertEqual(self.requests[0]["verified_scenes"], ["tab-0", "tab-2", "tab-4"])
        self.assertEqual(quality.rejected(review), {"tab-3"})
        self.assertTrue(read(self.base / "analysis.json")["visual_revision"])
        self.assertEqual(self.device.photograph.call_count, 6)
        for row in rows:
            self.assertEqual(row["target"] == "tab-1", self.original[row["target"]] != row["sha256"])
        with self.assertRaisesRegex(ValueError, "问题图"):
            flow.deliver(self.key, [s["file"] for s in rows])
        selected = quality.recommend(json.loads(flow.get(self.key)["config"])["scene_policy"], rows, review)
        flow.deliver(self.key, [s["file"] for s in selected])
        final = flow._eligible_shots(flow.get(self.key), archived=True)
        self.assertEqual({s["target"] for s in final}, {"tab-0", "tab-1", "tab-2", "tab-4"})

    def test_changed_demo_inputs_reverify_the_whole_affected_set(self):
        self.seed = True
        flow.process(self.job)
        rows = flow._eligible_shots(flow.get(self.key))
        review = quality.current(self.base, rows)
        self.assertEqual([h["outcome"] for h in review["history"]], ["accepted"], review)
        self.assertEqual(flow.get(self.key)["state"], "review")
        self.assertEqual(self.device.photograph.call_count, 10)
        self.assertEqual(len(rows), 5)
        self.assertEqual(quality.rejected(review), {"tab-3"})
        self.assertEqual((self.base / "bundle/demo/records.txt").read_text(encoding="utf-8"), "Books")
        generated = read(self.base / "generated/generated.json")
        self.assertEqual(generated["demo"], str(self.base / "generated" / "media"))
        self.assertEqual(generated["demo"], json.loads(flow.get(self.key)["config"])["demo"])
        self.assertEqual(self.analyze.call_args.args[0]["observations"]["failure_kind"], "demo_not_ready")

    def test_rejected_trials_do_not_overwrite_the_plan_or_usable_frames(self):
        self.improves = False
        flow.process(self.job)
        rows = flow._eligible_shots(flow.get(self.key))
        review = quality.current(self.base, rows)
        self.assertEqual([h["outcome"] for h in review["history"]], ["unchanged", "unchanged"], review)
        self.assertEqual([item["target"] for item in self.requests], ["tab-1", "tab-3"])
        self.assertEqual(flow.get(self.key)["state"], "attention")
        self.assertEqual(self.original, {item["target"]: item["sha256"] for item in rows})
        self.assertEqual(read(self.base / "analysis.json")["local_plan"], "tabs")
        self.assertFalse((self.base / "delivery").exists())
        self.assertEqual(list(self.base.glob("visual-*/")), [])

    def run_missing_core(self, alternate):
        original = scenes.policy
        def policy(*args, **kwargs):
            return dict(original(*args, **kwargs), core=["tab-1"])
        def respond(request, **kwargs):
            if request["operation"] == "analyze":
                self.seed = self.improves = alternate and bool(self.requests)
            return self.model(request, **kwargs)
        with patch.object(scenes, "policy", side_effect=policy), patch.object(fusion, "owner_call", side_effect=respond):
            flow.process(self.job)
        self.assertEqual([r["target"] for r in self.requests], ["tab-1", "tab-1"])
        self.assertIn("swipe", self.requests[1]["visual_feedback"])
        report = read(self.base / "visual-review.json")
        return [h["outcome"] for h in report["history"]]

    def test_core_page_can_take_second_route_after_first_repair_does_not_help(self):
        self.assertEqual(self.run_missing_core(True), ["unchanged", "accepted"])
        self.assertEqual(flow.get(self.key)["state"], "review")
        self.assertEqual(self.device.photograph.call_count, 5 + 1 + 5)

    def test_identical_repeat_plan_does_not_rebuild_or_retake(self):
        self.assertEqual(self.run_missing_core(False), ["unchanged", "unchanged"])
        self.assertEqual(flow.get(self.key)["state"], "attention")
        self.assertEqual(self.device.photograph.call_count, 5 + 1)

    def test_recheck_timeout_cannot_replace_the_last_manually_reviewable_batch(self):
        def respond(request, **kwargs):
            if self.requests and request["operation"] == "rank_scenes":
                raise TimeoutError("offline")
            return self.model(request, **kwargs)
        with patch.object(fusion, "owner_call", side_effect=respond):
            flow.process(self.job)
        rows = flow._eligible_shots(flow.get(self.key))
        review = quality.current(self.base, rows)
        self.assertEqual([h["outcome"] for h in review["history"]], ["unverified"])
        self.assertEqual(quality.rejected(review), {"tab-1", "tab-3"})
        self.assertEqual(self.original, {row["target"]: row["sha256"] for row in rows})
        self.assertEqual(flow.get(self.key)["state"], "attention")
        self.assertEqual(len(self.requests), 1)
