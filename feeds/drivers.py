"""NQ / ES drivers for the website's Screener: the stocks that move the two futures, and by how much.

  weights    Nasdaq-100 and S&P 500 index weights, slickcharts.com (public pages, refreshed every 12 h;
             the last good copy is kept, and feeds/index_weights.json is a dated fallback)
  prices     Yahoo Finance chart data incl. pre-market and after-hours (exchange data delayed)
  volume     today's volume vs the 3-month average (daily bars, refreshed every 12 h)
  earnings   two sources, merged by merge_earnings() (owner, 19 Dec 2026; notes/prompts/earnings-source.md):
             Nasdaq.com's earnings calendar, the next 30 days, and Robinhood's earnings list, one request per stock,
             whose "verified" flag says the company confirmed the date (both refreshed every 6 h). Where api.nasdaq.com
             is switched off (this PC, hostswitch) the merged dates come from the hosted site's own build, which reads
             both on GitHub's servers (HOSTED): this computer never asks Nasdaq. The page says how far the calendar
             reaches, and marks a date the company has not confirmed "est.".

Points contribution = index weight x the stock's % move x the futures price: roughly how many NQ / ES
points that stock's move is worth. An approximation (weights drift intraday, futures carry a basis).
"""
from __future__ import annotations

import html
import json
import logging
import math
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional
from zoneinfo import ZoneInfo

from . import hostswitch

log = logging.getLogger("feeds.drivers")
NY = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36",
      "Accept": "text/html,application/json"}
WEIGHTS_URL = {"NQ": "https://www.slickcharts.com/nasdaq100", "ES": "https://www.slickcharts.com/sp500"}
INTRADAY = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1d&interval=5m&includePrePost=true"
DAILY = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=3mo&interval=1d"
EARNINGS = "https://api.nasdaq.com/api/calendar/earnings?date={d}"
# Nasdaq.com answers GitHub's servers when a request names itself and asks for JSON; with a browser's User-Agent it did
# not answer there in 20 s (3 rounds of 6 header sets, probe run 50523684592, 19 Dec 2026), and the hosted earnings
# stopped on 17 Dec. Every api.nasdaq.com request (here and feeds/weekinfo.py) and Robinhood's send these.
HONEST = {"User-Agent": "Mozilla/5.0 (INTRAQ market dashboard)", "Accept": "application/json"}
RH_EARNINGS = "https://api.robinhood.com/marketdata/earnings/?symbol={sym}"    # public, no key; class shares as BRK.B
RH_WHEN = {"am": "before open", "pm": "after close"}
SOURCES = ("Robinhood", "Nasdaq.com")
HOSTED = "https://wsevwevx.github.io/intraq/data/screener.json"   # the hosted build's page ($GEXPRO_SCREENER_MIRROR)
EARN_DAYS = 30
FUTURES = {"NQ": "NQ=F", "ES": "ES=F"}                             # unless `contract` names the levels' own (feeds/quotes.py)
FALLBACK = Path(__file__).with_name("index_weights.json")
ROW = re.compile(r'<tr><td>\d+</td><td[^>]*><a href="/symbol/([^"]+)">([^<]*)</a></td><td><a[^>]*>[^<]*</a></td><td>([\d.]+)%</td>')
WHEN = {"time-pre-market": "before open", "time-after-hours": "after close"}
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def unescape(s: str) -> str:
    """Company names arrive HTML-encoded ("Eli Lilly &amp; Co.")."""
    return html.unescape(s)


def parse_weights(page: str) -> list:
    """[[symbol, company, weight %], ...] in index order."""
    return [[s, unescape(name).strip(), float(w)] for s, name, w in ROW.findall(page)]


def _ok(*v) -> bool:
    return all(isinstance(x, (int, float)) and math.isfinite(x) for x in v)


def _bars(r: dict) -> list:
    """[[unix seconds, open, high, low, close], ...] from one chart result, empty bars skipped."""
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0]
    o, h, lo, c = (q.get(k) or [] for k in ("open", "high", "low", "close"))
    return [[int(t), round(o[i], 2), round(h[i], 2), round(lo[i], 2), round(c[i], 2)]
            for i, t in enumerate(r.get("timestamp") or []) if i < min(len(o), len(h), len(lo), len(c)) and _ok(t, o[i], h[i], lo[i], c[i]) and 0 < t < 1 << 32]


def _read(parse: Callable, raw: Optional[bytes]) -> Optional[dict]:
    """One stock's answer, or None: one that cannot be read, whatever its form, takes no other stock along."""
    try:
        return parse(raw) if raw else None
    except Exception as e:                          # noqa: BLE001
        log.info("drivers: an answer that cannot be read: %s", e)
        return None


def parse_intraday(raw: bytes) -> Optional[dict]:
    """Last regular-session price and change, the latest pre-market / after-hours print, and the day's
    5-minute bars (pre-market and after-hours included) for the stock's chart."""
    try:
        r = json.loads(raw)["chart"]["result"][0]
        m = r["meta"]
        price, prev = float(m["regularMarketPrice"]), float(m["chartPreviousClose"])
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    if not (math.isfinite(price) and math.isfinite(prev)) or price <= 0 or prev <= 0:
        return None
    reg = (m.get("currentTradingPeriod") or {}).get("regular") or {}
    t = m.get("regularMarketTime")
    t = int(t) if isinstance(t, (int, float)) and math.isfinite(t) and t > 0 else None
    volume = m.get("regularMarketVolume")
    out = {"price": price, "prev": prev, "pct": (price / prev - 1) * 100, "volume": volume if _ok(volume) else None, "ext": None,
           "bars": _bars(r), "session": [reg.get("start"), reg.get("end")],
           # the price's own time; on a weekend a future's newest trade is Friday's, before the day Yahoo now reports
           # (its "previous close" is then that same price: a change of 0 that is no move; site sweep, 13 Dec 2026)
           "time": datetime.fromtimestamp(t, timezone.utc).isoformat() if t else None,
           "traded": None if t is None or not reg.get("start") else t >= reg["start"]}
    closes = ((r.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    last = next(((t, c) for t, c in zip(reversed(r.get("timestamp") or []), reversed(closes)) if c and _ok(c)), None)
    if last and reg.get("start") and reg.get("end"):
        t, c = last
        # Yahoo's periods are today's: a print before today's pre-market opened is the last session's after-hours
        # (site sweep, 14 Dec 2026: Friday 7:59 PM prints read "PRE" on Monday at 1 AM)
        pre0 = ((m.get("currentTradingPeriod") or {}).get("pre") or {}).get("start")
        session = ("after" if t >= reg["end"] or (pre0 and t < pre0) else "pre" if t < reg["start"] else None)
        if session and abs(c / price - 1) > 1e-6:
            out["ext"] = {"session": session, "price": round(c, 4), "pct": (c / price - 1) * 100,
                          "time": datetime.fromtimestamp(t, timezone.utc).isoformat()}
    return out


def month(bars: list, price: float, at: Optional[str]) -> list:
    """The Screener's 20-day line: the last 20 daily closes from before the price's own day, then the price. Taken from the
    bars' dates, not their count: daily bars read before the open end with yesterday's, and dropping "the last one, it may
    be today" left yesterday out of the line all session."""
    if at:
        day = datetime.fromisoformat(at).astimezone(NY).date()
        bars = [b for b in bars if datetime.fromtimestamp(b[0], NY).date() < day]
    else:
        bars = bars[:-1]                        # a price without a time: the newest bar may be its own day
    return [b[4] for b in bars[-20:]] + [round(price, 2)]


def parse_daily(raw: bytes) -> Optional[dict]:
    """3-month average volume (the last bar is excluded: it may be today) and the daily bars, for the stock's chart and
    its 20-day line."""
    try:
        r = json.loads(raw)["chart"]["result"][0]
        q = r["indicators"]["quote"][0]
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    vols = [v for v in (q.get("volume") or [])[:-1] if v and _ok(v)]
    return {"avg_volume": sum(vols) / len(vols) if vols else None, "bars": _bars(r)}


def parse_earnings(raw: bytes, day: str) -> dict:
    """{symbol: {"date", "when"}} from one day of Nasdaq.com's earnings calendar."""
    try:
        rows = json.loads(raw)["data"]["rows"] or []
    except (KeyError, TypeError, ValueError):
        return {}
    return {r["symbol"]: {"date": day, "when": WHEN.get(r.get("time"), "")} for r in rows if r.get("symbol")}


def parse_robinhood(raw: bytes, since: str) -> Optional[dict]:
    """The first report dated on or after `since` (YYYY-MM-DD, the ET day before today: a report just out still reads
    "last:", as in Nasdaq's calendar) in Robinhood's earnings list for one stock: {"date", "when", "verified"}, None
    when it lists none. ValueError when the body is not that list."""
    try:
        res = json.loads(raw)["results"]
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"not an earnings list ({type(e).__name__})") from None
    if not isinstance(res, list):
        raise ValueError("not an earnings list")
    best = None
    for x in res:
        rep = x.get("report") if isinstance(x, dict) else None
        d = rep.get("date") if isinstance(rep, dict) else None
        if not (isinstance(d, str) and DAY.fullmatch(d)) or d < since or (best and best["date"] <= d):
            continue
        best = {"date": d, "when": RH_WHEN.get(rep.get("timing"), ""), "verified": rep.get("verified") is True}
    return best


def merge_earnings(nd: Optional[dict], rh: Optional[dict]) -> Optional[dict]:
    """One stock's next report from Nasdaq.com's calendar (nd: {"date", "when"}) and Robinhood's list (rh: {"date",
    "when", "verified"}), the owner's rule (19 Dec 2026): {"date", "when", "status", "sources", "other"}.
      same date        that date, both sources; "confirmed" when Robinhood says verified, else "estimated"
      dates differ     Robinhood's when verified ("confirmed"), else the earlier of the two ("estimated"); the other
                       source's date in "other" ({"date", "source"})
      one source       its date; Nasdaq.com alone says nothing about confirmation (status None)
    "when" (before open / after close) is the shown date's; two sources that disagree on it give ""."""
    if not rh:
        return {"date": nd["date"], "when": nd["when"], "status": None, "sources": ["Nasdaq.com"], "other": None} if nd else None
    st = "confirmed" if rh["verified"] else "estimated"
    if not nd:
        return {"date": rh["date"], "when": rh["when"], "status": st, "sources": ["Robinhood"], "other": None}
    if nd["date"] == rh["date"]:
        when = rh["when"] if not nd["when"] or nd["when"] == rh["when"] else "" if rh["when"] else nd["when"]
        return {"date": rh["date"], "when": when, "status": st, "sources": list(SOURCES), "other": None}
    if rh["verified"] or rh["date"] < nd["date"]:
        return {"date": rh["date"], "when": rh["when"], "status": st, "sources": ["Robinhood"],
                "other": {"date": nd["date"], "source": "Nasdaq.com"}}
    return {"date": nd["date"], "when": nd["when"], "status": "estimated", "sources": ["Nasdaq.com"],
            "other": {"date": rh["date"], "source": "Robinhood"}}


def _entry(e) -> Optional[dict]:
    """A merged entry as the page reads it, from a hosted page or a cache of any age: only well-formed fields (the page
    sorts and compares dates as YYYY-MM-DD text); an entry from before the second source is Nasdaq.com's alone."""
    if not (isinstance(e, dict) and isinstance(e.get("date"), str) and DAY.fullmatch(e["date"])):
        return None
    src = e.get("sources")
    src = [s for s in SOURCES if s in src] if isinstance(src, list) else ["Nasdaq.com"]
    o = e.get("other")
    o = {"date": o["date"], "source": o["source"]} if isinstance(o, dict) and isinstance(o.get("date"), str) \
        and DAY.fullmatch(o["date"]) and o.get("source") in SOURCES else None
    return {"date": e["date"], "when": e.get("when") if e.get("when") in WHEN.values() else "",
            "status": e.get("status") if e.get("status") in ("confirmed", "estimated") else None, "sources": src or ["Nasdaq.com"],
            "other": o}


class Drivers:
    def __init__(self, cache_path: Optional[Path] = None, ttl_s: float = 120.0, top: int = 15,
                 opener: Callable = urllib.request.urlopen, clock: Callable[[], float] = time.time, background: bool = False,
                 contract: Callable[[str], Optional[str]] = lambda label: None):
        self.cache_path, self.ttl_s, self.top, self.opener, self.clock, self.contract = cache_path, ttl_s, top, opener, clock, contract
        self.background = background            # the local app: past its life the page is served at once, rebuilt behind
        self._lock = threading.Lock()           # quick state (_out, _fetched, _charts, _refreshing)
        self._build_lock = threading.Lock()     # one build at a time
        self._refreshing = False
        self._big: list = []                    # names of 1% or more outside the top `top`: their report dates only (News)
        self._slow = {"weights": None, "weights_at": 0.0, "earnings": {}, "earnings_at": 0.0, "daily": {}, "rh": {}, "rh_at": 0.0}
        self._prices: dict = {}
        self._out: Optional[dict] = None
        self._charts: dict = {}
        self._fetched = -1e18
        if cache_path and cache_path.exists():
            try:
                self._slow.update(json.loads(cache_path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass

    def _get(self, url: str, timeout: float = 15, headers: dict = UA) -> bytes:
        hostswitch.check(url)
        with self.opener(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
            return r.read()

    def _try(self, url: str, headers: dict = UA) -> Optional[bytes]:
        try:
            return self._get(url, headers=headers)
        except Exception as e:
            log.info("drivers: %s failed: %s", url, e)
            return None

    # ---- slow data: weights (12 h), earnings (6 h), average volume and sparkline (12 h), saved between runs
    def _refresh_slow(self, now: float, symbols_hint: list) -> None:
        S = self._slow
        if now - S["weights_at"] >= 12 * 3600 or not S["weights"]:
            got = {}
            for mkt, url in WEIGHTS_URL.items():
                raw = self._try(url)
                rows = parse_weights(raw.decode("utf-8", "replace")) if raw else []
                if len(rows) >= 50:
                    got[mkt] = rows
            if len(got) == 2:
                S["weights"] = {"asof": datetime.fromtimestamp(now, timezone.utc).isoformat(), "source": "slickcharts.com", **got}
                S["weights_at"] = now
            elif not S["weights"]:
                try:
                    S["weights"] = json.loads(FALLBACK.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    S["weights"] = None
        if now - S["earnings_at"] >= 6 * 3600 and hostswitch.why_off(EARNINGS):
            if now >= S.get("earnings_retry_at", 0):
                self._earnings_from_hosted(now)
        elif now - S["earnings_at"] >= 6 * 3600:
            today = datetime.fromtimestamp(now, NY).date()
            days = [today + timedelta(days=i) for i in range(-1, EARN_DAYS + 1)]
            days = [d for d in days if d.weekday() < 5]
            with ThreadPoolExecutor(max_workers=4) as ex:
                raws = list(ex.map(lambda d: self._try(EARNINGS.format(d=d.isoformat()), HONEST), days))
            if any(raws):
                cal: dict = {}
                for d, raw in zip(days, raws):
                    for sym, e in (parse_earnings(raw, d.isoformat()) if raw else {}).items():
                        cal.setdefault(sym, e)            # earliest date first: the next report
                S.update(earnings=cal, earnings_at=now, earnings_asof=datetime.fromtimestamp(now, timezone.utc).isoformat(),
                         earnings_through=(today + timedelta(days=EARN_DAYS)).isoformat(), earnings_via=None,
                         earnings_covered=None, earnings_error=None)
            else:
                S["earnings_error"] = "Nasdaq.com did not answer"
        if symbols_hint and not hostswitch.why_off(EARNINGS):
            self._refresh_robinhood(now, symbols_hint + [b[0] for b in self._big])
        stale = [s for s in symbols_hint if now - (S["daily"].get(s) or {}).get("at", 0) >= 12 * 3600
                 or "bars" not in (S["daily"].get(s) or {})]            # copies cached before the charts had bars
        if stale:
            with ThreadPoolExecutor(max_workers=6) as ex:
                raws = list(ex.map(lambda s: self._try(DAILY.format(sym=urllib.parse.quote(s))), stale))
            for s, raw in zip(stale, raws):
                d = _read(parse_daily, raw)
                if d:
                    S["daily"][s] = dict(d, at=now)
        if self.cache_path:
            try:
                self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                self.cache_path.write_text(json.dumps(S), encoding="utf-8")
            except OSError:
                pass

    def _refresh_robinhood(self, now: float, symbols: list) -> None:
        """Robinhood's next report for each stock on the page: all of them every 6 h, a stock new to the page at once. A
        stock that did not answer keeps its last answer; when none answered, the next try is in an hour."""
        S = self._slow
        rh = S.setdefault("rh", {})
        due = now - (S.get("rh_at") or 0) >= 6 * 3600 and now >= S.get("rh_retry_at", 0)
        ask = [s.replace("-", ".") for s in symbols]
        ask = ask if due else [s for s in ask if s not in rh]
        if not ask:
            return
        since = (datetime.fromtimestamp(now, NY).date() - timedelta(days=1)).isoformat()

        def one(sym):
            try:
                raw = self._get(RH_EARNINGS.format(sym=urllib.parse.quote(sym)), headers=HONEST)
                return sym, parse_robinhood(raw, since), None
            except Exception as e:                  # noqa: BLE001 - any failure: this stock keeps its last answer
                return sym, None, f"{type(e).__name__}: {e}"[:120]

        with ThreadPoolExecutor(max_workers=6) as ex:
            got = list(ex.map(one, ask))
        bad = [(s, err) for s, _, err in got if err]
        for s, e, err in got:
            if not err:
                rh[s] = e
        if len(bad) == len(got):
            S["rh_retry_at"] = now + 3600
            S["rh_error"] = f"Robinhood did not answer ({bad[0][1]})"
            return
        if due:
            S.update(rh_at=now, rh_asof=datetime.fromtimestamp(now, timezone.utc).isoformat())
        S["rh_error"] = f"{len(bad)} of {len(got)} stocks did not answer (first: {bad[0][0]}, {bad[0][1]})" if bad else None

    def _earnings_from_hosted(self, now: float) -> None:
        """api.nasdaq.com is switched off here: the earnings dates of the hosted build's page, which read Nasdaq.com on
        GitHub's servers, with the time it read them and the last day its calendar covers. Its stocks are the same top
        names (same weights source); a stock it does not list stays unavailable, never "none". A copy of a copy is
        refused, and a failure keeps the last good dates (their own as-of time) and tries again in an hour."""
        S = self._slow
        url = os.environ.get("GEXPRO_SCREENER_MIRROR") or HOSTED
        try:
            d = json.loads(self._get(url))
            asof, through = d.get("earnings_asof"), d.get("earnings_through")
            if d.get("earnings_via"):
                raise ValueError("it holds a copy itself, not Nasdaq.com's own answer")
            if not (isinstance(asof, str) and isinstance(through, str) and DAY.fullmatch(through) and isinstance(d.get("stocks"), list)):
                raise ValueError("it carries no earnings calendar")
            more = d.get("more") if isinstance(d.get("more"), list) else []
            stocks = [s for s in d["stocks"] + more if isinstance(s, dict) and isinstance(s.get("symbol"), str)]
            # only well-formed entries reach the page: the hosted build has merged both sources already
            cal = {s["symbol"].replace("-", "."): e for s in stocks for e in [_entry(s.get("earnings"))] if e}
            rh_asof = d.get("earnings_rh_asof")
            S.update(earnings=cal, earnings_at=now, earnings_asof=asof, earnings_through=through, earnings_via="hosted",
                     earnings_covered=sorted(s["symbol"] for s in stocks), earnings_error=None,
                     rh_asof=rh_asof if isinstance(rh_asof, str) else None,
                     rh_error=d.get("earnings_rh_error") if isinstance(d.get("earnings_rh_error"), str) else None)
        except Exception as e:                      # noqa: BLE001 - any failure: unavailable, with the reason
            log.info("drivers: hosted earnings %s failed: %s", url, e)
            S["earnings_retry_at"] = now + 3600       # again in an hour; earnings_at stays the last good read
            S["earnings_error"] = f"the hosted site's copy could not be read ({e})"

    def _earnings_meta(self) -> dict:
        """How far the earnings calendar reaches, when it was read and by whom, for the page and Data health."""
        S = self._slow
        at = S.get("earnings_at") or 0
        asof = S.get("earnings_asof") or (datetime.fromtimestamp(at, timezone.utc).isoformat() if at and S.get("earnings") else None)
        through = S.get("earnings_through") or ((datetime.fromtimestamp(at, NY).date() + timedelta(days=EARN_DAYS)).isoformat()
                                                if asof else None)    # a copy saved before these fields: read at earnings_at
        off = hostswitch.why_off(EARNINGS)
        hosted = S.get("earnings_via") == "hosted"
        return {"earnings_asof": asof, "earnings_through": through, "earnings_via": S.get("earnings_via"),
                "earnings_source": "Robinhood and Nasdaq.com" + (", read by the hosted site's build" if hosted else ""),
                "earnings_error": S.get("earnings_error") or (f"Nasdaq.com: {off}" if off and not asof else None),
                "earnings_rh_asof": S.get("rh_asof"),
                "earnings_rh_error": S.get("rh_error") or ("Robinhood: read by the hosted site's build, which has not been read yet"
                                                           if off and not hosted and not S.get("rh_asof") else None)}

    def peek(self) -> Optional[dict]:
        """The last built page without waiting: None until the first load (about 30 s) finishes."""
        return self._out

    def weights(self) -> dict:
        """{"NQ": {yahoo symbol: weight %}, "ES": {...}}: every index member, from the last good copy."""
        self.get()                                               # loads them on first use
        with self._lock:
            W = self._slow["weights"] or {}
            return {m:{s.replace(".", "-"): w for s, _, w in W.get(m) or []} for m in ("NQ", "ES")}

    def universe(self) -> list:
        """The top `top` names by weight in each index, merged: [(yahoo symbol, name, w_nq, w_es)]."""
        W = self._slow["weights"] or {}
        nq = {s: (n, w) for s, n, w in W.get("NQ") or []}
        es = {s: (n, w) for s, n, w in W.get("ES") or []}
        pick = [s for s, _, _ in (W.get("NQ") or [])[:self.top]] + [s for s, _, _ in (W.get("ES") or [])[:self.top]]
        seen, out = set(), []
        for s in pick:
            if s in seen:
                continue
            seen.add(s)
            name = unescape((nq.get(s) or es.get(s))[0])         # also cached / bundled copies saved before decoding
            out.append((s.replace(".", "-"), name, nq.get(s, (None, 0.0))[1], es.get(s, (None, 0.0))[1]))
        return out

    def big_names(self, shown: list) -> list:
        """Names of at least 1% of either index that the page does not show: [(yahoo symbol, name, w_nq, w_es)]. The News
        page's "who reports next" must not miss one because it is 16th by weight."""
        W = self._slow["weights"] or {}
        rows: dict = {}
        for i, m in enumerate(("NQ", "ES")):
            for s, n, w in W.get(m) or []:
                rows.setdefault(s.replace(".", "-"), [unescape(n), 0.0, 0.0])[i + 1] = w
        return [(s, n, a, b) for s, (n, a, b) in rows.items() if max(a, b) >= 1.0 and s not in shown]

    def _earnings_of(self, sym: str) -> Optional[dict]:
        cal, key = self._slow["earnings"], sym.replace("-", ".")
        if self._slow.get("earnings_via") == "hosted":                  # merged by the hosted build
            return _entry(cal.get(key) or cal.get(sym))
        return merge_earnings(_entry(cal.get(key) or cal.get(sym)), (self._slow.get("rh") or {}).get(key))

    def get(self, wait: bool = False) -> dict:
        """The page, rebuilt at most every ttl_s. With background=True (the local app) an old page is served at once,
        marked "refreshing", while a new one is built behind it: a cold Screener open waited 2.15 s on ~32 Yahoo calls
        (speed budget, 13 Dec 2026). Every price carries its own time, so the old page reads as what it is. wait=True,
        or background=False (the hosted build, tests), builds first."""
        now = self.clock()
        with self._lock:
            out = self._out
            if out is not None and now - self._fetched < self.ttl_s:
                return dict(out, refreshing=True) if self._refreshing else out     # a build behind has started
            if out is not None and self.background and not wait:
                if not self._refreshing:
                    self._refreshing = True
                    threading.Thread(target=self._build_behind, name="drivers-refresh", daemon=True).start()
                return dict(out, refreshing=True)
        return self._build()

    def _build_behind(self) -> None:
        try:
            self._build()
        except Exception:                           # noqa: BLE001 - the old page stays; tried again in 30 s
            log.exception("drivers: background refresh failed")
            with self._lock:                        # the build stamped its start: let a new one run soon (code review)
                self._fetched = self.clock() - self.ttl_s + 30
        finally:
            with self._lock:
                self._refreshing = False

    def _build(self) -> dict:
        with self._build_lock:
            now = self.clock()
            if self._out is not None and now - self._fetched < self.ttl_s:
                return self._out                    # built by another caller while this one waited
            self._fetched = now
            self._refresh_slow(now, [])
            uni = self.universe()
            syms = [u[0] for u in uni]
            self._big = self.big_names(syms)
            self._refresh_slow(now, syms)
            futs = {m: self.contract(m) or sym for m, sym in FUTURES.items()}
            want = syms + list(futs.values())
            with ThreadPoolExecutor(max_workers=6) as ex:
                raws = list(ex.map(lambda s: self._try(INTRADAY.format(sym=urllib.parse.quote(s))), want))
            for s, raw in zip(want, raws):
                p = _read(parse_intraday, raw)
                if p:
                    self._prices[s] = dict(p, stale=False)
                elif s in self._prices:
                    self._prices[s]["stale"] = True
            fut = {m: self._prices.get(sym) for m, sym in futs.items()}
            stocks = []
            for sym, name, w_nq, w_es in uni:
                p = self._prices.get(sym)
                if not p:
                    continue
                d = self._slow["daily"].get(sym) or {}
                e = self._earnings_of(sym)
                covered = self._slow.get("earnings_covered")
                row = {"symbol": sym, "name": name, "price": p["price"], "pct": p["pct"], "change": p["price"] - p["prev"],
                       "ext": p["ext"], "volume": p["volume"], "avg_volume": d.get("avg_volume"),
                       "rel_volume": p["volume"] / d["avg_volume"] if p["volume"] and d.get("avg_volume") else None,
                       "w_nq": w_nq, "w_es": w_es, "spark": month(d.get("bars") or [], p["price"], p.get("time")),
                       "earnings": e, "earn_known": bool(e) or covered is None or sym in covered,
                       "earn_move": None, "stale": p["stale"], "time": p.get("time")}     # this price's own time
                for m, w in (("nq", w_nq), ("es", w_es)):
                    f = fut[m.upper()]
                    row["pts_" + m] = w / 100 * p["pct"] / 100 * f["price"] if f and w else None
                    row["ext_pts_" + m] = w / 100 * p["ext"]["pct"] / 100 * f["price"] if f and w and p["ext"] else None
                    row["earn_pts_" + m] = None        # the earnings implied move needs a stock option chain: none free
                stocks.append(row)
            totals = {}
            for m in ("NQ", "ES"):
                k, f = m.lower(), fut[m]
                rows = [r for r in stocks if r["w_" + k]]
                moved = f is not None and f.get("traded") is not False
                totals[m] = {"futures": {"price": f["price"], "time": f.get("time"),
                                         "change": f["price"] - f["prev"] if moved else None, "pct": f["pct"] if moved else None,
                                         "note": None if moved else "no trade yet in the session"} if f else None,
                             "names": len(rows), "weight": sum(r["w_" + k] for r in rows),
                             "pts": sum(r["pts_" + k] or 0 for r in rows), "ext_pts": sum(r["ext_pts_" + k] or 0 for r in rows),
                             "up": sum(r["pct"] > 0 for r in rows), "down": sum(r["pct"] < 0 for r in rows)}
            # each stock's chart, from the same downloads: today's 5-minute bars and 3 months of daily bars
            self._charts = {r["symbol"]: {"symbol": r["symbol"], "name": r["name"], "prev": self._prices[r["symbol"]]["prev"],
                                          "session": self._prices[r["symbol"]].get("session"),
                                          "intraday": self._prices[r["symbol"]].get("bars") or [],
                                          "daily": (self._slow["daily"].get(r["symbol"]) or {}).get("bars") or []} for r in stocks}
            W = self._slow["weights"] or {}
            times = [p["time"] for p in (self._prices.get(r["symbol"]) for r in stocks) if p and p.get("time")]
            self._out = {"fetched": datetime.fromtimestamp(now, timezone.utc).isoformat(),
                         "prices_asof": max(times) if times else None,     # the newest stock price's own time
                         "weights_asof": W.get("asof"), "weights_source": W.get("source"),
                         **self._earnings_meta(),
                         "source": "Weights: slickcharts.com. Prices: Yahoo Finance, delayed. Earnings: Robinhood and Nasdaq.com"
                                   + ((", read by the hosted site's build (this computer never asks Nasdaq.com)."
                                       if self._slow.get("earnings_via") == "hosted" else " (Nasdaq.com is switched off on this computer).")
                                      if hostswitch.why_off(EARNINGS) else "."),
                         "totals": totals, "stocks": stocks,
                         # not on the page (or without a price just now): the other names of 1% or more, for the News page's
                         # reports line
                         "more": [{"symbol": s, "name": n, "w_nq": a, "w_es": b, "earnings": self._earnings_of(s),
                                   "earn_known": self._slow.get("earnings_covered") is None or s in self._slow["earnings_covered"]}
                                  for s, n, a, b in self.big_names([r["symbol"] for r in stocks])]}
            return self._out

    def charts(self, symbol: Optional[str] = None) -> dict:
        """Chart bars for one stock ({} if unknown), or {symbol: chart} for every stock on the page."""
        self.get()
        with self._lock:
            return dict(self._charts.get(symbol) or {}) if symbol else dict(self._charts)
