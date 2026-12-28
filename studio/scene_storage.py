"""Discover a small, append-only set of Dart storage operations in a fixed source tree.

The model sees column names and types, never executable templates. Build time
repeats discovery and only the resulting private bindings can emit Dart.
"""
import base64
import hashlib
import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

import yaml


_NAME = r"[a-zA-Z][a-zA-Z0-9_]{0,63}"
_KEY = r"[a-zA-Z][a-zA-Z0-9_.:-]{0,79}"
_TYPES = r"String|int|double|bool|DateTime"
_DENY = re.compile(
    r"token|auth(?!or(?:name)?$)|passw|pinCode|secret|apiKey|credential|encryption|secure|biometric|"
    r"login|logout|signIn|loggedIn|register|cookie|session|account|profile|userId|admin|license|"
    r"signature|passcode|private|unlock|signUp|userName|identity|proEnabled|proVersion|proActive|"
    r"member|entitlement|paid|premium|purchase|trial|subscription|paywall|billing|payment|wallet|creditCard|"
    r"permission|consent|agreement|privacy|terms|policy|accept|grant|access|onboard|welcome|intro|"
    r"firstLaunch|firstRun|tutorial|coach|tracking|analytics|deviceId|phone|eMail|address|passport|"
    r"config|settings|flags|endpoint|webhook|remote|syncQueue|outbox|command|debug|reviewMode|"
    r"path$|url$|uri$|"
    r"(?:^|is)(?:pro$|vip|root|staff|enabled|unlocked)|^(?:pin|uid|role|key|url|uri|path|file|jwt|otp)$", re.I,
)
# A preference has no table schema. Restrict it to recognisable content keys.
_CONTENT = re.compile(
    r"items?|entries|notes?|tasks?|todos?|drafts?|titles?|books?|history|recent|favou?rites?|"
    r"bookmarks?|records?|projects?|journals?|lists?|samples?|habits?|goals?|tags?|categories|"
    r"events?|reminders?|recipes?|saved|playlists?|cards?|labels?|documents?|collections?",
    re.I,
)
_PATH = re.compile(r"lib/(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+\.dart")
_DECODE = re.compile(r"\b(?:json(?:Decode|\.decode)|base64Decode|DateTime\.parse|Uri\.parse|fromJson)\s*\(")
_SECRET_VALUE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY|(?:^|\s)Bearer\s+\S+|"
    r"\b(?:api[-_]?key|auth[-_]?token|password|secret|access[-_]?token)\s*[:=]", re.I,
)


def _safe(name):
    return not _DENY.search(re.sub(r"[_.:-]", "", name))


@dataclass
class _Unit:
    path: str
    text: str
    code: str
    pairs: dict
    constants: dict
    imports: set
    libraries: set

    def classes(self, pattern):
        for match in re.finditer(pattern + r"\s*\{", self.code):
            end = self.pairs.get(match.end() - 1)
            if end:
                yield match, self.code[match.end():end]


def _units(sources):
    from .planning import _NON_CODE, _dart_pairs

    budget = 8 * 1024 * 1024
    result = []
    for path in sorted(sources):
        text = sources[path]
        if not _PATH.fullmatch(path) or not isinstance(text, str) or len(text) > 1024 * 1024:
            continue
        budget -= len(text)
        if budget < 0:
            return []
        code = _NON_CODE.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), text)
        if re.search(r"\bpart\s+of\b", code):
            continue
        imports, libraries = set(), set()
        for match in re.finditer(r"\bimport\b", code):
            package = re.match(r"""\s*['"]package:([a-z_]+)/([\w./]+\.dart)['"]""", text[match.end():])
            if package:
                imports.add(package[1])
                libraries.add(f"package:{package[1]}/{package[2]}")
        constants = defaultdict(set)
        for match in re.finditer(r"\bconst\s+(?:String\s+)?(\w+)\s*=", code):
            value = re.match(rf"""\s*(['"])({_KEY})\1\s*;""", text[match.end():])
            constants[match[1]].add(value[2] if value else None)
        resolved = {k: next(iter(v)) for k, v in constants.items() if len(v) == 1 and None not in v}
        result.append(_Unit(path, text, code, _dart_pairs(code), resolved, imports, libraries))
    return result


def _key(unit, start):
    arg = re.match(rf"""\s*(?:(['"])({_KEY})\1|(\w+))\s*[,)]""", unit.text[start:])
    return (arg[2] or unit.constants.get(arg[3])) if arg else None


@dataclass
class _Binding:
    backend: str
    name: str
    source: str
    fields: dict
    required: list
    options: tuple

    def description(self):
        item = dict(backend=self.backend, name=self.name, source=self.source, fields=self.fields,
                    required=self.required, multiple=self.backend != "shared_preferences")
        proof = json.dumps([item, self.options], sort_keys=True).encode()
        return {"id": self.backend + "-" + hashlib.sha256(proof).hexdigest()[:16], **item}


def _preferences(units):
    reads = defaultdict(dict)
    encoded = set()
    for unit in units:
        if "shared_preferences" not in unit.imports:
            continue
        parsed = _DECODE.search(unit.code)
        receivers = set(re.findall(r"\bSharedPreferences\??\s+(\w+)", unit.code))
        receivers.update(re.findall(r"\b(\w+)\s*=\s*await\s+SharedPreferences\.getInstance\s*\(", unit.code))
        for call in re.finditer(r"\b(\w+)[!?]?\.(get|set)(StringList|String|Bool|Int|Double)\s*\(", unit.code):
            key = _key(unit, call.end())
            if (call[1] in receivers and key and _safe(key) and _CONTENT.search(key)):
                reads[key].setdefault(call[3], {})[call[2]] = unit.path
                if parsed and call[3].startswith("String"):
                    encoded.add(key)
    types = dict(String="String", StringList="List<String>", Bool="bool", Double="double", Int="int")
    for key, variants in reads.items():
        if len(variants) == 1 and key not in encoded:
            setter, proof = next(iter(variants.items()))
            if "get" in proof:
                yield _Binding("shared_preferences", key, proof["get"], {"value": types[setter]}, ["value"], (setter,))


def _sqlite_columns(ddl, constants):
    # Never execute the DDL. Only recognise plain, typed columns for Database.insert.
    ddl = re.sub(r"\$\{?(\w+)\}?", lambda m: constants.get(m[1], "?"), ddl)
    table = re.fullmatch(rf"\s*CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?({_NAME})\s*\(([^();]+)\)\s*;?\s*",
                         ddl, re.I)
    if not table or not _safe(table[1]):
        return
    fields, required = {}, []
    for column in table[2].split(","):
        match = re.fullmatch(
            rf"\s*({_NAME})\s+(INTEGER|TEXT|REAL)(\s+(?:NOT\s+NULL\s+)?PRIMARY\s+KEY(?:\s+AUTOINCREMENT)?)?"
            r"(\s+NOT\s+NULL)?(?:\s+UNIQUE)?(\s+DEFAULT\s+(?:-?\d+(?:\.\d+)?|''|NULL|CURRENT_TIMESTAMP))?\s*",
            column, re.I,
        )
        if not match or not _safe(match[1]):
            return
        name, kind, primary, not_null, default = match.groups()
        if primary:
            if kind.upper() != "INTEGER":
                return
            continue
        if name.lower() == "id" or name in fields:
            return
        fields[name] = {"INTEGER": "int", "TEXT": "String", "REAL": "double"}[kind.upper()]
        if not_null and not default:
            required.append(name)
    if fields:
        return table[1], fields, required


def _create_calls(unit, body, base):
    """Read DDL only from the actual onCreate callback's database parameter."""
    opening = re.search(r"\bopenDatabase\s*\(", body)
    if not opening:
        return
    start = base + opening.end()
    end = unit.pairs.get(start - 1, start)
    callback = re.search(r"\bonCreate\s*:\s*", unit.code[start:end])
    if not callback:
        return
    start += callback.end()
    reference = re.match(r"(\w+)\s*(?:,|$)", unit.code[start:end])
    if reference:
        method = re.search(rf"\b(?:Future(?:<void>)?|void)\s+{reference[1]}\s*\(", body)
        if not method:
            return
        start = base + method.end() - 1
    signature = re.match(r"\(\s*(?:Database\s+)?(\w+)\s*,\s*(?:int\s+)?\w+\s*\)\s*(?:async\s*)?\{", unit.code[start:])
    if not signature:
        return
    start += signature.end()
    end = unit.pairs.get(start - 1, start)
    for call in re.finditer(rf"\b{signature[1]}\.execute\s*\(", unit.code[start:end]):
        yield start + call.end()


def _sqlite(units):
    for unit in units:
        if "sqflite" not in unit.imports or len(re.findall(r"\bopenDatabase\s*\(", unit.code)) != 1:
            continue
        if re.search(r"\b(?:onUpgrade|onDowngrade|onOpen|deleteDatabase|onDatabaseDowngradeDelete)\b", unit.code):
            continue
        if re.search(r"\b(?:DROP\s+TABLE|CREATE\s+(?:TEMP\s+)?TRIGGER)\b", unit.text, re.I):
            continue
        for cls, body in unit.classes(rf"\bclass\s+({_NAME})"):
            owner = cls[1]
            getters = re.findall(rf"\b(static\s+)?Future\s*<Database>\s+get\s+({_NAME})\b", body)
            if len(getters) != 1 or not _safe(owner) or not _safe(getters[0][1]):
                continue
            static, getter = getters[0]
            prefix = owner
            if not static:
                single = re.search(rf"\bstatic\s+final\s+(?:{owner}\s+)?(instance|shared)\s*=\s*{owner}\b", body)
                if single:
                    prefix += "." + single[1]
                elif (re.search(rf"\bfactory\s+{owner}\(\s*\)\s*=>\s*_instance\s*;", body)
                      and re.search(rf"\bstatic\s+final\s+(?:{owner}\s+)?_instance\s*=\s*{owner}\._\w*\(\s*\)\s*;", body)):
                    prefix += "()"
                else:
                    continue
            for start in _create_calls(unit, body, cls.end()):
                end = unit.pairs.get(start - 1)
                if not end:
                    continue
                quoted = re.fullmatch(r"""\s*('{3}|"{3}|'|")([\s\S]{1,5000}?)\1\s*,?\s*""", unit.text[start:end])
                parsed = _sqlite_columns(quoted[2], unit.constants) if quoted else None
                if parsed:
                    table, fields, required = parsed
                    yield _Binding("sqflite", table, unit.path, fields, required, (prefix + "." + getter,))


def _drift(units):
    tables = defaultdict(list)
    for unit in units:
        if "drift" not in unit.imports:
            continue
        for match, body in unit.classes(rf"\bclass\s+({_NAME})\s+extends\s+Table"):
            fields, required = {}, []
            for statement in body.split(";"):
                if not statement.strip():
                    continue
                column = re.fullmatch(
                    rf"\s*(?:[A-Za-z]+Column|Column<\w+>)\s+get\s+({_NAME})\s*=>\s*"
                    r"(integer|text|dateTime|boolean|real)\(\)((?:\.(?:autoIncrement|nullable|unique)\(\)"
                    r"|\.withLength\(\s*(?:(?:min|max)\s*:\s*\d+\s*,?\s*){1,2}\)"
                    r"|\.withDefault\(\s*(?:currentDateAndTime|(?:const\s+)?Constant\([^()]*\))\s*\))*)\(\)\s*",
                    statement,
                )
                if not column or not _safe(column[1]):
                    break
                if "autoIncrement" in column[3]:
                    continue
                if column[1] == "id":
                    break
                fields[column[1]] = {"integer": "int", "text": "String", "dateTime": "DateTime",
                                     "boolean": "bool", "real": "double"}[column[2]]
                if "nullable" not in column[3] and "withDefault" not in column[3]:
                    required.append(column[1])
            else:
                if fields and _safe(match[1]):
                    tables[match[1]].append((fields, required))
    for unit in units:
        if "drift" not in unit.imports or re.search(r"\b(?:MigrationStrategy|onUpgrade|beforeOpen)\b", unit.code):
            continue
        pattern = (r"@DriftDatabase\s*\(\s*tables\s*:\s*\[([\w,\s]+)\]"
                   rf"(?:\s*,\s*(?:daos|views)\s*:\s*\[[\w,\s]*\])*\s*,?\s*\)\s*class\s+({_NAME})\s+extends\s+_\$\2")
        for cls, body in unit.classes(pattern):
            if not _safe(cls[2]) or not re.search(rf"\b{cls[2]}\s*\(\s*\)\s*:\s*super\(", body):
                continue
            for name in (item.strip() for item in cls[1].split(",")):
                if len(tables[name]) == 1:
                    fields, required = tables[name][0]
                    yield _Binding("drift", name, unit.path, fields, required, (cls[2],))


def _model(name, body, hive):
    """Accept only typed scalar fields and plain, side-effect-free constructors."""
    fields, required, arguments = {}, [], []
    auto_id = False
    for statement in body.split(";"):
        if not statement.strip():
            continue
        ctor = re.fullmatch(rf"\s*(?:const\s+)?{name}\s*\(\s*(?:\{{([^{{}}]+)\}})?\s*\)\s*", statement)
        if ctor:
            for arg in (ctor[1] or "").split(","):
                if not arg.strip():
                    continue
                param = re.fullmatch(rf"\s*(required\s+)?this\.({_NAME})\s*", arg)
                if not param:
                    return
                arguments.append(param[2])
                if param[1]:
                    required.append(param[2])
            continue
        if not hive and re.fullmatch(r"\s*Id\s+id\s*=\s*Isar\.autoIncrement\s*", statement):
            auto_id = True
            continue
        annotation = r"@HiveField\(\d+\)\s*" if hive else ""
        field = re.fullmatch(
            rf"\s*{annotation}(?:(?:late|final)\s+)?({_TYPES})(\?)?\s+({_NAME})"
            r"(\s*=\s*(?:false|true|\d+|DateTime\.now\(\))?)?\s*", statement,
        )
        if not field or not _safe(field[3]) or field[3] == "id":
            return
        fields[field[3]] = field[1]
        if not field[2] and not field[4]:
            required.append(field[3])
    if not arguments and re.search(r"\bfinal\b", body):
        return
    if fields and (hive or auto_id) and (not arguments or set(fields) == set(arguments)):
        return fields, sorted(set(required)), bool(arguments)


def _guarded_adapters(units):
    """An unguarded registration in main would fail after an early box open."""
    guarded = defaultdict(set)
    for unit in units:
        calls = list(re.finditer(r"\bregisterAdapters?\b", unit.code))
        if not calls:
            continue
        pattern = (rf"if\s*\(\s*!Hive\.isAdapterRegistered\(\s*(\d+)\s*\)\s*\)\s*\{{?\s*"
                   rf"Hive\.registerAdapter\(\s*({_NAME})Adapter\(\s*\)\s*\)\s*;")
        checks = list(re.finditer(pattern, unit.code))
        # Includes unrecognised cascade, generic, aliased and generated registrars.
        if len(calls) != len(checks):
            return {}
        for check in checks:
            guarded[check[1]].add(check[2])
    return guarded


def _hive(units, package):
    # Avoid adapter registration conflicts with an app's own main().
    models, boxes = defaultdict(list), defaultdict(dict)
    has_init = False
    for unit in units:
        if not unit.imports.intersection({package, package.removesuffix("_flutter")}):
            continue
        if re.search(r"\bHive\.(?:init\(|openLazyBox\b)", unit.code):
            return
        for init in re.finditer(r"\bHive\.initFlutter\s*\(", unit.code):
            end = unit.pairs.get(init.end() - 1)
            if not end or unit.text[init.end():end].strip():
                return
            has_init = True
        pattern = rf"@HiveType\(\s*typeId\s*:\s*(\d+)\s*\)\s*class\s+({_NAME})(?:\s+extends\s+HiveObject)?"
        for match, body in unit.classes(pattern):
            model = _model(match[2], body, True)
            if model and _safe(match[2]):
                models[match[2]].append((unit.path, *model, match[1]))
        for match in re.finditer(rf"\bHive\.openBox\s*(?:<({_NAME})>)?\s*\(", unit.code):
            name = _key(unit, match.end())
            if not name or not _safe(name):
                continue
            end = unit.pairs.get(match.end() - 1)
            args = unit.text[match.end():end]
            kind = match[1] if end and re.fullmatch(r"""\s*(?:['"][\w.:-]+['"]|\w+)\s*,?\s*""", args) else None
            if kind == "String" and _DECODE.search(unit.code):
                kind = None
            boxes[name][kind] = unit.path
    if not has_init:
        return
    guarded = _guarded_adapters(units)
    for name, types in boxes.items():
        if len(types) != 1 or None in types:
            continue
        kind, path = next(iter(types.items()))
        if kind in {"String", "int", "double", "bool", "DateTime"} and _CONTENT.search(name):
            yield _Binding("hive", name, path, {"value": kind}, ["value"], (package, kind, "", False, ""))
        elif len(models[kind]) == 1:
            model_path, fields, required, named, adapter = models[kind][0]
            if guarded.get(adapter) == {kind} and sum(kind in kinds for kinds in guarded.values()) == 1:
                yield _Binding("hive", name, path, fields, required, (package, kind, model_path, named, adapter))


def _isar(units, package):
    models = defaultdict(list)
    for unit in units:
        if package in unit.imports:
            for match, body in unit.classes(rf"@(?:collection|Collection\(\s*\))\s+class\s+({_NAME})"):
                model = _model(match[1], body, False)
                if model and _safe(match[1]):
                    models[match[1]].append((unit.path, *model))
    for unit in units:
        if not {package, "path_provider"} <= unit.imports:
            continue
        # Isar Community also ships the original isar.dart entrypoint. Reuse
        # the actual public import from the source that opened this database.
        imports = unit.libraries & {f"package:{package}/isar.dart", f"package:{package}/{package}.dart"}
        if len(imports) != 1:
            continue
        uri = next(iter(imports))
        for call in re.finditer(r"\bIsar\.open\(\s*\[([\w,\s]+)\]\s*,\s*directory\s*:\s*(\w+)\.path\s*,?\s*\)", unit.code):
            schemas = [s.strip() for s in call[1].split(",") if s.strip()]
            names = [s.removesuffix("Schema") for s in schemas if s.endswith("Schema")]
            if len(schemas) != len(names) or any(len(models[name]) != 1 for name in names):
                continue
            paths = re.findall(rf"\b{call[2]}\s*=\s*await\s+(getApplication(?:Documents|Support)Directory)\(\s*\)", unit.code)
            if len(paths) != 1:
                continue
            locations = [(name, models[name][0][0]) for name in names]
            for name in names:
                model_path, fields, required, named = models[name][0]
                yield _Binding("isar", name, model_path, fields, required, (uri, named, paths[0], locations))


def _discover(sources):
    try:
        spec = yaml.safe_load(sources.get("pubspec.yaml", ""))
    except yaml.YAMLError:
        return []
    deps = spec.get("dependencies") if isinstance(spec, dict) else None
    if not isinstance(deps, dict):
        return []
    units = _units(sources)
    choices = defaultdict(list)
    for dep, detector in [("shared_preferences", _preferences), ("sqflite", _sqlite), ("drift", _drift),
                          ("hive_flutter", _hive), ("hive_ce_flutter", _hive),
                          ("isar", _isar), ("isar_community", _isar)]:
        if dep not in deps:
            continue
        bindings = detector(units, dep) if detector in (_isar, _hive) else detector(units)
        for binding in bindings:
            if len(binding.fields) <= 24:
                choices[binding.backend, binding.name.casefold()].append(binding)
    return [rows[0] for rows in choices.values() if len(rows) == 1][:40]


def discover(sources):
    """Return JSON-serialisable field contracts. No path or code is accepted back."""
    return [binding.description() for binding in _discover(sources)]


def _string(value):
    if (type(value) is not str or not value.strip() or len(value) > 512 or "\0" in value
            or value.strip().startswith(("{", "[", "/", "\\")) or "://" in value or "../" in value
            or re.match(r"^\s*[A-Za-z]:[/\\]", value) or _SECRET_VALUE.search(value)):
        raise ValueError("invalid content")
    data = base64.b64encode(value.encode("utf-8")).decode("ascii")
    return f"utf8.decode(base64Decode('{data}'))"


def _literal(kind, value):
    if kind == "String":
        return _string(value)
    if kind == "List<String>" and type(value) is list and 1 <= len(value) <= 30:
        return "<String>[" + ", ".join(_string(item) for item in value) + "]"
    iso = r"\d{4}-\d\d-\d\d(?:T\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-]\d\d:\d\d)?)?"
    if kind == "DateTime" and type(value) is str and re.fullmatch(iso, value):
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return f"DateTime.parse({_string(value)})"
    if kind == "bool" and type(value) is bool:
        return "true" if value else "false"
    if kind == "int" and type(value) is int and -(2**53) < value < 2**53:
        return str(value)
    if kind == "double" and type(value) in (int, float) and math.isfinite(value) and abs(value) < 2**53:
        return str(float(value))
    raise ValueError("field type mismatch")


def _rows(binding, group):
    if not 1 <= len(group) <= (1 if binding.backend == "shared_preferences" else 20):
        return
    for item in group:
        values = item.get("values")
        if (item.keys() != {"id", "values"} or type(values) is not dict or not values
                or values.keys() - binding.fields.keys() or set(binding.required) - values.keys()):
            raise ValueError("invalid field names")
        yield {k: _literal(binding.fields[k], v) for k, v in values.items()}


def _object(kind, row, named):
    if named:
        return kind + "(" + ", ".join(f"{k}: {v}" for k, v in row.items()) + ")"
    return kind + "()" + "".join(f"..{k} = {v}" for k, v in row.items())


def _emit(binding, rows, library):
    name = binding.name
    if binding.backend == "shared_preferences":
        prefs = library("package:shared_preferences/shared_preferences.dart")
        return f"""final store = await {prefs}.SharedPreferences.getInstance();
if (!store.containsKey('{name}')) {{
  if (!await store.set{binding.options[0]}('{name}', {rows[0]['value']})) {{
    throw StateError('Capture preference not saved');
  }}
}}"""
    if binding.backend == "sqflite":
        owner = library(binding.source)
        # Borrow the app's memoized handle. Closing it would invalidate its cache.
        inserts = []
        for row in rows:
            values = ", ".join(f"'{k}': {v}" for k, v in row.items())
            inserts.append(f"  await tx.insert('{name}', <String, Object?>{{{values}}});")
        return f"""final db = await {owner}.{binding.options[0]};
await db.transaction((tx) async {{
  if ((await tx.query('{name}', limit: 1)).isNotEmpty) return;
  if ((await tx.query('sqlite_master', columns: ['name'], limit: 1,
      where: 'type = ? AND tbl_name = ? COLLATE NOCASE', whereArgs: ['trigger', '{name}'])).isNotEmpty) return;
{chr(10).join(inserts)}
}});"""
    if binding.backend == "drift":
        drift, owner = library("package:drift/drift.dart"), library(binding.source)
        table = name[0].lower() + name[1:]
        inserts = []
        for row in rows:
            values = ", ".join(f"{k}: {drift}.Value({v})" for k, v in row.items())
            inserts.append(f"    await db.into(db.{table}).insert({owner}.{name}Companion({values}));")
        return f"""final db = {owner}.{binding.options[0]}();
try {{
  await db.transaction(() async {{
    if ((await (db.select(db.{table})..limit(1)).get()).isNotEmpty) return;
{chr(10).join(inserts)}
  }});
}} finally {{
  await db.close();
}}"""
    if binding.backend == "hive":
        package, kind, path, named, adapter = binding.options
        hive = library(f"package:{package}/hive_flutter.dart") + ".Hive"
        guard = ""
        if path:
            kind = library(path) + "." + kind
            guard = f"""if (!{hive}.isAdapterRegistered({adapter})) {{
  final adapter = {kind}Adapter();
  if (adapter.typeId != {adapter}) throw StateError('Hive adapter ID mismatch');
  {hive}.registerAdapter(adapter);
}}
"""
        objects = ", ".join(_object(kind, row, named) if path else row["value"] for row in rows)
        return f"""if ({hive}.isBoxOpen('{name}')) return;
await {hive}.initFlutter();
{guard}final box = await {hive}.openBox<{kind}>('{name}');
try {{
  if (box.isEmpty) await box.addAll(<{kind}>[{objects}]);
}} finally {{
  await box.close();
}}"""
    if binding.backend == "isar":
        uri, named, getter, locations = binding.options
        isar = library(uri) + ".Isar"
        directory = library("package:path_provider/path_provider.dart")
        schemas = ", ".join(f"{library(path)}.{model}Schema" for model, path in locations)
        kind = library(binding.source) + "." + name
        objects = ", ".join(_object(kind, row, named) for row in rows)
        return f"""if ({isar}.getInstance() != null) return;
final dir = await {directory}.{getter}();
final db = await {isar}.open([{schemas}], directory: dir.path);
try {{
  final items = db.collection<{kind}>();
  await db.writeTxn(() async {{
    if (await items.count() == 0) await items.putAll(<{kind}>[{objects}]);
  }});
}} finally {{
  await db.close();
}}"""
    raise ValueError("unsupported storage")


def compile_seed(sources, selections):
    """Compile independent operations. A malformed group never produces a partial seed."""
    empty = "Future<void> prepareStorage() async {}\n", []
    if not isinstance(selections, list) or not 1 <= len(selections) <= 60:
        return empty
    groups = defaultdict(list)
    for item in selections:
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            groups[item["id"]].append(item)
    imports, blocks, used = {}, [], []

    def library(path):
        uri = path.removeprefix("lib/")
        return imports.setdefault(uri, f"store{len(imports)}")

    for binding in _discover(sources):
        key = binding.description()["id"]
        if key not in groups:
            continue
        try:
            rows = list(_rows(binding, groups[key]))
        except (TypeError, ValueError, OverflowError):
            continue
        if rows:
            blocks.append(_emit(binding, rows, library))
            used.append(key)
    if not used:
        return empty
    lines = ["import 'dart:convert';", "import 'package:flutter/foundation.dart' show kDebugMode, debugPrint;"]
    lines.extend(f"import '{path}' as {alias};" for path, alias in imports.items())
    lines.extend(["", "Future<void> prepareStorage() async {", "  if (!kDebugMode) return;", "  var failed = false;"])
    for i, key in enumerate(used):
        lines.extend(["  try {", f"    await _prepare{i}();", "  } catch (_) {",
                      "    failed = true;", f"    debugPrint('Capture storage skipped: {key}');", "  }"])
    lines.extend(["  if (failed) throw StateError('Capture storage incomplete');", "}"])
    for i, block in enumerate(blocks):
        lines.extend(["", f"Future<void> _prepare{i}() async {{"])
        lines.extend("  " + line for line in block.splitlines())
        lines.append("}")
    return "\n".join(lines) + "\n", used
