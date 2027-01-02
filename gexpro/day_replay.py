"""Replay mode: one saved day played through the real app, for tests (the owner's plan of 22 Dec 2026, "a site that can't
break quietly"). Never the running app: its own process, port, clock and temporary folder.

  python -m gexpro.day_replay --day 2026-12-21                     the session at 60x, http://127.0.0.1:8770
  python -m gexpro.day_replay --day 2026-12-21 --start 10:00 --speed 10 --fail 11:00-11:20

What is real: the saved Tradier responses go through the app's own provider, pipeline, workers, snapshot store, levels
ledger, routes and page. Each pass runs at the time the live app made it, with the answers the live app got then, and
nothing saved later is visible (the 1-minute bars stop at the replay's clock; futures bars run FUT_DELAY_S behind, as
Yahoo's do). What is not: everything the app did not save, such as news, quotes and the graded record (NOT_HERE).

How it is kept apart from the live app:
  - every folder the app writes to is under %LOCALAPPDATA%, which points at a new temporary folder here, as the home
    folder does, so no key is found; the folder is deleted at the end;
  - no outside request leaves the process and no other program is started (`fence`): nothing is fetched, uploaded or
    notified, and no TradingView paste exists;
  - port 8765, the app's own, is refused;
  - every page carries a REPLAY strip and frame, "REPLAY" in its title, and the replay's time (`mark`).

The clock: `Clock` stands in for time.time and datetime.now in the whole process, so it must be installed before any
project module is imported. That is why this file imports them inside functions, and why it is started as a module of
its own and never imported by the app. With --speed 0 the clock stands still between passes and POST /api/replay/next
(header X-GEX-Action: 1) makes the next one: the browser tests step a day that way.
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parents[1]
PORT, APP_PORT = 8770, 8765
MARKETS = {"NQ": ("NDX", "free_nq.json"), "ES": ("SPX", "free_es.json")}
BARS = {"NQF": "NQ", "ESF": "ES", "NDX": "^NDX", "GSPC": "^GSPC"}      # the archive's 1-minute files, by what they hold
FUT_DELAY_S = 600                       # Yahoo's futures bars run about 10 minutes behind (gexsys/basis.py FUT_MAX_AGE)
BAR_DAYS = 6                            # trading days of bars up to the replayed one: the heatmap and Bias look back 5
WHY = "not part of a replay: it was not saved with the day's option chains"
# the app's routes a replay has nothing real to answer with; tests/test_day_replay.py checks the list against the app's own
NOT_HERE = ("/api/briefings", "/api/trackrecord", "/api/pastes", "/api/alpha-ledger", "/api/alpha-pastes", "/api/level-days",
            "/api/trackrecord-occ", "/api/trackrecord-smile", "/api/trackrecord-tradier", "/api/archive", "/api/studies",
            "/api/flow", "/api/quant", "/api/ghosts", "/api/mathcheck", "/api/passcheck", "/api/live-price", "/api/live", "/api/pine", "/api/pine/all",
            "/api/zero-causes", "/api/order-book", "/api/order-book/signed-in", "/api/level-bubbles", "/api/order-flow")
SECRETS = ("TRADIER_KEY", "LSE_KEY", "GH_TOKEN", "GITHUB_TOKEN")


class Clock:
    """The replay's time in unix seconds: it runs at `rate` times real time, stands still while a pass is worked out
    (`hold`), so a pass is stamped with the time the live app made it, and reads real time until `set`."""

    def __init__(self, real: Callable[[], float] = time.time, mono: Callable[[], float] = time.monotonic):
        self.real, self.mono = real, mono
        self.at: Optional[float] = None
        self.since, self.rate, self.running = 0.0, 0.0, False
        self._lock = threading.Lock()

    def now(self) -> float:
        with self._lock:
            return self.real() if self.at is None else self.at + (self.mono() - self.since) * self._rate()

    def _rate(self) -> float:
        return self.rate if self.running else 0.0

    def set(self, t: float) -> None:
        with self._lock:
            self.at, self.since = t, self.mono()

    def follow(self, t: float) -> None:
        """A pass's next answer came at t: the clock is there now, as it was live. Never back (an answer kept from before)."""
        with self._lock:
            if self.at is not None and not self.running and t > self.at:
                self.at = t

    def run(self, on: bool) -> None:
        now = self.now()
        with self._lock:
            self.at, self.since, self.running = now, self.mono(), on

    def state(self) -> tuple[float, float]:
        return self.now(), self._rate()


def install(clock: Clock) -> None:
    """time.time and datetime.now read `clock` in every module imported from here on."""
    import datetime as dt
    real = dt.datetime

    class Kind(type(real)):
        def __instancecheck__(cls, x):               # a datetime made by the standard library is still one
            return isinstance(x, real)

    class ReplayDatetime(real, metaclass=Kind):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(clock.now(), tz)

        @classmethod
        def utcnow(cls):
            return cls.fromtimestamp(clock.now(), dt.timezone.utc).replace(tzinfo=None)

    dt.datetime = ReplayDatetime
    time.time = clock.now


def own_folder(folder: Path, env=os.environ) -> None:
    """Every place the app reads or writes on this PC, moved under `folder`; no key, webhook or GitHub setting stays."""
    for k in list(env):
        if k in SECRETS or k.startswith(("GEX_", "GEXPRO_", "GITHUB_")):
            del env[k]                               # GITHUB_ACTIONS too: a test's made-up day is not Tradier data
    for k in ("LOCALAPPDATA", "APPDATA", "USERPROFILE", "HOME"):
        env[k] = str(folder)
    env.pop("HOMEDRIVE", None)
    env.pop("HOMEPATH", None)


def fence(answer: Callable[[str], bytes]) -> None:
    """No request leaves this process: urlopen is answered by `answer` (which raises for anything not saved), every
    other connection and every other program is refused."""
    import socket

    def refuse(*a, **k):
        raise OSError("replay: nothing outside this computer is asked")

    def no_program(*a, **k):
        raise OSError("replay: no other program is started")

    def urlopen(req, *a, **k):
        return Reply(answer(getattr(req, "full_url", req)))
    urllib.request.urlopen = urlopen
    socket.create_connection = refuse
    socket.getaddrinfo = refuse
    subprocess.Popen = no_program
    subprocess.run = no_program
    os.startfile = no_program


class Reply(io.BytesIO):
    status, headers = 200, {}


class Saved:
    """One saved response as tradier_replay.Opener reads it, (time, body, Date header, status), its body read from the
    file only when it is asked for: a full day is over 100 MB."""
    __slots__ = ("folder", "name", "same_as", "head", "seen")

    def __init__(self, folder: Path, name: str, same_as: Optional[str], head: tuple, seen: Callable[[float], None] = lambda t: None):
        self.folder, self.name, self.same_as, self.head, self.seen = folder, name, same_as, head, seen

    def __len__(self) -> int:
        return 4

    def __getitem__(self, i: int):
        if i != 1:
            return self.head[i]
        from gexsys.providers import tradier_raw
        self.seen(self.head[0].timestamp())
        return tradier_raw.read(self.folder / (self.same_as or self.name))[1]


def saved_day(folder: Path, sym: str, until: str, seen: Callable[[float], None] = lambda t: None) -> tuple[dict, list]:
    """({call: [Saved, ...]}, [the time of each pass]) of one market's saved ET day, up to `until` (HHMMSS ET).
    seen(t): told the time each answer came, as it is read."""
    from datetime import datetime

    from gexsys.providers.tradier_replay import key
    calls, starts = {}, []
    for f in sorted(os.listdir(folder)):
        if not f.endswith(".gz") or f[:6] > until:
            continue
        try:
            with gzip.open(folder / f) as g:
                h = json.loads(g.readline())
        except (OSError, EOFError, ValueError):      # unreadable: skipped, as tradier_replay.load does
            continue
        t = datetime.fromisoformat(h["fetched_at"])
        calls.setdefault(key(h["path"], h["params"]), []).append(
            Saved(folder, f, h.get("same_as"), (t, None, h.get("date"), h.get("status")), seen))
        if h["path"] == "/markets/quotes" and h.get("status") == 200 and h["params"].get("symbols", "").split(",")[0] == sym:
            starts.append(t)
    for v in calls.values():
        v.sort(key=lambda x: x[0])
    return calls, sorted(starts)


def saved_bars(day, folder: Optional[Path]) -> dict:
    """{"NQF": [[t, o, h, l, c, v], ...], ...}: the 1-minute bars of BAR_DAYS trading days up to `day`, from `folder`
    (<day>/<name>-1m.json) or this checkout's copy of the public `archive` branch. A day it does not hold is left out."""
    from gexsys import marketcal
    out: dict = {n: [] for n in BARS}
    d, n = day, 0
    while n < BAR_DAYS:
        if marketcal.is_trading_day(d):
            n += 1
            for name in BARS:
                try:
                    if folder:
                        raw = (folder / d.isoformat() / f"{name}-1m.json").read_bytes()
                    else:
                        raw = subprocess.run(["git", "show", f"origin/archive:days/{d}/{name}-1m.json"], cwd=ROOT,
                                             capture_output=True, check=True, timeout=120).stdout
                    out[name] += json.loads(raw)["bars"]
                except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                    continue
        d = marketcal.previous_trading_day(d)
    return {k: sorted(v) for k, v in out.items()}


class Prices:
    """Yahoo's chart answers from the saved 1-minute bars, never past the replay's clock."""

    def __init__(self, bars: dict, clock: Clock):
        self.bars, self.clock = bars, clock

    def __call__(self, url: str) -> bytes:
        u = urllib.parse.urlsplit(url)
        if u.hostname != "query1.finance.yahoo.com" or "/finance/chart/" not in u.path:
            raise urllib.error.URLError(f"replay: no saved copy of {u.hostname}")
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        return self.chart(urllib.parse.unquote(u.path.rsplit("/", 1)[-1]), q)

    def _series(self, sym: str) -> tuple[list, float]:
        """The bars that were out at the replay's clock: a futures bar after the feed's delay, an index bar at its end."""
        from datetime import datetime, timezone

        from gexsys.basis import yahoo_contract
        now = self.clock.now()
        for name, what in BARS.items():
            fut = name.endswith("F")
            if sym == what or fut and sym in (f"{what}=F", yahoo_contract(what, datetime.fromtimestamp(now, timezone.utc))):
                last = now - 60 - (FUT_DELAY_S if fut else 0)
                return [b for b in self.bars.get(name) or [] if b[0] <= last], now
        return [], now

    def chart(self, sym: str, q: dict) -> bytes:
        from datetime import datetime

        from gexsys.marketcal import NY
        bars, now = self._series(sym)
        if not bars:
            raise urllib.error.URLError(f"replay: no saved price for {sym}")
        # the close before: the last bar ahead of a night or a weekend; futures stop for one hour a day (5 to 6 PM ET)
        gap = 5 * 3600 if sym.startswith("^") else 50 * 60
        prev = next((a[4] for a, b in zip(bars[-2::-1], bars[:0:-1]) if b[0] - a[0] > gap), bars[0][4])
        meta = {"symbol": sym, "regularMarketPrice": bars[-1][4], "regularMarketTime": int(bars[-1][0]) + 60, "chartPreviousClose": prev}
        off = int(datetime.fromtimestamp(bars[-1][0], NY).utcoffset().total_seconds())
        meta["gmtoffset"], daily = off, q.get("interval") == "1d"
        step = {"1m": 60, "5m": 300, "15m": 900}.get(q.get("interval", ""), 60)
        span = q.get("range", "1d")
        days = int(span[:-2]) * 30 if span.endswith("mo") else int(span[:-1] or 1) * 7 / 5
        first = float(q["period1"]) if "period1" in q else now - days * 86400 - 86400
        rows: dict = {}
        for t, o, h, low, c, *v in bars:
            if t < first:
                continue
            # a daily bar is one New York date, stamped with its first minute as Yahoo's is
            at = int(t) if daily else int(t - t % step)
            key = (t + off) // 86400 if daily else at
            r = rows.setdefault(key, [at, o, h, low, c, 0])
            r[2], r[3], r[4], r[5] = max(r[2], h), min(r[3], low), c, r[5] + (v[0] if v else 0)
        at, *cols = list(zip(*rows.values())) or [[]] * 6
        quote = dict(zip(("open", "high", "low", "close", "volume"), map(list, cols)))
        return json.dumps({"chart": {"result": [{"meta": meta, "timestamp": list(at), "indicators": {"quote": [quote]}}]}}).encode()


class NoBackup:
    """The backup estimate's source was not saved with the day, so a refresh Tradier did not answer has nothing."""
    label = "OCC"

    def fetch_snapshot(self, *a, **k):
        from gexsys.providers.base import ProviderUnavailable
        raise ProviderUnavailable("replay: the backup's source was not saved with this day")


class Replay:
    """The day: its passes in order, each run by the app's own market worker at the time the live app made it."""

    def __init__(self, raw: Path, day, start, end, clock: Clock, speed: float, fail: Optional[tuple] = None,
                 every: int = 1):
        from gexsys import config, marketcal
        from gexsys.component import GexComponent
        from gexsys.providers import tradier, tradier_raw
        from gexsys.providers.tradier_replay import Opener, key
        from gexsys.service import MarketWorker

        from .about import data_dir
        self.day, self.clock, self.speed, self.fail = day, clock, speed, fail
        self.lock, self.made, self.passes, self.error = threading.Lock(), 0, [], None
        self.openers, workers, until = {}, {}, end.astimezone(marketcal.NY).strftime("%H%M%S")

        class Worker(MarketWorker):
            def _accept(self, r: dict) -> bool:
                r["pine"] = ""                      # a replay makes no paste: nothing of it can reach a live chart
                return super()._accept(r)

            def health(self) -> dict:
                return dict(super().health(), next_publish_et=None)

        class NoWait:
            def wait(self):
                return None

        class Answers(Opener):
            def __call__(op, req, timeout=None):            # noqa: N805
                if fail and fail[0] <= op.start < fail[1]:
                    raise urllib.error.URLError("replay: Tradier made to fail here (--fail)")
                return super().__call__(req, timeout)

            def forget_far(op, p) -> None:                  # noqa: N805
                """The live app asked for the later expiries every 5 minutes from its own start, not from the replay's:
                a batch it asked for again in this pass is dropped here, so both passes price the same quotes."""
                for sym, d in list(p._far):
                    k = key("/markets/options/chains", {"symbol": sym, "expiration": d, "greeks": "true"})
                    if any(op.start <= x[0] < op.end for x in op.calls.get(k, ())):
                        del p._far[(sym, d)]
        store = tradier_raw.RawStore(data_dir() / "tradier_raw")
        for market, (sym, name) in MARKETS.items():
            folder = raw / sym / f"{day:%Y%m%d}"
            if not folder.is_dir():
                continue
            calls, starts = saved_day(folder, sym, until, clock.follow)
            op = self.openers[market] = Answers(calls, start, end, faithful=True)
            p = tradier.TradierProvider(token="replay", opener=op, limiter=NoWait(), raw=store, yahoo=tradier.yahoo_price)
            p.sleep = lambda s: None
            w = Worker(config.load(ROOT / "configs" / name), provider=tradier.WithFallback(p, NoBackup(), clock=clock.now))
            w.notify_desktop = w.send_webhook = lambda *a, **k: False
            workers[w.key] = w
            nexts = starts[1:] + [end]
            self.passes += [(t, n, w) for t, n in [x for x in zip(starts, nexts) if start <= x[0] <= end][::every]]
        self.passes.sort(key=lambda x: x[0])
        self.gex = GexComponent.from_workers(workers)
        clock.set(start.timestamp())
        clock.rate = speed

    @property
    def done(self) -> bool:
        return self.made >= len(self.passes)

    def next(self, after: Callable[[], object] = lambda: None) -> bool:
        """Make the next pass; False when the day is over."""
        with self.lock:
            if self.done:
                return False
            t, n, w = self.passes[self.made]
            self.made += 1
            self.clock.run(False)
            self.clock.set(max(t.timestamp(), self.clock.now()) if self.speed else t.timestamp())
            op = self.openers[w.cfg.market]
            op.start, op.end, op.seen = t, n, {}
            op.forget_far(w.provider.primary)
            try:
                w.step()
                after()
            finally:
                self.clock.run(True)
            return True

    def play(self, after: Callable[[], object], stop: threading.Event) -> None:
        self.clock.run(True)
        while not self.done and not stop.is_set():
            wait = (self.passes[self.made][0].timestamp() - self.clock.now()) / self.speed
            if wait > 0 and stop.wait(wait):
                return
            try:
                self.next(after)
            except Exception as e:                       # noqa: BLE001 - shown on the strip; the day goes on
                self.error = f"{type(e).__name__}: {e}"
        self.clock.run(False)

    def state(self) -> dict:
        now, rate = self.clock.state()
        return {"replay": self.day.isoformat(), "now": now, "rate": rate, "passes": len(self.passes), "made": self.made,
                "done": self.done, "error": self.error}


def hold_moves(workers: dict, day, snapshots: Path) -> None:
    """The expected move the live app held through this day was priced the evening before (gexsys/session_move.py), and a replay makes no
    calculation of that evening: it takes the ones the live app saved then. Without them it has the engine's own move, as the live app would."""
    from gexsys import marketcal, session_move
    close = marketcal.last_close(marketcal.rth_open_dt(day))
    for key, w in workers.items():
        got = session_move.source(snapshots / key, close, "tradier")
        if got:
            session_move._found[(str(w.store.root / key), close.isoformat(), "tradier")] = got


class Extras:
    """The replay's own routes, the ones it cannot answer, and a test's canned answers for some of those."""
    name = "replay"

    def __init__(self, replay: Replay, after: Callable[[], object], pages: Optional[dict] = None, taken=()):
        self.replay, self.after, self.pages, self.taken = replay, after, pages or {}, set(taken)
        self.stop: Callable[[], object] = lambda: None

    def routes(self) -> dict:
        out = {p: (lambda q: (503, {"status": "unavailable", "why": WHY, "error": WHY})) for p in NOT_HERE if p not in self.taken}
        out.update({p: body if callable(body) else (lambda q, body=body: (200, body)) for p, body in self.pages.items()})
        return dict(out, **{"/api/replay": lambda q: (200, self.replay.state())})

    def actions(self) -> dict:
        def step(q):
            for _ in range(int((q.get("n") or ["1"])[0])):
                if not self.replay.next(self.after):
                    break
            return 200, self.replay.state()

        def stop(q):
            self.stop()
            return 200, self.replay.state()
        return {"/api/replay/next": step, "/api/replay/stop": stop}


def components(replay: Replay, pages: Optional[dict] = None, commit: str = "", notes: Optional[Path] = None) -> list:
    """The app's own components where the day has something real for them."""
    from feeds.component import FeedsComponent
    from gexsys import marketcal

    from .about import AboutComponent, data_dir
    from .auction import Auction
    from .dev import DevComponent
    from .health import HealthComponent
    from .ledger import Ledger
    from .level_watch import LevelWatch
    from .page_errors import PageErrors
    from .server import DASHBOARD
    pages = pages or {}

    def no_folder(p):
        raise OSError("replay: no other program is started")

    class Feeds(FeedsComponent):                         # a test's canned page stands in for a feed that was not saved
        def routes(self) -> dict:
            return {p: fn for p, fn in super().routes().items() if p not in pages}

    gex = replay.gex
    base = data_dir()
    led = Ledger(base / "snapshots", base / "ledger", lambda: [(w.cfg.market, k, "primary") for k, w in gex.workers.items()],
                 clock=replay.clock.now, first_day=replay.day)
    feeds = Feeds(sessions=lambda d: marketcal.sessions_ahead(d, 3)[1:])
    about = AboutComponent(git_fn=lambda *a: commit if a[0] == "rev-parse" else "", opener=no_folder)
    errors = PageErrors(lambda: base / "logs")
    dev = DevComponent(lambda: gex.workers, data_dir, DASHBOARD / "dev", notes or ROOT / "notes")
    watch = LevelWatch(base, lambda: gex.workers, gex.heat, clock=replay.clock.now)          # on the free candles: no live price is saved with a day
    auction = Auction(lambda: gex.workers, gex.heat, lambda: None, clock=replay.clock.now)      # the same: its volume, and no bubbles
    parts = [gex, feeds, about, errors, led, watch, auction, dev]
    taken = {p for c in parts for p in c.routes()}

    class Gex:                                           # the paste's routes answer "not part of a replay"
        name = "gex"

        def routes(self) -> dict:
            return {p: fn for p, fn in gex.routes().items() if p not in NOT_HERE and p not in pages}
    return [Gex(), feeds, about, errors, led, watch, auction, Extras(replay, led.run_once, pages, taken - set(NOT_HERE)), dev,
            HealthComponent([gex, feeds, errors])]


STRIP = """<style>
.replay-strip{position:fixed;inset:0 0 auto 0;height:24px;z-index:9999;display:flex;align-items:center;justify-content:center;gap:12px;background:#7a1fa2;color:#fff;font:600 13px/1 system-ui,sans-serif;font-variant-numeric:tabular-nums}
.replay-frame{position:fixed;inset:0;z-index:9998;border:3px solid #7a1fa2;pointer-events:none}
html:not(.embed) body{padding-top:24px;box-sizing:border-box}html:not(.embed) .term{height:calc(100vh - 24px)}
</style><script>/* a replay (gexpro/day_replay.py): the page's clock is the replay's, and every page says so */
(function(){
  var Real = Date, now = %(now)f, rate = %(rate)f, at = performance.now(), top_ = null;
  try { if(parent !== window && parent.replayNow) top_ = parent; } catch(e) {}
  var ms = window.replayNow = function(){ return top_ ? top_.replayNow() : Math.floor(now * 1000 + (performance.now() - at) * rate); };
  function Replayed(){ var a = arguments; return !new.target ? new Real(ms()).toString() : a.length ? new Real(...a) : new Real(ms()); }
  Replayed.prototype = Real.prototype; Replayed.now = ms; Replayed.parse = Real.parse; Replayed.UTC = Real.UTC;
  window.Date = Replayed;
  var ask = window.fetch;
  window.fetch = function(){ return ask.apply(this, arguments).then(function(r){
    var n = r.headers.get("X-Replay-Now"); if(n){ now = +n; rate = +r.headers.get("X-Replay-Rate"); at = performance.now(); }
    return r; }); };
  if(/[?&]embed=/.test(location.search)) return;
  addEventListener("DOMContentLoaded", function(){
    var s = document.createElement("div"), f = document.createElement("div"); s.className = "replay-strip"; f.className = "replay-frame"; s.id = "replayStrip";
    document.body.append(s, f);
    var tell = function(){
      s.textContent = "REPLAY \\u00b7 " + new Date().toLocaleString("en-US", {timeZone: "America/New_York", weekday: "short", month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit", second: "2-digit"}) + " ET \\u00b7 %(what)s";
      if(document.title.indexOf("REPLAY")) document.title = "REPLAY \\u00b7 " + document.title;
    };
    tell(); setInterval(tell, 250);
    setInterval(function(){ if(!rate) return; try { load(); if(page === "cockpit") loadCockpit(); } catch(e) {} }, 3000);
    /* at 30 times the speed the orders of a second ago (the demo's) would count as half a minute old */
    setInterval(function(){ if(rate > 1) try { if(obBook && obBook.at) obBook.at = Date.now(); if(lbGot[market] && lbGot[market].x) lbGot[market].at = Date.now() - 2500; } catch(e) {} }, 100);
  });
})();
</script>"""


def mark(html: bytes, clock: Clock, what: str) -> bytes:
    """index.html with the replay's clock, strip and frame, ahead of every other script."""
    now, rate = clock.state()
    head = b'<meta charset="utf-8">'
    if html.count(head) != 1:
        raise ValueError("index.html: no single charset line to put the replay's marking after")
    return html.replace(head, head + (STRIP % {"now": now, "rate": rate, "what": what}).encode("utf-8"))


def handler(parts: list, clock: Clock, what: str, dashboard: Optional[Path] = None):
    from . import server
    if dashboard:
        server.DASHBOARD = dashboard

    class Handler(server.make_handler(parts)):
        def end_headers(self):
            now, rate = clock.state()
            self.send_header("X-Replay-Now", f"{now:.3f}")
            self.send_header("X-Replay-Rate", f"{rate:g}")
            super().end_headers()

        def _send(self, code: int, body: bytes, ctype: str, *cache: str):
            if ctype.startswith("text/html"):
                body = mark(body, clock, what)
            return super()._send(code, body, ctype, *cache)

        def do_GET(self):
            if self.path.split("?")[0] == "/sw.js":       # nothing of a replay is kept by the browser
                return self._send(404, b'{"error": "not in a replay"}', "application/json")
            return super().do_GET()
    return Handler


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="gexpro.day_replay", description=__doc__.split("\n\n")[0])
    ap.add_argument("--day", required=True, help="the ET day, YYYY-MM-DD")
    ap.add_argument("--start", help="first pass at or after this ET time, HH:MM (default: 10 minutes before the open)")
    ap.add_argument("--end", help="HH:MM ET (default: 15 minutes after the close)")
    ap.add_argument("--speed", type=float, default=60.0, help="times real time; 0: one pass per POST /api/replay/next")
    ap.add_argument("--every", type=int, default=1, help="make every n-th pass only (a full chain takes about 5 seconds to work out)")
    ap.add_argument("--port", type=int, default=PORT, help="0: any free one")
    ap.add_argument("--fail", help="HH:MM-HH:MM ET: Tradier does not answer then")
    ap.add_argument("--raw", type=Path, help="the saved Tradier responses (default: this PC's tradier_raw folder)")
    ap.add_argument("--bars", type=Path, help="1-minute bars, <day>/<name>-1m.json (default: the archive branch)")
    ap.add_argument("--snapshots", type=Path, help="the calculations saved by the live app, for the expected move of the evening before (default: this PC's)")
    ap.add_argument("--while-asked", action="store_true", help="stop when the input closes: the app that started it has ended (gexpro/dev.py)")
    ap.add_argument("--made-up", action="store_true", help="the day is invented (tools/demo.py): every page says so")
    ap.add_argument("--pages", type=Path, help="tests and the demo: a JSON file {route: answer} for what a replay cannot answer")
    ap.add_argument("--dashboard", type=Path, help="tests only: another copy of the dashboard folder")
    ap.add_argument("--notes", type=Path, help="tests and the demo: the developer dashboard's ideas and looks")
    a = ap.parse_args(argv)
    if a.port == APP_PORT:
        ap.error(f"port {APP_PORT} is the running app's")
    if a.speed < 0 or a.every < 1:
        ap.error("--speed is 0 or more, --every 1 or more")
    here = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "gexsys"
    raw, a.snapshots = a.raw or here / "tradier_raw", a.snapshots or here / "snapshots"
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    clock = Clock()
    install(clock)
    with tempfile.TemporaryDirectory(prefix="intraq-replay-", ignore_cleanup_errors=True) as tmp:
        own_folder(Path(tmp))
        return play(a, raw, commit, clock)


def play(a, raw: Path, commit: str, clock: Clock) -> int:
    from datetime import date, datetime, time as clocktime, timedelta

    from gexsys import marketcal

    from .ledger import Ledger
    from .server import ExclusiveHTTPServer
    day = date.fromisoformat(a.day)
    if not marketcal.is_trading_day(day):
        print(f"{day} was not a trading day", file=sys.stderr)
        return 2
    et = lambda s: datetime.combine(day, clocktime.fromisoformat("0" + s if s[1:2] == ":" else s), marketcal.NY)      # 9:20 as well as 09:20
    start = et(a.start) if a.start else marketcal.rth_open_dt(day) - timedelta(minutes=10)
    end = et(a.end) if a.end else marketcal.rth_close_dt(day) + timedelta(minutes=15)
    prices = Prices(saved_bars(day, a.bars), clock)
    pages = json.loads(a.pages.read_text(encoding="utf-8")) if a.pages else None
    if a.made_up:                                        # the demo: orders and level bubbles, invented as its prices are
        from tests import replay_fixture
        pages = {**(pages or {}), **replay_fixture.level2(clock.now)}
    fence(prices)
    replay = Replay(raw, day, start, end, clock, a.speed, tuple(et(x) for x in a.fail.split("-")) if a.fail else None, a.every)
    if not replay.passes:
        print(f"no saved Tradier pass on {day} between {marketcal.clock(start)} and {marketcal.clock(end)} ET in {raw}", file=sys.stderr)
        return 2
    hold_moves(replay.gex.workers, day, a.snapshots)
    parts = components(replay, pages, commit, a.notes)
    what = "a made-up day, every number is invented" if a.made_up else f"saved data of {day:%a}, {day:%b} {day.day}, not live"
    httpd = ExclusiveHTTPServer(("127.0.0.1", a.port), handler(parts, clock, what, a.dashboard))
    led, extras = (next(p for p in parts if isinstance(p, kind)) for kind in (Ledger, Extras))
    extras.stop = lambda: threading.Thread(target=httpd.shutdown, daemon=True).start()
    stop = threading.Event()
    if a.speed:
        threading.Thread(target=replay.play, args=(led.run_once, stop), daemon=True, name="replay").start()
    if a.while_asked:
        threading.Thread(target=lambda: (sys.stdin.buffer.read(), httpd.shutdown()), daemon=True).start()
    print(f"REPLAY of {day}: {len(replay.passes)} passes, http://127.0.0.1:{httpd.server_address[1]}  (Ctrl+C to stop)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
