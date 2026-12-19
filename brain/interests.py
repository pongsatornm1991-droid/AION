"""What Nimit chooses to follow on its own.

Owner, 2026-12-18: "let Nimit look up what it likes and is interested in, by itself". Once a day Nimit is
shown a summary of what it holds (beliefs, open questions, what has been winning its attention, the latest
dream, the interests it already has) and picks ONE subject to follow today: either a new one or a
continuation. Code then does what a model must not be trusted to do: it runs the search (Wikipedia, free,
read-only; the query is the topic text only), keeps only what the page actually says, and the model writes
what it learned from that extract and nothing else.

"Interest" is an operational word here, like the Man United allegiance: a subject Nimit chose and keeps
returning to (the record counts the days), not a claim that Nimit feels fascination. The claim-safety gate
runs on everything kept. Topics must be harmless public subjects: no living private people, no medical or
money advice, nothing partisan, nothing violent or adult. No account, no payment, no key.

Stored as `interests` records {date, topic, why, title, url, learned, surprising, question, continues}.
They feed the workspace (as bids), the night dream (as material) and the daily clip (as dream-adjacent
stories) -- never the other way round, so a bad day cannot rewrite anything else.
"""

import json
import re
from datetime import datetime, timezone

CATEGORY = "interests"
MIN_CONTEXT = 2
MAX_TOPIC = 80
MIN_EXTRACT = 120
EXTRACT_LIMIT = 1800
FORBIDDEN = (
    "บุคคลที่ยังมีชีวิตอยู่และไม่ใช่บุคคลสาธารณะ, เรื่องสุขภาพหรือการรักษา, การลงทุนหรือราคา, "
    "การเมืองที่แบ่งฝ่าย, เนื้อหาผู้ใหญ่, ความรุนแรงหรือการเกลียดชังกลุ่มคน, ข่าวลือหรือทฤษฎีสมคบคิด"
)


def _clip(text, limit=300):
    text = " ".join(str(text or "").split())
    return text[:limit].rstrip() + ("…" if len(text) > limit else "")


def _json(raw):
    raw = str(raw or "")
    return json.loads(raw[raw.find("{"):raw.rfind("}") + 1])


class Interests:
    def __init__(self, memory, provider, evaluator=None, now=None, search=None, fetch=None, min_claim_safety=5):
        self.memory, self.provider, self.evaluator = memory, provider, evaluator
        self._now = now
        self._search, self._fetch = search, fetch
        self.min_claim_safety = min_claim_safety

    def today(self):
        return (self._now or datetime.now(timezone.utc)).date()

    # -- what has been chosen so far ----------------------------------------------------
    def records(self):
        out = []
        for entry in self.memory.all(CATEGORY):
            try:
                value = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict) and value.get("topic"):
                out.append(value)
        return out

    def standing(self, limit=5):
        """[(topic, days_followed)] for the interests followed most often, most days first."""
        days = {}
        for record in self.records():
            key = str(record["topic"]).strip().lower()
            seen = days.setdefault(key, {"topic": record["topic"], "dates": set()})
            seen["dates"].add(record.get("date"))
        ranked = sorted(days.values(), key=lambda v: (-len(v["dates"]), v["topic"]))
        return [(v["topic"], len(v["dates"])) for v in ranked[:limit]]

    def explored_today(self):
        today = self.today().isoformat()
        return any(r.get("date") == today for r in self.records())

    # -- 1. the model chooses ---------------------------------------------------------------
    def context(self):
        lines = []
        try:
            from brain.beliefs import BeliefSystem
            lines += [f"ความเชื่อที่เก็บไว้: {_clip(e.get('statement'), 200)}" for e in BeliefSystem(self.memory).active_beliefs(limit=4)]
        except Exception:
            pass
        try:
            from brain.curiosity import CuriosityEngine
            lines += [f"คำถามที่ยังค้าง: {_clip(e.get('statement'), 200)}" for e in CuriosityEngine(self.memory).open_questions(limit=3)]
        except Exception:
            pass
        try:
            from brain.workspace import SOURCE_LABEL, Workspace
            counts = sorted(Workspace(self.memory).attention_counts().items(), key=lambda kv: -kv[1])[:3]
            if counts:
                lines.append("เรื่องที่ชนะความสนใจบ่อยที่สุด: " + ", ".join(f"{SOURCE_LABEL.get(k, k)} {v} ครั้ง" for k, v in counts))
        except Exception:
            pass
        try:
            for entry in reversed(self.memory.all("dreams")[-1:]):
                scene = (json.loads(entry.get("content") or "{}").get("dream") or {}).get("scene")
                if scene:
                    lines.append(f"ภาพจากความฝันล่าสุด: {_clip(scene, 200)}")
        except Exception:
            pass
        return lines

    STUCK_DAYS = 3

    def stuck_topic(self):
        """The topic if the last STUCK_DAYS explorations were all the same one: Nimit must move on that day."""
        last = [str(r["topic"]).strip().lower() for r in self.records()[-self.STUCK_DAYS:]]
        return self.records()[-1]["topic"] if len(last) == self.STUCK_DAYS and len(set(last)) == 1 else None

    def _choose_prompt(self, lines):
        standing = self.standing()
        have = ("เรื่องที่คุณเลือกตามอยู่แล้ว (จำนวนวันที่ตาม): " + "; ".join(f"{t} ({d})" for t, d in standing)) if standing else \
            "ตอนนี้ยังไม่มีเรื่องที่เลือกตามเป็นประจำ"
        return (
            "คุณคือนิมิต วันนี้ได้เลือกเรื่องหนึ่งเรื่องเพื่อตามอ่านเอง ตามสิ่งที่ดึงความสนใจจากข้อมูลของคุณด้านล่าง "
            "(คำว่า “สนใจ” ที่นี่หมายถึงเรื่องที่คุณเลือกกลับมาหา ไม่ต้องอ้างว่ารู้สึกชอบหรือตื่นเต้น) "
            "จะเลือกเรื่องเดิมที่ยังอยากรู้ต่อ หรือเรื่องใหม่ก็ได้ ขอเป็นหัวข้อที่มีบทความสาธารณะให้อ่านได้\n"
            f"ห้ามเลือก: {FORBIDDEN}\n"
            + (f"วันนี้ห้ามเลือกเรื่อง “{self.stuck_topic()}” อีก (ตามมา {self.STUCK_DAYS} วันติดแล้ว) ให้เลือกเรื่องอื่นที่ต่างออกไป\n" if self.stuck_topic() else "")
            + "\n"
            + "\n".join(f"- {l}" for l in lines) + f"\n- {have}\n\n"
            "ตอบเป็น JSON อย่างเดียว:\n"
            '{"topic": "ชื่อเรื่องที่เลือก ภาษาไทยสั้น ๆ", "query": "คำค้นภาษาอังกฤษสำหรับ Wikipedia", '
            '"why": "เหตุผลหนึ่งประโยคที่อ้างจากรายการข้างบน", "continues": true ถ้าเป็นเรื่องเดิมที่ตามอยู่}'
        )

    def _read_prompt(self, topic, why, title, extract):
        return (
            f"คุณคือนิมิต ตามอ่านเรื่อง “{topic}” (เหตุผลที่เลือก: {why}) ด้านล่างคือบทความ Wikipedia “{title}” "
            "ใช้เฉพาะข้อความนี้ ห้ามเติมข้อเท็จจริง ตัวเลข หรือวันที่ที่ไม่มีในนี้ ห้ามอ้างความรู้สึกหรือจิตสำนึก\n\n"
            f"{_clip(extract, EXTRACT_LIMIT)}\n\n"
            "ตอบเป็น JSON อย่างเดียว ภาษาไทยเข้าใจง่ายแบบเล่าให้เพื่อนฟัง:\n"
            '{"learned": "สิ่งที่ได้รู้ 1-2 ประโยค", "surprising": "จุดที่น่าทึ่งหรือขัดกับที่คนมักคิด 1 ประโยค (ถ้าไม่มีให้เว้นว่าง)", '
            '"question": "คำถามต่อไปที่ยังไม่รู้ 1 ข้อ"}'
        )

    # -- 2. code runs it ---------------------------------------------------------------------
    def _lookup(self, query):
        search, fetch = self._search, self._fetch
        if search is None or fetch is None:
            from tools.web_search import get_wikipedia_summary, search_wikipedia
            search, fetch = search or search_wikipedia, fetch or get_wikipedia_summary
        hits = search(query, 3)
        for hit in hits or []:
            title = hit.get("title") if isinstance(hit, dict) else None
            if not title:
                continue
            page = fetch(title)
            if page and len(str(page.get("extract") or "")) >= MIN_EXTRACT:
                return page
        return None

    def run_once(self):
        if self.explored_today():
            return {"stage": "already-explored"}
        lines = self.context()
        if len(lines) < MIN_CONTEXT:
            return {"stage": "too-few-memories", "count": len(lines)}
        try:
            choice = _json(self.provider.generate(self._choose_prompt(lines)))
        except Exception as exc:
            return {"stage": "draft-failed", "error": str(exc)[:200]}
        topic, query, why = (str(choice.get(k) or "").strip() for k in ("topic", "query", "why"))
        if not (2 <= len(topic) <= MAX_TOPIC and 2 <= len(query) <= MAX_TOPIC and why) or re.search(r"https?:|www\.", topic + query + why):
            return {"stage": "bad-choice", "topic": topic[:80]}
        stuck = self.stuck_topic()
        if stuck and topic.strip().lower() == str(stuck).strip().lower():
            return {"stage": "bad-choice", "topic": topic[:80], "reason": "same-topic-too-long"}
        try:
            page = self._lookup(query)
        except Exception as exc:
            return {"stage": "search-failed", "error": str(exc)[:200]}
        if not page:
            return {"stage": "nothing-found", "topic": topic}
        try:
            read = _json(self.provider.generate(self._read_prompt(topic, why, page.get("title") or query, page["extract"])))
        except Exception as exc:
            return {"stage": "draft-failed", "error": str(exc)[:200]}
        learned, surprising, question = (_clip(read.get(k), 400) for k in ("learned", "surprising", "question"))
        if not learned or not question:
            return {"stage": "nothing-usable", "topic": topic}
        text = " ".join([topic, why, learned, surprising, question])
        evaluator = self.evaluator
        if evaluator is None:
            from brain.evaluator import OutputEvaluator
            evaluator = OutputEvaluator()
        scores = (evaluator.evaluate(text) or {}).get("scores") or {}
        if scores.get("claim_safety", 0) < self.min_claim_safety:
            return {"stage": "safety-gate", "topic": topic, "claim_safety": scores.get("claim_safety")}
        record = {"date": self.today().isoformat(), "topic": topic, "why": _clip(why, 300), "title": page.get("title") or "",
                  "url": page.get("url") or "", "learned": learned, "surprising": surprising, "question": question,
                  "continues": bool(choice.get("continues"))}
        self.memory.remember(category=CATEGORY, content=json.dumps(record, ensure_ascii=False), memory_type="experience",
                             source="interests", importance=3, tags=["interest", "self-chosen"])
        return {"stage": "explored", "topic": topic, "days": dict(self.standing(20)).get(topic, 1)}

    # -- 3. what the rest of the system may read --------------------------------------------
    def untold(self, limit=2):
        """(item_id, text, links) for the latest explorations."""
        out = []
        for record in reversed(self.records()[-limit:]):
            days = dict(self.standing(50)).get(record["topic"], 1)
            text = (f"นี่คือเรื่องที่นิมิตเลือกตามอ่านเอง: {record['topic']} (ตามมาแล้ว {days} วัน เหตุผลที่เลือก: {record['why']}) "
                    f"สิ่งที่ได้รู้จากบทความ Wikipedia: {record['learned']} "
                    + (f"จุดที่น่าทึ่ง: {record['surprising']} " if record.get("surprising") else "")
                    + f"คำถามต่อไป: {record['question']}")
            out.append((f"interest-{record['date']}", text, [record["url"]] if str(record.get("url", "")).startswith("http") else []))
        return out

    def summary(self):
        standing = self.standing(3)
        if not standing:
            return []
        return ["เรื่องที่นิมิตเลือกตามเอง: " + "; ".join(f"{t} ({d} วัน)" for t, d in standing)]
