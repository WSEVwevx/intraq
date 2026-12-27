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
    unc = Path("//localhost/C$/Users/justf/AppData/Local/gexsys")      # the app's real folder (the Claude app's is redirected)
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


def main() -> int:
    from gexsys import marketcal                                     # the calendar only: which days trade
    from gexsys.bias import rest_of_day
    from gexsys.quant import desk, garch, odds
    from gexpro.quant import read_sessions
    b = base()
    q = Path(sys.argv[1]) if len(sys.argv) > 1 else b / "quant"          # optional: another Quant folder (records stay the app's)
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
    # day: Levels through the day, with this file's own reading and arithmetic (gexsys/quant/day.py is the claim)
    import subprocess
    from gexsys import marketcal as cal                              # the calendar only: the open and the close
    from gexsys.quant import day as day_mod
    names = (("ZG", "zero_gamma"), ("CW", "call_wall"), ("PW", "put_wall"), ("Ab1", "abs_gamma"))
    phi = lambda x: 0.5 * math.erfc(-x / math.sqrt(2))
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
    for line in bad:
        print("MISMATCH", line)
    print(f"{n} checks: " + ("ALL MATCH" if not bad else f"{len(bad)} MISMATCH"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
