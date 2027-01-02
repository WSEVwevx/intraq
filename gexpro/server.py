"""The local website (http://127.0.0.1:8765): the dashboard page plus every component's endpoints."""
from __future__ import annotations

import ctypes
import hashlib
import json
import logging
import re
import socket
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import parse_qs, urlparse

from gexsys.providers.base import without_logins

from . import live_line

log = logging.getLogger("gexpro.server")
DASHBOARD = Path(__file__).resolve().parent.parent / "dashboard"
ASSET_TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml",
               ".png": "image/png", ".woff2": "font/woff2", ".html": "text/html; charset=utf-8"}
PAGE_FOLDERS = ("assets", "js")       # the look, icons and libraries; the page's own code, one file per page
ASSET_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")            # one plain file name: no folders, no ".." tricks
PAGE_LINK = re.compile(rf'"((?:{"|".join(PAGE_FOLDERS)})/[A-Za-z0-9_.-]+)"')
KEEP = "public, max-age=31536000, immutable"
# the installable-app files live at the site's root (a service worker controls only its own folder and below)
ROOT_FILES = {"/manifest.webmanifest": "application/manifest+json", "/sw.js": "text/javascript; charset=utf-8"}

_marks: dict = {}                      # file -> (modified, size, its mark)


def content_mark(body: bytes) -> str:
    """Ten characters that change whenever the content does."""
    return hashlib.sha256(body).hexdigest()[:10]


def page_html() -> str:
    """index.html with every link to a file of the page marked with that file's content ("js/core.js?v=1f0c..."). A browser
    keeps a marked file, which matters for the Sandbox (each tile loads the whole page), and an edited one has a new address,
    so it shows on the next reload. The hosted build uses the same."""
    def link(m: re.Match) -> str:
        f = DASHBOARD / m[1]
        try:
            st = f.stat()
            hit = _marks.get(f)
            if not hit or hit[:2] != (st.st_mtime_ns, st.st_size):
                hit = (st.st_mtime_ns, st.st_size, content_mark(f.read_bytes()))
                if time.time_ns() - st.st_mtime_ns > 2e9:      # two edits within one tick of the clock look alike: kept once the file has stood still
                    _marks[f] = hit
        except OSError:                              # a link to a file that is not there stays as it is
            return m[0]
        return f'"{m[1]}?v={hit[2]}"'
    return PAGE_LINK.sub(link, (DASHBOARD / "index.html").read_text(encoding="utf-8"))


def collect_routes(components) -> dict:
    routes: dict = {}
    for c in components:
        for path, fn in c.routes().items():
            if path in routes:
                raise ValueError(f"two components claim {path}")
            routes[path] = fn
    return routes


def collect_lines(components) -> dict:
    """Addresses a page keeps open (gexpro/live_line.py): {address: what runs while the page is on it}."""
    return {path: fn for c in components if hasattr(c, "lines") for path, fn in c.lines().items()}


ACTION_HEADER = "X-GEX-Action"
FORM_MOST = 20_000                     # bytes of a form an action reads


def collect_actions(components) -> dict:
    """POST routes that change something (gexpro/mathcheck.py). They need the X-GEX-Action: 1 header: another site's
    page cannot send it without a CORS preflight, which this server never answers."""
    acts: dict = {}
    for c in components:
        for path, fn in (c.actions() if hasattr(c, "actions") else {}).items():
            if path in acts:
                raise ValueError(f"two components claim {path}")
            acts[path] = fn
    return acts


class Beats:
    """The window's heartbeat (/api/heartbeat, every 15 s from the page). With --window, the server stops when no
    window has beaten for IDLE_EXIT seconds, and never while a component is busy (a refresh or a rebuild writing)."""

    def __init__(self, clock=time.monotonic):
        self.clock, self.last = clock, None

    def beat(self) -> None:
        self.last = self.clock()

    def idle(self, after: float) -> bool:
        return self.last is not None and self.clock() - self.last > after


IDLE_EXIT = 180.0       # a minimised window's timers may run only once a minute (browser throttling)
HOLD_BEFORE, HOLD_AFTER = 270 * 60, 30 * 60   # seconds before the open / after the close the service stays up:
                                              # from 05:00 ET, as gexpro/awake.py (rawsave.WINDOW, 4 h 30 min)


def in_session_hold(now: Optional[datetime] = None) -> bool:
    """True from 05:00 ET (4 h 30 min before the open) to 30 minutes after the close of a trading day (marketcal:
    holidays, early closes, DST). The service then keeps running with no window: the 09:30 plan freeze, the live stream
    and its minute saves all need it. Found 1 Dec: the app stopped at 13:30 and again after 16:01, 3 minutes after its
    window was closed or put to sleep by the browser, and logged it only at INFO, below the log level. The hold began at
    open-35 until 1 Dec night: a window closed between signing in (about 08:15 ET) and 08:55 still stopped the app for
    the session, with nothing to start it again. It now matches the keep-awake window (gexpro/awake.py)."""
    from gexsys import marketcal
    now = now or datetime.now(timezone.utc)
    d = now.astimezone(marketcal.NY).date()
    if not marketcal.is_trading_day(d):
        return False
    o, c = marketcal.rth_open_dt(d), marketcal.rth_close_dt(d)
    return o - timedelta(seconds=HOLD_BEFORE) <= now <= c + timedelta(seconds=HOLD_AFTER)


OVERNIGHT_S = 20 * 3600   # stay up when the next session opens within this: weeknights, Sunday evening, an early close


def next_open(now: datetime) -> datetime:
    """The next regular-session open after `now` (marketcal: holidays, DST)."""
    from gexsys import marketcal
    d = now.astimezone(marketcal.NY).date()
    for _ in range(15):
        if marketcal.is_trading_day(d) and marketcal.rth_open_dt(d) > now:
            return marketcal.rth_open_dt(d)
        d += timedelta(days=1)
    raise ValueError("no trading day within 15 days")


def stay_up(now: Optional[datetime] = None) -> bool:
    """The idle stop's hold: the session window (in_session_hold) or the next open within OVERNIGHT_S. Found 6 Dec:
    the app stopped itself each night once no window was open, and nothing started it again before the session (it
    starts only at sign-in), so on 3 and 4 Dec the live map began at 13:15 and 15:56 ET. Weekends stay off."""
    now = now or datetime.now(timezone.utc)
    return in_session_hold(now) or (next_open(now) - now).total_seconds() <= OVERNIGHT_S


def busy(components) -> bool:
    return any(c.busy() for c in components if hasattr(c, "busy"))


def watcher(components):
    """The component that watches this server, if there is one (gexpro/dev.py): pages of its own, and how long the answers and the
    start took. It says so itself: looking for its methods by name found those of parts that exist only with a Tradier key."""
    return next((c for c in components if getattr(c, "watches_server", False)), None)


LOCAL_HOSTS = ("127.0.0.1", "localhost")
# where a link on another site may lead: the app itself, and moomoo's way back from its sign-in (gexpro/order_book.py)
VISITS = ("/", "/index.html", "/api/order-book/signed-in")
NOT_OURS = b"INTRAQ answers only its own pages. Type the address yourself."
# what every page says of itself: only INTRAQ shows it in a frame, no other site holds its window, and it takes no plugin, no other base
# address and no form elsewhere
PAGE_RULES = {"X-Frame-Options": "SAMEORIGIN", "Cross-Origin-Opener-Policy": "same-origin-allow-popups",
              "Content-Security-Policy": "frame-ancestors 'self'; object-src 'none'; base-uri 'self'; form-action 'self'"}


def from_elsewhere(headers, path: str) -> bool:
    """Whether a page of another site asks for `path`. A browser says with every request whose page asks and what for, and no page
    can change that. Who is no page at all (a typed address, curl, a recount) names no other site; in a browser that is a visit or it
    gets no answer. A link on another site leads to VISITS only: the app is then the whole window, never a frame or a script of that site's page. What a browser loads ahead, before
    anybody went there, does not say whose page wanted it: it gets no answer either, and the visit itself, if it comes, is asked anew."""
    if headers.get("Sec-Purpose"):
        return True
    origin = headers.get("Origin")
    if origin is not None and origin.lower() != f"http://{headers.get('Host') or ''}".lower():
        return True
    visit = headers.get("Sec-Fetch-Mode") == "navigate" and headers.get("Sec-Fetch-Dest") in ("document", "empty")       # "empty": through our service worker
    site = headers.get("Sec-Fetch-Site")
    if site == "none":                                                                    # a typed address, a bookmark
        return not visit
    return site in ("cross-site", "same-site") and not (visit and path in VISITS)         # same-site: another port of this PC


def make_handler(components, beats: "Beats | None" = None, ready: Callable[[str], bool] = lambda path: True):
    """`ready(path)`: the component behind an address has started (`serve`); an address asked before that waits for it."""
    routes = collect_routes(components)
    actions = collect_actions(components)
    lines = collect_lines(components)
    beats = beats or Beats()
    dev = watcher(components)
    if dev:
        dev.owned(components)
    own = dev.files() if dev else {}                                      # the folders of its pages, by address
    answered = dev.answered if dev else lambda path, seconds, size: None

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            log.debug("http %s", fmt % args)

        def _local(self) -> bool:
            """Only a request addressed to this PC by name is answered. A web page elsewhere can point its own name at
            127.0.0.1 (DNS rebinding) and read a local server from the browser; its Host header still says that name."""
            host = (self.headers.get("Host") or "").strip().lower()
            if not host or host.rsplit(":", 1)[0] in LOCAL_HOSTS:       # no Host: not a browser
                return True
            self._send(403, b'{"error": "INTRAQ answers only on this computer"}', "application/json")
            return False

        def _ours(self) -> bool:
            """Only INTRAQ's own pages are answered, and who is no page (from_elsewhere)."""
            if not from_elsewhere(self.headers, urlparse(self.path).path):
                return True
            self._send(403, NOT_OURS, "text/plain; charset=utf-8")
            return False

        def _send(self, code: int, body: bytes, ctype: str, cache: str = "no-store"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            if ctype.startswith("text/html"):
                for name, rule in PAGE_RULES.items():
                    self.send_header(name, rule)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _line(self, path: str):
            """The page's own thread stays in here for as long as the page keeps the line."""
            why = live_line.refused(self.headers)
            if why:
                return self._send(403, json.dumps({"error": why}).encode(), "application/json")
            if not ready(path) or not live_line.Line.room():
                return self._send(503, NOT_YET, "application/json")
            line = live_line.Line(self.connection)
            try:
                lines[path](line.open(self.headers["Sec-WebSocket-Key"]))
            except OSError:                             # the page went away
                log.debug("line %s ended by its page", path)
            except Exception:
                log.exception("line %s failed", path)
            finally:
                line.close()

        def do_GET(self):
            if not (self._local() and self._ours()):
                return None
            u = urlparse(self.path)
            if u.path in lines:
                return self._line(u.path)
            if u.path in ("/", "/index.html"):
                if (DASHBOARD / "index.html").exists():         # read on every request: edits show up on reload
                    return self._send(200, page_html().encode("utf-8"), "text/html; charset=utf-8")
            if u.path in ROOT_FILES:
                return self._send(200, (DASHBOARD / u.path[1:]).read_bytes(), ROOT_FILES[u.path])
            if dev and u.path.startswith("/dev/was/"):               # a page as it was at an earlier version
                got = dev.versions.file(u.path.removeprefix("/dev/was/"))
                kind = got and ASSET_TYPES.get(Path(got[1]).suffix)
                return self._send(200, got[0], kind, KEEP if got[2] else "no-store") if kind else self._send(404, b'{"error": "not found"}', "application/json")
            folder, _, name = u.path[1:].rpartition("/")
            if u.path.strip("/") in own:
                folder, name = u.path.strip("/"), "index.html"
            if folder in PAGE_FOLDERS or folder in own:
                f = (own[folder] if folder in own else DASHBOARD / folder) / name
                if ASSET_NAME.match(name) and f.suffix in ASSET_TYPES and f.is_file():
                    body = f.read_bytes()             # kept only when the address carries this very content's mark
                    kept = parse_qs(u.query).get("v") == [content_mark(body)]
                    return self._send(200, body, ASSET_TYPES[f.suffix], KEEP if kept else "no-store")
                return self._send(404, b'{"error": "not found"}', "application/json")
            if u.path == "/api/heartbeat":           # the app window is open (gexpro/window.py)
                beats.beat()
                return self._send(200, b'{"ok": true}', "application/json")
            fn = routes.get(u.path)
            if fn is None:
                return self._send(404, b'{"error": "not found"}', "application/json")
            asked = time.perf_counter()
            if not ready(u.path):
                return self._send(503, NOT_YET, "application/json")
            try:
                code, body = fn(parse_qs(u.query))
            except Exception as e:                      # one failing endpoint never takes the site down
                log.exception("endpoint %s failed", u.path)
                code, body = 500, {"error": without_logins(f"{type(e).__name__}: {e}")}
            kind = "text/plain; charset=utf-8" if isinstance(body, str) else "application/json"
            if not isinstance(body, bytes):             # bytes: JSON the component has already written
                body = body.encode() if isinstance(body, str) else live_line.as_json(body)
            self._send(code, body, kind)
            answered(u.path, time.perf_counter() - asked, len(body))

        def _sent(self) -> bytes:
            """What came with a request, nothing if it is too long. It is read before any answer, also one that refuses:
            Windows now and then drops an answer while something that was sent is still unread."""
            n = self.headers.get("Content-Length") or ""
            n = int(n) if n.isdecimal() else 0
            got = self.rfile.read(min(n, 10 * FORM_MOST))
            return got if n <= FORM_MOST else b""

        def do_POST(self):
            sent = self._sent()
            if not (self._local() and self._ours()):
                return None
            u = urlparse(self.path)
            fn = actions.get(u.path)
            if fn is None:
                return self._send(404, b'{"error": "not found"}', "application/json")
            if self.headers.get(ACTION_HEADER) != "1":
                return self._send(403, b'{"error": "only the INTRAQ page can start this"}', "application/json")
            if not ready(u.path):
                return self._send(503, NOT_YET, "application/json")
            try:
                code, body = fn({**parse_qs(u.query), **parse_qs(sent.decode("utf-8"))})      # a longer text (a note) comes as a small form
            except Exception as e:
                log.exception("action %s failed", u.path)
                code, body = 500, {"error": without_logins(f"{type(e).__name__}: {e}")}
            return self._send(code, live_line.as_json(body), "application/json")

    return Handler


class ExclusiveHTTPServer(ThreadingHTTPServer):
    """One server per port. Python's default (SO_REUSEADDR) lets a second copy bind the same port on
    Windows without any error, and the browser then silently keeps talking to the OLD copy."""
    allow_reuse_address = False
    # Python's default lets 5 connections wait: a window with Sandbox tiles opens more at once, and while a pass is being
    # worked out Windows refused the rest ("Can't reach the INTRAQ service") or made them try again half a second later
    request_queue_size = 128

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):                      # Windows
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        """A browser that drops a request (a reload, a closed tab) is not an error: one debug line, not a traceback
        in window.log (54 of them by 7 Dec 2026, every one WinError 10053, burying anything real)."""
        if isinstance(sys.exc_info()[1], (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
            log.debug("client %s went away mid-reply", client_address)
            return
        super().handle_error(request, client_address)


def watch_idle(httpd, components, beats: Beats, after: float = IDLE_EXIT, every: float = 5.0,
               hold: Callable[[], bool] = stay_up) -> threading.Thread:
    """Stops the server once the last window has gone (no heartbeat for `after` s), nothing is mid-write, and the
    next session is not near (`hold`). The clock starts now, so a window that never opens also ends it."""
    beats.beat()

    def loop():
        while True:
            time.sleep(every)
            try:
                idle = beats.idle(after) and not busy(components) and not hold()
            except Exception:                            # unsure: keep serving, ask again next time
                log.exception("idle check failed")
                idle = False
            if idle:
                log.warning("no window for %.0f s and outside the session: stopping", after)   # visible in the log
                httpd.shutdown()
                return
    t = threading.Thread(target=loop, daemon=True, name="idle-exit")
    t.start()
    return t


# What the first screen asks for, and nothing that reads a morning: these start first and answer at once. The rest start
# after the catch-up, in the order of default_components(): it may have to fetch and rebuild a morning that the records
# must not miss, and with a slow network at sign-in that took minutes in which nothing opened at all.
START_FIRST = ("gex", "feeds", "about", "passcheck", "live_price", "level_watch", "page_errors", "dev")
READY_WAIT_S = 20.0                    # an address waits this long for its component, then says so
TURN_S = 0.001                         # how long one thread computes before another gets its turn
NOT_YET = b'{"why": "INTRAQ has just started and this part is not ready yet"}'


def bind(host: str = "127.0.0.1", port: int = 8765) -> ExclusiveHTTPServer:
    """The port, taken before the rest of the app is even loaded: a second copy stops here, and the app window can open
    at once (its first request waits in the queue until `serve` answers)."""
    try:
        return ExclusiveHTTPServer((host, port), BaseHTTPRequestHandler)
    except OSError:
        print(f"\nINTRAQ is ALREADY RUNNING in another window, so this copy will not start.\n"
              f"Use that window, or close it and run START.bat again to pick up updates.\n"
              f"Website: http://{host}:{port}", flush=True)
        raise SystemExit(3)


def short_turns() -> None:
    """An answer waits for its turn at every file it opens while a pass computes. Python's turns are 5 ms, but Windows wakes the
    one that waits only at a step of its clock, every 15.6 ms: 20 files took 2 s beside a computing thread. With turns of 1 ms
    and a clock step of 1 ms, for this program alone, 0.16 s; the computing gives up a fifth of its speed meanwhile."""
    sys.setswitchinterval(TURN_S)
    try:
        ctypes.windll.winmm.timeBeginPeriod(1)
    except (AttributeError, OSError):               # not Windows
        pass


def serve(components, httpd: ExclusiveHTTPServer, window: bool = False) -> None:
    beats = Beats()
    host, port = httpd.server_address[:2]
    from feeds import hostswitch
    hostswitch.install()                            # GEX_OFF_HOSTS covers every fetch, not only the ones that check
    short_turns()
    up = {id(c): threading.Event() for c in components}
    of = {path: up[id(c)] for c in components for kind in ("routes", "actions", "lines") if hasattr(c, kind) for path in getattr(c, kind)()}
    httpd.RequestHandlerClass = make_handler(components, beats, lambda path: path not in of or of[path].wait(READY_WAIT_S))

    dev = watcher(components)
    told = dev.started if dev else lambda name, at, seconds: None

    def start(some) -> None:
        for c in some:
            at = time.time()
            c.start()
            up[id(c)].set()
            told(c.name, at, time.time() - at)

    failed: list = []

    def start_rest() -> None:
        try:
            start([c for c in components if c.name not in START_FIRST])
        except Exception as e:                      # as when everything started before the first answer: the app ends and says why
            failed.append(e)
            httpd.shutdown()

    start([c for c in components if c.name in START_FIRST])
    threading.Thread(target=start_rest, daemon=True, name="start").start()
    from . import awake
    awake.start()                                   # no idle sleep from 05:00 ET to close+30 (gexpro/awake.py)
    log.info("serving on http://%s:%d (components: %s)", host, port, ", ".join(c.name for c in components))
    print(f"INTRAQ running - open http://{host}:{port}  (Ctrl+C to stop)", flush=True)
    if window:
        watch_idle(httpd, components, beats)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for c in components:
            c.stop()
    if failed:
        raise failed[0]
