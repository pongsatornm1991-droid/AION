"""Shared guards for Nimit's research labs (energy_lab, football_lab).

Both labs follow one rule: numbers are computed by code from downloaded data, and the model only interprets numbers it was
shown. These helpers enforce that after the model answers:

  * `numbers_supported(text, evidence)` returns the numbers in `text` that do NOT occur in the evidence (small whole numbers
    <= 10 are ignored: "3 matches", "2 reasons"). A stored finding with any unsupported number is rejected, not repaired.
  * quotes are checked with `own_voice.verified_quotes` (verbatim, >= 12 chars, found in the evidence actually shown).
  * `settings()` reads core/labs.json, the kill switch for both labs.

Nothing here touches money, code, secrets or publishing. The labs are on the PROTECTED list.
"""

import json
import re
from pathlib import Path

SETTINGS = Path(__file__).resolve().parents[1] / "core" / "labs.json"
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
BETTING = re.compile(r"ราคาต่อรอง|ต่อรอง|แทงบอล|พนัน|เดิมพัน|เครดิตฟรี|\bodds?\b|\bbet(?:s|ting)?\b|ทายผล|ทำนายสกอร์|สกอร์ที่คาด", re.I)


def settings():
    try:
        return {"enabled": bool(json.loads(SETTINGS.read_text(encoding="utf-8")).get("enabled", True))}
    except (OSError, ValueError):
        return {"enabled": True}


def mask_numbers(text):
    """Earlier summaries are shown to the model as context only; their numbers are masked so they cannot be copied into a new finding."""
    return NUM.sub("…", str(text or ""))


def numbers_supported(text, evidence):
    """Numbers in `text` that are not present in `evidence` (empty list = every number is backed)."""
    have = {t.replace(",", "") for t in NUM.findall(str(evidence or ""))}
    missing = []
    for token in NUM.findall(str(text or "")):
        t = token.replace(",", "")
        if "." not in t and int(t) <= 10:
            continue
        if t not in have and t not in missing:
            missing.append(t)
    return missing
