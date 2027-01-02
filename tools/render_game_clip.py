"""Render a clip of a game invented in Nimit's world (brain/game_clip.py) and queue it for the daily post.

    python tools/render_game_clip.py --queue     # in Actions: at most one game clip waits in the queue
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

from brain.claude_clips import ClaudeClipPublisher
from brain.game_clip import build_brief
from tools import render_ink_clip as ink
from tools.render_pending_brief import CLIPS, _notify

GAMES = "public/nimit/games.json"


def load_games(root):
    try:
        data = json.loads((Path(root) / GAMES).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [g for g in data if isinstance(g, dict) and g.get("id") and g.get("rules")] if isinstance(data, list) else []


def _metas(folder):
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(meta, dict):
            yield path, meta


def featured(root):
    base = Path(root) / CLIPS
    return {m["game"] for name in ("ready", "published", "rejected") for _, m in _metas(base / name) if m.get("game")}


def waiting(root):
    return any(m.get("game") for p, m in _metas(Path(root) / CLIPS / "ready") if not p.name.endswith(".status.json"))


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
        beats.append({"start": start, "duration": frames, "audioDelay": delay, "audio": info.get("file"), "scene": beat["scene"], "heading": beat["heading"]})
        subtitles.extend(ink.subtitle_frames(phrases(beat["narration"], info["seconds"]), start + delay))
        start += frames
    keys = ("name", "board", "shape", "goal", "k", "replay")
    return dict({key: brief[key] for key in keys}, name=brief["name"].split(" (")[0], durationInFrames=start, brand="NIMIT · AI", beats=beats, subtitles=subtitles)


def metadata(brief):
    return {"id": brief["id"], "game": brief["game"], "title": brief["title"], "caption": brief["caption"], "description": brief["caption"],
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


def queue(root=None, renderer=render, notify=_notify):
    root = Path(root or ROOT)
    if waiting(root):
        print("A game clip is already waiting to be posted.")
        return 0
    brief = build_brief(load_games(root), featured(root))
    if not brief:
        print("No new game that can be explained yet.")
        return 0
    ready = root / CLIPS / "ready"
    ready.mkdir(parents=True, exist_ok=True)
    # a date in front keeps the queue in order: the publisher posts the oldest name first
    day = (datetime.now(timezone.utc) + timedelta(hours=7)).date().isoformat()
    brief = dict(brief, id=f"{day}-{brief['id']}")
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
        return 0
    print(f"Rendered and queued {brief['id']}.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--queue", action="store_true")
    parser.add_argument("--out", default=None)
    parser.add_argument("--still", type=float, default=None, help="0..1: render one frame at this point of the clip")
    args = parser.parse_args(argv)
    if args.queue:
        return queue()
    brief = build_brief(load_games(ROOT), featured(ROOT))
    if not brief:
        print("no game")
        return 1
    render(brief, args.out or ink.default_out_dir(), still=args.still)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
