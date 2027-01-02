"""The daily clip about the public match (brain/match.py): the rules on the first day, then one turn a day.

Owner, 2027-01-02: the ink clips made no sense. So nothing here is written by a model: the words come from the game's own rules
and the moves that were really made, and the picture is the board. The games come from public/nimit/games.json, which holds only
what already passed the public window's review.
"""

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


def winning_cells(game, board, cell, side):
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


def example(state):
    """A square a viewer could really choose now (the middle-most free one)."""
    from brain.match import cell_name, legal

    r = state["rules"]
    options = legal(state) if state["status"] == "playing" else []
    middle = lambda c: (abs(c[0] - (r["w"] - 1) / 2) + abs(c[1] - (r["h"] - 1) / 2), c[1], c[0])
    return cell_name(min(options, key=middle)) if options else "B2"


def _beats(state, happened):
    """[{scene, heading, narration, ...}] for today's clip; `happened` is empty on the first day of a match."""
    from brain.match import cell_name

    rules, rival = state["rules"], state["opponent"]
    ask = f"พิมพ์ช่องในคอมเมนต์ เช่น {example(state)} ช่องที่ได้เสียงมากที่สุด จะถูกวางในตาหน้า"
    if not happened:
        maker = "ฉันคิดเอง" if state["maker"] == "นิมิต" else f"“{state['maker']}” AI ในโลกจำลองของฉันคิดเอง"
        beats = [{"scene": "board", "heading": "มาแข่งกับ AI", "narration": f"มาแข่งกับ AI กัน คนดูทุกคนคือ ทีมสีส้ม ส่วน {rival} คือทีมสีฟ้า เกมนี้ {maker}"},
                 {"scene": "goal", "heading": "วิธีชนะ", "narration": goal_sentence(rules) + (" ช่องสีดำวางไม่ได้" if rules.get("blocked") else "")}]
        beats += [{"scene": scene, "heading": heading, "narration": say} for scene, heading, say in extras(rules)]
        beats.append({"scene": "board", "heading": "คุณเดินก่อน", "narration": ask, "min_seconds": 6})
        return beats
    beats, before = [{"scene": "board", "heading": f"ตาที่ {state['turn']}", "narration": f"เกมระหว่างคนดูกับ {rival} ตาที่ {state['turn']}", "pieces": happened[0].get("before", [])}], None
    for m in happened:
        spot, flips = cell_name(m["cell"]), len(m["flipped"])
        if m["side"] == 0:
            heading = f"คนดูวาง {spot}" if m["voices"] else f"{state['stand_in']} เดินแทน"
            say = f"คนดูเลือกช่อง {spot} ได้ {m['voices']} เสียง" if m["voices"] else f"ยังไม่มีใครเลือกช่อง {state['stand_in']} เลยเดินแทนคนดู ที่ช่อง {spot}"
        else:
            heading, say = f"{rival} วาง {spot}", f"{rival} ตอบที่ช่อง {spot}"
        if flips:
            say += f" แล้วหนีบ{'เปลี่ยนสี' if rules['capture'] == 'flip' else 'เอาออก'} ได้ {flips} ตัว"
        beats.append({"scene": "move", "heading": heading, "narration": say, "move": {k: m[k] for k in ("side", "cell", "flipped", "board")}, "min_seconds": 4.5})
    if state["status"] == "over":
        winner = state["winner"]
        name = "เสมอกัน" if winner == "draw" else "คนดูชนะ" if winner == 0 else f"{rival} ชนะ"
        beats.append({"scene": "win", "heading": name, "narration": f"จบเกมแล้ว {name} เกมใหม่จะเริ่มในคลิปหน้า คุณอยากแก้มือไหม", "min_seconds": 6})
    else:
        beats.append({"scene": "board", "heading": "ตาคุณแล้ว", "narration": ask, "min_seconds": 6})
    return beats


def build_brief(state, happened=()):
    """Everything the renderer and the publisher need for today's clip of this match."""
    rules, name, rival = state["rules"], state["name"].split(" (")[0], state["opponent"]
    happened = list(happened)
    if happened:   # what the board looked like before today's first move
        first = happened[0]
        board = {(x, y): s for x, y, s in first["board"]}
        board.pop(tuple(first["cell"]), None)
        for x, y in first["flipped"]:
            board[(x, y)] = 1 - first["side"]
        happened[0] = dict(first, before=[[x, y, s] for (x, y), s in sorted(board.items())])
    beats = _beats(state, happened)
    for i, beat in enumerate(beats):   # every scene knows which pieces are already on the board
        if "pieces" not in beat:
            done = [b["move"]["board"] for b in beats[:i] if "move" in b]
            beat["pieces"] = done[-1] if done else (happened[0]["before"] if happened else state["board"])
    over = state["status"] == "over"
    title = (f"คนดู vs {rival}: เกม{name}" + ("" if not happened else f" ตาที่ {state['turn']}"))[:100]
    ask = "เกมใหม่เริ่มในคลิปหน้า" if over else f"พิมพ์ช่องในคอมเมนต์ (เช่น {example(state)}) ช่องที่ได้เสียงมากที่สุดจะถูกวางในตาหน้า"
    caption = f"{ask}\n\nคนดู (สีส้ม) แข่งกับ {rival} (สีฟ้า) ซึ่งเป็น AI ในโลกจำลองของนิมิต\nกติกา: {goal_sentence(rules)}\n\n{DISCLOSURE_TH}"
    return {"game": state["game"], "turn": state["turn"], "name": name, "title": title, "caption": caption, "beats": beats,
            "board": {"w": rules["w"], "h": rules["h"], "blocked": rules.get("blocked") or []}, "shape": rules.get("shape") or [], "goal": rules["goal"],
            "k": rules.get("k") or 0, "line": state["line"], "sources": [PAGE]}
