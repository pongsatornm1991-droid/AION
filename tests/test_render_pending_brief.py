import json
import tempfile
import unittest
from pathlib import Path

from tools import render_pending_brief as tool


class RenderPendingBriefTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for folder in ("briefs", "ready", "published", "rejected"):
            (self.root / "content" / "claude_clips" / folder).mkdir(parents=True)
        (self.root / "core").mkdir()
        (self.root / "core" / "publishing_mode.json").write_text(json.dumps({"hold_first_clips": 0}), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def _folder(self, name):
        return self.root / "content" / "claude_clips" / name

    def _brief(self, clip_id):
        (self._folder("briefs") / f"{clip_id}.json").write_text(json.dumps({"id": clip_id}), encoding="utf-8")

    def _renderer(self, sources=("https://example.org/x",), calls=None):
        def render(brief_path, out_dir):
            clip_id = Path(brief_path).stem
            if calls is not None:
                calls.append(clip_id)
            (Path(out_dir) / f"{clip_id}.mp4").write_bytes(b"x" * 100)
            (Path(out_dir) / f"{clip_id}.json").write_text(json.dumps(
                {"id": clip_id, "title": "t", "caption": "c", "sources": list(sources)}), encoding="utf-8")
        return render

    def test_pending_skips_done_rejected_and_sample_briefs_oldest_first(self):
        for clip_id in ("2026-12-14-a", "2026-12-15-b", "2026-12-16-c", "2026-12-17-d", "sample-free"):
            self._brief(clip_id)
        (self._folder("published") / "2026-12-14-a.json").write_text("{}", encoding="utf-8")
        (self._folder("rejected") / "2026-12-15-b.json").write_text("{}", encoding="utf-8")
        self.assertEqual(["2026-12-16-c", "2026-12-17-d"], [p.stem for p in tool.pending_briefs(self.root)])

    def test_a_render_that_fails_the_gates_is_rejected_once_and_not_queued(self):
        self._brief("2026-12-16-a")
        calls = []
        # probe is real here and the fake mp4 is not a video -> "video could not be read"
        tool.main(self.root, renderer=self._renderer(calls=calls))
        self.assertFalse((self._folder("ready") / "2026-12-16-a.mp4").exists())
        reasons = json.loads((self._folder("rejected") / "2026-12-16-a.json").read_text("utf-8"))["reasons"]
        self.assertTrue(any("could not be read" in r for r in reasons))
        tool.main(self.root, renderer=self._renderer(calls=calls))
        self.assertEqual(["2026-12-16-a"], calls)  # never retried

    def test_a_crashing_renderer_is_retried_then_rejected_with_the_reason(self):
        self._brief("2026-12-16-a")

        def boom(brief_path, out_dir):
            raise RuntimeError("chrome missing")
        for _ in range(tool.MAX_CRASHES - 1):
            tool.main(self.root, renderer=boom, notify=lambda text: None)
            self.assertFalse((self._folder("rejected") / "2026-12-16-a.json").exists())
        tool.main(self.root, renderer=boom, notify=lambda text: None)
        reasons = json.loads((self._folder("rejected") / "2026-12-16-a.json").read_text("utf-8"))["reasons"]
        self.assertIn("chrome missing", reasons[0])

    def test_a_full_queue_renders_nothing(self):
        self._brief("2026-12-20-z")
        for n in range(tool.MAX_READY):
            (self._folder("ready") / f"2026-12-1{n}-q.mp4").write_bytes(b"x")
        calls = []
        tool.main(self.root, renderer=self._renderer(calls=calls))
        self.assertEqual([], calls)


if __name__ == "__main__":
    unittest.main()
