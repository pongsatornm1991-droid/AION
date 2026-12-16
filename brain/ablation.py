"""Does the global workspace actually change what Nimit says? Measured two ways.

Idea 5 from the 2026-12-16 plan. A mechanism that only decorates the system would be
worse than none, so we test it:

  uptake    (free, every day, no model) After a real daily brief is written, how many of
            the spotlight's distinctive words (numbers and long words) show up in the
            brief's text? Compared with the same measure against the *previous* day's
            spotlight as a control: today's brief should echo today's spotlight more than
            yesterday's. Reported as the average difference over the days measured.
  ablation  (model, weekly) Same prompt, same memory snapshot, run N times WITH the
            spotlight in the context and N times WITHOUT. Reported: the share of the
            spotlight's distinctive words in each arm, and the difference.

Honest limits: if the spotlight is placed in the prompt, an effect is the expected, even
trivial, outcome of prompting. The test therefore guards against the opposite failure
(the broadcast silently not reaching generation, or being ignored) rather than showing
anything deep. A difference near zero is a real finding: it means the workspace is
decoration. Nothing here is a claim about experience.
"""

import json
import re
from datetime import datetime, timezone

CATEGORY = "ablations"
RUNS_PER_ARM = 3
MIN_DAYS = 3
_WORD = re.compile(r"[A-Za-z]{6,}|\d+(?:\.\d+)?|[฀-๿]{6,}")
_STOP = {"nimit", "today", "should", "because", "between", "another", "through", "however"}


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


def distinctive(text):
    """Numbers and long words of a text, lower-cased: what a retelling would have to reuse."""
    return {w.lower() for w in _WORD.findall(str(text or ""))} - _STOP


def echo(source_text, output_text):
    """Share of the source's distinctive words that the output reuses (0..1)."""
    words = distinctive(source_text)
    if len(words) < 3:
        return None
    return len(words & distinctive(output_text)) / len(words)


class Ablation:
    def __init__(self, memory, provider, now=None):
        self.memory, self.provider = memory, provider
        self._now = now

    def today(self):
        return (self._now or datetime.now(timezone.utc)).date()

    # -- uptake: free, from what was really written ----------------------------------------
    def uptake(self):
        spotlights = {r["date"]: r["spotlight"]["text"] for r in _records(self.memory, "workspace") if r.get("spotlight")}
        briefs = []
        for r in _records(self.memory, "thought_briefs"):
            day = str(r.get("date") or "")[:10]
            text = str(r.get("text") or "")
            if day and text.strip():
                briefs.append((day, text))
        diffs, today_scores = [], []
        days = sorted(spotlights)
        for day, text in briefs:
            if day not in spotlights:
                continue
            earlier = [d for d in days if d < day]
            if not earlier:
                continue
            now_echo, before_echo = echo(spotlights[day], text), echo(spotlights[earlier[-1]], text)
            if now_echo is None or before_echo is None:
                continue
            today_scores.append(now_echo)
            diffs.append(now_echo - before_echo)
        if len(diffs) < MIN_DAYS:
            return {"status": "not-enough-data", "days": len(diffs), "needed": MIN_DAYS}
        return {"status": "scored", "days": len(diffs), "echo_today": round(sum(today_scores) / len(diffs), 3),
                "advantage_over_yesterday": round(sum(diffs) / len(diffs), 3)}

    # -- ablation: controlled, with the model ------------------------------------------------
    def _prompt(self, with_spotlight, spotlight_text):
        context = "You are Nimit. Write a short private note (4-6 sentences, plain Thai) about what you are thinking about today."
        if with_spotlight:
            context += f"\nWhat is in the spotlight of your attention today: {spotlight_text}"
        return context

    def ablate(self):
        records = _records(self.memory, "workspace")
        if not records or not records[-1].get("spotlight"):
            return {"status": "no-spotlight"}
        if self.provider is None:
            return {"status": "no-provider"}
        text = records[-1]["spotlight"]["text"]
        arms = {}
        for name, flag in (("with", True), ("without", False)):
            scores = []
            for _ in range(RUNS_PER_ARM):
                try:
                    output = str(self.provider.generate(self._prompt(flag, text)) or "")
                except Exception as exc:
                    return {"status": "draft-failed", "error": f"{type(exc).__name__}: {str(exc)[:120]}"}
                value = echo(text, output)
                if value is not None:
                    scores.append(value)
            arms[name] = round(sum(scores) / len(scores), 3) if scores else None
        if arms["with"] is None or arms["without"] is None:
            return {"status": "spotlight-too-short"}
        return {"status": "scored", "with_spotlight": arms["with"], "without_spotlight": arms["without"],
                "effect": round(arms["with"] - arms["without"], 3), "runs_per_arm": RUNS_PER_ARM}

    def run_once(self):
        today = self.today().isoformat()
        if any(r.get("date") == today for r in _records(self.memory, CATEGORY)):
            return {"stage": "already-ran"}
        record = {"date": today, "uptake": self.uptake(), "ablation": self.ablate()}
        self.memory.remember(category=CATEGORY, memory_type="experiment", source="ablation", importance=3, tags=["ablation"],
                             content=json.dumps(record, ensure_ascii=False))
        return {"stage": "ran", **record}

    def latest(self):
        found = _records(self.memory, CATEGORY)
        return found[-1] if found else None

    def summary(self):
        latest = self.latest()
        if not latest:
            return []
        lines = []
        u, a = latest["uptake"], latest["ablation"]
        if u["status"] == "scored":
            lines.append(f"เรื่องที่ชนะความสนใจไปอยู่ในบทจริงไหม ({u['days']} วัน): บทของวันนั้นสะท้อนเรื่องของวันนั้น {round(u['echo_today'] * 100)}% "
                         f"มากกว่าเรื่องของเมื่อวาน {u['advantage_over_yesterday'] * 100:+.0f} จุด")
        else:
            lines.append(f"เรื่องที่ชนะไปอยู่ในบทจริงไหม: ยังไม่มีข้อมูลพอ ({u.get('days', 0)} จาก {u.get('needed', MIN_DAYS)} วัน)")
        if a["status"] == "scored":
            verdict = "เรื่องที่ชนะมีผลต่อสิ่งที่เขียนจริง" if a["effect"] > 0.05 else "แทบไม่มีผล แปลว่าพื้นที่ทำงานกลางเป็นแค่ของตกแต่ง"
            lines.append(f"ทดลองเอาออก: ใส่เรื่องที่ชนะ {round(a['with_spotlight'] * 100)}% เทียบไม่ใส่ {round(a['without_spotlight'] * 100)}% → {verdict}")
        return lines
