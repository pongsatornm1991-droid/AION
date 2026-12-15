"""The owner's one switch for where AION is allowed to publish.

Owner, 2026-12-15: one clip a day at 18:00, the same clip on YouTube,
Instagram and Facebook, made by Claude (brain/claude_clips.py); AION's own
OpenAI image pipeline stays off. This module is the single factual source for
which platforms may publish and whether that pipeline may run. Every publisher, producer and health check asks it
instead of carrying its own copy of the rule, so flipping a platform back on
is one edit to core/publishing_mode.json.

Read-only: it grants nothing by itself. A missing or unreadable file falls
back to the owner's current choice (the Claude clip lane on all three
platforms, the automatic video pipeline off), never to "everything on".
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DEFAULTS = {
    "mode": "claude-daily-clip",
    "platforms": {"facebook": True, "instagram": True, "youtube": True},
    "video_production": False,
    "claude_clips": True,
    "hold_first_clips": 1,
    "facebook": {"posts_per_day": 1, "min_gap_hours": 0},
}

# Tool names that publish to a platform; used to refuse them at the lifecycle.
PLATFORM_TOOLS = {
    "instagram": {"post_to_instagram", "post_reel_to_instagram", "reply_to_instagram_comment"},
    "youtube": {"reply_to_youtube_comment"},
}

# CLI commands that publish, or produce something only a publisher consumes.
PLATFORM_COMMANDS = {
    "instagram": {
        "run-instagram-draft", "run-instagram-publish", "run-reel-draft",
        "run-reel-publish", "run-reel-crosspost", "check-instagram-comments",
        "run-instagram-feedback",
    },
    "youtube": {
        "run-youtube-publish", "run-youtube-creator-publish",
        "release-private-youtube-creator", "prepare-youtube-creator",
        "reconcile-youtube-creator", "quality-youtube-creator", "publish-video",
        "check-youtube-comments",
    },
}


class PublishingMode:
    def __init__(self, root=None):
        self.root = Path(root or ROOT)

    def load(self):
        value = {
            "mode": DEFAULTS["mode"],
            "platforms": dict(DEFAULTS["platforms"]),
            "video_production": DEFAULTS["video_production"],
            "claude_clips": DEFAULTS["claude_clips"],
            "hold_first_clips": DEFAULTS["hold_first_clips"],
            "facebook": dict(DEFAULTS["facebook"]),
        }
        try:
            supplied = json.loads((self.root / "core" / "publishing_mode.json").read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return value
        if not isinstance(supplied, dict):
            return value
        if isinstance(supplied.get("mode"), str):
            value["mode"] = supplied["mode"]
        if isinstance(supplied.get("hold_first_clips"), int) and not isinstance(supplied["hold_first_clips"], bool):
            value["hold_first_clips"] = max(0, supplied["hold_first_clips"])
        for flag in ("video_production", "claude_clips"):
            if isinstance(supplied.get(flag), bool):
                value[flag] = supplied[flag]
        for section in ("platforms", "facebook"):
            if isinstance(supplied.get(section), dict):
                value[section].update(supplied[section])
        return value

    def platform_enabled(self, platform):
        return bool(self.load()["platforms"].get(str(platform or "").lower(), False))

    def video_production_enabled(self):
        """The automatic image-and-motion pipeline (not the Claude clip lane)."""
        return bool(self.load()["video_production"])

    def hold_first_clips(self):
        """How many clips must a human approve before the lane runs unattended."""
        return int(self.load()["hold_first_clips"])

    def claude_clips_enabled(self):
        return bool(self.load()["claude_clips"])

    def facebook_cadence(self):
        """(posts per Bangkok day, minimum hours between posts), never below 1 / 0."""
        settings = self.load()["facebook"]
        try:
            per_day = max(1, int(settings.get("posts_per_day", DEFAULTS["facebook"]["posts_per_day"])))
        except (TypeError, ValueError):
            per_day = DEFAULTS["facebook"]["posts_per_day"]
        try:
            gap = max(0.0, float(settings.get("min_gap_hours", DEFAULTS["facebook"]["min_gap_hours"])))
        except (TypeError, ValueError):
            gap = DEFAULTS["facebook"]["min_gap_hours"]
        return per_day, gap

    def blocked_platform_for_tool(self, tool_name):
        """The disabled platform a tool publishes to, or None when it may run."""
        for platform, tools in PLATFORM_TOOLS.items():
            if tool_name in tools and not self.platform_enabled(platform):
                return platform
        return None

    def blocked_platform_for_command(self, command):
        for platform, commands in PLATFORM_COMMANDS.items():
            if command in commands and not self.platform_enabled(platform):
                return platform
        return None
