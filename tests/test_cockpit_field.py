"""The Cockpit's drawn parts from plain inputs, run in node: the gamma field (one snapshot's net gamma by price, each row mapped with
the ratio saved with it) and the timeline's outline of the day (the high and low of every few minutes, a gap where there are no bars)."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "dashboard" / "assets" / "app.js").read_text(encoding="utf-8")


def run(fn, call):
    m = re.search(rf"\nfunction {fn}\(.*?\n\}}\n", JS, re.S)
    if m is None:
        raise AssertionError(f"{fn} moved: update this test")
    out = subprocess.run(["node"], input=f"{m.group(0)}\nconsole.log(JSON.stringify({call}));", capture_output=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Field(unittest.TestCase):
    COL = {"base": 27000, "w": 50, "v": [0, 120.0, -80.0, 0, 40.0], "f": 1.01, "o": 0}

    def test_each_row_stands_at_its_own_futures_price(self):
        got = run("ckField", f"ckField({json.dumps(self.COL)}, 1.02, 5, 20000, 40000)")
        self.assertEqual([b["v"] for b in got["bars"]], [120.0, -80.0, 40.0])           # an empty row is no bar
        self.assertEqual(got["max"], 120.0)
        a, b = got["bars"][0]["a"], got["bars"][0]["b"]
        self.assertAlmostEqual((a + b) / 2, 27050 * 1.01, places=6)                       # the snapshot's own ratio, not the page's
        self.assertAlmostEqual(b - a, 50 * 1.01, places=6)

    def test_without_its_own_ratio_the_pages(self):
        got = run("ckField", f"ckField({json.dumps({k: v for k, v in self.COL.items() if k not in 'fo'})}, 1.02, 5, 20000, 40000)")
        self.assertAlmostEqual((got["bars"][0]["a"] + got["bars"][0]["b"]) / 2, 27050 * 1.02 + 5, places=6)

    def test_cut_to_the_map_and_empty_without_a_snapshot(self):
        lo, hi = 27100 * 1.01, 27110 * 1.01
        got = run("ckField", f"ckField({json.dumps(self.COL)}, 1.02, 0, {lo}, {hi})")
        self.assertEqual([(round(b["a"], 6), round(b["b"], 6)) for b in got["bars"]], [(round(lo, 6), round(hi, 6))])
        self.assertEqual(run("ckField", "ckField(null, 1.02, 0, 1, 2)"), {"bars": [], "max": 0})
        self.assertEqual(run("ckField", f"ckField({json.dumps({**self.COL, 'f': None})}, null, 0, 1, 2)"), {"bars": [], "max": 0})


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Shape(unittest.TestCase):
    def test_the_days_high_and_low_and_a_gap_without_bars(self):
        bars = [[t, 0, 100 + t / 60, 90 + t / 60, 0] for t in range(0, 1200, 60)] + [[t, 0, 130, 120, 0] for t in range(6000, 6600, 60)]
        got = run("ckShape", f"(() => {{ const s = ckShape({json.dumps(bars)}, 0, 7200); return {{d: s.d, hi: s.y(130), lo: s.y(90)}}; }})()")
        self.assertEqual((got["hi"], got["lo"]), (4, 96))                                  # the whole range, a little inside the box
        self.assertEqual((got["d"].count("M"), got["d"].count("Z")), (2, 2))                # 80 minutes without a bar: two outlines, no line across
        xs = [float(x) for x in re.findall(r"[ML]([0-9.]+) ", got["d"])]
        self.assertTrue(all(0 <= x <= 1000 for x in xs))
        self.assertFalse([x for x in xs if 1200 / 7.2 + 5 < x < 6000 / 7.2 - 5])

    def test_too_little_to_draw(self):
        self.assertIsNone(run("ckShape", "ckShape([[0, 0, 1, 1, 1]], 0, 600)"))


if __name__ == "__main__":
    unittest.main()
