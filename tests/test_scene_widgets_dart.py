"""Optional offline Dart compilation test, run with python tests/test_scene_widgets_dart.py --dart PATH.

The in-memory dependency doubles exercise generated constructors, not Flutter's
renderer or plugin binaries. No application project or device is needed.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


PACKAGES = {
    "flutter/widgets.dart": """
class BuildContext {
  final Map<Type, Object> values;
  BuildContext(this.values);
}
class Widget { const Widget({Object? key}); }
class StatelessWidget extends Widget { const StatelessWidget({super.key}); }
class ChangeNotifier {}
""",
    "provider/provider.dart": """
import 'package:flutter/widgets.dart';
class Provider<T> {
  static T of<T>(BuildContext context, {required bool listen}) => context.values[T] as T;
}
class ChangeNotifierProvider<T extends ChangeNotifier> extends Widget {
  final T value;
  final Widget child;
  ChangeNotifierProvider.value({required this.value, required this.child});
}
""",
    "flutter_bloc/flutter_bloc.dart": """
import 'package:flutter/widgets.dart';
class Cubit<T> {}
class BlocProvider<T extends Cubit> extends Widget {
  final T value;
  final Widget child;
  BlocProvider.value({required this.value, required this.child});
  static T of<T extends Cubit>(BuildContext context, {required bool listen}) => context.values[T] as T;
}
""",
    "flutter_riverpod/flutter_riverpod.dart": """
import 'package:flutter/widgets.dart';
class ConsumerWidget extends Widget {}
class ProviderScope {
  static Object containerOf(BuildContext context, {required bool listen}) => context.values[Object]!;
}
class UncontrolledProviderScope extends Widget {
  final Object container;
  final Widget child;
  UncontrolledProviderScope({required this.container, required this.child});
}
""",
}
IMPORTS = """
import 'package:flutter/widgets.dart';
import 'package:provider/provider.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
"""
DASH = IMPORTS + """
class Books extends ChangeNotifier {}
class ShelfCubit extends Cubit<int> {}
class ShelfPage extends ConsumerWidget {
  final ShelfCubit shelf;
  ShelfPage({required this.shelf});
  Widget build(BuildContext context) {
    final store = Provider.of<Books>(context, listen: false);
    final cubit = BlocProvider.of<ShelfCubit>(context, listen: false);
    return Widget();
  }
}
"""
ENTRY = IMPORTS + r"""
import 'dashboard.dart';
import 'page.dart';
import 'scenes.dart';
void main() {
  final missing = BuildContext({});
  final books = Books(), shelf = ShelfCubit(), container = Object();
  final anchor = BuildContext({Books: books, ShelfCubit: shelf, Object: container});
  if (buildScene('unknown', anchor) != null || buildScene('shelf', missing) != null) {
    throw StateError('Unexpected scene without a valid route or ancestors');
  }
  final scope = buildScene('shelf', anchor) as UncontrolledProviderScope;
  final provider = scope.child as ChangeNotifierProvider<Books>;
  final bloc = provider.child as BlocProvider<ShelfCubit>;
  final view = bloc.child as ShelfPage;
  if (!identical(scope.container, container) || !identical(provider.value, books) ||
      !identical(bloc.value, shelf) || !identical(view.shelf, shelf)) {
    throw StateError('State was replaced');
  }
  final page = buildScene('trip', missing) as RoutePage;
  if (page.description != r'Today "bike" $ride' || page.trip.stops.last.minutes != 24 ||
      page.trip.mode.name != 'walk' || page.trip.day.month != 1 || page.trip.distance != 4.0) {
    throw StateError('Typed values changed');
  }
}
"""


def main():
    from studio.scene_widgets import discover, compile_widgets
    from test_scene_widgets import DATA, PAGE, VALUES

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dart", default=shutil.which("dart"))
    dart = parser.parse_args().dart
    if not dart:
        parser.error("Pass --dart /path/to/dart")
    files = {"lib/data.dart": DATA, "lib/dashboard.dart": DASH,
             "lib/page.dart": "import 'package:flutter/widgets.dart';\n" + PAGE}
    ids = {p["page"]: p["id"] for p in discover(files)}
    generated, accepted = compile_widgets(files, [
        dict(id=ids["ShelfPage"], target="shelf"),
        dict(id=ids["RoutePage"], target="trip", values=dict(VALUES, description='Today "bike" $ride')),
    ])
    if accepted != ["shelf", "trip"]:
        raise RuntimeError("Failed to compile all scenes")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for path, body in {**PACKAGES, **files, "lib/scenes.dart": generated, "lib/main.dart": ENTRY}.items():
            file = root / path
            file.parent.mkdir(exist_ok=True)
            file.write_text(body, encoding="utf-8")
        packages = [dict(name=p.parent.name, rootUri=p.parent.as_uri() + "/", languageVersion="3.0")
                    for p in map(root.joinpath, PACKAGES)]
        config = root / "package_config.json"
        config.write_text(json.dumps(dict(configVersion=2, packages=packages)), encoding="utf-8")
        subprocess.run([Path(dart).resolve(), f"--packages={config}", root / "lib/main.dart"], check=True,
                       cwd=root, timeout=30, env={**os.environ, "DART_SUPPRESS_ANALYTICS": "true"})
        print("PASS: typed scene, shared ancestors and missing dependency fallback")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    main()
