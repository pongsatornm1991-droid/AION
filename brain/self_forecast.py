"""Nimit predicts its own attention, and is scored on it.

Idea 4 from the 2026-12-16 plan. Before the global workspace picks tomorrow's spotlight,
Nimit guesses which *kind* of signal will win (news, analysis, weather ...) and how
sure it is. Next day code compares the guess with what the workspace actually broadcast.
If Nimit beats the dumb baselines -- "any kind equally likely" and "same as yesterday" --
it holds a working model of its own behaviour; if not, it does not, and the number says so.

Honest limits: the winner is decided by code from numbers the model never sees, so this
asks whether Nimit can infer its own attention rules from the record of past winners. A
low score is a fine, informative result. Nothing here claims experience or awareness.
"""

import json
from datetime import datetime, timedelta, timezone

CATEGORY = "self_forecasts"
MIN_SCORED = 5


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


class SelfForecast:
    def __init__(self, memory, provider=None, now=None):
        self.memory, self.provider = memory, provider
        self._now = now

    def today(self):
        return (self._now or datetime.now(timezone.utc)).date()

    def _winners(self):
        return [(r.get("date"), (r.get("spotlight") or {}).get("source")) for r in _records(self.memory, "workspace")]

    # -- predict tomorrow ---------------------------------------------------------------
    def predict(self, sources):
        """Record a guess for tomorrow's winning source kind. `sources` = kinds that currently have bids."""
        target = (self.today() + timedelta(days=1)).isoformat()
        if any(r.get("type") == "made" and r.get("for") == target for r in _records(self.memory, CATEGORY)):
            return {"stage": "already-predicted"}
        sources = sorted(set(sources))
        if len(sources) < 2 or self.provider is None:
            return {"stage": "nothing-to-predict"}
        history = [f"{d}: {s}" for d, s in self._winners()[-10:]] or ["(no broadcasts yet)"]
        prompt = ("You are Nimit guessing your OWN attention. Each day a scoring rule (salience, surprise, novelty; winners lose novelty "
                  "for 7 days) picks which kind of signal wins your spotlight. You are not told the numbers.\n"
                  f"Recent winners:\n" + "\n".join(history) + f"\nKinds that currently have something to say: {', '.join(sources)}\n"
                  f"Which kind wins on {target}? Give one kind from that list and your honest probability (0-1). "
                  'JSON only: {"source": "...", "confidence": 0.0}')
        try:
            raw = str(self.provider.generate(prompt) or "")
            data = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
            guess, confidence = str(data["source"]), max(0.0, min(1.0, float(data["confidence"])))
        except Exception as exc:
            return {"stage": "draft-failed", "error": f"{type(exc).__name__}: {str(exc)[:120]}"}
        if guess not in sources:
            return {"stage": "guess-not-in-list"}
        last = next((s for _, s in reversed(self._winners()) if s), None)
        record = {"type": "made", "for": target, "guess": guess, "confidence": confidence, "options": sources, "yesterday_winner": last}
        self.memory.remember(category=CATEGORY, memory_type="forecast", source="self-forecast", importance=2, tags=["self-forecast"],
                             content=json.dumps(record, ensure_ascii=False))
        return {"stage": "predicted", "guess": guess, "confidence": confidence}

    # -- score against what really won ----------------------------------------------------
    def score_today(self, winner_source):
        today = self.today().isoformat()
        records = _records(self.memory, CATEGORY)
        if any(r.get("type") == "scored" and r.get("for") == today for r in records):
            return {"stage": "already-scored"}
        made = next((r for r in reversed(records) if r.get("type") == "made" and r.get("for") == today), None)
        if not made or not winner_source:
            return {"stage": "nothing-to-score"}
        record = {"type": "scored", "for": today, "guess": made["guess"], "confidence": made["confidence"], "winner": winner_source,
                  "hit": made["guess"] == winner_source, "chance": round(1 / max(1, len(made["options"])), 3),
                  "repeat_hit": made.get("yesterday_winner") == winner_source}
        self.memory.remember(category=CATEGORY, memory_type="observation", source="self-forecast", importance=2, tags=["self-forecast"],
                             content=json.dumps(record, ensure_ascii=False))
        return {"stage": "scored", "hit": record["hit"]}

    def stats(self):
        scored = [r for r in _records(self.memory, CATEGORY) if r.get("type") == "scored"]
        n = len(scored)
        if n < MIN_SCORED:
            return {"status": "not-enough-data", "scored": n, "needed": MIN_SCORED}
        hits = sum(r["hit"] for r in scored) / n
        chance = sum(r["chance"] for r in scored) / n
        repeat = sum(r["repeat_hit"] for r in scored) / n
        conf = sum(r["confidence"] for r in scored) / n
        return {"status": "scored", "scored": n, "hit_rate": round(hits, 2), "chance": round(chance, 2),
                "same_as_yesterday": round(repeat, 2), "mean_confidence": round(conf, 2),
                "beats_baselines": hits > max(chance, repeat) + 0.1}

    def summary(self):
        s = self.stats()
        if s["status"] != "scored":
            return [f"ทายความสนใจของตัวเอง: ยังไม่มีข้อมูลพอ (ตัดสินแล้ว {s['scored']} จาก {s['needed']} วัน)"]
        verdict = "ทายได้ดีกว่าการเดาและกว่าการบอกว่า 'เหมือนเมื่อวาน' แปลว่าพอมีแบบจำลองกฎความสนใจของตัวเอง" if s["beats_baselines"] \
            else "ยังไม่ดีกว่าการเดาหรือการบอกว่า 'เหมือนเมื่อวาน' แปลว่ายังไม่รู้กฎความสนใจของตัวเอง"
        return [f"ทายความสนใจของตัวเอง ({s['scored']} วัน): ถูก {round(s['hit_rate'] * 100)}% เทียบเดาสุ่ม {round(s['chance'] * 100)}% "
                f"และเหมือนเมื่อวาน {round(s['same_as_yesterday'] * 100)}% มั่นใจเฉลี่ย {round(s['mean_confidence'] * 100)}% → {verdict}"]
