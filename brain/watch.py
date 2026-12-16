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
ANALYSES_PER_DAY = 5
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

    def scorecards(self):
        """A forecast Nimit has now been scored on (yes/no, never 'unknown') and has not yet reported: it owns up to its own record."""
        attempts, done = self._ledger()
        try:
            from brain.predictions import Predictions
            predictions = Predictions(self.memory, provider=None, news=self.news)
            made, resolved = predictions.ledger()
            stats = predictions.stats()
        except Exception:
            return []
        found = []
        for pid, result in sorted(resolved.items(), key=lambda kv: kv[1].get("resolved_on", ""), reverse=True):
            sid = f"scorecard-{pid}"
            if result.get("outcome") not in {"yes", "no"} or pid not in made or sid in done or attempts.get(sid, 0) >= MAX_ATTEMPTS:
                continue
            p = made[pid]
            happened = result["outcome"] == "yes"
            prob = round(p["probability"] * 100)
            right = (p["probability"] >= 0.5) == happened
            record = ""
            if stats.get("scored"):
                record = (f" สถิติรวมของนิมิตตอนนี้: ตัดสินได้ {stats['scored']} เรื่อง ทายถูกทาง {stats['hits']} เรื่อง คะแนน Brier {stats['brier']} "
                          "(0 คือแม่นสุด 0.25 คือเท่ากับเดา 50% ทุกครั้ง)")
            text = (f"นิมิตเคยทำนายไว้เมื่อ {p['made_on']} ว่า “{p['claim']}” ให้ความน่าจะเป็น {prob}% เพราะ {p.get('why') or 'ไม่ได้ระบุเหตุผล'} "
                    f"ผลคือ{'เกิดขึ้นจริง' if happened else 'ไม่เกิดขึ้น'} ดังนั้นการทายครั้งนี้{'ถูกทาง' if right else 'พลาด'}.{record} "
                    "(ผู้ตัดสินคือนิมิตเองจากหัวข้อข่าว จึงอาจเอนเอียง)")
            found.append({"id": sid, "kind": "scorecard", "text": text, "links": [], "outlets": 0, "regions": 0,
                          "surprise": round(abs(p["probability"] - (1.0 if happened else 0.0)), 2)})
        return found[:1]

    def fan_moments(self):
        """Nimit supports Manchester United (core/persona.json): the match that has just finished is posted first, once."""
        try:
            from brain import persona
            from brain.world_signals import WorldSignals
            if not persona.supports():
                return []
            attempts, done = self._ledger()
            found = []
            for record in WorldSignals(self.memory).rich(max_age_days=2):
                extra = record.get("extra") or {}
                if record.get("domain") != "football" or not extra.get("fresh"):
                    continue
                sid = f"fan-{extra['kickoff'][:10]}"
                if sid in done or attempts.get(sid, 0) >= MAX_ATTEMPTS:
                    continue
                venue = "ที่โอลด์ แทรฟฟอร์ด" if extra["home"] else "เยือน"
                text = (f"แมนเชสเตอร์ ยูไนเต็ดเพิ่งเล่นจบ ({extra['kickoff'][:10]}): {extra['result']} {extra['opp']} {venue} สกอร์ {extra['gf']}-{extra['ga']} "
                        f"ฟอร์ม 5 นัดล่าสุด {extra['form']}. ข้อมูลทั้งหมด: {record['text']}")
                found.append({"id": sid, "kind": "fan", "text": text, "links": [], "outlets": 0, "regions": 0})
            return found
        except Exception:
            return []

    def pending(self):
        fan = self.fan_moments()
        if fan:
            return fan[0]
        cards = self.scorecards()
        if cards:
            return cards[0]
        found = self.signals()
        if found:
            return found[0]
        found = self.analyses()
        return found[0] if found else None

    def analyses(self):
        """Today's workspace spotlight as an analysis post, unless it was already posted or tried twice: [candidate]."""
        attempts, done = self._ledger()
        try:
            from brain.workspace import Workspace
            workspace = Workspace(self.memory)
            record = workspace.current()
        except Exception:
            return []
        if not record or record.get("date") != workspace.today().isoformat():
            return []
        # the winner first, then the runners-up of the same day (several posts a day are allowed; each is told once)
        found = []
        for rank, item in enumerate([record["spotlight"]] + list(record.get("also_considered") or [])[:ANALYSES_PER_DAY - 1]):
            sid = f"analysis-{item['id']}"
            if not item.get("text") or sid in done or attempts.get(sid, 0) >= MAX_ATTEMPTS:
                continue
            label = "เรื่องที่ชนะความสนใจของนิมิตวันนี้" if rank == 0 else "อีกเรื่องที่นิมิตสนใจวันนี้"
            found.append({"id": sid, "kind": "analysis", "text": f"{label} ({item['why']}): {item['text']}", "links": [], "outlets": 0, "regions": 0})
        return found

    def _write(self, sid, status, note=""):
        # the attempt number keeps two identical attempts from being merged into one memory entry
        attempt = self._ledger()[0].get(sid, 0) + 1 if status == "attempt" else 0
        self.memory.remember(category=CATEGORY, content=json.dumps({"id": sid, "status": status, "note": note[:200], "attempt": attempt}),
                             memory_type="action", source="watch", importance=2, tags=["watch", status])

    def mark_attempt(self, sid, note=""):
        self._write(sid, "attempt", note)

    def mark_posted(self, sid):
        self._write(sid, "posted")
