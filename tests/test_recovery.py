import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from studio import recovery, workflow as flow
from studio.capture import AppRuntimeError, CapturePresentationError, Device, FIRST_LAUNCH_TERMS, PageWaitError, PermissionBlocked, flutter_runtime_failure
from studio.common import read, save, sha
from studio.models import Action, Recipe


class ProductionRecoveryTests(unittest.TestCase):
    def test_source_anchor_selects_the_icon_instance_from_shared_tab_built_at_one_line(self):
        device = Device.__new__(Device)
        device.probe = True
        source = "source:lib/nav.dart:228:14"
        rows = [
            {"label": source, "x": x, "y": 2836, "owners": ["GestureDetector", "BottomBar"],
             "instances": {"GestureDetector": x, "BottomBar": 1}}
            for x in (168, 504, 1176)
        ]
        rows.append({"label": "icon:grid_view_outlined", "x": 505, "y": 2834,
                     "owners": ["Icon", "GestureDetector", "BottomBar"],
                     "instances": {"GestureDetector": 504, "BottomBar": 1}})
        device.flutter_labels = Mock(return_value=rows)
        self.assertEqual(device.node(source, within="BottomBar", anchor="icon:grid_view_outlined",
                                     require_anchor=True), (504, 2836))
        device.flutter_labels.return_value = [rows[0], rows[-1]]
        with patch("studio.capture.time.monotonic", side_effect=[0, 1, 5]), patch("studio.capture.time.sleep"):
            self.assertIsNone(device.node(source, optional=True, within="BottomBar", anchor="icon:grid_view_outlined",
                                          require_anchor=True))

    def test_shared_source_uses_the_visible_child_after_closing_keyboard(self):
        device = Device.__new__(Device)
        device.probe = True
        source = "source:lib/main.dart:32:10"

        def row(label, x, instance, *, field_value=False):
            return {"label": label, "x": x, "y": 120, "owners": ["GestureDetector", "BottomBar"],
                    "instances": {"GestureDetector": instance, "BottomBar": 10}, "fieldValue": field_value}

        candidates = [row(source, x, i) for i, x in enumerate((40, 100, 160), 1)]
        device.flutter_labels = Mock(side_effect=[
            candidates, [*candidates, row("Chat", 99, 2), row("Chat", 40, 1, field_value=True)],
        ])
        device.hide_keyboard = Mock(return_value=True)
        device.wait_page = Mock()
        self.assertEqual(device.node(source, anchor="Chat", keyboard_guard=["Home", "Search"]), (100, 120))
        device.hide_keyboard.assert_called_once_with()
        device.wait_page.assert_called_once_with(["Home", "Search"], timeout=8)

    def test_anchor_without_source_ref_is_used_for_repeated_card_labels(self):
        device = Device.__new__(Device)
        device.probe = True
        device.foreground = Mock()
        device.node = Mock(return_value=(100, 200))
        device.adb = Mock()
        with patch("studio.capture.time.sleep"):
            device.step(Action(kind="tap", label="Nina", anchor="Defined curls after the big chop"))
        device.node.assert_called_once_with(
            "Nina", False, editable=False, match_index=None, within=None,
            anchor="Defined curls after the big chop", require_anchor=True,
        )

    def test_shared_container_alone_does_not_identify_the_child(self):
        source = "source:lib/main.dart:32:10"
        rows = [
            {"label": source, "x": x, "y": 120, "owners": ["GestureDetector", "BottomBar"],
             "instances": {"GestureDetector": x, "BottomBar": 10}} for x in (40, 100, 160)
        ]
        rows.append({"label": "Chat", "x": 100, "y": 120, "owners": ["Text", "BottomBar"],
                     "instances": {"Text": 20, "BottomBar": 10}})
        self.assertIsNone(Device._anchored_point(rows, source, "chat", "BottomBar"))

    def test_focused_editor_guards_even_a_single_navigation_candidate(self):
        device = Device.__new__(Device)
        device.probe = True
        device.flutter_labels = Mock(side_effect=[
            [{"label": "Chat", "x": 100, "y": 150}, {"label": "Search", "x": 25, "y": 12, "inputFocus": True}],
            [{"label": "Chat", "x": 100, "y": 270}],
        ])
        device.hide_keyboard = Mock(return_value=True)
        device.wait_page = Mock()
        self.assertEqual(device.node("Chat", keyboard_guard=["Home"]), (100, 270))
        device.wait_page.assert_called_once_with(["Home"], timeout=8)

    def test_repeated_control_uses_the_row_containing_the_requested_label(self):
        device = Device.__new__(Device)
        device.probe = True
        source = "source:lib/page.dart:20:8"
        device.flutter_labels = Mock(return_value=[
            {"label": source, "x": 40, "y": 120, "owners": ["Row"], "instances": {"Row": 1}},
            {"label": source, "x": 40, "y": 240, "owners": ["Row"], "instances": {"Row": 2}},
            {"label": "Side neck melt", "x": 94, "y": 240, "owners": ["Row"], "instances": {"Row": 2}},
        ])
        self.assertEqual(device.node(source, within="Row", anchor="Side neck melt"), (40, 240))

    def test_verified_completed_state_skips_a_toggle_and_records_real_evidence(self):
        trace = self.root / "trace"
        device = Mock()
        action = Action(kind="tap", label="Favorite", before=["Favorite"], expect=["Favorited"], skip_if=["Favorited"])
        flow._capture_step(device, action, 1, trace, "detail")
        device.wait_page.assert_called_once_with(["Favorited"], timeout=3)
        device.step.assert_not_called()
        result = json.loads((trace / "route-trace.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(result["verified"], ["Favorited"])
        self.assertTrue(result["skipped"])

    def test_permission_dialog_uses_only_the_current_apps_one_time_microphone_grant(self):
        controller = "com.google.android.permissioncontroller"
        activity = f"abc123 u0 {controller}/com.android.permissioncontroller.permission.ui.GrantPermissionsActivity t177"
        dump = (f"    topResumedActivity=ActivityRecord{{{activity}}}\n"
                f"    * Hist  #0: ActivityRecord{{{activity}}}\n"
                "      launchedFromUid=10233 launchedFromPackage=com.test.app\n")
        device = Device.__new__(Device)
        device.package = "com.test.app"
        device.capture_emulator_permissions = True
        device.permission_attempts = 0
        device.report_permission = Mock()
        device.foreground_package = Mock(return_value=controller)
        device.adb = Mock(return_value=dump.encode())
        device.native_nodes = Mock(return_value=[
            (("Allow Test to record audio?",), "com.android.permissioncontroller:id/permission_message", (90, 400)),
            (("While using the app",), "com.android.permissioncontroller:id/permission_allow_foreground_only_button", (90, 460)),
            (("Only this time",), "com.android.permissioncontroller:id/permission_allow_one_time_button", (90, 520)),
        ])
        device.resolve_permission(controller)
        device.adb.assert_called_with("shell", "input", "tap", 90, 520)
        device.report_permission.assert_called_once()
        device.adb.reset_mock(return_value=True)
        device.adb.return_value = dump.replace("com.test.app", "com.other.app").encode()
        with self.assertRaises(PermissionBlocked):
            device.resolve_permission(controller)
        self.assertTrue(all(call.args[:3] == ("shell", "dumpsys", "activity") for call in device.adb.call_args_list))
        self.assertNotIn(recovery.classify(PermissionBlocked(), "capture")[0], recovery.DELAYS)

    def test_app_bootstrap_exception_reports_source_failure_without_page_retry(self):
        log = ("E/flutter (26495): [ERROR:flutter/runtime/dart_vm_initializer.cc(40)] "
               "Unhandled Exception: LateInitializationError: Field 'balance' has not been initialized.\n"
               "E/flutter (26495): #1      serialize (package:demo/wallet.g.dart:84:39)\n")
        failure = flutter_runtime_failure(log)
        self.assertEqual(failure["frames"], ["package:demo/wallet.g.dart:84:39"])
        category, message = recovery.classify(AppRuntimeError(failure["summary"]), "capture")
        self.assertEqual(category, "app_runtime")
        self.assertIn("balance", message)
        self.assertNotIn(category, recovery.DELAYS)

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

    def test_http_429_uses_the_normal_bounded_network_budget(self):
        self.enqueue("limited")
        self.enqueue("other")
        job = flow._claim_next()
        for number, seconds in enumerate(recovery.DELAYS["network"], 1):
            flow.mark("limited", "running", "分析", "analysis")
            flow._record_failure(job, ValueError("平台模型 HTTP 429"))
            status = flow.recovery_status("limited")
            self.assertEqual((status["category"], status["attempt"]), ("network", number))
            delay = datetime.fromisoformat(status["retry_at"]) - datetime.fromisoformat(flow.now())
            self.assertAlmostEqual(delay.total_seconds(), seconds, delta=3)
            flow.init()
            if number == 1:
                self.assertEqual(flow._claim_next()["id"], "other")
                flow.mark("other", "review", "已采集", "review")
            self.assertIsNone(flow._claim_next())
            self.make_due("limited")
            job = flow._claim_next()
            self.assertEqual(job["id"], "limited")
        flow._record_failure(job, ValueError("平台模型 HTTP 429"))
        self.assertIsNone(flow.recovery_status("limited")["retry_at"])
        self.assertEqual(flow.get("limited")["state"], "failed")

    def test_upgrade_releases_only_obsolete_automatic_waits(self):
        for key in ("legacy", "cancelled", "network"):
            self.enqueue(key)
        with flow.db() as conn:
            for key, state, kind in (("legacy", "waiting", "quota"), ("cancelled", "cancelled", "quota"),
                                     ("network", "waiting", "network")):
                flow.record_event(conn, key, state, "fixture", "analysis")
                conn.execute("""INSERT INTO job_recovery(job, category, stage, retry_at, interruptions)
                                VALUES (?, ?, 'analysis', '2099-01-01T00:00:00+00:00', 1)""", (key, kind))
        flow.init()
        flow.init()
        self.assertEqual(flow.get("legacy")["state"], "queued")
        self.assertIsNone(flow.recovery_status("legacy"))
        self.assertEqual(flow.get("cancelled")["state"], "cancelled")
        self.assertEqual(flow.get("network")["state"], "waiting")
        self.assertEqual(flow.recovery_status("network")["retry_at"], "2099-01-01T00:00:00+00:00")
        self.assertEqual(flow._claim_next()["id"], "legacy")
        self.assertIsNone(flow._claim_next())
        with flow.db() as conn:
            self.assertEqual(conn.execute("SELECT interruptions FROM job_recovery WHERE job='legacy'").fetchone()[0], 1)

    def test_cancelled_queue_and_backoff_survive_restart(self):
        self.enqueue("queued")
        self.enqueue("waiting")
        flow.mark("waiting", "running", "正在调用模型", "analysis")
        flow._record_failure(flow.get("waiting"), ValueError("平台模型 HTTP 429"))
        for key in ("queued", "waiting"):
            self.assertEqual(flow.cancel(key), "cancelled")
            self.assertEqual(flow.cancel(key), "cancelled")
        flow.init()
        self.assertIsNone(flow._claim_next())
        self.assertIsNone(flow.recovery_status("waiting"))
        flow.requeue("queued", "auto", "emulator")
        self.assertEqual(flow._claim_next()["id"], "queued")

    def test_running_cancellation_blocks_completion_retry_and_restart(self):
        self.enqueue("one")
        job = flow._claim_next()
        self.assertEqual(flow.cancel("one"), "cancelling")
        with self.assertRaises(flow.JobCancelled):
            flow.mark("one", "review", "done", "review")
        flow._record_failure(job, ValueError("HTTP 503"))
        self.assertEqual(flow.get("one")["state"], "cancelled")
        self.enqueue("two")
        flow._claim_next()
        flow.cancel("two")
        flow.init()
        self.assertEqual(flow.get("two")["state"], "cancelled")
        self.assertIsNone(flow._claim_next())

    def test_worker_prepares_next_job_while_capturing_and_preserves_capture_order(self):
        self.enqueue("first")
        self.enqueue("second")
        stop = threading.Event()
        prepared_second = threading.Event()
        order = []

        def prepare(job):
            if job["id"] == "second":
                prepared_second.set()
            return (job["id"],)

        def capture(job, prepared):
            order.append(job["id"])
            if job["id"] == "first":
                if not prepared_second.wait(3):
                    stop.set()
                    raise RuntimeError("next job was not prepared during capture")
            else:
                stop.set()

        with patch.object(flow, "_prepare", side_effect=prepare), patch.object(flow, "process", side_effect=capture):
            thread = threading.Thread(target=flow.worker, args=(stop,), daemon=True)
            thread.start()
            try:
                thread.join(6)
                self.assertFalse(thread.is_alive())
                self.assertEqual(order, ["first", "second"])
            finally:
                stop.set()
                flow.wake.set()
                thread.join(2)

    def test_worker_keeps_page_retry_ahead_of_prepared_capture(self):
        self.enqueue("first")
        self.enqueue("second")
        stop = threading.Event()
        order = []

        def capture(job, prepared):
            order.append(job["id"])
            if len(order) == 1:
                flow.mark("first", "running", "waiting for page", "capture")
                raise PageWaitError(("Home",))
            if job["id"] == "second":
                stop.set()

        with (
            patch.object(flow, "_prepare", return_value=("prepared",)),
            patch.object(flow, "process", side_effect=capture),
            patch.dict(recovery.DELAYS, page=(0,)),
        ):
            thread = threading.Thread(target=flow.worker, args=(stop,), daemon=True)
            thread.start()
            try:
                thread.join(6)
                self.assertFalse(thread.is_alive())
                self.assertEqual(order, ["first", "first", "second"])
            finally:
                stop.set()
                flow.wake.set()
                thread.join(2)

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

    def test_candva_continue_requires_the_full_welcome_and_one_hit_position(self):
        device = Device.__new__(Device)
        device.probe = True
        device.foreground = Mock()
        device.adb = Mock()
        legal = "By tapping Continue, you agree to our Terms of Service and Privacy Policy."
        rows = [{"label": legal, "x": 10, "y": 28}, {"label": "Continue", "x": 90, "y": 55}]
        device.flutter_labels = Mock(return_value=[rows[1]])
        self.assertFalse(device.advance_capture_welcome())
        device.flutter_labels.return_value = rows + [{"label": "Continue", "x": 5, "y": 9}]
        self.assertFalse(device.advance_capture_welcome())
        device.adb.assert_not_called()
        device.flutter_labels.side_effect = [
            rows + [{"label": "checkbox:unchecked", "x": 12, "y": 20}],
            rows + [{"label": "checkbox:checked", "x": 12, "y": 20}],
            [{"label": "Timer", "x": 90, "y": 55}],
        ]
        self.assertTrue(device.advance_capture_welcome())
        self.assertEqual([call.args[-2:] for call in device.adb.call_args_list], [("12","20"), ("90","55")])

    def test_startup_intro_uses_source_evidence_and_advances_each_panel_once(self):
        device = Device.__new__(Device)
        device.probe = True
        device.foreground = Mock()
        device.adb = Mock()
        def rows(*labels):
            return [{"label": label, "x": i + 10, "y": 30} for i, label in enumerate(labels)]

        intro = "source:lib/bootstrap/example_consent_flow.dart:10:14"
        device.flutter_labels = Mock(return_value=rows("Continue", "Business editor"))
        self.assertFalse(device.advance_capture_welcome())
        device.adb.assert_not_called()
        device.flutter_labels.side_effect = [
            rows("Continue", intro, "Intro 1"),
            rows("Continue", intro, "Intro 1"),
            rows("Continue", intro, "Intro 2"),
            rows("Agree and Continue", "Agree to Continue", "Terms of Service", "Privacy Policy",
                 "I have read and agree to the Terms and Privacy Policy", "checkbox:unchecked"),
            rows("Agree and Continue", "Agree to Continue", "Terms of Service", "Privacy Policy",
                 "I have read and agree to the Terms and Privacy Policy", "checkbox:checked"),
            rows("Business editor"),
        ]
        self.assertTrue(device.advance_capture_welcome())
        self.assertEqual([call.args[-2:] for call in device.adb.call_args_list],
                         [("10", "30"), ("10", "30"), ("15", "30"), ("10", "30")])

    def test_wrong_source_page_does_not_issue_target_action(self):
        device = Mock()
        device.wait_page.side_effect = PageWaitError(["Board"], screen_labels=["Welcome"])
        action = Action(kind="tap", label="Add", before=["Board"], expect=["Editor"])
        with self.assertRaises(PageWaitError) as raised:
            flow._capture_step(device, action, 1)
        device.step.assert_not_called()
        self.assertEqual(raised.exception.action["failure"], "wrong_source_page")

    def test_adb_closed_transport_can_retry_on_the_selected_device(self):
        category, message = recovery.classify(ValueError("error: closed"), "capture")
        self.assertEqual(category, "device")
        self.assertIn("设备连接中断", message)
        self.assertTrue(recovery.DELAYS[category])

    def test_silent_adb_255_only_becomes_device_failure_when_endpoint_is_lost(self):
        device = Device.__new__(Device)
        device.cmd = ["adb.exe", "-s", "emulator-5556"]
        for listing, expected in [(b"List of devices attached\n", "device"), (b"emulator-5556\tdevice\n", "configuration")]:
            with self.subTest(expected=expected), patch(
                "studio.capture.run", side_effect=[ValueError("adb.EXE 退出码 255"), listing]
            ):
                with self.assertRaises(ValueError) as failure:
                    device.adb("shell", "getprop")
                self.assertEqual(recovery.classify(failure.exception, "device")[0], expected)

    def test_startup_matcher_can_resume_at_a_disabled_submit_page(self):
        device = Device.__new__(Device)
        device.probe = True
        device.flutter_labels = Mock(return_value=[
            {"label": "By tapping Get Started, you agree to our Terms of Service and Privacy Policy."},
            {"label": "checkbox:unchecked"},
        ])
        self.assertEqual(device.wait_startup_stage([
            ["How It Works"], ["By tapping Get Started", "checkbox:unchecked"], ["Dashboard"]
        ]), 1)

    def test_avd_capture_retry_uses_software_rendering_after_adb_closed(self):
        self.enqueue("capture")
        with flow.db() as conn:
            conn.execute("UPDATE jobs SET serial=? WHERE id=?", ("avd:Test", "capture"))
        job = flow._claim_next()
        flow.mark("capture", "running", "正在采集", "capture")
        flow._record_failure(job, ValueError("error: closed"))
        self.make_due("capture")
        retry = flow._claim_next()
        recipe = Recipe.model_validate({"targets": [
            {"id": f"view-{i}", "title": f"View {i}", "ready": f"Heading {i}"} for i in range(4)
        ]})
        device = Mock()
        device.software_rendering = False
        with patch("studio.avd.ensure", return_value="emulator-5556"), \
             patch.object(flow, "Device", return_value=device), \
             patch.object(flow, "_capture_targets") as capture:
            flow._capture_attempt(retry, {"mode": "source"}, recipe, {"sha256": "sha", "probe": 1},
                                  [], None, None, None)
        self.assertTrue(device.software_rendering)
        capture.assert_called_once()
        self.assertTrue(any("Flutter 软件渲染" in event["message"] for event in flow.job_events("capture")))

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

    def test_verified_multi_photo_recipe_uses_current_batch_names_in_order(self):
        config = {"name": "Larvis", "commit": read(flow.ROOT / "recipes/verified/larvis.json")["commit"]}
        photos = ["larvis_dorm_heart_hands.png", "larvis_window_peace.png",
                  "larvis_sofa_laugh.png", "larvis_hallway_cheer.png"]
        gallery = [{"kind": "illustration", "name": name, "delivery": "gallery"} for name in photos]
        injection = {"resources": [{"kind": "repo", "name": "private.png"}, *gallery]}
        recipe, resolved_injection = flow._verified_recipe(config, injection)
        self.assertEqual([step["label"] for target in recipe["targets"] for step in target["steps"]
                          if step["kind"] == "pick_image"], photos)
        self.assertEqual(resolved_injection, injection)
        with self.assertRaisesRegex(ValueError, "第 4 张相册原图"):
            flow._verified_recipe(config, {"resources": gallery[:3]})

    def test_prepare_rejects_missing_bound_photo_before_build(self):
        recipe = {"targets": [{"id": f"view-{i}", "title": f"View {i}", "ready": f"Heading {i}"}
                              for i in range(4)],
                  "setup": [{"kind": "pick_image", "label": "old-photo.png"}]}
        self.enqueue("capture", {"input_sha": "sha", "recipe": recipe, "mode": "apk",
                                 "gallery": ["new-photo.png"], "media": {"new-photo.png": "sha"}})
        with patch.object(flow, "produce") as build:
            with self.assertRaisesRegex(ValueError, "old-photo.png"):
                flow._prepare(flow._claim_next())
        build.assert_not_called()

    def test_explicit_reinstall_runs_adb_install_even_when_device_has_same_apk(self):
        device = Device.__new__(Device)
        device.package = "example.app"
        device.activity = ".MainActivity"
        device.software_rendering = False
        device.installed_apk_matches = Mock(return_value=True)
        device.foreground_package = Mock(return_value=device.package)
        device.wait_for_foreground = Mock()
        device.adb = Mock(return_value=b"Success")
        apk = self.root / "capture.apk"

        device.launch(apk)
        self.assertFalse(any(call.args[0] == "install" for call in device.adb.call_args_list))
        device.adb.reset_mock()
        self.assertIn("重新安装", device.launch(apk, force_install=True))
        device.adb.assert_any_call("install", "-r", str(apk), timeout=180)
        device.adb.assert_any_call("shell", "am", "force-stop", device.package)

        device.software_rendering = True
        device.launch(apk)
        device.adb.assert_any_call("shell", "am", "start", "-W", "-n", "example.app/.MainActivity",
                                   "--ez", "enable-impeller", "false",
                                   "--ez", "enable-software-rendering", "true", timeout=80)

    def test_startup_actions_run_from_first_visible_stage_before_business(self):
        recipe = Recipe.model_validate({
            "entry_ready": ["Board"],
            "startup_steps": [
                {"kind": "tap", "label": "Continue", "before": ["Intro"], "expect": ["Terms"]},
                {"kind": "tap", "label": "Agree", "before": ["Terms"], "expect": ["Board"]},
            ],
            "targets": [{"id": f"view-{i}", "title": f"View {i}", "ready": str(i)} for i in range(4)],
        })
        device = Mock()
        device.wait_startup_stage.return_value = 1
        device.photograph.side_effect = lambda target, *_args, **_kwargs: {
            "target": target.id, "file": f"{target.id}.png", "width": 320, "height": 640,
        }
        base = self.root / "startup"
        job = {"id": "job", "operation": "auto", "serial": "emulator"}
        checkpoints = flow._capture_keys(recipe, "same-apk", {}, [], "emulator")
        with patch.object(flow, "_capture_step") as step, patch.object(flow, "mark"):
            flow._capture_targets(job, {"mode": "source"}, base, recipe, device, base/"capture.apk",
                                  [], {"injection": {}}, {}, checkpoints, "emulator", Mock())
        self.assertEqual([call.args[1].label for call in step.call_args_list], ["Agree"])
        self.assertEqual(device.method_calls[0].args, (base/"capture.apk", []))
        device.wait_page.assert_called_once_with(["Board"], startup=True)

    def test_optional_startup_does_not_wait_for_a_dismissed_gate(self):
        recipe = Recipe(entry_ready=["Home"], startup_steps=[
            {"kind": "tap_if_present", "label": "Agree", "before": ["Terms"], "expect": ["Home"]},
            {"kind": "hide_keyboard"},
        ], targets=[{"id": f"view-{i}", "title": "View", "ready": "Home"} for i in range(4)])
        device = Mock()
        device.wait_page.side_effect = [PageWaitError(["Terms"]), None]
        base = self.root / "optional-startup"
        flow._reach_entry(recipe, device, base, Mock())
        device.wait_startup_stage.assert_not_called()
        self.assertEqual([call.args[0].kind for call in device.step.call_args_list], ["hide_keyboard"])
        self.assertEqual([call.args[0] for call in device.wait_page.call_args_list], [["Terms"], ["Home"]])

    def test_absent_optional_button_skips_its_expected_transition(self):
        device = Mock()
        device.step.return_value = None
        result = flow._capture_step(device, Action(kind="tap_if_present", label="Agree", expect=["Home"]),
                                    1, self.root / "optional", "startup")
        self.assertTrue(result["skipped"])
        device.wait_page.assert_not_called()

    def test_device_repair_budget_is_committed_after_launch(self):
        base = self.root / "repair-budget"
        recipe = Recipe(targets=[{"id": f"view-{i}", "title": "View", "ready": str(i)} for i in range(4)])
        save(base / "device-feedback.json", {"fingerprint": "old", "applied_fingerprint": "repaired",
                                            "round": 1, "completed_rounds": 0})
        job = {"id": "repair-budget", "operation": "auto"}
        device = Mock()
        device.launch.side_effect = ValueError("network fixture")
        with self.assertRaisesRegex(ValueError, "network fixture"):
            flow._capture_targets(job, {}, base, recipe, device, base / "capture.apk", [],
                                  {"fingerprint": "repaired", "injection": {}}, {}, {}, "emulator", Mock())
        self.assertEqual(read(base / "device-feedback.json")["completed_rounds"], 0)
        device.launch.side_effect = None
        device.step.side_effect = PageWaitError(["blocked"])
        recipe.targets[0].steps = [Action(kind="tap", label="Open")]
        with self.assertRaises(PageWaitError):
            flow._capture_targets(job, {}, base, recipe, device, base / "capture.apk", [],
                                  {"fingerprint": "repaired", "injection": {}}, {}, {}, "emulator", Mock())
        self.assertEqual(read(base / "device-feedback.json")["completed_rounds"], 1)

    def test_repeated_evidence_collection_does_not_consume_repair_rounds(self):
        base = self.root / "feedback-budget"
        proof = {"screens": {}, "navigation_evidence": {}}
        device = Mock()
        device.seed_observations.side_effect = lambda _proof: {"visible_labels": ["Home"]}
        analysis = {"fingerprint": "first", "injection": {}}
        recipe = {"targets": []}
        failure = PageWaitError(["Open"], screen_labels=["Home"])
        with patch("studio.planning.evidence", return_value=proof):
            for _ in range(2):
                flow._feedback_for_plan({}, base, device, None, failure, analysis, recipe, "route", {})
            feedback = read(base / "device-feedback.json")
            self.assertEqual((feedback["round"], feedback["completed_rounds"]), (1, 0))
            save(base / "device-feedback.json", {**feedback, "completed_rounds": 1})
            flow._feedback_for_plan({}, base, device, None, failure, {**analysis, "fingerprint": "second"},
                                    recipe, "route", {})
        feedback = read(base / "device-feedback.json")
        self.assertEqual((feedback["round"], feedback["completed_rounds"]), (2, 1))

    def test_device_verified_screenshot_overrides_filename_heuristics(self):
        self.assertTrue(flow.is_feedback({"title": "Report Content", "ready": ["Cancel"]}))
        self.assertFalse(flow.is_feedback({"title": "Report Content", "device_verified": True}))
        with self.assertRaises(CapturePresentationError):
            Device.check_feedback(["Feedback", "Submit", "Description"])

    def test_dedicated_avd_replays_after_foreground_loss_without_another_uninstall(self):
        from studio.capture import ForegroundLost

        self.enqueue("capture")
        with flow.db() as conn:
            conn.execute("UPDATE jobs SET serial=? WHERE id=?", ("avd:Demo", "capture"))
        job = flow._claim_next()
        recipe = Recipe.model_validate({"entry_ready": ["Board"], "targets": [
            {"id": f"view-{i}", "title": f"View {i}", "ready": str(i)} for i in range(4)
        ]})
        device = Mock()
        device.package = "example.app"
        device.apk_sha = "sha"
        device.launch.side_effect = [ForegroundLost("example.app", "launcher"), "复用已校验安装"]
        device.photograph.side_effect = lambda target, *_args, **_kwargs: {
            "target": target.id, "file": f"{target.id}.png", "width": 320, "height": 640,
        }
        with patch.object(flow.preferences, "current", return_value={"dedicated_capture_avd": "Demo"}), \
                patch("studio.avd.ensure", return_value="emulator-5556"), \
                patch.object(flow, "Device", return_value=device), patch("studio.cleanup.record_install"):
            flow._capture_attempt(job, {"mode": "source"}, recipe,
                                  {"sha256": "sha", "package": device.package}, [], None, None, None)

        self.assertEqual([call.kwargs for call in device.launch.call_args_list], [
            {"force_install": False, "clean_install": "Demo"}, {"force_install": False},
        ])
        receipt = read(flow.folder(job) / "clean-startup.json")
        self.assertEqual((receipt["state"], receipt["entry"]), ("passed", ["Board"]))
        self.assertEqual(flow.get("capture")["state"], "review")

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
        first.first_launch_terms.return_value = False
        retry.first_launch_terms.return_value = False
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
        device.launch.assert_called_once_with(base / "capture.apk", [], force_install=False)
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
        save(base/"device-feedback.json", {"fingerprint": "first", "round": 1, "completed_rounds": 0,
                                          "observation": {"target": "view-1"}})
        shot = {"target": "view-0", "file": "view-0.png"}
        save(base/"candidates.json", [shot])
        analyze = Mock(side_effect=[ValueError("平台模型 HTTP 429"), revised])
        with self.assertRaisesRegex(ValueError, "HTTP 429"):
            flow._apply_pending_repair({"commit": "abc"}, base, analysis, analyze, Mock())
        self.assertEqual(read(base / "device-feedback.json")["completed_rounds"], 0)
        self.assertEqual(flow.shots(base), [shot])
        self.assertEqual(flow._apply_pending_repair({"commit": "abc"}, base, analysis, analyze, Mock()), revised)
        self.assertEqual(read(base / "device-feedback.json")["completed_rounds"], 0)
        self.assertEqual(read(base/"candidates-before-repair.json"), [shot])
        self.assertEqual(flow.shots(base), [shot])
        flow._apply_pending_repair({"commit": "abc"}, base, revised, analyze, Mock())
        self.assertEqual(analyze.call_count, 2)

    def test_repair_archive_restores_preview_without_reusing_stale_checkpoints(self):
        base = self.root / "run"
        raw = base / "raw"
        raw.mkdir(parents=True)
        file = raw / "view-0_old.png"
        file.write_bytes(b"original candidate")
        shot = {"target": "view-0", "file": file.name, "sha256": sha(file), "checkpoint": "old"}
        save(base / "candidates.json", [shot])
        flow.preserve_candidates(base)
        save(base / "candidates.json", [])
        recipe = Recipe(targets=[{"id": f"view-{i}", "title": f"View {i}"} for i in range(4)])
        self.assertEqual(flow._checked_candidates(base, recipe, {"view-0": "new"}, True), {})
        self.assertEqual(flow.review_candidates(base, "attention"), [shot])
        self.assertEqual(flow.candidate_path(base, shot), file)
        file.write_bytes(b"invalid candidate")
        self.assertEqual(flow.review_candidates(base, "attention"), [])

    def test_failed_navigation_distinguishes_missing_control_and_wrong_destination(self):
        device = Mock()
        action = Action(kind="tap", label="Alcove", expect=["Blueprint Lab"])
        device.step.side_effect = PageWaitError(("Alcove",))
        with self.assertRaises(PageWaitError) as missing:
            flow._capture_step(device, action, 2)
        self.assertEqual(missing.exception.action["failure"], "selector_missing")
        device.wait_page.assert_not_called()

        device.step.side_effect = None
        device.wait_page.side_effect = PageWaitError(("Blueprint Lab",), screen_labels=("Atrium",))
        with self.assertRaises(PageWaitError) as transition:
            flow._capture_step(device, action, 2)
        self.assertEqual(transition.exception.action["failure"], "transition_unconfirmed")
        self.assertEqual(transition.exception.action["expect"], ["Blueprint Lab"])
