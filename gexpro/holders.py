"""Who sold a heavy line, for the few where a fund says so in its own daily list (feeds/holdings.py; owner, 29 Dec 2026). This PC only.

A heavy line (gexsys/heavy.py) is sometimes mostly one contract. Where one of six funds holds at least half of that contract, the line gets its name:

  part of the line = the contract's part of the line x the fund's contracts / the contract's open interest

Named only when all of this is so: the contract makes LEAST of the line or more; the list is the fund's own, at most two trading days old and
from no later than the trading day after the one shown (NEOS dates its list for the day ahead); root, settlement day, strike and call or put are
the same; the fund holds LEAST of the open contracts or more, and not more than are open. The levels take the dealer to be long the calls and
short the puts. A fund that sold the calls or bought the puts fits that; one that bought the calls or sold the puts is the other way round, and
the page says so. No level, share or sign changes by it.

A name says who, never that the line holds. The list's date goes with it wherever there is room."""
from __future__ import annotations

import logging
import threading
import time as clocks
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional, Sequence

from feeds import holdings
from gexsys import marketcal

log = logging.getLogger("gexpro.holders")
LEAST = 0.5
READ_AT = time(6, 0)                     # ET, the morning after a trading day: its lists are out by then
FIRST_S, LOOK_S = 30, 300                # how soon after the start and how often it looks whether a list is due
# Its prospectus of 1 Mar 2026: the old call is bought back on the day before it settles, the new one is sold on that day. XYLD keeps its call to the end.
BACK = {"QYLD"}


def oldest(d: date) -> date:
    """The oldest list that still counts on trading day d: two trading days before it."""
    return marketcal.previous_trading_day(marketcal.previous_trading_day(d))


def newest(d: date) -> date:
    """The newest: the next trading day's. Over a weekend the page still shows Friday, and NEOS's list is already Monday's."""
    return marketcal.sessions_ahead(d, 3)[-1]


def day_out(now: float) -> date:
    """The newest trading day whose lists are out at `now` (epoch s)."""
    t = datetime.fromtimestamp(now, marketcal.NY)
    return marketcal.previous_trading_day(t.date() if t.time() >= READ_AT else t.date() - timedelta(days=1))


def named(top: Sequence, side: str, lists: dict, d: date) -> Optional[dict]:
    """The fund behind a line, or None. top: the line's largest contract (heavy.made_of): [root, settles (UTC), strike, calls, puts, its part of
    the line]; side: "call" or "put"; lists: {fund: holdings.parse}; d: the futures day shown."""
    root, settles, strike, calls, puts, part = top
    count, right = (calls, "C") if side == "call" else (puts, "P")
    ends = datetime.fromisoformat(settles).astimezone(marketcal.NY).date().isoformat()
    held = {f: sum(n for r, e, cp, k, n in x["options"] if (r, e, cp, k) == (root, ends, right, strike))
            for f, x in lists.items() if oldest(d).isoformat() <= x["day"] <= newest(d).isoformat()}
    fund = max((f for f, n in held.items() if n and LEAST * count <= abs(n) <= count), key=lambda f: abs(held[f]), default=None)
    if part < LEAST or fund is None:
        return None
    n = held[fund]
    return {"fund": fund, "by": holdings.FUNDS[fund], "did": "sold" if n < 0 else "bought", "n": abs(n), "open": count, "part": round(part * abs(n) / count, 4),
            "list": lists[fund]["day"], "fits": (n < 0) == (side == "call"), "back": fund in BACK and n < 0 and side == "call"}


class Holders:
    name = "holders"

    def __init__(self, base: Path, clock: Callable[[], float] = clocks.time, opener: Optional[Callable] = None):
        self.clock, self._stop = clock, threading.Event()
        self.lists = holdings.FundLists(Path(base) / "fund_lists", day_out, clock, opener, self._stop.wait)

    def of(self, top: Sequence, side: str, d: date) -> Optional[dict]:
        return named(top, side, self.lists.lists, d)

    def routes(self) -> dict:
        return {}

    def start(self) -> None:
        def loop() -> None:
            wait = FIRST_S
            while not self._stop.wait(wait):
                try:
                    self.lists.refresh()
                except Exception:                        # noqa: BLE001 - the names of before stay, with their lists' dates
                    log.exception("the funds' lists could not be read")
                wait = LOOK_S
        threading.Thread(target=loop, daemon=True, name="fund-lists").start()

    def stop(self) -> None:
        self._stop.set()

    def build_static(self, data: Path, state: Path) -> dict:
        return {}                                        # the lists stay on this PC

    def sources(self) -> list:
        """A Data health row for each of the two sites."""
        short = lambda day: f"{date.fromisoformat(day):%b} {date.fromisoformat(day).day}"
        old, rows = oldest(marketcal.shown_day(datetime.fromtimestamp(self.clock(), timezone.utc))).isoformat(), []
        for by in dict.fromkeys(holdings.FUNDS.values()):
            funds = [f for f, b in holdings.FUNDS.items() if b == by]
            st = {f: self.lists.state.get(f) or {} for f in funds}
            ok, days = [x["ok"] for x in st.values() if x.get("ok")], sorted(x["day"] for x in st.values() if x.get("day"))
            bad = [f"{f}: {x['error']}" + (" (not asked any more)" if (x.get("bad") or 0) >= holdings.GIVE_UP else "") for f, x in st.items() if x.get("error")]
            late = [f"{f}'s newest list is from {short(x['day'])}: too old to name anybody" for f, x in st.items() if x.get("day") and x["day"] < old]
            rows.append({"name": f"Fund lists ({by})", "provider": f"{by}: the daily lists of {', '.join(funds)}", "pages": ["Pro strategies", "Cockpit"],
                         "last_ok": min(ok) if ok else None, "fresh_h": 24 * 5, "error": "; ".join(bad) if len(bad) == len(funds) else None,
                         "note": "; ".join(bad + late) if len(bad) < len(funds) and bad + late else None if ok else "not read yet: INTRAQ asks a minute after its start, then every trading day after 6 AM ET",
                         "detail": (f"lists of {' and '.join(dict.fromkeys(short(x) for x in days))}; " if days else "") + "read once a trading day, kept on this PC only"})
        return rows
