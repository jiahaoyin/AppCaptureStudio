"""Exercise measurement and isolation, never start an emulator in the unit suite."""
from contextlib import ExitStack, nullcontext
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import httpx

import benchmark_android as bench
import test_scenes as fixtures
from studio import fusion, fusion_runtime, workflow as flow
from studio.common import save


class Instrumentation(TestCase):
    def test_wait_for_slow_boot_rechecks_identity_before_retrying(self):
        avd = Mock()
        avd.saved_names.return_value = ["Lab"]
        avd.single_instance.return_value = "emulator-5580"
        avd.booted.side_effect = [False, True]
        with patch.object(bench.time, "sleep"):
            self.assertEqual(bench.wait_for_avd(avd, "Lab"), "emulator-5580")
            self.assertEqual(avd.single_instance.call_count, 2)
            avd.booted.side_effect = [False]
            avd.single_instance.side_effect = ["emulator-5580", "emulator-5590"]
            with self.assertRaisesRegex(ValueError, "实例发生变化"):
                bench.wait_for_avd(avd, "Lab")

    def test_text_attempts_include_stream_fallback_and_post_retry_but_not_settings(self):
        route = {"model": "model", "api_key": "sensitive", "api_base": "https://example.invalid"}
        modules = {
            "core.api_urls": SimpleNamespace(chat_completions_url=lambda base: base),
            "web.core.text_apis": SimpleNamespace(effective_text_api=lambda key: route),
        }
        response = httpx.Response(200, json={"choices": [
            {"finish_reason": "stop", "message": {"content": '{"recipe":{}}'}}]})
        request = dict(operation="analyze", model="model", messages=[], stream_reply=True)
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "attempts"
            with patch.dict(sys.modules, modules), patch.dict(os.environ, APPCAPTURE_HTTP_ATTEMPTS=str(log)), \
                    patch("httpx.stream", return_value=nullcontext(httpx.Response(415))), \
                    patch("httpx.post", side_effect=[httpx.ConnectError("test"), response, response]):
                fusion_runtime.execute(request)
                fusion_runtime.execute(dict(request, operation="rank_scenes", stream_reply=False))
            self.assertEqual(log.read_text().splitlines(), ["analyze"] * 3 + ["rank_scenes"])

    def test_calls_and_failures_are_separate_and_cannot_publish(self):
        meter = bench.Measurement()
        def send(request, **kwargs):
            if request["operation"] == "capture_model_settings":
                return {"text": []}
            kwargs["attempt_log"].write_text("analyze\nanalyze\n")
            raise ValueError("unavailable")
        with patch.object(fusion, "owner_call", send), ExitStack() as stack:
            meter.measure(flow, fusion, stack, False)
            fusion.owner_call({"operation": "capture_model_settings"})
            for operation in ("publish", "notify_capture", "analyze"):
                with self.assertRaises(ValueError):
                    fusion.owner_call({"operation": operation})
            row = meter.finish()
        self.assertEqual(row["model_calls"], {"analyze": 1})
        self.assertEqual(row["model_errors"], {"analyze": 1})
        self.assertEqual(row["gateway_attempts"], {"analyze": 2})

    def test_no_replace_existing_or_changed_install_and_no_device_switch(self):
        device = Mock(cmd=["adb", "-s", "emulator-5580"], package="trial.test")
        device._new_sandbox.return_value = False
        device.installed_base.return_value = "/data/app/abc/base.apk"
        device.adb.return_value = b"new /data/app/abc/base.apk"
        with patch("studio.avd.single_instance", return_value="emulator-5580"):
            for packages in ({}, {"trial.test": "previous"}):
                with self.assertRaises(ValueError):
                    bench.isolation(device, "lab", "emulator-5580", packages)
            bench.isolation(device, "lab", "emulator-5580", {"trial.test": "new"})
            device._new_sandbox.return_value = True
            with self.assertRaises(ValueError):
                bench.isolation(device, "lab", "emulator-5582", {})
            bench.isolation(device, "lab", "emulator-5580", {})

    def test_relaunch_requires_installed_owner_package_and_cannot_install(self):
        class Device:
            def _install_clean(self, apk, name):
                pass

            def launch(self, apk, media=None, **options):
                return self.ensure_installed(apk)

        with patch("studio.avd.single_instance", return_value="emulator-5580") as current:
            cls = bench.guard_device(SimpleNamespace(Device=Device), "lab", "emulator-5580")
            device = object.__new__(cls)
            device.cmd = ["adb", "-s", "emulator-5580"]
            device.package, device.apk_sha = "example.test", "original"
            device.adb = Mock(return_value=b"0\n")
            device.installed_apk_matches = Mock(return_value=True)
            with self.assertRaises(ValueError):
                device.launch("first")
            device._install_clean("first", "lab")
            self.assertTrue(device.launch("first"))
            with self.assertRaises(ValueError):
                device.launch("first", force_install=True)
            device.installed_apk_matches.return_value = False
            with self.assertRaises(ValueError):
                device.launch("first")
            device.installed_apk_matches.return_value = True
            device.adb.return_value = b"10"
            with self.assertRaises(ValueError):
                device.launch("first")
            device.adb.return_value = b"0"
            current.return_value = "emulator-5582"
            with self.assertRaises(ValueError):
                device.launch("first")


class MeasurementPipeline(TestCase):
    def setUp(self):
        fixtures.ScenePipeline.setUp(self)
        self.args = SimpleNamespace(phase="cold", avd="lab", flutter_version="3.44.8", rebuild=False, local_only=True)
        self.commit = json.loads(self.job["config"])["commit"]
        self.produce = flow.produce.side_effect
        def produce(config, bundle, report):
            report("正在构建 Flutter Debug APK")
            meta = self.produce(config, bundle, report)
            meta.update(flutter={"frameworkVersion": self.args.flutter_version}, cache_hit=False)
            save(bundle / "build_attestation.json", meta)
            return meta
        flow.produce.side_effect = produce

    def test_success_and_failed_rounds_are_both_counted(self):
        def run(n):
            return bench.trial(self.args, flow, fusion, "project", "example", "fixture", n, self.commit)
        first = run(1)
        self.assertTrue(first["passed"], first)
        self.assertEqual(first["builds"], 1)
        self.assertEqual(first["review"], "local")
        self.assertEqual(first["model_calls"], {})
        self.assertGreaterEqual(first["recommended"], 4)
        self.assertIn("capture", first["stage_seconds"])
        flow.produce.side_effect = ValueError("fixture build failed")
        failed = run(2)
        self.assertFalse(failed["passed"])
        self.assertNotEqual(first["job"], failed["job"])
        totals = bench.summary([first, failed])["example"]
        self.assertEqual(totals["success_rate"], 0.5)
        self.assertEqual(totals["model_reviewed"], 0)

    def test_wrong_commit_never_runs(self):
        row = bench.trial(self.args, flow, fusion, "project", "example", "fixture", 1, "wrong")
        self.assertFalse(row["passed"])
        self.assertIn("提交已变更", row["reason"])
        self.device.launch.assert_not_called()
