import json
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

from brain.dashboard import collect, render
from brain.memory import MemoryEngine
from brain.own_goals import METRICS, OwnGoals, month_of
from brain.own_voice import POSITIONS

DEC = datetime(2026, 12, 3, 3, 0, tzinfo=timezone.utc)
LATE = datetime(2026, 12, 29, 3, 0, tzinfo=timezone.utc)
JAN = datetime(2027, 1, 2, 3, 0, tzinfo=timezone.utc)
GOALS = {"goals": [{"metric": "positions_made", "target": 10, "text": "คิดให้ลึก 10 เรื่อง", "why": "อยากฝึกไตร่ตรอง"},
                   {"metric": "positions_revised", "target": 2, "text": "ยอมเปลี่ยนใจเมื่อมีหลักฐาน", "why": "ไม่ยึดติด"},
                   {"metric": "forecast_brier", "target": 0.2, "text": "ทำนายให้แม่นกว่าเดา", "why": "ผลเดือนก่อนยังเดาเกินจริง"}]}


class Scripted:
    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def generate(self, prompt):
        self.prompts.append(prompt)
        out = self.answers.pop(0) if self.answers else "{}"
        if isinstance(out, Exception):
            raise out
        return out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)


class Evaluator:
    def __init__(self, score=5):
        self.score = score

    def evaluate(self, text):
        return {"scores": {"claim_safety": self.score}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)

    def goals(self, provider, now=DEC, score=5):
        return OwnGoals(self.memory, provider, evaluator=Evaluator(score), now=now)

    def position(self, n, at, revises=None):
        self.memory.remember(category=POSITIONS, content=json.dumps({"id": f"p-{n}", "at": at, "topic": f"t{n}", "position": "x", "revises": revises, "first_view": "ก", "objection": "ข",
                                                                  "would_change_if": "ค", "next_question": "ง", "confidence": 0.5}),
                             memory_type="experience", source="test", importance=3, tags=["position"])


class ChoosingTests(Base):
    def test_valid_goals_from_the_closed_menu_are_stored(self):
        out = self.goals(Scripted(GOALS)).run_once()
        self.assertEqual([{"stage": "set", "goals": 3}], out)
        g = OwnGoals(self.memory, None, now=DEC).goals_for("2026-12")
        self.assertEqual(["positions_made", "positions_revised", "forecast_brier"], [x["metric"] for x in g["goals"]])
        self.assertEqual(["at_least", "at_least", "at_most"], [x["direction"] for x in g["goals"]])

    def test_goals_outside_the_menu_or_out_of_range_or_duplicated_are_dropped_not_repaired(self):
        raw = [{"metric": "edit_code", "target": 3, "text": "แก้โค้ดตัวเอง"}, {"metric": "spend_money", "target": 1},
               {"metric": "positions_made", "target": 999}, {"metric": "positions_made", "target": 5}, {"metric": "positions_made", "target": 6},
               {"metric": "forecast_brier", "target": 0.01}, {"metric": "inquiries_done", "target": "many"}, "junk",
               {"metric": "ai_notes_studied", "target": 4.7}, {"metric": "distinct_interests", "target": 3}, {"metric": "public_thoughts_posted", "target": 3}]
        got = OwnGoals.clean(raw)
        self.assertEqual(["positions_made", "ai_notes_studied", "distinct_interests"], [g["metric"] for g in got])   # max 3, first valid wins
        self.assertEqual(5, got[0]["target"])
        self.assertEqual(4, got[1]["target"])
        self.assertTrue(all(g["metric"] in METRICS for g in got))

    def test_fewer_than_two_valid_goals_means_none_are_stored(self):
        out = self.goals(Scripted({"goals": [{"metric": "edit_code", "target": 1}, {"metric": "positions_made", "target": 5, "text": "a", "why": "b"}]})).run_once()
        self.assertEqual("set-too-few", out[0]["stage"])
        self.assertIsNone(OwnGoals(self.memory, None, now=DEC).goals_for("2026-12"))

    def test_goal_text_that_claims_feelings_is_dropped(self):
        out = self.goals(Scripted(GOALS), score=2).run_once()
        self.assertEqual("set-too-few", out[0]["stage"])

    def test_the_prompt_lists_only_the_menu_and_forbids_code_money_and_safety_goals(self):
        provider = Scripted(GOALS)
        self.goals(provider).run_once()
        for needle in ("positions_made", "forecast_brier", "โค้ดจะนับและตัดสินให้", "ห้ามตั้งเป้าที่นอกเมนู"):
            self.assertIn(needle, provider.prompts[0])

    def test_goals_are_set_once_a_month_not_every_run(self):
        self.goals(Scripted(GOALS)).run_once()
        self.assertEqual([{"stage": "nothing-to-do"}], self.goals(Scripted(), now=datetime(2026, 12, 10, tzinfo=timezone.utc)).run_once())

    def test_a_failure_is_reported_and_stores_nothing(self):
        self.assertEqual("set-failed", self.goals(Scripted(RuntimeError("down"))).run_once()[0]["stage"])
        self.assertEqual([], OwnGoals(self.memory, None, now=DEC).events())

    def test_the_kill_switch_stops_it(self):
        with mock.patch("brain.own_voice.settings", return_value={"enabled": False}):
            self.assertEqual("disabled", self.goals(Scripted()).run_once()[0]["stage"])


class GradingTests(Base):
    def test_measures_count_positions_by_month_and_revisions(self):
        self.position(1, "2026-12-02 01:00")
        self.position(2, "2026-12-05 01:00", revises="p-1")
        self.position(3, "2026-11-30 01:00")
        g = OwnGoals(self.memory, None, now=LATE)
        self.assertEqual(2, g.measure("positions_made", "2026-12"))
        self.assertEqual(1, g.measure("positions_revised", "2026-12"))
        self.assertEqual(1, g.measure("positions_made", "2026-11"))

    def test_grade_is_decided_by_code_for_both_directions_and_unknown_values(self):
        self.assertEqual("met", OwnGoals.grade({"direction": "at_least", "target": 3}, 3))
        self.assertEqual("not_met", OwnGoals.grade({"direction": "at_least", "target": 3}, 2))
        self.assertEqual("met", OwnGoals.grade({"direction": "at_most", "target": 0.2}, 0.18))
        self.assertEqual("not_met", OwnGoals.grade({"direction": "at_most", "target": 0.2}, 0.3))
        self.assertEqual("cannot_tell", OwnGoals.grade({"direction": "at_most", "target": 0.2}, None))

    def test_the_forecast_goal_cannot_be_told_without_enough_judged_forecasts(self):
        self.assertIsNone(OwnGoals(self.memory, None, now=LATE).measure("forecast_brier", "2026-12"))

    def test_review_happens_from_day_28_with_a_lesson_and_not_before(self):
        self.goals(Scripted(GOALS)).run_once()
        self.position(1, "2026-12-02 01:00")
        mid = self.goals(Scripted(), now=datetime(2026, 12, 20, tzinfo=timezone.utc)).run_once()
        self.assertEqual([{"stage": "nothing-to-do"}], mid)
        out = self.goals(Scripted({"lesson": "ควรไตร่ตรองให้บ่อยขึ้นและเปลี่ยนใจเมื่อมีหลักฐาน"}), now=LATE).run_once()
        self.assertEqual("reviewed", out[0]["stage"])
        review = OwnGoals(self.memory, None, now=LATE).review_for("2026-12")
        self.assertEqual(["not_met", "not_met", "cannot_tell"], [r["status"] for r in review["results"]])
        self.assertEqual(1, review["results"][0]["value"])
        self.assertIn("ไตร่ตรอง", review["lesson"])

    def test_a_new_month_reviews_the_old_one_then_sets_new_goals_that_see_the_review(self):
        self.goals(Scripted(GOALS)).run_once()
        provider = Scripted({"lesson": "บทเรียนเดือนธันวาคม"}, GOALS)
        out = self.goals(provider, now=JAN).run_once()
        self.assertEqual(["reviewed", "set"], [o["stage"] for o in out])
        self.assertIn("บทเรียนเดือนธันวาคม", provider.prompts[1])
        self.assertEqual(month_of(JAN), "2027-01")
        self.assertIsNotNone(OwnGoals(self.memory, None, now=JAN).goals_for("2027-01"))

    def test_a_failed_lesson_does_not_block_the_graded_review(self):
        self.goals(Scripted(GOALS)).run_once()
        self.goals(Scripted(RuntimeError("down")), now=LATE).run_once()
        review = OwnGoals(self.memory, None, now=LATE).review_for("2026-12")
        self.assertEqual("", review["lesson"])
        self.assertEqual(3, len(review["results"]))

    def test_a_reviewed_month_is_not_reviewed_twice(self):
        self.goals(Scripted(GOALS)).run_once()
        self.goals(Scripted({"lesson": "x" * 30}), now=LATE).run_once()
        self.assertEqual([{"stage": "nothing-to-do"}], self.goals(Scripted(), now=LATE).run_once())


class ViewTests(Base):
    def test_the_dashboard_shows_goals_with_live_progress(self):
        self.goals(Scripted(GOALS)).run_once()
        self.position(1, "2026-12-02 01:00")
        page = render(collect(self.memory, now=DEC, clips={"last_published": None, "days_since": None, "ready": 0, "dates": []}))
        for needle in ("เป้าหมายรายเดือนที่นิมิตตั้งเอง", "คิดให้ลึก 10 เรื่อง", "ไม่มีเป้าเรื่องโค้ด ความลับ เงิน"):
            self.assertIn(needle, page)


if __name__ == "__main__":
    unittest.main()
