"""Who bought and who sold, minute by minute, where that can really be told (/api/order-flow, this PC only; the owner, 31 Dec 2026: "add more orderflow
confirmations").

  source    the option trades of NDX and QQQ (for NQ), of SPX and SPY (for ES), each with the bid and ask it met, as gexpro/trade_stream.py saved them:
            near the money, up to 7 days to run. No request of its own, and nothing here touches the stream.
  side      trade_stream.side: above the middle of its own quote bought, below it sold.
  up, down  contracts. Up: calls bought and puts sold; down: calls sold and puts bought. `none`: at the middle, or without a quote.
  minute    by the exchange's own time of each trade. An answer holds whole minutes only, up to `to`: when the newest file was written.
  on        when the stream was connected. A minute it was away for in part is not a quiet one: the page has to leave it out.

What it is not: the futures' own delta. Their feed always gives the bid as its price, so it has no side, and most of QQQ's and SPY's own trades
are reported off the exchange, where the quote beside them does not tell who bought: their lean went against price in the same minutes (tried on
three days, 31 Dec 2026). The options' lean goes with it. That is about the same minutes: nothing has shown that it says what price does next.
No level, grade or alert reads it.

A finished day is kept (order_flow/{day}-{market}.json) and never counted again. Recount: tools/verify_order_flow.py.
"""
from __future__ import annotations

import gzip
import json
import logging
import threading
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from gexsys import atomic, marketcal

from .trade_stream import PATH, side

log = logging.getLogger("gexpro.order_flow")
FOLDER = {"NQ": "NDX", "ES": "SPX"}
READ_S, REST_S = 10.0, 0.01                  # between two looks for new files; after each file, so that the pages stay quick
LAG_S = 5                                    # a trade is here so long after its own time: the newest file's last seconds may still miss some
AFTER_S = 1800                               # a day is finished so long after its close
KEPT = 8                                     # days in memory


def hours(d: date) -> tuple[int, int]:
    """(when the futures day of d begins, the evening before; its cash close), epoch s."""
    return int(marketcal.globex_open(d).timestamp()), int(marketcal.rth_close_dt(d).timestamp())


def add(minutes: dict, line: str, lo: float, hi: float) -> None:
    """One trade as Tradier sent it, into {minute's start: [up, down, none]}."""
    e = json.loads(line)
    if e.get("type") != "timesale" or e.get("cancel") or e.get("correction"):
        return
    try:
        t, n, kind = int(e["date"]) / 1000, float(e["size"]), e["symbol"][-9]
    except (KeyError, ValueError, TypeError, IndexError):
        return
    if kind not in "CP" or not lo <= t < hi:
        return
    k = side(e)
    minutes[int(t // 60 * 60)][2 if k not in ("buy", "sell") else 0 if (k == "buy") == (kind == "C") else 1] += n


class Day:
    """One market's futures day, from the stream's files. Each file is read once."""

    def __init__(self, root: Path, m: str, d: date):
        self.root, self.m, self.d = Path(root), m, d
        self.lo, self.hi = hours(d)
        self.minutes: dict = defaultdict(lambda: [0.0, 0.0, 0.0])
        self.seen: set = set()
        self.to, self.whole = 0.0, False

    def files(self) -> list:
        """What is new of the hours of this day, oldest first."""
        a, z = (datetime.fromtimestamp(t, marketcal.NY) for t in (self.lo, self.hi + AFTER_S))
        out, d = [], a.date()
        while d <= z.date():
            folder = self.root / "tradier_raw_stream" / FOLDER[self.m] / f"{d:%Y%m%d}"
            for f in folder.glob("*.gz") if folder.is_dir() else []:
                if f"{a:%Y%m%d%H%M%S}" <= f"{d:%Y%m%d}{f.name[:6]}" <= f"{z:%Y%m%d%H%M%S}" and (d, f.name) not in self.seen:
                    out.append((d, f.name, f))
            d += timedelta(days=1)
        return sorted(out)

    def read(self, rest: Callable[[], None] = lambda: None) -> None:
        for d, name, f in self.files():
            try:
                with gzip.open(f, "rt", encoding="utf-8") as z:
                    head = json.loads(z.readline())
                    if head.get("path") == PATH:             # the lists of contracts and the ETFs' trades lie beside them
                        got: dict = defaultdict(lambda: [0.0, 0.0, 0.0])
                        for line in z:
                            if line.strip():
                                add(got, line, self.lo, self.hi)
                        for t, v in got.items():
                            self.minutes[t] = [x + y for x, y in zip(self.minutes[t], v)]
                        self.to = max(self.to, datetime.fromisoformat(head["fetched_at"]).timestamp())
            except (OSError, ValueError, KeyError, EOFError) as e:
                log.warning("order flow: %s not read (%s)", name, type(e).__name__)
            self.seen.add((d, name))
            rest()

    def answer(self) -> dict:
        to = min(self.to - LAG_S, self.hi)
        return {"market": self.m, "day": self.d.isoformat(), "from": self.lo, "close": self.hi, "to": to if self.to else None,
                "minutes": [[t, *map(int, v)] for t, v in sorted(self.minutes.items()) if t + 60 <= to]}


class OrderFlow:
    name = "order_flow"

    def __init__(self, root: Path, clock: Callable[[], float] = time.time):
        self.root, self.clock = Path(root), clock
        self._lock, self._stop, self._wake = threading.Lock(), threading.Event(), threading.Event()
        self.days: dict = {}                       # {(market, day): Day being counted, or the finished answer}
        self.wanted: list = []

    def _file(self, m: str, d: date) -> Path:
        return self.root / "order_flow" / f"{d.isoformat()}-{m}.json"

    def on(self, d: date) -> list:
        """[[from, to]] the stream was connected on this day, epoch s."""
        try:
            spans = json.loads((self.root / "trade_stream.json").read_text(encoding="utf-8"))["days"][d.isoformat()]["on"]
            return [[round(datetime.fromisoformat(x).timestamp(), 1) for x in s] for s in spans]
        except (OSError, ValueError, KeyError, TypeError):
            return []

    def _over(self, d: date) -> bool:
        return self.clock() > hours(d)[1] + AFTER_S

    def kept(self, m: str, d: date) -> bool:
        """A finished day that was counted before is there at once: no page waits for it behind a day that is being counted."""
        k, f = (m, d), self._file(m, d)
        if k not in self.days and f.exists():
            try:
                self.days[k] = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                log.warning("order flow: %s not read (%s), counted again", f.name, type(e).__name__)
        return isinstance(self.days.get(k), dict)

    def count(self, m: str, d: date, rest: Callable[[], None] = lambda: None) -> None:
        """Reads what is new of a day; a finished one is kept for good."""
        k = (m, d)
        if self.kept(m, d):
            return
        f, over = self._file(m, d), self._over(d)
        day = self.days.setdefault(k, Day(self.root, m, d))
        day.read(rest)
        if self._stop.is_set():
            return                                 # half a day is never told as a whole one
        day.whole = True
        if over:
            done = {**day.answer(), "on": self.on(d)}
            if done["minutes"]:
                f.parent.mkdir(parents=True, exist_ok=True)
                atomic.write_text(f, json.dumps(done, separators=(",", ":")))
            self.days[k] = done

    def turn(self, rest: Callable[[], None] = lambda: None) -> None:
        """The loop's: the running day of both markets, then the past days a page asked for."""
        today = marketcal.shown_day(datetime.fromtimestamp(self.clock(), timezone.utc))
        with self._lock:
            want, self.wanted = self.wanted, []
        for k in [(m, today) for m in FOLDER] + [k for k in want if k[1] != today]:
            self.count(*k, rest)
        for old in sorted(list(self.days), key=lambda k: k[1])[:-KEPT * len(FOLDER)]:
            self.days.pop(old, None)

    def answer(self, m: str, d: Optional[date] = None) -> tuple[int, dict]:
        d = d or marketcal.shown_day(datetime.fromtimestamp(self.clock(), timezone.utc))
        self.kept(m, d)
        got = self.days.get((m, d))
        if isinstance(got, dict):
            return 200, {**got, "why": None if got["minutes"] else "the option trades of this day are not on this PC"}
        if got is None or not got.whole:
            with self._lock:
                if (m, d) not in self.wanted and len(self.wanted) < 2 * KEPT:
                    self.wanted.append((m, d))
            self._wake.set()
            return 200, {"market": m, "day": d.isoformat(), "minutes": [], "on": [], "to": None, "why": "being counted"}
        out = {**got.answer(), "on": self.on(d)}
        return 200, {**out, "why": None if out["minutes"] else "no option trades yet"}

    def page(self, q: dict) -> tuple[int, dict]:
        one = lambda k: (q.get(k) or [""])[0]
        m, d = one("market"), None
        try:
            d = date.fromisoformat(one("day")) if one("day") else None
        except ValueError:
            m = ""
        if m not in FOLDER or d and not marketcal.is_trading_day(d):
            return 400, {"error": "market has to be NQ or ES, day a trading day as YYYY-MM-DD"}
        return self.answer(m, d)

    def routes(self) -> dict:
        return {"/api/order-flow": self.page}

    def start(self) -> None:
        def loop() -> None:
            wait = 5.0                             # the start itself comes first
            while not self._stop.is_set():
                self._wake.wait(wait)
                self._wake.clear()
                if self._stop.is_set():
                    return
                try:
                    self.turn(lambda: self._stop.wait(REST_S))
                    wait = READ_S
                except Exception:                  # noqa: BLE001 - the loop must outlive any error
                    log.exception("order flow")
                    wait = 60.0
        threading.Thread(target=loop, daemon=True, name="order-flow").start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def build_static(self, data: Path, state: Path) -> dict:
        return {}                                  # Tradier's trades stay on this PC

    def sources(self) -> list:
        return []                                  # the stream has its own row on Data health
