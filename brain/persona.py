"""The name audiences see for AION (core/persona.json).

Owner, 2026-12-15: renamed to Nimit (นิมิต). Only the public name changes: the
system, repository and code stay AION, and the claim-safety rules are
untouched. Everything that speaks to viewers reads the name from here, so a
future rename is a one-file change.
"""

import json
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
