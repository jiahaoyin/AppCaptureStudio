"""Frameit navigation verified against the committed capture-build sources."""
from pathlib import Path

from .models import Recipe


def capture_recipe(injection):
    photo = next(
        (
            resource["name"]
            for resource in injection.get("resources", [])
            if resource.get("kind") in {"illustration", "repo"}
            and resource.get("delivery") == "gallery"
            and Path(resource["name"]).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
        ),
        None,
    )
    if photo is None:
        raise ValueError("Frameit 截图配方需要一张已准备的相册原图")

    return Recipe.model_validate({
        "summary": "采集 Frameit 首页、作品画廊、装裱调整和处理后的成品预览。相册从首页打开系统选图器。",
        "targets": [
            {
                "id": "home-import",
                "title": "首页导入入口",
                "evidence": "lib/fra1234ye/frazhu5678ye.dart",
                "ready": ["Camera Capture", "Album Selection"],
            },
            {
                "id": "works-gallery",
                "title": "我的作品画廊",
                "evidence": "lib/fra1234ye/fralang1234ye.dart",
                "ready": ["My Works", "Delete"],
                "steps": [{"kind": "tap", "label": "My Works"}],
            },
            {
                "id": "preview-adjust",
                "title": "装裱预览与调整",
                "evidence": "lib/fra1234ye/frayu1234ye.dart",
                "ready": ["Preview & Adjust", "Border", "Apply Style"],
                "steps": [
                    {"kind": "back"},
                    {"kind": "tap", "label": "Album Selection"},
                    {"kind": "pick_image", "label": photo},
                ],
            },
            {
                "id": "final-preview",
                "title": "装裱成品预览",
                "evidence": "lib/fra1234ye/frazui5678ye.dart",
                "ready": ["Final Preview", "Save to Album"],
                "ready_excludes": ["Processing images...", "No images processed"],
                "steps": [
                    {"kind": "tap", "label": "Apply Style"},
                    {"kind": "fill", "label": "Enter image title", "value": "Frame Study"},
                    {"kind": "tap", "label": "Done"},
                ],
            },
        ],
    }).model_dump()
