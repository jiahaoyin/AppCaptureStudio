import re
from typing import Annotated, Literal, get_args
from pydantic import BaseModel, Field, field_validator, model_validator


PageMarker = Annotated[str, Field(max_length=180)]
PageMarkers = Annotated[list[PageMarker], Field(min_length=1, max_length=8)]
FlutterVersion = Literal["3.29.3", "3.44.8"]
FLUTTER_VERSIONS = get_args(FlutterVersion)
DEFAULT_FLUTTER_VERSION = "3.29.3"
FEEDBACK_PAGE = re.compile(r"\b(?:feedback|contact support)\b|意见反馈|用户反馈|问题反馈|反馈意见|提交反馈|联系我们|^反馈$", re.I)
REPORT_ACTION = re.compile(
    r"\breport (?:this )?(?:content|post|comment|user|image|photo|item|abuse)\b"
    r"|\b(?:submit|send) (?:a )?report\b|举报(?:内容|帖子|评论|用户|原因)|提交举报|^举报$",
    re.I,
)
ACTION_MENU_TARGET = re.compile(
    r"^(?:more (?:actions|options)|context menu|overflow menu|confirmation dialog)$"
    r"|(?:更多操作|更多选项|卡片操作|列表项操作)菜单|^(?:更多操作|更多选项|确认弹窗)$",
    re.I,
)


def marker_list(value):
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return value


def feedback_target(target_id="", title="", evidence="", ready=()):
    labels = (ready,) if isinstance(ready, str) else (ready or ())
    return any(ACTION_MENU_TARGET.search(text.replace("-", " ").strip()) for text in (target_id, title)) or any(
        FEEDBACK_PAGE.search(text.replace("_", " ")) or REPORT_ACTION.search(re.sub(r"[_-]", " ", text).strip())
        for text in (target_id, title, evidence, *labels)
    )


class Action(BaseModel):
    kind: Literal["tap","tap_if_present","back","fill","pick_image","swipe","hide_keyboard"]
    label: str = Field(default="",max_length=180)
    value: str = Field(default="",max_length=120,pattern="^[A-Za-z0-9 .,/-]*$")
    before: PageMarkers | None = None
    expect: PageMarkers | None = None
    retry_on: PageMarkers | None = None
    skip_if: PageMarkers | None = None
    match_index: int | None = Field(default=None, ge=1, le=20)
    within: str | None = Field(default=None, max_length=180)
    anchor: str | None = Field(default=None, min_length=1, max_length=180)
    source_ref: str | None = Field(default=None, max_length=450, pattern=r"^source:lib/[^:]+\.dart:[1-9]\d*:[1-9]\d*$")
    stable_ref: str | None = Field(default=None, max_length=110, pattern=r"^(?:key|semantics):[A-Za-z0-9_.:/-]+$")
    reveal: Literal["up","down","left","right"] | None = None

    @field_validator("before", "expect", "retry_on", "skip_if", mode="before")
    @classmethod
    def normalize_markers(cls, value):
        if value == []:
            return None
        return marker_list(value)

    @model_validator(mode="after")
    def validate_label(self):
        if self.kind not in {"back", "hide_keyboard"} and not self.label.strip():
            locator = self.stable_ref or self.source_ref
            if self.kind not in {"tap", "tap_if_present"} or not locator:
                raise ValueError("点击步骤需要可见控件文字")
            self.label = locator if len(locator) <= 180 else locator.rsplit("/", 1)[-1][:180]
        if self.kind == "fill" and not self.value:
            raise ValueError("填写步骤需要演示文字")
        if self.kind == "swipe" and self.label not in {"up", "down", "left", "right", "lower-left", "lower-right"}:
            raise ValueError("滑动方向无效")
        return self


class Target(BaseModel):
    id: str = Field(pattern="^[a-z][a-z0-9-]{0,39}$")
    title: str = Field(min_length=1,max_length=80)
    evidence: str = Field(default="", max_length=500)
    ready: PageMarker | PageMarkers = ""
    ready_excludes: list[PageMarker] = Field(default_factory=list, max_length=8)
    demo_ready: list[PageMarker] = Field(default_factory=list, max_length=8)
    skip_steps_if_ready: bool = False
    steps: list[Action] = Field(default_factory=list, max_length=200)

    @field_validator("ready_excludes", "demo_ready", mode="before")
    @classmethod
    def normalize_excludes(cls, value):
        return [] if value is None else marker_list(value)

    @field_validator("ready")
    @classmethod
    def normalize_ready(cls, value):
        if isinstance(value, str):
            return value.strip()
        unique = {}
        for marker in value:
            label = marker.strip()
            if not label:
                raise ValueError("就绪标记不能为空")
            unique.setdefault(label.casefold(), label)
        return list(unique.values())

    @property
    def ready_labels(self):
        if isinstance(self.ready, list):
            return tuple(self.ready)
        return (self.ready.strip(),) if self.ready.strip() else ()

    @property
    def ready_description(self):
        return "、".join(f"「{label}」" for label in self.ready_labels)


class Recipe(BaseModel):
    summary: str = Field(default="", max_length=4000)
    entry_ready: PageMarkers | None = None
    entry_excludes: list[PageMarker] = Field(default_factory=list, max_length=8)
    startup_patch: Literal["entry_wrapper", "splash_route", "post_frame_gate"] | None = None
    startup_steps: list[Action] = Field(default_factory=list, max_length=200)
    setup_ready: PageMarkers | None = None
    setup: list[Action] = Field(default_factory=list,max_length=200)
    targets: list[Target] = Field(min_length=4, max_length=8)

    @field_validator("entry_ready", "entry_excludes", "setup_ready", mode="before")
    @classmethod
    def normalize_entry_markers(cls, value, info):
        if value is None and info.field_name == "entry_excludes":
            return []
        return marker_list(value)

    @model_validator(mode="after")
    def unique_targets(self):
        if len({target.id for target in self.targets}) != len(self.targets):
            raise ValueError("截图目标标识必须唯一，以便保存截图和断点续跑")
        return self


class ManualRecipe(Recipe):
    targets: list[Target] = Field(min_length=4, max_length=5)


class Project(BaseModel):
    name: str = Field(min_length=1,max_length=100)
    mode: Literal["source","apk"]
    source: str = Field(min_length=1)
    sdk: str = ""
    adapter: str = ""
    document: str = ""
    demo: str = ""
    recipe: ManualRecipe


class ScreenshotReview(BaseModel):
    decision: Literal["reject", "retake", "revise"]
    expected_event: int | None
    note: str = Field(default="", max_length=2000)
    recipe: ManualRecipe | None = None


class Batch(BaseModel):
    projects: list[str] = Field(min_length=1,max_length=200)
    serial: str = ""
    serials: list[Annotated[str, Field(min_length=1, max_length=256)]] = Field(default_factory=list, max_length=64)
    rebuild: bool = False
    flutter_version: FlutterVersion = DEFAULT_FLUTTER_VERSION
    whitepack_batch: str = Field(default="",max_length=80)
    whitepack_batch_id: str = Field(default="", max_length=200)
