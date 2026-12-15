"""Publish the one clip a day that Claude made, to every enabled platform.

Owner, 2026-12-15: "one clip, all three platforms, once a day at 18:00, made by
Claude like in the sommutwa chat". Claude renders each clip in a working
session (code-rendered animation with Thai narration and subtitles) and drops
two files into content/claude_clips/ready/:

    <id>.mp4    vertical 9:16, 15-90 seconds
    <id>.json   {"id", "title", "caption", "description", "hashtags",
                 "language", "sources": [urls], "topic"}

A scheduled workflow then runs this module once a day. It takes the oldest
ready clip that passes the gates below and uploads it to YouTube, Instagram
and Facebook -- only the platforms core/publishing_mode.json leaves on. Each
platform is attempted independently and checkpointed in <id>.status.json, so a
later run retries only the platform that failed and never posts a platform
twice. When every enabled platform has the clip, the .mp4 is deleted (the
repository is public and the files are large) and the metadata moves to
published/.

Nothing here generates footage. A clip with no source, an unreadable or
wrong-shaped video, or a caption that fails the claim-safety gate is held and
named in the report, never posted.
"""

import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from brain.publishing_mode import PublishingMode

ROOT = Path(__file__).resolve().parents[1]
TIMEZONE = ZoneInfo("Asia/Bangkok")
PLATFORMS = ("youtube", "facebook", "instagram")

MIN_SECONDS = 15.0
# All three platforms accept 90 s; a longer clip is held rather than guessed at.
MAX_SECONDS = 90.0
MAX_BYTES = 95 * 1024 * 1024
RATIO_TOLERANCE = 0.02  # width/height must be 9:16 within 2%


def _ffmpeg():
    import shutil as _shutil
    found = _shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def probe_video(path):
    """{"width", "height", "seconds"} read from ffmpeg's banner, or {} if unreadable."""
    try:
        result = subprocess.run(
            [_ffmpeg(), "-hide_banner", "-i", str(path)],
            capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.SubprocessError, ImportError):
        return {}
    banner = result.stderr or ""
    duration = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", banner)
    size = re.search(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})[\s,\[]", banner)
    if not duration or not size:
        return {}
    hours, minutes, seconds = duration.groups()
    return {
        "width": int(size.group(1)),
        "height": int(size.group(2)),
        "seconds": int(hours) * 3600 + int(minutes) * 60 + float(seconds),
    }


class ClaudeClipPublisher:
    READY = "content/claude_clips/ready"
    PUBLISHED = "content/claude_clips/published"

    def __init__(self, root=None, mode=None, probe=None, evaluator=None, uploaders=None, now=None):
        self.root = Path(root or ROOT)
        self.mode = mode or PublishingMode(self.root)
        self.probe = probe or probe_video
        self._evaluator = evaluator
        self.uploaders = uploaders or {}
        self._now = now

    # -- helpers ---------------------------------------------------------
    @property
    def ready_dir(self):
        return self.root / self.READY

    @property
    def published_dir(self):
        return self.root / self.PUBLISHED

    def today(self):
        return (self._now or datetime.now(TIMEZONE)).astimezone(TIMEZONE).date()

    def enabled_platforms(self):
        return [platform for platform in PLATFORMS if self.mode.platform_enabled(platform)]

    def _read(self, path, default=None):
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default

    def ready_ids(self):
        """Clips with both files, oldest name first (ids start with a date)."""
        if not self.ready_dir.is_dir():
            return []
        return sorted(
            path.stem for path in self.ready_dir.glob("*.mp4")
            if (self.ready_dir / f"{path.stem}.json").is_file()
        )

    def published_count(self):
        if not self.published_dir.is_dir():
            return 0
        return sum(1 for _ in self.published_dir.glob("*.json"))

    def needs_approval(self, clip_id):
        """The first N clips (core/publishing_mode.json hold_first_clips) wait for a human OK:
        a file <id>.approved next to the clip. A partly posted clip is never held again."""
        if (self.ready_dir / f"{clip_id}.status.json").is_file():
            return False
        if self.published_count() >= self.mode.hold_first_clips():
            return False
        return not (self.ready_dir / f"{clip_id}.approved").is_file()

    def published_today(self):
        if not self.published_dir.is_dir():
            return False
        today = self.today().isoformat()
        for path in self.published_dir.glob("*.json"):
            if (self._read(path, {}) or {}).get("published_on") == today:
                return True
        return False

    # -- gates -----------------------------------------------------------
    def _evaluate(self, text):
        if self._evaluator is None:
            from brain.evaluator import OutputEvaluator
            self._evaluator = OutputEvaluator()
        return self._evaluator.evaluate(text)

    def problems(self, clip_id):
        """Reasons this clip may not be posted; empty means it may."""
        meta = self._read(self.ready_dir / f"{clip_id}.json")
        video = self.ready_dir / f"{clip_id}.mp4"
        if not isinstance(meta, dict):
            return ["metadata json is missing or unreadable"]
        reasons = []
        for field in ("title", "caption"):
            if not str(meta.get(field) or "").strip():
                reasons.append(f"missing {field}")
        if len(str(meta.get("title") or "")) > 100:
            reasons.append("title is longer than 100 characters")
        sources = [s for s in (meta.get("sources") or []) if str(s).startswith("http")]
        if not sources:
            reasons.append("no source url (every clip must cite where its facts come from)")
        try:
            size = video.stat().st_size
        except OSError:
            return reasons + ["video file is missing"]
        if size > MAX_BYTES:
            reasons.append(f"video is {size // (1024 * 1024)} MB, over the {MAX_BYTES // (1024 * 1024)} MB limit")
        info = self.probe(video)
        if not info:
            reasons.append("video could not be read")
        else:
            ratio = info["width"] / info["height"] if info["height"] else 0
            if abs(ratio - 9 / 16) > 9 / 16 * RATIO_TOLERANCE:
                reasons.append(f"video is {info['width']}x{info['height']}, not vertical 9:16")
            if not MIN_SECONDS <= info["seconds"] <= MAX_SECONDS:
                reasons.append(f"video is {info['seconds']:.0f}s, outside {MIN_SECONDS:.0f}-{MAX_SECONDS:.0f}s")
        text = "\n".join(str(meta.get(f) or "") for f in ("title", "caption", "description"))
        if text.strip():
            scores = (self._evaluate(text) or {}).get("scores") or {}
            if scores.get("claim_safety", 0) < 5:
                reasons.append(f"caption failed the claim-safety gate (score {scores.get('claim_safety')})")
        return reasons

    # -- publishing ------------------------------------------------------
    def _caption(self, meta):
        tags = " ".join(
            tag if str(tag).startswith("#") else f"#{tag}" for tag in (meta.get("hashtags") or [])
        ).strip()
        parts = [str(meta.get("caption") or "").strip(), tags]
        sources = [str(s) for s in (meta.get("sources") or []) if str(s).startswith("http")]
        if sources:
            parts.append("ที่มา: " + " | ".join(sources[:3]))
        return "\n\n".join(part for part in parts if part)

    def _raw_url(self, clip_id):
        repo = os.getenv("GITHUB_REPOSITORY") or "pongsatornm1991-droid/AION"
        branch = os.getenv("AION_CLIP_BRANCH") or "main"
        return f"https://raw.githubusercontent.com/{repo}/{branch}/{self.READY}/{clip_id}.mp4"

    def _upload(self, platform, clip_id, meta):
        video = str(self.ready_dir / f"{clip_id}.mp4")
        caption = self._caption(meta)
        if platform in self.uploaders:
            return self.uploaders[platform](video, meta, caption)
        if platform == "youtube":
            from tools.youtube import upload_short
            description = "\n\n".join(
                part for part in (str(meta.get("description") or meta.get("caption") or "").strip(), caption) if part
            )
            return upload_short(
                video, str(meta["title"]).strip(), description, privacy_status="public",
                tags=list(meta.get("hashtags") or []), language=str(meta.get("language") or "th"),
            )
        if platform == "facebook":
            from tools.facebook import publish_reel_to_facebook
            return publish_reel_to_facebook(video, caption=caption)
        from tools.instagram import publish_video
        return publish_video(self._raw_url(clip_id), caption=caption)

    def publish_next(self):
        """Publish at most one clip. Returns a report; never raises for a platform failure."""
        platforms = self.enabled_platforms()
        if not self.mode.claude_clips_enabled() or not platforms:
            return {"stage": "disabled-by-owner"}
        if self.published_today():
            return {"stage": "already-published-today"}
        held = {}
        for clip_id in self.ready_ids():
            if self.needs_approval(clip_id):
                held[clip_id] = ["waiting for the owner's first-clip approval (create content/claude_clips/ready/"
                                 f"{clip_id}.approved)"]
                continue
            status_path = self.ready_dir / f"{clip_id}.status.json"
            status = self._read(status_path, {}) or {}
            if not status:  # a clip already partly posted is never re-gated into limbo
                reasons = self.problems(clip_id)
                if reasons:
                    held[clip_id] = reasons
                    continue
            meta = self._read(self.ready_dir / f"{clip_id}.json")
            for platform in platforms:
                if (status.get(platform) or {}).get("status") == "ok":
                    continue
                try:
                    result = self._upload(platform, clip_id, meta) or {}
                    status[platform] = {"status": "ok", "url": str(result.get("url") or result.get("id") or "")}
                except Exception as exc:  # one platform failing must not hide another's success
                    status[platform] = {"status": "failed", "error": str(exc)[:300]}
                status_path.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
            done = all((status.get(p) or {}).get("status") == "ok" for p in platforms)
            if done:
                self._archive(clip_id, meta, status)
            return {"stage": "published" if done else "partial", "clip": clip_id, "status": status, "held": held}
        return {"stage": "held" if held else "nothing-ready", "held": held}

    def _archive(self, clip_id, meta, status):
        self.published_dir.mkdir(parents=True, exist_ok=True)
        record = dict(meta, published_on=self.today().isoformat(), platforms=status)
        (self.published_dir / f"{clip_id}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        for suffix in (".json", ".status.json", ".approved", ".mp4"):
            try:
                (self.ready_dir / f"{clip_id}{suffix}").unlink()
            except OSError:
                pass
