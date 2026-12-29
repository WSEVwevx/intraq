"""Level odds, "Closes beyond": the chance today's own options give a close on the far side of a level (studies/quant/v17.json
"odds.close"; math: docs/METHODOLOGY.md 13). Plain inputs, no I/O.

The touch chance beside it uses one volatility for every level. The option prices do not: each strike has its own. A call's
undiscounted price C(K) falls by the chance of ending above K for every point K rises, so with sigma(K) the strike's volatility

    P(close above K) = -dC/dK = N(d2) - F n(d1) sqrt(T) sigma'(K)

F is the forward of the expiry that ends at this close and T its time left. Only sigma sqrt(T) enters, and that is what the quotes
say: no clock is assumed and no 0.78. sigma(K) is the levels' own (gexsys/strike_vol.py: the out-of-the-money mid, the line between
quotes). Its slope is where the noise is: between two neighbours 10 points apart, half a point of spread is several points of chance.
So it is the least-squares slope over the strikes within WINDOW of a move (one sigma to the close), widened to the second
quoted strike on either side, and no wider than WIDEST moves.

It breaks when quotes are thin or wide, and in the last minutes, when the move left is smaller than the gap between strikes. Then there is
no number but the reason. One thing the prices always say: an option at K0, nearer the money, pays at least |K0 - K| on a close beyond K,
so that chance is at most its ask / |K0 - K|. Where this alone keeps it under CAP, the answer is "under 1%"
(or "over 99%", for a level the price is as far past). It is the price of a risk, with what buyers pay for protection in it: not a forecast.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import NamedTuple, Optional

from .. import marketcal, strike_vol
from . import odds, stats

WINDOW = 0.5            # of a move on each side of a level: the strikes whose volatilities give the slope
WIDEST = 1.5            # moves: strikes further apart than this say nothing about the slope at the level
SIDE = 2                # quoted strikes needed below the level, and above it
OPEN = 0.05             # a chance the bids and asks leave more than 5 points open (two standard errors) is not shown
CAP = 0.01
SLOTS = range(10, 16)   # ET hours at which the two chances are kept for the test (studies/quant/v17.json "odds.close_test")
SLOT_LATE = timedelta(minutes=10)

NO_QUOTES = "no live quotes of the options that expire today"
PAST = "past the last strike today's options are quoted at"
APART = "strikes too far apart for the move that is left"
WIDE = "bids and asks too wide to say"
CLASH = "today's option quotes contradict each other here"

FORMULA = 1             # of `above` and `flat`: a change to how either is worked out takes the next number, and the test of v17 starts again from zero


class Curve(NamedTuple):
    """One expiry: its forward, years left, and each quoted strike's volatility with how far its bid and ask leave it open."""
    f: float
    t: float
    strikes: list
    vols: list
    half: list
    asks: list              # undiscounted


def curve(options, f: float, df: float, t: float) -> Optional[Curve]:
    """options: strike_vol.smile's (strike, call?, bid, ask, years left at the quote) of one expiry; None unless strikes on both
    sides of the forward are quoted."""
    q = strike_vol.smile(options, f, df, t, f).quotes
    if not q or not q[0][0] < f < q[-1][0]:
        return None
    half = [0.5 * (a - b) / strike_vol.vega(f, k, tq, df ** (tq / t), v) for k, _, b, a, tq, v in q]
    return Curve(f, t, [x[0] for x in q], [x[5] for x in q], half, [x[3] / df for x in q])


def of_pass(p, close: datetime) -> Optional[Curve]:
    """The curve of the index options that end at `close`, from the levels' newest pass (gexsys/why.latest): its quotes and its
    forward. In the cash session every same-day quote is of the pass's own minute."""
    if p is None:
        return None
    at = datetime.fromisoformat(str(p.asof))
    row = next((r for r in p.rows if r.carry and r.contract.div_yield is None and r.contract.expiration == close), None)
    t = (close - at).total_seconds() / strike_vol.parity.YEAR_S
    if row is None or t <= 0 or marketcal.session_state(at) != "RTH":
        return None
    same = [c for c in p.snap.contracts if c.div_yield is None and c.expiration == close and c.root == row.contract.root]
    return curve(strike_vol.quotes_of(same, t), row.carry[0] * p.spot, row.carry[1], t)


def _vol(c: Curve, k: float) -> float:
    return sum(w * c.vols[i] for i, w in strike_vol.weights(c.strikes, k))


def _above(c: Curve, k: float) -> tuple:
    """(P(close above k), what the quotes leave open, the window used, why there is none)."""
    if not c.strikes[0] < k < c.strikes[-1]:
        return None, None, None, PAST
    root = math.sqrt(c.t)
    move = c.f * _vol(c, c.f) * root
    below = [x for x in c.strikes if x < k][-SIDE:]
    over = [x for x in c.strikes if x > k][:SIDE]
    w = max(WINDOW * move, k - below[0], over[-1] - k)
    if len(below) < SIDE or len(over) < SIDE or w > WIDEST * move:
        return None, None, None, APART
    near = [i for i, x in enumerate(c.strikes) if abs(x - k) <= w]
    mean = sum(c.strikes[i] for i in near) / len(near)
    sxx = sum((c.strikes[i] - mean) ** 2 for i in near)
    lever = [(c.strikes[i] - mean) / sxx for i in near]
    slope = sum(a * c.vols[i] for a, i in zip(lever, near))
    s = _vol(c, k) * root
    d2 = math.log(c.f / k) / s - s / 2
    per = c.f * stats.npdf(d2 + s) * root                      # what a slope of 1.0 a point is worth in chance
    left = 2 * per * math.sqrt(sum((a * c.half[i]) ** 2 for a, i in zip(lever, near)) / 3)      # each volatility even within its bid and ask
    return stats.ncdf(d2) - per * slope, left, w, None


def above(c: Curve, k: float) -> tuple:
    """(P(close above k), None), or (None, why not). A chance outside 0 to 1, or one that rises with the price from a window lower or to a
    window higher, contradicts the quotes only when it does so by more than their bids and asks leave open (at both places together):
    prices move in 5-cent steps, and far out one step is enough for a small rise."""
    p, left, w, why = _above(c, k)
    if why:
        return None, why
    if left > OPEN:
        return None, WIDE
    (lower, l_open, *_), (upper, u_open, *_) = _above(c, k - w), _above(c, k + w)
    if not -left <= p <= 1 + left or (lower is not None and p - lower > left + l_open) or (upper is not None and upper - p > left + u_open):
        return None, CLASH
    return min(max(p, 0.0), 1.0), None


def most(c: Curve, k: float) -> float:
    """The largest chance of a close beyond k, away from the forward, that the asks allow."""
    return min((a / abs(x - k) for x, a in zip(c.strikes, c.asks) if (c.f <= x < k or k < x < c.f)), default=1.0)


def flat(s0: float, k: float, s: float) -> float:
    """The same chance with one volatility: s the whole move to the close in logs, as the touch chance uses it."""
    return stats.ncdf((math.log(s0 / k) - s * s / 2) / s)


def add(o: dict, p, now: datetime) -> dict:
    """Level odds (odds.level_odds) with "close" beside each level's touch chance, in the cash session only: {"side": the level's
    far side from the plan's price, "p": the options' chance, "under" and "over": the bound when only that is known, "flat": the touch
    chance's one volatility, "why"}."""
    if o.get("status") != "ok" or o.get("mode") != "live":
        return o
    end = marketcal.rth_close_dt(datetime.fromisoformat(o["session"]).date())
    age = odds.age_s(p.asof, now) if p is not None else None
    c = of_pass(p, end) if age is not None and age <= odds.STALE_S else None
    got = {k: above(c, k) if c else (None, NO_QUOTES) for k in sorted({x["price"] for x in o["levels"]})}
    held = [k for k in got if got[k][0] is not None]
    room = {k: _above(c, k)[1] for k in held}
    wrong = {k for a, b in zip(held, held[1:]) if got[b][0] - got[a][0] > room[a] + room[b] for k in (a, b)}      # the wrong way round by more than their quotes leave open: neither is known
    got.update((k, (None, CLASH)) for k in wrong)
    levels = []
    for x in o["levels"]:
        up, (q, why), one = x["price"] > o["ref"], got[x["price"]], flat(o["price"], x["price"], o["s"])
        cap = c and q is None and most(c, x["price"]) < CAP
        ahead = c and up == (x["price"] > c.f)                  # the price has not passed it
        levels.append(dict(x, close={"side": "above" if up else "below", "p": q if up or q is None else 1 - q,
                                     "under": CAP if cap and ahead else None, "over": 1 - CAP if cap and not ahead else None,
                                     "flat": one if up else 1 - one, "why": None if cap else why}))
    return dict(o, levels=levels, close={"asof": str(p.asof) if c else None, "forward": c.f if c else None, "why": None if c else NO_QUOTES})


def slot(now: datetime) -> Optional[datetime]:
    """The hour whose chances a pass at `now` may still keep, else None. Full sessions and half days alike; the test takes the full."""
    ny = now.astimezone(marketcal.NY)
    at = ny.replace(minute=0, second=0, microsecond=0)
    ok = marketcal.is_trading_day(ny.date()) and at.hour in SLOTS and at < marketcal.rth_close_dt(ny.date()) and ny - at <= SLOT_LATE
    return at if ok else None


def row(o: dict, at: datetime) -> Optional[dict]:
    """What the test keeps of an hour: both chances of each level, the options' quotes and the index price both of that hour or later, and
    which FORMULA made them; None without."""
    c = o.get("close") or {}
    if not c.get("asof") or not o.get("price_asof") or o.get("s_from") != "0dte":
        return None
    if min(datetime.fromisoformat(x) for x in (c["asof"], o["price_asof"])) < at:
        return None
    lv = [{"key": x["key"], "price": x["price"], **{k: x["close"][k] for k in ("side", "p", "flat", "why")}} for x in o["levels"]]
    if all(x["p"] is None for x in lv):
        return None
    return {"formula": FORMULA, "session": o["session"], "slot": at.isoformat(), "asof": c["asof"], "forward": c["forward"],
            "price": o["price"], "price_asof": o["price_asof"], "s": o["s"], "levels": lv}
