import json
import shutil
import tempfile
import unittest
from pathlib import Path

from brain import game_clip, match, world_games, world_page
from brain.claude_clips import ClaudeClipPublisher
from brain.comment_reply import CommentReplyGenerator
from brain.identity_disclosure import DISCLOSURE_TH
from tools import count_votes
from tools import render_game_clip as tool

SQUARE = [[0, 0], [1, 0], [0, 1], [1, 1]]


def game(gid="w001", by="ทิศ", score=90, **rules):
    base = {"w": 6, "h": 6, "goal": "shape", "capture": "flip", "shape": SQUARE, "blocked": [[2, 2]]}
    return {"id": gid, "name": "เกมสี่เหลี่ยม (Square)", "by": by, "score": score, "date": "2026-12-29", "rules": world_games.validate(dict(base, **rules))}


def fake_render(brief, out):
    (Path(out) / f"{brief['id']}.mp4").write_bytes(b"x" * 2000)
    (Path(out) / f"{brief['id']}.json").write_text(json.dumps(tool.metadata(brief), ensure_ascii=False), encoding="utf-8")


class MatchTests(unittest.TestCase):
    def test_squares_are_read_from_comments_one_voice_per_person(self):
        comments = [("a", "C3"), ("a", "D4"), ("b", "ขอ c 3 ครับ"), ("c", "d-4"), ("d", "Z9"), ("e", "เก่งมาก"), ("f", "MP4 นะ")]
        self.assertEqual([[2, 2, 2], [3, 3, 1]], match.tally(comments, 6, 6))

    def test_the_most_popular_legal_square_is_played_and_the_ai_answers(self):
        state = match.new_match([game()])
        taken, happened = match.take_turn(state, [[2, 2, 9], [4, 4, 2]])   # the first one is a black square
        self.assertEqual([4, 4], happened[0]["cell"])
        self.assertEqual(2, happened[0]["voices"])
        self.assertEqual([0, 1], [m["side"] for m in happened])
        self.assertEqual(2, taken["moves"])
        self.assertEqual(0, state["moves"], "the saved state is only replaced once the clip was made")

    def test_without_votes_the_story_still_moves_and_ends(self):
        state = match.new_match([game(), game("w002", by="ฝัน", capture="none")])
        self.assertEqual("w002", state["game"])                           # fewest rules first
        self.assertEqual(("ฝัน", "ทิศ"), (state["opponent"], state["stand_in"]))
        for _ in range(30):
            if state["status"] == "over":
                break
            state, happened = match.take_turn(state)
            self.assertEqual(0, happened[0]["voices"])
        self.assertEqual("over", state["status"])
        self.assertIn(state["winner"], (0, 1, "draw"))
        self.assertEqual("w001", match.new_match([game(), game("w002", by="ฝัน", capture="none")], ["w002"])["game"])

    def test_games_a_commenter_cannot_follow_are_not_played(self):
        connect = {"id": "w9", "name": "ต่อ", "by": "ฝัน", "score": 99, "rules": world_games.validate({"w": 6, "h": 6, "goal": "connect"})}
        self.assertIsNone(match.new_match([connect]))
        self.assertIsNone(match.new_match([game(per_turn=2)]))

    def test_the_words_come_from_the_rules_and_the_moves(self):
        opening = game_clip.build_brief(match.new_match([game(wrap=True)]))
        self.assertEqual(["board", "goal", "flip", "wrap", "board"], [b["scene"] for b in opening["beats"]])
        self.assertIn("ช่องสีดำวางไม่ได้", opening["beats"][1]["narration"])
        self.assertIn("พิมพ์ช่อง", opening["beats"][-1]["narration"])
        state, happened = match.take_turn(match.new_match([game()]), [[4, 4, 3]])
        turn = game_clip.build_brief(state, happened)
        self.assertEqual(["board", "move", "move", "board"], [b["scene"] for b in turn["beats"]])
        self.assertIn("E5 ได้ 3 เสียง", turn["beats"][1]["narration"])
        self.assertEqual([], turn["beats"][1]["pieces"])
        self.assertEqual([[4, 4, 0]], turn["beats"][2]["pieces"])
        self.assertIn(DISCLOSURE_TH, turn["caption"])
        centre_blocked = match.new_match([game(blocked=[[2, 2], [3, 2], [2, 3], [3, 3]])])
        self.assertNotIn(game_clip.example(centre_blocked), ("C3", "D3", "C4", "D4"))
        self.assertIn(f"เช่น {game_clip.example(centre_blocked)}", game_clip.build_brief(centre_blocked)["caption"].replace("(", "").replace(")", ""))

    def test_a_square_typed_in_a_comment_is_acknowledged_without_a_model(self):
        class Never:
            def generate(self, prompt):
                raise AssertionError("no model call")

        safe = type("E", (), {"evaluate": lambda self, t: {"scores": {"claim_safety": 5}, "flags": []}})()
        report = CommentReplyGenerator(Never(), evaluator=safe).draft_reply({"message": " c3 "})
        self.assertTrue(report["safe"])
        self.assertIn("C3", report["draft"])
        self.assertIn("AI", report["draft"])


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "public" / "nimit").mkdir(parents=True)
        (self.root / "public" / "nimit" / "games.json").write_text(json.dumps([game()], ensure_ascii=False), encoding="utf-8")

        class Passes(ClaudeClipPublisher):
            def __init__(self, r):
                super().__init__(r, probe=lambda p: {"width": 1080, "height": 1920, "seconds": 45.0},
                                 evaluator=type("E", (), {"evaluate": lambda self, t: {"scores": {"claim_safety": 5}}})())

        original, tool.ClaudeClipPublisher = tool.ClaudeClipPublisher, Passes
        self.addCleanup(setattr, tool, "ClaudeClipPublisher", original)
        self.clips = self.root / "content" / "claude_clips"

    def post(self):
        """What the publisher does: the clip leaves the queue and its record keeps the post ids."""
        meta_path = next((self.clips / "ready").glob("*.json"))
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        (self.clips / "published").mkdir(exist_ok=True)
        record = dict(meta, platforms={"facebook": {"status": "ok", "url": "111"}, "instagram": {"status": "ok", "url": "222"}})
        (self.clips / "published" / meta_path.name).write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        for path in (self.clips / "ready").glob("*-game-*"):
            path.unlink()

    def test_one_clip_waits_and_the_next_turn_uses_the_votes_under_the_last_one(self):
        tool.queue(self.root, renderer=fake_render)
        tool.queue(self.root, renderer=fake_render)
        self.assertEqual(1, len(list((self.clips / "ready").glob("*.mp4"))))
        self.assertEqual(0, tool.load_state(self.root)["match"]["turn"])
        self.post()
        votes = count_votes.count(self.root, {"facebook": lambda i: [("fb:1", "E5")], "instagram": lambda i: [("ig:x", "e5"), ("ig:y", "ดีจัง")]})
        self.assertEqual([[4, 4, 2]], votes["votes"])
        self.assertNotIn("ig:x", json.dumps(votes))
        tool.queue(self.root, votes=votes, renderer=fake_render)
        state = tool.load_state(self.root)["match"]
        self.assertEqual(1, state["turn"])
        self.assertIn([4, 4, 0], state["board"])

    def test_a_clip_that_cannot_be_made_does_not_move_the_match(self):
        def broken(brief, out):
            raise RuntimeError("no renderer")

        tool.queue(self.root, renderer=broken, notify=lambda m: None)
        self.assertIsNone(tool.load_state(self.root)["match"])

    def test_votes_for_an_older_clip_are_ignored_and_one_platform_failing_is_not_fatal(self):
        tool.queue(self.root, renderer=fake_render)
        self.post()

        def down(object_id):
            raise RuntimeError("token")

        votes = count_votes.count(self.root, {"facebook": down, "instagram": lambda i: [("ig:x", "A1")]})
        self.assertEqual([[0, 0, 1]], votes["votes"])
        brief, state = tool.next_turn(self.root, {"clip": "something-else", "votes": [[0, 0, 5]]})
        self.assertIn("ยังไม่มีใครเลือกช่อง", brief["beats"][1]["narration"])


class RenderPropsTests(unittest.TestCase):
    def test_subtitles_never_cut_inside_a_thai_word(self):
        text = "เกมกระดานนี้ AI เป็นคนคิดขึ้นเอง ลองดูว่า คุณจะเล่นชนะไหม"
        parts = tool.phrases(text, 6.0)
        self.assertEqual(text, " ".join(p["text"] for p in parts))
        self.assertAlmostEqual(6.0, parts[-1]["end"])

    def test_each_scene_carries_its_pieces_and_moves_get_time(self):
        state, happened = match.take_turn(match.new_match([game()]))
        brief = game_clip.build_brief(state, happened)
        props = tool.build_props(brief, [{"seconds": 2.0, "words": [], "file": None} for _ in brief["beats"]])
        self.assertTrue(all("pieces" in b for b in props["beats"]))
        self.assertTrue(all(b["duration"] >= 135 for b in props["beats"] if b["scene"] == "move"))
        self.assertEqual(props["durationInFrames"], sum(b["duration"] for b in props["beats"]))

    def test_only_reviewed_games_are_exported(self):
        rules = game()["rules"]
        world = {"beings": [{"id": "b1", "name": "ทิศ"}], "games": [{"id": i, "who": "b1", "name": "ก", "rules": rules, "report": {"score": 9}, "date": "d"}
                                                                   for i in ("w001", "w002")]}
        out = world_page.public_games(world, {"being:b1", "world:w001"})
        self.assertEqual([("w001", "ทิศ")], [(x["id"], x["by"]) for x in out])


if __name__ == "__main__":
    unittest.main()
