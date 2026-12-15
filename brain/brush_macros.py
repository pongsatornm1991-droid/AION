"""Brush macros: a few drawing "words" that expand into brush strokes.

Free painting by an AI model is weak when it has to place every Bezier control
point itself (roads look like grass, people like sticks). Here the model chooses
WHAT to draw and WHERE ("a mountain ridge from x=0 to 700 peaking at y=600",
"a small figure at 480,1200"); this module turns that into strokes with sensible
shapes. The model can still add raw strokes for accents.

Every number is clamped to the 1000x1800 canvas and every name is whitelisted, so
a macro call can never smuggle anything into the renderer: the output is plain
stroke dicts that go through the same brief-side and renderer-side sanitising as
raw strokes (brain/thought_brief.py clean_painting).
"""

import math

W, H = 1000, 1800
MAX_MACROS = 8


def _n(value, low, high, default):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number or number in (float("inf"), float("-inf")):
        return default
    return max(low, min(high, number))


def _f(*numbers):
    return " ".join(f"{max(-50.0, min(1850.0, n)):.1f}".rstrip("0").rstrip(".") for n in numbers)


def _stroke(d, w, tone=0.2, wash=False, red=False):
    return {"d": d, "w": w, "tone": tone, "wash": wash, "red": red}


def _wobble(i, k=1.0):
    """Deterministic 'hand' variation in -1..1 so the same call always draws the same picture."""
    return math.sin(i * 12.9898 + k * 78.233) * 0.5 + math.sin(i * 3.1 + k) * 0.5


def mountain_ridge(a):
    x0, x1 = _n(a.get("x0"), -40, W, 0), _n(a.get("x1"), 0, W + 40, W)
    if x1 - x0 < 80:
        x1 = min(W + 40, x0 + 80)
    base, peak = _n(a.get("base_y"), 200, H, 1100), _n(a.get("peak_y"), 100, H, 700)
    peaks = int(_n(a.get("peaks"), 1, 4, 2))
    tone = _n(a.get("tone"), 0.0, 1.0, 0.45)
    seg = (x1 - x0) / peaks
    outline = [f"M {_f(x0, base)}"]
    for i in range(peaks):
        left, right = x0 + seg * i, x0 + seg * (i + 1)
        top_x = left + seg * (0.5 + 0.18 * _wobble(i))
        top_y = peak + (base - peak) * (0.25 * (0.5 + 0.5 * _wobble(i, 2)))
        outline.append(f"C {_f(left + seg * 0.25, base - (base - top_y) * 0.35, top_x - seg * 0.2, top_y + (base - top_y) * 0.12, top_x, top_y)}")
        outline.append(f"C {_f(top_x + seg * 0.2, top_y + (base - top_y) * 0.25, right - seg * 0.2, base - (base - top_y) * 0.3, right, base)}")
    ridge = " ".join(outline)
    return [
        _stroke(f"{ridge} L {_f(x1, base + 40)} L {_f(x0, base + 40)} Z", 6, min(0.9, tone + 0.35), wash=True),
        _stroke(ridge, 10, tone),
    ]


def bamboo(a):
    x, base = _n(a.get("x"), 0, W, 500), _n(a.get("base_y"), 300, H, 1500)
    height = _n(a.get("height"), 150, 1200, 700)
    top = base - height
    stroke = [_stroke(f"M {_f(x, base)} C {_f(x - 14, base - height * 0.33, x + 18, base - height * 0.66, x + 4, top)}", 14, 0.12)]
    nodes = int(_n(a.get("nodes"), 2, 8, 5))
    for i in range(1, nodes):
        y = base - height * i / nodes
        stroke.append(_stroke(f"M {_f(x - 14, y)} L {_f(x + 18, y - 4)}", 6, 0.2))
    for i in range(3):
        side = -1 if i % 2 == 0 else 1
        y = top + 40 + i * 70
        stroke.append(_stroke(f"M {_f(x + 4, y)} Q {_f(x + side * 90, y - 30, x + side * 170, y + 40)}", 10, 0.18))
    return stroke


def wave(a):
    x0, x1 = _n(a.get("x0"), -40, W, 0), _n(a.get("x1"), 0, W + 40, W)
    y, amp = _n(a.get("y"), 100, H, 1300), _n(a.get("amp"), 8, 120, 30)
    count = int(_n(a.get("count"), 1, 5, 3))
    out = []
    for k in range(count):
        yy = y + k * amp * 1.6
        d, steps = [f"M {_f(x0, yy)}"], 4
        for i in range(steps):
            xa = x0 + (x1 - x0) * i / steps
            xb = x0 + (x1 - x0) * (i + 1) / steps
            sign = 1 if (i + k) % 2 == 0 else -1
            d.append(f"Q {_f((xa + xb) / 2, yy - sign * amp, xb, yy)}")
        out.append(_stroke(" ".join(d), 6 + (count - k), 0.3 + 0.1 * k))
    return out


def figure(a):
    x, y = _n(a.get("x"), 0, W, 500), _n(a.get("y"), 200, H, 1200)
    s = _n(a.get("scale"), 0.4, 3.0, 1.0)
    cloak = (f"M {_f(x - 30 * s, y)} C {_f(x - 34 * s, y - 40 * s, x - 18 * s, y - 80 * s, x, y - 96 * s)} "
             f"C {_f(x + 18 * s, y - 80 * s, x + 34 * s, y - 40 * s, x + 30 * s, y)} Z")
    head = (f"M {_f(x - 9 * s, y - 112 * s)} C {_f(x - 9 * s, y - 128 * s, x + 9 * s, y - 128 * s, x + 9 * s, y - 112 * s)} "
            f"C {_f(x + 9 * s, y - 100 * s, x - 9 * s, y - 100 * s, x - 9 * s, y - 112 * s)} Z")
    staff = f"M {_f(x + 40 * s, y + 4 * s)} L {_f(x + 34 * s, y - 130 * s)}"
    out = [_stroke(cloak, max(2, 8 * s), 0.05, wash=True), _stroke(head, max(2, 6 * s), 0.08, wash=True),
           _stroke(staff, max(2, 5 * s), 0.15)]
    if a.get("lantern"):
        out.append(_stroke(f"M {_f(x + 62 * s, y - 44 * s)} L {_f(x + 64 * s, y - 38 * s)}", max(6, 14 * s), 0.0, red=True))
    return out


def tree(a):
    x, base = _n(a.get("x"), 0, W, 500), _n(a.get("base_y"), 300, H, 1400)
    height = _n(a.get("height"), 200, 1200, 650)
    top = base - height
    out = [_stroke(f"M {_f(x, base)} C {_f(x - 40, base - height * 0.3, x + 36, base - height * 0.6, x + 4, top)}", 22, 0.08)]
    for i, (frac, dx, dy) in enumerate(((0.45, -150, -110), (0.62, 160, -150), (0.8, -110, -90))):
        by = base - height * frac
        bx = x + 14 * _wobble(i)
        out.append(_stroke(f"M {_f(bx, by)} Q {_f(bx + dx * 0.4, by + dy * 0.2, bx + dx, by + dy)}", 11 - i * 2, 0.15))
    return out


def moon(a):
    x, y, r = _n(a.get("x"), 0, W, 760), _n(a.get("y"), 0, H, 360), _n(a.get("r"), 30, 220, 90)
    k = 0.5523 * r
    circle = (f"M {_f(x + r, y)} C {_f(x + r, y + k, x + k, y + r, x, y + r)} C {_f(x - k, y + r, x - r, y + k, x - r, y)} "
              f"C {_f(x - r, y - k, x - k, y - r, x, y - r)} C {_f(x + k, y - r, x + r, y - k, x + r, y)}")
    return [_stroke(circle, 4, 0.55)]


def mist_band(a):
    y0, y1 = _n(a.get("y0"), 0, H, 900), _n(a.get("y1"), 0, H, 1150)
    if y1 - y0 < 40:
        y1 = min(H, y0 + 40)
    d = (f"M -20 {y0:.1f} C {_f(250, y0 - 40, 500, y0 + 50, 760, y0 - 20)} C {_f(880, y0 - 45, 960, y0 - 10, 1020, y0)} "
         f"L 1020 {y1:.1f} C {_f(760, y1 + 40, 500, y1 - 50, 250, y1 + 20)} C {_f(120, y1 + 40, 40, y1, -20, y1)} Z")
    return [_stroke(d, 4, 0.88, wash=True)]


def road(a):
    x0, y0 = _n(a.get("x0"), 0, W, 500), _n(a.get("y0"), 200, H, 1600)
    x1, y1 = _n(a.get("x1"), 0, W, 520), _n(a.get("y1"), 100, H, 900)
    bends = int(_n(a.get("bends"), 0, 4, 2))
    out = []
    for width_scale, offset, tone in ((1.0, -18, 0.25), (1.0, 18, 0.25)):
        d, steps = [f"M {_f(x0 + offset * 2, y0)}"], bends + 1
        for i in range(steps):
            t = (i + 1) / steps
            xa = x0 + (x1 - x0) * (i + 0.5) / steps + (60 if i % 2 == 0 else -60) * (1 - t)
            ya = y0 + (y1 - y0) * (i + 0.5) / steps
            d.append(f"Q {_f(xa + offset * (1 - t), ya, x0 + (x1 - x0) * t + offset * (1 - t) * 0.3, y0 + (y1 - y0) * t)}")
        out.append(_stroke(" ".join(d), 9 * width_scale, tone))
    return out


def stones(a):
    x, y = _n(a.get("x"), 0, W, 500), _n(a.get("y"), 200, H, 1400)
    count = int(_n(a.get("count"), 2, 5, 3))
    out, w = [], 130.0
    for i in range(count):
        h = 46 - i * 4
        cx, cy = x + 10 * _wobble(i), y - i * (h * 1.7)
        out.append(_stroke(
            f"M {_f(cx - w / 2, cy)} C {_f(cx - w / 2, cy - h, cx + w / 2, cy - h, cx + w / 2, cy)} "
            f"C {_f(cx + w / 2, cy + h * 0.5, cx - w / 2, cy + h * 0.5, cx - w / 2, cy)} Z", 7, 0.2 + 0.08 * i, wash=True))
        w *= 0.72
    return out


MACROS = {
    "mountain_ridge": mountain_ridge, "bamboo": bamboo, "wave": wave, "figure": figure, "tree": tree,
    "moon": moon, "mist_band": mist_band, "road": road, "stones": stones,
}


def expand(macros):
    """[{"name": ..., args...}] -> stroke dicts with t/dur laid out in order across the first 80% of the beat."""
    calls = [m for m in (macros or []) if isinstance(m, dict) and m.get("name") in MACROS][:MAX_MACROS]
    out = []
    for index, call in enumerate(calls):
        try:
            strokes = MACROS[call["name"]](call)
        except Exception:
            continue
        slot = 0.8 / max(1, len(calls))
        start = slot * index
        for j, s in enumerate(strokes):
            part = slot / max(1, len(strokes))
            s["t"] = round(start + part * j, 3)
            s["dur"] = round(min(0.3, part * 1.4), 3)
            out.append(s)
    return out
