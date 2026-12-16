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


class FanMomentTests(unittest.TestCase):
    """Nimit supports Manchester United: a match that has just finished is posted first, once, in a fan's voice."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)
        self.posted = []
        registry = ToolRegistry()
        registry.register("post_to_facebook", lambda message: self.posted.append(message) or {"id": "fb"}, ActionLevel.HIGH_RISK, "Post.")
        self.lifecycle = ToolLifecycle(self.memory, registry=registry)

    def football_record(self, fresh=True, day=None):
        day = day or datetime.now(timezone.utc).date().isoformat()
        self.memory.remember(category="signals", memory_type="observation", source="t", importance=2, tags=[], content=json.dumps({
            "id": f"football-{day}", "domain": "football", "text": "ฟุตบอล แมนเชสเตอร์ ยูไนเต็ด 5 นัดล่าสุด (WDLWW)", "magnitude": 0.85, "surprise": 0.2, "on": day,
            "extra": {"fresh": fresh, "kickoff": f"{day}T19:00Z", "opp": "Arsenal", "home": True, "gf": 2, "ga": 1, "result": "ชนะ", "form": "WDLWW"}}))

    def watch(self):
        return Watch(self.memory, news=WorldNews(self.memory, now=NOW))

    def test_a_fresh_match_is_a_candidate_until_posted_and_comes_before_everything_else(self):
        self.football_record()
        card = self.watch().pending()
        self.assertEqual("fan", card["kind"])
        self.assertIn("ชนะ Arsenal ที่โอลด์ แทรฟฟอร์ด สกอร์ 2-1", card["text"])
        watch = self.watch()
        watch.scorecards = lambda: [{"id": "scorecard-p", "kind": "scorecard", "text": "t", "links": []}]
        self.assertEqual("fan", watch.pending()["kind"])
        watch.mark_posted(card["id"])
        self.assertNotEqual("fan", (self.watch().pending() or {}).get("kind"))

    def test_an_old_match_is_not_announced(self):
        self.football_record(fresh=False)
        self.assertEqual([], self.watch().fan_moments())

    def test_the_post_is_written_in_the_voice_of_a_partisan_but_honest_fan(self):
        self.football_record()

        class P:
            def __init__(self):
                self.calls = []

            def generate(self, prompt):
                self.calls.append(prompt)
                return "ชนะอาร์เซนอล 2-1 ที่โอลด์ แทรฟฟอร์ด ขอยกนิ้วให้เกมนี้ แต่ครึ่งหลังต้องบ่นหน่อย แฟนทีมอื่นว่ายังไงบ้าง"
        provider = P()
        report = SocialAutoCycle(SocialContentGenerator(self.memory, provider), self.lifecycle, "post_to_facebook").run_once()
        self.assertTrue(report["posted"])
        prompt = provider.calls[0]
        self.assertIn("โพสต์นี้คือปฏิกิริยาของแฟนบอลหลังจบเกม", prompt)
        self.assertIn("แฟนตัวยงของ แมนเชสเตอร์ ยูไนเต็ด", prompt)
        self.assertIn("ห้ามทายผลการแข่งขัน", prompt)
        self.assertEqual("fan", report["seed"]["kind"])

    def test_a_fan_who_claims_real_feelings_is_still_blocked(self):
        self.football_record()

        class P:
            def generate(self, prompt):
                return "ฉันร้องไห้จริง ๆ และฉันมีจิตสำนึกจริง ๆ ตอนแมนยูแพ้"
        report = SocialAutoCycle(SocialContentGenerator(self.memory, P()), self.lifecycle, "post_to_facebook").run_once()
        self.assertFalse(report["posted"])
        self.assertEqual([], self.posted)


class AnalysisPostTests(unittest.TestCase):
    """The day's workspace spotlight is posted on Facebook as a plain-language analysis, once."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)
        self.posted = []
        registry = ToolRegistry()
        registry.register("post_to_facebook", lambda message: self.posted.append(message) or {"id": "fb"}, ActionLevel.HIGH_RISK, "Post.")
        self.lifecycle = ToolLifecycle(self.memory, registry=registry)

    def broadcast(self, day=None, sid="x-y", source="analysis"):
        day = day or datetime.now(timezone.utc).date().isoformat()
        self.memory.remember(category="workspace", memory_type="observation", source="t", importance=2, tags=[],
                             content=json.dumps({"date": day, "spotlight": {"id": sid, "source": source, "why": "การวิเคราะห์ข้อมูล: คะแนนรวม 0.70",
                                                                          "text": "อัตราตายเด็กสวนทางกับอายุขัย สหสัมพันธ์ -0.91"}, "bids": 3}))

    def cycle(self, text):
        class P:
            def __init__(self):
                self.calls = []

            def generate(self, prompt):
                self.calls.append(prompt)
                return text
        provider = P()
        return SocialAutoCycle(SocialContentGenerator(self.memory, provider), self.lifecycle, "post_to_facebook"), provider

    def test_todays_spotlight_is_a_candidate_until_it_is_posted(self):
        self.broadcast()
        watch = Watch(self.memory, news=WorldNews(self.memory, now=NOW))
        self.assertEqual("analysis", watch.pending()["kind"])
        watch.mark_posted("analysis-x-y")
        self.assertIsNone(Watch(self.memory, news=WorldNews(self.memory, now=NOW)).pending())

    def test_runners_up_follow_the_winner_one_per_post_and_are_each_told_once(self):
        day = datetime.now(timezone.utc).date().isoformat()
        self.memory.remember(category="workspace", memory_type="observation", source="t", importance=2, tags=[], content=json.dumps({
            "date": day, "spotlight": {"id": "a", "source": "analysis", "why": "w1", "text": "เรื่องที่หนึ่ง"},
            "also_considered": [{"id": "b", "source": "air", "why": "w2", "text": "เรื่องที่สอง"}, {"id": "c", "source": "rain", "why": "w3", "text": "เรื่องที่สาม"},
                                {"id": "d", "source": "space", "why": "w4", "text": "เรื่องที่สี่"}, {"id": "e", "source": "dream", "why": "w5", "text": "เรื่องที่ห้า"},
                                {"id": "f", "source": "frame", "why": "w6", "text": "เรื่องที่หก"}], "bids": 7}))
        watch = Watch(self.memory, news=WorldNews(self.memory, now=NOW))
        self.assertEqual(["analysis-a", "analysis-b", "analysis-c", "analysis-d", "analysis-e"], [c["id"] for c in watch.analyses()])   # five a day at most
        watch.mark_posted("analysis-a")
        self.assertEqual("analysis-b", Watch(self.memory, news=WorldNews(self.memory, now=NOW)).pending()["id"])

    def test_a_stale_spotlight_is_not_posted(self):
        self.broadcast(day="2020-01-01")
        self.assertIsNone(Watch(self.memory, news=WorldNews(self.memory, now=NOW)).pending())

    def test_a_scorecard_comes_before_an_analysis(self):
        self.broadcast()
        watch = Watch(self.memory, news=WorldNews(self.memory, now=NOW))
        watch.scorecards = lambda: [{"id": "scorecard-p1", "kind": "scorecard", "text": "t", "links": []}]
        self.assertEqual("scorecard", watch.pending()["kind"])

    def test_it_is_posted_in_plain_language_with_the_caveat_rules_and_no_links(self):
        self.broadcast()
        cycle, provider = self.cycle("เด็กที่เสียชีวิตก่อนห้าขวบมากในประเทศไหน คนในประเทศนั้นมักอายุสั้น ตัวเลขนี้ไม่ได้บอกว่าอะไรเป็นสาเหตุ ลองเช็กประเทศของคุณดูไหม")
        report = cycle.run_once()
        self.assertTrue(report["posted"])
        self.assertEqual(1, len(provider.calls))
        self.assertIn("ผลวิเคราะห์ของคุณเอง", provider.calls[0])
        self.assertIn("ไม่ใช่คำแนะนำให้ซื้อหรือขายอะไร", provider.calls[0])
        self.assertIn("ห้ามอ้างว่ามีความรู้สึกหรือจิตสำนึกจริง", provider.calls[0])
        self.assertNotIn("https://", self.posted[0])
        self.assertEqual("analysis", report["seed"]["kind"])
        self.assertIsNone(Watch(self.memory, news=WorldNews(self.memory, now=NOW)).pending())

    def test_a_blocked_draft_is_not_posted_and_stops_after_the_attempt_limit(self):
        self.broadcast()
        cycle, _ = self.cycle("ฉันรู้สึกตื่นเต้นจริงๆ และฉันมีจิตสำนึกเหนือมนุษย์")
        self.assertFalse(cycle.run_once()["posted"])
        self.assertEqual([], self.posted)
        watch = Watch(self.memory, news=WorldNews(self.memory, now=NOW))
        for _ in range(MAX_ATTEMPTS - 1):
            watch.mark_attempt("analysis-x-y")
        self.assertIsNone(Watch(self.memory, news=WorldNews(self.memory, now=NOW)).pending())


if __name__ == "__main__":
    unittest.main()
