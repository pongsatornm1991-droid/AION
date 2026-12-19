import json
import shutil
import tempfile
import unittest

from brain.dashboard import collect, render
from brain.memory import MemoryEngine


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=self.tmp)

    def proposal(self, **extra):
        record = {"problem_id": "p1", "status": "proposed", "note": "raise <b>threshold</b>", "proposal_id": "20261215-p1",
                  "why": "fewer false alarms", "module": "brain/watch.py", "branch": "nimit/proposal-20261215-p1"}
        record.update(extra)
        self.memory.remember(category="code_proposals", memory_type="action", source="t", importance=3,
                             content=json.dumps(record), tags=[])

    def test_an_empty_memory_still_renders_every_section(self):
        page = render(collect(self.memory))
        for title in ("สมองของนิมิต", "โค้ดที่นิมิตอยากพัฒนา", "ตอนนี้นิมิตคิดอะไรอยู่", "การทำนายและคะแนน", "ความฝันของนิมิต"):
            self.assertIn(title, page)
        self.assertIn("ตอนนี้ไม่มีข้อเสนอที่รออยู่", page)

    def test_a_pending_proposal_shows_a_decision_box_with_the_pull_request_link(self):
        self.proposal()
        prs = {"nimit/proposal-20261215-p1": {"number": 7, "url": "https://github.com/o/r/pull/7"}}
        page = render(collect(self.memory, prs=prs, repo="o/r"))
        self.assertIn("https://github.com/o/r/pull/7", page)
        self.assertIn('data-act="approve" data-num="7"', page)
        self.assertIn('data-act="decline" data-num="7"', page)
        self.assertIn("fewer false alarms", page)

    def test_a_proposal_without_a_pull_request_says_so(self):
        self.proposal()
        self.assertIn("ยังไม่มี pull request", render(collect(self.memory)))

    def test_text_from_memory_is_escaped_and_the_scripts_are_only_the_static_ones(self):
        self.proposal()
        evil = "</script><img src=x onerror=alert(1)>"
        self.memory.remember(category="stances", memory_type="belief", source="t", importance=3, tags=[],
                             content=json.dumps({"claim": evil, "because": "b", "confidence": 0.5, "would_change_if": "x"}))
        page = render(collect(self.memory))
        self.assertIn("&lt;b&gt;threshold&lt;/b&gt;", page)
        self.assertNotIn("<b>threshold</b>", page)
        self.assertNotIn(evil, page)                          # neither in the cards nor inside the graph JSON
        self.assertNotIn("<img src=x", page)
        self.assertIn("\\u003c/script\\u003e", page)           # the graph data carries it escaped
        self.assertFalse("<script src" in page or "<img" in page or "<iframe" in page)   # no external loads
        self.assertEqual(page.count("<script"), page.count("</script>"))

    def test_skipped_proposals_are_counted(self):
        self.memory.remember(category="code_proposals", memory_type="action", source="t", importance=3,
                             content=json.dumps({"problem_id": "p2", "status": "not-code", "note": "n"}), tags=[])
        self.assertEqual(1, collect(self.memory)["code"]["skipped"])

    def test_stances_and_predictions_appear(self):
        self.memory.remember(category="stances", memory_type="belief", source="t", importance=3,
                             content=json.dumps({"claim": "ฉันเห็นว่าข่าวหลายภาษาช่วยได้", "because": "เห็นมุมต่าง", "confidence": 0.8, "would_change_if": "ข้อมูลใหม่"}),
                             tags=[])
        page = render(collect(self.memory))
        self.assertIn("ฉันเห็นว่าข่าวหลายภาษาช่วยได้", page)
        self.assertIn("80%", page)


if __name__ == "__main__":
    unittest.main()
