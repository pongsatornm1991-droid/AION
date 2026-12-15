# Publishing mode (owner decision, 2026-12-15)

One clip a day, 18:00 Asia/Bangkok, the same clip on YouTube, Instagram and
Facebook, made by Claude. AION's own OpenAI image pipeline is switched off.

`core/publishing_mode.json` is the single switch; `brain/publishing_mode.py`
reads it. Missing or corrupt file = the defaults in that module, never
"everything on".

| key | meaning |
| --- | --- |
| `platforms.facebook/instagram/youtube` | `false` blocks that platform's tools in `ToolLifecycle.propose` and its CLI commands in `main.py` |
| `video_production` | the automatic image + motion + assembly pipeline (OpenAI images, Veo). Off: the learning cycle stops refilling a video buffer, integrity/production-control stop raising video alerts |
| `claude_clips` | the Claude clip lane below |
| `facebook.posts_per_day`, `min_gap_hours` | cadence of AION's own Facebook text/photo/Reel posts |

## The Claude clip lane

1. In a working session Claude renders a clip (code-rendered animation, Thai
   narration, subtitles; vertical 9:16, 15-90 s, under 95 MB) and commits two
   files to `content/claude_clips/ready/`: `<date>-<slug>.mp4` and
   `<date>-<slug>.json`:

   ```json
   {"id": "2026-12-16-moon", "title": "...", "caption": "...", "description": "...",
    "hashtags": ["..."], "language": "th", "sources": ["https://..."], "topic": "..."}
   ```
2. `.github/workflows/claude-clip-daily.yml` runs `python main.py
   run-claude-clip-publish` at 18:05 Bangkok (retries 19:05 and 20:05). It
   posts the oldest clip that passes the gates (source url present, 9:16,
   15-90 s, caption claim-safety >= 5), one clip per Bangkok day.
3. Each platform is attempted independently and checkpointed in
   `<id>.status.json`; a retry only touches the platform that failed. When all
   enabled platforms have it, the mp4 is deleted and the metadata moves to
   `content/claude_clips/published/`.
4. An empty queue posts nothing and leaves a `claude-clip-queue-empty` warning
   annotation. Keep at least a few days of clips ahead.

## Paused (restore the cron lines to resume)

`assemble-creator-episode`, `creator-motion-production`, `creator-queue-quality`,
`creator-scene-production`, `release-readiness`, `research-to-story`,
`thai-dub`, `thai-facebook-reels`, `youtube-creator`, `youtube-release-recovery`,
`youtube-release-watchdog`, `youtube-publication-drift`. Learning, reflection,
evolution, comment replies and the Facebook/Instagram feedback readers keep
running.
