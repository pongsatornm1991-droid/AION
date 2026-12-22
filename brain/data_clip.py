"""Short futuristic data clips: a line that draws itself, with narration built by code from real numbers.

Owner, 2026-12-22, idea 2. No model writes anything here: every number and sentence comes from the series itself, so there
is nothing to hallucinate. One topic a week, rotating. tools/render_data_clip.py renders the brief and queues the clip
behind the same publisher gates as every other daily clip.
"""

import hashlib
from datetime import date, timedelta

WINDOW_PAGE = "https://github.com/pongsatornm1991-droid/AION/tree/main/public/nimit"
TOPICS = ("solar_th", "co2", "ev_th", "solar_cost", "carbon_th")
# topic -> (energy_lab series, unit on screen, spoken unit, title, spoken subject)
ENERGY = {
    "solar_th": ("solar_share", "%", "เปอร์เซ็นต์", "ไฟฟ้าจากแสงอาทิตย์: ไทยเทียบโลก", "สัดส่วนไฟฟ้าที่มาจากแสงอาทิตย์"),
    "ev_th": ("ev_share", "%", "เปอร์เซ็นต์", "รถยนต์ไฟฟ้าในยอดขายรถใหม่: ไทยเทียบโลก", "สัดส่วนรถไฟฟ้าในยอดขายรถใหม่"),
    "carbon_th": ("carbon_intensity", "gCO₂/kWh", "กรัมคาร์บอนไดออกไซด์ต่อหนึ่งหน่วยไฟฟ้า", "ไฟฟ้าหนึ่งหน่วยปล่อยคาร์บอนเท่าไร", "คาร์บอนที่ปล่อยจากการผลิตไฟฟ้าหนึ่งหน่วย"),
    "solar_cost": ("solar_cost", "US$/W", "ดอลลาร์ต่อวัตต์", "ราคาแผงโซลาร์ลดลงแค่ไหน", "ราคาแผงโซลาร์เซลล์"),
}
SAY_HOOK = {
    "solar_th": "แสงอาทิตย์กลายเป็นไฟฟ้าได้มากขึ้นเร็วแค่ไหน ฉันเอาข้อมูลจริงมาวาดเป็นเส้นให้ดู",
    "ev_th": "รถใหม่ที่ขายได้ เป็นรถไฟฟ้ากี่คันในร้อยคัน ฉันเอาข้อมูลจริงมาวาดเป็นเส้นให้ดู",
    "carbon_th": "เปิดไฟหนึ่งครั้ง มีคาร์บอนตามมาเท่าไร ฉันเอาข้อมูลจริงมาวาดเป็นเส้นให้ดู",
    "solar_cost": "แผงโซลาร์เคยแพงแค่ไหน และตอนนี้เหลือเท่าไร ฉันเอาข้อมูลจริงมาวาดเป็นเส้นให้ดู",
    "co2": "อากาศที่เราหายใจกำลังเปลี่ยน ฉันเอาข้อมูลคาร์บอนไดออกไซด์จากยอดเขาในฮาวายมาวาดให้ดู",
}
CLOSING = "เส้นนี้คืออดีตที่วัดได้ ไม่ใช่คำทำนาย คุณอยากเห็นเส้นต่อไปเป็นแบบไหน"


def _num(v):
    return f"{v:,.0f}" if abs(v) >= 100 else f"{v:,.1f}" if abs(v) >= 1 else f"{v:.2f}"


def topic_for(day):
    return TOPICS[(day.toordinal() - 1) // 7 % len(TOPICS)]   # continuous weeks: ISO week numbers jump at New Year


def energy_chart(topic, fetch_csv):
    """(chart, narration lines, big numbers, source url) or None when the data is not enough."""
    from brain.energy_lab import SERIES, parse_series

    series_id, unit, spoken, title, subject = ENERGY[topic]
    slug = SERIES[series_id][0]
    data = parse_series(fetch_csv(slug))
    names = [n for n in ("Thailand", "World") if data.get(n)]
    if topic == "solar_cost":
        names = [n for n in ("World",) if data.get(n)]
    if not names:
        return None
    years = sorted(set.intersection(*(set(data[n]) for n in names)))[-14:]
    if len(years) < 6:
        return None
    y0, y1 = years[-6], years[-1]
    label = {"Thailand": "ไทย", "World": "โลก"}
    series = [{"name": label[n], "values": [data[n][y] for y in years]} for n in names]
    main = "World" if "World" in names else names[0]
    lines = [SAY_HOOK[topic], f"ค่าของทั้งโลกในปี {y0} {subject}อยู่ที่ {_num(data[main][y0])} {spoken} พอถึงปี {y1} เป็น {_num(data[main][y1])} {spoken}"]
    big = [{"value": "?", "label": title}, {"value": _num(data[main][y1]), "label": f"โลก ปี {y1} ({unit})"}]
    if "Thailand" in names:
        th, world = data["Thailand"][y1], data["World"][y1]
        side = "สูงกว่า" if th > world else "ต่ำกว่า" if th < world else "เท่ากับ"
        lines.append(f"ส่วนประเทศไทยในปี {y1} อยู่ที่ {_num(th)} {spoken} {side}ค่าของโลก")
        big.append({"value": _num(th), "label": f"ไทย ปี {y1} ({unit})"})
    else:
        change = (data[main][y1] - data[main][y0]) / data[main][y0] * 100
        lines.append(f"ภายในช่วงนั้น ราคา{'ลดลง' if change < 0 else 'เพิ่มขึ้น'} {abs(change):.0f} เปอร์เซ็นต์")
        big.append({"value": f"{change:+.0f}%", "label": f"เปลี่ยนจากปี {y0}"})
    lines.append(CLOSING)
    big.append({"value": str(y1), "label": "ข้อมูลล่าสุด"})
    chart = {"title": title, "unit": unit, "source": "Ember / Our World in Data", "xLabels": [str(y) for y in years], "series": series}
    return chart, lines, big, f"https://ourworldindata.org/grapher/{slug}"


def co2_chart(fetch_text):
    from brain.sensors import CO2_URL, co2_rows

    rows = co2_rows(fetch_text(CO2_URL))[-260:]
    if len(rows) < 100:
        return None
    day, value, before = rows[-1]
    first_day, first, _ = rows[0]
    lines = [SAY_HOOK["co2"], f"ค่ารายสัปดาห์ล่าสุดคือ {value:.1f} ส่วนในล้านส่วน"]
    big = [{"value": "CO₂", "label": "สถานี Mauna Loa"}, {"value": f"{value:.1f}", "label": f"ppm สัปดาห์ {day}"}]
    if before:
        lines.append(f"เมื่อหนึ่งปีก่อนอยู่ที่ {before:.1f} ต่างกัน {value - before:+.1f}".replace("+", "เพิ่มขึ้น ").replace(" -", " ลดลง "))
        big.append({"value": f"{value - before:+.1f}", "label": "ppm จากปีก่อน"})
    lines.append(CLOSING)
    big.append({"value": f"{value - first:+.1f}", "label": f"ppm จากปี {first_day.year}"})
    chart = {"title": "CO₂ ในบรรยากาศ", "unit": "ppm", "source": "NOAA Global Monitoring Laboratory", "xLabels": [d.strftime("%Y-%m") for d, _, _ in rows],
             "series": [{"name": "CO₂", "values": [v for _, v, _ in rows]}]}
    return chart, lines, big, CO2_URL


def build_brief(day, fetch_csv=None, fetch_text=None, topic=None):
    """The clip brief for a date, or None when its data cannot be had."""
    from brain.identity_disclosure import DISCLOSURE_TH

    topic = topic or topic_for(day)
    if topic == "co2":
        from brain.sensors import fetch_text as default_text
        made = co2_chart(fetch_text or default_text)
    else:
        from brain.energy_lab import fetch_csv as default_csv
        made = energy_chart(topic, fetch_csv or default_csv)
    if not made:
        return None
    chart, lines, big, source = made
    digest = hashlib.sha256(f"{day}{topic}".encode()).hexdigest()[:6]
    return {
        "id": f"{day.isoformat()}-data-{topic.replace('_', '-')}-{digest}",
        "kind": "data",
        "title": chart["title"],
        "caption": f"{chart['title']} — เส้นนี้วาดจากข้อมูลจริง ({chart['source']}) คุณอยากเห็นเส้นต่อไปเป็นแบบไหน",
        "description": f"{chart['title']} จากข้อมูลของ {chart['source']} ตัวเลขทุกตัวคำนวณด้วยโค้ด เป็นข้อมูลอดีต ไม่ใช่คำทำนายหรือคำแนะนำ\n\n{DISCLOSURE_TH}",
        "hashtags": ["นิมิต", "ข้อมูลเล่าเรื่อง", "โลกอนาคต", "พลังงานสะอาด"],
        "language": "th",
        "sources": [source, WINDOW_PAGE],
        "voice": "th-TH-NiwatNeural",
        "chart": chart,
        "beats": [{"narration": line, "big": big[i]} for i, line in enumerate(lines)],
    }


def already_this_week(root, day):
    """A data clip dated within the last 6 days is already queued, published or rejected."""
    from pathlib import Path
    base = Path(root) / "content" / "claude_clips"
    since = (day - timedelta(days=6)).isoformat()
    for folder in ("ready", "published", "rejected", "attempts"):
        for p in (base / folder).glob("*-data-*.json"):
            if p.name[:10] >= since:
                return True
    return False
