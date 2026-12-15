"""Nimit compares how outlets in different languages frame the same event.

Owner, 2026-12-15: build toward reading the world in a way one person cannot.
A reader rarely opens a Japanese, Arabic, Chinese and Spanish desk the same
morning; a program can, every day. This module asks the persona to find ONE
event that appears both in the English feeds and in non-English feeds, and to
describe -- from the headlines alone -- what each side emphasises.

What the code guarantees (the model is only the reader):
  * only headlines already stored by brain/world_news.py are offered;
  * the model cites headlines by number; the sources, languages and links in
    the finding are written by this code from those numbers, never by the model;
  * a finding must cite at least FRAME_MIN_LANGS different languages and
    FRAME_MIN_SOURCES different outlets, otherwise it is discarded;
  * the retelling must pass the claim-safety gate, and anything that touches
    violence or live party politics is dropped (the persona is told to skip it
    and the English filter checks what it wrote).

Honest limit: this compares headlines (often translated by the outlet itself),
not full articles, and a headline difference is a hint about framing, not proof
of bias. The finding says so.
"""

import hashlib
import json
from datetime import datetime, timezone

from brain.world_news import _NOT_FOR_COMMENTARY, WorldNews

CATEGORY = "frame_compares"
FRAME_MIN_LANGS = 2
FRAME_MIN_SOURCES = 3
ENGLISH_SAMPLE = 120
OTHER_PER_LANG = 10
KEEP_RECENT = 3
LANG_NAME = {"en": "อังกฤษ", "ja": "ญี่ปุ่น", "fr": "ฝรั่งเศส", "de": "เยอรมัน", "es": "สเปน", "ar": "อาหรับ",
             "zh": "จีน", "ru": "รัสเซีย", "hi": "ฮินดี", "th": "ไทย"}


class FrameCompare:
    def __init__(self, memory, provider, evaluator=None, news=None, now=None):
        self.memory = memory
        self.provider = provider
        self.evaluator = evaluator
        self.news = news or WorldNews(memory)
        self._now = now

    def now(self):
        return self._now or datetime.now(timezone.utc)

    # -- 1. what the persona is allowed to read ---------------------------------
    def headlines(self):
        """[{n, lang, source, region, title, link}]: a sample of English headlines plus a few per other language."""
        recent = [i for i in self.news.recent(48, lang=None) if i.get("title") and i.get("link")]
        english = [i for i in recent if i.get("lang", "en") == "en" and not _NOT_FOR_COMMENTARY.search(i["title"])]
        pool = english[-ENGLISH_SAMPLE:]
        per_lang = {}
        for item in recent:
            lang = item.get("lang", "en")
            if lang != "en" and len(per_lang.setdefault(lang, [])) < OTHER_PER_LANG:
                per_lang[lang].append(item)
        for items in per_lang.values():
            pool.extend(items)
        return [{"n": n + 1, "lang": i.get("lang", "en"), "source": i["source"], "region": i.get("region", ""),
                 "title": i["title"], "link": i["link"]} for n, i in enumerate(pool)]

    # -- 2. ask once per run -----------------------------------------------------
    def run_once(self, mode="compare"):
        """mode "compare": one event in English and other languages, what each side stresses.
        mode "blind-spot": an event several non-English outlets carry that the English headlines read today do not."""
        pool = self.headlines()
        if len({h["lang"] for h in pool}) < FRAME_MIN_LANGS:
            return {"stage": "not-enough-languages", "languages": len({h["lang"] for h in pool})}
        listing = "\n".join(f"{h['n']}. [{h['lang']}|{h['source']}|{h['region']}] {h['title']}" for h in pool)
        prompt = self._blind_spot_prompt(listing) if mode == "blind-spot" else (
            "คุณคือนิมิต กำลังเทียบว่าสำนักข่าวต่างภาษาพาดหัวเหตุการณ์เดียวกันต่างกันอย่างไร "
            "หาเหตุการณ์เดียวกัน 1 เรื่องที่มีพาดหัวจากอย่างน้อย 3 สำนักข่าวและอย่างน้อย 2 ภาษา (ต้องมีภาษาที่ไม่ใช่อังกฤษอย่างน้อย 1 ภาษา) "
            "แล้วบอกว่าแต่ละฝั่งเน้นอะไรต่างกัน โดยใช้เฉพาะพาดหัวด้านล่าง ห้ามเพิ่มข้อเท็จจริง ห้ามบอกว่าใครถูกใครผิด "
            "ห้ามเลือกเรื่องความรุนแรง สงคราม การเสียชีวิต หรือการเมืองของพรรคการเมือง ห้ามอ้างว่ามีจิตสำนึกหรือความรู้สึก "
            "ถ้าไม่มีเหตุการณ์ที่เข้าเงื่อนไข ให้ตอบ {\"found\": false}\n\n"
            f"พาดหัว ([ภาษา|สำนักข่าว|ภูมิภาค]):\n{listing}\n\n"
            'ตอบเป็น JSON อย่างเดียว: {"found": true, "event": "เหตุการณ์สั้น ๆ ภาษาไทย", "items": [เลขพาดหัวที่เกี่ยวกับเหตุการณ์นี้], '
            '"differences": "แต่ละฝั่งเน้นอะไรต่างกัน เป็นภาษาไทย 2-4 ประโยค", "same_across": "สิ่งที่ทุกฝั่งตรงกัน 1 ประโยค"}'
        )
        record = None
        for _ in range(2):  # a first answer that cites too few outlets is common; one more try is cheap
            try:
                raw = str(self.provider.generate(prompt) or "")
                data = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
            except Exception as exc:
                return {"stage": "draft-failed", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
            if not isinstance(data, dict) or not data.get("found"):
                return {"stage": "none-found"}
            record = self._accept(data, pool, blind=(mode == "blind-spot"))
            if record:
                break
        if not record:
            return {"stage": "rejected"}
        scores = ((self.evaluator.evaluate(record["differences"]) or {}).get("scores") or {}) if self.evaluator else {}
        if self.evaluator is not None and scores.get("claim_safety", 0) < 5:
            return {"stage": "safety-gate"}
        self.memory.remember(category=CATEGORY, content=json.dumps(record, ensure_ascii=False), memory_type="observation",
                             source="frame-compare", importance=3, tags=["frame-compare"])
        return {"stage": "written", "event": record["event"], "languages": sorted({c["lang"] for c in record["cited"]})}

    @staticmethod
    def _blind_spot_prompt(listing):
        return (
            "คุณคือนิมิต กำลังหา 'จุดบอดของข่าว': เหตุการณ์ที่สำนักข่าวภาษาอื่นอย่างน้อย 2 แห่ง (คนละภาษาหรือคนละภูมิภาค) พาดหัวตรงกัน "
            "แต่ในพาดหัวภาษาอังกฤษด้านล่างไม่มีเรื่องเดียวกันเลย เลือกให้ได้ 1 เรื่อง บอกว่าเรื่องนี้คืออะไรและทำไมน่าสนใจที่ภาษาอังกฤษยังไม่พูดถึง "
            "ใช้เฉพาะพาดหัวด้านล่าง ห้ามเพิ่มข้อเท็จจริง ห้ามเลือกเรื่องความรุนแรง สงคราม การเสียชีวิต หรือการเมืองของพรรคการเมือง "
            "ห้ามอ้างว่ามีจิตสำนึกหรือความรู้สึก ถ้าไม่มี ให้ตอบ {\"found\": false}\n\n"
            f"พาดหัว ([ภาษา|สำนักข่าว|ภูมิภาค]):\n{listing}\n\n"
            'ตอบเป็น JSON อย่างเดียว: {"found": true, "event": "เหตุการณ์สั้น ๆ ภาษาไทย", "items": [เลขพาดหัวที่ไม่ใช่ภาษาอังกฤษที่รายงานเรื่องนี้], '
            '"differences": "ทำไมน่าสนใจที่พาดหัวภาษาอังกฤษที่อ่านวันนี้ไม่มีเรื่องนี้ 2-3 ประโยคภาษาไทย (ระบุว่าเป็นเพียงจากพาดหัวที่อ่าน)", "same_across": ""}'
        )

    def _accept(self, data, pool, blind=False):
        by_n = {h["n"]: h for h in pool}
        cited = []
        for raw_n in data.get("items") or []:
            try:
                item = by_n.get(int(raw_n))
            except (TypeError, ValueError):
                continue
            if item and item not in cited:
                cited.append(item)
        event = str(data.get("event") or "").strip()
        differences = str(data.get("differences") or "").strip()
        same = str(data.get("same_across") or "").strip()
        if blind:
            # at least two non-English outlets, none English, and the code (not the model) checks no English headline shares the event's words
            from brain.world_news import keywords
            if (any(c["lang"] == "en" for c in cited) or len({c["source"] for c in cited}) < 2
                    or len({(c["lang"], c["region"]) for c in cited}) < 2 or not 5 <= len(event) <= 200 or not 20 <= len(differences) <= 900):
                return None
            terms = keywords(event)
            for headline in pool:
                if headline["lang"] == "en" and len(terms & keywords(headline["title"])) >= 3:
                    return None
        elif (len({c["lang"] for c in cited}) < FRAME_MIN_LANGS or len({c["source"] for c in cited}) < FRAME_MIN_SOURCES
                or all(c["lang"] == "en" for c in cited) or not 5 <= len(event) <= 200 or not 20 <= len(differences) <= 900):
            return None
        if _NOT_FOR_COMMENTARY.search(f"{event} {differences} {same} " + " ".join(c["title"] for c in cited)):
            return None
        return {
            "id": hashlib.sha1("".join(sorted(c["link"] for c in cited)).encode("utf-8")).hexdigest()[:10],
            "kind": "blind-spot" if blind else "compare",
            "made_on": self.now().date().isoformat(), "event": event, "differences": differences, "same_across": same[:300],
            "cited": [{k: c[k] for k in ("lang", "source", "region", "title", "link")} for c in cited[:8]],
        }

    # -- 3. what the brief may tell ------------------------------------------------
    def untold(self):
        """Newest findings as (item_id, text, links). Sources and languages are listed from the cited headlines, not the model."""
        records = []
        for entry in self.memory.all(CATEGORY):
            try:
                record = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if record.get("id") and record.get("cited"):
                records.append(record)
        out = []
        for record in sorted(records, key=lambda r: r["made_on"], reverse=True)[:KEEP_RECENT]:
            lines = "; ".join(f"{c['source']} ({LANG_NAME.get(c['lang'], c['lang'])}, {c['region']}): {c['title']}" for c in record["cited"])
            if record.get("kind") == "blind-spot":
                out.append((f"frame-{record['id']}",
                            f"จุดบอดของข่าว: นิมิตพบเรื่อง {record['event']} ที่สำนักข่าวภาษาอื่นรายงาน แต่พาดหัวภาษาอังกฤษที่นิมิตอ่านวันนี้ไม่มีเรื่องนี้ "
                            f"พาดหัวที่เจอ (ใช้เฉพาะรายการนี้ ห้ามเพิ่มข้อเท็จจริง): {lines}. ทำไมน่าสนใจ: {record['differences']} "
                            "ข้อจำกัด: ดูจากพาดหัวที่อ่านเท่านั้น ไม่ได้แปลว่าสื่อภาษาอังกฤษไม่เคยรายงาน",
                            [c["link"] for c in record["cited"]]))
                continue
            text = (f"นิมิตเทียบพาดหัวข่าวหลายภาษาเรื่อง: {record['event']} พาดหัวที่ใช้เทียบ (ใช้เฉพาะรายการนี้ ห้ามเพิ่มข้อเท็จจริง): {lines}. "
                    f"สิ่งที่แต่ละฝั่งเน้นต่างกัน: {record['differences']}"
                    + (f" สิ่งที่ตรงกัน: {record['same_across']}" if record.get("same_across") else "")
                    + " ข้อจำกัด: เทียบจากพาดหัวเท่านั้น ไม่ใช่เนื้อข่าวเต็ม ความต่างของพาดหัวเป็นเพียงสัญญาณเรื่องมุมมอง ไม่ใช่หลักฐานว่าสำนักข่าวใดลำเอียง")
            out.append((f"frame-{record['id']}", text, [c["link"] for c in record["cited"]]))
        return out
