"""A futures price that is seconds old, for this PC's pages (24 Dec 2026; the owner's complaint: the price is never live).

Free futures prices are about 10 minutes old. The levels' own price (the options' parity forward through the levels'
mapping, gexsys/pipeline.py `futures_equiv_of_ref`) is right but made every minute or two. Between two calculations this
moves it by what the ETF did since:

    price = the calculation's own futures price x ETF now / ETF at the calculation's time

  ETF       QQQ for NQ, SPY for ES: the middle of the bid and ask each of its trades met, from the one Tradier stream
            this PC already holds (gexpro/trade_stream.py). A trade reported late at an old price does not move it.
  measured  18, 21, 22 and 23 Dec 2026, before it was built, against the futures' own 1-minute bars; the size of the
            miss at 20, 40, 60 and 80 s after a calculation, median / 95%: NQ 2.9 / 10.6 points (2,554 moments; the
            calculation's price left standing 4.1 / 17.7), ES 0.5 / 2.0 (2,485; 0.7 / 3.3). Yahoo's candle missed NQ by
            15 to 29 points at the median. The miss did not grow with the calculation's age: 2.9 / 11.2 and 0.5 / 2.1 at 10
            minutes, which is why BASE_S can be long. Tradier's own NDX quote is not used: it was up to 200 NQ points off.
  when      only in the cash session, and only from fresh parts: a calculation at most BASE_S old, an ETF trade at most
            ETF_S old and one at most ETF_S before the calculation. Otherwise no price, and why.
  record    once a minute, at the minute, one row per market in live_price/{ET day}.jsonl. After the close each is set
            against the futures' bar that ended then (trackrecord-tradier/minutes/, saved by the Tradier record): the
            day's own miss, on Data health. Not in a roll week, when the bars can be another contract's.
An estimate, and it says so wherever it is shown. Local only, with Tradier on: Tradier's data never leaves this PC.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from gexsys import marketcal
from gexsys.providers import tradier

log = logging.getLogger("gexpro.live_price")

ETF = {"NQ": "QQQ", "ES": "SPY"}
FOLDER = "live_price"
BASE_S = 600                             # calculations come about 85 s apart (23 Dec 2026), at times 3 minutes or more
ETF_S = 10                               # QQQ and SPY trade many times a second
WIDE = 0.001                             # an ETF market wider than 0.1% is not a price
MIN_ROWS = 30                            # minutes needed before a day's miss is stated


def mid(e: dict) -> Optional[float]:
    """The middle of the bid and ask an ETF trade met; None when they are no market."""
    b, a = tradier._f(e.get("bid")), tradier._f(e.get("ask"))
    return (a + b) / 2 if b and a and 0 < b <= a and a - b <= WIDE * a else None


def at(recent: list, t: float) -> Optional[tuple]:
    """The newest (seconds, price) at or before t of a list in time order."""
    return next((x for x in reversed(recent) if x[0] <= t), None)


def price(result: Optional[dict], recent: list, now: datetime) -> dict:
    """{"price", "t" (when the ETF's trade came), "base", "base_t"} or {"price": None, "why"}. result: the market's latest
    calculation; recent: the ETF's [(epoch s, middle)], oldest first."""
    no = lambda why: {"price": None, "why": why}
    if marketcal.session_state(now) != "RTH":
        return no("the cash session is closed")
    s, base = (result or {}).get("summary") or {}, ((result or {}).get("mapped") or {}).get("futures_equiv_of_ref")
    if not base or not s.get("asof") or not (s.get("forward") or {}).get("options_live"):
        return no("no calculation from live option quotes")
    t0, t = datetime.fromisoformat(s["asof"]).timestamp(), now.timestamp()
    if t - t0 > BASE_S:
        return no(f"the last calculation is {round((t - t0) / 60)} minutes old")
    last, first = at(recent, t), at(recent, t0)
    if last is None or t - last[0] > ETF_S:
        return no("no ETF trade in the last seconds")
    if first is None or t0 - first[0] > ETF_S:
        return no("no ETF trade at the calculation's time")
    return {"price": round(base * last[1] / first[1], 2), "t": last[0], "base": base, "base_t": t0}


def misses(rows: list, bars: list, d: date) -> list:
    """The price's miss in points, signed, at each minute of session d that has both a row and the bar that ended then.
    bars: [[minute from the open, high, low, close]]."""
    close, o = {b[0]: b[3] for b in bars}, marketcal.rth_open_dt(d).timestamp()
    out = {}
    for r in rows:
        k = round((r["at"] - o) / 60) - 1
        if k in close and r.get("price"):
            out[k] = r["price"] - close[k]
    return [out[k] for k in sorted(out)]


def spread(xs: list) -> Optional[dict]:
    """{"n", "median", "p95"} of the size of the misses."""
    v = sorted(abs(x) for x in xs)
    return {"n": len(v), "median": v[len(v) // 2], "p95": v[min(len(v) - 1, int(0.95 * len(v)))]} if v else None


class LivePrice:
    name = "live_price"

    def __init__(self, base: Path, workers: Callable[[], dict], recent: Callable[[str], list],
                 clock: Callable[[], float] = time.time):
        """workers: the levels' workers by key; recent(symbol): the ETF's trades (TradeStream.recent_mids)."""
        self.base, self.workers, self.recent, self.clock = Path(base), workers, recent, clock
        self.started = False
        self.last: dict = {}                      # market: epoch s of its newest price
        self.why: dict = {}
        self._grade: tuple = (None, None)
        self._stop = threading.Event()

    def _now(self) -> datetime:
        return datetime.fromtimestamp(self.clock(), timezone.utc)

    def payload(self) -> dict:
        now, out = self._now(), {}
        for k, w in dict(self.workers()).items():
            m = w.cfg.market
            if k == f"{m}-TRADIER" and m in ETF:
                got = price(w.result, self.recent(ETF[m]), now)
                out[m] = dict(got, etf=ETF[m])
                self.why[m] = got.get("why")
                if got["price"]:
                    self.last[m] = got["t"]
        return {"at": now.timestamp(), "markets": out}

    # ------------------------------------------------------------------------------------------- the record
    def record(self, minute: datetime) -> int:
        """One row a market for this minute, into the session's file. Returns the rows written."""
        d = minute.astimezone(marketcal.NY).date()
        rows = [{"at": int(minute.timestamp()), "market": m, "price": g["price"], "t": g["t"], "base": g["base"], "base_t": g["base_t"]}
                for m, g in self.payload()["markets"].items() if g["price"]]
        if rows:
            p = self.base / FOLDER / f"{d.isoformat()}.jsonl"
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("a", encoding="utf-8", newline="\n") as f:
                f.write("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows))
        return len(rows)

    def rows(self, d: date, market: str) -> list:
        try:
            lines = (self.base / FOLDER / f"{d.isoformat()}.jsonl").read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        for x in lines:
            try:
                r = json.loads(x)
            except ValueError:
                continue                          # a line cut off when the PC stopped
            if r.get("market") == market:
                out.append(r)
        return out

    def grade(self, d: date) -> dict:
        """{market: spread} of session d, for the markets whose minute bars are saved."""
        out = {}
        for m in ETF:
            try:
                bars = json.loads((self.base / "trackrecord-tradier" / "minutes" / f"{d.isoformat()}_{m}.json").read_text(encoding="utf-8"))["bars"]
            except (OSError, ValueError, KeyError):
                continue
            s = spread(misses(self.rows(d, m), bars, d))
            if s and s["n"] >= MIN_ROWS:
                out[m] = s
        return out

    def newest_grade(self) -> tuple[Optional[date], dict]:
        """(session, its grade) of the newest graded session, read again when a new day's file or bars appear."""
        days = sorted((self.base / FOLDER).glob("????-??-??.jsonl"), reverse=True)[:8] if (self.base / FOLDER).is_dir() else []
        for f in days:
            d = date.fromisoformat(f.stem)
            if marketcal.roll_week(d):
                continue
            if self._grade[0] == d and len(self._grade[1]) == len(ETF):
                return self._grade
            g = self.grade(d)
            if g:
                self._grade = (d, g)
                return self._grade
        return None, {}

    # ------------------------------------------------------------------------------------------- app component
    def routes(self) -> dict:
        return {"/api/live-price": lambda q: (200, self.payload())}

    def start(self) -> None:
        if tradier.why_not_here() or not tradier.enabled():
            return
        self.started = True

        def loop():
            while True:
                t = self.clock()
                nxt = (int(t) // 60 + 1) * 60
                if self._stop.wait(nxt - t):
                    return
                try:
                    minute = datetime.fromtimestamp(nxt, timezone.utc)
                    if marketcal.session_state(minute - timedelta(seconds=1)) == "RTH" and self.clock() - nxt < 5:
                        self.record(minute)
                except Exception:                 # noqa: BLE001 - the loop must outlive any error
                    log.exception("live price record")
        threading.Thread(target=loop, daemon=True, name="live-price").start()

    def stop(self) -> None:
        self._stop.set()

    def build_static(self, data, state) -> dict:
        return {}

    def sources(self) -> list:
        return [self.row(self._now())] if self.started else []

    def row(self, now: datetime) -> dict:
        """The Data health row: whether each market has a price now, and how far the newest graded session missed."""
        rth = marketcal.session_state(now) == "RTH"
        got = self.payload()["markets"] if rth else {}
        missing = {m: g["why"] for m, g in got.items() if not g["price"]}
        opened = marketcal.rth_open_dt(now.astimezone(marketcal.NY).date())
        settled = rth and now - opened > timedelta(minutes=5)      # the first live calculation of the day takes a moment
        text = "; ".join(f"{m}: {w}" for m, w in sorted(missing.items()))
        d, g = self.newest_grade()
        detail = []
        if d:
            detail.append(f"{d:%b %d}, against the futures' own minute bars: " + ", ".join(
                f"{m} within {s['median']:.1f} points half the time and {s['p95']:.1f} in 95% (n = {s['n']} minutes)" for m, s in sorted(g.items(), reverse=True)))
        else:
            detail.append("no session measured yet")
        detail.append("an estimate: the levels' own price, moved by QQQ (NQ) or SPY (ES) since that calculation")
        last = max(self.last.values(), default=None)
        return {"name": "Live futures price (estimate)", "provider": "Tradier options and stream (your key, this PC only)",
                "pages": ["cockpit"], "last_ok": datetime.fromtimestamp(last, timezone.utc).isoformat() if last else None,
                "error": f"no live price now: {text}" if settled and missing else None, "fresh_h": 96,
                "note": None if last else "starts with the cash session", "detail": "; ".join(detail)}
