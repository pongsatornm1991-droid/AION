"""Small static SVG charts (dark surface), built by code from numbers. No dependencies.

Palette and mark rules follow the data-viz reference: one dark surface, series blue then orange, 2px lines, hairline grid,
bars at most 24px with a rounded data end, a legend when there are two series, labels only on the ends.
"""

from html import escape

SURFACE, TEXT, MUTED, GRID = "#191919", "#efefef", "#9c9c9c", "#333333"
SERIES = ("#338ced", "#e76624")
W, H = 760, 380
LEFT, RIGHT, TOP, BOTTOM = 62, 92, 88, 44
FONT = "font-family=\"'Sarabun','Leelawadee UI','Noto Sans Thai',system-ui,sans-serif\""


def _t(x, y, text, size=13, fill=MUTED, anchor="start", weight=400):
    return f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{escape(str(text))}</text>'


def _fmt(v):
    return f"{v:,.0f}" if abs(v) >= 100 else f"{v:,.1f}" if abs(v) >= 10 else f"{v:,.2f}"


def _tick(v, ticks):
    """Axis label with exactly the decimals the tick step needs (427.5 must not print as 428)."""
    step = ticks[1] - ticks[0] if len(ticks) > 1 else 1
    places = next(d for d in range(0, 7) if abs(round(step, d) - step) < 1e-9 or d == 6)
    return f"{v:,.{places}f}"


def nice_ticks(lo, hi, n=4):
    if hi <= lo:
        hi = lo + 1
    raw = (hi - lo) / n
    mag = 10 ** __import__("math").floor(__import__("math").log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    start = __import__("math").floor(lo / step) * step
    ticks = [round(start, 10)]
    while ticks[-1] < hi:
        ticks.append(round(ticks[-1] + step, 10))
    return ticks


def _frame(title, subtitle, body, legend=()):
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{escape(title)}">',
             f'<rect width="{W}" height="{H}" rx="14" fill="{SURFACE}"/>', _t(24, 34, title, 18, TEXT, weight=600), _t(24, 56, subtitle, 12.5)]
    x = 24
    for i, name in enumerate(legend):
        parts.append(f'<rect x="{x}" y="67" width="14" height="4" rx="2" fill="{SERIES[i]}"/>')
        parts.append(_t(x + 20, 73, name, 12.5, TEXT))
        x += 40 + 8 * len(name)
    return "".join(parts) + body + "</svg>\n"


def line_chart(title, subtitle, series, x_labels, zero=False):
    """series = [(name, [value or None per x])] (1 or 2); x_labels = one label per position."""
    values = [v for _, ys in series for v in ys if v is not None]
    n = len(x_labels)
    if not values or n < 2:
        return None
    ticks = nice_ticks(0 if zero else min(values), max(values))
    lo, hi = ticks[0], ticks[-1]
    X = lambda i: LEFT + (W - LEFT - RIGHT) * i / (n - 1)
    Y = lambda v: TOP + (H - TOP - BOTTOM) * (1 - (v - lo) / (hi - lo))
    body = "".join(f'<line x1="{LEFT}" x2="{W - RIGHT}" y1="{Y(t):.1f}" y2="{Y(t):.1f}" stroke="{GRID}" stroke-width="1"/>' + _t(LEFT - 8, Y(t) + 4, _tick(t, ticks), 12, anchor="end") for t in ticks)
    for i in sorted({0, (n - 1) // 2, n - 1}):
        body += _t(X(i), H - BOTTOM + 22, x_labels[i], 12, anchor="middle")
    ends = []
    for s, (name, ys) in enumerate(series[:2]):
        pts = [(X(i), Y(v), v) for i, v in enumerate(ys) if v is not None]
        if not pts:
            continue
        body += f'<polyline fill="none" stroke="{SERIES[s]}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" points="{" ".join(f"{x:.1f},{y:.1f}" for x, y, _ in pts)}"/>'
        x, y, v = pts[-1]
        body += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" fill="{SERIES[s]}" stroke="{SURFACE}" stroke-width="2"/>'
        ends.append([y, x, v])
    ends.sort()
    for i in range(1, len(ends)):
        ends[i][0] = max(ends[i][0], ends[i - 1][0] + 16)          # keep the two end labels apart
    body += "".join(_t(x + 10, y + 4, _fmt(v), 13, TEXT, weight=600) for y, x, v in ends)
    return _frame(title, subtitle, body, [name for name, _ in series] if len(series) > 1 else ())


def bar_chart(title, subtitle, rows, reference=None):
    """rows = [(label, value)]; reference = (name, value) drawn as a dashed line."""
    if not rows:
        return None
    ticks = nice_ticks(0, max([v for _, v in rows] + ([reference[1]] if reference else [])))
    hi = ticks[-1]
    Y = lambda v: TOP + (H - TOP - BOTTOM) * (1 - v / hi)
    slot = (W - LEFT - RIGHT) / len(rows)
    width = min(24, slot - 2)
    base = Y(0)
    body = "".join(f'<line x1="{LEFT}" x2="{W - RIGHT}" y1="{Y(t):.1f}" y2="{Y(t):.1f}" stroke="{GRID}" stroke-width="1"/>' + _t(LEFT - 8, Y(t) + 4, _tick(t, ticks), 12, anchor="end") for t in ticks)
    top = max(range(len(rows)), key=lambda i: rows[i][1])
    for i, (label, v) in enumerate(rows):
        x, y = LEFT + slot * i + (slot - width) / 2, Y(v)
        r = min(4, max(0, base - y))
        body += (f'<path d="M{x:.1f},{base:.1f}V{y + r:.1f}Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f}H{x + width - r:.1f}Q{x + width:.1f},{y:.1f} {x + width:.1f},{y + r:.1f}V{base:.1f}Z" fill="{SERIES[0]}"/>')
        if i in (top, len(rows) - 1):
            body += _t(x + width / 2, y - 6, _fmt(v), 12, TEXT, "middle", 600)
        body += _t(x + width / 2, H - BOTTOM + 18 + (14 if i % 2 and len(rows) > 6 else 0), str(label)[:15], 11, anchor="middle")
    if reference:
        y = Y(reference[1])
        body += f'<line x1="{LEFT}" x2="{W - RIGHT}" y1="{y:.1f}" y2="{y:.1f}" stroke="{MUTED}" stroke-width="1.5" stroke-dasharray="6 4"/>'
        body += _t(W - RIGHT + 6, y + 4, f"{reference[0]} {_fmt(reference[1])}", 11.5)
    return _frame(title, subtitle, body)
