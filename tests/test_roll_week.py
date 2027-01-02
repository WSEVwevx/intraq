"""The futures mapping in a roll week (fix of 20 Dec 2026, owner's rule).

From 14 Dec 2026 to the 18 Dec open the website priced December's carry model while Yahoo's 1-minute NQ=F / ES=F
already showed March (it switched at 11:30 ET / 05:30 ET on 14 Dec), rejected the measured basis as 0.9-1.1% from
the model and showed levels about 279 NQ / 63 ES points below March. The rule now: the contract TradingView's NQ1!
shows (marketcal.chart_contract: the next one from the roll date's Globex open), measured on Yahoo's bars of that
contract (NQH27.CME), NQ=F only when it matches that contract's carry model within MAX_MODEL_GAP (0.4%).

Expected values are worked by hand here (third Fridays, roll dates, exp((r - q) T)), sharing only the synthetic bars.
Tolerances fixed before running: contracts, symbols, labels and accept/reject exact; ratios 1e-12; the model 1e-12.
"""
import io
import json
import math
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

from gexsys import basis, heatmap, marketcal, pipeline

NY = marketcal.NY
YEAR = 365 * 86400


def at(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=NY)


def bars(start: datetime, n: int, base: float, ratio: float = 1.0) -> dict:
    """{minute: price}: n minutes from start, moving every minute (the futures and index move together)."""
    t0 = int(start.timestamp())
    return {t0 + 60 * i: ratio * (base + 10.0 * (i * 7 % 5)) for i in range(n)}


NIGHT = 1.0107 * math.exp(-(0.04 - 0.007) / 365)        # NDX, Tue 15 Dec's close to Wed: one day of interest and dividends


def stub(series: dict):
    """_yahoo_1m from a dict of symbol -> bars; any other symbol fails like a refused request."""
    def get(sym, asof):
        if sym not in series:
            raise OSError(f"{sym} refused")
        v = series[sym]
        if isinstance(v, Exception):
            raise v
        return v
    return get


class GlobexDate(unittest.TestCase):
    def test_the_trading_day_whose_globex_day_holds_t(self):
        for t, want in ((at(2026, 12, 9, 16, 59), date(2026, 12, 9)),
                        (at(2026, 12, 9, 17, 0), date(2026, 12, 10)),      # the halt belongs to the next day
                        (at(2026, 12, 9, 18, 0), date(2026, 12, 10)),      # the Globex open of the roll date
                        (at(2026, 12, 18, 17, 30), date(2026, 12, 21)),    # Friday evening: Monday
                        (at(2026, 12, 19, 12, 0), date(2026, 12, 21)),     # Saturday
                        (at(2026, 11, 26, 12, 0), date(2026, 11, 27))):    # Thanksgiving
            self.assertEqual(marketcal.globex_date(t), want, t)


class ChartContract(unittest.TestCase):
    """NQ1! switches by TradingView's volume rule, on average 6 business days before the expiry: the roll date
    (third Friday - 8 days). Dec 2026: third Friday 18 Dec, roll date Thu 10 Dec, Globex open Wed 9 Dec 18:00 ET."""

    def test_the_next_contract_from_the_roll_dates_globex_open(self):
        for t, want in ((at(2026, 12, 9, 16, 59), "NQZ6"),
                        (at(2026, 12, 9, 18, 0), "NQH7"),
                        (at(2026, 12, 14, 11, 29), "NQH7"),      # Yahoo's NQ=F still showed December here
                        (at(2026, 12, 18, 9, 29), "NQH7"),
                        (at(2027, 3, 10, 16, 59), "NQH7"),       # March 2027: third Friday 19 Mar, roll date Thu 11 Mar
                        (at(2027, 3, 10, 18, 0), "NQM7"),
                        (at(2027, 3, 21, 18, 5), "NQM7")):
            self.assertEqual(marketcal.chart_contract("NQ", t), want, t)
            self.assertEqual(basis.futures_expiry("MNQ", t)[0], want, t)

    def test_symbols_and_expiries(self):
        for t, mkt, sym, exp in ((at(2026, 12, 1, 10), "NQ", "NQZ26.CME", at(2026, 12, 18, 9, 30)),
                                 (at(2026, 12, 15, 10), "ES", "ESH27.CME", at(2027, 3, 19, 9, 30)),
                                 (at(2027, 3, 12, 10), "MES", "ESM27.CME", at(2027, 6, 17, 9, 30)),   # 18 Jun 2027: Juneteenth observed
                                 (at(2029, 12, 14, 12), "NQ", "NQH30.CME", at(2030, 3, 15, 9, 30))):  # the decade turns
            self.assertEqual(basis.yahoo_contract(mkt, t), sym, t)
            self.assertEqual(basis.futures_expiry(mkt, t)[1], exp, t)

    def test_the_model_is_that_contracts_carry(self):
        t = at(2026, 12, 15, 10)
        days = (at(2027, 3, 19, 9, 30) - t).total_seconds() / YEAR      # 93.98 days: March, not December's 2.98
        self.assertAlmostEqual(basis.model_basis("NDX", t), math.exp((0.04 - 0.007) * days), delta=1e-12)
        self.assertAlmostEqual(basis.model_basis("SPX", t), math.exp((0.04 - 0.013) * days), delta=1e-12)
        fv, code, r, q = basis.carry_fair_value("NQ", "NDX", 26000.0, t, rate=0.04, div_yield=0.007)
        self.assertEqual(code, "NQH7")
        self.assertAlmostEqual(fv, 26000.0 * math.exp(0.033 * days), delta=1e-9)


class MeasuredBasis(unittest.TestCase):
    T = at(2026, 12, 15, 10, 0)

    def ob(self, series, t=None):
        with mock.patch.object(basis, "_yahoo_1m", stub(series)):
            return basis.observed_basis("NDX", t or self.T)

    def rth(self, ratio, t=None):
        return bars((t or self.T) - timedelta(minutes=29), 30, 26000.0, ratio)

    def test_a_roll_week_with_rolled_bars_measures_the_next_contract(self):
        # 15 Dec 2026 10:00 ET, the real NQH27.CME / ^NDX median: 1.011148 (old code: 1.09% from December's model)
        got = self.ob({"NQH27.CME": self.rth(1.011148), "^NDX": self.rth(1.0)})
        self.assertAlmostEqual(got[0], 1.011148, delta=1e-12)
        self.assertEqual(got[3], "NQH27.CME")
        self.assertEqual(got[2], "measured NQH27.CME / ^NDX basis (15-minute median to Dec 15, 10:00 AM ET)")

    def test_the_limit_is_four_tenths_of_a_percent_of_the_contracts_model(self):
        m = basis.model_basis("NDX", self.T)
        self.assertEqual(basis.MAX_MODEL_GAP, 0.004)
        for gap, ok in ((0.00288, True),          # the largest seen from the roll date (NQ, 15 Dec 2026)
                        (0.0039, True), (0.0041, False), (-0.0041, False)):
            got = self.ob({"NQH27.CME": self.rth(m * (1 + gap)), "^NDX": self.rth(1.0)})
            self.assertEqual(got is not None, ok, gap)

    def test_the_continuous_series_stands_in_only_for_the_same_contract(self):
        idx = self.rth(1.0)
        # the contract's own bars refused, NQ=F on March: used, and the label says so
        got = self.ob({"NQ=F": self.rth(1.0107), "^NDX": idx})
        self.assertEqual((round(got[0], 12), got[3]), (1.0107, "NQ=F"))
        self.assertIn("it matched NQH7, NQH27.CME was not usable", got[2])
        # NQ=F still on December (as from 10 Dec to 14 Dec 11:30 ET): 0.79% from March's model, refused
        self.assertIsNone(self.ob({"NQ=F": self.rth(1.0006), "^NDX": idx}))
        # the pipeline then prices March's carry, never December's
        from types import SimpleNamespace
        snap = SimpleNamespace(spot=26000.0, spot_time=self.T, fetched_at=self.T)
        cfg = SimpleNamespace(futures_ref={"mode": "observed"}, source="NDX", market="NQ")
        with mock.patch.object(basis, "_yahoo_1m", stub({"NQ=F": self.rth(1.0006), "^NDX": idx})):
            fp, ft, mode, sp, stime = pipeline._futures_ref(cfg, snap, None)
        self.assertTrue(mode.startswith("carry-model fair value for NQH7"), mode)
        self.assertAlmostEqual(fp / 26000.0, basis.model_basis("NDX", self.T), delta=1e-12)

    def test_outside_a_roll_week_nothing_changes_but_the_symbol(self):
        t = at(2026, 12, 1, 10, 0)                    # December is the front month; its model 1.00154
        fut, idx = bars(t - timedelta(minutes=29), 30, 26000.0, 1.0012), bars(t - timedelta(minutes=29), 30, 26000.0)
        with mock.patch.object(basis, "_yahoo_1m", stub({"NQZ26.CME": fut, "NQ=F": fut, "^NDX": idx})):
            got = basis.observed_basis("NDX", t)
            want = basis.median_ratio(fut, idx, t)
        self.assertEqual((got[0], got[1], got[3]), (want[0], want[1], "NQZ26.CME"))
        self.assertAlmostEqual(got[0], 1.0012, delta=1e-12)

    def test_only_bars_at_or_before_asof(self):
        fut, idx = self.rth(1.011148), self.rth(1.0)
        late = {t + 3600: v * 1.37 for t, v in fut.items()}
        a = self.ob({"NQH27.CME": fut, "^NDX": idx})
        b = self.ob({"NQH27.CME": {**fut, **late}, "^NDX": {**idx, **{t: v * 1.37 for t, v in late.items()}}})
        self.assertEqual(a, b)


class OvernightInARollWeek(unittest.TestCase):
    """15 Dec 2026, 9:00 PM ET: the futures trade, NDX options do not. Held at the close 41 times that week."""
    ASOF = at(2026, 12, 15, 21, 0)
    CLOSE = at(2026, 12, 15, 16, 0)

    def series(self, futures_sym="NQH27.CME", ratio=1.0107):
        fut = bars(self.CLOSE - timedelta(minutes=29), 30, 26000.0, ratio)
        fut[int(at(2026, 12, 15, 20, 50).timestamp())] = 26500.0                # the newest futures bar
        return {futures_sym: fut, "^NDX": bars(self.CLOSE - timedelta(minutes=29), 30, 26000.0)}

    def test_the_futures_implied_price_moves(self):
        self.assertEqual(marketcal.session_state(self.ASOF), "ETH")
        with mock.patch.object(basis, "_yahoo_1m", stub(self.series())):
            got = basis.futures_implied("NDX", 26000.0, self.ASOF)
        self.assertEqual(got["futures"], 26500.0)
        self.assertAlmostEqual(got["basis"], NIGHT, delta=1e-12)
        self.assertAlmostEqual(got["price"], 26500.0 / got["basis"], delta=1e-9)
        self.assertTrue(got["label"].startswith("NQH7 futures 26,500.00 (8:50 PM ET) / the close's basis, with interest to the next session, 1.010609"), got["label"])

    def test_the_price_comes_from_the_series_the_basis_was_measured_on(self):
        with mock.patch.object(basis, "_yahoo_1m", stub(self.series("NQ=F"))):
            got = basis.futures_implied("NDX", 26000.0, self.ASOF)
        self.assertEqual((got["futures"], round(got["basis"], 12)), (26500.0, round(NIGHT, 12)))
        with mock.patch.object(basis, "_yahoo_1m", stub(self.series("NQ=F", ratio=1.0006))):   # NQ=F on December
            got = basis.futures_implied("NDX", 26000.0, self.ASOF)
        self.assertNotIn("price", got)
        self.assertIn("NQH27.CME bars unavailable", got["why"])

    def test_later_bars_change_nothing(self):
        s = self.series()
        later = dict(s, **{k: {**v, **{int(self.ASOF.timestamp()) + 60 * i: 1.37 * 26500 for i in range(1, 30)}}
                           for k, v in s.items()})
        with mock.patch.object(basis, "_yahoo_1m", stub(s)):
            a = basis.futures_implied("NDX", 26000.0, self.ASOF)
        with mock.patch.object(basis, "_yahoo_1m", stub(later)):
            b = basis.futures_implied("NDX", 26000.0, self.ASOF)
        self.assertEqual(a, b)


class StitchedCandles(unittest.TestCase):
    """The heatmap, Bias replay and reaction stats draw the levels on candles of the levels' own contract."""

    def fake(self, prices: dict, calls: list, fail=(), span=(at(2026, 12, 7, 0), at(2026, 12, 11, 12))):
        start, end = (int(x.timestamp()) for x in span)

        def fetch(sym, tf):
            calls.append(sym)
            if sym in fail:
                raise OSError("refused")
            p = prices[sym]
            return [[t, p, p, p, p, 1] for t in range(start, end + 1, 3600)]
        return fetch

    def test_each_bar_from_the_contract_of_its_time(self):
        calls = []
        got = heatmap.fetch_candles("NQ", "5m", now=at(2026, 12, 11, 12), fetch=self.fake({"NQZ26.CME": 100.0, "NQH27.CME": 101.0}, calls))
        self.assertEqual(calls, ["NQH27.CME", "NQZ26.CME"])
        switch = at(2026, 12, 9, 17, 0).timestamp()
        self.assertTrue(all(b[4] == (100.0 if b[0] < switch else 101.0) for b in got))
        self.assertEqual(len(got), len(range(int(at(2026, 12, 7, 0).timestamp()), int(at(2026, 12, 11, 12).timestamp()) + 1, 3600)))
        self.assertEqual([b[0] for b in got], sorted(b[0] for b in got))

    def test_without_the_older_contract_the_newer_one_alone(self):
        calls = []
        got = heatmap.fetch_candles("NQ", "5m", now=at(2026, 12, 11, 12),
                                    fetch=self.fake({"NQH27.CME": 101.0}, calls, fail=("NQZ26.CME",)))
        self.assertTrue(got and all(b[4] == 101.0 for b in got))

    def test_one_contract_one_request(self):
        calls = []
        got = heatmap.fetch_candles("ES", "5m", now=at(2026, 12, 4, 12),
                                    fetch=self.fake({"ESZ26.CME": 7000.0}, calls, span=(at(2026, 11, 30, 0), at(2026, 12, 4, 12))))
        self.assertEqual((calls, {b[4] for b in got}), (["ESZ26.CME"], {7000.0}))
        self.assertIsNone(heatmap.STOOD_IN["ES"])

    def test_without_the_contract_the_continuous_series_stands_in_and_says_so(self):
        for fail, prices in ((("NQH27.CME",), {"NQ%3DF": 99.0}), ((), {"NQH27.CME": None, "NQ%3DF": 99.0})):
            calls = []
            fetch = self.fake(prices, calls, fail=fail, span=(at(2026, 12, 14, 0), at(2026, 12, 18, 12)))
            empty = lambda sym, tf: [] if prices.get(sym, 0) is None else fetch(sym, tf)
            got = heatmap.fetch_candles("NQ", "5m", now=at(2026, 12, 18, 12), fetch=empty)
            self.assertTrue(got and all(b[4] == 99.0 for b in got))
            self.assertIn("NQH27.CME", heatmap.STOOD_IN["NQ"])
        calls = []
        heatmap.fetch_candles("NQ", "5m", now=at(2026, 12, 18, 12),
                              fetch=self.fake({"NQH27.CME": 101.0}, calls, span=(at(2026, 12, 14, 0), at(2026, 12, 18, 12))))
        self.assertEqual((calls, heatmap.STOOD_IN["NQ"]), (["NQH27.CME"], None))

    def test_both_failing_is_an_error_not_an_empty_chart(self):
        with self.assertRaises(OSError):
            heatmap.fetch_candles("NQ", "5m", now=at(2026, 12, 18, 12),
                                  fetch=self.fake({}, [], fail=("NQH27.CME", "NQ%3DF")))


class InterestToTheNextSession(unittest.TestCase):
    """The held ratio falls by the interest between two sessions' payment days (24 Dec 2026)."""

    def test_the_day_a_trade_is_paid_for(self):
        paid = lambda *d: marketcal.settlement_date(date(*d))
        for d, want in (((2026, 12, 22), (2026, 12, 23)), ((2026, 12, 23), (2026, 12, 24)), ((2026, 12, 24), (2026, 12, 28)),
                        ((2026, 12, 18), (2026, 12, 21)), ((2026, 11, 25), (2026, 11, 27)), ((2026, 12, 31), (2027, 1, 4)),
                        ((2026, 10, 9), (2026, 10, 13)), ((2026, 10, 12), (2026, 10, 13)), ((2026, 11, 10), (2026, 11, 12))):
            self.assertEqual(paid(*d), date(*want), d)

    def test_a_morning_before_its_own_15_minutes(self):
        close = at(2026, 12, 23, 16, 0)
        fut, idx = bars(close - timedelta(minutes=60), 60, 27800.0, 1.0095), bars(close - timedelta(minutes=60), 60, 27800.0)
        o = at(2026, 12, 24, 9, 30)
        fut.update(bars(o, 60, 27800.0, 1.0091)); idx.update(bars(o, 60, 27800.0))
        with mock.patch.object(basis, "_yahoo_1m", stub({"NQH27.CME": fut, "^NDX": idx})):
            get = lambda *t: basis.observed_basis("NDX", at(2026, 12, *t))
            self.assertAlmostEqual(get(23, 16, 30)[0], 1.0095, delta=1e-12)              # the close's own hour: as measured
            held = 1.0095 * math.exp(-(0.04 * 4 - 0.007 * 1) / 365)                      # paid for on the 24th and on the 28th
            for t in ((23, 20, 0), (24, 8, 0), (24, 9, 30), (24, 9, 40)):
                got = get(*t)
                self.assertAlmostEqual(got[0], held, delta=1e-12, msg=str(t))
                self.assertIn("to Dec 23, 3:59 PM ET, with 4 days of interest to Dec 24's session)", got[2])
            self.assertAlmostEqual((1.0095 - held) * 27800, 11.8, delta=0.1)             # NQ points the levels were too high
            self.assertAlmostEqual(get(24, 9, 45)[0], 1.0091, delta=1e-12)               # its own 15 minutes: as measured
            self.assertNotIn("interest", get(24, 9, 45)[2])


class YahooDoesNotAnswer(unittest.TestCase):
    def test_the_last_good_bars_stand(self):
        # 21 Dec 2026, 9:22:41 AM CT: one time-out put a whole ES pass on the carry model, 19 points low
        t = at(2026, 12, 21, 10, 20)
        good = lambda b: io.BytesIO(json.dumps({"chart": {"result": [{"timestamp": list(b), "meta": {}, "indicators": {"quote": [{"close": list(b.values())}]}}]}}).encode())
        fut, idx = bars(t - timedelta(minutes=40), 40, 7340.0, 1.0091), bars(t - timedelta(minutes=40), 40, 7340.0)
        up = lambda req, timeout=15: good(fut if "ESH27" in req.full_url else idx)
        def down(req, timeout=15):
            raise OSError("The handshake operation timed out")
        with mock.patch.dict(basis._cache, clear=True), mock.patch.dict(basis._last, clear=True):
            with mock.patch.object(basis.urllib.request, "urlopen", down), self.assertLogs("gexsys.basis"):
                self.assertIsNone(basis.observed_basis("SPX", t))                        # nothing to stand on yet
            with mock.patch.object(basis.urllib.request, "urlopen", up):
                first = basis.observed_basis("SPX", t)
            with mock.patch.object(basis.urllib.request, "urlopen", down), self.assertLogs("gexsys.basis") as log:
                got = basis.observed_basis("SPX", t + timedelta(minutes=3))
                self.assertEqual(got, first)
                self.assertIn("its last good bars stand", log.output[0])
                self.assertIsNone(basis.observed_basis("SPX", at(2026, 12, 23, 10, 20)))  # too old by then: as before

    def test_a_start_without_yahoo_keeps_the_last_calculations_ratio(self):
        from types import SimpleNamespace
        cfg = SimpleNamespace(futures_ref={"mode": "observed"}, source="SPX", market="ES")
        then, now = at(2026, 12, 23, 15, 50), at(2026, 12, 28, 9, 20)
        own = {"factor": 1.0091, "method": "ratio", "futures_ref_mode": "measured ESH27.CME / ^GSPC basis (15-minute median to Dec 23, 3:49 PM ET)"}
        saved = lambda t=then, **k: {"asof": t.isoformat(), "futures_map": dict(own, **k)}
        def ref(prev, t=now):
            return pipeline._futures_ref(cfg, SimpleNamespace(spot=7400.0, spot_time=t, fetched_at=t), None, None, prev)
        with mock.patch.object(basis, "observed_basis", return_value=None):
            price, _, words, *_ = ref(saved())
            # paid for on 24 Dec, then on 29 Dec: 5 days of 4% interest; 5 days of dividends
            self.assertAlmostEqual(price / 7400.0, 1.0091 * basis.settle_carry("SPX", date(2026, 12, 23), date(2026, 12, 28)), places=12)
            self.assertLess(price / 7400.0, 1.0091)
            self.assertEqual(words, "kept from an earlier calculation, no usable minute bars now: " + own["futures_ref_mode"])
            # Yahoo stays down: the kept one is kept on, once, with the first one's time
            later = now + timedelta(minutes=1)
            self.assertEqual(ref(saved(now, factor=price / 7400.0, futures_ref_mode=words), later)[::2], (price, words, later))
            for none in (None, {"asof": then.isoformat()}, saved(factor=None), saved(method="offset"), saved(futures_ref_mode="carry-model fair value for ESH7"),
                         saved(futures_ref_mode="measured ES=F / ^GSPC basis"), saved(futures_ref_mode="measured ESZ26.CME / ^GSPC basis"),     # another contract's
                         saved(now + timedelta(minutes=1)), saved(now - timedelta(days=5, minutes=1))):                                        # later than now; too old
                got = ref(none)
                self.assertTrue(got[2].startswith("carry-model fair value for ESH7"), (none, got))
        with mock.patch.object(basis, "observed_basis", return_value=(1.0089, now, "measured", "ESH27.CME")):
            self.assertAlmostEqual(ref(saved())[0] / 7400.0, 1.0089, places=12)                                   # a measured one always goes first

    def test_bars_that_cannot_be_read_leave_the_kept_ratio_and_are_told_once(self):
        from types import SimpleNamespace
        cfg = SimpleNamespace(futures_ref={"mode": "observed"}, source="SPX", market="ES")
        t = at(2026, 12, 21, 10, 20)
        snap = SimpleNamespace(spot=7400.0, spot_time=t, fetched_at=t)
        prev = {"asof": (t - timedelta(minutes=5)).isoformat(), "futures_map": {
            "factor": 1.0091, "method": "ratio", "futures_ref_mode": "measured ESH27.CME / ^GSPC basis (15-minute median to Dec 21, 10:05 AM ET)"}}
        fut, idx = bars(t - timedelta(minutes=40), 40, 7340.0, 1.0092), bars(t - timedelta(minutes=40), 40, 7340.0)
        alone = min(idx) - 60                                                      # a minute of the index the futures have no bar for
        good = lambda b: io.BytesIO(json.dumps({"chart": {"result": [{"timestamp": list(b), "meta": {}, "indicators": {"quote": [{"close": list(b.values())}]}}]}}).encode())
        for odd in ("x", [1], 10 ** 400):
            for when in (alone, max(idx)):
                with self.subTest(odd=str(odd)[:9], alone=when == alone), mock.patch.dict(basis._cache, clear=True), mock.patch.dict(basis._last, clear=True), \
                        mock.patch.dict(pipeline._odd_bars, clear=True):
                    spoiled = {**idx, when: odd}
                    with mock.patch.object(basis.urllib.request, "urlopen", lambda req, timeout=15: good(fut if "ESH27" in req.full_url else spoiled)), \
                            self.assertLogs(level="WARNING") as said:
                        for prior in (prev, prev, None):
                            price, _, words, *_ = pipeline._futures_ref(cfg, snap, None, None, prior)
                            self.assertTrue(words.startswith("kept from an earlier" if prior else "carry-model fair value for ESH7"), words)
                            if prior:
                                self.assertAlmostEqual(price / 7400.0, 1.0091, places=12)
                    self.assertLessEqual(sum(x.startswith("ERROR:gexsys.pipeline:ES: ") for x in said.output), 1)
                    basis._cache.clear()
                    with mock.patch.object(basis.urllib.request, "urlopen", lambda req, timeout=15: good(fut if "ESH27" in req.full_url else idx)):
                        self.assertTrue(pipeline._futures_ref(cfg, snap, None, None, prev)[2].startswith("measured ESH27.CME"))
                    self.assertEqual(pipeline._odd_bars, {})                       # the next one is told again


if __name__ == "__main__":
    unittest.main()
