"""Identify built-in sample data with a dedicated screenshot flag and an empty-data guard."""
import re
from pathlib import PurePosixPath

from .startup import _IMPORT, _import_paths, _mask, _source_files


FLAG = "APPCAPTURE_DEMO_DATA"
DECLARATION = re.compile(r"\bclass\s+(\w*MockData)\s*\{")
SWITCH = re.compile(r"\bstatic\s+const\s+bool\s+isScreenshotModeEnabled\s*=\s*(false)\s*;")
DATA_FILES = re.compile(r"catalog|mock|seed|sample|fixture|demo|content|data|service|store|repository|presenter|cubit|bloc|state", re.I)


def _consumer(code, name):
    from .planning import _dart_pairs

    flag = rf"{name}\s*\.\s*isScreenshotModeEnabled"
    # Both forms pair a demo-only flag with preserving existing non-empty data.
    merge = re.search(rf"if\s*\(\s*!\s*{flag}\s*\)\s*\{{\s*return\s+(\w+)\s*;\s*\}}\s*"
                      rf"return\s+\1\s*\.\s*\w+\s*\(", code)
    if merge:
        end = _dart_pairs(code).get(merge.end() - 1, merge.end())
        arguments = code[merge.end():end]
        calls = re.findall(rf"\b{name}\.\w+\(", arguments)
        protected = re.findall(rf"\b{merge[1]}\.(\w+)\.isEmpty\s*\?\s*{name}\.\w+\(\)\s*:\s*{merge[1]}\.\1\b", arguments)
        if calls and len(calls) == len(protected):
            return True
    return bool(re.search(rf"if\s*\(\s*{flag}\s*&&\s*\w+\.\w+\.isEmpty\s*\)\s*\{{"
                          rf"[^{{}}]{{0,500}}\b{name}\.\w+\(", code))


def candidate(config, markers):
    if config.get("mode") != "source" or not markers:
        return None
    from .planning import _dart_pairs, source_entries

    root, entries, preferred = source_entries(config)
    paths = [path for path in preferred if DATA_FILES.search(PurePosixPath(path).stem)][:180]
    sources = _source_files(root, entries, paths)
    found = []
    for path, raw in sources.items():
        text = raw.decode()
        code = _mask(text)
        if not any(re.search(rf"(?P<q>['\"]){re.escape(marker)}(?P=q)", text) for marker in markers):
            continue
        pairs = _dart_pairs(code)
        for declaration in DECLARATION.finditer(code):
            start = declaration.end()
            end = pairs.get(start - 1, start)
            flags = list(SWITCH.finditer(code, start, end))
            if len(flags) != 1:
                continue
            name = declaration[1]
            if not any(_consumer(_mask(data.decode()), name) for other, data in sources.items()
                       if other == path or path in _import_paths(data.decode(), other)):
                continue
            flag = flags[0]
            if "_acsFoundation" in code or re.search(r"^\s*part\s+of\b", code):
                continue
            replacement = f"_acsFoundation.kDebugMode && bool.fromEnvironment('{FLAG}')"
            updated = text[:flag.start(1)] + replacement + text[flag.end(1):]
            library = re.match(r"\s*library\b[^;]*;", code)
            if library:
                offset = library.end()
                updated = updated[:offset] + "\n" + _IMPORT + "\n" + updated[offset:]
            else:
                updated = _IMPORT + "\n" + updated
            found.append((path, raw, updated.encode()))
    return found[0] if len(found) == 1 else None
