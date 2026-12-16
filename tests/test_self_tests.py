import json
import shutil
import tempfile
import unittest
from datetime import datetime, timezone

from brain.data_analyst import INDICATORS
from brain.memory import MemoryEngine
from brain.self_tests import MIN_SCORED, QUIZ_INDICATORS, QUIZ_SIZE, SelfTests

DAY = datetime(2026, 12, 16, tzinfo=timezone.utc)


class Provider:
    def __init__(self, fn):
        self.fn, self.prompts = fn, []

    def generate(self, prompt):
        self.prompts.append(prompt)
        out = self.fn(prompt)
        if isinstance(out, Exception):
            raise out
        return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)

    def seed_world_bank(self):
        for k, code in enumerate(QUIZ_INDICATORS):
            values = {f"C{i:02d}": {"name": f"Country {i}", "year": 2024, "value": float(10 + i + k)} for i in range(40)}
            self.memory.remember(category="data_analysis", memory_type="observation", source="t", importance=2, tags=[],
                                 content=json.dumps({"indicator": code, "fetched_on": "2026-12-15", "values": values}))

    def make(self, fn=lambda p: "{}"):
        return SelfTests(self.memory, Provider(fn), now=DAY)

    def forecasts(self, outcomes):
        for i, (prob, outcome) in enumerate(outcomes):
            for record in ({"type": "made", "id": f"p{i}", "claim": "c", "probability": prob, "why": "", "made_on": "2026-11-01",
                            "due_on": "2026-11-10", "link": f"https://e.org/{i}", "source": "s", "headline": "h"},
                           {"type": "resolved", "id": f"p{i}", "outcome": outcome, "evidence": "e", "resolved_on": "2026-11-12"}):
                self.memory.remember(category="predictions", memory_type="forecast", source="t", importance=3, tags=[],
                                     content=json.dumps(record))


class ForecastCalibrationTests(Base):
    def test_too_few_scored_forecasts_is_honestly_not_enough_data(self):
        self.forecasts([(0.8, "yes")] * (MIN_SCORED - 1))
        result = self.make().forecast_calibration()
        self.assertEqual("not-enough-data", result["status"])
        self.assertEqual(MIN_SCORED - 1, result["scored"])

    def test_a_good_forecaster_has_positive_skill_and_a_bad_one_negative(self):
        self.forecasts([(0.9, "yes")] * 5 + [(0.1, "no")] * 5)
        good = self.make().forecast_calibration()
        self.assertGreater(good["skill"], 0.5)
        self.assertEqual("scored", good["status"])
        self.assertEqual(2, len(good["buckets"]))
        bad_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, bad_dir, True)
        self.memory = MemoryEngine(root=bad_dir)
        self.forecasts([(0.9, "no")] * 5 + [(0.1, "yes")] * 5)
        self.assertLess(self.make().forecast_calibration()["skill"], 0)

    def test_unknown_outcomes_are_not_scored(self):
        self.forecasts([(0.8, "unknown")] * 12)
        self.assertEqual("not-enough-data", self.make().forecast_calibration()["status"])


class QuizTests(Base):
    def answer_all(self, truthful, confidence):
        def fn(prompt):
            return json.dumps({"answers": [{"n": n, "value": 1000 if not truthful else 0, "confidence": confidence} for n in range(1, QUIZ_SIZE + 1)]})
        return fn

    def test_no_data_means_no_quiz(self):
        self.assertEqual("no-questions", self.make().quiz()["status"])

    def test_questions_come_from_held_data_and_are_stable_for_a_day(self):
        self.seed_world_bank()
        first, again = self.make().questions(), self.make().questions()
        self.assertEqual(QUIZ_SIZE, len(first))
        self.assertEqual([q["truth"] for q in first], [q["truth"] for q in again])
        self.assertLessEqual(max(sum(1 for q in first if q["code"] == c) for c in QUIZ_INDICATORS), 2)

    def test_a_confident_wrong_answerer_is_overconfident_and_an_honest_one_is_not(self):
        self.seed_world_bank()
        wrong_confident = self.make(self.answer_all(False, 0.95)).quiz()
        self.assertEqual(0.0, wrong_confident["accuracy"])
        self.assertGreater(wrong_confident["overconfidence"], 0.9)
        wrong_honest = self.make(self.answer_all(False, 0.05)).quiz()
        self.assertLess(wrong_honest["overconfidence"], 0.1)
        self.assertLess(wrong_honest["brier"], wrong_confident["brier"])

    def test_exact_answers_are_right_within_ten_percent(self):
        self.seed_world_bank()
        questions = self.make().questions()

        def fn(prompt):
            return json.dumps({"answers": [{"n": i + 1, "value": q["truth"] * 1.09, "confidence": 0.9} for i, q in enumerate(questions)]})
        self.assertEqual(1.0, self.make(fn).quiz()["accuracy"])

    def test_unreadable_or_partial_answers_never_score(self):
        self.seed_world_bank()
        self.assertEqual("draft-failed", self.make(lambda p: "no json").quiz()["status"])
        self.assertEqual("draft-failed", self.make(lambda p: RuntimeError("quota")).quiz()["status"])
        self.assertEqual("incomplete", self.make(lambda p: '{"answers": [{"n": 1, "value": 5, "confidence": 0.5}]}').quiz()["status"])


class RunTests(Base):
    def test_one_run_a_day_is_stored_and_summarised_in_thai(self):
        self.seed_world_bank()
        tests = self.make(lambda p: json.dumps({"answers": [{"n": n, "value": 1, "confidence": 0.9} for n in range(1, QUIZ_SIZE + 1)]}))
        self.assertEqual("ran", tests.run_once()["stage"])
        self.assertEqual("already-ran", tests.run_once()["stage"])
        lines = tests.summary()
        self.assertEqual(2, len(lines))
        self.assertIn("มั่นใจเกินจริง", lines[0] if "แบบทดสอบ" in lines[0] else lines[1])
        self.assertTrue(any("ยังไม่มีข้อมูลพอ" in l for l in lines))

    def test_no_summary_before_any_run(self):
        self.assertEqual([], self.make().summary())


if __name__ == "__main__":
    unittest.main()
