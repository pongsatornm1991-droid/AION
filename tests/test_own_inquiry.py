import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from brain import own_inquiry
from brain.dashboard import collect, render
from brain.memory import MemoryEngine
from brain.own_inquiry import OwnInquiry
from brain.own_voice import OwnVoice, POSITIONS, verified_quotes

T0 = datetime(2026, 12, 22, 3, 0, tzinfo=timezone.utc)
QUOTE = "Calibration improves when forecasters record their reasons"
EVIDENCE = [{"source": "arXiv", "title": "Calibrating forecasters", "text": f"We show that {QUOTE} before the outcome is known.", "url": "https://arxiv.org/abs/1"}]
POS = {"id": "p-202612210100", "at": "2026-12-21 01:00", "topic": "การบอกว่าไม่รู้", "first_view": "ดูไม่เก่ง", "objection": "แต่มั่นใจเกินจริง",
       "position": "การบอกว่าไม่รู้เป็นทักษะที่ควรฝึก", "confidence": 0.7, "would_change_if": "ถ้าผลทดสอบบอกว่าประเมินต่ำไป",
       "next_question": "รู้ได้อย่างไรว่าเมื่อไรควรลดความมั่นใจ", "revises": None, "will_hold": 0.8}
QUERIES = {"queries": ["forecast calibration"], "wiki": "Calibration (statistics)"}
STAND = {"findings": "งานวิจัยหนุนว่าการจดเหตุผลช่วยให้ประเมินแม่นขึ้น", "verdict": "supports", "quotes": [QUOTE], "decision": "stand", "reason": "หลักฐานหนุนจุดยืนเดิม",
         "new_position": None, "new_confidence": 0.8, "would_change_if": "x", "next_question": "ได้ผลกับภาษาไทยไหม"}
CHANGE = dict(STAND, verdict="weakens", decision="change", findings="งานวิจัยบอกว่าต้องจดเหตุผลก่อน ไม่ใช่แค่บอกว่าไม่รู้",
              new_position="การจดเหตุผลก่อนทำนายสำคัญกว่าการบอกว่าไม่รู้ล้วน ๆ", new_confidence=0.6, next_question="จดแค่ไหนจึงพอ")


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
        self.searched = []
        ai = mock.patch.object(OwnInquiry, "_recent_ai_notes", return_value=[])
        ai.start()
        self.addCleanup(ai.stop)

    def position(self, **fields):
        rec = dict(POS, **fields)
        self.memory.remember(category=POSITIONS, content=json.dumps(rec, ensure_ascii=False), memory_type="experience", source="test", importance=3, tags=["position"])
        return rec

    def search(self, evidence=EVIDENCE):
        def fn(queries, wiki=None):
            self.searched.append((queries, wiki))
            return evidence
        return fn

    def inquiry(self, provider, evidence=EVIDENCE, days=0, score=5):
        return OwnInquiry(self.memory, provider, evaluator=Evaluator(score), now=T0 + timedelta(days=days), search=self.search(evidence))

    def records(self):
        return OwnInquiry(self.memory, None, now=T0).records()


class PursueTests(Base):
    def test_it_asks_for_search_phrases_searches_then_decides_and_stores_the_inquiry(self):
        self.position()
        provider = Scripted(QUERIES, STAND)
        out = self.inquiry(provider).run_once()
        self.assertEqual({"stage": "pursued", "decision": "stand", "verdict": "supports"}, out)
        self.assertEqual([(["forecast calibration"], "Calibration (statistics)")], self.searched)
        r = self.records()[0]
        self.assertEqual((POS["id"], "stand", 1, [QUOTE], 0.8), (r["position_id"], r["decision"], r["held"], r["quotes"], r["hold_forecast"]))
        self.assertIn(POS["next_question"], provider.prompts[0])
        for needle in (POS["position"], "คัดลอกตรงตัว", "ไม่ต้องฝืนเปลี่ยนใจ", QUOTE):
            self.assertIn(needle, provider.prompts[1])

    def test_a_change_with_a_verifiable_quote_stores_a_new_position_that_revises_the_old_one(self):
        self.position()
        out = self.inquiry(Scripted(QUERIES, CHANGE)).run_once()
        self.assertEqual("change", out["decision"])
        ps = OwnVoice(self.memory, None, now=T0).positions()
        self.assertEqual([None, POS["id"]], [p["revises"] for p in ps])
        self.assertEqual(CHANGE["new_position"], ps[1]["position"])
        self.assertEqual(POS["position"], ps[0]["position"])            # the old one is never overwritten
        self.assertEqual(0, self.records()[0]["held"])
        self.assertEqual(ps[1]["id"], self.records()[0]["new_position_id"])

    def test_changing_mind_without_a_quote_that_is_really_in_the_evidence_is_refused_by_code(self):
        for quotes in ([], ["Some sentence that the model made up on its own"], ["short"], None):
            self.setUp()
            self.position()
            out = self.inquiry(Scripted(QUERIES, dict(CHANGE, quotes=quotes))).run_once()
            self.assertEqual(("stand", "no_evidence"), (out["decision"], out["verdict"]), quotes)
            self.assertEqual(1, len(OwnVoice(self.memory, None, now=T0).positions()))
            self.assertIn("ไม่มีข้อความอ้างอิง", self.records()[0]["reason"])

    def test_an_adjustment_without_a_usable_new_position_stays_put(self):
        self.position()
        out = self.inquiry(Scripted(QUERIES, dict(CHANGE, decision="adjust", new_position="สั้น"))).run_once()
        self.assertEqual("stand", out["decision"])
        self.assertEqual(1, len(OwnVoice(self.memory, None, now=T0).positions()))

    def test_finding_nothing_is_recorded_and_no_second_model_call_is_made(self):
        self.position()
        provider = Scripted(QUERIES)
        out = self.inquiry(provider, evidence=[]).run_once()
        self.assertEqual("no-evidence", out["stage"])
        self.assertEqual(1, len(provider.prompts))
        self.assertEqual(("no_evidence", "stand"), (self.records()[0]["verdict"], self.records()[0]["decision"]))

    def test_recent_ai_notes_count_as_evidence_too(self):
        self.position()
        note = {"title": "Forecast habits of agents", "date": "2026-12-21", "claim": f"The authors report that {QUOTE} in agent teams.", "limits": "abstract only"}
        provider = Scripted(QUERIES, CHANGE)
        with mock.patch.object(OwnInquiry, "_recent_ai_notes", return_value=[note]):
            self.inquiry(provider, evidence=[]).run_once()
        self.assertIn("Forecast habits of agents", provider.prompts[1])
        self.assertEqual("change", self.records()[0]["decision"])

    def test_one_inquiry_per_day_and_one_per_position_and_superseded_positions_are_skipped(self):
        self.position()
        self.inquiry(Scripted(QUERIES, CHANGE)).run_once()
        self.assertEqual("already-today", self.inquiry(Scripted(), days=0).run_once()["stage"])
        # next day the NEWEST version (the revised position) is the one with a pending question
        provider = Scripted(QUERIES, STAND)
        self.inquiry(provider, days=1).run_once()
        self.assertIn("จดแค่ไหนจึงพอ", provider.prompts[0])
        self.assertEqual("nothing-to-pursue", self.inquiry(Scripted(), days=2).run_once()["stage"])

    def test_failures_store_nothing(self):
        self.position()
        self.assertEqual("query-failed", self.inquiry(Scripted(RuntimeError("down"))).run_once()["stage"])
        self.assertEqual("no-query", self.inquiry(Scripted({"queries": ["https://x.com", "a@b.co"]})).run_once()["stage"])
        broken = OwnInquiry(self.memory, Scripted(QUERIES), evaluator=Evaluator(), now=T0, search=mock.Mock(side_effect=RuntimeError("net")))
        self.assertEqual("search-failed", broken.run_once()["stage"])
        self.assertEqual("decision-failed", self.inquiry(Scripted(QUERIES, RuntimeError("down"))).run_once()["stage"])
        self.assertEqual([], self.records())

    def test_a_result_that_claims_feelings_or_has_a_link_is_held_and_never_changes_a_position(self):
        self.position()
        out = self.inquiry(Scripted(QUERIES, CHANGE), score=2).run_once()
        self.assertEqual("held", out["stage"])
        self.assertEqual(1, len(OwnVoice(self.memory, None, now=T0).positions()))
        self.assertEqual("stand", self.records()[0]["decision"])
        self.setUp()
        self.position()
        out = self.inquiry(Scripted(QUERIES, dict(CHANGE, findings="ดูที่ https://example.com"))).run_once()
        self.assertEqual("held", out["stage"])

    def test_the_kill_switch_stops_it(self):
        self.position()
        with mock.patch("brain.own_voice.settings", return_value={"enabled": False}):
            self.assertEqual("disabled", self.inquiry(Scripted()).run_once()["stage"])


class SelfForecastTests(Base):
    def test_not_enough_then_a_brier_score_against_the_fifty_percent_baseline(self):
        self.assertEqual("not-enough", OwnInquiry(self.memory, None, now=T0).self_forecast()["status"])
        for i in range(5):
            self.position(id=f"p-{i}", next_question=f"q{i}", will_hold=0.9)
            self.inquiry(Scripted(QUERIES, STAND if i < 4 else CHANGE), days=i).run_once()
        sf = OwnInquiry(self.memory, None, now=T0).self_forecast()
        self.assertEqual(("measured", 5, 0.8), (sf["status"], sf["n"], sf["held_share"]))
        self.assertEqual(round((4 * 0.01 + 0.81) / 5, 3), sf["brier"])
        self.assertEqual(0.25, sf["baseline"])

    def test_positions_without_a_forecast_are_left_out(self):
        self.position(will_hold=None)
        self.inquiry(Scripted(QUERIES, STAND)).run_once()
        self.assertEqual(0, OwnInquiry(self.memory, None, now=T0).self_forecast()["n"])


class ViewTests(Base):
    def test_the_dashboard_shows_what_it_thought_found_and_thinks_now(self):
        self.position()
        self.inquiry(Scripted(QUERIES, CHANGE)).run_once()
        page = render(collect(self.memory, now=T0, clips={"last_published": None, "days_since": None, "ready": 0, "dates": []}))
        for needle in ("นิมิตตามหาคำตอบของคำถามตัวเอง", POS["position"], CHANGE["new_position"], QUOTE, "นิมิตเดาตัวเองแม่นแค่ไหน"):
            self.assertIn(needle, page)

    def test_verified_quotes_is_whitespace_insensitive_and_exact(self):
        self.assertEqual([QUOTE], verified_quotes(["  " + QUOTE.replace(" ", "  ")], f"x {QUOTE} y"))
        self.assertEqual([], verified_quotes([QUOTE + " and more"], f"x {QUOTE} y"))

    def test_search_evidence_returns_what_it_got_and_never_raises(self):
        with mock.patch("requests.get", side_effect=RuntimeError("net")), mock.patch("tools.web_search.search_wikipedia", side_effect=RuntimeError("net")):
            self.assertEqual([], own_inquiry.search_evidence(["x"], "X"))
        page = {"extract": "Calibration is the agreement between forecast probabilities and observed frequencies."}
        with mock.patch("requests.get", side_effect=RuntimeError("net")), mock.patch("tools.web_search.search_wikipedia", return_value=[{"title": "Calibration"}]) as hit, \
                mock.patch("tools.web_search.get_wikipedia_summary", return_value=page):
            got = own_inquiry.search_evidence(["forecast calibration"], "Calibration")
        self.assertEqual([("Wikipedia", "Calibration")], [(g["source"], g["title"]) for g in got])
        hit.assert_called_once_with("Calibration", limit=1)

    def test_the_module_is_protected_from_nimits_own_code_lane(self):
        from brain.code_proposals import path_allowed
        for name in ("own_inquiry", "own_goals", "own_essay"):
            self.assertFalse(path_allowed(f"brain/{name}.py", "."), name)


if __name__ == "__main__":
    unittest.main()
