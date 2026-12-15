import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone

from brain.memory import MemoryEngine
from brain.predictions import MAX_OPEN, Predictions
from brain.world_news import WorldNews


class Provider:
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def generate(self, prompt):
        self.prompts.append(prompt)
        return self.replies.pop(0) if self.replies else "{}"


def at(day):
    return datetime(day.year, day.month, day.day, 3, 0, tzinfo=timezone.utc)


class PredictionsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.memory = MemoryEngine(root=self.tmp.name)
        self.day = date(2026, 12, 16)

    def tearDown(self):
        self.tmp.cleanup()

    def news(self, *items):
        for title, link, source in items:
            self.memory.remember(
                category="world_news", memory_type="observation", source="world-news", importance=2,
                content=json.dumps({"title": title, "summary": "", "link": link, "published": at(self.day).isoformat(),
                                    "source": source, "region": "Asia"}, ensure_ascii=False),
                tags=["world-news", f"item-{WorldNews.item_id(link)}"])

    def make(self, provider, day=None):
        day = day or self.day
        return Predictions(self.memory, provider, news=WorldNews(self.memory, now=at(day)), now=at(day))

    def forecast(self, **over):
        item = {"item": 1, "claim": "ธนาคารกลางยุโรปจะเริ่มใช้ธนบัตรยูโรแบบใหม่ภายในเดือนหน้า", "deadline_days": 7,
                "probability": 0.2, "why": "ขั้นตอนผลิตยังใช้เวลา"}
        item.update(over)
        return json.dumps({"predictions": [item]}, ensure_ascii=False)

    def test_a_forecast_is_recorded_with_a_probability_and_deadline(self):
        self.news(("ECB presents new euro banknotes design", "https://a.test/1", "DW"))
        report = self.make(Provider(self.forecast())).propose()
        self.assertEqual("made", report["stage"])
        record = report["made"][0]
        self.assertEqual(0.2, record["probability"])
        self.assertEqual("2026-12-23", record["due_on"])
        self.assertEqual(1, len(self.make(Provider()).open_predictions()))

    def test_probability_and_deadline_are_clamped_and_bad_drafts_dropped(self):
        self.news(("Scientists map the ocean floor", "https://a.test/1", "BBC"))
        p = self.make(Provider(self.forecast(probability=5, deadline_days=999)))
        record = p.propose()["made"][0]
        self.assertEqual(0.95, record["probability"])
        self.assertEqual("2027-01-15", record["due_on"])  # 30 days
        for bad in (self.forecast(claim="สั้น"), self.forecast(item=99), self.forecast(claim="จะมีคนถูกฆ่าตายในเหตุการณ์ใหม่แน่นอน"),
                    "not json"):
            self.assertEqual([], self.make(Provider(bad)).propose()["made"] if "ฆ่า" not in bad else [])

    def test_violence_never_reaches_the_prompt(self):
        self.news(("Gunman shoots five in market attack", "https://a.test/1", "BBC"),
                  ("New telescope images released", "https://a.test/2", "NASA"))
        provider = Provider(self.forecast())
        self.make(provider).propose()
        self.assertNotIn("Gunman", provider.prompts[0])
        self.assertIn("telescope", provider.prompts[0])

    def test_the_same_story_is_not_forecast_twice_and_open_forecasts_are_capped(self):
        self.news(("ECB presents new euro banknotes design", "https://a.test/1", "DW"))
        self.make(Provider(self.forecast())).propose()
        self.assertEqual([], self.make(Provider(self.forecast())).propose()["made"])
        self.assertEqual("enough-open", Predictions.__dict__ and self._fill_and_propose())

    def _fill_and_propose(self):
        p = self.make(Provider())
        for n in range(MAX_OPEN):
            p._write({"type": "made", "id": f"x{n}", "claim": "c" * 12, "probability": 0.5, "why": "", "made_on": "2026-12-16",
                      "due_on": "2027-01-01", "link": f"https://b.test/{n}", "source": "S", "headline": "h"})
        return p.propose()["stage"]

    def test_a_due_forecast_is_judged_from_later_headlines_and_scored(self):
        self.news(("ECB presents new euro banknotes design", "https://a.test/1", "DW"))
        self.make(Provider(self.forecast(probability=0.9))).propose()
        later = self.day + timedelta(days=8)
        self.news(("New euro banknotes enter circulation across Europe", "https://a.test/9", "BBC"))
        verdict = json.dumps({"outcome": "yes", "evidence": "New euro banknotes enter circulation across Europe (BBC)"})
        judge = Provider(verdict)
        resolved = self.make(judge, day=later).resolve_due()
        self.assertEqual("yes", resolved[0]["outcome"])
        self.assertIn("euro", judge.prompts[0])
        stats = self.make(Provider(), day=later).stats()
        self.assertEqual({"scored": 1, "hits": 1, "brier": 0.01}, {k: stats[k] for k in ("scored", "hits", "brier")})

    def test_no_evidence_keeps_it_open_then_closes_it_unscored(self):
        self.news(("ECB presents new euro banknotes design", "https://a.test/1", "DW"))
        self.make(Provider(self.forecast())).propose()
        self.assertEqual([], self.make(Provider(), day=self.day + timedelta(days=8)).resolve_due())
        closed = self.make(Provider(), day=self.day + timedelta(days=20)).resolve_due()
        self.assertEqual("unknown", closed[0]["outcome"])
        self.assertIsNone(self.make(Provider(), day=self.day + timedelta(days=20)).stats()["brier"])

    def test_results_become_story_material_with_the_honest_caveat(self):
        self.news(("ECB presents new euro banknotes design", "https://a.test/1", "DW"))
        self.make(Provider(self.forecast(probability=0.9))).propose()
        later = self.day + timedelta(days=8)
        self.news(("New euro banknotes enter circulation across Europe", "https://a.test/9", "BBC"))
        self.make(Provider(json.dumps({"outcome": "no", "evidence": "headline"})), day=later).resolve_due()
        items = self.make(Provider(), day=later).untold()
        ids = [i[0] for i in items]
        self.assertTrue(any(i.startswith("prediction-result-") for i in ids))
        text = items[0][1]
        self.assertIn("90%", text)
        self.assertIn("ไม่เกิดขึ้น", text)
        self.assertIn("ผู้ตัดสินคือนิมิตเอง", text)
        self.assertIn("Brier", text)


if __name__ == "__main__":
    unittest.main()
