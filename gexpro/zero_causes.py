"""What zero gamma hangs on: the same calculation with one assumption changed at a time. The line under the Levels page's key
levels, GET /api/zero-causes?market=NQ, this PC only (it reads Tradier's chain). No level, regime, alert or paste reads it.

Zero gamma (gexsys/engine.py gamma_profile) moves the price, keeps each strike's volatility and counts expiries up to 45 days out,
with dealers long every call and short every put. Here, from the same pass's own rows, on the engine's own grid and by its own rule
(the crossing nearest price):

  sign   calls, then puts, count a quarter less (the guesses of gexsys/regime.py)
  vol    the volatility of each strike moves with price, in the two usual ways, and the hedge moves with it. With s0(K) the smile
         of one root and expiry now and S0 the price now:
           falls as price rises  s(K, S) = s0(K) + s0(S) - s0(S0)      first-order local volatility
           goes with price       s(K, S) = s0(K x S0 / S)              the smile keeps its shape around price
         A dealer's trade for a small move is then d(delta)/dS = gamma + vanna x ds/dS. Gamma alone at the moved volatility leaves
         out what the move of volatility does to the delta: the crossing then hardly moves, and not always the right way.
  far    the expiries past 45 days added, from the newest complete sweep of gexpro/far_chain.py, by the levels' own path

The smile between and beyond its strikes is the engine's (iv_smiles, borrow_iv). ds/dS is taken over a 1% move centred on the
price (HALF), so that one strike's quote does not decide it. The proof that the path is right travels with every answer: with
nothing changed it must give the pass's own zero gamma within SAME index points, or there is no answer.

When: on a question, at most once per half hour and market, in a process of its own; the page gets the last answer meanwhile, with
its time. Not from a pass in the last 15 minutes before options expire: their smile then makes the curve change sign several times
within minutes. Nothing is saved. Formula and limits: docs/METHODOLOGY.md section 7."""
from __future__ import annotations

import logging
import math
import pickle
import threading
import time
from bisect import bisect_right
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import parse_qsl

from gexsys import bands, engine, marketcal, pricing, regime
from gexsys.engine import YEAR_SECONDS
from gexsys.helper import once
from gexsys.models import OptionType
from gexsys.normalize import normalize
from gexsys.providers import tradier, tradier_replay

log = logging.getLogger("gexpro.zero_causes")
MARKETS = ("NQ", "ES")
CHAIN = "tradier"
SAME = 0.01                              # index points between the pass's zero gamma and this path's, nothing changed
HALF = 0.005                             # of price: the volatility's slope is taken over a 1% move centred on it
SLOT_S = 1800
LAST = timedelta(minutes=15)             # before options expire: no new calculation, the last answer stays with its time
OLD = timedelta(minutes=90)              # an answer this much older than the newest pass is no longer shown
WHOLE = 0.95                             # share of a far sweep's expiries that must have been saved
FAR_DAYS = 5                             # calendar days: an older sweep is not used (a long weekend is 4)


# ---------------------------------------------------------------- the profile, one assumption changed
def pack(res, snap) -> list[tuple]:
    """Each row the profile prices: (smile's key, expiry in epoch seconds, call?, strike, ln carry, discount, volatility,
    sign x open interest x multiplier). The engine's own terms (profile_term), as plain numbers for another process."""
    out = []
    for r in res.rows:
        if r.iv is None or r.iv <= 0:
            continue
        k, drift, _, dq, vol, sq, w, mult = engine.profile_term(r, snap)
        c = r.contract
        out.append(((c.root, c.expiration.isoformat()), c.expiration.timestamp(), c.option_type == OptionType.CALL, k,
                    drift - 0.5 * vol * vol * sq * sq, dq, vol, w * mult))
    return out


def years(expiry: float, asof: float) -> float:
    return max((expiry - asof) / YEAR_SECONDS, pricing.MIN_T)


def calls_puts(rows: list, asof: float) -> Callable[[float], tuple]:
    """price -> (calls, puts): gamma x sign x open interest x multiplier of each side, every volatility fixed by strike."""
    prep = []
    for _, exp, call, k, lnc, dq, vol, w in rows:
        sq = math.sqrt(years(exp, asof))
        prep.append((0 if call else 1, k, lnc + 0.5 * vol * vol * sq * sq, 1.0 / (vol * sq), w * dq / (vol * sq * pricing.SQRT_2PI)))
    log_, exp_ = math.log, math.exp

    def at(p: float) -> tuple:
        out = [0.0, 0.0]
        for side, k, drift, per, a in prep:
            d1 = (log_(p / k) + drift) * per
            out[side] += a * exp_(-0.5 * d1 * d1)
        return out[0] / p, out[1] / p
    return at


def smiles(rows: list) -> dict:
    """{key: (strikes, volatilities)}, several at one strike averaged: engine.iv_smiles on packed rows."""
    acc: dict = {}
    for key, _, _, k, _, _, vol, _ in rows:
        acc.setdefault(key, {}).setdefault(k, []).append(vol)
    return {g: (sorted(d), [sum(d[k]) / len(d[k]) for k in sorted(d)]) for g, d in acc.items()}


def read(smile: tuple, k: float) -> float:
    """engine.borrow_iv: the line between the nearest strikes, flat beyond the ends."""
    ks, vs = smile
    i = bisect_right(ks, k)
    if i == 0:
        return vs[0]
    if i == len(ks):
        return vs[-1]
    return vs[i - 1] + (vs[i] - vs[i - 1]) * (k - ks[i - 1]) / (ks[i] - ks[i - 1])


def moving(rows: list, asof: float, s: float, how: str) -> Callable[[float], float]:
    """price -> the change of the modeled hedge per point when each strike's volatility moves with price, `how`: "falls" or "goes"."""
    sm, h = smiles(rows), HALF * s
    here = {g: read(x, s) for g, x in sm.items()}
    prep = [(g, k, lnc, vol, read(sm[g], k), math.sqrt(years(exp, asof)), w * dq / pricing.SQRT_2PI)
            for g, exp, _, k, lnc, dq, vol, w in rows]
    log_, exp_, low = math.log, math.exp, pricing.MIN_VOL

    def at(p: float) -> float:
        tot = 0.0
        if how == "falls":
            by = {g: (read(x, p) - here[g], (read(x, p + h) - read(x, p - h)) / (2 * h)) for g, x in sm.items()}
        for g, k, lnc, vol, own, sq, a in prep:
            if how == "falls":
                up, slope = by[g]
            else:
                x = sm[g]
                up, slope = read(x, k * s / p) - own, (read(x, k * s / (p + h)) - read(x, k * s / (p - h))) / (2 * h)
            v = vol + up
            if v < low:
                v, slope = low, 0.0
            vs = v * sq
            d1 = (log_(p / k) + lnc) / vs + 0.5 * vs
            tot += a * exp_(-0.5 * d1 * d1) * (1.0 / (p * vs) - (d1 - vs) / v * slope)      # gamma + vanna x ds/dS
        return tot
    return at


def nearest(f: Callable[[float], float], s: float, pct: float, n: int, unit: str) -> Optional[float]:
    """The crossing of f nearest to s: engine.gamma_profile's grid and engine.find_crossings' line between two of its prices, but
    worked outward from s, so that only the prices up to the crossing are asked for. None: none within the grid."""
    lo, hi = s * (1 - pct), s * (1 + pct)
    grid = [lo + (hi - lo) * i / (n - 1) for i in range(n)]
    seen: dict = {}

    def v(i: int) -> tuple:
        if i not in seen:
            seen[i] = (grid[i], f(grid[i]) * engine.unit_scale(unit, grid[i]))
        return seen[i]

    here = min(max(bisect_right(grid, s) - 1, 0), n - 2)
    edge = lambda j: 0.0 if j == here else s - grid[j + 1] if j < here else grid[j] - s      # how near to s a cell comes
    best = None
    for j in sorted(range(n - 1), key=edge):
        if best is not None and edge(j) >= abs(best - s):
            break                                          # no cell from here on can hold a nearer one
        for x in engine.find_crossings([v(j), v(j + 1)]):
            best = x if best is None or abs(x - s) < abs(best - s) else best
    return best


def causes(rows: list, asof: float, s: float, grid: tuple, far: Optional[list] = None) -> dict:
    """{name: zero gamma or None} for the count as it is and with one assumption changed. grid: (pct, steps, unit)."""
    kept: dict = {}

    def side(which: str, of: list) -> Callable[[float], tuple]:
        f = calls_puts(of, asof)

        def at(p: float) -> tuple:
            if (which, p) not in kept:
                kept[which, p] = f(p)
            return kept[which, p]
        return at

    near, less = side("near", rows), 1 - regime.LESS
    find = lambda f: nearest(f, s, *grid)
    out = {"same": find(lambda p: sum(near(p))),
           "calls_less": find(lambda p: less * near(p)[0] + near(p)[1]),
           "puts_less": find(lambda p: near(p)[0] + less * near(p)[1]),
           "falls": find(moving(rows, asof, s, "falls")), "goes": find(moving(rows, asof, s, "goes"))}
    if far:
        more = side("far", far)
        out["far"] = find(lambda p: sum(near(p)) + sum(more(p)))
    return out


# ---------------------------------------------------------------- the expiries the levels leave out
def sweep(state: dict, now: datetime) -> Optional[dict]:
    """The newest finished and nearly whole sweep in far_chain.json: {"day", "started", "finished"}; None without one young enough."""
    for day in sorted(state.get("days") or {}, reverse=True):
        if (now.astimezone(marketcal.NY).date() - date.fromisoformat(day)).days > FAR_DAYS:
            return None
        for _, r in sorted(state["days"][day].items(), reverse=True):
            if r.get("finished") and r.get("want") and r.get("saved", 0) >= WHOLE * r["want"]:
                return {"day": day, "started": r["started"], "finished": r["finished"]}
    return None


def far_rows(root: str, under: str, got: dict, cfg) -> list[tuple]:
    """A sweep's contracts through the levels' own path (provider, normalize, engine): packed rows. Every expiry it saved."""
    start, end = (datetime.fromisoformat(got[k]) for k in ("started", "finished"))
    calls, _ = tradier_replay.load(Path(root) / under / got["day"].replace("-", ""), since=start)
    calls = {k: [x for x in v if start <= x[0] <= end] for k, v in calls.items()}
    chains = [dict(parse_qsl(k.partition("?")[2])) for k, v in calls.items() if k.startswith("/markets/options/chains?") and v]
    answer = tradier_replay.Opener(calls, start, end + timedelta(seconds=1))
    p = tradier.TradierProvider(token="replay", opener=answer, clock=start.timestamp,
                                limiter=type("L", (), {"wait": lambda self: None})())
    p.retry_wait_s = ()
    p.expirations = lambda sym, now=None: sorted(x["expiration"] for x in chains if x["symbol"] == sym)      # what the sweep got
    wide = replace(cfg, max_dte=36500.0, max_far_share=1.0)     # the plausibility check is made for near expiries
    snap = normalize(p.fetch_snapshot(under, wide.max_dte, True))
    return pack(engine.compute(snap, wide, snap.fetched_at), snap)


# ---------------------------------------------------------------- one calculation, in a process of its own
def work(rows: list, asof: float, s: float, grid: tuple, far: Optional[bytes], ask: Optional[tuple]) -> dict:
    """The answer's numbers. far: a sweep's packed rows, pickled; or ask: far_rows' arguments, and they come back as `far`."""
    t0, why = time.perf_counter(), None
    if far is None and ask:
        try:
            far = pickle.dumps(far_rows(*ask), protocol=5)
        except Exception as e:                            # noqa: BLE001 - the other causes stand without it; named on the page
            log.exception("the far sweep could not be read")
            why = f"the saved sweep could not be read ({type(e).__name__})"
    t1 = time.perf_counter()
    last = max(r[1] for r in rows)
    more = [r for r in pickle.loads(far) if r[1] > last] if far else None       # one the levels have come to count is not counted twice
    return {"zeros": causes(rows, asof, s, grid, more), "far": far, "far_n": len(more or ()), "far_why": why,
            "seconds": [round(t1 - t0, 2), round(time.perf_counter() - t1, 2)]}


def answer(zeros: dict, same: Optional[float]) -> dict:
    """The page's answer: each cause with its prices (index); or why there is none."""
    if same is None:
        return {"status": "unavailable", "why": "the model found no zero gamma near price"}
    if zeros["same"] is None or abs(zeros["same"] - same) > SAME:
        return {"status": "unavailable", "why": "this count did not come out at the levels' own zero gamma"}
    out = [{"key": k, "zeros": [zeros[x] for x in of]} for k, of in
           (("sign", ("calls_less", "puts_less")), ("vol", ("falls", "goes")), ("far", ("far",))) if of[0] in zeros]
    return {"status": "ok", "zero_gamma": same, "causes": out}


# ---------------------------------------------------------------- app component
def newest(market: str) -> Optional[dict]:
    """The newest calculation on Tradier's chain, as the pipeline handed it to the level bands (references, nothing copied)."""
    with bands._LOCK:
        return bands._INPUTS.get((market, CHAIN))


class ZeroCauses:
    name = "zero-causes"

    def __init__(self, base: Path, state: Callable[[], dict], call: Callable = once, inputs: Callable = newest,
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        """base: the data folder. state: far_chain.json's content (gexpro/far_chain.py)."""
        self.base, self.state, self.call, self.inputs, self.now = Path(base), state, call, inputs, now
        self._lock, self._one = threading.Lock(), threading.Lock()
        self.kept: dict = {}                     # market -> the last answer
        self.tried: dict = {}                    # market -> (half-hour slot, the pass's time) of the last calculation begun
        self.far: dict = {}                      # market -> (the sweep's end, its packed rows)
        self.counting: set = set()               # the markets being counted. Not "busy": that is a question the server asks every part

    def routes(self) -> dict:
        return {"/api/zero-causes": self.serve}

    def start(self) -> None: ...
    def stop(self) -> None: ...

    def build_static(self, data, state) -> dict:
        return {}

    def sources(self) -> list:
        return []

    def serve(self, q: dict) -> tuple:
        m = (q.get("market") or [""])[0].upper()
        if m not in MARKETS:
            return 404, {"error": f"unknown market {m}"}
        return 200, self.latest(m)

    def latest(self, m: str) -> dict:
        """The last answer, and a new calculation begun when this half hour has none yet."""
        inp = self.inputs(m)
        if not inp:
            return {"market": m, "status": "unavailable", "why": "no calculation on Tradier's quotes since INTRAQ started", "working": False}
        asof = inp["res"].asof
        late = any(timedelta(0) < r.contract.expiration - asof < LAST for r in inp["res"].rows)
        with self._lock:
            mark = int(self.now().timestamp() // SLOT_S), asof
            last = self.tried.get(m)
            if not late and m not in self.counting and (last is None or last[0] != mark[0] and last[1] != mark[1]):
                self.tried[m] = mark
                self.counting.add(m)
                threading.Thread(target=self._run, args=(m, inp), daemon=True, name=f"zero-causes-{m}").start()
            got, working = self.kept.get(m), m in self.counting
        if got and asof - datetime.fromisoformat(got["asof"]) > OLD:
            got = None
        if not got:
            got = {"market": m, "status": "unavailable", "why": "being worked out" if working else
                   "not counted in the last 15 minutes before options expire" if late else "not worked out for the newest levels"}
        return {**got, "working": working}

    def _run(self, m: str, inp: dict) -> None:
        try:
            with self._one:                                  # one market after the other: never two processes for this
                out = self.work(m, inp)
        except Exception as e:                               # noqa: BLE001 - named on the page, never a reason to stop
            log.exception("zero causes %s", m)
            out = {"status": "unavailable", "why": f"the calculation failed ({type(e).__name__})"}
        with self._lock:
            self.kept[m] = {"market": m, "asof": inp["res"].asof.isoformat(), **out}
            self.counting.discard(m)

    def work(self, m: str, inp: dict) -> dict:
        res, snap, cfg = inp["res"], inp["snap"], inp["cfg"]
        if res.zero_gamma is None and res.zero_gamma_status.startswith("UNAVAILABLE"):
            return {"status": "unavailable", "why": "the levels have no zero gamma" + (": too few contracts have a volatility" if ":" in res.zero_gamma_status else "")}
        if res.zero_gamma is None:
            return answer({}, None)
        got = sweep(self.state(), self.now())
        held = self.far.get(m)
        far = held[1] if got and held and held[0] == got["finished"] else None
        ask = (str(self.base / "tradier_raw_far"), bands.ROOTS[m], got, cfg) if got and far is None else None
        r = self.call("gexpro.zero_causes:work", pack(res, snap), res.asof.timestamp(), res.spot,
                      (cfg.grid_pct, cfg.grid_steps, cfg.unit), far, ask)
        if got and r["far"]:
            self.far[m] = got["finished"], r["far"]
        log.info("zero causes %s: %s s, far %s", m, r["seconds"], r["far_n"])
        return {**answer(r["zeros"], res.zero_gamma), "ref_price": res.spot, "contracts": len(res.rows), "seconds": r["seconds"],
                "far": {"asof": got["finished"], "contracts": r["far_n"]} if got and r["far"] else
                       {"why": r["far_why"] or "no complete sweep of the later expiries in the last days"}}
