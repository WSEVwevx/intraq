"""Independent recount of one bands-v4 pass from docs/METHODOLOGY.md section 4f (with 4, 4a and 4b) alone, by the
verifier: bands-v2 on 20 Dec 2026, bands-v3 on 26 Dec 2026, both without reading gexsys/bands.py or the code that makes the
volatilities; each bucket's usual growth (bands-v4, 29 Dec 2026) from the document's words, sharing no code with bands.py.
Used by tools/verify_bands.py.

Only numpy, the standard library and gexsys.marketcal.  No gexsys engine code is used.
recount(inp) -> row of the claim's shape;  compare(claim, mine) -> list of differences.
The volatility of every strike is worked out here again from the quotes (4b) and must agree with the calculation's own on
every contract (inp["rows"][i]["iv"], relative 1e-6) before anything is drawn from it.
"""
from __future__ import annotations

import collections
import datetime as dt
import glob
import gzip
import hashlib
import json
import math
import os
import sys

import numpy as np

try:
    from gexsys import marketcal as mc
except ImportError:  # running outside the repo: load the calendar file alone
    import importlib.util
    _p = os.environ.get("INTRAQ_MARKETCAL", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gexsys", "marketcal.py"))
    _s = importlib.util.spec_from_file_location("marketcal_only", _p)
    mc = importlib.util.module_from_spec(_s)
    sys.modules["marketcal_only"] = mc
    _s.loader.exec_module(mc)

UTC = dt.timezone.utc
MIN_T = 60.0 / (365.0 * 86400.0)          # one minute in years (365-day year)
YEAR_S = 365.0 * 86400.0
QUOTE_VOL = 0.05                            # half a quote's spread is worth at most 5 volatility points
IV_MAX = 5.0
MAX_DTE = 45                                # the basket (section 6): days from the session's opening bell
SISTER = {"NDXP": "QQQ", "QQQ": "NDXP", "SPXW": "SPY", "SPY": "SPXW"}      # the other product's expiry (4b)
LENT_DAYS, LENT_MIN = 7, 6                  # read off it: an expiry within 7 x 24 hours, from 6 quoted strikes on
IV_TOL = 1e-6                               # my volatility of a contract against the calculation's own
N_DRAWS, N_GROUP = 400, 100
GROUPS = ("oi", "iv", "ratio")
INDEX_FILE = {"NQ": "NDX", "ES": "SPX"}
LEVELS = ("ZG", "CW", "PW", "C1", "C2", "P1", "P2", "Ab1", "flip")
ETFS = ("QQQ", "SPY")
BAND_WIDTHS = (1, 2, 2.5, 5, 10, 20, 25, 40, 50, 100, 200, 250, 500)


def _ts(s):
    return dt.datetime.fromisoformat(s)


_erfc = np.frompyfunc(math.erfc, 1, 1)


def ncdf(x):
    return 0.5 * _erfc(-np.asarray(x, float) / math.sqrt(2.0)).astype(float)


def npdf(x):
    return np.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def band_width(S):
    best, bd = None, None
    for w in BAND_WIDTHS:
        d = abs(0.07 * S / w - 60.0)
        if bd is None or d < bd:
            best, bd = w, d
    return best


# ------------------------------------------------------------------ OCC files
def parse_occ(path):
    """-> dict (product, expiry date, strike, 'C'|'P') -> OI, and the earliest expiry."""
    out, earliest = {}, None
    with gzip.open(path, "rt") as fh:
        text = fh.read()
    for ln in text.splitlines():
        p = ln.split("\t")
        if len(p) < 10 or not p[2].strip().isdigit():
            continue
        prod = p[0].strip()
        e = dt.date(int(p[2]), int(p[3]), int(p[4]))
        k = int(p[5]) + int(p[6]) / 1000.0
        c, pu = int(p[8]), int(p[9])
        earliest = e if earliest is None or e < earliest else earliest
        out[(prod, e, k, "C")] = out.get((prod, e, k, "C"), 0) + c
        out[(prod, e, k, "P")] = out.get((prod, e, k, "P"), 0) + pu
    return out, earliest


def m_bucket(K, S, sigma):
    return min(5, max(-6, math.floor(math.log(K / S) / (sigma / S) / 0.5)))


def dte_bucket(d):
    d = math.floor(d)
    if d < 1:
        return "0"
    if d < 2:
        return "1"
    if d < 8:
        return "2-7"
    if d < 31:
        return "8-30"
    return "31+"


def first_price(snap_root, market, day):
    """first snapshot with asof in day's RTH that has ref_price and extras.expected_move.daily_points."""
    o, c = mc.rth_open_dt(day), mc.rth_close_dt(day)
    for kind in ("OCCLSE", "TRADIER", "OCC"):
        folder = os.path.join(snap_root, f"{market}-{kind}")
        cands = []
        for dd in {o.astimezone(UTC).date(), c.astimezone(UTC).date()}:
            for f in glob.glob(os.path.join(folder, dd.strftime("%Y%m%d"), "*.json")):
                try:
                    with open(f, encoding="utf-8") as fh:
                        s = json.load(fh)
                except Exception:
                    continue
                a = s.get("asof")
                if not a:
                    continue
                t = _ts(a)
                if not (o <= t <= c):
                    continue
                ref = s.get("ref_price")
                dp = ((s.get("extras") or {}).get("expected_move") or {}).get("daily_points")
                if ref is None or dp is None:
                    continue
                cands.append((t, f, float(ref), float(dp)))
        if cands:
            cands.sort()
            return cands[0]
    return None


def occ_pairs(inp, checks):
    market = inp["market"]
    asof = _ts(inp["asof"])
    D = asof.astimezone(mc.NY).date()
    idx = INDEX_FILE[market]
    files = glob.glob(os.path.join(inp["occ_raw"], "*", f"occ_{idx}-*.txt.gz"))
    by_session, not_session = {}, 0
    for f in files:
        mt = dt.datetime.fromtimestamp(os.stat(f).st_mtime, UTC)
        if mt > asof:
            continue
        try:
            data, s = parse_occ(f)
        except (OSError, EOFError, ValueError):   # 4f: an unreadable file is passed over
            continue
        if s is None:
            continue
        if not mc.is_trading_day(s):
            not_session += 1
            continue
        if s >= D:
            continue
        by_session.setdefault(s, []).append((mt, f, data))
    # several copies of one session: the newest by file time, then path; are they identical?
    chosen = {}
    for s, lst in by_session.items():
        lst.sort(key=lambda x: (x[0], x[1]))
        chosen[s] = lst[-1]
        for mt, f, data in lst[:-1]:
            if data != lst[-1][2]:
                checks.append(f"OCC copies of session {s} differ: {f} vs {lst[-1][1]}")
        checks.append(f"session {s}: {len(lst)} file(s), used {os.path.relpath(lst[-1][1], inp['occ_raw'])} "
                      f"written {lst[-1][0].isoformat()} (<= asof {asof.isoformat()})")
    sessions = sorted(chosen)[-61:]
    pairs, gaps, no_price = [], 0, 0
    for a, b in zip(sessions, sessions[1:]):
        if mc.previous_trading_day(b) != a:
            gaps += 1
            continue
        pr = first_price(inp["price_snapshots"], market, b)
        if pr is None:
            no_price += 1
            continue
        pairs.append((a, b, pr))
    out, empty = [], 0
    for a, b, (pt, pf, Sb, sigb) in pairs:
        A, B = chosen[a][2], chosen[b][2]
        both, onb = {}, set()
        for key, ob in B.items():
            prod, e, k, typ = key
            if e < b or k <= 0 or ob <= 0:
                continue
            bk = (typ, m_bucket(k, Sb, sigb), dte_bucket((e - b).days))
            onb.add(bk)
            oa = A.get(key, 0)
            if oa > 0:
                both.setdefault(bk, []).append((prod, e, k, oa, ob))
        # per bucket, in the order of product, expiry and strike: each contract's x, the cumulative share of the OI on a, F
        change = {}
        for bk, lst in both.items():
            lst.sort(key=lambda c: c[:3])
            oa, ob = np.array([c[3] for c in lst], float), np.array([c[4] for c in lst], float)
            change[bk] = (ob / oa, np.cumsum(oa) / oa.sum(), ob.sum() / oa.sum())
        empty += sum(1 for bk in onb if bk not in change)
        out.append(dict(a=a, b=b, change=change))
        checks.append(f"pair {a}->{b}: price {Sb} sigma {sigb} from {os.path.basename(os.path.dirname(os.path.dirname(pf)))}/"
                      f"{os.path.basename(pf)} asof {pt.isoformat()}")
    return out, dict(gaps=gaps, no_price=no_price, not_session=not_session, empty_buckets=empty)


def usual_growth(pairs):
    """{bucket: G} (4f, "Its usual growth"): the n-th root of the product of its F over the n pairs that have one."""
    of = collections.defaultdict(list)
    for p in pairs:
        for bk, (_, _, F) in p["change"].items():
            of[bk].append(F)
    return {bk: float(np.exp(np.mean(np.log(fs)))) for bk, fs in of.items()}


def oi_factors(change, buckets, oi, u, growth):
    """Each contract's OI factor (4f, "Each contract's own change"): its own x by its uniform number, all of a bucket
    scaled so that the bucket's total changes by F / G. buckets: {key: the pass's contracts of it}; no factor: 1."""
    f = np.ones(len(oi))
    for bk, idx in buckets.items():
        if bk not in change:
            continue
        xs, cum, F = change[bk]
        x = xs[np.minimum(np.searchsorted(cum, u[idx], side="right"), len(xs) - 1)]     # the first share above u
        total, moved = oi[idx].sum(), (oi[idx] * x).sum()
        if moved > 0:
            f[idx] = x * (F / growth[bk]) * total / moved
    return f


# ------------------------------------------------------------------ ETF ratio
def ratio_range(inp):
    asof = _ts(inp["asof"])
    D = asof.astimezone(mc.NY).date()
    kind = {"tradier": "TRADIER", "occ+lse": "OCCLSE", "occ+vix": "OCC"}[inp["chain"]]
    vals, n = [inp["etf_ratio"]], 0
    folder = os.path.join(inp["ratio_snapshots"], f"{inp['market']}-{kind}")
    for f in sorted(glob.glob(os.path.join(folder, "*", "*.json"))):
        with open(f, encoding="utf-8") as fh:
            s = json.load(fh)
        a = s.get("asof")
        if not a or s.get("etf_ratio") is None:
            continue
        t = _ts(a)
        if t.astimezone(mc.NY).date() != D or t >= asof:
            continue
        vals.append(float(s["etf_ratio"]))
        n += 1
    return min(vals), max(vals), n


# ------------------------------------------------------------------ the contracts
class Pass:
    def __init__(self, inp):
        self.inp = inp
        R = inp["rows"]
        n = len(R)
        self.n = n
        self.S = S = float(inp["S"])
        self.rate = float(inp["rate"])
        f = lambda k: np.array([float(r[k]) for r in R])
        self.K0 = f("strike")
        self.lk = f("level_strike")
        self.mult = f("multiplier")
        self.oi = f("oi")
        self.sign = f("sign")
        self.iv = np.array([float(r["iv"]) if r["iv"] is not None else 0.0 for r in R])
        self.ty = f("t_years")
        self.dte = f("dte")
        self.expo = f("exposure")
        self.call = np.array([r["type"] == "C" for r in R])
        self.carry = np.array([r["carry"] is not None for r in R])
        self.cT = np.array([r["carry"][0] if r["carry"] else 1.0 for r in R])
        self.DF = np.array([r["carry"][1] if r["carry"] else 1.0 for r in R])
        dq = float(inp["div_yield"]) if inp.get("div_yield") is not None else 0.0
        self.q = np.array([float(r["div_yield"]) if r["div_yield"] is not None else dq for r in R])
        self.etf = np.array([r["root"] in ETFS for r in R])
        self.exp_date = [r["expiry"][:10] for r in R]
        self.nearest = np.array([e == inp["nearest_expiration"] for e in self.exp_date])
        self.pr = self.iv > 0
        self.t = np.maximum(self.ty, MIN_T)
        lo, hi = S * (1 - inp["grid_pct"]), S * (1 + inp["grid_pct"])
        st = int(inp["grid_steps"])
        self.grid = np.array([lo + (hi - lo) * i / (st - 1) for i in range(st)])
        assert inp["unit"] == "usd_per_1pct"

    def terms(self, idx, vol, K, P):
        """gamma(P) x P^2 / 100 x sign x multiplier per unit of OI = head[i] x body[i, j] x P[j], rows idx, prices P."""
        t, carry = self.t[idx], self.carry[idx]
        drift = np.where(carry, np.log(self.cT[idx]) + vol * vol * t / 2.0, (self.rate - self.q[idx] + vol * vol / 2.0) * t)
        D = np.where(carry, self.DF[idx] * self.cT[idx], np.exp(-self.q[idx] * t))
        vs = vol * np.sqrt(t)
        d1 = (np.log(P)[None, :] + (drift - np.log(K))[:, None]) / vs[:, None]
        return self.sign[idx] * self.mult[idx] * D / (vs * 100.0 * math.sqrt(2.0 * math.pi)), np.exp(-0.5 * d1 * d1)


# ------------------------------------------------------------------ levels
def crossings_nearest(grid, prof, S):
    xs = []
    for i in range(len(grid) - 1):
        v0, v1 = prof[i], prof[i + 1]
        if v0 == 0.0:
            xs.append(grid[i])
        elif v0 * v1 < 0:
            xs.append(grid[i] + (grid[i + 1] - grid[i]) * (-v0) / (v1 - v0))
    if not xs:
        return None
    best = xs[0]
    for x in xs[1:]:
        if abs(x - S) < abs(best - S):
            best = x
    return best


def walls(lk_idx, ulk, call, ex, S):
    cs = np.bincount(lk_idx, weights=np.where(call, ex, 0.0), minlength=len(ulk))
    ps = np.bincount(lk_idx, weights=np.where(~call, ex, 0.0), minlength=len(ulk))
    cw = pw = None
    best = -1.0
    for j in range(len(ulk)):          # ascending strikes; strict > keeps the lowest on a tie
        if ulk[j] >= S and cs[j] != 0 and abs(cs[j]) > best:
            best, cw = abs(cs[j]), ulk[j]
    best = -1.0
    for j in range(len(ulk)):
        if ulk[j] <= S and ps[j] != 0 and abs(ps[j]) > best:
            best, pw = abs(ps[j]), ulk[j]
    return cw, pw


def ranked(strikes, nets, abss, S, bw):
    win = np.abs(strikes - S) <= 0.03 * S
    out = {}
    for side, cap in (("call", 7), ("put", 7), ("abs", 3)):
        if side == "call":
            cand = [(float(k), float(v)) for k, v, w in zip(strikes, nets, win) if w and v > 0]
        elif side == "put":
            cand = [(float(k), float(-v)) for k, v, w in zip(strikes, nets, win) if w and v < 0]
        else:
            cand = [(float(k), float(v)) for k, v, w in zip(strikes, abss, win) if w and v > 0]
        cand.sort(key=lambda x: x[0])
        cand.sort(key=lambda x: -x[1])
        # [strike, summed strength]: every strike takes part before any cap (4f). Until 22 Dec 2026 the cap came first, so
        # a cluster whose own strike was fourth could never win: ES Ab1 at 4:00 PM ET that day, one strike here, another by 4f
        kept = []
        for k, s in cand:
            hit = None
            for e in kept:
                if abs(k - e[0]) < bw:
                    hit = e
                    break
            if hit is not None:
                hit[1] += s
            else:
                kept.append([k, s])
        kept.sort(key=lambda e: -e[1])
        out[side] = [e[0] for e in kept[:cap]]
    return out


# ------------------------------------------------------------------ one volatility per strike (4b)
def b76(F, K, T, DF, v, call):
    sT = np.sqrt(T)
    d1 = (np.log(F / K) + v * v * T / 2.0) / (v * sT)
    c = DF * (F * ncdf(d1) - K * ncdf(d1 - v * sT))
    p = np.where(call, c, c - DF * (F - K))
    return p, d1


def otm_price(F, K, T, DF, v, call):
    """Black-76 of an out-of-the-money option, the put by its own formula (no difference of large numbers)."""
    sT = np.sqrt(T)
    d1 = (np.log(F / K) + v * v * T / 2.0) / (v * sT)
    d2 = d1 - v * sT
    return DF * np.where(call, F * ncdf(d1) - K * ncdf(d2), K * ncdf(-d2) - F * ncdf(-d1))


def solve_vol(price, F, K, T, DF, call):
    """The volatility at which the option costs `price`, by bisection on [1e-4, 500%]; nan when there is none."""
    price, F, K, T, DF = (np.asarray(x, float) for x in (price, F, K, T, DF))
    lo, hi = np.full(price.shape, 1e-4), np.full(price.shape, IV_MAX)
    none = ~(price > 0) | (otm_price(F, K, T, DF, hi, call) < price) | (otm_price(F, K, T, DF, lo, call) > price)
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        up = otm_price(F, K, T, DF, mid, call) < price
        lo, hi = np.where(up, mid, lo), np.where(up, hi, mid)
    return np.where(none, np.nan, 0.5 * (lo + hi))


def v5(bid, ask):
    """An ETF option's quote passes V5 (4a): bid above 0, ask above bid, spread at most a tick (0.01) or 25% of the mid."""
    return bid > 0 and ask > bid and ask - bid <= max(0.01, 0.25 * 0.5 * (bid + ask)) + 1e-9


def quote_time(root, exp, stamp, now):
    """When a quote was made (4b): in the cash session now; outside it the bid's stamp (without one the last close), never
    before the last close, after now or after the option stopped trading, and but for SPX and SPXW never more than 15
    minutes after the last close."""
    if mc.session_state(now) == "RTH":
        return now
    close = mc.last_close(now)
    at = _ts(stamp) if stamp else close
    if root not in mc.GTH_ROOTS:
        at = min(at, close + dt.timedelta(minutes=15))
    return max(close, min(at, now, mc.option_trades_until(exp.astimezone(mc.NY).date(), root)))


def basket(listed, asof, max_dte=MAX_DTE):
    """The (root, expiry) of a calculation at asof (section 6): time left, and settled by 9:30 AM ET of the day max_dte days
    after the session's, the one under way or next (from 5:00 PM ET the next trading day's). listed: (root, expiry, when its
    chain was answered); one answered at or after its own expiry holds no live quote and is left out."""
    end = mc.rth_open_dt(mc.globex_date(asof) + dt.timedelta(days=max_dte))
    return {(r, e) for r, e, got in listed if asof < _ts(e) <= end and not (got and _ts(got) >= _ts(e))}


def not_asked(inp, asof):
    """The dates of the raw lists that belong to the basket but have no chain among the answers: a pass saved by code that
    counted the days otherwise, or an answer that failed. A note, not a difference: the bands take the calculation as it is."""
    end = mc.rth_open_dt(mc.globex_date(asof) + dt.timedelta(days=inp.get("max_dte", MAX_DTE)))
    have, am, out = {e[:10] for _, e, _ in inp["listed"]}, INDEX_FILE[inp["market"]], []
    for d in inp.get("dates") or []:
        day = dt.date.fromisoformat(d)
        roots = (am, ETFS[0]) if day == mc.quarterly_expiry(day.year, day.month) else ETFS[:1]
        if d not in have and any(asof < mc.option_expiry_time(day, r) <= end for r in roots):
            out.append(d)
    return out


def quote_day(at):
    """The session a quote made at `at` is of (4b, "read off its sister"): its Globex day. One of 5:00:00 PM ET, the bell the
    evening's SPXW quotes are all stamped with, is still the ending day's: only so does SPY read off SPXW "from 8:15 PM"."""
    return mc.globex_date(at - dt.timedelta(microseconds=1))


class Smiles:
    """The volatility of every strike of every (root, expiration), from the quotes (4b). at(vols) gives them all from the
    quoted strikes' volatilities: the point's with v0, a draw's with drawn ones.
    own: {(root, expiry): its own forward now, in its own prices}, for an expiry read off its sister (self.lent: whose)."""

    def __init__(self, chain, now, own=None):
        # expiration, root, strike: the order of the draws
        chain = sorted(chain, key=lambda e: (_ts(e["expiry"]), e["root"]))
        fresh = {}                                      # ETF root -> its options are quoted anew this morning, since when
        since = mc.etf_quotes_from(now)
        for e in chain:
            if since is not None and e["root"] in ETFS and e["root"] not in fresh:        # its nearest expiry
                per = {}
                for K, typ, bid, ask, stamp in e["options"]:
                    if stamp and _ts(stamp) >= since and v5(bid or 0.0, ask or 0.0):
                        per.setdefault(K, set()).add(typ)
                fresh[e["root"]] = sum(1 for t in per.values() if len(t) == 2) >= 5
        session = mc.globex_date(now)
        q = []                # per strike: F, K, T_q, DF, call, bid, ask (0 when not quoted), quoted in the session of now
        self.index, self.span = {}, []                  # (root, expiry iso, strike) -> place; per expiry its first and end
        for e in chain:
            F, DF, T = e["forward"], e["df"], e["t"]
            exp = _ts(e["expiry"])
            opt = {(K, typ): (bid or 0.0, ask or 0.0, stamp) for K, typ, bid, ask, stamp in e["options"]}
            a = len(q)
            for K in sorted({k for k, _ in opt}):
                call = K >= F
                bid, ask, stamp = opt.get((K, "C" if call else "P"), (0.0, 0.0, None))
                if fresh.get(e["root"]):                # this morning's quotes: now; the others count as not quoted
                    at = now
                    if not stamp or _ts(stamp) < since:
                        bid = ask = 0.0
                else:
                    at = quote_time(e["root"], exp, stamp, now)
                tq = T if at == now else (exp - at).total_seconds() / YEAR_S
                if tq <= 0:
                    tq = T
                tq = max(tq, MIN_T)
                self.index[(e["root"], e["expiry"], K)] = len(q)
                q.append((F, K, tq, DF ** (tq / T), call, bid, ask,
                          (bid > 0 or ask > 0) and (at == now or quote_day(at) >= session)))
            self.span.append((e["root"], a, len(q)))
        F, K, T, DF = (np.array([x[i] for x in q], float) for i in range(4))
        call = np.array([x[4] for x in q], bool)
        bid, ask = np.array([x[5] for x in q], float), np.array([x[6] for x in q], float)
        this = np.array([x[7] for x in q], bool)
        two = (bid > 0) & (ask > bid)
        v = solve_vol(np.where(two, 0.5 * (bid + ask), 0.0), F, K, T, DF, call)
        with np.errstate(invalid="ignore"):
            d1 = (np.log(F / K) + v * v * T / 2.0) / (v * np.sqrt(T))
            quoted = two & np.isfinite(v) & (0.5 * (ask - bid) <= QUOTE_VOL * DF * F * npdf(d1) * np.sqrt(T))
        ceil = solve_vol(ask, F, K, T, DF, call)        # "beyond": the most, what the strike's own ask is worth
        ceil = np.where(np.isfinite(ceil), ceil, np.inf)
        # read off its sister: ends within 7 x 24 hours, none of its own quotes of this session, 6 or more of the sister's
        place_of = {(e["root"], e["expiry"]): (a, b) for e, (_, a, b) in zip(chain, self.span)}
        self.lent = {}
        for e, (root, a, b) in zip(chain, self.span):
            hers = place_of.get((SISTER.get(root), e["expiry"]))
            if (hers and _ts(e["expiry"]) - now <= dt.timedelta(days=LENT_DAYS) and not this[a:b].any()
                    and (quoted & this)[slice(*hers)].sum() >= LENT_MIN):
                self.lent[(root, e["expiry"])] = SISTER[root]
        self.n, draws = len(q), quoted.copy()           # what is drawn: a lent expiry has nothing of its own
        for k in self.lent:
            draws[slice(*place_of[k])] = False
        self.q = np.nonzero(draws)[0]
        self.F, self.K, self.T, self.DF, self.call = F[self.q], K[self.q], T[self.q], DF[self.q], call[self.q]
        self.bid, self.ask, self.v0 = bid[self.q], ask[self.q], v[self.q]
        self.etf_quoted = 0
        self.has = np.zeros(self.n, bool)               # strikes of an expiration with a quoted strike
        place = np.full(self.n, -1)
        place[self.q] = np.arange(len(self.q))
        btw, bey = [], []
        for e, (root, a, b) in zip(chain, self.span):
            me = root, e["expiry"]
            if me in self.lent:                         # her quoted strikes, at the same share of the forward
                if me not in (own or {}):
                    continue                            # no contract of it in the calculation: nothing to work out
                sa, sb = place_of[(self.lent[me], e["expiry"])]
                iq = np.nonzero(quoted[sa:sb])[0] + sa
                at_k, most = K[iq] * (own[me] / F[iq]), np.inf
            else:
                iq = np.nonzero(quoted[a:b])[0] + a
                at_k, most = K[iq], None
                self.etf_quoted += len(iq) if root in ETFS else 0
            if not len(iq):
                continue
            self.has[a:b] = True
            for i in range(a, b):
                if draws[i]:
                    continue
                j = int(np.searchsorted(at_k, K[i]))
                if 0 < j < len(iq):
                    btw.append((i, place[iq[j - 1]], place[iq[j]], (K[i] - at_k[j - 1]) / (at_k[j] - at_k[j - 1])))
                else:
                    six, k6 = (iq[:6], at_k[:6]) if j == 0 else (iq[-6:], at_k[-6:])
                    n = 0 if j == 0 else len(six) - 1
                    dx = k6 - k6.mean()
                    c = dx / (dx * dx).sum() if len(six) > 1 else np.zeros(1)       # the least-squares slope's weights
                    bey.append((i, place[six[n]], K[i] - k6[n], ceil[i] if most is None else most,
                                np.pad(place[six], (0, 6 - len(six))), np.pad(c, (0, 6 - len(six)))))
        self.b = [np.array([x[k] for x in btw], t) for k, t in enumerate((int, int, int, float))]
        self.e = [np.array([x[k] for x in bey], t) for k, t in enumerate((int, int, float, float))]
        self.six = np.array([x[4] for x in bey], int).reshape(-1, 6)
        self.w = np.array([x[5] for x in bey], float).reshape(-1, 6)

    def at(self, vols):
        """Every strike's volatility, the quoted ones' given; nan in an expiration without one."""
        out = np.full(self.n, np.nan)
        out[self.q] = vols
        i, lo, hi, w = self.b
        out[i] = vols[lo] + (vols[hi] - vols[lo]) * w
        i, last, dist, ceil = self.e
        v = np.minimum(vols[last] + (vols[self.six] * self.w).sum(axis=1) * dist, ceil)
        out[i] = np.minimum(np.maximum(v, 0.5 * vols[last]), IV_MAX)
        return out

    def draw(self, u):
        """The quoted strikes' volatilities at the prices u: 8 Newton steps from v0; (volatilities, refused)."""
        F, K, T, DF, v = self.F, self.K, self.T, self.DF, self.v0
        with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
            for _ in range(8):
                p, d1 = b76(F, K, T, DF, v, self.call)
                vega = DF * F * npdf(d1) * np.sqrt(T)
                v = np.where(vega != 0, np.clip(v - (p - u) / np.where(vega != 0, vega, 1.0), 1e-4, IV_MAX), v)
            p, d1 = b76(F, K, T, DF, v, self.call)
            vega = DF * F * npdf(d1) * np.sqrt(T)
            ok = (np.abs(p - u) <= 1e-9 * np.maximum(u, 1.0)) & (vega > 0)
        return np.where(ok, v, self.v0), ~ok


# ------------------------------------------------------------------ the recount
def seed_of(market, asof_iso):
    return int.from_bytes(hashlib.sha256(f"{market}|{asof_iso}".encode()).digest()[:8], "big")


def recount(inp: dict, draws: int = N_DRAWS, per_group: int = N_GROUP) -> dict:
    checks = []
    P = Pass(inp)
    R = inp["rows"]
    S = P.S
    asof = _ts(inp["asof"])
    seed = seed_of(inp["market"], asof.isoformat())
    pr_idx = np.nonzero(P.pr)[0]

    # ---- OI
    pairs, oic = occ_pairs(inp, checks)
    growth = usual_growth(pairs)
    sigma = inp.get("sigma")
    buckets = {}
    if sigma:
        for i, r in enumerate(R):
            buckets.setdefault((r["type"], m_bucket(P.K0[i], S, sigma), dte_bucket(P.dte[i])), []).append(i)
        buckets = {k: np.array(v) for k, v in buckets.items()}
    oi_on = bool(sigma) and len(pairs) > 0

    # ---- ETF ratio
    lo, hi, nsnap = ratio_range(inp)
    now = float(inp["etf_ratio"]) if inp.get("etf_ratio") else None
    ratio_on = bool(P.etf.any()) and now is not None and lo < hi

    # ---- IV: my own volatilities, checked against the calculation's
    own = {(r["root"], r["expiry"]): S * r["carry"][0] * (1.0 if r["own_strike"] is None else r["own_strike"] / r["strike"])
           for r in R if r["carry"]}
    sm = Smiles(inp["chain_quotes"], asof, own)
    point = sm.at(sm.v0)
    at = np.array([sm.index.get((r["root"], r["expiry"], r["strike"] if r["own_strike"] is None else r["own_strike"]), -1)
                   for r in R])
    drawn = (at >= 0) & sm.has[at] & P.pr
    di = np.nonzero(drawn)[0]
    off = np.abs(point[at[di]] / P.iv[di] - 1.0)
    bad = di[~(off <= IV_TOL)]
    iv_off = [f"{len(bad)} of {len(di)} contracts' volatility is not what the quotes give by 4b, largest relative difference "
              f"{off.max():.2g}, by the engine's own kind {dict(collections.Counter(R[i]['iv_source'] for i in bad))}; e.g. "
              + "; ".join(f"{R[i]['root']} {R[i]['expiry'][:10]} {R[i]['type']}{R[i]['own_strike'] or P.K0[i]:g}: claim "
                          f"{P.iv[i]:.7g} mine {point[at[i]]:.7g}" for i in bad[:3])] if len(bad) else []
    odd = sorted(basket(inp["listed"], asof, inp.get("max_dte", MAX_DTE))
                 ^ {(e["root"], e["expiry"]) for e in inp["chain_quotes"]}, key=str)
    if odd:                                             # every one takes part in the draws, with open interest or without
        iv_off.append(f"expirations with volatilities that are not the basket's, or the other way round: {odd[:6]}")
    iv_max_off = float(off.max()) if len(di) else None
    checks.append(f"volatilities: {len(di)} contracts recounted, largest relative difference {iv_max_off}")
    lent = sorted(sm.lent.items(), key=lambda x: (x[0][1], x[0][0]))
    checks.append("read off its sister: " + ("; ".join(f"{r} {e[:10]} on {s}'s" for (r, e), s in lent) or "none"))
    held_mask = P.pr & ~drawn
    aex = np.abs(P.expo)
    held_share = float(aex[held_mask].sum() / aex[P.pr].sum())
    held_share_nearest = float(aex[held_mask & P.nearest].sum() / aex[P.pr & P.nearest].sum())
    iv_on = len(sm.q) > 0

    # ---- fixed parts
    cov_all = aex[P.pr].sum() >= inp["min_profile_coverage"] * aex.sum()
    cov_near = aex[P.pr & P.nearest].sum() >= inp["min_profile_coverage"] * aex[P.nearest].sum()
    vol0 = np.maximum(P.iv, 1e-4)
    near = P.nearest[pr_idx]
    head0, body0 = P.terms(pr_idx, vol0[pr_idx], P.K0[pr_idx], P.grid)
    ulk, lk_idx = np.unique(P.lk, return_inverse=True)
    nidx = np.nonzero(P.nearest)[0]
    nulk, nlk_idx = np.unique(P.lk[nidx], return_inverse=True)
    bw = band_width(S)

    def levels_of(fac, kf, vols):
        """fac: OI factor per contract; kf: ratio factor; vols: every strike's drawn volatility (None = unchanged)."""
        oi_eff = P.oi * fac
        ex = P.expo * fac
        vol, K = P.iv, P.K0
        if kf != 1.0:
            oi_eff, ex = np.where(P.etf, oi_eff / kf, oi_eff), np.where(P.etf, ex / kf, ex)
            K = np.where(P.etf, P.K0 * kf, P.K0)
        if vols is not None:
            vol = P.iv.copy()
            vol[di] = vols[at[di]]
        ch = np.nonzero(P.pr & ((vol != P.iv) | (K != P.K0)))[0]
        head, body = head0, body0
        if len(ch):                                    # priced again in full: no contract is left at its old terms
            vv = np.where(vol == P.iv, vol0, vol)
            head, body = P.terms(pr_idx, vv[pr_idx], K[pr_idx], P.grid)
            h, b = P.terms(ch, vv[ch], K[ch], np.array([S]))
            ex = ex.copy()
            ex[ch] = oi_eff[ch] * h * b[:, 0] * S
        w = oi_eff[pr_idx] * head
        prof = (w @ body) * P.grid
        profn = (w[near] @ body[near]) * P.grid
        out = {}
        out["ZG"] = crossings_nearest(P.grid, prof, S) if cov_all else None
        out["flip"] = crossings_nearest(P.grid, profn, S) if cov_near else None
        out["CW"], out["PW"] = walls(lk_idx, ulk, P.call, ex, S)
        nets = np.bincount(nlk_idx, weights=ex[nidx], minlength=len(nulk))
        abss = np.bincount(nlk_idx, weights=np.abs(ex[nidx]), minlength=len(nulk))
        rk = ranked(nulk, nets, abss, S, bw)
        out["C1"] = rk["call"][0] if len(rk["call"]) > 0 else None
        out["C2"] = rk["call"][1] if len(rk["call"]) > 1 else None
        out["P1"] = rk["put"][0] if len(rk["put"]) > 0 else None
        out["P2"] = rk["put"][1] if len(rk["put"]) > 1 else None
        out["Ab1"] = rk["abs"][0] if len(rk["abs"]) > 0 else None
        return out

    ones = np.ones(P.n)
    point_check = levels_of(ones, 1.0, None)
    refusals = [0]

    def one_draw(rng, on, count_refusals):
        fac, kf, vols = ones, 1.0, None
        if "oi" in on:
            pair = pairs[int(rng.integers(len(pairs)))]
            fac = oi_factors(pair["change"], buckets, P.oi, rng.random(P.n), growth)
        if "ratio" in on:
            kf = float(rng.uniform(lo, hi)) / now
        if "iv" in on:
            vq, bad = sm.draw(rng.uniform(sm.bid, sm.ask))
            if count_refusals:
                refusals[0] += int(bad.sum())
            vols = sm.at(vq)
        return levels_of(fac, kf, vols)

    groups_on = [g for g, o in zip(GROUPS, (oi_on, iv_on, ratio_on)) if o]
    rng = np.random.Generator(np.random.PCG64(seed))
    comb = [one_draw(rng, groups_on, True) for _ in range(draws)]
    per = {}
    for i, g in enumerate(GROUPS):
        if g in groups_on:
            r2 = np.random.Generator(np.random.PCG64([seed, 1 + i]))
            per[g] = [one_draw(r2, [g], False) for _ in range(per_group)]

    levels = {}
    for name in LEVELS:
        pt = inp["points"].get(name)
        if pt is None:
            continue
        vals = [d[name] for d in comb if d[name] is not None]
        row = {"point": pt, "largest": (inp.get("largest") or {}).get(name, pt), "point_recomputed": point_check[name]}
        if vals:
            pc = np.percentile(np.array(vals, float), [10, 25, 50, 75, 90])
            row.update({k: float(v) for k, v in zip(("p10", "p25", "p50", "p75", "p90"), pc)})
        row["n"] = len(vals)
        wbg = {}
        for g in groups_on:
            gv = [d[name] for d in per[g] if d[name] is not None]
            if gv:
                a = np.percentile(np.array(gv, float), [10, 90])
                wbg[g] = float(a[1] - a[0])
            else:
                wbg[g] = None
        row["width_by_group"] = wbg
        most, mw = None, 0.0
        for g in groups_on:
            if wbg[g] is not None and wbg[g] > mw:
                most, mw = g, wbg[g]
        row["most"] = most
        if name in ("ZG", "flip"):
            row["no_crossing"] = (draws - len(vals)) / draws
        levels[name] = row

    groups = {
        "oi": dict(on=oi_on, why=None if oi_on else "no sigma or no pair", pairs=len(pairs),
                   **{"from": pairs[0]["a"].isoformat() if pairs else None,
                      "to": pairs[-1]["b"].isoformat() if pairs else None}, **oic),
        "iv": dict(on=iv_on, why=None if iv_on else "nothing to draw", quoted=int(len(sm.q)),
                   etf_quoted=int(sm.etf_quoted), held=int(held_mask.sum()),
                   held_share=held_share, held_share_nearest=held_share_nearest,
                   refused_share=refusals[0] / (draws * len(sm.q)) if len(sm.q) else None),
        "ratio": dict(on=ratio_on, why=None if ratio_on else "no ETF options or lo = hi",
                      lo=lo, hi=hi, now=now, snapshots=nsnap),
    }
    return {"seed": seed, "ref_price": S, "draws": draws, "draws_per_group": per_group, "numpy": np.__version__,
            "roll_week": mc.roll_week(asof.astimezone(mc.NY).date()),
            "groups": groups, "levels": levels, "iv_off": iv_off, "iv_max_off": iv_max_off,
            "lent": [[r, e, s] for (r, e), s in lent], "not_asked": not_asked(inp, asof), "_checks": checks}


# ------------------------------------------------------------------ compare
EXACT_GROUP = {"oi": ("on", "pairs", "from", "to", "empty_buckets", "gaps", "no_price", "not_session"),
               "iv": ("on", "quoted", "etf_quoted", "held"),
               "ratio": ("on", "lo", "hi", "now", "snapshots")}
REL9_GROUP = {"iv": ("held_share", "held_share_nearest")}
STRIKE_LEVELS = ("CW", "PW", "C1", "C2", "P1", "P2", "Ab1")


def compare(claim: dict, mine: dict) -> list:
    out = list(mine.get("iv_off") or [])          # a volatility of the calculation that 4b does not give

    def ex(path, a, b):
        if a != b:
            out.append(f"{path}: claim {a!r} mine {b!r} (exact)")

    def rel(path, a, b, tol):
        if a is None or b is None:
            if a is not b:
                out.append(f"{path}: claim {a!r} mine {b!r}")
            return
        if abs(a - b) > tol * abs(a):
            out.append(f"{path}: claim {a!r} mine {b!r} diff {b - a:.3g} (rel tol {tol:g})")

    for k in ("seed", "ref_price", "draws", "draws_per_group", "numpy", "roll_week"):
        ex(k, claim.get(k), mine.get(k))
    # a ratio group that both sides have off drew nothing: the row then gives only the reason, and this recount's lo = hi
    # says no more (the first pass after midnight ET: four false mismatches on 22 Dec 2026)
    idle = not claim["groups"]["ratio"].get("on") and not mine["groups"]["ratio"].get("on")
    for g, keys in EXACT_GROUP.items():
        for k in keys:
            if g == "ratio" and idle and k not in claim["groups"][g]:
                continue
            ex(f"groups.{g}.{k}", claim["groups"][g].get(k), mine["groups"][g].get(k))
    for g, keys in REL9_GROUP.items():
        for k in keys:
            rel(f"groups.{g}.{k}", claim["groups"][g].get(k), mine["groups"][g].get(k), 1e-9)
    ex("groups.iv.refused_share", claim["groups"]["iv"].get("refused_share"), mine["groups"]["iv"].get("refused_share"))
    for name in set(claim["levels"]) | set(mine["levels"]):
        c, m = claim["levels"].get(name), mine["levels"].get(name)
        if c is None or m is None:
            out.append(f"levels.{name}: present in claim {c is not None}, mine {m is not None}")
            continue
        strike = name in STRIKE_LEVELS
        for k in ("point", "p10", "p25", "p50", "p75", "p90"):
            if strike:
                ex(f"levels.{name}.{k}", c.get(k), m.get(k))
            else:
                rel(f"levels.{name}.{k}", c.get(k), m.get(k), 1e-6)
        if strike:                                   # a held wall (gexsys/steady.py) is not the largest strike: its `top` is
            ex(f"levels.{name}.point(recomputed)", m.get("largest"), m.get("point_recomputed"))
        else:
            rel(f"levels.{name}.point(recomputed)", c.get("point"), m.get("point_recomputed"), 1e-6)
        ex(f"levels.{name}.n", c.get("n"), m.get("n"))
        ex(f"levels.{name}.most", c.get("most"), m.get("most"))
        ex(f"levels.{name}.held", bool(c.get("held")), name in ("CW", "PW") and m.get("largest") != m.get("point"))
        if name in ("ZG", "flip"):
            ex(f"levels.{name}.no_crossing", c.get("no_crossing"), m.get("no_crossing"))
        cw, mw = c.get("width_by_group") or {}, m.get("width_by_group") or {}
        for g in set(cw) | set(mw):
            if strike:
                ex(f"levels.{name}.width_by_group.{g}", cw.get(g), mw.get(g))
            else:
                a, b = cw.get(g), mw.get(g)
                if a is not None and b is not None and a == 0:
                    ex(f"levels.{name}.width_by_group.{g}", a, b)
                else:
                    rel(f"levels.{name}.width_by_group.{g}", a, b, 1e-6)
    return out


if __name__ == "__main__":
    import time
    for path in sys.argv[1:]:
        t0 = time.time()
        inp = json.load(open(path, encoding="utf-8"))
        mine = recount(inp)
        claim = json.load(open(path.replace("_inputs.json", "_claim.json"), encoding="utf-8"))
        diffs = compare(claim, mine)
        print(f"== {os.path.basename(path)}  ({time.time() - t0:.0f} s)")
        for c in mine["_checks"]:
            print("  check:", c)
        out = {k: v for k, v in mine.items() if k != "_checks"}
        json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), os.path.basename(path).replace("_inputs.json", "_mine.json")), "w"), indent=1, default=str)
        print("  MATCH" if not diffs else "\n".join("  DIFF " + d for d in diffs))
