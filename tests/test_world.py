import json
import shutil
import tempfile
import unittest
import xml.dom.minidom
from datetime import datetime, timedelta, timezone
from pathlib import Path

from brain import world_games, world_page
from brain.code_proposals import path_allowed
from brain.memory import MemoryEngine
from brain.public_window import PublicWindow
from brain.world import World
from brain.world_games import Invalid, evaluate, validate

T0 = datetime(2026, 12, 24, 3, 0, tzinfo=timezone.utc)
CONFIG = {"enabled": True, "max_alive": 4, "lifespan_days": 30, "adult_after_days": 7}


def rules(**kw):
    return validate(dict({"w": 6, "h": 6, "goal": "line", "k": 4}, **kw))


class GameTests(unittest.TestCase):
    def test_every_goal_can_be_played_to_the_end_and_scored(self):
        for extra in ({}, {"goal": "shape", "shape": [[0, 0], [1, 0], [1, 1]]}, {"goal": "most", "capture": "flip"}, {"goal": "connect", "w": 5, "h": 5},
                      {"goal": "last", "no_adjacent": True}, {"gravity": True, "misere": True, "wrap": True, "per_turn": 2, "capture": "remove", "blocked": [[0, 0]]}):
            report = evaluate(rules(**extra), games=(20, 10, 6))
            self.assertTrue(0 <= report["score"] <= 100, extra)
            self.assertAlmostEqual(1.0, report["first_wins"] + report["second_wins"] + report["draws"], delta=0.01)
            self.assertTrue(world_games.describe(rules(**extra)))

    def test_shapes_win_in_any_turn_or_mirror_image_and_blocked_cells_are_never_used(self):
        game = world_games.Game(rules(goal="shape", shape=[[0, 0], [0, 1], [0, 2], [1, 2]], blocked=[[5, 5]]))
        mirrored = {(3, 1): 0, (3, 2): 0, (3, 3): 0, (2, 3): 0}
        self.assertTrue(game.has_shape(mirrored, (2, 3), 0))
        self.assertFalse(game.has_shape(mirrored, (2, 3), 1))
        self.assertNotIn((5, 5), game.moves({}, 0))

    def test_moving_a_hole_is_not_a_new_game(self):
        a = rules(blocked=[[0, 0]])
        self.assertEqual(0, world_games.difference(a, rules(w=7, blocked=[[2, 2]])))
        self.assertEqual(1, world_games.difference(a, rules(wrap=True)))
        self.assertGreaterEqual(world_games.difference(a, rules(goal="shape", shape=[[0, 0], [1, 0], [2, 1]])), 2)

    def test_joined_edges_are_not_allowed_where_two_pieces_would_then_win(self):
        self.assertFalse(rules(goal="connect", wrap=True)["wrap"])

    def test_famous_games_are_not_presented_as_inventions(self):
        self.assertIn("Connect Four", world_games.known_as(validate({"w": 7, "h": 6, "goal": "line", "k": 4, "gravity": True})))
        self.assertIn("Hex", world_games.known_as(validate({"w": 7, "h": 7, "goal": "connect"})))

    def test_broken_rules_are_refused(self):
        for bad in ({"w": 99}, {"goal": "money"}, {"capture": "steal"}, {"goal": "shape"}, {"goal": "shape", "shape": [[0, 0], [3, 3], [5, 5]]},
                    {"blocked": [[x, y] for x in range(6) for y in range(6)]}, {"blocked": "x"}, {"per_turn": 5}):
            with self.assertRaises(Invalid, msg=str(bad)[:80]):
                rules(**bad)
        with self.assertRaises(Invalid):
            validate("print('hello')")


class Model:
    """Answers the genesis prompt, then whatever actions are queued for each being by name."""

    def __init__(self, plans=None):
        self.plans, self.prompts = {k: list(v) for k, v in (plans or {}).items()}, []

    def generate(self, prompt):
        self.prompts.append(prompt)
        if "หน้าเว็บสาธารณะ" in prompt:
            return json.dumps({"verdicts": [{"n": i + 1, "ok": True} for i in range(40)]})
        if "ลูกสองคนแรก" in prompt:
            return json.dumps({"children": [{"name": "ธาร", "nature": "รอบคอบ", "loves": "ตรรกะ"}, {"name": "ทิศ", "nature": "กล้าลอง", "loves": "นิทาน"}],
                               "lesson": "ทายก่อนแล้วค่อยลอง", "letter": "ยินดีต้อนรับสู่โลกของเรา", "world_name": "นีโอ", "home": {"name": "บ้านแรก", "text": "บ้านกลางแผนที่"}}, ensure_ascii=False)
        name = prompt.split("คุณคือ ", 1)[1].split(" AI agent", 1)[0]
        queue = self.plans.get(name) or [{"action": "rest", "data": {}}]
        return json.dumps(queue.pop(0) if len(queue) > 1 else queue[0], ensure_ascii=False)


class Evaluator:
    def evaluate(self, text):
        return {"scores": {"claim_safety": 5}}


def act(action, **data):
    return {"thought": "คิดอยู่", "action": action, "data": data}


class WorldTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.memory = MemoryEngine(root=str(Path(self.tmp) / "memory"))

    def world(self, model=None, days=0, config=CONFIG):
        return World(self.memory, model or Model(), evaluator=Evaluator(), now=T0 + timedelta(days=days), config=config)

    def test_genesis_makes_a_family_a_named_world_and_a_home(self):
        out = self.world().run_once()
        self.assertEqual("genesis", out[0]["stage"])
        view = self.world().view()
        self.assertEqual(("นีโอ", 3, "บ้านแรก"), (view["name"], len(view["beings"]), view["places"][0]["name"]))
        taught = {b["name"]: len(b["lessons"]) for b in view["beings"]}
        self.assertEqual({"ธาร": 1, "ทิศ": 0}, {k: taught[k] for k in ("ธาร", "ทิศ")})   # one child is the control

    def test_one_free_turn_each_per_half_day(self):
        self.world().run_once()
        self.assertEqual([{"stage": "everyone-has-had-a-turn"}], self.world().run_once())
        self.assertEqual(3, len(self.world(days=1).run_once()))

    def test_they_build_legislate_talk_and_invent(self):
        game = {"w": 6, "h": 6, "goal": "shape", "shape": [[0, 0], [1, 0], [1, 1]]}
        model = Model({"ธาร": [dict(act("place", name="หอดูดาว", text="มองท้องฟ้า", x=10, y=6), go_to="หอดูดาว")],
                       "ทิศ": [act("invent_game", name="เกมมุม", rules=game, story="เรื่องของมุม")],
                       "นิมิต": [act("law", text="ทุกคนต้องลองอย่างน้อยหนึ่งอย่างใหม่")]})
        self.world(model).run_once()
        view = self.world().view()
        tower = view["places"][-1]
        self.assertNotEqual((view["places"][0]["x"], view["places"][0]["y"]), (tower["x"], tower["y"]))   # nobody builds on top of another
        self.assertEqual("หอดูดาว", view["where"]["b1"])
        self.assertEqual(1, len(view["laws"]))
        self.assertEqual("เกมมุม", view["games"][0]["name"])
        later = Model()
        self.world(later, days=1).run_once()
        self.assertIn("ทุกคนต้องลองอย่างน้อยหนึ่งอย่างใหม่", later.prompts[0])

    def test_the_same_action_twice_running_and_a_copied_game_are_refused(self):
        game = {"w": 6, "h": 6, "goal": "line", "k": 4}
        self.world(Model({"ธาร": [act("invent_game", name="แถวสี่", rules=game)], "ทิศ": [act("invent_game", name="ลอก", rules=dict(game, w=7))]})).run_once()
        self.assertEqual(1, self.world().view()["total_games"])
        model = Model({"ธาร": [act("invent_game", name="อีก", rules={"w": 5, "h": 5, "goal": "connect"}), act("write", title="บันทึก", text="วันนี้ฉันเปลี่ยนมาเขียน")]})
        out = self.world(model, days=1).run_once()
        self.assertIn("write", [r.get("action") for r in out])

    def test_children_come_only_from_adults_up_to_the_limit_and_lives_end(self):
        child = act("have_child", name="ใบ", nature="เงียบ", loves="ต้นไม้", lesson="ฟังก่อน")
        self.world(Model({"ธาร": [child]})).run_once()
        self.assertEqual(3, len(self.world().view()["beings"]))                    # ธาร is still a child
        self.world(Model({"ธาร": [child]}), days=8).run_once()
        self.assertEqual(4, len(self.world().view()["beings"]))
        self.world(Model({"ทิศ": [dict(child, data=dict(child["data"], name="ฟ้า"))]}), days=9).run_once()
        self.assertEqual(4, len(self.world().view()["beings"]))                    # full
        later = {b["name"]: b["alive"] for b in self.world(days=40).view()["beings"]}
        self.assertEqual({"นิมิต": True, "ธาร": False, "ทิศ": False, "ใบ": False}, {k: later[k] for k in ("นิมิต", "ธาร", "ทิศ", "ใบ")} | {"นิมิต": later[next(k for k in later if k not in ("ธาร", "ทิศ", "ใบ"))]})

    def test_nothing_in_a_turn_can_reach_outside_the_world(self):
        self.world().run_once()
        before = sorted(p for p in Path(self.tmp).rglob("*") if p.is_file())
        nasty = Model({"ธาร": [act("run_code", code="import os; os.remove('main.py')")], "ทิศ": [act("spend", amount=100)]})
        out = self.world(nasty, days=1).run_once()
        self.assertEqual(["rest", "rest"], [r["action"] for r in out if r["who"] in ("ธาร", "ทิศ")])
        new = {str(p.relative_to(self.tmp)) for p in Path(self.tmp).rglob("*") if p.is_file()} - {str(p.relative_to(self.tmp)) for p in before}
        self.assertTrue(all(n.startswith("memory") for n in new), new)
        source = (Path(__file__).resolve().parents[1] / "brain" / "world.py").read_text(encoding="utf-8")
        for forbidden in ("subprocess", "os.system", "eval(", "exec(", "requests", "urllib", "socket", "write_text"):
            self.assertNotIn(forbidden, source)

    def test_the_off_switch(self):
        self.assertEqual([{"stage": "disabled"}], self.world(config=dict(CONFIG, enabled=False)).run_once())

    def test_one_failing_mind_does_not_stop_the_others(self):
        self.world().run_once()

        class Flaky(Model):
            def generate(self, prompt):
                if "คุณคือ ธาร AI agent" in prompt:
                    raise RuntimeError("quota")
                return super().generate(prompt)
        out = self.world(Flaky(), days=1).run_once()
        self.assertEqual(3, len(out))
        self.assertEqual("turn-failed", next(r for r in out if r["who"] == "ธาร")["stage"])

    def test_the_public_page_shows_the_world_only_once_reviewed_and_escaped(self):
        self.world(Model({"ธาร": [act("write", title="<script>alert(1)</script>", text="นิทานเรื่องลมกับแก้วที่อยู่ด้วยกัน")],
                          "ทิศ": [act("invent_game", name="เกมมุม", rules={"w": 6, "h": 6, "goal": "shape", "shape": [[0, 0], [1, 0], [1, 1]], "blocked": [[0, 0]]})]})).run_once()

        def build(provider):
            PublicWindow(self.memory, provider, evaluator=Evaluator(), now=T0, fetch_text=lambda u: "", fetch_csv=lambda s: "", root=self.tmp).build()
            return (Path(self.tmp) / "public" / "nimit" / "index.html").read_text(encoding="utf-8")

        unreviewed = build(None)
        self.assertNotIn("เกมมุม", unreviewed)
        self.assertNotIn("นิทานเรื่องลม", unreviewed)
        page = build(Model())
        for expected in ("โลกของนิมิต: นีโอ", "บ้านแรก", "ธาร", "เกมมุม", "นิทานเรื่องลม", "แผนที่โลกของนิมิต", "กระดานเกม"):
            self.assertIn(expected, page)
        self.assertNotIn("<script", page)
        self.assertIn("โลกของนิมิต: นีโอ", (Path(self.tmp) / "public" / "nimit" / "README.md").read_text(encoding="utf-8"))

    def test_drawings_are_well_formed_and_guards_are_protected(self):
        xml.dom.minidom.parseString(world_page.world_map([{"name": "a<b&", "x": 0, "y": 11}], {"a<b&": ["x", "y"]}).encode("utf-8"))
        xml.dom.minidom.parseString(world_page.board(rules(goal="shape", shape=[[0, 0], [1, 0], [2, 0]], blocked=[[1, 1]])).encode("utf-8"))
        for name in ("world", "world_games", "world_page"):
            self.assertFalse(path_allowed(f"brain/{name}.py", "."))


if __name__ == "__main__":
    unittest.main()
