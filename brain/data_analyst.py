"""Nimit as a data analyst: relationships across ~190 countries that nobody read out.

Owner, 2026-12-15: "truly futuristic, not a news presenter". A presenter retells;
an analyst computes. This module downloads the latest value of a few World Bank
indicators for every country, computes rank correlations between each pair and
the countries that break the pattern, and hands those numbers to Nimit to retell.

Everything numeric is computed here (Spearman rank correlation, a rank-based
residual to find outliers). Correlation is not causation, so every finding says
so, and says how many countries it covers and from which years.

Source: World Bank Indicators API, one request per indicator using mrnev=1 (the
most recent non-empty value per country); aggregates such as "World" or "Euro
area" are removed using the country list's own region field.
"""

import json
import statistics
from datetime import date, datetime, timedelta, timezone

CATEGORY = "data_analysis"
INDICATORS = {
    "IT.NET.USER.ZS": ("การใช้อินเทอร์เน็ต (% ของประชากร)", "internet use"),
    "SP.DYN.LE00.IN": ("อายุคาดเฉลี่ยเมื่อแรกเกิด (ปี)", "life expectancy"),
    "NY.GDP.PCAP.PP.CD": ("ผลิตภัณฑ์มวลรวมต่อคน ปรับตามกำลังซื้อ (ดอลลาร์)", "GDP per person"),
    "EN.GHG.CO2.PC.CE.AR5": ("การปล่อย CO2 ต่อคน (ตัน)", "CO2 per person"),
    "SP.DYN.TFRT.IN": ("อัตราเจริญพันธุ์ (บุตรต่อผู้หญิง)", "births per woman"),
    "SP.URB.TOTL.IN.ZS": ("สัดส่วนคนอยู่เมือง (%)", "urban share"),
    "EG.FEC.RNEW.ZS": ("สัดส่วนพลังงานหมุนเวียน (%)", "renewable energy share"),
    "SH.DYN.MORT": ("อัตราตายของเด็กอายุต่ำกว่า 5 ปี (ต่อ 1,000 คนเกิด)", "child mortality"),
}
COUNTRIES = "https://api.worldbank.org/v2/country?format=json&per_page=400"
SERIES = "https://api.worldbank.org/v2/country/all/indicator/{code}?format=json&per_page=400&mrnev=1"
MIN_COUNTRIES = 60
MAX_AGE_YEARS = 6
STRONG = 0.6
PAGE = "https://data.worldbank.org/indicator/{code}"


def _get(url):
    import requests
    last = None
    for _ in range(3):
        try:
            response = requests.get(url, timeout=45, headers={"User-Agent": "AION/1.0"})
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            last = exc
    raise last


def ranks(values):
    """Average ranks (1 = smallest), ties share the mean rank."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    out, i = [0.0] * len(values), 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return out


def spearman(xs, ys):
    rx, ry = ranks(xs), ranks(ys)
    if len(set(rx)) < 2 or len(set(ry)) < 2:
        return None
    return statistics.correlation(rx, ry)


class DataAnalyst:
    def __init__(self, memory, fetch=None, today=None):
        self.memory = memory
        self.fetch = fetch or _get
        self._today = today
        self.surprise = {}   # finding id -> 0..1: how far the biggest rule-breaker sits from what the relationship predicts

    def today(self):
        return self._today or datetime.now(timezone.utc).date()

    # -- download -----------------------------------------------------------------
    def refresh(self, max_age_days=25):
        have = {r["indicator"]: r for r in self._snapshots()}
        downloaded, failed = 0, []
        try:
            countries = {}
            for c in self.fetch(COUNTRIES)[1]:
                if c.get("region", {}).get("value") != "Aggregates":
                    # series rows carry the 2-letter code in country.id, the list carries both
                    countries[c["id"]] = countries[c.get("iso2Code") or c["id"]] = c["name"]
        except Exception as exc:
            return {"stage": "all-failed", "downloaded": 0, "failed": [f"countries: {type(exc).__name__}"]}
        for code in INDICATORS:
            snap = have.get(code)
            if snap and (self.today() - date.fromisoformat(snap["fetched_on"])).days <= max_age_days:
                continue
            try:
                rows = self.fetch(SERIES.format(code=code))[1]
            except Exception as exc:
                failed.append(f"{code}: {type(exc).__name__}")
                continue
            values = {}
            for row in rows or []:
                iso, value = row.get("countryiso3code"), row.get("value")
                try:
                    year = int(row.get("date"))
                except (TypeError, ValueError):
                    continue
                if row.get("country", {}).get("id") in countries and isinstance(value, (int, float)) and year >= self.today().year - MAX_AGE_YEARS:
                    values[iso] = {"name": countries[row["country"]["id"]], "year": year, "value": float(value)}
            if len(values) >= MIN_COUNTRIES:
                self.memory.remember(category=CATEGORY, memory_type="observation", source="world-bank", importance=2,
                                     content=json.dumps({"indicator": code, "fetched_on": self.today().isoformat(), "values": values},
                                                        ensure_ascii=False), tags=["analysis", code])
                downloaded += 1
            else:
                failed.append(f"{code}: only {len(values)} countries")
        return {"stage": "refreshed" if downloaded or not failed else "all-failed", "downloaded": downloaded, "failed": failed}

    def _snapshots(self):
        latest = {}
        for entry in self.memory.all(CATEGORY):
            try:
                record = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(record, dict) and record.get("indicator") and record.get("values"):
                if record["indicator"] not in latest or record["fetched_on"] >= latest[record["indicator"]]["fetched_on"]:
                    latest[record["indicator"]] = record
        return list(latest.values())

    # -- compute --------------------------------------------------------------------
    def findings(self):
        """Strongest cross-country relationships first: [(item_id, text, links)]. Numbers are computed here."""
        return [(i, t, l) for i, t, l, _ in self.ranked()]

    def ranked(self):
        """Same findings with their strength (absolute rank correlation): [(item_id, text, links, strength)]."""
        snaps = {s["indicator"]: s["values"] for s in self._snapshots()}
        codes = sorted(snaps)
        pairs = []
        for i, a in enumerate(codes):
            for b in codes[i + 1:]:
                shared = sorted(set(snaps[a]) & set(snaps[b]))
                if len(shared) < MIN_COUNTRIES:
                    continue
                xs, ys = [snaps[a][k]["value"] for k in shared], [snaps[b][k]["value"] for k in shared]
                rho = spearman(xs, ys)
                if rho is not None and abs(rho) >= STRONG:
                    pairs.append((abs(rho), rho, a, b, shared, xs, ys))
        pairs.sort(key=lambda p: -p[0])
        out = []
        for _, rho, a, b, shared, xs, ys in pairs:
            rx, ry = ranks(xs), ranks(ys)
            n = len(shared)
            # outliers: where the country's rank on one measure differs most from what the other rank predicts
            gaps = sorted(((ry[i] - (rx[i] if rho > 0 else n + 1 - rx[i])) / n, shared[i]) for i in range(n))
            low, high = gaps[0], gaps[-1]
            name = lambda iso: snaps[a][iso]["name"]
            la, lb = INDICATORS[a][0], INDICATORS[b][0]
            direction = "สูงตามกัน" if rho > 0 else "สวนทางกัน (ฝั่งหนึ่งสูง อีกฝั่งมักต่ำ)"
            text = (f"งานวิเคราะห์ข้อมูลของนิมิตจากธนาคารโลก {n} ประเทศ (ค่าล่าสุดของแต่ละประเทศ ปีอาจต่างกัน ไม่เกิน {MAX_AGE_YEARS} ปี): "
                    f"“{la}” กับ “{lb}” {direction} สหสัมพันธ์อันดับ (Spearman) = {rho:+.2f} "
                    f"ประเทศที่ฉีกกฎมากที่สุด: {name(low[1])} ({lb} อยู่อันดับต่ำกว่าที่ {la} บอกไว้ {abs(low[0]) * 100:.0f}% ของตาราง) "
                    f"และ {name(high[1])} ({lb} อยู่อันดับสูงกว่าที่ {la} บอกไว้ {high[0] * 100:.0f}% ของตาราง) "
                    "ตัวเลขทั้งหมดคำนวณโดยโค้ด ความสัมพันธ์ไม่ได้แปลว่าอันหนึ่งเป็นสาเหตุของอีกอัน")
            self.surprise[f"analysis-{a}-{b}"] = min(1.0, max(abs(low[0]), abs(high[0])) * 1.5)
            out.append((f"analysis-{a}-{b}", text, [PAGE.format(code=a), PAGE.format(code=b)], abs(rho)))
        return out
