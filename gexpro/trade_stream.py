"""Every option trade near the money with the bid and ask it met, live from Tradier's stream (the owner, 22 Dec 2026).

INTRAQ assumes dealers own the calls and are short the puts. To measure that, each trade needs the quote of its moment.
The saved chains are up to 90 s old and could sign only about a third of the volume. The stream's `timesale` event
carries bid and ask itself, and most of the volume trades off the middle of its own quote, so its side is clear (both
checked on 21 and 22 Dec 2026). No level reads it: the
session's count per contract goes to the flow test and its card (gexpro/flow_study.py).

  source    POST /v1/markets/events/session, then wss://ws.tradier.com/v1/markets/events with the session's id (docs.tradier.com
            /docs/streaming, read 22 Dec 2026). Its shape (made-up numbers): {"type":"timesale","symbol":"SPXW260102C05000000",
            "exch":"C","bid":"1.0","ask":"1.1","last":"1.1","size":"2","date":"1767366000000","seq":1,"flag":"I",
            "cancel":false,"correction":false,"session":"normal"}; date is epoch ms. One stream per account at a time.
  when      from the futures' reopen the evening before a trading day, 6 PM ET (SPX and SPXW trade from 8:15 PM; SPY and QQQ go
            on after the close, and the live futures price needs them), to an hour after the cash close (marketcal). While this
            PC sleeps nothing is saved: the gap is recorded, never filled.
  which     PER_MARKET contracts of NDX + QQQ and of SPX + SPY: expiring within 7 days, strike within 5% of the price; the
            most traded so far today first (contracts x price level), then the soonest and nearest. Chosen again every
            PICK_S from the newest saved chains, so it costs no request; an expiration whose chain has not come in yet keeps its
            contracts. The 400 most traded hold nearly all of that range's volume (21 Dec 2026). Tradier publishes no limit and
            asks to take only what is needed.
  where     tradier_raw_stream/{NDX,SPX}/{ET date}/, one file a minute, each line as Tradier sent it (tradier_raw.RawStore);
            the list of contracts beside it whenever it changes. The nightly archive packs it as {NDX,SPX}_STREAM into
            the private repo (gexpro/tradier_archive.py). A crash loses at most FLUSH_S.
  shares    on the same connection, the trades of SPY and QQQ themselves: the last one of each second, with the moment it
            arrived here and, since 28 Dec 2026, the highest and lowest middle of the market its second's trades met
            ({"received": epoch ms, "high", "low", "event": the line as sent}), path /markets/events/shares. The last two
            hours of them are kept in memory too (recent_mids): the live futures price moves with them (gexpro/live_price.py).
            After a start they are read back from these files (heard). The minutes this PC saved nothing of, after a sleep or a longer time
            off, come from Tradier's 1-minute bars, one request for each ETF (past), saved here as /markets/timesales. 24 Dec 2026, 3:50 to 5:49 AM ET: a bar's close was within 0.03 of the
            last trade's middle at the median, 0.14 in 95% (QQQ, 103 minutes; SPY 0.03 and 0.08, 92). Their highs and lows make the
            live candles' wicks (WICK).
            Each of these trades is also handed on as it comes (told): gexpro/level_bubbles.py counts what traded at a level.
  quotes    outside the session, while a page shows the live price, the bid and ask of SPY and QQQ once a second by
            /v1/markets/quotes (look): there they trade every 4 to 7 seconds, and the stream's own quotes could only be had for
            all 800 contracts at once. Only with calls the levels leave free. Into recent_mids like a trade, and saved as they
            were seen ({"received": epoch ms, "event": {"type": "quote", ...}}), path /markets/events/quotes.
Local only, when Tradier is on; never on GitHub, so the private capture never opens a second stream. Read-only: no order
or account call. Nothing here deletes anything.
"""
from __future__ import annotations

import gzip
import json
import logging
import statistics
import threading
import time
import urllib.error
import urllib.request
from collections import Counter, deque
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, Optional

from gexsys import atomic, marketcal
from gexsys.providers import tradier, tradier_raw
from gexsys.providers.base import RateLimitError, remember_login, without_logins
from gexsys.providers.lse_stream import WebSocket

from . import live_price

log = logging.getLogger("gexpro.trade_stream")

FOLDER = "tradier_raw_stream"
SESSION_URL = tradier.BASE + "/markets/events/session"
STREAM_URL = "wss://ws.tradier.com/v1/markets/events"
PATH = "/markets/events"
MARKETS = ("NDX", "SPX")
OF = {"NDX": "NDX", "NDXP": "NDX", "QQQ": "NDX", "SPX": "SPX", "SPXW": "SPX", "SPY": "SPX"}      # root: market
RECENT_S = 7200                          # seconds of the ETFs' own prices kept in memory
PAST_S = 120                             # a hole in them longer than this is filled from Tradier's 1-minute bars
LATE_S = 15                              # an ETF trade that took longer to come is no price of now (normally under 3 s)
WICK = 10                                # a bar's high or low this many typical bars beyond its open and close is a trade reported late (past())
ODD, TIGHT = 3, 0.0002                    # an ETF market this many times as wide as usual, and over 0.02%, draws no wick (note())
LOOK_S = 0.9                             # outside the session their bid and ask are read at most this often (look())
LOOK_FREE, LOOK_LEFT = 20, 40            # never with a call the levels could need: this many must be free at once, and left of the key's 120 a minute
LOOK_WAIT_S = 5                          # an answer takes 0.1 s: one that hangs is given up
SHARES = {"SPY": "SPX", "QQQ": "NDX"}    # the ETFs' own trades: symbol: market
PER_MARKET = 400
BY_VOLUME = 300                          # of those, at most this many by volume; the rest nearest the money
NEAR_DAYS, NEAR = 7, 0.05
PICK_S = 300
FLUSH_S = 60
AFTER_CLOSE = timedelta(hours=1)         # index options trade to 15 minutes after the close, SPX to an hour after
LOOK_RTH, LOOK = timedelta(minutes=8), timedelta(minutes=75)     # how old a saved chain may be to choose from
QUIET_S, QUIET_NIGHT_S = 90, 900          # no message this long means the stream is dead: in the session, outside it
ASLEEP_S = 60                            # a read returns within 10 s: a gap this long means the PC slept, and the connection with it
GOOD_S = 60                              # a connection that lasted this long worked: the waits start over
WAITS = (2.0, 5.0, 15.0, 60.0)           # between tries to connect, and between looks that fail in a row
REFUSED_S = 900.0
KEEP_DAYS = 60                           # days of counts in the state file (the trades themselves are kept for good)
CUT = dtime(11, 0)                       # the flow test's cutoff (studies/positioning_v2.json)
LATE = timedelta(minutes=5)              # in the session without a stream this long: an error in Data health


class Refused(Exception):
    """Tradier refused the key for the stream."""


def root_of(symbol: str) -> str:
    """The OCC root: the letters before the date (NDXP261207C13000000 -> NDXP)."""
    i = 0
    while i < len(symbol) and symbol[i].isalpha():
        i += 1
    return symbol[:i]


def chain_of(symbol: str) -> tuple[str, str]:
    """The saved chain that lists a contract, as (symbol, expiration): NDXP261207C13000000 -> ("NDX", "2026-12-07")."""
    root = root_of(symbol)
    d = symbol[len(root):len(root) + 6]
    return {"NDXP": "NDX", "SPXW": "SPX"}.get(root, root), f"20{d[:2]}-{d[2:4]}-{d[4:]}"


def trade_day(now: datetime) -> Optional[date]:
    """The trading day whose option day holds now, or None: from the futures' reopen the evening before (6 PM ET; 8:15 PM, when
    SPX options begin, until 27 Dec 2026), since the live futures price needs the ETFs' evening trades."""
    et = now.astimezone(marketcal.NY)
    for d in (et.date(), et.date() + timedelta(days=1)):
        if marketcal.is_trading_day(d) and datetime.combine(d - timedelta(days=1), marketcal.GLOBEX_REOPEN, marketcal.NY) <= et \
                < marketcal.rth_close_dt(d) + AFTER_CLOSE:
            return d
    return None


def newest_chains(root: Path, under: str, now: datetime, d: date, look: Optional[timedelta] = None) -> tuple[dict, dict]:
    """({symbol: price}, {(symbol, expiration): rows}) from the newest saved answers of the levels' own passes, none older than `look`."""
    look = look or (LOOK_RTH if marketcal.session_state(now) == "RTH" else LOOK)
    et, since = now.astimezone(marketcal.NY), (now - look).astimezone(marketcal.NY)
    last = (d + timedelta(days=NEAR_DAYS)).isoformat()
    price: dict = {}
    chains: dict = {}
    for day in sorted({et.date(), since.date()}, reverse=True):
        folder = Path(root) / "tradier_raw" / under / f"{day:%Y%m%d}"
        lo = f"{since:%H%M%S}" if day == since.date() else "000000"
        for f in sorted((p for p in folder.glob("*.gz") if p.name[:6] >= lo), reverse=True) if folder.is_dir() else []:
            try:
                head, body = tradier_raw.read(f)
                p = head.get("params") or {}
                key = (p.get("symbol"), p.get("expiration"))
                chain = head.get("path") == "/markets/options/chains"
                if head.get("status") != 200 or chain and (key in chains or not d.isoformat() <= str(key[1]) <= last):
                    continue
                if not chain and head.get("path") != "/markets/quotes":
                    continue
                if body is None:
                    body = tradier_raw.read(folder / head["same_as"])[1]
                data = json.loads(body)
                if chain:
                    chains[key] = tradier._list((data.get("options") or {}).get("option"))
                else:
                    for q in tradier._list((data.get("quotes") or {}).get("quote")):
                        if tradier._f(q.get("last")):
                            price.setdefault(q["symbol"], tradier._f(q["last"]))
            except Exception:              # noqa: BLE001 - unreadable: the next older answer serves
                continue
    return price, chains


def choose(price: dict, chains: dict, n: int = PER_MARKET, by_volume: int = BY_VOLUME) -> list[str]:
    """At most n contracts of one market, best first (see the module notes)."""
    rows = []
    for (sym, exp), opts in chains.items():
        s = price.get(sym)
        for o in opts if s else ():
            k = tradier._f(o.get("strike"))
            if k and OF.get(root_of(str(o.get("symbol")))) and abs(k / s - 1) <= NEAR:
                rows.append(((tradier._f(o.get("volume")) or 0.0) * s, exp, abs(k / s - 1), o["symbol"]))
    out = [r[3] for r in sorted(rows, key=lambda r: (-r[0], r[1], r[2], r[3])) if r[0] > 0][:min(by_volume, n)]
    have = set(out)
    near = [r[3] for r in sorted(rows, key=lambda r: (r[1], r[2], r[3])) if r[3] not in have]
    return out + near[:n - len(out)]


def side(e: dict) -> str:
    """buy | sell (the trade against the middle of its own quote) | mid | no quote."""
    b, a, p = tradier._f(e.get("bid")), tradier._f(e.get("ask")), tradier._f(e.get("last"))
    if b is None or a is None or p is None or a <= 0 or a < b:
        return "no quote"
    mid = (a + b) / 2
    return "buy" if p > mid + 1e-9 else "sell" if p < mid - 1e-9 else "mid"


def counts_file(base: Path, d: date) -> Path:
    return Path(base) / "flow" / "stream" / f"{d.isoformat()}.json"


def load_counts(base: Path, d: date) -> dict:
    """{"day", "to": epoch s of the newest trade, "all" and "to11": {symbol: [bought, sold, no side]}} of a session."""
    try:
        got = json.loads(counts_file(base, d).read_text(encoding="utf-8"))
        if isinstance(got.get("all"), dict) and isinstance(got.get("to11"), dict):
            return got
    except (OSError, ValueError, AttributeError):
        pass
    return {"day": d.isoformat(), "to": None, "all": {}, "to11": {}}


class TradeStream:
    name = "trade_stream"

    def __init__(self, base: Path, key: Callable[[], Optional[str]] = tradier.read_key, connect: Callable = WebSocket,
                 opener: Callable = urllib.request.urlopen, clock: Callable[[], float] = time.time, limiter=None):
        self.base = Path(base)
        self.key, self.connect, self.opener, self.clock = key, connect, opener, clock
        self.limiter = limiter or tradier._SHARED
        self.raw = tradier_raw.RawStore(self.base / FOLDER)
        self.state_path = self.base / "trade_stream.json"
        self.state = self._load()
        self.buf: dict = {m: [] for m in MARKETS}
        self.shares: dict = {m: [] for m in MARKETS}  # finished seconds of the ETF's own trades, not yet on disk
        self.second: dict = {}                       # symbol: (second, its last trade so far)
        self.recent: dict = {s: deque(maxlen=RECENT_S) for s in SHARES}     # (when it came, middle of the market it met, its own time, high, low)
        self.newest: dict = {}                       # symbol: Tradier's time of the last of them, epoch s
        self.widths: dict = {s: deque(maxlen=31) for s in SHARES}           # how wide the last markets were, as a share of the price
        self.reading = False                         # heard() is at work: no look() meanwhile
        self.sound: dict = {}                        # symbol: (time, middle) of its last market that was not far wider than usual
        self.quotes: dict = {m: [] for m in MARKETS}  # the looks at the ETFs' bid and ask, not yet on disk
        self.asker = None                            # a TradierProvider for look(), made at start
        self.looks, self.missed, self.missing = 0, 0, 0      # looks since the start, those that failed, and those in a row now
        self.look_why = None                         # when and why the last of them failed
        self._asked, self._lock = threading.Event(), threading.Lock()      # a page shows the live price; recent and quotes have two writers
        self.provider = None                         # a TradierProvider for past(), made at start
        self.symbols: dict = {m: [] for m in MARKETS}
        self.connected: Optional[datetime] = None
        self.down_since: Optional[datetime] = None
        self.why: Optional[str] = None
        self.last_event: Optional[datetime] = None
        self.alive: Optional[datetime] = None        # when the open connection was last known to work
        self.unsaved = False                         # the last flush left lines it could not write
        self.lasted = 0.0                            # seconds the last connection worked
        self.started = False
        self.tap: Optional[Callable] = None          # gets every trade of SPY and QQQ (told()): the level bubbles
        self.cut: Optional[Callable] = None          # called when no more of them come for now: what trades until the next one is not known
        self.flow: dict = {}                         # the session's count per contract (count()), saved with each minute
        self._stop = threading.Event()

    def _load(self) -> dict:
        try:
            st = json.loads(self.state_path.read_text(encoding="utf-8"))
            return st if isinstance(st.get("days"), dict) else {"days": {}}
        except (OSError, ValueError, AttributeError):
            return {"days": {}}

    def _save(self) -> None:
        for d in sorted(self.state["days"])[:-KEEP_DAYS]:
            del self.state["days"][d]
        atomic.write_text(self.state_path, json.dumps(self.state, indent=1, sort_keys=True))

    def _now(self) -> datetime:
        return datetime.fromtimestamp(self.clock(), timezone.utc)

    def _day(self, d: date) -> dict:
        return self.state["days"].setdefault(d.isoformat(), {"trades": 0, "volume": {}, "on": [], "last": None})

    # ------------------------------------------------------------------------------------------- Tradier
    def _session(self) -> str:
        """A new stream session's id: good for 5 minutes, so asked for right before each connection. Never logged."""
        why = tradier.why_not_here()
        if why:
            raise Refused(why)
        token = self.key()
        if not token:
            raise Refused("no usable Tradier key on this PC")
        self.limiter.wait()
        req = urllib.request.Request(SESSION_URL, data=b"", headers={"Accept": "application/json"})
        req.add_unredirected_header("Authorization", f"Bearer {token}")      # for this address alone, not for one a redirect names
        try:
            with self.opener(req, timeout=20) as r:
                return remember_login("Tradier's stream session", json.loads(r.read())["stream"]["sessionid"])
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise Refused(f"HTTP {e.code}: Tradier refused the key for the stream") from None
            raise OSError(f"HTTP {e.code} when asking for a stream session") from None
        except (KeyError, TypeError, ValueError):
            raise OSError("Tradier's answer held no stream session") from None

    def heard(self, now: datetime) -> None:
        """After a start, the ETFs' prices of the last two hours as this PC saved them, through note() again. Tradier's bars leave trades out at
        night: from midnight to 1:08 AM ET on 28 Dec 2026 the stream had heard QQQ in all 68 minutes and SPY in 67, the bars had 63 and 46,
        many of one price, so after a restart the live candles were dashes with minutes missing between them (the owner saw it)."""
        lo, today = (now - timedelta(seconds=RECENT_S)).astimezone(marketcal.NY), now.astimezone(marketcal.NY).date()
        self.reading = True
        try:
            for s, m in SHARES.items():
                rows, folders = [], [self.raw.root / m / f"{d:%Y%m%d}" for d in {lo.date(), today}]
                for f in [] if self.recent[s] else (f for x in folders if x.is_dir() for f in x.glob("*.gz")):
                    if f"{f.parent.name}{f.name[:6]}" < f"{lo:%Y%m%d%H%M%S}":
                        continue
                    try:
                        with gzip.open(f, "rt", encoding="utf-8") as z:        # the first line says what it holds: an option file is not read on
                            if json.loads(z.readline()).get("path") in (PATH + "/shares", PATH + "/quotes"):
                                rows += [(r["received"], r["event"], [r[k] for k in ("high", "low") if k in r]) for r in map(json.loads, z)]
                    except Exception as e:                 # noqa: BLE001 - one unreadable minute: the others still count
                        log.warning("trade stream: %s not read back: %s", f.name, f"{type(e).__name__}: {e}"[:160])
                for came, e, ends in sorted(rows, key=lambda r: r[0]):
                    if e.get("symbol") == s:
                        self.note(s, e, self._at(s, e), datetime.fromtimestamp(came / 1000, timezone.utc), ends)
        finally:
            self.reading = False

    def _at(self, sym: str, e: dict) -> float:
        """An event's own time, epoch s, 0 without one. A quote's are whole seconds: one of the last trade's second is not older."""
        if e.get("type") != "quote":
            return (tradier._f(e.get("date")) or 0.0) / 1000
        at, last = max(tradier._f(e.get("bid_date")) or 0.0, tradier._f(e.get("ask_date")) or 0.0) / 1000, self.newest.get(sym, 0.0)
        return last if int(last) == int(at) else at

    def past(self, now: datetime) -> None:
        """The ETFs' minutes nobody heard, so the live price has its scale at once and not 13 minutes after a start. A bar's
        high and low draw the candle's wicks: against the futures' own on 21 to 24 Dec 2026 they were off by 0.7 NQ and 0.2 ES
        points at the median in the session (977 minutes each), 2.8 and 0.5 without wicks, as until then; outside it 1.6 and 0.4
        (941 and 857), 2.5 and 0.4 without. A trade reported late at an old price can be one: SPY's of 9:26 AM on 22 Dec was 27
        ES points away. So none goes further than WICK times the answer's median bar."""
        for s, m in SHARES.items():
            since = max(now.timestamp() - RECENT_S, self.newest.get(s, 0.0))
            if self.provider is None or now.timestamp() - since < PAST_S:
                continue
            try:
                self.provider._under = m
                got = self.provider._get("/markets/timesales", symbol=s, interval="1min", session_filter="all",
                                         start=datetime.fromtimestamp(since, marketcal.NY).strftime("%Y-%m-%d %H:%M"))
                rows = [[tradier._f(r.get(k)) for k in ("timestamp", "open", "high", "low", "close")]
                        for r in tradier._list((got.get("series") or {}).get("data"))]
                far = WICK * statistics.median([h - lo for _, _, h, lo, _ in rows if h and lo] or [0.0])
                for a, o, h, lo, c in rows:
                    end = min((a or 0.0) + 59.5, now.timestamp() - 1)                    # the bar still open too, with the price it has reached
                    if a and o and c and since <= a and a + 1 < end:
                        top, low = max(o, c), min(o, c)
                        self.recent[s] += [(a + 1.0, o, a + 1.0, o, o),
                                           (end, c, end, min(max(h or top, top), top + far), max(min(lo or low, low), low - far))]
                        self.newest[s] = end
            except Exception as e:                         # noqa: BLE001 - the live trades still come
                log.warning("trade stream: %s's past minutes: %s", s, f"{type(e).__name__}: {e}"[:160])

    def _pick(self, d: date, now: datetime) -> bool:
        """Choose the contracts again; True when they changed. What has no recent saved chain keeps its own, a whole market or one expiration:
        a pass takes a minute to come in. On 29 Dec 2026 at 9:30:56 AM ET the session's first one had NDX and not yet QQQ, and QQQ's trades
        were left out until 9:36."""
        changed = False
        for m in MARKETS:
            own = self.symbols[m]
            price, chains = newest_chains(self.base, m, now, d, None if own else LOOK)      # the first choice takes what there is
            chains = {k: v for k, v in chains.items() if v and price.get(k[0])}
            keep = [s for s in own if chain_of(s) not in chains and chain_of(s)[1] >= d.isoformat()]
            new = keep + choose(price, chains, PER_MARKET - len(keep))
            if new and set(new) != set(own):
                self.symbols[m], changed = new, True
        return changed

    def _subscribe(self, ws, sid: str, now: datetime) -> None:
        ws.send(json.dumps({"symbols": [*SHARES, *(s for m in MARKETS for s in self.symbols[m])], "sessionid": sid,
                            "filter": ["timesale"], "linebreak": True, "validOnly": False, "advancedDetails": True}))
        for m in MARKETS:
            if self.symbols[m]:
                self.raw.save(m, PATH + "/symbols", {"filter": "timesale"}, 200, {}, json.dumps(self.symbols[m]).encode(), now)

    # ------------------------------------------------------------------------------------------- saving
    def handle(self, text: str, d: date, now: datetime) -> None:
        """One message: each line is kept as it came, and counted."""
        day = self._day(d)
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                e = json.loads(line)
            except ValueError:
                e = None
            if not isinstance(e, dict):
                self.why = "Tradier sent a line that is not an event"
                continue
            if e.get("error"):
                raise OSError(f"Tradier: {str(e['error'])[:100]}")
            if e.get("symbol") in SHARES:
                self.share(e, line, day, now)
                continue                                   # never an option trade: not in the counts below
            m = OF.get(root_of(str(e.get("symbol") or "")))
            if e.get("type") != "timesale" or not m:
                continue                                   # a heartbeat
            self.buf[m].append(line)
            self.last_event = now
            if e.get("cancel") or e.get("correction"):
                continue                                   # kept, not counted
            v = day["volume"].setdefault(m, {})
            k = side(e)
            v[k] = v.get(k, 0) + (tradier._f(e.get("size")) or 0)
            day["trades"] += 1
            self.count(e, k, d)

    def share(self, e: dict, line: str, day: dict, now: datetime) -> None:
        """One trade of SPY or QQQ itself: the last of each second (by Tradier's time) is kept."""
        t = tradier._f(e.get("date"))
        if e.get("type") != "timesale" or e.get("cancel") or e.get("correction") or not t or not tradier._f(e.get("last")):
            return
        self.told(e, t / 1000)
        sym, sec = e["symbol"], int(t // 1000)
        ends = self.note(sym, e, t / 1000, now)
        old = self.second.get(sym)
        if old and sec < old[0]:
            return                                         # late: its second is already closed
        if old and sec > old[0]:
            self.shares[SHARES[sym]].append(old[1])
            n = day.setdefault("shares", {})
            n[sym] = n.get(sym, 0) + 1
        wick = f'"high":{ends[0]:.4f},"low":{ends[1]:.4f},' if ends else ""
        self.second[sym] = (sec, f'{{"received":{int(now.timestamp() * 1000)},{wick}"event":{line.strip()}}}')

    def told(self, e: dict, t: float) -> None:
        """Hands a trade of SPY or QQQ on to who listens (gexpro/level_bubbles.py), each one and not only a second's last. Nothing that is kept
        or saved here hangs on it, and a fault over there never stops the stream."""
        if self.tap:
            try:
                self.tap(e["symbol"], t, tradier._f(e.get("last")) or 0.0, tradier._f(e.get("size")) or 0.0, str(e.get("exch") or ""), str(e.get("flag") or ""))
            except Exception:                              # noqa: BLE001
                log.exception("trade stream: the listener failed, it hears no more until the next start")
                self.tap = None
                self.silent()

    def silent(self) -> None:
        """Says to who listens that the trades end here for now."""
        if self.cut:
            try:
                self.cut()
            except Exception:                              # noqa: BLE001
                log.exception("trade stream: the listener could not be told of a hole")

    def note(self, sym: str, e: dict, t: float, now: datetime, ends: Iterable[float] = ()) -> Optional[tuple]:
        """The middle of an ETF's market (e: its bid and ask) at t (Tradier's time), by a trade or by a look: the last of each second is
        kept, with the highest and the lowest of it, which this returns (None: not taken). A candle's wick is often made within a
        second: with the last alone NQ's highs were 0.5 points short at the median and its lows 0.8 (24 Dec 2026, 194 minutes).
        A market far wider than usual moves the price but draws no wick: its middle is where nobody trades (the evening of 27 Dec
        2026: one 31 cents wide, usually 7, drew a wick 7.7 NQ points too long). ends: its second's highest and lowest as saved (heard)."""
        m = live_price.mid(e)
        with self._lock:
            seen, came, newest = self.recent[sym], now.timestamp(), self.newest.get(sym, 0.0)
            if not m or t < newest or came - t > LATE_S:
                return None
            wide, usual = (tradier._f(e["ask"]) - tradier._f(e["bid"])) / m, self.widths[sym]
            odd = len(usual) > 9 and wide > max(TIGHT, ODD * statistics.median(usual))
            usual.append(wide)
            if not odd:
                self.sound[sym] = (t, m)
            at, x = self.sound.get(sym, (t, m))            # an odd one after another too; never a price from before a hole
            x = x if t - at <= PAST_S else m
            if seen and int(newest) == int(t):
                seen[-1] = (came, m, t, max(seen[-1][3], x, *ends), min(seen[-1][4], x, *ends))
            else:
                seen.append((came, m, t, max(x, *ends) if ends else x, min(x, *ends) if ends else x))
            self.newest[sym] = t
            return seen[-1][3:]

    def asked(self) -> None:
        """A page shows the live price now: time for a look()."""
        self._asked.set()

    def look(self, now: datetime) -> bool:
        """The ETFs' bid and ask. In the session they trade every second; outside it every 4 to 7 seconds, at times 25, while
        their bid and ask move nearly every second (27 Dec 2026, 11:45 PM ET). So there both are read once a second, only while
        a page shows the live price, and never with a call the levels could need. After a hole, a start's or a sleep's, past()
        comes first: it fills from the newest price on, and a look would hide the hole. True when Tradier was asked."""
        t = now.timestamp()
        whole = [s for s in SHARES if t - self.newest.get(s, 0.0) < PAST_S]
        if self.reading or marketcal.session_state(now) != "ETH" or not whole or all(r and t - r[-1][0] < LOOK_S / 2 for r in self.recent.values()):
            return False
        said = self.asker.ratelimit or {}                  # by Tradier's last answer, whoever used the others
        left, until = tradier._f(said.get("x-ratelimit-available")), tradier._f(said.get("x-ratelimit-expiry"))
        if self.limiter.free() <= LOOK_FREE or left is not None and left < LOOK_LEFT and t < (until or 0) / 1000:
            return False
        got, now = self.asker._get("/markets/quotes", symbols=",".join(SHARES)), self._now()
        for q in tradier._list((got.get("quotes") or {}).get("quote")):
            sym, e = q.get("symbol"), {"type": "quote"} | {k: q.get(k) for k in ("symbol", "bid", "ask", "bid_date", "ask_date")}
            at = self._at(sym, e)
            if sym in SHARES and at:
                if sym in whole:
                    self.note(sym, e, at, now)
                line = json.dumps({"received": int(now.timestamp() * 1000), "event": e}, separators=(",", ":"))
                with self._lock:
                    self.quotes[SHARES[sym]].append(line)
        self.looks += 1
        return True

    def look_turn(self) -> float:
        """One look, if it is time for one; the seconds until the next may go. One dropped call costs 2 seconds, not the minute it
        did in the first hour (27 Dec 2026, 11:20 PM CT), nor does a refusal of a key that was good a second ago (tradier.py,
        ACCEPTED_S); only a used-up quota waits the minute at once."""
        try:
            if self.look(self._now()):
                self.missing = 0
            return LOOK_S
        except Exception as e:                             # noqa: BLE001 - the trades still come
            self.missed, self.missing = self.missed + 1, self.missing + 1
            self.look_why = without_logins(f"{self._now().astimezone(marketcal.NY):%I:%M:%S %p} ET, {type(e).__name__}: {e}")[:160].lstrip("0")
            log.info("trade stream: the ETFs' bid and ask: %s", self.look_why)
            return WAITS[-1] if isinstance(e, RateLimitError) else WAITS[min(self.missing, len(WAITS)) - 1]

    def recent_mids(self, symbol: str) -> list:
        """[(epoch s, middle of the bid and ask, epoch s, high, low)] of an ETF's trades and look()s, one a second, oldest first, the
        newest RECENT_S of them. The first time is this PC's when the trade came, the clock the calculations are stamped with; the
        second is the trade's own, the clock of the futures' prices. The PC ran up to 3 s ahead in Dec 2026, so each is set against
        its like. high, low: the highest and lowest middle of that second, or of the whole minute at the close of one from past()."""
        return list(self.recent.get(symbol) or ())

    def count(self, e: dict, k: str, d: date) -> None:
        """Who bought, who sold, per contract, from the cash open: [bought, sold, no side], to 11:00 AM ET and to the close
        (studies/positioning_v2.json). Kept in flow/stream/<day>.json, so a restart goes on from the last saved minute."""
        if self.flow.get("day") != d.isoformat():
            self.flow = load_counts(self.base, d)
        t = (tradier._f(e.get("date")) or 0) / 1000
        if not marketcal.rth_open_dt(d).timestamp() <= t < marketcal.rth_close_dt(d).timestamp():
            return
        for part in ("all", "to11") if t < datetime.combine(d, CUT, marketcal.NY).timestamp() else ("all",):
            row = self.flow[part].setdefault(e["symbol"], [0, 0, 0])
            row[{"buy": 0, "sell": 1}.get(k, 2)] += tradier._f(e.get("size")) or 0
        self.flow["to"] = max(self.flow["to"] or 0, t)

    def flush(self, d: date, now: datetime) -> None:
        """The minute's lines to disk; lines that could not be written stay for the next try."""
        for m in MARKETS:
            lines = self.buf[m]
            if lines and self.raw.save(m, PATH, {"filter": "timesale", "lines": len(lines)}, 200, {},
                                       ("\n".join(lines) + "\n").encode("utf-8"), now) is not None:
                self.buf[m] = []
            rows = self.shares[m]
            if rows and self.raw.save(m, PATH + "/shares", {"lines": len(rows)}, 200, {},
                                      ("\n".join(rows) + "\n").encode("utf-8"), now) is not None:
                self.shares[m] = []
            with self._lock:
                rows, self.quotes[m] = self.quotes[m], []
            if rows and self.raw.save(m, PATH + "/quotes", {"lines": len(rows)}, 200, {}, ("\n".join(rows) + "\n").encode("utf-8"), now) is None:
                with self._lock:
                    self.quotes[m] = rows + self.quotes[m]
        self.unsaved = any(self.buf.values()) or any(self.shares.values()) or any(self.quotes.values())
        if self.flow.get("all"):
            atomic.write_text(counts_file(self.base, date.fromisoformat(self.flow["day"])), json.dumps(self.flow, separators=(",", ":")))
        day = self._day(d)
        if self.connected and day["on"]:
            day["on"][-1][1] = self.alive.isoformat()      # not `now`: the time asleep or cut off is a gap
        day["last"] = self.last_event.isoformat() if self.last_event else day["last"]
        self._save()

    # ------------------------------------------------------------------------------------------- the stream
    def stream(self, d: date) -> None:
        """One connection, until the option day ends, the app stops or it drops (then it raises)."""
        self.lasted, now = 0.0, self._now()
        self._pick(d, now)
        if not any(self.symbols.values()):
            raise OSError("no saved chain to choose the contracts from yet")
        self.heard(now)
        self.past(now)
        sid = self._session()
        ws = self.connect(STREAM_URL)
        try:
            self._subscribe(ws, sid, now)
            now = self._now()
            self.connected, self.down_since, self.why, self.alive = now, None, None, now
            self._day(d)["on"].append([now.isoformat(), now.isoformat()])
            heard = flushed = looked = now
            picked = now - timedelta(seconds=PICK_S - FLUSH_S)     # the second choice after a minute: a start may meet a pass still coming in
            while not self._stop.is_set():
                text = ws.recv()
                now = self._now()
                quiet = QUIET_S if marketcal.session_state(now) == "RTH" else QUIET_NIGHT_S
                if text is not None:
                    heard = now
                    self.handle(text, d, now)
                elif (now - looked).total_seconds() > ASLEEP_S:
                    raise OSError("this PC slept")
                elif (now - heard).total_seconds() > quiet:
                    self.alive = heard
                    raise OSError(f"no message for {quiet} s")
                looked = self.alive = now
                if (now - flushed).total_seconds() >= FLUSH_S:
                    self.flush(d, now)
                    flushed = now
                    if trade_day(now) != d:
                        return
                if (now - picked).total_seconds() >= PICK_S:
                    picked = now
                    if self._pick(d, now):
                        self._subscribe(ws, sid, now)
                    looked = self._now()                   # choosing took a moment: not a sleep
        finally:
            try:
                self.lasted = (self.alive - self.connected).total_seconds() if self.connected else 0.0
                self.flush(d, now)
            finally:
                self.connected = None
                self.down_since = self._now()
                self.silent()
                ws.close()

    def turn(self, fails: int) -> tuple[int, float]:
        """One pass of the loop: (failures in a row, seconds to wait)."""
        d = trade_day(self._now())
        if d is None:
            self.down_since = self.why = None
            self.symbols = {m: [] for m in MARKETS}
            return 0, 30.0
        self.down_since = self.down_since or self._now()
        try:
            self.stream(d)
            return 0, 1.0
        except Refused as e:
            self.why = str(e)[:160]
            return fails, REFUSED_S
        except Exception as e:                             # noqa: BLE001 - any drop connects again
            self.why = without_logins(f"{type(e).__name__}: {e}")[:160]
            log.warning("trade stream: %s", self.why)
            fails = 0 if self.lasted >= GOOD_S else fails
            return fails + 1, WAITS[min(fails, len(WAITS) - 1)]

    # ------------------------------------------------------------------------------------------- app component
    def routes(self) -> dict:
        return {}

    def start(self) -> None:
        if tradier.why_not_here() or not tradier.enabled():
            return
        self.started = True
        self.provider, self.asker = tradier.TradierProvider(raw=self.raw), tradier.TradierProvider()
        self.asker.retry_wait_s = ()                       # a look that fails is not tried again: the next one is as good
        self.asker.opener = lambda req, timeout: urllib.request.urlopen(req, timeout=LOOK_WAIT_S)

        def loop():
            fails, wait = 0, 5.0
            while not self._stop.wait(wait):
                try:
                    fails, wait = self.turn(fails)
                except Exception:          # noqa: BLE001 - the loop must outlive any error
                    log.exception("trade stream loop")
                    wait = 60.0
        self._thread = threading.Thread(target=loop, daemon=True, name="trade-stream")
        self._thread.start()

        def looks():
            while self._asked.wait() and not self._stop.is_set():
                self._asked.clear()
                began = time.monotonic()
                self._stop.wait(max(0.0, self.look_turn() - (time.monotonic() - began)))
        threading.Thread(target=looks, daemon=True, name="etf-quotes").start()

    def stop(self) -> None:
        self._stop.set()
        self._asked.set()

    def build_static(self, data, state) -> dict:
        return {}

    def sources(self) -> list:
        return [self.row(self._now())] if self.started else []

    def covered(self, d: date, now: datetime) -> Optional[tuple[int, int]]:
        """(minutes of d's cash session with the stream connected, minutes of it so far); None before the open."""
        a, b = marketcal.rth_open_dt(d), min(marketcal.rth_close_dt(d), now.astimezone(marketcal.NY))
        if b <= a:
            return None
        on = 0.0
        for s, e in (self.state["days"].get(d.isoformat()) or {}).get("on", []):
            s, e = datetime.fromisoformat(s), datetime.fromisoformat(e)
            on += max(0.0, (min(e, b) - max(s, a)).total_seconds())
        return round(on / 60), round((b - a).total_seconds() / 60)

    def row(self, now: datetime) -> dict:
        """The Data health row: connected or why not, the newest day's trades, how many show their side, minutes covered."""
        d = trade_day(now)
        rth = marketcal.session_state(now) == "RTH"
        error = note = None
        if self.unsaved:
            error = f"trades could not be saved: {self.raw.last_error}"
        elif d and not self.connected:
            what = f"not connected: {self.why or 'connecting'}"
            if rth and self.down_since and now - self.down_since > LATE:
                error = what
            else:
                note = what
        elif self.why:
            note = self.why
        detail = []
        if self.connected:
            detail.append(f"connected since {marketcal.clock(self.connected)} ET, {sum(map(len, self.symbols.values()))} contracts")
        days = sorted(k for k, x in dict(self.state["days"]).items() if x["trades"])      # copies: the stream's thread writes these
        if days:
            x = self.state["days"][days[-1]]
            tot: Counter = Counter()
            for v in dict(x["volume"]).values():
                tot.update(dict(v))
            clear = (tot["buy"] + tot["sell"]) / (sum(tot.values()) or 1)
            detail.append(f"{date.fromisoformat(days[-1]):%b %d}: {x['trades']:,} trades, side clear for {clear:.0%} of their volume")
            c = self.covered(date.fromisoformat(days[-1]), now)
            if c:
                detail.append(f"{c[0]} of {c[1]} session minutes connected")
        elif not self.connected:
            detail.append("no trade saved yet")
        if days and (n := self.state["days"][days[-1]].get("shares")):
            detail.append("and the last SPY and QQQ trade of each second, for the live futures price: "
                          + ", ".join(f"{k} {v:,}" for k, v in sorted(dict(n).items())))
        if self.looks or self.missed:
            detail.append(f"outside the session their bid and ask too, once a second while a page shows that price: {self.looks:,} times since the start"
                          + (f", {self.missed:,} more without an answer, the last at {self.look_why}" if self.missed else ""))
        detail.append("saved for later study; no level uses them")
        return {"name": "Tradier live option trades", "provider": "Tradier market stream (your key, this PC only)",
                "pages": [], "last_ok": self.state["days"][days[-1]]["last"] if days else None, "error": error, "fresh_h": 96,
                "note": note or (None if days or self.connected else "waiting for the first trades"), "detail": "; ".join(detail)}
