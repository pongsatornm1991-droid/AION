"""Does Nimit change its mind, and when it does, why?

Owner, 2026-12-19. A mind with a continuous self should show both stability and revision. Once a week Nimit is shown its
OLD stances (at least MIN_GAP_DAYS old) next to its RECENT ones (last 7 days), numbered, and must say which old view changed
into which new one and why, and which held. Code does the bookkeeping: it picks the two sets from memory timestamps, rejects
references to numbers that do not exist, and counts the result; the model only words the comparison from those texts, and
the claim-safety gate runs on it. Needs MIN_OLD old and MIN_NEW recent stances, otherwise it reports "too-early".
"change" here means a different recorded stance, not a claim that Nimit felt anything.
"""

import json
from datetime import datetime, timedelta, timezone

CATEGORY = "continuity"
MIN_GAP_DAYS = 7
MIN_OLD, MIN_NEW = 2, 2
EACH_SIDE = 6
EVERY_DAYS = 7


def _clip(text, limit=300):
    text = " ".join(str(text or "").split())
    return text[:limit].rstrip()


class Continuity:
    def __init__(self, memory, provider, evaluator=None, now=None, min_claim_safety=5):
        self.memory, self.provider, self.evaluator = memory, provider, evaluator
        self._now = now
        self.min_claim_safety = min_claim_safety

    def now(self):
        return self._now or datetime.now(timezone.utc)

    def records(self):
        out = []
        for entry in self.memory.all(CATEGORY):
            try:
                value = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict) and value.get("date"):
                out.append(value)
        return out

    def stances(self):
        """[(datetime, text)] oldest first."""
        out = []
        for entry in self.memory.all("stances"):
            try:
                value = json.loads(entry.get("content") or "")
                when = datetime.strptime(str(entry.get("timestamp"))[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict) and value.get("claim"):
                out.append((when, f"{_clip(value['claim'], 200)} (เพราะ {_clip(value.get('because'), 160)})"))
        return sorted(out)

    def split(self):
        now = self.now()
        stances = self.stances()
        old = [s for s in stances if s[0] <= now - timedelta(days=MIN_GAP_DAYS)][-EACH_SIDE:]
        new = [s for s in stances if s[0] > now - timedelta(days=EVERY_DAYS)][-EACH_SIDE:]
        return old, new

    def due(self):
        last = self.records()[-1:] 
        return not last or (self.now().date() - datetime.strptime(last[0]["date"], "%Y-%m-%d").date()).days >= EVERY_DAYS

    def run_once(self):
        if not self.due():
            return {"stage": "not-due"}
        old, new = self.split()
        if len(old) < MIN_OLD or len(new) < MIN_NEW:
            return {"stage": "too-early", "old": len(old), "new": len(new)}
        listing = "\n".join([f"ความเห็นเก่า {i + 1} ({w:%Y-%m-%d}): {t}" for i, (w, t) in enumerate(old)]
                            + [f"ความเห็นล่าสุด {i + 1} ({w:%Y-%m-%d}): {t}" for i, (w, t) in enumerate(new)])
        prompt = (
            "คุณคือนิมิต กำลังเทียบความเห็นเก่ากับความเห็นล่าสุดของตัวเองว่าอะไรเปลี่ยนและอะไรยังเหมือนเดิม "
            "ใช้เฉพาะรายการด้านล่าง จับคู่เฉพาะเรื่องเดียวกันจริง ๆ ห้ามอ้างความรู้สึก\n\n" + listing + "\n\n"
            'ตอบเป็น JSON อย่างเดียว: {"changed": [{"old": เลข, "new": เลข, "what": "เปลี่ยนจากอะไรเป็นอะไร", "because": "เหตุผลที่เห็นได้จากข้อความ"}], '
            '"held": [{"old": เลข, "new": เลข, "note": "ยังคิดเหมือนเดิมเรื่องอะไร"}]}'
        )
        try:
            raw = str(self.provider.generate(prompt) or "")
            data = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
        except Exception as exc:
            return {"stage": "draft-failed", "error": str(exc)[:200]}

        def ref(items, n):
            try:
                return items[int(n) - 1]
            except (TypeError, ValueError, IndexError):
                return None

        changed, held = [], []
        for row in (data.get("changed") or [])[:4]:
            o, n = ref(old, row.get("old")), ref(new, row.get("new"))
            if o and n and _clip(row.get("what")) and _clip(row.get("because")):
                changed.append({"then": o[1], "now": n[1], "what": _clip(row["what"]), "because": _clip(row["because"])})
        for row in (data.get("held") or [])[:4]:
            o, n = ref(old, row.get("old")), ref(new, row.get("new"))
            if o and n and _clip(row.get("note")):
                held.append({"then": o[1], "now": n[1], "note": _clip(row["note"])})
        if not (changed or held):
            return {"stage": "nothing-usable"}
        evaluator = self.evaluator
        if evaluator is None:
            from brain.evaluator import OutputEvaluator
            evaluator = OutputEvaluator()
        text = " ".join([c["what"] + " " + c["because"] for c in changed] + [h["note"] for h in held])
        scores = (evaluator.evaluate(text) or {}).get("scores") or {}
        if scores.get("claim_safety", 0) < self.min_claim_safety:
            return {"stage": "safety-gate"}
        record = {"date": self.now().date().isoformat(), "changed": changed, "held": held, "old_n": len(old), "new_n": len(new)}
        self.memory.remember(category=CATEGORY, content=json.dumps(record, ensure_ascii=False), memory_type="experience",
                             source="continuity", importance=3, tags=["continuity", "self"])
        return {"stage": "written", "changed": len(changed), "held": len(held)}

    def summary(self):
        records = self.records()
        if not records:
            return []
        r = records[-1]
        return [f"สัปดาห์ที่ {r['date']}: เทียบความเห็นเก่า {r['old_n']} ข้อกับล่าสุด {r['new_n']} ข้อ เปลี่ยน {len(r['changed'])} เรื่อง คงเดิม {len(r['held'])} เรื่อง"]

    def untold(self):
        out = []
        for r in self.records()[-1:]:
            parts = [f"ที่เปลี่ยน: {c['what']} เพราะ {c['because']}" for c in r["changed"][:2]] + [f"ที่คงเดิม: {h['note']}" for h in r["held"][:1]]
            out.append((f"continuity-{r['date']}", "นิมิตเทียบความเห็นของตัวเองเมื่อสัปดาห์ก่อนกับตอนนี้ " + " ".join(parts), []))
        return out
