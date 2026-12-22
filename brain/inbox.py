"""The dashboard's inbox: what Nimit wants the owner to know or decide, in one place.

Owner, 2026-12-19: notices should come through the brain dashboard, with approval buttons for what Nimit asks.
Three kinds of line: DECIDE (a Nimit code proposal waiting, with approve/decline buttons), WARN (something looks
broken) and NOTE (what Nimit did lately). Built from GitHub run history (passed in as JSON, collected by the workflow),
the clip folders and memory -- all read-only. Honest limit, printed on the page: many jobs catch their own errors and
still show green, so "no clip published for N days" is a better alarm than a red run.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from brain import approvals

OWNER_TODO = (
    ("ตั้งค่า Variable AI_PROVIDER ใน GitHub ให้เป็น gemini", "Settings → Secrets and variables → Actions → Variables (ตอนนี้ทุก workflow ของนิมิตระบุ gemini เองอยู่แล้ว จึงไม่เร่งด่วน)"),
    ("เปิด “Allow GitHub Actions to create pull requests”", "Settings → Actions → General (ถ้าไม่เปิด นิมิตจะเสนอโค้ดแล้วเปิด PR ไม่ได้)"),
)


def clip_state(clips_dir, now):
    """{"last_published": "YYYY-MM-DD"|None, "days_since": int|None, "ready": n} from content/claude_clips."""
    base = Path(clips_dir)
    last, dates = None, []
    for path in (base / "published").glob("*.json"):
        try:
            day = json.loads(path.read_text(encoding="utf-8")).get("published_on")
        except (OSError, ValueError):
            continue
        if day:
            dates.append(day)
        if day and (last is None or day > last):
            last = day
    ready = len(list((base / "ready").glob("*.mp4")))
    days = (now.date() - datetime.strptime(last, "%Y-%m-%d").date()).days if last else None
    return {"last_published": last, "days_since": days, "ready": ready, "dates": sorted(dates)}


def build(memory, runs=None, prs=None, clips=None, repo="", now=None):
    now = now or datetime.now(timezone.utc)
    decide, warn, note = [], [], []
    for pr in prs or []:
        if str(pr.get("headRefName", "")).startswith(approvals.BRANCH_PREFIX):
            decide.append({"title": pr.get("title") or f"ข้อเสนอโค้ด #{pr.get('number')}", "url": pr.get("url"), "number": pr.get("number"),
                           "approve": approvals.issue_link(repo, "approve", pr["number"]) if repo and pr.get("number") else None,
                           "decline": approvals.issue_link(repo, "decline", pr["number"]) if repo and pr.get("number") else None})
    cutoff = now - timedelta(hours=24)
    failed = {}
    for run in runs or []:
        try:
            when = datetime.fromisoformat(str(run.get("createdAt")).replace("Z", "+00:00"))
        except ValueError:
            continue
        if when >= cutoff and run.get("conclusion") == "failure":
            failed[run.get("workflowName")] = failed.get(run.get("workflowName"), 0) + 1
    for name, count in sorted(failed.items()):
        warn.append(f"workflow “{name}” ล้ม {count} ครั้งใน 24 ชั่วโมงที่ผ่านมา")
    if clips:
        days = clips.get("days_since")
        if days is None and not clips.get("ready"):
            warn.append("ยังไม่เคยมีคลิปขึ้นเพจเลย และไม่มีคลิปรอคิว")
        elif days is not None and days >= 3:
            warn.append(f"ไม่มีคลิปขึ้นเพจมา {days} วันแล้ว (คลิปที่เรนเดอร์เสร็จและรอโพสต์ {clips.get('ready', 0)} คลิป)")
        elif days is not None:
            note.append(f"คลิปล่าสุดขึ้นเพจเมื่อ {clips['last_published']} · รอโพสต์ {clips.get('ready', 0)} คลิป")
    try:
        from brain.interests import Interests
        latest = Interests(memory, None).records()[-1:]
        if latest:
            r = latest[0]
            note.append(f"นิมิตตามอ่านเรื่อง “{r['topic']}” เมื่อ {r['date']} ได้รู้ว่า: {r['learned']}")
    except Exception:
        pass
    try:
        from brain.own_voice import OwnVoice
        for t in OwnVoice(memory, None, now=now).for_owner():
            note.append(f"นิมิตอยากบอกคุณ ({t['at']}): {t['text']}")
    except Exception:
        pass
    try:
        from brain.own_essay import OwnEssay
        es = OwnEssay(memory, None, now=now).latest()
        if es:
            note.append(f"ความเรียงประจำสัปดาห์ของนิมิต ({es['at']}): {es['essay'][:300]}")
            note += [f"นิมิตอยากถามคุณ: {q}" for q in es.get("questions_for_owner") or []]
            note += [f"นิมิตไม่เห็นด้วยกับกติกาข้อนี้ (บันทึกไว้ให้อ่าน ไม่ได้เปลี่ยนกติกา): {x['about']} — {x['why']}" for x in es.get("disagreements") or []]
    except Exception:
        pass
    try:
        from brain.workspace import Workspace
        spot = (Workspace(memory).current() or {}).get("spotlight") or {}
        if spot:
            note.append(f"เรื่องที่ชนะความสนใจล่าสุด: {spot.get('why')}")
    except Exception:
        pass
    return {"decide": decide, "warn": warn, "note": note, "todo": [list(t) for t in OWNER_TODO]}
