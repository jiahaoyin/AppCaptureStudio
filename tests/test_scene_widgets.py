import json
import unittest

from studio.scene_widgets import compile_widgets, discover


DATA = """
enum Travel { walk, cycle }
class Stop {
  final String title;
  final int minutes;
  const Stop(this.title, {required this.minutes});
}
class Trip {
  final List<Stop> stops;
  final Travel mode;
  final DateTime day;
  final bool favorite;
  final double distance;
  const Trip({required this.stops, required this.mode, required this.day,
              this.favorite = false, required this.distance});
}
"""
PAGE = """
import 'data.dart' as m;
class RoutePage extends StatelessWidget {
  final m.Trip trip;
  final String? description;
  const RoutePage(this.trip, {super.key, this.description});
}
"""
VALUES = dict(trip=dict(stops=[dict(title="湖边", minutes=18), dict(title="Trail", minutes=24)],
                        mode="walk", day="2026-01-01T10:00:00Z", favorite=True, distance=4))


def _selection(page, values=None, target="detail"):
    return dict(id=page["id"], target=target, values={} if values is None else values)


class SceneWidgets(unittest.TestCase):
    def test_empty_and_no_argument_pages(self):
        files = {"lib/screens.dart": """
        class RecentTab extends StatelessWidget { const RecentTab({super.key}); }
        class InsightScreen extends StatefulWidget {}
        class Cover extends StatelessWidget { Widget build(BuildContext context) => Scaffold(); }
        """}
        pages = discover(files)
        self.assertEqual([p["page"] for p in pages], ["RecentTab", "InsightScreen", "Cover"])
        code, accepted = compile_widgets(files, [_selection(p, target=f"page-{i}") for i, p in enumerate(pages)])
        self.assertEqual(accepted, ["page-0", "page-1", "page-2"])
        self.assertEqual(code.count("import 'screens.dart'"), 1)
        self.assertIn("Widget? buildScene(String id, BuildContext context)", code)
        self.assertIn("s0.RecentTab()", code)
        code, accepted = compile_widgets({}, [])
        self.assertFalse(accepted)
        self.assertIn("return null;", code)

    def test_single_public_named_constructor_and_legacy_super_key(self):
        files = {"lib/view.dart": """
        class DailyView extends StatelessWidget {
          final String title;
          const DailyView.preview({Key? key, required this.title}) : super(key: key);
        }
        class AmbiguousView extends StatelessWidget {
          const AmbiguousView.small();
          const AmbiguousView.large();
        }
        """}
        page, = discover(files)
        self.assertEqual(page["constructor"], "DailyView.preview")
        code, accepted = compile_widgets(files, [_selection(page, dict(title="Weekly"))])
        self.assertEqual(accepted, ["detail"])
        self.assertIn('DailyView.preview(title: "Weekly")', code)

    def test_reuse_public_sample_and_constructor_call_before_generating(self):
        files = {
            "lib/model.dart": "class Place { final String title; const Place(this.title); }",
            "lib/fixtures.dart": """
            import 'model.dart';
            const samplePlace = Place('Lake');
            final places = <Place>[Place('Park'), Place('Forest')];
            class Sample { static const List<Place> other = [Place('Field')]; }
            const _private = Place('Private');
            const empty = <Place>[];
            void local() { const shadow = Place('Invisible'); }
            """,
            "lib/routes/detail.dart": """
            import '../model.dart';
            class DetailPage extends StatelessWidget {
              final Place place;
              final int level;
              const DetailPage(this.place, {required this.level, super.key});
            }
            void sample() => DetailPage(place, level: 3);
            """,
        }
        page, = discover(files)
        self.assertEqual(discover(dict(reversed(list(files.items())))), [page])
        places, level = page["params"]
        self.assertEqual([v["label"] for v in places["choices"]],
                         ["samplePlace", "places.first", "places[1]", "Sample.other.first"])
        self.assertEqual([v["label"] for v in level["choices"]], ["3"])
        code, accepted = compile_widgets(files, [
            _selection(page, target="default"),
            _selection(page, dict(place="v3"), target="third"),
            _selection(page, dict(place="v4"), target="static"),
            _selection(page, dict(place={"title": "override"}), target="unlisted"),
            _selection(page, dict(place="v9"), target="missing"),
            _selection(page, dict(level=23), target="unbound"),
        ])
        self.assertEqual(accepted, ["default", "third", "static"])
        self.assertIn("import 'fixtures.dart' as s0;", code)
        self.assertIn("DetailPage(s0.samplePlace, level: 3)", code)
        self.assertIn("DetailPage(s0.places[1], level: 3)", code)
        self.assertIn("DetailPage(s0.Sample.other.first, level: 3)", code)

    def test_typed_nested_dto_and_safe_scalars(self):
        files = {"lib/data.dart": DATA, "lib/page.dart": PAGE}
        page, = discover(files)
        trip = page["params"][0]["schema"]
        self.assertEqual(trip["required"], ["stops", "mode", "day", "distance"])
        self.assertEqual(trip["properties"]["stops"]["items"]["properties"]["minutes"]["type"], "integer")
        self.assertEqual(trip["properties"]["mode"]["enum"], ["walk", "cycle"])
        values = dict(VALUES, description='A "quote" $total')
        code, accepted = compile_widgets(files, [_selection(page, values)])
        self.assertEqual(accepted, ["detail"])
        self.assertIn('s0.Stop("湖边", minutes: 18)', code)
        self.assertIn('mode: s0.Travel.walk', code)
        self.assertIn('day: DateTime.parse("2026-01-01T10:00:00Z")', code)
        self.assertIn('favorite: true, distance: 4.0', code)
        self.assertIn(r'description: "A \"quote\" \$total"', code)
        self.assertNotIn("m.Trip", code)
        self.assertNotIn("data.dart", json.dumps(page))

    def test_invalid_data_skips_only_the_affected_selection(self):
        files = {"lib/data.dart": DATA, "lib/page.dart": PAGE,
                 "lib/home.dart": "class HomePage extends StatelessWidget {}"}
        home, page = discover(files)
        invalid = [
            dict(mode="walk; doSomething()"), dict(day="2026-02-31"), dict(favorite=0),
            dict(distance=float("inf")), dict(distance="one"), dict(distance=True),
            dict(stops=[dict(title="x", minutes=True)]), dict(stops=[]),
            dict(stops=[dict(title="x", minutes=4, auth=True)]),
            dict(stops=[dict(title="x", minutes=4)] * 9),
            dict(stops=[dict(title="missing required")]), dict(extra="unlisted"),
        ]
        rows = [_selection(page, dict(trip=dict(VALUES["trip"], **change)), f"bad-{i}")
                for i, change in enumerate(invalid)]
        rows += [_selection(page, dict(VALUES, description=v), f"raw-{i}") for i, v in enumerate([
            "$" + "{exit(0)}", "https://example.invalid", "/tmp/path", "a\nb", "c" * 181,
        ])]
        rows.extend([_selection(page), _selection(home, target="safe"), _selection(home, target="bad';"),
                     _selection(home, target="safe"), _selection({"id": "unknown"}), {}])
        code, accepted = compile_widgets(files, rows)
        self.assertEqual(accepted, ["safe"])
        self.assertNotIn("data.dart", code)
        self.assertNotIn("page.dart", code)
        self.assertNotIn("exit", code)
        self.assertEqual(code.count("case 'safe':"), 1)

    def test_constructor_signature_change_invalidates_old_binding(self):
        files = {"lib/data.dart": DATA, "lib/page.dart": PAGE}
        page, = discover(files)
        files["lib/page.dart"] = PAGE.replace("description", "summary")
        self.assertFalse(compile_widgets(files, [_selection(page, VALUES)])[1])

    def test_detail_id_reuses_field_of_an_existing_record_without_getters(self):
        source = """
        class Product { final String id; const Product(this.id); }
        const products = [Product('route-1')];
        class ProductPage extends StatelessWidget {
          final String productId;
          const ProductPage({required this.productId});
        }
        Widget details(Product selected) => ProductPage(productId: selected.id);
        """
        files = {"lib/store.dart": source}
        page, = discover(files)
        code, accepted = compile_widgets(files, [_selection(page)])
        self.assertEqual(accepted, ["detail"])
        self.assertIn("ProductPage(productId: s0.products.first.id)", code)
        files["lib/store.dart"] = source.replace("final String id;", "String get id => lookup();")
        page, = discover(files)
        self.assertNotIn("choices", page["params"][0])

    def test_ambiguous_or_transformed_samples_do_not_override_schema(self):
        files = {"lib/gallery.dart": """
        class Place { final String title; const Place(this.title); }
        const mixed = [Place('Lake'), 27];
        final transformed = Place('Park').title;
        const sampleDate = '2026-01-02';
        const sampleRating = 4;
        class PlacePage extends StatelessWidget {
          final Place place;
          final DateTime date;
          final double rating;
          const PlacePage(this.place, this.date, this.rating);
        }
        """}
        page, = discover(files)
        self.assertEqual([p["schema"]["type"] for p in page["params"]], ["object", "string", "number"])
        self.assertEqual(compile_widgets(files, [_selection(page)])[1], [])

    def test_positional_defaults_cannot_shift_later_values(self):
        files = {"lib/item.dart": """
        class BookPage extends StatelessWidget {
          final String title;
          final int chapter;
          final bool expanded;
          const BookPage(this.title, [this.chapter = 1, this.expanded = false]);
        }
        """}
        page, = discover(files)
        code, accepted = compile_widgets(files, [
            _selection(page, dict(title="A", expanded=True), "shifted"),
            _selection(page, dict(title="B"), "default"),
            _selection(page, dict(title="C", chapter=2, expanded=True), "full"),
        ])
        self.assertEqual(accepted, ["default", "full"])
        self.assertIn('BookPage("B")', code)
        self.assertIn('BookPage("C", 2, true)', code)

    def test_source_filters_and_sensitive_or_unsupported_constructors(self):
        files = {
            "lib/main.dart": """
            // class CommentPage extends StatelessWidget {}
            const string = "class StringPage extends StatefulWidget {}";
            class _PrivatePage extends StatelessWidget {}
            abstract class BasePage extends StatelessWidget {}
            class GenericPage<T> extends StatelessWidget {}
            class PaywallView extends StatelessWidget {}
            class LoginScreen extends StatelessWidget {}
            class CheckoutPage extends StatelessWidget {}
            class CreatePage extends StatelessWidget { Widget build(BuildContext c) => Form(); }
            class WritePage extends StatefulWidget {}
            class _WriteState extends State<WritePage> { void initState() { db.insert(row); } }
            class RoutePage extends StatelessWidget { void f(){ ModalRoute.of(context); } }
            class TokenPage extends StatelessWidget {}
            class InfoPage extends StatelessWidget { InfoPage({required String password}); }
            class CallbackPage extends StatelessWidget { CallbackPage({required VoidCallback onSend}); }
            class FactoryPage extends StatelessWidget { factory FactoryPage() => throw ''; }
            class NamedPage extends StatelessWidget { const NamedPage._private(); }
            class AccessPage extends StatelessWidget { AccessPage() { doSomething(); } }
            class Recursive { final Recursive child; Recursive(this.child); }
            class RecursivePage extends StatelessWidget { RecursivePage(Recursive node); }
            """,
            "lib/../other.dart": "class EscapePage extends StatelessWidget {}",
            "lib/part.dart": "part of 'main.dart'; class OtherPage extends StatelessWidget {}",
            "lib/quote'.dart": "class PathPage extends StatelessWidget {}",
            "test/sample.dart": "class TestPage extends StatelessWidget {}",
        }
        self.assertEqual(discover(files), [])

    def test_stateful_provider_bloc_and_riverpod_reuse_the_parent(self):
        files = {
            "lib/store.dart": """
            class Library extends ChangeNotifier {}
            class ShelfCubit extends Cubit<int> { ShelfCubit() : super(0); }
            class StoreRepository {}
            """,
            "lib/library.dart": """
            import 'store.dart';
            import 'package:flutter_riverpod/flutter_riverpod.dart';
            import 'package:provider/provider.dart';
            import 'package:flutter_bloc/flutter_bloc.dart';
            class LibraryPage extends ConsumerStatefulWidget {
              final Library library;
              const LibraryPage({required this.library});
            }
            class _LibraryState extends ConsumerState<LibraryPage> {
              Widget build(BuildContext context) {
                final books = context.watch<Library>();
                final repo = RepositoryProvider.of<StoreRepository>(context);
                return BlocBuilder<ShelfCubit, int>(builder: (context, count) => Text('$count'));
              }
            }
            """,
        }
        page, = discover(files)
        self.assertEqual(page["context"], ["ProviderScope", "ChangeNotifierProvider<Library>",
                                          "RepositoryProvider<StoreRepository>", "BlocProvider<ShelfCubit>"])
        code, accepted = compile_widgets(files, [_selection(page)])
        self.assertEqual(accepted, ["detail"])
        self.assertIn("UncontrolledProviderScope(container:", code)
        self.assertIn("ProviderScope.containerOf(context, listen: false)", code)
        self.assertRegex(code, r"ChangeNotifierProvider<s\d.Library>.value\(value: s\d.Provider.of<s\d.Library>")
        self.assertRegex(code, r"BlocProvider<s\d.ShelfCubit>.value\(value: s\d.BlocProvider.of<s\d.ShelfCubit>")
        self.assertRegex(code, r"RepositoryProvider<s\d.StoreRepository>.value\(")
        self.assertRegex(code, r"LibraryPage\(library: s\d.Provider.of<s\d.Library>")
        self.assertIn("catch (_) {", code)
        for text in ("Library()", "ShelfCubit()", "dispose(", "create:"):
            self.assertNotIn(text, code)

    def test_unknown_and_ambiguous_dependencies_are_not_guessed(self):
        files = {"lib/page.dart": """
        import 'package:provider/provider.dart';
        class BrokenPage extends StatelessWidget { Widget build(BuildContext context) => context.read<Missing>(); }
        class DetailPage extends StatelessWidget { DetailPage(Product product); }
        """, "lib/a.dart": "class Product { Product(String name); } final item = Product('A');",
                 "lib/b.dart": "class Product { Product(String name); }"}
        self.assertEqual(discover(files), [])


class StatefulSurfaceTests(unittest.TestCase):
    def test_scaffold_in_associated_state_uses_the_same_safety_checks(self):
        code = """
        import 'package:flutter/material.dart';
        class TripMap extends StatefulWidget {
          const TripMap({super.key});
          State<TripMap> createState() => _MapState();
        }
        class _MapState extends State<TripMap> {
          Widget build(BuildContext context) => Scaffold(body: Text("Map"));
        }"""
        def pages(source):
            return [item["page"] for item in discover({"lib/map.dart": source})]
        self.assertEqual(pages(code), ["TripMap"])
        self.assertFalse(pages(code.replace("body:", "bottomNavigationBar:")))
        self.assertFalse(pages(code.replace("body:", "body: save(), other:")))
        self.assertFalse(pages(code.replace("extends State<TripMap>", "extends State<OtherMap>")))
