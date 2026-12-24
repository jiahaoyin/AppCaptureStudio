"""Resolve Windows build proxies without modifying the user's Gradle configuration."""
import hashlib
import ipaddress
import os
import re
import socket
from pathlib import Path
from urllib.parse import urlsplit

from .common import run

ON_WINDOWS = os.name == "nt"


def _windows_settings():
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Internet Settings") as key:
            if not winreg.QueryValueEx(key, "ProxyEnable")[0]:
                return "", ""
            server = winreg.QueryValueEx(key, "ProxyServer")[0]
            try:
                bypass = winreg.QueryValueEx(key, "ProxyOverride")[0]
            except FileNotFoundError:
                bypass = ""
            return server, bypass
    except OSError:
        return "", ""


def _endpoint(value):
    try:
        uri = urlsplit(value if "://" in value else "http://" + value)
        host, port = uri.hostname, uri.port
    except ValueError:
        return None
    if (uri.scheme == "http" and host and port and re.fullmatch(r"[a-z0-9._:-]+", host)
            and not (uri.username or uri.password or uri.query or uri.fragment) and uri.path in ("", "/")):
        return host, port
    return None


def _authority(endpoint):
    host, port = endpoint
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def _reachable(endpoint):
    host, port = endpoint
    try:
        local = ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = host == "localhost"
    if not local:
        return True
    try:
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except OSError:
        return False


def _resolve(env):
    server, override = _windows_settings()
    schemes = ("http", "https")
    if "=" in server:
        assigned = dict(item.strip().split("=", 1) for item in server.split(";") if "=" in item)
    else:
        assigned = dict.fromkeys(schemes, server)
    checked = {}

    def active(values):
        result = {}
        for scheme in schemes:
            if endpoint := _endpoint(values.get(scheme, "").strip()):
                if endpoint not in checked:
                    checked[endpoint] = _reachable(endpoint)
                if checked[endpoint]:
                    result[scheme] = endpoint
        return result

    routes = active({key.strip().lower(): value for key, value in assigned.items()})
    source = "Windows 系统代理"
    if not routes:
        routes = active({scheme: env.get(scheme + "_proxy", env.get(scheme.upper() + "_PROXY", "")) for scheme in schemes})
        source = "进程代理" if routes else "直连"
        if server:
            source = f"Windows 系统代理不可用，已切换为{source}"
    endpoints = [f"{scheme.upper()} {_authority(endpoint)}" for scheme, endpoint in routes.items()]
    message = " · ".join([source, *endpoints])
    bypass = ["localhost", "127.0.0.1", "[::1]"]
    bypass += [item.strip() for item in re.split(r"[;,]", override + ";" + env.get("no_proxy", env.get("NO_PROXY", "")))
               if re.fullmatch(r"[\w.*:\[\]/-]+", item.strip())]
    return routes, list(dict.fromkeys(bypass)), message


def status():
    return _resolve(os.environ)[2] if ON_WINDOWS else "沿用当前构建环境"


def _gradle_home(env, data):
    original = Path(env.get("GRADLE_USER_HOME") or Path.home() / ".gradle").expanduser().resolve()
    key = hashlib.sha256(os.path.normcase(str(original)).encode()).hexdigest()[:12]
    home = data / "gradle-build" / key
    home.mkdir(parents=True, exist_ok=True)
    shared = ("caches", "wrapper", "jdks", "init.d")
    if any((original / name).is_dir() and not (home / name).exists() for name in shared):
        run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", r"""
$ErrorActionPreference = 'Stop'
foreach ($name in @('caches', 'wrapper', 'jdks', 'init.d')) {
    $source = Join-Path $env:APPCAPTURE_GRADLE_ORIGIN $name
    $target = Join-Path $env:APPCAPTURE_GRADLE_BUILD_HOME $name
    if ((Test-Path -LiteralPath $source -PathType Container) -and !(Test-Path -LiteralPath $target)) {
        New-Item -ItemType Junction -Path $target -Target $source | Out-Null
    }
}
"""], env={**env, "APPCAPTURE_GRADLE_ORIGIN": str(original), "APPCAPTURE_GRADLE_BUILD_HOME": str(home)})
    return original, home


def configure(env, data):
    """Configure only the subprocess environment and the workstation Gradle user home."""
    if not ON_WINDOWS:
        return status()
    routes, bypass, message = _resolve(env)
    original, home = _gradle_home(env, data)
    path = original / "gradle.properties"
    contents = path.read_bytes() if path.is_file() else b""
    # Java Properties uses the last occurrence of each key. Keep everything else byte-for-byte.
    lines = ["", "# AppCapture Studio build proxy"]
    for scheme in ("http", "https"):
        endpoint = routes.get(scheme)
        host, port = endpoint or ("", 80)
        lines.extend((f"systemProp.{scheme}.proxyHost={host}", f"systemProp.{scheme}.proxyPort={port}",
                      f"systemProp.{scheme}.proxyUser=", f"systemProp.{scheme}.proxyPassword="))
        env.pop(scheme + "_proxy", None)
        env.pop(scheme.upper() + "_PROXY", None)
        if endpoint:
            env[scheme.upper() + "_PROXY"] = "http://" + _authority(endpoint)
    env.pop("ALL_PROXY", None)
    env.pop("all_proxy", None)
    env.pop("no_proxy", None)
    env["NO_PROXY"] = ",".join(item.removeprefix("*") if item.startswith("*.") else item for item in bypass)
    gradle_bypass = "|".join("*" + item if item.startswith(".") else item for item in bypass if "/" not in item)
    lines.extend(("systemProp.socksProxyHost=", f"systemProp.http.nonProxyHosts={gradle_bypass}", ""))
    properties = home / "gradle.properties"
    payload = contents + (b"\n" if contents else b"") + "\n".join(lines).encode("utf-8")
    if not properties.is_file() or properties.read_bytes() != payload:
        properties.write_bytes(payload)
    env["GRADLE_USER_HOME"] = str(home)
    return message
