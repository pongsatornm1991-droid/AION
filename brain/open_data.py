"""Nimit reads public statistics and computes its own comparisons.

Owner, 2026-12-15: build toward thinking a human reader cannot. A reader of the
news seldom opens the World Bank tables; a program can do it every week for
dozens of countries and never mis-copy a number. Everything numeric here is
computed by this code from the downloaded series -- the language model is only
asked to retell a finding, never to produce a figure.

Source: the World Bank Indicators API (public, no key). The series are stored
as snapshots in memory (category `open_data`), then turned into findings:

    "Thailand: 90.9% of people use the internet (2024), world 68.3%.
     Ten years earlier 39.3% -> +51.6 points. Rank 2 of 10 countries compared."

Honest limits: the latest year is often missing for some countries (the code
uses each country's latest non-empty year within five years and says which),
and country comparisons are only among the countries listed here.
"""

import json
from datetime import date, datetime, timezone

CATEGORY = "open_data"
API = "https://api.worldbank.org/v2/country/{countries}/indicator/{code}?format=json&per_page=800&date={start}:{end}"
PAGE = "https://data.worldbank.org/indicator/{code}?locations={iso2}"

COUNTRIES = {  # iso3 -> (Thai name, iso2 for the source link)
    "THA": ("ไทย", "TH"), "JPN": ("ญี่ปุ่น", "JP"), "VNM": ("เวียดนาม", "VN"), "IDN": ("อินโดนีเซีย", "ID"),
    "IND": ("อินเดีย", "IN"), "CHN": ("จีน", "CN"), "USA": ("สหรัฐอเมริกา", "US"), "DEU": ("เยอรมนี", "DE"),
    "BRA": ("บราซิล", "BR"), "NGA": ("ไนจีเรีย", "NG"),
}
WORLD = "WLD"

INDICATORS = (  # code -> Thai label, unit, whether higher is "more"
    {"code": "IT.NET.USER.ZS", "label": "สัดส่วนประชากรที่ใช้อินเทอร์เน็ต", "unit": "%", "digits": 1},
    {"code": "SP.DYN.LE00.IN", "label": "อายุคาดเฉลี่ยเมื่อแรกเกิด", "unit": "ปี", "digits": 1},
    {"code": "EG.ELC.ACCS.ZS", "label": "สัดส่วนประชากรที่เข้าถึงไฟฟ้า", "unit": "%", "digits": 1},
    {"code": "SE.ADT.LITR.ZS", "label": "อัตรารู้หนังสือของผู้ใหญ่", "unit": "%", "digits": 1},
    {"code": "EN.GHG.CO2.PC.CE.AR5", "label": "การปล่อยคาร์บอนไดออกไซด์ต่อคน", "unit": "ตันCO2", "digits": 2},
    {"code": "NY.GDP.PCAP.PP.CD", "label": "ผลิตภัณฑ์มวลรวมต่อคน (ปรับตามกำลังซื้อ)", "unit": "ดอลลาร์สหรัฐ", "digits": 0},
)

LOOKBACK_YEARS = 10
STALE_YEARS = 5


def _fetch(url):
    import requests
    last = None
    for _ in range(3):  # the API is slow at times; a timeout is retried before the indicator is given up for this run
        try:
            response = requests.get(url, timeout=45, headers={"User-Agent": "AION/1.0"})
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            last = exc
    raise last


def parse_series(payload):
    """{iso3: {year: value}} from a World Bank API reply; rows without a number are dropped."""
    if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[1], list):
        raise ValueError("unexpected World Bank reply")
    series = {}
    for row in payload[1]:
        try:
            iso, year, value = row["countryiso3code"], int(row["date"]), row["value"]
        except (KeyError, TypeError, ValueError):
            continue
        if iso and isinstance(value, (int, float)):
            series.setdefault(iso, {})[year] = float(value)
    return series


class OpenData:
    def __init__(self, memory, fetch=None, today=None):
        self.memory = memory
        self.fetch = fetch or _fetch
        self._today = today

    def today(self):
        return self._today or datetime.now(timezone.utc).date()

    # -- download --------------------------------------------------------------
    def refresh(self, max_age_days=6):
        """Download any indicator whose snapshot is older than max_age_days. Never raises for one failure."""
        fresh, failed = 0, []
        have = {s["indicator"]: s for s in self._snapshots().values()}
        for ind in INDICATORS:
            snap = have.get(ind["code"])
            if snap and (self.today() - date.fromisoformat(snap["fetched_on"])).days <= max_age_days:
                continue
            url = API.format(countries=";".join(list(COUNTRIES) + [WORLD]), code=ind["code"],
                            start=self.today().year - LOOKBACK_YEARS - 6, end=self.today().year)
            try:
                series = parse_series(self.fetch(url))
            except Exception as exc:
                failed.append({"indicator": ind["code"], "error": f"{type(exc).__name__}: {str(exc)[:100]}"})
                continue
            self.memory.remember(
                category=CATEGORY, memory_type="observation", source="world-bank", importance=2,
                content=json.dumps({"indicator": ind["code"], "fetched_on": self.today().isoformat(), "series": series}),
                tags=["open-data", ind["code"]])
            fresh += 1
        return {"stage": "refreshed" if fresh or not failed else "all-failed", "downloaded": fresh, "failed": failed}

    def _snapshots(self):
        latest = {}
        for entry in self.memory.all(CATEGORY):
            try:
                record = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if record.get("indicator") and record.get("series"):
                if record["indicator"] not in latest or record["fetched_on"] >= latest[record["indicator"]]["fetched_on"]:
                    latest[record["indicator"]] = record
        return latest

    # -- compute -----------------------------------------------------------------
    @staticmethod
    def latest(series, iso, today_year):
        """(year, value) of the latest value within STALE_YEARS, or None."""
        years = sorted((y for y in (series.get(iso) or {}) if y >= today_year - STALE_YEARS), reverse=True)
        return (years[0], series[iso][years[0]]) if years else None

    def findings(self, focus=("THA",)):
        """Computed comparisons: [(item_id, text, [links])]. Numbers come from the stored series only."""
        out = []
        year_now = self.today().year
        for ind in INDICATORS:
            snap = self._snapshots().get(ind["code"])
            if not snap:
                continue
            series = {iso: {int(y): v for y, v in years.items()} for iso, years in snap["series"].items()}
            latests = {iso: self.latest(series, iso, year_now) for iso in COUNTRIES}
            for iso in focus + tuple(i for i in COUNTRIES if i not in focus):
                here = latests.get(iso)
                world = self.latest(series, WORLD, year_now)
                if not here or not world:
                    continue
                year, value = here
                past_year = year - LOOKBACK_YEARS
                past = (series.get(iso) or {}).get(past_year)
                comparable = [(i, v[1]) for i, v in latests.items() if v]
                if len(comparable) < 5:
                    continue
                ranked = sorted(comparable, key=lambda p: -p[1])
                rank = [i for i, _ in ranked].index(iso) + 1
                d = ind["digits"]
                fmt = lambda x: f"{x:,.{d}f}"
                name = COUNTRIES[iso][0]
                unit = ind["unit"]
                delta_unit = "จุดเปอร์เซ็นต์" if unit == "%" else unit
                text = (f"ข้อมูลธนาคารโลก: {ind['label']}ของ{name}อยู่ที่ {fmt(value)}{unit if unit == '%' else ' ' + unit} (ข้อมูลปี {year}) "
                        f"ค่าเฉลี่ยโลกปี {world[0]} คือ {fmt(world[1])}{unit if unit == '%' else ' ' + unit}")
                if past is not None:
                    text += f" เมื่อ {past_year} ของ{name}อยู่ที่ {fmt(past)} เปลี่ยนไป {value - past:+,.{d}f} {delta_unit} ใน {LOOKBACK_YEARS} ปี"
                text += (f" เทียบ {len(comparable)} ประเทศที่ระบบเลือกมาเปรียบเทียบ {name}อยู่อันดับ {rank} (อันดับ 1 คือค่าสูงสุด) "
                         "ตัวเลขทั้งหมดคำนวณโดยโค้ดจากข้อมูลที่ดาวน์โหลดมา ไม่ใช่ตัวเลขที่โมเดลเดา "
                         "และค่าของแต่ละประเทศอาจเป็นคนละปีกัน")
                out.append((f"opendata-{ind['code']}-{iso}-{year}", text,
                            [PAGE.format(code=ind["code"], iso2=COUNTRIES[iso][1]), PAGE.format(code=ind["code"], iso2="1W")]))
        return out
