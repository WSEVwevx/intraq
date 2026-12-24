"""The futures price between two calculations (gexpro/live_price.py): the calculation's own price moved by the ETF."""
import json
import tempfile
import unittest
from datetime import date, timedelta, timezone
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
    """[(seconds from t, price)] as the stream keeps them."""
    return [(t.timestamp() + s, p) for s, p in xs]


class Price(unittest.TestCase):
    def test_the_calculations_price_moved_by_the_etf(self):
        got = lp.price(calc(), etf((-20, 690), (-1, 700), (5, 701), (40, 707)), T0 + timedelta(seconds=41))
        self.assertEqual((got["price"], got["base"]), (28280.0, 28000.0))                  # +1%
        self.assertEqual(got["t"], T0.timestamp() + 40)
        self.assertEqual(lp.price(calc(), etf((-1, 700)), T0 + timedelta(seconds=2))["price"], 28000.0)

    def test_never_from_old_or_missing_parts(self):
        now, good = T0 + timedelta(seconds=41), etf((-1, 700), (40, 707))
        why = lambda *a: (lambda g: (g["price"], g["why"]))(lp.price(*a))
        self.assertEqual(why(calc(), good, OPEN - timedelta(minutes=1)), (None, "the cash session is closed"))
        self.assertEqual(why(calc(), good, marketcal.rth_close_dt(DAY)), (None, "the cash session is closed"))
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


class Component(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base, self.now, self.trades = Path(t.name), T0 + timedelta(seconds=41), etf((-1, 700), (40, 707))
        w = lambda m, r: SimpleNamespace(cfg=SimpleNamespace(market=m), result=r)
        self.c = lp.LivePrice(self.base, lambda: {"NQ-TRADIER": w("NQ", calc()), "NQ-OCCLSE": w("NQ", calc(1.0)), "ES-TRADIER": w("ES", None)},
                              lambda s: self.trades if s == "QQQ" else [], clock=lambda: self.now.timestamp())

    def test_the_route_answers_for_both_markets(self):
        got = self.c.routes()["/api/live-price"]({})[1]["markets"]
        self.assertEqual((got["NQ"]["price"], got["NQ"]["etf"]), (28280.0, "QQQ"))
        self.assertEqual((got["ES"]["price"], got["ES"]["why"]), (None, "no calculation from live option quotes"))
        self.assertEqual(set(got), {"NQ", "ES"})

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
                         s.recent_mids, clock=lambda: self.now.timestamp())
        px = lambda i: 700 + 0.03 * (i % 17)
        for i in range(0, 40 * 60, 5):                                                     # a trade every 5 s for 40 minutes
            self.now = OPEN + timedelta(seconds=i + 0.4)
            t = int(self.now.timestamp() * 1000)
            s.handle(json.dumps({"type": "timesale", "symbol": "QQQ", "date": str(t), "last": "1", "size": "1", "bid": f"{px(i) - .01:.2f}", "ask": f"{px(i) + .01:.2f}"}), DAY, self.now)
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
        self.assertEqual([(w, ok) for w, ok, _ in got], [("NQ price", True), ("NQ miss against its own bars", True)], got)
        f = self.base / lp.FOLDER / f"{DAY}.jsonl"
        f.write_text("".join(json.dumps(dict(r, price=r["price"] + 3)) + "\n" for r in rows), encoding="utf-8")
        self.assertFalse(v.check(self.base, str(DAY))[0][1])

    def test_never_on_github(self):
        from unittest import mock
        with mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}):
            self.c.start()
        self.assertEqual((self.c.started, self.c.sources()), (False, []))


if __name__ == "__main__":
    unittest.main()
