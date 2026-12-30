"""Level 2: the orders waiting in the market, beside the futures price (owner, 29 Dec 2026: "get some for free"). This PC only.

NQ's and ES's own book costs money or a futures account, and nothing free carries it (looked for on 29 Dec 2026). QQQ and SPY are the same
baskets, and their books on Nasdaq and NYSE Arca are free with a moomoo login (gexsys/providers/moomoo.py). So NQ shows QQQ's orders and ES
SPY's, and the page says so: they are not the futures' own.

  when      from half an hour before the cash open to its close for both markets, else only while a page shows it. The books come by themselves over
            moomoo's live line (gexsys/providers/moomoo_push.py), a look a second is taken from it, and every 5 minutes one is asked for to check it.
            While the line is shut or does not fit, they are asked for: some 25 requests a minute in all, whatever the pages do, and fewer after
            every refusal, because the limit's number is not published. While the exchanges show only their best price: once a minute.
  price     an order at the ETF's price p stands at  futures now x p / the middle of the ETF's market now, both of the same moment.
  reach     each exchange shows its 60 best prices. Past the nearer one's last price only a part of the orders is known: those are left out.
  numbers   shares by price, added over the exchanges; the bars are made of them on the page (dashboard/js/order-book.js).
            Recount: tools/verify_order_book.py, from the answer as it came (`?raw=1`). It is kept in memory only, never stored.

What it is not: hidden orders and the other exchanges are missing, and an order can be gone before price is there. That much waiting makes a
price hold is not shown by anything here: no level and no grade reads it, and an alert only says how many wait.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from gexsys import marketcal
from gexsys.providers.moomoo import UNIT, VENUES, Busy, Moomoo, Refused, Wait, read_book
from gexsys.providers.moomoo_push import Line

log = logging.getLogger("gexpro.order_book")
SYMBOL = {"NQ": "QQQ", "ES": "SPY"}
PACE_S, SLOWEST_S = 2.4, 15.0            # between two requests, whoever they are for; after a refusal half as long again, up to this
CALM_S = 120.0                           # so long without a refusal: a tenth faster again
SHOWN, OTHER, EACH = 1.4, 3.5, 2.0       # paces between two looks at the market a page shows, at the other; at each of two shown, or of two not shown
MOST = 30                                # requests in any 60 s, whatever happens
USELESS_S = 5.0                          # books of the live line that no look can be made of for so long: it is put aside for some minutes (take)
TAKE_S, CHECK_S = 1.0, 300.0             # a look is taken from the live line this often, and one is asked for to check it
LINGER_S = 120.0                         # the line stays open so long after the last page
LEAD_S = 1800                            # the session's looks begin so long before the cash open
TURN_S, NO_LOGIN_S = 0.2, 5.0            # how often the loop looks whose turn it is, and whether there is a login by now
SHUT_S = 60.0                            # how often it is asked while there is no depth
WATCHED_S = 5.0                          # a market a page asked for this lately is being watched
HOLD_S = 15.0                            # the last look stays, with its own time beside it, for so long: a short pause does not blank the page
STILL_S = 30.0                           # nor is an exchange whose own time is older than this when moomoo sends it: its book stands still
CLOCK_S = 120.0                          # this PC's clock runs seconds ahead, more each day: only an answer sent this long ago by it is an old one
CROSS = UNIT // 20                       # 5 cents: exchanges overlap by a cent or two for an instant, more is no market
SHUT = "the exchanges show none now"         # only the best price is left


def merged(books: dict, fut: Optional[float], now: float) -> dict:
    """What a page gets of one look: {"t", "at", "venues", "bid", "ask", "mid", "fut", "reach": [lowest, highest price], "rows": [[1 to buy or -1 to
    sell, price, shares]]}, or {"t", "venues", "why"} without rows. books: `read_book`; fut: the futures price of the same moment. t is the older
    exchange's own time, for the page; "at" the moment all of it stood: when moomoo sent the newest of it. A quiet exchange's book still stands then."""
    deep = {v: b for v, b in books.items() if len(b["bids"]) > 1 and len(b["asks"]) > 1}
    own = {v: b for v, b in deep.items() if v in VENUES.values()} or deep      # an exchange's own book before a joined one, never both: orders would count twice
    full = {v: b for v, b in own.items() if b["t"] is None or (b["sent"] or now) - b["t"] <= STILL_S and now - (b["sent"] or now) <= CLOCK_S}
    times = [b["t"] for b in (full or own or books).values() if b["t"]]
    sent = [b["sent"] or b["t"] for b in (full or own or books).values() if b["sent"] or b["t"]]
    head = {"t": min(times) if times else None, "at": max(sent) if sent else None, "venues": sorted(full or own or books), "rows": []}
    if not full:
        return dict(head, why="the book has not moved for half a minute") if own else dict(head, shut=True, why=SHUT)
    if not fut:
        return dict(head, why="no live futures price to place the orders by")
    bid, ask = max(max(b["bids"]) for b in full.values()), min(min(b["asks"]) for b in full.values())
    lo, hi = max(min(b["bids"]) for b in full.values()), min(max(b["asks"]) for b in full.values())
    if bid - ask > CROSS or lo > bid or hi < ask:
        return dict(head, why="the exchanges' prices do not fit together")
    rows: dict = {}
    for b in full.values():
        for side, name in ((1, "bids"), (-1, "asks")):
            for p, n in b[name].items():
                if lo <= p <= hi:
                    rows[side, p] = rows.get((side, p), 0) + n
    return dict(head, bid=bid / UNIT, ask=ask / UNIT, mid=(bid + ask) / 2 / UNIT, fut=fut, reach=[lo / UNIT, hi / UNIT],
                rows=[[side, p / UNIT, round(n)] for (side, p), n in sorted(rows.items(), key=lambda x: (x[0][1], -x[0][0]))])


class OrderBook:
    name = "order_book"

    def __init__(self, price: Callable[[str], Optional[float]], api: Optional[Moomoo] = None, clock: Callable[[], float] = time.time,
                 tell: Optional[Callable[[str, dict], None]] = None, line: Optional[Line] = None):
        """tell(market, look): gets every readable look as `merged` gives it."""
        self.price, self.api, self.clock, self.tell = price, api or Moomoo(), clock, tell
        self._one, self._stop = threading.Lock(), threading.Event()
        self._asked: deque = deque(maxlen=MOST)    # when the last requests were made
        self._cash: tuple = (None, False)          # (a minute, whether the session's looks are due in it)
        self.pace, self._calm = PACE_S, 0.0        # between two requests, and since when nothing changed it
        self.line = line or Line(lambda new=False: self.api.token(new), SYMBOL.values(), self.wanted, clock)
        self._new()

    def _new(self) -> None:
        """Nothing seen yet: at the start, and after a sign-in or its end."""
        self.books: dict = {}                      # {market: what the page gets, with "got" (when) and "raw" (the answer it is made from)}
        self.watched: dict = {}                    # {market: when a page last asked for it}
        self._looked: dict = {}                    # {market: when it was last asked for with an answer}
        self._useless: dict = {}                   # {market: since when no look can be made of the live line's books}
        self._came: dict = {m: deque(maxlen=120) for m in SYMBOL}      # when the last looks came, for Data health
        self.rights: Optional[dict] = None
        self.why, self.after, self.last = None, 0.0, None
        self._on: tuple = (-1.0, False)            # (when, whether there was a login)

    # ---------------------------------------------------------------- a look
    def session(self, now: float) -> bool:
        """From half an hour before the cash open to the cash close."""
        k = int(now // 60)
        if self._cash[0] != k:
            d = datetime.fromtimestamp(now, marketcal.NY).date()
            self._cash = k, marketcal.is_trading_day(d) and marketcal.rth_open_dt(d).timestamp() - LEAD_S <= now < marketcal.rth_close_dt(d).timestamp()
        return self._cash[1]

    def every(self, m: str, now: float) -> Optional[float]:
        """The seconds between two looks at m's book as things stand; None: it is not asked for."""
        shown, cash = {x for x, t in self.watched.copy().items() if now - t < WATCHED_S}, self.session(now)
        if m not in shown and not cash:
            return None
        if self.line.answer(SYMBOL[m]) is not None:
            return CHECK_S
        if (self.books.get(m) or {}).get("shut"):
            return SHUT_S
        if not cash:
            return self.pace * len(shown)
        return self.pace * (EACH if len(shown) != 1 else SHOWN if m in shown else OTHER)

    def late(self, m: str) -> Optional[float]:
        """For how long m's next request has been due; None: it is not yet. The one place that decides whose turn it is."""
        now = self.clock()
        every = self.every(m, now)
        if every is None or now < self.after or len(self._asked) == MOST and 0 <= now - self._asked[0] < 60 or self._asked and 0 <= now - self._asked[-1] < self.pace:
            return None
        over = now - self._looked.get(m, 0) - every
        return over if over >= 0 else 0.0 if now < self._looked.get(m, 0) else None      # a clock set back does not stop it

    def wanted(self) -> bool:
        """Whether the live line has to be open."""
        now = self.clock()
        if not 0 <= now - self._on[0] < 1:         # the line asks at every message: the login's file is read once a second
            self._on = now, self.api.connected()
        return self._on[1] and (self.session(now) or any(now - t < LINGER_S for t in self.watched.copy().values()))

    def take(self) -> None:
        """The loop's: a look a second at every book that comes over the live line. In a fast minute the two exchanges' newest books are of two
        moments and can cross: that one is passed over, the next comes within a quarter of a second. Until 30 Dec 2026 a single one put the line
        aside for five minutes, ten minutes before the close too."""
        for m, symbol in SYMBOL.items():
            fut = self.price(m)
            if not fut or 0 <= self.clock() - (self.books.get(m) or {}).get("got", 0) < TAKE_S or (data := self.line.answer(symbol)) is None:
                self._useless.pop(m, None)
                continue
            try:
                got = merged(read_book(data), fut, self.clock())
            except (AttributeError, IndexError, KeyError, TypeError, ValueError) as e:
                log.warning("a book of the live line is not readable: %s", type(e).__name__)
                got = None
            if got and got["rows"]:
                self._useless.pop(m, None)
                self._got(m, data, got)
            elif not got or not 0 <= self.clock() - self._useless.setdefault(m, self.clock()) < USELESS_S:
                if self._useless.pop(m, None) is not None and got:
                    log.warning("the live line's %s is put aside for some minutes: %s", symbol, got["why"])
                self.line.drop(symbol, ban=True)   # what the page has stays, and it is asked for

    def look(self, m: str) -> None:
        """A page shows m's book: it is asked for if it is time to. While somebody else is asking, the newest look there is does."""
        self.watched[m] = self.clock()
        self._ask(m)

    def turn(self) -> None:
        """The loop's: the market that has waited longest."""
        due = {m: x for m in SYMBOL if (x := self.late(m)) is not None}
        if due:
            self._ask(max(due, key=due.get))

    def _ask(self, m: str) -> None:
        if not self._one.acquire(blocking=False):
            return
        try:
            if self.late(m) is None:
                return
            now = self.clock()
            self._asked.append(now)
            try:
                if self.rights is None:
                    self.rights = self._rights()
                data = self.api.book(SYMBOL[m])
                read_book(data)
            except (Refused, Wait) as e:
                self.why, self.after = str(e), now + getattr(e, "seconds", SHUT_S)
                if isinstance(e, Busy):
                    self.pace, self._calm = min(SLOWEST_S, self.pace * 1.5), now
                return
            except (AttributeError, IndexError, KeyError, TypeError, ValueError) as e:      # not the shape its documents show
                log.warning("order book not readable: %s", type(e).__name__)
                self.why, self.after = f"the answer could not be read ({type(e).__name__})", now + SHUT_S
                return
            if now - self._calm > CALM_S:
                self.pace, self._calm = max(PACE_S, self.pace * .9), now
            self._looked[m] = now
            self.line.check(SYMBOL[m], data)
        finally:
            self._one.release()
        self._got(m, data)

    def _got(self, m: str, data, got: Optional[dict] = None) -> None:
        """A look has come, asked for or over the line."""
        got = got or merged(read_book(data), self.price(m), self.clock())
        if got.get("shut") and self.rights and not (self.rights["nasdaq"] or self.rights["arca"]):
            got["why"] = "this login reads only the best price: moomoo has not opened the order depth for it"
        self.why, self.last = None, self.clock()
        self.books[m] = dict(got, got=self.last, raw=data)
        self._came[m].append(self.last)
        if self.tell and got["rows"]:
            try:
                self.tell(m, got)
            except Exception:                      # noqa: BLE001 - who listens never costs the page its orders
                log.exception("order book: a look could not be handed on")

    def _rights(self) -> dict:
        """What the login may read, for Data health. Not knowing it stops nothing: the book itself shows what there is."""
        try:
            return self.api.rights()
        except Busy:                               # then the book would be refused too
            raise
        except (Wait, AttributeError, TypeError, ValueError):
            return {}

    def state(self) -> dict:
        kept = self.api.kept()
        return {"on": bool(kept.get("renew")), "since": kept.get("since"), "ended": kept.get("ended"), "why": self.why}

    # ---------------------------------------------------------------- addresses
    def page(self, q: dict) -> tuple[int, dict]:
        """How the login stands and, for a market, its newest book."""
        m = (q.get("market") or [""])[0]
        if m not in SYMBOL or not self.api.connected():
            return 200, self.state()
        self.look(m)
        b = self.books.get(m) or {"rows": [], "why": self.why or "being asked for"}
        if not 0 <= self.clock() - b.get("got", 0) <= HOLD_S if b["rows"] else self.why:
            b = {"rows": [], "why": self.why or "no answer in the last seconds"}
        return 200, {**self.state(), "market": m, "symbol": SYMBOL[m], **{k: v for k, v in b.items() if k != "raw" or q.get("raw")}}

    def signed_in(self, q: dict) -> tuple[int, str]:
        """moomoo's page sends the browser here. Plain words: this tab has done its work."""
        one = lambda k: (q.get(k) or [""])[0]
        try:
            if one("error"):
                raise Refused("moomoo's page was left without allowing it")
            self.api.finish(one("state"), one("code"))
        except (Refused, Wait) as e:
            return 400, f"Not connected: {e}."
        self._new()
        return 200, "Connected. You can close this tab. The orders stand beside the price in Director, the price chart, Telescope and Auction, at night too while the exchanges show them."

    def connect(self, q: dict) -> tuple[int, dict]:
        port = (q.get("port") or [""])[0]
        if not port.isdecimal():
            return 400, {"error": "no port"}
        try:
            return 200, {"url": self.api.start(f"http://localhost:{int(port)}/api/order-book/signed-in")}
        except (Refused, Wait) as e:
            return 502, {"error": str(e)}

    def off(self, q: dict) -> tuple[int, dict]:
        self.api.forget()
        self._new()
        return 200, self.state()

    def routes(self) -> dict:
        return {"/api/order-book": self.page, "/api/order-book/signed-in": self.signed_in}

    def actions(self) -> dict:
        return {"/api/order-book/connect": self.connect, "/api/order-book/off": self.off}

    def start(self) -> None:
        def loop() -> None:
            wait = 1.0
            while not self._stop.wait(wait):
                wait = TURN_S
                try:
                    self.take()
                    if any(self.late(m) is not None for m in SYMBOL):
                        if self.api.connected():
                            self.turn()
                        else:
                            wait = NO_LOGIN_S
                except Exception:                  # noqa: BLE001 - the loop must outlive any error
                    log.exception("order book: the loop")
                    wait = SHUT_S
        threading.Thread(target=loop, daemon=True, name="order-book").start()
        self.line.start()

    def stop(self) -> None:
        self._stop.set()
        self.line.stop()

    def build_static(self, data: Path, state: Path) -> dict:
        return {}                                  # the login and what it reads stay on this PC

    def sources(self) -> list:
        """A Data health row once there is a login, or one that ran out."""
        st, r = self.state(), self.rights
        if not st["on"] and not st["ended"]:
            return []
        may = [n for n, k in (("Nasdaq", "nasdaq"), ("NYSE Arca", "arca")) if r and r[k]]
        detail = [f"this login reads {' and '.join(may) or 'neither exchange in depth'}"] if r else []
        detail += [f"{SYMBOL[m]}: {len(b['rows'])} prices from {' and '.join(b['venues'])}, {b['reach'][0]:.2f} to {b['reach'][1]:.2f}" for m, b in sorted(self.books.items()) if b["rows"]]
        now, line = self.clock(), self.line.state()
        fits = [s for s in SYMBOL.values() if self.line.answer(s) is not None]
        detail += [f"{SYMBOL[m]}: {n} looks in the last minute" for m, q in self._came.items() if (n := sum(now - t < 60 for t in q.copy()))]
        detail.append(f"{' and '.join(fits)}: the book comes over moomoo's live line, checked against an asked answer every 5 minutes" if fits
                      else f"asked for every {self.pace:.1f} s at most: " + (line["why"] or "the live line is open and not checked yet"))
        return [{"name": "Level 2 order book", "provider": "moomoo's Web API: QQQ and SPY on Nasdaq and NYSE Arca (your login, this PC only)",
                 "pages": ["cockpit"], "last_ok": datetime.fromtimestamp(self.last, timezone.utc).isoformat() if self.last else None, "fresh_h": 24 * 5,
                 "error": self.why if st["on"] else "the sign-in has run out: connect again in Settings",
                 "note": None if self.last else "asked from half an hour before the cash open, or once a page shows a live picture",
                 "detail": "; ".join(detail + ["read from half an hour before the cash open to the close, else only while a page shows it; never stored"])}]
