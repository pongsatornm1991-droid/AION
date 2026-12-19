"""Nimit turns its confident mistakes into rules and checks whether the rules help.

Owner, 2026-12-19 ("learn from mistakes"). When a judged forecast went against the side Nimit favoured by a clear margin
(stated probability at least 0.2 away from 50%), Nimit is shown only that forecast, its own reasoning and the evidence, and
asks for one short rule to apply next time. The newest rules are then shown to it before it forecasts again.
Code decides which forecasts count, how many rules are kept in view and -- the honest part -- whether the rules seem to help:
`effect()` compares the Brier score of forecasts made before the first rule with those made after it, and says nothing
until both groups have EFFECT_MIN judged forecasts. With so few forecasts this can easily be noise, and the page says so.
"""

import json
from datetime import datetime, timezone

CATEGORY = "mistake_lessons"
MARGIN = 0.2
PER_RUN = 2
IN_VIEW = 5
EFFECT_MIN = 5


def _clip(text, limit):
    text = " ".join(str(text or "").split())
    return text[:limit].rstrip()


class Lessons:
    def __init__(self, memory, provider, evaluator=None, now=None, min_claim_safety=5):
        self.memory, self.provider, self.evaluator = memory, provider, evaluator
        self._now = now
        self.min_claim_safety = min_claim_safety

    def today(self):
        return (self._now or datetime.now(timezone.utc)).date()

    def records(self):
        out = []
        for entry in self.memory.all(CATEGORY):
            try:
                value = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict) and value.get("rule"):
                out.append(value)
        return out

    def _ledger(self):
        from brain.predictions import Predictions
        return Predictions(self.memory, None).ledger()

    def candidates(self):
        """Judged forecasts that clearly went the other way, not yet turned into a lesson."""
        made, resolved = self._ledger()
        done = {r.get("prediction") for r in self.records()}
        out = []
        for pid, result in resolved.items():
            if pid in done or pid not in made or result.get("outcome") not in {"yes", "no"}:
                continue
            p = float(made[pid].get("raw_probability", made[pid]["probability"]))
            happened = result["outcome"] == "yes"
            if abs(p - 0.5) >= MARGIN and (p >= 0.5) != happened:
                out.append((pid, made[pid], result))
        return sorted(out, key=lambda t: t[2].get("resolved_on", ""))

    def run_once(self):
        todo = self.candidates()[:PER_RUN]
        if not todo:
            return {"stage": "no-new-mistakes", "written": 0}
        evaluator = self.evaluator
        if evaluator is None:
            from brain.evaluator import OutputEvaluator
            evaluator = OutputEvaluator()
        written = 0
        for pid, made, result in todo:
            p = float(made.get("raw_probability", made["probability"]))
            prompt = (
                "คุณคือนิมิต เคยทำนายพลาดอย่างมั่นใจ ต้องการสรุปเป็นกฎสั้น ๆ ไว้ใช้ครั้งหน้า ใช้เฉพาะข้อมูลด้านล่าง ห้ามอ้างความรู้สึก\n"
                f"คำทำนาย: {made['claim']}\nความน่าจะเป็นที่ให้ไว้: {round(p * 100)}%\nเหตุผลตอนนั้น: {made.get('why') or 'ไม่ได้ระบุ'}\n"
                f"ผลจริง: {'เกิดขึ้น' if result['outcome'] == 'yes' else 'ไม่เกิดขึ้น'}\nหลักฐาน: {result.get('evidence') or 'ไม่มี'}\n\n"
                'ตอบเป็น JSON อย่างเดียว: {"went_wrong": "ประเมินพลาดตรงไหนหนึ่งประโยค", '
                '"rule": "กฎข้อเดียวที่ใช้ตรวจตัวเองก่อนทำนายเรื่องแบบนี้ครั้งหน้า ไม่เกิน 140 ตัวอักษร ขึ้นต้นด้วยคำกริยา"}'
            )
            try:
                raw = str(self.provider.generate(prompt) or "")
                data = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
            except Exception:
                continue
            rule, wrong = _clip(data.get("rule"), 140), _clip(data.get("went_wrong"), 300)
            if len(rule) < 8 or not wrong:
                continue
            scores = (evaluator.evaluate(f"{wrong} {rule}") or {}).get("scores") or {}
            if scores.get("claim_safety", 0) < self.min_claim_safety:
                continue
            record = {"date": self.today().isoformat(), "prediction": pid, "claim": made["claim"], "stated": round(p, 2),
                      "outcome": result["outcome"], "went_wrong": wrong, "rule": rule}
            self.memory.remember(category=CATEGORY, content=json.dumps(record, ensure_ascii=False), memory_type="experience",
                                 source="lessons", importance=3, tags=["lesson", "mistake"])
            written += 1
        return {"stage": "written" if written else "nothing-usable", "written": written}

    def in_view(self):
        """The newest rules, shown to Nimit before it forecasts."""
        return [r["rule"] for r in self.records()[-IN_VIEW:]]

    def effect(self):
        """Brier before vs after the first rule, or None until both sides have EFFECT_MIN judged forecasts."""
        records = self.records()
        if not records:
            return None
        start = min(r["date"] for r in records)
        made, resolved = self._ledger()
        before, after = [], []
        for pid, result in resolved.items():
            if pid not in made or result.get("outcome") not in {"yes", "no"}:
                continue
            p = float(made[pid]["probability"])
            score = (p - (1.0 if result["outcome"] == "yes" else 0.0)) ** 2
            (after if made[pid]["made_on"] >= start else before).append(score)
        if len(before) < EFFECT_MIN or len(after) < EFFECT_MIN:
            return {"before_n": len(before), "after_n": len(after), "enough": False}
        b, a = sum(before) / len(before), sum(after) / len(after)
        return {"before_n": len(before), "after_n": len(after), "before": round(b, 3), "after": round(a, 3), "enough": True,
                "better": a < b}
