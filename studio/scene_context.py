"""Source-bound alternatives for automatic scenes. Model inputs are data, never Dart."""
from collections import Counter
from functools import lru_cache
import hashlib
import json
import logging
from pathlib import Path
import re
import subprocess

from . import scene_routes, scene_storage, scene_widgets

LOG = logging.getLogger(__name__)
WIDGETS = "lib/appcapture_studio_scenes.dart"
STORAGE = "lib/appcapture_studio_storage.dart"
HOST = "lib/appcapture_studio_host.dart"
INJECTED = {WIDGETS, STORAGE, HOST}
RUNTIME = Path(__file__).with_name("scene_host.dart").read_text(encoding="utf-8")
MAX_BYTES = 128 * 1024
VERSION = 1
PROMPT = """
scene_catalog 是当前应用实际可用的可选场景入口和存储字段。优先采用现有真实导航和内置内容，保留所有目标的可执行常规步骤作为兜底。
需要展示详情、统计、结果等时，在 injection.scene_context 提供 {pages:[{target:原目标id,id:页面能力id,values:{参数名:值}}],records:[{id:存储能力id,key:本批唯一英文记录名,values:{字段名:值}}]}。
页面 evidence 填能力的 source，ready 必须含 widget:实际页面类名，补充可见内容标记。页面参数有 choices 时选候选 id，缺省可使用已有样例；否则按 schema 提供类型正确的演示对象。记录符合 fields 和 required，DateTime 用 ISO 字符串。
页面参数可用 {"$record":"记录名"} 引用整条样例，用 {"$record":"记录名","field":"title"} 引用本批 values 中显式提供的字段，不猜测自增编号，同一实体的详情和列表保持一致。没有可靠来源时省略，不能提供 Dart、SQL、文件路径、账户、权限、支付或认证信息。样例应与应用主题、语言一致。无需准备时可省略 scene_context。"""
REPAIR_PROMPT = """
仅当失败为演示数据不足时可修订 injection.scene_context。保留其他页面参数和原样例，按 scene_catalog 补充缺少的记录或修正问题页参数。仅修改路径时省略 injection。
若只补场景数据，recipe_patch 提交空对象，injection 中仅填写 scene_context。省略的资源和首选项会沿用。"""


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


@lru_cache(maxsize=3)
def _load(root, source, commit):
    from .planning import source_entries, _dart_sources
    base, entries, paths = source_entries(dict(root=root, source=source, commit=commit))
    if "pubspec.yaml" not in entries:
        return {}
    wanted = ["pubspec.yaml"] + [p for p in paths if re.fullmatch(r"lib/[a-zA-Z0-9_./-]{1,190}\.dart", p)]
    if len(wanted) > 1500 or INJECTED.intersection(entries):
        return {}
    from .common import run, tool
    sizes = run([tool("git"), "cat-file", "--batch-check=%(objectsize)"], base,
                input="".join(entries[p] + "\n" for p in wanted).encode("ascii"))
    counts = [int(size) for size in sizes.splitlines()]
    if len(counts) != len(wanted) or max(counts) > 2**20 or sum(counts) > 12 * 2**20:
        return {}
    return dict(_dart_sources(base, wanted, entries))


def sources(config):
    if not config.get("scene_mode") or config.get("mode") != "source":
        return {}
    if not re.fullmatch(r"[a-f0-9]{40,64}", config.get("commit") or ""):
        return {}
    try:
        return _load(config["root"], config["source"], config["commit"])
    except (KeyError, ValueError, OSError, TypeError):
        return {}


def catalog(config):
    files = sources(config)
    if not files:
        return {}
    return _catalog(config["root"], config["source"], config["commit"])


@lru_cache(maxsize=8)
def _catalog(root, source, commit):
    files = _load(root, source, commit)
    result = {}
    # Hand guarded routes to the app, including groups with inherited guards.
    # Opening an arbitrary constructor cannot re-create a router redirect.
    # Git checks the entire pinned tree, including files omitted from model
    # evidence. Do not expose matches, names or restricted source text.
    from .common import tool
    try:
        args = [tool("git"), "grep", "-q", "-E", "-e",
                r"(redirect|onEnter|middlewares|guards)[[:space:]]*:|GetMiddleware|AutoRouteGuard",
                commit, "--", "lib/*.dart"]
        guarded = subprocess.run(args, cwd=source, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode != 1
    except (OSError, ValueError, subprocess.TimeoutExpired):
        guarded = True
    for name, discover in (("pages", scene_widgets.discover), ("records", scene_storage.discover)):
        if name == "pages" and guarded:
            continue
        try:
            entries = []
            budget = 28000 if name == "pages" else 14000
            for item in discover(files):
                size = len(json.dumps(item, ensure_ascii=False))
                if size <= budget:
                    budget -= size
                    entries.append(item)
            if entries:
                result[name] = entries
        except (KeyError, TypeError, ValueError, RecursionError, IndexError, re.error) as exc:
            LOG.info("Optional scene discovery skipped %s (%s)", name, type(exc).__name__)
    return result


def _resolve(value, records, depth=0):
    if depth > 6:
        raise ValueError("样例层次过深")
    if isinstance(value, dict):
        if "$record" in value:
            if set(value) - {"$record", "field"}:
                raise ValueError("记录引用无效")
            row = records[value["$record"]]
            return row[value["field"]] if "field" in value else row
        return {k: _resolve(v, records, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve(v, records, depth + 1) for v in value]
    return value


def _inputs(raw, key, allowed, maximum):
    rows = raw.get(key, [])
    if not isinstance(rows, list) or len(rows) > maximum:
        return []
    return [r for r in rows if isinstance(r, dict) and not set(r) - allowed
            and isinstance(r.get("id"), str) and isinstance(r.get("values", {}), dict)]


def _eligible(target, item):
    from .scenes import SKIP
    markers = [s[7:] for s in target.ready_labels if s.startswith("widget:")]
    return (markers == [item["page"]] and target.evidence == item["source"]
            and not SKIP.search(item["page"] + " " + target.title)
            and bool(target.steps) and target.steps[-1].kind == "tap"
            and all(a.kind in {"back", "tap"} for a in target.steps))


def _compile(files, recipe, available, raw, *, auto=True):
    if not isinstance(raw, dict) or len(json.dumps(raw, ensure_ascii=False, allow_nan=False).encode()) > MAX_BYTES:
        return {}, {}
    selected = {}
    artifacts = {}
    records = _inputs(raw, "records", {"id", "key", "values"}, 60)
    known = {s["id"] for s in available.get("records", ())}
    records = [r for r in records if r["id"] in known and isinstance(r.get("key"), str)
               and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,48}", r["key"])]
    counts = Counter(r["key"] for r in records)
    records = [r for r in records if counts[r["key"]] == 1]
    if records:
        code, accepted = scene_storage.compile_seed(files, [dict(id=r["id"], values=r.get("values", {})) for r in records])
        records = [r for r in records if r["id"] in accepted]
        if records:
            selected["records"] = records
            artifacts[STORAGE] = code
    by_key = {row["key"]: row.get("values", {}) for row in records}
    pages = _inputs(raw, "pages", {"target", "id", "values"}, 8)
    proposals = {r["target"]: r for r in pages if isinstance(r.get("target"), str)}
    counts = Counter(r["target"] for r in pages if isinstance(r.get("target"), str))
    to_compile, original = [], []
    callbacks = None
    for target in recipe.targets:
        choices = [entry for entry in available.get("pages", ()) if _eligible(target, entry)]
        page = proposals.get(target.id)
        if not choices:
            continue
        # An explicitly selected record must come from the actual callback,
        # even if the planner also emitted a valid standalone page proposal.
        tap = target.steps[-1]
        if any(a.anchor or a.match_index or a.reveal or a.stable_ref or a.within
               or a.skip_if or a.retry_on for a in target.steps):
            continue
        if callbacks is None:
            callbacks = scene_routes.extract_callbacks(files)
        if (tap.source_ref in callbacks or any(len(value) == 3 and value[1] == choices[0]["page"]
                                               for value in callbacks.values())):
            continue
        if page is None and auto and len(choices) == 1 and len(target.steps) == 1:
            page = dict(target=target.id, id=choices[0]["id"], values={})
        if not page or counts[target.id] > 1 or not any(item["id"] == page["id"] for item in choices):
            continue
        try:
            values = _resolve(page.get("values", {}), by_key)
        except (KeyError, TypeError, ValueError):
            continue
        to_compile.append(dict(page, values=values))
        original.append(page)
    if to_compile:
        code, accepted = scene_widgets.compile_widgets(files, to_compile)
        if accepted:
            selected["pages"] = [r for r in original if r["target"] in accepted]
            artifacts[WIDGETS] = code
    return selected, artifacts


def compile_context(config, recipe, raw, *, auto=False, available=None):
    try:
        files = sources(config)
        if not files:
            return {}, {}
        if available is None:
            available = catalog(config)
        return _compile(files, recipe, available, raw, auto=auto)
    except (KeyError, TypeError, ValueError, OSError, IndexError, RecursionError, re.error, OverflowError) as exc:
        LOG.info("Optional scene adapter skipped (%s)", type(exc).__name__)
        return {}, {}


def normalize(config, recipe, injection, available, warnings, previous=None, observation=None):
    """Retain only selections recompilable from this exact commit."""
    from .planning import validation_note
    previous = (previous or {}).get("scene_context", {})
    raw = injection.pop("scene_context", {})
    if observation and observation.get("failure_kind") != "demo_not_ready":
        if previous:
            injection["scene_context"] = previous
        return
    if observation:
        focus = observation.get("target")
        proposal = raw if isinstance(raw, dict) else {}
        updates = _inputs(proposal, "pages", {"target", "id", "values"}, 8)
        pages = [p for p in updates if p.get("target") == focus]
        # Only the failing page can change. Preserve the ordering of untouched
        # entries so a partial reply cannot evict a neighbouring page or seed.
        prior = {p["target"]: p for p in previous.get("pages", [])}
        if len(pages) == 1:
            prior[focus] = pages[0]
        records = {r["key"]: r for r in previous.get("records", [])}
        additions = _inputs(proposal, "records", {"id", "key", "values"}, 60)
        counts = Counter(r.get("key") for r in additions if isinstance(r.get("key"), str))
        for row in additions:
            key = row.get("key")
            if isinstance(key, str) and counts[key] == 1 and (key not in records or records[key]["id"] == row["id"]):
                records[key] = row
        raw = {k: list(v.values()) for k, v in (("pages", prior), ("records", records)) if v}
    accepted, modules = compile_context(config, recipe, raw, auto=not observation, available=available)
    if observation and previous:
        # A mistyped field can invalidate its whole storage group. Keep the
        # last verified inputs, rather than silently losing dependent samples.
        if any({e[key] for e in previous.get(kind, [])} - {e[key] for e in accepted.get(kind, [])}
               for kind, key in (("pages", "target"), ("records", "key"))):
            accepted = previous
        elif accepted != previous:
            # Spelling out a default or changing a local alias must not spend
            # a device replay when it generates exactly the same Dart.
            _, prior_modules = compile_context(config, recipe, previous, available=available)
            if modules == prior_modules:
                accepted = previous
    if raw and accepted != raw:
        validation_note(warnings, "scene_context", "已按源码核对可用场景和样例，无法绑定的页面保留原操作")
    if accepted:
        injection["scene_context"] = accepted


def prepare(config, recipe, injection, report):
    """Build only from checked data. Do not deserialize executable source from a plan."""
    config.pop("scene_context", None)
    raw = (injection or {}).get("scene_context")
    if not config.get("scene_mode") or not raw or config.get("screenshot_review"):
        return
    selected, _ = compile_context(config, recipe, raw)
    if selected:
        config["scene_context"] = selected
        report(f"已绑定 {len(selected.get('pages', []))} 个场景入口、{len(selected.get('records', []))} 条演示记录", "resources")


def adapter(config, wrapper):
    """Regenerate optional libraries for the private build. They are covered by the APK cache digest."""
    from .models import Recipe

    if not config.get("scene_mode") or not config.get("scene_context"):
        return {}, {}
    selected, modules = compile_context(config, Recipe.model_validate(config["recipe"]), config["scene_context"])
    if not modules:
        return {}, {}
    if WIDGETS not in modules:
        modules[WIDGETS] = "import 'package:flutter/widgets.dart';\nWidget? buildScene(String id, BuildContext context) => null;\n"
    if STORAGE not in modules:
        modules[STORAGE] = "Future<void> prepareStorage() async {}\n"
    modules[HOST] = RUNTIME
    replacements = {
        "// ACS_IMPORT": "import 'appcapture_studio_host.dart' as scenes;",
        "// ACS_INIT": "final sceneHost = scenes.SceneHost();" + (
            "\n  await sceneHost.prepare();" if selected.get("records") else ""),
        "// ACS_VIEW": "sceneHost.begin(viewStamp);",
        "// ACS_ROW": "sceneHost.observe(el, row);",
        "// ACS_COMMAND": ("if (edit['scene'] is Map && valid && binding.lifecycleState == AppLifecycleState.resumed) {\n"
                           "          try { applied = sceneHost.dispatch(edit['scene'], previousView); }\n"
                           "          catch (_) { uncertain = true; }\n        } else"),
    }
    for marker, fragment in replacements.items():
        if wrapper.count(marker) != 1:
            return {}, {}
        wrapper = wrapper.replace(marker, fragment)
    modules["lib/appcapture_studio_entry.dart"] = wrapper
    pages = {p["target"]: next(t for t in config["recipe"]["targets"] if t["id"] == p["target"])
             for p in selected.get("pages", ())}
    available = catalog(config)
    backends = {s["id"]: s["backend"] for s in available.get("records", ())}
    scoped = {s["id"] for s in available.get("pages", ()) if s.get("context") or any(
        "Provider<" in c["label"] for p in s["params"] for c in p.get("choices", ()))}

    meta = dict(version=VERSION, digest=_hash(modules),
                scoped=[p["target"] for p in selected.get("pages", ()) if p["id"] in scoped],
                pages={key: next(m[7:] for m in ([t["ready"]] if isinstance(t["ready"], str) else t["ready"])
                                 if m.startswith("widget:")) for key, t in pages.items()},
                storage=sorted({backends[r["id"]] for r in selected.get("records", ())}))
    return {path: code.encode() for path, code in modules.items()}, meta
