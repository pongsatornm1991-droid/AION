import json
import tempfile
import unittest
from datetime import datetime, timezone

from brain.frame_compare import FrameCompare
from brain.memory import MemoryEngine
from brain.world_news import CATEGORY as NEWS


NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)


class Provider:
    def __init__(self, reply):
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


class FrameCompareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.memory = MemoryEngine(root=self.tmp.name)
        self.rows = [
            ("en", "BBC", "UK", "Central banks weigh new rate path"),
            ("en", "Reuters", "World", "Markets wait for rate decision"),
            ("ja", "NHK", "Japan", "日銀 金利の判断を前に市場は様子見"),
            ("es", "El País", "Spain", "Los bancos centrales dudan sobre los tipos"),
            ("ar", "DW Arabic", "Middle East", "البنوك المركزية تدرس مسار الفائدة"),
        ]
        for i, (lang, source, region, title) in enumerate(self.rows):
            self.memory.remember(category=NEWS, memory_type="observation", source="world-news", importance=1,
                                 content=json.dumps({"link": f"https://example.org/{i}", "title": title, "summary": "",
                                                      "published": NOW.isoformat(), "source": source, "region": region, "lang": lang},
                                                     ensure_ascii=False), tags=["news"])

    def _fc(self, reply, safety=5):
        from brain.world_news import WorldNews
        return FrameCompare(self.memory, Provider(reply), evaluator=Evaluator(safety), news=WorldNews(self.memory, now=NOW), now=NOW)

    GOOD = json.dumps({"found": True, "event": "ธนาคารกลางหลายแห่งชั่งใจเรื่องดอกเบี้ย", "items": [1, 3, 4, 5],
                       "differences": "ฝั่งอังกฤษเน้นตลาดที่รอการตัดสินใจ ฝั่งญี่ปุ่นและสเปนเน้นความลังเลของธนาคารกลาง", "same_across": "ทุกฝั่งพูดถึงดอกเบี้ย"},
                      ensure_ascii=False)

    def test_headlines_include_every_language(self):
        langs = {h["lang"] for h in self._fc(self.GOOD).headlines()}
        self.assertEqual({"en", "ja", "es", "ar"}, langs)

    def test_finding_is_written_with_sources_from_the_code(self):
        fc = self._fc(self.GOOD)
        report = fc.run_once()
        self.assertEqual("written", report["stage"])
        (item_id, text, links), = fc.untold()
        self.assertTrue(item_id.startswith("frame-"))
        self.assertIn("NHK", text)
        self.assertIn("ญี่ปุ่น", text)
        self.assertEqual(4, len(links))
        self.assertIn("ไม่ใช่หลักฐานว่าสำนักข่าวใดลำเอียง", text)

    def test_one_language_only_is_rejected(self):
        self.memory.remember(category=NEWS, memory_type="observation", source="world-news", importance=1,
                             content=json.dumps({"link": "https://example.org/9", "title": "Rate decision due Thursday", "summary": "",
                                                  "published": NOW.isoformat(), "source": "AP", "region": "US", "lang": "en"}), tags=["news"])
        fc = self._fc("")
        english = [h["n"] for h in fc.headlines() if h["lang"] == "en"]
        self.assertEqual(3, len(english))
        reply = json.dumps({"found": True, "event": "ธนาคารกลาง", "items": english, "differences": "x" * 30})
        self.assertEqual("rejected", self._fc(reply).run_once()["stage"])

    def test_second_attempt_can_succeed(self):
        bad = json.dumps({"found": True, "event": "ธนาคารกลาง", "items": [1], "differences": "x" * 30})
        fc = self._fc(self.GOOD)
        answers = iter([bad, self.GOOD])
        fc.provider.generate = lambda prompt: next(answers)
        self.assertEqual("written", fc.run_once()["stage"])

    BLIND = json.dumps({"found": True, "event": "ธนาคารกลางอาหรับทบทวนเส้นทางดอกเบี้ย", "items": [4, 5],
                        "differences": "สองสำนักข่าวต่างภาษารายงานเรื่องนี้ แต่พาดหัวภาษาอังกฤษที่อ่านไม่มี"}, ensure_ascii=False)

    def test_blind_spot_needs_non_english_outlets_in_two_languages(self):
        fc = self._fc(self.BLIND)
        by_n = {h["n"]: h["lang"] for h in fc.headlines()}
        self.assertEqual({"es", "ar"}, {by_n[4], by_n[5]} & {"es", "ar"})
        self.assertEqual("written", fc.run_once("blind-spot")["stage"])
        (item_id, text, _links), = fc.untold()
        self.assertIn("จุดบอดของข่าว", text)
        self.assertIn("ไม่ได้แปลว่าสื่อภาษาอังกฤษไม่เคยรายงาน", text)

    def test_blind_spot_is_rejected_when_an_english_headline_covers_it(self):
        reply = json.dumps({"found": True, "event": "Central banks weigh new rate path", "items": [4, 5],
                            "differences": "สองสำนักข่าวต่างภาษารายงานเรื่องนี้ แต่พาดหัวภาษาอังกฤษที่อ่านไม่มี"}, ensure_ascii=False)
        self.assertEqual("rejected", self._fc(reply).run_once("blind-spot")["stage"])

    def test_blind_spot_with_an_english_citation_is_rejected(self):
        reply = json.dumps({"found": True, "event": "ธนาคารกลางอาหรับทบทวนเส้นทางดอกเบี้ย", "items": [1, 4, 5],
                            "differences": "สองสำนักข่าวต่างภาษารายงานเรื่องนี้ แต่พาดหัวภาษาอังกฤษที่อ่านไม่มี"}, ensure_ascii=False)
        self.assertEqual("rejected", self._fc(reply).run_once("blind-spot")["stage"])

    def test_too_few_outlets_is_rejected(self):
        reply = json.dumps({"found": True, "event": "ธนาคารกลาง", "items": [1, 3], "differences": "x" * 30})
        self.assertEqual("rejected", self._fc(reply).run_once()["stage"])

    def test_numbers_that_do_not_exist_are_ignored(self):
        reply = json.dumps({"found": True, "event": "ธนาคารกลาง", "items": [1, 3, 99, "x"], "differences": "x" * 30})
        self.assertEqual("rejected", self._fc(reply).run_once()["stage"])

    def test_safety_gate_blocks_a_finding(self):
        fc = self._fc(self.GOOD, safety=2)
        self.assertEqual("safety-gate", fc.run_once()["stage"])
        self.assertEqual([], fc.untold())

    def test_violence_in_the_retelling_is_dropped(self):
        reply = json.dumps({"found": True, "event": "bombing in a city", "items": [1, 3, 4, 5], "differences": "x" * 30})
        self.assertEqual("rejected", self._fc(reply).run_once()["stage"])

    def test_nothing_found_and_provider_failure(self):
        self.assertEqual("none-found", self._fc('{"found": false}').run_once()["stage"])
        self.assertEqual("draft-failed", self._fc(RuntimeError("quota")).run_once()["stage"])
        self.assertEqual("draft-failed", self._fc("not json").run_once()["stage"])

    def test_english_only_news_does_not_call_the_model(self):
        for entry in list(self.memory.all(NEWS)):
            pass
        fc = self._fc(self.GOOD)
        fc.news.recent = lambda hours=48, lang="en": [i for i in WorldNewsRecent(self.memory) if i.get("lang") == "en"]
        self.assertEqual("not-enough-languages", fc.run_once()["stage"])
        self.assertEqual([], fc.provider.prompts)


def WorldNewsRecent(memory):
    return [json.loads(e["content"]) for e in memory.all(NEWS)]


if __name__ == "__main__":
    unittest.main()
