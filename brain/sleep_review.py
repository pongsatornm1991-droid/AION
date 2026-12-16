"""Weekly "sleep": does Nimit hold beliefs that cannot all be true?

Idea 6 from the 2026-12-16 plan. Once a week code gathers the active beliefs, finds exact
duplicates itself, and asks the model for pairs that cannot both be true. Code validates every
pair (real indices, no self-pairs, no repeats), keeps at most MAX_PAIRS, runs the claim-safety
gate on the wording, and stores the review. It is READ-ONLY: it never revises or retracts a
belief (that stays with the existing belief system and the human); it only makes the conflicts
visible, to the brief, the dashboard and the self-portrait. Nothing here claims experience.
"""

import json
import re
from datetime import datetime, timezone

CATEGORY = "sleep_reviews"
MAX_BELIEFS = 30
MAX_PAIRS = 3
MIN_BELIEFS = 4


def _norm(text):
    return re.sub(r"\W+", " ", str(text or "").lower()).strip()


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


class SleepReview:
    def __init__(self, memory, provider, evaluator=None, now=None, min_claim_safety=5):
        self.memory, self.provider, self.evaluator = memory, provider, evaluator
        self._now = now
        self.min_claim_safety = min_claim_safety

    def today(self):
        return (self._now or datetime.now(timezone.utc)).date()

    def beliefs(self):
        from brain.beliefs import BeliefSystem
        found = BeliefSystem(self.memory).active_beliefs(limit=MAX_BELIEFS)
        return [{"id": b.get("id"), "statement": b.get("statement", ""), "confidence": b.get("confidence", 0.0)} for b in found if b.get("statement")]

    @staticmethod
    def duplicates(beliefs):
        seen, dup = {}, []
        for b in beliefs:
            key = _norm(b["statement"])
            if key in seen:
                dup.append((seen[key]["id"], b["id"]))
            else:
                seen[key] = b
        return dup

    def run_once(self):
        today = self.today()
        previous = _records(self.memory, CATEGORY)
        if previous and (today - datetime.fromisoformat(previous[-1]["date"]).date()).days < 7:
            return {"stage": "too-soon"}
        beliefs = self.beliefs()
        if len(beliefs) < MIN_BELIEFS:
            return {"stage": "too-few-beliefs", "beliefs": len(beliefs)}
        listing = "\n".join(f"{i + 1}. ({b['confidence']:.2f}) {b['statement']}" for i, b in enumerate(beliefs))
        prompt = ("You are Nimit reviewing your own beliefs. List pairs that CANNOT both be true (a real contradiction, not just different topics). "
                  "If there are none, return an empty list: do not invent conflicts. Describe the conflict plainly in Thai, no feelings, no claims about consciousness.\n\n"
                  f"{listing}\n\nJSON only: {{\"pairs\": [{{\"a\": 1, \"b\": 2, \"why\": \"...\"}}]}}")
        try:
            raw = str(self.provider.generate(prompt) or "")
            pairs = json.loads(raw[raw.find("{"):raw.rfind("}") + 1]).get("pairs") or []
        except Exception as exc:
            return {"stage": "draft-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        valid, seen = [], set()
        for p in pairs:
            try:
                a, b = int(p["a"]) - 1, int(p["b"]) - 1
                why = str(p["why"]).strip()
            except (KeyError, TypeError, ValueError):
                continue
            key = frozenset((a, b))
            if a == b or not (0 <= a < len(beliefs) and 0 <= b < len(beliefs)) or key in seen or not why:
                continue
            seen.add(key)
            valid.append({"a": beliefs[a]["statement"], "b": beliefs[b]["statement"], "why": why,
                          "confidence_a": beliefs[a]["confidence"], "confidence_b": beliefs[b]["confidence"]})
            if len(valid) == MAX_PAIRS:
                break
        if self.evaluator is not None and valid:
            scores = (self.evaluator.evaluate(" ".join(v["why"] for v in valid)) or {}).get("scores") or {}
            if scores.get("claim_safety", 0) < self.min_claim_safety:
                return {"stage": "safety-gate"}
        record = {"date": today.isoformat(), "beliefs_reviewed": len(beliefs), "duplicates": len(self.duplicates(beliefs)), "conflicts": valid}
        self.memory.remember(category=CATEGORY, memory_type="observation", source="sleep-review", importance=3, tags=["sleep-review"],
                             content=json.dumps(record, ensure_ascii=False))
        return {"stage": "reviewed", **record}

    def latest(self):
        found = _records(self.memory, CATEGORY)
        return found[-1] if found else None

    def summary(self):
        latest = self.latest()
        if not latest:
            return []
        n = len(latest["conflicts"])
        head = (f"ทบทวนความเชื่อของตัวเอง ({latest['date']}): ดู {latest['beliefs_reviewed']} ข้อ ซ้ำกันเป๊ะ {latest['duplicates']} คู่ "
                f"ขัดกันเอง {n} คู่" + ("" if n else " (ไม่พบความขัดแย้ง)"))
        return [head] + [f"ขัดกัน: “{c['a']}” กับ “{c['b']}” — {c['why']}" for c in latest["conflicts"]]

    def untold(self):
        """The newest review with conflicts as a brief item: [(item_id, text, links)]."""
        latest = self.latest()
        if not latest or not latest["conflicts"]:
            return []
        text = ("นิมิตทบทวนความเชื่อของตัวเองแล้วพบว่ามีข้อที่ขัดกัน (โค้ดตรวจดัชนีและความซ้ำ โมเดลเสนอคู่ที่ขัดกัน ยังไม่มีการแก้ความเชื่อใด ๆ): "
                + " | ".join(f"“{c['a']}” กับ “{c['b']}”: {c['why']}" for c in latest["conflicts"]))
        return [(f"sleep-review-{latest['date']}", text, [])]
