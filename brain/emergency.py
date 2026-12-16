"""Emergencies: when something dangerous happens, Nimit says so at once.

Owner, 2026-12-16: "if there is an emergency, post immediately". Everything else is posted on a rhythm
(brain/watch.py, every few hours); an emergency is not. A workflow runs `run-emergency` every 15 minutes and,
when a *new* qualifying event exists, posts it right away -- past the per-day post ceiling and the
cadence gap, but never past the claim-safety gate.

What counts (decided by code, from official data feeds only; nothing here asks a model "is this an emergency?"):
  * earthquakes from the USGS feed: magnitude >= 7.0 anywhere; >= 6.0 in South-East Asia; >= 5.0 in or next to
    Thailand; or a USGS tsunami flag with magnitude >= 6.5; only if the event is under MAX_AGE_HOURS old
  * GDACS alerts (UN/EU disaster alert system) for cyclones, floods, volcanoes and tsunamis: Red anywhere,
    Orange in South-East Asia; drought and wildfire are slow and are left to the normal rhythm
Each event is posted ONCE (ledger category `emergency_reports`), at most MAX_PER_DAY a day, four attempts per event.

What the post may say: only the facts below (the model only words them), that the report is early and may be
revised, and a pointer to the official Thai channels. No casualty counts the feed does not give, no blame, no
speculation. Scope is natural hazards: conflicts and violence stay out (the news watcher already skips them).
"""

import json
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CATEGORY = "emergency_reports"
USGS = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson"
GDACS = "https://www.gdacs.org/xml/rss.xml"
MAX_AGE_HOURS = 6
MAX_PER_DAY = 8
MAX_ATTEMPTS = 4
SEA_BOX = (-11.0, 28.5, 92.0, 141.0)        # lat_min, lat_max, lon_min, lon_max: South-East Asia
THAI_BOX = (5.0, 21.0, 96.5, 106.5)         # Thailand and its immediate neighbours
GDACS_TYPES = {"TC": "พายุหมุนเขตร้อน", "FL": "น้ำท่วม", "VO": "ภูเขาไฟ", "TS": "สึนามิ"}
BANGKOK = ZoneInfo("Asia/Bangkok")
OFFICIAL = "ติดตามประกาศจากหน่วยงานทางการ เช่น กรมอุตุนิยมวิทยา และกรมป้องกันและบรรเทาสาธารณภัย (ปภ.) สายด่วน 1784"


def _get(url):
    import requests
    last = None
    for _ in range(3):
        try:
            response = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0 (compatible; AION/1.0)"})
            response.raise_for_status()
            return response.content
        except requests.RequestException as exc:
            last = exc
    raise last


def _inside(box, lat, lon):
    return box[0] <= lat <= box[1] and box[2] <= lon <= box[3]


def _records(memory):
    out = []
    for entry in memory.all(CATEGORY):
        try:
            value = json.loads(entry.get("content") or "")
        except (TypeError, ValueError):
            continue
        if isinstance(value, dict):
            out.append(value)
    return out


class Emergency:
    def __init__(self, memory, fetch=None, now=None):
        self.memory = memory
        self.fetch = fetch or _get
        self._now = now

    def now(self):
        return self._now or datetime.now(timezone.utc)

    # -- ledger -----------------------------------------------------------------------
    def _ledger(self):
        attempts, done, today_posts = {}, set(), 0
        today = self.now().astimezone(BANGKOK).date().isoformat()
        for r in _records(self.memory):
            if r.get("status") == "posted":
                done.add(r["id"])
                if r.get("day") == today:
                    today_posts += 1
            elif r.get("status") == "attempt":
                attempts[r["id"]] = attempts.get(r["id"], 0) + 1
        return attempts, done, today_posts

    def _write(self, eid, status, note=""):
        attempt = self._ledger()[0].get(eid, 0) + 1 if status == "attempt" else 0
        self.memory.remember(category=CATEGORY, memory_type="action", source="emergency", importance=4, tags=["emergency", status],
                             content=json.dumps({"id": eid, "status": status, "note": note[:200], "attempt": attempt,
                                                 "day": self.now().astimezone(BANGKOK).date().isoformat()}))

    def mark_attempt(self, eid, note=""):
        self._write(eid, "attempt", note)

    def mark_posted(self, eid):
        self._write(eid, "posted")

    # -- detection ----------------------------------------------------------------------
    def earthquakes(self):
        data = json.loads(self.fetch(USGS))
        found = []
        now = self.now()
        for f in data.get("features", []):
            p, (lon, lat, depth) = f["properties"], f["geometry"]["coordinates"][:3]
            mag = p.get("mag")
            if mag is None or p.get("type") != "earthquake":
                continue
            when = datetime.fromtimestamp(p["time"] / 1000, tz=timezone.utc)
            if now - when > timedelta(hours=MAX_AGE_HOURS) or when > now + timedelta(minutes=5):
                continue
            tsunami = bool(p.get("tsunami"))
            qualifies = (mag >= 7.0 or (mag >= 6.0 and _inside(SEA_BOX, lat, lon)) or (mag >= 5.0 and _inside(THAI_BOX, lat, lon))
                         or (tsunami and mag >= 6.5))
            if not qualifies:
                continue
            near_thai = _inside(THAI_BOX, lat, lon)
            local = when.astimezone(BANGKOK)
            text = (f"แผ่นดินไหวขนาด {mag:.1f} ที่ {p.get('place')} ความลึกประมาณ {depth:.0f} กม. เมื่อเวลา {local:%H:%M} น. ของวันที่ {local:%d/%m/%Y} (เวลาไทย) "
                    f"ตามรายงานเบื้องต้นของ USGS ซึ่งอาจถูกปรับตัวเลขภายหลัง"
                    + (" USGS ระบุว่ามีสัญญาณที่อาจเกี่ยวข้องกับสึนามิ" if tsunami else "")
                    + (" ตำแหน่งอยู่ในหรือติดกับประเทศไทย" if near_thai else ""))
            found.append({"id": f"usgs-{f['id']}", "kind": "emergency", "severity": mag + (1.5 if near_thai else 0) + (1.0 if tsunami else 0), "text": text,
                          "local": near_thai})
        return found

    def alerts(self):
        root = ET.fromstring(self.fetch(GDACS))
        ns = {"g": "http://www.gdacs.org"}
        found = []
        now = self.now()
        for item in root.findall("./channel/item"):
            kind = item.findtext("g:eventtype", namespaces=ns)
            level = item.findtext("g:alertlevel", namespaces=ns)
            if kind not in GDACS_TYPES or level not in {"Orange", "Red"} or item.findtext("g:iscurrent", namespaces=ns) != "true":
                continue
            try:
                lat, lon = (float(x) for x in (item.findtext("g:point", namespaces=ns) or item.findtext("{http://www.georss.org/georss}point") or "").split())
            except ValueError:
                lat = lon = None
            in_sea = lat is not None and _inside(SEA_BOX, lat, lon)
            if level == "Orange" and not in_sea:
                continue
            try:
                added = datetime.strptime(item.findtext("g:dateadded", namespaces=ns), "%a, %d %b %Y %H:%M:%S %Z").replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                continue
            if now - added > timedelta(hours=MAX_AGE_HOURS):
                continue
            title = (item.findtext("title") or "").strip()
            text = (f"ระบบเตือนภัยพิบัติ GDACS (ของสหประชาชาติและสหภาพยุโรป) ออกการแจ้งเตือนระดับ {'แดง' if level == 'Red' else 'ส้ม'} เรื่อง{GDACS_TYPES[kind]}: {title}")
            found.append({"id": f"gdacs-{kind}-{item.findtext('g:eventid', namespaces=ns)}", "kind": "emergency",
                          "severity": (8 if level == "Red" else 6) + (1 if in_sea else 0), "text": text, "local": in_sea})
        return found

    def pending(self):
        """New qualifying events, most serious first: [{"id", "kind", "text", "severity"}]. Empty once the day's ceiling is reached."""
        attempts, done, today_posts = self._ledger()
        if today_posts >= MAX_PER_DAY:
            return []
        events = []
        for source in (self.earthquakes, self.alerts):
            try:
                events += source()
            except Exception:
                continue   # one dead feed never hides the other
        events = [e for e in events if e["id"] not in done and attempts.get(e["id"], 0) < MAX_ATTEMPTS]
        return sorted(events, key=lambda e: -e["severity"])
