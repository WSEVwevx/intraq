"""tools/verify_greeks.py: vanna, charm, the charm clock and the reaction counts on made-up cases whose answer is known by hand,
then beside the app's own numbers for a made-up chain and made-up candles."""
import contextlib
import io
import json
import math
import os
import random
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from statistics import NormalDist
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gexsys import clock as app_clock, engine, extras, marketcal, session  # noqa: E402
from gexsys.models import OptionType  # noqa: E402
from gexsys.providers.synthetic import make_chain  # noqa: E402
from tools import verify_greeks as G  # noqa: E402

N, YEAR = NormalDist(), 365 * 86400.0


def et(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=marketcal.NY)


def option(call, k, exp, at, oi=10.0, iv=0.2, sym="SPX", c=1.0, df=1.0, slot=None):
    return {"call": call, "k": k, "slot": k if slot is None else slot, "exp": exp, "t": (exp - at).total_seconds() / YEAR, "oi": oi, "m": 100.0, "iv": iv,
            "sym": sym, "fit": {"c": c, "df": df}}


class OneOption(unittest.TestCase):
    def test_at_the_money_without_rates_by_hand(self):
        # s = k, no rates, 20% for a year: d1 = 0.1, d2 = -0.1; vanna = n(0.1) x 0.1 / 0.2; delta N(v sqrt(t) / 2) falls by n(0.1) x 0.2 / 4
        vanna, charm = G.closed(True, 100.0, 100.0, 1.0, 0.0, 0.0, 0.2)
        self.assertAlmostEqual(vanna, N.pdf(0.1) * 0.5, 14)
        self.assertAlmostEqual(charm, -N.pdf(0.1) * 0.05, 14)

    def test_the_textbooks_form(self):
        s, k, t, r, q, v = 7400.0, 7450.0, 0.02, 0.04, 0.013, 0.15
        d1 = (math.log(s / k) + (r - q + v * v / 2) * t) / (v * math.sqrt(t))
        d2 = d1 - v * math.sqrt(t)
        shared = math.exp(-q * t) * N.pdf(d1) * (2 * (r - q) * t - d2 * v * math.sqrt(t)) / (2 * t * v * math.sqrt(t))
        for call, own in ((True, q * math.exp(-q * t) * N.cdf(d1)), (False, -q * math.exp(-q * t) * N.cdf(-d1))):
            vanna, charm = G.closed(call, s, k, t, r - q, r, v)
            self.assertAlmostEqual(vanna, -math.exp(-q * t) * N.pdf(d1) * d2 / v, 12)
            self.assertAlmostEqual(charm, own - shared, 10)

    def test_a_put_and_a_call_differ_by_the_yield_alone(self):
        a = (7400.0, 7300.0, 0.05, 0.027, 0.04, 0.2)
        (v1, c1), (v2, c2) = G.closed(True, *a), G.closed(False, *a)
        self.assertEqual(v1, v2)
        self.assertAlmostEqual(c1 - c2, 0.013 * math.exp(-0.013 * 0.05), 12)          # their deltas are e^(-qt) apart

    def test_the_differences_of_the_price_give_the_same(self):
        for call in (True, False):
            for minutes in (1, 15, 390, 10_000, 60_000):
                t = minutes * 60 / YEAR
                sd = 0.15 * math.sqrt(t)
                for z in (-3, -1, -0.2, 0, 0.5, 2):
                    a = (call, 27800.0, 27800.0 * math.exp(z * sd), t, 0.033, 0.04, 0.15)
                    for x, y, big in zip(G.closed(*a), G.differences(*a), (1 / 0.15, 1 / t)):
                        self.assertLess(abs(x - y), G.TOL_FORMULA * big, (minutes, z))


class Chain(unittest.TestCase):
    AT = et(2026, 12, 9, 10, 5)

    def test_the_sums_by_hand(self):
        far = et(2027, 1, 15, 16)
        use = [option(True, 27900.0, far, self.AT, oi=300, iv=0.18, sym="NDX"), option(False, 27500.0, far, self.AT, oi=500, iv=0.22, sym="QQQ")]
        got, s, t = G.second_order(use, 27800.0), 27800.0, use[0]["t"]
        want = []
        for k, v, q, oi, sign in ((27900.0, 0.18, 0.007, 300, 1), (27500.0, 0.22, 0.006, 500, -1)):          # each product's own yield
            d1 = (math.log(s / k) + (0.04 - q + v * v / 2) * t) / (v * math.sqrt(t))
            want.append(sign * oi * 100 * s * 0.01 * -math.exp(-q * t) * N.pdf(d1) * (d1 - v * math.sqrt(t)) / v)
        self.assertAlmostEqual(got["vanna"][0] / sum(want), 1.0, 12)
        self.assertAlmostEqual(got["vanna"][1] / sum(map(abs, want)), 1.0, 12)
        self.assertLess(abs(got["charm"][0] - got["charm"][2]), 1e-5 * got["charm"][1])

    def test_the_clocks_times(self):
        hm = lambda t: [x.astimezone(marketcal.NY).strftime("%H:%M") for x in G.times(t)]
        self.assertEqual(hm(self.AT), ["10:35", "11:00", "12:00", "13:00", "14:00", "15:00", "15:45", "15:59"])
        self.assertEqual(hm(et(2026, 12, 9, 6)), ["10:00", "11:00", "12:00", "13:00", "14:00", "15:00", "15:45", "15:59"])
        self.assertEqual(hm(et(2026, 11, 27, 10, 5)), ["10:35", "11:00", "12:00", "12:45", "12:59"])           # closes at 1:00 PM ET
        self.assertEqual((hm(et(2026, 12, 9, 15, 20)), hm(et(2026, 12, 9, 15, 50))), (["15:45", "15:59"], ["15:59"]))
        self.assertEqual((hm(et(2026, 12, 9, 15, 59)), hm(et(2026, 12, 12, 11))), ([], []))                     # over; a Saturday

    def test_an_option_that_ends_drops_out_and_time_alone_moves_the_rest(self):
        at = et(2026, 12, 18, 9, 0)
        use = [option(True, 7400.0, et(2026, 12, 18, 9, 30), at), option(True, 7400.0, et(2026, 12, 18, 16), at)]
        got = G.clock(use, 7400.0, at, {"CW": 7400.0, "PW": 7000.0}, 60.0, "SPX")["horizons"]
        self.assertEqual({h["contracts"] for h in got}, {1})                             # the first ended at the open
        g = lambda left: N.pdf(0.1 * math.sqrt(left / YEAR)) / math.sqrt(left)          # at the money: n(v sqrt(t) / 2) / sqrt(t)
        now = g(1800) + g(7 * 3600)
        self.assertAlmostEqual(got[0]["levels"]["CW"], g(6 * 3600) / now - 1, 12)
        self.assertAlmostEqual(got[-1]["levels"]["CW"], g(60) / now - 1, 12)             # a minute left at the close - 1 min
        self.assertIsNone(got[0]["levels"]["PW"])                                        # nothing there now: no change of it

    def test_the_carry_shortens_with_the_time(self):
        at, exp = et(2026, 12, 9, 10), et(2026, 12, 11, 10)
        (_, t, c, df), = G.aged([option(True, 7400.0, exp, at, c=1.0004, df=0.9998)], et(2026, 12, 10, 10))
        self.assertAlmostEqual(t, 1 / 365, 15)
        self.assertAlmostEqual(c, math.sqrt(1.0004), 14)
        self.assertAlmostEqual(df, math.sqrt(0.9998), 14)

    def test_zero_gamma_between_a_call_and_a_put(self):
        # the same size and volatility: their gammas are equal where one is as far above as the other is below, sqrt(k1 k2) e^(-v^2 t / 2)
        at, exp = et(2026, 12, 9, 10), et(2026, 12, 30, 16)
        use = [option(True, 7600.0, exp, at), option(False, 7300.0, exp, at)]
        want = math.sqrt(7600.0 * 7300.0) * math.exp(-0.04 * use[0]["t"] / 2)
        self.assertLess(abs(G.crossing(G.aged(use, at), 7400.0) - want), 0.01)
        self.assertIsNone(G.crossing(G.aged(use[:1], at), 7400.0))

    def test_a_bands_width(self):
        self.assertEqual([G.width(s) for s in (7400.0, 26000.0, 27800.0)], [10, 25, 40])

    def test_a_wall_waits_for_five_percent(self):
        rule = lambda sides, was: G.walls_allowed(sides, was, 10.0, 1e-4)
        self.assertEqual(rule({100.0: 10.0, 150.0: 10.4}, 100.0), {100.0})
        self.assertEqual(rule({100.0: 10.0, 150.0: 10.6}, 100.0), {150.0})
        self.assertEqual(rule({100.0: 10.0, 150.0: 10.5001}, 100.0), {100.0, 150.0})             # as good as 5%
        self.assertEqual(rule({100.0: 10.0, 110.0: 99.0}, 100.0), {100.0})                       # one step away: held
        self.assertEqual(rule({100.0: 6.0, 110.0: 5.0, 150.0: 10.6}, 100.0), {100.0})            # with its neighbour 11
        self.assertEqual((rule({100.0: 1.0}, None), rule({100.0: 1.0}, 300.0), rule({}, 100.0)), ({100.0}, {100.0}, {None}))


class BesideTheApp(unittest.TestCase):
    """The app's own numbers for a made-up chain, every contract on a carry of its own."""
    @classmethod
    def setUpClass(cls):
        cls.snap, cfg = make_chain("SPX", dtes=(0, 1, 3, 7, 14), n_strikes=30), engine.EngineConfig(recompute_greeks="always")
        cls.res = engine.compute(cls.snap, cfg)
        cls.res.rows = [replace(r, carry=(math.exp(0.031 * r.t_years), math.exp(-0.043 * r.t_years))) for r in cls.res.rows if r.iv]
        res = cls.res
        s, tilt = res.spot, max(res.by_strike, key=lambda k: abs(res.by_strike[k]["call"]))
        cls.app = {"ref_price": s, "asof": res.asof.isoformat(), "underlying": "SPX", "extras": {"greeks": extras.greek_exposures(cls.snap, res), "expected_move": {"daily_points": 0.01 * s}},
                   "clock": app_clock.clock(res, cls.snap, cfg, levels={"CW": max(tilt, s), "Ab1": tilt}, sigma=0.01 * s)}
        q = cls.snap.div_yield
        cls.use = [{"call": r.contract.option_type == OptionType.CALL, "k": r.contract.strike, "slot": r.contract.level_strike, "exp": r.contract.expiration, "t": r.t_years,
                    "oi": r.contract.open_interest, "m": r.contract.multiplier, "iv": r.iv, "sym": "SPX", "fit": {"c": r.carry[0], "df": r.carry[1]}} for r in res.rows]
        cls.held, G.chain.div = G.chain.div, lambda source: q

    @classmethod
    def tearDownClass(cls):
        G.chain.div = cls.held

    def rows(self, **change):
        app = json.loads(json.dumps(self.app))
        for path, f in change.items():
            at = app
            *way, last = path.split("__")
            for step in way:
                at = at[int(step) if step.isdigit() else step]
            at[last] = f(at[last])
        return {n: (ok, text) for n, ok, text in G.compare_chain(app, {"ref": self.res.spot, "use": self.use})}

    def test_all_the_same(self):
        got = self.rows()
        self.assertEqual({n: t for n, (ok, t) in got.items() if not ok}, {})
        for n in ("vanna", "charm", "clock times", "clock contracts", "clock net gamma", "clock flow", "clock zero gamma", "clock call wall", "clock put wall", "clock strengths", "clock pin"):
            self.assertIn(n, got)

    def test_each_wrong_number_is_found(self):
        greeks, h = "extras__greeks__", "clock__horizons__2__"
        for path, f, name in ((greeks + "vanna_usd_per_vol_pt", lambda v: v * 1.01, "vanna"), (greeks + "charm_usd_per_day", lambda v: -v, "charm"),
                              (greeks + "charm_flow_usd_per_day", lambda v: v + 1, "charm's hedge"), (h + "net", lambda v: v * 1.01, "clock net gamma"),
                              (h + "flow_per_hour", lambda v: v * 24, "clock flow"), (h + "contracts", lambda v: v - 1, "clock contracts"),
                              (h + "call_wall", lambda v: v + 5, "clock call wall"), (h + "levels__Ab1", lambda v: v + 0.01, "clock strengths"),
                              (h + "t", lambda v: "2026-10-20T17:01:00+00:00", "clock times"), ("clock__pin_candidate", lambda v: v + 25, "clock pin"),
                              ("ref_price", lambda v: v + 0.02, "reference"), ("clock__status", lambda v: "unavailable", "clock")):
            self.assertFalse(self.rows(**{path: f})[name][0], path)

    def test_the_set_rate_instead_of_each_expirys_own_would_be_found(self):
        mine, own = G.second_order(self.use, self.res.spot), {"vanna": 0.0, "charm": 0.0}
        for x in self.use:
            t = x["t"]
            v, c = G.closed(x["call"], self.res.spot, x["k"], t, math.log(x["fit"]["c"]) / t, -math.log(x["fit"]["df"]) / t, x["iv"])
            own["vanna"] += G.size(x) * self.res.spot * v * 0.01
            own["charm"] += G.size(x) * self.res.spot * c / 365
        self.assertGreater(abs(own["charm"] - mine["charm"][0]), G.TOL_SUM * mine["charm"][1])


class Reactions(unittest.TestCase):
    """Candles of 5 minutes from 10:00 AM ET on 9 Dec 2026, [t, open, high, low, close, volume], and a level at 100."""
    T0 = et(2026, 12, 9, 10).timestamp()

    def bars(self, *hlc):
        return [[self.T0 + 300 * i, c, h, lo, c, 0] for i, (h, lo, c) in enumerate(hlc)]

    def count(self, bars, levels=None, at=None):
        saved = levels or [(self.T0 - 60, 0, {"CW": 100.0})]
        return G.reactions(bars, saved, bars[-1][0] + 3600 if at is None else at)

    UP, FAR = (101.5, 101.0, 101.2), (103.0, 101.0, 102.0)

    def test_a_touch_from_above_that_held(self):
        got = self.count(self.bars(self.UP, (101.0, 100.01, 100.5), *[self.FAR] * 12))
        self.assertEqual(list(got), ["CW"])
        (settled, held, back), = got["CW"]
        self.assertEqual((settled, held, round(back, 6)), (True, True, 3.0))                       # 103 is 3 points back up

    def test_the_same_candles_are_no_touch_a_little_further_away(self):
        self.assertEqual(self.count(self.bars(self.UP, (101.0, 100.03, 100.5), *[self.FAR] * 12)), {})      # 0.02% of 100 is 0.02

    def test_a_close_beyond_breaks_it_a_wick_does_not(self):
        bars = lambda close: self.bars(self.UP, (101.0, 99.9, 100.5), (100.5, 98.0, close), *[self.FAR] * 11)
        self.assertTrue(self.count(bars(99.96))["CW"][0][1])                                       # 0.05% of 100 is 0.05
        self.assertFalse(self.count(bars(99.94))["CW"][0][1])

    def test_from_below_the_sides_are_turned(self):
        down = (99.0, 97.0, 98.0)
        (_, held, back), = self.count(self.bars((99.0, 98.0, 98.5), (99.99, 99.0, 99.5), *[down] * 12))["CW"]
        self.assertEqual((held, round(back, 6)), (True, 3.0))
        (_, held, _), = self.count(self.bars((99.0, 98.0, 98.5), (99.99, 99.0, 99.5), *[down] * 3, (100.2, 99.0, 100.06), *[down] * 8))["CW"]
        self.assertFalse(held)

    def test_six_candles_between_touches_twelve_to_judge(self):
        at_it = (100.5, 99.99, 100.2)
        got = self.count(self.bars(self.UP, *[at_it] * 7, *[self.FAR] * 12))["CW"]
        self.assertEqual(len(got), 2)                                                              # the first and the seventh after it
        got = self.count(self.bars(self.UP, at_it, *[self.FAR] * 12), at=self.T0 + 14 * 300 + 899)["CW"]
        self.assertEqual([x[0] for x in got], [False])                                             # its hour ended under 15 minutes before
        self.assertEqual(self.count(self.bars(self.UP, at_it, *[self.FAR] * 2)), {})

    def test_each_time_has_its_own_level_and_its_own_mapping(self):
        saved = [(self.T0 - 60, 0, {"CW": 100.0}), (self.T0 + 450, 0, {"CW": 105.0}), (self.T0 + 460, self.T0 + 9e9, {"CW": 101.0})]
        got = self.count(self.bars((103.0, 102.0, 102.5), (102.0, 100.5, 101.0), (102.0, 99.9, 101.0), *[(104.0, 99.9, 101.0)] * 12), saved)
        self.assertEqual(got, {})                      # at 100 only until the second candle ends; the third calculation's file came later

    def test_which_touches_may_be_counted_or_not(self):
        rows = [(True, True, 3.0), (True, False, 1.0), (True, True, 5.0), (False, True, 9.0)]
        yes, no = {"n": 3, "held": 2, "bounce": 4.0}, [{"n": 4, "held": 2, "bounce": 4.1}, {"n": 2, "held": 2, "bounce": 4.0}, {"n": 5, "held": 3, "bounce": 5.0},
                                                       {"n": 3, "held": 3, "bounce": 4.0}, {"n": 4, "held": 3, "bounce": 2.0}, {"n": 3, "held": 2, "bounce": None}]
        self.assertTrue(G.fits(yes, rows))
        self.assertTrue(G.fits({"n": 4, "held": 2, "bounce": 4.0}, rows) and G.fits({"n": 4, "held": 3, "bounce": 5.0}, rows))
        self.assertEqual([G.fits(x, rows) for x in no], [False] * len(no))
        self.assertTrue(G.fits({}, []) and G.fits({"n": 1, "held": 0, "bounce": None}, [(True, False, 1.0)]))
        self.assertFalse(G.fits({}, rows))

    def test_the_calculations_of_twelve_days_and_no_older_one(self):
        old, at = [(self.T0 - 60, 0, {"CW": 100.0})], self.T0 + 12 * 86400
        bars = self.bars(self.UP, (101.0, 100.01, 100.5), *[self.FAR] * 12)
        self.assertEqual(len(self.count(bars, old, at - 60)["CW"]), 1)                              # the level's calculation is 12 days old to the second
        self.assertEqual(self.count(bars, old, at - 59), {})
        self.assertEqual([G.begins(bars, old, x) for x in (at - 60, at - 59)], [self.T0 + 300, None])       # the first candle has none before it
        self.assertEqual(G.begins(bars, [(self.T0 + 301, 0, {})], at), self.T0 + 600)

    def test_levels_in_another_contracts_prices_are_not_used(self):
        """29 Dec 2026: the app counted levels of 17 Dec in December's prices on March's candles, and this recount did the same."""
        z6, h27 = "carry-model fair value for ESZ6 (r 4.00%, dividend 1.15%)", "measured ESH27.CME / ^GSPC basis (15-minute median to Dec 18, 9:40 AM ET)"
        said = [(et(2026, 12, 8, 10), z6, 1), (et(2026, 12, 17, 10), z6, 0), (et(2026, 12, 18, 9, 20), z6, 0), (et(2026, 12, 18, 9, 30), "measured ES=F / ^GSPC basis", 1),
                (et(2026, 12, 18, 9, 45), h27, 1), (et(2026, 12, 18, 9, 50), None, 1), (et(2027, 3, 11, 10), h27, 0)]
        with tempfile.TemporaryDirectory() as tmp:
            for t, words, _ in said:
                path = Path(tmp) / f"{t.astimezone(G.UTC):%Y%m%d}" / f"{t.astimezone(G.UTC):%H%M%S}.json"
                path.parent.mkdir(exist_ok=True)
                path.write_text(json.dumps({"asof": t.isoformat(), "status": "OK", "call_wall": {"price": 100.0}, "futures_map": {"factor": 1.0, "futures_ref_mode": words}}))
            self.assertEqual([x[0] for x in G.saved_levels(Path(tmp), said[0][0])], [t.timestamp() for t, _, used in said if used])

    def test_a_candle_after_the_count_is_not_in_it(self):
        bars = self.bars(self.UP, (101.0, 100.01, 100.5), *[self.FAR] * 5, (99.0, 98.0, 98.0), *[self.FAR] * 20)
        self.assertTrue(self.count(bars, at=self.T0 + 6 * 300)["CW"][0][1])
        self.assertFalse(self.count(bars, at=self.T0 + 7 * 300)["CW"][0][1])

    def test_beside_the_apps_counts_on_random_candles(self):
        rng, bars, saved, p, touches = random.Random(29), [], [], 28000.0, 0
        t0 = int(et(2026, 12, 8, 10).timestamp())
        for i in range(700):
            o = p
            path = [o] + [o := o + rng.gauss(0, 6) for _ in range(5)]
            p = path[-1]
            bars.append([t0 + 300 * i, path[0], max(path), min(path), p, 1])
        for j in range(0, 700, 9):
            near = bars[j][1] / 1.01
            asof = datetime.fromtimestamp(t0 + 300 * j - 20, marketcal.NY)
            side = lambda off: [{"price": round((near + off) / 5) * 5.0}]
            saved.append({"asof": asof.isoformat(), "status": "OK", "zero_gamma": {"price": near - 11.3}, "call_wall": {"price": near + 25}, "put_wall": {"price": near - 30},
                          "extras": {"nearest": {"ranked": {"call": side(20), "put": side(-20), "abs": side(5)}, "zero_gamma": None}}, "futures_map": {"factor": 1.01 + j * 1e-6, "offset": 0.5}})
        mine = [(datetime.fromisoformat(s["asof"]).timestamp(), 0, {k: v * s["futures_map"]["factor"] + 0.5 for k, v in G.levels_of(s).items()}) for s in saved]
        app = session.reaction_stats(saved, bars, 1.0)
        ok, wrong, touches, loose = G.counts_fit(app, G.reactions(bars, mine, bars[-1][0]))
        self.assertEqual((ok, wrong), (True, []))
        self.assertGreater(touches - loose, 100)
        app["CW"] = {"n": 1, "held": 1, "bounce": 5.0}
        self.assertEqual(G.counts_fit(app, G.reactions(bars, mine, bars[-1][0]))[1], ["CW"])


class Folder(unittest.TestCase):
    """A made-up data folder: a call wall at 100 since the evening before, one touch at 10:05 AM ET that held, its count made at noon."""
    T0, NOON = Reactions.T0, et(2026, 12, 9, 12).timestamp()
    ONE = {"CW": {"n": 1, "held": 1, "bounce": 3.0}}

    def base(self, stats=None, pastes=(), candles=True):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        for p in ("quant", "ledger/pastes/ES", "snapshots/ES-TRADIER/20261208"):
            (base / p).mkdir(parents=True)
        calc = {"asof": et(2026, 12, 8, 18, 30).isoformat(), "status": "OK", "call_wall": {"price": 100.0}, "futures_map": {"factor": 1.0}}
        path = base / "snapshots/ES-TRADIER/20261208/233000.json"
        path.write_text(json.dumps(calc))
        os.utime(path, (self.T0 - 9000, self.T0 - 9000))
        bars = Reactions("bars").bars(Reactions.UP, (101.0, 100.01, 100.5), *[Reactions.FAR] * 24)
        if candles:
            (base / "quant/contract-bars-ES.json").write_text(json.dumps(bars))
        if stats:
            (base / "snapshots/stats-ES-TRADIER.json").write_text(json.dumps(stats))
        (base / "ledger/pastes/ES/2026-12-09.jsonl").write_text("".join(json.dumps(dict(p, prov="TRADIER", calc_asof=et(2026, 12, 9, 12, 1).isoformat())) + "\n" for p in pastes))
        return base

    def counts(self, *a, **k):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            got = G.check_counts(self.base(*a, **k), "ES", 2, None)
        return *got, out.getvalue()

    def test_a_right_count_and_wrong_ones(self):
        good = {"at": self.NOON, "since": self.T0 + 300, "stats": self.ONE}
        paste = lambda s, slot="2026-12-09 12:00": {"slot": slot, "text": "GEX1;S=" + s, "counted": self.NOON}
        bad, left, text = self.counts(good, [paste("CW:1:1:3.0")])
        self.assertEqual((bad, left), ([], []), text)
        self.assertEqual(self.counts(dict(good, stats={"CW": {"n": 2, "held": 1, "bounce": 3.0}}))[0], ["ES reaction counts: those of Wed 12:00 PM ET: 1 touches, 0 not settled then; not CW"])
        self.assertIn("counts since", self.counts(dict(good, since=self.T0 + 600))[0][0])
        bad, _, _ = self.counts(good, [paste("CW:1:1:3.0"), paste("CW:1:0:", "2026-12-09 12:30")])
        self.assertEqual(bad, ["ES counts in the pastes: 1 of 2, 2026-12-09 12:00 to 2026-12-09 12:30 ET; not 2026-12-09 12:30"])

    def test_a_count_is_made_again_from_the_candles_it_had(self):
        """30 Dec 2026: Yahoo was hours late. A candle of the PC's own feed counts from when it was made until Yahoo's took its place."""
        bars = [[300 * i, 1.0, 1.0, 1.0, 1.0, 9] for i in (0, 1, 3)]
        own = [[300 * i, 2.0, 2.0, 2.0, 2.0, 0, made, gone] for i, made, gone in ((1, 5000.0, 8600.0), (2, 5000.0, None), (4, 8600.0, None))]
        had = lambda at: [(b[0] // 300, b[4]) for b in G.as_of(bars, own, at)]
        self.assertEqual(had(1400.0), [(0, 1.0), (1, 1.0), (3, 1.0)])
        self.assertEqual(had(4990.0), [(0, 1.0), (1, 2.0), (2, 2.0), (3, 1.0)])                            # its candles came seconds after its time
        self.assertEqual(had(8590.0), [(0, 1.0), (1, 1.0), (2, 2.0), (3, 1.0), (4, 2.0)])

    def test_counts_that_are_not_recounted_are_named(self):
        good = {"at": self.NOON, "since": self.T0 + 300, "stats": self.ONE}
        for a, k in (((good,), {"candles": False}), ((None,), {}), (({"at": self.NOON, "stats": self.ONE},), {})):
            bad, left, text = self.counts(*a, **k)
            self.assertEqual((bad, left), ([], ["ES reaction counts"]))
            self.assertIn("SKIP ES reaction counts", text)
        self.assertEqual(self.counts(good, [{"slot": "2026-12-09 12:00", "text": "GEX1;S=CW:9:9:9"}])[:2], ([], ["ES counts in 1 older pastes"]))

    def main(self, base, *more):
        out, real = io.StringIO(), G.check_chain
        def chain(b, m, a, answer):
            return real(b, m, a, answer) if m == "NQ" else (1, [], [])
        with contextlib.redirect_stdout(out), mock.patch.object(G, "check_chain", chain):
            self.assertEqual(G.main(["--no-app", "--base", str(base), *more]), 0)
        return out.getvalue().splitlines()[-1]

    def test_the_last_line_names_what_was_left_out(self):
        """29 Dec 2026: with one market and no candles at all the step said ALL MATCH and no more."""
        good = {"at": self.NOON, "since": self.T0 + 300, "stats": self.ONE}
        self.assertEqual(self.main(self.base(good, candles=False)), "ALL MATCH (not checked: NQ, ES reaction counts)")
        self.assertEqual(self.main(self.base(good), "--market", "ES"), "ALL MATCH")
        self.assertEqual(self.main(self.base(candles=False), "--market", "ES", "--no-counts"), "ALL MATCH")

    def test_the_clock_is_checked_on_a_pass_with_hours_left(self):
        """29 Dec 2026: after the close the 3:58 PM pass was taken, whose clock has one minute left."""
        base = self.base()
        day = base / "snapshots/ES-TRADIER/20261209"
        day.mkdir()
        for h, mi in ((11, 0), (14, 29), (14, 31), (15, 58), (16, 30)):
            t = et(2026, 12, 9, h, mi)
            (day / f"{t.astimezone(G.UTC):%H%M%S}.json").write_text(json.dumps({"asof": t.isoformat(), "status": "OK", "clock": {"status": "ok" if h < 16 else "unavailable"}}))
        got = G.newest_with_clock(day.parent)
        self.assertEqual(got["asof"], et(2026, 12, 9, 14, 29).isoformat())
        left = G.times(datetime.fromisoformat(got["asof"]))
        self.assertEqual([f"{t.astimezone(marketcal.NY):%H%M}" for t in left], ["1459", "1500", "1545", "1559"])
        self.assertTrue(G.whole_clock({"asof": et(2026, 12, 24, 11, 29).isoformat()}))              # a half day closes at 1 PM
        self.assertFalse(G.whole_clock({"asof": et(2026, 12, 24, 11, 31).isoformat()}))

    def test_an_app_that_does_not_answer_is_named(self):
        out, a = io.StringIO(), SimpleNamespace(raw=None, day=None, no_app=False, any_age=False)
        with contextlib.redirect_stdout(out), mock.patch.object(G.chain, "latest_session_snapshot", lambda *a, **k: None):
            self.assertEqual(G.check_chain(self.base(), "ES", a, None), (0, [], ["ES the app's answer and paste", "ES vanna and charm", "ES clock by the hour"]))


class Report(unittest.TestCase):
    def test_what_failed_is_told_again_at_the_end(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(G.show("NQ", [("vanna", True, "x"), ("charm", False, "+1.0e-02")]), ["NQ charm: +1.0e-02"])
        self.assertEqual(out.getvalue(), "  OK   vanna: x\n  FAIL charm: +1.0e-02\n")

    def test_nothing_there_is_never_a_match(self):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out):
            self.assertEqual(G.main(["--no-app", "--base", tmp]), 0)
        self.assertIn("NOTHING TO CHECK", out.getvalue())
        self.assertNotIn("ALL MATCH", out.getvalue())


class Paste(unittest.TestCase):
    def test_the_counts_field(self):
        text = "GEX1;fv=7;vxm=12.3;S=C1:10:7:18.5,P1:6:0:;H=x"
        self.assertEqual(G.counts_in(text), {"C1": {"n": 10, "held": 7, "bounce": 18.5}, "P1": {"n": 6, "held": 0, "bounce": None}})
        self.assertEqual((G.counts_in("GEX1;S="), G.counts_in("GEX1;H=x"), G.token(text, "vxm")), ({}, None, "12.3"))
        self.assertEqual(G.counts_in("S=" + session.stats_token({"C1": {"n": 3, "held": 1, "bounce": 4.5}})), {"C1": {"n": 3, "held": 1, "bounce": 4.5}})


if __name__ == "__main__":
    unittest.main()
