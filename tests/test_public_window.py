import json
import shutil
import tempfile
import unittest
import xml.dom.minidom
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from brain import charts, sensors
from brain.code_proposals import path_allowed
from brain.memory import MemoryEngine
from brain.public_window import PublicWindow
from brain.sensors import Sensors, co2_rows, measure

T0 = datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc)
CO2 = "# header\nyear,month,day,decimal,average,ndays,1 year ago,10 years ago,increase\n2026,12,6,2026.93,430.05,7,427.27,404.09,150.9\n2026,12,13,2026.95,430.63,7,427.20,405.03,151.2\n2026,12,20,2026.97,-999.99,0,427.2,405.0,-999.99\n"


def world(url, pm=20.0, quakes=31):
    """A stand-in for every source, answering for whatever window is asked."""
    if "co2_weekly" in url:
        return CO2
    if "planetary-k" in url:
        return json.dumps([{"time_tag": f"2026-12-{d:02d}T00:00:00", "Kp": d % 5} for d in range(15, 30)])
    if "earthquake" in url:
        return json.dumps({"count": quakes})
    q = dict(part.split("=", 1) for part in url.split("?")[1].split("&"))
    days = (date.fromisoformat(q["end_date"]) - date.fromisoformat(q["start_date"])).days + 1
    if "pm2_5" in url:
        return json.dumps({"hourly": {"pm2_5": [pm] * (days * 24)}})
    return json.dumps({"daily": {"shortwave_radiation_sum": [17.0] * days}})


class Model:
    def __init__(self, probability=0.7, ok=True):
        self.probability, self.ok, self.prompts = probability, ok, []

    def generate(self, prompt):
        self.prompts.append(prompt)
        if "หน้าเว็บสาธารณะ" in prompt:
            n = sum(1 for line in prompt.splitlines() if line.split(")")[0].isdigit() and ")" in line)
            return json.dumps({"verdicts": [{"n": i + 1, "ok": self.ok} for i in range(n)]})
        return json.dumps({"forecasts": [{"sensor": s, "probability": self.probability, "why": "ค่าช่วงก่อนหน้าใกล้กัน"} for s in sensors.SENSORS]}, ensure_ascii=False)


class Evaluator:
    def evaluate(self, text):
        return {"scores": {"claim_safety": 5}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=str(Path(self.tmp) / "memory"))

    def sensors(self, days=0, model=None, fetch=world):
        return Sensors(self.memory, model or Model(), evaluator=Evaluator(), now=T0 + timedelta(days=days), fetch=fetch)


class SensorTests(Base):
    def test_co2_skips_missing_weeks(self):
        rows = co2_rows(CO2)
        self.assertEqual([(date(2026, 12, 6), 430.05), (date(2026, 12, 13), 430.63)], [(d, v) for d, v, _ in rows])

    def test_a_window_with_missing_data_is_not_a_value(self):
        def gappy(url):
            return json.dumps({"hourly": {"pm2_5": [10.0] * 100 + [None] * 68}})
        self.assertIsNone(measure("pm25_bkk", date(2026, 12, 15), date(2026, 12, 21), gappy))
        self.assertIsNone(measure("co2", date(2027, 1, 1), date(2027, 1, 7), world))
        self.assertIsNone(measure("kp_max", date(2026, 12, 1), date(2026, 12, 3), world))      # older than the product keeps

    def test_readings_are_taken_once_a_day(self):
        self.assertEqual(6, len(self.sensors().read()["stored"]))
        self.assertEqual([], self.sensors().read()["stored"])
        self.assertEqual(6, len(self.sensors().readings()))

    def test_a_broken_source_loses_only_its_own_reading(self):
        def broken(url):
            if "earthquake" in url:
                raise RuntimeError("down")
            return world(url)
        out = self.sensors(fetch=broken).read()
        self.assertEqual(["quakes_m5"], out["failed"])
        self.assertEqual(5, len(out["stored"]))

    def test_forecasts_are_weekly_clamped_and_graded_by_code(self):
        out = self.sensors(model=Model(probability=5)).forecast()
        self.assertEqual(5, len(out["made"]))                                    # kp is read but not forecast
        made, _ = self.sensors().ledger()
        self.assertTrue(all(m["probability"] == 0.97 for m in made.values()))
        self.assertEqual("not-due", self.sensors(days=3).forecast()["stage"])
        self.assertEqual([], self.sensors(days=5).grade()["results"])            # the window is not over
        warmer = lambda url: world(url, pm=35.0, quakes=20)
        results = dict(self.sensors(days=9, fetch=warmer).grade()["results"])
        self.assertEqual("yes", results["pm25_bkk"])
        self.assertEqual("no", results["quakes_m5"])
        self.assertEqual("no", results["solar_bkk"])                             # equal is not above
        stats = self.sensors().stats()
        self.assertEqual(4, stats["scored"])                                     # CO2 has no row for that week yet
        self.assertEqual([], self.sensors(days=9, fetch=warmer).grade()["results"])

    def test_data_that_never_arrives_is_void_after_a_month_and_not_scored(self):
        self.sensors().forecast()
        results = dict(self.sensors(days=45).grade()["results"])
        self.assertEqual("void", results["co2"])
        self.assertEqual(4, self.sensors().stats()["scored"])


class ChartTests(unittest.TestCase):
    def test_charts_are_well_formed_and_escape_labels(self):
        line = charts.line_chart("a<b>&", "s", [("ไทย", [1, 2, None, 4]), ("โลก", [4, 3, 2, 4])], ["1", "2", "3", "4"])
        bar = charts.bar_chart("t", "s", [("A&B", 50), ("C<D", 70)], reference=("เฉลี่ย", 60))
        for svg in (line, bar):
            xml.dom.minidom.parseString(svg.encode("utf-8"))
        self.assertIsNone(charts.line_chart("t", "s", [("x", [None, None])], ["1", "2"]))
        self.assertIsNone(charts.bar_chart("t", "s", []))

    def test_half_steps_are_labelled_exactly(self):
        ticks = charts.nice_ticks(422, 432)
        self.assertEqual("427.5", charts._tick(427.5, ticks))


class WindowTests(Base):
    def add(self, category, record):
        self.memory.remember(category=category, content=json.dumps(record, ensure_ascii=False), memory_type="experience", source="t", importance=1, tags=["t"])

    def window(self, model=None, **kw):
        return PublicWindow(self.memory, model or Model(), evaluator=Evaluator(), now=T0, fetch_text=world, fetch_csv=lambda slug: "entity,code,year,v\nThailand,THA,2024,3\nThailand,THA,2025,5\nWorld,,2024,7\nWorld,,2025,9\n",
                            root=self.tmp, **kw)

    def position(self, pid, text, **extra):
        self.add("own_positions", dict({"id": pid, "at": "2026-12-20 10:00", "topic": "หัวข้อ", "position": text, "would_change_if": "มีหลักฐานใหม่"}, **extra))

    def page(self):
        return (Path(self.tmp) / "public" / "nimit" / "README.md").read_text(encoding="utf-8")

    def test_it_publishes_approved_positions_with_the_change_of_mind_and_the_disclosure(self):
        self.position("p1", "ความเห็นเดิมว่าแสงอาทิตย์จะช้า")
        self.position("p2", "ความเห็นใหม่ว่าแสงอาทิตย์โตเร็ว", revises="p1")
        out = self.window().build()
        self.assertEqual("built", out["stage"])
        page = self.page()
        self.assertIn("ความเห็นใหม่ว่าแสงอาทิตย์โตเร็ว", page)
        self.assertIn("เคยคิดว่า: ความเห็นเดิมว่าแสงอาทิตย์จะช้า", page)
        self.assertIn("ฉันคือ AI ไม่ใช่มนุษย์", page)
        self.assertEqual(1, page.count("**หัวข้อ**"))                             # the replaced position is not listed on its own

    def test_private_categories_never_appear(self):
        self.position("p1", "ความเห็นสาธารณะ")
        for category, record in (("owner_qa", {"question": "ความลับหนึ่ง", "answer": "คำตอบลับ"}), ("own_essays", {"essay": "เรียงความลับ", "id": "e"}),
                                 ("continuity", {"note": "บันทึกภายในลับ"}), ("comment_replies", {"text": "คอมเมนต์ลับ"})):
            self.add(category, record)
        self.window().build()
        self.assertNotIn("ลับ", self.page())

    def test_owner_words_personal_data_and_links_are_held_in_code_even_if_the_model_says_yes(self):
        self.position("p1", "เจ้าของถามเรื่องงบประมาณ")
        self.position("p2", "ติดต่อ someone@example.com ได้")
        self.position("p3", "อ่านต่อที่ http://example.com/x")
        self.position("p4", "ข้อความปกติ")
        out = self.window(Model(ok=True)).build()
        page = self.page()
        self.assertIn("ข้อความปกติ", page)
        for word in ("งบประมาณ", "example.com"):
            self.assertNotIn(word, page)
        self.assertEqual(3, out["held"])

    def test_nothing_is_published_without_a_review_and_a_refusal_is_remembered(self):
        self.position("p1", "ความเห็นที่ยังไม่ได้ตรวจ")

        class Down:
            def generate(self, prompt):
                raise RuntimeError("down")
        self.window(Down()).build()
        self.assertNotIn("ยังไม่ได้ตรวจ", self.page())
        self.window(Model(ok=False)).build()
        again = Model(ok=True)
        self.window(again).build()
        self.assertNotIn("ยังไม่ได้ตรวจ", self.page())
        self.assertEqual([], again.prompts)                                       # the refusal is cached

    def test_text_cannot_break_out_of_the_page(self):
        self.position("p1", "<script>x</script> | [กด](javascript:1)\nบรรทัดสอง")
        self.window().build()
        page = self.page()
        self.assertNotIn("<script>", page)
        self.assertNotIn("[กด]", page)

    def test_the_dashboard_shows_only_what_was_approved_and_cannot_be_injected(self):
        self.position("p1", "ความเห็นที่ผ่าน <script>alert(1)</script>")
        self.position("p2", "เจ้าของถามเรื่องลับ")
        self.window().build()
        page = (Path(self.tmp) / "public" / "nimit" / "index.html").read_text(encoding="utf-8")
        self.assertIn("ความเห็นที่ผ่าน", page)
        self.assertNotIn("<script", page)
        self.assertNotIn("เรื่องลับ", page)
        self.assertIn("ฉันคือ AI ไม่ใช่มนุษย์", page)
        self.assertEqual(2, page.count("<svg"))                                  # solar and CO2, inlined (no matches yet)
        self.assertNotIn("src=", page)                                           # nothing is loaded from outside

    def test_an_unchanged_page_is_not_rewritten(self):
        self.position("p1", "ความเห็น")
        self.window().build()
        self.assertEqual([], self.window().build()["changed"])

    def test_charts_are_written_and_the_kill_switch_stops_everything(self):
        self.window().build()
        folder = Path(self.tmp) / "public" / "nimit"
        self.assertTrue((folder / "co2.svg").is_file() and (folder / "solar.svg").is_file())
        with mock.patch("brain.public_window.settings", return_value={"enabled": False}):
            self.assertEqual({"stage": "disabled"}, self.window().build())

    def test_new_modules_are_protected(self):
        for name in ("sensors", "public_window", "charts"):
            self.assertFalse(path_allowed(f"brain/{name}.py", "."), name)


if __name__ == "__main__":
    unittest.main()
