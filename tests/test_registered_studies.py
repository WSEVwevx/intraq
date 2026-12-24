"""The definitions written on 23 Dec 2026 before their sessions: complete, on days not yet seen, and naming one pass mark."""
import json
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "studies"
NAMES = ("regime_half_hour", "first_expiry_levels")


class NewVersions(unittest.TestCase):
    def test_v2_changes_the_futures_ratio_and_nothing_else(self):
        for a, b, keys in ((ROOT / "first_expiry_levels" / "v1.json", ROOT / "first_expiry_levels" / "v2.json", {"version", "written", "why_v2", "mapping"}),
                           (ROOT / "level_reaction" / "pooled_v1.json", ROOT / "level_reaction" / "pooled_v2.json", {"version", "written", "why_v2", "inputs"})):
            x, y = (json.loads(p.read_text(encoding="utf-8")) for p in (a, b))
            self.assertEqual({k for k in {*x, *y} if x.get(k) != y.get(k)}, keys, b.name)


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
