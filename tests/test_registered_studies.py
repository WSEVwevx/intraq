"""The definitions written on 23 Dec 2026 before their sessions: complete, on days not yet seen, and naming one pass mark."""
import json
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "studies"
NAMES = ("regime_half_hour", "first_expiry_levels")


class Registered(unittest.TestCase):
    def test_each_is_complete_and_starts_after_it_was_written(self):
        for n in NAMES:
            d = json.loads((ROOT / n / "v1.json").read_text(encoding="utf-8"))
            with self.subTest(n):
                self.assertEqual((d["study"], d["version"]), (n, 1))
                for k in ("question", "sessions", "baseline", "test", "minimum", "limits"):
                    self.assertTrue(d[k])
                start = date.fromisoformat(d["sessions"].split("from ")[1][:10])
                self.assertGreater(start, date.fromisoformat(d["written"][:10]))

    def test_one_family_one_pass_mark(self):
        t = [json.loads((ROOT / n / "v1.json").read_text(encoding="utf-8"))["test"] for n in NAMES]
        self.assertEqual({x["pass"] for x in t}, {"p < 0.0125 in a market"})
        self.assertAlmostEqual(0.05 / (2 * len(NAMES)), 0.0125)


if __name__ == "__main__":
    unittest.main()
