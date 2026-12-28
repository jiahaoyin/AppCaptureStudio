"""Compile a closed set of Flutter page constructors from the pinned lib/ tree.

Discovery and compilation use the same parser. Only source symbols can appear in
type, import and constructor positions. Model input is a choice key or typed JSON
data. Unknown Dart constructs decline the scene and leave normal navigation intact.
"""
import hashlib
import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from functools import cached_property

from .scene_routes import EXCLUDED

_NAME = r"[a-zA-Z][a-zA-Z0-9_]{0,63}"
_CLASS = r"[A-Z][a-zA-Z0-9_]{0,63}"
_REF = rf"(?:{_NAME}\.)?{_CLASS}"
_TYPE = rf"(?:{_REF}|int|double|bool|num)(?:\s*<\s*(?:{_REF}|int|double|bool|num)\s*>)?\??"
_FILE = re.compile(r"lib/(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+\.dart")
_TARGET = re.compile(r"[a-z][a-z0-9-]{0,39}")
_WIDGET = re.compile(r"(?:Stateless|Stateful|Consumer|ConsumerStateful|HookConsumer|Hook|StatefulHookConsumer)Widget$")
_SCALARS = {"String": "string", "int": "integer", "double": "number", "num": "number",
            "bool": "boolean", "DateTime": "string"}
_SENSITIVE = re.compile(
    r"password|passwd|secret|token|bearer|auth(?!or(?!iz))|credential|cookie|session|login|signup|"
    r"consent|accesskey|apikey|privatekey|account|userinfo|userid|member|entitlement|"
    r"paid|premium|trial|subscription|billing|payment|checkout|purchase|permission|license|"
    r"creditcard|phone|email|passport|biometric|secure|encryption|reviewmode|firstlaunch|"
    r"admin|unlock|ispro$|isvip|paywall|isactive|loggedin|isverified|(?:^|is)(?:vip|root|staff)|"
    r"(?:url|uri|filepath|imagepath|filename|endpoint|webhook)$|(?:edit|user)profile|"
    r"^(?:pro|pin|otp|uid|role|jwt|key|enabled|grant|accepted|profile|config|flags|url|uri|path|file)$", re.I)
_SERVICE = re.compile(r"(?:Service|Controller|Manager|Repository|Client|Bloc|Cubit|Database|Notifier|Gateway)$")
# Building a page must not trigger a form submission, permission prompt or write.
_UNSAFE = re.compile(
    r"\b(?:ModalRoute|RouteSettings|GoRouterState|Form|TextFormField|WebView|InAppWebView|"
    r"Permission|SharedPreferences|SecureStorage|HttpClient|File|Process|MethodChannel|FirebaseAuth|"
    r"FirebaseFirestore|Dio|InAppPurchase|CameraController|PlatformViewLink)\b|"
    r"\b(?:_?(?:submit|delete|save|insert|update|remove|commit|send|write|upload|post|patch|put|"
    r"purchase|checkout|requestPermission|signIn|signOut|register|logIn|logOut|launchUrl|"
    r"setString|setInt|setBool|setDouble|setStringList|clearData|execute)\w*)\s*\(")
_PROVIDER = "package:provider/provider.dart"
_BLOC = "package:flutter_bloc/flutter_bloc.dart"
_RIVERPOD = ("package:flutter_riverpod/flutter_riverpod.dart", "package:hooks_riverpod/hooks_riverpod.dart")


def _safe(name):
    return not _SENSITIVE.search(name.replace("_", ""))


def _top(code, pairs, start, end):
    """Mask nested bodies, preserving delimiters and original source offsets."""
    result = []
    pos = start
    for match in re.finditer(r"[(\[{]", code[start:end]):
        opening = start + match.start()
        if opening >= pos and opening in pairs:
            result.append(code[pos:opening + 1])
            pos = pairs[opening]
            result.append(" " * (pos - opening - 1))
    return "".join(result) + code[pos:end]


@dataclass
class _Unit:
    path: str
    source: str
    code: str
    pairs: dict
    top: str
    packages: set


@dataclass
class _Declaration:
    unit: _Unit
    name: str
    base: str
    start: int
    body: str
    top: str
    enum: bool
    concrete: bool

    @property
    def path(self):
        return self.unit.path

    @cached_property
    def constructor(self):
        matches = list(re.finditer(rf"(?:^|[;}}])\s*(?:const\s+)?{self.name}(?:\.({_NAME}))?\s*\(", self.top))
        for match in matches:
            if not match[1]:
                return match
        if len(matches) == 1 and _safe(matches[0][1]) and not EXCLUDED.search(matches[0][1]):
            return matches[0]

    @property
    def symbol(self):
        named = self.constructor and self.constructor[1]
        return self.name + ("." + named if named else "")


def _units(sources):
    from .planning import _NON_CODE, _dart_pairs

    budget = 8 * 1024 * 1024
    units = []
    for path, text in sorted(sources.items()):
        if not _FILE.fullmatch(path) or not isinstance(text, str) or len(text) > 1024 * 1024:
            continue
        budget -= len(text)
        if budget < 0:
            return []
        code = _NON_CODE.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), text)
        if re.search(r"\bpart\s+of\b", code):
            continue
        pairs = _dart_pairs(code)
        top = _top(code, pairs, 0, len(code))
        packages = set()
        for m in re.finditer(r"\bimport\b", top):
            uri = re.match(r"""\s*['"](package:[\w./]+\.dart)['"]""", text[m.end():])
            if uri:
                packages.add(uri[1])
        units.append(_Unit(path, text, code, pairs, top, packages))
    return units


def _declarations(unit):
    pattern = rf"\b((?:abstract|sealed)\s+)?(?:(?:base|final|interface)\s+)?(class|enum)\s+(_?{_CLASS})\b([^;{{}}]*)\{{"
    for m in re.finditer(pattern, unit.top):
        closing = unit.pairs.get(m.end() - 1)
        if not closing:
            continue
        base = re.search(rf"\bextends\s+(?:{_NAME}\.)?({_CLASS})(?:\s*<\s*({_CLASS})\s*>)?", m[4])
        parent = base[1] if base else ""
        if parent in {"State", "ConsumerState"} and base[2]:
            parent += "<" + base[2] + ">"
        elif re.search(r"\bwith\b[^;{]*\bChangeNotifier\b", m[4]):
            parent = "ChangeNotifier"
        yield _Declaration(unit, m[3], parent, m.end(), unit.code[m.end():closing],
                           _top(unit.code, unit.pairs, m.end(), closing), m[2] == "enum",
                           not m[1] and not m[4].lstrip().startswith("<") and not m[3].startswith("_"))


@dataclass
class _Param:
    name: str
    type: str
    named: bool
    required: bool


def _arguments(cls):
    """Accept public generative constructors, including implicit ones."""
    from .planning import _direct_args

    constructor = cls.constructor
    if not constructor:
        # A named, factory, redirecting or unsupported declaration disables the
        # implicit default constructor in Dart.
        return None if re.search(rf"\b{cls.name}\s*[.(]", cls.top) else []
    opening = cls.start + constructor.end() - 1
    closing = cls.unit.pairs.get(opening)
    if not closing or not re.match(r"\s*(?::\s*super\s*\(\s*(?:key\s*:\s*key\s*,?\s*)?\)\s*)?;",
                                   cls.unit.code[closing + 1:]):
        return None
    fields = {}
    for m in re.finditer(rf"\b(?:late\s+)?(?:final\s+)?({_TYPE})\s+({_NAME}(?:\s*,\s*{_NAME})*)\s*(?:;|=)", cls.top):
        for name in m[2].split(","):
            fields[name.strip()] = re.sub(r"\s+", "", m[1])
    result = []

    def read(start, mode):
        for begin, end in _direct_args(cls.unit.code, cls.unit.pairs, start):
            part = cls.unit.code[begin:end].strip()
            if not part:
                continue
            if mode == "(" and part[0] in "{[":
                read(cls.unit.code.index(part[0], begin, end), part[0])
                continue
            required = mode == "(" or bool(re.match(r"@?required\b", part))
            field = re.sub(r"^(?:@?required\s+)?(?:final\s+)?", "", part).split("=")[0].strip()
            param = re.fullmatch(rf"(?:(?:this\.)|(?:({_TYPE})\s+))({_NAME})", field)
            if not param or not _safe(param[2]):
                if required or mode == "[":
                    raise ValueError
                continue
            typ = re.sub(r"\s+", "", param[1] or fields.get(param[2], ""))
            if not typ or not _safe(typ):
                if required or mode == "[":
                    raise ValueError
                continue
            result.append(_Param(param[2], typ.rstrip("?"), mode == "{", required))

    try:
        read(opening, "(")
    except ValueError:
        return None
    return result if len(result) <= 16 else None


def _scalar(typ, value):
    """Emit data only. In particular, JSON quoting alone allows Dart interpolation."""
    if typ == "String" and isinstance(value, str) and value.strip() and len(value) <= 180:
        if not re.search(r"[\x00-\x1f\ud800-\udfff]|://|(?:^|/)\.\./|^\s*/|@|\$\{|=>|(?:dart|file|data):|"
                         r"password|bearer|secret|(?:api.?key|token)\s*[:=]", value, re.I):
            return json.dumps(value, ensure_ascii=False).replace("$", r"\$")
    if typ == "DateTime" and isinstance(value, str) and re.fullmatch(
            r"\d{4}-\d{2}-\d{2}(?:T\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?Z?)?", value):
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return f'DateTime.parse("{value}")'
    if typ == "bool" and type(value) is bool:
        return "true" if value else "false"
    if (typ in ("int", "double", "num") and type(value) in (int, float) and abs(value) < 2**53
            and math.isfinite(value) and (typ != "int" or type(value) is int)):
        return str(float(value) if typ == "double" else value)
    raise ValueError


def _bind(params, values, emit):
    if not isinstance(values, dict) or values.keys() - {p.name for p in params}:
        raise ValueError
    args = []
    gap = False
    for param in params:
        if not param.required and param.name not in values:
            gap |= not param.named
            continue
        if gap and not param.named:
            raise ValueError
        literal = emit(param, values.get(param.name))
        args.append((param.name + ": " if param.named else "") + literal)
    return ", ".join(args)


@dataclass
class _Codec:
    type: str
    schema: dict
    cls: _Declaration | None = None
    params: tuple = ()
    children: dict | None = None

    def emit(self, value, use):
        if self.type == "List":
            if not isinstance(value, list) or not 1 <= len(value) <= 8:
                raise ValueError
            return "[" + ", ".join(self.children["item"].emit(v, use) for v in value) + "]"
        if self.type in _SCALARS:
            return _scalar(self.type, value)
        symbol = use(self.cls.path) + "." + self.cls.symbol
        if self.cls.enum:
            if value not in self.schema["enum"]:
                raise ValueError
            return symbol + "." + value
        args = _bind(self.params, value, lambda p, v: self.children[p.name].emit(v, use))
        return f"{symbol}({args})"


def _codec(typ, classes, stack=()):
    """Business data only. No dynamic, callbacks, factories, services or recursive types."""
    if typ in _SCALARS:
        schema = {"type": _SCALARS[typ]}
        if typ == "DateTime":
            schema["format"] = "date-time"
        if typ == "String":
            schema.update(minLength=1, maxLength=180)
        return _Codec(typ, schema)
    if typ.startswith("List<") and typ.endswith(">"):
        item = _codec(typ[5:-1], classes, stack)
        if item:
            return _Codec("List", dict(type="array", minItems=1, maxItems=8, items=item.schema),
                          children={"item": item})
        return None
    cls = classes.get(typ.split(".")[-1])
    if not cls or not cls.concrete or not _safe(cls.name) or EXCLUDED.search(cls.name):
        return None
    if cls.enum:
        options = []
        for member in cls.top.split(";")[0].split(","):
            key = re.fullmatch(rf"\s*({_NAME})(?:\s*\(\s*\))?\s*", member)
            if key and _safe(key[1]) and not EXCLUDED.search(key[1]):
                options.append(key[1])
        return _Codec(typ, dict(type="string", enum=options[:24]), cls) if options else None
    if (len(stack) >= 3 or cls.name in stack or cls.base not in ("", "Object", "Equatable")
            or _UNSAFE.search(cls.body) or _SERVICE.search(cls.name)):
        return None
    params = _arguments(cls)
    if not params:
        return None
    children, required = {}, []
    for p in params:
        child = _codec(p.type, classes, stack + (cls.name,))
        if not child:
            if p.required or not p.named:
                return None
            continue
        children[p.name] = child
        if p.required:
            required.append(p.name)
    if children:
        schema = dict(type="object", properties={k: v.schema for k, v in children.items()},
                      required=required, additionalProperties=False)
        return _Codec(typ, schema, cls, tuple(p for p in params if p.name in children), children)


@dataclass(frozen=True)
class _Choice:
    path: str
    expression: str

    def emit(self, use):
        return (use(self.path) + "." if self.path else "") + self.expression


def _samples(units, declarations, classes):
    """Public immutable values, never private fields, function bodies or getters."""
    from .planning import _direct_args

    sources = [(u, "", 0, u.top) for u in units]
    sources.extend((d.unit, d.name + ".", d.start, d.top) for d in declarations
                   if d.concrete and _safe(d.name) and not EXCLUDED.search(d.name))
    result = defaultdict(list)
    for unit, prefix, offset, top in sources:
        if not _safe(unit.path) or EXCLUDED.search(unit.path):
            continue
        static = r"static\s+" if prefix else ""
        pattern = rf"(?:^|(?<=[;}}]))\s*{static}(const|final)\s+(?:({_TYPE})\s+)?({_NAME})\s*=([^;]*);"
        for match in re.finditer(pattern, top):
            if not _safe(match[3]) or EXCLUDED.search(match[3]):
                continue
            typ = re.sub(r"\s+", "", match[2] or "")
            expr = prefix + match[3]
            begin, end = offset + match.start(4), offset + match.end(4)
            value = unit.code[begin:end]
            # const objects can only execute compile-time constructors. Restrict
            # final initializers to plain DTO literals with no function calls.
            if not _safe(value) or _UNSAFE.search(value):
                continue
            if match[1] == "final":
                calls = re.findall(r"\b(\w+)\s*\(", value)
                if (any(not classes.get(name) or _arguments(classes[name]) is None for name in calls)
                        or re.search(r"\.\.|=>|\b(?:for|if|await|throw)\b", value)):
                    continue
            plain = re.match(rf"\s*(?:const\s+)?({_REF})\s*\(", value)
            array = re.match(rf"\s*(?:const\s+)?(?:<\s*({_REF})\s*>\s*)?\[", value)
            if array:
                opening = begin + array.end() - 1
                closing = unit.pairs.get(opening)
                if not closing or unit.code[closing + 1:end].strip():
                    continue
                inner = unit.code[opening + 1:closing].strip()
                if not inner or re.search(r"\.\.\.|\b(?:if|for)\b", inner) or (typ and not typ.startswith("List<")):
                    continue
                entries = [unit.code[a:b].strip() for a, b in _direct_args(unit.code, unit.pairs, opening)
                           if unit.code[a:b].strip()]
                item = typ[5:-1] if typ else array[1]
                if not item:
                    # Dart infers the least upper bound, not necessarily the first element's type.
                    matches = [re.match(rf"(?:const\s+)?({_REF})\s*\(", entry) for entry in entries]
                    if not matches or not all(matches) or len({m[1] for m in matches}) != 1:
                        continue
                    item = matches[0][1]
                key = item.split(".")[-1]
                if classes.get(key) and _safe(key) and not EXCLUDED.search(key) and not _SERVICE.search(key):
                    result[key].append(_Choice(unit.path, expr + ".first"))
                    for i in range(1, min(3, len(entries))):
                        result[key].append(_Choice(unit.path, f"{expr}[{i}]"))
                    result["List<" + key + ">"].append(_Choice(unit.path, expr))
            elif plain:
                closing = unit.pairs.get(begin + plain.end() - 1)
                if not closing or unit.code[closing + 1:end].strip():
                    continue
                key = plain[1].split(".")[-1]
                if (classes.get(key) and _safe(key) and not EXCLUDED.search(key) and not _SERVICE.search(key)
                        and (not typ or typ.split(".")[-1] == key)):
                    result[key].append(_Choice(unit.path, expr))
            elif match[1] == "const":
                literal = unit.source[begin:end].strip()
                for scalar in ("String", "int", "double", "num", "bool"):
                    if typ in ("", scalar) and _literal(scalar, literal):
                        result[scalar, match[3].lower()].append(_Choice(unit.path, expr))
                        break
    return result


def _literal(typ, literal):
    if len(literal) > 182:
        return None
    try:
        if re.fullmatch(r"""(['"])[^'"\\$\n]*\1""", literal):
            val = literal[1:-1]
        elif re.fullmatch(r"true|false|-?\d{1,16}(?:\.\d{1,12})?", literal):
            val = json.loads(literal)
        else:
            return None
        return _scalar(typ, val)
    except ValueError:
        return None


def _literal_calls(units, names):
    """Take scalar values only from literal calls of the exact page constructor."""
    from .planning import _direct_args

    calls = defaultdict(list)
    for unit in units:
        for m in re.finditer(rf"\b({_CLASS})\s*\(", unit.code):
            if m[1] not in names or len(calls[m[1]]) >= 64:
                continue
            pos = 0
            for begin, end in _direct_args(unit.code, unit.pairs, m.end() - 1):
                raw = unit.source[begin:end].strip()
                named = re.match(rf"({_NAME})\s*:\s*", raw)
                if named:
                    calls[m[1]].append((named[1], raw[named.end():]))
                else:
                    calls[m[1]].append((pos, raw))
                    pos += 1
    return calls


def _choices(page, param, pos, calls, samples, classes):
    if param.type not in _SCALARS:
        key = re.sub(r"\b\w+\.", "", param.type)
        return list(dict.fromkeys(samples.get(key, ())))[:5]
    key = param.name if param.named else pos
    result = []
    for arg, value in calls:
        if arg == key:
            literal = _literal(param.type, value)
            if literal:
                result.append(_Choice("", literal))
            # Detail pages often take an ID rather than the record itself.
            # Only read a public final scalar when the call, type and sample
            # all agree. Never evaluate the source expression or a getter.
            member = re.fullmatch(rf"({_NAME})\.({_NAME})", value)
            if not member or member[1] in ("this", "super") or not _safe(member[2]):
                continue
            for name, choices in samples.items():
                if not isinstance(name, str) or not classes.get(name):
                    continue
                if not (member[1].lower() == name.lower() or page.name.startswith(name)
                        or (name + member[2]).lower() == param.name.lower()):
                    continue
                field = rf"(?:^|[;}}])\s*final\s+{param.type}\s+{member[2]}\s*(?:;|=)"
                if re.search(field, classes[name].top):
                    result.extend(_Choice(c.path, c.expression + "." + member[2]) for c in choices[:5])
    for prefix in ("sample", "demo", "example", "default"):
        result.extend(samples.get((param.type, prefix + param.name.lower()), ()))
    return list(dict.fromkeys(result))[:5]


@dataclass
class _Scope:
    package: str
    provider: str
    state: _Declaration | None = None

    def lookup(self, use):
        typ = use(self.state.path) + "." + self.state.name
        name = "Provider" if self.package == _PROVIDER else self.provider
        return f"{use(self.package)}.{name}.of<{typ}>(context, listen: false)"

    def wrap(self, child, use):
        lib = use(self.package)
        if self.provider == "ProviderScope":
            return (f"{lib}.UncontrolledProviderScope(container: {lib}.ProviderScope.containerOf("
                    f"context, listen: false), child: {child})")
        typ = use(self.state.path) + "." + self.state.name
        return f"{lib}.{self.provider}<{typ}>.value(value: {self.lookup(use)}, child: {child})"

    def describe(self):
        return self.provider + (f"<{self.state.name}>" if self.state else "")


def _scopes(page, body, classes):
    """Re-export ancestor-owned objects. Never instantiate or dispose a service."""
    packages = page.unit.packages
    result = {}
    if "Consumer" in page.base or re.search(r"\b(?:WidgetRef|ProviderScope|ref\.(?:read|watch|listen))\b", body):
        package = next((p for p in _RIVERPOD if p in packages), None)
        if not package:
            return None
        result["riverpod"] = _Scope(package, "ProviderScope")

    pattern = (rf"\b(Provider\.of|ChangeNotifierProvider\.of|BlocProvider\.of|RepositoryProvider\.of|"
               rf"context\.(?:read|watch|select)|Consumer|Selector|BlocBuilder|BlocConsumer|BlocListener|BlocSelector)"
               rf"\s*<\s*({_REF})\s*[,>]")
    for match in re.finditer(pattern, body):
        owner, name = match[1], match[2].split(".")[-1]
        if owner == "Consumer" and _PROVIDER not in packages:
            continue
        state = classes.get(name)
        if not state or not _safe(name) or EXCLUDED.search(name):
            return None
        if owner.startswith("Repository"):
            package, provider = _BLOC, "RepositoryProvider"
        elif owner.startswith("Bloc") or (owner.startswith("context.") and _BLOC in packages and
                                          (state.base in ("Cubit", "Bloc", "BlocBase")
                                           or name.endswith(("Cubit", "Bloc")))):
            package, provider = _BLOC, "BlocProvider"
        elif _PROVIDER in packages:
            package = _PROVIDER
            provider = "ChangeNotifierProvider" if state.base in ("ChangeNotifier", "ValueNotifier") else "Provider"
        else:
            package, provider = _BLOC, "RepositoryProvider"
        if package not in packages:
            return None
        result[name] = _Scope(package, provider, state)
    return list(result.values())


@dataclass
class _Input:
    param: _Param
    choices: list
    codec: _Codec | None
    borrowed: _Scope | None = None

    def describe(self):
        result = dict(name=self.param.name, type=self.param.type, required=self.param.required)
        if self.borrowed:
            result["choices"] = [dict(id="v1", label=self.borrowed.describe())]
        elif self.choices:
            result["choices"] = [dict(id=f"v{i}", label=c.expression) for i, c in enumerate(self.choices, 1)]
        else:
            result["schema"] = self.codec.schema
        return result

    def emit(self, value, use):
        if self.borrowed and value == "v1":
            return self.borrowed.lookup(use)
        if self.borrowed:
            raise ValueError
        if self.choices:
            for index, choice in enumerate(self.choices, 1):
                if value == f"v{index}":
                    return choice.emit(use)
            raise ValueError
        return self.codec.emit(value, use)


@dataclass
class _Scene:
    page: _Declaration
    inputs: dict
    scopes: list

    def describe(self):
        info = dict(page=self.page.name, source=self.page.path, constructor=self.page.symbol,
                    params=[p.describe() for p in self.inputs.values()],
                    context=[s.describe() for s in self.scopes])
        fingerprint = json.dumps(info, sort_keys=True).encode("utf-8")
        return dict(id="widget-" + hashlib.sha256(fingerprint).hexdigest()[:16], **info)

    def emit(self, values, use):
        if not isinstance(values, dict):
            raise ValueError
        defaults = {name: "v1" for name, p in self.inputs.items() if p.param.required and (p.choices or p.borrowed)}
        args = _bind([i.param for i in self.inputs.values()], {**defaults, **values},
                     lambda p, value: self.inputs[p.name].emit(value, use))
        widget = f"{use(self.page.path)}.{self.page.symbol}({args})"
        for scope in reversed(self.scopes):
            widget = scope.wrap(widget, use)
        return widget


def _scenes(sources):
    units = _units(sources)
    declarations = [cls for unit in units for cls in _declarations(unit)]
    classes, state = {}, {}
    for cls in declarations:
        # An ambiguous type in different libraries cannot be bound by name.
        classes[cls.name] = cls if cls.name not in classes else None
        if cls.base.startswith(("State<", "ConsumerState<")):
            state[cls.path, cls.base.split("<")[1][:-1]] = cls

    def has_surface(c):
        owner = state.get((c.path, c.name))
        if c.name.endswith(("Page", "Screen", "View", "Tab")):
            return True
        body = owner.body if owner else c.body
        return re.search(r"\bScaffold\s*\(", body) and not re.search(r"\b(?:bottomNavigationBar\s*:|IndexedStack\s*\()", body)

    pages = [c for c in declarations if c.concrete and _WIDGET.fullmatch(c.base) and classes[c.name]
             and has_surface(c)
             and _safe(c.name) and _safe(c.path) and not EXCLUDED.search(c.name + "/" + c.path)]
    if not pages:
        return
    samples = _samples(units, declarations, classes)
    calls = _literal_calls(units, {c.name for c in pages})
    packages = set().union(*(u.packages for u in units))
    for page in pages:
        owner = state.get((page.path, page.name))
        body = page.body + ("\n" + owner.body if owner else "")
        if _UNSAFE.search(body):
            continue
        scopes = _scopes(page, body, classes)
        params = _arguments(page)
        if scopes is None or params is None:
            continue
        inputs = {}
        for pos, param in enumerate(params):
            obj = classes.get(param.type.split(".")[-1])
            borrowed = None
            if obj and obj.base in ("ChangeNotifier", "ValueNotifier") and _PROVIDER in packages:
                borrowed = _Scope(_PROVIDER, "ChangeNotifierProvider", obj)
            elif obj and obj.base in ("Bloc", "Cubit", "BlocBase") and _BLOC in packages:
                borrowed = _Scope(_BLOC, "BlocProvider", obj)
            if borrowed:
                inputs[param.name] = _Input(param, [], None, borrowed)
                continue
            choices = _choices(page, param, pos, calls[page.name], samples, classes)
            codec = None if choices else _codec(param.type, classes)
            if not choices and not codec:
                if param.required or not param.named:
                    break
                continue
            inputs[param.name] = _Input(param, choices, codec)
        else:
            yield _Scene(page, inputs, scopes)


def discover(sources: dict[str, str]) -> list[dict]:
    """Expose candidate IDs and JSON schemas only, without executable templates."""
    return [page.describe() for page in _scenes(sources)]


def compile_widgets(sources: dict[str, str], selections: list[dict]) -> tuple[str, list[str]]:
    """Return a complete lib/ Dart library plus IDs that were individually bound."""
    scenes = {s.describe()["id"]: s for s in _scenes(sources)}
    accepted, cases, imports = [], [], {}
    for row in selections:
        if not isinstance(row, dict) or set(row) - {"target", "id", "values"}:
            continue
        key, target = row.get("id"), row.get("target")
        if (not isinstance(key, str) or key not in scenes or not isinstance(target, str)
                or not _TARGET.fullmatch(target) or target in accepted):
            continue
        # Commit imports only after the entire scene is proven usable.
        refs = imports.copy()

        def use(path):
            return refs.setdefault(path, f"s{len(refs)}")

        try:
            widget = scenes[key].emit(row.get("values", {}), use)
        except (ValueError, TypeError, OverflowError):
            continue
        imports = refs
        cases.append(f"      case '{target}':\n        return {widget};\n")
        accepted.append(target)
    library = "import 'package:flutter/widgets.dart' show Widget, BuildContext;\n"
    for path, alias in imports.items():
        library += f"import '{path.removeprefix('lib/')}' as {alias};\n"
    library += "\nWidget? buildScene(String id, BuildContext context) {\n"
    library += "  try {\n    switch (id) {\n" + "".join(cases)
    library += "      default:\n        return null;\n    }\n  } catch (_) {\n    return null;\n  }\n}\n"
    return library, accepted
