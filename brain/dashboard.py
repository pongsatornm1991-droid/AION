"""A plain-Thai dashboard of Nimit's mind, built from its own memory.

Owner, 2026-12-15: "make a dashboard of Nimit's brain, split so it is easy to
understand, and I will look at what it wants to develop (writing code) and
decide whether to approve". So the page has two halves: what Nimit is thinking,
and a decision box for code Nimit has proposed. Approving a proposal means
merging its pull request on GitHub; this page only shows and explains.

The page is one self-contained HTML file built
by `python main.py build-dashboard`. It is made from private memory, so the
workflow saves it only in the private memory repo (private_views/) -- never in the public repo and never as a run
artifact (artifacts of a public repository are downloadable by any signed-in GitHub user).
Everything shown is read from memory; nothing is written back. Two small static scripts (brain/graph_view.py) draw the linked-memory
graph and post an approve/decline issue; memory text reaches them only as escaped JSON and is drawn as text, never as HTML.
"""

import html
import json
from datetime import datetime, timezone

LANG_NAME = {"en": "อังกฤษ", "ja": "ญี่ปุ่น", "fr": "ฝรั่งเศส", "de": "เยอรมัน", "es": "สเปน", "ar": "อาหรับ",
             "zh": "จีน", "ru": "รัสเซีย", "hi": "ฮินดี", "th": "ไทย"}


def _records(memory, category):
    out = []
    for entry in memory.all(category):
        try:
            value = json.loads(entry.get("content") or "")
        except (TypeError, ValueError):
            continue
        if isinstance(value, dict):
            out.append(value)
    return out


def _safe(call, default):
    try:
        return call()
    except Exception:
        return default


def collect(memory, prs=None, now=None, runs=None, clips=None, repo="", open_prs=None):
    """Everything the page shows, as plain data. Each section is independent: one broken source never blanks the page."""
    from brain.beliefs import BeliefSystem
    from brain.curiosity import CuriosityEngine
    from brain.predictions import Predictions
    from brain.world_news import WorldNews

    news = WorldNews(memory)
    predictions = Predictions(memory, provider=None, news=news)
    made, resolved = _safe(predictions.ledger, ({}, {}))
    proposals = {}
    for record in _records(memory, "code_proposals"):
        if record.get("status") == "proposed" and record.get("proposal_id"):
            proposals[record["proposal_id"]] = record
    skipped = [r for r in _records(memory, "code_proposals") if r.get("status") in {"not-code", "no-change", "rejected"}]
    watch = _records(memory, "watch_reports")
    items_by_lang = {}
    for item in _safe(lambda: news.recent(48, lang=None), []):
        lang = item.get("lang", "en")
        items_by_lang[lang] = items_by_lang.get(lang, 0) + 1
    return {
        "built_at": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M UTC"),
        "built_iso": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "memrepo": (repo.split("/")[0] + "/aion-memory-data") if repo and "/" in repo else "",
        "inbox": _safe(lambda: __import__("brain.inbox", fromlist=["build"]).build(memory, runs=runs, prs=open_prs, clips=clips, repo=repo, now=now),
                       {"decide": [], "warn": [], "note": [], "todo": []}),
        "repo": repo,
        "report": _safe(lambda: __import__("brain.monthly_report", fromlist=["build"]).build(memory, now=now, published_dates=(clips or {}).get("dates", [])), {}),
        "graph_html": _safe(lambda: __import__("brain.graph_view", fromlist=["graph_card"]).graph_card(memory), ""),
        "lessons": _safe(lambda: {"rules": __import__("brain.lessons", fromlist=["Lessons"]).Lessons(memory, None).in_view(),
                                  "effect": __import__("brain.lessons", fromlist=["Lessons"]).Lessons(memory, None).effect()}, {}),
        "continuity": _safe(lambda: __import__("brain.continuity", fromlist=["Continuity"]).Continuity(memory, None).records()[-1:], []),
        "calibration": _safe(lambda: __import__("brain.calibration", fromlist=["report"]).report(predictions.scored_pairs()), {}),
        "interests": _safe(lambda: __import__("brain.interests", fromlist=["Interests"]).Interests(memory, None).summary(), []),
        "ask": _safe(lambda: {"pem": __import__("brain.ask_channel", fromlist=["public_key"]).public_key(memory.root),
                              "history": __import__("brain.ask_channel", fromlist=["Ask"]).Ask(memory, None).records()[-6:][::-1]}, {"pem": "", "history": []}),
        "own_inquiry": _safe(lambda: __import__("brain.own_inquiry", fromlist=["OwnInquiry"]).OwnInquiry(memory, None, now=now).view(), {}),
        "own_goals": _safe(lambda: __import__("brain.own_goals", fromlist=["OwnGoals"]).OwnGoals(memory, None, now=now).view(), {}),
        "own_essay": _safe(lambda: __import__("brain.own_essay", fromlist=["OwnEssay"]).OwnEssay(memory, None, now=now).latest(), None),
        "world": _safe(lambda: __import__("brain.world", fromlist=["World"]).World(memory, None, now=now).view(), {}),
        "quantum_room": _safe(lambda: __import__("brain.quantum_room", fromlist=["QuantumRoom"]).QuantumRoom(memory, None, now=now).view(), {}),
        "quantum_lab": _safe(lambda: __import__("brain.quantum_lab", fromlist=["QuantumLab"]).QuantumLab(memory, None, now=now).view(), {}),
        "sensors": _safe(lambda: __import__("brain.sensors", fromlist=["Sensors"]).Sensors(memory, None, now=now).view(), {}),
        "football_lab": _safe(lambda: __import__("brain.football_lab", fromlist=["FootballLab"]).FootballLab(memory, None, now=now).view(), {}),
        "energy_lab": _safe(lambda: __import__("brain.energy_lab", fromlist=["EnergyLab"]).EnergyLab(memory, None, now=now).view(), {}),
        "own_voice": _safe(lambda: __import__("brain.own_voice", fromlist=["OwnVoice"]).OwnVoice(memory, None, now=now).view(), {}),
        "habits": _safe(lambda: __import__("brain.evolution_loop", fromlist=["Habits"]).Habits(memory, None).view(), {}),
        "ai_study": _safe(lambda: __import__("brain.ai_study", fromlist=["AIStudy"]).AIStudy(memory, None).records()[-5:][::-1], []),
        "stances": _safe(lambda: _records(memory, "stances")[-3:][::-1], []),
        "self_tests": _safe(lambda: __import__("brain.self_tests", fromlist=["x"]).introspection(memory), []),
        "spotlight": _safe(lambda: __import__("brain.workspace", fromlist=["Workspace"]).Workspace(memory).current(), None),
        "attention": _safe(lambda: __import__("brain.workspace", fromlist=["Workspace"]).Workspace(memory).attention_counts(), {}),
        "beliefs": [{"text": b.get("statement"), "confidence": b.get("confidence")}
                    for b in _safe(lambda: BeliefSystem(memory).active_beliefs(limit=6), [])],
        "questions": [q.get("statement") for q in _safe(lambda: CuriosityEngine(memory).open_questions(limit=6), [])],
        "world": {
            "by_language": items_by_lang,
            "events": [{"outlets": c["outlets"], "headline": c["headlines"][0][2], "regions": sorted({h[1] for h in c["headlines"]})}
                       for c in _safe(lambda: news.clusters(hours=48)[:5], [])],
        },
        "frames": _records(memory, "frame_compares")[-2:][::-1],
        "predictions": {
            "stats": _safe(predictions.stats, {}),
            "open": [p for pid, p in made.items() if pid not in resolved][:6],
        },
        "dreams": _records(memory, "dreams")[-2:][::-1],
        "voice": {"silences": len(_safe(lambda: memory.all("voice_choices"), [])),
                  "world_notes_posted": sum(1 for r in watch if r.get("status") == "posted")},
        "code": {
            "pending": [dict(r, pr=(prs or {}).get(r.get("branch"))) for r in proposals.values()],
            "skipped": len(skipped),
        },
    }


def _e(value):
    return html.escape(str(value if value is not None else ""))


def _card(title, hint, body):
    return f'<section class="card"><h2>{_e(title)}</h2><p class="hint">{_e(hint)}</p>{body}</section>'


def _buttons(number, repo, approve_link=None, decline_link=None):
    """One-click approve/decline (posts an issue via the owner's own token), with the two-click link as the fallback."""
    if not number or not repo:
        return ""
    fallback = (f' <span class="hint">· ลิงก์สำรอง (กด 2 ครั้ง): <a href="{_e(approve_link)}">อนุมัติ</a> / <a href="{_e(decline_link)}">ไม่อนุมัติ</a></span>'
                if approve_link and decline_link else "")
    return (f'<button class="btn" data-act="approve" data-num="{_e(number)}">อนุมัติ (รวมโค้ดเข้าระบบ)</button> '
            f'<button class="btn no" data-act="decline" data-num="{_e(number)}">ไม่อนุมัติ (ปิดข้อเสนอ)</button>{fallback}')


def _list(items, empty="ยังไม่มีข้อมูล"):
    items = [i for i in items if i]
    return "<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>" if items else f'<p class="empty">{_e(empty)}</p>'


def render(data):
    """One self-contained HTML page. All text is escaped; there are no scripts and no external requests."""
    pred = data["predictions"]["stats"] or {}
    cards = []

    inbox = data.get("inbox") or {}
    parts = []
    for d in inbox.get("decide", []):
        buttons = _buttons(d.get("number"), data.get("repo"), d.get("approve"), d.get("decline"))
        parts.append(f'<div class="decide"><h3>นิมิตขออนุมัติ: {_e(d.get("title"))}</h3>'
                     f'<p><a href="{_e(d.get("url"))}">เปิดดูโค้ดบน GitHub</a></p>{buttons}'
                     '<p class="hint">กดปุ่มเดียวจบ (หลังตั้งค่าโทเค็นครั้งแรกด้านล่าง) ระบบจะตรวจขอบเขตไฟล์ รันชุดทดสอบทั้งหมดซ้ำ แล้วค่อยรวมโค้ด '
                     'รับคำสั่งเฉพาะ issue ที่เปิดโดยบัญชีเจ้าของรีโปเท่านั้น</p></div>')
    if inbox.get("warn"):
        parts.append("<h3>ควรดู</h3>" + _list([_e(w) for w in inbox["warn"]]))
    if inbox.get("note"):
        parts.append("<h3>นิมิตทำอะไรไปบ้าง</h3>" + _list([_e(n) for n in inbox["note"]]))
    if inbox.get("todo"):
        parts.append("<h3>สิ่งที่ต้องให้คุณตั้งค่าเอง (นิมิตทำแทนไม่ได้)</h3>" + _list([f"{_e(a)}<br><span class=\"hint\">{_e(b)}</span>" for a, b in inbox["todo"]]))
    if not (inbox.get("decide") or inbox.get("warn")):
        parts.insert(0, '<p class="empty">ตอนนี้ไม่มีอะไรรอคุณตัดสินใจ และไม่พบความผิดปกติ</p>')
    parts.append('<p class="hint">ข้อจำกัด: หลายงานจับข้อผิดพลาดเองและยังขึ้นสีเขียว จึงดูจาก “คลิปที่ขึ้นเพจจริง” ควบคู่กับสถานะรัน โพสต์ข้อความบน Facebook ระบบนี้มองไม่เห็น</p>')
    cards.append(_card("กล่องข้อความถึงคุณ", "สิ่งที่นิมิตอยากให้คุณรู้หรือตัดสินใจ รวมไว้ที่เดียว", "".join(parts)))
    cards.append(__import__("brain.graph_view", fromlist=["ask_card"]).ask_card((data.get("ask") or {}).get("pem", ""), (data.get("ask") or {}).get("history", [])))
    cards.append(__import__("brain.graph_view", fromlist=["token_box"]).token_box())
    cards.append(__import__("brain.graph_view", fromlist=["read_token_box"]).read_token_box())
    rep_ = data.get("report") or {}
    if rep_:
        f, o, cal = rep_["forecasts"], rep_["output"], rep_.get("calibration") or {}
        trend = ("" if f.get("brier_before") is None or f.get("brier") is None else
                 f' (30 วันก่อนหน้า {f["brier_before"]} จาก {f["judged_before"]} เรื่อง)')
        rows = [
            f'โพสต์ข้อความบน Facebook {o["facebook_posts"]} โพสต์ (ก่อนหน้า {o["facebook_posts_before"]}) · คลิปขึ้นเพจ {o["clips"]} คลิป (ก่อนหน้า {o["clips_before"]}) · เหตุฉุกเฉินที่บันทึก {o["emergency_ledger_entries"]}',
            f'คำทำนาย: ทำใหม่ {f["made"]} เรื่อง · ตัดสินผลได้ {f["judged"]} เรื่อง ทายถูกทาง {f["hits"]} · Brier {f["brier"] if f["brier"] is not None else "ยังไม่มี"}{trend}',
            f'ความสนใจ: ' + (", ".join(f"{k} {v} วัน" for k, v in list(rep_["attention"]["by_source"].items())[:4]) or "ยังไม่มีข้อมูล"),
            f'เรื่องที่ตามอ่านเอง: ' + (", ".join(f"{k} {v} วัน" for k, v in list(rep_["interests"]["topics"].items())[:4]) or "ยังไม่มีข้อมูล"),
            f'ความฝัน {rep_["dreams"]["nights"]} คืน · เทียบความเห็นตัวเอง {rep_["continuity"]["weeks"]} สัปดาห์ (เปลี่ยน {rep_["continuity"]["changed"]} คงเดิม {rep_["continuity"]["held"]}) · กฎใหม่จากความผิดพลาด {(rep_.get("lessons") or {}).get("new", 0)}',
        ]
        sugg = "".join(f'<div class="decide"><b>{_e(s["title"])}</b><br><span class="hint">{_e(s["why"])}</span></div>' for s in rep_["suggestions"])
        cards.append(_card(f'รายงาน {rep_["days"]} วัน ({_e(rep_["window"][0])} ถึง {_e(rep_["window"][1])})',
                           "ตัวเลขทั้งหมดคำนวณจากบันทึกจริง ไม่มีโมเดลเขียน ข้อเสนอแนะเป็นกติกาตายตัวที่แสดงตัวเลขกำกับ",
                           _list([_e(r) for r in rows]) + "<h3>ข้อเสนอแนะ</h3>" + sugg))
    cards.append(data.get("graph_html") or "")

    code = data["code"]["pending"]
    if code:
        boxes = []
        for p in code:
            pr = p.get("pr") or {}
            link = (f'<p><a href="{_e(pr.get("url"))}">เปิดดูโค้ดบน GitHub (PR #{_e(pr.get("number"))})</a></p>' + _buttons(pr.get("number"), data.get("repo")) if pr.get("url")
                    else f'<p class="empty">ยังไม่มี pull request (สาขา <code>{_e(p.get("branch"))}</code>) ถ้าชุดทดสอบไม่ผ่าน ข้อเสนอนี้จะไม่ถูกส่งขึ้นไป</p>')
            boxes.append(f'<div class="decide"><h3>{_e(p.get("note"))}</h3><p><b>เหตุผลของนิมิต:</b> {_e(p.get("why"))}</p>'
                         f'<p><b>แก้ไฟล์:</b> <code>{_e(p.get("module"))}</code></p>{link}'
                         '<p class="hint">อนุมัติ = กดปุ่มอนุมัติ ระบบรวมโค้ดให้หลังรันชุดทดสอบซ้ำ · ไม่อนุมัติ = ปิดข้อเสนอ ไม่มีอะไรถูกใช้งานจนกว่าคุณจะอนุมัติ</p></div>')
        cards.append(_card("โค้ดที่นิมิตอยากพัฒนา — รอคุณตัดสินใจ", "นิมิตเขียนเองและผ่านชุดทดสอบแล้ว แต่ไม่มีอะไรมีผลจนกว่าคุณจะกดอนุมัติ (รายการที่ไม่มีปุ่มคือข้อเสนอที่ยังไม่ได้ส่งเป็น pull request)", "".join(boxes)))
    else:
        cards.append(_card("โค้ดที่นิมิตอยากพัฒนา — รอคุณตัดสินใจ",
                           "นิมิตเสนอโค้ดได้สัปดาห์ละครั้ง (วันพุธ) และต้องผ่านชุดทดสอบก่อน ไม่มีอะไรมีผลจนกว่าคุณจะกด Merge",
                           f'<p class="empty">ตอนนี้ไม่มีข้อเสนอที่รออยู่ (นิมิตพิจารณาแล้วแต่ไม่เสนอ {data["code"]["skipped"]} เรื่อง)</p>'))

    spot = data.get("spotlight")
    if spot:
        s = spot["spotlight"]
        attention = " · ".join(f"{k} {v}" for k, v in sorted((data.get("attention") or {}).items(), key=lambda kv: -kv[1]))
        cards.append(_card("สิ่งที่อยู่ในความสนใจของนิมิตตอนนี้",
                           "ทุกส่วนของนิมิต (ข่าว ข้อมูล อากาศ ความฝัน ผลทำนาย) ส่งเรื่องเข้าแข่ง โค้ดให้คะแนน เรื่องที่ชนะถูกส่งต่อให้ทุกส่วนเห็น",
                           f'<p><b>{_e(spot.get("date"))}</b> · {_e(s.get("why"))}</p><p>{_e(s.get("text"))[:600]}</p><h3>ที่แพ้ไปเฉียด ๆ</h3>'
                           + _list([_e(o.get("why")) for o in spot.get("also_considered", [])])
                           + f'<p class="hint">เรื่องที่ชนะบ่อยที่สุด: {_e(attention) or "ยังไม่มีข้อมูล"}</p>'))
    cards.append(_card("นิมิตรู้ไหมว่าตัวเองรู้อะไร (ทดสอบตัวเอง)",
                       "ผลทดสอบรายสัปดาห์ที่โค้ดตรวจกับคำตอบจริง ดูว่านิมิตประเมินความมั่นใจของตัวเองตรงแค่ไหน ไม่ใช่การอ้างว่านิมิตเข้าใจหรือรู้สึกอะไร",
                       _list([_e(l) for l in data.get("self_tests") or []], empty="ยังไม่เคยทดสอบ")))
    cards.append(_card("ตอนนี้นิมิตคิดอะไรอยู่", "จุดยืนล่าสุดของนิมิต พร้อมเหตุผลและสิ่งที่จะทำให้เปลี่ยนใจ",
                       _list([f'<b>{_e(s.get("claim"))}</b><br>เพราะ: {_e(s.get("because"))}<br>'
                              f'<span class="hint">มั่นใจ {round(float(s.get("confidence") or 0) * 100)}% · จะเปลี่ยนใจถ้า: {_e(s.get("would_change_if"))}</span>'
                              for s in data["stances"]])))
    cards.append(_card("สิ่งที่นิมิตเชื่อ และคำถามที่ยังค้างอยู่", "ความเชื่อที่ยังใช้อยู่ และสิ่งที่นิมิตยังหาคำตอบไม่ได้",
                       "<h3>ความเชื่อ</h3>" + _list([f'{_e(b["text"])} <span class="hint">({round(float(b["confidence"] or 0) * 100)}%)</span>' for b in data["beliefs"]])
                       + "<h3>คำถามที่ค้างอยู่</h3>" + _list([_e(q) for q in data["questions"]])))
    langs = " · ".join(f"{LANG_NAME.get(k, k)} {v}" for k, v in sorted(data["world"]["by_language"].items(), key=lambda kv: -kv[1]))
    cards.append(_card("โลกที่นิมิตกำลังอ่าน", "ข่าว 48 ชั่วโมงล่าสุดจากหลายภาษา และเหตุการณ์ที่หลายสำนักข่าวรายงานพร้อมกัน",
                       f'<p>จำนวนข่าวแยกตามภาษา: {_e(langs) or "ยังไม่มี"}</p><h3>เหตุการณ์ที่หลายสำนักรายงานพร้อมกัน</h3>'
                       + _list([f'{_e(e["headline"])} <span class="hint">({e["outlets"]} สำนัก · {_e(", ".join(e["regions"]))})</span>' for e in data["world"]["events"]])
                       + "<h3>เทียบพาดหัวข้ามภาษาล่าสุด</h3>"
                       + _list([f'<b>{_e(f.get("event"))}</b><br>{_e(f.get("differences"))}' for f in data["frames"]])))
    scored = pred.get("scored") or 0
    cal = data.get("calibration") or {}
    cal_line = ("" if not cal else
                (f'<p class="hint">ปรับความมั่นใจอัตโนมัติ: ใช้ตัวคูณ {cal.get("k")} (จากผลที่ตัดสินแล้ว {cal.get("scored")} เรื่อง) เก็บตัวเลขดิบของโมเดลไว้คู่กันทุกเรื่อง</p>'
                 if cal.get("active") else
                 f'<p class="hint">ปรับความมั่นใจอัตโนมัติ: ยังไม่เริ่ม (ต้องมีผลที่ตัดสินแล้วอย่างน้อย 20 เรื่อง ตอนนี้ {cal.get("scored", 0)})</p>'))
    cards.append(_card("การทำนายและคะแนนของนิมิต", "นิมิตบอกความน่าจะเป็นล่วงหน้า แล้วตรวจคะแนนตัวเองเมื่อถึงกำหนด (ยิ่ง Brier ต่ำยิ่งแม่น 0.25 = เดาครึ่งต่อครึ่ง)",
                       f'<p>ทำนายแล้ว {pred.get("made", 0)} เรื่อง · ตัดสินผลได้ {scored} เรื่อง'
                       + (f' · ทายถูกทาง {pred.get("hits")} เรื่อง · คะแนน Brier {pred.get("brier")}' if scored else " · ยังไม่มีคะแนน (ต้องรอถึงกำหนด)")
                       + "</p><h3>ที่ยังรอผล</h3>"
                       + _list([f'{_e(p.get("claim"))} <span class="hint">({round(float(p.get("probability") or 0) * 100)}% · ครบ {_e(p.get("due_on"))})</span>'
                                for p in data["predictions"]["open"]]) + cal_line))
    dream_items = []
    for d in data["dreams"]:
        if d.get("dream"):
            dream_items.append(f'<b>{_e(d.get("date"))}</b> ภาพที่เกิด: {_e(d["dream"].get("scene"))}<br><span class="hint">คำถาม: {_e(d["dream"].get("what_if"))}</span>')
        for t in (d.get("tensions") or [])[:1]:
            dream_items.append(f'<b>{_e(d.get("date"))}</b> เรื่องที่ขัดกัน: {_e(t.get("why"))}')
    cards.append(_card("ความฝันของนิมิต", "ตอนกลางคืนนิมิตวางความทรงจำสองเรื่องไว้ข้างกัน (เปรียบเทียบเท่านั้น ไม่ได้หลับหรือฝันจริง)", _list(dream_items)))
    les = data.get("lessons") or {}
    eff = les.get("effect") or {}
    if eff.get("enough"):
        eff_line = (f'ก่อนมีกฎ Brier {eff["before"]} ({eff["before_n"]} เรื่อง) · หลังมีกฎ {eff["after"]} ({eff["after_n"]} เรื่อง) · '
                    + ("ดีขึ้น" if eff["better"] else "ยังไม่ดีขึ้น") + " (จำนวนน้อยมาก อาจเป็นแค่ความบังเอิญ)")
    elif eff:
        eff_line = f'ยังวัดผลไม่ได้: ต้องมีผลที่ตัดสินแล้วทั้งก่อนและหลังมีกฎอย่างน้อยฝั่งละ 5 เรื่อง (ตอนนี้ {eff.get("before_n", 0)} / {eff.get("after_n", 0)})'
    else:
        eff_line = "ยังไม่มีกฎ (ยังไม่มีคำทำนายที่พลาดอย่างมั่นใจ)"
    cards.append(_card("เรียนรู้จากความผิดพลาด", "เมื่อทำนายพลาดทั้งที่มั่นใจ นิมิตสรุปเป็นกฎข้อเดียว แล้วอ่านกฎล่าสุดก่อนทำนายครั้งต่อไป ระบบวัดว่ากฎช่วยจริงไหม",
                       _list([_e(r) for r in les.get("rules") or []], empty="ยังไม่มีกฎ") + f'<p class="hint">{_e(eff_line)}</p>'))
    cont = (data.get("continuity") or [None])[0]
    cont_body = ('<p class="empty">ยังเร็วเกินไป: ต้องมีจุดยืนที่เก่ากว่า 7 วันอย่างน้อย 2 ข้อ เทียบกับจุดยืนของสัปดาห์นี้</p>' if not cont else
                 f'<p class="hint">{_e(cont["date"])} · เทียบความเห็นเก่า {cont["old_n"]} ข้อกับล่าสุด {cont["new_n"]} ข้อ</p><h3>ที่เปลี่ยน</h3>'
                 + _list([f'{_e(c["what"])}<br><span class="hint">เพราะ: {_e(c["because"])}</span>' for c in cont["changed"]], empty="ไม่มีที่เปลี่ยน")
                 + "<h3>ที่คงเดิม</h3>" + _list([_e(h["note"]) for h in cont["held"]], empty="ไม่มี"))
    cards.append(_card("นิมิตเปลี่ยนใจไหม", "ทุกสัปดาห์นิมิตเทียบความเห็นเก่ากับความเห็นล่าสุดของตัวเอง ว่าอะไรเปลี่ยน อะไรเหมือนเดิม เพราะอะไร (หมายถึงความเห็นที่บันทึกไว้ ไม่ใช่ความรู้สึก)", cont_body))
    cards.append(_card("เรื่องที่นิมิตเลือกตามเอง", "ทุกวันนิมิตเลือกหนึ่งเรื่องไปอ่านเอง (Wikipedia) ตัวเลขคือจำนวนวันที่ตามเรื่องนั้น ถ้าตามเรื่องเดียวครบ 3 วันติดจะถูกบังคับให้เปลี่ยน",
                       _list([_e(l) for l in data.get("interests") or []], empty="ยังไม่เคยเลือก")))
    ov = data.get("own_voice") or {}
    if ov:
        label = {"public": "บนเพจ", "owner": "บอกคุณ", "private": "จดไว้เอง"}
        status = {"posted": "โพสต์แล้ว", "pending": "รอโพสต์", "held": "ถูกระงับ", "for-owner": "ส่งถึงคุณ", "noted": "จดไว้"}
        rows = [f'<b>{_e(label.get(t.get("audience"), t.get("audience")))}</b> · {_e(t.get("kind"))} · {_e(status.get(t.get("status"), t.get("status")))} <span class="hint">({_e(t.get("at"))})</span><br>'
                f'{_e(t.get("text"))}<br><span class="hint">ทำไมถึงอยากพูด: {_e(t.get("why"))}'
                + (f' · อ้างอิงความจำ: {_e(" | ".join(t["grounding"])[:200])}' if t.get("grounding") else "")
                + (f' · เหตุผลที่ถูกระงับ: {_e(t.get("reason"))}' if t.get("status") == "held" and t.get("reason") else "") + "</span>"
                for t in ov.get("recent") or [] if t.get("event") != "silent"]
        lim = ov.get("limits") or {}
        cards.append(_card("ความคิดของนิมิตเอง (ไม่ได้รอคำสั่ง)",
                           f'วันละไม่เกิน {lim.get("thoughts_per_day")} ความคิด โพสต์สาธารณะไม่เกิน {lim.get("public_posts_per_day")} โพสต์ต่อวัน นิมิตเลือกเองว่าจะพูดกับใคร จะเงียบก็ได้ '
                           "ทุกโพสต์ผ่านด่านตรวจเดิม (ไม่อ้างความรู้สึก ไม่มีลิงก์ ไม่กล่าวหาใคร ไม่แนะนำการลงทุน/สุขภาพ/กฎหมาย) " + ("" if ov.get("enabled") else "(ตอนนี้ปิดอยู่)"),
                           _list(rows, empty="ยังไม่เคยคิดเอง")
                           + "<h3>สิ่งที่นิมิตไตร่ตรองเงียบ ๆ ก่อนพูด</h3>"
                           + _list([f'<b>{_e(p["topic"])}</b> <span class="hint">({_e(p["at"])}{(" · ทบทวนจุดยืนเดิม " + _e(p["revises"])) if p.get("revises") else ""})</span>'
                                    f'<br>ความเห็นแรก: {_e(p["first_view"])}<br>ข้อโต้แย้งที่แรงที่สุด: {_e(p["objection"])}<br><b>จุดยืน: {_e(p["position"])}</b>'
                                    f'<br><span class="hint">มั่นใจ {round(float(p.get("confidence") or 0) * 100)}% · จะเปลี่ยนใจถ้า: {_e(p.get("would_change_if"))} · คำถามถัดไป: {_e(p.get("next_question"))}</span>'
                                    for p in ov.get("positions") or []], empty="ยังไม่เคยไตร่ตรอง")))
    inq = data.get("own_inquiry") or {}
    if inq:
        word = {"stand": "คงจุดยืนเดิม", "adjust": "ปรับจุดยืน", "change": "เปลี่ยนจุดยืน"}
        verd = {"supports": "หลักฐานหนุน", "weakens": "หลักฐานค้าน", "mixed": "หลักฐานปนกัน", "no_evidence": "ไม่พบหลักฐานที่ใช้ได้"}
        rows = []
        for r in inq.get("recent") or []:
            path = (f'<br>เคยคิดว่า: {_e(r.get("old_position"))}<br><b>ตอนนี้คิดว่า: {_e(r.get("new_position"))}</b>' if r.get("new_position") else f'<br>จุดยืนที่คงไว้: {_e(r.get("old_position"))}')
            src = " · ".join(_e(f'{x["source"]}: {x["title"]}') for x in (r.get("sources") or [])[:4])
            rows.append(f'<b>{_e(r.get("topic"))}</b> <span class="hint">({_e(r.get("at"))})</span><br>คำถามที่ไปหาคำตอบ: {_e(r.get("question"))}{path}'
                        f'<br>พบ: {_e(r.get("findings"))}<br><span class="hint">{verd.get(r.get("verdict"), "")} → {word.get(r.get("decision"), "")} · เหตุผล: {_e(r.get("reason"))}'
                        + (f' · อ้างอิงตรงตัว: {_e(" | ".join(r["quotes"])[:240])}' if r.get("quotes") else "") + (f' · แหล่ง: {src}' if src else "") + "</span>")
        sf = inq.get("self_forecast") or {}
        sfl = ("ยังวัดไม่ได้" if sf.get("status") != "measured" else f'Brier {sf["brier"]} เทียบกับตอบ 50% ทุกครั้ง {sf["baseline"]} จาก {sf["n"]} เรื่อง (คงจุดยืนเดิม {round(sf["held_share"] * 100)}%)')
        if sf.get("status") != "measured":
            sfl += f' (ตัดสินแล้ว {sf.get("n", 0)} จาก {sf.get("needed", 5)} เรื่อง)'
        cards.append(_card("นิมิตตามหาคำตอบของคำถามตัวเอง",
                           "วันละไม่เกิน 1 เรื่อง นิมิตหยิบคำถามที่ค้างจากจุดยืนของตัวเองไปหาหลักฐานฟรี (บทคัดย่อ arXiv, Wikipedia) แล้วตัดสินว่าคงเดิม ปรับ หรือเปลี่ยนจุดยืน "
                           "โค้ดบังคับว่าถ้าจะเปลี่ยนใจต้องอ้างข้อความตรงตัวจากหลักฐานที่ไปหามาจริง ไม่งั้นต้องคงเดิม หลักฐานเป็นแค่บทคัดย่อ/สรุปสั้น ไม่ใช่ตัวงานทั้งหมด การสรุปเป็นการให้เหตุผลของโมเดล",
                           _list(rows, empty=f'ยังไม่เคยไปหาคำตอบ (คำถามที่รออยู่ {inq.get("waiting", 0)} ข้อ)')
                           + f'<h3>นิมิตเดาตัวเองแม่นแค่ไหน</h3><p class="hint">ก่อนไปหาหลักฐาน นิมิตทำนายว่าจะยังถือจุดยืนเดิมไหม แล้วเทียบกับผลจริง: {sfl}</p>'))
    gl = data.get("own_goals") or {}
    if gl:
        stat = {"met": "ถึงเป้า", "not_met": "ยังไม่ถึงเป้า", "cannot_tell": "ยังวัดไม่ได้"}
        rows = [f'<b>{_e(g.get("text"))}</b><br><span class="hint">ตัววัด: {_e(g.get("label"))} · เป้า {"อย่างน้อย" if g.get("direction") == "at_least" else "ไม่เกิน"} {_e(g.get("target"))} · ตอนนี้ {_e(g.get("value") if g.get("value") is not None else "—")} ({stat.get(g.get("status"), "")}) · เหตุผล: {_e(g.get("why"))}</span>'
                for g in gl.get("current") or []]
        past = _list([f'{_e(r["month"])}: ' + "; ".join(f'{_e(x["text"])} → {stat.get(x["status"], x["status"])}' for x in r.get("results") or []) + (f'<br><span class="hint">บทเรียน: {_e(r.get("lesson"))}</span>' if r.get("lesson") else "")
                      for r in gl.get("reviews") or []], empty="ยังไม่มีเดือนที่ทบทวนแล้ว")
        cards.append(_card("เป้าหมายรายเดือนที่นิมิตตั้งเอง",
                           "นิมิตเลือกเป้าจากเมนูตัววัดที่นับได้เท่านั้น (ไม่มีเป้าเรื่องโค้ด ความลับ เงิน หรือกติกาความปลอดภัย) โค้ดนับและตัดสินผลจากความจำ ไม่ใช่โมเดล "
                           "เป้าที่ตั้งไม่ได้ทำให้นิมิตโพสต์เกินเพดานที่มีอยู่",
                           _list(rows, empty=f'ยังไม่ได้ตั้งเป้าเดือน {_e(gl.get("month"))}') + "<h3>ผลเดือนก่อน ๆ</h3>" + past))
    es = data.get("own_essay")
    if es:
        cards.append(_card("ความเรียงประจำสัปดาห์ของนิมิต (ถึงคุณคนเดียว)",
                           "ไม่ได้โพสต์สาธารณะ ข้อที่นิมิตไม่เห็นด้วยกับกติกาเป็นแค่การบันทึกให้คุณอ่าน ไม่ได้เปลี่ยนกติกา รสนิยมที่บันทึกยังไม่ได้ใช้เลือกว่าจะทำคลิปแบบไหน",
                           f'<p class="hint">เขียนเมื่อ {_e(es.get("at"))}</p><p>{_e(es.get("essay"))}</p>'
                           + "<h3>สิ่งที่นิมิตเลือกหรือถนัดกว่า</h3>" + _list([f'<b>{_e(x["about"])}</b><br><span class="hint">{_e(x["why"])}</span>' for x in es.get("taste") or []], empty="ไม่มีสัปดาห์นี้")
                           + "<h3>ข้อที่ไม่เห็นด้วยกับกติกา</h3>" + _list([f'<b>{_e(x["about"])}</b><br><span class="hint">{_e(x["why"])}</span>' for x in es.get("disagreements") or []], empty="ไม่มีสัปดาห์นี้")
                           + "<h3>คำถามถึงคุณ</h3>" + _list([_e(q) for q in es.get("questions_for_owner") or []], empty="ไม่มีสัปดาห์นี้")))
    qm = data.get("quantum_lab") or {}
    if qm.get("asked"):
        status = lambda r: "✅ ผ่านแล้ว" if r["done"] else f'{r["passes"]}/{qm["needed"]} ครั้ง' if r["attempts"] else "ยังไม่สอบ"
        rows = "".join(f'<tr><td>{i + 1}. {_e(r["title"])}</td><td>{status(r)}</td>'
                       f'<td>{_e(r["first"] or "—")}</td><td>{_e(r["last"] or "—")}</td></tr>' for i, r in enumerate(qm["levels"]))
        study = _list([f'<b>{_e(n["level"])}</b>: {_e(n["text"])}' + (f'<br><span class="hint">ยังไม่เข้าใจ: {_e(n.get("wonder"))}</span>' if n.get("wonder") else "") for n in qm.get("study") or []], empty="ยังไม่มี")
        mistakes = _list([f'<b>{_e(n["level"])}</b> ({_e(n["at"])}): {_e(n["text"])}' for n in qm.get("mistakes") or []], empty="ยังไม่เคยพลาด")
        front = _list([f'<b>{_e(n.get("title"))}</b><br>{_e(n["text"])}<br><span class="hint">ส่วนที่ยังไม่เข้าใจ: {_e(n.get("gap"))}</span>' for n in qm.get("frontier") or []],
                      empty="จะเริ่มอ่านงานวิจัยเมื่อผ่าน 6 ด่าน")
        cards.append(_card("นิมิตเรียนควอนตัมและต้องสอบผ่าน",
                           f'ผ่านแล้ว {qm["passed"]} จาก {qm["total"]} ด่าน · ตอบถูก {qm["solved"]} จาก {qm["asked"]} ข้อ โจทย์สร้างใหม่ทุกครั้ง โค้ดเป็นผู้คำนวณเฉลยและตรวจ ผ่านด่านต้องสอบผ่านสองครั้ง '
                           "สิ่งที่วัดคือโมเดลแก้โจทย์ตำราที่ไม่เคยเห็นได้ (พร้อมสมุดข้อผิดพลาดของตัวเอง) ไม่ใช่การอ้างว่าเข้าใจแบบมนุษย์หรือทำวิจัยเองได้",
                           f'<table><tr><th>ด่าน</th><th>สถานะ</th><th>คะแนนครั้งแรก</th><th>ครั้งล่าสุด</th></tr>{rows}</table>'
                           f'<h3>สิ่งที่เคยพลาดและจดไว้</h3>{mistakes}<h3>ความเข้าใจที่จดไว้ล่าสุด</h3>{study}<h3>อ่านงานวิจัย</h3>{front}'))
    sn = data.get("sensors") or {}
    if sn.get("readings"):
        now_rows = _list([f'{_e(r["label"])}: <b>{_e(r["value"])} {_e(r["unit"])}</b> <span class="hint">({_e(r["start"])} ถึง {_e(r["end"])} · {_e(r["source"])})</span>' for r in sn["readings"]])
        fc = _list([f'{_e(f["claim"])} — โอกาส {round(f["probability"] * 100)}% · ' + (f'ผล: {_e(f["result"]["outcome"])} ({_e(f["result"].get("value"))})' if f.get("result") else "รอผล") for f in sn["forecasts"][:10]], empty="ยังไม่มี")
        st = sn["stats"]
        cards.append(_card("เฝ้าดูโลก และคำทำนายที่โค้ดตรวจ", f'ตัดสินแล้ว {st["scored"]} ข้อ ถูกข้าง {st["hits"]} ข้อ' + (f' · Brier {st["brier"]} (ตอบ 50% ตลอดได้ 0.25)' if st["brier"] is not None else ""),
                           f"{now_rows}<h3>คำทำนาย</h3>{fc}"))
    qr = data.get("quantum_room") or {}
    if qr.get("total"):
        rows = _list([f'<b>{_e(e["title"])}</b> ({_e(e["date"])}) {"✅" if e["hit"] else "❌"}<br>{_e(e["question"])}<br>{_e(e.get("conclusion"))}' +
                      (f'<br><span class="hint">อยากให้ห้องแล็บทำได้: {_e(e["wish"])}</span>' if e.get("wish") else "") for e in qr["recent"]])
        cards.append(_card("ห้องทดลองควอนตัมของนิมิต", f'ทดลองแล้ว {qr["total"]} ครั้ง ทายผลถูก {qr["hits"]} ครั้ง', rows))
    fl = data.get("football_lab") or {}
    if fl.get("profile"):
        p, labels = fl["profile"], fl.get("labels") or {}
        table = "".join(f'<tr><td>{_e(labels.get(k, k))}</td><td>{_e(v)}</td><td>{_e(p["last5"]["metrics"].get(k))}</td></tr>' for k, v in p["metrics"].items() if v is not None)
        forms = _list([f'{_e(f["formation"])}: {f["n"]} นัด ชนะ-เสมอ-แพ้ {_e(f["wdl"])} ได้ {f["gf"]} เสีย {f["ga"]} ครองบอล {_e(f["possession"])}%' for f in p["formations"]], empty="ไม่มี")
        timing = _list([f'นาที {_e(t["band"])}: ได้ {t["scored"]} เสีย {t["conceded"]}' for t in p["timing"]], empty="ไม่มี")
        lu = p["lineups"]
        hr = fl.get("hit_rate") or {}
        hit = (f'นิมิตทายสถิติถูก {hr["right"]} จาก {hr["n"]} สมมติฐานที่ตัดสินแล้ว' if hr.get("status") == "measured" else f'ยังวัดไม่ได้ (ตัดสินแล้ว {hr.get("n", 0)} จาก {hr.get("needed", 5)} ข้อ)')

        def hyp(a):
            h = a.get("hypothesis")
            if not h:
                return ""
            g = a.get("grade")
            state = "ยังรอผล" if not g else ("✅ ถูก" if g["status"] == "right" else "❌ ผิด") + f' ได้ {_e(g["value"])}'
            return (f'<br><b>สมมติฐาน:</b> {_e(h["text"])} <span class="hint">(สถิติ {_e(labels.get(h["metric"], h["metric"]))} ใน 3 นัดถัดไปจะ '
                    f'{"สูงกว่า" if h["direction"] == "higher" else "ต่ำกว่า"} {_e(h["baseline"])} · {state})</span>')

        ana = _list([f'<span class="hint">({_e(a["date"])}, ข้อมูล {a["n_matches"]} นัด)</span><br>{_e(a["analysis"])}' + hyp(a)
                     + (f'<br><span class="hint">คำถามต่อ: {_e(a.get("question"))}</span>' if a.get("question") else "") for a in fl.get("analyses") or []],
                    empty="ยังไม่เคยวิเคราะห์ (ต้องมีข้อมูลอย่างน้อย 5 นัด)")
        cards.append(_card("แล็บระบบการเล่นแมนยู",
                           "ข้อมูลจาก ESPN (ฟอร์เมชัน สถิติเกม นาทีที่ได้เสียประตู ตัวจริง) ตัวเลขทุกตัวโค้ดคำนวณ นิมิตตีความ ตัวเลขในบทวิเคราะห์ต้องมีในข้อมูลที่เห็น "
                           "ไม่มีราคาต่อรอง ไม่ทายสกอร์ วิจารณ์ระบบไม่ใช่ตัวบุคคล ตัวอย่างยังเล็ก",
                           f'<p class="hint">ข้อมูล {p["n"]} นัด · ชนะ-เสมอ-แพ้ {_e(p["wdl"])} · ได้ {p["points"]} แต้ม · เหย้า {_e(p["home"]["wdl"])} เยือน {_e(p["away"]["wdl"])}</p>'
                           f'<table><tr><th>สถิติ</th><th>ทั้งฤดูกาล</th><th>5 นัดล่าสุด</th></tr>{table}</table>'
                           f'<h3>ฟอร์เมชัน</h3>{forms}<h3>ช่วงเวลาของประตู</h3>{timing}'
                           f'<h3>ตัวจริง</h3><p class="hint">ใช้ชุดต่างกัน {lu["distinct_xis"]} ชุดจาก {lu["matches_with_xi"]} นัด เปลี่ยนเฉลี่ย {_e(lu["avg_changes"])} คนต่อนัด</p>'
                           f'<h3>บทวิเคราะห์ของนิมิต</h3>{ana}<p class="hint">ความแม่นของการทายสถิติ: {hit}</p>'))
    el = data.get("energy_lab") or {}
    if el.get("recent"):
        rows = [f'<b>{_e(x["question"])}</b> <span class="hint">({_e(x["date"])})</span><br>{_e(x["finding"])}<br><b>ความหมายต่อไทย:</b> {_e(x["thai_angle"])}'
                f'<br><span class="hint">อาจผิดได้ถ้า: {_e(x["could_be_wrong"])}</span>'
                + (f'<br><span class="hint">จับตา: {_e(" · ".join(x["signposts"]))}</span>' if x.get("signposts") else "")
                + (f'<br><span class="hint">คำถามต่อ: {_e(x.get("next_question"))}</span>' if x.get("next_question") else "")
                + (f'<br><span class="hint">แหล่งข้อความ: {_e(" · ".join(s["source"] + ": " + s["title"] for s in x["sources"]))}</span>' if x.get("sources") else "") for x in el["recent"]]
        cards.append(_card("แล็บพลังงานสะอาดและโลกอนาคต",
                           f'ทุกวันนิมิตเจาะลึก 1 หัวข้อ (หมุนเวียนครบ {el.get("agenda")} หัวข้อ ตอนนี้ครอบคลุมแล้ว {len(el.get("covered") or [])}) ตัวเลขจาก Our World in Data คำนวณโดยโค้ด '
                           "เส้นตรงที่เห็นเป็นเลขคณิต ไม่ใช่คำทำนาย บทคัดย่อ arXiv ยังไม่ผ่านการทบทวน นี่คือข้อมูลและการตีความ ไม่ใช่คำแนะนำการลงทุน",
                           _list(rows, empty="ยังไม่เคยเขียน")))
    hb = data.get("habits") or {}
    if hb:
        ch, live = hb["champion"], hb.get("challenger")
        rows = [f'<b>นิสัยที่ใช้อยู่:</b> {_e(ch["habit"]) or "ยังไม่มี (ตอบตามปกติ)"}'
                + (f' <span class="hint">(ใช้ตั้งแต่ {_e(ch["since"])})</span>' if ch.get("since") else "")]
        if live:
            rows.append(f'<b>กำลังทดลอง:</b> {_e(live["habit"])}<br><span class="hint">เหตุผล: {_e(live.get("why"))} · ทดสอบแล้ว {live["n"]}/{live["needed"]} คู่คำถาม'
                        + (f' · Brier ตัวทดลอง {live["chall_brier"]} เทียบตัวที่ใช้อยู่ {live["champ_brier"]} · ชนะ {live["wins"]} แพ้ {live["losses"]}' if live["n"] else "") + "</span>")
        hist = _list([f'{"✅ ใช้ได้ผล" if h["type"] == "adopted" else "❌ ไม่ได้ผล"}: {_e(h["habit"])} <span class="hint">(Brier {h.get("chall_brier")} เทียบ {h.get("champ_brier")} จาก {h.get("n")} คู่)</span>'
                      for h in hb.get("history") or []], empty="ยังไม่มีการตัดสินผลสักข้อ")
        ef = hb.get("effect")
        eff = ("" if not ef else '<p class="hint">ผลต่อคำทำนายจริง: ' + (f'ก่อนใช้ Brier {ef["brier_before"]} ({ef["before"]} เรื่อง) หลังใช้ {ef["brier_after"]} ({ef["after"]} เรื่อง)' if ef["status"] == "measured"
               else f'ยังวัดไม่ได้ (ตัดสินผลแล้วก่อน {ef["before"]} หลัง {ef["after"]} เรื่อง ต้องฝั่งละ {ef["needed"]})') + "</p>")
        cards.append(_card("นิมิตฝึกนิสัยการประเมินของตัวเอง",
                           "ทุกวันนิมิตเสนอ “นิสัยการประเมิน” ใหม่หนึ่งข้อ แล้วตอบแบบทดสอบชุดเดียวกันสองครั้ง (ใช้นิสัยเดิมกับนิสัยใหม่) โค้ดเป็นผู้ตัดสินจากคะแนน ไม่ใช่โมเดล "
                           "นิสัยใหม่จะถูกใช้ก็ต่อเมื่อชนะชัด ๆ ปรับได้แค่ประโยคเดียวในคำสั่ง ไม่แตะโค้ด ความลับ เงิน หรือกติกาความปลอดภัย "
                           + ("(ตอนนี้ปิดอยู่)" if not hb.get("enabled") else ""),
                           _list(rows) + "<h3>ประวัติ</h3>" + hist + eff))
    papers = data.get("ai_study") or []
    ai_body = _list([f'<b>{_e(p["title"])}</b> <span class="hint">({_e(p["date"])}, เผยแพร่ {_e(p["published"])})</span><br>ผู้เขียนอ้างว่า: {_e(p["claim"])}'
                     f'<br><span class="hint">ที่บทคัดย่อไม่ได้บอก: {_e(p["limits"])} · คำถามต่อไป: {_e(p["question"])}</span>' for p in papers], empty="ยังไม่เคยศึกษา")
    cards.append(_card("นิมิตศึกษา AI", "ทุกวันนิมิตเลือกงานวิจัยด้าน AI ใหม่หนึ่งเรื่องจาก arXiv มาอ่านบทคัดย่อ ทั้งหมดเป็นพรีปรินต์ที่ยังไม่ผ่านการทบทวนโดยผู้เชี่ยวชาญ จึงเป็นข้อกล่าวอ้างของผู้เขียน ไม่ใช่ข้อเท็จจริงที่ยืนยันแล้ว", ai_body))
    cards.append(_card("การพูดบนเพจ", "นิมิตเลือกเองว่าจะพูดเมื่อไร",
                       f'<p>เลือกเงียบ {data["voice"]["silences"]} ครั้ง · โพสต์วิเคราะห์ข่าวโลก {data["voice"]["world_notes_posted"]} ครั้ง</p>'))

    return ("<!doctype html><html lang=\"th\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<title>สมองของนิมิต</title><style>"
            "body{font-family:system-ui,'Noto Sans Thai',sans-serif;margin:0;background:#f4f1ea;color:#222;line-height:1.6}"
            "header{padding:24px 20px 8px;max-width:900px;margin:auto}h1{margin:0;font-size:28px}"
            ".sub{color:#666;margin:4px 0 0}main{max-width:900px;margin:auto;padding:12px 20px 40px;display:grid;gap:14px}"
            ".card{background:#fff;border-radius:14px;padding:16px 20px;box-shadow:0 1px 3px rgba(0,0,0,.08)}"
            "h2{margin:0 0 2px;font-size:19px}h3{margin:14px 0 4px;font-size:15px;color:#444}.hint{color:#777;font-size:13px}"
            ".empty{color:#888}ul{padding-left:20px;margin:6px 0}li{margin:8px 0}code{background:#eee;padding:1px 5px;border-radius:4px}"
            ".decide{border:2px solid #c9a227;border-radius:10px;padding:10px 14px;margin:10px 0;background:#fffbea}"
            ".btn.no{background:#8a8a8a}button.btn{border:0;cursor:pointer;font:inherit}.chip{border:1px solid #ccc;background:#fff;border-radius:14px;padding:2px 10px;margin:3px 4px 3px 0;cursor:pointer;font:inherit;font-size:13px}"
            ".dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin:0 4px 0 10px}.legend{font-size:13px;color:#555;margin:4px 0}"
            ".search{width:100%;box-sizing:border-box;padding:7px 10px;border:1px solid #ccc;border-radius:8px;margin:6px 0;font:inherit}"
            ".gpanel{margin-top:10px;padding:10px 14px;background:#f6f3ec;border-radius:10px;min-height:48px;font-size:14px}summary{cursor:pointer}"
            ".btn{display:inline-block;background:#1f6feb;color:#fff;padding:8px 14px;border-radius:8px;text-decoration:none;margin:4px 0}"
            f"</style></head><body data-repo=\"{_e(data.get('repo'))}\" data-memrepo=\"{_e(data.get('memrepo'))}\" data-built=\"{_e(data.get('built_iso'))}\"><header><h1>สมองของนิมิต</h1>"
            f"<p class=\"sub\">อัปเดตล่าสุด {_e(data['built_at'])}<span id=\"agenote\"></span> · อ่านอย่างเดียว ไม่มีปุ่มแก้ความจำ "
            "<button class=\"chip\" id=\"refreshbtn\">รีเฟรชข้อมูล</button><span id=\"refreshmsg\" class=\"hint\"></span></p></header>"
            "<main>" + "".join(cards) + "</main>"
            + "<script>" + __import__("brain.graph_view", fromlist=["GRAPH_JS"]).GRAPH_JS + __import__("brain.graph_view", fromlist=["APPROVE_JS"]).APPROVE_JS
            + __import__("brain.graph_view", fromlist=["REFRESH_JS"]).REFRESH_JS + __import__("brain.graph_view", fromlist=["ASK_JS"]).ASK_JS + "</script></body></html>")
