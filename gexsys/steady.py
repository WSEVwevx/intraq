"""A level stays where it is until it has to move. Two written rules:
  studies/wall_hold/v3.json   the call wall, the put wall and the strike with the most gamma, of every expiration and (the walls) of the first one
  studies/name_hold/v1.json   C1 to C7, P1 to P7 and Ab1 to Ab3, the first expiration's strongest places

gexsys/levels.py picks the strikes with the most gamma, each calculation for itself. Two strikes that are almost tied then take turns on
nothing (on 23 Dec 2026 the NQ call wall changed dozens of times in one session), and on the day they expire the gamma of every strike near
the money swings with each few points of price, so the small names were never still. Both rules ask for a strike that is clearly stronger and
stays so; they never invent one: a held level has gamma of its own, and the pick of the moment is saved with it (a wall's `top`, names["pick"]), so that
the pick and the hold can each be recounted (tools/verify_tradier.py).

The clocks run in the cash session only. Before it the walls follow v2 and the names are the plain pick, so the 9:30 plan and its paste, which the
running tests read, are made as before. Pure functions; gexsys/pipeline.py calls apply() and apply_names()."""
from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Iterable, Optional

from . import marketcal
from .ladder import band_width
from .levels import RANK0_N, RANK0_WINDOW
from .models import OptionType

VERSION = "wall_hold v3"
MARGIN = 0.05
KEEP = timedelta(hours=2)                     # how old the last calculation may be, as for the regime (gexsys/regime.py)
SETTLE = timedelta(minutes=15)                # a largest strike one step away moves the level once it has lasted this long
LEAD = timedelta(minutes=5)                   # and one further away once it has been clearly bigger for this long
CROSS = timedelta(minutes=15)                 # a wall price went through stays until price has been beyond it this long without a break ...
FAR = 0.0025                                  # ... or is this share of itself beyond it
GAP = timedelta(minutes=15)                   # with a longer hole before this calculation nobody knows what lasted: the clocks do not run
STEP = {"NDX": 10.0, "SPX": 5.0}              # the listed strike step near the money, index points; no step: nothing is held
LEVELS = (("call_wall", "call", True), ("put_wall", "put", False), ("abs_gamma", "abs", None))

NAMES = "name_hold v1"
TAU = 5.0                                     # minutes: how long a strike's share is looked back on, the older the less (weight exp(-age / TAU))
PASS = 0.15                                   # how much stronger a place has to be to take the name of another
LEAST = 1e-4                                  # a share smaller than this counts as none
NEAR = 0.045                                  # and one further from price than this is not carried on (the names stand within RANK0_WINDOW of it)


def side_of(by_strike: dict, side: str, spot: float, above: Optional[bool]) -> dict:
    """{strike: gamma, sign ignored} on the side of price where the level may sit (above None: anywhere)."""
    return {k: abs(v[side]) for k, v in by_strike.items()
            if v[side] != 0 and (above is None or (k >= spot if above else k <= spot))}


def strength(g: dict, k: float, step: float) -> float:
    """A strike's gamma with its direct neighbours': an ETF strike moves to the next index strike when the ETF's ratio
    to the index moves a point, and that must not look like lost gamma."""
    return sum(v for j, v in g.items() if abs(j - k) <= step + 1e-6)


def choose(g: dict, held: Optional[float], step: Optional[float]) -> Optional[float]:
    """The level: the held strike, or the strongest one (the first of a tie, as levels.summarize picks it)."""
    if not g:
        return None
    top = max(g, key=g.get)
    if held is None or not step or (h := strength(g, held, step)) <= 0:
        return top
    return top if abs(top - held) > step + 1e-6 and strength(g, top, step) > (1 + MARGIN) * h else held


def age_of(prev: Optional[dict], asof: datetime) -> Optional[timedelta]:
    """How old the last saved calculation is; None when it cannot hold anything: none, unreadable, newer than this one or older than KEEP."""
    try:
        age = asof - datetime.fromisoformat(prev["asof"])
    except (KeyError, TypeError, ValueError):
        return None
    return age if timedelta(0) <= age <= KEEP else None


def _clock(was: dict, key: str, asof: datetime, price: Optional[float] = None) -> tuple[str, timedelta]:
    """(since, for how long) a clock kept with the level before runs: from now when it has none, or when it is about another strike."""
    c = was.get(key) or {}
    since = c["since"] if c and price in (None, c.get("price")) else asof.isoformat()
    return since, asof - datetime.fromisoformat(since)


def hold(now: dict, was: Optional[dict], by_strike: dict, side: str, above: Optional[bool], spot: float, step: float, asof: datetime, live: bool) -> None:
    """One level: `now` is the pick of this calculation and is changed in place, `was` the same level of the calculation before. live: the clocks run."""
    g, top, k = side_of(by_strike, side, spot, above), now["price"], (was or {}).get("price")
    now["top"], near = top, lambda a, b: abs(a - b) <= step + 1e-6
    if k is not None and above is not None and (k < spot if above else k > spot):                              # price went through it
        g = side_of(by_strike, side, spot, None)
        since, lasted = _clock(was, "crossed", asof)
        if live and lasted < CROSS and abs(spot - k) <= FAR * k and strength(g, k, step) > 0:
            now["crossed"] = {"since": since}
        else:
            k = None
    elif k is not None:
        at = choose(g, k, step)
        if near(top, k) and top != k and at == k:                                                             # the one beside it is the largest
            since, lasted = _clock(was, "beside", asof, top)
            if lasted >= SETTLE:
                k = None
            else:
                now["beside"] = {"price": top, "since": since}
        elif at != k and live and strength(g, k, step) > 0:                                                    # another one is clearly bigger
            since, lasted = _clock(was, "lead", asof)
            if lasted >= LEAD:
                k = None
            else:
                now["lead"] = {"price": top, "since": since}
        else:
            k = at
    if k not in (None, top):
        v = by_strike[max((j for j in g if near(j, k)), key=g.get)]                                            # its gamma, in the slot it is in now
        now.update(price=k, value=abs(v[side]))
        if "oi" in now:
            now["oi"] = v[side + "_oi"]


def apply(summary: dict, by_strike: dict, asof: datetime, prev: Optional[dict]) -> None:
    """Hold the walls and the most-gamma strike."""
    spot, step = summary.get("ref_price"), STEP.get(summary.get("underlying"))
    if not step or summary.get("status") == "UNAVAILABLE":
        return
    age = age_of(prev, asof)
    live = age is not None and age <= GAP and marketcal.session_state(asof) == "RTH"
    for key, side, above in LEVELS:
        if summary.get(key):
            hold(summary[key], (prev or {}).get(key) if age is not None else None, by_strike, side, above, spot, step, asof, live)
    summary["wall_hold"] = VERSION


# ---------------------------------------------------------------- the first expiration's names
def of_expiry(rows: Iterable, expiration: str) -> dict:
    """{strike: call, put, net, abs, call_oi, put_oi} of one expiration, summed as engine.compute sums them all."""
    out: dict = {}
    for r in rows:
        c = r.contract
        if c.expiration.date().isoformat() != expiration[:10]:
            continue
        d, side = out.setdefault(c.level_strike, dict.fromkeys(("call", "put", "net", "abs", "call_oi", "put_oi"), 0.0)), "call" if c.option_type == OptionType.CALL else "put"
        d[side] += r.exposure
        d[side + "_oi"] += c.open_interest
        d["net"] += r.exposure
        d["abs"] += abs(r.exposure)
    return out


def averaged(was: dict, now: dict, minutes: float) -> dict:
    """{strike: share}: each share moved from what it was towards what it is now, the further the more time went by. was {}: as they are now."""
    a = math.exp(-minutes / TAU) if was else 0.0
    return {k: a * was.get(k, 0.0) + (1 - a) * now.get(k, 0.0) for k in {*was, *now}}


def places(g: dict, held: list, width: float) -> list:
    """{strike: strength} -> [[strike, strength, its strikes]]: the strongest first, one within a width of a place already taken adds to it, as in
    levels.ranked_levels. A strike that has a name goes before one that is not PASS stronger, so a place keeps its strike."""
    out: list = []
    for k, v in sorted(g.items(), key=lambda x: (-x[1] * (1 + PASS if x[0] in held else 1), x[0])):
        home = next((p for p in out if abs(p[0] - k) < width), None)
        if home:
            home[1] += v
            home[2].append(k)
        else:
            out.append([k, v, [k]])
    return out


def ordered(found: list, held: list) -> list:
    """The places in the order of their names: as they were, and one goes before another only when it is more than PASS stronger."""
    by = {p[0]: p for p in found}
    out = [by[k] for k in held if k in by]
    for p in sorted((p for p in found if p[0] not in held), key=lambda p: -p[1]):
        out.append(p)
    for i in range(1, len(out)):
        while i and out[i][1] > (1 + PASS) * out[i - 1][1]:
            out[i - 1], out[i] = out[i], out[i - 1]
            i -= 1
    return out


def apply_names(summary: dict, by: dict, asof: datetime, prev: Optional[dict]) -> None:
    """Hold C1 to C7, P1 to P7, Ab1 to Ab3 and the first expiration's own walls; by: its strikes (of_expiry). Each item keeps its gamma of now as `value`; its
    `share`, by which it is ranked and drawn, is the averaged one. summary["names"] keeps what the next calculation goes on from, the averages the names were
    made of, and the plain pick's strikes beside them."""
    n = (summary.get("extras") or {}).get("nearest") or {}
    spot, step, pick, exp = summary.get("ref_price"), STEP.get(summary.get("underlying")), n.get("ranked"), n.get("expiration")
    if not step or not pick or not exp or summary.get("status") == "UNAVAILABLE" or marketcal.session_state(asof) != "RTH":
        return
    age, old = age_of(prev, asof), {}
    total = {m: sum(abs(v[m]) for v in by.values()) for m in ("net", "abs")}
    if not total["net"]:
        return
    last = ((prev or {}).get("extras") or {}).get("nearest") or {}
    if age is not None and last.get("expiration") == exp:
        for key, side, above in LEVELS[:2]:
            if n.get(key):
                hold(n[key], last.get(key), by, side, above, spot, step, asof, age <= GAP)
        old = prev.get("names") or {}
        old = old if old.get("rule") == NAMES else {}
    width = old.get("width") or band_width(spot)                                  # the day's own: it must not change while price stands where the width does
    net, tot = ({k: round(v, 6) for k, v in averaged({x[0]: x[i] for x in old.get("shares") or []}, {k: v[m] / total[m] for k, v in by.items()},
                                                     age.total_seconds() / 60 if old else 0.0).items()} for i, m in ((1, "net"), (2, "abs")))
    kept = [k for k in sorted(tot) if abs(k - spot) <= NEAR * spot and max(abs(net[k]), tot[k]) >= LEAST]
    out = {}
    for side, m, sign, g in (("call", "net", 1, net), ("put", "net", -1, net), ("abs", "abs", 1, tot)):
        held = [x["price"] for x in (last.get("ranked") or {}).get(side) or []] if old else []
        found = ordered(places({k: sign * g[k] for k in kept if sign * g[k] > 0 and abs(k - spot) <= RANK0_WINDOW * spot}, held, width), held)
        got = [(p, sum(by[k][m] for k in p[2] if k in by)) for p in found]
        out[side] = [{"price": p[0], "value": v, "share": p[1]} for p, v in got if sign * v > 0][:RANK0_N[side]]       # its gamma of now has the name's sign
    summary["names"] = {"rule": NAMES, "width": width, "pick": {side: [x["price"] for x in v] for side, v in pick.items()},
                        "shares": [[k, net[k], tot[k]] for k in kept]}
    n["ranked"] = out


def plain(summary: dict) -> dict:
    """The summary as its calculation alone gives it, before anything was held: each wall at the largest strike, each name at the plain pick (prices only)."""
    pick = lambda x: x and {**x, "price": x.get("top", x["price"])}
    n, names = (summary.get("extras") or {}).get("nearest"), (summary.get("names") or {}).get("pick")
    out = {**summary, **{k: pick(summary.get(k)) for k, *_ in LEVELS}}
    if n:
        out["extras"] = {**summary["extras"], "nearest": {**n, **{k: pick(n.get(k)) for k, *_ in LEVELS[:2]},
                                                          **({"ranked": {side: [{"price": k} for k in v] for side, v in names.items()}} if names else {})}}
    return out
