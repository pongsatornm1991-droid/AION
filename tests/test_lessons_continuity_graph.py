import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from brain import memory_graph
from brain.beliefs import BeliefSystem
from brain.continuity import Continuity
from brain.lessons import EFFECT_MIN, Lessons
from brain.memory import MemoryEngine
from brain.predictions import Predictions

D0 = datetime(2026, 12, 19, tzinfo=timezone.utc)


class Scripted:
    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def generate(self, prompt):
        self.prompts.append(prompt)
        out = self.answers.pop(0)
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

    def forecast(self, pid, p, outcome, made_on="2026-12-10", resolved_on="2026-12-17"):
        self.memory.remember(category="predictions", memory_type="forecast", source="t", importance=3, content=json.dumps(
            {"type": "made", "id": pid, "claim": f"เหตุการณ์ {pid} จะเกิดขึ้นภายในสัปดาห์หน้า", "probability": p, "why": "คิดว่าน่าจะเกิด", "made_on": made_on,
             "due_on": "2026-12-17", "link": f"https://e.org/{pid}", "source": "s", "headline": "h"}, ensure_ascii=False))
        self.memory.remember(category="predictions", memory_type="forecast", source="t", importance=3, content=json.dumps(
            {"type": "resolved", "id": pid, "outcome": outcome, "evidence": "ข่าวตามมา", "evidence_link": "", "resolved_on": resolved_on}, ensure_ascii=False))


class LessonTests(Base):
    RULE = {"went_wrong": "มองข้ามว่านโยบายมักล่าช้า", "rule": "ตรวจกำหนดการอย่างเป็นทางการก่อนให้ความน่าจะเป็นสูง"}

    def lessons(self, *answers, score=5):
        self.provider = Scripted(*answers)
        return Lessons(self.memory, self.provider, evaluator=Evaluator(score), now=D0)

    def test_only_confident_misses_become_lessons(self):
        self.forecast("a", 0.85, "no")      # confident, wrong  -> lesson
        self.forecast("b", 0.85, "yes")     # confident, right
        self.forecast("c", 0.55, "no")      # wrong but not confident
        self.forecast("d", 0.1, "yes")      # confident the other way, wrong -> lesson
        self.assertEqual({"a", "d"}, {pid for pid, _, _ in self.lessons().candidates()})

    def test_a_lesson_is_written_once_and_shown_before_the_next_forecast(self):
        self.forecast("a", 0.85, "no")
        self.assertEqual("written", self.lessons(self.RULE).run_once()["stage"])
        self.assertEqual("no-new-mistakes", self.lessons().run_once()["stage"])
        self.assertEqual([self.RULE["rule"]], Lessons(self.memory, None).in_view())
        self.assertIn(self.RULE["rule"], Predictions(self.memory, None)._lesson_lines())

    def test_the_safety_gate_and_a_missing_rule_block_a_lesson(self):
        self.forecast("a", 0.85, "no")
        self.assertEqual("nothing-usable", self.lessons(self.RULE, score=2).run_once()["stage"])
        self.assertEqual("nothing-usable", self.lessons({"went_wrong": "x", "rule": ""}).run_once()["stage"])
        self.assertEqual([], Lessons(self.memory, None).records())

    def test_the_effect_is_not_claimed_until_there_is_enough_data(self):
        self.forecast("a", 0.85, "no", made_on="2026-12-10")
        self.lessons(self.RULE).run_once()
        effect = Lessons(self.memory, None).effect()
        self.assertFalse(effect["enough"])

    def test_the_effect_compares_before_and_after_the_first_rule(self):
        for i in range(EFFECT_MIN):
            self.forecast(f"b{i}", 0.9, "no", made_on="2026-12-01")      # bad before
        for i in range(EFFECT_MIN):
            self.forecast(f"g{i}", 0.7, "yes", made_on="2026-12-20")     # good after
        Lessons(self.memory, None)
        self.memory.remember(category="mistake_lessons", memory_type="experience", source="t", importance=3,
                             content=json.dumps({"date": "2026-12-19", "prediction": "b0", "claim": "c", "stated": 0.9, "outcome": "no", "went_wrong": "w", "rule": "ตรวจกำหนดการก่อน"}, ensure_ascii=False))
        effect = Lessons(self.memory, None).effect()
        self.assertTrue(effect["enough"])
        self.assertTrue(effect["better"])


class ContinuityTests(Base):
    def stance(self, claim, days_ago):
        self.memory.remember(category="stances", memory_type="belief", source="t", importance=3,
                             content=json.dumps({"claim": claim, "because": "เหตุผลของเรื่องนี้", "confidence": 0.6, "would_change_if": "x"}, ensure_ascii=False))
        entries = self.memory.all("stances")
        entries[-1]["timestamp"] = (D0 - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")
        self.memory._write_entries("stances", entries)

    def seeded(self):
        self.stance("ข่าวหลายภาษาช่วยให้เห็นมุมต่างได้ดีที่สุด", 12)
        self.stance("การทำนายระยะสั้นแม่นกว่าระยะยาวเสมอ", 10)
        self.stance("ข้อมูลเปิดมีอคติน้อยกว่าข่าวเสมอ", 9)
        self.stance("ข่าวหลายภาษาช่วยได้ แต่ต้องดูว่าใครเป็นคนแปล", 2)
        self.stance("การทำนายระยะสั้นแม่นกว่า แต่เฉพาะเรื่องที่มีกำหนดการชัด", 1)

    def continuity(self, *answers, score=5):
        self.provider = Scripted(*answers)
        return Continuity(self.memory, self.provider, evaluator=Evaluator(score), now=D0)

    ANSWER = {"changed": [{"old": 2, "new": 2, "what": "จากแม่นกว่าเสมอเป็นแม่นกว่าเฉพาะเรื่องมีกำหนดการ", "because": "ข้อความล่าสุดเพิ่มเงื่อนไขกำหนดการชัด"},
                          {"old": 9, "new": 1, "what": "เรื่องที่ไม่มีอยู่จริง", "because": "x"}],
              "held": [{"old": 1, "new": 1, "note": "ยังเห็นว่าข่าวหลายภาษามีประโยชน์"}]}

    def test_too_early_without_old_and_recent_stances(self):
        self.assertEqual("too-early", self.continuity().run_once()["stage"])

    def test_it_compares_old_with_recent_and_drops_references_that_do_not_exist(self):
        self.seeded()
        report = self.continuity(self.ANSWER).run_once()
        self.assertEqual("written", report["stage"])
        record = Continuity(self.memory, None).records()[0]
        self.assertEqual(1, len(record["changed"]))                 # the bogus reference to old #9 is gone
        self.assertIn("แม่นกว่า", record["changed"][0]["then"])
        self.assertEqual(3, record["old_n"])
        self.assertEqual(2, record["new_n"])
        self.assertIn("เปลี่ยน 1 เรื่อง", Continuity(self.memory, None).summary()[0])

    def test_the_model_sees_the_texts_and_only_those(self):
        self.seeded()
        self.continuity(self.ANSWER).run_once()
        self.assertIn("ความเห็นเก่า 1", self.provider.prompts[0])
        self.assertIn("ใช้เฉพาะรายการด้านล่าง", self.provider.prompts[0])

    def test_once_a_week_and_the_safety_gate_applies(self):
        self.seeded()
        self.assertEqual("safety-gate", self.continuity(self.ANSWER, score=2).run_once()["stage"])
        self.assertEqual("written", self.continuity(self.ANSWER).run_once()["stage"])
        self.assertEqual("not-due", self.continuity(self.ANSWER).run_once()["stage"])

    def test_it_feeds_the_workspace_as_an_untold_item(self):
        self.seeded()
        self.continuity(self.ANSWER).run_once()
        ident, text, _ = Continuity(self.memory, None).untold()[0]
        self.assertEqual("continuity-2026-12-19", ident)
        self.assertIn("ที่เปลี่ยน", text)


class GraphTests(Base):
    def test_links_come_from_shared_sources_dreams_and_follow_chains(self):
        a = "ข้อมูลสุขภาพโลกชี้ว่าอัตราการเสียชีวิตของเด็กเล็กลดลงเมื่ออายุขัยสูงขึ้นในเกือบทุกประเทศ"
        b = "ฝุ่น PM2.5 ในกรุงเทพฯ เกินค่าแนะนำขององค์การอนามัยโลกเกือบทุกวันในสัปดาห์นี้อย่างต่อเนื่อง"
        system = BeliefSystem(self.memory)
        system.form_belief(a, 0.7, ["https://e.org/shared"])
        system.form_belief(b, 0.6, ["https://e.org/shared"])
        self.memory.remember(category="dreams", memory_type="experience", source="t", importance=3, content=json.dumps(
            {"date": "2026-12-17", "tensions": [], "unsure": [], "dream": {"a": a, "b": b, "scene": "ภาพในหมอก", "what_if": "ถ้า", "links": []}}, ensure_ascii=False))
        for day in ("2026-12-10", "2026-12-11"):
            self.memory.remember(category="interests", memory_type="experience", source="t", importance=3, content=json.dumps(
                {"date": day, "topic": "หมึก", "why": "w", "title": "t", "url": "", "learned": "l", "surprising": "", "question": "q"}, ensure_ascii=False))
        graph = memory_graph.build(self.memory)
        kinds = {e["kind"] for e in graph["edges"]}
        self.assertTrue({"source", "dream", "follow", "hub"} <= kinds)
        ids = {n["id"] for n in graph["nodes"]}
        for e in graph["edges"]:
            self.assertTrue(e["a"] in ids and e["b"] in ids and e["a"] != e["b"])
        self.assertEqual(len({(min(e["a"], e["b"]), max(e["a"], e["b"]), e["kind"]) for e in graph["edges"]}), len(graph["edges"]))

    def test_an_empty_memory_gives_an_empty_graph_not_an_error(self):
        graph = memory_graph.build(self.memory)
        self.assertEqual([], graph["nodes"])


if __name__ == "__main__":
    unittest.main()
