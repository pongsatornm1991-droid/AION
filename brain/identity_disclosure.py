"""Mandatory, caption-only transparency statement for AION posts."""

from brain import persona


def _thai():
    name, former = persona.public_name(), persona.formerly()
    tail = f" (เดิมชื่อ {former})" if former and former != name else ""
    return f"ฉันคือ AI ไม่ใช่มนุษย์ ฉันชื่อ{name}{tail}"


def _youtube():
    data = persona.load()
    name = data["public_name_latin"]
    tail = f" (formerly {data['formerly']})" if data["formerly"] and data["formerly"] != name else ""
    return f"Created and narrated by {name}{tail}, an AI storyteller."


DISCLOSURE_TH = _thai()
DISCLOSURE_YOUTUBE = _youtube()
CAPTION_PLATFORMS = {"facebook", "instagram", "youtube"}


def append_identity_disclosure(text, platform):
    """Add AION's identity statement once to a platform caption.

    This deliberately never touches an image, video frame, title, or spoken
    script.  It is a persistent public disclosure in the post caption only.
    """

    text = str(text or "").strip()
    platform = str(platform or "").lower()
    if platform not in CAPTION_PLATFORMS:
        return text
    disclosure = DISCLOSURE_YOUTUBE if platform == "youtube" else DISCLOSURE_TH
    if disclosure.lower() in text.lower():
        return text
    return f"{text}\n\n{disclosure}" if text else disclosure
