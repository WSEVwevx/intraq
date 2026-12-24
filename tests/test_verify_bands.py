"""tools/verify_bands.py: its recount (the verifier's, written from docs/METHODOLOGY.md 4f alone) agrees with
gexsys.bands.compute on a synthetic Tradier pass with every group on, and it catches a changed band. Tolerances are
the tool's, fixed before the first run: seed, counts and strike levels exact; ZG and flip relative 1e-6."""
import copy
import dataclasses
import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import numpy as np  # noqa: F401
except ImportError:                    # GitHub's test runner has no numpy: the bands are local only
    np = None
NEEDS_NP = unittest.skipIf(np is None, "numpy is not installed")

from gexsys import bands as B, engine, levels  # noqa: E402
from gexsys.extras import compute_extras  # noqa: E402
from gexsys.providers.common import merge_etf  # noqa: E402
from gexsys.providers.synthetic import make_chain  # noqa: E402
import test_bands as TB  # noqa: E402  (its OCC-file and snapshot helpers)
import verify_bands as V  # noqa: E402


def chain():
    """The synthetic SPX chain at 11:00 ET Tue 20 Oct 2026 on the Tradier path (IVs from the quotes, on the parity
    forward) with SPY options merged as the provider does (merge_etf: their IVs solved from their own quotes, ratio
    10), through the engine, the summary and the extras: a calculation the app could have made."""
    snap = make_chain("SPX", n_strikes=60)
    snap = dataclasses.replace(snap, contracts=[dataclasses.replace(c, iv=None) for c in snap.contracts])
    etf = make_chain("SPY", spot=snap.spot / 10.0, n_strikes=60)
    conv = merge_etf(snap.contracts, [dataclasses.replace(c, iv=None) for c in etf.contracts], 10.0, "SPX", 100.0,
                     etf_spot=snap.spot / 10.0, asof=snap.fetched_at, etf_q=0.013)
    snap = dataclasses.replace(snap, contracts=snap.contracts + conv, etf_ratio=10.0)
    cfg = engine.EngineConfig(recompute_greeks="always", forward_math=True)
    res = engine.compute(snap, cfg)
    sm = levels.summarize(res)
    sm["extras"] = compute_extras(snap, cfg, res)
    return snap, cfg, res, sm


def synthetic(tmp: Path):
    """chain(); OCC files for Thu 15, Fri 16 and Mon 19 Oct (two pairs, a weekend inside the second) with 5% more open
    interest each session, their cash-session prices, and two ETF ratios saved earlier that day (one after it)."""
    snap, cfg, res, sm = chain()
    occ, snaps = tmp / "occ_raw", tmp / "snapshots"
    sessions = (date(2026, 10, 15), date(2026, 10, 16), date(2026, 10, 19))
    for i, s in enumerate(sessions):
        nxt = s + timedelta(days=1)
        TB.occ_file(occ / f"{nxt:%Y%m%d}", "occ_SPX-%012d.txt.gz" % i, s, round(1000 * 1.05 ** i),
                    datetime(nxt.year, nxt.month, nxt.day, 1, 0, tzinfo=timezone.utc))
        TB.snapshot(snaps, "ES-OCCLSE", TB.et(s.year, s.month, s.day, 9, 45), ref_price=res.spot,
                    extras={"expected_move": {"daily_points": 0.01 * res.spot}})
    TB.snapshot(snaps, "ES-TRADIER", TB.et(2026, 10, 20, 9, 40), etf_ratio=10.02)
    TB.snapshot(snaps, "ES-TRADIER", TB.et(2026, 10, 20, 10, 20), etf_ratio=9.985)
    TB.snapshot(snaps, "ES-TRADIER", TB.et(2026, 10, 20, 11, 30), etf_ratio=9.5)      # after the pass: never read
    return snap, cfg, res, sm, occ, snaps


@NEEDS_NP
class Recount(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        snap, cfg, res, sm, occ, snaps = synthetic(Path(cls.tmp.name))
        oi = B.oi_history(occ, snaps, "ES", "SPX", res.asof)
        rr = B.ratio_range(snaps, "ES", "tradier", res.asof, snap.etf_ratio)
        cls.oi, cls.rr = oi, rr
        cls.claim = json.loads(json.dumps(B.compute(res, snap, cfg, sm, "ES", oi_hist=oi, ratio_range=rr)))
        inp = V.inputs("ES", res, snap, cfg, sm, {"occ_raw": str(occ), "price_snapshots": str(snaps),
                                                  "ratio_snapshots": str(snaps)})
        cls.inp = json.loads(json.dumps(dict(inp, chain="tradier")))       # as plain JSON, as the tool dumps it
        cls.mine = V.recount(copy.deepcopy(cls.inp))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_group_is_on(self):
        self.assertEqual(self.claim["status"], "ok")
        self.assertEqual([p["to"] for p in self.oi["pairs"]], ["2026-10-16", "2026-10-19"])
        self.assertEqual(self.rr, (9.985, 10.02, 2))
        g = self.claim["groups"]
        self.assertTrue(g["oi"]["on"] and g["iv"]["on"] and g["ratio"]["on"], g)
        self.assertGreater(g["iv"]["etf_quoted"], 0)

    def test_the_recount_matches_the_engine(self):
        self.assertEqual(V.compare(self.claim, self.mine), [])

    def test_a_ratio_group_off_on_both_sides_needs_no_numbers(self):
        # 22 Dec 2026, 12:10 AM ET: one ratio seen on the date, so nothing drawn; the row gave only the reason
        claim, mine = copy.deepcopy(self.claim), copy.deepcopy(self.mine)
        claim["groups"]["ratio"] = {"on": False, "why": "one ETF ratio seen on this ET date so far"}
        self.assertTrue(V.compare(claim, mine))                         # off against on is still a mismatch
        mine["groups"]["ratio"] = {"on": False, "why": "lo = hi", "lo": 10.0, "hi": 10.0, "now": 10.0, "snapshots": 1}
        self.assertEqual(V.compare(claim, mine), [])
        claim["groups"]["ratio"]["now"] = 9.0                           # a number the row does give is still compared
        self.assertTrue(V.compare(claim, mine))

    def test_a_held_wall_is_recounted_and_a_wrong_largest_strike_is_caught(self):
        with tempfile.TemporaryDirectory() as tmp:
            snap, cfg, res, sm, occ, snaps = synthetic(Path(tmp))
            top = sm["call_wall"]["price"]
            sm = {**sm, "call_wall": {**sm["call_wall"], "price": top + 50, "top": top}}
            claim = json.loads(json.dumps(B.compute(res, snap, cfg, sm, "ES", oi_hist=self.oi, ratio_range=self.rr)))
            inp = json.loads(json.dumps(dict(V.inputs("ES", res, snap, cfg, sm, {"occ_raw": str(occ), "price_snapshots": str(snaps),
                                                                                 "ratio_snapshots": str(snaps)}), chain="tradier")))
            self.assertEqual(claim["levels"]["CW"]["point"], top + 50)
            self.assertEqual(V.compare(claim, V.recount(copy.deepcopy(inp))), [])
            inp["largest"]["CW"] = top + 5
            self.assertTrue(any("CW.point(recomputed)" in p for p in V.compare(claim, V.recount(inp))))

    def test_a_changed_band_or_seed_is_caught(self):
        lvl = next(k for k, v in self.claim["levels"].items() if v.get("p10") is not None)
        bad = copy.deepcopy(self.claim)
        bad["levels"][lvl]["p10"] += 1.0
        self.assertTrue(any(lvl in p for p in V.compare(bad, self.mine)), V.compare(bad, self.mine))
        bad = copy.deepcopy(self.claim)
        bad["seed"] += 1
        self.assertTrue(V.compare(bad, self.mine))


@NEEDS_NP
class Ranking(unittest.TestCase):
    """The recount's ranking (4f: every strike takes part before any cap). 22 Dec 2026: a cap of 3 before the sums."""

    def test_a_cluster_whose_own_strike_is_fourth_can_be_ab1(self):
        from bands_recount import ranked
        k = np.array([7295.0, 7300.0, 7305.0, 7320.0, 7335.0, 7350.0])
        a = np.array([30.0, 80.0, 30.0, 90.0, 95.0, 100.0])
        # by hand: 7350, 7335, 7320 and 7300 are kept; 7295 and 7305 add to 7300: 80 + 30 + 30 = 140, the strongest
        self.assertEqual(ranked(k, a * 0, a, 7310.0, 10)["abs"], [7300.0, 7350.0, 7335.0])

    def test_the_same_order_as_the_app_on_random_strikes(self):
        from bands_recount import ranked
        rng = np.random.default_rng(22)
        for _ in range(300):
            k = np.arange(7000.0, 7600.0, 5.0)
            net, a = rng.normal(size=len(k)), rng.gamma(0.5, size=len(k))
            app = levels.ranked_levels({s: {"net": n, "abs": x} for s, n, x in zip(k, net, a)}, 7310.0,
                                       levels.RANK0_WINDOW, levels.RANK0_N)
            self.assertEqual(ranked(k, net, a, 7310.0, 10), {g: [x["price"] for x in v] for g, v in app.items()})


class Harness(unittest.TestCase):
    def test_no_row_and_no_saved_day_are_skips(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(V.check_live(Path(tmp), "NQ", 1, None), (0, 0, 1))
            self.assertEqual(V.check_replay(Path(tmp), "ES", "newest", "last", 1000, None), (0, 0, 1))
            self.assertEqual(V.main(["--root", tmp]), 0)

    def test_only_bands_v2_rows_are_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "bands" / "ES-tradier"
            d.mkdir(parents=True)
            rows = [{"version": "bands-v1", "status": "ok", "asof": "a"}, {"version": "bands-v2", "status": "ok", "asof": "b"},
                    {"version": "bands-v2", "status": "unavailable", "asof": "c"}, {"version": "bands-v2", "status": "ok", "asof": "d"}]
            (d / "20261221.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n", encoding="utf-8")
            self.assertEqual([r["asof"] for r in V.live_rows(Path(tmp), "ES", 5)], ["d", "b"])
            self.assertEqual([r["asof"] for r in V.live_rows(Path(tmp), "ES", 1)], ["d"])

    def test_the_provider_clock_gives_back_the_asof(self):
        t = datetime(2026, 12, 18, 18, 45, 13, 880891, tzinfo=timezone.utc)
        self.assertEqual(datetime.fromtimestamp(V._clock_at(t)(), timezone.utc), t)


class AHeldWall(unittest.TestCase):
    def test_a_pass_rebuilt_alone_is_compared_with_the_largest_strike(self):
        # the rebuild has no earlier pass to hold a wall from: every held wall was skipped as "made by older code"
        alone = {"call_wall": {"price": 27970.0}, "put_wall": {"price": 27360.0}}
        live = {"call_wall": {"price": 27770.0, "top": 27970.0}, "put_wall": {"price": 27360.0, "top": 27360.0}}
        self.assertNotEqual(V._levels_of(live), V._levels_of(alone))
        self.assertEqual(V._levels_of(V._largest(live)), V._levels_of(V._largest(alone)))
        self.assertEqual(live["call_wall"]["price"], 27770.0)


class ANightPass(unittest.TestCase):
    """NQ after the close: the recount prices the pass on the futures bar the app used, from the saved snapshot, never on
    one asked for later (22 Dec 2026: every NQ pass after the close was skipped as "made by older code")."""
    FWD = {"moved_at": "2026-12-23T05:21:00+00:00", "moved_futures": 27689.25, "moved_basis": 1.010721,
           "reference": 27689.25 / 1.010721, "reference_source": "NQH7 futures 27,689.25"}

    def test_the_saved_futures_bar_is_what_the_engine_gets(self):
        got = V._night_move(self.FWD)
        self.assertEqual((got["price"], got["futures"], got["basis"], got["interest"]), (self.FWD["reference"], 27689.25, 1.010721, 1.0))
        self.assertEqual(V._night_move(dict(self.FWD, moved_interest=0.9996))["interest"], 0.9996)
        self.assertEqual(got["time"], datetime(2026, 12, 23, 5, 21, tzinfo=timezone.utc))
        self.assertEqual(got["label"], "NQH7 futures 27,689.25")

    def test_a_pass_not_priced_on_the_futures_is_not_moved(self):
        for fwd in ({}, {"reference": 27000.0, "moved_at": None}, dict(self.FWD, moved_futures=None)):
            self.assertEqual(set(V._night_move(fwd)), {"why"})

    def test_yahoos_close_is_the_one_the_live_pass_had(self):
        # 23 Dec 2026, 5:02 PM ET: priced at Tradier's 27,836.27 instead of 27,865.04, so NQ was skipped every evening
        s = {"asof": "2026-12-23T22:02:25+00:00", "forward": {"quoted_price": 27865.043},
             "warnings": ["NDX outside cash hours: Yahoo's close 27,865.04 until Tradier posts its own"]}
        price, at = V._yahoo_close(s, "NDX")("NDX")
        self.assertEqual((price, at), (27865.043, datetime(2026, 12, 23, 21, 0, tzinfo=timezone.utc)))
        self.assertIsNone(V._yahoo_close(dict(s, warnings=[]), "NDX"))
        self.assertIsNone(V._yahoo_close(s, "SPX"))

    def test_a_saved_reference_that_is_not_its_futures_price_fails(self):
        with self.assertRaises(ValueError):
            V._night_move(dict(self.FWD, reference=27400.0))


if __name__ == "__main__":
    unittest.main()
