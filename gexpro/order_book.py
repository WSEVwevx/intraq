"""Level 2: the orders waiting in the market, beside the futures price (owner, 29 Dec 2026: "get some for free"). This PC only.

NQ's and ES's own book costs money or a futures account, and nothing free carries it (looked for on 29 Dec 2026). QQQ and SPY are the same
baskets, and their books on Nasdaq and NYSE Arca are free with a moomoo login (gexsys/providers/moomoo.py). So NQ shows QQQ's orders and ES
SPY's, and the page says so: they are not the futures' own.

  when      only while a page asks, once a second at most and half as often with both markets watched: 67 requests a minute, of 100.
            Nobody looking, nothing is asked. While the exchanges show only their best price: once a minute. At night they show orders too, fewer.
  price     an order at the ETF's price p stands at  futures now x p / the middle of the ETF's market now, both of the same moment.
  reach     each exchange shows its 60 best prices. Past the nearer one's last price only a part of the orders is known: those are left out.
  numbers   shares by price, added over the exchanges; the bars are made of them on the page (dashboard/js/order-book.js).
            Recount: tools/verify_order_book.py, from the answer as it came (`?raw=1`). It is kept in memory only, never stored.

What it is not: hidden orders and the other exchanges are missing, and an order can be gone before price is there. That much waiting makes a
price hold is not shown by anything here: no level, grade or alert reads it.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from gexsys.providers.moomoo import UNIT, VENUES, Moomoo, Refused, Wait, read_book

log = logging.getLogger("gexpro.order_book")
SYMBOL = {"NQ": "QQQ", "ES": "SPY"}
EVERY_S = 0.9
SHUT_S = 60.0                            # how often it is asked while there is no depth
WATCHED_S = 5.0                          # a market a page asked for this lately is being watched
OLD_S = 5.0                              # a look older than this is not shown as now
STILL_S = 30.0                           # nor is an exchange whose own time is older than this when moomoo sends it: its book stands still
CLOCK_S = 120.0                          # this PC's clock runs seconds ahead, more each day: only an answer sent this long ago by it is an old one
CROSS = UNIT // 20                       # 5 cents: exchanges overlap by a cent or two for an instant, more is no market
SHUT = "the exchanges show none now"         # only the best price is left


def merged(books: dict, fut: Optional[float], now: float) -> dict:
    """What a page gets of one look: {"t", "venues", "bid", "ask", "mid", "fut", "reach": [lowest, highest price], "rows": [[1 to buy or -1 to
    sell, price, shares]]}, or {"t", "venues", "why"} without rows. books: `read_book`; fut: the futures price of the same moment."""
    deep = {v: b for v, b in books.items() if len(b["bids"]) > 1 and len(b["asks"]) > 1}
    own = {v: b for v, b in deep.items() if v in VENUES.values()} or deep      # an exchange's own book before a joined one, never both: orders would count twice
    full = {v: b for v, b in own.items() if b["t"] is None or (b["sent"] or now) - b["t"] <= STILL_S and now - (b["sent"] or now) <= CLOCK_S}
    times = [b["t"] for b in (full or own or books).values() if b["t"]]
    head = {"t": min(times) if times else None, "venues": sorted(full or own or books), "rows": []}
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

    def __init__(self, price: Callable[[str], Optional[float]], api: Optional[Moomoo] = None, clock: Callable[[], float] = time.time):
        self.price, self.api, self.clock = price, api or Moomoo(), clock
        self._one = threading.Lock()
        self._new()

    def _new(self) -> None:
        """Nothing seen yet: at the start, and after a sign-in or its end."""
        self.books: dict = {}                      # {market: what the page gets, with "got" (when) and "raw" (the answer it is made from)}
        self.watched: dict = {}                    # {market: when a page last asked for it}
        self.rights: Optional[dict] = None
        self.why, self.after, self.last = None, 0.0, None

    # ---------------------------------------------------------------- a look
    def look(self, m: str) -> None:
        """Asks for m's book if it is time to. While another page is asking, the newest look there is does."""
        now = self.watched[m] = self.clock()
        if not self._one.acquire(blocking=False):
            return
        try:
            had = self.books.get(m) or {}
            every = SHUT_S if had.get("shut") else EVERY_S * sum(now - t < WATCHED_S for t in self.watched.values())
            if now < self.after or now - had.get("got", 0) < every:
                return
            try:
                if self.rights is None:
                    self.rights = self._rights()
                data = self.api.book(SYMBOL[m])
                got = merged(read_book(data), self.price(m), self.clock())
            except (Refused, Wait) as e:
                self.why, self.after = str(e), now + getattr(e, "seconds", 0)
                return
            except (AttributeError, IndexError, KeyError, TypeError, ValueError) as e:      # not the shape its documents show
                log.warning("order book not readable: %s", type(e).__name__)
                self.why, self.after = f"the answer could not be read ({type(e).__name__})", now + SHUT_S
                return
            if got.get("shut") and self.rights and not (self.rights["nasdaq"] or self.rights["arca"]):
                got["why"] = "this login reads only the best price: moomoo has not opened the order depth for it"
            self.why, self.last = None, self.clock()
            self.books[m] = dict(got, got=self.last, raw=data)
        finally:
            self._one.release()

    def _rights(self) -> dict:
        """What the login may read, for Data health. Not knowing it stops nothing: the book itself shows what there is."""
        try:
            return self.api.rights()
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
        b = self.books.get(m) or {"rows": [], "why": "being asked for"}
        if self.why or b["rows"] and self.clock() - b["got"] > OLD_S:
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
        return 200, "Connected. You can close this tab. The orders stand beside the price in Director, at night too while the exchanges show them."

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
        pass

    def stop(self) -> None:
        pass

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
        return [{"name": "Level 2 order book", "provider": "moomoo's Web API: QQQ and SPY on Nasdaq and NYSE Arca (your login, this PC only)",
                 "pages": ["cockpit"], "last_ok": datetime.fromtimestamp(self.last, timezone.utc).isoformat() if self.last else None, "fresh_h": 24 * 5,
                 "error": self.why if st["on"] else "the sign-in has run out: connect again in Settings",
                 "note": None if self.last else "asked once Director shows a live picture",
                 "detail": "; ".join(detail + ["asked only while Director shows it, never stored"])}]
