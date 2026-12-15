import json
import shutil
import tempfile
import unittest
from pathlib import Path

from brain.code_proposals import (ALLOWED_MODULES, MAX_EDITS, CodeProposals, ProposalError, apply_edits, check_edits,
                                  path_allowed)
from brain.memory import MemoryEngine

MODULE = "brain/watch.py"
SOURCE = "WATCH_MIN_OUTLETS = 3\nWATCH_MIN_REGIONS = 2\n\n\ndef helper():\n    return 1\n"


class Provider:
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def generate(self, prompt):
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "brain").mkdir()
        (self.root / "tests").mkdir()
        (self.root / MODULE).write_text(SOURCE, encoding="utf-8")
        (self.root / "brain/evaluator.py").write_text("x = 1\n", encoding="utf-8")
        self.memory = MemoryEngine(root=str(self.root / "memory"))

    def edit(self, old="WATCH_MIN_OUTLETS = 3", new="WATCH_MIN_OUTLETS = 4", path=MODULE):
        return {"path": path, "old": old, "new": new}


class CheckEditsTests(Base):
    def test_a_valid_edit_is_returned_not_written(self):
        result = check_edits([self.edit()], self.root)
        self.assertIn("WATCH_MIN_OUTLETS = 4", dict(result)[MODULE])
        self.assertIn("= 3", (self.root / MODULE).read_text(encoding="utf-8"))

    def test_the_safety_files_and_everything_else_are_off_limits(self):
        for path in ("brain/evaluator.py", "brain/social.py", "brain/identity_disclosure.py", "brain/publishing_mode.py",
                     "brain/code_proposals.py", "main.py", "core/persona.json", ".github/workflows/x.yml",
                     "../outside.py", "/etc/passwd", "brain\\evil.py", "providers/gemini.py", "tools/youtube.py"):
            self.assertFalse(path_allowed(path, self.root), path)
        for path in ALLOWED_MODULES:
            self.assertTrue(path_allowed(path, self.root))

    def test_a_new_module_and_a_test_file_are_allowed_but_an_existing_unlisted_one_is_not(self):
        self.assertTrue(path_allowed("brain/new_helper.py", self.root))
        self.assertTrue(path_allowed("tests/test_watch.py", self.root))
        self.assertFalse(path_allowed("brain/evaluator.py", self.root))   # exists, not listed

    def test_old_text_must_occur_exactly_once(self):
        with self.assertRaises(ProposalError):
            check_edits([self.edit(old="return 2")], self.root)
        (self.root / MODULE).write_text("a = 1\na = 1\n", encoding="utf-8")
        with self.assertRaises(ProposalError):
            check_edits([self.edit(old="a = 1", new="a = 2")], self.root)

    def test_broken_python_is_refused(self):
        with self.assertRaises(ProposalError):
            check_edits([self.edit(new="WATCH_MIN_OUTLETS = (")], self.root)

    def test_too_many_edits_or_lines_is_refused(self):
        with self.assertRaises(ProposalError):
            check_edits([self.edit()] * (MAX_EDITS + 1), self.root)
        with self.assertRaises(ProposalError):
            check_edits([self.edit(new="\n".join(f"x{i} = {i}" for i in range(300)))], self.root)

    def test_no_op_and_empty_are_refused(self):
        with self.assertRaises(ProposalError):
            check_edits([self.edit(new="WATCH_MIN_OUTLETS = 3")], self.root)
        with self.assertRaises(ProposalError):
            check_edits([], self.root)

    def test_creating_a_new_test_file_works_and_an_existing_one_needs_old_text(self):
        new = {"path": "tests/test_brand_new.py", "old": "", "new": "import unittest\n"}
        self.assertEqual([("tests/test_brand_new.py", "import unittest\n")], check_edits([new], self.root))
        (self.root / "tests/test_watch.py").write_text("x = 1\n", encoding="utf-8")
        with self.assertRaises(ProposalError):
            check_edits([{"path": "tests/test_watch.py", "old": "", "new": "y = 2\n"}], self.root)

    def test_apply_writes_with_lf_endings(self):
        apply_edits([self.edit()], self.root)
        data = (self.root / MODULE).read_bytes()
        self.assertIn(b"WATCH_MIN_OUTLETS = 4", data)
        self.assertNotIn(b"\r\n", data)


class ProposeTests(Base):
    def note(self, text="Watch signals fire too often on three outlets; raise the outlet threshold."):
        self.memory.remember(category="self_improvement", memory_type="lesson", source="x", importance=3, content=text)

    PICK = json.dumps({"module": MODULE})

    def good(self):
        return json.dumps({"summary": "raise outlet threshold", "why": "fewer false alarms",
                           "edits": [{"path": MODULE, "old": "WATCH_MIN_OUTLETS = 3", "new": "WATCH_MIN_OUTLETS = 4"}]})

    def test_no_problem_no_call(self):
        provider = Provider()
        self.assertEqual("no-open-problem", CodeProposals(self.memory, provider, self.root).propose()["stage"])
        self.assertEqual([], provider.prompts)

    def test_a_proposal_is_returned_and_the_problem_is_not_proposed_twice(self):
        self.note()
        provider = Provider(self.PICK, self.good())
        report = CodeProposals(self.memory, provider, self.root).propose()
        self.assertEqual("proposed", report["stage"])
        self.assertEqual(MODULE, report["proposal"]["module"])
        self.assertIn("FILE brain/watch.py", provider.prompts[1])
        self.assertIn("= 3", (self.root / MODULE).read_text(encoding="utf-8"))   # nothing applied here
        self.assertEqual("no-open-problem", CodeProposals(self.memory, Provider(), self.root).propose()["stage"])

    def test_a_module_outside_the_list_is_not_a_code_problem(self):
        self.note()
        provider = Provider(json.dumps({"module": "brain/evaluator.py"}))
        self.assertEqual("not-a-code-problem", CodeProposals(self.memory, provider, self.root).propose()["stage"])
        self.assertEqual(1, len(provider.prompts))

    def test_an_edit_outside_the_rules_is_rejected_and_remembered(self):
        self.note()
        bad = json.dumps({"summary": "x", "edits": [{"path": "brain/evaluator.py", "old": "x = 1", "new": "x = 2"}]})
        report = CodeProposals(self.memory, Provider(self.PICK, bad), self.root).propose()
        self.assertEqual("rejected", report["stage"])
        self.assertEqual("no-open-problem", CodeProposals(self.memory, Provider(), self.root).propose()["stage"])

    def test_an_empty_answer_or_failure(self):
        self.note()
        self.assertEqual("no-safe-change", CodeProposals(self.memory, Provider(self.PICK, '{"edits": []}'), self.root).propose()["stage"])
        self.note("another problem about thresholds in watch")
        self.assertEqual("draft-failed", CodeProposals(self.memory, Provider(RuntimeError("quota")), self.root).propose()["stage"])
        self.assertEqual("draft-failed", CodeProposals(self.memory, Provider(self.PICK, "not json"), self.root).propose()["stage"])


if __name__ == "__main__":
    unittest.main()
