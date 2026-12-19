"""Nimit corrects its own stated confidence from its track record.

Owner, 2026-12-19. The self-test quiz showed Nimit under-confident (75% right while averaging 43% confidence). This
turns that kind of finding into a fix for forecasts: once at least MIN_SCORED forecasts have been judged, look at how
far from 50% Nimit's favoured side was on average (stated edge) against how often that side really happened
(observed edge). If it stated less edge than it earned, stretch future probabilities away from 50%; if it
claimed more than it earned, shrink them toward 50%. One number, k = observed / stated, limited to [0.5, 1.5].
Until there is enough evidence k is exactly 1 (no change). The model's own raw probability is always kept next to
the adjusted one, and k is computed from raw values, so a correction never compounds on itself.
"""

MIN_SCORED = 20
K_LOW, K_HIGH = 0.5, 1.5
LOW, HIGH = 0.05, 0.95


def edges(pairs):
    """(stated_edge, observed_edge) over [(p, happened 0/1)] from the side each forecast favoured."""
    stated, observed = [], []
    for p, happened in pairs:
        favoured = p if p >= 0.5 else 1 - p
        hit = happened if p >= 0.5 else 1 - happened
        stated.append(favoured - 0.5)
        observed.append(hit - 0.5)
    n = len(pairs)
    return (sum(stated) / n, sum(observed) / n) if n else (0.0, 0.0)


def factor(pairs):
    if len(pairs) < MIN_SCORED:
        return 1.0
    stated, observed = edges(pairs)
    if stated < 0.02:
        return 1.0
    return round(max(K_LOW, min(K_HIGH, observed / stated)), 2)


def adjust(p, k):
    return round(max(LOW, min(HIGH, 0.5 + k * (float(p) - 0.5))), 2)


def report(pairs):
    k = factor(pairs)
    stated, observed = edges(pairs)
    return {"scored": len(pairs), "k": k, "active": len(pairs) >= MIN_SCORED and k != 1.0,
            "stated_edge": round(stated, 3), "observed_edge": round(observed, 3)}
