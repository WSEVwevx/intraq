"""The futures price between two calculations (gexpro/live_price.py): the calculation's own price moved by the ETF."""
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

    def test_no_candle_while_the_futures_are_shut(self):
        # QQQ trades on through their daily break, 5 to 6 PM ET
        shut = datetime(2026, 12, 21, 16, 59, 30, tzinfo=marketcal.NY)
        got = lp.candles(etf((0, 700), (40, 701), (1800, 702), (3620, 703), (3640, 704), t=shut), 40.0)
        self.assertEqual([(datetime.fromtimestamp(c[0], marketcal.NY).strftime("%H:%M"), c[4]) for c in got], [("16:59", 28000.0), ("18:00", 28160.0)])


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
        got = self.c.judged[(DAY, "NQ", "pre")]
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
        self.assertEqual([(w, ok) for w, ok, _ in got], [("NQ price from the calculation", True), ("NQ miss against its own bars", True)], got)
        f = self.base / lp.FOLDER / f"{DAY}.jsonl"
        f.write_text("".join(json.dumps(dict(r, calc=r["calc"] + 3)) + "\n" for r in rows), encoding="utf-8")
        self.assertFalse(v.check(self.base, str(DAY))[0][1])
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
