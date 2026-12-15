import json
import shutil
import tempfile
import unittest
from datetime import datetime, timezone

from brain.memory import MemoryEngine
from brain.social import SocialAutoCycle, SocialContentGenerator
from brain.tools import ActionLevel, ToolLifecycle, ToolRegistry
from brain.watch import MAX_ATTEMPTS, Watch
from brain.world_news import CATEGORY as NEWS, WorldNews

NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)


def story(memory, n, source, region, title, link):
    memory.remember(category=NEWS, memory_type="observation", source="world-news", importance=1,
                    content=json.dumps({"link": link, "title": title, "summary": "", "published": NOW.isoformat(),
                                        "source": source, "region": region, "lang": "en"}), tags=["news"])


class WatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)

    def broad_story(self):
        for n, (src, region) in enumerate([("BBC", "UK"), ("NHK", "Japan"), ("Reuters", "World"), ("ABC", "Australia")]):
            story(self.memory, n, src, region, "Global shipping lanes reopen after port strike ends", f"https://e.org/{n}")

    def watch(self):
        return Watch(self.memory, news=WorldNews(self.memory, now=NOW))

    def test_broad_event_becomes_a_signal(self):
        self.broad_story()
        signal = self.watch().pending()
        self.assertEqual(4, signal["outlets"])
        self.assertTrue(signal["id"].startswith("watch-"))
        self.assertIn("ห้ามเพิ่มข้อเท็จจริง", signal["text"])

    def test_narrow_event_is_not_a_signal(self):
        for n, src in enumerate(["BBC", "Sky", "Guardian"]):
            story(self.memory, n, src, "UK", "Council approves new cycling bridge plan", f"https://e.org/{n}")
        self.assertIsNone(self.watch().pending())

    def test_violence_never_becomes_a_signal(self):
        for n, (src, region) in enumerate([("BBC", "UK"), ("NHK", "Japan"), ("Reuters", "World")]):
            story(self.memory, n, src, region, "Bombing kills dozens in market attack", f"https://e.org/{n}")
        self.assertIsNone(self.watch().pending())

    def test_posted_signal_is_not_repeated(self):
        self.broad_story()
        w = self.watch()
        w.mark_posted(w.pending()["id"])
        self.assertIsNone(w.pending())

    def test_a_stubborn_signal_is_dropped_after_max_attempts(self):
        self.broad_story()
        w = self.watch()
        sid = w.pending()["id"]
        for _ in range(MAX_ATTEMPTS):
            self.assertIsNotNone(w.pending())
            w.mark_attempt(sid, "blocked")
        self.assertIsNone(w.pending())


class ScorecardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)

    def ledger(self, outcome, pid="p1"):
        made = {"type": "made", "id": pid, "claim": "ราคาของจะลดลง", "probability": 0.7, "why": "สต็อกล้น", "made_on": "2026-11-01",
                "due_on": "2026-11-20", "link": "https://e.org/x", "source": "BBC", "headline": "h"}
        done = {"type": "resolved", "id": pid, "outcome": outcome, "evidence": "e", "resolved_on": "2026-11-25", "evidence_link": None}
        for record in (made, done):
            self.memory.remember(category="predictions", content=json.dumps(record, ensure_ascii=False), memory_type="forecast",
                                 source="predictions", importance=3, tags=[])

    def test_a_scored_forecast_becomes_a_scorecard_that_owns_up_to_a_miss(self):
        self.ledger("no")
        card = Watch(self.memory, news=WorldNews(self.memory, now=NOW)).pending()
        self.assertEqual("scorecard", card["kind"])
        self.assertIn("70%", card["text"])
        self.assertIn("พลาด", card["text"])
        self.assertIn("Brier", card["text"])

    def test_unknown_outcomes_are_never_announced_and_a_posted_card_is_not_repeated(self):
        self.ledger("unknown")
        watch = Watch(self.memory, news=WorldNews(self.memory, now=NOW))
        self.assertIsNone(watch.pending())
        self.ledger("yes", "p2")
        card = watch.pending()
        self.assertIn("ถูกทาง", card["text"])
        watch.mark_posted(card["id"])
        self.assertIsNone(watch.pending())


class WatchPostTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)
        for n, (src, region) in enumerate([("BBC", "UK"), ("NHK", "Japan"), ("Reuters", "World")]):
            story(self.memory, n, src, region, "Global shipping lanes reopen after port strike ends", f"https://e.org/{n}")
        self.posted = []
        registry = ToolRegistry()
        registry.register("post_to_facebook", lambda message: self.posted.append(message) or {"id": "fb"}, ActionLevel.HIGH_RISK, "Post.")
        self.lifecycle = ToolLifecycle(self.memory, registry=registry)

    def _cycle(self, text):
        class P:
            calls = []

            def generate(self, prompt):
                self.calls.append(prompt)
                return text
        provider = P()
        provider.calls = []
        return SocialAutoCycle(SocialContentGenerator(self.memory, provider), self.lifecycle, "post_to_facebook"), provider

    def _news_now(self, monkeypatch=None):
        import brain.watch as watch_module
        original = watch_module.WorldNews
        watch_module.WorldNews = lambda memory: original(memory, now=NOW)
        self.addCleanup(setattr, watch_module, "WorldNews", original)

    def test_a_signal_is_posted_without_asking_whether_to_speak_and_without_sources(self):
        self._news_now()
        cycle, provider = self._cycle("หลายสำนักข่าวรายงานตรงกันว่าเส้นทางเรือกลับมาเปิดแล้ว ตามหัวข้อข่าวที่อ่าน ทุกคนคิดว่าจะกระทบราคาของไหม")
        report = cycle.run_once()
        self.assertTrue(report["posted"])
        self.assertEqual(1, len(provider.calls))               # drafted once, never asked "do I want to post"
        self.assertIn("คุณไม่ใช่ผู้ประกาศข่าว", provider.calls[0])
        self.assertIn("ไม่ต้องใส่ชื่อสำนักข่าว ลิงก์", provider.calls[0])
        self.assertNotIn("แหล่งข่าว:", self.posted[0])
        self.assertNotIn("https://", self.posted[0])
        self.assertEqual("watch-", report["seed"]["watch_id"][:6])
        self.assertIsNone(Watch(self.memory, news=WorldNews(self.memory, now=NOW)).pending())

    def test_a_blocked_signal_draft_is_not_posted_and_counts_an_attempt(self):
        self._news_now()
        cycle, _ = self._cycle("ฉันรู้สึกตื่นเต้นจริงๆ และฉันมีจิตสำนึกเหนือมนุษย์")
        report = cycle.run_once()
        self.assertFalse(report["posted"])
        self.assertEqual([], self.posted)
        attempts = [e for e in self.memory.all("watch_reports") if '"attempt"' in e["content"]]
        self.assertEqual(1, len(attempts))


if __name__ == "__main__":
    unittest.main()
