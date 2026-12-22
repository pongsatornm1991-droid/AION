import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from brain import football_lab
from brain.code_proposals import path_allowed
from brain.dashboard import collect, render
from brain.football_lab import FootballLab, METRICS, parse_summary
from brain.lab_common import BETTING, numbers_supported
from brain.memory import MemoryEngine

T0 = datetime(2026, 12, 22, 3, 0, tzinfo=timezone.utc)
TEAM, OPP = "360", "359"


def event(i, status="STATUS_FULL_TIME", home=True, gf=2, ga=1):
    return {"id": str(1000 + i), "date": f"2026-10-{10 + i:02d}T14:00Z", "competitions": [{"status": {"type": {"name": status}}, "competitors": [
        {"id": TEAM, "homeAway": "home" if home else "away", "score": {"value": gf}, "team": {"id": TEAM, "displayName": "Manchester United"}},
        {"id": OPP, "homeAway": "away" if home else "home", "score": {"value": ga}, "team": {"id": OPP, "displayName": "Arsenal"}}]}]}


def summary(poss=60.0, shots=15, sot=6, formation="4-2-3-1"):
    def stats(p, s, t):
        return [{"name": "possessionPct", "displayValue": str(p)}, {"name": "totalShots", "displayValue": str(s)}, {"name": "shotsOnTarget", "displayValue": str(t)},
                {"name": "totalPasses", "displayValue": "500"}, {"name": "accuratePasses", "displayValue": "450"}, {"name": "totalCrosses", "displayValue": "20"},
                {"name": "accurateCrosses", "displayValue": "5"}, {"name": "totalTackles", "displayValue": "14"}, {"name": "interceptions", "displayValue": "9"}]
    roster = lambda names: [{"starter": True, "athlete": {"displayName": n}, "position": {"abbreviation": "M"}} for n in names] + [{"starter": False, "athlete": {"displayName": "Bench"}}]
    return {"boxscore": {"teams": [{"team": {"id": TEAM}, "statistics": stats(poss, shots, sot)}, {"team": {"id": OPP}, "statistics": stats(100 - poss, 8, 3)}]},
            "rosters": [{"team": {"id": TEAM}, "formation": formation, "roster": roster(["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K"])},
                        {"team": {"id": OPP}, "formation": "4-3-3", "roster": roster(["x"])}],
            "keyEvents": [{"scoringPlay": True, "clock": {"displayValue": "7'"}, "team": {"id": TEAM}}, {"scoringPlay": True, "clock": {"displayValue": "45'+4'"}, "team": {"id": TEAM}},
                          {"scoringPlay": True, "clock": {"displayValue": "88'"}, "team": {"id": OPP}}, {"scoringPlay": False, "clock": {"displayValue": "50'"}, "team": {"id": OPP}}],
            "odds": [{"provider": "SECRET-BOOKMAKER", "details": "MAN UTD -150"}], "pickcenter": [{"spread": "SECRET-SPREAD"}]}


def record(i, gf, ga, poss=55.0, shots=14, sot=5, home=True, formation="4-2-3-1", against=(), xi="ABCDEFGHIJK"):
    return {"id": str(i), "date": f"2026-10-{10 + i:02d}", "kickoff": f"2026-10-{10 + i:02d}T14:00Z", "opp": "Arsenal", "home": home, "gf": gf, "ga": ga, "formation": formation,
            "opp_formation": "4-3-3", "mu": {"possession": poss, "shots": shots, "sot": sot, "passes": 400, "acc_passes": 360, "crosses": 20, "acc_crosses": 5, "tackles": 12, "interceptions": 8},
            "opp_stats": {"shots": 10}, "goals_for_min": [20] * gf, "goals_against_min": list(against) or [30] * ga, "starters": [{"name": c, "pos": "M"} for c in xi]}


class Scripted:
    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def generate(self, prompt):
        self.prompts.append(prompt)
        out = self.answers.pop(0) if self.answers else "{}"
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

    def store(self, *records):
        for r in records:
            self.memory.remember(category=football_lab.MATCHES, content=json.dumps(r), memory_type="experience", source="test", importance=2, tags=["football"])

    def lab(self, provider=None, fetch=None, score=5, days=0):
        return FootballLab(self.memory, provider, evaluator=Evaluator(score), now=T0 + timedelta(days=days), fetch=fetch)

    def six(self):
        self.store(record(1, 2, 1, poss=65), record(2, 0, 0, poss=50, home=False), record(3, 1, 2, poss=45, against=[80, 90]), record(4, 3, 0, poss=62), record(5, 1, 1, poss=52, home=False, formation="3-4-3", xi="ABCDEFGHIJZ"),
                   record(6, 2, 2, poss=58, against=[10, 77]))


class ParseTests(Base):
    def test_a_summary_becomes_a_compact_record_with_formation_stats_goal_minutes_and_starters(self):
        r = parse_summary(event(1), summary())
        self.assertEqual((2, 1, True, "4-2-3-1", "4-3-3", "Arsenal"), (r["gf"], r["ga"], r["home"], r["formation"], r["opp_formation"], r["opp"]))
        self.assertEqual((60.0, 15.0, 6.0, 450.0), (r["mu"]["possession"], r["mu"]["shots"], r["mu"]["sot"], r["mu"]["acc_passes"]))
        self.assertEqual(8.0, r["opp_stats"]["shots"])
        self.assertEqual(([7, 49], [88]), (r["goals_for_min"], r["goals_against_min"]))     # 45'+4' is minute 49; non-scoring events are ignored
        self.assertEqual(11, len(r["starters"]))

    def test_betting_odds_in_the_source_are_never_kept(self):
        text = json.dumps(parse_summary(event(1), summary()))
        for secret in ("SECRET-BOOKMAKER", "SECRET-SPREAD", "-150", "odds", "pickcenter"):
            self.assertNotIn(secret, text)

    def test_unusable_summaries_give_none(self):
        self.assertIsNone(parse_summary(event(1), {"boxscore": {"teams": []}}))
        bad = event(1)
        bad["competitions"][0]["competitors"][0]["score"] = {}
        self.assertIsNone(parse_summary(bad, summary()))


class CollectTests(Base):
    def fetcher(self, events, fail=()):
        def fn(url):
            if "schedule" in url:
                return {"events": events}
            event_id = url.split("event=")[1]
            if event_id in fail:
                raise RuntimeError("net")
            return summary()
        return fn

    def test_only_finished_new_matches_are_collected_once(self):
        events = [event(1), event(2), event(3, status="STATUS_SCHEDULED")]
        out = self.lab(fetch=self.fetcher(events)).collect()
        self.assertEqual((2, 0), (out["added"], out["failed"]))
        self.assertEqual(2, len(self.lab().matches()))
        self.assertEqual(0, self.lab(fetch=self.fetcher(events)).collect()["added"])

    def test_a_per_run_cap_and_a_failed_summary_are_retried_later(self):
        events = [event(i) for i in range(1, 10)]
        out = self.lab(fetch=self.fetcher(events, fail={"1002"})).collect()
        self.assertEqual((5, 1, 3), (out["added"], out["failed"], out["waiting"]))     # 6 tried (the failed one counts), 3 left
        self.assertNotIn("1002", {m["id"] for m in self.lab().matches()})
        out = self.lab(fetch=self.fetcher(events)).collect()
        self.assertIn("1002", {m["id"] for m in self.lab().matches()})

    def test_a_schedule_failure_is_reported(self):
        self.assertEqual("schedule-failed", self.lab(fetch=mock.Mock(side_effect=RuntimeError("net"))).collect()["stage"])


class ProfileTests(Base):
    def test_numbers_are_computed_by_code(self):
        self.six()
        p = self.lab().profile()
        self.assertEqual((6, "2-3-1", 9), (p["n"], p["wdl"], p["points"]))
        self.assertEqual(2, p["clean_sheets"])
        self.assertEqual(round((65 + 50 + 45 + 62 + 52 + 58) / 6, 1), p["metrics"]["possession"])
        self.assertEqual(round(9 / 6, 2), p["metrics"]["goals_for"])
        self.assertEqual(round(sum(m for m in (1, 0, 2, 0, 1, 2)) / 6, 2), p["metrics"]["goals_against"])
        self.assertEqual(0.5, p["metrics"]["late_conceded"])            # goals conceded at 80, 90 and 77: three in six matches
        self.assertEqual(round(100 * 30 / 84, 1), p["metrics"]["sot_pct"])
        self.assertEqual(90.0, p["metrics"]["pass_pct"])

    def test_formations_timing_possession_split_and_lineups(self):
        self.six()
        p = self.lab().profile()
        self.assertEqual([("4-2-3-1", 5), ("3-4-3", 1)], [(f["formation"], f["n"]) for f in p["formations"]])
        late = next(t for t in p["timing"] if t["band"].startswith("76"))
        self.assertEqual(3, late["conceded"])
        self.assertEqual((2, "2-0-0", 4, "0-3-1"), (p["possession_split"]["high_n"], p["possession_split"]["high_wdl"], p["possession_split"]["low_n"], p["possession_split"]["low_wdl"]))
        self.assertEqual((2, 6), (p["lineups"]["distinct_xis"], p["lineups"]["matches_with_xi"]))
        self.assertEqual(("A", 6), p["lineups"]["most_used"][0])
        self.assertEqual(0.4, p["lineups"]["avg_changes"])
        self.assertEqual((2, "0-2-0"), (p["away"]["n"], p["away"]["wdl"]))

    def test_no_data_gives_none_and_every_metric_has_a_label(self):
        self.assertIsNone(self.lab().profile())
        self.assertTrue(all(label for label, _ in METRICS.values()))


GOOD = {"analysis": "ฉันเห็นว่าทีมครองบอลเฉลี่ย 55.3% แต่ผลยังไม่สม่ำเสมอ ชนะ-เสมอ-แพ้ 2-3-1 ในหกนัดที่เก็บข้อมูลไว้ ซึ่งเป็นตัวอย่างที่เล็กมาก การตีความของฉันคือทีมคุมเกมได้ แต่เปลี่ยนโอกาสเป็นผลได้ไม่ต่อเนื่อง "
                   "และช่วงท้ายเกมยังเป็นจุดที่น่าสงสัยเพราะเสียประตูช่วงนาที 76 ขึ้นไปบ่อยกว่าช่วงอื่น ฉันจะดูต่อว่าเป็นเรื่องของระบบหรือแค่โชคในตัวอย่างที่น้อยนี้",
        "quotes": ["ชนะ-เสมอ-แพ้ 2-3-1 ได้ 9 แต้ม"], "hypothesis": {"text": "การครองบอลใน 3 นัดถัดไปจะสูงกว่าเฉลี่ยทั้งฤดูกาล", "metric": "possession", "direction": "higher"},
        "question": "ทำไมช่วงท้ายเกมถึงเสียประตูบ่อย"}


class AnalyseTests(Base):
    def test_a_grounded_analysis_is_stored_with_a_baseline_hypothesis(self):
        self.six()
        provider = Scripted(GOOD)
        out = self.lab(provider).analyse()
        self.assertEqual({"stage": "analysed", "hypothesis": True}, out)
        a = self.lab().analyses()[0]
        self.assertEqual((6, "possession", "higher", 55.3), (a["n_matches"], a["hypothesis"]["metric"], a["hypothesis"]["direction"], a["hypothesis"]["baseline"]))
        for needle in ("ฉัน", "ห้ามพูดเรื่องราคาต่อรอง", "ไม่ตำหนิหรือดูถูกนักเตะรายบุคคล", "ชนะ-เสมอ-แพ้ 2-3-1 ได้ 9 แต้ม", "possession:"):
            self.assertIn(needle, provider.prompts[0])

    def test_a_number_that_is_not_in_the_evidence_is_rejected(self):
        self.six()
        out = self.lab(Scripted(dict(GOOD, analysis=GOOD["analysis"] + " ยิงตรงกรอบ 71.4% ในทุกนัด"))).analyse()
        self.assertEqual("held", out["stage"])
        self.assertIn("71.4", out["reason"])
        self.assertEqual([], self.lab().analyses())

    def test_a_missing_or_invented_quote_is_rejected(self):
        self.six()
        for quotes in ([], ["ประโยคนี้โมเดลแต่งขึ้นเองไม่มีในข้อมูล"], None):
            self.assertEqual("held", self.lab(Scripted(dict(GOOD, quotes=quotes))).analyse()["stage"])

    def test_betting_talk_or_claims_of_feelings_are_rejected(self):
        self.six()
        self.assertEqual("held", self.lab(Scripted(dict(GOOD, analysis=GOOD["analysis"] + " ราคาต่อรองน่าสนใจ"))).analyse()["stage"])
        self.assertEqual("held", self.lab(Scripted(GOOD), score=2).analyse()["stage"])
        self.assertTrue(BETTING.search("odds") and BETTING.search("ทายผล"))

    def test_an_invalid_metric_or_direction_stores_the_analysis_without_a_hypothesis(self):
        self.six()
        out = self.lab(Scripted(dict(GOOD, hypothesis={"text": "x", "metric": "win_the_league", "direction": "higher"}))).analyse()
        self.assertEqual({"stage": "analysed", "hypothesis": False}, out)

    def test_too_few_matches_nothing_new_and_failure(self):
        self.store(record(1, 1, 0))
        self.assertEqual("too-few-matches", self.lab(Scripted(GOOD)).analyse()["stage"])
        self.six()
        self.assertEqual("analysis-failed", self.lab(Scripted(RuntimeError("down"))).analyse()["stage"])
        self.lab(Scripted(GOOD)).analyse()
        self.assertEqual("nothing-new", self.lab(Scripted(), days=1).analyse()["stage"])
        self.assertEqual("analysed", self.lab(Scripted(GOOD), days=8).analyse()["stage"])     # a week passes: look again even with no new match

    def test_the_kill_switch(self):
        with mock.patch("brain.football_lab.settings", return_value={"enabled": False}):
            self.assertEqual([{"stage": "disabled"}], self.lab(Scripted(GOOD)).run_once())


class GradingTests(Base):
    def analysed(self, direction="higher", metric="possession"):
        self.six()
        self.lab(Scripted(dict(GOOD, hypothesis={"text": "t", "metric": metric, "direction": direction}))).analyse()

    def test_graded_only_after_three_more_matches_and_by_code(self):
        self.analysed()
        self.store(record(7, 1, 0, poss=70), record(8, 1, 0, poss=68))
        self.assertEqual(0, self.lab().grade_due())
        self.store(record(9, 1, 0, poss=66))
        self.assertEqual(1, self.lab().grade_due())
        g = list(self.lab().grades().values())[0]
        self.assertEqual(("right", 68.0, 55.3), (g["status"], g["value"], g["baseline"]))
        self.assertEqual(0, self.lab().grade_due())            # once

    def test_a_wrong_direction_is_wrong(self):
        self.analysed(direction="lower")
        self.store(record(7, 1, 0, poss=70), record(8, 1, 0, poss=68), record(9, 1, 0, poss=66))
        self.lab().grade_due()
        self.assertEqual("wrong", list(self.lab().grades().values())[0]["status"])

    def test_the_hit_rate_needs_five_graded_hypotheses(self):
        self.assertEqual("not-enough", self.lab().hit_rate()["status"])
        for i in range(5):
            self.memory.remember(category=football_lab.GRADES, content=json.dumps({"analysis_id": f"a{i}", "status": "right" if i < 3 else "wrong"}), memory_type="experience", source="t", importance=1, tags=[])
        hr = self.lab().hit_rate()
        self.assertEqual(("measured", 5, 3), (hr["status"], hr["n"], hr["right"]))


class ViewTests(Base):
    def test_the_dashboard_shows_the_profile_analysis_and_hypothesis(self):
        self.six()
        self.lab(Scripted(GOOD)).analyse()
        page = render(collect(self.memory, now=T0, clips={"last_published": None, "days_since": None, "ready": 0, "dates": []}))
        for needle in ("แล็บระบบการเล่นแมนยู", "4-2-3-1", "3-4-3", GOOD["question"], "ยังรอผล", "ไม่มีราคาต่อรอง"):
            self.assertIn(needle, page)

    def test_numbers_supported(self):
        self.assertEqual([], numbers_supported("ได้ 3 ประตู จาก 12.5 นัด ในปี 2026", "สถิติ 12.5 และ 2026"))
        self.assertEqual(["71.4", "88"], numbers_supported("ครอง 71.4% และ 88 ครั้ง", "ครอง 70% และ 8 ครั้ง"))
        self.assertEqual([], numbers_supported("มี 1,234 คน", "ทั้งหมด 1234 คน"))

    def test_the_modules_are_protected(self):
        for name in ("lab_common", "football_lab", "energy_lab"):
            self.assertFalse(path_allowed(f"brain/{name}.py", "."), name)


if __name__ == "__main__":
    unittest.main()
