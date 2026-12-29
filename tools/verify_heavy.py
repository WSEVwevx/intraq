"""Independent recount of the heavy lines' trial (studies/heavy_lines/v1.json): does price turn at a heavy line more often than at other prices,
and does a trade there pay? Written from the definition alone, without a look at the engine's code (gexsys/heavy.py, gexpro/visits.py,
gexpro/heavy_trial.py); the engine is called in the four comparing parts at the end and nowhere else.

    python tools/verify_heavy.py [--saved YYYY-MM-DD YYYY-MM-DD] [--base DIR]

  made-up days  200 market days of random calculations and minutes (see Made), written as real files and closed by the engine: every field of
                every first visit, heavy and ordinary, counted again
  draws         on made-up closed days: which days are the sample, both p, both 95% ranges and every number shown beside them
  closed days   every day of the trial that this PC has closed, from the calculations its file names and the archive's minutes: their hash, no
                trading day skipped, the definition still the one it was closed by; and the trial's result, once there is one
  saved days    with --saved: the same comparison on days from before the trial

Shared with the engine: the raw inputs and the calendar (gexsys/marketcal.py). The width of a band (gexsys/ladder.py) and the held expected move
(gexsys/session_move.py) are written again here. Prices closer than a millionth of a point are the same price: an exact touch of 0.05 or 0.25 em
is decided by the rule, not by how a computer rounds. Says how many visits there are, never how many turned: nobody may know that before the
trial is over. The last line is ALL MATCH (exit 0) or DIFFERENT (exit 1, the first differences above it). Without this PC's data folder only the
made-up parts have something to count."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gexsys import marketcal as mc  # noqa: E402

UTC = timezone.utc
START = date(2026, 12, 30)
COST = {"NQ": 2.0, "ES": 0.5}          # points, in and out together
EPS = 1e-6                             # points: closer than this is the same price
HOLE = 16 * 60                         # seconds: two minutes further apart have more than 15 missing ones between them
WIDTHS = (1, 2, 2.5, 5, 10, 20, 25, 40, 50, 100, 200, 250, 500)
FORWARD = "forward variance between session expirations"


# ---- the calculations of a day ------------------------------------------------------------------------------------------------------------
def band_width(spot):
    """The width that cuts 7% of the price into the number of rows nearest to 60."""
    return min((abs(0.07 * spot / w - 60), w) for w in WIDTHS)[1]


def stamp(text):
    return datetime.fromisoformat(text).timestamp()


def load(f):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def saved_files(folder, lo, hi):
    """[(the time in the name, file)] of the calculations saved from lo to hi, oldest first."""
    out, day = [], lo.astimezone(UTC).date()
    while day <= hi.astimezone(UTC).date():
        for f in (folder / f"{day:%Y%m%d}").glob("*.json"):
            t = datetime.strptime(f"{day:%Y%m%d}{f.name[:6]}", "%Y%m%d%H%M%S").replace(tzinfo=UTC)
            if lo.replace(microsecond=0) <= t <= hi:
                out.append((t, f))
        day += timedelta(days=1)
    return sorted(out)


def expected(s):
    return (s.get("extras") or {}).get("expected_move") or {}


def move_for(s, d):
    """The expected move that a calculation of the session before gives for session d alone, else None."""
    em = expected(s)
    points = em.get("daily_now", em.get("daily_points"))
    how = (em.get("daily_method"), em.get("daily_iv_expiry"))
    if "method_now" in em:
        how = em["method_now"], em.get("expiry_now")
    elif em.get("daily_def") == "close_v1":
        how = FORWARD, d.isoformat()
    good = s.get("chain") == "tradier" and s.get("status") != "UNAVAILABLE" and points and math.isfinite(points)
    return points if good and how == (FORWARD, d.isoformat()) else None


def held_move(folder, d):
    """The held move for d (close_v1): the median of those given in the last 15 minutes before the last cash close, else the newest from
    9:45 AM on."""
    p = mc.previous_trading_day(d)
    close, got = mc.rth_close_dt(p), []
    for t, f in reversed(saved_files(folder, mc.rth_open_dt(p) + timedelta(minutes=15), close - timedelta(seconds=1))):
        if got and t < close - timedelta(minutes=15):
            break
        x = move_for(load(f), d)
        got += [x] if x else []
    return median(got) if got else None


def calculations(folder, m, d, stamped):
    """The calculations that can be used for day d, by their own time. stamped: only those that say when they were saved."""
    start, end = mc.globex_day(d)
    own, out = mc.chart_contract(m, start), []
    for _, f in saved_files(folder, start - timedelta(minutes=40), end):
        s = load(f)
        fm, em, heavy, ranked = s.get("futures_map") or {}, expected(s), s.get("heavy") or {}, s.get("ranked") or {}
        if s.get("chain") != "tradier" or s.get("status") == "UNAVAILABLE" or not (s.get("ref_price") and em.get("daily_points") and fm.get("factor")):
            continue
        if (fm.get("futures_ref_mode") or "").startswith("carry-model"):                         # an estimate, no measured futures price
            continue
        at, name = stamp(s["asof"]), re.search(rf"\b{m}([HMUZ])\d?(\d)\b", fm.get("futures_ref_mode") or "")
        if not start.timestamp() - 2400 <= at <= end.timestamp() or name and m + name[1] + name[2] != own:
            continue
        if stamped and not s.get("saved"):                                                          # nobody can say since when it could be known
            continue
        lines, band = [], band_width(s["ref_price"])
        for kind in ("call", "put"):
            made_of = heavy.get(kind) or []
            for i, x in enumerate(ranked.get(kind) or []):
                top = (made_of[i] or {}).get("top") if i < len(made_of) else None
                lines.append({"strike": x["price"], "share": x["share"], "kind": kind, "part": top[0][5] if top else None})
        out.append({"at": at, "begin": max(at + 60, stamp(s["saved"]) if s.get("saved") else 0), "band": band, "lines": lines,
                    "factor": fm["factor"], "offset": fm.get("offset") or 0.0, "after": heavy.get("after") or {},
                    "next": stamp(heavy["next"]) if heavy.get("next") else math.inf,
                    "names": em["daily_points"] if (em.get("daily_def"), em.get("daily_iv_expiry")) == ("close_v1", d.isoformat()) else None})
    return sorted(out, key=lambda c: c["at"])


# ---- the lines, and who has the name ------------------------------------------------------------------------------------------------------
def heaviest(lines):
    return max(lines, key=lambda x: x["share"], default=None)


def leave_out(lines, band):
    """Marks the lines that one of the other sign, with at least half as much share and less than a band away, takes away."""
    for x in lines:
        x["out"] = any(y["kind"] != x["kind"] and y["share"] >= 0.5 * x["share"] and abs(y["strike"] - x["strike"]) < band for y in lines)


def of_place(c, strike, band):
    """The line of a strike's place: the heaviest of those not left out that stand less than a band from it."""
    return None if strike is None else heaviest([x for x in c["lines"] if not x["out"] and abs(x["strike"] - strike) < band])


def elsewhere(c, strike, band):
    """The heaviest line of at least 2% that stands a band or more from a strike (anywhere, without one)."""
    return heaviest([x for x in c["lines"] if not x["out"] and x["share"] >= 0.02 and (strike is None or abs(x["strike"] - strike) >= band)])


def names(calcs, band):
    """[(from when, the calculation that counts, the strike that has the name)]: at the begin of each, and where the name changes between two. row:
    since when those in a row asked for the same, how many they are, what the newest asked for and whether that is another place."""
    out, has, expires, row = [], None, math.inf, None
    for c, then in zip(calcs, [x["begin"] for x in calcs[1:]] + [math.inf]):
        t, other, here = c["begin"], elsewhere(c, has, band), of_place(c, has, band)
        if elsewhere(c, None, band) is None:                                                     # no line of 2%: it is not asked
            out.append((t, c, has))
            continue
        if has is None:
            has, expires = other["strike"], c["next"]
        else:
            place = bool(other) and (here is None or other["share"] >= 1.10 * here["share"] - 1e-12)
            want = other["strike"] if place else here["strike"] if here and here["strike"] != has else None
            if want is None:
                row = None
            elif here is None and expires <= c["at"]:                                            # its options have expired: at once
                has, row, expires = want, None, c["next"]
            else:
                same = row and row[3] == place and abs(row[2] - want) < band
                row = (row[0], row[1] + 1, want, place) if same else (t, 1, want, place)
            expires = c["next"] if here else expires
        out.append((t, c, has))
        if row and row[1] > 1 and max(t, row[0] + 600) < then:
            has, t, row, expires = row[2], max(t, row[0] + 600), None, c["next"]
            out.append((t, c, has))
    return out


def states(used, bars, band):
    """For each minute the calculation that counts at its start, with its lines where they stand (that of the name's place at the strike that has the
    name), or None."""
    count, newest = [], -math.inf
    for c in sorted(used, key=lambda c: (c["begin"], c["at"])):
        leave_out(c["lines"], band)
        if c["at"] >= newest:                                                                    # one that begins after a later one never counts
            count, newest = count + [c], c["at"]
    out, k, all_ = [], -1, []
    for t, c, has in names(count, band):
        here = of_place(c, has, band)
        all_.append((t, dict(c, stand=[dict(x, own=x["strike"], strike=has if x is here else x["strike"], heaviest=x is here) for x in c["lines"]])))
    for b in bars:
        while k + 1 < len(all_) and all_[k + 1][0] <= b[0]:
            k += 1
        out.append(all_[k][1] if k >= 0 and b[0] <= all_[k][1]["at"] + 2400 else None)
    return out


# ---- a visit: a minute is [epoch s, open, high, low, close, ...]; side is 1 when price comes from above, -1 from below --------------------
def past(bar, p, side):
    """How far a minute goes past a price."""
    return side * (p - bar[3 if side == 1 else 2])


def back(bar, p, side):
    """How far it gets away from the price again, to the side it came from."""
    return side * (bar[2 if side == 1 else 3] - p)


def comes(bars, i, p, e):
    """The side from which minute i is the first to come to a price since one was far from it, else 0."""
    for side in (1, -1):
        if past(bars[i], p, side) < -0.01 * e - EPS:
            continue
        for j in range(i - 1, -1, -1):
            away = -past(bars[j], p, side)
            if bars[j + 1][0] - bars[j][0] > HOLE or away <= 0.01 * e + EPS:
                break
            if away >= 0.10 * e - EPS:
                return side
    return 0


def ending(bars, i, p, e, side):
    """(how the visit that begins in minute i ends, its last minute)."""
    for j in range(i, len(bars)):
        if j > i and bars[j][0] - bars[j - 1][0] > HOLE:
            return "cut", j - 1
        if past(bars[j], p, side) > 0.05 * e + EPS:
            return "through", j
        if j > i and back(bars[j], p, side) >= 0.25 * e - EPS:
            return "turned", j
    return None, len(bars) - 1


def trade(bars, i, last, p, e, side, cost):
    """The trade at the line of the visit from minute i to last; worst: its result with a loss taken at the deciding minute's worst price."""
    fill, risk = next((j for j in range(i, last + 1) if past(bars[j], p, side) >= 0.25 - EPS), None), 0.05 * e + cost
    out = {"in": None if fill is None else bars[fill][0], "out": None, "r": None, "worst": None}
    for j in range(len(bars) if fill is None else fill, len(bars)):
        if j > fill and bars[j][0] - bars[j - 1][0] > HOLE:
            break
        if past(bars[j], p, side) > 0.05 * e + EPS:
            return dict(out, out=bars[j][0], r=-1.0, worst=-(past(bars[j], p, side) + cost) / risk)
        if j > fill and back(bars[j], p, side) >= 0.25 * e - EPS:
            return dict(out, out=bars[j][0], r=(0.25 * e - cost) / risk, worst=(0.25 * e - cost) / risk)
    return out


# ---- one market's day ---------------------------------------------------------------------------------------------------------------------
def heavy_visits(bars, now, move, band, m):
    """The first visits to the lines. now: states() of the minutes."""
    out, seen = [], []                                                                           # seen: (strike, first minute, last) of every visit
    for i, c in enumerate(now):
        e, came = move * c["factor"] if c else 0, []
        for x in c["stand"] if c else ():
            p = x["strike"] * c["factor"] + c["offset"]
            side = 0 if x["out"] else comes(bars, i, p, e)
            came += [(x, p, side)] if side else []
        for x, p, side in sorted(came, key=lambda y: -y[0]["share"]):                            # of two of one place the heavier has the visit
            near = [v for v in seen if abs(v[0] - x["strike"]) < band or abs(v[0] - x["strike"]) <= 0.00022 * min(v[0], x["strike"])]
            if any(first <= i <= last for _, first, last in near):
                continue
            how, last = ending(bars, i, p, e, side)
            seen.append((x["strike"], i, last))
            if near:
                continue
            left = c["after"].get(x["kind"])
            out.append({"at": bars[i][0], "price": p, "em": e, "side": side, "ended": how, "end": bars[last][0] if how else None,
                        "strike": x["strike"], "share": x["share"], "kind": x["kind"], "heaviest": x["heaviest"], "part": x["part"],
                        "after": None if left is None else max((s for k, s in left if abs(k - x["own"]) < band), default=0),
                        "far": p - side * max(0.0, *(past(b, p, side) for b in bars[i:last + 1])),
                        "trade": trade(bars, i, last, p, e, side, COST[m])})
    return out


def ordinary_visits(bars, now, move, band):
    """The first visits to the prices c + k x 0.05 em that stand clear of the ten lines."""
    out, done, c0, step = [], set(), bars[0][1], 0.05 * move * next(c for c in now if c)["factor"]
    for i, c in enumerate(now):
        if not c or not i:
            continue
        e, clear = move * c["factor"], max(band, 0.05 * move) * c["factor"] - EPS
        lines = [k * c["factor"] + c["offset"] for x in c["stand"] for k in {x["strike"], x["own"]}]
        lo, hi = min(bars[i][3], bars[i - 1][3]) - 0.02 * e, max(bars[i][2], bars[i - 1][2]) + 0.02 * e        # what price can have come to
        for k in range(max(-80, math.floor((lo - c0) / step)), min(80, math.ceil((hi - c0) / step)) + 1):
            p = c0 + k * step
            side = 0 if k in done or any(abs(p - x) < clear for x in lines) else comes(bars, i, p, e)
            if side:
                done.add(k)
                how, last = ending(bars, i, p, e, side)
                out.append({"at": bars[i][0], "price": p, "em": e, "side": side, "ended": how, "end": bars[last][0] if how else None})
    return out


def market_day(folder, m, d, bars, only=None, stamped=True):
    """One market's day by the definition, in the words of the engine's file. only: the calculations to keep, when a file names them."""
    lo, hi = (t.timestamp() for t in mc.globex_day(d))
    bars, found = [b for b in bars if lo <= b[0] < hi], calculations(folder, m, d, stamped)
    used = [c for c in found if only is None or c["at"] in only]
    move = (held_move(folder, d) or next((c["names"] for c in used if c["names"]), None)) if used else None
    band = used[0]["band"] if used else 0
    now = states(used, bars, band)
    out = {"calculations": [c["at"] for c in used], "later": len(found) - len(used), "move": None if not used else "held" if move else "first",
           "minutes": len(bars), "covered": sum(c is not None for c in now), "adds": bool(move and any(now)), "heavy": [], "ordinary": []}
    return dict(out, heavy=heavy_visits(bars, now, move, band, m), ordinary=ordinary_visits(bars, now, move, band)) if out["adds"] else out


# ---- the sample and its two tests ---------------------------------------------------------------------------------------------------------
def decided(day, *kinds):
    return [v for x in day["markets"].values() for kind in kinds for v in x[kind] if v["ended"] in ("turned", "through")]


def sample(days):
    """[the days that count, their decided first visits to heavy lines, whether that is enough]."""
    out, n = [], 0
    for x in days:
        if n < 300 and not mc.roll_week(date.fromisoformat(x["day"])) and decided(x, "heavy", "ordinary"):
            out.append(x)
            n += len(decided(x, "heavy"))
    return [out, n, n >= 300]


def ratio(a, b):
    return a / b if b else None


def trial_result(days, reps=10_000):
    """Both tests and what is shown beside them, in the words of the engine's result."""
    rows = [[(m, v, mc.rth_open_dt(d).timestamp() <= v["at"] < mc.rth_close_dt(d).timestamp()) for m, y in x["markets"].items() for v in y["heavy"]]
            for x in days for d in [date.fromisoformat(x["day"])]]
    score = [[f for kind in ("heavy", "ordinary") for v in [decided(x, kind)] for f in (sum(y["ended"] == "turned" for y in v), len(v))] for x in days]
    money = [[v["trade"]["r"] for _, v, _ in day if v["trade"]["r"] is not None] for day in rows]

    def turns(at):
        a, b, c, d = (sum(score[i][k] for i in at) for k in range(4))
        return a / b - c / d if b and d else None

    def pays(at):
        return ratio(sum(sum(money[i]) for i in at), sum(len(money[i]) for i in at))

    def test(number, seed):
        rng = random.Random(seed)
        draws = [number([rng.randrange(len(days)) for _ in days]) for _ in range(reps)]
        some, p = sorted(x for x in draws if x is not None), (1 + sum(x is None or x <= 0 for x in draws)) / (reps + 1)
        return {"pass": p < 0.05, "p": p, "statistic": number(range(len(days))), "interval": [some[int(q * len(some))] for q in (0.025, 0.975)] if some else None}

    def beside(want):
        got = [v["ended"] == "turned" for day in rows for m, v, cash in day if v["ended"] in ("turned", "through") and want(m, v, cash)]
        return [sum(got), len(got)]
    a, b, total = test(turns, 20261229), test(pays, 20261230), [sum(s[k] for s in score) for k in range(4)]
    every = [v for day in rows for _, v, _ in day]
    trades, done = [v["trade"] for v in every if v["trade"]["r"] is not None], [v["trade"] for v in every if v["ended"] in ("turned", "through")]
    return {"pass": a["pass"] and b["pass"], "days": len(days), "first_day": days[0]["day"], "last_day": days[-1]["day"],
            "turns": dict(a, heavy=total[:2], ordinary=total[2:]),
            "pays": dict(b, trades=len(trades), won=sum(t["r"] > 0 for t in trades), not_filled=sum(t["in"] is None for t in done),
                         no_end=sum(t["in"] is not None and t["r"] is None for t in done), at_the_worst_price=ratio(sum(t["worst"] for t in trades), len(trades))),
            "not_decided": {"open": sum(v["ended"] is None for v in every), "cut": sum(v["ended"] == "cut" for v in every)},
            "also_shown": {"NQ": beside(lambda m, v, cash: m == "NQ"), "ES": beside(lambda m, v, cash: m == "ES"), "cash session": beside(lambda m, v, cash: cash),
                           "outside it": beside(lambda m, v, cash: not cash), "the heaviest line": beside(lambda m, v, cash: v["heaviest"]),
                           "no line any more after the next settlement": beside(lambda m, v, cash: v["after"] == 0),
                           "at least half one contract": beside(lambda m, v, cash: (v["part"] or 0) >= 0.5)}}


# ---- what is made up ----------------------------------------------------------------------------------------------------------------------
class Made:
    """One made-up market, nasty on purpose. Price walks for hours around one line after the other; every third minute ends exactly 0.01, 0.05, 0.10
    or 0.25 em from a line, a tick past it or at the day's first price, and one in fifty is as wide as a visit and its end. Lines hop between neighboring strikes, come (some
    where price stands), go, expire and outweigh one another; puts stand beside calls of about twice, sometimes exactly twice their
    share. Calculations come half a minute to hours apart, from before the day begins on, saved late, out of order, for another contract, unavailable
    or without a mapping; all of them name the held move, a few late ones (each another) or none. Days without a calculation, without minutes, with
    minutes that end early, with holes of 10 to 60 minutes, with an expected move of 4%, with lines of about 2%. The index stands where the width of a
    band changes."""

    def __init__(self, rng, m, days):
        self.rng, self.m, self.saved = rng, m, []
        self.grid, self.unit = (10, 1.0) if m == "NQ" else (5, 0.2)
        self.next = dict(zip(days, days[1:]))
        self.moves = {d: rng.choice([200.0, 200.0, 250.0, 250.0, 300.0, rng.uniform(180, 320), rng.uniform(180, 320), 1100.0]) * self.unit for d in days}
        self.minutes = {d: self.day(d) for d in days[:-1]}

    def tick(self, x):
        return round(x * 4) / 4

    def at(self, line):
        return line["k"] * self.factor + self.offset

    def add(self, strike, kind, share, at=0.0):
        k = round(strike / self.grid) * self.grid
        self.lines.append({"k": k, "home": k, "kind": kind, "share": share, "ends": self.rng.choice([math.inf] * 4 + [t for t in self.settle if t > at])})

    def day(self, d):
        rng, (start, end) = self.rng, mc.globex_day(d)
        lo, opens, hi, close = start.timestamp(), mc.globex_open(d).timestamp(), end.timestamp(), mc.rth_close_dt(d).timestamp()
        self.d, self.e, self.close, self.contract = d, self.moves[d], close, mc.chart_contract(self.m, start)
        self.factor, self.offset = rng.choice([(1.0, 0.0), (1.0, 12.25), (1.004, 0.0), (1.009705156, 0.0), (1 + rng.random() / 100, rng.uniform(-30, 30))])
        self.ref = (26375.0 if self.m == "NQ" else 5715.0) + rng.uniform(-60, 60) * self.unit
        self.named, self.gives = rng.choice(["all", "all", "late", "none"]), rng.choice(["all", "noisy", "early", "none"])
        self.lines, light, self.settle = [], rng.choice([1, 1, 1, 0.25]), sorted([close, *(rng.uniform(lo, hi) for _ in range(3))])
        for _ in range(rng.randint(3, 7)):
            self.add(self.ref + rng.uniform(-1.2, 1.2) * self.e, rng.choice(["call", "put"]), rng.uniform(0.01, 0.12) * light)
            if rng.random() < 0.5:
                x = self.lines[-1]
                kind = x["kind"] if rng.random() < 0.25 else "put" if x["kind"] == "call" else "call"
                self.add(x["k"] + rng.choice([-2, -1, 0, 1, 2, 3]) * self.grid, kind, x["share"] * rng.choice([0.49, 0.5, 0.51, 1.0, 1.09, 1.11, 2.0, 2.1]))
        kind, at, times = rng.random(), lo - 2400 + rng.choice([0, 1, rng.uniform(0, 5000)]), []
        while at <= hi and kind > 0.03:
            step = rng.choice([30, 60, 120, 300, 599, 600, 600, 900, 1800, 2400, 2460])
            for _ in range(rng.randint(2, 6)):
                times.append(at)
                at += step * rng.choice([1, 1, 1, rng.uniform(0.5, 1.5)])
            at += rng.choice([0, 0, 0, 3600, 7200, 14400])
            at = opens - 2400 if lo + 7200 < at < opens - 2400 else at
        times += [close - x for x in rng.sample([901, 900, 899, 600, 60, 1, 0], 4)] + [t + rng.choice([0, 1, 60]) for t in self.settle] if kind > 0.03 else []
        times = sorted({round(t, 6) for t in times if t <= hi})
        self.price = self.first = self.tick(self.ref * self.factor + self.offset)
        bars, left = [], 0
        for t in range(int(opens), int(hi), 60):
            while times and times[0] <= t:
                self.saved.append(self.calculation(times.pop(0)))
            if left <= 0:                                                                        # another line to walk around for a while
                goal, left, wide = self.at(rng.choice(self.lines)), rng.choice([20, 60, 120, 240]), rng.choice([0.03, 0.1, 0.2, 0.4, 0.8]) * self.e
            left -= 1
            bars.append(self.minute(t, goal + wide * math.sin(t / 900)))
        self.saved += [self.calculation(t) for t in times]
        for _ in range(rng.choice([0, 1, 2, 3])):
            a, n = rng.choice(bars)[0], rng.choice([10, 14, 15, 16, 17, 60])
            bars = [b for b in bars if not a <= b[0] < a + 60 * n] or bars
        return [] if 0.03 < kind < 0.06 else bars[:rng.randint(1, 900)] if kind > 0.96 else bars

    def minute(self, t, goal):
        rng, o, e = self.rng, self.price, self.e * self.factor
        o = o if rng.random() < 0.97 else self.tick(o + rng.gauss(0, 0.05) * e)
        c = self.tick(o + rng.gauss(0, 0.025) * e + 0.06 * (goal - o))
        high, low = max(o, c) + self.tick(abs(rng.gauss(0, 0.008)) * e), min(o, c) - self.tick(abs(rng.gauss(0, 0.008)) * e)
        if rng.random() < 0.02:
            high, low = high + self.tick(rng.uniform(0, 0.4) * e), low - self.tick(rng.uniform(0, 0.4) * e)
        if rng.random() < 0.33:
            y = self.at(rng.choice(self.lines)) + rng.choice([-1, 1]) * rng.choice([0.01 * e, 0.05 * e, 0.1 * e, 0.25 * e, 0.25])
            y = self.first if rng.random() < 0.25 else self.tick(y)
            high, low = (y if high < y < high + 0.04 * e else high), (y if low > y > low - 0.04 * e else low)
        self.price = c
        return [t, o, high, low, c, rng.randint(0, 500)]

    def calculation(self, at):
        rng, d, nxt, cash, c = self.rng, self.d, self.next[self.d], at < self.close, self.contract
        for x in self.lines:
            x["share"] = min(0.3, max(0.002, x["share"] * math.exp(rng.gauss(0, 0.05))))
            x["k"] = x["home"] + rng.choice([-2, -1, 0, 0, 1, 2]) * self.grid if rng.random() < 0.2 else x["k"]
        if rng.random() < 0.1:
            rng.choice(self.lines)["share"] *= rng.choice([0.3, 0.5, 1.5, 2.5])
        if rng.random() < 0.1 and len(self.lines) > 2:
            i = rng.randrange(1, len(self.lines))
            self.lines[i]["share"] = 0.5 * self.lines[i - 1]["share"]
            self.lines.remove(rng.choice(self.lines))
        if rng.random() < 0.3 and len(self.lines) < 12:
            self.add((self.price - self.offset) / self.factor + rng.choice([0, 0, 0, 1, -1, 4, -4]) * self.grid, rng.choice(["call", "put"]), rng.uniform(0.015, 0.15), at)
        self.lines = [x for x in self.lines if x["ends"] > at] or self.lines[:1]
        ranked, heavy = {}, {"next": iso(next((t for t in self.settle if t > at), mc.rth_close_dt(nxt).timestamp())), "after": {}}
        for kind in ("call", "put"):
            side = {}
            for x in self.lines:
                if x["kind"] == kind:
                    side[x["k"]] = max(side.get(x["k"], 0), x["share"])
            side = sorted(side.items(), key=lambda y: -y[1])[:5]
            ranked[kind] = [{"price": float(k), "value": s * 1e9 * (1 if kind == "call" else -1), "share": s} for k, s in side]
            heavy[kind] = [{"top": [["NDXP", d.isoformat(), k, 1.0, 2.0, round(rng.random(), 3)]]} if rng.random() < 0.9 else None for k, _ in side]
            heavy["after"][kind] = sorted(([k + rng.choice([0, 0, 0, 1, -1, 2, -2]) * self.grid, s * rng.uniform(0.5, 1.3)] for k, s in side if rng.random() < 0.7),
                                          key=lambda y: -y[1])
        own = d if cash else nxt
        em = {"daily_points": self.moves[own], "daily_def": "close_v1", "daily_iv_expiry": own.isoformat(), "daily_method": "priced at the last close",
              "daily_iv": 0.15, "daily_now": self.moves[own], "iv_now": 0.15, "method_now": "variance to the next expiration", "expiry_now": own.isoformat()}
        early = self.gives == "none" or self.gives == "early" and at >= self.close - 900 or rng.random() < 0.1
        if mc.rth_open_dt(d).timestamp() <= at < self.close and not early:
            em.update(daily_now=self.moves[nxt] * (rng.uniform(0.9, 1.1) if self.gives == "noisy" else 1), method_now=FORWARD, expiry_now=nxt.isoformat())
        if self.named == "none" or self.named == "late" and rng.random() < 0.8:
            em["daily_def"] = "now"
        em["daily_points"] *= rng.uniform(0.95, 1.05) if self.named == "late" else 1
        mode = rng.choice([None, f"measured {self.m}=F / basis (made up)", f"measured {c[:3]}2{c[3]}.CME / basis (made up)", f"carry-model fair value for {c} (made up)"])
        fm = {"factor": self.factor + rng.choice([0, 0, 0, rng.uniform(-1e-4, 1e-4)]), "offset": self.offset or rng.choice([None, 0.0]), "futures_ref_mode": mode}
        s = {"asof": iso(at), "chain": "tradier", "status": rng.choice(["OK", "OK", "DEGRADED"]), "ref_price": self.ref + rng.uniform(-40, 40) * self.unit,
             "ranked": ranked, "extras": {"expected_move": em}, "futures_map": fm}
        if rng.random() < 0.8:
            s["heavy"] = heavy if rng.random() < 0.9 else dict(heavy, after=None)
        if rng.random() < 0.9:
            s["saved"] = iso(at + rng.choice([5, 30, 59, 60, 61, 300, 900, 2400, 2500, 10000, rng.uniform(0, 4000)]))
        wrong = [{"status": "UNAVAILABLE"}, {"chain": "occ+lse"}, {"ref_price": None}, {"futures_map": None}, {"extras": {"expected_move": None}},
                 {"futures_map": dict(fm, futures_ref_mode=f"measured {self.m}{rng.choice('HMUZ')}2{rng.choice('678')}.CME / basis (made up)")}]
        return dict(s, **(rng.choice(wrong) if rng.random() < 0.1 else {}))


def iso(t):
    return datetime.fromtimestamp(t, UTC).isoformat()


def made_up_closed(rng, first, n, heavy, ordinary, traded):
    """n closed days from first on, as far as the sample and the tests read them: up to so many visits a market and kind, so many of them with a trade."""
    out = []
    for d in mc.sessions_ahead(first, n + 1)[1:]:
        lo, opens, closes, hi = (t.timestamp() for t in (mc.globex_day(d)[0], mc.rth_open_dt(d), mc.rth_close_dt(d), mc.globex_day(d)[1]))
        markets = {m: {"heavy": [], "ordinary": []} for m in COST}
        for y, kind in ((y, kind) for y in markets.values() for kind, most in (("heavy", heavy), ("ordinary", ordinary)) for _ in range(rng.randint(0, most))):
            v = {"at": rng.choice([opens, closes, rng.uniform(lo, hi), rng.uniform(lo, hi)]), "ended": rng.choice(["turned", "through", "through", "through", None, "cut"])}
            if kind == "heavy":
                r, ends = rng.choice([-1.0, -1.0, rng.uniform(3, 4)]), rng.random() < 0.9 and v["ended"] in ("turned", "through")
                v.update(heaviest=rng.random() < 0.3, part=rng.choice([None, 0.2, 0.5, 0.7]), after=rng.choice([None, 0, 0.05]), trade=dict.fromkeys(("in", "out", "r", "worst")))
                if rng.random() < traded:
                    v["trade"].update({"in": v["at"]}, **{"out": v["at"] + 60, "r": r, "worst": min(r, r * rng.uniform(1, 2))} if ends else {})
            y[kind].append(v)
        out.append({"day": d.isoformat(), "roll_week": mc.roll_week(d), "markets": markets})
    return out


# ---- comparing with the engine ------------------------------------------------------------------------------------------------------------
def differ(bad, who, a, b, where=""):
    """Adds to bad where a, counted here, and the engine's b differ, numbers by more than a millionth."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in [*a, *(k for k in b if k not in a)]:
            differ(bad, who, a.get(k, "nothing"), b.get(k, "nothing"), f"{where} {k}")
    elif isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)) and len(a) == len(b):
        for x, y in zip(a, b):
            differ(bad, who, x, y, where)
    elif not (a == b or all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (a, b)) and abs(a - b) <= 1e-6):
        bad.append(f"{who}{where}: {str(a)[:90]} here, the engine {str(b)[:90]}")


def by_name(x, fields):
    """A market's day as differ() reads it: the fields, and each visit under its kind, time and price."""
    when = {v["at"]: f"{datetime.fromtimestamp(v['at'], mc.NY):%a %d %b %I:%M %p} ET" for kind in ("heavy", "ordinary") for v in x[kind]}
    return dict({k: x[k] for k in fields}, **{f"{kind} visit {when[v['at']]} at {v['price']:.4f}": v for kind in ("heavy", "ordinary") for v in x[kind]})


def one_day(bad, d, m, bars, y, x):
    """A market's day counted here (y) from these minutes against the engine's file of it (x)."""
    adds = y["adds"] and x["why"] is None                                                        # else it says nothing of the minutes
    differ(bad, f"{d} {m}", {"adds something": y["adds"]}, {"adds something": x["why"] is None})
    differ(bad, f"{d} {m}", *(by_name(z, ("calculations", "move", *(("minutes", "covered") if adds else ()))) for z in (y, x)))
    if hashlib.sha256(json.dumps([b[:5] for b in bars], separators=(",", ":")).encode()).hexdigest() != x["minutes_sha256"]:
        bad.append(f"{d} {m}: other minutes than those it was closed with (git fetch origin archive?)")


def tally(days):
    return f"{len(days)} market days, {sum(len(y['heavy']) for y in days):,} heavy and {sum(len(y['ordinary']) for y in days):,} ordinary first visits"


def made_up_days(bad):
    from gexpro import heavy_trial as engine
    rng, days = random.Random(20261228), mc.sessions_ahead(START, 102)[1:]
    markets, mine = {m: Made(rng, m, days) for m in COST}, []
    with tempfile.TemporaryDirectory() as tmp:
        snapshots, state = Path(tmp) / "snapshots", Path(tmp) / "state"
        for m, x in markets.items():
            for s in x.saved:
                f = snapshots / f"{m}-TRADIER" / f"{datetime.fromisoformat(s['asof']):%Y%m%d/%H%M%S_%f}.json"
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(json.dumps(s), encoding="utf-8")
        now = (mc.globex_day(days[-2])[1] + timedelta(hours=1)).astimezone(UTC)
        engine.close(state, snapshots, lambda d: {m: x.minutes[d] for m, x in markets.items()}, now, now)
        for d in days[:-1]:
            theirs = load(state / "registered" / "heavy_lines_v1" / f"{d}.json")["markets"]
            for m, x in markets.items():
                mine.append(market_day(snapshots / f"{m}-TRADIER", m, d, x.minutes[d]))
                one_day(bad, d, m, x.minutes[d], mine[-1], theirs[m])
    return f"{tally(mine)}, {sum(len(x.saved) for x in markets.values()):,} calculations"


def draws(bad):
    from gexpro import heavy_trial as engine
    rng, says = random.Random(20261229), []
    for tag, reps, args in (("a full sample", 10_000, (START, 80, 9, 20, 0.7)), ("across a roll week", 1000, (date(2027, 3, 1), 30, 4, 12, 0.5)),
                            ("few trades", 1000, (START, 12, 2, 4, 0.2)), ("no trade", 300, (START, 6, 1, 6, 0.0))):
        days = made_up_closed(rng, *args)
        take, n, full = sample(days)
        differ(bad, f"{tag}, the sample", [[x["day"] for x in take], n, full], [[x["day"] for x in engine.sample(days)[0]], *engine.sample(days)[1:]])
        differ(bad, f"{tag},", trial_result(take, reps), engine.test(take, reps))
        says.append(f"{len(take)} days with {n} visits ({tag})")
    return ", ".join(says)


def archive(d, m):
    """The futures' minutes of a day on the archive branch; none when they are not there or of another contract than the levels."""
    r = subprocess.run(["git", "show", f"origin/archive:days/{d}/{m}F-1m.json"], capture_output=True, cwd=ROOT)
    x = json.loads(r.stdout) if r.returncode == 0 else {"contracts": []}
    return x["bars"] if [c["contract"] for c in x["contracts"]] == [mc.chart_contract(m, mc.globex_day(d)[0])] else []


def closed_days(bad, base):
    from gexpro import heavy_trial as engine
    folder, result = base / "registered" / "heavy_lines_v1", base / "registered" / "heavy_lines_v1_NQ+ES.json"
    days, mine = [load(f) for f in sorted(folder.glob("*.json"))], []
    if not days:
        return "none on this machine"
    today = hashlib.sha256((ROOT / "studies/heavy_lines/v1.json").read_bytes()).hexdigest()
    differ(bad, "the closed days", [d.isoformat() for d in mc.sessions_ahead(START, len(days) + 1)[1:]], [x["day"] for x in days])
    for x in days:
        d = date.fromisoformat(x["day"])
        head, end = {"study": "heavy_lines", "version": 1, "definition_sha256": today, "roll_week": mc.roll_week(d)}, mc.globex_day(d)[1].timestamp()
        differ(bad, x["day"], dict(head, **{"closed after its end": True}), dict({k: x[k] for k in head}, **{"closed after its end": stamp(x["closed_at"]) >= end}))
        for m, y in x["markets"].items():
            bars = [] if y["why"] == "no minutes" and stamp(x["closed_at"]) >= end + 7 * 86400 else archive(d, m)         # what came after a week is not used
            mine.append(market_day(base / "snapshots" / f"{m}-TRADIER", m, d, bars, set(y["calculations"])))
            one_day(bad, x["day"], m, bars, mine[-1], y)
    take, n, full = sample(days)
    differ(bad, "the sample", [[x["day"] for x in take], n, full], [[x["day"] for x in engine.sample(days)[0]], *engine.sample(days)[1:]])
    if result.exists():
        own = dict(trial_result(take), study="heavy_lines", version=1, market="NQ+ES", sha256=today, full=full)
        differ(bad, "the result", own, dict({k: v for k, v in load(result).items() if k != "computed_at"}, full=True))
    return (f"{len(days)} to {days[-1]['day']}, {tally(mine)}, {n} of 300 decided ones to a heavy line; {sum(y['later'] for y in mine)} calculations came later"
            + ("; the result counted again" if result.exists() else ""))


def saved_days(bad, base, first, last):
    from gexpro import catchup, heavy_trial as engine
    from gexsys import heavy
    mine, left = [], {}
    for d in (first + timedelta(days=n) for n in range((last - first).days + 1)):
        minutes = engine.archived(d, catchup.read_branch) if mc.is_trading_day(d) else {}
        for m in COST if mc.is_trading_day(d) else ():
            folder, bars = base / "snapshots" / f"{m}-TRADIER", minutes.get(m) or []
            (theirs, move), y = heavy.day(folder, d), market_day(folder, m, d, bars, stamped=False)
            differ(bad, f"{d} {m}", {"calculations": len(y["calculations"]), "move": y["move"]}, {"calculations": len(theirs), "move": move})
            why = "no calculation" if not theirs else "no held move" if move != "held" else "no minutes of the levels' contract" if not bars else None
            if why:
                left[why] = left.get(why, 0) + 1
                continue
            mine.append(y)
            differ(bad, f"{d} {m}", *(by_name(z, ("minutes", "covered")) for z in (y, engine.count(bars, theirs, m))))
    return f"{first} to {last}, {tally(mine)}" + "".join(f"; {n} with {why}" for why, n in left.items())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--saved", nargs=2, type=date.fromisoformat, metavar="DAY")
    ap.add_argument("--base", type=Path, default=Path(f"//localhost/C$/Users/{os.environ.get('USERNAME', '')}/AppData/Local/gexsys"))
    args, bad = ap.parse_args(), []
    parts = [("made-up days", made_up_days, ()), ("draws", draws, ()), ("closed days", closed_days, (args.base,))]
    for tag, part, more in parts + ([("saved days", saved_days, (args.base, *args.saved))] if args.saved else []):
        n, t = len(bad), time.time()
        try:
            says = part(bad, *more)
        except Exception as e:                                                                   # one that stops is a difference too
            says = "stopped"
            bad.append(f"{tag}: {type(e).__name__}: {e}")
        print(f"{tag}: {says}: {len(bad) - n} different ({time.time() - t:.0f} s)", flush=True)
    print(*bad[:12], f"DIFFERENT: {len(bad)} in all, the first {min(12, len(bad))} above" if bad else "ALL MATCH", sep="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
