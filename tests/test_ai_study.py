import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from brain.ai_study import CAVEAT, AIStudy
from brain.dashboard import collect, render
from brain.memory import MemoryEngine
from brain.memory_graph import build as build_graph
from brain.thought_brief import ThoughtBrief

D0 = datetime(2026, 12, 20, 3, tzinfo=timezone.utc)
ABSTRACT = "We propose a method that trains language models to refuse harmful requests while keeping answers useful. " * 3


def paper(i, abstract=ABSTRACT):
    return {"id": f"2612.0000{i}", "title": f"Paper {i}", "abstract": abstract, "url": f"https://arxiv.org/abs/2612.0000{i}", "published": "2026-12-19"}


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


CHOICE = {"pick": 2, "why_chosen": "เกี่ยวกับความปลอดภัยของ AI ที่คนใช้จริง"}
READ = {"claim": "ผู้เขียนอ้างว่าวิธีนี้ทำให้โมเดลปฏิเสธคำขอที่เป็นอันตรายได้ดีขึ้น", "matters": "ถ้าจริง ผู้ใช้จะเจอคำตอบอันตรายน้อยลง",
        "limits": "บทคัดย่อไม่ได้บอกว่าทดสอบกับคำขอจริงของคนทั่วไปหรือไม่", "question": "ผลนี้ใช้ได้กับภาษาไทยหรือเปล่า"}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)

    def study(self, provider, papers=None, day=0, score=5):
        return AIStudy(self.memory, provider, evaluator=Evaluator(score), now=D0 + timedelta(days=day),
                       fetch=lambda: papers if papers is not None else [paper(1), paper(2), paper(3)])


class StudyTests(Base):
    def test_a_study_stores_the_chosen_paper_with_claim_limits_and_question(self):
        report = self.study(Scripted(CHOICE, READ)).run_once()
        self.assertEqual("studied", report["stage"])
        r = AIStudy(self.memory, None).records()[0]
        self.assertEqual(("2612.00002", "Paper 2"), (r["arxiv_id"], r["title"]))
        self.assertEqual((READ["limits"], READ["question"]), (r["limits"], r["question"]))

    def test_the_reading_prompt_contains_only_the_abstract_and_the_preprint_caveat(self):
        provider = Scripted(CHOICE, READ)
        self.study(provider).run_once()
        self.assertIn(ABSTRACT[:80], provider.prompts[1])
        self.assertIn("พรีปรินต์", provider.prompts[1])
        self.assertIn("ใช้เฉพาะบทคัดย่อนี้", provider.prompts[1])

    def test_only_once_a_day(self):
        self.study(Scripted(CHOICE, READ)).run_once()
        self.assertEqual("already-studied", self.study(Scripted()).run_once()["stage"])

    def test_papers_already_studied_are_not_shown_again(self):
        self.study(Scripted(CHOICE, READ)).run_once()
        provider = Scripted({"pick": 1, "why_chosen": "x"}, READ)
        self.study(provider, day=1).run_once()
        self.assertNotIn("Paper 2", provider.prompts[0])
        self.assertEqual({"2612.00002", "2612.00001"}, {r["arxiv_id"] for r in AIStudy(self.memory, None).records()})

    def test_a_pick_outside_the_list_is_rejected_and_nothing_is_stored(self):
        report = self.study(Scripted({"pick": 9, "why_chosen": "x"})).run_once()
        self.assertEqual("draft-failed", report["stage"])
        self.assertEqual([], AIStudy(self.memory, None).records())

    def test_a_note_without_limits_is_not_kept(self):
        report = self.study(Scripted(CHOICE, dict(READ, limits=""))).run_once()
        self.assertEqual("nothing-usable", report["stage"])
        self.assertEqual([], AIStudy(self.memory, None).records())

    def test_claim_safety_gate_blocks_consciousness_claims(self):
        report = self.study(Scripted(CHOICE, READ), score=2).run_once()
        self.assertEqual("safety-gate", report["stage"])
        self.assertEqual([], AIStudy(self.memory, None).records())

    def test_fetch_failure_and_short_abstracts_do_not_crash(self):
        def boom():
            raise RuntimeError("HTTP 503")
        failing = AIStudy(self.memory, Scripted(), evaluator=Evaluator(), now=D0, fetch=boom)
        self.assertEqual("fetch-failed", failing.run_once()["stage"])
        self.assertEqual("nothing-new", self.study(Scripted(), papers=[paper(1, "too short")]).run_once()["stage"])

    def test_retelling_always_carries_the_caveat_and_the_limits(self):
        self.study(Scripted(CHOICE, READ)).run_once()
        ident, text, links = AIStudy(self.memory, None).untold()[0]
        self.assertEqual("ai-2026-12-20", ident)
        self.assertIn(CAVEAT, text)
        self.assertIn(READ["limits"], text)
        self.assertEqual(["https://arxiv.org/abs/2612.00002"], links)


class PoolTests(Base):
    def test_the_note_enters_the_clip_and_dream_pools_and_the_graph_and_dashboard(self):
        self.study(Scripted(CHOICE, READ)).run_once()
        ids = [i["item_id"] for i in ThoughtBrief(self.memory, None).items()]
        self.assertIn("ai-2026-12-20", ids)
        nodes = build_graph(self.memory)["nodes"]
        self.assertTrue(any(n["id"].endswith("ai-2026-12-20") or n["label"].startswith("AI:") for n in nodes))
        page = render(collect(self.memory, now=D0, clips={"last_published": None, "days_since": None, "ready": 0, "dates": []}))
        self.assertIn("นิมิตศึกษา AI", page)
        self.assertIn("Paper 2", page)

    def test_an_ai_item_is_picked_ahead_of_ordinary_rotation(self):
        self.study(Scripted(CHOICE, READ)).run_once()
        brief = ThoughtBrief(self.memory, None)
        items = [i for i in brief.items() if i["item_id"].startswith("ai-")]
        ordinary = {"item_id": "world-1", "kind": "world", "text": "t", "links": []}
        brief.items = lambda: [ordinary] + items
        self.assertEqual("ai-2026-12-20", brief.pick()["item_id"])


if __name__ == "__main__":
    unittest.main()
