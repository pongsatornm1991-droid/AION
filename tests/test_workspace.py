import json
import shutil
import tempfile
import unittest
from datetime import datetime, timezone

from brain.memory import MemoryEngine
from brain.workspace import CATEGORY, Workspace

D1 = datetime(2026, 12, 16, tzinfo=timezone.utc)
D2 = datetime(2026, 12, 17, tzinfo=timezone.utc)


def put(memory, category, record):
    memory.remember(category=category, memory_type="observation", source="t", importance=2,
                    content=json.dumps(record, ensure_ascii=False), tags=[])


class FakeBids(Workspace):
    """A workspace whose parts are replaced by fixed bids, to test scoring and broadcasting on their own."""
    fixed = []

    def bids(self):
        return [dict(b) for b in self.fixed]


def bid(ident, source, salience, surprise=0.0, text="เรื่อง"):
    return {"id": ident, "source": source, "text": text + ident, "links": ["https://e.org/" + ident], "salience": salience, "surprise": surprise}


class ScoringTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)

    def ws(self, bids, now=D1):
        FakeBids.fixed = bids
        return FakeBids(self.memory, now=now)

    def test_the_score_is_the_weighted_sum_computed_by_code(self):
        ranked = self.ws([]).score([bid("a", "analysis", 0.8, 0.5)])
        self.assertEqual(round(0.5 * 0.8 + 0.3 * 0.5 + 0.2 * 1.0, 3), ranked[0]["score"])

    def test_a_surprising_miss_can_beat_a_strong_signal(self):
        ranked = self.ws([]).score([bid("strong", "analysis", 0.9), bid("miss", "scorecard", 0.8, 0.9)])
        self.assertEqual("miss", ranked[0]["id"])

    def test_the_winner_is_broadcast_once_a_day_with_reasons_and_runners_up(self):
        workspace = self.ws([bid("a", "analysis", 0.9), bid("b", "weather", 0.4), bid("c", "space", 0.2)])
        report = workspace.run_once()
        self.assertEqual("broadcast", report["stage"])
        self.assertEqual("a", report["spotlight"]["id"])
        self.assertIn("การวิเคราะห์ข้อมูล", report["spotlight"]["why"])
        record = workspace.current()
        self.assertEqual(3, record["bids"])
        self.assertEqual(["b", "c"], [o["id"] for o in record["also_considered"]])
        self.assertEqual("already-broadcast", workspace.run_once()["stage"])
        self.assertEqual(1, len(self.memory.all(CATEGORY)))

    def test_yesterdays_winner_loses_its_novelty_so_attention_moves_on(self):
        bids = [bid("a", "analysis", 0.62), bid("b", "weather", 0.55)]
        self.assertEqual("a", self.ws(bids).run_once()["spotlight"]["id"])
        self.assertEqual("b", self.ws(bids, now=D2).run_once()["spotlight"]["id"])

    def test_a_kind_that_keeps_winning_tires_so_other_kinds_get_a_turn(self):
        strong = [bid(f"a{i}", "analysis", 0.9) for i in range(8)]
        weaker = bid("w", "weather", 0.7)
        winners = []
        for day in range(8):
            now = datetime(2026, 12, 16 + day, tzinfo=timezone.utc)
            winners.append(self.ws(strong + [weaker], now=now).run_once()["spotlight"]["source"])
        self.assertEqual("analysis", winners[0])
        self.assertIn("weather", winners)          # fatigue let the weaker kind win once the analyses had piled up
        self.assertLess(winners.count("analysis"), 8)

    def test_money_never_bids(self):
        put(self.memory, "signals", {"id": "money-2026-12-16", "domain": "money", "text": "บาท", "magnitude": 1.0, "surprise": 1.0, "on": "2026-12-16"})
        put(self.memory, "signals", {"id": "air-2026-12-16", "domain": "air", "text": "ฝุ่น", "magnitude": 0.3, "surprise": 0.0, "on": "2026-12-16"})
        sources = {b["source"] for b in Workspace(self.memory, now=D1).bids()}
        self.assertIn("air", sources)
        self.assertNotIn("money", sources)

    def test_no_bids_broadcasts_nothing(self):
        self.assertEqual("no-bids", self.ws([]).run_once()["stage"])
        self.assertIsNone(self.ws([]).current())

    def test_attention_counts_and_brief_item(self):
        workspace = self.ws([bid("a", "analysis", 0.9)])
        workspace.run_once()
        self.ws([bid("w", "weather", 0.9)], now=D2).run_once()
        self.assertEqual({"analysis": 1, "weather": 1}, workspace.attention_counts())
        item = self.ws([], now=D2).brief_item()
        self.assertTrue(item["first"])
        self.assertEqual("spotlight-w", item["item_id"])
        self.assertEqual("world", item["kind"])
        self.assertIn("ชนะการแข่งขันความสนใจ", item["text"])
        self.assertEqual(["https://e.org/w"], item["sources"])

    def test_no_brief_item_for_a_stale_broadcast(self):
        self.ws([bid("a", "analysis", 0.9)]).run_once()
        self.assertIsNone(self.ws([], now=D2).brief_item())


class RealPartsTests(unittest.TestCase):
    """The real modules bid; a broken or empty one never stops the rest."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)

    def test_empty_memory_is_quietly_no_bids(self):
        self.assertEqual("no-bids", Workspace(self.memory, now=D1).run_once()["stage"])

    def test_signals_and_dreams_bid_with_their_own_strength(self):
        put(self.memory, "signals", {"id": "weather-2026-12-16", "domain": "weather", "text": "อากาศผิดปกติ", "magnitude": 0.7, "on": "2026-12-16"})
        put(self.memory, "dreams", {"date": "2026-12-16", "tensions": [{"why": "สองเรื่องขัดกัน", "a": "x", "b": "y", "links": []}], "unsure": [], "dream": None})
        bids = {b["id"]: b for b in Workspace(self.memory, now=D1).bids()}
        self.assertEqual(0.7, bids["weather-2026-12-16"]["salience"])
        self.assertAlmostEqual(0.4, bids["dream-2026-12-16"]["salience"])

    def test_a_forecast_it_got_badly_wrong_bids_with_high_surprise(self):
        put(self.memory, "predictions", {"type": "made", "id": "p1", "claim": "ราคาจะลดลง", "probability": 0.9, "why": "w", "made_on": "2026-11-01",
                                         "due_on": "2026-11-20", "link": "https://e.org/p", "source": "BBC", "headline": "h"})
        put(self.memory, "predictions", {"type": "resolved", "id": "p1", "outcome": "no", "evidence": "e", "resolved_on": "2026-12-01"})
        bids = [b for b in Workspace(self.memory, now=D1).bids() if b["source"] == "scorecard"]
        self.assertEqual(1, len(bids))
        self.assertAlmostEqual(0.9, bids[0]["surprise"])


if __name__ == "__main__":
    unittest.main()
