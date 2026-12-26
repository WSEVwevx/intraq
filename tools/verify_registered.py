"""Independent recount of the registered studies: regime_range v2, regime_half_hour v1, first_expiry_levels v2 (v1 but for
the futures ratio, which the record handed in already carries) and level_overshoot v1.

The first three were written from the definitions (studies/<name>/v<n>.json) before gexpro/registered.py was opened, the
fourth from its definition by the hand that wrote the app's. It shares with the app only those definitions, the raw inputs
(1-minute record, label row, paste text, ledger row) and gexsys/marketcal.py; the app's functions are called for the
comparison in compare() and overshoot() and nowhere else.

main() makes synthetic sessions with a fixed seed (nothing here is a market result), runs both sides and compares.
Tolerances, fixed before the first comparison: every deterministic value 1e-9 relative (counts exact), every p-value
0.015, interval ends 10% of this side's interval width. The random draws of the two sides differ on purpose.

    python tools/verify_registered.py [--root <repository>]
"""
from __future__ import annotations

import argparse
import math
import random
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from statistics import median

ap = argparse.ArgumentParser()
ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
ROOT = Path(ap.parse_known_args()[0].root)
sys.path.insert(0, str(ROOT))
from gexsys import marketcal as mc  # noqa: E402

START = date(2026, 12, 28)
TOL_REL, TOL_P, TOL_CI = 1e-9, 0.015, 0.10
MY_REPS, APP_REPS = 20_000, 10_000
STEP = {"NQ": 10.0, "ES": 5.0}
SLOTS = [30 + 30 * i for i in range(12)]          # minutes after 9:30: 10:00 AM ... 3:30 PM
NEG, POS = "NEGATIVE", "POSITIVE"


# ---- shared rules ---------------------------------------------------------------------------------------------------
def eligible(day: str) -> bool:
    """A full cash session from the start date on."""
    d = date.fromisoformat(day)
    return d >= START and mc.is_trading_day(d) and (mc.rth_close_dt(d) - mc.rth_open_dt(d)) == timedelta(minutes=390)


def shortest_run(items, meets):
    """The shortest run of sessions by date, from the first, that meets the whole minimum; None when none does.
    items: tuples whose first entry is the session's ISO date."""
    items = sorted(items, key=lambda x: x[0])
    for n in range(1, len(items) + 1):
        if meets(items[:n]):
            return items[:n]
    return None


def interval95(draws):
    s = sorted(draws)

    def at(q):
        x = q * (len(s) - 1)
        i = int(x)
        return s[i] + (x - i) * (s[min(i + 1, len(s) - 1)] - s[i])
    return at(0.025), at(0.975)


# ---- (a) regime_range v2 --------------------------------------------------------------------------------------------
def range_groups(rows):
    """rows (session, regime, range/em) -> the groups; a missing outcome is left out."""
    out = {NEG: [], POS: [], "unclear": 0, "no_outcome": 0}
    for _, regime, x in rows:
        if x is None:
            out["no_outcome"] += 1
        elif regime in (NEG, POS):
            out[regime].append(x)
        else:
            out["unclear"] += 1
    return out


def range_minimum(rows):
    g = range_groups(rows)
    return len(g[NEG]) >= 20 and len(g[POS]) >= 20


def range_study(rows, reps=MY_REPS, seed=1):
    g = range_groups(rows)
    neg, pos = g[NEG], g[POS]
    stat = median(neg) - median(pos)
    pool, k, rng, hits = neg + pos, len(neg), random.Random(seed), 0
    for _ in range(reps):
        rng.shuffle(pool)
        hits += median(pool[:k]) - median(pool[k:]) >= stat - 1e-12
    return {"n_neg": k, "n_pos": len(pos), "unclear": g["unclear"], "med_neg": median(neg), "med_pos": median(pos),
            "stat": stat, "p": (1 + hits) / (reps + 1)}


# ---- (b) regime_half_hour v1 ----------------------------------------------------------------------------------------
def log_range(rec, start):
    """ln((high - low) / em) of the bars stamped start .. start + 29; None under 25 bars (or when nothing moved)."""
    bars = [b for b in rec["bars"] if start <= b[0] < start + 30]
    if len(bars) < 25:
        return None
    width = max(b[1] for b in bars) - min(b[2] for b in bars)
    return math.log(width / (rec["em"] * rec["ratio"])) if width > 0 else None


def windows(rec, labels):
    """12 of (label, last, next)."""
    return [(lab, log_range(rec, s - 30), log_range(rec, s)) for s, lab in zip(SLOTS, labels)]


def solve(a, b):
    """Gaussian elimination with partial pivoting."""
    n = len(b)
    m = [row[:] + [v] for row, v in zip(a, b)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[p][c]) < 1e-12:
            raise ValueError("a slot has no window outside this session")
        m[c], m[p] = m[p], m[c]
        for r in range(c + 1, n):
            f = m[r][c] / m[c][c]
            if f:
                for k in range(c, n + 1):
                    m[r][k] -= f * m[c][k]
    x = [0.0] * n
    for r in reversed(range(n)):
        x[r] = (m[r][n] - sum(m[r][k] * x[k] for k in range(r + 1, n))) / m[r][r]
    return x


def residuals(sess):
    """For each session, 12 of next - baseline (None without both ranges): the whole 13-term design (12 slots, one
    slope) refitted from nothing with that session's rows absent."""
    out = []
    for out_i in range(len(sess)):
        a, b = [[0.0] * 13 for _ in range(13)], [0.0] * 13
        for j, (_, ws) in enumerate(sess):
            if j == out_i:
                continue
            for s, (_, last, nxt) in enumerate(ws):
                if last is None or nxt is None:
                    continue
                design = ((s, 1.0), (12, last))
                for p, u in design:
                    b[p] += u * nxt
                    for q, v in design:
                        a[p][q] += u * v
        coef = solve(a, b)
        out.append([None if last is None or nxt is None else nxt - coef[s] - coef[12] * last
                    for s, (_, last, nxt) in enumerate(sess[out_i][1])])
    return out


def half_hour_sessions(rows):
    """(session, windows) of the sessions that have at least one window with both ranges."""
    return [(d, ws) for d, ws in ((d, windows(rec, labs)) for d, rec, labs in rows)
            if any(w[1] is not None and w[2] is not None for w in ws)]


def has(ws, label):
    return any(w[0] == label and w[1] is not None and w[2] is not None for w in ws)


def half_hour_minimum(sess):
    return (len(sess) >= 40 and sum(has(w, NEG) for _, w in sess) >= 15 and sum(has(w, POS) for _, w in sess) >= 15)


def half_hour_study(sess, reps=MY_REPS, seed=2):
    res, labs = residuals(sess), [[w[0] for w in ws] for _, ws in sess]

    def tally(row, r):
        """(negative sum, count, positive sum, count) of one label row on one session's residuals."""
        n = [x for lab, x in zip(row, r) if x is not None and lab == NEG]
        p = [x for lab, x in zip(row, r) if x is not None and lab == POS]
        return sum(n), len(n), sum(p), len(p)

    def diff(ts):
        a, b, c, d = (sum(t[i] for t in ts) for i in range(4))
        return a / b - c / d if b and d else None
    k = len(sess)
    table = [[tally(row, r) for r in res] for row in labs]           # label row i placed on session j
    own = [table[i][i] for i in range(k)]
    stat, rng, hits, order = diff(own), random.Random(seed), 0, list(range(k))
    for _ in range(reps):
        rng.shuffle(order)
        v = diff([table[i][j] for j, i in enumerate(order)])
        hits += v is not None and v >= stat - 1e-12
    rng = random.Random(seed + 100)
    draws = [v for v in (diff(rng.choices(own, k=k)) for _ in range(reps)) if v is not None]
    return {"sessions": k, "neg_sessions": sum(has(w, NEG) for _, w in sess),
            "pos_sessions": sum(has(w, POS) for _, w in sess), "neg_windows": sum(t[1] for t in own),
            "pos_windows": sum(t[3] for t in own), "fit_windows": sum(x is not None for r in res for x in r),
            "stat": stat, "p": (1 + hits) / (reps + 1), "ci": interval95(draws), "residuals": res}


# ---- (c) first_expiry_levels v2 -------------------------------------------------------------------------------------
def first_levels(paste):
    """[(side letter, index price)]: the first three C and the first three P entries of R0, in the order written (the
    definition's words, so a price that is both a C and a P is the one written first); a price is taken once."""
    for tok in paste.split(";"):
        key, _, val = tok.strip().partition("=")
        if key == "R0":
            entries = [(e.strip()[0], float(e.strip()[1:].split(":")[0])) for e in val.split(",") if e.strip()]
            out = []
            for i, e in enumerate(entries):
                rank = sum(x[0] == e[0] for x in entries[:i])         # entries of the same letter written before it
                if e[0] in "CP" and rank < 3 and e[1] not in [x[1] for x in out]:
                    out.append(e)
            return out
    return []


def react(rec, strike):
    """What price did at an index-price strike: 'no_side', 'untouched', 'late', 'held' or 'broke'."""
    ratio, em = rec["ratio"], rec["em"] * rec["ratio"]
    level, open_ = strike * ratio, rec["index_open"] * ratio
    if abs(level - open_) <= 0.01 * em:
        return "no_side"
    sign = 1 if level > open_ else -1
    beyond = [(b[0], sign * ((b[1] if sign > 0 else b[2]) - level)) for b in rec["bars"]]    # + = past the level
    first = next((m for m, x in beyond if x >= -0.01 * em), None)
    if first is None:
        return "untouched"
    if rec["close_min"] - first < 60:
        return "late"
    return "broke" if any(x > 0.05 * em for m, x in beyond if first <= m <= first + 60) else "held"


KINDS = ("no_side", "untouched", "late", "held", "broke")


def level_study(rows, market, reps=MY_REPS, seed=3):
    """rows [(session, record, paste)]."""
    step, lv = STEP[market], [first_levels(p) for _, _, p in rows]
    real = [[(side, react(rec, k)) for side, k in ks] for (_, rec, _), ks in zip(rows, lv)]
    away = [(i, side, (k - rec["index_open"]) / rec["em"]) for i, ((_, rec, _), ks) in enumerate(zip(rows, lv))
            for (side, k), (_, what) in zip(ks, real[i]) if what != "no_side"]
    plain, dropped = [], 0
    for j, (_, rec, _) in enumerate(rows):
        seen, mine = {}, []
        for i, side, x in away:
            if i == j:
                continue
            strike = math.floor((rec["index_open"] + x * rec["em"]) / step + 0.5) * step
            if strike not in seen:
                near = any(abs(strike - k) <= 0.01 * rec["em"] for _, k in lv[j])
                seen[strike] = "no_side" if near else react(rec, strike)
            if seen[strike] == "no_side":
                dropped += 1
            else:
                mine.append((side, seen[strike]))
        plain.append(mine)

    def total(groups, what, side=None):
        return sum(w == what and side in (None, s) for g in groups for s, w in g)

    def share(groups, side=None):
        h, b = total(groups, "held", side), total(groups, "broke", side)
        return h / (h + b) if h + b else None
    tallies = [(sum(w == "held" for _, w in r), sum(w in ("held", "broke") for _, w in r),
                sum(w == "held" for _, w in q), sum(w in ("held", "broke") for _, w in q)) for r, q in zip(real, plain)]
    rng, low, draws = random.Random(seed), 0, []
    for _ in range(reps):
        a, b, c, d = map(sum, zip(*rng.choices(tallies, k=len(tallies))))
        if b and d:
            draws.append(a / b - c / d)
            low += draws[-1] <= 0
    return {"sessions": len(rows), "real": {k: total(real, k) for k in KINDS},
            "plain": {k: total(plain, k) for k in KINDS}, "dropped": dropped, "share_real": share(real),
            "share_plain": share(plain), "stat": share(real) - share(plain),
            "by_side": {s: (share(real, s), share(plain, s)) for s in "CP"},
            "p": (1 + low) / (reps + 1), "ci": interval95(draws)}


def level_minimum(rows):
    touches = sum(react(rec, k) in ("held", "broke") for _, rec, paste in rows for _, k in first_levels(paste))
    return len(rows) >= 40 and touches >= 60


# ---- (d) level_overshoot v1 -----------------------------------------------------------------------------------------
KINDS4 = ("level", "mirror")


def runs_past(rec, named):
    """{"level": [...], "mirror": [...]}: how far past each price the 30 minutes from its first touch went, in expected
    moves. rec: a 1-minute record at the plan's ratio; named: {minutes after the open: {a level's name: index price}}."""
    out, at = {k: [] for k in KINDS4}, {b[0]: [x / rec["ratio"] for x in b[1:]] for b in rec["bars"]}
    for start, lv in named.items():
        earlier = [m for m in at if m < start]
        if sum(m in at for m in range(start, start + 30)) < 25 or not earlier:
            continue
        price = at[max(earlier)][2]
        far = {lv[n] for n in ("nearest_call_1", "call_wall") if n in lv and (lv[n] - price) / rec["em"] >= 0.02}
        far |= {lv[n] for n in ("nearest_put_1", "put_wall") if n in lv and (price - lv[n]) / rec["em"] >= 0.02}
        for p in far:
            for kind, target in zip(KINDS4, (p, price - (p - price))):
                short = {m: (target - at[m][0] if target > price else at[m][1] - target) / rec["em"]
                         for m in range(start + 1, start + 60) if m in at}                     # still to go, bar by bar
                first = min((m for m, v in short.items() if m < start + 30 and v <= 0.02), default=None)
                if first is not None:
                    out[kind].append(-min(v for m, v in short.items() if first <= m <= first + 29))
    return out


def overshoot_days(runs):
    """runs: {market: {day: runs_past}} -> the first 60 days with a touch of either kind, a last day only with both markets."""
    every = sorted(set().union(*runs.values()))
    if every and not all(every[-1] in x for x in runs.values()):
        every.pop()
    return [d for d in every if any(any(x[d].values()) for x in runs.values() if d in x)][:60]


def quantile(xs, q):
    xs, x = sorted(xs), q * (len(xs) - 1)
    return xs[int(x)] + (x - int(x)) * (xs[min(int(x) + 1, len(xs) - 1)] - xs[int(x)])


def overshoot_study(runs, take, ems, reps=4000, seed=99):
    pool = [[[v for x in runs.values() if d in x for v in x[d][k]] for k in KINDS4] for d in take]

    def gap(ds):
        return median(v for d in ds for v in d[0]) - median(v for d in ds for v in d[1])
    rng = random.Random(seed)
    room = {(m, k): [(v, v * ems[m][d]) for d in take if d in runs[m] for v in runs[m][d][k]] for m in runs for k in KINDS4}
    return {"stat": gap(pool), "ci": interval95([gap(rng.choices(pool, k=len(pool))) for _ in range(reps)]),
            "medians": [median(v for d in pool for v in d[i]) for i in (0, 1)], "touches": [sum(len(d[i]) for d in pool) for i in (0, 1)],
            "room": {key: [quantile([x[i] for x in xs], q) for i in (0, 1) for q in (0.5, 0.75, 0.9)] for key, xs in room.items()}}


# ---- synthetic sessions ---------------------------------------------------------------------------------------------
def make(market, effect, seed, n=60):
    """n full sessions from the start date: [(session, record, 12 labels, paste)]. With effect, negative half hours
    move 1.5 times as far and C1 or P1 often sits at the day's extreme."""
    rng, out, d = random.Random(seed), [], START
    px, base_em, step = (21500.0, 260.0, 10) if market == "NQ" else (6100.0, 55.0, 5)
    while len(out) < n:
        day, d = d, d + timedelta(days=1)
        if not eligible(day.isoformat()):
            continue
        em, ratio, open_ = base_em * rng.uniform(.7, 1.5), 1 + rng.uniform(.002, .009), round(px, 2)
        lab, labels = rng.choice((NEG, POS)), []
        for _ in SLOTS:
            if rng.random() < .12:
                lab = NEG if lab == POS else POS
            labels.append(None if rng.random() < .12 else lab)
        if len(out) % 17 == 5:
            labels = [None] * 12
        gaps = set(rng.sample(range(390), rng.randrange(0, 9)))
        if rng.random() < .3:
            g = rng.randrange(0, 360)
            gaps |= set(range(g, g + rng.randrange(4, 14)))
        fut, bars, sigma = open_ * ratio, [], em * ratio / math.sqrt(390) * rng.uniform(.7, 1.3)
        for m in range(390):
            lb = labels[m // 30 - 1] if m >= 30 else None
            s = sigma * (1.5 if effect and lb == NEG else 1.0)
            path = [fut]
            for _ in range(4):
                path.append(path[-1] + rng.gauss(0, s / 2))
            fut = path[-1]
            if m not in gaps:
                bars.append([m] + [round(x * 4) / 4 for x in (max(path), min(path), fut)])
        rec = {"session": day.isoformat(), "market": market, "index_open": open_, "ratio": ratio, "em": round(em, 2),
               "close_min": 390, "bars": bars}

        def pick(sign, far=.9):
            return round((open_ + sign * rng.uniform(.03, far) * em) / step) * step
        cs, ps = [pick(1) for _ in range(5)], [pick(-1) for _ in range(5)]
        if effect and rng.random() < .75:
            cs[0] = math.floor(max(b[1] for b in bars) / ratio / step) * step
        if effect and rng.random() < .75:
            ps[0] = math.ceil(min(b[2] for b in bars) / ratio / step) * step
        if rng.random() < .2:
            cs[rng.randrange(3)] = round(open_ / step) * step              # on or very near the open
        if rng.random() < .15:
            ps[1] = cs[1]                                                  # one price, both a C and a P
        if rng.random() < .15:
            cs[2] = cs[0]                                                  # one price twice on the same side
        if rng.random() < .1:
            ps = ps[:rng.randrange(0, 3)]
        ent = [f"C{c:.2f}:{rng.uniform(1, 30):.1f}" for c in cs]
        for i, p in enumerate(ps):
            ent.insert(min(len(ent), 2 * i + 1), f"P{p:.2f}:{rng.uniform(1, 30):.1f}")
        paste = f"V=3;R=C{px * 1.1:.2f}:9.0,P{px * .9:.2f}:8.0;R0={','.join(ent)};R1=C{px * 1.2:.2f}:5.0;F={open_:.2f}"
        out.append((rec["session"], rec, labels, paste))
        px = bars[-1][3] / ratio * (1 + rng.gauss(0, .002))
    return out


def level_rows(rec, market, effect, rng):
    """{minute: {name: index price}} at about half the half hours of make()'s record: levels up to 0.15 expected moves away,
    some doubled, too near, on the wrong side or missing. With effect the walls sit where the next half hour turned."""
    step, out = STEP[market], {}
    for m in SLOTS:
        before, after = [b for b in rec["bars"] if b[0] < m], [b for b in rec["bars"] if m < b[0] < m + 30]
        if rng.random() < .5 or not before or not after:
            continue

        def spot(sign):
            return round((before[-1][3] / rec["ratio"] + sign * rng.uniform(0, .15) * rec["em"]) / step) * step
        lv = {"nearest_call_1": spot(1), "call_wall": spot(1), "nearest_put_1": spot(-1), "put_wall": spot(-1)}
        if effect:
            lv["call_wall"] = math.floor(max(b[1] for b in after) / rec["ratio"] / step) * step
            lv["put_wall"] = math.ceil(min(b[2] for b in after) / rec["ratio"] / step) * step
        if rng.random() < .2:
            lv["nearest_call_1"] = lv["call_wall"]
        if rng.random() < .1:
            lv["nearest_put_1"] = spot(1)
        if rng.random() < .1:
            del lv["put_wall"]
        out[m] = lv
    return out


def range_rows(sess, effect, seed):
    rng, rows = random.Random(seed), []
    for day, rec, _, _ in sess:
        reg = rng.choice((NEG, POS, NEG, POS, "INDETERMINATE"))
        x = (max(b[1] for b in rec["bars"]) - min(b[2] for b in rec["bars"])) / (rec["em"] * rec["ratio"])
        rows.append((day, reg, x * (1.4 if effect and reg == NEG else 1)))
    return rows


# ---- session files (regime_range only) ------------------------------------------------------------------------------
def session_files(rows, market):
    """Session files that give `rows`, with ones the definition leaves out put between them."""
    out = []
    for i, (day, reg, x) in enumerate(rows):
        em = 200.0 + i
        f = {"session": day, "market": market, "status": "graded", "outcome": {"high": 20000.0 + x * em, "low": 20000.0},
             "plan": {"regime": reg, "em": em, "em_def": "close_v1", "regime_def": "regime_vote v1"}}
        if i % 11 == 3:
            f["outcome"] = {"high": None, "low": None}
        elif i % 13 == 4:
            f["plan"]["em_def"] = "older"
        elif i % 17 == 6:
            f["plan"]["regime_def"] = "older"
        elif i % 19 == 7:
            f["status"] = "pending"
        out.append(f)
    for day in ("2026-12-23", "2026-12-24", "2027-11-26"):              # before the start; early closes
        out.append(dict(out[0], session=day))
    return out[::-1]


def rows_from_files(files, market):
    out = []
    for f in sorted(files, key=lambda f: f["session"]):
        p, o = f["plan"], f["outcome"]
        if (f["market"] == market and eligible(f["session"]) and f["status"] == "graded"
                and None not in (o["high"], o["low"]) and p["em_def"] == "close_v1"
                and p["regime_def"] == "regime_vote v1" and p["regime"] in (NEG, POS)):
            out.append((f["session"], p["regime"], (o["high"] - o["low"]) / p["em"]))
    return out


# ---- the comparison -------------------------------------------------------------------------------------------------
class Check:
    def __init__(self):
        self.bad, self.n = [], 0

    def _line(self, name, mine, app, ok):
        def f(v):
            if isinstance(v, list) and len(v) > 2:
                return f"{len(v)} sessions, {v[0]} to {v[-1]}"
            return f"{v:.10g}" if isinstance(v, float) else str(v)
        self.n += 1
        line = f"{'ok  ' if ok else 'DIFF'} {name}: recount {f(mine)} | app {f(app)}"
        print(line)
        if not ok:
            self.bad.append(line)

    def value(self, name, mine, app):
        if isinstance(mine, float) and isinstance(app, (int, float)):
            ok = math.isclose(mine, app, rel_tol=TOL_REL, abs_tol=1e-12)
        else:
            ok = mine == app
        self._line(name, mine, app, ok)

    def many(self, name, mine, app):
        """Two flat lists of numbers, None or text."""
        bad = sum(not (a == b or (isinstance(a, float) and isinstance(b, float)
                                  and math.isclose(a, b, rel_tol=TOL_REL, abs_tol=1e-12))) for a, b in zip(mine, app))
        self._line(f"{name} ({len(mine)} values, {bad} differ)", len(mine), len(app), len(mine) == len(app) and not bad)

    def p(self, name, mine, app):
        self._line(name + " p", mine, app, abs(mine - app) <= TOL_P)

    def ci(self, name, mine, app):
        w = mine[1] - mine[0]
        for end, a, b in zip(("low", "high"), mine, app):
            self._line(f"{name} interval {end}", a, b, abs(a - b) <= TOL_CI * w)


def days(rows):
    return [r[0] for r in rows] if rows else None


def compare(c, app, market, effect, seed):
    tag, sess = f"{market} {'effect' if effect else 'no effect'}", make(market, effect, seed)
    # regime_range
    files = session_files(range_rows(sess, effect, seed + 50), market)
    rows = rows_from_files(files, market)
    name = f"{tag} regime_range"
    theirs, _ = app.rr_rows(files, market)
    c.value(f"{name} sessions used", days(rows), days(theirs))
    rows = [(d.isoformat(), r, x) for d, (_, r, x) in zip(more_days(80), (rows * 3)[:80])]      # long enough to finish
    pick = shortest_run(rows, range_minimum)
    c.value(f"{name} sample", len(pick), len(app.rr_sample(rows)))
    c.value(f"{name} one session short", None, app.rr_sample(pick[:-1]))
    a, b = range_study(pick), app.rr_test(pick, APP_REPS)
    c.value(f"{name} counts", (a["n_neg"], a["n_pos"]), (b["groups"][NEG], b["groups"][POS]))
    c.value(f"{name} median negative", a["med_neg"], b["medians"][NEG])
    c.value(f"{name} median positive", a["med_pos"], b["medians"][POS])
    c.value(f"{name} statistic", a["stat"], b["statistic"])
    c.p(name, a["p"], b["p"])
    # regime_half_hour
    name = f"{tag} regime_half_hour"
    mine = half_hour_sessions([s[:3] for s in sess])
    theirs = [(d, app.hh_session(rec, labs)) for d, rec, labs, _ in sess]
    c.many(f"{name} ranges", [x for _, ws in mine for w in ws for x in (w[1:] if None not in w[1:] else (None, None))],
           [x for _, ws in theirs for w in ws for x in (w[1:] if w else (None, None))])
    pick, other = shortest_run(mine, half_hour_minimum), app.hh_sample(theirs)
    c.value(f"{name} sample", days(pick), days(other))
    c.value(f"{name} one session short", None, app.hh_sample(theirs[:len(pick) - 1]))
    for what, x, y in (("sample", pick, other), ("all 60", mine, theirs)):
        a, b = half_hour_study(x), app.hh_test(y, APP_REPS)
        c.value(f"{name} {what} windows", (a["neg_windows"], a["pos_windows"], a["fit_windows"]),
                (b["windows"][NEG], b["windows"][POS], sum(b["windows"].values()) + b["windows_without_label"]))
        c.value(f"{name} {what} statistic", a["stat"], b["statistic"])
        c.p(f"{name} {what}", a["p"], b["p"])
        c.ci(f"{name} {what}", a["ci"], b["interval"])
    c.many(f"{name} residuals", [v for r in a["residuals"] for v in r], [v for r in app.hh_residuals(theirs) for v in r])
    # first_expiry_levels
    name = f"{tag} first_expiry_levels"
    mine, theirs = [(d, rec, t) for d, rec, _, t in sess], [(d, rec, app.r0_levels(t)) for d, rec, _, t in sess]
    c.many(f"{name} levels", [x for r in mine for x in first_levels(r[2])], [tuple(x) for r in theirs for x in r[2]])
    pick, other = shortest_run(mine, level_minimum), app.fe_sample(theirs)
    c.value(f"{name} sample", days(pick), days(other))
    c.value(f"{name} one session short", None, app.fe_sample(theirs[:len(pick) - 1]))
    for what, x, y in (("sample", pick, other), ("all 60", mine, theirs)):
        a, b = level_study(x, market), app.fe_test(y, market, APP_REPS)
        for kind in ("real", "plain"):
            c.value(f"{name} {what} {kind} held, touches", [a[kind]["held"], a[kind]["held"] + a[kind]["broke"]], b[kind])
        c.value(f"{name} {what} late touches", a["real"]["late"], b["late"])
        c.value(f"{name} {what} statistic", a["stat"], b["statistic"])
        for s in "CP":
            for i, kind in enumerate(("real", "plain")):
                h, n = b["sides"][s][kind]
                c.value(f"{name} {what} {s} {kind} share", a["by_side"][s][i], h / n if n else None)
        c.p(f"{name} {what}", a["p"], b["p"])
        c.ci(f"{name} {what}", a["ci"], b["interval"])


def overshoot(c, app, effect):
    """level_overshoot: one test for both markets, 66 days made, the last of them without ES."""
    name, mine, ems, per = f"level_overshoot {'effect' if effect else 'no effect'}", {}, {}, {}
    for i, market in enumerate(STEP):
        rng, mine[market], ems[market] = random.Random(505 + i), {}, {}
        for day, rec, _, _ in make(market, effect, 20261231 + i, 66 - i):
            rows = level_rows(rec, market, effect, rng)
            mine[market][day], ems[market][day] = runs_past(rec, rows), rec["em"]
            got, none = app.lo_session(rec, lambda m: {"calc": {"levels": [{"name": n, "index": p} for n, p in rows[m].items()]}} if m in rows else None)
            c.n += 1
            if none != 12 - len(rows):
                c.bad.append(f"{name} {market} {day}: {none} half hours without a calculation, recount {12 - len(rows)}")
            per.setdefault(day, {})[market] = {"touches": got, "em": rec["em"]}
        for k in KINDS4:
            c.many(f"{name} {market} past a {k}", [v for d in sorted(mine[market]) for v in sorted(mine[market][d][k])],
                   [v for d in sorted(per) if market in per[d] for v in sorted(p for q, p in per[d][market]["touches"] if q == k)])
    take, theirs = overshoot_days(mine), app.lo_days(per)
    c.value(f"{name} sample", take, days(theirs))
    short = {m: dict(list(x.items())[:40]) for m, x in mine.items()}                          # the newest of 40 days has both
    c.value(f"{name} 40 days", overshoot_days(short), days(app.lo_days({d: x for d, x in per.items() if d in short["NQ"]})))
    a, b = overshoot_study(mine, take, ems), app.lo_test(theirs, APP_REPS)
    c.value(f"{name} statistic", a["stat"], b["statistic"])
    c.many(f"{name} medians", a["medians"], [b["medians"][k] for k in KINDS4])
    c.value(f"{name} touches", a["touches"], [b["touches"][k] for k in KINDS4])
    c.value(f"{name} passes", (a["ci"][1] < 0, effect), (b["pass"], b["pass"]))
    c.ci(name, a["ci"], b["interval"])
    for (m, k), xs in a["room"].items():
        r = b["room"][m][k]
        c.many(f"{name} {m} room past a {k}", xs, [r[u][q] for u in ("moves", "points") for q in ("median", "p75", "p90")])


def thin(c, app, market):
    """Data on which 40 sessions are not enough: few sessions of one label, few touches. The other half of each minimum
    then decides where the sample ends."""
    sess = make(market, True, 41, 90)
    for few, many in ((NEG, POS), (POS, NEG)):
        rows = [(d, rec, [few if i % 4 == 0 else many] * 12) for i, (d, rec, _, _) in enumerate(sess)]
        a = shortest_run(half_hour_sessions(rows), half_hour_minimum)
        b = app.hh_sample([(d, app.hh_session(rec, labs)) for d, rec, labs in rows])
        c.value(f"{market} few {few.lower()} sessions: regime_half_hour sample", days(a), days(b))
        c.value(f"{market} few {few.lower()} sessions: sample past 40", True, len(a) > 40)
    rows = [(d, rec, "R0=" + first.split("R0=")[1].split(",")[0]) for d, rec, _, first in sess]
    a, b = shortest_run(rows, level_minimum), app.fe_sample([(d, rec, app.r0_levels(t)) for d, rec, t in rows])
    c.value(f"{market} one level a session: first_expiry_levels sample", days(a), days(b))
    c.value(f"{market} one level a session: sample past 40", True, len(a) > 40)


def more_days(n):
    out, d = [], START
    while len(out) < n:
        if eligible(d.isoformat()):
            out.append(d)
        d += timedelta(days=1)
    return out


def main() -> int:
    from gexpro import registered as app
    t, c = time.time(), Check()
    for i, (market, effect) in enumerate((m, e) for m in ("NQ", "ES") for e in (False, True)):
        compare(c, app, market, effect, 20261227 + i)
    for market in ("NQ", "ES"):
        thin(c, app, market)
    for effect in (False, True):
        overshoot(c, app, effect)
    print(f"{c.n} comparisons on synthetic sessions, {time.time() - t:.0f} s")
    if c.bad:
        print(f"{len(c.bad)} DIFFER:", *c.bad, sep="\n  ")
        return 1
    print("ALL MATCH")
    return 0


if __name__ == "__main__":
    sys.exit(main())
