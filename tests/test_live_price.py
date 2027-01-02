"""The futures price between two calculations (gexpro/live_price.py): the calculation's own price moved by the ETF."""
import gzip
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from gexpro import live_price as lp
from gexsys import marketcal

DAY = date(2026, 12, 22)
OPEN = marketcal.rth_open_dt(DAY).astimezone(timezone.utc)
T0 = OPEN + timedelta(minutes=30)


def calc(base=28000.0, at=T0, live=True):
    return {"summary": {"asof": at.isoformat(), "forward": {"options_live": live}}, "mapped": {"futures_equiv_of_ref": base}}


def etf(*xs, t=T0):
    """[(seconds from t, price)] as the stream keeps them: when it came, the price, the trade's own time, its second's high and low."""
    return [(t.timestamp() + s, p, t.timestamp() + s, p, p) for s, p in xs]


class Price(unittest.TestCase):
    def test_the_calculations_price_moved_by_the_etf(self):
        got = lp.price(calc(), etf((-20, 690), (-1, 700), (5, 701), (40, 707)), T0 + timedelta(seconds=41))
        self.assertEqual((got["price"], got["base"]), (28280.0, 28000.0))                  # +1%
        self.assertEqual(got["t"], T0.timestamp() + 40)
        self.assertEqual(lp.price(calc(), etf((-1, 700)), T0 + timedelta(seconds=2))["price"], 28000.0)

    def test_never_from_old_or_missing_parts(self):
        now, good = T0 + timedelta(seconds=41), etf((-1, 700), (40, 707))
        why = lambda *a: (lambda g: (g["price"], g["why"]))(lp.price(*a))
        pre = OPEN - timedelta(minutes=1)
        self.assertIn("no scale yet", why(calc(), etf((-1, 700), t=pre), pre)[1])
        self.assertEqual(why(calc(), good, marketcal.rth_close_dt(DAY)), (None, "no ETF trade in the last 2 minutes"))
        for r in (None, {}, calc(live=False), calc(base=None)):
            self.assertEqual(why(r, good, now), (None, "no calculation from live option quotes"))
        self.assertEqual(why(calc(at=now - timedelta(minutes=11)), good, now), (None, "the last calculation is 11 minutes old"))
        self.assertEqual(why(calc(), etf((-1, 700)), now), (None, "no ETF trade in the last seconds"))
        self.assertEqual(why(calc(), [], now), (None, "no ETF trade in the last seconds"))
        self.assertEqual(why(calc(), etf((-30, 700), (40, 707)), now), (None, "no ETF trade at the calculation's time"))
        self.assertEqual(why(calc(), etf((3, 700), (40, 707)), now), (None, "no ETF trade at the calculation's time"))

    def test_an_etf_trade_counts_at_the_middle_of_its_market(self):
        self.assertEqual(lp.mid({"bid": "700.00", "ask": "700.02", "last": "650"}), 700.01)       # a late print elsewhere
        for e in ({"bid": "0", "ask": "700"}, {"bid": "700", "ask": "699"}, {"bid": "690", "ask": "700"}, {"last": "700"}):
            self.assertIsNone(lp.mid(e))


class Scale(unittest.TestCase):
    """The ETF on the scale of the futures' newest free minutes, about 11 minutes old."""
    def test_the_median_of_the_ten_newest_pairs(self):
        t = T0.timestamp()
        recent = [(t - 60 * k - 1, 700.0, t - 60 * k - 1) for k in range(60, -1, -1)]
        points = [(t - 60 * k, 28000.0 + (7000 if k in (12, 14, 16) else 7 * (k % 2))) for k in range(50, 10, -1)]   # three bad prints
        got = lp.scale(points, recent, t)
        self.assertEqual((got["n"], got["to"]), (10, t - 660))
        self.assertAlmostEqual(got["k"], 28007 / 700)                                       # of k = 11 .. 20: 5 odd at +7, 2 even, 3 bad
        self.assertIsNone(lp.scale(points, recent, t + 1800))                               # the newest pair is over 40 minutes old
        self.assertIsNone(lp.scale(points[-2:], recent, t))
        self.assertIsNone(lp.scale(points, [(t - 7000, 700.0, t - 7000)], t))               # no ETF trade near them
        # this PC's clock 3 s ahead: a futures minute is paired by the trades' own time, not by when they came
        fast = [(t - s + 3, 700.0 + (s % 60 == 2), t - s) for s in range(3000, -1, -1)]
        self.assertAlmostEqual(lp.scale([(t - 60 * k, 28040.0) for k in range(30, 10, -1)], fast, t)["k"], 28040 / 700)

    def test_the_price_is_the_etf_on_that_scale_else_the_calculations(self):
        now, r = T0 + timedelta(seconds=41), etf((-1, 700), (40, 707))
        sc = {"k": 40.1, "n": 10, "to": now.timestamp() - 660}
        got = lp.price(calc(), r, now, sc)
        self.assertEqual((got["price"], got["way"], got["calc"], got["base"]), (28350.7, "bars", 28280.0, 28000.0))
        self.assertEqual(lp.price(None, r, now, sc)["price"], 28350.7)                      # no calculation is needed
        for s in (None, dict(sc, to=now.timestamp() - 2401)):
            self.assertEqual([lp.price(calc(), r, now, s)[k] for k in ("price", "way")], [28280.0, "calculation"])
        self.assertIsNone(lp.price(calc(), etf((-1, 700)), now, sc)["price"])               # an old ETF trade is no price
        self.assertIsNone(lp.price(calc(), r, OPEN - timedelta(minutes=1), sc)["price"])

    def test_before_the_bell_the_etf_on_that_scale_only(self):
        now = OPEN - timedelta(hours=3)                                                     # 6:30 AM ET
        r, sc = etf((-30, 700), (-20, 702), t=now), {"k": 40.0, "n": 10, "to": now.timestamp() - 660}
        self.assertEqual([lp.price(calc(at=now), r, now, sc)[k] for k in ("price", "way", "calc")], [28080.0, "bars", None])
        self.assertIsNone(lp.price(calc(at=now), r, now)["price"])                           # never the calculation's: its options are shut
        self.assertEqual(lp.price(None, etf((-121, 700), t=now), now, sc), {"price": None, "why": "no ETF trade in the last 2 minutes"})
        self.assertIsNotNone(lp.price(None, etf((-121, 700), t=now), now + timedelta(seconds=-2), sc)["price"])
        self.assertEqual([lp.before_bell(OPEN + timedelta(seconds=s)) for s in (-1, 0)], [True, False])

    def test_at_any_hour_the_futures_trade(self):
        # the owner, 27 Dec 2026, 10:47 PM ET: the candles had stopped at 10:38 while QQQ traded all evening
        at = lambda t: lp.price(None, etf((-5, 700), t=t), t, {"k": 40.0, "n": 10, "to": t.timestamp() - 660})
        close = marketcal.rth_close_dt(DAY)
        for h in (0.5, 2.5, 7, 11):                                                          # 4:30, 6:30 and 11 PM, 3 AM ET
            self.assertEqual((at(close + timedelta(hours=h))["price"], at(close + timedelta(hours=h))["way"]), (28000.0, "bars"), h)
        for t in (close + timedelta(hours=1.5), OPEN - timedelta(days=3), datetime(2026, 12, 25, 15, 0, tzinfo=timezone.utc)):   # the halt, a Saturday, Christmas
            self.assertEqual(at(t), {"price": None, "why": "the futures are closed"}, t)

    def test_candles_are_the_etfs_minutes_on_that_scale(self):
        got = lp.candles(etf((0, 700), (20, 702), (59, 701), (60, 699), (61, 700)), 40.0)
        t = int(T0.timestamp())
        self.assertEqual(got, [[t, 28000.0, 28080.0, 28000.0, 28040.0], [t + 60, 27960.0, 28000.0, 27960.0, 28000.0]])
        for since in (t, t + 19, t + 59):                         # only those after the page's last, which may start in mid-minute; each whole
            self.assertEqual(lp.candles(etf((0, 700), (20, 702), (59, 701), (60, 699), (61, 700)), 40.0, since), got[1:], since)

    def test_a_candles_wicks_are_the_highs_and_lows_within_the_seconds(self):
        t, w = T0.timestamp(), etf((0, 700), (20, 702), (59, 701), (61, 700))
        w[1], w[3] = (*w[1][:3], 703, 698), (*w[3][:3], 700.5, 699)
        self.assertEqual(lp.candles(w, 40.0), [[int(t), 28000.0, 28120.0, 27920.0, 28040.0], [int(t) + 60, 28000.0, 28020.0, 27960.0, 28000.0]])

    def test_a_candle_holds_its_open_and_close(self):
        # the newest price can come from a market too wide to draw a wick (TradeStream.note): no wick, but the candle reaches it
        t, w = T0.timestamp(), etf((0, 700), (20, 701), (21, 704))
        w[2] = (*w[2][:3], 701, 701)
        self.assertEqual(lp.candles(w, 40.0), [[int(t), 28000.0, 28160.0, 28000.0, 28160.0]])
        self.assertEqual(lp.candles(w + etf((22, 700.5)), 40.0), [[int(t), 28000.0, 28040.0, 28000.0, 28020.0]])

    def test_a_minute_or_two_without_a_trade_stands_at_the_last_price(self):
        # the price itself stands then (ETF_OFF_S); on 28 Dec 2026 SPY had none in 1:15 to 1:16 AM ET and the chart a hole. Longer: a hole
        t = int(T0.timestamp())
        got = lp.candles(etf((0, 700), (185, 702), (400, 703)), 40.0)
        self.assertEqual([[c[0] - t, *c[1:]] for c in got], [[0] + [28000.0] * 4, [60] + [28000.0] * 4, [120] + [28000.0] * 4, [180] + [28080.0] * 4, [240] + [28080.0] * 4, [300] + [28080.0] * 4, [360] + [28120.0] * 4])
        self.assertEqual([c[0] - t for c in lp.candles(etf((0, 700), (240, 702)), 40.0)], [0, 240])
        self.assertEqual([c[0] - t for c in lp.candles(etf((0, 700), (185, 702)), 40.0, t + 61)], [120, 180])

    def test_no_candle_while_the_futures_are_shut(self):
        # QQQ trades on through their daily break, 5 to 6 PM ET
        shut = datetime(2026, 12, 21, 16, 59, 30, tzinfo=marketcal.NY)
        got = lp.candles(etf((0, 700), (40, 701), (1800, 702), (3620, 703), (3640, 704), t=shut), 40.0)
        self.assertEqual([(datetime.fromtimestamp(c[0], marketcal.NY).strftime("%H:%M"), c[4]) for c in got], [("16:59", 28000.0), ("18:00", 28160.0)])


def et(day, h, mi, s=0):
    return datetime(2026, 12, day, h, mi, s, tzinfo=marketcal.NY).astimezone(timezone.utc)


class Feed(unittest.TestCase):
    """The futures' own feed, LSE's stream, and the days its contract is not the levels' (made-up prices)."""
    def bars(self, a, n, p, whole=True):
        """n one-minute bars from a on, all at p."""
        return [[a + 60 * i, p, p + 1, p - 1, p, whole] for i in range(n)]

    def test_the_last_trade_is_the_price_while_it_is_fresh(self):
        f, got = {"k": 1.0, "n": 0, "to": None}, lambda age, now, f_: lp.fed({"last": (now.timestamp() - age, 28000.25)}, f_, now)
        for now, ok, old in ((T0, 9, 11), (et(22, 2, 0), 119, 121)):
            self.assertEqual([got(ok, now, f)[k] for k in ("price", "way", "k")], [28000.25, "feed", 1.0])
            self.assertIn("London", got(ok, now, f)["credit"])
            self.assertIsNone(got(old, now, f))
        self.assertIsNone(got(1, T0, None))                                                  # its contract is not known
        self.assertIsNone(got(1, et(22, 17, 30), f))                                         # the daily break
        self.assertIsNone(got(90, et(22, 18, 1), f))                                         # a trade from before this evening's open
        self.assertIsNone(lp.fed({"last": None}, f, T0))
        self.assertIsNone(lp.fed(None, f, T0))

    def test_a_clock_that_runs_ahead_does_not_make_a_fresh_trade_old(self):
        """29 Dec 2026: this PC's clock was 2.9 s ahead and gained 2.3 a day; a week later no price of the session would have counted."""
        self.assertEqual([round(lp.ahead(x), 6) for x in ([], [None], [-0.4], [0.7], [-8.2], [-8.2, -7.9], [-8.2, None])], [0, 0, 0, 0, 7.2, 6.9, 7.2])
        f, got = {"k": 1.0, "n": 0, "to": None}, lambda age, lead: lp.fed({"last": (T0.timestamp() - age, 28000.25)}, f, T0, lead)
        self.assertIsNone(got(11, 0.0))                                                      # until now: taken for old
        self.assertEqual(got(11, 7.2)["price"], 28000.25)
        self.assertIsNone(got(18, 7.2))                                                      # an old one stays old
        tradier = SimpleNamespace(primary=SimpleNamespace(clock_offset_s=-8.2))              # as gexsys/service.py holds it: Tradier first, the estimate behind it
        c = lp.LivePrice(Path("."), lambda: {"NQ-TRADIER": SimpleNamespace(cfg=SimpleNamespace(market="NQ"), result=None, provider=tradier)}, lambda s: [])
        self.assertAlmostEqual(c._ahead(), 7.2)

    def test_a_slow_answer_is_not_taken_for_a_fast_clock(self):
        """The Date is compared once an answer has come whole: one of 25 s on a right clock made a dead feed count as live for 34 s (29 Dec 2026)."""
        t, one = [T0.timestamp()], SimpleNamespace(clock_offset_s=-0.4)
        c = lp.LivePrice(Path("."), lambda: {"NQ-TRADIER": SimpleNamespace(cfg=SimpleNamespace(market="NQ"), result=None, provider=SimpleNamespace(primary=one))}, lambda s: [], clock=lambda: t[0])
        def say(after, offset):
            t[0] += after
            one.clock_offset_s = offset
            return round(c._ahead(), 6)
        self.assertEqual([say(0, -0.4), say(60, -25.4), say(60, -5.4), say(60, -0.6)], [0, 0, 0, 0])
        self.assertEqual([say(3700, -8.2), say(60, -30.0), say(60, -8.0)], [7.2, 7.2, 7.0])      # a clock that does run ahead: an hour later the old answers are gone
        self.assertEqual(say(3700, -45.0), 20.0)                                             # alone and slow: never more than this
        self.assertEqual(say(-30, -0.4), 0)                                                  # the clock was set right

    def test_every_answer_with_a_price_takes_the_clocks_lead_off(self):
        tradier = SimpleNamespace(primary=SimpleNamespace(clock_offset_s=-8.2))
        t = T0.timestamp()
        feed = SimpleNamespace(futures=lambda m, n=0: {"last": (t - 11, 28000.25), "bars": [[int(t - 11) // 60 * 60, 28000.0, 28001.0, 27999.0, 28000.25, True]]})
        make = lambda p: lp.LivePrice(Path("."), lambda: {"NQ-TRADIER": SimpleNamespace(cfg=SimpleNamespace(market="NQ"), result=None, provider=p)}, lambda s: [], clock=lambda: t, lse=feed)
        c, right = make(tradier), make(None)                                                 # the second one's clock is right: that trade is 11 s old
        self.assertEqual((c.payload()["markets"]["NQ"]["price"], right.payload()["markets"]["NQ"]["price"]), (28000.25, None))
        self.assertEqual((c.ticks(T0)[1]["NQ"]["price"], right.ticks(T0)[1]["NQ"]), (28000.25, None))

    def test_its_contract_is_measured_each_minute(self):
        a = int(et(22, 9, 30).timestamp())
        mine, theirs = self.bars(a, 40, 28000.0), lambda k, n=40, a=a: [(a + 60 * (i + 1), 28000.0 * k) for i in range(n)]
        self.assertEqual(lp.fit(theirs(1.00005), mine, T0), {"k": 1.0, "n": 40, "to": a + 2400})      # the same one, a tick or two apart
        got = lp.fit(theirs(1.0101)[:-3] + [(a + 60 * i, 28000 * 1.5) for i in (38, 39, 40)], mine, T0)       # three bad prints
        self.assertAlmostEqual(got["k"], 1.0101)
        self.assertEqual(lp.fit(theirs(1.0101, 2), mine, T0), {"k": 1.0, "n": 2, "to": None})         # too few to say otherwise, and no roll near

    def test_across_both_contract_changes_of_december(self):
        # the levels change on Wednesday the 9th at 6 PM ET, LSE on Monday the 14th at 6 PM: made up, 1% apart
        old, new = 26000.0, 26260.0
        lse = lambda t: new if t >= et(14, 18, 0).timestamp() else old
        level = lambda t: new if t >= et(9, 18, 0).timestamp() else old
        for now, k in ((et(9, 16, 30), 1.0), (et(9, 18, 5), None), (et(9, 18, 40), 1.01), (et(10, 11, 0), 1.01), (et(10, 18, 5), None), (et(11, 3, 0), 1.01),
                       (et(14, 16, 30), 1.01), (et(14, 18, 5), None), (et(14, 18, 40), 1.0), (et(15, 18, 5), 1.0), (et(17, 18, 5), 1.0), (et(21, 18, 5), 1.0)):
            t = now.timestamp()
            open_ = [m for m in range(int(t // 60) * 60 - 7200, int(t), 60) if marketcal.session_state(datetime.fromtimestamp(m, timezone.utc)) in ("RTH", "ETH")]
            bars = [[m, *[lse(m)] * 4, True] for m in open_]
            free = [(m + 60, level(t)) for m in open_ if m + 60 <= t - 600]                   # 10 minutes late, always in the levels' contract
            got = lp.fit(free, bars, now)
            self.assertEqual(got and round(got["k"], 9), k, now.astimezone(marketcal.NY))
            shown = lp.fed({"last": (t - 1, lse(t))}, got, now)
            self.assertEqual(shown and shown["price"], level(t) if k else None, now)          # the levels' contract, or nothing

    def test_candles_are_its_own_minutes_and_the_estimate_only_where_it_heard_none(self):
        est = [[t, 100.0, 110.0, 90.0, 105.0] for t in (60, 120, 180, 240)]
        mine = [[60, 101.0, 102.0, 100.0, 101.5, True], [120, 100.0, 111.0, 95.0, 100.5, False], [240, 106.0, 107.0, 80.0, 106.5, False], [300, 107.0, 108.0, 106.0, 107.5, True]]
        self.assertEqual(lp.joined(est, mine, 1.0, 0), [[60, 101.0, 102.0, 100.0, 101.5, True], [120, 100.0, 111.0, 90.0, 105.0, False], [180, 100.0, 110.0, 90.0, 105.0, False],
                                                        [240, 100.0, 110.0, 80.0, 105.0, False], [300, 107.0, 108.0, 106.0, 107.5, True]])
        self.assertEqual(lp.joined(est[-1:], mine[2:3], 1.0, 0)[-1][4], 106.5)                # the running minute ends at the price on top
        self.assertEqual(lp.joined([], mine, 1.01, 120), [[240, 107.06, 108.07, 80.8, 107.56, False], [300, 108.07, 109.08, 107.06, 108.58, False]])      # converted: an estimate


class Component(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base, self.now, self.trades = Path(t.name), T0 + timedelta(seconds=41), etf((-1, 700), (40, 707))
        w = lambda m, r: SimpleNamespace(cfg=SimpleNamespace(market=m), result=r)
        self.c = lp.LivePrice(self.base, lambda: {"NQ-TRADIER": w("NQ", calc()), "NQ-OCCLSE": w("NQ", calc(1.0)), "ES-TRADIER": w("ES", None)},
                              lambda s: self.trades if s == "QQQ" else [], clock=lambda: self.now.timestamp(),
                              futures=lambda ix, now: [])

    def test_the_route_answers_for_both_markets(self):
        got = self.c.routes()["/api/live-price"]({})[1]["markets"]
        self.assertEqual((got["NQ"]["price"], got["NQ"]["etf"]), (28280.0, "QQQ"))
        self.assertEqual((got["ES"]["price"], got["ES"]["why"]), (None, "no calculation from live option quotes"))
        self.assertEqual(set(got), {"NQ", "ES"})

    def stream(self, **last):
        """LSE's stream with one full and one running minute, the last trade 2 s old."""
        t, m = self.now.timestamp(), int(self.now.timestamp() // 60) * 60
        full = lambda p: [[m - 60, p, p + 2, p - 2, p + 1, True], [m, p + 1, p + 3, p + 1, p + 2, True]]
        return SimpleNamespace(start=lambda: None, futures=lambda k: {"bars": full(last[k]) if k in last else [], "last": (t - 2, last[k] + 2) if k in last else None,
                                                                      "trades": 90 if k in last else None, "since": self.now - timedelta(minutes=5), "why": None})

    def test_the_feed_comes_first_the_estimate_stands_in(self):
        n, get = [], lambda: self.c.routes()["/api/live-price"]({"since": ["0"]})[1]["markets"]
        self.c.asked, self.c.lse = lambda: n.append(1), self.stream(NQ=28100.0, ES=7000.0)
        got = get()
        self.assertEqual([got["NQ"][k] for k in ("price", "way", "k", "est", "calc")], [28102.0, "feed", 1.0, 28280.0, 28280.0])
        self.assertEqual([c[1:] for c in got["NQ"]["candles"]], [[28100.0, 28102.0, 28098.0, 28101.0, True], [28101.0, 28103.0, 28101.0, 28102.0, True]])
        self.assertEqual((got["ES"]["price"], got["ES"]["way"], n), (7002.0, "feed", []))        # no ETF trade needed, none looked up
        row = self.c.row(self.now)
        self.assertEqual((row["name"], row["error"], row["note"]), ("Live futures price", None, None))
        self.assertIn("NQ's and ES's price at each trade, connected since 9:55 AM ET; NQ: 90 in the last minute; ES: 90 in the last minute", row["detail"])
        self.assertNotIn("an estimate", row["detail"])
        self.c.lse = self.stream(ES=7000.0)                                                        # NQ's stopped
        got = get()
        self.assertEqual((got["NQ"]["price"], got["NQ"]["way"], "candles" in got["NQ"], got["ES"]["way"]), (28280.0, "calculation", False, "feed"))
        self.assertEqual((n, self.c.row(self.now)["note"]), ([1], "NQ estimated from QQQ for now"))

    def test_its_candles_stay_when_it_falls_silent_and_at_the_close(self):
        # until 30 Dec 2026 every live candle vanished 1 s after the close, and after 10 s without a trade in the session
        get = lambda: self.c.routes()["/api/live-price"]({"since": ["0"]})[1]["markets"]["NQ"]
        t = lambda *a: et(*a).timestamp()
        bars = [[t(28, 15, 58) + 60 * i, 100.0, 102.0, 99.0, 101.0, True, 40] for i in range(62)]              # to 4:59 PM ET
        self.c.lse = SimpleNamespace(futures=lambda k: {"bars": bars, "last": (t(28, 16, 59, 59), 101.0), "trades": 9, "since": None, "why": None})
        got = {}
        for name, at in (("before", et(28, 16, 59, 59)), ("after", et(28, 17, 0, 40)), ("later", et(28, 17, 30))):
            self.now = at
            got[name] = get()
        self.assertEqual([len(x["candles"]) for x in got.values()], [62] * 3)
        self.assertEqual(got["after"]["candles"], got["before"]["candles"])
        self.assertEqual((got["before"]["price"], got["before"]["candles"][0][5:]), (101.0, [True, 40]))
        self.assertIsNone(got["later"]["price"])                                                               # the price itself is over
        self.now = et(28, 18, 0, 5)
        self.assertFalse(get().get("candles"))                                                                 # a new futures day: none of the old one's

    def test_the_lead_is_the_feeds_within_the_second_tradier_leaves_open(self):
        say = lambda late, offsets: (setattr(self.c, "lse", SimpleNamespace(late=lambda: late)), setattr(self.c, "offsets", {o: self.c.clock() for o in offsets}), self.c._lead())[2]
        self.assertEqual(say(5.88, [-6.4, -6.1]), 5.88)
        self.assertEqual(say(9.0, [-6.4, -6.1]), 6.1)                                                          # the feed itself 3 s late: no clock that is fast
        self.assertEqual((say(5.88, []), say(None, [-6.4]), say(-0.4, [0.2])), (5.88, None, 0.0))

    def test_who_may_not_take_an_estimate_gets_the_feeds_own_minutes(self):
        """gexpro/level_watch.py: whether price came to a line is never decided by an estimate, nor by another contract's price."""
        asked = []
        self.assertEqual(self.c.minutes("NQ", 0), [])                                                 # no feed on this PC
        self.c.lse = SimpleNamespace(minutes=lambda m, since: asked.append((m, since)) or [[60, 1, 2, 0, 1, True]])
        self.assertEqual((self.c.minutes("NQ", 60.0), asked), ([[60, 1, 2, 0, 1, True]], [("NQ", 60.0)]))      # outside a roll week the feed is in the levels' contract
        self.c.fits["NQ"] = {"k": 1.0066, "n": 30, "to": 1.0, "day": lp.opened(self.now)}
        self.assertEqual((self.c.minutes("NQ", 60.0), len(asked)), ([], 1))                           # still in the old one
        self.c.fits["NQ"]["k"] = 1.0
        self.assertEqual(len(self.c.minutes("NQ", 60.0)), 1)
        self.now = et(9, 18, 1)                                                                       # the first evening after the roll, nothing to compare with yet
        self.c.fits.clear()
        self.assertEqual(self.c.minutes("NQ", 60.0), [])

    def test_a_minute_that_arrives_judges_the_feed_too(self):
        m = int(self.now.timestamp() // 60) * 60
        self.c.lse = SimpleNamespace(futures=lambda k: {"bars": [[m - 60 * i, 1, 1, 1, 28000.0 + i, i != 13] for i in range(30, 9, -1)], "last": None, "trades": None, "since": None, "why": "x"})
        self.c.futures = lambda ix, now: [(m - 60 * i + 60, 28000.5 + i) for i in range(30, 10, -1)]
        self.c.read_futures()
        self.assertEqual(self.c.fits["NQ"]["k"], 1.0)
        self.assertEqual(self.c.judged[(DAY, "NQ", "rth", "feed")], [-0.5] * 19)                 # not the minute it heard only in part
        self.c.read_futures()
        self.assertEqual(len(self.c.judged[(DAY, "NQ", "rth", "feed")]), 19)                     # each once

    def test_nothing_of_the_old_contract_counts_after_the_roll(self):
        self.now = et(9, 16, 50)
        self.trades = [(self.now.timestamp() + s, 650.0, self.now.timestamp() + s, 650.0, 650.0) for s in range(-2400, 1)]
        self.c.futures = lambda ix, now: [(self.now.timestamp() - 60 * i, 26000.0) for i in range(30, 10, -1)]
        self.c.read_futures()
        self.assertEqual((self.c.contract["NQ"], round(self.c.scales["NQ"]["k"], 6)), ("NQZ6", 40.0))
        self.now, self.c.futures = et(9, 18, 1), lambda ix, now: []
        self.trades = [(self.now.timestamp(), 650.0, self.now.timestamp(), 650.0, 650.0)]
        self.c.read_futures()
        self.assertEqual((self.c.contract["NQ"], self.c.points["NQ"], self.c.scales.get("NQ"), self.c.said["NQ"]), ("NQH7", {}, None, []))

    def test_a_page_that_asks_has_the_bid_and_ask_read_the_record_does_not(self):
        n = []
        self.c.asked = lambda: n.append(1)
        self.c.payload()
        self.c.row(self.now)
        self.assertEqual(n, [])
        self.assertEqual(self.c.routes()["/api/live-price"]({"since": ["0"]})[0], 200)
        self.assertEqual(n, [1])

    def test_stopped_bars_make_a_scale_from_a_few_last_trades(self):
        # 24 Dec 2026: Yahoo's futures bars ended at 11:58 PM ET, only its last trade went on, one in each answer
        t = T0.timestamp()
        self.trades = etf(*((s, 700.0) for s in range(-1500, 200, 5)))
        self.c.futures = lambda ix, now: [(now.timestamp() - 603, 28000.0 + (now - T0).total_seconds() / 60)]
        for k in range(3):
            self.now = T0 + timedelta(seconds=60 * k)
            self.assertIsNone(self.c.scales.get("NQ"))
            self.c.read_futures()
        self.assertEqual(self.c.scales["NQ"], {"k": 28001 / 700, "n": 3, "to": t + 120 - 603})
        self.assertIsNone(self.c.scales.get("ES"))
        got = self.c.payload()["markets"]["NQ"]
        self.assertEqual(got["calc_at"], self.c.workers()["NQ-TRADIER"].result["summary"]["asof"])       # the page reads newer levels at once
        self.assertEqual((got["way"], got["price"]), ("bars", 28001.0))
        self.assertEqual(got["candles"][-1][0], int(t) + 180)
        self.c.futures = lambda ix, now: (_ for _ in ()).throw(OSError("no answer"))
        self.c.read_futures()
        self.assertEqual(self.c.scales["NQ"]["n"], 3)                                       # the one it had stands
        self.assertEqual(self.c.record(self.now), 1)
        self.assertEqual({k: self.c.rows(DAY, "NQ")[0][k] for k in ("way", "price", "k_to")}, {"way": "bars", "price": 28001.0, "k_to": t - 483})

    def test_each_futures_price_that_arrives_judges_what_was_said_at_its_time(self):
        day0 = OPEN - timedelta(hours=2)
        o = day0.timestamp()
        self.trades = etf(*((s, 700.0) for s in range(0, 7200, 20)), t=day0)
        real = lambda a: 28000.0 + (3 if a > o + 1800 else 0)                               # from then on the estimate is 3 points low ...
        self.c.futures = lambda ix, now: [(o + 60 * k, real(o + 60 * k)) for k in range(200) if o + 60 * k <= now.timestamp() - 630]
        for k in range(14, 80):
            self.now = day0 + timedelta(seconds=60 * k)
            self.c.read_futures()
        got = self.c.judged[(DAY, "NQ", "pre", "bars")]
        self.assertEqual(len(got), 79 - 11 - 14 + 1)                                        # minutes 14 (its first scale) to 68 (the newest come)
        self.assertEqual([round(x, 6) for x in (got[0], got[16], got[17])], [0.0, 0.0, -3.0])
        self.assertAlmostEqual(got[-1], 0.0)                                                # ... until those prices are in its scale
        self.assertNotIn((DAY, "ES", "pre"), self.c.judged)
        self.assertIn("today before the bell, against the NQ prices that came 10 minutes later: within 0.0 points half the time and 3.0 in 95% (n = 55)",
                      self.c.row(self.now)["detail"])
        self.c.row(self.now + timedelta(days=1))
        self.assertEqual(self.c.judged, {})

    def test_a_minute_is_recorded_and_set_against_the_bar_that_ended_then(self):
        self.now = T0
        self.trades = etf((-1, 700))
        self.assertEqual(self.c.record(T0), 1)
        rows = self.c.rows(DAY, "NQ")
        self.assertEqual([(r["at"], r["price"]) for r in rows], [(int(T0.timestamp()), 28000.0)])
        bars = [[28, 0, 0, 27000.0], [29, 28010.0, 27990.0, 27997.5], [30, 0, 0, 29000.0]]        # 29: 9:59 to 10:00
        self.assertEqual(lp.misses(rows, bars, DAY), [2.5])
        self.assertEqual(lp.spread([1, -2, 3]), {"n": 3, "median": 2, "p95": 3})
        self.assertIsNone(lp.spread([]))

    def fill(self, d, miss):
        o = marketcal.rth_open_dt(d).timestamp()
        (self.base / lp.FOLDER).mkdir(exist_ok=True)
        (self.base / lp.FOLDER / f"{d}.jsonl").write_text("".join(json.dumps({"at": o + 60 * (i + 1), "market": m, "price": 100 + miss}) + "\n"
                                                                  for i in range(40) for m in ("NQ", "ES")) + '{"at": 1', encoding="utf-8")
        for m in ("NQ", "ES"):
            p = self.base / "trackrecord-tradier" / "minutes" / f"{d}_{m}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps({"bars": [[i, 101, 99, 100] for i in range(390)]}))

    def test_the_health_row_states_the_newest_sessions_own_miss(self):
        self.assertIn("no session measured yet", self.c.row(self.now)["detail"])
        self.assertIn("ES: no calculation", self.c.row(self.now)["error"])                      # half an hour into the session
        self.fill(date(2026, 12, 21), 2)
        d = self.c.row(self.now)["detail"]
        self.assertIn("Dec 21, against the futures' own minute bars: NQ within 2.0 points half the time", d)
        self.assertIn("(n = 40 minutes), ES within", d)
        self.assertIn("an estimate", d)
        self.fill(date(2026, 12, 15), 50)                                                       # a roll week: another contract's bars
        self.assertTrue(marketcal.roll_week(date(2026, 12, 15)))
        self.now = marketcal.rth_close_dt(DAY) + timedelta(hours=1)
        self.assertIsNone(self.c.row(self.now)["error"])
        self.assertIn("Dec 21", self.c.row(self.now)["detail"])

    def test_the_independent_recount_agrees_and_notices_a_wrong_price(self):
        # the whole way: the stream's own files, saved snapshots and minute bars, read again by tools/verify_live_price.py
        from gexpro.trade_stream import TradeStream
        from tools import verify_live_price as v
        s = TradeStream(self.base, key=lambda: "k", clock=lambda: self.now.timestamp())
        res, folder = {}, self.base / "snapshots" / "NQ-TRADIER" / f"{DAY:%Y%m%d}"
        folder.mkdir(parents=True)
        c = lp.LivePrice(self.base, lambda: {"NQ-TRADIER": SimpleNamespace(cfg=SimpleNamespace(market="NQ"), result=res.get("r"))},
                         s.recent_mids, clock=lambda: self.now.timestamp(), futures=lambda ix, now: [])
        px = lambda i: 700 + 0.003 * (i % 17)
        for i in range(0, 40 * 60, 5):                                                     # a trade every 5 s for 40 minutes
            self.now = OPEN + timedelta(seconds=i + 0.4)
            t = int(self.now.timestamp() * 1000)
            s.handle(json.dumps({"type": "timesale", "symbol": "QQQ", "date": str(t), "last": "1", "size": "1", "bid": f"{px(i) - .01:.3f}", "ask": f"{px(i) + .01:.3f}"}), DAY, self.now)
            if i % 85 == 0:
                asof = self.now + timedelta(seconds=0.2)
                snap = {"asof": asof.isoformat(), "ref_price": 27700 + i / 50, "futures_map": {"factor": 1.009, "offset": 0.0}}
                (folder / f"{i:05d}.json").write_text(json.dumps(snap), encoding="utf-8")
                res["r"] = calc(snap["ref_price"] * 1.009, asof)
            if i % 60 == 0:
                self.now += timedelta(seconds=0.5)
                c.record(OPEN + timedelta(seconds=i))
        s.flush(DAY, self.now)
        rows = c.rows(DAY, "NQ")
        self.assertGreater(len(rows), 35)
        p = self.base / "trackrecord-tradier" / "minutes" / f"{DAY}_NQ.json"
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps({"bars": [[k, 0, 0, rows[0]["price"] + k / 10] for k in range(40)]}), encoding="utf-8")
        got = v.check(self.base, str(DAY))
        self.assertEqual([(w, ok) for w, ok, _ in got], [("NQ ETF prices the estimate stands on", True), ("NQ price from the calculation", True), ("NQ miss against its own bars", True)], got)
        f = self.base / lp.FOLDER / f"{DAY}.jsonl"
        f.write_text("".join(json.dumps(dict(r, calc=r["calc"] + 3)) + "\n" for r in rows), encoding="utf-8")
        self.assertEqual([ok for w, ok, _ in v.check(self.base, str(DAY)) if "calculation" in w], [False])
        # the same minutes from the futures' free bars, which come 11 minutes late
        fut = [(OPEN.timestamp() + 60 * (k + 1), 40.0 * px(60 * (k + 1)) + (k % 3)) for k in range(40)]
        p.write_text(json.dumps({"bars": [[k, 0, 0, x] for k, (_, x) in enumerate(fut)]}), encoding="utf-8")
        f.unlink()
        c.futures = lambda ix, now: [x for x in fut if x[0] <= now.timestamp() - 660]
        mids = s.recent_mids("QQQ")
        c.recent = lambda sym: [x for x in mids if x[0] <= self.now.timestamp()]
        for i in range(0, 40):
            self.now = OPEN + timedelta(minutes=i, seconds=0.9)
            c.read_futures()
            c.record(OPEN + timedelta(minutes=i))
        got = {w: ok for w, ok, _ in v.check(self.base, str(DAY))}
        self.assertIs(got.get("NQ price from the futures' minutes"), True, v.check(self.base, str(DAY)))
        f.write_text("".join(json.dumps(dict(r, price=r["price"] + 3)) + "\n" for r in c.rows(DAY, "NQ")), encoding="utf-8")
        got = {w: ok for w, ok, _ in v.check(self.base, str(DAY))}
        self.assertIs(got["NQ price from the futures' minutes"], False)

    def test_the_recount_goes_on_with_the_etfs_price_the_row_names_when_the_market_had_it(self):
        # 30 and 31 Dec 2026: on fast days a second's saved last trade was not always the one the app had used (made-up prices here)
        from tools import verify_live_price as v
        o, under = OPEN.timestamp(), self.base / "tradier_raw_stream" / "NDX" / f"{DAY:%Y%m%d}"
        under.mkdir(parents=True)
        used, last = (lambda s: 700 + .01 * (s % 7)), (lambda s: 700.04 + .01 * (s % 7))      # the trade the app had, and the second's last one 0.5 s later
        lines = [{"received": int((o + s + .9) * 1000), "high": last(s), "low": used(s), "event": {"symbol": "QQQ", "date": str(int((o + s + .5) * 1000)), "bid": last(s) - .01, "ask": last(s) + .01}} for s in range(0, 2460)]
        (under / "a.gz").write_bytes(gzip.compress(b"\n".join(json.dumps(x).encode() for x in [{"path": "/markets/events/shares"}, *lines])))
        snaps = self.base / "snapshots" / "NQ-TRADIER" / f"{DAY:%Y%m%d}"
        snaps.mkdir(parents=True)
        rows = []
        for i in range(1, 41):
            at0, at = o + 60 * i - 30.5, o + 60 * i
            (snaps / f"{i}.json").write_text(json.dumps({"asof": datetime.fromtimestamp(at0, timezone.utc).isoformat(), "ref_price": 28000.0, "futures_map": {"factor": 1.0, "offset": 0.0}}), encoding="utf-8")
            e0, e1 = last(60 * i - 32), used(60 * i - 1)                                        # as the app reads them: the newest whole second, and the running one
            rows.append({"at": int(at), "market": "NQ", "way": "calculation", "t": at - .6, "base": 28000.0, "base_t": at0, "price": round(28000 * e1 / e0, 2), "calc": round(28000 * e1 / e0, 2), "etf_px": e1, "etf_px0": e0})
        (self.base / lp.FOLDER).mkdir()
        say = lambda rs: (self.base / lp.FOLDER / f"{DAY}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rs), encoding="utf-8") and {w: ok for w, ok, _ in v.check(self.base, str(DAY))}
        own, calc_ = "NQ ETF prices the estimate stands on", "NQ price from the calculation"
        self.assertEqual(say(rows), {own: True, calc_: True})
        self.assertEqual(say([{k: x for k, x in r.items() if k not in ("etf_px", "etf_px0")} for r in rows]), {calc_: False})      # unnamed: the old way cannot tell, and says so
        self.assertEqual(say([dict(r, etf_px=r["etf_px"] + .2, price=round(28000 * (r["etf_px"] + .2) / r["etf_px0"], 2), calc=round(28000 * (r["etf_px"] + .2) / r["etf_px0"], 2)) for r in rows]), {own: False, calc_: False})      # a price nobody saw
        self.assertEqual(say([dict(r, calc=r["calc"] + 1, price=r["price"] + 1) for r in rows]), {own: True, calc_: False})        # the right prices, a wrong sum

    def test_the_recount_reads_the_feed(self):
        from tools import verify_live_price as v
        o = int(OPEN.timestamp() * 1000)
        mine = [[o + 700 * i, 28000 + (i % 9) * .25, 1, 0, 0] for i in range(4000)]
        d = self.base / "lse" / "futures" / str(DAY)
        d.mkdir(parents=True)
        (d / "093100.json.gz").write_bytes(gzip.compress(json.dumps({"NQ": mine, "ES": []}).encode()))
        rows = []
        for i in range(1, 41):
            ms, p, *_ = [x for x in mine if x[0] <= o + 60000 * i - 400][-1]
            rows.append({"at": o // 1000 + 60 * i, "market": "NQ", "price": float(p), "t": ms / 1000, "way": "feed", "k": 1.0, "k_to": None})
        (self.base / lp.FOLDER).mkdir()
        say = lambda rs: (self.base / lp.FOLDER / f"{DAY}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rs), encoding="utf-8") and v.check(self.base, str(DAY))
        self.assertEqual(say(rows), [("NQ price from the feed", True, "40 of 40 minutes recounted, 0 wrong")])
        for bad in ({"price": rows[7]["price"] + .25}, {"k": 1.01, "price": round(rows[7]["price"] * 1.01, 2)}):      # another price, a conversion with no roll near
            self.assertEqual(say(rows[:7] + [dict(rows[7], **bad)] + rows[8:]), [("NQ price from the feed", False, "40 of 40 minutes recounted, 1 wrong")], bad)
        old = {"t": mine[3][0] / 1000, "price": float(mine[3][1])}                                  # an old trade: one row in 40 is more than a line that stood still once
        self.assertEqual(say(rows[:7] + [dict(rows[7], **old)] + rows[8:]), [("NQ price from the feed", False, "40 of 40 minutes recounted, 0 wrong, 1 behind the line")])
        self.assertEqual(say([dict(r, t=r["t"] + 9) for r in rows])[0][1], False)                   # trades nobody saved

    def test_the_recount_takes_off_this_pcs_clock_and_knows_a_line_that_stood_still(self):
        # 29 Dec 2026: the clock was 3 s ahead, and right NQ minutes were called wrong (made-up trades here)
        from tools import verify_live_price as v
        o = OPEN.timestamp()
        trades = {round((o + 2 * i + .1) * 1000): [28000 + (i % 9) * .25] for i in range(3700)}
        def row(i, behind):                                                    # the newest trade a PC has whose line, or clock, is `behind` seconds off
            ms = max(t for t in trades if t <= (o + 60 * i - behind) * 1000)
            return {"at": o + 60 * i, "t": ms / 1000, "price": trades[ms][0], "k": 1.0}
        rows = [row(i, 5.4) for i in range(1, 121)]
        self.assertEqual(v.fed(rows, trades, False), (120, 0, 120))             # by the exchange's clock alone all of them look late
        folder = self.base / "tradier_raw_stream" / "NDX" / "x"
        folder.mkdir(parents=True)
        lines = [{"received": int((o + s) * 1000), "event": {"symbol": "QQQ", "date": str(int((o + s - took) * 1000))}} for s in range(1, 7300, 5) for took in (5.1, 9.0)]
        lines.append({"received": int((o + 100) * 1000), "event": {"symbol": "SPY", "date": str(int((o + 99.9) * 1000))}})      # another market's line says nothing
        (folder / "a.gz").write_bytes(gzip.compress(b"\n".join(json.dumps(x).encode() for x in [{"path": "/markets/events/shares"}, *lines])))
        lead = v.ahead(folder, "QQQ")
        self.assertEqual([round(lead(o + s), 1) for s in (60, 3600, 9000)], [5.1, 5.1, 0.0])                    # no trade in that minute: nothing comes off
        self.assertEqual(v.fed(rows, trades, False, lead), (120, 0, 0))
        self.assertEqual(v.fed([*rows[:50], row(51, 15), *rows[51:]], trades, False, lead), (120, 0, 1))        # the line stood still for 10 s
        self.assertEqual(v.fed([dict(rows[0], price=1.0), *rows[1:]], trades, False, lead), (120, 1, 0))
        self.assertTrue(1 <= v.LATE * 120 < 2)                                  # one such minute in two hours passes, two do not

    def test_the_recount_knows_the_saved_trade_may_have_come_after_the_calculation(self):
        # 24 Dec 2026, 9:31:40.015 AM ET: the second's last trade came 0.9 s later, at another price (made up here)
        from tools import verify_live_price as v
        s = [(97.0, 1.0), (99.9, 600.225), (100.915, 600.045), (102.0, 600.005)]
        self.assertEqual(v.either(s, 100.015), [600.045, 600.225])
        self.assertEqual(v.either(s, 101.5), [600.045])                              # none in that second: the newest before it
        self.assertEqual(v.either(s, 120.0), [])                                     # nothing for 11 seconds
        self.assertEqual(v.then(s, 100.015), v.either(s, 100.015)[0])

    def test_no_recorded_session_is_a_skip_never_a_match(self):
        import contextlib
        import io
        from tools import verify_live_price as v
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(v.main(["--base", str(self.base / "empty")]), 0)
        self.assertEqual(buf.getvalue().strip(), "SKIP no recorded session yet")

    def test_never_on_github(self):
        from unittest import mock
        with mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}):
            self.c.start()
        self.assertEqual((self.c.started, self.c.sources()), (False, []))


if __name__ == "__main__":
    unittest.main()
