"""AION's low-risk self-evolution: which kinds of story it tells more often.

Owner, 2026-12-15 (option "b"): AION may change, on its own, the parts of
itself that cannot hurt anyone -- here, how often it tells each *kind* of story
(a question it is chasing, something it learned, a belief it holds, a change it
made to itself). Anything that touches source code, secrets, spending limits,
safety policy or what gets posted where stays a proposal a human approves
(brain/evolution.py already works that way).

The loop: published clips -> real viewer numbers -> per-kind score -> bounded
change of that kind's weight -> the next brief is drawn with the new weights.
Every change is written to memory as a lesson with its before/after values, so
it can be audited and undone. Nothing here can touch a key outside
ALLOWED_KEYS, and with too little data it changes nothing.
"""

import json
import re
from datetime import datetime, timezone

KINDS = ("question", "learned", "belief", "self-improvement", "world")
# The only knobs this module may ever change. Adding a key here is a code
# change, which is exactly the point.
ALLOWED_KEYS = ("kind_weights",)

MIN_WEIGHT = 0.3
MAX_WEIGHT = 3.0
STEP = 0.25            # largest relative change per review
MIN_CLIPS = 4          # published clips needed before anything changes
MIN_KINDS = 2          # ... spread over at least this many kinds
MIN_AGE_HOURS = 24.0   # a clip younger than this has not had its audience yet


def youtube_video_id(url):
    match = re.search(r"[?&]v=([\w-]{6,})", str(url or ""))
    return match.group(1) if match else None


def engagement_score(stats, age_hours):
    """Views plus weighted reactions per day of exposure (floored at one day)."""
    views = float(stats.get("views") or 0)
    likes = float(stats.get("likes") or 0)
    comments = float(stats.get("comments") or 0)
    return (views + 5 * likes + 10 * comments) / max(24.0, age_hours) * 24.0


class ContentEvolution:
    CATEGORY = "content_preferences"
    LESSON_CATEGORY = "lessons"

    def __init__(self, memory):
        self.memory = memory

    def _latest(self):
        for entry in reversed(self.memory.all(self.CATEGORY)):
            try:
                value = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict) and isinstance(value.get("kind_weights"), dict):
                return value
        return {}

    def weights(self):
        saved = self._latest().get("kind_weights") or {}
        result = {}
        for kind in KINDS:
            try:
                result[kind] = min(MAX_WEIGHT, max(MIN_WEIGHT, float(saved.get(kind, 1.0))))
            except (TypeError, ValueError):
                result[kind] = 1.0
        return result

    def evolve(self, outcomes):
        """outcomes: [{"kind", "score"}]. Returns a report; changes weights only on enough data."""
        usable = [o for o in outcomes if o.get("kind") in KINDS and isinstance(o.get("score"), (int, float))]
        kinds_seen = {o["kind"] for o in usable}
        before = self.weights()
        if len(usable) < MIN_CLIPS or len(kinds_seen) < MIN_KINDS:
            return {"stage": "insufficient-data", "clips": len(usable), "kinds": sorted(kinds_seen), "weights": before}

        overall = sum(o["score"] for o in usable) / len(usable)
        if overall <= 0:
            return {"stage": "no-signal", "clips": len(usable), "weights": before}
        after = dict(before)
        for kind in kinds_seen:
            mean = sum(o["score"] for o in usable if o["kind"] == kind) / sum(1 for o in usable if o["kind"] == kind)
            # relative to the channel's own average, so the whole channel growing is not a "win" for one kind
            change = max(-STEP, min(STEP, (mean / overall - 1.0) * STEP))
            after[kind] = round(min(MAX_WEIGHT, max(MIN_WEIGHT, before[kind] * (1.0 + change))), 3)

        record = {"kind_weights": after, "previous": before, "clips": len(usable),
                  "at": datetime.now(timezone.utc).isoformat()}
        if set(record) - {"previous", "clips", "at"} - set(ALLOWED_KEYS):
            raise ValueError("content evolution may only change " + ", ".join(ALLOWED_KEYS))
        self.memory.remember(
            category=self.CATEGORY, content=json.dumps(record, ensure_ascii=False),
            memory_type="decision", source="content-evolution", importance=3,
            tags=["evolution", "low-risk", "content-weights"],
        )
        changed = {k: (before[k], after[k]) for k in KINDS if before[k] != after[k]}
        self.memory.remember(
            category=self.LESSON_CATEGORY,
            content=(
                "Adjusted how often each kind of story is told, from viewer numbers of "
                f"{len(usable)} published clips: " + ", ".join(f"{k} {a}->{b}" for k, (a, b) in changed.items())
            ),
            memory_type="lesson", source="content-evolution", importance=3,
        )
        return {"stage": "evolved", "clips": len(usable), "weights": after, "changed": changed}
