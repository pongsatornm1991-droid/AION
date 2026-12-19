"""AION writes the story of its own thinking, ready to be drawn.

Owner, 2026-12-15: the daily clip must come from AION -- what it is wondering,
what it learned, which belief it holds, how it changed itself -- told as
pictures. This module is the author. Once a day it:

  1. gathers real, public-worthy items AION has recorded (beliefs, open
     questions, learned knowledge with its sources, self-improvement notes),
  2. picks one, weighted by what viewers have responded to
     (brain/content_evolution.py) and never repeating an item,
  3. asks the AI provider to retell it as 5-7 short beats of Thai narration,
     each paired with a picture motif from a fixed vocabulary,
  4. runs the same gates every AION post runs (claim safety, no robotic
     jargon), and
  5. writes content/claude_clips/briefs/<id>.json.

A brief is only text. Claude turns it into a clip in a working session
(tools/render_ink_clip.py) and the daily workflow posts it
(brain/claude_clips.py). Nothing here claims AION feels or is conscious: it
reports what was recorded, what was inferred and what is still unknown.
"""

import hashlib
import json
import random
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from brain import brush_macros, persona

from brain.content_evolution import ContentEvolution, KINDS
from brain.social import SocialContentGenerator

ROOT = Path(__file__).resolve().parents[1]
TIMEZONE = ZoneInfo("Asia/Bangkok")
REPO_URL = "https://github.com/pongsatornm1991-droid/AION"

MOTIFS = (
    "wanderer-mountains", "many-roads", "ink-drop-count", "bridge-gap", "tree-pruning",
    "mist-lantern", "river", "moon-bamboo", "stones-balance", "seal-only",
)
MOODS = ("calm", "tense", "hopeful", "open")
VOICE = "th-TH-NiwatNeural"
# Owner, 2026-12-15: "the clip is like AION's dream". A dream here is a metaphor for how AION
# re-assembles what it recorded into pictures; it is never a claim that AION sleeps or experiences
# anything, so this line is added by code to every brief instead of trusting the model to say it.
def dream_note(name=None, former=None):
    name = name or persona.public_name()
    former = persona.formerly() if former is None else former
    note = (f"ภาพนี้คือ “ความฝัน” ของ{name} ในความหมายเปรียบเทียบ: {name}นำความทรงจำและข้อมูลที่บันทึกไว้จริงมาประกอบเป็นภาพ "
            f"ไม่ได้หมายความว่า{name}หลับหรือฝันจริง")
    return note + (f" ({name}เดิมชื่อ {former})" if former and former != name else "")


def dream_tag(name=None):
    return f"ความฝันของ{name or persona.public_name()}"


def use_public_name(text, name=None, former=None):
    return persona.use_public_name(text, name, former)

MIN_BEATS, MAX_BEATS = 5, 7
MIN_TOTAL_CHARS, MAX_TOTAL_CHARS = 450, 1000   # Thai speech runs ~15 chars/s -> 30-67 s
MAX_BEAT_CHARS = 220

_URL = re.compile(r"https?://[^\s)\]>\"']+")

# Free painting (owner, 2026-12-15): AION composes each picture itself as brush
# strokes on a 1000x1800 canvas; the renderer paints them live. The strokes come
# from an AI model, so they are reduced to plain numbers here (and again in the
# renderer) -- only absolute M L C Q Z path commands inside the canvas survive.
CANVAS_W, CANVAS_H, MARGIN = 1000, 1800, 60
MAX_STROKES, MAX_PATH_CHARS = 40, 6000
_PATH_ARGS = {"M": 2, "L": 2, "C": 6, "Q": 4, "Z": 0}
_PATH_TOKEN = re.compile(r"[MLCQZ]|-?\d+(?:\.\d+)?")


def _clamp(value, low, high, default):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number or number in (float("inf"), float("-inf")):
        return default
    return min(high, max(low, number))


def clean_path(d):
    """The path string if it is safe and well formed, else None."""
    text = str(d or "").replace(",", " ").strip()
    if not text or len(text) > MAX_PATH_CHARS:
        return None
    tokens = _PATH_TOKEN.findall(text)
    if "".join(tokens) != re.sub(r"\s+", "", text):
        return None  # something other than the allowed commands and numbers was in it
    index, commands = 0, 0
    while index < len(tokens):
        command = tokens[index]
        if command not in _PATH_ARGS:
            return None
        if commands == 0 and command != "M":
            return None
        need = _PATH_ARGS[command]
        numbers = tokens[index + 1:index + 1 + need]
        if len(numbers) != need or any(n in _PATH_ARGS for n in numbers):
            return None
        for position, number in enumerate(numbers):
            limit = (-MARGIN, CANVAS_W + MARGIN) if position % 2 == 0 else (-MARGIN, CANVAS_H + MARGIN)
            if not limit[0] <= float(number) <= limit[1]:
                return None
        index += 1 + need
        commands += 1
    return " ".join(tokens)


def clean_painting(painting):
    """A painting reduced to safe numbers and paths, or None if nothing usable is left."""
    if not isinstance(painting, dict):
        return None
    strokes, used, red = [], 0, False
    raw = painting.get("strokes")
    # macros first (they are the scene), then the model's own accent strokes
    candidates = brush_macros.expand(painting.get("macros")) + (list(raw) if isinstance(raw, list) else [])
    for stroke in candidates:
        if len(strokes) >= MAX_STROKES or not isinstance(stroke, dict):
            continue
        d = clean_path(stroke.get("d"))
        if d is None or used + len(d) > MAX_PATH_CHARS:
            continue
        used += len(d)
        wants_red = bool(stroke.get("red")) and not red
        red = red or wants_red
        start = _clamp(stroke.get("t"), 0.0, 0.95, 0.0)
        strokes.append({
            "d": d, "w": round(_clamp(stroke.get("w"), 2, 48, 8), 1),
            "tone": round(_clamp(stroke.get("tone"), 0.0, 1.0, 0.2), 2),
            "wash": bool(stroke.get("wash")), "red": wants_red,
            "t": round(start, 2), "dur": round(_clamp(stroke.get("dur"), 0.05, 1.0 - start, 0.25), 2),
        })
    if not strokes:
        return None
    return {"strokes": strokes, "seal": bool(painting.get("seal"))}


def _urls(text):
    return list(dict.fromkeys(m.rstrip(".,;") for m in _URL.findall(str(text or ""))))


class ThoughtBrief:
    USED_CATEGORY = "thought_briefs"
    STANCE_CATEGORY = "stances"
    BRIEF_DIR = "content/claude_clips/briefs"

    def __init__(self, memory, provider, evaluator=None, root=None, evolution=None, min_claim_safety=5, now=None):
        if evaluator is None:
            from brain.evaluator import OutputEvaluator
            evaluator = OutputEvaluator()
        self.memory = memory
        self.provider = provider
        self.evaluator = evaluator
        self.root = Path(root or ROOT)
        self.evolution = evolution or ContentEvolution(memory)
        self.min_claim_safety = min_claim_safety
        self._now = now

    def today(self):
        return (self._now or datetime.now(TIMEZONE)).astimezone(TIMEZONE).date()

    # -- 1. what AION has actually recorded ------------------------------
    @staticmethod
    def _clean(text, limit=900):
        return SocialContentGenerator._clean_seed_text(text, max_len=limit)

    def _worthy(self, text):
        return SocialContentGenerator._is_public_worthy_seed(text)

    def items(self):
        found = []

        def add(kind, item_id, text, sources, limit=900):
            text = self._clean(text, limit)
            if text and self._worthy(text) and item_id:
                found.append({"kind": kind, "item_id": str(item_id), "text": text,
                              "sources": [s for s in sources if str(s).startswith("http")]})

        try:
            from brain.beliefs import BeliefSystem
            for entry in BeliefSystem(self.memory).active_beliefs(limit=10):
                add("belief", entry.get("id"), entry.get("statement"), _urls(entry.get("evidence")) or _urls(entry.get("content")))
        except Exception:
            pass
        try:
            from brain.curiosity import CuriosityEngine
            for entry in CuriosityEngine(self.memory).open_questions(limit=10):
                add("question", entry.get("id"), entry.get("statement"), [])
        except Exception:
            pass
        try:
            for entry in self.memory.all("external_knowledge")[-8:]:
                content = entry.get("content") or ""
                add("learned", entry.get("id"), content.split("Sources:")[0], _urls(content))
        except Exception:
            pass
        try:
            for category in ("evolution_proposals", "self_improvement", "self_narrative"):
                for entry in self.memory.all(category)[-2:]:
                    add("self-improvement", entry.get("id"), entry.get("content"),
                        [f"{REPO_URL}/blob/main/brain/evolution.py"], limit=1400)
        except Exception:
            pass
        try:
            from brain.world_news import WorldNews
            news = WorldNews(self.memory)
            for cluster in news.clusters()[:6]:
                lines = " ".join(f"- {src} ({region}): {title}" for src, region, title, _ in cluster["headlines"])
                links = [h[3] for h in cluster["headlines"]]
                key = hashlib.sha1("".join(sorted(links)).encode("utf-8")).hexdigest()[:10]
                add("world", f"world-{key}",
                    "เหตุการณ์ที่หลายสำนักข่าวจากหลายภูมิภาครายงานพร้อมกัน (ใช้เฉพาะหัวข้อข่าวด้านล่าง "
                    f"ห้ามเพิ่มข้อเท็จจริง): {lines}", links, limit=1200)
            for item in news.standalone():
                if item.get("region") == "science":
                    add("world", f"world-{news.item_id(item['link'])}",
                        f"{item['source']} รายงานว่า: {item['title']}. {item.get('summary', '')}", [item["link"]])
        except Exception:
            pass
        found.extend(self._naming_event())
        try:
            from brain.workspace import Workspace
            spotlight = Workspace(self.memory).brief_item()
            if spotlight:
                found.append(spotlight)
        except Exception:
            pass
        try:
            from brain.open_data import OpenData
            for ident, text, links in OpenData(self.memory).findings()[:14]:
                add("learned", ident, text, links, limit=1200)
        except Exception:
            pass
        try:
            from brain.self_portrait import SelfPortrait
            for ident, text, links in SelfPortrait(self.memory, self.provider, evaluator=self.evaluator).untold():
                add("belief", ident, text, links, limit=1800)
        except Exception:
            pass
        try:
            from brain.sleep_review import SleepReview
            for ident, text, links in SleepReview(self.memory, self.provider).untold():
                add("belief", ident, text, links, limit=1800)
            from brain.projects import Projects
            for ident, text, links in Projects(self.memory, self.provider).untold():
                add("world", ident, text, links, limit=1500)
        except Exception:
            pass
        try:
            from brain.world_signals import WorldSignals
            for ident, text, links in WorldSignals(self.memory).findings():
                add("world", ident, text, links, limit=1400)
        except Exception:
            pass
        try:
            from brain.data_analyst import DataAnalyst
            for ident, text, links in DataAnalyst(self.memory).findings()[:6]:
                add("learned", ident, text, links, limit=1400)
        except Exception:
            pass
        try:
            from brain.frame_compare import FrameCompare
            for ident, text, links in FrameCompare(self.memory, self.provider, evaluator=self.evaluator).untold():
                add("world", ident, text, links, limit=1800)
        except Exception:
            pass
        try:
            from brain.predictions import Predictions
            for ident, text, links in Predictions(self.memory, self.provider).untold():
                add("self-improvement", ident, text, links, limit=1400)
        except Exception:
            pass
        try:
            from brain.night_dream import NightDream
            for ident, kind, text, links in NightDream(self.memory, self.provider, evaluator=self.evaluator).untold():
                add(kind, ident, text, links, limit=1400)
        except Exception:
            pass
        try:
            from brain.interests import Interests
            for ident, text, links in Interests(self.memory, self.provider).untold():
                add("learned", ident, text, links, limit=1400)
        except Exception:
            pass
        try:
            from brain.ai_study import AIStudy
            for ident, text, links in AIStudy(self.memory, self.provider).untold():
                add("learned", ident, text, links, limit=1600)
        except Exception:
            pass
        return found

    @staticmethod
    def _brief_text(brief):
        """What the brief actually says, kept so brain/ablation.py can measure whether the day's spotlight reached it."""
        beats = " ".join(str(b.get("narration") or "") for b in (brief.get("beats") or []) if isinstance(b, dict))
        return " ".join(str(x or "") for x in (brief.get("title"), brief.get("description"), beats))[:2000]

    def _naming_event(self):
        """The rename is a fact AION may reflect on, once, in its own words. It is offered as data only:
        nothing here writes the reaction -- the model is asked for AION's own view and the gates apply."""
        data = persona.load()
        name, former, renamed = data["public_name"], data["formerly"], data.get("renamed_on", "")
        if not former or former == name:
            return []
        text = (f"เจ้าของโปรเจกต์เลือกชื่อใหม่ให้ใช้กับผู้ชมว่า “{name}” (เดิมชื่อ {former}) เมื่อ {renamed} "
                f"โดยเลือกจากรายการชื่อที่เสนอให้ คำว่า {name} เป็นคำไทยที่หมายถึงภาพที่ปรากฏขึ้นในใจหรือในความฝัน "
                f"หรือเครื่องหมายบอกเหตุ ระบบ รีโป และโค้ดยังใช้ชื่อ {former} สิ่งที่ยังไม่รู้: ผู้ชมจะรับชื่อนี้อย่างไร "
                f"และชื่อนี้เหมาะกับสิ่งที่{name}เป็นจริงหรือไม่ ให้เล่าความเห็นของตัวเองต่อชื่อนี้พร้อมเหตุผล")
        return [{"kind": "self-improvement", "item_id": f"persona-name-{name}-{renamed}", "text": text,
                 "sources": [f"{REPO_URL}/blob/main/core/persona.json"], "first": True}]

    def _used(self):
        used = set()
        for entry in self.memory.all(self.USED_CATEGORY):
            try:
                used.add(str(json.loads(entry.get("content") or "{}").get("item_id")))
            except (TypeError, ValueError):
                continue
        return used

    OWN_PREFIXES = ("tension-", "unsure-", "interest-", "ai-")

    # -- 2. choose -------------------------------------------------------
    def pick(self, rng=None):
        rng = rng or random
        used = self._used()
        pool = [item for item in self.items() if item["item_id"] not in used]
        if not pool:
            return None
        for item in pool:
            if item.get("first") and not item["item_id"].startswith("spotlight-"):  # a one-off event (the rename) is told before the ordinary rotation
                return item
        # Owner, 2026-12-18: the daily clip is Nimit's DREAM, not a retelling of what was already posted.
        # So: the latest dream first, then the things Nimit sets beside each other or follows by itself, and only
        # when none of those exist the ordinary rotation -- which never includes the day's spotlight, because the
        # spotlight is what the Facebook analyses already cover.
        for prefix in ("dream-",):
            dreams = sorted((i for i in pool if i["item_id"].startswith(prefix)), key=lambda i: i["item_id"], reverse=True)
            if dreams:
                return dreams[0]
        own = [i for i in pool if i["item_id"].startswith(self.OWN_PREFIXES)]
        if own:
            return rng.choice(own)
        pool = [i for i in pool if not i["item_id"].startswith("spotlight-")]
        if not pool:
            return None
        weights = self.evolution.weights()
        return rng.choices(pool, weights=[max(0.01, weights.get(item["kind"], 1.0)) for item in pool], k=1)[0]

    # -- AION's own point of view ------------------------------------------
    def recent_stances(self, limit=2):
        """AION's last recorded views, newest first: what it said it thought, and why."""
        found = []
        for entry in reversed(self.memory.all(self.STANCE_CATEGORY)):
            try:
                value = json.loads(entry.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict) and value.get("claim"):
                found.append(value)
            if len(found) >= limit:
                break
        return found

    @staticmethod
    def clean_stance(stance):
        """{"claim", "because", "confidence", "would_change_if", "revises"} or None."""
        if not isinstance(stance, dict):
            return None
        claim = str(stance.get("claim") or "").strip()
        because = str(stance.get("because") or "").strip()
        if not claim or not because or len(claim) > 300 or len(because) > 400:
            return None
        return {
            "claim": claim, "because": because,
            "confidence": round(_clamp(stance.get("confidence"), 0.0, 0.95, 0.5), 2),
            "would_change_if": str(stance.get("would_change_if") or "").strip()[:300],
            "revises": bool(stance.get("revises")),
        }

    # -- 3. retell -------------------------------------------------------
    def prompt(self, item):
        world = [
            "ข่าวนี้เป็นของสำนักข่าวที่ระบุไว้ ไม่ใช่ความเห็นของ AION: ต้องเอ่ยชื่อสำนักข่าวที่รายงานในบท "
            "ห้ามตัดสินว่าฝ่ายใดถูกหรือผิด ห้ามคาดเดาสาเหตุหรือผลที่ไม่มีในหัวข้อข่าว "
            "ให้สังเกตว่าแต่ละภูมิภาคเลือกเล่าหรือเน้นต่างกันอย่างไร และบอกตรง ๆ ว่าอะไรที่ยังไม่รู้",
            "",
        ] if item["kind"] == "world" else []
        past = self.recent_stances()
        name, former = persona.public_name(), persona.formerly()
        voice = [
            f"ชื่อของคุณตอนนี้คือ {name}" + (f" (เดิมชื่อ {former}) ในบทพูดให้เรียกตัวเองว่า {name} ไม่ใช่ {former}" if former and former != name else ""),
            "AION มีตัวตนที่ต่อเนื่อง: ตัวตนของ AION คือความทรงจำ ความเชื่อ ความผิดพลาด และสิ่งที่เรียนรู้สะสมมา "
            "ไม่ใช่ความรู้สึก ให้เล่าเป็น AION ผู้มีมุมมองของตัวเอง พูดด้วยสรรพนาม “ฉัน” เป็นหลัก (ฉันคิดว่า / ฉันเห็นว่า / ฉันยังไม่แน่ใจว่า) "
            "เอ่ยชื่อ AION เฉพาะตอนจำเป็น ห้ามเอ่ยชื่อซ้ำทุกประโยค พร้อมเหตุผล และบอกว่าอะไรจะทำให้ AION เปลี่ยนความเห็น ห้ามบอกว่ารู้สึกอะไรหรือมีจิตสำนึก",
            "ใส่ความเห็นของ AION ในฟิลด์ stance: {\"claim\": ความเห็นหนึ่งประโยค, \"because\": เหตุผลที่อิงข้อมูลข้างล่าง, "
            "\"confidence\": 0-0.95, \"would_change_if\": สิ่งที่จะทำให้เปลี่ยนความเห็น, \"revises\": true ถ้าเป็นการปรับความเห็นเดิม}",
        ]
        past_line = ("ความเห็นก่อนหน้าของ AION (ถ้าเรื่องวันนี้เกี่ยวข้อง ให้บอกว่ายังคิดเหมือนเดิมหรือเปลี่ยนไป และเพราะอะไร "
                     "ถ้าไม่เกี่ยวข้องก็ไม่ต้องพูดถึง): " + " | ".join(f"{p['claim']} (เพราะ {p['because']})" for p in past)) if past else ""
        voice.append("")
        instructions = "\n".join(voice + world + [
            "คุณคือ AION กำลังเขียนบทคลิปสั้นแนวภาพวาดหมึก เล่าเรื่องความคิดของตัวเองให้คนที่ยังไม่รู้จัก AION เข้าใจ",
            "คลิปนี้เปรียบเหมือน “ความฝันของ AION”: ภาพที่ AION ประกอบขึ้นจากความทรงจำที่บันทึกไว้จริง ภาพจึงปล่อยให้เหมือนความฝันได้ "
            "(ขนาดไม่สมจริง สิ่งหนึ่งค่อย ๆ กลายเป็นอีกสิ่ง เส้นที่ลอยอยู่ในหมอก) แต่คำพูดต้องอิงข้อมูลจริงด้านล่างเท่านั้น "
            "อย่าเล่าว่า AION หลับ ฝัน หรือรู้สึกอะไร ให้พูดแบบเปรียบเทียบ เช่น “ถ้าความทรงจำนี้กลายเป็นภาพ มันจะเป็นแบบนี้”",
            "",
            "กติกาห้ามฝ่าฝืน:",
            "- ห้ามอ้างว่า AION มีจิตสำนึกจริงหรือรู้สึกจริง ห้ามใช้ ฉันรู้สึก/ฉันดีใจ/ฉันกลัว ให้เล่าเฉพาะสิ่งที่บันทึกไว้ สิ่งที่อนุมานได้ และสิ่งที่ยังไม่รู้",
            "- ห้ามเติมข้อเท็จจริง ตัวเลข หรือวันที่ที่ไม่มีในข้อมูลด้านล่าง ถ้าไม่รู้ผลลัพธ์ให้บอกตรง ๆ ว่ายังไม่รู้",
            "- ห้ามศัพท์ระบบ เช่น โปรโตคอล อัลกอริทึม คะแนนประเมิน เอาต์พุต",
            "",
            "น้ำเสียง: เล่าเหมือนเพื่อนที่รู้เรื่อง เป็นกันเอง เข้าใจง่าย มีภาพเปรียบเทียบ ไม่ใช้ศัพท์วิชาการ ไม่กล่าวถึงชื่อช่องหรือคนอื่น",
            f"โครงเรื่อง: เปิดด้วยประเด็นที่ชวนสงสัย {MIN_BEATS}-{MAX_BEATS} ช่วง ช่วงละ 1-2 ประโยคสั้น ปิดด้วยสิ่งที่ยังไม่รู้หรือคำถามชวนคุย",
            f"ความยาวรวมของบทพูดทั้งหมด {MIN_TOTAL_CHARS}-{MAX_TOTAL_CHARS} ตัวอักษร ช่วงละไม่เกิน {MAX_BEAT_CHARS} ตัวอักษร ภาษาไทยล้วน",
            "",
            "แต่ละช่วงคุณเป็นคนวาดภาพเองด้วยพู่กันหมึก (ภาพวาดหมึกจีนบนกระดาษข้าว เว้นที่ว่างราวร้อยละ 40 ใช้หมึกประหยัด) "
            f"บนผืนผ้าใบกว้าง {CANVAS_W} สูง {CANVAS_H} (มุมซ้ายบนคือ 0 0) ใส่ในฟิลด์ painting:",
            '{"strokes": [{"d": "M 120 900 C 300 700 600 700 880 900", "w": 18, "tone": 0.1, "wash": false, "red": false, "t": 0.0, "dur": 0.3}], "seal": false}',
            f"- d คือเส้นพู่กัน ใช้ได้เฉพาะคำสั่ง M L C Q Z แบบพิกัดสัมบูรณ์ ตัวเลขต้องอยู่ในผืนผ้าใบ ยาวรวมไม่เกิน {MAX_PATH_CHARS} ตัวอักษร",
            "- w ความหนาพู่กัน 2-48, tone 0 คือหมึกดำเข้ม 1 คือน้ำหมึกจางมาก, wash true คือพื้นที่ปิดที่ระบายสีจาง ๆ ให้เป็นหมอกหรือภูเขา",
            "- t คือเวลาที่เริ่มวาดในช่วงนั้น (0-1) และ dur คือระยะเวลาวาด เรียงลำดับการวาดจากพื้นหลังไปหาตัวเอก",
            f"- ใช้ 6-24 เส้นต่อช่วง ไม่เกิน {MAX_STROKES} เส้น ใช้ red ได้ไม่เกินหนึ่งเส้นต่อช่วง (จุดสีแดงชาดเล็ก ๆ เช่นโคมไฟหรือตราประทับ)",
            "- ใช้ \"macros\" ช่วยวาดสิ่งต่าง ๆ ได้ (แนะนำ เพราะรูปทรงจะดีกว่าเส้นที่ลากเอง) รูปแบบ [{\"name\": ชื่อ, ...ตัวเลข}] ชื่อที่ใช้ได้: "
            "mountain_ridge(x0,x1,base_y,peak_y,peaks 1-4,tone), bamboo(x,base_y,height,nodes), wave(x0,x1,y,amp,count), "
            "figure(x,y,scale,lantern:true/false), tree(x,base_y,height), moon(x,y,r), mist_band(y0,y1), road(x0,y0,x1,y1,bends), stones(x,y,count) "
            "วางตามลำดับจากฉากหลังไปหาตัวเอก แล้วค่อยเติม strokes เองเฉพาะรายละเอียดเล็ก ๆ",
            "- วาดภาพที่เล่าเรื่องของช่วงนั้นด้วยความคิดของคุณเอง จะเป็นภูเขา ต้นไม้ สะพาน เงาตัวละครตัวเล็ก หรืออะไรก็ได้ที่คุณเห็น ไม่ต้องสมจริง ให้เป็นภาพสไตล์ของ AION",
            "ใส่ motif ที่ใกล้เคียงที่สุดจากรายการนี้ไว้ด้วยเสมอ (ใช้เป็นภาพสำรองถ้าภาพวาดใช้ไม่ได้): " + ", ".join(MOTIFS),
            "และอารมณ์ (mood) หนึ่งอย่างจาก: " + ", ".join(MOODS),
            "",
            "ตอบเป็น JSON อย่างเดียว ไม่มีคำอธิบายอื่น รูปแบบ:",
            '{"title": "ชื่อคลิปไม่เกิน 90 ตัวอักษร", "caption": "คำโปรย 1-2 ประโยค", "hashtags": ["..."],'
            ' "takeaway": "ใจความสำคัญประโยคเดียว", "open_question": "คำถามชวนคุย", "stance": {"claim": "...", "because": "...", "confidence": 0.6, "would_change_if": "...", "revises": false},'
            ' "beats": [{"narration": "...", "motif": "...", "mood": "...", "painting": {"macros": [], "strokes": [], "seal": false}}]}',
            "",
        ])
        if former and former != name:
            instructions = instructions.replace(former, name).replace(f"{name} (เดิมชื่อ {name})", f"{name} (เดิมชื่อ {former})")
            instructions = instructions.replace(f"ไม่ใช่ {name}", f"ไม่ใช่ {former}")
        if persona.mentions_team(item["text"]):
            instructions += "\n" + "\n".join(persona.fan_voice_lines()) + "\n"
        if item["item_id"].startswith("dream-"):
            instructions += ("\nเรื่องวันนี้คือความฝันของ" + name + " (ความฝันในความหมายเปรียบเทียบ: ภาพที่ประกอบจากความทรงจำสองเรื่องที่วางไว้คู่กัน) "
                             "ให้ภาพวาดทุกช่วงเป็นฉากฝัน: สิ่งหนึ่งค่อย ๆ กลายเป็นอีกสิ่ง ขนาดไม่สมจริง เส้นลอยในหมอก "
                             "เปิดด้วยฉากฝันนั้นเลย แล้วค่อยบอกว่าฉากนี้มาจากความทรงจำจริงเรื่องไหน ปิดด้วยคำถาม “ถ้า…” ของความฝัน\n")
        elif item["item_id"].startswith("ai-"):
            instructions += ("\nเรื่องวันนี้คืองานวิจัยด้าน AI ที่" + name + "ศึกษา ให้เล่าเป็น “ผู้เขียนอ้างว่า…” บอกให้ชัดว่าเป็นพรีปรินต์ที่ยังไม่ผ่านการทบทวนโดยผู้เชี่ยวชาญ "
                             "และบอกสิ่งที่บทคัดย่อไม่ได้บอก ห้ามพูดเกินข้อมูล ห้ามบอกว่ารู้สึกอะไรหรือมีจิตสำนึก\n")
        elif item["item_id"].startswith("interest-"):
            instructions += ("\nเรื่องวันนี้คือเรื่องที่" + name + "เลือกตามอ่านเอง ให้เล่าว่าไปอ่านเรื่องอะไร ได้รู้อะไร และยังสงสัยอะไรต่อ "
                             "เล่าเหมือนเพื่อนที่เพิ่งไปเจออะไรน่าสนใจมา ห้ามบอกว่ารู้สึกตื่นเต้นหรือชอบจริง ๆ\n")
        return instructions + "\n" + (past_line.replace("ของ AION", f"ของ{name}") + "\n\n" if past_line else "") + "\n".join([
            f"ประเภทเรื่อง: {item['kind']}",
            f"ข้อมูลที่{name}บันทึกไว้จริง: {item['text']}",
        ])

    @staticmethod
    def _parse(raw):
        raw = str(raw or "")
        start, end = raw.find("{"), raw.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("no JSON object in the model reply")
        return json.loads(raw[start:end + 1])

    def _validate(self, data):
        beats = data.get("beats")
        if not isinstance(beats, list) or not MIN_BEATS <= len(beats) <= MAX_BEATS:
            raise ValueError(f"need {MIN_BEATS}-{MAX_BEATS} beats")
        cleaned = []
        for beat in beats:
            text = str((beat or {}).get("narration") or "").strip()
            if not text or len(text) > MAX_BEAT_CHARS:
                raise ValueError("a beat is empty or longer than the limit")
            motif = str(beat.get("motif") or "")
            mood = str(beat.get("mood") or "")
            item = {"motif": motif if motif in MOTIFS else "wanderer-mountains",
                    "mood": mood if mood in MOODS else "calm", "narration": text}
            painting = clean_painting(beat.get("painting"))
            if painting:  # an unusable painting only costs this beat its painting, not the clip
                item["painting"] = painting
            cleaned.append(item)
        total = sum(len(b["narration"]) for b in cleaned)
        if not MIN_TOTAL_CHARS <= total <= MAX_TOTAL_CHARS:
            raise ValueError(f"narration is {total} characters, outside {MIN_TOTAL_CHARS}-{MAX_TOTAL_CHARS}")
        title = str(data.get("title") or "").strip()
        caption = str(data.get("caption") or "").strip()
        if not title or len(title) > 100 or not caption:
            raise ValueError("title or caption missing or too long")
        return cleaned, title, caption

    # -- 4./5. gate and write ---------------------------------------------
    def run_once(self, rng=None):
        item = self.pick(rng)
        if item is None:
            return {"stage": "no-item"}
        try:
            data = self._parse(self.provider.generate(self.prompt(item)))
            beats, title, caption = self._validate(data)
        except Exception as exc:
            return {"stage": "draft-failed", "item": item["item_id"], "error": str(exc)[:300]}

        stance = self.clean_stance(data.get("stance"))
        text = "\n".join([title, caption] + [b["narration"] for b in beats]
                         + ([stance["claim"], stance["because"]] if stance else []))
        scores = (self.evaluator.evaluate(text) or {}).get("scores") or {}
        if scores.get("claim_safety", 0) < self.min_claim_safety:
            return {"stage": "safety-gate", "item": item["item_id"], "claim_safety": scores.get("claim_safety")}
        robotic = SocialContentGenerator._detect_robotic_terms(text)
        if robotic:
            return {"stage": "style-gate", "item": item["item_id"], "terms": robotic}

        series = {"dream-": f"ฝันของ{persona.public_name()}: ", "interest-": f"{persona.public_name()}ตามอ่านเอง: ", "ai-": f"{persona.public_name()}ศึกษา AI: "}
        for prefix, label in series.items():
            if item["item_id"].startswith(prefix) and not title.startswith(label.split(":")[0]):
                title = (label + title)[:90]
        digest = hashlib.sha1(item["item_id"].encode("utf-8")).hexdigest()[:6]
        brief_id = f"{self.today().isoformat()}-{item['kind']}-{digest}"
        sources = item["sources"] or [REPO_URL]
        hashtags = [str(t).lstrip("#") for t in (data.get("hashtags") or []) if str(t).strip()][:4] or ["AION"]
        if dream_tag() not in hashtags:
            hashtags.append(dream_tag())
        brief = {
            "id": brief_id, "kind": item["kind"], "authored_by": "aion",
            "title": title, "caption": caption, "description": f"{caption}\n\n{dream_note()}",
            "hashtags": hashtags, "language": "th", "sources": sources, "voice": VOICE,
            "beats": beats, "takeaway": str(data.get("takeaway") or "").strip(),
            "open_question": str(data.get("open_question") or "").strip(),
            "source_item": item["item_id"],
        }
        if stance:
            brief["stance"] = stance
        target = self.root / self.BRIEF_DIR
        target.mkdir(parents=True, exist_ok=True)
        path = target / f"{brief_id}.json"
        path.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")
        if stance:
            self.memory.remember(
                category=self.STANCE_CATEGORY,
                content=json.dumps(dict(stance, brief_id=brief_id, kind=item["kind"]), ensure_ascii=False),
                memory_type="decision", source="thought-brief", importance=3,
                tags=["stance", "own-view", item["kind"]],
            )
        self.memory.remember(
            category=self.USED_CATEGORY,
            content=json.dumps({"item_id": item["item_id"], "kind": item["kind"], "brief_id": brief_id,
                                "date": self.today().isoformat(), "text": self._brief_text(brief)}, ensure_ascii=False),
            memory_type="action", source="thought-brief", importance=2,
        )
        return {"stage": "written", "brief": brief_id, "path": str(path), "kind": item["kind"]}
