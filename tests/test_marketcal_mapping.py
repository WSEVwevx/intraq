"""The market calendar (gexsys/marketcal.py) on known dates, and index prices turned into futures prices (gexsys/mapping.py)."""
import json
import random
import shutil
import subprocess
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from gexsys import marketcal as mc, service, session
from gexsys.mapping import MappingContext, MappingError, distance, futures_price, map_summary, round_to_tick

U = timezone.utc


class TestCalendar(unittest.TestCase):
    def test_holidays_2026(self):
        h = mc.nyse_holidays(2026)
        for d in (date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16), date(2026, 4, 3), date(2026, 5, 25),
                  date(2026, 6, 19), date(2026, 7, 3), date(2026, 9, 7), date(2026, 11, 26), date(2026, 12, 25)):
            self.assertIn(d, h, d)

    def test_calendar_for_page_clock(self):
        from gexsys.component import _calendar
        c = _calendar(datetime(2027, 1, 1, 3, 0, tzinfo=U))          # still Dec 31 in New York
        self.assertIn("2026-11-26", c["holidays"])
        self.assertIn("2027-11-25", c["holidays"])
        self.assertEqual(c["early_closes"][:2], ["2026-11-27", "2026-12-24"])

    def test_saturday_new_year_not_observed(self):
        self.assertNotIn(date(2021, 12, 31), mc.nyse_holidays(2021))
        self.assertNotIn(date(2021, 12, 31), mc.nyse_holidays(2022))

    def test_early_closes(self):
        e = mc.early_closes(2026)
        self.assertIn(date(2026, 11, 27), e)
        self.assertIn(date(2026, 12, 24), e)
        self.assertNotIn(date(2026, 7, 3), e)            # holiday itself in 2026
        self.assertIn(date(2025, 7, 3), mc.early_closes(2025))
        self.assertEqual(mc.session_state(datetime(2026, 11, 27, 18, 10, tzinfo=U)), "ETH")      # 13:10 ET
        self.assertEqual(mc.session_state(datetime(2026, 11, 27, 18, 30, tzinfo=U)), "CLOSED")   # 13:30 ET, futures halted
        self.assertEqual(mc.session_state(datetime(2026, 12, 24, 23, 30, tzinfo=U)), "CLOSED")   # Christmas Eve evening

    def test_holiday_globex_sessions(self):
        # Thanksgiving: the futures trade from the evening before to a 13:00 ET halt, then reopen at 18:00
        s = lambda y, m, d, hh, mm=0: mc.session_state(datetime(y, m, d, hh, mm, tzinfo=mc.NY))
        self.assertEqual([s(2026, 11, 26, 8), s(2026, 11, 26, 12, 59), s(2026, 11, 26, 13), s(2026, 11, 26, 18, 30)],
                         ["ETH", "ETH", "HOLIDAY", "ETH"])
        self.assertEqual((s(2027, 1, 18, 10), s(2027, 1, 18, 14)), ("ETH", "HOLIDAY"))             # MLK Day: same
        # full closures: Christmas, New Year's Day (and no session the evening before), Good Friday
        self.assertEqual((s(2026, 12, 25, 10), s(2027, 1, 1, 10), s(2026, 12, 31, 18, 30)), ("HOLIDAY", "HOLIDAY", "CLOSED"))
        self.assertEqual((s(2026, 4, 2, 18, 30), s(2026, 4, 3, 10)), ("CLOSED", "HOLIDAY"))
        self.assertEqual(s(2027, 1, 3, 18, 30), "ETH")                                              # Sunday reopen

    def test_when_each_options_quotes_are_this_mornings(self):
        at = lambda d, h, m=0: datetime(2026, 12, d, h, m, tzinfo=mc.NY)
        # SPX options overnight: from 8:15 PM ET; from the futures' reopen (6:00 PM) until then their quotes are the 5:00 PM ones
        self.assertEqual([mc.gth_quotes(at(21, h, m)) for h, m in ((15, 0), (16, 30), (18, 0), (20, 14), (20, 15), (23, 0))],
                         [False, True, False, False, True, True])                # 3:00 PM is the cash session, which needs no such word
        self.assertTrue(mc.gth_quotes(at(22, 9, 20)))
        self.assertFalse(mc.gth_quotes(at(27, 18, 30)))                          # a Sunday evening before 8:15 PM ET
        self.assertFalse(mc.gth_quotes(at(26, 21)))                              # a Saturday
        # QQQ and SPY options: this morning's from 7:30 ET to the bell, on a trading day only
        self.assertEqual([mc.etf_quotes_from(at(24, h, m)) for h, m in ((7, 29), (7, 30), (9, 29), (9, 30))],
                         [None, at(24, 7, 30), at(24, 7, 30), None])
        self.assertIsNone(mc.etf_quotes_from(at(25, 8)))
        # an AM-settled monthly stops trading the evening before; the weekly of the same day trades to its close
        self.assertEqual(mc.option_trades_until(date(2026, 12, 18), "SPX"), at(17, 17))
        self.assertEqual(mc.option_trades_until(date(2026, 12, 18), "SPXW"), at(18, 16))
        self.assertEqual(mc.option_trades_until(date(2026, 12, 24), "SPXW"), at(24, 13))

    def test_dst_transitions(self):
        # 2026-03-08 spring forward. 09:35 EST = 14:35Z (Fri); 09:35 EDT = 13:35Z (Mon)
        self.assertEqual(mc.session_state(datetime(2026, 3, 6, 14, 35, tzinfo=U)), "RTH")
        self.assertEqual(mc.session_state(datetime(2026, 3, 6, 13, 35, tzinfo=U)), "ETH")
        self.assertEqual(mc.session_state(datetime(2026, 3, 9, 13, 35, tzinfo=U)), "RTH")
        # 2026-11-01 fall back. Mon 09:30 EST = 14:30Z
        self.assertEqual(mc.session_state(datetime(2026, 11, 2, 14, 30, tzinfo=U)), "RTH")
        self.assertEqual(mc.session_state(datetime(2026, 11, 2, 13, 45, tzinfo=U)), "ETH")

    def test_globex_hours(self):
        self.assertEqual(mc.session_state(datetime(2026, 10, 24, 15, 0, tzinfo=U)), "CLOSED")   # Saturday
        self.assertEqual(mc.session_state(datetime(2026, 10, 25, 22, 30, tzinfo=U)), "ETH")     # Sun 18:30 EDT
        self.assertEqual(mc.session_state(datetime(2026, 10, 20, 21, 30, tzinfo=U)), "CLOSED")  # 17:30 halt
        self.assertEqual(mc.session_state(datetime(2026, 12, 25, 15, 0, tzinfo=U)), "HOLIDAY")
        self.assertEqual(mc.session_state(datetime(2026, 11, 26, 23, 30, tzinfo=U)), "ETH")      # Thanksgiving 18:30 reopen
        self.assertEqual(mc.session_state(datetime(2026, 4, 3, 22, 30, tzinfo=U)), "HOLIDAY")    # Good Friday: weekend next
        self.assertEqual(mc.refresh_interval(datetime(2026, 10, 20, 15, 0, tzinfo=U)), 60)

    def test_rollover(self):
        self.assertEqual(mc.roll_date(2026, 12), date(2026, 12, 10))
        self.assertEqual(mc.front_contract("NQ", date(2026, 12, 9)), "NQZ6")
        self.assertEqual(mc.front_contract("NQ", date(2026, 12, 10)), "NQH7")
        self.assertEqual(mc.front_contract("ES", date(2026, 10, 20)), "ESZ6")
        self.assertEqual(mc.front_contract("ES", date(2026, 9, 10)), "ESZ6")
        self.assertEqual(mc.front_contract("ES", date(2026, 9, 9)), "ESU6")

    def test_option_expiry_times(self):
        self.assertEqual(mc.option_expiry_time(date(2026, 11, 20), "SPX").hour, 9)
        self.assertEqual(mc.option_expiry_time(date(2026, 11, 20), "SPXW").hour, 16)
        self.assertEqual(mc.option_expiry_time(date(2026, 11, 27), "SPXW").hour, 13)   # early close
        t = mc.option_expiry_time(date(2026, 11, 20), "QQQ")
        self.assertEqual(t.utcoffset(), timedelta(hours=-5))                            # EST after DST end


class TestMapping(unittest.TestCase):
    T = datetime(2026, 10, 20, 15, 0, tzinfo=U)

    def ctx(self, market="NQ", source="NDX", method="ratio", f=20200.0, u=20000.0, ft=None, ut=None, **kw):
        return MappingContext(market, source, method, f, ft or self.T, u, ut or self.T, **kw)

    def test_ratio_and_offset(self):
        c = self.ctx()
        c.validate()
        self.assertAlmostEqual(c.map_price(19800), 19998.0)
        o = self.ctx(method="offset")
        o.validate()
        self.assertAlmostEqual(o.map_price(19800), 20000.0)

    def test_etf_requires_ratio(self):
        with self.assertRaises(MappingError):
            self.ctx(source="QQQ", method="offset", u=487.0).validate()
        c = self.ctx(source="QQQ", u=487.0)
        c.validate()
        self.assertAlmostEqual(c.map_price(490.0), 490.0 * 20200 / 487)

    def test_micro_contracts_share_full_size_sources(self):
        self.ctx(market="MNQ").validate()
        self.ctx(market="MES", source="SPY", f=5860, u=584).validate()

    def test_cross_index_refused(self):
        with self.assertRaises(MappingError):
            self.ctx(market="NQ", source="SPX").validate()

    def test_stale_basis_refused(self):
        with self.assertRaises(MappingError):
            self.ctx(ut=self.T - timedelta(minutes=10)).validate()
        with self.assertRaises(MappingError):
            self.ctx(u=None).validate()

    def test_futures_options_identity_and_calendar(self):
        c = MappingContext("ES", "ES_FOP", "identity", None, None, None, None)
        c.validate()
        self.assertEqual(c.map_price(5850), 5850)
        cal = MappingContext("ES", "ES_FOP", "calendar_offset", None, None, None, None, calendar_spread=52.5)
        cal.validate()
        self.assertEqual(cal.map_price(5850), 5902.5)
        with self.assertRaises(MappingError):
            MappingContext("ES", "ES_FOP", "calendar_offset", None, None, None, None).validate()

    def test_one_futures_price_on_every_page(self):
        """28 Dec 2026: the header took zero gamma from two decimals, as the paste holds it, the Cockpit from all of them: a tick apart in 1% of the readings."""
        now = datetime(2026, 10, 27, 14, tzinfo=timezone.utc)
        rnd = random.Random(20261228)
        cases = [(20150.6155, 1.01, 0.0)]                                             # made up: 20,352.12 by itself, 20,352.13 from 20,150.62, on either side of a tick's middle
        for _ in range(3000):
            c = MappingContext("NQ", "NDX", "ratio", futures_price=rnd.uniform(18000, 30000), source_price=20000.0, futures_time=now, source_time=now)
            p = rnd.uniform(15000, 30000)
            self.assertEqual(futures_price(p, c.factor, c.offset), round_to_tick(c.map_price(p), 0.25))      # the header, the paste and TradingView
            cases.append((p, c.factor, rnd.choice((0.0, 0.0, 12.25))))
        self.assertEqual(futures_price(*cases[0]), 20352.25)
        self.assertGreater(sum(futures_price(p, f, o) != round_to_tick(p * f + o, 0.25) for p, f, o in cases), 10)      # what the old way got wrong
        same = [futures_price(*x) for x in cases]
        self.assertEqual([service._fut(p, (f, o)) for p, f, o in cases], same)
        saved = lambda p, f, o: {"asof": "2026-10-27T14:00:00+00:00", "zero_gamma": {"price": p}, "futures_map": {"factor": f, "offset": o}}
        self.assertEqual([session._as_answered(saved(*x))["levels"]["ZG"] for x in cases], same)
        if shutil.which("node"):
            js = (Path(__file__).resolve().parents[1] / "dashboard" / "js" / "core.js").read_text(encoding="utf-8")
            src = next(x for x in js.splitlines() if x.startswith("const futPx = ")) + f"\nconsole.log(JSON.stringify({json.dumps(cases)}.map(x => futPx(...x))));"
            self.assertEqual(json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout), same)

    def test_tick_and_distance(self):
        self.assertEqual(round_to_tick(20123.37, 0.25), 20123.25)
        d = distance(20000.0, 20012.5, 0.25)
        self.assertEqual(d["ticks"], 50.0)
        self.assertAlmostEqual(d["pct"], 0.0625)

    def test_map_summary_keeps_source_price(self):
        s = {"zero_gamma": {"price": 19900.0}, "call_wall": {"price": 20100.0}, "concentrations": [
            {"price": 20000.0, "share": 0.2, "sign": "+"}], "clusters": [], "zero_gamma_alternatives": [19900.0]}
        m = map_summary(s, self.ctx())
        self.assertEqual(m["call_wall"]["src_price"], 20100.0)
        self.assertEqual(m["call_wall"]["price"], round_to_tick(20100 * 1.01, 0.25))
        self.assertTrue(m["mapping"]["proxy"])


if __name__ == "__main__":
    unittest.main()
