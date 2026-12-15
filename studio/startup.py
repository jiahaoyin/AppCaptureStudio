"""Prove supported first-launch changes against the pinned Dart source."""
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from .common import run, tool

_NAME = r"[A-Za-z_]\w*"
_GATE = r"\w*(?:consent|agreement|onboarding|first[_-]?launch|intro|welcome)\w*"
_CAPTURE = "_acsFoundation.kDebugMode && const bool.fromEnvironment('APPCAPTURE_STARTUP')"
_IMPORT = "import 'package:flutter/foundation.dart' as _acsFoundation;"


@dataclass(frozen=True)
class StartupCandidate:
    path: str
    original: bytes
    updated: bytes
    method: str
    business: str
    line: int
    gate_path: str


def _read(config, path):
    return run([tool("git"), "show", f"{config['commit']}:./{path}"], config["source"])


def _methods(text, mask):
    from .planning import _dart_pairs

    pairs = _dart_pairs(mask)
    for m in re.finditer(rf"\bFuture<void>\s+({_NAME})\s*\(\s*\)\s*async\s*\{{", mask):
        end = pairs.get(m.end() - 1)
        if end:
            yield m[1], m.end(), end, text[m.end():end]


def _mask(text):
    from .planning import _NON_CODE

    return _NON_CODE.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), text)


def _import_paths(text, path):
    for uri in re.findall(r"(?m)^import\s+['\"]([^'\"]+)['\"]\s*;", text):
        if uri.startswith("package:"):
            inner = uri.removeprefix("package:").split("/", 1)
            if len(inner) == 2:
                yield "lib/" + inner[1]
        elif ":" not in uri:
            parent = PurePosixPath(path).parent
            while uri.startswith("../"):
                parent = parent.parent
                uri = uri[3:]
            yield (parent / uri).as_posix()


def _splash_candidate(main, sources):
    from .planning import _dart_pairs, _direct_args

    code = _mask(main)
    pairs = _dart_pairs(code)
    entrances = []
    for app in re.finditer(r"\bMaterialApp\s*\(", code):
        for start, end in _direct_args(code, pairs, app.end() - 1):
            if match := re.fullmatch(rf"\s*home\s*:\s*const\s+({_NAME})\s*\(\s*\)\s*", code[start:end]):
                entrances.append(match[1])
    if len(entrances) != 1 or not re.search(r"splash|launch|intro", entrances[0], re.I):
        return None
    candidates = []
    for path in dict.fromkeys(_import_paths(main, "lib/main.dart")):
        raw = sources.get(path)
        if not raw:
            continue
        text = raw.decode("utf-8", "replace")
        mask = _mask(text)
        if not re.search(rf"\bclass\s+{re.escape(entrances[0])}\s+extends\s+StatefulWidget\b", mask):
            continue
        for method, start, end, body in _methods(text, mask):
            completion = re.search(
                rf"\bfinal\s+(?:bool\s+)?(?P<flag>{_NAME})\s*=\s*"
                rf"(?P<read>GetStorage\(\)\.read<bool>\(['\"](?:consent|agreement|onboarding)[\w.-]*['\"]\)"
                rf"|\w+\.getBool\(['\"](?:consent|agreement|onboarding)[\w.-]*['\"]\))\s*\?\?\s*false\s*;",
                body, re.I,
            )
            if not completion:
                continue
            route = re.search(
                rf"\bNavigator\.pushReplacement\s*\(\s*context\s*,\s*(?:PageRouteBuilder|MaterialPageRoute)\s*\(\s*"
                rf"(?:pageBuilder|builder)\s*:\s*\([^)]*\)\s*=>\s*{re.escape(completion['flag'])}\s*"
                rf"\?\s*const\s+(?P<business>{_NAME})\s*\(\s*\)\s*:\s*const\s+(?P<gate>{_GATE})\s*\(\s*\)",
                mask[start + completion.end():end], re.I,
            )
            if not route or not re.search(r"home|shell|dashboard|workspace|board", route["business"], re.I):
                continue
            gate = _declaration_path(text, path, sources, rf"\bclass\s+{route['gate']}\b")
            key = re.search(r"['\"]([\w.-]+)['\"]", completion["read"])
            if not gate or not key or not _consent_continues(sources[gate].decode(), key[1], route["business"]):
                continue
            before = mask[start:start + completion.start()]
            # Only remove known animation operations. Keep the final UI reset and the route.
            ui_reset = re.search(r"\bSystemChrome\.setEnabledSystemUIMode\(SystemUiMode\.edgeToEdge\)\s*;\s*$", before)
            animation = before[:ui_reset.start()] if ui_reset else before
            controllers = re.findall(rf"\bawait\s+({_NAME})\.forward\(\s*\)", animation)
            phases = re.findall(rf"\bsetState\s*\(\s*\(\s*\)\s*=>\s*({_NAME})\s*=\s*({_NAME})\.{_NAME}", animation)
            if any(not re.search(rf"\bAnimationController\??\s+{name}\b", mask) for name in controllers):
                continue
            if any(not re.search(rf"\benum\s+{enum}\b", mask) or not re.search(rf"\b{enum}\s+{field}\s*=", mask)
                   for field, enum in phases):
                continue
            pure = re.sub(
                rf"await\s+{_NAME}\.forward\(\s*\)\s*;|if\s*\(\s*!mounted\s*\)\s*return\s*;"
                rf"|setState\s*\(\s*\(\s*\)\s*=>\s*{_NAME}\s*=\s*{_NAME}\.{_NAME}\s*\)\s*;",
                "", animation,
            )
            if pure.strip():
                continue
            cutoff = start + len(animation)
            original_animation = "\n".join("  " + line if line.strip() else line
                                           for line in text[start:cutoff].rstrip().splitlines())
            # Preserve startup storage reads and switch only the presentation branch.
            route_start = start + completion.end() + route.start()
            branch = start + completion.end() + route.start("business")
            flag = re.search(rf"\b{re.escape(completion['flag'])}\b(?=\s*\?)", mask[route_start:branch])
            flag_start = route_start + flag.start()
            updated = (text[:flag_start] + f"(({_CAPTURE}) || {completion['flag']})" + text[route_start + flag.end():])
            if controllers:
                updated = (text[:start] + f"\n    if ({_CAPTURE}) {{\n"
                           "      await WidgetsBinding.instance.endOfFrame;\n"
                           "      if (!mounted) return;\n"
                           "    } else {" + original_animation + "\n    }\n    " + updated[cutoff:])
            candidates.append((path, raw, updated, method, route["business"], start, gate))
    return candidates[0] if len(candidates) == 1 else None


def _consent_continues(text, key, business):
    """Require the original consent continuation to only mark consent and navigate."""
    storage = (rf"(?:GetStorage\(\)\.write|{_NAME}\.setBool)\s*"
               rf"\(\s*(['\"]){re.escape(key)}\1\s*,\s*true\s*\)")
    prefix = rf"\s*(?:(?:if\s*\(\s*!{_NAME}\s*\)\s*return\s*;|HapticFeedback\.\w+\(\)\s*;)\s*){{0,2}}"
    navigation = (rf"\s*(?:if\s*\(\s*!mounted\s*\)\s*return\s*;\s*)?"
                  rf"Navigator\.pushReplacement\s*\(\s*context\s*,\s*MaterialPageRoute\s*\(\s*"
                  rf"builder\s*:\s*\([^)]*\)\s*=>\s*const\s+{re.escape(business)}\s*\(\s*\)\s*,?\s*\)\s*,?\s*\)\s*;\s*")
    return sum(re.fullmatch(prefix + rf"await\s+{storage}\s*;" + navigation, _strip_comments(body)) is not None
               for _, _, _, body in _methods(text, _mask(text))) == 1


def _strip_comments(text):
    from .planning import _NON_CODE

    return _NON_CODE.sub(lambda match: " " if match[0].startswith(("//", "/*")) else match[0], text)


def _declaration_path(text, path, sources, declaration, *, dialog=False):
    matches = []
    for candidate in dict.fromkeys((path, *_import_paths(text, path))):
        if candidate not in sources:
            continue
        code = _mask(sources[candidate].decode())
        match = re.search(declaration, code)
        if not match:
            continue
        if dialog:
            from .planning import _dart_pairs

            body_start = match.end() - 1
            body_end = _dart_pairs(code).get(body_start, body_start)
            if not re.search(r"\bshow(?:General)?Dialog\s*(?:<bool>\s*)?\(", code[body_start:body_end]):
                continue
        matches.append(candidate)
    return matches[0] if len(matches) == 1 else None


def _post_frame_candidate(sources, startup_files):
    candidates = []
    for path in startup_files:
        raw = sources.get(path)
        if not raw:
            continue
        text = raw.decode("utf-8", "replace")
        mask = _mask(text)
        for method, start, end, _ in _methods(text, mask):
            if not re.search(r"consent|agreement|onboarding|intro|first.?launch|welcome", method, re.I):
                continue
            call = (
                rf"\bvoid\s+initState\s*\(\s*\)\s*\{{[^{{}}]*super\.initState\(\)\s*;"
                rf"[^{{}}]*WidgetsBinding\.instance\.addPostFrameCallback\(\s*\(_\)\s*"
                rf"\{{\s*{re.escape(method)}\(\)\s*;\s*\}}\s*\)\s*;"
            )
            if not re.search(call, mask):
                continue
            compact = re.sub(r"\s+", "", mask[start:end])
            # Recognize a UI-only check, dialog and matching persistence write.
            match = re.fullmatch(
                rf"if\((?P<checked>{_NAME})\|\|(?P<showing>{_NAME})\)\{{return;\}}"
                rf"(?P=checked)=true;finalbool(?P<accepted>{_NAME})=await(?P<service>widget\.{_NAME})\."
                rf"(?:has_|is_?){_GATE}\(\);if\((?P=accepted)\|\|!mounted\)\{{return;\}}"
                rf"setState\(\(\)=>(?P=showing)=true\);finalbool(?P<result>{_NAME})=await"
                rf"(?P<dialog>{_GATE})\(context\);if\((?P=result)\)\{{await(?P=service)\.(?:set_|mark_?){_GATE}\(\);\}}"
                r"if\(!mounted\)\{return;\}setState\(\(\)=>(?P=showing)=false\);",
                compact, re.I,
            )
            if not match or not re.search(r"show|dialog", match["dialog"], re.I):
                continue
            gate = _declaration_path(text, path, sources,
                                     rf"\bFuture<bool>\s+{match['dialog']}\s*\([^)]*\)\s*async\s*\{{", dialog=True)
            if not gate:
                continue
            # Keep the app's state read and mounted check. Skip only showing consent and its acceptance write.
            ui = re.search(r"\bsetState\s*\(", mask[start:end])
            offset = start + ui.start()
            updated = text[:offset] + f"if ({_CAPTURE}) return;\n    " + text[offset:]
            candidates.append((path, raw, updated, method, "", start, gate))
    return candidates[0] if len(candidates) == 1 else None


def _source_files(root, entries, paths):
    from .planning import _dart_sources

    return {path: data for path, data in _dart_sources(root, list(dict.fromkeys(paths)), entries, raw_content=True)
            if "\ufffd" not in data.decode("utf-8", "replace")}


def candidates(config, static_patch=None):
    """Return declarative options with exact replacements and readable evidence."""
    if config.get("mode") != "source":
        return {}
    from .planning import source_entries

    root, entries, preferred = source_entries(config)
    main = _read(config, "lib/main.dart").decode("utf-8", "replace")
    startup_files = [p for p in preferred if re.search(r"shell|root|main|launch|splash|intro|onboard", PurePosixPath(p).stem, re.I)][:35]
    files = dict.fromkeys([*startup_files, *_import_paths(main, "lib/main.dart")])
    sources = _source_files(root, entries, (p for p in files if p in entries))
    imports = dict.fromkeys(p for path, raw in sources.items() for p in _import_paths(raw.decode(), path)
                            if p in entries and p not in sources and p.endswith('.dart'))
    sources.update(_source_files(root, entries, imports))
    original_sources = sources.copy()
    if static_patch:
        for item in (static_patch, *static_patch.additional):
            if item.path in sources:
                sources[item.path] = item.updated
    verified = {}
    for strategy, candidate in (
        ("splash_route", _splash_candidate(main, sources)),
        ("post_frame_gate", _post_frame_candidate(sources, startup_files)),
    ):
        if not candidate:
            continue
        path, original, updated, method, business, start, gate = candidate
        if "package:flutter/material.dart" not in updated or "as _acsFoundation;" in updated:
            continue
        updated = re.sub(r"(?m)^(import ['\"]package:flutter/material\.dart['\"]\s*;)", _IMPORT + r"\n\1", updated, count=1)
        if _IMPORT not in updated:
            continue
        line = original.decode().count("\n", 0, start) + 1
        if original != original_sources[path]:
            from difflib import SequenceMatcher

            for old, new, length in SequenceMatcher(None, original_sources[path].splitlines(),
                                                     original.splitlines(), autojunk=False).get_matching_blocks():
                if new <= line - 1 < new + length:
                    line = old + line - new
                    break
        verified[strategy] = StartupCandidate(path, original, updated.encode(), method, business, line, gate)
    return verified


def apply_supported_startup(config, recipe, static_patch, *, upgrade_legacy=True):
    """Upgrade a legacy route only when every removed action belongs to the proven gate."""
    if (config.get("mode") != "source" or not recipe.entry_ready or config.get("startup_overlay_present")
            or recipe.startup_patch == "entry_wrapper" or not recipe.startup_steps
            or not (upgrade_legacy or recipe.startup_patch)):
        return None
    options = candidates(config, static_patch)
    if recipe.startup_patch:
        options = {name: option for name, option in options.items() if name == recipe.startup_patch}
    if len(options) != 1:
        return None
    strategy, option = next(iter(options.items()))
    prefix = 0
    for step in recipe.startup_steps:
        if (step.source_ref or "").rsplit(":", 2)[0] != "source:" + option.gate_path:
            break
        prefix += 1
    if not prefix:
        return None
    if prefix == len(recipe.startup_steps):
        expected = {label.casefold() for label in recipe.startup_steps[-1].expect or ()}
        if not {label.casefold() for label in recipe.entry_ready} <= expected:
            return None
    elif not recipe.startup_patch:
        return None
    recipe.startup_patch = strategy
    recipe.startup_steps = recipe.startup_steps[prefix:]
    return strategy, prefix
