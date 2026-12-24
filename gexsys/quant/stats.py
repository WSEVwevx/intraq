"""The Quant tab's statistics, in plain Python (no numpy): the samples are small and this runs everywhere, CI included.

Every function takes plain lists and returns plain numbers, or None when the input cannot give an honest answer
(too few points, no movement). Definitions and units: studies/quant/v13.json and docs/METHODOLOGY.md (Quant tab).
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Optional, Sequence

from .. import marketcal

BAR_S = 300                    # 5-minute bars
PARKINSON_K = 1.0 / (4.0 * math.log(2.0))


def ncdf(x: float) -> float:
    """Standard normal CDF through erfc: accurate in the tails (1 - cdf is never computed by subtraction)."""
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def npdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def wilson(k: int, n: int, z: float = 1.959963984540054) -> Optional[tuple]:
    """Wilson score interval for k successes in n (the same formula as trackrecord/score.py, unrounded)."""
    if n <= 0:
        return None
    p = k / n
    den = 1.0 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, mid - half), min(1.0, mid + half))


def closes_in(bars: Sequence, start: float, end: float) -> list:
    """[(close time, close, high, low)] of the 5-minute bars whose close (open time + 5 min) is in [start, end].
    Bars are [unix open time, open, high, low, close, ...], oldest first."""
    out = []
    for b in bars:
        t = b[0] + BAR_S
        if start <= t <= end:
            out.append((t, float(b[4]), float(b[2]), float(b[3])))
    return out


def rolled(t0: float, t1: float) -> bool:
    """The bars closing at t0 and t1 are on either side of a futures roll (marketcal.chart_contract, at a Globex open):
    the step between them is the price gap between two contracts, not a move."""
    if t1 - t0 <= BAR_S:                                  # the roll sits in the 17:00-18:00 ET halt
        return False
    of = lambda t: marketcal.chart_contract("NQ", datetime.fromtimestamp(t - BAR_S, timezone.utc))   # ES rolls with it
    return of(t0) != of(t1)


def log_returns(closes: Sequence) -> list:
    """Close-to-close log returns of consecutive closes, never across a roll: a halt's or a weekend's jump is part of the
    session's move."""
    out = []
    for (t0, c0, *_), (t1, c1, *_) in zip(closes, closes[1:]):
        if t1 > t0 and c0 > 0 and c1 > 0 and not rolled(t0, t1):
            out.append(math.log(c1 / c0))
    return out


def realized(bars: Sequence, start: float, end: float) -> Optional[dict]:
    """Realized variance over [start, end] from 5-minute bars: the sum of squared log returns, and Parkinson's
    high-low estimate inside the same bars (not the jumps between them), sum (ln H/L)^2 / (4 ln 2). Decimal variances
    (not annualized)."""
    cl = closes_in(bars, start, end)
    r = log_returns(cl)
    if len(r) < 2:
        return None
    hl = [math.log(h / l) ** 2 for _, _, h, l in cl[1:] if h > 0 and l > 0 and h >= l]
    return {"var": sum(x * x for x in r), "parkinson_var": PARKINSON_K * sum(hl) if hl else None, "n": len(r),
            "first": cl[0][0], "last": cl[-1][0]}
