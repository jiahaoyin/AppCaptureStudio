"""Allow only visible callbacks whose entire body is a verified navigation expression.

A bound callback owns the page arguments. Neither the model nor the host supplies
a route payload; even the build manifest contains no values from the expression.
"""
import base64
from collections import Counter, defaultdict
from itertools import chain
import json
import re
import zlib


APP = re.compile(r"\bMaterialApp\s*\(")
BUTTON = re.compile(r"\b(ElevatedButton|OutlinedButton|FilledButton|TextButton|IconButton|"
                    r"FloatingActionButton|ListTile|InkWell|InkResponse|GestureDetector)\s*\(")
ENTRY = re.compile(r"""\s*(['"])(/[A-Za-z0-9_/-]{0,70})\1\s*:\s*""")
EXCLUDED = re.compile(r"sign.?in|log.?out|sign.?out|delete|remove|reset|purchase|paywall|checkout|"
                      r"billing|subscription|upgrade|permission|privacy|agreement|terms|settings|"
                      r"feedback|welcome|splash|onboarding|register|support|admin|debug|middleware|guard", re.I)
PAGE = r"_?[A-Z][A-Za-z0-9_]{0,60}(?:Page|Screen|View)"
IDENT = r"[A-Za-z_]\w{0,70}"
# A captured value may reference a visible item or a piece of local state.
# Reject evaluation, setters, cascades, method calls and arbitrary interpolation.
INDEX = rf"""\[(?:{IDENT}|\d+|'\w+'|"\w+")\]"""
REFERENCE = rf"{IDENT}(?:\.{IDENT}|{INDEX}|!){{0,10}}(?:\s+as\s+{IDENT}\??)?"
VALUE = re.compile(rf"""(?:{REFERENCE}|-?\d+(?:\.\d+)?|(['"])[\w .:/-]{{0,120}}\1)""")
PATH_VALUE = re.compile(rf"""\$(?:{IDENT}|\{{{REFERENCE}\}})""")
ROUTE = re.compile(r"\b(GoRoute|GetPage)(?:\s*<\w+>)?\s*\(")
EXTRA_WIDGET = re.compile(r"\bclass\s+(\w+)\s+extends\s+(?:GetView|GetWidget|HookWidget|"
                           r"HookConsumerWidget|StatefulHookConsumerWidget)\b[^{]*\{")
GATE = re.compile(r"\b(?:AuthGate|AuthGuard|LoginGate|PermissionGate|userIsAuthenticated|"
                  r"isLoggedIn|requiresAuth|requireLogin|adminOnly|hasPermission|checkAuth)\b", re.I)
MODAL_ARGUMENT = re.compile(rf"ModalRoute\.of\({IDENT}\)[?!]?\.settings\.arguments\b")
CALL = re.compile(
    r"(Navigator\s*\.\s*(?:of\s*\(\s*context\s*\)\s*\.\s*)?(?:pushNamed|push)|"
    r"(?:context|GoRouter\.of\(context\))\.(?:push|go)(?:Named)?|Get\.to(?:Named)?)"
    r"(?:\s*<\w+\??>)?\s*\("
)


def _masked(source):
    from .planning import _NON_CODE
    return _NON_CODE.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), source)


def _arguments(text, prefix):
    """Split one whole call, including nested page constructors and map literals."""
    from .planning import _dart_pairs, _direct_args
    match = re.match(prefix, text)
    if not match:
        return None
    code = _masked(text)
    opening = match.end() - 1
    pairs = _dart_pairs(code)
    if pairs.get(opening) != len(text) - 1:
        return None
    return [text[l:r].strip() for l, r in _direct_args(code, pairs, opening) if text[l:r].strip()]


def _fields(parts):
    result = {}
    for part in parts:
        pair = re.fullmatch(r"(\w+)\s*:\s*(.+)", part, re.S)
        if not pair or pair[1] in result:
            return None
        result[pair[1]] = pair[2]
    return result


def _value(expr):
    return bool(VALUE.fullmatch(expr) or re.fullmatch(rf"""(['"]){PATH_VALUE.pattern}\1""", expr))


def _map_keys(text):
    args = _arguments(text, r"\{")
    if not args or len(args) > 12:
        return None
    keys = set()
    for arg in args:
        pair = re.fullmatch(r"""(['"])(\w+)\1\s*:\s*(.+)""", arg)
        if not pair or pair[2] in keys or not _value(pair[3]):
            return None
        keys.add(pair[2])
    return keys


def _literal(text):
    match = re.fullmatch(r"""(['"])([^'"\\\n]{1,120})\1""", text)
    return match[2] if match else ""


def _page(builder):
    match = re.match(rf"\([^()]{{0,100}}\)\s*=>\s*(?:const\s+)?({PAGE})\s*\(", builder)
    if not match:
        return None
    args = _arguments(builder[match.end()-1:], r"\(")
    if args is None:
        return None
    values = []
    for arg in args:
        expr = re.sub(r"^\w+\s*:\s*", "", arg)
        if not _value(MODAL_ARGUMENT.sub("routeArgument", expr)):
            return None
        values.append(expr)
    return match[1], " ".join(values)


def _generated_routes(field):
    """Only switch directly on the framework settings, then forward its arguments."""
    from .planning import _dart_pairs

    head = re.match(r"\s*onGenerateRoute\s*:\s*\(\s*(?:RouteSettings\s+)?(\w+)\s*\)\s*\{"
                    r"\s*switch\s*\(\s*\1\.name\s*\)\s*\{", field)
    if not head:
        return {}
    code = _masked(field)
    stop = _dart_pairs(code).get(head.end()-1)
    if stop is None or field[stop+1:].strip() != "}":
        return {}
    settings = head[1]
    positions = [m.start() for m in re.compile(r"\b(?:case|default)\b").finditer(code, head.end(), stop)]
    if not positions or field[head.end():positions[0]].strip():
        return {}
    routes, seen = {}, set()
    for start, end in zip(positions, positions[1:] + [stop]):
        case = field[start:end].strip()
        if re.fullmatch(r"default\s*:\s*return\s+null\s*;", case):
            continue
        key = ENTRY.match(case, 4) if case.startswith("case") else None
        if not key or key[2] in seen:
            return {}
        seen.add(key[2])
        body = case[key.end():].strip()
        # An optional local binding must only cast the original route argument.
        argument = rf"{settings}\.arguments!?(?:\s+as\s+{IDENT}\??)?"
        binding = re.match(rf"final\s+({IDENT})\s*=\s*{argument}\s*;\s*", body)
        if binding:
            argument = re.escape(binding[1])
            body = body[binding.end():]
        returned = re.fullmatch(r"return\s+(.+?)\s*;", body, re.S)
        if not returned:
            continue
        parts = _arguments(returned[1], r"MaterialPageRoute(?:\s*<\w+\??>)?\s*\(")
        props = _fields(parts) if parts else None
        if not props or set(props) - {"builder", "settings"} or props.get("settings", settings) != settings:
            continue
        page = _page(props.get("builder", ""))
        if page and re.fullmatch(argument, page[1]) and key[2] != "/":
            routes[key[2]] = (*page, "@generated")
    return routes


def _registry(source, code, pairs, opening):
    from .planning import _direct_args

    routes = {}
    fields = list(_direct_args(code, pairs, opening))
    if not any(re.match(r"\s*routes\s*:", code[start:end]) for start, end in fields):
        for start, end in fields:
            if re.match(r"\s*onGenerateRoute\s*:", code[start:end]):
                return _generated_routes(source[start:end])
    for start, end in fields:
        field = re.match(r"\s*routes\s*:\s*(?:const\s*)?\{", code[start:end])
        if not field:
            continue
        seen = set()
        for left, right in _direct_args(code, pairs, start + field.end() - 1):
            entry = source[left:right]
            if not entry.strip():
                continue
            key = ENTRY.match(entry)
            if not key or key[2] in seen:
                return {}  # Dynamic keys, conditional entries, spreads or overrides.
            seen.add(key[2])
            page = _page(entry[key.end():].strip())
            if page and key[2] != "/":
                routes[key[2]] = (*page, key[2])
    return routes


def _router_page(kind, path, params, named, routes):
    """Resolve a unique absolute path or name. Never guess route precedence."""
    literal = _literal(path)
    path = PATH_VALUE.sub("*", literal)
    if not path or "*" in literal or not re.fullmatch(r"[\w*/-]+", path) or (named and "*" in path):
        return None
    matches = []
    for route, name, page in routes[kind]:
        if named:
            if path == name:
                matches.append((route, page))
            continue
        parts = route.split("/")
        actual = path.split("/")
        if len(parts) == len(actual) and all(p.casefold() == a.casefold() or p.startswith(":") or a == "*"
                                            for p, a in zip(parts, actual)):
            matches.append((route, page))
    if len(matches) != 1:
        return None
    route, page = matches[0]
    if not page or not re.fullmatch(r"/(?:\w[\w-]*|:\w+)(?:/(?:\w[\w-]*|:\w+))*", route):
        return None
    if named:
        # The router still resolves the path generated from the name. An
        # overlapping static route can intercept a parameter such as "new".
        parts = route.split("/")
        overlaps = sum(len(other) == len(parts) and all(
            a.startswith(":") or b.startswith(":") or a.casefold() == b.casefold()
            for a, b in zip(parts, other)
        ) for other in (registered.split("/") for registered, _, _ in routes[kind]))
        if overlaps != 1:
            return None
    if not named and any(a == "*" and not p.startswith(":") for p, a in zip(route.split("/"), path.split("/"))):
        return None
    parameter_names = set(re.findall(r"/:(\w+)", route))
    if named and parameter_names != (_map_keys(params["pathParameters"]) if "pathParameters" in params else set()):
        return None
    referenced = set(re.findall(r"""(?:\.pathParameters|Get\.parameters)\[['"](\w+)['"]\]""", page[1]))
    if not referenced <= parameter_names:
        return None
    return route, page


def _resolve(expression, registries, routes, dependencies, guarded):
    from .planning import SENSITIVE
    if SENSITIVE.search(expression) or EXCLUDED.search(expression) or GATE.search(expression):
        return None
    call = CALL.match(expression)
    args = _arguments(expression, CALL)
    if not call or not args:
        return None
    method = re.sub(r"\s+", "", call[1])
    if method.startswith("Navigator.") and not method.startswith("Navigator.of"):
        if args.pop(0) != "context" or not args:
            return None
    first = args.pop(0)
    path_bound = False
    params = _fields(args)
    if params is None or any(not _value(v) and not _map_keys(v) for v in params.values()):
        return None
    if method.endswith(".pushNamed") and method.startswith("Navigator."):
        route = _literal(first)
        if len(registries) != 1 or route not in registries[0] or set(params) - {"arguments"}:
            return None
        page, inputs, marker = registries[0][route]
        if inputs and marker != "@generated" and not MODAL_ARGUMENT.search(inputs):
            return None
    elif method.startswith("Navigator."):
        fields = _arguments(first, r"MaterialPageRoute(?:\s*<\w+\??>)?\s*\(")
        if params or not fields or not (props := _fields(fields)) or set(props) != {"builder"}:
            return None
        marker, (page, inputs) = "@push", _page(props["builder"]) or ("", "")
    elif method == "Get.to":
        if "get" in guarded or set(params) - {"arguments"}:
            return None
        marker, (page, inputs) = "@get", _page(first) or ("", "")
    else:
        kind = "get" if method.startswith("Get.") else "go"
        named = kind == "go" and method.endswith("Named")
        allowed = {"arguments"} if kind == "get" else {"extra", "pathParameters"} if named else {"extra"}
        if kind in guarded or set(params) - allowed:
            return None
        matched = _router_page(kind, first, params, named, routes)
        if not matched:
            return None
        route, (page, inputs) = matched
        if SENSITIVE.search(route) or EXCLUDED.search(route):
            return None
        marker = "@" + kind
        if kind == "go" and ((".extra" in inputs) != ("extra" in params)):
            return None
        path_bound = ":" in route
    if (page not in dependencies or SENSITIVE.search(page) or EXCLUDED.search(page)
            or SENSITIVE.search(inputs) or GATE.search(inputs)):
        return None
    requires = dependencies[page]
    if "unsafe" in requires:
        return None
    modal = "modal" in requires or bool(MODAL_ARGUMENT.search(inputs))
    get_arg = "getArg" in requires or "Get.arguments" in inputs
    if (modal and not marker.startswith("/")) or (get_arg and marker != "@get"):
        return None
    if (modal or get_arg or marker == "@generated") != ("arguments" in params):
        return None
    if "getPath" in requires and (marker != "@get" or not path_bound):
        return None
    return (marker, page, "bound") if params or inputs or path_bound else (marker, page)


def extract_callbacks(sources):
    """Return inspector source positions and destination widgets, never argument data."""
    from .planning import _DECLARED_WIDGET, _dart_pairs, _direct_args

    registrations, callbacks = [], {}
    widgets, dependencies = Counter(), defaultdict(set)
    routes, guarded = defaultdict(list), set()
    for name, source in sources.items():
        code = _masked(source)
        pairs = _dart_pairs(code)
        for declaration in chain(_DECLARED_WIDGET.finditer(code), EXTRA_WIDGET.finditer(code)):
            state_for = declaration[3] if declaration.re is _DECLARED_WIDGET else None
            page = state_for or declaration[1]
            widgets[page] += int(not state_for)
            body = code[declaration.end():pairs.get(declaration.end()-1, declaration.end())]
            deps = dependencies[page]
            if MODAL_ARGUMENT.search(body):
                deps.add("modal")
            if "Get.arguments" in body:
                deps.add("getArg")
            if "Get.parameters" in body:
                deps.add("getPath")
            if GATE.search(body) or re.search(r"\b(?:ModalRoute|RouteSettings|arguments)\b(?!\s*:)",
                                              MODAL_ARGUMENT.sub("", body).replace("Get.arguments", "")):
                deps.add("unsafe")
        for app in APP.finditer(code):
            registrations.append(_registry(source, code, pairs, app.end() - 1))
        if re.search(r"\b(?:redirect|onEnter|onExit)\s*:", code):
            guarded.add("go")
        if re.search(r"\b(?:middlewares\s*:|GetMiddleware\b)", code):
            guarded.add("get")
        parents = []
        for m in ROUTE.finditer(code):
            while parents and parents[-1][0] < m.start():
                parents.pop()
            fields = _fields([source[l:r].strip() for l, r in _direct_args(code, pairs, m.end()-1)
                              if source[l:r].strip()])
            kind = "go" if m[1] == "GoRoute" else "get"
            if not fields:
                guarded.add(kind)
                continue
            path = _literal(fields.get("path" if kind == "go" else "name", ""))
            if parents:
                if kind != "go" or parents[-1][1] != "go" or not path or path.startswith("/"):
                    guarded.add(kind)
                    continue
                path = parents[-1][2].rstrip("/") + "/" + path
            if not path.startswith("/"):
                guarded.add(kind)
                continue
            parents.append((pairs.get(m.end()-1, m.end()), kind, path))
            builder = None if set(fields) & {"binding", "bindings", "middlewares"} else _page(
                fields.get("builder" if kind == "go" else "page", ""))
            routes[kind].append((path, _literal(fields.get("name", "")), builder))
        if not any(word in code for word in ("Navigator", ".go", ".push", "Get.to")):
            continue
        for button in BUTTON.finditer(code):
            for left, right in _direct_args(code, pairs, button.end() - 1):
                if right - left > 1500:
                    continue
                callback = re.fullmatch(r"\s*(onTap|onPressed)\s*:\s*\(\s*\)\s*(?:=>\s*(.+?)|\{\s*(.+?)\s*;\s*\})\s*",
                                        source[left:right], re.S)
                if not callback or (callback[1] == "onPressed") != button[1].endswith("Button"):
                    continue
                line = code.count("\n", 0, button.start()) + 1
                column = button.start() - code.rfind("\n", 0, button.start())
                callbacks[f"source:{name}:{line}:{column}"] = callback[2] or callback[3]
    allowed = {}
    for source, expr in callbacks.items():
        resolved = _resolve(expr, registrations, routes, dependencies, guarded)
        if resolved and widgets[resolved[1]] == 1:
            allowed[source] = resolved
    return allowed


def _extract(workspace):
    sources = {}
    budget = 8 * 1024 * 1024
    for path in sorted((workspace / "lib").rglob("*.dart")):
        name = path.relative_to(workspace).as_posix()
        if (path.is_symlink() or not re.fullmatch(r"lib/[A-Za-z0-9_./-]{1,150}\.dart", name)
                or not path.resolve().is_relative_to(workspace.resolve())):
            return {}
        size = path.stat().st_size
        budget -= size
        if budget < 0 or size > 1024 * 1024:
            return {}
        sources[name] = path.read_text(encoding="utf-8-sig")
    return extract_callbacks(sources)


def for_build(workspace):
    """A missing or ambiguous proof must not prevent a normal build or ADB execution."""
    try:
        allowed = _extract(workspace)
        if not allowed:
            return "", []
        raw = json.dumps(allowed, separators=(",", ":")).encode()
        value = base64.b64encode(raw).decode("ascii")
        if len(value) > 2400 and len(raw) <= 32768:
            value = "z:" + base64.b64encode(zlib.compress(raw)).decode("ascii")
        if len(value) <= 2400:  # Leave room for the Flutter Windows command line.
            return value, sorted({entry[1] for entry in allowed.values()})
    except (OSError, ValueError, RecursionError):
        pass
    return "", []
