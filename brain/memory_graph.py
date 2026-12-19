"""Nimit's memory as a linked graph, like an Obsidian vault.

Owner, 2026-12-19: "show everything connected as a brain system, like Obsidian". Nodes are real records (beliefs, open
questions, stances, dreams and the tensions found in them, self-chosen interests, forecasts and the lessons drawn from
mistakes, workspace spotlights, things learned, multi-source news events). Edges are only ones code can justify:
  source    two records cite the same URL
  dream     a dream / tension was built from that record (matched by its stored text)
  event     a forecast was made from a headline that belongs to that news event
  follow    the same self-chosen interest on consecutive days
  lesson    a rule was drawn from that forecast
  spotlight the day's winner is that record
  hub       a record belongs to its kind (faint, so the graph never falls apart into dust)
No model is asked to decide what is related. Private memory goes in, so this is drawn only on the owner's dashboard.
"""

import json
import re

CAP = {"belief": 18, "question": 12, "stance": 12, "dream": 8, "interest": 20, "prediction": 24, "spotlight": 14, "learned": 14, "event": 8, "lesson": 10}
LABEL = {"belief": "ความเชื่อ", "question": "คำถามที่ค้าง", "stance": "จุดยืน", "dream": "ความฝัน", "tension": "เรื่องที่ขัดกัน", "interest": "เรื่องที่ตามอ่านเอง",
         "prediction": "คำทำนาย", "lesson": "บทเรียนจากความผิดพลาด", "spotlight": "เรื่องที่ชนะความสนใจ", "learned": "สิ่งที่เรียนรู้", "event": "เหตุการณ์ข่าว", "hub": "หมวด"}
_URL = re.compile(r"https?://[^\s)\]>\"'|]+")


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


def _key(text):
    return " ".join(str(text or "").split())[:100]


def _urls(*values):
    found = []
    for value in values:
        found += [u.rstrip(".,") for u in _URL.findall(str(value or ""))]
    return list(dict.fromkeys(found))[:4]


class _Graph:
    def __init__(self):
        self.nodes, self.edges, self._seen = {}, [], set()

    def node(self, nid, kind, label, text="", date="", urls=(), match=""):
        if nid in self.nodes:
            return nid
        label = " ".join(str(label or "").split())
        self.nodes[nid] = {"id": nid, "type": kind, "label": label[:70] + ("…" if len(label) > 70 else ""), "text": " ".join(str(text or label).split())[:700],
                           "date": str(date or "")[:10], "urls": list(urls), "key": _key(match or text or label)}
        return nid

    def edge(self, a, b, kind):
        if a in self.nodes and b in self.nodes and a != b and (min(a, b), max(a, b), kind) not in self._seen:
            self._seen.add((min(a, b), max(a, b), kind))
            self.edges.append({"a": a, "b": b, "kind": kind})

    def find(self, text):
        key = _key(text)
        if len(key) < 30:
            return None
        for node in self.nodes.values():
            other = node["key"]
            if len(other) >= 30 and (other.startswith(key[:60]) or key.startswith(other[:60])):
                return node["id"]
        return None


def build(memory):
    g = _Graph()
    try:
        from brain.beliefs import BeliefSystem
        for e in BeliefSystem(memory).active_beliefs(limit=CAP["belief"]):
            g.node(f"belief-{e.get('id')}", "belief", e.get("statement"), e.get("statement"), e.get("timestamp"), _urls(e.get("evidence"), e.get("content")))
    except Exception:
        pass
    try:
        from brain.curiosity import CuriosityEngine
        for e in CuriosityEngine(memory).open_questions(limit=CAP["question"]):
            g.node(f"question-{e.get('id')}", "question", e.get("statement"), e.get("statement"), e.get("timestamp"))
    except Exception:
        pass
    try:
        for i, r in enumerate(_records(memory, "stances")[-CAP["stance"]:]):
            g.node(f"stance-{i}", "stance", r.get("claim"), f"{r.get('claim')} (เพราะ {r.get('because')})", "", match=r.get("claim"))
    except Exception:
        pass
    try:
        for e in memory.all("external_knowledge")[-CAP["learned"]:]:
            body = str(e.get("content") or "")
            g.node(f"learned-{e.get('id')}", "learned", body.split("Sources:")[0], body.split("Sources:")[0], e.get("timestamp"), _urls(body))
    except Exception:
        pass
    interests = []
    try:
        from brain.interests import Interests
        interests = Interests(memory, None).records()[-CAP["interest"]:]
        untold = {ident: text for ident, text, _ in Interests(memory, None).untold(limit=CAP["interest"])}
        last_by_topic = {}
        for r in interests:
            nid = g.node(f"interest-{r['date']}", "interest", f"{r['topic']}", f"{r['topic']} — {r['learned']} คำถามต่อไป: {r['question']}", r["date"],
                         _urls(r.get("url")), match=untold.get(f"interest-{r['date']}", ""))
            prev = last_by_topic.get(str(r["topic"]).strip().lower())
            if prev:
                g.edge(prev, nid, "follow")
            last_by_topic[str(r["topic"]).strip().lower()] = nid
    except Exception:
        pass
    try:
        from brain.ai_study import AIStudy
        study = AIStudy(memory, None)
        untold_ai = {ident: text for ident, text, _ in study.untold(limit=CAP["learned"])}
        for r in study.records()[-CAP["learned"]:]:
            g.node(f"ai-{r['date']}", "learned", f"AI: {r['title']}", f"{r['title']} — ผู้เขียนอ้างว่า: {r['claim']} ที่บทคัดย่อไม่บอก: {r['limits']}", r["date"],
                   _urls(r.get("url")), match=untold_ai.get(f"ai-{r['date']}", ""))
    except Exception:
        pass
    # news events and forecasts
    link_to_event = {}
    try:
        from brain.world_news import WorldNews
        for i, c in enumerate(WorldNews(memory).clusters(hours=72)[:CAP["event"]]):
            nid = g.node(f"event-{i}", "event", c["headlines"][0][2], " | ".join(f"{h[0]}: {h[2]}" for h in c["headlines"][:5]), "", [h[3] for h in c["headlines"]][:4])
            for h in c["headlines"]:
                link_to_event[h[3]] = nid
    except Exception:
        pass
    try:
        from brain.predictions import Predictions
        made, resolved = Predictions(memory, None).ledger()
        for pid, p in sorted(made.items(), key=lambda kv: kv[1]["made_on"])[-CAP["prediction"]:]:
            outcome = {"yes": "เกิดขึ้น", "no": "ไม่เกิด", "unknown": "ตัดสินไม่ได้"}.get((resolved.get(pid) or {}).get("outcome"), "รอผล")
            nid = g.node(f"prediction-{pid}", "prediction", p["claim"], f"{p['claim']} ({round(p['probability'] * 100)}% · {outcome})", p["made_on"], [p.get("link")])
            if p.get("link") in link_to_event:
                g.edge(link_to_event[p["link"]], nid, "event")
    except Exception:
        pass
    try:
        from brain.lessons import Lessons
        for i, r in enumerate(Lessons(memory, None).records()[-CAP["lesson"]:]):
            nid = g.node(f"lesson-{i}", "lesson", r["rule"], f"{r['rule']} (พลาดตรงไหน: {r['went_wrong']})", r["date"])
            g.edge(f"prediction-{r['prediction']}", nid, "lesson")
    except Exception:
        pass
    # dreams, which point back at what they were made from
    try:
        for r in _records(memory, "dreams")[-CAP["dream"]:]:
            day = r.get("date", "")
            if r.get("dream"):
                d = r["dream"]
                nid = g.node(f"dream-{day}", "dream", d.get("scene"), f"{d.get('scene')} ถ้า…: {d.get('what_if')}", day)
                for src in (d.get("a"), d.get("b")):
                    g.edge(nid, g.find(src) or "", "dream")
            for i, t in enumerate((r.get("tensions") or [])[:2]):
                nid = g.node(f"tension-{day}-{i}", "tension", t.get("why"), f"{t.get('why')}", day)
                for src in (t.get("a"), t.get("b")):
                    g.edge(nid, g.find(src) or "", "dream")
    except Exception:
        pass
    try:
        for r in _records(memory, "workspace")[-CAP["spotlight"]:]:
            s = r.get("spotlight") or {}
            nid = g.node(f"spotlight-{r.get('date')}", "spotlight", s.get("text"), f"{s.get('why')}: {s.get('text')}", r.get("date"), s.get("links") or [])
            ident = str(s.get("id") or "")
            for prefix in ("prediction-result-", "prediction-made-"):
                if ident.startswith(prefix):
                    g.edge(nid, f"prediction-{ident[len(prefix):]}", "spotlight")
            g.edge(nid, ident, "spotlight")   # dream-<date>, interest-<date>, ... are node ids too
    except Exception:
        pass
    # same source
    by_url = {}
    for node in g.nodes.values():
        for u in node["urls"]:
            by_url.setdefault(u, []).append(node["id"])
    for ids in by_url.values():
        for other in ids[1:]:
            g.edge(ids[0], other, "source")
    # hubs
    for kind in sorted({n["type"] for n in g.nodes.values()}):
        hub = g.node(f"hub-{kind}", "hub", LABEL.get(kind, kind), f"หมวด: {LABEL.get(kind, kind)}")
        for node in list(g.nodes.values()):
            if node["type"] == kind:
                g.edge(hub, node["id"], "hub")
    return {"nodes": list(g.nodes.values()), "edges": g.edges, "labels": LABEL}
