import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from brain import approvals, calibration, inbox, seals
from brain.dashboard import collect, render
from brain.interests import Interests
from brain.memory import MemoryEngine
from brain.predictions import Predictions
from brain.social import SocialContentGenerator

NOW = datetime(2026, 12, 19, 6, 0, tzinfo=timezone.utc)


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=str(Path(self.tmp) / "m"))


class SealTests(Tmp):
    def record(self, **kw):
        r = {"type": "made", "id": "p1", "claim": "ราคาจะขึ้นภายในสัปดาห์หน้า", "probability": 0.7, "made_on": "2026-12-19", "due_on": "2026-12-26"}
        r.update(kw)
        r["seal"] = seals.digest(r)
        return r

    def test_digest_is_stable_and_changes_when_anything_changes(self):
        a = self.record()
        self.assertEqual(a["seal"], seals.digest(a))
        self.assertTrue(seals.verify(a))
        self.assertNotEqual(a["seal"], seals.digest(dict(a, probability=0.71)))
        self.assertFalse(seals.verify(dict(a, claim="เปลี่ยนคำทำนายทีหลัง")))

    def test_sync_appends_the_hash_only_then_a_reveal_and_never_twice(self):
        root = Path(self.tmp) / "repo"
        rec = self.record()
        made = {"p1": rec}
        s = seals.Seals(root)
        self.assertEqual((1, 0), s.sync(made, {}))
        text = (root / "content/seals/2026-12.jsonl").read_text(encoding="utf-8")
        self.assertIn(rec["seal"], text)
        self.assertNotIn("ราคาจะขึ้น", text)                       # the claim stays private until it is judged
        self.assertEqual((0, 0), s.sync(made, {}))
        resolved = {"p1": {"outcome": "yes", "resolved_on": "2026-12-26"}}
        self.assertEqual((0, 1), s.sync(made, resolved))
        self.assertEqual((0, 0), s.sync(made, resolved))
        rows = [json.loads(l) for l in (root / "content/seals/2026-12.jsonl").read_text(encoding="utf-8").splitlines()]
        reveal = [r for r in rows if "reveal" in r][0]
        import hashlib
        self.assertEqual(rec["seal"], hashlib.sha256(reveal["reveal"].encode("utf-8")).hexdigest())   # anyone can check this

    def test_a_tampered_record_is_never_revealed(self):
        rec = self.record()
        rec["claim"] = "แก้ทีหลัง"
        root = Path(self.tmp) / "repo"
        s = seals.Seals(root)
        s.sync({"p1": rec}, {})
        self.assertEqual((0, 0), s.sync({"p1": rec}, {"p1": {"outcome": "yes", "resolved_on": "2026-12-26"}}))

    def test_new_forecasts_carry_a_seal_and_it_shows_in_the_told_result(self):
        p = Predictions(self.memory, None, now=NOW)
        rec = p._accept({"item": 1, "claim": "ราคาน้ำมันจะขึ้นภายในสัปดาห์หน้าแน่นอน", "deadline_days": 7, "probability": 0.7, "why": "x"},
                        [{"link": "https://e.org/1", "title": "t", "source": "s"}], set())
        self.assertTrue(seals.verify(rec))
        self.memory.remember(category="predictions", content=json.dumps(rec, ensure_ascii=False), memory_type="forecast", source="t", importance=3)
        self.memory.remember(category="predictions", content=json.dumps({"type": "resolved", "id": rec["id"], "outcome": "yes", "evidence": "e",
                                                                         "evidence_link": "", "resolved_on": "2026-12-26"}), memory_type="forecast", source="t", importance=3)
        text = Predictions(self.memory, None).untold()[0][1]
        self.assertIn(rec["seal"][:12], text)


class CalibrationTests(unittest.TestCase):
    def test_no_change_until_there_is_enough_evidence(self):
        self.assertEqual(1.0, calibration.factor([(0.7, 1.0)] * (calibration.MIN_SCORED - 1)))

    def test_under_confident_forecasts_are_stretched(self):
        pairs = [(0.6, 1.0)] * 18 + [(0.6, 0.0)] * 2          # said 60%, happened 90%
        k = calibration.factor(pairs)
        self.assertGreater(k, 1.0)
        self.assertGreater(calibration.adjust(0.6, k), 0.6)

    def test_over_confident_forecasts_are_shrunk_toward_half(self):
        pairs = [(0.9, 1.0)] * 11 + [(0.9, 0.0)] * 9          # said 90%, happened 55%
        k = calibration.factor(pairs)
        self.assertLess(k, 1.0)
        self.assertLess(calibration.adjust(0.9, k), 0.9)
        self.assertGreater(calibration.adjust(0.9, k), 0.5)

    def test_the_factor_and_the_result_are_bounded(self):
        self.assertLessEqual(calibration.factor([(0.55, 1.0)] * 30), calibration.K_HIGH)
        self.assertEqual(0.95, calibration.adjust(0.95, 1.5))
        self.assertEqual(0.05, calibration.adjust(0.05, 1.5))

    def test_the_raw_probability_is_kept_next_to_the_adjusted_one(self):
        memory = MemoryEngine(root=tempfile.mkdtemp())
        p = Predictions(memory, None, now=NOW)
        p._k = 1.4
        rec = p._accept({"item": 1, "claim": "เรื่องนี้จะเกิดขึ้นภายในสัปดาห์หน้า", "deadline_days": 7, "probability": 0.6, "why": ""},
                        [{"link": "https://e.org/1", "title": "t", "source": "s"}], set())
        self.assertEqual(0.6, rec["raw_probability"])
        self.assertEqual(0.64, rec["probability"])
        self.assertEqual(1.4, rec["calibration_k"])


class ThaiOnlyTests(Tmp):
    def test_posts_are_always_thai(self):
        gen = SocialContentGenerator(self.memory, provider=None) if "provider" in SocialContentGenerator.__init__.__code__.co_varnames else None
        if gen is None:
            self.skipTest("constructor differs")
        for n in range(12):
            self.memory.remember("social_language_log", f"platform=facebook; language=th; n={n}", memory_type="action", source="t")
            self.assertEqual("th", gen._next_language())


class ApprovalTests(unittest.TestCase):
    def info(self, **kw):
        base = {"state": "OPEN", "headRefName": "nimit/proposal-abc", "isCrossRepository": False,
                "files": [{"path": "brain/predictions.py"}, {"path": "tests/test_predictions.py"}]}
        base.update(kw)
        return base

    def test_only_exact_titles_parse(self):
        self.assertEqual(("approve", 12), approvals.parse("approve pr 12"))
        self.assertEqual(("decline", 3), approvals.parse(" Decline PR 3 "))
        for bad in ("approve pr 12; rm -rf /", "approve pr -1", "approve 12", "please approve pr 12", "approve pr 1234567", ""):
            self.assertIsNone(approvals.parse(bad), bad)

    def test_a_clean_nimit_proposal_passes(self):
        self.assertTrue(approvals.check(self.info(), ".")[0])

    def test_everything_else_is_refused_with_a_reason(self):
        for info in (self.info(state="MERGED"), self.info(headRefName="feature/x"), self.info(isCrossRepository=True), self.info(files=[]),
                     self.info(files=[{"path": "brain/evaluator.py"}]), self.info(files=[{"path": ".github/workflows/x.yml"}]),
                     self.info(files=[{"path": "main.py"}]), self.info(files=[{"path": "brain/approvals.py"}]), self.info(files=[{"path": "brain/memory.py"}]), self.info(files=[{"path": "core/persona.json"}]),
                     self.info(files=[{"path": "brain/predictions.py"}, {"path": "brain/social.py"}]), self.info(files=[{"path": "../x.py"}])):
            ok, reason = approvals.check(info, ".")
            self.assertFalse(ok, info["files"])
            self.assertTrue(reason)

    def test_the_button_links_are_prefilled_issues_with_only_the_fixed_title(self):
        link = approvals.issue_link("o/r", "approve", 12)
        self.assertTrue(link.startswith("https://github.com/o/r/issues/new?title=approve+pr+12&body="))

    def test_the_workflow_only_trusts_the_owner_and_never_interpolates_the_title(self):
        text = (Path(__file__).resolve().parents[1] / ".github/workflows/nimit-approvals.yml").read_text(encoding="utf-8")
        self.assertIn("github.event.issue.user.login == github.repository_owner", text)
        for line in text.splitlines():
            if line.lstrip().startswith(("run:", "gh ", "python ", "git ")):
                self.assertNotIn("${{ github.event.issue.title }}", line)
        self.assertNotIn("issue.body", text)


class InboxTests(Tmp):
    def runs(self, **kw):
        row = {"workflowName": "AION - render daily clip", "conclusion": "failure", "createdAt": (NOW - timedelta(hours=3)).isoformat()}
        row.update(kw)
        return [row]

    def test_failures_in_the_last_day_are_warnings_but_old_ones_are_not(self):
        box = inbox.build(self.memory, runs=self.runs() + self.runs(createdAt=(NOW - timedelta(days=3)).isoformat()), now=NOW)
        self.assertEqual(1, len(box["warn"]))
        self.assertIn("render daily clip", box["warn"][0])

    def test_no_clip_for_days_is_a_warning(self):
        box = inbox.build(self.memory, clips={"last_published": "2026-12-10", "days_since": 9, "ready": 2}, now=NOW)
        self.assertIn("9 วัน", box["warn"][0])

    def test_proposals_become_decisions_with_buttons_and_other_prs_do_not(self):
        prs = [{"number": 7, "url": "https://x/7", "headRefName": "nimit/proposal-a", "title": "ปรับ"}, {"number": 8, "url": "u", "headRefName": "dependabot/x", "title": "t"}]
        box = inbox.build(self.memory, prs=prs, repo="o/r", now=NOW)
        self.assertEqual([7], [d["number"] for d in box["decide"]])
        self.assertIn("approve+pr+7", box["decide"][0]["approve"])

    def test_clip_state_reads_the_folders(self):
        base = Path(self.tmp) / "claude_clips"
        (base / "published").mkdir(parents=True)
        (base / "ready").mkdir()
        (base / "published" / "a.json").write_text(json.dumps({"published_on": "2026-12-18"}), encoding="utf-8")
        (base / "ready" / "b.mp4").write_bytes(b"x")
        self.assertEqual({"last_published": "2026-12-18", "days_since": 1, "ready": 1, "dates": ["2026-12-18"]}, inbox.clip_state(base, NOW))

    def test_the_dashboard_shows_the_inbox_and_escapes_everything(self):
        prs = [{"number": 7, "url": "https://x/7", "headRefName": "nimit/proposal-a", "title": "<script>alert(1)</script>"}]
        page = render(collect(self.memory, now=NOW, runs=self.runs(), clips={"last_published": None, "days_since": None, "ready": 0}, repo="o/r", open_prs=prs))
        self.assertIn("กล่องข้อความถึงคุณ", page)
        self.assertIn("approve+pr+7", page)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("ล้ม 1 ครั้ง", page)


class InterestVarietyTests(Tmp):
    def test_three_days_on_one_topic_forces_a_change(self):
        for d in range(3):
            self.memory.remember(category="interests", content=json.dumps({"date": f"2026-12-1{d}", "topic": "ปลาหมึก", "why": "w", "title": "t", "url": "", "learned": "l", "surprising": "", "question": "q"}, ensure_ascii=False),
                                 memory_type="experience", source="t", importance=3)
        interests = Interests(self.memory, None)
        self.assertEqual("ปลาหมึก", interests.stuck_topic())
        self.assertIn("ห้ามเลือกเรื่อง “ปลาหมึก”", interests._choose_prompt(["a", "b"]))

    def test_two_days_is_not_stuck(self):
        for d in range(2):
            self.memory.remember(category="interests", content=json.dumps({"date": f"2026-12-1{d}", "topic": "ปลาหมึก", "why": "w", "title": "t", "url": "", "learned": "l", "surprising": "", "question": "q"}, ensure_ascii=False),
                                 memory_type="experience", source="t", importance=3)
        self.assertIsNone(Interests(self.memory, None).stuck_topic())


if __name__ == "__main__":
    unittest.main()
