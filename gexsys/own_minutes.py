"""What the free source leaves out of its futures candles, out of this PC's own live feed (cut out of heatmap.py on 30 Dec 2026): the minutes
missing between two others (with_feed), all of them from where it stopped (stand_in), the bigger candles made of those (fill_from_minutes,
stand_in_bars), the contracts the VWAP takes for a minute without the exchange's volume (volumes), and what stays missing, by name (holes).
The feed's prices stay on this PC: the hosted build has none."""
from __future__ import annotations

import bisect
import statistics
from datetime import datetime, timezone
from typing import Callable, Optional, Sequence

from . import marketcal

HOLE_S = 3600          # trading hours without a single candle, longer than this, are named on the chart (holes)
BESIDE = 3e-4          # beside a hole the live feed's close is the candle's to within this, else it is another contract's (0.9 to 1.1% off, Dec 2026)
RATIO_N = 30           # the minutes that say how many contracts the exchange counts for each the live feed hears (volumes)
STOPPED_S = 1800       # Yahoo's candles are about 11 minutes old: none for this much trading time, and it has stopped (stand_in)
FEED_LATE_S = 30       # the feed's last minute is over this long after its end by this PC's clock, which can be seconds ahead, or once a later one has begun


def split_last(candles: list, bar_s: int) -> tuple[list, Optional[list]]:
    """(the candles, [time, price] of the last trade or None). Yahoo ends an answer with its last trade as a flat candle of its own, at the
    trade's second and without volume, beside the bar of its minute: the chart drew that minute twice, the second time as a dash (28
    Dec 2026). It is no candle. Its time says how far the free prices reach."""
    if len(candles) < 2:
        return candles, None
    t, o, h, low, c, vol = (*candles[-1], 0)[:6]
    dash = o == h == low == c and not vol                 # a trade in a bar's very first second: only this tells it from a bar
    return (candles[:-1], [t, c]) if t % bar_s or dash else (candles, None)


def _traded(t0: int, t1: int) -> list:
    """The quarter-hours from t0 to t1 in which the futures trade: every change of their hours falls on one."""
    return [t for t in range(t0 - t0 % 900, t1, 900) if marketcal.session_state(datetime.fromtimestamp(t, timezone.utc)) in ("RTH", "ETH")]


def _near(saved: Optional[Callable[[float, float], list]], lo: int, hi: int) -> list:
    """The feed's minutes from its files around those of a hole: the half hours beside it too, for its closes and its share of the volume."""
    return [m for m in saved(lo - 1800, hi + 1800) if m[5]] if saved else []


def with_feed(candles: list, feed: Callable[[float], list], saved: Optional[Callable[[float, float], list]] = None) -> tuple[list, list]:
    """(the 1-minute candles with the minutes Yahoo left out, as this PC's own feed heard them; when those began). Its answers had none from
    11:59 PM to 12:08 AM ET in the night to 29 Dec 2026, NQ and ES, and they do not come later: a night's high can be among them. Of any
    length, and beside the hour's break too; what the feed did not hear either is named on the chart (holes). feed(since): [[minute, open,
    high, low, close, heard from its start to its end, contracts]] (gexpro/live_price.py `minutes`); saved(from, to): the same from its files, for
    what is no longer in memory. They have no volume here: the VWAP takes an estimate for it (volumes)."""
    gaps = [(a, b) for a, b in zip(candles, candles[1:]) if b[0] - a[0] > 60 and _traded(a[0] + 60, b[0])]
    own, out = {m[0]: m for m in feed(gaps[0][0][0]) if m[5]} if gaps else {}, []
    for a, b in gaps:
        if a[0] not in own and b[0] not in own:
            own.update((m[0], m) for m in _near(saved, a[0] + 60, b[0] - 60))
        beside = [abs(own[c[0]][4] / c[4] - 1) for c in (a, b) if c[0] in own]
        if beside and max(beside) <= BESIDE:
            out += [[*own[t][:5], 0] for t in range(a[0] + 60, b[0], 60) if t in own]
    return sorted(candles + out), [m[0] for m in out]


def volumes(candles: list, feed: Callable[[float], list], saved: Optional[Callable[[float, float], list]] = None) -> tuple[list, Optional[float]]:
    """What the VWAP takes where the exchange's volume is missing: ([[minute, contracts]] of the candles without one, contracts for each
    that the feed hears in the minutes after the last candle, None: not known). An estimate: the feed hears only a part of the trades, so what it
    heard counts by how many the exchange had for each of them in the RATIO_N nearest minutes that both have. Without these the VWAP was as
    old as the last candle, 11 minutes, and an evening's went without its first minute (30 Dec 2026)."""
    heard = {m[0]: m[6] for m in feed(candles[0][0]) if m[5] and m[6:]} if candles else {}
    none, i = [c[0] for c in candles if not c[5]], 0
    while i < len(none):                                                       # a stretch at a time, as with_feed asked for it
        k = i
        while k + 1 < len(none) and none[k + 1] - none[k] == 60:
            k += 1
        if none[i] not in heard:
            heard.update((m[0], m[6]) for m in _near(saved, none[i], none[k]))
        i = k + 1
    both = [(c[0], c[5], heard[c[0]]) for c in candles[:-1] if c[5] and heard.get(c[0])]      # the newest may be half a minute
    at = [x[0] for x in both]

    def ratio(t: int) -> Optional[float]:
        k = bisect.bisect_left(at, t)
        near = sorted((x for x in both[max(0, k - RATIO_N):k + RATIO_N] if abs(x[0] - t) <= 86400), key=lambda x: abs(x[0] - t))[:RATIO_N]
        return sum(x[1] for x in near) / sum(x[2] for x in near) if len(near) * 3 >= RATIO_N else None
    got = [(t, heard[t] * k) for t in none if heard.get(t) and (k := ratio(t))]
    return [[t, round(v)] for t, v in got], candles and ratio(candles[-1][0]) or None


def fill_from_minutes(candles: list, bar_s: int, minutes: Callable[[], list], own: Sequence = ()) -> list:
    """The candles, with those Yahoo left out of its 5- and 15-minute answers though its 1-minute answer has the trades (27 Dec 2026, 11:45 PM
    ET to midnight, NQ and ES) made from the minutes, once these go on after it. A bar it gave stays as it is, or wide enough for this PC's own
    minutes in it (own: when those began, with_feed): it can be newer than the minutes, so everything else in it is its own. The minutes are
    asked for only where a bar is missing or holds such a one."""
    if len(candles) < 2 or not own and not any(_traded(a[0] + bar_s, b[0]) for a, b in zip(candles, candles[1:]) if b[0] - a[0] > bar_s):
        return candles
    ones, bars, own, out = split_last(minutes(), 60)[0], {}, set(own), {c[0]: c for c in candles}
    for m in ones:
        bars.setdefault(m[0] - m[0] % bar_s, []).append(m)
    for at, b in bars.items():
        was, heard = out.get(at), [m for m in b if m[0] in own]
        if was and heard:
            out[at] = [at, b[0][1] if b[0][0] in own else was[1], max(was[2], *(m[2] for m in heard)), min(was[3], *(m[3] for m in heard)),
                       b[-1][4] if b[-1][0] in own else was[4], *was[5:]]
        elif not was and candles[0][0] < at < candles[-1][0] and at + bar_s <= ones[-1][0]:
            out[at] = [at, b[0][1], max(m[2] for m in b), min(m[3] for m in b), b[-1][4], sum(m[5] for m in b)]
    return sorted(out.values())


def _stopped(candles: list, bar_s: int, now: float) -> bool:
    return not candles or 900 * len(_traded(candles[-1][0] + bar_s, int(now))) > STOPPED_S


def stand_in(candles: list, feed: Callable[[float], list], now: float) -> tuple[list, Optional[int]]:
    """(the 1-minute candles, gone on with this PC's own minutes from where Yahoo has stopped; when these begin, None where it has not). On
    30 Dec 2026 it sent no futures candle from about 10 AM CT on, not even the morning's, and every chart was empty while the feed ran.
    Only whole minutes, and only if the feed's closes are those of Yahoo's last candles to within BESIDE; without one to compare, the feed's
    own check of its contract has to do (gexpro/live_price.py `fit`). They have no volume: no value area goes on over them, and the VWAP only by an estimate (volumes)."""
    if not _stopped(candles, 60, now):
        return candles, None
    at = candles[-1][0] if candles else 0
    rows = feed(max(0, at - 600))
    newest = max((m[0] for m in rows), default=0)
    own = {m[0]: m for m in rows if m[5] and (m[0] < newest or m[0] + 60 + FEED_LATE_S <= now)}
    beside = [abs(own[c[0]][4] / c[4] - 1) for c in candles[-11:-1] if c[0] in own]
    if beside and statistics.median(beside) > BESIDE:
        return candles, None
    out = [[*own[t][:5], 0] for t in sorted(own) if t >= at]              # Yahoo's last one may be half a minute: the feed's takes its place
    return (candles[:-1] if at in own else candles) + out, out[0][0] if out else None


def stand_in_bars(candles: list, bar_s: int, one: Optional[dict], now: float) -> tuple[list, Optional[int]]:
    """The same for bigger candles, made of the 1-minute answer (one) once that has gone on with the feed's: whole ones only."""
    since = (one or {}).get("feed_from")
    if not since or not _stopped(candles, bar_s, now):
        return candles, None
    ones, bars = one["candles"], {}
    lo, end = max(candles[-1][0] if candles else 0, -(-ones[0][0] // bar_s) * bar_s), ones[-1][0] + 60
    for m in ones:
        t = m[0] - m[0] % bar_s
        if t >= lo and t + bar_s <= end:
            bars.setdefault(t, []).append(m)
    out = [[t, b[0][1], max(m[2] for m in b), min(m[3] for m in b), b[-1][4], sum(m[5] for m in b)] for t, b in sorted(bars.items())]
    if not out:
        return candles, None
    return [c for c in candles if c[0] < out[0][0]] + out, max(out[0][0], since - since % bar_s)


def holes(candles: list, bar_s: int) -> list:
    """[[from, to], ...] in unix seconds: where the futures were open for more than an hour (gexsys/marketcal.py) and the source has
    no candle. Yahoo has none before 9:30 AM ET on an early close (24 Dec 2026) and none at all on a cash holiday, its evening
    included (26 Nov 2026), though the futures trade; the chart joined the two sides without a word."""
    out = []
    for a, b in zip(candles, candles[1:]):
        t0, t1 = a[0] + bar_s, b[0]
        if t1 - t0 <= HOLE_S:
            continue
        traded = _traded(t0, t1)
        if len(traded) * 900 > HOLE_S:
            out.append([max(t0, traded[0]), t1])
    return out
