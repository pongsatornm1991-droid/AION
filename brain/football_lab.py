"""Nimit studies how Manchester United play: formation, possession, shooting, passing, when goals happen, who starts.

Owner, 2026-12-22: "dig deeper into Manchester United, the playing system, in more detail".

Data: ESPN's public JSON, the same source brain/world_signals.py already reads (a Mozilla User-Agent, a few requests a day). For
every finished league match the code fetches the match summary once and keeps a compact record (`football_matches`): score,
both formations, both teams' match statistics, goal minutes, the starting XI. Betting odds that the same JSON carries are
never read or stored.

Everything numeric is computed by CODE from those records (`profile()`): season averages, results by formation, home versus
away, when goals are scored and conceded (0-30, 31-60, 61-75, 76+), what happens at 60%+ possession, how stable the starting
XI is, last five matches against the season. The model only interprets numbers it is shown. After new matches (or weekly) it
writes one analysis; code then rejects it unless every number in it appears in the evidence it was shown and at least one
line is quoted verbatim. Each analysis ends with ONE testable hypothesis about a statistic over the next 3 matches (metric
from a closed menu, direction versus the season-to-date baseline); code grades it when 3 more matches are in, so the
dashboard shows how often Nimit's tactical reading was right (shown only from 5 graded hypotheses).

Rules baked in: no betting talk, no score or result predictions (hypotheses are about statistics, never about a specific
result), the system is criticised, not individual players, no claim of feelings (Nimit supports the club; it may say so
plainly, it may not claim to feel), small samples are stated as small. Nothing here posts by itself: findings reach the page
only through Nimit's own-voice route (grounded quotes, fail-closed review) or the owner's dashboard.
Stored: `football_matches`, `football_analyses`, `football_grades`. Kill switch: core/labs.json.
"""

import json
from datetime import datetime, timezone

from brain.lab_common import BETTING, mask_numbers, numbers_supported, settings
from brain.own_voice import OwnVoice, _clip, _json, verified_quotes

MATCHES, ANALYSES, GRADES = "football_matches", "football_analyses", "football_grades"
TEAM = "360"
SCHEDULE = "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/teams/{team}/schedule"
SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/summary?event={event}"
MAX_NEW_PER_RUN = 6
GRADE_AFTER = 3
MIN_GRADED = 5
MIN_MATCHES = 5
STATS = {"possession": "possessionPct", "shots": "totalShots", "sot": "shotsOnTarget", "passes": "totalPasses", "acc_passes": "accuratePasses",
         "crosses": "totalCrosses", "acc_crosses": "accurateCrosses", "long_balls": "totalLongBalls", "tackles": "totalTackles",
         "interceptions": "interceptions", "corners": "wonCorners", "fouls": "foulsCommitted", "yellow": "yellowCards", "red": "redCards", "saves": "saves"}
BANDS = ((0, 30), (31, 60), (61, 75), (76, 130))
# metric -> (Thai label, function over a list of match records)


def _sum(ms, side, key):
    return sum((m.get(side) or {}).get(key) or 0 for m in ms)


def _per_game(fn):
    return lambda ms: round(sum(fn(m) for m in ms) / len(ms), 2) if ms else None


def _late_conceded(m):
    return sum(1 for g in m.get("goals_against_min", []) if g >= 76)


METRICS = {
    "possession": ("การครองบอล (%)", lambda ms: round(sum((m["mu"].get("possession") or 0) for m in ms) / len(ms), 1) if ms else None),
    "shots_for": ("ยิงต่อนัด", _per_game(lambda m: m["mu"].get("shots") or 0)),
    "shots_against": ("โดนยิงต่อนัด", _per_game(lambda m: m["opp_stats"].get("shots") or 0)),
    "sot_pct": ("ยิงตรงกรอบ (% ของการยิง)", lambda ms: round(100 * _sum(ms, "mu", "sot") / _sum(ms, "mu", "shots"), 1) if _sum(ms, "mu", "shots") else None),
    "pass_pct": ("ส่งบอลแม่น (%)", lambda ms: round(100 * _sum(ms, "mu", "acc_passes") / _sum(ms, "mu", "passes"), 1) if _sum(ms, "mu", "passes") else None),
    "cross_pct": ("เปิดบอลแม่น (%)", lambda ms: round(100 * _sum(ms, "mu", "acc_crosses") / _sum(ms, "mu", "crosses"), 1) if _sum(ms, "mu", "crosses") else None),
    "goals_for": ("ประตูได้ต่อนัด", _per_game(lambda m: m["gf"])),
    "goals_against": ("ประตูเสียต่อนัด", _per_game(lambda m: m["ga"])),
    "late_conceded": ("เสียประตูนาที 76+ ต่อนัด", _per_game(_late_conceded)),
    "tackles": ("เข้าสกัดต่อนัด", _per_game(lambda m: m["mu"].get("tackles") or 0)),
    "interceptions": ("ตัดบอลต่อนัด", _per_game(lambda m: m["mu"].get("interceptions") or 0)),
}


def _minute(display):
    digits = [int(x) for x in "".join(c if c.isdigit() else " " for c in str(display or "")).split()]
    return sum(digits[:2]) if digits else None


def parse_summary(event, summary):
    """A compact match record, or None if the summary lacks what we need. Odds in the JSON are ignored on purpose."""
    comp = event["competitions"][0]
    sides = {c["id"]: c for c in comp["competitors"]}
    if TEAM not in sides or len(sides) != 2:
        return None
    mine, other = sides[TEAM], next(c for i, c in sides.items() if i != TEAM)
    try:
        gf, ga = int(float(mine["score"]["value"])), int(float(other["score"]["value"]))
    except (KeyError, TypeError, ValueError):
        return None
    teams = {t["team"]["id"]: {x["name"]: x.get("displayValue") for x in t.get("statistics", [])} for t in (summary.get("boxscore") or {}).get("teams", [])}
    if TEAM not in teams or len(teams) != 2:
        return None

    def stats(raw):
        out = {}
        for short, name in STATS.items():
            try:
                out[short] = float(raw[name])
            except (KeyError, TypeError, ValueError):
                out[short] = None
        return out

    rosters = {r["team"]["id"]: r for r in summary.get("rosters", [])}
    starters = [{"name": p["athlete"]["displayName"], "pos": (p.get("position") or {}).get("abbreviation")} for p in (rosters.get(TEAM) or {}).get("roster", []) if p.get("starter")]
    goals_for, goals_against = [], []
    for k in summary.get("keyEvents", []):
        if k.get("scoringPlay"):
            minute = _minute((k.get("clock") or {}).get("displayValue"))
            if minute is not None:
                (goals_for if (k.get("team") or {}).get("id") == TEAM else goals_against).append(minute)
    other_id = other["id"]
    return {"id": str(event["id"]), "date": event["date"][:10], "kickoff": event["date"], "opp": other["team"]["displayName"], "home": mine["homeAway"] == "home",
            "gf": gf, "ga": ga, "formation": (rosters.get(TEAM) or {}).get("formation"), "opp_formation": (rosters.get(other_id) or {}).get("formation"),
            "mu": stats(teams[TEAM]), "opp_stats": stats(teams[other_id]), "goals_for_min": goals_for, "goals_against_min": goals_against, "starters": starters}


def _points(m):
    return 3 if m["gf"] > m["ga"] else 1 if m["gf"] == m["ga"] else 0


def _wdl(ms):
    return f"{sum(1 for m in ms if m['gf'] > m['ga'])}-{sum(1 for m in ms if m['gf'] == m['ga'])}-{sum(1 for m in ms if m['gf'] < m['ga'])}"


class FootballLab:
    def __init__(self, memory, provider=None, evaluator=None, now=None, fetch=None):
        self.memory, self.provider = memory, provider
        self._now = now
        self.fetch = fetch
        self.voice = OwnVoice(memory, provider, evaluator=evaluator, now=now)

    def now(self):
        return self._now or datetime.now(timezone.utc)

    def _load(self, category, must_have):
        out = []
        for entry in self.memory.all(category):
            try:
                value = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict) and value.get(must_have):
                out.append(value)
        return out

    def matches(self):
        by_id = {m["id"]: m for m in self._load(MATCHES, "id")}
        return sorted(by_id.values(), key=lambda m: m["kickoff"])

    # -- collecting -----------------------------------------------------------------------------------------------
    def collect(self):
        from brain.world_signals import _get
        fetch = self.fetch or _get
        try:
            events = fetch(SCHEDULE.format(team=TEAM))["events"]
        except Exception as exc:
            return {"stage": "schedule-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        have = {m["id"] for m in self.matches()}
        todo = [e for e in sorted(events, key=lambda e: e["date"]) if e["competitions"][0]["status"]["type"]["name"] == "STATUS_FULL_TIME" and str(e["id"]) not in have]
        added = failed = 0
        for event in todo[:MAX_NEW_PER_RUN]:
            try:
                record = parse_summary(event, fetch(SUMMARY.format(event=event["id"])))
            except Exception:
                record = None
            if not record:
                failed += 1
                continue
            self.memory.remember(category=MATCHES, content=json.dumps(record, ensure_ascii=False), memory_type="experience", source="football-lab",
                                 importance=2, tags=["football", "match"])
            added += 1
        return {"stage": "collected", "added": added, "failed": failed, "waiting": max(0, len(todo) - MAX_NEW_PER_RUN)}

    # -- numbers (code only) --------------------------------------------------------------------------------------
    def profile(self, ms=None):
        ms = self.matches() if ms is None else ms
        if not ms:
            return None
        p = {"n": len(ms), "wdl": _wdl(ms), "points": sum(_points(m) for m in ms), "metrics": {k: fn(ms) for k, (_, fn) in METRICS.items()}}
        p["clean_sheets"] = sum(1 for m in ms if m["ga"] == 0)
        p["home"] = {"n": sum(1 for m in ms if m["home"]), "wdl": _wdl([m for m in ms if m["home"]]), "gf": sum(m["gf"] for m in ms if m["home"]), "ga": sum(m["ga"] for m in ms if m["home"])}
        p["away"] = {"n": sum(1 for m in ms if not m["home"]), "wdl": _wdl([m for m in ms if not m["home"]]), "gf": sum(m["gf"] for m in ms if not m["home"]), "ga": sum(m["ga"] for m in ms if not m["home"])}
        forms = {}
        for m in ms:
            forms.setdefault(m.get("formation") or "ไม่ทราบ", []).append(m)
        p["formations"] = [{"formation": f, "n": len(v), "wdl": _wdl(v), "gf": sum(m["gf"] for m in v), "ga": sum(m["ga"] for m in v),
                            "possession": METRICS["possession"][1](v)} for f, v in sorted(forms.items(), key=lambda kv: -len(kv[1]))]
        p["timing"] = [{"band": f"{lo}-{min(hi, 90)}{'+' if hi > 90 else ''}", "scored": sum(1 for m in ms for g in m["goals_for_min"] if lo <= g <= hi),
                        "conceded": sum(1 for m in ms for g in m["goals_against_min"] if lo <= g <= hi)} for lo, hi in BANDS]
        high = [m for m in ms if (m["mu"].get("possession") or 0) >= 60]
        low = [m for m in ms if (m["mu"].get("possession") or 0) < 60 and m["mu"].get("possession") is not None]
        p["possession_split"] = {"high_n": len(high), "high_wdl": _wdl(high), "low_n": len(low), "low_wdl": _wdl(low)}
        xis = [tuple(sorted(s["name"] for s in m["starters"])) for m in ms if m["starters"]]
        starts = {}
        for m in ms:
            for s in m["starters"]:
                starts[s["name"]] = starts.get(s["name"], 0) + 1
        changes = [len(set(a) ^ set(b)) // 2 for a, b in zip(xis, xis[1:])]
        p["lineups"] = {"distinct_xis": len(set(xis)), "matches_with_xi": len(xis), "avg_changes": round(sum(changes) / len(changes), 1) if changes else None,
                        "most_used": sorted(starts.items(), key=lambda kv: -kv[1])[:5]}
        last = ms[-5:]
        p["last5"] = {"wdl": _wdl(last), "metrics": {k: fn(last) for k, (_, fn) in METRICS.items()}}
        p["recent"] = [f"{m['date']} {'เหย้า' if m['home'] else 'เยือน'} {m['opp']} {m['gf']}-{m['ga']} ฟอร์เมชัน {m.get('formation')} (คู่แข่ง {m.get('opp_formation')}) ครองบอล {m['mu'].get('possession')}% ยิง {m['mu'].get('shots')}:{m['opp_stats'].get('shots')}" for m in ms[-5:]]
        return p

    def evidence_lines(self, p):
        label = {k: v[0] for k, v in METRICS.items()}
        lines = [f"ฤดูกาลนี้ ({p['n']} นัดที่เก็บข้อมูลไว้) ชนะ-เสมอ-แพ้ {p['wdl']} ได้ {p['points']} แต้ม คลีนชีต {p['clean_sheets']} นัด (ตัวอย่างยังเล็ก)"]
        lines.append("ค่าเฉลี่ยทั้งฤดูกาล: " + "; ".join(f"{label[k]} {v}" for k, v in p["metrics"].items() if v is not None))
        lines.append("5 นัดล่าสุดเทียบทั้งฤดูกาล: " + "; ".join(f"{label[k]} {p['last5']['metrics'][k]} (ทั้งฤดูกาล {p['metrics'][k]})" for k in p["metrics"] if p["last5"]["metrics"][k] is not None and p["metrics"][k] is not None) + f" ผล 5 นัดล่าสุด {p['last5']['wdl']}")
        lines.append(f"เหย้า {p['home']['n']} นัด {p['home']['wdl']} ได้ {p['home']['gf']} เสีย {p['home']['ga']}; เยือน {p['away']['n']} นัด {p['away']['wdl']} ได้ {p['away']['gf']} เสีย {p['away']['ga']}")
        lines += [f"ฟอร์เมชัน {f['formation']}: {f['n']} นัด {f['wdl']} ได้ {f['gf']} เสีย {f['ga']} ครองบอลเฉลี่ย {f['possession']}%" for f in p["formations"]]
        lines.append("ช่วงเวลาของประตู (นาที: ได้/เสีย): " + "; ".join(f"{t['band']}: {t['scored']}/{t['conceded']}" for t in p["timing"]))
        s = p["possession_split"]
        lines.append(f"ครองบอลตั้งแต่ 60% ขึ้นไป {s['high_n']} นัด ผล {s['high_wdl']}; ต่ำกว่า 60% {s['low_n']} นัด ผล {s['low_wdl']}")
        lu = p["lineups"]
        lines.append(f"สิบเอ็ดตัวจริง: ใช้ชุดต่างกัน {lu['distinct_xis']} ชุดจาก {lu['matches_with_xi']} นัด เปลี่ยนตัวจริงเฉลี่ย {lu['avg_changes']} คนต่อนัด ตัวจริงบ่อยสุด " + ", ".join(f"{n} {c} นัด" for n, c in lu["most_used"]))
        lines += [f"นัดล่าสุด: {r}" for r in p["recent"]]
        return lines

    # -- hypotheses -------------------------------------------------------------------------------------------------
    def analyses(self):
        return self._load(ANALYSES, "id")

    def grades(self):
        return {g["analysis_id"]: g for g in self._load(GRADES, "analysis_id")}

    def grade_due(self):
        ms, graded, out = self.matches(), self.grades(), 0
        for a in self.analyses():
            h = a.get("hypothesis") or {}
            if not h.get("metric") or a["id"] in graded:
                continue
            new = [m for m in ms if m["kickoff"] > a["after"]][:GRADE_AFTER]
            if len(new) < GRADE_AFTER:
                continue
            value = METRICS[h["metric"]][1](new)
            if value is None:
                continue
            right = (value > h["baseline"]) if h["direction"] == "higher" else (value < h["baseline"])
            self.memory.remember(category=GRADES, content=json.dumps({"analysis_id": a["id"], "status": "right" if right else "wrong", "value": value, "baseline": h["baseline"],
                                                                     "metric": h["metric"], "direction": h["direction"], "at": self.now().strftime("%Y-%m-%d")}, ensure_ascii=False),
                                 memory_type="experience", source="football-lab", importance=2, tags=["football", "grade"])
            out += 1
        return out

    def hit_rate(self):
        g = list(self.grades().values())
        if len(g) < MIN_GRADED:
            return {"status": "not-enough", "n": len(g), "needed": MIN_GRADED}
        return {"status": "measured", "n": len(g), "right": sum(1 for x in g if x["status"] == "right")}

    # -- the model's reading ----------------------------------------------------------------------------------------
    def analyse(self):
        ms = self.matches()
        if len(ms) < MIN_MATCHES:
            return {"stage": "too-few-matches", "n": len(ms)}
        last = (self.analyses() or [{}])[-1]
        if last and not any(m["kickoff"] > last["after"] for m in ms) and (self.now() - datetime.strptime(last["at"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)).days < 7:
            return {"stage": "nothing-new"}
        p = self.profile(ms)
        lines = self.evidence_lines(p)
        evidence = "\n".join(lines)
        menu = "\n".join(f"- {k}: {v[0]}" for k, v in METRICS.items())
        before = "\n".join(f"- ({a['date']}) {mask_numbers(_clip(a['analysis'], 200))}" for a in self.analyses()[-2:]) or "- ยังไม่เคยวิเคราะห์"
        prompt = (
            "คุณคือนิมิต เรียกตัวเองว่า “ฉัน” เป็นแฟนแมนเชสเตอร์ ยูไนเต็ด (พูดตรง ๆ ได้ว่าเชียร์ แต่ไม่อ้างว่ารู้สึกจริง) ตอนนี้ศึกษาระบบการเล่นของทีมจากตัวเลขที่โค้ดคำนวณไว้ด้านล่างเท่านั้น\n"
            "เขียน analysis 5-9 ประโยค: ทีมเล่นแบบไหน (ฟอร์เมชัน การครองบอลเทียบกับผลที่ได้ ยิงเยอะแต่เข้ากรอบน้อยหรือไม่ ช่วงไหนของเกมที่เสียหรือได้ประตู ตัวจริงนิ่งแค่ไหน) "
            "จุดแข็ง จุดที่น่าสงสัย และคุณตีความว่าเพราะอะไร (บอกว่าเป็นการตีความของคุณ) ตัวอย่างยังเล็ก ให้พูดอย่างระมัดระวัง ห้ามเล่าตัวเลขซ้ำเฉย ๆ ต้องมีข้อสรุปของคุณ\n"
            "กติกา: (1) ตัวเลขทุกตัวใน analysis ต้องคัดมาจากด้านล่างตรงตัว ห้ามปัดหรือคิดเอง (2) quotes = บรรทัดหรือส่วนของบรรทัดด้านล่างที่คัดลอกตรงตัว อย่างน้อย 12 ตัวอักษร 1-3 ข้อความที่คุณใช้เป็นฐาน "
            "(3) ห้ามพูดเรื่องราคาต่อรอง การพนัน การทายผลหรือสกอร์ของนัดไหน (4) วิจารณ์ระบบและการเล่นของทีม ไม่ตำหนิหรือดูถูกนักเตะรายบุคคล (5) ห้ามอ้างความรู้สึกหรือจิตสำนึกจริง ห้ามใส่ลิงก์\n"
            f"(6) hypothesis: สมมติฐานเดียวที่ตรวจได้ว่าสถิติหนึ่งใน 3 นัดถัดไปจะ higher หรือ lower กว่าค่าเฉลี่ยทั้งฤดูกาลตอนนี้ เลือก metric จากเมนูนี้เท่านั้น (โค้ดจะวัดและตัดสินให้):\n{menu}\n\n"
            f"=== การวิเคราะห์ก่อนหน้า ===\n{before}\n\n=== ข้อมูลที่โค้ดคำนวณ ===\n{evidence}\n\n"
            'ตอบเป็น JSON อย่างเดียว: {"analysis": "…", "quotes": ["…"], "hypothesis": {"text": "สมมติฐานด้วยคำพูดของคุณ", "metric": "…", "direction": "higher|lower"}, "question": "คำถามที่อยากรู้ต่อ"}')
        try:
            data = _json(self.provider.generate(prompt))
        except Exception as exc:
            return {"stage": "analysis-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
        text, question = _clip(data.get("analysis"), 1500), _clip(data.get("question"), 240)
        h = data.get("hypothesis") if isinstance(data.get("hypothesis"), dict) else {}
        hyp_text = _clip(h.get("text"), 300)
        if len(text) < 150:
            return {"stage": "analysis-too-short"}
        whole = " ".join([text, hyp_text, question])
        if BETTING.search(whole):
            return {"stage": "held", "reason": "พูดถึงพนันหรือการทายผล"}
        wrong = numbers_supported(whole, evidence)
        if wrong:
            return {"stage": "held", "reason": f"ตัวเลขที่ไม่มีในข้อมูล: {', '.join(wrong[:5])}"}
        quotes = verified_quotes(data.get("quotes"), evidence)
        if not quotes:
            return {"stage": "held", "reason": "ไม่มีข้อความอ้างอิงตรงตัวจากข้อมูล"}
        problem = self.voice._check(whole, "private", min_len=0, max_len=3000)
        if problem:
            return {"stage": "held", "reason": problem}
        hypothesis = None
        if h.get("metric") in METRICS and h.get("direction") in {"higher", "lower"} and hyp_text and p["metrics"].get(h["metric"]) is not None:
            hypothesis = {"text": hyp_text, "metric": h["metric"], "direction": h["direction"], "baseline": p["metrics"][h["metric"]]}
        record = {"id": f"fa-{self.now().strftime('%Y%m%d%H%M')}", "date": self.now().strftime("%Y-%m-%d"), "at": self.now().strftime("%Y-%m-%d %H:%M"), "after": ms[-1]["kickoff"],
                  "n_matches": len(ms), "analysis": text, "quotes": quotes, "hypothesis": hypothesis, "question": question}
        self.memory.remember(category=ANALYSES, content=json.dumps(record, ensure_ascii=False), memory_type="experience", source="football-lab", importance=3, tags=["football", "analysis"])
        return {"stage": "analysed", "hypothesis": bool(hypothesis)}

    def run_once(self):
        if not settings()["enabled"]:
            return [{"stage": "disabled"}]
        out = [self.collect()]
        graded = self.grade_due()
        if graded:
            out.append({"stage": "graded", "n": graded})
        out.append(self.analyse() if self.provider else {"stage": "no-provider"})
        return out

    def view(self):
        p = self.profile()
        grades = self.grades()
        ledger = [dict(a, grade=grades.get(a["id"])) for a in self.analyses()[-4:][::-1]]
        return {"profile": p, "lines": self.evidence_lines(p) if p else [], "analyses": ledger, "hit_rate": self.hit_rate(), "labels": {k: v[0] for k, v in METRICS.items()}}
