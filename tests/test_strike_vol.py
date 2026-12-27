"""One volatility per strike, each expiry on its own forward and the price its quotes were made at (docs/METHODOLOGY.md 4a and
4b). Made-up chains priced with known forwards and volatilities: the engine must find them again. Tolerances fixed before
the first run."""
import dataclasses
import math
import unittest
from datetime import date, datetime, timedelta

from gexsys import engine, extras, marketcal, parity, strike_vol
from gexsys.models import ChainSnapshot, OptionContract, OptionType, Quality, SourceKind
from gexsys.providers import common, tradier

NY = marketcal.NY
C, P = OptionType.CALL, OptionType.PUT
R, Q = 0.04, 0.007
smile = lambda k, s=20000.0: 0.2 - 0.4 * math.log(k / s)


def at(d, h, m=0, mo=12, y=2026):
    return datetime(y, mo, d, h, m, tzinfo=NY)


def years(a, b):
    return (b - a).total_seconds() / parity.YEAR_S


def quotes(root, day, now, f, df=1.0, vol=smile, ks=range(19000, 21001, 50), h=None, oi=100.0, **kw):
    """A call and a put at every strike, bid and ask half a tick (or h) around the price on (f, df) `now`."""
    e, out = marketcal.option_expiry_time(day, root), []
    t = years(now, e)
    for k in map(float, ks):
        for ot in (C, P):
            p = parity.black_price(f, k, t, df, vol(k), ot == C)
            w = 0.5 * parity.tick(root, p) if h is None else h
            if p > w:
                out.append(OptionContract(f"{root}{day:%y%m%d}{ot.value}{k:g}", root, "NDX", ot, k, e, 100.0, open_interest=oi, bid=p - w,
                                          ask=p + w, vendor_iv=0.9, exercise_style="european", **kw))
    return out


def chain(contracts, spot, now, **kw):
    return ChainSnapshot("NDX", SourceKind.INDEX, spot, now, Quality.REALTIME, contracts, "synthetic", now, rate=R, div_yield=Q, **kw)


CFG = engine.EngineConfig(forward_math=True, max_dte=60)


class Weights(unittest.TestCase):
    KS = [100.0, 110.0, 120.0, 130.0, 140.0, 150.0, 160.0]

    def at(self, k, vs):
        return sum(w * vs[j] for j, w in strike_vol.weights(self.KS, k))

    def test_between_two_strikes_the_line_between_them(self):
        self.assertEqual(strike_vol.weights(self.KS, 112.5), [(1, 0.75), (2, 0.25)])
        self.assertAlmostEqual(self.at(112.5, [0.3, 0.2, 0.4, 0, 0, 0, 0]), 0.75 * 0.2 + 0.25 * 0.4, places=15)

    def test_past_an_end_its_own_and_the_slope_of_six(self):
        line = [0.5 - 0.001 * k for k in self.KS]
        self.assertAlmostEqual(self.at(200.0, line), 0.3, places=14)           # a straight smile goes straight on
        self.assertAlmostEqual(self.at(70.0, line), 0.43, places=14)
        bumpy = [9.0, 0.31, 0.28, 0.29, 0.24, 0.25, 0.20]                      # the seventh strike has no say
        ks, vs = self.KS[1:], bumpy[1:]
        m, v = sum(ks) / 6, sum(vs) / 6
        slope = sum((k - m) * (x - v) for k, x in zip(ks, vs)) / sum((k - m) ** 2 for k in ks)
        self.assertAlmostEqual(self.at(180.0, bumpy), 0.20 + 20 * slope, places=14)

    def test_one_strike_alone_is_flat(self):
        self.assertEqual(strike_vol.weights([100.0], 130.0), [(0, 1.0)])


class Smile(unittest.TestCase):
    def row(self, k, call, vol, h=0.05, t=0.1, f=1000.0):
        p = parity.black_price(f, k, t, 1.0, vol, call)
        return k, call, p - h, p + h, t

    def test_a_strike_takes_the_option_out_of_the_money(self):
        opts = [self.row(k, call, 0.2 if call else 0.3) for k in (900.0, 1000.0, 1100.0) for call in (True, False)]
        s = strike_vol.smile(opts, 1000.0, 1.0, 0.1, 1000.0)
        self.assertEqual([(q[0], q[1]) for q in s.quotes], [(900.0, False), (1000.0, True), (1100.0, True)])
        for k, v in ((900.0, 0.3), (1000.0, 0.2), (1100.0, 0.2)):
            self.assertAlmostEqual(s.vols[k][0], v, places=8)
            self.assertEqual(s.vols[k][1], "quote")

    def test_a_quote_counts_while_half_its_spread_is_worth_five_points_or_less(self):
        v = strike_vol.vega(1000.0, 1000.0, 0.1, 1.0, 0.2)
        for h, kind in ((0.0499 * v, "quote"), (0.0501 * v, "between")):
            opts = [self.row(900.0, False, 0.2), self.row(1000.0, True, 0.2, h=h), self.row(1100.0, True, 0.2)]
            self.assertEqual(strike_vol.smile(opts, 1000.0, 1.0, 0.1, 1000.0).vols[1000.0][1], kind)

    def test_past_the_end_never_above_its_own_ask_nor_under_half_the_ends(self):
        near = [self.row(1000.0 + 20 * i, True, 0.2 + 0.02 * i, h=0.01) for i in range(6)]
        _, _, bid, ask, t = self.row(1300.0, True, 0.25, h=0.0)
        s = strike_vol.smile(near + [(1300.0, True, 0.0, ask, t)], 1000.0, 1.0, 0.1, 1000.0)
        self.assertEqual(s.vols[1300.0][1], "beyond")
        self.assertAlmostEqual(s.vols[1300.0][0], 0.25, places=8)               # the line says 0.5
        self.assertAlmostEqual(s.caps[1300.0], 0.25, places=8)
        falling = [self.row(1000.0 + 20 * i, True, 0.4 - 0.05 * i, h=0.01) for i in range(6)]
        s = strike_vol.smile(falling + [(1300.0, True, 0.0, None, t)], 1000.0, 1.0, 0.1, 1000.0)
        self.assertAlmostEqual(s.vols[1300.0][0], 0.075, places=6)              # half of 0.15: the line went below zero

    def test_no_quote_that_says_enough_no_volatility(self):
        s = strike_vol.smile([(1000.0, True, 0.0, 5.0, 0.1), (900.0, False, None, None, 0.1), (1100.0, True, 3.0, 3.0, 0.1)], 1000.0, 1.0, 0.1, 1000.0)
        self.assertEqual((s.quotes, s.vols), ([], {}))

    def test_a_quote_is_solved_with_the_time_left_when_it_was_made(self):
        p = parity.black_price(1000.0, 1050.0, 0.12, 0.99 ** 1.2, 0.2, True)
        s = strike_vol.smile([(1050.0, True, p - 0.01, p + 0.01, 0.12)], 1000.0, 0.99, 0.1, 1000.0)
        self.assertAlmostEqual(s.vols[1050.0][0], 0.2, places=8)


class Engine(unittest.TestCase):
    NOW = at(8, 10)

    def test_a_call_and_its_put_share_one_volatility_and_no_vendors_is_used(self):
        cs = quotes("NDXP", date(2026, 12, 8), self.NOW, 20000.0) + quotes("NDXP", date(2026, 12, 11), self.NOW, 20010.0)
        cs = [c.but(bid=0.05, ask=2 * c.ask) if c.strike == 20150.0 and c.option_type == P else c for c in cs]      # a refused quote in the money
        res = engine.compute(chain(cs, 20100.0, self.NOW), CFG, self.NOW)
        by = {}
        for r in res.rows:
            by.setdefault((r.contract.expiration, r.contract.strike), {})[r.contract.option_type] = r
        for (e, k), d in by.items():
            self.assertEqual(len({(r.iv, r.iv_source) for r in d.values()}), 1, k)
            if next(iter(d.values())).iv_source == "quote":
                self.assertAlmostEqual(next(iter(d.values())).iv, smile(k), delta=1e-3)
        self.assertEqual(by[(cs[0].expiration, 20150.0)][P].iv_source, "quote")
        self.assertTrue(set(res.forward["iv_source"]) <= {"quote", "between", "beyond"}, res.forward["iv_source"])

    def test_at_night_the_forward_goes_with_the_price_its_quotes_were_made_at(self):
        """The index closed at 20,000; its options were last quoted at 20,080 and the futures now say 20,050. Over the close the
        move to 20,080 counted as carry, on top of the 20,050 (until 26 Dec 2026)."""
        close, now = at(8, 16), at(8, 21)
        late, cs = 20080.0, []
        for d in (9, 11):
            e = marketcal.option_expiry_time(date(2026, 12, d), "NDXP")
            f = late * parity.carry(R, Q, date(2026, 12, 8), e, years(close, e))
            cs += quotes("NDXP", date(2026, 12, d), close, f, greeks_time=close)
        move = {"price": 20050.0, "time": now, "label": "test", "interest": parity.settle_carry(R, Q, date(2026, 12, 8), date(2026, 12, 9))}
        res = engine.compute(chain(cs, 20000.0, now), CFG, now, move_to=move)
        self.assertFalse(res.forward["options_live"])
        self.assertAlmostEqual(res.forward["made_at"], late, delta=0.5)
        self.assertEqual(res.spot, 20050.0)
        for r in res.rows:
            e = r.contract.expiration
            want = parity.carry(R, Q, date(2026, 12, 9), e, years(now, e))       # what the market will ask from tomorrow's session on
            self.assertAlmostEqual(r.carry[0] / want, 1.0, delta=3e-5)
        held = engine.compute(chain(cs, 20000.0, now), CFG, now)                 # no futures price yet: the close stands, and its carry
        self.assertEqual(held.spot, 20000.0)
        for a, b in zip(res.rows, held.rows):
            self.assertEqual(a.iv, b.iv)
            self.assertAlmostEqual(a.carry[0] / b.carry[0], move["interest"], places=12)

    def test_a_later_expiry_asked_before_a_move_keeps_its_own_price(self):
        today, late = date(2026, 12, 8), date(2026, 12, 18)
        e = marketcal.option_expiry_time(late, "NDXP")
        grown = parity.carry(R, Q, today, e, years(self.NOW, e))
        old = [c.but(asked_price=19950.0) for c in quotes("NDXP", late, self.NOW, 19950.0 * grown)]        # four minutes and 50 points ago
        res = engine.compute(chain(quotes("NDXP", today, self.NOW, 20000.0) + old, 20000.0, self.NOW), CFG, self.NOW)
        for r in res.rows:
            self.assertAlmostEqual(r.carry[0], 1.0 if r.contract.expiration.date() == today else grown, delta=1e-5)

    def test_an_expiry_that_stopped_trading_has_a_price_of_its_own(self):
        """The morning an AM-settled expiry ends: its quotes are the evening's, 60 points from where the others trade."""
        now, fri = at(18, 8, 30), date(2026, 12, 18)
        cs = [c.but(underlying="SPX") for c in quotes("SPX", fri, now, 19940.0) + quotes("SPXW", fri, now, 20000.0)]
        res = engine.compute(chain(cs, 19900.0, now), CFG, now)
        self.assertAlmostEqual(res.spot, 20000.0, delta=0.5)
        for r in res.rows:
            self.assertAlmostEqual(r.carry[0], 1.0, delta=1e-4)

    def test_an_expiry_without_a_forward_takes_the_price_and_the_set_carry(self):
        today, late = date(2026, 12, 8), date(2026, 12, 15)
        few = quotes("NDXP", late, self.NOW, 20030.0, ks=(19900, 20000, 20100))
        res = engine.compute(chain(quotes("NDXP", today, self.NOW, 20000.0) + few, 20000.0, self.NOW), CFG, self.NOW)
        self.assertTrue(any("without a parity forward" in w for w in res.warnings), res.warnings)
        e = marketcal.option_expiry_time(late, "NDXP")
        rate = next(f["rate"] for f in res.forward["fits"] if f["ok"])
        for r in res.rows:
            if r.contract.expiration == e:
                self.assertAlmostEqual(r.carry[0], parity.carry(rate, Q, today, e, years(self.NOW, e)), places=12)
                self.assertAlmostEqual(r.carry[1], math.exp(-rate * years(self.NOW, e)), places=12)


class Carry(unittest.TestCase):
    def test_the_interest_runs_between_the_payment_days(self):
        # Wed 23 Dec 2026 to Thu 24 Dec: paid for on the 24th and the 28th; a Friday to its Monday: one day
        e = marketcal.option_expiry_time(date(2026, 12, 24), "NDXP")
        self.assertAlmostEqual(math.log(parity.carry(R, 0.0, date(2026, 12, 23), e, 0.0)), R * 4 / 365, places=15)
        e = marketcal.option_expiry_time(date(2026, 12, 21), "NDXP")
        self.assertAlmostEqual(math.log(parity.carry(R, 0.0, date(2026, 12, 18), e, 0.0)), R * 1 / 365, places=15)
        self.assertAlmostEqual(math.log(parity.carry(R, 0.02, date(2026, 12, 21), e, 0.5)), -0.01, places=15)      # same day: dividends only

    def test_from_one_session_to_the_next_interest_goes_and_dividends_are_paid(self):
        a, b = date(2026, 12, 23), date(2026, 12, 24)
        self.assertAlmostEqual(math.log(parity.settle_carry(R, Q, a, b)), -(R * 4 - Q * 1) / 365, places=15)
        self.assertEqual(parity.settle_carry(R, Q, a, a), 1.0)
        e = marketcal.option_expiry_time(date(2026, 12, 30), "NDXP")
        self.assertAlmostEqual(parity.carry(R, 0.0, a, e, 0.0) * parity.settle_carry(R, 0.0, a, b), parity.carry(R, 0.0, b, e, 0.0), places=14)

    def test_the_etfs_ex_dividend_days(self):
        ex = marketcal.ex_dividend_between
        # third Friday 18 Dec 2026: SPY first trades without it that day, QQQ on the Monday after
        self.assertEqual([ex("SPY", date(2026, 12, 17), d) for d in (date(2026, 12, 17), date(2026, 12, 18))], [False, True])
        self.assertFalse(ex("SPY", date(2026, 12, 18), date(2027, 3, 18)))
        self.assertTrue(ex("SPY", date(2026, 12, 18), date(2027, 3, 19)))
        self.assertEqual([ex("QQQ", date(2026, 12, 18), d) for d in (date(2026, 12, 18), date(2026, 12, 20), date(2026, 12, 21))], [False, False, True])
        self.assertFalse(ex("QQQ", date(2026, 12, 21), date(2027, 3, 21)))
        # four a year, each on a day the market is open (18 June 2027 is a holiday)
        for y in range(2026, 2031):
            days = [date(y, 1, 1) + timedelta(days=i) for i in range(365)]
            for etf in ("SPY", "QQQ"):
                hits = [d for d in days if ex(etf, d - timedelta(days=1), d)]
                self.assertEqual(len(hits), 4, (etf, y, hits))
                self.assertTrue(all(marketcal.is_trading_day(d) for d in hits))


class EtfForwards(unittest.TestCase):
    """SPY and QQQ options on the forwards their own calls and puts agree on (providers/common.py on_own_forwards)."""
    NOW, TODAY = at(8, 11), date(2026, 12, 8)

    def make(self, prices, days, now=None, h=0.01, vol=lambda k: smile(k, 500.0)):
        now = now or self.NOW
        return [c for d, f in zip(days, prices) for c in
                quotes("QQQ", d, now, f, math.exp(-R * years(now, marketcal.option_expiry_time(d, "QQQ"))), vol, range(470, 531), h)]

    def test_a_dividend_paid_on_one_day_is_in_the_later_forwards(self):
        days = [date(2026, 12, 8), date(2026, 12, 18), date(2026, 12, 24)]       # QQQ trades without it from 21 Dec on
        e = [marketcal.option_expiry_time(d, "QQQ") for d in days]
        fs = [500.0 * parity.carry(R, 0.0, self.TODAY, x, 0.0) - (2.0 if d == days[2] else 0.0) for d, x in zip(days, e)]
        out, smiles, info = common.on_own_forwards(self.make(fs, days), "QQQ", 499.0, self.NOW, self.TODAY, R, 0.006)
        for x, f, i in zip(e, fs, info):
            s = smiles[("QQQ", x)]
            self.assertAlmostEqual(s.forward, f, delta=1e-3)
            self.assertAlmostEqual(s.made_at, 500.0, delta=1e-3)                 # not the 499 it last traded at
            self.assertEqual((i["ok"], i["quoted"], i["expiry"]), (True, len(s.quotes), x.isoformat()))
            for k, _, _, _, _, v in s.quotes:
                self.assertAlmostEqual(v, smile(k, 500.0), delta=1e-6)
        self.assertTrue(all(c.own_strike == c.strike for c in out))

    def test_with_the_ex_dividend_day_before_the_nearest_expiry_the_etfs_own_price_stands(self):
        now, day = at(18, 21), date(2026, 12, 18)                                # Friday night; the next QQQ expiry is Monday's, ex-dividend
        mon = date(2026, 12, 21)
        cs = self.make([498.0], [mon], now)
        _, smiles, _ = common.on_own_forwards(cs, "QQQ", 500.0, now, day, R, 0.006)
        self.assertEqual(next(iter(smiles.values())).made_at, 500.0)
        _, smiles, _ = common.on_own_forwards(cs, "SPY", 500.0, now, day, R, 0.006)      # SPY's was this morning
        self.assertAlmostEqual(next(iter(smiles.values())).made_at, 498.0 / math.exp(R / 365), delta=1e-3)

    def test_an_expiry_without_a_forward_and_a_held_one(self):
        days = [date(2026, 12, 8), date(2026, 12, 15), date(2026, 12, 17)]
        cs = self.make([500.0, 500.3, 495.3], days)
        few = [c for c in cs if c.expiration.date() != days[1] or c.strike in (499.0, 500.0)]
        few = [c.but(asked_price=495.0) if c.expiration.date() == days[2] else c for c in few]
        _, smiles, info = common.on_own_forwards(few, "QQQ", 500.0, self.NOW, self.TODAY, R, 0.006)
        self.assertEqual([i["ok"] for i in info], [True, False, True])
        e = [marketcal.option_expiry_time(d, "QQQ") for d in days]
        s = smiles[("QQQ", e[1])]
        self.assertAlmostEqual(s.forward / s.made_at, parity.carry(R, 0.006, self.TODAY, e[1], years(self.NOW, e[1])), places=12)
        self.assertEqual(smiles[("QQQ", e[2])].made_at, 495.0)

    def test_in_the_engine_they_are_priced_on_their_own_forward_in_index_terms(self):
        days, ratio = [date(2026, 12, 8), date(2026, 12, 24)], 40.0
        fs = [500.0, 498.7]
        etf, smiles, info = common.on_own_forwards(self.make(fs, days), "QQQ", 500.0, self.NOW, self.TODAY, R, 0.006)
        idx = quotes("NDXP", days[0], self.NOW, 20000.0) + quotes("NDXP", days[1], self.NOW, 20020.0)
        cs = idx + common.merge_etf(idx, etf, ratio, "NDX", 100.0, etf_q=0.006)
        res = engine.compute(chain(cs, 20000.0, self.NOW, etf_smiles=smiles, etf_fits=info, etf_ratio=ratio), CFG, self.NOW)
        self.assertEqual((res.forward["old_path"], res.forward["etf_fits"]), (0, info))
        n = 0
        for r in res.rows:
            c = r.contract
            if c.div_yield is None:
                continue
            f, t = fs[days.index(c.expiration.date())], r.t_years
            s = smiles[("QQQ", c.expiration)]
            self.assertAlmostEqual(r.carry[0], f / 500.0, delta=1e-5)
            # the option's own dollar gamma: 100 shares, in the ETF's own terms, per 1% of its price
            want = parity.spot_gamma(s.forward, c.own_strike, t, s.df, r.iv, s.forward / s.made_at) * 100 * s.made_at ** 2 * 0.01 * 100.0
            self.assertAlmostEqual(abs(r.exposure) / want, 1.0, delta=1e-5)
            n += 1
        self.assertGreater(n, 100)


class Sister(unittest.TestCase):
    """An expiry whose own quotes are an earlier session's, read off the other product's of this one (strike_vol.lent)."""
    WAS, NOW, DAY = at(8, 16), at(9, 9), date(2026, 12, 9)        # Tuesday's close, Wednesday 9:00 AM; 7 days on is the 16th, 9:00 AM
    DAYS = (9, 15, 16, 30)
    old = staticmethod(lambda k, s=1.0: 0.15 - 0.2 * math.log(k / s))
    new = staticmethod(lambda k, s=1.0: 0.35 - 0.6 * math.log(k / s))

    def evening(self, root, price, q, ks, days=DAYS, **kw):
        """The options of the days as they were quoted at Tuesday's close."""
        out = []
        for d in days:
            e = marketcal.option_expiry_time(date(2026, 12, d), root)
            f = price * parity.carry(R, q, self.WAS.date(), e, years(self.WAS, e))
            out += quotes(root, date(2026, 12, d), self.WAS, f, math.exp(-R * years(self.WAS, e)), lambda k: self.old(k, f), ks, greeks_time=self.WAS, **kw)
        return out

    def fresh(self, root, price, now, ks, days=DAYS, **kw):
        out = []
        for d in days:
            e = marketcal.option_expiry_time(date(2026, 12, d), root)
            f = price * parity.carry(R, 0.0, self.DAY, e, years(now, e))
            out += quotes(root, date(2026, 12, d), now, f, math.exp(-R * years(now, e)), lambda k: self.new(k, f), ks, **kw)
        return out

    def ndx(self, qqq, day, now=None, **kw):
        """NDX's evening options under QQQ's, the futures 1% up on the close."""
        now = now or self.NOW
        etf, smiles, info = common.on_own_forwards(qqq, "QQQ", 500.0, now, day, R, 0.006)
        idx = self.evening("NDXP", 20000.0, Q, range(18000, 22001, 50)) + [
            c.but(symbol=c.symbol + "AM") for c in self.evening("NDX", 20000.0, Q, range(18000, 22001, 50), (18,))]
        snap = chain(idx + common.merge_etf(idx, etf, 40.0, "NDX", 100.0, etf_q=0.006), 20000.0, now, etf_smiles=smiles, etf_fits=info, etf_ratio=40.0)
        snap = dataclasses.replace(snap, spot_time=self.WAS)
        move = {"price": 20200.0, "time": now, "label": "test", "interest": parity.settle_carry(R, Q, self.WAS.date(), self.DAY)}
        return snap, engine.compute(snap, CFG, now, move_to=move)

    def test_its_quotes_in_the_other_ones_prices(self):
        own = strike_vol.smile([(k, k >= 1000.0, p - 0.05, p + 0.05, 0.02) for k in (900.0, 1000.0, 1100.0)
                                for p in [parity.black_price(1000.0, k, 0.02, 0.99, 0.15, k >= 1000.0)]], 1000.0, 0.99, 0.02, 1000.0, self.WAS.date())
        hers = strike_vol.smile([(k, k >= 50.0, p - 0.01, p + 0.01, 0.02) for k in (44.0, 46.0, 48.0, 50.0, 52.0, 54.0)
                                 for p in [parity.black_price(50.0, k, 0.02, 0.98, self.new(k, 50.0), k >= 50.0)]], 50.0, 0.98, 0.02, 50.1, self.DAY)
        key = ("QQQ", self.NOW)
        s = strike_vol.lent(own, [500.0, 900.0, 1010.0, 1100.0, 1500.0], key, hers, 1010.0, 1009.0)
        self.assertEqual((s.forward, s.df, s.t, s.made_at, s.made_on, s.lent_by, s.caps), (1010.0, 0.99, 0.02, 1009.0, self.DAY, key, {}))
        self.assertIs(s.own, own)
        for (k, call, bid, ask, t, v), b in zip(s.quotes, hers.quotes):
            self.assertEqual((call, t, v), (b[1], b[4], b[5]))
            self.assertAlmostEqual(k, b[0] * 20.2, places=9)
            self.assertAlmostEqual(strike_vol.solve(0.5 * (bid + ask), 1010.0, k, t, 0.99, call), v, places=6)      # her price in these terms
        vs = {round(q[0], 6): q[5] for q in s.quotes}
        self.assertAlmostEqual(s.vols[1010.0][0], vs[1010.0], places=9)                    # at the money for both
        self.assertEqual({k: x[1] for k, x in s.vols.items()}, {500.0: "beyond", 900.0: "between", 1010.0: "between", 1100.0: "beyond", 1500.0: "beyond"})
        self.assertAlmostEqual(s.vols[1500.0][0], 0.5 * s.quotes[-1][5], places=12)        # the floor: half of the last one's

    def test_ndx_before_the_open_reads_qqqs_volatilities(self):
        snap, res = self.ndx(self.fresh("QQQ", 505.0, self.NOW, range(450, 561)), self.DAY)
        self.assertEqual([(x["root"], x["expiry"][:10], x["by"]) for x in res.forward["lent"]], [("NDXP", "2026-12-09", "QQQ"), ("NDXP", "2026-12-15", "QQQ")])
        seen = set()
        for r in res.rows:
            c, k = r.contract, r.contract.strike
            if c.div_yield is not None:
                continue
            f = r.carry[0] * res.spot
            near = c.root == "NDXP" and c.expiration.day in (9, 15)
            was = parity.carry(R, Q, self.WAS.date(), c.expiration, years(self.WAS, c.expiration))
            self.assertAlmostEqual(r.carry[0], was * parity.settle_carry(R, Q, self.WAS.date(), self.DAY), delta=1e-5)      # the forward stays its own
            if abs(k / f - 1) < 0.05:
                self.assertAlmostEqual(r.iv, self.new(k, f) if near else self.old(k, 20000.0 * was), delta=1e-3, msg=(c.root, c.expiration, k))
                seen.add((c.root, c.expiration.day, near))
        self.assertEqual(seen, {("NDXP", 9, True), ("NDXP", 15, True), ("NDXP", 16, False), ("NDXP", 30, False), ("NDX", 18, False)})
        self.assertAlmostEqual(res.expected_move["atm_iv"], 0.35, delta=2e-3)              # what is left of today
        ex = extras.compute_extras(snap, CFG, res)["expected_move"]                        # the session's, week's and month's: its own quotes, at their time
        self.assertAlmostEqual(ex["daily_iv"], 0.15, delta=2e-3)
        self.assertAlmostEqual(ex["daily_points"], 20000.0 * 0.15 * math.sqrt(years(self.WAS, at(9, 16))), delta=5.0)

    def test_nothing_is_lent_without_fresh_quotes(self):
        qqq = self.fresh("QQQ", 505.0, self.NOW, range(450, 561))
        few = [c for c in qqq if c.expiration.day != 9 or 503 <= c.strike <= 507]
        self.assertEqual([x["expiry"][8:10] for x in self.ndx(few, self.DAY)[1].forward["lent"]], ["15"])                  # five quotes: one too few
        old = self.evening("QQQ", 500.0, 0.0, range(450, 551))
        _, res = self.ndx(old, self.WAS.date())                                            # QQQ's are the evening's too
        self.assertEqual(res.forward["lent"], [])
        self.assertAlmostEqual(res.expected_move["atm_iv"], 0.15, delta=2e-2)

    def test_spy_at_night_reads_spxws(self):
        now = at(8, 21)
        spy, smiles, info = common.on_own_forwards(self.evening("SPY", 500.0, 0.0, range(450, 551)), "SPY", 500.0, now, self.WAS.date(), R, 0.012)
        idx = [c.but(underlying="SPX") for c in self.fresh("SPXW", 5050.0, now, range(4500, 5600, 5))]
        res = engine.compute(chain(idx + common.merge_etf(idx, spy, 10.0, "SPX", 100.0, etf_q=0.012), 5000.0, now, etf_smiles=smiles, etf_fits=info,
                                   etf_ratio=10.0), CFG, now)
        self.assertTrue(res.forward["options_live"])
        self.assertEqual([(x["root"], x["expiry"][8:10], x["by"]) for x in res.forward["lent"]], [("SPY", "09", "SPXW"), ("SPY", "15", "SPXW")])
        n = 0
        for r in res.rows:
            c = r.contract
            if c.root == "SPY" and abs(c.strike / 5000 - 1) < 0.03:
                own = smiles[("SPY", c.expiration)]
                ct = own.forward / own.made_at * parity.settle_carry(R, Q, self.WAS.date(), self.DAY)
                self.assertAlmostEqual(r.carry[0], ct, places=12)
                self.assertAlmostEqual(r.iv, self.new(c.strike, ct * res.spot) if c.expiration.day in (9, 15) else self.old(c.strike, 10 * own.forward), delta=1e-3)
                n += 1
        self.assertGreater(n, 100)

    def test_in_the_session_every_expiry_has_its_own(self):
        now = at(9, 10)
        etf, smiles, info = common.on_own_forwards(self.fresh("QQQ", 505.0, now, range(450, 561)), "QQQ", 505.0, now, self.DAY, R, 0.006)
        idx = [c for d in self.DAYS for c in quotes("NDXP", date(2026, 12, d), now, 20200.0, ks=range(18000, 22001, 50))]
        res = engine.compute(chain(idx + common.merge_etf(idx, etf, 40.0, "NDX", 100.0, etf_q=0.006), 20200.0, now, etf_smiles=smiles, etf_fits=info,
                                   etf_ratio=40.0), CFG, now)
        self.assertEqual(res.forward["lent"], [])
        self.assertAlmostEqual(next(r.iv for r in res.rows if r.contract.root == "NDXP" and r.contract.strike == 20200.0), smile(20200.0), delta=1e-3)


class HeldBatches(unittest.TestCase):
    """The provider's later expiries: the price that goes with a held batch, and none held across the open."""
    def provider(self, clock, forward):
        from types import SimpleNamespace
        p = tradier.TradierProvider(token="x", opener=lambda *a, **k: None, clock=lambda: clock[0].timestamp(), limiter=SimpleNamespace(wait=lambda: None))
        p.expirations = lambda sym, at=None: ["2026-12-08", "2026-12-30"]
        p.asked = []

        def rows(sym, d, mult, now, asked=None):
            p.asked.append(d)
            return [(c, now, now) for c in quotes("NDXP", date.fromisoformat(d), now, forward[0])]
        p._chain_rows = rows
        return p

    def test_a_batch_keeps_todays_forward_of_the_pass_that_asked_for_it(self):
        clock, f = [at(8, 10)], [20000.0]
        p = self.provider(clock, f)
        price = lambda: {r[0].asked_price for r in p._chain("NDX", 100, clock[0], 45, True, 20000.0) if r[0].expiration.date() == date(2026, 12, 30)}
        self.assertAlmostEqual(price().pop(), 20000.0, delta=0.05)
        clock[0], f[0] = at(8, 10, 1), 20090.0
        self.assertAlmostEqual(price().pop(), 20000.0, delta=0.05)               # held: its own pass's, not today's new one
        self.assertEqual(p.asked, ["2026-12-08", "2026-12-30", "2026-12-08"])
        clock[0] = at(8, 10, 6)
        self.assertAlmostEqual(price().pop(), 20090.0, delta=0.05)               # five minutes on it is asked again

    def test_outside_the_session_no_price_is_claimed_and_nothing_is_held_across_the_open(self):
        clock, f = [at(8, 9, 28)], [20000.0]
        p = self.provider(clock, f)
        rows = p._chain("NDX", 100, clock[0], 45, True, 20000.0)
        self.assertEqual({r[0].asked_price for r in rows}, {None})
        clock[0] = at(8, 9, 31)
        rows = p._chain("NDX", 100, clock[0], 45, True, 20000.0)
        self.assertEqual(p.asked.count("2026-12-30"), 2)                         # three minutes old, but the evening's quotes
        self.assertTrue(all(r[0].asked_price for r in rows if r[0].expiration.date() == date(2026, 12, 30)))


if __name__ == "__main__":
    unittest.main()
