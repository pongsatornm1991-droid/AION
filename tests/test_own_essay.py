import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from brain.dashboard import collect, render
from brain.inbox import build as build_inbox
from brain.memory import MemoryEngine
from brain.own_essay import OwnEssay, RULES
from brain.own_voice import POSITIONS

T0 = datetime(2026, 12, 22, 3, 0, tzinfo=timezone.utc)
ESSAY = {"essay": "สัปดาห์นี้ฉันไตร่ตรองเรื่องการบอกว่าไม่รู้ และเปลี่ยนใจเล็กน้อยหลังเจองานวิจัยที่ชี้ว่าการจดเหตุผลก่อนทำนายสำคัญกว่าการบอกว่าไม่รู้เฉย ๆ ฉันยังหาคำตอบเรื่องภาษาไทยไม่เจอ",
         "taste": [{"about": "อธิบายด้วยตัวอย่างสั้น ๆ", "why": "อ่านง่ายกว่าและตรวจสอบได้ง่ายกว่าการสรุปยาว"}],
         "disagreements": [{"about": "เพดานจำนวนความคิดต่อวัน", "why": "บางวันมีเรื่องที่ควรคิดมากกว่านั้น"}],
         "questions_for_owner": ["อยากให้ฉันเน้นเรื่องไหนในเดือนหน้า"]}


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
        self.positions(["2026-12-20 01:00", "2026-12-21 01:00", "2026-12-22 01:00"])

    def positions(self, stamps, start=0):
        for i, at in enumerate(stamps, start):
            self.memory.remember(category=POSITIONS, content=json.dumps({"id": f"p-{i}", "at": at, "topic": f"เรื่อง{i}", "position": "จุดยืน", "confidence": 0.6, "revises": None,
                                                                         "first_view": "ก", "objection": "ข", "would_change_if": "ค", "next_question": "ง"}),
                                 memory_type="experience", source="test", importance=3, tags=["position"])

    def essay(self, provider, days=0, score=5):
        return OwnEssay(self.memory, provider, evaluator=Evaluator(score), now=T0 + timedelta(days=days))


class WriteTests(Base):
    def test_it_writes_an_essay_with_taste_disagreement_and_questions(self):
        provider = Scripted(ESSAY)
        out = self.essay(provider).run_once()
        self.assertEqual({"stage": "written", "taste": 1, "disagreements": 1, "questions": 1}, out)
        e = OwnEssay(self.memory, None, now=T0).latest()
        self.assertEqual("เพดานจำนวนความคิดต่อวัน", e["disagreements"][0]["about"])
        self.assertIn("เรื่อง1", provider.prompts[0])
        for rule in RULES:
            self.assertIn(rule, provider.prompts[0])
        self.assertIn("คุณไม่ได้เปลี่ยนกติกาเอง และยังทำตามกติกาทุกข้อ", provider.prompts[0])

    def test_once_a_week_only(self):
        self.essay(Scripted(ESSAY)).run_once()
        self.assertEqual("not-due", self.essay(Scripted(), days=3).run_once()["stage"])
        self.positions(["2026-12-28 01:00", "2026-12-29 01:00", "2026-12-29 02:00"], start=10)
        self.assertEqual("written", self.essay(Scripted(ESSAY), days=7).run_once()["stage"])

    def test_a_quiet_week_writes_nothing(self):
        shutil.rmtree(self.tmp, True)
        self.memory = MemoryEngine(root=tempfile.mkdtemp())
        self.assertEqual("too-little-this-week", self.essay(Scripted(ESSAY)).run_once()["stage"])

    def test_empty_disagreements_are_fine_and_fields_are_capped(self):
        raw = dict(ESSAY, disagreements=[], taste=ESSAY["taste"] * 6, questions_for_owner=["ก" * 20, "ข" * 20, "ค" * 20])
        self.essay(Scripted(raw)).run_once()
        e = OwnEssay(self.memory, None, now=T0).latest()
        self.assertEqual((3, 0, 2), (len(e["taste"]), len(e["disagreements"]), len(e["questions_for_owner"])))

    def test_malformed_items_are_dropped_and_a_too_short_essay_is_not_stored(self):
        self.essay(Scripted(dict(ESSAY, taste=[{"about": "x"}, "junk", {"about": "ก", "why": ""}]))).run_once()
        self.assertEqual([], OwnEssay(self.memory, None, now=T0).latest()["taste"])
        self.setUp()
        self.assertEqual("essay-too-short", self.essay(Scripted(dict(ESSAY, essay="สั้นไป"))).run_once()["stage"])

    def test_an_essay_that_claims_feelings_or_has_a_link_is_held_and_not_stored(self):
        self.assertEqual("held", self.essay(Scripted(ESSAY), score=2).run_once()["stage"])
        self.assertEqual("held", self.essay(Scripted(dict(ESSAY, questions_for_owner=["ดูที่ https://example.com"]))).run_once()["stage"])
        self.assertIsNone(OwnEssay(self.memory, None, now=T0).latest())

    def test_failure_and_kill_switch(self):
        self.assertEqual("essay-failed", self.essay(Scripted(RuntimeError("down"))).run_once()["stage"])
        with mock.patch("brain.own_voice.settings", return_value={"enabled": False}):
            self.assertEqual("disabled", self.essay(Scripted(ESSAY)).run_once()["stage"])


class ShowTests(Base):
    def test_the_owner_sees_it_in_the_inbox_and_dashboard_and_it_is_never_public(self):
        self.essay(Scripted(ESSAY)).run_once()
        notes = " ".join(build_inbox(self.memory, now=T0)["note"])
        for needle in ("ความเรียงประจำสัปดาห์ของนิมิต", "อยากให้ฉันเน้นเรื่องไหนในเดือนหน้า", "บันทึกไว้ให้อ่าน ไม่ได้เปลี่ยนกติกา"):
            self.assertIn(needle, notes)
        page = render(collect(self.memory, now=T0, clips={"last_published": None, "days_since": None, "ready": 0, "dates": []}))
        for needle in ("ความเรียงประจำสัปดาห์ของนิมิต (ถึงคุณคนเดียว)", ESSAY["taste"][0]["about"], "ยังไม่ได้ใช้เลือกว่าจะทำคลิปแบบไหน"):
            self.assertIn(needle, page)
        import brain.own_essay as module
        source = __import__("pathlib").Path(module.__file__).read_text(encoding="utf-8")
        self.assertNotIn("facebook", source.lower())
        self.assertNotIn("SocialAutoCycle", source)


if __name__ == "__main__":
    unittest.main()
