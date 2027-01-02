"""tools/verify_heatmap.py: the Heatmap's columns against the snapshots they come from (upgrade plan 3.2)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import verify_heatmap as V  # noqa: E402

T = 1797225680                                   # 2026-12-14 05:21:20 UTC


# made-up levels
def snap(chain="tradier", zg=20110.5, base=19000, live=False, cloud=False):
    return {"asof": "2026-12-14T05:21:20.372996+00:00", "chain": chain, "status": "OK",
            "heat": {"base": base, "w": 50, "v": [1.0, -2.0, 3.0]}, "zero_gamma": {"price": zg},
            "call_wall": {"price": 20400.0}, "put_wall": 19850.0, "futures_map": {"factor": 1.002, "offset": 0.0},
            "forward": {"options_live": live}, **({"capture": "cloud"} if cloud else {})}


def col(**kw):
    c = {"t": T, "base": 19000, "w": 50, "v": [1.0, -2.0, 3.0], "zg": 20110.5, "cw": 20400.0, "pw": 19850.0,
         "f": 1.002, "o": 0.0, "held": True, "src": "this PC: Tradier full chain"}
    c.update(kw)
    return c


class Columns(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        for folder, s in (("NQ-TRADIER", snap()), ("NQ-OCCLSE", snap(chain="occ+lse", zg=20075.0, base=18900))):
            d = root / "snapshots" / folder / "20261214"
            d.mkdir(parents=True)
            (d / "052120_372996.json").write_text(json.dumps(s), encoding="utf-8")
        self.snaps = V.snapshots(root, "NQ")

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_column_matches_its_own_snapshot_when_two_sources_saved_in_one_second(self):
        self.assertEqual(len(self.snaps[T]), 2)
        problems, n = V.check({"columns": [col()]}, self.snaps)
        self.assertEqual((problems, n["checked"]), ([], 1))

    def test_a_changed_level_a_later_mapping_or_a_wrong_flag_is_a_mismatch(self):
        for bad, word in ((col(zg=20110.75), "zg"), (col(f=1.0021), "mapping"), (col(held=False), "held"),
                          (col(src=V.CLOUD), "cloud capture"), (col(v=[1.0, -2.0, 3.5]), "values differ")):
            problems, _ = V.check({"columns": [bad]}, self.snaps)
            self.assertEqual(len(problems), 1, bad)
            self.assertIn(word, problems[0])

    def test_the_strikes_are_the_snapshots_own_and_in_order(self):
        s = snap()
        s["heat"].update(k=[20400, 20450.5], g=[3.0, -2.0])
        ok = lambda **kw: V.diff(col(**{"k": [20400, 20450.5], "g": [3.0, -2.0], **kw}), s)
        self.assertEqual(ok(), [])
        self.assertEqual(ok(g=[3.0, -2.1]), ["g 2 != 2 (values differ)"])
        self.assertEqual(V.diff(col(), s), ["k 0 != 2", "g 0 != 2"])                    # saved, and the page left them out
        s["heat"].update(k=[20450.5, 20400])
        self.assertIn("not in order", ok(k=[20450.5, 20400])[0])

    def test_the_page_says_the_snapshots_own_row_rule(self):
        s = snap()
        self.assertEqual(V.diff(col(half="up"), s), ["half up != None"])
        s["heat"]["half"] = "up"
        self.assertEqual((V.diff(col(half="up"), s), V.diff(col(), s)), ([], ["half None != up"]))

    def test_a_saved_calculation_the_page_leaves_out_is_a_mismatch(self):
        """24 Dec 2026: thinning dropped the night's, and the backup stood in where Tradier had been saved."""
        s = dict(snap(), provider="TRADIER")
        snaps = {T: [s], T + 1800: [s], T + 3600: [s], T + 3000: [dict(s, status="UNAVAILABLE")]}
        self.assertEqual(V.holes([col(), col(t=T + 1500), col(t=T + 3600)], snaps), [])
        out = V.holes([col(), col(t=T + 3600)], snaps)
        self.assertEqual((len(out), "no column within 15 minutes" in out[0]), (1, True))
        out = V.holes([col(), col(t=T + 2100, backup=True), col(t=T + 3600)], snaps)
        self.assertEqual((len(out), "Tradier's was saved within 10 minutes" in out[0]), (1, True))

    def test_a_backup_left_out_at_night_is_none_and_one_left_out_in_the_session_is(self):
        """28 Dec 2026: at night a backup stands in only where nothing was saved within 65 minutes."""
        own, other = dict(snap(), provider="TRADIER"), dict(snap(), provider="OCC")
        cols = lambda t: [col(t=t), col(t=t + 4 * 1800)]
        for t, n in ((T, 0), (T + 10 * 3600, 1)):                                       # 12:21 AM and 10:21 AM ET on a Monday
            out = V.holes(cols(t), {t: [own], t + 1800: [other], t + 4 * 1800: [own]})
            self.assertEqual(len(out), n, out)
        self.assertEqual(len(V.holes(cols(T), {T: [own], T + 1800: [own], T + 4 * 1800: [own]})), 1)      # Tradier's own, never

    def test_one_saved_in_the_expiring_contracts_prices_stands_in_the_charts(self):
        """11 to 18 Dec 2026, December's prices beside March's candles: the page's ratio grown back is right, the saved one is not."""
        s, now = snap(), (1.0096, T + 14 * 86400, .007)
        s["futures_map"].update(futures_ref_mode="carry-model fair value for NQZ6 (r 4.00%, dividend 0.70%)")
        self.assertEqual(V.diff(col(f=1.0096 * 1.001267), s, True, now), [])                # 14 days of 3.3%
        self.assertIn("saved in the expiring contract's prices", V.diff(col(), s, True, now)[0])
        self.assertEqual([V.expiring(dict(s, asof=f"2026-12-{x}+00:00")) for x in ("09T21:59:00", "09T22:00:00")], [False, True])
        s["futures_map"].update(futures_ref_mode="carry-model fair value for NQH7 (r 4.00%, dividend 0.70%)")
        self.assertEqual(V.diff(col(), s, True, now), [])

    def test_hosted_columns_are_counted_apart_and_an_app_without_mappings_is_said(self):
        old = {k: v for k, v in col().items() if k not in ("f", "o")}
        problems, n = V.check({"columns": [old, col(t=T + 60, src=V.HOSTED, f=1.1)]}, self.snaps)
        self.assertEqual((problems, n["hosted"], n["mapping"]), ([], 1, False))

    def test_held_follows_the_options_live_key_whenever_it_is_present(self):
        s = dict(snap(), forward={"options_live": None, "reference_source": "quoted price (the market is closed)"})
        self.assertFalse(V.expected(s)["held"])                  # gexsys/heatmap.held: the key wins, even when null
        self.assertTrue(V.expected(dict(snap(), forward={"reference_source": "quoted price (the market is closed)"}))["held"])

    def test_an_error_answer_is_a_failure_not_a_skip(self):
        import urllib.error
        from unittest import mock
        err = urllib.error.HTTPError("http://x/api/heatmap", 500, "boom", {}, None)
        with mock.patch.object(V, "fetch", side_effect=err):
            self.assertEqual(V.main(["--market", "NQ", "--root", self.tmp.name]), 1)
        with mock.patch.object(V, "fetch", side_effect=ConnectionRefusedError("refused")):
            self.assertEqual(V.main(["--market", "NQ", "--root", self.tmp.name]), 0)

    def test_a_column_with_no_snapshot_or_out_of_order_is_reported(self):
        problems, _ = V.check({"columns": [col(t=T + 5), col()]}, self.snaps)
        self.assertEqual(len(problems), 2)
        self.assertIn("time order", problems[0])
        self.assertIn("no snapshot", problems[1])


if __name__ == "__main__":
    unittest.main()
