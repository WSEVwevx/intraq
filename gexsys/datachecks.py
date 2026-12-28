"""Data checks V1-V4 on the owner's Tradier chain (notes/prompts/tradier.md, the checks register; tolerances fixed
there before any data was seen). Each check returns {"id", "status", "detail", "n"} with status "pass", "fail" or
"not comparable" (the data can't be compared now: say why, never call it a pass). A failure never hides a number:
the snapshot carries "check V# failed: why" and Data health shows it.

V1  Tradier OI = OCC OI, same contracts, same as-of: >= 99% of contracts equal and |total difference| <= 0.1%.
    Both report the previous close's OI; they are compared only when both were fetched on the same trading day after
    OI_FROM (OCC and Tradier update OI overnight) and OCC's before OCC_OI_UNTIL, else "not comparable". OCC posts the
    day's new OI late the same evening, Tradier only by morning: on 17, 18 and 21 Dec 2026 the first pass after a late
    restart compared the two and failed (50-90% equal) on correct data. From OI_FROM to OI_ARRIVES Tradier's are still
    the older ones, so that is "not comparable" too: on 28 Dec 2026 a start at 6:18 AM ET failed for this reason.
V2  Chain complete: of the expiries the previous session listed that have not expired since, none is missing and none
    holds more than 10% fewer contracts; today's daily expiry present on a trading day (NDXP and SPXW list every
    trading day, checked 6 Dec 2026). Until 21 Dec 2026 it compared the two totals (+-10%), expired contracts and new
    strikes included: on the Monday after the December quarterly expiry it failed all 265 SPX passes of a complete
    chain. Changed after seeing that, and said so: more contracts than before is no longer a failure, a record that
    kept totals only (before 21 Dec) is "not comparable", each expiry is now judged on its own (a loss the total would
    have hidden fails), and on the 12 saved session pairs to that day no surviving expiry ever shrank (lowest 1.000).
V3  Quote age by the server's clock: median <= 120 s near the money in RTH, PC clock offset <= 2 s; outside RTH
    "not comparable". The server's Date header is cut to whole seconds, so a reading of m seconds means an offset
    between m and m + 1: the check fails when that whole range is more than 2 s out (21 Dec 2026: readings of -2.0
    to -2.2 failed 64 passes of quotes 1-2 s old).
V4  Spot: Tradier's index vs Yahoo's. Yahoo may be delayed, so a fetch fails only when the gap is > 0.15% and both
    prices are timed within 10 s of each other; the session median of the gaps must be <= 0.05% (step 2 adds the
    same-day parity forward F0).
"""
from __future__ import annotations

import statistics
from collections import Counter
from datetime import date, datetime, time
from typing import Iterable, Optional

from . import marketcal

V1_EQUAL_SHARE, V1_TOTAL = 0.99, 0.001
V2_BAND = 0.10
V3_AGE_S, V3_OFFSET_S = 120.0, 2.0
V4_FAIL, V4_MEDIAN, V4_SAME_TIME_S = 0.0015, 0.0005, 10.0
OI_FROM = time(6, 0)            # ET: both sources carry the previous close's OI from early morning
OI_ARRIVES = time(6, 31)        # ET: when Tradier's chains have all of a close's OI, on the next trading day (14, 22, 23, 24 Dec 2026)
OCC_OI_UNTIL = time(20, 0)      # ET: OCC's file still had the morning's OI at 8:07 PM and the new OI at 10:18 PM (Dec 2026)
NC = "not comparable"


def _r(cid: str, status: str, detail: str, n: int = 0) -> dict:
    return {"id": cid, "status": status, "detail": detail, "n": n}


def oi_close(t: datetime) -> date:
    """The trading day whose closing open interest Tradier's chains carry at t: the last close's from about 6:30 AM ET on the
    next trading day, until then (the whole evening, night or weekend) still the close before it."""
    et = t.astimezone(marketcal.NY)
    d = et.date()
    arrived = d if marketcal.is_trading_day(d) and et.time() >= OI_ARRIVES else marketcal.previous_trading_day(d)
    return marketcal.previous_trading_day(arrived)


def oi_day(t: Optional[datetime], until: Optional[time] = None) -> Optional[date]:
    """The trading day whose morning this fetch belongs to, or None when it was fetched before OI_FROM (or from
    `until` on: OCC_OI_UNTIL for OCC's file)."""
    if t is None:
        return None
    et = t.astimezone(marketcal.NY)
    if until and et.time() >= until:
        return None
    return et.date() if et.time() >= OI_FROM and marketcal.is_trading_day(et.date()) else None


def v1_open_interest(tradier_oi: dict, occ_oi: dict, tradier_at: datetime, occ_at: Optional[datetime]) -> dict:
    """tradier_oi / occ_oi: {(root, expiry date, strike, "C"/"P"): OI}. Only contracts both list are compared."""
    td, od = oi_day(tradier_at), oi_day(occ_at, OCC_OI_UNTIL)
    if occ_at is None:
        return _r("V1", NC, "no OCC file on this PC yet")
    if td is None or od is None or td != od:
        return _r("V1", NC, f"different as-of: Tradier fetched {tradier_at.astimezone(marketcal.NY):%Y-%m-%d} {marketcal.clock(tradier_at)} ET, "
                              f"OCC {occ_at.astimezone(marketcal.NY):%Y-%m-%d} {marketcal.clock(occ_at)} ET")
    if tradier_at.astimezone(marketcal.NY).time() < OI_ARRIVES:
        return _r("V1", NC, "OCC's file has the new open interest already, Tradier's chain gets it at about 6:30 AM ET")
    both = [k for k in tradier_oi if k in occ_oi]
    if not both:
        return _r("V1", NC, "no contract in both lists")
    equal = sum(1 for k in both if round(tradier_oi[k]) == round(occ_oi[k]))
    tt, to = sum(tradier_oi[k] for k in both), sum(occ_oi[k] for k in both)
    share = equal / len(both)
    diff = abs(tt - to) / to if to else 0.0
    worst = sorted(both, key=lambda k: -abs(tradier_oi[k] - occ_oi[k]))[:3]
    names = ", ".join(f"{k[0]} {k[1]:%m-%d} {k[2]:g}{k[3]} {tradier_oi[k]:.0f} vs {occ_oi[k]:.0f}" for k in worst
                      if tradier_oi[k] != occ_oi[k])
    ok = share >= V1_EQUAL_SHARE and diff <= V1_TOTAL
    return _r("V1", "pass" if ok else "fail",
              f"{share:.1%} of {len(both)} contracts equal; totals differ {diff:.3%}" + (f"; largest: {names}" if names else ""),
              len(both))


def v2_complete(contracts: int, expiries: Iterable[date], prev: Optional[dict], today: date, now: datetime) -> dict:
    """expiries: one date per contract. prev: {"contracts", "expiries", "by_expiry": {ISO date: contracts}} of the
    previous session's fetch, or None (by_expiry from 21 Dec 2026 on)."""
    count = Counter(expiries)
    exps = sorted(count)
    need_today = marketcal.is_trading_day(today) and now < marketcal.rth_close_dt(today)
    if need_today and today not in exps:
        return _r("V2", "fail", f"today's expiry {today} missing", contracts)
    if not prev:
        return _r("V2", NC, f"{contracts} contracts, {len(exps)} expiries; no previous session to compare", contracts)
    if not prev.get("by_expiry"):
        return _r("V2", NC, f"{contracts} contracts, {len(exps)} expiries; the previous session's record has no count per expiry",
                  contracts)
    # today's expiry leaves the list at its close, so it counts only while it must still be there
    alive = {d: n for k, n in prev["by_expiry"].items() if (d := date.fromisoformat(k)) > today or (d == today and need_today)}
    gone = [d for d in sorted(alive) if d not in count]
    short = [f"{d:%b} {d.day}: {count[d]} contracts, {n} then" for d, n in sorted(alive.items()) if count[d] < n * (1 - V2_BAND)]
    if gone:
        return _r("V2", "fail", f"{len(gone)} listed expir{'y' if len(gone) == 1 else 'ies'} missing: "
                                + ", ".join(f"{d:%b} {d.day}" for d in gone[:5]), contracts)
    if short:
        return _r("V2", "fail", "over 10% fewer than the previous session: " + "; ".join(short[:3]), contracts)
    return _r("V2", "pass", f"{contracts} contracts, {len(exps)} expiries; all {len(alive)} still listed from the "
                            "previous session are whole", contracts)


def v3_quote_age(age_s: Optional[float], offset_s: Optional[float], now: datetime) -> dict:
    if marketcal.session_state(now) != "RTH":
        return _r("V3", NC, "outside the regular session")
    if age_s is None:
        return _r("V3", "fail", "no near-the-money quote with a time")
    bits = [f"median near-the-money quote age {age_s:.0f} s by the server's clock"]
    ok = age_s <= V3_AGE_S
    if offset_s is not None:
        bits.append(f"PC clock {offset_s:+.1f} s from the server's")
        ok = ok and max(offset_s, -(offset_s + 1.0), 0.0) <= V3_OFFSET_S      # the least the offset can be: see above
    else:
        bits.append("no server Date header")
    return _r("V3", "pass" if ok else "fail", "; ".join(bits), 1)


def v4_spot(tradier: Optional[float], tradier_t: Optional[datetime], yahoo: Optional[float], yahoo_t: Optional[datetime],
            history: list[float], now: datetime) -> dict:
    """history: this session's earlier gaps (fractions), for the session median."""
    if marketcal.session_state(now) != "RTH":
        return _r("V4", NC, "outside the regular session")
    if not tradier:
        return _r("V4", NC, "Tradier's quote is empty, so Yahoo's price is used and there is nothing to compare")
    if not yahoo:
        return _r("V4", NC, "no Yahoo price")
    gap = tradier / yahoo - 1
    gaps = history + [abs(gap)]
    med = statistics.median(gaps)
    timed = tradier_t is not None and yahoo_t is not None and abs((tradier_t - yahoo_t).total_seconds()) <= V4_SAME_TIME_S
    detail = (f"Tradier {tradier:,.2f} vs Yahoo {yahoo:,.2f}: {gap:+.3%}; session median {med:.3%} over {len(gaps)}"
              + ("" if timed else "; not timed within 10 s (Tradier's NDX has no time; Yahoo may be delayed)"))
    if med > V4_MEDIAN and len(gaps) >= 10:
        return _r("V4", "fail", detail, len(gaps))
    if timed and abs(gap) > V4_FAIL:
        return _r("V4", "fail", detail, len(gaps))
    return _r("V4", "pass" if timed or len(gaps) >= 10 else NC, detail, len(gaps))


def warnings(results: list[dict]) -> list[str]:
    """The snapshot's lines for failed checks; the numbers stay, flagged."""
    return [f"check {r['id']} failed: {r['detail']}" for r in results if r["status"] == "fail"]
