import json
import shutil
import tempfile
import unittest
from datetime import datetime, timezone

from brain.ablation import Ablation, distinctive, echo
from brain.memory import MemoryEngine
from brain.self_forecast import MIN_SCORED, SelfForecast

D = [datetime(2026, 12, 16 + i, tzinfo=timezone.utc) for i in range(12)]


class Provider:
    def __init__(self, fn):
        self.fn = fn
        self.prompts = []

    def generate(self, prompt):
        self.prompts.append(prompt)
        out = self.fn(prompt)
        if isinstance(out, Exception):
            raise out
        return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)

    def put(self, category, record):
        self.memory.remember(category=category, memory_type="observation", source="t", importance=2,
                             content=json.dumps(record, ensure_ascii=False), tags=[])

    def broadcast(self, day, source, text="เรื่องของวันนั้น"):
        self.put("workspace", {"date": day, "spotlight": {"id": f"{source}-{day}", "source": source, "text": text}})


class SelfForecastTests(Base):
    def forecast(self, i, answer='{"source": "news", "confidence": 0.7}'):
        return SelfForecast(self.memory, Provider(lambda p: answer), now=D[i])

    def test_a_guess_is_recorded_for_tomorrow_once_and_only_from_listed_kinds(self):
        self.assertEqual("predicted", self.forecast(0).predict(["news", "weather"])["stage"])
        self.assertEqual("already-predicted", self.forecast(0).predict(["news", "weather"])["stage"])
        self.assertEqual("guess-not-in-list", self.forecast(1, '{"source": "money", "confidence": 0.9}').predict(["news", "weather"])["stage"])
        self.assertEqual("nothing-to-predict", self.forecast(2).predict(["news"])["stage"])
        self.assertEqual("draft-failed", self.forecast(3, "no json").predict(["news", "weather"])["stage"])

    def test_it_is_scored_against_what_really_won_and_compared_with_the_baselines(self):
        self.broadcast("2026-12-16", "weather")
        self.forecast(0).predict(["news", "weather"])
        result = self.forecast(1).score_today("news")
        self.assertEqual("scored", result["stage"])
        self.assertTrue(result["hit"])
        self.assertEqual("already-scored", self.forecast(1).score_today("news")["stage"])
        self.assertEqual("nothing-to-score", self.forecast(5).score_today("news")["stage"])

    def test_stats_need_enough_days_and_must_beat_both_baselines(self):
        for i in range(MIN_SCORED):
            self.broadcast(f"2026-12-{16 + i}", "weather" if i else "news")
            self.forecast(i, '{"source": "news", "confidence": 0.6}').predict(["news", "weather", "analysis"])
            self.forecast(i + 1).score_today("news" if i % 2 == 0 else "weather")
        stats = SelfForecast(self.memory).stats()
        self.assertEqual("scored", stats["status"])
        self.assertEqual(MIN_SCORED, stats["scored"])
        self.assertAlmostEqual(0.33, stats["chance"], places=2)
        self.assertIn("ทายความสนใจของตัวเอง", SelfForecast(self.memory).summary()[0])

    def test_too_few_days_is_not_scored(self):
        self.assertEqual("not-enough-data", SelfForecast(self.memory).stats()["status"])
        self.assertIn("ยังไม่มีข้อมูลพอ", SelfForecast(self.memory).summary()[0])


class EchoTests(unittest.TestCase):
    def test_distinctive_words_are_numbers_and_long_words(self):
        self.assertEqual({"correlation", "-"} - {"-"}, distinctive("The correlation is low"))
        self.assertIn("0.91", distinctive("rho = 0.91 across countries"))

    def test_echo_is_the_share_of_distinctive_words_reused(self):
        source = "child mortality versus life expectancy correlation 0.91"
        self.assertEqual(1.0, echo(source, "Child mortality versus life expectancy show correlation 0.91"))
        self.assertEqual(0.0, echo(source, "nothing alike here"))
        self.assertIsNone(echo("too short", "x"))


class AblationTests(Base):
    SPOT = "child mortality versus life expectancy correlation 0.91 across countries"

    def test_uptake_compares_todays_spotlight_with_yesterdays_as_control(self):
        topics = ["child mortality versus life expectancy correlation 0.91 across countries",
                  "weather anomaly Bangkok temperature degrees warmer than usual",
                  "football Manchester United recent results season average points"]
        for i in range(5):
            self.broadcast(f"2026-12-{16 + i}", "analysis", topics[i % 3])
            self.put("thought_briefs", {"date": f"2026-12-{16 + i}", "text": topics[i % 3]})   # the brief echoes its own day's spotlight
        result = Ablation(self.memory, None).uptake()
        self.assertEqual("scored", result["status"])
        self.assertEqual(4, result["days"])                       # the first day has no "yesterday" to compare with
        self.assertEqual(1.0, result["echo_today"])
        self.assertEqual(1.0, result["advantage_over_yesterday"])  # unrelated topics: yesterday's echo is 0

    def test_a_brief_that_ignores_the_spotlight_shows_no_advantage(self):
        for i in range(5):
            self.broadcast(f"2026-12-{16 + i}", "analysis", f"topic number {i} about something entirely different subject{i}")
            self.put("thought_briefs", {"date": f"2026-12-{16 + i}", "text": "completely unrelated narration about gardening"})
        self.assertEqual(0.0, Ablation(self.memory, None).uptake()["advantage_over_yesterday"])

    def test_uptake_needs_enough_days(self):
        self.assertEqual("not-enough-data", Ablation(self.memory, None).uptake()["status"])

    def test_ablation_measures_with_versus_without_the_spotlight(self):
        self.put("workspace", {"date": "2026-12-16", "spotlight": {"id": "a", "source": "analysis", "text": self.SPOT}})

        def fn(prompt):
            return self.SPOT if "spotlight" in prompt.lower() and self.SPOT in prompt else "วันนี้คิดเรื่องอื่นทั้งหมดเลย"
        result = Ablation(self.memory, Provider(fn), now=D[0]).ablate()
        self.assertEqual("scored", result["status"])
        self.assertEqual(1.0, result["with_spotlight"])
        self.assertEqual(0.0, result["without_spotlight"])
        self.assertEqual(1.0, result["effect"])

    def test_no_spotlight_or_provider_or_failure_never_scores(self):
        self.assertEqual("no-spotlight", Ablation(self.memory, Provider(lambda p: "x")).ablate()["status"])
        self.put("workspace", {"date": "2026-12-16", "spotlight": {"id": "a", "source": "analysis", "text": self.SPOT}})
        self.assertEqual("no-provider", Ablation(self.memory, None).ablate()["status"])
        self.assertEqual("draft-failed", Ablation(self.memory, Provider(lambda p: RuntimeError("quota"))).ablate()["status"])

    def test_run_once_stores_one_record_a_day_and_summarises_it(self):
        self.put("workspace", {"date": "2026-12-16", "spotlight": {"id": "a", "source": "analysis", "text": self.SPOT}})
        ablation = Ablation(self.memory, Provider(lambda p: self.SPOT if self.SPOT in p else "ไม่เกี่ยว"), now=D[0])
        self.assertEqual("ran", ablation.run_once()["stage"])
        self.assertEqual("already-ran", ablation.run_once()["stage"])
        lines = ablation.summary()
        self.assertTrue(any("ทดลองเอาออก" in l and "มีผล" in l for l in lines))


if __name__ == "__main__":
    unittest.main()
