import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from studio import scene_routes, workflow
from studio.capture import Device, PageWaitError
from studio.models import Target


SOURCE = """class Demo extends StatelessWidget {
  Widget build(BuildContext context) => MaterialApp(
    home: HomePage(),
    routes: {'/stats': (_) => const StatsPage()},
  );
}
class StatsPage extends StatelessWidget {}
class HomePage extends StatelessWidget {
  Widget build(BuildContext context) =>
    ElevatedButton(onPressed: () => Navigator.pushNamed(context, '/stats'), child: Text('See stats'));
}
"""
REF = "source:lib/main.dart:10:5"


class NamedRoutes(TestCase):
    def extract(self, source):
        root = Path(self.enterContext(TemporaryDirectory()))
        (root / "lib").mkdir()
        (root / "lib/main.dart").write_text(source, encoding="utf-8")
        return scene_routes.for_build(root)

    def test_literal_registration_and_pure_callback_are_both_required(self):
        for source in (SOURCE, SOURCE.replace("Navigator.pushNamed(context, ", "Navigator.of(context).pushNamed(")):
            data, pages = self.extract(source)
            self.assertEqual(pages, ["StatsPage"])
            self.assertEqual(json.loads(base64.b64decode(data)), {REF: ["/stats", "StatsPage"]})

    def test_unproven_parametrized_or_sensitive_routes_are_skipped(self):
        for old, new in (("Navigator.pushNamed(context, '/stats')", "Navigator.pushNamed(context, '/stats', arguments: id)"),
                         ("() => Navigator", "() => enabled ? null : Navigator"),
                         ("const StatsPage()", "StatsPage(id)"),
                         ("'/stats':", "...dynamicRoutes, '/stats':"),
                         ("'/stats':", "'/other':"),
                         ("class StatsPage extends StatelessWidget {}", ""),
                         ("StatelessWidget {}", "StatelessWidget { void f() { ModalRoute.of(context); } }"),
                         ("/stats", "/checkout"),
                         ("ElevatedButton(", "// ElevatedButton("),
                         ("class Demo", "MaterialApp(); class Demo")):
            with self.subTest(new=new):
                self.assertEqual(self.extract(SOURCE.replace(old, new)), ("", []))

    def setUp(self):
        self.device = Device.__new__(Device)
        self.device.probe = True
        self.device.scene_mode = True
        self.device.source_lines = {}
        self.device.scene_pages = {"StatsPage"}
        self.device.scene_target = Target(id="stats", title="Statistics", ready=["widget:StatsPage"], steps=[
            dict(kind="tap", source_ref=REF, label="See stats", before=["Home"], expect=["widget:StatsPage"])
        ])
        self.action = self.device.scene_target.steps[0]
        self.device.foreground = Mock()
        self.device.wait_page = Mock()
        self.device.node = Mock(return_value=(43, 59))
        self.device.adb = Mock()
        self.device._probe_command = Mock(return_value=True)
        self.ref = dict(source=REF, widget="StatsPage", instance=7, view=123456)
        self.row = dict(page=self.ref, x=101, y=305, label="See stats")
        self.device.flutter_labels = Mock(return_value=[self.row])
        self.enterContext(patch("studio.capture.time.sleep"))

    def test_actual_step_uses_private_identity_and_mandatory_postcondition(self):
        workflow._capture_step(self.device, self.action, 1)
        self.device._probe_command.assert_called_once_with(page=self.ref)
        self.device.node.assert_not_called()
        self.device.adb.assert_not_called()
        self.assertEqual([c.args[0] for c in self.device.wait_page.call_args_list], [["Home"], ["widget:StatsPage"]])

    def test_no_second_tap_on_lost_acknowledgment_or_transition_failure(self):
        self.device._probe_command.return_value = None
        self.device.wait_page.side_effect = [True, PageWaitError(["widget:StatsPage"])]
        with self.assertRaises(PageWaitError):
            workflow._capture_step(self.device, self.action, 1)
        self.device._probe_command.assert_called_once()
        self.device.adb.assert_not_called()

    def test_explicit_refusal_falls_back_to_newly_located_point(self):
        self.device._probe_command.return_value = False
        workflow._capture_step(self.device, self.action, 1)
        self.device._probe_command.assert_called_once()
        self.device.adb.assert_called_once_with("shell", "input", "tap", "43", "59")

    def test_old_probe_wrong_page_ambiguous_controls_and_setup_are_excluded(self):
        for rows in ([], [dict(self.row, page=None)], [dict(self.row, page=dict(self.ref, widget="OtherPage"))],
                     [self.row, dict(self.row, page=dict(self.ref, instance=8))]):
            self.device.flutter_labels.return_value = rows
            self.assertIsNone(self.device._open_named_page(self.action))
        self.device.flutter_labels.return_value = [self.row]
        self.assertIsNone(self.device._open_named_page(self.action.model_copy()))
        self.device.scene_target.steps.append(self.action.model_copy())
        self.assertIsNone(self.device._open_named_page(self.action))
        self.device._probe_command.assert_not_called()
