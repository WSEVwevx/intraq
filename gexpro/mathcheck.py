"""The math check on the Data health page (local only): every independent recount of tools/check.py, run by the app
itself after each cash close and on request, so no number goes a week without being re-derived (owner, 18 Dec 2026:
"make sure we are doing math checks at least once a week").

Each step is `python tools/check.py --local --only=<step>` in its own process, one after the other, with the app's
environment: check.py's own code decides a pass, a failure or a skip (a skip is never a pass). The steps share only
the raw inputs with the engine (CLAUDE.md, Proof):

  pricing   every pricing formula against finite differences and identities
  math      the OCC + VIX-family levels, from the raw OCC and Yahoo answers (tools/verify_math.py)
  smile     the smile path, LSE rows drawn from a known smile (tools/verify_smile.py synthetic; no LSE call)
  smile-saved  the same on the newest session's LSE trades as this PC saved them (no LSE call either)
  audit     live data, levels and the TradingView paste end to end, NQ and ES
  track     every track-record plan and grade re-derived; the backtest recounted from raw files
  edge      the Edge tests' tables: every real and random level judged again from the raw records
  livevol   the LSE stream's newest saved day recounted
  tradier   the newest Tradier pass recounted (or the newest saved session replayed on today's code)
  greeks    vanna, charm, the charm clock and the reaction counts, from the saved answers, candles and levels
  quant     the Quant tab's panels from this PC's saved Quant files
  heatmap   every Heatmap column against the snapshot it comes from
  ledger    every levels-ledger row against the snapshot it names
  bias      the Daily Bias, live and the last 3 days' snapshots
  gauges    the Cockpit gauges against the page's own code
  ghosts    the Cockpit's sessions before today, from the saved plans and minutes
  zerocauses  what zero gamma hangs on, from the saved answers of its pass
  bands     the level bands, the newest row per market redrawn (or the newest saved session's last pass replayed)
  heavy     the trial of the heavy lines: every closed day counted again, and the rule on made-up days
  holders   who sold a heavy line, from the six funds' own lists as this PC keeps them (no request), and on made-up ones

When (due): outside the cash session and the hour before it, once after each cash close (AFTER_CLOSE later), and again RETRY later when a
step did not finish (no network, a timeout). The last run and a short history are kept in mathcheck.json beside the
snapshots, so a restart shows the last result with its time instead of "not run yet". Never Cboe or Nasdaq: --local.
The steps run with GEX_TRADIER off, so the audit never asks Tradier beside the app's own passes on the one key; a step
that passes TIMEOUT is stopped with every process it started.

Starting a run by hand needs the header X-GEX-Action: 1. A page on another site cannot send it without a CORS
preflight, which this server never answers, so only INTRAQ's own page can start one."""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from gexpro.health import when_et
from gexsys import atomic, marketcal

log = logging.getLogger("gexpro.mathcheck")
ROOT = Path(__file__).resolve().parents[1]
CHECKS = (("Pricing formulas", "pricing"),
          ("Levels (OCC + VIX curve)", "math"),
          ("Smile path (synthetic LSE rows)", "smile"),
          ("Smile path (LSE trades this PC saved)", "smile-saved"),
          ("Live data, levels and the TradingView paste", "audit"),
          ("Track record plans and grades", "track"),
          ("Alpha Ledger (the records as one)", "alpha"),
          ("Edge tests' tables", "edge"),
          ("LSE live stream, newest day", "livevol"),
          ("Tradier pass", "tradier"),
          ("Vanna, charm, charm clock, reaction counts", "greeks"),
          ("Expected move", "em"),
          ("Quant tab", "quant"),
          ("Heatmap columns", "heatmap"),
          ("Every page against the Cockpit", "agree"),
          ("Levels ledger rows", "ledger"),
          ("Daily Bias", "bias"),
          ("Cockpit gauges", "gauges"),
          ("Today against the sessions before", "ghosts"),
          ("What zero gamma hangs on", "zerocauses"),
          ("Level bands", "bands"),
          ("Registered studies (made-up sessions)", "registered"),
          ("Heavy lines' trial", "heavy"),
          ("Who sold a heavy line", "holders"),
          ("Live futures price, newest day", "liveprice"))
TIMEOUT = 900.0                                # one step; the longest took 332 s on 20 Dec 2026 (bands, replayed)
TAIL = 40                                      # output lines kept per check
AFTER_CLOSE = timedelta(minutes=30)            # the close's last passes and saves are done by then
RETRY = timedelta(hours=2)                     # a run with a step that did not finish is tried again this much later
BEFORE_OPEN = timedelta(hours=1)               # no run in the hour before the cash open: the pre-open passes come first
TICK_S = 300                                   # how often the app asks whether a run is due
KEEP_RUNS = 400                                # history kept (a run a trading day: well over a year)
FRESH_H = 8 * 24                               # Data health calls it late after 8 days without a clean run


FOUND = re.compile(r"MISMATCH|DIFF|\bFAIL|AssertionError|[1-9]\d* failed")                              # and how they say that something was wrong
SAID = re.compile(r"ALL MATCH|ALL [A-Z ]*PASS|MISMATCH|DIFFER|NOTHING TO CHECK|\d+ passed, |^SKIP\b")     # how the checks say their result


def verdict(step: str, code: int, out: str) -> tuple[str, str]:
    """(verdict, summary) from check.py's own report of one step: '=== <step>: PASS|FAIL|SKIP'."""
    lines = out.strip().splitlines()
    head = next((i for i, l in enumerate(lines) if l.startswith(f"=== {step}: ")), None)
    if head is None:
        return "did not finish", (lines[-1].strip() if lines else f"exit {code}")
    word = lines[head].split(": ", 1)[1].split(" ", 1)[0]
    body = [l.strip() for l in lines[head + 1:] if l.strip() and not l.startswith(("ALL CHECKS PASS", "FAILED"))]
    # the line that says the result: a warning or a log line may follow it (24 Dec 2026: "Level bands" was summed up by one)
    summary = next((l for l in reversed(body) if SAID.search(l)), body[-1] if body else "")
    if word == "PASS" and code == 0:
        return "all match", summary
    if word == "SKIP" and code == 0:
        return "skipped", summary
    if word == "FAIL":
        # a recount that broke off before it found anything wrong has compared nothing (28 Dec 2026: a website that did not answer in time stood here as "differences")
        if any(l.startswith("Traceback (most recent call last)") for l in body) and not any(FOUND.search(l) for l in body):
            return "did not finish", body[-1]
        return "differences", summary
    return "did not finish", summary or f"exit {code}"


def kill_tree(pid: int) -> None:
    """Stop a step and every process it started (on Windows a killed parent leaves its children running)."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        import signal
        try:
            os.killpg(pid, signal.SIGKILL)
        except OSError:
            pass


def due(now: datetime, last: Optional[dict]) -> bool:
    """A run is due outside the cash session when none finished since the newest close + AFTER_CLOSE, or when the
    last one had a step that did not finish, RETRY after it."""
    if marketcal.session_state(now) == "RTH":
        return False
    d = now.astimezone(marketcal.NY).date()
    if marketcal.is_trading_day(d) and marketcal.rth_open_dt(d) - BEFORE_OPEN <= now < marketcal.rth_open_dt(d):
        return False
    anchor = marketcal.last_close(now - AFTER_CLOSE) + AFTER_CLOSE
    if anchor > now:                                # last_close found no close (never on a real calendar)
        return False
    if not last or not last.get("finished"):
        return True
    fin = datetime.fromisoformat(last["finished"])
    if fin < anchor:
        return True
    incomplete = any(c.get("verdict") == "did not finish" for c in last.get("checks") or [])
    return incomplete and now - fin >= RETRY


class MathCheckComponent:
    name = "mathcheck"

    def __init__(self, run: Optional[Callable] = None, clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 base: Optional[Path] = None):
        self._run = run or self._subprocess
        self.clock = clock
        local = os.environ.get("GITHUB_ACTIONS") != "true"           # the hosted build: no file, no schedule, no row
        self.path = Path(base) / "mathcheck.json" if base and local else None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._said = ""                               # the last fault the loop wrote down
        self.history: list = []
        self.state: dict = {"running": False, "started": None, "finished": None, "seconds": None, "checks": [],
                            "trigger": None}
        self._load()

    # ---------------------------------------------------------------- the kept result
    def _load(self) -> None:
        if not self.path or not self.path.is_file():
            return
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return                                    # an unreadable file: the next run writes a new one
        last = saved.get("last") or {}
        self.state.update({k: last.get(k) for k in ("started", "finished", "seconds", "trigger")}, checks=last.get("checks") or [])
        self.history = list(saved.get("history") or [])[-KEEP_RUNS:]

    def _save(self) -> None:
        if not self.path:
            return
        last = {k: self.state.get(k) for k in ("started", "finished", "seconds", "trigger", "checks")}
        self.history = (self.history + [{"finished": last["finished"], "seconds": last["seconds"], "trigger": last["trigger"],
                                         "verdicts": {c["step"]: c["verdict"] for c in last["checks"]}}])[-KEEP_RUNS:]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic.write_text(self.path, json.dumps({"last": last, "history": self.history}, indent=1))
        except OSError:
            pass                                      # shown for this run anyway; kept again at the next one

    # ---------------------------------------------------------------- running
    @staticmethod
    def _subprocess(args: list[str]) -> tuple[int, str]:
        # GEX_TRADIER off for the steps: the audit then fetches the OCC chains only, never Tradier beside the app's own
        # passes on the one key (the Tradier path is the tradier step's recount, from the saved responses)
        env = dict(os.environ, GEX_TRADIER="0")
        new_group = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        p = subprocess.Popen([sys.executable, *args], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | new_group,
                             start_new_session=not new_group)
        try:
            out, _ = p.communicate(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            kill_tree(p.pid)                          # check.py and the tool it started: nothing left running
            out, _ = p.communicate()
            return -1, f"stopped after {TIMEOUT:.0f} s\n" + out.decode("utf-8", "replace")
        return p.returncode, out.decode("utf-8", "replace")

    def run_all(self) -> None:
        t0 = time.monotonic()
        checks = []
        for label, step in CHECKS:
            args = ["tools/check.py", "--local", f"--only={step}"]
            try:
                code, out = self._run(args)
            except Exception as e:                       # a check that cannot start is a result, not a crash
                code, out = -1, f"{type(e).__name__}: {e}"
            v, line = verdict(step, code, out)
            checks.append({"name": label, "step": step, "command": "python " + " ".join(args), "exit": code,
                           "verdict": v, "summary": line, "tail": out.strip().splitlines()[-TAIL:]})
        self.state.update(finished=self.clock().isoformat(), checks=checks, seconds=round(time.monotonic() - t0, 1))
        self._save()

    def start_run(self, trigger: str = "on request") -> bool:
        """False when a run is already going."""
        if not self._lock.acquire(blocking=False):
            return False
        self.state.update(running=True, started=self.clock().isoformat(), trigger=trigger)
        threading.Thread(target=self._guarded, daemon=True, name="mathcheck").start()
        return True

    def _guarded(self) -> None:
        try:
            self.run_all()
        finally:                                      # the one place a run ends: never a later run's lock
            self.state["running"] = False
            self._lock.release()

    def tick(self) -> bool:
        """Start the after-the-close run when it is due; True when one started."""
        if self.state["running"] or not due(self.clock(), self.state):
            return False
        return self.start_run("after the close")

    def _loop(self) -> None:
        while not self._stop.wait(TICK_S):
            try:
                self.tick()
            except Exception as e:                    # a bad tick waits for the next one, and is written down once
                if repr(e) != self._said:
                    self._said = repr(e)
                    log.exception("tick failed")

    # ---------------------------------------------------------------- component contract
    def routes(self) -> dict:
        return {"/api/mathcheck": lambda q: (200, {**self.state, "schedule": "after every cash close, outside the session"})}

    def actions(self) -> dict:
        """Routes that change something: the server asks for the X-GEX-Action header (module docstring)."""
        return {"/api/mathcheck/run": lambda q: (202 if self.start_run() else 409, self.state)}

    def busy(self) -> bool:
        return bool(self.state["running"])            # the window's idle stop waits for a run to finish

    def start(self) -> None:
        if not self.path:
            return                                    # local only: the hosted build never runs it
        threading.Thread(target=self._loop, daemon=True, name="mathcheck-schedule").start()

    def stop(self) -> None:
        self._stop.set()

    def build_static(self, data, state) -> dict:
        return {}                                    # local only: the hosted site never runs it

    def sources(self) -> list:
        """The Data health row: late after FRESH_H without a clean run; failing when the last run found differences."""
        if not self.path:
            return []
        checks = self.state.get("checks") or []
        bad = [c["step"] for c in checks if c["verdict"] == "differences"]
        unfinished = [c["step"] for c in checks if c["verdict"] == "did not finish"]
        skipped = [c["step"] for c in checks if c["verdict"] == "skipped"]
        clean = next((h["finished"] for h in reversed(self.history)
                      if not any(v in ("differences", "did not finish") for v in h.get("verdicts", {}).values())), None)
        match, new = sum(c["verdict"] == "all match" for c in checks), len(CHECKS) - len(checks)      # a recount written after the last run
        detail = (f"{len(CHECKS)} independent recounts (tools/check.py), run after every cash close and on request; "
                  + (f"last run {when_et(self.state['finished'])}, {self.state['seconds']} s, "
                     + (f"all {match} match" if match == len(checks) else f"{match} of {len(checks)} match")
                     + (f", {new} added since" if new > 0 else "")
                     + (f", skipped (not passed): {', '.join(skipped)}" if skipped else "") if checks else "not run yet"))
        return [{"name": "Math check (independent recounts)", "provider": "this PC: tools/check.py --local",
                 "pages": [], "last_ok": clean, "fresh_h": FRESH_H, "detail": detail,
                 "error": f"differences in {', '.join(bad)}: see Math check below" if bad else None,
                 "note": f"did not finish: {', '.join(unfinished)} (tried again {RETRY.seconds // 3600} h later)" if unfinished else None}]
