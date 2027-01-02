"""Market quotes for the website's scrolling ticker: real prices from Yahoo Finance's public chart data.

  GET https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=1d&interval=1d
  -> chart.result[0].meta: regularMarketPrice, chartPreviousClose, regularMarketTime, currency

Cash indexes, yields and stocks are asked for 5 days, and their previous close is the daily bar of the trading day before
the price's own. After the close chartPreviousClose can stay a day behind: on the evening of 22 Dec 2026 it was Friday's
for SPX, the Dow, the Russell and the VIX, and the tape said SPX +0.23% on a day it lost 0.42%. Yahoo's daily bar can
also stay empty through the whole next session (22 Dec's, all of 23 Dec): then agreed_prev() asks the one-day answer.

ES and NQ are asked for by the contract the levels are in (`contract`, e.g. NQH27.CME). Yahoo's own ES=F / NQ=F changes
contract later, inside a session: from 9 to 14 Dec 2026 it was 1% under the levels' contract, price and previous close.

Exchange data is delayed (indexes and futures about 10-15 minutes; crypto near real time). Fetched at
most every `ttl_s` (default 60 s); a symbol that fails keeps its last good quote, marked stale.
"""
from __future__ import annotations

import json
import logging
import math
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Callable, Optional

log = logging.getLogger("feeds.quotes")
URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1d&interval=1d"
AGREE_PCT = 0.01             # Yahoo gives its percent change to 3 decimals
WAIT_S = 5.0                 # a question waits this long for one that is already reading
DAYS_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=1d"

# (label, Yahoo symbol, decimals, kind) - the big ones a futures trader watches
SYMBOLS = [
    ("ES", "ES=F", 2, "future"), ("NQ", "NQ=F", 2, "future"), ("SPX", "^GSPC", 2, "index"), ("NDX", "^NDX", 2, "index"),
    ("DOW", "^DJI", 2, "index"), ("RUT", "^RUT", 2, "index"), ("VIX", "^VIX", 2, "index"), ("DXY", "DX-Y.NYB", 3, "index"),
    ("10Y", "^TNX", 3, "yield"), ("Gold", "GC=F", 1, "future"), ("OIL", "CL=F", 2, "future"),
    ("BTC", "BTC-USD", 0, "crypto"), ("ETH", "ETH-USD", 2, "crypto"), ("SOL", "SOL-USD", 2, "crypto"),
    ("NVDA", "NVDA", 2, "stock"), ("AAPL", "AAPL", 2, "stock"), ("MSFT", "MSFT", 2, "stock"), ("TSLA", "TSLA", 2, "stock"),
]


def by_days(sym: str) -> bool:
    """A cash session a day, so a daily bar is a close. Futures, the dollar index and crypto trade around the clock."""
    return sym.startswith("^") or sym.isalpha()


def day_before(result: dict) -> Optional[float]:
    """The close of the newest daily bar dated (in the exchange's time) before the price; None when that day's close is
    missing: an older day's would give another day's change."""
    off, when = int(result["meta"].get("gmtoffset") or 0), int(result["meta"]["regularMarketTime"])
    closes = result["indicators"]["quote"][0]["close"]
    before = [(t, c) for t, c in zip(result.get("timestamp") or [], closes) if (t + off) // 86400 < (when + off) // 86400]
    return float(before[-1][1]) if before and before[-1][1] is not None else None


def agreed_prev(days_raw: bytes, one_raw: bytes) -> Optional[float]:
    """The previous close when the daily bar of the day before is empty: the one-day answer's chartPreviousClose, only when
    Yahoo's own percent change says the same, both answers' prices are of the same day, and it is not an older bar's
    close (the field stuck a day behind); else None."""
    try:
        r5, m = json.loads(days_raw)["chart"]["result"][0], json.loads(one_raw)["chart"]["result"][0]["meta"]
        off = int(m.get("gmtoffset") or 0)
        day = lambda t: (int(t) + off) // 86400
        price, prev, pct = float(m["regularMarketPrice"]), float(m["chartPreviousClose"]), float(m["regularMarketChangePercent"])
        if day(m["regularMarketTime"]) != day(r5["meta"]["regularMarketTime"]):
            return None
        older = [c for c in r5["indicators"]["quote"][0]["close"] if c is not None]
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    if not all(map(math.isfinite, (price, prev, pct))) or price <= 0 or prev <= 0:
        return None
    if abs((price / prev - 1) * 100 - pct) > AGREE_PCT or any(abs(c / prev - 1) < 1e-6 for c in older):
        return None
    return prev


def parse(raw: bytes, days: bool = False) -> Optional[dict]:
    """price, previous close, change and its time from one chart response; None if unusable. `days`: a DAYS_URL answer;
    without the day before's close the price still shows and its change is None."""
    try:
        r = json.loads(raw)["chart"]["result"][0]
        m = r["meta"]
        price, prev = float(m["regularMarketPrice"]), day_before(r) if days else float(m["chartPreviousClose"])
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    if prev is None and math.isfinite(price) and price > 0:
        return {"price": price, "prev": None, "change": None, "pct": None,
                "time": datetime.fromtimestamp(int(m["regularMarketTime"]), timezone.utc).isoformat()}
    if not (math.isfinite(price) and math.isfinite(prev)) or price <= 0 or prev <= 0:
        return None
    return {"price": price, "prev": prev, "change": price - prev, "pct": (price / prev - 1) * 100,
            "time": datetime.fromtimestamp(int(m.get("regularMarketTime") or 0), timezone.utc).isoformat()}


class Quotes:
    def __init__(self, ttl_s: float = 60.0, opener: Callable = urllib.request.urlopen, clock: Callable[[], float] = time.time,
                 symbols: list = SYMBOLS, contract: Callable[[str], Optional[str]] = lambda label: None):
        """contract(label): the symbol to ask for instead now, or None."""
        self.ttl_s, self.opener, self.clock, self.symbols, self.contract = ttl_s, opener, clock, symbols, contract
        self._lock = threading.Lock()
        self._answer: Optional[dict] = None     # the last whole answer: replaced, never changed, so it can be given out without the lock
        self._last: dict[str, dict] = {}
        self._agreed: dict[str, tuple] = {}     # symbol -> (the price's day, the previous close agreed_prev found)
        self._fetched = -1e18
        self._ok = -1e18                    # the last time at least one quote came back

    def _one(self, sym: str) -> Optional[dict]:
        days = by_days(sym)
        try:
            raw = self._read(DAYS_URL if days else URL, sym)
            got = parse(raw, days)
        except Exception as e:
            log.info("quote %s failed: %s", sym, e)
            return None
        if days and got and got["prev"] is None:
            day = got["time"][:10]                  # a cash session never crosses midnight UTC
            if self._agreed.get(sym, (None,))[0] != day:
                try:
                    prev = agreed_prev(raw, self._read(URL, sym))
                except Exception as e:
                    log.info("quote %s: no one-day answer: %s", sym, e)
                    prev = None
                if prev is None:
                    return got
                self._agreed[sym] = (day, prev)
            prev = self._agreed[sym][1]
            got.update(prev=prev, change=got["price"] - prev, pct=(got["price"] / prev - 1) * 100)
        return got

    def _read(self, url: str, sym: str) -> bytes:
        req = urllib.request.Request(url.format(sym=urllib.parse.quote(sym)), headers={"User-Agent": "Mozilla/5.0 (INTRAQ ticker)"})
        with self.opener(req, timeout=10) as r:
            return r.read()

    def get(self) -> dict:
        """The quotes, read again when they are ttl_s old. While another question reads them, the last ones, which carry their own times;
        with none yet it waits for them."""
        while not self._lock.acquire(timeout=WAIT_S):
            if self._answer:
                return self._answer
        try:
            now = self.clock()
            if now - self._fetched >= self.ttl_s:
                self._fetched = now
                want = [(label, self.contract(label) or sym) for label, sym, _, _ in self.symbols]
                with ThreadPoolExecutor(max_workers=6) as ex:
                    got = dict(zip([s for _, s in want], ex.map(self._one, [s for _, s in want])))
                if any(got.values()):
                    self._ok = now
                for label, sym in want:
                    if got.get(sym):
                        self._last[label] = dict(got[sym], stale=False, symbol=sym)
                    elif label in self._last:
                        self._last[label]["stale"] = True
            self._answer = self._payload()
            return self._answer
        finally:
            self._lock.release()

    def peek(self) -> Optional[dict]:
        """The last result without fetching (None before the first fetch)."""
        return self._answer

    def _payload(self) -> dict:
        quotes = [dict(self._last[label], label=label, dp=dp, kind=kind) for label, _, dp, kind in self.symbols if label in self._last]
        return {"fetched": datetime.fromtimestamp(self._fetched, timezone.utc).isoformat() if self._fetched > 0 else None,
                "ok_at": datetime.fromtimestamp(self._ok, timezone.utc).isoformat() if self._ok > 0 else None,
                "source": "Yahoo Finance (exchange data delayed)", "quotes": quotes}
