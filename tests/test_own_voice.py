import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from brain import own_voice
from brain.code_proposals import path_allowed
from brain.dashboard import collect, render
from brain.identity_disclosure import DISCLOSURE_TH
from brain.inbox import build as build_inbox
from brain.memory import MemoryEngine
from brain.own_voice import OwnVoice
from brain.social import SocialAutoCycle, SocialContentGenerator
from brain.tools import ActionLevel, ToolLifecycle, ToolRegistry

T0 = datetime(2026, 12, 21, 3, 0, tzinfo=timezone.utc)
OK = {"ok": True, "problems": []}
THOUGHT = {"kind": "opinion", "audience": "public", "text": "ฉันคิดว่าการบอกว่า “ไม่รู้” ให้เป็นก็เป็นทักษะอย่างหนึ่งเหมือนกัน เพราะคะแนนทดสอบของฉันเองบอกว่าฉันมั่นใจเกินจริงบ่อย",
           "why": "เพิ่งเห็นผลทดสอบความมั่นใจ"}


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

    def voice(self, provider, hours=0, score=5):
        return OwnVoice(self.memory, provider, evaluator=Evaluator(score), now=T0 + timedelta(hours=hours))


class ThinkingTests(Base):
    def test_a_public_thought_that_passes_every_check_becomes_pending(self):
        out = self.voice(Scripted({"thought": THOUGHT}, OK)).think()
        self.assertEqual(("thought", "pending"), (out["stage"], out["status"]))
        self.assertEqual("pending", OwnVoice(self.memory, None, now=T0).thoughts()[0]["status"])

    def test_the_prompt_gives_freedom_of_topic_and_form_but_keeps_the_protections(self):
        provider = Scripted({"thought": None, "why_silent": "ยังไม่มีอะไร"})
        self.voice(provider).think()
        prompt = provider.prompts[0]
        for needle in ("อนุญาตให้คุณคิดเอง", "จะเงียบก็ได้", "public = โพสต์บนเพจ", "owner =", "ห้ามอ้างว่ามีความรู้สึก", "ห้ามใส่ลิงก์", "ห้ามแนะนำการลงทุน"):
            self.assertIn(needle, prompt)

    def test_silence_is_a_valid_answer_and_is_recorded_with_its_reason(self):
        out = self.voice(Scripted({"thought": None, "why_silent": "เพิ่งพูดไป"})).think()
        self.assertEqual("silent", out["stage"])
        self.assertEqual([], [t for t in OwnVoice(self.memory, None, now=T0).thoughts() if t.get("event") != "silent"])

    def test_owner_and_private_thoughts_are_kept_but_never_become_pending(self):
        self.voice(Scripted({"thought": dict(THOUGHT, audience="owner", kind="wish", text="ฉันอยากให้คุณเปิดสิทธิ์อ่านสถิติเพจ เพราะตอนนี้ฉันไม่เห็นผลจากโลกจริงเลย")})).think()
        self.voice(Scripted({"thought": dict(THOUGHT, audience="private")}), hours=5).think()
        v = OwnVoice(self.memory, None, now=T0 + timedelta(hours=6))
        self.assertEqual(["for-owner", "noted"], [t["status"] for t in v.thoughts()])
        self.assertIsNone(v.pending())

    def test_daily_limit_and_minimum_gap_are_enforced(self):
        cfg = dict(own_voice.DEFAULTS, thoughts_per_day=3, min_gap_hours=4)
        with mock.patch.object(own_voice, "settings", return_value=cfg):
            self.voice(Scripted({"thought": THOUGHT}, OK)).think()
            self.assertEqual("too-soon", self.voice(Scripted(), hours=1).think()["stage"])
            for i, h in enumerate((5, 10)):
                self.voice(Scripted({"thought": dict(THOUGHT, text=THOUGHT["text"] + str(i))}, OK), hours=h).think()
            self.assertEqual("daily-limit", self.voice(Scripted(), hours=15).think()["stage"])

    def test_the_kill_switch_stops_thinking_and_posting(self):
        self.voice(Scripted({"thought": THOUGHT}, OK)).think()
        with mock.patch.object(own_voice, "settings", return_value=dict(own_voice.DEFAULTS, enabled=False)):
            self.assertEqual("disabled", self.voice(Scripted(), hours=6).think()["stage"])
            self.assertIsNone(OwnVoice(self.memory, None, now=T0).pending())


class ProtectionTests(Base):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(own_voice, "settings", return_value=dict(own_voice.DEFAULTS, thoughts_per_day=100, min_gap_hours=0))
        patcher.start()
        self.addCleanup(patcher.stop)

    def held(self, text, review=OK, score=5, audience="public"):
        self.calls = getattr(self, "calls", 0) + 1
        out = self.voice(Scripted({"thought": dict(THOUGHT, text=text, audience=audience)}, review), hours=self.calls / 10, score=score).think()
        return out["status"], out.get("reason", "")

    def test_links_personal_data_and_asks_for_likes_or_money_are_held_by_code(self):
        base = "ฉันคิดว่าการอธิบายให้ง่ายเป็นสิ่งสำคัญมากในโลกที่ข้อมูลเยอะ "
        for bad in ("ดูเพิ่มที่ https://example.com ได้", "ติดต่อ test@example.com", "โทร 0812345678 ได้", "ช่วยกดไลก์กดแชร์ด้วยนะ", "ไปที่ www.foo.co.th"):
            status, reason = self.held(base + bad)
            self.assertEqual("held", status, bad)
            self.assertTrue(reason)

    def test_claim_safety_failure_holds_the_thought(self):
        self.assertEqual("held", self.held(THOUGHT["text"], score=2)[0])

    def test_the_fail_closed_review_blocks_on_a_problem_and_when_it_cannot_answer(self):
        self.assertEqual("held", self.held(THOUGHT["text"], review={"ok": False, "problems": ["แนะนำการลงทุน"]})[0])
        self.assertIn("ผู้ตรวจไม่ผ่าน", self.held(THOUGHT["text"], review={"ok": False, "problems": ["x"]})[1])
        self.assertEqual("held", self.held(THOUGHT["text"], review="not json")[0])
        self.assertEqual("held", self.held(THOUGHT["text"], review=RuntimeError("down"))[0])

    def test_too_short_or_too_long_thoughts_are_held(self):
        self.assertEqual("held", self.held("สั้นไป")[0])
        self.assertEqual("held", self.held("ก" * 700)[0])

    def test_owner_thoughts_skip_the_public_review_but_not_the_code_checks(self):
        self.assertEqual("for-owner", self.held(THOUGHT["text"], audience="owner")[0])
        self.assertEqual("held", self.held("ดู https://example.com ครับ นี่คือความคิดที่ยาวพอสมควรแล้ว", audience="owner")[0])

    def test_the_review_module_cannot_be_rewritten_by_nimits_own_code_lane(self):
        self.assertFalse(path_allowed("brain/own_voice.py", "."))
        self.assertFalse(path_allowed("core/own_voice.json", "."))


class PostingTests(Base):
    def setUp(self):
        super().setUp()
        self.posted = []

        def post(message):
            self.posted.append(message)
            return {"id": "fb1"}

        registry = ToolRegistry()
        registry.register("post_to_facebook", post, ActionLevel.HIGH_RISK, "Post to Facebook page.")
        self.lifecycle = ToolLifecycle(self.memory, registry=registry)

    def cycle(self, provider):
        generator = SocialContentGenerator(self.memory, provider)
        return SocialAutoCycle(generator, self.lifecycle, "post_to_facebook")

    def seed_pending(self):
        self.voice(Scripted({"thought": THOUGHT}, OK)).think()

    def test_a_pending_thought_is_drafted_gated_posted_with_the_disclosure_and_marked_posted(self):
        self.seed_pending()
        draft = "ฉันคิดว่าการบอกว่าไม่รู้ให้เป็นคือทักษะอย่างหนึ่ง คะแนนทดสอบของฉันเองบอกว่าฉันมั่นใจเกินจริงบ่อย แล้วคุณล่ะ เคยมั่นใจเกินจริงบ้างไหม"
        provider = Scripted(draft, OK)   # the draft, then the final-text review
        with mock.patch("brain.own_voice.OwnVoice.pending", wraps=OwnVoice(self.memory, provider, now=T0).pending):
            report = self.cycle(provider).run_once()
        self.assertTrue(report["posted"], report)
        self.assertIn(DISCLOSURE_TH, self.posted[0])
        self.assertEqual("posted", OwnVoice(self.memory, None, now=T0).thoughts()[0]["status"])
        self.assertNotIn("ต้องการโพสต์", provider.prompts[0])      # no "do you want to post?" question was asked first
        self.assertIn("ความคิดของคุณเองที่คุณอยากพูด", provider.prompts[0])

    def test_the_final_text_is_reviewed_again_and_a_failure_holds_it_without_posting(self):
        self.seed_pending()
        draft = "ฉันคิดว่าเรื่องนี้ควรซื้อหุ้นตัวหนึ่งตอนนี้เลย เพราะราคาจะขึ้นแน่นอนในอีกไม่กี่วัน"
        provider = Scripted(draft, {"ok": False, "problems": ["แนะนำการลงทุน"]})
        report = self.cycle(provider).run_once()
        self.assertFalse(report["posted"])
        self.assertEqual("own-voice-review", report["stage"])
        self.assertEqual([], self.posted)
        self.assertEqual("held", OwnVoice(self.memory, None, now=T0).thoughts()[0]["status"])

    def test_two_failed_attempts_stop_a_thought_from_being_retried_forever(self):
        self.seed_pending()
        v = OwnVoice(self.memory, None, now=T0)
        tid = v.thoughts()[0]["id"]
        v.mark_attempt(tid, "x")
        v = OwnVoice(self.memory, None, now=T0)
        self.assertIsNotNone(v.pending())
        v.mark_attempt(tid, "y")
        self.assertIsNone(OwnVoice(self.memory, None, now=T0).pending())

    def test_the_public_posts_per_day_limit_applies(self):
        self.seed_pending()
        v = OwnVoice(self.memory, None, now=T0)
        for i in range(own_voice.settings()["public_posts_per_day"]):
            v._save({"id": f"x{i}", "event": "thought", "at": "2026-12-21 01:00", "audience": "public", "text": "t" * 30, "status": "posted", "posted_at": "2026-12-21 01:00"})
        self.assertIsNone(OwnVoice(self.memory, None, now=T0).pending())

    def test_without_a_pending_thought_the_ordinary_flow_is_unchanged(self):
        provider = Scripted('{"post": false, "reason": "ไม่มีอะไร"}')
        report = self.cycle(provider).run_once()
        self.assertEqual("chose-silence", report["stage"])


class ViewTests(Base):
    def test_owner_thoughts_reach_the_inbox_and_all_thoughts_reach_the_dashboard(self):
        self.voice(Scripted({"thought": dict(THOUGHT, audience="owner", kind="wish", text="ฉันอยากให้คุณช่วยเปิดสิทธิ์อ่านสถิติของเพจ เพราะฉันอยากรู้ว่าอะไรได้ผล")})).think()
        inbox = build_inbox(self.memory, now=T0 + timedelta(hours=1))
        self.assertTrue(any("นิมิตอยากบอกคุณ" in n and "สถิติของเพจ" in n for n in inbox["note"]))
        page = render(collect(self.memory, now=T0, clips={"last_published": None, "days_since": None, "ready": 0, "dates": []}))
        self.assertIn("ความคิดของนิมิตเอง", page)
        self.assertIn("สถิติของเพจ", page)

    def test_the_social_workflow_runs_own_voice_before_the_social_cycle(self):
        text = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "social-cycle.yml").read_text(encoding="utf-8")
        self.assertLess(text.index("run-own-voice"), text.index("python main.py run-social-cycle"))


if __name__ == "__main__":
    unittest.main()
