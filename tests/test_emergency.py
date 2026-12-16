import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from brain.emergency import MAX_ATTEMPTS, MAX_PER_DAY, USGS, GDACS, Emergency
from brain.memory import MemoryEngine
from brain.social import SocialAutoCycle, SocialContentGenerator
from brain.tools import ActionLevel, ToolLifecycle, ToolRegistry

NOW = datetime(2026, 12, 16, 3, 0, tzinfo=timezone.utc)


def quake(eid, mag, place, lat, lon, minutes_ago=20, tsunami=0, depth=10, kind="earthquake"):
    when = NOW - timedelta(minutes=minutes_ago)
    return {"id": eid, "properties": {"mag": mag, "place": place, "time": int(when.timestamp() * 1000), "tsunami": tsunami, "type": kind},
            "geometry": {"coordinates": [lon, lat, depth]}}


def usgs(*features):
    return json.dumps({"features": list(features)}).encode()


def gdacs(*items):
    body = "".join(
        f"""<item><title>{t}</title><gdacs:eventtype>{kind}</gdacs:eventtype><gdacs:alertlevel>{level}</gdacs:alertlevel>
        <gdacs:iscurrent>true</gdacs:iscurrent><gdacs:eventid>{eid}</gdacs:eventid><gdacs:dateadded>{added}</gdacs:dateadded>
        <georss:point>{lat} {lon}</georss:point></item>""" for t, kind, level, eid, added, lat, lon in items)
    return (f'<rss xmlns:gdacs="http://www.gdacs.org" xmlns:georss="http://www.georss.org/georss"><channel>{body}</channel></rss>').encode()


def added(minutes_ago):
    return (NOW - timedelta(minutes=minutes_ago)).strftime("%a, %d %b %Y %H:%M:%S GMT")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)

    def emergency(self, quakes=(), alerts=()):
        def fetch(url):
            if url == USGS:
                return usgs(*quakes)
            if url == GDACS:
                return gdacs(*alerts)
            raise AssertionError(url)
        return Emergency(self.memory, fetch=fetch, now=NOW)


class DetectionTests(Base):
    def test_thresholds_depend_on_where_the_quake_is(self):
        events = self.emergency(quakes=[
            quake("big", 7.2, "Offshore Chile", -35.0, -72.0),               # >= 7.0 anywhere
            quake("sea", 6.1, "Sumatra, Indonesia", 2.0, 98.0),             # >= 6.0 in South-East Asia
            quake("thai", 5.1, "Chiang Rai, Thailand", 19.9, 99.8),         # >= 5.0 in or next to Thailand
            quake("small-sea", 5.5, "Mindanao, Philippines", 7.0, 125.0),   # below the SE-Asia bar
            quake("small-far", 6.4, "Peru", -8.0, -80.0),                   # below the world bar
            quake("tsunami", 6.6, "Kermadec Islands", -30.0, -177.0, tsunami=1),
        ]).pending()
        self.assertEqual({"usgs-big", "usgs-sea", "usgs-thai", "usgs-tsunami"}, {e["id"] for e in events})
        # a tsunami flag and a quake next to Thailand rank above their raw magnitude
        self.assertEqual(["usgs-tsunami", "usgs-big", "usgs-thai", "usgs-sea"], [e["id"] for e in events])

    def test_old_future_and_non_earthquake_events_are_ignored(self):
        events = self.emergency(quakes=[
            quake("old", 7.5, "X", 0, 0, minutes_ago=60 * 7),
            quake("future", 7.5, "X", 0, 0, minutes_ago=-30),
            quake("blast", 7.5, "X", 0, 0, kind="explosion"),
        ]).pending()
        self.assertEqual([], events)

    def test_the_text_states_only_feed_facts_and_the_early_report_caveat(self):
        event = self.emergency(quakes=[quake("t", 5.4, "Chiang Rai, Thailand", 19.9, 99.8, depth=12)]).pending()[0]
        self.assertIn("ขนาด 5.4", event["text"])
        self.assertIn("เวลาไทย", event["text"])
        self.assertIn("อาจถูกปรับตัวเลขภายหลัง", event["text"])
        self.assertIn("ในหรือติดกับประเทศไทย", event["text"])

    def test_gdacs_red_anywhere_and_orange_only_in_south_east_asia(self):
        events = self.emergency(alerts=[
            ("Red cyclone Alpha", "TC", "Red", 1, added(30), 15.0, -60.0),
            ("Orange flood Beta", "FL", "Orange", 2, added(30), 14.0, 101.0),
            ("Orange flood Gamma", "FL", "Orange", 3, added(30), 40.0, 3.0),     # orange far away: not an emergency here
            ("Red drought Delta", "DR", "Red", 4, added(30), 10.0, 10.0),         # slow hazards are not emergencies
            ("Red cyclone old", "TC", "Red", 5, added(60 * 9), 15.0, 100.0),      # too old
        ]).pending()
        self.assertEqual({"gdacs-TC-1", "gdacs-FL-2"}, {e["id"] for e in events})

    def test_one_dead_feed_never_hides_the_other(self):
        def fetch(url):
            if url == USGS:
                raise OSError("down")
            return gdacs(("Red cyclone Alpha", "TC", "Red", 1, added(10), 15.0, 100.0))
        events = Emergency(self.memory, fetch=fetch, now=NOW).pending()
        self.assertEqual(["gdacs-TC-1"], [e["id"] for e in events])


class LedgerTests(Base):
    def test_an_event_is_posted_once_and_attempts_are_limited(self):
        e = self.emergency(quakes=[quake("a", 7.1, "X", 0, 0)])
        self.assertEqual(1, len(e.pending()))
        e.mark_posted("usgs-a")
        self.assertEqual([], self.emergency(quakes=[quake("a", 7.1, "X", 0, 0)]).pending())
        e2 = self.emergency(quakes=[quake("b", 7.1, "X", 0, 0)])
        for _ in range(MAX_ATTEMPTS):
            e2.mark_attempt("usgs-b")
        self.assertEqual([], self.emergency(quakes=[quake("b", 7.1, "X", 0, 0)]).pending())

    def test_a_daily_ceiling_stops_a_runaway(self):
        e = self.emergency(quakes=[quake("z", 7.1, "X", 0, 0)])
        for i in range(MAX_PER_DAY):
            e.mark_posted(f"old-{i}")
        self.assertEqual([], e.pending())

    def test_the_most_serious_event_comes_first(self):
        events = self.emergency(quakes=[quake("m7", 7.0, "A", 0, 0), quake("m8", 8.1, "B", 0, 0)]).pending()
        self.assertEqual("usgs-m8", events[0]["id"])


class UrgentPostTests(Base):
    def setUp(self):
        super().setUp()
        self.posted = []
        registry = ToolRegistry()
        registry.register("post_to_facebook", lambda message: self.posted.append(message) or {"id": "fb"}, ActionLevel.HIGH_RISK, "Post.")
        self.lifecycle = ToolLifecycle(self.memory, registry=registry)

    def cycle(self, text):
        class P:
            def __init__(self):
                self.calls = []

            def generate(self, prompt):
                self.calls.append(prompt)
                return text
        provider = P()
        return SocialAutoCycle(SocialContentGenerator(self.memory, provider), self.lifecycle, "post_to_facebook"), provider

    SEED = {"kind": "emergency", "text": "แผ่นดินไหวขนาด 7.1 ที่ X", "sources": []}

    def test_it_posts_even_when_the_daily_ceiling_is_reached_but_a_normal_post_would_be_held(self):
        import brain.publication_cadence as cadence
        original = cadence.PublicationCadence.has_slot
        cadence.PublicationCadence.has_slot = lambda self, platform, now=None: False
        self.addCleanup(setattr, cadence.PublicationCadence, "has_slot", original)
        text = "เกิดแผ่นดินไหวขนาด 7.1 ที่ X เป็นรายงานเบื้องต้นและอาจถูกปรับภายหลัง โปรดติดตามประกาศจากหน่วยงานทางการ"
        cycle, provider = self.cycle(text)
        self.assertEqual("cadence-hold", cycle.run_once(seed=self.SEED)["stage"])
        report = cycle.run_once(seed=self.SEED, urgent=True)
        self.assertTrue(report["posted"])
        self.assertEqual(1, len(provider.calls))                   # drafted once; never asked "do I want to post?"
        self.assertIn("นี่คือเหตุฉุกเฉิน", provider.calls[0])
        self.assertIn("ห้ามเพิ่มตัวเลขผู้เสียชีวิต", provider.calls[0])
        self.assertIn("1784", provider.calls[0])
        self.assertNotIn("#", self.posted[0])                      # no hashtag block on an emergency

    def test_an_urgent_draft_still_goes_through_the_claim_safety_gate(self):
        cycle, _ = self.cycle("ฉันรู้สึกกลัวมาก และฉันมีจิตสำนึกจริง")
        report = cycle.run_once(seed=self.SEED, urgent=True)
        self.assertFalse(report["posted"])
        self.assertEqual([], self.posted)


if __name__ == "__main__":
    unittest.main()
