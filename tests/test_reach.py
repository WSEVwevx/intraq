"""The brief's measured odds of reaching a level (trackrecord/reach.py): counted by hand, no look-ahead, honest score."""
import math
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from briefings import morning
from gexpro import context
from gexsys import marketcal
from tests.test_morning_brief import JS, SESSION, SLOT, compose, ctx, market
from trackrecord import reach

CLOSE = lambda d: datetime.combine(d, marketcal.rth_close(d), marketcal.NY)
# an open of 100 at a vol index of sqrt(252): 1 point is 1 unit


def bar(up, down):
    return {"open": 100.0, "high": 100.0 + up, "low": 100.0 - down, "close": 100.0}


class Source:
    def __init__(self, bars, vol):
        self.bars, self.vol, self.calls = bars, vol, 0

    def daily(self, und, since=None):
        self.calls += 1
        return self.bars

    def vol_index(self, und):
        return self.vol


def made(last=date(2026, 11, 13), n=1200):
    """n sessions to `last`: every fourth went 2 up and 0.5 down, the others 0.5 up and 1 down."""
    ds, d = [], last
    while len(ds) < n:
        if marketcal.is_trading_day(d):
            ds.append(d.isoformat())
        d -= timedelta(days=1)
    ds.reverse()
    return {x: bar(2, 0.5) if i % 4 == 0 else bar(0.5, 1) for i, x in enumerate(ds)}, {x: math.sqrt(252) for x in ds}


def engine(src, tmp, now):
    return reach.Reach(src, lambda: Path(tmp), marketcal.is_trading_day, CLOSE, lambda: now)


class TestCount(unittest.TestCase):
    def test_excursions_use_the_previous_sessions_vol(self):
        bars = {"2026-11-12": bar(1, 1), "2026-11-13": bar(3, 1)}
        self.assertEqual(reach.excursions(bars, {"2026-11-12": 2 * math.sqrt(252), "2026-11-13": 1.0}),
                         [["2026-11-13", 1.5, 0.5, 2 * math.sqrt(252)]])
        self.assertEqual(reach.excursions(bars, {"2026-11-13": 20.0}), [])                 # no vol the day before: left out

    def test_the_nearer_half_by_vol_of_the_earlier_sessions(self):
        rows = [["2026-11-06", 2.0, 0.1, 10], ["2026-11-09", 0.5, 0.9, 40], ["2026-11-10", 1.0, 0.2, 21], ["2026-11-11", 3.0, 0.2, 30],
                ["2026-11-12", 9.0, 9.0, 20]]
        got = reach.similar(rows, "2026-11-12", 20.0)
        self.assertEqual([r[0] for r in got], ["2026-11-10", "2026-11-11"])                # 21 and 30; 10 and 40 are both twice off
        self.assertEqual(reach.share(got, True, 1.0), (2, 2))                              # exactly that far counts
        self.assertEqual(reach.share(got, True, 1.5), (1, 2))
        self.assertEqual(reach.share(got, False, 0.5), (0, 2))

    def test_odds_by_hand_and_no_look_ahead(self):
        bars, vol = made()
        with tempfile.TemporaryDirectory() as tmp:
            r = engine(Source(bars, vol), tmp, SLOT.astimezone(timezone.utc))
            o = r.odds("NQ", SESSION, 100.0, 101.5, 0.0)
            self.assertAlmostEqual(o["p"], 0.25, delta=0.002)
            self.assertEqual((o["n"], o["vol_name"], o["vol_day"]), (599, "VXN", "2026-11-13"))
            self.assertEqual(r.odds("NQ", SESSION, 100.0, 99.5, 0.0)["p"], 1.0)
            self.assertAlmostEqual(r.odds("NQ", SESSION, 100.0, 99.0, 0.0)["p"], 0.75, delta=0.002)
            self.assertEqual(r.odds("NQ", SESSION, 100.0, 102.1, 0.1)["p"], o["p"])        # the tolerance shortens the way
        # the session itself, already in Yahoo's chart while it trades, changes nothing
        more = dict(bars, **{SESSION.isoformat(): bar(50, 50)})
        with tempfile.TemporaryDirectory() as tmp:
            r = engine(Source(more, dict(vol, **{SESSION.isoformat(): 99.0})), tmp, SLOT.astimezone(timezone.utc))
            self.assertEqual(r.odds("NQ", SESSION, 100.0, 101.5, 0.0), o)

    def test_a_level_at_the_price_has_no_odds(self):
        bars, vol = made()
        with tempfile.TemporaryDirectory() as tmp:
            r = engine(Source(bars, vol), tmp, SLOT.astimezone(timezone.utc))
            o = r.odds("NQ", SESSION, 100.0, 100.14, 0.0)
            self.assertEqual((o["near"], o.get("p"), o["n"]), (True, None, 599))
            self.assertIn("p", r.odds("NQ", SESSION, 100.0, 99.84, 0.0))
        m = compose("nyam", ctx(), SLOT, SESSION, reach=lambda *a: o)["markets"][0]
        self.assertEqual({(x.get("near"), x.get("reach")) for x in m["levels"]}, {(True, None)})
        self.assertNotIn("level_reach", {g["type"] for g in morning.grade(m, {"high": 28190.0, "low": 27880.0, "close": 27920.0})})

    def test_unavailable_says_why(self):
        bars, vol = made()
        late = {d: v for d, v in vol.items() if d != "2026-11-13"}
        with tempfile.TemporaryDirectory() as tmp:
            src = Source(bars, late)
            r = engine(src, tmp, SLOT.astimezone(timezone.utc))
            self.assertEqual(r.odds("ES", SESSION, 100, 101, 0), {"why": "Yahoo has no VIX close for 2026-11-13 yet"})
            r.odds("ES", SESSION, 100, 101, 0)
            self.assertEqual(src.calls, 1)                                                 # not asked again within 10 minutes
        with tempfile.TemporaryDirectory() as tmp:
            early = CLOSE(date(2026, 11, 13)).astimezone(timezone.utc) + timedelta(minutes=5)
            self.assertIn("not final yet", engine(Source(bars, vol), tmp, early).odds("NQ", SESSION, 100, 101, 0)["why"])
        with tempfile.TemporaryDirectory() as tmp:
            b, v = made(n=300)
            self.assertIn("only 149 similar past sessions", engine(Source(b, v), tmp, SLOT.astimezone(timezone.utc)).odds("NQ", SESSION, 100, 101, 0)["why"])

    def test_the_history_is_read_once_and_kept(self):
        bars, vol = made()
        with tempfile.TemporaryDirectory() as tmp:
            src = Source(bars, vol)
            now = CLOSE(date(2026, 11, 13)).astimezone(timezone.utc) + timedelta(hours=3)
            engine(src, tmp, now).refresh()
            self.assertEqual(src.calls, 2)                                                 # NQ and ES, the evening before
            engine(src, tmp, SLOT.astimezone(timezone.utc)).odds("NQ", SESSION, 100, 101, 0)
            self.assertEqual(src.calls, 2)


class TestBrief(unittest.TestCase):
    def odds(self, seen):
        def f(mk, session, price, level, tol):
            seen.append((mk, session, price, level, tol))
            return {"p": 0.4, "k": 4, "n": 3000, "since": "2014-01-02", "vol": 20.0, "vol_name": "VXN", "vol_day": "2026-11-13"}
        return f

    def test_frozen_beside_each_level_in_index_points(self):
        seen = []
        m = compose("nyam", ctx(market(factor=2.0, offset=100.0)), SLOT, SESSION, reach=self.odds(seen))["markets"][0]
        self.assertEqual([x["reach"] for x in m["levels"]], [0.4] * 3)
        self.assertEqual(seen[0], ("NQ", SESSION, 13950.0, (m["levels"][0]["price"] - 100) / 2, 10.0))
        self.assertEqual(m["reach"], {"n": 3000, "since": "2014-01-02", "vol": 20.0, "vol_name": "VXN", "vol_day": "2026-11-13"})
        got = [g for g in morning.grade(m, {"high": 14100.0, "low": 13000.0, "close": 13500.0}) if g["type"] == "level_reach"]
        self.assertEqual((len(got), {g["base"] for g in got}), (3, {0.4}))

    def test_a_brief_is_written_without_them_and_never_for_asia(self):
        def broken(*a):
            raise OSError("x")
        with self.assertLogs("briefings", "WARNING"):
            m = compose("nyam", ctx(), SLOT, SESSION, reach=broken)["markets"][0]
        self.assertEqual(m["reach"], {"why": "they could not be computed (OSError)"})
        self.assertNotIn("reach", m["levels"][0])
        self.assertIn("key_level", {g["type"] for g in morning.grade(m, {"high": 28190.0, "low": 27880.0, "close": 27920.0})})
        seen = []
        self.assertIsNone(compose("asia", ctx(), SLOT, SESSION, reach=self.odds(seen))["markets"][0]["reach"])
        self.assertEqual(seen, [])


class TestPrice(unittest.TestCase):
    """21 Dec 2026: briefs written on GitHub (OCC estimates) showed the last close as the price, NQ 28,119.83, while the
    futures were about 110 points higher; the odds and the nearest levels were measured from it."""
    ON = {"from": "2026-11-15T23:00:00+00:00", "to": (SLOT - timedelta(minutes=10)).isoformat(), "high": 28300.0, "low": 27900.0,
          "bars": 900, "continuous": False, "last": 28150.0}

    def brief(self, kind="nyam", **kw):
        return compose(kind, ctx(market(**kw)), SLOT, SESSION)["markets"][0]

    def test_an_estimate_is_at_the_futures_price(self):
        m = self.brief(backup=True, overnight=self.ON)
        self.assertEqual((m["price"], m["price_at"], m["price_why"]), (28150.0, self.ON["to"], None))
        self.assertEqual([(x["name"], x["dist"]) for x in m["levels"]][0], ("0DTE call wall", 50.0))      # nearest to the futures
        self.assertEqual(m["regime_line"], "NQ 28,150.00 is in negative gamma, 0.9σ below zero gamma 28,500.00.")

    def test_no_fresh_futures_price_says_so(self):
        old = dict(self.ON, to=(SLOT - timedelta(hours=3)).isoformat())
        for on, why in ((old, "the last futures bar is from 6:00 AM ET"), (dict(self.ON, last=None), "no futures price of this contract"),
                        ({"why": "no bars"}, "no bars"), (None, "no futures price of this contract")):
            m = self.brief(backup=True, overnight=on)
            self.assertEqual((m["price"], m["price_at"], m["price_why"]), (28000.0, None, why))
        m = compose("nyam", ctx(market(backup=True)), SLOT, SESSION, reach=lambda *a: self.fail("not from a close"))["markets"][0]
        self.assertIn("no price from before the open", m["reach"]["why"])

    def test_a_quoted_chain_keeps_its_own_price(self):
        m = self.brief(overnight=self.ON)
        self.assertEqual((m["price"], m["price_at"]), (28000.0, market()["asof"]))
        self.assertIsNotNone(self.brief(asof=(SLOT - timedelta(hours=5)).isoformat())["price_why"])

    def test_a_quoted_chain_held_at_the_close_is_not_a_live_price(self):
        # before the open NDX options do not trade: without futures bars the engine holds the close, stamped now
        m = self.brief(at_close=True, overnight=self.ON)
        self.assertEqual((m["price"], m["price_at"], m["at_close"]), (28150.0, self.ON["to"], True))
        m = compose("nyam", ctx(market(at_close=True, overnight={"why": "no bars"})), SLOT, SESSION,
                    reach=lambda *a: self.fail("not from a close"))["markets"][0]
        self.assertEqual((m["price"], m["price_at"], m["price_why"]), (28000.0, None, "no bars"))
        self.assertIn("no price from before the open", m["reach"]["why"])
        # what the engine writes when it holds the close, and when the futures moved it
        engine_py = (Path(__file__).resolve().parents[1] / "gexsys" / "engine.py").read_text(encoding="utf-8")
        self.assertIn('f"quoted price (the market is closed and', engine_py)
        for src, held in (("quoted price (the market is closed and NDXP options do not trade now)", True),
                          ("NQ futures 26,401.50 (8:51 AM ET) / the close's basis 1.000618: these options are not trading", False), (None, False)):
            self.assertEqual(context.at_close({"forward": {"reference_source": src}}), held)
        self.assertFalse(context.at_close({}))

    def test_the_page_says_where_the_price_is_from(self):
        self.assertIn("the regime and the levels are the last close's", JS)


class TestScore(unittest.TestCase):
    def rows(self, sessions, hits, base):
        return [{"type": "level_reach", "id": f"s{i}", "hit": j < hits, "base": base} for i in range(sessions) for j in range(4)]

    def line(self, rows):
        return next(r for r in morning.score(rows) if r["type"] == "level_reach")

    def test_sessions_are_the_sample_not_levels(self):
        r = self.line(self.rows(19, 1, 0.9))
        self.assertEqual((r["n"], r["sessions"], r["enough"], r["verdict"], r["flagged"]), (76, 19, False, None, False))

    def test_verdicts(self):
        self.assertEqual(self.line(self.rows(20, 1, 0.9))["verdict"], "less")
        self.assertEqual(self.line(self.rows(20, 3, 0.2))["verdict"], "more")
        # half the sessions reach all four levels, half none, at odds of one half: 80 grades, no difference
        mix = [dict(g, hit=int(g["id"][1:]) % 2 == 0) for g in self.rows(20, 0, 0.5)]
        r = self.line(mix)
        self.assertEqual(r["verdict"], "same")
        self.assertAlmostEqual(r["diff"][1], 2.09 * math.sqrt(20 / 19 * 20 * 4) / 80, places=3)

    def test_the_old_formulas_grades_are_not_shown(self):
        self.assertNotIn("key_level", {r["type"] for r in morning.score([{"type": "key_level", "hit": True, "base": 1.0, "id": "a"}])})


if __name__ == "__main__":
    unittest.main()
