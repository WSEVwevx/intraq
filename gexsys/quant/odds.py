"""The Quant tab's Level odds panel (studies/quant/v18.json "odds"), from plain inputs (no I/O here).

Model: the price is a martingale, ln S a Brownian motion with drift -sigma^2/2 whose total standard deviation over the
plan's window is s = em / ref (the frozen plan's implied move in decimals; plan_sigma). The chance of reaching a level H before
the window ends is the first-passage probability (b = ln(H/S), m = -s^2/2):
    above:  Phi((m - b)/s) + (S/H) Phi((-b - m)/s)
    below:  Phi((b - m)/s) + (S/H) Phi((b + m)/s)
(e^(2 nu b / sigma^2) = e^-b = S/H for this drift.) For the two nearest levels not yet reached, first_hit gives three
chances that add to 1: the lower first, the upper first, neither by the end of the window (the same price and s).

In the cash session the window is what is left of it, and s the move today's own options price for that time.

Reality beside it, per level type, from graded sessions before the shown one: touched when the level lies between the
plan's price and the session's range, [min(ref, low), max(ref, high)] (index points; the futures trade overnight, so
a path from the plan's price to the cash range crosses every level in between); held = touched and the close stayed
on the plan's side. The range is the cash session's high and low (continuous), so no discrete-monitoring
(Broadie-Glasserman) shift applies.
"""
from __future__ import annotations

import math
from datetime import date, datetime
from typing import Optional, Sequence

from .. import marketcal, session_move
from . import stats

TYPES = (("ZG", "zg", "zero gamma"), ("CW", "cw", "call wall"), ("PW", "pw", "put wall"),
         ("Ab1", "ag", "largest |gamma| strike"))
STALE_S = 15 * 60                 # a live index price older than this is not used
SESSION_PART = 0.78               # of a close-to-close move, what is left at the open: the 68.27% point of the open-to-close move over
#                                   that of the close-to-close one, both over VIX, 2,006 sessions 2019-2026 (SPX 0.787, NDX 0.767)


def plan_sigma(p: dict) -> float:
    """The plan's move from its own price to the close, in decimals. A plan's expected move counts from the last cash close
    since 24 Dec 2026 (close_v1), and by 9:20 AM ET the night's part of it is behind: with all of it, a level one move from the
    open read 32% where 2,006 sessions touched it 18 to 20% of the time."""
    return p["em"] / p["ref"] * (SESSION_PART if p.get("em_def") == session_move.DEF else 1.0)


def age_s(at, now: datetime) -> Optional[float]:
    """Seconds since an ISO time; None when it is missing or not a time."""
    try:
        return now.timestamp() - datetime.fromisoformat(str(at)).timestamp()
    except (TypeError, ValueError):
        return None


def touch(S: float, H: float, s: float) -> Optional[float]:
    """First-passage chance that a martingale price from S reaches H within a window of total log sd s."""
    if not (S > 0 and H > 0 and s > 0) or not all(map(math.isfinite, (S, H, s))):
        return None
    b = math.log(H / S)
    if b == 0:
        return 1.0
    m = -s * s / 2
    if b > 0:
        p = stats.ncdf((m - b) / s) + (S / H) * stats.ncdf((-b - m) / s)
    else:
        p = stats.ncdf((b - m) / s) + (S / H) * stats.ncdf((b + m) / s)
    return min(1.0, max(0.0, p))


def first_hit(S: float, lower: float, upper: float, s: float) -> Optional[dict]:
    """The chances that the lower level is reached first, the upper one first, and neither within a window of total log sd s, for
    touch's price: Brownian motion with drift -s^2/2 between two barriers. In log distances d to the level, w between the two, a
    path that reaches it first weighs e^(-+d/2) times
        a short window   sum over k of +-G(|d + 2kw|), G(c) = e^(c/2) Phi((-c - s^2/2)/s) + e^(-c/2) Phi((-c + s^2/2)/s)   (images)
        a long one       its chance without an end, (S - L)/(U - L) for the upper, less the sine series of what is still to come
    Each runs out within a few terms on its side of s = w/2. Until 29 Dec 2026 this was the chance without an end alone, so
    minutes before the close two levels out of reach read about even chances."""
    if not (0 < lower < S < upper and s > 0) or not all(map(math.isfinite, (S, lower, upper, s))):
        return None
    dn, up, v = math.log(S / lower), math.log(upper / S), s * s
    w = dn + up

    def part(d: float, tilt: float, ever: float) -> float:
        if s <= w / 2:
            G = lambda c: math.exp(c / 2) * stats.ncdf((-c - v / 2) / s) + math.exp(-c / 2) * stats.ncdf((-c + v / 2) / s)
            return tilt * (G(d) + sum(G(2 * k * w + d) - G(2 * k * w - d) for k in range(1, 4)))
        to_come = 0.0
        for n in range(1, 9):
            a = n * math.pi / w
            rate = (a * a + 0.25) / 2
            to_come += a / w * math.sin(a * d) * math.exp(-rate * v) / rate
        return ever - tilt * to_come
    lo = min(max(part(dn, math.exp(dn / 2), (upper - S) / (upper - lower)), 0.0), touch(S, lower, s))
    hi = min(max(part(up, math.exp(-up / 2), (S - lower) / (upper - lower)), 0.0), touch(S, upper, s))
    return {"p_lower": lo, "p_upper": hi, "p_neither": max(0.0, 1.0 - lo - hi)}


def reached(level: float, ref: float, low: float, high: float) -> bool:
    return min(ref, low) <= level <= max(ref, high)


def graded(sess: dict) -> Optional[dict]:
    """(plan, outcome) of a graded session whose outcome has the cash range and close; else None."""
    p, o = sess.get("plan") or {}, sess.get("outcome") or {}
    if not (p.get("ref") and p.get("em") and o.get("high") and o.get("low") and o.get("close")):
        return None
    return {"plan": p, "outcome": o}


def record(sessions: Sequence[dict], before: str) -> dict:
    """Per level type over graded sessions dated before `before`: touch rate and P(hold | touched) with Wilson
    intervals, beside the model's average chance at the plan (calibration) and its Brier score."""
    rows = {k: [] for k, _, _ in TYPES}
    every = []                                     # the pooled row counts a price once per session (PW = Ab1 is common)
    used, roll = [], 0
    for sess in sessions:
        g = graded(sess)
        if not g or (sess.get("session") or g["plan"].get("session") or "") >= before:
            continue
        p, o = g["plan"], g["outcome"]
        used.append(p["session"])
        roll += marketcal.roll_week(date.fromisoformat(p["session"]))
        s = plan_sigma(p)
        prices = set()
        for key, pk, _ in TYPES:
            L = p.get(pk)
            if not L or L == p["ref"]:
                continue
            hit = reached(L, p["ref"], o["low"], o["high"])
            held = None
            if hit:
                held = o["close"] > L if p["ref"] > L else o["close"] < L
            row = {"p": touch(p["ref"], L, s), "hit": hit, "held": held}
            rows[key].append(row)
            if L not in prices:
                prices.add(L)
                every.append(row)
    out = {}
    for key, r in rows.items():
        n, k = len(r), sum(1 for x in r if x["hit"])
        h = [x["held"] for x in r if x["hit"]]
        out[key] = {"n": n, "touched": k, "rate": k / n if n else None, "ci": stats.wilson(k, n),
                    "model": sum(x["p"] for x in r) / n if n else None,
                    "brier": sum((x["p"] - x["hit"]) ** 2 for x in r) / n if n else None,
                    "held": sum(h), "hold_n": len(h), "hold_rate": sum(h) / len(h) if h else None,
                    "hold_ci": stats.wilson(sum(h), len(h))}
    n = len(every)
    return {"types": out, "sessions": len(used), "first": used[0] if used else None, "last": used[-1] if used else None,
            "roll_week_sessions": roll,
            "all": {"n": n, "touched": sum(x["hit"] for x in every),
                    "rate": sum(x["hit"] for x in every) / n if n else None,
                    "ci": stats.wilson(sum(x["hit"] for x in every), n),
                    "model": sum(x["p"] for x in every) / n if n else None,
                    "brier": sum((x["p"] - x["hit"]) ** 2 for x in every) / n if n else None}}


def move_left(rest: Optional[dict], t: float, cl: float) -> Optional[float]:
    """The move left to the close `cl` (unix s) at time t, in decimals, as today's own options priced it a moment ago:
    `rest` = {"points", "price", "asof"} (1 sigma to the close at asof), carried to t by the square root of the time
    left. None when there is none, or it is older than STALE_S or from after t."""
    try:
        at, s = datetime.fromisoformat(rest["asof"]).timestamp(), rest["points"] / rest["price"]
    except (TypeError, KeyError, ValueError, ZeroDivisionError):
        return None
    if not (0 < s < math.inf and 0 <= t - at <= STALE_S and t < cl):
        return None
    return s * math.sqrt((cl - t) / (cl - at))


def level_odds(sessions: Sequence[dict], now: datetime, index_now: Optional[dict], seen: Optional[dict],
               rest: Optional[dict] = None) -> dict:
    """The newest plan's levels as touch chances: before the open and after the close from the plan's price and its
    whole move; during the cash session from the index now and the move today's own options price for the time left
    (`rest`, move_left), or without them the plan's move by the share of the session left (v11, 23 Dec 2026: by the
    clock NQ's σ in the afternoon was about twice what the 0DTE options priced, and fewer levels were touched than
    it gave). `seen` = the index's range sampled so far
    in this session {"session", "low", "high", "since"}: a level inside [min(ref, low), max(ref, high)] is touched."""
    plans = [s for s in sessions if (s.get("plan") or {}).get("em") and (s.get("plan") or {}).get("ref")]
    if not plans:
        return {"status": "unavailable", "why": "no frozen plan yet"}
    sess = plans[-1]
    p, o = sess["plan"], sess.get("outcome") or {}
    d = date.fromisoformat(p["session"])
    op, cl = marketcal.rth_open_dt(d).timestamp(), marketcal.rth_close_dt(d).timestamp()
    t = now.timestamp()
    s_full = plan_sigma(p)
    S, s, mode, note, rng, quoted = p["ref"], s_full, "plan", None, None, None
    if graded(sess):
        mode, rng = "final", (o["low"], o["high"])
    elif op <= t < cl:
        price, at = (index_now or {}).get("price"), (index_now or {}).get("asof")
        age = age_s(at, now)
        fresh = price and age is not None and age <= STALE_S
        if fresh:
            quoted = move_left(rest, t, cl)
            S, s, mode = price, quoted or s_full * math.sqrt((cl - t) / (cl - op)), "live"
        else:
            note = "no index price in the last 15 minutes: the plan's pre-open odds"
        if seen and seen.get("session") == p["session"]:
            rng = (seen["low"], seen["high"])
    elif t >= cl:
        mode, note = "closed", "not graded yet: the plan's pre-open odds"
        if seen and seen.get("session") == p["session"]:
            rng = (seen["low"], seen["high"])
    levels = []
    for key, pk, name in TYPES:
        L = p.get(pk)
        if not L:
            continue
        hit = reached(L, p["ref"], *rng) if rng else False
        levels.append({"key": key, "name": name, "price": L, "dist": L - S, "dist_sigma": (L - S) / (S * s) if s > 0 else None,
                       "side": "above" if L > S else "below", "touched": hit,
                       "p": None if hit and mode != "final" else touch(S, L, s),
                       "p_plan": touch(p["ref"], L, s_full)})
    levels.sort(key=lambda x: abs(x["dist"]))
    open_ = [x for x in levels if not x["touched"] or mode == "final"]
    up = next((x for x in open_ if x["price"] > S), None)
    dn = next((x for x in open_ if x["price"] < S), None)
    first = first_hit(S, dn["price"], up["price"], s) if up and dn else None
    fh = {"upper": up["key"], "lower": dn["key"], **first} if first else None
    nearest = open_[0] if open_ else None
    return {"status": "ok", "session": p["session"], "asof": p["asof"], "mode": mode, "note": note, "price": S,
            "price_asof": (index_now or {}).get("asof") if mode == "live" else p["asof"],
            "s": s, "sigma_points": S * s, "s_from": "0dte" if quoted else "plan", "left": (cl - t) / (cl - op) if mode == "live" else None,
            "ref": p["ref"], "em": p["em"], "regime": p.get("regime"), "levels": levels, "first_hit": fh,
            "nearest": nearest["key"] if nearest else None,
            "range": {"low": rng[0], "high": rng[1], "since": (seen or {}).get("since") if mode != "final" else None,
                      "asof": sess.get("graded_at") if mode == "final" else (seen or {}).get("last")} if rng else None,
            "roll_week": marketcal.roll_week(d), "record": record(sessions, p["session"])}
