"""Level odds: which of two levels is reached first, or neither by the close (gexsys/quant/odds.py first_hit)."""
import math
import unittest

from gexsys.quant import odds


class First(unittest.TestCase):
    def test_first_hit_against_a_walk_on_a_grid(self):
        """29 Dec 2026, minutes before the close: two levels out of reach read about even chances, those of a session without an end."""
        from tools.first_walk import my_first
        for S, L, U, s in ((100, 99.2, 101, 0.004), (100, 99, 101.5, 0.01), (100, 99, 101.5, 0.0124), (100, 99, 101.5, 0.0126), (100, 98, 100.4, 0.03), (100, 95, 110, 0.2)):
            got, want = odds.first_hit(S, L, U, s), my_first(S, L, U, s)
            for k, w in zip(("p_lower", "p_upper", "p_neither"), want):
                self.assertAlmostEqual(got[k], w, delta=5e-4, msg=(S, L, U, s, k))

    def test_first_hits_three_parts_hold_together_at_any_time_left(self):
        for L, U in ((99, 100.5), (99.999, 104), (60, 170), (99.99, 100.01)):
            was = 1.0
            for i in range(-240, 41):                                # from 1e-6 to 2.5 times the price
                s = 10 ** (i / 40)
                f = odds.first_hit(100, L, U, s)
                self.assertAlmostEqual(sum(f.values()), 1.0, places=12)
                self.assertTrue(0 <= f["p_lower"] <= odds.touch(100, L, s) and 0 <= f["p_upper"] <= odds.touch(100, U, s), (L, U, s, f))
                self.assertLessEqual(f["p_neither"], was + 1e-12)     # more time, less of neither: also where the two series meet
                was = f["p_neither"]
        self.assertEqual(odds.first_hit(100, 99, 101, 1e-6), {"p_lower": 0.0, "p_upper": 0.0, "p_neither": 1.0})
        self.assertAlmostEqual(odds.first_hit(100, 99, 104, 3)["p_upper"], 0.2, places=9)      # no end in sight: the martingale's ratio
        near, far = (odds.first_hit(100, 98, 103, (math.log(103 / 98) / 2) * x) for x in (1, 1 + 1e-12))      # the images, then the sines
        for k in near:
            self.assertAlmostEqual(near[k], far[k], places=11)
        for bad in ((100, 101, 140, .01), (100, 90, 99, .01), (100, 90, 110, 0), (100, 90, 110, math.nan), (100, 0, 110, .01)):
            self.assertIsNone(odds.first_hit(*bad))


if __name__ == "__main__":
    unittest.main()
