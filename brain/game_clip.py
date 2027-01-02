"""A daily clip anyone can follow: a game invented in Nimit's world, explained in short sentences and played move by move.

Owner, 2027-01-02: the ink clips made no sense. So nothing here is written by a model: the words come from the game's own
rules, the picture is the board, and a real game between two simple computer players is replayed on it. The games come from
public/nimit/games.json, which holds only what already passed the public window's review.
"""

import random

from brain import world_games
from brain.identity_disclosure import DISCLOSURE_TH

PAGE = "https://pongsatornm1991-droid.github.io/AION/"
SIDES = ("สีส้ม", "สีฟ้า")
MAX_EXTRAS = 3


def extras(rules):
    """[(scene, heading, spoken sentence)] for every rule beyond "take turns and reach the goal"."""
    out = []
    if rules.get("gravity"):
        out.append(("gravity", "หมากตกลงล่าง", "เลือกคอลัมน์ แล้วหมากจะตกลงไปอยู่ล่างสุด"))
    if rules.get("capture") == "flip":
        out.append(("flip", "หนีบแล้วเปลี่ยนสี", "ถ้าคุณหนีบ หมากอีกฝ่ายไว้ตรงกลาง หมากนั้นจะกลายเป็นสีของคุณ"))
    if rules.get("capture") == "remove":
        out.append(("remove", "หนีบแล้วเอาออก", "ถ้าคุณหนีบ หมากอีกฝ่ายไว้ตรงกลาง หมากนั้นจะถูกเอาออกจากกระดาน"))
    if rules.get("wrap"):
        out.append(("wrap", "ขอบต่อถึงกัน", "ขอบกระดานต่อถึงกัน ซ้ายสุดอยู่ติดกับขวาสุด และบนสุดติดกับล่างสุด"))
    if rules.get("no_adjacent"):
        out.append(("adjacent", "ห้ามวางชิดกันเอง", "ห้ามวางติดกับหมากของตัวเอง ทั้งแนวตั้งและแนวนอน"))
    return out


def goal_sentence(rules):
    turn = "ผลัดกันวางหมากครั้งละสองตัว ยกเว้นตาแรก" if rules.get("per_turn") == 2 else "ผลัดกันวางหมากทีละตัว"
    end = "แพ้" if rules.get("misere") else "ชนะ"
    goal = {"line": f"ใครเรียงติดกันครบ {rules.get('k')} ตัวก่อน {end}", "shape": f"ใครเรียงได้ เป็นรูปนี้ก่อน หมุนหรือกลับด้านก็ได้ {end}",
            "most": "เมื่อวางต่อไม่ได้แล้ว ใครมีหมากมากกว่า ชนะ", "last": "ใครถึงตาแล้วไม่มีช่องให้วาง แพ้"}[rules["goal"]]
    return f"{turn}  {goal}"


def explainable(rules):
    """A viewer can hold it in their head. (Connecting games need a special idea of "next to", so they are left out.)"""
    return rules.get("goal") in ("line", "shape", "most", "last") and len(extras(rules)) <= MAX_EXTRAS


def _winning_cells(game, board, cell, side):
    r = game.r
    if r["goal"] == "shape":
        for shape in game.shapes:
            spots = [game.at(cell[0] + dx, cell[1] + dy) for dx, dy in shape]
            if None not in spots and len(set(spots)) == len(spots) and all(board.get(p) == side for p in spots):
                return spots
    if r["goal"] == "line":
        for dx, dy in world_games.DIRS:
            cells = [cell]
            for sign in (1, -1):
                x, y = cell
                while len(cells) < r["k"]:
                    x, y = x + dx * sign, y + dy * sign
                    p = game.at(x, y)
                    if not p or p in cells or board.get(p) != side:
                        break
                    cells.append(p)
            if len(cells) >= r["k"]:
                return cells
    return []


def _spread(cells):
    return max((max(c[i] for c in cells) - min(c[i] for c in cells) for i in (0, 1)), default=0)


def play(rules, seed):
    """One whole game between greedy players, move by move; None if nobody wins."""
    game, rng = world_games.Game(rules), random.Random(seed)
    flat = world_games.Game(dict(rules, wrap=False))
    board, side, turns, moves, across = {}, 0, 0, [], 0
    while len(moves) < 40:
        for _ in range(1 if turns == 0 else rules["per_turn"]):
            options = game.moves(board, side)
            winner, line = None, []
            if not options:
                if rules["goal"] == "last":
                    winner = 1 - side
                elif rules["goal"] == "most":
                    mine = sum(1 for p in board.values() if p == 0)
                    if mine * 2 != len(board):
                        winner = 0 if mine * 2 > len(board) else 1
                        line = [c for c, p in board.items() if p == winner]
                if winner is None:
                    return None
                return {"moves": moves, "winner": winner, "line": [list(c) for c in line], "across": across}
            cell = game.choose(board, side, options, True, rng)
            hidden = sorted(game.captured(board, cell, side)) != sorted(flat.captured(board, cell, side))
            hit = game.play(board, cell, side)
            across += hidden
            moves.append({"cell": list(cell), "side": side, "flipped": [list(c) for c in hit], "board": [[x, y, p] for (x, y), p in sorted(board.items())]})
            winner = game.winner_after(board, cell, hit, side)
            if winner is not None:
                for spot in [cell] + hit:
                    line = _winning_cells(game, board, spot, winner)
                    if line:
                        break
                across += bool(line) and _spread(line) > 5
                return {"moves": moves, "winner": winner, "line": [list(c) for c in line], "across": across}
        side, turns = 1 - side, turns + 1
    return None


def best_replay(rules, tries=250):
    """The game that is nicest to watch: not too short or long, shows the capture, and needs no trick across the edges."""
    best, top = None, None
    for seed in range(tries):
        g = play(rules, seed)
        if not g or not 7 <= len(g["moves"]) <= 24:
            continue
        flips = sum(1 for m in g["moves"] if m["flipped"])
        value = -abs(len(g["moves"]) - 12) + 3 * min(flips, 3) - 20 * g["across"] - (15 if rules["capture"] != "none" and not flips else 0)
        if top is None or value > top:
            best, top = g, value
    return best


def build_brief(games, featured=()):
    """The next game to show, or None. Easiest rules first, then the best test score."""
    waiting = [g for g in games if g.get("id") not in set(featured) and explainable(world_games.validate(g["rules"]))]
    for game in sorted(waiting, key=lambda g: (len(extras(g["rules"])), -g.get("score", 0), g["id"])):
        rules = world_games.validate(game["rules"])
        replay = best_replay(rules)
        if not replay:
            continue
        who = str(game.get("by") or "AI")
        maker = "เกมนี้ฉันคิดเองในโลกจำลองของฉัน" if who == "นิมิต" else f"เกมนี้ “{who}” AI อีกตัวในโลกจำลองของฉันเป็นคนคิด"
        reason = {"line": "เรียงได้ครบก่อน", "shape": "เรียงได้ครบรูปก่อน", "most": "มีหมากมากกว่า", "last": "อีกฝ่ายไม่มีช่องให้วางแล้ว"}[rules["goal"]]
        winner = SIDES[replay["winner"]]
        beats = [{"scene": "hook", "heading": "เกมนี้ AI คิดเอง", "narration": "เกมกระดานนี้ AI เป็นคนคิดขึ้นเอง ลองดูว่า คุณจะเล่นชนะไหม"},
                 {"scene": "goal", "heading": "วิธีชนะ", "narration": goal_sentence(rules)}]
        beats += [{"scene": scene, "heading": heading, "narration": say} for scene, heading, say in extras(rules)]
        if rules.get("blocked"):
            beats[1]["narration"] += " ช่องสีดำวางไม่ได้"
        beats += [{"scene": "play", "heading": "ลองเล่นให้ดู", "narration": "มาดูคอมพิวเตอร์ สองฝั่งลองเล่นกัน สีส้มเริ่มก่อน", "min_seconds": len(replay["moves"]) * 0.9 + 1.5},
                  {"scene": "win", "heading": f"{winner}ชนะ", "narration": f"{winner}ชนะ เพราะ{reason}"},
                  {"scene": "ask", "heading": "ตาคุณแล้ว", "narration": f"{maker} ถ้าคุณได้เริ่มก่อน จะวางช่องไหน"}]
        title = f"เกมที่ AI คิดเอง: {game['name']}"[:100]
        caption = f"{maker} ถ้าคุณได้เริ่มก่อน จะวางช่องไหน?\n\nกติกา: {goal_sentence(rules)}\n\n{DISCLOSURE_TH}"
        return {"id": f"game-{game['id']}", "game": game["id"], "name": game["name"], "title": title, "caption": caption, "beats": beats,
                "board": {"w": rules["w"], "h": rules["h"], "blocked": rules.get("blocked") or []}, "shape": rules.get("shape") or [], "goal": rules["goal"],
                "k": rules.get("k") or 0, "replay": replay, "sources": [PAGE]}
    return None
