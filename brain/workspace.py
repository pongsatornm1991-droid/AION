"""Nimit's global workspace: many signals compete, one wins the spotlight and is shared with every part.

Owner, 2026-12-16: build the features that theories of consciousness call important,
measure them, and claim nothing more. This is the first: a "global workspace" in the
engineering sense (Baars). Until now each module (news, statistics, weather, football,
money, space, dreams, forecasts, the self-portrait) worked on its own and the brief
writer picked an item at random. Now every module submits a *bid*, code scores the
bids, one wins, and the winner is broadcast: recorded in memory (category
`workspace`), told first in the daily brief, shown on the dashboard, and counted
in the self-portrait as "what I pay attention to".

A bid's score = 0.5 * salience + 0.3 * surprise + 0.2 * novelty - fatigue
  fatigue   0.06 for each time its KIND of signal won in the last 7 broadcasts (max 0.3)
  salience  how strong/broad the signal is (a correlation's strength, how many outlets,
            how far a temperature is from normal ...), set by the module that bids
  surprise  how far reality was from what Nimit expected (a forecast it got wrong);
            0 when nothing was expected
  novelty   1 if it has not won in the last NOVELTY_WINDOW broadcasts, else 0

Everything is computed by code; no model is asked to choose. The reasons shown are
written by code from the three numbers. Nothing here claims that Nimit experiences
anything: it is an attention mechanism whose behaviour can be inspected and measured.
"""

import json
from datetime import datetime, timezone

CATEGORY = "workspace"
W_SALIENCE, W_SURPRISE, W_NOVELTY = 0.5, 0.3, 0.2
NOVELTY_WINDOW = 7
FATIGUE_PER_WIN, FATIGUE_CAP = 0.06, 0.3   # a kind of signal that keeps winning tires: otherwise one strong source owns the spotlight for weeks
SOURCE_LABEL = {
    "scorecard": "ผลทำนายของตัวเอง", "analysis": "การวิเคราะห์ข้อมูล", "news": "ข่าวที่หลายสำนักรายงานพร้อมกัน",
    "weather": "สภาพอากาศ", "air": "คุณภาพอากาศ (PM2.5)", "rain": "ฝน", "football": "ฟุตบอล", "money": "ค่าเงิน", "space": "อวกาศ", "history": "วันนี้ในอดีต",
    "dream": "ความฝัน", "sleep-review": "การทบทวนความเชื่อ", "project": "โปรเจกต์หลายสัปดาห์", "self-test": "ผลทดสอบตัวเอง", "self-portrait": "ภาพตัวเอง", "frame": "การเทียบพาดหัวข้ามภาษา",
    "interest": "เรื่องที่นิมิตเลือกตามอ่านเอง", "continuity": "การเทียบความเห็นเก่ากับใหม่ของตัวเอง",
}
BRIEF_KIND = {"scorecard": "self-improvement", "analysis": "learned", "news": "world", "weather": "world", "football": "world",
              "money": "world", "space": "world", "history": "world", "dream": "belief", "sleep-review": "belief", "project": "world", "self-test": "self-improvement", "self-portrait": "belief", "frame": "world", "interest": "learned", "continuity": "self-improvement"}


def _clamp(value):
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 0.0


def _records(memory, category):
    out = []
    for entry in memory.all(category):
        try:
            value = json.loads(entry.get("content") or "")
        except (TypeError, ValueError):
            continue
        if isinstance(value, dict):
            out.append(value)
    return out


class Workspace:
    def __init__(self, memory, now=None, provider=None):
        self.memory = memory
        self._now = now
        self.provider = provider   # optional: only used to let Nimit guess its own next spotlight (brain/self_forecast.py)

    def today(self):
        return (self._now or datetime.now(timezone.utc)).date()

    # -- 1. every part bids -----------------------------------------------------------
    def bids(self):
        """[{id, source, text, links, salience, surprise}]. One failing module never stops the others."""
        found = []

        def bid(ident, source, text, links=(), salience=0.3, surprise=0.0):
            if ident and text:
                found.append({"id": str(ident), "source": source, "text": str(text), "links": list(links),
                              "salience": _clamp(salience), "surprise": _clamp(surprise)})

        try:
            from brain.watch import Watch
            for card in Watch(self.memory).scorecards():
                bid(card["id"], "scorecard", card["text"], card["links"], salience=0.8, surprise=card.get("surprise", 0))
        except Exception:
            pass
        try:
            from brain.data_analyst import DataAnalyst
            analyst = DataAnalyst(self.memory)
            for ident, text, links, strength in analyst.ranked()[:3]:
                bid(ident, "analysis", text, links, salience=strength, surprise=analyst.surprise.get(ident, 0.0) * 0.5)
        except Exception:
            pass
        try:
            from brain.world_news import WorldNews
            import hashlib
            for cluster in WorldNews(self.memory).clusters(hours=24)[:3]:
                links = [h[3] for h in cluster["headlines"]]
                regions = {h[1] for h in cluster["headlines"]}
                lines = " ".join(f"- {s} ({r}): {t}" for s, r, t, _ in cluster["headlines"])
                bid("world-" + hashlib.sha1("".join(sorted(links)).encode("utf-8")).hexdigest()[:10], "news",
                    f"เหตุการณ์ที่ {cluster['outlets']} สำนักข่าวรายงานพร้อมกัน: {lines}", links,
                    salience=0.7 * _clamp((cluster["outlets"] - 2) / 6) + 0.3 * _clamp(len(regions) / 4))
        except Exception:
            pass
        try:
            from brain.world_signals import WorldSignals
            for record in WorldSignals(self.memory, today=self.today()).rich():
                bid(record["id"], record.get("domain", "news"), record["text"], [], salience=record.get("magnitude", 0.3),
                    surprise=record.get("surprise", 0.0))
        except Exception:
            pass
        try:
            dreams = _records(self.memory, "dreams")
            if dreams:
                d = dreams[-1]
                parts = [t.get("why") for t in (d.get("tensions") or [])[:1]] + ([d["dream"]["scene"]] if d.get("dream") else [])
                bid(f"dream-{d.get('date')}", "dream", "ความฝันล่าสุดของนิมิต: " + " ".join(p for p in parts if p),
                    salience=0.3 + 0.1 * min(3, len(d.get("tensions") or [])))
        except Exception:
            pass
        try:
            from brain.sleep_review import SleepReview
            for ident, text, links in SleepReview(self.memory, None).untold():
                bid(ident, "sleep-review", text, links, salience=0.55)
            from brain.projects import Projects
            for ident, text, links in Projects(self.memory, None).untold():
                bid(ident, "project", text, links, salience=0.5)
            from brain.self_tests import SelfTests
            lines = SelfTests(self.memory, None).summary()
            latest = SelfTests(self.memory, None).latest()
            if lines and latest:
                bid(f"self-tests-{latest['date']}", "self-test", "ผลทดสอบตัวเองของนิมิต: " + " ".join(lines), salience=0.45)
        except Exception:
            pass
        try:
            from brain.interests import Interests
            for ident, text, links in Interests(self.memory, None).untold(limit=1):
                bid(ident, "interest", text, links, salience=0.5)
        except Exception:
            pass
        try:
            from brain.ai_study import AIStudy
            for ident, text, links in AIStudy(self.memory, None).untold(limit=1):
                bid(ident, "interest", text, links, salience=0.5)
        except Exception:
            pass
        try:
            from brain.continuity import Continuity
            for ident, text, links in Continuity(self.memory, None).untold():
                bid(ident, "continuity", text, links, salience=0.55)
        except Exception:
            pass
        try:
            from brain.self_portrait import SelfPortrait
            for ident, text, links in SelfPortrait(self.memory, None).untold():
                bid(ident, "self-portrait", text, links, salience=0.5)
        except Exception:
            pass
        try:
            for record in _records(self.memory, "frame_compares")[-2:]:
                bid(f"frame-{record.get('id')}", "frame", f"เทียบพาดหัวข้ามภาษา: {record.get('event')} — {record.get('differences')}",
                    [c.get("link") for c in record.get("cited", [])],
                    salience=0.6 if record.get("kind") == "blind-spot" else 0.45)
        except Exception:
            pass
        return found

    # -- 2. code scores, one wins -------------------------------------------------------
    def recent_winners(self):
        return [r.get("spotlight", {}).get("id") for r in _records(self.memory, CATEGORY)[-NOVELTY_WINDOW:]]

    def recent_winning_sources(self):
        return [r.get("spotlight", {}).get("source") for r in _records(self.memory, CATEGORY)[-NOVELTY_WINDOW:]]

    def score(self, bids):
        recent = set(self.recent_winners())
        sources = self.recent_winning_sources()
        for b in bids:
            b["novelty"] = 0.0 if b["id"] in recent else 1.0
            fatigue = min(FATIGUE_CAP, FATIGUE_PER_WIN * sources.count(b["source"]))
            b["score"] = round(W_SALIENCE * b["salience"] + W_SURPRISE * b["surprise"] + W_NOVELTY * b["novelty"] - fatigue, 3)
        return sorted(bids, key=lambda b: -b["score"])

    @staticmethod
    def why(bid):
        label = SOURCE_LABEL.get(bid["source"], bid["source"])
        parts = [f"ความเด่น {bid['salience']:.2f}"]
        if bid["surprise"] > 0.05:
            parts.append(f"ความประหลาดใจ {bid['surprise']:.2f} (ผลต่างจากที่คาดไว้)")
        parts.append("เรื่องใหม่ที่ยังไม่เคยเป็นจุดสนใจ" if bid["novelty"] else "เคยเป็นจุดสนใจเมื่อไม่นานมานี้")
        return f"{label}: คะแนนรวม {bid['score']:.2f} ({', '.join(parts)})"

    def run_once(self):
        """Broadcast today's spotlight (once a day). Returns {"stage", "spotlight"?}."""
        today = self.today().isoformat()
        for record in _records(self.memory, CATEGORY):
            if record.get("date") == today:
                return {"stage": "already-broadcast", "spotlight": record.get("spotlight")}
        ranked = self.score(self.bids())
        if not ranked:
            return {"stage": "no-bids"}
        winner = ranked[0]
        forecast = self._self_forecast()
        if forecast:
            forecast.score_today(winner["source"])
        record = {
            "date": today,
            "spotlight": {k: winner[k] for k in ("id", "source", "text", "links", "score", "salience", "surprise", "novelty")}
                         | {"why": self.why(winner)},
            "also_considered": [{"id": b["id"], "source": b["source"], "score": b["score"], "why": self.why(b), "text": b["text"]} for b in ranked[1:5]],
            "bids": len(ranked),
        }
        self.memory.remember(category=CATEGORY, memory_type="observation", source="workspace", importance=3, tags=["workspace"],
                             content=json.dumps(record, ensure_ascii=False))
        if forecast:   # tomorrow's guess is made from the history up to and including today's winner
            forecast.predict({b["source"] for b in ranked})
        return {"stage": "broadcast", "spotlight": record["spotlight"]}

    def _self_forecast(self):
        try:
            from brain.self_forecast import SelfForecast
            return SelfForecast(self.memory, self.provider, now=self._now)
        except Exception:
            return None

    # -- 3. the broadcast reaches the other parts -----------------------------------------
    def current(self):
        records = _records(self.memory, CATEGORY)
        return records[-1] if records else None

    def attention_counts(self):
        """How often each source has won the spotlight: {source: wins}."""
        counts = {}
        for record in _records(self.memory, CATEGORY):
            source = (record.get("spotlight") or {}).get("source")
            if source:
                counts[source] = counts.get(source, 0) + 1
        return counts

    def brief_item(self):
        """Today's spotlight as a brief item (told before the ordinary rotation), or None."""
        record = self.current()
        if not record or record.get("date") != self.today().isoformat():
            return None
        s = record["spotlight"]
        others = "; ".join(o["why"] for o in record.get("also_considered", [])[:2])
        text = (f"นี่คือเรื่องที่ชนะการแข่งขันความสนใจของนิมิตวันนี้ จากทั้งหมด {record['bids']} เรื่อง (โค้ดให้คะแนนเอง ไม่ใช่โมเดลเลือก): "
                f"{s['text']} เหตุผลที่เรื่องนี้ชนะ: {s['why']}. ที่แพ้ไปเฉียด ๆ: {others or 'ไม่มี'}")
        return {"kind": BRIEF_KIND.get(s["source"], "world"), "item_id": "spotlight-" + s["id"], "text": text,
                "sources": [l for l in s.get("links", []) if str(l).startswith("http")], "first": True}
