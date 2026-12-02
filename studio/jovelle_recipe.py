"""Capture Jovelle through its local browsing and chat preview flow."""
from .models import Recipe


def capture_recipe():
    return Recipe.model_validate({
        "summary": "采集角色画廊、角色详情、文字聊天、会话归档和个人资料。保留设备上的会话和资料。",
        "targets": [
            {
                "id": "companion-gallery",
                "title": "角色画廊",
                "ready": ["Jovelle", "Mara Quinn", "Details"],
                "evidence": "lib/jovdriftanecove/jovpanelgalleryrift.dart",
            },
            {
                "id": "companion-detail",
                "title": "陪伴角色详情",
                "ready": ["Mara Quinn", "Commute Debrief Stylist", "Start Chat"],
                "evidence": "lib/jovdriftanecove/jovpanelcastexpanse.dart",
                "steps": [{"kind": "tap", "label": "Details"}],
            },
            {
                "id": "one-to-one-chat",
                "title": "一对一文字聊天",
                "ready": ["Mara Quinn", "Say something..."],
                "evidence": "lib/jovmurmurivoroom/jovpanelwavechamber.dart",
                "steps": [{"kind": "tap", "label": "Start Chat"}],
            },
            {
                "id": "conversation-archive",
                "title": "会话归档",
                "ready": "Conversations",
                "evidence": "lib/jovledgeroselane/jovpanelarchivecove.dart",
                "steps": [{"kind": "back"}, {"kind": "back"}, {"kind": "tap", "label": "Chats"}],
            },
            {
                "id": "profile-hub",
                "title": "个人资料与收藏入口",
                "ready": ["Saved Roles", "Feedback"],
                "evidence": "lib/jovnestenariseat/jovpanelnestseat.dart",
                "steps": [{"kind": "tap", "label": "Me"}],
            },
        ],
    }).model_dump()
