"""Render a daily-clip "brief" as a vertical ink-wash (shuimo / xieyi) MP4.

    python tools/render_ink_clip.py content/claude_clips/briefs/<id>.json --out <dir>

What it does
  1. synthesises each beat's Thai narration with edge-tts (voice from brief["voice"],
     default th-TH-NiwatNeural) and keeps the word timings for accurate subtitles,
  2. measures each mp3 (imageio_ffmpeg's ffmpeg; ffprobe is not installed) and sets the
     beat length = audio + 0.6 s tail (first beat +0.4 s lead-in),
  3. writes the Remotion props JSON,
  4. runs `npx remotion render` from studio/inkwash (narration is muxed by Remotion's
     <Audio>; the mp3 files are copied into studio/inkwash/public/narration/<id>/),
  5. writes <out>/<id>.mp4 and <out>/<id>.json (PUBLISHER metadata only).

The default --out is a scratch folder, never content/claude_clips/ready: a human reviews
the clip before anything may be posted.  Nothing here publishes, commits or pushes.
"""

import argparse
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STUDIO = ROOT / "studio" / "inkwash"
DEFAULT_VOICE = "th-TH-NiwatNeural"
FPS = 30
TAIL_SECONDS = 0.6
LEAD_SECONDS = 0.4
SUB_MAX_CHARS = 26
KNOWN_MOTIFS = (
    "wanderer-mountains", "many-roads", "ink-drop-count", "bridge-gap", "tree-pruning",
    "mist-lantern", "river", "moon-bamboo", "stones-balance", "seal-only",
)
PUBLISHER_FIELDS = ("id", "title", "caption", "description", "hashtags", "language", "sources")


def _seal_text():
    """Four letters for the red seal: the first four of the public (Latin) name."""
    try:
        sys.path.insert(0, str(ROOT))
        from brain import persona
        return (persona.load()["public_name_latin"].upper() + "AION")[:4] if persona.load()["public_name_latin"] else "AION"
    except Exception:
        return "AION"


def default_out_dir():
    return Path(tempfile.gettempdir()) / "aion_ink_clips"


# ----------------------------------------------------------------- pure parts

def load_brief(path):
    with open(path, encoding="utf-8") as handle:
        brief = json.load(handle)
    if not isinstance(brief, dict) or not isinstance(brief.get("beats"), list) or not brief["beats"]:
        raise ValueError("brief needs a non-empty 'beats' list")
    for index, beat in enumerate(brief["beats"]):
        if not str(beat.get("narration") or "").strip():
            raise ValueError(f"beat {index} has no narration")
    brief.setdefault("id", Path(path).stem)
    return brief


def beat_frames(seconds, first=False, fps=FPS, tail=TAIL_SECONDS, lead=LEAD_SECONDS):
    """Frames for one beat: audio + tail (and the lead-in for the first beat)."""
    return max(1, round((seconds + tail + (lead if first else 0.0)) * fps))


def plan_beats(audio_seconds, fps=FPS, tail=TAIL_SECONDS, lead=LEAD_SECONDS):
    """[{start, duration, audio_delay}] in frames for consecutive beats."""
    plan, cursor = [], 0
    for index, seconds in enumerate(audio_seconds):
        first = index == 0
        duration = beat_frames(seconds, first, fps, tail, lead)
        plan.append({"start": cursor, "duration": duration, "audio_delay": round(lead * fps) if first else 0})
        cursor += duration
    return plan


def _is_latin(ch):
    return ch.isascii() and ch.isalnum()


def join_words(words):
    """Join Thai words without spaces, but keep a space next to latin/digit words (AION ตั้ง...)."""
    out = ""
    for word in words:
        if out and (_is_latin(out[-1]) != _is_latin(word[0])) and (_is_latin(out[-1]) or _is_latin(word[0])):
            out += " "
        out += word
    return out


def chunk_words(words, max_chars=SUB_MAX_CHARS, pause=0.18, min_chars=12, max_seconds=4.2):
    """Group word timings [{text,start,end}] (seconds) into subtitle chunks.

    Break at natural pauses once a chunk is long enough, or when it would get too long.
    Returns [{text,start,end}].
    """
    chunks, cur = [], []

    def flush():
        if cur:
            chunks.append({"text": join_words([w["text"] for w in cur]), "start": cur[0]["start"], "end": cur[-1]["end"]})
            cur.clear()

    for word in words:
        text = str(word["text"]).strip()
        if not text:
            continue
        word = {"text": text, "start": float(word["start"]), "end": float(word["end"])}
        if cur:
            length = len(join_words([w["text"] for w in cur]))
            gap = word["start"] - cur[-1]["end"]
            if length + len(text) > max_chars or (gap >= pause and length >= min_chars) or (word["end"] - cur[0]["start"]) > max_seconds:
                flush()
        cur.append(word)
    flush()
    return chunks


def proportional_words(narration, seconds):
    """Fallback timing when the TTS gave no word boundaries: split on spaces, share time by characters."""
    parts = [p for p in re.split(r"\s+", narration.strip()) if p]
    total = sum(len(p) for p in parts) or 1
    cursor, words = 0.0, []
    for part in parts:
        span = seconds * len(part) / total
        words.append({"text": part, "start": cursor, "end": cursor + span * 0.92})
        cursor += span
    return words


def subtitle_frames(chunks, start_frame, fps=FPS, lead_in=0.05, tail_hold=0.25, max_hold=0.5):
    """Chunks (seconds, relative to audio start) -> [{text, from, to}] in absolute frames."""
    out = []
    for index, chunk in enumerate(chunks):
        frm = max(0.0, chunk["start"] - lead_in)
        if index + 1 < len(chunks):
            nxt = chunks[index + 1]["start"] - lead_in
            to = min(chunk["end"] + max_hold, max(nxt - 0.02, chunk["end"]))
        else:
            to = chunk["end"] + tail_hold
        out.append({"text": chunk["text"], "from": start_frame + round(frm * fps), "to": start_frame + max(round(to * fps), round(frm * fps) + 6)})
    return out


def build_props(brief, audio_infos, fps=FPS):
    """Remotion props from the brief and per-beat audio info [{seconds, words, file}]."""
    plan = plan_beats([info["seconds"] for info in audio_infos], fps)
    beats, subtitles = [], []
    for index, (beat, info, slot) in enumerate(zip(brief["beats"], audio_infos, plan)):
        motif = str(beat.get("motif") or "wanderer-mountains")
        entry = {
            "id": f"beat{index}",
            "motif": motif if motif in KNOWN_MOTIFS else "wanderer-mountains",
            "mood": str(beat.get("mood") or "calm"),
            "narration": beat["narration"],
            "start": slot["start"],
            "duration": slot["duration"],
            "audioDelay": slot["audio_delay"],
            "audio": info.get("file"),
        }
        if isinstance(beat.get("painting"), dict):
            entry["painting"] = beat["painting"]  # sanitised again inside the renderer
        beats.append(entry)
        start_audio = slot["start"] + slot["audio_delay"]
        subtitles.extend(subtitle_frames(chunk_words(info["words"]), start_audio, fps))
    return {
        "title": brief.get("title", ""),
        "seed": re.sub(r"[^a-zA-Z0-9]", "", str(brief["id"]))[:24] or "clip",
        "durationInFrames": plan[-1]["start"] + plan[-1]["duration"],
        "sealText": _seal_text(),
        "beats": beats,
        "subtitles": subtitles,
    }


def publisher_metadata(brief):
    """Publisher-facing fields only (copied from the brief), plus topic = brief['kind']."""
    meta = {key: brief.get(key) for key in PUBLISHER_FIELDS}
    meta["hashtags"] = list(brief.get("hashtags") or [])
    meta["sources"] = list(brief.get("sources") or [])
    meta["language"] = brief.get("language") or "th"
    meta["topic"] = brief.get("kind")
    return meta


# ------------------------------------------------------------- audio helpers

def _ffmpeg():
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def parse_duration(banner):
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", banner or "")
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def audio_seconds(path):
    result = subprocess.run([_ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True, text=True, timeout=60)
    seconds = parse_duration(result.stderr)
    if not seconds:
        raise RuntimeError(f"could not read the duration of {path}")
    return seconds


async def _stream(text, voice, path):
    import edge_tts

    words = []
    comm = edge_tts.Communicate(str(text), voice, boundary="WordBoundary")
    with open(path, "wb") as handle:
        async for item in comm.stream():
            if item["type"] == "audio":
                handle.write(item["data"])
            elif item["type"] == "WordBoundary":
                words.append({"text": item["text"], "start": item["offset"] / 1e7, "end": (item["offset"] + item["duration"]) / 1e7})
    return words


def _edge_beat(text, voice, path, attempts):
    """edge-tts with word timings. Raises the last error when every attempt fails (e.g. Microsoft refusing a datacenter IP)."""
    last = None
    for attempt in range(attempts):
        try:
            words = asyncio.run(_stream(text, voice, path))
            if Path(path).stat().st_size > 0:
                return words
            last = RuntimeError("edge-tts wrote an empty file")
        except Exception as exc:  # noqa: BLE001 - network flakiness, retried
            last = exc
        if attempt < attempts - 1:
            time.sleep(3 * (attempt + 1))
    raise last


def _gtts_beat(text, path):
    """Google Translate's Thai voice: no account, works from datacenter IPs, no word timings ([] -> proportional timings)."""
    from gtts import gTTS

    gTTS(str(text), lang="th").save(str(path))
    if Path(path).stat().st_size == 0:
        raise RuntimeError("gTTS wrote an empty file")
    return []


GTTS_TARGET_SECONDS = 72.0   # gTTS speaks ~1.5x slower than edge-tts; a clip must stay under 90 s including the 0.6 s tails
GTTS_MAX_TEMPO = 1.6


def _speed_up(path, factor):
    """Re-encode `path` faster by `factor` (pitch is kept) with the bundled ffmpeg."""
    tmp = Path(str(path) + ".fast.mp3")
    result = subprocess.run([_ffmpeg(), "-y", "-loglevel", "error", "-i", str(path), "-filter:a", f"atempo={factor:.3f}", str(tmp)],
                            capture_output=True, text=True, timeout=120)
    if result.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
        raise RuntimeError(f"could not speed up {path}: {result.stderr[-200:]}")
    tmp.replace(path)


def synth_beat(text, voice, path, attempts=3, engine=None):
    """Write the mp3 and return word timings [{text,start,end}] ([] if unavailable).

    edge-tts first (best Thai voice, with word timings). The GitHub-hosted runner's IP is refused by
    Microsoft's service often enough that the first scheduled renders all crashed here (2026-12-16), so when
    edge-tts keeps failing the beat falls back to gTTS. `synth_beat.last_engine` says which voice made it;
    pass engine="gtts" to force the fallback voice (prepare_audio does, so one clip never mixes two voices).
    """
    last = None
    if engine != "gtts":
        try:
            words = _edge_beat(text, voice, path, attempts)
            synth_beat.last_engine = "edge"
            return words
        except Exception as exc:  # noqa: BLE001
            last = exc
            print(f"edge-tts failed ({type(exc).__name__}: {str(exc)[:200]}); falling back to gTTS", file=sys.stderr)
    try:
        words = _gtts_beat(text, path)
        synth_beat.last_engine = "gtts"
        return words
    except Exception as exc:  # noqa: BLE001
        print(f"gTTS failed too ({type(exc).__name__}: {str(exc)[:200]}); trying tools.voice", file=sys.stderr)
        last = last or exc
    sys.path.insert(0, str(ROOT))
    from tools import voice as voice_tools

    previous = os.environ.get("THAI_VOICE")
    os.environ["THAI_VOICE"] = voice
    try:
        if not voice_tools.synthesize_thai_voice(text, str(path), attempts=2):
            raise RuntimeError(f"narration synthesis failed (edge-tts: {type(last).__name__}: {str(last)[:160]})")
    finally:
        if previous is None:
            os.environ.pop("THAI_VOICE", None)
        else:
            os.environ["THAI_VOICE"] = previous
    synth_beat.last_engine = "edge"
    return []


synth_beat.last_engine = None


def prepare_audio(brief, work_dir, fresh=False, synth=synth_beat, measure=audio_seconds):
    """Synthesise (or reuse) every beat's narration. Returns [{seconds, words, path}]."""
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    voice = brief.get("voice") or DEFAULT_VOICE
    infos, engines = [], []
    for index, beat in enumerate(brief["beats"]):
        mp3 = work_dir / f"beat{index}.mp3"
        meta = work_dir / f"beat{index}.words.json"
        key = {"voice": voice, "text": beat["narration"]}
        words = None
        if not fresh and mp3.exists() and meta.exists():
            cached = json.loads(meta.read_text(encoding="utf-8"))
            if cached.get("key") == key:
                words = cached["words"]
        if words is None:
            words = synth(beat["narration"], voice, mp3)
            engines.append(getattr(synth, "last_engine", None))
            meta.write_text(json.dumps({"key": key, "words": words}, ensure_ascii=False), encoding="utf-8")
        seconds = measure(mp3)
        if not words:
            words = proportional_words(beat["narration"], seconds)
        infos.append({"seconds": seconds, "words": words, "path": mp3})
    if synth is synth_beat and "gtts" in engines and "edge" in engines:
        # one clip must not switch voice halfway: redo every beat in the fallback voice
        for index, beat in enumerate(brief["beats"]):
            mp3 = work_dir / f"beat{index}.mp3"
            words = synth_beat(beat["narration"], voice, mp3, engine="gtts")
            (work_dir / f"beat{index}.words.json").write_text(json.dumps({"key": {"voice": voice, "text": beat["narration"]}, "words": words}, ensure_ascii=False), encoding="utf-8")
            seconds = measure(mp3)
            infos[index] = {"seconds": seconds, "words": words or proportional_words(beat["narration"], seconds), "path": mp3}
    if synth is synth_beat and engines and set(engines) <= {"gtts"}:
        total = sum(i["seconds"] for i in infos)
        if total > GTTS_TARGET_SECONDS:
            factor = min(GTTS_MAX_TEMPO, total / GTTS_TARGET_SECONDS)
            for index, info in enumerate(infos):
                _speed_up(info["path"], factor)
                seconds = measure(info["path"])
                (work_dir / f"beat{index}.words.json").write_text(
                    json.dumps({"key": {"voice": voice, "text": brief["beats"][index]["narration"]}, "words": []}, ensure_ascii=False), encoding="utf-8")
                infos[index] = {"seconds": seconds, "words": proportional_words(brief["beats"][index]["narration"], seconds), "path": info["path"]}
    return infos


# ------------------------------------------------------------------ rendering

def run_remotion(props_path, out_path, frames=None, concurrency=4):
    npx = shutil.which("npx") or shutil.which("npx.cmd")
    if not npx:
        raise RuntimeError("npx not found on PATH")
    cmd = [npx, "remotion", "render", "src/index.ts", "InkClip", str(out_path), f"--props={props_path}", f"--concurrency={concurrency}"]
    if frames:
        cmd.append(f"--frames={frames}")
    return subprocess.run(cmd, cwd=str(STUDIO), check=False).returncode


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("brief", help="path to the brief JSON")
    parser.add_argument("--out", default=None, help="output folder (default: a scratch folder, never content/claude_clips/ready)")
    parser.add_argument("--frames", default=None, help="render only a frame range, e.g. 0-120 (preview; metadata is not written)")
    parser.add_argument("--fresh", action="store_true", help="re-synthesise narration even if cached")
    parser.add_argument("--prepare-only", action="store_true", help="synthesise audio and write props, do not render")
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args(argv)

    brief = load_brief(args.brief)
    out_dir = (Path(args.out) if args.out else default_out_dir()).resolve()
    if "claude_clips" in out_dir.parts and out_dir.name == "ready":
        parser.error("refusing to write into content/claude_clips/ready: a human reviews clips first")
    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / "work"

    started = time.time()
    infos = prepare_audio(brief, work, fresh=args.fresh)
    clip_id = brief["id"]
    public_dir = STUDIO / "public" / "narration" / clip_id
    public_dir.mkdir(parents=True, exist_ok=True)
    for index, info in enumerate(infos):
        target = public_dir / f"beat{index}.mp3"
        shutil.copyfile(info["path"], target)
        info["file"] = f"narration/{clip_id}/beat{index}.mp3"
    props = build_props(brief, infos)
    props_path = work / "props.json"
    props_path.write_text(json.dumps(props, ensure_ascii=False, indent=1), encoding="utf-8")
    total = props["durationInFrames"] / FPS
    print(f"narration ready: {len(infos)} beats, {total:.1f}s total, props -> {props_path}")
    if not 15 <= total <= 90:
        print(f"warning: clip length {total:.1f}s is outside the 15-90 s window", file=sys.stderr)
    if args.prepare_only:
        return 0

    mp4 = out_dir / (f"{clip_id}-preview.mp4" if args.frames else f"{clip_id}.mp4")
    code = run_remotion(props_path, mp4, args.frames, args.concurrency)
    if code != 0:
        print(f"remotion render failed with exit code {code}", file=sys.stderr)
        return code
    if not args.frames:
        meta_path = out_dir / f"{clip_id}.json"
        meta_path.write_text(json.dumps(publisher_metadata(brief), ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"metadata -> {meta_path}")
    print(f"video -> {mp4}  (total {time.time() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
