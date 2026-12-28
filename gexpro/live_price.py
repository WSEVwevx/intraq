"""A futures price that is seconds old, for this PC's pages (24 Dec 2026; the owner's complaint: the price is never live).

Free futures prices are about 10 minutes old, the ETF on the same index trades live on this PC:

    price = ETF now x the median of futures / ETF over the 10 newest futures minutes there are ("bars")

  and while there are none of the last 40 minutes, the levels' own price (the options' parity forward through the levels'
  mapping, gexsys/pipeline.py `futures_equiv_of_ref`), moved by what the ETF did since ("calculation"):

    price = the calculation's own futures price x ETF now / ETF at the calculation's time

  candles   the same estimate for every minute the free bars do not reach yet, for the Cockpit's chart.
  ETF       QQQ for NQ, SPY for ES: the middle of the bid and ask each of its trades met, from the one Tradier stream
            this PC already holds (gexpro/trade_stream.py). A trade reported late at an old price does not move it. Outside the
            session, where they trade every 4 to 7 seconds only, also the middle of the bid and ask as it stands, once a second
            while a page asks for the price (TradeStream.look; the owner, 27 Dec 2026: "by the second").
  measured  18, 21, 22 and 23 Dec 2026, before it was built, against the futures' own 1-minute bars; the size of the
            miss at 20, 40, 60 and 80 s after a calculation, median / 95%: NQ 2.9 / 10.6 points (2,554 moments; the
            calculation's price left standing 4.1 / 17.7), ES 0.5 / 2.0 (2,485; 0.7 / 3.3). Yahoo's candle missed NQ by
            15 to 29 points at the median. The miss did not grow with the calculation's age: 2.9 / 11.2 and 0.5 / 2.1 at 10
            minutes, which is why BASE_S can be long. Tradier's own NDX quote is not used: it was up to 200 NQ points off.
            The first way, on the same days with the bars 11 minutes old (4,570 moments): NQ 2.4 / 8.9 and ES 0.4 / 1.8,
            where the second had 2.8 / 9.8 and 0.5 / 1.9, and it leaned to neither side (-0.6 to +0.4 points a day; the
            second -5.0 to +2.5). So the first is shown and both are recorded.
  when      in the cash session, only from fresh parts: a calculation at most BASE_S old, an ETF trade at most
            ETF_S old and one at most ETF_S before the calculation. Otherwise no price, and why. Outside it, while the
            futures trade, the first way only, from an ETF trade at most ETF_OFF_S old (the owner, 27 Dec 2026: live
            candles at night too; until then only from 4 AM ET to the close). QQQ and SPY trade all night on weekdays,
            and from 8 PM ET on a Sunday: before that there is no price. Its miss there, by the ETF's minute bars of 20 to 23
            and 27 Dec 2026, against the futures' own 1-minute closes, median / 95%:
              4 to 5 PM ET   NQ 1.2 / 3.6 points (n = 177; the 10-minute-old price 7.8 / 59.2), ES 0.2 / 0.8 (177; 1.5 / 6.8)
              6 to 8 PM      NQ 2.0 / 6.2 (317; 15.0 / 44.0), ES 0.3 / 1.2 (314; 2.0 / 6.8)
              8 PM to 4 AM   NQ 2.0 / 8.8 (1,802; 15.5 / 48.8), ES 0.5 / 1.9 (1,710; 1.8 / 6.5)
            and by the trades themselves on 27 Dec, 9:15 to 10:46 PM: NQ 0.9 / 2.5 (91), ES 0.1 / 0.6 (90).
  record    once a minute, at the minute, one row per market in live_price/{ET day}.jsonl. After the close each is set
            against the futures' bar that ended then (trackrecord-tradier/minutes/, saved by the Tradier record): the
            day's own miss, on Data health. Not in a roll week, when the bars can be another contract's. And as each
            futures minute arrives, 10 minutes late, what this said at that minute is set against it (`judge`): today's
            miss so far, before the bell, in the session and in the evening apart, kept in memory.
An estimate, and it says so wherever it is shown. Local only, with Tradier on: Tradier's data never leaves this PC.
"""
from __future__ import annotations

import json
import logging
import statistics
import threading
import time
from bisect import bisect_right
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from gexsys import basis, marketcal
from gexsys.providers import tradier

log = logging.getLogger("gexpro.live_price")

ETF = {"NQ": "QQQ", "ES": "SPY"}
INDEX = {"NQ": "NDX", "ES": "SPX"}
FOLDER = "live_price"
BASE_S = 600                             # calculations come about 85 s apart (23 Dec 2026), at times 3 minutes or more
ETF_S = 10                               # QQQ and SPY trade many times a second
ETF_OFF_S = 120                          # outside the session every few seconds, up to 90 s apart at 2 AM ET (24 and 27 Dec 2026)
ETF_PRE_S = 60                           # there, how old its trade may be at a futures minute the scale is taken from
PAIRS, PAIRS_MIN, PAIRS_S = 10, 3, 2400  # the futures minutes a scale is taken from, the fewest, and their greatest age
WIDE = 0.001                             # an ETF market wider than 0.1% is not a price
MIN_ROWS = 30                            # minutes needed before a day's miss is stated


def mid(e: dict) -> Optional[float]:
    """The middle of the bid and ask an ETF trade met; None when they are no market."""
    b, a = tradier._f(e.get("bid")), tradier._f(e.get("ask"))
    return (a + b) / 2 if b and a and 0 < b <= a and a - b <= WIDE * a else None


def at(recent: list, t: float) -> Optional[tuple]:
    """The newest (seconds, price) at or before t of a list in time order."""
    return next((x for x in reversed(recent) if x[0] <= t), None)


def before_bell(now: datetime) -> bool:
    """On a session's own day, before its open, while the futures trade."""
    d = now.astimezone(marketcal.NY).date()
    return marketcal.is_trading_day(d) and now < marketcal.rth_open_dt(d) and marketcal.session_state(now) == "ETH"


def own(recent: list) -> list:
    """The ETF's [(epoch s, price)] by each trade's own time, the clock of the futures' prices (this PC's ran 2.7 s ahead on
    24 Dec 2026: before the bell NQ's median miss was 1.6 points on the PC's times and 0.9 on these)."""
    return [(x[2], x[1]) for x in recent]


def scale(points: list, recent: list, t: float, near: float = ETF_S) -> Optional[dict]:
    """{"k": the median futures / ETF of the newest pairs, "n", "to": the newest one's time}. points: the futures' [(epoch s,
    price)] (basis.futures_points); recent: the ETF's; near: how old its trade may be at a futures minute. None with
    fewer than PAIRS_MIN in the last PAIRS_S."""
    recent = own(recent)
    got, times = [], [x[0] for x in recent]
    for at_, p in reversed(points):
        if t - at_ > PAIRS_S or len(got) == PAIRS:
            break
        i = bisect_right(times, at_)
        if i and at_ - times[i - 1] <= near:
            got.append((at_, p / recent[i - 1][1]))
    return {"k": statistics.median(r for _, r in got), "n": len(got), "to": got[0][0]} if len(got) >= PAIRS_MIN else None


def candles(recent: list, k: float, since: float = 0.0) -> list:
    """[[minute, open, high, low, close]] of the ETF's prices x k: an estimate of the futures' own. The page draws those after
    its last real candle: only the minutes after the one `since` is in. None for a minute the futures do not trade in,
    though the ETF does (5 to 6 PM ET)."""
    out: list = []
    for _, p, t, high, low in recent:
        if t < (since // 60 + 1) * 60:
            continue
        m = int(t // 60) * 60
        if out and out[-1][0] == m:
            b = out[-1]
            b[2], b[3], b[4] = max(b[2], high), min(b[3], low), p
        else:
            out.append([m, p, high, low, p])
    trades = lambda m: marketcal.session_state(datetime.fromtimestamp(m, timezone.utc)) in ("RTH", "ETH")
    return [[m] + [round(v * k, 2) for v in (o, max(h, o, c), min(lo, o, c), c)] for m, o, h, lo, c in out if trades(m)]


def price(result: Optional[dict], recent: list, now: datetime, sc: Optional[dict] = None) -> dict:
    """{"price", "t" (when the ETF's trade came), "way"} or {"price": None, "why"}, with "k", "k_to" (way "bars", from sc:
    `scale`) and "base", "base_t", "calc" (the calculation's way, whenever it can be had). result: the market's latest
    calculation; recent: the ETF's [(epoch s, middle)], oldest first."""
    got, t, state = moved(result, recent, now), now.timestamp(), marketcal.session_state(now)
    last, off = at(recent, t), state != "RTH"
    if off and state != "ETH":
        return {"price": None, "why": "the futures are closed"}
    if not sc or t - sc["to"] > PAIRS_S or last is None or t - last[0] > (ETF_OFF_S if off else ETF_S):
        if off:
            return {"price": None, "why": "no ETF trade in the last 2 minutes" if last is None or t - last[0] > ETF_OFF_S else
                    "no scale yet: it needs a few futures prices, 10 minutes late, from after the app's start"}
        return dict(got, way="calculation", calc=got["price"]) if got["price"] else got
    return dict({k: got.get(k) for k in ("base", "base_t")}, calc=got["price"], price=round(sc["k"] * last[1], 2), t=last[0],
                way="bars", k=sc["k"], k_to=sc["to"])


def moved(result: Optional[dict], recent: list, now: datetime) -> dict:
    """The calculation's own price moved by the ETF: {"price", "t", "base", "base_t"} or {"price": None, "why"}."""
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
                 clock: Callable[[], float] = time.time, futures: Callable = basis.futures_points, asked: Callable = lambda: None):
        """workers: the levels' workers by key; recent(symbol): the ETF's trades (TradeStream.recent_mids); futures(index,
        now): the futures' delayed prices; asked(): called when a page asks for the price (TradeStream.asked)."""
        self.futures, self.asked = futures, asked
        self.scales: dict = {}                    # market: scale() of its newest futures minutes, read once a minute
        self.points: dict = {m: {} for m in ETF}  # market: {minute: (epoch s, price)} those were taken from
        self.said: dict = {m: [] for m in ETF}    # market: [(epoch s, its scale from then on)], to be judged
        self.judged: dict = {}                    # (day, market, "pre", "rth" or "night"): the misses so far
        self.base, self.workers, self.recent, self.clock = Path(base), workers, recent, clock
        self.started = False
        self.last: dict = {}                      # market: epoch s of its newest price
        self.why: dict = {}
        self._grade: tuple = (None, None)
        self._stop = threading.Event()

    def _now(self) -> datetime:
        return datetime.fromtimestamp(self.clock(), timezone.utc)

    def payload(self, q: Optional[dict] = None) -> dict:
        """q: the request's query; since: the minute of the page's last real candle, so that a page that asks every second is
        sent the few after it and not two hours of them."""
        now, out = self._now(), {}
        try:
            since = float(((q or {}).get("since") or [0])[0])
        except ValueError:
            since = 0.0
        for k, w in dict(self.workers()).items():
            m = w.cfg.market
            if k == f"{m}-TRADIER" and m in ETF:
                recent, sc = self.recent(ETF[m]), self.scales.get(m)
                got = price(w.result, recent, now, sc)
                out[m] = dict(got, etf=ETF[m], calc_at=((w.result or {}).get("summary") or {}).get("asof"))
                if got.get("way") == "bars":
                    out[m]["candles"] = candles(recent, sc["k"], since)
                self.why[m] = got.get("why")
                if got["price"]:
                    self.last[m] = got["t"]
        return {"at": now.timestamp(), "markets": out}

    def read_futures(self) -> None:
        """Each market's scale from the futures' newest minutes. What earlier answers named is kept: with the bars stopped an
        answer holds one last trade, and a few of them make a scale. A market that does not answer keeps the scale it
        has: price() stops using it when it is PAIRS_S old."""
        now = self._now()
        t, near = now.timestamp(), ETF_S if marketcal.session_state(now) == "RTH" else ETF_PRE_S
        for m, ix in INDEX.items():
            last = at(self.recent(ETF[m]), t)
            if last is None or t - last[0] > PAIRS_S:
                continue                          # the ETF does not trade now (a Sunday before 8 PM ET): nothing to scale
            try:
                new = {-int(-a // 60): (a, p) for a, p in self.futures(ix, now)}
                self.judge(m, sorted(x for k, x in new.items() if k not in self.points[m]), near)
                self.points[m] = {k: x for k, x in (self.points[m] | new).items() if t - x[0] <= PAIRS_S}
                self.scales[m] = scale(sorted(self.points[m].values()), self.recent(ETF[m]), t, near) or self.scales.get(m)
                if self.scales[m]:
                    self.said[m] = [x for x in self.said[m] if t - x[0] <= PAIRS_S] + [(t, self.scales[m]["k"])]
            except Exception as e:                # noqa: BLE001 - network, format: the other way stands in
                log.info("%s futures minutes not read (%s: %s)", m, type(e).__name__, e)

    def judge(self, m: str, new: list, near: float) -> None:
        """Set each newly arrived futures price against what the first way said at its time: the scale it had then x the ETF
        then. Nothing from before it had a scale, so a restart judges nothing."""
        for a, p in new:
            k, e = at(self.said[m], a), at(own(self.recent(ETF[m])), a)
            if k and e and a - e[0] <= near:
                w = datetime.fromtimestamp(a, timezone.utc)
                part = "rth" if marketcal.session_state(w) == "RTH" else "pre" if before_bell(w) else "night"
                self.judged.setdefault((w.astimezone(marketcal.NY).date(), m, part), []).append(k[1] * e[1] - p)

    # ------------------------------------------------------------------------------------------- the record
    def record(self, minute: datetime) -> int:
        """One row a market for this minute, into the session's file. Returns the rows written."""
        d = minute.astimezone(marketcal.NY).date()
        rows = [{"at": int(minute.timestamp()), "market": m} | {k: g.get(k) for k in ("price", "t", "way", "base", "base_t", "calc", "k", "k_to")}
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
    def page(self, q: Optional[dict] = None) -> tuple[int, dict]:
        self.asked()
        return 200, self.payload(q)

    def routes(self) -> dict:
        return {"/api/live-price": self.page}

    def start(self) -> None:
        if tradier.why_not_here() or not tradier.enabled():
            return
        self.started = True

        def loop():
            began = self.clock()
            while True:
                t = self.clock()
                nxt = (int(t) // 60 + 1) * 60
                soon = not any(self.scales.values()) and t - began < 60 and nxt - t > 12      # after a start: not a minute without one
                if self._stop.wait(10 if soon else nxt - t):
                    return
                try:
                    if soon:
                        self.read_futures()
                        continue
                    minute = datetime.fromtimestamp(nxt, timezone.utc)
                    if marketcal.session_state(minute - timedelta(seconds=1)) == "RTH" and self.clock() - nxt < 5:
                        self.record(minute)
                    if marketcal.session_state(minute) in ("RTH", "ETH"):
                        self.read_futures()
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
        for key in [k for k in self.judged if k[0] < now.astimezone(marketcal.NY).date()]:
            del self.judged[key]
        state = marketcal.session_state(now)
        rth, got = state == "RTH", self.payload()["markets"] if state in ("RTH", "ETH") else {}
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
        ways = {m: g.get("way") for m, g in got.items() if g["price"]}
        detail.append("an estimate: QQQ (NQ) or SPY (ES) now, on the scale of the futures' newest free minutes"
                      + "".join(f"; {m}: no such minutes now, the levels' own price moved by {ETF[m]}" for m in sorted(ways) if ways[m] == "calculation"))
        for (day, m, part), xs in sorted(self.judged.items()):
            s = spread(xs)
            if day == now.astimezone(marketcal.NY).date() and s["n"] >= MIN_ROWS:
                detail.append(f"{dict(pre='today before the bell', rth='today in the session', night='this evening')[part]}, against the {m} prices that came 10 minutes "
                              f"later: within {s['median']:.1f} points half the time and {s['p95']:.1f} in 95% (n = {s['n']})")
        if missing and not rth:
            detail.append(f"no live price now: {text}")
        last = max(self.last.values(), default=None)
        return {"name": "Live futures price (estimate)", "provider": "Tradier options and stream (your key, this PC only)",
                "pages": ["cockpit", "heatmap"], "last_ok": datetime.fromtimestamp(last, timezone.utc).isoformat() if last else None,
                "error": f"no live price now: {text}" if settled and missing else None, "fresh_h": 96,
                "note": None if last else "starts with the first QQQ and SPY trades", "detail": "; ".join(detail)}
