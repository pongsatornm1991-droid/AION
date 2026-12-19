"""A 30-day report on what Nimit measurably did and how well, with suggestions the owner can act on.

Owner, 2026-12-19. Everything here is arithmetic over stored records (forecast ledger, self-tests, workspace spotlights,
interests, lessons, continuity, posting logs, clip folder) for the last WINDOW days compared with the WINDOW days before them.
No model writes any of it, so nothing can be embellished. The suggestions are fixed rules over those numbers, each printed
with the numbers that triggered it; where there is too little data the report says so instead of drawing a conclusion.
"""

import json
from datetime import datetime, timedelta, timezone

WINDOW = 30
MIN_JUDGED = 20


def _records(memory, category):
    out = []
    for entry in memory.all(category):
        try:
            value = json.loads(entry.get("content") or "")
        except (TypeError, ValueError):
            continue
        if isinstance(value, dict):
            out.append((entry, value))
    return out


def _day(value):
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


class _Window:
    def __init__(self, start, end):
        self.start, self.end = start, end   # [start, end)

    def has(self, value):
        d = _day(value)
        return d is not None and self.start <= d < self.end


def _brier(pairs):
    return round(sum((p - o) ** 2 for p, o in pairs) / len(pairs), 3) if pairs else None


def build(memory, now=None, published_dates=(), days=WINDOW):
    now = now or datetime.now(timezone.utc)
    today = now.date()
    cur = _Window(today - timedelta(days=days - 1), today + timedelta(days=1))
    prev = _Window(cur.start - timedelta(days=days), cur.start)
    report = {"window": [cur.start.isoformat(), today.isoformat()], "days": days}

    # -- forecasts ---------------------------------------------------------------------------------
    from brain.predictions import Predictions
    made, resolved = Predictions(memory, None).ledger()

    def judged(window):
        return [(made[pid]["probability"], 1.0 if r["outcome"] == "yes" else 0.0) for pid, r in resolved.items()
                if pid in made and r.get("outcome") in {"yes", "no"} and window.has(r.get("resolved_on"))]

    now_pairs, prev_pairs = judged(cur), judged(prev)
    all_pairs = judged(_Window(datetime(2000, 1, 1).date(), today + timedelta(days=1)))
    hits = sum(1 for p, o in now_pairs if (p >= 0.5) == (o == 1.0))
    report["forecasts"] = {"made": sum(1 for p in made.values() if cur.has(p.get("made_on"))), "judged": len(now_pairs), "hits": hits,
                           "brier": _brier(now_pairs), "brier_before": _brier(prev_pairs), "judged_before": len(prev_pairs), "judged_total": len(all_pairs)}
    try:
        from brain import calibration
        raw = Predictions(memory, None).scored_pairs()
        report["calibration"] = calibration.report(raw)
    except Exception:
        report["calibration"] = {}
    try:
        from brain.lessons import Lessons
        les = Lessons(memory, None)
        report["lessons"] = {"new": sum(1 for r in les.records() if cur.has(r.get("date"))), "total": len(les.records()), "effect": les.effect()}
    except Exception:
        report["lessons"] = {}

    # -- self knowledge ----------------------------------------------------------------------------------
    quiz = None
    for _, r in _records(memory, "self_tests"):
        for result in r.get("results") or []:
            if result.get("test") == "confidence-quiz" and result.get("status") == "scored":
                quiz = dict(result, date=r.get("date"))
    report["quiz"] = {k: quiz[k] for k in ("date", "accuracy", "mean_confidence", "overconfidence")} if quiz else None
    cont = [r for _, r in _records(memory, "continuity")]
    report["continuity"] = {"weeks": sum(1 for r in cont if cur.has(r.get("date"))),
                            "changed": sum(len(r.get("changed") or []) for r in cont if cur.has(r.get("date"))),
                            "held": sum(len(r.get("held") or []) for r in cont if cur.has(r.get("date")))}

    # -- attention, interests, dreams ----------------------------------------------------------------------
    spots = {}
    for _, r in _records(memory, "workspace"):
        if cur.has(r.get("date")):
            src = (r.get("spotlight") or {}).get("source")
            if src:
                spots[src] = spots.get(src, 0) + 1
    report["attention"] = {"days": sum(spots.values()), "by_source": dict(sorted(spots.items(), key=lambda kv: -kv[1]))}
    topics = {}
    for _, r in _records(memory, "interests"):
        if cur.has(r.get("date")):
            topics.setdefault(str(r.get("topic")), set()).add(r.get("date"))
    report["interests"] = {"days": sum(len(v) for v in topics.values()), "topics": dict(sorted(((k, len(v)) for k, v in topics.items()), key=lambda kv: -kv[1]))}
    report["dreams"] = {"nights": sum(1 for _, r in _records(memory, "dreams") if cur.has(r.get("date")))}

    # -- output -----------------------------------------------------------------------------------------------
    fb = sum(1 for e in memory.all("social_language_log") if "platform=facebook" in str(e.get("content")) and cur.has(e.get("timestamp")))
    fb_prev = sum(1 for e in memory.all("social_language_log") if "platform=facebook" in str(e.get("content")) and prev.has(e.get("timestamp")))
    emergencies = sum(1 for e in memory.all("emergency_reports") if cur.has(e.get("timestamp")))
    report["output"] = {"facebook_posts": fb, "facebook_posts_before": fb_prev, "clips": sum(1 for d in published_dates if cur.has(d)),
                        "clips_before": sum(1 for d in published_dates if prev.has(d)), "emergency_ledger_entries": emergencies}

    # -- how old the record is (so nobody reads a 5-day-old system as a 30-day trend) ---------------------------
    stamps = [_day(e.get("timestamp")) for cat in ("workspace", "predictions", "interests", "dreams") for e in memory.all(cat)]
    stamps = [d for d in stamps if d]
    report["age_days"] = (today - min(stamps)).days + 1 if stamps else 0
    report["suggestions"] = suggestions(report)
    return report


def suggestions(r):
    out = []
    f, c = r["forecasts"], r.get("calibration") or {}
    if r["age_days"] < r["days"]:
        out.append(("ข้อมูลยังน้อย", f"ระบบมีบันทึกมาแค่ {r['age_days']} วัน จาก {r['days']} วันของรายงาน ตัวเลขด้านล่างเป็นภาพเริ่มต้น ไม่ใช่แนวโน้ม"))
    if f["judged_total"] < MIN_JUDGED:
        out.append(("อย่าเพิ่งสรุปความแม่นของคำทำนาย", f"ตัดสินผลได้ {f['judged_total']} เรื่อง ต้องอย่างน้อย {MIN_JUDGED} เรื่องถึงจะปรับความมั่นใจอัตโนมัติและเชื่อคะแนนได้"))
    elif f["brier"] is not None and f["judged"] >= 10 and f["brier"] >= 0.25:
        out.append(("คำทำนายไม่ดีกว่าเดาครึ่งต่อครึ่ง", f"Brier {f['brier']} จาก {f['judged']} เรื่อง (0.25 = ตอบ 50% ทุกครั้ง) ควรลดความมั่นใจหรือเลือกข่าวที่ตัดสินง่ายขึ้น"))
    if c.get("active"):
        out.append(("ระบบปรับความมั่นใจอยู่", f"ตัวคูณ {c['k']} (ความมั่นใจที่ระบุเทียบกับที่เกิดจริงต่างกัน) ถ้าเลข {'น้อยกว่า' if c['k'] < 1 else 'มากกว่า'} 1 มาก ให้ดูว่าหัวข้อข่าวที่เลือกเหมาะไหม"))
    q = r.get("quiz")
    if q and abs(q.get("overconfidence", 0)) >= 0.2:
        word = "มั่นใจเกินจริง" if q["overconfidence"] > 0 else "มั่นใจต่ำกว่าความรู้จริง"
        out.append(("แบบทดสอบความมั่นใจ", f"{word}: ถูก {round(q['accuracy'] * 100)}% แต่มั่นใจเฉลี่ย {round(q['mean_confidence'] * 100)}% (ทดสอบเมื่อ {q['date']}, 8 ข้อ จึงเป็นสัญญาณหยาบ)"))
    topics = r["interests"]["topics"]
    if r["interests"]["days"] >= 5 and topics and max(topics.values()) / r["interests"]["days"] >= 0.6:
        top = next(iter(topics))
        out.append(("เรื่องที่ตามอ่านกระจุกตัว", f"“{top}” คิดเป็น {max(topics.values())} จาก {r['interests']['days']} วัน ระบบบังคับเปลี่ยนหลังครบ 3 วันติด แต่ถ้ายังกลับมาเรื่องเดิมบ่อย อาจต้องปรับ prompt"))
    att = r["attention"]
    if att["days"] >= 10 and att["by_source"] and max(att["by_source"].values()) / att["days"] >= 0.5:
        src, n = next(iter(att["by_source"].items()))
        out.append(("ความสนใจกระจุกที่แหล่งเดียว", f"แหล่ง “{src}” ชนะ {n} จาก {att['days']} วัน ลองดูว่าแหล่งอื่นส่งเรื่องเข้าแข่งน้อยเกินไปหรือไม่"))
    o = r["output"]
    days_with_data = min(r["days"], max(r["age_days"], 1))
    if o["clips"] < days_with_data / 2:
        out.append(("คลิปขึ้นเพจน้อย", f"ขึ้นเพจ {o['clips']} คลิปใน {days_with_data} วันที่ระบบทำงาน (เป้าคือวันละ 1 คลิป) ดูกล่องข้อความถึงคุณว่าเรนเดอร์ติดขัดตรงไหน"))
    if o["facebook_posts"] == 0:
        out.append(("ไม่พบโพสต์ข้อความบน Facebook ในบันทึก", "อาจโพสต์ไม่ผ่านด่านตรวจทั้งหมด หรือบันทึกไม่ครบ ควรเปิดดูเพจจริง เพราะระบบนี้มองเห็นเพจไม่ได้"))
    if not out:
        out.append(("ไม่พบสิ่งผิดปกติตามกติกาที่ตั้งไว้", "ตัวเลขทุกตัวอยู่ในเกณฑ์ที่กำหนด"))
    return [{"title": t, "why": w} for t, w in out]
