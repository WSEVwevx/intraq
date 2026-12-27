"""What modeled dealers trade over a 1% move and until the close (gexsys/extras.py hedge_trades), on chains small enough to work out by
hand. Expected values come from statistics.NormalDist, not from the engine's own pricing."""
import math
import unittest
from datetime import date, datetime
from statistics import NormalDist

from gexsys import engine, extras, marketcal
from gexsys.models import SourceKind
from tests.test_bands import calc
from tests.util import chain, contract

N = NormalDist().cdf
DAY = date(2026, 10, 20)                                   # a Tuesday
YEAR = 365 * 86400


def at(h, m=0, d=DAY):
    return datetime(d.year, d.month, d.day, h, m, tzinfo=marketcal.NY)


def trades(contracts, now, spot=5000.0, **kw):
    snap = chain(contracts, spot=spot, kind=SourceKind.INDEX, spot_time=now, **kw)
    return extras.greek_exposures(snap, engine.compute(snap, asof=now))


def option(k, typ, day, iv=0.2, oi=1000.0, root="SPXW"):
    return contract(k, typ, oi=oi, iv=iv, exp=marketcal.option_expiry_time(day, root), root=root)


def d1(s, k, t, v):
    return (math.log(s / k) + 0.5 * v * v * t) / (v * math.sqrt(t))


class HedgeTrades(unittest.TestCase):
    def test_a_call_dealers_own_they_sell_into_a_rise_and_buy_a_fall(self):
        now, t = at(11), 5 * 3600 / YEAR                   # five hours to the close
        g, delta = trades([option(5000, "C", DAY)], now), lambda s: 1000 * 100 * N(d1(s, 5000, t, 0.2))
        self.assertAlmostEqual(g["rise_1pct_usd"], -(delta(5050) - delta(5000)) * 5000, delta=1.0)
        self.assertAlmostEqual(g["fall_1pct_usd"], -(delta(4950) - delta(5000)) * 5000, delta=1.0)
        self.assertLess(g["rise_1pct_usd"], 0)
        self.assertGreater(g["fall_1pct_usd"], 0)

    def test_the_puts_dealers_are_short_are_the_other_way_round(self):
        a, b = trades([option(5000, "C", DAY)], at(11)), trades([option(5000, "P", DAY)], at(11))
        for k in ("rise_1pct_usd", "fall_1pct_usd", "charm_to_close_usd"):
            self.assertAlmostEqual(a[k], -b[k], delta=1e-3)

    def test_the_slope_at_the_price_can_have_the_other_side(self):
        """Calls above and more puts further above: at the price the calls weigh more, over a 1% rise the puts do."""
        g = trades([option(5010, "C", DAY), option(5045, "P", DAY, oi=3000.0)], at(14))
        snap = chain([option(5010, "C", DAY), option(5045, "P", DAY, oi=3000.0)], spot=5000.0, spot_time=at(14))
        self.assertGreater(engine.compute(snap, asof=at(14)).totals["net"], 0)       # net GEX: they lean against moves
        self.assertGreater(g["rise_1pct_usd"], 0)                                    # and yet buy a rise

    def test_to_the_close_an_option_that_ends_then_has_a_minute_left(self):
        late = date(2026, 10, 23)
        now, gone = at(11), 5 * 3600 / YEAR
        t = (marketcal.option_expiry_time(late, "SPXW") - now).total_seconds() / YEAR
        g = trades([option(5030, "C", DAY), option(5060, "C", late, iv=0.15, oi=200.0)], now)
        want = 1000 * 100 * (N(d1(5000, 5030, 60 / YEAR, 0.2)) - N(d1(5000, 5030, gone, 0.2)))
        want += 200 * 100 * (N(d1(5000, 5060, t - gone, 0.15)) - N(d1(5000, 5060, t, 0.15)))
        self.assertAlmostEqual(g["charm_to_close_usd"], -want * 5000, delta=1.0)
        self.assertGreater(g["charm_to_close_usd"], 0)                               # the calls' delta runs off: they buy back
        self.assertGreater(g["charm_flow_usd_per_day"], 2 * g["charm_to_close_usd"])       # its rate of the moment, held for a day

    def test_not_in_the_last_quarter_of_an_hour(self):
        cs = [option(5000, "C", DAY), option(5000, "C", date(2026, 10, 23))]
        self.assertIsNotNone(trades(cs, at(15, 45))["charm_to_close_usd"])
        g = trades(cs, at(15, 46))
        self.assertIsNone(g["charm_to_close_usd"])
        self.assertIsNotNone(g["rise_1pct_usd"])
        half = date(2026, 11, 27)                                                    # closes at 1:00 PM
        self.assertIsNone(trades([option(5000, "C", half)], at(12, 50, half))["charm_to_close_usd"])

    def test_at_night_it_runs_to_the_next_sessions_close(self):
        wed = date(2026, 10, 21)
        now = at(20)
        t = (marketcal.option_expiry_time(wed, "SPXW") - now).total_seconds() / YEAR
        g = trades([option(5030, "C", wed)], now)
        want = 1000 * 100 * (N(d1(5000, 5030, 60 / YEAR, 0.2)) - N(d1(5000, 5030, t, 0.2)))
        self.assertAlmostEqual(g["charm_to_close_usd"], -want * 5000, delta=1.0)

    def test_with_interest_and_a_yield_the_forward_is_the_contracts(self):
        g = trades([option(5000, "C", date(2026, 11, 20))], at(11), rate=0.04, q=0.01)
        t = (marketcal.option_expiry_time(date(2026, 11, 20), "SPXW") - at(11)).total_seconds() / YEAR
        f, delta = math.exp(0.03 * t), lambda s: 1000 * 100 * math.exp(-0.01 * t) * N(d1(s * f, 5000, t, 0.2))
        self.assertAlmostEqual(g["rise_1pct_usd"], -(delta(5050) - delta(5000)) * 5000, delta=1.0)

    def test_the_gamma_profile_summed_over_the_move_says_the_same(self):
        """A second way: Net(p) = Gamma(p) x p^2 / 100, so the delta gained is the sum of Net(p) / (p^2 / 100) dp."""
        snap, _, res, sm = calc(n_strikes=60, forward=True, etf=True)
        g, s = sm["extras"]["greeks"], res.spot
        at = min(range(len(res.profile)), key=lambda i: abs(res.profile[i][0] - s))
        for step, k in ((-1, "fall_1pct_usd"), (1, "rise_1pct_usd")):
            pts = [res.profile[at + step * i] for i in range(21)]                    # 20 steps of 0.05%
            self.assertAlmostEqual(pts[-1][0] / s, 1 + 0.01 * step, places=9)
            total = sum((b - a) * 0.5 * (x / (0.01 * a * a) + y / (0.01 * b * b)) for (a, x), (b, y) in zip(pts, pts[1:]))
            self.assertAlmostEqual(-total * s / g[k], 1.0, delta=1e-3)


if __name__ == "__main__":
    unittest.main()
