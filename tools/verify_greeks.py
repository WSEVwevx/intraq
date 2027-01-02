"""Vanna, charm, the charm clock and the reaction counts, recounted with separate code (until 29 Dec 2026 nothing recounted them).

    python tools/verify_greeks.py [--market NQ|ES|both] [--base <folder holding snapshots/, tradier_raw/, quant/, ledger/>]
                                  [--url http://127.0.0.1:8765 | --no-app] [--no-counts] [--day 20261228 --at 0935,1100] [--any-age] [--pastes 2]

Written from docs/METHODOLOGY.md (4e, "Second-order exposures", "Reaction counts"). It shares only raw input with the app:
  chain    Tradier's saved answers of the pass, made into contracts by tools/verify_tradier.py (a recount's code, not the app's);
           each contract's vanna and charm come from this file's own formulas and, beside them, from differences of its own
           option price. Per market: the newest pass, as the running app answers it (without the app, as it was saved), and, when
           that one's clock has fewer than FULL times left, the newest that has them (about 2:30 PM ET); with --day and --at the
           first saved pass at or after each ET time.
  counts   the free 5-minute futures candles this PC keeps (quant/contract-bars-<M>.json), for those that never came or came late the
           ones made of its own feed (quant/own-bars-<M>.json, each with when it was made and replaced), and the levels saved with each
           calculation: the newest counts (snapshots/stats-<M>-TRADIER.json) and the candle they begin at, the app's answer, and the
           counts in every paste kept of the last --pastes ledger days that says when they were made ("counted"). Levels saved in
           another contract's prices than the candles of their time are not used (other_contract).

Tolerances, written down on 29 Dec 2026 before the first run on real data:
  formulas          the closed form and the differences of the price: 1e-5 of the sum without its signs. The steps are 0.2% of a
                    standard deviation, of the volatility and of the time. What a central difference leaves out was up to 6e-6 on whole
                    chains; one option alone can be 2e-5 apart (a put 2% below the price with 6.5 hours left).
  reference price   0.01 index points, verify_tradier's own limit; further off, the chain differs and nothing below means anything.
  vanna, charm      0.01% (1e-4) of the same sum without its signs, as calls and puts nearly cancel. The two rebuilt chains agree on
                    net gamma to better than that; the smallest known slip, an expiry's own forward for the set rate, is larger
                    and must not pass.
  the clock         its times and its number of contracts exact; net gamma and the flow per hour as vanna and charm, at the close
                    - 1 min ten times that (an at-the-money option is then 1 to 6 index points wide, so a hundredth of a point
                    shows); zero gamma within 0.25 points, a futures tick; a level's strength within twice the sums' limit, being one
                    sum over another; each wall exact, given the one before it, unless the 5% lead is met to within that limit;
                    the pin candidate exact, unless two strikes are that close.
  counts            touches, held and the median bounce exact (0.05 points, their rounding). A touch whose hour ended less than 15
                    minutes before the count may be in it or not: Yahoo runs 10 minutes late and goes on filling a candle after
                    the next has begun. The first candle and its time exact.
  in the paste      vanna and charm in $M to one decimal, the counts as counted.
A difference beyond a limit is a finding, not a reason to widen it. The first run, 29 Dec 2026: the app counted on Yahoo's answer of
the moment, five dates of candles, and NQ's counts from 12:30 to 1:30 AM ET lacked touches of the evening before, which that answer
had left out. Since then it counts on the candles this PC keeps, over 12 days, and says when and from which candle. Counts from
before say neither: they are named as not checked.
Prints one line per check and "ALL MATCH", with what could not be checked named beside it; exit 1 on a mismatch. A pass made before
verify_tradier's RULES_SINCE is a SKIP (tools/replay_recount.py --check greeks makes it again on today's code); no pass at all is
"NOTHING TO CHECK".
"""
from __future__ import annotations

import argparse
import bisect
import functools
import gzip
import json
import math
import os
import re
import statistics
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gexsys import marketcal  # noqa: E402  the exchange calendar only
from tools import levels_recount as hold  # noqa: E402
from tools import verify_tradier as chain  # noqa: E402

YEAR, NY = 365.0 * 86400, marketcal.NY
TOL_FORMULA, TOL_REF, TOL_SUM, TOL_LAST, TOL_ZG = 1e-5, 0.01, 1e-4, 1e-3, 0.25
STEP = 2e-3                                             # of a standard deviation, of the volatility, of the time
WIDTHS = (1, 2, 2.5, 5, 10, 20, 25, 40, 50, 100, 200, 250, 500)
KINDS = ("C1", "P1", "Ab1", "flip", "ZG", "CW", "PW")
NEAR, BEYOND, HOUR, GAP, ENOUGH, UNFINISHED = 0.0002, 0.0005, 12, 6, 6, 900      # the reaction counts' rule (in candles), and Yahoo's delay (s)
UTC = timezone.utc
LATER = 120.0                                           # a calculation takes seconds, from its time to its counts
BACK = 12 * 86400.0                                     # the counts' levels: of the calculations of the last 12 days
FULL = 4                                                # a clock with this many times left has the half hour, a full hour, close - 15 and - 1 min


# ---------------------------------------------------------------- one option: its price, vanna and charm

def price(call: bool, s, k, t, b, r, v) -> float:
    """A European option on the forward s x e^(bt), discounted at r."""
    f, sd, w = s * math.exp(b * t), v * math.sqrt(t), 1.0 if call else -1.0
    d = math.log(f / k) / sd + 0.5 * sd
    return w * math.exp(-r * t) * (f * chain.ncdf(w * d) - k * chain.ncdf(w * (d - sd)))


def closed(call: bool, s, k, t, b, r, v) -> tuple:
    """(vanna, charm): the change of the delta e^((b-r)t) N(d) per 1.00 of volatility, and per year that passes, from the derivatives
    of d = ln(s/k)/(v sqrt t) + b sqrt(t)/v + v sqrt(t)/2."""
    x, root, out = math.log(s / k), math.sqrt(t), math.exp((b - r) * t)
    d = (x + b * t) / (v * root) + 0.5 * v * root
    bell = math.exp(-0.5 * d * d) / math.sqrt(2.0 * math.pi)
    by_vol = 0.5 * root - (x + b * t) / (v * v * root)
    by_time = -x / (2.0 * v * t * root) + b / (2.0 * v * root) + v / (4.0 * root)
    held = chain.ncdf(d) if call else chain.ncdf(d) - 1.0
    return out * bell * by_vol, -out * ((b - r) * held + bell * by_time)


def differences(call: bool, s, k, t, b, r, v) -> tuple:
    """The same two from the option's price alone: its change over a small step of the price and of the volatility, or of the time."""
    h, dv, dt = STEP * s * v * math.sqrt(t), STEP * v, STEP * t
    delta = lambda t, v: (price(call, s + h, k, t, b, r, v) - price(call, s - h, k, t, b, r, v)) / (2 * h)
    return (delta(t, v + dv) - delta(t, v - dv)) / (2 * dv), -(delta(t + dt, v) - delta(t - dt, v)) / (2 * dt)


# ---------------------------------------------------------------- the whole chain

def size(x: dict) -> float:
    """Modeled dealers hold the calls and are short the puts."""
    return (1.0 if x["call"] else -1.0) * x["oi"] * x["m"]


def summed(each: list) -> tuple:
    """(the sum, the same without signs)"""
    return math.fsum(each), math.fsum(map(abs, each))


def second_order(use: list, ref: float) -> dict:
    """{"vanna": dollars of delta per +1 vol point, "charm": per calendar day}, each (sum, without signs, sum by differences). As
    METHODOLOGY has them: the set rate, the set yield of the contract's own product."""
    got: dict = {"vanna": ([], []), "charm": ([], [])}
    r = chain.rate()
    for x in use:
        w = size(x) * ref
        for i, how in enumerate((closed, differences)):
            v, c = how(x["call"], ref, x["k"], x["t"], r - chain.div(x["sym"]), r, x["iv"])
            got["vanna"][i].append(w * v * 0.01)
            got["charm"][i].append(w * c / 365.0)
    return {k: (*summed(a), math.fsum(b)) for k, (a, b) in got.items()}


def times(asof: datetime) -> list:
    """The clock's times (4e): 30 minutes on, each full hour after that, 15 minutes and 1 minute before the close; before the open
    counted from the open. None from a minute before the close on, or without a cash session."""
    day = asof.astimezone(NY).date()
    if not marketcal.is_trading_day(day):
        return []
    opens, close = marketcal.rth_open_dt(day), marketcal.rth_close_dt(day)
    begin, late, last = max(asof, opens), close - timedelta(minutes=15), close - timedelta(minutes=1)
    if asof >= last:
        return []
    first = begin + timedelta(minutes=30)
    hours = [opens.replace(hour=h, minute=0) for h in range(opens.hour + 1, close.hour + 1)]
    return [t for t in [first, *(h for h in hours if h > first)] if t < late] + [t for t in (late, last) if t > begin]


def aged(use: list, at: datetime) -> list:
    """The contracts still alive at a later time, each with the years left (at least a minute) and its own carry and discount
    shortened to them: [(contract, t, c, df)]."""
    out = []
    for x in use:
        left = (x["exp"] - at).total_seconds() / YEAR
        if left > 0:
            part = left / x["t"]
            out.append((x, max(left, 60.0 / YEAR), x["fit"]["c"] ** part, x["fit"]["df"] ** part))
    return out


def gamma_dollars(alive: list, p: float) -> list:
    """Each contract's modeled gamma, dollars for a 1% move, at the price p."""
    out = []
    for x, t, c, df in alive:
        sd = x["iv"] * math.sqrt(t)
        d = math.log(c * p / x["k"]) / sd + 0.5 * sd
        out.append(size(x) * df * c * math.exp(-0.5 * d * d) / (math.sqrt(2.0 * math.pi) * sd) * p * 0.01)
    return out


def crossing(alive: list, ref: float):
    """Zero gamma: where the sum changes side on the 201 prices 5% either way, a straight line between two of them, the nearest to
    ref. The prices are tried from ref outwards."""
    line = []
    for x, t, c, df in alive:
        sd = x["iv"] * math.sqrt(t)
        line.append((size(x) * df * c / sd, 1.0 / sd, math.log(c / x["k"]) / sd + 0.5 * sd))
    seen: dict = {}

    def at(i):
        p = ref * (1.0 + 0.0005 * i)
        if i not in seen:
            z = math.log(p)
            seen[i] = p * sum(a * math.exp(-0.5 * (z * u + g) ** 2) for a, u, g in line)
        return p, seen[i]
    for i in range(100):
        found = []
        for (p, a), (q, b) in ((at(i), at(i + 1)), (at(-i), at(-i - 1))):
            if a == 0:
                found.append(p)
            elif b == 0 or a * b < 0:
                found.append(p + (q - p) * a / (a - b))
        if found:
            return min(found, key=lambda z: abs(z - ref))
    return None


def width(s: float) -> float:
    """A level's band: the listed width that cuts 7% of the price into the number of rows nearest to 60."""
    return min(WIDTHS, key=lambda w: abs(0.07 * s / w - 60))


def by_slot(alive: list, gamma: list) -> dict:
    """{strike: [calls, puts]}"""
    out: dict = {}
    for (x, *_), g in zip(alive, gamma):
        out.setdefault(x["slot"], [0.0, 0.0])[0 if x["call"] else 1] += g
    return out


def walls_allowed(sides: dict, was, step: float, tol: float) -> set:
    """The strikes a wall may stand at: the largest, or the one it was at until another more than a step away has over 5% more, each
    counted with its neighbours. A decision within tol may go either way."""
    if not sides:
        return {None}
    top = max(sides.values())
    first = {k for k, v in sides.items() if v >= top * (1 - 2 * tol)}
    gather = lambda k: math.fsum(v for j, v in sides.items() if abs(j - k) < step + 0.01)
    if was is None or gather(was) == 0:
        return first
    out = set()
    for k in first:
        lead = gather(k) / gather(was) - 1.0 - hold.HOLD_MARGIN if abs(k - was) > step + 0.01 else -1.0
        out |= {k, was} if abs(lead) <= 3 * tol else {k} if lead > 0 else {was}
    return out


def clock(use: list, ref: float, asof: datetime, levels: dict, sigma, index: str) -> dict:
    """The charm clock: the same contracts later today, the price, the volatilities and the open interest held. levels: the strikes
    the app follows; sigma: its expected move of the day, for the pin candidate."""
    w, out, pin = width(ref), [], None

    def strength(alive, gamma):
        return {n: math.fsum(abs(g) for (x, *_), g in zip(alive, gamma) if abs(x["slot"] - k) < w / 2) for n, k in levels.items()}
    now = aged(use, asof)
    first = strength(now, gamma_dollars(now, ref))
    hs = times(asof)
    for h in hs:
        alive = aged(use, h)
        gamma = gamma_dollars(alive, ref)
        flow, steps = [], []
        for x, t, c, df in alive:
            a = (x["call"], ref, x["k"], t, math.log(c) / t, -math.log(df) / t, x["iv"])
            for each, how in ((flow, closed), (steps, differences)):
                each.append(size(x) * ref * how(*a)[1] / (365.0 * 24.0))
        slots, then = by_slot(alive, gamma), strength(alive, gamma)
        out.append({"t": h, "contracts": len(alive), "net": summed(gamma), "flow": (*summed(flow), math.fsum(steps)), "zero_gamma": crossing(alive, ref),
                    "call_wall": {k: abs(v[0]) for k, v in slots.items() if k >= ref and v[0]}, "put_wall": {k: abs(v[1]) for k, v in slots.items() if k <= ref and v[1]},
                    "levels": {n: then[n] / first[n] - 1.0 if first[n] else None for n in levels}, "last": h == hs[-1]})
        near = {k: abs(v[0] + v[1]) for k, v in slots.items() if sigma and abs(k - ref) <= 0.5 * sigma}
        if near and h == marketcal.rth_close_dt(h.astimezone(NY).date()) - timedelta(minutes=15):
            pin = {k for k, v in near.items() if v >= max(near.values()) * (1 - 2 * TOL_SUM)}
    return {"horizons": out, "pin": pin, "step": hold.HOLD_STEP[index]}


def compare_chain(app: dict, mine: dict) -> list:
    """[(name, ok, text)]: a saved pass or an app's answer against the recount. The texts give relative differences only."""
    ref, use, asof = mine["ref"], mine["use"], datetime.fromisoformat(app["asof"])
    out = [("reference", abs(app["ref_price"] - ref) <= TOL_REF, f"{app['ref_price'] - ref:+.4f} index points, {len(use)} contracts")]
    greeks, two = (app.get("extras") or {}).get("greeks") or {}, second_order(use, ref)
    for name, key in (("vanna", "vanna_usd_per_vol_pt"), ("charm", "charm_usd_per_day")):
        total, plain, steps = two[name]
        out.append((f"{name} formula", abs(total - steps) <= TOL_FORMULA * plain, f"closed form and price differences {abs(total - steps) / plain:.1e} apart"))
        a = greeks.get(key)
        out.append((name, a is not None and abs(a - total) <= TOL_SUM * plain,
                    "the app has none" if a is None else f"{(a - total) / plain:+.1e} of the sum without signs, {(a - total) / abs(total) if total else 0.0:+.1e} of the number shown"))
    if "charm_flow_usd_per_day" in greeks:
        out.append(("charm's hedge", greeks["charm_flow_usd_per_day"] == -greeks.get("charm_usd_per_day", math.nan), "minus the charm"))
    ck, hs = app.get("clock") or {}, times(asof)
    if ck.get("status") != "ok" or not hs:
        out.append(("clock", (ck.get("status") == "ok") == bool(hs), f"none: {ck.get('reason')}" if not hs else f"the app has none ({ck.get('reason')}), the day has {len(hs)} times left"))
        return out
    sigma = ((app.get("extras") or {}).get("expected_move") or {}).get("daily_points")
    start = {n: w["top"] for n, w in (("CW", app.get("call_wall") or {}), ("PW", app.get("put_wall") or {})) if w.get("crossed")}      # price is through it: the largest on its side
    return out + compare_clock(ck, clock(use, ref, asof, ck.get("levels_at") or {}, sigma, app["underlying"]), start)


def compare_clock(ck: dict, mine: dict, start: dict = {}) -> list:
    """The clock's numbers, one line for each kind of them: the furthest one off."""
    hs, theirs = mine["horizons"], ck["horizons"]
    same = [datetime.fromisoformat(h["t"]) for h in theirs] == [h["t"] for h in hs]
    out = [("clock times", same, f"{len(theirs)}, to {hs[-1]['t'].astimezone(NY):%I:%M %p} ET")]
    if not same:
        return out
    both, limit, et = list(zip(theirs, hs)), lambda h: TOL_LAST if h["last"] else TOL_SUM, lambda h: f"{h['t'].astimezone(NY):%I:%M %p}"
    out.append(("clock contracts", all(a["contracts"] == h["contracts"] for a, h in both), f"{hs[0]['contracts']} to {hs[-1]['contracts']}"))
    for name, key, of in (("clock net gamma", "net", "net"), ("clock flow", "flow_per_hour", "flow")):
        off = [(a[key] - h[of][0]) / h[of][1] if h[of][1] else 0.0 for a, h in both]
        out.append((name, all(abs(d) <= limit(h) for d, h in zip(off, hs)), f"{max(map(abs, off[:-1]), default=0.0):.1e} of the sum without signs at most, {abs(off[-1]):.1e} in the last minute"))
    apart = [abs(h["flow"][0] - h["flow"][2]) / h["flow"][1] if h["flow"][1] else 0.0 for h in hs]
    out.append(("clock formula", max(apart) <= TOL_FORMULA, f"closed form and price differences {max(apart):.1e} apart at most"))
    zg = [(a["zero_gamma"], h["zero_gamma"]) for a, h in both]
    out.append(("clock zero gamma", all((a is None and b is None) or (None not in (a, b) and abs(a - b) <= TOL_ZG) for a, b in zg),
                f"{max((abs(a - b) for a, b in zg if None not in (a, b)), default=0.0):.4f} index points at most, {sum(a is None for a, _ in zg)} without"))
    for key, name in (("call_wall", "CW"), ("put_wall", "PW")):
        was, bad = start.get(name, (ck.get("levels_at") or {}).get(name)), []
        for a, h in both:
            if a[key] not in walls_allowed(h[key], was, mine["step"], limit(h)):
                bad.append(et(h))
            was = a[key]
        out.append((f"clock {key.replace('_', ' ')}", not bad, f"right at {len(hs) - len(bad)} of {len(hs)} times" + (f", not at {', '.join(bad)} ET" if bad else "")))
    off, bad = 0.0, []
    for a, h in both:
        for n in {*a["levels"], *h["levels"]}:
            x, y = a["levels"].get(n), h["levels"].get(n)
            if (x is None) != (y is None) or (x is not None and abs(x - y) > 2 * limit(h) * (1 + y)):
                bad.append(f"{n} {et(h)}")
            elif x is not None and y > -1:
                off = max(off, abs(x - y) / (1 + y))
    out.append(("clock strengths", not bad, f"{len(ck.get('levels_at') or {})} levels, {off:.1e} at most" + (f", not {', '.join(bad[:6])}" if bad else "")))
    pin = ck.get("pin_candidate")
    out.append(("clock pin", pin is None if mine["pin"] is None else pin in mine["pin"], "none" if pin is None else "the strike with the most net gamma"))
    return out


# ---------------------------------------------------------------- the reaction counts

def levels_of(s: dict) -> dict:
    """The seven counted levels of a saved calculation, index prices."""
    price_of = lambda v: v.get("price") if isinstance(v, dict) else v
    near = (s.get("extras") or {}).get("nearest") or {}
    rank = near.get("ranked") or near.get("ranked_etf") or {}
    first = lambda side: price_of((rank.get(side) or [None])[0])
    got = {"C1": first("call"), "P1": first("put"), "Ab1": first("abs"), "flip": price_of(near.get("zero_gamma")), "ZG": price_of(s.get("zero_gamma")),
           "CW": price_of(s.get("call_wall")), "PW": price_of(s.get("put_wall"))}
    return {k: v for k, v in got.items() if v is not None}


def other_contract(m: dict, at: datetime) -> bool:
    """This mapping's words name a contract (NQZ6, NQH27) that is not the calendar's at that time, whose candles are kept: until
    18 Dec 2026, 9:30 AM ET the levels stayed in December's prices, 1% under March's candles."""
    named = re.search(r"\b(NQ|ES)([HMUZ])\d?(\d)\b", m.get("futures_ref_mode") or "")
    return bool(named) and "".join(named.groups()) != marketcal.chart_contract(named[1], at)


def saved_levels(folder: Path, since: datetime) -> list:
    """[(its time, when its file was here, {level: futures price})] of every usable calculation saved since, oldest first, each priced
    by the futures mapping saved with it; without one no levels. Those in another contract's prices are left out."""
    out = []
    for day in sorted(d for d in os.listdir(folder) if d.isdigit() and d >= f"{since.astimezone(UTC):%Y%m%d}"):
        for e in os.scandir(folder / day):
            if not e.name.endswith(".json") or e.name.endswith(".chain.json"):
                continue
            try:
                s = json.loads(Path(e.path).read_text(encoding="utf-8"))
                at, m = datetime.fromisoformat(s["asof"]), s.get("futures_map") or {}
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if s.get("status") != "UNAVAILABLE" and not other_contract(m, at):
                out.append((at.timestamp(), e.stat().st_mtime, {k: v * m["factor"] + (m.get("offset") or 0.0) for k, v in levels_of(s).items()} if m.get("factor") else {}))
    return sorted(out, key=lambda x: x[0])


def known_at(saved: list, at: float) -> list:
    """The calculations a count at `at` could read: of the 12 days before it, their files here by then."""
    return [x for x in saved if at - BACK <= x[0] <= at and x[1] <= at + 5]


def begins(bars: list, saved: list, at: float):
    """The time of the first candle that has a level and a candle before it."""
    first = min((x[0] for x in known_at(saved, at)), default=math.inf)
    return next((b[0] for b in bars[1:] if first <= b[0] <= at), None)


def reactions(bars: list, saved: list, at: float) -> dict:
    """{level: [(settled, held, how far back)]}: every touch on the candles begun by `at` that a count then could judge (docs/METHODOLOGY.md,
    Reaction counts). settled: its hour ended before the candles that may have been unfinished then."""
    known, bars = known_at(saved, at), [b for b in bars if b[0] <= at]
    stamps, out = [x[0] for x in known], {}
    in_force = [known[i - 1][2] if (i := bisect.bisect_right(stamps, b[0])) else {} for b in bars]
    for kind in KINDS:
        n, rows = 1, []
        while n < len(bars):
            level = in_force[n].get(kind)
            if level is None or bars[n][3] > level * (1 + NEAR) or bars[n][2] < level * (1 - NEAR):
                n += 1
                continue
            hour, above = bars[n + 1:n + 1 + HOUR], bars[n - 1][4] >= level              # above: price stood there and came down to it
            through = [b for b in hour if (b[4] < level * (1 - BEYOND) if above else b[4] > level * (1 + BEYOND))]
            back = max(((b[2] - level) if above else (level - b[3]) for b in hour), default=None)
            settled = len(hour) == HOUR and hour[-1][0] + 300 <= at - UNFINISHED
            if settled or len(hour) >= ENOUGH - UNFINISHED // 300:          # the app may have had up to three candles more than this PC kept
                rows.append((settled, not through, back))
            n += GAP
        if rows:
            out[kind] = rows
    return out


def as_of(bars: list, own: list, at: float) -> list:
    """The candles a count made at `at` had: the free ones, and in the place of one that was not there yet the PC's own, from when it was made
    until the free one took its place. A count reads its candles within LATER seconds of its own time, and there is one an hour."""
    then = {b[0]: b[:6] for b in own if b[6] <= at + LATER and (b[7] is None or b[7] > at + LATER)}
    return sorted([b for b in bars if b[0] not in then] + list(then.values()))


def fits(app: dict, rows: list) -> bool:
    """Do these touches make the app's {n, held, bounce} of one level? The settled ones must all be in it, the others may be."""
    settled, more = [r for r in rows if r[0]], sum(not r[0] for r in rows)
    n, held, bounce = app.get("n", 0), app.get("held", 0), app.get("bounce")
    kept = [r[2] for r in settled if r[1]]
    extra_n, extra_held = n - len(settled), held - len(kept)
    if not 0 <= extra_n <= more or not 0 <= extra_held <= extra_n:
        return False
    if not held or bounce is None:
        return not held and bounce is None
    low, high = (statistics.median(kept + [end] * extra_held) for end in (-math.inf, math.inf))
    return low - 0.0501 <= bounce <= high + 0.0501


def counts_fit(app: dict, mine: dict) -> tuple:
    """(every level fits, the levels that do not, the touches of the recount, how many of them are not settled). mine: reactions()."""
    wrong = [k for k in KINDS if not fits(app.get(k) or {}, mine.get(k) or [])] + sorted(set(app) - set(KINDS))
    every = [r for rows in mine.values() for r in rows]
    return not wrong, wrong, len(every), sum(not r[0] for r in every)


def token(text: str, name: str):
    """One field of a paste."""
    return next((f[len(name) + 1:] for f in text.strip().split(";") if f.startswith(name + "=")), None)


def counts_in(text: str) -> dict | None:
    """The paste's S field: level:touches:held:median bounce, a comma between levels."""
    s = token(text, "S")
    if s is None:
        return None
    rows = [x.split(":") for x in s.split(",") if x]
    return {k: {"n": int(n), "held": int(h), "bounce": float(b) if b else None} for k, n, h, b in rows}


# ---------------------------------------------------------------- what is there to check

def answers(url: str) -> dict:
    """{market: the running app's Tradier result, as /api/all has it}, {} without an app."""
    try:
        with urllib.request.urlopen(url + "/api/all", timeout=60) as r:
            got = json.loads(r.read())
    except (OSError, ValueError):
        return {}
    return {w["market"]: w["result"] for w in got.get("workers") or [] if ((w.get("result") or {}).get("summary") or {}).get("chain") == "tradier"}


def saved_at(folder: Path, day: str, at: list) -> list:
    """The first saved pass at or after each ET time ("0935") of a day."""
    out = []
    for hm in at:
        t = datetime.strptime(day + hm, "%Y%m%d%H%M").replace(tzinfo=NY).astimezone(UTC)
        where = folder / f"{t:%Y%m%d}"
        names = sorted(f for f in os.listdir(where) if f.endswith(".json") and not f.endswith(".chain.json") and f[:6] >= f"{t:%H%M%S}")
        out += [json.loads((where / f).read_text(encoding="utf-8")) for f in names[:1]]
    return out


def whole_clock(s: dict) -> bool:
    """A usable cash-session calculation with enough of the day left for a clock by the hour. Until 29 Dec 2026 the newest one with any
    clock was taken: after the close that was 3:58 PM's, one minute long, and an hour's slip or a wrong pin passed."""
    asof = datetime.fromisoformat(s["asof"])
    return s.get("status") != "UNAVAILABLE" and s.get("capture") != "cloud" and marketcal.session_state(asof) == "RTH" and len(times(asof)) >= FULL


def newest_with_clock(folder: Path) -> dict | None:
    for day in sorted((d for d in os.listdir(folder) if d.isdigit()), reverse=True)[:12]:
        for f in sorted((f for f in os.listdir(folder / day) if f.endswith(".json") and not f.endswith(".chain.json")), reverse=True):
            s = json.loads((folder / day / f).read_text(encoding="utf-8"))
            if whole_clock(s):
                return s
    return None


@functools.lru_cache(maxsize=None)
def head(path: Path) -> tuple:
    """One saved call as verify_tradier's calls_of has it, from the answer's first line."""
    with gzip.open(path) as f:
        h = json.loads(f.readline())
    return datetime.fromisoformat(h["fetched_at"]), h["path"], h.get("params") or {}, path.name, h.get("status", 200) == 200


def calls_near(folder: Path, app: dict) -> list:
    """The saved calls a pass needs: of the half hour before it when every expiration it priced was asked for in that time (a day has
    thousands, half a minute's reading), else of the whole day. A file is named by its ET time."""
    asof, index = datetime.fromisoformat(app["asof"]), app["underlying"]
    et = asof.astimezone(NY)
    names, f = sorted(x for x in os.listdir(folder) if x.endswith(".gz")), app.get("forward") or {}
    etf = next(e for i, _, e in chain.MARKETS.values() if i == index)
    used = {(sym, datetime.fromisoformat(x["expiry"]).astimezone(NY).date().isoformat()) for k, sym in (("fits", index), ("etf_fits", etf)) for x in f.get(k) or []}
    begin, end = et - timedelta(minutes=30), et + timedelta(minutes=10)
    if used and begin.date() == et.date() == end.date():
        near = [head(folder / n) for n in names if f"{begin:%H%M%S}" <= n[:6] <= f"{end:%H%M%S}"]
        quotes, chains = chain.pass_files(folder, asof, near)
        when = {x[3]: x[0] for x in near}
        # an expiration held from an earlier pass needs that pass's own prices too: hence the ten minutes
        if quotes and used <= chains.keys() and all(when[n] >= begin + timedelta(minutes=10) for n in chains.values() if n):
            return near
    return [head(folder / n) for n in names]


def show(m: str, rows: list) -> list:
    """One line per check; those that failed, for the last line."""
    for name, ok, text in rows:
        print(f"  {'OK  ' if ok else 'FAIL'} {name}: {text}")
    return [f"{m} {name}: {text}" for name, ok, text in rows if not ok]


def check_chain(base: Path, m: str, a, answer: dict | None) -> tuple:
    """(passes recounted, the checks that failed, what was not checked)"""
    folder, raw = base / "snapshots" / f"{m}-TRADIER", Path(a.raw) if a.raw else base / "tradier_raw"
    if not folder.is_dir():
        print(f"SKIP {m}: no Tradier calculations saved in {folder}")
        return 0, [], [m]
    if a.day:
        passes = [("saved", s) for s in saved_at(folder, a.day, a.at)]
    else:
        newest = (answer or {}).get("summary") or chain.latest_session_snapshot(folder, night=True)
        passes = [("the app's answer" if answer else "saved", newest)] if newest else []
        if newest and not whole_clock(newest):
            passes += [("saved", s) for s in [newest_with_clock(folder)] if s]
    done, bad, hours = 0, [], False
    for how, app in passes:
        asof = datetime.fromisoformat(app["asof"])
        name = f"{m} pass {asof.astimezone(NY):%a %d %b %I:%M:%S %p} ET, {how}"
        old = asof < chain.RULES_SINCE and not a.any_age
        if old or app.get("status") == "UNAVAILABLE" or app.get("capture") == "cloud":
            print(f"SKIP {name}: " + (f"made by the rules before {chain.RULES_SINCE.isoformat()}" if old else "no levels, or its raw answers are not on this PC"))
            continue
        where = raw / chain.MARKETS[m][0] / f"{asof.astimezone(NY):%Y%m%d}"
        try:
            mine = chain.recount_forward(where, m, asof, app, calls_near(where, app))
        except (LookupError, OSError, ValueError, KeyError) as e:
            print(f"FAIL {name}: {type(e).__name__}: {e}")
            bad.append(f"{name}: {type(e).__name__}")
            continue
        done, hours = done + 1, hours or whole_clock(app)
        print(name)
        bad += show(m, compare_chain(app, mine))
        if how != "saved":
            g, text = app["extras"]["greeks"], answer.get("pine") or ""
            told = [(token(text, f), g[k]) for f, k in (("vxm", "vanna_usd_per_vol_pt"), ("chm", "charm_usd_per_day"))]
            bad += show(m, [("in the paste", all(x is not None and abs(float(x) - v / 1e6) <= 0.0501 for x, v in told), "vanna and charm, $M to one decimal")])
    left = [] if a.no_app or a.day or answer else ["the app's answer and paste"]
    return done, bad, [f"{m} {x}" for x in left + ([] if done else ["vanna and charm"]) + ([] if hours else ["clock by the hour"])]


def check_counts(base: Path, m: str, days: int, answer: dict | None) -> tuple:
    """(the reaction counts' checks that failed, what was not checked)"""
    kept, stats, pastes = base / "quant" / f"contract-bars-{m}.json", base / "snapshots" / f"stats-{m}-TRADIER.json", base / "ledger" / "pastes" / m
    bars, texts = json.loads(kept.read_text(encoding="utf-8")) if kept.is_file() else [], []
    late = kept.with_name(f"own-bars-{m}.json")
    own = json.loads(late.read_text(encoding="utf-8")) if late.is_file() else []
    for f in sorted(pastes.glob("*.jsonl"))[-days:] if days and pastes.is_dir() else []:
        texts += [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]
    texts = [p for p in texts if p.get("prov") == "TRADIER" and counts_in(p["text"]) is not None]
    now = json.loads(stats.read_text(encoding="utf-8")) if stats.is_file() else None
    left, before, texts = [], [p for p in texts if not p.get("counted")], [p for p in texts if p.get("counted")]
    why = "no candles are kept here" if not bars else "none saved" if not now else "made before 29 Dec 2026's rule: they do not say from which candle on" if "since" not in now else None
    if why:
        print(f"SKIP {m} reaction counts: {why}")
        left.append(f"{m} reaction counts")
    if before and bars:
        print(f"SKIP {m} counts in {len(before)} pastes, {before[0]['slot']} to {before[-1]['slot']} ET: they do not say when they were made")
        left.append(f"{m} counts in {len(before)} older pastes")
    now, texts = None if why else now, texts if bars else []
    ends = [p["counted"] for p in texts] + ([now["at"]] if now else [])
    if not ends:
        return [], left
    saved = saved_levels(base / "snapshots" / f"{m}-TRADIER", datetime.fromtimestamp(min(ends) - BACK, UTC))
    rows, counted = [], functools.lru_cache(maxsize=None)(lambda at: reactions(as_of(bars, own, at), saved, at))
    if now:
        ok, wrong, n, loose = counts_fit(now["stats"], counted(now["at"]))
        rows.append(("reaction counts", ok, f"those of {datetime.fromtimestamp(now['at'], NY):%a %I:%M %p} ET: {n} touches, {loose} not settled then" + (f"; not {', '.join(wrong)}" if wrong else "")))
        first, said = begins(as_of(bars, own, now["at"]), saved, now["at"]), now["since"]
        rows.append(("counts since", first == said, " against ".join("none" if t is None else f"{datetime.fromtimestamp(t, NY):%a %d %b %I:%M %p} ET" for t in dict.fromkeys((said, first)))))
        if answer:
            same = (answer.get("session") or {}).get("stats") == now["stats"] == counts_in(answer.get("pine") or "")
            rows.append(("counts answered", same, "the app's answer and its paste hold the same"))
    if texts:
        bad = [p["slot"] for p in texts if not counts_fit(counts_in(p["text"]), counted(p["counted"]))[0]]
        rows.append(("counts in the pastes", not bad, f"{len(texts) - len(bad)} of {len(texts)}, {texts[0]['slot']} to {texts[-1]['slot']} ET" + (f"; not {', '.join(bad[:8])}" if bad else "")))
    print(f"{m} reaction counts, from {len(saved)} calculations' levels and the 5-minute candles")
    return show(m, rows), left


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--market", default="both", choices=("NQ", "ES", "both"))
    ap.add_argument("--base", default=rf"\\localhost\C$\Users\{Path.home().name}\AppData\Local\gexsys")
    ap.add_argument("--raw", help="the folder holding the raw answers, if not <base>/tradier_raw")
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--no-app", action="store_true", help="the saved passes only, no question to the running app")
    ap.add_argument("--no-counts", action="store_true", help="the chain only: a replayed pass has no candles (tools/replay_recount.py)")
    ap.add_argument("--day", help="YYYYMMDD: that ET day's saved passes at the times of --at, no reaction counts")
    ap.add_argument("--at", type=lambda v: [f"{int(x):04d}" for x in v.split(",")], default=["1100"], help="ET times HHMM, comma-separated")
    ap.add_argument("--any-age", action="store_true", help="also a pass saved before verify_tradier's RULES_SINCE")
    ap.add_argument("--pastes", type=int, default=2, help="of how many ledger days, the newest, the pastes' counts are recounted")
    a = ap.parse_args(argv)
    base, got = Path(a.base), {} if a.no_app or a.day else answers(a.url)
    passes, bad, left = 0, [], []
    for m in ("NQ", "ES") if a.market == "both" else (a.market,):
        done, wrong, out = check_chain(base, m, a, got.get(m))
        passes, bad, left = passes + done, bad + wrong, left + out
        if not a.day and not a.no_counts and out != [m]:
            wrong, out = check_counts(base, m, a.pastes, got.get(m))
            bad, left = bad + wrong, left + out
    if bad:
        print(f"{len(bad)} MISMATCH(ES): " + " | ".join(bad))
        return 1
    print("ALL MATCH" + (f" (not checked: {', '.join(left)})" if left else "") if passes else "NOTHING TO CHECK: no Tradier pass of today's rules")
    return 0


if __name__ == "__main__":
    sys.exit(main())
