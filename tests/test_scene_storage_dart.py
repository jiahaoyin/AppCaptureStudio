"""Optional offline Dart execution check. Invoke as a script, outside unittest discovery.

APPCAPTURE_FLUTTER_SDK=/path/to/flutter python tests/test_scene_storage_dart.py

All package imports use isolated in-memory doubles. This checks generated Dart,
state transitions and handle ownership, not a plugin's native Android bindings.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


DOUBLES = {
    "flutter/foundation.dart": """
const kDebugMode = true;
void debugPrint(String? s) { print(s); }
""",
    "shared_preferences/shared_preferences.dart": """
class SharedPreferences {
  static final values = <String, Object>{'totalNotes': 7};
  static Future<SharedPreferences> getInstance() async => SharedPreferences();
  bool containsKey(String k) => values.containsKey(k);
  Future<bool> setStringList(String k, List<String> v) async { values[k] = v; return true; }
  Future<bool> setInt(String k, int v) async { values[k] = v; return true; }
}
""",
    "app/data/sql.dart": """
class NotesDatabase {
  static final instance = NotesDatabase();
  final rows = <Map<String, Object?>>[];
  Future<NotesDatabase> get database async => this;
  Future<T> transaction<T>(Future<T> Function(NotesDatabase) action) => action(this);
  Future<List<Map<String, Object?>>> query(String name, {required int limit, List<String>? columns,
      String? where, List<Object?>? whereArgs}) async => name == 'sqlite_master' ? [] : rows;
  Future<int> insert(String name, Map<String, Object?> data) async { rows.add(data); return 1; }
}
""",
    "drift/drift.dart": """
class Value<T> {
  final T value;
  const Value(this.value);
}
""",
    "app/data/drift.dart": """
import 'package:drift/drift.dart';
class NotesCompanion {
  NotesCompanion({required Value<String> title, required Value<DateTime> due, required Value<bool> done});
}
class NotesDatabase {
  static final rows = <NotesCompanion>[];
  static int closed = 0;
  final notes = Object();
  Future<T> transaction<T>(Future<T> Function() action) => action();
  NotesDatabase select(Object table) => this;
  void limit(int n) {}
  Future<List<NotesCompanion>> get() async => rows;
  NotesDatabase into(Object table) => this;
  Future<int> insert(NotesCompanion item) async { rows.add(item); return 1; }
  Future<void> close() async { closed++; }
}
""",
    "app/data/hive.dart": """
class Note {
  final String title;
  final int pages;
  Note({required this.title, required this.pages});
}
class NoteAdapter { int get typeId => 3; }
""",
    "hive_flutter/hive_flutter.dart": """
final Hive = HiveInterface();
extension FlutterInit on HiveInterface { Future<void> initFlutter() async {} }
class HiveInterface {
  final rows = <String, List<Object?>>{};
  final handles = <String>{};
  int registrations = 0;
  bool isAdapterRegistered(int id) => id == 3 && registrations != 0;
  void registerAdapter(Object a) { if (++registrations > 1) throw StateError('duplicate registration'); }
  bool isBoxOpen(String name) => handles.contains(name);
  Future<Box<T>> openBox<T>(String name) async {
    if (!handles.add(name)) throw StateError('already open');
    rows.putIfAbsent(name, () => []);
    return Box<T>(name);
  }
}
class Box<T> {
  final String name;
  Box(this.name);
  bool get isEmpty => Hive.rows[name]!.isEmpty;
  Future<void> addAll(Iterable<T> rows) async { Hive.rows[name]!.addAll(rows); }
  Future<void> close() async { Hive.handles.remove(name); }
}
""",
    "app/data/isar.dart": """
class Note {
  int id = -1;
  late String title;
  DateTime? due;
}
const NoteSchema = 1;
""",
    "path_provider/path_provider.dart": """
import 'dart:io';
Future<Directory> getApplicationDocumentsDirectory() async => Directory.current;
""",
    "isar/isar.dart": """
class Isar {
  static final rows = <Object?>[];
  static Isar? live;
  static Isar? getInstance() => live;
  static Future<Isar> open(List<int> schemas, {required String directory}) async => live = Isar();
  Items<T> collection<T>() => Items<T>();
  Future<T> writeTxn<T>(Future<T> Function() action) => action();
  Future<bool> close() async { live = null; return true; }
}
class Items<T> {
  Future<int> count() async => Isar.rows.length;
  Future<List<int>> putAll(List<T> values) async { Isar.rows.addAll(values); return [1]; }
}
""",
    "app/main.dart": """
import 'storage.dart';
import 'data/sql.dart' as sql;
import 'data/drift.dart' as drift;
import 'data/hive.dart' as models;
import 'package:hive_flutter/hive_flutter.dart';
import 'package:isar/isar.dart';
import 'package:shared_preferences/shared_preferences.dart';
Future<void> main() async {
  for (var i = 0; i < 2; ++i) {
    await prepareStorage();
    if (!Hive.isAdapterRegistered(3)) Hive.registerAdapter(models.NoteAdapter());
    if (Hive.registrations != 1 || Hive.handles.isNotEmpty ||
        Hive.rows['notes']!.length != 1 || Hive.rows['bookmarks']!.length != 1) {
      throw StateError('Hive adapter or handle ownership');
    }
    if (sql.NotesDatabase.instance.rows.length != 2 ||
        sql.NotesDatabase.instance.rows.first['title'] != r"Today's $5") {
      throw StateError('SQL cache or string literal');
    }
    if (SharedPreferences.values['totalNotes'] != 7 ||
        (SharedPreferences.values['recentBooks'] as List).single != '读书') {
      throw StateError('preference overwrite');
    }
    if (drift.NotesDatabase.rows.length != 1 || drift.NotesDatabase.closed != i+1 ||
        Isar.rows.length != 1 || Isar.getInstance() != null) {
      throw StateError('transaction or owned-handle cleanup');
    }
  }
}
""",
}


def generate():
    from studio import scene_storage
    import test_scene_storage as fixtures

    files = {
        f"lib/data/{name}.dart": getattr(fixtures, name.upper())
        for name in ("drift", "hive", "isar", "prefs")
    }
    files["lib/data/sql.dart"] = fixtures.SQLITE
    files["pubspec.yaml"] = fixtures.sources("", "shared_preferences", "hive_flutter", "sqflite",
                                              "isar", "path_provider", "drift")["pubspec.yaml"]
    rows = {
        ("sqflite", "notes"): [dict(title="Today's $5"), dict(title="Reading", rating=4.5)],
        ("drift", "Notes"): [dict(title="Read more", due="2027-01-01", done=False)],
        ("hive", "notes"): [dict(title="Book", pages=123)],
        ("hive", "bookmarks"): [dict(value="Favorites")],
        ("isar", "Note"): [dict(title="Tasks", due="2027-03-05T09:00:00Z")],
        ("shared_preferences", "recentBooks"): [dict(value=["读书"])],
        ("shared_preferences", "totalNotes"): [dict(value=99)],
    }
    selections = [dict(id=p["id"], values=v) for p in scene_storage.discover(files)
                  for v in rows[p["backend"], p["name"]]]
    module, ids = scene_storage.compile_seed(files, selections)
    if len(ids) != len(rows):
        raise RuntimeError(f"Generated only {len(ids)} of {len(rows)} expected storage adapters")
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dart", help="Path to the Dart executable")
    args = parser.parse_args()
    flutter = os.environ.get("APPCAPTURE_FLUTTER_SDK")
    relative = "bin/cache/dart-sdk/bin/dart" + (".exe" if os.name == "nt" else "")
    executable = args.dart or (Path(flutter) / relative if flutter else shutil.which("dart"))
    if not executable:
        parser.error("Supply --dart or APPCAPTURE_FLUTTER_SDK")
    dart = Path(shutil.which(str(executable)) or executable).resolve()
    with TemporaryDirectory() as tmp:
        base = Path(tmp)
        packages = {}
        for name, text in {**DOUBLES, "app/storage.dart": generate()}.items():
            path = base / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            package = name.split("/")[0]
            packages[package] = dict(name=package, rootUri=(base / package).as_uri() + "/", languageVersion="3.0")
        config = base / "package_config.json"
        config.write_text(json.dumps(dict(configVersion=2, packages=list(packages.values()))), encoding="utf-8")
        subprocess.run([dart, f"--packages={config}", base / "app/main.dart"], check=True, cwd=base, timeout=45,
                       env={**os.environ, "DART_SUPPRESS_ANALYTICS": "true"})
        print("PASS: 5 offline storage backends, 7 bindings, 2 consecutive runs")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    main()
