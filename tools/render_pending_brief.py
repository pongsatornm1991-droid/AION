"""Render the oldest brief that has no clip yet and queue it for the daily post.

Runs in GitHub Actions (render-claude-clip.yml) after AION writes a brief
(brain/thought_brief.py). It turns the brief into an ink-wash clip with
tools/render_ink_clip.py, copies it into content/claude_clips/ready/ only if
it passes the same gates the publisher applies (brain.claude_clips), and
otherwise writes content/claude_clips/rejected/<id>.json with the reasons so a
bad brief is reported once and never retried forever. At most MAX_READY clips
wait in the queue at a time.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from brain.claude_clips import ClaudeClipPublisher

MAX_READY = 3
CLIPS = "content/claude_clips"


def pending_briefs(root):
    """Brief ids with no clip queued, published or rejected, oldest first. 'sample-*' are fixtures."""
    base = Path(root) / CLIPS
    done = set()
    for folder in ("ready", "published", "rejected"):
        done |= {p.stem.split(".")[0] for p in (base / folder).glob("*.json")} if (base / folder).is_dir() else set()
    briefs = sorted((base / "briefs").glob("*.json")) if (base / "briefs").is_dir() else []
    return [p for p in briefs if p.stem not in done and not p.stem.startswith("sample")]


def queued(root):
    ready = Path(root) / CLIPS / "ready"
    return len(list(ready.glob("*.mp4"))) if ready.is_dir() else 0


def render(brief_path, out_dir):
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "render_ink_clip.py"), str(brief_path), "--out", str(out_dir)],
        capture_output=True, text=True, timeout=3000,
    )
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout)[-600:])


def _notify(text):
    """Best-effort Telegram message; never raises."""
    import os
    if not os.getenv("TELEGRAM_BOT_TOKEN") or not os.getenv("TELEGRAM_CHAT_ID"):
        return
    try:
        from tools.telegram import send_telegram_message
        send_telegram_message(text)
    except Exception as exc:  # pragma: no cover - supplementary
        print(f"(Telegram notification failed: {exc})")


def main(root=None, renderer=render, notify=_notify):
    root = Path(root or ROOT)
    if queued(root) >= MAX_READY:
        print(f"Queue already holds {MAX_READY} clips; not rendering another.")
        return 0
    pending = pending_briefs(root)
    if not pending:
        print("No brief is waiting to be rendered.")
        return 0
    brief_path = pending[0]
    clip_id = brief_path.stem
    ready = root / CLIPS / "ready"
    ready.mkdir(parents=True, exist_ok=True)
    reasons = []
    with tempfile.TemporaryDirectory() as tmp:
        try:
            renderer(brief_path, tmp)
            for suffix in (".mp4", ".json"):
                shutil.copy2(Path(tmp) / f"{clip_id}{suffix}", ready / f"{clip_id}{suffix}")
            reasons = ClaudeClipPublisher(root).problems(clip_id)
        except Exception as exc:
            reasons = [f"render failed: {str(exc)[:300]}"]
    if reasons:
        for suffix in (".mp4", ".json"):
            (ready / f"{clip_id}{suffix}").unlink(missing_ok=True)
        rejected = root / CLIPS / "rejected"
        rejected.mkdir(parents=True, exist_ok=True)
        (rejected / f"{clip_id}.json").write_text(json.dumps({"id": clip_id, "reasons": reasons}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"::warning title=claude-clip-rejected::{clip_id}: {'; '.join(reasons)}"[:300])
        notify(f"AION: คลิป {clip_id} เรนเดอร์ไม่ผ่านด่านตรวจ: {'; '.join(reasons)}"[:900])
        return 0
    print(f"Rendered and queued {clip_id}.")
    if ClaudeClipPublisher(root).needs_approval(clip_id):
        notify(f"AION: คลิปแรก {clip_id} เรนเดอร์เสร็จแล้ว รอคุณอนุมัติก่อนโพสต์ (บอก Claude ว่า OK หรือสร้างไฟล์ "
               f"content/claude_clips/ready/{clip_id}.approved)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
