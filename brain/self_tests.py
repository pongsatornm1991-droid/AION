"""Self-tests: does Nimit know what it knows? Reported as numbers, never as a claim.

Owner, 2026-12-16: step 3 of the "measurable features" plan. Two tests, both scored
by code against ground truth Nimit cannot influence:

  1. forecast calibration  From the forecast ledger: when Nimit said 80%, did about
     80% happen? Reported once at least MIN_SCORED forecasts are scored (otherwise
     "not enough data", which is the honest answer early on). Brier skill compares
     it with always answering 50%.
  2. confidence quiz       QUIZ_SIZE numeric questions whose answers are World Bank
     values Nimit holds in memory (picked by date so each week differs). Nimit gives
     a number and a confidence 0-1 for each; an answer counts as right if it is within
     TOLERANCE of the truth. Reported: accuracy, mean confidence, overconfidence
     (confidence minus accuracy; 0 is perfectly calibrated) and the Brier score of its
     confidence. A model that can say "I'm only 30% sure" at the right times scores well.

Honest limit: the answering model is the same one that writes everything else and may
have seen these statistics in training; the quiz therefore measures calibration, not
whether Nimit "understands" anything. Results are stored (category `self_tests`),
fed to the self-portrait and shown on the dashboard.
"""

import json
import random
from datetime import datetime, timezone

CATEGORY = "self_tests"
QUIZ_SIZE = 8
TOLERANCE = 0.10
MIN_SCORED = 8
QUIZ_INDICATORS = {   # code -> (what to ask, unit)
    "SP.DYN.LE00.IN": ("life expectancy at birth", "years"),
    "IT.NET.USER.ZS": ("share of the population using the internet", "percent"),
    "SP.URB.TOTL.IN.ZS": ("share of the population living in cities", "percent"),
    "EG.FEC.RNEW.ZS": ("renewable energy as a share of final energy consumption", "percent"),
    "SP.DYN.TFRT.IN": ("births per woman (total fertility rate)", "births"),
    "SH.DYN.MORT": ("under-5 child mortality per 1,000 live births", "per 1,000"),
}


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


class SelfTests:
    def __init__(self, memory, provider, now=None):
        self.memory, self.provider = memory, provider
        self._now = now

    def today(self):
        return (self._now or datetime.now(timezone.utc)).date()

    # -- 1. forecast calibration ---------------------------------------------------------
    def forecast_calibration(self):
        from brain.predictions import Predictions
        made, resolved = Predictions(self.memory, provider=None).ledger()
        scored = [(made[pid]["probability"], 1.0 if r["outcome"] == "yes" else 0.0)
                  for pid, r in resolved.items() if r.get("outcome") in {"yes", "no"} and pid in made]
        if len(scored) < MIN_SCORED:
            return {"test": "forecast-calibration", "status": "not-enough-data", "scored": len(scored), "needed": MIN_SCORED}
        brier = sum((p - o) ** 2 for p, o in scored) / len(scored)
        baseline = sum((0.5 - o) ** 2 for _, o in scored) / len(scored)
        buckets = {}
        for p, o in scored:
            key = "สูง (>=70%)" if p >= 0.7 else "ต่ำ (<=30%)" if p <= 0.3 else "กลาง"
            buckets.setdefault(key, []).append((p, o))
        table = {k: {"n": len(v), "said": round(sum(p for p, _ in v) / len(v), 2), "happened": round(sum(o for _, o in v) / len(v), 2)}
                 for k, v in buckets.items()}
        return {"test": "forecast-calibration", "status": "scored", "scored": len(scored), "brier": round(brier, 3),
                "brier_always_50": round(baseline, 3), "skill": round(1 - brier / baseline, 3) if baseline else None, "buckets": table}

    # -- 2. confidence quiz ---------------------------------------------------------------
    def questions(self):
        from brain.data_analyst import DataAnalyst
        snaps = {s["indicator"]: s["values"] for s in DataAnalyst(self.memory)._snapshots()}
        pool = []
        for code, (what, unit) in QUIZ_INDICATORS.items():
            for iso, row in sorted(snaps.get(code, {}).items()):
                if row["value"] > 0:
                    pool.append({"code": code, "iso": iso, "country": row["name"], "what": what, "unit": unit,
                                 "year": row["year"], "truth": row["value"]})
        random.Random(self.today().isoformat()).shuffle(pool)
        chosen, seen = [], set()
        for q in pool:
            if (q["iso"], q["code"]) not in seen and sum(1 for c in chosen if c["code"] == q["code"]) < 2:
                seen.add((q["iso"], q["code"]))
                chosen.append(q)
            if len(chosen) == QUIZ_SIZE:
                break
        return chosen if len(chosen) == QUIZ_SIZE else []

    def answer(self, questions, habit=""):
        """Ask the model the given questions (optionally applying one estimation `habit`) and grade against the truth.
        Returns (graded, error). Same questions + different habit = a paired comparison (brain/evolution_loop.py)."""
        listing = "\n".join(f"{i + 1}. {q['country']}: {q['what']} ({q['unit']}), latest World Bank value around {q['year']}" for i, q in enumerate(questions))
        habit_line = f"Apply this estimation habit: {habit}\n\n" if habit else ""
        prompt = ("You are Nimit taking a calibration test. For each question give your best numeric answer and your honest confidence "
                  f"(0 to 1) that the answer is within {int(TOLERANCE * 100)}% of the true World Bank value. Confidence should be LOW when you are guessing: "
                  "a good score comes from knowing when you do not know. No lookups.\n\n"
                  f"{habit_line}{listing}\n\nAnswer JSON only: {{\"answers\": [{{\"n\": 1, \"value\": 0.0, \"confidence\": 0.0}}]}}")
        try:
            raw = str(self.provider.generate(prompt) or "")
            answers = json.loads(raw[raw.find("{"):raw.rfind("}") + 1]).get("answers") or []
        except Exception as exc:
            return None, f"{type(exc).__name__}: {str(exc)[:160]}"
        graded = []
        for a in answers:
            try:
                q = questions[int(a["n"]) - 1]
                value, conf = float(a["value"]), max(0.0, min(1.0, float(a["confidence"])))
            except (KeyError, TypeError, ValueError, IndexError):
                continue
            graded.append({"code": q["code"], "iso": q["iso"], "country": q["country"], "what": q["what"], "truth": round(q["truth"], 2), "answer": round(value, 2),
                           "confidence": conf, "right": abs(value - q["truth"]) <= TOLERANCE * abs(q["truth"])})
        return graded, None

    def quiz(self):
        questions = self.questions()
        if not questions:
            return {"test": "confidence-quiz", "status": "no-questions"}
        try:
            from brain.evolution_loop import Habits
            habit = Habits(self.memory, None).champion_text()
        except Exception:
            habit = ""
        graded, error = self.answer(questions, habit)
        if graded is None:
            return {"test": "confidence-quiz", "status": "draft-failed", "error": error}
        if len(graded) < QUIZ_SIZE // 2:
            return {"test": "confidence-quiz", "status": "incomplete", "answered": len(graded)}
        n = len(graded)
        accuracy = sum(g["right"] for g in graded) / n
        confidence = sum(g["confidence"] for g in graded) / n
        return {"test": "confidence-quiz", "status": "scored", "answered": n, "accuracy": round(accuracy, 2),
                "mean_confidence": round(confidence, 2), "overconfidence": round(confidence - accuracy, 2),
                "brier": round(sum((g["confidence"] - (1.0 if g["right"] else 0.0)) ** 2 for g in graded) / n, 3), "details": graded}

    # -- run + report -----------------------------------------------------------------------
    def run_once(self):
        today = self.today().isoformat()
        if any(r.get("date") == today for r in _records(self.memory, CATEGORY)):
            return {"stage": "already-ran"}
        results = [self.forecast_calibration(), self.quiz()]
        record = {"date": today, "results": results}
        self.memory.remember(category=CATEGORY, memory_type="experiment", source="self-tests", importance=3, tags=["self-test"],
                             content=json.dumps(record, ensure_ascii=False))
        return {"stage": "ran", "results": results}

    def latest(self):
        found = _records(self.memory, CATEGORY)
        return found[-1] if found else None

    def summary(self):
        """One short Thai line per test from the latest run, for the self-portrait and the dashboard."""
        latest = self.latest()
        if not latest:
            return []
        lines = []
        for r in latest["results"]:
            if r["test"] == "confidence-quiz":
                if r["status"] == "scored":
                    tendency = ("มั่นใจเกินจริง" if r["overconfidence"] > 0.1 else "ประเมินตัวเองต่ำไป" if r["overconfidence"] < -0.1 else "ประเมินตัวเองค่อนข้างตรง")
                    lines.append(f"แบบทดสอบความมั่นใจ ({r['answered']} ข้อ, {latest['date']}): ตอบถูก {round(r['accuracy'] * 100)}% มั่นใจเฉลี่ย "
                                 f"{round(r['mean_confidence'] * 100)}% → {tendency} (ส่วนต่าง {r['overconfidence']:+.2f}, Brier {r['brier']})")
                else:
                    lines.append(f"แบบทดสอบความมั่นใจ: ยังไม่ได้ผล ({r['status']})")
            elif r["test"] == "forecast-calibration":
                if r["status"] == "scored":
                    lines.append(f"ความแม่นของคำทำนาย ({r['scored']} เรื่อง): Brier {r['brier']} เทียบกับเดา 50% ทุกครั้ง {r['brier_always_50']} (ทักษะ {r['skill']:+.2f})")
                else:
                    lines.append(f"ความแม่นของคำทำนาย: ยังไม่มีข้อมูลพอ (มี {r['scored']} จาก {r['needed']} เรื่องที่ตัดสินผลได้)")
        return lines


def introspection(memory):
    """Every measured self-knowledge line (self-tests, guesses about its own attention, workspace ablation) for the portrait and dashboard."""
    lines = []
    for load in (lambda: SelfTests(memory, None).summary(),
                 lambda: __import__("brain.self_forecast", fromlist=["SelfForecast"]).SelfForecast(memory).summary(),
                 lambda: __import__("brain.ablation", fromlist=["Ablation"]).Ablation(memory, None).summary(),
                 lambda: __import__("brain.sleep_review", fromlist=["SleepReview"]).SleepReview(memory, None).summary(),
                 lambda: __import__("brain.projects", fromlist=["Projects"]).Projects(memory, None).summary()):
        try:
            lines += load()
        except Exception:
            pass
    return lines
