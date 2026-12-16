"""Weather, football and money, as numbers Nimit computes itself.

Owner, 2026-12-15: wants Nimit "truly futuristic", not a news presenter, and
asked about finance, sport (Manchester United) and weather. Each domain here is
a small, honest calculation from a free public source; the model is only asked
to retell what the code found.

  weather   Open-Meteo: this week's mean temperature in a few cities against the
            same calendar days of the previous years (an anomaly, in degrees C).
  football  ESPN public JSON: Manchester United's last five results, league
            position, points per game, and the next fixture. Facts and form only;
            no betting odds and no score prediction are produced.
  money     Frankfurter (ECB reference rates): how far the baht has moved against
            the dollar, euro, yen and yuan over 30 days and a year, and where today
            sits in the year's range. This is history, not a forecast, and never a
            suggestion to buy or sell anything.

Findings are stored in memory (category `signals`) once per domain per day and
offered to the daily brief as items. A source that is down is skipped.
"""

import json
import statistics
from datetime import date, datetime, timedelta, timezone

CATEGORY = "signals"
CITIES = (("กรุงเทพฯ", 13.75, 100.5), ("เชียงใหม่", 18.79, 98.98), ("โตเกียว", 35.68, 139.69), ("ลอนดอน", 51.51, -0.13),
          ("ซิดนีย์", -33.87, 151.21), ("ไนโรบี", -1.29, 36.82))
THAI_CITIES = (("กรุงเทพฯ", 13.75, 100.5), ("เชียงใหม่", 18.79, 98.98), ("ขอนแก่น", 16.44, 102.83), ("หาดใหญ่", 7.01, 100.47), ("ระยอง", 12.68, 101.28))
AIR_QUALITY = ("https://air-quality-api.open-meteo.com/v1/air-quality?latitude={lat}&longitude={lon}"
               "&hourly=pm2_5&past_days=14&forecast_days=1&timezone=Asia%2FBangkok")
OPEN_METEO_RAIN = ("https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lon}"
                   "&start_date={start}&end_date={end}&daily=precipitation_sum&timezone=Asia%2FBangkok")
PM25_THAI_24H = 37.5   # Thai national 24-hour PM2.5 standard since 2023 (ug/m3)
PM25_WHO_24H = 15.0    # WHO 2021 guideline
RAIN_WINDOW = 30
ARCHIVE_LAG_DAYS = 6
MAN_UTD = "360"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/teams/{team}/schedule"
ESPN_TABLE = "https://site.api.espn.com/apis/v2/sports/soccer/eng.1/standings"
OPEN_METEO_NOW = ("https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                  "&daily=temperature_2m_mean&past_days=7&forecast_days=1&timezone=auto")
OPEN_METEO_PAST = ("https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lon}"
                   "&start_date={start}&end_date={end}&daily=temperature_2m_mean&timezone=auto")
FX = "https://api.frankfurter.dev/v1/{start}..{end}?base=THB&symbols=USD,EUR,JPY,CNY"
import re

_MORE_CONFLICT = re.compile(r"troubles|conflict|genocide|massacre|insurgen|terror|invasion|coup|assassinat|executed|hostage", re.I)
NASA_FEED = "https://api.nasa.gov/neo/rest/v1/feed?start_date={start}&end_date={end}&api_key=DEMO_KEY"
ON_THIS_DAY = "https://api.wikimedia.org/feed/v1/wikipedia/en/onthisday/events/{month}/{day}"
HISTORY_YEARS_AGO = 10
YEARS_BACK = 8
FRESH_MATCH_HOURS = 36
NOT_ADVICE = "นี่คือข้อมูลย้อนหลัง ไม่ใช่การพยากรณ์ และไม่ใช่คำแนะนำให้ซื้อหรือขายอะไร"


def _get(url):
    import requests
    last = None
    for _ in range(3):
        try:
            response = requests.get(url, timeout=45, headers={"User-Agent": "Mozilla/5.0 (compatible; AION/1.0)"})
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            last = exc
    raise last


def _mean(values):
    values = [v for v in values if isinstance(v, (int, float))]
    return sum(values) / len(values) if values else None


class WorldSignals:
    def __init__(self, memory, fetch=None, today=None, now=None):
        self.memory = memory
        self.fetch = fetch or _get
        self._today = today
        self._now_fn = now
        self.magnitude = {}   # domain -> 0..1, how big today's finding is (used by brain/workspace.py)
        self.extra = {}       # domain -> small dict stored with the record (e.g. the latest Man United match, for the fan post)
        self.surprise = {}    # domain -> 0..1, how far it is from what the history leads one to expect (a z-score, capped)

    def today(self):
        return self._today or datetime.now(timezone.utc).date()

    def now(self):
        return self._now_fn() if self._now_fn else datetime.now(timezone.utc)

    # -- weather -------------------------------------------------------------------
    def weather(self):
        today = self.today()
        rows = []
        for name, lat, lon in CITIES:
            try:
                now = self.fetch(OPEN_METEO_NOW.format(lat=lat, lon=lon))["daily"]
                recent = {d: v for d, v in zip(now["time"], now["temperature_2m_mean"]) if v is not None and d < today.isoformat()}
                days = sorted(recent)[-7:]
                if len(days) < 5:
                    continue
                past = self.fetch(OPEN_METEO_PAST.format(lat=lat, lon=lon, start=f"{today.year - YEARS_BACK}-01-01", end=f"{today.year - 1}-12-31"))["daily"]
                by_day = dict(zip(past["time"], past["temperature_2m_mean"]))
            except Exception:
                continue
            baseline = []
            for year in range(today.year - YEARS_BACK, today.year):
                same = [by_day.get(f"{year}-{d[5:]}") for d in days]
                mean = _mean(same)
                if mean is not None and len([v for v in same if v is not None]) >= len(days) - 1:
                    baseline.append(mean)
            if len(baseline) < 5:
                continue
            here, usual = _mean([recent[d] for d in days]), _mean(baseline)
            rows.append((name, here, usual, here - usual, len(baseline), days[0], days[-1], statistics.pstdev(baseline)))
        if not rows:
            return None
        rows.sort(key=lambda r: -abs(r[3]))
        top = rows[0]
        lines = "; ".join(f"{n} {h:.1f}°C (ปกติช่วงเดียวกัน {u:.1f}°C, ต่างไป {d:+.1f})" for n, h, u, d, _, _, _, _ in rows)
        text = (f"สภาพอากาศ: อุณหภูมิเฉลี่ยรายวันช่วง {top[5]} ถึง {top[6]} เทียบกับวันที่เดียวกันของ {top[4]} ปีก่อนหน้า (Open-Meteo): {lines}. "
                f"เมืองที่ผิดปกติที่สุดคือ{top[0]} ต่างไป {top[3]:+.1f}°C ตัวเลขคำนวณโดยโค้ด อากาศสัปดาห์เดียวไม่ใช่หลักฐานของภาวะโลกร้อนโดยตัวมันเอง")
        self.magnitude["weather"] = min(1.0, abs(top[3]) / 5)
        self.surprise["weather"] = min(1.0, abs(top[3]) / max(0.5, top[7]) / 3)
        return (f"weather-{today.isoformat()}", text)

    # -- Thai air quality and rain ---------------------------------------------------------
    def air(self):
        today = self.today()
        rows = []
        for name, lat, lon in THAI_CITIES:
            try:
                hourly = self.fetch(AIR_QUALITY.format(lat=lat, lon=lon))["hourly"]
            except Exception:
                continue
            by_day = {}
            for stamp, value in zip(hourly["time"], hourly["pm2_5"]):
                if isinstance(value, (int, float)) and stamp[:10] < today.isoformat():
                    by_day.setdefault(stamp[:10], []).append(value)
            means = [(d, sum(v) / len(v)) for d, v in sorted(by_day.items()) if len(v) >= 18]
            if len(means) < 10:
                continue
            last7, prev = [m for _, m in means[-7:]], [m for _, m in means[:-7]]
            rows.append({"name": name, "mean": sum(last7) / len(last7), "worst": max(last7), "over_thai": sum(1 for v in last7 if v > PM25_THAI_24H),
                         "over_who": sum(1 for v in last7 if v > PM25_WHO_24H), "prev": sum(prev) / len(prev), "spread": statistics.pstdev(prev),
                         "from": means[-7][0], "to": means[-1][0]})
        if not rows:
            return None
        rows.sort(key=lambda r: -r["mean"])
        worst = rows[0]
        lines = "; ".join(f"{r['name']} เฉลี่ย {r['mean']:.0f} µg/m³ (เกินเกณฑ์ไทย {r['over_thai']}/7 วัน, เกินเกณฑ์ WHO {r['over_who']}/7 วัน)" for r in rows)
        trend = worst["mean"] - worst["prev"]
        text = (f"คุณภาพอากาศ (PM2.5 เฉลี่ยรายวัน {worst['from']} ถึง {worst['to']}, แบบจำลอง Open-Meteo/CAMS ไม่ใช่เครื่องวัดภาคพื้นดิน): {lines}. "
                f"เกณฑ์ไทย {PM25_THAI_24H:g} และ WHO {PM25_WHO_24H:g} µg/m³ ต่อ 24 ชั่วโมง. แย่ที่สุดคือ{worst['name']} "
                f"ต่างจากช่วงก่อนหน้า {trend:+.0f} µg/m³ ตัวเลขคำนวณโดยโค้ด")
        self.magnitude["air"] = min(1.0, worst["mean"] / 75)
        self.surprise["air"] = min(1.0, abs(trend) / max(8.0, worst["spread"]) / 2)
        return (f"air-{today.isoformat()}", text)

    def rain(self):
        today = self.today()
        end = today - timedelta(days=ARCHIVE_LAG_DAYS)
        start = end - timedelta(days=RAIN_WINDOW - 1)
        rows = []
        for name, lat, lon in THAI_CITIES:
            try:
                daily = self.fetch(OPEN_METEO_RAIN.format(lat=lat, lon=lon, start=f"{today.year - YEARS_BACK}-01-01", end=end.isoformat()))["daily"]
            except Exception:
                continue
            by_day = dict(zip(daily["time"], daily["precipitation_sum"]))
            window = [(start + timedelta(days=i)) for i in range(RAIN_WINDOW)]
            here = [by_day.get(d.isoformat()) for d in window]
            if sum(v is not None for v in here) < RAIN_WINDOW - 2:
                continue
            totals = []
            for back in range(1, YEARS_BACK + 1):
                same = []
                for d in window:
                    try:
                        same.append(by_day.get(d.replace(year=d.year - back).isoformat()))
                    except ValueError:      # 29 February
                        same.append(None)
                if sum(v is not None for v in same) >= RAIN_WINDOW - 2:
                    totals.append(sum(v for v in same if v is not None))
            if len(totals) < 5:
                continue
            total, usual = sum(v for v in here if v is not None), sum(totals) / len(totals)
            rows.append({"name": name, "total": total, "usual": usual, "spread": statistics.pstdev(totals), "years": len(totals)})
        if not rows:
            return None
        rows.sort(key=lambda r: -abs(r["total"] - r["usual"]) / max(20.0, r["usual"]))
        top = rows[0]
        lines = "; ".join(f"{r['name']} {r['total']:.0f} มม. (ปกติช่วงเดียวกัน {r['usual']:.0f} มม.)" for r in rows)
        text = (f"ฝนสะสม {RAIN_WINDOW} วัน ({start.isoformat()} ถึง {end.isoformat()}) เทียบกับช่วงเดียวกันของ {top['years']} ปีก่อนหน้า (Open-Meteo): {lines}. "
                f"ผิดปกติที่สุดคือ{top['name']} ตัวเลขคำนวณโดยโค้ด ฝนหนึ่งเดือนไม่ใช่หลักฐานของแนวโน้มระยะยาว")
        deviation = abs(top["total"] - top["usual"])
        self.magnitude["rain"] = min(1.0, deviation / max(20.0, top["usual"]))
        self.surprise["rain"] = min(1.0, deviation / max(15.0, top["spread"]) / 3)
        return (f"rain-{today.isoformat()}", text)

    # -- football --------------------------------------------------------------------
    def football(self):
        try:
            events = self.fetch(ESPN.format(team=MAN_UTD))["events"]
        except Exception:
            return None
        played, nxt = [], None
        for event in sorted(events, key=lambda e: e["date"]):
            comp = event["competitions"][0]
            sides = {c["id"]: c for c in comp["competitors"]}
            if MAN_UTD not in sides or len(sides) != 2:
                continue
            mine = sides[MAN_UTD]
            other = next(c for i, c in sides.items() if i != MAN_UTD)
            if comp["status"]["type"]["name"] == "STATUS_FULL_TIME":
                try:
                    gf, ga = int(float(mine["score"]["value"])), int(float(other["score"]["value"]))
                except (KeyError, TypeError, ValueError):
                    continue
                played.append({"kickoff": event["date"], "date": event["date"][:10], "opp": other["team"]["displayName"], "home": mine["homeAway"] == "home",
                               "gf": gf, "ga": ga})
            elif nxt is None and event["date"] > datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"):
                nxt = {"date": event["date"][:10], "opp": other["team"]["displayName"], "home": mine["homeAway"] == "home"}
        if len(played) < 5:
            return None
        points = lambda m: 3 if m["gf"] > m["ga"] else 1 if m["gf"] == m["ga"] else 0
        last5 = played[-5:]
        form = "".join("W" if points(m) == 3 else "D" if points(m) == 1 else "L" for m in last5)
        season_ppg = sum(points(m) for m in played) / len(played)
        recent_pts = sum(points(m) for m in last5)
        table = ""
        try:
            for entry in self.fetch(ESPN_TABLE)["children"][0]["standings"]["entries"]:
                if entry["team"]["id"] == MAN_UTD:
                    stats = {s["name"]: s["value"] for s in entry["stats"] if "value" in s}
                    table = (f" ตอนนี้อยู่อันดับ {int(stats['rank'])} ของพรีเมียร์ลีก {int(stats['points'])} แต้มจาก {int(stats['gamesPlayed'])} นัด "
                             f"ผลต่างประตู {int(stats['pointDifferential']):+d}")
        except Exception:
            pass
        results = "; ".join(f"{m['date']} {'เหย้า' if m['home'] else 'เยือน'} {m['opp']} {m['gf']}-{m['ga']}" for m in last5)
        upcoming = f" นัดต่อไป: {nxt['date']} {'เหย้า' if nxt['home'] else 'เยือน'} พบ {nxt['opp']}" if nxt else ""
        text = (f"ฟุตบอล แมนเชสเตอร์ ยูไนเต็ด 5 นัดล่าสุด ({form}): {results} ได้ {recent_pts} แต้มจาก 15 "
                f"เฉลี่ย {recent_pts / 5:.2f} แต้มต่อนัด เทียบทั้งฤดูกาล {season_ppg:.2f} แต้มต่อนัด{table}{upcoming} "
                "(ข้อมูล ESPN คำนวณโดยโค้ด ไม่มีการทายผลหรือราคาต่อรอง)")
        self.magnitude["football"] = min(1.0, abs(recent_pts / 5 - season_ppg) / 2)
        last = played[-1]
        try:
            hours = (self.now() - datetime.fromisoformat(last["kickoff"].replace("Z", "+00:00"))).total_seconds() / 3600
        except ValueError:
            hours = 999.0
        fresh = 0 <= hours <= FRESH_MATCH_HOURS
        if fresh:   # Nimit supports this team (core/persona.json): a match that has just finished is the first thing it wants to talk about
            self.magnitude["football"] = max(self.magnitude["football"], 0.85)
        self.extra["football"] = {"fresh": fresh, "kickoff": last["kickoff"], "opp": last["opp"], "home": last["home"], "gf": last["gf"], "ga": last["ga"],
                                  "result": "ชนะ" if last["gf"] > last["ga"] else "เสมอ" if last["gf"] == last["ga"] else "แพ้", "form": form}
        self.surprise["football"] = self.magnitude["football"]   # the season average is what one expects
        return (f"football-{played[-1]['date']}", text)

    # -- money ------------------------------------------------------------------------
    def money(self):
        today = self.today()
        try:
            data = self.fetch(FX.format(start=(today - timedelta(days=370)).isoformat(), end=today.isoformat()))["rates"]
        except Exception:
            return None
        days = sorted(data)
        if len(days) < 200:
            return None
        names = {"USD": "ดอลลาร์สหรัฐ", "EUR": "ยูโร", "JPY": "เยน", "CNY": "หยวน"}
        parts = []
        for code, name in names.items():
            series = [(d, data[d][code]) for d in days if code in data[d]]
            if len(series) < 200:
                continue
            last_day, last = series[-1]
            idx30 = next((v for d, v in reversed(series) if d <= (date.fromisoformat(last_day) - timedelta(days=30)).isoformat()), None)
            idx365 = series[0][1] if date.fromisoformat(last_day) - date.fromisoformat(series[0][0]) >= timedelta(days=330) else None
            year = [v for d, v in series if d > (date.fromisoformat(last_day) - timedelta(days=365)).isoformat()]
            position = (last - min(year)) / (max(year) - min(year)) * 100 if max(year) > min(year) else 50
            # rates are "foreign per baht": a higher number means a STRONGER baht
            seg = f"1 บาทแลกได้ {last:.4f} {name} ({position:.0f}% ของช่วงต่ำสุด-สูงสุดในรอบปี"
            if idx30:
                seg += f"; 30 วันก่อน {(last / idx30 - 1) * 100:+.1f}%"
            if idx365:
                seg += f"; 1 ปีก่อน {(last / idx365 - 1) * 100:+.1f}%"
            parts.append(seg + ")")
        if not parts:
            return None
        text = ("ค่าเงินบาท (อัตราอ้างอิง ECB ผ่าน Frankfurter) ตัวเลขบวกหมายถึงบาทแข็งขึ้นเทียบกับสกุลนั้น: " + "; ".join(parts)
                + f". {NOT_ADVICE}")
        moves = []
        for code in names:
            series = [data[d][code] for d in days if code in data[d]]
            if len(series) > 30:
                moves.append(abs(series[-1] / series[-31] - 1) * 100)
        self.magnitude["money"] = min(1.0, (max(moves) if moves else 0) / 5)
        usual_moves = []
        for code in names:
            series = [data[d][code] for d in days if code in data[d]]
            usual_moves += [abs(series[i] / series[i - 30] - 1) * 100 for i in range(30, len(series), 5)]
        spread = statistics.pstdev(usual_moves) if len(usual_moves) > 10 else 0
        self.surprise["money"] = min(1.0, (max(moves) if moves else 0) / max(0.5, spread) / 3 / 2) if usual_moves else 0.0
        return (f"money-{days[-1]}", text)

    # -- space ---------------------------------------------------------------------------
    def space(self):
        today = self.today()
        try:
            feed = self.fetch(NASA_FEED.format(start=today.isoformat(), end=(today + timedelta(days=6)).isoformat()))
        except Exception:
            return None
        rocks = []
        for day, objects in (feed.get("near_earth_objects") or {}).items():
            for o in objects:
                try:
                    approach = o["close_approach_data"][0]
                    rocks.append({"name": o["name"].strip("()"), "day": day, "lunar": float(approach["miss_distance"]["lunar"]),
                                  "meters": float(o["estimated_diameter"]["meters"]["estimated_diameter_max"]),
                                  "kms": float(approach["relative_velocity"]["kilometers_per_second"])})
                except (KeyError, TypeError, ValueError, IndexError):
                    continue
        if not rocks:
            return None
        rocks.sort(key=lambda r: r["lunar"])
        closest, biggest = rocks[0], max(rocks, key=lambda r: r["meters"])
        text = (f"อวกาศ: ในช่วง 7 วันนี้ NASA นับดาวเคราะห์น้อยที่โคจรผ่านใกล้โลกได้ {len(rocks)} ดวง ดวงที่เฉียดใกล้ที่สุดคือ {closest['name']} "
                f"ผ่านวันที่ {closest['day']} ห่างโลก {closest['lunar']:.1f} เท่าของระยะโลก-ดวงจันทร์ ขนาดประมาณไม่เกิน {closest['meters']:.0f} เมตร "
                f"ความเร็ว {closest['kms']:.1f} กม./วินาที ส่วนดวงใหญ่ที่สุดคือ {biggest['name']} ประมาณไม่เกิน {biggest['meters']:.0f} เมตร "
                f"(ผ่านห่าง {biggest['lunar']:.1f} เท่า) ตัวเลขดึงจาก NASA NeoWs แล้วคำนวณโดยโค้ด "
                "การผ่านใกล้ในความหมายนี้ไม่ใช่การชน และคำว่า 'อาจเป็นอันตราย' ของ NASA เป็นการจัดกลุ่มตามขนาดและวงโคจร ไม่ใช่คำทำนายว่าจะชน")
        self.magnitude["space"] = round(max(0.1, (1 - closest["lunar"] / 20) * 0.6), 2)
        return (f"space-{today.isoformat()}", text)

    # -- the same day, ten years ago -------------------------------------------------------
    def history(self):
        from brain.world_news import _NOT_FOR_COMMENTARY
        today = self.today()
        try:
            events = self.fetch(ON_THIS_DAY.format(month=today.month, day=today.day))["events"]
        except Exception:
            return None
        picks = []
        for e in events:
            try:
                year, line = int(e["year"]), str(e["text"]).strip()
            except (KeyError, TypeError, ValueError):
                continue
            if (year <= today.year - HISTORY_YEARS_AGO and 20 <= len(line) <= 220 and not _NOT_FOR_COMMENTARY.search(line)
                    and not _MORE_CONFLICT.search(line)):
                picks.append((year, line))
        if len(picks) < 2:
            return None
        picks.sort(key=lambda p: -p[0])
        chosen = picks[:4]
        listing = "; ".join(f"{y} ({today.year - y} ปีก่อน): {t}" for y, t in chosen)
        text = (f"วันนี้ ({today.day}/{today.month}) ในอดีต (Wikipedia) เหตุการณ์ที่ไม่เกี่ยวกับความรุนแรง: {listing}. "
                "ใช้เฉพาะรายการนี้ ห้ามเพิ่มข้อเท็จจริง ชวนคิดว่าตั้งแต่นั้นมาโลกเปลี่ยนไปอย่างไร โดยเทียบกับข้อมูลที่นิมิตมีจริงเท่านั้น")
        self.magnitude["history"] = 0.2
        return (f"history-{today.isoformat()}", text)

    # -- store + offer ----------------------------------------------------------------
    def refresh(self, domains=None):
        have = {r.get("id") for r in self._records()}
        stored, failed = 0, []
        for name in ("weather", "air", "rain", "football", "money", "space", "history"):
            if domains and name not in domains:
                continue
            try:
                found = getattr(self, name)()
            except Exception as exc:
                failed.append(f"{name}: {type(exc).__name__}")
                continue
            if not found:
                failed.append(f"{name}: no data")
                continue
            ident, text = found
            if ident in have:
                continue
            self.memory.remember(category=CATEGORY, memory_type="observation", source="world-signals", importance=2,
                                 content=json.dumps({"id": ident, "domain": name, "text": text, "magnitude": self.magnitude.get(name, 0.3), "surprise": round(self.surprise.get(name, 0.0), 2), "extra": self.extra.get(name),
                                                     "on": self.today().isoformat()}, ensure_ascii=False), tags=["signal", name])
            stored += 1
        return {"stage": "stored" if stored or not failed else "all-failed", "stored": stored, "failed": failed}

    def _records(self):
        out = []
        for entry in self.memory.all(CATEGORY):
            try:
                value = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict) and value.get("id") and value.get("text"):
                out.append(value)
        return out

    def findings(self, max_age_days=3):
        """(item_id, text, links) for the newest record of each domain that is not stale."""
        return [(r["id"], r["text"], []) for r in self.rich(max_age_days)]

    def rich(self, max_age_days=3):
        """The same records as dicts with their domain and 0..1 magnitude."""
        newest = {}
        for record in self._records():
            if record.get("domain") not in newest or record["on"] >= newest[record["domain"]]["on"]:
                newest[record["domain"]] = record
        cutoff = (self.today() - timedelta(days=max_age_days)).isoformat()
        return [r for r in newest.values() if r["on"] >= cutoff]
