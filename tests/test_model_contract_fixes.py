"""Offline model-contract and holdout tests. No device or provider is contacted."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from studio import planning
from studio.analysis_evidence import SourceFiles, failure_summary
from studio.capture_experience import hints_for, record_delivery
from studio.common import read, save, sha
from studio.models import Recipe
from studio.seeding import validate_injection


def digest(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True,
                                      separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def sample():
    return {"profile": {"positioning": "Test", "features": [{"name": "Home", "evidence": "lib/main.dart"}]},
            "recipe": {"summary": "Sample", "entry_ready": ["Page 0"], "targets": [
                {"id": f"page-{i}", "title": f"Page {i}", "evidence": "lib/main.dart", "ready": f"Page {i}",
                 "steps": [{"kind": "tap", "label": f"Open {i}", "before": [f"Page {i-1}"]}] if i else []}
                for i in range(4)]},
            "injection": {"reason": "Built-in", "resources": [], "preferences": []}}


def proof():
    return {"screens": {"lib/main.dart": ["Page 0", "Page 1", "Page 2", "Page 3"]},
            "navigation_evidence": {}, "assets": [], "preference_keys": [], "preference_types": {}}


class CompilerTests(TestCase):
    def test_misplaced_core_hint_cannot_reset_targets_or_hide_invalid_actions(self):
        raw = sample()
        raw["recipe"]["core_targets"] = ["page-2", "missing", "page-2", {"id": "page-1"}]
        original = deepcopy(raw)
        warnings = []
        recipe, _, _ = planning.validate_plan(raw, proof(), "none", strict_source=True, scene_mode=True,
                                              warnings=warnings)
        self.assertEqual(planning._scene_core_targets(raw, recipe), ["page-2"])
        self.assertTrue(any(w["rule"] == "core_targets" for w in warnings))
        self.assertEqual(raw, original)
        raw["core_targets"] = ["page-0"]
        self.assertEqual(planning._scene_core_targets(raw, recipe), ["page-0"])
        raw["recipe"]["targets"][1]["steps"][0]["unverified"] = True
        with self.assertRaisesRegex(ValueError, "unverified"):
            planning.validate_plan(raw, proof(), "none", strict_source=True, scene_mode=True)

    def compile(self, raw, evidence=None, backend="none"):
        return planning.validate_plan(raw, evidence or proof(), backend, strict_source=True)

    def test_invalid_fill_does_not_hide_independent_picker_and_tap_errors(self):
        raw = sample()
        raw["recipe"]["targets"][2]["steps"] = [
            {"kind": "tap", "label": "Open editor"},
            {"kind": "tap_if_present", "label": "Choose from Library"},
            {"kind": "pick_image", "label": "sample.png"},
            {"kind": "fill", "label": "Story", "value": "A" * 147},
        ]
        with self.assertRaises(planning.PlanValidationError) as error:
            self.compile(raw)
        issues = error.exception.issues
        for term in ("文字过长", "缺少来源页面 before", "必须紧跟", "缺少应用已接收图片的 expect"):
            self.assertTrue(any(term in issue for issue in issues), issues)

    def test_empty_collection_requires_a_rendered_record(self):
        path = "lib/collection.dart"
        dart = """
        Widget build(BuildContext context) => Scaffold(
          appBar: AppBar(title: const Text('Saved')),
          body: rows.isEmpty ? _empty() : ListView.builder(itemCount: rows.length),
        );
        Widget _empty() { return const Center(child: Text('No records here')); }
        """
        evidence = proof()
        evidence["screens"][path] = ["Saved", "No records here"]
        evidence["screens"]["lib/seed.dart"] = ["A sample record"]
        evidence["empty_markers"] = {path: planning.source_empty_markers(dart)}
        raw = sample()
        target = raw["recipe"]["targets"][-1]
        target.update(title="Saved items", evidence=path, ready=["No records here"], steps=[])
        with self.assertRaisesRegex(ValueError, "源码中的空态"):
            planning.validate_plan(raw, evidence, "none", strict_source=True, prefer_populated=True)
        target["ready"] = ["Saved"]
        with self.assertRaisesRegex(ValueError, "实际列表条目"):
            planning.validate_plan(raw, evidence, "none", strict_source=True, prefer_populated=True)
        target["demo_ready"] = ["A sample record"]
        result, _, _ = planning.validate_plan(raw, evidence, "none", strict_source=True, prefer_populated=True)
        self.assertIn("A sample record", result.targets[-1].ready_labels)

    def test_approved_fallback_keeps_prefix_and_rejects_an_unlinked_route(self):
        original, _, injection = self.compile(sample())
        path = "lib/detail.dart"
        evidence = proof()
        evidence["screens"][path] = ["Detail"]
        evidence["navigation_evidence"][path] = {"widgets": ["DetailPage"]}
        proposal = {"replaces": "page-3", "target": {"id": "detail", "title": "Detail", "evidence": path,
                    "ready": ["widget:DetailPage", "Detail"],
                    "steps": [{"kind": "tap", "label": "Open detail", "before": ["Page 2"],
                               "expect": ["widget:DetailPage", "Detail"]}]}}
        resolved = planning.compile_capture_fallback(original, proposal, injection, evidence, "none", Mock())
        _, combined = planning.compose_capture_fallback(original, resolved)
        self.assertEqual(len(combined["targets"]), 4)
        self.assertEqual(combined["targets"][:3], original.model_dump()["targets"][:3])
        self.assertEqual(combined["targets"][-1]["id"], "detail")
        proposal["target"]["steps"][0]["before"] = ["Unreachable"]
        with self.assertRaisesRegex(ValueError, "来源页证据"):
            planning.compile_capture_fallback(original, proposal, injection, evidence, "none", Mock())

    def test_picture_failure_cannot_be_repaired_by_renaming_a_marker(self):
        original, _, injection = self.compile(sample())
        variant = original.model_copy(deep=True)
        variant.targets[-1].ready = "A different marker"
        obs = {"target": "page-3", "presentation_issue": "画面近乎纯色"}
        with self.assertRaisesRegex(ValueError, "单改就绪标记"):
            planning.validate_repair_progress(variant, injection, original.model_dump(), injection, obs)

    def test_gate_tab_expect_and_gallery_are_applied_without_mutating_the_response(self):
        raw, evidence = sample(), proof()
        gate_ref, toggle_ref = "source:lib/consent.dart:4:8", "source:lib/consent.dart:3:8"
        evidence["navigation_evidence"] = {
            "lib/consent.dart": {"controls": [
                {"widget": "GestureDetector", "line": 3, "column": 8, "onTap": "toggle"},
                {"widget": "GestureDetector", "line": 4, "column": 8, "onTapUp": "confirm",
                 "opens": ["HomePage"], "guarded_tap_up": True, "label": "Enter"}]},
            "lib/main.dart": {"widgets": ["HomePage"], "main_tabs": [{"page": "HomePage", "bar": "NavigationBar"}]},
        }
        raw["recipe"]["startup_steps"] = [
            {"kind": "tap", "label": "Terms text", "source_ref": toggle_ref,
             "before": ["Protocol", "Terms text"], "expect": ["Enter", gate_ref]},
            {"kind": "tap", "label": "Enter", "before": ["Enter"], "expect": ["Page 0"]},
        ]
        raw["recipe"]["targets"][2]["steps"].append(
            {"kind": "pick_image", "label": "PHOTO", "expect": ["Page 2"]})
        raw["injection"]["resources"] = [{"kind": "illustration", "name": "photo.png", "text": "Meadow"}]
        original = deepcopy(raw)
        recipe, profile, injection = self.compile(raw, evidence)
        self.assertEqual(raw, original)
        self.assertIn(gate_ref, recipe.startup_steps[1].before)
        self.assertEqual(recipe.startup_steps[0].skip_if, [gate_ref])
        self.assertIn(toggle_ref, recipe.startup_steps[0].before)
        self.assertEqual(recipe.targets[1].ready_labels, ("Page 1", "widget:HomePage"))
        self.assertEqual(recipe.targets[1].steps[0].expect, ["Page 1", "widget:HomePage"])
        self.assertEqual(recipe.targets[2].steps[-1].label, "photo.png")
        self.assertEqual(injection["resources"][0]["delivery"], "gallery")
        again, _, _ = self.compile({"profile": profile, "injection": injection,
                                     "recipe": recipe.model_dump()}, evidence)
        self.assertEqual(again, recipe)

    def test_partial_static_failure_is_advisory_and_does_not_leave_partial_assertions(self):
        evidence = proof()
        evidence["navigation_evidence"] = {"lib/main.dart": {"widgets": ["Home"],
            "main_tabs": [{"page": name, "bar": "NavigationBar", "runtime_icon": f"icon:{name}"}
                          for name in ("Home", "Editor")]}}
        warnings = []
        recipe, _, _ = planning.validate_plan(sample(), evidence, "none", warnings=warnings, strict_source=True)
        self.assertEqual(recipe.targets[0].ready, "Page 0")
        self.assertIn("tab_coverage", {w["rule"] for w in warnings})
        self.assertEqual(recipe.targets[1].steps[0].expect, ["Page 1"])

    def test_known_execution_contradictions_are_not_advisories(self):
        for step in ({"before": []}, {"expct": ["Other"]}, {"kind": "pick_image", "label": "missing.png"}):
            with self.subTest(step=step), self.assertRaises(ValueError):
                raw = sample()
                raw["recipe"]["targets"][1]["steps"][0].update(step)
                self.compile(raw)
        raw = sample()
        raw["recipe"]["targets"][1]["ready_excludes"] = ["page 1"]
        with self.assertRaisesRegex(ValueError, "同时"):
            self.compile(raw)
        raw = sample()
        raw["recipe"]["targets"][0]["ready"] = "widget:Home"
        raw["recipe"]["targets"][1]["steps"][0]["before"] = ["widget:Other"]
        with self.assertRaisesRegex(ValueError, "衔接"):
            self.compile(raw)

    def test_preference_binding_is_typed_and_on_demand_reads_are_indexed(self):
        raw, evidence = sample(), proof()
        pref = {"key": "seed_enabled", "type": "bool", "value": True}
        raw["injection"]["preferences"] = [pref]
        with self.assertRaisesRegex(ValueError, "读取依据"):
            self.compile(raw, evidence, "shared_preferences")
        planning.add_source_evidence(evidence, "lib/store.dart", "final v = prefs.getBool('seed_enabled');")
        self.compile(raw, evidence, "shared_preferences")
        pref.update(type="string", value="true")
        with self.assertRaisesRegex(ValueError, "读取类型"):
            self.compile(raw, evidence, "shared_preferences")
        planning.add_source_evidence(evidence, "lib/other.dart", "final v = prefs.getString('seed_enabled');")
        with self.assertRaisesRegex(ValueError, "读取依据"):
            self.compile(raw, evidence, "shared_preferences")

    def test_invalid_media_cannot_reach_preparation(self):
        for resource in [
            {"kind": "illustration", "name": "wrong.jpg", "text": "Portrait"},
            {"kind": "illustration", "name": "missing.png", "text": " "},
            {"kind": "text", "name": "demo.txt", "text": "Demo", "delivery": "gallery"},
            {"kind": "speech", "name": "speech.mp3", "text": "Demo"},
            {"kind": "repo", "name": "renamed.png", "source": "assets/sound.wav"},
            {"kind": "repo", "name": "photo.png", "source": "assets/photo.png", "delivery": "galery"},
        ]:
            with self.subTest(resource=resource), self.assertRaises(ValueError):
                validate_injection({"resources": [resource]}, "none")

    def test_pinned_tree_not_short_index_determines_existence(self):
        source = SourceFiles({"commit": "fixture"}, proof())
        source.index = (Path("."), {"lib/main.dart": "abc", "assets/extra.png": "def"}, [])
        recipe, _, injection = self.compile(sample())
        injection["resources"].append({"kind": "repo", "source": "assets/extra.png"})
        with patch("studio.common.run", return_value=b"1200"), patch("studio.analysis_evidence.tool", return_value="git"):
            source.validate_references(recipe, injection)
        injection["resources"][0]["source"] = "assets/missing.png"
        with self.assertRaisesRegex(ValueError, "仓库素材"):
            source.validate_references(recipe, injection)
        recipe.targets[1].evidence = "lib/uncommitted.dart"
        with self.assertRaisesRegex(ValueError, "实际存在"):
            source.validate_references(recipe, injection)

    def test_repair_identity_prefix_and_executable_progress_are_required(self):
        previous, _, injection = self.compile(sample())
        observation = {"target": "page-1", "verified_prefix": ["page-0"],
                       "failure_kind": "selector_ambiguous", "action": {"index": 1}}
        def review(recipe, seed=injection):
            planning._repair_contract(recipe, seed, previous.model_dump(), injection, observation, proof(), True, [])
        for attr, value in (("title", "different"), ("id", "substitute"), ("evidence", "lib/other.dart")):
            with self.subTest(attr=attr), self.assertRaisesRegex(ValueError, "不得换页"):
                changed = previous.model_copy(deep=True)
                setattr(changed.targets[1], attr, value)
                review(changed)
        changed = previous.model_copy(deep=True)
        changed.targets[0].ready = "Changed"
        with self.assertRaisesRegex(ValueError, "原样保留"):
            review(changed)
        changed = previous.model_copy(deep=True)
        changed.summary = "Only wording changed"
        with self.assertRaisesRegex(ValueError, "实际执行"):
            review(changed, {**injection, "reason": "Reworded"})
        changed.targets[1].steps[0].expect = ["Something else"]
        with self.assertRaisesRegex(ValueError, "唯一定位"):
            review(changed)
        changed.targets[1].steps[0].anchor = "Album"
        review(changed)
        seed = {"resources": [{"kind": "text", "name": "new.txt", "text": "Example"}]}
        with self.assertRaisesRegex(ValueError, "原演示"):
            review(changed, seed)
        observation.update(failure_kind="demo_not_ready")
        review(changed, seed)

    def test_device_only_refs_are_preserved_without_trusting_malformed_paths(self):
        summary = failure_summary({"screen_state": "picker", "observed_stable_refs": ["key:new-button"],
                                   "observed_source_refs": ["source:lib/detail.dart:42:8", "source:bad",
                                                            "source:lib/../unsafe.dart:5:4"]})
        self.assertIn("source:lib/detail.dart:42:8", summary)
        self.assertIn("key:new-button", summary)
        self.assertIn("picker", summary)
        self.assertNotIn("unsafe", summary)


class ModelInputTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = {"mode": "source", "root": str(self.root), "source": str(self.root), "commit": "abc",
                       "fusion_id": "new-id", "platform": {"record": {"app_name": "New App"},
                       "document": {"text": "OLD_PLATFORM", "source": "remote", "sha256": "old"}}}
        for target, value in [
            ("studio.planning.DATA", self.root),
            ("studio.planning.fusion.channels", lambda: [{"key": "STYLE_ANALYZER", "ready": True, "model": "test",
                                                           "route_fingerprint": "route-v1"}]),
            ("studio.planning.evidence", lambda config: {**proof(), "navigation_evidence": {"lib/main.dart": {}}}),
            ("studio.seeding.storage_backend", lambda *args: "none"),
            ("studio.startup.candidates", lambda *args: {}),
            ("studio.planning.startup_wrapper", lambda *args: None),
            ("studio.analysis_evidence.SourceFiles._index", lambda *args: (self.root, {"lib/main.dart": "oid"}, [])),
        ]:
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.responses = []
        self.requests = []

        def fake_send(operation, model, messages, source=None, **kwargs):
            self.assertEqual(kwargs["route_fingerprint"], "route-v1")
            self.requests.append((deepcopy(messages), source))
            raw = self.responses.pop(0) if self.responses else sample()
            return {"result": raw, "conversation_messages": [*messages,
                    {"role": "assistant", "content": json.dumps(raw)}]}
        patcher = patch("studio.planning.send", side_effect=fake_send)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_plan(self, base="first", **config):
        return planning.analyze({**self.config, **config}, self.root / base, Mock())

    def test_document_override_redacted_full_access_and_cache_contract(self):
        text = "LOCAL api_key=NEVER_SEND_ME\n" + "m" * 16000 + " EndOne"
        self.config.update(doc_text=text)
        result = self.run_plan()
        messages, source = self.requests[0]
        supplied = json.loads(messages[1]["content"])
        self.assertIn("LOCAL", supplied["document"])
        self.assertNotIn("OLD_PLATFORM", str(messages))
        self.assertNotIn("NEVER_SEND_ME", str(messages))
        self.assertEqual(result["document_source"], "local_override")
        self.assertEqual(result["document_sha256"], hashlib.sha256(text.encode()).hexdigest())
        full = next(path for path in source.documents if "/product-" in path)
        self.assertIn("EndOne", source.call("read_source", {"path": full, "start": len(source.documents[full].splitlines())})["text"])
        self.assertIn("recipe.targets[1].steps[0].expect", result["normalized_paths"])
        self.assertEqual(result["recipe"]["targets"][1]["steps"][0]["expect"], ["Page 1"])
        self.assertEqual(self.run_plan("cached"), result)
        self.assertEqual(len(self.requests), 1)
        # Local analysis.json cannot skip the same contract checks as the shared cache.
        damaged = deepcopy(result)
        damaged["recipe"]["targets"][0]["title"] = "Untrusted"
        save(self.root / "cached/analysis.json", damaged)
        self.assertEqual(self.run_plan("cached"), result)
        self.assertEqual(len(self.requests), 1)
        second = self.run_plan("second", doc_text=text.replace("EndOne", "EndTwo"),
                               conversation_fingerprint=result["fingerprint"], conversation_base=self.root / "first")
        self.assertNotEqual(second["fingerprint"], result["fingerprint"])
        self.assertEqual(len(self.requests[-1][0]), 2)
        self.run_plan("empty", doc_text="")
        self.assertEqual(json.loads(self.requests[-1][0][1]["content"])["document"], "")

    def test_unsupported_patch_then_corrected_no_silent_downgrade(self):
        bad = sample()
        bad["recipe"]["startup_patch"] = "entry_wrapper"
        self.responses = [bad, sample()]
        result = self.run_plan()
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(result["retry_counts"]["format"], 1)
        self.assertIn("首启补丁", self.requests[-1][0][-1]["content"])

    def test_new_application_prompt_uses_structural_evidence_without_prior_content(self):
        old = make_delivery(self.root / "other", "OtherPrivateApp")
        record_delivery(self.root, self.root / "other", "run-1", old)
        evidence = proof()
        evidence["navigation_evidence"] = {"lib/main.dart": {"controls": [
            {"widget": "TextButton", "label": "Choose"}, {"widget": "TextButton", "label": "Choose"}]}}
        with patch.object(planning, "evidence", return_value=evidence):
            result = self.run_plan()
        message = self.requests[0][0][1]["content"]
        supplied = json.loads(message)
        self.assertEqual(supplied["cross_app_advice"], result["cross_app_advice"])
        self.assertEqual(supplied["cross_app_advice"][0]["pattern"], "instance_anchor")
        self.assertEqual(supplied["cross_app_advice"][0]["added_during_repair"], 1)
        self.assertNotIn("previous_capture_recipe", supplied)
        for private in ("OtherPrivateApp", "OriginalPrivateButton", "OriginalPrivateAnchor", "private-contents"):
            self.assertNotIn(private, message)

    def test_same_execution_rejected_then_repaired_without_replaying_the_device(self):
        initial = self.run_plan()
        repeated = {"profile": initial["profile"], "recipe": initial["recipe"], "injection": initial["injection"]}
        fixed = deepcopy(repeated)
        fixed["recipe"]["targets"][1]["steps"][0]["anchor"] = "This instance"
        self.responses = [repeated, fixed]
        revised = self.run_plan("repair", reference_recipe=initial["recipe"], reference_commit="abc",
                                reference_injection=initial["injection"], observations={
                                    "verified_prefix": ["page-0"], "target": "page-1",
                                    "failure_kind": "selector_ambiguous", "action": {"index": 1}})
        self.assertEqual(revised["retry_counts"], {"response": 0, "format": 1})
        self.assertIn("实际执行", self.requests[-1][0][-1]["content"])
        self.assertEqual(revised["recipe"]["targets"][0], initial["recipe"]["targets"][0])
        self.assertEqual(revised["recipe"]["targets"][1]["steps"][0]["anchor"], "This instance")

    def test_device_patch_restores_entry_and_verified_targets(self):
        initial = self.run_plan()
        action = deepcopy(initial["recipe"]["targets"][3]["steps"][0])
        action["label"] = "Correct tab"
        self.responses = [{"recipe_patch": {"targets": [{"id": "page-3", "steps": [action]}]}}]
        result = self.run_plan("repair", reference_recipe=initial["recipe"], reference_commit="abc",
                               reference_injection=initial["injection"], reference_profile=initial["profile"],
                               observations={"verified_prefix": ["page-0", "page-1", "page-2"], "target": "page-3",
                                             "failure_kind": "transition_unconfirmed", "action": {"index": 1}})
        self.assertEqual(result["retry_counts"], {"response": 0, "format": 0})
        self.assertEqual(result["recipe"]["entry_ready"], initial["recipe"]["entry_ready"])
        self.assertEqual(result["recipe"]["targets"][:3], initial["recipe"]["targets"][:3])
        self.assertEqual(result["recipe"]["targets"][3]["steps"][0]["label"], "Correct tab")

    def test_repair_ignores_one_appended_target_and_keeps_existing_checkpoints(self):
        from studio import workflow

        initial = self.run_plan()
        candidate = deepcopy({key: initial[key] for key in ("profile", "recipe", "injection")})
        targets = candidate["recipe"]["targets"]
        targets[3]["steps"][0]["label"] = "Correct tab"
        targets.append({"id": "extra", "title": "Optional page", "evidence": "lib/main.dart", "ready": "Extra"})
        candidate["injection"]["reason"] = "The same built-in data, reworded."
        self.responses = [candidate]
        revised = self.run_plan("repair", reference_recipe=initial["recipe"], reference_commit="abc",
                                reference_injection=initial["injection"], observations={
                                    "verified_prefix": ["page-0", "page-1", "page-2"], "target": "page-3",
                                    "failure_kind": "transition_unconfirmed",
                                    "action": {"index": 1, "failure": "transition_unconfirmed"}})
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(revised["retry_counts"], {"response": 0, "format": 0})
        self.assertEqual(revised["recipe"]["targets"][:3], initial["recipe"]["targets"][:3])
        self.assertEqual(len(revised["recipe"]["targets"]), 4)
        self.assertEqual(revised["recipe"]["targets"][3]["steps"][0]["label"], "Correct tab")
        self.assertEqual(revised["injection"], initial["injection"])
        self.assertTrue(any(note["rule"] == "repair_extra_target" for note in revised["validation_warnings"]))
        keys = [
            workflow._capture_keys(Recipe.model_validate(result["recipe"]), "same-apk", {}, [], "emulator",
                                   {"injection_sha256": workflow._digest(result["injection"])})
            for result in (initial, revised)
        ]
        for target in ("page-0", "page-1", "page-2"):
            self.assertEqual(keys[0][target], keys[1][target])
        self.assertNotEqual(keys[0]["page-3"], keys[1]["page-3"])

    def test_initial_plan_accepts_five_distinct_targets(self):
        raw = sample()
        raw["recipe"]["targets"].append(
            {"id": "page-4", "title": "Separate feature", "evidence": "lib/main.dart", "ready": "Result"}
        )
        self.responses = [raw]
        result = self.run_plan()
        self.assertEqual(len(result["recipe"]["targets"]), 5)

    def test_no_prior_injection_or_old_reference_from_different_commit(self):
        self.run_plan(reference_recipe=sample()["recipe"], reference_injection={"reason": "FOREIGN_TEXT"},
                      reference_commit="different")
        self.assertNotIn("FOREIGN_TEXT", str(self.requests))
        with self.assertRaisesRegex(ValueError, "同一提交"):
            self.run_plan("repair", reference_recipe=sample()["recipe"], reference_commit="different",
                          observations={"target": "page-1"})
        self.assertEqual(len(self.requests), 1)


def make_delivery(base, app):
    raw = sample()
    step = raw["recipe"]["targets"][1]["steps"][0]
    step.update(label="OriginalPrivateButton", anchor="OriginalPrivateAnchor", expect=["Page 1"])
    recipe = Recipe.model_validate(raw["recipe"])
    plan = recipe.model_dump()
    old = deepcopy(plan)
    old["targets"][1]["steps"][0]["anchor"] = None
    targets = [t.id for t in recipe.targets]
    config = {"mode": "source", "fusion_id": app, "source": "/private/path/" + app,
              "execution_contract": {"required_targets": targets, "plan_sha256": digest(plan), "review_revision": None}}
    directory = base / "delivery"
    save(directory / "capture_plan.json", plan)
    save(base / "analysis.json", {"fingerprint": "new", "recipe": plan})
    save(base / "device-feedback.json", {"applied_fingerprint": "new", "execution_recipe": old,
         "observation": {"failure_kind": "selector_ambiguous", "target": "page-1"}})
    shots = []
    (directory / "screenshots").mkdir()
    for i, target in enumerate(targets, 1):
        path = f"screenshots/{i:02}-{target}.png"
        (directory / path).write_bytes(f"private-contents-{i}".encode())
        shots.append({"serial": "at-device", "target": target, "source_file": f"original-{i}.png",
                      "file": path, "checkpoint": digest(i), "sha256": sha(directory / path),
                      "device_verified": True})
    manifest = {"schema_version": 2, "run": "run-1", "serial": "at-device", "approved_at": "date",
                "plan_sha256": digest(plan), "review_revision": None, "required_targets": targets, "screenshots": shots}
    manifest["selection_sha256"] = digest({"plan_sha256": digest(plan), "review_revision": None, "screenshots":
        [[s["target"], s["source_file"], s["sha256"], s["checkpoint"], s["serial"]] for s in shots]})
    save(directory / "manifest.json", manifest)
    return config


class HoldoutTests(TestCase):
    def test_only_other_matching_app_counts_reach_the_model_not_old_private_values(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = make_delivery(root / "first", "PrivateOldApp")
            fresh = {"mode": "source", "fusion_id": "NewApp"}
            evidence = {"navigation_evidence": {"lib/new.dart": {"controls": [{"label": "New"}, {"label": "New"}]}}}
            self.assertEqual(record_delivery(root, root / "first", "run-1", old), 1)
            self.assertEqual(record_delivery(root, root / "first", "run-1", old), 0)
            self.assertEqual(hints_for(root, old, evidence), [])
            self.assertEqual(hints_for(root, fresh, proof()), [])
            self.assertEqual(hints_for(root, fresh, evidence)[0]["distinct_apps"], 1)
            other = make_delivery(root / "second", "PrivateOtherApp")
            (root / "second/device-feedback.json").unlink()
            self.assertEqual(record_delivery(root, root / "second", "run-1", other), 1)
            hints = hints_for(root, fresh, evidence)
            self.assertEqual(len(hints), 1)
            self.assertEqual(hints[0]["origin"], "other_approved_apps")
            self.assertEqual(hints[0]["pattern"], "instance_anchor")
            self.assertEqual(hints[0]["distinct_apps"], 2)
            self.assertEqual(hints[0]["added_during_repair"], 1)
            self.assertEqual(hints_for(root, {**fresh, "disable_capture_experience": True}, evidence), [])
            database = root / "capture-experience-v1.sqlite"
            for secret in ("PrivateOldApp", "PrivateOtherApp", "OriginalPrivateButton", "OriginalPrivateAnchor",
                           "lib/main.dart", "at-device", "private-contents", "original-1.png"):
                self.assertNotIn(secret, str(hints))
                self.assertNotIn(secret.encode(), database.read_bytes())
            with sqlite3.connect(database) as connection:
                connection.execute("INSERT INTO experience VALUES(?,?,?)", ("1" * 64, "InjectedFreeText", 1))
            connection.close()
            self.assertEqual(hints_for(root, fresh, evidence), hints)

    def test_missing_approval_stale_selection_unverified_or_changed_bytes_do_not_teach(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root / "first"
            config = make_delivery(base, "RejectedApp")
            path = base / "delivery/manifest.json"
            manifest = read(path)
            for key, value in (("approved_at", None), ("selection_sha256", "a" * 64), ("serial", "different"),
                               ("screenshots", manifest["screenshots"][:-1])):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    save(path, {**manifest, key: value})
                    record_delivery(root, base, "run-1", config)
            manifest["screenshots"][1]["device_verified"] = False
            save(path, manifest)
            with self.assertRaises(ValueError):
                record_delivery(root, base, "run-1", config)
            manifest["screenshots"][1]["device_verified"] = True
            save(path, manifest)
            (base / "delivery" / manifest["screenshots"][0]["file"]).write_bytes(b"changed")
            with self.assertRaises(ValueError):
                record_delivery(root, base, "run-1", config)
            self.assertFalse((root / "capture-experience-v1.sqlite").exists())
