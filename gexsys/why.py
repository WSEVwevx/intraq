"""Why a level moved (Phase 5, owner 19 Dec 2026): each change on the change feed split into what moved it.

At every pass the app keeps the engine's own rows; when a watched level differs from the previous pass of the same
market and source, the two passes are compared one input at a time, in this fixed order:
  X0  the previous pass as it was (its price, its contracts' IV and time, its open interest, its ETF conversion)
  X1  X0 without the contracts that left the engine's rows (an expiry that ended, open interest gone)
  X2  X1 with this pass's open interest, contract by contract   -> open interest  = m(X2) - m(X1)
  X3  X2 at this pass's price                                    -> price          = m(X3) - m(X2)
  X4  X3 with this pass's ETF conversion (QQQ / SPY strikes,     -> ETF conversion = m(X4) - m(X3)
      open interest and grouping on the index strikes)
  X5  X4 with the contracts that joined (a new listing), as this pass has them
  X6  this pass as it is: the contracts in both passes take      -> IV and time    = m(X6) - m(X5)
      their new IV, time to expiry and forward
  contracts in or out = (m(X1) - m(X0)) + (m(X5) - m(X4)): the ones that left go first, at the old price and time,
  so they never sit in the price part; the ones that joined come in after the ETF conversion, with their own terms.
The parts add up to the whole change exactly. An ETF option's open interest in index terms is its own open interest
/ ratio, and its strike its own strike x ratio (gexsys/providers/common.py merge_etf, rebase_etf): so in X2 it takes
this pass's own open interest in the previous pass's conversion (open interest x strike is the same in every
conversion), and a moved ratio lands in the ETF part, never in open interest. Tradier's open interest is fixed for
the session (17 Dec 2026: no NDX contract changed between 2:47 and 3:59 PM ET), so during the session the
open-interest part is zero; it changes at the first pass after the overnight update.

m is the measure that picked the level (gexsys/levels.py, gexsys/extras.py), at the strike itself:
  C1 C2 P1 P2   net gamma at the strike, the first expiry's contracts
  Ab1           total gamma (|calls| + |puts|) at the strike, the first expiry
  CW / PW       call / put gamma at the strike, every expiry in the basket
  ZG / flip     the zero-gamma crossing (every expiry / the first expiry): the engine's grid, profile and rule
A ranked level (C1..Ab1) also counts neighbouring strikes within a band; the split is of the strike's own gamma.
For a strike level both strikes are split: the new one (why it now leads) and the old one (why it fell back).
In the cash session such a level is held (gexsys/steady.py): it moves some minutes after its gamma did, so what the last minute changed is
not why. Its split is made against a pass at least WAITS old instead, and says so: entry["over"] = {"from": that pass's time, "px"}.
Every contract is repriced with the engine's own terms (engine.profile_term: sticky strike, its IV, time, forward),
and X0 and X6 must reproduce the two passes' own numbers; when they do not, the entry says so instead of giving parts.
Strike values are in the engine's unit ($ per 1% move), crossings and prices in index points.
"""
from __future__ import annotations

import dataclasses
import math
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from . import engine as eng
from .models import OptionType
from .session import key_levels

STRIKE = {"C1": ("net", True), "C2": ("net", True), "P1": ("net", True), "P2": ("net", True), "Ab1": ("abs", True),
          "CW": ("call", False), "PW": ("put", False)}
CROSSING = {"ZG": False, "flip": True}           # True: the first expiry only
PARTS = ("oi", "price", "etf", "chain", "iv_time")
TOL = 1e-9                                       # X0 / X6 strike values against the passes' own, x the gross
ZG_TOL = 1e-6                                    # X0 / X6 crossings against the passes' own, x the price

WAITS = timedelta(minutes=10)
REACH = 0.08                                      # of such an older pass only the strikes this near its price are kept; a wall further out keeps the last minute's split

_LOCK = threading.Lock()
_PREV: dict = {}                                  # store key -> the last usable pass of that market and source
_BACK: dict = {}                                  # store key -> the two newest passes that are WAITS apart, so that one of them is 10 to 20 minutes old


@dataclass
class Pass:
    asof: str
    spot: float
    rows: list
    snap: object
    cfg: object
    exp0: Optional[str]
    levels: dict
    through: dict = field(default_factory=dict)   # {wall price is past and that still waits: since when}


def _value(term: tuple, p: float, unit: str) -> float:
    """One contract's exposure at price p from its profile terms: engine._profile_loop's arithmetic, term for term."""
    k, drift, vs, dq, vol, sq, w, mult = term
    d1 = (math.log(p / k) + drift) / vs
    return w * (dq * (math.exp(-0.5 * d1 * d1) / eng.pricing.SQRT_2PI) / (p * vol * sq)) * mult * eng.unit_scale(unit, p)


def _side(c) -> str:
    return "call" if c.option_type == OptionType.CALL else "put"


def _first(r, exp0: Optional[str]) -> bool:
    return exp0 is not None and r.contract.expiration.date().isoformat() == exp0[:10]


def _etf(c) -> bool:
    return c.div_yield is not None                # a converted ETF option (the test rebase_etf uses)


def _states(a: Pass, b: Pass, first: bool) -> list:
    """[(price, [(strike it groups at, side, terms)])] for X0..X6."""
    pick = (lambda r, p: _first(r, p.exp0)) if first else (lambda r, p: True)
    ra = [r for r in a.rows if r.iv and r.iv > 0 and pick(r, a)]
    rb = [r for r in b.rows if r.iv and r.iv > 0 and pick(r, b)]
    now = {r.contract.symbol: r.contract for r in b.rows}

    def oi(c):
        cb = now.get(c.symbol)
        return cb.open_interest * cb.strike / c.strike if _etf(c) else cb.open_interest

    def conv(r):
        c, cb = r.contract, now[r.contract.symbol]
        if not _etf(c):
            return c.level_strike, _side(c), eng.profile_term(r, a.snap, oi=oi(c))
        return cb.level_strike, _side(c), eng.profile_term(r, a.snap, strike=cb.strike, oi=cb.open_interest)

    in_a, in_b = {r.contract.symbol for r in ra}, {r.contract.symbol for r in rb}
    stay = [r for r in ra if r.contract.symbol in in_b]
    x0 = [(r.contract.level_strike, _side(r.contract), eng.profile_term(r, a.snap)) for r in ra]
    x1 = [(r.contract.level_strike, _side(r.contract), eng.profile_term(r, a.snap)) for r in stay]
    x2 = [(r.contract.level_strike, _side(r.contract), eng.profile_term(r, a.snap, oi=oi(r.contract))) for r in stay]
    x4 = [conv(r) for r in stay]
    x6 = [(r.contract.level_strike, _side(r.contract), eng.profile_term(r, b.snap)) for r in rb]
    x5 = x4 + [x for r, x in zip(rb, x6) if r.contract.symbol not in in_a]
    return [(a.spot, x0), (a.spot, x1), (a.spot, x2), (b.spot, x2), (b.spot, x4), (b.spot, x5), (b.spot, x6)]


def _by_strike(terms: list) -> dict:
    out: dict = {}
    for k, side, t in terms:
        out.setdefault(k, []).append((side, t))
    return out


def _measure(state, strike: float, what: str, unit: str, index: dict) -> float:
    p, terms = state
    key = id(terms)
    if key not in index:
        index[key] = _by_strike(terms)
    tot = 0.0
    for side, t in index[key].get(strike, ()):
        if what in ("call", "put") and side != what:
            continue
        v = _value(t, p, unit)
        tot += abs(v) if what == "abs" else v
    return tot


def _crossing(state, cfg) -> Optional[float]:
    """The engine's zero gamma for these terms: its grid around the price, its profile sum, the crossing nearest
    the price; None without a crossing."""
    p, terms = state
    if not terms:
        return None
    lo, hi, n = p * (1 - cfg.grid_pct), p * (1 + cfg.grid_pct), cfg.grid_steps
    grid = [lo + (hi - lo) * i / (n - 1) for i in range(n)]
    prep = [t for _, _, t in terms]
    prof = eng._profile_numpy(prep, grid, cfg.unit) if eng._np is not None and len(prep) >= eng.NUMPY_MIN \
        else eng._profile_loop(prep, grid, cfg.unit)
    xs = eng.find_crossings(prof)
    return min(xs, key=lambda x: abs(x - p)) if xs else None


def _parts(v: list) -> dict:
    return {"before": v[0], "after": v[6], "oi": v[2] - v[1], "price": v[3] - v[2], "etf": v[4] - v[3],
            "chain": (v[1] - v[0]) + (v[5] - v[4]), "iv_time": v[6] - v[5]}


def _own(p: Pass, first: bool) -> dict:
    """The pass's own per-strike numbers (from the engine's exposures), for the X0 / X6 check."""
    out: dict = {}
    for r in p.rows:
        if first and not _first(r, p.exp0):
            continue
        d = out.setdefault(r.contract.level_strike, {"call": 0.0, "put": 0.0, "net": 0.0, "abs": 0.0})
        d[_side(r.contract)] += r.exposure
        d["net"] += r.exposure
        d["abs"] += abs(r.exposure)
    return out


def explain(a: Pass, b: Pass, moved: Optional[dict] = None) -> dict:
    """{level: entry} for every watched level whose value differs between pass a (earlier) and pass b; moved {level: (from, to)}: for these
    moves instead, which came later than a."""
    out: dict = {}
    states: dict = {}
    index: dict = {}                              # id(terms) -> {strike: [(side, terms)]}, built once a state
    own: dict = {}
    for name in [*STRIKE, *CROSSING]:
        va, vb = (a.levels.get(name), b.levels.get(name)) if moved is None else moved.get(name, (None, None))
        if va is None or vb is None or va == vb:
            continue
        first = STRIKE[name][1] if name in STRIKE else CROSSING[name]
        if first and a.exp0 != b.exp0:
            out[name] = {"kind": "expiry", "was": a.exp0, "now": b.exp0}        # the level of another expiry: nothing to split
            continue
        if first not in states:
            states[first] = _states(a, b, first)
        st = states[first]
        if name in CROSSING:
            z = [_crossing(s, b.cfg) for s in st]
            same = lambda x, v: x is not None and abs(x - v) <= ZG_TOL * abs(v)
            if not (same(z[0], va) and same(z[6], vb)):
                out[name] = {"unavailable": "the recount of the two passes' zero gamma differs from the engine's"}
            elif None in z:
                out[name] = {"unavailable": "no zero-gamma crossing at a step between the two passes"}
            else:
                out[name] = dict(_parts(z), kind="crossing")
            continue
        what = STRIKE[name][0]
        if first not in own:
            own[first] = (_own(a, first), _own(b, first))
        own_a, own_b = own[first]
        gross = sum(abs(r.exposure) for r in b.rows) or 1.0
        if vb not in own_b or va not in own_a:
            # the level was picked (by the first-expiry sub-compute, or the walls) at a strike these rows do not hold:
            # an all-zero recount would match the rows and still say nothing about the level
            out[name] = {"unavailable": "the pass's contracts hold no gamma at the level's strike"}
            continue
        entry: dict = {"kind": "strike", "measure": what}
        for tag, k in (("new", vb), ("old", va)):
            v = [_measure(s, k, what, b.cfg.unit, index) for s in st]
            if (abs(v[0] - own_a.get(k, {}).get(what, 0.0)) > TOL * gross
                    or abs(v[6] - own_b.get(k, {}).get(what, 0.0)) > TOL * gross):
                entry = {"unavailable": "the recount of the two passes' strike values differs from the engine's"}
                break
            entry[tag] = _parts(v)
        out[name] = entry
    return out


def _t(iso: str) -> datetime:
    return datetime.fromisoformat(iso)


def why_points(entry: dict, factor: float, offset: float = 0.0) -> dict:
    """An entry for the page in futures terms, with the change's own mapping: prices (the reference before and after,
    a crossing before and after) x factor + offset, a crossing's parts (differences) x factor; a strike entry's values
    are dollars and stay as they are."""
    out, fut = dict(entry), lambda px: [x * factor + offset for x in px]
    if isinstance(out.get("px"), list):
        out["px"] = fut(out["px"])
    if out.get("over"):
        out["over"] = dict(out["over"], px=fut(out["over"]["px"]))
    if out.get("kind") == "crossing":
        out.update({k: out[k] * factor + offset for k in ("before", "after")})
        out.update({k: out[k] * factor for k in PARTS if k in out})
    return out


def latest(key: str) -> Optional[Pass]:
    """The newest usable pass of a store key (NQ-TRADIER), with every contract's gamma; None before the first."""
    with _LOCK:
        return _PREV.get(key)


def offer(key: str, res, snap, cfg, summary: dict) -> Optional[dict]:
    """Remember this pass (store key = market-source) and return {"prev", "unit", "px", "levels"} against the
    previous usable pass of the same key, or None (no previous pass in this app run, or no level moved)."""
    if res.status == "UNAVAILABLE" or not res.rows:
        return None
    n = (summary.get("extras") or {}).get("nearest") or {}
    cur = Pass(summary["asof"], res.spot, res.rows, snap, cfg, n.get("expiration"), key_levels(summary),
               {k: summary[w]["crossed"]["since"] for k, w in (("CW", "call_wall"), ("PW", "put_wall")) if (summary.get(w) or {}).get("crossed")})
    with _LOCK:
        prev = _PREV.get(key)
        if prev is not None and _t(prev.asof) >= _t(cur.asof):
            return None          # an older or repeated pass (a catch-up rebuild, an audit replay) never replaces a newer
        _PREV[key] = cur
        back, age = _BACK.setdefault(key, []), lambda p: _t(cur.asof) - _t(p.asof)
        if not back or age(back[-1]) >= WAITS:
            near = [r for r in res.rows if abs(r.contract.level_strike / res.spot - 1) <= REACH]
            back.append(dataclasses.replace(cur, rows=near, snap=dataclasses.replace(snap, contracts=[])))
        past = next((p for p in reversed(back) if WAITS <= age(p) <= 3 * WAITS), None)
        del back[:-2]
    if prev is None:
        return None
    got = explain(prev, cur)
    if past and summary.get("names"):                                   # held: split over the time it took
        kept = lambda *ks: all(abs(k / past.spot - 1) <= REACH for k in ks)
        waited = {k: (prev.levels[k], cur.levels[k]) for k in STRIKE if "new" in got.get(k, {}) and kept(prev.levels[k], cur.levels[k])}
        got.update({k: dict(e, over={"from": past.asof, "px": [past.spot, cur.spot]}) for k, e in explain(past, cur, waited).items() if "new" in e})
    for k, since in prev.through.items():                               # it waited with price past it: that is why it went, not its gamma
        if "new" in got.get(k, {}):
            got[k] = dict(got[k], through=since)
    return {"prev": prev.asof, "unit": cfg.unit, "px": [prev.spot, cur.spot], "levels": got,
            **({"exp0": [prev.exp0, cur.exp0]} if prev.exp0 != cur.exp0 else {})} if got else None
