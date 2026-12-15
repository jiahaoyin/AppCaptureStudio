"""Use the observed device state to recover a blocked capture route."""
from time import monotonic

from . import capture
from .models import Action


class LiveEvidence:
    def __init__(self, source, device, guard):
        self.source = source
        self.device = device
        self.guard = guard
        self.tools = [*source.tools, {"type": "function", "function": {
            "name": "inspect_capture_screen",
            "description": "检查当前批次应用的真实页面。可先收起键盘，或按参数滑动一次后读取最新控件。",
            "parameters": {"type": "object", "properties": {
                "action": {"type": "string", "enum": ["inspect", "hide_keyboard", "swipe_up", "swipe_down"]},
                "before": {"type": "array", "items": {"type": "string"}, "maxItems": 8},
            }},
        }}]

    def call(self, name, args):
        self.guard()
        if name != "inspect_capture_screen":
            return self.source.call(name, args)
        if not isinstance(args, dict):
            raise ValueError("设备操作参数无效")
        kind = args.get("action", "inspect")
        self.device.foreground()
        if kind != "inspect":
            before = args.get("before")
            if not isinstance(before, list) or not 1 <= len(before) <= 8 or not all(
                isinstance(label, str) and 0 < len(label) <= 120 for label in before
            ):
                raise ValueError("设备操作需要当前页标记")
            self.device.wait_page(before, timeout=4)
            if kind == "hide_keyboard":
                self.device.hide_keyboard()
            elif kind in {"swipe_up", "swipe_down"}:
                self.device.step(Action(kind="swipe", label=kind.removeprefix("swipe_")))
            else:
                raise ValueError("设备操作无效")
        self.device.foreground()
        labels = next(self.device.page_snapshots(monotonic() + 5), [])
        state, blockers = capture.screen_state(labels)
        return {"screen": state, "blockers": blockers, "labels": list(dict.fromkeys(labels))[:45],
                "keyboard_visible": self.device.keyboard_visible()}


def verify_visible_action(device, failure, target):
    """Narrow a scroll assertion when the next control is already observed."""
    action = getattr(failure, "action", None) or {}
    index = action.get("index")
    if not isinstance(index, int) or not 1 <= index < len(target.steps):
        return None
    step = target.steps[index - 1]
    following = target.steps[index]
    if step.kind != "swipe" or following.kind != "tap" or not following.expect:
        return None
    label = following.label
    if label not in failure.matched or not failure.missing or not following.before:
        return None
    if not set(failure.missing) <= set(following.before) or getattr(failure, "blocked_by", ()):
        return None
    if not step.before:
        return None
    verified = list(dict.fromkeys([step.before[0], *(marker for marker in following.before if marker not in failure.missing)]))
    if label not in verified:
        return None
    device.foreground()
    try:
        device.wait_page(verified, timeout=3)
    except capture.PageWaitError:
        return None
    return index - 1, verified
