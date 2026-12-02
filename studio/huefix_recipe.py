"""Capture Huefix through verified controls, including its icon-only entry points."""
from pathlib import Path

from .models import Recipe


def capture_recipe(injection):
    photo = next(
        (resource["name"] for resource in injection.get("resources", [])
         if resource.get("delivery") == "gallery"
         and resource.get("kind") in {"illustration", "repo"}
         and Path(resource["name"]).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}),
        None,
    )
    if not photo:
        raise ValueError("Huefix 截图配方需要一张已准备的相册原图")
    editor = "lib/views/Hubian312jiHueFix.dart"
    return Recipe.model_validate({
        "summary": "从 Huefix 首页进入编辑器，用批次原图展示调色和滤镜。",
        "targets": [
            {"id": "home-recent", "title": "首页与最近记录", "ready": "Start Editing",
             "evidence": "lib/views/Huzhu156ruPage.dart"},
            {"id": "editor-empty", "title": "编辑页导入入口", "ready": ["Edit", "Add Image"],
             "evidence": editor, "steps": [{"kind": "tap", "label": "Start Editing"}]},
            {"id": "editor-adjust", "title": "照片调色参数", "ready": ["Brightness", "Contrast"],
             "evidence": editor, "steps": [{"kind": "tap", "label": "Open image import"},
                                         {"kind": "tap", "label": "Choose from Album"},
                                         {"kind": "pick_image", "label": photo}]},
            {"id": "film-filters", "title": "胶片滤镜库",
             "ready": ["Filters", "Tap to apply, long press to favorite"],
             "evidence": "lib/views/Hulv529jingHueFix.dart",
             "steps": [{"kind": "tap", "label": "Open film filters"}]},
        ],
    }).model_dump()
