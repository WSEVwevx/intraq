"""The second count of the Edge tests (tools/verify_edge.py) agrees with the app on made-up sessions, and notices a mistake planted in
the app's code. A recount that never says no proves nothing."""
import contextlib
import io
import unittest
from datetime import timedelta
from unittest import mock

from gexpro import reaction_lab as L
from gexpro import splits as S
from tools import verify_edge as V
from trackrecord import joined

MADE, FILES = None, None
JUDGE, LEVELS, POOLED, OPEX = L.classify, L.session_levels, L.pooled, S.opex_label


def setUpModule():
    global MADE, FILES
    MADE = V.made_up(44, 5)
    FILES = joined.join_files(MADE[0])[0]


def differences() -> list[str]:
    """Both sides on the made-up sessions, with fewer draws and resamples than the app takes."""
    with mock.patch.object(L, "DRAWS", 150), contextlib.redirect_stdout(io.StringIO()):
        return V.compare(MADE[0], FILES, *MADE[1:], 300, 300, 600, "made up", "2025-01-01")[0]


def came_back(level, s, rules):
    """A minute that closes beyond the level and also came back from it, taken for a reject."""
    r = JUDGE(level, s, rules)
    if r.get("outcome") == "break" and r["minutes_to_resolution"]:
        b, back = next(b for b in s["bars"] if b[0] == r["minute"] + r["minutes_to_resolution"]), rules["k"] * L.tol_of(s, rules)
        if (b[2] <= level - back) if level > s["open"] else (b[1] >= level + back):
            return dict(r, outcome="reject")
    return r


def unmatched(real, drawn, reps, seed):
    """All levels together against the random ones as they were drawn, not kind by kind."""
    out, x = POOLED(real, drawn, reps, seed), L.rate(drawn)
    return dict(out, random=x, difference=out["reject"] - x)


class TheSecondCount(unittest.TestCase):
    def test_both_sides_agree(self):
        self.assertEqual(differences(), [])

    def test_a_planted_mistake_is_noticed(self):
        for what, (module, name, wrong) in {
            "a minute that broke the level and came back is a reject": (L, "classify", came_back),
            "a level passed overnight is judged": (L, "classify", lambda x, s, r: JUDGE(x, dict(s, prev_close=s["prev_close"] and s["open"]), r)),
            "two levels on one spot both count": (L, "session_levels", lambda *a, **k: [{x: y for x, y in r.items() if x != "dependent"} for r in LEVELS(*a, **k)]),
            "random levels not matched by kind": (L, "pooled", unmatched),
            "the week after the expiry": (S, "opex_label", lambda d: OPEX(d - timedelta(days=7))),
        }.items():
            with self.subTest(what), mock.patch.object(module, name, wrong):
                self.assertNotEqual(differences(), [])


class ItsOwnStatistics(unittest.TestCase):
    def test_against_the_textbook(self):
        self.assertAlmostEqual(V.student(0.975, 9), 2.2622, 4)                     # Student's t, table values
        self.assertAlmostEqual(V.student(0.975, 43), 2.0167, 4)
        self.assertAlmostEqual(V.binomial_tails(2, 10, 0.5), 56 / 1024, 9)         # 1 + 10 + 45 of 1024
        # Benjamini and Hochberg (1995), their example: 15 p-values, 4 hold at 5%
        ps = [.0001, .0004, .0019, .0095, .0201, .0278, .0298, .0344, .0459, .3240, .4262, .5719, .6528, .7590, 1.0]
        self.assertEqual(V.benjamini_hochberg(dict(enumerate(ps)), 0.05), {0, 1, 2, 3})
        self.assertEqual(S.bh({str(i): p for i, p in enumerate(ps)}, 0.05), {"0", "1", "2", "3"})


if __name__ == "__main__":
    unittest.main()
