import subprocess
import tempfile
import unittest
from io import BytesIO
from itertools import count
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

from studio import build, recovery
from studio.capture import DemoNotReady, Device, ForegroundLost, PageWaitError, startup_tap_evidence
from studio.common import read, save
from studio.models import Action, Target


class CaptureRuntimeFixes(unittest.TestCase):
    def device(self, snapshots):
        d = Device.__new__(Device)
        d.probe = True
        d.page_snapshots = Mock(return_value=snapshots)
        d.check_feedback = Mock()
        return d

    def wait(self, d, expected, **kwargs):
        tick = iter(i * .2 for i in range(60))
        with patch("studio.capture.time.monotonic", side_effect=lambda: next(tick)), patch("studio.capture.time.sleep"):
            return d.wait_page(expected, for_capture=True, timeout=1.8, **kwargs)

    def test_positive_native_labels_cannot_override_flutter_loading(self):
        d = self.device([["Gallery", "Loading..."], ["Gallery"]])
        with self.assertRaises(PageWaitError) as seen:
            self.wait(d, ["Gallery"])
        self.assertIn("Loading...", seen.exception.blocked_by)

    def test_loading_overlay_outside_target_widget_still_blocks(self):
        d = self.device([])
        d.flutter_labels = Mock(return_value=[
            {"label": "Gallery", "owners": ["GalleryPage"]},
            {"label": "Loading", "owners": ["Overlay"]},
        ])
        with self.assertRaises(PageWaitError) as seen:
            self.wait(d, ["widget:GalleryPage", "Gallery"])
        self.assertIn("Loading", seen.exception.blocked_by)

    def test_explicit_empty_target_differs_from_accidental_empty_photo(self):
        d = self.device([["Gallery", "No photos yet"]])
        with self.assertRaises(PageWaitError):
            self.wait(d, ["Gallery"])
        self.wait(d, ["Gallery", "No photos yet"])
        self.assertGreaterEqual(d.check_feedback.call_count, 2)

    def test_clicking_all_does_not_click_install(self):
        self.assertEqual(Device.match_point([("install", (1, 2))], "all", None), (None, 0))
        self.assertEqual(Device.match_point([("all tasks", (1, 2))], "all", None), ((1, 2), 1))

    def test_ambiguous_input_never_falls_back_to_unverified_typing(self):
        d = self.device([])
        d.adb = Mock()
        d.flutter_labels = Mock(return_value=[
            {"label": "Name", "x": 10, "y": 10, "editable": True, "inputFocus": True},
            {"label": "Name", "x": 10, "y": 20, "editable": True, "inputFocus": False},
        ])
        with patch("studio.capture.time.sleep"), self.assertRaises(PageWaitError):
            d._fill_field("Name", Action(kind="fill", label="Name", value="Demo"), (10, 20))
        d.adb.assert_not_called()

    def test_avd_recovery_timeout_is_retriable(self):
        category, _ = recovery.classify(ValueError("等待 Capture 启动或 ADB 恢复超时"), "device")
        self.assertEqual(category, "device")

    def test_ocr_can_complete_plain_text_transition_marker(self):
        d = Device.__new__(Device)
        d.adb = Mock(return_value=b"png")
        with patch("studio.ocr.read_screen", return_value=[{"text": "Me"}]):
            self.assertTrue(d._ocr_can_complete_page(
                ["widget:HomePage", "SunnyGuest", "Me"],
                ["widget:HomePage", "SunnyGuest"],
                ["Me"],
                ["widget:HomePage", "SunnyGuest"],
            ))

    def test_scoped_tab_ocr_validates_only_the_saved_frame_and_preserves_capture_guards(self):
        target = Target(id="profile", title="Profile", ready=["Me", "widget:ProfilePage", "My Posts"],
                        ready_excludes=["Error dialog"], demo_ready=["Demo item"])
        profile = [{"label": value, "owners": ["ProfilePage"]} for value in ("My Posts", "Demo item")]
        tab = {"label": "Me", "owners": ["Shell"]}
        bottom_text = {"text": "Me", "confidence": .99, "polygon": [[10, 570], [60, 570], [60, 595], [10, 595]]}
        image = Image.new("RGB", (320, 640), "white")
        image.paste("navy", (0, 0, 160, 640))
        png = BytesIO()
        image.save(png, "PNG")
        frame = png.getvalue()
        cases = [
            ("valid", profile, [bottom_text], True, True),
            ("all_in_probe", [*profile, {"label": "Me", "owners": ["ProfilePage"]}], [], True, False),
            ("wrong_page", [{"label": "My Posts", "owners": ["OtherPage"]}], [bottom_text], False, False),
            ("missing_body", profile[1:], [bottom_text, {"text": "My Posts"}], False, False),
            ("missing_demo", profile[:1], [bottom_text], False, False),
            ("loading_probe", [*profile, {"label": "Loading...", "owners": ["Overlay"]}], [bottom_text], False, False),
            ("same_text_in_body", profile, [dict(bottom_text, polygon=[[10, 100], [60, 110]])], False, True),
            ("low_confidence", profile, [dict(bottom_text, confidence=.83)], False, True),
            ("name_substring", profile, [dict(bottom_text, text="About Me")], False, True),
            ("empty_pixels", profile, [bottom_text, {"text": "No photos yet"}], False, True),
            ("popup_pixels", profile, [bottom_text, {"text": "Error dialog"}], False, True),
        ]
        with tempfile.TemporaryDirectory() as directory:
            for name, labels, ocr_rows, succeeds, uses_ocr in cases:
                with self.subTest(name=name):
                    d = self.device([])
                    d.check_feedback = Device.check_feedback
                    d.capture_tab_labels = {"ProfilePage": "Me"}
                    d.flutter_labels = Mock(return_value=[*labels, tab])
                    d.foreground = Mock()
                    d.hide_keyboard = Mock()
                    d.keyboard_visible = Mock(return_value=False)
                    d.adb = Mock(return_value=frame)
                    directory_path = Path(directory) / name
                    clock = count(step=.4)
                    with patch("studio.capture.time.monotonic", side_effect=lambda: next(clock)), \
                            patch("studio.capture.time.sleep"), patch("studio.ocr.read_screen", return_value=ocr_rows) as ocr:
                        if succeeds:
                            receipt = d.photograph(target, directory_path)
                            self.assertEqual(receipt.get("ocr_verified_tab"), "Me" if uses_ocr else None)
                            self.assertEqual((directory_path / receipt["file"]).read_bytes(), frame)
                        else:
                            with self.assertRaises(PageWaitError) as seen:
                                d.photograph(target, directory_path)
                            self.assertFalse(directory_path.exists())
                            if uses_ocr:
                                self.assertEqual(seen.exception.snapshot, frame)
                                self.assertEqual(seen.exception.ocr_rows, ocr_rows)
                        if uses_ocr:
                            ocr.assert_called_once_with(frame)
                        else:
                            ocr.assert_not_called()

    def test_late_clean_capture_gets_one_more_stability_observation(self):
        d = self.device([["Publish"]])
        for last_frame in (["Publish"], ["Publish", "Loading..."], ["Different page"]):
            with self.subTest(last_frame=last_frame):
                d.page_snapshots.reset_mock()
                d.page_snapshots.side_effect = [[["Publish"]], [last_frame]]
                ticks = iter((0., .9, .92, 1.28, 1.29))
                with patch("studio.capture.time.monotonic", side_effect=lambda: next(ticks)), patch("studio.capture.time.sleep"):
                    if last_frame == ["Publish"]:
                        d.wait_page(["Publish"], for_capture=True, timeout=1)
                    else:
                        with self.assertRaises(PageWaitError) as seen:
                            d.wait_page(["Publish"], for_capture=True, timeout=1)
                        self.assertEqual(seen.exception.unsettled, last_frame == ["Different page"])
                        self.assertEqual(recovery.classify(seen.exception, "capture")[0], "page")
                self.assertEqual(d.page_snapshots.call_count, 2)

    def test_populated_page_missing_demo_marker_is_soft_failure(self):
        d = Device.__new__(Device)
        d.wait_page = Mock(side_effect=PageWaitError(
            ("Saved", "Morning Walk"), ("Saved",),
            screen_labels=("Saved", "Entry one", "Entry two", "Entry three"),
        ))
        target = Target(
            id="collection", title="Collection", ready="Saved", demo_ready=["Morning Walk"]
        )
        d.wait_target(target, for_capture=True)
        self.assertEqual(d.soft_demo_missing, ("Morning Walk",))

    def test_empty_page_missing_demo_marker_stays_hard_failure(self):
        d = Device.__new__(Device)
        d.wait_page = Mock(side_effect=PageWaitError(
            ("Saved", "Morning Walk"), ("Saved",),
            screen_labels=("Saved", "No items yet"),
        ))
        target = Target(
            id="collection", title="Collection", ready="Saved", demo_ready=["Morning Walk"]
        )
        with self.assertRaises(DemoNotReady):
            d.wait_target(target, for_capture=True)

    def test_wait_page_stops_when_another_package_steals_the_foreground(self):
        d = Device.__new__(Device)
        d.cmd = ["adb", "-s", "emulator-5556"]
        d.package = "com.nirel.android"
        d.probe = False
        d.foreground = Mock(side_effect=ForegroundLost(d.package, "com.nolvi_app.android"))
        with self.assertRaises(ForegroundLost):
            d.wait_page(["NIREL"])

    def test_startup_fallback_requires_the_declared_control_in_the_same_terms_view(self):
        action = Action(kind="tap", label="Agree", source_ref="source:lib/terms.dart:9:3",
                        before=["widget:TermsOverlay", "Terms & Privacy", "Agree"], expect=["widget:HomePage", "Home"])
        d = self.device([])
        terms = [{"label": label, "owners": ["Shell"], "x": 15, "y": 500}
                 for label in ("Terms & Privacy", "Agree", action.source_ref)]
        home = {"label": "Home", "owners": ["HomePage"]}
        evidence = startup_tap_evidence(action)
        stages = [action.before, action.expect]
        for name, rows in (("valid", [home, *terms]), ("missing", [home, *terms[:2]]),
                           ("duplicate", [home, *terms, dict(terms[-1], x=25)])):
            with self.subTest(name=name):
                d.flutter_labels = Mock(return_value=rows)
                clock = count(step=.4)
                with patch("studio.capture.time.monotonic", side_effect=lambda: next(clock)), patch("studio.capture.time.sleep"):
                    if name == "valid":
                        self.assertEqual(d.wait_startup_stage(stages, timeout=2, alternatives=[evidence]), 0)
                        d.wait_page(action.before, timeout=2, startup_control=evidence)
                    else:
                        with self.assertRaises(PageWaitError) as seen:
                            d.wait_startup_stage(stages, timeout=2, alternatives=[evidence])
                        self.assertEqual(seen.exception.blocked_by, ("首启流程尚未结束",))
                        self.assertFalse(seen.exception.missing)


class LocalDependencySnapshotTests(unittest.TestCase):
    def project(self, root, pubspec):
        for folder, spec in {"apps/demo": pubspec, "shared/media": "name: media\n", "shared/util": "name: util\n"}.items():
            p = root / folder
            p.mkdir(parents=True)
            (p / "pubspec.yaml").write_text(spec)
        (root / "shared/media/pubspec_overrides.yaml").write_text("dependency_overrides:\n  util:\n    path: ../util\n")
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "test"], cwd=root, check=True)
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
        return {"root": str(root), "source": str(root / "apps/demo"), "commit": commit}

    def test_monorepo_build_gets_transitive_dependency_paths(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            config = self.project(root, "name: demo\ndependencies:\n  media:\n    path: ../../shared/media\n")
            layout = build.snapshot_layout(config)
            self.assertEqual(layout, ("apps/demo", ("apps/demo", "shared/media", "shared/util")))
            target = Path(td) / "out"
            build.snapshot(config, target, layout)
            for folder in layout[1]:
                self.assertTrue((target / folder / "pubspec.yaml").is_file())

    def test_repo_escape_fails_before_build(self):
        with tempfile.TemporaryDirectory() as td:
            config = self.project(Path(td) / "repo", "name: demo\ndependencies:\n  outside:\n    path: ../../../outside\n")
            with self.assertRaisesRegex(ValueError, "超出"):
                build.snapshot_layout(config)

    def test_nested_project_restores_only_generated_app_entry(self):
        from studio.common import save, sha

        with tempfile.TemporaryDirectory() as td, patch.object(build, "DATA", Path(td)):
            root = Path(td) / "workspaces/run"
            sibling = root / "app-b" / build.ENTRY
            entry = root / "app-a" / build.ENTRY
            for item in (sibling, entry):
                item.parent.mkdir(parents=True)
                item.write_text("debug entry")
            journal = Path(td) / "recovery/run.json"
            save(journal, {"workspace": "run", "project_relative": "app-a", "files": {build.ENTRY: sha(entry)}})
            build.restore(journal)
            self.assertFalse(entry.exists())
            self.assertTrue(sibling.exists())


class FlutterVersionBuildTests(unittest.TestCase):
    def test_incompatible_dart_sdk_is_rejected_before_snapshot_build(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pubspec.yaml").write_text("environment:\n  sdk: '>=3.10.0 <4.0.0'\n")
            config = {"root": str(root), "source": str(root), "commit": "a" * 40}
            with patch("studio.build.run", return_value=b"environment:\n  sdk: '>=3.10.0 <4.0.0'\n"), \
                    self.assertRaisesRegex(ValueError, "低于项目 pubspec 要求"):
                build.validate_dart_sdk_compatibility(
                    config, {"frameworkVersion": "3.29.3", "dartSdkVersion": "3.7.2"}
                )

    def test_explicit_version_drives_build_and_never_reuses_the_other_sdk_apk(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            cache = base / "fvm" / "versions"
            versions = {}
            for version in ("3.29.3", "3.44.8"):
                sdk = cache / version
                save(sdk / "bin/cache/flutter.version.json", {"frameworkVersion": version})
                flutter = sdk / "bin" / ("flutter.bat" if build.os.name == "nt" else "flutter")
                flutter.touch()
                versions[str(flutter.resolve())] = version

            original_fvmrc = '{"flutter":"old"}'
            config = dict(mode="source", name="Demo", root=str(base), source=str(base), commit="a" * 40)
            snapshots = []
            commands = []

            def snapshot(config, workspace, layout):
                snapshots.append(workspace)
                (workspace / "lib").mkdir(parents=True)
                (workspace / ".fvmrc").write_text(original_fvmrc)

            def flutter_build(args, **kwargs):
                commands.append(args)
                version = versions[args[0]]
                workspace = kwargs["cwd"]
                self.assertEqual(read(workspace / ".fvmrc")["flutter"], version)
                apk = workspace / "build/app/outputs/flutter-apk/app-debug.apk"
                apk.parent.mkdir(parents=True)
                apk.write_bytes(version.encode())
                return Mock(returncode=0)

            with patch.object(build, "DATA", base), \
                    patch.dict(build.os.environ, {"APPCAPTURE_FLUTTER_SDK": str(cache / "3.29.3"), "FVM_CACHE_PATH": str(cache)}), \
                    patch.object(build, "snapshot_layout", return_value=(".", (".",))), \
                    patch.object(build, "snapshot", side_effect=snapshot), \
                    patch.object(build, "source_patch", return_value=None), \
                    patch.object(build, "capture_source_patch", return_value=None), \
                    patch.object(build, "local_pub_environment", return_value={}), \
                    patch.object(build.build_network, "configure", return_value="测试网络"), \
                    patch.object(build, "identify", return_value={"package": "com.demo.android", "debug": True}), \
                    patch.object(build.page_size, "verify", return_value={}), \
                    patch.object(build.subprocess, "run", side_effect=flutter_build):
                legacy = build.produce(config, base / "legacy/bundle", lambda _: None)
                selected = {**config, "flutter_version": "3.44.8"}
                modern = build.produce(selected, base / "modern/bundle", lambda _: None)
                reused = build.produce(selected, base / "reused/bundle", lambda _: None)

            self.assertEqual([versions[args[0]] for args in commands], ["3.29.3", "3.44.8"])
            self.assertEqual(legacy["flutter"]["frameworkVersion"], "3.29.3")
            self.assertEqual(modern["flutter"]["frameworkVersion"], "3.44.8")
            self.assertNotEqual(legacy["build_inputs"], modern["build_inputs"])
            self.assertEqual(reused["sha256"], modern["sha256"])
            self.assertTrue(reused["cache_hit"])
            self.assertEqual(len(snapshots), 2)
            for workspace in snapshots:
                self.assertEqual((workspace / ".fvmrc").read_text(), original_fvmrc)


class CrossRepoFallbackTests(unittest.TestCase):
    def test_only_whitepack_snapshot_available_preserves_app_list_without_inventing_batches(self):
        from studio import fusion

        paths = [fusion.CAPTURE_CATALOG_PATH, "/api/platform/whitepack/snapshot", "/api/platform/month-batches"]
        snapshot = {"rows": [{"app_name": "Fresh", "feishu_record_id": "a", "package_name": "org.demo.fresh"}]}
        with patch.object(fusion, "get", side_effect=[fusion.LogoGenHTTPError(paths[0], 404), snapshot,
                                                     fusion.LogoGenHTTPError(paths[2], 404)]):
            result = fusion._read_catalog()
        self.assertEqual(result["rows"][0]["feishu_record_id"], "a")
        self.assertEqual(result["batch_scopes"], [])
        self.assertIn("批次选择暂不可用", result["batch_warning"])
        self.assertFalse(result["catalog_from_local"])


class ModelWireContractTests(unittest.TestCase):
    def test_same_model_name_different_gateway_is_rejected_before_request(self):
        import sys
        from types import SimpleNamespace
        from studio.fusion_runtime import execute, text_route_fingerprint

        common = {"model": "same-name", "source": {"api_base": "config"}, "api_key": "fixture"}
        planned = {**common, "api_base": "https://old.invalid/v1"}
        effective = {**common, "api_base": "https://changed.invalid/v1"}
        modules = {
            "core.api_urls": SimpleNamespace(chat_completions_url=Mock()),
            "web.core.text_apis": SimpleNamespace(effective_text_api=Mock(return_value=effective)),
        }
        with patch.dict(sys.modules, modules), patch("httpx.post") as post:
            with self.assertRaisesRegex(ValueError, "网关"):
                execute({"operation": "analyze", "model": common["model"],
                         "route_fingerprint": text_route_fingerprint(planned), "messages": []})
            post.assert_not_called()

    def test_json_cannot_hide_a_conflicting_second_field(self):
        import json
        from studio.fusion_runtime import json_object

        for raw in ('{"recipe":{"targets":[],"targets":[1]}}', '{"injection":{"value":NaN}}',
                    '```json\n{"before":"Home","before":"Settings"}\n```'):
            with self.assertRaises(json.JSONDecodeError):
                json_object(raw)
        self.assertEqual(json_object('```json\n{"recipe":{"targets":[]}}\n```'), {"recipe": {"targets": []}})


class JobDetailWorkflowTests(unittest.TestCase):
    def test_shots_preview_and_archive_use_same_current_delivery(self):
        from fastapi.testclient import TestClient
        from studio import server, workflow as flow
        from studio.common import read, save, sha
        from test_execution_fixes import prepare_review

        with tempfile.TemporaryDirectory() as td, patch.object(flow, "DATA", Path(td)), \
                patch.object(server.notifications, "latest", return_value=None):
            flow.init()
            with flow.db() as conn:
                conn.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)",
                             ("fixture", "new", "Fresh", "review", "", "", "{}", "auto", "emulator-test"))
            base, names = prepare_review("fixture", count=5)
            client = TestClient(server.app, base_url="http://localhost", client=("127.0.0.1", 9000))
            endpoint = "/api/jobs/fixture"
            approved = read(base / "candidates.json")
            save(base / "candidates-before-repair.json", [approved[-1]])
            save(base / "candidates.json", approved[:-1])
            pending = client.get(endpoint).json()
            self.assertEqual(len(pending["shots"]), 4)
            self.assertEqual(len(pending["delivery_targets"]), 5)
            self.assertFalse(pending["delivery_eligible"])
            self.assertEqual([shot["file"] for shot in pending["previous_shots"]], names[-1:])

            save(base / "candidates.json", approved)
            ready = client.get(endpoint).json()
            self.assertTrue(ready["delivery_eligible"])
            response = client.post(endpoint + "/deliver", json={"files": names}, headers={"x-studio": "local"})
            self.assertEqual(response.status_code, 200, response.text)
            working = base / "raw" / names[0]
            raw = working.read_bytes()
            working.write_bytes(b"changed working copy")
            archived = client.get(endpoint + "/file/" + names[0])
            self.assertEqual(archived.status_code, 200, archived.text)
            self.assertEqual(archived.content, raw)
            self.assertFalse(client.get(endpoint).json()["delivery_eligible"])

    def test_execution_delta_shows_actual_changed_fields_without_secrets(self):
        from studio import server
        from studio.common import save

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            save(base / "analysis.json", {"recipe": {"targets": [{"expect": ["Home"]}]}, "injection": {}})
            save(base / "capture_plan.json", {"targets": [{"expect": ["Gallery"]}]})
            save(base / "injection_plan.json", {"decision": {"reason": "api_key: fixturesecret123"}})
            save(base / "execution-diff.json", {"recipe_origin": "model"})
            change = server._execution_delta(base, base / "analysis.json", base / "execution-diff.json")
            self.assertEqual(change["changes"][0]["field"], "recipe.targets[0].expect[0]")
            self.assertEqual(change["changes"][0]["executed"], '"Gallery"')
            self.assertNotIn("fixturesecret123", str(change))

    def test_old_archive_is_read_only_and_hash_verified(self):
        from studio import server
        from studio.common import save, sha

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            image = base / "delivery/screenshots/01-view-1.png"
            image.parent.mkdir(parents=True)
            image.write_bytes(b"legacy picture")
            job = {"id": "fixture", "project": "sample"}
            manifest = dict(schema_version=1, run=job["id"], project=job["project"], approved_at="2026-12-16",
                            screenshots=[{"file": "screenshots/01-view-1.png", "sha256": sha(image)}])
            save(base / "delivery/manifest.json", manifest)
            self.assertEqual(server._legacy_archive(job, base)[0]["archived_path"], "screenshots/01-view-1.png")
            image.write_bytes(b"not the approved picture")
            self.assertEqual(server._legacy_archive(job, base), [])


if __name__ == "__main__":
    unittest.main()
