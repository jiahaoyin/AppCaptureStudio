import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
from tempfile import TemporaryDirectory

from PIL import Image

from studio import fusion_runtime, planning
from studio.capture import Device, PageWaitError
from studio.gallery import PickerError, _album_thumbnail, select
from studio.models import Recipe
from studio.seeding import materialize


class ModelProductionTests(TestCase):
    def test_fill_reacquires_shifted_focus_and_reads_edited_value(self):
        from studio.models import Action
        device = Device.__new__(Device)
        device.probe = True
        device.foreground = Mock()
        device.adb = Mock()
        field = dict(label="Trip label", x=50, y=100, editable=True, inputFocus=True)
        device.flutter_labels = Mock(side_effect=[
            [{**field, "inputFocus": False}], [{**field, "inputFocus": False}], [field],
            [field, dict(label="June trip", x=50, y=100, editable=False, fieldValue=True)],
        ])
        with patch("studio.capture.time.sleep"):
            point = device._fill_field("Trip label", Action(kind="fill", label="Trip label", value="June trip"), (50, 260))
        self.assertEqual(point, (50, 100))
        self.assertEqual([call.args for call in device.adb.call_args_list],
                         [("shell","input","tap","50","100"), ("shell","input","text","June%strip")])

    def test_caliro_model_repair_cannot_rewrite_verified_carousel(self):
        recipe = Recipe(targets=[
            {"id": f"view-{i}", "title": f"View {i}", "ready": "Vivienne Ashford"} for i in range(4)
        ])
        previous = recipe.model_dump()
        recipe.targets[2].ready = "New marker"
        planning.validate_repair_prefix(recipe, {}, previous, {}, ["view-0", "view-1"])
        recipe.targets[0].ready = ["Vivienne Ashford", "Marcus Delaine"]
        with self.assertRaisesRegex(ValueError, "必须原样保留"):
            planning.validate_repair_prefix(recipe, {}, previous, {}, ["view-0", "view-1"])

    def test_indexed_selector_counts_distinct_positions_and_uses_exact_matches(self):
        entries = [("clock", (20, 60)), ("clock", (10, 30)), ("clock", (10, 30)),
                   ("clock parts", (1, 1))]
        self.assertEqual(Device.match_point(entries, "clock", None), (None, 2))
        self.assertEqual(Device.match_point(entries, "clock", 1), ((10, 30), 2))
        self.assertEqual(Device.match_point(entries, "clock", 2), ((20, 60), 2))
        self.assertEqual(Device.match_point(entries, "clock", 3), (None, 2))

    def test_visible_flutter_error_is_rejected_even_when_page_labels_are_present(self):
        device = Device.__new__(Device)
        device.package = "example.app"
        device.probe_dir = "code_cache"
        device.adb = Mock(return_value=b"code_cache\n" + json.dumps([
            {"label": "Home", "x": 20, "y": 40},
            {"label": "BoxConstraints error", "x": 160, "y": 320, "render_error": True},
        ]).encode())
        with patch("studio.capture.time.sleep"), self.assertRaisesRegex(ValueError, "BoxConstraints error"):
            device.flutter_labels()

    def test_static_preferences_require_a_real_typed_read(self):
        source = """
            static const String appName = 'JoinPix';
            static const String readyKey = 'demo_ready';
            final title = prefs.getString('demo_title');
            final ready = prefs.getBool(readyKey);
            await prefs.setBool('write_only', true);
            // prefs.getBool('comment_only');
        """
        self.assertEqual(planning.preference_types(source), {"demo_title": {"string"}, "demo_ready": {"bool"}})
        proof = {"screens": {"lib/home.dart": ["Home"]}, "assets": [],
                 "preference_keys": ["demo_ready"], "preference_types": {"demo_ready": "bool"}}
        raw = {"profile": {"positioning": "Test", "features": [{"name": "Home", "evidence": "lib/home.dart"}]},
               "recipe": {"targets": [{"id": f"view-{i}", "title": "Home", "ready": "Home"} for i in range(4)]},
               "injection": {"reason": "Test", "preferences": [{"key": "demo_ready", "type": "string", "value": "true"}]}}
        warnings = []
        planning.validate_plan(raw, proof, "shared_preferences", warnings=warnings)
        self.assertTrue(any(note["rule"] == "preference_type" for note in warnings))
        raw["injection"]["preferences"][0]["key"] = "JoinPix"
        warnings = []
        planning.validate_plan(raw, proof, "shared_preferences", warnings=warnings)
        self.assertTrue(any(note["rule"] == "preference_source" for note in warnings))

    def test_joinpix_recipe_opens_the_picker_from_the_correct_control(self):
        from studio.joinpix_recipe import capture_recipe

        resources = [{"name": f"photo-{index}.png", "kind": "illustration", "delivery": "gallery"} for index in range(1, 4)]
        targets = capture_recipe({"resources": resources})["targets"]
        self.assertEqual([step["label"] for step in targets[1]["steps"]],
                         ["Gallery", "photo-1.png", "Tap to Select", "Choose from Gallery", "photo-2.png",
                          "Tap to Select", "Choose from Gallery", "photo-3.png"])
        self.assertIn("Select Images (3/9)", targets[1]["ready"])

    def test_compose_picker_deduplicates_the_single_thumbnail_within_the_verified_album(self):
        cover = {"bounds": "[0,519][446,965]", "clickable": "true"}
        accessibility_child = {"bounds": cover["bounds"], "content-desc": "Photo taken on Dec 1"}
        back = {"content-desc": "Back", "bounds": "[48,339][120,411]"}
        header = {"text": "ACS-test", "bounds": "[180,337][809,414]"}
        self.assertEqual(_album_thumbnail([back, header, cover, accessibility_child], "ACS-test"), accessibility_child)
        self.assertIsNone(_album_thumbnail([back, {**header, "bounds": "[180,700][809,750]"}, cover], "ACS-test"))
        other_photo = {"bounds": "[448,519][894,965]", "content-desc": "Photo taken on Dec 2"}
        self.assertIsNone(_album_thumbnail([back, header, cover, accessibility_child, other_photo], "ACS-test"))

    def test_picker_identifies_navigation_failure_before_trying_a_file_match(self):
        device = Mock(package="com.example.android")
        device.foreground_package.return_value = device.package
        asset = {"name": "batch-image.png", "album": "ACS-test"}
        with (
            patch("studio.gallery.time.monotonic", side_effect=[0, 11, 11]),
            patch("studio.gallery.picker_nodes") as nodes,
            self.assertRaises(PickerError) as failed,
        ):
            select(device, asset)
        self.assertEqual(failed.exception.stage, "not_open")
        nodes.assert_not_called()
        device.adb.assert_not_called()

    def test_model_request_uses_128k_and_max_and_rejects_truncated_content(self):
        model = "deepseek-v4.1-flash"
        channel = {"model": model, "api_base": "https://example.invalid", "api_key": "fixture"}
        modules = {
            "core.api_urls": SimpleNamespace(chat_completions_url=lambda base: base),
            "web.core.text_apis": SimpleNamespace(effective_text_api=lambda key: channel),
        }
        response = SimpleNamespace(status_code=200, json=lambda: {
            "choices": [{"finish_reason": "length", "message": {"content": '{"partial":true}'}}],
        })
        request = {"operation": "analyze", "model": model, "messages": [], "max_tokens": 8000}
        with patch.dict(sys.modules, modules), patch("httpx.post", return_value=response) as post:
            with self.assertRaisesRegex(ValueError, "结束原因 length.*131072 tokens"):
                fusion_runtime.execute(request)
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["max_tokens"], 131072)
        self.assertEqual(body["reasoning_effort"], "max")
        self.assertEqual(body["thinking"], {"type": "enabled"})
        self.assertEqual(body["response_format"], {"type": "json_object"})

    def test_pawpal_marker_arrays_are_accepted_by_the_planner(self):
        screen = "lib/screens/pet_page.dart"
        markers = [
            ["Today", " All ", "Luna is all set", "today"],
            ["Care", "Walk", "Feed", "Water", "Add"],
            ["Trail", "Monday", "Today", "Yesterday"],
            ["Points", "Hearts", "Best", "Treasures", "Ready"],
        ]
        raw = {
            "profile": {
                "positioning": "宠物护理",
                "features": [{"name": "护理记录", "evidence": screen}],
            },
            "recipe": {
                "summary": "展示宠物护理功能",
                "targets": [
                    {"id": f"view-{i}", "title": f"页面 {i}", "ready": labels, "evidence": screen}
                    for i, labels in enumerate(markers)
                ],
            },
            "injection": {"reason": "使用内置样例"},
        }
        cfg = {"commit": "abc", "platform": {"record": {"app_name": "Pawpal"}, "document": {}}}
        proof = {"screens": {screen: ["Today", "Care", "Trail", "Points"]}, "assets": [], "preference_keys": []}
        channels = [{"key": "STYLE_ANALYZER", "ready": True, "model": "test-planner"}]
        with (
            TemporaryDirectory() as directory,
            patch.object(planning, "evidence", return_value=proof),
            patch.object(planning.fusion, "channels", return_value=channels),
            patch.object(planning.fusion, "owner_call", return_value={"result": raw, "usage": {}}) as owner,
        ):
            plan = planning.analyze(cfg, Path(directory), lambda message: None)
        owner.assert_called_once()
        self.assertEqual(plan["repair_attempts"], [])
        expected = [["Today", "All", "Luna is all set"], *markers[1:]]
        self.assertEqual([target["ready"] for target in plan["recipe"]["targets"]], expected)

    def test_page_wait_requires_markers_in_a_single_snapshot(self):
        device = Device.__new__(Device)
        device.probe = False
        labels = ("Today", "All")
        with (
            patch("studio.capture.time.monotonic", side_effect=[0, 1, 23]),
            patch("studio.capture.time.sleep"),
            patch.object(device, "page_snapshots", return_value=[["Today", "Install"], ["All"]]),
            self.assertRaises(PageWaitError) as failed,
        ):
            device.wait_page(labels)
        self.assertEqual(failed.exception.matched, ("Today",))
        self.assertEqual(failed.exception.missing, ("All",))
        with patch.object(device, "page_snapshots", return_value=[["Today", "All tasks"]]):
            device.wait_page(labels)

    def test_single_page_marker_uses_page_rules_and_preserves_failure_observation(self):
        device = Device.__new__(Device)
        with (
            patch("studio.capture.time.monotonic", side_effect=[0, 1, 23]),
            patch("studio.capture.time.sleep"),
            patch.object(device, "page_snapshots", return_value=[["Install"]]),
            self.assertRaises(PageWaitError) as failed,
        ):
            device.wait_page(("All",))
        self.assertEqual(failed.exception.missing, ("All",))
        self.assertEqual(failed.exception.screen_labels, ("Install",))

    def test_scoped_route_text_must_be_inside_the_visible_page(self):
        device = Device.__new__(Device)
        device.probe = True
        device.flutter_labels = Mock(return_value=[
            {"label": "Open", "owners": ["Home"]}, {"label": "Editor", "owners": ["Sheet"]},
        ])
        with patch("studio.capture.time.monotonic", side_effect=[0, 1, 23]), patch("studio.capture.time.sleep"):
            with self.assertRaises(PageWaitError) as failed:
                device.wait_page(["widget:Sheet", "Open"])
        self.assertEqual(failed.exception.missing, ("Open",))
        device.flutter_labels.return_value = [{"label": "Artist’s\n  tools", "owners": ["Sheet"]}]
        device.wait_page(["widget:Sheet", "Artist's tools"])

    def test_feedback_is_rejected_as_target_but_can_appear_on_main_page(self):
        targets = [
            {"id": f"view-{i}", "title": f"View {i}", "ready": f"Heading {i}"} for i in range(4)
        ]
        targets[1]["title"] = "意见反馈"
        with self.assertRaisesRegex(ValueError, "意见反馈"):
            planning.validate_capture_targets(Recipe.model_validate({"targets": targets}))
        targets[1]["title"] = "艺术字编辑"
        planning.validate_capture_targets(Recipe.model_validate({"targets": targets}))

    def test_report_menu_is_excluded_but_business_reports_remain_eligible(self):
        targets = [{"id": f"view-{i}", "title": f"View {i}", "ready": f"Heading {i}"} for i in range(4)]
        targets[3]["ready"] = ["Report Content", "Skip This"]
        with self.assertRaisesRegex(ValueError, "举报操作"):
            planning.validate_capture_targets(Recipe.model_validate({"targets": targets}))
        with self.assertRaisesRegex(PageWaitError, "report content"):
            Device.check_feedback(["Exhibition Atlas", "Report Content", "Skip This"])
        targets[3]["ready"] = ["Monthly Report", "Cancel"]
        planning.validate_capture_targets(Recipe.model_validate({"targets": targets}))
        Device.check_feedback(targets[3]["ready"])

    def test_keyboard_dismissal_waits_for_android_to_hide_it(self):
        device = Device.__new__(Device)
        device.keyboard_visible = Mock(side_effect=[True, True, False])
        device.adb = Mock()
        device.foreground = Mock()
        with patch("studio.capture.time.sleep"):
            device.hide_keyboard()
        device.adb.assert_called_once_with("shell", "input", "keyevent", "4")
        self.assertEqual(device.keyboard_visible.call_count, 3)
        device.foreground.assert_called_once()

    def test_planner_recovers_truncated_and_invalid_model_responses(self):
        screen = "lib/screens/home.dart"
        proof = {"screens": {screen: ["Today"]}, "assets": [], "preference_keys": []}
        cfg = {"commit": "abc", "platform": {"record": {"app_name": "Pawpal"}, "document": {}}}
        channels = [{"key": "STYLE_ANALYZER", "ready": True, "model": "test-planner"}]
        raw = {
            "profile": {"positioning": "宠物护理", "features": [{"name": "护理记录", "evidence": screen}]},
            "recipe": {
                "summary": "展示护理功能",
                "targets": [
                    {"id": f"view-{i}", "title": f"页面 {i}", "ready": "Today", "evidence": screen}
                    for i in range(4)
                ],
            },
            "injection": {"reason": "使用内置样例"},
        }
        broken = json.loads(json.dumps(raw))
        broken["recipe"]["targets"][0]["ready"] = {"untrusted": "raw field value"}
        responses = [
            ValueError("模型未返回正文（结束原因 length）"),
            {"result": broken, "usage": {}},
            {"result": raw, "usage": {}},
        ]
        log = []
        with (
            TemporaryDirectory() as directory,
            patch.object(planning, "evidence", return_value=proof),
            patch.object(planning.fusion, "channels", return_value=channels),
            patch.object(planning.fusion, "owner_call", side_effect=responses) as owner,
        ):
            plan = planning.analyze(cfg, Path(directory), log.append)
        self.assertEqual(owner.call_count, 3)
        self.assertTrue(all("max_tokens" not in call.args[0] for call in owner.call_args_list))
        self.assertEqual(plan["recipe"]["targets"][0]["ready"], "Today")
        self.assertEqual(len(plan["repair_attempts"]), 2)
        self.assertIn("就绪标记", plan["repair_attempts"][1])
        self.assertNotIn("raw field value", "\n".join(log))
        self.assertNotIn("pydantic", "\n".join(log))

    def test_static_tab_diagnostics_do_not_spend_model_repair_rounds(self):
        pages = ["FeedPage", "PrepPage", "PlansPage", "ProfilePage"]
        paths = [f"lib/page{i}.dart" for i in range(4)]
        navigation = {path: {"widgets": [page, "_" + page + "Tile"]}
                      for path, page in zip(paths, pages)}
        navigation["lib/shell.dart"] = {"main_tabs": [
            {"page": page, "bar": "DotNavigationBar", "runtime_icon": f"icon:tab{i}"}
            for i, page in enumerate(pages)
        ]}
        proof = {"screens": dict.fromkeys(paths, ["Content"]), "navigation_evidence": navigation,
                 "assets": [], "preference_keys": []}
        raw = {
            "profile": {"positioning": "Meal planning", "features": [{"name": "Feed", "evidence": paths[0]}]},
            "recipe": {"summary": "Main tabs", "targets": [
                {"id": f"page-{i}", "title": page, "ready": [page], "evidence": paths[i]}
                for i, page in enumerate(pages)
            ]},
            "injection": {"reason": "Built-in content"},
        }
        for index, target in enumerate(raw["recipe"]["targets"][1:], 1):
            target["steps"] = [{"kind": "tap", "label": f"icon:tab{index}", "within": "DotNavigationBar",
                                "before": [pages[index - 1]], "expect": [pages[index]]}]
        missing = json.loads(json.dumps(raw))
        for target in missing["recipe"]["targets"]:
            target.update(evidence=paths[0], ready=["FeedPage"])
        channels = [{"key": "STYLE_ANALYZER", "ready": True, "model": "test-planner"}]
        cfg = {"commit": "abc", "platform": {"record": {"app_name": "TabTest"}, "document": {}}}
        with (
            TemporaryDirectory() as directory,
            patch.object(planning, "evidence", return_value=proof),
            patch.object(planning.fusion, "channels", return_value=channels),
            patch.object(planning.fusion, "owner_call", side_effect=[
                {"result": missing}, {"result": missing}, {"result": raw},
            ]) as owner,
        ):
            plan = planning.analyze(cfg, Path(directory), lambda message: None)
        self.assertEqual(owner.call_count, 1)
        self.assertEqual(plan["repair_attempts"], [])
        self.assertEqual(plan["retry_counts"], {"response": 0, "format": 0})
        self.assertTrue(any(note["rule"] == "tab_coverage" for note in plan["validation_warnings"]))
        self.assertEqual([target["ready"] for target in plan["recipe"]["targets"]], [["FeedPage"]] * 4)
        raw["recipe"]["targets"][1]["steps"][0]["within"] = "UnknownBar"
        warnings = []
        recipe, _, _ = planning.validate_plan(raw, proof, "none", warnings=warnings)
        self.assertEqual(recipe.targets[1].steps[0].within, "UnknownBar")
        self.assertTrue(any(note["rule"] == "container" for note in warnings))

    def test_model_repair_resumes_validation_turn_after_transport_failure(self):
        screen = "lib/home.dart"
        proof = {"screens": {screen: ["Home", "Next"]}, "assets": [], "preference_keys": []}
        prior = {"summary": "first plan"}
        cfg = {"commit": "abc", "platform": {"record": {"app_name": "Test"}, "document": {}},
               "observations": {"target": "home", "action": {"index": 1, "label": "Next"}},
               "reference_recipe": prior, "reference_commit": "abc"}
        channel = [{"key": "STYLE_ANALYZER", "ready": True, "model": "test-planner"}]
        with (
            TemporaryDirectory() as directory,
            patch.object(planning, "evidence", return_value=proof),
            patch.object(planning.fusion, "channels", return_value=channel),
            patch.object(planning.fusion, "owner_call", side_effect=[
                {"result": {"recipe": {}}}, ValueError("HTTP 503"), ValueError("stop test"),
            ]) as send,
        ):
            base = Path(directory)
            with self.assertRaisesRegex(ValueError, "HTTP 503"):
                planning.analyze(cfg, base, lambda message: None)
            first, pending = [call.args[0]["messages"] for call in send.call_args_list]
            self.assertEqual(json.loads(first[2]["content"])["recipe"], prior)
            self.assertIn("device_feedback", json.loads(first[3]["content"]))
            with self.assertRaisesRegex(ValueError, "stop test"):
                planning.analyze(cfg, base, lambda message: None)
            self.assertEqual(send.call_args.args[0]["messages"], pending)

    def test_response_and_format_retries_have_separate_persisted_budgets(self):
        proof = {"screens": {}, "assets": [], "preference_keys": []}
        config = {"commit": "fixture", "platform": {"record": {"app_name": "Fixture"}, "document": {}}}
        raw = {"recipe": {"targets": [
            {"id": f"view-{i}", "title": "View", "ready": "Page"} for i in range(4)
        ]}}
        responses = [ValueError("JSONDecodeError")] * 3 + [{"result": {}}] * 3 + [{"result": raw}]
        with TemporaryDirectory() as directory, \
                patch.object(planning, "evidence", return_value=proof), \
                patch.object(planning.fusion, "channels", return_value=[
                    {"key": "STYLE_ANALYZER", "ready": True, "model": "fixture"}]), \
                patch.object(planning.fusion, "owner_call", side_effect=responses) as owner:
            base = Path(directory)
            plan = planning.analyze(config, base, Mock())
            self.assertEqual(owner.call_count, 7)
            self.assertEqual(plan["retry_counts"], {"response": 3, "format": 3})
            self.assertFalse((base / "analysis-session.json").exists())

    def test_exhausted_format_session_does_not_restart_on_worker_reentry(self):
        from studio.common import read
        from studio.workflow import _reset_model_retry_budget

        config = {"commit": "fixture", "platform": {"record": {"app_name": "Fixture"}, "document": {}}}
        with TemporaryDirectory() as directory, \
                patch.object(planning, "evidence", return_value={"screens": {}, "assets": []}), \
                patch.object(planning.fusion, "channels", return_value=[
                    {"key": "STYLE_ANALYZER", "ready": True, "model": "fixture"}]), \
                patch.object(planning.fusion, "owner_call", return_value={"result": {}}) as owner:
            base = Path(directory)
            with self.assertRaisesRegex(ValueError, "需要人工处理"):
                planning.analyze(config, base, Mock())
            self.assertEqual(owner.call_count, 4)
            session = read(base / "analysis-session.json")
            self.assertEqual(session["retry_counts"], {"response": 0, "format": 4})
            with self.assertRaisesRegex(ValueError, "显式继续任务"):
                planning.analyze(config, base, Mock())
            self.assertEqual(owner.call_count, 4)
            _reset_model_retry_budget(base)
            reset = read(base / "analysis-session.json")
            self.assertEqual(reset["messages"], session["messages"])
            self.assertFalse(reset["exhausted"])
            owner.side_effect = ValueError("fresh round")
            with self.assertRaisesRegex(ValueError, "fresh round"):
                planning.analyze(config, base, Mock())
            self.assertEqual(owner.call_count, 5)

    def test_repair_can_update_startup_and_verified_prefix_without_static_rejection(self):
        old = Recipe(entry_ready=["Home"], targets=[
            {"id": f"view-{i}", "title": "View", "ready": "Home"} for i in range(4)
        ]).model_dump()
        revised = {**old, "startup_steps": [{"kind": "hide_keyboard"}]}
        raw = {"recipe": revised, "injection": {"reason": "Use built-in data"}}
        config = {"commit": "fixture", "platform": {"record": {"app_name": "Fixture"}, "document": {}},
                  "observations": {"target": "view-1", "verified_prefix": ["view-0"]},
                  "reference_recipe": old, "reference_injection": {}, "reference_commit": "fixture"}
        with TemporaryDirectory() as directory, \
                patch.object(planning, "evidence", return_value={"screens": {}, "assets": []}), \
                patch.object(planning.fusion, "channels", return_value=[
                    {"key": "STYLE_ANALYZER", "ready": True, "model": "fixture"}]), \
                patch.object(planning.fusion, "owner_call", return_value={"result": raw}) as owner:
            result = planning.analyze(config, Path(directory), Mock())
        owner.assert_called_once()
        self.assertEqual(result["recipe"]["startup_steps"][0]["kind"], "hide_keyboard")
        self.assertTrue(any(note["rule"] == "verified_prefix" for note in result["validation_warnings"]))
        self.assertEqual(result["retry_counts"], {"response": 0, "format": 0})

    def test_injection_validation_checks_the_builder_contract_without_source_guessing(self):
        from studio.seeding import validate_injection

        plan = {"resources": [{"name": "sample.png", "kind": "repo", "source": "assets@demo/photo (1).png"}],
                "preferences": [{"key": "first_launch_agreed", "type": "bool", "value": True}]}
        validate_injection(plan, "shared_preferences")
        plan["preferences"][0]["value"] = "true"
        with self.assertRaisesRegex(ValueError, "type.*value"):
            validate_injection(plan, "shared_preferences")
        plan["preferences"][0]["value"] = True
        with self.assertRaisesRegex(ValueError, "存储适配器"):
            validate_injection(plan, "none")
        plan["preferences"] = []
        plan["resources"][0]["source"] = "../photo.png"
        with self.assertRaisesRegex(ValueError, "仓库内"):
            validate_injection(plan, "none")

    def test_illustration_plan_uses_app_evidence_and_passes_brief_to_image_provider(self):
        screen = "lib/screens/crop_page.dart"
        palette = "lib/theme/app_palette.dart"
        repo_image = "assets/tutorial.png"
        document = "CropLab 是一款带构图网格的图片裁剪工具。"
        image_name = "croplab_coastal_crop.png"
        image_brief = (
            "一张海边灯塔原片，主体略偏右并为裁剪保留宽阔前景，"
            "侧向柔光，海雾蓝与赭黄色调，无字无水印。"
        )
        tree = (
            f"100644 blob screen-blob\t{screen}\0"
            f"100644 blob palette-blob\t{palette}\0"
            f"100644 blob asset-blob\t{repo_image}\0"
        ).encode()
        blobs = {
            "screen-blob": b"Text('Open Photo'); Text('Crop');",
            "palette-blob": b"Color(0xff356078); Color(0x80356078);",
        }

        def read_git(argv, source, *, input=None):
            if argv[1] == "ls-tree":
                return tree
            self.assertEqual(argv[1:3], ["cat-file", "--batch"])
            return b"".join(
                f"{oid} blob {len(blobs[oid])}\n".encode() + blobs[oid] + b"\n"
                for oid in input.decode().splitlines()
            )

        def owner_call(request):
            if request["operation"] == "analyze":
                supplied = json.loads(request["messages"][1]["content"])
                self.assertEqual(supplied["app"], "CropLab")
                self.assertEqual(supplied["document"], document)
                self.assertIn("Open Photo", supplied["screens"][screen])
                self.assertIn(repo_image, supplied["assets"])
                self.assertEqual(supplied["theme_colors"], {palette: ["#356078"]})
                for requirement in ("主体", "场景", "构图", "光线", "色彩"):
                    self.assertIn(requirement, supplied["resource_policy"])
                return {
                    "usage": {},
                    "result": {
                        "profile": {
                            "positioning": "图片裁剪",
                            "features": [{"name": "构图网格", "evidence": screen}],
                        },
                        "recipe": {
                            "summary": "导入原图并展示裁剪",
                            "setup": [
                                {"kind": "tap", "label": "Open Photo"},
                                {"kind": "pick_image", "label": image_name},
                            ],
                            "targets": [
                                {"id": f"view-{i}", "title": f"页面 {i}", "ready": "Crop",
                                 "evidence": screen}
                                for i in range(4)
                            ],
                        },
                        "injection": {
                            "reason": "用有裁剪空间的原片展示构图。",
                            "resources": [
                                {"kind": "illustration", "name": image_name, "text": image_brief},
                            ],
                        },
                    },
                }
            self.assertEqual(request["operation"], "illustration")
            self.assertEqual(request["prompt"], image_brief)
            self.assertEqual(Path(request["out"]).name, image_name)
            Image.new("RGB", (24, 24), "#356078").save(request["out"])
            return {"provider": "openai_images", "model": "test-image", "size": "24x24"}

        channels = [{"key": "STYLE_ANALYZER", "ready": True, "model": "test-planner"}]
        route = {"provider": "openai_images", "model": "test-image", "ready": True}
        with (
            TemporaryDirectory() as directory,
            patch.object(planning, "run", side_effect=read_git),
            patch.object(planning, "tool", return_value="git"),
            patch("studio.seeding.storage_backend", return_value="none"),
            patch.object(planning.fusion, "channels", return_value=channels),
            patch.object(planning.fusion, "owner_call", side_effect=owner_call) as owner,
        ):
            root = Path(directory)
            config = {
                "source": str(root),
                "root": str(root),
                "commit": "abc",
                "fusion_id": "test-record",
                "platform": {
                    "record": {"app_name": "CropLab"},
                    "document": {"text": document},
                },
            }
            with patch.object(planning, "DATA", root):
                analysis = planning.analyze(config, root / "first", lambda message: None)
                cached = planning.analyze(config, root / "second", lambda message: None)
                self.assertEqual(cached, analysis)
            result = materialize(analysis["injection"], root, "abc", root / "generated", route)
            self.assertEqual(result["gallery"], [image_name])
            self.assertEqual(
                [call.args[0]["operation"] for call in owner.call_args_list],
                ["analyze", "illustration"],
            )

    def test_picker_binds_to_existing_image_and_uses_canonical_filename(self):
        recipe = Recipe.model_validate({
            "targets": [
                {"id": f"view-{i}", "title": f"View {i}", "ready": f"Title {i}"}
                for i in range(4)
            ],
            "setup": [{"kind": "pick_image", "label": r"demo\PORTRAIT.PNG"}],
        })
        injection = {"resources": [
            {"kind": "illustration", "name": "portrait.png"},
            {"kind": "repo", "name": "spare.jpg", "delivery": "gallery"},
        ]}
        planning.bind_gallery_resources(recipe, injection)

        self.assertEqual(recipe.setup[0].label, "portrait.png")
        self.assertEqual(injection["resources"][0]["delivery"], "gallery")

        recipe.setup[0].label = "portrait"
        injection["resources"].append({"kind": "repo", "name": "portrait.webp"})
        with self.assertRaisesRegex(ValueError, "匹配到多张原图"):
            planning.bind_gallery_resources(recipe, injection)
        recipe.setup[0].label = "elsewhere.png"
        with self.assertRaisesRegex(ValueError, "没有对应原图"):
            planning.bind_gallery_resources(recipe, injection)

    def test_startup_dialog_is_allowed_for_setup_but_not_capture(self):
        recipe = Recipe.model_validate({
            "targets": [{"id": f"view-{i}", "title": f"View {i}", "ready": f"Title {i}"}
                        for i in range(4)],
            "setup": [{"kind": "tap_if_present", "label": "Accept & enter"}],
        })
        planning.validate_capture_targets(recipe)
        recipe.targets[0].ready = "Before you begin"
        with self.assertRaisesRegex(ValueError, "截图目标改用业务页面"):
            planning.validate_capture_targets(recipe)

    def test_farlon_uses_hive_hook_without_importing_shared_preferences(self):
        spec = b"name: farlon\ndependencies:\n  hive_ce_flutter: ^2.1.0\n"
        bootstrap = b"Kx7HiveBootstrap Kx7MetaBoxAccess saveCoachSeen AppConfig.kx7CoachSeenKey"
        with TemporaryDirectory() as directory, patch("studio.seeding.run", side_effect=[spec, bootstrap]):
            root = Path(directory)
            plan = {"preferences": [{"key":"kx7CoachMarksSeen","type":"bool","value":True}]}
            ready = materialize(plan, root, "commit", root/"generated")
            self.assertEqual(ready["manifest"]["storage_backend"], "farlon_hive")
            self.assertIn("saveCoachSeen(true)", ready["adapter_text"])
            self.assertNotIn("shared_preferences", ready["adapter_text"])

    def test_text_seed_and_resume(self):
        with TemporaryDirectory() as d:
            root=Path(d);plan={'resources':[{'name':'example.txt','kind':'text','text':'真实样例'}], 'preferences':[]}
            first=materialize(plan,root,'commit',root/'out')
            self.assertEqual((Path(first['demo'])/'example.txt').read_text(encoding='utf-8'),'真实样例')
            self.assertEqual(materialize(plan,root,'commit',root/'out'),first)
            (Path(first['demo'])/'example.txt').write_bytes(b'changed')
            self.assertEqual(materialize(plan,root,'commit',root/'out')['media'],first['media'])

    def test_bad_path_is_rejected(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaises(ValueError):
                materialize({'resources':[{'name':'../escape.txt','kind':'text','text':'x'}]},root,'c',root/'out')
            self.assertFalse((root/'escape.txt').exists())

    def test_no_fabricated_profile_after_provider_failure(self):
        config=dict(commit='abc',platform={'record':{'app_name':'Example'},'document':{}})
        with TemporaryDirectory() as d,patch.object(planning,'evidence',return_value={'screens':{},'assets':[],'preference_keys':[]}),patch.object(planning.fusion,'channels',return_value=[dict(key='STYLE_ANALYZER',ready=True,model='test')]),patch.object(planning.fusion,'owner_call',side_effect=ValueError('HTTP 403')):
            with self.assertRaisesRegex(ValueError,'403'):planning.analyze(config,Path(d),lambda msg:None)
            self.assertFalse((Path(d)/'analysis.json').exists())
