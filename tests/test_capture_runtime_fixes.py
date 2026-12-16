import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from studio import build, recovery
from studio.capture import Device, PageWaitError
from studio.models import Action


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
    def test_json_cannot_hide_a_conflicting_second_field(self):
        import json
        from studio.fusion_runtime import json_object

        for raw in ('{"recipe":{"targets":[],"targets":[1]}}', '{"injection":{"value":NaN}}',
                    '```json\n{"before":"Home","before":"Settings"}\n```'):
            with self.assertRaises(json.JSONDecodeError):
                json_object(raw)
        self.assertEqual(json_object('```json\n{"recipe":{"targets":[]}}\n```'), {"recipe": {"targets": []}})


if __name__ == "__main__":
    unittest.main()
