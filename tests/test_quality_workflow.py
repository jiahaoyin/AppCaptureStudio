"""Offline checks for background review, delivery, rollback and device isolation."""
import threading
from unittest import TestCase
from unittest.mock import patch

from PIL import Image
import test_scenes as fixtures
from studio import quality, server, visual_review, workflow as flow
from studio.common import read, save, sha
from studio.models import Batch


def verdict(rows, bad=None):
    return dict(source="model", calls=1, note="已复核", order=[s["target"] for s in rows],
                files={s["target"]: s["sha256"] for s in rows},
                issues={key: dict(kind=value, severity="reject", reason="需核对") for key, value in (bad or {}).items()})


class QualityWorkflow(TestCase):
    def setUp(self):
        with patch.object(fixtures, "NAMES", fixtures.NAMES[:4]):
            fixtures.ScenePipeline.setUp(self)
        self.bad.clear()

    def test_transient_problem_retries_one_target_and_publishes_only_after_recheck(self):
        snap = self.device.photograph.side_effect
        def shoot(target, folder, **kwargs):
            row = snap(target, folder, **kwargs)
            if folder != self.base / "raw":
                self.assertEqual(target.id, "tab-1")
                Image.new("RGB", (360, 640), "purple").save(folder / row["file"])
                row["sha256"] = sha(folder / row["file"])
            return row
        self.device.photograph.side_effect = shoot
        def inspect(base, rows, analysis, *, previous):
            if not previous:
                return verdict(rows, {"tab-1": "loading"})
            self.assertEqual(read(self.base / "candidates.json")[1]["sha256"], previous["files"]["tab-1"])
            self.assertNotEqual(rows[1]["sha256"], previous["files"]["tab-1"])
            return verdict(rows)
        with patch.object(visual_review, "review", side_effect=inspect), patch("studio.quality.time.sleep"):
            flow.process(self.job)
        self.assertEqual(self.device.photograph.call_count, 5)
        detail = server.job_detail(self.key)
        self.assertEqual(detail["state"], "review")
        self.assertEqual(len(detail["recommended"]), 4)
        self.assertEqual(detail["visual_review"]["history"][0]["outcome"], "accepted")
        self.assertEqual(detail["visual_review"]["calls"], 2)
        self.assertFalse((self.base / "visual-publish.json").exists())
        self.assertEqual(len(detail["previous_shots"]), 1)

    def test_confirmed_defect_requires_explicit_hash_and_checkpoints_survive_manual_recheck(self):
        with patch.object(quality, "_next", return_value=None), patch.object(
                visual_review, "review", side_effect=lambda b, r, a, **kw: verdict(r, {"tab-2": "empty"})):
            flow.process(self.job)
            detail = server.job_detail(self.key)
            self.assertEqual(detail["state"], "attention")
            self.assertEqual(len(detail["recommended"]), 3)
            event = detail["events"][-1]["seq"]
            with self.assertRaises(ValueError):
                flow.recheck(self.key, event-1)
            flow.recheck(self.key, event)
            with self.assertRaises(ValueError):
                flow.recheck(self.key, event)
            flow.process(flow._claim_next())
            self.assertEqual(self.device.photograph.call_count, 4)
        files = [row["file"] for row in detail["shots"]]
        with self.assertRaisesRegex(ValueError, "问题图"):
            flow.deliver(self.key, files, confirmed_issues=["stale"])
        rejected_hash = detail["shots"][2]["sha256"]
        flow.deliver(self.key, files, confirmed_issues=[rejected_hash])
        self.assertEqual(read(self.base / "delivery/visual-review.json")["confirmed_issues"], [rejected_hash])

    def test_recheck_with_only_three_eligible_shots_fills_the_missing_slot(self):
        flow.process(self.job)
        rows = flow.shots(self.base)
        save(self.base / "candidates.json", rows[:3])
        flow.mark(self.key, "attention", "待补一张", "review")
        flow.recheck(self.key, flow.job_events(self.key)[-1]["seq"])
        flow.process(flow._claim_next())
        self.assertEqual(self.device.photograph.call_count, 5)
        self.assertEqual(flow.get(self.key)["state"], "review")
        self.assertEqual(len(server.job_detail(self.key)["recommended"]), 4)

    def test_unchanged_rejections_survive_other_pages_changing(self):
        flow.process(self.job)
        rows = flow.shots(self.base)
        report = dict(verdict(rows, {"tab-0": "wrong_page", "tab-2": "overlay"}), identity=quality.identity(rows))
        save(self.base / "visual-review.json", report)
        rows[0]["checkpoint"] = "changed"
        prior = quality.current(self.base, rows)
        self.assertEqual(quality.rejected(prior), {"tab-2"})

    def test_channel_down_does_not_auto_clear_an_earlier_confirmed_defect(self):
        flow.process(self.job)
        rows = flow.shots(self.base)
        save(self.base / "visual-review.json",
             dict(verdict(rows, {"tab-1": "loading"}), identity=quality.identity(rows)))
        flow.recheck(self.key, flow.job_events(self.key)[-1]["seq"])
        flow.process(flow._claim_next())
        detail = server.job_detail(self.key)
        self.assertEqual(detail["state"], "attention")
        self.assertEqual(detail["visual_review"]["source"], "local")
        self.assertEqual(quality.rejected(detail["visual_review"]), {"tab-1"})
        self.assertEqual(len(detail["recommended"]), 3)
        self.assertEqual(self.device.photograph.call_count, 4)

    def test_locked_file_during_rollback_keeps_backup_for_next_start(self):
        flow.process(self.job)
        original = read(self.base / "candidates.json")
        journal = self.base / "visual-publish.json"
        with self.assertRaises(PermissionError):
            with quality._workspace(self.base) as stage:
                undo = stage / "previous"
                undo.mkdir()
                (self.base / "candidates.json").rename(undo / "candidates.json")
                save(self.base / "candidates.json", [])
                save(journal, dict(root=stage.name, names=["candidates.json"], after="not-committed"))
                with patch("pathlib.Path.rename", side_effect=PermissionError("busy")):
                    quality.recover_publish(self.base, self.job["config"])
        self.assertEqual(read(undo / "candidates.json"), original)
        quality.recover_publish(self.base, self.job["config"])
        self.assertFalse(journal.exists())
        self.assertEqual(read(self.base / "candidates.json"), original)

    def test_interrupted_publication_restores_original_then_resumes_review_without_relaunch(self):
        flow.process(self.job)
        before = flow.shots(self.base)
        stage = self.base / "visual-abc123"
        undo = stage / "previous"
        undo.mkdir(parents=True)
        (self.base / "candidates.json").rename(undo / "candidates.json")
        save(self.base / "candidates.json", [])
        save(stage / "analysis.json", {})
        save(self.base / "visual-publish.json", dict(root=stage.name, names=["candidates.json","analysis.json"],
                                                     after=flow._digest("never committed")))
        with flow.db() as c:
            c.execute("INSERT INTO job_recovery(job) VALUES (?)", (self.key,))
        flow.mark(self.key, "running", "检查中", "review")
        flow.init()
        self.assertEqual(flow.shots(self.base), before)
        self.assertFalse((self.base / "visual-publish.json").exists())
        resumed = flow._claim_next()
        self.assertEqual(resumed["operation"], "visual:resume")
        flow.process(resumed)
        self.assertEqual(self.device.launch.call_count, 1)
        self.assertEqual(flow.get(self.key)["state"], "review")

    def test_new_job_can_capture_during_visual_wait_and_cancelled_job_does_not_publish(self):
        with flow.db() as c:
            flow.record_event(c, self.key, "queued", "重新排队", "queue")
        other, = flow.enqueue(Batch(projects=["project"], serial="fixture"))
        first, second, release, stop = (threading.Event() for _ in range(4))
        def inspect(base, rows, analysis, **kwargs):
            if base == self.base:
                first.set()
                release.wait(8)
            else:
                second.set()
            return verdict(rows)
        with patch.object(visual_review, "review", side_effect=inspect):
            thread = threading.Thread(target=flow.worker, args=(stop,))
            thread.start()
            try:
                self.assertTrue(first.wait(6))
                self.assertTrue(second.wait(6))
                self.assertFalse(flow.device_lock.locked())
                self.assertEqual(flow.cancel(self.key), "cancelling")
            finally:
                stop.set()
                release.set()
                flow.wake.set()
                thread.join(6)
        self.assertFalse(thread.is_alive())
        self.assertEqual(flow.get(self.key)["state"], "cancelled")
        self.assertFalse((self.base / "visual-review.json").exists())
        self.assertEqual(flow.get(other)["state"], "review")
