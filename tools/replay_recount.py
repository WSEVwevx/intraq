"""The independent Tradier recount on today's code, from a saved session (owner, 13 Dec 2026: "make sure that tradier
recount passes since it hasn't passed in 5 days").

    python tools/replay_recount.py [--day 20261207] [--every 10 | --at 0920,0931,1030] [--market NQ|ES|both] [--base <folder>]
                                   [--check tradier|greeks]

Without --day: the newest day whose saved responses hold a regular-session pass (tools/check.py runs it so when the
newest live pass is older than the current rules, with --every 1000: the day's first and last pass).

tools/verify_tradier.py recounts the newest session pass the app saved. A pass saved before the last rule change was
made by older code and is never rewritten, so it is a SKIP; after 8 Dec the key was refused for three sessions, so no
pass had been recounted on the current rules. This tool makes passes with the current code from saved responses and
recounts each one:
  1. the saved responses of the day are served back to the real Tradier provider (gexsys/providers/tradier_replay.py:
     nothing is fetched, no key is read, nothing is written to the raw store), failed answers as the HTTP errors they
     were (faithful=True): a pass the live app could not make (its index chain call failed) is "no levels", not a
     mismatch, and a failed ETF call leaves the ETF out on both sides, as the live app did. A pass from before the last rule
     change that lacks an answer today's rules ask for is left out too, and said (24 Dec 2026, 11:43 PM ET: since 27 Dec the
     expiries are counted from Monday's session, and 8 Feb had not been asked for); a newer one that lacks it is a failure;
  2. each chosen pass runs through gexsys.pipeline.run_once, the app's own cycle, into a temporary snapshot store, after the
     saved passes of the 6 minutes before it on the same provider (since 26 Dec 2026): the app holds the expiries over 7
     days out for up to 5 minutes, and prices them with the pass that asked for them. Until then every pass had a new
     provider that asked for everything at once, so a held expiry was never recounted. The walls' hold is met the same way;
  3. tools/verify_tradier.py (its own math, none of the engine's) recounts that snapshot with its fixed tolerances, from the
     answers as the replayed passes asked for them: the provider keeps them in a temporary raw store at the replay's times,
     as the app does (the replay need not ask for a far expiry in the same pass as the live app did, so the PC's own store does
     not say which answer it held). --any-age is right here: the snapshot is the current code's, whatever day it priced.
     --check greeks: tools/verify_greeks.py recounts its vanna, charm and charm clock instead.
Every pass in the regular session is eligible (--night: every pass outside it); --every n takes every n-th, plus the day's last;
--at takes the first pass at or after each ET time instead, in or outside the session. Prints one line per
pass and "ALL MATCH (n passes)" when every recount matches; exit 1 on any mismatch, 2 when nothing could be checked.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gexsys import config as gconfig, marketcal, pipeline  # noqa: E402
from gexsys.providers import tradier, tradier_raw  # noqa: E402
from gexsys.providers.tradier_replay import Opener, key  # noqa: E402
from gexsys.storage import SnapshotStore  # noqa: E402
from tools.verify_tradier import RULES_SINCE  # noqa: E402

MARKETS = {"NQ": ("NDX", "free_nq.json"), "ES": ("SPX", "free_es.json")}
WARM_UP = timedelta(minutes=6)                  # the app asks for a far expiry at least every 5 minutes in the session


class _NoWait:
    def wait(self):
        return None


class Day:
    """One day folder's saved calls: only the headers are read (its answers are up to 3 GB), a pass's own answers when it
    is replayed. starts: [(time, symbols)] of the index quotes answered 200, each a pass's start."""
    def __init__(self, folder: Path):
        self.folder, self.calls, self.starts = folder, {}, []
        for f in sorted(folder.glob("*.gz")):
            try:
                with gzip.open(f) as fh:
                    h = json.loads(fh.readline())
            except Exception:                    # noqa: BLE001 - unreadable: skipped (the archive flags it)
                continue
            t = datetime.fromisoformat(h["fetched_at"])
            self.calls.setdefault(key(h["path"], h["params"]), []).append((t, f.name, h.get("date"), h.get("status")))
            if h["path"] == "/markets/quotes" and h.get("status") == 200:
                self.starts.append((t, h["params"].get("symbols", "")))
        for v in self.calls.values():
            v.sort(key=lambda x: x[0])

    def answers(self, start: datetime, end: datetime) -> dict:
        """What Opener needs to serve a pass from start to end: each call's answers in it, and its newest good one before."""
        out = {}
        for k, v in self.calls.items():
            before = [x for x in v if x[0] < start and x[3] in (None, 200)][-1:]
            out[k] = [(t, self.body(n), d, st) for t, n, d, st in before + [x for x in v if start <= x[0] < end]]
        return out

    def body(self, name: str) -> bytes:
        h, b = tradier_raw.read(self.folder / name)
        return b if b is not None else tradier_raw.read(self.folder / h["same_as"])[1]


class Kept(tradier_raw.RawStore):
    """The answers a replayed pass got, kept as the app keeps them, at the time of the pass (a millisecond apart)."""
    at: datetime

    def save(self, underlying, path, params, status, headers, body, now=None):
        with self._lock:
            t, self.at = self.at, self.at + timedelta(milliseconds=1)
        return super().save(underlying, path, params, status, headers, body, now=t)


def session_day(raw_root: Path, sym: str = "NDX") -> tuple:
    """(day, its saved calls) of the newest day folder with a regular-session pass that Tradier answered, or None. File
    names start with the ET time of the call, so days with no call in session hours are passed over unread."""
    folder = raw_root / sym
    days = sorted((d for d in os.listdir(folder) if d.isdigit()), reverse=True) if folder.is_dir() else []
    for d in days:
        if not any("093000" <= f[:6] <= "160000" for f in os.listdir(folder / d) if f.endswith(".gz")):
            continue
        day = Day(folder / d)
        if any(s.split(",")[0] == sym and marketcal.session_state(t) == "RTH" for t, s in day.starts):
            return d, day
    return None


def passes(starts: list, every: int, night: bool = False) -> list:
    """Every n-th pass start in the regular session (night: outside it), plus the last one."""
    rth = [t for t in starts if (marketcal.session_state(t) == "RTH") != night]
    pick = rth[::max(1, every)]
    if rth and rth[-1] not in pick:
        pick.append(rth[-1])
    return pick


def at_times(starts: list, day: str, times: list) -> list:
    """The first pass at or after each ET time ("0931") of the day; a time after the last pass gives none."""
    pick = []
    for hm in times:
        t = datetime.strptime(day + hm, "%Y%m%d%H%M").replace(tzinfo=marketcal.NY)
        pick += [x for x in starts if x >= t][:1]
    return sorted(set(pick))


def one(market: str, day: Day, t0: datetime, t1: datetime, before: list = (), check: str = "tradier") -> tuple[bool | None, str]:
    """The pass from t0 to the next one's start t1, after the passes [(start, end)] before it on the same provider. (True: ALL
    MATCH, False: a mismatch or a failure, None: nothing to recount, as the app made no levels from this pass live, or as the
    rules since ask for an answer that it had not asked for)."""
    cfg_name, now = MARKETS[market][1], {}
    cfg = gconfig.load(ROOT / "configs" / cfg_name)
    with tempfile.TemporaryDirectory(prefix="replay_recount_") as tmp:
        kept, store = Kept(Path(tmp) / "tradier_raw"), SnapshotStore(str(Path(tmp) / "snapshots"))
        p = tradier.TradierProvider(token="replay", opener=lambda req, timeout=None: now["answers"](req, timeout),
                                    clock=lambda: now["t"].timestamp(), limiter=_NoWait(), raw=kept)
        p.sleep = lambda s: None                    # a retry of a failed call: no wait in a replay
        for a, b in [*before, (t0, t1)]:
            now["t"] = kept.at = a
            now["answers"] = Opener(day.answers(a, b), a, b, faithful=True)
            try:
                pipeline.run_once(cfg, p, store=store, futures_ref=(None, None))   # no futures mapping: none is recounted
            except tradier.ProviderUnavailable as e:  # the live app met the same failed answer: it made no levels either
                if a == t0:
                    return None, f"SKIP no levels: {e}"
            except Exception as e:                    # noqa: BLE001 - a pass that cannot be rebuilt is a failure, shown
                if t0 < RULES_SINCE and str(e).startswith("replay: no saved response"):
                    return None, f"SKIP made by earlier rules, and today's ask for more than was saved then: {e}"
                return False, f"could not rebuild: {type(e).__name__}: {e}"
        out = subprocess.run([sys.executable, str(ROOT / "tools" / f"verify_{check}.py"), "--market", market, "--any-age",
                              *(["--night"] if check == "tradier" else ["--no-app", "--no-counts"]), "--base", tmp], capture_output=True, text=True, encoding="utf-8")
    text = out.stdout.strip()
    if "MATCH" not in text:                                # the recount itself failed (exit code 1, as a mismatch): show why
        text += "\ncould not recount: " + (out.stderr.strip().splitlines() or ["no output"])[-1]
    return out.returncode == 0 and "ALL MATCH" in text, text


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--day", help="ET day folder, YYYYMMDD (default: the newest with a session pass)")
    ap.add_argument("--every", type=int, default=10)
    ap.add_argument("--at", type=lambda v: [f"{int(x):04d}" for x in v.split(",")],
                    help="ET times HHMM, comma-separated: the first pass at or after each, instead of --every")
    ap.add_argument("--market", default="both", choices=("NQ", "ES", "both"))
    ap.add_argument("--base", default=rf"\\localhost\C$\Users\{Path.home().name}\AppData\Local\gexsys")
    ap.add_argument("--night", action="store_true", help="the passes outside the regular session instead (ES: SPXW trades overnight)")
    ap.add_argument("--check", default="tradier", choices=("tradier", "greeks"), help="which recount: tools/verify_<name>.py")
    a = ap.parse_args(argv)
    raw_root = Path(a.base) / "tradier_raw"
    ok_n, bad, none = 0, 0, 0
    for m in (("NQ", "ES") if a.market == "both" else (a.market,)):
        sym = MARKETS[m][0]
        if a.day:
            folder = raw_root / sym / a.day
            if not folder.is_dir():
                print(f"SKIP {m}: no saved responses in {folder}")
                continue
            day, saved = a.day, Day(folder)
        else:
            found = session_day(raw_root, sym)
            if not found:
                print(f"SKIP {m}: no saved session pass in {raw_root / sym}")
                continue
            day, saved = found
        all_starts = [t for t, s in saved.starts if s.split(",")[0] == sym]
        if a.at:
            chosen = at_times(all_starts, day, a.at)
            print(f"{m} {day}: {len(chosen)} of {len(all_starts)} passes")
        else:
            chosen = passes(all_starts, a.every, a.night)
            print(f"{m} {day}: {len(chosen)} of {len(passes(all_starts, 1, a.night))} {'night' if a.night else 'session'} passes")
        ends = dict(zip(all_starts, [*all_starts[1:], datetime.max.replace(tzinfo=timezone.utc)]))
        for t0 in chosen:
            good, text = one(m, saved, t0, ends[t0], [(x, ends[x]) for x in all_starts if t0 - WARM_UP <= x < t0], a.check)
            et = t0.astimezone(marketcal.NY).strftime("%I:%M:%S %p ET").lstrip("0")
            detail = " | ".join(l.strip() for l in text.splitlines() if l.strip().startswith(("OK", "FAIL", "SKIP", "could")))
            print(f"  {'NO PASS ' if good is None else 'MATCH   ' if good else 'MISMATCH'} {et}  {detail}")
            ok_n += good is True
            bad += good is False
            none += good is None
    also = f"; {none} left out, NO PASS says why" if none else ""
    if bad:
        print(f"{bad} MISMATCH(ES), {ok_n} match{also}")
        return 1
    if not ok_n:
        print("NOTHING TO CHECK" + also)
        return 2
    print(f"ALL MATCH ({ok_n} passes{also})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
