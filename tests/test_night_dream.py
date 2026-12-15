import json
import tempfile
import unittest
from datetime import datetime, timezone

from brain.memory import MemoryEngine
from brain.night_dream import NightDream


class Provider:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def generate(self, prompt):
        self.prompts.append(prompt)
        return self.reply


class Evaluator:
    def __init__(self, safety=5):
        self.safety = safety

    def evaluate(self, text):
        return {"scores": {"claim_safety": self.safety}}


REPLY = json.dumps({
    "tensions": [{"a": 1, "b": 2, "why": "สองเรื่องนี้ดึงกันเพราะเรื่องหนึ่งเน้นความเร็ว อีกเรื่องเน้นความถูกต้อง"}],
    "unsure": [{"item": 3, "why": "มีแหล่งเดียว"}],
    "dream": {"a": 1, "b": 3, "scene": "สะพานหมึกข้ามหมอกที่ปลายทางเป็นคำถาม", "what_if": "ถ้าความเร็วกับความถูกต้องเดินสวนกันบนสะพานจะเกิดอะไร"},
}, ensure_ascii=False)


class NightDreamTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.memory = MemoryEngine(root=self.tmp.name)
        for n, text in enumerate(("Speed matters", "Accuracy matters", "A thing learned once")):
            self.memory.remember(category="external_knowledge", memory_type="semantic", source="web-learning", importance=3,
                                 content=f"{text}\n\nSources:\n- x (https://example.org/{n})")

    def tearDown(self):
        self.tmp.cleanup()

    def dream(self, reply=REPLY, safety=5, day=16):
        return NightDream(self.memory, Provider(reply), evaluator=Evaluator(safety),
                          now=datetime(2026, 12, day, 20, 40, tzinfo=timezone.utc))

    def test_a_night_records_tensions_doubts_and_one_dream_scene(self):
        report = self.dream().run_once()
        self.assertEqual({"stage": "dreamt", "tensions": 1, "unsure": 1, "dream": True}, report)
        record = json.loads(self.memory.all("dreams")[0]["content"])
        self.assertEqual("2026-12-16", record["date"])
        self.assertIn("https://example.org/0", record["dream"]["links"])

    def test_it_dreams_once_a_night_and_needs_enough_memories(self):
        self.dream().run_once()
        self.assertEqual("already-dreamt", self.dream().run_once()["stage"])
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual("too-few-memories", NightDream(MemoryEngine(root=empty), Provider(REPLY), evaluator=Evaluator()).run_once()["stage"])

    def test_the_prompt_frames_the_dream_as_a_metaphor_and_forbids_new_facts(self):
        night = self.dream()
        night.run_once()
        prompt = night.provider.prompts[0]
        self.assertIn("ไม่ได้หมายความว่าคุณหลับหรือรู้สึกอะไร", prompt)
        self.assertIn("ห้ามเติมข้อเท็จจริงใหม่", prompt)

    def test_bad_references_and_unsafe_text_are_not_kept(self):
        junk = json.dumps({"tensions": [{"a": 1, "b": 1, "why": "x"}, {"a": 99, "b": 2, "why": "y"}], "unsure": [], "dream": {"a": 1}})
        self.assertEqual("nothing-usable", self.dream(junk).run_once()["stage"])
        self.assertEqual("draft-failed", self.dream("not json").run_once()["stage"])
        self.assertEqual("safety-gate", self.dream(safety=1, day=17).run_once()["stage"])
        self.assertEqual([], [e for e in self.memory.all("dreams") if "2026-12-17" in e["content"]])

    def test_the_latest_dream_offers_story_items_with_sources(self):
        self.dream().run_once()
        items = {i[0]: i for i in self.dream(day=17).untold()}
        self.assertEqual({"dream-2026-12-16", "tension-2026-12-16", "unsure-2026-12-16"}, set(items))
        self.assertIn("ในความหมายเปรียบเทียบ", items["dream-2026-12-16"][2])
        self.assertTrue(items["dream-2026-12-16"][3])


if __name__ == "__main__":
    unittest.main()
