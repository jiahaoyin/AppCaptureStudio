import re
from typing import Annotated, Literal
from pydantic import BaseModel, Field, field_validator, model_validator


PageMarker = Annotated[str, Field(max_length=180)]
PageMarkers = Annotated[list[PageMarker], Field(min_length=1, max_length=8)]
FEEDBACK_PAGE = re.compile(r"\b(?:feedback|contact support)\b|意见反馈|用户反馈|问题反馈|反馈意见|提交反馈|联系我们|^反馈$", re.I)


def feedback_target(target_id="", title="", evidence="", ready=()):
    labels = (ready,) if isinstance(ready, str) else ready
    return any(FEEDBACK_PAGE.search(text.replace("_", " ")) for text in (target_id, title, evidence, *labels))


class Action(BaseModel):
    kind: Literal["tap","tap_if_present","back","fill","pick_image","swipe","hide_keyboard"]
    label: str = Field(default="",max_length=180)
    value: str = Field(default="",max_length=120,pattern="^[A-Za-z0-9 .,/-]*$")

    @model_validator(mode="after")
    def validate_label(self):
        if self.kind not in {"back", "hide_keyboard"} and not self.label.strip():
            raise ValueError("点击步骤需要可见控件文字")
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
    steps: list[Action] = Field(default_factory=list, max_length=15)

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
    setup: list[Action] = Field(default_factory=list,max_length=15)
    targets: list[Target] = Field(min_length=4,max_length=5)

    @model_validator(mode="after")
    def unique_targets(self):
        for prop in ("id","title"):
            if len({getattr(t,prop).strip().casefold() for t in self.targets}) != len(self.targets):
                raise ValueError("目标标识与功能标题必须各自唯一")
        return self


class Project(BaseModel):
    name: str = Field(min_length=1,max_length=100)
    mode: Literal["source","apk"]
    source: str = Field(min_length=1)
    sdk: str = ""
    adapter: str = ""
    document: str = ""
    demo: str = ""
    recipe: Recipe


class Batch(BaseModel):
    projects: list[str] = Field(min_length=1,max_length=200)
    serial: str = ""
    rebuild: bool = False
    whitepack_batch: str = Field(default="",max_length=80)
