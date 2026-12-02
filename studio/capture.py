import hashlib
import io
import json
import re
import subprocess
import time
import uuid
import xml.etree.ElementTree as ET

from PIL import Image, ImageChops, ImageStat

from .common import run, sha, tool
from .models import FEEDBACK_PAGE

FIRST_LAUNCH_TERMS = "应用首启条款待确认。请在模拟器内核对并处理条款页，然后授权继续采集。"
FEEDBACK_FORM_FIELDS = {"submit", "send", "description", "enter details...", "提交", "发送", "问题描述"}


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
    def __init__(self, labels, matched=(), *, screenshot=False, blocked_by=(), screen_labels=()):
        self.labels = tuple(labels)
        self.matched = tuple(matched)
        self.missing = tuple(label for label in self.labels if label not in self.matched)
        self.blocked_by = tuple(blocked_by)
        self.screen_labels = tuple(screen_labels)
        description = "、".join(self.missing)
        if self.blocked_by:
            super().__init__("等待截图页面超时，仍显示：" + "、".join(self.blocked_by))
            return
        action = "等待截图页面超时，未同时看到" if screenshot else "等待页面控件超时"
        super().__init__(f"{action}：{description}")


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
        self.gallery = {}

    def adb(self, *args, timeout=30):
        return run([*self.cmd, *args], timeout=timeout)

    def foreground_package(self):
        state = self.adb("shell", "dumpsys", "window").decode(errors="replace")
        focus = re.search(r"mCurrentFocus=[^\r\n]*?\s([\w.]+)/", state)
        return focus[1] if focus else ""

    def foreground(self):
        if self.foreground_package() != self.package:
            raise ValueError("当前前台窗口不属于目标应用，请在设备上打开目标页面")

    def launch(self, apk, media=None):
        from .gallery import PICKERS
        for _ in range(2):
            if self.foreground_package() not in PICKERS:
                break
            self.adb("shell", "input", "keyevent", "4")
            time.sleep(.4)
        self.adb("install", "-r", str(apk), timeout=180)
        self.adb("shell","am","force-stop",self.package)
        if media:
            private = ("run-as",self.package)
            self.adb("shell",*private,"mkdir","-p","files/appcapture_demo")
            for path in media:
                token = uuid.uuid4().hex
                remote = "/data/local/tmp/acs-" + token
                staging = "files/appcapture_demo/.incoming-" + token
                try:
                    self.adb("push",str(path),remote,timeout=180)
                    # The pipe stays on Android. Windows text-mode stdin truncates binary audio.
                    self.adb("shell",f"cat {remote} | run-as {self.package} tee {staging} > /dev/null",timeout=180)
                    checksum = self.adb("shell",*private,"sha256sum",staging).decode().split()[0]
                    if checksum != sha(path):
                        raise ValueError(f"设备上的演示文件校验失败：{path.name}")
                    self.adb("shell",*private,"mv",staging,"files/appcapture_demo/"+path.name)
                finally:
                    self.adb("shell","rm","-f",remote)
        self.adb("shell", "am", "start", "-W", "-n", f"{self.package}/{self.activity}", timeout=80)

    def flutter_labels(self):
        prefix = ("shell","run-as",self.package)
        paths = [self.probe_dir] if self.probe_dir else ["code_cache","cache"]
        requested = []
        for directory in paths:
            try:
                self.adb(*prefix, "touch", directory + "/acs_view.req", timeout=2)
            except ValueError as exc:
                unavailable = ("no such file", "permission denied", "not debuggable")
                if isinstance(exc.__cause__, subprocess.TimeoutExpired) or any(item in str(exc).lower() for item in unavailable):
                    continue
                raise
            requested.append(directory)
        end = time.monotonic() + 1.5
        while requested and time.monotonic() < end:
            time.sleep(.15)
            for directory in requested:
                try:
                    self.adb(*prefix, "test", "!", "-f", directory + "/acs_view.req", timeout=1)
                except ValueError:
                    continue
                try:
                    data = self.adb("exec-out", "run-as", self.package, "cat", directory + "/acs_view.json", timeout=2)
                    rows = json.loads(data)
                except ValueError:
                    continue
                if isinstance(rows, list):
                    self.probe_dir = directory
                    for row in rows:
                        if isinstance(row, dict) and row.get("render_error") is True:
                            message = " ".join(str(row.get("label") or "ErrorWidget").split())[:350]
                            raise ValueError(f"页面包含 Flutter 渲染错误：{message}")
                    return [row for row in rows if isinstance(row, dict) and isinstance(row.get("label"), str)
                            and isinstance(row.get("x"), int) and isinstance(row.get("y"), int)
                            and row["x"] >= 0 and row["y"] >= 0]
        return []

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
            xml=self.adb("exec-out","run-as",self.package,"cat","shared_prefs/FlutterSharedPreferences.xml")
            for element in ET.fromstring(xml):
                name=element.get("name","").removeprefix("flutter.")
                if name in proof["preference_keys"]:
                    value = element.get("value")
                    keys[name] = value if element.tag == "boolean" and value in ("true", "false") else "present"
        except (ValueError, ET.ParseError):
            pass
        return {"visible_labels":sorted(visible)[:40],"stored_keys":keys}

    def native_nodes(self, timeout=12):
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
            if node.get("package") != self.package or node.get("visible-to-user") == "false":
                continue
            bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds", ""))
            if bounds:
                x, y, right, bottom = map(int, bounds.groups())
                if right > x and bottom > y:
                    labels = tuple(node.get(field, "") for field in ("text", "content-desc", "hint"))
                    yield labels, node.get("resource-id", ""), ((x+right)//2, (y+bottom)//2)

    def node(self, label, optional=False, *, editable=False):
        if label == "+" and self.probe:
            label = "icon:add"
        end = time.monotonic() + (4 if optional else 22)
        visible = ()
        while time.monotonic() < end:
            matches = self.flutter_labels() if self.probe else []
            typed = self.probe and any("editable" in entry for entry in matches)
            if matches:
                visible = tuple(entry["label"] for entry in matches)
                for exact in (True,False):
                    points = set()
                    for entry in matches:
                        text = entry["label"].casefold()
                        if editable and typed and not entry.get("editable"):
                            continue
                        if (exact and text == label.casefold()) or (not exact and not label.startswith("icon:") and label.casefold() in text):
                            points.add((entry["x"], entry["y"]))
                    if len(points) == 1:
                        return next(iter(points))
                    if exact and points:
                        break
            if not label.startswith("icon:") and not (editable and typed):
                for labels, resource_id, point in self.native_nodes(timeout=max(1, end - time.monotonic())):
                    if any(label.casefold() in field.casefold() for field in (*labels, resource_id)):
                        return point
            time.sleep(.35)
        if not optional:
            raise PageWaitError((label,), screen_labels=visible)

    def wait_page(self, labels, *, excludes=()):
        labels = tuple(labels)
        if not labels:
            return
        end = time.monotonic() + 22
        # Match independent words so “All” cannot match “Install”.
        patterns = [re.compile(rf"^{re.escape(label)}$" if label.startswith("icon:") else
                               rf"(?<![A-Za-z0-9]){re.escape(label)}(?![A-Za-z0-9])", re.I)
                    for label in labels]
        rejected = ()
        best = ()
        visible = ()
        while time.monotonic() < end:
            for snapshot in self.page_snapshots(end):
                if snapshot:
                    visible = snapshot
                matched = tuple(label for label, pattern in zip(labels, patterns)
                                if any(pattern.search(text) for text in snapshot))
                if matched == labels:
                    rejected = tuple(label for label in excludes
                                     if any(label.casefold() in text.casefold() for text in snapshot))
                    if not rejected:
                        return
                if len(matched) > len(best):
                    best = matched
            time.sleep(.35)
        if rejected:
            raise PageWaitError(labels, labels, screenshot=True, blocked_by=rejected, screen_labels=visible)
        raise PageWaitError(labels, best, screenshot=True, screen_labels=visible)

    def page_snapshots(self, end):
        if self.probe:
            yield [row["label"] for row in self.flutter_labels()]
        if time.monotonic() < end:
            timeout = min(8, max(1, end - time.monotonic()))
            yield [text for texts, _, _ in self.native_nodes(timeout=timeout) for text in texts]

    def first_launch_terms(self):
        for snapshot in self.page_snapshots(time.monotonic() + 8):
            labels = [" ".join(label.casefold().split()) for label in snapshot if label]
            if ({"terms & privacy", "agree"}.issubset(labels)
                    or {"user agreement", "agree"}.issubset(labels)
                    or {"data & ai transparency", "i understand & agree"}.issubset(labels)):
                return True
            if any(label.startswith("welcome to ") for label in labels) and "agree and continue" in labels:
                return True
            if (any("privacy policy" in label and "terms of use" in label and "i have read and agree" in label
                    for label in labels) and any(label == "agree & continue" for label in labels)):
                return True
        return False

    def keyboard_visible(self):
        state = self.adb("shell", "dumpsys", "input_method", timeout=8).decode(errors="replace")
        if re.search(r"\bmInputShown=true\b", state):
            return True
        windows = self.adb("shell", "dumpsys", "window", "displays", timeout=8).decode(errors="replace")
        return bool(re.search(r"(?m)^\s*(?:mSource=)?InsetsSource[^\r\n]*\btype=ime\b[^\r\n]*\bvisible=true\b", windows, re.I))

    def hide_keyboard(self):
        if not self.keyboard_visible():
            return
        self.adb("shell", "input", "keyevent", "4")
        end = time.monotonic() + 6
        while time.monotonic() < end:
            time.sleep(.25)
            if not self.keyboard_visible():
                self.foreground()
                time.sleep(.35)
                return
        raise ValueError("输入法仍显示，无法采集无遮挡截图")

    def step(self, action):
        if action.kind=="pick_image":
            from .gallery import select
            if action.label not in self.gallery:raise ValueError("设备相册缺少本次素材："+action.label)
            return select(self,self.gallery[action.label])
        self.foreground()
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
            point = self.node(action.label, editable=True) if action.kind == "fill" else self.node(
                action.label, action.kind == "tap_if_present")
            if point:
                self.adb("shell", "input", "tap", *map(str,point))
                if action.kind == "fill":
                    time.sleep(.4)
                    self.adb("shell","input","text",action.value.replace(" ","%s"))
        time.sleep(.5)

    def photograph(self, target, folder, *, comparison_files=None):
        self.foreground()
        self.hide_keyboard()
        if target.ready_labels:
            if target.ready_excludes:
                self.wait_page(target.ready_labels, excludes=target.ready_excludes)
            else:
                self.wait_page(target.ready_labels)
        time.sleep(.55)
        for snapshot in self.page_snapshots(time.monotonic() + 5):
            labels = {text.strip().casefold() for text in snapshot if text.strip()}
            if labels & FEEDBACK_FORM_FIELDS and any(FEEDBACK_PAGE.search(text) for text in labels):
                raise ValueError("设备当前显示意见反馈表单，请切换到截图目标")
        if self.keyboard_visible():
            raise ValueError("目标页重新打开了输入法，无法采集无遮挡截图")
        data = self.adb("exec-out", "screencap", "-p")
        self.foreground()
        if self.keyboard_visible():
            raise ValueError("采集时输入法重新出现，请关闭输入法后补拍")
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            if image.format != "PNG" or min(image.size) < 320:
                raise ValueError("截图分辨率不足或格式异常")
            width,height = image.size
            thumb = thumbnail(image)
            if max(ImageStat.Stat(thumb).stddev) < 5:
                raise ValueError("画面近乎纯色，请等待页面加载后补拍")
        folder.mkdir(parents=True, exist_ok=True)
        comparisons = folder.glob("*.png") if comparison_files is None else comparison_files
        for other in comparisons:
            if other.stem.split("_")[0] == target.id:
                continue
            with Image.open(other) as prev:
                if sum(ImageStat.Stat(ImageChops.difference(thumb,thumbnail(prev))).mean)/3 < 3.5:
                    raise ValueError("与已有候选图高度相似，请切换功能页面")
        filename = target.id + "_" + uuid.uuid4().hex[:8] + ".png"
        (folder / filename).write_bytes(data)
        return dict(file=filename, target=target.id, title=target.title, evidence=target.evidence,
                    width=width,height=height,sha256=hashlib.sha256(data).hexdigest())


def thumbnail(image):
    w,h = image.size
    return image.crop((0,h//18,w,h-h//16)).convert("RGB").resize((48,64), Image.Resampling.LANCZOS)
