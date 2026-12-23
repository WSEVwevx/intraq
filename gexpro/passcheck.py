"""The "Recounted" chip beside the Levels page's as-of time (local only, when Tradier is on). Phase 5 item 1 of the
verify-all report, the owner's yes at STOP 2 (19 Dec 2026).

The newest Tradier pass of each market is recounted by tools/verify_tradier.py in its own process: its own math,
nothing of the engine's, from the raw responses the app saved for that pass, with its fixed tolerances (reference price
exact, walls exact, net within 0.5%, zero gamma within 0.05% of price). The chip names the pass it checked:
"Recounted 10:30 AM ET: match", or "Recount 10:30 AM ET: mismatch, see Data health", whose row has the lines.

When: in the cash session and for AFTER_CLOSE after it (the day's last passes), for a market whose newest saved pass
is not the one recounted last, at most once every EVERY. One recount took about 10 s of CPU (NQ, 19 Dec 2026); after
every 60-second pass both markets would keep a third of a core busy all session, so it runs every 5 minutes (the far
tier's own cycle), one market at a time, below normal priority. verify_tradier.py picks the newest pass itself and
prints which one it recounted; a pass saved before its RULES_SINCE, or none in the session, is a skip (no chip).
The results are kept in passcheck.json beside the snapshots, so a restart shows the last one with its time."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from gexsys import atomic, marketcal

ROOT = Path(__file__).resolve().parents[1]
MARKETS = ("NQ", "ES")
EVERY = timedelta(minutes=5)                   # per market; the far tier's own cycle (gexsys/providers/tradier.py)
AFTER_CLOSE = timedelta(minutes=20)            # the close's last passes are saved by then
TICK_S = 30                                    # how often the app asks whether a recount is due
TIMEOUT = 180.0                                # one recount; about 13 s on 19 Dec 2026
CHECKS = ("reference", "call_wall", "put_wall", "net", "zero_gamma")   # verify_tradier.compare prints these for every pass, and more on newer ones
KEEP = 2000                                    # history rows kept (about 160 a trading day: two weeks)
FRESH_H = 4 * 24                               # Data health calls it late after a long weekend without a recount
LOW = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)


def parse(market: str, code: int, out: str) -> dict:
    """{verdict, pass, checks, summary} from verify_tradier.py's own report for one market. verdict: match (the
    pass and a line for each of CHECKS, all OK, exit 0) | mismatch (any FAIL line) | skipped (no pass to check) | did not finish."""
    lines = out.splitlines()
    for i, line in enumerate(lines):
        if line.startswith(f"SKIP {market}: "):
            return {"verdict": "skipped", "pass": None, "checks": [], "summary": line[len(f"SKIP {market}: "):].strip()}
        if line.startswith(f"FAIL {market} "):
            return {"verdict": "did not finish", "pass": None, "checks": [], "summary": line.strip()}
        if line.startswith(f"{market} pass "):
            try:
                asof = datetime.fromisoformat(line.split()[2]).astimezone(timezone.utc).isoformat()
            except (IndexError, ValueError):
                break
            checks = []
            for c in lines[i + 1:]:
                if not c.startswith(("  OK   ", "  FAIL ")):
                    break
                checks.append(c.strip())
            bad = [c for c in checks if c.startswith("FAIL")]
            if bad:
                return {"verdict": "mismatch", "pass": asof, "checks": checks, "summary": "; ".join(bad)}
            if code == 0 and set(CHECKS) <= {c.split()[1].rstrip(":") for c in checks}:
                return {"verdict": "match", "pass": asof, "checks": checks, "summary": f"{len(checks)} of {len(checks)} within tolerance"}
            return {"verdict": "did not finish", "pass": asof, "checks": checks,
                    "summary": f"{len(checks)} checks printed, at least {len(CHECKS)} expected, exit {code}"}
    tail = [l.strip() for l in lines if l.strip()]
    return {"verdict": "did not finish", "pass": None, "checks": [], "summary": tail[-1] if tail else f"exit {code}"}


def newest(folder: Path) -> Optional[str]:
    """The newest snapshot saved in a market's Tradier folder, as "<day>/<file>" (names sort in time order): only a
    marker that something new was saved; verify_tradier.py decides which pass it recounts."""
    try:
        days = sorted((d for d in os.listdir(folder) if d.isdigit()), reverse=True)
        for day in days:
            names = sorted((f for f in os.listdir(folder / day) if f.endswith(".json") and not f.endswith(".chain.json")),
                           reverse=True)
            if names:
                return f"{day}/{names[0]}"
    except OSError:
        return None
    return None


def in_window(now: datetime) -> bool:
    """The cash session, and AFTER_CLOSE after a close."""
    if marketcal.session_state(now) == "RTH":
        return True
    close = marketcal.last_close(now)
    return close <= now and now - close <= AFTER_CLOSE and close.astimezone(marketcal.NY).date() == now.astimezone(marketcal.NY).date()


class PassCheck:
    name = "passcheck"

    def __init__(self, base: Path, run: Optional[Callable] = None,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.base = Path(base)
        self.path = self.base / "passcheck.json"
        self._run = run or self._subprocess
        self.clock = clock
        self._stop = threading.Event()
        self._busy = threading.Lock()
        self.running: Optional[str] = None
        self.last: dict = {}                       # market -> the newest result
        self.history: list = []
        self._load()

    # ---------------------------------------------------------------- the kept results
    def _load(self) -> None:
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return                                 # none yet, or unreadable: the next recount writes a new file
        self.last = {m: r for m, r in (saved.get("last") or {}).items() if m in MARKETS and isinstance(r, dict)}
        self.history = list(saved.get("history") or [])[-KEEP:]

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic.write_text(self.path, json.dumps({"last": self.last, "history": self.history}, indent=1))
        except OSError:
            pass                                   # shown until a restart anyway; kept again at the next recount

    # ---------------------------------------------------------------- running
    def _subprocess(self, market: str) -> tuple[int, str]:
        args = [sys.executable, str(ROOT / "tools" / "verify_tradier.py"), "--market", market, "--base", str(self.base)]
        p = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             env=dict(os.environ, GEX_TRADIER="0", PYTHONIOENCODING="utf-8"),
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | LOW)
        try:
            out, _ = p.communicate(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            p.kill()                               # it starts no process of its own
            out, _ = p.communicate()
            return -1, f"stopped after {TIMEOUT:.0f} s\n" + out.decode("utf-8", "replace")
        return p.returncode, out.decode("utf-8", "replace")

    def due(self, market: str, now: datetime) -> Optional[str]:
        """The newest snapshot's marker when this market's recount is due, else None."""
        if not in_window(now):
            return None
        mark = newest(self.base / "snapshots" / f"{market}-TRADIER")
        last = self.last.get(market) or {}
        if not mark or mark == last.get("marker"):
            return None
        ran = last.get("ran")
        if ran and now - datetime.fromisoformat(ran) < EVERY:
            return None
        return mark

    def recount(self, market: str, mark: str) -> dict:
        t0 = time.monotonic()
        self.running = market
        try:
            code, out = self._run(market)
        except Exception as e:                     # a recount that cannot start is a result, not a crash
            code, out = -1, f"{type(e).__name__}: {e}"
        finally:
            self.running = None
        r = dict(parse(market, code, out), ran=self.clock().isoformat(), seconds=round(time.monotonic() - t0, 1),
                 marker=mark, exit=code)
        self.last[market] = r
        self.history = (self.history + [{"m": market, "pass": r["pass"], "verdict": r["verdict"], "ran": r["ran"]}])[-KEEP:]
        self._save()
        return r

    def tick(self) -> list:
        """Recount every market that is due, one after the other; the markets recounted."""
        if not self._busy.acquire(blocking=False):
            return []
        try:
            done = []
            for m in MARKETS:
                mark = self.due(m, self.clock())
                if mark:
                    self.recount(m, mark)
                    done.append(m)
            return done
        finally:
            self._busy.release()

    def _loop(self) -> None:
        while not self._stop.wait(TICK_S):
            try:
                self.tick()
            except Exception:                      # a bad tick waits for the next one
                pass

    # ---------------------------------------------------------------- component contract
    def routes(self) -> dict:
        return {"/api/passcheck": lambda q: (200, {"markets": self.last, "running": self.running,
                                                   "every_min": int(EVERY.total_seconds() // 60)})}

    def busy(self) -> bool:
        return self.running is not None            # the window's idle stop waits for a recount to finish

    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True, name="passcheck").start()

    def stop(self) -> None:
        self._stop.set()

    def build_static(self, data, state) -> dict:
        return {}                                  # local only: Tradier data never reaches the hosted site

    def sources(self) -> list:
        """The Data health row: failing on a mismatch; a note when a recount did not finish or had nothing to check (a
        skip is never a pass); last_ok is the newest match, so days without one turn it late after FRESH_H."""
        rows = {m: self.last.get(m) for m in MARKETS}
        bits, bad, notes = [], [], []
        for m, r in rows.items():
            if not r:
                bits.append(f"{m}: not recounted yet")
                continue
            at = _et(r["pass"]) if r.get("pass") else None
            bits.append(f"{m}: {r['verdict']}" + (f", pass of {at} ET" if at else "") + f" (recounted {_et(r['ran'])} ET)")
            if r["verdict"] == "mismatch":
                bad.append(f"{m} pass of {at} ET: {r['summary']}")
            elif r["verdict"] in ("did not finish", "skipped"):
                notes.append(f"{m} {r['verdict']}: {r['summary']}")
        ok = [r["ran"] for r in rows.values() if r and r["verdict"] == "match"]
        ok += [h["ran"] for h in self.history if h.get("verdict") == "match"]       # a skip today keeps the last match
        return [{"name": "Tradier pass recount (the Levels chip)", "provider": "this PC: tools/verify_tradier.py",
                 "pages": ["Levels"], "last_ok": max(ok) if ok else None, "fresh_h": FRESH_H,
                 "detail": (f"the newest Tradier pass of each market recounted by independent code from the saved raw "
                            f"responses, every {int(EVERY.total_seconds() // 60)} minutes in the cash session; "
                            + "; ".join(bits)),
                 "error": "mismatch: " + " | ".join(bad) if bad else None,
                 "note": " | ".join(notes) if notes else None}]


def _et(iso: str) -> str:
    """'Fri 18 Dec 3:59:37 PM' in ET (the PC is Central time: zoneinfo, never the local clock)."""
    t = datetime.fromisoformat(iso).astimezone(marketcal.NY)
    return t.strftime("%a %d %b ") + t.strftime("%I:%M:%S %p").lstrip("0")
