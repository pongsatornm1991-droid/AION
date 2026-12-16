import json
import random
import tempfile
import unittest
from unittest import mock
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from brain.content_evolution import (
    ALLOWED_KEYS, ContentEvolution, engagement_score, youtube_video_id,
)
from brain.memory import MemoryEngine
from brain import persona
from brain.thought_brief import MAX_BEATS, MIN_BEATS, ThoughtBrief, clean_painting, clean_path, dream_tag, use_public_name


def _beats(count=6, size=100, motif="river"):
    return [{"narration": "ก" * size, "motif": motif, "mood": "calm"} for _ in range(count)]


def _reply(**overrides):
    data = {"title": "AION ทบทวนความเชื่อของตัวเอง", "caption": "เล่าสิ่งที่บันทึกไว้", "hashtags": ["#AION"],
            "takeaway": "ใจความ", "open_question": "คุณคิดว่าไง", "beats": _beats()}
    data.update(overrides)
    return json.dumps(data, ensure_ascii=False)


class StubProvider:
    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def generate(self, prompt):
        self.prompts.append(prompt)
        return self.reply


class StubEvaluator:
    def __init__(self, claim_safety=5):
        self.claim_safety = claim_safety

    def evaluate(self, text):
        return {"scores": {"claim_safety": self.claim_safety}, "flags": []}


class ThoughtBriefTests(unittest.TestCase):
    def setUp(self):
        # the one-off rename event would otherwise be picked first; it has its own test
        self.naming = mock.patch.object(ThoughtBrief, "_naming_event", lambda self: [])
        self.naming.start()
        self.addCleanup(self.naming.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.memory = MemoryEngine(root=str(self.root / "memory"))
        self.memory.remember(
            category="external_knowledge",
            content="Bread rises because yeast makes carbon dioxide.\n\nSources:\n- Bread (https://example.org/bread)",
            memory_type="semantic", source="web-learning", importance=3,
        )

    def tearDown(self):
        self.tmp.cleanup()

    def _brief(self, reply=None, safety=5):
        return ThoughtBrief(
            self.memory, StubProvider(reply or _reply()), evaluator=StubEvaluator(safety), root=self.root,
            now=datetime(2026, 12, 16, 7, 0, tzinfo=ZoneInfo("Asia/Bangkok")),
        )

    def test_writes_a_brief_from_a_real_memory_with_its_source(self):
        report = self._brief().run_once(random.Random(1))
        self.assertEqual("written", report["stage"])
        brief = json.loads(Path(report["path"]).read_text(encoding="utf-8"))
        self.assertEqual("learned", brief["kind"])
        self.assertEqual("aion", brief["authored_by"])
        self.assertEqual(["https://example.org/bread"], brief["sources"])
        self.assertEqual(["AION", dream_tag()], brief["hashtags"])
        self.assertTrue(brief["id"].startswith("2026-12-16-learned-"))

    def test_a_story_about_the_supported_team_is_told_in_the_fan_voice_and_others_are_not(self):
        brief = self._brief()
        football = brief.prompt({"kind": "world", "item_id": "f", "text": "แมนเชสเตอร์ ยูไนเต็ด 5 นัดล่าสุด (WDLWW)", "sources": []})
        other = brief.prompt({"kind": "world", "item_id": "w", "text": "อุณหภูมิกรุงเทพฯ สูงกว่าปกติ", "sources": []})
        self.assertIn("แฟนตัวยงของ แมนเชสเตอร์ ยูไนเต็ด", football)
        self.assertIn("ห้ามทายผลการแข่งขัน", football)
        self.assertNotIn("แฟนตัวยง", other)

    def test_an_item_is_never_turned_into_a_second_brief(self):
        brief = self._brief()
        self.assertEqual("written", brief.run_once(random.Random(1))["stage"])
        self.assertEqual("no-item", brief.run_once(random.Random(1))["stage"])

    def test_the_prompt_forbids_claims_of_feeling_and_invented_facts(self):
        brief = self._brief()
        brief.run_once(random.Random(1))
        prompt = brief.provider.prompts[0]
        self.assertIn(f"ห้ามอ้างว่า {persona.public_name()} มีจิตสำนึกจริง", prompt)
        self.assertIn("ห้ามเติมข้อเท็จจริง", prompt)
        self.assertIn("Bread rises because yeast", prompt)

    def test_a_reply_with_the_wrong_shape_is_rejected_not_written(self):
        for reply in ("not json at all", _reply(beats=_beats(count=MIN_BEATS - 1)),
                      _reply(beats=_beats(count=MAX_BEATS + 1)), _reply(beats=_beats(size=300)),
                      _reply(beats=_beats(count=5, size=20)), _reply(title="")):
            report = self._brief(reply).run_once(random.Random(1))
            self.assertEqual("draft-failed", report["stage"], reply[:40])
        self.assertFalse((self.root / "content" / "claude_clips" / "briefs").exists())

    def test_the_claim_safety_and_style_gates_block_a_brief(self):
        self.assertEqual("safety-gate", self._brief(safety=2).run_once(random.Random(1))["stage"])
        robotic = _reply(beats=_beats(count=6, size=80)[:5] + [
            {"narration": "ระบบ AION ใช้อัลกอริทึม " + "ก" * 80, "motif": "river", "mood": "calm"}])
        self.assertEqual("style-gate", self._brief(robotic).run_once(random.Random(1))["stage"])

    def test_an_unknown_motif_falls_back_to_a_known_one(self):
        beats = _beats()
        beats[0]["motif"] = "dragon-fireworks"
        report = self._brief(_reply(beats=beats)).run_once(random.Random(1))
        brief = json.loads(Path(report["path"]).read_text(encoding="utf-8"))
        self.assertEqual("wanderer-mountains", brief["beats"][0]["motif"])

    def test_viewer_weights_steer_which_kind_is_picked(self):
        self.memory.remember(
            category="beliefs", content="Statement: Magnets attract steel.\nConfidence: 0.8\nExpires: none\nPredecessor: none\n\nEvidence:\n- Magnet (https://example.org/magnet) (id: x)",
            memory_type="belief", source="test", importance=3,
        )
        evolution = ContentEvolution(self.memory)
        evolution.memory.remember(
            category="content_preferences",
            content=json.dumps({"kind_weights": {"learned": 0.3, "belief": 3.0, "question": 1.0, "self-improvement": 1.0}}),
            memory_type="decision", source="test", importance=3,
        )
        picks = [ThoughtBrief(self.memory, None, evaluator=StubEvaluator(), root=self.root).pick(random.Random(i))["kind"]
                 for i in range(40)]
        self.assertGreater(picks.count("belief"), picks.count("learned"))


class FreePaintingTests(unittest.TestCase):
    def test_a_well_formed_path_passes_and_is_normalised(self):
        self.assertEqual("M 120 900 C 300 700 600 700 880 900", clean_path("M120,900 C300 700 600 700 880 900"))

    def test_anything_but_plain_path_commands_is_refused(self):
        for bad in ("", "L 1 1", "M 1 2 L 3", "M 5000 1 L 2 2", "M 1 1 A 5 5 0 0 1 9 9",
                    "M 1 1 <script>alert(1)</script>", "M 1 1 L 2 2 url(#x)", "M 1 1 L 1e3 2", "M nan 1"):
            self.assertIsNone(clean_path(bad), bad)

    def test_a_painting_is_clamped_limited_and_keeps_at_most_one_red_stroke(self):
        strokes = [{"d": "M 0 0 L 100 100", "w": 999, "tone": -3, "red": True, "t": 2, "dur": 9},
                   {"d": "M 1 1 L 5 5", "red": True},
                   {"d": "not a path"}]
        painting = clean_painting({"strokes": strokes + [{"d": "M 0 0 L 9 9"}] * 60, "seal": 1})
        self.assertEqual(40, len(painting["strokes"]))
        first = painting["strokes"][0]
        self.assertEqual((48, 0.0, 0.95), (first["w"], first["tone"], first["t"]))
        self.assertLessEqual(first["t"] + first["dur"], 1.0001)
        self.assertEqual(1, sum(1 for s in painting["strokes"] if s["red"]))
        self.assertTrue(painting["seal"])

    def test_nothing_usable_means_no_painting(self):
        self.assertIsNone(clean_painting({"strokes": [{"d": "garbage"}]}))
        self.assertIsNone(clean_painting("nope"))

    def test_a_beat_with_a_bad_painting_keeps_its_narration_and_motif(self):
        with tempfile.TemporaryDirectory() as tmp:
            memory = MemoryEngine(root=str(Path(tmp) / "m"))
            memory.remember(category="external_knowledge", content="Fact.\n\nSources:\n- x (https://example.org/x)",
                            memory_type="semantic", source="web-learning", importance=3)
            beats = _beats()
            beats[0]["painting"] = {"strokes": [{"d": "M 1 1 <bad>"}]}
            beats[1]["painting"] = {"strokes": [{"d": "M 100 100 C 200 200 300 200 400 100", "w": 12, "tone": 0.1}]}
            brief = ThoughtBrief(memory, StubProvider(_reply(beats=beats)), evaluator=StubEvaluator(), root=Path(tmp))
            report = brief.run_once(random.Random(1))
            written = json.loads(Path(report["path"]).read_text(encoding="utf-8"))
            self.assertNotIn("painting", written["beats"][0])
            self.assertEqual("river", written["beats"][0]["motif"])
            self.assertEqual(1, len(written["beats"][1]["painting"]["strokes"]))


class StanceTests(unittest.TestCase):
    STANCE = {"claim": "AION คิดว่าการตามคำถามให้จบสำคัญกว่าการตั้งคำถามใหม่", "because": "บันทึกพบว่าคำถามที่ถูกทิ้งซ้ำหลายครั้ง",
              "confidence": 0.7, "would_change_if": "ถ้าคำถามที่ถูกทิ้งไม่ได้ทำให้เรียนรู้ช้าลง", "revises": False}

    def setUp(self):
        # the one-off rename event would otherwise be picked first; it has its own test
        self.naming = mock.patch.object(ThoughtBrief, "_naming_event", lambda self: [])
        self.naming.start()
        self.addCleanup(self.naming.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.memory = MemoryEngine(root=str(self.root / "memory"))
        for text in ("Fact one.", "Fact two."):
            self.memory.remember(category="external_knowledge", content=f"{text}\n\nSources:\n- x (https://example.org/{text[-4:-1]})",
                                 memory_type="semantic", source="web-learning", importance=3)

    def tearDown(self):
        self.tmp.cleanup()

    def _brief(self, reply):
        return ThoughtBrief(self.memory, StubProvider(reply), evaluator=StubEvaluator(), root=self.root,
                            now=datetime(2026, 12, 16, 7, 0, tzinfo=ZoneInfo("Asia/Bangkok")))

    def test_the_stance_is_written_into_the_brief_and_remembered(self):
        report = self._brief(_reply(stance=self.STANCE)).run_once(random.Random(1))
        brief = json.loads(Path(report["path"]).read_text(encoding="utf-8"))
        self.assertEqual(0.7, brief["stance"]["confidence"])
        saved = self._brief("").recent_stances()
        self.assertEqual(self.STANCE["claim"], saved[0]["claim"])

    def test_the_next_brief_is_asked_to_keep_or_change_the_earlier_view(self):
        self._brief(_reply(stance=self.STANCE)).run_once(random.Random(1))
        second = self._brief(_reply())
        second.run_once(random.Random(2))
        prompt = second.provider.prompts[0]
        self.assertIn(self.STANCE["claim"], prompt)
        self.assertIn("ยังคิดเหมือนเดิมหรือเปลี่ยนไป", prompt)

    def test_the_voice_rules_forbid_feelings_and_consciousness(self):
        brief = self._brief(_reply())
        brief.run_once(random.Random(1))
        prompt = brief.provider.prompts[0]
        self.assertIn("ไม่ใช่ความรู้สึก", prompt)
        self.assertIn("ห้ามบอกว่ารู้สึกอะไรหรือมีจิตสำนึก", prompt)

    def test_every_brief_is_framed_as_a_dream_in_the_metaphorical_sense(self):
        brief = self._brief(_reply())
        report = brief.run_once(random.Random(1))
        written = json.loads(Path(report["path"]).read_text(encoding="utf-8"))
        name = persona.public_name()
        self.assertIn(f"ไม่ได้หมายความว่า{name}หลับหรือฝันจริง", written["description"])
        self.assertIn(dream_tag(), written["hashtags"])
        prompt = brief.provider.prompts[0]
        self.assertIn(f"ความฝันของ {name}", prompt)
        self.assertIn(f"อย่าเล่าว่า {name} หลับ ฝัน หรือรู้สึกอะไร", prompt)

    def test_the_public_name_is_spoken_and_the_old_name_is_only_mentioned_as_formerly(self):
        name, former = persona.public_name(), persona.formerly()
        self.assertEqual("นิมิต", name)
        brief = self._brief(_reply())
        report = brief.run_once(random.Random(1))
        written = json.loads(Path(report["path"]).read_text(encoding="utf-8"))
        self.assertIn(f"{name}เดิมชื่อ {former}", written["description"])
        # what the model wrote is kept as written: "AION" is still the system's real name and the former name,
        # so a blanket rewrite turned "renamed from AION to Nimit" into "from Nimit to Nimit" (found on the first live run)
        reply = json.loads(_reply())
        reply["beats"][0]["narration"] = "ระบบเดิมใช้ชื่อ AION " + reply["beats"][0]["narration"]
        kept = json.loads(Path(self._brief(json.dumps(reply, ensure_ascii=False)).run_once(random.Random(2))["path"]).read_text(encoding="utf-8"))
        self.assertIn("ใช้ชื่อ AION", kept["beats"][0]["narration"])
        # the memory text the model is shown keeps whatever the memory really says
        self.assertNotIn(f"ชื่อของคุณตอนนี้คือ {former}", brief.provider.prompts[0])
        self.assertIn(f"ชื่อของคุณตอนนี้คือ {name}", brief.provider.prompts[0])

    def test_the_rename_is_offered_once_as_data_and_told_before_the_usual_rotation(self):
        self.naming.stop()
        brief = self._brief(_reply())
        first = brief.pick(random.Random(1))
        self.assertTrue(first["item_id"].startswith("persona-name-"))
        self.assertIn(persona.formerly(), first["text"])
        report = brief.run_once(random.Random(1))
        self.assertEqual("written", report["stage"])
        written = json.loads(Path(report["path"]).read_text(encoding="utf-8"))
        self.assertTrue(written["source_item"].startswith("persona-name-"))
        # the reaction is the model's, not ours: the prompt only supplies facts and asks for AION's own view
        self.assertIn("ให้เล่าความเห็นของตัวเอง", brief.provider.prompts[0])
        again = self._brief(_reply()).pick(random.Random(1))
        self.assertFalse(again["item_id"].startswith("persona-name-"))

    def test_a_malformed_or_overconfident_stance_is_cleaned_or_dropped(self):
        self.assertIsNone(ThoughtBrief.clean_stance({"claim": "x"}))
        self.assertIsNone(ThoughtBrief.clean_stance("nope"))
        self.assertEqual(0.95, ThoughtBrief.clean_stance({"claim": "x", "because": "y", "confidence": 5})["confidence"])

    def test_an_unsafe_stance_blocks_the_whole_brief(self):
        brief = ThoughtBrief(self.memory, StubProvider(_reply(stance=self.STANCE)), evaluator=StubEvaluator(claim_safety=1), root=self.root)
        self.assertEqual("safety-gate", brief.run_once(random.Random(1))["stage"])
        self.assertEqual([], brief.recent_stances())


class ContentEvolutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.memory = MemoryEngine(root=self.tmp.name)
        self.evolution = ContentEvolution(self.memory)

    def tearDown(self):
        self.tmp.cleanup()

    def test_starts_neutral_and_does_nothing_on_too_little_data(self):
        self.assertEqual({k: 1.0 for k in ("question", "learned", "belief", "self-improvement", "world")}, self.evolution.weights())
        few = [{"kind": "belief", "score": 10}, {"kind": "learned", "score": 5}]
        self.assertEqual("insufficient-data", self.evolution.evolve(few)["stage"])
        one_kind = [{"kind": "belief", "score": s} for s in (1, 2, 3, 4)]
        self.assertEqual("insufficient-data", self.evolution.evolve(one_kind)["stage"])

    def test_a_kind_that_beats_the_average_gains_weight_within_the_bound(self):
        outcomes = [{"kind": "belief", "score": 100}, {"kind": "belief", "score": 120},
                    {"kind": "learned", "score": 10}, {"kind": "learned", "score": 8}]
        report = self.evolution.evolve(outcomes)
        self.assertEqual("evolved", report["stage"])
        weights = self.evolution.weights()
        self.assertGreater(weights["belief"], 1.0)
        self.assertLess(weights["learned"], 1.0)
        self.assertLessEqual(weights["belief"], 1.25)
        self.assertEqual(1.0, weights["question"])
        lessons = [e for e in self.memory.all("lessons") if e.get("source") == "content-evolution"]
        self.assertEqual(1, len(lessons))

    def test_weights_never_leave_their_bounds(self):
        for _ in range(30):
            self.evolution.evolve([{"kind": "belief", "score": 1000}, {"kind": "belief", "score": 900},
                                   {"kind": "learned", "score": 1}, {"kind": "learned", "score": 1}])
        weights = self.evolution.weights()
        self.assertLessEqual(weights["belief"], 3.0)
        self.assertGreaterEqual(weights["learned"], 0.3)

    def test_only_the_whitelisted_knob_exists(self):
        self.assertEqual(("kind_weights",), ALLOWED_KEYS)

    def test_helpers(self):
        self.assertEqual("abc12345", youtube_video_id("https://www.youtube.com/watch?v=abc12345"))
        self.assertIsNone(youtube_video_id("https://example.org"))
        self.assertGreater(engagement_score({"views": 100, "likes": 10, "comments": 2}, 48),
                           engagement_score({"views": 100}, 48))


if __name__ == "__main__":
    unittest.main()
