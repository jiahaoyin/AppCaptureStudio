import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

from studio import capture, capture_experience, fusion, fusion_runtime, planning, scenes, server, workflow as flow
from studio.common import read, save, sha
from studio.models import Batch, ManualRecipe


def shell(names):
    pages = ", ".join(name + "Page()" for name in names)
    items = ", ".join(f"NavigationDestination(icon: Icon(Icons.home), label: '{name}')" for name in names)
    return f"""
    class MainShell extends StatefulWidget {{
      final pages = [{pages}];
      int active = 0;
      Widget build(BuildContext context) => Scaffold(
        body: IndexedStack(index: active, children: pages),
        bottomNavigationBar: NavigationBar(selectedIndex: active,
          onDestinationSelected: (index) => setState(() => active = index),
          destinations: [{items}]));
    }}
    """


NAMES = ("Explore", "Collections", "Editor", "Statistics", "Results", "Journal", "Settings")


class SceneRules(unittest.TestCase):
    def test_quota_wire_preserves_only_retry_information(self):
        response = Mock(status_code=429, headers={"Retry-After": "91"})
        response.json.return_value = {"error": {"message": "sensitive", "type": "usage_limit_reached"}}
        with self.assertRaisesRegex(ValueError, "^模型额度等待 91 秒$"):
            fusion_runtime.quota_error(response)
        response.headers = {}
        with self.assertRaisesRegex(ValueError, "^模型额度等待 18000 秒$"):
            fusion_runtime.quota_error(response)
        response.json.return_value = {"error": {"code": "rate_limit_exceeded"}}
        self.assertIsNone(fusion_runtime.quota_error(response))
        response.json.return_value = {"error": {"code": "insufficient_quota"}}
        with self.assertRaisesRegex(ValueError, "计费"):
            fusion_runtime.quota_error(response)

    def test_direct_tab_uses_live_identity_even_when_labels_match_or_order_is_rtl(self):
        device = capture.Device.__new__(capture.Device)
        device.adb = Mock()
        device.foreground = Mock()
        device.hide_keyboard = Mock()
        rows = [dict(label="Home", x=700-i*140, y=1000, owners=["NavigationBar"],
                     tab=dict(instance=11, count=4, index=i, selected=0)) for i in range(4)]
        device.flutter_labels = Mock(return_value=rows)
        route = dict(bar="NavigationBar", index=0, count=4, page="FirstPage")
        self.assertIsNone(device.select_tab(route))
        device.adb.assert_not_called()
        self.assertEqual(device.select_tab(dict(route, index=3)), (280, 1000))
        device.adb.assert_called_once_with("shell", "input", "tap", "280", "1000")
        rows.append(dict(rows[0], tab=dict(rows[0]["tab"], instance=12)))
        with self.assertRaises(capture.PageWaitError):
            device.select_tab(route)
        device.adb.assert_called_once()

    def test_limited_plan_and_group_checkpoints(self):
        navigation = {"lib/main.dart": planning.navigation_evidence(shell(NAMES), [])}
        plan = scenes.tab_recipe(navigation)
        self.assertEqual(len(plan.targets), 6)
        with self.assertRaises(ValueError):
            ManualRecipe.model_validate(plan.model_dump())
        self.assertIsNone(scenes.tab_recipe({**navigation, "lib/second.dart": navigation["lib/main.dart"]}))
        plan.targets[1].steps = []
        policy = scenes.policy(plan, navigation, {})
        def keys():
            return flow._capture_keys(plan, "apk", {}, [], "serial", policy=policy)
        before = keys()
        plan.targets[0].title = "Changed"
        after = keys()
        self.assertNotEqual(before["tab-0"], after["tab-0"])
        self.assertNotEqual(before["tab-1"], after["tab-1"])
        self.assertEqual(before["tab-2"], after["tab-2"])

    def test_patch_ignores_only_identical_identity_fields(self):
        plan = scenes.tab_recipe({"lib/main.dart": planning.navigation_evidence(shell(NAMES), [])}).model_dump()
        target = plan["targets"][0]
        update = {k: target[k] for k in ("id", "evidence", "title")}
        raw = {"recipe_patch": {"targets": [dict(update, ready=["widget:ExplorePage", "New"])]}}
        composed = planning.compose_device_repair(raw, plan, {}, {}, {})
        self.assertEqual(composed["recipe"]["targets"][0]["ready"][-1], "New")
        raw["recipe_patch"]["targets"][0]["title"] = "Different"
        with self.assertRaisesRegex(ValueError, "title"):
            planning.compose_device_repair(raw, plan, {}, {}, {})

    def test_core_and_duplicate_protection(self):
        policy = {"min": 4, "max": 5, "core": ["s5", "s6"]}
        shots = [dict(target=f"s{i}", sha256=str(i)) for i in range(7)]
        pool = [s["target"] for s in shots]
        choice = scenes.choose(policy, shots)
        self.assertEqual(choice[0]["target"], "s5")
        self.assertTrue(scenes.valid_selection(policy, pool, choice))
        self.assertFalse(scenes.valid_selection(policy, pool, shots[:5]))
        self.assertFalse(scenes.valid_selection(policy, pool, [*choice[:3], dict(choice[3], sha256="5")]))
        self.assertFalse(scenes.valid_selection(None, pool, choice))

    def test_ranking_rejects_invented_ids_and_survives_timeout(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base / "raw").mkdir()
            shots = [dict(target=f"s{i}", file=f"s{i}.png") for i in range(6)]
            for i, row in enumerate(shots):
                Image.new("RGB", (100, 200), (i*40, 30, 30)).save(base / "raw" / row["file"])
            with patch.object(fusion, "owner_call", side_effect=[
                    {"result": {"order": [8]}}, ValueError("timeout"), {"result": {"order": [4, 1, 2, 3, 5, 6]}}
            ]) as rank:
                analysis = {"model": "fixture", "model_route_fingerprint": "abc"}
                local = scenes.rank(base, shots, {})
                self.assertEqual(scenes.rank(base, shots, analysis), local)
                self.assertEqual(scenes.rank(base, shots, analysis), local)
                self.assertEqual(scenes.rank(base, shots, analysis)[0], "s3")
                self.assertEqual(rank.call_count, 3)


class ScenePipeline(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(flow, "DATA", root / "data"))
        flow.init()
        (root / "lib").mkdir()
        (root / "lib/main.dart").write_text(shell(NAMES), encoding="utf-8")
        (root / "pubspec.yaml").write_text("name: fixture\n", encoding="utf-8")
        for cmd in (["init", "-q"], ["add", "--", "pubspec.yaml", "lib/main.dart"],
                    ["-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture"]):
            subprocess.run(["git", *cmd], cwd=root, check=True)
        record = {"feishu_record_id": "r", "app_name": "Fixture", "package_name": "com.test.app"}
        platform = dict(source=str(root), sdk=str(root), document={"text": "Explore"}, record=record)
        self.enterContext(patch.object(fusion, "context", return_value=platform))
        self.enterContext(patch.object(fusion, "image_routes", return_value={"active": None}))
        self.enterContext(patch.object(flow, "flutter_path", return_value=root / "bin/flutter"))
        self.enterContext(patch("studio.avd.device_targets", return_value=["fixture"]))
        self.enterContext(patch("studio.cleanup.record_install"))
        self.enterContext(patch("studio.notifications.latest", return_value=None))
        self.enterContext(patch.object(flow.preferences, "current", return_value={"dedicated_capture_avd": ""}))
        self.analyze = self.enterContext(patch.object(planning, "analyze", side_effect=AssertionError("unexpected model")))
        config = dict(name="Fixture", fusion_id="r", mode="source", source=str(root), document="",
                      demo="", adapter="", recipe=None)
        with flow.db() as conn:
            conn.execute("INSERT INTO projects VALUES (?, ?)", ("project", json.dumps(config)))
        self.key, = flow.enqueue(Batch(projects=["project"], serial="fixture"))
        self.job = flow._claim_next()
        self.base = flow.folder(self.job)

        def produce(config, bundle, report):
            bundle.mkdir(parents=True, exist_ok=True)
            (bundle / "capture.apk").write_bytes(b"fixture")
            meta = dict(package=record["package_name"], probe=1, commit=config["commit"],
                        sha256=sha(bundle / "capture.apk"), probe_signature=flow.PROBE_SIGNATURE,
                        build_compatibility=flow.FLUTTER_BUILD_COMPATIBILITY)
            save(bundle / "build_attestation.json", meta)
            return meta

        self.enterContext(patch.object(flow, "produce", side_effect=produce))
        self.device = Mock(package=record["package_name"], apk_sha="test")
        self.device.foreground_package.return_value = record["package_name"]
        self.device.first_launch_terms.return_value = False
        self.device.advance_capture_welcome.return_value = False
        self.device.select_tab.return_value = (10, 20)
        self.enterContext(patch.object(flow, "Device", return_value=self.device))
        self.bad = {"tab-1"}

        def photograph(target, folder, **kwargs):
            if target.id in self.bad:
                raise capture.CapturePresentationError("空页面")
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / (target.id + "_demo.png")
            image = Image.new("RGB", (360, 640), "#efefef")
            ImageDraw.Draw(image).text((50, 20), target.title, fill="black")
            image.save(path)
            return dict(target=target.id, file=path.name, width=360, height=640, sha256=sha(path),
                        title=target.title, evidence=target.evidence, device_verified=True)
        self.device.photograph.side_effect = photograph

    def test_channel_cooldown_survives_restart_and_does_not_block_other_models(self):
        request = dict(operation="analyze", route_fingerprint="fixture", model="text")
        with patch.object(fusion, "_owner_request", side_effect=[ValueError("模型额度等待 88 秒"), {}, {}]) as send:
            with self.assertRaisesRegex(ValueError, "额度等待"):
                fusion.owner_call(request)
            flow.init()
            with self.assertRaisesRegex(ValueError, "额度等待"):
                fusion.owner_call(dict(request, operation="rank_scenes"))
            send.assert_called_once()
            self.assertEqual(fusion.owner_call(dict(request, model="other")), {})
            with flow.db() as conn:
                conn.execute("UPDATE model_cooldown SET until_epoch=0")
            self.assertEqual(fusion.owner_call(request), {})

    def test_real_git_to_selected_archive_and_mock_handoff(self):
        flow.process(self.job)
        detail = server.job_detail(self.key)
        self.analyze.assert_not_called()
        self.assertEqual(detail["state"], "review")
        self.assertEqual(len(detail["shots"]), 5)
        self.assertIn("tab-1", detail["scene_failures"])
        self.assertTrue(detail["delivery_eligible"])
        self.device.launch.assert_called_once()
        self.assertEqual(self.device.select_tab.call_count, 6)
        self.device.step.assert_not_called()
        files = detail["recommended"][:4]
        with self.assertRaises(ValueError):
            flow.deliver(self.key, files[:3])
        with self.assertRaises(ValueError):
            flow.deliver(self.key, files[:3] + files[:1])
        flow.deliver(self.key, files)
        flow.deliver(self.key, files)
        detail = server.job_detail(self.key)
        self.assertEqual(len(detail["shots"]), 4)
        contract = read(self.base / "delivery/execution_contract.json")
        self.assertEqual(len(capture_experience._approved_recipe(self.base, self.key, contract).targets), 4)
        with patch.object(fusion, "identity", return_value={"app_name": "Fixture"}), \
                patch("studio.handoff.publish", return_value={"status": "verified", "verified_images": 4}):
            self.assertEqual(server.sync_delivery(self.key)["verified_images"], 4)
            (self.base / "delivery" / detail["shots"][0]["archived_path"]).write_bytes(b"drift")
            with self.assertRaises(ValueError):
                server.sync_delivery(self.key)

    def test_retake_reaches_only_requested_tab(self):
        flow.process(self.job)
        self.device.reset_mock()
        self.bad.clear()
        flow.requeue(self.key, "retake:tab-1", "fixture")
        flow.process(flow._claim_next())
        self.device.select_tab.assert_called_once()
        self.assertEqual(self.device.select_tab.call_args.args[0]["index"], 1)
        detail = server.job_detail(self.key)
        self.assertEqual(len(detail["shots"]), 6)
        self.assertTrue(detail["delivery_eligible"])

    def test_shortfall_goes_to_supplement_once_and_quota_preserves_progress(self):
        self.bad.update({"tab-3", "tab-4"})
        self.analyze.side_effect = ValueError("模型额度等待 50 秒")
        with self.assertRaisesRegex(ValueError, "额度等待") as ctx:
            flow.process(self.job)
        flow._record_failure(self.job, ctx.exception)
        self.assertEqual(flow.get(self.key)["state"], "waiting")
        self.analyze.assert_called_once()
        self.assertEqual(len(flow.shots(self.base)), 3)
        self.assertEqual(read(self.base / "local-shortfall.json")["results"]["passed"], ["tab-0", "tab-2", "tab-5"])
        # The provider is available again. Reuse the actual durable task and
        # analysis receipt, only replacing the failed local proposal.
        with flow.db() as conn:
            conn.execute("UPDATE job_recovery SET retry_at='2000-01-01T00:00:00+00:00' WHERE job=?", (self.key,))
        flow.init()
        prior = read(self.base / "analysis.json")
        prior.pop("local_plan")
        prior["model"] = "provider"
        prior["fingerprint"] = "supplement"
        prior["recipe"]["targets"] = prior["recipe"]["targets"][:5]
        prior["compiled_sha256"] = flow._digest([prior["recipe"], prior["injection"]])
        self.analyze.side_effect = None
        self.analyze.return_value = prior
        self.bad.clear()
        self.device.reset_mock()
        flow.process(flow._claim_next())
        detail = server.job_detail(self.key)
        self.assertEqual(detail["state"], "review")
        self.assertEqual(len(detail["shots"]), 5)
        self.assertEqual(self.device.photograph.call_count, 3)
        self.assertEqual(self.analyze.call_count, 2)
        self.assertIsNone(flow.recovery_status(self.key))
