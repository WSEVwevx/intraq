"""GEX market workers: background refresh, keep-last-good, and the TradingView paste every 30 minutes.

One worker per config, keyed "<MARKET>-<PROVIDER>" (e.g. NQ-OCC, ES-OCC). The website endpoints that
read them are in gexsys/component.py; the web server itself is the app shell's (gexpro/server.py).
"""
from __future__ import annotations

import json
import logging
import math
import os
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from . import atomic, marketcal, publish, session
from .export import add_tokens
from .alerts import AlertEngine
from .config import MarketConfig, make_provider
from .mapping import futures_price
from .models import to_jsonable
from .pipeline import run_once
from .providers.base import AuthError, ProviderError
from .storage import SnapshotStore
from .why import why_points

log = logging.getLogger("gexsys.service")


class NotifyGate:
    """Ensures one desktop notification per publish slot across all workers."""

    def __init__(self):
        self._lock = threading.Lock()
        self._done: set = set()

    def first(self, slot: datetime) -> bool:
        with self._lock:
            if slot in self._done:
                return False
            self._done.add(slot)
            return True


def _futures_candles(root: Path, market: str, feed: Optional[Callable[[str, float], list]] = None) -> list:
    from .counted import counted_bars             # the 5-minute futures candles this PC keeps, the free source's newest, and its own feed's
    return counted_bars(root, market, datetime.now(timezone.utc), feed=feed)


def _fv(payload: str) -> str:
    """The paste's format version (the fv token; none before version 2)."""
    return next((kv[3:] for kv in payload.split(";") if kv.startswith("fv=")), "1")


def holds_latest(summary: dict, now: datetime) -> bool:
    """True when the shown result already has the newest data the free feed can give: the cash market is shut
    (the delayed quotes stay frozen at the close until the next open) and its quotes are from after the last
    close. A failed retry then changes nothing for the trader, e.g. a source refusing a request in the daily break."""
    try:
        ref = datetime.fromisoformat(summary["ref_time"])
    except (KeyError, TypeError, ValueError):
        return False
    return marketcal.session_state(now) != "RTH" and ref >= marketcal.last_close(now)


AUTH_RETRY_S = 900
# the first calculation of a session waits this long after the bell: NDX options take that long to open (14 Dec 2026,
# 41 s in: every quote of the next day's expiry was still from 8:15 AM ET and half its strikes had no bid)
OPEN_WAIT_S = 40.0
SILENT_OPEN_S = 150.0     # the comparison beside Tradier (silent): after the main levels' first two calculations, not in their way
SILENT_START_S = 10.0     # and after a start of the app: when the first screen has its answers
# the provider keys used before the OCC chain became the only one (2026-11-28): their last result and paste carry
# over once, so a restart (or a hosted run with an older state cache) keeps them
RETIRED_LABELS = ("CBOE",)


def past_bell(now: datetime, s: float, wait: float) -> float:
    """Seconds from `now` to the next calculation, wanted in `s` seconds. The first one of a session comes `wait` seconds after its
    bell: not sooner, on quotes from before it, and not later. On 28 Dec 2026 the night's pace of 30 minutes brought the one of
    9:00:01 back at 9:30:01: NQ stood 175 points off for a minute, and three alerts told of moves that were none."""
    opens = marketcal.rth_open_dt(now.astimezone(marketcal.NY).date())
    bell = (opens - now).total_seconds()
    return bell + wait if marketcal.is_trading_day(opens.date()) and bell + wait > 0 and s >= bell else s


def primary(workers) -> list:
    """The workers that show levels, send alerts and publish: every worker but the silent ones (the OCC + LSE worker
    that runs beside Tradier, notes/prompts/tradier.md step 1). Pages, briefs, the paste and alerts read these."""
    return [w for w in workers if not getattr(w, "silent", False)]


def _fut(p, fo: tuple):
    """An index price in futures by fo = (factor, offset), on the 0.25 tick."""
    return None if p is None else futures_price(p, *fo)


def in_futures(c: dict, fo: tuple) -> dict:
    """A change of session.changes or session.unconfirmed as the pages get it: its prices and its reason's points in futures."""
    out = {k: v for k, v in c.items() if k != "map"}
    if c["what"] != "regime":                         # its two are words
        out.update({x: _fut(c[x], fo) for x in ("frm", "to", "via") if x in c})
    if c.get("why"):
        out["why"] = why_points(c["why"], *fo)
    return out


def moves(steady: list, own) -> list:
    """The day's level moves as every page lists them (/api/all, /api/levels-day): session.changes without the steps of the ETF
    ratio alone, each in futures by own(the mapping saved with it) -> (factor, offset)."""
    return [in_futures(c, own(c["map"])) for c in steady if not session.ratio_step(c)]


class MarketWorker(threading.Thread):
    def __init__(self, cfg: MarketConfig, gate: Optional[NotifyGate] = None, provider=None, silent: bool = False):
        self.cfg = cfg
        self.provider = provider if provider is not None else make_provider(cfg)
        # silent: computes and saves its snapshots (its own folder) but never alerts, publishes or notifies; it keeps
        # the OCC + LSE estimate, the live stream and the smile record alive while Tradier shows the levels
        self.silent = silent
        self.label = getattr(self.provider, "label", cfg.provider.get("name", "?").upper())
        self.key = f"{cfg.market}-{self.label}"
        super().__init__(daemon=True, name=f"worker-{self.key}")
        self.store = SnapshotStore(cfg.storage.get("root", "data/snapshots"), cfg.storage.get("store_raw", False))
        self.alerts = AlertEngine(cfg.alerts)
        self.gate = gate or NotifyGate()
        self.result: Optional[dict] = None
        self.last_success: Optional[float] = None
        self.last_error: Optional[str] = None
        self.failures = 0                 # refreshes in a row that failed
        self.rejected = 0                 # calculations in a row that gave nothing usable while a good one is kept (_accept)
        self.next_run = 0.0
        self.took: deque = deque(maxlen=400)       # seconds of each calculation's parts, a session of them (gexpro/dev.py)
        self._pruned_at = 0.0
        self.feed: Optional[Callable[[str, float], list]] = None       # feed(market, since): this PC's own minutes; set by the component
        self.candles_fn = None if getattr(self.provider, "name", "") == "synthetic" else lambda m: _futures_candles(self.store.root.parent, m, self.feed)   # reaction stats
        self.published: Optional[dict] = None
        self.published_slot: Optional[datetime] = None
        # the first fresh calculation after a start replaces the current slot's paste on this PC: a restart after an
        # update must not leave the older code's paste on the Copy button until the next slot (2 Dec 2026: NQ kept a
        # trimmed 19:00 paste for half an hour). Only the app's running worker (run()), not a hosted build's one step.
        self._republish = False
        self.notify_desktop = publish.notify_desktop
        self.send_webhook = publish.send_webhook
        self._stop = threading.Event()
        root = Path(os.path.expandvars(cfg.storage.get("root", "data/snapshots")))
        self._good_path = root / f"last_good_{self.key}.json"
        self._pub_path = root / f"published_{self.key}.json"
        self._adopt_retired(root)
        self._restore_last_good()
        self._restore_published()

    def _adopt_retired(self, root: Path) -> None:
        """Copy the last result and paste saved under a retired key (NQ-CBOE) to this key, once; the old files stay."""
        for new in (self._good_path, self._pub_path):
            if new.exists():
                continue
            for label in RETIRED_LABELS:
                old = root / new.name.replace(self.key, f"{self.cfg.market}-{label}")
                if old != new and old.exists():
                    try:
                        atomic.write_bytes(new, old.read_bytes())
                    except OSError as e:
                        log.warning("could not carry over %s: %s", old.name, e)
                    break

    def _restore_published(self) -> None:
        """Keep the last scheduled payload across restarts (and across hosted-site runs, which start fresh)."""
        try:
            p = json.loads(self._pub_path.read_text(encoding="utf-8"))
            slot = datetime.strptime(p["slot_et"], "%Y-%m-%d %H:%M").replace(tzinfo=marketcal.NY)
            if not isinstance(p.get("payload"), str):
                return
        except (OSError, ValueError, KeyError, TypeError, AttributeError):    # damaged file: start without it
            return
        self.published, self.published_slot = p, slot

    def _save_published(self) -> None:
        try:
            atomic.write_text(self._pub_path, json.dumps(to_jsonable(self.published)))   # a crash keeps the last payload
        except OSError as e:
            log.warning("could not save published payload for %s: %s", self.key, e)

    def _restore_last_good(self) -> None:
        """Start with the last usable result from a previous run (clearly marked), not an empty page."""
        try:
            r = json.loads(self._good_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(r, dict) or not isinstance(r.get("summary"), dict):    # damaged (stress test F1): start fresh
            return
        r["summary"].setdefault("warnings", []).append("restored from the previous run - waiting for a fresh refresh")
        self.result = r
        self.last_error = "showing the last good result from a previous run"

    def _save_last_good(self, r: dict) -> None:
        try:
            atomic.write_text(self._good_path, json.dumps(to_jsonable(r)))
        except OSError as e:
            log.warning("could not save last good result for %s: %s", self.key, e)

    def _accept(self, r: dict) -> bool:
        """Use a new result unless it is UNAVAILABLE while a usable one exists (free feeds blank out
        overnight).  The kept result's own timestamp shows its age; last_error explains why."""
        new_bad = r["summary"].get("status") == "UNAVAILABLE"
        have_good = self.result is not None and self.result["summary"].get("status") != "UNAVAILABLE"
        if new_bad and have_good:
            why = (r["summary"].get("warnings") or ["unusable data"])[-1]
            kept = self.result["summary"].get("asof", "")[:16].replace("T", " ")
            self.last_error = f"latest data unusable ({why}); keeping the result from {kept} UTC"
            self.rejected += 1
            if self.rejected == 1:
                log.warning("%s: %s", self.key, self.last_error)
            return False
        self.rejected = 0
        self.result = r
        if not new_bad:
            self._save_last_good(r)
        return True

    def _add_session(self, r: dict, now: datetime) -> None:
        """The day's level changes, the open's levels and the reaction stats, on the result and in the paste."""
        if r["summary"].get("status") == "UNAVAILABLE":
            return
        folder = self.store.root / self.key
        since = session.session_start(now)
        every = session.summaries_since(folder, min(since, session.plan_window(now.astimezone(marketcal.NY).date())[0]))
        snaps = [s for s in every if datetime.fromisoformat(s["asof"]) >= since]
        m = (r.get("mapped") or {}).get("mapping") or {}
        f, o = m.get("factor") or 1.0, m.get("offset") or 0.0
        # past levels keep the mapping saved with their own snapshot (the open's: frozen at the open), not the latest
        # ratio, so they don't drift as the basis moves; without a saved one (or no mapping now), the current one
        own = lambda fm: (fm["factor"], fm.get("offset") or 0.0) if m.get("factor") and fm and fm.get("factor") else (f, o)
        fut = lambda p, fo=(f, o): _fut(p, fo)
        opened = session.open_levels(every, now)
        counts = self._stats(folder, now, f, o)
        stats = counts.get("stats") or {}
        steady = session.changes(snaps)
        steps: dict = {}                              # {level: how many of its changes were the ETF ratio alone}
        for c in steady:
            if session.ratio_step(c):
                steps[c["what"]] = steps.get(c["what"], 0) + 1
        op = own(opened["map"]) if opened else None
        r["session"] = {"changes": moves(steady, own), "ratio_steps": steps,
                        "unconfirmed": [in_futures(c, own(c["map"])) for c in session.unconfirmed(snaps)], "since": since.isoformat(),
                        "open": {k: (fut(v, op) if isinstance(v, (int, float)) else v) for k, v in opened.items() if k != "map"} | {"factor": op[0], "offset": op[1]} if opened else None,
                        "stats": stats, "stats_at": counts.get("at"), "stats_since": counts.get("since"),      # unix seconds: when they were made, their first candle
                        "levels": {k: (fut(v) if isinstance(v, (int, float)) else v) for k, v in session.key_levels(r["summary"]).items()}}
        if r.get("pine"):
            r["pine"] = add_tokens(r["pine"], {"O": session.open_token(opened) if opened else "", "fo": session.ratio_token(opened),
                                               "S": session.stats_token(stats), "H": session.history_token(session.prior_levels(folder, now)),
                                               "HO": session.plans_token(session.prior_plans(folder, now)),
                                               "nx": publish.next_token(now, self.cfg.publish),
                                               "HV": self._heavy_token(folder, now) if r["summary"].get("chain") == "tradier" else ""})

    def _heavy_token(self, folder: Path, now: datetime) -> str:
        """The heaviest line of all expirations, as the pages name it (gexsys/heavy.py). A paste without it is still a paste."""
        from . import heavy
        try:
            return heavy.paste_token(folder, now)
        except Exception:
            log.exception("%s: the heaviest line is not in the paste", self.key)
            return ""

    def _stats(self, folder: Path, now: datetime, f: float, o: float) -> dict:
        """The reaction counts on the levels of the last 12 days, made again at most hourly (kept beside the snapshots, so hosted builds
        share them): {"at": when, "since": the first candle they look at, both unix seconds, "stats": session.reaction_stats}, {}
        when they cannot be made: they never cost the calculation its levels. A calculation in another contract's prices than the
        candles' is left out. A file without "since" is from before 29 Dec 2026, when they covered the source's five dates only."""
        from .heatmap import _elsewhere
        cache = self.store.root / f"stats-{self.key}.json"
        try:
            c = json.loads(cache.read_text(encoding="utf-8"))
            if 0 <= now.timestamp() - c["at"] < 3600 and "since" in c:
                return c
        except (OSError, ValueError, KeyError, TypeError):
            pass
        if not self.candles_fn:
            return {}
        try:
            candles = self.candles_fn(self.cfg.market)
            snaps = [s for s in session.summaries_since(folder, now - timedelta(days=12))
                     if not _elsewhere(s.get("futures_map") or {}, datetime.fromisoformat(s["asof"]))]
            first = datetime.fromisoformat(snaps[0]["asof"]).timestamp() if snaps else math.inf
            made = {"at": now.timestamp(), "since": next((c[0] for c in candles[1:] if c[0] >= first), None),
                    "stats": session.reaction_stats(snaps, candles, f, o)}
        except Exception as e:
            log.info("reaction stats: none for %s: %s: %s", self.key, type(e).__name__, e)
            return {}
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(made), encoding="utf-8")
        except OSError:
            pass
        return made

    def run(self) -> None:
        self._republish = not os.environ.get("GITHUB_ACTIONS")
        if self.silent:
            self._stop.wait(SILENT_START_S)
        while not self._stop.is_set():
            try:
                self.step()
            except Exception:      # a bug outside step's own guard must not end the worker: the levels would freeze
                log.exception("worker %s step failed; retrying in 60 s", self.key)
                self.next_run = time.time() + 60
            self._stop.wait(max(1.0, self.next_run - time.time()))

    def _maybe_publish(self, now: datetime) -> None:
        slot = publish.due(self.published_slot, now, self.cfg.publish)
        if slot is None and self.published and self.result and self.result.get("pine")                 and _fv(self.result["pine"]) != _fv(self.published["payload"]):
            slot = self.published_slot        # a new paste format (an update): republish now, not at the next slot
        if slot is None and getattr(self, "_republish", False) and self.published and self.result and self.result.get("pine")                 and self.published_slot == publish.latest_slot(now, self.cfg.publish):
            slot = self.published_slot        # the first calculation since this start: the current slot, now
        if slot is None or not self.result or not self.result.get("pine"):
            return
        # an OCC estimate is pasted like any calculation (owner, 2 Dec 2026: Cboe is gone for good, so every level is
        # an estimate); the paste says so itself (prov=OCC / OCCLSE, zgs=E) and the indicator shows the provider
        s = self.result["mapped"] or self.result["summary"]
        zg = (s.get("zero_gamma") or {}).get("price")
        info = {"slot_et": slot.strftime("%Y-%m-%d %H:%M"), "published_at": now.isoformat(),
                "regime": s.get("regime"), "zero_gamma": zg, "status": s.get("status"), "provider": self.label,
                "space": "futures" if self.result["mapped"] else "options-underlying",
                "counted": (self.result.get("session") or {}).get("stats_at")}          # when the paste's reaction counts were made (unix s)
        self.published = dict(info, payload=self.result["pine"])
        self._republish = bool(getattr(getattr(self, "provider", None), "oi_coming", False))   # half the new open interest: replaced by the next
        self.published_slot = slot
        self._save_published()
        log.info("published %s payload for slot %s", self.key, info["slot_et"])
        pc = self.cfg.publish
        if pc.desktop_notify and self.gate.first(slot):
            self.notify_desktop(f"INTRAQ levels updated ({marketcal.clock(slot)} ET)",
                                "Open http://127.0.0.1:8765, click 'Copy for TradingView', "
                                "paste into the indicator's Levels payload.")
        url = os.environ.get("GEX_PUBLISH_WEBHOOK_URL") or os.environ.get("GEX_ALERT_WEBHOOK_URL")
        if url and pc.webhook_format != "none":
            self.send_webhook(url, publish.webhook_body(pc.webhook_format, self.key, self.result["pine"], info))

    def step(self, now: Optional[datetime] = None) -> None:
        self.stepping = True                      # the window's idle stop waits for a refresh mid-write (gexpro/server.py)
        try:
            self._step(now)
        finally:
            self.stepping = False

    def _step(self, now: Optional[datetime] = None) -> None:
        now = now or datetime.now(timezone.utc)
        started = time.time()
        try:
            took: dict = {}
            r = run_once(self.cfg, self.provider, self.store, None if self.silent else self.alerts, took=took)
            self.took.append({"at": now.isoformat(), **took})
            self._add_session(r, now)
            if time.time() - self._pruned_at > 6 * 3600:      # keep the local snapshot folder small
                self._pruned_at = time.time()
                self.store.prune(self.key)
            if self._accept(r):
                self.last_success, self.last_error, self.failures = time.time(), None, 0
            interval = marketcal.refresh_interval(now, self.cfg.refresh)
            fast = getattr(self.provider, "refresh_s", None)      # Tradier's near tier: every minute in the session
            fast = fast(now) if callable(fast) else None
            if fast:
                interval = min(interval, fast)
            if not self.silent:
                self._maybe_publish(now)
        except AuthError as e:
            # refused (bad key, or a free source blocking us): back off 15 min, the same request, nothing changed;
            # an hour could miss a lifted block until well after the open
            self.last_error, interval = f"REFUSED: {e}", AUTH_RETRY_S
            self.failures += 1
        except Exception as e:     # keep serving last good result; mark it stale via age
            if isinstance(e, ProviderError):         # a source that did not answer: one line, the traceback says no more
                log.warning("refresh failed for %s: %s", self.key, e)
            else:
                log.exception("refresh failed for %s", self.key)
            self.failures += 1
            self.last_error = f"{type(e).__name__}: {e}"
            interval = min(900, 30 * 2 ** min(self.failures, 5))   # connection recovery backoff
        # a refresh every `interval` is counted from the start of this one, a wait after a failure from its end. Counted from
        # the end, "every minute" came 85 s apart (23 Dec 2026) and the half-hour paste began as late as the pass before was long
        base = time.time() if self.failures else started
        due = lambda wait: started + past_bell(now, max(time.time() + 1.0, base + interval) - started, wait)
        if self.silent:                 # its overnight pace is 30 minutes: on 24 Dec 2026 a pass at 9:24 slept until 9:54
            self.next_run = due(SILENT_OPEN_S)
            return
        self.alerts.stale_check(self.key, self.last_success)
        nxt = publish.next_slot(now, self.cfg.publish)
        if nxt is not None:     # wake up for the next publish time even if the cadence is slower
            interval = min(interval, max(5.0, (nxt - now).total_seconds() + 1.0))
        self.next_run = due(OPEN_WAIT_S)

    def health(self) -> dict:
        age = None if self.last_success is None else time.time() - self.last_success
        status = "starting" if self.last_success is None and not self.last_error else (
            "down" if self.last_success is None else (
                "stale" if age > self.cfg.alerts.stale_after_s else ("degraded" if self.last_error else "ok")))
        summ = (self.result or {}).get("summary") or {}
        nxt = publish.next_slot(datetime.now(timezone.utc), self.cfg.publish)
        return {"key": self.key, "market": self.cfg.market, "source": self.cfg.source, "provider": self.label,
                "status": status, "calc_status": summ.get("status"), "age_s": age, "last_error": self.last_error,
                "restored": self.last_success is None and self.result is not None and not (self.failures or self.rejected),     # nothing failed: the first calculation of this start is still running
                "holds_latest": holds_latest(summ, datetime.now(timezone.utc)),
                "consecutive_failures": self.failures,
                "session": marketcal.session_state(datetime.now(timezone.utc)),
                "next_run_in_s": max(0.0, self.next_run - time.time()),
                "published_slot_et": self.published["slot_et"] if self.published else None,
                "next_publish_et": nxt.strftime("%Y-%m-%d %H:%M") if nxt else None}

    def stop(self) -> None:
        self._stop.set()
