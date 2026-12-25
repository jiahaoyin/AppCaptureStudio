"""Regression coverage for the execution/retake/approval boundary; no device or network."""
import json
import os
import tempfile
import unittest
import zipfile
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

from studio import capture, workflow as flow
from studio.common import read, save, sha
from studio.models import Action, Recipe


def prepare_review(job_id, *, count=4):
    """Seal a fresh source job with one deterministic device proof per target."""
    job = flow.get(job_id)
    base = flow.folder(job)
    bundle = base / "bundle"
    (base / "raw").mkdir(parents=True, exist_ok=True)
    bundle.mkdir(exist_ok=True)
    recipe = Recipe(targets=[dict(id=f"view-{i}", title=f"View {i}", ready=f"Heading {i}")
                             for i in range(count)])
    apk = bundle / "capture.apk"
    apk.write_bytes(b"fixture")
    meta = dict(package="com.example.demo", sha256=sha(apk), probe=1, commit="abc")
    config = dict(name="App", recipe=recipe.model_dump(), mode="source", commit="abc")
    contract = flow._execution_contract(config, recipe, meta, None, "manual", "manual", None)
    config["execution_contract"] = contract
    serial = job["serial"] or "test"
    environment = dict(executor=flow.CAPTURE_EXECUTOR_VERSION, target=serial, device_revision=None,
                       software_rendering=False, clean_install=False, injection_sha256=contract["injection_sha256"])
    keys = flow._capture_keys(recipe, meta["sha256"], {}, [], serial, environment)
    save(base / "device.json", dict(target=serial, serial=serial, environment=environment))
    screenshots = []
    for i, target in enumerate(recipe.targets):
        path = base / "raw" / f"{target.id}_test.png"
        path.write_bytes(bytes([i]))
        screenshots.append(dict(target=target.id, title=target.title, evidence=target.evidence, file=path.name,
                                serial=serial, checkpoint=keys[target.id], device_verified=True, sha256=sha(path)))
    save(base / "candidates.json", screenshots)
    save(bundle / "capture_plan.json", recipe.model_dump())
    save(bundle / "execution_contract.json", contract)
    save(bundle / "product_profile.json", dict(source_commit="abc", apk_sha256=meta["sha256"]))
    save(bundle / "build_attestation.json", meta)
    with flow.db() as c:
        c.execute("UPDATE jobs SET state='review', config=?, serial=? WHERE id=?", (json.dumps(config), serial, job_id))
    return base, [s["file"] for s in screenshots]


class ExecutionBoundary(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        data = patch.object(flow, "DATA", root)
        data.start()
        self.addCleanup(data.stop)
        flow.init()
        with flow.db() as c:
            c.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?)",
                      ("job", "project", "App", "review", "", "", "{}", "auto", "test"))
        self.base, self.names = prepare_review("job")
        self.config = json.loads(flow.get("job")["config"])
        self.recipe = Recipe.model_validate(self.config["recipe"])
        self.meta = read(self.base / "bundle/build_attestation.json")

    def test_back_to_launcher_is_not_a_device_retry(self):
        device = Mock()
        device.wait_page.side_effect = [None, capture.ForegroundLost(
            "com.example.app", "com.google.android.apps.nexuslauncher")]
        action = Action(kind="back", before=["Compose"], expect=["Feed"])
        with self.assertRaises(capture.BackLeftApp) as seen:
            flow._capture_step(device, action, 1)
        self.assertEqual(seen.exception.action["failure"], "back_left_app")
        self.assertEqual(seen.exception.missing, ("Feed",))
        self.assertNotIn(flow.recovery.classify(seen.exception, "capture")[0], flow.recovery.DELAYS)
        device.step.assert_called_once_with(action)
        device.reset_mock()
        device.wait_page.side_effect = [None, None]
        self.assertEqual(flow._capture_step(device, action, 1)["kind"], "back")
        device.step.assert_called_once_with(action)
        device.wait_page.side_effect = [capture.ForegroundLost("com.example.app", "com.google.android.apps.nexuslauncher")]
        with self.assertRaises(capture.ForegroundLost):
            flow._capture_step(device, action, 1)

    def test_confirmed_picture_failure_registers_one_fallback_and_seals_the_new_route(self):
        original = self.config["execution_contract"]
        original["fallback_options"] = {"view-3": "approved-route"}
        image = BytesIO()
        Image.new("RGB", (320, 640), "white").save(image, "PNG")
        failure = capture.CapturePresentationError("画面近乎纯色", picture_issue="near_blank", snapshot=image.getvalue())
        failure.frame = {"sha256": "failure-image"}
        device = Mock()
        device.keyboard_visible.return_value = False
        device.adb.return_value = image.getvalue()
        self.assertTrue(flow._request_capture_fallback(self.config, self.base, self.recipe.targets[-1], failure, device))
        self.assertFalse(flow._request_capture_fallback(self.config, self.base, self.recipe.targets[-1], failure, device))

        replacement = self.recipe.model_copy(deep=True)
        replacement.targets[-1].id = "backup"
        replacement.targets[-1].title = "Backup"
        replacement.targets[-1].evidence = "lib/backup.dart"
        receipt = {**read(self.base / "capture-fallback.json"), "index": 3, "to_target": "backup"}
        contract = flow._execution_contract(
            self.config, replacement, self.meta, None, "model:fallback", "model", "backup-route",
            fallback_options=original["fallback_options"], fallback=receipt,
        )
        self.config.update(recipe=replacement.model_dump(), execution_contract=contract)
        bundle = self.base / "bundle"
        save(bundle / "execution_contract.json", contract)
        save(bundle / "capture_plan.json", replacement.model_dump())
        recipe, _, _ = flow._check_contract(self.config, bundle)
        self.assertEqual(recipe.targets[-1].id, "backup")
        old_keys = flow._capture_keys(self.recipe, self.meta["sha256"], {}, [], "test")
        new_keys = flow._capture_keys(replacement, self.meta["sha256"], {}, [], "test")
        self.assertEqual({k: old_keys[k] for k in ("view-0", "view-1", "view-2")},
                         {k: new_keys[k] for k in ("view-0", "view-1", "view-2")})

    def test_non_visual_failure_or_keyboard_never_enables_fallback(self):
        self.config["execution_contract"]["fallback_options"] = {"view-3": "approved-route"}
        device = Mock()
        device.keyboard_visible.return_value = True
        for issue in (None, "duplicate"):
            error = capture.CapturePresentationError("rejected", picture_issue=issue)
            error.frame = {"sha256": "failure-image"}
            self.assertFalse(flow._request_capture_fallback(self.config, self.base, self.recipe.targets[-1], error, device))
        self.assertFalse((self.base / "capture-fallback.json").exists())
        device.adb.assert_not_called()

    def test_resuming_fallback_does_not_require_a_second_replacement(self):
        before = self.config["execution_contract"]
        self.config.update(source="fixture", root="fixture")
        evidence = "lib/backup.dart"
        plan = self.recipe
        new_target = {"id": "backup", "title": "Backup", "evidence": evidence,
                      "ready": ["widget:BackupPage", "Some record"],
                      "steps": [{"kind": "tap", "label": "Details", "before": ["Heading 2"],
                                 "expect": ["widget:BackupPage", "Some record"]}]}
        proposal = {"replaces": "view-3", "target": new_target}
        fallback_options = {"view-3": flow._digest(proposal)}
        decision = {"reason": "fixture", "resources": [], "preferences": []}
        before.update(fallback_options=fallback_options, injection_sha256=flow._digest(decision))
        save(self.base / "candidates.json", flow.shots(self.base)[:3])
        request = {"from_plan_sha256": before["plan_sha256"], "from_target": "view-3",
                   "proposal_sha256": flow._digest(proposal), "picture_issue": "near_blank"}
        save(self.base / "capture-fallback.json", request)
        proof = {"screens": {evidence: ["Some record"]}, "assets": [], "preference_keys": [],
                 "navigation_evidence": {evidence: {"widgets": ["BackupPage"]}}}
        analysis = {"fallbacks": [proposal]}
        with patch("studio.seeding.storage_backend", return_value="none"), patch("studio.analysis_evidence.SourceFiles"):
            revised, receipt = flow._prepare_fallback(self.config, self.base, analysis, plan, decision, proof, Mock())
            self.config["execution_contract"] = flow._execution_contract(
                self.config, revised, self.meta, decision, "model:fallback", "model", "backup",
                fallback_options=fallback_options, fallback=receipt,
            )
            resumed, same_receipt = flow._prepare_fallback(self.config, self.base, analysis, plan, decision, proof, Mock())
        self.assertEqual(revised, resumed)
        self.assertEqual(receipt, same_receipt)
        self.assertEqual([shot["target"] for shot in flow.shots(self.base)], ["view-0", "view-1", "view-2"])

    def test_control_verbs_never_shadow_legal_page_ids(self):
        self.assertIsNone(flow._retake_target("auto"))
        self.assertIsNone(flow._retake_target("install"))
        self.assertEqual(flow._retake_target("retake:auto"), "auto")
        self.assertEqual(flow._retake_target("retake:install"), "install")
        self.assertEqual(flow._retake_target("view-2"), "view-2")
        with self.assertRaises(ValueError):
            flow._retake_target("retake:retake:auto")
        self.recipe.targets[0].id = "auto"
        self.recipe.targets[1].id = "install"
        device = Mock()
        device.photograph.side_effect = lambda target, *_, **__: {
            "target": target.id, "file": target.id + "_test.png", "width": 320, "height": 640}
        keys = {t.id: t.id for t in self.recipe.targets}
        current = {}
        flow._capture_targets(flow.get("job"), {}, self.base, self.recipe, device, None, [], None, current, keys,
                              "test", Mock())
        self.assertEqual(list(current), list(keys))
        self.assertEqual(device.photograph.call_count, 4)
        device.photograph.reset_mock()
        flow._capture_targets(dict(flow.get("job"), operation="retake:install"), {}, self.base, self.recipe,
                              device, None, [], None, current, keys, "test", Mock())
        self.assertEqual(device.photograph.call_count, 1)
        self.assertEqual(device.photograph.call_args.args[0].id, "install")

    def test_partial_active_five_cannot_be_completed_by_archived_preview(self):
        base, names = prepare_review("job", count=5)
        flow.preserve_candidates(base)
        save(base / "candidates.json", flow.shots(base)[:4])
        flow.mark("job", "attention", "未拍齐")
        job = flow.get("job")
        self.assertEqual(len(flow.review_candidates(base, "attention")), 5)
        self.assertEqual(len(flow.delivery_targets(job)), 5)
        self.assertEqual(len(flow.delivery_candidates(job)), 4)
        for chosen in (names, names[:4]):
            with self.assertRaises(ValueError):
                flow.deliver("job", chosen)
        self.assertFalse((base / "delivery").exists())

    def test_partial_retake_does_not_mark_four_of_five_complete(self):
        base, _ = prepare_review("job", count=5)
        recipe = Recipe.model_validate(json.loads(flow.get("job")["config"])["recipe"])
        current = {s["target"]: s for s in flow.shots(base)[:3]}
        device = Mock()
        device.photograph.return_value = dict(target="view-3", file="view-3_new.png", width=320, height=640)
        flow._capture_targets(dict(flow.get("job"), operation="retake:view-3"), {}, base, recipe, device,
                              None, [], None, current, {"view-3": "key"}, "test", Mock())
        self.assertEqual(flow.get("job")["state"], "attention")
        self.assertIn("4/5", flow.get("job")["note"])

    def test_delivery_rejects_missing_or_drifted_proof(self):
        for field, wrong in (("serial", "other"), ("review_revision", "other"), ("checkpoint", "old"),
                             ("device_verified", False), ("evidence", "changed"), ("title", "Changed"),
                             ("target", "view-2")):
            with self.subTest(field=field):
                base, names = prepare_review("job")
                rows = flow.shots(base)
                rows[0][field] = wrong
                save(base / "candidates.json", rows)
                with self.assertRaises(ValueError):
                    flow.deliver("job", names)
        with flow.db() as conn:
            conn.execute("UPDATE jobs SET config='{}' WHERE id='job'")
        self.assertEqual(flow.delivery_candidates(flow.get("job")), [])
        with self.assertRaises(ValueError):
            flow.deliver("job", self.names)

    def test_interrupted_zip_never_substitutes_a_previous_selection(self):
        original_replace = os.replace
        def fail_zip(src, dest):
            if Path(dest).name == "store-assets.zip":
                raise OSError("interrupted")
            return original_replace(src, dest)

        with patch.object(os, "replace", side_effect=fail_zip):
            with self.assertRaisesRegex(OSError, "interrupted"):
                flow.deliver("job", self.names)
        self.assertEqual(flow.get("job")["state"], "review")
        chosen = list(reversed(self.names))
        flow.deliver("job", chosen)
        self.assertEqual(flow.get("job")["state"], "delivered")
        with zipfile.ZipFile(self.base / "store-assets.zip") as z:
            manifest = json.loads(z.read("manifest.json"))
            self.assertEqual(manifest["selection_sha256"], flow._selection_sha(manifest))
            self.assertEqual([s["source_file"] for s in manifest["screenshots"]], chosen)
        for name in chosen:
            (self.base / "raw" / name).unlink()
        archived = flow.delivery_candidates(flow.get("job"))
        self.assertEqual([s["file"] for s in archived], chosen)
        self.assertTrue(all(s["archived_path"].startswith("screenshots/") for s in archived))
        flow.deliver("job", chosen)
        with self.assertRaises(ValueError):
            flow.deliver("job", self.names)
        (self.base / "delivery" / archived[0]["archived_path"]).write_bytes(b"changed")
        self.assertEqual(flow.delivery_candidates(flow.get("job")), [])

    def test_no_silent_recipe_target_replacement_until_operator_revision(self):
        self.recipe.targets[1].title = "Different objective"
        with self.assertRaises(ValueError):
            flow._execution_contract(self.config, self.recipe, self.meta, None, "model:repair", "model", "next")
        self.recipe.targets[1].id = "replacement"
        self.config["screenshot_review"] = dict(decision="revise", revision="operator")
        changed = flow._execution_contract(self.config, self.recipe, self.meta, None, "operator", "model", "next")
        self.assertEqual(changed["required_targets"][1], "replacement")
        self.assertEqual(changed["original_targets"][1], "view-1")

    def test_retake_freezes_route_and_invalidates_only_that_page(self):
        with self.assertRaisesRegex(ValueError, "原采集设备"):
            flow.requeue("job", "retake:view-1", "another")
        flow.requeue("job", "retake:view-1", "test")
        job = flow.get("job")
        with patch.object(flow, "produce") as build, patch.object(flow, "_verified_recipe") as preset, \
                patch("studio.planning.analyze") as analyze, patch("studio.seeding.materialize") as seed:
            result = flow._prepare(job)
        for action in (build, preset, analyze, seed):
            action.assert_not_called()
        config, recipe, meta = result[:3]
        self.assertEqual(recipe, self.recipe)
        env = read(self.base / "device.json")["environment"]
        keys = flow._capture_keys(recipe, meta["sha256"], {}, [], "test", env, config["capture_revisions"])
        for auto in (False, True):
            self.assertEqual(set(flow._checked_candidates(self.base, recipe, keys, auto)),
                             {"view-0", "view-2", "view-3"})
        (self.base / "bundle/capture.apk").write_bytes(b"replaced")
        with self.assertRaisesRegex(ValueError, "原截图包"):
            flow._prepare(job)

    def test_render_and_clean_install_environment_change_checkpoints(self):
        env = read(self.base / "device.json")["environment"]
        for key in ("software_rendering", "clean_install", "device_revision", "injection_sha256"):
            changed = dict(env, **{key: "changed"})
            keys = flow._capture_keys(self.recipe, self.meta["sha256"], {}, [], "test", changed)
            self.assertFalse(flow._checked_candidates(self.base, self.recipe, keys, automatic=False))

    def test_auto_repair_checks_actual_execution_identity_before_writing(self):
        original = self.recipe.model_dump()
        self.recipe.targets[1].evidence = "Changed goal"
        analysis = dict(fingerprint="first", recipe=original, injection={})
        save(self.base / "analysis.json", analysis)
        save(self.base / "device-feedback.json",
             dict(fingerprint="first", round=1, observation={}, execution_recipe=original))
        model = Mock(return_value=dict(fingerprint="bad", recipe=self.recipe.model_dump(), injection={}))
        with self.assertRaisesRegex(ValueError, "自动回修"):
            flow._apply_pending_repair(self.config, self.base, analysis, model, Mock())
        self.assertEqual(read(self.base / "analysis.json"), analysis)
        self.assertNotIn("applied_fingerprint", read(self.base / "device-feedback.json"))

    def test_prepare_consumes_pending_repair_from_the_exact_frozen_execution(self):
        from studio.planning import document_identity

        bundle = self.base / "bundle"
        config = dict(self.config, fusion_id="record", source=str(self.base), platform={
            "document": {"text": "source"}, "record": {"feishu_record_id": "record"}})
        plan = self.recipe.model_dump()
        injection = {"preferences": [], "resources": []}
        analysis = dict(fingerprint="executed-repair", compiler_version=2, recipe=plan, injection=injection,
                        document_sha256=document_identity(config)["sha256"], guidance_id=0,
                        compiled_sha256=flow._digest([plan, injection]), commit=config["commit"],
                        platform_record={"feishu_record_id": "record"})
        meta = dict(self.meta, analysis_fingerprint=analysis["fingerprint"],
                    probe_signature=flow.PROBE_SIGNATURE, build_compatibility=flow.FLUTTER_BUILD_COMPATIBILITY)
        route = "revision-before-the-previous-model-repair"
        contract = flow._execution_contract(config, self.recipe, meta, injection, "model:repair", "model", route)
        config["execution_contract"] = contract
        observation = {"target": "view-2", "missing": ["Heading 2"]}
        feedback = dict(fingerprint=analysis["fingerprint"], route_revision=route, observation=observation,
                        execution_recipe=plan, execution_injection=injection, round=2, completed_rounds=1)
        save(self.base / "analysis.json", analysis)
        save(self.base / "device-feedback.json", feedback)
        save(bundle / "build_attestation.json", meta)
        save(bundle / "execution_contract.json", contract)
        save(bundle / "injection_plan.json", {"decision": injection})
        self.assertTrue(flow._pending_matches_execution(config, analysis, feedback, bundle))
        for change in ({"execution_recipe": dict(plan, summary="Different plan")},
                       {"execution_injection": {}}, {"applied_fingerprint": "already-used"},
                       {"fingerprint": "old-analysis"}, {"route_revision": "old-batch"}):
            with self.subTest(change=change):
                self.assertFalse(flow._pending_matches_execution(config, analysis, dict(feedback, **change), bundle))
        apk = bundle / "capture.apk"
        original = apk.read_bytes()
        apk.write_bytes(b"drifted APK")
        self.assertFalse(flow._pending_matches_execution(config, analysis, feedback, bundle))
        apk.write_bytes(original)

        job = dict(flow.get("job"), config=json.dumps(config))
        with patch.object(flow, "flutter_path", return_value=self.base / "bin/flutter"), \
                patch.object(flow, "source_patch", return_value=None), \
                patch.object(flow.agent, "production_context", return_value={"guidance_id": 0}), \
                patch("studio.planning.evidence", return_value={"navigation_evidence": {}}), \
                patch("studio.planning.analyze", side_effect=ValueError("captured request")) as analyze, \
                patch("studio.seeding.materialize") as materialize:
            with self.assertRaisesRegex(ValueError, "captured request"):
                flow._prepare(job)
        analyze.assert_called_once()
        self.assertEqual(analyze.call_args.args[0]["observations"], observation)
        self.assertEqual(analyze.call_args.args[0]["reference_recipe"], plan)
        materialize.assert_not_called()

    def test_locator_only_repair_resumes_on_the_verified_live_install(self):
        old = self.recipe.model_copy(deep=True)
        old.targets[1].steps = [
            Action(kind="tap", label="Details", before=["widget:Feed"], expect=["widget:Detail"]),
            Action(kind="tap", label="icon:add", before=["widget:Detail"], expect=["widget:Compose"]),
        ]
        new = old.model_copy(deep=True)
        new.targets[1].steps[1].label = "+"
        new.targets[1].steps[1].source_ref = "source:lib/shell.dart:30:5"
        injection = {}
        config = dict(self.config, execution_contract={"injection_sha256": flow._digest(injection)})
        apk = self.base / "bundle/capture.apk"
        environment = {"target": "avd:Demo", "clean_install": True}
        process = ["0", "boot", "123", "/data/app/installation/base.apk"]
        feedback = dict(applied_fingerprint="repaired", execution_recipe=old.model_dump(),
                        execution_injection=injection, round=1, completed_rounds=0,
                        observation={"target": "view-1", "action": {"kind": "tap", "index": 2,
                                                                    "failure": "selector_missing"}},
                        resume_identity={"serial": "emulator-5556", "environment": environment,
                                         "apk_sha256": self.meta["sha256"], "process": process})
        save(self.base / "device-feedback.json", feedback)
        device = Mock(cmd=["adb", "-s", "emulator-5556"], apk_sha=self.meta["sha256"])
        device.capture_process_identity.return_value = process
        device.installed_apk_matches.return_value = True
        current = {"view-0": read(self.base / "candidates.json")[0]}
        analysis = {"fingerprint": "repaired"}

        def resume(candidate=new, ctx=environment):
            return flow._resume_capture_repair(self.base, config, candidate, device, apk, analysis, ctx, current)

        self.assertEqual(resume(), (1, 1))
        device.wait_page.assert_called_once_with(["widget:Detail"], for_capture=True, timeout=3)
        self.assertIsNone(resume(ctx=dict(environment, software_rendering=True)))
        self.assertIsNone(resume(new.model_copy(update={"setup": [Action(kind="hide_keyboard")]})))
        device.capture_process_identity.return_value = process[:-1] + ["new install"]
        self.assertIsNone(resume())
        device.capture_process_identity.return_value = process
        device.installed_apk_matches.return_value = False
        self.assertIsNone(resume())
        device.installed_apk_matches.return_value = True
        device.wait_page.side_effect = capture.PageWaitError(["widget:Detail"])
        self.assertIsNone(resume())
        device.wait_page.side_effect = None
        device.photograph.side_effect = lambda target, *_, **__: {
            "target": target.id, "file": f"{target.id}.png", "width": 320, "height": 640,
        }
        job = dict(flow.get("job"), operation="auto", serial="avd:Demo")
        keys = flow._capture_keys(new, self.meta["sha256"], {}, [], "emulator-5556")
        with patch.object(flow, "_capture_step") as step:
            flow._capture_targets(job, config, self.base, new, device, apk, [], analysis,
                                  current, keys, "emulator-5556", Mock(), resume=resume())
        device.launch.assert_not_called()
        step.assert_called_once()
        self.assertEqual((step.call_args.args[1].label, step.call_args.args[2]), ("+", 2))
        self.assertEqual([call.args[0].id for call in device.photograph.call_args_list], ["view-1", "view-2", "view-3"])
        self.assertEqual(current["view-0"]["file"], self.names[0])
        self.assertEqual(read(self.base / "device-feedback.json")["completed_rounds"], 1)
        self.assertIsNone(resume())

    def test_retry_budgets_do_not_reset_when_failure_categories_alternate(self):
        for cycle in range(3):
            for stage, message in (("analysis", "HTTP 429"), ("device", "error: closed")):
                flow.mark("job", "running", "resume", stage)
                flow._record_failure(flow.get("job"), ValueError(message))
                self.assertEqual(flow.recovery_status("job")["attempt"], cycle + 1)
                self.assertEqual(flow.get("job")["state"], "waiting")
        flow.mark("job", "running", "resume", "analysis")
        flow._record_failure(flow.get("job"), ValueError("HTTP 429"))
        self.assertEqual(flow.get("job")["state"], "attention")
        flow.requeue("job", "auto", "test")
        flow.mark("job", "running", "manual", "analysis")
        flow._record_failure(flow.get("job"), ValueError("HTTP 429"))
        self.assertEqual(flow.recovery_status("job")["attempt"], 1)

    def test_local_repair_patch_keeps_assertions_and_startup_only_repair_keeps_targets(self):
        from studio.planning import compose_device_repair

        recipe = self.recipe.model_copy(deep=True)
        recipe.entry_ready = ["widget:Home", "Old title"]
        recipe.startup_steps = [Action(kind="tap", label="Agree", before=["Terms"], expect=recipe.entry_ready)]
        recipe.targets[2].steps = [Action(kind="tap", label="icon:add", before=["widget:Home"], expect=["widget:Compose"])]
        previous = recipe.model_dump()
        reference = "source:lib/navigation.dart:50:2"
        raw = {"recipe_patch": {"targets": [{"id": "view-2", "selector_patch": {
            "index": 1, "source_ref": reference, "label": "",
        }}]}}
        observation = {"target": "view-2", "action": {"index": 1, "failure": "selector_missing"}}
        result = Recipe.model_validate(compose_device_repair(raw, previous, {}, {}, observation)["recipe"])
        step = result.targets[2].steps[0]
        self.assertEqual((step.label, step.source_ref, step.before, step.expect),
                         (reference, reference, ["widget:Home"], ["widget:Compose"]))
        self.assertEqual(result.targets[:2], recipe.targets[:2])
        with self.assertRaisesRegex(ValueError, "selector_patch"):
            compose_device_repair(raw, previous, {}, {}, dict(observation, target="view-0"))

        noisy = recipe.model_copy(deep=True)
        noisy.entry_ready = ["widget:Home"]
        noisy.startup_steps[0].before = ["Terms & Privacy", "Agree"]
        noisy.setup = [Action(kind="tap_if_present", label="Agree")]
        noisy.targets[2].steps[0].before = None
        noisy.targets[0].steps = [Action(kind="tap_if_present", label="Agree")]
        result = Recipe.model_validate(compose_device_repair(
            {"recipe": noisy.model_dump(), "injection": {}}, previous, {}, {},
            {"target": "setup", "startup_blocker": "consent"})["recipe"])
        self.assertEqual(result.entry_ready, ["widget:Home"])
        self.assertEqual(result.startup_steps[0].before, ["Terms & Privacy", "Agree"])
        self.assertEqual(result.targets, recipe.targets)
        self.assertEqual(result.setup, recipe.setup)

    def test_demo_only_repair_can_still_change_setup_with_verified_prefix(self):
        from studio.planning import _repair_contract

        previous = self.recipe.model_dump()
        repair = self.recipe.model_copy(deep=True)
        repair.setup = [Action(kind="tap", label="Load sample")]
        _repair_contract(repair, {}, previous, {},
                         {"target": "view-1", "failure_kind": "demo_not_ready", "verified_prefix": ["view-0"]},
                         {"navigation_evidence": {}}, True, [])

    def test_missing_static_evidence_preserves_structural_runtime_markers_not_private_labels(self):
        failure = capture.PageWaitError(["Open"], screen_labels=[
            "source:lib/routes/new.dart:45:7", "key:NewTab", "semantics:tab.list", "a private account value"])
        device = Mock()
        device.seed_observations.return_value = {"visible_labels": []}
        with patch("studio.planning.evidence", return_value={"screens": {}, "navigation_evidence": {}}):
            flow._feedback_for_plan({}, self.base, device, None, failure,
                                    {"fingerprint": "first", "injection": {}}, {"targets": []}, "r", {})
        observation = read(self.base / "device-feedback.json")["observation"]
        self.assertEqual(observation["observed_source_refs"], ["source:lib/routes/new.dart:45:7"])
        self.assertEqual(observation["observed_stable_refs"], ["key:NewTab", "semantics:tab.list"])
        self.assertTrue(observation["observation_available"])
        self.assertNotIn("a private account value", json.dumps(observation))

    def test_same_main_path_does_not_suppress_generic_model_repair(self):
        wrapper = Mock(path="lib/main.dart", startup_strategy="entry_wrapper")
        analysis = {"fingerprint": "model", "injection": {}}
        device = Mock()
        device.foreground_package.return_value = "other.app"
        device.runtime_failure.return_value = None
        device.first_launch_terms.return_value = False
        failure = capture.PageWaitError(["Open"], screen_labels=["key:newTab"])
        failure.target = "view-0"
        config = dict(self.config, execution_contract={"repair_policy": "model"})
        with patch.object(flow, "Device", return_value=device), \
                patch.object(flow, "_capture_targets", side_effect=failure), \
                patch.object(flow, "_feedback_for_plan", return_value=True) as feedback:
            result = flow._capture_attempt(flow.get("job"), config, self.recipe, self.meta, [],
                                           analysis, wrapper, "route")
        self.assertIs(result, True)
        feedback.assert_called_once()

    def test_failed_photo_preserves_its_ocr_without_reporting_a_failed_tap(self):
        device = Mock(package=self.meta["package"])
        device.foreground_package.return_value = self.meta["package"]
        device.runtime_failure.return_value = None
        failure = capture.PageWaitError(["widget:Page", "Me"], ["widget:Page"], screenshot=True)
        failure.target = "view-0"
        failure.capture_failed = True
        failure.previous_action = {"index": 1, "kind": "tap", "label": "Me", "tap_point": [1, 2]}
        failure.snapshot = b"the captured frame"
        failure.ocr_rows = [{"text": "Me", "confidence": .82}]
        config = dict(self.config, execution_contract={"repair_policy": "model"},
                      capture_tab_labels={"Page": "Me"})
        with patch.object(flow, "Device", return_value=device), \
                patch.object(flow, "_capture_targets", side_effect=failure), \
                patch.object(flow, "_feedback_for_plan", return_value=True), \
                patch.object(flow, "save_failure_frame", return_value={"file": "frame.jpg"}) as save_frame, \
                patch("studio.ocr.read_screen") as ocr:
            self.assertIs(flow._capture_attempt(flow.get("job"), config, self.recipe, self.meta, [],
                                                {"fingerprint": "run"}, None, "route"), True)
        self.assertEqual(device.capture_tab_labels, {"Page": "Me"})
        save_frame.assert_called_once_with(self.base, failure.snapshot)
        ocr.assert_not_called()
        incident = read(self.base / "navigation-failure.json")
        self.assertEqual(incident["ocr"], failure.ocr_rows)
        self.assertEqual(incident["previous_action"], failure.previous_action)
        messages = [event["message"] for event in flow.job_events("job")]
        self.assertTrue(any("截图验收未通过" in message for message in messages))
        self.assertFalse(any("操作已发送，未观察到目标页面" in message for message in messages))

    def test_package_mismatch_stops_before_install(self):
        config = {"platform": {"record": {"package_name": "com.example.app"}}}
        for package in ("com.example.app", "com.example.app.debug"):
            flow._check_package(config, {"package": package})
        with self.assertRaisesRegex(ValueError, "已阻止安装"):
            flow._check_package(config, {"package": "com.unrelated.app"})

    def test_retry_marker_does_not_repeat_an_unguarded_write(self):
        action = Action(kind="tap", label="Save", expect="Done", retry_on="Save")
        device = Mock()
        device.wait_page.side_effect = capture.PageWaitError(["Done"], screen_labels=["Save"])
        with self.assertRaises(capture.PageWaitError):
            flow._capture_step(device, action, 1)
        device.step.assert_called_once()

    def test_live_repair_preserves_review_revision_and_rejects_no_change(self):
        config = dict(self.config, screenshot_review={"decision": "revise", "revision": "review-1"})
        original = self.recipe.model_dump()
        analysis = {"fingerprint": "first", "recipe": original, "injection": {}}
        feedback = {"fingerprint": "first", "round": 3, "live_escalation": True,
                    "observation": {"target": "view-2"}, "execution_recipe": original}
        save(self.base / "device-feedback.json", feedback)
        with self.assertRaisesRegex(ValueError, "未改变"):
            flow._apply_pending_repair(config, self.base, analysis, Mock(return_value=analysis), Mock())
        self.recipe.targets[2].steps = [Action(kind="tap", label="Details")]
        revised = {"fingerprint": "revised", "recipe": self.recipe.model_dump(), "injection": {}}
        result = flow._apply_pending_repair(config, self.base, analysis, Mock(return_value=revised), Mock(),
                                            live_device=(Mock(), Mock()))
        self.assertEqual(result["screenshot_review_revision"], "review-1")
        self.assertEqual(read(self.base / "analysis.json"), result)
        self.assertEqual(read(self.base / "device-feedback.json")["applied_fingerprint"], "revised")

    def test_cached_analysis_requires_exact_compilation_and_document(self):
        from studio.planning import document_identity
        config = dict(doc_text="local", document="local.md", platform={"document": {"text": "remote"}})
        identity = document_identity(config)
        plan = self.recipe.model_dump()
        analysis = dict(compiler_version=2, document_sha256=identity["sha256"], recipe=plan,
                        injection={}, compiled_sha256=flow._digest([plan, {}]))
        self.assertTrue(flow._analysis_matches(analysis, identity["sha256"]))
        self.assertFalse(flow._analysis_matches(analysis, document_identity(dict(config, doc_text="new"))["sha256"]))
        self.assertFalse(flow._analysis_matches(dict(analysis, compiler_version=1), identity["sha256"]))
        self.assertFalse(flow._analysis_matches(dict(analysis, injection={"changed": True}), identity["sha256"]))

    def test_operator_guidance_preserves_pending_execution_and_never_binds_unused_preset(self):
        from studio.planning import document_identity
        config = dict(self.config, fusion_id="record", source=str(self.base), platform={
            "document": {"text": "source"}, "record": {"feishu_record_id": "record"}})
        plan = self.recipe.model_dump()
        analysis = dict(fingerprint="first", compiler_version=2, document_sha256=document_identity(config)["sha256"],
                        recipe=plan, injection={}, compiled_sha256=flow._digest([plan, {}]), guidance_id=0)
        save(self.base / "analysis.json", analysis)
        observation = {"target": "view-2", "observed_stable_refs": ["key:Details"]}
        save(self.base / "device-feedback.json", {"fingerprint": "first", "execution_recipe": plan,
             "execution_injection": {}, "observation": observation, "route_revision": "previous"})
        job = dict(flow.get("job"), config=json.dumps(config))
        with patch.object(flow, "flutter_path", return_value=self.base / "bin/flutter"), \
                patch.object(flow.agent, "production_context", return_value={"guidance_id": 1}), \
                patch("studio.planning.analyze", side_effect=ValueError("captured request")) as analyze, \
                patch.object(flow, "_verified_recipe") as preset:
            with self.assertRaisesRegex(ValueError, "captured request"):
                flow._prepare(job)
        supplied = analyze.call_args.args[0]
        self.assertEqual(supplied["observations"], observation)
        self.assertEqual(supplied["agent_context"]["guidance_id"], 1)
        self.assertEqual(supplied["reference_recipe"], plan)
        preset.assert_not_called()

    def test_damaged_zip_cannot_be_reported_as_idempotent_success(self):
        flow.deliver("job", self.names)
        (self.base / "store-assets.zip").write_bytes(b"broken")
        with self.assertRaisesRegex(ValueError, "素材包校验失败"):
            flow.deliver("job", self.names)
