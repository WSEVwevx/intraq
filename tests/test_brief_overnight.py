"""The NY AM brief's overnight lines (upgrade C1): the futures' high-low since the Globex reopen, only from bars that
had ended by the levels' own time, measured in expected moves; and the note when the options did not trade overnight."""
import unittest
from datetime import date, datetime, timedelta, timezone

from briefings import morning
from briefings.compose import compose
from gexpro import context
from gexsys import heatmap
from gexsys.marketcal import NY

ASOF = datetime(2026, 12, 21, 8, 55, tzinfo=NY)                 # a Monday, before its open
SUN_OPEN = datetime(2026, 12, 20, 18, 0, tzinfo=NY)               # the Sunday reopen


def bar(t: datetime, high: float, low: float) -> list:
    return [int(t.timestamp()), low, high, low, high, 10]


BARS = [bar(datetime(2026, 12, 18, 16, 59, tzinfo=NY), 999.0, 1.0),     # Friday, before the reopen: out
        bar(SUN_OPEN, 110.0, 100.0),
        bar(ASOF - timedelta(minutes=2), 120.0, 105.0),
        bar(ASOF - timedelta(seconds=45), 115.0, 108.0),                 # Yahoo's newest bar, stamped at its last trade
                                                                         # (8:54:15): the 8:54 minute, ended by 8:55: in
        bar(ASOF, 999.0, 1.0)]                                           # ends at 8:56, after the levels: out


class TestRange(unittest.TestCase):
    def setUp(self):
        context._on_cache.clear()
        heatmap.STOOD_IN.pop("NQ", None)

    def test_only_bars_ended_by_the_levels_time_since_the_reopen(self):
        on = context.overnight("NQ", ASOF.isoformat(), fetch=lambda m, tf: BARS)
        self.assertEqual(on, {"from": SUN_OPEN.astimezone(timezone.utc).isoformat(), "to": ASOF.astimezone(timezone.utc).isoformat(),
                              "high": 120.0, "low": 100.0, "bars": 3, "continuous": False, "last": 115.0})

    def test_nothing_after_the_open_even_when_the_levels_are_later(self):
        late = datetime(2026, 12, 21, 10, 0, tzinfo=NY)
        opn = datetime(2026, 12, 21, 9, 30, tzinfo=NY)
        bars = BARS[1:4] + [bar(opn - timedelta(minutes=1), 130.0, 100.0), bar(opn, 999.0, 1.0)]
        on = context.overnight("NQ", late.isoformat(), fetch=lambda m, tf: bars)
        self.assertEqual((on["high"], on["bars"], on["to"]), (130.0, 4, opn.astimezone(timezone.utc).isoformat()))

    def test_unavailable_says_why(self):
        def boom(m, tf):
            raise OSError("down")
        self.assertEqual(context.overnight("NQ", ASOF.isoformat(), fetch=boom),
                         {"why": "Yahoo's 1-minute futures bars could not be read (OSError)"})
        context._on_cache.clear()
        self.assertEqual(context.overnight("NQ", ASOF.isoformat(), fetch=lambda m, tf: BARS[:1]),
                         {"why": "no 1-minute futures bars since the Globex reopen"})
        self.assertIsNone(context.overnight("NQ", None, fetch=lambda m, tf: BARS))

    def test_one_read_per_market_while_a_brief_waits(self):
        calls, now = [], [1000.0]
        f = lambda m, tf: calls.append(m) or BARS
        for _ in range(3):
            context.overnight("NQ", ASOF.isoformat(), fetch=f, clock=lambda: now[0])
        self.assertEqual(calls, ["NQ"])
        now[0] += context.ON_TTL + 1
        context.overnight("NQ", ASOF.isoformat(), fetch=f, clock=lambda: now[0])
        self.assertEqual(calls, ["NQ", "NQ"])

    def test_the_continuous_stand_in_is_flagged(self):
        def f(m, tf):
            heatmap.STOOD_IN["NQ"] = "NQH27.CME no bars"
            return BARS
        self.assertTrue(context.overnight("NQ", ASOF.isoformat(), fetch=f)["continuous"])
        heatmap.STOOD_IN.pop("NQ", None)                     # the heatmap's next read found the contract's bars again
        self.assertTrue(context.overnight("NQ", ASOF.isoformat(), fetch=f)["continuous"])     # these cached bars still are not


ON = {"from": SUN_OPEN.astimezone(timezone.utc).isoformat(), "to": ASOF.astimezone(timezone.utc).isoformat(),
      "high": 28102.0, "low": 27950.0, "bars": 900, "continuous": False}


def mkt(**kw):
    m = {"market": "NQ", "price": 28000.0, "asof": ASOF.isoformat(), "quality": "DL", "options": "NDX+QQQ",
         "regime": "NEGATIVE", "zero_gamma": 28500.0, "call_wall": 29000.0, "put_wall": 27900.0, "abs_gamma": 27900.0,
         "nearest": {}, "em": {"anchor": 28000.0, "daily": 400.0}, "factor": 1.0, "offset": 0.0,
         "prev": {"day": "2026-12-18", "zero_gamma": 28500.0, "call_wall": 29000.0, "put_wall": 27900.0, "regime": "NEGATIVE", "em": 400.0}}
    m.update(kw)
    return m


class TestLines(unittest.TestCase):
    def test_exact_lines(self):
        self.assertEqual(morning.overnight_lines(mkt(overnight=ON, held=True)), [
            "Overnight (Sun 6:00 PM to 8:55 AM ET): 27,950.00 to 28,102.00, 152.00 pts = 0.38 expected moves.",
            "NDX and QQQ options do not trade overnight: NQ's levels and expected move are from the last close's quotes until the open."])
        self.assertEqual(morning.overnight_lines(mkt(overnight=dict(ON, continuous=True))),
                         ["Overnight (Sun 6:00 PM to 8:55 AM ET): range 152.00 pts = 0.38 expected moves (Yahoo's continuous series)."])
        self.assertEqual(morning.overnight_lines(mkt(overnight=ON, em={})),
                         ["Overnight (Sun 6:00 PM to 8:55 AM ET): 27,950.00 to 28,102.00, 152.00 pts."])
        self.assertEqual(morning.overnight_lines(mkt(overnight={"why": "no bars"})), ["Overnight range unavailable: no bars."])
        self.assertEqual(morning.overnight_lines(mkt()), [])

    def test_in_the_ny_am_brief_only(self):
        slot = datetime(2026, 12, 21, 9, 0, tzinfo=NY)
        c = {"now": slot.astimezone(timezone.utc).isoformat(), "markets": [mkt(overnight=ON, held=True)], "events": [], "posts": []}
        items = compose("nyam", c, slot, date(2026, 12, 21), record=[], past=[])["markets"][0]["changes"]["items"]
        self.assertEqual(items[0], "No change since Fri Dec 18's close.")
        self.assertEqual(len(items), 3)
        self.assertTrue(items[1].startswith("Overnight (Sun 6:00 PM"))
        asia = datetime(2026, 12, 20, 19, 0, tzinfo=NY)
        c = dict(c, now=asia.astimezone(timezone.utc).isoformat(), markets=[mkt(overnight=ON, held=True, asof=(asia - timedelta(minutes=5)).isoformat())])
        items = compose("asia", c, asia, date(2026, 12, 21), record=[], past=[])["markets"][0]["changes"]["items"]
        self.assertEqual(items, ["No change since Fri Dec 18's close."])

    def test_the_expected_move_change_has_its_percent(self):
        items = morning.changes_block(mkt(em={"daily": 62.1}, prev=dict(mkt()["prev"], em=58.4)))["items"]
        self.assertIn("Expected move ±58 → ±62 pts (+6%).", items)


if __name__ == "__main__":
    unittest.main()
