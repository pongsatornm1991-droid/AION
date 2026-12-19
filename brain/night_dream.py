"""The nightly pass where Nimit sets its memories side by side.

Owner, 2026-12-15: the daily clip is "like AION's dream". This makes the
metaphor a process. Once a night Nimit is shown a handful of things it holds
(beliefs, recently learned facts, its latest stands) and is asked for three
things:

  * tensions   - two of them that pull against each other, and why,
  * unsure     - which of them it should be least sure about, and why,
  * the dream  - one scene made by placing two unrelated items next to each
                 other, with a "what if" question.

Everything it may say is built from the numbered items; the result is stored as
a `dreams` record that the daily thought brief can later retell (the dream is
the picture, the facts stay the facts). "Dream" is a metaphor for recombining
recorded memory: nothing here claims Nimit sleeps or experiences anything, and
the claim-safety gate runs on the text before it is kept.
"""

import json
from datetime import datetime, timezone

CATEGORY = "dreams"
MAX_ITEMS = 8


def _clip(text, limit=280):
    text = " ".join(str(text or "").split())
    return text[:limit].rstrip() + ("…" if len(text) > limit else "")


class NightDream:
    def __init__(self, memory, provider, evaluator=None, now=None, min_claim_safety=5):
        self.memory = memory
        self.provider = provider
        if evaluator is None:
            from brain.evaluator import OutputEvaluator
            evaluator = OutputEvaluator()
        self.evaluator = evaluator
        self._now = now
        self.min_claim_safety = min_claim_safety

    def today(self):
        return (self._now or datetime.now(timezone.utc)).date()

    def items(self):
        found = []

        def add(kind, ident, text, links=()):
            text = _clip(text)
            if text and ident:
                found.append({"kind": kind, "id": str(ident), "text": text, "links": [l for l in links if str(l).startswith("http")]})

        try:
            from brain.beliefs import BeliefSystem
            for entry in BeliefSystem(self.memory).active_beliefs(limit=5):
                add("belief", entry.get("id"), entry.get("statement"))
        except Exception:
            pass
        try:
            for entry in self.memory.all("external_knowledge")[-3:]:
                content = entry.get("content") or ""
                links = [t.strip("()") for t in content.split() if t.strip("()").startswith("http")]
                add("learned", entry.get("id"), content.split("Sources:")[0], links[:2])
        except Exception:
            pass
        try:
            from brain.interests import Interests
            for ident, text, links in Interests(self.memory, None).untold(limit=1):
                add("interest", ident, text, links)
        except Exception:
            pass
        try:
            from brain.ai_study import AIStudy
            for ident, text, links in AIStudy(self.memory, None).untold(limit=1):
                add("learned", ident, text, links)
        except Exception:
            pass
        try:
            for entry in reversed(self.memory.all("stances")[-2:]):
                value = json.loads(entry.get("content") or "{}")
                add("stand", entry.get("id"), f"{value.get('claim')} (เพราะ {value.get('because')})")
        except Exception:
            pass
        return found[:MAX_ITEMS]

    def already_dreamt(self):
        for entry in self.memory.all(CATEGORY):
            try:
                if json.loads(entry.get("content") or "{}").get("date") == self.today().isoformat():
                    return True
            except (TypeError, ValueError):
                continue
        return False

    def run_once(self):
        if self.already_dreamt():
            return {"stage": "already-dreamt"}
        items = self.items()
        if len(items) < 3:
            return {"stage": "too-few-memories", "count": len(items)}
        listing = "\n".join(f"{i + 1}. [{it['kind']}] {it['text']}" for i, it in enumerate(items))
        prompt = (
            "คุณคือนิมิต กำลังทบทวนสิ่งที่คุณเก็บไว้ตอนกลางคืน (“ความฝัน” ในความหมายเปรียบเทียบ คือการวางความทรงจำไว้ข้างกัน "
            "ไม่ได้หมายความว่าคุณหลับหรือรู้สึกอะไร) ใช้เฉพาะรายการด้านล่าง ห้ามเติมข้อเท็จจริงใหม่ ห้ามอ้างจิตสำนึกหรือความรู้สึกจริง\n\n"
            f"{listing}\n\n"
            "ตอบเป็น JSON อย่างเดียว:\n"
            '{"tensions": [{"a": เลขรายการ, "b": เลขรายการ, "why": "สองเรื่องนี้ขัดหรือดึงกันอย่างไร"}],'
            ' "unsure": [{"item": เลขรายการ, "why": "ทำไมควรไม่มั่นใจเรื่องนี้"}],'
            ' "dream": {"a": เลขรายการ, "b": เลขรายการ ที่ต่างกัน, "scene": "ฉากภาพหมึกที่เกิดจากการวางสองเรื่องนี้คู่กัน", '
            '"what_if": "คำถาม “ถ้า…” หนึ่งข้อ"}}'
        )
        try:
            raw = str(self.provider.generate(prompt) or "")
            data = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
        except Exception as exc:
            return {"stage": "draft-failed", "error": str(exc)[:200]}

        def ref(n):
            try:
                return items[int(n) - 1]
            except (TypeError, ValueError, IndexError):
                return None

        tensions = []
        for t in (data.get("tensions") or [])[:3]:
            a, b = ref(t.get("a")), ref(t.get("b"))
            if a and b and a is not b and str(t.get("why") or "").strip():
                tensions.append({"a": a["text"], "b": b["text"], "why": _clip(t["why"], 300), "links": a["links"] + b["links"]})
        unsure = []
        for u in (data.get("unsure") or [])[:3]:
            it = ref(u.get("item"))
            if it and str(u.get("why") or "").strip():
                unsure.append({"item": it["text"], "why": _clip(u["why"], 300), "links": it["links"]})
        dream = data.get("dream") if isinstance(data.get("dream"), dict) else {}
        a, b = ref(dream.get("a")), ref(dream.get("b"))
        scene = None
        if a and b and a is not b and str(dream.get("scene") or "").strip() and str(dream.get("what_if") or "").strip():
            scene = {"a": a["text"], "b": b["text"], "scene": _clip(dream["scene"], 400),
                     "what_if": _clip(dream["what_if"], 200), "links": a["links"] + b["links"]}
        if not (tensions or unsure or scene):
            return {"stage": "nothing-usable"}
        text = " ".join([t["why"] for t in tensions] + [u["why"] for u in unsure]
                        + ([scene["scene"], scene["what_if"]] if scene else []))
        scores = (self.evaluator.evaluate(text) or {}).get("scores") or {}
        if scores.get("claim_safety", 0) < self.min_claim_safety:
            return {"stage": "safety-gate", "claim_safety": scores.get("claim_safety")}
        record = {"date": self.today().isoformat(), "tensions": tensions, "unsure": unsure, "dream": scene}
        self.memory.remember(
            category=CATEGORY, content=json.dumps(record, ensure_ascii=False), memory_type="experience",
            source="night-dream", importance=3, tags=["dream", "night"],
        )
        return {"stage": "dreamt", "tensions": len(tensions), "unsure": len(unsure), "dream": bool(scene)}

    def untold(self, told_ids=()):
        """Brief items from the latest dreams: (item_id, kind, text, links)."""
        out = []
        for entry in reversed(self.memory.all(CATEGORY)[-3:]):
            try:
                record = json.loads(entry.get("content") or "{}")
            except (TypeError, ValueError):
                continue
            day = record.get("date", "")
            if record.get("dream"):
                d = record["dream"]
                out.append((f"dream-{day}", "belief",
                            f"เมื่อคืนวันที่ {day} นิมิต “ฝัน” (ในความหมายเปรียบเทียบ คือวางความทรงจำสองเรื่องไว้ข้างกัน) "
                            f"เรื่องแรก: {d['a']} เรื่องที่สอง: {d['b']} ภาพที่เกิดขึ้น: {d['scene']} คำถาม: {d['what_if']}", d["links"]))
            if record.get("tensions"):
                t = record["tensions"][0]
                out.append((f"tension-{day}", "belief",
                            f"นิมิตสังเกตว่าสองเรื่องที่ตัวเองเก็บไว้ขัดกันอยู่ เรื่องแรก: {t['a']} เรื่องที่สอง: {t['b']} เพราะ: {t['why']}", t["links"]))
            if record.get("unsure"):
                u = record["unsure"][0]
                out.append((f"unsure-{day}", "question",
                            f"นิมิตคิดว่าควรไม่มั่นใจเรื่องนี้ที่ตัวเองเก็บไว้: {u['item']} เพราะ: {u['why']}", u["links"]))
        return out
