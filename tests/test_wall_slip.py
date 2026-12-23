"""Walls held with a 5% slip allowed (trackrecord/wall_slip.py, studies/wall_slip/v1.json), on made-up sessions.
The real files are recounted by tools/verify_alpha.py, the plain levels by tools/verify_track.py."""
import json
import unittest

from trackrecord import backtest, wall_slip as W
from trackrecord.score import grade

PLAN = {"ref": 1000.0, "em": 100.0, "cw": 1050.0, "pw": 950.0, "regime": "POSITIVE"}


def day(high, low, close, **plan):
    p = {**PLAN, **plan}
    return {"market": "NQ", "plan": p, "outcome": grade(p, {"open": 1000.0, "high": high, "low": low, "close": close})}


class Slip(unittest.TestCase):
    def test_how_far_price_went_through_each_wall(self):
        s = day(1080, 948, 1000)
        self.assertAlmostEqual(W.through(s["plan"], s["outcome"], "cw"), 0.30)
        self.assertAlmostEqual(W.through(s["plan"], s["outcome"], "pw"), 0.02)
        s = day(1046, 990, 1000)                                   # within 5 points: touched, never past it
        self.assertEqual(W.through(s["plan"], s["outcome"], "cw"), 0.0)
        self.assertIsNone(W.through(s["plan"], s["outcome"], "pw"))                  # not reached
        s = day(1080, 990, 1000, cw=990.0)                         # the call wall already below the plan's price
        self.assertIsNone(W.through(s["plan"], s["outcome"], "cw"))

    def test_five_percent_holds_and_a_tick_more_breaks_even_when_the_close_comes_back(self):
        got = lambda *a: (lambda r: (r["k"], r["n"]))(W.summarize([day(*a)], {}))
        self.assertEqual(got(1055.0, 990, 1000), (1, 1))
        self.assertEqual(got(1055.25, 990, 1000), (0, 1))          # the closing rule calls this one held
        self.assertTrue(day(1055.25, 990, 1000)["outcome"]["cw"]["held"])
        self.assertEqual(got(1055.0, 990, 1052), (1, 1))           # closed 2 points past: a slip, though the closing rule says broke
        self.assertEqual(got(1040, 990, 1000), (0, 0))

    def test_sessions_without_a_grade_are_not_counted(self):
        self.assertEqual(W.summarize([{"market": "NQ", "plan": PLAN, "outcome": None}, {"market": "NQ", "plan": None}], {})["n"], 0)

    def test_plain_levels_under_the_same_rule(self):
        rows = [{"high_em": 0.52, "low_em": -0.1}, {"high_em": 0.56, "low_em": -0.46}, {"high_em": 0.44, "low_em": -0.55}]
        t = W.level_table(rows, 0.5, 1.0)
        self.assertEqual(t["above"], [{"d": 0.5, "touched": 2, "held": 1}, {"d": 1.0, "touched": 0, "held": 0}])
        self.assertEqual(t["below"][0], {"d": 0.5, "touched": 2, "held": 2})
        # each touched wall is compared with the level nearest its distance, in its own market
        bt = {"NQ": {"slip_levels": t, "overall": {"n": 3}}}
        self.assertEqual(W.summarize([day(1080, 990, 1000)], bt)["baseline"], {"rate": 0.5, "walls": 1, "days": 3})
        self.assertIsNone(W.summarize([day(1080, 990, 1000)], {})["baseline"])

    def test_the_backtest_has_both_tables_with_the_same_touches(self):
        bars = {f"2024-{m:02d}-{d:02d}": {"open": 100, "high": 100 + d % 5, "low": 100 - d % 4, "close": 100 + d % 3} for m in (1, 2, 3) for d in range(1, 28)}
        r = backtest.run("SPX", "VIX", bars, {k: 20.0 for k in bars})
        for side in ("above", "below"):
            self.assertEqual([x["touched"] for x in r["levels"][side]], [x["touched"] for x in r["slip_levels"][side]])

    def test_the_rule_is_the_written_one_and_its_hash_is_shown(self):
        d = json.loads(W.DEFINITION.read_text(encoding="utf-8"))
        self.assertIn("through <= 0.05", d["rule"]["held"])
        self.assertEqual((W.SLIP, W.definition()["name"], len(W.definition()["sha256"])), (0.05, "wall_slip v1", 64))


if __name__ == "__main__":
    unittest.main()
