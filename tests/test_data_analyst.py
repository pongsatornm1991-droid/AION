import json
import shutil
import tempfile
import unittest
from datetime import date

from brain.data_analyst import INDICATORS, MIN_COUNTRIES, DataAnalyst, ranks, spearman
from brain.memory import MemoryEngine

TODAY = date(2026, 12, 15)
CODES = list(INDICATORS)


def fake_fetch(url):
    if "/country?" in url:
        return [{}, [{"id": f"C{i}", "name": f"Country {i}", "region": {"value": "World"}} for i in range(80)]
                + [{"id": "WLD", "name": "World", "region": {"value": "Aggregates"}}]]
    code = next(c for c in CODES if c in url)
    k = CODES.index(code)
    rows = []
    for i in range(80):
        # indicator 0 and 1 rise together, 2 falls as 0 rises, the rest are scrambled
        value = {0: i, 1: i * 2 + 1, 2: -i}.get(k, (i * (k + 7) * 37) % 83)
        if i == 5 and k == 1:
            value = 400   # an outlier
        rows.append({"countryiso3code": f"C{i:02d}", "country": {"id": f"C{i}"}, "date": "2024", "value": value})
    rows.append({"countryiso3code": "WLD", "country": {"id": "WLD"}, "date": "2024", "value": 1})
    return [{}, rows]


class DataAnalystTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)

    def analyst(self, fetch=fake_fetch):
        return DataAnalyst(self.memory, fetch=fetch, today=TODAY)

    def test_ranks_share_the_mean_for_ties_and_spearman_is_exact_for_monotone_data(self):
        self.assertEqual([1.0, 2.5, 2.5, 4.0], ranks([1, 5, 5, 9]))
        self.assertAlmostEqual(1.0, spearman([1, 2, 3, 4], [10, 20, 30, 40]))
        self.assertAlmostEqual(-1.0, spearman([1, 2, 3, 4], [4, 3, 2, 1]))
        self.assertIsNone(spearman([1, 1, 1], [1, 2, 3]))

    def test_refresh_downloads_everything_once_and_drops_aggregates(self):
        analyst = self.analyst()
        self.assertEqual(len(INDICATORS), analyst.refresh()["downloaded"])
        self.assertEqual(0, analyst.refresh()["downloaded"])
        snap = analyst._snapshots()[0]["values"]
        self.assertNotIn("WLD", snap)
        self.assertGreaterEqual(len(snap), MIN_COUNTRIES)

    def test_findings_report_the_strongest_pairs_with_computed_numbers(self):
        analyst = self.analyst()
        analyst.refresh()
        findings = analyst.findings()
        self.assertTrue(findings)
        ident, text, links = findings[0]
        self.assertTrue(any("= +0.9" in t or "= +1.0" in t for _, t, _ in findings))
        self.assertIn("80 ประเทศ", text)
        self.assertIn("ไม่ได้แปลว่าอันหนึ่งเป็นสาเหตุของอีกอัน", text)
        self.assertTrue(all(l.startswith("https://data.worldbank.org/") for l in links))
        self.assertTrue(any("= -0.9" in t or "= -1.0" in t for _, t, _ in findings))   # the falling pair is reported with its sign

    def test_each_finding_has_a_surprise_from_its_biggest_rule_breaker(self):
        analyst = self.analyst()
        analyst.refresh()
        findings = analyst.findings()
        self.assertTrue(all(0 <= analyst.surprise[i] <= 1 for i, _, _ in findings))
        self.assertTrue(any(v > 0 for v in analyst.surprise.values()))

    def test_too_few_countries_means_no_snapshot(self):
        def few(url):
            if "/country?" in url:
                return fake_fetch(url)
            out = fake_fetch(url)
            out[1] = out[1][:10]
            return out
        report = self.analyst(few).refresh()
        self.assertEqual(0, report["downloaded"])
        self.assertEqual([], self.analyst(few).findings())

    def test_a_failing_source_is_reported_not_raised(self):
        def down(url):
            raise TimeoutError("down")
        self.assertEqual("all-failed", self.analyst(down).refresh()["stage"])

    def test_old_values_are_ignored(self):
        def old(url):
            out = fake_fetch(url)
            for row in out[1]:
                row["date"] = "2010"
            return out
        self.assertEqual(0, self.analyst(old).refresh()["downloaded"])


if __name__ == "__main__":
    unittest.main()
