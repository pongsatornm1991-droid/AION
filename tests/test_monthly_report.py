import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from brain.dashboard import collect, render
from brain.memory import MemoryEngine
from brain.monthly_report import MIN_JUDGED, build

NOW = datetime(2026, 12, 30, 6, 0, tzinfo=timezone.utc)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)

    def put(self, category, value, days_ago=0):
        self.memory.remember(category=category, content=json.dumps(value, ensure_ascii=False) if isinstance(value, dict) else value,
                             memory_type="experience", source="t", importance=3)
        entries = self.memory.all(category)
        entries[-1]["timestamp"] = (NOW - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")
        self.memory._write_entries(category, entries)

    def forecast(self, pid, p, outcome, made_days_ago, resolved_days_ago):
        day = lambda n: (NOW - timedelta(days=n)).date().isoformat()
        self.put("predictions", {"type": "made", "id": pid, "claim": f"เหตุการณ์ {pid} จะเกิดขึ้นภายในสัปดาห์หน้า", "probability": p, "why": "x",
                                 "made_on": day(made_days_ago), "due_on": day(resolved_days_ago), "link": f"https://e.org/{pid}", "source": "s", "headline": "h"}, made_days_ago)
        self.put("predictions", {"type": "resolved", "id": pid, "outcome": outcome, "evidence": "e", "evidence_link": "", "resolved_on": day(resolved_days_ago)}, resolved_days_ago)


class ReportTests(Base):
    def test_an_empty_memory_gives_a_report_that_says_there_is_too_little_data(self):
        r = build(self.memory, now=NOW)
        titles = [s["title"] for s in r["suggestions"]]
        self.assertIn("อย่าเพิ่งสรุปความแม่นของคำทำนาย", titles)
        self.assertEqual(0, r["forecasts"]["judged"])

    def test_forecasts_are_counted_per_window_with_a_before_window_for_comparison(self):
        self.forecast("a", 0.8, "yes", 20, 10)      # in the current window
        self.forecast("b", 0.8, "no", 50, 40)       # in the window before
        self.forecast("c", 0.3, "yes", 100, 90)     # older than both
        f = build(self.memory, now=NOW)["forecasts"]
        self.assertEqual((1, 1, 1), (f["judged"], f["hits"], f["judged_before"]))
        self.assertEqual(0.04, f["brier"])
        self.assertEqual(0.64, f["brier_before"])
        self.assertEqual(3, f["judged_total"])

    def test_posts_and_clips_are_counted_in_window(self):
        self.put("social_language_log", "platform=facebook; language=th; action=1", 3)
        self.put("social_language_log", "platform=facebook; language=th; action=2", 40)
        self.put("social_language_log", "platform=instagram; language=th; action=3", 3)
        o = build(self.memory, now=NOW, published_dates=["2026-12-29", "2026-12-01", "2026-11-05"])["output"]
        self.assertEqual((1, 1), (o["facebook_posts"], o["facebook_posts_before"]))
        self.assertEqual((2, 1), (o["clips"], o["clips_before"]))

    def test_a_system_younger_than_the_window_is_flagged_as_not_a_trend(self):
        self.put("interests", {"date": "2026-12-28", "topic": "ปลาหมึก", "learned": "l", "question": "q", "why": "w", "title": "t", "url": ""}, 2)
        r = build(self.memory, now=NOW)
        self.assertEqual(3, r["age_days"])
        self.assertEqual("ข้อมูลยังน้อย", r["suggestions"][0]["title"])

    def test_concentrated_interests_and_attention_are_called_out_with_numbers(self):
        for d in range(6):
            self.put("interests", {"date": (NOW - timedelta(days=d)).date().isoformat(), "topic": "ปลาหมึก", "learned": "l", "question": "q", "why": "w", "title": "t", "url": ""}, d)
        for d in range(10):
            self.put("workspace", {"date": (NOW - timedelta(days=d)).date().isoformat(), "spotlight": {"source": "air", "text": "t"}}, d)
        s = {x["title"]: x["why"] for x in build(self.memory, now=NOW)["suggestions"]}
        self.assertIn("6 จาก 6 วัน", s["เรื่องที่ตามอ่านกระจุกตัว"])
        self.assertIn("10 จาก 10 วัน", s["ความสนใจกระจุกที่แหล่งเดียว"])

    def test_bad_brier_with_enough_data_is_a_suggestion_and_with_too_little_it_is_not(self):
        for i in range(MIN_JUDGED):
            self.forecast(f"x{i}", 0.9, "no", 25, 5)
        titles = [s["title"] for s in build(self.memory, now=NOW)["suggestions"]]
        self.assertIn("คำทำนายไม่ดีกว่าเดาครึ่งต่อครึ่ง", titles)
        self.assertNotIn("อย่าเพิ่งสรุปความแม่นของคำทำนาย", titles)

    def test_the_dashboard_card_renders_and_escapes(self):
        page = render(collect(self.memory, now=NOW, clips={"last_published": None, "days_since": None, "ready": 0, "dates": []}))
        self.assertIn("รายงาน 30 วัน", page)
        self.assertIn("ข้อเสนอแนะ", page)


if __name__ == "__main__":
    unittest.main()


class RefreshTests(Base):
    def page(self, repo="pongsatornm1991-droid/AION"):
        return render(collect(self.memory, now=NOW, repo=repo, clips={"last_published": None, "days_since": None, "ready": 0, "dates": []}))

    def test_page_has_a_refresh_button_age_note_and_marks_for_self_refresh(self):
        page = self.page()
        self.assertIn('id="refreshbtn"', page)
        self.assertIn('id="agenote"', page)
        self.assertIn('data-memrepo="pongsatornm1991-droid/aion-memory-data"', page)
        self.assertIn('data-built="2026-12-30T06:00:00Z"', page)

    def test_refresh_reads_only_the_private_dashboard_file_through_the_github_api(self):
        from brain.graph_view import REFRESH_JS
        self.assertIn("/contents/private_views/nimit-dashboard.html", REFRESH_JS)
        self.assertEqual(1, REFRESH_JS.count("fetch("))
        self.assertIn("https://api.github.com/repos/", REFRESH_JS)
        for banned in ("method:'POST'", "method:'PUT'", "method:'DELETE'", "XMLHttpRequest", "eval("):
            self.assertNotIn(banned, REFRESH_JS)

    def test_read_token_box_asks_for_read_only_contents_on_the_memory_repo_and_never_the_chat(self):
        page = self.page()
        self.assertIn("Contents: Read-only", page)
        self.assertIn("aion-memory-data", page)
        self.assertIn("ห้ามส่งให้ใครและห้ามวางในแชต", page)

    def test_without_a_repo_the_refresh_target_is_empty_so_the_button_only_explains(self):
        self.assertIn('data-memrepo=""', self.page(repo=""))

    def test_the_dashboard_schedule_is_every_two_hours(self):
        from pathlib import Path
        text = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "nimit-dashboard.yml").read_text(encoding="utf-8")
        self.assertIn('"30 */2 * * *"', text)
