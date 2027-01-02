"""Why a level moved (gexsys/why.py): the split into open interest, price, and IV and time adds up to the whole change,
puts each kind of move in its own part, reproduces the engine's own numbers, and reaches the change feed only when it
was made against the snapshot just before the change."""
import dataclasses
import unittest
from datetime import timedelta

from gexsys import engine as eng, session, why
from gexsys.extras import compute_extras
from gexsys.levels import summarize
from tests.util import ASOF, chain, contract

CFG = eng.EngineConfig(grid_pct=0.1, grid_steps=401)


def run(contracts, spot=100.0, when=ASOF):
    snap = dataclasses.replace(chain(contracts, spot=spot), fetched_at=when, spot_time=when)
    res = eng.compute(snap, CFG, asof=when)
    s = summarize(res)
    s["extras"] = compute_extras(snap, CFG, res)
    return why.Pass(s["asof"], res.spot, res.rows, snap, CFG, s["extras"]["nearest"]["expiration"],
                    session.key_levels(s)), res, snap, s


def book(oi106=1100.0, oi95=1000.0, iv=0.2):
    return [contract(95, "P", oi=oi95, iv=iv), contract(97, "P", oi=600, iv=iv), contract(103, "C", oi=1000, iv=iv),
            contract(106, "C", oi=oi106, iv=iv), contract(110, "C", oi=300, iv=iv)]


class Split(unittest.TestCase):
    def assertAddsUp(self, e):
        self.assertAlmostEqual(e["before"] + e["oi"] + e["price"] + e["etf"] + e["chain"] + e["iv_time"], e["after"],
                               delta=1e-9 * max(1.0, abs(e["after"])))

    def test_price_alone_moves_the_call_wall(self):
        a, b = run(book())[0], run(book(), spot=105.5)[0]
        self.assertEqual((a.levels["CW"], b.levels["CW"]), (103.0, 106.0))
        e = why.explain(a, b)["CW"]
        self.assertEqual((e["kind"], e["measure"]), ("strike", "call"))
        for side in ("new", "old"):
            self.assertAddsUp(e[side])
            self.assertEqual((e[side]["oi"], e[side]["etf"]), (0.0, 0.0))   # nothing else changed
            self.assertAlmostEqual(e[side]["iv_time"], 0.0, delta=1e-9 * abs(e[side]["after"]))
        self.assertGreater(e["new"]["price"], e["old"]["price"])         # the price came up to 106: it gained more

    def test_open_interest_alone_moves_the_call_wall(self):
        a, b = run(book())[0], run(book(oi106=6000.0))[0]
        self.assertEqual((a.levels["CW"], b.levels["CW"]), (103.0, 106.0))
        e = why.explain(a, b)["CW"]
        self.assertAddsUp(e["new"])
        self.assertEqual((e["new"]["price"], e["new"]["etf"], e["new"]["iv_time"]), (0.0, 0.0, 0.0))
        self.assertAlmostEqual(e["new"]["oi"] / e["new"]["before"], 6000 / 1100 - 1, places=12)   # gamma x OI
        self.assertEqual((e["old"]["oi"], e["old"]["price"], e["old"]["etf"], e["old"]["iv_time"]), (0, 0, 0, 0))

    def test_the_crossing_moves_with_open_interest_only(self):
        a, b = run(book())[0], run(book(oi95=2500.0))[0]
        self.assertNotEqual(a.levels["ZG"], b.levels["ZG"])
        e = why.explain(a, b)["ZG"]
        self.assertEqual(e["kind"], "crossing")
        self.assertAlmostEqual(e["before"], a.levels["ZG"], places=9)
        self.assertAlmostEqual(e["after"], b.levels["ZG"], places=9)
        self.assertAddsUp(e)
        self.assertAlmostEqual(e["price"], 0.0, places=9)
        self.assertAlmostEqual(e["iv_time"], 0.0, places=9)

    def test_iv_lands_in_its_own_part(self):
        a, b = run(book(oi95=2500.0))[0], run(book(oi95=2500.0, iv=0.3))[0]
        e = why.explain(a, b).get("ZG")
        if e:                                                             # only when the crossing moved
            self.assertAddsUp(e)
            self.assertEqual(e["oi"], 0.0)

    def test_unchanged_levels_have_no_entry(self):
        a, b = run(book())[0], run(book())[0]
        self.assertEqual(why.explain(a, b), {})

    def test_a_pass_the_split_cannot_reproduce_says_so(self):
        a, res, snap, s = run(book())
        b = run(book(oi106=6000.0))[0]
        bad = dataclasses.replace(a, rows=[dataclasses.replace(r, exposure=r.exposure * 1.01) for r in a.rows])
        self.assertIn("differs from the engine", why.explain(bad, b)["CW"]["unavailable"])


class Offer(unittest.TestCase):
    def setUp(self):
        why._PREV.clear()
        why._BACK.clear()

    def test_first_pass_then_the_next(self):
        _, ra, sa, xa = run(book())
        _, rb, sb, xb = run(book(oi106=6000.0), when=ASOF + timedelta(minutes=5))
        self.assertIsNone(why.offer("NQ-T", ra, sa, CFG, xa))                # nothing to compare with yet
        got = why.offer("NQ-T", rb, sb, CFG, xb)
        self.assertEqual(got["prev"], xa["asof"])
        self.assertEqual(got["unit"], CFG.unit)
        self.assertIn("CW", got["levels"])
        self.assertIsNone(why.offer("NQ-T", ra, sa, CFG, xa))                # an older pass never explains a newer
        self.assertEqual(why._PREV["NQ-T"].asof, xb["asof"])                 # nor replaces it (a catch-up rebuild)
        self.assertIsNone(why.offer("ES-T", rb, sb, CFG, xb))                # each market and source on its own

    def test_a_held_level_is_split_over_the_minutes_it_waited(self):
        """In the cash session a strike level moves some minutes after its gamma did (gexsys/steady.py): the last minute is not why."""
        oi = [1100.0] * 3 + [6000.0] * 20                                    # 106 takes over at the third minute
        says = {}
        for i, n in enumerate(oi):
            _, res, snap, s = run(book(oi106=n), when=ASOF + timedelta(minutes=i))
            held = i < 8                                                     # and the wall moves at the eighth
            s["call_wall"]["price"], s["names"] = 103.0 if held else 106.0, {"pick": {}}
            says[i] = why.offer("NQ-T", res, snap, CFG, s)
        # before there is a calculation ten minutes old it is the last pass's split, as ever
        self.assertNotIn("over", says[8]["levels"]["CW"])
        why._PREV.clear()
        why._BACK.clear()
        for i, n in enumerate([1100.0] * 12 + [6000.0] * 9):
            _, res, snap, s = run(book(oi106=n), when=ASOF + timedelta(minutes=i))
            s["call_wall"]["price"], s["names"] = 103.0 if i < 18 else 106.0, {"pick": {}}
            says[i] = why.offer("NQ-T", res, snap, CFG, s)
        got = says[18]["levels"]["CW"]
        self.assertEqual(got["over"], {"from": ASOF.isoformat(), "px": [100.0, 100.0]})
        self.assertGreater(got["new"]["oi"], 0)                              # open interest put it there, minutes ago
        self.assertAlmostEqual(got["new"]["before"] + sum(got["new"][k] for k in why.PARTS), got["new"]["after"], delta=1)
        self.assertEqual(says[18]["prev"], (ASOF + timedelta(minutes=17)).isoformat())      # still told apart by the pass before (session.changes)
        self.assertEqual(len(why._BACK["NQ-T"]), 2)
        self.assertEqual(why._BACK["NQ-T"][0].snap.contracts, [])            # kept small
        _, res, snap, s = run(book(oi106=9000.0), when=ASOF + timedelta(minutes=21))         # to a strike the older pass did not keep
        s["call_wall"]["price"], s["names"] = 110.0, {"pick": {}}
        self.assertNotIn("over", why.offer("NQ-T", res, snap, CFG, s)["levels"]["CW"])
        # one that waited with price past it says since when, and only then
        s["call_wall"].update(price=106.0, crossed={"since": "2026-10-20T15:12:00+00:00"})
        self.assertNotIn("through", why.offer("NQ-T", res, snap, CFG, {**s, "asof": (ASOF + timedelta(minutes=22)).isoformat()})["levels"]["CW"])
        gone = why.offer("NQ-T", res, snap, CFG, {**s, "asof": (ASOF + timedelta(minutes=23)).isoformat(), "call_wall": {"price": 110.0}})["levels"]["CW"]
        self.assertEqual(gone["through"], "2026-10-20T15:12:00+00:00")
        fut = why.why_points(got, 2.0, 1.0)
        self.assertEqual(fut["over"]["px"], [201.0, 201.0])

    def test_futures_points_for_prices_only(self):
        c = {"kind": "crossing", "before": 100.0, "after": 102.0, "oi": 2.0, "price": 0.0, "etf": 0.0, "chain": 0.0, "iv_time": 0.0,
             "px": [100.0, 101.0]}
        got = why.why_points(c, 1.01, 3.0)
        self.assertEqual((got["oi"], got["after"], got["px"]), (2.02, 102.0 * 1.01 + 3.0, [104.0, 101.0 * 1.01 + 3.0]))
        st = {"kind": "strike", "new": {"oi": 5.0}, "px": [100.0, 101.0]}
        self.assertEqual(why.why_points(st, 2.0), {"kind": "strike", "new": {"oi": 5.0}, "px": [200.0, 202.0]})
        self.assertEqual(c["oi"], 2.0)                                   # the saved entry is left as it was


class Feed(unittest.TestCase):
    def snaps(self, prev_ok=True):
        lv = lambda cw: {"asof": None, "status": "OK", "regime": "POSITIVE", "call_wall": {"price": cw}}
        out = []
        for i, cw in enumerate((103.0, 103.0, 106.0, 106.0)):
            s = lv(cw)
            s["asof"] = (ASOF + timedelta(minutes=5 * i)).isoformat()
            out.append(s)
        out[2]["why"] = {"prev": out[1]["asof"] if prev_ok else out[0]["asof"], "px": [100.0, 101.0],
                         "levels": {"CW": {"kind": "strike"}}}
        return out

    def test_the_change_carries_its_split(self):
        ch = [c for c in session.changes(self.snaps()) if c["what"] == "CW"]
        self.assertEqual(ch[0]["why"], {"kind": "strike", "px": [100.0, 101.0]})

    def test_a_split_against_another_snapshot_is_dropped(self):
        ch = [c for c in session.changes(self.snaps(prev_ok=False)) if c["what"] == "CW"]
        self.assertNotIn("why", ch[0])



class Pipeline(unittest.TestCase):
    def test_the_split_is_saved_with_the_summary_and_never_costs_a_pass(self):
        from unittest import mock
        from tests import golden
        with mock.patch.object(why, "offer", return_value={"prev": "x", "levels": {"CW": {}}}):
            self.assertEqual(golden.run()["summary"]["why"], {"prev": "x", "levels": {"CW": {}}})
        with mock.patch.object(why, "offer", side_effect=RuntimeError("boom")), self.assertLogs("gexsys.pipeline", "ERROR"):
            r = golden.run()
        self.assertNotIn("why", r["summary"])
        self.assertNotEqual(r["summary"]["status"], "UNAVAILABLE")



class NoRowsAtTheStrike(unittest.TestCase):
    def test_a_level_at_a_strike_the_rows_do_not_hold_is_unavailable(self):
        a, b = run(book())[0], run(book(oi106=6000.0))[0]
        a.levels["C1"], b.levels["C1"] = 103.0, 104.0                    # 104: no contract there
        self.assertEqual(why.explain(a, b)["C1"], {"unavailable": "the pass's contracts hold no gamma at the level's strike"})
        empty = dataclasses.replace(b, exp0="2026-10-21")                # a first expiry with none of the rows
        a2 = dataclasses.replace(a, exp0="2026-10-21")
        a2.levels = dict(a.levels, C1=103.0); empty.levels = dict(b.levels, C1=106.0)
        self.assertIn("unavailable", why.explain(a2, empty)["C1"])



class ContractsInOrOut(unittest.TestCase):
    def test_a_contract_that_left_moves_in_its_own_part(self):
        gone = book() + [contract(106, "C", oi=9000, iv=0.2, days=14)]    # a second expiry's call at 106
        a, b = run(gone)[0], run(book())[0]                                # gone by the next pass
        self.assertNotEqual(a.levels["CW"], b.levels["CW"])
        e = why.explain(a, b)["CW"]
        for side in ("new", "old"):
            self.assertEqual((e[side]["oi"], e[side]["price"], e[side]["etf"]), (0.0, 0.0, 0.0))
            self.assertAlmostEqual(e[side]["iv_time"], 0.0, delta=1e-9 * max(1.0, abs(e[side]["after"])))
        self.assertLess(e["old"]["chain"], 0)                              # 106 lost the contract that left
        self.assertAlmostEqual(e["old"]["before"] + e["old"]["chain"], e["old"]["after"], delta=1e-6)

    def test_a_contract_that_left_is_not_in_the_price_part(self):
        gone = book() + [contract(106, "C", oi=9000, iv=0.2, days=14)]
        a, b = run(gone)[0], run(book(), spot=101.0)[0]
        self.assertEqual((a.levels["CW"], b.levels["CW"]), (106.0, 103.0))
        e = why.explain(a, b)["CW"]["old"]                                  # 106, the strike the leaver was at
        st = why._states(run(book())[0], b, False)                          # the same move without the leaver
        m = lambda s: why._measure(s, 106.0, "call", CFG.unit, {})
        self.assertAlmostEqual(e["price"], m(st[3]) - m(st[2]), delta=1e-9 * abs(e["price"]))


if __name__ == "__main__":
    unittest.main()
