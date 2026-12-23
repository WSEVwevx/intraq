"""A wall is held until another strike is clearly bigger (gexsys/steady.py, studies/wall_hold/v2.json)."""
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from gexsys import steady
from tools import verify_tradier as V

UTC = timezone.utc
AT = datetime(2026, 12, 23, 15, 3, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[1]


def strikes(**calls):
    """{"s27770": 1.1} -> by_strike with that call gamma (billions) and a small put side."""
    return {float(k[1:]): {"call": v * 1e9, "put": -1e7, "abs": v * 1e9 + 1e7, "net": 0, "call_oi": v * 100, "put_oi": 1} for k, v in calls.items()}


def one(by, spot=27690.0, prev=None, at=AT, underlying="NDX"):
    """One calculation: levels.summarize's own pick, then the hold."""
    pick = lambda side, ok: max((k for k in by if ok(k)), key=lambda k: abs(by[k][side]), default=None)
    level = lambda k, side: None if k is None else {"price": k, "metric": side, "value": abs(by[k][side])}
    s = {"underlying": underlying, "status": "OK", "ref_price": spot, "asof": at.isoformat(),
         "call_wall": level(pick("call", lambda k: k >= spot), "call"), "put_wall": level(pick("put", lambda k: k <= spot), "put"),
         "abs_gamma": level(pick("abs", lambda k: True), "abs")}
    s["call_wall"]["oi"] = by[s["call_wall"]["price"]]["call_oi"]
    steady.apply(s, by, at, prev)
    return s


class Hold(unittest.TestCase):
    def test_two_strikes_that_are_almost_tied_do_not_take_turns(self):
        # 23 Dec 2026, NQ: the call wall went back and forth between 27,770 and 27,970 all session
        prev, seen = None, []
        for i in range(20):
            a, b = (1.10, 1.14) if i % 2 else (1.14, 1.10)
            prev = one(strikes(s27770=a, s27970=b), prev=prev, at=AT + timedelta(minutes=i))
            seen.append((prev["call_wall"]["price"], prev["call_wall"]["top"]))
        self.assertEqual({k for k, _ in seen}, {27770.0})
        self.assertEqual({t for _, t in seen}, {27770.0, 27970.0})             # the raw pick did jump, and is kept on file
        self.assertEqual(prev["call_wall"]["value"], 1.10e9)                    # the held strike's own gamma, never the larger one's
        self.assertAlmostEqual(prev["call_wall"]["oi"], 110)

    def test_a_clearly_bigger_strike_moves_it_at_once(self):
        first = one(strikes(s27770=1.0, s27970=0.9))
        m = steady.MARGIN
        self.assertEqual(one(strikes(s27770=1.0, s27970=1 + m - 0.01), prev=first)["call_wall"]["price"], 27770.0)
        self.assertEqual(one(strikes(s27770=1.0, s27970=1 + m + 0.01), prev=first)["call_wall"]["price"], 27970.0)

    def test_price_through_the_wall_moves_it(self):
        first = one(strikes(s27770=1.0, s27970=0.98))
        by = strikes(s27770=1.0, s27970=0.98)
        self.assertEqual(one(by, spot=27770.0, prev=first)["call_wall"]["price"], 27770.0)      # at it is not through it
        self.assertEqual(one(by, spot=27771.0, prev=first)["call_wall"]["price"], 27970.0)

    def test_an_etf_strike_that_moves_one_step_is_the_same_wall(self):
        # a QQQ strike sits at 27,560 or at 27,570 as the ratio moves: the printed level stays
        first = one(strikes(s27800=0.5, s27850=0.9))
        moved = one({**strikes(s27800=0.5), **strikes(s27860=0.9)}, prev=first)["call_wall"]
        self.assertEqual((moved["price"], moved["top"], moved["value"]), (27850.0, 27860.0, 0.9e9))

    def test_a_strike_one_step_away_moves_it_after_15_minutes(self):
        prev, seen = one(strikes(s27800=0.5, s27850=0.9)), []
        for i in range(1, 19):
            prev = one(strikes(s27800=0.5, s27850=0.2, s27860=0.9), prev=prev, at=AT + timedelta(minutes=i))
            seen.append(prev["call_wall"]["price"])
        self.assertEqual(seen, [27850.0] * 15 + [27860.0] * 3)
        self.assertNotIn("beside", prev["call_wall"])

    def test_a_slot_that_changes_back_starts_the_clock_again(self):
        prev = one(strikes(s27850=0.9))
        for i in range(1, 60):
            by = strikes(s27850=0.9) if i % 10 == 0 else strikes(s27860=0.9)
            prev = one(by, prev=prev, at=AT + timedelta(minutes=i))
            self.assertEqual((prev["call_wall"]["price"], prev["call_wall"]["value"]), (27850.0, 0.9e9))

    def test_a_reading_too_old_or_unreadable_holds_nothing(self):
        first, by = one(strikes(s27770=1.0, s27970=0.99)), strikes(s27770=0.99, s27970=1.0)
        self.assertEqual(one(by, prev=first, at=AT + steady.KEEP)["call_wall"]["price"], 27770.0)
        for prev, at in ((first, AT + steady.KEEP + timedelta(seconds=1)), (first, AT - timedelta(seconds=1)), (None, AT), ({"call_wall": None}, AT)):
            self.assertEqual(one(by, prev=prev, at=at)["call_wall"]["price"], 27970.0)

    def test_a_held_strike_with_no_gamma_left_is_dropped(self):
        first = one(strikes(s27770=1.0, s27970=0.5))
        self.assertEqual(one(strikes(s27970=0.5), prev=first)["call_wall"]["price"], 27970.0)

    def test_only_indexes_with_a_known_step(self):
        s = one(strikes(s27770=1.0), underlying="AAPL")
        self.assertNotIn("wall_hold", s)
        self.assertNotIn("top", s["call_wall"])


class Definition(unittest.TestCase):
    def test_the_code_and_the_recount_use_the_written_definition(self):
        d = json.loads((ROOT / "studies" / "wall_hold" / "v2.json").read_text(encoding="utf-8"))
        self.assertEqual(steady.VERSION, f"wall_hold v{d['version']}")
        self.assertEqual((V.HOLD_MARGIN, V.HOLD_STEP), (steady.MARGIN, steady.STEP))
        self.assertIn(f"{steady.MARGIN:.0%}", d["margin"])

    def test_the_plan_says_which_rule_its_walls_came_from(self):
        from trackrecord import score
        plan = score.make_plan({"market": "NQ", "ref": 27700.0, "em": 200.0, "cw": 27770.0, "wall_def": steady.VERSION}, "2026-12-24", "x")
        self.assertEqual(plan["wall_def"], "wall_hold v2")


class Recount(unittest.TestCase):
    """tools/verify_tradier.py works the rule out by itself; it must agree here and catch a wrong level."""
    def check(self, app, by, before):
        sides, cw, pw = V.by_side({k: v["call"] for k, v in by.items()}, {k: v["put"] for k, v in by.items()}, app["ref_price"])
        app = dict(app, net=1.0, zero_gamma=None)
        mine = {"ref": app["ref_price"], "net": 1.0, "zero_gamma": None, "call_wall": cw, "put_wall": pw, "sides": sides}
        return {n: ok for n, ok, _ in V.compare(app, mine, before)}

    def test_it_agrees_through_a_session_and_catches_a_wrong_hold(self):
        import random
        rnd, prev, held = random.Random(7), None, 0
        for i in range(300):
            by = strikes(**{f"s{k}": rnd.uniform(.8, 1.2) for k in range(27500 + 10 * (i // 9 % 3), 28031, 50)})
            app = one(by, spot=27690.0 + rnd.uniform(-60, 60), prev=prev, at=AT + timedelta(minutes=i))
            self.assertEqual(set(self.check(app, by, prev).values()), {True}, i)
            held += app["call_wall"]["price"] != app["call_wall"]["top"]
            prev = app
        self.assertGreater(held, 30)
        by = strikes(s27770=1.0, s27970=0.99)
        first = one(by)
        by2 = strikes(s27770=1.0, s27970=1.5)
        wrong = one(by2, prev=first)
        wrong["call_wall"]["price"] = 27770.0                                   # held although the other is 50% bigger
        self.assertFalse(self.check(wrong, by2, first)["call_wall"])


if __name__ == "__main__":
    unittest.main()
