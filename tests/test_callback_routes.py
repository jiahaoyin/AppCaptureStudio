"""Route proof and item-identity coverage for the private Debug probe."""
import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
import zlib

from studio import scene_routes
from studio.capture import Device
from studio.models import Target


def manifest(expression, routes="", consume="", statement=False):
    closure = "{ " + expression + "; }" if statement else "=> " + expression
    return scene_routes.extract_callbacks({
        "lib/home.dart": "Widget tile() => ListTile(onTap: () " + closure + ", title: Text('Open'));",
        "lib/detail.dart": "class DetailPage extends StatelessWidget { " + consume + " }",
        "lib/router.dart": routes,
    })


REF = "source:lib/home.dart:1:18"
MATERIAL = "MaterialApp(routes: {'/detail': (_) => const DetailPage()})"
GO = """GoRoute(path: '/item/:id', name: 'detail',
        builder: (context, state) => DetailPage(id: state.pathParameters['id']!, item: state.extra as Item))"""
GET = "GetPage(name: '/item/:id', page: () => DetailPage())"
GO_DYNAMIC = "context.push('/item/$" + "{item.id}', extra: item)"
PUSH = "Navigator.push(context, MaterialPageRoute(builder: (_) => DetailPage(item: widget.items[index])))"


class CallbackProofTests(unittest.TestCase):
    def test_system_navigation_keeps_object_and_local_state_inside_original_closure(self):
        for expr in (PUSH, "Navigator.of(context).push(MaterialPageRoute<void>("
                     "builder: (context) => DetailPage(item: selected!, mode: state.mode),))"):
            for statement in (True, False):
                self.assertEqual(manifest(expr, statement=statement), {REF: ("@push", "DetailPage", "bound")})
        self.assertEqual(manifest("Navigator.pushNamed(context, '/detail', arguments: selection)", MATERIAL,
                                  "Item get current => ModalRoute.of(context)!.settings.arguments as Item;"),
                         {REF: ("/detail", "DetailPage", "bound")})
        self.assertEqual(manifest("Navigator.pushNamed(context, '/detail')", MATERIAL),
                         {REF: ("/detail", "DetailPage")})
        self.assertEqual(manifest("Navigator . of( context )\n  . pushNamed('/detail')", MATERIAL),
                         {REF: ("/detail", "DetailPage")})

    def test_go_paths_names_and_extra_remain_bound(self):
        for expr in (GO_DYNAMIC, "GoRouter.of(context).push('/item/$id', extra: current)",
                     "context.goNamed('detail', pathParameters: {'id': item.id}, extra: item)"):
            self.assertEqual(manifest(expr, GO), {REF: ("@go", "DetailPage", "bound")})
        nested = "GoRoute(path: '/item', routes: [" + GO.replace("/item/:id", ":id") + "])"
        self.assertEqual(manifest(GO_DYNAMIC, nested), {REF: ("@go", "DetailPage", "bound")})

    def test_generated_route_only_forwards_the_existing_argument_without_guards_or_writes(self):
        app = """MaterialApp(onGenerateRoute: (RouteSettings settings) {
            switch (settings.name) {
              case '/detail':
                final item = settings.arguments as Item;
                return MaterialPageRoute(settings: settings, builder: (_) => DetailPage(item: item));
              default: return null;
            }
        })"""
        expr = "Navigator.of(context).pushNamed('/detail', arguments: selected)"
        expected = {REF: ("@generated", "DetailPage", "bound")}
        self.assertEqual(manifest(expr, app), expected)
        inline = app.replace("final item = settings.arguments as Item;", "").replace(
            "item: item", "item: settings.arguments as Item")
        self.assertEqual(manifest(expr, inline), expected)
        for unsafe in (app.replace("switch", "if (!loggedIn) return null; switch"),
                       app.replace("final item", "recordVisit(); final item"),
                       app.replace("settings.arguments as Item", "lookup(settings.arguments)"),
                       app.replace("onGenerateRoute", "routes: dynamicRoutes, onGenerateRoute"),
                       app.replace("item: item", "item: replacement")):
            self.assertFalse(manifest(expr, unsafe))
        self.assertFalse(manifest("Navigator.pushNamed(context, '/detail')", app))

    def test_getx_captures_route_arguments_path_or_page_without_serializing_them(self):
        for expr, registration, consume in (
            ("Get.to(() => DetailPage(item: selected))", "", ""),
            ("Get.toNamed('/item/$id')", GET, "String? get id => Get.parameters['id'];"),
            ("Get.toNamed('/detail', arguments: controller.selected)", GET.replace("/item/:id", "/detail"),
             "Item get item => Get.arguments as Item;"),
        ):
            self.assertEqual(manifest(expr, registration, consume), {REF: ("@get", "DetailPage", "bound")})
        source = """GetPage(name: '/detail', page: () => const DetailView());
        class DetailView extends GetView<DetailsController> { Item get active => Get.arguments as Item; }
        Widget tile() => InkWell(onTap: () => Get.toNamed('/detail', arguments: state.selection));"""
        entries = scene_routes.extract_callbacks({"lib/detail.dart": source})
        self.assertEqual(list(entries.values()), [("@get", "DetailView", "bound")])

    def test_reject_side_effects_guards_dynamic_calls_and_ambiguous_registrations(self):
        for expr, routes in (
            (PUSH.replace("widget.items[index]", "repository.save()"), ""),
            ("log(); " + PUSH, ""), (PUSH + "; submit()", ""),
            ("Get.to(() => DetailPage(item: auth.currentUser))", ""),
            ("Get.toNamed('/item/$id')", GET + "; middlewares: [Guard()]"),
            ("Get.toNamed('/item/$id')", GET.replace("page:", "binding: Init(), page:")),
            ("Navigator.pushNamed(context, '/detail', arguments: item)", MATERIAL),
            ("Navigator.pushNamed(context, routeFromServer)", MATERIAL),
            (GO_DYNAMIC, GO + "; " + GO),
            (GO_DYNAMIC, GO + "; GoRoute(path: '/item/add', builder: (_, s) => DetailPage())"),
            (GO_DYNAMIC, GO.replace("builder:", "redirect: check, builder:")),
            (GO_DYNAMIC, GO.replace("item: state.extra", "item: store.auth")),
            (GO_DYNAMIC, GO.replace("pathParameters['id']", "pathParameters['other']")),
            (GO_DYNAMIC.replace("item.id", "item.delete()"), GO),
            ("context.goNamed('detail', pathParameters: {'key': id}, extra: item)", GO),
            ("context.goNamed('detail', pathParameters: {'id': id}, extra: item)",
             GO + "; GoRoute(path: '/item/new', builder: (_, s) => DetailPage())"),
            ("context.push('/item/$id')", GO),
            ("Get.offAllNamed('/item/$id')", GET),
        ):
            with self.subTest(expr=expr, routes=routes):
                self.assertFalse(manifest(expr, routes, statement=True))
        self.assertFalse(manifest(PUSH, consume="bool get show => controller.isLoggedIn;"))

    def test_large_callback_index_is_compact_and_contains_no_object_values(self):
        with TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            (workspace / "lib").mkdir()
            tiles = [f"Widget tile{i}() => ListTile(onTap: () => {PUSH});" for i in range(48)]
            source = "class DetailPage extends StatelessWidget {}\n" + "\n".join(tiles)
            (workspace / "lib/main.dart").write_text(source, encoding="utf-8")
            code, pages = scene_routes.for_build(workspace)
            self.assertEqual(pages, ["DetailPage"])
            self.assertTrue(code.startswith("z:"))
            decoded = zlib.decompress(base64.b64decode(code[2:])).decode()
            self.assertEqual(len(json.loads(decoded)), 48)
            self.assertNotIn("items[index]", decoded)


class BoundControlTests(unittest.TestCase):
    def setUp(self):
        self.device = Device.__new__(Device)
        self.device.scene_mode = True
        self.device.scene_pages = {"DetailPage"}
        self.device.source_lines = {}
        self.device.scene_target = Target(id="detail", title="Item", ready=["widget:DetailPage"], steps=[
            dict(kind="tap", source_ref=REF, label="Open", before=["Feed"], expect=["widget:DetailPage"])
        ])
        self.action = self.device.scene_target.steps[0]
        self.device._probe_command = Mock(return_value=True)
        self.rows = []
        self.device.flutter_labels = Mock(return_value=self.rows)
        for i, title in enumerate(("Almond", "Chestnut"), 1):
            owner = {"ListTile": i}
            self.rows.extend([
                dict(label=REF, x=7, y=100*i, instances=owner,
                     page=dict(source=REF, instance=i, control=i+90, widget="DetailPage", view=275)),
                dict(label="Open", instances=owner), dict(label=title, instances=owner)
            ])

    def test_same_builder_different_objects_require_unique_anchor_and_immutable_widget_identity(self):
        self.assertIsNone(self.device._open_named_page(self.action))
        self.device._probe_command.assert_not_called()
        self.action.anchor = "Chestnut"
        self.assertEqual(self.device._open_named_page(self.action), (7, 200))
        self.device._probe_command.assert_called_once_with(
            page=dict(source=REF, instance=2, control=92, widget="DetailPage", view=275))

    def test_context_from_a_different_row_or_input_field_cannot_select_a_record(self):
        self.action.anchor = "Chestnut"
        self.rows[-1]["fieldValue"] = True
        self.rows.append(dict(label="Chestnut", instances={"ListTile": 9}))
        self.assertIsNone(self.device._open_named_page(self.action))
        self.device._probe_command.assert_not_called()

    def test_only_one_candidate_with_a_source_reference_still_requires_item_evidence(self):
        self.rows[:] = self.rows[:3]
        self.action.label = REF
        self.assertIsNone(self.device._open_named_page(self.action))
        self.device._probe_command.assert_not_called()

    def test_anchor_without_source_requires_a_matching_button_too(self):
        self.action.source_ref = None
        self.action.anchor = "Almond"
        self.action.label = "Other"
        self.assertIsNone(self.device._open_named_page(self.action))
        self.action.label = "Open"
        self.assertEqual(self.device._open_named_page(self.action), (7, 100))
