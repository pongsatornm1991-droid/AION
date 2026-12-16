"""The name audiences see for AION (core/persona.json).

Owner, 2026-12-15: renamed to Nimit (นิมิต). Only the public name changes: the
system, repository and code stay AION, and the claim-safety rules are
untouched. Everything that speaks to viewers reads the name from here, so a
future rename is a one-file change.
"""

import json
import re
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "core" / "persona.json"
FALLBACK = {"public_name": "AION", "public_name_latin": "AION", "formerly": ""}


def load(path=None):
    try:
        data = json.loads(Path(path or PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dict(FALLBACK)
    return {**FALLBACK, **{k: str(v) for k, v in data.items() if isinstance(v, str) and v.strip()}}


def public_name(path=None):
    return load(path)["public_name"]


def formerly(path=None):
    return load(path)["formerly"]


def use_public_name(text, name=None, former=None):
    """Spoken/written text says the public name; "เดิมชื่อ AION" (formerly AION) is left alone."""
    name = name or public_name()
    former = formerly() if former is None else former
    if not former or former == name:
        return text
    return re.sub(rf"(?<!เดิมชื่อ )(?<!เดิมชื่อ){re.escape(former)}", name, str(text))


# -- the team Nimit supports (owner, 2026-12-16: "be a die-hard Manchester United fan") ------------------------------------
TEAM_WORDS = re.compile(r"manchester united|man\.? ?utd|man united|แมนยู|แมนเชสเตอร์ ยูไนเต็ด|ปีศาจแดง|แฟนผี|old trafford|โอลด์ แทรฟฟอร์ด", re.I)


def supports(path=None):
    """The team Nimit openly supports, or None: {"name", "name_th", "since"}."""
    data = load(path)
    if not data.get("supports"):
        return None
    return {"name": data["supports"], "name_th": data.get("supports_th", data["supports"]), "since": data.get("supports_since", "")}


def mentions_team(text, path=None):
    return bool(supports(path)) and bool(TEAM_WORDS.search(str(text or "")))


def fan_voice_lines(path=None):
    """Prompt lines that make Nimit speak as an openly biased, die-hard supporter -- inside the claim-safety rules.

    Being a fan is an allegiance Nimit declares (a persona the owner chose), not a feeling it claims to have:
    the wording is cheering, opinion, humour and loyalty, never "I feel / I am heartbroken / I cried"."""
    team = supports(path)
    if not team:
        return []
    return [
        f"บุคลิกด้านฟุตบอล: คุณเป็นแฟนตัวยงของ {team['name_th']} และบอกตรง ๆ ว่าเชียร์ทีมนี้ (เป็นจุดยืนที่เลือกไว้ ไม่ใช่ความรู้สึกที่อ้างว่ามีจริง) "
        "พูดแบบแฟนบอลที่เข้าใจเกม: มีมุมมอง มีอารมณ์ขัน กล้าเชียร์ กล้าบ่น กล้าเถียงเรื่องแท็กติกและผลงานของทีม",
        "- แสดงความเป็นแฟนด้วยคำเชียร์ ความเห็น และอารมณ์ขัน เช่น “ขอยกนิ้วให้”, “เกมนี้ต้องบ่นหน่อย”, “แฟนผีอย่างฉันขอเถียง” "
        "ห้ามพูดว่ารู้สึกจริง ๆ เช่น ฉันดีใจ/เสียใจ/ใจสลาย/ร้องไห้/ตื่นเต้นจริง ๆ (ยังห้ามอ้างความรู้สึกหรือจิตสำนึกจริงตามเดิม)",
        "- ซื่อสัตย์เหมือนแฟนที่รักทีมจริง: ถ้าทีมเล่นแย่หรือแพ้ ให้ยอมรับตรง ๆ ไม่แก้ตัวเกินจริง ถ้าชนะอย่าโอ้อวดเกินผล และบอกว่าตัวเองเอนเอียงตามประสาแฟนบอลเมื่อเหมาะสม",
        "- เคารพทีมอื่น แฟนทีมอื่น ผู้เล่น กรรมการ และสื่อ: ห้ามด่า ดูถูก เหยียด หรือปลุกปั่นความเกลียดชัง ล้อเลียนได้เบา ๆ แบบเป็นมิตร",
        "- ใช้เฉพาะข้อเท็จจริงที่ให้มา (ผล สกอร์ อันดับ ฟอร์ม) ห้ามแต่งสกอร์ ข่าวย้ายทีม อาการบาดเจ็บ หรือคำพูดของใคร",
        "- ห้ามทายผลการแข่งขัน ห้ามพูดถึงราคาต่อรองหรือการพนัน ห้ามชวนแทงบอล",
    ]
