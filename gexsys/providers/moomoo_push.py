"""moomoo's live line: the order books of QQQ and SPY come by themselves when they change, instead of being asked for (owner, 30 Dec 2026:
level 2 has to be steady). This PC only. Nothing of it is stored or logged.

  read      https://open.moomoo.com/api/quote/push on 30 Dec 2026: overview, auth, subscribe, heartbeat, data-format, error-codes, rate-limit.
  why       an order book may be asked for far less often than the 100 requests a minute of the documents: they name an "endpoint limit" without
            its number, and a look every second runs into it within the minute. For data that moves they recommend this line.
  sign-in   the login that asks (`Moomoo.token`), told to the line again every 5 minutes: moomoo hangs up after 10 without.
  a book    one message holds the whole book of one exchange, up to 60 prices a side. It names the exchange only by a code in its rows, and the
            documents do not say which code. So `check` holds the line against an answer that was asked for in the ordinary way: the same prices
            with the same shares at the same exchange time. That tells which book is whose, and whether the line can be believed at all. Until it
            fits, and whenever it no longer does, gexpro/order_book.py goes on asking.
  never     anything but order books is subscribed to. The address can place no order and shows no account.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from typing import Callable, Iterable, Optional

from .lse_stream import Closed, WebSocket
from .moomoo import NAME, VENUES, Refused, Wait, read_book

log = logging.getLogger("gexsys.moomoo_push")
URL = "wss://webapi-quote.moomoo.com/ws"
RENEW_S = 300.0                          # the token is told again this often
PING_S, SILENT_S = 25.0, 60.0            # a sign of life is asked for, and without any byte for so long the line is dead
ANSWER_S = 10.0                          # a sign-in or a subscription is answered within this
LIVE_S = 10.0                            # a book that has not come for so long is not used: it is asked for
KEEP = 40                                # messages kept of each book, to find the one of the same moment as an asked answer
NEAR_MS = 2000                           # and how far apart the two may be
SAME = 0.6                               # the share of an asked book's prices that must stand in the line's with the same shares
LONG_S = 120.0                           # a line that stood so long is opened again at once, else after a pause that doubles
PAUSE_S = 60.0                           # up to this


def label(msg: dict) -> str:
    """What a message calls its exchange: a field of that name, else the one code all its rows carry, "" without one."""
    d = msg.get("data") or {}
    if d.get("exchange") or msg.get("exchange"):
        return str(d.get("exchange") or msg["exchange"]).upper()
    codes = {str(r.get("mpid") or "").upper() for name in ("bid_list", "ask_list") for r in d.get(name) or []}
    return codes.pop() if len(codes) == 1 else "SEVERAL"


def as_asked(msg: dict, exchange: str) -> dict:
    """One message as a book of an asked answer (`moomoo.read_book` and the recount read both alike)."""
    d = msg["data"]
    return {"exchange": exchange, "exchange_data_time_ms": d.get("data_time_ms"), "server_send_to_client_time_ms": msg.get("timestamp"),
            "order_volume_precision": d.get("order_volume_precision") or 0, "bid_list": d.get("bid_list") or [], "ask_list": d.get("ask_list") or []}


def alike(asked: dict, told: dict) -> float:
    """The share of prices, over the stretch both books reach, that carry the same shares in both. Two books of `read_book`."""
    n = same = 0
    for side, far in (("bids", max), ("asks", min)):
        a, b = asked[side], told[side]
        if not a or not b:
            continue
        end = far(min(a), min(b)) if side == "bids" else far(max(a), max(b))
        reach = {p for p in (*a, *b) if (p >= end if side == "bids" else p <= end)}
        n += len(reach)
        same += sum(a.get(p) == b.get(p) for p in reach)
    return same / n if n else 0.0


class Line:
    """One connection for all symbols. `answer(symbol)` gives its newest books in the shape of an asked answer, or None while they cannot be used."""

    def __init__(self, token: Callable[..., str], symbols: Iterable[str], wanted: Callable[[], bool] = lambda: True,
                 clock: Callable[[], float] = time.time, connect: Callable = lambda url: WebSocket(url, agent=NAME)):
        self.token, self.symbols, self.wanted, self.clock, self.connect = token, tuple(symbols), wanted, clock, connect
        self._lock, self._stop = threading.Lock(), threading.Event()
        self.why: Optional[str] = "not opened yet"
        self.since: Optional[float] = None         # when the books were subscribed to; None: the line is not open
        self._new_token = False                    # the next sign-in needs one
        self._empty()

    def _empty(self) -> None:
        with self._lock:
            self._books: dict = {s: {} for s in self.symbols}      # {symbol: {label: the last messages, each (received, message)}}
            self._whose: dict = {s: {} for s in self.symbols}      # {symbol: {exchange as an asked answer names it: label}}, from `check`
            self.checked: dict = {}                                # {symbol: (when, the smaller share that fitted)}
            self.kinds: dict = {}                                  # {what came: how often}, for Data health when nothing usable does

    # ---------------------------------------------------------------- what comes
    def hear(self, msg: dict) -> None:
        kind, s = str(msg.get("type") or "?"), str(msg.get("symbol") or "").rpartition(".")[2]
        d = msg.get("data")
        with self._lock:
            deep = kind == "ORDER_BOOK" and s in self._books and isinstance(d, dict) and len(d.get("bid_list") or []) > 1 and len(d.get("ask_list") or []) > 1
            name = label(msg) if deep else ""
            k = f"{s} {name or 'no name'}" if deep else kind if kind != "ORDER_BOOK" else f"{s} best price only"
            self.kinds[k] = self.kinds.get(k, 0) + 1
            if deep:
                self._books[s].setdefault(name, deque(maxlen=KEEP)).append((self.clock(), msg))

    def check(self, symbol: str, data) -> bool:
        """Holds the line against `data`, an answer asked for just now: whose book is whose, and do they fit? Without a book of the same moment
        nothing is decided and what was known stays."""
        try:
            asked = [b for b in ((data or [{}])[0] or {}).get("books") or [] if len(b.get("bid_list") or []) > 1 and len(b.get("ask_list") or []) > 1]
            with self._lock:
                came = {name: list(q) for name, q in self._books.get(symbol, {}).items()}
            fit: dict = {}
            for b in asked:
                t, mine = b.get("exchange_data_time_ms") or b.get("server_send_to_client_time_ms"), read_book([{"books": [b]}])
                for name, q in came.items():
                    near = [m for _, m in q if t and abs((m["data"].get("data_time_ms") or m.get("timestamp") or 0) - t) <= NEAR_MS]
                    for m in near:
                        share = alike(next(iter(mine.values())), next(iter(read_book([{"books": [as_asked(m, "x")]}]).values())))
                        fit[str(b.get("exchange")), name] = max(share, fit.get((str(b.get("exchange")), name), 0.0))
        except (AttributeError, IndexError, KeyError, StopIteration, TypeError, ValueError) as e:
            log.warning("order books of the line not comparable: %s", type(e).__name__)
            return False
        if not asked or len({x for x, _ in fit}) < len(asked):
            return symbol in self.checked
        whose = {x: max((n for y, n in fit if y == x), key=lambda n: fit[x, n]) for x, _ in fit}
        least = min(fit[x, n] for x, n in whose.items())
        good = least >= SAME and len(set(whose.values())) == len(whose)
        with self._lock:
            if good:
                self._whose[symbol], self.checked[symbol] = whose, (self.clock(), least)
            else:
                self._whose[symbol] = {}
                self.checked.pop(symbol, None)
        return good

    def answer(self, symbol: str) -> Optional[list]:
        """The newest book of every exchange as one asked answer; None while the line is closed, not checked, or one of them has not come lately."""
        now = self.clock()
        with self._lock:
            whose, came = self._whose.get(symbol) or {}, self._books.get(symbol) or {}
            if self.since is None or not whose or any(not came.get(n) or now - came[n][-1][0] > LIVE_S for n in whose.values()):
                return None
            newest = {x: came[n][-1][1] for x, n in whose.items()}
        sent = max((m.get("timestamp") or 0 for m in newest.values()), default=0)     # the line is in order: what came last says all of it still stands
        return [{"code": f"US.{symbol}", "books": [dict(as_asked(m, x), **({"server_send_to_client_time_ms": sent} if sent else {})) for x, m in newest.items()]}]

    def state(self) -> dict:
        """For Data health and the settings: no price, no size."""
        with self._lock:
            return {"open": self.since is not None, "why": self.why, "kinds": dict(self.kinds), "checked": {s: round(x, 2) for s, (_, x) in self.checked.items()},
                    "whose": {s: {VENUES.get(x, x): n for x, n in w.items()} for s, w in self._whose.items() if w}}

    # ---------------------------------------------------------------- the connection
    def _frame(self, action: str, new: bool = False) -> str:
        return json.dumps({"id": action, "action": action, "data": {"auth_type": "oauth2", "authorization": f"Bearer {self.token(new)}"}})

    def _until(self, ws, done: Callable[[dict], bool]) -> dict:
        """Reads until `done` says yes. A refusal of the line ends it."""
        end = self.clock() + ANSWER_S
        while self.clock() < end and not self._stop.is_set():
            text = ws.recv()
            msg = json.loads(text) if text else None
            if not isinstance(msg, dict):
                continue
            if msg.get("type"):
                self.hear(msg)
            elif msg.get("code") not in (0, None):
                raise Denied(int(msg["code"]))
            elif done(msg):
                return msg
        raise Closed("no answer")

    def _turn(self) -> None:
        """One connection from its opening to its end."""
        hello = self._frame("auth", new=self._new_token)       # without a login no line is opened
        ws = self.connect(URL)
        try:
            ws.sock.settimeout(1.0)
            ws.send(hello)
            self._until(ws, lambda m: bool(m.get("session_id")))
            self._new_token = False
            ws.send(json.dumps({"id": "books", "action": "subscribe", "order_book": [f"US.{s}" for s in self.symbols]}))
            got = self._until(ws, lambda m: "ret_code" in m)
            if got["ret_code"] != 0 or got.get("skipped"):
                raise Wait(f"moomoo's live line does not give these order books ({(got.get('error') or {}).get('code') or got['ret_code']})", 600)
            self.since, self.why = self.clock(), None
            told = pinged = moved = self.clock()
            seen = ws.received
            while self.wanted() and not self._stop.is_set():
                text, now = ws.recv(), self.clock()
                msg = json.loads(text) if text else None
                if isinstance(msg, dict):
                    if msg.get("code") not in (0, None):
                        raise Denied(int(msg["code"]))
                    if msg.get("type"):
                        self.hear(msg)
                if ws.received != seen:
                    seen, moved = ws.received, now
                if now - moved > SILENT_S:
                    raise Closed("silent")
                if now - pinged >= PING_S:
                    ws._send(0x9, b"")
                    pinged = now
                if now - told >= RENEW_S:
                    ws.send(self._frame("refresh"))
                    told = now
            self.why = "closed: nobody looks and the session is over"
        finally:
            self.since = None
            ws.close()
            self._empty()

    def run(self) -> None:
        pause = 1.0
        while not self._stop.is_set():
            if not self.wanted():
                self._stop.wait(1.0)
                continue
            began, wait = self.clock(), 0.0
            try:
                self._turn()
            except Denied as e:
                self.why, self._new_token = f"moomoo's live line refused ({e.code})", e.code == 4002      # the token is over before its time: a new one
                wait = 600.0 if e.code == 4003 else 0.0
            except (Refused, Wait) as e:
                self.why, wait = str(e), getattr(e, "seconds", PAUSE_S)
            except (Closed, OSError, ValueError, KeyError, TypeError) as e:
                self.why = f"the live line was cut ({type(e).__name__})"
            except Exception:                      # noqa: BLE001 - the line must outlive any error
                log.exception("moomoo's live line")
                self.why, wait = "the live line failed", PAUSE_S
            if 0 <= self.clock() - began < LONG_S and self.why and not self.why.startswith("closed"):
                pause = min(PAUSE_S, pause * 2)
            else:
                pause = 1.0
            self._stop.wait(max(pause, wait))

    def start(self) -> None:
        threading.Thread(target=self.run, daemon=True, name="moomoo-line").start()

    def stop(self) -> None:
        self._stop.set()


class Denied(Exception):
    """The line's own refusal, by its number (error-codes)."""

    def __init__(self, code: int):
        super().__init__(str(code))
        self.code = code
