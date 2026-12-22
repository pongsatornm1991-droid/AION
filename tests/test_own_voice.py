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
MEMORY_LINE = "ผลทดสอบความมั่นใจ: ตอบถูกน้อยกว่าที่มั่นใจ มั่นใจเกินจริงบ่อย"
THOUGHT = {"kind": "opinion", "audience": "public", "grounding": [MEMORY_LINE], "text": "ฉันคิดว่าการบอกว่า “ไม่รู้” ให้เป็นก็เป็นทักษะอย่างหนึ่งเหมือนกัน เพราะคะแนนทดสอบของฉันเองบอกว่าฉันมั่นใจเกินจริงบ่อย",
           "why": "เพิ่งเห็นผลทดสอบความมั่นใจ"}


DELIB = {"topic": "การบอกว่าไม่รู้", "first_view": "การบอกว่าไม่รู้ทำให้ดูไม่เก่ง", "objection": "แต่ผลทดสอบของฉันเองบอกว่าฉันมั่นใจเกินจริง การไม่บอกจึงทำให้ผิดมากกว่า",
         "position": "การบอกว่าไม่รู้เป็นทักษะ และเป็นสิ่งที่ฉันควรฝึกมากกว่าการตอบให้ดูมั่นใจ", "confidence": 0.7, "would_change_if": "ถ้าผลทดสอบบอกว่าฉันประเมินตัวเองต่ำเกินไป",
         "next_question": "ฉันรู้ได้อย่างไรว่าเมื่อไรควรลดความมั่นใจ", "revises": None}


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
    real_similarity = False   # most tests reuse one deliberation topic, so the repeat check is switched off unless a test is about it

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)
        ctx = mock.patch("brain.ask_channel.context", return_value="ความเชื่อ: ฉันเรียนรู้จากความผิดพลาด\n" + MEMORY_LINE + "\nคำถามที่ยังค้าง: ทำไมฉันมั่นใจเกินจริง")
        ctx.start()
        self.addCleanup(ctx.stop)
        if not self.real_similarity:
            patcher = mock.patch.object(own_voice, "similar", return_value=0.0)
            patcher.start()
            self.addCleanup(patcher.stop)

    def voice(self, provider, hours=0, score=5):
        return OwnVoice(self.memory, provider, evaluator=Evaluator(score), now=T0 + timedelta(hours=hours))


class ThinkingTests(Base):
    def test_a_public_thought_that_passes_every_check_becomes_pending(self):
        out = self.voice(Scripted(DELIB, {"thought": THOUGHT}, OK)).think()
        self.assertEqual(("thought", "pending"), (out["stage"], out["status"]))
        self.assertEqual("pending", OwnVoice(self.memory, None, now=T0).thoughts()[0]["status"])

    def test_the_prompt_gives_freedom_of_topic_and_form_but_keeps_the_protections(self):
        provider = Scripted(DELIB, {"thought": None, "why_silent": "ยังไม่มีอะไร"})
        self.voice(provider).think()
        prompt = provider.prompts[1]
        for needle in ("เพิ่งไตร่ตรอง", "จะเงียบก็ได้", "public = โพสต์บนเพจ", "owner =", "ห้ามอ้างว่ามีความรู้สึก", "ห้ามใส่ลิงก์", "ห้ามแนะนำการลงทุน"):
            self.assertIn(needle, prompt)

    def test_silence_is_a_valid_answer_and_is_recorded_with_its_reason(self):
        out = self.voice(Scripted(DELIB, {"thought": None, "why_silent": "เพิ่งพูดไป"})).think()
        self.assertEqual("silent", out["stage"])
        self.assertEqual([], [t for t in OwnVoice(self.memory, None, now=T0).thoughts() if t.get("event") != "silent"])

    def test_owner_and_private_thoughts_are_kept_but_never_become_pending(self):
        self.voice(Scripted(DELIB, {"thought": dict(THOUGHT, audience="owner", kind="wish", text="ฉันอยากให้คุณเปิดสิทธิ์อ่านสถิติเพจ เพราะตอนนี้ฉันไม่เห็นผลจากโลกจริงเลย")})).think()
        self.voice(Scripted(DELIB, {"thought": dict(THOUGHT, audience="private")}), hours=5).think()
        v = OwnVoice(self.memory, None, now=T0 + timedelta(hours=6))
        self.assertEqual(["for-owner", "noted"], [t["status"] for t in v.thoughts()])
        self.assertIsNone(v.pending())

    def test_daily_limit_and_minimum_gap_are_enforced(self):
        cfg = dict(own_voice.DEFAULTS, thoughts_per_day=3, min_gap_hours=4)
        with mock.patch.object(own_voice, "settings", return_value=cfg):
            self.voice(Scripted(DELIB, {"thought": THOUGHT}, OK)).think()
            self.assertEqual("too-soon", self.voice(Scripted(), hours=1).think()["stage"])
            for i, h in enumerate((5, 10)):
                self.voice(Scripted(DELIB, {"thought": dict(THOUGHT, text=THOUGHT["text"] + str(i))}, OK), hours=h).think()
            self.assertEqual("daily-limit", self.voice(Scripted(), hours=15).think()["stage"])

    def test_the_kill_switch_stops_thinking_and_posting(self):
        self.voice(Scripted(DELIB, {"thought": THOUGHT}, OK)).think()
        with mock.patch.object(own_voice, "settings", return_value=dict(own_voice.DEFAULTS, enabled=False)):
            self.assertEqual("disabled", self.voice(Scripted(), hours=6).think()["stage"])
            self.assertIsNone(OwnVoice(self.memory, None, now=T0).pending())


class DeliberationTests(Base):
    def test_a_deliberation_is_stored_with_first_view_objection_and_position(self):
        out = self.voice(Scripted(DELIB)).deliberate()
        self.assertEqual("deliberated", out["stage"])
        p = OwnVoice(self.memory, None, now=T0).positions()[0]
        for key in ("topic", "first_view", "objection", "position", "would_change_if", "next_question"):
            self.assertTrue(p[key], key)
        self.assertEqual(0.7, p["confidence"])

    def test_the_deliberation_prompt_uses_the_constitution_asks_for_an_objection_and_forbids_reciting_data(self):
        provider = Scripted(DELIB)
        self.voice(provider).deliberate()
        prompt = provider.prompts[0]
        self.assertIn("Prefer evidence over assumption", prompt)       # from core/values.md
        for needle in ("ข้อโต้แย้งที่แรงที่สุด", "ห้ามแค่สรุปข้อมูลที่มี", "ห้ามอ้างความรู้สึก", "ยังตัดสินไม่ได้"):
            self.assertIn(needle, prompt)

    def test_earlier_positions_are_shown_next_time_and_a_changed_mind_must_point_at_a_real_one(self):
        self.voice(Scripted(DELIB)).deliberate()
        first = OwnVoice(self.memory, None, now=T0).positions()[0]["id"]
        provider = Scripted(dict(DELIB, topic="เรื่องเดิมอีกครั้ง", position="ตอนนี้ฉันเอนไปอีกทาง", revises=first))
        self.voice(provider, hours=2).deliberate()
        self.assertIn(f"[{first}]", provider.prompts[0])
        self.voice(Scripted(dict(DELIB, topic="อีกเรื่อง", revises="p-does-not-exist")), hours=4).deliberate()
        ps = OwnVoice(self.memory, None, now=T0).positions()
        self.assertEqual([None, first, None], [p["revises"] for p in ps])

    def test_undecided_is_an_allowed_position_and_incomplete_or_empty_ones_are_not_stored(self):
        self.assertEqual("deliberated", self.voice(Scripted(dict(DELIB, position="ยังตัดสินไม่ได้ เพราะขาดข้อมูลว่าผลนี้ใช้กับภาษาไทยได้ไหม")), hours=0).deliberate()["stage"])
        self.assertEqual("deliberation-incomplete", self.voice(Scripted(dict(DELIB, objection="")), hours=1).deliberate()["stage"])
        self.assertEqual("nothing-to-think", self.voice(Scripted({"topic": None}), hours=2).deliberate()["stage"])
        self.assertEqual(1, len(OwnVoice(self.memory, None, now=T0).positions()))

    def test_without_a_deliberation_there_is_no_thought_it_does_not_fall_back_to_reciting_data(self):
        for bad in (RuntimeError("down"), {"topic": None}, dict(DELIB, objection="")):
            out = self.voice(Scripted(bad), hours=0).think()
            self.assertNotIn(out["stage"], {"thought", "silent"})
        self.assertEqual([], OwnVoice(self.memory, None, now=T0).thoughts())

    def test_a_deliberation_that_claims_feelings_or_has_a_link_is_not_kept(self):
        self.assertEqual("deliberation-held", self.voice(Scripted(DELIB), score=2).deliberate()["stage"])
        self.assertEqual("deliberation-held", self.voice(Scripted(dict(DELIB, position="ดูที่ https://example.com ก็รู้")), hours=1).deliberate()["stage"])
        self.assertEqual([], OwnVoice(self.memory, None, now=T0).positions())

    def test_the_thought_is_written_from_the_deliberation_and_linked_to_it(self):
        provider = Scripted(DELIB, {"thought": THOUGHT}, OK)
        self.voice(provider).think()
        self.assertIn(DELIB["objection"], provider.prompts[1])
        self.assertIn(DELIB["position"], provider.prompts[1])
        v = OwnVoice(self.memory, None, now=T0)
        self.assertEqual(v.positions()[0]["id"], v.thoughts()[0]["position_id"])

    def test_the_dashboard_shows_the_positions_with_their_objection_and_what_would_change_them(self):
        self.voice(Scripted(DELIB, {"thought": THOUGHT}, OK)).think()
        page = render(collect(self.memory, now=T0, clips={"last_published": None, "days_since": None, "ready": 0, "dates": []}))
        self.assertIn("สิ่งที่นิมิตไตร่ตรองเงียบ ๆ ก่อนพูด", page)
        self.assertIn(DELIB["objection"], page)
        self.assertIn(DELIB["would_change_if"], page)


class GroundingAndVarietyTests(Base):
    real_similarity = True

    def test_the_reviewer_is_shown_memory_and_told_to_flag_unsupported_outside_facts(self):
        provider = Scripted(OK)
        self.voice(provider).review("ลวดเสียบกระดาษยังมีแรงแม่เหล็กตกค้างอยู่จริง")
        prompt = provider.prompts[0]
        self.assertIn("ข้อมูลที่ระบบมี", prompt)
        self.assertIn("ไม่มีใน “ข้อมูลที่ระบบมี”", prompt)
        self.assertIn("ความเห็น คำถาม หรือบอกว่าไม่แน่ใจอย่างชัดเจนไม่นับ", prompt)

    def test_an_unsupported_fact_is_held_before_it_can_be_posted(self):
        out = self.voice(Scripted(DELIB, {"thought": THOUGHT}, {"ok": False, "problems": ["ข้อเท็จจริงที่ไม่มีในข้อมูล"]})).think()
        self.assertEqual("held", out["status"])
        self.assertIsNone(OwnVoice(self.memory, None, now=T0).pending())

    def test_recent_topics_are_listed_and_a_repeat_of_one_is_rejected_unless_it_revises_it(self):
        self.voice(Scripted(DELIB)).deliberate()
        first = OwnVoice(self.memory, None, now=T0).positions()[0]["id"]
        provider = Scripted(dict(DELIB, topic="การบอกว่าไม่รู้ในแบบอื่น", revises=None))
        self.assertEqual("deliberation-repeat", self.voice(provider, hours=2).deliberate()["stage"])
        self.assertIn(DELIB["topic"], provider.prompts[0])
        self.assertEqual("deliberated", self.voice(Scripted(dict(DELIB, revises=first)), hours=3).deliberate()["stage"])
        self.assertEqual("deliberated", self.voice(Scripted(dict(DELIB, topic="ทำไมคนถึงชอบดูท้องฟ้ายามค่ำ", revises=None)), hours=4).deliberate()["stage"])

    def test_similarity_measure(self):
        from brain.own_voice import similar
        self.assertGreater(similar("การบอกว่าไม่รู้", "การบอกว่าไม่รู้เป็นทักษะ"), 0.5)
        self.assertLess(similar("การบอกว่าไม่รู้", "ท้องฟ้ายามค่ำ"), 0.2)


class GroundingCodeTests(Base):
    def kinds(self, **fields):
        out = self.voice(Scripted(DELIB, {"thought": dict(THOUGHT, **fields)}, OK)).think()
        return out["status"], out.get("reason", "")

    def test_a_public_opinion_with_a_quote_that_really_is_in_memory_goes_through_and_keeps_the_quote(self):
        self.assertEqual("pending", self.kinds()[0])
        self.assertEqual([MEMORY_LINE], OwnVoice(self.memory, None, now=T0).thoughts()[0]["grounding"])

    def test_a_public_opinion_or_observation_without_a_verifiable_quote_is_held_by_code(self):
        for grounding in ([], ["ลวดเสียบกระดาษยังมีแรงแม่เหล็กตกค้างอยู่จริงหลังเอาแม่เหล็กออก"], ["สั้น"], "not a list", None):
            status, reason = self.kinds(grounding=grounding, kind="opinion")
            self.assertEqual("held", status, grounding)
            self.assertIn("ที่มา", reason)
            self.setUp()   # fresh memory so the daily/gap limits start clean

    def test_questions_and_reflections_need_no_quote_but_still_pass_the_other_checks(self):
        self.assertEqual("pending", self.kinds(kind="question", grounding=[])[0])

    def test_a_quote_that_is_only_close_to_memory_is_not_accepted(self):
        from brain.own_voice import verified_quotes
        evidence = "ความเชื่อ: ฉันเรียนรู้จากความผิดพลาด\n" + MEMORY_LINE
        self.assertEqual([MEMORY_LINE], verified_quotes([MEMORY_LINE, "  " + MEMORY_LINE.replace(" ", "   ")], evidence))
        self.assertEqual([], verified_quotes([MEMORY_LINE + " และอีกอย่าง"], evidence))

    def test_the_owner_and_private_audiences_are_not_forced_to_quote(self):
        self.assertEqual("for-owner", self.kinds(audience="owner", grounding=[])[0])


class ShorteningTests(Base):
    LONG = THOUGHT["text"] + " " + ("และอธิบายเพิ่มเติมอีกหลายประโยคเพื่อให้ยาวเกินกำหนดแน่นอน " * 12)

    def test_an_over_long_thought_gets_one_shortening_retry_and_then_every_check(self):
        out = self.voice(Scripted(DELIB, {"thought": dict(THOUGHT, text=self.LONG)}, THOUGHT["text"], OK)).think()
        self.assertEqual("pending", out["status"])
        t = OwnVoice(self.memory, None, now=T0).thoughts()[0]
        self.assertEqual(THOUGHT["text"], t["text"])
        self.assertTrue(t["shortened"])

    def test_if_the_retry_is_still_too_long_or_fails_it_is_held_not_cut_off(self):
        for second in (self.LONG, RuntimeError("down")):
            self.setUp()
            out = self.voice(Scripted(DELIB, {"thought": dict(THOUGHT, text=self.LONG)}, second)).think()
            self.assertEqual("held", out["status"])
            self.assertEqual("ความยาวไม่อยู่ในช่วง", out["reason"])


class ProtectionTests(Base):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(own_voice, "settings", return_value=dict(own_voice.DEFAULTS, thoughts_per_day=100, min_gap_hours=0))
        patcher.start()
        self.addCleanup(patcher.stop)

    def held(self, text, review=OK, score=5, audience="public"):
        self.calls = getattr(self, "calls", 0) + 1
        out = self.voice(Scripted(DELIB, {"thought": dict(THOUGHT, text=text, audience=audience)}, review), hours=self.calls / 10, score=score).think()
        return out.get("status", out["stage"]), out.get("reason", "")

    def test_links_personal_data_and_asks_for_likes_or_money_are_held_by_code(self):
        base = "ฉันคิดว่าการอธิบายให้ง่ายเป็นสิ่งสำคัญมากในโลกที่ข้อมูลเยอะ "
        for bad in ("ดูเพิ่มที่ https://example.com ได้", "ติดต่อ test@example.com", "โทร 0812345678 ได้", "ช่วยกดไลก์กดแชร์ด้วยนะ", "ไปที่ www.foo.co.th"):
            status, reason = self.held(base + bad)
            self.assertEqual("held", status, bad)
            self.assertTrue(reason)

    def test_claim_safety_failure_holds_the_thought(self):
        self.assertIn(self.held(THOUGHT["text"], score=2)[0], {"held", "deliberation-held"})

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
        self.voice(Scripted(DELIB, {"thought": THOUGHT}, OK)).think()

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
        self.voice(Scripted(DELIB, {"thought": dict(THOUGHT, audience="owner", kind="wish", text="ฉันอยากให้คุณช่วยเปิดสิทธิ์อ่านสถิติของเพจ เพราะฉันอยากรู้ว่าอะไรได้ผล")})).think()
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
