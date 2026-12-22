import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from brain import energy_lab
from brain.dashboard import collect, render
from brain.energy_lab import AGENDA, EnergyLab, SERIES, facts, parse_series
from brain.memory import MemoryEngine

T0 = datetime(2026, 12, 22, 3, 0, tzinfo=timezone.utc)


def csv_text(rows, col="solar_share_of_electricity__pct"):
    head = f"entity,code,year,{col},{col}__original_year\n"
    return head + "".join(f"{e},XXX,{y},{v},{y - 1}\n" for e, y, v in rows)


ROWS = [("Thailand", 2020, 2.9), ("Thailand", 2025, 5.3), ("World", 2020, 3.2), ("World", 2025, 8.7), ("Vietnam", 2025, 7.4), ("Vietnam", 2020, 6.0),
        ("China", 2025, 14.0), ("China", 2020, 3.0), ("Atlantis", 2025, 99.0)]
CSV = csv_text(ROWS)
FACT = "โลก: ส่วนแบ่งไฟฟ้าจากแสงอาทิตย์ 8.7% (2025) เทียบ 3.2% ในปี 2020 เปลี่ยน +5.5"
GOOD = {"finding": "ฉันเห็นว่าแสงอาทิตย์ของโลกโตเร็วมาก ส่วนแบ่งไฟฟ้าจากแสงอาทิตย์ของโลกอยู่ที่ 8.7% ในปี 2025 เทียบกับ 3.2% ในปี 2020 ขณะที่ไทยยังอยู่ที่ 5.3% ซึ่งต่ำกว่าเฉลี่ยโลก "
                  "สิ่งที่ขัดกับความเข้าใจทั่วไปคือประเทศร้อนอย่างไทยกลับตามหลัง ข้อสรุปของฉันคือต้นทุนแผงไม่ใช่คอขวดอย่างเดียว",
        "thai_angle": "สำหรับไทย ช่องว่างกับค่าเฉลี่ยโลกยังเปิดอยู่ แปลว่ายังมีที่ให้โตอีกมากถ้านโยบายและโครงข่ายพร้อม",
        "could_be_wrong": "อาจผิดได้ถ้าข้อมูลปีล่าสุดถูกปรับแก้ หรือถ้าไทยเร่งติดตั้งแบบก้าวกระโดดในปีหน้า",
        "signposts": ["ส่วนแบ่งไฟฟ้าจากแสงอาทิตย์ของไทยเทียบค่าเฉลี่ยโลก (ทิศทางช่องว่างแคบลง)"], "next_question": "อะไรทำให้เวียดนามโตเร็วกว่า", "quotes": [FACT]}


def GOOD_FOR_ANY_SERIES(prompt):
    """GOOD, but quoting the Thailand line that is actually in this prompt (every series gets its own label)."""
    line = next(l for l in prompt.splitlines() if l.startswith("ไทย:"))
    return dict(GOOD, quotes=[line])


class Scripted:
    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def generate(self, prompt):
        self.prompts.append(prompt)
        out = self.answers.pop(0) if self.answers else "{}"
        if callable(out):
            out = out(prompt)
        if isinstance(out, Exception):
            raise out
        return out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)


class Evaluator:
    def __init__(self, score=5):
        self.score = score

    def evaluate(self, text):
        return {"scores": {"claim_safety": self.score}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)

    def lab(self, provider=None, days=0, score=5, csv=CSV, search=None):
        fetched = []
        self.fetched = fetched

        def fetch(slug):
            fetched.append(slug)
            if csv is None:
                raise RuntimeError("net")
            return csv
        return EnergyLab(self.memory, provider, evaluator=Evaluator(score), now=T0 + timedelta(days=days), fetch=fetch, search=search or (lambda q, w=None: []))


class DataTests(Base):
    def test_parse_keeps_only_the_countries_we_compare_and_skips_the_original_year_column(self):
        d = parse_series(CSV)
        self.assertNotIn("Atlantis", d)
        self.assertEqual({2020: 2.9, 2025: 5.3}, d["Thailand"])

    def test_facts_are_computed_rank_change_world_and_the_straight_line_is_labelled(self):
        lines = facts("solar_share", parse_series(CSV))
        th = next(l for l in lines if l.startswith("ไทย"))
        for needle in ("5.3% (2025)", "2.9% ในปี 2020", "+2.4", "อันดับ 4 จาก 3"[:5]):
            self.assertIn(needle, th)
        self.assertIn("จาก 3 ประเทศที่เทียบ", th)           # Thailand, Vietnam, China (World is not ranked)
        self.assertIn("อันดับ 3", th)
        self.assertTrue(any("เลขคณิตง่าย ๆ ไม่ใช่คำทำนาย" in l for l in lines))
        self.assertTrue(any(l.startswith("โลก") and "8.7%" in l for l in lines))

    def test_absurd_extrapolations_are_left_out(self):
        slow = parse_series(csv_text([("Thailand", 2020, 2.0), ("Thailand", 2025, 2.3)]))
        self.assertFalse(any("ไม่ใช่คำทำนาย" in l for l in facts("solar_share", slow)))      # 0.06 pts/yr -> year > 2100

    def test_every_agenda_item_uses_known_series(self):
        for key, (_q, series, _phrases, _wiki) in AGENDA.items():
            self.assertTrue(all(s in SERIES for s in series), key)


class RunTests(Base):
    def test_an_entry_is_written_with_verified_numbers_and_quotes(self):
        provider = Scripted(GOOD)
        out = self.lab(provider).run_once()
        self.assertEqual({"stage": "written", "agenda": "solar"}, out)
        e = EnergyLab(self.memory).entries()[0]
        self.assertEqual([FACT], e["quotes"])
        self.assertTrue(e["facts"])
        for needle in ("ห้ามอ้างตัวเลขจากความจำของคุณ", "ไม่ใช่คำทำนาย", "ห้ามแนะนำการลงทุน", FACT):
            self.assertIn(needle, provider.prompts[0])

    def test_a_number_from_the_models_own_memory_is_rejected(self):
        out = self.lab(Scripted(dict(GOOD, finding=GOOD["finding"] + " และทั่วโลกติดตั้งเพิ่ม 450 กิกะวัตต์ในปีเดียว"))).run_once()
        self.assertEqual("held", out["stage"])
        self.assertIn("450", out["reason"])
        self.assertEqual([], EnergyLab(self.memory).entries())

    def test_no_verifiable_quote_investment_advice_or_feelings_are_rejected(self):
        self.assertEqual("held", self.lab(Scripted(dict(GOOD, quotes=["ข้อความที่แต่งขึ้นเองไม่มีในหลักฐาน"]))).run_once()["stage"])
        self.assertEqual("held", self.lab(Scripted(dict(GOOD, thai_angle=GOOD["thai_angle"] + " ควรซื้อหุ้นโซลาร์"))).run_once()["stage"])
        self.assertEqual("held", self.lab(Scripted(GOOD), score=2).run_once()["stage"])

    def test_overconfident_claims_about_the_future_are_rejected(self):
        out = self.lab(Scripted(dict(GOOD, finding=GOOD["finding"] + " และเทคโนโลยีนี้จะเปลี่ยนเกมพลังงานได้อย่างแน่นอน"))).run_once()
        self.assertEqual("held", out["stage"])
        self.assertIn("เกินจริง", out["reason"])

    def test_one_entry_a_day_and_the_agenda_rotates_to_the_least_recently_covered(self):
        self.lab(Scripted(GOOD)).run_once()
        self.assertEqual("already-today", self.lab(Scripted(), days=0).run_once()["stage"])
        self.assertEqual("wind", self.lab(days=1).next_item())
        seen = []
        for d in range(1, len(AGENDA)):
            lab = self.lab(Scripted(GOOD_FOR_ANY_SERIES), days=d)
            seen.append(lab.next_item())
            self.assertEqual("written", lab.run_once()["stage"])
        self.assertEqual(len(AGENDA), len({"solar"} | set(seen)))                         # all items covered before any repeats
        self.assertEqual("solar", self.lab(days=len(AGENDA)).next_item())

    def test_no_data_and_model_failure_store_nothing(self):
        self.assertEqual("no-data", self.lab(Scripted(GOOD), csv=None).run_once()["stage"])
        self.assertEqual("entry-failed", self.lab(Scripted(RuntimeError("down"))).run_once()["stage"])
        self.assertEqual("entry-incomplete", self.lab(Scripted(dict(GOOD, finding="สั้น"))).run_once()["stage"])
        self.assertEqual([], EnergyLab(self.memory).entries())

    def test_text_sources_are_added_for_frontier_items_and_shown_to_the_model(self):
        for d in range(0, 4):                   # reach the "storage" item (5th) by writing the earlier ones
            self.assertEqual("written", self.lab(Scripted(GOOD_FOR_ANY_SERIES), days=d).run_once()["stage"])
        found = [{"source": "arXiv", "title": "Grid storage study", "text": "Batteries cut curtailment 12 percent in the tested grid.", "url": "https://arxiv.org/abs/9"}]
        provider = Scripted(dict(GOOD, quotes=["Batteries cut curtailment 12 percent"]))
        lab = self.lab(provider, days=4, search=lambda q, w=None: found)
        self.assertEqual("storage", lab.next_item())
        self.assertEqual("written", lab.run_once()["stage"])
        self.assertIn("[arXiv] Grid storage study", provider.prompts[0])
        self.assertEqual("arXiv", EnergyLab(self.memory).entries()[-1]["sources"][0]["source"])

    def test_numbers_in_earlier_summaries_are_masked_so_they_cannot_be_copied(self):
        self.lab(Scripted(GOOD)).run_once()
        provider = Scripted(GOOD_FOR_ANY_SERIES)
        self.lab(provider, days=1).run_once()
        context = provider.prompts[0].split("=== สิ่งที่เคยสรุปไว้ล่าสุด ===")[1].split("=== หลักฐาน ===")[0]
        self.assertNotIn("8.7", context)
        self.assertIn("…", context)

    def test_the_kill_switch(self):
        with mock.patch("brain.energy_lab.settings", return_value={"enabled": False}):
            self.assertEqual("disabled", self.lab(Scripted(GOOD)).run_once()["stage"])

    def test_the_dashboard_shows_the_entry_with_its_warnings(self):
        self.lab(Scripted(GOOD)).run_once()
        page = render(collect(self.memory, now=T0, clips={"last_published": None, "days_since": None, "ready": 0, "dates": []}))
        for needle in ("แล็บพลังงานสะอาดและโลกอนาคต", "อาจผิดได้ถ้า", "ไม่ใช่คำแนะนำการลงทุน", "อะไรทำให้เวียดนามโตเร็วกว่า"):
            self.assertIn(needle, page)


if __name__ == "__main__":
    unittest.main()
