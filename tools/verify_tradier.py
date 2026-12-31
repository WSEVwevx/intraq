"""An independent recount of the live Tradier levels from the raw responses (notes/prompts/go.md, D).

    python tools/verify_tradier.py [--market NQ|ES|both] [--base <folder holding tradier_raw/ and snapshots/>]

For each market: the newest snapshot the app saved in the regular session ({M}-TRADIER, made by Tradier, not the
fallback), the raw responses of that pass (the /markets/quotes call within 5 s of the snapshot's as-of, and every chain
call after it and before the next quotes call), and a recount with this file's own code, written from docs/METHODOLOGY.md
alone. Nothing from gexsys's engine, pricing, parity or strike_vol is imported: only marketcal (expiry times, the session)
and the raw-store reader.
A snapshot made on the forward path (it carries "forward": engine forward_math) is recounted by recount_forward, on the rule
of 26 Dec 2026 (sections 4a to 4b): every index and ETF expiry on its own put-call parity forward and the price its quotes
were made at, one volatility per strike from the out-of-the-money option (its quote, between two quotes, or beyond the last
one), the ETF's options in index terms. An expiry over 7 days out that the app held from an earlier pass goes with the price
of the pass that asked for it: each chain is the pass's own call, else the newest earlier one. Of 27 Dec 2026: an expiry of the
next 7 days with an earlier session's quotes takes its sister's volatilities (4b), the 45 days count from the session's opening
bell (6), the move left runs to the nearest expiry whose options still trade (8), and the dealers' trades on a 1% fall, on a 1%
rise and to the close are whole trades from the delta itself (Second-order exposures).
An older snapshot without "forward" is recounted by recount: European BSM, IVs solved from each two-sided mid (refused when
half a cent cannot pin them to 2 vol points), ORATS' mid_iv without a two-sided quote, else the borrowed IV.

Tolerances, fixed before any run: reference price exact (0.01), walls exact, net within 0.5%, zero gamma within 0.05%
of price, one step of the 201-point grid (notes/prompts/verify-all.md, 13 Dec 2026; were 2% and 0.3%, about 79 NQ
points, from go.md section 3.4), the heatmap's rows and strikes within 0.5% of the largest one (26 Dec 2026), each forward
and the price its quotes were made at within 0.01 index points or 0.001 ETF dollars, and the contracts priced from a quote,
between two and beyond the last one counted exactly (26 Dec 2026); the expirations in the basket and those read off their
sister exact, the move left within 0.5%, its strike exact and its straddle within 0.01 points, each dealer trade within 0.5%
of the same trades added up without their signs (their sum can be next to nothing) and the time it runs to exact (27 Dec
2026). Prints one line per check and "ALL MATCH" when every market matches; a market with no saved session pass is a SKIP.
Exit 1 on a mismatch.
"""
from __future__ import annotations

import argparse
import bisect
import email.utils
import ast
import gzip
import hashlib
import json
import math
import os
import statistics
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gexsys import marketcal  # noqa: E402
from gexsys.providers import tradier_raw  # noqa: E402
from tools.verify_basis import interest, paid_on, session_of  # noqa: E402

MARKETS = {"NQ": ("NDX", {"NDX", "NDXP"}, "QQQ"), "ES": ("SPX", {"SPX", "SPXW"}, "SPY")}
Q_DEFAULT = {"SPX": 0.013, "NDX": 0.007, "SPY": 0.013, "QQQ": 0.006}
MAX_DTE, GRID_PCT, GRID_N = 45, 0.05, 201            # configs/free_{nq,es}.json
TOL_NET, TOL_ZG = 0.005, 0.0005
HOLD_STEP, HOLD_MARGIN = {"NDX": 10.0, "SPX": 5.0}, 0.05    # studies/wall_hold/v2.json
TOL_FORWARD, TOL_ETF_FORWARD = 0.01, 0.001            # index points, ETF dollars: a forward and the price its quotes were made at
TOL_STRENGTH = 0.01                                  # the regime vote's strength (0 to 1), on both of its lines
# This file recounts with the app's rules as they are now. A pass saved before the last change to those rules was made
# by older code and is never rewritten, so it is a SKIP, not a mismatch (--any-age recounts it anyway). Last change:
# 24 Dec 2026, the reference price: today's forward also when only V6 refused it, the next expiry's carried back over the
# payment days, and overnight the interest to the next session (replays of 18 and 23 Dec match). Before it:
# 18 Dec 2026, the smile's own IV solved only from a two-sided quote (bid above zero, as this file and the provider's
# "two-sided" rule always had it): a 0.00 / 4.00 far call put 50-90% IVs into the engine's smile and moved the NQ
# 14 Dec 9:30:40 AM ET pass 1.09% off this recount; on the new code all 61 passes of 14 Dec match. The cut-off is
# that day's close plus an hour: only cash-session passes are recounted, and the app restarts on the new code before
# the next session (Mon 21 Dec), so every session pass after the cut-off is the new code's. (21 Dec 2026: the after-close
# NDX price changed, which no cash-session pass uses, so the cut-off stays.) Earlier: 7b81f80, 8 Dec 2026 (a refused quote takes its
# parity twin's IV; 6a9a562: a chain answered after its expiry is left out). Move it with each rule change. (24 Dec 2026: the
# reference price's rules of 23 Dec 10:00 PM UTC, then the night levels' scale; then the morning's QQQ and SPY quotes, ES's price from 6 to 8:15 PM ET
# and on a monthly expiry morning: 18, 22, 23 and 24 Dec's saved passes match this file on the new code.) (27 Dec 2026: one volatility
# per strike, a forward per expiry, an expiry read off its sister before the open, one set of expirations per session.)
RULES_SINCE = datetime(2026, 12, 27, 14, 30, 0, tzinfo=timezone.utc)
# The files whose code makes the Tradier levels. Their code (comments, docstrings and layout left out) is hashed into
# RULES_HASH, and tests/test_verify_tradier.py fails when it changes, so a rule change is never left unseen (verify-all
# 1.4, 13 Dec 2026). On a change: python tools/replay_recount.py (the newest saved session on the new code); if it still
# matches, set RULES_HASH to rules_hash(); if not, fix this file to the new rule and move RULES_SINCE too.
RULE_FILES = ("gexsys/engine.py", "gexsys/pricing.py", "gexsys/parity.py", "gexsys/strike_vol.py", "gexsys/normalize.py",
              "gexsys/levels.py", "gexsys/providers/tradier.py", "gexsys/providers/common.py")
RULES_HASH = "df45f9102fefd16360762c7e88551423c15ec4ec1c45a9a55afb6f9ecddf1235"
YEAR = 365.0 * 86400.0


def rules_hash(root: Path = Path(__file__).resolve().parent.parent) -> str:
    """sha256 of RULE_FILES' code: each file's syntax tree without its docstrings (any bare string statement), so a
    comment, a docstring or the layout can change and the hash does not."""
    def text(n):
        return isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
    h = hashlib.sha256()
    for name in RULE_FILES:
        tree = ast.parse((root / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            for field in ("body", "orelse", "finalbody"):
                body = getattr(node, field, None)
                if isinstance(body, list) and any(text(n) for n in body):
                    setattr(node, field, [n for n in body if not text(n)] or [ast.Pass()])
        h.update(name.encode() + b"\0" + ast.dump(tree).encode() + b"\0")
    return h.hexdigest()

SQ2PI = math.sqrt(2.0 * math.pi)


def rate() -> float:
    return float(os.environ.get("GEX_RISK_FREE_RATE", 0.04))


def div(source: str) -> float:
    return float(os.environ.get(f"GEX_DIV_YIELD_{source}", Q_DEFAULT[source]))


def ncdf(x: float) -> float:
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def bsm(call: bool, s, k, t, r, q, v) -> float:
    sv = v * math.sqrt(t)
    d1 = (math.log(s / k) + (r - q + 0.5 * v * v) * t) / sv
    d2 = d1 - sv
    if call:
        return s * math.exp(-q * t) * ncdf(d1) - k * math.exp(-r * t) * ncdf(d2)
    return k * math.exp(-r * t) * ncdf(-d2) - s * math.exp(-q * t) * ncdf(-d1)


def gamma(s, k, t, r, q, v) -> float:
    sv = v * math.sqrt(t)
    d1 = (math.log(s / k) + (r - q + 0.5 * v * v) * t) / sv
    return math.exp(-q * t) * math.exp(-0.5 * d1 * d1) / (SQ2PI * s * sv)


def solve(call: bool, price, s, k, t, r, q, lo=1e-4, hi=5.0):
    """The BSM vol of a quoted mid, or None: outside [lo, hi], or half a cent moves it more than 2 vol points."""
    if not (bsm(call, s, k, t, r, q, lo) <= price <= bsm(call, s, k, t, r, q, hi)):
        return None
    a, b = math.log(lo), math.log(hi)
    for _ in range(200):
        m = 0.5 * (a + b)
        if bsm(call, s, k, t, r, q, math.exp(m)) < price:
            a = m
        else:
            b = m
        if b - a < 1e-12:
            break
    v = math.exp(0.5 * (a + b))
    vega = s * math.exp(-q * t) * math.exp(-0.5 * ((math.log(s / k) + (r - q + 0.5 * v * v) * t) / (v * math.sqrt(t))) ** 2) / SQ2PI * math.sqrt(t)
    return v if vega > 0 and 0.005 / vega <= 0.02 else None


def borrow(curves: dict, root: str, exp, k: float):
    """The borrowed IV (docs/METHODOLOGY.md "IV order"): curves {(root, expiry) and (None, expiry): [(strike, iv)]
    sorted}; the contract's own root and expiry if it has any IV, else the expiry over every root; the IV at the
    strike, else linear between the nearest below and above, else the end's. None without a curve."""
    pts = curves.get((root, exp)) or curves.get((None, exp))
    if not pts:
        return None
    ks = [p[0] for p in pts]
    j = bisect.bisect_left(ks, k)
    if j < len(ks) and ks[j] == k:
        return pts[j][1]
    if j == 0 or j == len(ks):
        return pts[0 if j == 0 else -1][1]
    (k0, v0), (k1, v1) = pts[j - 1], pts[j]
    return v0 + (v1 - v0) * (k - k0) / (k1 - k0)


def _num(x):
    try:
        return None if x is None else float(x)
    except (TypeError, ValueError):
        return None


def calls_of(folder: Path) -> list:
    """[(when, path, parameters, file, answered 200)] of the day's saved calls."""
    heads = []
    for name in sorted(os.listdir(folder)):
        if name.endswith(".gz"):
            with gzip.open(folder / name) as f:              # the first line only: a day's answers are up to 3 GB
                h = json.loads(f.readline())
            heads.append((datetime.fromisoformat(h["fetched_at"]), h["path"], h.get("params") or {}, name,
                          h.get("status", 200) == 200))
    return heads


def pass_files(folder: Path, asof: datetime, heads: list | None = None):
    """(quotes file, {(symbol, expiration): chain file}) of the pass whose quotes call is within 5 s of asof. Only
    answers with HTTP 200 are data: a call of the pass with none (Tradier's gateway answered 504 on 7 Dec 2026) maps to
    None, and the recount then does what the app does (see failed_legs). heads: calls_of(folder), when it was read before.
    An expiry of the day itself only by the pass's own call: the app asks for it on every pass as long as its list has it, and one started
    after the close has a list without it (30 Dec 2026, 11:12 PM ET: a strike of the ended expiry alone moved a QQQ strike next door)."""
    heads = calls_of(folder) if heads is None else heads
    quotes = [x for x in heads if x[1].endswith("/markets/quotes") and x[4]]
    q0 = min(quotes, key=lambda x: abs((x[0] - asof).total_seconds()), default=None)
    if q0 is None or abs((q0[0] - asof).total_seconds()) > 5:
        return None, {}
    nxt = min((x[0] for x in quotes if x[0] > q0[0]), default=datetime.max.replace(tzinfo=timezone.utc))
    # each chain: the pass's own call, else the newest earlier one (the app refreshes expiries past its near tier
    # less often and prices them from its last batch: gexsys/providers/tradier.py FAR_S)
    chains, earlier = {}, {}
    for t, path, p, name, ok in heads:
        key = (p.get("symbol"), p.get("expiration"))
        if path.endswith("/options/chains") and q0[0] <= t < nxt:
            if ok or key not in chains:
                chains[key] = name if ok else None       # the pass's last good answer (a retry after a failed one)
        elif path.endswith("/options/chains") and t < q0[0] and ok and key[1] > asof.astimezone(marketcal.NY).date().isoformat():
            earlier[key] = name
    return q0[3], {**earlier, **chains}


def failed_legs(chains: dict, index: str, etf: str) -> bool:
    """What the app does when a chain call of the pass got no good answer: an index chain fails the whole pass (no
    levels, so nothing to recount: LookupError), an ETF chain leaves the whole ETF out ("QQQ options not used").
    Returns True when the ETF is left out."""
    failed = sorted(k for k, n in chains.items() if n is None)
    if any(k[0] == index for k in failed):
        raise LookupError(f"the pass's {index} chain call for {failed[0][1]} got no good answer: the app made no "
                          "levels from this pass")
    return any(k[0] == etf for k in failed)


def answered(folder: Path, name: str) -> datetime:
    """When the server answered a saved response: its Date header, else the time this PC saved it."""
    h, _ = tradier_raw.read(folder / name)
    try:
        return email.utils.parsedate_to_datetime(h["date"])
    except (KeyError, TypeError, ValueError):
        return datetime.fromisoformat(h["fetched_at"])


def body(folder: Path, name: str) -> bytes:
    h, b = tradier_raw.read(folder / name)
    return b if b is not None else tradier_raw.read(folder / h["same_as"])[1]


def recount(folder: Path, market: str, asof: datetime) -> dict:
    index, roots, etf = MARKETS[market]
    qf, chains = pass_files(folder, asof)
    if qf is None:
        raise LookupError(f"no saved quotes call within 5 s of {asof.isoformat()}")
    qs = {q["symbol"]: q for q in json.loads(body(folder, qf))["quotes"]["quote"]}
    s, e = float(qs[index]["last"]), float(qs[etf]["last"])
    ratio, r = s / e, rate()
    now, today = asof, asof.astimezone(marketcal.NY).date()
    rows = []                                             # [root, call, strike (index terms), oi, t, expiry, iv, q]
    no_etf = failed_legs(chains, index, etf)
    for (sym, exp_s), name in sorted(chains.items()):
        if name is None or (sym == etf and no_etf) or sym not in (index, etf) \
                or not 0 <= (date.fromisoformat(exp_s) - today).days <= MAX_DTE + 1:     # by time below
            continue
        # a chain answered at or after an expiry the pass still prices is not used (docs/METHODOLOGY.md 4a)
        late = answered(folder, name)
        opts = (json.loads(body(folder, name)).get("options") or {}).get("option") or []
        for o in [opts] if isinstance(opts, dict) else opts:
            root = (o.get("root_symbol") or sym).upper()
            if sym == index and root not in roots:
                continue
            exp = marketcal.option_expiry_time(date.fromisoformat(o["expiration_date"]), root)
            if exp <= now or exp <= late:
                continue
            # the basket by the time left, as gexsys/engine.py select_basket: at most MAX_DTE days from now to the
            # contract's own settlement time (18 Dec 2026, 3:59:30 PM ET: SPXW 1 Feb 2027 is 45 calendar days out but
            # 45 days and 30 s away; counted by date it added a long fit, moved the short rate 4.111% -> 4.159% and the
            # ES reference 0.03 pt, and flipped an expiring at-the-money call between solved and borrowed)
            if (exp - now).total_seconds() > (MAX_DTE + 1e-9) * 86400.0:
                continue
            t = max((exp - now).total_seconds() / YEAR, 60.0 / YEAR)
            call, k = o["option_type"] == "call", float(o["strike"])
            under, q = (s, div(index)) if sym == index else (e, div(etf))
            bid, ask, iv = _num(o.get("bid")), _num(o.get("ask")), None
            if bid and ask and bid > 0 and ask >= bid:
                iv = solve(call, 0.5 * (bid + ask), under, k, t, r, q)
            else:
                ven = _num((o.get("greeks") or {}).get("mid_iv"))
                iv = ven if ven and 0 < ven <= 5.0 else None
            oi = _num(o.get("open_interest")) or 0.0
            kx, oix = (k, oi) if sym == index else (k * ratio, oi / ratio)
            rows.append([root, call, kx, oix * float(o.get("contract_size") or 100), t, exp, iv, q])
    smile: dict = {}
    for root, _c, k, _oi, _t, exp, iv, _q in rows:
        if iv is not None:
            for key in ((root, exp), (None, exp)):
                smile.setdefault(key, {}).setdefault(k, []).append(iv)
    curves = {key: sorted((k, sum(v) / len(v)) for k, v in d.items()) for key, d in smile.items()}
    borrowed = 0
    for row in rows:
        if row[6] is None:
            row[6] = borrow(curves, row[0], row[5], row[2])
            borrowed += row[6] is not None and row[3] > 0
    use = [x for x in rows if x[6] is not None and x[3] > 0]

    def expo(x, p):
        return (1 if x[1] else -1) * x[3] * gamma(p, x[2], x[4], r, x[7], x[6]) * p * p * 0.01

    listed = sorted({x[2] for x in rows if x[0] in roots})
    def strike_of(k):
        j = bisect.bisect_left(listed, k)
        return min((listed[i] for i in (j - 1, j) if 0 <= i < len(listed)), key=lambda z: abs(z - k))
    calls, puts, net = {}, {}, 0.0
    for x in use:
        v = expo(x, s)
        net += v
        d = calls if x[1] else puts
        d[strike_of(x[2])] = d.get(strike_of(x[2]), 0.0) + v
    split = votes([(x[1], x[5].astimezone(marketcal.NY).date() == today, x[0] == etf, abs(expo(x, s))) for x in use])
    sides, cw, pw = by_side(calls, puts, s)
    grid = [s * (1 - GRID_PCT) + i * 2 * GRID_PCT * s / (GRID_N - 1) for i in range(GRID_N)]
    prof = [sum(expo(x, p) for x in use) for p in grid]
    cross = [grid[i] if prof[i] == 0 else grid[i] + (grid[i + 1] - grid[i]) * -prof[i] / (prof[i + 1] - prof[i])
             for i in range(GRID_N - 1) if prof[i] == 0 or prof[i] * prof[i + 1] < 0]
    zg = min(cross, key=lambda z: abs(z - s)) if cross else None
    return {"ref": s, "net": net, "call_wall": cw, "put_wall": pw, "zero_gamma": zg, "borrowed": borrowed,
            "contracts": len(use), "quotes_file": qf, "vote": split, "sides": sides, "strikes": per_strike(calls, puts)}


def votes(parts: list) -> dict:
    """Call and put gamma under the two "leave some out" guesses of studies/regime_vote/v1.json, from
    [(call?, expires today?, ETF?, |gamma|)]."""
    t = lambda call, keep: math.fsum(g for c, d, e, g in parts if c == call and keep(d, e))
    return {name: (t(True, keep), t(False, keep)) for name, keep in
            (("all", lambda d, e: True), ("no_same_day", lambda d, e: not d), ("index_only", lambda d, e: not e))}


def at_the_money(rows: list, ref: float) -> dict:
    """{expiry: implied variance left} at the strike closest to the reference that has a call and a put with an IV (docs/METHODOLOGY.md,
    Daily expected move: the index's own options, an ETF's only without them): the mean IV there, squared, times the time its quotes had left (tools/verify_em.py)."""
    out = {}
    for exp in {x["exp"] for x in rows}:
        at: dict = {}
        for x in rows:
            if x["exp"] == exp and x["iv"] is not None:
                at.setdefault(round(x["k"], 6), []).append(x)
        both = [k for k, v in at.items() if len({x["call"] for x in v}) == 2]
        if both:
            v = at[min(both, key=lambda k: abs(k - ref))]
            left = sorted(x.get("tq", x["t"]) for x in v)
            out[exp] = (sum(x["iv"] for x in v) / len(v)) ** 2 * left[len(left) // 2]
    return out


def regime_of(mine: dict) -> tuple[set, float]:
    """(the labels studies/regime_vote/v1.json allows for this recount, the strength). Two are allowed only between the two
    lines, where the label depends on the reading before, or within TOL_STRENGTH of a line."""
    (c, p), ref, zg = mine["vote"]["all"], mine["ref"], mine["zero_gamma"]
    weak = 1 - min(c, p) / max(c, p)
    if abs(c - p) < 0.05 * (c + p) or (zg is not None and abs(ref - zg) < 0.0015 * ref):
        return {"INDETERMINATE"}, weak
    side = "POSITIVE" if c > p else "NEGATIVE"
    if any((a or b) and ((a > b) != (c > p) or a == b) for a, b in (mine["vote"]["no_same_day"], mine["vote"]["index_only"])):
        return {"INDETERMINATE"}, weak
    return ({side} if weak >= 0.25 + TOL_STRENGTH else {"INDETERMINATE"} if weak < 0.15 - TOL_STRENGTH else {side, "INDETERMINATE"}), weak


def black(call: bool, f, k, t, df, v) -> float:
    sv = v * math.sqrt(t)
    d1 = (math.log(f / k) + 0.5 * sv * sv) / sv
    d2 = d1 - sv
    return df * (f * ncdf(d1) - k * ncdf(d2)) if call else df * (k * ncdf(-d2) - f * ncdf(-d1))


def solve_on(price_of, price, lo=1e-4, hi=5.0):
    """The vol at which price_of(vol) equals price, by bisection on [lo, hi], or None outside it."""
    if not (price_of(lo) <= price <= price_of(hi)):
        return None
    for _ in range(200):
        m = 0.5 * (lo + hi)
        lo, hi = (m, hi) if price_of(m) < price else (lo, m)
        if hi - lo < 1e-10:
            break
    return 0.5 * (lo + hi)


def tick(root: str, mid: float) -> float:
    return 0.01 if root in ("SPY", "QQQ") else 0.05 if mid < 3.0 else 0.10


def v5(root: str, bid, ask) -> bool:
    """A quote fit for the parity fit: two-sided, not crossed, and no wider than max(one tick, 25% of the mid)."""
    if bid is None or ask is None or not (bid > 0 and ask > bid):
        return False
    mid = 0.5 * (bid + ask)
    return ask - bid <= max(tick(root, mid), 0.25 * mid) + 1e-9


def wmedian(xs, ws):
    """The value with half the weight on either side; the middle of the two when the weights split exactly between them."""
    pairs, half, acc = sorted(zip(xs, ws)), 0.5 * sum(ws), 0.0
    for i, (x, w) in enumerate(pairs):
        acc += w
        if math.isclose(acc, half, rel_tol=1e-12) and i + 1 < len(pairs):
            return (x + pairs[i + 1][0]) / 2
        if acc >= half:
            return x


def one_fit(two: dict, start: float, df: float | None) -> dict | None:
    """The forward one expiry's own quotes give. two: {strike: (call mid, put mid, call spread, put spread)}, both
    passing V5. df: the discount, or None to read it off the weighted line through C - P over K. The strikes are those
    within 2% of F, so the fit is done again from its own answer until they stay the same: 3 fits at most, the first
    from start, the quoted price. None under 5 strikes or for a line whose DF is outside 0.80 to 1.02."""
    used, out = None, None
    for _ in range(3):
        ks = [k for k in sorted(two) if abs(k - start) <= 0.02 * start]
        if ks == used:
            break
        if len(ks) < 5:
            return None
        used = ks
        y = [two[k][0] - two[k][1] for k in ks]
        w = [1.0 / (two[k][2] ** 2 + two[k][3] ** 2) for k in ks]
        d = df
        if d is None:
            sw = sum(w)
            mk, my = sum(a * b for a, b in zip(w, ks)) / sw, sum(a * b for a, b in zip(w, y)) / sw
            d = -sum(a * (k - mk) * (v - my) for a, k, v in zip(w, ks, y)) / sum(a * (k - mk) ** 2 for a, k in zip(w, ks))
            if not 0.80 <= d <= 1.02:
                return None
            start = mk + my / d                            # C - P = DF (F - K) at the weighted means
        else:
            start = wmedian([k + v / d for k, v in zip(ks, y)], w)
        rms = math.sqrt(sum((v - d * (start - k)) ** 2 for k, v in zip(ks, y)) / len(ks))
        out = {"f": start, "df": d, "rms": rms, "n": len(ks),
               "v6": rms <= 0.5 * statistics.median(two[k][2] + two[k][3] for k in ks) + 1e-12}
    return out


def forward_fits(legs: dict, tof: dict, start: float, r0: float, lines: bool = True) -> tuple[dict, float, bool]:
    """({expiry: {f, df, ...}} of the usable forwards, the short expiries' rate, whether one was fitted with it).
    legs: {expiry: one_fit's two}, tof: {expiry: years left now}. 30 days or more (lines: the index's options only): the
    weighted line, kept when it passes V6 and its rate is within 1.5 points of r0 (V7). The rate of all the others is the
    median rate of the kept lines, r0 without one. A forward is usable when V6 passes or its own error, RMS / sqrt(strikes),
    is at most 0.01% of it."""
    fits = {}
    for key, two in legs.items():
        if lines and tof[key] * 365 >= 30:
            x = one_fit(two, start, None)
            if x and x["v6"] and abs(-math.log(x["df"]) / tof[key] - r0) <= 0.015:
                fits[key] = x
    rr = statistics.median(-math.log(x["df"]) / tof[k] for k, x in fits.items()) if fits else r0
    short = False
    for key, two in legs.items():
        if key not in fits:
            x = one_fit(two, start, math.exp(-rr * tof[key]))
            if x and (x["v6"] or x["rms"] / math.sqrt(x["n"]) <= 1e-4 * x["f"]):
                fits[key], short = x, True
    return fits, rr, short


def carry(d: date, e: date, t: float, r: float, q: float) -> float:
    """What a price of session d grows to by the expiry of date e, t years away: the interest between the days the two trades
    are paid for, less the dividends (docs/METHODOLOGY.md 4a)."""
    return math.exp(r * max(0, (paid_on(e) - paid_on(d)).days) / 365 - q * t)


def option_rows(folder: Path, chains: dict, sym: str, roots: set, asof: datetime) -> tuple[list, set]:
    """(the basket's contracts of one symbol in a pass's chains, as dicts; every strike those chains list, also of an expiry
    out of the basket: today's stays in the answers after its close)."""
    rows, strikes = [], set()
    # the basket: what settles by the opening bell of the date 45 days after the session's, from 5:00 PM ET the next trading day's:
    # one set of expirations per session (docs/METHODOLOGY.md 6; until 27 Dec 2026 45 x 24 h from the pass)
    end = marketcal.rth_open_dt(session_of(asof) + timedelta(days=MAX_DTE))
    for (s, _), name in sorted(chains.items()):
        if name is None or s != sym:
            continue
        # a chain answered at or after an expiry the pass still prices is not used (docs/METHODOLOGY.md 6)
        late = answered(folder, name)
        opts = (json.loads(body(folder, name)).get("options") or {}).get("option") or []
        for o in [opts] if isinstance(opts, dict) else opts:
            root = (o.get("root_symbol") or sym).upper()
            if root not in roots:
                continue
            ed = date.fromisoformat(o["expiration_date"])
            exp = marketcal.option_expiry_time(ed, root)
            if asof < exp <= late:
                continue
            strikes.add(float(o["strike"]))
            if exp <= asof or exp > end:
                continue
            g = o.get("greeks") or {}
            ven = next((v for v in (_num(g.get("mid_iv")), _num(g.get("smv_vol"))) if v and 0 < v <= 5.0), None)
            rows.append({"sym": sym, "root": root, "call": o["option_type"] == "call", "k0": float(o["strike"]),
                         "ed": ed, "exp": exp, "t": max((exp - asof).total_seconds(), 60.0) / YEAR, "file": name,
                         "bid": _num(o.get("bid")), "ask": _num(o.get("ask")), "ven": ven,
                         "oi": _num(o.get("open_interest")) or 0.0, "m": float(o.get("contract_size") or 100),
                         "bid_ms": _num(o.get("bid_date"))})
    return rows, strikes


def by_expiry(rows: list) -> dict:
    out: dict = {}
    for x in rows:
        out.setdefault((x["root"], x["exp"]), []).append(x)
    return out


def legs_of(groups: dict) -> dict:
    """{expiry: {strike: (call mid, put mid, call spread, put spread)}} of the strikes whose two quotes pass V5."""
    out = {}
    for key, rows in groups.items():
        side = {(x["k0"], x["call"]): (0.5 * (x["bid"] + x["ask"]), x["ask"] - x["bid"])
                for x in rows if v5(x["root"], x["bid"], x["ask"])}
        out[key] = {k: (side[k, True][0], side[k, False][0], side[k, True][1], side[k, False][1])
                    for k, call in side if call and (k, False) in side}
    return out


def asked_price(folder: Path, heads: list, name: str, this: str, sym: str, roots: set, seen: dict) -> float | None:
    """The underlying's price when a later expiry held from an earlier pass was asked for: the forward of the options expiring
    that day in the pass that asked (the newest /markets/quotes call before the chain's answer), on the set rate. None when
    this pass (its quotes file) asked for it itself, when that was outside the session, or when that pass had no usable one."""
    t = next(x[0] for x in heads if x[3] == name)
    asked, _, _, qf, _ = max((x for x in heads if x[1].endswith("/markets/quotes") and x[4] and x[0] <= t),
                             key=lambda x: x[0], default=(None, "", {}, this, True))
    if qf == this or marketcal.session_state(asked) != "RTH":
        return None
    if (sym, asked) not in seen:
        seen[sym, asked] = None
        _, chains = pass_files(folder, asked, heads)
        day = asked.astimezone(marketcal.NY).date()
        groups = by_expiry(option_rows(folder, {k: v for k, v in chains.items() if k == (sym, day.isoformat())}, sym, roots, asked)[0])
        last = next(float(q["last"]) for q in json.loads(body(folder, qf))["quotes"]["quote"] if q["symbol"] == sym)
        tof = {k: v[0]["t"] for k, v in groups.items()}
        fits, *_ = forward_fits(legs_of(groups), tof, last, rate(), False)
        if fits:
            seen[sym, asked] = fits[min(fits, key=lambda k: k[1])]["f"]
    return seen[sym, asked]


def strike_vols(rows: list, f: float, df: float) -> dict:
    """{strike: (vol, "quote" | "between" | "beyond")} of one root and expiry on its forward f and discount df: one volatility
    per strike, that of its out-of-the-money option's quote (docs/METHODOLOGY.md 4b). Empty when no quote says enough.
    rows carry "tq", the years their quote had left when it was made, and "t", the years left now."""
    own = {(x["k0"], x["call"]): x for x in rows}
    ks, said, cap = sorted({x["k0"] for x in rows}), {}, {}
    for k in ks:
        x = own.get((k, k >= f))
        if x is None:
            continue
        t, bid, ask = x["tq"], x["bid"], x["ask"]
        d = df ** (t / x["t"])
        worth = lambda v: black(k >= f, f, k, t, d, v)
        if bid and ask and ask > bid > 0:
            v = solve_on(worth, 0.5 * (bid + ask))
            if v is not None:
                d1 = math.log(f / k) / (v * math.sqrt(t)) + 0.5 * v * math.sqrt(t)
                if 0.5 * (ask - bid) <= 0.05 * d * f * math.exp(-0.5 * d1 * d1) / SQ2PI * math.sqrt(t):
                    said[k] = v
                    continue
        if ask and ask > 0:
            cap[k] = solve_on(worth, ask)
    return drawn(ks, said, cap)


def drawn(ks, said: dict, cap: dict) -> dict:
    """{strike: (vol, kind)} for the strikes ks from the ones a quote says (said): the straight line between two of them; past
    the last its volatility plus the slope of the line through the 6 last, at most cap (the ask's), at least half the last one's."""
    if not said:
        return {}
    out, at = {}, sorted(said)
    for k in ks:
        if k in said:
            out[k] = (said[k], "quote")
            continue
        j = bisect.bisect_left(at, k)
        if 0 < j < len(at):
            a, b = at[j - 1], at[j]
            out[k] = (said[a] + (said[b] - said[a]) * (k - a) / (b - a), "between")
            continue
        end, last = (at[0], at[:6]) if j == 0 else (at[-1], at[-6:])
        mk, mv = sum(last) / len(last), sum(said[a] for a in last) / len(last)
        var = sum((a - mk) ** 2 for a in last)
        slope = sum((a - mk) * (said[a] - mv) for a in last) / var if var else 0.0
        v = said[end] + slope * (k - end)
        if cap.get(k) is not None:
            v = min(v, cap[k])
        out[k] = (min(max(v, 0.5 * said[end]), 5.0), "beyond")
    return out


def recount_forward(folder: Path, market: str, asof: datetime, app: dict | None = None, heads: list | None = None) -> dict:
    """The forward path (docs/METHODOLOGY.md 4a to 4b, the rules of 26 and 27 Dec 2026). Every index and ETF expiry is priced with
    Black-76 on its own forward F, from its own calls and puts; c = F / the price those quotes were made at is what the
    forward is per point of the index, whatever the price. One volatility per strike and expiry, from its out-of-the-money
    option. The reference: today's forward, else the nearest one carried back; while these options do not trade, the
    index's close, or where the futures are: the saved pass's (`app`) futures price / basis, both Yahoo's and in no Tradier file.
    heads: calls_of(folder), when it was read before. "use" is every contract counted, for tools/verify_greeks.py; "rows" also
    those without open interest, for the smiles of tools/verify_zero_causes.py."""
    index, roots, etf = MARKETS[market]
    heads = calls_of(folder) if heads is None else heads
    qf, chains = pass_files(folder, asof, heads)
    if qf is None:
        raise LookupError(f"no saved quotes call within 5 s of {asof.isoformat()}")
    qs = {q["symbol"]: q for q in json.loads(body(folder, qf))["quotes"]["quote"]}
    night = (app or {}).get("forward") or {}
    s, e = _num(qs[index]["last"]) or _num(night.get("quoted_price")), float(qs[etf]["last"])    # an empty index quote (27 Dec 2026, 8:23 PM ET on)
    if not s:
        raise LookupError(f"no {index} price in the saved answer of {asof.isoformat()}, none saved with the pass")
    ny, state, shut = asof.astimezone(marketcal.NY), marketcal.session_state(asof), marketcal.last_close(asof)
    in_session, today, r0, qi = state == "RTH", ny.date(), rate(), div(index)
    # SPX options trade at night from 8:15 PM ET on, not from the futures' 6:00; NDX options not at all
    live = in_session or (index == "SPX" and state == "ETH" and not (18, 0) <= (ny.hour, ny.minute) < (20, 15))
    if night.get("options_live", live) != live:
        raise ValueError(f"the app took {index} options for {'live' if night['options_live'] else 'closed'} at {ny:%H:%M} ET, they are not")
    if not in_session:                        # Tradier's own close once it is posted, else its last for SPX, which stops with the close;
        s = float(qs[index].get("close") or (None if live else night.get("quoted_price")) or s)      # NDX's keeps moving: Yahoo's, as saved
    no_etf = failed_legs(chains, index, etf)
    rows, listed = option_rows(folder, chains, index, roots, asof)
    if not no_etf:
        rows += option_rows(folder, chains, etf, {etf}, asof)[0]
    was, now_day = shut.astimezone(marketcal.NY).date(), session_of(asof)       # the last session, and the one this pass belongs to

    # the ETF's options are quoted anew from 7:30 AM ET: once 5 strikes of the nearest expiry are, the older ones count as not quoted
    dawn, anew = datetime.combine(today, time(7, 30), marketcal.NY), False
    if marketcal.is_trading_day(today) and dawn <= ny < datetime.combine(today, time(9, 30), marketcal.NY):
        first = min((x["exp"] for x in rows if x["sym"] == etf), default=None)
        fresh = lambda x: bool(x["bid_ms"]) and x["bid_ms"] / 1000 >= dawn.timestamp()
        both: dict = {}
        for x in rows:
            if x["sym"] == etf and x["exp"] == first and fresh(x) and v5(x["root"], x["bid"], x["ask"]):
                both.setdefault(x["k0"], set()).add(x["call"])
        anew = sum(len(v) == 2 for v in both.values()) >= 5
    for x in rows:
        x["tq"] = x["t"]
        if anew and x["sym"] == etf:
            if not fresh(x):
                x["bid"] = x["ask"] = None
        elif not in_session:
            # the quote's time: its bid's, from the last close on, not after now, the option's last trade, or (a root that does not
            # trade at night) 15 minutes after the close
            end = min(asof.timestamp(), marketcal.option_trades_until(x["ed"], x["root"]).timestamp())
            if x["root"] not in ("SPX", "SPXW"):
                end = min(end, shut.timestamp() + 900)
            made = min(max(x["bid_ms"] / 1000 if x["bid_ms"] else 0.0, shut.timestamp()), end)
            left = x["exp"].timestamp() - made
            x["tq"] = max(left, 60.0) / YEAR if left > 0 else x["t"]

    seen, fitted, usable, rr = {}, {}, {}, {}
    price = {}
    for sym in (index, etf):
        groups = by_expiry([x for x in rows if x["sym"] == sym])
        tof = {k: v[0]["t"] for k, v in groups.items()}
        fits, rr[sym], short = forward_fits(legs_of(groups), tof, s if sym == index else e, r0, sym == index)
        usable[sym] = len(fits)
        trading = lambda k: marketcal.option_trades_until(k[1].astimezone(marketcal.NY).date(), k[0]) > asof
        near = min((k for k in fits if trading(k)), key=lambda k: k[1], default=None)
        day_of = lambda k: k[1].astimezone(marketcal.NY).date()
        left_at = lambda k, t: (k[1] - t).total_seconds() / YEAR                    # without the Greeks' floor of a minute
        if sym == index:
            quoted_on = now_day if live else was
            back = lambda k: left_at(k, asof if live else shut)
            if near is None:
                at = s
            elif live and day_of(near) == today:
                at = fits[near]["f"]
            else:
                at = fits[near]["f"] / carry(quoted_on, day_of(near), back(near), -math.log(fits[near]["df"]) / tof[near], qi)
        else:
            quoted_on = today if in_session or anew else was
            back = lambda k: left_at(k, asof)
            at = e
            if near is not None and not marketcal.ex_dividend_between(etf, quoted_on, day_of(near)):
                at = fits[near]["f"] / carry(quoted_on, day_of(near), 0.0, r0, 0.0)
        price[sym] = (at, quoted_on)
        for k, group in groups.items():
            held = asked_price(folder, heads, group[0]["file"], qf, sym, roots if sym == index else {etf}, seen)
            made_at = held if held is not None else at           # held from a pass in the session: its price, after the close too
            r, q = (rr[sym] if short else r0), div(sym)
            grown = carry(quoted_on, day_of(k), back(k), r, q)
            if k in fits:
                f, df = fits[k]["f"], fits[k]["df"]
                if sym == index and live and not trading(k):          # its last quotes are older than any price at hand
                    made_at = f / carry(quoted_on, day_of(k), back(k), -math.log(df) / tof[k], q)
            else:
                f, df = made_at * grown, math.exp(-r * tof[k])
            fitted[k] = {"f": f, "df": df, "made_at": made_at, "sym": sym, "usable": k in fits, "c": f / made_at}
            vols = strike_vols(group, f, df)
            fitted[k]["said"] = {z: v for z, (v, kind) in vols.items() if kind == "quote"}
            for x in group:
                x["fit"], (x["iv"], x["kind"]) = fitted[k], vols.get(x["k0"], (None, None))
                if not vols and x["ven"]:
                    x["iv"], x["kind"] = x["ven"], "vendor"

    # the reference, and the index's session it belongs to
    ref, ref_day = (price[index][0], now_day) if live else (s, was)
    money = ref                               # where these quotes are at the money: the close's price while they do not trade
    if not live and night.get("moved_futures"):
        ref, ref_day = night["moved_futures"] / night["moved_basis"], now_day
    # a price of a later session than the quotes holds less interest to the same expiry (4a-2)
    for k, x in fitted.items():
        on = price[x["sym"]][1]
        x["c"] *= interest(index, on, ref_day) if ref_day > on else 1.0
    # outside the cash session the ETF's price is its close's, and so is the index price it is compared with
    ratio = (ref if in_session else s) / e
    for x in rows:
        x["k"], x["oi"] = (x["k0"], x["oi"]) if x["sym"] == index else (x["k0"] * ratio, x["oi"] / ratio)

    # no quote and no vendor's volatility: the borrowed IV (4b), from every contract's own, by (root, exact expiry), else over every root
    smile: dict = {}
    for x in rows:
        if x["iv"] is not None:
            for key in ((x["root"], x["exp"]), (None, x["exp"])):
                smile.setdefault(key, {}).setdefault(x["k"], []).append(x["iv"])
    curves = {key: sorted((k, sum(v) / len(v)) for k, v in d.items()) for key, d in smile.items()}
    for x in rows:
        if x["iv"] is None:
            x["iv"], x["kind"] = borrow(curves, x["root"], x["exp"], x["k"]), "nearest strike"
        x["own_iv"] = x["iv"]

    # read off its sister (4b): an expiry of the next 7 x 24 hours whose own quotes are an earlier session's takes the volatilities
    # of the other product's expiry that ends at the same moment and is quoted in this one, at the same share of the forward
    lent = {}
    for k, x in fitted.items():
        by = next((j for j, y in fitted.items() if j[1] == k[1] and y["sym"] != x["sym"]), None)
        if by and k[1] - asof <= timedelta(days=7) and price[x["sym"]][1] < now_day == price[fitted[by]["sym"]][1] and len(fitted[by]["said"]) >= 6:
            lent[k] = (by[0], len(fitted[by]["said"]))
            scale = fitted[by]["f"] / (x["c"] * ref)                 # from this expiry's strikes, in index terms, to the sister's own
            for o in rows:
                if (o["root"], o["exp"]) == k:
                    z = o["k"] * scale
                    v, kind = drawn([z], fitted[by]["said"], {})[z]
                    o["iv"], o["kind"] = v, "beyond" if kind == "beyond" else "between"

    use = [x for x in rows if x["iv"] is not None and x["oi"] > 0]
    kinds = {k: sum(x["kind"] == k for x in use) for k in ("quote", "between", "beyond", "vendor", "nearest strike")}

    def expo(x, p):
        c, sv = x["fit"]["c"], x["iv"] * math.sqrt(x["t"])
        f = c * p
        d1 = (math.log(f / x["k"]) + 0.5 * sv * sv) / sv
        g = x["fit"]["df"] * math.exp(-0.5 * d1 * d1) / (SQ2PI * f * sv) * c * c
        return (1 if x["call"] else -1) * x["oi"] * g * x["m"] * p * p * 0.01

    listed = sorted(listed)
    gaps = sorted(b - a for a, b in zip(listed, listed[1:]) if b > a)
    tol = 0.75 * (gaps[len(gaps) // 2] if gaps else 1.0)

    def strike_of(k):
        j = bisect.bisect_left(listed, k)
        n = min((listed[i] for i in (j - 1, j) if 0 <= i < len(listed)), key=lambda z: abs(z - k))
        return n if abs(n - k) <= tol else round(k, 2)
    calls, puts, net = {}, {}, 0.0
    for x in use:
        v, x["slot"] = expo(x, ref), strike_of(x["k"])
        net += v
        d = calls if x["call"] else puts
        d[x["slot"]] = d.get(x["slot"], 0.0) + v
    split = votes([(x["call"], x["exp"].astimezone(marketcal.NY).date() == asof.astimezone(marketcal.NY).date(), x["sym"] != index,
                    abs(expo(x, ref))) for x in use])
    sides, cw, pw = by_side(calls, puts, ref)
    grid = [ref * (1 - GRID_PCT) + i * 2 * GRID_PCT * ref / (GRID_N - 1) for i in range(GRID_N)]
    prof = [sum(expo(x, p) for x in use) for p in grid]
    cross = [grid[i] if prof[i] == 0 else grid[i] + (grid[i + 1] - grid[i]) * -prof[i] / (prof[i + 1] - prof[i])
             for i in range(GRID_N - 1) if prof[i] == 0 or prof[i] * prof[i + 1] < 0]
    zg = min(cross, key=lambda z: abs(z - ref)) if cross else None
    return {"ref": ref, "net": net, "call_wall": cw, "put_wall": pw, "zero_gamma": zg, "borrowed": kinds["nearest strike"],
            "use": use, "rows": rows, "contracts": len(use), "quotes_file": qf, "fits": usable[index], "etf_fits": usable[etf], "kinds": kinds,
            "forwards": {(k[0], k[1].isoformat()): x for k, x in fitted.items()},
            "basket": [e.astimezone(marketcal.NY).date().isoformat() for e in sorted({x["exp"] for x in rows})], "move": move_left(use, ref, asof),
            "trades": hedge_trades(use, ref, asof),
            "lent": [{"root": k[0], "expiry": k[1].isoformat(), "by": by, "quoted": n} for k, (by, n) in lent.items()],
            "vote": split, "sides": sides, "index": s, "strikes": per_strike(calls, puts),
            "atm": at_the_money([{**x, "iv": x["own_iv"]} for x in use if x["sym"] == index] or use, money)}


def move_left(use: list, ref: float, asof: datetime) -> dict | None:
    """The expected move row (docs/METHODOLOGY.md 8): ref x IV x sqrt(T) to the nearest expiry whose options still trade, at the
    strike closest to the reference that has a call and a put with open interest and an IV, over every root, the ETF's strikes in
    index terms; the IV is the mean of all of them there. The straddle: the two mids, None at an ETF's strike or without two quotes."""
    first = min((x["exp"] for x in use if marketcal.option_trades_until(x["ed"], x["root"]) > asof), default=None)
    at: dict = {}
    for x in use:
        if x["exp"] == first and marketcal.option_trades_until(x["ed"], x["root"]) > asof:
            at.setdefault(round(x["k"], 2), []).append(x)
    both = [k for k, v in at.items() if len({x["call"] for x in v}) == 2]
    if not both:
        return None
    k = min(both, key=lambda z: abs(z - ref))
    own = all(x["sym"] in ("NDX", "SPX") for x in at[k])
    mids = {x["call"]: 0.5 * (x["bid"] + x["ask"]) for x in at[k] if own and x["bid"] is not None and x["ask"]}
    v = statistics.fmean(x["iv"] for x in at[k])
    return {"expiration": first.astimezone(marketcal.NY).date().isoformat(), "strike": k,
            "points": ref * v * math.sqrt((first - asof).total_seconds() / YEAR), "straddle": sum(mids.values()) if len(mids) == 2 else None}


def hedge_trades(use: list, ref: float, asof: datetime) -> dict:
    """What modeled dealers trade on a 1% fall, on a 1% rise and until the next cash close (docs/METHODOLOGY.md, Second-order
    exposures): -(D(p, h) - D(ref, 0)) x ref, D(p, h) the sum of sign x size x DF x c x N(d1) at the price p with h less time
    left, at least a minute. In a session's last 15 minutes none until its close. Beside each, the same trades without their signs."""
    days = (asof.astimezone(marketcal.NY).date() + timedelta(days=i) for i in range(12))
    end = next(marketcal.rth_close_dt(d) for d in days if marketcal.is_trading_day(d) and marketcal.rth_close_dt(d) > asof)
    h = (end - asof).total_seconds()

    def delta(x, p, gone):
        c, sv = x["fit"]["c"], x["iv"] * math.sqrt(max(x["t"] - gone / YEAR, 60.0 / YEAR))
        return x["fit"]["df"] * c * 0.5 * math.erfc(-(math.log(c * p / x["k"]) / sv + 0.5 * sv) / math.sqrt(2.0))
    out = {"charm_until": end.astimezone(timezone.utc)}
    for name, p, gone in (("fall_1pct_usd", 0.99 * ref, 0.0), ("rise_1pct_usd", 1.01 * ref, 0.0), ("charm_to_close_usd", ref, h)):
        each = [-(1 if x["call"] else -1) * x["oi"] * x["m"] * (delta(x, p, gone) - delta(x, ref, 0.0)) * ref for x in use]
        out[name] = (math.fsum(each), math.fsum(map(abs, each))) if gone == 0.0 or h > 900 else None
    return out


def latest_session_snapshot(folder: Path, night: bool = False):
    """The newest Tradier-made snapshot taken in the regular session (night: at any hour), or None."""
    for day in sorted((d for d in os.listdir(folder) if d.isdigit()), reverse=True):
        for name in sorted((f for f in os.listdir(folder / day) if f.endswith(".json") and not f.endswith(".chain.json")),
                           reverse=True):
            s = json.loads((folder / day / name).read_text(encoding="utf-8"))
            t = datetime.fromisoformat(s["asof"])
            # a cloud capture's raw responses are in the private repo, not this PC's tradier_raw (gexpro/cloud_capture.py)
            if s.get("provider") == "TRADIER" and s.get("status") != "UNAVAILABLE" and (night or marketcal.session_state(t) == "RTH") \
                    and s.get("capture") != "cloud":
                return s
    return None


def saved_before(folder: Path, app: dict) -> dict | None:
    """The newest usable pass the app had saved before this one (the one the walls and the regime are held from)."""
    t = datetime.fromisoformat(app["asof"])
    for day in sorted((d for d in os.listdir(folder) if d.isdigit()), reverse=True):
        for name in sorted((f for f in os.listdir(folder / day) if f.endswith(".json") and not f.endswith(".chain.json")), reverse=True):
            s = json.loads((folder / day / name).read_text(encoding="utf-8"))
            if s.get("status") != "UNAVAILABLE" and datetime.fromisoformat(s["asof"]) < t:
                return s
    return None


def _p(x):
    return x.get("price") if isinstance(x, dict) else x


def per_strike(calls: dict, puts: dict) -> dict:
    return {k: calls.get(k, 0.0) + puts.get(k, 0.0) for k in {*calls, *puts}}


def heat_ok(heat: dict, strikes: dict) -> tuple:
    """The heatmap's rows (each the sum of the strikes nearest its centre) and its single strikes against the recount's own
    strikes, in $M; a strike the app left out must hold under 2% of the largest one, give or take the tolerance. A strike halfway
    between two rows: in the upper one where the profile says half "up", in the even one where it says nothing (until 29 Dec 2026)."""
    w, base, half = heat["w"], heat["base"], heat.get("half")
    if half not in (None, "up"):
        return False, f"rows made by a rule this recount does not know: {half}"
    rows = [0.0] * len(heat["v"])
    inside = {}
    for k, v in strikes.items():
        i = int((k - base + w / 2) // w) if half else round(k / w) - round(base / w)
        if 0 <= i < len(rows):
            rows[i] += v / 1e6
            inside[k] = v / 1e6
    miss = max(abs(a - b) for a, b in zip(heat["v"], rows)) / max(map(abs, rows))
    if not heat.get("k"):
        return miss <= TOL_NET, f"{len(rows)} rows, furthest off {miss:.2%} of the largest"
    top, app = max(map(abs, inside.values())), dict(zip(heat["k"], heat["g"]))
    near = lambda k: min(inside, key=lambda x: abs(x - k))
    each = max(abs(g - inside[near(k)]) if abs(near(k) - k) < 0.011 else top for k, g in app.items()) / top
    left = max((abs(v) for k, v in inside.items() if round(k, 2) not in app), default=0.0) / top
    return miss <= TOL_NET and each <= TOL_NET and left <= 0.02 + TOL_NET, \
        f"{len(rows)} rows, furthest off {miss:.2%} of the largest; {len(app)} strikes, {each:.2%}; largest left out {left:.2%}"


def forwards_ok(app: dict, mine: dict) -> tuple:
    """Every index and ETF expiry's forward, the price its quotes were made at, and whether its own quotes gave that forward,
    against the recount's. An index expiry without one may be named without a forward, or not at all: it is priced on the
    nearest one's price all the same, which the net and every strike show."""
    seen, worst, off = set(), {"index": 0.0, "ETF": 0.0}, []
    for part, name, tol in (("fits", "index", TOL_FORWARD), ("etf_fits", "ETF", TOL_ETF_FORWARD)):
        for x in app.get(part) or []:
            key = (x["root"], x["expiry"])
            y = mine.get(key)
            seen.add(key)
            d = max(abs(a - b) for a, b in ((x["forward"], y["f"]), (x["made_at"], y["made_at"])) if a is not None) if y else math.inf
            worst[name] = max(worst[name], d)
            if d > tol or bool(x["ok"]) != y["usable"]:
                off.append(f"{x['root']} {x['expiry'][:10]}: app {x['forward']} at {x['made_at']} "
                           f"({'own' if x['ok'] else 'no own'} quotes), recount "
                           + (f"{y['f']:.4f} at {y['made_at']:.4f} ({'own' if y['usable'] else 'no own'})" if y else "none"))
    off += [f"{r} {e[:10]}: not named by the app" for (r, e), y in mine.items() if y["usable"] and (r, e) not in seen]
    return not off, f"{len(seen)} expiries, " + ", ".join(f"{k} {v:.4f} at most" for k, v in worst.items()) \
        + (f"; {len(off)} off: " + "; ".join(off[:3]) if off else "")


def by_side(calls: dict, puts: dict, s: float) -> tuple:
    """Each level's candidate strikes with their gamma (sign ignored), and the largest call and put strike."""
    both = {k: abs(calls.get(k, 0.0)) + abs(puts.get(k, 0.0)) for k in {*calls, *puts}}
    sides = {"call_wall": {k: abs(v) for k, v in calls.items() if k >= s}, "put_wall": {k: abs(v) for k, v in puts.items() if k <= s},
             "abs_gamma": both}
    top = lambda d: max(d, key=d.get, default=None)
    return sides, top(sides["call_wall"]), top(sides["put_wall"])


def held_ok(app: dict, before: dict | None, key: str, mine: dict) -> bool:
    """studies/wall_hold/v2.json, recounted: is the level shown the one the rule allows, given the pass saved before it?
    A strength within TOL_NET of the margin may go either way, as net gamma may."""
    d, a, top = mine["sides"][key], _p(app[key]), app[key]["top"]
    gather = lambda k: math.fsum(v for j, v in d.items() if abs(j - k) < HOLD_STEP[app["underlying"]] + 0.01)
    was = _p((before or {}).get(key))
    if was is not None:
        minutes = (datetime.fromisoformat(app["asof"]) - datetime.fromisoformat(before["asof"])).total_seconds() / 60
        gone = key != "abs_gamma" and (was < mine["ref"]) == (key == "call_wall") and was != mine["ref"]
        if minutes > 120 or gone or gather(was) == 0:
            was = None
    if was is None or abs(top - was) < HOLD_STEP[app["underlying"]] + 0.01:
        if was in (None, top):
            return a == top and "beside" not in app[key]
        beside = before[key].get("beside") or {}               # one step away: the largest since when?
        since = beside["since"] if beside.get("price") == top else app["asof"]
        settled = (datetime.fromisoformat(app["asof"]) - datetime.fromisoformat(since)).total_seconds() >= 15 * 60
        return a == (top if settled else was) and app[key].get("beside") == (None if settled else {"price": top, "since": since})
    lead = gather(top) / gather(was) - 1
    return a == (top if lead > HOLD_MARGIN else was) or (abs(lead - HOLD_MARGIN) <= 2 * TOL_NET and a in (top, was))


def compare(app: dict, mine: dict, before: dict | None = None) -> list:
    """[(name, ok, text)] for the fixed tolerances. before: the pass the app saved just before this one."""
    out = [("reference", abs(app["ref_price"] - mine["ref"]) <= 0.01, f"app {app['ref_price']:.2f} recount {mine['ref']:.2f}")]
    for k in ("call_wall", "put_wall"):
        a, b = _p(app.get(k)), mine[k]
        if app.get("wall_hold") and a is not None:              # from 24 Dec 2026: the largest strike, and the hold
            top = app[k]["top"]
            out.append((k, b is not None and abs(top - b) < 1e-6 and held_ok(app, before, k, mine),
                        f"app {a} (largest {top}) recount largest {b}, was {_p((before or {}).get(k))}"))
            continue
        out.append((k, a is not None and b is not None and abs(a - b) < 1e-6, f"app {a} recount {b}"))
    if app.get("wall_hold") and app.get("abs_gamma"):
        d, top = mine["sides"]["abs_gamma"], app["abs_gamma"]["top"]
        b = max(d, key=d.get)
        # two strikes a hair apart in total gamma may swap within the tolerance on net
        out.append(("abs_gamma", d.get(top, 0) >= (1 - TOL_NET) * d[b] and held_ok(app, before, "abs_gamma", mine),
                    f"app {_p(app['abs_gamma'])} (largest {top}) recount largest {b}, was {_p((before or {}).get('abs_gamma'))}"))
    a, b = app["net"], mine["net"]
    out.append(("net", abs(a - b) <= TOL_NET * abs(b), f"app {a / 1e9:.3f}B recount {b / 1e9:.3f}B" + (f" ({(a - b) / abs(b):+.2%})" if b else "")))
    a, b = _p(app.get("zero_gamma")), mine["zero_gamma"]
    ok = (a is None and b is None) or (a is not None and b is not None and abs(a - b) <= TOL_ZG * mine["ref"])
    out.append(("zero_gamma", ok, f"app {a} recount {b}"))
    if (app.get("heat") or {}).get("v") and mine.get("strikes"):
        out.append(("heatmap", *heat_ok(app["heat"], mine["strikes"])))
    v = app.get("regime_vote")
    if v and mine.get("vote"):
        may, weak = regime_of(mine)
        out.append(("regime", app["regime"] in may and abs(v["strength"] - weak) <= TOL_STRENGTH,
                    f"app {app['regime']} at {v['strength']:.1%} recount {' or '.join(sorted(may))} at {weak:.1%}"))
    f = app.get("forward") or {}
    if f.get("iv_source") and "fits" in f and mine.get("kinds"):          # from 26 Dec 2026: one volatility per strike, a forward per expiry
        a, b = ({k: v for k, v in d.items() if v} for d in (f["iv_source"], mine["kinds"]))
        out.append(("volatilities", a == b, "app " + ", ".join(f"{v} {k}" for k, v in sorted(a.items()))
                    + ("" if a == b else " recount " + ", ".join(f"{v} {k}" for k, v in sorted(b.items())))))
        out.append(("forwards", *forwards_ok(f, mine["forwards"])))
        a, b = (sorted((x["expiry"], x["root"], x["by"], x["quoted"]) for x in d.get("lent") or []) for d in (f, mine))
        if a or b:
            each = lambda d: ", ".join(f"{root} {e[:10]} on {n} of {by}" for e, root, by, n in d) or "none"
            out.append(("sister quotes", a == b, f"app {each(a)}" + ("" if a == b else f" recount {each(b)}")))
    if app.get("basket") and mine.get("basket"):
        a, b = app["basket"], mine["basket"]
        out.append(("basket", a == b, f"app {len(a)} expirations to {a[-1]}" + ("" if a == b else f" recount {len(b)} to {b[-1]}, not in both: "
                                                                                 + ", ".join(sorted(set(a) ^ set(b))[:4]))))
    a, b = app.get("expected_move"), mine.get("move")
    if a and "move" in mine:                                    # what is left to the nearest expiry whose options still trade
        near = lambda x, y, tol: x is y is None or (x is not None and y is not None and abs(x - y) <= tol)
        ok = b is not None and a["expiration"] == b["expiration"] and near(a["atm_strike"], b["strike"], 0.011) \
            and near(a["one_sigma_points"], b["points"], TOL_NET * b["points"]) and near(a.get("straddle_mid_points"), b["straddle"], 0.01)
        out.append(("move left", ok, f"app {a['one_sigma_points']:.2f} to {a['expiration']} at {a['atm_strike']}" + (
            f" recount {b['points']:.2f} to {b['expiration']} at {b['strike']}" if b else " recount none")))
    g, m = ((app.get("extras") or {}).get("greeks") or {}), mine.get("trades")
    if "fall_1pct_usd" in g and m:                              # from 27 Dec 2026: whole trades, not slopes at the price
        names = ("fall_1pct_usd", "rise_1pct_usd", "charm_to_close_usd")
        ok = all((g[n] is None) == (m[n] is None) and (m[n] is None or abs(g[n] - m[n][0]) <= TOL_NET * m[n][1]) for n in names)
        until = datetime.fromisoformat(g["charm_until"]) if g.get("charm_until") else None
        show = lambda v: "none" if v is None else f"{v / 1e9:.3f}B"
        out.append(("dealer trades", ok and until == m["charm_until"], f"app 1% down {show(g[names[0]])}, 1% up {show(g[names[1]])}, to the close "
                    f"{show(g[names[2]])}" + " recount " + ", ".join(show(m[n] and m[n][0]) for n in names)))
    # at night the reference comes from a futures trade: put back on the futures scale it must be that trade, to a tick.
    # (24 Dec 2026: the scale lacked the interest to the next session, 11.8 NQ points, and nothing here compared them)
    trade, m = (app.get("forward") or {}).get("moved_futures"), app.get("futures_map") or {}
    if trade and m.get("factor"):
        got = app["ref_price"] * m["factor"] + (m.get("offset") or 0.0)
        out.append(("futures price", abs(got - trade) <= 0.25, f"app {got:.2f} the futures trade it came from {trade:.2f}"))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--market", default="both", choices=("NQ", "ES", "both"))
    ap.add_argument("--any-age", action="store_true", help="also recount a pass saved before RULES_SINCE")
    ap.add_argument("--night", action="store_true", help="the newest pass at any hour, not only the regular session's")
    ap.add_argument("--base", default=r"\\localhost\C$\Users\justf\AppData\Local\gexsys")
    ap.add_argument("--raw", help="the folder holding the raw responses, if not <base>/tradier_raw "
                                  "(tools/replay_recount.py: snapshots of a replay, the PC's own raw responses)")
    a = ap.parse_args(argv)
    base, bad, done = Path(a.base), 0, 0
    for m in (("NQ", "ES") if a.market == "both" else (a.market,)):
        snap_dir = base / "snapshots" / f"{m}-TRADIER"
        app = latest_session_snapshot(snap_dir, a.night) if snap_dir.is_dir() else None
        if app is None:
            print(f"SKIP {m}: no Tradier snapshot from a regular session in {snap_dir}")
            continue
        asof = datetime.fromisoformat(app["asof"])
        if asof < RULES_SINCE and not a.any_age:
            print(f"SKIP {m}: the newest session pass, {asof.isoformat()}, was saved before the rules of "
                  f"{RULES_SINCE.isoformat()} and is never rewritten; the next Tradier session pass is checked")
            continue
        folder = (Path(a.raw) if a.raw else base / "tradier_raw") / MARKETS[m][0] / asof.astimezone(marketcal.NY).strftime("%Y%m%d")
        try:
            mine = recount_forward(folder, m, asof, app) if app.get("forward") else recount(folder, m, asof)
        except (LookupError, OSError, ValueError, KeyError) as e:
            print(f"FAIL {m} {asof.isoformat()}: {type(e).__name__}: {e}")
            bad += 1
            continue
        done += 1
        print(f"{m} pass {asof.isoformat()} ({mine['contracts']} contracts, {mine['borrowed']} borrowed IVs)")
        for name, ok, text in compare(app, mine, saved_before(snap_dir, app)):
            print(f"  {'OK  ' if ok else 'FAIL'} {name}: {text}")
            bad += not ok
    if bad:
        print(f"{bad} MISMATCH(ES)")
        return 1
    print("ALL MATCH" if done else "NOTHING TO CHECK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
