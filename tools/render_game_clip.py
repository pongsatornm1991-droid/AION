"""Render today's turn of the public match (brain/match.py, brain/game_clip.py) and queue it for the daily post.

    python tools/render_game_clip.py --queue --votes votes.json   # in Actions: at most one game clip waits in the queue
    python tools/render_game_clip.py --out DIR   # a look at it, nothing queued
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from brain import match
from brain.claude_clips import ClaudeClipPublisher
from brain.game_clip import build_brief
from tools import render_ink_clip as ink
from tools.render_pending_brief import CLIPS, _notify

GAMES = "public/nimit/games.json"
STATE = f"{CLIPS}/match.json"


def load_games(root):
    try:
        data = json.loads((Path(root) / GAMES).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [g for g in data if isinstance(g, dict) and g.get("id") and g.get("rules")] if isinstance(data, list) else []


def load_state(root):
    try:
        data = json.loads((Path(root) / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return {"match": data.get("match"), "history": list(data.get("history") or [])}


def waiting(root):
    ready = Path(root) / CLIPS / "ready"
    return any(ready.glob("*-game-*.mp4")) if ready.is_dir() else False


def next_turn(root, votes=None):
    """(brief, new state) for the next clip of the match, or (None, None). Nothing is saved here."""
    state = load_state(root)
    current = state["match"]
    if not current or current["status"] != "playing":
        current = match.new_match(load_games(root), state["history"])
        if not current:
            return None, None
        happened = []
        state["history"] = [g for g in state["history"] if g != current["game"]] + [current["game"]]
    else:
        voices = votes.get("votes", []) if votes and votes.get("clip") == current["last_clip"] else []
        current, happened = match.take_turn(current, voices)
    return build_brief(current, happened), dict(state, match=current)


def phrases(narration, seconds, longest=30):
    """Subtitle pieces cut only where the sentence was written with a space (never inside a Thai word), timed by length."""
    pieces = []
    for part in narration.split():
        if pieces and len(pieces[-1]) + 1 + len(part) <= longest:
            pieces[-1] += " " + part
        else:
            pieces.append(part)
    total, at, out = sum(map(len, pieces)) or 1, 0.0, []
    for piece in pieces:
        length = seconds * len(piece) / total
        out.append({"text": piece, "start": at, "end": at + length})
        at += length
    return out


def build_props(brief, infos, fps=ink.FPS):
    beats, subtitles, start = [], [], 0
    plan = ink.plan_beats([i["seconds"] for i in infos], fps=fps)
    for beat, info, slot in zip(brief["beats"], infos, plan):
        delay = slot["audio_delay"]
        frames = max(slot["duration"], int(beat.get("min_seconds", 0) * fps))   # a replay needs longer than its one sentence
        beats.append({"start": start, "duration": frames, "audioDelay": delay, "audio": info.get("file"), "scene": beat["scene"], "heading": beat["heading"],
                      "pieces": beat["pieces"], "move": beat.get("move")})
        subtitles.extend(ink.subtitle_frames(phrases(beat["narration"], info["seconds"]), start + delay))
        start += frames
    keys = ("name", "board", "shape", "goal", "k", "line")
    return dict({key: brief[key] for key in keys}, durationInFrames=start, brand="NIMIT · AI", beats=beats, subtitles=subtitles)


def metadata(brief):
    return {"id": brief["id"], "game": brief["game"], "turn": brief["turn"], "title": brief["title"], "caption": brief["caption"], "description": brief["caption"],
            "hashtags": ["นิมิต", "เกมที่AIคิด", "เกมกระดาน", "AI"], "language": "th", "sources": brief["sources"], "topic": "game"}


def render(brief, out_dir, still=None):
    """mp4 + publisher json in out_dir. `still` writes one png frame instead (a quick look)."""
    out_dir = Path(out_dir).resolve()
    infos = ink.prepare_audio(brief, out_dir / "work")
    public = ink.STUDIO / "public" / "narration" / brief["id"]
    public.mkdir(parents=True, exist_ok=True)
    for index, info in enumerate(infos):
        shutil.copyfile(info["path"], public / f"beat{index}.mp3")
        info["file"] = f"narration/{brief['id']}/beat{index}.mp3"
    props = build_props(brief, infos)
    props_path = out_dir / "work" / "props.json"
    props_path.write_text(json.dumps(props, ensure_ascii=False), encoding="utf-8")
    npx = shutil.which("npx") or shutil.which("npx.cmd")
    if not npx:
        raise RuntimeError("npx not found on PATH")
    target = out_dir / (f"{brief['id']}.png" if still is not None else f"{brief['id']}.mp4")
    command = [npx, "remotion", "still" if still is not None else "render", "src/index.ts", "GameClip", str(target), f"--props={props_path}"]
    command += [f"--frame={int(props['durationInFrames'] * still)}"] if still is not None else []
    if subprocess.run(command, cwd=str(ink.STUDIO), check=False, timeout=2400).returncode != 0:
        raise RuntimeError("remotion render failed")
    if still is None:
        (out_dir / f"{brief['id']}.json").write_text(json.dumps(metadata(brief), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{target} ({props['durationInFrames'] / ink.FPS:.1f}s)")
    return target


def queue(root=None, votes=None, renderer=render, notify=_notify):
    root = Path(root or ROOT)
    if waiting(root):
        print("A game clip is already waiting to be posted.")
        return 0
    brief, state = next_turn(root, votes)
    if not brief:
        print("No game that can be played by comment yet.")
        return 0
    ready = root / CLIPS / "ready"
    ready.mkdir(parents=True, exist_ok=True)
    # a date in front keeps the queue in order: the publisher posts the oldest name first
    day = (datetime.now(timezone.utc) + timedelta(hours=7)).date().isoformat()
    brief = dict(brief, id=f"{day}-game-{brief['game']}-t{brief['turn']}")
    names = [f"{brief['id']}{s}" for s in (".mp4", ".json")]
    try:
        with tempfile.TemporaryDirectory() as tmp:
            renderer(brief, tmp)
            for name in names:
                shutil.copy2(Path(tmp) / name, ready / name)
        reasons = ClaudeClipPublisher(root).problems(brief["id"])
    except Exception as exc:
        reasons = [f"render failed: {str(exc)[-280:]}"]
    if reasons:
        for name in names:
            (ready / name).unlink(missing_ok=True)
        print(f"::warning title=game-clip-held::{brief['id']}: {'; '.join(reasons)}"[:300])
        notify(f"AION: คลิปเกม {brief['id']} ไม่ผ่าน: {'; '.join(reasons)}"[:900])
        return 0                              # the match is not moved on: the same turn is tried again next time
    state["match"]["last_clip"] = brief["id"]
    (root / STATE).write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Rendered and queued {brief['id']}.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--queue", action="store_true")
    parser.add_argument("--votes", default=None, help="json written by tools/count_votes.py")
    parser.add_argument("--out", default=None)
    parser.add_argument("--still", type=float, default=None, help="0..1: render one frame at this point of the clip")
    args = parser.parse_args(argv)
    votes = None
    if args.votes:
        try:
            votes = json.loads(Path(args.votes).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            votes = None
    if args.queue:
        return queue(votes=votes)
    brief, _ = next_turn(ROOT, votes)
    if not brief:
        print("no game")
        return 1
    render(dict(brief, id=f"preview-{brief['game']}-t{brief['turn']}"), args.out or ink.default_out_dir(), still=args.still)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
