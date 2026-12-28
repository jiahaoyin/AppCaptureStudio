"""End-of-capture review. A speculative fix never replaces the last usable batch on failure."""
import json
import logging
import re
import shutil
import tempfile
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from . import scenes, visual_review
from .common import read, save, sha

LOG = logging.getLogger(__name__)
MAX_TRIALS = 4
MAX_PLANS = 2
FEEDBACK = {
    "loading": "内容仍在加载，核对真正就绪的组件和结果",
    "overlay": "弹窗或输入法遮挡主体，核对原有关闭入口，不授权或同意条款",
    "wrong_page": "实拍内容与目标不符，核对实际路由和选中状态",
    "empty": "缺少可展示内容，优先使用已有数据，必要时补充演示样例",
    "duplicate": "与另一张实拍内容重复，核对页面是否切换或改用不同内容",
    "error": "页面出现错误提示，检查初始化和参数",
}


def identity(shots):
    return [[s["target"], s["file"], s["sha256"], s["checkpoint"]] for s in shots]


def current(base, shots):
    """Never apply an earlier verdict to a different file, revision or execution."""
    try:
        data = read(base / "visual-review.json")
        if shots and data.get("identity") == identity(shots):
            return data
        # Retaking one page must not erase confirmed defects in untouched
        # pages, especially when the recheck channel is offline.
        if shots and data.get("issues"):
            same = {row[0]: row[2] for row in identity(shots) if row in data.get("identity", [])}
            prior = {k: v for k, v in data["issues"].items()
                     if k in same and v.get("duplicate_of", k) in same}
            if prior:
                return dict(files=same, issues=prior, note="保留未变化画面的复核记录")
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        pass
    return {}


def rejected(review):
    return {key for key, value in review.get("issues", {}).items() if value["severity"] == "reject"}


def recommend(policy, shots, review):
    good = [s for s in shots if s["target"] not in rejected(review)]
    clean = [s for s in good if s["target"] not in review.get("issues", {})]
    if _enough(policy, clean):
        good = clean
    return scenes.choose(policy, good, review.get("order", ()))


def _enough(policy, shots):
    choice = scenes.choose(policy, shots)
    return scenes.valid_selection(policy, [s["target"] for s in shots], choice)


def _score(policy, rows):
    core = not policy["core"] or any(s["target"] in policy["core"] for s in rows)
    return _enough(policy, rows), core, len(rows)


def _check(base, rows, analysis, prior):
    report = visual_review.review(base, rows, analysis, previous=prior)
    report["identity"] = identity(rows)
    return report


@dataclass
class Trial:
    root: Path
    targets: set
    issues: dict
    repaired: bool

    def settle(self, target, device, report):
        issue = self.issues.get(target.id, {}).get("kind")
        if issue in {"overlay", "loading", "wrong_page", "error"}:
            device.foreground()
            device.hide_keyboard()
            report(f"{target.title} · 正在复核页面状态和内容", "capture")
            device.wait_target(target, for_capture=True, timeout=12)
            if issue in {"loading", "overlay"}:
                # Allow a transient skeleton, toast or keyboard animation to clear.
                time.sleep(1.5)


def _plan(job, base, root, config, rows, prior, target, report):
    from . import planning, workflow as flow

    recipe, _, injection = flow._check_contract(config, base / "bundle")
    item = next(t for t in recipe.targets if t.id == target)
    approved = [s["target"] for s in rows if s["target"] not in rejected(prior)]
    prefix = []
    for t in recipe.targets:
        if t.id not in approved:
            break
        prefix.append(t.id)
    kind = prior["issues"][target]["kind"]
    history = prior["history"]
    earlier = [h for h in history[:-1] if h["action"] == "repair" and target in h["targets"]]
    feedback = FEEDBACK[kind]
    if earlier:
        last = earlier[-1]
        method = "调整演示数据" if last.get("changed_data") else "调整页面操作"
        steps = [s for s in last.get("actions", ()) if s in
                 {"tap", "tap_if_present", "fill", "swipe", "hide_keyboard", "back", "pick_image"}]
        feedback += f"。上次{method}未通过，操作类型为{'、'.join(steps) or '未知'}。"
        feedback += "请重新查证源码，换一种能改变实拍内容的方法，不能只修改等待条件。"
    path = flow.candidate_path(base, next(s for s in rows if s["target"] == target))
    if not path:
        raise ValueError("待修画面已变更")
    # Never interpret instructions in a model's free-form reason. Supply the real
    # frame and a local, finite issue vocabulary to the independent planner.
    observation = dict(target=target, visual_feedback=feedback, verified_scenes=approved,
                       verified_prefix=prefix, expected_page=list(item.ready_labels),
                       expected_demo=list(item.demo_ready), presentation_issue=kind,
                       failure_kind="demo_not_ready" if kind == "empty" else "visual",
                       observation_available=True, frame=flow.save_failure_frame(root, path.read_bytes()))
    analysis = read(base / "analysis.json")
    report(f"{item.title} · 结合问题原图和源码修订{'演示数据' if kind == 'empty' else '页面操作'}", "analysis")
    revised = planning.analyze(dict(config, observations=observation, failure_base=root,
                                    agent_job=job["id"], agent_project=job["project"],
                                    reference_recipe=recipe.model_dump(), reference_injection=injection,
                                    reference_commit=config["commit"], reference_profile=analysis.get("profile")),
                               root / "visual-plan", report)
    flow._check_target_identity(recipe.model_dump(), revised["recipe"])
    revised = dict(revised, visual_revision=True)
    if not flow._analysis_matches(revised, analysis["document_sha256"]):
        raise ValueError("复核方案与当前产品资料不一致")
    candidate = planning.Recipe.model_validate(revised["recipe"])
    steps = next(t.steps for t in candidate.targets if t.id == target)
    data = [revised["injection"].get(k, []) for k in ("resources", "preferences", "scene_context")]
    fingerprint = flow._digest([planning._visual_actions(candidate.setup), planning._visual_actions(steps), data])
    if any(h.get("plan") == fingerprint for h in earlier):
        return None
    history[-1].update(plan=fingerprint, actions=[s.kind for s in steps],
                       changed_data=data != [injection.get(k, []) for k in ("resources", "preferences", "scene_context")])
    save(root / "analysis.json", revised)
    # Reuse verified build inputs and existing assets. No write affects the live batch.
    for name in ("bundle", "generated"):
        if (base / name).is_dir():
            shutil.copytree(base / name, root / name, symlinks=True)
            if any(p.is_symlink() for p in (root / name).rglob("*")):
                raise ValueError("补拍目录存在异常链接")
    return flow._prepare(job, trial=root)


def _attempt(job, base, trial, rows, prior, target, report):
    from . import workflow as flow

    root = trial.root
    config = json.loads(job["config"])
    flow.check_cancelled(job["id"])
    # A manual recheck can start after a single-page retake.
    job = dict(job, operation="auto")
    frozen = flow._frozen_run(job, config, base, report)
    if trial.repaired:
        prepared = _plan(job, base, root, config, rows, prior, target, report)
        if not prepared:
            report("修订与已尝试的操作和数据相同，已跳过重复构建和补拍")
            return None
        config = prepared[0]
        # Re-shoot any accepted pages whose environment/dependencies really changed.
        trial.targets.update(s["target"] for s in rows)
    else:
        prepared = frozen
    save(root / "device.json", read(base / "device.json"))
    retained = []
    for shot in rows:
        key = shot["target"]
        if key == target or (not trial.repaired and key in trial.targets):
            continue
        src = flow.candidate_path(base, shot)
        if src:
            (root / "raw").mkdir(exist_ok=True)
            shutil.copyfile(src, root / "raw" / src.name)
            retained.append(shot)
    save(root / "candidates.json", retained)
    with flow.device_lock:
        flow.check_cancelled(job["id"])
        flow._capture_attempt(job, *prepared, trial=trial)
    updated = dict(job, config=json.dumps(config, default=str))
    actual = flow._eligible_shots(updated, trial=trial)
    if not actual or {r["target"]: r["sha256"] for r in actual} == prior["files"]:
        return None
    if not any(s["sha256"] != prior["files"].get(s["target"]) for s in actual):
        return None
    report("补拍已完成，正在复查新画面与保留图的差异", "review")
    flow.check_cancelled(job["id"])
    result = _check(root, actual, prepared[4], prior)
    flow.check_cancelled(job["id"])
    return updated, actual, result


CAPTURE_FILES = ("device.json", "installed.json", "clean-startup.json", "scene-report.json",
                 "candidates.json", "visual-review.json")
PLAN_FILES = ("bundle", "generated", "analysis.json", "execution-diff.json", "gallery.json")


class PublicationPending(Exception):
    """Stop normal retries if a journal still owns parts of the batch."""


@contextmanager
def _workspace(base):
    root = Path(tempfile.mkdtemp(prefix="visual-", dir=base))
    try:
        yield root
    finally:
        # A failed rename on Windows can leave the only backup inside this
        # directory. Never discard it before recovery has closed the journal.
        if not (base / "visual-publish.json").exists():
            shutil.rmtree(root, ignore_errors=True)


def recover_publish(base, stored_config):
    """Join the filesystem swap to SQLite across a process exit during publication."""
    from . import workflow as flow

    marker = base / "visual-publish.json"
    if not marker.is_file():
        return
    pending = read(marker)
    names = pending["names"]
    if (marker.is_symlink() or not re.fullmatch(r"visual-[a-z0-9_]+", pending["root"])
            or not names or not set(names) <= set(CAPTURE_FILES + PLAN_FILES)):
        raise ValueError("复核恢复记录无效")
    root = base / pending["root"]
    undo = root / "previous"
    if root.is_symlink() or undo.is_symlink():
        raise ValueError("复核恢复目录异常")
    committed = (flow._digest(stored_config) == pending["after"]
                 and all((base / name).exists() and not (root / name).exists() for name in names))
    if not committed:
        if not undo.is_dir():
            raise ValueError("复核备份目录缺失")
        for name in reversed(names):
            if not (root / name).exists() and (base / name).exists():
                (base / name).rename(root / name)
            if (undo / name).exists():
                (undo / name).rename(base / name)
    marker.unlink()


def _publish(job, base, trial, rows, review):
    """Publish only an improved set. Keep backups until metadata and the DB agree."""
    from . import workflow as flow

    root = trial.root
    flow.preserve_candidates(base)
    for shot in rows:
        src = flow.candidate_path(root, shot)
        if not src:
            raise ValueError("复审通过的截图已变化")
        dst = base / "raw" / src.name
        if dst.exists() and sha(dst) != shot["sha256"]:
            shot["file"] = shot["target"] + "_" + uuid.uuid4().hex + ".png"
            dst = dst.with_name(shot["file"])
        if not dst.exists():
            src.replace(dst)
    review["identity"] = identity(rows)
    save(root / "candidates.json", rows)
    save(root / "visual-review.json", review)
    failures = {}
    for directory in (base, root):
        if (directory / "scene-report.json").is_file():
            failures.update(read(directory / "scene-report.json").get("failures", {}))
    for shot in rows:
        failures.pop(shot["target"], None)
    save(root / "scene-report.json", dict(failures=failures))
    names = [name for name in CAPTURE_FILES + (PLAN_FILES if trial.repaired else ())
             if (root / name).exists()]
    (root / "previous").mkdir()
    with flow.mutex:
        flow.check_cancelled(job["id"])
        previous = flow.get(job["id"])["config"]
        config = json.loads(job["config"])
        if trial.repaired:
            config["demo"] = str(base / "generated" / "media")
            generated = root / "generated" / "generated.json"
            if generated.is_file():
                save(generated, dict(read(generated), demo=config["demo"]))
        replacement = json.dumps(config) if trial.repaired else previous
        marker = base / "visual-publish.json"
        save(marker, dict(root=root.name, names=names, after=flow._digest(replacement)))
        try:
            with flow.db() as c:
                c.execute("BEGIN IMMEDIATE")
                for name in names:
                    if (base / name).exists():
                        (base / name).rename(root / "previous" / name)
                    (root / name).rename(base / name)
                if trial.repaired:
                    c.execute("UPDATE jobs SET config=? WHERE id=?", (replacement, job["id"]))
        except Exception:
            try:
                recover_publish(base, previous)
            except (KeyError, TypeError, ValueError, OSError) as exc:
                raise PublicationPending("复核文件恢复未完成，已保留原图和备份") from exc
            raise
        try:
            marker.unlink()
        except OSError:
            LOG.warning("Review committed but journal cleanup is pending for %s", job["id"])


def _next(config, rows, review, failures, history):
    """Choose a new action, never spend more calls on an unchanged failed route."""
    policy = config["scene_policy"]
    choice = recommend(policy, rows, review)
    bad = rejected(review)
    if _enough(policy, choice) or len(history) >= MAX_TRIALS:
        return None
    if review["source"] == "local" and bad:
        # A new timestamp changes a PNG digest, but a local comparison alone
        # cannot prove that an earlier visual failure has been resolved.
        return None
    ids = config["execution_contract"]["required_targets"]
    seen = {s["target"] for s in rows}
    core = set(policy["core"])
    needs_core = bool(core and not any(s["target"] in core for s in choice))
    def priority(key):
        return (needs_core and key not in core, key in failures, ids.index(key))
    tried = {k for h in history if h["action"] != "repair" for k in h["targets"]}
    spares = sorted((set(ids) - seen - tried), key=priority)
    # Try untouched alternatives first. Group previously unavailable pages in
    # one pass so a broken stack cannot consume all rounds before a local retry.
    only_core = needs_core and len(choice) >= policy["min"] - 1
    if only_core:
        spares = [key for key in spares if key in core]
    fresh = [key for key in spares if key not in failures]
    if fresh:
        return "spare", fresh
    if spares:
        return "spare", spares
    order = sorted(bad & core if only_core else bad, key=priority)
    transient = [k for k in order if k not in tried and review["issues"][k]["kind"] in
                 {"loading", "overlay", "wrong_page", "error"}]
    if transient:
        return "retry", transient
    repairs = [h for h in history if h["action"] == "repair"]
    previous = {k for h in repairs for k in h["targets"]}
    if (review["source"] == "model" and len(repairs) < MAX_PLANS and not config.get("screenshot_review")
            and not config["execution_contract"].get("fallback")
            and not config["execution_contract"]["recipe_origin"].startswith("dedicated:")):
        possible = [key for key in order if review["issues"][key]["kind"] in FEEDBACK]
        for key in possible:
            if key not in previous:
                return "repair", [key]
        # If the only remaining page is essential, use the second planning
        # opportunity with feedback from the first failed approach.
        for key in possible:
            if any(key in h["targets"] and h.get("plan") and h["outcome"] == "unchanged" for h in repairs):
                return "repair", [key]
    return None


def needs_resume(base):
    try:
        review = read(base / "visual-review.json")
        return bool(review["history"] and review["history"][-1]["outcome"] == "pending"
                    and identity(read(base / "candidates.json")) == review["identity"])
    except (KeyError, OSError, TypeError, ValueError):
        return False


def finish(job):
    from . import workflow as flow

    job_id = job["id"]
    base = flow.folder(job)
    def report(message, stage="review"):
        flow.mark(job_id, "running", message, stage)

    job = flow.get(job_id)
    flow.check_cancelled(job_id)
    recover_publish(base, job["config"])
    rows = flow._eligible_shots(job)
    config = json.loads(job["config"])
    policy = config["scene_policy"]
    if not rows:
        return flow.mark(job_id, "attention", "没有通过本批校验的实拍，请重新采集", "capture")
    analysis = read(base / "analysis.json")
    prior = current(base, rows)
    review = _check(base, rows, analysis, prior)
    history = list(prior.get("history", ())) if job["operation"] != "visual:review" else []
    for pending in history:
        if pending["outcome"] == "pending":
            pending["outcome"] = "interrupted"
    calls = review["calls"] + (prior.get("calls", 0) if history else 0)
    review.update(history=history, calls=calls)
    flow.check_cancelled(job_id)
    save(base / "visual-review.json", review)
    report(review["note"])
    # A manual single-page retake must not silently turn into a whole new plan.
    while job["operation"] in {"auto", "visual:review", "visual:resume"}:
        failed = base / "scene-report.json"
        failures = read(failed)["failures"] if failed.is_file() else {}
        step = _next(config, rows, review, failures, history)
        if not step:
            break
        action, keys = step
        label = {"spare": "采集备用页", "retry": "定向补拍", "repair": "修订问题页"}[action]
        titles = [t["title"] for t in config["recipe"]["targets"] if t["id"] in keys]
        report(f"第 {len(history)+1} 次补救 · {label} · {'、'.join(titles)}")
        attempt = dict(action=action, targets=keys, outcome="pending")
        history.append(attempt)
        save(base / "visual-review.json", review)
        try:
            with _workspace(base) as temp:
                trial = Trial(temp, set(keys), review["issues"], action == "repair")
                result = _attempt(job, base, trial, rows, review, keys[0] if trial.repaired else None, report)
                if result:
                    updated, captured, checked = result
                    calls += checked["calls"]
                    if checked["source"] != "model" and review["source"] == "model":
                        attempt["outcome"] = "unverified"
                        report("补拍后视觉模型暂不可用，保留原图，可稍后再复查")
                        break
                    next_policy = json.loads(updated["config"])["scene_policy"]
                    good = recommend(policy, rows, review)
                    better = recommend(next_policy, captured, checked)
                    # Keep the validated batch when a repair didn't improve it.
                    if (_score(next_policy, better) > _score(policy, good)
                            and ({s["target"] for s in rows} - rejected(review)
                                 <= {s["target"] for s in captured} - rejected(checked))):
                        attempt["outcome"] = "accepted"
                        checked.update(history=history, calls=calls)
                        _publish(updated, base, trial, captured, checked)
                        review = checked
                        job = flow.get(job_id)
                        config = json.loads(job["config"])
                        policy = config["scene_policy"]
                        rows = flow._eligible_shots(job)
                        report(f"{label}后复查通过，已保留 {len(better)} 张推荐图")
                        if (base / "visual-publish.json").exists():
                            break
                        continue
                attempt["outcome"] = "unchanged"
                report(f"{label}没有改善选片结果，沿用此前实拍")
        except flow.JobCancelled:
            raise
        except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
            attempt["outcome"] = "failed"
            attempt["error"] = type(exc).__name__
            LOG.info("Optional visual repair failed for %s (%s)", job_id, type(exc).__name__)
            report(f"{label}未完成，已保留原候选")
            if isinstance(exc, (flow.capture.PermissionBlocked, flow.capture.ForegroundLost, OSError)) or (
                    flow.recovery.classify(exc, "device")[0] in {"device", "terms", "permission"}
                    or flow.recovery.classify(exc, "analysis")[0] == "network"):
                break
        finally:
            review["calls"] = calls
            if not (base / "visual-publish.json").exists():
                save(base / "visual-review.json", review)
    chosen = recommend(policy, rows, review)
    if not _enough(policy, chosen):
        return flow.mark(job_id, "attention", f"已保留 {len(rows)} 张实拍，推荐 {len(chosen)} 张，"
                         "请核对标记画面、补拍或重新检查", "review")
    note = "已排除问题图，" if rejected(review) else ""
    flow.mark(job_id, "review", f"{note}已推荐 {len(chosen)} 张，请核对选片后交付", "review")
