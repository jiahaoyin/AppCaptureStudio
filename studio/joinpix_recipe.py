"""Navigate JoinPix from its prepared Debug entry through the actual collage flow."""
from pathlib import Path

from .models import Recipe


def capture_recipe(injection):
    photos = [
        resource["name"] for resource in injection.get("resources", [])
        if resource.get("delivery") == "gallery"
        and resource.get("kind") in {"illustration", "repo"}
        and Path(resource["name"]).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    ][:3]
    if len(photos) < 2:
        raise ValueError("JoinPix 至少需要两张经过校验的相册原图才能创建拼贴")

    selection = []
    for index, photo in enumerate(photos):
        if index == 0:
            selection.append({"kind": "tap", "label": "Gallery"})
        else:
            selection.extend([
                {"kind": "tap", "label": "Tap to Select"},
                {"kind": "tap", "label": "Choose from Gallery"},
            ])
        selection.append({"kind": "pick_image", "label": photo})
    screens = "lib/presentation/screens/"
    editor = screens + "Jobian316jiJoinPix.dart"
    return Recipe.model_validate({
        "summary": "从首页打开系统相册，导入本批原图后采集选图、拼贴编辑、全局样式和渲染预览。",
        "setup": [{"kind": "tap_if_present", "label": "Got it"}],
        "targets": [
            {"id": "home", "title": "首页功能入口", "ready": ["Select photos", "My Works"],
             "evidence": screens + "Joshou427yeJoinPix.dart"},
            {"id": "photo-selection", "title": "多图导入与选图",
             "ready": [f"Select Images ({len(photos)}/9)", "Done"],
             "evidence": screens + "Jotupi138anxuanzeJoinPix.dart", "steps": selection},
            {"id": "collage-editor", "title": "拼贴布局与画布", "ready": ["Edit Collage", "Layout", "Style"],
             "evidence": editor, "steps": [{"kind": "tap", "label": "Done"}]},
            {"id": "style-panel", "title": "拼贴全局样式",
             "ready": ["Edit Collage", "Global Style"], "evidence": editor,
             "steps": [{"kind": "tap", "label": "Style"}]},
            {"id": "collage-preview", "title": "拼贴成品预览", "ready": ["Preview", "Save to Album"],
             "ready_excludes": ["Rendering..."], "evidence": screens + "Joyula789nchukouJoinPix.dart",
             "steps": [{"kind": "tap", "label": "Preview"}]},
        ],
    }).model_dump()
