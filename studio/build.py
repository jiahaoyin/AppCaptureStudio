import base64
import hashlib
import json
import os
import posixpath
import re
import shutil
import subprocess
import uuid
import zipfile
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit
from urllib.request import url2pathname

from .common import DATA, child, read, run, save, sha, tool
from .models import DEFAULT_FLUTTER_VERSION, FLUTTER_VERSIONS
from .source_patches import PAWPAL_APP, PAWPAL_DEMO, REPLACEABLE_SOURCE, capture_source_patch, source_patch
from . import build_network, page_size, scene_context

ENTRY = "lib/appcapture_studio_entry.dart"
ADAPTER = "lib/appcapture_studio_adapter.dart"
WRAPPER = Path(__file__).with_name("capture_entry.dart").read_text(encoding="utf-8")
PROBE_SIGNATURE = hashlib.sha256(WRAPPER.encode()).hexdigest()
DEFAULT_ADAPTER = "Future<void> prepareCapture() async {}\n"
FLUTTER_BUILD_COMPATIBILITY = "flutter-3.44-theme-data-16k-picker-v4"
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


def flutter_path(version=DEFAULT_FLUTTER_VERSION):
    from .preferences import current

    if version not in FLUTTER_VERSIONS:
        raise ValueError(f"不支持的 Flutter 打包版本：{version}")
    filename = "flutter.bat" if os.name == "nt" else "flutter"
    configured = os.environ.get("APPCAPTURE_FLUTTER_SDK") or current()["flutter_sdk"]
    candidates = [Path(configured).expanduser()] if configured else []
    for variable in ("FVM_CACHE_PATH", "FVM_HOME"):
        if location := os.environ.get(variable):
            cache = Path(location).expanduser()
            candidates.extend((cache / version, cache / "versions" / version))
    candidates.append(Path.home() / "fvm" / "versions" / version)
    if executable := shutil.which("flutter"):
        candidates.append(Path(executable).parent.parent)
    for root in candidates:
        exe = root / "bin" / filename
        if exe.is_file():
            try:
                metadata = read(root / "bin/cache/flutter.version.json")
                if isinstance(metadata, dict) and metadata.get("frameworkVersion") == version:
                    return exe.resolve()
            except (OSError, ValueError):
                continue
    raise ValueError(f"未找到可用的 Flutter {version}。请核对 SDK 路径，或执行 fvm install {version}")


def flutter_build_edits(workspace, version=DEFAULT_FLUTTER_VERSION):
    updates = {}
    for name, key in ((".fvmrc", "flutter"), (".fvm/fvm_config.json", "flutterSdkVersion")):
        path = workspace / name
        if not path.is_file():
            continue
        original = path.read_bytes()
        text = original.decode("utf-8")
        text = re.sub(rf'("{key}"\s*:\s*")[^"]+', lambda match: match[1] + version, text)
        updated = text.encode("utf-8")
        if updated != original:
            updates[name] = (original, updated)
    return updates


def capture_picker_timeout(content):
    """Allow the real Android picker time to visit the verified batch album in an isolated build."""
    return re.sub(rb"(\.pick(?:Multi)?Image\([^();]{0,320}\)\s*\.timeout\(\s*const\s+Duration\(\s*seconds:\s*)(\d+)(\s*\)\s*\))",
                  lambda m: m[1] + str(max(75, int(m[2]))).encode() + m[3], content)


def _material_theme_data(content):
    """Migrate only old Material ThemeData values in the isolated Debug source."""
    if b"ThemeData" not in content or b"package:flutter/material.dart" not in content:
        return content
    from .planning import _NON_CODE, _dart_pairs, _direct_args

    # Single-byte decoding keeps the offsets valid for UTF-8 and CRLF files.
    source = content.decode("latin1")
    # The shared lexical mask handles flat comments. A nested Dart block
    # comment could otherwise expose example code after its first closing tag.
    if "/*" in source and any(m[0].startswith("/*") and "/*" in m[0][2:] for m in _NON_CODE.finditer(source)):
        return content
    code = _NON_CODE.sub(lambda match: " " * len(match[0]), source)
    material = re.compile(r"""\s*(['"])package:flutter/material\.dart\1(?:\s+as\s+(\w+))?\s*;""")
    imports = (material.match(source, m.end()) for m in re.finditer(r"\bimport\b", code))
    prefixes = {m[2] or "" for m in imports if m}
    if not prefixes or re.search(r"\b(?:class|typedef|mixin|enum)\s+(?:ThemeData|CardTheme|DialogTheme)\b", code):
        return content
    pairs = _dart_pairs(code)
    insertions = set()
    for call in re.finditer(r"(?<![\w$.])(?:(\w+)\.)?ThemeData(?:\.raw)?\s*\(", code):
        if (call[1] or "") not in prefixes:
            continue
        for left, right in _direct_args(code, pairs, call.end() - 1):
            arg = re.match(r"\s*(cardTheme|dialogTheme)\s*:\s*(?:const\s+)?(?:(\w+)\.)?"
                           r"(CardTheme|DialogTheme)\s*\(", code[left:right])
            if not arg or (arg[2] or "") not in prefixes or arg[1].casefold() != arg[3].casefold():
                continue
            opening = left + arg.end() - 1
            end = pairs.get(opening)
            if end is None or end >= right or code[end+1:right].strip():
                continue
            if any(re.match(r"\s*(?:child|key|data)\s*:", code[a:b]) for a, b in _direct_args(code, pairs, opening)):
                continue
            insertions.add(left + arg.end(3))
    for offset in sorted(insertions, reverse=True):
        content = content[:offset] + b"Data" + content[offset:]
    return content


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
    if project_relative := record.get("project_relative"):
        workspace = child(workspace, project_relative)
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
        theme_source = (replacement.get("material_theme_data") is True and name.startswith("lib/")
                        and name.endswith(".dart") and ".." not in name.split("/"))
        if name not in REPLACEABLE_SOURCE | FLUTTER_BUILD_FILES and not any(
                (isar_source, picker_source, startup_source, demo_source, theme_source)):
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
        if name not in (ENTRY, ADAPTER, PAWPAL_DEMO) and name not in scene_context.INJECTED:
            raise ValueError("注入清单包含未知文件")
        path = child(workspace, name)
        if path.exists():
            if sha(path) != expected:
                raise ValueError(f"隔离区注入文件已被修改，保留供核对：{path}")
            path.unlink()
    journal.unlink()


def snapshot_layout(config):
    """Resolve the app and same-revision, same-repository Pub path dependencies."""
    from yaml import YAMLError, safe_load

    root, commit = Path(config["root"]), config["commit"]
    app = Path(config["source"]).relative_to(root).as_posix()
    git = tool("git")
    specs = {}

    def spec(folder, filename="pubspec.yaml", optional=False):
        name = posixpath.join(folder, filename) if folder != "." else filename
        key = (folder, filename)
        if key in specs:
            return specs[key]
        try:
            raw = run([git, "show", f"{commit}:{name}"], root)
        except (OSError, ValueError) as exc:
            if optional:
                specs[key] = {}
                return {}
            raise ValueError(f"Git 提交中缺少 Flutter 依赖清单：{name}。请核对本地依赖路径并提交源码。") from exc
        try:
            value = safe_load(raw) or {}
        except (YAMLError, UnicodeError) as exc:
            raise ValueError(f"Flutter 依赖清单无法读取：{name}") from exc
        if not isinstance(value, dict):
            raise ValueError(f"Flutter 依赖清单必须是对象：{name}")
        specs[key] = value
        return value

    def relative_to(folder, local_path):
        if (not isinstance(local_path, str) or not local_path.strip() or
                "\x00" in local_path or PureWindowsPath(local_path).drive or local_path.startswith(("/", "\\"))):
            raise ValueError(f"截图构建只支持同一 Git 仓库中的相对路径依赖：{local_path!r}")
        target = posixpath.normpath(posixpath.join(folder, local_path.replace("\\", "/")))
        if target == ".." or target.startswith("../") or target.startswith("/"):
            raise ValueError(f"Flutter 依赖路径已超出当前 Git 仓库：{local_path}")
        return target

    seen = set()
    workspace_files = set()
    pending = [app]
    if spec(app).get("resolution") == "workspace":
        parent = posixpath.dirname(app) or "."
        while True:
            members = spec(parent, optional=True).get("workspace")
            if isinstance(members, list):
                workspace_files.add(posixpath.normpath(posixpath.join(parent, "pubspec.yaml")))
                for name in ("pubspec.lock", "pubspec_overrides.yaml"):
                    file = posixpath.normpath(posixpath.join(parent, name))
                    try:
                        run([git, "cat-file", "-e", f"{commit}:{file}"], root)
                    except (OSError, ValueError):
                        continue
                    workspace_files.add(file)
                if any(not isinstance(item, str) or any(ch in item for ch in "*?[]{}") for item in members):
                    raise ValueError("截图构建需要在 Pub workspace 中明确列出各应用与依赖目录")
                pending.extend(relative_to(parent, item) for item in members)
                pending.append(parent)
                break
            if parent == ".":
                raise ValueError("项目声明使用 Pub workspace，但固定提交中未找到上级 workspace 清单")
            parent = posixpath.dirname(parent) or "."

    while pending:
        folder = pending.pop()
        if folder in seen:
            continue
        seen.add(folder)
        if len(seen) > 64:
            raise ValueError("Flutter 同仓相对路径依赖数量超过隔离构建上限")
        for manifest in (spec(folder), spec(folder, "pubspec_overrides.yaml", optional=True)):
            for section in ("dependencies", "dev_dependencies", "dependency_overrides"):
                declared = manifest.get(section) or {}
                if not isinstance(declared, dict):
                    continue
                for descriptor in declared.values():
                    if isinstance(descriptor, dict) and "path" in descriptor:
                        pending.append(relative_to(folder, descriptor["path"]))
    if app == ".":
        return ".", ()
    # Keep old standalone snapshots flat. A monorepo snapshot preserves original
    # repository-relative paths (including any workspace configuration files).
    if seen == {app} and not workspace_files:
        return ".", ()
    if "." in seen:
        return app, ()
    roots = sorted(seen | workspace_files)
    selected = tuple(path for path in roots if not any(path.startswith(parent + "/") for parent in seen if parent != path))
    return app, selected


def snapshot(config, directory, layout=None):
    prefix = Path(config["source"]).relative_to(config["root"]).as_posix()
    relative, paths = layout or (".", ())
    tree = config["commit"]
    if relative == "." and prefix != ".":
        tree += ":" + prefix
    archive = directory.parent / (uuid.uuid4().hex + ".zip")
    directory.mkdir(parents=True, exist_ok=False)
    try:
        args = [tool("git"), "archive", "--format=zip", "-o", archive, tree]
        if paths:
            args.extend(("--", *paths))
        run(args, config["root"], timeout=300)
        with zipfile.ZipFile(archive) as z:
            for item in z.infolist():
                dest = child(directory, item.filename)
                if (item.external_attr >> 16) & 0o170000 == 0o120000:
                    # The selected SDK is passed to the build separately.
                    if re.search(r"(?:^|/)\.fvm/(?:flutter_sdk|versions/[^/\\]+)$", item.filename):
                        continue
                    raise ValueError(f"快照含符号链接，需要在应用配置中处理：{item.filename}")
                if item.is_dir():
                    dest.mkdir(parents=True, exist_ok=True)
                else:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(item) as src, dest.open("xb") as out:
                        shutil.copyfileobj(src, out)
    except Exception:
        shutil.rmtree(directory)
        raise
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
    # Flutter retries Gradle downloads in the same log. Only the last failed
    # attempt describes the blocker the operator can still act on.
    output = output.rsplit("Retrying Gradle Build:", 1)[-1]
    dart_error = re.search(r"(?m)^.*:\s+Error: .+(?:\r?\n.*){0,2}", output)
    if dart_error:
        return dart_error[0][:1300]
    reason = output.rpartition("* What went wrong:")[2].partition("* Try:")[0].strip() if "* What went wrong:" in output else ""
    missing = re.search(r"Failed to find target with hash string ['\"]android-(\d{2,3})['\"]", reason)
    if missing:
        module = re.search(r"task ':(\w+):", reason)
        owner = module[1] if module else "当前构建"
        return f"{owner} 需要 Android SDK Platform {missing[1]}，请在当前 SDK 中补齐 platforms;android-{missing[1]} 后重试"
    return reason[:1300] if reason else output[-1300:].strip()


def _version_tuple(value):
    match = re.match(r"\s*(\d+)\.(\d+)(?:\.(\d+))?", str(value or ""))
    return tuple(int(part or 0) for part in match.groups()) if match else None


def validate_dart_sdk_compatibility(config, flutter_metadata):
    """Fail before snapshot/build when pubspec requires a newer Dart SDK."""
    required = None
    source = Path(config.get("source", ""))
    root = Path(config.get("root", ""))
    try:
        # A queued checkout may be represented only by a Git tree in tests or
        # a remote snapshot. In that case the normal pub step remains the
        # authority and this fast preflight has nothing to inspect.
        if not (source / "pubspec.yaml").is_file():
            return
        relative = source.relative_to(root).as_posix()
        manifest = f"{relative}/pubspec.yaml" if relative != "." else "pubspec.yaml"
        raw = run([tool("git"), "show", f"{config['commit']}:{manifest}"], root).decode("utf-8", "replace")
        environment = re.search(r"(?ms)^environment:\s*(.*?)(?=^\S|\Z)", raw)
        sdk = re.search(r"(?m)^\s*sdk:\s*[\"']?([^\"'\r\n]+)", environment[1] if environment else "")
        lower = re.search(r">=\s*(\d+\.\d+(?:\.\d+)?)", sdk[1]) if sdk else None
        required = lower[1] if lower else None
    except (OSError, ValueError, KeyError):
        return
    actual = flutter_metadata.get("dartSdkVersion") if isinstance(flutter_metadata, dict) else None
    if required and _version_tuple(actual) and _version_tuple(actual) < _version_tuple(required):
        raise ValueError(
            f"所选 Flutter {flutter_metadata.get('frameworkVersion', '未知')} 搭载 Dart {actual}，"
            f"低于项目 pubspec 要求的 Dart {required}。请切换到兼容的 Flutter 打包版本后重试"
        )


class _OptionalSceneBuildFailed(ValueError):
    pass


def produce(config, bundle, report):
    modules, context = scene_context.adapter(config, WRAPPER)
    try:
        return _produce(config, bundle, report, modules, context)
    except _OptionalSceneBuildFailed:
        # The first attempt has already restored its entire isolated snapshot.
        # Use a separate cache identity and unchanged normal execution recipe.
        report("场景适配器编译未通过，已还原隔离区，改用原始 Debug 导航和实拍流程")
        return _produce(config, bundle, report, {}, {})


def _produce(config, bundle, report, modules, context):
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
        requested_version = config.get("flutter_version", DEFAULT_FLUTTER_VERSION)
        flutter = flutter_path(requested_version)
        layout = snapshot_layout(config)
        version = read(flutter.parent / "cache/flutter.version.json")
        if version.get("frameworkVersion") != requested_version:
            raise ValueError(f"已选 Flutter {requested_version} 的 SDK 版本信息已变化，请检查安装目录")
        validate_dart_sdk_compatibility(config, version)
        adapter = config.get("adapter_text") or DEFAULT_ADAPTER
        patch = capture_source_patch(config, source_patch(config))
        inputs = [config["root"],config["source"],config["commit"],str(flutter),version,WRAPPER,adapter,
                  FLUTTER_BUILD_COMPATIBILITY, bool(config.get("gallery")), layout]
        if config.get("scene_mode"):
            inputs.extend(["verified-named-pages-v2", context.get("digest")])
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
            source_key = hashlib.sha256(json.dumps([config["root"],config["source"],config["commit"],str(flutter),layout,FLUTTER_BUILD_COMPATIBILITY]).encode()).hexdigest()
            pointer = DATA / "snapshots" / (source_key + ".json")
            if (pointer.exists() and child(DATA/"workspaces",read(pointer)["workspace"]).is_dir()
                    and not (DATA/"recovery"/(read(pointer)["workspace"]+".json")).exists()):
                workspace = child(DATA/"workspaces",read(pointer)["workspace"])
            else:
                workspace = DATA / "workspaces" / uuid.uuid4().hex[:12]
                report("正在提取指定 Git 提交")
                snapshot(config, workspace, layout)
                save(pointer,dict(workspace=workspace.name))
            base_workspace = workspace
            if layout[0] != ".":
                workspace = child(base_workspace, layout[0])
            files = {ENTRY: WRAPPER.encode(), ADAPTER: adapter.encode(), **modules}
            if patch and patch.generated_path:
                files[patch.generated_path] = patch.generated_content
            if any(child(workspace, name).exists() for name in files):
                raise ValueError("应用已使用预留的注入文件名，已停止构建")
            journal = DATA / "recovery" / (base_workspace.name + ".json")
            recovery = dict(workspace=base_workspace.name, project_relative=layout[0] if layout[0] != "." else "", files={k:hashlib.sha256(v).hexdigest() for k,v in files.items()})
            replacements = flutter_build_edits(workspace, requested_version)
            isar_updates = page_size.isar_edits(workspace)
            replacements.update(isar_updates)
            if isar_updates and scene_context.STORAGE in files:
                path = scene_context.STORAGE
                files[path] = page_size.isar_imports(files[path])
                recovery["files"][path] = hashlib.sha256(files[path]).hexdigest()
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
            picker_files, theme_files = set(), set()
            if config.get("gallery") or requested_version == "3.44.8":
                for candidate in (workspace / "lib").rglob("*.dart"):
                    if candidate.is_symlink():
                        continue
                    name = candidate.relative_to(workspace).as_posix()
                    original, current = replacements[name] if name in replacements else (None, candidate.read_bytes())
                    adjusted = _material_theme_data(current) if requested_version == "3.44.8" else current
                    if adjusted != current:
                        theme_files.add(name)
                    if config.get("gallery") and b"image_picker" in adjusted:
                        with_picker = capture_picker_timeout(adjusted)
                        if with_picker != adjusted:
                            picker_files.add(name)
                        adjusted = with_picker
                    if adjusted != current:
                        replacements[name] = (original if original is not None else current, adjusted)
            recovery["replacements"] = [
                dict(path=name, original=base64.b64encode(original).decode("ascii"),
                     updated=hashlib.sha256(updated).hexdigest(), isar_16k=name in isar_updates,
                     picker_timeout=name in picker_files, material_theme_data=name in theme_files,
                     demo=next((item.demo_strategy for item in (patch, *patch.additional) if item.path == name), "") if patch else "",
                     startup=next((item.startup_strategy for item in (patch, *patch.additional)
                                   if item.path == name), "") if patch else "")
                for name, (original, updated) in replacements.items()
            ]
            save(journal, recovery)
            try:
                if theme_files:
                    report(f"已为 Flutter {requested_version} 临时适配 {len(theme_files)} 个文件的 Material 主题参数")
                if patch:
                    report(f"正在启用 {config['name']} 截图专用启动")
                report(f"正在使用 Flutter {requested_version} 构建隔离快照")
                for name, (_, content) in replacements.items():
                    write_source(child(workspace, name), content)
                for name, content in files.items():
                    child(workspace, name).write_bytes(content)
                route_spec, scene_pages = "", []
                if config.get("scene_mode"):
                    from .scene_routes import for_build
                    route_spec, scene_pages = for_build(workspace)
                    if scene_pages:
                        report(f"已核实 {len(scene_pages)} 个业务页面的原生导航回调")
                log = bundle.parent / "build.log"
                with log.open("ab") as stream:
                    log_offset = stream.tell()
                    stream.write(f"\n--- Flutter {requested_version} Debug APK · {config['commit'][:12]} ---\n".encode("utf-8"))
                    stream.flush()
                    env = local_pub_environment(config["source"])
                    network = build_network.configure(env, DATA)
                    report(f"构建网络 · {network}")
                    stream.write(f"构建网络 · {network}\n".encode("utf-8"))
                    stream.flush()
                    options = dict(cwd=workspace, stdout=stream, stderr=subprocess.STDOUT, env=env,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    args = [str(flutter), "build", "apk", "--debug", "--target", ENTRY]
                    if route_spec:
                        args.append("--dart-define=ACS_NAMED_PAGES=" + route_spec)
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
                    error = build_failure(log, log_offset)
                    if modules:
                        raise _OptionalSceneBuildFailed(error)
                    raise ValueError("Flutter 构建失败\n" + error)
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
            if context:
                result["scene_context"] = context
            if scene_pages:
                result["scene_pages"] = scene_pages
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
