"""tools/verify_gauges.py: its own gauge arithmetic and formatting, and that it catches a page that disagrees."""
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import verify_gauges as V  # noqa: E402

S = {"call_total": 200.0, "put_total": -300.0, "gross": 1000.0, "net": -100.0,
     "by_dte_bucket": {"1DTE": {"abs": 250.0}, "2-7D": {"abs": 400.0}}}


class Recount(unittest.TestCase):
    def test_each_gauge_by_hand(self):
        e = V.expected(S, 27000.0, 27657.4)
        self.assertEqual(e["zg"], ("27,657 | price is below it", 0.0, ""))
        self.assertEqual(e["pc"], ("1.50", 0.75, "neg"))                       # |-300| / 200
        self.assertEqual(e["near"], ("25.0%", 0.25, "zg"))                     # the first bucket: 250 / 1000
        self.assertEqual(e["hedge"], ("-$0M", 0.1, "neg"))                     # $100: under half a million
        self.assertEqual(V.expected(dict(S, net=-1.004e8, gross=1e9), 1, 1)["hedge"], ("-$100M", 0.1004, "neg"))
        big = V.expected(dict(S, net=2.345e9, gross=1e10), 5.0, 5.0)
        self.assertEqual(big["hedge"], ("+$2.35B", 0.2345, "pos"))
        self.assertEqual(big["zg"][0], "5 | price is at it")
        self.assertEqual(V.expected(S, None, 5.0)["zg"][0], "5 | no price to compare")

    def test_missing_inputs_read_as_a_dash(self):
        e = V.expected({}, None, None)
        self.assertEqual({k: v[0] for k, v in e.items()}, {"zg": "- | unavailable", "pc": "-", "near": "-", "hedge": "-"})

    def test_rounding_is_the_browsers(self):
        self.assertEqual((V.fmt(1.005, 2), V.fmt(2.5, 0), V.fmt(1234567.891, 1)), ("1.01", "3", "1,234,567.9"))

    def test_price_and_zero_gamma_from_the_mapped_result(self):
        m = {"futures_equiv_of_ref": 110.0, "zero_gamma": {"price": 100.0}, "extras": {"expected_move": {"daily_points_fut": 20.0}}}
        self.assertEqual(V.price_and_zg(m), (110.0, 100.0))
        self.assertEqual(V.price_and_zg({"ref_price": 1.0}), (1.0, None))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class AgainstThePage(unittest.TestCase):
    W = [{"market": "NQ", "result": {"summary": S, "mapped": {"ref_price": 103.0, "zero_gamma": 100.0,
                                                               "extras": {"expected_move": {"daily_points": 2.0}}}}}]

    def test_the_page_agrees(self):
        self.assertEqual(V.check(self.W), [])

    def test_a_page_that_disagrees_is_caught(self):
        real = V.page_gauges

        def off(s, price, zg):
            g = real(s, price, zg)
            g[1]["text"] = "1.49"
            return g
        with mock.patch.object(V, "page_gauges", off):
            self.assertEqual(len(V.check(self.W)), 1)


if __name__ == "__main__":
    unittest.main()
