import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from studio import demo_source, startup
from studio.capture import DemoNotReady, Device, PageWaitError
from studio.common import sha
from studio.models import Recipe, Target


MAIN = "import 'welcome.dart'; Widget build() => MaterialApp(home: const WelcomeSplash());"
SPLASH = b"""import 'package:flutter/material.dart';
import 'terms.dart';
class WelcomeSplash extends StatefulWidget {}
class WelcomeState {
  late AnimationController ticker;
  Future<void> finish() async {
    await ticker.forward();
    final agreed = GetStorage().read<bool>('consent') ?? false;
    Navigator.pushReplacement(context, MaterialPageRoute(
      builder: (_) => agreed ? const HomePage() : const ConsentPage(),
    ));
  }
}
"""
TERMS = b"""class ConsentPage {
  Future<void> acknowledge() async {
    await GetStorage().write('consent', true);
    if (!mounted) return;
    Navigator.pushReplacement(context, MaterialPageRoute(builder: (_) => const HomePage()));
  }
}
"""
SHELL = b"""import 'package:flutter/material.dart';
class RootState {
  void initState() {
    super.initState();
    initializeBusiness();
    WidgetsBinding.instance.addPostFrameCallback((_) { showConsentIfNeeded(); });
  }
  Future<void> showConsentIfNeeded() async {
    if (checked || showing) { return; }
    checked = true;
    final bool accepted = await widget.store.has_accepted_agreement();
    if (accepted || !mounted) { return; }
    setState(() => showing = true);
    final bool confirmed = await showAgreementDialog(context);
    if (confirmed) { await widget.store.set_agreement_accepted(); }
    if (!mounted) { return; }
    setState(() => showing = false);
  }
}
Future<bool> showAgreementDialog(BuildContext context) async {
  return await showDialog<bool>(context: context, builder: (_) => Dialog()) == true;
}
"""


class StartupStrategyTest(unittest.TestCase):
    def test_splash_requires_a_pure_animation_and_a_side_effect_free_continuation(self):
        sources = {"lib/welcome.dart": SPLASH, "lib/terms.dart": TERMS}
        selected = startup._splash_candidate(MAIN, sources)
        self.assertIn("WidgetsBinding.instance.endOfFrame", selected[2])
        self.assertIn("GetStorage().read<bool>('consent')", selected[2])
        self.assertEqual(selected[-1], "lib/terms.dart")
        for invalid in (
            {**sources, "lib/welcome.dart": SPLASH.replace(b"await ticker.forward()", b"await db.open()")},
            {**sources, "lib/terms.dart": TERMS.replace(b"if (!mounted)", b"await db.open();\n if (!mounted)")},
        ):
            self.assertIsNone(startup._splash_candidate(MAIN, invalid))

    def test_legacy_recipe_removes_only_a_verified_gate(self):
        targets = [Target(id=f"page-{i}", title=f"Page {i}") for i in range(4)]
        route = Recipe(entry_ready=["Board"], targets=targets, startup_steps=[
            {"kind": "tap", "label": "Agree", "before": ["Terms"], "expect": ["Board"],
             "source_ref": "source:lib/terms.dart:12:1"},
        ])
        candidate = startup.StartupCandidate("lib/welcome.dart", b"", b"", "finish", "HomePage", 1, "lib/terms.dart")
        config = {"mode": "source", "name": "unknown-app"}
        with patch("studio.startup.candidates", return_value={"splash_route": candidate}):
            unknown = route.model_copy(deep=True)
            unknown.startup_steps[0].source_ref = "source:lib/intro.dart:12:1"
            self.assertIsNone(startup.apply_supported_startup(config, unknown, None))
            optional_expect = route.model_copy(deep=True)
            optional_expect.startup_steps[0].expect = None
            self.assertIsNone(startup.apply_supported_startup(config, optional_expect, None))
            self.assertEqual(len(optional_expect.startup_steps), 1)
            self.assertIsNone(startup.apply_supported_startup(config, route, None, upgrade_legacy=False))
            self.assertEqual(startup.apply_supported_startup(config, route, None), ("splash_route", 1))
            self.assertEqual(route.startup_steps, [])

    def test_post_frame_patch_preserves_normal_init_and_rejects_mixed_business_operations(self):
        files = ["lib/root.dart"]
        selected = startup._post_frame_candidate({files[0]: SHELL}, files)
        self.assertIn("initializeBusiness();", selected[2])
        self.assertIn("final bool accepted = await widget.store.has_accepted_agreement();", selected[2])
        self.assertIn("return;\n    setState(() => showing = true);", selected[2])
        mixed = SHELL.replace(b"if (confirmed) {", b"if (confirmed) { await bootstrapDatabase();")
        self.assertIsNone(startup._post_frame_candidate({files[0]: mixed}, files))

    def test_mock_flag_requires_an_empty_data_guard(self):
        self.assertTrue(demo_source._consumer("""
          if (!SampleMockData.isScreenshotModeEnabled) { return snapshot; }
          return snapshot.copyWith(rows: snapshot.rows.isEmpty ? SampleMockData.samples() : snapshot.rows);
        """, "SampleMockData"))
        self.assertTrue(demo_source._consumer("""
          if (SampleMockData.isScreenshotModeEnabled && snapshot.rows.isEmpty) {
            emit(snapshot.copyWith(rows: SampleMockData.samples()));
          }
        """, "SampleMockData"))
        self.assertFalse(demo_source._consumer("""
          if (SampleMockData.isScreenshotModeEnabled) {
            emit(snapshot.copyWith(rows: SampleMockData.samples()));
          }
        """, "SampleMockData"))

    def test_visible_business_page_without_sample_never_captures(self):
        device = Device.__new__(Device)
        device.foreground = Mock()
        device.hide_keyboard = Mock()
        device.adb = Mock()
        target = Target(id="collection", title="Collection", ready="Saved", demo_ready=["Morning Walk"])
        device.wait_page = Mock(side_effect=PageWaitError(
            ("Saved", "Morning Walk"), ("Saved",), screen_labels=("Saved", "No items yet")))
        with patch("studio.capture.time.sleep"), self.assertRaisesRegex(DemoNotReady, "Morning Walk"):
            device.photograph(target, Path("unused"))
        device.adb.assert_not_called()
        self.assertEqual(device.wait_page.call_args.args[0], ("Saved", "Morning Walk"))

    def test_owner_install_checks_identity_and_replaces_only_the_target_package(self):
        with TemporaryDirectory() as folder:
            apk = Path(folder) / "capture.apk"
            apk.write_bytes(b"batch APK")
            device = Device.__new__(Device)
            device.cmd = ["adb", "-s", "emulator-5556"]
            device.package = "example.app"
            device.apk_sha = sha(apk)
            device.installed_apk_matches = Mock(return_value=True)
            owner = ("shell", "am", "get-current-user")
            systems = ("shell", "pm", "list", "packages", "-s", "-u", "--user", "0", device.package)
            packages = ("shell", "pm", "list", "packages", "--user", "0", device.package)
            uninstall = ("shell", "pm", "uninstall", "--user", "0", device.package)
            install = ("install", "--user", "0", str(apk))
            for scenario in ("ready", "hash", "package", "still_installed", "wrong_apk", "different_device"):
                with self.subTest(scenario=scenario), patch("studio.avd.single_instance", return_value=(
                    "emulator-5582" if scenario == "different_device" else "emulator-5556"
                )), patch("studio.build.identify", return_value={
                    "package": "example.other" if scenario == "package" else device.package
                }):
                    device.adb = Mock(side_effect=[
                        b"0", b"", b"package:example.app\r\n", b"Success",
                        b"package:example.app\r\n" if scenario == "still_installed" else b"package:example.app.other\r\n",
                        b"Success", b"", b"",
                    ])
                    device.apk_sha = "wrong" if scenario == "hash" else sha(apk)
                    device.installed_apk_matches.return_value = scenario != "wrong_apk"
                    if scenario == "ready":
                        device._install_clean(apk, "Demo")
                    else:
                        with self.assertRaises(ValueError):
                            device._install_clean(apk, "Demo")
                    called = [call.args for call in device.adb.call_args_list]
                    expected = [] if scenario == "different_device" else [owner]
                    if scenario in {"ready", "still_installed", "wrong_apk"}:
                        expected += [systems, packages, uninstall, packages]
                    if scenario in {"ready", "wrong_apk"}:
                        expected += [install]
                    if scenario == "ready":
                        expected += [("shell", "input", "keyevent", "KEYCODE_WAKEUP"), ("shell", "wm", "dismiss-keyguard")]
                    self.assertEqual(called, expected)
