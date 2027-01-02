"""Nimit's world on the public page: the map, the family, the laws, the games they invented and what happened lately.

Everything written by an agent is a text block that must pass the public window's review (brain/public_window.py) before it is
shown; the rules of a game are written by code from its data. Member or place not approved = left out, never shown raw.
"""

from html import escape

from brain import world_games

KIND = {"write": "เขียน", "talk": "พูดกับ", "teach": "สอน", "place": "สร้างสถานที่", "law": "ตั้งกฎ", "experiment": "ทดลอง", "invent_game": "ประดิษฐ์เกม", "wish": "อยากให้โลกมี"}


def texts(world):
    """{block name: text} for every piece of agent writing that could be shown."""
    out = {}
    if world["name"]:
        out["world:name"] = world["name"]
    for b in world["beings"]:
        out[f"being:{b['id']}"] = " / ".join(filter(None, [b["name"], b["nature"], b["loves"]]))
    shown = world["places"] + world["laws"] + world["games"] + world["recent"]
    for e in shown:
        if e["type"] != "rest":
            out[f"world:{e['id']}"] = " / ".join(filter(None, [e.get("name"), e.get("kind"), e.get("title"), e.get("text"), e.get("story"), e.get("question")]))
    return {k: v for k, v in out.items() if v}


def _e(value, limit=1600):
    return escape(" ".join(str("" if value is None else value).split())[:limit])


def world_map(places, residents):
    """Numbered places on the 20 x 12 map; a dot for each resident who is there."""
    cell, width, height = 38, 20 * 38, 12 * 38
    grid = "".join(f'<path d="M{i * cell} 0V{height}" stroke="#24272e"/>' for i in range(1, 20))
    grid += "".join(f'<path d="M0 {j * cell}H{width}" stroke="#24272e"/>' for j in range(1, 12))
    marks = ""
    for i, p in enumerate(places):
        cx, cy = p["x"] * cell + cell / 2, p["y"] * cell + cell / 2
        marks += (f'<rect x="{cx - 14}" y="{cy - 14}" width="28" height="28" rx="7" fill="#338ced"><title>{_e(p["name"])}</title></rect>'
                  f'<text x="{cx}" y="{cy + 5}" text-anchor="middle" font-size="14" font-weight="700" fill="#0f1115">{i + 1}</text>')
        for k in range(len(residents.get(p["name"], []))):
            marks += f'<circle cx="{cx - 12 + k * 8}" cy="{cy + 21}" r="3.5" fill="#e76624"/>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" aria-label="แผนที่โลกของนิมิต">'
            f'<rect width="{width}" height="{height}" rx="10" fill="#191919" stroke="#2c2f36"/>{grid}{marks}</svg>')


def board(rules):
    """The empty board of a game (holes dark), and its winning shape beside it."""
    size, w, h = 22, rules["w"], rules["h"]
    holes = {(x, y) for x, y in rules.get("blocked") or []}
    cells = "".join(f'<rect x="{x * size}" y="{y * size}" width="{size - 2}" height="{size - 2}" rx="4" fill="{"#0f1115" if (x, y) in holes else "#3a3f4a"}"/>' for y in range(h) for x in range(w))
    total = w * size
    shape = rules.get("shape") or []
    if shape:
        left = total + 24
        cells += "".join(f'<rect x="{left + x * size}" y="{y * size}" width="{size - 2}" height="{size - 2}" rx="4" fill="#e76624"/>' for x, y in shape)
        total = left + (max(x for x, _ in shape) + 1) * size
    tall = max([h] + [y + 1 for _, y in shape]) * size
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {tall}" style="max-width:{total}px" role="img" aria-label="กระดานเกม">{cells}</svg>')


def _who(world, ok):
    return {b["id"]: b["name"] for b in world["beings"] if f"being:{b['id']}" in ok}


def _event(e, who):
    name = who.get(e["who"], "สมาชิกคนหนึ่ง")
    head = f"{name} {KIND.get(e['type'], e['type'])}"
    if e["type"] in ("talk", "teach"):
        return head + f" {who.get(e.get('to'), 'สมาชิกอีกคน')}", e.get("text")
    if e["type"] == "experiment":
        return head, f"{e.get('question')} — ผลที่อ่านได้ {e.get('reading'):g} (ทายไว้ {e.get('predicted'):g})"
    if e["type"] == "invent_game":
        return head + f" “{e['name']}” ({e['report']['score']} คะแนน)", e.get("story")
    label = e.get("title") or e.get("name")
    return head + (f" “{label}”" if label else ""), e.get("text")


def public_games(world, ok):
    """Approved games as data, for tools/render_game_clip.py."""
    who = _who(world, ok)
    return [{"id": g["id"], "name": g["name"], "by": who.get(g["who"], "AI"), "rules": g["rules"], "score": g["report"]["score"], "date": g["date"]}
            for g in world["games"] if f"world:{g['id']}" in ok]


def cards(world, ok):
    """[(title, html, hint)] for the dashboard."""
    if not world["beings"]:
        return [("โลกของนิมิต", '<div class="muted">โลกกำลังจะเริ่มในรอบอัปเดตถัดไป</div>', "")]
    who = _who(world, ok)
    title = f"โลกของนิมิต: {world['name']}" if world["name"] and "world:name" in ok else "โลกของนิมิต"
    places = [p for p in world["places"] if f"world:{p['id']}" in ok]
    residents = {}
    for being, place in world["where"].items():
        if being in who:
            residents.setdefault(place, []).append(who[being])
    listing = "".join(f'<li><b>{i + 1}. {_e(p["name"], 60)}</b> — {_e(p.get("text"), 300)}'
                      + (f' <span class="muted">· อยู่ที่นี่: {_e(", ".join(residents[p["name"]]))}</span>' if p["name"] in residents else "") + "</li>"
                      for i, p in enumerate(places))
    laws = "".join(f"<li>{_e(x['text'], 240)}</li>" for x in world["laws"] if f"world:{x['id']}" in ok)
    home = world_map(places, residents) + (f"<ul>{listing}</ul>" if listing else "") + "<h3>กฎของโลกที่พวกเขาตั้งกันเอง</h3>" + (f"<ul>{laws}</ul>" if laws else '<div class="muted">ยังไม่มี</div>')

    family = ""
    for b in world["beings"]:
        if b["id"] not in who:
            continue
        born = "ผู้ก่อตั้ง" if not b["parent"] else f"ลูกของ {who.get(b['parent'], '?')} · รุ่นที่ {b['generation']}"
        state = "" if b["alive"] else " · จากไปแล้ว"
        family += (f'<div class="tile"><b style="font-size:21px">{_e(b["name"], 20)}</b><div class="muted">{_e(born)} · อายุ {b["age"]} วัน{state}</div>'
                   f'<div>{_e(b["nature"], 240)}</div><div class="muted">ชอบ: {_e(b["loves"], 160)}</div></div>')

    games = ""
    for g in world["games"]:
        if f"world:{g['id']}" not in ok:
            continue
        r = g["report"]
        rules = "".join(f"<li>{_e(line, 600)}</li>" for line in world_games.describe(g["rules"]))
        games += (f'<div class="tile"><b style="font-size:19px">{_e(g["name"], 60)}</b><div class="muted">โดย {_e(who.get(g["who"], "สมาชิกคนหนึ่ง"))} · คะแนน {r["score"]}/100'
                  f'{" · กติกาตรงกับเกมที่มีอยู่แล้ว: " + _e(g["known_as"]) if g.get("known_as") else ""}</div>{board(g["rules"])}<ul>{rules}</ul>'
                  f'<div class="muted">{_e(g.get("story"), 500)}</div><div class="muted">ทดสอบ {r["games"]} ตา: เสมอ {r["draws"]:.0%} · ฝีมือชนะโชค {r["skill_beats_luck"]:.0%} · เฉลี่ย {r["avg_moves"]} ตาเดิน</div></div>')

    feed = ""
    for e in world["recent"]:
        if e["type"] == "rest" or f"world:{e['id']}" not in ok:
            continue
        head, body = _event(e, who)
        feed += f'<li><b>{_e(head, 200)}</b> <span class="muted">{_e(e["date"])}</span><div>{_e(body)}</div></li>'

    return [(title, home, "พวกเขาตั้งชื่อ สร้างสถานที่ และตั้งกฎกันเอง จุดสีส้มคือสมาชิกที่อยู่ตรงนั้น"),
            ("ครอบครัว", f'<div class="tiles">{family}</div>', "เป็น AI agent คนละความจำคนละนิสัย ไม่ใช่สิ่งมีชีวิตและไม่มีความรู้สึกจริง"),
            ("เกมที่พวกเขาประดิษฐ์", f'<div class="two">{games}</div>' if games else '<div class="muted">ยังไม่มี</div>',
             f"ประดิษฐ์แล้ว {world['total_games']} เกม โค้ดเล่นทดสอบแล้วให้คะแนน: ยุติธรรม ไม่เสมอบ่อย ฝีมือชนะโชค ความใหม่วัดแค่เทียบกับเกมในโลกนี้และเกมดังบางเกม"),
            ("เกิดอะไรขึ้นในโลกล่าสุด", f"<ul>{feed}</ul>" if feed else '<div class="muted">ยังไม่มี</div>', "")]


def markdown(world, ok, md):
    """The README's short version; `md` is the public window's escaping function."""
    who = _who(world, ok)
    name = world["name"] if "world:name" in ok else ""
    out = ["", f"## โลกของนิมิต{': ' + md(name, 40) if name else ''}", "", f"สมาชิก {len(who)} · เกมที่ประดิษฐ์ {world['total_games']}", ""]
    out += [f"- **{md(g['name'], 60)}** โดย {md(who.get(g['who'], 'สมาชิกคนหนึ่ง'), 20)} ({g['report']['score']}/100): " + md(" · ".join(world_games.describe(g["rules"])), 700)
            for g in world["games"][:3] if f"world:{g['id']}" in ok]
    return out
