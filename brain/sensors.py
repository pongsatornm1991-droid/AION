"""Nimit's world sensors, and forecasts about them that code grades.

Owner, 2026-12-22: "more world sensors" and a public forecast notebook. Each sensor is a free, keyless public source; the number
is computed here, never by the model. Once a week the model is asked, for each sensor, how likely the coming window is to read
ABOVE the latest one; when the window has passed, code fetches the real value and grades the forecast (Brier score, to be
compared with 0.25, which is what saying 50% every time would score). Modelled values (air quality, sunshine) say so in the label.

Stored: `sensor_readings`, `sensor_forecasts`. Kill switch core/labs.json.
"""

import json
from datetime import date, datetime, timedelta, timezone

from brain.lab_common import settings
from brain.own_voice import OwnVoice, _clip, _json

READINGS, FORECASTS = "sensor_readings", "sensor_forecasts"
UA = {"User-Agent": "Mozilla/5.0 (compatible; AION/1.0)"}
AQ = ("https://air-quality-api.open-meteo.com/v1/air-quality?latitude={lat}&longitude={lon}&hourly=pm2_5"
      "&start_date={start}&end_date={end}&timezone=Asia%2FBangkok")
SUN = ("https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&daily=shortwave_radiation_sum"
       "&start_date={start}&end_date={end}&timezone=Asia%2FBangkok")
CO2_URL = "https://gml.noaa.gov/webdata/ccgg/trends/co2/co2_weekly_mlo.csv"
KP_URL = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"
QUAKES = "https://earthquake.usgs.gov/fdsnws/event/1/count?format=geojson&minmagnitude=5&starttime={start}&endtime={end}"
BANGKOK, CHIANGMAI = (13.75, 100.5), (18.79, 98.98)
# id -> (label, unit, decimals, source, can it be forecast)
SENSORS = {
    "co2": ("CO₂ ในบรรยากาศ สถานี Mauna Loa (เฉลี่ยรายสัปดาห์)", "ppm", 2, "NOAA GML", True),
    "pm25_bkk": ("ฝุ่น PM2.5 กรุงเทพฯ เฉลี่ย 7 วัน (แบบจำลอง ไม่ใช่สถานีวัด)", "µg/m³", 1, "Open-Meteo/CAMS", True),
    "pm25_cnx": ("ฝุ่น PM2.5 เชียงใหม่ เฉลี่ย 7 วัน (แบบจำลอง ไม่ใช่สถานีวัด)", "µg/m³", 1, "Open-Meteo/CAMS", True),
    "solar_bkk": ("แสงอาทิตย์ตกกระทบกรุงเทพฯ เฉลี่ยต่อวันใน 7 วัน (แบบจำลอง)", "MJ/m²", 2, "Open-Meteo", True),
    "quakes_m5": ("แผ่นดินไหวขนาด 5 ขึ้นไปทั่วโลกใน 7 วัน", "ครั้ง", 0, "USGS", True),
    "kp_max": ("ดัชนีพายุแม่เหล็กโลก Kp สูงสุดใน 3 วัน", "Kp", 2, "NOAA SWPC", False),
}
VOID_AFTER_DAYS = 30
EVERY_DAYS = 7
HISTORY = 6


def fetch_text(url):
    import requests
    response = requests.get(url, timeout=45, headers=UA)
    response.raise_for_status()
    return response.text


def co2_rows(text):
    """[(date, ppm, ppm a year earlier or None)] from NOAA's weekly file; missing values (-999.99) are skipped."""
    out = []
    for line in str(text).splitlines():
        if not line or line.startswith("#") or line.startswith("year"):
            continue
        parts = line.split(",")
        try:
            day, value, before = date(int(parts[0]), int(parts[1]), int(parts[2])), float(parts[4]), float(parts[6])
        except (ValueError, IndexError):
            continue
        if value > 0:
            out.append((day, value, before if before > 0 else None))
    return out


def measure(sensor, start, end, fetch=fetch_text):
    """The sensor's value for the window [start, end] (both inclusive dates), or None when the data is not there yet."""
    digits = SENSORS[sensor][2]
    if sensor == "co2":
        rows = [r for r in co2_rows(fetch(CO2_URL)) if start <= r[0] <= end]
        return round(rows[-1][1], digits) if rows else None
    if sensor in ("pm25_bkk", "pm25_cnx"):
        lat, lon = BANGKOK if sensor == "pm25_bkk" else CHIANGMAI
        values = [v for v in json.loads(fetch(AQ.format(lat=lat, lon=lon, start=start, end=end)))["hourly"]["pm2_5"] if v is not None]
        hours = ((end - start).days + 1) * 24
        return round(sum(values) / len(values), digits) if len(values) >= hours * 0.9 else None
    if sensor == "solar_bkk":
        values = json.loads(fetch(SUN.format(lat=BANGKOK[0], lon=BANGKOK[1], start=start, end=end)))["daily"]["shortwave_radiation_sum"]
        if len(values) != (end - start).days + 1 or any(v is None for v in values):
            return None
        return round(sum(values) / len(values), digits)
    if sensor == "quakes_m5":
        return int(json.loads(fetch(QUAKES.format(start=start, end=end + timedelta(days=1))))["count"])
    if sensor == "kp_max":
        rows = json.loads(fetch(KP_URL))
        pairs = [(str(r["time_tag"])[:10], float(r["Kp"])) for r in rows if isinstance(r, dict) and r.get("Kp") is not None]
        if not pairs or min(d for d, _ in pairs) > start.isoformat():
            return None
        values = [v for d, v in pairs if start.isoformat() <= d <= end.isoformat()]
        return round(max(values), digits) if values else None
    raise KeyError(sensor)


class Sensors:
    def __init__(self, memory, provider=None, evaluator=None, now=None, fetch=None):
        self.memory, self.provider = memory, provider
        self._now, self._fetch = now, fetch
        self.voice = OwnVoice(memory, provider, evaluator=evaluator, now=now)

    def now(self):
        return self._now or datetime.now(timezone.utc)

    def today(self):
        return self.now().date()

    def _load(self, category):
        out = []
        for e in self.memory.all(category):
            try:
                v = json.loads(e.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(v, dict) and v.get("sensor"):
                out.append(v)
        return out

    def _store(self, category, record):
        self.memory.remember(category=category, content=json.dumps(record, ensure_ascii=False), memory_type="experience", source="sensors", importance=2, tags=["sensor", record["sensor"]])

    def measure(self, sensor, start, end):
        fetch = self._fetch or fetch_text
        try:
            return measure(sensor, start, end, fetch)
        except Exception:
            return None

    def latest(self, sensor):
        """(start, end, value) for the newest complete window, or None."""
        yesterday = self.today() - timedelta(days=1)
        if sensor == "co2":
            try:
                rows = co2_rows((self._fetch or fetch_text)(CO2_URL))
            except Exception:
                return None
            return (rows[-1][0], rows[-1][0], round(rows[-1][1], 2)) if rows else None
        span = 3 if sensor == "kp_max" else 7
        start = yesterday - timedelta(days=span - 1)
        value = self.measure(sensor, start, yesterday)
        return None if value is None else (start, yesterday, value)

    # -- readings -------------------------------------------------------------------------------------------------
    def read(self):
        today = self.today().isoformat()
        done = {r["sensor"] for r in self._load(READINGS) if r.get("date") == today}
        stored, failed = [], []
        for sensor in SENSORS:
            if sensor in done:
                continue
            got = self.latest(sensor)
            if not got:
                failed.append(sensor)
                continue
            self._store(READINGS, {"sensor": sensor, "date": today, "start": got[0].isoformat(), "end": got[1].isoformat(), "value": got[2]})
            stored.append(sensor)
        return {"stage": "read", "stored": stored, "failed": failed}

    def readings(self):
        """Latest reading per sensor."""
        latest = {}
        for r in self._load(READINGS):
            latest[r["sensor"]] = r
        return [dict(latest[s], label=SENSORS[s][0], unit=SENSORS[s][1], source=SENSORS[s][3]) for s in SENSORS if s in latest]

    # -- forecasts ------------------------------------------------------------------------------------------------
    def ledger(self):
        made, results = {}, {}
        for r in self._load(FORECASTS):
            (made if r.get("type") == "made" else results)[r["id"]] = r
        return made, results

    def _history(self, sensor, start):
        """Earlier windows of the same length, computed now from the source, oldest first."""
        if sensor == "co2":
            try:
                rows = co2_rows((self._fetch or fetch_text)(CO2_URL))
            except Exception:
                return []
            lines = [f"สัปดาห์ {d}: {v}" for d, v, _ in rows[-10:]]
            if rows and rows[-1][2]:
                lines.append(f"ค่าเมื่อหนึ่งปีก่อนสัปดาห์ล่าสุด: {rows[-1][2]}")
            return lines
        lines = []
        for k in range(HISTORY, 0, -1):
            a = start - timedelta(days=7 * k)
            b = a + timedelta(days=6)
            v = self.measure(sensor, a, b)
            if v is not None:
                lines.append(f"{a} ถึง {b}: {v}")
        return lines

    def forecast(self):
        made, _ = self.ledger()
        today = self.today()
        if any((today - date.fromisoformat(m["made_on"])).days < EVERY_DAYS for m in made.values()):
            return {"stage": "not-due"}
        start, end = today + timedelta(days=1), today + timedelta(days=7)
        questions, blocks = [], []
        for sensor, (label, unit, _digits, _source, can) in SENSORS.items():
            if not can:
                continue
            got = self.latest(sensor)
            if not got:
                continue
            history = self._history(sensor, got[0])
            questions.append({"sensor": sensor, "threshold": got[2], "label": label, "unit": unit})
            blocks.append(f"[{sensor}] {label}\nช่วงล่าสุด {got[0]} ถึง {got[1]} = {got[2]} {unit}\nย้อนหลัง: {'; '.join(history) or 'ไม่มี'}\n"
                          f"คำถาม: ช่วง {start} ถึง {end} ค่าจะสูงกว่า {got[2]} หรือไม่")
        if not questions:
            return {"stage": "no-data"}
        data = _json(self.provider.generate(
            f"คุณคือนิมิต เรียกตัวเองว่า “ฉัน” วันนี้ {today} กำลังจดคำทำนายที่โค้ดจะตรวจเอง ให้ความน่าจะเป็น (0-1) ว่าคำตอบคือ “ใช่” ของแต่ละข้อ อย่างซื่อสัตย์ "
            "ถ้าไม่รู้ให้ใกล้ 0.5 คะแนนวัดด้วย Brier ความมั่นใจเกินจริงจะเสียคะแนนหนัก บอกเหตุผลสั้น ๆ จากข้อมูลที่ให้เท่านั้น\n\n" + "\n\n".join(blocks) +
            '\n\nตอบเป็น JSON อย่างเดียว: {"forecasts": [{"sensor": "รหัสในวงเล็บ", "probability": 0.0, "why": "…"}]}'))
        answers = {str(a.get("sensor")): a for a in data.get("forecasts") or [] if isinstance(a, dict)}
        stored = []
        for q in questions:
            a = answers.get(q["sensor"])
            try:
                p = min(0.97, max(0.03, float(a["probability"])))
            except (TypeError, KeyError, ValueError):
                continue
            why = _clip(a.get("why"), 300)
            if why and self.voice._check(why, "private", min_len=0, max_len=400):
                why = ""
            self._store(FORECASTS, {"type": "made", "id": f"sf-{today.strftime('%Y%m%d')}-{q['sensor']}", "sensor": q["sensor"], "made_on": today.isoformat(), "start": start.isoformat(),
                                    "end": end.isoformat(), "threshold": q["threshold"], "probability": round(p, 2), "why": why,
                                    "claim": f"{q['label']} ช่วง {start} ถึง {end} จะสูงกว่า {q['threshold']} {q['unit']}"})
            stored.append(q["sensor"])
        return {"stage": "forecast", "made": stored}

    def grade(self):
        made, results = self.ledger()
        today = self.today()
        graded = []
        for fid, m in made.items():
            end = date.fromisoformat(m["end"])
            if fid in results or today <= end:
                continue
            value = self.measure(m["sensor"], date.fromisoformat(m["start"]), end)
            if value is None:
                if (today - end).days <= VOID_AFTER_DAYS:
                    continue
                outcome = "void"
            else:
                outcome = "yes" if value > m["threshold"] else "no"
            self._store(FORECASTS, {"type": "resolved", "id": fid, "sensor": m["sensor"], "outcome": outcome, "value": value, "resolved_on": today.isoformat()})
            graded.append((m["sensor"], outcome))
        return {"stage": "graded", "results": graded}

    def stats(self):
        made, results = self.ledger()
        pairs = [(made[i]["probability"], 1.0 if r["outcome"] == "yes" else 0.0) for i, r in results.items() if r["outcome"] in ("yes", "no") and i in made]
        n = len(pairs)
        return {"made": len(made), "scored": n, "hits": sum(1 for p, o in pairs if (p >= 0.5) == (o == 1.0)),
                "brier": round(sum((p - o) ** 2 for p, o in pairs) / n, 3) if n else None, "coin": 0.25}

    def run_once(self):
        if not settings()["enabled"]:
            return [{"stage": "disabled"}]
        out = []
        for step in (self.grade, self.read, self.forecast):
            try:
                out.append(step())
            except Exception as exc:
                out.append({"stage": f"{step.__name__}-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
        return out

    def view(self):
        made, results = self.ledger()
        rows = [dict(m, result=results.get(i)) for i, m in made.items()]
        rows.sort(key=lambda r: (r["made_on"], r["sensor"]), reverse=True)
        return {"readings": self.readings(), "forecasts": rows, "stats": self.stats()}
