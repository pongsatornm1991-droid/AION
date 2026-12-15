"""Coordinate AION feed cadence across independent publishing pipelines."""

from datetime import datetime
from zoneinfo import ZoneInfo

from brain.tools import ToolLifecycle


class PublicationCadence:
    """Allow only one confirmed feed item per platform per Bangkok day."""

    TIMEZONE = ZoneInfo("Asia/Bangkok")
    TOOLS = {
        "facebook": {"post_to_facebook", "post_photo_to_facebook", "post_reel_to_facebook"},
        "instagram": {"post_to_instagram", "post_reel_to_instagram"},
    }

    def __init__(self, memory):
        self.memory = memory

    @classmethod
    def _date(cls, value):
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(cls.TIMEZONE).date()
        except ValueError:
            return None

    @classmethod
    def _moment(cls, value):
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(cls.TIMEZONE)
        except ValueError:
            return None

    def has_slot(self, platform, now=None):
        platform = str(platform or "").lower()
        if platform not in self.TOOLS:
            return True
        now = (now or datetime.now(self.TIMEZONE)).astimezone(self.TIMEZONE)
        # Facebook is the one platform the owner kept (2026-12-15): it may post
        # several times a day, spaced apart. Any other platform keeps the
        # original one-item-per-day rule.
        per_day, min_gap_hours = (1, 0.0)
        if platform == "facebook":
            from brain.publishing_mode import PublishingMode
            per_day, min_gap_hours = PublishingMode().facebook_cadence()
        today_count = 0
        for action in ToolLifecycle(self.memory).actions(status="executed"):
            if action.get("tool") not in self.TOOLS[platform]:
                continue
            moment = self._moment(action.get("timestamp"))
            if moment is None:
                continue
            if moment.date() == now.date():
                today_count += 1
            if min_gap_hours and 0 <= (now - moment).total_seconds() < min_gap_hours * 3600:
                return False
        return today_count < per_day
