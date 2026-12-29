"""Market calendar: NYSE holidays and early closes, CME Globex sessions,
futures roll schedule, option expiry times, and session-aware refresh cadence.

All wall-clock rules are expressed in America/New_York and converted with
zoneinfo, so daylight-saving transitions are handled by the tz database rather
than by fixed UTC offsets.

Simplifications (documented in docs/LIMITATIONS.md):
* Holiday rules cover the standard NYSE schedule from 2022 (Juneteenth onward).
  Ad-hoc closures (national days of mourning, weather) must be added to
  EXTRA_CLOSURES.
* CME Globex trades abbreviated sessions on many NYSE holidays; this module
  treats an NYSE holiday as "HOLIDAY" (no fresh options data expected).
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from types import MappingProxyType
from datetime import date, datetime, time, timedelta
from typing import Mapping, Optional
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")

EXTRA_CLOSURES: dict[date, str] = {
    date(2025, 1, 9): "National Day of Mourning (President Carter)",
}

QUARTER_CODES = {3: "H", 6: "M", 9: "U", 12: "Z"}
AM_SETTLED_ROOTS = {"SPX", "NDX", "RUT"}       # standard monthly index options
FUTURES_QUARTERLY_ROOTS = {"ES", "NQ"}         # quarterly futures options: settle to SOQ


def easter(year: int) -> date:
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    d = date(year, month, 1)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_weekday(year: int, month: int, weekday: int) -> date:
    d = date(year, month + 1, 1) - timedelta(days=1) if month < 12 else date(year, 12, 31)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def _observed(d: date) -> date:
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


@lru_cache(maxsize=None)
def nyse_holidays(year: int) -> Mapping[date, str]:
    h: dict[date, str] = {}
    ny = date(year, 1, 1)
    if ny.weekday() != 5:        # NYSE does not observe a Saturday New Year on Friday Dec 31
        h[_observed(ny)] = "New Year's Day"
    h[_nth_weekday(year, 1, 0, 3)] = "Martin Luther King Jr. Day"
    h[_nth_weekday(year, 2, 0, 3)] = "Washington's Birthday"
    h[easter(year) - timedelta(days=2)] = "Good Friday"
    h[_last_weekday(year, 5, 0)] = "Memorial Day"
    if year >= 2022:
        h[_observed(date(year, 6, 19))] = "Juneteenth"
    h[_observed(date(year, 7, 4))] = "Independence Day"
    h[_nth_weekday(year, 9, 0, 1)] = "Labor Day"
    h[_nth_weekday(year, 11, 3, 4)] = "Thanksgiving Day"
    h[_observed(date(year, 12, 25))] = "Christmas Day"
    for d, name in EXTRA_CLOSURES.items():
        if d.year == year:
            h[d] = name
    return MappingProxyType(h)            # cached per year (rebuilt ~35,000 times a refresh before): read-only


@lru_cache(maxsize=None)
def early_closes(year: int) -> Mapping[date, time]:
    """13:00 ET equity/index-option early closes."""
    hol = nyse_holidays(year)
    out: dict[date, time] = {}
    j3 = date(year, 7, 3)
    if j3.weekday() < 4 and j3 not in hol:      # Mon-Thu, i.e. July 4 falls Tue-Fri
        out[j3] = time(13, 0)
    out[_nth_weekday(year, 11, 3, 4) + timedelta(days=1)] = time(13, 0)
    c24 = date(year, 12, 24)
    if c24.weekday() < 5 and c24 not in hol:
        out[c24] = time(13, 0)
    return MappingProxyType(out)


FULL_CLOSURES = {"New Year's Day", "Good Friday", "Christmas Day"}    # CME equity futures closed all day


def globex_morning(d: date) -> bool:
    """A cash holiday on which CME equity index futures still trade until 13:00 ET (Thanksgiving, MLK Day, ...):
    every NYSE holiday except New Year's Day, Good Friday, Christmas Day and the special closures."""
    name = nyse_holidays(d.year).get(d)
    return bool(name) and name not in FULL_CLOSURES and d not in EXTRA_CLOSURES


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in nyse_holidays(d.year)


RTH_OPEN = time(9, 30)
GLOBEX_REOPEN, GLOBEX_HALT = time(18, 0), time(17, 0)     # CME equity index: daily halt 17:00-18:00 ET


def rth_close(d: date) -> time:
    return early_closes(d.year).get(d, time(16, 0))


def rth_open_dt(d: date) -> datetime:
    """d's cash open, ET."""
    return datetime.combine(d, RTH_OPEN, NY)


def basket_end(t: datetime, max_dte: float) -> date:
    """The last date an expiry of t's session can have, max_dte days from its opening bell (engine.select_basket): what a provider asks for."""
    return globex_date(t) + timedelta(days=max_dte)


def rth_close_dt(d: date) -> datetime:
    """d's cash close, ET (13:00 on early closes)."""
    return datetime.combine(d, rth_close(d), NY)


def previous_trading_day(d: date) -> date:
    p = d - timedelta(days=1)
    while not is_trading_day(p):
        p -= timedelta(days=1)
    return p


@lru_cache(maxsize=None)
def settlement_date(d: date) -> date:
    """The day a stock traded in session d is paid for: the next trading day (T+1), except Columbus Day and Veterans
    Day, when the exchanges trade but the banks are closed and nothing settles. Between two sessions the interest in
    a futures price runs from one of these days to the other: 23 to 24 Dec 2026 is one night but four days (24 to
    28 Dec); a Friday to its Monday is one."""
    s = d + timedelta(days=1)
    while not is_trading_day(s) or s in (_nth_weekday(s.year, 10, 0, 2), date(s.year, 11, 11)):
        s += timedelta(days=1)
    return s


CBOE_GTH_OPEN = time(20, 15)    # Cboe Global Trading Hours (SPX, SPXW, VIX options): opens 20:15 ET the evening before
GTH_ROOTS = frozenset({"SPX", "SPXW"})    # the option roots that trade in Cboe Global Trading Hours (quotes new overnight)
ETF_QUOTES = time(7, 30)        # QQQ and SPY options are quoted anew from 7:30 ET, two hours before they trade (every morning, 15-24 Dec 2026)


def gth_quotes(t: datetime) -> bool:
    """True while the GTH roots' quotes are live outside the cash session: the curb after the close, and from 20:15 ET to
    the next open. Between the futures' reopen (18:00) and 20:15 ET their quotes are still the 17:00 ones."""
    return session_state(t) == "ETH" and not GLOBEX_REOPEN <= t.astimezone(NY).time() < CBOE_GTH_OPEN


def etf_quotes_from(t: datetime) -> Optional[datetime]:
    """Before a session's open: from when the ETF options' quotes are this morning's (07:30 ET), once they are. Else None."""
    d = t.astimezone(NY).date()
    start = datetime.combine(d, ETF_QUOTES, NY)
    return start if is_trading_day(d) and start <= t < rth_open_dt(d) else None


def option_trade_window(d: date) -> tuple[datetime, datetime]:
    """The trades that count in trading day d's option volume, ET: from Cboe's overnight session, which opens at 20:15
    ET the calendar evening before (Sunday for a Monday), to the end of d (the 16:15-17:00 curb included). SPX/SPXW
    trade overnight; NDX, QQQ and SPY options do not, so for them the early part is simply empty."""
    return datetime.combine(d - timedelta(days=1), CBOE_GTH_OPEN, NY), datetime.combine(d, time(23, 59), NY)


def globex_day(d: date) -> tuple[datetime, datetime]:
    """The futures bars that belong to trading day d: from the reopen after the previous trading day (18:00 ET) to
    d's 17:00 ET halt. A weekend's Sunday open and a holiday's Globex morning fall inside it."""
    return datetime.combine(previous_trading_day(d), GLOBEX_REOPEN, NY), datetime.combine(d, GLOBEX_HALT, NY)


def globex_date(t: datetime) -> date:
    """The trading day whose Globex day (globex_day) holds t: after a day's 17:00 ET halt, the next trading day's;
    a weekend or a holiday belongs to the next trading day."""
    d = t.astimezone(NY).date()
    while not is_trading_day(d):
        d += timedelta(days=1)
    if t >= globex_day(d)[1]:
        d += timedelta(days=1)
        while not is_trading_day(d):
            d += timedelta(days=1)
    return d


def last_close(t: datetime) -> datetime:
    """The most recent regular-session close at or before t."""
    d = t.astimezone(NY).date()
    for _ in range(12):
        if is_trading_day(d):
            c = datetime.combine(d, rth_close(d), NY)
            if c <= t:
                return c
        d -= timedelta(days=1)
    return t


def session_state(dt: datetime) -> str:
    """RTH | ETH (Globex open, cash closed) | CLOSED | HOLIDAY."""
    if dt.tzinfo is None:
        raise ValueError("datetime must be timezone-aware")
    t = dt.astimezone(NY)
    d, clock, wd = t.date(), t.time(), t.weekday()
    if d in nyse_holidays(d.year):
        if globex_morning(d) and clock < time(13, 0):          # the overnight session runs on to a 13:00 ET halt
            return "ETH"
        # Globex reopens at 18:00 ET for the next trading day (not after Good Friday: that is the weekend)
        return "ETH" if clock >= time(18, 0) and is_trading_day(d + timedelta(days=1)) else "HOLIDAY"
    if wd < 5 and time(9, 30) <= clock < rth_close(d):
        return "RTH"
    if d in early_closes(d.year) and clock >= time(13, 15):     # CME halts index futures at 13:15 ET
        return "CLOSED"
    # Globex equity index: Sun 18:00 -> Fri 17:00 ET, daily halt 17:00-18:00 ET
    if wd == 5 or (wd == 6 and clock < time(18, 0)) or (wd == 4 and clock >= time(17, 0)):
        return "CLOSED"
    if time(17, 0) <= clock < time(18, 0):
        return "CLOSED"
    nxt = d + timedelta(days=1)
    if clock >= time(18, 0) and nxt in nyse_holidays(nxt.year) and not globex_morning(nxt):
        return "CLOSED"                                        # no evening session before New Year's Day / Good Friday
    return "ETH"


@dataclass
class RefreshPolicy:
    rth_seconds: int = 60
    eth_seconds: int = 900
    closed_seconds: int = 3600


def refresh_interval(dt: datetime, policy: Optional[RefreshPolicy] = None) -> int:
    p = policy or RefreshPolicy()
    st = session_state(dt)
    return {"RTH": p.rth_seconds, "ETH": p.eth_seconds}.get(st, p.closed_seconds)


def third_friday(year: int, month: int) -> date:
    return _nth_weekday(year, month, 4, 3)


def quarterly_expiry(year: int, month: int) -> date:
    d = third_friday(year, month)
    while not is_trading_day(d):      # exchange-holiday adjustment: move to preceding business day
        d -= timedelta(days=1)
    return d


def ex_dividend_between(etf: str, after: date, until: date) -> bool:
    """Whether SPY or QQQ first trades without its quarterly dividend on a trading day later than `after`, up to `until`:
    SPY on the third Friday of March, June, September and December (the trading day before when it is a holiday), QQQ on
    the trading day after that Friday."""
    d = after
    while d < until:
        d += timedelta(days=1)
        if d.month % 3 or not is_trading_day(d):
            continue
        q = quarterly_expiry(d.year, d.month)
        if d == q if etf == "SPY" else previous_trading_day(d) <= third_friday(d.year, d.month) < d:
            return True
    return False


def roll_date(year: int, month: int) -> date:
    """Conventional equity-index roll: 8 calendar days before the third Friday (second Thursday)."""
    return third_friday(year, month) - timedelta(days=8)


def roll_week(d: date) -> bool:
    """The 8 days before a quarterly expiry (the conventional roll date to the expiry, inclusive)."""
    m = ((d.month - 1) // 3 + 1) * 3
    return roll_date(d.year, m) <= d <= quarterly_expiry(d.year, m)


def sessions_ahead(d: date, n: int) -> list[date]:
    """The trading day before d, then d's (if it trades) and the following trading days: n days in all."""
    out, x = [previous_trading_day(d)], d
    while len(out) < n:
        if is_trading_day(x):
            out.append(x)
        x += timedelta(days=1)
    return out


def state_changes(start: datetime, end: datetime) -> list[tuple[datetime, str]]:
    """session_state at start, then every minute it changes up to end."""
    out: list[tuple[datetime, str]] = []
    t = start.replace(second=0, microsecond=0)
    while t <= end:
        s = session_state(t)
        if not out or out[-1][1] != s:
            out.append((t, s))
        t += timedelta(minutes=1)
    return out


def front_contract(root: str, on: date) -> str:
    """Active (post-roll) quarterly contract, e.g. front_contract('NQ', date(2026,12,10)) -> 'NQH7'."""
    y, m = on.year, on.month
    for _ in range(6):
        qm = ((m - 1) // 3 + 1) * 3
        if on < roll_date(y, qm):
            return f"{root}{QUARTER_CODES[qm]}{y % 10}"
        m = qm + 1
        if m > 12:
            m, y = 1, y + 1
    raise RuntimeError("unreachable")


def globex_open(d: date) -> datetime:
    """The first minute the futures trade in trading day d's Globex day: Sunday evening's for one after a weekend."""
    t = globex_day(d)[0]
    while session_state(t) not in ("RTH", "ETH"):
        t = datetime.combine(t.date() + timedelta(days=1), GLOBEX_REOPEN, NY)
    return t


def shown_day(t: datetime) -> date:
    """The trading day whose Globex day a page shows at t: the one that runs, and after its 17:00 ET halt (over a weekend or a
    holiday too) the one that has ended, until the futures open again."""
    d = globex_date(t)
    return d if globex_open(d) <= t else previous_trading_day(d)


def chart_contract(root: str, t: datetime) -> str:
    """The quarterly the levels' futures prices are in, as TradingView's NQ1! / ES1! show it: the expiring contract
    until the roll date (roll_date, the Thursday 8 days before the third Friday), the next one from that day's Globex
    open (18:00 ET the evening before). TradingView switches a continuous chart when the next contract's daily volume
    overtakes the current one, by a fixed rule per symbol, "on average 6 business days before the expiration"
    (support article 43000691027): the roll date. Owner's rule, 20 Dec 2026. Depends on the calendar only."""
    return front_contract(root, globex_date(t))


def continuous_contract(root: str, on: datetime) -> str:
    """The expiring quarterly until its 09:30 ET settlement on expiry day, then the next: the contract of Yahoo's
    DAILY NQ=F / ES=F (it switched on the Monday after expiry every quarter Dec 2025 - Sep 2026, stress test C2).
    Not the 1-minute series (Yahoo's 1-minute NQ=F switched to March at 11:30 ET on Mon 14 Dec 2026, ES=F at 05:30)
    and not NQ1! (chart_contract): kept only for the archive's contract labels (gexpro/archive.py)."""
    t = on.astimezone(NY)
    y, m = t.year, ((t.month - 1) // 3 + 1) * 3
    for _ in range(3):
        if t < datetime.combine(quarterly_expiry(y, m), time(9, 30), NY):
            return f"{root}{QUARTER_CODES[m]}{y % 10}"
        m += 3
        if m > 12:
            m, y = 3, y + 1
    raise RuntimeError("unreachable")


def clock(t: datetime, seconds: bool = False) -> str:
    """t in New York time, 12-hour: "4:30 PM" (or "4:30:05 PM"). Every time a trader reads; the owner does not
    use 24-hour time (7 Dec 2026). Logs, file names and machine formats keep theirs."""
    t = t.astimezone(NY)
    return f"{t.hour % 12 or 12}:{t.minute:02d}" + (f":{t.second:02d}" if seconds else "") + (" AM" if t.hour < 12 else " PM")


def day_text(t) -> str:
    """A date as the site writes it: "Dec 7" (t a date, or a datetime read in New York time)."""
    d = t.astimezone(NY).date() if isinstance(t, datetime) else t
    return f"{d:%b} {d.day}"


def slot_text(slot_et: str) -> str:
    """A paste slot as stored ("2026-12-07 13:00", New York time) as a trader reads it: "Dec 7, 1:00 PM"."""
    d, hm = slot_et.split(" ", 1)
    h, m = (int(x) for x in hm.split(":")[:2])
    return f"{day_text(date.fromisoformat(d))}, {h % 12 or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"


def option_expiry_time(d: date, root: str) -> datetime:
    """Expiry reference time used for time-to-expiry.

    AM-settled (SPX/NDX standard monthlies, ES/NQ quarterly options): 09:30 ET,
    the opening print used for settlement.  Everything else (SPXW, NDXP, SPY,
    QQQ, weekly futures options): the close, 13:00 on early-close days.
    """
    r = root.upper()
    if r in AM_SETTLED_ROOTS or r in FUTURES_QUARTERLY_ROOTS:
        return datetime.combine(d, time(9, 30), NY)
    return datetime.combine(d, rth_close(d), NY)


def option_trades_until(d: date, root: str) -> datetime:
    """When an expiry of date d stops trading: an AM-settled one with the session before (its curb, 17:00 ET; SPX and NDX
    monthlies settle on the next morning's opening print, untraded), every other at its settlement."""
    if root.upper() in AM_SETTLED_ROOTS:
        return datetime.combine(previous_trading_day(d), GLOBEX_HALT, NY)
    return option_expiry_time(d, root)


# ---- the hedging calendar (News A6, owner 19 Dec 2026): dates that move dealer hedging, from rules only -------------
QUARTER_MONTHS = (3, 6, 9, 12)


def vix_expiry(year: int, month: int) -> date:
    """Cboe's VIX futures and options settlement date for the `month` contract: the Wednesday 30 days before the third
    Friday of the next month (that month's SPX expiry); 30 days before the trading day before that Friday when the
    Friday is an exchange holiday; the trading day before the Wednesday when the Wednesday is one (Cboe VIX futures
    contract specifications). March 2025: Good Friday 18 Apr, so Tuesday 18 Mar."""
    ny, nm = (year + 1, 1) if month == 12 else (year, month + 1)
    f = third_friday(ny, nm)
    if not is_trading_day(f):
        f = previous_trading_day(f)
    d = f - timedelta(days=30)
    return d if is_trading_day(d) else previous_trading_day(d)


def quarter_end(year: int, month: int) -> date:
    """The last trading day of a quarter's last month (`month` in 3, 6, 9, 12)."""
    d = (date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)) - timedelta(days=1)
    return d if is_trading_day(d) else previous_trading_day(d)


HEDGING_SHORT = {"opex": "monthly expiry", "quad": "quad witching", "vix": "VIX expiry", "roll": "futures roll",
                 "collar": "JPM collar reset"}
HEDGING_KINDS = {
    "opex": "monthly options expiry",
    "quad": "quad witching: stock and index options and futures expire; S&P 500 and Nasdaq-100 rebalance at the close",
    "vix": "VIX expiry (settles at the 9:30 AM open)",
    "roll": "futures roll: ES and NQ volume moves to the next quarter",
    # its three legs are CME month-end options since the reset of 31 Mar 2026 (the fund's N-PORT filings of 31 Mar and 30 Jun 2026:
    # cleared by OCC, then by CME). 28 Dec 2026: 23,300 contracts a leg, and 4,803 open in all at its 7,245 put in SPXW
    "collar": "quarter end: the JPMorgan Hedged Equity collar resets (CME options since March 2026: no level here holds it)",
}


def hedging_dates(today: date, days: int = 45) -> list[dict]:
    """[{date, kind, short, label}] from today to today + days, oldest first; days on which two fall are listed once each.
    Monthly options expire on the third Friday, the trading day before it when that is a holiday; in March, June,
    September and December that is quad witching. The roll is roll_date (8 days before the quarterly expiry)."""
    end = today + timedelta(days=days)
    out = []
    y, m = today.year, today.month
    for _ in range(days // 28 + 3):
        q = m in QUARTER_MONTHS
        cands = [(quarterly_expiry(y, m), "quad" if q else "opex"), (vix_expiry(y, m), "vix")]
        if q:
            cands += [(roll_date(y, m), "roll"), (quarter_end(y, m), "collar")]
        out += [{"date": d.isoformat(), "kind": k, "short": HEDGING_SHORT[k], "label": HEDGING_KINDS[k]}
                for d, k in cands if today <= d <= end]
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return sorted(out, key=lambda e: (e["date"], list(HEDGING_KINDS).index(e["kind"])))
