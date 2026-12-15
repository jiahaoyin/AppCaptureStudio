import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from .common import DATA, child, read, run, save, sha, tool
from .source_patches import PAWPAL_APP, PAWPAL_DEMO, REPLACEABLE_SOURCE, capture_source_patch, source_patch
from . import page_size

ENTRY = "lib/appcapture_studio_entry.dart"
ADAPTER = "lib/appcapture_studio_adapter.dart"
WRAPPER = Path(__file__).with_name("capture_entry.dart").read_text(encoding="utf-8")
PROBE_SIGNATURE = hashlib.sha256(WRAPPER.encode()).hexdigest()
DEFAULT_ADAPTER = "Future<void> prepareCapture() async {}\n"
CAPTURE_FLUTTER_VERSION = "3.29.3"
FLUTTER_BUILD_COMPATIBILITY = "flutter-3.29-16k-picker-v2"
# Keep the paths written by older versions so interrupted builds can still be restored.
FLUTTER_BUILD_FILES = {
    ".fvmrc", ".fvm/fvm_config.json", "android/settings.gradle", "android/settings.gradle.kts",
    "android/gradle/wrapper/gradle-wrapper.properties", "android/gradle.properties",
    "android/app/build.gradle", "android/app/build.gradle.kts", "lib/main.dart", "pubspec.yaml",
}


def source_info(path):
    source = Path(path).resolve()
    if not (source / "pubspec.yaml").is_file() or not (source / "lib/main.dart").is_file():
        raise ValueError("请选择包含 pubspec.yaml 和 lib/main.dart 的 Flutter 应用目录")
    git = tool("git")
    root = Path(run([git, "rev-parse", "--show-toplevel"], source).decode().strip()).resolve()
    commit = run([git, "rev-parse", "HEAD"], source).decode().strip()
    dirty = bool(run([git, "status", "--porcelain", "--", "."], source))
    return dict(source=str(source), root=str(root), commit=commit, dirty=dirty)


def flutter_path():
    from .preferences import current

    filename = "flutter.bat" if os.name == "nt" else "flutter"
    version = CAPTURE_FLUTTER_VERSION
    configured = os.environ.get("APPCAPTURE_FLUTTER_SDK") or current()["flutter_sdk"]
    if configured:
        candidates = [Path(configured).expanduser()]
    else:
        candidates = []
        for variable in ("FVM_CACHE_PATH", "FVM_HOME"):
            if location := os.environ.get(variable):
                candidates.extend((Path(location) / version, Path(location) / "versions" / version))
        candidates.append(Path.home() / "fvm" / "versions" / version)
        if executable := shutil.which("flutter"):
            candidates.append(Path(executable).parent.parent)
    for root in candidates:
        exe = root / "bin" / filename
        metadata = root / "bin/cache/flutter.version.json"
        if exe.is_file() and metadata.is_file() and read(metadata).get("frameworkVersion") == version:
            return exe.resolve()
    if configured:
        raise ValueError(f"已配置的 SDK 目录不是可用的 Flutter {version}：{configured}")
    raise ValueError(f"工作站需要 Flutter {version}。请设置 APPCAPTURE_FLUTTER_SDK，或执行 fvm install {version}")


def flutter_build_edits(workspace):
    updates = {}
    for name, key in ((".fvmrc", "flutter"), (".fvm/fvm_config.json", "flutterSdkVersion")):
        path = workspace / name
        if not path.is_file():
            continue
        original = path.read_bytes()
        text = original.decode("utf-8")
        text = re.sub(rf'("{key}"\s*:\s*")[^"]+', lambda match: match[1] + CAPTURE_FLUTTER_VERSION, text)
        updated = text.encode("utf-8")
        if updated != original:
            updates[name] = (original, updated)
    return updates


def capture_picker_timeout(content):
    """Allow the real Android picker time to visit the verified batch album in an isolated build."""
    return re.sub(rb"(\.pick(?:Multi)?Image\([^();]{0,320}\)\s*\.timeout\(\s*const\s+Duration\(\s*seconds:\s*)(\d+)(\s*\)\s*\))",
                  lambda m: m[1] + str(max(75, int(m[2]))).encode() + m[3], content)


def local_pub_environment(source):
    """Reuse a resolved local Flutter cache when the checkout already has one."""
    env = os.environ.copy()
    package_config = Path(source) / ".dart_tool/package_config.json"
    if env.get("PUB_CACHE") or env.get("PUB_HOSTED_URL") or not package_config.is_file():
        return env
    try:
        for package in read(package_config).get("packages", []):
            uri = urlsplit(package["rootUri"])
            if uri.scheme != "file" or uri.netloc:
                continue
            location = Path(url2pathname(uri.path))
            registry = location.parent
            if registry.parent.name == "hosted" and location.is_dir() and registry.name in ("pub.dev", "pub.flutter-io.cn"):
                env["PUB_CACHE"] = str(registry.parent.parent)
                env["PUB_HOSTED_URL"] = "https://" + registry.name
                break
    except (OSError, ValueError, KeyError):
        pass
    return env


def write_source(path, content):
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(content)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def restore(journal):
    record = read(journal)
    workspace = child(DATA / "workspaces", record["workspace"])
    replacements = record.get("replacements", [])
    if record.get("replacement"):
        replacements = [record["replacement"], *replacements]
    for replacement in replacements:
        name = replacement["path"]
        isar_source = (replacement.get("isar_16k") is True and name.startswith("lib/")
                       and name.endswith(".dart") and ".." not in name.split("/"))
        picker_source = replacement.get("picker_timeout") is True and name.startswith("lib/") and name.endswith(".dart")
        startup_source = replacement.get("startup") in {"splash_route", "post_frame_gate"} and name.startswith("lib/") and name.endswith(".dart")
        demo_source = (replacement.get("demo") == "builtin_samples" and name.startswith("lib/") and name.endswith(".dart"))
        if name not in REPLACEABLE_SOURCE | FLUTTER_BUILD_FILES and not any((isar_source, picker_source, startup_source, demo_source)):
            raise ValueError("注入清单包含未知源码文件")
        path = child(workspace, replacement["path"])
        original = base64.b64decode(replacement["original"], validate=True)
        original_sha = hashlib.sha256(original).hexdigest()
        current_sha = sha(path) if path.is_file() else None
        if current_sha != original_sha:
            if current_sha != replacement["updated"]:
                raise ValueError(f"隔离区源码已被修改，保留供核对：{path}")
            write_source(path, original)
            if sha(path) != original_sha:
                raise ValueError(f"隔离区源码还原校验失败：{path}")
    for name, expected in record["files"].items():
        if name not in (ENTRY, ADAPTER, PAWPAL_DEMO):
            raise ValueError("注入清单包含未知文件")
        path = child(workspace, name)
        if path.exists():
            if sha(path) != expected:
                raise ValueError(f"隔离区注入文件已被修改，保留供核对：{path}")
            path.unlink()
    journal.unlink()


def snapshot(config, directory):
    prefix = Path(config["source"]).relative_to(config["root"]).as_posix()
    tree = config["commit"] + (":" + prefix if prefix != "." else "")
    archive = directory.parent / (uuid.uuid4().hex + ".zip")
    directory.mkdir(parents=True, exist_ok=False)
    try:
        run([tool("git"), "archive", "--format=zip", "-o", archive, tree], config["root"], timeout=300)
        with zipfile.ZipFile(archive) as z:
            for item in z.infolist():
                dest = child(directory, item.filename)
                if (item.external_attr >> 16) & 0o170000 == 0o120000:
                    # The selected SDK is passed to the build separately.
                    if item.filename == ".fvm/flutter_sdk" or re.fullmatch(r"\.fvm/versions/[^/\\]+", item.filename):
                        continue
                    raise ValueError(f"快照含符号链接，需要在应用配置中处理：{item.filename}")
                if item.is_dir():
                    dest.mkdir(parents=True, exist_ok=True)
                else:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(item) as src, dest.open("xb") as out:
                        shutil.copyfileobj(src, out)
    finally:
        archive.unlink(missing_ok=True)


def identify(apk):
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    base = Path(sdk) if sdk else Path(tool("adb")).resolve().parents[1]
    candidates = list((base / "build-tools").glob("*/aapt.exe" if os.name == "nt" else "*/aapt"))
    if not candidates:
        raise ValueError("Android SDK 缺少 build-tools / aapt")
    exe = max(candidates, key=lambda x: tuple(map(int, re.findall(r"\d+", x.parent.name))))
    out = run([exe, "dump", "badging", apk]).decode("utf-8", "replace")
    package = re.search(r"(?m)^package: name='([\w.]+)'", out)
    activity = re.search(r"(?m)^launchable-activity: name='([\w.$]+)'", out)
    if not package or not activity:
        raise ValueError("APK 缺少可启动 Activity 或 applicationId")
    return dict(package=package[1], activity=activity[1], debug="application-debuggable" in out)


def build_failure(log, offset):
    with log.open("rb") as stream:
        stream.seek(offset)
        output = stream.read().decode("utf-8", errors="replace")
    dart_error = re.search(r"(?m)^.*:\s+Error: .+(?:\r?\n.*){0,2}", output)
    if dart_error:
        return dart_error[0][:1300]
    reason = output.partition("* What went wrong:")[2].partition("* Try:")[0].strip()
    return reason[:1300] if reason else output[-1300:].strip()


def produce(config, bundle, report):
    bundle.mkdir(parents=True, exist_ok=True)
    apk = bundle / "capture.apk"
    if config["mode"] == "apk":
        source = Path(config["source"])
        if sha(source) != config["input_sha"]:
            raise ValueError("排队后 APK 已变化，请重新创建任务")
        shutil.copyfile(source, apk)
        if sha(apk) != config["input_sha"]:
            raise ValueError("APK 复制校验失败")
        result = dict(mode="apk", sha256=sha(apk), **identify(apk))
    else:
        flutter = flutter_path()
        version_file = flutter.parent / "cache/flutter.version.json"
        version = read(version_file) if version_file.exists() else {"version":run([flutter, "--version"]).decode()}
        adapter = config.get("adapter_text") or DEFAULT_ADAPTER
        patch = capture_source_patch(config, source_patch(config))
        inputs = [config["root"],config["source"],config["commit"],str(flutter),version,WRAPPER,adapter,
                  FLUTTER_BUILD_COMPATIBILITY, bool(config.get("gallery"))]
        if patch:
            inputs.append(patch.signature)
        cache_key = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
        attestation = bundle / "build_attestation.json"
        previous = read(attestation) if attestation.is_file() else {}
        if (previous.get("build_inputs") == cache_key and apk.is_file()
                and sha(apk) == previous.get("sha256")):
            report("APK 构建输入一致，直接复用本批截图包")
            return previous
        if previous:
            report("APK 构建输入已变更或旧产物未通过校验，检查是否需要重新打包")
        cache = DATA / "cache" / cache_key
        record = cache / "build.json"
        cached = cache / "capture.apk"
        if record.exists() and cached.exists() and sha(cached) == read(record)["sha256"] and not config.get("rebuild"):
            report("复用与当前构建输入一致的缓存截图包")
            shutil.copyfile(cached, apk)
            result = dict(read(record), cache_hit=True)
        else:
            source_key = hashlib.sha256(json.dumps([config["root"],config["source"],config["commit"],str(flutter)]).encode()).hexdigest()
            pointer = DATA / "snapshots" / (source_key + ".json")
            if (pointer.exists() and child(DATA/"workspaces",read(pointer)["workspace"]).is_dir()
                    and not (DATA/"recovery"/(read(pointer)["workspace"]+".json")).exists()):
                workspace = child(DATA/"workspaces",read(pointer)["workspace"])
            else:
                workspace = DATA / "workspaces" / uuid.uuid4().hex[:12]
                report("正在提取指定 Git 提交")
                snapshot(config, workspace)
                save(pointer,dict(workspace=workspace.name))
            files = {ENTRY: WRAPPER.encode(), ADAPTER: adapter.encode()}
            if patch and patch.generated_path:
                files[patch.generated_path] = patch.generated_content
            if any(child(workspace, name).exists() for name in files):
                raise ValueError("应用已使用预留的注入文件名，已停止构建")
            journal = DATA / "recovery" / (workspace.name + ".json")
            recovery = dict(workspace=workspace.name, files={k:hashlib.sha256(v).hexdigest() for k,v in files.items()})
            replacements = flutter_build_edits(workspace)
            isar_updates = page_size.isar_edits(workspace)
            replacements.update(isar_updates)
            for overlay in (patch, *patch.additional) if patch else ():
                target = child(workspace, overlay.path)
                original = target.read_bytes()
                if original.replace(b"\r\n", b"\n") != overlay.original.replace(b"\r\n", b"\n"):
                    raise ValueError(f"截图隔离区源码与指定 Git 提交不一致：{overlay.path}")
                updated = overlay.updated.replace(b"\r\n", b"\n")
                if b"\r\n" in original:
                    updated = updated.replace(b"\n", b"\r\n")
                if (overlay.path in isar_updates and overlay.path.endswith(".dart")
                        and isar_updates[overlay.path][1] == page_size.isar_imports(original)):
                    updated = page_size.isar_imports(updated)
                elif overlay.path in replacements:
                    raise ValueError(f"截图源码补丁与 Flutter 构建适配修改同一文件：{overlay.path}")
                replacements[overlay.path] = (original, updated)
            picker_files = set()
            if config.get("gallery"):
                for candidate in (workspace / "lib").rglob("*.dart"):
                    if candidate.is_symlink():
                        continue
                    name = candidate.relative_to(workspace).as_posix()
                    original, current = replacements[name] if name in replacements else (None, candidate.read_bytes())
                    if b"image_picker" not in current:
                        continue
                    adjusted = capture_picker_timeout(current)
                    if adjusted != current:
                        replacements[name] = (original if original is not None else current, adjusted)
                        picker_files.add(name)
            recovery["replacements"] = [
                dict(path=name, original=base64.b64encode(original).decode("ascii"),
                     updated=hashlib.sha256(updated).hexdigest(), isar_16k=name in isar_updates,
                     picker_timeout=name in picker_files,
                     demo=next((item.demo_strategy for item in (patch, *patch.additional) if item.path == name), "") if patch else "",
                     startup=next((item.startup_strategy for item in (patch, *patch.additional)
                                   if item.path == name), "") if patch else "")
                for name, (original, updated) in replacements.items()
            ]
            save(journal, recovery)
            try:
                if patch:
                    report(f"正在启用 {config['name']} 截图专用启动")
                report(f"正在使用 Flutter {CAPTURE_FLUTTER_VERSION} 构建隔离快照")
                for name, (_, content) in replacements.items():
                    write_source(child(workspace, name), content)
                for name, content in files.items():
                    child(workspace, name).write_bytes(content)
                report("正在构建 Flutter Debug APK")
                log = bundle.parent / "build.log"
                with log.open("ab") as stream:
                    log_offset = stream.tell()
                    stream.write(f"\n--- Flutter {CAPTURE_FLUTTER_VERSION} Debug APK · {config['commit'][:12]} ---\n".encode("utf-8"))
                    stream.flush()
                    env = local_pub_environment(config["source"])
                    options = dict(cwd=workspace, stdout=stream, stderr=subprocess.STDOUT, env=env,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    args = [str(flutter), "build", "apk", "--debug", "--target", ENTRY]
                    if patch:
                        flags = {item.dart_define for item in (patch, *patch.additional) if item.dart_define}
                        if any(item.startup_strategy for item in (patch, *patch.additional)):
                            flags.add("APPCAPTURE_STARTUP=true")
                        args.extend(f"--dart-define={flag}" for flag in sorted(flags))
                    if env.get("PUB_CACHE"):
                        report("正在读取本机 Flutter 依赖缓存")
                        cached_deps = subprocess.run([str(flutter), "pub", "get", "--offline"], timeout=180, **options)
                        if cached_deps.returncode == 0:
                            args.append("--no-pub")
                        else:
                            report("本机依赖缓存不完整，正在从配置的仓库解析依赖")
                    report("正在构建 Flutter Debug APK")
                    proc = subprocess.run(args, timeout=2400, **options)
                if proc.returncode:
                    raise ValueError("Flutter 构建失败\n" + build_failure(log, log_offset))
                built = workspace / "build/app/outputs/flutter-apk/app-debug.apk"
                report("正在校验 16 KB APK 和原生库对齐")
                alignment = page_size.verify(built)
                metadata = identify(built)
                if not metadata["debug"]:
                    raise ValueError("APK 未标记 debuggable，停止移交")
                shutil.copyfile(built, apk)
            finally:
                try:
                    report("正在还原隔离区注入文件")
                finally:
                    restore(journal)
            result = dict(mode="source", commit=config["commit"], sha256=sha(apk), restored=True, probe=1,
                          workspace=str(workspace), flutter=version, cache_hit=False,
                          build_inputs=cache_key,
                          probe_signature=PROBE_SIGNATURE, build_compatibility=FLUTTER_BUILD_COMPATIBILITY,
                          page_size=alignment, **metadata)
            if patch:
                result["capture_source_patch"] = patch.signature
                result["startup_overlays"] = [{"path": item.path, "strategy": item.startup_strategy}
                                              for item in (patch, *patch.additional) if item.startup_strategy]
                result["demo_overlays"] = [{"path": item.path, "strategy": item.demo_strategy}
                                           for item in (patch, *patch.additional) if item.demo_strategy]
            cache.mkdir(parents=True, exist_ok=True)
            tmp = cache / "capture.tmp"
            shutil.copyfile(apk, tmp)
            tmp.replace(cached)
            save(record, result)
    save(bundle / "build_attestation.json", result)
    return result
