import struct
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from studio import capture, cleanup, page_size, workflow
from studio.common import save


class CleanupTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        patcher = patch.object(workflow, "DATA", root)
        patcher.start()
        self.addCleanup(patcher.stop)
        workflow.init()
        cleanup.init()
        with workflow.db() as conn:
            conn.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)",
                         ("fixture", "project", "Demo", "delivered", "", "", "{}", "auto", "avd:Demo"))
        base = workflow.folder(workflow.get("fixture"))
        self.digest = "0" * 64
        mark = dict(serial="emulator-5554", target="avd:Demo", package="com.example.demo",
                    sha256=self.digest, device_id="0123456789abcdef", installed_path="/data/app/demo/base.apk")
        save(base / "installed.json", mark)
        save(base / "delivery" / "manifest.json", dict(run="fixture", serial=mark["serial"],
             device_target=mark["target"], approved_at="2026-12-01T12:00:00+08:00"))
        save(base / "delivery" / "build_attestation.json", dict(package=mark["package"], sha256=self.digest, debug=True))
        cleanup._discover()
        self.row, = cleanup._rows()

    def test_card_binds_token_and_waits_for_authorization(self):
        cleanup._status(self.row, "pending")
        event = str(cleanup.CARD_OFFSET + self.row["id"])
        self.assertEqual(cleanup.decide("other", event, "uninstall", self.row["token"]), "denied")
        self.assertEqual(cleanup.decide("fixture", event, "uninstall", "wrong"), "denied")
        # No real ADB or connected device is needed to prove that unapproved
        # cleanup never creates a Device or initiates an uninstall.
        with patch.object(cleanup.capture, "devices", return_value=[]), patch.object(cleanup.capture, "Device") as device:
            cleanup._device_work()
            device.assert_not_called()
        self.assertEqual(cleanup.decide("fixture", event, "uninstall", self.row["token"]), "applied")
        self.assertEqual(cleanup.decide("fixture", event, "uninstall", self.row["token"]), "applied")
        self.assertEqual(cleanup.decide("fixture", event, "keep", self.row["token"]), "stale")

    def test_changed_install_is_blocked_and_online_uninstall_is_verified(self):
        cleanup.approve([self.row["id"]])
        current, = cleanup._rows()
        with patch.object(cleanup, "_installation", return_value=("changed", "")), \
             patch.object(cleanup.capture, "Device") as device:
            cleanup._execute(current, set(), {})
            device.assert_not_called()
        self.assertEqual(cleanup.recent()[0]["state"], "blocked")
        cleanup.approve([self.row["id"]])
        current, = cleanup._rows()
        with patch.object(cleanup, "_installation", side_effect=[("matched", self.row["installed_path"]), ("absent", "")]), \
             patch.object(cleanup.capture, "Device") as device:
            device.return_value.adb.return_value = b"Success"
            cleanup._execute(current, set(), {})
            device.return_value.adb.assert_called_once_with(
                "shell", "pm", "uninstall", "--user", "current", "com.example.demo", timeout=30)
        self.assertEqual(cleanup.recent()[0]["state"], "done")

    def test_one_device_card_lists_apps_and_approves_only_the_listed_records(self):
        cleanup._status(self.row, "pending")
        with workflow.db() as conn:
            for key, name, serial in [("second", "Another app", self.row["serial"]), ("third", "USB app", "usb")]:
                conn.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)",
                             (key, "project", name, "delivered", "", "", "{}", "auto", serial))
                conn.execute("""INSERT INTO apk_cleanup
                    (job,serial,target,package,digest,device_id,installed_path,due,state,token)
                    VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (key, serial, self.row["target"] if key == "second" else serial,
                     f"com.example.{key}", self.digest, self.row["device_id"], "/data/app/demo/base.apk",
                     self.row["due"], "pending", "fixture"))
        with patch.object(cleanup, "_connect", return_value=(set(), {})), \
                patch.object(cleanup, "_known_avds", return_value={"Demo"}), \
                patch.object(cleanup.fusion, "owner_call", return_value={"status": "sent"}) as send:
            cleanup._notify()
            cleanup._notify()
        payloads = [call.args[0] for call in send.call_args_list]
        self.assertEqual(len(payloads), 2)
        avd_card = next(item for item in payloads if item["app"] == "Demo")
        usb_card = next(item for item in payloads if item["app"] == "usb")
        self.assertEqual(avd_card["cleanup_list"]["availability"], "startable")
        self.assertEqual({item["name"] for item in avd_card["cleanup_list"]["apps"]}, {"Demo", "Another app"})
        self.assertTrue(avd_card["cleanup_list"]["actionable"])
        self.assertFalse(usb_card["cleanup_list"]["actionable"])
        for card, expected in [(usb_card, "stale"), (avd_card, "applied")]:
            self.assertEqual(cleanup.decide(card["job_id"], card["event_id"], "uninstall", card["approval_token"]), expected)
        self.assertEqual({row["job"]: row["state"] for row in cleanup._rows()},
                         {"fixture": "approved", "second": "approved", "third": "pending"})
        self.assertEqual(cleanup.decide(avd_card["job_id"], avd_card["event_id"], "keep", avd_card["approval_token"]), "stale")

    def test_approved_avd_starts_and_checks_same_device_identity_on_new_port(self):
        cleanup.approve([self.row["id"]])
        serial = "emulator-5566"
        with patch.object(cleanup, "_connect", side_effect=[(set(), {}), ({serial}, {"Demo": [serial]})]), \
                patch.object(cleanup, "_known_avds", return_value={"Demo"}), \
                patch.object(cleanup.avd, "ensure", return_value=serial) as ensure, \
                patch.object(cleanup, "_installation", side_effect=[("matched", self.row["installed_path"]), ("absent", "")]) as verify, \
                patch.object(cleanup.capture, "Device") as device:
            device.return_value.adb.return_value = b"Success"
            cleanup._device_work()
            ensure.assert_called_once_with("Demo")
            self.assertTrue(all(call.args[0]["serial"] == serial and call.args[0]["device_id"] == self.row["device_id"]
                                for call in verify.call_args_list))
            device.assert_called_once_with(serial, {"package": self.row["package"], "activity": ""})
        self.assertEqual(cleanup.recent()[0]["state"], "done")

    def test_offline_notice_is_replaced_with_an_actionable_card_after_reconnect(self):
        cleanup._status(self.row, "pending")
        with workflow.db() as conn:
            conn.execute("UPDATE apk_cleanup SET serial='usb',target='usb' WHERE id=?", (self.row["id"],))
        with patch.object(cleanup, "_connect", side_effect=[(set(), {}), ({"usb"}, {})]), \
                patch.object(cleanup, "_known_avds", return_value=set()), \
                patch.object(cleanup, "_android_id", return_value=self.row["device_id"]), \
                patch.object(cleanup.fusion, "owner_call", return_value={"status": "sent"}) as send, \
                patch.object(cleanup.capture, "Device"):
            cleanup._notify()
            cleanup._notify()
        offline, online = [call.args[0] for call in send.call_args_list]
        self.assertFalse(offline["cleanup_list"]["actionable"])
        self.assertTrue(online["cleanup_list"]["actionable"])
        self.assertNotEqual(offline["event_id"], online["event_id"])
        self.assertEqual(cleanup.decide(offline["job_id"], offline["event_id"], "uninstall",
                                        offline["approval_token"]), "stale")
        self.assertEqual(cleanup.decide(online["job_id"], online["event_id"], "keep",
                                        online["approval_token"]), "applied")


class AndroidCompatibilityTests(TestCase):
    def test_known_16k_notice_can_be_dismissed_without_hiding_future_dialogs(self):
        device = capture.Device.__new__(capture.Device)
        device.package = "com.example.demo"
        device.window_focus = Mock(side_effect=[("android", device.package), (device.package, device.package)])
        device.adb = Mock()
        device.native_nodes = Mock(return_value=[
            (("Android App Compatibility", "", ""), "android:id/alertTitle", (10, 10)),
            (("This app isn’t 16 KB compatible.", "", ""), "android:id/message", (10, 20)),
            (("Don't Show Again", "", ""), "android:id/button1", (10, 30)),
            (("OK", "", ""), "android:id/button2", (20, 30)),
        ])
        device.foreground()
        device.adb.assert_called_once_with("shell", "input", "tap", 20, 30)
        device.window_focus = Mock(return_value=("android", "com.unrelated.app"))
        with self.assertRaises(capture.ForegroundLost):
            device.foreground()
        self.assertEqual(device.adb.call_count, 1)

    def test_elf_load_segments_require_both_alignment_and_congruence(self):
        data = bytearray(120)
        data[:6] = b"\x7fELF\x02\x01"
        struct.pack_into("<Q", data, 32, 64)
        struct.pack_into("<HH", data, 54, 56, 1)
        struct.pack_into("<I", data, 64, 1)
        struct.pack_into("<Q", data, 112, 4096)
        self.assertFalse(page_size._elf_aligned(BytesIO(data)))
        struct.pack_into("<Q", data, 112, 16384)
        self.assertTrue(page_size._elf_aligned(BytesIO(data)))
        struct.pack_into("<Q", data, 80, 4096)
        self.assertFalse(page_size._elf_aligned(BytesIO(data)))
