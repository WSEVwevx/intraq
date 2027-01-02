"""A line that stays open between the app and a page: what happens is sent as it happens (28 Dec 2026, the owner: the live candles
"smoother, faster and more low latency").

Until then a page asked for the futures' price once a second (/api/live-price). Measured that morning, 10:20 to 10:30 AM ET: a trade
was mostly in the app within a tenth of a second of its own time, and on the page up to a second later; most new prices were never
drawn, as several come in a second.

It is a WebSocket (RFC 6455, text frames of JSON, standard library only). The app speaks and the page listens: what a page sends is
read only to see it leave. A component offers one with `lines()`, {address: what runs while a page is on it} (gexpro/live_price.py
has the only one), and gexpro/server.py opens it. Why not a stream over plain HTTP: a browser keeps no more than six of those open to
one address, and the page's own questions would wait behind them.

Only a page of this very server gets a line. A browser holds no WebSocket back for coming from another website, so a page elsewhere
could open one to 127.0.0.1 and read data that must not leave this PC. Its Origin header names that page, and no page can change it.
"""
from __future__ import annotations

import base64
import hashlib
import json
import select
import socket
import struct
import threading

GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
SEND_S = 10.0                            # a page that does not take its first answer for this long is gone (a browser that hangs)
MOST = 24                                # lines at once: windows and tabs; Sandbox tiles share their page's


def as_json(body, **how) -> bytes:
    """An answer as every browser can read it: a number that is not finite is null, not the word Infinity or NaN."""
    try:
        return json.dumps(body, default=str, allow_nan=False, **how).encode()
    except ValueError:
        from gexsys.models import to_jsonable
        return json.dumps(to_jsonable(body), default=str, **how).encode()


def refused(headers) -> str:
    """Why this request gets no line; "" when it does."""
    if (headers.get("Origin") or "").lower() != f"http://{headers.get('Host') or ''}".lower():
        return "only a page of INTRAQ on this computer can open this"
    if (headers.get("Upgrade") or "").lower() != "websocket" or not headers.get("Sec-WebSocket-Key") or headers.get("Sec-WebSocket-Version") != "13":
        return "this address is a WebSocket"
    return ""


def welcome(key: str) -> bytes:
    """The answer that opens the line, by the key the browser sent."""
    accept = base64.b64encode(hashlib.sha1(key.strip().encode("latin-1") + GUID).digest())
    return b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + accept + b"\r\n\r\n"


def frame(data: bytes, op: int = 1) -> bytes:
    """One whole message. A server's are not masked."""
    n = len(data)
    return bytes([0x80 | op]) + (bytes([n]) if n < 126 else b"\x7e" + struct.pack(">H", n) if n < 65536 else b"\x7f" + struct.pack(">Q", n)) + data


class Line:
    """One page's end of it. Sending raises OSError once the page is gone."""
    _open = threading.BoundedSemaphore(MOST)

    def __init__(self, sock: socket.socket):
        self.sock, self._place = sock, self._open

    @classmethod
    def room(cls) -> bool:
        """Takes one of the places; False when none is left. `close` gives it back."""
        return cls._open.acquire(blocking=False)

    def open(self, key: str) -> "Line":
        self.sock.settimeout(SEND_S)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)      # a small message leaves at once, not with the next one
        self.sock.sendall(welcome(key))
        return self

    def send(self, msg: dict) -> None:
        self.sock.sendall(frame(as_json(msg, separators=(",", ":"))))

    def hurry(self) -> None:
        """After the first answer nothing waits for this page: one thread speaks to all of them. A page that takes nothing more is gone."""
        self.sock.settimeout(0)

    def gone(self) -> bool:
        """Whether the page closed the line or went away. All a browser sends by itself is that it closes."""
        while select.select([self.sock], [], [], 0)[0]:
            got = self.sock.recv(4096)
            if not got or got[0] & 0x0F == 8:
                return True
        return False

    def close(self) -> None:
        try:
            self.sock.sendall(frame(struct.pack(">H", 1001), 8))             # "going away": the page asks again by itself
        except OSError:
            pass
        self._place.release()
