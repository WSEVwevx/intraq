"""What the heatmap paints (26 Dec 2026). The session of 24 Dec was one blue block: one scale for all days gave every strong price
the same full blue, and rows 40 points high ran into each other. Now each strike is a line at its own price, as strong as its share
of the strongest one at that moment. The page's own functions run in node on made-up numbers; the expected values are worked out
here by hand."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()


def piece(start, end="\n}\n"):
    return start + JS.split(start, 1)[1].split(end, 1)[0] + end


def line(start):
    return start + JS.split(start, 1)[1].split("\n", 1)[0] + "\n"


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Paint(unittest.TestCase):
    def js(self, expr, setup=""):
        code = (line("const colMap = ") + line("const HM_FLOOR = ") + line("const hmShare = ") + line("const hmAlike = ") + piece("function hmMean(")
                + piece("function hmStrikes(") + piece("function hmSmooth(") + piece("function hmPerBar(") + piece("function hmRow(")
                + "const hmSnap = (times, t) => { let b = null; for(const x of times) if(x <= t) b = x; return b; };\n" + setup
                + f"\nconsole.log(JSON.stringify({expr}));")
        out = subprocess.run(["node"], input=code, capture_output=True, encoding="utf-8")
        self.assertEqual(out.returncode, 0, out.stderr[-600:])
        return json.loads(out.stdout)

    def row(self, col, strikes="null", hi=130.0, px=1.0, n=60, factor=1, offset=0):
        return self.js("[...row].map(v => Math.round(v * 1000) / 1000)", f"const row = new Float32Array({n}); const c = {json.dumps(col)};"
                       f"hmRow(c, {strikes}, row, {hi}, {px}, {factor}, {offset});")

    def test_the_strength_is_the_share_of_the_strongest(self):
        got = self.js("[0, 11, 12, 30, 56, 100, -56].map(x => +hmShare(x, 100).toFixed(4))")
        self.assertEqual(got[:3], [0, 0, 0])                                              # under 12%: nothing
        self.assertAlmostEqual(got[4], 0.5 ** 1.2, places=4)                              # 56%: half way from 12 to 100
        self.assertEqual((got[5], got[6]), (1, got[4]))                                   # the sign is the colour, not the strength
        self.assertLess(got[3], got[4])

    def test_a_day_with_ten_times_the_gamma_looks_the_same(self):
        quiet = {"base": 100, "w": 40, "v": [], "k": [100, 110, 120], "g": [50, 100, -80]}
        self.assertEqual(self.row(quiet, "c"), self.row(dict(quiet, g=[500, 1000, -800]), "c"))

    def test_a_strike_is_a_line_at_its_own_price_with_its_own_mapping(self):
        # strike 110 with the snapshot's mapping x 1 + 5 = 115: 15 points under the top (130); 10 points high (a quarter of a band)
        got = self.row({"base": 0, "w": 40, "v": [], "k": [110], "g": [7], "f": 1, "o": 5}, "c", factor=3, offset=99)
        self.assertEqual([i for i, v in enumerate(got) if v], list(range(10, 20)))
        self.assertEqual((got[10], got[14], got[19]), (0.6, 1, 0.6))                      # soft edges

    def test_two_strikes_close_together_never_add_up(self):
        got = self.row({"base": 0, "w": 40, "v": [], "k": [110, 114], "g": [-100, 60]}, "c")
        self.assertEqual(got[20], -1)                                                     # the larger one, with its sign
        self.assertGreaterEqual(min(got), -1)
        self.assertLess(max(got), 0.6)

    def test_equal_rows_side_by_side_stay_two(self):
        # a snapshot saved with rows only: 100 and 140 hold the same; their common edge (120) is clearly weaker than either
        got = self.row({"base": 100, "w": 40, "v": [50, 50]}, hi=160.0, n=80)
        self.assertEqual((got[20], got[60]), (1, 1))
        self.assertLess(max(got[38:42]), 0.4)

    def test_the_mean_counts_a_strike_a_snapshot_leaves_out_as_zero(self):
        self.assertEqual(self.js("hmMean([{k: [10, 20], g: [6, 3]}, {k: [20, 30], g: [5, -2]}])"), {"k": [10, 20, 30], "g": [3, 4, -1]})

    def test_a_candle_takes_the_mean_of_its_snapshots_and_then_of_its_neighbours(self):
        cols = [{"t": 1, "base": 0, "w": 40, "v": [1], "k": [10], "g": [2]}, {"t": 30, "base": 0, "w": 40, "v": [3], "k": [10], "g": [4]},
                {"t": 61, "base": 0, "w": 40, "v": [9], "k": [10], "g": [9]}, {"t": 121, "base": 0, "w": 40, "v": [9]}]
        got = self.js("[C.map(c => c._of.length), hmStrikes(C, 1), hmSmooth(C, 1).map(c => c.v[0])]",
                      f"const C = hmPerBar({json.dumps(cols)}, [0, 60, 120]);")
        # the first candle: (2 + 4) / 2 = 3, with the second's 9: 6. The third has rows only and is averaged with neither
        self.assertEqual(got, [[2, 1, 1], [{"k": [10], "g": [6]}, {"k": [10], "g": [6]}, None], [5.5, 5.5, 9]])

    def test_strong_strikes_close_together_are_a_line_each(self):
        # made-up numbers: five strikes 20 to 40 points apart, all strong; in rows of 40 they were one block
        k, g = [1000, 1030, 1050, 1090, 1110], [60, 100, 70, 80, 90]
        got = self.row({"base": 1000, "w": 40, "v": [], "k": k, "g": g}, "c", hi=1130.0, n=140)
        lines = [i for i in range(1, len(got)) if got[i] and not got[i - 1]]
        self.assertEqual([round(1130 - i - 5) for i in lines], k[::-1])

    def test_a_strike_halfway_is_read_from_the_row_that_has_it(self):
        # rows 10 points high from 7,180 (0), 7,190 (1), 7,200 (2), 7,210 (3). A price to a quarter point can miss the middle by an eighth
        got = self.js("[{half: 'up'}, {}, {rel: true}].map(o => [7184, 7185, 7184.88, 7195.12, 7195, 7204.88, 7206].map(at => hmRowAt({base: 7180, w: 10, ...o}, at)))",
                      piece("function hmRowAt("))
        self.assertEqual(got, [[0, 1, 1, 2, 2, 3, 3], [0, 0, 0, 2, 2, 2, 3], [0, 0, 0, 2, 2, 2, 3]])
        odd = self.js("[{half: 'up'}, {}, {rel: true}].map(o => [7175, 7185].map(at => hmRowAt({base: 7170, w: 10, ...o}, at)))", piece("function hmRowAt("))
        self.assertEqual(odd, [[1, 2], [1, 1], [0, 2]])                                    # even by price; the older relative ones counted from their base


class Legend(unittest.TestCase):
    def test_the_legend_is_right_in_both_themes(self):
        # 26 Dec 2026: the strongest strike is the brightest line on a dark page and the darkest on a light one
        self.assertIn("strongest color: the price with the most gamma at that moment", JS)
        self.assertIn("stronger color: more net gamma", JS)
        lib = (ROOT / "dashboard" / "assets" / "library.js").read_text(encoding="utf-8")
        for text in (JS, lib):
            self.assertEqual(re.findall(r"(?i)[^\n]{0,40}\b(?:brightest|brightness|darker|darkest)\b[^\n]{0,40}", text), [])
        self.assertNotIn("hm._scale", JS)                                                 # one scale for all days is gone

    def test_the_library_paints_its_figure_as_the_page_does(self):
        self.assertIn("hmShare(g, top)", JS.split("const heat = (w, mc, h) => {", 1)[1].split("\n  };", 1)[0])


if __name__ == "__main__":
    unittest.main()
