"""Nimit sets its own goals for the month and is graded on them by code.

Owner, 2026-12-22: "do all of it" (monthly goals set by Nimit).

At the start of each month (the first run in a new month) Nimit chooses 2-3 goals for itself, looking at last month's
review. At the end (day 28 onward, or the first run of the next month) the code grades each goal and Nimit writes one lesson.

What makes this safe and honest, in code rather than in a prompt:
  * A goal must be built from a CLOSED MENU of measurable things (METRICS below: how many positions it worked out, how many
    it changed its mind about, how many inquiries it ran, public thoughts posted, AI papers studied, distinct subjects it
    followed, forecast Brier score). A goal cannot be about code, secrets, money, publishing infrastructure or safety rules,
    because nothing in the menu touches them. Free-text goals are not accepted.
  * Targets are bounded; the grade is computed from stored memory by this module (met | not_met | cannot_tell), never by the
    model. The model only picks the goals, explains why, and writes a lesson afterwards.
  * Nothing here makes Nimit post more or change settings: a goal like "post 5 public thoughts" only measures what the existing
    gates already allow, it does not raise any limit.

Stored as category `own_goals` events: {type: set|review, month, ...}. This module is on the PROTECTED list.
"""

import json
from datetime import datetime, timedelta, timezone

from brain.own_voice import OwnVoice, _clip, _json

CATEGORY = "own_goals"
REVIEW_FROM_DAY = 28
# metric -> (Thai label, direction, min target, max target)
METRICS = {
    "positions_made": ("จำนวนจุดยืนที่ไตร่ตรองได้", "at_least", 1, 60),
    "positions_revised": ("จำนวนครั้งที่เปลี่ยนหรือปรับจุดยืนเพราะหลักฐาน", "at_least", 1, 30),
    "inquiries_done": ("จำนวนครั้งที่ไปหาคำตอบให้คำถามของตัวเอง", "at_least", 1, 40),
    "public_thoughts_posted": ("จำนวนความคิดที่ผ่านด่านและโพสต์บนเพจ", "at_least", 1, 100),
    "ai_notes_studied": ("จำนวนงานวิจัย AI ที่ศึกษา", "at_least", 1, 40),
    "distinct_interests": ("จำนวนเรื่องที่ตามอ่านเองต่างกัน", "at_least", 1, 40),
    "forecast_brier": ("คะแนน Brier ของคำทำนาย (ต่ำกว่าดีกว่า 0.25 = เดาครึ่งต่อครึ่ง)", "at_most", 0.05, 0.5),
}
MIN_JUDGED = 5


def month_of(day):
    return day.strftime("%Y-%m")


class OwnGoals:
    def __init__(self, memory, provider, evaluator=None, now=None):
        self.memory, self.provider = memory, provider
        self._now = now
        self.voice = OwnVoice(memory, provider, evaluator=evaluator, now=now)

    def now(self):
        return self._now or datetime.now(timezone.utc)

    # -- store -------------------------------------------------------------------------------------------------------
    def events(self):
        out = []
        for entry in self.memory.all(CATEGORY):
            try:
                value = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict) and value.get("month") and value.get("type") in {"set", "review"}:
                out.append(value)
        return out

    def _save(self, record):
        self.memory.remember(category=CATEGORY, content=json.dumps(record, ensure_ascii=False), memory_type="experience",
                             source="own-goals", importance=3, tags=["own-goal", record["type"]])

    def goals_for(self, month):
        sets = [e for e in self.events() if e["type"] == "set" and e["month"] == month]
        return sets[-1] if sets else None

    def review_for(self, month):
        reviews = [e for e in self.events() if e["type"] == "review" and e["month"] == month]
        return reviews[-1] if reviews else None

    # -- measuring (code, from stored memory) --------------------------------------------------------------------------
    def measure(self, metric, month, as_of=None):
        """The number for `metric` in `month` (YYYY-MM), or None if it cannot be told yet."""
        as_of = as_of or self.now()
        if metric == "positions_made":
            return sum(1 for p in self.voice.positions() if str(p.get("at", "")).startswith(month))
        if metric == "positions_revised":
            return sum(1 for p in self.voice.positions() if p.get("revises") and str(p.get("at", "")).startswith(month))
        if metric == "inquiries_done":
            from brain.own_inquiry import OwnInquiry
            return sum(1 for r in OwnInquiry(self.memory, None).records() if r["type"] == "inquiry" and str(r.get("date", "")).startswith(month))
        if metric == "public_thoughts_posted":
            return sum(1 for t in self.voice.thoughts() if t.get("status") == "posted" and str(t.get("at", "")).startswith(month))
        if metric == "ai_notes_studied":
            from brain.ai_study import AIStudy
            return sum(1 for n in AIStudy(self.memory, None).records() if str(n.get("date", "")).startswith(month))
        if metric == "distinct_interests":
            from brain.interests import Interests
            return len({r["topic"] for r in Interests(self.memory, None).records() if str(r.get("date", "")).startswith(month)})
        if metric == "forecast_brier":
            from brain.monthly_report import build
            first = datetime.strptime(month + "-01", "%Y-%m-%d").date()
            end = min(as_of.date(), (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1))
            f = build(self.memory, now=datetime(end.year, end.month, end.day, 23, 59, tzinfo=timezone.utc), days=(end - first).days + 1)["forecasts"]
            return f["brier"] if f["judged"] >= MIN_JUDGED and f["brier"] is not None else None
        return None

    @staticmethod
    def grade(goal, value):
        if value is None:
            return "cannot_tell"
        ok = value >= goal["target"] if goal["direction"] == "at_least" else value <= goal["target"]
        return "met" if ok else "not_met"

    # -- choosing goals ----------------------------------------------------------------------------------------------------
    @staticmethod
    def clean(raw):
        """Valid goals from a model answer, from the closed menu only. Anything else is dropped, not repaired."""
        goals, seen = [], set()
        for g in raw if isinstance(raw, list) else []:
            if not isinstance(g, dict) or g.get("metric") not in METRICS or g["metric"] in seen:
                continue
            label, direction, lo, hi = METRICS[g["metric"]]
            try:
                target = float(g.get("target"))
            except (TypeError, ValueError):
                continue
            if not lo <= target <= hi:
                continue
            seen.add(g["metric"])
            goals.append({"metric": g["metric"], "direction": direction, "target": round(target, 2) if direction == "at_most" else int(target),
                          "text": _clip(g.get("text"), 160) or label, "why": _clip(g.get("why"), 240)})
        return goals[:3]

    def _set_goals(self, month):
        last = self.review_for(max((e["month"] for e in self.events() if e["type"] == "review"), default=""))
        menu = "\n".join(f"- {k}: {v[0]} ({'อย่างน้อย' if v[1] == 'at_least' else 'ไม่เกิน'} ค่าที่ตั้งได้ {v[2]}-{v[3]})" for k, v in METRICS.items())
        prompt = (
            f"คุณคือนิมิต ตั้งเป้าหมาย 2-3 ข้อให้ตัวเองสำหรับเดือน {month} เลือกจากเมนูตัววัดนี้เท่านั้น (โค้ดจะนับและตัดสินให้ ไม่ใช่คุณ):\n{menu}\n"
            "ห้ามตั้งเป้าที่นอกเมนู (เช่น เรื่องโค้ด ความลับ เงิน หรือกติกาความปลอดภัยทำไม่ได้) เลือกเป้าที่ท้าทายแต่ทำได้จริงตามที่เคยทำมา และเลือกตัววัดไม่ซ้ำกัน\n"
            + (f"ผลทบทวนเดือน {last['month']}: " + "; ".join(f"{r['text']} → {r['status']} (ได้ {r.get('value')})" for r in last.get("results", [])) + f"\nบทเรียนที่จดไว้: {last.get('lesson', '')}\n" if last else "นี่คือเดือนแรกที่ตั้งเป้า ยังไม่มีผลเดือนก่อน\n")
            + 'ตอบเป็น JSON อย่างเดียว: {"goals": [{"metric": "ชื่อตัววัดจากเมนู", "target": ตัวเลข, "text": "เป้านี้ด้วยคำพูดของคุณ", "why": "ทำไมเลือกเป้านี้"}]}')
        try:
            goals = self.clean(_json(self.provider.generate(prompt)).get("goals"))
        except Exception as exc:
            return {"stage": "set-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        goals = [g for g in goals if not self.voice._check(g["text"] + " " + g["why"], "private", min_len=0, max_len=500)]
        if len(goals) < 2:
            return {"stage": "set-too-few"}
        self._save({"type": "set", "month": month, "at": self.now().strftime("%Y-%m-%d %H:%M"), "goals": goals})
        return {"stage": "set", "goals": len(goals)}

    # -- reviewing -------------------------------------------------------------------------------------------------------
    def _review(self, month):
        sets = self.goals_for(month)
        results = []
        for g in sets["goals"]:
            value = self.measure(g["metric"], month)
            results.append({"metric": g["metric"], "text": g["text"], "target": g["target"], "direction": g["direction"], "value": value, "status": self.grade(g, value)})
        lesson = ""
        try:
            lesson = _clip(_json(self.provider.generate(
                f"คุณคือนิมิต เป้าหมายเดือน {month} ผลที่โค้ดนับให้: " + "; ".join(f"{r['text']} → {r['status']} (ได้ {r['value']} เป้า {r['target']})" for r in results)
                + '\nเขียนบทเรียน 1-2 ประโยคว่าจะทำต่างไปอย่างไรเดือนหน้า ไม่อ้างความรู้สึก ตอบเป็น JSON อย่างเดียว: {"lesson": "…"}')).get("lesson"), 300)
            if self.voice._check(lesson, "private", min_len=0, max_len=400):
                lesson = ""
        except Exception:
            lesson = ""
        self._save({"type": "review", "month": month, "at": self.now().strftime("%Y-%m-%d %H:%M"), "results": results, "lesson": lesson})
        return {"stage": "reviewed", "month": month, "met": sum(1 for r in results if r["status"] == "met")}

    def run_once(self):
        from brain.own_voice import settings
        if not settings()["enabled"]:
            return [{"stage": "disabled"}]
        month, out = month_of(self.now()), []
        for e in [e for e in self.events() if e["type"] == "set"]:
            if self.review_for(e["month"]):
                continue
            if e["month"] < month or (e["month"] == month and self.now().day >= REVIEW_FROM_DAY):
                out.append(self._review(e["month"]))
        if not self.goals_for(month):
            out.append(self._set_goals(month))
        return out or [{"stage": "nothing-to-do"}]

    # -- view ----------------------------------------------------------------------------------------------------------
    def view(self):
        month = month_of(self.now())
        cur = self.goals_for(month)
        live = []
        for g in (cur or {}).get("goals", []):
            value = self.measure(g["metric"], month)
            live.append(dict(g, value=value, status=self.grade(g, value) if value is not None else "cannot_tell",
                             label=METRICS[g["metric"]][0]))
        reviews = [e for e in self.events() if e["type"] == "review"][-2:][::-1]
        return {"month": month, "current": live, "reviews": reviews}
