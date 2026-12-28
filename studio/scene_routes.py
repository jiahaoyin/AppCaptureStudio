"""Extract pure, argument-free named-page callbacks from an isolated Flutter build."""
import base64
import json
import re


APP = re.compile(r"\bMaterialApp\s*\(")
BUTTON = re.compile(r"\b(ElevatedButton|OutlinedButton|FilledButton|TextButton|IconButton|"
                    r"FloatingActionButton|ListTile|InkWell|InkResponse|GestureDetector)\s*\(")
CALL = re.compile(
    r"""\s*(onTap|onPressed)\s*:\s*\(\s*\)\s*=>\s*Navigator\s*\.\s*"""
    r"""(?:pushNamed\s*\(\s*context\s*,|of\s*\(\s*context\s*\)\s*\.\s*pushNamed\s*\()"""
    r"""\s*(['"])(/[A-Za-z0-9_/-]{1,70})\2\s*\)\s*"""
)
ENTRY = re.compile(r"""\s*(['"])(/[A-Za-z0-9_/-]{0,70})\1\s*:\s*""")
BUILDER = re.compile(r"\(\s*(?:BuildContext\s+)?\w+\s*\)\s*=>\s*(?:const\s+)?"
                     r"([A-Z][A-Za-z0-9_]{0,60}(?:Page|Screen|View))\s*\(\s*\)\s*")
EXCLUDED = re.compile(r"sign.?in|log.?out|sign.?out|delete|remove|reset|purchase|paywall|checkout|"
                      r"billing|subscription|upgrade|permission|privacy|agreement|terms|settings|"
                      r"feedback|welcome|splash|onboarding|register|support|admin|debug", re.I)


def _registry(source, code, pairs, opening):
    from .planning import _direct_args

    routes = {}
    for start, end in _direct_args(code, pairs, opening):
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
            page = BUILDER.fullmatch(entry[key.end():])
            if page and key[2] != "/":
                routes[key[2]] = page[1]
    return routes


def _extract(workspace):
    from .planning import SENSITIVE, _NON_CODE, _DECLARED_WIDGET, _dart_pairs, _direct_args

    registrations, callbacks, widgets = [], {}, {}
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
        source = path.read_text(encoding="utf-8-sig")
        code = _NON_CODE.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), source)
        # Include State declarations in the dependency check as well.
        valid = not re.search(r"\b(?:ModalRoute|RouteSettings|arguments)\b", code)
        for declaration in _DECLARED_WIDGET.finditer(code):
            page = declaration[3] or declaration[1]
            widgets[page] = valid and widgets.get(page, True)
        if "MaterialApp" not in code and "pushNamed" not in code:
            continue
        pairs = _dart_pairs(code)
        for app in APP.finditer(code):
            registrations.append(_registry(source, code, pairs, app.end() - 1))
        if "pushNamed" not in code:
            continue
        for button in BUTTON.finditer(code):
            for left, right in _direct_args(code, pairs, button.end() - 1):
                callback = CALL.fullmatch(source[left:right])
                if not callback or (callback[1] == "onPressed") != button[1].endswith("Button"):
                    continue
                line = code.count("\n", 0, button.start()) + 1
                column = button.start() - code.rfind("\n", 0, button.start())
                callbacks[f"source:{name}:{line}:{column}"] = callback[3]
    if len(registrations) != 1:
        return {}
    allowed = {}
    for source, route in callbacks.items():
        page = registrations[0].get(route)
        if (page and widgets.get(page) and not SENSITIVE.search(route + page)
                and not EXCLUDED.search(route + page)):
            allowed[source] = (route, page)
    return allowed


def for_build(workspace):
    """A missing or ambiguous proof must not prevent a normal build or ADB execution."""
    try:
        allowed = _extract(workspace)
        if not allowed:
            return "", []
        value = base64.b64encode(json.dumps(allowed, separators=(",", ":")).encode()).decode("ascii")
        if len(value) <= 2400:  # Leave room for the Flutter Windows command line.
            return value, sorted(set(page for _, page in allowed.values()))
    except (OSError, ValueError, RecursionError):
        pass
    return "", []
