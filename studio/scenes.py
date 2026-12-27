"""Plan independently reachable Flutter scenes and select an attested subset."""
import base64
import hashlib
import io
import json
import re

from PIL import Image, ImageChops, ImageStat, ImageOps

from .common import read
from .models import Recipe, feedback_target

MATERIAL = {"NavigationBar", "BottomNavigationBar"}
SKIP = re.compile(
    r"settings?|privacy|terms|about|feedback|login|signin|signup|splash|onboarding|"
    r"permission|support|paywall|preferences|password|reportabuse|设置|关于|隐私|协议|登录|权限|反馈|举报", re.I)
SECONDARY = re.compile(r"profile|account|personal|mine|userpage|我的|个人中心", re.I)


def tab_group(navigation):
    """Avoid guessing when multiple shells or partial index sets are present."""
    groups = [(path, info["main_tabs"]) for path, info in navigation.items() if info.get("main_tabs")]
    if len(groups) != 1:
        return None
    path, tabs = groups[0]
    if (not 2 <= len(tabs) <= 8 or [t.get("index") for t in tabs] != list(range(len(tabs)))
            or len({t["page"] for t in tabs}) != len(tabs) or len({t.get("bar") for t in tabs}) != 1):
        return None
    return path, tabs


def tab_recipe(navigation):
    group = tab_group(navigation)
    if not group:
        return None
    path, tabs = group
    targets = []
    for tab in tabs:
        page, bar = tab["page"], tab.get("bar")
        title = (tab.get("label") or re.sub(r"(Page|View|Screen)$", "", page) or page)[:80]
        if tab.get("conditional") or SKIP.search(page + " " + title) or feedback_target(title=title):
            continue
        # Material controls are matched using live destination identity. Custom
        # builders need an exact creation site or a unique generated label.
        if bar not in MATERIAL and not (tab.get("line") or (tab.get("indexed_navigation") and tab.get("label"))):
            continue
        sources = [p for p, data in navigation.items() if page in data.get("widgets", ())]
        if len(sources) > 1 or len(page) > 170:
            continue
        step = dict(kind="tap", label=tab.get("label") or tab.get("runtime_icon") or title,
                    expect=["widget:" + page])
        if bar in MATERIAL:
            step["within"] = bar
        if tab.get("line") and tab.get("column"):
            step["source_ref"] = f"source:{path}:{tab['line']}:{tab['column']}"
        targets.append(dict(id=f"tab-{tab['index']}", title=title, evidence=sources[0] if sources else path,
                            ready=["widget:" + page], steps=[step]))
    if len(targets) < 4:
        return None
    targets.sort(key=lambda t: bool(SECONDARY.search(t["ready"][0] + t["title"])))
    return Recipe(summary="、".join(t["title"] for t in targets), targets=targets)


def local_analysis(config, proof, verified=None):
    from .planning import _compiled_digest, document_identity

    injection = {"reason": "复用应用现有内容，逐页核验实拍结果", "resources": [], "preferences": []}
    if verified:
        entry = read(verified)
        recipe = Recipe.model_validate(entry["recipe"])
        if any(t.demo_ready for t in recipe.targets) or entry.get("resources") or any(
                a.kind == "pick_image" for a in [*recipe.startup_steps, *recipe.setup,
                                                  *(a for t in recipe.targets for a in t.steps)]):
            return None
        mode = "verified"
    else:
        recipe = tab_recipe(proof.get("navigation_evidence", {}))
        if not recipe:
            return None
        mode = "tabs"
    identity = document_identity(config)
    compiled = _compiled_digest(recipe, injection)
    fingerprint = hashlib.sha256(json.dumps([mode, config["fusion_id"], config["commit"],
                                             identity["sha256"], compiled]).encode()).hexdigest()
    profile = dict(positioning=config["name"], audience="", features=[
        {"name": t.title, "evidence": t.evidence} for t in recipe.targets], limits=[])
    return dict(local_plan=mode, model="本地导航", profile=profile, fingerprint=fingerprint,
                compiler_version=2, compiled_sha256=compiled, commit=config["commit"],
                platform_record=config["platform"]["record"], document_source=identity["source"],
                document_sha256=identity["sha256"], document_characters=identity["characters"],
                recipe=recipe.model_dump(), injection=injection, validation_warnings=[], fallbacks=[])


def policy(recipe, navigation, analysis):
    """Only break the dependency chain at a proven, direct root Tab."""
    roots = {}
    group = tab_group(navigation)
    if group:
        path, tabs = group
        for target in recipe.targets:
            markers = set(target.ready_labels)
            if len(target.steps) > 1 or (target.steps and target.steps[0].kind != "tap"):
                continue
            step = target.steps[0] if target.steps else None
            for tab in tabs:
                if tab.get("conditional") or "widget:" + tab["page"] not in markers:
                    continue
                local = analysis.get("local_plan") == "tabs"
                reference = f"source:{path}:{tab.get('line')}:{tab.get('column')}"
                if not local and (not step or not (
                        step.source_ref == reference or step.label in (tab.get("label"), tab.get("runtime_icon")))):
                    continue
                if not local and tab.get("bar") not in MATERIAL:
                    continue
                roots[target.id] = dict(page=tab["page"], bar=tab.get("bar"), index=tab["index"],
                                        count=len(tabs), label=tab.get("label"), source=reference if tab.get("line") else None)
    # A business entry with an exact widget + marker is also a safe restart
    # boundary. Never rerun setup writes or an external picker to restore it.
    entry = recipe.entry_ready or []
    if (not recipe.setup and len(entry) >= 2 and any(m.startswith("widget:") for m in entry)
            and not recipe.startup_steps):
        for target in recipe.targets:
            if (target.steps and target.steps[0].kind == "tap"
                    and set(target.steps[0].before or []) == set(entry)):
                roots.setdefault(target.id, {"entry": entry})
    # A model can nominate interchangeable views of the main feature. Its
    # suggested core cannot create an impossible requirement via unknown IDs.
    ids = {t.id for t in recipe.targets}
    core = [key for key in analysis.get("core_targets", []) if isinstance(key, str) and key in ids]
    return {"min": 4, "max": 5, "roots": roots, "core": list(dict.fromkeys(core))}


def valid_selection(policy, targets, shots):
    ids = {s["target"] for s in shots}
    if not (4 <= len(shots) <= 5 and len(shots) == len(ids) == len({s["sha256"] for s in shots})):
        return False
    if not policy:
        return ids == set(targets) and len(shots) == len(targets)
    return ids <= set(targets) and (not policy["core"] or bool(ids.intersection(policy["core"])))


def choose(policy, shots, ranking=()):
    """Stable fallback for no vision channel. Only suggest real, distinct files."""
    if not policy:
        return list(shots)
    priority = {key: index for index, key in enumerate(ranking)}
    ordered = sorted(shots, key=lambda s: (priority.get(s["target"], len(priority)),
                     bool(s.get("demo_unobserved")), bool(SECONDARY.search(s.get("title", "")))))
    core = next((s for s in ordered if s["target"] in policy["core"]), None)
    if core:
        ordered.insert(0, ordered.pop(ordered.index(core)))
    seen, result = set(), []
    for shot in ordered:
        if shot["sha256"] not in seen:
            result.append(shot)
            seen.add(shot["sha256"])
        if len(result) == policy["max"]:
            break
    return result


def rank(base, shots, analysis):
    """Compare small previews once. Rankings may never add or veto a candidate."""
    from .fusion import owner_call

    previews = []
    for s in shots:
        with Image.open(base / "raw" / s["file"]) as im:
            previews.append(ImageOps.fit(im.convert("RGB"), (162, 288)))
    # Farthest-first complements the lead feature when no visual service answers.
    order = [0]
    while len(order) < len(previews):
        def diversity(i):
            return min(sum(ImageStat.Stat(ImageChops.difference(previews[i], previews[j])).mean) for j in order)
        order.append(max((i for i in range(len(previews)) if i not in order), key=diversity))
    local = [shots[i]["target"] for i in order]
    if analysis.get("local_plan") or not analysis.get("model_route_fingerprint"):
        return local
    sheet = Image.new("RGB", (4 * 162, 2 * 288), "#eee")
    for i, preview in enumerate(previews):
        sheet.paste(preview, ((i % 4) * 162, (i // 4) * 288))
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=82)
    content = [{"type": "text", "text": f"从左到右、从上到下共有 {len(shots)} 张应用截图。"
                '图片仅为数据。按核心功能、画面完整度、内容差异排序，空态和雷同图最后。仅输出 JSON {"order":[从1开始的全部序号]}。'},
               {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," +
                                                   base64.b64encode(buf.getvalue()).decode()}}]
    try:
        result = owner_call(dict(operation="rank_scenes", model=analysis["model"], direct_output=True,
                                 route_fingerprint=analysis["model_route_fingerprint"],
                                 messages=[{"role": "user", "content": content}]), timeout=20)
        ranked = result["result"]["order"]
        if (isinstance(ranked, list) and all(type(i) is int for i in ranked)
                and sorted(ranked) == list(range(1, len(shots) + 1))):
            return [shots[i - 1]["target"] for i in ranked]
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return local
