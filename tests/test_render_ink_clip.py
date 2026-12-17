"""Offline tests for the pure parts of tools/render_ink_clip.py (no TTS, no ffmpeg, no node)."""

import json
import tempfile
import unittest
from pathlib import Path

from tools import render_ink_clip as r


def _brief(**over):
    brief = {
        "id": "2026-12-16-test",
        "kind": "self-improvement",
        "title": "ชื่อ",
        "caption": "คำบรรยายภาพ",
        "description": "รายละเอียด",
        "hashtags": ["AION", "AIเรียนรู้"],
        "language": "th",
        "sources": ["https://example.com/a"],
        "authored_by": "internal note that must not be published",
        "voice": "th-TH-NiwatNeural",
        "beats": [
            {"motif": "wanderer-mountains", "mood": "calm", "narration": "AION ตั้งคำถาม แต่ทิ้งไว้กลางทาง"},
            {"motif": "no-such-motif", "mood": "tense", "narration": "เหมือนคนเปิดหนังสือสิบเล่ม"},
        ],
    }
    brief.update(over)
    return brief


class BeatTimingTests(unittest.TestCase):
    def test_beat_is_audio_plus_tail_and_first_gets_lead_in(self):
        self.assertEqual(r.beat_frames(10.0, first=False), round(10.6 * 30))
        self.assertEqual(r.beat_frames(10.0, first=True), round(11.0 * 30))

    def test_plan_is_consecutive_and_only_first_has_audio_delay(self):
        plan = r.plan_beats([5.0, 4.0, 3.0])
        self.assertEqual([p["start"] for p in plan], [0, 180, 180 + 138])
        self.assertEqual([p["duration"] for p in plan], [180, 138, 108])
        self.assertEqual([p["audio_delay"] for p in plan], [12, 0, 0])

    def test_parse_duration(self):
        self.assertAlmostEqual(r.parse_duration("  Duration: 00:01:02.50, start: 0.0"), 62.5)
        self.assertIsNone(r.parse_duration("nothing here"))


class SubtitleTests(unittest.TestCase):
    WORDS = [
        {"text": "AION", "start": 0.1, "end": 0.4},
        {"text": "ตั้ง", "start": 0.45, "end": 0.6},
        {"text": "คำถาม", "start": 0.6, "end": 1.0},
        {"text": "ให้", "start": 1.0, "end": 1.1},
        {"text": "ตัวเอง", "start": 1.1, "end": 1.5},
        {"text": "แต่", "start": 2.0, "end": 2.2},
        {"text": "พลาด", "start": 2.2, "end": 2.6},
    ]

    def test_latin_and_thai_are_separated_by_a_space(self):
        self.assertEqual(r.join_words(["AION", "ตั้ง", "คำถาม"]), "AION ตั้งคำถาม")

    def test_chunks_break_at_pauses_and_respect_max_length(self):
        chunks = r.chunk_words(self.WORDS)
        self.assertEqual([c["text"] for c in chunks], ["AION ตั้งคำถามให้ตัวเอง", "แต่พลาด"])
        long_words = [{"text": "คำยาวมาก", "start": i * 0.3, "end": i * 0.3 + 0.28} for i in range(12)]
        for chunk in r.chunk_words(long_words, max_chars=26):
            self.assertLessEqual(len(chunk["text"]), 26)

    def test_subtitle_frames_are_absolute_and_ordered(self):
        subs = r.subtitle_frames(r.chunk_words(self.WORDS), start_frame=12)
        self.assertEqual(len(subs), 2)
        self.assertGreaterEqual(subs[0]["from"], 12)
        self.assertLessEqual(subs[0]["to"], subs[1]["from"] + 1)
        self.assertGreater(subs[1]["to"], subs[1]["from"])

    def test_proportional_fallback_covers_the_audio(self):
        words = r.proportional_words("หนึ่ง สอง สาม", 6.0)
        self.assertEqual(len(words), 3)
        self.assertLessEqual(words[-1]["end"], 6.0)
        self.assertAlmostEqual(words[0]["start"], 0.0)


class PropsTests(unittest.TestCase):
    def _infos(self):
        return [
            {"seconds": 5.0, "words": TestWords, "file": "narration/x/beat0.mp3"},
            {"seconds": 4.0, "words": TestWords, "file": "narration/x/beat1.mp3"},
        ]

    def test_props_structure_and_total_length(self):
        props = r.build_props(_brief(), self._infos())
        self.assertEqual(props["durationInFrames"], 180 + 138)
        self.assertEqual([b["start"] for b in props["beats"]], [0, 180])
        self.assertEqual(props["beats"][0]["audioDelay"], 12)
        self.assertEqual(props["beats"][1]["audio"], "narration/x/beat1.mp3")
        self.assertEqual(props["seed"], "20261216test")
        json.dumps(props, ensure_ascii=False)  # must be serialisable

    def test_unknown_motif_falls_back(self):
        props = r.build_props(_brief(), self._infos())
        self.assertEqual(props["beats"][1]["motif"], "wanderer-mountains")

    def test_subtitles_land_inside_their_beat(self):
        props = r.build_props(_brief(), self._infos())
        first_beat_end = props["beats"][0]["start"] + props["beats"][0]["duration"]
        self.assertTrue(any(s["from"] < first_beat_end for s in props["subtitles"]))
        self.assertTrue(all(s["to"] <= props["durationInFrames"] + 15 for s in props["subtitles"]))

    def test_painting_is_passed_through_only_when_a_dict(self):
        brief = _brief()
        brief["beats"][0]["painting"] = {"strokes": [{"d": "M 0 0 L 5 5"}], "seal": False}
        brief["beats"][1]["painting"] = "not a dict"
        props = r.build_props(brief, self._infos())
        self.assertIn("painting", props["beats"][0])
        self.assertNotIn("painting", props["beats"][1])


class MetadataTests(unittest.TestCase):
    def test_publisher_metadata_only_and_topic_from_kind(self):
        meta = r.publisher_metadata(_brief())
        self.assertEqual(set(meta), {"id", "title", "caption", "description", "hashtags", "language", "sources", "topic"})
        self.assertEqual(meta["topic"], "self-improvement")
        self.assertEqual(meta["hashtags"], ["AION", "AIเรียนรู้"])
        self.assertNotIn("authored_by", meta)
        self.assertNotIn("beats", meta)

    def test_language_defaults_to_th(self):
        brief = _brief()
        del brief["language"]
        self.assertEqual(r.publisher_metadata(brief)["language"], "th")


class PrepareAudioTests(unittest.TestCase):
    def test_tts_and_measuring_are_mocked_and_cached(self):
        calls = []

        def fake_synth(text, voice, path):
            calls.append((text, voice))
            Path(path).write_bytes(b"mp3")
            return [{"text": "คำ", "start": 0.0, "end": 0.5}]

        with tempfile.TemporaryDirectory() as tmp:
            infos = r.prepare_audio(_brief(), tmp, synth=fake_synth, measure=lambda p: 3.0)
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0][1], "th-TH-NiwatNeural")
            self.assertEqual([i["seconds"] for i in infos], [3.0, 3.0])
            r.prepare_audio(_brief(), tmp, synth=fake_synth, measure=lambda p: 3.0)
            self.assertEqual(len(calls), 2, "second run must reuse the cache")
            r.prepare_audio(_brief(), tmp, synth=fake_synth, measure=lambda p: 3.0, fresh=True)
            self.assertEqual(len(calls), 4)

    def test_missing_word_timings_use_the_proportional_fallback(self):
        def synth(text, voice, path):
            Path(path).write_bytes(b"mp3")
            return []

        with tempfile.TemporaryDirectory() as tmp:
            infos = r.prepare_audio(_brief(), tmp, synth=synth, measure=lambda p: 4.0)
            self.assertTrue(infos[0]["words"])

    def test_when_edge_tts_is_refused_the_beat_falls_back_to_gtts(self):
        from unittest import mock

        def gtts_ok(text, path):
            Path(path).write_bytes(b"mp3")
            return []

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(r, "_edge_beat", side_effect=RuntimeError("403 refused")) as edge, \
                mock.patch.object(r, "_gtts_beat", side_effect=gtts_ok) as gtts, mock.patch.object(r.time, "sleep"):
            words = r.synth_beat("สวัสดี", "th-TH-NiwatNeural", Path(tmp) / "a.mp3")
        self.assertEqual([], words)
        self.assertEqual("gtts", r.synth_beat.last_engine)
        self.assertEqual(1, edge.call_count)
        self.assertEqual(1, gtts.call_count)

    def test_edge_tts_stays_first_choice_when_it_works(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(r, "_edge_beat", return_value=[{"text": "ก", "start": 0.0, "end": 0.2}]), \
                mock.patch.object(r, "_gtts_beat") as gtts:
            words = r.synth_beat("สวัสดี", "th-TH-NiwatNeural", Path(tmp) / "a.mp3")
        self.assertTrue(words)
        self.assertEqual("edge", r.synth_beat.last_engine)
        gtts.assert_not_called()

    def test_a_clip_never_mixes_two_voices(self):
        from unittest import mock

        results = iter([("edge", [{"text": "ก", "start": 0.0, "end": 0.3}]), ("gtts", [])])
        forced = []

        def fake(text, voice, path, engine=None):
            Path(path).write_bytes(b"mp3")
            if engine == "gtts":
                forced.append(text)
                r.synth_beat.last_engine = "gtts"
                return []
            kind, words = next(results)
            r.synth_beat.last_engine = kind
            return words

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(r, "synth_beat", fake):
            r.synth_beat.last_engine = None
            infos = r.prepare_audio(_brief(), tmp, synth=r.synth_beat, measure=lambda p: 3.0)
        self.assertEqual(2, len(forced))                       # beat 1 was edge, beat 2 fell back -> both redone in the fallback voice
        self.assertTrue(all(i["words"] for i in infos))        # proportional timings fill in for the missing ones

    def test_slow_fallback_narration_is_sped_up_to_fit_the_clip_limit(self):
        from unittest import mock

        def fake(text, voice, path, engine=None):
            Path(path).write_bytes(b"mp3")
            r.synth_beat.last_engine = "gtts"
            return []

        sped = []
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(r, "synth_beat", fake), \
                mock.patch.object(r, "_speed_up", side_effect=lambda path, factor: sped.append(round(factor, 2))):
            r.synth_beat.last_engine = None
            r.prepare_audio(_brief(), tmp, synth=r.synth_beat, measure=lambda p: 54.0)   # 2 beats x 54 s = 108 s > 72 s target
        self.assertEqual([1.5, 1.5], sped)                                               # 108 / 72

    def test_fast_enough_narration_is_left_alone(self):
        from unittest import mock

        def fake(text, voice, path, engine=None):
            Path(path).write_bytes(b"mp3")
            r.synth_beat.last_engine = "gtts"
            return []

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(r, "synth_beat", fake), mock.patch.object(r, "_speed_up") as fast:
            r.synth_beat.last_engine = None
            r.prepare_audio(_brief(), tmp, synth=r.synth_beat, measure=lambda p: 20.0)
        fast.assert_not_called()

    def test_default_out_is_never_the_ready_folder(self):
        self.assertNotIn("ready", r.default_out_dir().parts)


class TestWordsHolder:
    pass


TestWords = [
    {"text": "AION", "start": 0.1, "end": 0.4},
    {"text": "ตั้งคำถาม", "start": 0.5, "end": 1.2},
    {"text": "ทิ้ง", "start": 1.9, "end": 2.2},
    {"text": "ไว้", "start": 2.2, "end": 2.5},
]

if __name__ == "__main__":
    unittest.main()
