"""One long game in public: the people watching (orange) against a member of Nimit's family (blue), one turn a day.

Owner, 2027-01-02: "I want it to have a life on social media". Viewers type a square in the comments; the square with the most
voices is played in the next day's clip and the AI answers. When nobody votes, another AI of the family moves for the viewers,
so the story never stops. Only squares and counts are kept -- never who said what.
"""

import random
import re
from collections import Counter

from brain import game_clip, world_games

COLUMNS = "ABCDEFGH"
ANY_CELL = re.compile(r"(?<![A-Za-z0-9])([A-Ha-h])\s?-?\s?([1-8])(?![A-Za-z0-9])")
BARE_CELL = re.compile(r"^[\W_]*[A-Ha-h]\s?-?\s?[1-8][\W_]*$")
MAX_MOVES = 40


def cell_name(cell):
    return f"{COLUMNS[cell[0]]}{cell[1] + 1}"


def parse_cell(text, w, h):
    """The first square named in a comment that exists on this board, or None."""
    for letter, number in ANY_CELL.findall(str(text or "")):
        x, y = COLUMNS.index(letter.upper()), int(number) - 1
        if x < w and y < h:
            return x, y
    return None


def tally(comments, w, h):
    """[[x, y, voices]] from [(person, text)]: one voice per person, their first square."""
    chosen = {}
    for person, text in comments:
        cell = parse_cell(text, w, h)
        if cell and person not in chosen:
            chosen[person] = cell
    return [[x, y, n] for (x, y), n in sorted(Counter(chosen.values()).items(), key=lambda kv: (-kv[1], kv[0]))]


def playable(rules):
    """One piece a turn and rules a viewer can hold: the only games that can be played by comment."""
    return game_clip.explainable(rules) and rules.get("per_turn", 1) == 1


def new_match(games, history=()):
    """The next game to play together: one not played yet (or the one played longest ago), the simplest first."""
    able = [g for g in games if playable(world_games.validate(g["rules"]))]
    if not able:
        return None
    recency = {gid: i for i, gid in enumerate(history)}
    game = sorted(able, key=lambda g: (recency.get(g["id"], -1), len(game_clip.extras(g["rules"])), -g.get("score", 0), g["id"]))[0]
    makers = sorted({str(g.get("by") or "AI") for g in games})
    maker = str(game.get("by") or "AI")
    stand_in = next((m for m in makers if m != maker), "นิมิต" if maker != "นิมิต" else "AI อีกตัว")
    return {"game": game["id"], "name": game["name"], "rules": world_games.validate(game["rules"]), "maker": maker, "opponent": maker, "stand_in": stand_in,
            "board": [], "moves": 0, "turn": 0, "status": "playing", "winner": None, "line": [], "last_clip": ""}


def _board(state):
    return {(x, y): side for x, y, side in state["board"]}


def _flat(board):
    return [[x, y, side] for (x, y), side in sorted(board.items())]


def legal(state):
    game = world_games.Game(state["rules"])
    return game.moves(_board(state), state["moves"] % 2)


def _count_winner(board):
    mine = sum(1 for side in board.values() if side == 0)
    return "draw" if mine * 2 == len(board) else 0 if mine * 2 > len(board) else 1


def move(state, cell):
    """Play `cell` for whoever is to move. Returns what happened; the state is updated in place."""
    game, board, side = world_games.Game(state["rules"]), _board(state), state["moves"] % 2
    hit = game.play(board, cell, side)
    state["board"], state["moves"] = _flat(board), state["moves"] + 1
    winner = game.winner_after(board, cell, hit, side)
    line = []
    if winner is not None:
        for spot in [cell] + hit:
            line = game_clip.winning_cells(game, board, spot, winner)
            if line:
                break
    elif not game.moves(board, 1 - side):
        goal = state["rules"]["goal"]
        winner = side if goal == "last" else _count_winner(board) if goal == "most" else "draw"
        if goal == "most" and winner != "draw":
            line = [c for c, p in board.items() if p == winner]
    if winner is None and state["moves"] >= MAX_MOVES:
        winner = "draw"
    if winner is not None:
        state.update(status="over", winner=winner, line=[list(c) for c in line])
    return {"side": side, "cell": list(cell), "flipped": [list(c) for c in hit], "board": state["board"]}


def _think(state, seed):
    game, side = world_games.Game(state["rules"]), state["moves"] % 2
    return game.choose(_board(state), side, legal(state), True, random.Random(seed))


def take_turn(state, votes=()):
    """The viewers' move (or the stand-in's) and the AI's answer. Returns (new state, what to show)."""
    state = dict(state, turn=state["turn"] + 1)
    options = legal(state)
    voted = next(((tuple((x, y)), n) for x, y, n in votes if (x, y) in options), None)
    seed = f"{state['game']}:{state['turn']}"
    cell, voices = voted if voted else (_think(state, seed), 0)
    happened = [dict(move(state, cell), voices=voices)]
    if state["status"] == "playing":
        happened.append(dict(move(state, _think(state, seed + ":ai")), voices=0))
    return state, happened
