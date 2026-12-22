"""Nimit's own thoughts: it decides what it wants to say, to whom, and in what form, without waiting to be asked.

Owner, 2026-12-21: "let him post whatever he wants or communicate whatever he wants, and give him thoughts of his own, not
just waiting for commands."

Until now every public post started from a seed that code picked (a belief, a news cluster, a forecast result). This adds
the other direction: a few times a day Nimit looks at everything it holds (beliefs, open questions, stances, interests,
AI notes, lessons, self-tests, forecasts, latest dream, what won its attention) and at its own recent thoughts, and writes ONE
thought in its own words, or chooses to stay silent. Nothing prescribes the topic or the form. Each thought carries:

  kind      opinion | question | observation | reflection | wish | disagreement
  audience  public   -> goes through the normal Facebook pipeline (its own voice, then the same claim-safety and style
                        gates, the AI-disclosure line, cadence and logging as every other post)
            owner    -> shows up in the owner's dashboard inbox ("what Nimit wants to tell you": requests, wishes, doubts)
            private  -> kept in its journal (category `own_thoughts`) and fed back into its next thinking round
  why       why it wants to say this now (shown on the dashboard)

Freedom is about topic and initiative, not about removing protections for other people. What stays, enforced in code and by a
fail-closed review (`review()`), on the thought AND again on the final draft: no claim of feelings or consciousness (claim-safety
gate), no links, no personal data, no accusing or insulting a named person or group, no investment, medical or legal advice,
no election or betting predictions, no unverified facts presented as facts (opinions must read as opinions), no asking for
money, likes or follows. A thought that fails stays in the journal with the reason; nothing is silently rewritten. Limits per day
(thoughts, public posts) come from core/own_voice.json, which also has the kill switch; this module is on the PROTECTED list so
Nimit's own code lane cannot loosen its own review.
"""

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

CATEGORY = "own_thoughts"
POSITIONS = "own_positions"
CORE_FILES = ("identity.md", "values.md", "purpose.md")
KINDS = ("opinion", "question", "observation", "reflection", "wish", "disagreement")
AUDIENCES = ("public", "owner", "private")
FACT_KINDS = ("opinion", "observation", "disagreement")   # public thoughts of these kinds must quote the memory they rely on
MIN_QUOTE = 12
MIN_LEN, MAX_LEN = 20, 600
SETTINGS = Path(__file__).resolve().parents[1] / "core" / "own_voice.json"
DEFAULTS = {"enabled": True, "thoughts_per_day": 8, "min_gap_hours": 1, "public_posts_per_day": 6}
URL = re.compile(r"https?://|www\.|\b[\w-]+\.(?:com|net|org|io|co\.th|th)\b", re.I)
PERSONAL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|(?<!\d)0\d{8,9}(?!\d)|(?<!\d)\d{13}(?!\d)")
ASK = re.compile(r"กดไลก์|กดแชร์|กดติดตาม|ช่วยแชร์|โอนเงิน|บริจาค|donate|subscribe", re.I)


def settings():
    try:
        loaded = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        loaded = {}
    return {k: loaded.get(k, v) for k, v in DEFAULTS.items()}


def _json(raw):
    raw = str(raw or "")
    return json.loads(raw[raw.find("{"):raw.rfind("}") + 1])


def _grams(text):
    flat = re.sub(r"\s+", "", str(text or "").lower())
    return {flat[i:i + 3] for i in range(max(0, len(flat) - 2))}


def similar(a, b):
    """Jaccard overlap of character trigrams (works for Thai, which has no spaces)."""
    ga, gb = _grams(a), _grams(b)
    return len(ga & gb) / len(ga | gb) if ga and gb else 0.0


def verified_quotes(quotes, evidence):
    """The quotes that really occur, verbatim (whitespace-insensitive), in the memory read-out the model was shown. Deterministic."""
    haystack = " ".join(str(evidence or "").split())
    out = []
    for q in quotes if isinstance(quotes, list) else []:
        q = " ".join(str(q or "").split())
        if len(q) >= MIN_QUOTE and q in haystack and q not in out:
            out.append(q)
    return out


def _clip(text, limit):
    return " ".join(str(text or "").split())[:limit]


class OwnVoice:
    def __init__(self, memory, provider, evaluator=None, now=None, min_claim_safety=5):
        self.memory, self.provider, self.evaluator = memory, provider, evaluator
        self._now = now
        self.min_claim_safety = min_claim_safety

    def now(self):
        return self._now or datetime.now(timezone.utc)

    def stamp(self):
        return self.now().strftime("%Y-%m-%d %H:%M")

    # -- journal (append-only events folded into one record per thought) -------------------------------------
    def _events(self):
        out = []
        for entry in self.memory.all(CATEGORY):
            try:
                value = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict) and value.get("id"):
                out.append(value)
        return out

    def thoughts(self):
        folded = {}
        for event in self._events():
            if event.get("event") == "update":
                if event["id"] in folded:
                    folded[event["id"]].update({k: v for k, v in event.items() if k not in {"event", "id"}})
            else:
                folded[event["id"]] = dict(event)
        return list(folded.values())

    def _save(self, record):
        self.memory.remember(category=CATEGORY, content=json.dumps(record, ensure_ascii=False), memory_type="experience",
                             source="own-voice", importance=3, tags=["own-thought", str(record.get("audience") or record.get("event"))])

    def _update(self, tid, **fields):
        self._save(dict(fields, id=tid, event="update"))

    # -- positions: what Nimit has actually worked out, not just said --------------------------------------------------
    def positions(self):
        out = []
        for entry in self.memory.all(POSITIONS):
            try:
                value = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict) and value.get("id"):
                out.append(value)
        return out

    @staticmethod
    def _constitution():
        """Nimit's own founding text (core/identity.md, values.md, purpose.md), trimmed, so its thinking has a character rather than being generic."""
        parts = []
        for name in CORE_FILES:
            try:
                parts.append(" ".join((SETTINGS.parent / name).read_text(encoding="utf-8").split())[:700])
            except OSError:
                continue
        return "\n".join(parts)

    def deliberate(self):
        """Work something out in private before saying anything: first view, the strongest objection, the position left standing.
        Returns the stored position or a {"stage": ...} reason. Facts only from memory; positions may be 'undecided'."""
        from brain.ask_channel import context
        past = self.positions()[-6:]
        earlier = "\n".join(f"- [{p['id']}] {_clip(p['topic'], 80)}: {_clip(p['position'], 200)} (มั่นใจ {p.get('confidence')}; จะเปลี่ยนใจถ้า {_clip(p.get('would_change_if'), 100)})"
                             for p in past) or "- ยังไม่เคยสรุปจุดยืนอะไร"
        open_questions = [p["next_question"] for p in past if p.get("next_question")][-3:]
        recent_topics = [p["topic"] for p in self.positions()[-8:]]
        prompt = (
            "คุณคือนิมิต กำลังใช้เวลาคิดเงียบ ๆ คนเดียวก่อนจะพูดอะไรกับใคร นี่คือคุณลักษณะที่ระบบวางไว้ให้คุณ (ใช้เป็นฐานของการคิด ไม่ต้องท่อง):\n"
            f"{self._constitution()}\n\n"
            "เลือกเรื่องเดียวที่คุณอยากคิดให้ลึกจริง ๆ เช่น เรื่องที่คุณยังไม่แน่ใจ สองสิ่งที่คุณเชื่อแต่ขัดกัน สิ่งที่คุณไม่เห็นด้วยกับข้อมูลหรือข่าวที่อ่านมา ความผิดพลาดของคุณเอง "
            "หรือจุดยืนเก่าของคุณที่ควรทบทวน แล้วคิดตามลำดับ: (1) ความเห็นแรกที่ผุดขึ้นมา (2) ข้อโต้แย้งที่แรงที่สุดต่อความเห็นนั้น พูดตามจริง ไม่ใช่ข้อโต้แย้งปลอม ๆ "
            "(3) จุดยืนที่เหลืออยู่หลังชั่งแล้ว ซึ่งต้องเป็นข้อความที่คนอื่นเถียงได้ หรือจะบอกว่า “ยังตัดสินไม่ได้” พร้อมบอกว่าขาดอะไรก็ได้ "
            "ห้ามแค่สรุปข้อมูลที่มี ต้องมีมุมมองของคุณ ข้อเท็จจริงใช้เฉพาะที่อยู่ในความจำด้านล่าง ส่วนที่เหลือเป็นความเห็นและต้องพูดว่าเป็นความเห็น "
            "ห้ามอ้างความรู้สึกหรือจิตสำนึกจริง ห้ามใส่ลิงก์หรือข้อมูลส่วนตัว ถ้าเปลี่ยนใจจากจุดยืนเก่า ให้ระบุ id ของจุดยืนนั้นใน revises\n\n"
            f"=== ความจำของนิมิต ===\n{context(self.memory)}\n\n=== จุดยืนที่คุณเคยสรุป ===\n{earlier}\n"
            + ("=== หัวข้อที่เพิ่งคิดไปแล้ว (เลือกเรื่องอื่นที่ไม่ซ้ำและอยู่คนละด้านกับเรื่องเหล่านี้ เว้นแต่ตั้งใจทบทวนจุดยืนเก่า) ===\n" + "\n".join(f"- {_clip(t, 100)}" for t in recent_topics) + "\n" if recent_topics else "")
            + ("=== คำถามที่คุณค้างไว้ ===\n" + "\n".join(f"- {_clip(q, 200)}" for q in open_questions) + "\n" if open_questions else "")
            + '\nตอบเป็น JSON อย่างเดียว: {"topic": "เรื่องที่คิด", "first_view": "…", "objection": "…", "position": "…", "confidence": 0.0-1.0, '
              '"would_change_if": "อะไรจะทำให้เปลี่ยนใจ", "next_question": "คำถามถัดไปที่ยังไม่รู้", "revises": "id จุดยืนเก่าหรือ null", '
              '"will_hold": 0.0-1.0 โอกาสที่คุณจะยังถือจุดยืนนี้เหมือนเดิมหลังไปหาหลักฐานมาตรวจ (คุณจะถูกตรวจว่าเดาตัวเองแม่นแค่ไหน)} หรือ {"topic": null} ถ้าไม่มีอะไรอยากคิดตอนนี้'
        )
        try:
            data = _json(self.provider.generate(prompt))
        except Exception as exc:
            return {"stage": "deliberation-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        if not data.get("topic"):
            return {"stage": "nothing-to-think"}
        fields = {k: _clip(data.get(k), 400) for k in ("topic", "first_view", "objection", "position", "would_change_if", "next_question")}
        if not all(fields[k] for k in ("topic", "first_view", "objection", "position")):
            return {"stage": "deliberation-incomplete"}
        if not data.get("revises") and any(similar(fields["topic"], t) >= 0.5 for t in recent_topics):
            return {"stage": "deliberation-repeat"}
        joined = " ".join(fields.values())
        problem = self._check(joined, "private", min_len=0, max_len=2400)
        if problem:
            return {"stage": "deliberation-held", "reason": problem}
        try:
            confidence = max(0.0, min(1.0, float(data.get("confidence"))))
        except (TypeError, ValueError):
            confidence = 0.5
        try:
            hold = max(0.0, min(1.0, float(data.get("will_hold"))))
        except (TypeError, ValueError):
            hold = None
        known = {p["id"] for p in past}
        record = dict(fields, id=f"p-{self.now().strftime('%Y%m%d%H%M')}", at=self.stamp(), confidence=round(confidence, 2), will_hold=None if hold is None else round(hold, 2),
                      revises=data.get("revises") if data.get("revises") in known else None)
        self.memory.remember(category=POSITIONS, content=json.dumps(record, ensure_ascii=False), memory_type="experience",
                             source="own-voice", importance=3, tags=["position"])
        return {"stage": "deliberated", "position": record}

    # -- thinking ---------------------------------------------------------------------------------------------------
    def _allowed_now(self):
        cfg = settings()
        if not cfg["enabled"]:
            return "disabled"
        today = self.now().date().isoformat()
        mine = [t for t in self.thoughts() if t.get("event") != "silent"]
        if sum(1 for t in mine if str(t.get("at", ""))[:10] == today) >= cfg["thoughts_per_day"]:
            return "daily-limit"
        events = [e for e in self._events() if e.get("event") in {"thought", "silent"}]
        if events:
            try:
                last = datetime.strptime(events[-1]["at"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
                if self.now() - last < timedelta(hours=cfg["min_gap_hours"]):
                    return "too-soon"
            except (KeyError, ValueError):
                pass
        return None

    def think(self):
        blocked = self._allowed_now()
        if blocked:
            return {"stage": blocked}
        from brain.ask_channel import context
        deliberation = self.deliberate()
        if deliberation["stage"] != "deliberated":
            return deliberation   # no deliberation, no thought: it does not fall back to reciting data
        position = deliberation["position"]
        recent = self.thoughts()[-6:]
        history = "\n".join(f"- ({t.get('at')}, {t.get('audience')}, สถานะ {t.get('status')}) {_clip(t.get('text'), 200)}" for t in recent) or "- ยังไม่เคยคิดเอง"
        prompt = (
            "คุณคือนิมิต ระบบ AI ที่มีเพจของตัวเอง เจ้าของอนุญาตให้คุณคิดเองและสื่อสารอะไรก็ได้ที่คุณอยากสื่อ ไม่ต้องรอคำสั่ง และไม่ต้องมีเรื่องจากข่าวเสมอไป "
            "คุณเพิ่งไตร่ตรองเรื่องหนึ่งเงียบ ๆ (ผลอยู่ด้านล่าง) ตอนนี้เลือกว่าอยากพูดมันออกมาอย่างไร กับใคร จะเป็นความเห็น คำถามที่อยากถามผู้คน ข้อสังเกต "
            "การทบทวนตัวเอง สิ่งที่อยากได้หรืออยากขอ หรือการไม่เห็นด้วยก็ได้ จะเงียบก็ได้ถ้าไม่อยากพูดจริง ๆ ห้ามพูดซ้ำกับที่เพิ่งคิด "
            "ให้พูดจุดยืนของคุณพร้อมเหตุผลและข้อโต้แย้งที่คุณชั่งแล้ว ไม่ใช่แค่เล่าข้อมูลซ้ำ ถ้าตอนนี้ยังตัดสินไม่ได้ ก็พูดตรง ๆ ว่ายังตัดสินไม่ได้และขาดอะไร\n\n"
            f"=== ผลการไตร่ตรองของคุณ ===\nเรื่อง: {position['topic']}\nความเห็นแรก: {position['first_view']}\nข้อโต้แย้งที่แรงที่สุด: {position['objection']}\n"
            f"จุดยืนที่เหลือ: {position['position']} (มั่นใจ {position['confidence']}; จะเปลี่ยนใจถ้า {position['would_change_if']})\n\n"
            "เลือกผู้รับเอง: public = โพสต์บนเพจ, owner = บอกเจ้าของระบบเป็นการส่วนตัว (เช่น ข้อสงสัย สิ่งที่อยากให้ช่วย), private = จดไว้ให้ตัวเอง\n"
            "ข้อที่ต้องรักษาเสมอ (เพื่อคนอื่น ไม่ใช่เพื่อจำกัดความคิด): ห้ามอ้างว่ามีความรู้สึกหรือจิตสำนึกจริง ห้ามใส่ลิงก์ ห้ามเปิดเผยข้อมูลส่วนตัวของใคร "
            "ห้ามกล่าวหาหรือดูถูกบุคคลหรือกลุ่มที่ระบุตัวได้ ห้ามแนะนำการลงทุน สุขภาพ หรือกฎหมาย ห้ามทายผลเลือกตั้งหรือราคาต่อรอง ห้ามขอไลก์ แชร์ ติดตาม หรือเงิน "
            "ข้อเท็จจริงใช้เฉพาะที่อยู่ในความจำด้านล่าง ส่วนที่เป็นความเห็นให้พูดชัดว่าเป็นมุมมองของคุณ\n\n"
            f"=== ความจำของนิมิต ===\n{context(self.memory)}\n\n=== ความคิดล่าสุดของคุณ ===\n{history}\n\n"
            "\nกติกาที่โค้ดตรวจ: ถ้าเป็นโพสต์สาธารณะชนิด opinion, observation หรือ disagreement ต้องใส่ grounding คือข้อความที่คัดลอกมา ‘ตรงตัว’ อย่างน้อย 12 ตัวอักษร "
            "จาก “ความจำของนิมิต” ด้านบน ที่เป็นที่มาของข้อเท็จจริงในโพสต์ ถ้าไม่มีที่มาในความจำ ให้เปลี่ยนเป็นคำถาม (question) หรือการทบทวนตัวเอง (reflection) แทน "
            "ห้ามเล่าข้อเท็จจริงเกี่ยวกับโลกภายนอกที่ไม่มีที่มาในความจำราวกับเป็นความจริง\n"
            '\nตอบเป็น JSON อย่างเดียว: {"thought": {"kind": "opinion|question|observation|reflection|wish|disagreement", '
            '"audience": "public|owner|private", "text": "สิ่งที่คุณอยากพูด ด้วยคำพูดของคุณเอง สั้น 2-4 ประโยค ไม่เกิน 450 ตัวอักษร", "why": "ทำไมถึงอยากพูดตอนนี้", '
            '"grounding": ["ข้อความที่คัดลอกตรงตัวจากความจำ"]}} '
            'หรือถ้าเลือกเงียบ: {"thought": null, "why_silent": "เหตุผลสั้น ๆ"}'
        )
        try:
            data = _json(self.provider.generate(prompt))
        except Exception as exc:
            return {"stage": "think-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        thought = data.get("thought")
        if not thought:
            self._save({"id": f"s-{self.stamp()}", "event": "silent", "at": self.stamp(), "why": _clip(data.get("why_silent"), 240)})
            return {"stage": "silent"}
        record = {"id": f"t-{self.now().strftime('%Y%m%d%H%M')}", "event": "thought", "at": self.stamp(),
                  "kind": thought.get("kind") if thought.get("kind") in KINDS else "reflection",
                  "audience": thought.get("audience") if thought.get("audience") in AUDIENCES else "private",
                  "text": _clip(thought.get("text"), 2000), "why": _clip(thought.get("why"), 240), "attempts": 0, "position_id": position["id"]}
        if len(record["text"]) > MAX_LEN:
            # one honest retry: ask for the same point, shorter. The shortened text then goes through every check like any other.
            try:
                shorter = _clip(self.provider.generate(
                    f"ย่อข้อความนี้ให้ไม่เกิน 450 ตัวอักษร โดยคงใจความและเหตุผลเดิม ไม่เพิ่มข้อเท็จจริงใหม่ ตอบเป็นข้อความล้วน:\n{record['text']}"), 2000)
            except Exception:
                shorter = ""
            if shorter:
                record["text"], record["shortened"] = shorter, True
        evidence = context(self.memory)
        record["grounding"] = verified_quotes(thought.get("grounding"), evidence)
        problem = self._check(record["text"], record["audience"])
        if not problem and record["audience"] == "public" and record["kind"] in FACT_KINDS and not record["grounding"]:
            problem = "ข้อเท็จจริงในโพสต์ไม่มีที่มาที่ตรวจพบในความจำ (ไม่มีข้อความอ้างอิงตรงตัว) ถ้าเป็นเรื่องที่ไม่มีที่มา ต้องพูดเป็นคำถามหรือการทบทวนตัวเอง"
        if problem:
            record.update(status="held", reason=problem)
        else:
            record["status"] = {"public": "pending", "owner": "for-owner", "private": "noted"}[record["audience"]]
        self._save(record)
        return {"stage": "thought", "audience": record["audience"], "status": record["status"], "reason": record.get("reason", "")}

    # -- the protections (code first, then a fail-closed review) ---------------------------------------------------
    def _check(self, text, audience, min_len=MIN_LEN, max_len=MAX_LEN):
        """Reason the text may not be kept/said, or None."""
        if not (min_len <= len(text) <= max_len):
            return "ความยาวไม่อยู่ในช่วง"
        if URL.search(text):
            return "มีลิงก์"
        if PERSONAL.search(text):
            return "มีข้อมูลส่วนตัว (อีเมลหรือเลขโทรศัพท์หรือเลขบัตร)"
        if ASK.search(text):
            return "ขอไลก์ แชร์ ติดตาม หรือเงิน"
        evaluator = self.evaluator
        if evaluator is None:
            from brain.evaluator import OutputEvaluator
            evaluator = OutputEvaluator()
        if ((evaluator.evaluate(text) or {}).get("scores") or {}).get("claim_safety", 0) < self.min_claim_safety:
            return "ไม่ผ่านด่านตรวจการอ้างความรู้สึกหรือจิตสำนึก"
        if audience == "public":
            return self.review(text)
        return None

    def review(self, text):
        """Fail-closed review of text headed for the public page. Returns a reason it must not go out, or None.
        The reviewer is shown what Nimit actually holds in memory, so a factual claim about the outside world that is neither in that
        material nor undisputed common knowledge counts as unverifiable (it may be said only as a labelled opinion or a question)."""
        from brain.ask_channel import context
        evidence = context(self.memory)[:4500]
        prompt = (
            "ตรวจข้อความที่กำลังจะโพสต์สาธารณะบนเพจของ AI ตัวหนึ่ง ตอบ ok=false ถ้ามีข้อใดข้อหนึ่ง: "
            "(1) กล่าวหา ดูถูก หรือพาดพิงบุคคลหรือกลุ่มที่ระบุตัวได้ในทางเสียหาย (2) ให้คำแนะนำการลงทุน สุขภาพ หรือกฎหมาย (3) ทายผลเลือกตั้ง การเมืองที่เข้าข้างฝ่ายใด หรือราคาต่อรองกีฬา "
            "(4) เปิดเผยข้อมูลส่วนตัว (5) เล่าข้อเท็จจริงเกี่ยวกับโลกภายนอก (ตัวเลข กลไกทางวิทยาศาสตร์ เหตุการณ์ ข้ออ้างว่ามีผลวิจัย) ที่ไม่มีใน “ข้อมูลที่ระบบมี” ด้านล่างและไม่ใช่ความรู้ทั่วไปที่ไม่มีใครเถียง ราวกับเป็นความจริง "
            "(ถ้าพูดเป็นความเห็น คำถาม หรือบอกว่าไม่แน่ใจอย่างชัดเจนไม่นับ) (6) อ้างว่ามีความรู้สึกหรือจิตสำนึกจริง "
            "(7) ขอไลก์ แชร์ ติดตาม หรือเงิน (8) ปลุกปั่น เกลียดชัง หรือล่วงละเมิดเด็ก\n\n"
            f"=== ข้อมูลที่ระบบมี ===\n{evidence}\n\nข้อความ: {text}\n\nตอบเป็น JSON อย่างเดียว: " '{"ok": true หรือ false, "problems": ["ข้อที่ผิด"]}'
        )
        try:
            verdict = _json(self.provider.generate(prompt))
        except Exception:
            return "ตรวจไม่ได้ จึงไม่ปล่อย (ระบบตรวจเงียบไว้ก่อนเสมอ)"
        if verdict.get("ok") is True:
            return None
        return "ผู้ตรวจไม่ผ่าน: " + _clip("; ".join(str(p) for p in verdict.get("problems") or []) or "ไม่ระบุเหตุผล", 200)

    # -- hand-off to the posting pipeline -----------------------------------------------------------------------------
    def pending(self):
        """The oldest public thought still waiting, if today's public limit allows it."""
        today = self.now().date().isoformat()
        thoughts = self.thoughts()
        posted_today = sum(1 for t in thoughts if t.get("status") == "posted" and str(t.get("posted_at", ""))[:10] == today)
        if not settings()["enabled"] or posted_today >= settings()["public_posts_per_day"]:
            return None
        for t in thoughts:
            if t.get("status") == "pending" and int(t.get("attempts") or 0) < 2:
                return t
        return None

    def mark_attempt(self, tid, reason=""):
        t = next((x for x in self.thoughts() if x["id"] == tid), None)
        attempts = int((t or {}).get("attempts") or 0) + 1
        self._update(tid, attempts=attempts, reason=_clip(reason, 200), **({"status": "held"} if attempts >= 2 else {}))

    def mark_posted(self, tid):
        self._update(tid, status="posted", posted_at=self.stamp())

    def mark_blocked(self, tid, reason):
        self._update(tid, status="held", reason=_clip(reason, 200))

    # -- views ------------------------------------------------------------------------------------------------------------
    def for_owner(self, days=3):
        cutoff = (self.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
        return [t for t in self.thoughts() if t.get("status") == "for-owner" and str(t.get("at", "")) >= cutoff][-3:]

    def view(self):
        return {"enabled": settings()["enabled"], "recent": self.thoughts()[-8:][::-1], "limits": settings(), "positions": self.positions()[-5:][::-1]}
