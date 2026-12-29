"""What price did at a line: it came to it, turned there, or went through. One rule for everything that says so: the level watch
(gexpro/level_watch.py), the finish lines in Director and the trial of the heavy lines (gexpro/heavy_trial.py). In here is no
clock, no file and no memory: the same minutes and the same calculations always give the same visits, so a restart loses nothing.

Distances are parts of the day's expected move (em, in the futures' points), as the look back of 28 Dec 2026 fixed them:

  visit    the first minute that gets within AT of a line, or jumps over it, since a whole minute lay FAR or more from that price: price came
           to it, from the side of that minute. The line's price and em stay as they are then until it is decided
  through  a minute, the visit's own included, goes more than PAST beyond it
  turned   a later minute gets back by BACK, to the side it came from. Both in one minute is through
  cut      more than HOLE minutes without a price came before either
  open     neither yet

Whether price came to a price hangs on the way of price alone. Which strikes are lines only says where to look, and only in the minute of the
visit: a heavy line's strike hops to its neighbor and back all day, and a rule that asked for the same strike while price was on its way missed
those (NQ and ES, 7 to 28 Dec 2026). A line that appears where price stands is no visit: price was there before it.

A calculation counts from KNOWN_S after its time, or from when it was saved if that was later, and until it is OLD_S old. With none that
counts no visit begins, but one under way is still decided: that takes the price alone. Strikes less than `band` apart are one place, and those
within SAME one strike (the ETF ratio moves a converted strike by that much): while a visit to a place is under way, up to and with its
last minute, no other begins there. More than HOLE minutes in a row without a price end every way: what came before them says nothing about after.
"""
from __future__ import annotations

from bisect import bisect_right
from math import ceil, floor
from typing import Iterable, Optional, Sequence

FAR, AT, BACK, PAST = 0.10, 0.01, 0.25, 0.05
KNOWN_S, OLD_S, SAME, HOLE = 60, 40 * 60, 0.00022, 15         # HOLE: the free minutes lack ten every night, from 11:59 PM ET on
EPS = 1e-6                                                      # points: prices nearer than this are the same, so an exact touch does not hang on rounding


def far(b: Sequence, p: float, em: float) -> int:
    """1: the whole minute lay above the line, -1: below it, 0: it came nearer. b: [minute (epoch s), open, high, low, close, ...]."""
    return 1 if b[3] >= p + FAR * em - EPS else -1 if b[2] <= p - FAR * em + EPS else 0


def reaches(b: Sequence, p: float, em: float, side: int) -> bool:
    return b[3] <= p + AT * em + EPS if side > 0 else b[2] >= p - AT * em - EPS


def decided(b: Sequence, p: float, em: float, side: int, first: bool) -> Optional[str]:
    """side: 1 when price came from above. first: this is the minute of the visit itself, whose far end can be from before it."""
    past, back = (p - b[3], b[2] - p) if side > 0 else (b[2] - p, p - b[3])
    return "through" if past > PAST * em + EPS else "turned" if back >= BACK * em - EPS and not first else None


def same(a: float, b: float) -> bool:
    return abs(a - b) <= SAME * b


def hole(a: Sequence, b: Sequence) -> bool:
    return b[0] - a[0] > (HOLE + 1) * 60


def coming(path: Sequence, p: float, em: float) -> int:
    """After the path's last minute: 1 when price is on its way to p from above, -1 from below, 0 when it was at p since it was far from it,
    or never was far. path: minutes without a hole between them, oldest first."""
    low, high = float("inf"), -float("inf")
    for b in reversed(path):
        side = far(b, p, em)
        if side:
            return side if (low > p + AT * em + EPS if side > 0 else high < p - AT * em - EPS) else 0
        low, high = min(low, b[3]), max(high, b[2])
    return 0


class Watch:
    """The lines of one market through one futures day, minute by minute. A calculation is (its time, em, its lines, when it was saved
    or None, anything), a line (strike, price, anything): the price is in the futures' points. band: how near two strikes are one
    place, in the strikes' own points."""

    def __init__(self, band: float = 0.0):
        self.band = band
        self.path: list = []                     # the minutes since the last hole
        self.visits: list = []                   # {"strike", "price", "em", "side", "at", "n", "line", "far", "ended", "end"}
        self.open: list = []                     # those not decided yet
        self.calc: Optional[Sequence] = None     # the calculation that counted in the newest minute

    def copy(self) -> "Watch":
        """For minutes that can still change: what they do to the copy is forgotten with it."""
        w = Watch(self.band)
        w.path, w.calc = list(self.path), self.calc
        w.visits = [dict(v) if v["ended"] is None else v for v in self.visits]
        w.open = [v for v in w.visits if v["ended"] is None]
        return w

    def near(self, a: float, b: float) -> bool:
        return abs(a - b) < self.band or same(a, b)

    def minute(self, b: Sequence, calc: Optional[Sequence]) -> None:
        if self.path and hole(self.path[-1], b):
            for v in self.open:
                v["ended"], v["end"] = "cut", self.path[-1][0]
            self.open.clear()
            self.path.clear()
        busy = [v["strike"] for v in self.open]
        for v in list(self.open):
            self._decide(v, b)
        was = self.path[-1] if self.path else None
        self.calc = calc
        if calc is not None and was is not None:
            em = calc[1]
            for line in calc[2]:
                p = line[1]
                up, down = p + AT * em + EPS, p - AT * em - EPS
                if was[3] > up and b[3] > up or was[2] < down and b[2] < down:
                    continue                                             # it stayed on its side: no need to look at the way
                side = coming(self.path, p, em)
                if side and reaches(b, p, em, side) and not any(self.near(k, line[0]) for k in busy):
                    busy.append(line[0])
                    self._begin(line, em, side, b)
        self.path.append(b)

    def _begin(self, line: Sequence, em: float, side: int, b: Sequence) -> None:
        v = {"strike": line[0], "price": line[1], "em": em, "side": side, "at": b[0],
             "n": 1 + sum(self.near(x["strike"], line[0]) for x in self.visits), "line": line, "far": line[1], "ended": None, "end": None}
        self.visits.append(v)
        self.open.append(v)
        self._decide(v, b)

    def _decide(self, v: dict, b: Sequence) -> None:
        v["far"] = min(v["far"], b[3]) if v["side"] > 0 else max(v["far"], b[2])      # how deep it went, never short of the line
        v["ended"] = decided(b, v["price"], v["em"], v["side"], b[0] == v["at"])
        if v["ended"]:
            v["end"] = b[0]
            self.open.remove(v)


def in_force(calcs: Iterable) -> list:
    """[(from when it counts, the calculation)], each until the next one does. One saved after a newer one never counts."""
    starts = lambda c: max(c[0] + KNOWN_S, (c[3] if len(c) > 3 else None) or 0)
    out: list = []
    for t, c in sorted(((starts(c), c) for c in calcs), key=lambda x: (x[0], x[1][0])):
        if not out or c[0] > out[-1][1][0]:
            out.append((t, c))
    return out


def counting(force: Sequence, starts: Sequence, t: float) -> Optional[Sequence]:
    """The calculation that counts in the minute that starts at t. force: in_force; starts: the times in it."""
    i = bisect_right(starts, t) - 1
    return force[i][1] if i >= 0 and t - force[i][1][0] <= OLD_S else None


def through_day(bars: Iterable, force: Sequence, band: float = 0.0, watch: Optional[Watch] = None) -> Watch:
    """Every minute of a futures day, oldest first, with the day's calculations (in_force)."""
    w, starts = watch or Watch(band), [t for t, _ in force]
    for b in bars:
        w.minute(b, counting(force, starts, b[0]))
    return w


def ends(v: dict) -> tuple:
    """(the price from which a visit counts as turned, the one past which as through)."""
    return v["price"] + v["side"] * BACK * v["em"], v["price"] - v["side"] * PAST * v["em"]


def _tick(p: float, up: bool, tick: float, past: bool = False) -> float:
    """The first price that can trade at p (past: beyond it) on the way up or down. tick 0: p itself."""
    n = p / tick if tick else 0.0
    return p if not tick else tick * ((floor(n) + 1 if past else ceil(n)) if up else (ceil(n) - 1 if past else floor(n)))


def changes_at(w: Watch, tick: float = 0.0) -> list:
    """The prices at which a trade would change what the watch says before the minute is over: where a line is reached that price is on its
    way to, and where a visit under way ends. Everything else changes at a minute's end. tick: the market's, for prices that can trade."""
    out = [p for v in w.open for p in (_tick(ends(v)[0], v["side"] > 0, tick), _tick(ends(v)[1], v["side"] < 0, tick, True))]
    if w.calc is not None:
        em = w.calc[1]
        for line in w.calc[2]:
            if not any(w.near(v["strike"], line[0]) for v in w.open):
                side = coming(w.path, line[1], em)
                out += [_tick(line[1] + side * AT * em, side < 0, tick)] if side else []
    return sorted(out)


def newest_at(visits: Sequence, strike: float, band: float = 0.0) -> Optional[dict]:
    """The newest visit to this place."""
    return next((v for v in reversed(visits) if abs(v["strike"] - strike) < band or same(v["strike"], strike)), None)
