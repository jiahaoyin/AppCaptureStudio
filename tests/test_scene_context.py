"""Cross-layer tests with pinned Flutter sources, temporary jobs and no production I/O."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tempfile
from unittest import TestCase
from unittest.mock import Mock, patch

import flutter_scene_smoke as sample
import test_scenes as fixtures
from studio import build, capture, fusion, planning, scene_context as context, server, workflow as flow
from studio.common import read, save
from studio.models import Recipe


class Bindings(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = sample.sample(sample.fixture(self.root, True), True)
        self.plan = Recipe.model_validate(self.config["recipe"])

    def test_shared_record_and_source_binding_affect_compiled_digest(self):
        original = self.config["scene_context"]
        values = original["pages"][0]["values"]["entry"]
        values["title"] = {"$record": "walk", "field": "value"}
        files, meta = context.adapter(self.config, build.WRAPPER)
        self.assertIn(b'entry: s0.Entry(title: "River walk", score: 42)', files[context.WIDGETS])
        self.assertEqual(set(files), {context.WIDGETS, context.STORAGE, context.HOST, build.ENTRY})
        self.assertNotIn(b"// ACS_", files[build.ENTRY])
        self.assertEqual(meta["pages"], {"detail": "DetailPage", "shelf": "ShelfPage"})
        self.assertEqual(meta["storage"], ["shared_preferences"])
        original["records"][0]["values"]["value"] = "City walk"
        (self.root / "lib/main.dart").write_text("uncommitted changes")
        next_files, updated = context.adapter(self.config, build.WRAPPER)
        self.assertNotEqual(meta["digest"], updated["digest"])
        self.assertIn(b"City walk", next_files[context.WIDGETS])
        self.assertNotEqual(files[context.STORAGE], next_files[context.STORAGE])

    def test_dangling_record_unknown_capability_and_non_navigation_never_run(self):
        raw = self.config["scene_context"]
        raw["pages"][0]["values"]["entry"] = {"$record": "missing"}
        raw["records"][0]["id"] = "unknown"
        accepted, modules = context.compile_context(self.config, self.plan, raw)
        self.assertEqual([p["target"] for p in accepted["pages"]], ["shelf"])
        self.assertNotIn(context.STORAGE, modules)
        self.plan.targets[1].steps[0].kind = "fill"
        self.assertEqual(context.compile_context(self.config, self.plan, raw), ({}, {}))
        self.assertFalse(context.catalog(dict(self.config, scene_mode=False)))

    def test_repair_freezes_other_targets_and_only_allows_data_changes_on_empty(self):
        old = {"scene_context": self.config["scene_context"]}
        changed = deepcopy(old)
        changed["scene_context"]["pages"][0]["values"]["entry"]["score"] = 23
        changed["scene_context"]["pages"].pop()
        available = context.catalog(self.config)
        for reason in ("visual", "demo_not_ready"):
            new = deepcopy(changed)
            context.normalize(self.config, self.plan, new, available, [], old,
                              {"target": "detail", "failure_kind": reason})
            pages = {r["target"]: r for r in new["scene_context"]["pages"]}
            self.assertIn("shelf", pages)
            self.assertEqual(pages["detail"]["values"]["entry"]["score"], 23 if reason == "demo_not_ready" else 42)

    def test_scene_only_patch_retains_gallery_preferences_and_other_verified_pages(self):
        prior = dict(reason="existing", resources=[{"name": "photo.jpg", "delivery": "gallery"}],
                     preferences=[{"key": "caption", "type": "string", "value": "Lake"}],
                     scene_context=self.config["scene_context"])
        observation = dict(target="detail", failure_kind="demo_not_ready")
        updated = deepcopy(prior["scene_context"]["pages"][0])
        updated["values"]["entry"]["score"] = 87
        raw = {"injection": {"scene_context": {"pages": [updated]}}}
        patch = planning.compose_device_repair(raw, self.plan.model_dump(), prior, {}, observation)
        self.assertEqual(patch["recipe"], self.plan.model_dump())
        data = patch["injection"]
        context.normalize(self.config, self.plan, data, context.catalog(self.config), [], prior, observation)
        self.assertEqual(data["resources"], prior["resources"])
        self.assertEqual(data["preferences"], prior["preferences"])
        self.assertEqual(data["scene_context"]["records"], prior["scene_context"]["records"])
        self.assertEqual(data["scene_context"]["pages"], [updated, prior["scene_context"]["pages"][1]])
        self.assertEqual(prior["scene_context"]["pages"][0]["values"]["entry"]["score"], 42)
        self.assertFalse(flow._same_execution(self.config, self.plan.model_dump(), prior, patch))
        for config in (dict(self.config, scene_mode=False), dict(self.config, screenshot_review={"decision": "revise"})):
            self.assertTrue(flow._same_execution(config, self.plan.model_dump(), prior, patch))

    def test_equivalent_generated_page_or_unavailable_catalog_cannot_erase_samples(self):
        prior = {"scene_context": deepcopy(self.config["scene_context"])}
        prior["scene_context"]["pages"][1]["values"] = {}
        row = deepcopy(prior["scene_context"]["pages"][1])
        row.pop("values")
        for available in (context.catalog(self.config), {}):
            proposed = {"scene_context": {"pages": [row]}}
            context.normalize(self.config, self.plan, proposed, available, [], prior,
                              {"target": row["target"], "failure_kind": "demo_not_ready"})
            self.assertEqual(proposed, prior)
            revised = {"recipe": dict(self.plan.model_dump(), summary="Reworded"),
                       "injection": dict(proposed, reason="Reworded")}
            self.assertTrue(flow._same_execution(self.config, self.plan.model_dump(), prior, revised))

    def test_partial_repair_cannot_drop_prior_records_or_break_other_scenes(self):
        old = {"scene_context": self.config["scene_context"]}
        record = old["scene_context"]["records"][0]
        for proposal in ([], [dict(record, values={"value": 999})], [dict(record, id="unknown")]):
            new = {"scene_context": {"records": proposal}}
            context.normalize(self.config, self.plan, new, context.catalog(self.config), [], old,
                              {"target": "detail", "failure_kind": "demo_not_ready"})
            self.assertEqual(new, old)

    def test_guard_in_unindexed_file_excludes_constructor_routes_only(self):
        folder = self.root / "lib/private"
        folder.mkdir()
        (folder / "auth_router.dart").write_text("final route = GoRouter(redirect: requireAccount);")
        subprocess.run(["git", "add", "--", "lib/private/auth_router.dart"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "commit", "-qm", "guard"], cwd=self.root, check=True)
        self.config.update(build.source_info(self.root))
        available = context.catalog(self.config)
        self.assertNotIn("pages", available)
        self.assertTrue(available["records"])
        self.assertNotIn("requireAccount", json.dumps(available))

    def test_proposal_cannot_override_an_explicit_item_selector(self):
        self.plan.targets[0].steps[0].anchor = "Different item"
        chosen, _ = context.compile_context(self.config, self.plan, self.config["scene_context"])
        self.assertEqual([p["target"] for p in chosen["pages"]], ["shelf"])

    def test_optional_dart_failure_restores_sources_and_rebuilds_with_original_wrapper(self):
        base = self.root / "isolated"
        executable = base / "sdk/bin/flutter"
        save(executable.parent / "cache/flutter.version.json", {"frameworkVersion": "3.29.3"})
        seen = []
        def snapshot(config, workspace, layout):
            (workspace / "lib").mkdir(parents=True)
            (workspace / "lib/main.dart").write_text(sample.APP)
        def invoke(args, **kwargs):
            workspace = kwargs["cwd"]
            seen.append(workspace)
            if len(seen) == 1:
                self.assertTrue((workspace / context.HOST).is_file())
                self.assertIn("sceneHost.dispatch", (workspace / build.ENTRY).read_text())
                kwargs["stdout"].write(b"Error: appcapture_studio_scenes.dart\n")
                return Mock(returncode=1)
            self.assertFalse(any((workspace / path).exists() for path in context.INJECTED))
            self.assertEqual((workspace / build.ENTRY).read_text(), build.WRAPPER)
            output = workspace / "build/app/outputs/flutter-apk/app-debug.apk"
            output.parent.mkdir(parents=True)
            output.write_bytes(b"apk")
            return Mock(returncode=0)
        real_run = subprocess.run
        def run(args, **kwargs):
            if str(args[0]) == str(executable):
                return invoke(args, **kwargs)
            return real_run(args, **kwargs)
        with patch.object(build, "DATA", base), patch.object(build, "flutter_path", return_value=executable), \
             patch.object(build, "snapshot", side_effect=snapshot), patch.object(build, "local_pub_environment", return_value={}), \
             patch.object(build.build_network, "configure", return_value="offline"), patch.object(build.page_size, "verify", return_value={}), \
             patch.object(build, "identify", return_value={"package": "example.smoke", "debug": True}), \
             patch.object(build.subprocess, "run", side_effect=run):
            meta = build.produce(dict(self.config, name="Demo"), base / "bundle", lambda _: None)
        self.assertNotIn("scene_context", meta)
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0], seen[1])
        self.assertEqual([p.name for p in (seen[-1] / "lib").iterdir()], ["main.dart"])
        self.assertEqual(list((base / "recovery").glob("*.json")), [])


class DeviceScenes(TestCase):
    def setUp(self):
        d = self.device = capture.Device.__new__(capture.Device)
        d.probe = d.scene_mode = True
        d.foreground = Mock()
        d.scene_context = {"pages": {"detail": "DetailPage"}}
        self.target = capture_target()
        d.wait_page = Mock()
        self.row = dict(label="Browse", owners=["FeedPage"], host=dict(view=42, anchor=17, navigator=11))
        d.flutter_labels = Mock(return_value=[self.row])
        d._probe_command = Mock(return_value=True)

    def test_lost_receipt_demands_current_page_and_matching_route_ticket(self):
        def dispatch(scene):
            self.device.flutter_labels.return_value = [dict(label="River walk", owners=["DetailPage"],
                                                            host=dict(ticket=scene["ticket"]))]
            return None
        self.device._probe_command.side_effect = dispatch
        self.assertTrue(self.device.open_scene(self.target))
        self.device._probe_command.assert_called_once()
        self.assertTrue(self.device.wait_page.call_args.kwargs["for_capture"])

    def test_incorrect_context_rolls_back_owned_route_before_fallback(self):
        d = self.device
        d.wait_page.side_effect = capture.PageWaitError(["widget:DetailPage"])
        self.assertFalse(d.open_scene(self.target))
        first, second = d._probe_command.call_args_list
        self.assertEqual(second.kwargs["scene"], dict(revert=True, ticket=first.kwargs["scene"]["ticket"]))
        d._probe_command.side_effect = [None, False]
        with self.assertRaises(capture.PageWaitError):
            d.open_scene(self.target)

    def test_no_dispatch_on_ambiguity_and_old_probe(self):
        for rows in ([], [{"label": "No instance"}], [self.row, dict(self.row, host=dict(self.row["host"], navigator=15))]):
            self.device.flutter_labels.return_value = rows
            self.assertFalse(self.device.open_scene(self.target))
        self.device._probe_command.assert_not_called()

    def test_return_to_tab_unwinds_only_observed_workstation_routes(self):
        d = self.device
        d._scene_tickets = ["outer", "inner"]
        d.flutter_labels.side_effect = [[{"host": {"ticket": key}}] for key in ["inner", "outer"]]
        d.restore_scene_root()
        self.assertEqual([c.kwargs["scene"]["ticket"] for c in d._probe_command.call_args_list], ["inner", "outer"])
        self.assertFalse(d._scene_tickets)
        d._scene_tickets = ["outer"]
        d.flutter_labels.side_effect = [[{"host": {"ticket": "other"}}]]
        d.restore_scene_root()
        self.assertEqual(d._probe_command.call_count, 2)

    def test_slow_seed_restarts_only_the_same_approved_process(self):
        d = self.device
        d.scene_context = {"storage": ["hive"]}
        d.package, d.activity = "example.books", "MainActivity"
        d.wait_for_foreground = Mock()
        d.installed_apk_matches = Mock(return_value=True)
        d.adb = Mock(side_effect=[b"77", b"pending", b"78"])
        self.assertFalse(d._recover_slow_seed("source.apk", []))
        d.adb = Mock(side_effect=[b"77", b"pending", b"77", b"", b""])
        self.assertTrue(d._recover_slow_seed("source.apk", []))
        self.assertIn("force-stop", d.adb.call_args_list[-2].args)
        d.wait_for_foreground.assert_called_once()

    def test_scoped_object_needs_an_unambiguous_live_anchor(self):
        d = self.device
        d.scene_context["scoped"] = ["detail"]
        self.target.steps = [capture.Action(kind="tap", label="Browse")]
        d.flutter_labels.return_value = [dict(self.row, x=20, y=40), dict(self.row, x=20, y=90)]
        self.assertFalse(d.open_scene(self.target))
        d._probe_command.assert_not_called()

    def test_storage_attempt_is_reported_once_and_not_used_as_proof_of_content(self):
        d = self.device
        del d.flutter_labels
        d.scene_context["storage"] = ["hive"]
        d.report_permission = Mock()
        d.probe_dir, d.package = "cache", "example.app"
        row = dict(self.row, x=0, y=0, host=dict(storage="fallback"))
        d.adb = Mock(return_value=b"cache\n" + json.dumps([row]).encode())
        for _ in range(2):
            self.assertEqual(d.flutter_labels(), [row])
        d.report_permission.assert_called_once()
        self.assertIn("未能准备", d.report_permission.call_args.args[0])

    def test_optional_seed_guard_never_marks_an_existing_device_install(self):
        d = self.device
        d.package, d.apk_sha = "example.books", "abc"
        d.adb = Mock(side_effect=[b"0", b"package:android\npackage:example.books\n", b"0", b"", b"0", b"package:android\n"])
        self.assertFalse(d._new_sandbox())
        self.assertFalse(d._new_sandbox())
        self.assertTrue(d._new_sandbox())


def capture_target():
    from studio.models import Target
    return Target(id="detail", title="Detail", ready=["widget:DetailPage"], demo_ready=["River walk"])


class EndToEnd(TestCase):
    def setUp(self):
        analyze = planning.analyze
        fixtures.ScenePipeline.setUp(self)
        self.analyze.side_effect = analyze
        self.bad.clear()
        config = json.loads(self.job["config"])
        root = Path(config["source"])
        source = sample.APP + """
class StatsPage extends StatelessWidget {
  @override Widget build(BuildContext context) => const Text('Stats');
}
class TrailsPage extends StatelessWidget {
  @override Widget build(BuildContext context) => const Text('Trails');
}
"""
        (root / "lib/main.dart").write_text(source, encoding="utf-8")
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "commit", "-qam", "replace fixture"], cwd=root, check=True)
        config.update(build.source_info(root))
        self.job.update(config=json.dumps(config))
        with flow.db() as c:
            c.execute("UPDATE jobs SET config=? WHERE id=?", (self.job["config"], self.key))
        self.enterContext(patch.object(planning, "DATA", flow.DATA))
        self.enterContext(patch.object(fusion, "channels", return_value=[
            {"key": "STYLE_ANALYZER", "ready": True, "model": "fixture", "route_fingerprint": "route"}]))
        self.enterContext(patch.object(fusion, "owner_call", side_effect=self.respond))
        self.device.step.return_value = (100, 100)
        self.device.open_scene.side_effect = lambda t: t.id != "stats"
        self.visual_problem = None
        self.corrected = False
        original = flow.produce.side_effect
        def produce(cfg, bundle, report):
            meta = original(cfg, bundle, report)
            files, info = context.adapter(cfg, build.WRAPPER)
            self.assertIn(b"River walk", files[context.WIDGETS])
            if self.visual_problem == "Detail" and b"score: 91" in files[context.WIDGETS]:
                self.corrected = True
            meta["scene_context"] = info
            save(bundle / "build_attestation.json", meta)
            return meta
        flow.produce.side_effect = produce

    def respond(self, request, **kwargs):
        content = request["messages"][-1]["content"]
        if request["operation"] == "rank_scenes":
            pages = json.loads(content[0]["text"])["pages"]
            issues = [dict(index=p["index"], kind="empty" if self.visual_problem == "Detail" else "wrong_page",
                           severity="reject", reason="fixture") for p in pages
                      if p["title"] == self.visual_problem and not self.corrected]
            return {"result": {"order": [p["index"] for p in pages], "issues": issues}}
        self.assertEqual(request["operation"], "analyze")
        if self.visual_problem and isinstance(content, list):
            prior = json.loads(request["messages"][-2]["content"])
            if self.visual_problem == "Detail":
                injection = prior["injection"]
                page = next(p for p in injection["scene_context"]["pages"] if p["target"] == "detail")
                page["values"]["entry"]["score"] = 91
                return {"result": {"recipe_patch": {}, "injection": injection}}
            steps = prior["recipe"]["targets"][-1]["steps"]
            steps[-1]["label"] = "Stats"
            return {"result": {"recipe_patch": {"targets": [dict(id="trails", steps=steps)]}}}
        contents = [m["content"] for m in request["messages"] if isinstance(m.get("content"), str)]
        payload = next(json.loads(s) for s in contents if s.startswith("{") and '"scene_catalog"' in s)
        entries = {row["page"]: row for row in payload["scene_catalog"]["pages"]}
        self.assertIn("DetailPage", entries)
        rows = []
        before = ["widget:FeedPage"]
        for name in ["Feed", "Detail", "Stats", "Trails"]:
            ready = ["widget:" + name + "Page"]
            steps = [] if name == "Feed" else [dict(kind="tap", label=name, before=before, expect=ready)]
            rows.append(dict(id=name.lower(), title=name, ready=ready, steps=steps, evidence="lib/main.dart"))
            before = ready
        return {"result": {"recipe": dict(targets=rows, entry_ready=["widget:FeedPage"]),
                           "profile": {"positioning": "Outdoor walks"},
                           "injection": {"reason": "Show a walk", "preferences": [], "resources": [],
                                         "scene_context": {"pages": [dict(id=entries["DetailPage"]["id"], target="detail",
                                                                         values=dict(entry=dict(title="River walk", score=42)))]}}}}

    def test_plan_real_capture_path_fallback_retake_and_selected_archive(self):
        flow.process(self.job)
        detail = server.job_detail(self.key)
        self.assertEqual(detail["state"], "review")
        self.assertEqual([s.get("scene_path") for s in detail["shots"]], [None, "direct", "fallback", "direct"])
        self.assertEqual(self.device.step.call_count, 1)
        self.device.reset_mock()
        flow.requeue(self.key, "retake:trails", "fixture")
        flow.process(flow._claim_next())
        self.device.open_scene.assert_called_once()
        self.device.step.assert_not_called()
        self.device.photograph.assert_called_once()
        detail = server.job_detail(self.key)
        flow.deliver(self.key, detail["recommended"])
        self.assertEqual(len(flow._eligible_shots(flow.get(self.key), archived=True)), 4)

    def test_device_empty_scene_repair_survives_build_interruption_and_replays_changed_data(self):
        initial = flow._prepare(self.job)
        original_meta = initial[2]["scene_context"]["digest"]
        old_contract = initial[0]["execution_contract"]
        snapshot = self.device.photograph.side_effect

        def fail_detail(target, folder, **kwargs):
            if target.id == "detail":
                raise capture.DemoNotReady(target, capture.PageWaitError(["River walk"], screen_labels=["Detail"]))
            return snapshot(target, folder, **kwargs)

        self.device.adb.return_value = b""
        self.device.photograph.side_effect = fail_detail
        self.assertIs(flow._capture_attempt(self.job, *initial), True)
        self.device.photograph.side_effect = snapshot
        marker = self.base / "device-feedback.json"
        feedback = read(marker)
        self.assertEqual(feedback["observation"]["failure_kind"], "demo_not_ready")
        old = feedback["execution_injection"]
        page = deepcopy(next(p for p in old["scene_context"]["pages"] if p["target"] == "detail"))
        page["values"]["entry"]["score"] = 91
        with patch.object(fusion, "owner_call", return_value={"result": {
                "injection": {"scene_context": {"pages": [page]}}}}) as call, \
                patch.object(flow, "produce", side_effect=OSError("interrupted build")):
            with self.assertRaisesRegex(OSError, "interrupted build"):
                flow._prepare(flow.get(self.key))
            self.assertEqual(call.call_count, 1)
        revised = read(self.base / "analysis.json")
        self.assertEqual(read(marker)["applied_fingerprint"], revised["fingerprint"])
        self.assertEqual(read(marker)["completed_rounds"], 0)
        self.assertEqual(revised["recipe"], feedback["execution_recipe"])
        self.assertNotIn("detail", revised.get("scene_bypass", []))
        self.assertTrue(flow.archived_candidates(self.base))
        self.device.photograph.reset_mock()
        self.analyze.reset_mock()
        flow.process(flow.get(self.key))
        self.analyze.assert_not_called()
        self.assertEqual(read(marker)["completed_rounds"], 1)
        job = flow.get(self.key)
        config = json.loads(job["config"])
        _, meta, actual = flow._check_contract(config, self.base / "bundle")
        self.assertNotEqual(meta["scene_context"]["digest"], original_meta)
        self.assertNotEqual(config["execution_contract"]["injection_sha256"], old_contract["injection_sha256"])
        self.assertEqual(actual["scene_context"], config["scene_context"])
        self.assertEqual(actual["scene_context"]["pages"][0], page)
        self.assertEqual(self.device.photograph.call_count, 4)
        self.assertEqual(job["state"], "review")

    def _visual_trial(self, title):
        from PIL import Image, ImageDraw
        from studio.common import sha
        self.visual_problem = title
        original = self.device.photograph.side_effect
        def photograph(target, folder, **kwargs):
            shot = original(target, folder, **kwargs)
            if title == "Trails" and target.title == title and self.device.step.call_count >= 2:
                # The revised label must actually be exercised on this scene.
                self.corrected = self.device.step.call_args.args[0].label == "Stats" and not any(
                    call.args[0].id == "trails" for call in self.device.open_scene.call_args_list[-1:])
            if self.corrected and target.title == title:
                path = folder / shot["file"]
                with Image.open(path) as img:
                    image = img.convert("RGB")
                ImageDraw.Draw(image).text((40, 120), "New content", fill="blue")
                image.save(path)
                shot["sha256"] = sha(path)
            return shot
        self.device.photograph.side_effect = photograph
        flow.process(self.job)
        report = read(self.base / "visual-review.json")
        self.assertTrue(self.corrected, report)
        self.assertEqual(report["history"][-1]["outcome"], "accepted", report)
        detail = server.job_detail(self.key)
        self.assertEqual(len(detail["recommended"]), 4)
        flow.deliver(self.key, detail["recommended"])
        return read(self.base / "analysis.json")

    def test_visual_empty_scene_rebuilds_typed_parameters_and_rechecks_delivery(self):
        revised = self._visual_trial("Detail")
        page = next(p for p in revised["injection"]["scene_context"]["pages"] if p["target"] == "detail")
        self.assertEqual(page["values"]["entry"]["score"], 91)

    def test_visual_reroute_exercises_revised_steps_even_if_constructor_still_binds(self):
        revised = self._visual_trial("Trails")
        self.assertEqual(revised["scene_bypass"], ["trails"])
