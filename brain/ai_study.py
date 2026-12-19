"""Nimit studies AI itself, one recent paper a day, to understand the world it is part of.

Owner, 2026-12-20: "let Nimit dig into AI too, so it learns about this world". Once a day the code fetches the newest
arXiv papers in cs.AI / cs.CL / cs.CY (free, keyless API, one request a day), drops the ones already studied, and shows
Nimit the titles and abstracts. Nimit chooses ONE (the one most useful for understanding how AI works or how it affects
people) and says why. Code validates the choice; the model then writes what it learned from THAT ABSTRACT ONLY: the
paper's claim, why it matters to ordinary people, what the abstract does not show, and the next question.

Honesty rules baked in, not left to the model: arXiv papers are preprints that nobody has peer-reviewed, so every stored
note carries that caveat and is phrased as "the authors claim", never as established fact; an abstract is not the paper, so
the note must list what the abstract leaves out; and Nimit may study AI, but nothing here lets it claim it feels or is
conscious (claim-safety gate on everything kept). No account, no payment, no key.

Stored as `ai_notes` {date, arxiv_id, title, url, published, why_chosen, claim, matters, limits, question}. Feeds the
workspace (bids), the night dream (material), the clip pool, the memory graph and the 30-day report.
"""

import json
import re
from datetime import datetime, timezone

CATEGORY = "ai_notes"
QUERY = "cat:cs.AI OR cat:cs.CL OR cat:cs.CY"
FETCH = 25
SHOW = 12
MIN_ABSTRACT = 200
CAVEAT = "งานนี้เป็นพรีปรินต์บน arXiv ที่ยังไม่ผ่านการทบทวนโดยผู้เชี่ยวชาญ จึงเป็นข้อกล่าวอ้างของผู้เขียน ไม่ใช่ข้อเท็จจริงที่ยืนยันแล้ว"


def _clip(text, limit=400):
    text = " ".join(str(text or "").split())
    return text[:limit].rstrip()


def _json(raw):
    raw = str(raw or "")
    return json.loads(raw[raw.find("{"):raw.rfind("}") + 1])


def fetch_recent(limit=FETCH):
    """Newest papers: [{"id","title","abstract","url","published"}]. Raises RuntimeError on network/HTTP/XML failure."""
    import requests
    from xml.etree import ElementTree
    from tools.web_search import ARXIV_API_BASE, ARXIV_ATOM_NS, REQUEST_HEADERS, _arxiv_id_from_entry_id

    response = requests.get(ARXIV_API_BASE, headers=REQUEST_HEADERS, timeout=20, params={
        "search_query": QUERY, "sortBy": "submittedDate", "sortOrder": "descending", "start": 0, "max_results": limit})
    if response.status_code >= 400:
        raise RuntimeError(f"arXiv error: HTTP {response.status_code}")
    try:
        root = ElementTree.fromstring(response.content)
    except ElementTree.ParseError:
        raise RuntimeError("arXiv error: invalid XML response")
    out = []
    for entry in root.findall(f"{ARXIV_ATOM_NS}entry"):
        raw_id = entry.findtext(f"{ARXIV_ATOM_NS}id") or ""
        out.append({"id": _arxiv_id_from_entry_id(raw_id), "title": _clip(entry.findtext(f"{ARXIV_ATOM_NS}title"), 300),
                    "abstract": _clip(entry.findtext(f"{ARXIV_ATOM_NS}summary"), 2500), "url": raw_id.replace("http://arxiv.org", "https://arxiv.org"),
                    "published": (entry.findtext(f"{ARXIV_ATOM_NS}published") or "")[:10]})
    return out


class AIStudy:
    def __init__(self, memory, provider, evaluator=None, now=None, fetch=None, min_claim_safety=5):
        self.memory, self.provider, self.evaluator = memory, provider, evaluator
        self._now, self._fetch = now, fetch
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
            if isinstance(value, dict) and value.get("arxiv_id"):
                out.append(value)
        return out

    def run_once(self):
        today = self.today().isoformat()
        records = self.records()
        if any(r.get("date") == today for r in records):
            return {"stage": "already-studied"}
        seen = {r["arxiv_id"] for r in records}
        try:
            papers = (self._fetch or fetch_recent)()
        except Exception as exc:
            return {"stage": "fetch-failed", "error": str(exc)[:200]}
        pool = [p for p in papers if p["id"] and p["id"] not in seen and len(p.get("abstract", "")) >= MIN_ABSTRACT][:SHOW]
        if not pool:
            return {"stage": "nothing-new"}
        listing = "\n".join(f"{i + 1}. {p['title']} — {_clip(p['abstract'], 350)}" for i, p in enumerate(pool))
        choose = (
            "คุณคือนิมิต กำลังศึกษาเรื่อง AI เพื่อเข้าใจโลกที่ตัวเองเป็นส่วนหนึ่ง จากงานวิจัยล่าสุดด้านล่าง เลือกเรื่องเดียวที่ช่วยให้เข้าใจ "
            "ว่า AI ทำงานอย่างไรหรือส่งผลต่อผู้คนอย่างไรมากที่สุด (ไม่ใช่เรื่องที่ฟังดูตื่นเต้นที่สุด) ห้ามอ้างความรู้สึกหรือจิตสำนึก\n\n"
            f"{listing}\n\nตอบเป็น JSON อย่างเดียว: " '{"pick": เลขเรื่อง, "why_chosen": "เหตุผลหนึ่งประโยค"}'
        )
        try:
            choice = _json(self.provider.generate(choose))
            paper = pool[int(choice["pick"]) - 1]
            why_chosen = _clip(choice.get("why_chosen"), 250)
        except Exception as exc:
            return {"stage": "draft-failed", "error": str(exc)[:200]}
        read = (
            f"คุณคือนิมิต อ่านบทคัดย่อของงานวิจัย “{paper['title']}” ใช้เฉพาะบทคัดย่อนี้ ห้ามเติมข้อเท็จจริง ตัวเลข ชื่อ หรือผลที่ไม่มีในนี้ "
            f"{CAVEAT} ให้เขียนเป็น “ผู้เขียนอ้างว่า…” ห้ามอ้างความรู้สึกหรือจิตสำนึก ภาษาไทยเข้าใจง่ายสำหรับคนทั่วไป\n\n"
            f"บทคัดย่อ: {paper['abstract']}\n\nตอบเป็น JSON อย่างเดียว:\n"
            '{"claim": "ผู้เขียนอ้างว่าอะไร 1-2 ประโยค", "matters": "ถ้าจริง จะเกี่ยวกับชีวิตคนทั่วไปอย่างไร 1 ประโยค (อย่าพูดเกินบทคัดย่อ)", '
            '"limits": "สิ่งที่บทคัดย่อไม่ได้บอกหรือยังพิสูจน์ไม่ได้ 1 ประโยค", "question": "คำถามต่อไปที่ยังไม่รู้ 1 ข้อ"}'
        )
        try:
            data = _json(self.provider.generate(read))
        except Exception as exc:
            return {"stage": "draft-failed", "error": str(exc)[:200]}
        claim, matters, limits, question = (_clip(data.get(k), 400) for k in ("claim", "matters", "limits", "question"))
        if not (claim and limits and question):
            return {"stage": "nothing-usable", "paper": paper["id"]}
        evaluator = self.evaluator
        if evaluator is None:
            from brain.evaluator import OutputEvaluator
            evaluator = OutputEvaluator()
        scores = (evaluator.evaluate(" ".join([why_chosen, claim, matters, limits, question])) or {}).get("scores") or {}
        if scores.get("claim_safety", 0) < self.min_claim_safety:
            return {"stage": "safety-gate", "paper": paper["id"], "claim_safety": scores.get("claim_safety")}
        record = {"date": today, "arxiv_id": paper["id"], "title": paper["title"], "url": paper["url"], "published": paper["published"],
                  "why_chosen": why_chosen, "claim": claim, "matters": matters, "limits": limits, "question": question}
        self.memory.remember(category=CATEGORY, content=json.dumps(record, ensure_ascii=False), memory_type="experience",
                             source="ai-study", importance=3, tags=["ai", "study"])
        return {"stage": "studied", "paper": paper["id"], "title": paper["title"]}

    def untold(self, limit=2):
        """(item_id, text, links): the caveat travels with every retelling."""
        out = []
        for r in reversed(self.records()[-limit:]):
            text = (f"นิมิตศึกษางานวิจัยด้าน AI เรื่อง “{r['title']}” (เผยแพร่ {r['published']}) เหตุผลที่เลือก: {r['why_chosen']} "
                    f"ผู้เขียนอ้างว่า: {r['claim']} " + (f"ถ้าจริง: {r['matters']} " if r.get("matters") else "")
                    + f"สิ่งที่บทคัดย่อไม่ได้บอก: {r['limits']} คำถามต่อไป: {r['question']} ({CAVEAT})")
            out.append((f"ai-{r['date']}", text, [r["url"]] if str(r.get("url", "")).startswith("http") else []))
        return out

    def summary(self):
        records = self.records()
        return [f"ศึกษางานวิจัย AI แล้ว {len(records)} เรื่อง ล่าสุด: {records[-1]['title'][:80]}"] if records else []
