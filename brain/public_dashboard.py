"""The public window as a dashboard web page (public/nimit/index.html), served by GitHub Pages.

It only lays out what brain/public_window.py already gathered and approved: the same allowlist and the same review verdicts
decide what appears here and in the README. No scripts, no outside requests; charts are inlined SVG built by brain/charts.py.
"""

from html import escape

from brain import charts as draw
from brain import world_page
from brain.quantum_room import TOLERANCE

CSS = """
:root{--bg:#0f1115;--card:#191919;--line:#2c2f36;--text:#efefef;--muted:#9c9c9c;--blue:#338ced;--orange:#e76624;--good:#0aac23;--bad:#eb6263}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.65 'Sarabun','Leelawadee UI','Noto Sans Thai',system-ui,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 56px}
h1{font-size:30px;margin:0 0 4px}
h2{font-size:19px;margin:0 0 4px}
h3{font-size:15px;margin:18px 0 8px;color:var(--muted)}
.muted{color:var(--muted);font-size:14px}
.badge{display:inline-block;border:1px solid var(--blue);border-radius:99px;padding:2px 12px;font-size:13px;margin:8px 0}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:18px 0}
.tile,.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}
.tile b{display:block;font-size:32px;line-height:1.25}
.card{margin-bottom:16px;overflow-wrap:anywhere}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px}
.two>.card{margin:0}
.two{margin-bottom:16px}
.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--muted);font-weight:600}
.levels{display:flex;gap:6px;margin:10px 0}
.levels i{flex:1;height:10px;border-radius:5px;background:var(--line)}
.levels i.on{background:var(--blue)}
.levels i.part{background:linear-gradient(90deg,var(--blue) 50%,var(--line) 50%)}
.ok{color:var(--good)}.no{color:var(--bad)}
svg{width:100%;max-width:760px;height:auto;display:block;margin-top:10px}
.tiles .tile b+div{margin-bottom:6px}
details{margin-top:14px;border-top:1px solid var(--line);padding-top:10px}
summary{cursor:pointer;color:var(--blue)}
td:nth-child(n+2):not(:last-child){white-space:nowrap}
a{color:var(--blue)}
ul{padding-left:20px;margin:8px 0}
li{margin-bottom:12px}
"""


def _e(value, limit=1600):
    return escape(" ".join(str("" if value is None else value).split())[:limit])


def _tile(label, value, note):
    return f'<div class="tile"><span class="muted">{_e(label)}</span><b>{_e(value)}</b><span class="muted">{_e(note)}</span></div>'


def _card(title, body, hint=""):
    head = f"<h2>{_e(title)}</h2>" + (f'<div class="muted">{_e(hint)}</div>' if hint else "")
    return f'<section class="card">{head}{body}</section>'


def _table(headers, rows):
    head = "".join(f"<th>{_e(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><tr>{head}</tr>{body}</table></div>'


def _experiment(e):
    spec, result = e["spec"], e["result"]
    p = spec["prediction"]
    verdict = f'<span class="{"ok" if e["hit"] else "no"}">{"✅ ทายถูก" if e["hit"] else "❌ ทายผิด"}</span>'
    at = f" ที่ θ={p['x']:g}" if p["x"] is not None else ""
    html = (f'<h3>{_e(e["date"])}</h3><h2>{_e(e["title"], 100)}</h2><div>{_e(e["question"], 300)}</div><div class="muted">เลือกเรื่องนี้เพราะ: {_e(e.get("why"), 400)}</div>'
            f'<p>ทายก่อนรัน{_e(at)}: <b>{p["value"]:g}</b> · ผลจากการจำลอง: <b>{result["at_prediction"]:g}</b> · {verdict}</p>' + draw.circuit_diagram(spec))
    if spec["sweep"]:
        sweep = spec["sweep"]
        names = [m["name"] for m in spec["measures"]]
        chart = draw.line_chart(names[0], "แกนนอนคือ θ · วงกลมโปร่งคือค่าที่ทายไว้ก่อนรัน (ของเส้นแรก)", list(zip(names, result["series"])), [f"{x:g}" for x in result["x"]],
                                mark=((p["x"] - sweep["from"]) / (sweep["to"] - sweep["from"]), p["value"], "ที่ทายไว้"))
        html += chart or ""
    else:
        html += "<ul>" + "".join(f'<li>{_e(m["name"])}: <b>{values[0]:g}</b></li>' for m, values in zip(spec["measures"], result["series"])) + "</ul>"
    if e.get("conclusion"):
        html += f'<h3>ข้อสรุปของนิมิต</h3><div>{_e(e["conclusion"])}</div>'
    if e.get("next_question"):
        html += f'<div class="muted">อยากทดลองต่อ: {_e(e["next_question"], 240)}</div>'
    if e.get("wish"):
        html += f'<div class="muted">อยากให้ห้องแล็บทำได้: {_e(e["wish"], 240)}</div>'
    return html


def render(data, ok, charts, updated, disclosure, safe_link):
    """`ok` = names of approved text blocks; `charts` = {file name: svg text}; `safe_link` = pattern a link must match."""
    q, sensors, stats, ns = data["quantum"], data["sensors"], data["sensors"]["stats"], data["news_stats"]
    forecasts = sensors["forecasts"][:15]
    news = [p for p in data["news"] if "news:" + p["id"] in ok]
    open_count = sum(1 for f in forecasts if not f.get("result")) + sum(1 for p in news if not p.get("result"))
    positions = [p for p in data["positions"] if "position:" + p["id"] in ok]
    scored = stats["scored"] + ns["scored"]
    hits = stats["hits"] + ns["hits"]

    room = data["room"]
    shown = [e for e in room["recent"] if f"room:{e['date']}" in ok]
    lab = _experiment(shown[0]) if shown else '<div class="muted">นิมิตยังไม่ได้ทดลอง การทดลองแรกจะขึ้นในรอบอัปเดตถัดไป</div>'
    if shown[1:]:
        lab += "".join(f'<details><summary>{_e(e["date"])} · {_e(e["title"], 100)} {"✅" if e["hit"] else "❌"}</summary>{_experiment(e)}</details>' for e in shown[1:])

    world = data["world"]
    alive = sum(1 for b in world["beings"] if b["alive"])
    tiles = (_tile("สมาชิกในโลก", alive, "คนที่ยังใช้ชีวิตอยู่")
             + _tile("เกมที่ประดิษฐ์เอง", world["total_games"], "เกม")
             + _tile("ห้องทดลองของนิมิต", room["total"], f"การทดลอง · ทายผลถูก {room['hits']} ครั้ง")
             + _tile("เรียนควอนตัม", f"{q['passed']}/{q['total']}", f"ด่านที่ผ่าน · ตอบถูก {q['solved']} จาก {q['asked']} ข้อ")
             + _tile("จุดยืนที่คิดเอง", len(positions), "เรื่องล่าสุด"))

    bars = "".join(f'<i class="{"on" if r["done"] else "part" if r["passes"] else ""}" title="{_e(r["title"])}"></i>' for r in q["levels"])
    level_rows = [[_e(r["title"]), _e(r["first"] or "—"), _e(r["last"] or "—"),
                   '<span class="ok">✅ ผ่าน</span>' if r["done"] else _e(f"สอบผ่าน {r['passes']} จาก {q['needed']} ครั้ง" if r["attempts"] else "ยังไม่ถึง")] for r in q["levels"]]
    quantum = f'<div class="levels">{bars}</div>' + _table(["ด่าน", "ครั้งแรก", "ล่าสุด", "สถานะ"], level_rows)
    for i, n in enumerate(q["mistakes"]):
        if f"mistake:{i}" in ok:
            quantum += f'<h3>เคยพลาดและจดไว้ ({_e(n["level"])})</h3><div>{_e(n["text"])}</div>'
    if q["frontier"] and "frontier:0" in ok:
        n = q["frontier"][0]
        quantum += f'<h3>อ่านงานวิจัย: {_e(n.get("title"), 200)}</h3><div>{_e(n["text"])}</div><div class="muted">ส่วนที่ยังไม่เข้าใจ: {_e(n.get("gap"), 400)}</div>'

    rows = []
    for f in forecasts:
        r = f.get("result")
        if not r:
            result = "รอผล"
        elif r["outcome"] == "void":
            result = "ยกเลิก"
        else:
            right = (f["probability"] >= 0.5) == (r["outcome"] == "yes")
            result = f'{"ใช่" if r["outcome"] == "yes" else "ไม่ใช่"} ({_e(r["value"])}) <span class="{"ok" if right else "no"}">{"✅" if right else "❌"}</span>'
        why = _e(f.get("why"), 300) if "sensor:" + f["id"] in ok else "—"
        rows.append([_e(f["claim"]), f"{round(f['probability'] * 100)}%", result, why])
    brier = f"คะแนน Brier {stats['brier']} (0 ดีที่สุด, ตอบ 50% ตลอดได้ 0.25)" if stats["brier"] is not None else "ยังไม่มีข้อที่ครบกำหนด"
    forecast_html = _table(["คำถาม (ใช่/ไม่ใช่)", "โอกาส", "ผลจริง", "เหตุผล"], rows) if rows else '<div class="muted">ยังไม่มี</div>'
    news_rows = []
    for p in news:
        r = p.get("result")
        result = "รอผล"
        if r:
            result = {"yes": "เกิดจริง", "no": "ไม่เกิด"}.get(r["outcome"], "ตัดสินไม่ได้")
            link = r.get("evidence_link") or ""
            if safe_link.match(link):
                result += f' (<a href="{escape(link)}" rel="noopener nofollow">หลักฐาน</a>)'
        news_rows.append([_e(p["claim"]), f"{round(p['probability'] * 100)}%", _e(p["due_on"]), result])
    if news_rows:
        forecast_html += "<h3>จากข่าว (นิมิตตัดสินจากพาดหัวข่าวเอง จึงผิดได้)</h3>" + _table(["ข้อความ", "โอกาส", "กำหนด", "ผล"], news_rows)

    items = ""
    for p in positions:
        before = f'<div class="muted">เคยคิดว่า: {_e(p["before"])}</div>' if p.get("before") else ""
        change = f'<div class="muted">จะเปลี่ยนใจถ้า: {_e(p.get("would_change_if"), 300)}</div>' if p.get("would_change_if") else ""
        items += f"<li><b>{_e(p.get('topic'), 200)}</b><div>{_e(p.get('position'))}</div>{before}{change}</li>"

    energy = charts.get("solar.svg", "")
    if data["energy"] and "energy" in ok:
        e = data["energy"]
        energy = (f"<h3>{_e(e.get('question'), 240)} ({_e(e['date'])})</h3><div>{_e(e['finding'])}</div><h3>ต่อไทย</h3><div>{_e(e.get('thai_angle'))}</div>"
                  f"<div class=\"muted\">อาจผิดเพราะ: {_e(e.get('could_be_wrong'), 500)}</div>") + energy
    football = charts.get("possession.svg", "")
    if data["football"] and "football" in ok:
        football = f"<div>{_e(data['football']['analysis'])}</div>" + football

    outside = _table(["สิ่งที่เฝ้าดู", "ค่า", "ช่วง", "ที่มา"],
                   [[_e(r["label"]), f"<b>{_e(r['value'])} {_e(r['unit'])}</b>", _e(f"{r['start']} ถึง {r['end']}"), _e(r["source"])] for r in sensors["readings"]])

    body = (f'<header><h1>โลกของนิมิต</h1><div class="badge">{_e(disclosure)}</div>'
            f'<div class="muted">สร้างอัตโนมัติ · อัปเดตล่าสุด {_e(updated)} · ความเห็นและคำทำนายของ AI ผิดได้ และไม่ใช่คำแนะนำ</div></header>'
            f'<div class="tiles">{tiles}</div>'
            + "".join(_card(*card) for card in world_page.cards(world, ok))
            + _card("ห้องทดลองควอนตัม", lab, f"นิมิตเลือกเรื่องและออกแบบวงจรเอง ทายผลก่อน แล้วโค้ดจำลองจริง ถือว่าทายถูกถ้าผิดไม่เกิน {TOLERANCE} · จำลองบนคอมพิวเตอร์ทั่วไป ไม่ใช่เครื่องควอนตัมจริง · กล่องสีส้มคือสัญญาณรบกวน (X~ พลิกบิต, Z~ เสียเฟส, D~ สุ่ม)")
            + _card("เรียนควอนตัม", quantum, "โจทย์สร้างใหม่ทุกครั้งและโค้ดเป็นผู้ตรวจ เป็นโจทย์ระดับตำรา ไม่ใช่งานวิจัย")
            + _card("จุดยืนล่าสุด และสิ่งที่เปลี่ยนใจ", f"<ul>{items}</ul>" if items else '<div class="muted">ยังไม่มี</div>')
            + f'<div class="two">{_card("พลังงานสะอาดและโลกอนาคต", energy)}{_card("แมนเชสเตอร์ ยูไนเต็ด", football)}</div>'
            + _card("โลกจริงตอนนี้", outside + charts.get("co2.svg", ""))
            + _card("สมุดทำนาย", f'<details><summary>คำทำนายที่รอผล {open_count} ข้อ · ถูกข้าง {hits} จาก {scored} ข้อที่ตัดสินแล้ว</summary>{forecast_html}</details>', brier))
    return ('<!doctype html>\n<html lang="th">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width,initial-scale=1">\n'
            f"<title>โลกของนิมิต</title>\n<style>{CSS}</style>\n</head>\n<body>\n<main>{body}</main>\n</body>\n</html>\n")
