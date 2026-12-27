"""Cross-application evidence: store counts of approved structures, never recipes."""
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from .common import child, read, sha
from .models import Recipe

# Only these platform-authored strings can appear in another application's prompt.
# A pattern's presence is evidence of use, not proof of causation or a success rate.
_ADVICE = {
    "picker_result": "核对当前回调确实启动系统相册；选图后用导入前不存在的业务状态验收，不能只看相册关闭。",
    "field_keyboard": "沿当前输入框核对填值，拍摄或操作底栏前先收键盘并重新定位。",
    "instance_anchor": "对重复控件使用当前实例内独有的可见内容作为 anchor，并校验真实结果页。",
    "stable_selector": "核对本提交中可见且唯一的 key 或 semantics，再用于本次选择器，不要猜控件名。",
    "tab_transition": "从当前主栏回调追到实际页面；切换后用该页独有组件和可见内容验收。",
    "startup_condition": "确认当前首启条件及其实际回调，进入业务前单独验收业务入口。",
    "demo_visible": "沿当前应用的样例读取、筛选和渲染路径，核对可见的消费结果，而不是写入状态。",
}
_REPAIRS = {
    "picker_result": {"transition_unconfirmed", "picker_not_open", "demo_not_ready"},
    "field_keyboard": {"selector_missing", "transition_unconfirmed"},
    "instance_anchor": {"selector_ambiguous", "selector_missing"},
    "stable_selector": {"selector_ambiguous", "selector_missing"},
    "tab_transition": {"transition_unconfirmed", "page_not_ready"},
    "startup_condition": {"startup_blocker"},
    "demo_visible": {"demo_not_ready"},
}
_HEX = re.compile("[a-f0-9]{64}")


def _identity(config):
    # No commit: retries and later revisions of one app can never add votes.
    if config.get("mode") != "source" or config.get("disable_capture_experience"):
        return None
    if config.get("fusion_id"):
        value = "fusion:" + str(config["fusion_id"])
    elif config.get("source"):
        value = "source:" + str(Path(config["source"]).resolve()).casefold()
    else:
        return None
    return hashlib.sha256(value.encode()).hexdigest()


def _patterns(recipe, target=None):
    patterns = set()
    if target in (None, "setup") and recipe.startup_steps and recipe.entry_ready:
        patterns.add("startup_condition")
    groups = [recipe.setup] if target in (None, "setup") else []
    for item in recipe.targets:
        if target is not None and item.id != target:
            continue
        if item.demo_ready and set(item.demo_ready) - set(item.ready_labels):
            patterns.add("demo_visible")
        if item.skip_steps_if_ready:
            continue
        groups.append(item.steps)
        markers = {label for label in item.ready_labels if label.startswith("widget:")}
        if any(step.kind == "tap" and step.within in {"BottomNavigationBar", "NavigationBar", "TabBar",
                                                     "DotNavigationBar", "SalomonBottomBar", "CupertinoTabBar"}
               and not step.skip_if and markers.intersection(step.expect or ()) for step in item.steps):
            patterns.add("tab_transition")
    for steps in groups:
        for index, step in enumerate(steps):
            if step.skip_if:
                continue
            if step.kind == "tap" and step.before and step.expect:
                if step.anchor:
                    patterns.add("instance_anchor")
                if step.stable_ref:
                    patterns.add("stable_selector")
            if step.kind == "pick_image" and index and steps[index - 1].kind == "tap" and step.expect:
                trigger = steps[index - 1]
                if not trigger.skip_if and trigger.before and set(step.expect) - set(trigger.before):
                    patterns.add("picker_result")
            if step.kind == "fill" and any(later.kind == "hide_keyboard" and not later.skip_if
                                           for later in steps[index + 1:]):
                patterns.add("field_keyboard")
    return patterns


def _repair_evidence(base, recipe):
    """Only count changes bound to this last applied repair, not unrelated history."""
    try:
        feedback = read(base / "device-feedback.json")
        analysis = read(base / "analysis.json")
        fingerprint = feedback["applied_fingerprint"]
        if not fingerprint or fingerprint != analysis["fingerprint"]:
            return set()
        old = Recipe.model_validate(feedback["execution_recipe"])
        applied = Recipe.model_validate(analysis["recipe"])
        observation = feedback["observation"]
        target = observation["target"]
        failure = "startup_blocker" if observation.get("startup_blocker") else observation.get("failure_kind")
        if target != "setup":
            originals = [next(t for t in plan.targets if t.id == target) for plan in (old, applied, recipe)]
            if len({(t.id, t.title, t.evidence) for t in originals}) != 1:
                return set()
        added = (_patterns(recipe, target) & _patterns(applied, target)) - _patterns(old, target)
        return {name for name in added if failure in _REPAIRS[name]}
    except (OSError, ValueError, TypeError, KeyError, StopIteration, AttributeError):
        return set()


def _approved_recipe(base, job_id, contract):
    directory = base / "delivery"
    manifest = read(directory / "manifest.json")
    recipe = Recipe.model_validate(read(directory / "capture_plan.json"))
    plan_hash = hashlib.sha256(json.dumps(recipe.model_dump(), ensure_ascii=False, sort_keys=True,
                                         separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    required = [target.id for target in recipe.targets]
    shots = manifest["screenshots"]
    pool = required
    if contract.get("scene_policy"):
        from .scenes import valid_selection
        if not valid_selection(contract["scene_policy"], pool, shots):
            raise ValueError("归档选片与本次执行不一致")
        required = [shot["target"] for shot in shots]
    selection = {"plan_sha256": plan_hash, "review_revision": manifest.get("review_revision"),
                 "screenshots": [[s["target"], s["source_file"], s["sha256"], s["checkpoint"], s["serial"]]
                                 for s in shots]}
    digest = hashlib.sha256(json.dumps(selection, ensure_ascii=False, sort_keys=True,
                                      separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    if (manifest.get("schema_version") != 2 or manifest.get("required_targets") != required
            or manifest.get("run") != job_id or not manifest.get("approved_at") or not manifest.get("serial")
            or manifest.get("selection_sha256") != digest
            or manifest.get("review_revision") != contract.get("review_revision")
            or manifest.get("plan_sha256") != plan_hash or contract.get("plan_sha256") != plan_hash
            or pool != contract.get("required_targets") or len(shots) != len(required)
            or {shot["target"] for shot in shots} != set(required)):
        raise ValueError("交付批次、配方或完整目标与本次执行不一致")
    checkpoints = set()
    for n, shot in enumerate(shots, 1):
        checkpoint = shot.get("checkpoint") or ""
        relative = f"screenshots/{n:02}-{shot['target']}.png"
        if (shot.get("device_verified") is not True or shot.get("serial") != manifest["serial"]
                or not _HEX.fullmatch(checkpoint) or checkpoint in checkpoints
                or shot.get("file") != relative or sha(child(directory, relative)) != shot["sha256"]):
            raise ValueError("未通过设备、检查点或交付图片校验，不能记录跨应用经验")
        checkpoints.add(checkpoint)
    # Exclude skipped and rejected candidates from future recommendations.
    return recipe.model_copy(update={"targets": [t for t in recipe.targets if t.id in required]})


def record_delivery(data, base, job_id, config):
    """Called only after human approval. Concurrent repeats cannot inflate counts."""
    app = _identity(config)
    if not app:
        return 0
    base = Path(base)
    try:
        recipe = _approved_recipe(base, job_id, config["execution_contract"])
    except (TypeError, AttributeError, KeyError) as exc:
        raise ValueError("缺少完整的交付证据") from exc
    patterns = _patterns(recipe)
    if not patterns:
        return 0
    recovered = _repair_evidence(base, recipe)
    try:
        with closing(sqlite3.connect(Path(data) / "capture-experience-v1.sqlite", timeout=2)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS experience(
                app TEXT NOT NULL, pattern TEXT NOT NULL, repaired INTEGER NOT NULL,
                PRIMARY KEY(app, pattern))""")
            db.executemany("""INSERT INTO experience(app,pattern,repaired) VALUES(?,?,?)
                ON CONFLICT(app,pattern) DO UPDATE SET repaired = 1
                WHERE excluded.repaired = 1 AND experience.repaired = 0""",
                           [(app, pattern, int(pattern in recovered)) for pattern in sorted(patterns)])
            return db.total_changes
    except sqlite3.Error as exc:
        raise ValueError("经验记录暂不可写，不影响已完成的交付") from exc


def _eligible(proof, observation):
    pages = list(proof.get("navigation_evidence", {}).values())
    controls = [c for p in pages for c in p.get("controls", ())]
    eligible = set()
    if any({"pickImage", "pickMultiImage"}.intersection(h.get("pickers", ()))
           for page in pages for h in page.get("handlers", ())):
        eligible.add("picker_result")
    if any(c.get("editable") for c in controls):
        eligible.add("field_keyboard")
    if observation.get("failure_kind") == "selector_ambiguous" or any(
            count > 1 for page in pages
            for count in Counter(c["label"] for c in page.get("controls", ()) if c.get("label")).values()):
        eligible.add("instance_anchor")
    if proof.get("stable_refs") or observation.get("observed_stable_refs"):
        eligible.add("stable_selector")
    if any(len(p.get("main_tabs", ())) >= 2 for p in pages):
        eligible.add("tab_transition")
    if observation.get("startup_blocker") or any(c.get("guarded_tap_up") for c in controls):
        eligible.add("startup_condition")
    if observation.get("failure_kind") == "demo_not_ready" or any(
            re.search(r"(?:^|/)(?:mock|seed|sample|demo)(?:[_/\.]|data)", path, re.I)
            for path in proof.get("screens", ())):
        eligible.add("demo_visible")
    return eligible


def hints_for(data, config, proof):
    """Never supply same-application experience, historical fields or executable data."""
    app = _identity(config)
    path = Path(data) / "capture-experience-v1.sqlite"
    if not app or not path.is_file():
        return []
    observation = config.get("observations") or {}
    eligible = _eligible(proof, observation)
    if not eligible:
        return []
    failure = "startup_blocker" if observation.get("startup_blocker") else observation.get("failure_kind")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            rows = db.execute("""SELECT pattern, COUNT(DISTINCT app), COUNT(DISTINCT CASE WHEN repaired=1 THEN app END)
                                 FROM experience WHERE app<>? AND length(app)=64 AND app NOT GLOB '*[^0-9a-f]*'
                                 AND repaired IN (0,1) GROUP BY pattern""", (app,)).fetchall()
    except (OSError, sqlite3.Error):
        return []
    matches = [{"pattern": name, "origin": "other_approved_apps", "distinct_apps": count,
                "added_during_repair": repairs, "advice": _ADVICE[name]}
               for name, count, repairs in rows if name in eligible and name in _ADVICE]
    matches.sort(key=lambda row: (failure not in _REPAIRS[row["pattern"]], -row["added_during_repair"],
                                  -row["distinct_apps"], row["pattern"]))
    return matches[:5]
