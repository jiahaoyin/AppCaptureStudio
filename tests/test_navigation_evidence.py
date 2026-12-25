import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from studio.analysis_evidence import startup_controls
from studio.models import Action, Recipe
from studio.planning import (
    RouteContinuityError, TabCoverageError, bind_source_routes, navigation_evidence, validate_action_contract,
    navigation_tab_labels, normalize_duplicate_demo_markers, normalize_keyboard_transitions, normalize_root_tab_returns, normalize_tab_target_budget, validate_plan, validate_repair_prefix,
    validate_repair_progress, validate_startup_controls, validate_tab_coverage,
)
from studio.source_patches import capture_source_patch, repair_obsolete_page_markers, startup_wrapper


class NavigationEvidenceTests(unittest.TestCase):
    def test_lorin_profile_uses_static_entrances_instead_of_legacy_nickname(self):
        page = "widget:lorpersonahubqvxtnscene"
        plan = Recipe(targets=[
            {"id": f"other-{i}", "title": "Other", "ready": "You"} for i in range(3)
        ] + [{"id": "me", "title": "Me", "evidence": "lib/lorinscene/lorpersonahubqvxtnscene.dart",
              "ready": [page, "You"], "steps": [{"kind": "tap", "label": "Me", "expect": ["You", page]}]}])
        original = plan.model_copy(deep=True)
        self.assertFalse(repair_obsolete_page_markers({"commit": "another"}, plan))
        self.assertEqual(plan, original)
        self.assertTrue(repair_obsolete_page_markers({"commit": "71e88a7dc75b22be744129747776fbcf648829d1"}, plan))
        self.assertEqual(plan.targets[:3], original.targets[:3])
        self.assertEqual(plan.targets[-1].ready_labels, (page, "My Setups", "Favorites"))
        self.assertEqual(plan.targets[-1].steps[0].expect, list(plan.targets[-1].ready_labels))

    def test_root_compose_button_binds_to_stack_and_rewrites_only_root_return(self):
        shell = """
        class Shell extends State<AppShell> {
          final pages = [FeedPage(), ComposePage(), ProfilePage()];
          Widget build(BuildContext context) => Scaffold(
            body: IndexedStack(index: selected, children: pages),
            bottomNavigationBar: bottomBar(),
          );
          Widget bottomBar() {
            return Row(children: [
              tab(0, FontAwesomeIcons.image, 'Feed'), plus(), tab(2, FontAwesomeIcons.user, 'Me'),
            ]);
          }
          Widget tab(int index, IconData icon, String label) {
            return GestureDetector(onTap: () { setState(() { selected = index; }); },
              child: Column(children: [FaIcon(icon), Text(label)]));
          }
          Widget plus() {
            return GestureDetector(onTap: () { setState(() { selected = 1; }); },
              child: const FaIcon(FontAwesomeIcons.plus));
          }
        }
        """
        navigation = navigation_evidence(shell, [])
        self.assertEqual([(tab["page"], tab["index"], tab["root_stack"]) for tab in navigation["main_tabs"]],
                         [("FeedPage", 0, True), ("ComposePage", 1, True), ("ProfilePage", 2, True)])
        self.assertNotIn("main_tabs", navigation_evidence(
            shell.replace("setState(() { selected = 1; });", "Navigator.push(context, route);"), []))
        paths = {name: f"lib/{name.lower()}.dart" for name in ("FeedPage", "DetailPage", "ComposePage", "ProfilePage")}
        proof = {"navigation_evidence": {"lib/shell.dart": navigation, **{
            path: {"widgets": [name]} for name, path in paths.items()
        }}, "screens": {paths["ComposePage"]: ["Share", "Add More"]}}
        plan = Recipe(targets=[
            {"id": "feed", "title": "Feed", "evidence": paths["FeedPage"], "ready": "widget:FeedPage"},
            {"id": "detail", "title": "Detail", "evidence": paths["DetailPage"], "ready": "widget:DetailPage"},
            {"id": "compose", "title": "Compose", "evidence": paths["ComposePage"], "ready": ["Share", "Add More"],
             "steps": [{"kind": "back", "before": "widget:DetailPage", "expect": "widget:FeedPage"},
                       {"kind": "tap", "label": "icon:add", "expect": "widget:ComposePage"}]},
            {"id": "me", "title": "Me", "evidence": paths["ProfilePage"], "ready": ["widget:ProfilePage", "You"],
             "steps": [{"kind": "back", "before": ["Share", "Add More"], "expect": "widget:FeedPage"},
                       {"kind": "tap", "label": "Me", "before": "widget:FeedPage", "expect": "You"}]},
        ])
        original = plan.model_copy(deep=True)
        normalize_root_tab_returns(plan, proof, verified_prefix=["me"])
        self.assertEqual(plan, original)
        proof["navigation_evidence"][paths["ComposePage"]]["handles_back"] = True
        normalize_root_tab_returns(plan, proof)
        self.assertEqual(plan, original)
        del proof["navigation_evidence"][paths["ComposePage"]]["handles_back"]
        normalize_root_tab_returns(plan, proof)
        self.assertEqual(plan.targets[:3], original.targets[:3])
        self.assertEqual(len(plan.targets[3].steps), 1)
        tap = plan.targets[3].steps[0]
        self.assertEqual((tap.kind, tap.label, tap.anchor), ("tap", "Me", "Me"))
        self.assertEqual(tap.before, ["Share", "Add More", "widget:ComposePage"])
        self.assertEqual(tap.expect, ["You", "widget:ProfilePage"])
        bind_source_routes(plan, proof["navigation_evidence"])
        self.assertTrue(plan.targets[2].steps[1].source_ref.startswith("source:lib/shell.dart:"))
        self.assertIsNone(plan.targets[2].steps[1].match_index)

    def test_tab_destination_is_corrected_from_paired_pages_and_labels(self):
        body = "body: IndexedStack(index: active, children: pages)"
        pages = "final pages = const [HomePage(), GalleryPage(), LogsPage(), ProfilePage()];"
        generated = f"""
        {pages}
        final items = [TabData('Start', Icons.home), TabData('Gallery', Icons.image),
                       TabData('Logs', Icons.history), TabData('Account', Icons.person)];
        Widget build(BuildContext context) => Scaffold({body}, bottomNavigationBar: tabBar());
        Widget tabBar() {{
          return Row(children: List.generate(items.length, (index) {{
            final item = items[index];
            return GestureDetector(onTap: () => setState(() => active = index),
                                   child: Text(item.caption));
          }}));
        }}
        class TabData {{
          const TabData(this.caption, this.icon);
        }}
        """
        standard = f"""
        {pages}
        Widget build(BuildContext context) => Scaffold({body}, bottomNavigationBar: BottomNavigationBar(
          currentIndex: active, onTap: (index) => setState(() => active = index),
          items: [
            BottomNavigationBarItem(icon: Icon(Icons.home), label: 'Start'),
            BottomNavigationBarItem(icon: Icon(Icons.image), label: 'Gallery'),
            BottomNavigationBarItem(icon: Icon(Icons.history), label: 'Logs'),
            BottomNavigationBarItem(icon: Icon(Icons.person), label: 'Account'),
          ],
        ));
        """
        raw = {"profile": {"positioning": "Demo"}, "injection": {},
               "recipe": {"targets": [
                   {"id": "home", "title": "Home", "evidence": "lib/home.dart", "ready": ["Home screen", "New entry"]},
                   {"id": "logs", "title": "Logs", "evidence": "lib/log.dart", "ready": ["Logs"],
                    "steps": [{"kind": "tap", "label": "Logs", "before": ["Home screen"], "expect": ["Logs"]}]},
                   {"id": "account", "title": "Account", "evidence": "lib/profile.dart", "ready": ["Account"],
                    "steps": [{"kind": "tap", "label": "Account", "before": ["Logs"], "expect": ["Account"]}]},
                   {"id": "editor", "title": "Editor", "evidence": "lib/editor.dart", "ready": ["Draft"],
                    "steps": [
                        {"kind": "tap", "label": "Gallery", "before": ["Account"], "expect": ["Home screen", "New entry"]},
                        {"kind": "tap", "label": "New entry", "before": ["Home screen", "New entry"], "expect": ["Draft"]},
                    ]},
               ]}}
        for shell in (generated, standard):
            with self.subTest(shell=shell):
                nav = {"lib/shell.dart": navigation_evidence(shell, []),
                       "lib/home.dart": {"widgets": ["HomePage"]},
                       "lib/log.dart": {"widgets": ["LogsPage"]},
                       "lib/gallery.dart": {"widgets": ["GalleryPage"]},
                       "lib/profile.dart": {"widgets": ["ProfilePage"]}}
                self.assertEqual([(tab["label"], tab["page"]) for tab in nav["lib/shell.dart"]["main_tabs"]],
                                 [("Start", "HomePage"), ("Gallery", "GalleryPage"),
                                  ("Logs", "LogsPage"), ("Account", "ProfilePage")])
                screens = {"lib/home.dart": ["Home screen", "New entry"], "lib/log.dart": ["Logs"],
                           "lib/gallery.dart": ["Gallery view"], "lib/profile.dart": ["Account"],
                           "lib/editor.dart": ["Draft"]}
                proof = {"screens": screens, "navigation_evidence": nav, "assets": [], "preference_keys": []}
                warnings = []
                recipe, _, _ = validate_plan(raw, proof, "none", strict_source=True, warnings=warnings)
                self.assertEqual(recipe.targets[-1].steps[0].label, "Start")
                self.assertEqual(raw["recipe"]["targets"][-1]["steps"][0]["label"], "Gallery")
                self.assertTrue(any(note["rule"] == "tab_destination" for note in warnings))

                with_selector = deepcopy(raw)
                with_selector["recipe"]["targets"][-1]["steps"][0]["stable_ref"] = "key:existing-control"
                recipe, _, _ = validate_plan(with_selector, proof, "none", strict_source=True)
                self.assertEqual(recipe.targets[-1].steps[0].label, "Gallery")
                self.assertEqual(recipe.targets[-1].steps[0].stable_ref, "key:existing-control")

                screens["lib/gallery.dart"] = ["Home screen", "New entry"]
                recipe, _, _ = validate_plan(raw, proof, "none", strict_source=True)
                self.assertEqual(recipe.targets[-1].steps[0].label, "Gallery")
        for uncertain in (generated.replace("active = index", "active = index + 1"),
                          generated.replace("Text(item.caption)", "Text(item.subtitle)")):
            self.assertNotIn("main_tabs", navigation_evidence(uncertain, []))

    def test_row_helper_indexed_stack_exposes_four_custom_tabs(self):
        source = """
        class Shell extends State<Shell> {
          int selected = 0;
          late final List<Widget> pages = [FeedPage(), StudioPage(), ComposePage(), ProfilePage()];
          Widget build(BuildContext context) => Scaffold(
            body: IndexedStack(index: selected, children: pages),
            bottomNavigationBar: Row(children: [
              _buildTab(0, FontAwesomeIcons.images),
              _buildTab(1, FontAwesomeIcons.ribbon),
              _buildTab(2, FontAwesomeIcons.plus),
              _buildTab(3, FontAwesomeIcons.solidUser),
            ]),
          );
          Widget _buildTab(int index, IconData icon) {
            return GestureDetector(onTap: () => setState(() => selected = index), child: FaIcon(icon));
          }
        }
        """
        nav = navigation_evidence(source, [])
        self.assertEqual([tab["page"] for tab in nav["main_tabs"]],
                         ["FeedPage", "StudioPage", "ComposePage", "ProfilePage"])
        self.assertEqual([(tab["line"], tab["index"]) for tab in nav["main_tabs"]],
                         [(15, 0), (15, 1), (15, 2), (15, 3)])

    def test_custom_tabs_bind_source_and_fixed_index(self):
        nav = {"lib/shell.dart": {"main_tabs": [
            {"page": page, "index": index, "line": 99, "column": 12, "bar": "_buildTab"}
            for index, page in enumerate(("FeedPage", "StudioPage", "ComposePage", "ProfilePage"))
        ]}}
        recipe = Recipe(targets=[
            {"id": "feed", "title": "Feed", "ready": ["widget:FeedPage"]},
            {"id": "studio", "title": "Studio", "ready": ["widget:StudioPage"],
             "steps": [{"kind": "tap", "label": "Studio", "expect": ["widget:StudioPage"]}]},
            {"id": "compose", "title": "Compose", "ready": ["widget:ComposePage"],
             "steps": [{"kind": "tap", "label": "Compose", "expect": ["widget:ComposePage"]}]},
            {"id": "profile", "title": "Profile", "ready": ["widget:ProfilePage"],
             "steps": [{"kind": "tap", "label": "Profile", "expect": ["widget:ProfilePage"]}]},
        ])
        bind_source_routes(recipe, nav)
        self.assertEqual(recipe.targets[1].steps[0].model_dump()["match_index"], 2)
        self.assertEqual(recipe.targets[3].steps[0].model_dump()["source_ref"], "source:lib/shell.dart:99:12")

    def test_labeled_shared_builder_binds_tab_even_with_a_separate_button_in_the_row(self):
        source = """
        class Shell extends State<Shell> {
          int selected = 0;
          Widget build(BuildContext context) => Scaffold(
            body: IndexedStack(index: selected, children: [FeedPage(), StudioPage(), ProfilePage()]),
            bottomNavigationBar: Row(children: [
              _buildTab(0, FontAwesomeIcons.images, 'Feed'),
              _buildTab(1, FontAwesomeIcons.wind, 'Studio'),
              GestureDetector(onTap: compose, child: Text('Publish')),
              _buildTab(2, FontAwesomeIcons.solidUser, 'Me'),
            ]),
          );
          Widget _buildTab(int index, IconData icon, String label) {
            return GestureDetector(onTap: () => setState(() => selected = index),
              child: Column(children: [FaIcon(icon), Text(label)]));
          }
        }
        """
        proof = navigation_evidence(source, [])
        nav = {"lib/shell.dart": proof}
        self.assertEqual(navigation_tab_labels(nav), {"FeedPage": "Feed", "StudioPage": "Studio", "ProfilePage": "Me"})
        self.assertEqual(navigation_tab_labels(dict(nav, **{"lib/another_shell.dart": proof})), {})
        recipe = Recipe(targets=[
            {"id": "feed", "title": "Feed", "ready": "Feed"},
            {"id": "studio", "title": "Studio", "ready": "Studio",
             "steps": [{"kind": "tap", "label": "icon:wind", "expect": ["widget:StudioPage"]}]},
            {"id": "publish", "title": "Publish", "ready": "Publish",
             "steps": [{"kind": "tap", "label": "Publish", "expect": ["widget:ComposePage"]}]},
            {"id": "me", "title": "Me", "ready": "Me",
             "steps": [{"kind": "tap", "label": "Me", "expect": ["widget:ProfilePage"]}]},
        ])
        bind_source_routes(recipe, nav)
        studio, publish, me = [item.steps[0] for item in recipe.targets[1:]]
        self.assertEqual((studio.label, studio.anchor), ("Studio", "Studio"))
        self.assertEqual((me.label, me.anchor), ("Me", "Me"))
        self.assertEqual(studio.source_ref, "source:lib/shell.dart:14:20")
        self.assertEqual(me.source_ref, studio.source_ref)
        self.assertIsNone(me.match_index)
        self.assertEqual(publish.label, "Publish")
        self.assertIsNone(publish.anchor)

    def test_four_main_tabs_drop_a_duplicate_state_and_keep_short_route(self):
        pages = ["FeedPage", "StudioPage", "ComposePage", "ProfilePage"]
        navigation = {"lib/shell.dart": {"main_tabs": [
            {"page": page, "index": i, "line": 10, "column": 3} for i, page in enumerate(pages)
        ]}}
        navigation.update({f"lib/{page.lower()}.dart": {"widgets": [page]} for page in pages})
        recipe = Recipe(targets=[
            {"id": "feed", "title": "Feed", "evidence": "lib/feedpage.dart", "ready": ["widget:FeedPage"]},
            {"id": "studio", "title": "Studio", "evidence": "lib/studiopage.dart", "ready": ["widget:StudioPage"]},
            {"id": "compose-empty", "title": "Compose", "evidence": "lib/composepage.dart",
             "ready": ["widget:ComposePage"], "steps": [{"kind": "tap", "label": "Open", "expect": ["Compose"]}]},
            {"id": "compose-filled", "title": "Compose filled", "evidence": "lib/composepage.dart",
             "ready": ["widget:ComposePage"], "steps":[
                 {"kind": "fill", "label": "Title", "value": "A"},
                 {"kind": "tap", "label": "Save", "expect": ["Compose"]},
             ]},
            {"id": "profile", "title": "Profile", "evidence": "lib/profilepage.dart", "ready": ["widget:ProfilePage"]},
        ])
        warnings = []
        self.assertTrue(normalize_tab_target_budget(recipe, {"navigation_evidence": navigation}, warnings=warnings))
        self.assertEqual([target.id for target in recipe.targets], ["feed", "studio", "compose-empty", "profile"])
        self.assertEqual(warnings[0]["dropped_targets"], ["compose-filled"])

    def test_named_tabs_with_placeholder_and_standalone_font_awesome_publish(self):
        source = """
        class Shell extends State<Shell> {
          int selected = 0;
          final pages = [FeedPage(), DarkPage(), const SizedBox(), ProfilePage()];
          Widget build(BuildContext context) => Scaffold(
            body: IndexedStack(index: selected, children: pages),
            bottomNavigationBar: Row(children: [
              buildTab(index: 0, icon: FontAwesomeIcons.images, label: 'Feed'),
              buildTab(index: 1, icon: FontAwesomeIcons.moon, label: 'Darkroom'),
              publish(),
              buildTab(label: 'Me', index: 3, icon: FontAwesomeIcons.user),
            ]),
          );
          Widget buildTab({required int index, required IconData icon, required String label}) {
            return GestureDetector(onTap: () => setState(() => selected = index),
              child: Column(children: [FaIcon(icon), Text(label)]));
          }
          Widget publish() {
            return GestureDetector(
              onTap: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => ComposePage())),
              child: Column(children: [const FaIcon(FontAwesomeIcons.plus)]));
          }
        }
        """
        nav = {"lib/shell.dart": navigation_evidence(source, [])}
        self.assertEqual(navigation_tab_labels(nav), {"FeedPage": "Feed", "DarkPage": "Darkroom", "ProfilePage": "Me"})
        recipe = Recipe(targets=[
            {"id": "feed", "title": "Feed", "ready": ["widget:FeedPage", "Sample work"], "demo_ready": ["Sample work"]},
            {"id": "dark", "title": "Dark", "ready": ["widget:DarkPage"], "steps": [
                {"kind": "tap", "label": "Darkroom", "before": ["widget:FeedPage", "Sample work"],
                 "expect": ["widget:DarkPage"]}]},
            {"id": "compose", "title": "Compose", "ready": ["widget:ComposePage"], "steps": [
                {"kind": "tap", "label": "icon:add", "expect": ["widget:ComposePage"]}]},
            {"id": "me", "title": "Me", "ready": ["widget:ProfilePage"], "steps": [
                {"kind": "tap", "label": "icon:add", "expect": ["widget:ProfilePage"]}]},
        ])
        normalize_duplicate_demo_markers(recipe, navigation=nav)
        self.assertEqual(recipe.targets[1].steps[0].before, ["widget:FeedPage"])
        ambiguous = recipe.model_copy(deep=True)
        bind_source_routes(ambiguous, dict(nav, **{"lib/other.dart": nav["lib/shell.dart"]}))
        self.assertIsNone(ambiguous.targets[2].steps[0].source_ref)
        material = {"widget": "IconButton", "onPressed": "open", "source_icon": "icon:add",
                    "opens": ["ComposePage"], "line": 10, "column": 2}
        competing = recipe.model_copy(deep=True)
        bind_source_routes(competing, dict(nav, **{"lib/other.dart": {"controls": [material]}}))
        self.assertIsNone(competing.targets[2].steps[0].source_ref)
        bind_source_routes(recipe, nav)
        self.assertIsNone(recipe.targets[1].steps[0].source_ref)
        self.assertEqual(recipe.targets[2].steps[0].label, "+")
        self.assertEqual(recipe.targets[2].steps[0].source_ref, "source:lib/shell.dart:19:20")
        self.assertIsNone(recipe.targets[3].steps[0].source_ref)

    def test_fill_followed_by_tap_gets_keyboard_guard(self):
        recipe = Recipe(targets=[
            {"id": "home", "title": "Home", "ready": ["Home"], "steps": [
                {"kind": "fill", "label": "Tag", "value": "Velvet"},
                {"kind": "tap", "label": "Create", "expect": ["Done"]},
            ]},
            {"id": "two", "title": "Two", "ready": ["Two"]},
            {"id": "three", "title": "Three", "ready": ["Three"]},
            {"id": "four", "title": "Four", "ready": ["Four"]},
        ])
        self.assertTrue(normalize_keyboard_transitions(recipe))
        self.assertEqual([action.kind for action in recipe.targets[0].steps], ["fill", "hide_keyboard", "tap"])

    def test_duplicate_dynamic_demo_marker_becomes_soft_readiness(self):
        recipe = Recipe(entry_ready=["Kirva", "Evening Shawl on the Terrace"], targets=[
            {"id": "feed", "title": "Feed", "ready": ["Kirva", "Evening Shawl on the Terrace"],
             "demo_ready": ["Evening Shawl on the Terrace"]},
            {"id": "two", "title": "Two", "ready": ["Two"]},
            {"id": "three", "title": "Three", "ready": ["Three"]},
            {"id": "four", "title": "Four", "ready": ["Four"]},
        ])
        warnings = []
        self.assertTrue(normalize_duplicate_demo_markers(recipe, warnings=warnings))
        self.assertEqual(recipe.entry_ready, ["Kirva"])
        self.assertEqual(recipe.targets[0].ready, ["Kirva"])
        self.assertEqual(recipe.targets[0].demo_ready, [])
        self.assertEqual(warnings[0]["rule"], "dynamic_demo_marker")

    def test_dot_navigation_bloc_routes_require_distinct_main_tabs(self):
        shell = """
        const List<Widget> pages = <Widget>[feed_page(), prep_page(), plans_page(), profile_page()];
        final body = IndexedStack(index: state.selected_tab_index, children: pages);
        final bar = DotNavigationBar(
          currentIndex: state.selected_tab_index,
          onTap: (int index) => context.read<HubCubit>().select_tab(index),
          items: <DotNavigationBarItem>[
            item(icon: Icons.home_outlined), item(icon: Icons.schedule_outlined),
            item(icon: Icons.collections_bookmark_outlined), item(icon: Icons.person_outline_rounded),
          ],
        );
        """
        nav = navigation_evidence(shell, [])
        pages = ["feed_page", "prep_page", "plans_page", "profile_page"]
        self.assertEqual([tab["page"] for tab in nav["main_tabs"]], pages)
        self.assertTrue(all(tab["runtime_icon"] for tab in nav["main_tabs"]))
        proof = {"navigation_evidence": {"lib/shell.dart": nav}}
        recipe = Recipe(targets=[{"id": page.replace("_", "-"), "title": page, "ready": ["widget:" + page]}
                                 for page in pages])
        validate_tab_coverage(recipe, proof)
        recipe.targets[-1].ready = ["Detail"]
        with self.assertRaisesRegex(TabCoverageError, "profile_page"):
            validate_tab_coverage(recipe, proof)

    def test_tab_coverage_resolves_root_pages_among_local_child_widgets(self):
        pages = ["FeedPage", "PrepPage", "PlansPage", "ProfilePage"]
        navigation = {"lib/shell.dart": {"main_tabs": [
            {"page": page, "bar": "DotNavigationBar", "runtime_icon": f"icon:tab{i}"}
            for i, page in enumerate(pages)
        ]}}
        navigation.update({f"lib/page{i}.dart": {"widgets": [page, f"_{page}Tile"]}
                           for i, page in enumerate(pages)})
        proof = {"navigation_evidence": navigation}
        recipe = Recipe(targets=[
            {"id": f"page-{i}", "title": page, "evidence": f"lib/page{i}.dart", "ready": [page, "Content"]}
            for i, page in enumerate(pages)
        ])
        previous = recipe.model_dump()
        validate_tab_coverage(recipe, proof, verified_prefix=["page-0"])
        self.assertEqual(recipe.targets[0].model_dump(), previous["targets"][0])
        for target, page in zip(recipe.targets[1:], pages[1:]):
            self.assertEqual(target.ready, [page, "Content", "widget:" + page])
        validate_repair_prefix(recipe, {}, previous, {}, ["page-0"])
        normalized = recipe.model_dump()
        validate_tab_coverage(recipe, proof, verified_prefix=["page-0"])
        self.assertEqual(recipe.model_dump(), normalized)
        Recipe.model_validate(recipe.model_dump())

        recipe.targets[0].ready = [f"Content {i}" for i in range(8)]
        validate_tab_coverage(recipe, proof)
        self.assertEqual(len(recipe.targets[0].ready), 8)
        Recipe.model_validate(recipe.model_dump())

        recipe.targets[2].ready = ["widget:_PlansPageTile"]
        with self.assertRaises(TabCoverageError) as failed:
            validate_tab_coverage(recipe, proof)
        self.assertEqual(failed.exception.diagnostics["missing_pages"], ["PlansPage"])
        details = failed.exception.diagnostics["targets"][2]
        self.assertEqual(details["target"], "page-2")
        self.assertEqual(details["main_pages_in_file"], ["PlansPage"])
        self.assertEqual(details["ready"], ["widget:_PlansPageTile"])

    def test_tab_coverage_requires_explicit_page_when_one_file_has_multiple_main_tabs(self):
        pages = ["FeedPage", "PrepPage", "PlansPage", "ProfilePage"]
        proof = {"navigation_evidence": {"lib/pages.dart": {
            "widgets": [*pages, "_Tile"], "main_tabs": [
                {"page": page, "bar": "DotNavigationBar", "runtime_icon": f"icon:tab{i}"}
                for i, page in enumerate(pages)
            ],
        }}}
        recipe = Recipe(targets=[
            {"id": f"page-{i}", "title": page, "evidence": "lib/pages.dart", "ready": [page]}
            for i, page in enumerate(pages)
        ])
        with self.assertRaises(TabCoverageError) as failed:
            validate_tab_coverage(recipe, proof)
        self.assertEqual(failed.exception.diagnostics["missing_pages"], sorted(pages))
        for target, page in zip(recipe.targets, pages):
            target.ready = [page, "widget:" + page]
        validate_tab_coverage(recipe, proof)

    def test_startup_accepts_optional_actions_and_incomplete_static_assertions(self):
        targets = [{"id": f"page-{i}", "title": f"Page {i}"} for i in range(4)]
        recipe = Recipe(entry_ready=["Home"], startup_steps=[
            {"kind": "tap_if_present", "label": "Agree", "before": ["Terms"], "expect": ["Home"]},
            {"kind": "hide_keyboard"}, {"kind": "tap", "label": "Continue"},
        ], targets=targets)
        self.assertEqual(len(recipe.startup_steps), 3)

    def test_replacing_a_picture_requires_updating_the_following_route(self):
        old = Recipe.model_validate({"entry_ready": ["Home"], "targets": [
            {"id": "home", "title": "Home", "ready": ["Home"]},
            {"id": "chat", "title": "Chat", "ready": ["Chat"], "steps": [
                {"kind": "tap", "label": "Open chat", "before": ["Home"], "expect": ["Chat"]},
            ]},
            {"id": "compose", "title": "Compose", "ready": ["Composer"], "steps": [
                {"kind": "tap", "label": "Reply", "before": ["Chat"], "expect": ["Composer"]},
            ]},
            {"id": "profile", "title": "Profile", "ready": ["Profile"], "steps": [
                {"kind": "tap", "label": "Profile", "before": ["Composer"], "expect": ["Profile"]},
            ]},
        ]})
        new = old.model_copy(deep=True)
        new.targets[1] = type(new.targets[1]).model_validate({
            "id": "history", "title": "History", "ready": ["History"], "steps": [
                {"kind": "tap", "label": "Open history", "before": ["Home"], "expect": ["History"]},
            ],
        })
        with self.assertRaisesRegex(RouteContinuityError, "History.*Compose.*衔接不成立"):
            validate_action_contract(new, previous_recipe=old)
        new.targets[2].steps.insert(0, Action(kind="tap", label="Open recent chat", before=["History"], expect=["Chat"]))
        validate_action_contract(new, previous_recipe=old)

    def test_startup_evidence_links_caption_to_gesture_release_and_route(self):
        source = """
        class ConsentPage extends StatelessWidget {
          final help = 'SAVE & ARCHIVE';
          Widget build(BuildContext context) => GestureDetector(
            onTapUp: agreed ? (_) { confirm(context); } : null,
            child: AnimatedScale(child: Row(children: [Text('ENTER THE LAB'), Icon(Icons.arrow_forward)])),
          );
          void confirm(BuildContext context) {
            Navigator.of(context).pushReplacement(MaterialPageRoute(builder: (_) => HomePage()));
          }
        }
        """
        path = "lib/consent_page.dart"
        nav = navigation_evidence(source, ["SAVE & ARCHIVE", "ENTER THE LAB"])
        controls = startup_controls({"navigation_evidence": {path: nav}})
        self.assertEqual([(control["label"], control["opens"]) for control in controls],
                         [("ENTER THE LAB", ["HomePage"])])
        self.assertIn(f"evidence/source/{path}.md#L4", controls[0]["reference"])
        recipe = Recipe(entry_ready=["Home"], startup_steps=[
            {"kind": "tap", "label": "SAVE & ARCHIVE", "before": ["Lab Entry Protocol"], "expect": ["Home"]},
        ], targets=[{"id": f"page-{i}", "title": f"Page {i}"} for i in range(4)])
        proof = {"navigation_evidence": {path: nav}}
        with self.assertRaisesRegex(ValueError, "ENTER THE LAB"):
            validate_startup_controls(recipe, proof)
        recipe.startup_steps[0].label = "ENTER THE LAB"
        recipe.startup_steps[0].before = ["Lab Entry Protocol", "checkbox:checked"]
        with self.assertRaisesRegex(ValueError, "未发现 Flutter Checkbox"):
            validate_startup_controls(recipe, proof)
        recipe.startup_steps[0].before = ["Lab Entry Protocol", "enabled:ENTER THE LAB"]
        with self.assertRaisesRegex(ValueError, "自绘触摸入口"):
            validate_startup_controls(recipe, proof)
        recipe.startup_steps[0].before = ["Lab Entry Protocol", "ENTER THE LAB"]
        validate_startup_controls(recipe, proof)

    def test_same_page_startup_consent_uses_the_real_toggle_and_enabled_source_marker(self):
        source = """
        class ConsentPage extends StatelessWidget {
          Widget build(BuildContext context) => Column(children: [
            GestureDetector(onTap: toggle, child: const CustomCheck()),
            Text('This text explains the terms'),
            GestureDetector(onTapUp: agreed ? (_) { confirm(context); } : null, child: Text('Enter')),
          ]);
          void confirm(BuildContext context) {
            Navigator.of(context).pushReplacement(MaterialPageRoute(builder: (_) => HomePage()));
          }
        }
        """
        path = "lib/consent_page.dart"
        nav = navigation_evidence(source, ["Enter", "This text explains the terms"])
        proof = {"navigation_evidence": {path: nav}}
        toggle, gate = nav["controls"]
        toggle_ref = f"source:{path}:{toggle['line']}:{toggle['column']}"
        gate_ref = f"source:{path}:{gate['line']}:{gate['column']}"
        recipe = Recipe(entry_ready=["Home"], startup_steps=[
            {"kind": "tap", "label": "This text explains the terms", "before": ["Protocol"],
             "expect": ["Protocol", "Enter"]},
            {"kind": "tap", "label": "Enter", "before": ["Protocol", "Enter"], "expect": ["Home"]},
        ], targets=[{"id": f"page-{i}", "title": f"Page {i}"} for i in range(4)])
        with self.assertRaisesRegex(ValueError, "勾选动作的回调依据"):
            validate_startup_controls(recipe, proof)
        toggle_action, enter_action = recipe.startup_steps
        toggle_action.label = "同意勾选"
        toggle_action.source_ref = toggle_ref
        with self.assertRaisesRegex(ValueError, "前一步 expect"):
            validate_startup_controls(recipe, proof)
        toggle_action.expect = ["Enter", gate_ref]
        toggle_action.before = ["Protocol", "This text explains the terms"]
        toggle_action.label = "This text explains the terms"
        validate_startup_controls(recipe, proof)
        self.assertIn(gate_ref, enter_action.before)
        self.assertEqual(toggle_action.skip_if, [gate_ref])
        self.assertEqual(toggle_action.before, ["Protocol", toggle_ref])

    def test_reactive_inline_tabs_are_preferred_over_repeated_chat_targets(self):
        source = """
        Widget build(BuildContext context) => Obx(() => Scaffold(
          body: IndexedStack(index: controller.current.value,
            children: const [HomePage(), HistoryPage(), CirclePage(), ProfilePage()]),
          bottomNavigationBar: BottomNavigationBar(currentIndex: controller.current.value,
            onTap: controller.changeTab, items: const [
              BottomNavigationBarItem(icon: Padding(child: Icon(Icons.home_outlined)), label: ''),
              BottomNavigationBarItem(icon: Padding(child: Icon(Icons.access_time_outlined)), label: ''),
              BottomNavigationBarItem(icon: Padding(child: Icon(Icons.groups_outlined)), label: ''),
              BottomNavigationBarItem(icon: Padding(child: Icon(Icons.person_outline_rounded)), label: ''),
            ]),
        ));
        void changeTab(int index) { current.value = index; }
        """
        nav = navigation_evidence(source, [])
        self.assertEqual([tab["page"] for tab in nav["main_tabs"]],
                         ["HomePage", "HistoryPage", "CirclePage", "ProfilePage"])
        icon = nav["controls"][1]
        self.assertTrue(source.splitlines()[icon["line"] - 1][icon["column"] - 1:].startswith("Icon("))
        proof = {"navigation_evidence": {"lib/main.dart": nav, "lib/home.dart": {"widgets": ["HomePage"]},
                                         "lib/chat.dart": {"widgets": ["ChatScreen"]}}}
        recipe = Recipe(targets=[{"id": name, "title": name, "evidence": path} for name, path in (
            ("home", "lib/home.dart"), ("chat-one", "lib/chat.dart"),
            ("chat-two", "lib/chat.dart"), ("compose", "lib/chat.dart"),
        )])
        with self.assertRaisesRegex(TabCoverageError, "CirclePage.*HistoryPage.*ProfilePage"):
            validate_tab_coverage(recipe, proof)
        recipe.targets[2].ready = ["widget:HistoryPage"]
        recipe.targets[2].evidence = "lib/history.dart"
        recipe.targets[3].ready = ["widget:CirclePage"]
        recipe.targets[3].evidence = "lib/circle.dart"
        validate_tab_coverage(recipe, proof)

    def test_tab_coverage_sees_repeat_in_multi_widget_file_and_two_tab_app(self):
        proof = {"navigation_evidence": {
            "lib/main.dart": {"main_tabs": [{"page": "HomePage", "label": "Home"},
                                           {"page": "HistoryPage", "label": "History"}]},
            "lib/chat.dart": {"widgets": ["ChatScreen", "ChatComposer"]},
        }}
        recipe = Recipe(targets=[{"id": name, "title": name, "evidence": "lib/chat.dart", "ready": ready}
                                 for name, ready in (("chat-one", "widget:ChatScreen"),
                                                     ("chat-two", "widget:ChatScreen"),
                                                     ("composer", "widget:ChatComposer"),
                                                     ("other", "Other page"))])
        with self.assertRaisesRegex(TabCoverageError, "HistoryPage.*HomePage"):
            validate_tab_coverage(recipe, proof)

    def test_icon_outside_probe_list_uses_unique_clickable_source(self):
        path = "lib/feed.dart"
        source = "GestureDetector(onTap: openShuffle, child: Container(child: Icon(Icons.shuffle)));"
        navigation = navigation_evidence(source, [])
        control = navigation["controls"][0]
        self.assertEqual(control["source_icon"], "icon:shuffle")
        self.assertNotIn("icon", control)
        proof = {"screens": {path: ["Feed"]}, "navigation_evidence": {path: navigation}}
        plan = {
            "profile": {"positioning": "Demo", "features": [{"name": "Feed", "evidence": path}]},
            "injection": {"reason": "Built-in data"},
            "recipe": {
                "summary": "Capture demo",
                "setup": [{"kind": "tap", "label": "icon:shuffle", "before": ["Feed"], "expect": ["Shuffle"]}],
                "targets": [{"id": f"view-{i}", "title": f"View {i}", "ready": "Feed", "evidence": path}
                            for i in range(4)],
            },
        }
        recipe, _, _ = validate_plan(plan, proof, "none")
        self.assertEqual(recipe.setup[0].source_ref, f"source:{path}:1:1")
        proof["navigation_evidence"]["lib/other.dart"] = navigation
        warnings = []
        recipe, _, _ = validate_plan(plan, proof, "none", warnings=warnings)
        self.assertIsNone(recipe.setup[0].source_ref)
        self.assertTrue(any(note["rule"] == "icon" for note in warnings))

    def test_main_tabs_bind_icon_only_navigation_to_distinct_pages(self):
        source = """final pages = [const AtlasPage(), const DiaryPage()];
        Widget build(BuildContext context) => Scaffold(
          body: pages[selected],
          bottomNavigationBar: CircleNavBar(
            activeIndex: selected,
            activeIcons: const [Icon(Icons.home), Icon(Icons.history)],
            inactiveIcons: const [Icon(Icons.home_outlined), Icon(Icons.bookmark_outline)],
            onTap: (i) { setState(() { selected = i; }); },
          ),
        );"""
        nav = navigation_evidence(source, [])
        self.assertEqual([(t["index"], t["page"]) for t in nav["main_tabs"]], [(0, "AtlasPage"), (1, "DiaryPage")])
        recipe = Recipe(targets=[{"id": "atlas", "title": "Atlas"},
                                 {"id": "diary", "title": "Diary", "steps": [
                                     {"kind": "tap", "label": "icon:bookmark_outline", "expect": ["widget:DiaryPage"]}]},
                                 {"id": "edit", "title": "Edit"}, {"id": "result", "title": "Result"}])
        bind_source_routes(recipe, {"lib/tabs.dart": nav})
        diary = nav["main_tabs"][1]
        self.assertEqual(recipe.targets[1].steps[0].source_ref, f"source:lib/tabs.dart:{diary['line']}:{diary['column']}")
        self.assertNotIn("main_tabs", navigation_evidence(source.replace("pages[selected]", "pages[0]"), []))

    def test_single_marker_shorthand_preserves_the_route_assertions(self):
        route = Recipe.model_validate({"entry_ready": "Projects", "entry_excludes": None,
                                      "targets": [{"id": f"view-{i}", "title": f"View {i}"} for i in range(4)]})
        self.assertEqual(route.entry_ready, ["Projects"])
        self.assertEqual(route.entry_excludes, [])
        action = Action.model_validate({"kind": "tap", "label": "New", "before": "Projects",
                                        "expect": "Editor", "retry_on": "New"})
        self.assertEqual(action.before, ["Projects"])
        self.assertEqual(action.expect, ["Editor"])
        self.assertEqual(action.retry_on, ["New"])
        optional = Action.model_validate({"kind": "back", "before": [], "expect": [], "retry_on": []})
        self.assertEqual((optional.before, optional.expect, optional.retry_on), (None, None, None))

    def test_model_can_reference_a_checkbox_and_an_enabled_list_tile(self):
        path = "lib/page.dart"
        source = ("Checkbox(value: checked, onChanged: (value) => setChecked(value));\n"
                  "ListTile(title: const Text('Gallery'), onTap: openGallery);")
        navigation = navigation_evidence(source, ["Gallery"])
        plan = {
            "profile": {"positioning": "Capture demo", "features": [{"name": "Demo", "evidence": path}]},
            "injection": {"reason": "Built-in data", "resources": [], "preferences": []},
            "recipe": {
                "summary": "Capture demo", "entry_ready": "Editor",
                "startup_steps": [{"kind": "tap", "label": "checkbox:unchecked", "source_ref": "source:lib/page.dart:1:1",
                                   "before": "Welcome", "expect": "Editor"}],
                "setup": [{"kind": "tap", "label": "Gallery", "source_ref": "source:lib/page.dart:2:1"}],
                "targets": [{"id": f"view-{i}", "title": f"View {i}", "ready": "Editor", "evidence": path}
                            for i in range(4)],
            },
        }
        proof = {"screens": {path: ["Gallery"]}, "navigation_evidence": {path: navigation}}
        recipe, _, _ = validate_plan(plan, proof, "none")
        self.assertEqual(recipe.startup_steps[0].source_ref, "source:lib/page.dart:1:1")
        self.assertEqual(recipe.setup[0].source_ref, "source:lib/page.dart:2:1")

    def test_model_plan_normalizes_only_unambiguous_column_and_keyboard_scope(self):
        path = "lib/page.dart"
        plan = {
            "profile": {"positioning": "Capture demo", "features": [{"name": "Demo", "evidence": path}]},
            "injection": {"reason": "Built-in data"},
            "recipe": {
                "summary": "Capture demo",
                "setup": [
                    {"kind": "hide_keyboard", "within": "BottomBar"},
                    {"kind": "tap", "label": "Messages", "source_ref": "source:lib/page.dart:3:27"},
                ],
                "targets": [{"id": f"view-{i}", "title": f"View {i}", "ready": "Editor", "evidence": path}
                            for i in range(4)],
            },
        }
        controls = [{"widget": "GestureDetector", "line": 3, "column": 17, "onTap": "open"}]
        proof = {"screens": {path: ["Messages"]}, "navigation_evidence": {path: {"controls": controls}}}
        recipe, _, _ = validate_plan(plan, proof, "none")
        self.assertIsNone(recipe.setup[0].within)
        self.assertEqual(recipe.setup[1].source_ref, "source:lib/page.dart:3:17")
        controls.append({"widget": "GestureDetector", "line": 3, "column": 23, "onTap": "openOther"})
        warnings = []
        recipe, _, _ = validate_plan(plan, proof, "none", warnings=warnings)
        self.assertEqual(recipe.setup[1].source_ref, "source:lib/page.dart:3:27")
        self.assertTrue(any(note["rule"] == "source_ref" for note in warnings))

    def test_ambiguous_control_repair_cannot_only_change_page_markers(self):
        old = Recipe(targets=[{"id": f"view-{i}", "title": f"View {i}"} for i in range(4)])
        old.targets[1].steps = [Action(kind="tap", label="Chat", source_ref="source:lib/main.dart:32:10",
                                       before=["Home"], expect=["Messages"])]
        updated = old.model_copy(deep=True)
        updated.targets[1].steps[0].expect = ["Inbox"]
        observation = {"target": "view-1", "failure_kind": "selector_ambiguous", "action": {"index": 1}}
        with self.assertRaisesRegex(ValueError, "唯一定位"):
            validate_repair_progress(updated, {}, old.model_dump(), {}, observation)
        updated.targets[1].steps[0].within = "BottomBar"
        validate_repair_progress(updated, {}, old.model_dump(), {}, observation)

    def test_startup_patch_only_compiles_the_verified_material_home_wrapper(self):
        config = {"mode": "source", "commit": "abc", "source": ".",
                  "recipe": {"startup_patch": "entry_wrapper"}}
        source = b"""import 'package:flutter/material.dart';
Widget build(BuildContext context) {
  return MaterialApp(
    home: const ConsentGateway(
      child: DemoShell(),
    ),
  );
}
"""
        with patch("studio.source_patches.run", return_value=source):
            overlay = capture_source_patch(config)
            self.assertEqual(overlay.original, source)
            self.assertEqual(overlay.path, "lib/main.dart")
            self.assertIn(b"_acsFoundation.kDebugMode", overlay.updated)
            self.assertIn(b"? const DemoShell() : const ConsentGateway(", overlay.updated)
        with patch("studio.source_patches.run", return_value=source.replace(b"return MaterialApp(", b"return SomeOtherApp(")):
            self.assertIsNone(startup_wrapper(config))
            with self.assertRaisesRegex(ValueError, "包装组件依据"):
                capture_source_patch(config)

    def test_outer_unfocus_does_not_receive_the_inner_picker_icon(self):
        source = """Widget build(BuildContext ctx) => GestureDetector(onTap: () => focus.unfocus(),
          child: Column(children: [IconButton(onPressed: _choose, icon: Icon(Icons.photo_library))]));"""
        controls = navigation_evidence(source, [])["controls"]
        self.assertEqual([c["widget"] for c in controls if c.get("icon") == "icon:photo_library"], ["IconButton"])

    def test_unknown_app_binds_tab_icon_and_actual_field_in_two_step_plan(self):
        nav_src = """Widget build(BuildContext ctx) => SalomonBottomBarItem(
          icon: const Icon(Icons.history), title: const Text('Ledger'));"""
        form = """class DemoForm extends StatelessWidget {
          Widget build(BuildContext ctx) => TextField(decoration: InputDecoration(hintText: 'Trip label'));
        }"""
        nav = {"lib/nav.dart": navigation_evidence(nav_src, ["Ledger"]),
               "lib/edit.dart": navigation_evidence(form, ["Trip label"])}
        recipe = Recipe(targets=[{"id":"home", "title":"Home", "evidence":"lib/nav.dart"},
                                 {"id":"form","title":"Form","evidence":"lib/edit.dart","steps":[
                                     {"kind":"tap","label":"Ledger","expect":["Trip label"]},
                                     {"kind":"fill","label":"Trip label","value":"June trip"}]},
                                 {"id":"saved","title":"Saved"},{"id":"end","title":"End"}])
        bind_source_routes(recipe, nav)
        self.assertEqual([step.source_ref for step in recipe.targets[1].steps],
                         [f"source:lib/nav.dart:2:{nav_src.splitlines()[1].index('Icon(')+1}",
                          f"source:lib/edit.dart:2:{form.splitlines()[1].index('TextField(')+1}"])

    def test_custom_bar_uses_material_codepoint_for_unselected_tabs(self):
        from unittest.mock import patch

        source = """Widget build(BuildContext context) => Scaffold(
          body: IndexedStack(index: current, children: const [FeedPage(), StudioPage(), SavedPage(), ProfilePage()]),
          bottomNavigationBar: ResponsiveNavigationBar(
            selectedIndex: current,
            onTabChange: (index) => setState(() => current = index),
            navigationBarButtons: [
              NavigationBarButton(text: 'Journal', icon: Icons.menu_book_rounded),
              NavigationBarButton(text: 'Studio', icon: Icons.edit_note_rounded),
              NavigationBarButton(text: 'Saved', icon: Icons.bookmark_rounded),
              NavigationBarButton(text: 'Profile', icon: Icons.light_rounded),
            ],
          ),
        );"""
        with patch("studio.planning._material_icons", return_value={
            "menu_book_rounded": "icon:material_0xf8b4", "edit_note_rounded": "icon:material_0xf030f",
            "bookmark_rounded": "icon:material_0xf5d1", "light_rounded": "icon:material_0xf853",
        }):
            nav = navigation_evidence(source, [])
        self.assertEqual([row["page"] for row in nav["main_tabs"]],
                         ["FeedPage", "StudioPage", "SavedPage", "ProfilePage"])
        studio = nav["main_tabs"][1]
        path = "lib/nav.dart"
        reference = f"source:{path}:{studio['declaration_line']}:{studio['declaration_column']}"
        navigation = {path: nav, "lib/feed.dart": {"widgets": ["FeedPage"]}}
        recipe = Recipe(targets=[
            {"id": "feed", "title": "Journal", "evidence": "lib/feed.dart", "ready": "Entries"},
            {"id": "edit", "title": "Compose", "ready": "Write Entry"},
            {"id": "excerpt", "title": "Excerpt", "ready": "Write excerpt"},
            {"id": "preview", "title": "Preview", "ready": "Save Entry"},
        ])
        with self.assertRaisesRegex(TabCoverageError, "Studio、Saved"):
            validate_tab_coverage(recipe, {"navigation_evidence": navigation})
        for label, location in [("Studio", reference), ("icon:edit_note_rounded", None)]:
            with self.subTest(label=label):
                recipe = Recipe(targets=[
                    {"id": "feed", "title": "Journal"},
                    {"id": "studio", "title": "Studio", "steps": [{"kind": "tap", "label": label,
                     "source_ref": location, "expect": ["widget:StudioPage"]}]},
                    {"id": "saved", "title": "Saved"}, {"id": "preview", "title": "Preview"},
                ])
                bind_source_routes(recipe, navigation)
                step = recipe.targets[1].steps[0]
                self.assertEqual((step.label, step.within, step.source_ref, step.expect),
                                 ("icon:material_0xf030f", "ResponsiveNavigationBar", None, ["widget:StudioPage"]))

    def test_header_icon_binding_preserves_model_page_assertions(self):
        home = """class Header extends StatelessWidget {}
          Widget build(BuildContext ctx) => Header(actions: [InkWell(
            onTap: () { focus.unfocus(); showComposer(ctx); }, child: Icon(Icons.add))]);"""
        sheet = """Future<Item?> showComposer(BuildContext ctx, {Item? existing}) {
          return showModalBottomSheet<Item>(context: ctx, builder: (ctx) => _Composer());
        }
        class _Composer extends StatefulWidget {}"""
        nav = {"home": navigation_evidence(home, []), "editor": navigation_evidence(sheet, [])}
        recipe = Recipe(targets=[{"id": "home", "title": "Home", "evidence": "home"},
                                 {"id": "edit", "title": "Edit", "evidence": "editor",
                                  "steps": [{"kind": "tap", "label": "icon:add", "expect": ["Composer"]}]},
                                 {"id": "saved", "title": "Saved"}, {"id":"last", "title": "Last"}])
        bind_source_routes(recipe, nav)
        step = recipe.targets[1].steps[0]
        self.assertEqual((step.within, step.expect), (None, ["Composer"]))
        self.assertIsNotNone(step.source_ref)

    def test_source_binding_preserves_explicit_model_selectors(self):
        source = """Widget build(BuildContext ctx) => SalomonBottomBarItem(
          icon: const Icon(Icons.history), title: const Text('Ledger'));"""
        nav = {"lib/nav.dart": navigation_evidence(source, ["Ledger"])}
        for selector in ({"stable_ref": "key:ledger"}, {"within": "CustomBar"},
                         {"anchor": "Ledger entry"}, {"match_index": 2}):
            with self.subTest(selector=selector):
                recipe = Recipe(targets=[
                    {"id": "home", "title": "Home", "evidence": "lib/nav.dart"},
                    {"id": "ledger", "title": "Ledger", "evidence": "lib/nav.dart", "steps": [
                        {"kind": "tap", "label": "Ledger", "expect": ["Entries"], **selector}]},
                    {"id": "saved", "title": "Saved"}, {"id": "last", "title": "Last"},
                ])
                original = recipe.model_dump()
                bind_source_routes(recipe, nav)
                self.assertEqual(recipe.model_dump(), original)

    def test_icon_only_gesture_and_paged_editor_are_visible_to_planner(self):
        source = """
Widget build(BuildContext context) => Column(children: [
  GestureDetector(
    onTap: _openImport,
    child: Container(child: const Icon(Icons.add)),
  ),
  const Text('Add photo'),
  PageView(children: [Info(), Style(), Brightness()]),
]);
"""
        controls = navigation_evidence(source, ["Add photo"])["controls"]
        self.assertEqual([control["widget"] for control in controls], ["GestureDetector", "PageView"])
        self.assertEqual(controls[0]["icon"], "icon:add")
        self.assertEqual(controls[0]["onTap"], "_openImport")
        self.assertNotIn("label", controls[0])

    def test_control_handler_connects_system_picker_to_real_destination(self):
        source = """
Widget build(BuildContext context) {
  return _buildFunctionButton(
    label: 'Album Selection',
    onTap: () => _handleAlbumSelection(context),
  );
}
Future<void> _handleAlbumSelection(BuildContext context) async {
  // Ignore fake navigation in comments: Navigator.push(ConfusingPage());
  final secret = 'internal-service-value';
  final photos = await picker.pickMultiImage();
  if (photos.isNotEmpty && context.mounted) {
    Navigator.of(context).push(
      MaterialPageRoute(builder: (context) => PreviewPage(photos)),
    );
  }
}
"""
        result = navigation_evidence(source, ["Album Selection"])
        control, = result["controls"]
        self.assertEqual(control["label"], "Album Selection")
        handler, = result["handlers"]
        self.assertEqual(control["onTap"], handler["handler"])
        self.assertEqual(handler["pickers"], ["pickMultiImage"])
        self.assertEqual(handler["destinations"], [{"page":"PreviewPage"}])
        self.assertEqual(handler["conditions"], ["photos.isNotEmpty && context.mounted"])
        evidence = json.dumps(result)
        self.assertNotIn("ConfusingPage", evidence)
        self.assertNotIn("internal-service-value", evidence)

    def test_checkbox_is_distinct_from_consent_copy_and_same_route_has_a_guard(self):
        source = """
Widget build(BuildContext context) {
  return Row(children: [
    Checkbox(value: _isAgreed, onChanged: (value) { _isAgreed = value; }),
    RichText(text: TextSpan(text: 'I agree to the ')),
    ElevatedButton(onPressed: _handleAgree, child: const Text('Continue')),
  ]);
}
void _handleAgree() {
  if (!_isAgreed) { return; }
  Navigator.of(context).pushReplacement(
    PageRouteBuilder(pageBuilder: (context, animation, child) =>
      hasAgreed ? const HomePage() : const AgreementPage()),
  );
}
"""
        result = navigation_evidence(source, ["I agree to the ", "Continue"])
        checkbox, span, button = result["controls"]
        self.assertEqual((checkbox["widget"], checkbox["state"]), ("Checkbox", "_isAgreed"))
        self.assertEqual((span["widget"], span["label"]), ("TextSpan", "I agree to the "))
        self.assertNotIn("onTap", span)
        handler, = result["handlers"]
        self.assertEqual(button["onPressed"], handler["handler"])
        self.assertEqual(handler["conditions"], ["!_isAgreed"])
        self.assertEqual(handler["destinations"],
                         [{"page":"HomePage", "when_true":"hasAgreed", "else_page":"AgreementPage"}])
