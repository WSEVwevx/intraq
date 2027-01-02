"""tools/verify_bands.py and its recount (tools/bands_recount.py, the verifier's, written from docs/METHODOLOGY.md 4f, 4, 4a
and 4b alone), on made-up numbers only: the recount's pieces against numbers worked out by hand, and the whole tool against
gexsys.bands.compute on a made-up day of saved Tradier answers, every group on. It must also catch a changed band.
Tolerances are the tool's, fixed before the first run: seed, counts and strike levels exact; ZG and flip relative 1e-6."""
import contextlib
import copy
import gzip
import io
import json
import math
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
try:
    import numpy as np
except ImportError:                    # GitHub's first test step has no numpy: the bands are local only
    np = None
NEEDS_NP = unittest.skipIf(np is None, "numpy is not installed")

from gexsys import bands as B, levels, marketcal as mc  # noqa: E402
from gexsys.providers.tradier_raw import RawStore  # noqa: E402
import verify_bands as V  # noqa: E402

UTC = timezone.utc
YEAR = 365 * 86400.0


def et(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=mc.NY)


def price(F, K, T, vol, call, DF=1.0):
    """This test's own Black-76, out of the money or not."""
    n = lambda x: 0.5 * math.erfc(-x / math.sqrt(2.0))
    d1 = (math.log(F / K) + vol * vol * T / 2) / (vol * math.sqrt(T))
    c = DF * (F * n(d1) - K * n(d1 - vol * math.sqrt(T)))
    return c if call else c - DF * (F - K)


# ------------------------------------------------------------------------------------------ the pieces, by hand
def expiry(quotes, root="SPXW", F=100.0, df=1.0, t=0.25, exp=et(2026, 10, 23, 16)):
    """One expiry as the tool hands it over: quotes {strike: (bid, ask, the bid's time) of its out-of-the-money option}."""
    return {"root": root, "expiry": exp.isoformat(), "forward": F, "df": df, "t": t,
            "options": [[K, "C" if K >= F else "P", b, a, s.isoformat() if s else None] for K, (b, a, s) in quotes.items()]}


def tight(vols, T=0.25, F=100.0, DF=1.0, at=None):
    """{strike: a quote a hair wide around the price at that volatility}"""
    return {K: (p * (1 - 1e-6), p * (1 + 1e-6), at) for K, v in vols.items() for p in [price(F, K, T, v, K >= F, DF)]}


@NEEDS_NP
class OneVolatilityPerStrike(unittest.TestCase):
    """4b: quote, between, beyond."""
    NOW = et(2026, 10, 20, 11)

    def vols(self, e, now=None):
        from bands_recount import Smiles
        sm = Smiles([e], now or self.NOW)
        return sm, {K: float(v) for (_, _, K), v in zip(sm.index, sm.at(sm.v0))}

    def test_between_two_quoted_strikes_a_straight_line(self):
        q = tight({90.0: .30, 100.0: .20, 110.0: .24})
        p = price(100.0, 105.0, .25, .5, True)
        q[105.0] = (p * .4, p * 1.6, None)                              # two-sided, but worth far more than 5 points
        sm, v = self.vols(expiry(q))
        self.assertEqual(len(sm.q), 3)
        self.assertAlmostEqual(v[90.0], .30, places=9)
        self.assertAlmostEqual(v[105.0], .22, places=9)                 # half way from .20 to .24

    def test_past_the_last_the_slope_of_the_six_last(self):
        q = tight({100.0: .20, 105.0: .21, 110.0: .23, 115.0: .22, 120.0: .25, 125.0: .27, 130.0: .26})
        line = lambda K: .26 + (K - 130) / 437.5                        # by hand: Sxy = 1, Sxx = 437.5 over 105 ... 130
        q[140.0] = (0.0, 0.0, None)                                     # nothing quoted: the line, .2829
        q[150.0] = (0.0, price(100.0, 150.0, .25, .27, True), None)     # its ask is worth .27, the line says .3057
        q[155.0] = (0.0, price(100.0, 155.0, .25, .40, True), None)     # its ask is worth more: the line, .3171
        q[135.0] = (0.0, price(100.0, 135.0, .25, .12, True), None)     # worth .12: never under half of the last one's
        _, v = self.vols(expiry(q))
        for K, want in ((140.0, line(140)), (150.0, .27), (155.0, line(155)), (135.0, .13)):
            self.assertAlmostEqual(v[K], want, places=8, msg=K)

    def test_one_quoted_strike_is_flat_and_nothing_passes_500_percent(self):
        _, v = self.vols(expiry({**tight({100.0: .20}), 90.0: (0.0, 0.0, None), 120.0: (0.0, 0.0, None)}))
        self.assertAlmostEqual(v[90.0], .20, places=9)
        self.assertAlmostEqual(v[120.0], .20, places=9)
        _, v = self.vols(expiry({**tight({100.0: 4.0, 110.0: 4.8}, T=.0005), 120.0: (0.0, 0.0, None)}, t=.0005))
        self.assertEqual(v[120.0], 5.0)                                 # the line says 5.6

    def test_an_expiry_without_a_quoted_strike_has_none(self):
        sm, v = self.vols(expiry({100.0: (0.0, 1.0, None), 105.0: (0.0, 0.5, None)}))
        self.assertEqual(len(sm.q), 0)
        self.assertTrue(all(math.isnan(x) for x in v.values()))
        self.assertFalse(sm.has.any())

    def test_when_a_quote_was_made(self):
        from bands_recount import quote_time
        day, night, iso = et(2026, 10, 20, 11), et(2026, 10, 21, 2), lambda t: t.isoformat()
        exp = et(2026, 10, 23, 16)
        close = et(2026, 10, 20, 16)
        for root, stamp, now, want in (
                ("SPXW", iso(et(2026, 10, 20, 10)), day, day),                      # in the session: now
                ("SPXW", iso(et(2026, 10, 21, 1)), night, et(2026, 10, 21, 1)),     # it trades at night: its stamp
                ("SPXW", iso(et(2026, 10, 20, 12)), night, close),                  # never before the last close
                ("SPXW", iso(et(2026, 10, 21, 3)), night, night),                   # never after now
                ("NDXP", iso(et(2026, 10, 20, 20)), night, close + timedelta(minutes=15)),     # stamped anew: no new quote
                ("QQQ", iso(et(2026, 10, 20, 16, 10)), night, et(2026, 10, 20, 16, 10)),
                ("SPXW", None, night, close)):
            self.assertEqual(quote_time(root, exp, stamp, now), want, (root, stamp, now))
        # an AM-settled monthly stops trading at 5 PM the evening before
        self.assertEqual(quote_time("SPX", et(2026, 10, 16, 9, 30), iso(et(2026, 10, 15, 21)), et(2026, 10, 16, 8)),
                         et(2026, 10, 15, 17))

    def test_a_night_quote_is_solved_over_its_own_time(self):
        now, exp = et(2026, 10, 21, 2), et(2026, 10, 21, 16)
        T, Tq = 14 * 3600 / YEAR, 16 * 3600 / YEAR                      # quoted at midnight, two hours ago
        df = .9999
        e = expiry(tight({99.0: .22, 101.0: .18}, T=Tq, DF=df ** (Tq / T), at=et(2026, 10, 21, 0)), df=df, t=T, exp=exp)
        _, v = self.vols(e, now)
        self.assertAlmostEqual(v[99.0], .22, places=8)
        self.assertAlmostEqual(v[101.0], .18, places=8)

    def test_from_7_30_the_etfs_quotes_are_this_mornings_when_five_strikes_say_so(self):
        now, exp = et(2026, 10, 21, 9, 20), et(2026, 10, 21, 16)
        T = 6 * 3600 / YEAR + 40 * 60 / YEAR
        for n, asked in ((5, now), (4, et(2026, 10, 20, 16, 15))):
            Tq = (exp - asked).total_seconds() / YEAR
            opts, F = [], 600.0
            for i in range(6):
                K = 598.0 + i
                at = et(2026, 10, 21, 7, 45) if i < n else et(2026, 10, 20, 16, 14)
                for call in (True, False):
                    p = price(F, K, Tq, .20, call)
                    opts.append([K, "C" if call else "P", p * .9999, p * 1.0001, at.isoformat()])
            sm, v = self.vols({"root": "QQQ", "expiry": exp.isoformat(), "forward": F, "df": 1.0, "t": T, "options": opts}, now)
            self.assertAlmostEqual(v[599.0], .20, places=6, msg=n)      # a quote of now, or one of 4:15 PM the day before
            self.assertEqual(len(sm.q), n if n == 5 else 6)             # the sixth, not stamped since 7:30, is no quote

    def test_a_draw_at_the_mid_is_the_point_and_a_price_without_a_volatility_is_refused(self):
        from bands_recount import Smiles
        vols = {90.0: .30, 95.0: .24, 100.0: .20, 105.0: .21, 110.0: .24}
        e = expiry({**tight(vols), 120.0: (0.0, 0.0, None)})
        sm = Smiles([e], self.NOW)
        v, refused = sm.draw(0.5 * (sm.bid + sm.ask))
        self.assertFalse(refused.any())
        np.testing.assert_allclose(v, list(vols.values()), rtol=1e-9)
        up = np.array([price(100.0, K, .25, x + .02, K >= 100) for K, x in vols.items()])
        v, refused = sm.draw(up)                                        # every strike two points up: so is the strike past them
        self.assertFalse(refused.any())
        np.testing.assert_allclose(sm.at(v) - sm.at(sm.v0), .02, atol=1e-9)
        up[2] = 200.0                                                   # above anything the option can be worth
        v, refused = sm.draw(up)
        self.assertEqual(refused.tolist(), [False, False, True, False, False])
        self.assertEqual(v[2], sm.v0[2])


@NEEDS_NP
class ReadOffItsSister(unittest.TestCase):
    """4b: an expiry whose own quotes are of an earlier session takes the other product's volatilities, at the same share of
    the forward. NDXP on QQQ's, the morning of Wed 21 Oct 2026; every number made up."""
    NOW, EXP = et(2026, 10, 21, 8), et(2026, 10, 21, 16)
    HERS = {570.0: .34, 576.0: .30, 582.0: .27, 588.0: .25, 594.0: .22, 600.0: .20, 606.0: .19, 612.0: .21}      # F 600
    AT = {"beyond": 624.0, "far": 700.0, "between": 591.0, "on one": 606.0}                 # NDXP's strikes, by her share

    def two(self, hers=HERS, now=NOW, exp=EXP, stamp=et(2026, 10, 21, 7, 40), own=et(2026, 10, 20, 16, 14), roots=("NDXP", "QQQ")):
        """(the volatilities by NDXP strike, the smiles): NDXP's own quotes say 50% and its forward, 24,000 when they were made,
        is 24,120 now."""
        from bands_recount import Smiles, quote_time
        quote = lambda p, at: (p * .99999, p * 1.00001, at.isoformat())
        years = lambda root, at: (exp - (now if root == roots[1] and mc.etf_quotes_from(now) else quote_time(root, exp, at.isoformat(), now))
                                  ).total_seconds() / YEAR
        chain = [{"root": roots[1], "expiry": exp.isoformat(), "forward": 600.0, "df": 1.0, "t": (exp - now).total_seconds() / YEAR,
                  "options": [[K, "C" if call else "P", *quote(price(600.0, K, years(roots[1], stamp), v, call), stamp)]
                              for K, v in hers.items() for call in (True, False)]},
                 {"root": roots[0], "expiry": exp.isoformat(), "forward": 24000.0, "df": 1.0, "t": (exp - now).total_seconds() / YEAR,
                  "options": [[K, "C" if K >= 24000 else "P", *quote(price(24000.0, K, years(roots[0], own), .5, K >= 24000), own)]
                              for K in (24120.0 / 600 * x for x in sorted(self.AT.values()))]}]
        sm = Smiles(chain, now, {(roots[0], exp.isoformat()): 24120.0})
        v = sm.at(sm.v0)
        return {n: float(v[sm.index[(roots[0], exp.isoformat(), 24120.0 / 600 * x)]]) for n, x in self.AT.items()}, sm

    def test_her_volatilities_at_the_same_share_of_the_forward(self):
        v, sm = self.two()
        self.assertEqual(sm.lent, {("NDXP", self.EXP.isoformat()): "QQQ"})
        self.assertAlmostEqual(v["between"], .235, places=8)            # half way between .25 and .22
        self.assertAlmostEqual(v["on one"], .19, places=8)
        # by hand, over 582 ... 612: Sxy = -1.5, Sxx = 630. Its own ask is worth 50%, but holds nothing back either way
        self.assertAlmostEqual(v["beyond"], .21 - 12 * 1.5 / 630, places=7)
        self.assertAlmostEqual(v["far"], .105, places=8)                # the line says .0005: never under half of the last one's

    def test_it_draws_nothing_of_its_own(self):
        v, sm = self.two()
        self.assertEqual((len(sm.q), sm.etf_quoted), (8, 8))            # hers, once
        i = sm.index[("NDXP", self.EXP.isoformat(), 24120.0 / 600 * 591)]
        self.assertAlmostEqual(sm.at(sm.v0 + .02)[i], v["between"] + .02, places=12)       # and it follows them

    def test_who_reads_off_whom_and_when(self):
        few = dict(list(self.HERS.items())[:5])
        six = dict(list(self.HERS.items())[:6])
        night = dict(roots=("SPY", "SPXW"), now=et(2026, 10, 21, 2), own=et(2026, 10, 20, 16, 10))
        for want, why, k in (
                (True, "six of her strikes", dict(hers=six)), (False, "five", dict(hers=few)),
                (True, "6 days and 8 hours", dict(exp=et(2026, 10, 27, 16))), (False, "7 days and 8 hours", dict(exp=et(2026, 10, 28, 16))),
                (False, "before 7:30 QQQ's are the evening's too", dict(now=et(2026, 10, 21, 7, 29), stamp=et(2026, 10, 21, 6, 30))),
                (False, "in the session every quote is of now", dict(now=et(2026, 10, 21, 10))),
                (True, "SPY at night, on SPXW's of 8:30 PM", dict(night, stamp=et(2026, 10, 20, 20, 30))),
                (False, "SPXW's of the 5 PM bell", dict(night, stamp=et(2026, 10, 20, 17), now=et(2026, 10, 20, 18, 30))),
                (False, "4:59 PM: one session", dict(night, stamp=et(2026, 10, 20, 16, 50), now=et(2026, 10, 20, 16, 59))),
                (False, "NDX's morning settlement has no sister", dict(roots=("NDX", "QQQ")))):
            _, sm = self.two(**k)
            self.assertEqual(bool(sm.lent), want, why)
            self.assertEqual(len(sm.q), len(k.get("hers", self.HERS)) + (0 if want else len(self.AT)), why)


@NEEDS_NP
class OneSetPerSession(unittest.TestCase):
    """Section 6: what settles by 9:30 AM ET of the 45th day after the session's. Fri 20 Nov 2026 is that of Tue 6 Oct."""
    LISTED = [[r, mc.option_expiry_time(d, r).isoformat(), None] for d in (date(2026, 10, 5), date(2026, 10, 6), date(2026, 11, 18),
              date(2026, 11, 19), date(2026, 11, 20)) for r in (("SPX", "SPXW") if d.day == 20 else ("SPXW",))]

    def last(self, now):
        from bands_recount import basket
        return sorted((e[5:16], r) for r, e in basket(self.LISTED, now))[-1]

    def test_from_5_pm_the_evening_before_to_the_next_5_pm(self):
        self.assertEqual(self.last(et(2026, 10, 5, 16, 59)), ("11-18T16:00", "SPXW"))       # the 19th settles after 9:30 AM
        for now in (et(2026, 10, 5, 17), et(2026, 10, 6, 2), et(2026, 10, 6, 9, 29), et(2026, 10, 6, 9, 30), et(2026, 10, 6, 16, 59)):
            self.assertEqual(self.last(now), ("11-20T09:30", "SPX"), now)                     # the monthly, and not at the bell

    def test_a_weekend_belongs_to_monday(self):
        self.assertEqual({self.last(t) for t in (et(2026, 10, 2, 17), et(2026, 10, 3, 12), et(2026, 10, 5, 9))}, {("11-18T16:00", "SPXW")})
        self.assertEqual(self.last(et(2026, 10, 2, 16, 59)), ("10-06T16:00", "SPXW"))

    def test_what_has_settled_or_was_answered_after_it_is_out(self):
        from bands_recount import basket
        now, exp = et(2026, 10, 6, 15, 59), et(2026, 10, 6, 16)
        for asof, got, want in ((now, None, 1), (now, now, 1), (now, exp, 0), (exp, None, 0)):
            self.assertEqual(len(basket([["SPXW", exp.isoformat(), got.isoformat() if got else None]], asof)), want, (asof, got))

    def test_a_listed_date_without_a_chain_is_named(self):
        from bands_recount import not_asked
        inp = {"market": "ES", "listed": self.LISTED[:3], "dates": ["2026-10-06", "2026-11-18", "2026-11-19", "2026-11-20", "2026-12-18"]}
        self.assertEqual(not_asked(inp, et(2026, 10, 6, 10)), ["2026-11-19", "2026-11-20"])      # the 20th for its morning settlement
        self.assertEqual(not_asked(inp, et(2026, 10, 5, 10)), [])


@NEEDS_NP
class EachContractsOwnChange(unittest.TestCase):
    def test_by_hand(self):
        from bands_recount import oi_factors
        # three contracts of a past pair, 10 -> 20, 30 -> 30 and 60 -> 30: x 2, 1, 1/2, shares .1, .4, 1, F = 80 / 100
        a, b = np.array([10., 30., 60.]), np.array([20., 30., 30.])
        change, no = {"k": (b / a, np.cumsum(a) / a.sum(), b.sum() / a.sum())}, {"k": 1.0}
        oi, u = np.array([100., 50., 70.]), np.array([.05, .4, .9])
        f = oi_factors(change, {"k": np.array([0, 1]), "none": np.array([2])}, oi, u, no)
        # .05 takes the first (2); .4 is not below the share .4, so the third (1/2): 150 x .8 / (100 x 2 + 50 x .5) = .5333
        np.testing.assert_allclose(f, [2 * .8 * 150 / 225, .5 * .8 * 150 / 225, 1.0], rtol=1e-15)
        self.assertAlmostEqual((oi * f)[:2].sum(), .8 * 150, places=9)                # the bucket's total changes by F
        self.assertEqual(oi_factors(change, {"k": np.array([0, 1])}, oi, np.array([.1, .0999, 0.]), no)[0] /
                         oi_factors(change, {"k": np.array([0, 1])}, oi, np.array([.1, .0999, 0.]), no)[1], .5)

    def test_the_usual_growth_by_hand(self):
        from bands_recount import oi_factors, usual_growth
        one = lambda F: (np.array([1.]), np.array([1.]), F)
        g = usual_growth([{"change": {"k": one(2.), "z": one(.5)}}, {"change": {"k": one(8.)}}, {"change": {}}])
        self.assertAlmostEqual(g["k"], 4.0, places=12)                                # the root of 2 x 8: the third pair has none
        self.assertAlmostEqual(g["z"], .5, places=12)
        f = oi_factors({"k": one(2.)}, {"k": np.array([0, 1])}, np.array([10., 30.]), np.array([.2, .7]), g)
        np.testing.assert_allclose(f, .5, rtol=1e-12)                                 # half of what it usually does


@NEEDS_NP
class Ranking(unittest.TestCase):
    """The recount's ranking (4f: every strike takes part before any cap). 22 Dec 2026: a cap of 3 before the sums."""

    def test_a_cluster_whose_own_strike_is_fourth_can_be_ab1(self):
        from bands_recount import ranked
        k = np.array([6095.0, 6100.0, 6105.0, 6120.0, 6135.0, 6150.0])
        a = np.array([30.0, 80.0, 30.0, 90.0, 95.0, 100.0])
        # by hand: 6150, 6135, 6120 and 6100 are kept; 6095 and 6105 add to 6100: 80 + 30 + 30 = 140, the strongest
        self.assertEqual(ranked(k, a * 0, a, 6110.0, 10)["abs"], [6100.0, 6150.0, 6135.0])

    def test_the_same_order_as_the_app_on_random_strikes(self):
        from bands_recount import ranked
        rng = np.random.default_rng(22)
        for _ in range(300):
            k = np.arange(5800.0, 6400.0, 5.0)
            net, a = rng.normal(size=len(k)), rng.gamma(0.5, size=len(k))
            app = levels.ranked_levels({s: {"net": n, "abs": x} for s, n, x in zip(k, net, a)}, 6110.0,
                                       levels.RANK0_WINDOW, levels.RANK0_N)
            self.assertEqual(ranked(k, net, a, 6110.0, 10), {g: [x["price"] for x in v] for g, v in app.items()})


# ------------------------------------------------------------------------------- the whole tool, on a made-up day
DAY = date(2026, 10, 20)                                   # a Tuesday
EXPIRIES = (date(2026, 10, 20), date(2026, 10, 21), date(2026, 10, 23), date(2026, 10, 28), date(2026, 11, 20))
NO_QUOTES, MONTHLY = EXPIRIES[3], EXPIRIES[4]             # an expiry whose quotes say nothing; SPX and SPXW on one date
R, Q = 0.04, 0.013


def answers(now, S, etf, evening=None, vendor_age=timedelta(0), old=()):
    """What Tradier would have answered at `now`: [(path, params, body)]. evening: outside the session the index options' bids
    carry stamps of the night since then and the ETF's of this morning, but for the strikes `old`: the day before, 4:10 PM.
    vendor_age: how old the vendor's greeks are."""
    def option(root, K, d, call, F, tick, i):
        exp = mc.option_expiry_time(d, root)
        stamp = now if evening is None else evening + (now - evening) * ((i * 7 % 10) / 10)
        if evening is not None and root == "SPY":
            stamp = et(2026, 10, 20, 7, 31) + timedelta(minutes=i % 90) if K not in old else et(2026, 10, 19, 16, 10)
        T = max((exp - stamp).total_seconds() / YEAR, 60 / YEAR)
        x = math.log(K / F)
        vol = .17 - .35 * x + 2.2 * x * x
        p = price(F, K, T, vol, call, math.exp(-R * T))
        bid = max(0.0, math.floor(p / tick) * tick)
        ask = bid + tick
        if d == NO_QUOTES:                                 # asks alone: the whole expiry is "held"
            bid = 0.0
        elif i % 9 == 4 and abs(x) > .012:                 # a two-sided quote that says too little: "between"
            bid, ask = bid * .3, ask * 2.5
        if root == "SPY" and evening is not None and bid == 0:
            ask = 9.0                                      # says nothing about the volatility there
        oi = 0 if (i + call) % 7 == 0 else 20 + (i * 37 % 23) * 15 + int(1500 * math.exp(-(x / .02) ** 2)) * (2 if K % 50 == 0 else 1)
        greeks = now - vendor_age if evening is None else stamp
        return {"symbol": f"{root}{d:%y%m%d}{'C' if call else 'P'}{round(K * 1000):08d}", "root_symbol": root, "type": "option",
                "underlying": "SPY" if root == "SPY" else "SPX", "strike": K, "option_type": "call" if call else "put",
                "expiration_date": d.isoformat(), "expiration_type": "standard" if root == "SPX" else "weeklys",
                "contract_size": 100, "open_interest": oi, "volume": 1, "last": round(p, 2), "trade_date": 1, "bid": round(bid, 2),
                "ask": round(ask, 2), "bidsize": 5, "asksize": 5, "bid_date": int(stamp.timestamp() * 1000),
                "ask_date": int(stamp.timestamp() * 1000), "greeks": {"delta": 0.0, "gamma": 0.0, "mid_iv": vol + .003, "bid_iv": 0.0,
                "ask_iv": 0.0, "smv_vol": vol + .001, "updated_at": greeks.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")}}

    def chain(sym, d):
        out = []
        days = (mc.settlement_date(d) - mc.settlement_date(DAY)).days
        for root in (("SPY",) if sym == "SPY" else ("SPXW", "SPX") if d == MONTHLY else ("SPXW",)):
            base, step, tick = (etf, 2.0, .01) if root == "SPY" else (S, 25.0 if d != MONTHLY else 50.0, .05)
            F = base * math.exp(R * days / 365 - (0.0 if root == "SPY" else Q * days / 365))
            mid = round(base / step) * step
            for i in range(-24, 25):
                for call in (True, False):
                    out.append(option(root, mid + i * step, d, call, F, tick, i + 24))
        return {"options": {"option": out}}

    def quote(sym, p):
        ms = int(now.timestamp() * 1000)
        return {"symbol": sym, "description": sym, "type": "index" if sym == "SPX" else "etf", "last": p, "bid": p, "ask": p,
                "open": p, "high": p, "low": p, "close": None, "prevclose": p, "volume": 1, "trade_date": ms, "bid_date": ms,
                "ask_date": ms}
    got = [("/markets/quotes", {"symbols": "SPX,SPY"}, {"quotes": {"quote": [quote("SPX", S), quote("SPY", etf)]}})]
    for sym in ("SPX", "SPY"):
        got.append(("/markets/options/expirations", {"symbol": sym, "includeAllRoots": "true"},
                    {"expirations": {"date": [d.isoformat() for d in EXPIRIES]}}))
        got += [("/markets/options/chains", {"symbol": sym, "expiration": d.isoformat(), "greeks": "true"}, chain(sym, d))
                for d in EXPIRIES]
    return got


def save_pass(root: Path, now, *a, **k):
    store = RawStore(root / "tradier_raw")
    for i, (path, params, body) in enumerate(answers(now, *a, **k)):
        t = now + timedelta(seconds=i * .05)              # a pass replayed in the session starts at its first answer
        store.save("SPX", path, params, 200, {"Date": t.astimezone(UTC).strftime("%a, %d %b %Y %H:%M:%S GMT")},
                   json.dumps(body).encode(), now=t.astimezone(UTC))


def write_json(snaps: Path, folder: str, asof, **fields):
    a = asof.astimezone(UTC)
    f = snaps / folder / f"{a:%Y%m%d}" / f"{a:%H%M%S_%f}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"asof": a.isoformat(), **fields}), encoding="utf-8")


def past_sessions(root: Path):
    """The OCC files of a made-up fortnight, whose contracts change each by its own share, and each session's price and 1-sigma
    move. Three pairs count: 13-14 Oct, 14-15 Oct and, over a weekend, 16-19 Oct 2026. The rest is what 4f passes over."""
    def occ_file(s, at, n, more=0, text=None):
        lines = ["Series Search Results for SPX", ""]
        for d in (s, *(x for x in EXPIRIES if x > s), *([date(2026, 11, 6)] if s == date(2026, 10, 19) else [])):
            for prod in ("SPXW", "SPX") if d == MONTHLY else ("SPXW",):
                for i, K in enumerate(range(5400, 6625, 25)):
                    c, p = (max(0, 100 + (i * 13 % 17) * 20 + n * ((i * k % 9) - 3) * 12) + more for k in (5, 7))
                    lines.append(f"{prod:<6}\t\t{d.year}\t{d.month:02d}\t{d.day:02d}\t{K}\t000\tC P \t{c}\t{p}\t0")
        f = root / "occ_cache" / "raw" / f"{at.astimezone(UTC):%Y%m%d}" / f"occ_SPX-{n:06d}{more:06d}.txt.gz"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(text or gzip.compress("\n".join(lines).encode()))
        os.utime(f, (at.timestamp(), at.timestamp()))
    days = [date(2026, 10, d) for d in (7, 8, 13, 14, 15, 16, 19)]       # 9 and 12 Oct are missing: a gap
    for n, s in enumerate(days):
        occ_file(s, et(s.year, s.month, s.day, 21), n)
        if s.day not in (8, 16):                                         # two sessions without a price: no 7-8 and no 15-16
            write_json(root / "snapshots", "ES-OCCLSE" if s.day != 14 else "ES-TRADIER", et(s.year, s.month, s.day, 9, 45),
                       ref_price=6000.0 + 10 * n, extras={"expected_move": {"daily_points": 55.0}})
            write_json(root / "snapshots", "ES-OCC", et(s.year, s.month, s.day, 9, 31), ref_price=5000.0,     # asked last
                       extras={"expected_move": {"daily_points": 99.0}})
    occ_file(days[-1], et(2026, 10, 19, 18), 6, more=500)                # an older copy of the last session, other numbers
    occ_file(days[-1], et(2026, 10, 20, 12), 6, more=900)                # one written after the pass
    occ_file(date(2026, 10, 17), et(2026, 10, 18, 9), 5)                 # a Saturday's: no session
    occ_file(days[0], et(2026, 10, 18, 10), 9, text=b"cut off")          # one that cannot be read


@NEEDS_NP
class TheWholeTool(unittest.TestCase):
    """The saved answers -> the app's provider and pipeline -> gexsys.bands.compute (the claim) against the recount."""
    AT = et(2026, 10, 20, 11)
    FEW = {"n_draws": 40, "n_group": 10}

    @classmethod
    def setUpClass(cls):
        cls.asked = []                                                  # a recount never goes to the network
        refuse = mock.patch("socket.create_connection", lambda address, *a, **k: cls.asked.append(address) or (_ for _ in ()).throw(
            OSError("no network here")))
        refuse.start()
        cls.addClassCleanup(refuse.stop)
        here = mock.patch.dict(os.environ)                              # the provider refuses on GitHub's servers and in a hosted build (a mark other tests of
                                                                        # one process leave behind); this day is made up
        here.start()
        cls.addClassCleanup(here.stop)
        os.environ.pop("GITHUB_ACTIONS", None)
        os.environ.pop("GEX_NO_LSE", None)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = root = Path(cls.tmp.name)
        past_sessions(root)
        for now, S, etf in ((et(2026, 10, 20, 10), 6012.0, 600.7), (cls.AT, 6001.0, 600.0)):
            save_pass(root, now, S, etf)
        calls, starts = V._starts(root / "tradier_raw", "SPX", cls.AT)
        cls.calc = cls.rebuilt(calls, starts, starts[-1])
        cls.claim, cls.inp = cls.claimed(*cls.calc)
        cls.mine = V.recount(copy.deepcopy(cls.inp), 40, 10)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @classmethod
    def rebuilt(cls, calls, starts, t0, keep: Path = None):
        with tempfile.TemporaryDirectory() as tmp:
            res, snap, cfg, sm, _, raw = V.run_pass("ES", calls, starts, t0, t0, keep or Path(tmp))
        return res, snap, cfg, sm, raw

    def saved(self, now, *a, **k):
        """A pass of its own: its answers made up, saved and rebuilt."""
        with tempfile.TemporaryDirectory() as tmp:
            save_pass(Path(tmp), now, *a, **k)
            calls, starts = V._starts(Path(tmp) / "tradier_raw", "SPX", now)
            return self.rebuilt(calls, starts, starts[-1])

    @classmethod
    def claimed(cls, res, snap, cfg, sm, raw):
        """(the claim, the recount's inputs), with an ETF ratio seen earlier that day, as plain JSON"""
        snaps = cls.root / "ratios"
        write_json(snaps, "ES-TRADIER", et(2026, 10, 20, 10), etf_ratio=snap.etf_ratio * 1.002)
        write_json(snaps, "ES-TRADIER", et(2026, 10, 20, 11, 30), etf_ratio=9.5)          # after the pass: never read
        occ, live = cls.root / "occ_cache" / "raw", cls.root / "snapshots"
        claim = B.compute(res, snap, cfg, sm, "ES", oi_hist=B.oi_history(occ, live, "ES", "SPX", res.asof),
                          ratio_range=B.ratio_range(snaps, "ES", "tradier", res.asof, snap.etf_ratio), **cls.FEW)
        inp = V.inputs("ES", res, snap, cfg, sm, {"occ_raw": str(occ), "price_snapshots": str(live), "ratio_snapshots": str(snaps)},
                       raw)
        return json.loads(json.dumps(claim)), json.loads(json.dumps(inp))

    def test_every_group_and_every_kind_of_volatility_is_in_it(self):
        g = self.claim["groups"]
        self.assertEqual(self.claim["status"], "ok")
        self.assertTrue(g["oi"]["on"] and g["iv"]["on"] and g["ratio"]["on"], g)
        self.assertEqual({k: g["oi"][k] for k in ("pairs", "from", "to", "gaps", "no_price", "not_session")},
                         {"pairs": 3, "from": "2026-10-13", "to": "2026-10-19", "gaps": 1, "no_price": 2, "not_session": 1})
        self.assertGreater(g["oi"]["empty_buckets"], 0)                 # 6 Nov is listed for the first time on 19 Oct
        self.assertGreater(g["iv"]["etf_quoted"], 0)
        self.assertGreater(g["iv"]["quoted"], g["iv"]["etf_quoted"])
        held = [r for r in self.inp["rows"] if r["iv_source"] not in ("quote", "between", "beyond")]
        self.assertEqual({r["expiry"][:10] for r in held}, {NO_QUOTES.isoformat()})
        self.assertEqual(g["iv"]["held"], len(held))
        self.assertGreater(g["iv"]["held_share"], 0)
        self.assertEqual({r["iv_source"] for r in self.inp["rows"] if r not in held}, {"quote", "between", "beyond"})
        listed = {(c[0], c[1]) for e in self.inp["chain_quotes"] for c in e["options"]}
        self.assertGreater(len(listed), len({(r["own_strike"] or r["strike"], r["type"]) for r in self.inp["rows"]}))

    def test_the_recount_matches_the_engine(self):
        self.assertEqual(V.compare(self.claim, self.mine), [])
        self.assertLess(self.mine["iv_max_off"], 1e-9)

    def test_an_ask_without_a_bid_is_timed_now_in_the_session(self):
        """4b: a quote's time is now in the cash session. Until 27 Dec 2026 the engine solved the ask of an option without a bid
        ("beyond", the most it may take) at the vendor's greeks time instead, up to an hour before: this recount found it."""
        claim, inp = self.claimed(*self.saved(self.AT, 6001.0, 600.0, vendor_age=timedelta(minutes=31)))
        self.assertEqual(V.compare(claim, V.recount(inp, 40, 10)), [])

    def test_before_the_open_the_etfs_quotes_of_the_day_before_count_for_nothing(self):
        # 4b: "the ETF's others as not quoted". Nor does the ask of one cap a strike past the last: 572 and 624 are SPY's ends
        got = self.saved(et(2026, 10, 20, 9, 20), 6001.0, 600.0, evening=et(2026, 10, 19, 20, 15), old=(572.0, 582.0, 624.0))
        inp = json.loads(json.dumps(V.inputs("ES", *got[:4], {"occ_raw": "none", "price_snapshots": "none", "ratio_snapshots": "none"},
                                             got[4])))
        mine = V.recount(inp, 1, 1)
        self.assertEqual(mine["iv_off"], [])
        kinds = {(r["own_strike"], r["iv_source"]) for r in inp["rows"] if r["root"] == "SPY" and r["expiry"][:10] == "2026-10-23"}
        self.assertTrue({(572.0, "beyond"), (582.0, "between"), (624.0, "beyond"), (580.0, "quote")} <= kinds, kinds)
        self.assertEqual(self.asked, [])                                # rebuilt without a saved forward, and nobody was asked

    def test_at_night_spy_reads_off_spxw_in_the_draws_too(self):
        # 2:00 AM ET: SPXW is quoted since 8:15 PM, SPY's quotes are of 4:10 PM: its three expiries within 7 days take SPXW's
        night = et(2026, 10, 20, 2)
        claim, inp = self.claimed(*self.saved(night, 6001.0, 600.0, evening=et(2026, 10, 19, 20, 15), old={float(k) for k in range(500, 701)}))
        mine = V.recount(copy.deepcopy(inp), 40, 10)
        self.assertEqual(V.compare(claim, mine), [])
        self.assertEqual([(r, e[:10], s) for r, e, s in mine["lent"]], [("SPY", d.isoformat(), "SPXW") for d in EXPIRIES[:3]])
        alone = copy.deepcopy(inp)                                      # with nothing to read off, SPY's own would be drawn as well
        alone["chain_quotes"] = [e for e in alone["chain_quotes"] if e["root"] == "SPY"]
        self.assertGreater(V.recount(alone, 1, 1)["groups"]["iv"]["etf_quoted"], claim["groups"]["iv"]["etf_quoted"])
        self.assertEqual(self.asked, [])

    def test_a_volatility_the_quotes_do_not_give_is_caught(self):
        inp = copy.deepcopy(self.inp)
        r = next(r for r in inp["rows"] if r["iv_source"] == "between")
        r["iv"] *= 1.0001
        got = V.compare(self.claim, V.recount(inp, 40, 10))
        self.assertTrue(got and got[0].startswith("1 of ") and "{'between': 1}" in got[0], got[:3])

    def test_an_expiration_the_calculation_left_out_is_caught(self):
        self.assertEqual(self.mine["iv_off"], [])
        inp = copy.deepcopy(self.inp)
        inp["listed"].append(["SPXW", et(2026, 11, 27, 16).isoformat(), None])    # 38 days: it belongs in the basket
        inp["listed"].append(["SPXW", et(2026, 12, 18, 16).isoformat(), None])    # 59 days: it does not
        got = V.compare(self.claim, V.recount(inp, 40, 10))
        self.assertEqual(len(got), 1)
        self.assertTrue("2026-11-27" in got[0] and "2026-12-18" not in got[0], got)

    def test_a_ratio_group_off_on_both_sides_needs_no_numbers(self):
        # 22 Dec 2026, 12:10 AM ET: one ratio seen on the date, so nothing drawn; the row gave only the reason
        claim, mine = copy.deepcopy(self.claim), copy.deepcopy(self.mine)
        claim["groups"]["ratio"] = {"on": False, "why": "one ETF ratio seen on this ET date so far"}
        self.assertTrue(V.compare(claim, mine))                         # off against on is still a mismatch
        mine["groups"]["ratio"] = {"on": False, "why": "lo = hi", "lo": 10.0, "hi": 10.0, "now": 10.0, "snapshots": 1}
        self.assertEqual(V.compare(claim, mine), [])
        claim["groups"]["ratio"]["now"] = 9.0                           # a number the row does give is still compared
        self.assertTrue(V.compare(claim, mine))

    def test_a_held_wall_is_recounted_and_a_wrong_largest_strike_is_caught(self):
        res, snap, cfg, sm, raw = self.calc
        top = sm["call_wall"]["price"]
        claim, inp = self.claimed(res, snap, cfg, {**sm, "call_wall": {**sm["call_wall"], "price": top + 50, "top": top}}, raw)
        self.assertEqual((claim["levels"]["CW"]["point"], claim["levels"]["CW"]["held"]), (top + 50, True))      # said beside its band
        self.assertNotIn("held", claim["levels"]["PW"])
        self.assertEqual(V.compare(claim, V.recount(copy.deepcopy(inp), 40, 10)), [])
        inp["largest"]["CW"] = top + 5
        self.assertTrue(any("CW.point(recomputed)" in p for p in V.compare(claim, V.recount(inp, 40, 10))))

    def test_a_changed_band_count_or_seed_is_caught(self):
        lvl = next(k for k, v in self.claim["levels"].items() if v.get("p10") is not None)
        for change in (lambda c: c["levels"][lvl].update(p10=c["levels"][lvl]["p10"] + 1.0), lambda c: c.update(seed=c["seed"] + 1),
                       lambda c: c["groups"]["iv"].update(quoted=c["groups"]["iv"]["quoted"] - 1)):
            bad = copy.deepcopy(self.claim)
            change(bad)
            self.assertEqual(len(V.compare(bad, self.mine)), 1)

    def test_a_live_row_is_rebuilt_from_its_saved_answers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            past_sessions(root)
            save_pass(root, self.AT, 6001.0, 600.0)
            calls, starts = V._starts(root / "tradier_raw", "SPX", self.AT)
            res, snap, cfg, sm, _ = self.rebuilt(calls, starts, starts[-1], keep=root / "snapshots")          # the live pass
            write_json(root / "snapshots", "ES-TRADIER", et(2026, 10, 20, 10), etf_ratio=snap.etf_ratio * 1.001)
            by = self.AT + timedelta(minutes=1)
            row = json.loads(json.dumps(B.compute(
                res, snap, cfg, sm, "ES", oi_hist=B.oi_history(root / "occ_cache" / "raw", root / "snapshots", "ES", "SPX", res.asof),
                ratio_range=B.ratio_range(root / "snapshots", "ES", "tradier", res.asof, snap.etf_ratio), inputs_by=by, **self.FEW)))
            f = root / "bands" / "ES-tradier" / "20261020.jsonl"
            f.parent.mkdir(parents=True)
            full, few = V.recount, []                                   # a live row is always recounted with all its draws;
            self.assertEqual(full.__defaults__, (400, 100))             # here with few, for speed
            for change, want in (({}, (1, 0, 0)), ({"inputs_by": self.AT.isoformat()}, (0, 1, 0)), ({"version": "bands-v2"}, (0, 0, 1))):
                f.write_text(json.dumps({**row, **change}) + "\n", encoding="utf-8")
                with contextlib.redirect_stdout(io.StringIO()) as out, \
                        mock.patch.object(V, "recount", lambda inp, *a: few.append(a) or full(inp, 40, 10)):
                    got = V.check_live(root, "ES", 1, None)
                self.assertEqual(got, want, out.getvalue())
            self.assertEqual(few, [(), ()])
            f.write_text(json.dumps(row) + "\n", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as out, \
                    mock.patch.object(V, "run_pass", side_effect=V.ProviderError("no saved response for a chain")):
                self.assertEqual(V.check_live(root, "ES", 1, None), (0, 0, 1))
            self.assertIn("asks for a chain its saved answers do not hold", out.getvalue())

    def test_the_newest_61_sessions_give_60_pairs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, days = Path(tmp), [date(2026, 10, 19)]
            while len(days) < 64:
                days.insert(0, mc.previous_trading_day(days[0]))
            for n, s in enumerate(days):
                f = root / "occ" / f"{s:%Y%m%d}" / f"occ_SPX-{n:012d}.txt.gz"
                f.parent.mkdir(parents=True)
                f.write_bytes(gzip.compress("\n".join(f"SPXW\t\t{d.year}\t{d.month}\t{d.day}\t{K}\t000\tC P\t{90 + n + K % 7}\t{80 + n}\t0"
                                                      for d in (s, date(2026, 11, 20)) for K in (5900, 6000, 6100)).encode()))
                at = et(s.year, s.month, s.day, 21).timestamp()
                os.utime(f, (at, at))
                write_json(root / "snapshots", "ES-OCCLSE", et(s.year, s.month, s.day, 10), ref_price=6000.0,
                           extras={"expected_move": {"daily_points": 55.0}})
            res, snap, cfg, sm, raw = self.calc
            claim = json.loads(json.dumps(B.compute(res, snap, cfg, sm, "ES", ratio_range=None, **self.FEW, oi_hist=B.oi_history(
                root / "occ", root / "snapshots", "ES", "SPX", res.asof))))
            inp = json.loads(json.dumps(V.inputs("ES", res, snap, cfg, sm, {"occ_raw": str(root / "occ"), "ratio_snapshots": "none",
                                                                            "price_snapshots": str(root / "snapshots")}, raw)))
            self.assertEqual(V.compare(claim, V.recount(inp, 40, 10)), [])
        self.assertEqual((claim["groups"]["oi"]["pairs"], claim["groups"]["oi"]["from"]), (60, days[3].isoformat()))

    def replay(self, *a, **k):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            got = V.check_replay(self.root, "ES", *a, every=1, dump=None, **k)
        return got, out.getvalue()

    def test_the_replay_of_a_session_pass_and_of_the_last_one_before_the_open(self):
        got, out = self.replay("20261020", "last", draws=20)
        self.assertEqual(got, (1, 0, 0), out)
        self.assertIn("1 earlier passes, 20 draws", out)
        with mock.patch.object(V, "run_pass", side_effect=V.ProviderError("no saved response for a chain")):
            got, out = self.replay("20261020", "10:00", draws=20)
        self.assertEqual(got, (0, 0, 1), out)
        self.assertIn("asks for a chain its saved answers do not hold", out)
        now = et(2026, 10, 20, 9, 20)
        save_pass(self.root, now, 6001.0, 600.0, evening=et(2026, 10, 19, 20, 15))
        got, out = self.replay("20261020", "open", draws=20)
        self.assertEqual(got, (0, 0, 1), out)                           # its live snapshot, so its futures price, is not there
        write_json(self.root / "snapshots", "ES-TRADIER", now, forward={}, warnings=[])
        got, out = self.replay("20261020", "open", draws=20)
        self.assertEqual(got, (1, 0, 0), out)
        self.assertIn("09:20:00 AM ET (replayed, outside the session, 20 draws)", out)
        wrong = lambda *a, **k: {**(c := B.one_true_compute(*a, **k)), "levels": {**c["levels"], "ZG": {**c["levels"]["ZG"], "p90": 1.0}}}
        with mock.patch.object(B, "one_true_compute", B.compute, create=True), mock.patch.object(B, "compute", wrong):
            got, out = self.replay("20261020", "last", draws=20)
        self.assertEqual(got, (0, 1, 0), out)
        self.assertIn("ZG.p90", out)


class Harness(unittest.TestCase):
    def test_no_row_and_no_saved_day_are_skips(self):
        said = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(said):
            self.assertEqual(V.check_live(Path(tmp), "NQ", 1, None), (0, 0, 1))
            self.assertEqual(V.check_replay(Path(tmp), "ES", "newest", "last", 1000, None), (0, 0, 1))
            self.assertEqual(V.main(["--root", tmp]), 0)
        said.seek(0)
        lines = said.read().splitlines()
        self.assertEqual(lines[-3:], ["SKIP NQ: no bands-v4 row on the Tradier chain yet",
                                      "SKIP ES: no bands-v4 row on the Tradier chain yet", "SKIP no bands-v4 pass to recount yet"])

    def test_only_bands_v4_rows_are_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "bands" / "ES-tradier"
            d.mkdir(parents=True)
            rows = [{"version": "bands-v3", "status": "ok", "asof": "a"}, {"version": "bands-v4", "status": "ok", "asof": "b"},
                    {"version": "bands-v4", "status": "unavailable", "asof": "c"}, {"version": "bands-v4", "status": "ok", "asof": "d"}]
            (d / "20261228.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n", encoding="utf-8")
            self.assertEqual([r["asof"] for r in V.live_rows(Path(tmp), "ES", 5)], ["d", "b"])
            self.assertEqual([r["asof"] for r in V.live_rows(Path(tmp), "ES", 1)], ["d"])

    def test_which_saved_pass_is_replayed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            at = [et(2026, 10, 20, h, m) for h, m in ((2, 0), (8, 0), (9, 31), (10, 0), (15, 59), (17, 30))]
            for name, times in (("tradier_raw", at), ("tradier_raw_cloud", [et(2026, 10, 20, 9, 20)])):
                store = RawStore(root / name)
                for t in times:
                    store.save("SPX", "/markets/quotes", {"symbols": "SPX,SPY"}, 200, {}, b"{}", now=t.astimezone(UTC))
            for want, got in (("last", at[4]), ("09:45", at[3]), ("01:00", at[0]), ("16:30", at[5]), ("open", et(2026, 10, 20, 9, 20))):
                pick = V._pick(root, "SPX", "20261020", want)
                self.assertEqual(pick[3], got, want)
                self.assertEqual(pick[0].name, "tradier_raw_cloud" if want == "open" else "tradier_raw")
            self.assertIsNone(V._pick(root, "SPX", "20261020", "18:00"))

    def test_the_quotes_and_the_lists_are_read_from_the_saved_answers(self):
        one = {"symbol": "SPXW261020C06000000", "root_symbol": "SPXW", "expiration_date": "2026-10-20", "bid": 1.0, "ask": 1.2,
               "bid_date": 1792508400000}
        want = {"quotes": {"SPXW261020C06000000": (1.0, 1.2, "2026-10-20T15:00:00+00:00")},
                "listed": {("SPXW", "2026-10-20"): "2026-10-20T15:00:02+00:00"}, "dates": set()}

        def read(*bodies):
            raw = {"quotes": {}, "listed": {}, "dates": set()}
            for b in bodies:
                V._raw(raw, b, "Tue, 20 Oct 2026 15:00:02 GMT")
            return raw
        self.assertEqual(read(json.dumps({"options": {"option": [one]}})), want)
        self.assertEqual(read(json.dumps({"options": {"option": one}})), want)                  # a single one is not a list
        self.assertEqual(read(json.dumps({"options": None}), b"upstream error"), {"quotes": {}, "listed": {}, "dates": set()})
        self.assertEqual(read(*(json.dumps({"expirations": x}) for x in ({"date": ["2026-10-20", "2026-10-21"]}, {"date": "2026-10-23"},
                                                                         None)))["dates"], {"2026-10-20", "2026-10-21", "2026-10-23"})

    def test_the_provider_clock_gives_back_the_asof(self):
        t = datetime(2026, 12, 18, 18, 45, 13, 880891, tzinfo=timezone.utc)
        self.assertEqual(datetime.fromtimestamp(V._clock_at(t)(), timezone.utc), t)


class AHeldWall(unittest.TestCase):
    def test_a_pass_rebuilt_alone_is_compared_with_the_largest_strike(self):
        # the rebuild has no earlier pass to hold a wall or a name from: every held one was skipped as "made by older code"
        near = lambda *c: {"nearest": {"ranked": {"call": [{"price": k} for k in c], "put": [], "abs": []}}}
        alone = {"call_wall": {"price": 20200.0}, "put_wall": {"price": 19500.0}, "extras": near(20150.0, 20050.0)}
        live = {"call_wall": {"price": 20100.0, "top": 20200.0}, "put_wall": {"price": 19500.0, "top": 19500.0}, "extras": near(20050.0, 20150.0),
                "names": {"pick": {"call": [20150.0, 20050.0], "put": [], "abs": []}}}
        self.assertNotEqual(V._levels_of(live), V._levels_of(alone))
        self.assertEqual(V._levels_of(V.steady.plain(live)), V._levels_of(V.steady.plain(alone)))
        self.assertEqual((live["call_wall"]["price"], live["extras"]["nearest"]["ranked"]["call"][0]["price"]), (20100.0, 20050.0))


class ANightPass(unittest.TestCase):
    """NQ after the close: the recount prices the pass on the futures bar the app used, from the saved snapshot, never on
    one asked for later (22 Dec 2026: every NQ pass after the close was skipped as "made by older code")."""
    FWD = {"moved_at": "2026-12-23T05:21:00+00:00", "moved_futures": 20100.25, "moved_basis": 1.0105,
           "reference": 20100.25 / 1.0105, "reference_source": "NQH7 futures 20,100.25"}

    def test_the_saved_futures_bar_is_what_the_engine_gets(self):
        got = V._night_move(self.FWD)
        self.assertEqual((got["price"], got["futures"], got["basis"], got["interest"]), (self.FWD["reference"], 20100.25, 1.0105, 1.0))
        self.assertEqual(V._night_move(dict(self.FWD, moved_interest=0.9996))["interest"], 0.9996)
        self.assertEqual(got["time"], datetime(2026, 12, 23, 5, 21, tzinfo=timezone.utc))
        self.assertEqual(got["label"], "NQH7 futures 20,100.25")

    def test_a_pass_not_priced_on_the_futures_is_not_moved(self):
        for fwd in ({}, {"reference": 20000.0, "moved_at": None}, dict(self.FWD, moved_futures=None)):
            self.assertEqual(set(V._night_move(fwd)), {"why"})

    def test_yahoos_close_is_the_one_the_live_pass_had(self):
        # 23 Dec 2026, 5:02 PM ET: priced at Tradier's rougher value instead of the close, so NQ was skipped every evening
        s = {"asof": "2026-12-23T22:02:25+00:00", "forward": {"quoted_price": 20050.043},
             "warnings": ["NDX outside cash hours: Yahoo's close 20,050.04 until Tradier posts its own"]}
        price, at = V._yahoo_close(s, "NDX")("NDX")
        self.assertEqual((price, at), (20050.043, datetime(2026, 12, 23, 21, 0, tzinfo=timezone.utc)))
        self.assertIsNone(V._yahoo_close(dict(s, warnings=[]), "NDX"))
        self.assertIsNone(V._yahoo_close(s, "SPX"))
        live = {"asof": "2026-12-23T16:02:25+00:00", "ref_time": "2026-12-23T16:02:01+00:00", "forward": {"quoted_price": 20060.5},
                "warnings": ["NDX price is Yahoo's 20,060.50: Tradier's quote is empty"],
                "extras": {"expected_move": {"anchor": 20010.0, "anchor_kind": "previous close"}}}
        self.assertEqual(V._yahoo_close(live, "NDX")("NDX"), (20060.5, datetime(2026, 12, 23, 16, 2, 1, tzinfo=timezone.utc), 20010.0))

    def test_a_pass_is_rebuilt_with_the_answers_it_still_held(self):
        # in the session a later expiry is asked again only after minutes, and one that does not answer keeps its last batch longer still (29 Dec 2026: 4 of 4 rows did not recount)
        from gexsys.providers import tradier
        self.assertGreater(V.HELD.total_seconds(), max(tradier.FAR_S, tradier.FAR_KEEP_S) + tradier.TIER_RTH_S)

    def test_a_saved_reference_that_is_not_its_futures_price_fails(self):
        with self.assertRaises(ValueError):
            V._night_move(dict(self.FWD, reference=19800.0))


if __name__ == "__main__":
    unittest.main()
