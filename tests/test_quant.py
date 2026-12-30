"""The Quant tab (PR 1): statistics, GARCH, the daily-history cache, the Vol desk, the component.
Every number has a hand-checkable case; the GARCH fit recovers seeded parameters; the gamma P&L identity is checked
against the engine's own exposure unit and a Black-76 repricing."""
import json
import math
import random
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from gexsys import engine, heatmap, marketcal, pricing
from gexsys.quant import desk, edge, garch, odds, stats
from gexsys.quant.history import DailyHistory, last_complete_day
from gexpro.quant import QuantComponent, def_hash, ledger_sessions, merge_bars, read_sessions
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parent.parent
UTC = timezone.utc


def bars_from(start_ts, closes, hl=None):
    """5-minute bars opening at start_ts, start_ts + 300, ... with the given closes."""
    out = []
    for i, c in enumerate(closes):
        h, l = (hl[i] if hl else (c, c))
        out.append([start_ts + 300 * i, c, h, l, c, 0])
    return out


class Stats(unittest.TestCase):
    def test_normal_cdf_and_coverage_constants(self):
        self.assertAlmostEqual(stats.ncdf(0), 0.5, places=15)
        self.assertAlmostEqual(stats.ncdf(1.6448536269514722), 0.95, places=12)
        self.assertAlmostEqual(2 * stats.ncdf(1) - 1, 0.6826894921370859, places=12)
        self.assertAlmostEqual(2 * stats.ncdf(2) - 1, 0.9544997361036416, places=12)
        self.assertAlmostEqual(2 * stats.ncdf(3) - 1, 0.9973002039367398, places=12)
        self.assertAlmostEqual(stats.ncdf(-8), 6.22096057427e-16, delta=1e-25)      # erfc keeps the far tail

    def test_wilson_matches_the_track_record_formula(self):
        from trackrecord.score import wilson
        for k, n in ((0, 10), (7, 10), (50, 100), (999, 1000)):
            lo, hi = stats.wilson(k, n)
            ref = wilson(k, n)
            self.assertAlmostEqual(lo, ref[0], places=3)
            self.assertAlmostEqual(hi, ref[1], places=3)
        self.assertIsNone(stats.wilson(0, 0))

    def test_realized_is_the_sum_of_squares(self):
        t0 = 1_800_000_000
        b = bars_from(t0, [100, 101, 100, 102])
        b.append([t0 + 300 * 3 + 3600, 103, 103, 103, 103, 0])          # after an hour's halt
        rv = stats.realized(b, 0, math.inf)                              # the session moved by it too (quant-v10)
        want = sum(math.log(y / x) ** 2 for x, y in ((100, 101), (101, 100), (100, 102), (102, 103)))
        self.assertAlmostEqual(rv["var"], want, places=15)
        self.assertEqual(rv["n"], 4)

    def test_the_step_across_a_roll_is_no_return(self):
        """The levels' futures went from December to March at 6 PM ET on Wed 9 Dec 2026: +280 NQ points, no move."""
        halt = int(datetime(2026, 12, 9, 16, 55, tzinfo=marketcal.NY).timestamp())
        b = [[halt, 26700, 26700, 26700, 26700, 0], [halt + 3900, 26980, 26980, 26980, 26980, 0],
             [halt + 4200, 26990, 26990, 26990, 26990, 0]]
        self.assertEqual(stats.log_returns(stats.closes_in(b, 0, math.inf)), [math.log(26990 / 26980)])
        day = [[t - 86400, *r] for t, *r in b]                           # the evening before: a halt like any other
        self.assertEqual(len(stats.log_returns(stats.closes_in(day, 0, math.inf))), 2)

    def test_parkinson_on_known_ranges(self):
        t0 = 1_800_000_000
        b = bars_from(t0, [100, 100, 100], hl=[(101, 99), (102, 98), (100.5, 99.5)])
        rv = stats.realized(b, 0, math.inf)
        want = (math.log(102 / 98) ** 2 + math.log(100.5 / 99.5) ** 2) / (4 * math.log(2))   # the first close starts it
        self.assertAlmostEqual(rv["parkinson_var"], want, places=15)

    def test_window_bounds_use_the_bar_close(self):
        t0 = 1_800_000_000
        b = bars_from(t0, [1, 2, 3, 4])
        self.assertEqual([x[0] for x in stats.closes_in(b, t0 + 300, t0 + 900)], [t0 + 300, t0 + 600, t0 + 900])


def simulate_garch(n, omega, alpha, beta, nu, seed):
    rng = random.Random(seed)
    h = omega / (1 - alpha - beta)
    out, e = [], 0.0
    for i in range(n):
        if i:
            h = omega + alpha * e * e + beta * h
        t = rng.gauss(0, 1) / math.sqrt(rng.gammavariate(nu / 2, 2) / nu)   # Student-t
        e = math.sqrt(h) * t * math.sqrt((nu - 2) / nu)                     # variance h
        out.append(e)
    return out


class Garch(unittest.TestCase):
    def test_recovers_seeded_parameters(self):
        r = simulate_garch(4000, 2e-6, 0.08, 0.90, 6.0, seed=20261212)
        f = garch.fit(r)
        self.assertEqual(f["status"], "ok")
        self.assertAlmostEqual(f["alpha"], 0.08, delta=0.025)
        self.assertAlmostEqual(f["beta"], 0.90, delta=0.035)
        self.assertAlmostEqual(f["nu"], 6.0, delta=2.0)
        self.assertLess(f["grad_norm"], garch.GRAD_TOL)
        self.assertLess(f["persistence"], 1)

    def test_the_reported_loglik_is_the_likelihood_at_the_reported_parameters(self):
        r = simulate_garch(600, 3e-6, 0.1, 0.85, 7.0, seed=7)
        f = garch.fit(r)
        self.assertAlmostEqual(garch.loglik(r, f["omega"], f["alpha"], f["beta"], f["nu"]), f["ll"], delta=1e-6 * abs(f["ll"]))
        # and it is a maximum: small moves of each parameter lower it
        for k, d in (("alpha", 0.01), ("beta", 0.01), ("nu", 0.5)):
            p = {x: f[x] for x in ("omega", "alpha", "beta", "nu")}
            for s in (-1, 1):
                q = dict(p, **{k: p[k] + s * d})
                self.assertLess(garch.loglik(r, **q), f["ll"])

    def test_next_variance_is_the_recursion_one_step_on(self):
        r = simulate_garch(600, 3e-6, 0.1, 0.85, 7.0, seed=8)
        f = garch.fit(r)
        mu = sum(r) / len(r)
        eps = [x - mu for x in r]
        h = sum(e * e for e in eps) / len(eps)
        for e in eps[:-1]:
            h = f["omega"] + f["alpha"] * e * e + f["beta"] * h
        nxt = f["omega"] + f["alpha"] * eps[-1] ** 2 + f["beta"] * h
        self.assertAlmostEqual(f["next_var"], nxt, delta=1e-9 * nxt)
        self.assertAlmostEqual(f["longrun_var"], f["omega"] / (1 - f["alpha"] - f["beta"]), delta=1e-12)

    def test_too_few_or_flat_returns_are_unavailable(self):
        self.assertEqual(garch.fit([0.01] * 499)["status"], "unavailable")
        self.assertEqual(garch.fit([0.0] * 600)["status"], "unavailable")


class Golden(unittest.TestCase):
    """The formula sheet's worked examples that this tab uses (notes/quant/formulas.md, corrected)."""
    def test_5_1_daily_vol_annualized(self):
        self.assertAlmostEqual(0.01 * math.sqrt(252) * 100, 15.87, places=2)

    def test_6_1_square_root_of_time(self):
        self.assertAlmostEqual(math.sqrt(100), 10.0)

    def test_7_5_gamma_pnl_identity_against_the_engine_unit_and_a_repricing(self):
        # dealer short 1,000 calls and long 1,500 puts on an index at 20,000; net exposure in the engine's unit
        S, T, vol = 20000.0, 2 / 365, 0.20
        book = [(+1, 1000, 19900.0), (-1, 1500, 20100.0), (+1, 400, 20000.0)]      # (sign, OI, strike)
        M = 100.0
        G = sum(s * oi * pricing.black76_gamma(S, k, T, 0.0, vol) * M for s, oi, k in book) * engine.unit_scale("usd_per_1pct", S)
        dS = 0.002 * S
        pnl = 0.0
        for s, oi, k in book:
            v = lambda x: pricing.black76_price(x, k, T, 0.0, vol, True)
            delta = (v(S + 1e-3) - v(S - 1e-3)) / 2e-3
            # a delta-hedged book's P&L for a move of size dS, up and down averaged: the odd (speed) terms cancel,
            # leaving 1/2 Gamma dS^2 + O(dS^4), the part that depends on realized variance
            up = v(S + dS) - v(S) - delta * dS
            dn = v(S - dS) - v(S) + delta * dS
            pnl += s * oi * M * (up + dn) / 2
        model = 50.0 * G * (dS / S) ** 2
        self.assertAlmostEqual(pnl, model, delta=0.02 * abs(model))


class Desk(unittest.TestCase):
    def plan(self, session, asof, ref=100.0, em=2.0, net=1e9):
        return {"session": session, "asof": asof, "ref": ref, "em": em, "net": net, "em_iv": 0.3}

    @staticmethod
    def session_bars(d):
        """Every 5-minute bar from the previous session's close to d's (the halt left out), alternating +-0.1%."""
        a = int(marketcal.rth_close_dt(marketcal.previous_trading_day(d)).timestamp())
        ts = [t for t in range(a - 300, int(marketcal.rth_close_dt(d).timestamp()), 300)
              if marketcal.session_state(datetime.fromtimestamp(t, UTC)) != "CLOSED"]
        return [[t, 0, c, c, c, 0] for i, t in enumerate(ts) for c in (100 * (1.001 if i % 2 else 1.0),)]

    def test_window_realized_and_gamma_pnl(self):
        """em prices the session from the last cash close, so the realized side covers the night too (until quant-v10
        it began at the plan's time and missed the night)."""
        d = date(2026, 12, 11)
        close = marketcal.rth_close_dt(d)
        b = self.session_bars(d)
        w = desk.window(self.plan("2026-12-11", (close - timedelta(minutes=60)).isoformat()), b, close.timestamp())
        self.assertEqual(w["status"], "ok")
        self.assertEqual((w["n"], w["steps"]), (276, 276))                  # 4-5 PM and 6 PM-4 PM ET
        rv = 100 * math.sqrt(276 * math.log(1.001) ** 2)
        self.assertAlmostEqual(w["realized"], rv, places=12)
        self.assertAlmostEqual(w["diff"], 2.0 - rv, places=12)
        self.assertAlmostEqual(w["gamma_pnl"], 50 * 1e9 * ((rv / 100) ** 2 - (2 / 100) ** 2), delta=1e-3)

    def test_a_window_with_missing_bars_is_unavailable(self):
        d = date(2026, 12, 11)
        close = marketcal.rth_close_dt(d)
        start = close - timedelta(minutes=60)
        b = bars_from(int(start.timestamp()) - 300, [100, 101, 100, 101, 100])   # 4 returns of 12 steps
        w = desk.window(self.plan("2026-12-11", start.isoformat()), b, close.timestamp())
        self.assertEqual(w["status"], "unavailable")
        self.assertIn("4 of 276", w["why"])

    def test_the_vol_desk_counts_only_moves_that_cover_the_session(self):
        """ES's plans to 24 Dec 2026 mostly held the move left at 9:20 AM ET, beside a whole session's realized one."""
        year = lambda hours: 100 * 0.3 * math.sqrt(hours / 8760)
        days = [date(2026, 12, d) for d in (8, 9, 10, 11)]
        bars = sorted({b[0]: b for d in days for b in self.session_bars(d)}.values())
        plan = lambda d, hours, **k: {"plan": dict(self.plan(d.isoformat(), f"{d}T14:20:00+00:00", em=year(hours)), **k)}
        ss = [plan(days[0], 6.7), plan(days[1], 23.7), plan(days[2], 34.8), plan(days[3], 6.7, em_def="close_v1")]
        v = desk.vol_desk(ss, bars, datetime(2026, 12, 12, tzinfo=UTC), None, None, None, [], [])
        self.assertEqual(([w["session"] for w in v["windows"]], v["n"], v["left_out"], v["live"]), (["2026-12-09", "2026-12-10", "2026-12-11"], 3, 1, None))
        self.assertAlmostEqual(v["mean_diff"], sum(w["implied"] - w["realized"] for w in v["windows"]) / 3, places=12)
        self.assertEqual(v["no_bars"], [])
        gap = [b for b in bars if not marketcal.rth_open_dt(days[2]).timestamp() <= b[0] < marketcal.rth_close_dt(days[2]).timestamp()]      # the bars of a whole cash session are missing
        got = desk.vol_desk(ss, gap, datetime(2026, 12, 12, tzinfo=UTC), None, None, None, [], [])
        self.assertEqual(([w["session"] for w in got["windows"]], [x["session"] for x in got["no_bars"]]), (["2026-12-09", "2026-12-11"], ["2026-12-10"]))      # between two rows: says why it is not there
        self.assertRegex(got["no_bars"][0]["why"], r"^bars cover \d+ of \d+ five-minute steps$")
        self.assertEqual([desk.whole_session({"em": year(h), "ref": 100.0, "em_iv": 0.3}) for h in (3.6, 19.75, 20.6)], [False, False, True])   # a half day: 21
        self.assertFalse(desk.whole_session({"em": 2.0, "ref": 100.0}))                                       # says nothing: not counted
        at = datetime(2026, 12, 11, 17, tzinfo=UTC)                                                             # in the session: no "now" row either
        live = lambda *a, **k: desk.vol_desk([plan(days[3], *a, **k)], bars, at, None, None, None, [], [])["live"]
        self.assertEqual((live(4.0), live(23.7)["session"]), (None, "2026-12-11"))
        w = live(23.7)                                                                                         # charged for the time behind it, not for the afternoon
        self.assertAlmostEqual(w["elapsed"], (12 + 18 * 12) / 276)
        self.assertAlmostEqual(w["gamma_pnl"], 50 * w["net"] * ((w["realized"] / w["ref"]) ** 2 - w["elapsed"] * (w["implied"] / w["ref"]) ** 2), delta=1e-3)

    def test_vrp_uses_only_completed_windows(self):
        days = [f"2026-01-{i:02d}" for i in range(1, 31)]
        spx = [(d, 100 * 1.01 ** (i % 2)) for i, d in enumerate(days)]        # +-1% every day
        vix = [(d, 20.0) for d in days]
        out = desk.vrp(vix, spx, days=5)
        self.assertEqual(out["n"], 30 - 5)                                   # the last 5 closes have no full window
        rv = 100 * math.sqrt(252 * math.log(1.01) ** 2)
        self.assertAlmostEqual(out["mean"], 20 - rv, places=9)

    def test_the_move_is_the_cockpits_when_the_tradier_plan_holds_it(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "trackrecord-tradier" / "sessions"
            d.mkdir(parents=True)
            c = QuantComponent(workers=dict, root=Path(tmp), record_dirs=[], tradier=lambda: None, quiet=lambda n: True, local=True, move_dir=d.parent)
            at = datetime(2026, 12, 24, 15, tzinfo=UTC)
            plan = lambda em, **k: {"session": "2026-12-24", "plan": dict({"session": "2026-12-24", "asof": "2026-12-24T14:20:00+00:00", "ref": 27800.0, "em": em}, **k)}
            other, now = [plan(150.0)], {"price": 27900.0, "asof": "x"}
            write = lambda p: d.joinpath("2026-12-24_NQ.json").write_text(json.dumps(p))
            got = lambda: {k: c.move("NQ", other, "trackrecord-smile", at, now)[k] for k in ("em", "record", "sigma")}
            write(plan(197.0))                                        # a plan from before the one move: the record's own stays
            self.assertEqual(got(), {"em": 150.0, "record": "trackrecord-smile", "sigma": 100 / 150})
            write(plan(197.0, em_def="close_v1"))                     # no close saved with it: its 9:20 price is not one
            self.assertEqual(got()["record"], "trackrecord-smile")
            write(plan(197.0, em_def="close_v1", em_anchor=27750.0))
            self.assertEqual(got(), {"em": 197.0, "record": "one move", "sigma": 150 / 197})      # from the close, overnight included
            other[0]["session"] = "2026-12-28"                         # the PC was off for the newer one: never an older day's move
            self.assertEqual(got()["record"], "trackrecord-smile")

    def test_todays_plan_stands_from_the_open_on(self):
        """The record writes the plan down half an hour after the open; until 29 Dec 2026 the page showed the session before for so long."""
        import tempfile
        old = {"session": "2026-12-23", "market": "NQ", "status": "graded", "plan": {"session": "2026-12-23", "asof": "2026-12-23T14:20:00+00:00", "ref": 27500.0, "em": 200.0, "cw": 27700.0},
               "outcome": {"low": 27400.0, "high": 27650.0, "close": 27600.0}, "source": "tradier", "rebuilt": False}
        new = {"session": "2026-12-24", "market": "NQ", "status": "pending", "outcome": None,
               "plan": {"session": "2026-12-24", "asof": "2026-12-24T14:20:00+00:00", "ref": 27800.0, "em": 197.0, "cw": 28000.0, "em_def": "close_v1", "em_anchor": 27750.0}}
        with tempfile.TemporaryDirectory() as tmp:
            at = datetime(2026, 12, 24, 14, 35, tzinfo=UTC)
            c = QuantComponent(workers=dict, root=Path(tmp), record_dirs=[], tradier=lambda: None, quiet=lambda n: True, local=True, move_dir=Path(tmp) / "none")
            sessions = ledger_sessions([dict(new, source="tradier", rebuilt=False, coming=True), old], "NQ")      # as AlphaLedger.rows(today=True) gives them
            got = odds.level_odds(sessions, at, {"price": 27810.0, "asof": at.isoformat()}, None)
            self.assertEqual((got["session"], got["mode"], got["levels"][0]["price"]), ("2026-12-24", "live", 28000.0))
            m = c.move("NQ", sessions, "alpha", at, {"price": 27947.0, "asof": "x"})
            self.assertEqual((m["em"], m["record"], m["sigma"]), (197.0, "one move", 1.0))          # from the last close, as the Cockpit has it

    def test_session_move_final_and_live(self):
        s = [{"plan": self.plan("2026-12-11", "2026-12-11T06:00:00+00:00", ref=100, em=4),
              "outcome": {"close": 102}}]
        m = desk.session_move(s, datetime(2026, 12, 12, tzinfo=UTC), None)
        self.assertEqual((m["final"], m["sigma"]), (True, 0.5))
        s[0]["outcome"] = None
        m = desk.session_move(s, datetime(2026, 12, 11, 15, tzinfo=UTC), {"price": 98, "asof": "x"})
        self.assertEqual((m["final"], m["sigma"]), (False, -0.5))

    def test_no_look_ahead_in_a_complete_window(self):
        """Bars after the close change nothing (the window ends at the close)."""
        d = date(2026, 12, 11)
        close = marketcal.rth_close_dt(d)
        start = close - timedelta(minutes=60)
        b = self.session_bars(d)
        p = self.plan("2026-12-11", start.isoformat())
        a = desk.window(p, b, close.timestamp())
        rng = random.Random(1)
        noisy = b + [[int(close.timestamp()) + 300 * i, 0, 0, 0, rng.uniform(50, 150), 0] for i in range(1, 30)]
        self.assertEqual(desk.window(p, noisy, close.timestamp())["realized"], a["realized"])


class History(unittest.TestCase):
    def test_last_complete_day(self):
        sat = datetime(2026, 12, 12, 15, tzinfo=UTC)
        self.assertEqual(last_complete_day(sat), date(2026, 12, 11))
        fri_mid = marketcal.rth_close_dt(date(2026, 12, 11)) - timedelta(hours=1)
        self.assertEqual(last_complete_day(fri_mid), date(2026, 12, 10))

    def test_fetches_only_new_days_and_never_rewrites(self):
        calls = []

        class P:
            def history(self, sym, start, end):
                calls.append((sym, start, end))
                return [{"date": "2026-12-10", "open": 1, "high": 2, "low": 0.5, "close": 1.5},
                        {"date": "2026-12-11", "open": 1, "high": 2, "low": 0.5, "close": 1.6}]
        with tempfile.TemporaryDirectory() as tmp:
            h = DailyHistory(Path(tmp), lambda: P(), lambda n: False)
            now = datetime(2026, 12, 12, 15, tzinfo=UTC)
            h.refresh(now)
            self.assertEqual(calls[0], ("NDX", "2019-01-02", "2026-12-11"))
            self.assertEqual(h.closes("NDX"), [("2026-12-10", 1.5), ("2026-12-11", 1.6)])
            calls.clear()
            h.refresh(now)
            self.assertEqual(calls, [])                                     # nothing new to fetch
            h.refresh(datetime(2026, 12, 14, 23, tzinfo=UTC))
            self.assertEqual(calls[0], ("NDX", "2026-12-12", "2026-12-14"))
            self.assertEqual(len(h.closes("NDX")), 2)                       # the same days back: nothing added twice

    def test_quiet_hours_fetch_nothing(self):
        class P:
            def history(self, *a):
                raise AssertionError("fetched in quiet hours")
        with tempfile.TemporaryDirectory() as tmp:
            DailyHistory(Path(tmp), lambda: P(), lambda n: True).refresh(datetime(2026, 12, 12, tzinfo=UTC))

    def test_a_failure_is_recorded_not_raised(self):
        class P:
            def history(self, *a):
                raise RuntimeError("no Tradier key")
        with tempfile.TemporaryDirectory() as tmp:
            h = DailyHistory(Path(tmp), lambda: P(), lambda n: False)
            h.refresh(datetime(2026, 12, 12, 15, tzinfo=UTC))
            self.assertIn("no Tradier key", h.error)

    def test_after_a_start_the_copys_own_time_counts(self):
        """29 Dec 2026: Data health said "no good copy yet" beside the copy that Quant was using, from a start in the session until the next close."""
        class P:
            def history(self, sym, start, end):
                return [{"date": d, "open": 1, "high": 2, "low": 0.5, "close": 1.5} for d in ("2026-12-10", "2026-12-11")]
        with tempfile.TemporaryDirectory() as tmp:
            sat, mon = datetime(2026, 12, 12, 15, tzinfo=UTC), datetime(2026, 12, 14, 18, tzinfo=UTC)
            old = DailyHistory(Path(tmp), lambda: P(), lambda n: False)
            self.assertIsNone(old.good(sat))                                        # no copy at all
            old.refresh(sat)
            h = DailyHistory(Path(tmp), lambda: P(), lambda n: True)               # a start on Monday in the session: nothing is fetched
            h.refresh(mon)
            self.assertEqual((h.last_ok, h.good(mon)), (None, sat.isoformat()))
            self.assertIsNone(h.good(mon + timedelta(days=1)))                      # Monday's day is missing by then


class TradierHistory(unittest.TestCase):
    def setUp(self):
        from unittest import mock
        from gexsys.providers import tradier
        from gexsys.providers.base import RateLimiter
        for target, value in ((tradier, ("why_not_here", lambda: None)),):          # other tests may set GitHub's env
            p = mock.patch.object(target, value[0], value[1])
            p.start()
            self.addCleanup(p.stop)
        self.limiter = RateLimiter(10_000)

    def test_parses_a_list_a_single_day_and_null(self):
        from gexsys.providers import tradier

        def opener(body):
            class R:
                status = 200
                headers = {}
                def __enter__(s): return s
                def __exit__(s, *a): return False
                def read(s): return json.dumps(body).encode()
            return lambda req, timeout=30: R()
        p = tradier.TradierProvider(token="x", limiter=self.limiter, opener=opener({"history": {"day": [
            {"date": "2026-12-11", "open": 2, "high": 3, "low": 1, "close": 2.5, "volume": 0},
            {"date": "2026-12-10", "open": 2, "high": 3, "low": 1, "close": None}]}}))
        self.assertEqual(p.history("NDX", "2026-12-10", "2026-12-11"),
                         [{"date": "2026-12-11", "open": 2.0, "high": 3.0, "low": 1.0, "close": 2.5}])
        p = tradier.TradierProvider(token="x", limiter=self.limiter, opener=opener({"history": {"day": {"date": "2026-12-11", "open": 1, "high": 1, "low": 1, "close": 1}}}))
        self.assertEqual(len(p.history("NDX", "a", "b")), 1)
        p = tradier.TradierProvider(token="x", limiter=self.limiter, opener=opener({"history": None}))
        self.assertEqual(p.history("NDX", "a", "b"), [])


class Component(unittest.TestCase):
    def test_the_contracts_own_bars_are_asked_for(self):
        """Never NQ=F, which changed contract inside the 14 Dec 2026 session; a month when nothing is held, and only
        the bars since its roll, so the ones held from the contract before stay."""
        now = datetime(2026, 12, 10, 15, tzinfo=UTC)
        roll = int(datetime(2026, 12, 9, 18, 0, tzinfo=marketcal.NY).timestamp())
        bars = [[roll - 300 * 12 - 300, 1, 1, 1, 1, 0], [roll, 2, 2, 2, 2, 0], [roll + 300, 3, 3, 3, 3, 0]]
        asked = []
        fetch = lambda sym, tf, rng=None: asked.append((sym, tf, rng)) or bars
        self.assertEqual(heatmap.contract_bars("NQ", "5m", [], now, fetch), bars[1:])
        self.assertEqual(heatmap.contract_bars("NQ", "5m", bars[:1], now, fetch), bars[1:])
        self.assertEqual(asked, [("NQH27.CME", "5m", "1mo"), ("NQH27.CME", "5m", None)])
        with self.assertRaises(ValueError):
            heatmap.contract_bars("NQ", "5m", [], now, lambda *a: [])

    def test_merge_takes_the_newest_fetch_and_drops_the_forming_bar(self):
        old = [[-300, 7, 7, 7, 7, 0], [0, 1, 1, 1, 1, 0]]              # 0 was kept before it was complete
        new = [[0, 9, 9, 9, 9, 0], [300, 2, 2, 2, 2, 0], [600, 3, 3, 3, 3, 0]]
        self.assertEqual(merge_bars(old, new, 850), [[-300, 7, 7, 7, 7, 0], [0, 9, 9, 9, 9, 0], [300, 2, 2, 2, 2, 0]])
        # Yahoo runs behind the clock: its newest bar may still be forming though its 5 minutes are over
        self.assertEqual(merge_bars([], new, 10_000), [[0, 9, 9, 9, 9, 0], [300, 2, 2, 2, 2, 0]])

    def test_the_reaction_counts_read_the_kept_bars_under_the_newest_answer(self):
        """29 Dec 2026: Yahoo's answer after midnight ET lacked the evening's last hour, and the counts made on it alone the touches there."""
        now = datetime(2026, 12, 29, 6, tzinfo=UTC)
        at = lambda minutes: int(now.timestamp()) - 60 * minutes
        kept = [[at(m), 1, 1, 1, 1, 0] for m in (100, 95, 90)]
        answer = [[at(m), 2, 2, 2, 2, 0] for m in (90, 30, 25, 20)]
        with tempfile.TemporaryDirectory() as tmp:
            count = lambda fetch: heatmap.counted_bars(Path(tmp), "NQ", now, fetch)
            with self.assertRaises(OSError):
                count(mock.Mock(side_effect=OSError("offline")))
            asked = []
            self.assertEqual(count(lambda *a: asked.append(a) or answer), answer[:-1])                  # nothing kept: a month, without the forming bar
            self.assertEqual(asked, [("NQH27.CME", "5m", "1mo")])
            heatmap.kept_bars(tmp, "NQ").parent.mkdir()
            heatmap.kept_bars(tmp, "NQ").write_text(json.dumps(kept))
            self.assertEqual(count(lambda *a: answer), kept[:2] + answer[:-1])
            self.assertEqual(count(mock.Mock(side_effect=OSError("offline"))), kept)
            self.assertEqual(json.loads(heatmap.kept_bars(tmp, "NQ").read_text()), kept)                # read only

    def test_read_sessions_falls_back_to_the_next_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            (b / "sessions").mkdir(parents=True)
            (b / "sessions" / "2026-12-11_NQ.json").write_text(json.dumps({"session": "2026-12-11", "plan": {"em": 1}}))
            got, name = read_sessions([a, b], "NQ")
            self.assertEqual((len(got), name), (1, "b"))
            self.assertEqual(read_sessions([a, b], "ES"), ([], None))

    def test_the_plans_are_the_alpha_ledgers_one_a_session(self):
        """24 Dec 2026: Quant read the OCC + LSE comparison and named an ES call wall the Cockpit did not have."""
        from gexpro.quant import ledger_sessions
        row = lambda day, m="NQ", rebuilt=False, **p: {"session": day, "market": m, "source": "tradier", "rebuilt": rebuilt,
                                                       "plan": dict({"session": day, "asof": f"{day}T14:20:00+00:00", "ref": 20000.0, "em": 200.0}, **p)}
        gap = {"session": "2026-12-09", "market": "NQ", "source": None, "rebuilt": False, "plan": None}
        rows = [row("2026-12-11"), row("2026-12-10", rebuilt=True), gap, row("2026-12-08"), row("2026-12-11", "ES")]
        self.assertEqual([r["session"] for r in ledger_sessions(rows, "NQ")], ["2026-12-08", "2026-12-11"])       # a rebuilt plan is not counted
        self.assertEqual([r["session"] for r in ledger_sessions(rows[1:], "NQ")], ["2026-12-08", "2026-12-10"])   # but shown while it is the newest
        with tempfile.TemporaryDirectory() as tmp:
            rec = Path(tmp) / "trackrecord-smile" / "sessions"
            rec.mkdir(parents=True)
            rec.joinpath("2026-12-11_NQ.json").write_text(json.dumps({"session": "2026-12-11", "outcome": {"bias_hit": True}, "plan": {
                "session": "2026-12-11", "asof": "2026-12-11T14:20:00+00:00", "ref": 20000.0, "em": 416.0, "cw": 20100.0}}))
            ledger = [row("2026-12-11", cw=20300.0)]
            c = QuantComponent(workers=dict, root=Path(tmp), record_dirs=[rec.parent], tradier=lambda: None, quiet=lambda n: True,
                               local=True, fetch=lambda *a: [], ledger=lambda: ledger)
            now = datetime(2026, 12, 11, 14, 25, tzinfo=UTC)
            got = c.compute("NQ", None, now, c.ledger())
            self.assertEqual((got["record"], got["odds"]["source"], got["odds"]["em"]), ("alpha", "tradier", 200.0))
            self.assertEqual([(x["key"], x["price"]) for x in got["odds"]["levels"]], [("CW", 20300.0)])
            self.assertEqual((got["edge"]["record"], got["edge"]["rows"][0]["n"]), ("trackrecord-smile", 1))     # the bias test keeps its own
            got = c.compute("NQ", None, now, [])                                                                  # no ledger plan: the record's
            self.assertEqual((got["record"], got["odds"]["source"], got["odds"]["em"]), ("trackrecord-smile", None, 416.0))

    def test_hosted_build_serves_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = QuantComponent(workers=dict, root=Path(tmp), record_dirs=[], tradier=lambda: None, quiet=lambda n: True,
                               local=False)
            self.assertEqual(c._get({"market": ["NQ"]})[1]["why"], "computed on this PC only")
            self.assertEqual(c.build_static(Path(tmp), Path(tmp)), {})
            self.assertEqual(c.sources(), [])

    def test_a_pass_on_fixtures_fills_every_panel_and_health_row(self):
        d = date(2026, 12, 11)
        close = marketcal.rth_close_dt(d)
        start = close - timedelta(hours=3)
        rng = random.Random(3)
        c = 20000.0
        bars = Desk.session_bars(d)
        for x in bars:
            c *= math.exp(rng.gauss(0, 0.001))
            x[2:5] = [c, c, c]
        with tempfile.TemporaryDirectory() as tmp:
            rec = Path(tmp) / "rec" / "sessions"
            rec.mkdir(parents=True)
            rec.joinpath("2026-12-11_NQ.json").write_text(json.dumps({"session": "2026-12-11", "plan": {
                "session": "2026-12-11", "asof": start.isoformat(), "ref": 20000.0, "em": 300.0, "em_iv": 0.28, "net": -1e9}}))

            class W:
                cfg = type("c", (), {"market": "NQ"})()
                result = {"summary": {"ref_price": 20100.0, "asof": close.isoformat()}}
            c = QuantComponent(workers=lambda: {"NQ": W()}, root=Path(tmp), record_dirs=[rec.parent],
                               tradier=lambda: None, quiet=lambda n: True, local=True, fetch=lambda m, tf, *_: bars)
            c.tick(datetime(2026, 12, 12, 15, tzinfo=UTC))
            got = c._get({"market": ["NQ"]})[1]
            self.assertEqual(got["status"], "ok")
            self.assertEqual(got["vol"]["n"], 1)
            self.assertEqual((got["move"]["final"], got["move"]["points"]), (False, 100.0))       # not graded yet: the index price now
            self.assertEqual(got["odds"]["status"], "ok")
            self.assertEqual(got["regime"]["status"], "unavailable")              # too few bars before the session
            self.assertEqual(got["vol"]["garch"]["status"], "unavailable")         # no daily history in a fixture
            self.assertEqual(got["def_sha256"], def_hash())
            self.assertEqual(got["options"]["status"], "unavailable")            # no saved Tradier chain in a fixture
            self.assertEqual(got["options"]["why"], "no saved Tradier NDX option chain on this PC yet")
            self.assertEqual(len(c.sources()), 5)                                  # + the archive's index bars (19 Dec)
            json.dumps(got, allow_nan=False)                                        # NaN never reaches the page


D = date(2026, 12, 10)                                   # a Thursday, a full session
OPEN, CLOSE = marketcal.rth_open_dt(D), marketcal.rth_close_dt(D)


def plan_sess(day, ref=20000.0, em=300.0, outcome=None, **lv):
    p = {"session": day, "asof": (datetime.fromisoformat(day + "T06:00:00+00:00")).isoformat(), "ref": ref, "em": em,
         "zg": 20500.0, "cw": 20400.0, "pw": 19700.0, "ag": 20150.0, "regime": "NEGATIVE"}
    p.update(lv)
    return {"session": day, "plan": p, "outcome": outcome}


class Odds(unittest.TestCase):
    def test_touch_formula_against_a_seeded_monte_carlo(self):
        rnd, n, steps, s = random.Random(20261212), 4000, 100, 0.02
        dt = s / math.sqrt(steps)
        for H in (1.012, 0.985):
            b, hit = math.log(H), 0
            for _ in range(n):
                x = 0.0
                for _ in range(steps):
                    x += -dt * dt / 2 + dt * rnd.gauss(0, 1)
                    if (b > 0 and x >= b) or (b < 0 and x <= b):
                        hit += 1
                        break
            # discrete monitoring: compare with the barrier shifted outward by 0.5826 sd per step (Broadie-Glasserman)
            want = odds.touch(1.0, math.exp(b + math.copysign(0.5826 * dt, b)), s)
            se = math.sqrt(want * (1 - want) / n)
            self.assertLess(abs(hit / n - want), 3 * se, H)
            self.assertGreater(odds.touch(1.0, H, s), want)          # continuous monitoring reaches more often

    def test_touch_edges(self):
        self.assertEqual(odds.touch(100, 100, 0.02), 1.0)
        self.assertLess(odds.touch(100, 130, 0.02), 1e-12)
        self.assertIsNone(odds.touch(100, 101, 0.0))
        self.assertIsNone(odds.touch(100, float("nan"), 0.02))
        # the closed form at one point, by hand: b = ln 1.01, m = -0.0002
        b, m, s = math.log(1.01), -0.0002, 0.02
        want = stats.ncdf((m - b) / s) + stats.ncdf((-b - m) / s) / 1.01
        self.assertAlmostEqual(odds.touch(100, 101, s), want, places=15)

    def test_record_rates_holds_and_no_look_ahead(self):
        out = {"high": 20450.0, "low": 19900.0, "close": 20420.0}        # reached ZG? no (20500); CW yes, closed beyond
        ss = [plan_sess("2026-12-08", outcome=out), plan_sess("2026-12-09", outcome={"high": 20100.0, "low": 19650.0, "close": 19800.0}),
              plan_sess("2026-12-10", outcome={"high": 21000.0, "low": 19000.0, "close": 20000.0})]
        r = odds.record(ss, "2026-12-10")
        self.assertEqual(r["sessions"], 2)
        cw, pw, ag = r["types"]["CW"], r["types"]["PW"], r["types"]["Ab1"]
        self.assertEqual((cw["n"], cw["touched"], cw["held"], cw["hold_n"]), (2, 1, 0, 1))
        self.assertEqual((pw["n"], pw["touched"], pw["held"], pw["hold_n"]), (2, 1, 1, 1))    # 19650 reached 19700; closed back above: held
        self.assertEqual((ag["touched"], ag["n"]), (1, 2))
        self.assertEqual(cw["ci"], stats.wilson(1, 2))
        mean = (odds.touch(20000, 20400, 0.015) * 2) / 2
        self.assertAlmostEqual(cw["model"], mean, places=12)
        self.assertEqual(r["all"]["n"], 8)                                     # 4 distinct prices x 2 sessions
        dup = [plan_sess("2026-12-08", outcome=out, ag=19700.0)]              # Ab1 on the put wall: pooled once
        self.assertEqual(odds.record(dup, "2026-12-10")["all"]["n"], 3)
        # a later session's grade never changes the record shown for an earlier plan
        ss[2]["outcome"] = {"high": 1.0, "low": 1.0, "close": 1.0}
        self.assertEqual(odds.record(ss, "2026-12-10"), r)

    def test_modes_pre_open_live_stale_and_final(self):
        ss = [plan_sess("2026-12-10")]
        pre = odds.level_odds(ss, OPEN - timedelta(hours=1), None, None)
        self.assertEqual(pre["mode"], "plan")
        self.assertEqual(pre["nearest"], "Ab1")
        self.assertAlmostEqual(next(x for x in pre["levels"] if x["key"] == "CW")["p"], odds.touch(20000, 20400, 0.015), places=15)
        self.assertEqual(pre["first_hit"], {"upper": "Ab1", "lower": "PW", **odds.first_hit(20000, 19700, 20150, 0.015)})
        mid = OPEN + (CLOSE - OPEN) * 0.75
        now = {"price": 20100.0, "asof": (mid - timedelta(minutes=1)).isoformat()}
        live = odds.level_odds(ss, mid, now, {"session": "2026-12-10", "low": 19990.0, "high": 20160.0, "since": OPEN.isoformat()})
        self.assertEqual(live["mode"], "live")
        self.assertAlmostEqual(live["left"], 0.25)
        self.assertAlmostEqual(live["s"], 0.015 * 0.5)
        ab = next(x for x in live["levels"] if x["key"] == "Ab1")
        self.assertTrue(ab["touched"])
        self.assertIsNone(ab["p"])
        self.assertEqual(live["nearest"], "CW")
        stale = odds.level_odds(ss, mid, {"price": 20100.0, "asof": (mid - timedelta(hours=1)).isoformat()}, None)
        self.assertEqual((stale["mode"], stale["price"]), ("plan", 20000.0))
        self.assertIn("15 minutes", stale["note"])
        ss[0]["outcome"] = {"high": 20420.0, "low": 19950.0, "close": 20300.0}
        fin = odds.level_odds(ss, CLOSE + timedelta(hours=2), None, None)
        self.assertEqual(fin["mode"], "final")
        self.assertEqual({x["key"]: x["touched"] for x in fin["levels"]}, {"ZG": False, "CW": True, "PW": False, "Ab1": True})
        json.dumps(fin, allow_nan=False)

    def test_a_plan_whose_move_counts_from_the_last_close_leaves_the_nights_part_behind(self):
        """From 28 Dec 2026 a plan's expected move is close to close, and the odds start at 9:20 AM ET: with all of it a level one
        move away read 32% where 2,006 sessions (SPX and NDX, 2019 to 2026) touched it 18 to 20%."""
        old = {"ref": 25000.0, "em": 250.0, "em_def": "now"}
        self.assertEqual(odds.plan_sigma(old), 0.01)
        self.assertAlmostEqual(odds.plan_sigma({**old, "em_def": "close_v1"}), 0.0078)
        one = 25000.0 * math.exp(0.01)
        self.assertAlmostEqual(odds.touch(25000.0, one, odds.plan_sigma(old)), 0.316, places=3)
        self.assertAlmostEqual(odds.touch(25000.0, one, odds.plan_sigma({**old, "em_def": "close_v1"})), 0.199, places=3)

    def test_live_odds_use_the_move_todays_options_price(self):
        ss, mid = [plan_sess("2026-12-10")], OPEN + (CLOSE - OPEN) * 0.75
        now = {"price": 20100.0, "asof": mid.isoformat()}
        rest = {"points": 100.0, "price": 20000.0, "asof": (mid - timedelta(minutes=5)).isoformat()}
        got = odds.level_odds(ss, mid, now, None, rest)
        left = (CLOSE - mid).total_seconds()
        self.assertEqual(got["s_from"], "0dte")
        self.assertAlmostEqual(got["s"], 0.005 * math.sqrt(left / (left + 300)), places=15)
        cw = next(x for x in got["levels"] if x["key"] == "CW")
        self.assertAlmostEqual(cw["p"], odds.touch(20100.0, 20400.0, got["s"]), places=15)
        self.assertAlmostEqual(cw["p_plan"], odds.touch(20000, 20400, 0.015), places=15)        # the plan's own odds never move
        clock = odds.level_odds(ss, mid, now, None)
        self.assertEqual((clock["s_from"], round(clock["s"], 12)), ("plan", 0.0075))
        self.assertEqual(clock["record"], got["record"])
        for bad in (None, {}, dict(rest, points=0.0), dict(rest, points=float("nan")), dict(rest, price=0), dict(rest, asof="soon"),
                    dict(rest, asof=(mid - timedelta(minutes=16)).isoformat()), dict(rest, asof=(mid + timedelta(minutes=1)).isoformat())):
            self.assertEqual(odds.level_odds(ss, mid, now, None, bad)["s"], clock["s"], bad)
        self.assertEqual(odds.level_odds(ss, OPEN - timedelta(hours=1), None, None, rest)["mode"], "plan")

    def test_a_price_time_that_is_not_a_time_is_stale_not_an_error(self):
        mid = OPEN + timedelta(hours=2)
        got = odds.level_odds([plan_sess("2026-12-10")], mid, {"price": 20100.0, "asof": "soon"}, None)
        self.assertEqual(got["mode"], "plan")

    def test_no_plan_is_unavailable(self):
        self.assertEqual(odds.level_odds([], OPEN, None, None)["status"], "unavailable")

    def test_the_component_samples_the_index_range_in_cash_hours_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = QuantComponent(workers=dict, root=Path(tmp), record_dirs=[], tradier=lambda: None, quiet=lambda n: True,
                               local=True, fetch=lambda m, tf, *_: [])
            mid = OPEN + timedelta(hours=1)
            self.assertIsNone(c.seen("NQ", {"price": 1.0, "asof": (OPEN - timedelta(hours=2)).isoformat()}, OPEN - timedelta(hours=1)))
            for px, k in ((100.0, 0), (104.0, 1), (98.0, 2)):
                at = mid + timedelta(minutes=k)
                got = c.seen("NQ", {"price": px, "asof": at.isoformat()}, at)
            self.assertEqual((got["low"], got["high"], got["n"], got["since"]), (98.0, 104.0, 3, mid.isoformat()))
            again = QuantComponent(workers=dict, root=Path(tmp), record_dirs=[], tradier=lambda: None, quiet=lambda n: True,
                                   local=True, fetch=lambda m, tf, *_: [])
            self.assertEqual(again.seen("NQ", None, mid)["high"], 104.0)                   # kept across a restart
            nxt = marketcal.rth_open_dt(date(2026, 12, 11)) + timedelta(minutes=5)
            self.assertEqual(again.seen("NQ", {"price": 200.0, "asof": nxt.isoformat()}, nxt)["low"], 200.0)   # a new day


EDGE = json.loads((ROOT / "studies" / "quant" / "v3.json").read_text(encoding="utf-8"))["edge"]


class Edge(unittest.TestCase):
    def test_inverse_normal_sidak_and_power(self):
        for p in (0.5, 0.8, 0.975, 0.999, 1e-6):
            self.assertAlmostEqual(stats.ncdf(edge.ninv(p)), p, delta=1e-12)
        self.assertAlmostEqual(edge.ninv(0.975), 1.959963984540054, places=10)
        self.assertAlmostEqual(edge.sidak_alpha(1), 0.05, places=15)
        self.assertAlmostEqual(1 - (1 - edge.sidak_alpha(9)) ** 9, 0.05, places=15)
        # by hand: [(1.95996 * 0.5 + 0.84162 * sqrt(0.24)) / 0.1]^2 = 193.8 -> 194
        self.assertEqual(edge.power_n(0.5, 0.6), 194)
        # at the verdict's own level with 9 tries (Sidak z = 2.7655): 323
        self.assertAlmostEqual(edge.ninv(1 - edge.sidak_alpha(9) / 2), 2.7655295843397534, places=9)
        self.assertEqual(edge.power_n(0.5, 0.6, edge.sidak_alpha(9)), 323)
        self.assertIsNone(edge.power_n(0.5, 0.5))

    def test_verdicts(self):
        self.assertEqual(edge.verdict(5, 10, 0.5, 30, 9)["verdict"], "too few (10)")
        hit = edge.verdict(80, 100, 0.5, 30, 9)
        self.assertEqual((hit["verdict"], hit["direction"]), ("edge", "above"))
        self.assertGreater(hit["z_sidak"], 1.96)                                    # wider than 95% with 9 tries
        self.assertEqual(hit["ci_sidak"], stats.wilson(80, 100, hit["z_sidak"]))
        self.assertEqual(edge.verdict(20, 100, 0.5, 30, 9)["direction"], "below")
        self.assertEqual(edge.verdict(58, 100, 0.5, 30, 9)["verdict"], "no edge found")
        self.assertAlmostEqual(edge.verdict(58, 100, 0.5, 30, 9)["luck"], 1 - 0.95 ** 9)

    def test_bias_row_counts_only_graded_calls(self):
        ss = [{"plan": {"session": f"2026-12-0{i}"}, "outcome": {"bias_hit": h}} for i, h in
              ((1, True), (2, None), (3, False), (4, True))]
        r = edge.bias_row(ss, EDGE["bias"], 9)
        self.assertEqual((r["k"], r["n"], r["first"], r["last"], r["needed"]), (2, 3, "2026-12-01", "2026-12-04", 323))

    def test_wall_rows_from_the_saved_studies(self):
        self.assertEqual(edge.wall_rows(None, "NQ")[0]["status"], "unavailable")
        st = {"markets": {"NQ": {"verdict": {"edge": ["level CW: more rejections than random levels"]}, "data_through": "2026-12-11",
                                 # the nearest level type is no wall: P2, 15 of 100 sessions. Neither wall shows its numbers
                                 "needs": [{"study": "level_reaction", "have": 15, "need": 100, "paused_since": "2026-11-20"}],
                                 "level_reaction": [{"type": "CW", "sessions": 52, "outcomes": {"reject": 28, "break": 12, "stall": 0}, "touches": 40, "reject": 0.7, "baseline": 0.5, "difference": 0.2,
                                                     "interval": [0.05, 0.35], "p_value": 0.01, "sessions_needed_80pct": 30},
                                                    {"type": "PW", "touches": 3, "small": True}]}}}
        cw, pw = edge.wall_rows(st, "NQ")
        self.assertEqual((cw["verdict"], cw["k"], cw["n"], cw["have_sessions"], cw["need_sessions"], cw["unit"], cw["paused_since"]),
                         ("edge", 28, 40, 52, 30, "sessions", "2026-11-20"))
        self.assertEqual((pw["verdict"], pw["n"], pw["needed"], pw["have_sessions"], pw["need_sessions"], pw["unit"]),
                         ("too few (3)", 3, 20, None, None, "touches"))
        self.assertEqual((cw["name"], pw["name"]), ("CW turns price back (first touch)", "PW turns price back (first touch)"))
        own = json.loads((ROOT / "studies" / "level_reaction" / "v2.json").read_text(encoding="utf-8"))["statistics"]["min_n"]
        self.assertEqual(edge.WALL_MIN_N, own)
        st["markets"]["NQ"]["level_reaction"][0].update(difference=0.0, sessions_needed_80pct=None)      # tested, and no number of sessions to name
        cw = edge.wall_rows(st, "NQ")[0]
        self.assertEqual((cw["n"], [cw.get(k) for k in ("needed", "need_sessions", "min_n")]), (40, [None] * 3))

    def test_quants_answer_says_why_its_wall_counts_differ(self):
        def sess(n, **more):
            return {"session": f"2026-12-{n:02d}", "market": "NQ", "status": "graded", "source": "tradier", "rebuilt": False, **more,
                    "plan": {"ref": 20000.0, "em": 200.0, "cw": 20200.0}, "outcome": {"high": 20250.0, "low": 19950.0, "close": 20100.0,
                                                                                    "bias_hit": None, "cw": {"touched": True, "held": True}}}
        with tempfile.TemporaryDirectory() as tmp:
            c = QuantComponent(workers=dict, root=Path(tmp), record_dirs=[], tradier=lambda: None, quiet=lambda n: True, local=True, state=Path(tmp))
            got = c.ledger_counts([sess(9), sess(10), sess(10, market="ES")], "NQ", "2026-12-10")
            w = got["walls"]["CW"]
            self.assertEqual((w["close"], w["day"], w["close_to_day"]["shown"], w["hour"]),
                             ({"k": 2, "n": 2}, {"k": 1, "n": 1}, {"k": -1, "n": -1}, None))          # the Edge tests' rows are not there: never waited for

    def test_signals_and_the_definition(self):
        out = edge.system_signals("NQ", [], None, {("NQ", "tradier"): ["2026-12-10"] * 40}, {}, EDGE, 9)
        rows = {r["key"]: r for r in out["rows"]}
        self.assertEqual(rows["band_width"]["verdict"], "ready to grade: not graded yet")
        self.assertEqual(rows["pin"]["verdict"], "too few (0)")
        for k, f in (("band_width", "band_width"), ("pin", "pin_forecast")):           # the minimum is the study's own
            own = json.loads((ROOT / "studies" / f / "v1.json").read_text(encoding="utf-8"))["statistics"]["min_n"]
            self.assertEqual(EDGE[k]["min_n"], own)
        tries = json.loads((ROOT / "studies" / "rules" / "tries.json").read_text(encoding="utf-8"))["tries"]
        self.assertIn(("bias_direction", 1), [(x["rule"], x["version"]) for x in tries])

    def test_the_component_reads_the_saved_studies_and_counts_in_a_thread(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "studies-joined.json").write_text(json.dumps({"unavailable": "test"}))
            c = QuantComponent(workers=dict, root=Path(tmp), record_dirs=[], tradier=lambda: None, quiet=lambda n: True,
                               local=True, fetch=lambda m, tf, *_: [], state=Path(tmp))
            first = c.edge_lab("NQ", [])
            self.assertEqual(first["status"], "ok")
            c.recount()                                                     # what the thread runs
            rows = {r["key"]: r for r in c.edge_lab("NQ", [])["rows"]}
            self.assertEqual(rows["pin"]["verdict"], "too few (0)")
            self.assertIsNotNone(rows["pin"]["counted_at"])
            self.assertEqual(rows["cw"]["why"], "test")
            st = {r["key"]: r for r in c.edge_lab("NQ", [])["strategies"]}
            self.assertEqual(st["opening_range"]["why"], "test")       # the saved studies' own reason
            self.assertEqual(st["ndx_spx_pair"]["status"], "unavailable")


class Page(unittest.TestCase):
    HTML = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
    JS = page_js()

    def test_the_tab_its_view_and_its_sizes(self):
        self.assertIn('data-p="quant"', self.HTML)
        self.assertIn('<div id="quantView" hidden>', self.HTML)
        self.assertIn('"quant", "Quant", "QNT"', self.JS)
        self.assertRegex(self.JS, r"quantView:\[(\d+,){8}\d+\]")   # nine cards

    def test_the_hosted_site_says_local_only(self):
        self.assertIn('if(STATIC || !API.quant){ quant = {status: "unavailable", why: "computed on this PC only"}', self.JS)

    def test_the_definition_is_versioned(self):
        d = json.loads((ROOT / "studies" / "quant" / "v1.json").read_text(encoding="utf-8"))
        self.assertEqual(d["version"], 1)
        self.assertEqual(d["vol"]["garch"]["sessions"], desk.GARCH_N)
        self.assertEqual(d["vol"]["min_cover"], desk.MIN_COVER)
        v2 = json.loads((ROOT / "studies" / "quant" / "v2.json").read_text(encoding="utf-8"))
        self.assertEqual(v2["version"], 2)
        self.assertEqual({k: v2[k] for k in ("vol", "dist")}, {k: d[k] for k in ("vol", "dist")})     # v2 only adds
        self.assertIn("odds", v2)
        from gexpro import quant
        self.assertEqual((quant.DEF_PATH.name, quant.VERSION), ("v18.json", "quant-v18"))
        # v9 only points the band-width row at band_width v2 (bands-v2 rows); every other section is v8's
        v8, v9 = (json.loads((ROOT / "studies" / "quant" / f).read_text(encoding="utf-8")) for f in ("v8.json", "v9.json"))
        self.assertEqual(v9["version"], 9)
        for k in v8:
            if k not in ("version", "written", "changes", "edge"):
                self.assertEqual(v9[k], v8[k], k)
        self.assertEqual({k: v for k, v in v9["edge"].items() if k != "band_width"},
                         {k: v for k, v in v8["edge"].items() if k != "band_width"})
        self.assertEqual(v9["edge"]["band_width"], {"file": "studies/band_width/v2.json", "min_n": 40})
        own = json.loads((ROOT / v9["edge"]["band_width"]["file"]).read_text(encoding="utf-8"))["statistics"]["min_n"]
        self.assertEqual(v9["edge"]["band_width"]["min_n"], own)
        # v10 corrects the bars and the Vol desk's window; the panels that use neither are v9's
        v10 = json.loads((ROOT / "studies" / "quant" / "v10.json").read_text(encoding="utf-8"))
        self.assertEqual({k for k in v10 if v10[k] != v9.get(k)}, {"version", "written", "changes", "vol", "dist", "regime"})
        self.assertEqual(v10["vol"]["min_cover"], desk.MIN_COVER)
        # v11 only changes where the live odds' move comes from
        v11 = json.loads((ROOT / "studies" / "quant" / "v11.json").read_text(encoding="utf-8"))
        self.assertEqual({k for k in v11 if v11[k] != v10.get(k)}, {"version", "changes", "odds"})
        self.assertEqual({k for k in v11["odds"] if v11["odds"][k] != v10["odds"].get(k)}, {"live"})
        # v12 only drops two panels
        v12 = json.loads((ROOT / "studies" / "quant" / "v12.json").read_text(encoding="utf-8"))
        self.assertEqual(set(v11) - set(v12), {"risk", "dist"})
        self.assertEqual({k for k in v12 if v12[k] != v11.get(k)}, {"version", "changes"})
        # v13 only changes which record the plans come from; the Edge lab's registered bias test is untouched
        v13 = json.loads((ROOT / "studies" / "quant" / "v13.json").read_text(encoding="utf-8"))
        self.assertEqual({k for k in v13 if v13[k] != v12.get(k)}, {"version", "written", "changes", "vol", "odds"})
        self.assertEqual({k for k in v13["vol"] if v13["vol"][k] != v12["vol"].get(k)}, {"implied"})
        self.assertEqual({k for k in v13["odds"] if v13["odds"][k] != v12["odds"].get(k)}, {"plans"})
        # v14 only gives the odds the session's part of a close-to-close move
        v14 = json.loads((ROOT / "studies" / "quant" / "v14.json").read_text(encoding="utf-8"))
        self.assertEqual({k for k in v14 if v14[k] != v13.get(k)}, {"version", "changes", "odds", "day"})
        self.assertEqual({k for k in v14["odds"] if v14["odds"][k] != v13["odds"].get(k)}, {"model", "live"})
        self.assertEqual({k for k in v14["day"] if v14["day"][k] != v13["day"].get(k)}, {"model"})
        self.assertIn("times %.2f for a plan whose em counts from the last cash close" % odds.SESSION_PART, v14["odds"]["model"])
        self.assertIn("s = %.2f (em.daily_points / ref)" % odds.SESSION_PART, v14["day"]["model"])
        # v15 only points the band-width row at band_width v3 (bands-v3 rows)
        v15 = json.loads((ROOT / "studies" / "quant" / "v15.json").read_text(encoding="utf-8"))
        self.assertEqual({k for k in v15 if v15[k] != v14.get(k)}, {"version", "written", "changes", "edge"})
        self.assertEqual({k for k in v15["edge"] if v15["edge"][k] != v14["edge"].get(k)}, {"band_width"})
        self.assertEqual(v15["edge"]["band_width"], {"file": "studies/band_width/v3.json", "min_n": 40})
        self.assertEqual(json.loads((ROOT / "studies" / "band_width" / "v3.json").read_text(encoding="utf-8"))["statistics"]["min_n"], 40)
        # v16 only says which moves the Vol desk counts
        v16 = json.loads((ROOT / "studies" / "quant" / "v16.json").read_text(encoding="utf-8"))
        self.assertEqual({k for k in v16 if v16[k] != v15.get(k)}, {"version", "written", "changes", "vol", "options"})
        self.assertEqual({k for k in v16["options"] if v16["options"][k] != v15["options"].get(k)}, {"spot_check"})       # an example's words
        self.assertEqual({k for k in v16["vol"] if v16["vol"][k] != v15["vol"].get(k)}, {"implied"})
        self.assertIn("one with %d hours or more in it" % desk.WHOLE_H, v16["vol"]["implied"])


class RecountsOneMoment(unittest.TestCase):
    def test_a_grade_saved_between_the_two_readings_is_not_a_difference(self):
        # 24 Dec 2026: the record was graded between the recount's reading and the tab's: a false "3 MISMATCH"
        from tools.verify_quant import same_moment
        disk = {"close": None}

        def theirs():
            disk["close"] = 7430.93
            return dict(disk)
        self.assertEqual(same_moment(lambda: dict(disk), theirs), ({"close": 7430.93}, {"close": 7430.93}))

    def test_a_real_difference_stays(self):
        from tools.verify_quant import same_moment
        self.assertEqual(same_moment(lambda: 1, lambda: 2), (1, 2))


if __name__ == "__main__":
    unittest.main()
