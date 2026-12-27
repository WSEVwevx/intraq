"""One volatility per strike (docs/METHODOLOGY.md 4b): an expiry's volatility at every strike, from its own quotes.

A call and a put at the same strike of the same expiry have the same volatility (put-call parity), and the one that is out of
the money says it best: its whole price is time value, and its spread is the narrower. So each strike takes the volatility
of its out-of-the-money option (the call from the forward up, the put below it), solved from the mid on the expiry's own
forward and discount (gexsys/parity.py) at the quote's own time, and its call and its put share it:

  quote     that option is quoted on both sides, and half its spread is worth at most MAX_ERR of volatility
  between   it is not, but strikes on both sides are: the straight line between the nearest two
  beyond    past the last such strike: the least-squares line through the LINE_N at that end, carried on from the last one,
            never above what the strike's own ask allows and never under FLOOR of the last one

An expiry within LEND_DAYS whose own quotes are of an earlier session reads its sister's of this one (lent): NDX's options do not
trade at night while QQQ's are quoted from 7:30 AM ET, and SPY's do not while SPXW's are. A night takes two thirds of a day's hours and
little of its movement, so by the morning the evening's volatility is far too low for what is left of the day.

Until 26 Dec 2026 every contract took the volatility of its own quote, else its twin's, else the vendor's. The two at one strike
then disagreed, and far strikes quoted in pennies changed theirs with every tick: most of what moved zero gamma from one minute to
the next. Pure functions, one root and expiry at a time; the level bands (gexsys/bands.py) draw the same quotes and refill the rest.
"""
from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable, Optional

from . import parity, pricing

MAX_ERR = 0.05              # volatility points / 100: a quote that leaves more than 5 points open says too little
LINE_N = 6                  # strikes at an end whose line goes on past it
FLOOR = 0.5                 # past the end, never under this share of the last quoted strike's volatility
LEND_DAYS = 7               # calendar days: the expiries whose quotes are asked for on every pass, and on which a night weighs
MAX_VOL = 5.0               # 500%: above it a "volatility" is a placeholder


@dataclass
class Smile:
    """One root and expiry: its forward, the price that goes with it, the quotes used and every strike's volatility."""
    forward: float
    df: float
    t: float                                      # years left now (each quote has its own time)
    made_at: float                                # the underlying's price when these quotes were made: forward / made_at is the carry
    made_on: Optional[date] = None                # the session that price belongs to
    quotes: list = field(default_factory=list)    # [(strike, call?, bid, ask, years left at the quote, vol)] by strike
    vols: dict = field(default_factory=dict)      # {strike: (vol, "quote" | "between" | "beyond")}
    caps: dict = field(default_factory=dict)      # {a strike beyond the quoted ones: the volatility of its own ask}
    lent_by: Optional[tuple] = None               # (root, expiration) of the sister whose quotes these are (lent)
    own: Optional["Smile"] = None                 # then this expiry's own, of an earlier session


def solve(price: float, f: float, k: float, t: float, df: float, call: bool) -> Optional[float]:
    """The Black-76 volatility of an exact price on (F, DF), or None."""
    return parity.implied_vol(price, f, k, t, df, call, price_tol=None, max_vol_err=1e-6)[0]


def vega(f: float, k: float, t: float, df: float, vol: float) -> float:
    """d(price) / d(volatility 1.0) on (F, DF)."""
    s = vol * math.sqrt(t)
    d1 = math.log(f / k) / s + 0.5 * s
    return df * f * pricing.norm_pdf(d1) * math.sqrt(t)


def weights(ks: list, k: float) -> list:
    """How the volatility at a strike that is not in `ks` (sorted) follows from theirs, before the ask and the floor: [(index in
    ks, weight)]. Between two strikes: the line between them. Past an end: that end's own, plus the slope of the least-squares
    line through its LINE_N strikes; with one strike alone, that one's."""
    n = len(ks)
    i = bisect.bisect_left(ks, k)
    if 0 < i < n:
        w = (k - ks[i - 1]) / (ks[i] - ks[i - 1])
        return [(i - 1, 1.0 - w), (i, w)]
    end, side = (0, range(min(LINE_N, n))) if i == 0 else (n - 1, range(max(0, n - LINE_N), n))
    if len(side) < 2:
        return [(end, 1.0)]
    mean = sum(ks[j] for j in side) / len(side)
    sxx = sum((ks[j] - mean) ** 2 for j in side)
    return [(end, 1.0)] + [(j, (ks[j] - mean) / sxx * (k - ks[end])) for j in side]


def past_end(vol: float, end: float, cap: Optional[float]) -> float:
    """The line's volatility past an end, held to what is possible: at most the strike's own ask's, at least FLOOR of the end's."""
    return min(max(vol if cap is None else min(vol, cap), FLOOR * end), MAX_VOL)


def smile(options: Iterable[tuple], forward: float, df: float, t: float, made_at: float, made_on: Optional[date] = None) -> Smile:
    """options: (strike, call?, bid, ask, years left at the quote) of one root and expiry. No volatility at any strike when no quote
    says enough."""
    otm: dict = {}
    strikes = set()
    for k, call, bid, ask, tq in options:
        strikes.add(k)
        if call == (k >= forward):
            otm.setdefault(k, (call, bid, ask, tq if tq > 0 else t))      # of a duplicate the first
    out = Smile(forward, df, t, made_at, made_on)
    for k in sorted(otm):
        call, bid, ask, tq = otm[k]
        if bid is None or ask is None or not ask > bid > 0:
            continue
        tq = max(tq, pricing.MIN_T)
        d = df ** (tq / t) if t > 0 else df
        v = solve(0.5 * (bid + ask), forward, k, tq, d, call)
        if v is not None and v <= MAX_VOL and 0.5 * (ask - bid) <= MAX_ERR * vega(forward, k, tq, d, v):
            out.quotes.append((k, call, bid, ask, tq, v))
            out.vols[k] = (v, "quote")
    if not out.quotes:
        return out
    ks, vs = [q[0] for q in out.quotes], [q[5] for q in out.quotes]
    for k in sorted(strikes - set(ks)):
        v = sum(w * vs[j] for j, w in weights(ks, k))
        if ks[0] < k < ks[-1]:
            out.vols[k] = (v, "between")
            continue
        call, _bid, ask, tq = otm.get(k, (None, None, None, t))
        if ask is not None and ask > 0:
            tq = max(tq, pricing.MIN_T)
            cap = solve(ask, forward, k, tq, df ** (tq / t) if t > 0 else df, call)
            if cap is not None:
                out.caps[k] = cap
        out.vols[k] = (past_end(v, vs[0] if k < ks[0] else vs[-1], out.caps.get(k)), "beyond")
    return out


def lent(own: Smile, strikes: Iterable[float], key: tuple, sister: Smile, forward: float, made_at: float) -> Smile:
    """An expiry read off its sister's quotes: the same volatility at the same share of the forward. own, strikes: its own smile, of
    an earlier session, and all its strikes; key, sister: the other's; forward, made_at: this expiry's own now. The quotes are the
    sister's in this expiry's prices (strike, bid and ask x forward / hers), in her order. No strike has an ask of its own now: no caps."""
    x = forward / sister.forward
    p = x * own.df / sister.df
    out = Smile(forward, own.df, own.t, made_at, sister.made_on, [(k * x, call, b * p, a * p, tq, v) for k, call, b, a, tq, v in sister.quotes],
                lent_by=key, own=own)
    ks, vs = [q[0] for q in out.quotes], [q[5] for q in out.quotes]
    for k in strikes:
        v = sum(w * vs[j] for j, w in weights(ks, k))
        out.vols[k] = (v, "between") if ks[0] < k < ks[-1] else (past_end(v, vs[0] if k <= ks[0] else vs[-1], None), "beyond")
    return out


def quotes_of(contracts: Iterable, t: float) -> list[tuple]:
    """smile()'s options from one root and expiry's contracts, t years before it ends: a quote with a time of its own (outside the
    cash session) has more left."""
    return [(c.strike, c.option_type.value == "C", c.bid, c.ask,
             t if c.greeks_time is None else (c.expiration - c.greeks_time).total_seconds() / parity.YEAR_S) for c in contracts]
