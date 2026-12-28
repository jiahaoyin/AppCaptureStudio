"""Start or reuse an explicitly selected Android Virtual Device."""
import hashlib
import json
import os
import re
import shlex
import socket
import subprocess
import threading
import time
from pathlib import Path

from . import preferences
from .capture import devices
from .common import DATA, read, run, save, tool

_LOCK = threading.Lock()
_STARTING = {}
_PORTS = range(5554, 5682, 2)
_AVD_NAME = re.compile(r"[\w.-]+")
_SERIAL = re.compile(r"emulator-(\d+)")
_EMULATOR = re.compile(r"(?:emulator(?:-headless)?|qemu-system-[\w-]+|qemu-kvm)(?:\.exe)?", re.I)


def executable(configured=None):
    override = (preferences.current()['emulator_path'] if configured is None else configured) or os.environ.get('APPCAPTURE_EMULATOR', '')
    if override:
        candidate = Path(override).resolve()
        if not candidate.is_file() or candidate.name.lower() not in {'emulator','emulator.exe'}:
            raise ValueError('模拟器路径应指向 Android SDK 的 emulator.exe')
        return candidate
    filename = 'emulator.exe' if os.name=='nt' else 'emulator'
    for var in ('ANDROID_HOME','ANDROID_SDK_ROOT'):
        if os.environ.get(var):
            candidate=Path(os.environ[var])/'emulator'/filename
            if candidate.is_file():return candidate
    return Path(tool('emulator'))


def saved_names(exe):
    output=run([exe,'-list-avds'],timeout=12).decode('utf-8','replace')
    return sorted({v.strip() for v in output.splitlines() if re.fullmatch(r'[\w.-]+',v.strip())})


def running(connected):
    result={}
    for device in connected:
        serial=device['serial']
        if re.fullmatch(r'emulator-\d+',serial) and device['state']=='device':
            try:
                answer=run([tool('adb'),'-s',serial,'emu','avd','name'],timeout=4).decode().splitlines()
                if answer and re.fullmatch(r'[\w.-]+',answer[0].strip()):
                    result.setdefault(answer[0].strip(),[]).append(serial)
            except (OSError,ValueError):pass
    return result


def single_instance(name, connected=None):
    connected = devices() if connected is None else connected
    online = running(connected).get(name, [])
    host = host_instances().get(name, set())
    instances = set(online) | {serial for serial in host if serial}
    if len(instances) > 1:
        ports = "、".join(sorted(instances))
        raise ValueError(f"专用截图模拟器 {name} 检测到多个实例（{ports}），请只保留一个")
    if "" in host:
        raise ValueError(f"无法确认专用截图模拟器 {name} 的实例端口，请通过工作站启动")
    if len(online) != 1:
        raise ValueError(f"专用截图模拟器 {name} 尚未通过 ADB 确认在线")
    return online[0]


def host_instances():
    """Find named emulators even when they have no ADB transport."""
    if os.name == "nt":
        command = (
            "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
            "$instances = Get-CimInstance Win32_Process -Filter "
            '"Name=\'emulator.exe\' OR Name=\'emulator-headless.exe\' OR Name LIKE \'qemu-system%.exe\'" '
            "-ErrorAction Stop; ConvertTo-Json -Compress -InputObject @($instances | Select-Object Name,CommandLine)"
        )
        rows = json.loads(run([tool("powershell"), "-NoProfile", "-NonInteractive", "-Command", command],
                              timeout=12).decode("utf-8"))
        processes = [(row["Name"], row["CommandLine"] or "") for row in rows]
    else:
        output = run(["ps", "-ax", "-o", "comm=,args="], timeout=8).decode(errors="replace")
        processes = [(Path(exe).name, command)
                     for line in output.splitlines() if len(parts := line.split(None, 1)) == 2
                     for exe, command in [parts]]
    instances = {}
    for exe, command in processes:
        if not _EMULATOR.fullmatch(exe):
            continue
        try:
            args = iter(shlex.split(command, posix=os.name != "nt"))
            name, port = "", ""
            for arg in args:
                if arg == "-avd":
                    name = next(args, "").strip('"')
                elif arg.startswith("@"):
                    name = arg[1:].strip('"')
                elif arg in ("-port", "-ports"):
                    port = next(args, "").strip('"').split(",")[0]
        except ValueError:
            continue
        if _AVD_NAME.fullmatch(name):
            serial = "emulator-" + port if port.isdecimal() and int(port) in _PORTS else ""
            instances.setdefault(name, set()).add(serial)
    return instances


def inventory(connected):
    exe = executable()
    live = running(connected)
    host = host_instances()
    return {"executable": str(exe), "profiles": [
        {"name": name, "serials": live.get(name, []),
         "instances": sorted(serial for serial in host.get(name, ()) if serial),
         "starting": bool(host.get(name)) and not live.get(name)}
        for name in saved_names(exe)
    ]}


def free_port(connected, preferred=None):
    busy={d['serial'] for d in connected}
    ports = [preferred, *(port for port in _PORTS if port != preferred)] if preferred in _PORTS else _PORTS
    for port in ports:
        if f'emulator-{port}' in busy:continue
        try:
            with socket.socket() as console, socket.socket() as adb:
                console.bind(('127.0.0.1',port));adb.bind(('127.0.0.1',port+1))
            return port
        except OSError:continue
    raise ValueError('没有可用的 Android 模拟器端口')


def booted(serial):
    adb=[tool('adb'),'-s',serial,'shell']
    try:
        # A software AVD can publish sys.boot_completed before PackageManager
        # is responsive. Keep both checks but only pay for one shell startup.
        reply = run([*adb, 'getprop sys.boot_completed && pm path android'], timeout=25)
        lines = reply.strip().splitlines()
        return bool(lines and lines[0].strip() == b'1' and
                    any(line.startswith(b'package:/') for line in lines[1:]))
    except ValueError:return False


def _last_instance(marker, name):
    try:
        saved = read(marker)
    except (ValueError, OSError):
        return {}
    return saved if isinstance(saved, dict) and saved.get("name") == name else {}


def _start(exe, name, port, log):
    log.parent.mkdir(parents=True, exist_ok=True)
    args = [str(exe), "-avd", name, "-read-only", "-no-snapshot", "-no-audio", "-port", str(port)]
    env = os.environ.copy()
    options = {}
    if os.name == "nt":
        scratch = DATA / "emulator-temp"
        scratch.mkdir(parents=True, exist_ok=True)
        env.update(TEMP=str(scratch), TMP=str(scratch))
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 1  # SW_SHOWNORMAL
        options["startupinfo"] = startup
    with log.open("ab") as stream:
        stream.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} {name} emulator-{port} · 窗口模式 ---\n".encode())
        stream.flush()
        return subprocess.Popen(args, cwd=exe.parent, stdout=stream, stderr=subprocess.STDOUT, env=env, **options)


def device_targets(selected):
    """Collapse AVD names and emulator serials to one target per profile."""
    if not any(_SERIAL.fullmatch(target) for target in selected):
        return list(dict.fromkeys(selected))
    aliases = {}
    for instances in (host_instances(), running(devices())):
        for name, serials in instances.items():
            aliases.update({serial: f"avd:{name}" for serial in serials if serial})
    if len(selected) > 1 and any(_SERIAL.fullmatch(target) and target not in aliases for target in selected):
        raise ValueError("存在无法确认归属的模拟器端口，请按 AVD 名称选择设备")
    return list(dict.fromkeys(aliases.get(target, target) for target in selected))


def ensure(name, report=lambda text: None, timeout=240, *, guard=None):
    with _LOCK:
        exe = executable()
        if name not in saved_names(exe):
            raise ValueError("本机没有这个 AVD：" + name)
        log = DATA / "emulator-logs" / (hashlib.sha256(name.encode()).hexdigest()[:12] + ".log")
        marker = log.with_suffix(".json")
        saved = _last_instance(marker, name)
        previous = _SERIAL.fullmatch(str(saved.get("serial", "")))
        preferred = int(previous[1]) if previous else None
        started = _STARTING.get(name)
        if started is not None and started.poll() is not None:
            _STARTING.pop(name)
            started = None
        reported = ""
        reconnected = set()
        deadline = time.monotonic() + timeout
        while True:
            if guard:
                guard()
            connected = devices()
            live = running(connected).get(name, [])
            if len(live) > 1:
                raise ValueError(f"{name} 有多个在线实例（{'、'.join(live)}），请保留一个实例")
            if live and booted(live[0]):
                serial = live[0]
                _STARTING.pop(name, None)
                if saved.get("serial") != serial:
                    save(marker, {"name": name, "serial": serial, "at": time.time()})
                return serial
            if started is not None and started.poll() is not None:
                _STARTING.pop(name, None)
                raise ValueError(f"模拟器 {name} 启动失败，退出码 {started.returncode}。日志：{log}")
            if not live and started is None:
                existing = host_instances().get(name, set())
                if existing:
                    ports = "、".join(sorted(serial for serial in existing if serial))
                    note = f"等待已有模拟器恢复 ADB · {name}" + (f" · {ports}" if ports else "")
                    for device in connected:
                        serial = device["serial"]
                        if device["state"] == "offline" and serial in existing and serial not in reconnected:
                            reconnected.add(serial)
                            try:
                                run([tool("adb"), "-s", serial, "reconnect"], timeout=5)
                            except (ValueError, OSError):
                                pass
                elif time.monotonic() < deadline:
                    if guard:
                        guard()
                    port = free_port(connected, preferred)
                    started = _start(exe, name, port, log)
                    _STARTING[name] = started
                    saved = {"name": name, "serial": f"emulator-{port}", "pid": started.pid, "at": time.time()}
                    save(marker, saved)
                    note = f"已打开模拟器窗口，等待 Android 就绪 · {name} · emulator-{port}"
                else:
                    note = ""
            elif live:
                note = f"正在等待 Android 和包管理器就绪 · {name} · {live[0]}"
            else:
                note = reported
            if note and note != reported:
                report(note)
                reported = note
            if time.monotonic() >= deadline:
                raise ValueError(f"等待 {name} 启动或 ADB 恢复超时。日志：{log}")
            time.sleep(min(2, max(0, deadline - time.monotonic())))
