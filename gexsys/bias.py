"""Daily bias: a transparent, rule-based reading of options positioning for the session.

NOT a forecast. Each factor is a widely used positioning heuristic with a fixed weight; the website
shows every factor, its score and its reason, so the result can be checked rather than trusted blindly.

Factors (score > 0 leans up, < 0 leans down)
  gamma side     price vs zero gamma in daily expected moves (sigma):  > +0.3 positive gamma (range day),
                 < -0.3 negative gamma (trend day), otherwise a pivot day. Sets the day TYPE, not direction.
  magnet         positive gamma: pull toward the absolute-gamma / largest +GEX strike   weight 1.0 (0.5 otherwise)
  charm          sign of dealer hedge flow from time decay: context only from the 2026-12-21 session (weight 0;
                 0.25 before, 1.0 before 2026-11-06). Index option books make this flow a dealer BUY almost
                 every day, so it is a standing tilt, not a daily signal: at weight 1.0 it alone turned nearly
                 every read Bullish (every graded call from 2026-10-21 to 11-06 was Bullish, 5 of 14 right),
                 and study bias v1 (studies/bias/v1.json, rule D2) found it pointing up on 17 of 17 NQ and 16 of
                 17 ES sessions (25 Nov to 18 Dec 2026). Each session keeps the weight in force on its day, so
                 a replay of a graded plan gives the bias that was recorded.
  walls          within 0.25 sigma under the call wall -0.5; within 0.25 sigma over the put wall +0.5
  vanna          hedge flow if IV eases (positive gamma) or rises (negative gamma)        weight 0.5
  0DTE max pain  late-day pull toward today's max pain when within one expected move      weight up to 0.5
Bias: score >= +0.75 bullish, <= -0.75 bearish, else neutral. Confidence from |score|; a pivot day is
always low confidence. In the session a new direction counts once it has lasted 15 minutes (lean, below): the score crosses
those lines on a few points of price, and on 23 Dec 2026 NQ's direction changed dozens of times, most of them undone in 10 minutes.
The 9:30 plan, the one that is graded, takes the score's own direction.

Path: from "now" (or the 09:30 open before the session) to a base-case close target, eased per day type,
plus a +/-1 sigma cone that widens with the square root of remaining time. Before the open it ends at the day's expected
move either side of the close that move is priced from, the Cockpit's expected range. In the session it ends at the move today's own options price for the time left (rest_of_day).
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Optional

from . import marketcal
from .mapping import round_to_tick
from .steady import KEEP, SETTLE     # a wall's own rule: a change counts once it has lasted, and an old reading holds nothing

OPEN = marketcal.RTH_OPEN


def _p(v) -> Optional[float]:
    return v.get("price") if isinstance(v, dict) else v


def _ahead(L: dict, key: str) -> Optional[float]:
    """The wall that lies ahead of price: the one shown, or, while price is through that one and it still waits (gexsys/steady.py), the largest
    strike on the right side, which takes over when it goes. In the prices of L: a mapped level has its index price beside it."""
    w = L.get(key)
    if not isinstance(w, dict) or not w.get("crossed") or w.get("top") is None:
        return _p(w)
    m = L.get("mapping") or {}
    return round_to_tick(w["top"] * m["factor"] + (m.get("offset") or 0.0), L["tick_size"]) if "src_price" in w else float(w["top"])


def _clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def session_window(now: datetime) -> tuple[datetime, datetime, datetime, bool]:
    """(session open, session close, path start, live?) for the current or next RTH session (ET)."""
    t = now.astimezone(marketcal.NY)
    d = t.date()
    if not marketcal.is_trading_day(d) or t.time() >= marketcal.rth_close(d):
        d += timedelta(days=1)
        while not marketcal.is_trading_day(d):
            d += timedelta(days=1)
    o = datetime.combine(d, OPEN, marketcal.NY)
    c = datetime.combine(d, marketcal.rth_close(d), marketcal.NY)
    live = o <= t < c
    return o, c, (t if live else o), live


CHARM_WEIGHT = 0.25                       # sessions before CHARM_CONTEXT_FROM
CHARM_CONTEXT_FROM = date(2026, 12, 21)   # study bias v1, D2: a standing tilt is listed as context, scored 0
CHARM_TILT = "not counted: it pointed up on 17 of 17 NQ and 16 of 17 ES sessions in study bias v1"


def charm_weight(day: date) -> float:
    """The charm factor's weight for a session (ET date): the model as it was on that day."""
    return 0.0 if day >= CHARM_CONTEXT_FROM else CHARM_WEIGHT


def rest_of_day(L: dict, day: date) -> Optional[float]:
    """The 1 sigma move from now to `day`'s close as its own expiration prices it (at-the-money IV and the time left:
    engine.expected_move), in the units of L's levels. None without a quoted chain expiring that day.
    The daily expected move is the whole day's, counted from the last close (gexsys/session_move.py; until 24 Dec 2026 it
    was the next session's in the session), so a clock share of it is not what is left of today."""
    x = L.get("expected_move") or {}
    v = x.get("one_sigma_points_fut") or x.get("one_sigma_points")
    if L.get("backup") or x.get("expiration") != day.isoformat() or not v or not math.isfinite(v) or v <= 0:
        return None                                      # the backup's IV is a VIX-family curve, not today's options
    return v


def lean(L: dict, now: datetime, prev: Optional[dict]) -> Optional[dict]:
    """The direction in force at this calculation, saved with it as "lean": {"bias", "session", and while the score says
    another one "beside": {"bias", "since"}}. prev: the last saved calculation of the same source. None outside the session."""
    b = compute({**L, "lean": None}, now) if L else None
    if not b or not b["session"]["live"]:
        return None
    says, day, was = b["says"], b["session"]["open"][:10], (prev or {}).get("lean") or {}
    if was.get("session") != day or says == was.get("bias") or not timedelta(0) <= now - datetime.fromisoformat(prev["asof"]) <= KEEP:
        return {"bias": says, "session": day}
    beside = was.get("beside") or {}
    since = beside["since"] if beside.get("bias") == says else now.isoformat()
    if now - datetime.fromisoformat(since) >= SETTLE:
        return {"bias": says, "session": day}
    return {"bias": was["bias"], "session": day, "beside": {"bias": says, "since": since}}


def compute(L: dict, now: datetime, step_min: int = 10) -> Optional[dict]:
    if not L or L.get("status") == "UNAVAILABLE":
        return None
    ex = L.get("extras") or {}
    em = ex.get("expected_move") or {}
    emd = em.get("daily_points_fut") or em.get("daily_points")
    ref = L.get("futures_equiv_of_ref") or L.get("ref_price")
    if not emd or not ref or emd <= 0:
        return None
    zg, cw, pw = _p(L.get("zero_gamma")), _ahead(L, "call_wall"), _ahead(L, "put_wall")
    shown = {"Call wall": _p(L.get("call_wall")), "Put wall": _p(L.get("put_wall"))}
    ag, mpos = _p(L.get("abs_gamma")), _p(L.get("max_positive"))
    g = ex.get("greeks") or {}
    o, c, start, live = session_window(now)
    factors: list[dict] = []

    def add(name: str, score: float, why: str, lean: Optional[int] = None):
        # lean: the factor's direction before its weight (+1 up, -1 down, 0 none), so a factor counted at 0 (charm from
        # 21 Dec 2026) still says which way it points for the studies
        lean = lean if lean is not None else (1 if score > 0 else -1 if score < 0 else 0)
        factors.append({"name": name, "score": round(score, 2), "why": why, "lean": lean})

    # ---- day type from the gamma side
    sig = (ref - zg) / emd if zg is not None else None
    if sig is None:
        side = {"POSITIVE": "positive", "NEGATIVE": "negative"}.get(L.get("regime"), "pivot")
    else:
        side = "positive" if sig > 0.3 else "negative" if sig < -0.3 else "pivot"
    # the words agree with the regime card (24 Dec 2026: "no clear regime" there, "positive gamma ... (range day)" here); the
    # score's own rule, the distance alone, is unchanged. No distances in the words: they come from a delayed price
    unclear = L.get("regime") == "INDETERMINATE" and side != "pivot"
    add("Gamma side", 0.0,
        ("price is %s zero gamma: " % ("above" if sig >= 0 else "below") if sig is not None and side != "pivot" else "")
        + ("the model names no clear regime, so the type of day is open" if unclear else
           {"positive": "positive gamma, modeled hedging leans against moves (range day)",
            "negative": "negative gamma, modeled hedging follows moves (trend day)",
            "pivot": "price is right at zero gamma, so the type of day depends on which side of it price holds"}[side]))

    # ---- directional factors
    magnet = ag if ag is not None and abs(ag - ref) <= emd else (mpos if mpos is not None and abs(mpos - ref) <= emd else None)
    if magnet is not None:
        w = 1.0 if side == "positive" else 0.5
        add("Magnet strike", w * _clip((magnet - ref) / (0.5 * emd)),
            f"the {'strike with the most gamma (all expirations)' if magnet == ag else 'largest +GEX strike'}, {magnet:,.2f}, is {'above' if magnet >= ref else 'below'} the price; "
            + ("full weight in positive gamma" if side == "positive" else "half weight outside positive gamma"))
    # the whole trade from now to the close, as on Levels. The rate of the moment, all there is in a snapshot from before 27 Dec 2026, does
    # not last a day when options end at 4 PM ET, and late in the session it can even have the other side (28 Dec 2026, NQ)
    whole = "charm_to_close_usd" in g
    flow, cwt = g.get("charm_to_close_usd" if whole else "charm_flow_usd_per_day"), charm_weight(o.date())
    if flow:
        add("Charm flow", (cwt if flow > 0 else -cwt) or 0.0,          # never -0.0
            f"time decay alone has modeled dealers {'buying' if flow > 0 else 'selling'} about ${abs(flow) / 1e6:,.0f}M of exposure {'by the close' if whole else 'a day'}; "
            + (CHARM_TILT if cwt == 0 else "it points the same way most days, so it only tips a close call"),
            lean=1 if flow > 0 else -1)
    elif whole and flow is None:
        add("Charm flow", 0.0, "not in the last 15 minutes: a strike at the price decides it")
    if cw is not None and 0 <= cw - ref < 0.25 * emd:
        add("Call wall overhead", -0.5, f"the {'' if cw == shown['Call wall'] else 'next '}call wall {cw:,.2f} is right above the price")
    if pw is not None and 0 <= ref - pw < 0.25 * emd:
        add("Put wall below", 0.5, f"the {'' if pw == shown['Put wall'] else 'next '}put wall {pw:,.2f} is right below the price")
    v = g.get("vanna_usd_per_vol_pt")
    if v:
        # hedge flow for IV +1pt is -v; positive gamma days usually see IV ease (flow +v), negative gamma days see it rise (flow -v)
        f = v if side == "positive" else (-v if side == "negative" else 0.0)
        if f:
            add("Vanna", 0.5 if f > 0 else -0.5,
                f"if implied vol {'eases' if side == 'positive' else 'rises'} (assumed for a {side}-gamma day), "
                f"dealers would {'buy' if f > 0 else 'sell'} to rebalance")
    near = ex.get("nearest") or {}
    mps = ex.get("max_pain") or []
    if near.get("label") == "0DTE" and mps and mps[0].get("price") is not None:
        mp = mps[0]["price"]
        if abs(mp - ref) <= emd:
            add("0DTE max pain", 0.5 * _clip((mp - ref) / (0.5 * emd)),
                f"today's max pain {mp:,.2f} is {'above' if mp >= ref else 'below'} the price")

    score = sum(f["score"] for f in factors)
    says = "Bullish" if score >= 0.75 else "Bearish" if score <= -0.75 else "Neutral"
    kept = L.get("lean") or {}
    bias = kept["bias"] if live and kept.get("session") == o.date().isoformat() else says
    conf = "Low" if side == "pivot" or bias != says or abs(score) < 1.25 else ("Medium" if abs(score) < 2.0 else "High")

    # ---- expected range and base-case close target
    if side == "positive":
        lo, hi = ref - 0.7 * emd, ref + 0.7 * emd
        if pw is not None and lo < pw < ref:
            lo = pw
        if cw is not None and ref < cw < hi:
            hi = cw
        target = magnet if magnet is not None else ref + _clip(score / 3) * 0.4 * emd
        day = "Range / mean reversion"
    elif side == "negative":
        lo = ref - emd * (1.2 if bias != "Bullish" else 0.8)
        hi = ref + emd * (1.2 if bias != "Bearish" else 0.8)
        target = ref + (0.8 * emd if bias == "Bullish" else -0.8 * emd if bias == "Bearish" else 0.0)
        day = "Trend / expansion"
    else:
        lo, hi = ref - 0.9 * emd, ref + 0.9 * emd
        target = zg if zg is not None else ref
        day = "Pivot around zero gamma"
    # the base case must agree with the stated bias: a bullish read never draws a falling path, and vice versa
    way = 1 if bias == "Bullish" else -1 if bias == "Bearish" else 0
    if way and (target - ref) * way <= 0:
        target = ref + way * min(abs(score) / 3.0, 1.0) * 0.4 * emd
    target = min(max(target, lo), hi)

    # ---- illustrative path and cone over the session
    total = (c - o).total_seconds() / 60.0
    m0 = (start - o).total_seconds() / 60.0
    span = max(1.0, total - m0)
    rest = rest_of_day(L, c.date()) if live else None
    if rest:                                       # the base case never lies beyond what is priced for the time left
        target = min(max(target, ref - rest), ref + rest)
    # one expected range on every page: around the price it stood a few points off the Cockpit's here (24 Dec 2026)
    close = em.get("anchor_fut") if em.get("daily_points_fut") else em.get("anchor")
    mid = close if close and not live and em.get("anchor_label") == "last close" else ref
    path, cone = [], []
    m = m0
    while True:
        u = (m - m0) / span
        if side == "positive":
            e = u * u * (3 - 2 * u)                 # smooth drift that settles on the magnet into the close
        elif side == "negative":
            e = u ** 1.5                            # slow start, accelerating move
        else:
            e = 1 - (1 - u) ** 2                    # quick test of zero gamma, then holds
        path.append([round(m), round(ref + (target - ref) * e, 2)])
        w = rest * math.sqrt(max(0.0, m - m0) / span) if rest else emd * math.sqrt(max(0.0, m - m0) / total)
        cone.append([round(m), round(mid - w, 2), round(mid + w, 2)])
        if m >= total:
            break
        m = min(total, m + step_min)

    lead = {"Bullish": "leans higher", "Bearish": "leans lower", "Neutral": "has no clear direction"}[bias]
    summary = (f"{'No clear regime' if unclear else day}. Positioning {lead} ({conf.lower()} confidence): base case {target:,.2f} by the close, "
               f"expected range {lo:,.2f} to {hi:,.2f}.")
    if side == "pivot" and zg is not None:
        summary += f" The model turns positive above {zg:,.2f} and negative below it."
    return {"bias": bias, "says": says, "says_since": (kept.get("beside") or {}).get("since") if bias != says else None,
            "confidence": conf, "score": round(score, 2), "day_type": day, "side": side,
            "sigma_from_zero_gamma": None if sig is None else round(sig, 2), "target": round(target, 2),
            "range": [round(lo, 2), round(hi, 2)], "ref": ref, "expected_move": emd, "factors": factors,
            "summary": summary, "session": {"open": o.isoformat(), "close": c.isoformat(), "live": live,
                                             "minutes": round(total), "start_minute": round(m0)},
            "path": path, "cone": cone, "cone_from": "0dte" if rest else "daily", "cone_mid": mid,
            "levels": {k: v for k, v in (*shown.items(), ("Zero gamma", zg), ("Abs gamma", ag),
                                         ("Max pain 0DTE", mps[0]["price"] if near.get("label") == "0DTE" and mps else None))
                       if v is not None}}
