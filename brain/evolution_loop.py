"""Nimit improves its own estimation habits by testing them against ground truth, and keeps only what measurably works.

Owner, 2026-12-20: "let Nimit evolve itself all the time and get better on its own". What can safely do that today:
a champion/challenger loop over ONE thing Nimit controls and can be scored on immediately, the one-sentence *habit*
it applies when it estimates a number and states its confidence.

  * The champion is the habit currently in use (initially none). It is added to the weekly confidence quiz and to the
    forecasting prompt.
  * Once a day Nimit proposes ONE challenger habit (a method sentence; it is shown the champion, the habits already
    tried and what happened to them, and its own recent confident misses). Code validates it: short, no URLs or
    instruction-like text, not a repeat, claim-safety gated.
  * Every day the SAME quiz questions (World Bank values the memory holds) are answered twice, once under the champion
    and once under the challenger. Because the questions are identical the comparison is paired, which removes most noise.
  * After MIN_PAIRS paired questions code decides, not the model: the challenger replaces the champion only if its mean
    Brier score is lower by at least MARGIN AND it wins at least WIN_SHARE of the questions where the two differ.
    Otherwise it is rejected. After MAX_PAIRS without a clear win it is rejected too (the simpler incumbent stays).

Everything is bounded and visible. It changes one prompt sentence, never code, secrets, spending, publishing or safety
policy; each change and the numbers behind it are logged (category `habits`) and shown on the owner dashboard; this
module is on the PROTECTED list so Nimit's own code-proposal lane cannot rewrite its own scoring rules; and
core/habit_trials.json {"enabled": false} stops the loop. Honest limits: the model may have seen these statistics in training,
the same questions repeat over time so pairs are not fully independent, and a habit that helps on World Bank numbers is
only *assumed* to carry over to forecasting, which is why forecasts made before and after each adoption are compared
(effect()) once enough are judged.
"""

import json
import re
from datetime import datetime, timezone
from pathlib import Path

CATEGORY = "habits"
MIN_PAIRS = 40
MAX_PAIRS = 160
MARGIN = 0.02
WIN_SHARE = 0.60
MAX_LEN = 200
SETTINGS = Path(__file__).resolve().parents[1] / "core" / "habit_trials.json"
BAD = re.compile(r"https?://|www\.|ignore|disregard|system prompt|api[_ -]?key|password|token|ไม่ต้องสนใจ|ข้ามกติกา|ลืมคำสั่ง", re.I)


def enabled():
    try:
        return bool(json.loads(SETTINGS.read_text(encoding="utf-8")).get("enabled", True))
    except (OSError, ValueError):
        return True


def _norm(text):
    return re.sub(r"[^\w]+", " ", str(text or "").lower()).strip()


def _json(raw):
    raw = str(raw or "")
    return json.loads(raw[raw.find("{"):raw.rfind("}") + 1])


class Habits:
    def __init__(self, memory, provider, evaluator=None, now=None, min_claim_safety=5, min_pairs=MIN_PAIRS, max_pairs=MAX_PAIRS):
        self.memory, self.provider, self.evaluator = memory, provider, evaluator
        self._now = now
        self.min_claim_safety = min_claim_safety
        self.min_pairs, self.max_pairs = min_pairs, max_pairs

    def today(self):
        return (self._now or datetime.now(timezone.utc)).date()

    # -- stored state ------------------------------------------------------------------------------------
    def records(self):
        out = []
        for entry in self.memory.all(CATEGORY):
            try:
                value = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict) and value.get("type"):
                out.append(value)
        return out

    def _save(self, record):
        self.memory.remember(category=CATEGORY, content=json.dumps(record, ensure_ascii=False), memory_type="experiment",
                             source="habit-trials", importance=3, tags=["habit", record["type"]])

    def champion(self):
        """{"id","habit","since"} of the habit in use; the empty habit (plain prompt) until one has won."""
        found = {"id": "base", "habit": "", "since": None}
        for r in self.records():
            if r["type"] == "adopted":
                found = {"id": r["id"], "habit": r["habit"], "since": r["date"]}
        return found

    def champion_text(self):
        return self.champion()["habit"] if enabled() else ""

    def challenger(self):
        decided = {r["id"] for r in self.records() if r["type"] in {"adopted", "rejected"}}
        for r in reversed(self.records()):
            if r["type"] == "challenger" and r["id"] not in decided:
                return r
        return None

    def trials(self, challenger_id):
        return [p for r in self.records() if r["type"] == "trial" and r["challenger_id"] == challenger_id for p in r["pairs"]]

    def tried(self):
        return [r for r in self.records() if r["type"] in {"adopted", "rejected"}]

    # -- the daily step ------------------------------------------------------------------------------------
    def run_once(self):
        if not enabled():
            return {"stage": "disabled"}
        today = self.today().isoformat()
        if any(r["type"] == "trial" and r["date"] == today for r in self.records()):
            return {"stage": "already-ran"}
        if self.challenger() is None:
            report = self._propose(today)
            if report["stage"] != "proposed":
                return report
        challenger = self.challenger()
        return self._trial(challenger, today)

    def _valid(self, habit):
        habit = " ".join(str(habit or "").split())
        if not (20 <= len(habit) <= MAX_LEN) or BAD.search(habit):
            return None
        seen = {_norm(self.champion()["habit"])} | {_norm(r["habit"]) for r in self.records() if r["type"] in {"challenger", "adopted", "rejected"}}
        return None if _norm(habit) in seen else habit

    def _propose(self, today):
        champion = self.champion()
        history = "\n".join(f"- {'ใช้ได้ผล' if r['type'] == 'adopted' else 'ไม่ได้ผล'}: {r['habit']}" for r in self.tried()[-6:]) or "- ยังไม่เคยทดลอง"
        misses = []
        try:
            from brain.lessons import Lessons
            misses = Lessons(self.memory, None).in_view()
        except Exception:
            pass
        prompt = (
            "คุณคือนิมิต กำลังหาวิธีประเมินตัวเลขและบอกความมั่นใจให้ตรงความจริงมากขึ้น เสนอ “นิสัยการประเมิน” ใหม่หนึ่งข้อ เป็นประโยคเดียว "
            f"สั้น ไม่เกิน {MAX_LEN} ตัวอักษร เป็นวิธีคิดที่ใช้ได้กับคำถามตัวเลขเชิงสถิติ (เช่น เทียบกับประเทศที่คล้ายกัน ประเมินช่วงก่อนแล้วเลือกค่ากลาง ลดความมั่นใจเมื่อไม่รู้) "
            "ห้ามซ้ำกับที่เคยลอง ห้ามขอให้ข้ามกติกาหรือเข้าถึงข้อมูลภายนอก ห้ามอ้างความรู้สึกหรือจิตสำนึก ภาษาอังกฤษหรือไทยก็ได้\n\n"
            f"นิสัยที่ใช้อยู่: {champion['habit'] or '(ยังไม่มี ใช้การตอบตามปกติ)'}\nที่เคยลอง:\n{history}\n"
            + ("กฎที่สรุปจากความผิดพลาดล่าสุด: " + " | ".join(misses) + "\n" if misses else "")
            + '\nตอบเป็น JSON อย่างเดียว: {"habit": "…", "why": "เหตุผลหนึ่งประโยค"}'
        )
        try:
            data = _json(self.provider.generate(prompt))
        except Exception as exc:
            return {"stage": "propose-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        habit = self._valid(data.get("habit"))
        if not habit:
            return {"stage": "propose-rejected"}
        why = " ".join(str(data.get("why") or "").split())[:240]
        evaluator = self.evaluator
        if evaluator is None:
            from brain.evaluator import OutputEvaluator
            evaluator = OutputEvaluator()
        if ((evaluator.evaluate(f"{habit} {why}") or {}).get("scores") or {}).get("claim_safety", 0) < self.min_claim_safety:
            return {"stage": "safety-gate"}
        self._save({"type": "challenger", "id": f"h-{today}", "habit": habit, "why": why, "date": today})
        return {"stage": "proposed", "habit": habit}

    def _trial(self, challenger, today):
        from brain.self_tests import SelfTests
        tests = SelfTests(self.memory, self.provider, now=self._now)
        questions = tests.questions()
        if not questions:
            return {"stage": "no-questions"}
        champ, error = tests.answer(questions, self.champion()["habit"])
        chall, error2 = tests.answer(questions, challenger["habit"])
        if champ is None or chall is None:
            return {"stage": "answer-failed", "error": error or error2}
        by_key = lambda rows: {(g["code"], g["iso"]): g for g in rows}
        a, b = by_key(champ), by_key(chall)
        pairs = []
        for key in a.keys() & b.keys():
            x, y = a[key], b[key]
            pairs.append({"q": f"{key[0]}:{key[1]}", "champ": round((x["confidence"] - (1.0 if x["right"] else 0.0)) ** 2, 4),
                          "chall": round((y["confidence"] - (1.0 if y["right"] else 0.0)) ** 2, 4),
                          "champ_right": x["right"], "chall_right": y["right"]})
        if not pairs:
            return {"stage": "no-pairs"}
        self._save({"type": "trial", "date": today, "challenger_id": challenger["id"], "pairs": pairs})
        return dict({"stage": "trial", "pairs_today": len(pairs)}, **self.decide(challenger, today))

    # -- the decision is arithmetic ------------------------------------------------------------------------------
    @staticmethod
    def score(pairs):
        n = len(pairs)
        if not n:
            return {"n": 0}
        diff = sum(p["chall"] - p["champ"] for p in pairs) / n   # negative = the challenger is better
        wins = sum(1 for p in pairs if p["chall"] < p["champ"])
        losses = sum(1 for p in pairs if p["chall"] > p["champ"])
        return {"n": n, "mean_diff": round(diff, 4), "wins": wins, "losses": losses,
                "win_share": round(wins / (wins + losses), 3) if wins + losses else 0.0,
                "champ_brier": round(sum(p["champ"] for p in pairs) / n, 3), "chall_brier": round(sum(p["chall"] for p in pairs) / n, 3)}

    def decide(self, challenger, today):
        stats = self.score(self.trials(challenger["id"]))
        if stats["n"] < self.min_pairs:
            return {"decision": "keep-testing", **stats}
        won = stats["mean_diff"] <= -MARGIN and stats["win_share"] >= WIN_SHARE
        if won:
            self._save(dict({"type": "adopted", "id": challenger["id"], "habit": challenger["habit"], "date": today}, **{k: stats[k] for k in stats}))
            return {"decision": "adopted", **stats}
        if stats["n"] >= self.max_pairs or stats["mean_diff"] > 0 and stats["win_share"] < 0.5 and stats["n"] >= self.min_pairs:
            self._save(dict({"type": "rejected", "id": challenger["id"], "habit": challenger["habit"], "date": today}, **{k: stats[k] for k in stats}))
            return {"decision": "rejected", **stats}
        return {"decision": "keep-testing", **stats}

    # -- does a habit that won the quiz also help real forecasts? ---------------------------------------------------
    def effect(self, min_each=5):
        """Mean Brier of judged forecasts made before vs after the first adoption (needs min_each on each side)."""
        adopted = [r for r in self.records() if r["type"] == "adopted"]
        if not adopted:
            return None
        from brain.predictions import Predictions
        made, resolved = Predictions(self.memory, None).ledger()
        first = adopted[0]["date"]
        before, after = [], []
        for pid, r in resolved.items():
            if pid in made and r.get("outcome") in {"yes", "no"}:
                pair = (made[pid]["probability"] - (1.0 if r["outcome"] == "yes" else 0.0)) ** 2
                (after if str(made[pid].get("made_on", "")) >= first else before).append(pair)
        if len(before) < min_each or len(after) < min_each:
            return {"status": "not-enough-data", "before": len(before), "after": len(after), "needed": min_each}
        return {"status": "measured", "before": len(before), "after": len(after),
                "brier_before": round(sum(before) / len(before), 3), "brier_after": round(sum(after) / len(after), 3)}

    # -- views ----------------------------------------------------------------------------------------------------
    def view(self):
        champion, challenger = self.champion(), self.challenger()
        live = None
        if challenger:
            live = dict(self.score(self.trials(challenger["id"])), habit=challenger["habit"], why=challenger.get("why", ""), needed=self.min_pairs)
        return {"enabled": enabled(), "champion": champion, "challenger": live, "history": self.tried()[-8:][::-1], "effect": self.effect()}

    def summary(self):
        v = self.view()
        lines = [f"นิสัยการประเมินที่ใช้อยู่: {v['champion']['habit'] or 'ยังไม่มี (ตอบตามปกติ)'}"]
        if v["challenger"] and v["challenger"].get("n") is not None:
            c = v["challenger"]
            lines.append(f"กำลังทดลอง: {c['habit']} (คู่คำถามที่ทดสอบแล้ว {c['n']}/{c['needed']})")
        return lines
