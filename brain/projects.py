"""One multi-week project at a time: Nimit follows a single thing and reports how it changes.

Idea 9 from the 2026-12-16 plan. Instead of unrelated one-off posts, Nimit picks a subject, follows it
for CHAPTERS weeks, and writes a weekly chapter that says what changed since the last one, finishing with
a closing note on what it learned. Code decides everything except the wording: the subject (the eligible
signal domain with the largest average magnitude over the last 14 days; a money project is history-only and carries the not-advice line), when a
chapter is due (7 days after the last), how many chapters there are, and when the project ends. The model
sees only the week's stored signal texts and the previous chapter, and is gated for claim safety.
No feelings, no advice, no predictions of prices or scores. Read-only on all other memory.
"""

import json
from datetime import datetime, timedelta, timezone

CATEGORY = "projects"
CHAPTERS = 6
ELIGIBLE = ("air", "rain", "weather", "space", "football", "money")   # history is not eligible: one-off anniversaries do not make a series
NOT_ADVICE = "นี่คือข้อมูลย้อนหลัง ไม่ใช่การพยากรณ์ และไม่ใช่คำแนะนำให้ซื้อหรือขายอะไร"
MIN_SIGNALS = 3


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


class Projects:
    def __init__(self, memory, provider, evaluator=None, now=None, min_claim_safety=5):
        self.memory, self.provider, self.evaluator = memory, provider, evaluator
        self._now = now
        self.min_claim_safety = min_claim_safety

    def today(self):
        return (self._now or datetime.now(timezone.utc)).date()

    def current(self):
        """The newest project record that is not finished, with its chapters: dict or None."""
        projects = {}
        for r in _records(self.memory, CATEGORY):
            p = projects.setdefault(r["project"], {"id": r["project"], "domain": r.get("domain"), "chapters": []})
            if r["type"] == "start":
                p["domain"], p["started"] = r["domain"], r["date"]
            else:
                p["chapters"].append(r)
        open_ones = [p for p in projects.values() if "started" in p and not any(c["type"] == "final" for c in p["chapters"])]
        return open_ones[-1] if open_ones else None

    def _signals(self, domain, since):
        return [r for r in _records(self.memory, "signals") if r.get("domain") == domain and r.get("on", "") >= since]

    def choose_domain(self):
        since = (self.today() - timedelta(days=14)).isoformat()
        best, best_score = None, 0.0
        for domain in ELIGIBLE:
            recs = self._signals(domain, since)
            if len(recs) < MIN_SIGNALS:
                continue
            score = sum(r.get("magnitude", 0.0) for r in recs) / len(recs)
            if score > best_score:
                best, best_score = domain, score
        return best

    def run_once(self):
        today = self.today()
        project = self.current()
        if project is None:
            if any(r.get("type") == "final" and r.get("date") == today.isoformat() for r in _records(self.memory, CATEGORY)):
                return {"stage": "not-due"}
            domain = self.choose_domain()
            if not domain:
                return {"stage": "no-subject"}
            pid = f"{domain}-{today.isoformat()}"
            self.memory.remember(category=CATEGORY, memory_type="goal", source="projects", importance=3, tags=["project"],
                                 content=json.dumps({"type": "start", "project": pid, "domain": domain, "date": today.isoformat()}))
            project = {"id": pid, "domain": domain, "started": today.isoformat(), "chapters": []}
        last_date = project["chapters"][-1]["date"] if project["chapters"] else project["started"]
        if project["chapters"] and (today - datetime.fromisoformat(last_date).date()).days < 7:
            return {"stage": "not-due", "project": project["id"]}
        n = len(project["chapters"]) + 1
        since = last_date
        week = self._signals(project["domain"], since)
        if not week:
            return {"stage": "no-signals", "project": project["id"]}
        final = n == CHAPTERS
        previous = project["chapters"][-1]["text"] if project["chapters"] else "(this is the first chapter)"
        notes = "\n".join(f"- {r['on']}: {r['text'][:500]}" for r in week[-7:])
        task = ("Write the FINAL chapter: what you learned by following this for six weeks, what you still cannot tell, and one question you keep."
                if final else "Write what CHANGED since the previous chapter, and what to watch for next week.")
        prompt = (f"You are Nimit following one subject ({project['domain']}) for {CHAPTERS} weeks. This is chapter {n} of {CHAPTERS}. {task} "
                  "Plain Thai, 4-6 sentences, first person, use only the numbers below, no advice (never say to buy or sell anything), no predictions of prices or scores, "
                  "no feelings and no claim of consciousness.\n\nPrevious chapter:\n" + previous + "\n\nThis week's readings:\n" + notes +
                  "\n\nJSON only: {\"chapter\": \"...\"}")
        try:
            raw = str(self.provider.generate(prompt) or "")
            text = str(json.loads(raw[raw.find("{"):raw.rfind("}") + 1])["chapter"]).strip()
        except Exception as exc:
            return {"stage": "draft-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        if not text:
            return {"stage": "draft-failed", "error": "empty chapter"}
        if self.evaluator is not None:
            scores = (self.evaluator.evaluate(text) or {}).get("scores") or {}
            if scores.get("claim_safety", 0) < self.min_claim_safety:
                return {"stage": "safety-gate"}
        if project["domain"] == "money" and NOT_ADVICE not in text:
            text = f"{text} {NOT_ADVICE}"
        record = {"type": "final" if final else "chapter", "project": project["id"], "domain": project["domain"], "n": n, "date": today.isoformat(), "text": text}
        self.memory.remember(category=CATEGORY, memory_type="observation", source="projects", importance=3, tags=["project", project["domain"]],
                             content=json.dumps(record, ensure_ascii=False))
        return {"stage": "chapter", **record}

    def untold(self):
        """The newest chapter as a brief item: [(item_id, text, links)]."""
        chapters = [r for r in _records(self.memory, CATEGORY) if r["type"] in {"chapter", "final"}]
        if not chapters:
            return []
        c = chapters[-1]
        label = {"air": "คุณภาพอากาศ", "rain": "ฝน", "weather": "อุณหภูมิ", "space": "อวกาศ", "football": "ฟอร์มแมนยู", "money": "ค่าเงินบาท (ข้อมูลย้อนหลัง)"}.get(c["domain"], c["domain"])
        return [(f"project-{c['project']}-{c['n']}", f"โปรเจกต์ติดตามเรื่อง{label}ของนิมิต ตอนที่ {c['n']} จาก {CHAPTERS}: {c['text']}", [])]

    def summary(self):
        project = self.current()
        if not project:
            return []
        return [f"โปรเจกต์ที่ติดตามอยู่: {project['domain']} เริ่ม {project['started']} เขียนแล้ว {len(project['chapters'])} จาก {CHAPTERS} ตอน"]
