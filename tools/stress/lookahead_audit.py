"""Stress test D4: look-ahead and survivorship audit of the public track record (git branch track-record).

  python tools/stress/lookahead_audit.py

Every graded number must come from data timestamped before the 09:30 ET open it is graded against, no session
may disappear after the fact, and nothing may be rewritten once graded. Checks, per session file:
  L1  plan.asof (the data time of the snapshot) is before that session's 09:30 ET open
  L2  plan.frozen_at is at or after plan.asof (rebuilt plans: frozen later, but from pre-open data only)
  L3  graded_at is after that session's close (the grade could not have been known earlier)
  L4  the outcome's open, high, low, close are a coherent bar (low <= open, close <= high)
  L5  the 9:30 paste's data time (ts) is before the open and its bt mark names the same session
  L6  the 1-minute record starts at 09:30, matches the graded index open and ends at or before the close
The OCC estimate's public record (occ/ in the same branch, trackrecord/occ_series.py OccPublicRecord) passes L1-L6 and
S1-S3 the same way, and, for occ/ only:
  L2b a plan frozen after its session's open + FREEZE_AFTER + LIVE_WINDOW (trackrecord) is labelled rebuilt
The Tradier record (this PC; its copy in the PRIVATE repo's branch track-record-tradier, read from a temporary bare
clone, never fetched into this repo; SKIP when it cannot be read) passes L1-L6, L2b and S1-S3 the same way, except
that a late plan from a cloud capture GitHub received within the live window is live, and:
  L2c a live plan from a cloud capture has a seal whose upload time is not before its data time and is within the
      live window (trackrecord/tradier_series.py sealed_in_time)
Survivorship:
  S1  every trading day from the first recorded session to the last has a file for NQ and ES
      (graded, missed or no_prices: never silently absent)
  S2  git history: once a session file says "graded", no later commit changes its plan or outcome
  S3  history.csv has exactly the sessions the files have, with the same status
History archive (git branch archive, gexpro/archive.py):
  A1  append-only: between consecutive commits, files are only added (never changed, renamed or deleted)
  A2  every day folder's manifest lists exactly its files, with matching SHA-256 and size
  A3  each day's open snapshot is timestamped before that day's 09:30 ET, its close snapshot at or before the close,
      and its calendar copy was fetched before 09:30 ET
Study replays (gexpro/reaction_lab.py):
  L7  every session the level-reaction study replays reads only plan, paste and 1-minute files that pass L1, L5 and L6
  L8  the splits study (gexpro/splits.py) reads only archive days that pass A2 and A3 (calendar copy and 09:30
      snapshot both before the open); its other inputs are the L7 sessions and vol closes of the previous trading day
  L9  the rule tester (gexpro/rules.py) reads only archive bar days that pass A2 and A3, and every out-of-sample
      session's parameters are recomputed here from the sessions dated strictly before it: they must match
  L16 the bias study (gexpro/bias_study.py, studies/bias/v1.json) reads only archive days that pass A2 and A3 and OCC
      record sessions that pass L1-L6 and S2; each replayed bias equals its recorded plan, and its snapshot is before
      the open
  L12 the flow test (gexpro/flow_study.py, this PC only): each saved 11:00 pass starts at or after the open and ends,
      with its data time, at or before 11:00 AM ET; trades count only before 11:00 and only against a quote fetched at
      or before them (gexsys/flow.py classify; tests/test_flow.py)
  L11 the Edge lab strategies (gexsys/quant/strategies.py) read only the L9 sessions; every trade's entry and side
      come out the same when every bar from its entry bar on is replaced by noise (the entry bar's open kept), and
      the variance-premium call reads only the previous trading day's bars
The levels ledger (gexpro/ledger.py; this PC's folder, SKIP without one):
  L13 every row's calculation is timed at or before its slot and within the slot's age limit; its day is the slot's
      ledger day and the slot is one of that day's paste slots; a file holds one row per slot, in its own folder and
      day; a row without a calculation says why; a row written more than LATE_AFTER after its slot is marked rebuilt;
      a day's .gz copy holds exactly the day file's bytes; a row the private repo's capture wrote (writer "cloud",
      gexpro/cloud_capture.py) carries its proof of time, GitHub's upload time, at or after the time it was written
  L14 the private copy (branch ledger of the private repo, read from a temporary bare clone; SKIP when it cannot be
      read): commits only add files, never change or delete one
  L15 the hosted OCC estimate's rows on the public archive branch (ledger/{M}-OCC/{day}.jsonl.gz): each file is named
      for its key and day and passes every L13 rule (A1 already holds the branch append-only)
  L17 Levels through the day (gexsys/quant/day.py, the Quant tab) reads only ledger days with no L13 violation and
      archive bar days with no A2 or A3 violation, and each half-hour's chance and count are unchanged when every row
      after it is removed and every bar from it on has its prices scaled by 1.37 (only the outcome may use them)
The trial of the heavy lines (gexpro/heavy_trial.py, this PC only; before its first closed day, on the newest saved days):
  L20 at random minutes of a day, every first visit that had begun by then, heavy or ordinary, is the same (minute, line, price, move, side,
      share, name; its end and its trade when they were over) when every later calculation and minute is taken away
The futures mapping (gexsys/basis.py, the roll-week fix of 20 Dec 2026):
  L19 on the archive's last 10 days (NQ=F / ^NDX, ES=F / ^GSPC 1-minute bars served for every futures symbol), at
      every half hour of the session and 30 minutes after the close, the measured basis and the futures-implied
      price come out the same when every bar after that time has its prices scaled (futures by 1.37, the index by
      1.21, so their ratio changes too); the contract is
      marketcal.chart_contract's, which reads the calendar only
Tolerance: zero violations.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import subprocess
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gexsys import marketcal  # noqa: E402
from gexpro import archive  # noqa: E402

NY = marketcal.NY
BR = __import__("os").environ.get("GEXPRO_AUDIT_BRANCH", "origin/track-record")


def git(*a) -> str:
    return subprocess.run(["git", *a], capture_output=True, text=True, encoding="utf-8").stdout


def show(path: str, rev: str = BR) -> str:
    return git("show", f"{rev}:{path}")


def main() -> int:
    git("fetch", "-q", "--no-write-fetch-head", "origin", "track-record")
    files = git("ls-tree", "-r", "--name-only", BR).split()
    sessions, pastes, minutes, bad = audit_track(files, "")
    occ, occ_pastes, occ_minutes, occ_bad = audit_track(files, "occ/", late_needs_rebuilt=True)
    bad += occ_bad
    days = sorted({s["session"] for s in sessions.values()})
    bad += audit_archive()
    bad += audit_replay(bad)
    bad += audit_splits(bad)
    bad += audit_bias_study(bad)
    bad += audit_rules(bad)
    bad += audit_weekend_move()
    bad += audit_strategies(bad)
    bad += audit_tradier()
    bad += audit_flow()
    bad += audit_ledger()
    bad += audit_day(bad)
    bad += audit_slots(bad)
    bad += audit_heavy()
    bad += audit_mapping(bad)
    bad += audit_ledger_copy()
    print(f"sessions {len(sessions)}, pastes {len(pastes)}, minute records {len(minutes)}, days {days[0]} to {days[-1]}")
    occ_days = sorted({s["session"] for s in occ.values()})
    print(f"occ: sessions {len(occ)}, pastes {len(occ_pastes)}, minute records {len(occ_minutes)}"
          + (f", days {occ_days[0]} to {occ_days[-1]}" if occ_days else " (not written yet)"))
    print(f"violations: {len(bad)} (tolerance 0)")
    for b in bad:
        print("  " + b)
    return 1 if bad else 0


def late_freeze(d: date, frozen_at: datetime) -> bool:
    """L2b: frozen after the session's open + FREEZE_AFTER + LIVE_WINDOW (the OCC record's live window)."""
    from trackrecord.smile_series import late
    return late(d, frozen_at.isoformat())


def audit_flow(folder: Path | None = None) -> list[str]:
    """L12, the flow test's saved 11:00 passes (this PC only; SKIP without them): each starts at or after its
    session's open and ends, with its data time, at or before 11:00 AM ET; a session's flow result uses that pass."""
    from gexpro.flow_study import CUTOFF
    import os as _os
    folder = folder or Path(_os.environ.get("LOCALAPPDATA") or Path.home()) / "gexsys" / "flow"
    passes = sorted((folder / "pass").glob("*.json")) if (folder / "pass").is_dir() else []
    if not passes:
        print("flow: SKIP (no saved 11:00 pass on this PC yet)")
        return []
    bad, n = [], 0
    for f in passes:
        p = json.loads(f.read_text(encoding="utf-8"))
        if not p.get("start"):
            continue                                    # excluded before any pass was chosen: nothing read
        n += 1
        d = date.fromisoformat(p["session"])
        cut, open_ = datetime.combine(d, CUTOFF, marketcal.NY), marketcal.rth_open_dt(d)
        s, e = datetime.fromisoformat(p["start"]), datetime.fromisoformat(p["end"])
        a = datetime.fromisoformat(p["asof"]) if p.get("asof") else s
        # the data time is the pass's own clock, taken just before its first response (flow_study.saved_asof: < 30 s)
        if s < open_ or e > cut or a > cut or a < open_ or a < s - timedelta(seconds=30):
            bad.append(f"L12 {f.name}: pass {p['start']} to {p['end']}, data time {p.get('asof')}, outside the open to 11:00")
        r = folder / f.name
        if r.exists() and json.loads(r.read_text(encoding="utf-8")).get("asof") not in (None, p.get("asof")):
            bad.append(f"L12 {r.name}: its result does not use its saved pass")
    print(f"flow: {n} saved 11:00 pass(es) checked")
    return bad


def audit_ledger(folder: Path | None = None) -> list[str]:
    """L13 on this PC's ledger folder (SKIP without one)."""
    import gzip
    import os as _os
    from gexpro import ledger
    folder = folder or Path(_os.environ.get("LOCALAPPDATA") or Path.home()) / "gexsys" / "ledger"
    files = sorted(folder.glob("*-*/*.jsonl")) if folder.is_dir() else []
    if not files:
        print("ledger: SKIP (no ledger on this PC yet)")
        return []
    bad, n, cut = [], 0, 0
    for f in files:
        key, day = f.parent.name, f.stem
        seen: set = set()
        try:
            due = {s.isoformat() for s in ledger.slots(date.fromisoformat(day))}
        except ValueError:
            bad.append(f"L13 {key}/{f.name}: not a day file")
            continue
        for i, line in enumerate(f.read_bytes().split(b"\n")):
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except ValueError:
                cut += 1                  # a line cut by a crash: kept (never rewritten), holds no row; counted below
                continue
            n += 1
            try:
                bad += _ledger_row(r, key, day, due, seen, ledger)
            except (KeyError, TypeError, ValueError, AttributeError) as e:
                bad.append(f"L13 {key}/{day} line {i + 1}: not a valid row ({type(e).__name__}: {e})")
        gz = f.with_name(f.name + ".gz")
        if gz.exists() and gzip.decompress(gz.read_bytes()) != f.read_bytes():
            bad.append(f"L13 {key}/{gz.name}: differs from its day file")
    print(f"ledger: {len(files)} day files, {n} rows checked" + (f", {cut} damaged line(s) kept, no row in them" if cut else ""))
    return bad


def _ledger_row(r: dict, key: str, day: str, due: set, seen: set, ledger) -> list[str]:
    """L13 on one row."""
    bad = []
    where = f"L13 {key}/{day} {r.get('slot')}"
    slot = datetime.fromisoformat(r["slot"])
    if r["slot"] in seen:
        bad.append(f"{where}: a second row for the slot")
    seen.add(r["slot"])
    if f"{r.get('market')}-{r.get('source')}" != key or r.get("day") != day:
        bad.append(f"{where}: in the wrong file")
    if ledger.ledger_day(slot).isoformat() != day or slot.isoformat() not in due:
        bad.append(f"{where}: not a paste slot of ledger day {day}")
    c = r.get("calc")
    if c:
        asof = datetime.fromisoformat(c["asof"])
        if asof > slot:
            bad.append(f"{where}: calculation {c['asof']} is after the slot")
        elif slot - asof > ledger.age_limit(slot, r.get("writer", "pc"), c.get("capture")):
            bad.append(f"{where}: calculation {c['asof']} is older than the slot's age limit")
    elif not r.get("why"):
        bad.append(f"{where}: no calculation and no reason")
    if datetime.fromisoformat(r["written_at"]) - slot > ledger.LATE_AFTER and not r.get("rebuilt"):
        bad.append(f"{where}: written {r['written_at']} but not marked rebuilt")
    if r.get("writer") == "cloud":
        up = (r.get("proof") or {}).get("uploaded_at")
        if not up:
            bad.append(f"{where}: a cloud row without its proof of time")
        elif datetime.fromisoformat(up) < datetime.fromisoformat(r["written_at"]):
            bad.append(f"{where}: uploaded {up}, before it was written")
    return bad


def audit_day(bad: list[str], folder: Path | None = None) -> list[str]:
    """L17 on this PC's ledger folder (the one L13 reads; SKIP without one) and the archive's index 1-minute bars."""
    import os as _os
    from datetime import timezone
    from gexpro import catchup, ledger
    from gexpro.quant import ARCHIVE, ARCHIVE_SYM
    from gexsys.quant import day, trials
    folder = folder or Path(_os.environ.get("LOCALAPPDATA") or Path.home()) / "gexsys" / "ledger"
    keys = sorted(p for p in folder.glob("*-*") if p.is_dir() and p.name.split("-")[0] in ARCHIVE_SYM) \
        if folder.is_dir() else []
    if not keys:
        print("levels through the day: SKIP (no ledger on this PC yet)")
        return []
    names = tuple(f"/{s}-1m.json" for s in ARCHIVE_SYM.values())
    arc = catchup.read_branch(ARCHIVE, lambda f: f.startswith("days/") and f.endswith(names))
    now = datetime.now(timezone.utc)
    out, n_days, n_slots = [], 0, 0
    for sym in ARCHIVE_SYM.values():                         # the measured clock of v17's test: only earlier sessions move it
        shapes = {f.split("/")[1]: g for f, b in arc.items() if f.endswith(f"/{sym}-1m.json")
                  and (g := trials.shape([x for x in json.loads(b)["bars"] if None not in x[:5]], date.fromisoformat(f.split("/")[1])))}
        for d in shapes:
            later = {x: (px, [q * (j + 1) for j, q in enumerate(sq)]) if x >= d else (px, sq) for x, (px, sq) in shapes.items()}
            if trials.clock(later, d) != trials.clock(shapes, d):
                out.append(f"L17 {sym} {d}: the day's clock changed when its own and later days changed")
    for k in keys:
        m = k.name.split("-")[0]
        for f in sorted(k.glob("*.jsonl")):
            try:
                d = date.fromisoformat(f.stem)
            except ValueError:
                continue
            raw = arc.get(f"days/{f.stem}/{ARCHIVE_SYM[m]}-1m.json")
            if raw is None or not marketcal.is_trading_day(d) or now < marketcal.rth_close_dt(d):
                continue
            n_days += 1
            out += [f"L17 levels through the day read {k.name}/{f.stem}, which failed: {b}" for b in bad
                    if (b.startswith("L13") and f"{k.name}/{f.stem}" in b) or (b.startswith(("A2", "A3")) and f.stem in b)]
            rows, bars = ledger.read_rows(f), json.loads(raw)["bars"]
            full = {x["slot"]: x for x in day.record([{"day": f.stem, "rows": rows, "bars": bars}], m).get("slots") or []}
            for t in day.touch_slots(d):
                lab = t.astimezone(NY).strftime("%H:%M")
                if lab not in full:
                    continue
                n_slots += 1
                cut_rows = [r for r in rows if datetime.fromisoformat(r["slot"]) <= t]
                cut_bars = [b for b in bars if b[0] < t.timestamp()] + \
                    [[b[0], *(x * 1.37 for x in b[1:5]), 0] for b in bars if b[0] >= t.timestamp()]
                got = {x["slot"]: x for x in day.record([{"day": f.stem, "rows": cut_rows, "bars": cut_bars}], m)
                       .get("slots") or []}.get(lab)
                if not got or got["n"] != full[lab]["n"] or got["model"] != full[lab]["model"]:
                    out.append(f"L17 {k.name}/{f.stem} {lab}: the chance changed when later rows and bars changed")
    print(f"levels through the day: {n_days} ledger day(s) and {n_slots} half-hour(s) read, {len(out)} with a violation")
    return out


def audit_slots(bad: list[str], folder: Path | None = None, sessions: list[dict] | None = None) -> list[str]:
    """L18 Backtesting at any half-hour (gexpro/slot_study.py): what a session's test from a half-hour reads (the
    levels, the price, the move, the range traded so far) is unchanged when every bar from that half-hour on is scaled
    and every later ledger row is dropped; so are the prices that level_overshoot watches (gexpro/registered.py). A ledger day
    that failed L13 is named."""
    import os as _os
    from gexpro import ledger, studies
    from gexpro import registered as G
    from gexpro import reaction_lab as L
    from gexpro import slot_study as SL
    folder = folder or Path(_os.environ.get("LOCALAPPDATA") or Path.home()) / "gexsys" / "ledger"
    if not folder.is_dir():
        print("half-hour backtests: SKIP (no ledger on this PC yet)")
        return []
    sessions = L.load(files=studies.record_files("tradier")) if sessions is None else sessions
    out, n = [], 0
    for s in sessions:
        d = date.fromisoformat(s["session"])
        key = f"{s['market']}-TRADIER/{s['session']}"
        rows = ledger.read_rows(folder / f"{key}.jsonl")
        out += [f"L18 half-hour backtests read {key}, which failed: {b}" for b in bad if b.startswith("L13") and key in b]
        watched = lambda x, r: G.lo_prices([[b[0], *(v / x["ratio"] for v in b[1:])] for b in x["bars"]], minute, r["calc"], x["em"] / x["ratio"])
        for t in SL.slot_times(d, 30):
            minute = int((t - marketcal.rth_open_dt(d)).total_seconds() // 60)
            at = [r for r in rows if r.get("slot") and datetime.fromisoformat(r["slot"]) == t]
            full, _ = SL.slot_input(s, at[0] if at else None, minute)
            if full is None:
                continue
            n, seen = n + 1, watched(s, at[0])
            cut_rows = [r for r in rows if r.get("slot") and datetime.fromisoformat(r["slot"]) <= t]
            cut = dict(s, bars=[b if b[0] < minute else [b[0], *(x * 1.37 for x in b[1:])] for b in s["bars"]])
            at = [r for r in cut_rows if datetime.fromisoformat(r["slot"]) == t]
            got, _ = SL.slot_input(cut, at[0] if at else None, minute)
            same = got is not None and all(got[k] == full[k] for k in ("levels", "open", "em", "reached", "open_930")) and watched(cut, at[0]) == seen
            if not same:
                out.append(f"L18 {key} {SL.label(t)}: the test's inputs changed when later bars and rows changed")
    print(f"half-hour backtests: {n} session half-hour(s) read, {len(out)} with a violation")
    return out


def audit_heavy(root: Path | None = None, archived=None, days: int = 6, cuts: int = 4) -> list[str]:
    """L20 The trial of the heavy lines: what it had said by a minute does not change with what came after it."""
    import os as _os
    import random
    from gexpro import heavy_trial as T
    from gexsys import heavy
    root = root or Path(_os.environ.get("LOCALAPPDATA") or Path.home()) / "gexsys"
    if not (root / "snapshots" / "NQ-TRADIER").is_dir():
        print("heavy lines: SKIP (no saved calculations on this PC)")
        return []
    closed = {d["day"]: d for d in T.closed(root)}
    todo = [date.fromisoformat(d) for d in sorted(closed)[-days:]]
    d = datetime.now(marketcal.NY).date()
    while not closed and len(todo) < 3:
        d = marketcal.previous_trading_day(d)
        todo.append(d)
    out, n, rng = [], 0, random.Random(20)
    for d in todo:
        minutes = (archived or T.archived)(d)
        for m in T.MARKETS:
            bars, folder, mine = minutes.get(m) or [], root / "snapshots" / f"{m}-TRADIER", closed.get(d.isoformat())
            used = set(mine["markets"][m]["calculations"]) if mine else None
            read = lambda until=None: [c for c in heavy.day(folder, d, until, stamped=bool(mine))[0] if used is None or c[0] in used]
            full = T.count(bars, read(), m) if bars else None
            # when a visit's end could be known: a cut one only from the next minute there is
            end = lambda v: float("inf") if v["end"] is None else next((x[0] for x in bars if x[0] > v["end"]), float("inf")) if v["ended"] == "cut" else v["end"]
            for t in (b[0] for b in rng.sample(bars, min(cuts, len(bars)))):
                n, got = n + 1, T.count([x for x in bars if x[0] <= t], read(datetime.fromtimestamp(t, timezone.utc)), m)
                for kind in ("heavy", "ordinary"):
                    then = []
                    for v in (v for v in full[kind] if v["at"] <= t):
                        if end(v) > t:
                            v = {k: x for k, x in dict(v, ended=None, end=None).items() if k not in ("far", "trade")}
                        elif "trade" in v and v["trade"]["in"] is not None and (v["trade"]["out"] or float("inf")) > t:
                            v = {k: x for k, x in v.items() if k != "trade"}
                        then.append(v)
                    if len(got[kind]) != len(then) or any({k: x[k] for k in v} != v for x, v in zip(got[kind], then)):
                        out.append(f"L20 {d} {m} at {datetime.fromtimestamp(t, marketcal.NY):%I:%M %p} ET: a first visit ({kind}) changed when what came after was taken away")
    print(f"heavy lines: {len(todo)} day(s), {n} random minutes, {len(out)} with a violation")
    return out


def audit_ledger_copy() -> list[str]:
    """L14: the ledger's copy in the private repo only ever gains files."""
    import shutil
    import tempfile
    from gexpro.tradier_archive import REPO
    tmp = tempfile.mkdtemp(prefix="ledger-audit-")
    try:
        r = subprocess.run(["git", "clone", "-q", "--bare", "--single-branch", "-b", "ledger",
                            f"https://github.com/{REPO}.git", tmp], capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            print(f"ledger copy: SKIP (the private branch ledger could not be read: "
                  f"{(r.stderr.strip().splitlines() or ['no message'])[-1][:120]})")
            return []
        g = lambda *a: subprocess.run(["git", "-C", tmp, *a], capture_output=True, text=True, encoding="utf-8").stdout
        revs = g("rev-list", "--reverse", "ledger").split()
        bad = []
        for a, b in zip(revs, revs[1:]):
            bad += [f"L14 {b[:8]}: {v}" for v in archive.append_only_violations(g("diff", "--no-renames", "--name-status", a, b))]
        print(f"ledger copy: {len(revs)} commits, {len(g('ls-tree', '-r', '--name-only', 'ledger').split())} files")
        return bad
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def audit_tradier() -> list[str]:
    """The Tradier record's copy in the private repo: L1-L6, L2b, L2c, S1-S3."""
    import shutil
    import tempfile
    from gexpro.record_backup import BRANCH
    from gexpro.tradier_archive import REPO
    tmp = tempfile.mkdtemp(prefix="tradier-audit-")
    try:
        r = subprocess.run(["git", "clone", "-q", "--bare", "--single-branch", "-b", BRANCH,
                            f"https://github.com/{REPO}.git", tmp], capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            print(f"tradier: SKIP (the private branch {BRANCH} could not be read: "
                  f"{(r.stderr.strip().splitlines() or ['no message'])[-1][:120]})")
            return []
        g = lambda *a: subprocess.run(["git", "-C", tmp, *a], capture_output=True, text=True, encoding="utf-8").stdout
        files = g("ls-tree", "-r", "--name-only", BRANCH).split()
        sessions, pastes, minutes, bad = audit_track(files, "", late_needs_rebuilt=True, src=(g, BRANCH), sealed=True)
        days = sorted({s["session"] for s in sessions.values()})
        print(f"tradier: sessions {len(sessions)}, pastes {len(pastes)}, minute records {len(minutes)}"
              + (f", days {days[0]} to {days[-1]}" if days else " (not written yet)"))
        return bad
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def audit_track(files: list[str], prefix: str, late_needs_rebuilt: bool = False, src=None,
                sealed: bool = False) -> tuple[dict, dict, dict, list[str]]:
    """L1-L6 and S1-S3 on one record: the main one (prefix "") or the OCC estimate's (prefix "occ/"); src = (git
    function, branch) for another repository (the Tradier record); sealed: a timely cloud seal makes a late plan live
    (L2b) and is checked (L2c)."""
    from trackrecord.tradier_series import sealed_in_time
    git_, br = src or (git, BR)
    show = lambda path, rev=br: git_("show", f"{rev}:{path}")
    rel = lambda f: f[len(prefix):]
    sessions = {f: json.loads(show(f)) for f in files if f.startswith(prefix + "sessions/")}
    pastes = {f: show(f).strip() for f in files if f.startswith(prefix + "pastes/")}
    minutes = {f: json.loads(show(f)) for f in files if f.startswith(prefix + "minutes/")}
    bad: list[str] = []
    if not sessions:
        return sessions, pastes, minutes, bad
    for f, s in sorted(sessions.items()):
        d = date.fromisoformat(s["session"])
        o = datetime.combine(d, time(9, 30), NY)
        c = datetime.combine(d, marketcal.rth_close(d), NY)
        p, out = s.get("plan") or {}, s.get("outcome") or {}
        if p:
            asof = datetime.fromisoformat(p["asof"])
            if asof >= o:
                bad.append(f"L1 {f}: data {asof.isoformat()} is not before the open {o.isoformat()}")
            if datetime.fromisoformat(p["frozen_at"]) < asof:
                bad.append(f"L2 {f}: frozen before its own data time")
            timely = sealed and sealed_in_time(d, p.get("cloud_seal"))
            if late_needs_rebuilt and late_freeze(d, datetime.fromisoformat(p["frozen_at"])) and not p.get("rebuilt") \
                    and not timely:
                bad.append(f"L2b {f}: frozen at {p['frozen_at']}, after the live window, but not labelled rebuilt")
            if sealed and p.get("frozen_from") == "cloud" and not p.get("rebuilt"):
                seal = p.get("cloud_seal") or {}
                up = seal.get("uploaded_at")
                if not up or datetime.fromisoformat(up) < asof or (late_freeze(d, datetime.fromisoformat(p["frozen_at"]))
                                                                    and not timely):
                    bad.append(f"L2c {f}: a live cloud plan without a timely seal ({seal or 'none'})")
        if s.get("status") == "graded":
            if datetime.fromisoformat(s["graded_at"]) <= c:
                bad.append(f"L3 {f}: graded at {s['graded_at']}, before the close {c.isoformat()}")
            if not (out["low"] <= min(out["open"], out["close"]) and max(out["open"], out["close"]) <= out["high"]):
                bad.append(f"L4 {f}: incoherent bar {out}")
    for f, text in pastes.items():
        day = rel(f).split("/")[1][:10]
        tok = dict(t.split("=", 1) for t in text.split(";") if "=" in t)
        o = datetime.combine(date.fromisoformat(day), time(9, 30), NY)
        ts = datetime.fromtimestamp(int(tok.get("ts", "0")) / 1000, NY)
        if ts >= o:
            bad.append(f"L5 {f}: paste data {ts.isoformat()} is not before the open")
        if tok.get("bt") != day.replace("-", ""):
            bad.append(f"L5 {f}: bt={tok.get('bt')} does not name {day}")
    for f, r in minutes.items():
        sf = f"{prefix}sessions/{r['session']}_{r['market']}.json"
        s = sessions.get(sf) or {}
        d = date.fromisoformat(r["session"])
        close_min = (marketcal.rth_close(d).hour * 60 + marketcal.rth_close(d).minute) - 570
        if not r["bars"] or r["bars"][0][0] != 0:
            bad.append(f"L6 {f}: does not start at 09:30")
        if r["bars"] and r["bars"][-1][0] >= close_min:
            bad.append(f"L6 {f}: runs past the close")
        if (s.get("outcome") or {}).get("open") != r.get("index_open"):
            bad.append(f"L6 {f}: index open {r.get('index_open')} differs from the graded open {(s.get('outcome') or {}).get('open')}")
    # S1: no trading day silently absent
    days = sorted({s["session"] for s in sessions.values()})
    d, last = date.fromisoformat(days[0]), date.fromisoformat(days[-1])
    while d <= last:
        if marketcal.is_trading_day(d):
            for m in ("NQ", "ES"):
                if f"{prefix}sessions/{d.isoformat()}_{m}.json" not in sessions:
                    bad.append(f"S1 {prefix}{d} {m}: no session file (neither graded nor marked missed)")
        d += timedelta(days=1)
    # S2: nothing rewritten after grading
    for f in sorted(sessions):
        revs = git_("log", "--format=%H", "--reverse", br, "--", f).split()
        graded = None
        for rev in revs:
            try:
                s = json.loads(show(f, rev))
            except ValueError:
                continue
            if graded is None and s.get("status") == "graded":
                graded = (s.get("plan"), s.get("outcome"))
            elif graded is not None and (s.get("plan"), s.get("outcome")) != graded:
                bad.append(f"S2 {f}: plan or outcome changed after grading (commit {rev[:8]})")
    # S3: the permanent table agrees with the files
    rows = {(r["session"], r["market"]): r["status"] for r in csv.DictReader(io.StringIO(show(prefix + "history.csv")))}
    files_ = {(s["session"], s["market"]): s["status"] for s in sessions.values()}
    if rows != files_:
        diff = sorted(set(rows.items()) ^ set(files_.items()))
        bad.append(f"S3 {prefix}history.csv and the session files differ: {diff[:6]}")
    return sessions, pastes, minutes, bad


def audit_replay(bad: list[str]) -> list[str]:
    """L7: the study's inputs are exactly files this audit checked, and none of them has a violation."""
    from gexpro import catchup, reaction_lab
    out = []
    for s in reaction_lab.load(BR, files=catchup.read_branch(BR)):
        name = f"{s['session']}_{s['market']}"
        used = [f"sessions/{name}.json", f"minutes/{name}.json"] + ([f"pastes/{name}.txt"] if s["has_paste"] else [])
        out += [f"L7 replay of {name} reads {f}, which failed: {b}" for f in used for b in bad if f in b]
    print(f"replay: {len({b.split()[3] for b in out})} of the study's sessions read a file with a violation")
    return out


def audit_splits(bad: list[str]) -> list[str]:
    """L8: no archive day the splits study reads has an A2 or A3 violation."""
    from gexpro import splits
    cals, shares = splits.read_archive()
    used = sorted(set(cals) | {d for v in shares.values() for d in v})
    out = [f"L8 splits read {d}, which failed: {b}" for d in used for b in bad if b.startswith(("A2", "A3")) and d in b]
    print(f"splits: {len(used)} archive day(s) read, {len(out)} with a violation")
    return out


def audit_bias_study(bad: list[str]) -> list[str]:
    """L16: the bias study's archive days and OCC record sessions are clean, and its replays match the record."""
    from gexpro import bias_study
    try:
        res = bias_study.run(*bias_study.read_inputs())
    except ValueError as e:                              # a replay that differs from the recorded plan
        return [f"L16 bias study: {e}"]
    used = bias_study.days_read(res)
    out = [f"L16 bias study read {d}, which failed: {b}" for d in used for b in bad
           if (b.startswith(("A2", "A3")) or (b.startswith(("L1", "L2", "L3", "L4", "L5", "L6", "S2")) and "occ/" in b))
           and d in b]
    print(f"bias study: {len(used)} archive day(s) and {sum(v['sessions'] for v in res['markets'].values())} sessions "
          f"read, {len(out)} with a violation")
    return out


def audit_rules(bad: list[str]) -> list[str]:
    """L9: the rule tester's archive days are clean, and each out-of-sample choice uses earlier sessions only."""
    from gexpro import catchup, reaction_lab, rules
    d, lab = rules.definition()[0], reaction_lab.definition()[0]["rules"]
    fees = d["units"]["fees_round_turn_usd"]
    sessions = rules.join(reaction_lab.load(files=catchup.read_branch()), rules.read_bars())
    out = [f"L9 rules read {s['session']}, which failed: {b}" for s in sessions for b in bad
           if b.startswith(("A2", "A3")) and s["session"] in b]
    G, n = rules.grid(d), 0
    for m in rules.MARKETS:
        ss = [s for s in sessions if s["market"] == m]
        per = {s["session"]: [rules.session_trades(s, p, lab, d, fees)[0] for p in G] for s in ss}
        for o in rules.walk_forward(sorted(ss, key=lambda s: s["session"]), d, lab, fees)["oos"]:
            n += 1
            earlier = [per[k] for k in sorted(per) if k < o["session"]]
            if G[rules.choose(earlier)] != o["grid"] or len(earlier) != o["trained_on"]:
                out.append(f"L9 rules {o['session']}_{m}: parameters not reproduced from earlier sessions only")
    print(f"rules: {len(sessions)} session(s) with 1-minute bars (archive or backfill), {n} out-of-sample choice(s), {len(out)} with a violation")
    return out


def audit_strategies(bad: list[str]) -> list[str]:
    """L11: the strategies' sessions are the rule tester's (clean archive days), and nothing after an entry moves it."""
    import random
    from gexpro import catchup, reaction_lab, rules
    from gexsys import marketcal
    from gexsys.quant import strategies as S
    sessions = rules.join(reaction_lab.load(files=catchup.read_branch()), rules.read_bars())
    out = [f"L11 strategies read {s['session']}, which failed: {b}" for s in sessions for b in bad
           if b.startswith(("A2", "A3")) and s["session"] in b]
    rnd, n = random.Random(20261212), 0
    for s in sessions:
        for f in (S.gamma_reversion, S.opening_range, S.opex_pin):
            t = f(s)
            if not t:
                continue
            n += 1
            noisy = dict(s, ohlc=[b if b[0] < t["entry_min"] else
                                  [b[0], b[1] if b[0] == t["entry_min"] else b[1] * (1 + rnd.gauss(0, 0.01)),
                                   *(v * (1 + rnd.gauss(0, 0.01)) for v in b[2:5])] for b in s["ohlc"]])
            u = f(noisy)
            if not u or (u["entry_min"], u["side"], u["entry"]) != (t["entry_min"], t["side"], t["entry"]):
                out.append(f"L11 {f.__name__} {s['session']}_{s['market']}: the entry moved when later bars changed")
    by = {(s["session"], s["market"]): s for s in sessions}
    for (d, m), s in by.items():
        prev = by.get((marketcal.previous_trading_day(date.fromisoformat(d)).isoformat(), m))
        if prev and not prev["session"] < d:
            out.append(f"L11 variance_premium {d}_{m}: its previous session is not earlier")
    print(f"strategies: {len(sessions)} session(s), {n} trade(s) re-run on noise, {len(out)} with a violation")
    return out


def audit_mapping(bad: list[str]) -> list[str]:
    """L19 the futures mapping on the archive's last 10 days: nothing after the calculation time moves it."""
    from unittest import mock
    from gexpro import catchup
    from gexpro.quant import ARCHIVE
    from gexsys import basis
    files = {"NDX": ("NQF", "NDX"), "SPX": ("ESF", "GSPC")}
    names = tuple(f"/{x}-1m.json" for pair in files.values() for x in pair)
    arc = catchup.read_branch(ARCHIVE, lambda f: f.startswith("days/") and f.endswith(names))
    days = sorted({f.split("/")[1] for f in arc})[-10:]
    out, n, measured = [], 0, 0
    for day in days:
        d = date.fromisoformat(day)
        if not marketcal.is_trading_day(d):
            continue
        out += [f"L19 the mapping read archive day {day}, which failed: {b}" for b in bad
                if b.startswith(("A2", "A3")) and day in b]
        close = marketcal.rth_close_dt(d)
        times = [marketcal.rth_open_dt(d) + timedelta(minutes=30 * k) for k in range(1, 14)]
        times = [t for t in times if t <= close] + [close + timedelta(minutes=30)]
        for src, (fs, ix) in files.items():
            rf, ri = arc.get(f"days/{day}/{fs}-1m.json"), arc.get(f"days/{day}/{ix}-1m.json")
            if not rf or not ri:
                continue
            fut = {b[0] - b[0] % 60: b[4] for b in json.loads(rf)["bars"] if b[4]}
            idx = {b[0] - b[0] % 60: b[4] for b in json.loads(ri)["bars"] if b[4]}
            held = idx[max(k for k in idx if k <= close.timestamp())] if any(k <= close.timestamp() for k in idx) else None

            def run(f: dict, i: dict, t: datetime):
                get = lambda sym, asof: i if sym.startswith("^") else f
                with mock.patch.object(basis, "_yahoo_1m", get), mock.patch.object(basis.log, "warning"):
                    return (basis.observed_basis(src, t),
                            basis.futures_implied(src, held, t) if t > close and held else None)
            for t in times:
                n += 1
                later = lambda s, x: {k: (v * x if k > t.timestamp() else v) for k, v in s.items()}
                full = run(fut, idx, t)
                measured += full[0] is not None
                if full != run(later(fut, 1.37), later(idx, 1.21), t):
                    out.append(f"L19 {src} {day} {marketcal.clock(t)} ET: the mapping changed when later bars changed")
    print(f"futures mapping: {len(days)} archive day(s), {n} time(s) read ({measured} measured, the rest the carry "
          f"model: the archive keeps NQ=F / ES=F, another contract than the levels' from a roll date to Yahoo's own "
          f"switch), {len(out)} with a violation")
    return out


def audit_weekend_move() -> list[str]:
    """L10: both sigmas of every pair come out the same when all vol closes after the close day are removed."""
    from tools.stress import weekend_move as wm
    rows, out, n = wm.read_inputs(wm.definition()[0]), [], 0
    for ix in wm.INDEXES:
        for p in wm.pairs(rows, ix)[0]:
            n += 1
            known = {d: r for d, r in rows.items() if d <= p["d"]}
            known[p["n"]] = {ix: rows[p["n"]][ix]}                       # the outcome only
            last = [q for q in wm.pairs(known, ix, p["d"], p["n"])[0] if q["d"] == p["d"]]
            if not last or (last[0]["a"], last[0]["b"]) != (p["a"], p["b"]):
                out.append(f"L10 weekend_move {ix} {p['d']}: a sigma used data from after the close day")
    print(f"weekend_move: {n} pair(s), {len(out)} with a violation")
    return out


def audit_archive(br: str = "origin/" + archive.BRANCH) -> list[str]:
    """A1-A3 on the archive branch (absent: nothing to check yet, said so)."""
    git("fetch", "-q", "--no-write-fetch-head", "origin", archive.BRANCH)
    revs = git("rev-list", "--reverse", br).split()
    if not revs:
        print("archive: branch not started yet")
        return []
    bad = []
    for a, b in zip(revs, revs[1:]):
        bad += [f"A1 {b[:8]}: {v}" for v in archive.append_only_violations(git("diff", "--no-renames", "--name-status", a, b))]
    files = git("ls-tree", "-r", "--name-only", br).split()
    days = sorted({f.split("/")[1] for f in files if f.startswith("days/")})
    for d in days:
        here = {f.split("/", 2)[2] for f in files if f.startswith(f"days/{d}/")}
        man = json.loads(show(f"days/{d}/manifest.json", br))
        if set(man["files"]) != here - {"manifest.json"}:
            bad.append(f"A2 {d}: manifest lists {sorted(set(man['files']) ^ (here - {'manifest.json'}))} differently from the folder")
        names = sorted(man["files"])
        out = subprocess.run(["git", "cat-file", "--batch"], capture_output=True,
                             input="".join(f"{br}:days/{d}/{n}\n" for n in names).encode()).stdout
        for n in names:                                  # one process per day; each answer: "<sha> blob <size>\n<bytes>\n"
            head, out = out.split(b"\n", 1)
            parts = head.split()
            size = int(parts[2]) if len(parts) == 3 and parts[1] == b"blob" else -1
            raw, out = (out[:size], out[size + 1:]) if size >= 0 else (b"", out)
            meta = man["files"][n]
            if hashlib.sha256(raw).hexdigest() != meta["sha256"] or len(raw) != meta["bytes"]:
                bad.append(f"A2 {d}/{n}: content does not match its manifest")
        day = date.fromisoformat(d)
        for m, pick in (man.get("chosen") or {}).items():
            for k in ("open", "open_estimate"):          # rules 4 keep OCC estimates under their own key: same guard
                if pick.get(k) and datetime.fromisoformat(pick[k]["asof"]) >= marketcal.rth_open_dt(day):
                    bad.append(f"A3 {d} {m}: {k.replace('_', ' ')} snapshot {pick[k]['asof']} is not before 09:30 ET")
            for k in ("close", "close_estimate"):
                if pick.get(k) and datetime.fromisoformat(pick[k]["asof"]) > marketcal.rth_close_dt(day):
                    bad.append(f"A3 {d} {m}: {k.replace('_', ' ')} snapshot {pick[k]['asof']} is after the close")
        cal = man.get("calendar")
        if cal and datetime.fromisoformat(cal["fetched_at"]) >= marketcal.rth_open_dt(day):
            bad.append(f"A3 {d}: calendar copy fetched {cal['fetched_at']}, not before 09:30 ET")
    print(f"archive: {len(revs)} commits, {len(days)} days, {len(files)} files")
    return bad + audit_ledger_branch(br, [f for f in files if f.startswith("ledger/")])


def audit_ledger_branch(br: str, paths: list[str]) -> list[str]:
    """L15: the hosted ledger's files on the archive branch, by the L13 rules."""
    import gzip
    from gexpro import ledger
    bad, n = [], 0
    for path in paths:
        parts = path.split("/")
        name = parts[-1]
        if len(parts) != 3 or not parts[1].endswith("-OCC") or not name.endswith(".jsonl.gz"):
            bad.append(f"L15 {path}: not a ledger day file")
            continue
        key, day = parts[1], name[:-len(".jsonl.gz")]
        try:
            raw = gzip.decompress(subprocess.run(["git", "show", f"{br}:{path}"], capture_output=True).stdout)
            due = {s.isoformat() for s in ledger.slots(date.fromisoformat(day))}
        except (OSError, EOFError, ValueError) as e:
            bad.append(f"L15 {path}: unreadable ({type(e).__name__})")
            continue
        seen: set = set()
        for i, line in enumerate(raw.split(b"\n")):
            if not line.strip():
                continue
            n += 1
            try:
                bad += [b.replace("L13", "L15", 1) for b in _ledger_row(json.loads(line), key, day, due, seen, ledger)]
            except (KeyError, TypeError, ValueError, AttributeError) as e:
                bad.append(f"L15 {path} line {i + 1}: not a valid row ({type(e).__name__}: {e})")
    print(f"archive ledger: {len(paths)} day files, {n} rows checked")
    return bad


if __name__ == "__main__":
    sys.exit(main())
