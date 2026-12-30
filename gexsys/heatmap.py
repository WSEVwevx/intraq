"""The heatmap page's data: futures candles plus the GEX history drawn underneath them.

  candles   NQ / ES futures from Yahoo Finance's public chart data (about 10 minutes delayed), in the contract the
            levels are mapped to (fetch_candles: NQH27.CME from the 10 Dec 2026 roll date, not Yahoo's NQ=F); on the
            owner's PC the minutes it leaves out come from the live feed (with_feed), and so do all from where it stops (stand_in)
  columns   one per saved snapshot: net GEX ($M per 1%) by price band (base, w, v) and strike by strike (k, g: what the
            page draws; snapshots saved before 26 Dec 2026 have the bands only), from the snapshot's "heat", with its "half"
            (ladder.heat_profile: which band has a strike halfway between two); older
            snapshots without it fall back to the relative profile (marked rel)
  levels    zero gamma and the call / put walls at each snapshot, as step lines

Snapshot prices are index points. Each column carries the futures mapping saved with its snapshot (f, o): the page
draws the levels, the heat and the hover's numbers with it, never a later ratio (14 Dec 2026: with the newest factor a
9:41 AM zero gamma sat some points from where it was). A snapshot without one, or with one in another contract's prices than the
candles beside it (_elsewhere), gets now's, moved by the interest between the two sessions (_with_map).
"""
from __future__ import annotations

import json
import logging
import os
import re
import statistics
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional, Sequence, Union

from . import kept, marketcal

log = logging.getLogger("gexsys.heatmap")
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval={tf}&range={rng}"
SYMBOL = {"NQ": "NQ%3DF", "ES": "ES%3DF"}
RANGE = {"1m": "5d", "5m": "5d", "15m": "10d"}     # 1m: a full 2-session view even on Mondays
LONGER = {"1m": "7d", "5m": "10d", "15m": "1mo"}   # asked for when an answer of the usual range holds no bar (_fetch)
MAX_COLUMNS = 700
HOSTED = "https://wsevwevx.github.io/intraq/data/heatmap-{market}-{tf}.json"   # the public copy (no LSE data)
HOSTED_TTL_S = 600
AGAIN_S = 30             # after a source that did not answer: until it is asked again
HOSTED_WAIT_S = 0.3      # a chart waits this long for the hosted copy once its candles are there
LATE_S = 5               # one made before the first copy came is made again after this
OLD_S, WAIT_S = 60, 1.0       # an answer up to this much over its minute is shown, marked "late", when a new one takes longer than a second (it was
                              # 19 s once, 29 Dec 2026): the page asks again a few seconds later. Not older: a page opened again waits for the new one
SAME_S = 60            # two sources within a minute: the same moment, the source in use wins
GAP_S = 600            # a backup column fills in only where Tradier saved nothing within 10 minutes
SETTLE_S = 180         # and only this long after its time: both start together, and the backup is saved first. 24 Dec 2026, 1:22 PM
                       # ET: the estimate stood in for a Tradier calculation still being saved, with another put wall
# outside the cash session a backup or hosted column fills in only where nothing was saved within 65 minutes: longer than this
# PC's cadence there (30 min overnight, an hour when closed; configs/free_*.json "refresh"). With 10 minutes an estimate slipped
# in between two overnight Tradier passes, with walls far from the Cockpit's: the hosted one (NQ, 14 Dec 2026, 2:11 AM ET), and
# this PC's own (28 Dec, 3:18 AM ET). In the cash session this PC saves every 5 minutes, so GAP_S stays the rule there.
NIGHT_GAP_S = 3900
HOLE_S = 3600          # trading hours without a single candle, longer than this, are named on the chart (holes)
BESIDE = 3e-4          # beside a hole the live feed's close is the candle's to within this, else it is another contract's (0.9 to 1.1% off, Dec 2026)
STOPPED_S = 1800       # Yahoo's candles are about 11 minutes old: none for this much trading time, and it has stopped (stand_in)
FEED_START_S = 120     # the feed has read its saved minutes of the day by then (HeatmapCache._make)
FEED_LATE_S = 5        # a trade reaches this PC within this long, so the feed's minute is whole then
# the tooltip's name for each source folder on this PC ({M}-{label}), and for the hosted build's columns
SOURCE_LABEL = {"OCCLSE": "this PC: OCC + previous session's smile", "OCC": "this PC: OCC estimate",
                "CBOE": "this PC: full delayed chain", "TRADIER": "this PC: Tradier full chain"}
HOSTED_LABEL = "hosted build"
NOT_YET = "still being read"
CLOUD_LABEL = "GitHub: Tradier cloud capture"   # captured in the private repo while this PC was off (gexpro/cloud_capture.py)


def label(c: dict, folder_label: str) -> str:
    """A column's source: the cloud's own name for a cloud capture, else its folder's."""
    return CLOUD_LABEL if c.pop("cloud", False) else folder_label


def tradier_only(worker) -> bool:
    """The Tradier chain is in use: the heatmap shows its snapshots only. The OCC estimates (the comparison worker
    beside it, older folders, the hosted build) are a different, weaker model and never mix into its columns."""
    return str(getattr(worker, "key", "")).endswith("-TRADIER")


def parse_candles(raw: bytes) -> list:
    """[[unix seconds, open, high, low, close, volume], ...] without empty bars (volume 0 where Yahoo has none:
    the chart's VWAP then leaves those bars out of its sums)."""
    r = json.loads(raw)["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    vol = q.get("volume") or []
    out = []
    for i, t in enumerate(r.get("timestamp") or []):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None not in (o, h, l, c) and min(o, h, l, c) > 0:
            v = vol[i] if i < len(vol) and vol[i] and vol[i] > 0 else 0
            out.append([int(t), round(o, 2), round(h, 2), round(l, 2), round(c, 2), int(v)])
    return clean_candles(out)


def clean_candles(bars: list) -> list:
    """Fix bad prints: Yahoo sometimes sends a bar that OPENS at a stale price far from the market, and that
    stale open is also its high or low (e.g. 2026-10-30 15:00 ET, NQ open = high = 29562 with the market at
    28240). A bar's open counts as bad when it is more than 10 typical bar ranges AND 1% of price away from
    its own close, the previous close and the next open; it is set to the previous close, and the high or low
    it made is cut back to the bar's real prices. Real spikes open near the previous close and stay as they
    are, wicks and all (the 2025-04-07 headline spike, for example)."""
    if len(bars) < 3:
        return bars
    ranges = sorted(b[2] - b[3] for b in bars)
    typical = ranges[len(ranges) // 2] or min((r for r in ranges if r > 0), default=0)
    for i, b in enumerate(bars):
        t, o, h, low, c = b[:5]
        ref = [c] + ([bars[i - 1][4]] if i else []) + ([bars[i + 1][1]] if i + 1 < len(bars) else [])
        limit = max(10 * typical, 0.01 * c)
        if min(ref) - limit <= o <= max(ref) + limit:
            continue
        new_o = bars[i - 1][4] if i else c
        new_h = h if h < o else max(new_o, c)          # the high was the stale open: the bar's real top is unknown
        new_l = low if low > o else min(new_o, c)
        bars[i] = [t, new_o, max(new_h, new_o, c), min(new_l, new_o, c), c, *b[5:]]
        log.info("candle %s: bad open %s replaced by the previous close %s", t, o, new_o)
    return bars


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


def with_feed(candles: list, feed: Callable[[float], list]) -> tuple[list, list]:
    """(the 1-minute candles with the minutes Yahoo left out, as this PC's own feed heard them; when those began). Its answers had none from
    11:59 PM to 12:08 AM ET in the night to 29 Dec 2026, NQ and ES, and they do not come later: a night's high can be among them. Holes of
    up to an hour only: a longer one is named on the chart, and its VWAP starts after it (holes). feed(since): [[minute, open, high,
    low, close, heard from its start to its end]] (gexpro/live_price.py `minutes`). They have no volume, so the VWAP goes by the others."""
    gaps = [(a, b) for a, b in zip(candles, candles[1:]) if 60 < b[0] - a[0] <= HOLE_S + 60 and _traded(a[0] + 60, b[0])]
    own, out = {m[0]: m for m in feed(gaps[0][0][0]) if m[5]} if gaps else {}, []
    for a, b in gaps:
        beside = [abs(own[c[0]][4] / c[4] - 1) for c in (a, b) if c[0] in own]
        if beside and max(beside) <= BESIDE:
            out += [[*own[t][:5], 0] for t in range(a[0] + 60, b[0], 60) if t in own]
    return sorted(candles + out), [m[0] for m in out]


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
    own check of its contract has to do (gexpro/live_price.py `fit`). They have no volume, so no VWAP and no value area goes on over them."""
    if not _stopped(candles, 60, now):
        return candles, None
    at = candles[-1][0] if candles else 0
    own = {m[0]: m for m in feed(max(0, at - 600)) if m[5] and m[0] + 60 + FEED_LATE_S <= now}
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


def _fetch(sym: str, tf: str, rng: Optional[str] = None) -> list:
    """One answer's candles. On 30 Dec 2026 Yahoo sent the futures of the last 5 days without a single bar for hours, and those of 7 or 10 days
    with all but the newest (up to an hour behind): an answer without a bar is asked for once more, over the longer range."""
    def ask(rng: str) -> list:
        req = urllib.request.Request(YAHOO.format(sym=sym, tf=tf, rng=rng), headers={"User-Agent": "Mozilla/5.0 (INTRAQ)"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return parse_candles(r.read())
    return ask(rng) if rng else ask(RANGE[tf]) or ask(LONGER[tf])


def contract_bars(market: str, tf: str, held: list, now: datetime, fetch=_fetch) -> list:
    """The current contract's own bars (basis.yahoo_contract) for a file that keeps them (the Quant tab's returns), never
    Yahoo's continuous NQ=F / ES=F: that one changes contract in the middle of a session (11:30 ET on Mon 14 Dec 2026 for
    NQ: a 1.05% "move" in one bar). Only those since it became the current one: before its roll it hardly trades (NQ March
    on 27 Nov 2026: 39 bars), and the bars held from the contract before it stay. A month is asked for when the file is
    empty or its newest bar is over 4 days old, else the usual range."""
    from .basis import yahoo_contract
    sym = yahoo_contract(market, now)
    old = not held or now.timestamp() - held[-1][0] > 4 * 86400
    bars = fetch(urllib.request.quote(sym, safe=""), tf, "1mo" if old else None)
    if not bars:
        raise ValueError(f"no bars of {sym}")
    of = lambda b: yahoo_contract(market, datetime.fromtimestamp(b[0], timezone.utc))
    return bars if of(bars[0]) == sym else [b for b in bars if of(b) == sym]


def merge_bars(old: list, new: list, now_ts: float) -> list:
    """Every bar by its open time, as the newest fetch has it: Yahoo goes on filling a bar after the next one has begun
    (741 of the 1,856 NQ bars kept at first sight from 14 to 23 Dec 2026 were unfinished, closes up to 100 points off).
    Yahoo's futures bars run about 10 minutes behind the clock, so the newest bar of a fetch may still be forming even
    when its 5 minutes are over: it is not kept (the next fetch brings it)."""
    have = {b[0]: b for b in old}
    for b in new[:-1]:
        if b[0] + 300 <= now_ts:
            have[b[0]] = b
    return [have[k] for k in sorted(have)]


def kept_bars(root: Path, market: str) -> Path:
    """The file of every such bar this PC has seen: written by the Quant tab (gexpro/quant.py), read by the reaction counts too."""
    return Path(root) / "quant" / f"contract-bars-{market}.json"


def counted_bars(root: Path, market: str, now: datetime, fetch=_fetch) -> list:
    """The 5-minute candles the reaction counts are made on (service.py _stats): the kept ones with the source's answer of now over them.
    The answer alone goes back five dates, and in the first hours of 29 Dec 2026 it lacked the evening's last hour: the call wall's
    touches there were in no count. Without a kept file (the hosted build) a month is asked for (contract_bars)."""
    try:
        held = json.loads(kept_bars(root, market).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        held = []
    try:
        return merge_bars(held, contract_bars(market, "5m", held, now, fetch), now.timestamp())
    except Exception as e:                   # noqa: BLE001 - the kept ones still serve
        if not held:
            raise
        log.info("reaction counts %s: the kept candles alone (%s: %s)", market, type(e).__name__, e)
        return held


# market -> why the levels' contract's candles were not usable when Yahoo's continuous NQ=F / ES=F last stood in for
# them (it rolls on its own day, so in a roll week it can be the other contract); None once the contract's bars are back
STOOD_IN: dict = {}


def fetch_candles(market: str, tf: str, now: Optional[datetime] = None, fetch=_fetch) -> list:
    """The candles the levels are drawn on: each bar from the contract the levels' futures prices were in at its time
    (basis.yahoo_contract, NQ1!'s roll), stitched like a continuous chart without back-adjustment. Only in the days
    after a roll date does the range hold two contracts; when the older one's bars fail, the newer one's stand alone
    (logged); when the newer one's fail, Yahoo's continuous series stands in (STOOD_IN, its
    Data health row). Heatmap, Bias replay and the reaction stats (roll-week fix, 20 Dec 2026)."""
    from .basis import yahoo_contract
    now = now or datetime.now(timezone.utc)
    sym = yahoo_contract(market, now)
    for _ in range(2):                       # a dropped connection is asked again: a stand-in can be another contract
        try:
            bars, why = fetch(urllib.request.quote(sym, safe=""), tf), "no bars"
            break
        except Exception as e:               # the contract's own bars failed twice: Yahoo's continuous series stands in
            bars, why = [], f"{type(e).__name__}: {e}"
            if "timed out" in why:           # 20 s are gone already
                break
    if not bars:
        log.warning("candles %s: %s unavailable (%s); Yahoo's continuous %s stands in", market, sym, why, SYMBOL[market])
        bars = fetch(SYMBOL[market], tf)
        STOOD_IN[market] = f"{sym} {why}" if bars else None
        return bars
    STOOD_IN[market] = None
    of = lambda b: yahoo_contract(market, datetime.fromtimestamp(b[0], timezone.utc))
    old = of(bars[0])
    if old == sym:
        return bars
    try:
        before = [b for b in fetch(urllib.request.quote(old, safe=""), tf) if of(b) == old]
    except Exception as e:                   # the older contract only fills the stretch before the roll date
        before, why = [], f"{type(e).__name__}: {e}"
    else:
        why = "no bars"
    if not before:
        log.warning("candles %s: %s unavailable (%s); %s alone", market, old, why, sym)
        return bars
    return before + [b for b in bars if of(b) != old]


def _p(v):
    return v.get("price") if isinstance(v, dict) else v


def held(s: dict) -> bool:
    """The options behind this snapshot were not trading (NDX/NDXP outside the cash session; SPXW trades overnight):
    its levels are the last session's, held from the close. Older snapshots say so only in the reference's text."""
    fwd = s.get("forward") or {}
    if "options_live" in fwd:
        return fwd["options_live"] is False
    return str(fwd.get("reference_source", "")).startswith("quoted price (the market is closed")


def _elsewhere(fm: dict, t: datetime) -> bool:
    """This mapping names another contract than the chart's at that time: until 20 Dec 2026 the levels stayed in the expiring
    contract's prices to its last morning, so from 11 to 18 Dec they lay 1% under March's candles."""
    named = re.search(r"\b(NQ|ES)([HMUZ]\d)\b", fm.get("futures_ref_mode") or "")
    return bool(named) and named[0] != marketcal.chart_contract(named[1], t)


def _with_map(cols: list, m: dict, source: str, at: datetime) -> list:
    """The columns, those without a mapping of their own with now's (m, of the calculation at `at`), moved by the interest between
    the two sessions (basis.settle_carry)."""
    from .basis import settle_carry
    if not m.get("factor"):
        return cols
    b, own = marketcal.globex_date(at), {}
    def ratio(t: float) -> float:
        a = marketcal.globex_date(datetime.fromtimestamp(t, timezone.utc))
        if a not in own:
            own[a] = m["factor"] / settle_carry(source, a, b) if a < b else m["factor"]
        return own[a]
    return [c if "f" in c else dict(c, f=ratio(c["t"]), o=m.get("offset") or 0.0) for c in cols]


def _column(f: Path) -> Optional[list]:
    """[time, provider, column] of one saved snapshot; None when it has nothing to draw. Raises when it cannot be read."""
    s = json.loads(f.read_text(encoding="utf-8"))
    t = datetime.fromisoformat(s["asof"])
    if s.get("status") == "UNAVAILABLE":
        return None
    heat = s.get("heat")
    if heat and heat.get("v"):
        col = {"t": int(t.timestamp()), "base": heat["base"], "w": heat["w"], "v": heat["v"]}
        if heat.get("k"):
            col.update(k=heat["k"], g=heat["g"])
        if heat.get("half"):
            col["half"] = heat["half"]
    else:
        pr = (s.get("extras") or {}).get("profile")
        if not pr:
            return None
        col = {"t": int(t.timestamp()), "base": pr["base"], "w": pr["width"], "v": pr["values"], "rel": True}
    col.update(zg=_p(s.get("zero_gamma")), cw=_p(s.get("call_wall")), pw=_p(s.get("put_wall")))
    fm = s.get("futures_map") or {}
    if isinstance(fm.get("factor"), (int, float)) and not isinstance(fm["factor"], bool) and fm["factor"] > 0 and not _elsewhere(fm, t):
        col.update(f=fm["factor"], o=fm.get("offset") or 0.0)      # this snapshot's own mapping
    if s.get("capture") == "cloud":
        col["cloud"] = True
    if held(s):
        col["held"] = True
        if (s.get("forward") or {}).get("held_reference") is not None:
            col["moved"] = True        # the close's options priced at the futures' price (engine move_to)
    return [t.isoformat(), s.get("provider"), col]


# every open chart read them all again each minute, 1 to 2 s of processor time (24 Dec 2026). Ten days of both markets are ~10,000
COLUMNS = kept.Reader("heat", lambda f: _column(f), most=15_000)


def _day_columns(day: Path) -> list:
    """(time, provider, column) of a day folder's snapshots, in the order they were saved, each read once."""
    out = []
    for e in sorted(os.scandir(day), key=lambda e: e.name):
        if not e.name.endswith(".json") or e.name.endswith(".chain.json"):
            continue
        try:
            got = COLUMNS.get(e)
        except (OSError, ValueError, KeyError):
            continue
        if got:
            out.append((datetime.fromisoformat(got[0]), *got[1:]))
    COLUMNS.keep(str(day))
    return out


def columns_from(folder: Path, since: datetime, provider: Optional[str] = None, thin: bool = True) -> list:
    """Every saved snapshot after `since` in a worker's snapshot folder, oldest first (with `provider`: only the
    snapshots that provider made, e.g. not the fallback's when Tradier failed). thin=False: all of them, for a caller
    that still looks for the times without one."""
    cols = []
    for day in sorted(folder.glob("????????")):
        if day.name >= since.strftime("%Y%m%d") and day.is_dir():       # the name first: asking the disk for each older day took 0.2 s at a start
            cols += [dict(c) for t, p, c in _day_columns(day) if t >= since and (not provider or p == provider)]
    cols.sort(key=lambda c: c["t"])
    return _thin(cols) if thin else cols


def market_columns(root: Path, market: str, key: str, since: datetime) -> list:
    """The local app's columns: every snapshot folder of the market on this PC ({M} and {M}-*: one per data source,
    e.g. NQ-CBOE until Nov 19, NQ-OCC, NQ-OCCLSE), merged by time, each with its source ("src"). Where another
    source saved within SAME_S of a snapshot of the source in use now (`key`), the one in use wins."""
    folders = [f for f in sorted(root.glob(f"{market}-*")) + [root / market] if f.is_dir()]
    mine, other = [], []
    for f in folders:
        for c in columns_from(f, since, thin=False):
            c["src"] = label(c, SOURCE_LABEL.get(f.name.split("-", 1)[1] if "-" in f.name else "", "this PC"))
            (mine if f.name == key else other).append(c)
    ts = sorted(c["t"] for c in mine)
    cols = mine + [c for c in other if not _near(ts, c["t"], SAME_S)]
    cols.sort(key=lambda c: c["t"])
    return cols


def _near(sorted_ts: list, t: int, within: int) -> bool:
    import bisect
    i = bisect.bisect_left(sorted_ts, t - within)
    return i < len(sorted_ts) and sorted_ts[i] <= t + within


def _thin(cols: list) -> list:
    """Over MAX_COLUMNS: the last one of each time step, the shortest step that fits. Every nth of them kept the session's,
    one a minute, and dropped the night's, one in 30 minutes (22 Dec 2026, 6:00 to 7:30 AM ET: two saved, none shown)."""
    out, step = cols, 60
    while len(out) > MAX_COLUMNS:
        step += 60
        out = list({c["t"] // step: c for c in cols}.values())
    return out


def _get_hosted(url: str) -> bytes:
    from .hosted import host_off, offline_in_tests
    offline_in_tests()
    why = host_off(url)
    if why:
        raise OSError(why)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (INTRAQ)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def hosted_columns(market: str, tf: str, get=_get_hosted) -> list:
    """The hosted build's columns (its public heatmap file: OCC / Cboe-era snapshots, never LSE data)."""
    d = json.loads(get(HOSTED.format(market=market, tf=tf)))
    if d.get("market") != market:
        raise ValueError(f"the hosted file is for {d.get('market')!r}, not {market}")
    return [c for c in d.get("columns") or [] if isinstance(c, dict) and {"t", "base", "w", "v"} <= set(c)]


def _gap(t: int) -> int:
    """How far from the columns of the source in use another one's must be (seconds), by the session at its time."""
    rth = marketcal.session_state(datetime.fromtimestamp(t, timezone.utc)) == "RTH"
    return GAP_S if rth else NIGHT_GAP_S


def fill_from_hosted(cols: list, hosted: list, since: datetime, thin: bool = True) -> list:
    """`cols` plus the hosted columns for the times this PC saved nothing (no local column within GAP_S in the cash
    session, NIGHT_GAP_S outside it): the PC was off, the hosted build kept going. Hosted columns are marked
    src="hosted"."""
    ts = sorted(c["t"] for c in cols)
    lo = int(since.timestamp())
    add = [dict(c, src=HOSTED_LABEL) for c in hosted if c["t"] >= lo and not _near(ts, c["t"], _gap(c["t"]))]
    out = sorted(cols + add, key=lambda c: c["t"])
    return _thin(out) if thin else out


def fill_from_backup(cols: list, root: Path, market: str, key: str, since: datetime) -> list:
    """`cols` (the Tradier columns) plus, where Tradier saved nothing nearby (`_gap`), the columns this PC's other sources
    saved ({M}-OCCLSE first, then the rest), marked backup=True with their source. The fallback saves under its own
    folder, so when Tradier refused all of 8 Dec 2026 the page showed the whole session as "no saved GEX"."""
    ts = sorted(c["t"] for c in cols)
    others = [f for f in sorted(root.glob(f"{market}-*")) if f.is_dir() and f.name != key]
    others.sort(key=lambda f: f.name != f"{market}-OCCLSE")          # the live-smile estimate wins a tie
    add, seen, settled = [], [], time.time() - SETTLE_S
    for f in others:
        for c in columns_from(f, since, thin=False):
            if c["t"] > settled or _near(ts, c["t"], _gap(c["t"])) or any(abs(c["t"] - t) <= SAME_S for t in seen):
                continue
            src = SOURCE_LABEL.get(f.name.split("-", 1)[1], "this PC")
            add.append(dict(c, src=f"{label(c, src)} (Tradier had nothing then)", backup=True))
            seen.append(c["t"])
    return sorted(cols + add, key=lambda c: c["t"])


def build(worker, tf: str = "5m", candles: Union[list, Callable[[], list], None] = None, hosted: Union[list, Callable[[], tuple], None] = None,
          hosted_error: Optional[str] = None, minutes: Optional[Callable[[], dict]] = None, feed: Optional[Callable[[float], list]] = None) -> dict:
    """The page's payload for one worker (one market) and one candle timeframe.

    hosted=None: the hosted build itself (its own state folder only, as before). With a list (the local app): every
    source folder on this PC, plus the hosted columns for the times this PC was off; it can be the function that has them and why they
    failed, asked once the candles are there. minutes(): the 1-minute answer, for bars the source left
    out (fill_from_minutes). feed(since): this PC's own minutes, for those it left out even there (with_feed; "own" in the answer) and for
    all of them from where it stopped (stand_in; "feed_from" in the answer)."""
    market, bar_s, own, feed_from = worker.cfg.market, 60 * int(tf.rstrip("m")), [], None
    candles, last = split_last(candles() if callable(candles) else candles if candles is not None else fetch_candles(market, tf), bar_s)
    if callable(hosted):
        hosted, hosted_error = hosted()
    if feed and tf == "1m":
        candles, own = with_feed(candles, feed)
        candles, feed_from = stand_in(candles, feed, time.time())
    elif minutes:
        one = minutes() if feed else None
        own = one["own"] if one else []
        candles = fill_from_minutes(candles, bar_s, lambda: (one or minutes())["candles"], own)
        candles, feed_from = stand_in_bars(candles, bar_s, one, time.time())
    if feed_from:
        last = None                                   # the newest candle is a whole one of this PC's, not Yahoo's last trade
    r = worker.result or {}
    m = (r.get("mapped") or {}).get("mapping") or {}
    since = datetime.fromtimestamp(candles[0][0], timezone.utc) - timedelta(hours=1) if candles else datetime.now(timezone.utc) - timedelta(days=5)
    local = hosted is not None or hosted_error is not None
    if local and tradier_only(worker):
        cols = columns_from(worker.store.root / worker.key, since, provider="TRADIER", thin=False)
        for c in cols:
            c["src"] = label(c, SOURCE_LABEL["TRADIER"])
        # where Tradier saved nothing for a while (it refused, e.g. all of 8 Dec 2026), the backup's snapshots from the
        # same folder fill in, labelled: the page showed a whole session as "no saved GEX" while the backup ran
        cols = fill_from_backup(cols, worker.store.root, market, worker.key, since)
        # and where this PC saved nothing at all (asleep: 8 Dec 2026, 5:51 am to 12:30 pm CT), GitHub's hosted estimate
        cols = fill_from_hosted(cols, hosted or [], since, thin=False)
    elif local:
        cols = fill_from_hosted(market_columns(worker.store.root, market, worker.key, since), hosted or [], since, thin=False)
    else:
        cols = columns_from(worker.store.root / worker.key, since, thin=False)
    if cols and m:
        cols = _with_map(cols, m, worker.cfg.source, datetime.fromisoformat(r["summary"]["asof"]))
    # zero gamma of every saved calculation, [time, futures price], where the columns below are fewer: price can cross it and come back in
    # the minutes between two columns, which are 5 or 6 minutes apart over a week (the Cockpit's count, until 30 Dec 2026)
    every = [[c["t"], round(c["zg"] * c.get("f", 1.0) + c.get("o", 0.0), 2)] for c in cols if c.get("zg") is not None]
    cols, all_of = _thin(cols), len(cols)
    if cols and candles:
        # candles from before the saved GEX history would sit on an empty background: start an hour before the
        # first snapshot, but always keep at least the last two days of price action
        cut = min(cols[0]["t"] - 3600, candles[-1][0] - 2 * 86400)
        candles = [c for c in candles if c[0] >= cut]
    out = {"market": market, "tf": tf, "factor": m.get("factor") or 1.0, "offset": m.get("offset") or 0.0,
           "built": datetime.now(timezone.utc).isoformat(), "candles": candles, "last": last, "columns": cols,
           "missing": holes(candles, bar_s), "own": own, "feed_from": feed_from,
           "unit": "$M of dealer gamma per 1% move", "source": "candles: Yahoo Finance (delayed); GEX: saved snapshots (OCC open interest + VIX-family vols, an estimate)"}
    if tf == "1m" and all_of > len(cols):
        out["zg"] = every
    if local:
        free = "candles: Yahoo Finance (delayed)" + (f", {len(own)} minutes it left out from this PC's live feed" if own else "") \
            + (f"; from {marketcal.clock(datetime.fromtimestamp(feed_from, timezone.utc))} ET on it sent none: this PC's live feed" if feed_from else "")
        n_h = sum(1 for c in cols if c.get("src") == HOSTED_LABEL)
        out["counts"] = {"local": len(cols) - n_h, "hosted": n_h, "hosted_error": hosted_error}
        n_b = sum(1 for c in cols if c.get("backup"))
        out["source"] = (free + "; GEX: Tradier full-chain snapshots saved on this PC"
                         + (", and this PC's OCC estimate where Tradier had nothing" if n_b else "")
                         + (", and the hosted build's OCC estimate where this PC saved nothing" if n_h else "")
                         if tradier_only(worker) else
                         free + "; GEX: snapshots saved on this PC"
                         + (", and the hosted build's for the times this PC was off" if n_h else "")
                         + (f" (hosted copy unavailable: {hosted_error})" if hosted_error else ""))
    return out


class HeatmapCache:
    """Cached per (market, timeframe) for the local app: 60 s, the last good copy kept if Yahoo fails."""

    def __init__(self, ttl_s: float = 60.0, get_hosted=_get_hosted):
        self.ttl_s = ttl_s
        self.feed: Optional[Callable] = None      # feed(market, since): this PC's own minutes (with_feed); set by the app, which has them
        self._lock = threading.Lock()
        self._data: dict = {}
        self._building: dict = {}         # the same key -> its lock: a second ask waits for the build under way, never repeats it
        self._hosted: dict = {}           # (market, tf) -> (fetched at, columns or None, error or None)
        self._asking: dict = {}           # the same key, and (worker key, tf): the thread that asks the hosted site, or makes the answer
        self._good: dict = {}             # (worker key, tf) -> the last candles Yahoo gave
        self._born = time.time()
        self.get_hosted = get_hosted
        self.hosted_status: dict = {}     # market -> {"ok", "error"}: the hosted copy's Data health row (local only)
        self.status: dict = {}            # market -> {"ok": last good fetch (ISO), "error": last failure or None}

    def note(self, market: str, error: Optional[str] = None, newest: Optional[float] = None, bar_s: int = 60) -> None:
        """newest: the start of the newest candle that came, bar_s its length: a source can answer with old candles."""
        s = self.status.setdefault(market, {"ok": None, "error": None})
        if error:
            s["error"] = error
        else:
            s.update(ok=datetime.now(timezone.utc).isoformat(), error=None, newest=newest, bar_s=bar_s)

    def hosted(self, market: str, tf: str) -> tuple:
        """(columns, None) from the hosted copy, cached HOSTED_TTL_S; on a failure the last good copy, else
        ([], why). Never raises: the local heatmap works without it."""
        k = (market, tf)
        with self._lock:
            h = self._hosted.get(k)
        if h and time.time() - h[0] < HOSTED_TTL_S:
            return h[1] or [], h[2]
        try:
            cols, err = hosted_columns(market, tf, self.get_hosted), None
        except Exception as e:
            log.info("hosted heatmap %s %s: %s", market, tf, e)
            cols, err = (h[1] if h and h[1] else None), f"{type(e).__name__}: {e}"[:160]
        with self._lock:
            self._hosted[k] = (time.time(), cols, err)
        hs = self.hosted_status.setdefault(market, {"ok": None, "error": None})
        if err:
            hs["error"] = err
        else:
            hs.update(ok=datetime.now(timezone.utc).isoformat(), error=None)
        return cols or [], err

    def _once(self, key: tuple, what: Callable, *args) -> threading.Thread:
        """`what` in a thread of its own, or the one that is at it already."""
        with self._lock:
            t = self._asking.get(key)
            if t is None or not t.is_alive():
                t = self._asking[key] = threading.Thread(target=what, args=args, daemon=True, name=f"heat-{key[0]}-{key[-1]}")
                t.start()
        return t

    def _hosted_soon(self, market: str, tf: str) -> Callable[[], tuple]:
        """Asks for the hosted copy beside the candles. What it returns gives (columns, error): the new copy if it came by then, else the
        last good one. It only fills times this PC was off, and reading it held up the first chart after a start by about 2 s."""
        k = (market, tf)
        with self._lock:
            h = self._hosted.get(k)
        if h and time.time() - h[0] < HOSTED_TTL_S:
            return lambda: (h[1] or [], h[2])
        t = self._once(("hosted", *k), self.hosted, market, tf)

        def got() -> tuple:
            t.join(HOSTED_WAIT_S)
            with self._lock:
                x = self._hosted.get(k)
            return (x[1] or [], x[2]) if x else ([], NOT_YET)
        return got

    def get(self, worker, tf: str) -> dict:
        key = (worker.key, tf)
        with self._lock:
            got = self._data.get(key)
            if got and time.time() - got[0] < self.ttl_s:
                return got[1]
            building = self._building.setdefault(key, threading.Lock())
        if got and time.time() - got[0] < self.ttl_s + OLD_S:
            t = self._once(key, self._made, worker, tf, key, building)
            t.join(WAIT_S)
            with self._lock:
                out = self._data[key][1]
            return dict(out, late=True) if t.is_alive() and out is got[1] else out
        return self._made(worker, tf, key, building)

    def _made(self, worker, tf: str, key: tuple, building) -> dict:
        with building:
            return self._make(worker, tf, key)

    def last(self, worker, tf: str, old_s: Optional[float] = None) -> Optional[dict]:
        """The newest answer there is, whatever its age, without a wait; one older than old_s is made anew in the background. None: not one
        yet. For who asks more often than a source may be asked, and has other prices for the newest minutes (gexpro/level_watch.py)."""
        key = (worker.key, tf)
        with self._lock:
            got = self._data.get(key)
            building = self._building.setdefault(key, threading.Lock())
        if (not got or time.time() - got[0] >= (old_s or self.ttl_s)) and not building.locked():
            threading.Thread(target=self.get, args=(worker, tf), daemon=True, name=f"candles-{worker.key}-{tf}").start()
        return got and got[1]

    def _yahoo(self, worker, tf: str, key: tuple) -> list:
        """Yahoo's candles, or while it sends none the last there are: this app's, after a start the 5-minute ones the Quant tab keeps on disk.
        An empty answer took the place of the good candles until 30 Dec 2026. Raises when there is nothing to go on with."""
        market, bar_s = worker.cfg.market, 60 * int(tf.rstrip("m"))
        try:
            got, why = fetch_candles(market, tf), "Yahoo sent no candles"
        except Exception as e:                         # noqa: BLE001 - said in Data health; the last good ones go on
            got, why = [], f"{type(e).__name__}: {e}"
        if got:
            self._good[key] = got
            self.note(market, newest=split_last(got, bar_s)[0][-1][0], bar_s=bar_s)
            return got
        if not self.feed:
            raise ValueError(why)
        self.note(market, f"{why}; the charts go on with this PC's live feed")
        if key not in self._good and tf == "5m":
            try:
                held = json.loads(kept_bars(Path(worker.store.root).parent, market).read_text(encoding="utf-8"))
                return [b for b in held if b[0] >= time.time() - 5 * 86400]
            except (OSError, ValueError):
                pass
        return self._good.get(key, [])

    def _make(self, worker, tf: str, key: tuple) -> dict:
        with self._lock:
            got = self._data.get(key)
            if got and time.time() - got[0] < self.ttl_s:      # made while this ask waited
                return got[1]
        hosted = self._hosted_soon(worker.cfg.market, tf)
        # with a feed the bigger candles always look at the 1-minute answer: at the newest there is, so that a slow one holds up nothing
        ones = lambda: self.feed and self.last(worker, "1m") or self.get(worker, "1m")
        try:
            out = build(worker, tf, candles=lambda: self._yahoo(worker, tf, key), hosted=hosted, minutes=None if tf == "1m" else ones,
                        feed=self.feed and (lambda since: self.feed(worker.cfg.market, since)))
        except Exception as e:
            log.warning("heatmap %s %s failed: %s", worker.key, tf, e)
            self.note(worker.cfg.market, f"{type(e).__name__}: {e}")
            if got:
                with self._lock:                   # asked again in half a minute, not by everybody who waited for this try
                    self._data[key] = (time.time() - self.ttl_s + min(self.ttl_s, AGAIN_S), got[1])
                return got[1]
            out = build(worker, tf, candles=[], hosted=hosted)
        late = (out.get("counts") or {}).get("hosted_error") == NOT_YET
        # in the first seconds after a start the feed has not read its saved minutes yet: a chart without them is made again soon
        late = late or bool(self.feed) and not out.get("candles") and time.time() - self._born < FEED_START_S
        with self._lock:
            self._data[key] = (time.time() - (self.ttl_s - LATE_S if late else 0), out)
        return out
