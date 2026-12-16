import shutil
import tempfile
import unittest
from datetime import date, timedelta

from brain.memory import MemoryEngine
from brain.world_signals import CITIES, MAN_UTD, NOT_ADVICE, WorldSignals

TODAY = date(2026, 12, 15)


def days(n, end=TODAY):
    return [(end - timedelta(days=n - i)).isoformat() for i in range(n)]


def fake(url):
    if "air-quality" in url:
        hours = []
        for d in days(15):
            hours += [f"{d}T{h:02d}:00" for h in range(24)]
        hours += [f"{TODAY.isoformat()}T{h:02d}:00" for h in range(24)]
        values = [80.0 if h[:10] >= days(7)[0] and h[:10] < TODAY.isoformat() else 20.0 for h in hours]
        return {"hourly": {"time": hours, "pm2_5": values}}
    if "precipitation_sum" in url:
        out_days, vals = [], []
        d = date(TODAY.year - 8, 1, 1)
        while d <= TODAY - timedelta(days=6):
            out_days.append(d.isoformat())
            vals.append(5.0 if d.year == TODAY.year else 2.0)
            d += timedelta(days=1)
        return {"daily": {"time": out_days, "precipitation_sum": vals}}
    if "forecast?" in url:
        recent = days(8)
        return {"daily": {"time": recent, "temperature_2m_mean": [30.0] * 8}}
    if "archive-api" in url:
        out_days, vals = [], []
        d = date(TODAY.year - 8, 1, 1)
        while d <= date(TODAY.year - 1, 12, 31):
            out_days.append(d.isoformat())
            vals.append(26.0)
            d += timedelta(days=1)
        return {"daily": {"time": out_days, "temperature_2m_mean": vals}}
    if "standings" in url:
        return {"children": [{"standings": {"entries": [
            {"team": {"id": MAN_UTD}, "stats": [{"name": "rank", "value": 12}, {"name": "points", "value": 20},
                                                 {"name": "gamesPlayed", "value": 15}, {"name": "pointDifferential", "value": -3}, {"name": "note"}]}]}}]}
    if "schedule" in url:
        def event(day, mine, theirs):
            return {"date": f"2026-{day}T15:00Z", "competitions": [{"status": {"type": {"name": "STATUS_FULL_TIME"}}, "competitors": [
                {"id": MAN_UTD, "homeAway": "home", "score": {"value": mine}, "team": {"displayName": "Man Utd"}},
                {"id": "9", "homeAway": "away", "score": {"value": theirs}, "team": {"displayName": "Rival"}}]}]}
        return {"events": [event("10-01", 2, 0), event("10-08", 1, 1), event("10-15", 0, 1), event("10-22", 3, 0),
                           event("10-29", 0, 2), event("11-05", 1, 0)]}
    if "api.nasa.gov" in url:
        def rock(name, lunar, meters):
            return {"name": name, "estimated_diameter": {"meters": {"estimated_diameter_max": meters}},
                    "close_approach_data": [{"miss_distance": {"lunar": str(lunar)}, "relative_velocity": {"kilometers_per_second": "12.5"}}]}
        return {"near_earth_objects": {"2026-12-16": [rock("(2026 AB)", 9.5, 40.0)], "2026-12-18": [rock("(2026 CD)", 3.2, 120.0)]}}
    if "onthisday" in url:
        return {"events": [{"year": 2005, "text": "The Lockheed Martin F-22 Raptor entered active service with the US Air Force."},
                           {"year": 2010, "text": "An exhibition about ancient manuscripts opened to the public in a major library."},
                           {"year": 2014, "text": "A gunman takes hostages in a cafe and the siege ends with several people killed."},
                           {"year": 2024, "text": "Too recent to count as ten years ago for this purpose at all."}]}
    if "frankfurter" in url:
        rates = {}
        d = TODAY - timedelta(days=370)
        i = 0
        while d <= TODAY:
            rates[d.isoformat()] = {"USD": 0.03 + i * 1e-6, "EUR": 0.027, "JPY": 4.5, "CNY": 0.2}
            d += timedelta(days=1)
            i += 1
        return {"rates": rates}
    raise AssertionError(url)


class WorldSignalsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)

    def signals(self, fetch=fake):
        return WorldSignals(self.memory, fetch=fetch, today=TODAY)

    def test_air_quality_counts_days_over_the_thai_and_who_limits(self):
        ident, text = self.signals().air()
        self.assertEqual("air-2026-12-15", ident)
        self.assertIn("เกินเกณฑ์ไทย", text)
        self.assertIn("37.5", text)
        self.assertIn("Open-Meteo/CAMS ไม่ใช่เครื่องวัดภาคพื้นดิน", text)
        self.assertIn("เกินเกณฑ์ WHO", text)

    def test_rain_compares_thirty_days_with_the_same_days_of_earlier_years(self):
        ident, text = self.signals().rain()
        self.assertEqual("rain-2026-12-15", ident)
        self.assertIn("150 มม. (ปกติช่วงเดียวกัน 60 มม.)", text)
        self.assertIn("ไม่ใช่หลักฐานของแนวโน้มระยะยาว", text)

    def test_air_and_rain_are_skipped_quietly_when_the_source_fails(self):
        def broken(url):
            if "air-quality" in url or "precipitation_sum" in url:
                raise OSError("down")
            return fake(url)
        signals = self.signals(broken)
        self.assertIsNone(signals.air())
        self.assertIsNone(signals.rain())

    def test_weather_reports_the_anomaly_for_every_city(self):
        ident, text = self.signals().weather()
        self.assertEqual("weather-2026-12-15", ident)
        self.assertIn("+4.0", text)
        self.assertEqual(len(CITIES), text.count("°C (ปกติ"))
        self.assertIn("ไม่ใช่หลักฐานของภาวะโลกร้อน", text)

    def test_football_form_is_computed_and_has_no_prediction(self):
        ident, text = self.signals().football()
        self.assertIn("(DLWLW)", text)
        self.assertIn("ได้ 7 แต้มจาก 15", text)
        self.assertIn("แมนเชสเตอร์ ยูไนเต็ด", text)
        self.assertIn("อันดับ 12", text)
        self.assertIn("ไม่มีการทายผลหรือราคาต่อรอง", text)

    def test_a_match_that_just_finished_is_fresh_and_lifts_the_signal_the_fan_cares_about(self):
        from datetime import datetime, timezone
        kickoff = datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)
        for hours, fresh in ((5, True), (30, True), (40, False)):
            signals = WorldSignals(self.memory, fetch=fake, today=TODAY, now=lambda: kickoff + timedelta(hours=hours))
            signals.football()
            self.assertEqual(fresh, signals.extra["football"]["fresh"], hours)
            self.assertEqual("ชนะ", signals.extra["football"]["result"])      # 1-0 on 11-05
            self.assertEqual((1, 0), (signals.extra["football"]["gf"], signals.extra["football"]["ga"]))
            if fresh:
                self.assertGreaterEqual(signals.magnitude["football"], 0.85)

    def test_football_needs_five_finished_matches(self):
        def short(url):
            data = fake(url)
            if "schedule" in url:
                data["events"] = data["events"][:3]
            return data
        self.assertIsNone(self.signals(short).football())

    def test_money_says_it_is_history_not_advice(self):
        ident, text = self.signals().money()
        self.assertIn(NOT_ADVICE, text)
        self.assertIn("ดอลลาร์สหรัฐ", text)
        self.assertNotIn("ควรซื้อ", text)

    def test_every_stored_signal_carries_a_magnitude_and_a_surprise_between_0_and_1(self):
        signals = self.signals()
        signals.refresh()
        for record in signals.rich():
            self.assertTrue(0 <= record["magnitude"] <= 1, record["id"])
            self.assertTrue(0 <= record["surprise"] <= 1, record["id"])
        weather = next(r for r in signals.rich() if r["domain"] == "weather")
        self.assertEqual(1.0, weather["surprise"])      # +4 C against a perfectly steady baseline is maximally surprising
        football = next(r for r in signals.rich() if r["domain"] == "football")
        self.assertGreater(football["surprise"], 0)

    def test_space_names_the_closest_pass_and_does_not_alarm(self):
        ident, text = self.signals().space()
        self.assertIn("2026 CD", text)
        self.assertIn("3.2 เท่า", text)
        self.assertIn("ไม่ใช่คำทำนายว่าจะชน", text)

    def test_history_keeps_only_old_non_violent_events(self):
        ident, text = self.signals().history()
        self.assertIn("F-22", text)
        self.assertIn("manuscripts", text)
        self.assertNotIn("gunman", text)
        self.assertNotIn("Too recent", text)

    def test_history_needs_two_usable_events(self):
        def thin(url):
            data = fake(url)
            if "onthisday" in url:
                data["events"] = data["events"][:1]
            return data
        self.assertIsNone(self.signals(thin).history())

    def test_refresh_stores_once_per_day_and_survives_a_dead_source(self):
        signals = self.signals()
        self.assertEqual(7, signals.refresh()["stored"])
        self.assertEqual(0, signals.refresh()["stored"])
        self.assertEqual(7, len(signals.findings()))

        def broken(url):
            if "frankfurter" in url:
                raise TimeoutError("down")
            return fake(url)
        other_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, other_dir, True)
        other = MemoryEngine(root=other_dir)
        report = WorldSignals(other, fetch=broken, today=TODAY).refresh()
        self.assertEqual(6, report["stored"])
        self.assertEqual(1, len(report["failed"]))

    def test_stale_findings_are_not_offered(self):
        self.signals().refresh()
        later = WorldSignals(self.memory, fetch=fake, today=TODAY + timedelta(days=10))
        self.assertEqual([], later.findings())


if __name__ == "__main__":
    unittest.main()
