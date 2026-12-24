"""Board games invented as DATA, tested by code: rules in, thousands of moves played, a score out.

A game is two players taking turns placing pieces on a grid, with options. Code plays it with random players and with a simple
greedy player and measures what makes a game worth playing: neither side favoured, few draws, skill beating luck, and games
long enough to matter. Rule sets that are already famous are named as such, so nothing old is presented as invented.
"""

import random

GOALS = ("line", "shape", "most", "connect", "last")
CAPTURES = ("none", "flip", "remove")
DIRS = ((1, 0), (0, 1), (1, 1), (1, -1))
ALL8 = DIRS + tuple((-a, -b) for a, b in DIRS)
HEX = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, -1), (-1, 1))
RULE_HELP = (
    "เกมคือผู้เล่นสองฝ่ายผลัดกันวางหมากบนตาราง เลือกกติกาได้: w,h = 3-8 · goal = line (เรียง k ตัว) | most (กระดานเต็มแล้วใครมีหมากมากกว่า) | "
    "connect (ฝ่ายแรกต่อซ้ายถึงขวา ฝ่ายสองต่อบนถึงล่าง ตารางแบบหกเหลี่ยม) | last (ใครวางไม่ได้ก่อนแพ้) | shape (เรียงให้ได้รูปทรงที่คุณออกแบบเอง หมุนหรือกลับด้านได้) · k = 3-6 (ใช้กับ line) · "
    "shape = รายการช่อง 3-6 ช่องที่ติดกัน เช่น [[0,0],[1,0],[1,1]] (ใช้กับ goal shape) · blocked = รายการช่องที่ปิดตาย เพื่อออกแบบรูปกระดานของคุณเอง เช่น [[0,0],[2,2]] · "
    "capture = none | flip (หนีบแล้วพลิกเป็นของเรา) | remove (หนีบแล้วเอาออก) · gravity = true/false (หมากตกลงล่างสุดของคอลัมน์) · "
    "per_turn = 1 หรือ 2 (ตาแรกสุดวางตัวเดียว) · misere = true (เรียงครบแล้วแพ้) · wrap = true (ขอบซ้ายขวาบนล่างต่อกัน) · "
    "no_adjacent = true (ห้ามวางติดหมากตัวเองแนวตั้งแนวนอน)"
)


class Invalid(ValueError):
    pass


def validate(rules):
    if not isinstance(rules, dict):
        raise Invalid("rules ต้องเป็น object")

    def integer(key, lo, hi, default=None):
        value = rules.get(key, default)
        if not isinstance(value, int) or isinstance(value, bool) or not lo <= value <= hi:
            raise Invalid(f"{key} ต้องเป็นจำนวนเต็ม {lo}-{hi}")
        return value

    w, h = integer("w", 3, 8), integer("h", 3, 8)
    goal, capture = rules.get("goal"), rules.get("capture", "none")
    if goal not in GOALS:
        raise Invalid(f"goal ต้องเป็น {', '.join(GOALS)}")
    if capture not in CAPTURES:
        raise Invalid(f"capture ต้องเป็น {', '.join(CAPTURES)}")
    out = {"w": w, "h": h, "goal": goal, "capture": capture, "per_turn": integer("per_turn", 1, 2, 1),
           "k": integer("k", 3, min(6, max(w, h)), 3) if goal == "line" else 0}
    for flag in ("gravity", "misere", "wrap", "no_adjacent"):
        out[flag] = rules.get(flag) is True
    if goal not in ("line", "shape"):
        out["misere"] = False
    if goal == "connect":
        out["wrap"] = False             # with joined edges the two sides touch, and two pieces would "connect" them

    def cells(key, value, most):
        if not isinstance(value, list) or len(value) > most or not all(isinstance(c, (list, tuple)) and len(c) == 2 and all(type(v) is int and -8 < v < 8 for v in c) for c in value):
            raise Invalid(f"{key} ต้องเป็นรายการช่อง [x,y] ไม่เกิน {most} ช่อง")
        return sorted({(c[0], c[1]) for c in value})

    blocked = [c for c in cells("blocked", rules.get("blocked") or [], 24) if 0 <= c[0] < w and 0 <= c[1] < h]
    if w * h - len(blocked) < 9:
        raise Invalid("ต้องเหลือช่องเล่นอย่างน้อย 9 ช่อง")
    out["blocked"] = [list(c) for c in blocked]
    out["shape"] = []
    if goal == "shape":
        shape = cells("shape", rules.get("shape"), 6)
        if len(shape) < 3:
            raise Invalid("shape ต้องมี 3-6 ช่อง")
        left, top = min(x for x, _ in shape), min(y for _, y in shape)
        shape = [(x - left, y - top) for x, y in shape]
        reached, stack = {shape[0]}, [shape[0]]
        while stack:
            x, y = stack.pop()
            for n in ((x + a, y + b) for a, b in ALL8):
                if n in shape and n not in reached:
                    reached.add(n)
                    stack.append(n)
        if len(reached) != len(shape):
            raise Invalid("ช่องของ shape ต้องติดกันทั้งหมด")
        out["shape"] = [list(c) for c in shape]
    return out


def signature(rules):
    return "|".join(f"{k}={rules[k]}" for k in sorted(rules))


CORE = ("goal", "k", "capture", "gravity", "per_turn", "misere", "wrap", "no_adjacent")


def difference(a, b):
    """How many ways of PLAYING differ. Board size and blocked cells do not count: moving a hole is not a new game."""
    return sum(1 for key in CORE if (a.get(key) or 0) != (b.get(key) or 0)) + (2 if (a.get("shape") or []) != (b.get("shape") or []) else 0)


def orientations(shape):
    """Every turn and mirror image of a shape, as offsets from each of its own cells."""
    out = set()
    for flip in (1, -1):
        points = [(x * flip, y) for x, y in shape]
        for _ in range(4):
            points = [(-y, x) for x, y in points]
            for ax, ay in points:
                out.add(frozenset((x - ax, y - ay) for x, y in points))
    return sorted(sorted(o) for o in out)


def known_as(rules):
    """The famous game these rules are, or ''."""
    r = rules
    if r.get("blocked") or r["goal"] == "shape":
        return ""
    plain = r["capture"] == "none" and r["per_turn"] == 1 and not (r["misere"] or r["wrap"] or r["no_adjacent"])
    if plain and r["goal"] == "line" and not r["gravity"] and (r["w"], r["h"], r["k"]) == (3, 3, 3):
        return "โอเอกซ์ (tic-tac-toe)"
    if plain and r["goal"] == "line" and r["gravity"] and r["k"] == 4 and (r["w"], r["h"]) == (7, 6):
        return "Connect Four"
    if plain and r["goal"] == "line" and not r["gravity"] and r["k"] >= 4:
        return "ตระกูลหมากเรียง (m,n,k game / Gomoku)"
    if plain and r["goal"] == "connect" and not r["gravity"]:
        return "Hex"
    if r["goal"] == "most" and r["capture"] == "flip" and not r["gravity"] and not r["wrap"]:
        return "ตระกูล Reversi/Othello"
    if r["goal"] == "line" and r["per_turn"] == 2 and r["k"] == 6 and r["capture"] == "none":
        return "Connect6"
    return ""


def describe(rules):
    """The rules in Thai, written by code from the data."""
    r = rules
    lines = [f"กระดาน {r['w']} × {r['h']} ผู้เล่นสองฝ่ายผลัดกันวางหมาก" + (" ทีละ 2 ตัว (ตาแรกสุดวาง 1 ตัว)" if r["per_turn"] == 2 else "")]
    if r.get("blocked"):
        lines.append(f"กระดานมีช่องปิดตาย {len(r['blocked'])} ช่อง: " + " ".join(f"(คอลัมน์ {x + 1} แถว {y + 1})" for x, y in r["blocked"]))
    if r["gravity"]:
        lines.append("หมากตกลงไปช่องว่างล่างสุดของคอลัมน์ที่เลือก")
    if r["no_adjacent"]:
        lines.append("ห้ามวางช่องที่ติดกับหมากของตัวเองในแนวตั้งหรือแนวนอน")
    if r["capture"] != "none":
        lines.append("ถ้าหมากที่เพิ่งวางกับหมากของตัวเองอีกตัวหนีบหมากคู่แข่งไว้เป็นแถว หมากที่ถูกหนีบจะ" + ("กลายเป็นของคุณ" if r["capture"] == "flip" else "ถูกเอาออกจากกระดาน"))
    if r["wrap"]:
        lines.append("ขอบกระดานต่อถึงกัน (ซ้ายต่อขวา บนต่อล่าง)")
    drawing = ""
    if r.get("shape"):
        wide, tall = max(x for x, _ in r["shape"]) + 1, max(y for _, y in r["shape"]) + 1
        drawing = " / ".join("".join("■" if [x, y] in r["shape"] else "□" for x in range(wide)) for y in range(tall))
    lines.append({"line": f"ใครเรียงหมากติดกันครบ {r['k']} ตัว (แนวตั้ง นอน หรือทแยง) " + ("แพ้" if r["misere"] else "ชนะ"),
                  "shape": f"ใครวางหมากได้เป็นรูป {drawing} (หมุนหรือกลับด้านได้) " + ("แพ้" if r["misere"] else "ชนะ"),
                  "most": "เมื่อวางต่อไม่ได้ ใครมีหมากบนกระดานมากกว่าชนะ",
                  "connect": "ฝ่ายแรกชนะเมื่อต่อหมากจากขอบซ้ายถึงขอบขวา ฝ่ายสองจากบนถึงล่าง (ช่องติดกันคือ ซ้าย ขวา บน ล่าง บนขวา ล่างซ้าย)",
                  "last": "ใครถึงตาแล้วไม่มีช่องให้วาง แพ้"}[r["goal"]])
    return lines


class Game:
    def __init__(self, rules):
        self.r = rules
        self.w, self.h = rules["w"], rules["h"]
        self.blocked = {(x, y) for x, y in rules.get("blocked") or []}
        self.shapes = orientations(rules["shape"]) if rules.get("shape") else []

    def at(self, x, y):
        if self.r["wrap"]:
            return x % self.w, y % self.h
        return (x, y) if 0 <= x < self.w and 0 <= y < self.h else None

    def moves(self, board, player):
        if self.r["gravity"]:
            cells = []
            for x in range(self.w):
                y = next((y for y in range(self.h - 1, -1, -1) if (x, y) not in board and (x, y) not in self.blocked), None)
                if y is not None:
                    cells.append((x, y))
        else:
            cells = [(x, y) for y in range(self.h) for x in range(self.w) if (x, y) not in board and (x, y) not in self.blocked]
        if self.r["no_adjacent"]:
            cells = [(x, y) for x, y in cells if all(board.get(self.at(x + a, y + b)) != player for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)) if self.at(x + a, y + b))]
        return cells

    def captured(self, board, cell, player):
        if self.r["capture"] == "none":
            return []
        out = []
        for dx, dy in ALL8:
            run, x, y = [], cell[0], cell[1]
            for _ in range(max(self.w, self.h)):
                x, y = x + dx, y + dy
                p = self.at(x, y)
                if not p or p == cell or board.get(p) is None:
                    break
                if board[p] == player:
                    out += run
                    break
                run.append(p)
        return out

    def play(self, board, cell, player):
        hit = self.captured(board, cell, player)
        board[cell] = player
        for p in hit:
            if self.r["capture"] == "flip":
                board[p] = player
            else:
                board.pop(p, None)
        return hit

    def has_line(self, board, cell, player):
        k = self.r["k"]
        for dx, dy in DIRS:
            seen = {cell}
            for sign in (1, -1):
                x, y = cell
                for _ in range(k - 1):
                    x, y = x + dx * sign, y + dy * sign
                    p = self.at(x, y)
                    if not p or p in seen or board.get(p) != player:
                        break
                    seen.add(p)
            if len(seen) >= k:
                return True
        return False

    def has_shape(self, board, cell, player):
        for shape in self.shapes:
            seen = set()
            for dx, dy in shape:
                p = self.at(cell[0] + dx, cell[1] + dy)
                if not p or board.get(p) != player:
                    break
                seen.add(p)
            else:
                if len(seen) == len(shape):
                    return True
        return False

    def connected(self, board, player):
        horizontal = player == 0
        stack = [c for c, p in board.items() if p == player and c[0 if horizontal else 1] == 0]
        seen = set(stack)
        while stack:
            x, y = stack.pop()
            if (x if horizontal else y) == (self.w if horizontal else self.h) - 1:
                return True
            for a, b in HEX:
                n = self.at(x + a, y + b)
                if n and n not in seen and board.get(n) == player:
                    seen.add(n)
                    stack.append(n)
        return False

    def winner_after(self, board, placed, hit, player):
        goal = self.r["goal"]
        if goal in ("line", "shape"):
            formed = self.has_line if goal == "line" else self.has_shape
            if any(formed(board, c, player) for c in [placed] + (hit if self.r["capture"] == "flip" else [])):
                return 1 - player if self.r["misere"] else player
        if goal == "connect" and self.connected(board, player):
            return player
        return None

    def worth(self, board, cell, player):
        """How attractive a move looks one step ahead (the greedy player)."""
        score = len(self.captured(board, cell, player)) * 6.0
        for dx, dy in (HEX if self.r["goal"] == "connect" else DIRS):
            for who, weight in ((player, 1.0), (1 - player, 0.9)):
                run = 0
                for sign in (1, -1):
                    x, y = cell
                    for _ in range(4):
                        x, y = x + dx * sign, y + dy * sign
                        p = self.at(x, y)
                        if not p or board.get(p) != who:
                            break
                        run += 1
                score += weight * run ** 3 * (-0.5 if self.r["misere"] and who == player else 1)
        if self.shapes:
            for shape in self.shapes:
                spots = [self.at(cell[0] + dx, cell[1] + dy) for dx, dy in shape]
                if None in spots:
                    continue
                held = [board.get(p) for p in spots]
                if (1 - player) not in held:
                    score += held.count(player) ** 3 * (-0.5 if self.r["misere"] else 1) * 0.5
                if player not in held:
                    score += held.count(1 - player) ** 3 * 0.45
        if self.r["goal"] == "connect":
            score += 2.0 - abs((cell[1] if player == 0 else cell[0]) - (self.h if player == 0 else self.w) / 2) * 0.4
        return score

    def choose(self, board, player, moves, smart, rng):
        if not smart:
            return rng.choice(moves)
        for who in (player, 1 - player):                      # win now; else stop the other side winning now
            if self.r["goal"] in ("line", "shape", "connect") and not self.r["misere"]:
                for m in moves:
                    trial = dict(board)
                    if self.winner_after(trial, m, self.play(trial, m, who), who) == who:
                        return m
        sample = moves if len(moves) <= 24 else rng.sample(moves, 24)
        return max(sample, key=lambda m: self.worth(board, m, player) + rng.random())

    def run(self, smart, rng):
        """(winner 0/1 or None for a draw, pieces placed). `smart` = (bool, bool) per player."""
        board, player, placed, turns = {}, 0, 0, 0
        limit = self.w * self.h * 3
        while placed < limit:
            for _ in range(1 if turns == 0 else self.r["per_turn"]):
                moves = self.moves(board, player)
                if not moves:
                    if self.r["goal"] == "last":
                        return 1 - player, placed
                    mine = sum(1 for p in board.values() if p == 0)
                    other = len(board) - mine
                    if self.r["goal"] == "most" and mine != other:
                        return 0 if mine > other else 1, placed
                    return None, placed
                cell = self.choose(board, player, moves, smart[player], rng)
                hit = self.play(board, cell, player)
                placed += 1
                winner = self.winner_after(board, cell, hit, player)
                if winner is not None:
                    return winner, placed
            player, turns = 1 - player, turns + 1
        return None, placed


def evaluate(rules, seed=1, games=(60, 30, 20)):
    """Play it and measure it. Score 0-100 = 35 fairness + 25 decisiveness + 30 skill + 10 length."""
    game, rng = Game(rules), random.Random(seed)
    luck, skill_games, strong = games
    random_runs = [game.run((False, False), rng) for _ in range(luck)]
    greedy_wins = greedy_losses = 0
    for i in range(skill_games):
        side = i % 2
        winner, _ = game.run((side == 0, side == 1), rng)
        greedy_wins += winner == side
        greedy_losses += winner == 1 - side
    strong_runs = [game.run((True, True), rng) for _ in range(strong)]
    both = random_runs + strong_runs
    first = sum(1 for w, _ in both if w == 0)
    second = sum(1 for w, _ in both if w == 1)
    draws = len(both) - first - second
    balance = 1 - abs(first - second) / (first + second) if first + second else 0.0
    decisive = 1 - draws / len(both)
    skill = max(0.0, ((greedy_wins + 0.5 * (skill_games - greedy_wins - greedy_losses)) / skill_games - 0.5) / 0.5)
    length = sum(n for _, n in strong_runs) / len(strong_runs)
    long_enough = min(1.0, length / 12)
    score = round(100 * (0.35 * balance + 0.25 * decisive + 0.30 * skill + 0.10 * long_enough))
    return {"score": score, "first_wins": round(first / len(both), 3), "second_wins": round(second / len(both), 3), "draws": round(draws / len(both), 3),
            "skill_beats_luck": round(greedy_wins / skill_games, 3), "avg_moves": round(length, 1), "games": len(both) + skill_games}
