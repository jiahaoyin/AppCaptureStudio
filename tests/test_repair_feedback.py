"""Device corrections must stay anchored to the failed frame and original plan."""
import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from studio import planning, scenes
from studio.models import Action, Recipe


class SceneRepairTests(TestCase):
    def setUp(self):
        names = ["Explore", "Collections", "Journal", "Statistics"]
        self.navigation = {"lib/main.dart": {
            "widgets": [name + "Page" for name in names],
            "main_tabs": [dict(index=i, label=name, page=name + "Page", bar="NavigationBar")
                          for i, name in enumerate(names)],
        }}
        self.proof = {"navigation_evidence": self.navigation, "screens": {"lib/main.dart": names},
                      "assets": [], "preference_keys": [], "preference_types": {}}
        self.original = scenes.tab_recipe(self.navigation)
        self.baseline = self.original.model_dump()
        self.policy = scenes.policy(self.original, self.navigation, {"local_plan": "tabs"})
        self.obs = {"target": "tab-1", "failure_kind": "visual", "visual_feedback": "内容被浮层遮挡",
                    "verified_prefix": ["tab-0"], "verified_scenes": ["tab-0", "tab-2", "tab-3"]}
        self.data = {"reason": "Built-in", "resources": [], "preferences": []}

    def test_legacy_full_response_preserves_omitted_seed_and_ignores_only_prose(self):
        revised = deepcopy(self.baseline)
        revised["targets"][1].update(description="unexpected prose")
        merged = planning.compose_device_repair({"recipe": revised}, self.baseline, self.data, {}, self.obs)
        self.assertEqual(merged["recipe"], self.baseline)
        self.assertEqual(merged["injection"], self.data)
        self.assertIn("description", revised["targets"][1])

    def test_selector_patch_removes_only_harmless_echoes(self):
        obs = dict(target="tab-1", action={"index": 1, "failure": "selector_missing"})
        target = self.baseline["targets"][1]
        update = {**target, "selector_patch": {"index": "1", "anchor": "Books", "note": "visible"},
                  "description": "Find the actual instance"}
        raw = {"recipe_patch": {"targets": update}}
        before = deepcopy(raw)
        merged = planning.compose_device_repair(raw, self.baseline, self.data, {}, obs)
        self.assertEqual(merged["recipe"]["targets"][1]["steps"][0]["anchor"], "Books")
        self.assertEqual(self.original.model_dump(), self.baseline)
        self.assertEqual(before, raw)
        for change in ({"evidence": "lib/other.dart"}, {"ready": "Other"}, {"description": {"steps": []}},
                       {"on_click": "Extra"}, {"id": "tab-2"}, {"selector_patch": {"index": 2, "anchor": "Other"}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                planning.compose_device_repair({"recipe_patch": {"targets": [{**update, **change}]}},
                                               self.baseline, self.data, {}, obs)

    def test_visual_repair_accepts_real_target_action_not_weaker_checks(self):
        candidate = self.original.model_copy(deep=True)

        def verify(observation, data=None):
            planning._repair_contract(candidate, data or self.data, self.baseline, self.data,
                                      observation, self.proof, True, [])

        candidate.targets[1].ready = "Different"
        with self.assertRaisesRegex(ValueError, "单改就绪标记"):
            verify(self.obs)
        candidate.setup_ready = ["Unrelated marker"]
        with self.assertRaisesRegex(ValueError, "单改就绪标记"):
            verify(dict(self.obs, failure_kind="demo_not_ready"))
        candidate.setup_ready = None
        candidate.targets[1].steps.append(Action(kind="hide_keyboard"))
        verify(self.obs)
        candidate.targets[3].ready = "Wrong"
        with self.assertRaisesRegex(ValueError, "已验场景"):
            verify(self.obs)
        with self.assertRaisesRegex(ValueError, "已验场景"):
            verify(dict(self.obs, visual_feedback="", verified_prefix=[]))
        candidate.targets[3] = self.original.targets[3]
        seed = {"resources": [{"kind": "text", "name": "note.txt", "text": "Example"}]}
        with self.assertRaisesRegex(ValueError, "原演示资源"):
            verify(self.obs, seed)
        verify(dict(self.obs, failure_kind="demo_not_ready"), seed)

    def test_local_tab_steps_are_accepted_only_on_existing_direct_routes(self):
        def validate():
            return planning.validate_plan({"recipe": self.baseline, "injection": self.data},
                                          self.proof, "none", strict_source=True, scene_mode=True,
                                          previous_recipe=self.original, previous_roots=self.policy["roots"])
        self.assertEqual(validate()[0], self.original)
        self.baseline["targets"][1]["steps"][0]["label"] = "Other"
        with self.assertRaisesRegex(ValueError, "缺少来源页面"):
            validate()

    def test_independent_business_entry_does_not_depend_on_another_scenes_end(self):
        data = deepcopy(self.baseline)
        data["entry_ready"] = ["widget:Home", "Welcome"]
        for item in data["targets"]:
            item["steps"][0]["before"] = data["entry_ready"]
        recipe = Recipe.model_validate(data)
        with self.assertRaisesRegex(ValueError, "衔接不成立"):
            planning.validate_action_contract(recipe)
        roots = scenes.policy(recipe, {}, {})["roots"]
        planning.validate_action_contract(recipe, roots=roots)

    def test_visual_feedback_is_in_the_request_and_retries_stay_scoped(self):
        bad = {"recipe_patch": {"targets": [{"id": "tab-1", "ready": ["New title"]}]}}
        correction = {"recipe_patch": {"targets": [{
            "id": "tab-1", "title": "Collections", "description": "Close the overlay",
            "steps": [{"kind": "tap", "label": "Collections", "before": ["widget:ExplorePage"],
                       "expect": ["widget:CollectionsPage"]},
                      {"kind": "tap", "label": "Close", "before": ["widget:CollectionsPage"],
                       "expect": ["widget:CollectionsPage", "Books"]}],
        }]}}
        with TemporaryDirectory() as temp:
            root = Path(temp)
            config = dict(mode="source", root=temp, source=temp, commit="abc", scene_mode=True, scene_policy=self.policy,
                          reference_commit="abc", reference_recipe=self.baseline, reference_injection=self.data,
                          observations=self.obs, fusion_id="fixture", platform={"record": {"app_name": "Fixture"}})
            for target, result in [
                ("studio.planning.fusion.channels", [dict(key="STYLE_ANALYZER", model="mock", ready=True)]),
                ("studio.planning.evidence", self.proof), ("studio.seeding.storage_backend", "none"),
                ("studio.startup.candidates", {}), ("studio.planning.startup_wrapper", None),
                ("studio.analysis_evidence.SourceFiles._index", (root, {"lib/main.dart": "oid"}, [])),
            ]:
                self.enterContext(patch(target, return_value=result))
            self.enterContext(patch.object(planning, "DATA", root))
            with patch.object(planning.fusion, "owner_call", side_effect=[{"result": bad}, {"result": correction}]) as send:
                result = planning.analyze(config, root, lambda message: None)
            first, retry = [call.args[0]["messages"] for call in send.call_args_list]
            prompt = first[0]["content"]
            self.assertIn("recipe_patch", prompt)
            self.assertNotIn("归纳简体中文产品画像", prompt)
            self.assertNotIn("即便没有资源", prompt)
            feedback = json.loads(first[-1]["content"])["device_feedback"]
            self.assertEqual(feedback["visual_feedback"], self.obs["visual_feedback"])
            self.assertEqual(feedback["verified_scenes"], self.obs["verified_scenes"])
            self.assertIn("recipe_patch", retry[-1]["content"])
            self.assertEqual(result["recipe"]["targets"][1]["steps"][1]["label"], "Close")
            for i in [0, 2, 3]:
                self.assertEqual(result["recipe"]["targets"][i], self.baseline["targets"][i])
            self.assertTrue(any(note["rule"] == "repair_comment" for note in result["validation_warnings"]))
            self.assertEqual(result["retry_counts"]["format"], 1)
