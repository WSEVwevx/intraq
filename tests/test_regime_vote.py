"""The regime vote (gexsys/regime.py, studies/regime_vote/v1.json) on hand-worked sums."""
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

from gexsys import regime
from gexsys.models import OptionType
from tools import verify_tradier

NOW = datetime(2026, 12, 23, 18, 0, tzinfo=timezone.utc)
DEFN = json.loads((Path(__file__).resolve().parents[1] / "studies" / "regime_vote" / "v1.json").read_text(encoding="utf-8"))


def sums(c, p, later=None, index=None):
    return {"all": [c, p], "no_same_day": list(later or (c, p)), "index_only": list(index or (c, p))}


def label(engine, s, before=None):
    v = regime.decide(engine, s, before)
    return v["label"], v["why"]


class Decide(unittest.TestCase):
    def test_a_side_needs_a_quarter_of_the_bigger_side_to_spare(self):
        self.assertEqual(label("POSITIVE", sums(100, 75)), ("POSITIVE", None))              # strength exactly 25%
        self.assertEqual(label("POSITIVE", sums(100, 76)), ("INDETERMINATE", "weak"))
        self.assertEqual(label("NEGATIVE", sums(75, 100)), ("NEGATIVE", None))

    def test_a_named_side_stays_until_15_percent(self):
        self.assertEqual(label("POSITIVE", sums(100, 85), "POSITIVE"), ("POSITIVE", None))
        self.assertEqual(label("POSITIVE", sums(100, 86), "POSITIVE"), ("INDETERMINATE", "weak"))
        self.assertEqual(label("NEGATIVE", sums(85, 100), "POSITIVE"), ("INDETERMINATE", "weak"))    # the other side starts over

    def test_every_guess_must_agree(self):
        self.assertEqual(label("POSITIVE", sums(100, 50, later=(40, 45))), ("INDETERMINATE", "no_same_day"))
        self.assertEqual(label("POSITIVE", sums(100, 50, index=(20, 30))), ("INDETERMINATE", "index_only"))
        self.assertEqual(label("NEGATIVE", sums(50, 100, later=(45, 40))), ("INDETERMINATE", "no_same_day"))

    def test_an_empty_guess_is_no_vote(self):
        self.assertEqual(label("POSITIVE", sums(100, 50, index=(0, 0))), ("POSITIVE", None))

    def test_the_engine_s_own_no_stays_no(self):
        self.assertEqual(label("INDETERMINATE", sums(100, 50), "POSITIVE"), ("INDETERMINATE", "balanced"))

    def test_the_lines_are_the_definition_s(self):
        self.assertIn("at least 25%", " ".join(DEFN["rule"]))
        self.assertEqual((regime.LESS, regime.STAY, regime.VERSION), (0.25, 0.15, f"{DEFN['definition']} v{DEFN['version']}"))


class Summary(unittest.TestCase):
    def row(self, call, exposure, days, etf=False):
        return NS(contract=NS(option_type=OptionType.CALL if call else OptionType.PUT, expiration=NOW + timedelta(days=days, hours=3),
                              group_strike=7400.0 if etf else None), exposure=exposure)

    def test_the_sums_leave_out_what_each_guess_leaves_out(self):
        rows = [self.row(True, 5.0, 0), self.row(True, 7.0, 1), self.row(False, -3.0, 1), self.row(False, -2.0, 2, etf=True)]
        self.assertEqual(regime.sums(rows, NOW), {"all": [12.0, 5.0], "no_same_day": [7.0, 5.0], "index_only": [12.0, 3.0]})

    def test_the_label_becomes_the_reading_s_and_the_engine_s_is_kept(self):
        s = {"regime": "POSITIVE"}
        regime.apply(s, [self.row(True, 10.0, 1), self.row(False, -9.0, 1)], NOW, None)
        self.assertEqual((s["regime"], s["regime_vote"]["engine"], s["regime_vote"]["bigger"]), ("INDETERMINATE", "POSITIVE", "calls"))
        self.assertAlmostEqual(s["regime_vote"]["strength"], 0.1)

    def test_only_a_recent_reading_of_this_rule_counts_as_named_before(self):
        prev = {"asof": (NOW - timedelta(hours=2)).isoformat(), "regime_vote": {"version": regime.VERSION, "label": "POSITIVE"}}
        self.assertEqual(regime.named_before(prev, NOW), "POSITIVE")
        self.assertIsNone(regime.named_before(prev, NOW + timedelta(seconds=1)))
        self.assertIsNone(regime.named_before({**prev, "regime_vote": {"version": "old", "label": "POSITIVE"}}, NOW))
        self.assertIsNone(regime.named_before(None, NOW))

    def test_an_unavailable_reading_is_left_alone(self):
        s = {"regime": "UNAVAILABLE"}
        regime.apply(s, [], NOW, None)
        self.assertEqual(s, {"regime": "UNAVAILABLE"})


class Recount(unittest.TestCase):
    """tools/verify_tradier.py applies the definition with its own code: the two must agree on every kind of case."""
    def test_the_same_answer_on_a_grid(self):
        for c in range(40, 161, 8):
            for later in ((c, 100), (90, 100), (100, 90)):
                for index in ((c, 100), (90, 100), (100, 90)):
                    s = sums(c, 100, later, index)
                    eng = "INDETERMINATE" if abs(c - 100) < 0.05 * (c + 100) else "POSITIVE" if c > 100 else "NEGATIVE"
                    may, weak = verify_tradier.regime_of({"vote": {k: tuple(v) for k, v in s.items()}, "ref": 7400.0, "zero_gamma": 7000.0})
                    for before in (None, "POSITIVE", "NEGATIVE"):
                        v = regime.decide(eng, s, before)
                        self.assertIn(v["label"], may, (c, later, index, before))
                        self.assertAlmostEqual(v["strength"], weak)


if __name__ == "__main__":
    unittest.main()
