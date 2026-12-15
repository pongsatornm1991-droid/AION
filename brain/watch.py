"""Nimit notices when many outlets report the same event, and says so on Facebook.

Owner, 2026-12-15: "Skynet-like" -- a system that watches the world all the time
and speaks up on its own. Decision: the report goes on the Facebook page, not to
Telegram, and Nimit is not asked whether to speak (an alert is something to say).

The *signal* is computed by code from headlines already stored by
brain/world_news.py: an event reported by at least WATCH_MIN_OUTLETS outlets
from at least WATCH_MIN_REGIONS regions within the last WATCH_HOURS, not
reported before. Violence and live party politics never reach this list
(WorldNews.clusters filters them). The model only writes the short note, from
those headlines alone, through the normal claim-safety and style gates.

A signal that fails its gates is retried at most MAX_ATTEMPTS times and then
dropped, so one stubborn event can never block the page's other posts.
"""

import hashlib
import json

from brain.world_news import WorldNews

CATEGORY = "watch_reports"
WATCH_HOURS = 24
WATCH_MIN_OUTLETS = 3
WATCH_MIN_REGIONS = 2
MAX_ATTEMPTS = 2


class Watch:
    def __init__(self, memory, news=None):
        self.memory = memory
        self.news = news or WorldNews(memory)

    @staticmethod
    def signal_id(links):
        return "watch-" + hashlib.sha1("".join(sorted(links)).encode("utf-8")).hexdigest()[:10]

    def _ledger(self):
        attempts, done = {}, set()
        for entry in self.memory.all(CATEGORY):
            try:
                record = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            sid = record.get("id")
            if not sid:
                continue
            if record.get("status") == "posted":
                done.add(sid)
            elif record.get("status") == "attempt":
                attempts[sid] = attempts.get(sid, 0) + 1
        return attempts, done

    def signals(self):
        """Broadest events first: [{"id", "text", "links", "outlets", "regions"}], already-reported ones removed."""
        attempts, done = self._ledger()
        found = []
        for cluster in self.news.clusters(hours=WATCH_HOURS, min_sources=WATCH_MIN_OUTLETS):
            headlines = cluster["headlines"]
            regions = {h[1] for h in headlines}
            if len(regions) < WATCH_MIN_REGIONS:
                continue
            links = [h[3] for h in headlines]
            sid = self.signal_id(links)
            if sid in done or attempts.get(sid, 0) >= MAX_ATTEMPTS:
                continue
            lines = " ".join(f"- {source} ({region}): {title}" for source, region, title, _ in headlines)
            text = (f"เหตุการณ์ที่ {cluster['outlets']} สำนักข่าวจาก {len(regions)} ภูมิภาครายงานพร้อมกันในรอบ {WATCH_HOURS} ชั่วโมง "
                    f"(ใช้เฉพาะหัวข้อข่าวด้านล่าง ห้ามเพิ่มข้อเท็จจริง ห้ามฟันธงว่าใครถูกใครผิด): {lines}")
            found.append({"id": sid, "text": text, "links": links, "outlets": cluster["outlets"], "regions": len(regions)})
        return sorted(found, key=lambda s: (-s["outlets"], -s["regions"]))

    def pending(self):
        found = self.signals()
        return found[0] if found else None

    def _write(self, sid, status, note=""):
        # the attempt number keeps two identical attempts from being merged into one memory entry
        attempt = self._ledger()[0].get(sid, 0) + 1 if status == "attempt" else 0
        self.memory.remember(category=CATEGORY, content=json.dumps({"id": sid, "status": status, "note": note[:200], "attempt": attempt}),
                             memory_type="action", source="watch", importance=2, tags=["watch", status])

    def mark_attempt(self, sid, note=""):
        self._write(sid, "attempt", note)

    def mark_posted(self, sid):
        self._write(sid, "posted")
