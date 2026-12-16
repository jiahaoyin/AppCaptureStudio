"""Regression coverage for the execution/retake/approval boundary; no device or network."""
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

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

