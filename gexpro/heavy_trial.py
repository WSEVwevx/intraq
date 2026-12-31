"""The trial of the heavy lines, by a rule that was fixed before its first day (studies/heavy_lines/v2.json): does price turn at a heavy line
more often than at other prices, and does a trade there pay after its costs? On this PC only: the lines are made from Tradier's chain.

  count        one market's futures day: the first visit to every heavy place and to every ordinary price, by gexpro/visits.py
  close        a day that is over, once and in order, into <state>/registered/heavy_lines_v2/<day>.json: never rewritten
  sample       the days that count: up to the one that brings the 300th decided visit to a heavy line
  test         the two answers, worked out once, when the sample is full

Until then only the number of visits is told, never how they ended. tools/verify_heavy.py counts every closed day again with code of its own.
Version 1 ended after one day, 30 Dec 2026, when the futures' ratio got a second way to its bars (gexsys/basis.py); its day stays in heavy_lines_v1.
"""
from __future__ import annotations

import hashlib
import json
import random
import statistics
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, Optional, Sequence

from gexsys import atomic, heavy, marketcal

from . import visits as V
from .reaction_lab import read_branch
from .rules import ARCHIVE

ROOT = Path(__file__).resolve().parents[1]
DEFINITION = ROOT / "studies" / "heavy_lines" / "v2.json"
START, MARKETS = date(2027, 1, 4), ("NQ", "ES")
NEED, LATE = 300, timedelta(days=7)
GRID, STEP = 80, 0.05                                # ordinary prices: so many on each side of the day's first price, this part of em apart
TICK, COST = 0.25, {"NQ": 2.0, "ES": 0.5}            # futures points: what an order at the line needs past it, and in and out together
REPS, SEEDS, PASS = 10_000, (20261229, 20261230), 0.05
A_DAY = 8.0                                          # decided visits a day in the look back, for the date it may end until it has days of its own


# ---------------------------------------------------------------- one market's day
def others(bars: Sequence, force: Sequence, band: float) -> list:
    """`force` (heavy.named) with ordinary prices for lines: a grid around the day's first price, and of it in each calculation those that
    lie at least one band (as wide as a line is) and STEP of em from all its ten lines, the named one's own strike included."""
    starts = [t for t, _ in force]
    em = next((c[1] for b in bars if (c := V.counting(force, starts, b[0]))), None)
    if em is None:
        return []
    grid = [(1000 + j, bars[0][1] + j * STEP * em) for j in range(-GRID, GRID + 1)]           # a name of its own each, more than visits.SAME apart
    off = lambda c: max(STEP * c[1], band * c[4]["f"])
    return [(t, [c[0], c[1], [x for x in grid if all(abs(x[1] - p) >= off(c) - V.EPS for p in c[4]["at"])], *c[3:]]) for t, c in force]


def trade(bars: Sequence, v: dict, cost: float) -> dict:
    """One contract in at the line of this visit: {"in": the minute it was filled, or None: no trade, "out", "r": its result in parts of what
    it risked, costs included, "worst": the same when a loss is taken at the worst price of its minute}. r None: neither end came."""
    p, em, side, got = v["price"], v["em"], v["side"], {"in": None, "out": None, "r": None, "worst": None}
    risk, last = V.PAST * em + cost, None
    for b in bars:
        if b[0] < v["at"]:
            continue
        if last is not None and V.hole(last, b):
            break
        past, back = (p - b[3], b[2] - p) if side > 0 else (b[2] - p, p - b[3])
        if got["in"] is None:
            if past >= TICK - V.EPS:
                got["in"] = b[0]
            elif v["end"] is not None and b[0] >= v["end"]:
                break
        if got["in"] is not None:
            if past > V.PAST * em + V.EPS:
                return dict(got, out=b[0], r=-1.0, worst=-(past + cost) / risk)
            if b[0] > got["in"] and back >= V.BACK * em - V.EPS:
                return dict(got, out=b[0], r=(V.BACK * em - cost) / risk, worst=(V.BACK * em - cost) / risk)
        last = b
    return got


def count(bars: Sequence, calcs: Sequence, market: str) -> dict:
    """{"heavy": [...], "ordinary": [...], "minutes", "covered": in how many of them a calculation counted} of one futures day. bars: its
    minutes, oldest first; calcs: gexsys/heavy.day. Only first visits, each with how it ended (visits.py; None: not by the last minute)."""
    force = heavy.named(V.in_force(calcs))
    starts, band = [t for t, _ in force], calcs[0][4]["band"] if calcs else 0.0
    told = lambda v: {"at": v["at"], "price": v["price"], "em": v["em"], "side": v["side"], "ended": v["ended"], "end": v["end"]}
    out: list = []
    for v in V.through_day(bars, force, band).visits:
        if v["n"] == 1:
            c, (k, _, share, kind, _, top, after) = V.counting(force, starts, v["at"]), v["line"]
            out.append(dict(told(v), strike=k, share=share, kind=kind, heaviest=k == c[4]["title"], part=top and top[0], after=after,
                            far=v["far"], trade=trade(bars, v, COST[market])))
    plain = [told(v) for v in V.through_day(bars, others(bars, force, band)).visits if v["n"] == 1]
    return {"heavy": out, "ordinary": plain, "minutes": len(bars), "covered": sum(V.counting(force, starts, b[0]) is not None for b in bars)}


# ---------------------------------------------------------------- the days
def folder(state: Path) -> Path:
    return state / "registered" / f"heavy_lines_{DEFINITION.stem}"


def rules() -> str:
    """A mark of the code that decides what a line and a visit is, and of what the lines are made with: kept with each day."""
    here, eng = Path(__file__).parent, ROOT / "gexsys"
    return hashlib.sha256(b"".join(f.read_bytes().replace(b"\r\n", b"\n") for f in (
        here / "visits.py", here / "heavy_trial.py", eng / "heavy.py", eng / "levels.py", eng / "ladder.py", eng / "session_move.py",
        *(eng / f"{x}.py" for x in ("engine", "extras", "strike_vol", "smile", "pricing", "basis", "mapping", "session"))))).hexdigest()[:16]


RULES, DEFINED = rules(), hashlib.sha256(DEFINITION.read_bytes()).hexdigest()        # of the code and the words that run, not of files changed since


def due(state: Path, now: datetime) -> Optional[date]:
    """The day to close next: the oldest from START on that is over and not closed yet."""
    d = START
    while marketcal.globex_day(d)[1] <= now:
        if marketcal.is_trading_day(d) and not (folder(state) / f"{d}.json").exists():
            return d
        d += timedelta(days=1)
    return None


def close(state: Path, snapshots: Path, minutes: Callable[[date], dict], pulled: Optional[datetime], now: datetime) -> list:
    """Closes every day that can be. A day waits until both markets' minutes are saved (minutes(d): {market: them, or none yet}) and the
    cloud's captures of it have been fetched (pulled: when the last fetch that ended well began). Minutes still missing at a fetch begun LATE
    after its end are given up; without such a fetch the day waits. What comes after it is closed is not used. Returns those closed now."""
    done: list = []
    for f in folder(state).glob("????-??-??.json"):          # cut by a power loss: put aside, and its day is counted again
        try:
            json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            f.replace(f.with_name(f.name + ".broken"))
    while (d := due(state, now)) is not None:
        start, end = marketcal.globex_day(d)
        if pulled is None or pulled < end:
            break
        got = minutes(d)
        if pulled - end < LATE and any(got.get(m) is None for m in MARKETS):
            break
        doc: dict = {"study": "heavy_lines", "version": int(DEFINITION.stem[1:]), "definition_sha256": DEFINED, "rules": RULES,
                     "day": d.isoformat(), "roll_week": marketcal.roll_week(d), "closed_at": now.isoformat(), "markets": {}}
        for m in MARKETS:
            bars, (calcs, move) = got.get(m) or [], heavy.day(snapshots / f"{m}-TRADIER", d, stamped=True)
            why = "no minutes" if not bars else "no calculation" if not calcs else "no expected move held since the close before" if move != "held" else None
            one = count([b for b in bars if start.timestamp() <= b[0] < end.timestamp()] if not why else [], calcs, m)
            why = why or (None if one["covered"] else "no calculation counted in its minutes")
            doc["markets"][m] = dict(one, why=why, move=move, calculations=[c[0] for c in calcs], minutes_sha256=digest(bars))
        if atomic.write_new(folder(state) / f"{d}.json", json.dumps(doc, separators=(",", ":"))):      # a second copy of the app may have been first
            done.append(d)
    return done


def digest(bars: Sequence) -> str:
    return hashlib.sha256(json.dumps([b[:5] for b in bars], separators=(",", ":")).encode()).hexdigest()


def archived(d: date, read: Callable = read_branch) -> dict:
    """{market: its minutes of futures day d in the public archive, [] when they are another contract's than the levels'}; a market without a
    file yet is not in it."""
    files, start = read(ARCHIVE, lambda f: f.startswith(f"days/{d}/") and f.endswith(("/NQF-1m.json", "/ESF-1m.json"))), marketcal.globex_day(d)[0]
    out = {}
    for f, b in files.items():
        x, m = json.loads(b), f.rsplit("/", 1)[1][:2]
        out[m] = x["bars"] if {c["contract"] for c in x["contracts"]} == {marketcal.chart_contract(m, start)} else []
    return out


def closed(state: Path) -> list:
    """Every closed day, oldest first. Days closed under other words are never added up with these."""
    days = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(folder(state).glob("????-??-??.json"))]
    if other := [d["day"] for d in days if d["definition_sha256"] != DEFINED]:
        raise ValueError(f"{other[0]} was closed under another definition")
    return days


# ---------------------------------------------------------------- the sample and its answers
def of(day: dict, kind: str) -> list:
    """[(market, visit)] of a day's decided first visits, "heavy" or "ordinary"."""
    return [(m, v) for m, x in day["markets"].items() for v in x[kind] if v["ended"] in ("turned", "through")]


def sample(days: Iterable[dict]) -> tuple[list, int, bool]:
    """(the days that count, their decided visits to heavy lines, whether they are enough): in order, no roll week, up to the first day at whose
    end there are NEED."""
    out, n = [], 0
    for d in days:
        if n < NEED and not d["roll_week"] and (of(d, "heavy") or of(d, "ordinary")):
            out.append(d)
            n += len(of(d, "heavy"))
    return out, n, n >= NEED


def _draws(days: list, stat: Callable[[list], Optional[float]], seed: int, reps: int) -> tuple[float, Optional[list]]:
    """(p: how often whole days drawn again give no more than 0, its 95% range)."""
    rng, got, low = random.Random(seed), [], 0
    for _ in range(reps):
        x = stat([days[rng.randrange(len(days))] for _ in days])
        low += x is None or x <= 0
        if x is not None:
            got.append(x)
    got.sort()
    return (1 + low) / (reps + 1), [got[int(0.025 * len(got))], got[int(0.975 * len(got))]] if got else None


def test(days: list, reps: int = REPS) -> dict:
    tally = [[sum(v["ended"] == "turned" for _, v in of(d, k)) if turned else len(of(d, k)) for k in ("heavy", "ordinary") for turned in (True, False)] for d in days]
    paid = [[v["trade"]["r"] for _, v in of(d, "heavy") if v["trade"]["r"] is not None] for d in days]

    def differ(ds: list) -> Optional[float]:
        a, b, c, e = (sum(x[i] for x in ds) for i in range(4))
        return a / b - c / e if b and e else None

    def mean(ds: list) -> Optional[float]:
        n = sum(map(len, ds))
        return sum(map(sum, ds)) / n if n else None
    (pa, ra), (pb, rb) = _draws(tally, differ, SEEDS[0], reps), _draws(paid, mean, SEEDS[1], reps)
    a, b, c, e = (sum(x[i] for x in tally) for i in range(4))
    every = [(m, v) for d in days for m, v in of(d, "heavy")]
    share = lambda xs: [sum(v["ended"] == "turned" for _, v in xs), len(xs)]
    cash = lambda v: marketcal.session_state(datetime.fromtimestamp(v["at"], timezone.utc)) == "RTH"
    trades = [v["trade"] for _, v in every if v["trade"]["r"] is not None]
    left = [v for d in days for x in d["markets"].values() for v in x["heavy"] if v["ended"] not in ("turned", "through")]
    return {"pass": pa < PASS and pb < PASS, "days": len(days), "first_day": days[0]["day"], "last_day": days[-1]["day"],
            "turns": {"pass": pa < PASS, "p": pa, "statistic": differ(tally), "interval": ra, "heavy": [a, b], "ordinary": [c, e]},
            "pays": {"pass": pb < PASS, "p": pb, "statistic": mean(paid), "interval": rb, "trades": len(trades), "won": sum(t["r"] > 0 for t in trades),
                     "not_filled": sum(v["trade"]["in"] is None for _, v in every), "no_end": sum(v["trade"]["in"] is not None and v["trade"]["r"] is None for _, v in every),
                     "at_the_worst_price": statistics.fmean(t["worst"] for t in trades) if trades else None},
            "not_decided": {"open": sum(v["ended"] is None for v in left), "cut": sum(v["ended"] == "cut" for v in left)},
            "also_shown": {**{m: share([x for x in every if x[0] == m]) for m in MARKETS},
                           "cash session": share([x for x in every if cash(x[1])]), "outside it": share([x for x in every if not cash(x[1])]),
                           "the heaviest line": share([x for x in every if x[1]["heaviest"]]),
                           "no line any more after the next settlement": share([x for x in every if x[1]["after"] == 0]),
                           "at least half one contract": share([x for x in every if (x[1]["part"] or 0) >= 0.5])}}


def state_of(state: Path) -> dict:
    """What may be told while it runs: {"have", "need", "days", "from", "last", "left_out": {why: days}, "more": days it may still take}."""
    days = closed(state)
    take, n, _ = sample(days)
    left: dict = {}
    for d in days:
        if d not in take:
            why = "roll week" if d["roll_week"] else "after the sample was full" if n >= NEED else "no visit"
            left[why] = left.get(why, 0) + 1
    pace = max(1.0, n / len(take)) if len(take) >= 5 else A_DAY
    return {"have": n, "need": NEED, "days": len(take), "from": START.isoformat(), "last": days[-1]["day"] if days else None, "left_out": left,
            "more": max(0, -int(-(NEED - n) // pace))}


def says(r: dict) -> str:
    """The result in a line, for the pages."""
    t, m = r["turns"], r["pays"]
    (a, b), (c, e) = t["heavy"], t["ordinary"]
    one = ("Price turned at heavy lines more often than at other prices, and a trade there paid after costs in this sample." if t["pass"] and m["pass"]
           else "Turns more often than other prices: yes. Pays after costs: not shown." if t["pass"]
           else "Pays after costs, but not because price turns there more often: no signal." if m["pass"]
           else "Price went through heavy lines more often than through other prices." if t["interval"] and t["interval"][1] < 0
           else "No difference found. A difference of 8 in 100 (23 instead of 15) would have shown in about 9 of 10 trials.")
    paid = f"; the mean trade: {m['statistic']:+.2f} of the risk" if m["statistic"] is not None else ""
    return f"{one} Price turned at {a} of {b} heavy lines, at {c} of {e} other prices{paid}."
