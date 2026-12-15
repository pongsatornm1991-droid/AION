import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from brain.claude_clips import ClaudeClipPublisher
from brain.publishing_mode import PublishingMode

GOOD_VIDEO = {"width": 1080, "height": 1920, "seconds": 75.0}


class FakeEvaluator:
    def __init__(self, claim_safety=5):
        self.claim_safety = claim_safety

    def evaluate(self, text):
        return {"scores": {"claim_safety": self.claim_safety}, "flags": []}


class ClaudeClipPublisherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "core").mkdir()
        self.ready = self.root / "content" / "claude_clips" / "ready"
        self.ready.mkdir(parents=True)
        self.calls = []

    def tearDown(self):
        self.tmp.cleanup()

    def _mode(self, hold=0, **platforms):
        enabled = {"facebook": True, "instagram": True, "youtube": True}
        enabled.update(platforms)
        (self.root / "core" / "publishing_mode.json").write_text(
            json.dumps({"platforms": enabled, "claude_clips": True, "hold_first_clips": hold}), encoding="utf-8")

    def _clip(self, clip_id="2026-12-16-a", **overrides):
        meta = {"id": clip_id, "title": "ถ้าโลกไม่มีดวงจันทร์", "caption": "ลองนึกภาพดู",
                "hashtags": ["ความรู้"], "language": "th", "sources": ["https://example.org/moon"]}
        meta.update(overrides)
        (self.ready / f"{clip_id}.json").write_text(json.dumps(meta), encoding="utf-8")
        (self.ready / f"{clip_id}.mp4").write_bytes(b"x" * 1000)
        return clip_id

    def _publisher(self, probe=GOOD_VIDEO, fail=(), safety=5, now=None):
        def uploader(platform):
            def run(video, meta, caption):
                self.calls.append(platform)
                if platform in fail:
                    raise RuntimeError(f"{platform} down")
                return {"url": f"https://{platform}.test/v"}
            return run
        self._mode()
        return ClaudeClipPublisher(
            self.root, probe=lambda path: dict(probe), evaluator=FakeEvaluator(safety),
            uploaders={p: uploader(p) for p in ("youtube", "facebook", "instagram")},
            now=now or datetime(2026, 12, 16, 18, 0, tzinfo=ZoneInfo("Asia/Bangkok")),
        )

    def test_publishes_one_clip_to_all_three_platforms_and_archives_it(self):
        clip = self._clip()
        report = self._publisher().publish_next()
        self.assertEqual("published", report["stage"])
        self.assertEqual(["youtube", "facebook", "instagram"], self.calls)
        self.assertFalse((self.ready / f"{clip}.mp4").exists())
        archived = json.loads((self.root / "content/claude_clips/published" / f"{clip}.json").read_text("utf-8"))
        self.assertEqual("2026-12-16", archived["published_on"])

    def test_the_first_clip_waits_for_the_owner_then_posts_unattended(self):
        clip = self._clip()
        publisher = self._publisher()
        self._mode(hold=1)
        publisher.mode = PublishingMode(self.root)
        held = publisher.publish_next()
        self.assertEqual("held", held["stage"])
        self.assertEqual([], self.calls)
        self.assertIn("approval", " ".join(held["held"][clip]))
        (self.ready / f"{clip}.approved").write_text("ok", encoding="utf-8")
        self.assertEqual("published", publisher.publish_next()["stage"])
        self.assertFalse((self.ready / f"{clip}.approved").exists())
        # one clip is now published, so the next one needs no approval
        self._clip("2026-12-17-b")
        later = ClaudeClipPublisher(self.root, mode=publisher.mode, probe=lambda p: dict(GOOD_VIDEO),
                                    evaluator=FakeEvaluator(), uploaders=publisher.uploaders,
                                    now=datetime(2026, 12, 17, 18, 0, tzinfo=ZoneInfo("Asia/Bangkok")))
        self.assertEqual("published", later.publish_next()["stage"])

    def test_a_failed_platform_is_retried_alone_next_run(self):
        clip = self._clip()
        first = self._publisher(fail={"instagram"}).publish_next()
        self.assertEqual("partial", first["stage"])
        self.assertTrue((self.ready / f"{clip}.mp4").exists())
        self.calls.clear()
        second = self._publisher().publish_next()
        self.assertEqual("published", second["stage"])
        self.assertEqual(["instagram"], self.calls)

    def test_only_one_clip_is_published_per_day(self):
        self._clip("2026-12-16-a")
        self._clip("2026-12-16-b")
        publisher = self._publisher()
        self.assertEqual("published", publisher.publish_next()["stage"])
        self.assertEqual("already-published-today", publisher.publish_next()["stage"])

    def test_a_disabled_platform_is_never_called(self):
        self._clip()
        publisher = self._publisher()
        self._mode(youtube=False, instagram=False)
        publisher.mode = PublishingMode(self.root)
        self.assertEqual("published", publisher.publish_next()["stage"])
        self.assertEqual(["facebook"], self.calls)

    def test_a_clip_without_a_source_is_held_not_posted(self):
        self._clip(sources=[])
        report = self._publisher().publish_next()
        self.assertEqual("held", report["stage"])
        self.assertEqual([], self.calls)
        self.assertIn("no source url", " ".join(report["held"]["2026-12-16-a"]))

    def test_a_wrong_shaped_or_too_long_video_is_held(self):
        self._clip()
        landscape = self._publisher(probe={"width": 1920, "height": 1080, "seconds": 60}).publish_next()
        self.assertIn("not vertical 9:16", " ".join(landscape["held"]["2026-12-16-a"]))
        long = self._publisher(probe={"width": 1080, "height": 1920, "seconds": 150}).publish_next()
        self.assertIn("outside", " ".join(long["held"]["2026-12-16-a"]))
        self.assertEqual([], self.calls)

    def test_a_caption_that_fails_claim_safety_is_held(self):
        self._clip()
        report = self._publisher(safety=2).publish_next()
        self.assertEqual("held", report["stage"])
        self.assertIn("claim-safety", " ".join(report["held"]["2026-12-16-a"]))

    def test_a_held_clip_does_not_block_the_next_good_one(self):
        self._clip("2026-12-16-a", sources=[])
        self._clip("2026-12-16-b")
        report = self._publisher().publish_next()
        self.assertEqual("published", report["stage"])
        self.assertEqual("2026-12-16-b", report["clip"])
        self.assertIn("2026-12-16-a", report["held"])

    def test_nothing_ready_and_a_switched_off_lane_are_reported(self):
        publisher = self._publisher()
        self.assertEqual("nothing-ready", publisher.publish_next()["stage"])
        (self.root / "core" / "publishing_mode.json").write_text(
            json.dumps({"claude_clips": False}), encoding="utf-8")
        self.assertEqual("disabled-by-owner", publisher.publish_next()["stage"])

    def test_the_caption_carries_hashtags_and_the_sources(self):
        self._clip()
        publisher = self._publisher()
        caption = publisher._caption(json.loads((self.ready / "2026-12-16-a.json").read_text("utf-8")))
        self.assertIn("#ความรู้", caption)
        self.assertIn("ที่มา: https://example.org/moon", caption)


class PublishingModeTests(unittest.TestCase):
    def test_defaults_when_the_file_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            mode = PublishingMode(tmp)
            self.assertTrue(all(mode.platform_enabled(p) for p in ("facebook", "instagram", "youtube")))
            self.assertFalse(mode.video_production_enabled())
            self.assertTrue(mode.claude_clips_enabled())

    def test_a_platform_turned_off_blocks_its_tools_and_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "core").mkdir()
            (Path(tmp) / "core" / "publishing_mode.json").write_text(
                json.dumps({"platforms": {"instagram": False}}), encoding="utf-8")
            mode = PublishingMode(tmp)
            self.assertEqual("instagram", mode.blocked_platform_for_tool("post_reel_to_instagram"))
            self.assertEqual("instagram", mode.blocked_platform_for_command("run-reel-publish"))
            self.assertIsNone(mode.blocked_platform_for_tool("post_to_facebook"))
            self.assertIsNone(mode.blocked_platform_for_command("run-youtube-publish"))

    def test_a_corrupt_file_falls_back_to_the_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "core").mkdir()
            (Path(tmp) / "core" / "publishing_mode.json").write_text("{not json", encoding="utf-8")
            self.assertTrue(PublishingMode(tmp).platform_enabled("youtube"))


if __name__ == "__main__":
    unittest.main()
