"""Nimit makes forecasts from the news and is scored on them.

Owner, 2026-12-15: build a mind that thinks further than a human reader. The
measurable part of that is calibration: say how likely something is, then check
later whether it happened. A track record of stated probabilities and Brier
scores is evidence, not a claim.

How it works
  1. Each run, the persona is shown a few current headlines (violence and live
     party politics are filtered out before it ever sees them) and may forecast
     up to PER_RUN yes/no events that a later headline could settle, each with a
     probability and a deadline of 3-30 days.
  2. When a deadline passes, headlines remembered since the forecast are
     searched for evidence. The persona is asked to judge "yes", "no" or
     "unknown" from that evidence only; "unknown" is never scored, and a
     forecast with no evidence is kept open for a week, then closed as unknown.
  3. stats() reports hits, mean probability and the Brier score (0 is perfect,
     0.25 is what always answering 50% would earn).

Records are append-only ("made", then "resolved") so nothing is ever edited and
the history is the evidence. Honest limit: the judge is the same model that made
the forecast, reading headlines, so results are labelled graded-from-headlines.
"""

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone

from brain import calibration, seals
from brain.world_news import _NOT_FOR_COMMENTARY, WorldNews, keywords

CATEGORY = "predictions"
PER_RUN = 2
MAX_OPEN = 12
MIN_DAYS, MAX_DAYS = 3, 30
GRACE_DAYS = 7


def _today(now):
    return (now or datetime.now(timezone.utc)).date()


def _clamp(value, low, high, default):
    try:
        return max(low, min(high, float(value)))
    except (TypeError, ValueError):
        return default


class Predictions:
    def __init__(self, memory, provider, news=None, now=None, evaluator=None):
        self.memory = memory
        self.provider = provider
        self.news = news or WorldNews(memory)
        self._now = now
        self.evaluator = evaluator

    def today(self):
        return _today(self._now)

    # -- the append-only ledger ---------------------------------------------
    def ledger(self):
        made, resolved = {}, {}
        for entry in self.memory.all(CATEGORY):
            try:
                record = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            kind, pid = record.get("type"), record.get("id")
            if not pid:
                continue
            if kind == "made":
                made[pid] = record
            elif kind == "resolved":
                resolved[pid] = record
        return made, resolved

    def _write(self, record, importance=3):
        self.memory.remember(
            category=CATEGORY, content=json.dumps(record, ensure_ascii=False),
            memory_type="forecast", source="predictions", importance=importance,
            tags=["prediction", record["type"]],
        )

    def scored_pairs(self):
        """[(raw probability, happened 0/1)] for every judged forecast: the model's own number, before any correction."""
        made, resolved = self.ledger()
        return [(made[pid].get("raw_probability", made[pid]["probability"]), 1.0 if r["outcome"] == "yes" else 0.0)
                for pid, r in resolved.items() if r["outcome"] in {"yes", "no"} and pid in made]

    def _lesson_lines(self):
        """The newest rules Nimit drew from its own confident mistakes (brain/lessons.py), shown before it forecasts."""
        try:
            from brain.lessons import Lessons
            rules = Lessons(self.memory, None).in_view()
        except Exception:
            rules = []
        if not rules:
            return ""
        return "กฎที่คุณสรุปไว้จากคำทำนายที่เคยพลาดอย่างมั่นใจ (ใช้ตรวจตัวเองก่อนตอบ): " + " | ".join(rules) + "\n\n"

    def _habit_lines(self):
        """The one estimation habit that beat the plain prompt in Nimit's own paired tests (brain/evolution_loop.py), if any."""
        try:
            from brain.evolution_loop import Habits
            habit = Habits(self.memory, None).champion_text()
        except Exception:
            habit = ""
        return f"นิสัยการประเมินที่ผ่านการทดสอบกับคำถามที่รู้คำตอบแล้ว (ใช้ก่อนตอบ): {habit}\n\n" if habit else ""

    def open_predictions(self):
        made, resolved = self.ledger()
        return [p for pid, p in made.items() if pid not in resolved]

    # -- 1. forecast ----------------------------------------------------------
    def candidates(self, limit=10):
        found, seen = [], set()
        for cluster in self.news.clusters()[:5]:
            for source, region, title, link in cluster["headlines"][:2]:
                if link not in seen:
                    seen.add(link)
                    found.append({"source": source, "title": title, "link": link})
        for item in self.news.standalone()[:40]:
            if item["link"] not in seen:
                seen.add(item["link"])
                found.append({"source": item["source"], "title": item["title"], "link": item["link"]})
        return found[:limit]

    def propose(self):
        """Up to PER_RUN new forecasts. Returns {"stage", "made": [...]}."""
        open_now = self.open_predictions()
        room = min(PER_RUN, MAX_OPEN - len(open_now))
        if room <= 0:
            return {"stage": "enough-open", "made": []}
        items = self.candidates()
        if not items:
            return {"stage": "no-news", "made": []}
        listing = "\n".join(f"{i + 1}. [{it['source']}] {it['title']}" for i, it in enumerate(items))
        prompt = (
            "คุณคือนิมิต กำลังฝึกทำนายจากข่าวเพื่อให้ตัวเองแม่นขึ้นและตรวจคะแนนได้จริง "
            f"จากหัวข้อข่าวด้านล่าง เลือกได้ไม่เกิน {room} เรื่องที่คุณทำนายได้อย่างมีเหตุผล (ไม่มีเรื่องที่ทำนายได้ก็ตอบรายการว่าง)\n"
            f"กติกา: ทำนายเป็นเหตุการณ์ใช่/ไม่ใช่ที่ข่าวภายใน {MIN_DAYS}-{MAX_DAYS} วันตัดสินได้ ห้ามทำนายเรื่องความรุนแรง การเสียชีวิต "
            "สุขภาพของบุคคล หรือผลการเลือกตั้ง ห้ามอ้างว่ามีจิตสำนึกหรือความรู้สึก ให้ความน่าจะเป็น 0.05-0.95 "
            "ตามที่คุณเชื่อจริง ไม่ต้องพยายามให้ดูมั่นใจ\n\n"
            + self._lesson_lines() + self._habit_lines() +
            f"หัวข้อข่าว:\n{listing}\n\n"
            'ตอบเป็น JSON อย่างเดียว: {"predictions": [{"item": เลขข่าว, "claim": "ประโยคใช่/ไม่ใช่ภาษาไทย", '
            '"deadline_days": จำนวนวัน, "probability": 0.0-1.0, "why": "เหตุผลสั้น ๆ"}]}'
        )
        try:
            raw = str(self.provider.generate(prompt) or "")
            data = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
            drafts = data.get("predictions") or []
        except Exception as exc:
            return {"stage": "draft-failed", "made": [], "error": str(exc)[:200]}
        made, open_links = [], {p.get("link") for p in open_now}
        self._k = calibration.factor(self.scored_pairs())
        for draft in drafts[:room]:
            record = self._accept(draft, items, open_links)
            if record:
                self._write(record)
                made.append(record)
                open_links.add(record["link"])
        return {"stage": "made" if made else "none-accepted", "made": made}

    def _accept(self, draft, items, open_links):
        if not isinstance(draft, dict):
            return None
        try:
            item = items[int(draft.get("item")) - 1]
        except (TypeError, ValueError, IndexError):
            return None
        claim = str(draft.get("claim") or "").strip()
        if not 10 <= len(claim) <= 220 or _NOT_FOR_COMMENTARY.search(claim) or item["link"] in open_links:
            return None
        if self.evaluator is not None:
            scores = (self.evaluator.evaluate(claim) or {}).get("scores") or {}
            if scores.get("claim_safety", 0) < 5:
                return None
        days = int(_clamp(draft.get("deadline_days"), MIN_DAYS, MAX_DAYS, 7))
        made_on = self.today()
        pid = re.sub(r"\W+", "", f"{made_on:%Y%m%d}{int(hashlib.sha1(item['link'].encode('utf-8')).hexdigest(), 16) % 10 ** 6:06d}")
        raw = round(_clamp(draft.get("probability"), 0.05, 0.95, 0.5), 2)
        k = getattr(self, "_k", 1.0)
        record = {
            "type": "made", "id": pid, "claim": claim, "probability": calibration.adjust(raw, k) if k != 1.0 else raw,
            "why": str(draft.get("why") or "").strip()[:300], "made_on": made_on.isoformat(),
            "due_on": (made_on + timedelta(days=days)).isoformat(), "link": item["link"], "source": item["source"],
            "headline": item["title"],
        }
        if k != 1.0:
            record["raw_probability"], record["calibration_k"] = raw, k
        record["seal"] = seals.digest(record)
        return record

    # -- 2. check ----------------------------------------------------------------
    def evidence_for(self, prediction, hours=24 * 40):
        terms = keywords(prediction["claim"]) | keywords(prediction.get("headline", ""))
        scored = []
        for item in self.news.recent(hours):
            overlap = len(terms & keywords(item["title"]))
            if overlap >= 2 and item["link"] != prediction.get("link"):
                scored.append((overlap, item))
        scored.sort(key=lambda pair: -pair[0])
        return [item for _, item in scored[:8]]

    def resolve_due(self):
        """Judge every forecast whose deadline has passed. Returns the list of resolutions written."""
        made, resolved = self.ledger()
        written = []
        for pid, prediction in made.items():
            if pid in resolved or prediction["due_on"] > self.today().isoformat():
                continue
            evidence = self.evidence_for(prediction)
            overdue = self.today() > datetime.fromisoformat(prediction["due_on"]).date() + timedelta(days=GRACE_DAYS)
            if not evidence:
                if overdue:
                    written.append(self._close(prediction, "unknown", "no later headline touched this", None))
                continue
            listing = "\n".join(f"- [{e['source']}] {e['title']} ({str(e.get('published') or '')[:10]})" for e in evidence)
            prompt = (
                "คุณคือนิมิต ตรวจผลการทำนายของตัวเองอย่างซื่อสัตย์ ใช้เฉพาะหัวข้อข่าวด้านล่างเป็นหลักฐาน "
                "ถ้าหลักฐานไม่พอให้ตอบ unknown ห้ามเดา\n"
                f"คำทำนาย: {prediction['claim']} (ครบกำหนด {prediction['due_on']})\n"
                f"หัวข้อข่าวที่เกี่ยวข้อง:\n{listing}\n\n"
                'ตอบเป็น JSON อย่างเดียว: {"outcome": "yes" หรือ "no" หรือ "unknown", "evidence": "หัวข้อข่าวที่ใช้ตัดสิน"}'
            )
            try:
                raw = str(self.provider.generate(prompt) or "")
                verdict = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
                outcome = verdict.get("outcome")
            except Exception:
                continue  # try again next run
            if outcome not in {"yes", "no", "unknown"}:
                continue
            if outcome == "unknown" and not overdue:
                continue
            written.append(self._close(prediction, outcome, str(verdict.get("evidence") or "")[:300], evidence[0]["link"]))
        return written

    def _close(self, prediction, outcome, evidence, link):
        record = {"type": "resolved", "id": prediction["id"], "outcome": outcome, "evidence": evidence,
                  "evidence_link": link, "resolved_on": self.today().isoformat(), "graded_by": "nimit-from-headlines"}
        self._write(record, importance=3)
        return record

    # -- 3. the record ---------------------------------------------------------
    def stats(self):
        made, resolved = self.ledger()
        scored = []
        for pid, result in resolved.items():
            if result["outcome"] in {"yes", "no"} and pid in made:
                p = made[pid]["probability"]
                happened = 1.0 if result["outcome"] == "yes" else 0.0
                scored.append((p, happened))
        n = len(scored)
        brier = round(sum((p - o) ** 2 for p, o in scored) / n, 3) if n else None
        hits = sum(1 for p, o in scored if (p >= 0.5) == (o == 1.0))
        return {"made": len(made), "resolved": len(resolved), "scored": n, "hits": hits, "brier": brier}

    def untold(self):
        """Brief items: finished forecasts not yet told, then fresh ones, newest first. Each is (item_id, text, links)."""
        made, resolved = self.ledger()
        stats = self.stats()
        out = []
        for pid, result in sorted(resolved.items(), key=lambda kv: kv[1]["resolved_on"], reverse=True):
            if pid not in made:
                continue
            p = made[pid]
            verdict = {"yes": "เกิดขึ้นจริง", "no": "ไม่เกิดขึ้น", "unknown": "ตัดสินไม่ได้ (หลักฐานไม่พอ)"}[result["outcome"]]
            record = ""
            if stats["scored"]:
                record = (f" สถิติของนิมิตตอนนี้: ตัดสินได้ {stats['scored']} เรื่อง ทายถูกทาง {stats['hits']} เรื่อง "
                          f"คะแนน Brier {stats['brier']} (0 คือแม่นสุด 0.25 คือเท่ากับตอบ 50% ทุกครั้ง)")
            text = (f"นิมิตเคยทำนายไว้เมื่อ {p['made_on']} ว่า “{p['claim']}” โดยให้ความน่าจะเป็น {round(p['probability'] * 100)}% "
                    f"เพราะ {p['why'] or 'ไม่ได้ระบุเหตุผล'} ผลคือ {verdict} หลักฐาน: {result['evidence']}.{record} "
                    "(ผู้ตัดสินคือนิมิตเองจากหัวข้อข่าว จึงอาจมีความเอนเอียง)"
                    + (f" คำทำนายนี้ถูกประทับรหัส {p['seal'][:12]} ไว้ก่อนรู้ผล ตรวจย้อนได้ว่าไม่มีการแก้" if p.get("seal") else ""))
            out.append((f"prediction-result-{pid}", text, [p["link"]] + ([result["evidence_link"]] if result.get("evidence_link") else [])))
        for pid, p in sorted(made.items(), key=lambda kv: kv[1]["made_on"], reverse=True)[:2]:
            if pid not in resolved:
                text = (f"นิมิตเพิ่งทำนายว่า “{p['claim']}” ให้ความน่าจะเป็น {round(p['probability'] * 100)}% ภายใน {p['due_on']} "
                        f"เพราะ {p['why'] or 'ไม่ได้ระบุเหตุผล'} (ข่าวต้นเรื่อง: {p['source']} — {p['headline']}) "
                        "ยังไม่รู้ผล และจะตรวจคะแนนตัวเองเมื่อถึงกำหนด")
                out.append((f"prediction-made-{pid}", text, [p["link"]]))
        return out
