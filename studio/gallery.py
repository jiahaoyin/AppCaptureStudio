"""Deliver a known source photo to Android's system picker and select it by identity."""
import hashlib
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from .common import sha

PICKERS = {'com.android.documentsui','com.google.android.documentsui','com.android.providers.media.module',
           'com.google.android.providers.media.module','com.android.providers.media','com.google.android.photopicker'}
PICKER_CONFIRM_LABEL = re.compile(
    r"(?:add|done|select|添加|完成|选择)(?:\s*(?:\([1-9][0-9]*\)|（[1-9][0-9]*）))?",
    re.IGNORECASE,
)
PICKER_CONFIRM_IDS = {"button_add", "add_button"}
ALBUM_TAB_LABELS = {"albums", "collections", "相册", "合集", "收藏集"}


class PickerError(ValueError):
    def __init__(self, stage, asset, foreground, controls):
        self.stage = stage
        self.asset = asset["name"]
        self.foreground = foreground
        self.controls = tuple(controls)
        detail = {
            "not_open": "选图步骤未打开 Android 系统选图器",
            "unsupported": "当前前台无法识别为受支持的 Android 系统选图器",
            "asset_missing": "系统选图器已打开，但未找到经过校验的批次原图",
            "not_confirmed": "已点击批次原图，但选图器未确认并返回应用",
        }[stage]
        super().__init__(f"{detail} · {asset['name']} · 相册 {asset['album']}")


def place(device, file, job):
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}',file.name) or file.suffix.lower() not in {'.png','.jpg','.jpeg','.webp'}:
        raise ValueError('不支持的相册文件名')
    digest=sha(file); album='ACS-'+hashlib.sha256((job+file.name+digest).encode()).hexdigest()[:14]
    basename=album+'-'+file.name; directory='/sdcard/Pictures/'+album; remote=directory+'/'+basename
    query="content query --uri content://media/external/images/media --projection _id --where \"_display_name='"+basename+"'\""
    asset = dict(album=album,name=basename,sha256=digest,device_path=remote)
    existing = device.adb(
        "shell", f"if [ -f {remote} ]; then sha256sum {remote} && {query}; fi || true", timeout=8
    ).decode(errors="replace")
    if existing.startswith(digest + " ") and re.search(r"\b_id=\d+", existing):
        return asset
    # Android can report boot complete before FUSE permits writes to shared Pictures.
    end=time.monotonic()+55
    while True:
        try:
            device.adb('shell','mkdir','-p',directory)
            device.adb('push',str(file),remote,timeout=120)
            break
        except ValueError as exc:
            transient=any(reason in str(exc).lower() for reason in ('permission denied','operation not permitted','read-only file system','no such file or directory'))
            if not transient or time.monotonic()>=end:raise
            time.sleep(2)
    if device.adb('shell','sha256sum',remote).decode().split()[0]!=digest:raise ValueError('设备相册原图哈希校验失败')
    device.adb('shell','am','broadcast','-a','android.intent.action.MEDIA_SCANNER_SCAN_FILE','-d','file://'+remote)
    # Restrict the query to our unique file, independent of other images in Recents.
    end=time.monotonic()+20
    while time.monotonic()<end:
        if re.search(rb'\b_id=\d+',device.adb('shell',query)):
            return asset
        time.sleep(.5)
    raise ValueError('文件已传入设备，但系统相册尚未索引 '+basename)


def picker_nodes(device):
    try:
        data=device.adb('exec-out','uiautomator','dump','/dev/tty',timeout=8)
    except ValueError as exc:
        if isinstance(exc.__cause__, subprocess.TimeoutExpired) or any(
            text in str(exc).lower() for text in ('could not get idle state', 'null root node', 'no root node')
        ):
            return []
        raise
    begin=data.find(b'<?xml');end=data.rfind(b'</hierarchy>')
    if begin<0 or end<begin:return []
    try:
        return [n for n in ET.fromstring(data[begin:end+12]).iter('node') if n.get('package') in PICKERS]
    except ET.ParseError:
        return []


def center(node):
    bounds = _bounds(node)
    if not bounds:raise ValueError('系统选图控件缺少位置')
    x, y, right, bottom = bounds
    return str((x+right)//2), str((y+bottom)//2)


def picker_confirmation(nodes):
    for node in nodes:
        if node.get("enabled") == "false":
            continue
        if any(PICKER_CONFIRM_LABEL.fullmatch(node.get(attr, "").strip()) for attr in ("text", "content-desc")):
            return node
        resource_id = node.get("resource-id", "").rsplit("/", 1)[-1]
        if resource_id in PICKER_CONFIRM_IDS and node.get("clickable") == "true":
            return node
    return None


def _bounds(node):
    match = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds", ""))
    return tuple(map(int, match.groups())) if match else None


def _album_thumbnail(nodes, album):
    back = next((bounds for node in nodes
                 if (node.get("content-desc", "").casefold() in {"back", "navigate up", "返回"}
                     or node.get("resource-id", "").rsplit("/", 1)[-1] == "coui_toolbar_back_view")
                 and (bounds := _bounds(node))), None)
    header = next((bounds for node in nodes
                   if album.casefold() in {node.get(field, "").strip().casefold() for field in ("text","content-desc")}
                   and (bounds := _bounds(node))), None)
    if not header or not back or header[1] >= back[3] or header[3] <= back[1]:
        return None
    covers = {}
    for node in nodes:
        area = _bounds(node)
        if not area or area[1] <= header[3] or node.get("enabled") == "false":
            continue
        resource = node.get("resource-id", "").rsplit("/", 1)[-1]
        if (resource in {"icon_thumbnail", "media_grid_item", "item_image", "thumbnail", "image_thumbnail"}
                or node.get("content-desc", "").casefold().startswith(("photo taken on", "拍摄于", "照片拍摄于"))):
            covers[area] = node
            continue
        # Compose thumbnails may have no label or resource ID.
        if (node.get("clickable") == "true" and not node.get("text") and not node.get("content-desc")
                and area[2] - area[0] >= 2 * (back[2] - back[0])
                and area[3] - area[1] >= 2 * (back[3] - back[1])):
            covers.setdefault(area, node)
    return next(iter(covers.values())) if len(covers) == 1 else None


def select(device,asset):
    entered=False; tapped=False; deadline=time.monotonic()+45
    opened = False
    foreground = ""
    observed = set()
    scrolls = 0
    navigated = set()
    while time.monotonic()<deadline:
        foreground = device.foreground_package()
        if tapped and foreground == device.package:
            return
        if not opened and time.monotonic() >= deadline - 35 and foreground == device.package:
            raise PickerError("not_open", asset, foreground, observed)
        nodes=picker_nodes(device)
        opened = opened or foreground in PICKERS or bool(nodes)
        observed.update(n.get("resource-id", "").rsplit("/", 1)[-1] for n in nodes if n.get("resource-id"))
        def match(labels):
            return next((n for n in nodes if n.get("enabled") != "false" and
                         any(n.get(attr,'').strip().casefold() in labels for attr in ('text','content-desc'))),None)
        node=None
        if tapped:node=picker_confirmation(nodes)
        elif entered:
            # Our deterministic album contains exactly one Studio-managed file.
            node=match({asset['name'].casefold()})
            if node is None:
                node = _album_thumbnail(nodes, asset["album"])
            if node is not None:tapped=True
        else:
            node=match({asset['name'].casefold()})
            if node is not None:tapped=True
            else:
                node = match({asset['album'].casefold()})
                if node is not None:entered=True
                else:
                    node=match({'from this device','来自此设备','此设备上的内容','本机'})
                    if node is None:node=match(ALBUM_TAB_LABELS)
                    if node is not None:
                        label = (node.get("text"), node.get("content-desc"), node.get("resource-id"))
                        if label in navigated:
                            node = None
                        else:
                            navigated.add(label)
        if node is not None:
            device.adb('shell','input','tap',*center(node))
        elif not tapped and scrolls < 5:
            collection = next((n for n in nodes if n.get("scrollable") == "true"), None)
            bounds = _bounds(collection) if collection is not None else None
            if bounds:
                left, top, right, bottom = bounds
                x, height = (left + right) // 2, bottom - top
                if height > 100:
                    device.adb("shell", "input", "swipe", x, top + height * 4 // 5, x, top + height // 5, 450)
                    scrolls += 1
        time.sleep(.35)
    stage = "not_confirmed" if tapped else "asset_missing" if opened else "unsupported"
    if foreground in PICKERS:
        try:
            device.adb("shell", "input", "keyevent", "4")
        except ValueError:
            pass
    raise PickerError(stage, asset, foreground, sorted(observed)[:20])
