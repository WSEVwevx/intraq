"""Bias study v1 (gexpro/bias_study.py, studies/bias/v1.json): the counting code on sessions with known answers."""
import json
import unittest
from datetime import date

from gexpro import bias_study as B
from gexsys import marketcal


def snap(day="2026-12-01", asof="14:28:00", ref=20000.0, zg=19800.0, cw=20300.0, pw=19700.0, ag=20100.0, charm=5e8,
         vanna=1e8, em=200.0, near="0DTE", mp=20050.0, status="OK"):
    """An archived 9:30 AM ET snapshot in index points (asof in UTC)."""
    return {"status": status, "regime": "POSITIVE", "asof": f"{day}T{asof}+00:00", "ref_price": ref,
            "zero_gamma": {"price": zg}, "call_wall": {"price": cw}, "put_wall": {"price": pw},
            "abs_gamma": {"price": ag}, "max_positive": {"price": ag},
            "extras": {"expected_move": {"daily_points": em},
                       "greeks": {"charm_flow_usd_per_day": charm, "vanna_usd_per_vol_pt": vanna},
                       "nearest": {"label": near}, "max_pain": [{"expiration": day, "price": mp}]}}


def record(day="2026-12-01", market="NQ", bias="Bullish", ref=20000.0, em=200.0, o=20000.0, h=20150.0, l=19950.0,
           c=20100.0, status="graded"):
    return {"session": day, "market": market, "status": status, "plan": {"ref": ref, "em": em, "bias": bias},
            "outcome": {"open": o, "high": h, "low": l, "close": c}}


class Definition(unittest.TestCase):
    def test_the_constants_are_the_definition_text(self):
        d, sha = B.definition()
        self.assertEqual(len(sha), 64)
        self.assertEqual(d["version"], 1)
        self.assertTrue(d["written_before_any_result"])
        t = d["tests"]
        self.assertIn("10,000 permutations, seed 20261219", t["direction"])
        self.assertIn("8 rules x 2 markets = 16 tries; Sidak level 1 - 0.95^(1/16) = 0.003201", t["family"])
        self.assertIn("at least 10 calls", t["edge"])
        self.assertIn("p < 0.02532", t["day_type"])
        self.assertIn("at least 5 sessions on each side", t["day_type"])
        self.assertIn("10,000 resamples, seed 20261219", t["target"])
        self.assertIn("at least 80% of replayed sessions in both markets", d["decided_before_the_result"]["D2"])
        self.assertEqual((B.SEED, B.PERMS, B.BOOT, B.TRIES, B.MIN_CALLS, B.MIN_SIDE, B.TILT),
                         (20261219, 10_000, 10_000, 16, 10, 5, 0.80))
        self.assertAlmostEqual(B.ALPHA, 0.003201, places=6)
        self.assertAlmostEqual(B.DAY_ALPHA, 0.02532, places=5)
        self.assertEqual(list(d["rules"]), list(B.RULES))

    def test_registered_as_16_tries(self):
        tries = json.loads((B.ROOT / "studies" / "rules" / "tries.json").read_text(encoding="utf-8"))["tries"]
        mine = [t for t in tries if t["rule"] == "bias_study"]
        self.assertEqual([(t["version"], t["file"], t["grid_points"]) for t in mine], [(1, "studies/bias/v1.json", 16)])


class Statistics(unittest.TestCase):
    def test_binomial_by_hand(self):
        self.assertAlmostEqual(B.binom_p(15, 17), 2 * (136 + 17 + 1) / 2 ** 17)       # 0.00235: passes 0.003201
        self.assertAlmostEqual(B.binom_p(14, 17), 2 * (680 + 136 + 17 + 1) / 2 ** 17)  # 0.0127: does not
        self.assertAlmostEqual(B.binom_p(10, 10), 2 / 1024)
        self.assertEqual(B.binom_p(5, 10), 1.0)
        self.assertAlmostEqual(B.binom_p(2, 12), B.binom_p(10, 12))                    # two-sided: symmetric

    def test_hits_skip_no_call_and_flat_days(self):
        self.assertEqual(B._hits([1, -1, None, 1, 1], [1, 1, 1, None, 1]), (2, 3))

    def test_a_call_that_never_changes_carries_no_information(self):
        # charm says up every day: shuffling it changes nothing, so the permutation p is 1 whatever the hit rate
        self.assertEqual(B.perm_p([1] * 17, [1] * 11 + [-1] * 6, perms=500), 1.0)

    def test_perfect_calls_beat_the_shuffles(self):
        ups = [1, -1] * 8
        self.assertLess(B.perm_p(list(ups), ups, perms=2000), 0.01)

    def test_verdicts(self):
        rows = lambda cs, ups: [{"calls": {"R1_magnet": c}, "up": u} for c, u in zip(cs, ups)]
        ups = [1, -1] * 8
        self.assertEqual(B.rule_test(rows([1] * 9 + [None] * 7, ups), "R1_magnet")["verdict"], "too few (9)")
        right = B.rule_test(rows(ups, ups), "R1_magnet")
        self.assertEqual((right["hits"], right["calls"], right["verdict"]), (16, 16, "edge"))
        self.assertEqual(right["ci"][1], 1.0)
        wrong = B.rule_test(rows([-u for u in ups], ups), "R1_magnet")
        self.assertEqual((wrong["hits"], wrong["verdict"]), (0, "reliably wrong"))
        half = B.rule_test(rows([1] * 16, ups), "R1_magnet")
        self.assertEqual((half["hits"], half["verdict"], half["up_calls"]), (8, "no edge found", 16))

    def test_day_type(self):
        row = lambda side, rng: {"side": side, "high": 100.0 + rng, "low": 100.0, "em": 10.0}
        few = B.day_type([row("positive", 5)] * 4 + [row("negative", 15)] * 9)
        self.assertEqual(few["verdict"], "too few (positive 4, negative 9)")
        self.assertEqual((few["positive"]["mean_range_em"], few["negative"]["mean_range_em"]), (0.5, 1.5))
        calm = B.day_type([row("positive", 5 + i * 0.1) for i in range(6)] + [row("negative", 15 + i * 0.1) for i in range(6)])
        self.assertEqual(calm["verdict"], "positive-gamma days are calmer")
        self.assertAlmostEqual(calm["difference"], -1.0)
        same = B.day_type([row("positive", 10 + i) for i in range(6)] + [row("negative", 10 + i) for i in range(6)])
        self.assertEqual(same["verdict"], "no difference found")

    def test_expected_move_and_target(self):
        rows = [{"open": 100.0, "close": 105.0, "ref": 99.0, "em": 10.0, "target": 104.0},
                {"open": 100.0, "close": 115.0, "ref": 104.0, "em": 10.0, "target": 100.0}]
        cov = B.coverage(rows)
        # from the open: 5 and 15 points (one inside 10); from ref: 6 and 11 (one inside)
        self.assertEqual((cov["close_vs_open"]["k"], cov["close_vs_open"]["n"], cov["close_vs_ref"]["k"]), (1, 2, 1))
        t = B.target(rows)
        # (|105-104| - |105-100|)/10 = -0.4 ; (|115-100| - |115-100|)/10 = 0
        self.assertAlmostEqual(t["mean_em"], -0.2)
        self.assertLessEqual(t["ci"][0], -0.2)
        self.assertGreaterEqual(t["ci"][1], -0.2)

    def test_tilt_share(self):
        rows = [{"factors": {n: (1.0 if i < 9 else -1.0) if n == "Charm flow" else None for n in B.FACTORS}}
                for i in range(10)]
        t = B.tilt(rows)
        self.assertEqual((t["Charm flow"]["up"], t["Charm flow"]["down"], t["Charm flow"]["same_sign_share"]), (9, 1, 0.9))
        self.assertEqual(t["Vanna"]["present"], 0)


class Replay(unittest.TestCase):
    DAY = date(2026, 12, 1)

    def test_the_rules_read_the_replayed_factors(self):
        row, why = B.replay(record(), snap(), self.DAY)
        self.assertEqual(why, "")
        # positive gamma (1 sigma above zero gamma): magnet +1, charm +0.25, vanna +0.5, max pain +0.25 = 2.0 Bullish
        self.assertEqual(row["score"], 2.0)
        self.assertEqual(row["calls"], {"R0_bias": 1, "R1_magnet": 1, "R2_charm": 1, "R3_walls": None, "R4_vanna": 1,
                                        "R5_max_pain": 1, "R6_zero_gamma_side": 1, "R7_bias_without_tilts": 1})
        self.assertEqual((row["up"], row["up_ref"], row["roll_week"], row["early_close"]), (1, 1, False, False))

    def test_without_the_tilts(self):
        # a small magnet that only charm and vanna lift past the 0.75 threshold
        s = snap(ag=20030.0, mp=20000.0, near="next 1-7")         # positive gamma: magnet (30/100) = +0.3
        rec = record(bias="Bullish")                                # 0.3 + charm 0.25 + vanna 0.5 = 1.05
        row, _ = B.replay(rec, s, self.DAY)
        self.assertEqual((row["calls"]["R0_bias"], row["calls"]["R7_bias_without_tilts"]), (1, None))

    def test_walls_and_zero_gamma_side(self):
        s = snap(ref=19720.0, zg=19800.0, pw=19700.0, cw=20300.0, ag=None, charm=0, vanna=0, near="next 1-7")
        row, _ = B.replay(record(bias="Neutral"), s, self.DAY)
        self.assertEqual((row["calls"]["R3_walls"], row["calls"]["R6_zero_gamma_side"]), (1, -1))   # put wall +0.5

    def test_skips_say_why(self):
        self.assertEqual(B.replay(record(), None, self.DAY), (None, "no 9:30 AM ET snapshot in the archive"))
        late = snap(asof="14:30:00")                                # 9:30 AM ET itself is not before the open
        self.assertIn("is not before the open", B.replay(record(), late, self.DAY)[1])
        self.assertEqual(B.replay(record(), snap(status="UNAVAILABLE"), self.DAY)[1],
                         "the archive's 9:30 AM ET snapshot is unavailable")
        self.assertEqual(B.replay(dict(record(), outcome=None), snap(), self.DAY)[1], "no graded bar")

    def test_a_replay_that_differs_from_the_record_stops_the_study(self):
        with self.assertRaises(ValueError):
            B.replay(record(bias="Bearish"), snap(), self.DAY)

    def test_flags(self):
        d = date(2026, 11, 27)                                      # the day after Thanksgiving: 1:00 PM close
        row, _ = B.replay(record(day="2026-11-27"), snap(day="2026-11-27"), d)
        self.assertTrue(row["early_close"])
        d = date(2026, 12, 14)
        row, _ = B.replay(record(day="2026-12-14"), snap(day="2026-12-14"), d)
        self.assertEqual(row["roll_week"], marketcal.roll_week(d))
        self.assertTrue(row["roll_week"])


class Run(unittest.TestCase):
    def test_whole_run(self):
        days = [d for d in (date(2026, 11, 25) + __import__("datetime").timedelta(days=i) for i in range(30))
                if marketcal.is_trading_day(d)][:12]
        recs, snaps = [], {}
        for i, d in enumerate(days):
            for m in B.MARKETS:
                up = i % 3 != 0
                recs.append(record(day=d.isoformat(), market=m, c=20100.0 if up else 19900.0))
                snaps[(d.isoformat(), m)] = snap(day=d.isoformat())
        recs.append(record(day="2026-11-24", market="NQ"))           # before the series: not read
        recs.append(record(day="2026-12-21", market="NQ"))           # after v1's sessions: not read
        recs.append(record(day=days[0].isoformat(), market="NQ", status="missed"))
        res = B.run(recs, snaps)
        nq = res["markets"]["NQ"]
        self.assertEqual((nq["sessions"], nq["up_days"], nq["down_days"]), (12, 8, 4))
        self.assertEqual((nq["rules"]["R0_bias"]["hits"], nq["rules"]["R0_bias"]["calls"]), (8, 12))
        self.assertEqual(nq["rules"]["R2_charm"]["p_permutation"], 1.0)
        self.assertIn("Charm flow", res["standing_tilts"])
        self.assertIn("Magnet strike", res["standing_tilts"])        # the same magnet every day: a tilt here too
        self.assertEqual(res["nq_es_same_direction"], {"days": 12, "same": 12})
        self.assertEqual(res["skipped"], [])
        self.assertEqual(B.days_read(res), [d.isoformat() for d in days])
        self.assertEqual(res["definition_sha256"], B.definition()[1])

    def test_a_missing_snapshot_is_named(self):
        res = B.run([record(day="2026-12-02")], {})
        self.assertEqual(res["skipped"], ["2026-12-02 NQ: no 9:30 AM ET snapshot in the archive"])
        self.assertEqual(res["markets"]["NQ"]["sessions"], 0)


if __name__ == "__main__":
    unittest.main()
