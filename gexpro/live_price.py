"""A futures price that is live, for this PC's pages (24 Dec 2026; the owner's complaint: the price is never live).

First a feed of the futures themselves ("feed", since 28 Dec 2026; the owner: "as accurate as possible to real live nq futures
chart"): London Strategic Edge streams NQ's and ES's price at each trade, within half a second, to this PC's free key, at every hour
the futures trade (gexsys/providers/lse_stream.py). It is not the exchange's own print: LSE's stands a tick high or low at random.

  contract  the levels, and so every price here, are in the contract TradingView shows (marketcal.chart_contract). LSE changes
            contract three sessions later. Each minute its closes of the last two hours are set beside the free minutes of the
            levels' contract (`fit`): equal (the median within SAME) and its prices are shown as they are, else times the
            median of theirs / its own. Only minutes since the last evening's open count: a contract changes only there. With
            none yet, they are shown as they are outside a roll week and not at all in one.
  measured  LSE's 1-minute candles of 15 Dec, 6 PM ET, to 24 Dec 2026 against the contract's own (Yahoo; NQ 8,788 minutes, ES
            8,789): 95% of the highs and lows within 0.75 NQ and 0.25 ES points, of the closes within 1.25 and 0.5; the estimate
            below had NQ's highs and lows within 2.6. In the roll days before, 9 Dec, 9 PM, to 14 Dec, converted: the closes
            of ES within 1.2 points in 95% (n = 4,029), those of NQ within 12 (3,588), most of it the new contract's own
            last trade being old: it still traded one lot in twenty.

Without them (no key, a break in the stream) an estimate stands in. Free futures prices are about 10 minutes old, the ETF on the
same index trades live on this PC:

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
            miss so far, before the bell, in the session and in the evening apart, kept in memory. While the feed is
            shown, a row holds the estimate too (est, est_t; est_k and est_to of the first way).
The estimate says so wherever it is shown. Local only, with Tradier on: Tradier's and LSE's data never leave this PC.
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
from gexsys.providers import lse as lse_, tradier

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
FEED_S, FEED_OFF_S = 10, 120             # how old the feed's last trade may be, in the session and outside it
LEAD_OF_S, LEAD_MAX = 3600, 20.0         # this PC's clock: its lead is the least an hour's answers of Tradier say, and never taken for more than this
SAME = 3e-4                              # LSE's series is the levels' contract (another quarter's was 0.9 to 1.1% away in Dec 2026)
MIN_ROWS = 30                            # minutes needed before a day's miss is stated
PACE_S, QUIET_S = 0.016, 1.0             # an open line: a message at most as often as a screen draws, and one a second when nothing trades
AGAIN_S = 1200                           # ... and how far back its candles go when they are sent again (the free ones end about 11 minutes ago)
LOOK_S = 0.25                            # ... and how often it looks when nothing trades: whether a price still counts depends on the clock too, and a page can have left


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


def part_of(t: float, m: str) -> tuple:
    """(the ET day of t, m, "pre" before the bell, "rth" in the session, else "night")."""
    w = datetime.fromtimestamp(t, timezone.utc)
    return w.astimezone(marketcal.NY).date(), m, "rth" if marketcal.session_state(w) == "RTH" else "pre" if before_bell(w) else "night"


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
    its last real candle: only the minutes after the one `since` is in. Up to two minutes without an ETF trade stand at the last
    price, as the price itself does (ETF_OFF_S); after more there is none. None either for a minute the futures do not trade
    in, though the ETF does (5 to 6 PM ET)."""
    first, out, had = int(since // 60 + 1) * 60, [], None      # had: the minute and price before
    for _, p, t, high, low in recent:
        m = int(t // 60) * 60
        was, had = had, (m, p)
        if m < first:
            continue
        if was and 60 < m - was[0] <= 60 + ETF_OFF_S:
            out += [[x, *[was[1]] * 4] for x in range(max(first, was[0] + 60), m, 60)]
        if out and out[-1][0] == m:
            b = out[-1]
            b[2], b[3], b[4] = max(b[2], high), min(b[3], low), p
        else:
            out.append([m, p, high, low, p])
    trades = lambda m: marketcal.session_state(datetime.fromtimestamp(m, timezone.utc)) in ("RTH", "ETH")
    return [[m] + [round(v * k, 2) for v in (o, max(h, o, c), min(lo, o, c), c)] for m, o, h, lo, c in out if trades(m)]


def opened(now: datetime) -> float:
    """When the futures day that holds `now` opened (6 PM ET the evening before), epoch s."""
    return marketcal.globex_day(marketcal.globex_date(now))[0].timestamp()


def fit(points: list, bars: list, now: datetime) -> Optional[dict]:
    """LSE's trades in the levels' contract: {"k": 1.0 where they are in it, else what they are multiplied by, "n", "to"}. points: that
    contract's free minutes, [(a minute's end, its close)]; bars: LSE's [[minute, open, high, low, close, whole]]. None: not known yet."""
    since, close = opened(now), {b[0] + 60: b[4] for b in bars}
    pairs = [(a, p / close[a]) for a, p in points if a in close]
    got = [x for x in pairs if x[0] > since]
    if len(got) >= PAIRS_MIN:
        k = statistics.median(r for _, r in got)
        return {"k": 1.0 if abs(k - 1) <= SAME else k, "n": len(got), "to": got[-1][0]}
    both = len(pairs) >= PAIRS_MIN and abs(statistics.median(r for _, r in pairs) - 1) <= SAME      # in a roll week too: both have changed
    return {"k": 1.0, "n": len(got), "to": None} if both or not marketcal.roll_week(marketcal.globex_date(now)) else None


def ahead(offsets: list) -> float:
    """How many seconds this PC's clock runs ahead, the least it can be. offsets: the Date of Tradier's answers minus this PC's clock once each had come
    whole (TradierProvider.clock_offset_s). A Date has whole seconds only, so up to one of them is its own; and a slow answer looks like a fast clock
    (30 s for one meant a dead feed counted as live for half a minute), so the smallest of several is the clock's."""
    return min(LEAD_MAX, max(0.0, min((-o - 1.0 for o in offsets if o is not None), default=0.0)))


def fed(feed: Optional[dict], f: Optional[dict], now: datetime, lead: float = 0.0) -> Optional[dict]:
    """The feed's last price, {"price", "t", "way": "feed", "k", "k_to"}; None without one of the last seconds. feed: LSE's
    futures(market); f: `fit`; lead: `ahead`, which makes every trade look that much older. On 29 Dec 2026 this PC's clock was 2.9 s
    ahead and gained 2.3 a day: at FEED_S no price of the session would have counted any more."""
    state, last = marketcal.session_state(now - timedelta(seconds=lead)), (feed or {}).get("last")
    if not f or not last or state not in ("RTH", "ETH") or last[0] < opened(now) or now.timestamp() - lead - last[0] > (FEED_S if state == "RTH" else FEED_OFF_S):
        return None
    return {"price": round(last[1] * f["k"], 2), "t": last[0], "way": "feed", "k": f["k"], "k_to": f["to"], "credit": lse_.CREDIT}


def joined(est: list, bars: list, k: float, since: float) -> list:
    """[[minute, open, high, low, close, live, contracts the feed heard]] after the minute `since` is in: the feed's of every minute the stream
    stood all through, live when it is in the levels' contract; of a minute it heard only in part, what it and the estimate saw; the
    estimate (est) of one it did not hear."""
    out = {c[0]: [*c, False] for c in est}
    for m, *p, whole, heard in ([*b[:6], b[6:]] for b in bars):
        if m >= int(since // 60 + 1) * 60:
            o, h, lo, c = (round(v * k, 2) for v in p)
            e = out.get(m)
            if whole or not e:
                out[m] = [m, o, h, lo, c, whole and k == 1, *heard]
            else:
                e[2], e[3] = max(e[2], h), min(e[3], lo)
                e[4] = c if m == bars[-1][0] else e[4]                  # the running minute ends at the price itself
    return [out[m] for m in sorted(out)]


def price(result: Optional[dict], recent: list, now: datetime, sc: Optional[dict] = None) -> dict:
    """{"price", "t" (when the ETF's trade came), "way"} or {"price": None, "why"}, with "k", "k_to" (way "bars", from sc:
    `scale`) and "base", "base_t", "calc", "etf_px0" (the calculation's way, whenever it can be had), "etf_px": the ETF's price it stands on. result: the
    market's latest calculation; recent: the ETF's [(epoch s, middle)], oldest first."""
    got, t, state = moved(result, recent, now), now.timestamp(), marketcal.session_state(now)
    last, off = at(recent, t), state != "RTH"
    if off and state != "ETH":
        return {"price": None, "why": "the futures are closed"}
    if not sc or t - sc["to"] > PAIRS_S or last is None or t - last[0] > (ETF_OFF_S if off else ETF_S):
        if off:
            return {"price": None, "why": "no ETF trade in the last 2 minutes" if last is None or t - last[0] > ETF_OFF_S else
                    "no scale yet: it needs a few futures prices, 10 minutes late, from after the app's start"}
        return dict(got, way="calculation", calc=got["price"]) if got["price"] else got
    return dict({k: got.get(k) for k in ("base", "base_t", "etf_px0")}, calc=got["price"], price=round(sc["k"] * last[1], 2), t=last[0], etf_px=last[1],
                way="bars", k=sc["k"], k_to=sc["to"])


def moved(result: Optional[dict], recent: list, now: datetime) -> dict:
    """The calculation's own price moved by the ETF: {"price", "t", "base", "base_t", "etf_px", "etf_px0"} (the last two: the ETF's price now and at the
    calculation, as used) or {"price": None, "why"}."""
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
    return {"price": round(base * last[1] / first[1], 2), "t": last[0], "base": base, "base_t": t0, "etf_px": last[1], "etf_px0": first[1]}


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
                 clock: Callable[[], float] = time.time, futures: Callable = basis.futures_points, asked: Callable = lambda: None, lse=None):
        """workers: the levels' workers by key; recent(symbol): the ETF's trades (TradeStream.recent_mids); futures(index,
        now): the futures' delayed prices; asked(): called when a page asks for the price and the ETF gives it
        (TradeStream.asked); lse: the futures' feed (lse_stream.LiveStream), or None without a key."""
        self.futures, self.asked, self.lse = futures, asked, lse
        self.fits: dict = {}                      # market: fit() of the feed, read once a minute
        self.scales: dict = {}                    # market: scale() of its newest futures minutes, read once a minute
        self.points: dict = {m: {} for m in ETF}  # market: {minute: (epoch s, price)} those were taken from
        self.contract: dict = {}                  # market: the contract these prices are in
        self.said: dict = {m: [] for m in ETF}    # market: [(epoch s, its scale from then on)], to be judged
        self.judged: dict = {}                    # (day, market, "pre", "rth" or "night", way): the misses so far
        self.base, self.workers, self.recent, self.clock = Path(base), workers, recent, clock
        self.started = False
        self.last: dict = {}                      # market: epoch s of its newest price
        self.why: dict = {}
        self.offsets: dict = {}                   # the clock offset of an answer of the last hour: when it was first seen (`_ahead`)
        self._grade: tuple = (None, None)
        self._stop = threading.Event()
        self._one, self._ears, self._speaks = threading.Lock(), [], False      # the open lines: (page, its `_talk`, set when it is over), and whether `_speak` runs

    def _now(self) -> datetime:
        return datetime.fromtimestamp(self.clock(), timezone.utc)

    def _markets(self) -> dict:
        """{market: its levels' worker}."""
        return {w.cfg.market: w for k, w in dict(self.workers()).items() if w.cfg.market in ETF and k == f"{w.cfg.market}-TRADIER"}

    def _ahead(self) -> float:
        t, new = self.clock(), {getattr(getattr(getattr(w, "provider", None), "primary", None), "clock_offset_s", None) for w in self._markets().values()}
        self.offsets = {o: t for o in new if o is not None} | {o: at for o, at in self.offsets.items() if 0 <= t - at < LEAD_OF_S}
        return ahead(list(self.offsets))

    def _lead(self) -> Optional[float]:
        """The same to some hundredths of a second, for the page's countdown: how old the feed's trades are at the least, but no more than the
        whole second `ahead` leaves open, for a feed that is late is no clock that is fast."""
        late, least = self.lse and getattr(self.lse, "late", lambda: None)(), self._ahead()
        return None if late is None else round(max(0.0, min(late, least + 1.0 if self.offsets else LEAD_MAX)), 3)

    def _fit(self, m: str, now: datetime) -> Optional[dict]:
        f = self.fits.get(m)
        return f if f and f["day"] == opened(now) else fit([], [], now)

    def payload(self, q: Optional[dict] = None) -> dict:
        """q: the request's query; since: the minute of the page's last real candle, so that a page that asks every second is
        sent the few after it and not two hours of them."""
        now, out = self._now(), {}
        try:
            since = float(((q or {}).get("since") or [0])[0])
        except ValueError:
            since = 0.0
        lead, day = self._ahead(), marketcal.globex_day(marketcal.shown_day(now))[0].timestamp()
        for m, w in self._markets().items():
            recent, sc, feed = self.recent(ETF[m]), self.scales.get(m), self.lse.futures(m) if self.lse else None
            got = price(w.result, recent, now, sc)
            cs = candles(recent, sc["k"], since) if got.get("way") == "bars" else []
            f = self._fit(m, now)
            real = fed(feed, f, now, lead)
            if real:
                est = {"est": got["price"], "est_t": got["t"], "est_k": got.get("k"), "est_to": got.get("k_to")} if got["price"] else {}
                got = {k: got.get(k) for k in ("base", "base_t", "calc", "etf_px", "etf_px0")} | est | real
            out[m] = dict(got, etf=ETF[m], calc_at=((w.result or {}).get("summary") or {}).get("asof"))
            mine = [b for b in feed["bars"] if b[0] >= day] if feed and f else []      # its candles stay when it has nothing newer to say, at the close too
            if mine or cs:
                out[m]["candles"] = joined(cs, mine, f["k"] if mine else 1.0, since)
            self.why[m] = got.get("why")
            if got["price"]:
                self.last[m] = got["t"]
        return {"at": now.timestamp(), "lead": self._lead(), "markets": out}

    def minutes(self, m: str, since: float) -> list:
        """The feed's own [[minute, open, high, low, close, whole, contracts]] from `since` (epoch s) on, the running one last, for who may not take an
        estimate (gexpro/level_watch.py). None at all while its prices are not in the levels' contract (`fit`)."""
        f = self.lse and self._fit(m, self._now())
        return self.lse.minutes(m, since) if f and f["k"] == 1 else []

    def saved(self, m: str, lo: float, hi: float) -> list:
        """The same of the minutes from lo to hi out of its files, of whatever contract it was in then: who takes them compares the closes
        (gexsys/heatmap.py BESIDE)."""
        return self.lse.saved(m, lo, hi) if self.lse else []

    # ------------------------------------------------------------------------------------------- the open line
    def ticks(self, now: datetime) -> tuple[dict, dict]:
        """({market: what the price does not say: the factor to the levels' contract, None without the feed or in a minute it did not
        hear from its start, and the time of the latest calculation}, {market: {"price", "t", "candles": the newest two} or None}).
        Only the feed's newest: `payload` works out the estimate and two hours of candles too."""
        marks, out, lead = {}, {}, self._ahead()
        for m, w in self._markets().items():
            feed = self.lse.futures(m, 2)
            real = fed(feed, self._fit(m, now), now, lead)
            live = real and feed["bars"][-1][5]
            marks[m] = (real["k"] if live else None, ((w.result or {}).get("summary") or {}).get("asof"))
            out[m] = {"price": real["price"], "t": real["t"], "candles": joined([], [b for b in feed["bars"] if b[5] and b[0] >= opened(now)], real["k"], 0.0)} if live else None
        return marks, out

    def line(self, page) -> None:
        """What a page on an open line (gexpro/live_line.py) is sent until it leaves:

          {"at", "from", "markets"}  the whole answer (`page`), its candles from the minute `from` on: first, whenever more than the
                                     price has changed (`ticks`), once a minute, and once a second while a price is an estimate
          {"at", "ticks"}            the markets that traded, as they trade
          {"at"}                     nothing traded for a second, and the price before still counts
        """
        talk, over = self._talk(), threading.Event()
        next(talk)
        page.send(talk.send(self._reading()))
        page.hurry()
        with self._one:
            self._ears.append((page, talk, over))
            if not self._speaks:
                self._speaks = True
                threading.Thread(target=self._speak, daemon=True, name="live-line").start()
        over.wait()

    def _reading(self) -> tuple:
        now = self._now()
        return now, *self.ticks(now)

    def _talk(self):
        """One page's part of it: given each reading, its next message, or None."""
        said, known, sent, whole, every, msg = 0.0, {}, {}, 0.0, 0.0, None
        clock = time.monotonic
        while True:
            now, marks, new = yield msg
            msg = None
            if marks != known or clock() - whole >= every:
                same = known and {m: k for m, (k, _) in marks.items()} == {m: k for m, (k, _) in known.items()}
                since = now.timestamp() - AGAIN_S if same else 0.0
                got = self.page({"since": [since]})[1]
                msg = dict(got, **{"from": int(since // 60 + 1) * 60})
                said = whole = clock()
                known, every = marks, 60.0 if all(new.values()) else 1.0 if any(x["price"] for x in got["markets"].values()) else 10.0
            else:
                fresh = {m: x for m, x in new.items() if x and x != sent.get(m)}
                if fresh or clock() - said >= QUIET_S:
                    msg = {"at": now.timestamp()} | ({"ticks": fresh} if fresh else {})
                    said = clock()
            sent = new

    def _speak(self) -> None:
        """One thread tells every open line, for as long as there is one. Until 28 Dec 2026 each line had its own: with eight windows open while the
        levels were calculated, the feed's thread waited for theirs, and trades came in seconds late."""
        look = 0.0
        while True:
            with self._one:
                for _, _, over in self._ears if self._stop.is_set() else ():
                    over.set()
                if self._stop.is_set() or not self._ears:
                    self._ears, self._speaks = [], False
                    return
                ears = list(self._ears)
            began, seen, got = time.monotonic(), self.lse.count, None      # the count first: a trade that comes in meanwhile is the next message's
            try:
                got = self._reading()
            except Exception:                         # every page asks once a second again, and opens another line
                log.exception("the open lines could not read the price")
            for ear in ears:
                page, talk, over = ear
                try:
                    msg = got and talk.send(got)
                    if msg:
                        page.send(msg)
                    left = not got or began >= look and page.gone()
                except OSError:                       # it left, or takes nothing any more: a page that lives opens another
                    left = True
                except Exception:
                    log.exception("an open line failed")
                    left = True
                if left:
                    with self._one:
                        self._ears.remove(ear)
                    over.set()
            look = began + LOOK_S if began >= look else look
            self._stop.wait(max(0.0, began + PACE_S - time.monotonic()))
            self.lse.wait(seen, LOOK_S)

    def read_futures(self) -> None:
        """Each market's scale from the futures' newest minutes. What earlier answers named is kept: with the bars stopped an
        answer holds one last trade, and a few of them make a scale. A market that does not answer keeps the scale it
        has: price() stops using it when it is PAIRS_S old."""
        now = self._now()
        t, near = now.timestamp(), ETF_S if marketcal.session_state(now) == "RTH" else ETF_PRE_S
        for m, ix in INDEX.items():
            last = at(self.recent(ETF[m]), t)
            etf = last is not None and t - last[0] <= PAIRS_S      # else it does not trade now (a Sunday before 8 PM ET): nothing to scale
            if not etf and not self.lse:
                continue
            code = marketcal.chart_contract(m, now)
            if self.contract.setdefault(m, code) != code:      # the levels changed contract at this evening's open: nothing of the old one counts
                self.contract[m], self.points[m], self.said[m] = code, {}, []
                self.scales.pop(m, None)
            try:
                points = self.futures(ix, now)
                new = {-int(-a // 60): (a, p) for a, p in points}
                fresh = sorted(x for k, x in new.items() if k not in self.points[m])
                if self.lse:
                    bars = self.lse.futures(m)["bars"]
                    f = fit(points, bars, now)
                    self.fits[m] = f and dict(f, day=opened(now))
                    self.judge_feed(m, fresh, bars, now)
                self.points[m] = {k: x for k, x in (self.points[m] | new).items() if t - x[0] <= (7200 if self.lse else PAIRS_S)}
                if not etf:
                    continue
                self.judge(m, fresh, near)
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
                self.judged.setdefault((*part_of(a, m), "bars"), []).append(k[1] * e[1] - p)

    def judge_feed(self, m: str, new: list, bars: list, now: datetime) -> None:
        """Set each newly arrived futures minute against LSE's close of the same minute, in the levels' contract."""
        f, close = self.fits.get(m), {b[0] + 60: b[4] for b in bars if b[5]}
        for a, p in new:
            if f and a in close and a > opened(now):
                self.judged.setdefault((*part_of(a, m), "feed"), []).append(close[a] * f["k"] - p)

    # ------------------------------------------------------------------------------------------- the record
    def record(self, minute: datetime) -> int:
        """One row a market for this minute, into the session's file. Returns the rows written."""
        d = minute.astimezone(marketcal.NY).date()
        rows = [{"at": int(minute.timestamp()), "market": m} | {k: g.get(k) for k in ("price", "t", "way", "base", "base_t", "calc", "k", "k_to", "etf_px", "etf_px0")} | {k: g[k] for k in ("est", "est_t", "est_k", "est_to") if k in g}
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
        got = self.payload(q)
        if any(x.get("way") != "feed" for x in got["markets"].values()):
            self.asked()                          # the ETF's bid and ask once a second: only while it gives the price
        return 200, got

    def routes(self) -> dict:
        return {"/api/live-price": self.page}

    def lines(self) -> dict:
        return {"/api/live": self.line} if self.lse else {}

    def start(self) -> None:
        if tradier.why_not_here() or not tradier.enabled():
            return
        self.started = True

        if self.lse:
            self.lse.start()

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
        if self.lse and hasattr(self.lse, "end"):
            self.lse.end()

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
        ways, note = {m: g.get("way") for m, g in got.items() if g["price"]}, None
        if self.lse:
            theirs = {m: self.lse.futures(m) for m in ETF}
            since, why = theirs["NQ"]["since"], theirs["NQ"]["why"]
            detail.append(f"NQ's and ES's price at each trade, connected since {marketcal.clock(since)} ET" + "".join(
                f"; {m}: {x['trades']} in the last minute" for m, x in theirs.items() if x["trades"]) if since else f"the futures' feed is not coming in now: {why}")
            detail += [f"{m}: the feed still has the contract before, converted by {g['k']:.5f}" for m, g in got.items() if g.get("way") == "feed" and g["k"] != 1]
            est = [m for m in ("NQ", "ES") if ways.get(m, "feed") != "feed"]
            if est:
                note = f"{' and '.join(est)} estimated from {' and '.join(ETF[m] for m in est)} for now"
        if not self.lse or note:
            detail.append("an estimate: QQQ (NQ) or SPY (ES) now, on the scale of the futures' newest free minutes"
                          + "".join(f"; {m}: no such minutes now, the levels' own price moved by {ETF[m]}" for m in sorted(ways) if ways[m] == "calculation"))
        for (day, m, part, way), xs in sorted(self.judged.items()):
            s = spread(xs)
            if day == now.astimezone(marketcal.NY).date() and s["n"] >= MIN_ROWS and (way == "feed") == bool(self.lse and not note):
                detail.append(f"{dict(pre='today before the bell', rth='today in the session', night='this evening')[part]}, against the {m} prices that came 10 minutes "
                              f"later: within {s['median']:.1f} points half the time and {s['p95']:.1f} in 95% (n = {s['n']})")
        if missing and not rth:
            detail.append(f"no live price now: {text}")
        last = max(self.last.values(), default=None)
        return {"name": "Live futures price" + ("" if self.lse else " (estimate)"),
                "provider": ("London Strategic Edge's futures stream; " if self.lse else "") + "Tradier options and stream (your key" + ("s" if self.lse else "") + ", this PC only)",
                "pages": ["cockpit", "heatmap"], "last_ok": datetime.fromtimestamp(last, timezone.utc).isoformat() if last else None,
                "error": f"no live price now: {text}" if settled and missing else None, "fresh_h": 96,
                "note": note if last else "starts with the first trades", "detail": "; ".join(detail)}
