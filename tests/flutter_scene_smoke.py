"""Opt-in Flutter engine smoke test. Run with python tests/flutter_scene_smoke.py."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio import build, scene_context, scene_routes
from studio.models import Recipe

PUBSPEC = """name: scene_smoke
environment:
  sdk: '>=3.4.0 <4.0.0'
dependencies:
  flutter:
    sdk: flutter
dev_dependencies:
  flutter_test:
    sdk: flutter
"""

APP = """
import 'package:flutter/material.dart';
void main() => runApp(const MaterialApp(home: FeedPage()));

class FeedPage extends StatelessWidget {
  const FeedPage({super.key});
  @override Widget build(BuildContext context) {
    final label = 'Read more';
    return Scaffold(body: Center(child: Column(mainAxisSize:MainAxisSize.min, children:[
      const Text('Feed'),
      TextButton(
        onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => ArticlePage(title: label))),
        child: Text(label)),
    ])));
  }
}

class ArticlePage extends StatelessWidget {
  final String title;
  const ArticlePage({super.key, required this.title});
  @override Widget build(BuildContext context) => Scaffold(body: Text('Article $title'));
}

class Entry {
  final String title;
  final int score;
  const Entry({required this.title, required this.score});
}

class DetailPage extends StatelessWidget {
  final Entry entry;
  const DetailPage({super.key, required this.entry});
  @override Widget build(BuildContext context) => Scaffold(
    body: Center(child: Text('${entry.title} ${entry.score}')));
}
"""

TABS = """
class TrialShell extends StatefulWidget {
  const TrialShell({super.key});
  @override State<TrialShell> createState() => _TrialShellState();
}

class _TrialShellState extends State<TrialShell> {
  int index = 0;
  @override Widget build(BuildContext context) => Scaffold(
    body: IndexedStack(index: index, children: const [
      FeedPage(), Center(child: Text('History body')), Center(child: Text('Library body')),
      Center(child: Text('Highlights body'))]),
    bottomNavigationBar: NavigationBar(selectedIndex: index,
      onDestinationSelected: (value) => setState(() => index = value),
      destinations: const [
        NavigationDestination(icon: Icon(Icons.home), label: 'Home'),
        NavigationDestination(icon: Icon(Icons.history), label: 'History'),
        NavigationDestination(icon: Icon(Icons.bookmark), label: 'Library'),
        NavigationDestination(icon: Icon(Icons.star), label: 'Highlights'),
      ]));
}
"""

STATE = """
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart' hide Provider, ChangeNotifierProvider;
import 'package:shared_preferences/shared_preferences.dart';

String? currentTitle(SharedPreferences prefs) => prefs.getString('notesTitle');

class Shelf extends ChangeNotifier {
  final String title;
  Shelf(this.title);
}
class CounterCubit extends Cubit<int> { CounterCubit(int start) : super(start); }
final day = StateProvider<String>((ref) => 'yesterday');

class ShelfPage extends ConsumerWidget {
  const ShelfPage({super.key});
  @override Widget build(BuildContext context, WidgetRef ref) {
    final shelf = context.watch<Shelf>();
    final stamp = ref.watch(day);
    return BlocBuilder<CounterCubit, int>(builder: (_, count) =>
      Scaffold(body: Text('${shelf.title} $count $stamp')));
  }
}
"""
COMMON = """
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter/material.dart';
import 'package:scene_smoke/main.dart' as app;
import 'package:scene_smoke/appcapture_studio_host.dart';
import 'package:scene_smoke/appcapture_studio_entry.dart' as wrapper;

const ticket = '11111111111111111111111111111111';

Map command(SceneHost host, WidgetTester tester, String label, String id) {
  final row = <String, Object>{};
  final element = tester.element(find.text(label));
  final stamp = DateTime.now().microsecondsSinceEpoch;
  host.begin(stamp);
  host.observe(element, row);
  final origin = row['host'] as Map;
  host.begin(stamp+1);
  host.observe(element, <String,Object>{});
  return {...origin, 'target': id, 'ticket': ticket};
}
"""
TEST = """
void main() {
  testWidgets('real widget, business object and ownership-checked rollback', (tester) async {
    expect(wrapper.main, isA<Function>());
    final host = SceneHost();
    await tester.pumpWidget(const MaterialApp(home: app.FeedPage()));
    final request = command(host, tester, 'Feed', 'detail');
    expect(host.dispatch(request, -1), isFalse);
    expect(host.dispatch({...request, 'target':'other'}, request['view']), isFalse);
    expect(host.dispatch(request, request['view']), isTrue);
    await tester.pumpAndSettle();
    expect(find.text('River walk 42'), findsOneWidget);
    expect(tester.takeException(), isNull);
    final nested = command(host, tester, 'River walk 42', 'detail');
    nested['ticket'] = '2'*32;
    expect(host.dispatch(nested, nested['view']), isTrue);
    await tester.pumpAndSettle();
    expect(host.dispatch({'ticket': ticket, 'revert':true}, null), isFalse);
    expect(host.dispatch({'ticket':'2'*32,'revert':true}, null), isTrue);
    await tester.pumpAndSettle();
    expect(find.text('River walk 42'), findsOneWidget);
    expect(host.dispatch({'ticket': '0'*32, 'revert':true}, null), isFalse);
    expect(host.dispatch({'ticket': ticket, 'revert':true}, null), isTrue);
    await tester.pumpAndSettle();
    expect(find.text('Feed'), findsOneWidget);
  });
}
"""
STATE_TEST = """
import 'dart:io';
import 'package:scene_smoke/state.dart';
import 'package:provider/provider.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart' hide Provider, ChangeNotifierProvider;
import 'package:shared_preferences/shared_preferences.dart';
import 'package:scene_smoke/appcapture_studio_storage.dart';

void main() {
  test('real preferences API writes missing sample once', () async {
    SharedPreferences.setMockInitialValues({});
    await prepareStorage();
    final prefs = await SharedPreferences.getInstance();
    expect(currentTitle(prefs), 'River walk');
    await prefs.setString('notesTitle', 'Already present');
    await prepareStorage();
    expect(currentTitle(prefs), 'Already present');
  });

  test('seed requires an isolated install and skips interrupted boots', () async {
    final dir = await Directory.systemTemp.createTemp('sandbox_test');
    try {
      final cache = Directory('${dir.path}/cache')..createSync();
      final flag = File('${dir.path}/files/acs_scene_sandbox');
      final lock = File('${cache.path}/acs_scene_preparing');
      await IOOverrides.runZoned(() async {
        SharedPreferences.setMockInitialValues({});
        final prefs = await SharedPreferences.getInstance();
        await SceneHost().prepare();
        expect(currentTitle(prefs), isNull);
        flag.parent.createSync();
        flag.writeAsStringSync('capture-v1');
        lock.writeAsStringSync('previous process');
        await SceneHost().prepare();
        expect(currentTitle(prefs), isNull);
        lock.deleteSync();
        await SceneHost().prepare();
        expect(currentTitle(prefs), 'River walk');
        expect(lock.existsSync(), isFalse);
      }, getSystemTempDirectory: () => cache);
    } finally {
      await dir.delete(recursive:true);
    }
  });

  testWidgets('reuse real Provider, Riverpod and Bloc below the navigator', (tester) async {
    final host = SceneHost();
    final shelf = Shelf('Hike');
    final counter = CounterCubit(12);
    await tester.pumpWidget(MaterialApp(home:
      ProviderScope(overrides: [day.overrideWith((ref) => 'today')], child:
        ChangeNotifierProvider.value(value:shelf, child:
          BlocProvider.value(value:counter, child:const app.FeedPage())))));
    final request = command(host, tester, 'Feed', 'shelf');
    expect(host.dispatch(request, request['view']), isTrue);
    await tester.pumpAndSettle();
    expect(find.text('Hike 12 today'), findsOneWidget);
    expect(tester.takeException(), isNull);
    expect(host.dispatch({'ticket': ticket, 'revert':true}, null), isTrue);
    await tester.pumpAndSettle();
    expect(counter.isClosed, isFalse);
    expect(find.text('Feed'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
    await counter.close();
    shelf.dispose();
  });

  testWidgets('missing parent state returns to ordinary navigation', (tester) async {
    final host = SceneHost();
    await tester.pumpWidget(const MaterialApp(home: app.FeedPage()));
    final request = command(host, tester, 'Feed', 'shelf');
    expect(host.dispatch(request, request['view']), isFalse);
    expect(find.text('Feed'), findsOneWidget);
  });
}
"""


PROBE = r"""
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:ui' show AppLifecycleState;
import 'package:flutter_test/flutter_test.dart';
import 'package:scene_smoke/appcapture_studio_entry.dart' as wrapper;

void main() {
  testWidgets('unmodified Debug entry binds a private view, opens and withdraws a real scene', (tester) async {
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    final cache = Directory.systemTemp;
    expect(cache.absolute.path, Platform.environment['ACS_TEST_CACHE']);
    await tester.runAsync(wrapper.main);
    try {
      await tester.pumpAndSettle();
      expect(find.text('Feed'), findsOneWidget);
      const ticket = '12341234123412341234123412341234';
      Future<Object> post(String action, Map payload) async {
        final request = File('${cache.path}/acs_$action.req');
        final output = File('${cache.path}/acs_$action.json');
        request.writeAsStringSync(jsonEncode(payload));
        await tester.runAsync(() async {
          for (var i=0; i<40 && request.existsSync(); i++) {
            await Future<void>.delayed(const Duration(milliseconds: 50));
          }
        });
        expect(request.existsSync(), isFalse);
        return jsonDecode(output.readAsStringSync()) as Object;
      }

      final view = await post('view', {}) as List;
      final origin = view.firstWhere((r) => r['label']=='Feed')['host'] as Map;
      Future<void> send(Map action) async {
        final result = await post('edit', {'scene': action, 'token': 'smoke',
            'expires': DateTime.now().millisecondsSinceEpoch + 4000}) as Map;
        expect(result['token'], 'smoke');
        expect(result['applied'], isTrue, reason: 'request $action returned $result');
        await tester.pumpAndSettle();
      }

      await send({...origin, 'target': 'detail', 'ticket': ticket});
      expect(find.text('River walk 42'), findsOneWidget);
      final detail = await post('view', {}) as List;
      expect(detail.any((r) => r['host']?['ticket']==ticket && r['owners'].contains('DetailPage')), isTrue);
      await send({'revert': true, 'ticket': ticket});
      expect(find.text('Feed'), findsOneWidget);
      // Exercise the live bar after withdrawing an overlay, using the same
      // single-use observation and command fields as Device.select_tab.
      var selected = 0;
      for (final next in [1, 3, 2, 0]) {
        final snapshot = await post('view', {}) as List;
        final available = snapshot.where((r) => r['tab']?['index'] == next);
        expect(available, isNotEmpty, reason: 'tab $next is unavailable');
        final tab = available.first['tab'] as Map;
        expect(tab['selected'], selected);
        final result = await post('edit', {'tab': {...tab, 'bar':'NavigationBar'}, 'token': 'tab',
            'expires': DateTime.now().millisecondsSinceEpoch + 4000}) as Map;
        expect(result['applied'], isTrue);
        await tester.pumpAndSettle();
        const labels = ['Feed', 'History body', 'Library body', 'Highlights body'];
        final visible = await post('view', {}) as List;
        expect(visible.any((r) => r['label'] == labels[next]), isTrue);
        expect(visible.any((r) => r['label'] == labels[selected]), isFalse);
        selected = next;
      }
      final rows = await post('view', {}) as List;
      final control = rows.firstWhere((r) => r['label']=='enabled:Read more');
      expect(control['page'], isA<Map>(), reason: 'missing callback on $control');
      final callback = control['page'] as Map;
      expect(callback['control'], isA<int>());
      final opened = await post('edit', {'page': callback, 'token':'bound',
          'expires': DateTime.now().millisecondsSinceEpoch + 4000}) as Map;
      expect(opened['applied'], isTrue);
      await tester.pumpAndSettle();
      expect(find.text('Article Read more'), findsOneWidget);
      expect(tester.takeException(), isNull);
    } finally {
      wrapper.disposeCapture();
    }
  });
}
"""


def fixture(root, state=False, *, tabs=False):
    (root / "lib").mkdir()
    (root / "test").mkdir()
    spec = PUBSPEC
    if state:
        spec = spec.replace("dev_dependencies:", """  provider: ^6.1.2
  flutter_bloc: ^9.0.0
  flutter_riverpod: ^2.6.1
  shared_preferences: ^2.5.2
dev_dependencies:""")
        (root / "lib/state.dart").write_text(STATE, encoding="utf-8")
    app = APP.replace("home: FeedPage()", "home: TrialShell()") + TABS if tabs else APP
    (root / "lib/main.dart").write_text(app, encoding="utf-8")
    (root / "pubspec.yaml").write_text(spec, encoding="utf-8")
    for cmd in [["init", "-q"], ["add", "--", "lib", "pubspec.yaml"],
                ["-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "sample"]]:
        subprocess.run(["git", *cmd], cwd=root, check=True)
    return dict(build.source_info(root), mode="source", scene_mode=True)


def sample(config, state):
    catalog = scene_context.catalog(config)
    candidates = {e["page"]: e for e in catalog["pages"]}
    pages = [dict(target="detail", id=candidates["DetailPage"]["id"],
                  values=dict(entry=dict(title="River walk", score=42)))]
    records = []
    if state:
        pages.append(dict(target="shelf", id=candidates["ShelfPage"]["id"], values={}))
        records.append(dict(id=catalog["records"][0]["id"], key="walk", values={"value": "River walk"}))
    targets = [dict(id=key, title=title, evidence=source, ready=[f"widget:{title}"],
                    steps=[dict(kind="tap", label=title, before=["Feed"], expect=[f"widget:{title}"])])
               for key, title, source in [("detail", "DetailPage", "lib/main.dart"), ("shelf", "ShelfPage", "lib/state.dart"),
                                          ("reports", "ReportsPage", "lib/main.dart"), ("feed", "FeedPage", "lib/main.dart")]]
    config.update(recipe=Recipe(targets=targets).model_dump(), scene_context=dict(pages=pages, records=records))
    return config


def write_test(root, state):
    config = sample(fixture(root, state, tabs=True), state)
    files, meta = scene_context.adapter(config, build.WRAPPER)
    assert set(meta["pages"]) == ({"detail", "shelf"} if state else {"detail"}), meta
    assert meta["storage"] == (["shared_preferences"] if state else []), meta
    for name, data in files.items():
        (root / name).write_bytes(data)
    (root / build.ADAPTER).write_text(build.DEFAULT_ADAPTER, encoding="utf-8")
    manifest, routes = scene_routes.for_build(root)
    assert routes == ["ArticlePage"], routes
    (root / "test/direct_test.dart").write_text(COMMON + TEST, encoding="utf-8")
    (root / "test/probe_test.dart").write_text(PROBE, encoding="utf-8")
    if state:
        imports, tests = STATE_TEST.split("void main()", 1)
        (root / "test/state_test.dart").write_text(imports + COMMON + "void main()" + tests, encoding="utf-8")


    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", action="store_true", help="Also resolve and exercise Provider, Bloc, Riverpod and preferences")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    sdk = os.environ.get("APPCAPTURE_FLUTTER_SDK")
    flutter = str(Path(sdk).resolve() / "bin" / ("flutter.bat" if os.name == "nt" else "flutter")) if sdk else shutil.which("flutter")
    if not flutter:
        raise SystemExit("Set APPCAPTURE_FLUTTER_SDK to a Flutter SDK root")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        manifest = write_test(root, args.state)
        private = root / "probe-cache"
        private.mkdir()
        env = dict(os.environ, TMPDIR=str(private), TMP=str(private), TEMP=str(private), ACS_TEST_CACHE=str(private))
        for cmd in [["pub", "get"] + (["--offline"] if args.offline else []),
                    ["test", "--no-pub", "--reporter", "expanded", f"--dart-define=ACS_NAMED_PAGES={manifest}"]]:
            subprocess.run([flutter, "--no-version-check", *cmd], cwd=root, check=True, env=env, timeout=240)
