"""Exercise the private probe mailbox without an Android device or a real app."""
import json
import shlex
import unittest
from unittest.mock import Mock, patch

from studio.capture import Device, ForegroundLost, PageWaitError
from studio.models import Action


class TabDispatchTests(unittest.TestCase):
    def setUp(self):
        self.device = Device.__new__(Device)
        self.device.package = "test.studio"
        self.device.probe = True
        self.device.probe_dir = "cache"
        self.device.foreground = Mock()
        self.device.hide_keyboard = Mock()
        self.device.adb = Mock(side_effect=self.adb)
        self.route = dict(bar="NavigationBar", page="ReportPage", index=2, count=4)
        self.commands = []
        self.taps = []
        self.reply = {"applied": True}
        self.enterContext(patch("studio.capture.time.sleep"))

    def rows(self, selected=0, offset=0, **fields):
        return [dict(label="Explore", x=700-140*i+offset, y=980, owners=[self.route["bar"]],
                     tab=dict(index=i, selected=selected, count=4, instance=81, view=1700000000000000, **fields))
                for i in range(4)]

    def adb(self, *args, **kwargs):
        if args == ("shell", "date", "+%s"):
            return b"1700000000"
        if args[:3] == ("shell", "input", "tap"):
            self.taps.append(args[3:])
            return b""
        argv = shlex.split(args[1])
        self.assertEqual(argv[:4], ["run-as", "test.studio", "sh", "-c"])
        script = shlex.split(argv[4])
        self.assertEqual(script[:5], ["cd", "cache", "&&", "printf", "%s"])
        body = json.loads(script[5])
        self.commands.append(body)
        if self.reply is None:
            return b""
        return json.dumps({"token": body["token"], **self.reply}).encode()

    def test_dispatch_once_and_confirm_selection_on_both_material_bars(self):
        for bar in ("BottomNavigationBar", "NavigationBar"):
            self.route["bar"] = bar
            self.device.flutter_labels = Mock(side_effect=[self.rows(), self.rows(), self.rows(selected=2)])
            self.assertEqual(self.device.select_tab(self.route), (420, 980))
            body, = self.commands
            self.assertEqual(body["tab"], dict(bar=bar, index=2, selected=0, count=4, instance=81,
                                               view=1700000000000000))
            self.assertEqual(body["expires"], 1700000003000)
            self.assertEqual(self.device.flutter_labels.call_count, 3)
            self.assertEqual(self.taps, [])
            self.commands.clear()

    def test_explicit_rejection_refreshes_geometry_before_using_adb(self):
        self.reply = {"applied": False}
        self.device.flutter_labels = Mock(side_effect=[self.rows(), self.rows(offset=11)])
        self.assertEqual(self.device.select_tab(self.route), (431, 980))
        self.assertEqual(len(self.commands), 1)
        self.assertEqual(self.taps, [("431", "980")])

    def test_missing_or_stale_receipt_requires_evidence_and_never_repeats_action(self):
        for reply in (None, {"applied": False, "token": "stale"}, {"applied": False, "uncertain": True},
                      {"applied": True}):
            self.reply = reply
            self.device.flutter_labels = Mock(return_value=self.rows())
            with self.assertRaises(PageWaitError):
                self.device.select_tab(self.route)
            self.assertEqual(len(self.commands), 1)
            self.assertEqual(self.taps, [])
            self.assertEqual(self.device.flutter_labels.call_count, 3)
            self.commands.clear()
        self.reply = None
        destination = [dict(label="Report", x=5, y=15, owners=["ReportPage"])]
        self.device.flutter_labels = Mock(side_effect=[self.rows(), destination])
        self.assertEqual(self.device.select_tab(self.route), (420, 980))
        self.assertEqual(self.taps, [])

    def test_disabled_and_ambiguous_targets_do_not_send_commands(self):
        second = self.rows()[0]
        second["tab"]["instance"] = 82
        for rows in (self.rows(disabled=1), [*self.rows(), second], [dict(self.rows()[0], tab={"index": 2})]):
            self.device.flutter_labels = Mock(return_value=rows)
            with self.assertRaises(PageWaitError):
                self.device.select_tab(self.route)
        self.device.adb.assert_not_called()

    def test_known_destination_moved_to_a_different_index_is_not_dispatched(self):
        rows = self.rows()
        rows[1]["label"] = "Report"
        self.device.flutter_labels = Mock(return_value=rows)
        with self.assertRaises(PageWaitError):
            self.device.select_tab(dict(self.route, label="Report"))
        self.device.adb.assert_not_called()

    def test_foreground_loss_before_dispatch_preserves_device_error(self):
        self.device.flutter_labels = Mock(return_value=self.rows())
        self.device.foreground.side_effect = [None, ForegroundLost("test.studio", "other.app")]
        with self.assertRaises(ForegroundLost):
            self.device.select_tab(self.route)
        self.device.adb.assert_not_called()

    def test_pre_dispatch_probes_and_field_edit_remain_compatible(self):
        rows = self.rows()
        for row in rows:
            row["tab"].pop("view")
        self.device.flutter_labels = Mock(return_value=rows)
        self.assertEqual(self.device.select_tab(self.route), (420, 980))
        self.assertEqual(self.taps, [("420", "980")])
        self.assertFalse(self.commands)
        action = Action(kind="fill", label="Search", value="test")
        self.assertTrue(self.device._edit_visible_field("Search", action))
        body, = self.commands
        self.assertNotIn("tab", body)
        self.assertEqual(body["value"], "test")
        self.assertEqual(body["expires"], 1700000006000)
