import json
import shutil
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from brain import data_clip
from brain.code_proposals import path_allowed
from brain.lab_common import numbers_supported
from tools import render_data_clip

DAY = date(2026, 12, 22)


def csv(slug):
    rows = ["entity,code,year,v"]
    for i, year in enumerate(range(2012, 2026)):
        rows += [f"Thailand,THA,{year},{0.5 + i * 0.3:.2f}", f"World,,{year},{1.0 + i * 0.6:.2f}"]
    return "\n".join(rows)


def co2(url):
    lines = ["year,month,day,decimal,average,ndays,1 year ago,10 years ago,increase"]
    day = date(2023, 1, 1)
    for i in range(200):
        lines.append(f"{day.year},{day.month},{day.day},0,{420 + i * 0.05:.2f},7,{418 + i * 0.05:.2f},400,1")
        day += timedelta(days=7)
    return "\n".join(lines)


class BriefTests(unittest.TestCase):
    def test_every_topic_builds_a_brief_with_a_number_per_beat_and_honest_framing(self):
        for topic in data_clip.TOPICS:
            brief = data_clip.build_brief(DAY, fetch_csv=csv, fetch_text=co2, topic=topic)
            self.assertIsNotNone(brief, topic)
            self.assertTrue(all(b["big"]["value"] and b["narration"] for b in brief["beats"]), topic)
            self.assertIn("ไม่ใช่คำทำนาย", brief["beats"][-1]["narration"])
            self.assertIn("ฉันคือ AI ไม่ใช่มนุษย์", brief["description"])
            self.assertTrue(all(s.startswith("https://") for s in brief["sources"]))
            self.assertRegex(brief["id"], r"^2026-12-22-data-[a-z0-9-]+-[0-9a-f]{6}$")

    def test_the_spoken_numbers_are_the_series_numbers(self):
        brief = data_clip.build_brief(DAY, fetch_csv=csv, topic="solar_th")
        spoken = " ".join(b["narration"] for b in brief["beats"])
        evidence = "1.0 0.5 2025 2020 5.8 4.4 8.8 " + " ".join(f"{v:.1f}" for s in brief["chart"]["series"] for v in s["values"])
        self.assertEqual([], numbers_supported(spoken, evidence))
        self.assertIn("ต่ำกว่าค่าของโลก", spoken)

    def test_too_little_data_gives_no_brief(self):
        self.assertIsNone(data_clip.build_brief(DAY, fetch_csv=lambda s: "entity,code,year,v\nWorld,,2025,1", topic="solar_th"))
        self.assertIsNone(data_clip.build_brief(DAY, fetch_text=lambda u: "year\n", topic="co2"))

    def test_topics_rotate_by_week(self):
        topics = {data_clip.topic_for(DAY + timedelta(weeks=k)) for k in range(len(data_clip.TOPICS))}
        self.assertEqual(set(data_clip.TOPICS), topics)


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.ready = self.root / "content" / "claude_clips" / "ready"

    def renderer(self, brief, out):
        (Path(out) / f"{brief['id']}.mp4").write_bytes(b"x")
        (Path(out) / f"{brief['id']}.json").write_text(json.dumps({"id": brief["id"]}), encoding="utf-8")

    def queue(self, problems=(), day=DAY, renderer=None):
        with mock.patch.object(render_data_clip.ClaudeClipPublisher, "problems", return_value=list(problems)):
            return render_data_clip.queue(root=self.root, day=day, renderer=renderer or self.renderer,
                                          brief_builder=lambda d: data_clip.build_brief(d, fetch_csv=csv, topic="solar_th"), notify=lambda text: None)

    def test_one_a_week(self):
        self.queue()
        self.assertEqual(1, len(list(self.ready.glob("*.mp4"))))
        self.queue(day=DAY + timedelta(days=3))
        self.assertEqual(1, len(list(self.ready.glob("*.mp4"))))
        self.queue(day=DAY + timedelta(days=7))
        self.assertEqual(2, len(list(self.ready.glob("*.mp4"))))

    def test_a_queue_full_of_daily_clips_does_not_shut_it_out(self):
        self.ready.mkdir(parents=True)
        for day in ("2026-12-19", "2026-12-20", "2026-12-21"):
            (self.ready / f"{day}-belief-abc123.mp4").write_bytes(b"x")
        self.queue()
        self.assertEqual(1, len(list(self.ready.glob("*-data-*.mp4"))))

    def test_a_clip_that_fails_the_gates_is_not_left_in_the_queue(self):
        self.queue(problems=["bad"])
        self.assertEqual([], list(self.ready.iterdir()))

    def test_a_render_crash_leaves_nothing_and_does_not_raise(self):
        def crash(brief, out):
            raise RuntimeError("chrome died")
        self.assertEqual(0, self.queue(renderer=crash))
        self.assertEqual([], list(self.ready.iterdir()))

    def test_protected(self):
        self.assertFalse(path_allowed("brain/data_clip.py", "."))


if __name__ == "__main__":
    unittest.main()
