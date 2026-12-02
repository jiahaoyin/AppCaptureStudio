import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from studio import recovery, workflow as flow
from studio.capture import Device, FIRST_LAUNCH_TERMS, PageWaitError
from studio.common import read, save, sha
from studio.models import Recipe


class ProductionRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="appcapture-retry-test-")).resolve()
        self.addCleanup(self.clean)
        override = patch.object(flow, "DATA", self.root)
        override.start()
        self.addCleanup(override.stop)
        flow.init()

    def clean(self):
        for item in sorted(self.root.rglob("*"), key=lambda path: len(path.parts), reverse=True):
            if item.is_dir():
                item.rmdir()
            else:
                item.unlink()
        self.root.rmdir()

    def enqueue(self, key, config=None):
        with flow.db() as conn:
            conn.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)",
                         (key, "p", "App", "queued", "", "", json.dumps(config or {"input_sha": "sha"}), "auto", "emulator"))

    def make_due(self, key):
        with flow.db() as conn:
            conn.execute("UPDATE job_recovery SET retry_at=? WHERE job=?", ("2000-01-01T00:00:00+00:00", key))

    def test_terms_gate_is_recognized_only_on_one_page_and_allows_authorized_retry(self):
        device = Device.__new__(Device)
        agreement = "I have read and agree to the Privacy Policy and Terms of Use"
        device.page_snapshots = Mock(return_value=[[agreement], ["Child Safety", "Agree & Continue"]])
        self.assertFalse(device.first_launch_terms())
        device.page_snapshots.return_value = [[agreement, "Agree & Continue"]]
        self.assertTrue(device.first_launch_terms())
        category, _ = recovery.classify(ValueError(FIRST_LAUNCH_TERMS), "device")
        self.assertEqual(category, "terms")
        self.assertIn(category, recovery.APPROVAL_RETRY)
        self.assertNotIn(category, recovery.DELAYS)

    def test_jovelle_overlay_detection_requires_the_title_and_matching_button(self):
        device = Device.__new__(Device)
        for title, button in (
            ("Terms & Privacy", "Agree"),
            ("Data & AI Transparency", "I Understand & Agree"),
        ):
            with self.subTest(title=title):
                device.page_snapshots = Mock(return_value=[[title], [button]])
                self.assertFalse(device.first_launch_terms())
                device.page_snapshots.return_value = [[title, button]]
                self.assertTrue(device.first_launch_terms())

    def test_adb_closed_transport_can_retry_on_the_selected_device(self):
        category, message = recovery.classify(ValueError("error: closed"), "capture")
        self.assertEqual(category, "device")
        self.assertIn("设备连接中断", message)
        self.assertTrue(recovery.DELAYS[category])

    def test_backoff_survives_restart_and_does_not_block_other_apps(self):
        self.enqueue("first")
        self.enqueue("second")
        first = flow._claim_next()
        flow.mark("first", "running", "calling model", "analysis")
        flow._record_failure(first, ValueError("平台模型 HTTP 429"))
        before = flow.recovery_status("first")
        self.assertEqual((before["attempt"], before["limit"], before["category"]), (1, 3, "network"))
        self.assertEqual(flow.get("first")["state"], "waiting")
        flow.init()
        self.assertEqual(flow.recovery_status("first"), before)
        self.assertEqual(flow._claim_next()["id"], "second")
        flow.mark("second", "review", "ok", "review")
        self.assertIsNone(flow._claim_next())
        for _ in range(3):
            self.make_due("first")
            self.assertEqual(flow._claim_next()["id"], "first")
            flow._record_failure(first, ValueError("平台模型 HTTP 503"))
        self.assertEqual(flow.get("first")["state"], "failed")
        self.assertEqual(flow.recovery_status("first")["attempt"], 3)
        self.assertIsNone(flow.recovery_status("first")["retry_at"])
        event = flow.job_events("first")[-1]["seq"]
        self.assertTrue(flow.approval_retry_available("first", event))
        self.assertFalse(flow.retry_from_approval("first", event - 1))
        self.assertTrue(flow.retry_from_approval("first", event))
        self.assertFalse(flow.retry_from_approval("first", event))
        self.assertEqual(flow._claim_next()["serial"], "emulator")

    def test_short_page_retry_reserves_worker_before_the_next_app(self):
        self.enqueue("first")
        self.enqueue("second")
        first = flow._claim_next()
        flow.mark("first", "running", "waiting for a page", "capture")
        flow._record_failure(first, PageWaitError(("Album Selection",), screenshot=True))
        status = flow.recovery_status("first")
        self.assertIn("10 秒后优先重试", flow.get("first")["note"])
        due = datetime.fromisoformat(status["retry_at"])
        flow.init()
        with patch.object(flow, "now", return_value=(due - timedelta(seconds=1)).isoformat()):
            self.assertIsNone(flow._claim_next())
            self.assertEqual(flow.get("second")["state"], "queued")
        with patch.object(flow, "now", return_value=due.isoformat()):
            self.assertEqual(flow._claim_next()["id"], "first")
            self.assertIn("已开始自动重试", flow.get("first")["note"])
        self.assertEqual(flow._claim_next()["id"], "second")

    def test_invalid_retry_date_recovers_instead_of_leaving_the_job_waiting(self):
        self.enqueue("first")
        first = flow._claim_next()
        flow.mark("first", "running", "waiting for a page", "capture")
        flow._record_failure(first, PageWaitError(("Album Selection",), screenshot=True))
        with flow.db() as conn:
            conn.execute("UPDATE job_recovery SET retry_at='invalid' WHERE job='first'")
        self.assertEqual(flow._claim_next()["id"], "first")
        self.assertIsNone(flow.recovery_status("first")["retry_at"])

    def test_restart_attempts_are_bounded_and_configuration_fails_early(self):
        self.enqueue("broken")
        for _ in range(flow.MAX_RESTARTS):
            self.assertEqual(flow._claim_next()["id"], "broken")
            flow.init()
            self.assertEqual(flow.get("broken")["state"], "queued")
        self.assertEqual(flow._claim_next()["id"], "broken")
        flow.init()
        self.assertEqual(flow.get("broken")["state"], "attention")
        self.assertEqual(flow.recovery_status("broken")["category"], "interrupted")
        self.enqueue("forbidden")
        row = flow._claim_next()
        flow.mark("forbidden", "running", "calling model", "analysis")
        flow._record_failure(row, ValueError("平台模型 HTTP 403，请核对平台渠道配置"))
        self.assertEqual(flow.get("forbidden")["state"], "failed")
        self.assertFalse(flow.approval_retry_available("forbidden", flow.job_events("forbidden")[-1]["seq"]))

    def test_feishu_approval_shares_caller_transaction_and_checks_legacy_plan_error(self):
        self.enqueue("pending")
        flow.mark("pending", "failed", "模型方案未通过配置校验：targets.ready 应是字符串", "analysis")
        event = flow.job_events("pending")[-1]["seq"]
        with patch.object(flow.wake, "set") as wake:
            with self.assertRaisesRegex(RuntimeError, "rollback approval"):
                with flow.db() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    self.assertTrue(flow.approval_retry_available("pending", event, conn=conn))
                    self.assertTrue(flow.retry_from_approval("pending", event, conn=conn))
                    self.assertFalse(flow.approval_retry_available("pending", event, conn=conn))
                    raise RuntimeError("rollback approval")
            self.assertTrue(flow.approval_retry_available("pending", event))
            self.assertEqual(flow.get("pending")["state"], "failed")
            wake.assert_not_called()

    def test_capture_retries_from_verified_checkpoints_without_rebuilding(self):
        recipe = Recipe.model_validate({"targets": [
            {"id": f"view-{i}", "title": f"View {i}", "ready": f"Heading {i}",
             "steps": [{"kind": "tap", "label": f"Open {i}"}]}
            for i in range(4)
        ]})
        self.enqueue("capture", {"input_sha": "sha", "recipe": recipe.model_dump(),
                                 "mode": "apk", "name": "App"})
        job = flow._claim_next()
        base = flow.folder(job)

        def produce(config, bundle, report):
            apk = bundle / "capture.apk"
            apk.parent.mkdir(parents=True)
            apk.write_bytes(b"package")
            meta = {"package": "example.app", "sha256": sha(apk)}
            save(bundle/"build_attestation.json", meta)
            return meta

        first = Mock()
        retry = Mock()
        calls = []

        def photograph(target, folder, **kwargs):
            calls.append(target.id)
            if calls == ["view-0", "view-1"]:
                raise PageWaitError(target.ready_labels)
            folder.mkdir(exist_ok=True)
            path = folder / f"{target.id}_test.png"
            path.write_bytes(target.id.encode())
            return {"target": target.id, "file": path.name, "width": 320, "height": 640, "sha256": sha(path)}

        first.photograph.side_effect = retry.photograph.side_effect = photograph
        with patch.object(flow, "produce", side_effect=produce) as builder, \
             patch.object(flow, "Device", side_effect=[first, retry]):
            with self.assertRaises(PageWaitError) as raised:
                flow.process(job)
            self.assertEqual(raised.exception.target, "view-1")
            flow._record_failure(job, raised.exception)
            retained = read(base/"candidates.json")[0]
            self.make_due("capture")
            flow.process(flow._claim_next())
            builder.assert_called_once()
        self.assertEqual(calls, ["view-0", "view-1", "view-1", "view-2", "view-3"])
        retry.wait_page.assert_called_once_with(("Heading 0",))
        self.assertEqual(read(base/"candidates.json")[0], retained)
        self.assertEqual(flow.get("capture")["state"], "review")
        self.assertIsNone(flow.recovery_status("capture"))

    def test_retake_restarts_app_replays_prefix_and_replaces_only_selected_candidate(self):
        recipe = Recipe.model_validate({
            "setup": [{"kind": "tap_if_present", "label": "Continue"}],
            "targets": [
                {"id": f"view-{i}", "title": f"View {i}", "ready": f"Heading {i}",
                 "steps": [{"kind": "tap", "label": f"Open {i}"}]}
                for i in range(4)
            ],
        })
        current = {t.id: {"target": t.id, "file": f"{t.id}_old.png"} for t in recipe.targets}
        base = self.root / "retake"
        device = Mock()
        device.photograph.return_value = {"target": "view-2", "file": "view-2_new.png", "width": 320, "height": 640}
        with patch.object(flow, "mark"):
            flow._capture_targets({"id": "retake", "operation": "view-2"}, {}, base,
                                  recipe, device, base / "capture.apk", [], None, current,
                                  {"view-2": "checkpoint"}, "emulator-5554", Mock())
        device.launch.assert_called_once_with(base / "capture.apk", [])
        self.assertEqual([call.args[0].label for call in device.step.call_args_list],
                         ["Continue", "Open 0", "Open 1", "Open 2"])
        self.assertEqual([call.args[0] for call in device.wait_page.call_args_list],
                         [("Heading 0",), ("Heading 1",)])
        self.assertEqual(device.hide_keyboard.call_count, 2)
        self.assertEqual(device.photograph.call_args.args[0].id, "view-2")
        self.assertEqual([shot["file"] for shot in read(base / "candidates.json")],
                         ["view-0_old.png", "view-1_old.png", "view-2_new.png", "view-3_old.png"])

    def test_pending_model_repair_is_retried_and_archives_prior_candidates(self):
        base = self.root / "run"
        analysis = {"fingerprint": "first", "recipe": {}, "injection": {}}
        revised = {"fingerprint": "repaired", "recipe": {"summary": "重新定位页面"}, "injection": {}}
        save(base/"device-feedback.json", {"fingerprint": "first", "observation": {"target": "view-1"}})
        save(base/"candidates.json", [{"target": "view-0"}])
        analyze = Mock(side_effect=[ValueError("平台模型 HTTP 429"), revised])
        with self.assertRaisesRegex(ValueError, "HTTP 429"):
            flow._apply_pending_repair({"commit": "abc"}, base, analysis, analyze, Mock())
        self.assertEqual(flow.shots(base), [{"target": "view-0"}])
        self.assertEqual(flow._apply_pending_repair({"commit": "abc"}, base, analysis, analyze, Mock()), revised)
        self.assertEqual(read(base/"candidates-before-repair.json"), [{"target": "view-0"}])
        self.assertEqual(flow.shots(base), [])
        flow._apply_pending_repair({"commit": "abc"}, base, revised, analyze, Mock())
        self.assertEqual(analyze.call_count, 2)
