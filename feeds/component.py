"""The feeds component: what the website's News page, ticker and Screener need.

Same shape as every INTRAQ component (see gexpro/components.py):
  routes()                    /api/news (economic calendar), /api/posts (Truth Social), /api/quotes (ticker), /api/screener (NQ / ES drivers),
                              /api/screener/chart?symbol=NVDA (one driver's chart bars)
  start() / stop()            one warm-up of the Screener's slow data; otherwise each feed fetches on request, cached
                              /api/macro (the News page's backdrop: feeds/macro.py)
  build_static(data, state)   news.json, posts.json, quotes.json, screener.json, screener-charts.json and macro.json
                              for the hosted site
"""
from __future__ import annotations

import json
import logging
import os
import threading
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

from .forexfactory import Calendar, keep_copy
from .quotes import Quotes
from .drivers import Drivers
from .macro import Macro
from .positioning import Positioning
from .truthsocial import Posts

log = logging.getLogger(__name__)


def _state_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or str(Path.home())) / "gexsys"


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, default=str), encoding="utf-8")


def _short_date(iso: str) -> str:
    """"2026-11-10" -> "Nov 10": a report date as written, with no time zone to shift it."""
    d = date.fromisoformat(iso[:10])
    return f"{d:%b} {d.day}"


def _earnings_row(scr: dict, today: Optional[str] = None) -> dict:
    """Data health for the drivers' earnings dates (it had no row: site sweep, 13 Dec 2026). An error when the calendar
    does not reach today (this PC's copy stopped at Dec 1 and the page still said "no driver reports in the next 30
    days"); late after 30 h without a new read; on this PC the provider is Nasdaq.com through the hosted site's build."""
    today = today or datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    through, err = scr.get("earnings_through"), scr.get("earnings_error")
    short = not through or through < today
    return {"name": "Earnings calendar", "provider": "Nasdaq.com" + (" via the hosted site" if scr.get("earnings_via") == "hosted" else ""),
            "pages": ["Screener"], "last_ok": scr.get("earnings_asof"), "fresh_h": 30,
            "error": (err or "no calendar") if not through else (f"the calendar ends {_short_date(through)}" + (f": {err}" if err else "")) if short else None,
            "note": err if err and not short else None,
            "detail": f"report dates through {_short_date(through)}" if through and not short else None}


def _robinhood_row(scr: dict) -> dict:
    """Data health for the second earnings source (owner, 19 Dec 2026): Robinhood's earnings list, read on GitHub's
    servers every 6 h (this PC copies the hosted build's merged dates). Late after 30 h without a read; stocks that
    did not answer on the last read are a note, none at all an error."""
    asof, err = scr.get("earnings_rh_asof"), scr.get("earnings_rh_error")
    return {"name": "Earnings dates (second source)", "pages": ["Screener"], "last_ok": asof, "fresh_h": 30,
            "provider": "Robinhood" + (" via the hosted site" if scr.get("earnings_via") == "hosted" else ""),
            "error": err if err and not asof else None, "note": err if err and asof else None,
            "detail": "each stock's next report date and whether the company confirmed it" if asof else None}


class FeedsComponent:
    name = "feeds"

    def __init__(self, calendar: Optional[Calendar] = None, posts: Optional[Posts] = None, quotes: Optional[Quotes] = None,
                 screener: Optional[Drivers] = None, positioning: Optional[Positioning] = None,
                 macro: Optional[Macro] = None, sessions=None, contract=lambda label: None):
        """sessions(day) -> the trading days from that day on (gexsys/marketcal.py); contract(label) -> Yahoo's symbol of the
        futures contract the levels are in now, None for any other label. Both handed in by gexpro/components.py."""
        self._calendar, self._posts, self._quotes, self._screener = calendar, posts, quotes, screener
        self._positioning, self._macro, self._sessions, self._contract = positioning, macro, sessions, contract

    # created on first use, so building the hosted site never touches the local caches
    @property
    def calendar(self) -> Calendar:
        if self._calendar is None:
            self._calendar = Calendar()
        return self._calendar

    @property
    def posts(self) -> Posts:
        if self._posts is None:
            self._posts = Posts()
        return self._posts

    @property
    def quotes(self) -> Quotes:
        if self._quotes is None:
            self._quotes = Quotes(contract=self._contract)
        return self._quotes

    @property
    def screener(self) -> Drivers:
        if self._screener is None:
            self._screener = Drivers(cache_path=_state_dir() / "drivers.json", background=True, contract=self._contract)   # old page at once, new behind
        return self._screener

    @property
    def positioning(self) -> Positioning:
        if self._positioning is None:
            self._positioning = Positioning(cache_path=_state_dir() / "positioning.json")
        return self._positioning

    @property
    def macro(self) -> Macro:
        if self._macro is None:
            self._macro = self._make_macro(_state_dir())
        return self._macro

    def _make_macro(self, state: Path) -> Macro:
        return Macro(state, events=self._events, screener=lambda: self.screener.peek(), sessions=self._sessions)

    def _events(self) -> Optional[list]:
        """The calendar's events, or None when it was never read or its copy is over a day old: an empty or an old list
        would read as "no Fed speakers left this week"."""
        cal = self.calendar.peek() or {}
        at = cal.get("fetched_at")
        if not at or (datetime.now(timezone.utc) - datetime.fromisoformat(at)).total_seconds() > 24 * 3600:
            return None
        return cal.get("events")

    def routes(self) -> dict:
        return {"/api/news": lambda q: (200, self.calendar.get()),
                "/api/posts": lambda q: (200, self.posts.get()),
                "/api/quotes": lambda q: (200, self.quotes.get()),
                "/api/screener": lambda q: (200, self.screener.get()),
                "/api/macro": lambda q: (200, self.macro.get()),
                "/api/screener/chart": self._chart}

    def sources(self) -> list:
        """One row per outside source for the Data health page (see gexpro/health.py)."""
        # peek, never fetch: checking health must not trigger (or wait on) the network
        first = lambda page: {"last_ok": None, "error": None, "note": f"checked the first time the {page} loads"}
        cal, posts, quotes, pos = self.calendar.peek(), self.posts.peek(), self.quotes.peek(), self.positioning.peek()
        rows = [{"name": "Economic calendar", "provider": "ForexFactory", "pages": ["News", "Levels"], "fresh_h": 3,
                 **({"last_ok": cal.get("fetched_at"), "error": cal.get("error")} if cal else first("News page"))},
                {"name": "Posts", "provider": (posts or {}).get("source") or "Truth Social", "pages": ["News", "Briefings"], "fresh_h": 2,
                 **({"last_ok": posts.get("fetched_at"), "error": posts.get("error"),
                     "note": "Truth Social did not answer" + (f" ({posts['primary_error'].removeprefix('Truth Social: ')})"
                                                             if posts.get("primary_error") else "") + ", so the backup archive is in use"
                     if posts.get("source") and posts["source"] != "Truth Social" else None} if posts else first("News page"))}]
        if quotes is None:
            rows.append({"name": "Ticker quotes", "provider": "Yahoo Finance", "pages": ["Top ticker"], **first("page")})
        else:
            qs = quotes.get("quotes") or []
            q_bad = sum(bool(q.get("stale")) for q in qs)
            rows.append({"name": "Ticker quotes", "provider": "Yahoo Finance", "pages": ["Top ticker"], "last_ok": quotes.get("ok_at"),
                         "error": "every quote failed on the last try" if not qs or q_bad == len(qs) else None,
                         "note": f"{q_bad} of {len(qs)} quotes failed on the last try" if 0 < q_bad < len(qs) else None, "fresh_h": 1})
        scr = self.screener.peek()
        if scr is None:
            rows.append({"name": "Screener prices", "provider": "Yahoo Finance", "pages": ["Screener", "Briefings"],
                         "last_ok": None, "error": None, "note": "first load in progress (about 30 seconds after start)"})
            rows.append({"name": "Earnings calendar", "provider": "Nasdaq.com", "pages": ["Screener"],
                         "last_ok": None, "error": None, "note": "first load in progress (about 30 seconds after start)"})
            rows.append({"name": "Earnings dates (second source)", "provider": "Robinhood", "pages": ["Screener"],
                         "last_ok": None, "error": None, "note": "first load in progress (about 30 seconds after start)"})
        else:
            st = scr.get("stocks") or []
            bad = sum(bool(s.get("stale")) for s in st)
            rows.append({"name": "Screener prices", "provider": "Yahoo Finance", "pages": ["Screener", "Briefings"],
                         "last_ok": scr.get("fetched") if st and bad < len(st) else None,
                         "error": "no stock prices came back" if not st or bad == len(st) else None,
                         "note": f"{bad} of {len(st)} stocks failed on the last try" if 0 < bad < len(st) else None, "fresh_h": 1})
            src = scr.get("weights_source") or ""
            backup = "fallback" in src                 # the copy bundled with the app: old by design, so not "late"
            rows.append({"name": "Index weights", "provider": "slickcharts.com", "pages": ["Screener", "Weekly recap"],
                         "last_ok": scr.get("weights_asof"), "error": None if src else "no index weights", "fresh_h": None if backup else 36,
                         "note": "slickcharts did not answer, so the copy saved with the app is in use" if backup else None})
            rows.append(_earnings_row(scr))
            rows.append(_robinhood_row(scr))
        if pos is None:
            rows.append({"name": "Big trader positioning", "provider": "CFTC", "pages": ["Briefings"], **first("weekly briefing")})
        else:
            # worked = the last good fetch; late = the OLDEST market's report (one contract that stops updating must not
            # hide behind the other), a bare date of Tuesday's positions, never shown as a time
            dates = [m.get("asof") or "" for m in (pos.get("markets") or {}).values()]
            oldest = min(dates) if dates and all(dates) else None
            rows.append({"name": "Big trader positioning", "provider": "CFTC", "pages": ["Briefings"], "last_ok": pos.get("fetched_at"),
                         "data_asof": oldest, "error": pos.get("error") or (None if len(dates) == 2 else "a market's report is missing"),
                         "fresh_h": 10 * 24, "detail": "two reports a week: Monday's positions, normally, come out on Wednesday, Wednesday's on Friday"
                         + (f"; latest positions {_short_date(oldest)}" if oldest else "")})
        return rows + self.macro.sources()

    def _chart(self, q):
        c = self.screener.charts((q.get("symbol") or [""])[0].upper())
        return (200, c) if c else (404, {"error": "not a stock on the screener"})

    POS_FIRST_S, POS_EVERY_S = 60, 3600
    MACRO_EVERY_S = 240
    SCREENER_KEPT_S = 50 * 60              # with nobody on the page: read again before Data health calls an hour-old one late

    def start(self) -> None:
        # the first Screener load fetches weights, earnings and 3-month volumes (~30 s): do it now, not on first open
        threading.Thread(target=self.screener.get, name="drivers-warmup", daemon=True).start()

        self._stop = threading.Event()

        def keep_fresh():                  # the Bias page's CFTC report; get() fetches only past its own 6 h cache
            while not self._stop.wait(self.POS_FIRST_S if first[0] else self.POS_EVERY_S):
                first[0] = False
                try:
                    self.positioning.get()
                except Exception:          # noqa: BLE001 - the row shows the last good copy and its age
                    log.exception("positioning refresh failed")

        def keep_macro():                  # the News backdrop, so the page and the briefs find it read; each part has its own life
            while not self._stop.wait(20 if first_macro[0] else self.MACRO_EVERY_S):
                first_macro[0] = False
                try:
                    self.calendar.get()
                    scr = self.screener.peek()     # the reports line prices with the Screener's page, rebuilt only when asked for
                    if scr and (datetime.now(timezone.utc) - datetime.fromisoformat(scr["fetched"])).total_seconds() > self.SCREENER_KEPT_S:
                        self.screener.get()
                    self.macro.refresh()
                except Exception:          # noqa: BLE001 - each part keeps its last good copy
                    log.exception("macro refresh failed")
        first_macro = [True]
        threading.Thread(target=keep_macro, name="macro-refresh-loop", daemon=True).start()
        first = [True]
        threading.Thread(target=keep_fresh, name="positioning-refresh", daemon=True).start()

    def stop(self) -> None:
        if getattr(self, "_stop", None):
            self._stop.set()

    def build_static(self, data: Path, state: Path) -> dict:
        cal = self._calendar = self._calendar or Calendar(cache_path=state / "ff_calendar.json")
        posts = self._posts = self._posts or Posts(cache_path=state / "truth_posts.json")
        news = cal.get()
        _write(data / "news.json", news)
        keep_copy(news, state / "calendar")      # for the history archive: the copy current before each 09:30
        _write(data / "posts.json", posts.get())
        _write(data / "quotes.json", self.quotes.get())
        self._screener = self._screener or Drivers(cache_path=state / "drivers.json", contract=self._contract)
        scr = self.screener                    # the build waits for a fresh page (a Drivers made by the app serves old ones)
        _write(data / "screener.json", scr.get(wait=True) if isinstance(scr, Drivers) else scr.get())
        _write(data / "screener-charts.json", self.screener.charts())
        self._positioning = self._positioning or Positioning(cache_path=state / "positioning.json")
        self._macro = self._macro or self._make_macro(state)
        _write(data / "macro.json", self.macro.get(wait=True))
        return {}
