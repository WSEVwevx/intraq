"""Session context from the saved snapshots: what changed today, where the levels stood at the open, and how
price has reacted at each kind of level.

  key_levels(summary)     the levels a trader watches, from one snapshot (index prices):
                          C1 C2 P1 P2 Ab1 (first expiry, the indicator's 'auto' chain), flip (its zero gamma),
                          ZG CW PW (all expiries) and the regime
  changes(snaps)          the day's steady changes, e.g. C1 29800 -> 29885 at 10:42 ET; a change counts once
                          it holds for two snapshots, so one-snapshot flickers are ignored. The two crossings, ZG and
                          flip, drift at every calculation: a quarter of the day's expected move, held for 5 minutes
  open_levels(snaps)      the day's one plan: the last calculation before today's cash open, the one the Alpha Ledger grades
  prior_levels(folder)    zero gamma and the walls at the close of each of the last few sessions (paste field H)
  prior_plans(folder)     the 9:30 plan of each of the last few sessions, by the same rule as today's (paste field HO)
  reaction_stats(...)     every past touch of each level kind, replayed on futures candles: did price hold
                          (no close beyond it within an hour) and how far it moved back away (the bounce)

Everything stays in index prices except the stats, which are measured on futures candles with the futures
factor (prices) and reported in futures points.
"""
from __future__ import annotations

import json
import math
import os
import statistics
from bisect import bisect_right
from datetime import date, datetime, timedelta, time, timezone
from pathlib import Path
from typing import Callable, Iterable, Iterator, Optional

from . import kept, marketcal, session_move
from .mapping import futures_price

WATCH = ("C1", "C2", "P1", "P2", "Ab1", "flip", "ZG", "CW", "PW")
STAT_KINDS = ("C1", "P1", "Ab1", "flip", "ZG", "CW", "PW")
CROSSINGS = ("flip", "ZG")               # they stand a little elsewhere at every calculation, so a change of theirs is one of
DRIFT = 0.25                             # a quarter of the day's expected move or more that has held for 5 minutes. Five seconds
HELD = timedelta(minutes=5, seconds=-5)  # less, or a calculation a few milliseconds early would leave it to the one after
PLAN_BACK = timedelta(hours=30)          # how far before the cash open the day's plan may come from (plan_window)
AT_BACK = timedelta(hours=30)            # how old the snapshot behind a past time's levels may be (levels_at, day_steps)
STEP_S = 300                             # seconds between the times of day_steps
THIN = 0.05                              # a rank under this part of the strongest's modeled gamma gets no line (dashboard/js/levels.js, the indicator)


def _p(v):
    return v.get("price") if isinstance(v, dict) else v


def key_levels(s: dict) -> dict:
    """The watched levels from one summary (index prices); missing ones are left out."""
    out: dict = {"regime": s.get("regime")}
    n = (s.get("extras") or {}).get("nearest") or {}
    rk = n.get("ranked") or n.get("ranked_etf") or {}            # index + ETF together; the ETF alone only without the index
    for side, code, k in (("call", "C", 2), ("put", "P", 2), ("abs", "Ab", 1)):
        for i, x in enumerate((rk.get(side) or [])[:k]):
            out[f"{code}{i + 1}"] = _p(x)
    if _p(n.get("zero_gamma")) is not None:
        out["flip"] = _p(n["zero_gamma"])
    for k, key in (("ZG", "zero_gamma"), ("CW", "call_wall"), ("PW", "put_wall")):
        if _p(s.get(key)) is not None:
            out[k] = _p(s[key])
    return out


def _ranks(s: dict) -> dict:
    n = (s.get("extras") or {}).get("nearest") or {}
    return n.get("ranked") or n.get("ranked_etf") or {}


def level_shares(s: dict) -> dict:
    """{"C1": 27.4}: how much of the first expiry's modeled net gamma stands behind each call and put level, in percent to a tenth, as the
    paste holds it. The By weight view draws a level as heavy as that. {} where the ranks were saved without shares."""
    return {f"{code}{i}": round(100 * x["share"], 1) for side, code in (("call", "C"), ("put", "P"))
            for i, x in enumerate(_ranks(s).get(side) or [], 1) if isinstance(x.get("share"), (int, float))}


def weaker_ranks(s: dict) -> dict:
    """C3 to C7 and P3 to P7 of one summary (index prices), those the pages and the indicator draw beside the watched levels: at
    least THIN of the strongest's modeled gamma, by the shares as the paste holds them (to a tenth of a percent). The strongest of all, as the
    indicator takes it: a name that is held (gexsys/steady.py) can stand before one that is a little stronger."""
    rk = _ranks(s)
    size = lambda x: round(100 * x["share"], 1) if isinstance(x.get("share"), (int, float)) else abs(x.get("value") or 0)
    top = max((size(x) for side in ("call", "put") for x in rk.get(side) or []), default=0)
    return {f"{code}{i}": _p(x) for side, code in (("call", "C"), ("put", "P"))
            for i, x in enumerate(rk.get(side) or [], 1) if i > 2 and _p(x) is not None and size(x) >= THIN * top}


def session_start(now: datetime) -> datetime:
    """Start of the futures session that contains `now`: 18:00 ET on the previous evening."""
    t = now.astimezone(marketcal.NY)
    start = datetime.combine(t.date(), time(18), marketcal.NY)
    return start if t >= start else start - timedelta(days=1)


def futures_day(now: datetime) -> date:
    """The newest trading date whose futures session (session_start of its cash open) has begun by now: the next day's from
    6 PM ET on, over a weekend or a holiday the last one's until the evening before the next."""
    d = marketcal.previous_trading_day(now.astimezone(marketcal.NY).date() + timedelta(days=2))      # tomorrow's at the latest
    return d if session_start(marketcal.rth_open_dt(d)) <= now else marketcal.previous_trading_day(d)


def _light(s: dict) -> dict:
    n = (s.get("extras") or {}).get("nearest") or {}
    trim = lambda rk: {side: (rk.get(side) or [])[:2] for side in ("call", "put", "abs")} if rk else rk
    mps, em = (s.get("extras") or {}).get("max_pain") or [], (s.get("extras") or {}).get("expected_move") or {}
    return {"asof": s["asof"], "status": s.get("status"), "regime": s.get("regime"), "zero_gamma": s.get("zero_gamma"), "backup": s.get("backup"),
            "call_wall": s.get("call_wall"), "put_wall": s.get("put_wall"), "abs_gamma": s.get("abs_gamma"),
            # for the Bias chart replay (gexsys/timeline.py): the mapping saved with it, or what estimates it
            "futures_map": s.get("futures_map"), "ref_price": s.get("ref_price"), "ref_time": s.get("ref_time"),
            # for the Cockpit's replay (levels_at): the day's expected move, index points
            "em_daily": em.get("daily_points"),
            "em_of": em.get("daily_iv_expiry") if em.get("daily_def") == session_move.DEF else None,      # the session it is the whole move of
            "mp0": mps[0].get("price") if n.get("label") == "0DTE" and mps else None,
            "why": s.get("why"),                         # gexsys/why.py: what moved each level since the pass before
            "weaker": weaker_ranks(s),                   # prices only: twelve days of them stay in memory
            "shares": level_shares(s),                   # how heavy each level was then (the By weight view of a past time)
            "extras": {"nearest": {"ranked": trim(n.get("ranked")), "ranked_etf": trim(n.get("ranked_etf")),
                                   "etf_share": n.get("etf_share"), "zero_gamma": n.get("zero_gamma")}}}


# Each file is parsed once and kept in the small form the readers here use (asof, status and what key_levels reads).
# Re-parsing every one of the day's files on every refresh, and 12 days of them for the hourly reaction stats, was
# 0.7 s and 3.2 s a refresh (perf_profile, 2026-11-13). 12 days of saved summaries for both markets is ~11,000.
LIGHT = kept.Reader("light", lambda f: _light(json.loads(f.read_text(encoding="utf-8"))), most=40_000)


def _entries(folder, want, newest_first: bool = False) -> list:
    try:
        with os.scandir(folder) as it:
            return sorted(filter(want, it), key=lambda e: e.name, reverse=newest_first)
    except OSError:                                 # no such folder yet
        return []


def _stamp(t: datetime) -> str:
    return f"{t.astimezone(timezone.utc):%Y%m%d%H%M%S_%f}"


def saved(folder: Path, since: datetime, until: Optional[datetime] = None, newest_first: bool = False, reader: Optional[kept.Reader] = None) -> Iterator:
    """The reduced form of every summary saved from `since` to `until`, in the order they were saved (or the newest first), or what
    another reader takes from it. A summary's folder and name are its own time (gexsys/storage.py), so the others are not even
    opened. One that cannot be read is left out."""
    reader = reader or LIGHT
    lo, hi = _stamp(since), _stamp(until) if until else "99999999"
    in_time = lambda at: not at[8:14].isdigit() or lo <= at <= hi                    # another name says nothing: it is read
    for day in _entries(folder, lambda e: len(e.name) == 8 and lo[:8] <= e.name <= hi[:8] and e.is_dir(), newest_first):
        for f in _entries(day.path, lambda e: e.name.endswith(".json") and not e.name.endswith(".chain.json")
                          and in_time(day.name + e.name[:13]), newest_first):
            try:
                yield reader.get(f)
            except (OSError, ValueError, KeyError, AttributeError, TypeError, IndexError):      # not one of ours: null, a list, a price missing
                continue
        reader.keep(day.path)


def summaries_since(folder: Path, since: datetime, until: Optional[datetime] = None) -> list:
    """Saved summaries (not raw chains) with since <= asof (<= until), oldest first. Each is the reduced form above: what the
    session and reaction-stat readers use, nothing else."""
    return sorted(_usable(folder, since, until), key=lambda s: s["asof"])


def _usable(folder: Path, since: datetime, until: Optional[datetime] = None, newest_first: bool = False) -> Iterator[dict]:
    for s in saved(folder, since, until, newest_first):
        try:
            at = datetime.fromisoformat(s["asof"])
        except ValueError:                          # a time that is none
            continue
        if since <= at and (until is None or at <= until) and s.get("status") != "UNAVAILABLE":
            yield s


def levels_at(folder: Path, t: datetime, back: timedelta = AT_BACK) -> Optional[dict]:
    """The levels as the newest saved snapshot at or before t had them (never one after t), the watched ones and the weaker ranks
    that get a line, in futures prices with the mapping saved with that snapshot (the Cockpit's replay): {"asof", "regime",
    "levels", "shares" (level_shares), "sigma", "space"};
    None when no usable snapshot was saved in the `back` window before t."""
    snaps = summaries_since(folder, t - back, t)
    return _as_answered(snaps[-1]) if snaps else None


def _as_answered(s: dict) -> dict:
    """One saved snapshot as levels_at answers it."""
    fm = s.get("futures_map") or {}
    f, o = (fm["factor"], fm.get("offset") or 0.0) if isinstance(fm.get("factor"), (int, float)) else (None, None)
    fut = (lambda p: futures_price(p, f, o)) if f is not None else (lambda p: p)
    lv = key_levels(s)
    em = s.get("em_daily")
    levels = {k: fut(v) for k, v in {**lv, **s.get("weaker", {})}.items() if isinstance(v, (int, float))}
    return {"asof": s["asof"], "regime": lv.pop("regime", None), "space": "futures" if f is not None else "index",
            "levels": levels, "shares": {k: v for k, v in s.get("shares", {}).items() if k in levels},
            "sigma": (em * f if f is not None else em) if isinstance(em, (int, float)) else None}


def whole_move(snaps: list, d: date, opens: datetime) -> Optional[float]:
    """Session d's whole expected move, priced at the close before it (gexsys/session_move.py), in points of the future: by the newest of these
    calculations made by its open that holds it, else by the first after it. The number is held, so only the futures ratio differs between them. None: none
    holds it. What the cloud's captures have is the move of the hours then left, no measure for the day."""
    own = [s for s in snaps if s.get("em_of") == d.isoformat() and s.get("em_daily") and (s.get("futures_map") or {}).get("factor")]
    by = [s for s in own if datetime.fromisoformat(s["asof"]) <= opens]
    return _as_answered((by or own[:1])[-1])["sigma"] if own else None


def day_steps(snaps: list, start: datetime, close: datetime, now: datetime) -> list:
    """What levels_at answers every 5 minutes on the clock from start to close, and at the close itself, as far as now has
    come: [{"t" (unix s), "asof", "regime", "levels", "shares", "sigma"}]. `snaps` are the saved ones from AT_BACK before start on
    (summaries_since), read once for all of them. A time is left out when no usable snapshot was saved in the AT_BACK before
    it, or the newest of them has no futures mapping."""
    at = [datetime.fromisoformat(s["asof"]) for s in snaps]
    first, last = int(start.timestamp()), int(min(now, close).timestamp())
    out = []
    for t in sorted({*range(first, last + 1, STEP_S), *([last] if close <= now else [])}):
        when = datetime.fromtimestamp(t, timezone.utc)
        i = bisect_right(at, when)                              # how many were saved at or before it
        if i and when - at[i - 1] <= AT_BACK:
            a = _as_answered(snaps[i - 1])
            if a.pop("space") == "futures":
                out.append({"t": t, **a})
    return out


STEP_PCT, STEP_ETF = 0.001, 0.7


def ratio_step(c: dict) -> bool:
    """This change is the ETF ratio alone, not a move: the same QQQ / SPY contracts counted at the next listed index
    strike because the ratio's wobble carried them past the midpoint (23 Dec 2026: nearly all of the NQ put wall's
    changes, two strikes in turn). True when the level went at most 0.1% of its price and the split gives the ETF
    conversion at least 70% of the gamma change at both strikes. A change without a split is never called one."""
    w = c.get("why") or {}
    if w.get("kind") != "strike" or abs(c["to"] - c["frm"]) > STEP_PCT * c["to"]:
        return False
    moved = [(p["etf"], p["after"] - p["before"]) for p in (w["new"], w["old"])]
    return all(d and e / d >= STEP_ETF for e, d in moved)


def _origin(vals: list, em: Optional[float], base: int, i: int, held: list) -> Optional[int]:
    """Where a crossing came from, if it has moved: the readings `held`, from i on, all stand DRIFT of the expected move or more from
    its place (reading `base`), on the same side. Then the latest reading before them that was still nearer to the place than that
    and that they have all left that far. None: it is about where it was."""
    far, place = DRIFT * (em or math.inf), vals[base]
    left = lambda v: None not in held and (min(held) - v >= far or v - max(held) >= far)
    if not left(place):
        return None
    return next(j for j in range(i - 1, base - 1, -1) if vals[j] is not None and abs(vals[j] - place) < far and left(vals[j]))


def _drifts(vals: list, ems: list, at: list) -> tuple[list, Optional[tuple]]:
    """([(i, j)], pending) by docs/METHODOLOGY.md, "When a crossing has moved": the readings i at which a crossing left its last listed
    place for HELD or longer, each with the reading j it came from (_origin); pending: such a pair with less than HELD behind it.
    ems, at: the day's expected move and the time of each reading."""
    out, base, pending = [], None, None
    for i, v in enumerate(vals):
        if v is None:
            continue
        if base is None:
            base = i
            continue
        c = next((n for n in range(i + 1, len(vals)) if at[n] - at[i] >= HELD), None)
        j = _origin(vals, ems[i], base, i, vals[i:] if c is None else vals[i:c + 1])
        if j is None:
            continue
        if c is None:
            pending = pending or (i, j)
        else:
            out.append((i, j))
            base = i
    return out, pending


def _summed(k: str, snaps: list, vals: list) -> Optional[dict]:
    """The splits (gexsys/why.py) of crossing k from the first of these snapshots to the last, added up: each adds up to its own
    step, so they do to the whole. The first expiry's end in between is the reason by itself, the crossing is another one's from
    there on. None where a split is missing: the app had started again, or there was no crossing for a while."""
    got = []
    for a, b, v0, v1 in zip(snaps, snaps[1:], vals, vals[1:]):
        w = b.get("why") or {}
        e = (w.get("levels") or {}).get(k) if w.get("prev") == a["asof"] else None
        got.append((w, e, w.get("prev") == a["asof"] and v0 is not None and v0 == v1))
    odd = next(((w, e) for w, e, _ in got if e and e.get("kind") != "crossing"), None)
    if odd:
        return dict(odd[1], px=odd[0].get("px"))
    if not all(e or same for _, e, same in got):
        return None
    px = [got[0][0].get("px"), got[-1][0].get("px")]
    out = {"kind": "crossing", "before": vals[0], "after": vals[-1], "px": [px[0][0], px[1][1]] if all(px) else None,
           **{p: sum(e[p] for _, e, _ in got if e) for p in ("oi", "price", "etf", "chain", "iv_time")}}
    if len(got) == 1 and got[0][0].get("exp0"):
        out["exp0"] = got[0][0]["exp0"]
    return out


def changes(snaps: Iterable[dict]) -> list:
    """[{t, what, frm, to, map, why?}] newest first: a watched level (or the regime) moved and the new value held for
    two snapshots in a row. `map` is the futures mapping saved with the snapshot of the change (None if none). `why`
    (gexsys/why.py) is the split saved with that snapshot, kept only when it was made against the snapshot just
    before it and from the value shown as `frm` (a change across a missing value has none). A level that stood at a third
    value for one snapshot on its way has `via` instead: the split saved with it is of its last step only (47 of NQ's 120
    changes of 24 Dec 2026, which had no reason at all). The two crossings practically never hold a value twice and go by
    _drifts: `frm` is where one stood before, `since` when that was if it took more than one snapshot, and `why` the splits
    since then added up. Every change is in the list: a cut at 40 left the page saying "40 changes since 6:00 PM" while NQ
    had 118 by 1:45 PM (23 Dec 2026)."""
    snaps = list(snaps)
    seq = [(s["asof"], key_levels(s), s.get("futures_map")) for s in snaps]
    ems, at = [s.get("em_daily") for s in snaps], [datetime.fromisoformat(s["asof"]) for s in snaps]
    out = []
    for k in CROSSINGS:                              # until 28 Dec 2026 they had to hold the same value too, and never were in the list
        vals = [lv.get(k) for _, lv, _ in seq]
        for i, j in _drifts(vals, ems, at)[0]:
            c = {"t": seq[i][0], "what": k, "frm": vals[j], "to": vals[i], "map": seq[i][2]}
            if w := _summed(k, snaps[j:i + 1], vals[j:i + 1]):
                c["why"] = w
            if j < i - 1:
                c["since"] = seq[j][0]
            out.append(c)
    for k in (*(k for k in WATCH if k not in CROSSINGS), "regime"):
        cur = None
        vals = [(t, lv.get(k)) for t, lv, _ in seq]
        for i, (t, v) in enumerate(vals):
            if v is None:
                continue
            if cur is None:
                cur = v
                continue
            nxt = vals[i + 1][1] if i + 1 < len(vals) else None
            if v != cur and nxt == v:
                c = {"t": t, "what": k, "frm": cur, "to": v, "map": seq[i][2]}
                w = snaps[i].get("why") or {}
                if i and w.get("prev") == seq[i - 1][0] and vals[i - 1][1] == cur and k in (w.get("levels") or {}):
                    c["why"] = dict(w["levels"][k], px=w.get("px"), **({"exp0": w["exp0"]} if w.get("exp0") else {}))
                elif k != "regime" and vals[i - 1][1] not in (None, cur):
                    c["via"] = vals[i - 1][1]
                out.append(c)
                cur = v
    out.sort(key=lambda c: c["t"], reverse=True)
    return out


def unconfirmed(snaps: Iterable[dict]) -> list:
    """[{t, what, frm, to, map}] of the newest snapshot: a level (or the regime) that differs from its last steady value and has
    been read there only once, so changes() does not list it yet while the page already shows it; a crossing as far from its
    last place as counts there, but not for as long yet."""
    snaps = list(snaps)
    if not snaps:
        return []
    now, out = key_levels(snaps[-1]), []
    fm = snaps[-1].get("futures_map")
    for k in WATCH + ("regime",):
        if now.get(k) is None:
            continue
        cur, vals = None, [key_levels(s).get(k) for s in snaps[:-1]]        # cur: the steady value, as changes() keeps it
        if k in CROSSINGS:
            new = _drifts([*vals, now[k]], [s.get("em_daily") for s in snaps], [datetime.fromisoformat(s["asof"]) for s in snaps])[1]
            if new:
                out.append({"t": snaps[-1]["asof"], "what": k, "frm": vals[new[1]], "to": now[k], "map": fm})
            continue
        for i, v in enumerate(vals):
            if v is not None and (cur is None or (v != cur and i + 1 < len(vals) and vals[i + 1] == v)):
                cur = v
        if cur is not None and now[k] != cur and now[k] != vals[-1]:
            out.append({"t": snaps[-1]["asof"], "what": k, "frm": cur, "to": now[k], "map": fm})
    return out


def plan_window(d: date) -> tuple[datetime, datetime]:
    """(from, to): session d's plan is the last calculation in [from, to), to being its cash open. From the evening before
    or later, never the previous MORNING, whose data is a day old (30 hours alone reached it)."""
    o = marketcal.rth_open_dt(d)
    return max(o - PLAN_BACK, marketcal.rth_close_dt(marketcal.previous_trading_day(d))), o


def open_map(snaps: Iterable[dict], open_: datetime, plan: dict) -> Optional[dict]:
    """The futures mapping frozen at an open: the first one saved in the hour after it, else the plan's own. The Cockpit
    prices the day's plan with it, and the Alpha Ledger reads that plan with it (gexpro/context.py pre_open)."""
    return next((s["futures_map"] for s in snaps if s.get("futures_map")
                 and open_ <= datetime.fromisoformat(s["asof"]) <= open_ + timedelta(hours=1)), None) or plan.get("futures_map")


def open_levels(snaps: Iterable[dict], now: datetime) -> Optional[dict]:
    """The day's one plan (plan_of), from the cash open until the evening session change; None outside those hours."""
    t = now.astimezone(marketcal.NY)
    if not marketcal.is_trading_day(t.date()) or not marketcal.RTH_OPEN <= t.time() < marketcal.GLOBEX_REOPEN:
        return None
    snaps, (lo, _) = list(snaps), plan_window(t.date())
    return plan_of(t.date(), (s for s in reversed(snaps) if datetime.fromisoformat(s["asof"]) >= lo), snaps)


def plan_of(d: date, before: Iterable[dict], after: Iterable[dict]) -> Optional[dict]:
    """Session d's one plan: the levels of the last calculation before its cash open, the same one the Alpha Ledger freezes
    and grades, Quant's odds start from and the saved 9:30 paste holds (gexpro/context.py pre_open). Until 24 Dec 2026 it
    was the first calculation after the open: at 9:31 AM ET that day the Cockpit's plan had NQ's put wall at another strike
    than the graded plan. A calculation from the folder's own chain comes before a stand-in's (`backup`). None when none was
    saved before the open. `map` is the futures mapping frozen at the open (open_map).
    `before`: the calculations of the plan's window, newest first; `after`: those of the hour after the open, oldest first.
    Neither is read further than needed, and one from the other side of the open changes nothing."""
    o, plan = marketcal.rth_open_dt(d), None
    for s in before:
        if s.get("em_daily") and datetime.fromisoformat(s["asof"]) < o:
            plan = plan or s
            if not s.get("backup"):
                plan = s
                break
    return plan and dict(key_levels(plan), asof=plan["asof"], map=open_map(after, o, plan))


def reaction_stats(snaps: list, candles: list, factor: float, offset: float = 0.0,
                   tol_pct: float = 0.0002, break_pct: float = 0.0005, horizon: int = 12, gap: int = 6) -> dict:
    """{kind: {n, held, bounce}} from every touch of each level kind on the candles ([t, o, h, l, c], one bar
    each, e.g. 5 minutes).

    A touch: a bar reaching within tol of the level in force at that time (the latest snapshot before the
    bar), at least `gap` bars after the previous touch of that kind. Held: no close beyond the level by
    break_pct within `horizon` bars (an hour on 5-minute bars). Bounce: the furthest price then moved back
    away from the level on the side it came from, in futures points. Median bounce over held touches.

    Each level is priced with the futures mapping saved with its own snapshot; `factor` and `offset` (now's) serve only a
    snapshot without one. Until 23 Dec 2026 now's ratio priced every past level: the ratio moves more than a touch's
    0.02% from day to day, and by about 1% at a roll, so touches were counted at prices the level never had."""
    if not snaps or not candles or not factor:
        return {}
    own = lambda fm: (fm["factor"], fm.get("offset") or 0.0) if fm and fm.get("factor") else (factor, offset)
    seq = [(datetime.fromisoformat(s["asof"]).timestamp(), key_levels(s), own(s.get("futures_map"))) for s in snaps]
    res: dict = {k: {"n": 0, "held": 0, "b": []} for k in STAT_KINDS}
    last_touch = {k: -10 ** 9 for k in STAT_KINDS}
    j = -1
    for i, (t, o, h, lo, c, *_) in enumerate(candles):      # [t, o, h, l, c] or with volume (heatmap VWAP)
        while j + 1 < len(seq) and seq[j + 1][0] <= t:
            j += 1
        if j < 0 or i == 0:
            continue
        prev_close = candles[i - 1][4]
        for k in STAT_KINDS:
            v = seq[j][1].get(k)
            if v is None:
                continue
            lv = v * seq[j][2][0] + seq[j][2][1]
            tol, brk = lv * tol_pct, lv * break_pct
            if not (lo <= lv + tol and h >= lv - tol) or i - last_touch[k] < gap:
                continue
            last_touch[k] = i
            above = prev_close >= lv                        # approached from above: a support test
            after = candles[i + 1:i + 1 + horizon]
            if len(after) < horizon // 2:
                continue                                    # too recent to judge
            broke = any((x[4] < lv - brk) if above else (x[4] > lv + brk) for x in after)
            r = res[k]
            r["n"] += 1
            if not broke:
                r["held"] += 1
                r["b"].append(max((x[2] - lv) if above else (lv - x[3]) for x in after))
    return {k: {"n": r["n"], "held": r["held"], "bounce": round(statistics.median(r["b"]), 1) if r["b"] else None}
            for k, r in res.items() if r["n"]}


def stats_token(stats: dict) -> str:
    """S token for the paste: kind:touches:held:median bounce, e.g. C1:10:7:18.5,P1:6:4:22"""
    return ",".join(f"{k}:{v['n']}:{v['held']}:{'' if v['bounce'] is None else v['bounce']}" for k, v in stats.items())


CLOSED_QUOTE = "quoted price (the market is closed"       # the engine's label (reference_source) for a price read after hours


def untimed_close(s: dict) -> bool:
    """An after-hours reading priced on a quote that carries no time: Tradier's NDX until about 6 PM ET, 0.04% to 0.77%
    from the official close on 14-21 Dec 2026 (its walls and zero gamma move with that price). It is no session's close."""
    src = str((s.get("forward") or {}).get("reference_source") or "")
    return s.get("chain") == "tradier" and src.startswith(CLOSED_QUOTE) and not s.get("ref_time")


def _official_close(s: dict) -> bool:
    return str((s.get("forward") or {}).get("reference_source") or "").startswith(CLOSED_QUOTE) and bool(s.get("ref_time"))


def close_snapshot(folder: Path, d: date) -> Optional[dict]:
    """The levels at session d's close: the last usable snapshot from its open to 20 minutes after its close (the free
    data runs 15 minutes late). When the newest ones there are priced on an untimed quote (untimed_close), the evening's
    first reading priced on the official close stands in; without one, the last reading before them."""
    lo, hi = marketcal.rth_open_dt(d), marketcal.rth_close_dt(d) + timedelta(minutes=20)
    s = _session_snapshot(folder, lo, hi)
    if s is None or not untimed_close(s):
        return s
    night = datetime.combine(d + timedelta(days=1), datetime.min.time(), marketcal.NY)
    return _session_snapshot(folder, hi, night, _official_close, first=True) or \
        _session_snapshot(folder, lo, hi, lambda x: not untimed_close(x))


def _session_snapshot(folder: Path, lo: datetime, hi: datetime, keep=None, first: bool = False) -> Optional[dict]:
    """The last usable saved summary with lo <= asof <= hi (the first with `first`; only those `keep` accepts, when
    given). Files are named by their UTC asof (HHMMSS_us), so only the folders of those UTC days are listed, and files
    are read only until one fits."""
    a, b = lo.astimezone(timezone.utc), hi.astimezone(timezone.utc)
    days, found = sorted({a.date(), b.date()}, reverse=True), None
    for day in days:
        for f in sorted((folder / day.strftime("%Y%m%d")).glob("*.json"), reverse=True):
            if f.name.endswith(".chain.json"):
                continue
            try:
                s = json.loads(f.read_text(encoding="utf-8"))
                t = datetime.fromisoformat(s["asof"])
            except (OSError, ValueError, KeyError):
                continue
            if t < a:
                break                                        # older than the window: nothing earlier in this folder fits
            if t <= b and s.get("status") != "UNAVAILABLE" and (keep is None or keep(s)):
                if not first:
                    return s
                found = s
    return found


def _closed(now: datetime, n: int, levels: Callable[[date], Optional[dict]]) -> list:
    """[(date, its levels), ...] newest first for the last n cash sessions that have closed, looking back 16 days; a session
    without any is left out."""
    out, today = [], now.astimezone(marketcal.NY).date()
    for d in (today - timedelta(days=k) for k in range(16)):
        if len(out) < n and marketcal.is_trading_day(d) and marketcal.rth_close_dt(d) <= now:
            lv = levels(d)
            if lv:
                out.append((d, lv))
    return out


def prior_levels(folder: Path, now: datetime, n: int = 5) -> list:
    """[(date, {"ZG", "CW", "PW"}), ...] newest first for the last n cash sessions that have closed: each from the
    snapshot of that session's close (close_snapshot)."""
    def at_close(d: date) -> dict:
        lv = key_levels(close_snapshot(folder, d) or {})
        return {k: lv[k] for k in ("ZG", "CW", "PW") if lv.get(k) is not None}
    return _closed(now, n, at_close)


def prior_plans(folder: Path, now: datetime, n: int = 5) -> list:
    """[(date, its plan), ...] newest first for the last n cash sessions that have closed: the plan each had at its own 9:30
    (plan_of), with the futures mapping frozen there."""
    def at_open(d: date) -> Optional[dict]:
        lo, o = plan_window(d)
        return plan_of(d, _usable(folder, lo, o, newest_first=True), _usable(folder, o, o + timedelta(hours=1)))
    return _closed(now, n, at_open)


def history_token(prior: list) -> str:
    """H token: past sessions' closing levels in index prices, newest first, "yyyymmdd:zg:cw:pw" (a level that
    was missing is left empty), e.g. 20261104:29293.0:28810.0:28100.0,20261103:29120.5:28800.0:27900.0"""
    f = lambda v: "" if v is None else f"{v:.1f}"
    return ",".join(f"{d:%Y%m%d}:{f(lv.get('ZG'))}:{f(lv.get('CW'))}:{f(lv.get('PW'))}" for d, lv in prior)


def open_token(lv: dict) -> str:
    """O token: the open's levels in index prices, e.g. C1:29800.00,P1:29560.00,Ab1:29700.00,flip:29470.00"""
    return ",".join(f"{k}:{lv[k]:.2f}" for k in ("C1", "P1", "Ab1", "flip") if lv.get(k) is not None)


def ratio_token(plan: Optional[dict]) -> str:
    """fo token: the futures / index ratio frozen at that plan's open, e.g. 1.008123 ("" without one). Six decimals are a
    hundredth of a point on NQ."""
    m = (plan or {}).get("map") or {}
    return f"{m['factor']:.6f}" if m.get("factor") and (m.get("method") or "ratio") == "ratio" else ""


def plans_token(prior: list) -> str:
    """HO token: past sessions' 9:30 plans in index prices, newest first, "yyyymmdd:ratio:C1:P1:cw:pw:flip" with the ratio
    frozen at that open, e.g. 20261104:1.008123:29300:28600:29500:28100:28812.4. Whatever was missing is left empty; a plan
    without a 0DTE flip names its zero gamma there, marked z."""
    f = lambda v, mark="": "" if v is None else mark + f"{v:.1f}".removesuffix(".0")
    return ",".join(":".join([f"{d:%Y%m%d}", ratio_token(lv), *(f(lv.get(k)) for k in ("C1", "P1", "CW", "PW")),
                              f(lv.get("flip")) or f(lv.get("ZG"), "z")]) for d, lv in prior)
