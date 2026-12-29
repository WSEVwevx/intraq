"""The Alpha Ledger's Edge tests (Phases 2-6) as one file: data/studies.json on the hosted site, /api/studies locally.

The three studies (gexpro/reaction_lab.py, gexpro/splits.py, gexpro/rules.py) take a few seconds together, and their
inputs change at most a few times a day, so the result is recomputed only when a key changes: the track-record and
archive branch heads, the definition files and the study code. Otherwise the copy saved in the state folder is reused.
A failed run keeps the last good result and says so (with its own computed-at time); nothing is shown as newer than
it is.

What the page shows per market:
  verdict       "no proven edge yet", unless a study has evidence, each named with its direction: a level type whose
                interval excludes 0 and whose p-value survives Benjamini-Hochberg (q = 0.10) across that market's tested
                level types; a split that survives its own Benjamini-Hochberg; a rule whose interval excludes 0 with a
                p-value below 0.05 after adjusting for every try.
  needs         per study: sessions it has, sessions it needs and the date that is reached at today's rate (trading
                days from marketcal, after the last data day). The rates (best case, all labelled estimates):
                  level reaction  per level type: 20 x the sessions that have that level / its touches; the smallest
                                  (every session has every level type now: the 9:30 pastes, which give C1-C3 and
                                  P1-P3, started after the track record did, so have and need count the sessions
                                  with that level)
                  splits          per split: 20 x the market's sessions / its smallest group; the smallest
                (the date is the (need - have)-th trading day after the last data day)
                  rules           20 training sessions + 30 / (counted touches per track-record session); "have" counts
                                  the track-record sessions that also have 1-minute bars (the ones the rule can use)
                A study whose series has stopped gets no date: when more than PAUSE_AFTER sessions have closed
                (marketcal) after the series' newest graded session (history.csv, status "graded"), each row says
                "paused" with that date and the reason (the newest note of a session that was not graded). The build
                time is made once in payload(); the viewer's clock is never used.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import math
import os
import subprocess
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from gexsys import atomic, marketcal
from gexsys.helper import here
from gexsys.quant import strategies as Q
from trackrecord import joined
from trackrecord.tradier_series import rebuilt

from . import heavy_trial as T
from . import reaction_lab as L
from . import registered as G
from . import rules as R
from . import slot_study as SL
from . import splits as S
from .catchup import fetch, read_branch

log = logging.getLogger("gexpro.studies")
CODE = ["reaction_lab.py", "splits.py", "rules.py", "uncertainty.py", "studies.py", "slot_study.py", "registered.py", "visits.py", "heavy_trial.py"]
DEFS = {"level_reaction": L.DEFINITION, "splits": S.DEFINITION, "rules": R.DEFINITION, "level_reaction_slots": SL.DEFINITION,
        "level_reaction_pooled": L.POOLED, "level_reaction_pooled_clean": L.POOLED_CLEAN, **G.DEFS}
STRATEGIES = ("gamma_reversion", "opening_range", "variance_premium", "opex_pin")    # the Quant tab's Edge lab rows
STRAT_DEFS = {n: L.ROOT / "studies" / "rules" / f"{n}_v1.json" for n in STRATEGIES}
STRAT_CODE = [L.ROOT / "gexsys" / "quant" / f for f in ("strategies.py", "edge.py", "stats.py")]
SHIFT_UP, SHIFT_DOWN = {"NQ": 5.0, "ES": 1.0}, {"NQ": -5.0, "ES": -1.0}
FETCH_EVERY_S = 300        # 12 Dec 2026: every request ran `git fetch` (~0.6 s) and the first visitor after a new
RECHECK_S = 60             # a page gets the saved result at once; is it older than this, a check runs behind it
WARM_EVERY_S = 300         # commit waited 2-7 s for the recompute; now fetched at most every 5 min and recomputed
_fetched = {"at": None}    # in the background, one run per series at a time
_locks: dict = {}
PAUSE_AFTER = 5                                  # closed sessions with no grade before a series counts as stopped
SERIES = "main track record"
# 21 Dec 2026 (owner: one record, not split by source): the pages read the joined record, one plan per session and
# market (trackrecord/joined.py). "joined" has this PC's Tradier plans and never leaves this PC; "joined-public" is the
# public records only, what the hosted site shows. The single records stay for the command line (gexpro/slot_study.py)
SERIES_NAMES = {"joined": "Alpha Ledger", "joined-public": "Alpha Ledger", "main": SERIES, "tradier": "Tradier record (this PC)"}
WITH_TRADIER = ("joined", "tradier")
SPLIT_LABEL = {"regime": "gamma regime", "zg_distance": "distance from zero gamma", "vol_tercile": "VIX / VXN third",
               "event_day": "event day", "weekday": "weekday", "opex_week": "opex week", "zero_dte_tercile": "0DTE share third"}


# ---------------------------------------------------------------- cache key
def tradier_dir() -> Path:
    from trackrecord.tradier_series import _default_dir
    return _default_dir()


def ledger_dir() -> Path:
    """This PC's levels ledger (gexpro/ledger.py), beside the Tradier record."""
    return tradier_dir().parent / "ledger"


def read_folder(folder: Path) -> dict[str, bytes]:
    """A record folder as the same {path: bytes} dict read_branch gives: history.csv, sessions/, minutes/, pastes/."""
    out = {}
    for f in sorted(folder.rglob("*")) if folder.is_dir() else []:
        rel = f.relative_to(folder).as_posix()
        if f.is_file() and (rel == "history.csv" or rel.startswith(("sessions/", "minutes/", "pastes/"))):
            out[rel] = f.read_bytes()
    return out


def record_files(series: str = "main") -> dict[str, bytes]:
    want = lambda f: f == "history.csv" or f.startswith(("sessions/", "minutes/", "pastes/"))
    return read_folder(tradier_dir()) if series == "tradier" else read_branch(want=want)


def read_series(series: str) -> tuple[dict[str, bytes], dict]:
    """(the record's files, {(session, market): source}) of any series; a single record is its own only source."""
    if not series.startswith("joined"):
        files = record_files(series)
        src = "tradier" if series == "tradier" else "cboe"
        return files, {tuple(f[len("sessions/"):-len(".json")].split("_", 1)): src for f in files if f.startswith("sessions/")}
    want = lambda f: f.removeprefix("occ/").startswith(("sessions/", "minutes/", "pastes/"))
    public = read_branch(want=want)                    # one git process for both public records
    recs = {"cboe": {f: b for f, b in public.items() if not f.startswith("occ/")},
            "occ": {f[len("occ/"):]: b for f, b in public.items() if f.startswith("occ/")}}
    if series == "joined":
        recs["tradier"] = read_folder(tradier_dir())
    return joined.join_files(recs)


def key(series: str = "main") -> str:
    """Branch heads (or the Tradier record's files), the build's own commit (any code the studies call), definitions
    and study code: any change recomputes."""
    git = lambda *a: subprocess.run(["git", *a], cwd=L.ROOT, capture_output=True, text=True, timeout=120).stdout.strip()
    if _fetched["at"] is None or time.monotonic() - _fetched["at"] >= FETCH_EVERY_S:
        _fetched["at"] = time.monotonic()
        fetch("track-record", "archive")
    h = hashlib.sha256(series.encode())
    for part in (git("rev-parse", "origin/track-record"), git("rev-parse", "origin/archive"), git("rev-parse", "HEAD")):
        h.update(part.encode())
    if series in WITH_TRADIER:
        files = read_folder(tradier_dir())
        for name, b in files.items():
            h.update(name.encode() + hashlib.sha256(b).digest())
        h.update(SL.rows_key(ledger_dir(), [n[len("sessions/"):-len(".json")] for n in files if n.startswith("sessions/")]))
        h.update(" ".join(f.name for f in sorted(T.folder(tradier_dir().parent).glob("*.json"))).encode())      # the trial's closed days, never rewritten
    for p in [*DEFS.values(), *STRAT_DEFS.values(), *STRAT_CODE, R.TRIES, *(Path(__file__).parent / f for f in CODE),
              Path(joined.__file__)]:
        h.update(p.read_bytes())
    for p in sorted(R.BACKFILL.glob("*/*.json")):                 # backfilled bars (committed, so also in HEAD)
        h.update(p.name.encode() + p.read_bytes())
    h.update(last_close_day(datetime.now(timezone.utc)).encode())   # "paused" counts closes: re-check after each one
    return h.hexdigest()


def last_close_day(now: datetime) -> str:
    """The day of the newest regular-session close at or before now."""
    return marketcal.last_close(now).astimezone(marketcal.NY).date().isoformat()


# ---------------------------------------------------------------- sample needed
def trading_days_after(d: str, n: int) -> str:
    day, k = date.fromisoformat(d), 0
    while k < n:
        day += timedelta(days=1)
        k += marketcal.is_trading_day(day)
    return day.isoformat()


def closed_since(last: str, now: datetime) -> int:
    """Sessions after day `last` whose regular-session close is at or before now."""
    day, end, n = date.fromisoformat(last) + timedelta(days=1), now.astimezone(marketcal.NY).date(), 0
    while day <= end:
        n += marketcal.is_trading_day(day) and marketcal.rth_close_dt(day) <= now
        day += timedelta(days=1)
    return n


def first_verdict(row: dict, first: Optional[str], last: Optional[str]) -> Optional[str]:
    """An Edge lab row still "too few": the trading day it reaches its minimum sample at the pace so far (its n per
    trading day from the series' first to its newest session), an estimate; None when the pace is 0 or unknown."""
    n, need = row.get("n") or 0, row.get("min_n")
    if row.get("status") != "few" or not need or not n or not first or not last:
        return None
    days, d = 0, date.fromisoformat(first)
    while d <= date.fromisoformat(last):
        days += marketcal.is_trading_day(d)
        d += timedelta(days=1)
    return trading_days_after(last, math.ceil((need - n) * days / n)) if days else None


def short_note(note: str) -> str:
    """A track-record note without its pointer to other records (the smile record is local only: never on the site)."""
    for cut in (": see the ", "; see the "):
        note = note.split(cut, 1)[0]
    return note.strip().rstrip(".")


def series_state(history: Optional[bytes]) -> dict[str, dict]:
    """{market: {"graded_through", "reason"}} from a track record's history.csv: its newest graded session and the
    note of its newest session after that which was not graded (shortened; None when none has a note)."""
    out: dict[str, dict] = {}
    if not history:
        return out
    notes: dict[str, list[tuple[str, str]]] = {}
    for r in csv.DictReader(io.StringIO(history.decode("utf-8"))):
        m, d = r.get("market"), r.get("session") or ""
        st = out.setdefault(m, {"graded_through": None, "reason": None})
        if r.get("status") == "graded":
            st["graded_through"] = max(st["graded_through"] or d, d)
        elif (r.get("note") or "").strip():
            notes.setdefault(m, []).append((d, short_note(r["note"])))
    for m, st in out.items():
        after = [x for x in notes.get(m, []) if x[0] > (st["graded_through"] or "")]
        st["reason"] = max(after)[1] if after else None
    return out


def need_row(study: str, have: int, need: Optional[int], last: str, basis: str, now: Optional[datetime] = None,
             series: Optional[dict] = None) -> dict:
    row = {"study": study, "have": have, "need": need, "basis": basis}
    if need is not None:
        row["reached"] = have >= need
        row["est_date"] = None if have >= need else trading_days_after(last, need - have)
    g = (series or {}).get("graded_through")
    if now is not None and g and closed_since(g, now) > PAUSE_AFTER:
        row.update(est_date=None, paused_since=g, paused_reason=series.get("reason"), series=series.get("name", SERIES))
    return row


def needs(m: str, lab_rows: list[dict], split_tests: list[dict], sessions: int, touches_per_session: Optional[float],
          rule_sessions: int, last: str, d_rules: dict, now: Optional[datetime] = None,
          series: Optional[dict] = None, oos_trades: int = 0) -> list[dict]:
    """`rule_sessions`: the sessions the rule tester can use (track-record sessions with 1-minute bars). `oos_trades`: the
    trades it has made on them; with enough of them it has its answer, whatever today's rate of touches says. `now`: the
    build time; with `series` ({"graded_through", "reason"}) a stopped series gets "paused" instead of a date."""
    lvl = [(math.ceil(20 * r["all"]["sessions"] / r["all"]["touches"]) - r["all"]["sessions"], r) for r in lab_rows
           if r["all"]["touches"]]
    _, r = min(lvl, key=lambda x: x[0]) if lvl else (None, None)
    out = [need_row("level_reaction", r["all"]["sessions"] if r else sessions,
                    math.ceil(20 * r["all"]["sessions"] / r["all"]["touches"]) if r else None, last,
                    f"nearest level type {r['type']}: 20 touches at {r['all']['touches']} in its {r['all']['sessions']} sessions"
                    if r else "no level touched yet", now, series)]
    sp = []
    for t in split_tests:
        g = [v["sessions"] for v in t["groups"].values()]
        if min(g) > 0:
            sp.append((math.ceil(20 * sessions / min(g)), t))
    n, t = min(sp, key=lambda x: x[0]) if sp else (None, None)
    out.append(need_row("splits", sessions, n, last, f"nearest split {SPLIT_LABEL.get(t['split'], t['split'])}: 20 sessions in its smallest group; "
                        f"the other {len(split_tests) - 1} need as long or longer" if t
                        else "every split has an empty group", now, series))
    k0, oos = d_rules["walk_forward"]["min_train_sessions"], d_rules["min_oos_trades"]
    n = k0 + math.ceil(oos / touches_per_session) if touches_per_session else None
    if n is not None and oos_trades >= oos:
        n = min(n, rule_sessions)
    out.append(need_row("rules", rule_sessions, n, last,
                        f"sessions with 1-minute futures bars: {k0} to train + {oos} trades at {touches_per_session:.2f} "
                        f"touches per session (best case)"
                        if touches_per_session else "no level touched yet", now, series))
    return out


# ---------------------------------------------------------------- the page's file
def _lab_row(r: dict, up: dict, down: dict) -> dict:
    # outcomes: the first-touch counts (reject / break / stall), kept below min_n too: the Levels page's hit rate
    c, keep = r["all"], ("sessions", "touches", "small", "outcomes", "reject", "baseline", "difference", "interval",
                         "interval_method", "p_value", "sessions_needed_80pct", "headline", "unavailable")
    row = {"type": r["type"], **{k: c[k] for k in keep if k in c}}
    nr = r["no_roll_weeks"]
    row["no_roll_weeks"] = {"touches": nr["touches"], "difference": nr.get("difference")}
    row["shifted"] = {f"{SHIFT_UP[r['market']]:+g}": up.get("difference"), f"{SHIFT_DOWN[r['market']]:+g}": down.get("difference")}
    return row


def payload(lab: dict, splits: dict, rules: dict, sessions: list[dict], archive_days: dict[str, int],
            series: Optional[dict[str, dict]] = None, now: Optional[datetime] = None,
            strategies: Optional[dict] = None, series_id: str = "main") -> dict:
    """`series`: series_state() of the track record the studies read; `now`: the build time (made here once)."""
    name = SERIES_NAMES[series_id]
    now = now or datetime.now(timezone.utc)
    series = {m: dict(v, name=name) for m, v in (series or {}).items()}
    for m, st in (strategies or {}).items():
        ss = [s["session"] for s in sessions if s["market"] == m]
        for r in ((st or {}).get("rows") or {}).values():
            g = (series.get(m) or {}).get("graded_through")
            if g and closed_since(g, now) > PAUSE_AFTER:
                continue                                  # a stopped series has no pace to project
            fv = first_verdict(r, min(ss, default=None), max(ss, default=None))
            if fv:
                r["first_verdict"] = fv
    main, d_rules = lab["main"], R.definition()[0]
    now = now or datetime.now(timezone.utc)
    alt = {k: {(x["market"], x["type"]): x["all"] for x in lab[k]["table"]} for k in ("shift_up", "shift_down")}
    out = {"computed_at": now.isoformat(), "hypothetical": True,
           "definitions": {"level_reaction": main["definition_sha256"], "splits": splits["definition_sha256"],
                           "rules": rules["definition_sha256"]},
           "seed": main["seed"], "markets": {}, "pooled": main.get("pooled"),
           "series": {"id": series_id, "name": name, "sessions": len(sessions), "rebuilt": 0,
                      "data_from": min((s["session"] for s in sessions), default=None),
                      "data_through": max((s["session"] for s in sessions), default=None)}}
    for m in R.MARKETS:
        ss = [s for s in sessions if s["market"] == m]
        rows = [x for x in main["table"] if x["market"] == m]
        tests = [t for t in splits["tests"] if t["market"] == m]
        rm = rules["markets"].get(m, {})
        last = max((s["session"] for s in ss), default=None)
        touches = sum(x["all"]["touches"] for x in rows)
        lab_rows = [_lab_row(x, alt["shift_up"].get((m, x["type"]), {}), alt["shift_down"].get((m, x["type"]), {})) for x in rows]
        tested = {r["type"]: r["p_value"] for r in lab_rows if r.get("interval") and r.get("p_value") is not None}
        keep, excl = S.bh(tested), lambda iv: not (iv[0] <= 0 <= iv[1])
        edge = [f"level {r['type']}: {'more' if r['difference'] > 0 else 'fewer'} rejections than random levels"
                for r in lab_rows if r["type"] in keep and excl(r["interval"])]
        edge += [f"split {t['split']}: the groups differ" for t in tests if t.get("survives")]
        e = (rm.get("per_trade") or {}).get("r") or {}
        if e.get("interval") and excl(e["interval"]) and (rm.get("p_adjusted") or 1) < 0.05:
            edge.append(f"rule {rules['rule']}: {'gains' if e['mean'] > 0 else 'loses'} out of sample (hypothetical)")
        out["markets"][m] = {
            "sessions": len(ss), "data_from": min((s["session"] for s in ss), default=None), "data_through": last,
            "archive_sessions": archive_days.get(m, 0), "roll_week_sessions": sum(s["roll_week"] for s in ss),
            "verdict": {"edge": edge, "text": ("evidence: " + "; ".join(edge)) if edge else f"no proven edge yet ({len(ss)} sessions)"},
            "counts": {"level_types": len(rows), "level_types_20": sum(not x["all"].get("small") for x in rows),
                       "splits_registered": len(tests), "splits_tested": sum(t["status"] == "tested" for t in tests),
                       "oos_trades": rm.get("oos_trades", 0), "oos_needed": d_rules["min_oos_trades"]},
            "needs": needs(m, rows, tests, len(ss), touches / len(ss) if ss and touches else None,
                           rm.get("sessions", 0), last, d_rules, now, (series or {}).get(m), rm.get("oos_trades", 0)) if last else [],
            "level_reaction": lab_rows,
            "splits": [{k: t[k] for k in ("split", "status", "groups", "unavailable", "p_value", "survives", "verdict",
                                           "named_events") if k in t} for t in tests],
            "rules": rm,
            "strategies": (strategies or {}).get(m)}
    out["strategy_definitions"] = {n: hashlib.sha256(p.read_bytes()).hexdigest() for n, p in STRAT_DEFS.items()}
    out["studies"] = {
        "level_reaction": {"version": main["version"], "sha256": main["definition_sha256"], "data_through": main["data_through"],
                           "baseline_per_type": main["baseline_per_type"], "reps": main["bootstrap_reps"]},
        "splits": {"version": splits["version"], "sha256": splits["definition_sha256"], "registered": splits["registered"],
                   "tested": splits["tested"], "survivors": splits["survivors"], "q": splits["q"], "permutations": splits["permutations"]},
        "rules": {"rule": rules["rule"], "version": rules["version"], "sha256": rules["definition_sha256"], "tries": rules["tries"],
                  "fees_round_turn_usd": rules["fees_round_turn_usd"], "grid_points": d_rules["grid"]["points"],
                  "min_train_sessions": d_rules["walk_forward"]["min_train_sessions"], "min_oos_trades": d_rules["min_oos_trades"],
                  "data_from": rules["data_from"], "data_through": rules["data_through"],
                  "backfilled_from": min(rules["backfilled"], default=None), "backfilled_through": max(rules["backfilled"], default=None)}}
    return out


def compute(series: str = "main") -> dict:
    from trackrecord import prices
    files, source = read_series(series)
    sessions = L.load(files=files)
    if not sessions and series != "main":           # a new series: say so, never a crash on an empty sample
        return {"computed_at": datetime.now(timezone.utc).isoformat(), "hypothetical": True,
                "unavailable": f"the {SERIES_NAMES[series]} has no graded session with a 1-minute record yet",
                "series": {"id": series, "name": SERIES_NAMES[series], "sessions": 0, "rebuilt": 0,
                           "data_from": None, "data_through": None}}
    lab = {"main": L.run(sessions), "shift_up": L.run(sessions, SHIFT_UP), "shift_down": L.run(sessions, SHIFT_DOWN)}
    rules_def = L.definition()[0]["rules"]
    real = lab["main"]["levels"]
    rand = L.baseline(sessions, real, rules_def, L.DRAWS, L.SEED)
    cals, shares = S.read_archive()
    closes = {m: prices.vol_index(u) for m, u in S.VOL.items()}
    if not all(closes.values()):                     # never cache a split result built on a failed download
        raise RuntimeError("the VIX / VXN history did not download (Yahoo)")
    sp = S.run(sessions, S.counts(real, rand), closes, cals, {m: S.dte_labels(v) for m, v in shares.items()})
    bars = R.read_bars()
    ru = R.run(sessions, bars)
    days = {m: sum(1 for (_, mm) in bars if mm == m) for m in R.MARKETS}
    st = Q.run(R.join(sessions, bars), {n: json.loads(p.read_bytes()) for n, p in STRAT_DEFS.items()}, R.tries())
    out = payload(lab, sp, ru, sessions, days, series_state(files.get("history.csv")), strategies=st, series_id=series)
    used = Counter(source[(s["session"], s["market"])] for s in sessions)
    for m, x in out["markets"].items():
        x["rebuilt"] = rebuilt_count(files, [s for s in sessions if s["market"] == m])
    out["series"].update(rebuilt=sum(x["rebuilt"] for x in out["markets"].values()), sources=dict(used), names={k: joined.NAMES[k] for k in used})
    if series in WITH_TRADIER:                       # any half-hour: the levels ledger is this PC's Tradier levels only
        out["slots"] = SL.run([s for s in sessions if source[(s["session"], s["market"])] == "tradier"], SL.rows_reader(ledger_dir()))
        with_slot_edges(out)
    # what gexpro/level_days.py reads: every real level of every session as the study judged it; _current saves it beside the result
    out["levels"] = [dict({k: v for k, v in r.items() if k != "excursions"}, source=source[(r["session"], r["market"])]) for r in real]
    if series == "joined":
        if out.get("pooled"):
            out["pooled"]["clean"] = clean_pooled(L.load(files=files, at_plan=True), tradier_dir().parent)
        with_registered(out, files)
    return out


CLEAN_FROM, CLEAN_TOUCHES = "2026-12-28", 400


def clean_pooled(sessions: list[dict], state: Path) -> dict:
    """The clean test that studies/level_reaction/pooled_v2.json names: the number on the page, on sessions from 28 Dec 2026
    on (loaded at their plans' own ratio), once, when they hold 400 counted touches. {"touches", "need", "days", "result" or None}: only the count until then.
    Its sample is the shortest run of days that holds them; the newest day counts once both markets are graded."""
    rules, days = L.definition()[0]["rules"], {}
    for s in sessions:
        if s["session"] >= CLEAN_FROM:
            days.setdefault(s["session"], []).append(s)
    if days and len(days[max(days)]) < len(R.MARKETS):
        del days[max(days)]
    n, take = 0, []
    for d in sorted(days):
        if n < CLEAN_TOUCHES:
            n, take = n + sum(len(L.counted(L.session_levels(s, rules))) for s in days[d]), take + days[d]
    make = (lambda: dict(L.run(take)["pooled"], definition_sha256=hashlib.sha256(L.POOLED_CLEAN.read_bytes()).hexdigest())) if n >= CLEAN_TOUCHES else None
    return {"from": CLEAN_FROM, "touches": n, "need": CLEAN_TOUCHES, "days": len({s["session"] for s in take}),
            "result": G._once(state / "registered", "level_reaction_pooled", "NQ+ES", make, L.POOLED_CLEAN)}


def with_registered(out: dict, files: dict[str, bytes], now: Optional[datetime] = None) -> dict:
    """The registered studies (gexpro/registered.py): a "Sample needed" row each, counts only until its
    minimum, then its one result. A failure leaves the other studies standing and says so."""
    from trackrecord import prices
    now, root = now or datetime.now(timezone.utc), tradier_dir().parent
    try:
        got = G.run([json.loads(b) for f, b in files.items() if f.startswith("sessions/")], read_folder(tradier_dir()),
                    root / "snapshots", root, lambda m: prices.vol_index(S.VOL[m]), SL.rows_reader(ledger_dir()))
    except Exception as e:                           # noqa: BLE001
        log.exception("the registered studies failed")
        out["registered"] = {"unavailable": f"{type(e).__name__}: {e}"[:300]}
        return out
    out["registered"] = got
    today = marketcal.last_close(now).astimezone(marketcal.NY).date()
    for m, studies in got.items():
        for name, x in studies.items():
            last = max(today, date.fromisoformat(x["from"]) - timedelta(days=1)).isoformat()      # nothing counts before the start
            row = need_row(name, x["have"], x["need"], last, G.says(name, x["result"]) if x["result"] else x["basis"], now)
            row["reached"] = bool(x["result"])                      # every part of the minimum, not only this count
            if not row["reached"]:
                row["est_date"] = trading_days_after(last, x["more"])
            if m in out["markets"]:
                out["markets"][m]["needs"].append(row)
    return out


def with_slot_edges(out: dict) -> dict:
    """A half-hour edge is an edge of the series: each market's headline verdict lists it too."""
    for m, v in ((out.get("slots") or {}).get("verdict") or {}).items():
        mv = (out["markets"].get(m) or {}).get("verdict")
        if mv is not None and v["edges"]:
            mv["edge"] += [f"level {e}" for e in v["edges"]]
            mv["text"] = "evidence: " + "; ".join(mv["edge"])
    return out


def rebuilt_count(files: dict[str, bytes], sessions: list[dict]) -> int:
    """Sessions the studies used whose plan was frozen late (their inputs are still pre-open: kept, and counted)."""
    used = {(s["session"], s["market"]) for s in sessions}
    n = 0
    for f in (x for x in files if x.startswith("sessions/")):
        s = json.loads(files[f])
        n += (s.get("session"), s.get("market")) in used and rebuilt(s)
    return n


def saved_file(state: Path, series: str) -> Path:
    return state / ("studies.json" if series == "main" else f"studies-{series}.json")


def levels_file(state: Path, series: str) -> Path:
    """The level reaction's own rows of the saved result, {"key", "rows"}: a file of its own, because Quant and every page read the
    result itself again and again. Both belong together while their keys are the same."""
    return state / f"studies-{series}-levels.json"


def read_saved(f: Path) -> Optional[dict]:
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def current(state: Path, series: str = "main") -> dict:
    """The saved result when its key still matches, else a fresh run (a failure keeps the last good one, flagged)."""
    with _locks.setdefault(series, threading.Lock()):           # a request waits for a run in progress, never a second one
        return _current(saved_file(state, series), levels_file(state, series), series)


def _current(f: Path, rows: Path, series: str) -> dict:
    old = read_saved(f)
    try:
        k = key(series)
        if old and old.get("key") == k and not old.get("error") and (read_saved(rows) or {}).get("key") == k:
            return old
        res = dict(compute(series), key=k)
    except Exception as e:                                       # keep the last good result, and say why it is old
        log.exception("studies failed")
        msg = f"{type(e).__name__}: {e}"[:300]
        return dict(old, error=msg) if old else {"unavailable": f"the studies could not run: {msg}"}
    f.parent.mkdir(parents=True, exist_ok=True)
    levels = res.pop("levels", [])
    try:
        atomic.write_text(rows, json.dumps({"key": k, "rows": levels}))       # first: until the result follows, the keys differ
    except OSError:                                              # the result is saved all the same; without its rows the next check runs again
        log.exception("the Edge tests' rows could not be saved")
    atomic.write_text(f, json.dumps(res))
    return res


class StudiesComponent:
    name = "studies"

    def __init__(self, state: Optional[Path] = None, tradier: bool = False, call: Callable = here) -> None:
        self.call = call                               # where the studies are worked out (8 s): here, or in another process
        self.state = state or Path(os.environ.get("LOCALAPPDATA") or str(Path.home())) / "gexsys"
        # with this PC's Tradier plans (components.tradier_series_on), or the public records only
        self.series = "joined" if tradier else "joined-public"
        self._stop = threading.Event()
        self._checked: Optional[float] = None          # when the saved result was last compared with its inputs
        self._checking = threading.Lock()

    def answer(self) -> dict:
        """The saved result at once, with "checking" while a check for newer sessions or code runs behind it (the page asks again):
        after a restart the first visitor waited 15 seconds (24 Dec 2026). Only the very first run ever is waited for."""
        f = saved_file(self.state, self.series)
        try:
            old = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return current(self.state, self.series)
        if self._checked is not None and time.monotonic() - self._checked < RECHECK_S:
            return old
        if self._checking.acquire(blocking=False):
            def run() -> None:
                try:
                    self.warm()
                finally:
                    self._checking.release()
            threading.Thread(target=run, daemon=True, name="studies-check").start()
        return dict(old, checking=True)

    def warm(self) -> list[str]:
        """Bring the saved result up to date, so a page finds it ready. Returns the series checked."""
        done = []
        try:
            self.call("gexpro.studies:current", self.state, self.series)
            done.append(self.series)
        except Exception:                              # noqa: BLE001 - current() keeps the last good result; retried
            log.exception("studies warm-up failed (%s)", self.series)
        self._checked = time.monotonic()
        return done

    def routes(self) -> dict:
        return {"/api/studies": lambda q: (200, self.answer())}

    def start(self) -> None:
        def loop():
            while not self._stop.wait(WARM_EVERY_S):
                self.warm()
        threading.Thread(target=loop, daemon=True, name="studies-warm").start()

    def stop(self) -> None:
        self._stop.set()

    def build_static(self, data: Path, state: Path) -> dict:
        self.state = state
        data.mkdir(parents=True, exist_ok=True)
        (data / "studies.json").write_text(json.dumps(current(state, "joined-public")), encoding="utf-8")
        return {}

    def sources(self) -> list:
        """One Data health row, read from the saved result (never recomputed here)."""
        try:
            x = json.loads((self.state / f"studies-{self.series}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            x = None
        row = {"name": "Edge tests (studies)", "provider": "INTRAQ (the joined record, archive, Yahoo VIX / VXN)",
               "pages": ["Alpha Ledger"], "fresh_h": 72,
               "detail": "recomputed when the track record, the archive or a study definition changes"}
        if not x:
            return [dict(row, last_ok=None, error=None, note="runs the first time the Alpha Ledger loads")]
        return [dict(row, last_ok=x.get("computed_at"), error=x.get("error") or x.get("unavailable"))]
