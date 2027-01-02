"""The second count of the Edge tests (tools/verify_edge.py) agrees with the app on made-up sessions, and notices a mistake planted in
the app's code. A recount that never says no proves nothing."""
import contextlib
import io
import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from gexpro import reaction_lab as L
from gexpro import splits as S
from tools import verify_edge as V
from trackrecord import joined, score, tradier_series

MADE, FILES = None, None
JUDGE, LEVELS, POOLED, OPEX = L.classify, L.session_levels, L.pooled, S.opex_label


def setUpModule():
    global MADE, FILES
    MADE = V.made_up(44, 5)
    FILES = joined.join_files(MADE[0])[0]


def differences(records=None) -> list[str]:
    """Both sides on the made-up sessions, with fewer draws and resamples than the app takes."""
    files = joined.join_files(records)[0] if records else FILES
    with mock.patch.object(L, "DRAWS", 150), contextlib.redirect_stdout(io.StringIO()):
        return V.compare(records or MADE[0], files, *MADE[1:], 300, 300, 600, "made up", "2025-01-01")[0]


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


    def test_a_plan_and_its_bars_on_two_contracts_are_named(self):
        """14 to 18 Dec 2026: the plan's ratio was the December contract's, the saved bars were March's, 0.9% apart."""
        records = {rec: dict(files) for rec, files in MADE[0].items()}
        rec, name = next((r, n) for r, files in records.items() for n in files if n.startswith("sessions/") and f"minutes/{n[9:]}" in files)
        s = json.loads(records[rec][name])
        s["plan"]["ratio"] *= 1.009
        records[rec][name] = json.dumps(s).encode()
        self.assertEqual([x[:13] for x in differences(records)], [f"{s['session']} {s['market']}"])


class TwoChains(unittest.TestCase):
    def test_the_range_lies_around_the_last_close_as_in_the_grade(self):
        # 31 Dec 2026: the check was red because it still measured from the plan's 9:20 price (made-up prices)
        defn, bar = tradier_series.definition()[0], {"open": 99.0, "high": 102.0, "low": 98.5, "close": 101.5, "source": "x"}
        with tempfile.TemporaryDirectory() as tmp:
            pairs = []
            for day, (ours, est) in {"2026-12-28": (100.0, None), "2026-12-29": (100.5, 100.0)}.items():
                both = []
                for folder, anchor in (("trackrecord-tradier", ours), ("trackrecord-occ-public", est)):
                    plan = {"ref": 98.0, "em": 2.0, **({"em_anchor": anchor} if anchor else {})}
                    both.append(score.grade(plan, bar))
                    at = Path(tmp) / folder / "sessions"
                    at.mkdir(parents=True, exist_ok=True)
                    (at / f"{day}_NQ.json").write_text(json.dumps({"session": day, "market": "NQ", "status": "graded", "plan": plan, "outcome": both[-1]}), encoding="utf-8")
                pairs.append((day, *both))
            app, bad = tradier_series.paired_stats(pairs, defn, lambda d: False), []
            with contextlib.redirect_stdout(io.StringIO()):
                V.chains_against(Path(tmp), app, bad, 300)
            self.assertEqual((bad, app["rates"]["tradier"]["em_close"], app["rates"]["occ"]["em_close"]), ([], 1.0, 0.5))


class QuietGroups(unittest.TestCase):
    def test_a_group_without_a_touch_is_unavailable_on_both_sides(self):
        """The app shows "unavailable" for it; the recount called that a difference (26 Dec 2026)."""
        days = [V.Day(f"2025-01-{i + 1:02d}" if i < 28 else f"2025-02-{i - 27:02d}", "NQ", 0, 1, None, [], {}) for i in range(44)]
        label = {(d.day, "NQ"): {"regime": "POSITIVE" if i % 2 else "NEGATIVE"} for i, d in enumerate(days)}
        def bad(touching, status):
            real = {("NQ", "CW"): [(d.day, False, ("touch", "above", 1, "reject", 1)) for d in days if touching(label[(d.day, "NQ")]["regime"])]}
            drawn = [{"cat": "touch", "session": d.day, "market": "NQ", "outcome": "break"} for d in days]
            t = {"id": "regime:NQ", "split": "regime", "market": "NQ", "status": status, "p_value": None, "unavailable": {},
                 "groups": {g: {"sessions": 22, "difference": 1.0} for g in ("POSITIVE", "NEGATIVE")}}
            out = []
            with mock.patch.object(V, "groups_of", lambda d, *a: label[(d.day, "NQ")]), contextlib.redirect_stdout(io.StringIO()):
                V.days_against(days, real, drawn, {"tests": [t], "survivors": []}, label, {}, {}, {}, out, 3000, 3000)
            return out
        self.assertEqual(bad(lambda g: g == "POSITIVE", "unavailable"), [])
        self.assertEqual(len(bad(lambda g: g == "POSITIVE", "tested")), 1)
        self.assertEqual(len(bad(lambda g: True, "unavailable")), 1)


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
