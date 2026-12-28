"""Offline examples of allow-listed Dart storage bindings and rejected inputs."""
import sqlite3
from unittest import TestCase

from studio import scene_storage as storage


def sources(text, *deps):
    return {
        "lib/data/store.dart": text,
        "pubspec.yaml": "name: sample\ndependencies:\n" + "".join(f"  {dep}: any\n" for dep in deps),
    }


SQLITE = """
import 'package:sqflite/sqflite.dart';
class NotesDatabase {
  static final NotesDatabase instance = NotesDatabase._();
  NotesDatabase._();
  Database? _db;
  static const String _table = 'notes';
  Future<Database> get database async {
    return _db ??= await openDatabase('notes.db', version: 1, onCreate: (db, version) async {
      await db.execute('''CREATE TABLE IF NOT EXISTS $_table (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        rating REAL, done INTEGER NOT NULL DEFAULT 0
      )''');
    });
  }
}
"""

DRIFT = """
import 'package:drift/drift.dart';
part 'store.g.dart';
class Notes extends Table {
  IntColumn get id => integer().autoIncrement()();
  TextColumn get title => text()();
  BoolColumn get done => boolean().nullable()();
  DateTimeColumn get due => dateTime()();
}
@DriftDatabase(tables: [Notes])
class NotesDatabase extends _$NotesDatabase {
  NotesDatabase() : super(_openConnection());
  @override int get schemaVersion => 1;
}
"""

ISAR = """
import 'package:isar/isar.dart';
import 'package:path_provider/path_provider.dart';
part 'store.g.dart';
@collection
class Note {
  Id id = Isar.autoIncrement;
  late String title;
  DateTime? due;
}
Future<Isar> open() async {
  final dir = await getApplicationDocumentsDirectory();
  return Isar.open([NoteSchema], directory: dir.path);
}
"""

HIVE = """
import 'package:hive_flutter/hive_flutter.dart';
part 'store.g.dart';
@HiveType(typeId: 3)
class Note extends HiveObject {
  @HiveField(0) final String title;
  @HiveField(1) final int pages;
  Note({required this.title, required this.pages});
}
Future<void> open() async {
  await Hive.initFlutter();
  if (!Hive.isAdapterRegistered(3)) Hive.registerAdapter(NoteAdapter());
  await Hive.openBox<Note>('notes');
  await Hive.openBox<String>('bookmarks');
}
"""

PREFS = """
import 'package:shared_preferences/shared_preferences.dart';
Future<void> init() async {
  final prefs = await SharedPreferences.getInstance();
  const recent = 'recentBooks';
  final books = prefs.getStringList(recent);
  final count = prefs.getInt('totalNotes');
  final logged = prefs.getBool('login');
  final raw = prefs.getString('userToken');
  prefs.setBool('hasAcceptedTerms', false);
  final paid = prefs.getBool('isPremium');
  final auth = prefs.getString('notes_session');
  final fake = another.getString('draft');
  final ambiguous = prefs.getInt('savedItems');
  prefs.setString('savedItems', '[]');
  // prefs.getString('tasks');
  print("prefs.getString('unreadBooks')");
}
"""


class StorageTest(TestCase):
    def build(self, app, *values):
        plans = storage.discover(app)
        self.assertEqual(len(plans), 1, plans)
        plan = plans[0]
        code, ids = storage.compile_seed(app, [dict(id=plan["id"], values=value) for value in values])
        self.assertEqual(ids, [plan["id"]])
        self.assertIn("if (!kDebugMode) return;", code)
        self.assertIn("catch (_)", code)
        return plan, code

    def test_sqflite_uses_existing_handle_only_and_one_transaction_for_empty_table(self):
        app = sources(SQLITE, "sqflite")
        plan, code = self.build(app, dict(title="Walking", done=0), dict(title="Reading", rating=4.5))
        self.assertEqual(plan["fields"], {"title": "String", "rating": "double", "done": "int"})
        self.assertEqual(plan["required"], ["title"])
        self.assertIn("import 'data/store.dart'", code)
        self.assertIn("await store0.NotesDatabase.instance.database;", code)
        self.assertEqual(code.count("await db.transaction"), 1)
        self.assertEqual(code.count("await tx.insert('notes'"), 2)
        self.assertIn("if ((await tx.query('notes', limit: 1)).isNotEmpty) return;", code)
        self.assertIn("whereArgs: ['trigger', 'notes']", code)
        for unexpected in ("db.close", "rawInsert", "execute(", "delete", "replace", "CREATE TABLE"):
            self.assertNotIn(unexpected, code)

    def test_sqlite_column_types_can_be_inserted_into_the_real_schema(self):
        schema = SQLITE.split("'''")[1].replace("$_table", "notes")
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute(schema)
        app = sources(SQLITE, "sqflite")
        plan = storage.discover(app)[0]
        values = {"title": "Reading", "rating": 4.5}
        self.assertLessEqual(set(plan["required"]), values.keys())
        db.execute("INSERT INTO notes (title, rating) VALUES (:title, :rating)", values)
        self.assertEqual(db.execute("SELECT title, rating, done FROM notes").fetchall(), [("Reading", 4.5, 0)])

    def test_static_sqflite_cache_is_borrowed_without_reopening_or_closing_it(self):
        text = SQLITE.replace("Database? _db", "static Database? _db").replace(
            "Future<Database> get", "static Future<Database> get")
        _, code = self.build(sources(text, "sqflite"), dict(title="Reading"))
        self.assertIn("await store0.NotesDatabase.database;", code)
        self.assertNotIn("openDatabase(", code)
        self.assertNotIn("close(", code)
        self.assertNotIn(".instance.", code)
        factory = SQLITE.replace("instance =", "_instance =").replace(
            "NotesDatabase._();\n  Database?", "NotesDatabase._();\n  factory NotesDatabase() => _instance;\n  Database?")
        _, code = self.build(sources(factory, "sqflite"), dict(title="Walking"))
        self.assertIn("await store0.NotesDatabase().database;", code)
        self.assertNotIn("close(", code)

    def test_skip_unsafe_or_unsupported_schema_and_owner(self):
        for old, new in [("title", "password"), ("title", "user_id"), ("notes", "credentials"),
                         ("title TEXT", "title BLOB"), ("$_table", "$unresolved"),
                         ("rating REAL", "rating REAL REFERENCES users(id)"), ("onCreate", "onUpgrade"),
                         ("instance", "_instance"), ("get database", "get _database"),
                         ("version: 1", "version: 1, onDowngrade: onDatabaseDowngradeDelete")]:
            with self.subTest(new=new):
                self.assertEqual(storage.discover(sources(SQLITE.replace(old, new), "sqflite")), [])
        self.assertEqual(storage.discover(sources(SQLITE, "drift")), [])

    def test_sqflite_named_creation_callback_and_unrelated_ddl(self):
        app = sources(SQLITE.replace("onCreate: (db, version) async {", """onCreate: _create);
          }
          Future<void> _create(Database db, int version) async {""").replace("    });", "    "), "sqflite")
        self.assertEqual([p["name"] for p in storage.discover(app)], ["notes"])
        for old, new in [("db.execute", "other.execute"), ("onCreate:", "onConfigure:")]:
            self.assertEqual(storage.discover(sources(SQLITE.replace(old, new), "sqflite")), [])

    def test_drift_uses_companions_and_closes_only_its_own_connection(self):
        app = sources(DRIFT, "drift")
        _, code = self.build(app, dict(title="Reading", done=False, due="2027-02-18"))
        self.assertIn("db.into(db.notes).insert(store1.NotesCompanion(", code)
        self.assertIn("done: store0.Value(false)", code)
        self.assertIn("due: store0.Value(DateTime.parse(", code)
        self.assertIn("await db.close()", code)
        self.assertIn("..limit(1)", code)
        self.assertNotIn("id:", code)
        self.assertFalse(storage.discover(sources(DRIFT.replace("text()", "blob()"), "drift")))
        defaults = DRIFT.replace("dateTime()()", "dateTime().withDefault(currentDateAndTime)()")
        defaults = defaults.replace("text()()", "text().withLength(min: 1, max: 50)()")
        app = sources(defaults.replace("tables: [Notes]", "tables: [Notes], daos: [NotesDao]"), "drift")
        plan, _ = self.build(app, dict(title="Reading"))
        self.assertEqual(plan["required"], ["title"])

    def test_isar_preserves_schema_set_and_requires_auto_id(self):
        app = sources(ISAR, "isar", "path_provider")
        plan, code = self.build(app, dict(title="Reading", due="2027-02-18T05:03:00Z"))
        self.assertEqual(plan["required"], ["title"])
        self.assertIn("getApplicationDocumentsDirectory()", code)
        self.assertIn("open([store2.NoteSchema], directory: dir.path)", code)
        self.assertIn("await db.writeTxn", code)
        self.assertIn("if (await items.count() == 0)", code)
        self.assertIn("store2.Note()..title =", code)
        self.assertIn("await db.close()", code)
        for old, new in [("NoteSchema", "NoteSchema,UnknownSchema"), ("Isar.autoIncrement", "1"),
                         ("dir.path", "somewhereElse"), ("late String", "@Index(unique: true) late String")]:
            self.assertFalse(storage.discover(sources(ISAR.replace(old, new), "isar", "path_provider")))

    def test_isar_community_reuses_the_project_entrypoint(self):
        for filename in ("isar.dart", "isar_community.dart"):
            uri = "package:isar_community/" + filename
            app = sources(ISAR.replace("package:isar/isar.dart", uri), "isar_community", "path_provider")
            _, code = self.build(app, dict(title="Reading"))
            self.assertIn(f"import '{uri}' as store0;", code)
            self.assertNotIn("package:isar/", code)
        app = sources(ISAR.replace("package:isar/isar.dart", "package:isar_community/src/internal.dart"),
                      "isar_community", "path_provider")
        self.assertFalse(storage.discover(app))

    def test_hive_models_require_guarded_registration_and_empty_box(self):
        app = sources(HIVE, "hive_flutter")
        plans = {plan["name"]: plan for plan in storage.discover(app)}
        self.assertEqual(set(plans), {"notes", "bookmarks"})
        data = [dict(id=plans["notes"]["id"], values={"title": "Today", "pages": 4}),
                dict(id=plans["bookmarks"]["id"], values={"value": "Read more"})]
        code, ids = storage.compile_seed(app, data)
        self.assertEqual(len(ids), 2)
        self.assertIn("isAdapterRegistered(3)", code)
        self.assertIn("if (adapter.typeId != 3)", code)
        self.assertIn("store1.Note(title:", code)
        self.assertIn(".openBox<store1.Note>('notes')", code)
        self.assertIn(".openBox<String>('bookmarks')", code)
        self.assertEqual(code.count("if (box.isEmpty) await box.addAll("), 2)
        self.assertEqual(code.count("await box.close();"), 2)
        unguarded = HIVE.replace("if (!Hive.isAdapterRegistered(3)) ", "")
        self.assertEqual([x["name"] for x in storage.discover(sources(unguarded, "hive_flutter"))], ["bookmarks"])
        self.assertFalse(storage.discover(sources(HIVE.replace("initFlutter()", "initFlutter('path')"), "hive_flutter")))

    def test_hive_refuses_registration_conflicts_in_other_entrypoints(self):
        for call in ["Hive.registerAdapter(NoteAdapter());", "Hive.registerAdapter<Note>(NoteAdapter());",
                     "Hive..registerAdapter(NoteAdapter());", "Hive.registerAdapters();",
                     "if (!Hive.isAdapterRegistered(8)) Hive.registerAdapter(NoteAdapter());",
                     "if (!Hive.isAdapterRegistered(3)) Hive.registerAdapter(OtherAdapter());"]:
            app = sources(HIVE, "hive_flutter")
            app["lib/main.dart"] = f"void main() {{ {call} }}"
            with self.subTest(call=call):
                self.assertEqual([p["name"] for p in storage.discover(app)], ["bookmarks"])

    def test_runtime_failure_does_not_skip_remaining_groups_or_claim_success(self):
        app = sources(PREFS, "shared_preferences")
        plans = {p["name"]: p for p in storage.discover(app)}
        code, ids = storage.compile_seed(app, [
            dict(id=plans["recentBooks"]["id"], values={"value": ["Books"]}),
            dict(id=plans["totalNotes"]["id"], values={"value": 3}),
        ])
        self.assertEqual(len(ids), 2)
        self.assertEqual(code.count("failed = true;"), 2)
        self.assertLess(code.index("await _prepare1();"), code.index("if (failed) throw StateError("))
        self.assertNotIn("Books']", code)

    def test_preferences_accept_only_bound_unambiguous_content_keys(self):
        app = sources(PREFS, "shared_preferences")
        plans = {plan["name"]: plan for plan in storage.discover(app)}
        self.assertEqual(set(plans), {"recentBooks", "totalNotes"})
        self.assertEqual(plans["recentBooks"]["fields"], {"value": "List<String>"})
        self.assertFalse(plans["recentBooks"]["multiple"])
        value = "it's $sample'); await db.delete('rows'); //"
        key = plans["recentBooks"]["id"]
        selection = dict(id=key, values={"value": [value, "读书笔记"]})
        code, ids = storage.compile_seed(app, [selection, dict(id="untrusted", values={})])
        self.assertEqual(ids, [key])
        self.assertNotIn("delete", code)
        self.assertNotIn("sample", code)
        self.assertIn("if (!store.containsKey('recentBooks'))", code)
        self.assertIn("setStringList('recentBooks', <String>[", code)
        self.assertEqual(storage.compile_seed(app, [selection, selection])[1], [])

    def test_strings_expected_to_contain_structured_data_are_not_seeded_as_plain_text(self):
        app = sources(PREFS.replace("getStringList(recent)", "getString(recent)") + """
        void decode(String books) { jsonDecode(books); }
        """, "shared_preferences")
        self.assertEqual([p["name"] for p in storage.discover(app)], ["totalNotes"])
        app = sources(HIVE + "void decode(String books) { json.decode(books); }", "hive_flutter")
        self.assertEqual([p["name"] for p in storage.discover(app)], ["notes"])

    def test_reject_stale_capabilities_and_any_invalid_row_in_a_group(self):
        app = sources(SQLITE, "sqflite")
        key = storage.discover(app)[0]["id"]
        good = dict(id=key, values={"title": "Reading"})
        for extras in ({"done": True}, {"rating": float("nan")}, {"rating": float("inf")},
                       {"done": 1.2}, {"title": []}, {"title": ""}, {"title": '{"token":"abc"}'},
                       {"title": "x" * 513}, {"title": "file:///data/local/tmp"}, {"done": 2**60},
                       {"title": "Bearer fake-credential"}, {"title": "apiKey = example"},
                       {"other": True}, {"id": 2}, {"title);DROP": 1}):
            bad = dict(id=key, values={"title": "Reading", **extras})
            self.assertEqual(storage.compile_seed(app, [good, bad])[1], [], extras)
        for bad in ([good] * 21, [dict(good, sql="DROP TABLE notes")], [dict(id=key, values={"done": 1})]):
            self.assertEqual(storage.compile_seed(app, bad)[1], [])
        changed = sources(SQLITE.replace("rating REAL", "rating INTEGER"), "sqflite")
        self.assertEqual(storage.compile_seed(changed, [good])[1], [])
