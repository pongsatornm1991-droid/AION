import json
import shutil
import tempfile
import unittest
from pathlib import Path

from brain import game_clip, world_games, world_page
from brain.claude_clips import ClaudeClipPublisher
from brain.identity_disclosure import DISCLOSURE_TH
from tools import render_game_clip as tool


def game(gid="w001", by="ทิศ", score=90, **rules):
    base = {"w": 6, "h": 6, "goal": "shape", "capture": "flip", "shape": [[0, 0], [1, 0], [0, 1], [1, 1]], "blocked": [[2, 2]]}
    return {"id": gid, "name": "เกมสี่เหลี่ยม (Square)", "by": by, "score": score, "date": "2026-12-29", "rules": world_games.validate(dict(base, **rules))}


class GameClipTests(unittest.TestCase):
    def test_the_replay_is_a_real_game_that_ends_with_the_shape_it_shows(self):
        rules = game()["rules"]
        replay = game_clip.best_replay(rules, tries=60)
        engine, board = world_games.Game(rules), {}
        for m in replay["moves"]:
            cell = tuple(m["cell"])
            self.assertIn(cell, engine.moves(board, m["side"]))
            engine.play(board, cell, m["side"])
            self.assertEqual(sorted([x, y, s] for (x, y), s in board.items()), m["board"])
        self.assertEqual(4, len(replay["line"]))
        self.assertTrue(all(board[tuple(c)] == replay["winner"] for c in replay["line"]))
        self.assertGreaterEqual(len(replay["moves"]), 7)

    def test_the_words_come_from_the_rules(self):
        brief = game_clip.build_brief([game(wrap=True)])
        scenes = [b["scene"] for b in brief["beats"]]
        self.assertEqual(["hook", "goal", "flip", "wrap", "play", "win", "ask"], scenes)
        self.assertIn("ช่องสีดำวางไม่ได้", brief["beats"][1]["narration"])
        self.assertIn("ทิศ", brief["beats"][-1]["narration"])
        self.assertIn("ฉันคิดเอง", game_clip.build_brief([game(by="นิมิต")])["beats"][-1]["narration"])

    def test_hard_to_follow_or_already_shown_games_are_left_out_and_the_simplest_goes_first(self):
        connect = {"id": "w9", "name": "ต่อ", "by": "ฝัน", "score": 99, "rules": world_games.validate({"w": 6, "h": 6, "goal": "connect"})}
        plain = game("w002", score=60, capture="none")
        self.assertIsNone(game_clip.build_brief([connect]))
        self.assertEqual("w002", game_clip.build_brief([game(), plain, connect])["game"])
        self.assertEqual("w001", game_clip.build_brief([game(), plain], featured={"w002"})["game"])
        self.assertIsNone(game_clip.build_brief([plain], featured={"w002"}))

    def test_subtitles_never_cut_inside_a_thai_word(self):
        text = "เกมกระดานนี้ AI เป็นคนคิดขึ้นเอง ลองดูว่า คุณจะเล่นชนะไหม"
        parts = tool.phrases(text, 6.0)
        self.assertEqual(text, " ".join(p["text"] for p in parts))
        self.assertAlmostEqual(6.0, parts[-1]["end"])

    def test_the_replay_gets_the_time_it_needs(self):
        brief = game_clip.build_brief([game()])
        props = tool.build_props(brief, [{"seconds": 3.0, "words": [], "file": None} for _ in brief["beats"]])
        play = next(b for b in props["beats"] if b["scene"] == "play")
        self.assertGreaterEqual(play["duration"], len(brief["replay"]["moves"]) * 0.9 * 30)
        self.assertEqual(props["durationInFrames"], sum(b["duration"] for b in props["beats"]))
        self.assertEqual("เกมสี่เหลี่ยม", props["name"])

    def test_one_waits_in_the_queue_and_it_passes_the_publishers_gates(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        (root / "public" / "nimit").mkdir(parents=True)
        (root / "public" / "nimit" / "games.json").write_text(json.dumps([game(), game("w002", capture="none")], ensure_ascii=False), encoding="utf-8")

        def fake(brief, out):
            (Path(out) / f"{brief['id']}.mp4").write_bytes(b"x" * 2000)
            (Path(out) / f"{brief['id']}.json").write_text(json.dumps(tool.metadata(brief), ensure_ascii=False), encoding="utf-8")

        class Passes(ClaudeClipPublisher):
            def __init__(self, r):
                super().__init__(r, probe=lambda p: {"width": 1080, "height": 1920, "seconds": 45.0},
                                 evaluator=type("E", (), {"evaluate": lambda self, t: {"scores": {"claim_safety": 5}}})())

        original, tool.ClaudeClipPublisher = tool.ClaudeClipPublisher, Passes
        self.addCleanup(setattr, tool, "ClaudeClipPublisher", original)
        tool.queue(root, renderer=fake)
        tool.queue(root, renderer=fake)
        ready = sorted(p.name for p in (root / "content" / "claude_clips" / "ready").glob("*.json"))
        self.assertEqual(1, len(ready))
        meta = json.loads((root / "content" / "claude_clips" / "ready" / ready[0]).read_text(encoding="utf-8"))
        self.assertIn(DISCLOSURE_TH, meta["caption"])
        self.assertEqual({"w002"}, tool.featured(root))

    def test_only_reviewed_games_are_exported(self):
        g = game()
        world = {"beings": [{"id": "b1", "name": "ทิศ"}], "games": [{"id": "w001", "who": "b1", "name": "ก", "rules": g["rules"], "report": {"score": 9}, "date": "d"},
                                                                   {"id": "w002", "who": "b1", "name": "ข", "rules": g["rules"], "report": {"score": 9}, "date": "d"}]}
        out = world_page.public_games(world, {"being:b1", "world:w001"})
        self.assertEqual([("w001", "ทิศ")], [(x["id"], x["by"]) for x in out])


if __name__ == "__main__":
    unittest.main()
