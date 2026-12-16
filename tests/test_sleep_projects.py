import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from brain.beliefs import BeliefSystem
from brain.memory import MemoryEngine
from brain.projects import CHAPTERS, ELIGIBLE, Projects
from brain.sleep_review import MIN_BELIEFS, SleepReview

D0 = datetime(2026, 12, 16, tzinfo=timezone.utc)


class Provider:
    def __init__(self, fn):
        self.fn = fn

    def generate(self, prompt):
        out = self.fn(prompt)
        if isinstance(out, Exception):
            raise out
        return out


class Evaluator:
    def __init__(self, score):
        self.score = score

    def evaluate(self, text):
        return {"scores": {"claim_safety": self.score}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)

    def beliefs(self, *statements):
        system = BeliefSystem(self.memory)
        for s in statements:
            system.form_belief(s, 0.7, ["https://e.org/x"])


class SleepReviewTests(Base):
    STATEMENTS = ("A ก่อให้เกิด B", "A ไม่เกี่ยวกับ B เลย", "ฝนตกบ่อยขึ้น", "ฝุ่นลดลงช่วงฝนตก")

    def review(self, fn, evaluator=None, day=D0):
        return SleepReview(self.memory, Provider(fn), evaluator=evaluator, now=day)

    def test_too_few_beliefs_is_not_a_review(self):
        self.beliefs("เรื่องเดียว")
        self.assertEqual("too-few-beliefs", self.review(lambda p: "{}").run_once()["stage"])
        self.assertGreater(MIN_BELIEFS, 1)

    def test_valid_pairs_are_kept_and_nonsense_pairs_are_dropped(self):
        self.beliefs(*self.STATEMENTS)
        answer = json.dumps({"pairs": [{"a": 1, "b": 2, "why": "ข้อแรกว่าเกี่ยว ข้อสองว่าไม่เกี่ยว"}, {"a": 2, "b": 1, "why": "ซ้ำ"},
                                       {"a": 3, "b": 3, "why": "คู่ตัวเอง"}, {"a": 1, "b": 99, "why": "ไม่มีข้อนี้"}, {"a": 1, "b": 3}]})
        report = self.review(lambda p: answer).run_once()
        self.assertEqual("reviewed", report["stage"])
        self.assertEqual(1, len(report["conflicts"]))
        lines = SleepReview(self.memory, None).summary()
        self.assertIn("ขัดกันเอง 1 คู่", lines[0])

    def test_exact_duplicates_are_found_by_code_ignoring_case_and_punctuation(self):
        found = SleepReview.duplicates([{"id": "1", "statement": "Rain, more often!"}, {"id": "2", "statement": "rain more often"},
                                        {"id": "3", "statement": "something else"}])
        self.assertEqual([("1", "2")], found)

    def test_reviews_are_weekly_and_never_change_beliefs(self):
        self.beliefs(*self.STATEMENTS)
        before = len(BeliefSystem(self.memory).active_beliefs())
        self.assertEqual("reviewed", self.review(lambda p: '{"pairs": []}').run_once()["stage"])
        self.assertEqual("too-soon", self.review(lambda p: '{"pairs": []}', day=D0 + timedelta(days=3)).run_once()["stage"])
        self.assertEqual("reviewed", self.review(lambda p: '{"pairs": []}', day=D0 + timedelta(days=7)).run_once()["stage"])
        self.assertEqual(before, len(BeliefSystem(self.memory).active_beliefs()))
        self.assertEqual([], SleepReview(self.memory, None).untold())   # no conflicts -> nothing to tell

    def test_failure_and_safety_gate_store_nothing(self):
        self.beliefs(*self.STATEMENTS)
        self.assertEqual("draft-failed", self.review(lambda p: RuntimeError("quota")).run_once()["stage"])
        answer = json.dumps({"pairs": [{"a": 1, "b": 2, "why": "นิมิตรู้สึกเจ็บปวดเพราะขัดแย้ง"}]})
        self.assertEqual("safety-gate", self.review(lambda p: answer, evaluator=Evaluator(1)).run_once()["stage"])
        self.assertIsNone(SleepReview(self.memory, None).latest())

    def test_conflicts_become_a_brief_item(self):
        self.beliefs(*self.STATEMENTS)
        answer = json.dumps({"pairs": [{"a": 1, "b": 2, "why": "ขัดกัน"}]})
        self.review(lambda p: answer, evaluator=Evaluator(5)).run_once()
        item = SleepReview(self.memory, None).untold()
        self.assertEqual(1, len(item))
        self.assertIn("ยังไม่มีการแก้ความเชื่อใด ๆ", item[0][1])


class ProjectsTests(Base):
    def signal(self, domain, day, magnitude, text="อ่านค่าได้ 10"):
        self.memory.remember(category="signals", memory_type="observation", source="t", importance=2, tags=[],
                             content=json.dumps({"id": f"{domain}-{day}", "domain": domain, "text": text, "magnitude": magnitude, "surprise": 0, "on": day}))

    def seed(self, domain="air", magnitude=0.8, start=D0 - timedelta(days=6), days=7):
        for i in range(days):
            self.signal(domain, (start + timedelta(days=i)).date().isoformat(), magnitude)

    def projects(self, fn=lambda p: '{"chapter": "สัปดาห์นี้ค่าเพิ่มขึ้น"}', day=D0, evaluator=None):
        return Projects(self.memory, Provider(fn), evaluator=evaluator, now=day)

    def test_no_subject_without_enough_signals(self):
        self.assertEqual("no-subject", self.projects().run_once()["stage"])
        self.seed("history", 1.0)
        self.assertEqual("no-subject", self.projects().run_once()["stage"])   # one-off anniversaries do not make a series

    def test_a_baht_project_is_history_only_and_always_carries_the_not_advice_line(self):
        from brain.projects import NOT_ADVICE
        self.seed("money", 0.9)
        report = self.projects(lambda p: '{"chapter": "บาทอ่อนลงเมื่อเทียบดอลลาร์ในสามสิบวัน"}').run_once()
        self.assertEqual("money", report["domain"])
        self.assertTrue(report["text"].endswith(NOT_ADVICE))

    def test_it_follows_the_strongest_eligible_domain_and_writes_chapter_one(self):
        self.seed("air", 0.8)
        self.seed("weather", 0.3)
        report = self.projects().run_once()
        self.assertEqual("chapter", report["stage"])
        self.assertEqual("air", report["domain"])
        self.assertEqual(1, report["n"])
        self.assertIn("โปรเจกต์ที่ติดตามอยู่: air", self.projects().summary()[0])
        self.assertIn("ตอนที่ 1 จาก", self.projects().untold()[0][1])

    def test_a_chapter_is_due_every_seven_days_and_the_sixth_closes_the_project(self):
        self.seed("air", 0.8, days=7)
        day = D0
        self.assertEqual("chapter", self.projects(day=day).run_once()["stage"])
        self.assertEqual("not-due", self.projects(day=day + timedelta(days=3)).run_once()["stage"])
        for week in range(1, CHAPTERS):
            day = D0 + timedelta(days=7 * week)
            for i in range(7):
                self.signal("air", (day - timedelta(days=i)).date().isoformat(), 0.8)
            report = self.projects(day=day).run_once()
            self.assertEqual("final" if week == CHAPTERS - 1 else "chapter", report["type"], week)
        self.assertEqual(CHAPTERS, report["n"])
        self.assertIsNone(self.projects(day=day).current())
        self.assertEqual("not-due", self.projects(day=day).run_once()["stage"])   # a finished project does not restart the same day

    def test_failures_and_the_safety_gate_write_no_chapter(self):
        self.seed("air", 0.8)
        self.assertEqual("draft-failed", self.projects(lambda p: RuntimeError("quota")).run_once()["stage"])
        self.assertEqual("draft-failed", self.projects(lambda p: '{"chapter": ""}').run_once()["stage"])
        self.assertEqual("safety-gate", self.projects(evaluator=Evaluator(1)).run_once()["stage"])
        self.assertEqual([], self.projects().untold())


if __name__ == "__main__":
    unittest.main()
