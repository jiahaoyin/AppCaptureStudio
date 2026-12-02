"""Capture navigation for the Pawpal demo initialized by the screenshot build."""

from .models import Recipe


def capture_recipe():
    return Recipe.model_validate({
        "summary": "使用内存中的 Luna 演示伙伴和今日散步记录，依次采集照料概览、照料项目、足迹和伙伴成长。",
        "setup": [],
        "targets": [
            {
                "id": "den-today",
                "title": "今日照料概览",
                "evidence": "lib/pages/den_page.dart",
                "ready": ["Luna", "Today", "All"],
                "steps": [],
            },
            {
                "id": "care-rituals",
                "title": "日常照料项目",
                "evidence": "lib/pages/ritual_page.dart",
                "ready": ["Add", "Meals", "Feed"],
                "steps": [{"kind": "tap", "label": "Care"}],
            },
            {
                "id": "trail-week",
                "title": "今日照料足迹",
                "evidence": "lib/pages/trail_page.dart",
                "ready": ["Trail", "Today", "Walk"],
                "steps": [{"kind": "tap", "label": "Trail"}],
            },
            {
                "id": "companion-progress",
                "title": "伙伴成长与宝藏",
                "evidence": "lib/pages/companion_page.dart",
                "ready": ["Points", "Hearts", "Best"],
                "steps": [{"kind": "tap", "label": "PawPal"}],
            },
        ],
    }).model_dump()
