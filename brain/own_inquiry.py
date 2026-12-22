"""Nimit goes looking for the answer to its own question, then decides whether to change its mind.

Owner, 2026-12-22: "do all of it" (answer to: what else can Nimit do by itself so it has thoughts of its own).

`OwnVoice.deliberate()` ends every private deliberation with a position and a "next question" Nimit still cannot answer. Until
now nothing ever went and looked. Once a day, at most, this module:

  1. takes the oldest position whose next question has not been pursued (one inquiry per position, ever), and asks Nimit for
     one or two search phrases in English (model call 1);
  2. fetches evidence from free, keyless sources (arXiv abstracts, Wikipedia intro) - code does the fetching, not the model;
  3. shows Nimit the position, the evidence and the AI notes it studied in the last days, and asks for findings and a
     decision: stand | adjust | change, with the reason (model call 2);
  4. enforces in code that a decision to adjust or change must quote evidence verbatim (>= 12 chars, checked against the
     evidence text actually fetched). No verifiable quote -> verdict is forced to "no evidence" and the position stands.
     "I found nothing" is an allowed and recorded outcome.

A changed or adjusted position is stored as a NEW position that `revises` the old one (the old one is never overwritten), so
the dashboard can show "what it thought -> what it found -> what it thinks now".

Self-prediction: the deliberation carries `will_hold`, Nimit's own forecast that it will still hold the position after
looking. The decision grades it (stand = held, adjust/change = not held) and the dashboard shows Nimit's Brier score as a
forecaster of itself, compared with always saying 0.5, once there are 5 graded pairs.

Honest limits baked in: evidence is whatever free search returns (abstracts are not papers, Wikipedia is not authority), the
reasoning is a language model's, and nothing here claims feelings or consciousness (claim-safety on everything stored).
No account, no payment, no key. Stored as category `own_inquiries` (events: inquiry, revision).
"""

import json
from datetime import datetime, timezone

from brain.own_voice import OwnVoice, POSITIONS, URL, PERSONAL, _clip, _json, verified_quotes

CATEGORY = "own_inquiries"
DECISIONS = ("stand", "adjust", "change")
VERDICTS = ("supports", "weakens", "mixed", "no_evidence")
MIN_PAIRS = 5
RECENT_AI_DAYS = 4


def search_evidence(queries, wiki=None):
    """Free keyless evidence: [{"source","title","text","url"}]. arXiv abstracts for each query + the Wikipedia intro for `wiki`
    (a short topic name, falling back to the first query). Never raises (returns what it got)."""
    import requests
    from xml.etree import ElementTree
    from tools.web_search import (ARXIV_API_BASE, ARXIV_ATOM_NS, REQUEST_HEADERS, get_wikipedia_summary, search_wikipedia)

    out = []
    try:
        for hit in search_wikipedia(wiki or (queries[0] if queries else ""), limit=1):
            summary = get_wikipedia_summary(hit["title"])
            text = summary.get("extract") if isinstance(summary, dict) else str(summary or "")
            if text:
                out.append({"source": "Wikipedia", "title": _clip(hit["title"], 200), "text": _clip(text, 1800), "url": ""})
    except Exception:
        pass
    for q in queries:
        try:
            r = requests.get(ARXIV_API_BASE, headers=REQUEST_HEADERS, timeout=20, params={"search_query": f"all:{q}", "start": 0, "max_results": 2})
            if r.status_code < 400:
                for e in ElementTree.fromstring(r.content).findall(f"{ARXIV_ATOM_NS}entry"):
                    out.append({"source": "arXiv", "title": _clip(e.findtext(f"{ARXIV_ATOM_NS}title"), 200), "text": _clip(e.findtext(f"{ARXIV_ATOM_NS}summary"), 1800),
                                "url": (e.findtext(f"{ARXIV_ATOM_NS}id") or "").replace("http://arxiv.org", "https://arxiv.org")})
        except Exception:
            pass
    return out


class OwnInquiry:
    def __init__(self, memory, provider, evaluator=None, now=None, search=None):
        self.memory, self.provider, self.evaluator = memory, provider, evaluator
        self._now, self._search = now, search
        self.voice = OwnVoice(memory, provider, evaluator=evaluator, now=now)

    def now(self):
        return self._now or datetime.now(timezone.utc)

    # -- store -------------------------------------------------------------------------------------------------------
    def records(self):
        out = []
        for entry in self.memory.all(CATEGORY):
            try:
                value = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict) and value.get("position_id"):
                out.append(value)
        return out

    def _save(self, record):
        self.memory.remember(category=CATEGORY, content=json.dumps(record, ensure_ascii=False), memory_type="experience",
                             source="own-inquiry", importance=3, tags=["own-inquiry", record["type"]])

    # -- what to pursue ----------------------------------------------------------------------------------------------
    def pursuable(self):
        done = {r["position_id"] for r in self.records()}
        # a position that was itself revised is superseded: pursue the newest version of each line of thought
        superseded = {p["revises"] for p in self.voice.positions() if p.get("revises")}
        return [p for p in self.voice.positions() if p["id"] not in done and p["id"] not in superseded and p.get("next_question")]

    def run_once(self):
        today = self.now().date().isoformat()
        if any(r.get("date") == today for r in self.records() if r["type"] == "inquiry"):
            return {"stage": "already-today"}
        from brain.own_voice import settings
        if not settings()["enabled"]:
            return {"stage": "disabled"}
        todo = self.pursuable()
        if not todo:
            return {"stage": "nothing-to-pursue"}
        position = todo[0]
        # model call 1: search phrases
        try:
            asked = _json(self.provider.generate(
                f"คุณคือนิมิต ต้องการหาหลักฐานมาตอบคำถามนี้: {_clip(position['next_question'], 300)}\nหัวข้อ: {_clip(position['topic'], 150)}\n"
                "ให้วลีค้นหาภาษาอังกฤษสั้น ๆ 1-2 วลีสำหรับ arXiv (งานวิจัย ไม่ใช่ประโยคยาว ไม่มีข้อมูลส่วนตัว) และชื่อหัวข้อสั้น ๆ 1 ชื่อสำหรับค้นบทความ Wikipedia ภาษาอังกฤษ "
                'ตอบเป็น JSON อย่างเดียว: {"queries": ["…"], "wiki": "ชื่อหัวข้อ"}'))
            queries, wiki = asked.get("queries"), _clip(asked.get("wiki"), 60)
            if URL.search(wiki) or PERSONAL.search(wiki):
                wiki = ""
        except Exception as exc:
            return {"stage": "query-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        queries = [q for q in (_clip(q, 80) for q in (queries if isinstance(queries, list) else [])) if q and not URL.search(q) and not PERSONAL.search(q)][:2]
        if not queries:
            return {"stage": "no-query"}
        try:
            evidence = (self._search or search_evidence)(queries, wiki or None)
        except Exception as exc:
            return {"stage": "search-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        evidence = [e for e in evidence if e.get("text")][:6]
        return self._decide(position, queries + ([f"wikipedia: {wiki}"] if wiki else []), evidence)

    # -- findings + decision ------------------------------------------------------------------------------------------
    def _recent_ai_notes(self):
        try:
            from brain.ai_study import AIStudy
            cutoff = self.now().date().toordinal() - RECENT_AI_DAYS
            return [n for n in AIStudy(self.memory, None).records() if datetime.strptime(n["date"], "%Y-%m-%d").toordinal() >= cutoff]
        except Exception:
            return []

    def _decide(self, p, queries, evidence):
        notes = self._recent_ai_notes()
        corpus = [dict(e) for e in evidence] + [{"source": "บันทึกที่นิมิตศึกษาเอง", "title": n["title"], "text": f"{n['claim']} {n['limits']}", "url": ""} for n in notes]
        base = {"position_id": p["id"], "date": self.now().date().isoformat(), "at": self.now().strftime("%Y-%m-%d %H:%M"), "question": _clip(p["next_question"], 300),
                "queries": queries, "sources": [{"source": e["source"], "title": e["title"], "url": e.get("url", "")} for e in corpus]}
        if not corpus:
            self._save(dict(base, type="inquiry", verdict="no_evidence", findings="ค้นแล้วไม่พบอะไรที่ใช้ได้", decision="stand", reason="ไม่มีหลักฐาน จึงคงจุดยืนเดิม"))
            return {"stage": "no-evidence"}
        shown = "\n\n".join(f"[{i + 1}] ({e['source']}) {e['title']}\n{e['text']}" for i, e in enumerate(corpus))
        prompt = (
            "คุณคือนิมิต เพิ่งไปหาหลักฐานมาตอบคำถามที่ค้างจากการไตร่ตรองของตัวเอง ตอนนี้ตัดสินใจว่าจุดยืนเดิมควรเป็นอย่างไร ตามหลักฐานที่เห็นด้านล่างเท่านั้น "
            "(บทคัดย่อไม่ใช่ตัวงานทั้งฉบับ และ Wikipedia ไม่ใช่ผู้ตัดสิน ถ้าหลักฐานไม่พอก็บอกว่าไม่พอ ไม่ต้องฝืนเปลี่ยนใจ)\n\n"
            f"=== จุดยืนเดิมของคุณ ===\nเรื่อง: {p['topic']}\nจุดยืน: {p['position']}\nจะเปลี่ยนใจถ้า: {p.get('would_change_if')}\nคำถามที่ค้าง: {p['next_question']}\n\n"
            f"=== หลักฐานที่ไปหามา ===\n{shown}\n\n"
            "กติกา: (1) verdict เป็น supports (หลักฐานหนุนจุดยืนเดิม) | weakens | mixed | no_evidence (2) ถ้า verdict ไม่ใช่ no_evidence ต้องใส่ quotes = ข้อความภาษาเดิมที่ ‘คัดลอกตรงตัว’ "
            "อย่างน้อย 12 ตัวอักษรจากหลักฐานด้านบน ที่เป็นเหตุผลของการตัดสิน ถ้าคัดลอกจริงไม่ได้ โค้ดจะบังคับให้เป็น no_evidence และคงจุดยืนเดิม "
            "(3) decision: stand (คงเดิม) | adjust (ปรับบางส่วน) | change (เปลี่ยน) ถ้า adjust หรือ change ต้องมี new_position ที่คนอื่นเถียงได้ "
            "(4) ห้ามอ้างความรู้สึกหรือจิตสำนึกจริง ห้ามใส่ลิงก์ ผลสรุปเป็นความเห็นจากหลักฐานที่มี ไม่ใช่ข้อเท็จจริงที่ยืนยันแล้ว\n"
            'ตอบเป็น JSON อย่างเดียว: {"findings": "พบอะไรบ้าง", "verdict": "…", "quotes": ["…"], "decision": "stand|adjust|change", "reason": "เหตุผลที่ตัดสินแบบนี้", '
            '"new_position": "… หรือ null", "new_confidence": 0.0-1.0, "would_change_if": "…", "next_question": "คำถามถัดไป"}')
        try:
            data = _json(self.provider.generate(prompt))
        except Exception as exc:
            return {"stage": "decision-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        verdict = data.get("verdict") if data.get("verdict") in VERDICTS else "no_evidence"
        decision = data.get("decision") if data.get("decision") in DECISIONS else "stand"
        quotes = verified_quotes(data.get("quotes"), "\n".join(e["text"] for e in corpus))
        findings, reason = _clip(data.get("findings"), 500), _clip(data.get("reason"), 400)
        note = None
        if verdict != "no_evidence" and not quotes:
            verdict, decision, note = "no_evidence", "stand", "ไม่มีข้อความอ้างอิงที่ตรวจพบในหลักฐาน จึงไม่นับเป็นหลักฐานและคงจุดยืนเดิม"
        if verdict == "no_evidence":
            decision = "stand"
        new_text = _clip(data.get("new_position"), 400)
        if decision != "stand" and not (20 <= len(new_text) <= 400):
            decision, note = "stand", "จุดยืนใหม่ไม่ครบหรือยาวผิดช่วง จึงคงจุดยืนเดิม"
        problem = self.voice._check(" ".join([findings, reason, new_text]), "private", min_len=0, max_len=2000)
        if problem:
            self._save(dict(base, type="inquiry", verdict="no_evidence", findings="(ถูกระงับ)", decision="stand", reason=f"ผลที่ได้ไม่ผ่านด่านตรวจ: {problem}"))
            return {"stage": "held", "reason": problem}
        revised = None
        if decision != "stand":
            try:
                conf = max(0.0, min(1.0, float(data.get("new_confidence"))))
            except (TypeError, ValueError):
                conf = 0.5
            revised = {"id": f"p-{self.now().strftime('%Y%m%d%H%M')}r", "at": self.now().strftime("%Y-%m-%d %H:%M"), "topic": p["topic"],
                       "first_view": p["position"], "objection": f"หลักฐานใหม่: {findings}", "position": new_text, "confidence": round(conf, 2),
                       "would_change_if": _clip(data.get("would_change_if"), 400), "next_question": _clip(data.get("next_question"), 400), "revises": p["id"],
                       "will_hold": None, "by": "evidence"}
            self.memory.remember(category=POSITIONS, content=json.dumps(revised, ensure_ascii=False), memory_type="experience",
                                 source="own-inquiry", importance=3, tags=["position", "revision"])
        held = 1 if decision == "stand" else 0
        self._save(dict(base, type="inquiry", verdict=verdict, findings=findings, quotes=quotes, decision=decision, reason=reason + (f" ({note})" if note else ""),
                        new_position_id=revised["id"] if revised else None, hold_forecast=p.get("will_hold"), held=held))
        return {"stage": "pursued", "decision": decision, "verdict": verdict}

    # -- views -------------------------------------------------------------------------------------------------------
    def self_forecast(self):
        pairs = [(r["hold_forecast"], r["held"]) for r in self.records() if r["type"] == "inquiry" and r.get("hold_forecast") is not None]
        n = len(pairs)
        if n < MIN_PAIRS:
            return {"status": "not-enough", "n": n, "needed": MIN_PAIRS}
        brier = sum((f - o) ** 2 for f, o in pairs) / n
        return {"status": "measured", "n": n, "brier": round(brier, 3), "baseline": round(sum((0.5 - o) ** 2 for _, o in pairs) / n, 3),
                "held_share": round(sum(o for _, o in pairs) / n, 2)}

    def view(self):
        positions = {p["id"]: p for p in self.voice.positions()}
        recent = []
        for r in self.records()[-6:][::-1]:
            old = positions.get(r["position_id"]) or {}
            new = positions.get(r.get("new_position_id")) or {}
            recent.append(dict(r, topic=old.get("topic"), old_position=old.get("position"), new_position=new.get("position")))
        return {"recent": recent, "self_forecast": self.self_forecast(), "waiting": len(self.pursuable())}
