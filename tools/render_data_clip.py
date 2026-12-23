"""Render this week's data clip (brain/data_clip.py) and queue it, if the publisher's gates accept it.

    python tools/render_data_clip.py --queue            # in Actions: once a week, into content/claude_clips/ready/
    python tools/render_data_clip.py --out DIR [--topic co2]   # a look at it, nothing queued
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
from brain.data_clip import TOPICS, already_this_week, build_brief
from tools import render_ink_clip as ink
from tools.render_pending_brief import CLIPS, _notify


def build_props(brief, infos):
    plan = ink.plan_beats([i["seconds"] for i in infos])
    beats, subtitles = [], []
    for beat, info, slot in zip(brief["beats"], infos, plan):
        beats.append({"start": slot["start"], "duration": slot["duration"], "audioDelay": slot["audio_delay"], "audio": info.get("file"), "big": beat["big"]})
        subtitles.extend(ink.subtitle_frames(ink.chunk_words(info["words"]), slot["start"] + slot["audio_delay"]))
    return {"durationInFrames": plan[-1]["start"] + plan[-1]["duration"], "brand": "NIMIT · AI", "chart": brief["chart"], "beats": beats, "subtitles": subtitles}


def render(brief, out_dir, frames=None, still=None):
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
    command = [npx, "remotion", "still" if still is not None else "render", "src/index.ts", "DataClip", str(target), f"--props={props_path}"]
    command += [f"--frame={int(props['durationInFrames'] * still)}"] if still is not None else (["--frames=" + frames] if frames else [])
    if subprocess.run(command, cwd=str(ink.STUDIO), check=False, timeout=2400).returncode != 0:
        raise RuntimeError("remotion render failed")
    if still is None:
        (out_dir / f"{brief['id']}.json").write_text(json.dumps(ink.publisher_metadata(brief), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{target} ({props['durationInFrames'] / ink.FPS:.1f}s)")
    return target


def queue(root=None, day=None, renderer=render, brief_builder=build_brief, notify=_notify):
    root = Path(root or ROOT)
    day = day or (datetime.now(timezone.utc) + timedelta(hours=7)).date()
    if already_this_week(root, day):
        print("This week already has a data clip.")
        return 0
    # Not limited by the daily clips' MAX_READY: they refill the queue every morning before this step runs, so the weekly data
    # clip would never get in (seen 2026-12-23). One a week is its own limit; it waits its turn behind the clips already queued.
    brief = brief_builder(day)
    if not brief:
        print("::warning title=data-clip::no data for this week's topic")
        return 0
    ready = root / CLIPS / "ready"
    ready.mkdir(parents=True, exist_ok=True)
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
        print(f"::warning title=data-clip-held::{brief['id']}: {'; '.join(reasons)}"[:300])
        notify(f"AION: คลิปกราฟ {brief['id']} ไม่ผ่าน: {'; '.join(reasons)}"[:900])
        return 0
    print(f"Rendered and queued {brief['id']}.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--queue", action="store_true")
    parser.add_argument("--out", default=None)
    parser.add_argument("--topic", choices=TOPICS, default=None)
    parser.add_argument("--still", type=float, default=None, help="0..1: render one frame at this point of the clip")
    args = parser.parse_args(argv)
    if args.queue:
        return queue()
    brief = build_brief((datetime.now(timezone.utc) + timedelta(hours=7)).date(), topic=args.topic)
    if not brief:
        print("no data")
        return 1
    render(brief, args.out or ink.default_out_dir(), still=args.still)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
