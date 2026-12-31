"""Futures fair value from the cash index with the cost-of-carry model (no futures data needed).

    F = S * exp((r - q) * T)

S = index level (SPX / NDX), r = risk-free rate, q = index dividend yield, T = years to the expiry of the
quarterly TradingView's NQ1! / ES1! show (marketcal.chart_contract: the next one from the roll date; third Friday,
09:30 ET settlement).  The traded futures price differs from fair value by a few points (rate and dividend
expectations, supply/demand), so this basis is labeled as a model value.  It is only used to show futures-space
prices on the website; the TradingView indicator maps levels with your live chart instead.

The measured basis (futures_ref mode "observed") replaces the model when free 1-minute bars are available:
the median futures / index ratio over the last 15 minutes both traded (Yahoo's bars of that contract, e.g.
NQH27.CME / ^NDX, ESH27.CME / ^GSPC), the same rule the indicator uses on the chart. Over 20 sessions the 4% carry
model sat 22 NQ / 6 ES points below the market (stress test C1, tools/stress/mapping_accuracy.py).

Yahoo's continuous NQ=F / ES=F is only the fallback, used when it matches that contract: its 1-minute series rolls on
the live volume crossover (11:30 ET Mon 14 Dec 2026 for NQ, 05:30 for ES), its daily series the Monday after expiry,
and neither is the chart's roll. From 14 Dec to the 18 Dec open the website priced December's carry, rejected the
March bars and showed levels about 279 NQ / 63 ES points below March (roll-week fix, 20 Dec 2026).

From one session to the next the ratio falls by the interest between their settlement days (settle_carry). Until a
session has its own 15 minutes the last session's ratio stands, moved by that much (24 Dec 2026). Over 24 NQ and 23 ES
sessions (19 Nov - 23 Dec 2026) the ratio left as it was sat 3.6 NQ / 1.2 ES points too high on average, 6 to 13 NQ on
Fridays (rms 5.1 / 1.7); moved, 0.1 / 0.4 too high (rms 2.8 / 1.2).
"""
from __future__ import annotations

import json
import logging
import math
import os
import statistics
import time as _time
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from . import marketcal, parity
from .mapping import FUTURES, SOURCES
from .models import SourceKind

log = logging.getLogger(__name__)
OBSERVED = {"NDX": ("NQ=F", "^NDX"), "SPX": ("ES=F", "^GSPC")}     # Yahoo's continuous futures: the fallback only
MARKET = {"NDX": "NQ", "SPX": "ES"}
MAP_N = 15                       # minutes in the median, as in the indicator
RANGES = (5 * 86400, 7 * 86400 + 22 * 3600)      # s asked of Yahoo: the usual five days; just under its limit of eight (_yahoo_1m)
MAX_LAG = timedelta(hours=1)     # bars ending more than this before the last session's close are stale: carry model
# further than this from the contract's own carry model: misaligned or wrong bars. 0.3% until 20 Dec 2026: from the
# 10 Dec roll date March sat up to +0.288% (NQ) / +0.275% (ES) from its 4% model, 0.012% inside; the other
# contract sits 0.65% or more away (roll-week fix, the owner's 0.4%)
MAX_MODEL_GAP = 0.004
_cache: dict = {}
_last: dict = {}                 # symbol -> (time, price) of the last trade its newest answer named
DEFAULT_DIV_YIELD = {"SPX": 0.013, "NDX": 0.007, "SPY": 0.013, "QQQ": 0.006}
CODE_MONTH = {v: k for k, v in marketcal.QUARTER_CODES.items()}


def futures_expiry(market: str, asof: datetime) -> tuple[str, datetime]:
    """The quarterly the levels' futures prices are in (marketcal.chart_contract: NQ1!'s, the next one from the roll
    date) and its settlement time."""
    root = FUTURES[market].full_size_root
    code = marketcal.chart_contract(root, asof)
    month = CODE_MONTH[code[len(root)]]
    digit = int(code[len(root) + 1:])
    year = asof.year - asof.year % 10 + digit
    if year < asof.year:
        year += 10
    return code, marketcal.rth_open_dt(marketcal.quarterly_expiry(year, month))


def yahoo_contract(market: str, asof: datetime) -> str:
    """Yahoo's symbol for that contract: NQH7 expiring in 2027 -> "NQH27.CME"."""
    code, exp = futures_expiry(market, asof)
    return f"{code[:-1]}{exp.year % 100:02d}.CME"


def model_basis(source_key: str, asof: datetime) -> float:
    """exp((r - q) * T) for the contract futures_expiry names, with the app's default rate and dividend yield."""
    t = max(0.0, (futures_expiry(MARKET[source_key], asof)[1] - asof).total_seconds() / (365 * 86400))
    return math.exp((float(os.environ.get("GEX_RISK_FREE_RATE", "0.04")) - DEFAULT_DIV_YIELD.get(source_key, 0.0)) * t)


def carry_fair_value(market: str, source_key: str, spot: float, asof: datetime,
                     rate: Optional[float] = None, div_yield: Optional[float] = None) -> Optional[tuple]:
    """(futures fair value, contract code, rate, div_yield) or None if the source is not a cash index."""
    if SOURCES[source_key].kind != SourceKind.INDEX or not spot:
        return None
    r = rate if rate is not None else float(os.environ.get("GEX_RISK_FREE_RATE", "0.04"))
    q = div_yield if div_yield is not None else float(
        os.environ.get(f"GEX_DIV_YIELD_{source_key}", DEFAULT_DIV_YIELD.get(source_key, 0.0)))
    code, exp = futures_expiry(market, asof)
    t = max(0.0, (exp - asof).total_seconds() / (365.0 * 86400))
    return spot * math.exp((r - q) * t), code, r, q


def settle_carry(source_key: str, a: date, b: date) -> float:
    """What the futures / index ratio is multiplied by from session a to a later session b: a stock is paid for on its
    settlement day (T+1), so the interest runs between the two settlement days; dividends between the two sessions."""
    r = float(os.environ.get("GEX_RISK_FREE_RATE", "0.04"))
    return parity.settle_carry(r, DEFAULT_DIV_YIELD.get(source_key, 0.0), a, b)


def _yahoo_1m(sym: str, asof: datetime) -> dict:
    """{minute (epoch s): close} for the 5 days to asof, cached for 2 minutes. A cached copy serves only an asof
    it reaches: one fetched to the last close (the basis at the close) has no bars after it, and reusing it for "now"
    read the futures as 582 minutes old (8 Dec 2026, 1:41 AM CT, the first pass after a restart). When Yahoo does not
    answer, the last good copy stands: its bars carry their own times, and what reads them checks those. One time-out
    (21 Dec 2026, 9:22 AM CT) had put every ES level on the carry model for a pass, 19 points low. An answer without a single bar is asked for
    once more over almost eight days: from 11 AM ET on 30 Dec 2026 Yahoo had futures bars only in answers of seven days or more, and the
    ratio of that hour stood into the night, the levels up to 2.3 NQ and 1.7 ES points off the futures."""
    p2 = int(asof.timestamp())
    hit = _cache.get(sym)
    if hit and _time.monotonic() - hit[0] < 120 and hit[2] >= p2 - 60:
        return hit[1]
    url = "https://query1.finance.yahoo.com/v8/finance/chart/" + sym.replace("^", "%5E").replace("=", "%3D")

    def ask(back: int) -> tuple[dict, dict]:
        req = urllib.request.Request(f"{url}?interval=1m&period1={p2 - back}&period2={p2}", headers={"User-Agent": "Mozilla/5.0 (INTRAQ)"})
        with urllib.request.urlopen(req, timeout=15) as r:
            res = json.loads(r.read())["chart"]["result"][0]
        q = res["indicators"]["quote"][0].get("close") or []
        return res, {t - t % 60: c for t, c in zip(res.get("timestamp") or [], q) if c}
    try:
        res, out = ask(RANGES[0])
        if not out:
            try:
                more, bars = ask(RANGES[1])
                res, out = (more, bars) if bars else (res, out)
            except Exception as e:               # the first answer stands, with the last trade it names
                log.warning("%s: no bars, and none over a longer range (%s: %s)", sym, type(e).__name__, e)
    except Exception as e:                       # network, rate limit, format change
        if not hit:
            raise
        log.warning("%s: Yahoo did not answer (%s: %s); its last good bars stand", sym, type(e).__name__, e)
        return hit[1]
    _cache[sym] = (_time.monotonic(), out, p2)
    m = res.get("meta") or {}
    at, px = m.get("regularMarketTime"), m.get("regularMarketPrice")
    ok = all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0 for v in (at, px))
    _last[sym] = (datetime.fromtimestamp(at, timezone.utc), px) if ok else None
    return out


def futures_points(source_key: str, asof: datetime, back_s: float = 7200) -> list:
    """[(epoch s, price)] of the levels' futures contract, oldest first, for the last back_s: each finished 1-minute bar's
    close at the bar's end, then the last trade the same answer names when it came a minute or more after them (the bars
    stopped for hours on 24 Dec 2026 while that trade kept moving). Free prices, about 10 minutes old
    (gexpro/live_price.py)."""
    fs, t = yahoo_contract(MARKET[source_key], asof), asof.timestamp()
    bars, last = _yahoo_1m(fs, asof), _last.get(fs)
    done = last[0].timestamp() if last else max(bars, default=0)       # the bar the last trade is in is not finished
    out = [(b + 60, bars[b]) for b in sorted(bars) if t - back_s <= b + 60 <= min(t, done)]
    if last and last[0].timestamp() <= t and (not out or last[0].timestamp() - out[-1][0] >= 60):
        out.append((last[0].timestamp(), last[1]))
    return out


def median_ratio(fut: dict, idx: dict, asof: datetime) -> Optional[tuple[float, datetime]]:
    """(median futures / index ratio of the newest MAP_N minutes both traded with no gap of more than an hour between
    them, time of the newest of these), as the indicator does: the basis moves overnight, so two sessions never mix, and
    until a session has MAP_N minutes the one before it stands. The first minutes alone are no median: the index opens on
    stocks that have not traded yet (23 Dec 2026, 9:41 AM: NQ levels 26 points off on two minutes; over 20 sessions the
    first one was up to 26 NQ / 4 ES points off, the last close's median 8 / 2). With no full run, the newest minutes."""
    end = asof.timestamp()
    ts = sorted((t for t in idx if t in fut and t <= end and idx[t] > 0 and fut[t] > 0), reverse=True)
    if not ts:
        return None
    newest, run = None, [ts[0]]
    for t in ts[1:]:
        if len(run) == MAP_N:
            break
        if run[-1] - t > 3600:
            newest, run = newest or run, []
        run.append(t)
    if len(run) < MAP_N and newest:
        run = newest
    return statistics.median(fut[t] / idx[t] for t in run), datetime.fromtimestamp(run[0], timezone.utc)


def _move_together(fut: dict, idx: dict, end: float, n: int = 120) -> bool:
    """Do the futures and the index move the same way minute by minute, over the last n minutes both traded?
    Bars shifted in time still give a plausible ratio, but their moves stop agreeing (2026-11-17, 5 days of
    1-minute bars: aligned NQ and ES agreed in sign 89-100% over every 120-minute window; shifted 1 minute to 1
    hour, 47-63%). Signs, not a correlation, so one bad print cannot decide it."""
    ok = lambda d, t: t in d and t - 60 in d and math.isfinite(d[t]) and math.isfinite(d[t - 60])
    ts = [t for t in sorted(idx) if t <= end and ok(idx, t) and ok(fut, t)][-n:]
    moves = [(fut[t] - fut[t - 60], idx[t] - idx[t - 60]) for t in ts]
    moves = [(a, b) for a, b in moves if a and b]
    return len(moves) >= 20 and sum((a > 0) == (b > 0) for a, b in moves) / len(moves) >= 0.75


FUT_MAX_AGE = timedelta(minutes=20)   # Yahoo's futures bars run about 10 minutes behind; older than this is stale
MAX_MOVE = 0.05                       # a futures-implied price this far from the close is a bad print, not a move


def futures_implied(source_key: str, held: float, asof: datetime) -> dict:
    """The index price the futures imply now, while the cash index is closed and the futures trade (ETH):
    the newest futures 1-minute close (or, when Yahoo's bars have stopped, the last trade the same answer names: on
    24 Dec 2026 they ended at 11:58 PM ET while that price stayed 10 minutes old) divided by the measured
    futures / index basis of the last close (the same ratio the levels are mapped with, so the levels' futures price is the futures' own). Without a
    usable price the levels stay held at the close and {"why": ...} says why (bars missing or stale, no basis, an
    implausible move). Inputs are bars and trades at or before `asof` only."""
    if source_key not in OBSERVED or not held or marketcal.session_state(asof) != "ETH":
        return {"why": "the futures are not trading" if marketcal.session_state(asof) != "ETH" else "no close to move from"}
    # the futures price comes from the series the basis was measured on: the levels' contract (yahoo_contract), or
    # Yahoo's continuous series when that matched the contract at the close (the fallback)
    ob = observed_basis(source_key, asof)
    fs = ob[3] if ob and len(ob) > 3 else yahoo_contract(MARKET[source_key], asof)
    try:
        fut = _yahoo_1m(fs, asof)
    except Exception as e:                       # network, rate limit, format change: hold the close
        return {"why": f"{fs} bars unavailable ({type(e).__name__}: {e})"}
    ts = [t for t in fut if t <= asof.timestamp() and fut[t] and fut[t] > 0]
    when, last, word = (datetime.fromtimestamp(max(ts), timezone.utc), fut[max(ts)], "") if ts else (None, None, "")
    if when is None or asof - when > FUT_MAX_AGE:
        q = _last.get(fs)
        if q and q[0] <= asof and asof - q[0] <= FUT_MAX_AGE:
            when, last, word = q[0], q[1], ", last trade"
    if when is None:
        return {"why": f"no {fs} bar before {marketcal.clock(asof)} ET"}
    if asof - when > FUT_MAX_AGE or when < marketcal.last_close(asof):
        return {"why": f"the newest {fs} bar is {marketcal.clock(when)} ET, {(asof - when).total_seconds() / 60:.0f} minutes old"}
    if not ob:
        return {"why": "the close's measured futures / index basis is unavailable"}
    price = last / ob[0]
    if abs(price / held - 1) > MAX_MOVE:
        return {"why": f"the futures imply {price:,.2f}, {100 * (price / held - 1):+.1f}% from the close: a bad print"}
    code = futures_expiry(MARKET[source_key], asof)[0]
    a, b = ob[1].astimezone(marketcal.NY).date(), marketcal.globex_date(asof)
    return {"price": price, "time": when, "futures": last, "basis": ob[0],
            "interest": settle_carry(source_key, a, b) if b > a else 1.0,
            "label": (f"{code} futures {last:,.2f} ({marketcal.clock(when)} ET{word}) / the close's basis, with interest to the next session, "
                      f"{ob[0]:.6f}: these options are not trading, so their open interest and vols are the close's")}


def _measure(fs: str, ix: str, asof: datetime, model: float, code: str) -> Optional[tuple[float, datetime]]:
    """(median fs / ix ratio, time of its newest minute), or None when the bars are missing, stale or implausible."""
    try:
        fut, idx = _yahoo_1m(fs, asof), _yahoo_1m(ix, asof)
        got = median_ratio(fut, idx, asof)
    except Exception as e:                       # network, rate limit, format change: the next series or the model
        log.warning("measured basis unavailable from %s (%s)", fs, e)
        return None
    if not got or got[1] < marketcal.last_close(asof) - MAX_LAG or not 0.98 < got[0] < 1.05:
        return None
    if not _move_together(fut, idx, asof.timestamp()):
        log.warning("%s and %s bars do not move together (shifted clock?); measured basis not used", fs, ix)
        return None
    # misaligned bars (a shifted clock) give a plausible-looking but wrong ratio, another contract's bars one 0.65% or
    # more away: the market's basis never strayed more than 0.29% from its own contract's carry model (Oct-Nov 2026,
    # stress tests C1, E1; 9-18 Dec 2026, the roll week)
    if abs(got[0] / model - 1) > MAX_MODEL_GAP:
        log.warning("measured basis %.6f from %s is %.2f%% from the %s carry model; not used", got[0], fs,
                    100 * (got[0] / model - 1), code)
        return None
    return got


def observed_basis(source_key: str, asof: datetime) -> Optional[tuple[float, datetime, str, str]]:
    """(ratio, time, label, Yahoo symbol) from free 1-minute bars of the contract the levels are in (yahoo_contract);
    else from Yahoo's continuous series when its ratio matches that contract's carry model (it rolls on its own day,
    so in a roll week it can be the other contract); None when neither is usable: the carry model stands in. A ratio
    measured in an earlier session than asof's (the futures' day, from 17:00 ET the next session's) is moved to it by
    settle_carry."""
    if source_key not in OBSERVED:
        return None
    cont, ix = OBSERVED[source_key]
    code, dated = futures_expiry(MARKET[source_key], asof)[0], yahoo_contract(MARKET[source_key], asof)
    model = model_basis(source_key, asof)
    for fs in (dated, cont):
        got = _measure(fs, ix, asof, model, code)
        if got:
            note = "" if fs == dated else f"; it matched {code}, {dated} was not usable"
            a, b = got[1].astimezone(marketcal.NY).date(), marketcal.globex_date(asof)
            move = settle_carry(source_key, a, b) if b > a else 1.0
            if b > a:
                paid = (marketcal.settlement_date(b) - marketcal.settlement_date(a)).days
                note = f", with {paid} day{'s' * (paid != 1)} of interest to {b:%b} {b.day}'s session{note}"
            return (got[0] * move, got[1], f"measured {fs} / {ix} basis (15-minute median to {marketcal.day_text(got[1])}, "
                                           f"{marketcal.clock(got[1])} ET{note})", fs)
    return None
