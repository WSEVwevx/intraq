"""The Quant tab's Levels through the day panel (studies/quant/v8.json "day"), from plain inputs (no I/O here).

Inputs, per finished session: the levels ledger's rows of one market and source (gexpro/ledger.py; `calc` only, never
the paste), and that session's index 1-minute bars ([unix s, open, high, low, close, volume], the cash session: the
public archive's days/<d>/NDX-1m.json or GSPC-1m.json). Levels are in index points throughout.

Persistence, per level type: over consecutive half-hours of the cash session (9:30, 10:00, ..., the close; 9:45 is left
out so every step is 30 minutes), the move |L(t + 30 min) - L(t)|. Stayed = a move of at most TOL[market] points.
Kept = a session whose level at every half-hour is within TOL of the 9:30 row's (only sessions with every half-hour).

Touch odds by half-hour, slots 9:45, 10:00, ..., the last half-hour before the close: S = the index's close in the
newest minute that ended by the slot (no older than PRICE_MAX_S), s = SESSION_PART (em.daily_points / ref) * sqrt(share of the
cash session left) (the row's move runs from close to close; its cash-hours part, spread evenly, as Level odds does), p = the Level odds
first-passage chance odds.touch(S, L, s); touched = L lies in [min(S, low), max(S, high)] of the bars from the slot to
the close. Per slot, pooled over the level types: a price is counted once per slot (PW = Ab1 is common) in the order
ZG, CW, PW, Ab1, and a level at S is left out (its chance is 1 by definition).

95% ranges: the same level is scored at many half-hours of one session, so the observations are not independent. Every
rate's range is a session bootstrap: whole sessions drawn with replacement (BOOT_REPS draws, seed BOOT_SEED, a fresh
generator per rate), the rate recomputed as the drawn sessions' successes over their counts, and the 2.5th and 97.5th
percentiles taken. The sessions are the sample size; with one session the range is that session's rate.
"""
from __future__ import annotations

import random
import statistics
from datetime import date, datetime, timedelta
from typing import Optional, Sequence

from .. import marketcal
from . import odds

TYPES = (("ZG", "zero_gamma"), ("CW", "call_wall"), ("PW", "put_wall"), ("Ab1", "abs_gamma"))
TOL = {"NQ": 25.0, "ES": 5.0}     # index points: "stayed" from one half-hour to the next
PRICE_MAX_S = 300                 # the index price at a slot: the newest 1-minute close no older than this
BOOT_REPS, BOOT_SEED = 2000, 20261219


def session_ci(per: Sequence[tuple]) -> Optional[tuple]:
    """The session bootstrap's 95% range of sum(k) / sum(n) over per = [(k, n) per session]; None with no count."""
    per = [x for x in per if x[1]]
    if not per:
        return None
    rng, out = random.Random(BOOT_SEED), []
    for _ in range(BOOT_REPS):
        draw = [per[rng.randrange(len(per))] for _ in per]
        out.append(sum(k for k, _ in draw) / sum(n for _, n in draw))
    out.sort()
    return out[int(0.025 * (BOOT_REPS - 1))], out[int(0.975 * (BOOT_REPS - 1))]


def level_of(calc: Optional[dict], name: str) -> Optional[float]:
    """A level's index price in a ledger row's calculation, by name; None when it has none."""
    for x in (calc or {}).get("levels") or []:
        if x.get("name") == name:
            v = x.get("index")
            return float(v) if isinstance(v, (int, float)) and v > 0 else None
    return None


def by_slot(rows: Sequence[dict]) -> dict[float, dict]:
    """{slot as unix seconds: the row's calculation} of the rows that have one."""
    out = {}
    for r in rows:
        try:
            t = datetime.fromisoformat(r["slot"]).timestamp()
        except (KeyError, TypeError, ValueError):
            continue
        if r.get("calc"):
            out[t] = r
    return out


def half_hours(d: date) -> list[datetime]:
    """The persistence slots: the open, every 30 minutes after it, and the close."""
    op, cl = marketcal.rth_open_dt(d), marketcal.rth_close_dt(d)
    out, t = [], op
    while t <= cl:
        out.append(t)
        t += timedelta(minutes=30)
    return out


def touch_slots(d: date) -> list[datetime]:
    """The touch-odds slots: 9:45, then every half-hour after the open, before the close."""
    op, cl = marketcal.rth_open_dt(d), marketcal.rth_close_dt(d)
    return [op + timedelta(minutes=15)] + [t for t in half_hours(d)[1:] if t < cl]


def price_at(bars: Sequence, t: float) -> Optional[float]:
    """The close of the newest 1-minute bar that ended by t (open time + 60 <= t), no older than PRICE_MAX_S."""
    best = None
    for b in bars:
        if b[0] + 60 <= t and t - (b[0] + 60) <= PRICE_MAX_S and (best is None or b[0] > best[0]):
            best = b
    return float(best[4]) if best else None


def after(bars: Sequence, t: float, close: float) -> Optional[tuple]:
    """(low, high) of the bars that open in [t, close); None when there is none."""
    w = [b for b in bars if t <= b[0] < close]
    return (min(b[3] for b in w), max(b[2] for b in w)) if w else None


def _row(ps: list, hits: list, days: list) -> dict:
    """One table row from its chances, outcomes and each one's session."""
    n, k = len(ps), sum(hits)
    per = {}
    for h, d in zip(hits, days):
        per.setdefault(d, [0, 0])
        per[d][0] += h
        per[d][1] += 1
    return {"n": n, "touched": k, "rate": k / n if n else None, "ci": session_ci([tuple(per[d]) for d in sorted(per)]),
            "sessions": len(per), "model": sum(ps) / n if n else None,
            "brier": sum((p - h) ** 2 for p, h in zip(ps, hits)) / n if n else None}


def record(days: Sequence[dict], market: str) -> dict:
    """days: [{"day": "YYYY-MM-DD", "rows": [ledger rows of that day], "bars": [index 1-minute bars]}], finished
    sessions only. The persistence table and the touch odds by half-hour (module docstring)."""
    tol = TOL[market]
    moves = {k: [] for k, _ in TYPES}
    per_day = {k: {} for k, _ in TYPES}                   # type -> {day: [stayed, steps]}
    kept = {k: [0, 0] for k, _ in TYPES}                  # [kept, sessions with every half-hour]
    per_slot: dict[str, dict] = {}
    used, rebuilt, n_rows, roll = [], 0, 0, 0
    skipped = {"no_row": 0, "no_price": 0, "no_bars": 0}
    partial = []                                          # sessions missing some of their cash half-hours
    for day in sorted(days, key=lambda x: x["day"]):
        d = date.fromisoformat(day["day"])
        if not marketcal.is_trading_day(d):
            continue
        rows, bars = by_slot(day.get("rows") or []), day.get("bars") or []
        close = marketcal.rth_close_dt(d).timestamp()
        hh = half_hours(d)
        due = {t.timestamp() for t in hh + touch_slots(d)}
        read = due & set(rows)                            # the cash rows this session gives
        if len(read) < len(due):
            partial.append({"day": day["day"], "rows": len(read), "of": len(due)})
        for key, name in TYPES:
            vals = [level_of((rows.get(t.timestamp()) or {}).get("calc"), name) for t in hh]
            for a, b in zip(vals, vals[1:]):
                if a is not None and b is not None:
                    moves[key].append(abs(b - a))
                    c_ = per_day[key].setdefault(day["day"], [0, 0])
                    c_[0] += abs(b - a) <= tol
                    c_[1] += 1
            if vals and all(v is not None for v in vals):
                kept[key][1] += 1
                kept[key][0] += all(abs(v - vals[0]) <= tol for v in vals)
        for t in touch_slots(d):
            ts, label = t.timestamp(), t.astimezone(marketcal.NY).strftime("%H:%M")
            r = rows.get(ts)
            if not r:
                skipped["no_row"] += 1
                continue
            c = r["calc"]
            S, rng = price_at(bars, ts), after(bars, ts, close)
            em, ref = ((c.get("em") or {}).get("daily_points")), c.get("ref")
            if S is None or not (em and ref):
                skipped["no_price"] += 1
                continue
            if rng is None:
                skipped["no_bars"] += 1
                continue
            s = odds.SESSION_PART * (em / ref) * ((close - ts) / (close - marketcal.rth_open_dt(d).timestamp())) ** 0.5
            cell = per_slot.setdefault(label, {"ps": [], "hits": [], "days": []})
            seen = set()
            for key, name in TYPES:
                L = level_of(c, name)
                if L is None or L == S or L in seen:
                    continue
                seen.add(L)
                p = odds.touch(S, L, s)
                if p is None:
                    continue
                cell["ps"].append(p)
                cell["hits"].append(odds.reached(L, S, rng[0], rng[1]))
                cell["days"].append(day["day"])
        if read:
            used.append(day["day"])
            roll += marketcal.roll_week(d)
            n_rows += len(read)
            rebuilt += sum(bool(rows[t].get("rebuilt")) for t in read)
    if not used:
        return {"status": "unavailable", "why": "no finished session has both ledger rows and the index's 1-minute bars yet"}
    persist = {}
    for key, _ in TYPES:
        m = moves[key]
        k = sum(1 for x in m if x <= tol)
        pd = per_day[key]
        persist[key] = {"steps": len(m), "stayed": k, "rate": k / len(m) if m else None,
                        "ci": session_ci([tuple(pd[d]) for d in sorted(pd)]), "sessions": len(pd),
                        "median_move": statistics.median(m) if m else None,
                        "kept": kept[key][0], "kept_n": kept[key][1]}
    slots = []
    ps_all, hits_all, days_all = [], [], []
    for label in sorted(per_slot):
        c = per_slot[label]
        slots.append(dict(_row(c["ps"], c["hits"], c["days"]), slot=label))
        ps_all += c["ps"]
        hits_all += c["hits"]
        days_all += c["days"]
    return {"status": "ok", "market": market, "tolerance_pts": tol, "sessions": len(used), "first": used[0],
            "last": used[-1], "rows_used": n_rows, "rebuilt_rows": rebuilt, "roll_week_sessions": roll,
            "persist": persist, "slots": slots, "all": _row(ps_all, hits_all, days_all),
            "skipped": skipped, "partial": partial}
