"""The Quant tab's two registered tests (written in studies/quant/v17.json, unchanged in the versions since): the arithmetic only, from
plain inputs. tools/verify_quant.py counts their sessions from this PC's saved files and prints a count, never a result, until a look is due.

  clock  "day.clock", "day.clock_test": a measured clock against the even one in Levels through the day
  close  "odds.close_test": every strike's volatility against one, for a close beyond a level

Both give one number a session and market (the mean of the two markets is the session's), and one range over whole sessions.
"""
from __future__ import annotations

import math
import random
from datetime import date
from typing import Optional, Sequence

from .. import marketcal
from . import close_odds, day, odds

WRITTEN = "2026-12-29"          # sessions after it count
N, SLOT_S = 78, 300             # a full session's 5-minute slots
MISSING, NEWEST, LEAST = 4, 60, 10      # slots a session may lack; earlier sessions in the clock, and how many it needs
DRAWS = 10_000
CLOCK = {"looks": (40, 80), "seed": 20261229, "at": (124, 9874)}
CLOSE = {"looks": (40, 120, 250), "seed": 20261230, "at": (83, 9916)}
HOURS = 4                       # of the six hours a market needs in "close"


def full(d: date) -> bool:
    return marketcal.is_trading_day(d) and (marketcal.rth_close_dt(d) - marketcal.rth_open_dt(d)).total_seconds() == N * SLOT_S


def shape(bars: Sequence, d: date) -> Optional[tuple]:
    """(the price at each of the 79 boundaries, None where missing; the squared log return of each slot) of a full session's index
    1-minute bars; None when over MISSING boundaries or the close are missing."""
    op = marketcal.rth_open_dt(d).timestamp()
    own = [b for b in bars if op <= b[0] < op + N * SLOT_S]
    first = next((float(b[1]) for b in own if b[0] == op), None)
    if first is None or not full(d):
        return None
    px = [first] + [day.price_at(own, op + j * SLOT_S) for j in range(1, N + 1)]
    if px[N] is None or px.count(None) > MISSING:
        return None
    sq, last = [0.0] * N, 0
    for j in range(1, N + 1):
        if px[j] is not None:
            for i in range(last, j):
                sq[i] = math.log(px[j] / px[last]) ** 2 / (j - last)
            last = j
    return (px, sq) if sum(sq) > 0 else None


def clock(shapes: dict, before: str) -> Optional[list]:
    """The share of a session's variance left at each boundary, from the sessions dated before `before`; None with too few."""
    use = [shapes[d][1] for d in sorted(shapes) if d < before][-NEWEST:]
    if len(use) < LEAST:
        return None
    left, out = 1.0, [1.0]
    for j in range(N):
        left -= sum(sq[j] / sum(sq) for sq in use) / len(use)
        out.append(left)
    return out


def clock_session(d: str, shapes: dict, rows: Sequence[dict], bars: Sequence) -> Optional[tuple]:
    """(x, y) of one market's session: the log score by the clock alone, and the touch chances' Brier score, each with the measured
    clock less with the even one. None when the session does not count. rows: its ledger rows."""
    left, own = clock(shapes, d), shapes.get(d)
    if left is None or own is None:
        return None
    px, sq = own
    v, dd = math.sqrt(sum(sq)), date.fromisoformat(d)
    op, end = marketcal.rth_open_dt(dd).timestamp(), marketcal.rth_close_dt(dd).timestamp()
    by, xs, ys = day.by_slot(rows), [], []
    for t in (x.timestamp() for x in day.touch_slots(dd)):
        j = round((t - op) / SLOT_S)
        if px[j] is None:
            continue
        shares = left[j], 1 - j / N
        score = [-math.log(v * w ** 0.5) - (math.log(px[N] / px[j]) / (v * w ** 0.5)) ** 2 / 2 for w in shares]
        xs.append(score[0] - score[1])
        c, rng = (by.get(t) or {}).get("calc") or {}, day.after(bars, t, end)
        em, ref = (c.get("em") or {}).get("daily_points"), c.get("ref")
        if not (em and ref and rng):
            continue
        for lv in {lv for _, name in day.TYPES if (lv := day.level_of(c, name)) not in (None, px[j])}:
            p = [odds.touch(px[j], lv, odds.SESSION_PART * em / ref * w ** 0.5) for w in shares]
            hit = odds.reached(lv, px[j], *rng)
            ys.append((p[0] - hit) ** 2 - (p[1] - hit) ** 2)
    return (sum(xs) / len(xs), sum(ys) / len(ys)) if xs and ys else None


def close_session(rows: Sequence[dict], close: float) -> Optional[float]:
    """x of one market's session: the kept chances' Brier score with every strike's volatility less with one. rows: the session's
    lines of registered/close_odds_v17/<M>.jsonl, of which only today's formula counts; close: the index's official close."""
    out, hours = [], 0
    for r in (r for r in rows if r.get("formula") == close_odds.FORMULA):
        kept = {x["price"]: x for x in r["levels"] if x.get("p") is not None}
        hours += bool(kept)
        for k, x in kept.items():
            y = close > k if x["side"] == "above" else close < k
            out.append((x["p"] - y) ** 2 - (x["flat"] - y) ** 2)
    return sum(out) / len(out) if hours >= HOURS else None


def both(nq: dict, es: dict) -> list:
    """The two markets' mean of each session that both have, oldest first."""
    return [(nq[d] + es[d]) / 2 for d in sorted(set(nq) & set(es))]


def spread(xs: Sequence[float], test: dict) -> tuple:
    """The range of the mean over whole sessions drawn with replacement."""
    rng = random.Random(test["seed"])
    means = sorted(sum(xs[rng.randrange(len(xs))] for _ in xs) / len(xs) for _ in range(DRAWS))
    return tuple(means[i] for i in test["at"])


def answer(name: str, xs: Sequence[float], test: dict, ys: Sequence[float] = ()) -> str:
    """The count, and only at a look its range: the first look's sessions are the first ones, however many more there are. ys: the
    clock's second condition, the touch chances' Brier difference."""
    looks = [n for n in test["looks"] if len(xs) >= n]
    if not looks:
        return f"{name}: {len(xs)} of {test['looks'][0]} sessions"
    said = []
    for n in looks:
        lo, hi = spread(xs[:n], test)
        said.append(f"at {n}: {sum(xs[:n]) / n:+.5f} [{lo:+.5f}, {hi:+.5f}]" + (f", touch odds {sum(ys[:n]) / n:+.5f}" if ys else ""))
        if lo > 0 or hi < 0:                                   # decided: the later looks do not count
            break
    return f"{name}: {len(xs)} sessions; " + "; ".join(said)
