import json
import random
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from brain import persona
from brain.beliefs import BeliefSystem
from brain.interests import Interests
from brain.memory import MemoryEngine
from brain.thought_brief import ThoughtBrief

D0 = datetime(2026, 12, 18, tzinfo=timezone.utc)
EXTRACT = "The octopus is a soft-bodied eight-limbed mollusc. " * 5


class Scripted:
    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def generate(self, prompt):
        self.prompts.append(prompt)
        out = self.answers.pop(0)
        if isinstance(out, Exception):
            raise out
        return out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)


class Evaluator:
    def __init__(self, score=5):
        self.score = score

    def evaluate(self, text):
        return {"scores": {"claim_safety": self.score}}


CHOICE = {"topic": "ปลาหมึกยักษ์", "query": "octopus", "why": "ข้อมูลที่เก็บไว้พูดถึงสิ่งที่เรียนรู้จากความเปลี่ยนแปลง", "continues": False}
READ = {"learned": "หมึกยักษ์มีแปดแขนและตัวนิ่ม", "surprising": "ไม่มีกระดูกเลยแต่ยังบีบตัวลอดช่องแคบได้", "question": "ทำไมมันถึงฉลาด"}


def search(query, limit=3):
    return [{"title": "Octopus"}]


def fetch(title):
    return {"title": title, "url": "https://en.wikipedia.org/wiki/Octopus", "extract": EXTRACT}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)
        system = BeliefSystem(self.memory)
        system.form_belief("ข้อมูลเปลี่ยนไปตามเวลา", 0.7, ["https://e.org/a"])
        system.form_belief("ความไม่แน่นอนเป็นเรื่องปกติ", 0.6, ["https://e.org/b"])

    def interests(self, *answers, day=D0, score=5, find=search, get=fetch):
        self.provider = Scripted(*answers)
        return Interests(self.memory, self.provider, evaluator=Evaluator(score), now=day, search=find, fetch=get)


class InterestTests(Base):
    def test_it_chooses_searches_reads_and_stores_with_the_source(self):
        report = self.interests(CHOICE, READ).run_once()
        self.assertEqual("explored", report["stage"])
        record = Interests(self.memory, None).records()[0]
        self.assertEqual("ปลาหมึกยักษ์", record["topic"])
        self.assertEqual("https://en.wikipedia.org/wiki/Octopus", record["url"])
        self.assertIn("แปดแขน", record["learned"])

    def test_the_model_only_sees_the_extract_when_writing_what_it_learned(self):
        self.interests(CHOICE, READ).run_once()
        self.assertIn("octopus is a soft-bodied", self.provider.prompts[1])
        self.assertIn("ใช้เฉพาะข้อความนี้", self.provider.prompts[1])

    def test_the_choice_prompt_forbids_harmful_topics_and_feelings(self):
        self.interests(CHOICE, READ).run_once()
        self.assertIn("ห้ามเลือก", self.provider.prompts[0])
        self.assertIn("ไม่ต้องอ้างว่ารู้สึก", self.provider.prompts[0])

    def test_one_exploration_per_day(self):
        self.interests(CHOICE, READ).run_once()
        self.assertEqual("already-explored", self.interests(day=D0).run_once()["stage"])

    def test_a_url_in_the_choice_is_rejected_before_anything_is_fetched(self):
        calls = []
        report = self.interests(dict(CHOICE, query="http://evil.example/x"), find=lambda q, n=3: calls.append(q)).run_once()
        self.assertEqual("bad-choice", report["stage"])
        self.assertEqual([], calls)

    def test_a_missing_page_is_nothing_found_not_a_made_up_answer(self):
        report = self.interests(CHOICE, find=lambda q, n=3: []).run_once()
        self.assertEqual("nothing-found", report["stage"])
        self.assertEqual([], Interests(self.memory, None).records())

    def test_a_thin_extract_is_not_enough(self):
        report = self.interests(CHOICE, get=lambda t: {"title": t, "url": "u", "extract": "short"}).run_once()
        self.assertEqual("nothing-found", report["stage"])

    def test_claim_safety_gate_blocks_storage(self):
        report = self.interests(CHOICE, READ, score=2).run_once()
        self.assertEqual("safety-gate", report["stage"])
        self.assertEqual([], Interests(self.memory, None).records())

    def test_search_failure_is_reported_not_raised(self):
        def boom(q, n=3):
            raise RuntimeError("HTTP 500")
        self.assertEqual("search-failed", self.interests(CHOICE, find=boom).run_once()["stage"])

    def test_too_little_memory_means_no_exploration(self):
        empty = Interests(MemoryEngine(root=tempfile.mkdtemp()), Scripted(), evaluator=Evaluator(), now=D0, search=search, fetch=fetch)
        self.assertEqual("too-few-memories", empty.run_once()["stage"])

    def test_following_the_same_topic_on_more_days_builds_a_standing_interest(self):
        self.interests(CHOICE, READ, day=D0).run_once()
        self.interests(dict(CHOICE, continues=True), READ, day=D0 + timedelta(days=1)).run_once()
        self.assertEqual([("ปลาหมึกยักษ์", 2)], Interests(self.memory, None).standing())
        self.assertIn("2 วัน", Interests(self.memory, None).summary()[0])
        later = self.interests(CHOICE, READ, day=D0 + timedelta(days=2))
        later.run_once()
        self.assertIn("ปลาหมึกยักษ์ (2)", self.provider.prompts[0])   # the next choice is told what is already followed

    def test_untold_gives_an_id_text_and_the_wikipedia_link(self):
        self.interests(CHOICE, READ).run_once()
        ident, text, links = Interests(self.memory, None).untold()[0]
        self.assertEqual("interest-2026-12-18", ident)
        self.assertIn("เลือกตามอ่านเอง", text)
        self.assertEqual(["https://en.wikipedia.org/wiki/Octopus"], links)


class ClipIsADreamTests(unittest.TestCase):
    def setUp(self):
        self.naming = mock.patch.object(ThoughtBrief, "_naming_event", lambda self: [])
        self.naming.start()
        self.addCleanup(self.naming.stop)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = Path(self.tmp)
        self.memory = MemoryEngine(root=str(self.root / "m"))
        self.memory.remember(category="external_knowledge", content="Bread rises.\n\nSources:\n- B (https://e.org/b)",
                             memory_type="semantic", source="t", importance=3)

    def brief(self, reply=None):
        beats = [{"narration": "ก" * 100, "motif": "river", "mood": "calm"} for _ in range(6)]
        reply = reply or json.dumps({"title": "ภาพในหมอก", "caption": "c", "hashtags": ["x"], "takeaway": "t", "open_question": "q", "beats": beats}, ensure_ascii=False)
        self.provider = Scripted(reply)
        return ThoughtBrief(self.memory, self.provider, evaluator=Evaluator(), root=self.root,
                            now=datetime(2026, 12, 18, 7, 0, tzinfo=ZoneInfo("Asia/Bangkok")))

    def dream(self, day="2026-12-17"):
        record = {"date": day, "tensions": [], "unsure": [],
                  "dream": {"a": "ขนมปังขึ้นฟู", "b": "ฝนตกน้อยลง", "scene": "ก้อนแป้งลอยขึ้นเป็นเมฆ", "what_if": "ถ้าเมฆคือขนมปัง", "links": []}}
        self.memory.remember(category="dreams", content=json.dumps(record, ensure_ascii=False), memory_type="experience", source="t", importance=3)

    def test_the_latest_dream_is_chosen_over_everything_else(self):
        self.dream()
        item = self.brief().pick(random.Random(3))
        self.assertEqual("dream-2026-12-17", item["item_id"])

    def test_the_spotlight_that_facebook_already_covers_is_never_the_clip(self):
        spotlight = {"kind": "world", "item_id": "spotlight-x", "text": "เรื่องที่ชนะ", "sources": [], "first": True}
        with mock.patch("brain.workspace.Workspace.brief_item", lambda self: spotlight):
            for seed in range(8):
                self.assertNotEqual("spotlight-x", self.brief().pick(random.Random(seed))["item_id"])

    def test_a_self_chosen_interest_beats_the_ordinary_rotation(self):
        self.memory.remember(category="interests", content=json.dumps({
            "date": "2026-12-17", "topic": "ปลาหมึก", "why": "w", "title": "Octopus", "url": "https://e.org/o", "learned": "l", "surprising": "", "question": "q"},
            ensure_ascii=False), memory_type="experience", source="t", importance=3)
        self.assertEqual("interest-2026-12-17", self.brief().pick(random.Random(5))["item_id"])

    def test_without_a_dream_the_clip_still_gets_a_story(self):
        self.assertEqual("learned", self.brief().pick(random.Random(1))["kind"])

    def test_dream_clips_say_so_in_the_title_and_the_prompt(self):
        self.dream()
        brief = self.brief()
        report = brief.run_once(random.Random(1))
        data = json.loads(Path(report["path"]).read_text(encoding="utf-8"))
        self.assertTrue(data["title"].startswith(f"ฝันของ{persona.public_name()}: "))
        self.assertLessEqual(len(data["title"]), 90)
        self.assertIn("ฉากฝัน", self.provider.prompts[0])
        self.assertIn("ก้อนแป้งลอยขึ้นเป็นเมฆ", self.provider.prompts[0])


if __name__ == "__main__":
    unittest.main()
