"""Chain helpers shared by the option providers: the standard series, the index / ETF pairs, the rate and dividend
yields used when gamma is computed, the ETF options' own forwards, and the ETF merge.

ETF options merged into the index chain (SPY into SPX, QQQ into NDX)
* The ETF tracks the index at ratio r = index price / ETF price (~10 for SPY, ~41 for QQQ).
* Each ETF option becomes an index-equivalent contract: strike x r (exact, for the math; grouped
  with the nearest listed index strike for levels), open interest and volume / r.  BSM gamma scales as 1/r when price and
  strike both scale by r, so OI/r x gamma/r x multiplier x (r S)^2 equals the ETF option's own
  dollar gamma: GEX, walls, max pain and put/call ratios stay consistent in index contracts.
* IV is kept (the ETF's own); bid/ask are dropped because they are not in index units.
"""
from __future__ import annotations

import bisect
import math
import os
from datetime import date, datetime
from typing import Iterable, Optional

from .. import marketcal, parity, pricing, strike_vol
from ..models import OptionContract, OptionType, Quality

ETF_FOR = {"SPX": "SPY", "NDX": "QQQ"}
# The standard series only. OCC also lists e.g. B1SPY (an adjusted SPY series: a different deliverable, so its
# gamma is not SPY's) and SPXO (Wednesday special-settlement SPX); counting them as standard contracts was wrong,
# and B1SPY even became the paste's ETF label (stress test B1, 2026-11-10).
STANDARD_ROOTS = {"SPX": {"SPX", "SPXW"}, "NDX": {"NDX", "NDXP"}, "SPY": {"SPY"}, "QQQ": {"QQQ"}}
# index / ETF price ratios outside these mean one of the two prices is wrong (SPY ~ SPX/10, QQQ ~ NDX/41)
ETF_RATIO = {"SPX": (9.5, 10.5), "NDX": (38.0, 45.0)}


def risk_free_rate() -> float:
    return float(os.environ.get("GEX_RISK_FREE_RATE", "0.04"))


def dividend_yield(source_key: str) -> float:
    """Continuous dividend yield used when gamma is recomputed (GEX_DIV_YIELD_SPX etc. override)."""
    from ..basis import DEFAULT_DIV_YIELD
    return float(os.environ.get(f"GEX_DIV_YIELD_{source_key}", DEFAULT_DIV_YIELD.get(source_key, 0.0)))


def on_own_forwards(options: list[OptionContract], etf: str, price: float, now: datetime, day: date, rate: float,
                    q: float) -> tuple[list[OptionContract], dict, list]:
    """Quoted ETF options, each expiry on the forward its own calls and puts agree on, before merge_etf converts them (docs/
    METHODOLOGY.md 4a). A set interest rate and dividend yield, as until 26 Dec 2026, miss what the ETF really pays: SPY and QQQ
    drop by a whole quarter's dividend on one day, and in the weeks before it every later expiry was priced that much too high.

    options: the ETF's own contracts, `greeks_time` = the quote's own time outside the session, `asked_price` = the ETF's price
    when a held later expiry was asked for. price: the ETF's quoted price. day: the session the quotes were made in. rate, q: the
    set ones, for the discount and for an expiry whose quotes give no forward.

    Returns (the contracts with their own strike to look their volatility up by, {(etf, expiration): Smile}, one entry per
    expiry for the result). The engine prices each on forward / made_at x the index price, as an index option."""
    by: dict = {}
    for c in options:
        if c.expiration > now:
            by.setdefault(c.expiration, []).append(c)
    years = {e: (e - now).total_seconds() / parity.YEAR_S for e in by}
    fits = {e: parity.fit_expiry(etf, e, years[e], parity.legs(cs), price, short_rate=rate, fixed_rate=True)
            for e, cs in sorted(by.items())}
    good = {e: f for e, f in fits.items() if parity.close_enough(f)}
    made = price                                   # the ETF's price when the quotes were made: its nearest expiry says it
    if good:
        first = min(good)
        if not marketcal.ex_dividend_between(etf, day, first.astimezone(marketcal.NY).date()):
            made = good[first].forward / parity.carry(rate, 0.0, day, first, years[first])
    smiles, info = {}, []
    for e, cs in sorted(by.items()):
        t, base = years[e], cs[0].asked_price or made
        f = good[e].forward if e in good else base * parity.carry(rate, q, day, e, t)
        s = smiles[(etf, e)] = strike_vol.smile(strike_vol.quotes_of(cs, t), f, math.exp(-rate * t), t, base, day)
        info.append({"root": etf, "expiry": e.isoformat(), "t_days": round(t * 365, 4), "forward": f, "made_at": base,
                     "n": fits[e].n, "resid_rms": fits[e].resid_rms, "ok": e in good, "why": "" if e in good else fits[e].why,
                     "quoted": len(s.quotes)})
    return [c.but(own_strike=c.strike) for c in options], smiles, info


def merge_etf(index_contracts: list[OptionContract], etf_contracts: list[OptionContract], ratio: float,
              index_key: str, index_multiplier: float, etf_spot: Optional[float] = None,
              asof: Optional[datetime] = None, etf_q: float = 0.0,
              index_strikes: Optional[Iterable[float]] = None) -> list[OptionContract]:
    """ETF options -> index-equivalent contracts (see module notes). The exact converted strike is used for
    all math; `group_strike` (the nearest listed index strike, within 0.75 x the usual spacing) only groups
    levels, walls and max-pain candidates. `index_strikes` is every listed index strike (open interest or not);
    without it, the index contracts' strikes stand in. Given etf_spot and asof, an ETF option without an IV gets one solved from
    its own bid/ask first (IV is unchanged by the scaling); options on their own forwards (on_own_forwards) have theirs already."""
    strikes = sorted(set(index_strikes) if index_strikes else {c.strike for c in index_contracts})
    tol = group_tolerance(strikes)
    out: list[OptionContract] = []
    rate = risk_free_rate()
    for c in etf_contracts:
        # no IV, or a placeholder above 500% (stress test B1: the engine then dropped it, and with it the quote
        # that could have given a real one): solve from the bid / ask, in the ETF's own terms
        if (c.iv is None or c.iv > 5.0) and c.mid is not None and etf_spot and asof:
            yrs = (c.expiration - asof).total_seconds() / (365.0 * 86400)
            iv = None
            if yrs > 0:
                iv = pricing.implied_vol(c.mid, etf_spot, c.strike, yrs, rate, etf_q,
                                         c.option_type == OptionType.CALL, pricing.QUOTE_TOL, pricing.QUOTE_MAX_VOL_ERR)
            c = c.but(iv=iv if iv and iv <= 5.0 else None)
        k = c.strike * ratio
        out.append(c.but(symbol=f"{c.symbol}@{index_key}", strike=k, group_strike=group_strike(strikes, k, tol),
                           multiplier=index_multiplier,
                           open_interest=None if c.open_interest is None else c.open_interest / ratio,
                           volume=None if c.volume is None else c.volume / ratio,
                           bid=None, ask=None, last=None, gamma=None, delta=None, greeks_quality=Quality.MISSING,
                           div_yield=etf_q))
    return out


def group_tolerance(strikes: list[float]) -> float:
    """0.75 x the usual (median) spacing of the sorted `strikes`."""
    gaps = sorted(b - a for a, b in zip(strikes, strikes[1:]) if b > a)
    return 0.75 * (gaps[len(gaps) // 2] if gaps else 1.0)


def group_strike(strikes: list[float], k: float, tol: Optional[float] = None) -> float:
    """The listed index strike that groups a converted ETF strike k: the nearest of the sorted `strikes`, if within
    0.75 x their usual (median) spacing, else k itself to the cent. tol: group_tolerance(strikes), worked out once by a
    caller with many strikes to group (once per option it was a sixth of a calculation's time)."""
    tol = group_tolerance(strikes) if tol is None else tol
    i = bisect.bisect_left(strikes, k)
    near = min((strikes[j] for j in (i - 1, i) if 0 <= j < len(strikes)), key=lambda s: abs(s - k), default=None)
    return near if near is not None and abs(near - k) <= tol else round(k, 2)


def rebase_etf(contracts: list[OptionContract], factor: float) -> list[OptionContract]:
    """Converted ETF options (merge_etf: the only contracts with their own div_yield) moved onto a new index price basis: the ratio becomes
    ratio x factor, where factor = new index price / the one merge_etf used. Strikes scale by factor and open
    interest and volume by 1 / factor, so every ETF option keeps its own moneyness (K / S) and its dollar gamma;
    grouping is redone against the listed index strikes. Index contracts are returned unchanged. Used by the
    forward path (gexsys/engine.py): Tradier's derived NDX read 0.16% above the parity forward on 7 Dec 2026, which
    put every QQQ strike about 40 NDX points high against the reference."""
    if factor == 1.0:
        return contracts
    strikes = sorted({c.strike for c in contracts if c.div_yield is None})
    tol = group_tolerance(strikes)
    out = []
    for c in contracts:
        if c.div_yield is not None:
            k = c.strike * factor
            c = c.but(strike=k, group_strike=group_strike(strikes, k, tol),
                        open_interest=None if c.open_interest is None else c.open_interest / factor,
                        volume=None if c.volume is None else c.volume / factor)
        out.append(c)
    return out
