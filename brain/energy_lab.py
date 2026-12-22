"""Nimit digs into clean energy and the future world: real numbers, countries compared, what could change them.

Owner, 2026-12-22: "dig deeper into the world, clean energy, the future world, something more advanced".

Each day the code picks ONE agenda item (the least recently covered, so coverage rotates without a model deciding), then
gathers evidence it can check:

  * numbers, computed by code from Our World in Data CSVs (Ember/Energy Institute data, free, no key): share of electricity from
    solar, wind, all renewables and low-carbon sources, carbon intensity of electricity, electricity demand, installed solar
    capacity, solar module cost, EV share of car sales. For Thailand and nine comparison countries and the world: latest year,
    change over ~5 years, rank among the countries compared, Thailand against the world, and (for shares) where a straight-line
    continuation of the last 5 years would land, always labelled as arithmetic, not a forecast;
  * for the frontier items (batteries, perovskites, fusion, green hydrogen, AI's power demand, grid storage): arXiv abstracts and a
    Wikipedia intro, the same free search brain/own_inquiry.py uses.

The model then writes one dossier entry: finding, what it means for Thailand, what could prove it wrong, signposts to watch, next
question. Code rejects it unless every number in it occurs in the evidence shown and at least one line is quoted verbatim. Honest
limits: OWID data lags a year; abstracts are not full papers; the model's reasoning is not a forecast and says so. No investment
talk (the dashboard says "not advice"; money-style content stays history only). No account, no payment, no key.
Stored as `energy_dossier`; kill switch core/labs.json; feeds Nimit's memory read-out so its own thoughts can quote it.
"""

import csv
import io
import json
import re
from datetime import datetime, timezone

from brain.lab_common import mask_numbers, numbers_supported, settings
from brain.own_voice import OwnVoice, _clip, _json, verified_quotes

CATEGORY = "energy_dossier"
OWID = "https://ourworldindata.org/grapher/{slug}.csv?v=1&csvType=full&useColumnShortNames=true"
ENTITIES = {"Thailand": "ไทย", "China": "จีน", "United States": "สหรัฐอเมริกา", "Germany": "เยอรมนี", "India": "อินเดีย", "Japan": "ญี่ปุ่น", "Vietnam": "เวียดนาม",
            "Indonesia": "อินโดนีเซีย", "Brazil": "บราซิล", "Nigeria": "ไนจีเรีย", "World": "โลก"}
# id -> (OWID slug, Thai label, unit, digits, is_share)
SERIES = {
    "solar_share": ("share-electricity-solar", "ส่วนแบ่งไฟฟ้าจากแสงอาทิตย์", "%", 1, True),
    "wind_share": ("share-electricity-wind", "ส่วนแบ่งไฟฟ้าจากลม", "%", 1, True),
    "renew_share": ("share-electricity-renewables", "ส่วนแบ่งไฟฟ้าจากพลังงานหมุนเวียน", "%", 1, True),
    "lowcarbon_share": ("share-electricity-low-carbon", "ส่วนแบ่งไฟฟ้าคาร์บอนต่ำ", "%", 1, True),
    "carbon_intensity": ("carbon-intensity-electricity", "ความเข้มคาร์บอนของไฟฟ้า", "กรัมCO2ต่อหน่วย", 0, False),
    "demand": ("electricity-demand", "ความต้องการไฟฟ้ารวม", "TWh", 0, False),
    "solar_gw": ("installed-solar-pv-capacity", "กำลังติดตั้งโซลาร์เซลล์สะสม", "GW", 1, False),
    "solar_cost": ("solar-pv-prices", "ราคาโมดูลโซลาร์เซลล์ (ปรับเงินเฟ้อ)", "ดอลลาร์ต่อวัตต์", 2, False),
    "ev_share": ("electric-car-sales-share", "สัดส่วนรถยนต์ไฟฟ้าในยอดขายรถใหม่", "%", 1, True),
}
# the agenda: id -> (question, series used, arXiv phrases, Wikipedia topic)
AGENDA = {
    "solar": ("แสงอาทิตย์โตเร็วแค่ไหน และไทยอยู่ตรงไหนเทียบโลก", ["solar_share", "solar_gw", "solar_cost"], [], "Solar power"),
    "wind": ("ลมเป็นคำตอบของไทยและเพื่อนบ้านได้แค่ไหน", ["wind_share", "renew_share"], [], "Wind power"),
    "grid_carbon": ("ไฟฟ้าของไทยสะอาดขึ้นจริงไหม เทียบประเทศอื่น", ["carbon_intensity", "lowcarbon_share"], [], "Carbon intensity"),
    "demand_ai_ev": ("ความต้องการไฟฟ้าจะพุ่งจากรถยนต์ไฟฟ้าและ AI ไหม และใครรับมือได้", ["demand", "ev_share"], ["AI data center electricity demand", "electric vehicle grid load"], "Electric vehicle"),
    "storage": ("แบตเตอรี่และการกักเก็บพลังงานจะทำให้แสงอาทิตย์และลมใช้ได้ทั้งวันไหม", ["solar_share", "renew_share"], ["grid-scale battery storage", "solid-state battery"], "Grid energy storage"),
    "next_solar": ("เซลล์แสงอาทิตย์รุ่นถัดไป (เพอรอฟสกาไอต์ แทนเด็ม) จะเปลี่ยนเกมไหม", ["solar_gw", "solar_cost"], ["perovskite silicon tandem solar cell efficiency", "perovskite stability"], "Perovskite solar cell"),
    "fusion_hydrogen": ("ฟิวชันและไฮโดรเจนสีเขียวอยู่ห่างจากการใช้จริงแค่ไหน", ["lowcarbon_share"], ["fusion energy net gain", "green hydrogen electrolyzer cost"], "Fusion power"),
    "thai_position": ("ภาพรวมพลังงานสะอาดของไทยเทียบ 10 ประเทศ ไทยนำหรือตาม", ["renew_share", "lowcarbon_share", "solar_share", "wind_share"], [], "Energy in Thailand"),
    "future_world": ("ถ้าแนวโน้มพลังงานสะอาดเป็นอย่างที่เห็น โลกปี 2035 หน้าตาเป็นอย่างไร และอะไรอาจทำให้ผิด", ["renew_share", "demand", "carbon_intensity"], ["energy transition 2035 scenarios"], "Energy transition"),
}


SURE = re.compile(r"อย่างแน่นอน|แน่นอนว่า|รับประกัน|ไม่ต้องสงสัย|ไม่มีทางผิด|ต้องเกิดขึ้น|\bdefinitely\b|\bguaranteed?\b", re.I)


def fetch_csv(slug):
    import requests
    r = requests.get(OWID.format(slug=slug), timeout=60, headers={"User-Agent": "Mozilla/5.0 (compatible; AION/1.0)"})
    r.raise_for_status()
    return r.text


def parse_series(text):
    """{entity: {year: value}} for the entities we compare, from an OWID CSV (the value column is the first one that is not an 'original_year' helper)."""
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        return {}
    col = next(k for k in rows[0] if k not in {"entity", "code", "year"} and not k.endswith("original_year"))
    out = {}
    for r in rows:
        if r["entity"] in ENTITIES and r.get(col) not in (None, ""):
            try:
                out.setdefault(r["entity"], {})[int(r["year"])] = float(r[col])
            except ValueError:
                continue
    return out


def facts(series_id, data):
    """Thai fact lines for one series, all computed here. `data` is {entity: {year: value}}."""
    slug, label, unit, digits, is_share = SERIES[series_id]
    fmt = lambda v: f"{v:.{digits}f}"
    latest = {e: max(ys) for e, ys in data.items() if ys}
    lines = []
    ranked = sorted((e for e in data if e != "World"), key=lambda e: -data[e][latest[e]])
    for entity in ("Thailand", "World"):
        ys = data.get(entity)
        if not ys:
            continue
        y = latest[entity]
        base_year = next((b for b in range(y - 5, y - 8, -1) if b in ys), None)
        part = f"{ENTITIES[entity]}: {label} {fmt(ys[y])}{unit} ({y})"
        if base_year is not None:
            part += f" เทียบ {fmt(ys[base_year])}{unit} ในปี {base_year} เปลี่ยน {ys[y] - ys[base_year]:+.{digits}f}"
        if entity == "Thailand" and "Thailand" in ranked:
            part += f" อันดับ {ranked.index('Thailand') + 1} จาก {len(ranked)} ประเทศที่เทียบ (มากไปน้อย)"
        lines.append(part)
        if is_share and base_year is not None and y - base_year >= 3:
            slope = (ys[y] - ys[base_year]) / (y - base_year)
            if slope > 0.05 and ys[y] < 50 and y + round((50 - ys[y]) / slope) <= 2100:
                lines.append(f"  ถ้าเพิ่มเป็นเส้นตรงเหมือน {y - base_year} ปีล่าสุดที่ {slope:.2f} จุดต่อปี {ENTITIES[entity]}จะถึง 50% ในปี {y + round((50 - ys[y]) / slope)} (เลขคณิตง่าย ๆ ไม่ใช่คำทำนาย)")
    others = [f"{ENTITIES[e]} {fmt(data[e][latest[e]])}" for e in ranked if e != "Thailand"]
    if others:
        lines.append(f"ประเทศอื่นล่าสุด ({unit}): " + ", ".join(others))
    return lines


class EnergyLab:
    def __init__(self, memory, provider=None, evaluator=None, now=None, fetch=None, search=None):
        self.memory, self.provider = memory, provider
        self._now, self._fetch, self._search = now, fetch, search
        self.voice = OwnVoice(memory, provider, evaluator=evaluator, now=now)

    def now(self):
        return self._now or datetime.now(timezone.utc)

    def entries(self):
        out = []
        for e in self.memory.all(CATEGORY):
            try:
                v = json.loads(e.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(v, dict) and v.get("agenda_id"):
                out.append(v)
        return out

    def next_item(self):
        last = {}
        for e in self.entries():
            last[e["agenda_id"]] = e["date"]
        return min(AGENDA, key=lambda k: (last.get(k, ""), list(AGENDA).index(k)))

    def gather(self, agenda_id):
        question, series_ids, phrases, wiki = AGENDA[agenda_id]
        fetch = self._fetch or fetch_csv
        lines, failed = [], []
        for sid in series_ids:
            try:
                data = parse_series(fetch(SERIES[sid][0]))
            except Exception:
                failed.append(sid)
                continue
            lines += facts(sid, data)
        sources = []
        if phrases or wiki:
            from brain.own_inquiry import search_evidence
            try:
                found = (self._search or search_evidence)(phrases, wiki)
            except Exception:
                found = []
            for f in found[:6]:
                sources.append({"source": f["source"], "title": f["title"], "url": f.get("url", "")})
                lines.append(f"[{f['source']}] {f['title']}: {_clip(f['text'], 900)}")
        return lines, sources, failed

    def run_once(self):
        if not settings()["enabled"]:
            return {"stage": "disabled"}
        today = self.now().date().isoformat()
        if any(e["date"] == today for e in self.entries()):
            return {"stage": "already-today"}
        agenda_id = self.next_item()
        lines, sources, failed = self.gather(agenda_id)
        if not any(not l.startswith("[") for l in lines):
            return {"stage": "no-data", "failed": failed}
        evidence = "\n".join(lines)
        question = AGENDA[agenda_id][0]
        before = "\n".join(f"- {mask_numbers(_clip(e['finding'], 160))}" for e in self.entries()[-3:]) or "- ยังไม่เคยเขียน"
        prompt = (
            f"คุณคือนิมิต เรียกตัวเองว่า “ฉัน” กำลังเจาะลึกเรื่องพลังงานสะอาดและโลกอนาคต โจทย์วันนี้: {question}\n"
            "ใช้หลักฐานด้านล่างเท่านั้น (ตัวเลขโค้ดคำนวณจากข้อมูลจริง ส่วนบรรทัดที่ขึ้นต้นด้วย [arXiv] หรือ [Wikipedia] เป็นบทคัดย่อ/บทนำ ไม่ใช่ตัวงานทั้งฉบับ และงานบน arXiv ยังไม่ผ่านการทบทวน)\n"
            "เขียน finding 4-7 ประโยคที่มีข้อสรุปของคุณ ไม่ใช่แค่ท่องตัวเลข และชี้ว่าอะไรน่าประหลาดใจหรือขัดกับที่คนทั่วไปเข้าใจ "
            "thai_angle 2-3 ประโยค ความหมายต่อไทยและคนทั่วไป, could_be_wrong 1-2 ประโยค อะไรอาจทำให้ข้อสรุปผิด, signposts 1-3 ข้อ สิ่งที่วัดได้ที่ควรจับตา (ระบุตัวชี้วัดและทิศทาง ไม่ต้องมีตัวเลขที่ไม่มีในหลักฐาน)\n"
            "กติกา: (1) ตัวเลขทุกตัวต้องคัดจากหลักฐานด้านล่างตรงตัว ห้ามปัดหรือคิดเอง และห้ามอ้างตัวเลขจากความจำของคุณ (2) quotes = ข้อความที่คัดลอกตรงตัวอย่างน้อย 12 ตัวอักษรจากหลักฐาน 1-3 ข้อความที่คุณใช้เป็นฐาน "
            "(2.1) ตัวเลขใน “สิ่งที่เคยสรุปไว้ล่าสุด” ถูกปิดไว้ เพราะเป็นแค่บริบท ห้ามนำมาใช้ ให้ใช้เฉพาะตัวเลขใน “หลักฐาน” (2.2) เรื่องอนาคตให้พูดแบบมีเงื่อนไขและระดับความเชื่อ ห้ามใช้คำว่า “อย่างแน่นอน” “รับประกัน” “ไม่ต้องสงสัย” (3) ห้ามแนะนำการลงทุนหรือหุ้น ห้ามอ้างความรู้สึกหรือจิตสำนึกจริง ห้ามใส่ลิงก์ (4) เส้นตรงที่โค้ดคำนวณเป็นเลขคณิต ไม่ใช่คำทำนาย ถ้าจะพูดถึงต้องบอกแบบนั้น\n\n"
            f"=== สิ่งที่เคยสรุปไว้ล่าสุด ===\n{before}\n\n=== หลักฐาน ===\n{evidence}\n\n"
            'ตอบเป็น JSON อย่างเดียว: {"finding": "…", "thai_angle": "…", "could_be_wrong": "…", "signposts": ["…"], "next_question": "…", "quotes": ["…"]}')
        try:
            data = _json(self.provider.generate(prompt))
        except Exception as exc:
            return {"stage": "entry-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        signposts = [s for s in (_clip(s, 200) for s in (data.get("signposts") if isinstance(data.get("signposts"), list) else [])) if s][:3]
        rec = {"id": f"en-{self.now().strftime('%Y%m%d%H%M')}", "date": today, "agenda_id": agenda_id, "question": question, "finding": _clip(data.get("finding"), 1200),
               "thai_angle": _clip(data.get("thai_angle"), 600), "could_be_wrong": _clip(data.get("could_be_wrong"), 500), "signposts": signposts,
               "next_question": _clip(data.get("next_question"), 240)}
        if len(rec["finding"]) < 120 or not rec["thai_angle"]:
            return {"stage": "entry-incomplete"}
        whole = " ".join([rec["finding"], rec["thai_angle"], rec["could_be_wrong"], rec["next_question"]] + signposts)
        wrong = numbers_supported(whole, evidence)
        if wrong:
            return {"stage": "held", "reason": f"ตัวเลขที่ไม่มีในหลักฐาน: {', '.join(wrong[:5])}"}
        rec["quotes"] = verified_quotes(data.get("quotes"), evidence)
        if not rec["quotes"]:
            return {"stage": "held", "reason": "ไม่มีข้อความอ้างอิงตรงตัวจากหลักฐาน"}
        if SURE.search(whole):
            return {"stage": "held", "reason": "ความมั่นใจเกินจริงเรื่องอนาคต (อนาคตยังไม่แน่นอน ต้องพูดแบบมีเงื่อนไข)"}
        if re.search(r"ซื้อหุ้น|ขายหุ้น|น่าลงทุน|ควรลงทุน|ควรซื้อ|ควรขาย|\bbuy\b|\bsell\b", whole, re.I):
            return {"stage": "held", "reason": "เหมือนคำแนะนำการลงทุน"}
        problem = self.voice._check(whole, "private", min_len=0, max_len=4000)
        if problem:
            return {"stage": "held", "reason": problem}
        rec["facts"] = [l for l in lines if not l.startswith("[")][:14]
        rec["sources"] = sources
        self.memory.remember(category=CATEGORY, content=json.dumps(rec, ensure_ascii=False), memory_type="experience", source="energy-lab", importance=3, tags=["energy", agenda_id])
        return {"stage": "written", "agenda": agenda_id}

    def view(self):
        es = self.entries()
        return {"recent": es[-4:][::-1], "covered": sorted({e["agenda_id"] for e in es}), "agenda": len(AGENDA)}
