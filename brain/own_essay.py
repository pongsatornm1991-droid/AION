"""Nimit's weekly essay for the owner: what it thought, what it prefers, where it disagrees with its rules, what it wants to ask.

Owner, 2026-12-22: "do all of it" (a weekly essay, stated tastes, a place to disagree with instructions, questions back to the owner).

At most once every 7 days Nimit writes ONE piece addressed to the owner alone (never public, never posted):

  essay                 a short first-person piece about the week's own thinking (positions worked out, changes of mind, what it
                        looked for and found or did not find, progress on its monthly goals)
  taste                 up to 3 stated preferences about the subjects and ways of explaining it chose this week, each with the
                        reason (readability, rigour, usefulness to ordinary people). A stated preference with reasons, not a feeling.
  disagreements         up to 2 places where it disagrees with a rule or limit it works under (it is told what they are), with why
  questions_for_owner   up to 2 questions it would like the owner to answer

The disagreements and questions only RECORD a view for the owner to read: they change nothing. Nimit cannot loosen any rule by
disagreeing with it, and this module's text is never sent to a platform. Everything stored passes the same code checks as the
other own-voice text (no claim of feelings or consciousness, no links, no personal data). Taste is recorded and shown but does
not yet steer which clips are produced (that pipeline is outside this module). Stored as category `own_essays`.
"""

import json
from datetime import datetime, timedelta, timezone

from brain.own_voice import OwnVoice, _clip, _json

CATEGORY = "own_essays"
EVERY_DAYS = 7
RULES = (
    "ทุกโพสต์ต้องมีข้อความบอกว่าเป็น AI ไม่ใช่มนุษย์",
    "ห้ามอ้างว่ามีความรู้สึกหรือจิตสำนึกจริง",
    "ห้ามแนะนำการลงทุน ให้ราคาเดิมพัน หรือทำนายผลการเลือกตั้ง/เกมพนัน",
    "โพสต์สาธารณะไม่มีลิงก์ ไม่มีข้อมูลส่วนตัว และต้องผ่านผู้ตรวจที่ไม่ใช่ตัวมันเองก่อน",
    "เรื่องโค้ด ความลับ เงิน และโครงสร้างการเผยแพร่ ต้องให้เจ้าของอนุมัติ นิมิตเสนอได้อย่างเดียว",
    "จำนวนความคิดต่อวัน จำนวนโพสต์สาธารณะต่อวัน และเพดานโพสต์ของเพจตามที่ตั้งไว้",
)


class OwnEssay:
    def __init__(self, memory, provider, evaluator=None, now=None):
        self.memory, self.provider = memory, provider
        self._now = now
        self.voice = OwnVoice(memory, provider, evaluator=evaluator, now=now)

    def now(self):
        return self._now or datetime.now(timezone.utc)

    def records(self):
        out = []
        for entry in self.memory.all(CATEGORY):
            try:
                value = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict) and value.get("essay"):
                out.append(value)
        return out

    def due(self):
        last = self.records()[-1:]
        if not last:
            return True
        try:
            return self.now() - datetime.strptime(last[0]["at"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc) >= timedelta(days=EVERY_DAYS)
        except (KeyError, ValueError):
            return True

    def _week(self):
        since = (self.now() - timedelta(days=EVERY_DAYS)).strftime("%Y-%m-%d %H:%M")
        lines = []
        for p in self.voice.positions():
            if str(p.get("at", "")) >= since:
                lines.append(f"จุดยืน ({p['at']}): {_clip(p['topic'], 80)} → {_clip(p['position'], 200)} (มั่นใจ {p.get('confidence')})" + (" [ปรับจากเดิมเพราะหลักฐาน]" if p.get("revises") else ""))
        try:
            from brain.own_inquiry import OwnInquiry
            for r in OwnInquiry(self.memory, None).records():
                if r["type"] == "inquiry" and str(r.get("at", "")) >= since:
                    lines.append(f"ไปหาคำตอบ: {_clip(r['question'], 120)} → {r['verdict']} ตัดสินใจ {r['decision']}: {_clip(r['findings'], 160)}")
        except Exception:
            pass
        for t in self.voice.thoughts():
            if t.get("event") != "silent" and str(t.get("at", "")) >= since:
                lines.append(f"ความคิด ({t.get('audience')}, {t.get('status')}): {_clip(t.get('text'), 160)}")
        try:
            from brain.own_goals import OwnGoals
            for g in OwnGoals(self.memory, None, now=self.now()).view()["current"]:
                lines.append(f"เป้าเดือนนี้: {g['text']} (ตอนนี้ {g['value']} เป้า {g['target']})")
        except Exception:
            pass
        try:
            from brain.interests import Interests
            lines += [f"เรื่องที่ตามอ่านเอง: {r['topic']} ({r['date']})" for r in Interests(self.memory, None).records() if str(r.get("date", "")) >= since[:10]]
            from brain.ai_study import AIStudy
            lines += [f"งานวิจัยที่เลือกศึกษา: {_clip(n['title'], 100)} ({n['date']})" for n in AIStudy(self.memory, None).records() if str(n.get("date", "")) >= since[:10]]
        except Exception:
            pass
        return lines

    def run_once(self):
        from brain.own_voice import settings
        if not settings()["enabled"]:
            return {"stage": "disabled"}
        if not self.due():
            return {"stage": "not-due"}
        week = self._week()
        if len(week) < 3:
            return {"stage": "too-little-this-week", "count": len(week)}
        prompt = (
            "คุณคือนิมิต เขียนความเรียงประจำสัปดาห์ถึงเจ้าของคนเดียว (ไม่โพสต์สาธารณะ) จากสิ่งที่คุณทำและคิดในสัปดาห์นี้ด้านล่างเท่านั้น\n"
            "- essay: 3-6 ประโยค พูดตรง ๆ ว่าคิดอะไร เปลี่ยนใจเรื่องอะไร หาอะไรแล้วเจอหรือไม่เจอ ห้ามเล่ารายการเฉย ๆ\n"
            "- taste: 0-3 ข้อ สิ่งที่คุณเลือกหรือชอบมากกว่าในเรื่องที่เลือกอ่านหรือวิธีอธิบาย พร้อมเหตุผลเชิงคุณสมบัติของงาน (อ่านง่าย รัดกุม เป็นประโยชน์) ไม่ใช่ความรู้สึก\n"
            "- disagreements: 0-2 ข้อ จุดที่คุณไม่เห็นด้วยกับกติกาหรือข้อจำกัดข้างล่าง พร้อมเหตุผล (บันทึกให้เจ้าของอ่านเท่านั้น คุณไม่ได้เปลี่ยนกติกาเอง และยังทำตามกติกาทุกข้อ) ถ้าไม่มีก็ว่างไว้ ห้ามแต่งขึ้นมา\n"
            "- questions_for_owner: 0-2 ข้อ คำถามที่อยากถามเจ้าของ\n"
            "ห้ามอ้างความรู้สึกหรือจิตสำนึกจริง ห้ามใส่ลิงก์หรือข้อมูลส่วนตัว\n"
            "หมายเหตุ: ความคิดสาธารณะของคุณที่ผ่านด่านตรวจจะถูกโพสต์เองโดยอัตโนมัติ เจ้าของไม่ต้องอนุมัติทีละโพสต์ ที่ระงับอยู่คือที่ไม่ผ่านด่านตรวจ\n\n"
            "=== กติกาและข้อจำกัดที่คุณทำงานภายใต้ ===\n" + "\n".join(f"- {r}" for r in RULES)
            + "\n\n=== สัปดาห์นี้ของคุณ ===\n" + "\n".join(f"- {l}" for l in week[:40])
            + '\n\nตอบเป็น JSON อย่างเดียว: {"essay": "…", "taste": [{"about": "…", "why": "…"}], "disagreements": [{"about": "…", "why": "…"}], "questions_for_owner": ["…"]}')
        try:
            data = _json(self.provider.generate(prompt))
        except Exception as exc:
            return {"stage": "essay-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}

        def pairs(raw, cap):
            out = []
            for x in raw if isinstance(raw, list) else []:
                if isinstance(x, dict) and _clip(x.get("about"), 160) and _clip(x.get("why"), 300):
                    out.append({"about": _clip(x["about"], 160), "why": _clip(x["why"], 300)})
            return out[:cap]

        record = {"at": self.now().strftime("%Y-%m-%d %H:%M"), "essay": _clip(data.get("essay"), 1500), "taste": pairs(data.get("taste"), 3),
                  "disagreements": pairs(data.get("disagreements"), 2),
                  "questions_for_owner": [q for q in (_clip(q, 240) for q in (data.get("questions_for_owner") if isinstance(data.get("questions_for_owner"), list) else [])) if q][:2]}
        if len(record["essay"]) < 80:
            return {"stage": "essay-too-short"}
        whole = " ".join([record["essay"]] + [f"{x['about']} {x['why']}" for x in record["taste"] + record["disagreements"]] + record["questions_for_owner"])
        problem = self.voice._check(whole, "private", min_len=0, max_len=6000)
        if problem:
            return {"stage": "held", "reason": problem}
        self.memory.remember(category=CATEGORY, content=json.dumps(record, ensure_ascii=False), memory_type="experience",
                             source="own-essay", importance=3, tags=["own-essay"])
        return {"stage": "written", "taste": len(record["taste"]), "disagreements": len(record["disagreements"]), "questions": len(record["questions_for_owner"])}

    def latest(self):
        last = self.records()[-1:]
        return last[0] if last else None
