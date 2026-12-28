"""Run isolated, serial trials on a *test* AVD. No worker, approvals or delivery."""
import argparse
from collections import Counter
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
from statistics import median
import sys
import threading
import tempfile
import time
from unittest.mock import patch

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class Measurement:
    """Do not record request/response bodies, model endpoints or credentials."""
    def __init__(self):
        self.lock = threading.Lock()
        self.start = self.changed = time.perf_counter()
        self.stage = "queue"
        self.seconds = Counter()
        self.calls = Counter()
        self.failed = Counter()
        self.model_seconds = Counter()
        self.builds = 0

    def advance(self, stage):
        now = time.perf_counter()
        self.seconds[self.stage] += now - self.changed
        self.changed = now
        self.stage = stage or self.stage

    def measure(self, flow, fusion, stack, local):
        record = flow.record_event
        call = fusion.owner_call
        self.attempt_log = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "gateway.txt"

        def event(conn, job_id, state, note, stage=None):
            result = record(conn, job_id, state, note, stage)
            self.advance("waiting" if state == "waiting" else "queue" if self.stage == "waiting" and not stage else stage)
            if note == "正在构建 Flutter Debug APK":
                self.builds += 1
            return result

        def dispatch(request, **kwargs):
            operation = request["operation"]
            if operation == "capture_model_settings" and not local:
                return call(request, **kwargs)
            if operation not in {"analyze", "rank_scenes", "illustration"}:
                raise ValueError("测试期间禁止通知、发布和无关调用")
            if local:
                raise ValueError("仅运行本地路径，模型未接入")
            with self.lock:
                self.calls[operation] += 1
            start = time.perf_counter()
            try:
                return call(request, attempt_log=self.attempt_log, **kwargs)
            except Exception:
                with self.lock:
                    self.failed[operation] += 1
                raise
            finally:
                with self.lock:
                    self.model_seconds[operation] += time.perf_counter() - start

        stack.enter_context(patch.object(flow, "record_event", event))
        stack.enter_context(patch.object(fusion, "owner_call", dispatch))
        if local:
            stack.enter_context(patch.object(fusion, "model_settings", lambda **_: {}))

    def finish(self):
        self.advance(None)
        attempts = self.attempt_log.read_text().splitlines() if self.attempt_log.exists() else []
        return dict(gateway_attempts=dict(Counter(attempts)), seconds=round(self.changed - self.start, 3), builds=self.builds,
                    stage_seconds={k: round(v, 3) for k, v in self.seconds.items()},
                    model_calls=dict(self.calls), model_errors=dict(self.failed),
                    model_seconds={k: round(v, 3) for k, v in self.model_seconds.items()})


def isolation(device, avd_name, serial, packages):
    """Never replace an installation that didn't come from this benchmark."""
    from studio import avd
    if avd.single_instance(avd_name) != serial or device.cmd[-1] != serial:
        raise ValueError("模拟器实例已变化")
    if device._new_sandbox():
        return
    if device.package in packages:
        path = device.installed_base()
        if path:
            digest = device.adb("shell", "sha256sum", path, timeout=12).decode().split()
            if digest and digest[0] == packages[device.package]:
                return
    raise ValueError("模拟器已有同包名应用或无法验证安装归属，请使用干净的测试 AVD")


def guard_device(flow, avd_name, serial):
    from studio import avd
    packages = {}

    class TestDevice(flow.Device):
        def __init__(self, target, meta):
            if target != serial or avd.single_instance(avd_name) != target:
                raise ValueError("测试设备身份不一致")
            super().__init__(target, meta)

        def launch(self, apk, media=None, *, force_install=False, clean_install=""):
            if clean_install and clean_install != avd_name:
                raise ValueError("本次仅允许专用测试 AVD")
            if clean_install:
                isolation(self, avd_name, serial, packages)
            elif (force_install or packages.get(self.package) != self.apk_sha or not self.apk_sha
                  or avd.single_instance(avd_name) != serial or self.cmd[-1] != serial
                  or self.adb("shell", "am", "get-current-user", timeout=8).strip() != b"0"):
                raise ValueError("仅允许在原测试 AVD 上重新启动本轮已安装的 APK")
            return super().launch(apk, media, force_install=force_install, clean_install=clean_install)

        def ensure_installed(self, apk, *, force_install=False):
            if force_install or not self.installed_apk_matches(apk):
                raise ValueError("测试 APK 安装已变化，停止重新启动")
            return True

        def _install_clean(self, apk, name):
            super()._install_clean(apk, name)
            packages[self.package] = self.apk_sha

    return TestDevice


def resolve(args):
    from studio import build, fusion
    if args.apps:
        rows = fusion.catalog(fresh=True)["rows"]
        for name in args.apps:
            matches = [r for r in rows if fusion.app_key(r["app_name"]) == fusion.app_key(name)]
            if len(matches) != 1:
                raise ValueError(f"{name} 未唯一匹配平台记录")
            yield fusion.context(matches[0]["feishu_record_id"])
    else:
        for item in json.loads(args.manifest.read_text(encoding="utf-8-sig")):
            name = item["name"].strip()
            package = item["package_name"]
            if not name or not re.fullmatch(r"[A-Za-z]\w*(?:\.[A-Za-z]\w*)+", package, re.ASCII):
                raise ValueError("应用名称或包名无效")
            source = fusion.resolve_project(args.manifest.parent / item["source"])
            doc = (args.manifest.parent / item["document"]).read_text(encoding="utf-8-sig") if item.get("document") else ""
            info = build.source_info(source)
            yield dict(source=str(source), document=dict(text=doc, source="local"), sdk="",
                       record=dict(app_name=name, package_name=package, feishu_record_id="lab-" + info["commit"] + "-" + package))


def summary(rows):
    groups = {}
    for name in dict.fromkeys(r["app"] for r in rows):
        items = [r for r in rows if r["app"] == name]
        passed = sum(r["passed"] for r in items)
        successes = [r["seconds"] for r in items if r["passed"]]
        groups[name] = dict(runs=len(items), passed=passed, success_rate=round(passed / len(items), 4),
                            passed_after_model_review=sum(r["passed"] and r.get("review") == "model" for r in items),
                            selected=sum(r.get("recommended", 0) for r in items if r["passed"]),
                            median_seconds=median(r["seconds"] for r in items),
                            success_median_seconds=median(successes) if successes else None,
                            model_calls=sum(sum(r["model_calls"].values()) for r in items),
                            gateway_attempts=sum(sum(r["gateway_attempts"].values()) for r in items),
                            model_reviewed=sum(r.get("review") == "model" for r in items),
                            builds=sum(r["builds"] for r in items))
    return groups


def verdict(job, base, serial, version):
    from studio import quality, scenes, workflow as flow
    from studio.common import read

    config = json.loads(job["config"])
    result = dict(state=job["state"], passed=False, job=job["id"], commit=config.get("commit"),
                  candidates=0, recommended=0, review=None)
    if job["state"] != "review":
        result["reason"] = job["note"][:240]
    attestation = base / "bundle/build_attestation.json"
    if not attestation.is_file():
        return result
    meta = read(attestation)
    result.update(apk=meta.get("sha256"), flutter=meta.get("flutter", {}).get("frameworkVersion"),
                  cache_hit=meta.get("cache_hit"), package=meta.get("package"))
    if (base / "analysis.json").is_file():
        result["plan"] = read(base / "analysis.json").get("local_plan") or "model"
    if not (base / "device.json").is_file() or not (base / "candidates.json").is_file():
        return result
    rows = flow._eligible_shots(job)
    policy = config.get("scene_policy")
    check = quality.current(base, rows)
    result.update(candidates=len(rows), review=check.get("source"), repairs=len(check.get("history", [])),
                  paths=dict(Counter(s.get("scene_path", "navigation") for s in rows)))
    if not check or not policy or check.get("identity") != quality.identity(rows):
        return result
    picks = quality.recommend(policy, rows, check)
    result.update(recommended=len(picks), selected=[s["file"] for s in picks])
    result["passed"] = (job["state"] == "review" and result["flutter"] == version and meta.get("probe") == 1
                        and meta.get("commit") == config.get("commit") and all(s["serial"] == serial for s in picks)
                        and scenes.valid_selection(policy, [s["target"] for s in rows], picks))
    return result


def trial(args, flow, fusion, key, name, serial, iteration, commit):
    from studio.models import Batch
    measure = Measurement()
    info = dict(app=name, round=iteration, passed=False, attempts=0)
    with ExitStack() as stack:
        measure.measure(flow, fusion, stack, args.local_only)
        try:
            job_id, = flow.enqueue(Batch(projects=[key], serial="avd:" + args.avd,
                                         flutter_version=args.flutter_version, rebuild=args.rebuild))
            info["job"] = job_id
            while True:
                job = flow.get(job_id)
                if job["state"] not in {"queued", "waiting"}:
                    break
                if json.loads(job["config"]).get("commit") != commit:
                    raise ValueError("应用源码提交已变更，停止本轮")
                claimed = flow._claim_next(only=job_id)
                if not claimed:
                    time.sleep(0.5)
                    continue
                info["attempts"] += 1
                try:
                    flow.process(claimed)
                except Exception as exc:
                    flow._record_failure(claimed, exc)
            info.update(verdict(job, flow.folder(job), serial, args.flutter_version))
        except (OSError, ValueError, KeyError) as exc:
            info.update(state="error", reason=str(exc)[:240])
        return dict(info, **measure.finish())


def wait_for_avd(avd, name, timeout=180):
    if name not in avd.saved_names(avd.executable()):
        raise ValueError("本机没有指定的测试 AVD")
    serial = avd.single_instance(name)
    deadline = time.monotonic() + timeout
    while not avd.booted(serial):
        if time.monotonic() >= deadline:
            raise ValueError("指定 AVD 的系统和包管理器尚未就绪")
        time.sleep(2)
        if avd.single_instance(name) != serial:
            raise ValueError("等待期间模拟器实例发生变化")
    return serial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--apps", nargs="+", help="Names from the configured Fusion catalogue")
    selection.add_argument("--manifest", type=Path, help="Local JSON list of name, package_name, source, optional document")
    parser.add_argument("--avd", required=True, help="Booted, disposable AVD without preinstalled target packages")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--flutter-version", default="3.44.8")
    parser.add_argument("--rebuild", action="store_true", help="Skip cross-job APK and analysis cache")
    parser.add_argument("--local-only", action="store_true", help="Skip model calls, record local verdicts separately")
    parser.add_argument("--output", type=Path, required=True, help="New directory for isolated jobs and results")
    args = parser.parse_args()
    if args.rounds < 1 or not re.fullmatch(r"[\w.-]+", args.avd) or args.avd in {".", ".."}:
        parser.error("需要有效的测试 AVD 名称和正数轮次")
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    os.environ["APPCAPTURE_DATA"] = str(root / "studio")
    from studio import avd, build, fusion, preferences, workflow as flow
    from studio.common import save
    if flow.DATA != root / "studio":
        raise ValueError("基准测试必须使用独立工作站数据目录")
    flow.init()
    build.flutter_path(args.flutter_version)
    serial = wait_for_avd(avd, args.avd)
    preferences.update(dedicated_capture_avd=args.avd)
    sources = list(resolve(args))
    projects, frozen = [], {}
    for item in sources:
        row = item["record"]
        name, record = row["app_name"], row["feishu_record_id"]
        if not record or record in frozen or not row.get("package_name"):
            raise ValueError(f"{name} 记录重复或没有包名")
        info = build.source_info(item["source"])
        frozen[record] = item
        key = f"bench-{len(projects)}"
        project = dict(name=name, fusion_id=record, mode="source", source=item["source"], adapter="",
                       document="", demo="", recipe=None)
        with flow.db() as conn:
            conn.execute("INSERT INTO projects VALUES (?, ?)", (key, json.dumps(project)))
        projects.append((key, name, info["commit"]))
    if len({s["record"]["package_name"] for s in sources}) != len(sources):
        raise ValueError("请为不同应用指定不同包名，避免互相覆盖")
    if not projects or len({fusion.app_key(p[1]) for p in projects}) != len(projects):
        raise ValueError("请提供名称唯一的测试应用")
    results = []
    with patch.object(fusion, "context", lambda record, override="": frozen[record]), \
            patch.object(flow, "Device", guard_device(flow, args.avd, serial)):
        for iteration in range(1, args.rounds + 1):
            for key, name, commit in projects:
                result = trial(args, flow, fusion, key, name, serial, iteration, commit)
                results.append(result)
                save(root / "results.json", dict(avd=args.avd, serial=serial, flutter=args.flutter_version,
                     rounds=args.rounds, rebuild=args.rebuild, local_only=args.local_only,
                     results=results, summary=summary(results)))
                print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
