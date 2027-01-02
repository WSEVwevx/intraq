"""LSE's live stream: one background WebSocket, local only. The option chains' newest trade per contract, in the session; and NQ's
and ES's price at each trade whenever the futures trade (28 Dec 2026, the owner: "as accurate as possible to real live nq futures
chart").

wss://data-ws.londonstrategicedge.com (protocol of LSE's own client, github.com/londonstrategicedge/lse-data):
  server {"type": "welcome"} -> client {"action": "auth", "api_key": ...} -> server {"type": "authenticated", "tier",
  "max_subscriptions"} -> client {"action": "subscribe_options", "underlying": "SPXW"} per root -> server
  {"type": "tick", "symbol": "SPXW261201C07410000", "ts", "price", "volume", "underlying_price", "iv", "delta", ...}
  per trade; client {"action": "ping"} every PING_INTERVAL s. Refusals: {"type": "error", "code", "message"}.
Free plan (LSE's docs, read 2026-12-01): 16 subscriptions per account, one connection per key, 50 GiB a month of
streamed data. A chain sends no backlog: the first ticks are the contracts' next trades.

The futures: client {"action": "subscribe", "symbol": "NASDAQ100.F"} -> {"type": "tick", "symbol", "ts" (to the microsecond),
"price", "bid", "ask", "volume"} per trade, within half a second. It follows the CME contract, not to the tick: "price" is always the
bid, and the quote stands exact, a tick high or a tick low at random, another way every minute or two, with no lean over a day, so it
cannot be taken out. LSE's 1-minute candles of 15 Dec, 6 PM ET, to 24 Dec 2026 beside Yahoo's of NQH27 and ESH27: nearly all highs and
lows are within a few ticks for NQ and closer still for ES, the closes a little further off. It carries most of the volume in the
session, less than half of it outside. It changes contract on
the Monday evening before the expiry (all four rolls of 2026), three sessions after the levels do (marketcal.chart_contract): who
reads futures() converts it then (gexpro/live_price.py). Their trades are saved minute by minute in
%LOCALAPPDATA%/gexsys/lse/futures/<ET date>/ and read back after a start.

Rules (CLAUDE.md, "LSE data local only"; notes/prompts/v1-finish.md section 2):
  - never on GitHub's servers, in the hosted build or the archive writer (lse.why_not_here); the key from
    lse.read_key() only, never logged, never in an error;
  - the option chains stream only from 5 minutes before the open to 5 minutes after the close (marketcal), trading days only: they
    join and leave on the connection the futures keep from the evening's open to the next day's close;
  - a connection that says nothing for SILENT_S is dead (every ping is answered) and is made anew;
  - bytes received are counted per UTC month on disk (%LOCALAPPDATA%/gexsys/lse/stream-<yyyy-mm>.json); streaming
    stops at 80% of the 50 GiB allowance, with the reason in Data health;
  - refusals are named: QUOTA_EXCEEDED / INVALID_KEY / MISSING_KEY stop for the day, LIMIT_REACHED and
    TOO_MANY_CONNECTIONS wait 10 minutes; any other drop reconnects with backoff (5 s doubling to 5 minutes);
  - only the newest trade per contract of today is kept (no tick history); parsing runs in this thread and readers
    get a copy taken under a lock, so the web server never waits on the socket.
The WebSocket client is the standard library's (RFC 6455, text frames, no extensions): the app has no dependencies.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import json
import logging
import math
import os
import socket
import ssl
import struct
import threading
import time
import urllib.parse
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from .. import atomic, marketcal
from ..livevol import rows_of
from . import lse
from .base import LEAST_S, MOST, without_logins

log = logging.getLogger(__name__)
URL = "wss://data-ws.londonstrategicedge.com"
ROOTS = ("NDXP", "NDX", "QQQ", "SPXW", "SPX", "SPY")
FUTURES = {"NASDAQ100.F": "NQ", "SP500.F": "ES"}
KEEP_S = 7200                           # how far back `futures` gives the 1-minute candles
STAY = timedelta(seconds=30)            # it stays on after the close: by this PC's clock, 6 s ahead, it left before the last trades (30 Dec 2026)
AHEAD_S = 300                           # a trade stamped further ahead of this PC's clock than this is no trade
LEAD_S = 20                             # the most this PC's clock runs ahead
DAY_S = 50 * 3600                       # how long they stay in memory: a futures day with a holiday in it lasts 47 hours
SILENT_S = 60
READ_S = 10.0                           # a read comes back after this long without a message, pings or not: the reader has its own ping to send and its clock to look at
EARLY_S = 90                            # connected this long before the futures' evening open
PING_INTERVAL = 25
EARLY = timedelta(minutes=5)
ALLOWANCE = 50 * 2 ** 30
STOP_SHARE = 0.80
DOWN_AFTER = timedelta(minutes=5)       # no tick this long in the session: the stream counts as down
OUTSIDE = "outside the session (streams from 5 minutes before the open to 5 after the close)"
FATAL = ("QUOTA_EXCEEDED", "INVALID_KEY", "MISSING_KEY")
WAIT_LONG = ("LIMIT_REACHED", "TOO_MANY_CONNECTIONS")
_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def _add(bars: list, t: float, p: float, size=None) -> bool:
    """One trade into its minute's candle, by its own time: [minute, open, high, low, close, first, last, trades, contracts]. One a moment
    late does not become the close. True: it began a new candle."""
    k, n = int(t) // 60 * 60, size if isinstance(size, (int, float)) and size > 0 else 0
    b = next((x for x in reversed(bars[-2:]) if x[0] == k), None)
    if b is None:
        bars.append([k, p, p, p, p, t, t, 1, n])
        bars.sort(key=lambda x: x[0])
        return True
    b[2], b[3], b[7], b[8] = max(b[2], p), min(b[3], p), b[7] + 1, b[8] + n
    if t < b[5]:
        b[1], b[5] = p, t
    if t >= b[6]:
        b[4], b[6] = p, t
    return False


def _trades(t: float) -> bool:
    return marketcal.session_state(datetime.fromtimestamp(t, timezone.utc)) in ("RTH", "ETH")


def _cuts(got: list) -> set:
    """The minutes the stream did not stand all through, by the files (_files): where a connection ended or began, or a file is missing. By this
    PC's clock and by the trades' own time: the two were 6 s apart on 30 Dec 2026, and a minute without its last 4 s was called whole."""
    cut, before, tail = set(), None, []
    for x in got:
        if x is None:
            before, tail = None, []
            continue
        at, since, rec = x
        if before is None or since > before:             # a new connection, or a hole before this file
            cut |= {int(t) // 60 * 60 for t in (before, since, at - 60) if t}
            if before and _trades(before):               # it ended while they traded, and not with the day
                cut |= {int(t) // 60 * 60 for t in tail}
            cut |= {rec[m][0][0] // 60000 * 60 for m in FUTURES.values() if rec.get(m) and since - LEAD_S < rec[m][0][0] / 1000 < since}
        before, tail = at, [rec[m][-1][0] / 1000 for m in FUTURES.values() if rec.get(m)] or tail
    return cut | ({before // 60 * 60} if before else set()) | {int(t) // 60 * 60 for t in tail if _trades(before)}


class Closed(Exception):
    pass


class WebSocket:
    """A minimal client socket: connect, send text, receive text (None on a read timeout, or after READ_S with no more than pings).
    Pings are answered. A message has an end, as every other answer has (base.py): one that is not whole after LEAST_S or is larger
    than MOST closes the line."""
    begun: Optional[tuple] = None        # the message that is coming in: since when, and `received` then

    def __init__(self, url: str, timeout: float = READ_S, connect=socket.create_connection, agent: str = "gexsys"):
        u = urllib.parse.urlsplit(url)
        host, port = u.hostname, u.port or (443 if u.scheme == "wss" else 80)
        raw = connect((host, port), timeout)
        self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=host) if u.scheme == "wss" else raw
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {u.path or '/'} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nUser-Agent: {agent}\r\n\r\n").encode())
        self.buf, self.received, self.parts = bytearray(), 0, []
        while b"\r\n\r\n" not in self.buf:
            self._ends()
            if not self._fill() or len(self.buf) > 65536:
                raise Closed("no handshake answer")
        head, _, rest = bytes(self.buf).partition(b"\r\n\r\n")
        self.buf = bytearray(rest)
        lines = head.decode("latin-1").split("\r\n")
        if " 101 " not in lines[0] + " ":
            raise Closed(f"handshake refused: {lines[0][:80]}")
        want = base64.b64encode(hashlib.sha1((key + _GUID).encode()).digest()).decode()
        got = {k.strip().lower(): v.strip() for k, _, v in (ln.partition(":") for ln in lines[1:])}
        if got.get("sec-websocket-accept") != want:
            raise Closed("handshake answer does not match the key")
        self.begun = None

    def _ends(self) -> None:
        if not self.buf and not self.parts:
            self.begun = None
            return
        t, size = self.begun = self.begun or (time.monotonic(), self.received)
        if time.monotonic() - t > LEAST_S or self.received - size > MOST:
            raise Closed(f"a message was not whole after {LEAST_S} s or {MOST / 1e6:.0f} MB")

    def _fill(self) -> bool:
        try:
            b = self.sock.recv(65536)
        except socket.timeout:
            return False
        if not b:
            raise Closed("connection closed")
        self.received += len(b)
        self.buf += b
        return True

    def _frame(self) -> Optional[tuple[bool, int, bytes]]:
        b = self.buf
        if len(b) < 2:
            return None
        fin, op, masked, n, i = b[0] & 0x80, b[0] & 0x0F, b[1] & 0x80, b[1] & 0x7F, 2
        if n == 126:
            if len(b) < 4:
                return None
            n, i = struct.unpack(">H", b[2:4])[0], 4
        elif n == 127:
            if len(b) < 10:
                return None
            n, i = struct.unpack(">Q", b[2:10])[0], 10
        mask = None
        if masked:
            if len(b) < i + 4:
                return None
            mask, i = b[i:i + 4], i + 4
        if len(b) < i + n:
            return None
        data = bytes(b[i:i + n])
        if mask:
            data = bytes(c ^ mask[j % 4] for j, c in enumerate(data))
        del b[:i + n]
        return bool(fin), op, data

    def _send(self, op: int, data: bytes) -> None:
        n, mask = len(data), os.urandom(4)
        head = bytes([0x80 | op]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n)
                                     if n < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", n))
        self.sock.sendall(head + mask + bytes(c ^ mask[j % 4] for j, c in enumerate(data)))

    def send(self, text: str) -> None:
        self._send(0x1, text.encode())

    def recv(self) -> Optional[str]:
        end = time.monotonic() + READ_S
        while True:
            fr = self._frame()
            if fr is None:
                self._ends()
                if not self._fill():
                    return None
                continue
            fin, op, data = fr
            if op & 0x8 and len(data) > 125:
                raise Closed("a ping or a goodbye longer than the protocol lets it be")
            if op == 0x9:
                self._send(0xA, data)
                if time.monotonic() >= end:
                    return None
            elif op == 0x8:
                code = struct.unpack(">H", data[:2])[0] if len(data) >= 2 else 1005
                raise Closed(f"closed by the server ({code}{': ' + data[2:].decode('utf-8', 'replace') if data[2:] else ''})")
            elif op in (0x1, 0x2, 0x0):
                self.parts.append(data)
                if fin:
                    out, self.parts, self.begun = b"".join(self.parts), [], None
                    return out.decode("utf-8", "replace")

    def close(self) -> None:
        try:
            self._send(0x8, struct.pack(">H", 1000))
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


def _month_file(cache: Path, now: datetime) -> Path:
    return cache / f"stream-{now:%Y-%m}.json"


class LiveStream:
    """The background stream. latest() returns ({symbol: newest tick today}, state); health_row() for Data health."""

    def __init__(self, key: Callable[[], Optional[str]] = lse.read_key, cache: Optional[Path] = None,
                 connect: Callable[[], object] = lambda: WebSocket(URL), clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep):
        self._key, self._connect, self.clock, self._sleep = key, connect, clock, sleep
        self.cache = Path(cache) if cache else lse.default_cache_dir()
        self._lock = threading.Lock()
        self._starting = threading.Lock()
        self._ticks: dict = {}
        self._day = None
        self.connected_since: Optional[datetime] = None
        self.down_since: Optional[datetime] = None
        self.reason: Optional[str] = "starting: connects with the first refresh"
        self.stopped_for_day: Optional[object] = None
        self.tier = None
        self._recent: deque = deque()      # receive times of the last minute's ticks, oldest first
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._month_bytes, self._month = 0, None
        self._fresh: set = set()           # the contracts that traded since the last save
        self._in = self._chains = False            # this connection: authenticated; the option chains are joined
        self._heard = 0.0                          # when it last said anything
        self.futures_since: Optional[datetime] = None                # connected since, for the futures
        self.futures_why: Optional[str] = "not connected yet"
        self._bars: dict = {m: [] for m in FUTURES.values()}         # market: [[minute, open, high, low, close, first, last, trades, contracts]]
        self._cut: set = set()                                       # the minutes the stream did not stand all through
        self._late: dict = {}                                        # minute: the least a trade was old when it came in (late)
        self._lines: dict = {m: [] for m in FUTURES.values()}        # market: its trades not saved yet
        self._odd: dict = {}                                         # market: a price far from the last, not believed yet
        self._news, self._count = threading.Condition(), 0           # told at each trade of the futures (wait)

    # ------------------------------------------------------------------ readers (any thread)
    def now(self) -> datetime:
        return datetime.fromtimestamp(self.clock(), timezone.utc)

    def latest(self) -> tuple[dict, dict]:
        """(a copy of {symbol: tick}, the state): state["live"] is True when ticks are flowing (one within 5 minutes)."""
        now = self.now()
        with self._lock:
            ticks = dict(self._ticks) if self._day == now.astimezone(marketcal.NY).date() else {}
            newest = max((t["_rx"] for t in ticks.values()), default=None)
            per_min = sum(1 for r in self._recent if r >= now - timedelta(minutes=1))
            state = {"connected_since": self.connected_since, "newest": newest, "per_minute": per_min,
                     "contracts": len(ticks), "reason": self.reason, "down_since": self.down_since,
                     "month_gib": round(self._month_bytes / 2 ** 30, 3)}
        state["live"] = bool(newest and now - newest <= DOWN_AFTER and self.connected_since)
        if not state["live"] and not state["reason"]:
            state["reason"] = "no trade received for 5 minutes" if newest else "no trade received yet"
        return ticks, state

    def late(self) -> Optional[float]:
        """The least a trade of the last five minutes was old when it came in, s: how far this PC's clock runs ahead of the exchange's, to some
        hundredths, or how late the feed is. None without one."""
        with self._lock:
            return min(self._late.values(), default=None)

    def end(self) -> None:
        """The app ends: what was heard since the last minute's save is kept too."""
        self._stop.set()
        self.save_futures(self.now())

    def futures(self, market: str, newest: int = 0) -> dict:
        """NQ's or ES's price at each trade of the last KEEP_S, in LSE's contract: {"bars": [[minute, open, high, low, close, whole]], "last":
        (epoch s, price) or None, "trades": how many in the newest full minute, "since": connected since or None, "why": why not}.
        whole: the stream stood all through that minute; after it the contracts it heard in it. newest: only so many of the bars."""
        with self._lock:
            bars = self._bars[market]
            near = bars[-newest:] if newest else [b for b in bars[-(KEEP_S // 60 + 1):] if b[0] >= bars[-1][0] - KEEP_S]
            return {"bars": [[*b[:5], b[0] not in self._cut, b[8]] for b in near], "last": (bars[-1][6], bars[-1][4]) if bars else None,
                    "trades": bars[-2][7] if len(bars) > 1 else None, "since": self.futures_since, "why": self.futures_why}

    def minutes(self, market: str, since: float) -> list:
        """[[minute, open, high, low, close, whole, contracts]] of every minute in memory from `since` (epoch s) on."""
        with self._lock:
            return [[*b[:5], b[0] not in self._cut, b[8]] for b in self._bars[market] if b[0] >= since]

    def saved(self, market: str, lo: float, hi: float) -> list:
        """The same of the minutes from lo to hi, out of the files: for the days that are no longer in memory, or were not read back after a
        start (reseed_futures). The files of one hour take 0.1 s."""
        got, bars = self._files(datetime.fromtimestamp(lo, timezone.utc), datetime.fromtimestamp(hi + 180, timezone.utc)), []
        for x in got:
            for t, p, *more in (x[2].get(market) or []) if x else []:
                _add(bars, t / 1000, p, more[0] if more else None)
        cut = _cuts(got)
        return [[*b[:5], b[0] not in cut, b[8]] for b in bars if lo <= b[0] <= hi]

    @property
    def count(self) -> int:
        """The number of futures trades so far."""
        return self._count

    def wait(self, seen: int, timeout: float) -> int:
        """The number of futures trades so far, as soon as it is not `seen`, at the latest after `timeout` seconds."""
        with self._news:
            self._news.wait_for(lambda: self._count != seen, timeout)
            return self._count

    def health_row(self) -> dict:
        _, st = self.latest()
        now = self.now()
        w = self.window(now)
        open_now = bool(w and w[0] + EARLY + DOWN_AFTER <= now <= w[1] - EARLY)
        detail = (f"connected since {marketcal.clock(st['connected_since'])} ET, {st['per_minute']} trades "
                  f"in the last minute, {st['contracts']} contracts traded today, {st['month_gib']} GiB of 50 this month"
                  ) if st["live"] else None
        row = {"name": "Live option vol (LSE stream)", "provider": lse.CREDIT, "pages": ["Levels", "Live table", "Heatmap"],
               "last_ok": st["newest"].isoformat() if st["newest"] else None, "error": None, "note": None,
               "detail": detail}
        if st["live"]:
            row["fresh_h"] = 0.1
        elif open_now:
            row["error"] = st["reason"] + (f" (since {marketcal.clock(st['down_since'])} ET)"
                                           if st["down_since"] else "")
        else:
            # off by design outside the session: "Working", with when it last streamed (the newest saved minute)
            last = self.last_saved()
            row["last_ok"] = row["last_ok"] or (last.isoformat() if last else None)
            row["detail"] = ("streams in the session only (5 minutes before the open to 5 after the close)"
                             + (f"; last streamed {last.astimezone(marketcal.NY):%b} {last.astimezone(marketcal.NY).day} {marketcal.clock(last)} ET" if last else ""))
        return row

    def last_saved(self) -> Optional[datetime]:
        """When the newest saved minute was written (UTC), or None when none is on disk. It is in the newest day's folder:
        every saved minute of every day was looked at (3,612 files by 26 Dec 2026, 210 more a day), at each Data health answer."""
        try:
            for day in sorted((d for d in (self.cache / "stream").iterdir() if d.is_dir()), reverse=True):
                with os.scandir(day) as it:
                    t = max((e.stat().st_mtime for e in it if e.name.endswith(".json.gz")), default=None)
                if t:
                    return datetime.fromtimestamp(t, timezone.utc)
        except OSError:
            pass
        return None

    # ------------------------------------------------------------------ the thread
    def start(self) -> "LiveStream":
        # NQ's and ES's first passes call this at the same moment. Without the lock both opened a connection: LSE allows
        # one per key, so the refused one marked the working one as down all day (23 Dec 2026)
        with self._starting:
            if self._thread is None or not self._thread.is_alive():
                if lse.why_not_here():
                    self.reason = lse.why_not_here()
                    return self
                self._stop.clear()
                self.reseed(self.now())
                self._thread = threading.Thread(target=self.run, name="lse-stream", daemon=True)
                self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()

    def window(self, now: datetime) -> Optional[tuple[datetime, datetime]]:
        """Today's streaming window (open - 5 min, close + 5 min) in UTC, or None on a non-trading day."""
        d = now.astimezone(marketcal.NY).date()
        if not marketcal.is_trading_day(d):
            return None
        return marketcal.rth_open_dt(d) - EARLY, marketcal.rth_close_dt(d) + EARLY

    @staticmethod
    def until(now: datetime) -> Optional[datetime]:
        """Until when the futures trade on without a break; None while they are shut (each day from 5 to 6 PM ET)."""
        t = now.replace(second=0, microsecond=0) + timedelta(minutes=1)
        if marketcal.session_state(now) not in ("RTH", "ETH"):
            return None
        while marketcal.session_state(t) in ("RTH", "ETH"):
            t += timedelta(minutes=1)
        return t

    def _down(self, why: str) -> None:
        with self._lock:
            self.reason = without_logins(why)
            if self.connected_since or not self.down_since:
                self.down_since = self.now()
            self.connected_since = None

    def run(self) -> None:
        try:                                                 # up to 1.6 s late in a day, so here and not in start(): the pages open meanwhile
            self.reseed_futures(self.now())
        except Exception:                                    # noqa: BLE001 - without them the free candles have those minutes
            log.exception("the futures' saved minutes could not be read back")
        backoff = 5.0
        while not self._stop.is_set():
            try:
                backoff = self._turn(backoff)
            except Exception as e:                           # noqa: BLE001 - a bug here must not end the stream for good
                log.exception("stream loop failed; retrying in 60 s")
                try:
                    self._down(f"stream loop failed ({type(e).__name__}); retrying in 60 s")
                except Exception:                            # noqa: BLE001
                    pass
                self._sleep(60)

    def _turn(self, backoff: float) -> float:
        """One pass of the loop: connect when in the window, else wait. Returns the next reconnect backoff."""
        now, began = self.now(), self.clock()
        until = self.until(now + timedelta(seconds=EARLY_S)) or self.until(now)
        if self.stopped_for_day == now.astimezone(marketcal.NY).date():
            self._sleep(60)
            return backoff
        if until is None:
            self._down(OUTSIDE)
            self.futures_why = "the futures are closed"
            self._sleep(60)
            return backoff
        if self._over_quota(now):
            self.futures_why = self.reason
            self._sleep(300)
            return backoff
        try:
            wait = self.session(until)
            backoff = 5.0
        except Exception as e:                           # noqa: BLE001 - any drop reconnects; the key is never in e
            self._down(f"connection lost ({type(e).__name__}: {str(e)[:120]})")
            wait = 5.0 if self.clock() - began > 300 else backoff      # one that held is not one of a row of failures
            backoff = min(wait * 2, 300.0)
        finally:
            self._futures_off()
        if wait:
            self._sleep(wait)
        return backoff

    def _over_quota(self, now: datetime) -> bool:
        used = self._load_month(now)
        if used >= STOP_SHARE * ALLOWANCE:
            self._down(f"stopped at {used / 2 ** 30:.1f} GiB this month, 80% of LSE's free 50 GiB")
            return True
        return False

    def _load_month(self, now: datetime) -> int:
        m = f"{now:%Y-%m}"
        if self._month != m:
            try:
                self._month_bytes = int(json.loads(_month_file(self.cache, now).read_text(encoding="utf-8"))["bytes"])
            except (OSError, ValueError, KeyError, TypeError):
                self._month_bytes = 0
            self._month = m
        return self._month_bytes

    def _save_month(self, now: datetime) -> None:
        try:
            self.cache.mkdir(parents=True, exist_ok=True)
            # whole or not at all: a cut-off file read back as 0 bytes would undercount the 80% guard
            atomic.write_text(_month_file(self.cache, now), json.dumps({"bytes": self._month_bytes}))
        except OSError as e:
            log.warning("lse stream: byte count not saved (%s)", e)

    def session(self, until: datetime) -> float:
        """One connection until `until`, a stop or a refusal; the seconds to wait before the next one."""
        key = self._key()
        if not key:
            self._down("no LSE key on this computer")
            self.stopped_for_day = self.now().astimezone(marketcal.NY).date()
            return 0.0
        self._in = self._chains = False
        ws = self._connect()
        counted, last_save, last_ping, self._heard, edge = 0, self.clock(), self.clock(), self.clock(), 0.0
        try:
            ws.send(json.dumps({"action": "auth", "api_key": key}))
            while not self._stop.is_set():
                now = self.now()
                if now > until + STAY:
                    self._down("the session is over")
                    return 0.0
                if self.clock() - last_ping >= PING_INTERVAL:
                    ws.send(json.dumps({"action": "ping"}))
                    last_ping = self.clock()
                if self._in and self.clock() - edge >= 1:
                    self._join_or_leave(ws, now)
                    edge = self.clock()
                raw = ws.recv()
                got = getattr(ws, "received", 0)
                self._month_bytes, counted = self._load_month(now) + got - counted, got
                if self.clock() - last_save >= 60:
                    self._save_month(now)
                    self.save_minute(now)
                    self.save_futures(now)
                    last_save = self.clock()
                    if self._month_bytes >= STOP_SHARE * ALLOWANCE:
                        self._over_quota(now)
                        return 0.0
                if raw is None:
                    if self.clock() - self._heard >= SILENT_S:
                        raise Closed(f"nothing heard for {SILENT_S} s, not even the answer to a ping")
                    continue
                self._heard = self.clock()
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                wait = self.handle(msg, ws, now)
                if wait is not None:
                    return wait
            return 0.0
        finally:
            self._save_month(self.now())
            ws.close()

    def handle(self, msg: dict, ws, now: datetime) -> Optional[float]:
        """One message; None to go on, else the seconds to wait before reconnecting."""
        typ = msg.get("type")
        if typ == "tick" and msg.get("symbol") in FUTURES:
            self._trade(FUTURES[msg["symbol"]], msg)
        elif typ == "tick":
            self._tick(msg, now)
        elif typ == "authenticated":
            self.tier, self._in = msg.get("tier"), True
            self._join_or_leave(ws, now)
            for s in FUTURES:
                ws.send(json.dumps({"action": "subscribe", "symbol": s}))
            with self._lock:
                self._cut.add(int(now.timestamp()) // 60 * 60)
                self.futures_since, self.futures_why = now, None
        elif typ == "error":
            code, text = str(msg.get("code") or ""), str(msg.get("message") or "")[:160]
            if code in FATAL:
                self._down(f"LSE refused: {code} {text}".strip() + "; stopped until tomorrow")
                self.stopped_for_day = now.astimezone(marketcal.NY).date()
                return 60.0
            if code in WAIT_LONG:
                self._down(f"LSE refused: {code} {text}".strip() + "; trying again in 10 minutes")
                return 600.0
            if not self._in:
                self._down(f"LSE refused before authenticating: {code or 'error'} {text}".strip())
                return 300.0
            log.warning("lse stream: %s %s", code, text)
        return None

    def _join_or_leave(self, ws, now: datetime) -> None:
        """The option chains join when their window opens and leave when it closes."""
        w = self.window(now)
        inside = bool(w and w[0] <= now <= w[1])
        if inside != self._chains:
            for r in ROOTS:
                ws.send(json.dumps({"action": "subscribe_options" if inside else "unsubscribe_options", "underlying": r}))
            self._chains = inside
            if inside:
                with self._lock:
                    self.connected_since, self.reason, self.down_since = now, None, None
        if not inside:
            self._down(OUTSIDE)

    # ------------------------------------------------------------------ the futures
    def _trade(self, m: str, msg: dict) -> None:
        """One trade of NQ or ES. The first after a subscription is the last one before it: known already after a short break. A price
        more than 3% from the last is believed when the next one says so too."""
        try:
            t, p = datetime.fromisoformat(msg["ts"]).timestamp(), float(msg["price"])
        except (KeyError, TypeError, ValueError):
            return
        with self._lock:
            b = self._bars[m][-1] if self._bars[m] else None
            if not math.isfinite(p) or p <= 0 or t > self.now().timestamp() + AHEAD_S or b and t < b[6] - 5 or b and t == b[6] and p == b[4] and not self._lines[m]:
                return
            far = lambda q: q is not None and abs(p / q - 1) > 0.03
            if b and far(b[4]) and (self._odd.get(m) is None or far(self._odd[m])):
                self._odd[m] = p
                return
            self._odd.pop(m, None)
            if self.futures_since and t < self.futures_since.timestamp() and (b is None or b[0] != int(t) // 60 * 60 or t > b[6]):
                self._cut.add(int(t) // 60 * 60)             # one trade of a minute nobody heard, or the rest of one after a break
            late = now - t if (now := self.now().timestamp()) - t < 60 else None
            if late is not None:
                k = int(now) // 60
                self._late = {x: v for x, v in self._late.items() if x > k - 5} | {k: min(late, self._late.get(k, late))}
            self._lines[m].append([int(t * 1000), p, msg.get("volume"), msg.get("bid"), msg.get("ask")])
            self._bar(m, t, p, msg.get("volume"))
        with self._news:                                     # the lock is free again: who waits reads the candle at once
            self._count += 1
            self._news.notify_all()

    def _bar(self, m: str, t: float, p: float, size=None) -> None:
        """The trade into its minute's candle (under the lock); the days that are over leave the memory."""
        bars = self._bars[m]
        if _add(bars, t, p, size):
            while bars[0][0] < bars[-1][0] - DAY_S:
                bars.pop(0)
            self._cut = {x for x in self._cut if x >= bars[0][0]}

    def _futures_off(self) -> None:
        """The connection ended: what it brought is saved, and the minutes since it last said something are not whole."""
        now = self.now()
        if self.futures_since:
            self.save_futures(now)
        with self._lock:
            if self.futures_since:
                self._cut.update(range(int(self._heard) // 60 * 60, int(now.timestamp()) + 1, 60))
                if _trades(self._heard):                     # by the trades' own time too, which this PC's clock can be seconds ahead of
                    self._cut.update(b[-1][0] for b in self._bars.values() if b)
            self.futures_since, self.futures_why = None, self.reason

    def save_futures(self, now: datetime) -> None:
        """The futures' trades since the last save, gzipped, in %LOCALAPPDATA%/gexsys/lse/futures/<ET date>/: {"saved_at", "since":
        connected since, "NQ" and "ES": [[own time in ms, price, size, bid, ask]]}. Kept for good, local only, as the options' minutes."""
        with self._lock:
            lines, self._lines = self._lines, {m: [] for m in self._lines}
        if not any(lines.values()):
            return
        at = now.astimezone(marketcal.NY)
        folder = self.cache / "futures" / f"{at.date()}"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            to, n = folder / f"{at:%H%M%S}.json.gz", 0
            while to.exists():                           # a drop in the second of a save
                n += 1
                to = folder / f"{at:%H%M%S}_{n}.json.gz"
            atomic.write_gzip_text(to, json.dumps({
                "saved_at": now.isoformat(), "since": self.futures_since.isoformat() if self.futures_since else None, **lines}, separators=(",", ":")))
        except OSError as e:                             # they go with the next minute's
            log.warning("lse stream: the futures' minute not saved (%s)", e)
            with self._lock:
                self._lines = {m: (lines[m] + self._lines[m])[-200000:] for m in lines}

    def reseed_futures(self, now: datetime) -> int:
        """After a start, the futures' trades as this PC saved them, of the futures day on show (marketcal.shown_day) and of the last KEEP_S.
        Returns how many. A whole day is some 1,100 files, 1.5 s."""
        got, n = self._files(min(marketcal.globex_day(marketcal.shown_day(now))[0], now - timedelta(seconds=KEEP_S)), now), 0
        with self._lock:
            self._cut |= _cuts(got)
            for x in got:
                for m in self._bars if x else ():
                    for t, p, *more in x[2].get(m) or []:
                        self._bar(m, t / 1000, p, more[0] if more else None)
                        n += 1
        return n

    def _files(self, lo: datetime, hi: datetime) -> list:
        """[(saved at, connected since, what is in it)] of every file saved from lo to hi, in order; None for one that can't be read."""
        lo, hi, got = lo.astimezone(marketcal.NY), hi.astimezone(marketcal.NY), []
        for d in sorted(d for d in (self.cache / "futures").glob("????-??-??") if f"{lo:%Y-%m-%d}" <= d.name <= f"{hi:%Y-%m-%d}"):
            for f in sorted(d.glob("*.json.gz")):
                if f"{lo:%Y-%m-%d%H%M%S}" <= f"{d.name}{f.name[:6]}" <= f"{hi:%Y-%m-%d%H%M%S}":
                    try:
                        with gzip.open(f, "rt", encoding="utf-8") as fh:
                            rec = json.load(fh)
                        got.append((*(int(datetime.fromisoformat(rec[k]).timestamp()) for k in ("saved_at", "since")), rec))
                    except (OSError, ValueError, KeyError, TypeError, EOFError):
                        got.append(None)                 # its minutes are missing: neither end of the hole is whole
        return got

    def reseed(self, now: datetime) -> int:
        """Load today's saved minutes back into memory when the app starts mid-session. LSE resends no earlier trades
        (a chain has no backlog), so without this a restart at 11:00 would lose the morning's trades for the live smile.
        Each tick keeps the time it was saved as its receive time, so the stream does not look live before a real tick
        arrives. Returns the contracts loaded."""
        day = now.astimezone(marketcal.NY).date()
        loaded: dict = {}
        for f in sorted((self.cache / "stream" / f"{day}").glob("*.json.gz")):
            try:
                with gzip.open(f, "rt", encoding="utf-8") as fh:
                    rec = json.load(fh)
                at = datetime.fromisoformat(rec["saved_at"])
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if at > now:
                break
            for sym, t in (rec.get("ticks") or {}).items():
                loaded[sym] = dict(t, _rx=at)
        if not loaded:
            return 0
        with self._lock:
            if self._day != day:
                self._ticks, self._day = {}, day
            for sym, t in loaded.items():
                old = self._ticks.get(sym)
                if old is None or str(t.get("ts") or "") > str(old.get("ts") or ""):
                    self._ticks[sym] = t
        log.info("lse stream: %d contracts reloaded from today's saved minutes", len(loaded))
        return len(loaded)

    def save_minute(self, now: datetime) -> None:
        """The contracts that traded since the last save, gzipped, in %LOCALAPPDATA%/gexsys/lse/stream/<ET date>/:
        about 10-15 MB a session (a full copy each minute would be ~230 MB). replay() rebuilds any minute. Kept for
        good: the owner, 6 Dec 2026, "make sure this data never gets deleted" (it used to go after 10 days). Local
        only: the folder is never in git or on GitHub (LSE data)."""
        day = now.astimezone(marketcal.NY).date()
        with self._lock:
            changed = {s: {k: v for k, v in self._ticks[s].items() if k != "_rx"} for s in self._ticks if s in self._fresh}
            self._fresh = set()
        try:
            if changed:
                folder = self.cache / "stream" / f"{day}"
                folder.mkdir(parents=True, exist_ok=True)
                # whole or absent: minutes are deltas, so a cut-off file would lose its trades for the recount
                atomic.write_gzip_text(folder / f"{now.astimezone(marketcal.NY):%H%M%S}.json.gz",
                                       json.dumps({"saved_at": now.isoformat(), "ticks": changed}, separators=(",", ":")))
        except OSError as e:                             # they go with the next minute's
            log.warning("lse stream: minute not saved (%s)", e)
            with self._lock:
                self._fresh |= set(changed) & set(self._ticks)

    def _tick(self, msg: dict, now: datetime) -> None:
        sym = msg.get("symbol")
        if not sym:
            return
        day = now.astimezone(marketcal.NY).date()
        t = {k: msg.get(k) for k in ("ts", "price", "volume", "iv", "underlying_price")}
        t["_rx"] = now
        with self._lock:
            if self._day != day:
                self._ticks, self._day, self._fresh = {}, day, set()
            old = self._ticks.get(sym)
            if old is None or str(t["ts"] or "") >= str(old["ts"] or ""):
                self._ticks[sym] = t
                self._fresh.add(sym)
            self._recent.append(now)
            cut = now - timedelta(minutes=1)
            while self._recent[0] < cut:
                self._recent.popleft()


def replay(cache: Path, day, until: Optional[datetime] = None) -> dict:
    """{symbol: newest tick} as the stream held it at `until` (default: the end of the day), rebuilt from the saved
    minutes of `day` (a date in ET): the raw input of the recount and of a replay. Local only."""
    out: dict = {}
    folder = Path(cache) / "stream" / f"{day}"
    for f in sorted(folder.glob("*.json.gz")):
        try:
            with gzip.open(f, "rt", encoding="utf-8") as fh:
                rec = json.load(fh)
        except (OSError, ValueError):
            continue
        if until is not None and datetime.fromisoformat(rec["saved_at"]) > until:
            break
        out.update(rec.get("ticks") or {})
    return out


COVER_FROM, COVER_TO, COVER_GAP = timedelta(minutes=60), timedelta(minutes=2), timedelta(minutes=10)
_sessions: dict = {}                    # (cache, session) -> (its saved minutes, {symbol: newest tick} or None)
_SESSIONS_LOCK = threading.Lock()


def _covered(folder: Path, day) -> Optional[int]:
    """The number of saved minutes when they run through the session's last hour (the smile's window, gexsys/smile.py):
    one saved by an hour before the close, one within 2 minutes of it or later, none more than 10 minutes apart."""
    close = marketcal.rth_close_dt(day)
    at = []
    for f in sorted(folder.glob("*.json.gz")):
        try:
            at.append(datetime.combine(day, datetime.strptime(f.name[:6], "%H%M%S").time(), marketcal.NY))
        except ValueError:
            continue
    late = [t for t in at if t <= close - COVER_FROM][-1:] + [t for t in at if t > close - COVER_FROM]
    if not late or late[0] > close - COVER_FROM or late[-1] < close - COVER_TO:
        return None
    return len(at) if all(b - a <= COVER_GAP for a, b in zip(late, late[1:])) else None


def session_rows(cache: Path, day, root: str, min_dte: int = 1, max_dte: int = 46, strike_min: float = 0,
                 strike_max: float = float("inf")) -> Optional[list]:
    """`root`'s contracts of session `day` in the shape of LSE's end-of-day chain rows, each from its last trade in the
    minutes this PC saved: LSE computes that chain's IV from the same last trade (21 Dec 2026, six sessions with both:
    the same trade's two IVs mostly differ by a small fraction of a vol point). None unless the minutes cover the last
    hour. The filters are session_chain's. Local only."""
    folder = Path(cache) / "stream" / f"{day}"
    n = _covered(folder, day)
    if n is None:
        return None
    with _SESSIONS_LOCK:
        hit = _sessions.get((str(cache), day))
        if not hit or hit[0] != n:
            for k in list(_sessions)[:-3]:                  # today's and the session before it are all that is asked
                del _sessions[k]
            hit = _sessions[(str(cache), day)] = (n, replay(cache, day))
    out = []
    for exp, rows in rows_of(hit[1], (root,)).items():
        ed = exp.astimezone(marketcal.NY).date()
        if min_dte <= (ed - day).days <= max_dte:
            out += [dict(r, expiry=ed.isoformat()) for r in rows if r["iv"] and strike_min <= r["strike"] <= strike_max]
    return out or None


_SHARED: Optional[LiveStream] = None
_SHARED_LOCK = threading.Lock()


def shared() -> LiveStream:
    """The app's one stream (one connection per key). Not started here: the OCC provider starts it on its first
    snapshot (OccProvider._live), so building a provider, a component or a test never opens a connection."""
    global _SHARED
    with _SHARED_LOCK:
        if _SHARED is None:
            _SHARED = LiveStream()
        return _SHARED
