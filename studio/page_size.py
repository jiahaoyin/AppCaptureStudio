"""Verify the ZIP and ELF layout required by 16 KiB Android devices."""
import os
import re
import struct
from pathlib import Path
from zipfile import ZipFile

from .common import run, tool

PAGE_SIZE = 16384
ISAR_VERSION = "3.3.2"


def _elf_aligned(file):
    header = file.read(64)
    if len(header) != 64 or header[:4] != b"\x7fELF" or header[4] != 2 or header[5] not in (1, 2):
        return False
    endian = "<" if header[5] == 1 else ">"
    offset = struct.unpack_from(endian + "Q", header, 32)[0]
    size, count = struct.unpack_from(endian + "HH", header, 54)
    if size < 56 or not 0 < count <= 1024 or not 64 <= offset <= 1024 * 1024:
        return False
    file.seek(offset)
    loads = 0
    for _ in range(count):
        segment = file.read(size)
        if len(segment) != size:
            return False
        if struct.unpack_from(endian + "I", segment)[0] == 1:
            loads += 1
            physical_offset, address = struct.unpack_from(endian + "QQ", segment, 8)
            align = struct.unpack_from(endian + "Q", segment, 48)[0]
            if align < PAGE_SIZE or (address - physical_offset) % PAGE_SIZE:
                return False
    return loads > 0


def verify(apk):
    libraries = []
    incompatible = []
    with ZipFile(apk) as archive:
        for info in archive.infolist():
            if re.fullmatch(r"lib/(?:arm64-v8a|x86_64)/[^/]+\.so", info.filename):
                libraries.append(info.filename)
                with archive.open(info) as file:
                    if not _elf_aligned(file):
                        incompatible.append(info.filename)
    if incompatible:
        raise ValueError("16 KB ELF LOAD 未对齐：" + "、".join(incompatible))
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    root = Path(sdk) if sdk else Path(tool("adb")).resolve().parents[1]
    name = "zipalign.exe" if os.name == "nt" else "zipalign"
    candidates = [path for path in (root / "build-tools").glob(f"*/{name}")
                  if path.parent.name.split(".")[0].isdigit() and int(path.parent.name.split(".")[0]) >= 35]
    if not candidates:
        raise ValueError("16 KB APK 校验需要 Android SDK Build-Tools 35 或以上")
    executable = max(candidates, key=lambda path: tuple(map(int, re.findall(r"\d+", path.parent.name))))
    try:
        run([executable, "-c", "-P", "16", "4", apk])
    except ValueError as exc:
        raise ValueError("16 KB APK ZIP 对齐校验失败：" + str(exc)) from exc
    return {"bytes": PAGE_SIZE, "zip_verified": True, "elf_libraries": libraries}


def isar_edits(workspace):
    spec = workspace / "pubspec.yaml"
    if not spec.is_file():
        return {}
    original = spec.read_bytes()
    dependencies = ("isar", "isar_flutter_libs")
    expressions = {
        name: rb"(?m)^(  " + name.encode() + rb"):[ \t]*['\"]?\^?3\.1\.0\+1['\"]?[ \t]*(?:#[^\r\n]*)?(?=\r?$)"
        for name in dependencies
    }
    if not all(re.search(pattern, original) for pattern in expressions.values()):
        return {}
    updates = {}
    schemas = 0
    for path in (workspace / "lib").rglob("*.dart"):
        before = path.read_bytes()
        after = isar_imports(before)
        if path.name.endswith(".g.dart") and b"= CollectionSchema(" in before:
            schemas += 1
            after = after.replace(b"version: '3.1.0+1'", f"version: '{ISAR_VERSION}'".encode())
        if after != before:
            updates[path.relative_to(workspace).as_posix()] = before, after
    if not schemas or not updates:
        return {}
    after = original
    for name, pattern in expressions.items():
        updated_name = name.replace("isar", "isar_community", 1)
        after = re.sub(pattern, f"  {updated_name}: {ISAR_VERSION}".encode(), after)
    # Screenshot builds use the checked-in schemas. The newer generator requires a newer Dart.
    after = re.sub(rb"(?m)^  isar_generator:[^\r\n]*(?:\r?\n|$)", b"", after)
    updates["pubspec.yaml"] = original, after
    return updates


def isar_imports(source):
    return source.replace(b"package:isar/isar.dart", b"package:isar_community/isar.dart")
