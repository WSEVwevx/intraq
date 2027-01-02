"""The Quant tab re-derived with independent code from the files saved on this PC: python tools/verify_quant.py [quant folder]

Shares only the raw inputs with gexsys/quant/: the 5-minute bars (<root>/quant/contract-bars-<M>.json), the Tradier daily
history (<root>/quant/history-<SYM>.json) and the records' session files. Recomputes, with its own code:
  plans    the Alpha Ledger's one plan per session (live before rebuilt, then Cboe, Tradier, OCC) and its graded range,
           against what the tab reads
  golden   the formula sheet's worked numbers the tab uses (5.1, the normal coverage constants)
  windows  every complete Vol desk window: realized, Parkinson, implied - realized, the gamma P&L model
  garch    the log-likelihood at the fitted parameters, and that no nearby point beats it
  vrp      the VIX premium over the last 504 complete 21-session windows
  dist     the 5-minute returns' excess kurtosis, skew and 1/2/3 sigma coverage
  odds     the newest plan's touch chances (first passage) and the graded record's touch and hold counts
  live     the live odds' move and chances at the plan session's newest saved Tradier calculation in cash hours: its own
           at-the-money IV and years left, a minute later (the tab: gexsys.bias.rest_of_day and odds.move_left)
  edge     the bias row's graded calls and its Wilson interval
  regime   the filtered chance of stormy at the last bar, given the fitted parameters
  day      Levels through the day: from the levels ledger's day files (<root>/ledger/<M>-TRADIER, else -OCCLSE) and
           the archive branch's index 1-minute bars (read with git show), every finished session: the half-hour
           steps, stays, median move and kept sessions per level; per touch slot the price, the time-scaled move, the
           first-passage chance, touched or not; counts exact, chances relative 1e-9
  pair     the NDX-SPX cointegrating slope and the ADF t-stat, from closed-form regressions
  options  per strike: our IV by this file's own bisection on its own Black-76, the parity gap and its bound; the
           short expiry's forward as the weighted median of K + (C - P)/DF; the straddle's price, Greeks by finite
           differences and the Taylor P&L (relative 1e-6 for the IVs, the solver's own tolerance, and the delta;
           1e-4 for the finite-difference gamma; 1e-9 for the rest)
  close    "Closes beyond" (gexsys/quant/close_odds.py): the slope of the call price taken by a small step in the strike, its
           volatilities by this file's bisection and their slope by the normal equations: on the Options panel's chain (1e-6), and
           each hour kept for the test on the newest session, from the raw answer behind it (the forward 0.02 points, chances 5e-4)
  spreads  "Closes beyond" without a volatility: the price of a call or put spread around the strike over its width, from the raw
           answer behind three saved passes of the newest finished session, NQ and ES (--days=2026-12-23,2026-12-28: five passes of each
           of these days; --show: every comparison); and the limits that no pair of strikes may be traded against. Tolerances above two_sided
  clock    the measured clock and both scores of v17's day.clock_test, every session with bars, from the words of v17
  tests    the sessions the two registered tests of v17 have so far (gexsys/quant/trials.py): a count, no result before its look
Tolerances, fixed before running: relative 1e-9 (closed forms), 1e-6 (the log-likelihood). Prints ALL MATCH, or
SKIP when this PC has no saved Quant files yet (a fresh install, GitHub).
"""
from __future__ import annotations

import json
import math
import os
import sys
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
NY = ZoneInfo("America/New_York")
TOL, TOL_LL = 1e-9, 1e-6


def base() -> Path:
    unc = Path(f"//localhost/C$/Users/{Path.home().name}/AppData/Local/gexsys")  # the app's real folder (Claude's is redirected)
    return unc if unc.is_dir() else Path(os.environ.get("LOCALAPPDATA", "")) / "gexsys"


def close_of(session: str) -> float:
    from gexsys import marketcal                                     # the calendar only: early closes
    return marketcal.rth_close_dt(date.fromisoformat(session)).timestamp()


def across_a_roll(t0, t1) -> bool:
    """A futures roll between two closes: 6 PM ET on the evening before the Thursday 8 days before a quarter's third Friday."""
    y = datetime.fromtimestamp(t1, NY).year
    for m in (3, 6, 9, 12):
        first = date(y, m, 1)
        thursday = first + timedelta(days=(4 - first.weekday()) % 7 + 14 - 8)
        if t0 <= datetime.combine(thursday - timedelta(days=1), dtime(18, 0), NY).timestamp() < t1:
            return True
    return False


def my_returns(bars, start=-math.inf, end=math.inf, gap=math.inf):
    cl = [(b[0] + 300, b[4], b[2], b[3]) for b in bars if start <= b[0] + 300 <= end]
    r = [math.log(b[1] / a[1]) for a, b in zip(cl, cl[1:])
         if 0 < b[0] - a[0] <= gap and not (b[0] - a[0] > 300 and across_a_roll(a[0], b[0]))]
    return cl, r


def same(a, b, tol=TOL) -> bool:
    if a is None or b is None:
        return a is b
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def my_ledger(b: Path, m: str, trading_day) -> list:
    """The one plan per session, picked again from the files: a plan is live when it was frozen, or its cloud copy reached
    GitHub, by 11:00 AM ET of its session; live before rebuilt, then Cboe, Tradier, OCC. Up to and on 17 Nov 2026 Cboe closes
    were the 3:59 PM bar's: the next morning's plan holds the official one."""
    best, plans = {}, {}
    for rank, (src, folder) in enumerate((("cboe", "trackrecord"), ("tradier", "trackrecord-tradier"), ("occ", "trackrecord-occ-public"))):
        for f in (b / folder / "sessions").glob(f"*_{m}.json"):
            s = json.loads(f.read_text(encoding="utf-8"))
            p, day = s.get("plan"), s["session"]
            if not p:
                continue
            by = datetime.combine(date.fromisoformat(day), dtime(11), NY)
            times = [p.get("frozen_at"), (p.get("cloud_seal") or {}).get("uploaded_at")]
            live = not p.get("rebuilt") and (not times[0] or any(t and datetime.fromisoformat(t) <= by for t in times))
            plans[(src, day)] = p
            if day not in best or (not live, rank) < best[day][:2]:
                best[day] = (not live, rank, src, s)
    out = []
    for day in sorted(best):
        late, _, src, s = best[day]
        if late and day != max(best):
            continue
        o = s.get("outcome")
        if src == "cboe" and s.get("status") == "graded" and "official" not in (o.get("source") or "") and day <= "2026-11-17":
            nxt = date.fromisoformat(day) + timedelta(days=1)
            while not trading_day(nxt):
                nxt += timedelta(days=1)
            p = plans.get((src, nxt.isoformat()))
            nine30 = datetime.combine(nxt, dtime(9, 30), NY).timestamp()
            if p and close_of(day) < datetime.fromisoformat(p["asof"]).timestamp() < nine30:
                o = dict(o, close=p["ref"], high=max(o["high"], p["ref"]), low=min(o["low"], p["ref"]))
        out.append(dict(s, source=src, outcome=o))
    return out


def same_moment(mine, theirs, tries: int = 5):
    """Both readings of the record with nothing written in between: 24 Dec 2026 the day's grade was saved between the two,
    and the check called today's high, low and close wrong."""
    a = mine()
    for _ in range(tries):
        b, again = theirs(), mine()
        if again == a:
            break
        a = again
    return a, b


def tab_ledger(b: Path, m: str) -> list:
    """What the tab reads: the Alpha Ledger's own rows, from the same folders."""
    from gexpro.quant import ledger_sessions
    from gexsys import marketcal
    from trackrecord.component import TrackRecordComponent
    from trackrecord.joined import AlphaLedger
    rec = lambda folder: TrackRecordComponent(pre_open=None, is_trading_day=marketcal.is_trading_day, session_close=close_dt,
                                              store_dir=b / folder)
    close_dt = lambda d: datetime.combine(d, marketcal.rth_close(d), NY)
    return ledger_sessions(AlphaLedger([("cboe", rec("trackrecord")), ("tradier", rec("trackrecord-tradier")),
                                        ("occ", rec("trackrecord-occ-public"))], close_dt).rows(), m)


def read_lines(p: Path) -> list:
    try:
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    except OSError:
        return []


def archive_bars(sym: str) -> dict:
    """{day: its index 1-minute bars} of the archive branch, over the days the measured clock may read."""
    import subprocess
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True).stdout
    names = [x for x in git("ls-tree", "-r", "--name-only", "origin/archive", "days/").decode().split() if x.endswith(f"/{sym}-1m.json")]
    return {x.split("/")[1]: [y for y in json.loads(git("show", f"origin/archive:{x}"))["bars"] if None not in y[:5]] for x in names}


def raw_chain(read, folder: Path, at: datetime, und: str, day: str) -> list:
    """The first saved answer for und's options of `day` from the pass that began at `at`."""
    names = sorted(f for f in folder.glob(f"{at:%H}*.gz") if f"{at:%H%M%S}" <= f.name[:6] <= f"{at + timedelta(seconds=90):%H%M%S}")
    for f in names:
        h, body = read(f)
        prm = h.get("params") or {}
        if h.get("path") == "/markets/options/chains" and prm.get("symbol") == und and prm.get("expiration") == day and h.get("status") == 200:
            body = body if body is not None else read(f.parent / h["same_as"])[1]
            got = (json.loads(body).get("options") or {}).get("option") or []
            return got if isinstance(got, list) else [got]
    return []


def my_call(f, k, s):
    """The undiscounted call with a whole log deviation s."""
    d = math.log(f / k) / s + s / 2
    nd = lambda x: 0.5 * math.erfc(-x / math.sqrt(2))
    return f * nd(d) - k * nd(d - s)


def my_quotes(options, f, df, t) -> list:
    """[(strike, volatility)] of the out-of-the-money options whose half spread is worth at most 5 points of volatility."""
    out = []
    for k, call, bid, ask, tq in sorted(options):
        if call != (k >= f):
            continue
        want = (bid + ask) / 2 / df + (0 if call else f - k)                 # the call it stands for (parity)
        lo, hi = 1e-4, 5.0
        for _ in range(100):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if my_call(f, k, mid * math.sqrt(tq)) < want else (lo, mid)
        per = (my_call(f, k, (lo + 1e-5) * math.sqrt(tq)) - my_call(f, k, (lo - 1e-5) * math.sqrt(tq))) / 2e-5 if lo > 2e-5 else 0
        if per > 0 and lo < 4.999 and (ask - bid) / 2 / df <= 0.05 * per:
            out.append((k, lo))
    return out


def my_vol(quotes, k) -> tuple:
    """The volatility on the line between the two quoted strikes around k, and those two."""
    a, b = max(x for x in quotes if x[0] <= k), min(x for x in quotes if x[0] >= k)
    return (a[1] if a[0] == b[0] else a[1] + (b[1] - a[1]) * (k - a[0]) / (b[0] - a[0])), a, b


def my_above(quotes, f, t, k):
    """The chance of a close above k as the fall of the call's price over a small step in the strike, the volatility going on along
    the least-squares line's slope; None past the quotes or with strikes too far apart."""
    lo, hi = [x[0] for x in quotes if x[0] < k], [x[0] for x in quotes if x[0] > k]
    if not lo or not hi:
        return None
    move = f * my_vol(quotes, f)[0] * math.sqrt(t)
    w = max([move / 2] + [k - lo[-2], hi[1] - k]) if len(lo) > 1 and len(hi) > 1 else math.inf
    if w > 1.5 * move:
        return None
    use = [(x - k, v) for x, v in quotes if abs(x - k) <= w]
    n, sx, sy = len(use), sum(x for x, _ in use), sum(v for _, v in use)
    slope = (n * sum(x * v for x, v in use) - sx * sy) / (n * sum(x * x for x, _ in use) - sx * sx)
    v0, e = my_vol(quotes, k)[0], k * 1e-6
    call = lambda x: my_call(f, x, (v0 + slope * (x - k)) * math.sqrt(t))
    return (call(k - e) - call(k + e)) / (2 * e)


def my_forward(mids, root, df, near) -> float:
    """The weighted median of K + (C - P)/DF over the strikes within 2%, by one over the squared spreads."""
    from gexsys.parity import quote_check                            # which quotes count (a list of limits, no arithmetic)
    legs = sorted((k + ((d["call"]["bid"] + d["call"]["ask"]) - (d["put"]["bid"] + d["put"]["ask"])) / 2 / df,
                   1 / ((d["call"]["ask"] - d["call"]["bid"]) ** 2 + (d["put"]["ask"] - d["put"]["bid"]) ** 2))
                  for k, d in mids.items() if "call" in d and "put" in d and abs(k / near - 1) <= 0.02
                  and all(quote_check(root, d[s].get("bid"), d[s].get("ask")) is None for s in ("call", "put")))
    half, acc = sum(w for _, w in legs) / 2, 0.0
    for v, w in legs:
        acc += w
        if acc >= half:
            return v
    return math.nan


# ---- "Closes beyond" without any volatility, and the day's clock: written by a second person from docs/METHODOLOGY.md 13 and v17's
# words, not from the code. Tolerances fixed 29 Dec 2026, before the first run on saved quotes.
#
# A call spread K1 / K2 pays 1 above K2, 0 below K1 per point between them: its undiscounted price over K2 - K1 is the average chance of
# a close above x for x from K1 to K2. A put spread says the same of a close below (put-call parity), so 1 less it. No volatility, no
# forward, no time left. What it may differ by from the card, in points of chance:
#   room   half the two legs' bid-ask widths over K2 - K1: every price inside both quotes stays within it
#   line   0.5 for the card's straight line through several quotes, as in LIMITS. The average over a stretch is not the chance in its middle,
#          so the card is averaged over the same stretch first (over_stretch). Until the repair of 29 Dec 2026 it was not, and an allowance
#          for the shape of the density (about 1 point) stood here instead; changed after that first run's results, before this one's
#   flat   0.1 for the discount of a few hours, 3e-5, and the prices' last digit
# A check whose tolerance comes to over 5 points says too little: it is counted apart, never as a match.
# Single checks cannot see a small lean, so the mean of (recount - card) over the chances from 5% to 95%, all passes of a market: at most
# 1 point, from 10 of them on (room is random in sign).
# LIMITS  no pair of strikes on one side of K may be tradable against the card: sold spreads above K cost at least the lower limit, bought
#         ones below K at most the upper; 0.5 of a point for the card's straight line through several quotes.
REACH, FLAT, SAYS, LEAN, LIMITS = 0.35, 0.001, 0.05, 0.01, 0.005


def two_sided(rows, root: str) -> dict:
    """{"call" / "put": {strike: (bid, ask)}} of one root's raw rows with an ask not under the bid."""
    out = {"call": {}, "put": {}}
    for o in rows:
        if o.get("root_symbol") == root and (o.get("ask") or 0) > 0 and (o.get("bid") or 0) <= o["ask"]:
            out[o["option_type"]][float(o["strike"])] = (o.get("bid") or 0.0, o["ask"])
    return out


def middle(q: dict) -> tuple:
    """(the price the close is centred on, one move), from the cheapest straddle: a normal's mean distance from its middle is 0.798 sigma."""
    mid = lambda s, k: sum(q[s][k]) / 2
    k = min((k for k in q["call"] if k in q["put"] and q["call"][k][0] > 0 and q["put"][k][0] > 0), key=lambda k: mid("call", k) + mid("put", k))
    c, p = mid("call", k), mid("put", k)
    return k + c - p, (c + p) * math.sqrt(math.pi / 2)


def at_strike(q: dict, k: float, move: float):
    """(chance of a close above the strike k, room, d) by the spread k - d / k + d, d the nearest to REACH of a move that both sides quote;
    of the call's and the put's the one with less room."""
    best = None
    for s, sign in (("call", 1), ("put", -1)):
        ks = {x for x, (b, _) in q[s].items() if b > 0}
        d = min((x - k for x in ks if 0.5 * REACH * move <= x - k <= 2 * REACH * move and 2 * k - x in ks),
                key=lambda d: abs(d - REACH * move), default=None)
        if d is None:
            continue
        (b1, a1), (b2, a2) = q[s][k - d], q[s][k + d]
        p = sign * ((a1 + b1) - (a2 + b2)) / 2 / (2 * d)
        got = (p if s == "call" else 1 - p, ((a1 - b1) + (a2 - b2)) / 2 / (2 * d), d)
        best = got if best is None or got[1] < best[1] else best
    return best


def by_spreads(q: dict, k: float, move: float):
    """(chance of a close above k, tolerance, [(share, from, to)] the stretches it is the average over): at the strikes on either side of k, and
    the line between them; None when no spread fits."""
    ks = sorted(set(q["call"]) | set(q["put"]))
    lo = next(((x, g) for x in reversed(ks) if k - REACH * move <= x <= k and (g := at_strike(q, x, move))), None)
    hi = next(((x, g) for x in ks if k <= x <= k + REACH * move and (g := at_strike(q, x, move))), None)
    if not lo or not hi:
        return None
    gap = hi[0] - lo[0]
    w = (k - lo[0]) / gap if gap else 0.0
    mix = lambda i: lo[1][i] * (1 - w) + hi[1][i] * w
    return mix(0), mix(1) + LIMITS + FLAT, [(q_, x - d, x + d) for q_, (x, (_, _, d)) in ((1 - w, lo), (w, hi)) if q_]


def over_stretch(chance, stretches):
    """The average of chance(x) over by_spreads' stretches (Simpson, eight steps); None where it has none."""
    out = 0.0
    for share, a, b in stretches:
        got = [chance(a + (b - a) * i / 8) for i in range(9)]
        if None in got:
            return None
        out += share * sum(x * y for x, y in zip(got, (1, 4, 2, 4, 2, 4, 2, 4, 1))) / 24
    return out


def limits(q: dict, k: float) -> tuple:
    """The least and the most chance of a close above k that no pair of quoted strikes can be traded against; k itself counts as a strike
    bid at nothing. Out-of-the-money options only (changed after the first runs, the tolerances were not): an in-the-money quote is a copy
    that can be off the rest: a call spread can say more at least than the put spread of the same strikes at most."""
    lo, hi, f = 0.0, 1.0, middle(q)[0]
    for s in ("call", "put"):
        near = sorted([(x, b, a) for x, (b, a) in q[s].items() if x != k and (x >= f) == (s == "call")]
                      + [(k, *(q[s].get(k, (0.0, math.inf)) if (k >= f) == (s == "call") else (0.0, math.inf)))])
        for i, (x1, b1, a1) in enumerate(near):
            for x2, b2, a2 in near[i + 1:]:
                least, most = ((b1 - a2) / (x2 - x1), (a1 - b2) / (x2 - x1)) if s == "call" else (1 - (a2 - b1) / (x2 - x1), 1 - (b2 - a1) / (x2 - x1))
                if x2 <= k:
                    hi = min(hi, most)
                elif x1 >= k:
                    lo = max(lo, least)
    return lo, hi


def by_adding_up(price: float, k: float, s: float, steps: int = 4000) -> float:
    """One volatility: the chance of a close above k as the lognormal density added up (Simpson) from k to 12 moves above the price."""
    a, b = math.log(k / price), 12 * s
    if a >= b:
        return 0.0
    a = max(a, -12 * s)
    f = lambda x: math.exp(-((x + s * s / 2) / s) ** 2 / 2) / (s * math.sqrt(2 * math.pi))
    h = (b - a) / steps
    return h / 3 * (f(a) + f(b) + sum((4 if i % 2 else 2) * f(a + i * h) for i in range(1, steps)))


def saved_pass(root: Path, m: str, und: str, day: str, at: str, tmp: Path):
    """The levels' pass that began at or after `at` ET of a finished day, rebuilt by the app from its saved answers: (why.Pass, its start).
    Only the answers of its neighbourhood are copied out: reading the whole day takes minutes."""
    import gzip
    import shutil
    from gexsys import why
    from gexsys.providers.tradier_replay import load
    from tools.verify_bands import run_pass
    src, out = root / "tradier_raw" / und / day.replace("-", ""), tmp / f"{m}{at}"
    if not src.is_dir():
        return None
    out.mkdir()
    t = datetime.fromisoformat(f"{day}T{at[:2]}:{at[2:]}")
    a, z = f"{t - timedelta(minutes=6):%H%M%S}", f"{t + timedelta(minutes=2):%H%M%S}"
    files = sorted((e.name, e.stat().st_size) for e in os.scandir(src) if e.name.endswith(".gz") and e.name[:6] <= z)
    lists = [x for x, size in files if x[:6] < a and 380 <= size <= 520][-400:]          # the lists of expiries, asked a few times a day
    for x in lists + [x for x, _ in files if x[:6] >= a]:
        shutil.copy(src / x, out / x)
        ref = json.loads(gzip.decompress((out / x).read_bytes()).partition(b"\n")[0]).get("same_as")
        if ref and not (out / ref).exists():
            shutil.copy(src / ref, out / ref)
    calls, starts = load(out)
    starts = sorted(x for x, s in starts if s.split(",")[0] == und)
    t0 = next((x for x in starts if x >= t.replace(tzinfo=NY)), None)
    if t0 is None:
        return None
    res, snap, cfg, summary, *_ = run_pass(m, calls, starts, t0, t0, out / "snapshots")
    return why.Pass(summary["asof"], res.spot, res.rows, snap, cfg, None, {}), t0


def day_steps(bars, day: str):
    """v17 "day.clock": ([price at the 79 five-minute boundaries], [each slot's part of the session's squared log returns], their sum), or
    None for a session left out."""
    from gexsys import marketcal                                     # the calendar only
    d = date.fromisoformat(day)
    op, cl = marketcal.rth_open_dt(d).timestamp(), marketcal.rth_close_dt(d).timestamp()
    if cl - op != 78 * 300:
        return None
    inside = sorted(x for x in bars if op <= x[0] < cl)
    px = [next((x[1] for x in inside if x[0] == op), None)]
    for i in range(1, 79):
        ended = [x for x in inside if op + 300 * (i - 1) <= x[0] + 60 <= op + 300 * i]
        px.append(ended[-1][4] if ended else None)
    if px[0] is None or px[78] is None or px.count(None) > 4:
        return None
    sq, have = [0.0] * 78, [i for i, p in enumerate(px) if p is not None]
    for i, j in zip(have, have[1:]):
        for k in range(i, j):
            sq[k] = math.log(px[j] / px[i]) ** 2 / (j - i)
    return px, [x / sum(sq) for x in sq], sum(sq)


def day_scores(day: str, all_steps: dict, rows, bars):
    """v17 "day.clock_test": (x, y) of one market's session, or None when it does not count."""
    from gexsys import marketcal
    mine, before = all_steps.get(day), [all_steps[d][1] for d in sorted(all_steps) if d < day and all_steps[d]][-60:]
    if not mine or len(before) < 10:
        return None
    op, cl = (f(date.fromisoformat(day)).timestamp() for f in (marketcal.rth_open_dt, marketcal.rth_close_dt))
    calc = {datetime.fromisoformat(r["slot"]).timestamp(): r["calc"] for r in rows if r.get("calc")}
    v, end, xs, brier = math.sqrt(mine[2]), mine[0][78], [], []
    phi = lambda x: 0.5 * math.erfc(-x / math.sqrt(2))
    for t in [op + 900] + [op + 1800 * k for k in range(1, 13)]:
        done = round((t - op) / 300)
        left = {"even": (cl - t) / (cl - op), "own": 1 - sum(sum(x[:done]) for x in before) / len(before)}
        ended = [x for x in bars if x[0] + 60 <= t and t - x[0] - 60 <= 300]
        if not ended:
            continue
        S = max(ended)[4]
        L = {k: -math.log(v * math.sqrt(w)) - (math.log(end / S) / (v * math.sqrt(w))) ** 2 / 2 for k, w in left.items()}
        xs.append(L["own"] - L["even"])
        c = calc.get(t) or {}
        em, ref = (c.get("em") or {}).get("daily_points"), c.get("ref")
        after = [x for x in bars if t <= x[0] < cl]
        if not em or not ref or not after:
            continue
        lo, hi, prices = min([S] + [x[3] for x in after]), max([S] + [x[2] for x in after]), []
        for nm in ("zero_gamma", "call_wall", "put_wall", "abs_gamma"):
            H = next((x["index"] for x in c.get("levels") or [] if x.get("name") == nm and (x.get("index") or 0) > 0), None)
            if H is None or H == S or H in prices:
                continue
            prices.append(H)
            p = {}
            for k, w in left.items():
                s, up = 0.78 * em / ref * math.sqrt(w), 1 if H > S else -1
                z = up * math.log(H / S)
                p[k] = min(1.0, phi((-z - up * s * s / 2) / s) + S / H * phi((-z + up * s * s / 2) / s))
            brier.append((p["own"] - (lo <= H <= hi)) ** 2 - (p["even"] - (lo <= H <= hi)) ** 2)
    return (sum(xs) / len(xs), sum(brier) / len(brier)) if xs and brier else None


def close_scores(rows, close: float):
    """v17 "odds.close_test": x of one market's session, or None with fewer than 4 hours that hold a chance."""
    diff, hours = [], 0
    for r in rows:
        seen = {}
        if r.get("formula") != 1:                                            # another formula's chances: another test
            continue
        for x in r["levels"]:
            if x["p"] is not None:
                seen.setdefault(x["price"], x)
        hours += bool(seen)
        for k, x in seen.items():
            y = close > k if x["side"] == "above" else close < k
            diff.append((x["p"] - y) ** 2 - (x["flat"] - y) ** 2)
    return sum(diff) / len(diff) if hours >= 4 else None


def my_range(xs, share: float) -> tuple:
    """The range of the mean over whole sessions drawn with replacement, 10,000 draws of this file's own."""
    import random
    r = random.Random(7)
    got = sorted(sum(r.choice(xs) for _ in xs) / len(xs) for _ in range(10000))
    return got[int(10000 * (1 - share) / 2)], got[int(10000 * (1 + share) / 2)]


def main() -> int:
    from gexsys import marketcal                                     # the calendar only: which days trade
    from gexsys.quant import close_odds as close_mod, trials
    from gexsys.bias import rest_of_day
    from gexsys.quant import desk, garch, odds
    from gexpro.quant import read_sessions
    b = base()
    asked = [x for x in sys.argv[1:] if not x.startswith("--")]
    q = Path(asked[0]) if asked else b / "quant"                         # optional: another Quant folder (records stay the app's)
    if not (q / "contract-bars-NQ.json").exists():
        print("SKIP no saved Quant files on this PC yet")
        return 0
    bad, n = [], 0

    def check(name, mine, claim, tol=TOL):
        nonlocal n
        n += 1
        if not same(mine, claim, tol):
            bad.append(f"{name}: independent {mine} vs tab {claim}")

    # golden
    check("5.1 1% daily = 15.87% a year", round(0.01 * math.sqrt(252) * 100, 2), 15.87)
    for k, v in ((1, 0.6826894921370859), (2, 0.9544997361036416), (3, 0.9973002039367398)):
        check(f"normal within {k} sigma", math.erf(k / math.sqrt(2)), v)
    hist = {s: [(d[0], d[4]) for d in json.loads((q / f"history-{s}.json").read_text())["days"]]
            for s in ("NDX", "SPX", "VIX") if (q / f"history-{s}.json").exists()}
    now = datetime.now(NY)
    for m, sym in (("NQ", "NDX"), ("ES", "SPX")):
        bars = json.loads((q / f"contract-bars-{m}.json").read_text())
        registered, _ = read_sessions([b / "trackrecord-smile", b / "trackrecord-occ"], m)      # the bias test's own record
        sessions, tab = same_moment(lambda: my_ledger(b, m, marketcal.is_trading_day), lambda: tab_ledger(b, m))
        check(f"{m} plans", len(sessions), len(tab))
        for x, y in zip(sessions, tab):
            named = (x["session"], x["source"]) == (y["session"], y["source"])
            check(f"{m} {x['session']} the same plan ({x['source']} vs {y['session']} {y['source']})", 1, int(named))
            for k in ("ref", "em", "zg", "cw", "pw", "ag", "net"):
                check(f"{m} {x['session']} {k}", x["plan"].get(k), y["plan"].get(k))
            for k in ("high", "low", "close"):
                check(f"{m} {x['session']} {k}", (x["outcome"] or {}).get(k), (y["outcome"] or {}).get(k))
        fit = None
        if sym in hist and len(hist[sym]) > 501:
            use = hist[sym][-(desk.GARCH_N + 1):]
            rr = [math.log(y[1] / x[1]) for x, y in zip(use, use[1:])]
            fit = garch.fit(rr)
            fit.update(symbol=sym, asof=use[-1][0], close=use[-1][1])
        v = desk.vol_desk(sessions, bars, now, None, fit, fit.get("close") if fit else None,
                          hist.get("VIX", []), hist.get("SPX", []))
        # which sessions count: the plan's move and the bars both cover them whole (the hours read out of the move by this file)
        whole, short = [], 0
        for s in sessions:
            p = s["plan"]
            if not (p.get("em") and p.get("ref")) or now.timestamp() < close_of(p["session"]):
                continue
            before = date.fromisoformat(p["session"]) - timedelta(days=1)
            while not marketcal.is_trading_day(before):
                before -= timedelta(days=1)
            start, end = close_of(before.isoformat()), close_of(p["session"])
            r = my_returns(bars, start, end)[1]
            traded = sum(marketcal.session_state(datetime.fromtimestamp(t, NY)) in ("RTH", "ETH") for t in range(int(start), int(end), 300))
            if len(r) < 0.8 * traded:
                continue
            hours = 365 * 24 * (p["em"] / p["ref"] / p["em_iv"]) ** 2 if p.get("em_iv") else 0
            if p.get("em_def") == "close_v1" or hours >= 20:
                whole.append((p["session"], p["em"] - p["ref"] * math.sqrt(sum(x * x for x in r))))
            else:
                short += 1
        check(f"{m} sessions counted", len(whole), v["n"])
        check(f"{m} plans left out", short, v["left_out"])
        check(f"{m} the listed sessions are the last ten", 1, int([w["session"] for w in v["windows"]] == sorted(d for d, _ in whole)[-10:]))
        if whole:
            check(f"{m} mean implied - realized", sum(d for _, d in whole) / len(whole), v["mean_diff"])
            check(f"{m} priced wider", sum(d > 0 for _, d in whole), v["implied_wider"])
        # windows
        for w in v["windows"]:
            p = next(s["plan"] for s in sessions if s["plan"]["session"] == w["session"])
            before = date.fromisoformat(p["session"]) - timedelta(days=1)        # the last trading day before it
            while not marketcal.is_trading_day(before):
                before -= timedelta(days=1)
            start, end = close_of(before.isoformat()), close_of(p["session"])      # the session em prices: close to close
            cl, r = my_returns(bars, start, end)
            rv = p["ref"] * math.sqrt(sum(x * x for x in r))
            pk = p["ref"] * math.sqrt(sum(math.log(h / l) ** 2 for _, _, h, l in cl[1:]) / (4 * math.log(2)))
            check(f"{m} {w['session']} realized", rv, w["realized"])
            check(f"{m} {w['session']} parkinson", pk, w["parkinson"])
            check(f"{m} {w['session']} implied - realized", p["em"] - rv, w["diff"])
            if p.get("net") is not None:
                check(f"{m} {w['session']} gamma P&L", 50 * p["net"] * ((rv / p["ref"]) ** 2 - (p["em"] / p["ref"]) ** 2), w["gamma_pnl"], 1e-9)
        # the running row, charged for its time
        w = v["live"]
        if w and w["net"] is not None:
            p = next(s["plan"] for s in sessions if s["plan"]["session"] == w["session"])
            before = date.fromisoformat(p["session"]) - timedelta(days=1)
            while not marketcal.is_trading_day(before):
                before -= timedelta(days=1)
            start = close_of(before.isoformat())
            gone = [t + 300 <= now.timestamp() for t in range(int(start), int(close_of(p["session"])), 300)
                     if marketcal.session_state(datetime.fromtimestamp(t, NY)) in ("RTH", "ETH")]
            var = sum(x * x for x in my_returns(bars, start, now.timestamp())[1])
            check(f"{m} {w['session']} gamma P&L so far", 50 * p["net"] * (var - sum(gone) / len(gone) * (p["em"] / p["ref"]) ** 2), w["gamma_pnl"], 1e-9)
        # garch: the likelihood at the fitted point, by this file's own formula, and no better neighbour
        if fit and fit.get("status") == "ok":
            mu = sum(rr) / len(rr)
            eps = [x - mu for x in rr]

            def ll(w, a, be, nu):
                h, tot, prev = sum(e * e for e in eps) / len(eps), 0.0, None
                c = math.lgamma((nu + 1) / 2) - math.lgamma(nu / 2) - 0.5 * math.log(math.pi * (nu - 2))
                for e in eps:
                    if prev is not None:
                        h = w + a * prev * prev + be * h
                    tot += c - 0.5 * math.log(h) - (nu + 1) / 2 * math.log(1 + e * e / (h * (nu - 2)))
                    prev = e
                return tot
            at = ll(fit["omega"], fit["alpha"], fit["beta"], fit["nu"])
            check(f"{m} garch log-likelihood", at, fit["ll"], TOL_LL)
            for k, d in (("alpha", 0.005), ("beta", 0.005), ("nu", 0.25)):
                for s in (-1, 1):
                    pp = {x: fit[x] for x in ("omega", "alpha", "beta", "nu")}
                    pp[k] += s * d
                    if pp["alpha"] + pp["beta"] < 1 and pp["nu"] > 2:
                        n += 1
                        if ll(pp["omega"], pp["alpha"], pp["beta"], pp["nu"]) > at + 1e-9:
                            bad.append(f"{m} garch: moving {k} by {s * d} raises the likelihood (not the maximum)")
        # vrp
        if v["vrp"].get("status") == "ok":
            spx, vix = hist["SPX"], hist["VIX"]
            pos = {d: i for i, (d, _) in enumerate(spx)}
            rows = []
            for d, x in vix:
                i = pos.get(d)
                if i is not None and i + 21 < len(spx):
                    seg = [math.log(spx[j + 1][1] / spx[j][1]) for j in range(i, i + 21)]
                    rows.append(x - 100 * math.sqrt(252 * sum(y * y for y in seg) / 21))
            rows = rows[-504:]
            check(f"{m} VIX premium mean", sum(rows) / len(rows), v["vrp"]["mean"])
        # level odds: the plan's chance of each level by this file's own first passage, and the record's counts
        lo = odds.level_odds(sessions, now, None, None)
        if lo.get("status") == "ok":
            pl = next(s["plan"] for s in sessions if s["plan"]["session"] == lo["session"])
            phi = lambda x: 0.5 * math.erfc(-x / math.sqrt(2))
            sd = (0.78 if pl.get("em_def") == "close_v1" else 1) * pl["em"] / pl["ref"]      # the session's part of a close-to-close move
            for lv in lo["levels"]:
                x = math.log(lv["price"] / pl["ref"])          # GBM with zero price drift: reflection with the factor S/H
                up = x > 0
                mine = (phi((-x - sd * sd / 2) / sd) + pl["ref"] / lv["price"] * phi((-x + sd * sd / 2) / sd)) if up \
                    else (phi((x + sd * sd / 2) / sd) + pl["ref"] / lv["price"] * phi((x - sd * sd / 2) / sd))
                check(f"{m} {lo['session']} {lv['key']} plan touch chance", mine, lv["p_plan"])
            if lo["first_hit"]:
                from tools import first_walk
                first_walk.recount(check, f"{m} {lo['session']}", lo["first_hit"], pl["ref"], {x["key"]: x["price"] for x in lo["levels"]}, sd)
            tally = {}
            for s in sessions:
                o, p = s.get("outcome") or {}, s["plan"]
                if s["plan"]["session"] >= lo["session"] or not (o.get("high") and o.get("low") and o.get("close")):
                    continue
                for key, pk in (("ZG", "zg"), ("CW", "cw"), ("PW", "pw"), ("Ab1", "ag")):
                    L = p.get(pk)
                    if not L or L == p["ref"]:
                        continue
                    t = tally.setdefault(key, [0, 0, 0])
                    t[0] += 1
                    if min(p["ref"], o["low"]) <= L <= max(p["ref"], o["high"]):
                        t[1] += 1
                        t[2] += (o["close"] > L) == (p["ref"] > L)
            for key, (n_, k_, h_) in tally.items():
                r = lo["record"]["types"][key]
                check(f"{m} record {key} n", n_, r["n"])
                check(f"{m} record {key} touched", k_, r["touched"])
                check(f"{m} record {key} held", h_, r["held"])
            # live: the newest quoted calculation of that session in cash hours, read a minute later
            day = lo["session"]
            op, cl = (f(datetime.fromisoformat(day).date()) for f in (marketcal.rth_open_dt, marketcal.rth_close_dt))
            for f in sorted((b / "snapshots" / f"{m}-TRADIER" / day.replace("-", "")).glob("*.json"), reverse=True):
                if f.name.endswith(".chain.json"):
                    continue
                s = json.loads(f.read_text(encoding="utf-8"))
                x, at = s.get("expected_move") or {}, datetime.fromisoformat(s["asof"])
                if not (op <= at < cl - timedelta(minutes=10) and x.get("expiration") == day and x.get("atm_iv") and not s.get("backup")):
                    continue
                t, S_ = at + timedelta(minutes=1), s["ref_price"]
                live = odds.level_odds([dict(ss, outcome=None) for ss in sessions if ss["plan"]["session"] == day], t,
                                       {"price": S_, "asof": s["asof"]}, None,
                                       {"points": rest_of_day(s, at.astimezone(NY).date()), "price": S_, "asof": s["asof"]})
                sd = x["atm_iv"] * math.sqrt(((cl - t).total_seconds() / (365 * 86400)))
                check(f"{m} {day} live move", sd, live["s"], 1e-6)          # the years left are to the option's own expiry second
                for lv in live["levels"]:
                    u = math.log(lv["price"] / S_)
                    g = 1 if u > 0 else -1
                    mine = phi((-g * u - g * sd * sd / 2) / sd) + S_ / lv["price"] * phi((-g * u + g * sd * sd / 2) / sd)
                    if not lv["touched"]:
                        check(f"{m} {day} {lv['key']} live touch chance", mine, lv["p"], 1e-6)
                break
        # edge lab: the bias row's counts and its 95% Wilson interval by hand
        hits = [s["outcome"]["bias_hit"] for s in registered if (s.get("outcome") or {}).get("bias_hit") is not None]
        k_, n_ = sum(map(bool, hits)), len(hits)
        from gexsys.quant import edge as edge_mod
        from gexpro import rules
        row = edge_mod.bias_row(registered, json.loads((ROOT / "studies" / "quant" / "v3.json").read_text())["edge"]["bias"], rules.tries())
        check(f"{m} bias n", n_, row["n"])
        check(f"{m} bias hits", k_, row["k"])
        if n_:
            z = 1.959963984540054
            ph = k_ / n_
            mid = (ph + z * z / (2 * n_)) / (1 + z * z / n_)
            half = z * math.sqrt(ph * (1 - ph) / n_ + z * z / (4 * n_ * n_)) / (1 + z * z / n_)
            check(f"{m} bias Wilson low", max(0.0, mid - half), row["ci"][0])
            check(f"{m} bias Wilson high", min(1.0, mid + half), row["ci"][1])
        # regime: given the fitted parameters, the filtered chance of stormy at the last bar, by this file's own loop
        if bars:
            from gexsys.quant import regime as reg_mod
            got = reg_mod.regime(bars)
            if got.get("status") == "ok":
                P_ = got["params"]
                cl_ = sorted((b_[0] + 300, float(b_[4])) for b_ in bars)
                begin = reg_mod.marketcal.globex_day(__import__("datetime").date.fromisoformat(got["train"]["first"]))[0].timestamp()
                f_, first_ = None, True
                for (t0, c0), (t1, c1) in zip(cl_, cl_[1:]):
                    if t1 <= begin or reg_mod.session_of(t1) is None or c0 <= 0 or c1 <= 0:
                        continue
                    r_ = None if t1 - t0 > 300 and across_a_roll(t0, t1) else math.log(c1 / c0)
                    k_ = max(1, round((t1 - t0) / 300))
                    if first_:
                        pr = list(P_["pi0"])
                        first_ = False
                    else:
                        M_ = P_["A"]
                        for _ in range(min(k_, 288) - 1):
                            M_ = [[sum(M_[i][q] * P_["A"][q][j] for q in range(2)) for j in range(2)] for i in range(2)]
                        pr = [f_[0] * M_[0][0] + f_[1] * M_[1][0], f_[0] * M_[0][1] + f_[1] * M_[1][1]]
                    if r_ is None:                                   # the price gap between two contracts: nothing seen
                        f_ = pr
                        continue
                    dens = [math.exp(-0.5 * ((r_ - P_["mu"][j]) / P_["sd"][j]) ** 2) / P_["sd"][j] for j in range(2)]
                    j_ = [pr[0] * dens[0], pr[1] * dens[1]]
                    f_ = [j_[0] / sum(j_), j_[1] / sum(j_)]
                check(f"{m} regime P(stormy) now", f_[1], got["now"]["p_stormy"])
    # the NDX-SPX pair: two closed-form regressions (2 x 2 normal equations) by this file's own code
    if "NDX" in hist and "SPX" in hist:
        from gexsys.quant import strategies as strat_mod
        A_, B_ = dict(hist["NDX"]), dict(hist["SPX"])
        days_ = sorted(set(A_) & set(B_))[-504:]
        y_ = [math.log(A_[d]) for d in days_]
        x_ = [math.log(B_[d]) for d in days_]
        n_ = len(days_)
        mx, my = sum(x_) / n_, sum(y_) / n_
        bb = sum((u - mx) * (v - my) for u, v in zip(x_, y_)) / sum((u - mx) ** 2 for u in x_)
        e_ = [v - (my - bb * mx) - bb * u for u, v in zip(x_, y_)]
        de_ = [e_[i] - e_[i - 1] for i in range(1, n_)]
        Y, X1, X2 = de_[1:], e_[1:-1], de_[:-1]
        s11, s12, s22 = sum(v * v for v in X1), sum(u * v for u, v in zip(X1, X2)), sum(v * v for v in X2)
        s1y, s2y = sum(u * v for u, v in zip(X1, Y)), sum(u * v for u, v in zip(X2, Y))
        det = s11 * s22 - s12 * s12
        lam_ = (s22 * s1y - s12 * s2y) / det
        ph_ = (s11 * s2y - s12 * s1y) / det
        rss = sum((v - lam_ * a - ph_ * c) ** 2 for v, a, c in zip(Y, X1, X2))
        t_ = lam_ / math.sqrt(rss / (len(Y) - 2) * s22 / det)
        got = strat_mod.engle_granger(hist["NDX"], hist["SPX"])
        check("pair beta", bb, got["beta"])
        check("pair ADF t", t_, got["t"])
    # the Options panel, from the newest saved Tradier chain pass (data access only: options.newest_chain)
    from gexsys.quant import options as opt_mod
    from gexsys.providers.common import risk_free_rate
    from gexsys.parity import quote_check

    def b76(f, k, t, df, v, call):
        d1 = (math.log(f / k) + v * v * t / 2) / (v * math.sqrt(t))
        nd = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))
        return df * (f * nd(d1) - k * nd(d1 - v * math.sqrt(t))) if call else df * (k * nd(v * math.sqrt(t) - d1) - f * nd(-d1))

    def my_iv(price, f, k, t, df, call):
        lo, hi = 1e-4, 5.0
        for _ in range(200):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if b76(f, k, t, df, mid, call) < price else (lo, mid)
        return (lo + hi) / 2
    for und in ("NDX", "SPX"):
        c_ = opt_mod.newest_chain(b / "tradier_raw", und)
        if not c_:
            continue
        P_ = opt_mod.panel(c_["chains"], c_["expiration"], c_["spot"], c_["spot_at"], und, risk_free_rate())
        if P_["status"] != "ok":
            continue
        F_, D_, T_, root_ = P_["forward"], P_["df"], P_["t_years"], P_["root"]
        mids = {}
        for o in c_["chains"][P_["expiry"]]:
            if o.get("root_symbol") == root_ and o.get("bid") and o.get("ask"):
                mids.setdefault(float(o["strike"]), {})[o["option_type"]] = o
        for r_ in P_["rows"]:
            cc, pp = mids[r_["strike"]]["call"], mids[r_["strike"]]["put"]
            m_c, m_p = (cc["bid"] + cc["ask"]) / 2, (pp["bid"] + pp["ask"]) / 2
            side = r_["side"] == "call"
            check(f"{und} {r_['strike']:.0f} IV", my_iv(m_c if side else m_p, F_, r_["strike"], T_, D_, side), r_["iv"], 1e-6)
            check(f"{und} {r_['strike']:.0f} parity gap", (m_c - m_p) - D_ * (F_ - r_["strike"]), r_["parity_gap"])
            check(f"{und} {r_['strike']:.0f} parity bound", (cc["ask"] - cc["bid"] + pp["ask"] - pp["bid"]) / 2, r_["parity_bound"])
        if P_["forward_method"] == "median":
            check(f"{und} DF from the rate", math.exp(-P_["rate"] * T_), D_)
            legs = [(k, d) for k, d in mids.items() if "call" in d and "put" in d and abs(k / F_ - 1) <= 0.02 + 1e-12
                    and quote_check(root_, d["call"]["bid"], d["call"]["ask"]) is None
                    and quote_check(root_, d["put"]["bid"], d["put"]["ask"]) is None]
            vw = sorted((k + ((d["call"]["bid"] + d["call"]["ask"]) / 2 - (d["put"]["bid"] + d["put"]["ask"]) / 2) / D_,
                         1 / ((d["call"]["ask"] - d["call"]["bid"]) ** 2 + (d["put"]["ask"] - d["put"]["bid"]) ** 2)) for k, d in legs)
            half, acc, med = sum(w for _, w in vw) / 2, 0.0, None
            for i, (v, w) in enumerate(vw):
                acc += w
                if abs(acc - half) <= 1e-12 * 2 * half and i + 1 < len(vw):
                    med = (v + vw[i + 1][0]) / 2
                    break
                if acc > half:
                    med = v
                    break
            check(f"{und} forward (weighted median)", med, F_)
        A_ = P_["atm"]
        K_, v_ = A_["strike"], A_["iv"]
        S_ = lambda f, t, s=v_: b76(f, K_, t, D_, s, True) + b76(f, K_, t, D_, s, False)
        check(f"{und} straddle", 100 * S_(F_, T_), A_["price"])
        h_ = F_ * 1e-5
        check(f"{und} delta", 100 * (S_(F_ + h_, T_) - S_(F_ - h_, T_)) / (2 * h_), A_["delta"], 1e-6)
        check(f"{und} gamma", 100 * (S_(F_ + h_, T_) - 2 * S_(F_, T_) + S_(F_ - h_, T_)) / h_ ** 2, A_["gamma"], 1e-4)
        check(f"{und} theta", 100 * (S_(F_, T_ - 1 / 365) - S_(F_, T_)), A_["theta"])
        check(f"{und} vega", 100 * (S_(F_, T_, v_ + 0.005) - S_(F_, T_, v_ - 0.005)), A_["vega"])
        dF_ = F_ * v_ * math.sqrt(1 / 365)
        for nm, sg in (("up", 1), ("down", -1)):
            check(f"{und} Taylor {nm}", A_["delta"] * sg * dF_ + A_["gamma"] * dF_ ** 2 / 2 + A_["theta"], P_["taylor"][nm]["taylor"])
            check(f"{und} repricing {nm}", 100 * (S_(F_ + sg * dF_, T_ - 1 / 365) - S_(F_, T_)), P_["taylor"][nm]["exact"])
        # closes beyond: seven strikes across two moves of this chain's forward
        quoted = [(k, s == "call", o["bid"], o["ask"], T_) for k, d in mids.items() for s, o in d.items() if o["ask"] > o["bid"] > 0]
        curve_, near_ = close_mod.curve(quoted, F_, D_, T_), my_quotes(quoted, F_, D_, T_)
        for z_ in (-2, -1, -0.5, 0.1, 0.5, 1, 2) if curve_ else ():
            K_ = F_ * math.exp(z_ * my_vol(near_, F_)[0] * math.sqrt(T_))
            got_, mine = close_mod._above(curve_, K_)[0], my_above(near_, F_, T_, K_)
            if got_ is not None or mine is not None:
                check(f"{und} close above {K_:.0f}", mine, got_, 1e-6)
        if curve_:
            K_ = F_ * 1.2
            check(f"{und} the most the asks allow above {K_:.0f}", min(a_ / D_ / (K_ - k) for k, c, _, a_, _ in quoted if c and k >= F_ and k in dict(near_)), close_mod.most(curve_, K_))
    # closes beyond against the prices of the spreads themselves (the tolerances are written above two_sided)
    from gexsys.providers import tradier_raw
    leans, tally = {"NQ": [], "ES": []}, {"by a spread": 0, "too wide to say": 0, "within the limits": 0, "largest gap": 0.0, "none on the card": 0}

    def beside(m, name, raw, move, k, above, chance):
        """above: the card's chance at k; chance(x): the same way of working it out at any price x."""
        got, exact = by_spreads(raw, k, move), above
        mean = over_stretch(chance, got[2]) if got else None
        if mean is None:
            got = None
        else:
            above += mean - chance(k)                                        # the card over the spread's own stretch
        if "--show" in sys.argv:                                             # every comparison, on this PC's screen only
            lo, hi = limits(raw, k)
            print(f"{m} {name} {k:.2f}: card {exact:.4f}, over the stretch {above:.4f}, spread {got[0]:.4f} within {got[1]:.4f}, " if got else f"{m} {name} {k:.2f}: card {exact:.4f}, no spread, ",
                  f"limits {lo:.4f} to {hi:.4f}, one volatility {by_adding_up(middle(raw)[0], k, move / middle(raw)[0]):.4f}", sep="")
        if got is None or got[1] > SAYS:
            tally["too wide to say"] += 1
        else:
            check(f"{m} {name} close above {k:.2f} by a spread {got[0]:.4f}, card {above:.4f}, within {got[1]:.4f}", abs(got[0] - above) <= got[1], True)
            tally["by a spread"] += 1
            tally["largest gap"] = max(tally["largest gap"], abs(got[0] - above))
            if SAYS <= above <= 1 - SAYS:
                leans[m].append(got[0] - above)
        lo, hi = limits(raw, k)
        if lo <= hi:                                                         # quotes that contradict each other limit nothing
            check(f"{m} {name} close above {k:.2f}: card {exact:.4f} in {lo:.4f} to {hi:.4f}", lo - LIMITS <= exact <= hi + LIMITS, True)
            tally["within the limits"] += 1

    import tempfile
    given = next((x[7:].split(",") for x in sys.argv if x.startswith("--days=")), None)         # e.g. --days=2026-12-23,2026-12-28
    folder_ = b / "tradier_raw" / "NDX"
    past = sorted(f"{x.name[:4]}-{x.name[4:6]}-{x.name[6:]}" for x in folder_.iterdir() if x.name.isdigit()) if folder_.is_dir() else []
    past = [x for x in past if marketcal.is_trading_day(date.fromisoformat(x)) and close_of(x) + 1800 < now.timestamp()][-1:]
    for m, und, root_ in (("NQ", "NDX", "NDXP"), ("ES", "SPX", "SPXW")):
        for day_ in given or past:
            for at_ in ("1000", "1130", "1300", "1430", "1530") if given else ("1030", "1245", "1500"):
                with tempfile.TemporaryDirectory(prefix="verify_quant_") as tmp:
                    got = saved_pass(b, m, und, day_, at_, Path(tmp))
                if got is None or got[1].timestamp() > close_of(day_):
                    print(f"no saved pass: {m} {day_} {at_} ET")
                    continue
                p_, t0 = got
                raw_ = two_sided(raw_chain(tradier_raw.read, b / "tradier_raw" / und / day_.replace("-", ""), t0.astimezone(NY), und, day_), root_)
                f_, move = middle(raw_)
                curve_ = close_mod.of_pass(p_, marketcal.rth_close_dt(date.fromisoformat(day_)))
                name = f"{day_} {at_}"
                check(f"{m} {name} has a curve", curve_ is not None, True)
                if curve_ is None:
                    continue
                chance_ = lambda x, c=curve_: close_mod._above(c, x)[0]
                for z_ in (-2.5, -2, -1.5, -1, -0.6, -0.3, 0.05, 0.3, 0.6, 1, 1.5, 2, 2.5):
                    K_ = round(f_ + z_ * move, 2)
                    a_ = close_mod.above(curve_, K_)[0]
                    if a_ is None:
                        tally["none on the card"] += 1
                    else:
                        beside(m, name, raw_, move, K_, a_, chance_)
                # the plan's own levels, through the card's last step: the side, the bound and the chance with one volatility
                plan = next((x["plan"] for x in my_ledger(b, m, marketcal.is_trading_day) if x["session"] == day_), None)
                at_plan = {k: plan[k] for k in ("zg", "cw", "pw", "ag") if plan.get(k)} if plan else {}
                s_ = move / f_
                o_ = close_mod.add({"status": "ok", "mode": "live", "session": day_, "ref": plan["ref"] if plan else f_, "price": f_, "s": s_,
                                    "levels": [{"key": k, "price": v} for k, v in at_plan.items()]}, p_, t0)
                for x in o_["levels"]:
                    k, c_ = x["price"], x["close"]
                    up = k > plan["ref"]
                    check(f"{m} {name} {x['key']} side", c_["side"] == ("above" if up else "below"), True)
                    one = by_adding_up(f_, k, s_)
                    check(f"{m} {name} {x['key']} one volatility", one if up else 1 - one, c_["flat"], 1e-7)
                    if c_["p"] is not None:
                        beside(m, f"{name} {x['key']}", raw_, move, k, c_["p"] if up else 1 - c_["p"], chance_)
                    else:
                        tally["none on the card"] += 1
                        lo, hi = limits(raw_, k) if up else tuple(1 - y for y in reversed(limits(raw_, k)))
                        check(f"{m} {name} {x['key']} no number: a reason or a bound", bool(c_["why"] or c_["under"] or c_["over"]), True)
                        check(f"{m} {name} {x['key']} under 1% as the quotes have it", not c_["under"] or hi <= 0.01, True)
                        check(f"{m} {name} {x['key']} over 99% as the quotes have it", not c_["over"] or lo >= 0.99, True)
    # closes beyond: the hours kept for the test on the newest session, from the raw answer of the same pass
    kept_rows = {}
    for m, und, root_ in (("NQ", "NDX", "NDXP"), ("ES", "SPX", "SPXW")):
        for r_ in read_lines(b / "registered" / "close_odds_v17" / f"{m}.jsonl"):
            kept_rows.setdefault(m, {}).setdefault(r_["session"], []).append(r_)
        for r_ in kept_rows[m][max(kept_rows[m])] if m in kept_rows else ():
            at_ = datetime.fromisoformat(r_["asof"]).astimezone(NY)
            check(f"{m} {r_['slot'][:16]} quotes and index price of the hour or later", min(at_, datetime.fromisoformat(r_["price_asof"])) >= datetime.fromisoformat(r_["slot"]), True)
            rows_ = raw_chain(tradier_raw.read, b / "tradier_raw" / und / f"{at_:%Y%m%d}", at_, und, r_["session"])
            if not rows_:
                continue                                                     # its raw answer is not on this PC
            T_ = (close_of(r_["session"]) - at_.timestamp()) / (365 * 86400)
            D_ = math.exp(-0.04 * T_)                                        # hours: the rate moves the forward by less than its tolerance
            mids = {}
            for o in rows_:
                if o.get("root_symbol") == root_:
                    mids.setdefault(float(o["strike"]), {})[o["option_type"]] = o
            F_ = my_forward(mids, root_, D_, r_["forward"])
            check(f"{m} {r_['slot'][:16]} forward", abs(F_ - r_["forward"]) <= 0.02, True)
            quoted = [(k, s == "call", o.get("bid"), o.get("ask"), T_) for k, d in mids.items() for s, o in d.items() if (o.get("ask") or 0) > (o.get("bid") or 0) > 0]
            near_ = my_quotes(quoted, F_, D_, T_)
            raw_ = two_sided(rows_, root_)
            for x in r_["levels"]:
                if x["p"] is not None:
                    beside(m, f"{r_['slot'][:16]} {x['key']}", raw_, middle(raw_)[1], x["price"], x["p"] if x["side"] == "above" else 1 - x["p"],
                           lambda x_, n_=near_, f_=F_, t_=T_: my_above(n_, f_, t_, x_))
                    up_ = my_above(near_, F_, T_, x["price"])
                    mine = up_ if x["side"] == "above" else 1 - up_
                    check(f"{m} {r_['slot'][:16]} {x['key']} close {x['side']}", abs(mine - x["p"]) <= 5e-4, True)
                u_ = (math.log(r_["price"] / x["price"]) - r_["s"] ** 2 / 2) / r_["s"]
                check(f"{m} {r_['slot'][:16]} {x['key']} one volatility", 0.5 * math.erfc((-u_ if x["side"] == "above" else u_) / math.sqrt(2)), x["flat"])
    for m, xs in leans.items():
        if len(xs) >= 10:
            check(f"{m} lean of {len(xs)} chances by spreads {sum(xs) / len(xs):+.4f}", abs(sum(xs) / len(xs)) <= LEAN, True)
    print("closes beyond by spreads: " + ", ".join(f"{k} {v:.4f}" if isinstance(v, float) else f"{k} {v}" for k, v in tally.items()))
    # day: Levels through the day, with this file's own reading and arithmetic (gexsys/quant/day.py is the claim)
    import subprocess
    from gexsys import marketcal as cal                              # the calendar only: the open and the close
    from gexsys.quant import day as day_mod
    names = (("ZG", "zero_gamma"), ("CW", "call_wall"), ("PW", "put_wall"), ("Ab1", "abs_gamma"))
    phi = lambda x: 0.5 * math.erfc(-x / math.sqrt(2))
    days_of = {}
    for m, sym, tol_pts in (("NQ", "NDX", 25.0), ("ES", "GSPC", 5.0)):
        folder = next((b / "ledger" / f"{m}-{src}" for src in ("TRADIER", "OCCLSE") if (b / "ledger" / f"{m}-{src}").is_dir()), None)
        if folder is None:
            continue
        days = []
        for f in sorted(folder.glob("*.jsonl")):
            d = date.fromisoformat(f.stem)
            if not cal.is_trading_day(d) or now < cal.rth_close_dt(d):
                continue
            got = subprocess.run(["git", "show", f"origin/archive:days/{f.stem}/{sym}-1m.json"], cwd=ROOT, capture_output=True)
            if got.returncode:
                continue
            rows = []
            for ln in f.read_text(encoding="utf-8").splitlines():
                try:
                    rows.append(json.loads(ln))
                except ValueError:
                    pass
            days.append({"day": f.stem, "rows": rows, "bars": json.loads(got.stdout)["bars"]})
        days_of[m] = days
        claim = day_mod.record(days, m)
        if claim.get("status") != "ok":
            continue
        steps = {k: [] for k, _ in names}
        kept = {k: [0, 0] for k, _ in names}
        cells, n_rows, n_rebuilt, used = {}, 0, 0, 0
        for dd in days:
            d = date.fromisoformat(dd["day"])
            op, cl = cal.rth_open_dt(d).timestamp(), cal.rth_close_dt(d).timestamp()
            calc = {}
            for r in dd["rows"]:
                if r.get("calc"):
                    calc[datetime.fromisoformat(r["slot"]).timestamp()] = r
            lv = lambda t, nm: next((x["index"] for x in (calc[t]["calc"].get("levels") or []) if x.get("name") == nm
                                     and isinstance(x.get("index"), (int, float)) and x["index"] > 0), None) if t in calc else None
            halves = [op + 1800 * k for k in range(0, 40) if op + 1800 * k <= cl]
            touches = [op + 900] + [t for t in halves[1:] if t < cl]
            mine_read = (set(halves) | set(touches)) & set(calc)
            if mine_read:
                used += 1
                n_rows += len(mine_read)
                n_rebuilt += sum(1 for t in mine_read if calc[t].get("rebuilt"))
            for k, nm in names:
                v = [lv(t, nm) for t in halves]
                steps[k] += [abs(y - x) for x, y in zip(v, v[1:]) if x is not None and y is not None]
                if None not in v:
                    kept[k][1] += 1
                    kept[k][0] += max(abs(x - v[0]) for x in v) <= tol_pts
            for t in touches:
                if t not in calc:
                    continue
                c = calc[t]["calc"]
                ended = [x for x in dd["bars"] if x[0] + 60 <= t and t - x[0] - 60 <= 300]
                rest = [x for x in dd["bars"] if t <= x[0] < cl]
                em, ref = (c.get("em") or {}).get("daily_points"), c.get("ref")
                if not ended or not rest or not (em and ref):
                    continue
                S = max(ended, key=lambda x: x[0])[4]
                lo, hi = min(min(x[3] for x in rest), S), max(max(x[2] for x in rest), S)
                sd = 0.78 * em / ref * math.sqrt((cl - t) / (cl - op))      # 0.78: the cash hours' part of a close-to-close move
                cell = cells.setdefault(datetime.fromtimestamp(t, NY).strftime("%H:%M"), [])
                prices = []
                for k, nm in names:
                    H = lv(t, nm)
                    if H is None or H == S or H in prices:
                        continue
                    prices.append(H)
                    x = math.log(H / S)
                    p = (phi((-x - sd * sd / 2) / sd) + S / H * phi((-x + sd * sd / 2) / sd)) if x > 0 \
                        else (phi((x + sd * sd / 2) / sd) + S / H * phi((x - sd * sd / 2) / sd))
                    cell.append((min(1.0, max(0.0, p)), lo <= H <= hi))
        check(f"{m} day sessions", used, claim["sessions"])
        check(f"{m} day rows", n_rows, claim["rows_used"])
        check(f"{m} day rebuilt rows", n_rebuilt, claim["rebuilt_rows"])
        for k, _ in names:
            s_, P_ = sorted(steps[k]), claim["persist"][k]
            check(f"{m} day {k} steps", len(s_), P_["steps"])
            check(f"{m} day {k} stayed", sum(1 for x in s_ if x <= tol_pts), P_["stayed"])
            if s_:
                med = s_[len(s_) // 2] if len(s_) % 2 else (s_[len(s_) // 2 - 1] + s_[len(s_) // 2]) / 2
                check(f"{m} day {k} median move", med, P_["median_move"])
            check(f"{m} day {k} kept", kept[k][0], P_["kept"])
            check(f"{m} day {k} sessions with every half-hour", kept[k][1], P_["kept_n"])
        slots_ = {x["slot"]: x for x in claim["slots"]}
        n += 1
        if sorted(cells) != sorted(slots_):
            bad.append(f"{m} day slot labels: independent {sorted(cells)} vs tab {sorted(slots_)}")
        every = []
        for lab, cell in cells.items():
            every += cell
            got = slots_.get(lab) or {}
            check(f"{m} day {lab} levels", len(cell), got.get("n"))
            check(f"{m} day {lab} touched", sum(h for _, h in cell), got.get("touched"))
            if cell:
                check(f"{m} day {lab} model", sum(p for p, _ in cell) / len(cell), got.get("model"))
                check(f"{m} day {lab} Brier", sum((p - h) ** 2 for p, h in cell) / len(cell), got.get("brier"))
        check(f"{m} day all levels", len(every), claim["all"]["n"])
        check(f"{m} day all touched", sum(h for _, h in every), claim["all"]["touched"])
    # the two registered tests of v17: how many sessions they have, and a result only at its look
    x_, y_, z_ = {"NQ": {}, "ES": {}}, {"NQ": {}, "ES": {}}, {"NQ": {}, "ES": {}}
    mine_x, mine_z, own = {"NQ": {}, "ES": {}}, {"NQ": {}, "ES": {}}, 0
    for m, sym, arc_sym in (("NQ", "NDX", "NDX"), ("ES", "SPX", "GSPC")):
        arc = archive_bars(arc_sym)
        shapes = {d: g for d, bars in arc.items() if (g := trials.shape(bars, date.fromisoformat(d)))}
        steps_of = {d: g for d, bars in arc.items() if (g := day_steps(bars, d))}
        check(f"{m} clock: the same sessions have a measured day", sorted(steps_of) == sorted(shapes), True)
        for d in sorted(set(steps_of) & set(shapes)):
            check(f"{m} clock {d}: its slots' squared returns", max(abs(x * steps_of[d][2] - y) for x, y in zip(steps_of[d][1], shapes[d][1])) <= 1e-15, True)
        for dd in days_of.get(m, []):
            got, mine = trials.clock_session(dd["day"], shapes, dd["rows"], dd["bars"]), day_scores(dd["day"], steps_of, dd["rows"], dd["bars"])
            new = dd["day"] > "2026-12-29"
            # a session of the test is compared without a figure in the message: its result stays unread until a look
            check(f"{m} clock {dd['day']} counts", mine is not None, got is not None)
            if mine and got:
                own += 1
                check(f"{m} clock {dd['day']} log score and Brier" + ("" if new else f": {mine} vs {got}"), all(same(x, y) for x, y in zip(mine, got)), True)
            if mine and new:
                mine_x[m][dd["day"]] = mine[0]
            if got and new:
                x_[m][dd["day"]], y_[m][dd["day"]] = got
        closes = dict(hist.get(sym, []))
        for d, rows in kept_rows.get(m, {}).items():
            if d > trials.WRITTEN and d in closes and trials.full(date.fromisoformat(d)):
                got, mine = trials.close_session(rows, closes[d]), close_scores(rows, closes[d])
                check(f"{m} closes beyond {d}: the session's score", (mine is None) == (got is None) and (mine is None or same(mine, got)), True)
                if mine is not None:
                    mine_z[m][d] = mine
                if got is not None:
                    z_[m][d] = got
    for test, share, mine, got in ((trials.CLOCK, 0.975, mine_x, trials.both(x_["NQ"], x_["ES"])), (trials.CLOSE, 0.9833, mine_z, trials.both(z_["NQ"], z_["ES"]))):
        both = [(mine["NQ"][d] + mine["ES"][d]) / 2 for d in sorted(set(mine["NQ"]) & set(mine["ES"]))]
        check("a test's sessions, both markets as one", len(both) == len(got) and all(same(x, y) for x, y in zip(both, got)), True)
        # the range on made-up sessions, by other draws: each end within a quarter of the mean's standard error (5 errors of 10,000 draws)
        import random
        rnd = random.Random(1)
        xs = [rnd.gauss(0.01, 0.05) for _ in range(test["looks"][0])]
        mean = sum(xs) / len(xs)
        se = math.sqrt(sum((x - mean) ** 2 for x in xs)) / len(xs)
        check("a test's range on made-up sessions", all(abs(x - y) <= se / 4 for x, y in zip(my_range(xs, share), trials.spread(xs, test))), True)
    print(f"the clock's scores: {own} sessions of a market recounted")
    print(trials.answer("test of the day's clock", trials.both(x_["NQ"], x_["ES"]), trials.CLOCK, trials.both(y_["NQ"], y_["ES"])))
    print(trials.answer("test of closes beyond", trials.both(z_["NQ"], z_["ES"]), trials.CLOSE))
    for line in bad:
        print("MISMATCH", line)
    print(f"{n} checks: " + ("ALL MATCH" if not bad else f"{len(bad)} MISMATCH"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
