"""The CFTC rank in words never contradicts the sign of the position (23 Dec 2026: a net short read "very long")."""
import unittest

from feeds.positioning import label


class Words(unittest.TestCase):
    def test_a_short_is_never_long_and_a_long_is_never_short(self):
        for rank in range(0, 101):
            self.assertNotIn("long", label(rank, -176284))
            self.assertNotIn("short", label(rank, 41000))

    def test_the_words(self):
        self.assertEqual([label(r, -5) for r in (99, 75, 50, 20, 5)],
                         ["much less short than usual", "less short than usual", "normal range", "shorter than usual", "very short for them"])
        self.assertEqual([label(r, 5) for r in (99, 75, 50, 20, 5)],
                         ["very long for them", "longer than usual", "normal range", "less long than usual", "much less long than usual"])


if __name__ == "__main__":
    unittest.main()
