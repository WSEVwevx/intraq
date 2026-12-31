"""Level bubbles: what traded at a level while price was there, and what became of the orders that waited there (/api/level-bubbles, this PC only;
the owner, 30 Dec 2026: "make levels bubbles actually be bubbles ... have it be really good with level 2 data telling me accurate shit").

  visits    when price came to a level and how it ended is the level watch's own answer (gexpro/level_watch.py). Nothing here decides that again.
  traded    contracts of the live feed's trades (gexsys/providers/lse_stream.py, its files) within auction.BAND points of the level, in the busiest
            five minutes of the visit. `usual`: the same count at ordinary prices watched as long, in the hour before (`usual`); minutes the feed was
            away for are never taken for quiet ones: one in the visit, and there is no `times`; one before it, and the prices watched then are left out. `shape`: how that clock
            time stands against its hour before on the days before, by the exchange's own volume. times = size / (usual x shape), heavy from HEAVY on.
            The feed hears only a part of the contracts. That part cancels out in `times`; `size` is what was heard, no count of the exchange.
  orders    shares that waited in QQQ (NQ) or SPY (ES) on Nasdaq and NYSE Arca (gexpro/order_book.py): in the last look before price was there, and in
            the last one that still shows the whole place. And what traded there on the same two exchanges between these two, from Tradier's stream
            (gexpro/trade_stream.py hands every trade on). Whether they stood, were refilled, traded away or taken back follows from these three.
            A stream that was away for a part of it, or looks that do not reach back to before the visit, and nothing is said: a trade not heard
            would pass for orders taken back.
  waiting   the orders at the prices a page asks for, against what stood as far from the middle in the last hour, or on average anywhere on that side
            of the book when that is more.

What it is not: the side of a trade cannot be told from any of this (tested 28 and 29 Dec 2026), and nothing has shown that a level holds more often
after heavy trading or refilled orders. No level, grade or alert's rule reads it.

Every time is the exchange's own: this PC's clock runs seconds ahead and is never compared with them. No look-ahead: an answer as of a minute reads nothing
after it. The looks at the book and the ETFs' trades are kept in memory only, for the running day, never written down: about 0.6 kB a look (some
54,000 in a session, 32 MB) and 16 bytes a trade (some 10 MB a day for both), with MOST_LOOKS and MOST_TRADES as the end of it.
Recount: tools/verify_level_bubbles.py.
"""
from __future__ import annotations

import gzip
import json
import logging
import statistics
import threading
import time
import zlib
from array import array
from bisect import bisect_left, bisect_right
from collections import Counter, deque
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, Optional, Sequence

from gexsys import marketcal
from gexsys.providers.moomoo import UNIT

from .auction import BAND, HEARD, TICK, WHOLE_S
from .order_book import SYMBOL

log = logging.getLogger("gexpro.level_bubbles")
RUN, HOUR, LONGEST, ANCHORS = 5, 60, 30, 15          # minutes: of the busiest stretch, before the visit, of a visit at most for the usual; prices the usual needs
HEAVY = 2.0                                  # times the usual
AFTER, SESSIONS, EARLIER = 15, 3, 5          # the minutes from the visit on the shape looks at; earlier sessions it needs, and takes
KNOWN = 10                                   # of the exchange's minutes, before the share the feed heard is judged
SAME_S, SAME = 180, 0.0003                   # a heavy line's visit this near a named level's, in time and price, is that one's
ELSEWHERE = 0.002                            # the feed's prices this far from the level in the visit's own minute: another contract
AT = 0.01                                    # of the day's expected move: price is at the level (visits.AT)
OLD_S, LOOKS = 10.0, 5                       # the look before price came is no older; looks there have to be in a visit
MOST = 0.7                                   # of the orders still there: they stood
LATE_S = 15.0                                # a trade of the ETF has come by then; a stream silent for longer is taken as away
FRESH_S = 15.0                               # the newest look is told as now for so long, by when it came
WAIT_S = 15.0                                # what waits now is the middle of so many seconds: orders come and go within one (30 Dec 2026)
STEP_S, HOUR_S, ENOUGH = 10.0, 3600.0, 60    # the last hour's looks for what usually waits: one every STEP_S, so many at least
PRICES = 24                                  # a page may ask for
DAYS = 4                                     # futures days of trades kept in memory
AHEAD_S = 120.0                              # this PC's clock is never so far behind the exchange's
MOST_LOOKS, MOST_TRADES = 60_000, 1_500_000  # a market
READ_S, PAUSE = 10.0, 40                     # how often the running day's new files are read; files before other threads get a turn
AGAIN_S = 900                                # a day the archive does not have yet is looked for again after this long
FINE = frozenset("@ FITEY")                  # the letters of a trade of the running market: no auction, no average or late price
VENUES = frozenset("QP")                     # Tradier's letters for Nasdaq and NYSE Arca
BEHIND_S = 3                                 # this PC's clock may be this far behind the exchange's when it writes down a new connection
EPS = 1e-9


# ------------------------------------------------------------------------------------------------ contracts at a price
def pack(count: dict) -> tuple:
    """{price in ticks: contracts} of a minute as (its prices in order, the contracts below each of them, and all)."""
    ps, cum = array("i", sorted(count)), array("d", [0.0])
    for p in ps:
        cum.append(cum[-1] + count[p])
    return ps, cum


def near(minute: Optional[tuple], v: float, band: float) -> float:
    """Contracts of a packed minute within `band` of the price v."""
    if not minute:
        return 0.0
    ps, cum = minute
    return cum[bisect_right(ps, (v + band) / TICK + EPS)] - cum[bisect_left(ps, (v - band) / TICK - EPS)]


def best5(by: dict, v: float, a: int, z: int, to: int, band: float, skip: Iterable = ()) -> tuple[float, Optional[int]]:
    """(the most contracts within band of v in RUN minutes in a row that begin in a minute from a to z, when the first such stretch begins).
    to: the newest whole minute, nothing after it counts. skip: minutes that never do."""
    n = [near(by.get(k), v, band) if k <= to and k not in skip else 0.0 for k in range(a, z + 60 * RUN, 60)]
    if a > to or z < a:
        return 0.0, None
    sums = [sum(n[i:i + RUN]) for i in range(min(z, to) // 60 - a // 60 + 1)]
    i = max(range(len(sums)), key=lambda i: (sums[i], -i))
    return sums[i], a + 60 * i


def usual(by: dict, close: dict, first: int, lasts: int, lo: int, band: float, skip: Iterable = (), cut: Iterable = ()) -> Optional[float]:
    """The median over the anchors of the hour before the minute `first`: best5 at the last price before the anchor, watched for `lasts` minutes. Every
    one is over before `first`. None with fewer than ANCHORS of them. close: {minute: its last price}; lo: the futures day's beginning; cut: minutes
    the feed was away for: an anchor with one of them in its own minutes is none."""
    d, out = min(lasts, LONGEST), []
    for a in range(max(first - 60 * HOUR, lo + 60), first - 60 * (d + RUN - 1), 60):
        p = next((close[k] for k in range(a - 60, lo - 1, -60) if k in close), None)
        if p is not None and not any(k in cut for k in range(a - 60, a + 60 * (d + RUN - 1), 60)):
            out.append(best5(by, p, a, a + 60 * (d - 1), first - 60, band, skip)[0])
    return statistics.median(out) if len(out) >= ANCHORS else None


def shape(first: int, day: tuple, earlier: Sequence) -> Optional[float]:
    """How much trades from this clock time on, against the hour before it, on the days before: the median. day: (its beginning, open and close,
    epoch s) as `hours`; earlier: [(hours, {minute: the exchange's contracts})], newest first. A minute stands as far from its own day's open. Half
    of the minutes have to be there."""
    out, (lo, o, _) = [], day
    for (lo1, o1, c1), vol in earlier:
        at, skip = o1 + first - o, rush((lo1, o1, c1))
        before, after = ([k for k in range(a, z, 60) if k not in skip] for a, z in ((max(at - 60 * HOUR, o1 + lo - o), at), (at, at + 60 * AFTER)))
        x, y = [vol[k] for k in before if vol.get(k)], [vol[k] for k in after if vol.get(k)]
        if len(x) >= max(ANCHORS, len(before) / 2) and y and len(y) >= len(after) / 2:
            out.append(statistics.mean(y) / statistics.mean(x))
        if len(out) == EARLIER:
            break
    return statistics.median(out) if len(out) >= SESSIONS else None


def hours(d: date) -> tuple[int, int, int]:
    """(when the futures day of d begins, the evening before; its cash open; its cash close), epoch s."""
    return int(marketcal.globex_open(d).timestamp()), int(marketcal.rth_open_dt(d).timestamp()), int(marketcal.rth_close_dt(d).timestamp())


def rush(day: tuple) -> frozenset:
    """The first and the last minute of the cash session: busy on any day, so never counted."""
    return frozenset((day[1], day[2] - 60))


def traded(feed: "Feed", m: str, v: dict, to: int, earlier: Sequence, exchange: dict) -> dict:
    """{"t", "size", "usual", "shape", "times", "why"} of a visit as of the minute `to` (the newest whole one). exchange: {minute: contracts} of that day."""
    by, day, band = feed.by[m], feed.day, BAND[m]
    skip, first = rush(day), int(v["at"]) // 60 * 60
    z = to if v["end"] is None else min(to, int(v["end"]) // 60 * 60)
    out = {"t": None, "size": 0, "usual": None, "shape": None, "times": None, "why": None}
    if first > to:
        return dict(out, why="its first minute is not over yet")
    last, begin = min(to, z + 60 * (RUN - 1)), max(first - 60 * HOUR, day[0])
    size, at = best5(by, v["price"], first, z, last, band, skip)
    whole = min(at + 60 * RUN, last + 60)
    out.update(t=(at + whole) // 2, size=round(size))
    span = range(begin, last + 60, 60)
    if any(k in feed.cut for k in range(first, last + 60, 60)):
        return dict(out, why="the live feed was away for a moment then")
    here = by.get(first) and [p * TICK for p in by[first][0]]
    if here and not here[0] - ELSEWHERE * v["price"] <= v["price"] <= here[-1] + ELSEWHERE * v["price"]:
        return dict(out, size=0, why="the live feed is in another futures contract than the levels")
    share = heard(feed.total[m], exchange, span)
    if share is not None and share < HEARD:
        return dict(out, why=f"the live feed heard only {share:.0%} of the contracts then")
    u = usual(by, feed.close[m], first, (z - first) // 60 + 1, day[0], band, skip, feed.cut)
    if not u:
        return dict(out, why="the live feed was away in the hour before" if any(k in feed.cut for k in span) else "too little traded in the hour before to say what is usual")
    out["usual"] = round(u)
    s = shape(first, day, earlier)
    if not s:
        return dict(out, why=f"the exchange's volume at this time is not known for {SESSIONS} earlier days")
    return dict(out, shape=round(s, 3), times=round(size / (u * s), 1))


def heard(mine: dict, exchange: dict, span: Iterable) -> Optional[float]:
    """The part of the exchange's contracts the feed heard in these minutes, None while too few of them are known."""
    both = [k for k in span if exchange.get(k)]
    return sum(mine.get(k, 0) for k in both) / sum(exchange[k] for k in both) if len(both) >= KNOWN else None


def places(named: Sequence, lines: Sequence) -> list:
    """The visits of both lists as one bubble each, oldest first: a heavy line's that is the same as a named level's goes into it."""
    keep = ("price", "from", "at", "end", "ended", "n")
    out = [dict({k: v[k] for k in keep}, names=list(v["names"]), heavy=False, em=abs(v["turned"] - v["price"]) / .25) for v in named]
    for v in lines:
        twin = [x for x in out if x["names"] and abs(x["at"] - v["at"]) <= SAME_S and abs(x["price"] - v["price"]) <= SAME * v["price"]]
        if twin:
            min(twin, key=lambda x: (abs(x["price"] - v["price"]), abs(x["at"] - v["at"])))["heavy"] = True
        else:
            out.append(dict({k: v[k] for k in keep}, names=[], heavy=True, em=abs(v["turned"] - v["price"]) / .25))
    return sorted(out, key=lambda x: (x["at"], x["price"]))


# ------------------------------------------------------------------------------------------------ orders
class Look:
    """One answer of the book as order_book.merged gives it, packed: t (the moment all of it stood, moomoo's), mid, fut, reach, the rows."""
    __slots__ = ("t", "mid", "fut", "lo", "hi", "_rows")

    def __init__(self, got: dict):
        self.t, self.mid, self.fut, (self.lo, self.hi) = got.get("at") or got["t"], got["mid"], got["fut"], got["reach"]
        buy = [(round(p * UNIT), round(n)) for s, p, n in got["rows"] if s > 0]
        sell = [(round(p * UNIT), round(n)) for s, p, n in got["rows"] if s < 0]
        self._rows = zlib.compress(array("Q", [len(buy), *(x for r in sorted(buy) + sorted(sell) for x in r)]).tobytes(), 1)

    def sides(self) -> dict:
        """{1 to buy or -1 to sell: (prices in order, shares below each of them, and all)}."""
        x = array("Q")
        x.frombytes(zlib.decompress(self._rows))
        out, cut = {}, 1 + 2 * x[0]
        for side, a in ((1, x[1:cut]), (-1, x[cut:])):
            cum = array("Q", [0])
            for n in a[1::2]:
                cum.append(cum[-1] + n)
            out[side] = a[::2], cum
        return out

    def zone(self, v: float, band: float) -> tuple[float, float]:
        """v and band points to both sides of it, in the ETF's price of this look."""
        return (v - band) * self.mid / self.fut, (v + band) * self.mid / self.fut

    def shares(self, side: int, a: float, z: float, sides: Optional[dict] = None) -> Optional[int]:
        """Shares on that side from a to z, None when that is not wholly inside the reach."""
        if a < self.lo - EPS or z > self.hi + EPS:
            return None
        ps, cum = (sides or self.sides())[side]
        return int(cum[bisect_right(ps, z * UNIT + 1e-6)] - cum[bisect_left(ps, a * UNIT - 1e-6)])

    def strip(self, side: int, band: float, sides: Optional[dict] = None) -> float:
        """The shares of a strip as wide as a level's zone, on average over that side of the book, from the middle to the end of its reach."""
        far = self.mid - self.lo if side > 0 else self.hi - self.mid
        return (sides or self.sides())[side][1][-1] * 2 * band * self.mid / self.fut / far if far > EPS else 0.0

    def raw(self) -> dict:
        rows = [[s, p / UNIT, cum[i + 1] - cum[i]] for s, (ps, cum) in self.sides().items() for i, p in enumerate(ps)]
        return {"t": self.t, "mid": self.mid, "fut": self.fut, "reach": [self.lo, self.hi], "rows": rows}


class Tape:
    """An ETF's trades on Nasdaq and NYSE Arca by their own time: 8 bytes of time, 4 of price, 4 of shares. `on`: the stretches the stream was
    heard without a break, from the first trade after each connection to the newest, by the trades' own time."""

    def __init__(self) -> None:
        self.t, self.p, self.n = array("d"), array("I"), array("I")
        self.on, self.away = [], True

    def mark(self, t: float) -> None:
        """A trade of either ETF at t has come: the stream is heard up to then."""
        if not self.away:
            self.on[-1][1] = max(t, self.on[-1][1])
        elif not self.on or t > self.on[-1][1]:            # one from before the hole does not end it
            self.on.append([t, t])
            self.away = False

    def heard(self, a: float, z: float) -> Optional[float]:
        """Up to when, z at most, all trades from a on are known; None when the stream was away for a part of that. The newest second may still
        be on its way: then it is the newest trade's time."""
        for i, (s, e) in enumerate(self.on):
            if s <= a <= e:
                return min(z, e) if z <= e or not self.away and i == len(self.on) - 1 and z <= e + LATE_S else None
        return None

    def add(self, t: float, p: float, n: float) -> None:
        i = bisect_right(self.t, t) if self.t and t < self.t[-1] else len(self.t)
        for a, x in ((self.t, t), (self.p, round(p * UNIT)), (self.n, round(n))):
            a.insert(i, x)
        if len(self.t) > MOST_TRADES:
            for a in (self.t, self.p, self.n):
                del a[:MOST_TRADES // 10]
            self.on = [[max(s, self.t[0]), e] for s, e in self.on if e > self.t[0]]

    def between(self, a: float, z: float) -> list:
        """[(time, price, shares)] after a, up to z."""
        i, j = bisect_right(self.t, a), bisect_right(self.t, z)
        return [(t, p / UNIT, n) for t, p, n in zip(self.t[i:j], self.p[i:j], self.n[i:j])]

    def inside(self, a: float, z: float, lo: float, hi: float) -> int:
        """Shares traded after a, up to z, at prices from lo to hi."""
        i, j = bisect_right(self.t, a), bisect_right(self.t, z)
        lo, hi = lo * UNIT - 1e-5, hi * UNIT + 1e-5
        return sum([n for p, n in zip(self.p[i:j], self.n[i:j]) if lo <= p <= hi])


def counts(price: float, size: float, exch: str, flag: str) -> bool:
    """A trade of the running market on one of the two exchanges whose orders are read."""
    return exch in VENUES and len(exch) == 1 and price > 0 and size > 0 and set(flag) <= FINE


def span(looks: Sequence, v: dict) -> Optional[tuple[int, int, int, int]]:
    """(the last look before the visit's first minute, the one before price came, the first one with price at the level, the last one of the visit
    so far) as places in `looks`, oldest first. No pause from the first of them to the third, else price may have been there unseen."""
    side, edge, until = 1 if v["from"] == "above" else -1, AT * v["em"] + 1e-6, float("inf") if v["end"] is None else v["end"] + 60
    a = bisect_left(looks, v["at"], key=lambda x: x.t)
    z = bisect_left(looks, until, key=lambda x: x.t)
    i = next((i for i in range(a, z) if side * (looks[i].fut - v["price"]) <= edge), None)
    g = bisect_right(looks, v["at"], key=lambda x: x.t) - 1
    if not i or g < 0 or z - i < LOOKS:
        return None
    g = min(g, i - 1)
    if v["at"] - looks[g].t > OLD_S or any(looks[k + 1].t - looks[k].t > OLD_S for k in range(g, i)):
        return None
    return g, i - 1, i, z - 1


def orders(looks: Sequence, inside: Callable[[float, float, float, float], int], v: dict, band: float,
           heard: Callable[[float, float], Optional[float]] = lambda a, z: z) -> Optional[dict]:
    """What became of the orders at the level of a visit; None when it cannot be told. inside, heard: Tape's, of the ETF's trades."""
    s = span(looks, v)
    if not s:
        return None
    side, (_, b, i, z) = 1 if v["from"] == "above" else -1, s
    until = heard(looks[b].t, looks[z].t)
    if until is None:
        return None
    while looks[z].t > until:                              # a look whose trades are still on their way says "gone" too early
        z -= 1
    amount = lambda k: looks[k].shares(side, *looks[k].zone(v["price"], band))
    before = amount(b)
    end, after = next(((k, n) for k in range(z, i - 1, -1) if (n := amount(k)) is not None), (None, None))
    if not before or end is None:
        return None
    traded = sum(inside(looks[k].t, looks[k + 1].t, *looks[k].zone(v["price"], band)) for k in range(b, end))      # each trade where the look before it puts the level, from the look `before` on
    return {"before": before, "after": after, "traded": traded, "left": round(after / before, 2), **told(before, after, traded), "to": looks[end].t}


def told(before: int, after: int, traded: int) -> dict:
    """traded holds both sides' trades, so of the missing orders at least `pulled` were taken back."""
    if after >= MOST * before:
        return {"told": "refilled" if traded >= before else "stood", "pulled": 0}
    gone = before - after - traded
    return {"told": "eaten", "pulled": 0} if gone <= 0 else {"told": "pulled", "pulled": gone}


def waits(last: Sequence, hour: Sequence, prices: Iterable[float], band: float) -> list:
    """[{"price", "side", "shares", "times"}] of the orders at these prices now: the median over `last`, the looks of the last WAIT_S, the newest at
    the end, as far as the futures stood within half a band of where they are now; a price outside its reach is left out. hour: [(Look, its sides())] of the last hour, one every STEP_S or more. times: against the
    median of what stood on that side as far from the middle, or of what a strip as wide holds on average on that side, whichever is more. At night
    nearly all orders stand close to the price and almost none a little farther out: against the first alone, one order that nobody touched
    grew to hundreds of times the usual as price moved away from it."""
    now = last[-1]
    out, each = [], [(x, x.sides()) for x in last if abs(x.fut - now.fut) <= band / 2 + EPS]
    for v in prices:
        side, (a, z) = 1 if v <= now.fut else -1, now.zone(v, band)
        if a < now.lo - EPS or z > now.hi + EPS:
            continue
        n = round(statistics.median(x for look, s in each if (x := look.shares(side, *look.zone(v, band), s)) is not None))
        stood = [x for look, s in hour if (x := look.shares(side, a - now.mid + look.mid, z - now.mid + look.mid, s)) is not None]
        mid = max(statistics.median(stood), statistics.median(look.strip(side, band, s) for look, s in hour)) if len(stood) >= ENOUGH else 0
        out.append({"price": v, "side": side, "shares": n, "times": round(n / mid, 1) if mid else None})
    return out


# ------------------------------------------------------------------------------------------------ the feed's files
class Feed:
    """The live feed's trades of one futures day, from its reopen the evening before to its halt, for both markets, from the files it saves
    about once a minute (LiveStream.save_futures). Each file is read once."""

    def __init__(self, folder: Path, d: date):
        self.day, self.folder, self.d = hours(d), Path(folder), d
        self.hi = int(marketcal.globex_day(d)[1].timestamp())
        self.by: dict = {m: {} for m in BAND}        # {market: {minute: pack}}
        self.close: dict = {m: {} for m in BAND}     # {market: {minute: its last price}}
        self.total: dict = {m: {} for m in BAND}     # {market: {minute: contracts}}
        self.cut: set = set()                        # minutes the feed did not stand all through
        self.to = 0.0                                # the newest trade's own time, once all that came with it is counted
        self._newest = 0.0                           # the same while files are being read
        self.ready = False                           # read to the end at least once
        self._seen: set = set()
        self._open: dict = {m: {} for m in BAND}     # {market: {minute: Counter}} of the minutes that can still get a trade
        self._at: dict = {m: {} for m in BAND}       # {market: {minute: time of its last price}}
        self._heard = float(self.day[0])             # up to when it stood
        self._one = threading.Lock()

    def files(self) -> list:
        lo, hi = (datetime.fromtimestamp(t, marketcal.NY) for t in (self.day[0], self.hi + 600))
        days = [lo.date() + timedelta(days=i) for i in range((hi.date() - lo.date()).days + 1)]
        return [f for x in days for f in sorted((self.folder / x.isoformat()).glob("*.json.gz"))
                if f"{lo:%Y-%m-%d%H%M%S}" <= f"{x}{f.name[:6]}" <= f"{hi:%Y-%m-%d%H%M%S}" and (x, f.name) not in self._seen and not self._seen.add((x, f.name))]

    def read(self, rest: Callable[[], None] = lambda: None) -> None:
        """The files there are since the last time. rest: called now and then, so that a page's thread gets its turn."""
        with self._one:
            for i, f in enumerate(self.files()):
                try:
                    rec = json.loads(gzip.decompress(f.read_bytes()))
                    at = datetime.fromisoformat(rec["saved_at"]).timestamp()
                    since = datetime.fromisoformat(rec["since"]).timestamp() if rec.get("since") else at
                    self._file(rec, at, since)
                except (OSError, ValueError, KeyError, TypeError, EOFError) as e:      # what it held is a hole, up to the next file's own minutes
                    log.warning("level bubbles: %s not read (%s)", f.name, type(e).__name__)
                    self._broken = True
                if i % PAUSE == PAUSE - 1:
                    rest()
            for m, mine in self._open.items():
                for k, count in mine.items():
                    self.by[m][k], self.total[m][k] = pack(count), sum(count.values())
                for k in [k for k in mine if k < self._newest - 180]:
                    del mine[k]
            self.to = self._newest                   # last: a page that asks meanwhile takes no minute for whole that is still being counted
            self.ready = True

    _broken = False

    def _file(self, rec: dict, at: float, since: float) -> None:
        ts = [r[0] / 1000 for m in BAND for r in rec.get(m) or []]
        if self._broken or since > self._heard:      # a new connection, or files that could not be read: the minutes from the last trade known on
            until = min((t for t in ts if t >= self._heard), default=at) if self._broken else since + BEHIND_S
            self.cut.update(range(int(min(self._heard, self._newest or self._heard)) // 60 * 60, int(until) + 1, 60))
        self._heard, self._broken = max(self._heard, at), False
        for m, mine in self._open.items():
            for t, p, n, *_ in rec.get(m) or []:
                t /= 1000
                if not self.day[0] <= t < self.hi:
                    continue
                k = int(t) // 60 * 60
                if k not in mine:
                    mine[k] = self._unpacked(m, k)
                if n:
                    mine[k][round(p / TICK)] += n
                if t >= self._at[m].get(k, 0):
                    self._at[m][k], self.close[m][k] = t, p
                self._newest = max(self._newest, t)

    def _unpacked(self, m: str, k: int) -> Counter:
        ps, cum = self.by[m].get(k) or ((), (0,))
        return Counter({p: cum[i + 1] - cum[i] for i, p in enumerate(ps)})

    def newest(self) -> int:
        """The newest whole minute: a trade after it has come."""
        return min(int(self.to) // 60 * 60, self.hi) - 60


# ------------------------------------------------------------------------------------------------ the component
def archive(days: Iterable[date]) -> dict:
    """{(market, day): {minute: the exchange's contracts}} of these days, from the public archive's 1-minute candles."""
    from .catchup import read_branch
    from .rules import ARCHIVE
    want = {f"days/{d}/{m}F-1m.json": (m, d) for d in days for m in BAND}
    return {want[f]: {b[0]: b[5] for b in json.loads(x)["bars"] if b[5]} for f, x in read_branch(ARCHIVE, want.__contains__).items()}


class LevelBubbles:
    name = "level_bubbles"

    def __init__(self, watch: Callable[[str, Optional[date]], tuple], candles: Callable[[str], Optional[dict]], saved: Callable[[], Optional[Path]],
                 login: Callable[[], bool] = lambda: False, clock: Callable[[], float] = time.time, archived: Callable[[Iterable[date]], dict] = archive):
        """watch: LevelWatch.answer; candles(market): the newest free 1-minute candles (HeatmapCache.last); saved: the folder of the feed's trades,
        or None; login: whether moomoo is connected; archived: `archive`."""
        self.watch, self.candles, self.saved, self.login, self.clock, self.archived = watch, candles, saved, login, clock, archived
        self._stop, self._lock, self._past = threading.Event(), threading.RLock(), threading.Lock()
        self._feeds: dict = {}                     # {day: Feed}
        self._volume: dict = {}                    # {(market, day): {minute: contracts}} of the archive
        self._again: dict = {}                     # {day: when the archive may be looked into for it once more}
        self._kept: dict = {}                      # {(market, day, visit ...): traded()} of visits that are over
        self._until = 0.0                          # the running day's end: the next reopen
        self._new_day()

    def _new_day(self) -> None:
        self.looks: dict = {m: [] for m in BAND}
        self.hour: dict = {m: deque() for m in BAND}       # [(Look, its sides())], one every STEP_S
        self.came: dict = {}                               # {market: when its newest look came, by this PC's clock}
        self.tapes: dict = {s: Tape() for s in SYMBOL.values()}
        self.fates: dict = {}                              # {(market, visit ...): orders()} of visits that are over

    # ---------------------------------------------------------------- what the others hand on
    def _turn(self, t: float) -> None:
        """What is kept is the running day's: at the reopen it starts anew. Under the lock."""
        if t >= self._until:
            if self._until:
                self._new_day()
            d = marketcal.shown_day(datetime.fromtimestamp(t, timezone.utc)) + timedelta(days=1)
            while not marketcal.is_trading_day(d):
                d += timedelta(days=1)
            self._until = marketcal.globex_open(d).timestamp()

    def look(self, m: str, got: dict) -> None:
        """A readable answer of the book (order_book.merged). One no newer than the last says nothing new."""
        if not got.get("rows") or not (got.get("at") or got.get("t")):
            return
        x = Look(got)
        if x.t > self.clock() + AHEAD_S:                       # a time from the future would shut out all that follow
            return
        with self._lock:
            mine = self.looks[m]
            if mine and x.t <= mine[-1].t:
                return
            self._turn(x.t)
            mine, hour = self.looks[m], self.hour[m]
            mine.append(x)
            self.came[m] = self.clock()
            if len(mine) > MOST_LOOKS:
                del mine[:MOST_LOOKS // 10]
            if not hour or x.t >= hour[-1][0].t + STEP_S:
                hour.append((x, x.sides()))
            while hour[0][0].t < x.t - HOUR_S:
                hour.popleft()

    def trade(self, symbol: str, t: float, price: float, size: float, exch: str, flag: str) -> None:
        """Every trade of SPY and QQQ as Tradier's stream brings it (TradeStream.tap)."""
        if counts(price, size, exch, flag):
            with self._lock:
                self._turn(t)
                self.tapes[symbol].add(t, price, size)
                for tape in self.tapes.values():
                    tape.mark(t)

    def cut(self) -> None:
        """The stream ended (TradeStream.cut): what trades until the next trade that comes is not known."""
        with self._lock:
            for tape in self.tapes.values():
                tape.away = True

    # ---------------------------------------------------------------- what it is counted from
    def today(self) -> date:
        return marketcal.shown_day(datetime.fromtimestamp(self.clock(), timezone.utc))

    def feed(self, d: date) -> Optional[Feed]:
        """The day's trades. The running day's are read by the loop, a past day's here, once."""
        root = self.saved()
        if not root:
            return None
        with self._past:
            got = self._feeds.get(d)
            if got is None:
                got = self._feeds[d] = Feed(root, d)
                for old in [x for x in self._feeds if x not in (d, self.today())][:-(DAYS - 2)]:
                    del self._feeds[old]
        if d < self.today() and not got.ready:
            got.read()
        return got

    def _earlier(self, d: date) -> list:
        """The trading days before d with the same cash hours, newest first."""
        out, x, (_, o, c) = [], d, hours(d)
        while len(out) < EARLIER:
            x = marketcal.previous_trading_day(x)
            if hours(x)[2] - hours(x)[1] == c - o:
                out.append(x)
        return out

    def fill(self, d: date) -> None:
        """The exchange's minutes of d and the days before it from the archive, each once. A day not in it yet is looked for again now and then."""
        now = time.monotonic()
        want = {x for x in [d, *self._earlier(d)] if x < self.today() and not all((m, x) in self._volume for m in BAND) and now >= self._again.get(x, 0.0)}
        if want:
            self._again.update(dict.fromkeys(want, now + AGAIN_S))
            try:
                self._volume.update(self.archived(want))
            except Exception as e:                           # noqa: BLE001 - the app's own candles still have the last days
                log.warning("level bubbles: the archive's minutes: %s", f"{type(e).__name__}: {e}"[:160])

    def exchange(self, m: str) -> Callable[[date], dict]:
        """day -> {minute: the exchange's own contracts}: the archive's once they are there, else the app's newest candles."""
        h = self.candles(m) or {}
        cs = h.get("candles") or []
        built = datetime.fromisoformat(h["built"]).timestamp() if h.get("built") else 0.0
        mine = {b[0]: b[5] for b in cs if len(b) > 5 and b[5] and (b is not cs[-1] or built >= b[0] + WHOLE_S)}

        def of(d: date) -> dict:
            lo, hi = hours(d)[0], marketcal.globex_day(d)[1].timestamp()
            return self._volume.get((m, d)) or {k: n for k, n in mine.items() if lo <= k < hi}
        return of

    # ---------------------------------------------------------------- the answer
    def answer(self, m: str, d: Optional[date] = None, at: Sequence[float] = (), raw: Optional[int] = None) -> tuple[int, dict]:
        """raw: for the recount, also what one visit's orders (that began then) and `waiting` were counted from."""
        today = self.today()
        d = min(d or today, today)
        out = {"market": m, "day": d.isoformat(), "live": d == today, "asof": None, "band": BAND[m], "symbol": SYMBOL[m], "heard": None, "why": None,
               "bubbles": [], "waiting": None, "login": self.login()}
        code, w = self.watch(m, d)
        if code != 200:
            return 200, dict(out, why=w.get("why") or w.get("error") or "the levels are not ready yet")
        feed, visits = self.feed(d), places(w["tests"], w["visits"])
        out["live"] = d == today and not (w.get("stopped") or {}).get("why") == "over"
        if feed and feed.ready:
            if d < today:
                self.fill(d)
            of = self.exchange(m)
            to, now, earlier = feed.newest(), of(d), [(hours(x), of(x)) for x in self._earlier(d)]
            share = heard(feed.total[m], now, range(feed.day[0], to + 60, 60))
            out.update(asof=max(to + 60, feed.day[0]), heard=share and round(share, 2))
            each = [self._traded(feed, m, v, to, earlier, now) for v in visits]
        else:
            out["why"] = "the day's futures trades are being read" if feed else "the live feed of the futures is not switched on"
            each = [{"t": None, "size": None, "usual": None, "shape": None, "times": None, "why": out["why"]} for _ in visits]
        with self._lock:                                   # copies: a look can come meanwhile
            looks, hour = (self.looks[m][:], list(self.hour[m])) if d == today else ([], [])
            newest = looks[-1] if looks and self.clock() - self.came[m] <= FRESH_S else None
        for v, x in zip(visits, each):
            em = v.pop("em")
            with self._lock if raw == v["at"] else nullcontext():      # no trade between an answer and what it is recounted from
                out["bubbles"].append({**v, **x, "orders": self._orders(m, looks, dict(v, em=em)) if looks else None})
                if raw == v["at"] and (s := span(looks, dict(v, em=em)) if looks else None):
                    out.setdefault("raw", []).append({"price": v["price"], "em": em, "looks": [x.raw() for x in looks[s[0]:s[3] + 1]],
                                                      "heard": [list(x) for x in self.tapes[SYMBOL[m]].on],
                                                      "trades": self._tape(m, "between", looks[s[0]].t, looks[s[3]].t)})
        if newest and out["login"] and out["live"]:
            last = looks[-1:]
            for x in reversed(looks[-int(WAIT_S) * 2:-1]):
                if newest.t - x.t > WAIT_S:
                    break
                last.insert(0, x)
            out["waiting"] = {"asof": newest.t, "list": waits(last, hour, list(at)[:PRICES], BAND[m])}
            if raw is not None:
                out["hour"] = {"now": [x.raw() for x in last], "looks": [x.raw() for x, _ in hour]}
        return 200, out

    def _tape(self, m: str, what: str, *a):
        with self._lock:
            return getattr(self.tapes[SYMBOL[m]], what)(*a)

    def _orders(self, m: str, looks: Sequence, v: dict) -> Optional[dict]:
        """orders(), kept once the visit is over and the trades of its last seconds have come."""
        key, over = (m, v["price"], v["at"], v["end"]), v["end"] is not None and looks[-1].t > v["end"] + 60 + LATE_S
        if over and key in self.fates:
            return self.fates[key]
        got = orders(looks, lambda *a: self._tape(m, "inside", *a), v, BAND[m], lambda *a: self._tape(m, "heard", *a))
        if over and got:                                   # an unknown one costs nothing to look at again, and the next trade may show there was no hole
            self.fates[key] = got
        return got

    def _traded(self, feed: Feed, m: str, v: dict, to: int, earlier: Sequence, exchange: dict) -> dict:
        """traded(), kept while nothing it is counted from can change."""
        last = min(to, (v["end"] or to) + 60 * (RUN - 1))
        key = m, feed.d, v["price"], v["at"], v["end"], last, min(last, max(exchange, default=0)), sum(1 for _, x in earlier if x)
        if key not in self._kept:
            if len(self._kept) > 2000:
                self._kept.clear()
            self._kept[key] = traded(feed, m, v, to, earlier, exchange)
        return dict(self._kept[key])

    # ---------------------------------------------------------------- the component's own
    def page(self, q: dict) -> tuple[int, dict]:
        one = lambda k: (q.get(k) or [""])[0]
        m = one("market") or "NQ"
        try:
            d, at = date.fromisoformat(one("day")) if one("day") else None, [float(x) for x in one("at").split(",") if x]
            raw = int(one("raw")) if one("raw") else None
        except ValueError:
            m = ""
        if m not in BAND or not all(0 < x < 1e6 for x in at):
            return 400, {"error": "market is NQ or ES, day a date like 2026-12-28, at prices with commas between them"}
        return self.answer(m, d, at, raw)

    def routes(self) -> dict:
        return {"/api/level-bubbles": self.page}

    def start(self) -> None:
        def loop() -> None:
            wait = 1.0
            while not self._stop.wait(wait):
                wait = READ_S
                try:
                    d = self.today()
                    feed = self.feed(d)
                    if feed:
                        feed.read(lambda: self._stop.wait(0.02))
                        self.fill(d)
                except Exception:                            # noqa: BLE001 - the loop must outlive any error
                    log.exception("level bubbles: the day's trades")
                    wait = 60.0
        threading.Thread(target=loop, daemon=True, name="level-bubbles").start()

    def stop(self) -> None:
        self._stop.set()

    def build_static(self, data: Path, state: Path) -> dict:
        return {}                                            # the feed's trades and the orders stay on this PC

    def sources(self) -> list:
        return []                                            # the feed, the stream and the order book have their own rows on Data health
