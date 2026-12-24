"""Independent recount of one bands-v2 pass from docs/METHODOLOGY.md section 4f alone (written by the verifier
subagent, 20 Dec 2026, without reading gexsys/bands.py; its file sha256 70eb231cf442218c, then four changes that move
no number: the calendar's path, files closed after reading, no overflow warning, an unused name removed;
and two rules the review of the bands-v2 PR settled in 4f and bands.py alike: an unreadable OCC file is passed
over, and the ratio snapshots are those saved before the pass). Used by tools/verify_bands.py.

Only numpy, the standard library and gexsys.marketcal.  No gexsys engine code is used.
recount(inp) -> row of the claim's shape;  compare(claim, mine) -> list of differences.
Variant switches (where 4f is ambiguous) are module constants; the defaults are the readings
that reproduce the claims (see REPORT.md).
"""
from __future__ import annotations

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
QUOTE_TOL, QUOTE_MAX_VOL_ERR = 0.005, 0.02
IV_MAX = 5.0
N_DRAWS, N_GROUP = 400, 100
GROUPS = ("oi", "iv", "ratio")
INDEX_FILE = {"NQ": "NDX", "ES": "SPX"}
LEVELS = ("ZG", "CW", "PW", "C1", "C2", "P1", "P2", "Ab1", "flip")
BAND_WIDTHS = (1, 2, 2.5, 5, 10, 20, 25, 40, 50, 100, 200, 250, 500)

# ---- readings of ambiguous points (see REPORT.md) ----
NEWTON_FINAL_EVAL = True       # the acceptance test uses p, vega re-evaluated at the final v
OCC_ALL_PRODUCTS = True        # factor buckets use every product in the OCC file (NDX, NDXP, 2NDX, ...)
EMPTY_ON_B = "oi>0"            # "contracts on b" = listed on b with OI above 0
PAIR_ORDER = "ascending"       # integers(n_pairs) indexes the pairs oldest first
GROUP_SEED_OFFSET = 1          # PCG64([seed, 1 + i]), i = 0, 1, 2
NEAREST_FILL = False           # "nearest strike": the two neighbours; own IV only when it has neither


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
    # several copies of one session: newest by file time, then path; check they are identical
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
        num, den, onb = {}, {}, set()
        for key, ob in B.items():
            prod, e, k, typ = key
            if not OCC_ALL_PRODUCTS and prod not in inp["_roots"]:
                continue
            if e < b or k <= 0:
                continue
            bk = (typ, m_bucket(k, Sb, sigb), dte_bucket((e - b).days))
            if EMPTY_ON_B == "oi>0":
                if ob > 0:
                    onb.add(bk)
            else:
                onb.add(bk)
            oa = A.get(key, 0)
            if ob > 0 and oa > 0:
                num[bk] = num.get(bk, 0) + ob
                den[bk] = den.get(bk, 0) + oa
        fac = {bk: num[bk] / den[bk] for bk in num}
        empty += sum(1 for bk in onb if bk not in fac)
        out.append(dict(a=a, b=b, S=Sb, sigma=sigb, price_file=pf, price_asof=pt.isoformat(), factor=fac))
        checks.append(f"pair {a}->{b}: price {Sb} sigma {sigb} from {os.path.basename(os.path.dirname(os.path.dirname(pf)))}/"
                      f"{os.path.basename(pf)} asof {pt.isoformat()}")
    if PAIR_ORDER == "descending":
        out = out[::-1]
    return out, dict(gaps=gaps, no_price=no_price, not_session=not_session, empty_buckets=empty)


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
        self.etf = np.array([r["root"] in ("QQQ", "SPY") for r in R])
        self.exp_date = [r["expiry"][:10] for r in R]
        self.nearest = np.array([e == inp["nearest_expiration"] for e in self.exp_date])
        self.pr = self.iv > 0
        self.t = np.maximum(self.ty, MIN_T)
        lo, hi = S * (1 - inp["grid_pct"]), S * (1 + inp["grid_pct"])
        st = int(inp["grid_steps"])
        self.grid = np.array([lo + (hi - lo) * i / (st - 1) for i in range(st)])
        assert inp["unit"] == "usd_per_1pct"

    def unit_terms(self, idx, vol, K, P):
        """sign x multiplier x gamma(P) x P^2/100 per unit OI, rows idx, columns P."""
        t = self.t[idx][:, None]
        v = vol[:, None]
        carry = self.carry[idx][:, None]
        drift = np.where(carry, np.log(self.cT[idx])[:, None] + v * v * t / 2.0,
                         (self.rate - self.q[idx][:, None] + v * v / 2.0) * t)
        Dd = np.where(carry, (self.DF[idx] * self.cT[idx])[:, None], np.exp(-self.q[idx][:, None] * t))
        P = np.asarray(P, float)[None, :]
        vs = v * np.sqrt(t)
        d1 = (np.log(P / K[:, None]) + drift) / vs
        g = Dd * npdf(d1) / (P * vs)
        return (self.sign[idx] * self.mult[idx])[:, None] * g * (P * P / 100.0)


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
        # a cluster whose own strike was fourth could never win: ES Ab1 at 4:00 PM ET that day, 7,335 here, 7,300 by 4f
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


# ------------------------------------------------------------------ IV draws
def b76(F, K, T, DF, v, call):
    sT = np.sqrt(T)
    d1 = (np.log(F / K) + v * v * T / 2.0) / (v * sT)
    c = DF * (F * ncdf(d1) - K * ncdf(d1 - v * sT))
    p = np.where(call, c, c - DF * (F - K))
    return p, d1


def newton(F, K, T, DF, v0, call, u):
    v = v0.copy()
    for _ in range(8):
        p, d1 = b76(F, K, T, DF, v, call)
        vega = DF * F * npdf(d1) * np.sqrt(T)
        with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
            step = np.where(vega != 0, (p - u) / np.where(vega != 0, vega, 1.0), 0.0)
        v = np.where(vega != 0, np.clip(v - step, 1e-4, IV_MAX), v)
    if NEWTON_FINAL_EVAL:
        p, d1 = b76(F, K, T, DF, v, call)
        vega = DF * F * npdf(d1) * np.sqrt(T)
    with np.errstate(divide="ignore", over="ignore"):              # a vega next to nothing: refused by the limit, as it should be
        ok = (np.abs(p - u) <= 1e-9 * np.maximum(u, 1.0)) & (vega > 0) & (QUOTE_TOL / np.where(vega > 0, vega, 1) <= QUOTE_MAX_VOL_ERR)
    return np.where(ok, v, v0), ~ok


# ------------------------------------------------------------------ the recount
def seed_of(market, asof_iso):
    return int.from_bytes(hashlib.sha256(f"{market}|{asof_iso}".encode()).digest()[:8], "big")


def recount(inp: dict) -> dict:
    checks = []
    P = Pass(inp)
    R = inp["rows"]
    S = P.S
    inp = dict(inp)
    inp["_roots"] = {r["root"] for r in R if not r["root"] in ("QQQ", "SPY")}
    asof = _ts(inp["asof"])
    seed = seed_of(inp["market"], asof.isoformat())
    pr_idx = np.nonzero(P.pr)[0]

    # ---- OI
    pairs, oic = occ_pairs(inp, checks)
    sigma = inp.get("sigma")
    pass_bk = [(r["type"], m_bucket(P.K0[i], S, sigma), dte_bucket(P.dte[i])) if sigma else None
               for i, r in enumerate(R)]
    pair_fac = []
    for pp in pairs:
        f = pp["factor"]
        pair_fac.append(np.array([f.get(bk, 1.0) for bk in pass_bk]))
    oi_on = bool(sigma) and len(pairs) > 0

    # ---- ETF ratio
    lo, hi, nsnap = ratio_range(inp)
    now = float(inp["etf_ratio"]) if inp.get("etf_ratio") else None
    ratio_on = bool(P.etf.any()) and now is not None and lo < hi

    # ---- IV: quoted / borrowed / held
    fits = {(f["root"], f["expiry"][:10]): f for f in inp["fits"]}
    q_idx, qF, qK, qT, qDF, qv0, qcall, qb, qa = [], [], [], [], [], [], [], [], []
    n_etf_q = 0
    b_idx, b_alts = [], []
    # neighbours: priceable contracts on their forward, by (root, expiry, type)
    fam = {}
    for i in pr_idx:
        if P.carry[i]:
            fam.setdefault((R[i]["root"], P.exp_date[i], R[i]["type"]), []).append(i)
    neigh = {}
    for key, lst in fam.items():
        lst = sorted(lst, key=lambda i: P.K0[i])
        for j, i in enumerate(lst):
            lowv = None
            for jj in range(j - 1, -1, -1):          # next strictly lower strike
                if P.K0[lst[jj]] < P.K0[i]:
                    lowv = P.iv[lst[jj]]; break
            hiv = None
            for jj in range(j + 1, len(lst)):
                if P.K0[lst[jj]] > P.K0[i]:
                    hiv = P.iv[lst[jj]]; break
            neigh[i] = (lowv, hiv)
    for i in pr_idx:
        r = R[i]
        if P.carry[i] and r["iv_source"] == "quote":
            fit = fits.get((r["root"], P.exp_date[i]))
            if fit and r["bid"] is not None and r["ask"] is not None and r["ask"] >= r["bid"] and P.ty[i] > 0:
                tq = None
                if r.get("greeks_time"):
                    tq = (_ts(r["expiry"]) - _ts(r["greeks_time"])).total_seconds() / YEAR_S
                if tq is None or tq <= 0:
                    tq = P.ty[i]
                q_idx.append(i); qF.append(fit["forward"]); qK.append(P.K0[i]); qT.append(max(tq, MIN_T))
                qDF.append(fit["df"] ** (tq / P.ty[i])); qv0.append(P.iv[i]); qcall.append(P.call[i])
                qb.append(r["bid"]); qa.append(r["ask"])
            continue
        if P.etf[i] and r.get("etf_quote"):
            b, a, Se, Ke, Te, rr, qq = r["etf_quote"]
            if a >= b > 0 and Se > 0 and Ke > 0 and Te > 0 and 0 < P.iv[i] <= IV_MAX:
                T = max(Te, MIN_T)
                q_idx.append(i); qF.append(Se * math.exp((rr - qq) * T)); qK.append(Ke); qT.append(T)
                qDF.append(math.exp(-rr * T)); qv0.append(P.iv[i]); qcall.append(P.call[i])
                qb.append(b); qa.append(a); n_etf_q += 1
            continue
        if P.carry[i] and r["iv_source"] in ("parity twin", "vendor", "nearest strike"):
            own = P.iv[i]
            lowv, hiv = neigh.get(i, (None, None))
            if r["iv_source"] == "parity twin":
                vv = r["vendor_iv"] if r["vendor_iv"] is not None else r["contract_iv"]
                alts = [own, vv]
            elif r["iv_source"] == "vendor":
                alts = [own, lowv, hiv]
            else:
                if NEAREST_FILL:
                    alts = [x if x is not None else own for x in (lowv, hiv)]
                else:
                    alts = [x for x in (lowv, hiv) if x is not None] or [own]
            alts = sorted({float(x) for x in alts if x is not None and 0 < x <= IV_MAX})
            if len(alts) >= 2:
                b_idx.append(i); b_alts.append(alts)
    q_idx = np.array(q_idx, int); qF, qK, qT, qDF, qv0 = map(np.array, (qF, qK, qT, qDF, qv0))
    qcall = np.array(qcall, bool); qb = np.array(qb, float); qa = np.array(qa, float)
    b_idx = np.array(b_idx, int); b_n = np.array([len(a) for a in b_alts], int)
    drawn = np.zeros(P.n, bool); drawn[q_idx] = True; drawn[b_idx] = True
    held_mask = P.pr & ~drawn
    aex = np.abs(P.expo)
    held_share = float(aex[held_mask].sum() / aex[P.pr].sum())
    held_share_nearest = float(aex[held_mask & P.nearest].sum() / aex[P.pr & P.nearest].sum())
    iv_on = len(q_idx) + len(b_idx) > 0

    # point-IV self check: the quote solve at mid must give the point IV for ETF options (BSM on the ETF)
    # ---- fixed parts
    cov_all = aex[P.pr].sum() >= inp["min_profile_coverage"] * aex.sum()
    cov_near = aex[P.pr & P.nearest].sum() >= inp["min_profile_coverage"] * aex[P.nearest].sum()
    vol0 = np.maximum(P.iv, 1e-4)
    U = np.zeros((P.n, len(P.grid)))
    U[pr_idx] = P.unit_terms(pr_idx, vol0[pr_idx], P.K0[pr_idx], P.grid)
    ulk, lk_idx = np.unique(P.lk, return_inverse=True)
    nidx = np.nonzero(P.nearest)[0]
    nulk, nlk_idx = np.unique(P.lk[nidx], return_inverse=True)
    bw = band_width(S)

    def levels_of(fac, kf, vq, vb):
        """fac: OI factor per contract; kf: ratio factor; vq / vb: drawn IVs (None = unchanged)."""
        oi_eff = P.oi * fac
        if kf != 1.0:
            oi_eff = np.where(P.etf, oi_eff / kf, oi_eff)
        vol = P.iv.copy()
        if vq is not None:
            vol[q_idx] = vq
        if vb is not None:
            vol[b_idx] = vb
        K = np.where(P.etf, P.K0 * kf, P.K0) if kf != 1.0 else P.K0
        changed = P.pr & ((vol != P.iv) | (K != P.K0))
        ch = np.nonzero(changed)[0]
        ex = P.expo * fac
        if kf != 1.0:
            ex = np.where(P.etf, ex / kf, ex)
        prof = oi_eff @ U
        profn = oi_eff[nidx] @ U[nidx]
        if len(ch):
            vch = np.where(vol[ch] == P.iv[ch], np.maximum(P.iv[ch], 1e-4), vol[ch])
            Uc = P.unit_terms(ch, vch, K[ch], np.append(P.grid, S))
            dlt = oi_eff[ch][:, None] * (Uc[:, :-1] - U[ch])
            prof = prof + dlt.sum(axis=0)
            nn = P.nearest[ch]
            if nn.any():
                profn = profn + dlt[nn].sum(axis=0)
            ex[ch] = oi_eff[ch] * Uc[:, -1]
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

    point_check = levels_of(np.ones(P.n), 1.0, None, None)
    ones = np.ones(P.n)
    refusals = [0]

    def one_draw(rng, on, count_refusals):
        fac, kf, vq, vb = ones, 1.0, None, None
        if "oi" in on:
            fac = pair_fac[int(rng.integers(len(pair_fac)))]
        if "ratio" in on:
            kf = float(rng.uniform(lo, hi)) / now
        if "iv" in on:
            if len(q_idx):
                u = rng.uniform(qb, qa)
                vq, bad = newton(qF, qK, qT, qDF, qv0, qcall, u)
                if count_refusals:
                    refusals[0] += int(bad.sum())
            if len(b_idx):
                k = rng.integers(0, b_n)
                vb = np.array([b_alts[j][k[j]] for j in range(len(b_idx))])
        return levels_of(fac, kf, vq, vb)

    groups_on = [g for g, o in zip(GROUPS, (oi_on, iv_on, ratio_on)) if o]
    rng = np.random.Generator(np.random.PCG64(seed))
    comb = [one_draw(rng, groups_on, True) for _ in range(N_DRAWS)]
    per = {}
    for i, g in enumerate(GROUPS):
        if g in groups_on:
            r2 = np.random.Generator(np.random.PCG64([seed, GROUP_SEED_OFFSET + i]))
            per[g] = [one_draw(r2, [g], False) for _ in range(N_GROUP)]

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
            row["no_crossing"] = (N_DRAWS - len(vals)) / N_DRAWS
        levels[name] = row

    groups = {
        "oi": dict(on=oi_on, why=None if oi_on else "no sigma or no pair", pairs=len(pairs),
                   **{"from": pairs[0]["a"].isoformat() if pairs else None,
                      "to": pairs[-1]["b"].isoformat() if pairs else None}, **oic),
        "iv": dict(on=iv_on, why=None if iv_on else "nothing to draw", quoted=int(len(q_idx)),
                   etf_quoted=int(n_etf_q), borrowed=int(len(b_idx)), held=int(held_mask.sum()),
                   held_share=held_share, held_share_nearest=held_share_nearest,
                   refused_share=refusals[0] / (N_DRAWS * len(q_idx)) if len(q_idx) else None),
        "ratio": dict(on=ratio_on, why=None if ratio_on else "no ETF options or lo = hi",
                      lo=lo, hi=hi, now=now, snapshots=nsnap),
    }
    if PAIR_ORDER == "descending" and pairs:
        groups["oi"]["from"], groups["oi"]["to"] = pairs[-1]["a"].isoformat(), pairs[0]["b"].isoformat()
    return {"seed": seed, "draws": N_DRAWS, "draws_per_group": N_GROUP, "numpy": np.__version__,
            "roll_week": mc.roll_week(asof.astimezone(mc.NY).date()),
            "groups": groups, "levels": levels, "_checks": checks}


# ------------------------------------------------------------------ compare
EXACT_GROUP = {"oi": ("on", "pairs", "from", "to", "empty_buckets", "gaps", "no_price", "not_session"),
               "iv": ("on", "quoted", "etf_quoted", "borrowed", "held"),
               "ratio": ("on", "lo", "hi", "now", "snapshots")}
REL9_GROUP = {"iv": ("held_share", "held_share_nearest")}
STRIKE_LEVELS = ("CW", "PW", "C1", "C2", "P1", "P2", "Ab1")


def compare(claim: dict, mine: dict) -> list:
    out = []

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

    for k in ("seed", "draws", "draws_per_group", "numpy", "roll_week"):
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
