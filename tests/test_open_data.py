import json
import tempfile
import unittest
from datetime import date

from brain.memory import MemoryEngine
from brain.open_data import COUNTRIES, INDICATORS, WORLD, OpenData, parse_series

TODAY = date(2026, 12, 15)


def reply(code_values):
    rows = []
    for iso, years in code_values.items():
        for year, value in years.items():
            rows.append({"countryiso3code": iso, "date": str(year), "value": value})
    return [{"page": 1}, rows]


def full_payload():
    values = {WORLD: {2024: 60.0, 2014: 40.0}}
    for i, iso in enumerate(COUNTRIES):
        values[iso] = {2024: 50.0 + i, 2014: 30.0 + i, 2023: 49.0 + i}
    return reply(values)


class OpenDataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.memory = MemoryEngine(root=self.tmp.name)

    def test_parse_drops_rows_without_numbers(self):
        payload = reply({"THA": {2024: 90.0, 2025: None}})
        self.assertEqual({"THA": {2024: 90.0}}, parse_series(payload))
        with self.assertRaises(ValueError):
            parse_series([{"message": "bad"}])

    def test_refresh_downloads_each_indicator_once_a_week(self):
        calls = []
        od = OpenData(self.memory, fetch=lambda url: calls.append(url) or full_payload(), today=TODAY)
        self.assertEqual(len(INDICATORS), od.refresh()["downloaded"])
        self.assertEqual(0, od.refresh()["downloaded"])
        self.assertEqual(len(INDICATORS), len(calls))

    def test_one_failed_indicator_does_not_stop_the_rest(self):
        def fetch(url):
            if INDICATORS[0]["code"] in url:
                raise TimeoutError("slow")
            return full_payload()
        report = OpenData(self.memory, fetch=fetch, today=TODAY).refresh()
        self.assertEqual(len(INDICATORS) - 1, report["downloaded"])
        self.assertEqual(1, len(report["failed"]))

    def test_all_failing_is_reported(self):
        def fetch(url):
            raise TimeoutError("down")
        self.assertEqual("all-failed", OpenData(self.memory, fetch=fetch, today=TODAY).refresh()["stage"])

    def test_findings_are_computed_by_code(self):
        od = OpenData(self.memory, fetch=lambda url: full_payload(), today=TODAY)
        od.refresh()
        findings = od.findings()
        ident, text, links = findings[0]
        self.assertTrue(ident.startswith("opendata-"))
        self.assertIn("ไทย", text)
        self.assertIn("50.0", text)      # THA is index 0 -> 50.0 in 2024
        self.assertIn("+20.0", text)     # 50 - 30 over ten years
        self.assertIn("อันดับ 10", text)  # lowest of ten
        self.assertIn("ไม่ใช่ตัวเลขที่โมเดลเดา", text)
        self.assertTrue(all(link.startswith("https://data.worldbank.org/") for link in links))

    def test_stale_or_missing_data_is_skipped(self):
        stale = reply({iso: {2015: 10.0} for iso in list(COUNTRIES) + [WORLD]})
        od = OpenData(self.memory, fetch=lambda url: stale, today=TODAY)
        od.refresh()
        self.assertEqual([], od.findings())

    def test_garbage_in_memory_is_ignored(self):
        self.memory.remember(category="open_data", memory_type="observation", source="x", importance=1, content="not json", tags=[])
        self.assertEqual([], OpenData(self.memory, today=TODAY).findings())


if __name__ == "__main__":
    unittest.main()
