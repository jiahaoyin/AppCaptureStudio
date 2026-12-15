import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from studio import build
from studio import fusion, handoff, server
from studio import workflow as flow
from studio.common import save, sha
from studio.models import Recipe


class WorkstationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="appcapture-test-")).resolve()
        self.addCleanup(self.clean)
        for module in (build,flow):
            override = patch.object(module,"DATA",self.root)
            override.start()
            self.addCleanup(override.stop)
        flow.init()

    def clean(self):
        # Test-owned files only. Remove each individual file explicitly.
        for item in sorted(self.root.rglob("*"),key=lambda p:len(p.parts),reverse=True):
            if item.is_dir():
                item.rmdir()
            else:
                item.unlink()
        self.root.rmdir()

    def journal(self):
        target = self.root/"workspaces/trial"/build.ENTRY
        target.parent.mkdir(parents=True)
        target.write_bytes(b"capture")
        journal = self.root/"recovery/trial.json"
        save(journal,{"workspace":"trial","files":{build.ENTRY:sha(target)}})
        return target,journal

    def test_snapshot_ignores_only_the_fvm_sdk_symlink(self):
        config = {"source": str(self.root), "root": str(self.root), "commit": "abc"}

        def fake_archive(args, cwd, **kwargs):
            with ZipFile(args[4], "w") as archive:
                archive.writestr("lib/main.dart", b"void main() {}")
                for name in links:
                    member = ZipInfo(name)
                    member.create_system = 3
                    member.external_attr = 0o120777 << 16
                    archive.writestr(member, b"../../outside")

        links = [".fvm/flutter_sdk", ".fvm/versions/3.29.3"]
        with patch.object(build, "tool", return_value="git"), patch.object(build, "run", side_effect=fake_archive):
            copy = self.root / "snap"
            build.snapshot(config, copy)
            self.assertTrue((copy / "lib" / "main.dart").is_file())
            self.assertFalse((copy / ".fvm" / "flutter_sdk").exists())
            self.assertFalse((copy / ".fvm" / "versions" / "3.29.3").exists())
            links.append("lib/outside")
            with self.assertRaisesRegex(ValueError, "lib/outside"):
                build.snapshot(config, self.root / "second")

    def test_recovery_removes_only_injected_bytes(self):
        target,journal = self.journal()
        original = target.with_name("main.dart")
        original.write_bytes(b"original")
        flow.init()
        self.assertFalse(journal.exists())
        self.assertFalse(target.exists())
        self.assertEqual(original.read_bytes(),b"original")

    def test_changed_injection_is_retained_after_restart(self):
        target,journal = self.journal()
        target.write_bytes(b"another process edited this")
        flow.init()
        self.assertTrue(journal.exists())
        self.assertTrue(journal.with_suffix(".issue").exists())
        self.assertEqual(target.read_bytes(),b"another process edited this")

    def test_restore_rejects_other_files(self):
        target,journal = self.journal()
        original = target.with_name("main.dart")
        original.write_bytes(b"original")
        save(journal,{"workspace":"trial","files":{"lib/main.dart":sha(original)}})
        with self.assertRaises(ValueError):
            build.restore(journal)
        self.assertTrue(original.exists())

    def test_restore_replaces_capture_overlay_with_exact_original_bytes(self):
        target,journal = self.journal()
        workspace = target.parent.parent
        app = workspace / build.PAWPAL_APP
        app.parent.mkdir()
        demo = workspace / build.PAWPAL_DEMO
        original = b"original Dart source\r\n"
        app.write_bytes(b"patched Dart source\r\n")
        demo.write_bytes(b"capture fixture")
        save(journal, {
            "workspace": "trial",
            "files": {build.ENTRY:sha(target), build.PAWPAL_DEMO:sha(demo)},
            "replacement": {
                "path":build.PAWPAL_APP, "updated":sha(app),
                "original":base64.b64encode(original).decode("ascii"),
            },
        })

        app.write_bytes(b"external edit")
        flow.init()
        self.assertEqual(app.read_bytes(),b"external edit")
        self.assertTrue(journal.exists())
        self.assertTrue(demo.exists())

        app.write_bytes(b"patched Dart source\r\n")
        flow.init()
        self.assertEqual(app.read_bytes(),original)
        self.assertFalse(journal.exists())
        self.assertFalse(demo.exists())

    def test_delivered_job_sync_uses_binding_without_matching_apk_package(self):
        config = {"fusion_id":"record","name":"Huefix"}
        job = {"id":"job","project":"trial","state":"delivered","config":json.dumps(config)}
        base = flow.folder(job)
        save(base/"bundle/build_attestation.json", {"package":"com.huefix_flutter.android"})
        result = {"status":"verified","verified_images":4}
        with patch.object(flow,"get",return_value=job), patch.object(flow,"mark"), \
             patch.object(fusion,"identity",return_value={"app_name":"Huefix","package_name":"com.huefix.android"}), \
             patch.object(handoff,"publish",return_value=result) as publish:
            self.assertEqual(server.sync_delivery("job"),result)
        publish.assert_called_once_with(job,base,"Huefix","")

    def test_frameit_launcher_patch_keeps_normal_startup_branch(self):
        from studio.source_patches import FRAMEIT_SPLASH, source_patch

        launcher = (b"import 'package:flutter/material.dart';\r\n"
                    b"    final hasAgreed = await AgreementPage.hasAgreedToTerms();\r\n")
        config = {"mode":"source","fusion_id":"record","name":"Frameit","commit":"abc","source":str(self.root)}
        with patch("studio.source_patches.tool",return_value="git"), \
             patch("studio.source_patches.run",return_value=launcher) as load:
            overlay = source_patch(config)
            self.assertIsNone(source_patch({**config,"mode":"apk"}))
        load.assert_called_once_with(["git","show",f"abc:./{FRAMEIT_SPLASH}"],str(self.root))
        self.assertEqual(overlay.original,launcher)
        self.assertIn(b"kDebugMode && bool.fromEnvironment('APPCAPTURE_FRAMEIT')",overlay.updated)
        self.assertIn(b"captureStartup || await AgreementPage.hasAgreedToTerms()",overlay.updated)
        self.assertNotIn(b"setBool",overlay.updated)

    def test_invalid_duplicate_target(self):
        targets = [dict(id=f"v{i}",title="same") for i in range(4)]
        self.assertEqual(len(Recipe(targets=targets).targets), 4)
        targets[1]["id"] = targets[0]["id"]
        with self.assertRaises(ValueError):
            Recipe(targets=targets)

    def review(self):
        with flow.db() as c:
            c.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)",
                      ("job","project","App","review","","","{}","auto","test"))
        base = flow.folder(flow.get("job"))
        (base/"raw").mkdir(parents=True)
        shots = []
        for i in range(4):
            path = base/"raw"/f"view-{i}_test.png"
            path.write_bytes(bytes([i]))
            shots.append(dict(target=f"view-{i}",file=path.name,sha256=sha(path)))
        save(base/"candidates.json",shots)
        for name in ["capture_plan","product_profile","build_attestation"]:
            save(base/"bundle"/(name+".json"),{})
        return base,[s["file"] for s in shots]

    def test_delivery_is_idempotent_and_integrity_checked(self):
        base,names = self.review()
        flow.deliver("job",names)
        flow.deliver("job",names)
        manifest = json.loads((base/"delivery/manifest.json").read_text())
        with ZipFile(base/"store-assets.zip") as z:
            for item in manifest["screenshots"]:
                self.assertEqual(item["sha256"],hashlib.sha256(z.read(item["file"])).hexdigest())
            self.assertFalse(any(path.endswith(".apk") for path in z.namelist()))

    def test_corruption_cannot_mark_delivery_complete(self):
        base,names = self.review()
        (base/"raw"/names[-1]).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            flow.deliver("job",names)
        self.assertFalse((base/"delivery").exists())
        self.assertEqual(flow.get("job")["state"],"review")

    def test_short_or_duplicate_review_is_rejected(self):
        _,names = self.review()
        for chosen in (names[:3],[names[0]] * 4):
            with self.assertRaises(ValueError):
                flow.deliver("job",chosen)

    def test_review_rejection_and_retake_exclude_old_candidates(self):
        base, names = self.review()
        self.assertEqual(flow.review_screenshots("job", "reject", "重拍首页", expected_event=None), "rejected")
        with self.assertRaises(ValueError):
            flow.deliver("job", names)
        self.assertEqual(len(flow.archived_candidates(base)), 4)
        with self.assertRaisesRegex(ValueError, "任务状态已更新"):
            flow.review_screenshots("job", "retake", expected_event=None)
        event = flow.job_events("job")[-1]["seq"]
        self.assertEqual(flow.review_screenshots("job", "retake", expected_event=event), "queued")
        config = json.loads(flow.get("job")["config"])
        revision = config["screenshot_review"]["revision"]
        self.assertEqual(flow.review_candidates(base, "attention", revision), [])
        self.assertTrue(all((base / "raw" / name).is_file() for name in names))

    def test_interrupted_run_becomes_actionable(self):
        self.review()
        flow.mark("job","running","")
        flow.init()
        self.assertEqual(flow.get("job")["state"],"attention")

    def test_progress_log_survives_restarts_and_retains_failure_stage(self):
        self.review()
        flow.mark("job","running","正在构建", "build")
        flow.mark("job","running","正在构建", "build")
        flow.mark("job","failed","构建失败")
        flow.init()
        journal = flow.job_events("job")
        self.assertEqual([(row["stage"],row["message"]) for row in journal],
                         [("build","正在构建"),("build","构建失败")])

    def test_list_activity_tracks_latest_event_and_legacy_creation_time(self):
        with flow.db() as c:
            c.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)",
                      ("older", "project", "App", "running", "", "2026-12-01T00:00:00+00:00", "{}", "auto", "test"))
            c.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)",
                      ("legacy", "project", "App", "delivered", "", "2026-12-02T00:00:00+00:00", "{}", "auto", "test"))
        with patch.object(flow, "now", return_value="2026-12-10T00:00:00+00:00"):
            flow.mark("older", "running", "正在截图", "capture")
        jobs = {job["id"]: job for job in server.state()["jobs"]}
        self.assertEqual(jobs["legacy"]["updated_at"], jobs["legacy"]["created"])
        self.assertIsNone(jobs["legacy"]["event_seq"])
        self.assertEqual(jobs["older"]["updated_at"], "2026-12-10T00:00:00+00:00")
        self.assertGreater(jobs["older"]["updated_at"], jobs["legacy"]["updated_at"])
        with patch.object(flow, "now", return_value="2026-12-10T00:00:10+00:00"):
            flow.mark("older", "review", "截图已完成", "review")
        updated = next(job for job in server.state()["jobs"] if job["id"] == "older")
        self.assertEqual(updated["updated_at"], "2026-12-10T00:00:10+00:00")
        self.assertGreater(updated["event_seq"], jobs["older"]["event_seq"])
