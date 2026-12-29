"""The Quant tab's component (notes/prompts/quant.md): gathers the inputs, runs gexsys/quant/ in its own thread once a
minute, and serves /api/quant?market=NQ. Local app only: its inputs include Tradier data, which never leaves this PC,
so the hosted build writes nothing and the page there says "computed on this PC only".

Inputs, per market:
  bars      5-minute futures candles of the contract the levels are in (gexsys/heatmap.contract_bars, Yahoo), fetched
            every BARS_EVERY_S and merged into <root>/quant/contract-bars-<M>.json: every bar seen, as its newest fetch
            has it, so the sample grows day by day. (bars-<M>.json, until 23 Dec 2026, held Yahoo's continuous series
            with its 14 Dec contract change inside a session, and 4 in 10 of its bars as they stood before they were
            complete: no longer read, left as it is)
  sessions  frozen pre-open plans and their grades: the Alpha Ledger's (one plan per session, as every other page shows
            it), else the smile record's session files, else the OCC record's. The Edge lab's bias test keeps the
            smile record it was registered on
  history   Tradier daily NDX / SPX / VIX (gexsys/quant/history.py), refitted with GARCH once per new close
  studies   the Edge tests' saved result (<state>/studies-joined.json; never recomputed here) and the band and pin
            studies' session counts (<state>/bands, <state>/snapshots; counted in their own thread every COUNT_EVERY_S)
  ledger    why this page's wall counts and Alpha Ledger's differ (gexpro/level_days.py counts): from the same plans as `odds`
            and the Edge tests' saved rows; null without the Alpha Ledger
  index     the live index price and its time, from the market's worker; in cash hours its range is sampled each
            pass and kept in <root>/quant/seen-<M>.json (Level odds: which levels the session has touched)
  day       Levels through the day (gexsys/quant/day.py): the levels ledger's day files of the shown worker
            (<root>/ledger/<key>/<d>.jsonl, finished sessions only) and the public archive branch's index 1-minute
            bars (days/<d>/NDX-1m.json, GSPC-1m.json). An archive file is never rewritten, so a day's bars are kept in
            memory once read; the branch is read again, in its own thread (a slow git never holds up the pass), when
            a finished day lacks either index's bars (at most every DAY_FETCH_S) and every DAY_REFRESH_S. The record is
            recomputed only when its inputs change.
  close     "Closes beyond" (gexsys/quant/close_odds.py) from the shown worker's newest pass, held in memory (gexsys/why.py); on
            the hour from 10 AM to 3 PM ET both chances are kept in <root>/registered/close_odds_v17/<M>.jsonl (in the backup) for its test
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from gexsys import atomic, freshness, heatmap, marketcal, session_move, why
from gexsys.bias import rest_of_day
from gexsys.heatmap import kept_bars, merge_bars
from gexsys.helper import here
from gexsys.quant import close_odds, day, desk, edge, garch, odds, options, regime, strategies
from gexsys.quant.history import DailyHistory
from gexsys.service import primary

from . import ledger
from . import catchup
from . import level_days

log = logging.getLogger("gexpro.quant")

DEF_PATH = Path(__file__).resolve().parent.parent / "studies" / "quant" / "v17.json"
EVERY_S = 60
BARS_EVERY_S = 300
INDEX = {"NQ": "NDX", "ES": "SPX"}
VERSION = "quant-v17"
ARCHIVE = "origin/archive"
ARCHIVE_SYM = {"NQ": "NDX", "ES": "GSPC"}     # the archive's index 1-minute files (gexpro/archive.py sym_file)
DAY_FETCH_S = 1800                            # a finished day without bars: read the archive again at most this often
DAY_REFRESH_S = 6 * 3600                      # and in any case this often (the Data health row's freshness)
COUNT_EVERY_S = 6 * 3600


def def_hash() -> Optional[str]:
    try:
        return hashlib.sha256(DEF_PATH.read_bytes()).hexdigest()
    except OSError:
        return None


def definition() -> dict:
    try:
        return json.loads(DEF_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def read_sessions(dirs, market: str) -> tuple[list, Optional[str]]:
    """The first record folder that has session files for this market: (sessions oldest first, folder name)."""
    for d in dirs:
        folder = Path(d) / "sessions"
        files = sorted(folder.glob(f"*_{market}.json")) if folder.is_dir() else []
        out = []
        for f in files:
            try:
                out.append(json.loads(f.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        out = [s for s in out if s.get("plan")]
        if out:
            return sorted(out, key=lambda s: s.get("session") or ""), Path(d).name
    return [], None


def ledger_sessions(rows: list, market: str) -> list:
    """The Alpha Ledger's plans of one market, oldest first: the live ones, and a rebuilt one only while it is the newest
    (the session's own plan is shown; its result is never counted with the live ones)."""
    own = sorted((r for r in rows if r["market"] == market and r.get("plan")), key=lambda r: r["session"])
    return [r for i, r in enumerate(own) if not r.get("rebuilt") or i == len(own) - 1]


class QuantComponent:
    name = "quant"

    def __init__(self, workers: Callable[[], dict], root: Path, record_dirs: list, tradier: Callable[[], object],
                 quiet: Callable[[datetime], bool], local: bool, fetch: Callable = heatmap.contract_bars,
                 state: Optional[Path] = None, lse_dir: Optional[Path] = None,
                 archive: Optional[Callable[[Callable[[str], bool]], dict]] = None, move_dir: Optional[Path] = None,
                 ledger: Optional[Callable[[], list]] = None, call: Callable = here, coming: Optional[Callable[[], list]] = None):
        self.workers = workers
        self.call = call                                 # where the slow counts are made: here, or in another process
        self.root = Path(root)
        self.record_dirs = list(record_dirs)
        self.ledger = ledger                             # the Alpha Ledger's rows (trackrecord/joined.py choose), one a session
        self.coming = coming                             # today's plans until the Tradier record has them (its coming())
        self.move_dir = move_dir                         # the Tradier plans: the session's move the Cockpit shows
        self.local = local
        self.fetch = fetch
        self.history = DailyHistory(self.root, tradier, quiet)
        self.state = Path(state) if state else None      # the app's data folder: studies-joined.json, bands/, snapshots/
        self.counts: dict = {"bands": {}, "pins": {}, "at": None, "error": None}
        self._count_started = -1e18
        self.out: dict = {}
        self.fits: dict = {}                 # symbol -> fit (with the last date it used)
        self.bars_status: dict = {}          # market -> {"ok", "error", "n"}
        self._bars_at: dict = {}
        self._pair: dict = {}                # the NDX-SPX test, keyed by the newest common date
        self._regime_fits: dict = {}         # market -> the HMM fit and its training data's key (one fit a session)
        self.lse_dir = Path(lse_dir) if lse_dir else None      # the LSE stream's saved minutes (default: its own folder)
        self._options: dict = {}             # index -> {"sig": newest saved file, "res": the panel}
        self.options_status: dict = {"ok": None, "error": None, "detail": None}
        self.studies_cached: Optional[dict] = None         # the last studies file read (its strategy rows and time)
        self.pass_status = {"ok": None, "error": None, "seconds": None}
        self.archive = archive or (lambda want: catchup.read_branch(ARCHIVE, want))
        self._arc: dict = {}                 # index symbol -> {day: 1-minute bars}
        self._arc_at = -1e18                 # monotonic time of the last archive read
        self._arc_thread: Optional[threading.Thread] = None
        self.arc_status: dict = {"ok": None, "error": None}
        self._day: dict = {}                 # market -> (input signature, record)
        self._kept: dict = {}                # market -> the last hour whose two chances of a close were kept
        self._unkept: dict = {}              # market -> why the newest hour could not be written
        self._lock = threading.Lock()
        self._stop = threading.Event()

    # ------------------------------------------------------------------ inputs
    def bars_path(self, market: str) -> Path:
        return kept_bars(self.root, market)

    def bars(self, market: str, now: datetime) -> list:
        p = self.bars_path(market)
        try:
            held = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            held = []
        if time.monotonic() - self._bars_at.get(market, -1e9) >= BARS_EVERY_S:
            self._bars_at[market] = time.monotonic()
            st = self.bars_status.setdefault(market, {"ok": None, "error": None})
            try:
                held = merge_bars(held, self.fetch(market, "5m", held, now), now.timestamp())
                p.parent.mkdir(parents=True, exist_ok=True)
                atomic.write_text(p, json.dumps(held, separators=(",", ":")))
                st.update(ok=now.isoformat(), error=None)
            except Exception as e:                     # noqa: BLE001 - kept bars still serve; the row says why
                st["error"] = f"{type(e).__name__}: {e}"[:200]
            st.update(n=len(held), newest=held[-1][0] if held else None)
        return held

    def fit(self, sym: str) -> Optional[dict]:
        closes = self.history.closes(sym)
        if len(closes) < 2:
            return None
        last = closes[-1][0]
        got = self.fits.get(sym)
        if got and got.get("asof") == last:
            return got
        use = closes[-(desk.GARCH_N + 1):]
        r = [math.log(b[1] / a[1]) for a, b in zip(use, use[1:])]
        f = garch.fit(r)
        f.update(symbol=sym, asof=last, close=closes[-1][1])
        self.fits[sym] = f
        return f

    def seen(self, market: str, index_now: Optional[dict], now: datetime) -> Optional[dict]:
        """The index's range sampled in today's cash session so far (a sample per pass), kept on disk so a restart
        keeps it. A price older than odds.STALE_S is not a sample."""
        p = self.root / "quant" / f"seen-{market}.json"
        try:
            held = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            held = None
        today = now.astimezone(marketcal.NY).date()
        price, at = (index_now or {}).get("price"), (index_now or {}).get("asof")
        age = odds.age_s(at, now)
        if not (price and age is not None and age <= odds.STALE_S and marketcal.session_state(now) == "RTH"):
            return held
        if not held or held.get("session") != today.isoformat():
            held = {"session": today.isoformat(), "low": price, "high": price, "since": at, "n": 0}
        held.update(low=min(held["low"], price), high=max(held["high"], price), last=at, n=held.get("n", 0) + 1)
        p.parent.mkdir(parents=True, exist_ok=True)
        atomic.write_text(p, json.dumps(held))
        return held

    def archive_bars(self, want_days: set) -> None:
        """Read the archive's index 1-minute files again when a wanted day has none (at most every DAY_FETCH_S) or
        every DAY_REFRESH_S; the days already held are kept (archive files are never rewritten)."""
        with self._lock:
            held = set.intersection(*(set(self._arc.get(s, {})) for s in ARCHIVE_SYM.values()))
        since = time.monotonic() - self._arc_at
        if not (since >= DAY_REFRESH_S or (want_days - held and since >= DAY_FETCH_S)):
            return
        if self._arc_thread and self._arc_thread.is_alive():
            return
        self._arc_at = time.monotonic()
        self._arc_thread = threading.Thread(target=self._read_archive, daemon=True, name="quant-archive")
        self._arc_thread.start()

    def _read_archive(self) -> None:
        """One archive read: the new days are added to a copy, which replaces the held dict under the lock."""
        try:
            names = tuple(f"/{s}-1m.json" for s in ARCHIVE_SYM.values())
            got = self.archive(lambda f: f.startswith("days/") and f.endswith(names))
            with self._lock:
                new = {s: dict(v) for s, v in self._arc.items()}
            for f, b in got.items():
                sym, d = f.rsplit("/", 1)[1].split("-1m.json")[0], f.split("/")[1]
                if d not in new.get(sym, {}):
                    new.setdefault(sym, {})[d] = json.loads(b).get("bars") or []
            with self._lock:
                self._arc = new
            self.arc_status.update(ok=datetime.now(timezone.utc).isoformat(), error=None)
        except Exception as e:                         # noqa: BLE001 - the days held still serve; the row says why
            self.arc_status["error"] = f"{type(e).__name__}: {e}"[:200]

    def through_day(self, market: str, w, now: datetime) -> dict:
        """Levels through the day from the shown worker's ledger and the archive's index bars, finished sessions only."""
        key = next((k for k, x in self.workers().items() if x is w), None)
        folder = self.root / "ledger" / str(key)
        if not key or not folder.is_dir():
            return {"status": "unavailable", "why": "no levels ledger for this market's shown source yet"}
        done = {}
        for f in sorted(folder.glob("*.jsonl")):
            try:
                d = datetime.strptime(f.stem, "%Y-%m-%d").date()
            except ValueError:
                continue
            if marketcal.is_trading_day(d) and now >= marketcal.rth_close_dt(d):
                done[f.stem] = f
        self.archive_bars(set(done))
        with self._lock:
            bars = self._arc.get(ARCHIVE_SYM[market], {})
        use = {d: f for d, f in done.items() if d in bars}
        sig = tuple((d, f.stat().st_size) for d, f in sorted(use.items()))
        got = self._day.get(market)
        if not got or got[0] != sig:
            rec = day.record([{"day": d, "rows": ledger.read_rows(f), "bars": bars[d]} for d, f in sorted(use.items())],
                             market)
            got = (sig, rec)
            self._day[market] = got
        return dict(got[1], source=key.split("-", 1)[-1], waiting=sorted(set(done) - set(use)))

    def keep_close(self, market: str, o: dict, now: datetime) -> None:
        """The first pass of an hour with both chances of a close beyond each level, one row a line (close_odds.row). A file that cannot
        be written costs the test an hour, never the page: the next pass tries again, Data health says it."""
        at = close_odds.slot(now)
        row = close_odds.row(o, at) if at and self._kept.get(market) != at else None
        if not row:
            return
        p = self.root / "registered" / "close_odds_v17" / f"{market}.jsonl"
        try:
            if not any(r.get("slot") == row["slot"] for r in ledger.read_rows(p)):      # a restart within the hour keeps the first
                p.parent.mkdir(parents=True, exist_ok=True)
                with p.open("a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps(row, separators=(",", ":")) + "\n")
        except OSError as e:
            self._unkept[market] = f"{market}'s chances of {marketcal.clock(at)} ET could not be saved for the test ({type(e).__name__})"
            return
        self._kept[market] = at
        self._unkept.pop(market, None)

    def recount(self) -> None:
        """The band and pin studies' sessions (slow: every snapshot is read), in their own thread."""
        try:
            b, p = (self.call(f"gexsys.quant.edge:{what}", self.state) for what in ("band_sessions", "pin_sessions"))
            self.counts.update(bands=b, pins=p, at=datetime.now(timezone.utc).isoformat(), error=None)
        except Exception as e:                         # noqa: BLE001 - the rows say why
            self.counts["error"] = f"{type(e).__name__}: {e}"[:200]

    def studies(self) -> Optional[dict]:
        if not self.state:
            return None
        if time.monotonic() - self._count_started >= COUNT_EVERY_S:
            self._count_started = time.monotonic()
            threading.Thread(target=self.recount, daemon=True, name="quant-counts").start()
        for name in ("studies-joined.json", "studies-joined-public.json"):      # the second on a PC without a Tradier key
            try:
                return json.loads((self.state / name).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
        return None

    def pair(self) -> Optional[dict]:
        """The NDX-SPX Engle-Granger test on the Tradier daily closes, recomputed only when a new close arrives."""
        a, b = self.history.closes("NDX"), self.history.closes("SPX")
        if not a or not b:
            return None
        key = (a[-1][0], b[-1][0], len(a), len(b))
        if self._pair.get("key") != key:
            try:
                res = strategies.engle_granger(a, b)
            except (ValueError, ZeroDivisionError) as e:
                res = {"status": "unavailable", "why": f"the test failed: {type(e).__name__}: {e}"[:200]}
            self._pair = {"key": key, "res": res}
        return self._pair["res"]

    def options(self, market: str) -> dict:
        """The Options panel from the newest Tradier chain pass the app saved, with LSE's trades before its quotes;
        recomputed only when a newer file is saved. Local only: both sources stay on this PC."""
        from gexsys.providers import lse, lse_stream
        from gexsys.providers.common import risk_free_rate
        u = INDEX[market]
        raw = self.root / "tradier_raw"
        try:
            days = sorted((p for p in (raw / u).glob("2*") if p.is_dir()), reverse=True)
            sig = (days[0].name, max((f.name for f in days[0].glob("*.gz")), default="")) if days else None
            if sig and self._options.get(u, {}).get("sig") == sig:
                return self._options[u]["res"]
            c = options.newest_chain(raw, u) if sig else None
            if not c:
                res = {"status": "unavailable", "why": f"no saved Tradier {u} option chain on this PC yet"}
            else:
                res = options.panel(c["chains"], c["expiration"], c["spot"], c["spot_at"], u, risk_free_rate(),
                                    fetched_at=datetime.fromisoformat(c["fetched_at"]))
                if res["status"] == "ok":
                    t0 = datetime.fromisoformat(res["quotes_at"])
                    day = t0.astimezone(marketcal.NY).date().isoformat()
                    ticks = lse_stream.replay(self.lse_dir or lse.default_cache_dir(), day, until=t0)
                    res = options.panel(c["chains"], c["expiration"], c["spot"], c["spot_at"], u, risk_free_rate(), ticks,
                                        fetched_at=datetime.fromisoformat(c["fetched_at"]))
                    res["lse"]["day"] = day
                    res["lse"]["contracts"] = len(ticks)
                res["chain_saved_at"], res["spot_note"] = c["fetched_at"], c.get("spot_note")
            # rows and an index price were there: that worked, also when the quotes make no panel, as at night they may not (the row says why)
            read = c and c["spot"] and c["chains"].get(c["expiration"])
            self.options_status.update(ok=datetime.now(timezone.utc).isoformat() if read else self.options_status["ok"], error=None if read else res["why"])
        except (OSError, ValueError, KeyError, ZeroDivisionError) as e:
            res, sig = {"status": "unavailable", "why": f"the options panel failed: {type(e).__name__}: {e}"[:200]}, None
            self.options_status["error"] = res["why"]
        self._options[u] = {"sig": sig, "res": res}             # a newer saved file starts it again
        return res

    def edge_lab(self, market: str, sessions: list) -> dict:
        from gexpro import rules                        # the trial registry's count (studies/rules/tries.json)
        d = definition().get("edge")
        if not d:
            return {"status": "unavailable", "why": "no Edge lab definition"}
        self.studies_cached = self.studies()
        out = edge.system_signals(market, sessions, self.studies_cached, self.counts["bands"], self.counts["pins"], d,
                                  rules.tries())
        out["strategies"] = edge.strategy_rows(self.studies_cached, market, self.pair())
        out["studies_at"] = (self.studies_cached or {}).get("computed_at")
        out["studies_series"] = ((self.studies_cached or {}).get("series") or {}).get("name")
        for r in out["rows"]:
            if r["key"] in ("band_width", "pin"):
                r["counted_at"] = self.counts["at"]
                if self.counts["error"] or not self.counts["at"]:
                    r.update(status="unavailable", verdict="unavailable",
                             why=self.counts["error"] or "not counted yet (a thread counts them after the start)")
        return out

    # ------------------------------------------------------------------ the pass
    def move(self, market: str, sessions: list, record: Optional[str], now: datetime, index_now: Optional[dict]) -> Optional[dict]:
        """The session's move against the one expected move the Cockpit shows (gexsys/session_move.py), saved with the Tradier
        plan from 24 Dec 2026; without such a plan of the same session, the record's own. On 23 Dec Quant said 287 and the
        Cockpit 313 for the same day."""
        plans = read_sessions([self.move_dir] if self.move_dir else [], market)[0] + [s for s in sessions if s.get("coming")]
        held = [dict(s, plan=dict(p, ref=p["em_anchor"])) for s in plans
                if (p := s["plan"]).get("em_def") == session_move.DEF and p.get("em_anchor")]      # from the last close, never the plan's 9:20 price
        if held and held[-1]["session"] >= max((s.get("session") or "" for s in sessions), default=""):
            sessions, record = held, "one move"
        got = desk.session_move(sessions, now, index_now)
        return dict(got, record=record) if got else None

    def ledger_counts(self, rows: list, market: str, before: Optional[str]) -> dict:
        """The walls' counts of Alpha Ledger, of this page and of the Edge tests, and what lies between them. From this pass's own
        plans, so it always fits the record shown beside it; without the Edge tests' part while their rows are being made."""
        hours = level_days.study_rows(self.state, self.studies_cached) if self.state else None
        return level_days.counts(level_days.build([r for r in rows if r["market"] == market], hours=hours), market, before)

    def compute(self, market: str, w, now: datetime, rows: list = ()) -> dict:
        bars = self.bars(market, now)
        registered, own = read_sessions(self.record_dirs, market)
        sessions, record = ledger_sessions(list(rows), market), "alpha"
        if not sessions:
            sessions, record = registered, own
        s = ((getattr(w, "result", None) or {}).get("summary") or {}) if w else {}
        index_now = {"price": s.get("ref_price"), "asof": s.get("ref_time") or s.get("asof")} if s.get("ref_price") else None
        left = rest_of_day(s, now.astimezone(marketcal.NY).date())     # 1 sigma to today's close, index points
        rest = {"points": left, "price": s.get("ref_price"), "asof": s.get("asof")} if left else None
        o = odds.level_odds(sessions, now, index_now, self.seen(market, index_now, now), rest)
        o = close_odds.add(o, why.latest(next((k for k, x in self.workers().items() if x is w), "")), now)
        self.keep_close(market, o, now)
        sym = INDEX[market]
        f = self.fit(sym)
        vol = desk.vol_desk(sessions, bars, now, index_now, f, f.get("close") if f else None,
                            self.history.closes("VIX"), self.history.closes("SPX"))
        lab = self.edge_lab(market, registered)
        return {"status": "ok", "market": market, "version": VERSION, "def_sha256": def_hash(),
                "asof": now.isoformat(), "record": record, "index": sym, "vol": vol,
                "move": self.move(market, sessions, record, now, index_now),
                "odds": dict(o, source=sessions[-1].get("source") if sessions else None),
                "ledger": self.ledger_counts(rows, market, o.get("session")) if record == "alpha" else None,
                "day": self.through_day(market, w, now),
                "edge": dict(lab, record=own),
                "regime": regime.regime(bars, self._regime_fits.setdefault(market, {})),
                "options": self.options(market),
                "history": self.history.summary()}

    def with_today(self, rows: list) -> list:
        """The ledger's rows and, from the open until the record writes them down about half an hour later, today's plans: the page
        showed the session before until about 10:05 AM ET, in the busiest half hour (29 Dec 2026)."""
        have = {(r["session"], r["market"]) for r in rows if r.get("plan")}
        return [dict(s, source="tradier", rebuilt=False, coming=True) for s in (self.coming() if self.coming else [])
                if (s["session"], s["market"]) not in have] + list(rows)

    def tick(self, now: Optional[datetime] = None) -> None:
        now = now or datetime.now(timezone.utc)
        t0 = time.thread_time()                        # this pass only: process_time counted every thread of the app
        try:
            self.history.refresh(now)
        except Exception as e:                         # noqa: BLE001
            self.history.error = f"{type(e).__name__}: {e}"[:200]
        try:
            rows = self.with_today(self.ledger() if self.ledger else [])
            for w in primary(list(self.workers().values())):
                m = w.cfg.market
                if m in INDEX:
                    got = self.compute(m, w, now, rows)
                    with self._lock:
                        self.out[m] = got
            self.pass_status.update(ok=now.isoformat(), error=None)
        except Exception as e:                         # noqa: BLE001 - the next pass retries; the row says why
            log.exception("quant pass failed")
            self.pass_status["error"] = f"{type(e).__name__}: {e}"[:200]
        self.pass_status["seconds"] = round(time.thread_time() - t0, 3)

    # ------------------------------------------------------------------ component
    def routes(self) -> dict:
        return {"/api/quant": self._get}

    def _get(self, q):
        m = ((q.get("market") or ["NQ"])[0] or "NQ").upper()
        if not self.local:
            return 200, {"status": "unavailable", "why": "computed on this PC only"}
        with self._lock:
            got = self.out.get(m)
        if not got:
            return 200, {"status": "unavailable", "market": m, "why": "the first pass has not run yet (once a minute)"}
        return 200, got

    def start(self) -> None:
        if not self.local:
            return

        def loop():
            while not self._stop.wait(5 if not self.out else EVERY_S):
                try:
                    self.tick()
                except Exception:                      # noqa: BLE001 - the loop must outlive any error
                    log.exception("quant loop")
        threading.Thread(target=loop, daemon=True, name="quant").start()

    def stop(self) -> None:
        self._stop.set()

    def build_static(self, data, state) -> dict:
        return {}                                      # Tradier data never leaves this PC: no hosted file

    def sources(self) -> list:
        if not self.local:
            return []
        h = self.history.summary()
        hist = "; ".join(f"{k} {v['n']} days to {v['last']}" for k, v in h.items() if v["n"]) or "nothing yet"
        rows = [{"name": "Quant: daily index history", "provider": "Tradier /markets/history (your key, this PC only)",
                 "pages": ["quant"], "last_ok": self.history.last_ok, "error": self.history.error, "fresh_h": 96,
                 "detail": hist + ". Fetched after each close, only the days not held yet; GARCH and the variance "
                                  "premium use it"}]
        for m, st in sorted(self.bars_status.items()):
            old = freshness.stopped(st.get("newest"), st.get("ok"), 300)
            rows.append({"name": f"Quant: {m} 5-minute bars", "provider": "Yahoo Finance (delayed), kept on this PC",
                         "pages": ["quant"], "last_ok": st.get("ok"), "error": st.get("error"), "fresh_h": 1} | old
                        | {"detail": "; ".join(x for x in (old.get("detail"), f"{st.get('n', 0)} bars kept; every 5 minutes, the levels' contract's own") if x)})
        got = {u: v["res"] for u, v in self._options.items()}
        et = lambda s: (lambda t: f"{t:%b} {t.day} {marketcal.clock(t)} ET")(datetime.fromisoformat(s).astimezone(marketcal.NY)) if s else "-"
        det = "; ".join(f"{u} chain saved {et(r.get('chain_saved_at'))}, quotes {et(r['quotes_at'])}, "
                        f"LSE trades on {r['lse']['matched']} of {r['lse']['of']} strikes" if r.get("status") == "ok"
                        else f"{u}: {r.get('why')}" for u, r in sorted(got.items())) or "not run yet"
        none = "; ".join(f"no panel for {u} from its newest chain: {r.get('why')}" for u, r in sorted(got.items()) if r.get("status") != "ok")
        rows.append({"name": "Quant: options panel", "provider": "saved Tradier chain passes + LSE stream minutes (this PC only)",
                     "pages": ["quant"], "last_ok": self.options_status["ok"], "error": self.options_status["error"], "note": none or None,
                     "fresh_h": 96, "detail": det + ". Read from what the app already saved: no extra call"})
        with self._lock:
            held = {s: sorted(b) for s, b in self._arc.items() if b}
        rows.append({"name": "Quant: index 1-minute bars", "provider": "the public archive branch (Yahoo, delayed; "
                     "written by the hosted build after each close)", "pages": ["quant"],
                     "last_ok": self.arc_status["ok"], "error": self.arc_status["error"], "fresh_h": 7,
                     "detail": ("; ".join(f"{s} {len(d)} sessions to {d[-1]}" for s, d in sorted(held.items()))
                                or "nothing read yet") + ". Levels through the day reads them; read again every 6 h"})
        rows.append({"name": "Quant: calculation pass", "provider": "this PC", "pages": ["quant"],
                     "last_ok": self.pass_status["ok"], "error": self.pass_status["error"], "fresh_h": 0.1,
                     "note": "; ".join(self._unkept.values()) or None,
                     "detail": f"once a minute; last pass {self.pass_status['seconds']} s of CPU"})
        return rows
