"""The Cockpit's Auction view (/api/auction, this PC only; the owner, 29 Dec 2026: "deep research auction market theory and see if we can implement it").

The theory (Market Profile, from the 1980s): a market is an auction that goes up and down until it finds the prices where most trade is done. Those
prices are "value", and a day is read against the value of the day before. Everything here is counted from NQ's and ES's own trades, no options in it.

  by price     each one-minute candle's volume (the exchange's own, about 10 minutes late) is spread evenly over the ticks from its low to its high and
               added up in rows of ROW points
  most traded  the row with the most contracts ("point of control"); of equal ones the nearest to the middle of the day's rows, then the lower
  value        from there the next row above or below, whichever holds more, is taken in, both when they are equal, until 70% of the day's contracts are
               inside ("value area"; the steps Sierra Chart documents)
  two centers  a row APART or more away with NEAR of the most: which one leads can then change with a few contracts, and value with it. The page says so
  first hour   its high and low ("initial balance"), and when price first traded past them
  heavy        absorption, by a rule of our own (there is no standard one): in one minute that makes a new low or high of ten minutes, at least TWICE the
               usual size trades within BAND points of it. Five minutes later price has either held (not half a band past it) or gone through.
               Counted on the live feed's trades with their sizes (gexsys/providers/lse_stream.py). The feed does not say who was the aggressor, and it
               hears only a part of the session's contracts: the share it heard is given with the count, and under HEARD there is none.

What it is not: a forecast. Public counts of the theory's best known rule, "80% of the days that come back into value cross it", found 39 to 57%, and
yesterday's most traded price is met about as often as any other price as far away (docs/methodology/15-auction.md). No level, grade or alert reads this.
Recount: tools/verify_auction.py.
"""
from __future__ import annotations

import gzip
import json
import logging
import statistics
import threading
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Optional, Sequence

from gexsys import marketcal

log = logging.getLogger("gexpro.auction")
TICK = 0.25
ROW = {"NQ": 10.0, "ES": 2.0}                # points
SHARE = 0.7                                  # of the contracts, the value area
APART, NEAR = 4, 0.9                         # rows, and of the most traded one's contracts
WHOLE_S = 660                                # the newest free candle is whole this long after its minute began
FROM_S, STEP_S, HOUR_S = 1800, 300, 3600     # value is drawn from half an hour after the open, every five minutes
FULL = 0.9                                   # of a session's minutes have to be there
BAND = {"NQ": 5.0, "ES": 1.0}                # points
TWICE, FRESH, USUAL, FIRST, AFTER = 2.0, 10, 60, 15, 5      # times the usual; minutes: of a new low or high, of the usual size, before the first, to the verdict
HEARD = 0.5                                  # of the exchange's contracts
DAYS = 5


def by_price(bars: Sequence, row: float) -> dict:
    """{row number: contracts} of minutes [start, open, high, low, close, volume]. Row k holds the prices from k x row up to the next."""
    per, out = round(row / TICK), defaultdict(float)
    for b in bars:
        if not b[5]:
            continue
        a, z = round(b[3] / TICK), round(b[2] / TICK)
        for k in range(a // per, z // per + 1):
            out[k] += b[5] * (min(z, k * per + per - 1) - max(a, k * per) + 1) / (z - a + 1)
    return dict(out)


def value(v: dict, share: float = SHARE) -> tuple[int, int, int]:
    """(the lowest row of value, the most traded one, the highest) of {row: contracts}."""
    lo, hi = min(v), max(v)
    top = min(range(lo, hi + 1), key=lambda k: (-v.get(k, 0), abs(k - (lo + hi) / 2), k))
    a = z = top
    got, want = v[top], share * sum(v.values()) * (1 - 1e-12)
    while got < want:
        up, down = v.get(z + 1, 0) if z < hi else -1, v.get(a - 1, 0) if a > lo else -1
        if up >= down:
            z, got = z + 1, got + up
        if down >= up:
            a, got = a - 1, got + down
    return a, top, z


def second(v: dict, top: int) -> Optional[int]:
    """Another row that traded nearly as much as the most traded one, set apart from it."""
    far = [k for k in v if abs(k - top) >= APART and v[k] >= NEAR * v[top]]
    return min(far, key=lambda k: (-v[k], k)) if far else None


def area(bars: Sequence, row: float) -> Optional[dict]:
    """Value of these minutes in prices, its edges no further than price went. None without a trade."""
    v = by_price(bars, row)
    if not v:
        return None
    a, top, z = value(v)
    two = second(v, top)
    return {"low": max(a * row, min(b[3] for b in bars)), "most": (top + .5) * row, "high": min((z + 1) * row, max(b[2] for b in bars)),
            "two": None if two is None else (two + .5) * row, "rows": [[k * row, round(v[k])] for k in sorted(v)], "contracts": round(sum(v.values()))}


def limits(d: date) -> tuple[float, float, float]:
    """(when the futures day of d begins, its cash open, its cash close), epoch s."""
    return marketcal.globex_day(d)[0].timestamp(), marketcal.rth_open_dt(d).timestamp(), marketcal.rth_close_dt(d).timestamp()


def session(bars: Sequence, d: date, row: float) -> dict:
    """A cash session's auction from the minutes there are of it: value (None before the first), the first hour, value every five minutes."""
    _, o, c = limits(d)
    cash = [b for b in bars if o <= b[0] < c]
    got = cash and area(cash, row)
    ends = marketcal.globex_day(d)[1].timestamp()
    if not got:
        return {"date": d.isoformat(), "from": o, "until": c, "ends": ends, "to": None, "whole": False, "value": None, "hour": None, "steps": []}
    to, hour = cash[-1][0] + 60, [b for b in cash if b[0] < o + HOUR_S]
    first = None
    if hour:
        hi, lo, later = max(b[2] for b in hour), min(b[3] for b in hour), [b for b in cash if b[0] >= o + HOUR_S]
        first = {"low": lo, "high": hi, "over": to >= o + HOUR_S, "above": next((b[0] for b in later if b[2] > hi), None),
                 "below": next((b[0] for b in later if b[3] < lo), None)}
    steps = []
    for t in range(int(o + FROM_S), int(to) + 1, STEP_S):
        x = area([b for b in cash if b[0] < t], row)
        if x:
            steps.append([t, x["low"], x["most"], x["high"]])
    return {"date": d.isoformat(), "from": o, "until": c, "ends": ends, "to": to, "open": cash[0][1], "top": max(b[2] for b in cash), "bottom": min(b[3] for b in cash),
            "close": cash[-1][4], "whole": to >= c and len(cash) >= FULL * (c - o) / 60, "value": got, "hour": first, "steps": steps}


def opened(p: float, before: dict) -> str:
    """Where a price stands against the session before."""
    if p > before["top"]:
        return "above range"
    if p < before["bottom"]:
        return "below range"
    return "above value" if p > before["value"]["high"] else "below value" if p < before["value"]["low"] else "inside value"


# -------------------------------------------------------------------------------------------- heavy trading at a new low or high
def heavy(by: dict, band: float, until: float) -> list:
    """[{t, side: -1 at a low, 1 at a high, p, size, times, end: held, through or open}] of {minute's start: {price in ticks: contracts}},
    of the minutes that ended by `until`."""
    ks = sorted(k for k in by if k + 60 <= until and by[k])
    w = round(band / TICK)
    lo, hi = [min(by[k]) for k in ks], [max(by[k]) for k in ks]
    ends = [(sum(n for p, n in by[k].items() if p <= lo[i] + w), sum(n for p, n in by[k].items() if p >= hi[i] - w)) for i, k in enumerate(ks)]
    out = []
    for i in range(FIRST, len(ks)):
        usual = statistics.median(n for e in ends[max(0, i - USUAL):i] for n in e)
        for side, new in ((-1, lo[i] <= min(lo[i - FRESH:i])), (1, hi[i] >= max(hi[i - FRESH:i]))):
            size = ends[i][side > 0]
            if not new or not usual or size < TWICE * usual:
                continue
            after = range(i + 1, min(i + 1 + AFTER, len(ks)))
            past = any(lo[j] < lo[i] - w / 2 for j in after) if side < 0 else any(hi[j] > hi[i] + w / 2 for j in after)
            out.append({"t": ks[i], "side": side, "p": (lo if side < 0 else hi)[i] * TICK, "size": round(size), "times": round(size / usual, 1),
                        "end": "through" if past else "held" if len(after) == AFTER else "open"})
    return out


class Trades:
    """The live feed's trades of one cash session, {market: {minute's start: {price in ticks: contracts}}}, from the files it saves about once a
    minute (LiveStream.save_futures). Each file is read once."""

    def __init__(self, folder: Path, d: date):
        _, self.lo, self.hi = limits(d)
        self.folder, self.seen, self.by, self.to = Path(folder) / d.isoformat(), set(), {m: defaultdict(Counter) for m in ROW}, 0.0

    def read(self) -> None:
        name = lambda t: datetime.fromtimestamp(t, marketcal.NY).strftime("%H%M%S")
        a, z = name(self.lo), name(self.hi + 600)
        for f in sorted(self.folder.glob("*.json.gz")):
            if f.name in self.seen or not a <= f.name[:6] <= z:
                continue
            try:
                rec = json.loads(gzip.decompress(f.read_bytes()))
                at = datetime.fromisoformat(rec["saved_at"]).timestamp()
            except (OSError, ValueError, KeyError, EOFError) as e:
                log.warning("auction: %s not read (%s)", f.name, type(e).__name__)
                self.seen.add(f.name)
                continue
            for m, mine in self.by.items():
                for t, p, n, *_ in rec.get(m) or []:
                    if n and self.lo <= t / 1000 < self.hi:
                        mine[int(t // 60000 * 60)][round(p / TICK)] += n
            self.seen.add(f.name)
            self.to = max(self.to, at)


class Auction:
    name = "auction"

    def __init__(self, workers: Callable[[], dict], heat, saved: Callable[[], Optional[Path]], clock: Callable[[], float] = time.time):
        """workers: the levels' (for the candles of their contract); heat: gexsys.heatmap.HeatmapCache; saved: the folder of the feed's trades, or None."""
        self.workers, self.heat, self.saved, self.clock = workers, heat, saved, clock
        self._lock = threading.Lock()
        self.kept: dict = {}                       # {date: Trades}, the newest few

    def _trades(self, d: date) -> Optional[Trades]:
        root = self.saved()
        if not root:
            return None
        got = self.kept.get(d) or self.kept.setdefault(d, Trades(root, d))
        if got.to < got.hi:
            got.read()
        for old in sorted(self.kept)[:-DAYS]:
            del self.kept[old]
        return got

    def answer(self, m: str, to: Optional[float] = None) -> tuple[int, dict]:
        """As it stands now, or as it stood at `to`: nothing later is counted."""
        w = next((w for w in self.workers().values() if w.cfg.market == m), None)
        h = w and self.heat.last(w, "1m")
        # value is made of volume, and the minutes that stand in where Yahoo has stopped have none
        cs = [c for c in (h or {}).get("candles") or [] if not h.get("feed_from") or c[0] < h["feed_from"]]
        if not cs:
            return 200, {"market": m, "why": "Yahoo sends no futures volume at the moment" if h and h.get("feed_from") else "the futures' minutes are not here yet"}
        now = to or self.clock()
        built = datetime.fromisoformat(h["built"]).timestamp()
        bars = [b for b in cs if b[0] + 60 <= now and (b is not cs[-1] or built >= b[0] + WHOLE_S)]
        row, today = ROW[m], marketcal.shown_day(datetime.fromtimestamp(now, timezone.utc))
        days, d = [], today
        while d and bars and len(days) < DAYS and limits(d)[1] >= bars[0][0]:
            got = session(bars, d, row)
            if got["whole"] or got["value"] and not days or d == today and now >= got["from"]:      # the running one from its bell on, its first minutes come late
                days.append(got)
            d = marketcal.previous_trading_day(d)
        days.reverse()
        for a, b in zip(days, days[1:]):
            b["opened"] = opened(b["open"], a) if b["value"] else None
        lo, o, _ = limits(today)
        night = [b for b in bars if lo <= b[0] < o]
        return 200, {"market": m, "row": row, "built": h["built"], "today": today.isoformat(), "from": lo, "open": o, "days": days, "asof": bars[-1][0] + 60 if bars else None,
                     "night": {"top": max(b[2] for b in night), "bottom": min(b[3] for b in night)} if night else None, "roll": marketcal.roll_week(today),
                     "heavy": self._heavy(m, bars, date.fromisoformat(days[-1]["date"]), now) if days else {"list": [], "why": "no session yet"}}

    def _heavy(self, m: str, bars: Sequence, d: date, now: float) -> dict:
        """Heavy trading of session d, with the share of the exchange's contracts the feed heard."""
        with self._lock:                           # a second window's question may read new trades into the same minutes
            t = self._trades(d)
            if not t or not t.by[m]:
                return {"list": [], "why": "the live feed's trades of this session are not on this PC"}
            by, until = t.by[m], min(now, t.to)
            both = [b for b in bars if b[5] and b[0] in by and b[0] + 60 <= until]
            heard = sum(sum(by[b[0]].values()) for b in both) / sum(b[5] for b in both) if both else None
            if heard is not None and heard < HEARD:
                return {"list": [], "heard": round(heard, 2), "why": f"the live feed heard only {heard:.0%} of the contracts"}
            return {"list": heavy(by, BAND[m], until), "heard": heard and round(heard, 2), "to": until, "band": BAND[m], "why": None}

    def page(self, q: dict) -> tuple[int, dict]:
        one = lambda k: (q.get(k) or [""])[0]
        m, to = one("market"), one("to")
        if m not in ROW or to and not to.isdecimal():
            return 400, {"error": "market has to be NQ or ES, to a time in seconds"}
        return self.answer(m, float(to) if to else None)

    def routes(self) -> dict:
        return {"/api/auction": self.page}

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def build_static(self, data: Path, state: Path) -> dict:
        return {}                                  # the live feed's trades stay on this PC

    def sources(self) -> list:
        return []                                  # the candles and the live feed have their own rows on Data health
