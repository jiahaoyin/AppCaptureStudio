import hashlib
import io
import json
import re
import shlex
import subprocess
import time
import unicodedata
import uuid
import xml.etree.ElementTree as ET

from PIL import Image, ImageChops, ImageStat

from .common import run, sha, tool
from .models import Action, FEEDBACK_PAGE, REPORT_ACTION

FIRST_LAUNCH_TERMS = "应用首启条款待确认。请在模拟器内核对并处理条款页，然后授权继续采集。"
FEEDBACK_FORM_FIELDS = {"submit", "send", "description", "enter details...", "提交", "发送", "问题描述"}
EXACT_MARKERS = ("icon:", "widget:", "source:", "key:", "semantics:", "checkbox:", "enabled:")
LOADING_LABEL = re.compile(r"^(?:(?:loading|opening|initializing|preparing|please wait|正在(?:加载|初始化|读取)|请稍候)|(?:loading\b|opening\b|initializing\b|preparing\b|please wait\b|正在(?:加载|初始化|读取)|请稍候).*(?:\.\.\.|…))$", re.I)
EMPTY_LABEL = re.compile(r"^(?:no [\w -]+ yet|no results(?: found)?|nothing here yet|暂无.+)$", re.I)


def screen_state(labels):
    if blocker := Device.startup_blocker(labels):
        return blocker, []
    loading = list(dict.fromkeys(label for label in labels if LOADING_LABEL.fullmatch(label.strip())))
    if loading:
        return "loading", loading[:4]
    empty = list(dict.fromkeys(label for label in labels if EMPTY_LABEL.fullmatch(label.strip())))
    return ("empty", empty[:4]) if empty else ("page", [])


def label_text(value):
    value = unicodedata.normalize("NFKC", value).translate(str.maketrans({"’": "'", "‘": "'", "\u200b": "", "\u00ad": ""}))
    return " ".join(value.casefold().split())


def page_marker_pattern(marker):
    text = re.escape(label_text(marker))
    if marker.startswith(EXACT_MARKERS):
        return re.compile(rf"^{text}$")
    return re.compile(rf"(?<![A-Za-z0-9]){text}(?![A-Za-z0-9])")


def capture_blockers(labels, required, excludes):
    visible = [label_text(text) for text in labels]
    rejected = [label for label in excludes if any(label_text(label) in text for text in visible)]
    rejected.extend(label for label in labels if LOADING_LABEL.fullmatch(label.strip()))
    if not any(EMPTY_LABEL.fullmatch(label.strip()) for label in required):
        rejected.extend(label for label in labels if EMPTY_LABEL.fullmatch(label.strip()))
    if blocker := Device.startup_blocker(labels):
        rejected.append("首启流程尚未结束：" + blocker)
    return tuple(dict.fromkeys(rejected))


def startup_tap_evidence(action):
    """A declared consent tap can also be proved by its control and exact screen labels."""
    labels = tuple(label for label in action.before or () if not label.startswith("widget:"))
    if (action.kind == "tap" and action.source_ref and not action.stable_ref
            and not action.match_index and not action.within and not action.anchor
            and len(labels) < len(action.before or ()) and Device.terms_screen(labels)
            and label_text(action.label) in {label_text(label) for label in labels}):
        return (*labels, action.source_ref)
    return ()


def startup_control_visible(rows, evidence):
    if not evidence:
        return False
    *labels, reference = evidence
    visible = {label_text(row["label"]) for row in rows}
    points = {(row.get("x"), row.get("y")) for row in rows if label_text(row["label"]) == label_text(reference)}
    return {label_text(label) for label in labels} <= visible and len(points) == 1 and (None, None) not in points


def devices():
    lines = run([tool("adb"), "devices", "-l"]).decode().splitlines()
    result = []
    for line in lines:
        parts = line.split()
        if len(parts) < 2 or parts[1] not in {"device", "offline", "unauthorized", "recovery"}:
            continue
        model = next((p[6:] for p in parts if p.startswith("model:")), parts[0])
        result.append(dict(serial=parts[0], state=parts[1], model=model))
    return result


class PageWaitError(ValueError):
    def __init__(self, labels, matched=(), *, screenshot=False, blocked_by=(), screen_labels=(),
                 candidate_count=0, candidates=(), missing_anchor=None, unsettled=False):
        self.labels = tuple(labels)
        self.matched = tuple(matched)
        self.missing = tuple(label for label in self.labels if label not in self.matched)
        self.blocked_by = tuple(blocked_by)
        self.screen_labels = tuple(screen_labels)
        self.candidate_count = candidate_count
        self.candidates = tuple(candidates)
        self.unsettled = unsettled
        description = "、".join(self.missing or self.labels)
        if missing_anchor:
            super().__init__(f"等待页面控件超时：{description}（未在同一实例验证锚点「{missing_anchor}」）")
            return
        if candidate_count > 1:
            super().__init__(f"等待页面控件超时：{'、'.join(self.labels)}（已识别 {candidate_count} 处匹配控件，无法唯一定位）")
            return
        if self.blocked_by:
            super().__init__("等待截图页面超时，仍显示：" + "、".join(self.blocked_by))
            return
        if unsettled:
            super().__init__("页面标记已齐全，未能确认画面稳定")
            return
        action = "等待截图页面超时，未同时看到" if screenshot else "等待页面控件超时"
        super().__init__(f"{action}：{description}")


class CapturePresentationError(PageWaitError):
    def __init__(self, reason, *, blocked_by=(), screen_labels=(), picture_issue=None, snapshot=None):
        super().__init__((), screenshot=True, blocked_by=blocked_by, screen_labels=screen_labels)
        self.reason = reason
        self.picture_issue = picture_issue
        self.snapshot = snapshot
        self.args = (f"截图选题校验未通过 · {reason}",)


class DemoNotReady(PageWaitError):
    def __init__(self, target, failure):
        super().__init__(failure.labels, failure.matched, blocked_by=failure.blocked_by,
                         screen_labels=failure.screen_labels)
        self.args = (f"「{target.title}」演示内容未就绪 · {'、'.join(self.missing)}",)


class ForegroundLost(ValueError):
    def __init__(self, expected, observed):
        self.observed = observed
        super().__init__(f"目标应用未取得前台 · {expected} · 当前 {observed or '无焦点窗口'}")


class BackLeftApp(PageWaitError):
    def __init__(self, expected, launcher):
        super().__init__(expected)
        self.args = (f"系统返回后进入桌面（{launcher}），未到达 {'、'.join(expected)}",)


ANDROID_LAUNCHERS = {"com.android.launcher", "com.android.launcher3", "com.google.android.apps.nexuslauncher"}
PERMISSION_CONTROLLERS = {"com.android.permissioncontroller", "com.google.android.permissioncontroller"}


class PermissionBlocked(ValueError):
    def __init__(self):
        super().__init__("Android 权限窗口待处理 · 请检查本次采集设备上的授权提示")


class AppRuntimeError(ValueError):
    def __init__(self, summary):
        super().__init__(f"应用运行异常 · {summary}")


def flutter_runtime_failure(text):
    """Extract the exception type and Dart stack locations from app-scoped logcat."""
    lines = text.splitlines()
    for index in range(len(lines) - 1, -1, -1):
        match = re.search(r"(?:E\s+flutter|E/Flutter|E/flutter)\b[^:]*:\s*"
                          r"\[ERROR:flutter/runtime/dart_vm_initializer\.cc\(\d+\)\] "
                          r"Unhandled Exception:\s*([A-Za-z]\w*)", lines[index])
        if not match:
            continue
        field = re.search(r"Field '([A-Za-z_]\w*)' has not been initialized", lines[index])
        summary = match[1] + (f" · 字段 {field[1]} 未初始化" if field else "")
        frames = []
        for line in lines[index + 1:index + 36]:
            frame = re.search(r"\((package:[A-Za-z0-9_]+/[A-Za-z0-9_/.-]+\.dart:\d+(?::\d+)?)\)", line)
            if frame and frame[1] not in frames:
                frames.append(frame[1])
        return {"summary": summary, "frames": frames[:8]}
    return None


class Device:
    def __init__(self, serial, meta):
        state = next((row["state"] for row in devices() if row["serial"] == serial), None) if serial else None
        if state == "unauthorized":
            raise ValueError("所选设备未授权，请在设备上允许 ADB 调试")
        if state != "device":
            raise ValueError("所选设备未连接，请连接后重试")
        self.cmd = [tool("adb"), "-s", serial]
        self.package = meta["package"]
        self.activity = meta["activity"]
        self.probe = meta.get("probe") == 1
        self.probe_dir = None
        self.scene_context = meta.get("scene_context", {}) if self.probe else {}
        self.scene_pages = frozenset(meta.get("scene_pages", ())) if self.probe else frozenset()
        self.gallery = {}
        self.apk_sha = meta.get("sha256")
        self.software_rendering = False
        self.source_lines = {}
        self.capture_emulator_permissions = False
        self.report_permission = None
        self.permission_attempts = 0
        self.keyboard_guard_intervened = False
        self.ocr_fallback_used = False
        self.soft_demo_missing = ()
        self.capture_tab_labels = {}

    def run_as(self):
        return ("run-as", self.package)

    def adb(self, *args, timeout=30):
        emulator = getattr(self, "scene_mode", False) and re.fullmatch(r"emulator-\d+", self.cmd[-1])
        probe = emulator and args[:2] in {("shell", "am"), ("shell", "pm"), ("shell", "dumpsys")}
        if emulator and args[:2] == ("shell", "sha256sum"):
            timeout = max(timeout, 90)
        elif probe or (emulator and getattr(self, "_slow_shell", False) and args[:1] in {("shell",), ("exec-out",)}):
            timeout = max(timeout, 20)
        started = time.monotonic() if probe else None
        try:
            data = run([*self.cmd, *args], timeout=timeout)
            if started is not None:
                self._slow_shell = time.monotonic() - started >= 1.5
            return data
        except ValueError as exc:
            if not re.fullmatch(r"adb(?:\.exe)? 退出码 255", str(exc), re.I):
                raise
            serial = self.cmd[-1]
            try:
                result = run([self.cmd[0], "devices", "-l"], timeout=5).decode(errors="replace")
            except (OSError, ValueError):
                raise exc from None
            state = next((parts[1] for line in result.splitlines() if len(parts := line.split()) >= 2
                          and parts[0] == serial), "missing")
            if state == "offline" or state == "missing":
                detail = "device offline" if state == "offline" else f"device '{serial}' not found"
                raise ValueError(f"ADB 退出码 255，已复查设备 · {detail}") from exc
            raise

    def runtime_failure(self):
        if not self.probe:
            return None
        pids = self.adb("shell", "pidof", self.package, timeout=5).decode().split()
        if len(pids) != 1 or not pids[0].isdigit():
            return None
        log = self.adb("logcat", "-d", "-t", "5000", "--pid=" + pids[0],
                       "-v", "brief", "flutter:E", "*:S", timeout=8).decode(errors="replace")
        return flutter_runtime_failure(log)

    def window_focus(self):
        state = self.adb("shell", "dumpsys", "window", "displays").decode(errors="replace")
        focus = re.search(r"mCurrentFocus=Window\{[^\r\n}]*?\bu\d+\s+([\w.]+)(?:/|[ }])", state)
        if not focus and not ("mCurrentFocus=null" in state and "mFocusedApp=ActivityRecord{" in state):
            state = self.adb("shell", "dumpsys", "window").decode(errors="replace")
            focus = re.search(r"mCurrentFocus=Window\{[^\r\n}]*?\bu\d+\s+([\w.]+)(?:/|[ }])", state)
        focused_app = re.search(r"mFocusedApp=ActivityRecord\{[^\r\n}]*?\s([\w.]+)/", state)
        return (focus[1] if focus else "", focused_app[1] if focused_app else "")

    def foreground_package(self):
        return self.window_focus()[0]

    def foreground(self):
        observed, app = self.window_focus()
        if observed == self.package:
            return
        if observed in PERMISSION_CONTROLLERS:
            self.resolve_permission(observed)
            self.wait_for_foreground()
            return
        if observed == "android" and app == self.package and self.dismiss_page_size_notice():
            self.wait_for_foreground()
            return
        raise ForegroundLost(self.package, observed)

    def permission_request_owner(self, controller):
        active = self.adb("shell", "dumpsys", "activity", "activities", timeout=8).decode(errors="replace")
        headers = list(re.finditer(r"(?m)^\s*\* Hist\s+#\d+:\s+ActivityRecord\{([^}\r\n]+)\}", active))
        resumed = re.search(r"(?m)^\s*(?:topResumedActivity=|mResumedActivity:\s*|ResumedActivity:\s*)"
                            r"ActivityRecord\{([^}\r\n]+)\}", active)
        if not resumed or not re.search(rf"\b{re.escape(controller)}/\S*\.GrantPermissionsActivity\b", resumed[1]):
            return None
        for index, match in enumerate(headers):
            if match[1] != resumed[1]:
                continue
            end = headers[index + 1].start() if index + 1 < len(headers) else len(active)
            owner = re.search(r"\blaunchedFromPackage=([\w.]+)", active[match.end():end])
            return owner[1] if owner else None
        return None

    def resolve_permission(self, controller):
        if (not self.capture_emulator_permissions or self.permission_attempts >= 2
                or self.permission_request_owner(controller) != self.package):
            raise PermissionBlocked()
        nodes = list(self.native_nodes(timeout=6, package=controller))
        message = [label_text(text) for labels, resource, _ in nodes
                   if resource.endswith(":id/permission_message") for text in labels if text]
        points = {point for _, resource, point in nodes if resource.endswith(":id/permission_allow_one_time_button")}
        if (len(points) != 1 or len(message) != 1
                or not re.search(r"\brecord audio\b|录制音频|录音|麦克风", message[0])
                or self.foreground_package() != controller
                or self.permission_request_owner(controller) != self.package):
            raise PermissionBlocked()
        self.adb("shell", "input", "tap", *points.pop())
        self.permission_attempts += 1
        if self.report_permission:
            self.report_permission("已在截图模拟器选择麦克风「仅限这一次」，继续核验目标页")
        time.sleep(.35)

    def dismiss_page_size_notice(self):
        nodes = list(self.native_nodes(timeout=5, package="android"))
        title = any(resource == "android:id/alertTitle" and any(
                        label in {"Android App Compatibility", "Android 应用兼容性"} for label in labels)
                    for labels, resource, _ in nodes)
        message = any(resource == "android:id/message" and any(re.search(r"16\s*(?:KB|千字节)", label, re.I) for label in labels)
                      for labels, resource, _ in nodes)
        if not (title and message):
            return False
        for labels, resource, point in nodes:
            if resource == "android:id/button2" and any(label in {"OK", "确定"} for label in labels):
                self.adb("shell", "input", "tap", *point)
                return True
        return False

    def _waiting_first_frame(self):
        """An AVD may focus the splash window minutes before Flutter draws."""
        try:
            text = self.adb("shell", "dumpsys", "activity", "activities", self.package,
                            timeout=12).decode(errors="replace")
        except (ValueError, OSError):
            return False
        # Match only the resumed activity's own record, never a covered task.
        resumed = re.search(r"mResumedActivity:\s*ActivityRecord\{([^\s}]+)\s+u0\s+"
                            + re.escape(self.package) + r"/", text)
        if not resumed:
            return False
        for record in re.split(r"\* Hist #\d+: ActivityRecord\{", text)[1:]:
            if record.startswith(resumed[1] + " "):
                return "firstWindowDrawn=false" in record and "mVisibleRequested=true" in record
        return False

    def wait_for_foreground(self):
        started = time.monotonic()
        emulator = (getattr(self, "scene_mode", False) and getattr(self, "cmd", None)
                    and re.fullmatch(r"emulator-\d+", self.cmd[-1]))
        dismissed = False
        check_frame = emulator and getattr(self, "probe", False) and getattr(self, "_slow_shell", False)
        while True:
            observed, app = self.window_focus()
            if observed == self.package:
                if (check_frame and app == self.package and time.monotonic() - started < 270
                        and self._waiting_first_frame()):
                    time.sleep(3)
                    continue
                return
            if observed in PERMISSION_CONTROLLERS:
                self.resolve_permission(observed)
            if not dismissed and observed == "android" and app == self.package:
                dismissed = self.dismiss_page_size_notice()
            # am start -W can time out while the requested Activity still owns
            # the display. Restarting it now would discard first-frame work.
            drawing = emulator and not observed and app == self.package
            if time.monotonic() - started >= (150 if drawing else 12):
                raise ForegroundLost(self.package, observed)
            time.sleep(1.5 if drawing else .35)

    def ensure_installed(self, apk, *, force_install=False):
        reused = not force_install and self.installed_apk_matches(apk)
        if not reused:
            self.adb("install", "-r", str(apk), timeout=180)
        return reused

    def _install_clean(self, apk, avd_name):
        from .avd import single_instance
        from .build import identify

        serial = self.cmd[-1]
        if not re.fullmatch(r"emulator-\d+", serial) or single_instance(avd_name) != serial:
            raise ValueError("干净安装只允许在已确认的专用截图模拟器上执行")
        if self.adb("shell", "am", "get-current-user", timeout=8).strip() != b"0":
            raise ValueError("干净安装需要截图模拟器处于 Owner 用户")
        if not re.fullmatch(r"[A-Za-z]\w*(?:\.[A-Za-z]\w*)+", self.package, re.ASCII):
            raise ValueError("无法核对本批 APK 的应用包名")
        if sha(apk) != self.apk_sha:
            raise ValueError("本批 APK 哈希校验失败，停止干净安装")
        if identify(apk)["package"] != self.package:
            raise ValueError("APK 实际包名与本批构建记录不一致，停止干净安装")
        package = f"package:{self.package}".encode()
        systems = self.adb("shell", "pm", "list", "packages", "-s", "-u", "--user", "0", self.package, timeout=10)
        if package in systems.splitlines():
            raise ValueError("目标包属于 Android 系统应用，无法执行干净安装")
        installed = self.adb("shell", "pm", "list", "packages", "--user", "0", self.package, timeout=10)
        if package in installed.splitlines():
            answer = self.adb("shell", "pm", "uninstall", "--user", "0", self.package, timeout=60)
            installed = self.adb("shell", "pm", "list", "packages", "--user", "0", self.package, timeout=10)
            if answer.strip() != b"Success" or package in installed.splitlines():
                raise ValueError("目标应用卸载未通过设备回读")
        self.adb("install", "--user", "0", str(apk), timeout=180)
        if not self.installed_apk_matches(apk, required=True):
            raise ValueError("干净安装后的 APK 哈希与本批构建产物不一致")
        self.adb("shell", "input", "keyevent", "KEYCODE_WAKEUP", timeout=6)
        self.adb("shell", "wm", "dismiss-keyguard", timeout=8)

    def _new_sandbox(self):
        """Only opt a fresh workstation installation into optional local seed writes."""
        if not (getattr(self, "scene_mode", False) and self.probe and self.apk_sha):
            return False
        try:
            current = self.adb("shell", "am", "get-current-user", timeout=5).strip()
            if current != b"0":
                return False
            packages = self.adb("shell", "pm", "list", "packages", "-u", "--user", "0", timeout=8)
            names = packages.splitlines()
            return b"package:android" in names and f"package:{self.package}".encode() not in names
        except (OSError, ValueError):
            return False

    def _mark_sandbox(self, apk):
        try:
            if self.installed_apk_matches(apk):
                cmd = "mkdir -p files && printf capture-v1 > files/acs_scene_sandbox"
                self.adb("shell", f"{shlex.join(self.run_as())} sh -c {shlex.quote(cmd)}", timeout=6)
        except (OSError, ValueError):
            # The app can still be photographed normally without persistent samples.
            return

    def open_scene(self, target):
        """Try a generated route once. Never tap blindly after a missing acknowledgement."""
        context = getattr(self, "scene_context", {})
        page = context.get("pages", {}).get(target.id)
        if not (getattr(self, "scene_mode", False) and self.probe and page
                and "widget:" + page in target.ready_labels):
            return False
        self.foreground()
        rows = self.flutter_labels()
        if not rows or self.startup_blocker([row["label"] for row in rows]):
            return False
        if any(row.get("inputFocus") or page in row.get("owners", ()) for row in rows):
            return False
        hosts = [r for r in rows if isinstance(r.get("host"), dict)
                 and all(type(r["host"].get(k)) is int for k in ("view", "anchor", "navigator"))]
        if not hosts or len({(r["host"]["view"], r["host"]["navigator"]) for r in hosts}) != 1:
            return False
        if target.id in context.get("scoped", ()):
            # A list may provide a different object for every row. Borrow only
            # from an unambiguous visible control in the requested subtree.
            label = label_text(target.steps[-1].label)
            hosts = [r for r in hosts if label_text(r["label"].removeprefix("enabled:")) == label]
            if len({(r["x"], r["y"]) for r in hosts}) != 1:
                return False
        anchor = max(hosts, key=lambda r: len(r.get("owners", ())))["host"]
        ticket = uuid.uuid4().hex
        command = {key: anchor[key] for key in ("view", "anchor", "navigator")}
        receipt = self._probe_command(scene=dict(command, target=target.id, ticket=ticket))
        if receipt is False:
            return False
        try:
            self.wait_page((*target.ready_labels, *target.demo_ready), excludes=target.ready_excludes,
                           for_capture=True, timeout=6)
            proof = self.flutter_labels()
            if any(r.get("host", {}).get("ticket") == ticket and page in r.get("owners", ()) for r in proof):
                self.foreground()
                self._scene_tickets = [*getattr(self, "_scene_tickets", ()), ticket]
                return True
        except (ForegroundLost, PermissionBlocked):
            raise
        except ValueError as error:
            if not isinstance(error, PageWaitError) and not str(error).startswith("页面包含 Flutter 渲染错误"):
                raise
        # Only the exact private route can be removed. A gone/mismatched route
        # must never cause an unrelated pop or a second action on another page.
        if self._probe_command(scene={"ticket": ticket, "revert": True}) is True:
            self.foreground()
            return False
        raise PageWaitError(target.ready_labels, unsettled=True)

    def restore_scene_root(self):
        """Remove only pages opened by our debug host before selecting another root."""
        pending = getattr(self, "_scene_tickets", [])
        while pending:
            self.foreground()
            rows = self.flutter_labels()
            tickets = {row.get("host", {}).get("ticket") for row in rows}
            owned = set(pending).intersection(tickets)
            if not owned:
                # User actions may have popped the generated route already.
                break
            if len(owned) != 1:
                raise PageWaitError(["场景入口"], unsettled=True)
            ticket = owned.pop()
            if self._probe_command(scene={"ticket": ticket, "revert": True}) is not True:
                raise PageWaitError(["场景入口"], unsettled=True)
            pending.remove(ticket)

    def _recover_slow_seed(self, apk, render_args):
        """Restart once, with the private skip marker, if a storage plugin hangs.

        A timed-out Dart Future may still write or close a handle. Never call
        application.main() concurrently with unfinished initialization.
        """
        if not getattr(self, "scene_context", {}).get("storage"):
            return False
        try:
            pid = self.adb("shell", "pidof", self.package, timeout=4).decode().strip()
            if not pid.isdecimal():
                return False
            pending = f"""
                [ -f files/acs_scene_sandbox ] || exit 0
                for lock in cache/acs_scene_preparing code_cache/acs_scene_preparing; do
                    [ -f "$lock" ] || continue
                    i=0
                    while [ -f "$lock" ] && [ "$(cat "$lock")" = "{pid}" ]; do
                        if [ "$i" -ge 40 ]; then printf pending; exit 0; fi
                        i=$((i+1)); sleep 0.25
                    done
                done
                exit 0
            """
            state = self.adb("shell", f"{shlex.join(self.run_as())} sh -c {shlex.quote(pending)}", timeout=15)
            if (state != b"pending" or not self.installed_apk_matches(apk)
                    or self.adb("shell", "pidof", self.package, timeout=4).decode().strip() != pid):
                return False
        except (ValueError, OSError):
            return False
        self.adb("shell", "am", "force-stop", self.package)
        self.adb("shell", "am", "start", "-W", "-n", f"{self.package}/{self.activity}", *render_args, timeout=80)
        self.wait_for_foreground()
        return True

    def launch(self, apk, media=None, *, force_install=False, clean_install=""):
        self._scene_tickets = []
        self._storage_reported = False
        from .gallery import PICKERS
        self.permission_attempts = 0
        for _ in range(2):
            if self.foreground_package() not in PICKERS:
                break
            self.adb("shell", "input", "keyevent", "4")
            time.sleep(.4)
        needs_storage = (getattr(self, "scene_mode", False) and self.probe
                         and getattr(self, "scene_context", {}).get("storage"))
        fresh = needs_storage and (bool(clean_install) or self._new_sandbox())
        if clean_install:
            self._install_clean(apk, clean_install)
            reused = False
        else:
            reused = self.ensure_installed(apk, force_install=force_install)
        self.adb("shell", "am", "force-stop", self.package)
        if fresh:
            self._mark_sandbox(apk)
        if media:
            private = self.run_as()
            self.adb("shell",*private,"mkdir","-p","files/appcapture_demo")
            for path in media:
                token = uuid.uuid4().hex
                remote = "/data/local/tmp/acs-" + token
                staging = "files/appcapture_demo/.incoming-" + token
                try:
                    self.adb("push",str(path),remote,timeout=180)
                    # The pipe stays on Android. Windows text-mode stdin truncates binary audio.
                    self.adb("shell", f"cat {remote} | {shlex.join(private)} tee {staging} > /dev/null", timeout=180)
                    checksum = self.adb("shell",*private,"sha256sum",staging).decode().split()[0]
                    if checksum != sha(path):
                        raise ValueError(f"设备上的演示文件校验失败：{path.name}")
                    self.adb("shell",*private,"mv",staging,"files/appcapture_demo/"+path.name)
                finally:
                    self.adb("shell","rm","-f",remote)
        render_args = (["--ez", "enable-impeller", "false", "--ez", "enable-software-rendering", "true"]
                       if self.software_rendering else [])
        try:
            self.adb("shell", "am", "start", "-W", "-n", f"{self.package}/{self.activity}",
                     *render_args, timeout=80)
        except ValueError as exc:
            if str(exc).startswith("Starting: Intent") and not self.installed_base():
                raise ValueError("设备连接中断，未能确认应用冷启动") from exc
            raise
        self.wait_for_foreground()
        if self._recover_slow_seed(apk, render_args):
            return "场景数据准备超时，已关闭本次进程并跳过额外写入，继续原流程"
        if clean_install:
            return "已在 Owner 用户干净安装并核验本批 APK"
        if force_install:
            return "已按任务要求重新安装本批 APK（保留应用数据）"
        return "设备 APK 哈希一致，复用安装" if reused else "已安装本批 APK（覆盖安装保留应用数据）"

    def installed_base(self):
        paths = self.adb("shell", "pm", "path", self.package, timeout=10).decode(errors="replace").splitlines()
        if len(paths) != 1 or not paths[0].startswith("package:"):
            return ""
        path = paths[0].removeprefix("package:")
        return path if re.fullmatch(r"/data/app/[A-Za-z0-9_./=~+-]+/base\.apk", path) else ""

    def installed_apk_matches(self, apk, *, required=False):
        try:
            path = self.installed_base()
            if not path:
                if required:
                    raise ValueError("设备暂时不可用，未取得干净安装后的 APK 路径")
                return False
            digest = self.adb("shell", "sha256sum", path, timeout=10).decode(errors="replace").split()
        except ValueError:
            if required:
                raise
            return False
        if required and (not digest or not re.fullmatch("[0-9a-f]{64}", digest[0])):
            raise ValueError("设备暂时不可用，未取得完整 APK 摘要")
        return bool(digest and digest[0] == (self.apk_sha or sha(apk)))

    def capture_process_identity(self):
        """Identify the same live Owner process and installation across a local repair."""
        command = f"am get-current-user; cat /proc/sys/kernel/random/boot_id; pidof {shlex.quote(self.package)}"
        lines = self.adb("shell", command, timeout=8).decode().splitlines()
        if (len(lines) != 3 or lines[0] != "0" or not re.fullmatch(r"[0-9a-f-]{36}", lines[1])
                or not re.fullmatch(r"[1-9]\d*", lines[2])):
            return None
        installed = self.installed_base()
        return [*lines, installed] if installed else None

    def flutter_labels(self):
        paths = self.probe_dir if self.probe_dir in ("cache", "code_cache") else "code_cache cache"
        slow = getattr(self, "_slow_shell", False)
        polls, interval, timeout = (40, "0.25", 30) if slow else (30, "0.05", 4)
        # Old Debug APKs signal completion by deleting the request, even when
        # traversal throws. Drain an earlier request and remove its reply before
        # asking for a fresh frame. Probe both possible cache directories in parallel.
        request = f"""
            requested=
            pending="{paths}"
            i=0
            while [ "$i" -lt {polls} ]; do
                waiting=
                for dir in $pending; do
                    if [ -f "$dir/acs_view.req" ] || [ -f "$dir/acs_edit.req" ]; then
                        waiting="$waiting $dir"
                        continue
                    fi
                    rm -f "$dir/acs_view.json" 2>/dev/null &&
                        touch "$dir/acs_view.req" 2>/dev/null && requested="$requested $dir"
                done
                pending=$waiting
                [ -n "$requested$pending" ] || exit 0
                for dir in $requested; do
                    if [ ! -f "$dir/acs_view.req" ] && [ -s "$dir/acs_view.json" ]; then
                        printf '%s\\n' "$dir"
                        cat "$dir/acs_view.json"
                        exit
                    fi
                done
                i=$((i+1))
                sleep {interval}
            done
        """
        command = f"{shlex.join(self.run_as())} sh -c {shlex.quote(request)}"
        try:
            data = self.adb("shell", command, timeout=timeout)
        except ValueError as exc:
            unavailable = ("no such file", "permission denied", "not debuggable")
            if isinstance(exc.__cause__, subprocess.TimeoutExpired) or any(item in str(exc).lower() for item in unavailable):
                return []
            raise
        directory, _, payload = data.partition(b"\n")
        if directory.strip() not in (b"cache", b"code_cache"):
            return []
        try:
            rows = json.loads(payload)
        except ValueError:
            return []
        if not isinstance(rows, list):
            return []
        self.probe_dir = directory.strip().decode("ascii")
        if (getattr(self, "scene_context", {}).get("storage") and not getattr(self, "_storage_reported", False)
                and getattr(self, "report_permission", None)):
            notes = {"prepared": "已执行样例准备，保留已有内容，继续核验页面",
                     "skipped": "本次未启动存储写入，沿用应用现有内容",
                     "fallback": "部分存储样例未能准备，继续尝试原有导航和可用内容"}
            for row in rows:
                host = row.get("host") if isinstance(row, dict) else None
                if isinstance(host, dict) and isinstance(host.get("storage"), str) and host["storage"] in notes:
                    self.report_permission(notes[host["storage"]])
                    self._storage_reported = True
                    break
        for row in rows:
            if isinstance(row, dict) and row.get("render_error") is True:
                message = " ".join(str(row.get("label") or "ErrorWidget").split())[:350]
                raise ValueError(f"页面包含 Flutter 渲染错误：{message}")
        return [row for row in rows if isinstance(row, dict) and isinstance(row.get("label"), str)
                and isinstance(row.get("x"), int) and isinstance(row.get("y"), int)
                and row["x"] >= 0 and row["y"] >= 0]

    def seed_observations(self, proof):
        """Return only source-known labels and key presence, never stored user values."""
        allowed = {label for labels in proof["screens"].values() for label in labels}
        visible = set()
        if self.probe:
            try:
                visible.update(row["label"] for row in self.flutter_labels() if row["label"] in allowed)
            except ValueError:
                pass
        try:
            visible.update(text for labels, _, _ in self.native_nodes() for text in labels if text in allowed)
        except ValueError:
            pass
        keys={}
        try:
            xml=self.adb("exec-out",*self.run_as(),"cat","shared_prefs/FlutterSharedPreferences.xml")
            for element in ET.fromstring(xml):
                name=element.get("name","").removeprefix("flutter.")
                if name in proof["preference_keys"]:
                    value = element.get("value")
                    keys[name] = value if element.tag == "boolean" and value in ("true", "false") else "present"
        except (ValueError, ET.ParseError):
            pass
        return {"visible_labels":sorted(visible)[:40],"stored_keys":keys}

    def native_nodes(self, timeout=12, *, package=None):
        try:
            data = self.adb("exec-out", "uiautomator", "dump", "/dev/tty", timeout=timeout)
        except ValueError as exc:
            busy = ("could not get idle state", "null root node", "no root node")
            if isinstance(exc.__cause__, subprocess.TimeoutExpired) or any(item in str(exc).lower() for item in busy):
                return
            raise
        start, stop = data.find(b"<?xml"), data.rfind(b"</hierarchy>")
        if start < 0 or stop < start:
            return
        try:
            tree = ET.fromstring(data[start:stop+12])
        except ET.ParseError:
            return
        for node in tree.iter("node"):
            if node.get("package") != (package or self.package) or node.get("visible-to-user") == "false":
                continue
            bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds", ""))
            if bounds:
                x, y, right, bottom = map(int, bounds.groups())
                if right > x and bottom > y:
                    labels = tuple(node.get(field, "") for field in ("text", "content-desc", "hint"))
                    yield labels, node.get("resource-id", ""), ((x+right)//2, (y+bottom)//2)

    def node(self, label, optional=False, *, editable=False, match_index=None, within=None, anchor=None, require_anchor=False,
             keyboard_guard=None):
        if label == "+" and self.probe:
            label = "icon:add"
        end = time.monotonic() + (4 if optional else 22)
        visible = ()
        candidate_count = 0
        candidates = []
        query = label_text(label)
        while time.monotonic() < end:
            matches = self.flutter_labels() if self.probe else []
            typed = self.probe and any("editable" in entry for entry in matches)
            selected_count = 0
            point = None
            if matches:
                visible = tuple(entry["label"] for entry in matches)
                scoped = [entry for entry in matches if (not (editable and typed) or entry.get("editable"))
                          and (not within or within in entry.get("owners", ()))]
                entries = [(label_text(entry["label"]), (entry["x"], entry["y"])) for entry in scoped]
                point, selected_count = self.match_point(entries, query, match_index)
                if anchor and (require_anchor or not point and match_index is None and selected_count > 1):
                    point = self._anchored_point(scoped, query, label_text(anchor), None if require_anchor else within)
                if not point and (selected_count > 1 or require_anchor):
                    options = {}
                    for entry in scoped:
                        if label_text(entry["label"]) == query:
                            xy = (entry["x"], entry["y"])
                            owners = entry.get("owners", [])
                            instances = entry.get("instances", {})
                            owner = next(iter(owners), None)
                            instance = instances.get(owner)
                            related = [row["label"][:180] for row in scoped if instance is not None
                                       and row.get("instances", {}).get(owner) == instance
                                       and not row.get("fieldValue") and not row["label"].startswith("source:")]
                            options[xy] = {"point": list(xy), "owners": owners[:36],
                                           "instance_labels": list(dict.fromkeys(related))[:8]}
                    candidates = list(options.values())[:8]
            if not point and not within and not selected_count and not label.startswith(("icon:", "source:", "key:")) and not (editable and typed):
                nodes = list(self.native_nodes(timeout=min(8, max(1, end - time.monotonic()))))
                if nodes:
                    visible = tuple(dict.fromkeys([*visible, *(text for labels, _, _ in nodes for text in labels if text)]))
                entries = [(label_text(text), point) for labels, resource_id, point in nodes
                           for text in (*labels, resource_id, "semantics:" + resource_id.rsplit("/", 1)[-1] if resource_id else "") if text]
                point, selected_count = self.match_point(entries, query, match_index)
            if keyboard_guard and (not point or selected_count > 1 or any(row.get("inputFocus") for row in matches)):
                before, keyboard_guard = keyboard_guard, None
                if self.hide_keyboard():
                    self.keyboard_guard_intervened = True
                    self.wait_page(before, timeout=8)
                    end = max(end, time.monotonic() + 4)
                    continue
            if point is not None:
                return point
            candidate_count = max(candidate_count, selected_count)
            time.sleep(.35)
        if not optional:
            raise PageWaitError((label,), (label,) if candidate_count else (),
                                screen_labels=visible, candidate_count=candidate_count, candidates=candidates,
                                missing_anchor=anchor if require_anchor and candidate_count else None)

    @staticmethod
    def _anchored_point(rows, query, anchor, within):
        anchors = [row.get("instances", {}) for row in rows
                   if label_text(row["label"]) == anchor and not row.get("fieldValue")]
        candidates = [row for row in rows if label_text(row["label"]) == query]
        for owner in (None, within):
            points = set()
            for row in candidates:
                instance_type = owner or next(iter(row.get("owners", ())), None)
                instance = row.get("instances", {}).get(instance_type)
                if instance is not None and any(item.get(instance_type) == instance for item in anchors):
                    points.add((row["x"], row["y"]))
            if len(points) == 1:
                return next(iter(points))
            if points or not within:
                break
        return None

    @staticmethod
    def match_point(entries, query, match_index):
        points = {point for text, point in entries if text == query}
        if not points and match_index is None and not query.startswith(EXACT_MARKERS):
            pattern = page_marker_pattern(query)
            points = {point for text, point in entries if pattern.search(text)}
        if match_index is not None and len(points) >= match_index:
            return sorted(points, key=lambda point: (point[1], point[0]))[match_index - 1], len(points)
        if match_index is None and len(points) == 1:
            return next(iter(points)), 1
        return None, len(points)

    def wait_page(self, labels, *, excludes=(), for_capture=False, timeout=22, startup=False, handle_startup=True,
                  capture_tab=None, startup_control=()):
        labels = tuple(labels)
        if not labels:
            return
        end = time.monotonic() + timeout
        # Match independent words so “All” cannot match “Install”.
        patterns = [page_marker_pattern(label) for label in labels]
        scopes = [label[7:] for label in labels if label.startswith("widget:")]
        tab_marker = capture_tab if for_capture and len(scopes) == 1 else None
        rejected = ()
        best = ()
        visible = ()
        last_visible = ()
        stable_since = None
        stable_match = None
        extra_observation = False
        handled_blocker = False
        next_focus_check = 0.0
        while True:
            now = time.monotonic()
            if now >= end:
                if not (for_capture or startup) or stable_since is None or extra_observation:
                    break
                extra_observation = True
                end = now + 3
            observations = None
            # Another job or a restored Android activity can steal the same
            # emulator after an action has been sent. Stop immediately on a
            # foreign foreground package instead of waiting for page markers
            # that belong to the wrong application.
            if getattr(self, "cmd", None) and getattr(self, "package", None) and time.monotonic() >= next_focus_check:
                self.foreground()
                next_focus_check = time.monotonic() + .6
            if getattr(self, "capture_emulator_permissions", False) and time.monotonic() >= next_focus_check:
                foreground = self.foreground_package()
                if foreground in PERMISSION_CONTROLLERS:
                    self.foreground()
                    end += 8
                next_focus_check = time.monotonic() + 1
            if startup and self.probe:
                observations = self.flutter_labels()
                startup_labels = [row["label"] for row in observations]
                if self.startup_blocker(startup_labels):
                    visible = tuple(startup_labels)
                    stable_since = None
                    if handle_startup and not handled_blocker:
                        handled_blocker = True
                        self.advance_capture_welcome(timeout=min(8, max(1, end - time.monotonic())))
                    else:
                        time.sleep(.35)
                    continue
            if scopes:
                rows = (observations if observations is not None else self.flutter_labels()) if self.probe else []
                scoped = [row["label"] for row in rows if all(scope in row.get("owners", ()) for scope in scopes)]
                snapshots = [[*scoped, *("widget:" + s for s in scopes)]] if scoped else []
                if startup_control and not for_capture and startup_control_visible(rows, startup_control):
                    snapshots.append(labels)
                if for_capture and rows:
                    self.check_feedback([row["label"] for row in rows])
                if rows and not best:
                    visible = tuple(row["label"] for row in rows)
            else:
                snapshots = self.page_snapshots(end, observations=observations) if observations is not None else self.page_snapshots(end)
            clean_match = None
            # Positive markers must coexist in one observation; an independently
            # observed overlay, loading state or explicit exclusion vetoes that frame.
            capture_veto = ()
            if for_capture:
                snapshots = list(snapshots)
                whole_screen = list(dict.fromkeys(
                    [row["label"] for row in rows] if scopes else
                    [label for snapshot in snapshots for label in snapshot]
                ))
                capture_veto = capture_blockers(whole_screen, labels, excludes)
                if capture_veto:
                    rejected = capture_veto
                if whole_screen:
                    last_visible = whole_screen
            for snapshot in snapshots:
                if snapshot and not for_capture:
                    last_visible = snapshot
                if snapshot and not best:
                    visible = snapshot
                texts = [label_text(text) for text in snapshot]
                matched = tuple(label for label, pattern in zip(labels, patterns)
                                if any(pattern.search(text) for text in texts))
                # Only a source-verified bottom Tab can be checked outside its
                # widget. The actual screenshot must confirm that one label.
                needs_tab_ocr = tab_marker is not None and matched == tuple(label for label in labels if label != tab_marker)
                if matched == labels or needs_tab_ocr:
                    if for_capture:
                        rejected = capture_veto
                    else:
                        whole_screen = [row["label"] for row in rows] if scopes else snapshot
                        whole = [label_text(text) for text in whole_screen]
                        rejected = tuple(label for label in excludes if any(label_text(label) in text for text in whole))
                        state, blockers = screen_state(snapshot)
                        if startup and state == "loading":
                            rejected = tuple(dict.fromkeys([*rejected, *blockers]))
                    if not rejected:
                        if for_capture:
                            self.check_feedback(whole_screen)
                        stable_for = .8 if startup else .3 if for_capture else 0
                        mode = "tab_ocr" if needs_tab_ocr else "probe"
                        if not stable_for or (stable_since is not None and stable_match == mode
                                              and time.monotonic() - stable_since >= stable_for):
                            return tab_marker if needs_tab_ocr else None
                        clean_match = mode
                if len(matched) > len(best):
                    best = matched
                    visible = snapshot
            if clean_match:
                if stable_since is None or stable_match != clean_match:
                    stable_since = time.monotonic()
            else:
                stable_since = None
            stable_match = clean_match
            if extra_observation:
                break
            time.sleep(.35)
        if not rejected and not for_capture and not startup and best:
            missing = tuple(label for label in labels if label not in best)
            if self._ocr_can_complete_page(labels, best, missing, last_visible or visible):
                self.ocr_fallback_used = True
                return
        if rejected:
            raise PageWaitError(labels, best, screenshot=True, blocked_by=rejected, screen_labels=last_visible or visible)
        raise PageWaitError(labels, best, screenshot=True, screen_labels=last_visible or visible,
                            unsettled=for_capture and best == labels)

    def _ocr_can_complete_page(self, labels, matched, missing, visible):
        """Use OCR as a secondary transition check when the probe omits plain text."""
        if not missing or len(missing) > 2 or not any(label.startswith("widget:") for label in matched):
            return False
        if any(label.startswith(EXACT_MARKERS) for label in missing):
            return False
        if screen_state(visible)[0] != "page":
            return False
        try:
            from .ocr import read_screen
            image = self.adb("exec-out", "screencap", "-p", timeout=8)
            rows = read_screen(image)
        except (AttributeError, OSError, ValueError):
            return False
        texts = [label_text(row.get("text", "")) for row in rows if isinstance(row, dict)]
        return all(any(page_marker_pattern(label).search(text) for text in texts) for label in missing)

    def page_snapshots(self, end, *, observations=None):
        if self.probe:
            yield [row["label"] for row in (self.flutter_labels() if observations is None else observations)]
        if time.monotonic() < end:
            timeout = min(8, max(1, end - time.monotonic()))
            yield [text for texts, resource, _ in self.native_nodes(timeout=timeout)
                   for text in (*texts, "semantics:" + resource.rsplit("/", 1)[-1] if resource else "") if text]

    def wait_startup_stage(self, stages, timeout=22, *, alternatives=(), excludes=()):
        """Match a declared startup screen or the business entrance."""
        deadline = time.monotonic() + timeout
        visible = ()
        best = ()
        blocked = ()
        entry_since = None
        prepared = [
            ({marker[7:] for marker in markers if marker.startswith("widget:")},
             [page_marker_pattern(marker) for marker in markers if not marker.startswith("widget:")])
            for markers in stages
        ]
        while time.monotonic() < deadline:
            entry_seen = False
            rows = self.flutter_labels() if self.probe else []
            snapshots = [rows] if rows else [
                [{"label": text} for text in labels] for labels in self.page_snapshots(deadline)
            ]
            for snapshot in snapshots:
                if snapshot:
                    visible = tuple(row["label"] for row in snapshot)
                normalized = [label_text(label) for label in visible]
                blocked = tuple(label for label in excludes if label_text(label) in normalized)
                if not blocked and self.startup_blocker(visible):
                    blocked = ("首启流程尚未结束",)
                for index, (scopes, patterns) in enumerate(prepared):
                    labels = {label_text(row["label"]) for row in snapshot
                              if scopes.issubset(row.get("owners", ()))}
                    if index < len(stages) - 1:
                        if (labels and all(any(pattern.search(label) for label in labels) for pattern in patterns)
                                or index < len(alternatives) and startup_control_visible(snapshot, alternatives[index])):
                            return index
                        continue
                    matched = [marker for marker, pattern in zip(
                        (marker for marker in stages[-1] if not marker.startswith("widget:")), patterns)
                        if any(pattern.search(label) for label in labels)]
                    if labels:
                        matched.extend("widget:" + scope for scope in scopes)
                    if len(matched) > len(best):
                        best = matched
                    if len(matched) == len(stages[-1]) and not blocked:
                        entry_seen = True
                        if entry_since is not None and time.monotonic() - entry_since >= 1.0:
                            return index
            entry_since = (entry_since or time.monotonic()) if entry_seen else None
            time.sleep(.35)
        raise PageWaitError(stages[-1], best, screenshot=True, blocked_by=blocked, screen_labels=visible,
                            unsettled=set(best) == set(stages[-1]) and not blocked)

    def first_launch_terms(self):
        return any(self.startup_blocker(snapshot) == "consent" for snapshot in self.page_snapshots(time.monotonic() + 8))

    @staticmethod
    def terms_screen(labels):
        rows = {label_text(label) for label in labels}
        return (
            {"terms & privacy", "agree"} <= rows or {"user agreement", "agree"} <= rows
            or {"data & ai transparency", "i understand & agree"} <= rows
            or ("agree and continue" in rows and any(label.startswith("welcome to ") for label in rows))
            or ("agree" in rows and any(label.startswith("i have read and agree to the terms") and
                                        "privacy policy" in label for label in rows))
            or ("agree & continue" in rows and any("privacy policy" in label and "terms of use" in label and
                                                 "i have read and agree" in label for label in rows))
        )

    @staticmethod
    def continue_terms(labels):
        return Device.welcome_button(labels) is not None

    @staticmethod
    def welcome_button(labels):
        rows = {label_text(v) for v in labels}
        if "continue" in rows and any("by tapping continue, you agree" in s and "privacy policy" in s
                                      and "terms of service" in s for s in rows):
            return "Continue"
        if "agree" in rows and ({"terms", "privacy", "welcome", "i agree"}.issubset(rows) or
            ({"terms of service", "privacy policy"}.issubset(rows) and
             any("you agree to our terms of service and privacy policy" in s for s in rows))):
            return "Agree"
        if "agree and continue" in rows and any(row.startswith("welcome to ") for row in rows) and (
                {"terms of service", "privacy policy"}.issubset(rows) and
                any("i have read and agree" in row for row in rows)):
            return "Agree and continue"
        if {"agree", "terms", "privacy"}.issubset(rows) and (
                any(row.startswith("welcome to ") for row in rows) and
                any(row.startswith("i have read and agree") for row in rows)):
            return "Agree"
        if {"agree to continue", "terms of service", "privacy policy", "agree and continue"}.issubset(rows) and (
                any(row.startswith("i have read and agree") for row in rows)):
            return "Agree and continue"
        return None

    @staticmethod
    def startup_blocker(labels):
        rows = {label_text(label) for label in labels}
        if Device.terms_screen(rows) or Device.welcome_button(rows) or ({"privacy policy", "agree and continue"}.issubset(rows)
                                            and "agree to continue" in rows):
            return "consent"
        if ({"terms of service", "privacy policy", "agree and continue"}.issubset(rows)
                and any(row.startswith("i have read and agree") for row in rows)):
            return "consent"
        if any(row.startswith("checkbox:") for row in rows) and any(
            row.startswith("by tapping ") and "terms of service" in row and "privacy policy" in row for row in rows
        ):
            return "consent"
        if "continue" in rows and any(
                row.startswith("source:") and re.search(r"(?:consent_flow|onboarding|intro_flow)[^/]*\.dart:", row)
                for row in rows):
            return "intro"
        return None

    def runtime_source_ref(self, reference):
        path, line, column = reference[len("source:"):].rsplit(":", 2)
        if path not in self.source_lines:
            return reference
        mapped = self.source_lines[path].get(int(line))
        if mapped is None:
            raise PageWaitError((reference,), screen_labels=(f"截图源码替换了目标控件所在行：{reference}",))
        return f"source:{path}:{mapped}:{column}"

    def advance_capture_welcome(self, timeout=8):
        # Only the probe in our debug build can authorize this exact welcome screen.
        if not self.probe:
            return False
        deadline = time.monotonic() + timeout
        checked = submitted = False
        intro_seen = set()
        while time.monotonic() < deadline:
            rows = self.flutter_labels()
            if rows:
                labels = [row["label"] for row in rows]
                button = self.welcome_button(labels)
                intro = not button and self.startup_blocker(labels) == "intro"
                if intro:
                    button = "Continue"
                if not button:
                    if submitted or intro_seen:
                        return True
                    return False
                boxes = [row for row in rows if row["label"] in ("checkbox:unchecked", "checkbox:checked")]
                if len(boxes) > 1:
                    return False
                needs_check = bool(boxes and boxes[0]["label"] == "checkbox:unchecked")
                if submitted or (needs_check and checked):
                    time.sleep(.3)
                    continue
                label = "checkbox:unchecked" if needs_check else button
                points = {(row["x"], row["y"]) for row in rows if label_text(row["label"]) == label_text(label)}
                if len(points) != 1:
                    return False
                if intro:
                    screen = tuple(sorted(label_text(v) for v in labels if not v.startswith("source:")))
                    if screen in intro_seen:
                        time.sleep(.3)
                        continue
                    if len(intro_seen) >= 4:
                        return False
                    intro_seen.add(screen)
                self.foreground()
                self.adb("shell", "input", "tap", *map(str, points.pop()))
                if needs_check:
                    checked = True
                elif not intro:
                    submitted = True
            time.sleep(.3)
        return False

    @staticmethod
    def check_feedback(snapshot):
        labels = {label_text(text) for text in snapshot if text.strip()}
        reports = sorted(text for text in labels if REPORT_ACTION.fullmatch(text))
        menu_labels = labels & (FEEDBACK_FORM_FIELDS | {"skip this", "block user", "cancel", "取消", "跳过"})
        if reports and menu_labels:
            raise CapturePresentationError("当前页面显示举报菜单或表单 · " + "、".join(reports),
                                           blocked_by=(*reports, *sorted(menu_labels)), screen_labels=snapshot)
        if labels & FEEDBACK_FORM_FIELDS and any(FEEDBACK_PAGE.search(text) for text in labels):
            raise CapturePresentationError("设备当前显示意见反馈表单", screen_labels=snapshot)

    def keyboard_visible(self):
        state = self.adb("shell", "dumpsys input_method; dumpsys window displays", timeout=8).decode(errors="replace")
        if re.search(r"\bmInputShown=true\b", state):
            return True
        return bool(re.search(r"(?m)^\s*(?:mSource=)?InsetsSource[^\r\n]*\btype=ime\b[^\r\n]*\bvisible=true\b", state, re.I))

    def hide_keyboard(self):
        if not self.keyboard_visible():
            return False
        self.adb("shell", "input", "keyevent", "4")
        end = time.monotonic() + 6
        while time.monotonic() < end:
            time.sleep(.25)
            if not self.keyboard_visible():
                self.foreground()
                time.sleep(.35)
                return True
        raise ValueError("输入法仍显示，无法采集无遮挡截图")

    def _fill_field(self, selector, action, point):
        # Opening the IME can move a bottom sheet and transfer focus after the first tap.
        # Resolve the field again after layout, never reuse the pre-keyboard coordinates.
        def current():
            rows = self.flutter_labels()
            fields = [row for row in rows if row.get("editable") and label_text(row["label"]) == label_text(selector)
                      and (not action.within or action.within in row.get("owners", ()))]
            if action.match_index is not None:
                fields.sort(key=lambda row: (row["y"], row["x"]))
                field = fields[action.match_index - 1] if len(fields) >= action.match_index else None
            else:
                field = fields[0] if len(fields) == 1 else None
            if field is None or "inputFocus" not in field:
                return None
            xy = field["x"], field["y"]
            values = [row["label"] for row in rows if row.get("fieldValue") and (row["x"], row["y"]) == xy]
            return xy, field["inputFocus"], next(iter(values), "")

        time.sleep(.4)
        state = current() if self.probe else None
        if state is None:
            if self.probe:
                raise PageWaitError((action.label,), blocked_by=("未能唯一核对本次输入框及其焦点，未写入演示文字",))
            self.adb("shell", "input", "text", action.value.replace(" ", "%s"))
            return point
        for attempt in range(3):
            if state[2] == action.value:
                return point
            # Wait for consecutive reads at the same location. Some keyboards move
            # the field after focus changes, even between two ADB commands.
            until = time.monotonic() + 3
            while time.monotonic() < until:
                previous = state
                time.sleep(.2)
                state = current()
                if state is None:
                    raise PageWaitError((action.label,), blocked_by=("输入框在键盘切换时离开当前页面",))
                if state[:2] == previous[:2]:
                    break
            if not state[1]:
                self.foreground()
                point = state[0]
                self.adb("shell", "input", "tap", *map(str, point))
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                time.sleep(.2)
                state = current()
                if state and state[1]:
                    break
            if not state:
                break
            if not state[1]:
                continue
            if state[2]:
                self.adb("shell", "input", "keycombination", "113", "29")
            self.adb("shell", "input", "text", action.value.replace(" ", "%s"))
            time.sleep(.3)
            state = current()
            if not state:
                break
            if state[2] == action.value:
                return point
        # A keyboard can keep focus on its suggestion strip while the application
        # loses its text connection. Only the injected debug probe can take this path.
        if action.match_index is None and self.probe_dir and self._edit_visible_field(selector, action):
            return point
        raise PageWaitError((action.label,), blocked_by=("输入框未回读到本步演示值",))

    def _edit_visible_field(self, selector, action):
        return self._probe_command(selector=selector, within=action.within, value=action.value) is True

    def _probe_command(self, **command):
        """True = dispatched, False = definitely not dispatched, None = receipt lost."""
        self.foreground()
        if self.probe_dir not in {"cache", "code_cache"}:
            return False
        token = uuid.uuid4().hex
        # Both timestamps are device-local. A navigation observation is single-use.
        scene = command.get("scene") or {}
        observation = command.get("tab") or command.get("page") or (scene if "view" in scene else None)
        if observation:
            expires = observation["view"] // 1000 + 3000
        else:
            epoch = self.adb("shell", "date", "+%s", timeout=4).decode().strip()
            if not epoch.isdecimal():
                return False
            expires = (int(epoch)+6)*1000
        data = json.dumps(dict(token=token, expires=expires, **command), ensure_ascii=True)
        script = (f"cd {self.probe_dir} && printf %s {shlex.quote(data)} > acs_edit.tmp && "
                  "mv acs_edit.tmp acs_edit.req && i=0; while [ \"$i\" -lt 50 ]; do "
                  "if [ ! -f acs_edit.req ]; then cat acs_edit.json; exit; fi; "
                  "i=$((i+1)); sleep 0.05; done")
        try:
            raw = self.adb("shell", f"{shlex.join(self.run_as())} sh -c {shlex.quote(script)}", timeout=7)
        except ValueError as exc:
            if isinstance(exc.__cause__, subprocess.TimeoutExpired):
                return None
            raise
        try:
            receipt = json.loads(raw)
        except ValueError:
            return None
        if (isinstance(receipt, dict) and receipt.get("token") == token and not receipt.get("uncertain")
                and type(receipt.get("applied")) is bool):
            return receipt["applied"]
        return None

    def select_tab(self, route):
        """Use the live destination's callback once, or a fresh hit-tested ADB tap."""
        self.foreground()
        self.hide_keyboard()
        bar, index, count = route["bar"], route["index"], route["count"]
        material = bar in {"NavigationBar", "BottomNavigationBar"}
        if type(index) is not int or type(count) is not int or not 2 <= count <= 8 or not 0 <= index < count:
            raise PageWaitError(["widget:" + route["page"]])
        rows = []
        tried_callback = False
        dispatched = None
        for attempt in range(3):
            rows = self.flutter_labels()
            labels = [row["label"] for row in rows]
            if self.startup_blocker(labels):
                break
            scoped = [r for r in rows if bar in r.get("owners", ())] if material or bar == "ConvexAppBar" else rows
            if bar == "ConvexAppBar" and len({r.get("instances", {}).get(bar) for r in scoped}) > 1:
                break
            tagged = [r for r in scoped if r.get("tab")] if material else []
            points = set()
            if tagged:
                if any(not isinstance(r["tab"], dict) or
                       any(type(r["tab"].get(k)) is not int for k in ("instance", "count", "index", "selected"))
                       for r in tagged):
                    break
                states = {(r["tab"]["instance"], r["tab"]["count"], r["tab"]["selected"]) for r in tagged}
                if len(states) != 1 or any(r["tab"]["count"] != count or not 0 <= r["tab"]["index"] < count or
                                           not 0 <= r["tab"]["selected"] < count for r in tagged):
                    break
                if route.get("label"):
                    # A reordered bar can have the right length but a different
                    # destination at this index. Repeated/translated labels are not evidence.
                    named = {r["tab"]["index"] for r in tagged if label_text(r["label"]) == label_text(route["label"])}
                    if len(named) == 1 and index not in named:
                        break
                matches = [r for r in tagged if r["tab"]["index"] == index]
                if matches:
                    row = matches[0]
                    tab = row["tab"]
                    if tab["selected"] == index:
                        return dispatched
                    if any(r["tab"].get("disabled") for r in matches):
                        break
                    point = row["x"], row["y"]
                    if (not tried_callback and attempt < 2 and type(tab.get("view")) is int
                            and getattr(self, "probe", False) and getattr(self, "probe_dir", None)):
                        tried_callback = True
                        command = {key: tab[key] for key in ("view", "instance", "index", "selected", "count")}
                        receipt = self._probe_command(tab=dict(command, bar=bar))
                        if receipt is not False:
                            dispatched = point
                        # A rejection requires fresh geometry. A lost receipt must
                        # never turn a potentially successful callback into two taps.
                        continue
                    points.add(point)
            else:
                if any(route["page"] in r.get("owners", ()) for r in rows):
                    return dispatched
                if route.get("source"):
                    source = self.runtime_source_ref(route["source"])
                    points = {(r["x"], r["y"]) for r in scoped if r["label"] == source}
                    if not material and len(points) == count:
                        # Only a shared builder with all declared instances on one row.
                        if max(y for x, y in points) - min(y for x, y in points) <= 8:
                            points = {sorted(points)[index]}
                if len(points) != 1 and route.get("label"):
                    points = {(r["x"], r["y"]) for r in scoped if r["label"] == route["label"]}
                if not points and bar == "ConvexAppBar" and route.get("icon"):
                    points = {(r["x"], r["y"]) for r in scoped if r["label"] == route["icon"]}
            if dispatched and any(route["page"] in r.get("owners", ()) for r in rows):
                return dispatched
            if len(points) == 1 and not dispatched:
                point = points.pop()
                self.foreground()
                self.adb("shell", "input", "tap", *map(str, point))
                return point
            if attempt < 2:
                time.sleep(.3)
        raise PageWaitError(["widget:" + route["page"]], screen_labels=[r["label"] for r in rows])

    def _open_named_page(self, action):
        """Only dispatch the sole, guarded navigation action of a verified scene."""
        target = getattr(self, "scene_target", None)
        if (not getattr(self, "scene_mode", False) or not getattr(self, "scene_pages", None)
                or not target or len(target.steps) != 1 or target.steps[0] is not action
                or action.kind != "tap" or not action.before or not action.expect or action.retry_on
                or action.match_index or action.reveal):
            return None
        markers = [m[7:] for m in target.ready_labels if m.startswith("widget:")]
        if len(markers) != 1 or markers[0] not in self.scene_pages:
            return None
        page = markers[0]
        if any(m.startswith("widget:") and m[7:] != page for m in action.expect):
            return None
        rows = self.flutter_labels()
        if (not rows or self.startup_blocker([r["label"] for r in rows])
                or any(r.get("inputFocus") or page in r.get("owners", ()) for r in rows)):
            return None
        source = self.runtime_source_ref(action.source_ref) if action.source_ref else None
        choices = {}
        # For argument-bearing destinations, bind an actual user-visible item to
        # its original callback. A shared builder location alone cannot select it.
        member_labels = {r["page"]["instance"]: set() for r in rows if isinstance(r.get("page"), dict)
                         and "control" in r["page"] and type(r["page"].get("instance")) is int}
        for member in rows:
            if not member.get("fieldValue") and isinstance(member.get("instances"), dict):
                for instance in member["instances"].values():
                    if type(instance) is int and instance in member_labels:
                        member_labels[instance].add(member["label"])
        for row in rows:
            ref = row.get("page")
            if (not isinstance(ref, dict) or ref.get("widget") != page
                    or type(ref.get("instance")) is not int or type(ref.get("view")) is not int
                    or not isinstance(ref.get("source"), str) or not ref["source"].startswith("source:lib/")
                    or source and ref["source"] != source
                    or action.within and action.within not in row.get("owners", ())):
                continue
            if "control" in ref:
                if type(ref["control"]) is not int:
                    continue
                labels = member_labels.get(ref["instance"], set())
                if action.stable_ref and action.stable_ref not in labels:
                    continue
                expected = [action.anchor] if action.anchor else []
                if not action.stable_ref and not (action.anchor and source):
                    expected.append(action.label)
                visible = {label_text(label) for label in labels}
                if any(not label_text(text) or text.startswith(("source:", "widget:"))
                       or label_text(text) not in visible for text in expected):
                    continue
            elif action.anchor or action.stable_ref and row["label"] != action.stable_ref:
                continue
            choices[ref["source"], ref["instance"]] = row
        if len(choices) != 1:
            return None
        row = next(iter(choices.values()))
        ref = {k: row["page"][k] for k in ("source", "instance", "view", "widget")}
        if "control" in row["page"]:
            ref["control"] = row["page"]["control"]
        if self._probe_command(page=ref) is False:
            return None
        # A missing acknowledgement can mean the app navigated. Let _capture_step
        # validate the required destination; never issue a second action here.
        return row["x"], row["y"]

    def step(self, action):
        self.keyboard_guard_intervened = False
        self.ocr_fallback_used = False
        if action.kind=="pick_image":
            from .gallery import select
            if action.label not in self.gallery:raise ValueError("设备相册缺少本次素材："+action.label)
            return select(self,self.gallery[action.label])
        self.foreground()
        tap_point = None
        if action.kind == "hide_keyboard":
            self.hide_keyboard()
        elif action.kind == "swipe":
            size = re.findall(rb"(\d+)x(\d+)", self.adb("shell", "wm", "size"))
            if not size:
                raise ValueError("无法读取设备尺寸以执行滑动")
            width, height = map(int, size[-1])
            positions = {
                "up": (.50, .80, .50, .30), "down": (.50, .30, .50, .80),
                "left": (.85, .50, .15, .50), "right": (.15, .50, .85, .50),
                "lower-left": (.85, .73, .15, .73), "lower-right": (.15, .73, .85, .73),
            }
            coordinates = [round(fraction * dimension) for fraction, dimension
                           in zip(positions[action.label], (width, height, width, height))]
            self.adb("shell", "input", "swipe", *coordinates, 400)
        elif action.kind == "back":
            self.adb("shell", "input", "keyevent", "4")
        else:
            if point := self._open_named_page(action):
                return point
            options = dict(editable=action.kind == "fill", match_index=action.match_index, within=action.within)
            selector = action.stable_ref or action.source_ref or action.label
            if not action.stable_ref and action.anchor:
                # An anchor is useful even when the model has no source_ref.
                # This is the common-card case where a visible author or title
                # disambiguates a repeated action label.
                options["anchor"] = action.anchor
                options["require_anchor"] = True
            elif action.source_ref and not action.stable_ref and (action.within or action.kind == "tap"):
                options["anchor"] = action.label
            if action.kind == "tap" and action.before and action.expect:
                options["keyboard_guard"] = action.before
            if action.source_ref and not action.stable_ref:
                selector = self.runtime_source_ref(action.source_ref)
            point = self.node(selector, bool(action.reveal) or action.kind == "tap_if_present", **options)
            if not point and action.reveal:
                for _ in range(3):
                    self.step(Action(kind="swipe", label=action.reveal))
                    point = self.node(selector, True, **options)
                    if point:
                        break
                if not point and action.kind != "tap_if_present":
                    point = self.node(selector, **options)
            if point:
                self.foreground()
                self.adb("shell", "input", "tap", *map(str,point))
                tap_point = point
                if action.kind == "fill":
                    tap_point = self._fill_field(selector, action, point)
        time.sleep(.5)
        return tap_point

    def wait_target(self, target, *, for_capture=False, timeout=22):
        self.soft_demo_missing = ()
        options = {}
        if for_capture:
            scopes = [label[7:] for label in target.ready_labels if label.startswith("widget:")]
            tab_label = getattr(self, "capture_tab_labels", {}).get(scopes[0]) if len(scopes) == 1 else None
            if tab_label:
                options["capture_tab"] = next((label for label in target.ready_labels
                                               if label_text(label) == label_text(tab_label)), None)
        try:
            return self.wait_page((*target.ready_labels, *target.demo_ready), excludes=target.ready_excludes,
                                  for_capture=for_capture, timeout=timeout, **options)
        except PageWaitError as exc:
            if (target.demo_ready and set(target.ready_labels) <= set(exc.matched)
                    and set(target.demo_ready).intersection(exc.missing) and not exc.blocked_by):
                if self._page_has_visible_content(exc.screen_labels, target.ready_labels):
                    self.soft_demo_missing = tuple(sorted(set(target.demo_ready).intersection(exc.missing)))
                    return
                raise DemoNotReady(target, exc) from exc
            raise

    @staticmethod
    def _page_has_visible_content(labels, ready):
        if screen_state(labels)[0] != "page":
            return False
        required = {label_text(marker) for marker in ready}
        content = []
        for value in labels:
            normalized = label_text(value)
            if (not normalized or normalized in required or value.startswith(EXACT_MARKERS)
                    or LOADING_LABEL.fullmatch(value.strip()) or EMPTY_LABEL.fullmatch(value.strip())):
                continue
            content.append(normalized)
        return len(set(content)) >= 3

    def photograph(self, target, folder, *, comparison_files=None, comparison_shots=None):
        self.foreground()
        self.hide_keyboard()
        time.sleep(.55)
        ocr_marker = None
        if target.ready_labels or target.demo_ready:
            if getattr(self, "direct_tab", False):
                ocr_marker = self.wait_target(target, for_capture=True, timeout=7)
            else:
                ocr_marker = self.wait_target(target, for_capture=True)
        else:
            # Old hand-authored tasks may have no page marker. They remain
            # available for manual evaluation, but a blank/loading page is not a candidate.
            for snapshot in self.page_snapshots(time.monotonic() + 5):
                self.check_feedback(snapshot)
                state, _ = screen_state(snapshot)
                if state != "page":
                    raise CapturePresentationError("当前仍处于空态、加载或首启流程，未采集")
        if self.keyboard_visible():
            raise CapturePresentationError("目标页重新打开了输入法，拍摄前需要收起键盘")
        data = self.adb("exec-out", "screencap", "-p")
        self.foreground()
        if self.keyboard_visible():
            raise CapturePresentationError("采集时输入法重新出现，需修订进入目标页后的操作")
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            if image.format != "PNG" or min(image.size) < 320:
                raise ValueError("截图分辨率不足或格式异常")
            width,height = image.size
            thumb = thumbnail(image)
            if max(ImageStat.Stat(thumb).stddev) < 5:
                raise CapturePresentationError("画面近乎纯色，需核实页面加载完成或更换可验收的截图目标",
                                               picture_issue="near_blank", snapshot=data)
        if ocr_marker:
            self._verify_capture_tab(data, ocr_marker, target, height)
        folder.mkdir(parents=True, exist_ok=True)
        comparisons = folder.glob("*.png") if comparison_files is None else comparison_files
        for other in comparisons:
            if other.stem.split("_")[0] == target.id:
                continue
            with Image.open(other) as prev:
                if sum(ImageStat.Stat(ImageChops.difference(thumb,thumbnail(prev))).mean)/3 < 3.5:
                    prior = next((item for item in (comparison_shots or ())
                                  if isinstance(item, dict) and item.get("file") == other.name), None)
                    prior_markers = set(prior.get("ready_markers", ())) if isinstance(prior, dict) else set()
                    current_markers = set((*target.ready_labels, *target.demo_ready))
                    if getattr(self, "scene_mode", False) or not prior_markers or prior_markers == current_markers:
                        raise CapturePresentationError(f"与候选图 {other.stem.split('_')[0]} 高度相似",
                                                       picture_issue="duplicate", snapshot=data)
        filename = target.id + "_" + uuid.uuid4().hex[:8] + ".png"
        (folder / filename).write_bytes(data)
        result = dict(file=filename, target=target.id, title=target.title, evidence=target.evidence, device_verified=True,
                      width=width,height=height,sha256=hashlib.sha256(data).hexdigest(),
                      ready_markers=list(dict.fromkeys((*target.ready_labels, *target.demo_ready))))
        if self.soft_demo_missing:
            result["demo_unobserved"] = list(self.soft_demo_missing)
        if target.demo_ready:
            result["demo_ready"] = target.demo_ready
        if ocr_marker:
            result["ocr_verified_tab"] = ocr_marker
        return result

    def _verify_capture_tab(self, data, marker, target, height):
        from .ocr import read_screen

        labels = (*target.ready_labels, *target.demo_ready)
        matched = tuple(label for label in labels if label != marker)
        try:
            rows = read_screen(data)
        except (ImportError, OSError, ValueError, RuntimeError):
            rows = []
        texts = [row["text"] for row in rows]
        try:
            blocked = capture_blockers(texts, labels, target.ready_excludes)
            if blocked:
                raise PageWaitError(labels, matched, screenshot=True, blocked_by=blocked, screen_labels=texts)
            self.check_feedback(texts)
            if not any(row.get("confidence", 0) >= .85 and label_text(row["text"]) == label_text(marker)
                       and row.get("polygon") and min(y for _, y in row["polygon"]) >= height * .87 for row in rows):
                raise PageWaitError(labels, matched, screenshot=True, screen_labels=texts)
        except PageWaitError as exc:
            exc.snapshot = data
            exc.ocr_rows = rows
            raise


def thumbnail(image):
    w,h = image.size
    return image.crop((0,h//18,w,h-h//16)).convert("RGB").resize((48,64), Image.Resampling.LANCZOS)
