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

## Where the clips come from: AION's own thinking

The clip is AION's thought told as pictures, not a topic someone picked.

1. **`thought-brief.yml`** (daily 07:40 Bangkok, `brain/thought_brief.py`): AION
   picks one real recorded item -- a belief, an open question, something it
   learned (with sources), or a change it made to itself -- never one it
   already used, weighted by what viewers responded to, and retells it as 5-7
   Thai beats, each with a picture motif. The same claim-safety and
   no-robotic-jargon gates as every AION post apply; it may state what was
   recorded, inferred and still unknown, never feelings or consciousness. Output:
   `content/claude_clips/briefs/<id>.json`.
2. **Claude renders a brief** into an ink-wash clip in a working session
   (`tools/render_ink_clip.py`, Remotion project in `studio/inkwash`) and
   queues it in `ready/` for the 18:05 post. Review a clip before queueing it.
3. **`content-evolution.yml`** (weekly): the YouTube numbers of published clips
   re-weight how often each kind of story is told.

### What AION may change by itself, and what it may not

AION evolves without asking only where nothing can go wrong: the weights of
story kinds (`brain/content_evolution.py`, bounded 0.3-3.0, at most 25% per
week, needs 4+ measured clips over 2+ kinds, every change written to memory as
a lesson with before/after). Source code, secrets, spending limits, safety
policy and what is posted where remain proposals that a human approves
(`brain/evolution.py`, `improvement-approvals`).

## Paused (restore the cron lines to resume)

`assemble-creator-episode`, `creator-motion-production`, `creator-queue-quality`,
`creator-scene-production`, `release-readiness`, `research-to-story`,
`thai-dub`, `thai-facebook-reels`, `youtube-creator`, `youtube-release-recovery`,
`youtube-release-watchdog`, `youtube-publication-drift`. Learning, reflection,
evolution, comment replies and the Facebook/Instagram feedback readers keep
running.

## Public name

The audience-facing name is **Nimit (นิมิต)**, formerly AION (`core/persona.json`, read by
`brain/persona.py`). Only text spoken or written to viewers uses it; code, the repository and the
claim-safety rules keep AION. To rename again, edit `core/persona.json`; the platform channel
names are changed by the owner on each platform.

## Unattended (owner's instruction, 2026-12-15)

`hold_first_clips` is 0: Nimit's first clip is not held for approval. The remaining guards are
automatic: the publisher gates (source URL, 9:16, 15-90 s, claim-safety >= 5), the brief's own
claim-safety and style gates, a Telegram message after every post, and a Telegram message when a
day ends with nothing posted. To get the review step back, set `hold_first_clips` to 1.

## How Nimit grows (all measurable, none touches code or policy)

- `predictions.yml` (daily): forecasts from the news with a stated probability, scored later (hits, Brier).
- `night-dream.yml` (nightly): tensions between recorded memories, doubts, and one dream scene.
- `world-news.yml` (3-hourly): the reading; `content-evolution.yml` (weekly): story-kind weights from viewers.
- Drawing: `brain/brush_macros.py` lets the painter place whole shapes (ridge, bamboo, wave, figure...).
