"""Bias engine: scenarios with known answers, path/cone geometry, and session timing."""
import json
import math
import tempfile
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

from gexsys.bias import charm_weight, compute, lean, session_window
from gexsys.marketcal import NY

TUE_1100 = datetime(2026, 10, 20, 11, 0, tzinfo=NY)


def levels(ref=20000.0, zg=19800.0, cw=20300.0, pw=19700.0, ag=20100.0, charm=5e8, vanna=1e8, em=200.0,
           near="0DTE", mp=20050.0):
    return {"status": "OK", "regime": "POSITIVE", "futures_equiv_of_ref": ref,
            "zero_gamma": {"price": zg} if zg is not None else None, "call_wall": {"price": cw}, "put_wall": {"price": pw},
            "abs_gamma": {"price": ag}, "max_positive": {"price": ag},
            "extras": {"expected_move": {"daily_points_fut": em},
                       "greeks": {"charm_flow_usd_per_day": charm, "vanna_usd_per_vol_pt": vanna},
                       "nearest": {"label": near}, "max_pain": [{"expiration": "2026-10-20", "price": mp}]}}


class TestBiasScenarios(unittest.TestCase):
    def test_the_magnet_is_named_for_what_it_is(self):
        why = lambda L: next(f["why"] for f in compute(L, TUE_1100)["factors"] if f["name"] == "Magnet strike")
        self.assertTrue(why(levels()).startswith("the strike with the most gamma (all expirations), 20,100.00, is above the price"))
        far = dict(levels(ag=21000.0), max_positive={"price": 20100.0})         # absolute gamma beyond one expected move
        self.assertTrue(why(far).startswith("the largest +GEX strike, 20,100.00, is above the price"))

    def test_without_a_clear_regime_the_words_name_no_type_of_day_and_the_score_stays(self):
        """23 Dec 2026, 9:20 AM ET, NQ: the regime card said "no clear regime", this one "positive gamma ... (range day)"."""
        clear, un = compute(levels(), TUE_1100), compute(dict(levels(), regime="INDETERMINATE"), TUE_1100)
        why = lambda b: next(f["why"] for f in b["factors"] if f["name"] == "Gamma side")
        self.assertEqual(why(clear), "price is above zero gamma: positive gamma, modeled hedging leans against moves (range day)")
        self.assertEqual(why(un), "price is above zero gamma: the model names no clear regime, so the type of day is open")
        self.assertTrue(un["summary"].startswith("No clear regime. "))
        for k in ("score", "bias", "side", "target", "range", "day_type"):
            self.assertEqual(un[k], clear[k], k)
        for f in un["factors"]:
            self.assertNotRegex(f["why"], r"\bpts\b|expected moves")            # no distances from a delayed price

    def test_positive_gamma_magnet_above_is_bullish_range_day(self):
        b = compute(levels(), TUE_1100)
        self.assertEqual(b["side"], "positive")                        # (20000 - 19800) / 200 = 1.0 sigma above
        self.assertEqual(b["day_type"], "Range / mean reversion")
        self.assertEqual(b["bias"], "Bullish")
        # magnet (20100-20000)/(100) = 1 -> +1.0; charm +0.25; vanna +0.5 (IV eases, v>0); max pain +0.25
        self.assertAlmostEqual(b["score"], 1.0 + 0.25 + 0.5 + 0.25)
        self.assertEqual(b["confidence"], "High")
        self.assertEqual(b["target"], 20100.0)                         # settles on the magnet
        self.assertEqual(b["range"], [19860.0, 20140.0])               # +/-0.7 sigma; walls are outside it

    def test_negative_gamma_with_selling_is_bearish_trend_day(self):
        b = compute(levels(ref=19600.0, zg=19800.0, cw=19640.0, ag=19650.0, charm=-5e8, vanna=1e8, near="next 10-21"), TUE_1100)
        self.assertEqual(b["side"], "negative")                        # 1 sigma below zero gamma
        self.assertEqual(b["day_type"], "Trend / expansion")
        self.assertEqual(b["bias"], "Bearish")                         # magnet +0.25, charm -0.25, call wall -0.5, vanna (IV rises) -0.5
        self.assertAlmostEqual(b["target"], 19600.0 - 0.8 * 200)
        self.assertEqual(b["range"], [19600.0 - 240.0, 19600.0 + 160.0])

    def test_pivot_day_is_low_confidence_and_targets_zero_gamma(self):
        b = compute(levels(ref=19820.0, zg=19800.0, charm=0, vanna=0, mp=19820.0, ag=19830.0), TUE_1100)
        self.assertEqual((b["side"], b["bias"]), ("pivot", "Neutral"))
        self.assertEqual(b["confidence"], "Low")
        self.assertEqual(b["target"], 19800.0)
        self.assertIn("negative below it", b["summary"])

    def test_base_case_always_agrees_with_the_bias(self):
        # pivot day just above zero gamma, but put-wall support + a magnet above = bullish: path must not fall to ZG
        b = compute(levels(ref=19820.0, zg=19800.0, pw=19790.0, ag=19900.0, vanna=0, mp=19820.0), TUE_1100)
        self.assertEqual((b["side"], b["bias"]), ("pivot", "Bullish"))
        self.assertGreater(b["target"], 19820.0)
        # range day whose magnet sits above, outvoted by selling flows: bearish, so the target is below price
        b = compute(levels(ref=20000.0, zg=19800.0, cw=20040.0, ag=20030.0, charm=-5e8, vanna=-1e8, mp=19950.0), TUE_1100)
        self.assertEqual(b["bias"], "Bearish")
        self.assertLess(b["target"], 20000.0)
        for p in (b["path"][i][1] for i in range(1, len(b["path"]))):
            self.assertLessEqual(p, 20000.0)

    def test_charm_alone_never_makes_a_call(self):
        # index charm flow is a dealer buy almost every day; at full weight it made nearly every read Bullish
        b = compute(levels(ref=19600.0, zg=19700.0, ag=None, vanna=0, near="next 10-21"), TUE_1100)
        self.assertEqual(({f["name"]: f["score"] for f in b["factors"]}["Charm flow"], b["bias"]), (0.25, "Neutral"))

    def test_charm_is_context_only_from_21_dec_2026(self):
        # study bias v1 (rule D2): charm pointed up on 17 of 17 NQ and 16 of 17 ES sessions, a standing tilt
        mon = datetime(2026, 12, 21, 9, 29, tzinfo=NY)
        fri = datetime(2026, 12, 18, 9, 29, tzinfo=NY)
        for flow in (5e8, -5e8):
            new, old = (compute(levels(charm=flow), t) for t in (mon, fri))
            f_new = {f["name"]: f for f in new["factors"]}["Charm flow"]
            self.assertEqual(f_new["score"], 0.0)
            self.assertNotEqual(str(f_new["score"]), "-0.0")
            self.assertIn("not counted: it pointed up on 17 of 17", f_new["why"])
            self.assertEqual((f_new["lean"], {f["name"]: f for f in old["factors"]}["Charm flow"]["lean"]),
                             (1, 1) if flow > 0 else (-1, -1))
            self.assertEqual({f["name"]: f["score"] for f in old["factors"]}["Charm flow"], 0.25 if flow > 0 else -0.25)
            self.assertAlmostEqual(old["score"] - new["score"], 0.25 if flow > 0 else -0.25)
        self.assertEqual([charm_weight(date(2026, 12, d)) for d in (18, 20, 21, 22)], [0.25, 0.25, 0.0, 0.0])

    def test_charm_is_the_trade_to_the_close(self):
        """28 Dec 2026, in the afternoon: a purchase a day here, a sale to the close on Levels (made-up amounts)."""
        def read(**k):
            L = levels(charm=5e9)
            L["extras"]["greeks"].update(k)
            b = compute(L, datetime(2026, 12, 28, 14, 43, tzinfo=NY))
            f = next(f for f in b["factors"] if f["name"] == "Charm flow")
            return f["lean"], f["score"], f["why"].split(";")[0], b["score"]
        rate, sale, late = read(), read(charm_to_close_usd=-12e6), read(charm_to_close_usd=None)
        self.assertEqual(rate[:3], (1, 0.0, "time decay alone has modeled dealers buying about $5,000M of exposure a day"))      # an old snapshot
        self.assertEqual(sale[:3], (-1, 0.0, "time decay alone has modeled dealers selling about $12M of exposure by the close"))
        self.assertEqual(late[:3], (0, 0.0, "not in the last 15 minutes: a strike at the price decides it"))
        self.assertEqual(len({rate[3], sale[3], late[3]}), 1)

    def test_a_saturday_plan_uses_the_next_session_weight(self):
        # a plan read on Sat 19 Dec is for Mon 21 Dec's session: charm is context
        b = compute(levels(), datetime(2026, 12, 19, 16, 0, tzinfo=NY))
        self.assertEqual(b["session"]["open"][:10], "2026-12-21")
        self.assertEqual({f["name"]: f["score"] for f in b["factors"]}["Charm flow"], 0.0)

    def test_walls_close_by_count(self):
        b = compute(levels(ref=20260.0, zg=19800.0, cw=20300.0, ag=20100.0, charm=0, vanna=0), TUE_1100)
        names = {f["name"]: f["score"] for f in b["factors"]}
        self.assertEqual(names["Call wall overhead"], -0.5)            # 40 pts < 0.25 * 200

    def test_a_wall_price_went_through_gives_its_place_to_the_next_one(self):
        # from 4 Jan 2027 such a wall waits up to 15 minutes on the wrong side of price (gexsys/steady.py): the score goes on as if it had moved
        from tools.verify_bias import bias as recount
        was = {"since": "2026-10-20T14:55:00+00:00"}
        for L, wall in ((levels(cw=20020.0), 20020.0), (dict(levels(), call_wall={"price": 19990.0, "top": 20020.0, "crossed": was}), 19990.0),
                        (dict(levels(), call_wall={"price": 19990.0, "src_price": 19790.0, "top": 19820.0, "crossed": was}, mapping={"factor": 1.0, "offset": 200.1}, tick_size=0.25), 19990.0)):
            b = compute(L, TUE_1100)
            self.assertEqual([f["score"] for f in b["factors"] if f["name"] == "Call wall overhead"], [-0.5])
            self.assertEqual((b["range"][1], b["levels"]["Call wall"]), (20020.0, wall))
            self.assertAlmostEqual(recount(L, TUE_1100)["score"], b["score"])
        self.assertEqual(next(f["why"] for f in b["factors"] if f["name"] == "Call wall overhead"), "the next call wall 20,020.00 is right above the price")
        low = compute(dict(levels(), put_wall={"price": 20010.0, "top": 19980.0, "crossed": was}), TUE_1100)
        self.assertEqual([f["score"] for f in low["factors"] if f["name"] == "Put wall below"], [0.5])
        self.assertFalse([f for f in compute(levels(cw=19990.0), TUE_1100)["factors"] if f["name"] == "Call wall overhead"])

    def test_unavailable_or_missing_expected_move(self):
        self.assertIsNone(compute({"status": "UNAVAILABLE"}, TUE_1100))
        lv = levels()
        lv["extras"]["expected_move"] = {}
        self.assertIsNone(compute(lv, TUE_1100))


class TestPathAndSession(unittest.TestCase):
    def test_live_path_starts_now_and_ends_on_target(self):
        b = compute(levels(), TUE_1100)
        self.assertTrue(b["session"]["live"])
        self.assertEqual(b["session"]["start_minute"], 90)            # 11:00 is 90 minutes after the open
        self.assertEqual(b["path"][0], [90, 20000.0])
        self.assertEqual(b["path"][-1], [390, 20100.0])
        m, lo, hi = b["cone"][-1]
        self.assertAlmostEqual(hi - 20000.0, 200 * math.sqrt(300 / 390), places=1)   # sigma * sqrt(remaining / day)

    def test_in_the_session_the_cone_ends_where_todays_options_price_the_close(self):
        x = {"expiration": "2026-10-20", "one_sigma_points": 118.0, "one_sigma_points_fut": 120.0}
        b = compute(dict(levels(), expected_move=x), TUE_1100)
        self.assertEqual((b["cone_from"], b["cone"][0], b["cone"][-1]), ("0dte", [90, 20000.0, 20000.0], [390, 19880.0, 20120.0]))
        mid = next(c for c in b["cone"] if c[0] == 240)                              # half of the time left: sigma x sqrt(1/2)
        self.assertAlmostEqual(mid[2] - 20000.0, 120 / math.sqrt(2), places=1)
        self.assertEqual((b["target"], b["path"][-1]), (20100.0, [390, 20100.0]))    # inside the 120 points: as it was
        near = compute(dict(levels(), expected_move=dict(x, one_sigma_points_fut=60.0)), TUE_1100)
        self.assertEqual((near["target"], near["path"][-1], near["cone"][-1][2]), (20060.0, [390, 20060.0], 20060.0))   # never past it
        plain = compute(levels(), TUE_1100)
        self.assertEqual({k: v for k, v in b.items() if k not in ("cone", "cone_from")},      # nothing else of the Bias moves
                         {k: v for k, v in plain.items() if k not in ("cone", "cone_from")})
        # tomorrow's expiration, the backup's VIX-family vol, no figure, before the open: the day's expected move, as before
        early = datetime(2026, 10, 20, 9, 0, tzinfo=NY)
        for L, at in ((dict(levels(), expected_move=dict(x, expiration="2026-10-21")), TUE_1100),
                      (dict(levels(), expected_move=x, backup="an estimate"), TUE_1100),
                      (dict(levels(), expected_move={"expiration": "2026-10-20", "straddle_mid_points": 90.0}), TUE_1100),
                      (dict(levels(), expected_move=x), early)):
            got = compute(L, at)
            self.assertEqual((got["cone_from"], got["cone"]), ("daily", compute(levels(), at)["cone"]))

    def test_before_the_open_the_cone_is_the_cockpits_expected_range(self):
        """24 Dec 2026: Bias drew the range around the price, the Cockpit around the close."""
        L = levels()
        L["extras"]["expected_move"] = {"daily_points_fut": 200.0, "anchor_fut": 19990.0, "anchor": 19800.0, "anchor_label": "last close"}
        early = datetime(2026, 10, 20, 9, 0, tzinfo=NY)
        b, plain = compute(L, early), compute(levels(), early)
        self.assertEqual((b["cone_mid"], b["cone"][0][1:], b["cone"][-1][1:]), (19990.0, [19990.0, 19990.0], [19790.0, 20190.0]))
        self.assertEqual((b["path"], b["range"], b["score"]), (plain["path"], plain["range"], plain["score"]))    # only the cone moves
        self.assertEqual(plain["cone_mid"], 20000.0)                                 # no close in it: around the price, as before
        self.assertEqual(compute(L, TUE_1100)["cone"][0][1:], [20000.0, 20000.0])    # in the session: from the price

    def test_after_close_plans_next_session_from_the_open(self):
        o, c, start, live = session_window(datetime(2026, 10, 23, 18, 0, tzinfo=NY))   # Friday evening
        self.assertEqual((o.date().isoformat(), live, start), ("2026-10-26", False, o))
        b = compute(levels(), datetime(2026, 10, 23, 18, 0, tzinfo=NY))
        self.assertEqual(b["path"][0][0], 0)

    def test_early_close_session_is_shorter(self):
        o, c, _, _ = session_window(datetime(2026, 11, 27, 10, 0, tzinfo=NY))
        self.assertEqual((c - o).total_seconds() / 60, 210)            # 09:30 to 13:00


UP, FLAT = levels(charm=0, vanna=0, near="next", ag=20100.0), levels(charm=0, vanna=0, near="next", ag=20050.0)   # +1.0 and +0.5


class TestLean(unittest.TestCase):
    """In the session a new direction counts once it has lasted 15 minutes (23 Dec 2026: NQ's changed dozens of times)."""

    def walk(self, *steps):
        """steps: (minute after 11:00, levels). Returns the direction shown at each, as saved and read back."""
        prev, out = None, []
        for m, L in steps:
            t = TUE_1100 + timedelta(minutes=m)
            s = {**L, "asof": t.isoformat()}
            if kept := lean(s, t, prev):
                s["lean"] = kept
            b = compute(s, t)
            out.append((b["bias"], b["says"]))
            prev = json.loads(json.dumps(s))
        self.last = b
        return out

    def test_a_brief_change_never_shows(self):
        self.assertEqual(self.walk((0, UP), (1, FLAT), (5, FLAT), (6, UP), (14, FLAT), (20, UP)),
                         [("Bullish", "Bullish"), ("Bullish", "Neutral"), ("Bullish", "Neutral"), ("Bullish", "Bullish"),
                          ("Bullish", "Neutral"), ("Bullish", "Bullish")])

    def test_a_change_that_lasts_counts_after_15_minutes(self):
        self.assertEqual([b for b, _ in self.walk((0, UP), (1, FLAT), (15, FLAT), (16, FLAT))],
                         ["Bullish", "Bullish", "Bullish", "Neutral"])
        self.assertIsNone(self.last["says_since"])
        self.walk((0, UP), (1, FLAT), (15, FLAT))
        self.assertEqual((self.last["says_since"], self.last["confidence"]), ((TUE_1100 + timedelta(minutes=1)).isoformat(), "Low"))
        self.assertGreaterEqual(self.last["target"], self.last["ref"])           # the base case follows the direction shown

    def test_an_old_reading_or_another_session_holds_nothing(self):
        self.assertEqual(self.walk((0, UP), (121, FLAT))[-1], ("Neutral", "Neutral"))
        self.assertEqual(self.walk((0, UP), (24 * 60, FLAT))[-1], ("Neutral", "Neutral"))

    def test_the_plan_before_the_open_is_the_scores_own_direction(self):
        early = datetime(2026, 10, 20, 9, 29, tzinfo=NY)
        self.assertIsNone(lean(UP, early, None))
        held = dict(FLAT, lean={"bias": "Bullish", "session": "2026-10-20"})     # even with a direction saved beside it
        self.assertEqual(compute(held, early)["bias"], "Neutral")
        self.assertEqual(compute(held, TUE_1100)["bias"], "Bullish")

    def test_a_calculation_saves_the_direction_and_the_next_reads_it(self):
        from gexsys.config import make_provider
        from gexsys.pipeline import run_once
        from gexsys.service import SnapshotStore
        from tests.test_integration import synth_cfg
        with tempfile.TemporaryDirectory() as tmp:
            cfg, store = synth_cfg(tmp), SnapshotStore(tmp)
            one = run_once(cfg, make_provider(cfg), store)
            key = f"NQ-{one['summary']['provider']}"
            self.assertEqual(store.latest(key)["lean"], one["summary"]["lean"])
            self.assertEqual(one["bias"]["bias"], one["summary"]["lean"]["bias"])
            with mock.patch("gexsys.pipeline.bias_lean", wraps=lean) as seen:
                run_once(cfg, make_provider(cfg), store)
            self.assertEqual(seen.call_args.args[2]["lean"], one["summary"]["lean"])


if __name__ == "__main__":
    unittest.main()
