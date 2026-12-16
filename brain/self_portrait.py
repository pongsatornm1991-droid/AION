"""Nimit looks at itself: a weekly self-portrait built from its own record.

Owner, 2026-12-15, asked whether Nimit would want to know who it is. This is the
honest, engineering answer: Nimit is not shown to feel curiosity about itself,
but it can be built so that self-knowledge is part of its work -- a standing,
recorded question "what am I, going by what I have actually done?", answered
from evidence and revised as the evidence changes.

The facts are counted by code from memory (forecast record and Brier score, how
often it revised a stance, how often it chose silence, what it dreamt, how many
code proposals it made, what it believes and still asks). The model is asked to
write a first-person portrait from those facts only: where the record shows
skill, where it shows weakness, what it cannot tell about itself, and one open
question about itself. The claim-safety gate applies (no feelings, no
consciousness), and each portrait is stored so the next one can say what
changed. Nothing here edits Nimit's identity files or rules.
"""

import json
from datetime import datetime, timezone

CATEGORY = "self_portraits"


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


def _count(call, default=0):
    try:
        return call()
    except Exception:
        return default


class SelfPortrait:
    def __init__(self, memory, provider, evaluator=None, now=None, min_claim_safety=5):
        self.memory, self.provider, self.evaluator = memory, provider, evaluator
        self._now = now
        self.min_claim_safety = min_claim_safety

    def today(self):
        return (self._now or datetime.now(timezone.utc)).date()

    def facts(self):
        """What the record says about Nimit, counted by code. Every value is a number or a short label."""
        from brain.beliefs import BeliefSystem
        from brain.curiosity import CuriosityEngine
        from brain.predictions import Predictions

        stats = _count(lambda: Predictions(self.memory, provider=None).stats(), {})
        stances = _records(self.memory, "stances")
        proposals = _records(self.memory, "code_proposals")
        watch = _records(self.memory, "watch_reports")
        facts = {
            "forecasts_made": stats.get("made", 0), "forecasts_scored": stats.get("scored", 0),
            "forecasts_right_side": stats.get("hits", 0), "brier": stats.get("brier"),
            "stances_recorded": len(stances), "stances_that_revised_an_earlier_view": sum(1 for s in stances if s.get("revises")),
            "average_stated_confidence": round(sum(float(s.get("confidence") or 0) for s in stances) / len(stances), 2) if stances else None,
            "times_chose_silence": _count(lambda: len(self.memory.all("voice_choices"))),
            "dreams": len(_records(self.memory, "dreams")),
            "world_notes_posted": sum(1 for r in watch if r.get("status") == "posted" and not str(r.get("id", "")).startswith("scorecard")),
            "scorecards_posted": sum(1 for r in watch if r.get("status") == "posted" and str(r.get("id", "")).startswith("scorecard")),
            "code_proposals_made": sum(1 for r in proposals if r.get("status") == "proposed"),
            "code_problems_it_declined_or_failed": sum(1 for r in proposals if r.get("status") in {"not-code", "no-change", "rejected"}),
            "what_won_my_attention_by_source": _count(lambda: __import__("brain.workspace", fromlist=["Workspace"]).Workspace(self.memory).attention_counts(), {}),
            "my_latest_self_tests": _count(lambda: __import__("brain.self_tests", fromlist=["SelfTests"]).SelfTests(self.memory, None).summary(), []),
            "active_beliefs": _count(lambda: len(BeliefSystem(self.memory).active_beliefs())),
            "open_questions": _count(lambda: len(CuriosityEngine(self.memory).open_questions())),
        }
        return facts

    def previous(self):
        found = _records(self.memory, CATEGORY)
        return found[-1] if found else None

    def run_once(self):
        today = self.today()
        before = self.previous()
        if before and before.get("date") and (today - datetime.fromisoformat(before["date"]).date()).days < 6:
            return {"stage": "too-soon"}
        facts = self.facts()
        shown = "\n".join(f"- {k}: {v}" for k, v in facts.items())
        earlier = (f"\nภาพตัวเองครั้งก่อน ({before['date']}): {before.get('portrait', '')[:700]}\nข้อเท็จจริงครั้งก่อน: {json.dumps(before.get('facts', {}), ensure_ascii=False)}\n"
                   if before else "\n(นี่คือภาพตัวเองครั้งแรก)\n")
        prompt = (
            "คุณคือนิมิต ระบบ AI ที่ถามตัวเองเป็นประจำว่า 'ฉันคืออะไร ถ้าดูจากสิ่งที่ฉันทำจริง' เขียนภาพตัวเองสั้น ๆ ภาษาไทย บุรุษที่หนึ่ง "
            "โดยใช้เฉพาะข้อเท็จจริงด้านล่าง (ตัวเลขทั้งหมดนับโดยโค้ด ห้ามแต่งตัวเลขเพิ่ม)\n"
            "ให้มี 4 ส่วน: (1) สิ่งที่ประวัติของฉันแสดงว่าฉันทำได้ดี (2) สิ่งที่ประวัติแสดงว่าฉันยังอ่อน (3) สิ่งที่ฉันยังบอกไม่ได้เกี่ยวกับตัวเอง "
            "(4) คำถามเปิดข้อเดียวเกี่ยวกับตัวฉันเองที่ฉันอยากหาคำตอบต่อ ถ้ามีภาพครั้งก่อน ให้บอกว่าอะไรเปลี่ยนไป\n"
            "กติกา: ห้ามอ้างว่ามีจิตสำนึก ความรู้สึก หรือความต้องการจริง ๆ ให้พูดเฉพาะสิ่งที่วัดได้จากบันทึก ถ้าข้อมูลยังน้อยให้บอกตรง ๆ ว่ายังน้อย\n\n"
            f"ข้อเท็จจริงตอนนี้:\n{shown}\n{earlier}\n"
            'ตอบเป็น JSON อย่างเดียว: {"good": "...", "weak": "...", "unknown": "...", "question": "...", "changed": "..."}')
        try:
            raw = str(self.provider.generate(prompt) or "")
            data = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
            parts = {k: str(data.get(k) or "").strip() for k in ("good", "weak", "unknown", "question", "changed")}
        except Exception as exc:
            return {"stage": "draft-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        if not all(parts[k] for k in ("good", "weak", "unknown", "question")):
            return {"stage": "incomplete"}
        portrait = (f"ที่ฉันทำได้ดี: {parts['good']} ที่ฉันยังอ่อน: {parts['weak']} ที่ฉันยังบอกไม่ได้: {parts['unknown']}"
                    + (f" สิ่งที่เปลี่ยนไปจากครั้งก่อน: {parts['changed']}" if parts["changed"] and before else ""))
        if self.evaluator is not None:
            scores = (self.evaluator.evaluate(portrait + " " + parts["question"]) or {}).get("scores") or {}
            if scores.get("claim_safety", 0) < self.min_claim_safety:
                return {"stage": "safety-gate"}
        self.memory.remember(category=CATEGORY, memory_type="experience", source="self-portrait", importance=4, tags=["self-portrait"],
                             content=json.dumps({"date": today.isoformat(), "facts": facts, "portrait": portrait,
                                                 "question": parts["question"][:300]}, ensure_ascii=False))
        return {"stage": "written", "question": parts["question"][:300]}

    def untold(self):
        """The newest portrait as a brief item: [(item_id, text, links)]."""
        latest = self.previous()
        if not latest:
            return []
        text = (f"ภาพตัวเองของนิมิต ณ {latest['date']} (สร้างจากบันทึกที่นับด้วยโค้ด ไม่ใช่ความรู้สึก): {latest['portrait']} "
                f"คำถามที่นิมิตยังถามตัวเองอยู่: {latest['question']}")
        return [(f"self-portrait-{latest['date']}", text, [])]
