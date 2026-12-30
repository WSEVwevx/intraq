"""Level confidence bands: how far each level moves when the uncertain inputs move (owner, 9 Dec 2026).

One pass = N_DRAWS draws of the chain; each draw recomputes zero gamma, the walls, the nearest expiry's ranked levels
(C1, C2, P1, P2, Ab1) and its 0DTE flip with the engine's own rules. A level's band is the 10th-90th percentile of its
draws (numpy's default linear interpolation). What is drawn, and from what data:

* oi    - open interest. One past session pair per draw, a whole session at once. Each contract changes as one real
          contract of its bucket (call/put, moneyness ln(K/S) in 0.5 sigma steps, DTE bucket) did over that session in the
          OCC files, drawn in proportion to its open interest; then the bucket is scaled so that its total changes by more or
          less than it usually does: its change over that session (pair_changes, pair_factors) divided by its usual one, the
          geometric mean over the pairs (usual_growth). A bucket with no contract on both days stays as it is, counted.
          One OCC publication per session, dated by the earliest expiry it lists; pairs only of consecutive sessions.
          Until bands-v4 the usual change stayed in. Open interest mostly grows, above all in options on their last day, so
          the bands showed the next file's bigger count and leaned to one side of the level in use.
* iv    - implied vol. Tradier: at every strike whose out-of-the-money option gave the engine its volatility (gexsys/
          strike_vol.py; QQQ and SPY in their own prices), a price uniform in [bid, ask], solved on the expiry's own forward and
          discount (vectorized Newton from the point IV; one that does not converge keeps the point IV and is counted). The
          strikes between and past them follow from the drawn ones as in the engine, the call and the put at one strike
          share it, and an expiry read off its sister's quotes (strike_vol.lent) has her draws. An expiry without such a quote is held. OCC path: per expiry, one residual (Tradier IV - OCC-path IV at the
          money, same DTE bucket) from the saved residuals.
* ratio - the ETF -> index ratio, uniform in the range of this calculation's ratio and the ratios of the same chain's
          snapshots saved earlier on its ET date (bands-v2: from the saved snapshots, so a restart keeps it): ETF
          strikes x factor, open interest / factor.

Held fixed: the positioning sign, the rates, the forwards and the price. Draw order (the verifier regenerates it): the
combined draws use PCG64(seed); the draws that vary one group alone use PCG64([seed, 1 + GROUPS.index(group)]). Within a
draw: the day pair, one uniform per contract for its own change (row order), then the ratio, then the quote prices (by
expiration, root, strike), then the per-expiry residuals (expiry order). seed = first 8 bytes of
sha256(f"{market}|{asof}"), big-endian.

Exactness: with every factor 1 and no IV change the profile goes through the engine's arithmetic element for element
(engine.profile_term, the same chunks), so the draw equals the point estimate bit for bit (tests/test_bands.py).
docs/METHODOLOGY.md 4f.
"""
from __future__ import annotations

import bisect
import gzip
import hashlib
import json
import logging
import math
import threading
import time
import zlib
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Optional

try:
    import numpy as np
except ImportError:                                    # the bands need numpy; the rest of the app does not
    np = None

from . import engine as eng, marketcal, pricing, strike_vol
from .helper import here
from .levels import RANK0_N, RANK0_WINDOW, ranked_levels
from .models import OptionType

log = logging.getLogger(__name__)

VERSION = "bands-v4"              # 29 Dec 2026: a bucket's usual growth in open interest is taken out of the draws (docs/METHODOLOGY.md 4f)
N_DRAWS = 400
N_GROUP = 100                     # draws that vary one group alone: its width, for "most"
GROUPS = ("oi", "iv", "ratio")
LEVELS = ("ZG", "CW", "PW", "C1", "C2", "P1", "P2", "Ab1", "flip")
PCTS = (10, 25, 50, 75, 90)
M_STEP, M_CAP = 0.5, 6            # moneyness buckets of 0.5 sigma; beyond 3 sigma pooled
OI_DAYS = 60                      # pairs among the newest OI_DAYS + 1 sessions
PRICE_KINDS = ("OCCLSE", "TRADIER", "OCC")    # snapshot folders a pair's price and sigma come from, in this order
CHAIN_FOLDER = {"tradier": "TRADIER", "occ+lse": "OCCLSE", "occ+vix": "OCC"}   # a chain's own snapshot folder
HELD = "the positioning sign, the rates, the forwards and the price"
D1_DEAD = 8.0                     # a contract whose d1 stays beyond this on the whole grid keeps its gamma terms
INTERVAL_S = 300                  # one pass per market every 5 minutes, in the background (owner, 9 Dec 2026)


def seed_of(market: str, asof: str) -> int:
    return int.from_bytes(hashlib.sha256(f"{market}|{asof}".encode()).digest()[:8], "big")


def m_bucket(k: float, s: float, sigma_pts: float) -> int:
    """Moneyness ln(K/S) in steps of 0.5 x the day's sigma (as a fraction of S); |m| beyond 3 sigma pooled."""
    m = math.log(k / s) / (sigma_pts / s)
    return max(-M_CAP, min(M_CAP - 1, math.floor(m / M_STEP)))


def oi_key(is_call: bool, k: float, s: float, sigma_pts: float, dte_days: float) -> str:
    return f"{'C' if is_call else 'P'}|{m_bucket(k, s, sigma_pts)}|{eng._bucket(dte_days)}"


# ----------------------------------------------------------------------------------------------------- the inputs

def day_series(rows) -> dict:
    """{(product, expiry, strike, is_call): open interest} from parsed OCC rows [(product, expiry, strike, call OI, put
    OI)]; zero open interest left out."""
    out = {}
    for prod, exp, k, coi, poi in rows:
        for is_call, oi in ((True, coi), (False, poi)):
            if oi > 0 and k > 0:
                out[(prod, exp, k, is_call)] = oi
    return out


def pair_factors(a: dict, b: dict, day: date, s: float, sigma_pts: float) -> tuple[dict, int]:
    """How much the same contracts' open interest changed from day a to day b, by their bucket on day b (its price,
    sigma and DTE): sum of OI on b / sum of OI on a, over the contracts listed with open interest on both days. That
    is the error of using one close's open interest a session later. Buckets on b with no such contract: factor 1,
    counted. Contracts new on b (no OI on a) cannot be told apart from noise and are left out."""
    num: dict[str, float] = {}
    den: dict[str, float] = {}
    seen = set()
    for key, ob in b.items():
        prod, exp, k, is_call = key
        dte = (exp - day).days
        if dte < 0:
            continue
        bk = oi_key(is_call, k, s, sigma_pts, dte)
        seen.add(bk)
        oa = a.get(key)
        if oa:
            num[bk] = num.get(bk, 0.0) + ob
            den[bk] = den.get(bk, 0.0) + oa
    out = {bk: num[bk] / den[bk] for bk in den}
    return out, len(seen - set(out))


def pair_changes(a: dict, b: dict, day: date, s: float, sigma_pts: float) -> dict:
    """How much each of those contracts changed on its own: {bucket: (OI on b / OI on a, cumulative share of the bucket's OI
    on a)}, two arrays in the order of product, expiry and strike. A bucket's shares end at 1."""
    by: dict[str, list] = {}
    for key in sorted(k for k in b if a.get(k) and k[1] >= day):
        by.setdefault(oi_key(key[3], key[2], s, sigma_pts, (key[1] - day).days), []).append((a[key], b[key]))
    out = {}
    for bk, xs in by.items():
        oa, ob = np.array(xs, dtype=float).T
        share = np.cumsum(oa) / oa.sum()
        share[-1] = 1.0
        out[bk] = ob / oa, share
    return out


def usual_growth(pairs: list) -> dict:
    """{bucket: how much its open interest usually changes over a session}: the geometric mean of its factors over the pairs
    that have it. Taken out of every draw, so that a band shows the doubt about the open interest in use, not its growth."""
    logs: dict[str, list] = {}
    for p in pairs:
        for bk, f in p["factors"].items():
            logs.setdefault(bk, []).append(math.log(f))
    return {bk: math.exp(sum(xs) / len(xs)) for bk, xs in logs.items()}


def _stamp(folder: str, stem: str) -> Optional[datetime]:
    """A saved snapshot's asof from its place: <UTC yyyymmdd>/<HHMMSS_ffffff>.json (gexsys/storage.py)."""
    try:
        return datetime.strptime(folder + stem, "%Y%m%d%H%M%S_%f").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _snapshots(snaps: Path, market: str, kind: str, lo: datetime, hi: datetime) -> list[Path]:
    """The saved snapshots of <market>-<kind> whose asof (their name) is in [lo, hi], oldest first."""
    out = []
    d = lo.astimezone(timezone.utc).date()
    while d <= hi.astimezone(timezone.utc).date():
        folder = snaps / f"{market}-{kind}" / f"{d:%Y%m%d}"
        for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
            t = _stamp(folder.name, f.stem)
            if t is not None and lo <= t <= hi and not f.name.endswith(".chain.json"):
                out.append(f)
        d += timedelta(days=1)
    return out


_PRICE: dict = {}                 # (snapshot folder, market, session) -> its price and sigma, once that session is over


def session_price(snaps: Path, market: str, day: date) -> Optional[tuple[float, float]]:
    """(index price, the day's 1-sigma move in index points) for a pair's later session: the first snapshot saved with
    asof from that session's 09:30 open to its close, from the first of PRICE_KINDS that has one with both. Kept once
    the session is over (its snapshots never change), so a pass reads no past snapshot twice."""
    key = (str(snaps), market, day)
    if key in _PRICE:
        return _PRICE[key]
    lo, hi = marketcal.rth_open_dt(day), marketcal.rth_close_dt(day)
    out = None
    for kind in PRICE_KINDS:
        for f in _snapshots(snaps, market, kind, lo, hi):
            try:
                s = json.loads(f.read_text(encoding="utf-8"))
                em = (s.get("extras") or {}).get("expected_move") or {}
                if s.get("ref_price") and em.get("daily_points"):
                    out = float(s["ref_price"]), float(em["daily_points"])
                    break
            except (OSError, ValueError, TypeError):
                continue
        if out:
            break
    if hi < _now():
        _PRICE[key] = out
    return out


_SESSION: dict = {}               # OCC file -> (mtime, size, session): a kept file is never rewritten (providers/occ.py)
_PAIRS: dict = {}                 # (file a, file b, session b, price, sigma) -> (factors, each contract's change, empty buckets)


def _series(f: Path) -> list:
    from .providers.occ import parse_series
    try:
        return parse_series(gzip.decompress(f.read_bytes()).decode("utf-8", "replace"))
    except (OSError, EOFError, zlib.error):         # unreadable or cut short (a bad copy): passed over, never fatal
        return []


def publication_session(f: Path, st) -> Optional[date]:
    """The session whose close an OCC series file reports: the earliest expiry it lists. OCC still lists the series
    that expired that day in that evening's file and drops them in the next (every NDX and SPX file of 1-18 Dec 2026)."""
    hit = _SESSION.get(str(f))
    if hit and hit[:2] == (st.st_mtime, st.st_size):
        return hit[2]
    s = min((r[1] for r in _series(f)), default=None)
    _SESSION[str(f)] = (st.st_mtime, st.st_size, s)
    return s


def oi_history(occ_raw: Path, snaps: Path, market: str, root: str, asof: datetime) -> dict:
    """The session pairs for the oi draws. Each OCC file for the index root (occ_cache/raw/<UTC capture
    day>/occ_<root>-*.txt.gz) belongs to the session of its earliest listed expiry; a pass at `asof` uses the files
    written at or before asof (file time) whose session is a trading day before asof's ET date. One file per session:
    the newest (file time, then path; copies of one publication hold the same open interest). Pairs: the newest
    OI_DAYS + 1 sessions, a pair only where the earlier is the trading day before the later (else a gap, counted),
    bucketed at the later session's price and sigma (session_price; none: counted)."""
    day = asof.astimezone(marketcal.NY).date()
    cut = asof.timestamp()
    best: dict = {}
    not_session = 0
    for d in sorted(occ_raw.glob("????????")) if occ_raw.is_dir() else []:
        for f in d.glob(f"occ_{root}-*.txt.gz"):
            try:
                st = f.stat()
            except OSError:
                continue
            if st.st_mtime > cut:
                continue                         # written after the pass: never seen by it
            s = publication_session(f, st)
            if s is None:
                continue                         # unreadable, or no series: passed over
            if not marketcal.is_trading_day(s):
                not_session += 1
                continue
            k = (st.st_mtime, str(f))
            if s < day and (s not in best or k > best[s][0]):
                best[s] = (k, f)
    sessions = sorted(best)[-(OI_DAYS + 1):]
    pairs, gaps, no_price = [], 0, 0
    for a, b in zip(sessions, sessions[1:]):
        if marketcal.previous_trading_day(b) != a:
            gaps += 1
            continue
        px = session_price(snaps, market, b)
        if px is None:
            no_price += 1
            continue
        fa, fb = best[a][1], best[b][1]
        key = (str(fa), str(fb), b, px)
        if key not in _PAIRS:
            sa, sb = day_series(_series(fa)), day_series(_series(fb))
            f, empty = pair_factors(sa, sb, b, *px)
            _PAIRS[key] = f, pair_changes(sa, sb, b, *px), empty
        f, each, empty = _PAIRS[key]
        pairs.append({"from": a.isoformat(), "to": b.isoformat(), "files": [f"{x.parent.name}/{x.name}" for x in (fa, fb)],
                      "factors": f, "changes": each, "empty": empty})
    return {"pairs": pairs, "sessions": [s.isoformat() for s in sessions], "gaps": gaps, "no_price": no_price,
            "not_session": not_session}


_RATIO: dict = {}                 # snapshot file -> (asof, etf_ratio or None): a saved snapshot never changes


def saved_ratios(snaps: Path, market: str, chain: str, asof: datetime) -> list[float]:
    """The ETF ratio of every snapshot of this market and chain saved with asof on asof's ET date, before asof (the
    pass's own snapshot is not read: it may not be saved yet when the bands run, and its ratio is r0 anyway)
    (the `etf_ratio` field, written since bands-v2; an older snapshot has none and is passed over)."""
    kind = CHAIN_FOLDER.get(chain)
    if kind is None:
        return []
    lo = datetime.combine(asof.astimezone(marketcal.NY).date(), dtime(0), marketcal.NY)
    out = []
    for f in _snapshots(snaps, market, kind, lo, asof):
        hit = _RATIO.get(str(f))
        if hit is None:
            try:
                s = json.loads(f.read_text(encoding="utf-8"))
                r = s.get("etf_ratio")
                hit = (datetime.fromisoformat(s["asof"]), float(r) if isinstance(r, (int, float)) and math.isfinite(r) and r > 0 else None)
            except (OSError, ValueError, TypeError, KeyError):
                continue
            if len(_RATIO) > 50_000:                  # about 70 days of passes: start again rather than grow
                _RATIO.clear()
            _RATIO[str(f)] = hit
        if hit[1] is not None and lo <= hit[0] < asof:
            out.append(hit[1])
    return out


def residuals(trad, occ, sigma_pts: float) -> dict:
    """Tradier IV - OCC-path IV on the same index contracts (root, expiry, strike, type), at the money (|m| < 0.5
    sigma), by DTE bucket. trad / occ: GexResult of the same market and time."""
    occ_iv = {(r.contract.root, r.contract.expiration, r.contract.strike, r.contract.option_type): r.iv
              for r in occ.rows if r.iv and r.contract.div_yield is None}
    out: dict[str, list] = {}
    s = trad.spot
    for r in trad.rows:
        c = r.contract
        o = occ_iv.get((c.root, c.expiration, c.strike, c.option_type))
        if not r.iv or not o or c.div_yield is not None or m_bucket(c.strike, s, sigma_pts) not in (-1, 0):
            continue
        out.setdefault(eng._bucket(r.dte), []).append(r.iv - o)
    return out


# ------------------------------------------------------------------------------------------------- the machinery

class Prep:
    """One calculation's rows as arrays, and the engine's per-contract profile terms on its grid (computed once)."""

    def __init__(self, res, snap, cfg, summary: dict):
        self.res, self.snap, self.cfg = res, snap, cfg
        self.s = s = res.spot
        self.rows = rows = res.rows
        self.scale = eng.unit_scale(cfg.unit, s)
        lo, hi, n = s * (1 - cfg.grid_pct), s * (1 + cfg.grid_pct), cfg.grid_steps
        self.grid = [lo + (hi - lo) * i / (n - 1) for i in range(n)]
        self.e0 = np.array([r.exposure for r in rows], dtype=float)
        self.oi0 = np.array([r.contract.open_interest for r in rows], dtype=float)
        self.sign = np.array([r.sign for r in rows], dtype=float)
        self.mult = np.array([r.contract.multiplier for r in rows], dtype=float)
        self.ls = np.array([r.contract.level_strike for r in rows], dtype=float)
        self.call = np.array([r.contract.option_type == OptionType.CALL for r in rows])
        self.etf = np.array([r.contract.div_yield is not None for r in rows])
        self.pr = np.array([i for i, r in enumerate(rows) if r.iv is not None and r.iv > 0], dtype=int)
        terms = [eng.profile_term(rows[i], snap) for i in self.pr]
        a = np.array([t[:6] for t in terms], dtype=float).reshape(-1, 6)
        self.k, self.drift, self.vs, self.dq, self.vol, self.sq = (a[:, j].copy() for j in range(6))
        self.tt = np.array([max(rows[i].t_years, pricing.MIN_T) for i in self.pr], dtype=float)
        fwd = [rows[i].carry for i in self.pr]
        self.fwd = np.array([c is not None for c in fwd])
        self.lnct = np.array([math.log(c[0]) if c else 0.0 for c in fwd], dtype=float)
        self.rq = np.array([0.0 if c else snap.rate - eng.contract_q(rows[i].contract, snap) for i, c in zip(self.pr, fwd)],
                           dtype=float)
        self.pg = np.array(self.grid, dtype=float)[:, None]
        self.lnpg = np.log(self.pg)
        self.numpy = len(self.pr) >= eng.NUMPY_MIN
        self.H = self._h(np.arange(len(self.pr))) if self.numpy else None
        self.lpg = np.log(np.array([self.grid[0], self.grid[-1]]))
        self.live0 = self._live(self.k, self.drift, self.vs)
        # the nearest expiry (the ladder's C1 / P1 / Ab1 and the 0DTE flip): its rows, as engine.compute alone on it
        exp0 = ((summary.get("extras") or {}).get("nearest") or {}).get("expiration")
        self.sub = np.array([r.contract.expiration.date().isoformat() == exp0 for r in rows]) if exp0 else np.zeros(len(rows), bool)
        sub_pr = self.sub[self.pr]
        self.sub_pr = np.nonzero(sub_pr)[0]
        self.Hsub = np.ascontiguousarray(self.H[:, self.sub_pr]) if self.numpy and len(self.sub_pr) >= eng.NUMPY_MIN else None
        cov = lambda m: (sum(abs(r.exposure) for r, x in zip(rows, m) if x and r.iv and r.iv > 0) /
                         (sum(abs(r.exposure) for r, x in zip(rows, m) if x) or 1.0))
        self.zg_ok = cov([True] * len(rows)) >= cfg.min_profile_coverage
        self.flip_ok = bool(self.sub.any()) and cov(self.sub) >= cfg.min_profile_coverage

    def _h(self, idx, k=None, vol=None):
        """The engine's per-contract gamma term on the grid, (grid, contracts), _profile_numpy's arithmetic."""
        if vol is None:                                  # the engine's own terms and arithmetic: bit for bit
            drift, vs, vol = self.drift[idx], self.vs[idx], self.vol[idx]
            k = self.k[idx] if k is None else k
            d1 = (np.log(self.pg / k) + drift) / vs
            return self.dq[idx] * (np.exp(-0.5 * d1 * d1) / pricing.SQRT_2PI) / (self.pg * vol * self.sq[idx])
        # a drawn input: the same quantity, fewer operations (ln P - ln K; the constant factor once per contract)
        vs = vol * self.sq[idx]
        d1 = (self.lnpg - np.log(self.k[idx] if k is None else k) + self._drift(idx, vol)) / vs
        return np.exp(-0.5 * d1 * d1) * (self.dq[idx] / (pricing.SQRT_2PI * vs)) / self.pg

    def _live(self, k, drift, vs):
        """Contracts whose gamma term can matter on the grid: d1 within +-D1_DEAD somewhere on it (d1 is monotonic in
        the price, so its two ends decide). Beyond that the term is below n(8) / n(0) = 1.3e-14 of its peak."""
        a = (self.lpg[0] - np.log(k) + drift) / vs
        b = (self.lpg[1] - np.log(k) + drift) / vs
        return (np.sign(a) != np.sign(b)) | (np.minimum(np.abs(a), np.abs(b)) <= D1_DEAD)

    def _drift(self, idx, vol):
        t = self.tt[idx]
        return np.where(self.fwd[idx], self.lnct[idx] + 0.5 * vol * vol * t, (self.rq[idx] + 0.5 * vol * vol) * t)

    def profile(self, w, cols=None, H=None, k=None, vol=None):
        """Net profile for weights w (sign x OI per priceable contract, in self.pr order), as engine.gamma_profile."""
        cols = np.arange(len(self.pr)) if cols is None else cols
        if len(cols) < eng.NUMPY_MIN:                    # the engine's plain loop, on the engine's own tuples
            kk = self.k[cols] if k is None else k[cols]
            vv = self.vol[cols] if vol is None else vol[cols]
            dr = self.drift[cols] if vol is None else self._drift(cols, vv)
            vs = self.vs[cols] if vol is None else vv * self.sq[cols]
            prep = [(float(a), float(b), float(c), float(d), float(e), float(f), float(g), float(h)) for a, b, c, d, e, f, g, h in
                    zip(kk, dr, vs, self.dq[cols], vv, self.sq[cols], w[cols], self.mult[self.pr][cols])]
            return eng._profile_loop(prep, self.grid, self.cfg.unit)
        wm = w[cols] * self.mult[self.pr][cols]
        tot = np.zeros(len(self.grid))
        for i in range(0, len(cols), eng.NUMPY_CHUNK):
            j = slice(i, i + eng.NUMPY_CHUNK)
            tot += (wm[j] * H[:, j]).sum(axis=1)
        return [(p, float(t) * eng.unit_scale(self.cfg.unit, p)) for p, t in zip(self.grid, tot)]


def _nearest_crossing(profile, s):
    xs = eng.find_crossings(profile)
    return min(xs, key=lambda x: abs(x - s)) if xs else None


def _levels(P: Prep, e, prof_all, prof_sub) -> dict:
    """Every level from one draw's exposures at the price (e, all rows) and its two profiles."""
    s = P.s
    out = {"ZG": _nearest_crossing(prof_all, s) if P.zg_ok else None,
           "flip": _nearest_crossing(prof_sub, s) if P.flip_ok and prof_sub is not None else None,
           "net": sum(e.tolist())}
    u, inv = np.unique(P.ls, return_inverse=True)
    call = np.bincount(inv, weights=np.where(P.call, e, 0.0), minlength=len(u))
    put = np.bincount(inv, weights=np.where(P.call, 0.0, e), minlength=len(u))
    for name, side, above in (("CW", call, True), ("PW", put, False)):
        m = (side != 0) & ((u >= s) if above else (u <= s))
        out[name] = float(u[m][np.argmax(np.abs(side[m]))]) if m.any() else None
    if P.sub.any():
        es = np.where(P.sub, e, 0.0)
        net = np.bincount(inv, weights=es, minlength=len(u))
        ab = np.bincount(inv, weights=np.abs(es), minlength=len(u))
        have = np.bincount(inv, weights=P.sub.astype(float), minlength=len(u)) > 0
        bs = {float(k): {"net": float(a), "abs": float(b)} for k, a, b, h in zip(u, net, ab, have) if h}
        rk = ranked_levels(bs, s, RANK0_WINDOW, RANK0_N)
        for side, code, n in (("call", "C", 2), ("put", "P", 2), ("abs", "Ab", 1)):
            for i in range(n):
                xs = rk.get(side) or []
                out[f"{code}{i + 1}"] = xs[i]["price"] if i < len(xs) else None
    return out


class Draws:
    """What each group can draw at this pass, and why a group is off."""

    def __init__(self, P: Prep, oi_hist: Optional[dict], ratio_range: Optional[tuple], resid: Optional[dict],
                 sigma_pts: Optional[float]):
        self.P = P
        rows = P.rows
        self.why: dict[str, Optional[str]] = {}
        self.info: dict[str, dict] = {g: {} for g in GROUPS}
        # oi: every contract's bucket, and per day pair what its bucket and each contract of it did
        pairs = (oi_hist or {}).get("pairs") or []
        if not sigma_pts or sigma_pts <= 0:
            self.why["oi"] = "no sigma for the moneyness buckets"
        elif not pairs:
            self.why["oi"] = "no OCC open-interest history on this PC"
        else:
            keys = [oi_key(r.contract.option_type == OptionType.CALL, r.contract.strike, P.s, sigma_pts, r.dte) for r in rows]
            self.oi_b, self.oi_ix = np.unique(np.array(keys), return_inverse=True)
            self.oi_sum = np.bincount(self.oi_ix, weights=P.oi0)
            usual = usual_growth(pairs)
            self.oi_pairs = [self._oi_pair(p, usual) for p in pairs]
            self.info["oi"] = {"pairs": len(pairs), "from": pairs[0]["from"], "to": pairs[-1]["to"],
                               "empty_buckets": sum(p["empty"] for p in pairs)}
        if oi_hist:
            self.info["oi"].update({k: oi_hist.get(k, 0) for k in ("gaps", "no_price", "not_session")})
        # ratio: ratio_range = (lowest, highest[, saved snapshots it came from])
        r0 = P.snap.etf_ratio
        if not P.etf.any():
            self.why["ratio"] = "no ETF options in this chain"
        elif not r0 or not ratio_range or not ratio_range[1] > ratio_range[0]:
            self.why["ratio"] = "one ETF ratio seen on this ET date so far"
        else:
            self.rlo, self.rhi, self.r0 = ratio_range[0], ratio_range[1], r0
            self.info["ratio"] = {"lo": ratio_range[0], "hi": ratio_range[1], "now": r0}
            if len(ratio_range) > 2:
                self.info["ratio"]["snapshots"] = ratio_range[2]
        # iv
        self._iv_setup(rows, resid)
        for g in GROUPS:
            self.why.setdefault(g, None)

    def _oi_pair(self, p: dict, usual: dict) -> tuple:
        """One day pair for this calculation's buckets: (each bucket's factor over its usual one; every contract's share of its bucket's open
        interest, cumulative, plus the bucket's number; every contract's own change; the last contract of each bucket)."""
        one = np.ones(1), np.ones(1)                             # no contract on both days: no change
        each = [p["changes"].get(b, one) for b in self.oi_b]
        f = p["factors"]
        return (np.array([f[b] / usual[b] if b in f else 1.0 for b in self.oi_b]), np.concatenate([n + s for n, (_, s) in enumerate(each)]),
                np.concatenate([r for r, _ in each]), np.cumsum([len(r) for r, _ in each]) - 1)

    def _oi_draw(self, rng):
        """The open interest's factor per row: a day pair, each contract as one of its bucket's changed, the bucket's total by
        more or less than it usually does."""
        total, share, change, last = self.oi_pairs[rng.integers(len(self.oi_pairs))]
        ix = self.oi_ix
        r = change[np.minimum(np.searchsorted(share, ix + rng.random(len(ix)), side="right"), last[ix])]
        return r * (total * self.oi_sum / np.bincount(ix, weights=self.P.oi0 * r))[ix]

    def _iv_setup(self, rows, resid):
        P = self.P
        self.e_groups = []
        if P.fwd.any():
            smiles = sorted(((k, s) for k, s in P.res.smiles.items() if s.quotes), key=lambda x: (x[0][1], x[0][0]))
            at, q = {}, []                                       # (root, expiration) -> its first quote's place; every quote
            for key, s in smiles:
                if s.lent_by is None:
                    at[key] = len(q)
                    q += [(s.forward, k, tq, s.df ** (tq / s.t), call, bid, ask, v) for k, call, bid, ask, tq, v in s.quotes]
            at.update((key, at[s.lent_by]) for key, s in smiles if s.lent_by)      # its sister's quotes: her draws
            self.qF, self.qK, self.qT, self.qD, self.qC, self.qB, self.qA, self.qV = (
                np.array(x) for x in (zip(*q) if q else [[]] * 8))
            smiles, ks = dict(smiles), {k: [x[0] for x in s.quotes] for k, s in smiles}
            # each contract's volatility from the quoted strikes': (contract, quote, weight), and past an end its limits
            row, col, w, far, end, cap, held = [], [], [], [], [], [], np.ones(len(P.pr), bool)
            for j, i in enumerate(P.pr):
                c = rows[i].contract
                key = (c.root, c.expiration)
                if key not in at:
                    continue
                k, s, n0 = c.strike if c.own_strike is None else c.own_strike, smiles[key], at[key]
                src, held[j] = s.vols[k][1], False
                x = [(bisect.bisect_left(ks[key], k), 1.0)] if src == "quote" else strike_vol.weights(ks[key], k)
                row += [j] * len(x); col += [n0 + a for a, _ in x]; w += [b for _, b in x]
                if src == "beyond":
                    far.append(j); end.append(n0 + x[0][0]); cap.append(s.caps.get(k, math.inf))
            self.row, self.col, self.w = np.array(row, int), np.array(col, int), np.array(w, float)
            self.far, self.end, self.cap, self.held = np.array(far, int), np.array(end, int), np.array(cap, float), held
            self.info["iv"] = {"kind": "Tradier: a price in the bid and ask of each strike's out-of-the-money option; the strikes "
                                       "between and past them follow", "quoted": len(q),
                               "etf_quoted": sum(len(s.quotes) for k, s in smiles.items() if k in (P.snap.etf_smiles or {}) and not s.lent_by),
                               "held": int(held.sum()), **self._held_share(np.nonzero(~held)[0])}
            if not q:
                self.why["iv"] = "no quotes to draw from"
            return
        # the OCC path: one residual per expiry from the Tradier comparison
        days = (resid or {}).get("days") or {}
        pool: dict[str, list] = {}
        for d in days.values():
            for b, xs in d.items():
                pool.setdefault(b, []).extend(xs)
        exps = sorted({rows[i].contract.expiration for i in P.pr})
        for e in exps:
            cols = np.array([j for j, i in enumerate(P.pr) if rows[i].contract.expiration == e], int)
            b = eng._bucket(rows[P.pr[cols[0]]].dte)
            if pool.get(b):
                self.e_groups.append((cols, np.array(pool[b], float)))
        self.info["iv"] = {"kind": "Tradier - OCC residuals at the money, per expiry", "sessions": len(days),
                           "expiries": len(self.e_groups), "of": len(exps),
                           **self._held_share(np.concatenate([c for c, _ in self.e_groups] or [np.zeros(0, int)]))}
        if not self.e_groups:
            self.why["iv"] = "no Tradier-vs-OCC residuals saved yet"

    def _held_share(self, drawn) -> dict:
        """The share of |exposure at the price| whose IV is held (not drawn), over the priceable contracts and over the
        nearest expiry's (None without one)."""
        P = self.P
        ae = np.abs(P.e0[P.pr])
        held = np.ones(len(P.pr), bool)
        held[np.asarray(drawn, int)] = False
        sub = P.sub[P.pr]
        share = lambda m: float(ae[m & held].sum() / ae[m].sum()) if ae[m].sum() > 0 else None
        return {"held_share": share(np.ones(len(P.pr), bool)), "held_share_nearest": share(sub)}

    def on(self, g: str) -> bool:
        return self.why[g] is None

    def draw(self, rng, groups) -> tuple:
        """(OI factor per row or None, ratio factor or None, IV per priceable contract or None, IVs refused)."""
        P = self.P
        f = self._oi_draw(rng) if "oi" in groups and self.on("oi") else None
        kf = rng.uniform(self.rlo, self.rhi) / self.r0 if "ratio" in groups and self.on("ratio") else None
        vol, refused = None, 0
        if "iv" in groups and self.on("iv"):
            vol = P.vol.copy()
            if P.fwd.any():
                v, ok = solve_iv(rng.uniform(self.qB, self.qA), self.qF, self.qK, self.qT, self.qD, self.qC, self.qV)
                refused = int((~ok).sum())
                vol = np.where(self.held, vol, self.by_strike(np.where(ok, v, self.qV)))
            else:
                for cols, pool in self.e_groups:
                    vol[cols] = np.maximum(vol[cols] + pool[rng.integers(len(pool))], pricing.MIN_VOL)
        return f, kf, vol, refused

    def by_strike(self, v):
        """Every contract's volatility from the quoted strikes' (strike_vol.weights and past_end, all at once)."""
        vol = np.bincount(self.row, weights=self.w * v[self.col], minlength=len(self.held))
        vol[self.far] = np.minimum(np.maximum(np.minimum(vol[self.far], self.cap), strike_vol.FLOOR * v[self.end]), strike_vol.MAX_VOL)
        return vol


_ERFC = None


def _ncdf(x):
    global _ERFC
    if _ERFC is None:
        _ERFC = np.frompyfunc(math.erfc, 1, 1)
    return 0.5 * _ERFC(-x / math.sqrt(2.0)).astype(float)


def black76(f, k, t, df, vol, is_call):
    sq = np.sqrt(t)
    d1 = (np.log(f / k) + 0.5 * vol * vol * t) / (vol * sq)
    d2 = d1 - vol * sq
    call = df * (f * _ncdf(d1) - k * _ncdf(d2))
    return np.where(is_call, call, call - df * (f - k)), d1


def solve_iv(u, f, k, t, df, is_call, v0, iters: int = 8):
    """Vectorized Black-76 IV for prices u: Newton from v0 (the point IV, which solves the mid). ok is False where the solve
    did not converge (to 1e-9 x the price); those keep v0. Put prices by parity, exact on (F, DF)."""
    v = v0.copy()
    with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
        return _newton(u, f, k, t, df, is_call, v, iters)


def _newton(u, f, k, t, df, is_call, v, iters):
    for _ in range(iters):
        p, d1 = black76(f, k, t, df, v, is_call)
        vega = df * f * np.exp(-0.5 * d1 * d1) / pricing.SQRT_2PI * np.sqrt(t)
        step = np.where(vega > 0, (p - u) / np.where(vega > 0, vega, 1.0), 0.0)
        v = np.clip(v - step, pricing.MIN_VOL, eng.MAX_IV)
    p, d1 = black76(f, k, t, df, v, is_call)
    vega = df * f * np.exp(-0.5 * d1 * d1) / pricing.SQRT_2PI * np.sqrt(t)
    return v, (np.abs(p - u) <= 1e-9 * np.maximum(u, 1.0)) & (vega > 0)


def run_draw(P: Prep, f, kf, vol) -> dict:
    """One draw's levels. f: OI factor per row (None = 1); kf: ETF ratio factor (None = 1); vol: IV per priceable
    contract (None = the point IVs)."""
    n = len(P.rows)
    oi = P.oi0 if f is None else P.oi0 * f
    k = None
    if kf is not None:
        oi = np.where(P.etf, oi / kf, oi)
        k = np.where(P.etf[P.pr], P.k * kf, P.k)
    w = P.sign[P.pr] * oi[P.pr]
    mask = np.zeros(len(P.pr), bool)
    if vol is not None:
        mask |= vol != P.vol
    if k is not None:
        mask |= P.etf[P.pr]
    if mask.any():
        kk = P.k if k is None else k
        vv = P.vol if vol is None else vol
        mask &= P.live0 | P._live(kk, P._drift(np.arange(len(P.pr)), vv), vv * P.sq)
    changed = np.nonzero(mask)[0]
    exact = f is None and kf is None and vol is None
    if not len(changed):
        H = P.H
        e = P.e0 if f is None else P.e0 * f
        if kf is not None:
            e = np.where(P.etf, e / kf, e)
    else:
        kk = P.k if k is None else k
        vv = P.vol if vol is None else vol
        H = None
        if P.numpy:
            H = P.H.copy()
            H[:, changed] = P._h(changed, kk[changed], vv[changed])
        e = P.e0 * (1.0 if f is None else f)
        if kf is not None:
            e = np.where(P.etf, e / kf, e)
        # the changed contracts' exposure at the price, from the same terms (gamma at P = S)
        t = P._drift(changed, vv[changed])
        vs = vv[changed] * P.sq[changed]
        d1 = (np.log(P.s / kk[changed]) + t) / vs
        g = P.dq[changed] * (np.exp(-0.5 * d1 * d1) / pricing.SQRT_2PI) / (P.s * vv[changed] * P.sq[changed])
        rows_c = P.pr[changed]
        e = e.copy()
        e[rows_c] = w[changed] * g * P.mult[rows_c] * P.scale
    kk = P.k if k is None else k
    vv = None if vol is None else vol
    prof_all = P.profile(w, None, H, k, vv)
    prof_sub = None
    if P.flip_ok:
        Hs = None
        if H is not None and (len(P.sub_pr) >= eng.NUMPY_MIN or not exact):   # the engine's loop only where it is exact
            Hs = P.Hsub if H is P.H and P.Hsub is not None else np.ascontiguousarray(H[:, P.sub_pr])
        prof_sub = _sub_profile(P, w, Hs, k, vv)
    assert len(e) == n
    return _levels(P, e, prof_all, prof_sub)


def _sub_profile(P: Prep, w, Hs, k, vol):
    """The nearest expiry's profile: its contracts alone, chunked from its first, as engine.compute on it alone."""
    cols = P.sub_pr
    if Hs is None:
        return P.profile(w, cols, None, k, vol)
    wm = w[cols] * P.mult[P.pr][cols]
    tot = np.zeros(len(P.grid))
    for i in range(0, len(cols), eng.NUMPY_CHUNK):
        j = slice(i, i + eng.NUMPY_CHUNK)
        tot += (wm[j] * Hs[:, j]).sum(axis=1)
    return [(p, float(t) * eng.unit_scale(P.cfg.unit, p)) for p, t in zip(P.grid, tot)]


def _band(xs: list) -> Optional[dict]:
    v = [x for x in xs if x is not None]
    if not v:
        return None
    q = np.percentile(np.array(v, float), PCTS)
    return {**{f"p{p}": float(x) for p, x in zip(PCTS, q)}, "n": len(v)}


def compute(res, snap, cfg, summary: dict, market: str, *, oi_hist=None, ratio_range=None, resid=None,
            n_draws: int = N_DRAWS, n_group: int = N_GROUP, inputs_by: Optional[datetime] = None) -> dict:
    """The bands for one calculation (index prices). See the module note. inputs_by: when the calculation reached the
    bands (offer), after every chain response of it had arrived; asof is the calculation's start."""
    from .session import key_levels
    t0 = time.perf_counter()
    base = {"version": VERSION, "asof": res.asof.isoformat(), "market": market, "chain": snap.source, "held": HELD,
            "label": "model: how far each level moves when open interest changes more or less than usual, and other quotes and ETF ratios are drawn",
            "inputs_by": inputs_by.isoformat() if inputs_by else None,
            "roll_week": marketcal.roll_week(res.asof.astimezone(marketcal.NY).date())}
    if np is None:
        return {**base, "status": "unavailable", "reason": "numpy is not installed"}
    base["numpy"] = np.__version__                   # the generator streams and percentiles are numpy's
    if res.status == "UNAVAILABLE" or not res.rows:
        return {**base, "status": "unavailable", "reason": "no calculation"}
    em = (summary.get("extras") or {}).get("expected_move") or {}
    sigma = em.get("daily_points")
    P = Prep(res, snap, cfg, summary)
    D = Draws(P, oi_hist, ratio_range, resid, sigma)
    on = [g for g in GROUPS if D.on(g)]
    groups = {g: {"on": D.on(g), "why": D.why[g], **D.info[g]} for g in GROUPS}
    if not on:
        return {**base, "status": "unavailable", "reason": "no input could be drawn: " +
                "; ".join(f"{g}: {D.why[g]}" for g in GROUPS), "groups": groups}
    seed = seed_of(market, base["asof"])
    point = key_levels(summary)
    out_lv: dict[str, dict] = {}

    def batch(rng, gs, n):
        got: dict[str, list] = {k: [] for k in LEVELS}
        refused = 0
        for _ in range(n):
            f, kf, vol, rf = D.draw(rng, gs)
            refused += rf
            lv = run_draw(P, f, kf, vol)
            for k in LEVELS:
                got[k].append(lv.get(k))
        return got, refused

    allv, refused = batch(np.random.Generator(np.random.PCG64(seed)), set(on), n_draws)
    widths: dict[str, dict] = {}
    for g in on:
        gv, _ = batch(np.random.Generator(np.random.PCG64([seed, 1 + GROUPS.index(g)])), {g}, n_group)
        for k in LEVELS:
            b = _band(gv[k])
            widths.setdefault(k, {})[g] = None if b is None else b["p90"] - b["p10"]
    for k in LEVELS:
        if point.get(k) is None:
            continue
        b = _band(allv[k])
        if b is None:
            continue
        w = {g: x for g, x in widths.get(k, {}).items() if x is not None}
        most = max(w, key=w.get) if w and max(w.values()) > 0 else None
        out_lv[k] = {"point": point[k], **b, "width_by_group": w, "most": most}
        wall = summary.get({"CW": "call_wall", "PW": "put_wall"}.get(k)) or {}
        if wall.get("top", wall.get("price")) != wall.get("price"):      # held (gexsys/steady.py): a draw takes its own largest strike
            out_lv[k]["held"] = True
        if k in ("ZG", "flip"):
            out_lv[k]["no_crossing"] = sum(x is None for x in allv[k]) / n_draws
    if "iv" in groups and groups["iv"]["on"]:
        groups["iv"]["refused_share"] = refused / max(1, n_draws * groups["iv"].get("quoted", 0))
    return {**base, "status": "ok", "ref_price": P.s, "draws": n_draws, "draws_per_group": n_group, "seed": seed,
            "groups": groups, "levels": out_lv, "seconds": round(time.perf_counter() - t0, 2)}


# ------------------------------------------------------------------------------------------- the background runner
# The pipeline hands each calculation over (offer: references only, no work); one thread computes a market's bands at
# most every INTERVAL_S from the newest inputs. Local app only: the hosted build never starts the runner.

_LOCK = threading.Lock()
_INPUTS: dict = {}                # (market, chain) -> the newest calculation's inputs
_OUT: dict = {}                   # (market, chain) -> the newest bands
ROOTS = {"NQ": "NDX", "ES": "SPX"}
RESID_MAX_AGE_S = 600             # the OCC-path calculation compared with a Tradier one: at most 10 minutes apart
RESID_DAYS = 60


def _now() -> datetime:
    return datetime.now(timezone.utc)


def offer(market: str, res, snap, cfg, summary: dict) -> None:
    """A calculation handed over, after every response of its chain arrived: inputs_by is this PC's clock now."""
    key = (market, snap.source)
    with _LOCK:
        _INPUTS[key] = {"res": res, "snap": snap, "cfg": cfg, "summary": summary, "inputs_by": _now()}


def latest(market: str, chain: str) -> Optional[dict]:
    with _LOCK:
        return _OUT.get((market, chain))


def ratio_range(snaps: Path, market: str, chain: str, asof: datetime, r0: Optional[float]) -> Optional[tuple]:
    """(lowest, highest, saved snapshots used) of this calculation's ETF ratio r0 and saved_ratios; None without r0."""
    if not r0:
        return None
    seen = saved_ratios(snaps, market, chain, asof)
    return min([r0] + seen), max([r0] + seen), len(seen)


def one_pass(root: Path, market: str, res, snap, cfg, summary: dict, resid: Optional[dict], inputs_by: Optional[datetime]) -> dict:
    """The bands of one calculation, with the open interest pairs and the ETF ratios saved before it. (A pair's factors and a
    file's session are kept by the process this runs in: the files never change.)"""
    snaps = root / "snapshots"
    return compute(res, snap, cfg, summary, market, resid=resid, inputs_by=inputs_by,
                   oi_hist=oi_history(root / "occ_cache" / "raw", snaps, market, ROOTS[market], res.asof),
                   ratio_range=ratio_range(snaps, market, snap.source, res.asof, snap.etf_ratio))


class Runner:
    def __init__(self, root: Path, call=here):
        """call: where a pass is computed, `here` or a helper process's `call` (gexsys/helper.py)."""
        self.root, self.call = Path(root), call
        self.done: dict = {}                     # key -> (asof done, monotonic time)

    def start(self) -> None:
        if np is None:                                 # no numpy (the hosted build): no bands, said on Data health
            log.info("level bands off: numpy is not installed")
            return
        def loop():
            while True:
                try:
                    self.tick()
                except Exception:                # a failed pass must not end the thread; the next one retries
                    log.exception("bands pass failed")
                time.sleep(15)
        threading.Thread(target=loop, daemon=True, name="bands").start()

    def tick(self) -> None:
        with _LOCK:
            items = list(_INPUTS.items())
        fresh = {k[0] for k, v in items if k[1] == "tradier" and v["res"].status != "UNAVAILABLE"
                 and (_now() - v["res"].asof).total_seconds() <= RESID_MAX_AGE_S}
        for key, inp in items:
            if key[1] != "tradier" and key[0] in fresh:
                continue                         # the OCC path is the shown chain only while Tradier is down
            asof = inp["res"].asof
            last = self.done.get(key)
            if last and (last[0] == asof or time.monotonic() - last[1] < INTERVAL_S):
                continue
            self.done[key] = (asof, time.monotonic())
            self.run(key, inp)

    def resid_path(self, market: str) -> Path:
        return self.root / "bands" / f"resid-{market}.json"       # Tradier-derived: this PC only

    def load_resid(self, market: str) -> dict:
        try:
            return json.loads(self.resid_path(market).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def save_resid(self, market: str, day: str, by_bucket: dict) -> None:
        from .atomic import write_text
        d = self.load_resid(market)
        days = d.get("days") or {}
        days[day] = by_bucket                                     # the day's newest comparison
        days = dict(sorted(days.items())[-RESID_DAYS:])
        p = self.resid_path(market)
        p.parent.mkdir(parents=True, exist_ok=True)
        write_text(p, json.dumps({"version": VERSION, "days": days}))

    def log_path(self, market: str, chain: str, day: date) -> Path:
        """Every pass, one JSON line, by ET day: the band study's input (studies/band_width/v4.json; v1 to v3 for the rows of bands-v1
        to bands-v3). This PC only."""
        return self.root / "bands" / f"{market}-{chain.replace('+', '')}" / f"{day:%Y%m%d}.jsonl"

    def append_log(self, market: str, chain: str, out: dict) -> None:
        if out.get("status") != "ok":
            return
        p = self.log_path(market, chain, datetime.fromisoformat(out["asof"]).astimezone(marketcal.NY).date())
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("a", encoding="utf-8") as f:            # append only: a pass, once written, is never changed
                f.write(json.dumps(out, separators=(",", ":")) + "\n")
        except OSError as e:
            log.warning("could not save the bands pass: %s", e)

    def run(self, key, inp) -> None:
        market, chain = key
        res, snap, cfg, summary = inp["res"], inp["snap"], inp["cfg"], inp["summary"]
        day = res.asof.astimezone(marketcal.NY).date()
        sigma = ((summary.get("extras") or {}).get("expected_move") or {}).get("daily_points")
        if chain == "tradier" and sigma:
            with _LOCK:
                occ = _INPUTS.get((market, "occ+lse"))
            if occ and abs((occ["res"].asof - res.asof).total_seconds()) <= RESID_MAX_AGE_S:
                by = residuals(res, occ["res"], sigma)
                if by:
                    self.save_resid(market, day.isoformat(), by)
        out = self.call("gexsys.bands:one_pass", self.root, market, res, snap, cfg, summary,
                        None if chain == "tradier" else self.load_resid(market), inp.get("inputs_by"))
        with _LOCK:
            _OUT[key] = out
        self.append_log(market, chain, out)
        log.info("bands %s %s: %s in %s s", market, chain, out.get("status"), out.get("seconds"))
