import json
import shutil
import tempfile
import unittest
from datetime import datetime, timezone

from brain.memory import MemoryEngine
from brain.self_portrait import SelfPortrait

DAY1 = datetime(2026, 12, 15, tzinfo=timezone.utc)
DAY8 = datetime(2026, 12, 22, tzinfo=timezone.utc)
GOOD = json.dumps({"good": "ทำนายแล้วตรวจคะแนนตัวเองได้", "weak": "ยังมีข้อมูลน้อยเกินจะสรุป", "unknown": "ยังไม่รู้ว่าผู้ชมเข้าใจไหม",
                   "question": "ฉันแม่นแค่ไหนจริง ๆ เมื่อมีข้อมูลมากพอ", "changed": "คะแนนยังไม่มี"}, ensure_ascii=False)


class Provider:
    def __init__(self, reply=GOOD):
        self.reply, self.prompts = reply, []

    def generate(self, prompt):
        self.prompts.append(prompt)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class Evaluator:
    def __init__(self, safety=5):
        self.safety = safety

    def evaluate(self, text):
        return {"scores": {"claim_safety": self.safety}}


class SelfPortraitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)

    def portrait(self, provider=None, now=DAY1, safety=5):
        return SelfPortrait(self.memory, provider or Provider(), evaluator=Evaluator(safety), now=now)

    def test_facts_are_counted_by_code_from_memory(self):
        self.memory.remember(category="stances", memory_type="belief", source="t", importance=3,
                             content=json.dumps({"claim": "a", "because": "b", "confidence": 0.8, "revises": True}), tags=[])
        self.memory.remember(category="stances", memory_type="belief", source="t", importance=3,
                             content=json.dumps({"claim": "c", "because": "d", "confidence": 0.6, "revises": False}), tags=[])
        self.memory.remember(category="code_proposals", memory_type="action", source="t", importance=3,
                             content=json.dumps({"problem_id": "p", "status": "not-code"}), tags=[])
        facts = self.portrait().facts()
        self.assertEqual(2, facts["stances_recorded"])
        self.assertEqual(1, facts["stances_that_revised_an_earlier_view"])
        self.assertEqual(0.7, facts["average_stated_confidence"])
        self.assertEqual(1, facts["code_problems_it_declined_or_failed"])

    def test_a_portrait_is_written_from_facts_and_offered_to_the_brief(self):
        provider = Provider()
        portrait = self.portrait(provider)
        self.assertEqual("written", portrait.run_once()["stage"])
        self.assertIn("stances_recorded", provider.prompts[0])
        self.assertIn("ห้ามอ้างว่ามีจิตสำนึก", provider.prompts[0])
        (item_id, text, links), = portrait.untold()
        self.assertEqual("self-portrait-2026-12-15", item_id)
        self.assertIn("ไม่ใช่ความรู้สึก", text)
        self.assertIn("ที่ฉันยังบอกไม่ได้", text)

    def test_only_one_portrait_a_week(self):
        self.portrait().run_once()
        self.assertEqual("too-soon", self.portrait(now=datetime(2026, 12, 18, tzinfo=timezone.utc)).run_once()["stage"])

    def test_the_next_portrait_sees_the_previous_one(self):
        self.portrait().run_once()
        provider = Provider()
        self.assertEqual("written", self.portrait(provider, now=DAY8).run_once()["stage"])
        self.assertIn("ภาพตัวเองครั้งก่อน (2026-12-15)", provider.prompts[0])
        self.assertEqual("self-portrait-2026-12-22", self.portrait(now=DAY8).untold()[0][0])

    def test_the_claim_safety_gate_blocks_a_portrait(self):
        portrait = self.portrait(safety=2)
        self.assertEqual("safety-gate", portrait.run_once()["stage"])
        self.assertEqual([], portrait.untold())

    def test_failures_and_missing_parts_write_nothing(self):
        self.assertEqual("draft-failed", self.portrait(Provider(RuntimeError("quota"))).run_once()["stage"])
        self.assertEqual("draft-failed", self.portrait(Provider("not json")).run_once()["stage"])
        self.assertEqual("incomplete", self.portrait(Provider('{"good": "x"}')).run_once()["stage"])
        self.assertEqual([], self.portrait().untold())


if __name__ == "__main__":
    unittest.main()
