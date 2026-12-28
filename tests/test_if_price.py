"""The small curve beside the regime in the Cockpit: if price goes there (dashboard/js/cockpit.js, ckGo...). Every price here is made up.

The curve is the engine's own profile (gexsys/engine.py gamma_profile; its recount is in tools/verify_math.py), the reading between two of its
points is the Levels page's fieldAt. New here: the frame, the stretches of one sign and the sentence."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()
CK = (ROOT / "dashboard" / "js" / "cockpit.js").read_text(encoding="utf-8")


def piece(start, end="\n}"):
    return start + JS.split(start, 1)[1].split(end, 1)[0] + end


SRC = "\n".join(["const num = (x, d) => Number(x).toFixed(d);", piece("const money = ", ";\n"), piece("function fieldAt("), piece("function ckGo("), piece("function ckGoRuns("), piece("function ckGoSay(")])


def run(expr):
    out = subprocess.run(["node"], input=f"{SRC}\nconsole.log(JSON.stringify({expr}));", capture_output=True, encoding="utf-8", check=True).stdout
    return json.loads(out)


def answer(net, factor=1.0, lo=950, hi=1050, step=0.5):
    """A calculation's answer: the net gamma at each index price, and the way to futures prices."""
    n = round((hi - lo) / step)
    grid = [lo + step * i for i in range(n + 1)]
    return {"profile": [{"price": p, "net": net(p)} for p in grid], "mapped": {"mapping": {"factor": factor, "offset": 0}}}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class IfPriceGoesThere(unittest.TestCase):
    def frame(self, zg, price, sigma=10, r=None):
        g = run(f"ckGo({json.dumps(r or answer(lambda p: (p - 990) * 1e8))}, {json.dumps(zg)}, {json.dumps(price)}, {json.dumps(sigma)})")
        return g and (g["lo"], g["hi"])

    def test_the_frame_stands_still_while_price_ticks(self):
        self.assertEqual(self.frame(990, 1003), (975, 1025))        # 2.5 expected moves of 10 either side of the calculation's own price
        self.assertEqual({self.frame(990, 1000 + i / 4) for i in range(-40, 41)}, {(975, 1025)})
        self.assertEqual(self.frame(972, 1003), (960, 1025))        # zero gamma further out: with a full move behind it
        self.assertEqual(self.frame(990, 1028), (975, 1035))        # and the price with half a one
        self.assertEqual(self.frame(951, 1049), (950, 1050))        # never past what was calculated
        self.assertEqual(self.frame(None, 1003), (975, 1025))
        self.assertEqual(self.frame(900, 1200), (975, 1025))        # both off the curve: nothing to make room for

    def test_no_curve_without_what_it_needs(self):
        flat = answer(lambda p: 0)
        for r, sigma in ((None, 10), ({"profile": []}, 10), (flat, 10), (answer(lambda p: p), 0), (answer(lambda p: p), None)):
            self.assertIsNone(run(f"ckGo({json.dumps(r)}, 990, 1000, {json.dumps(sigma)})"))

    def test_each_stretch_ends_where_the_sign_changes(self):
        r = answer(lambda p: (p - 990.2) * (p - 1012.7) * 1e6)      # over the line, under it between the two, over it again
        runs = run(f"ckGoRuns(ckGo({json.dumps(r)}, 990.2, 1003, 10))")
        self.assertEqual([x["s"] for x in runs], [1, -1, 1])
        ends = [(a["pts"][-1], b["pts"][0]) for a, b in zip(runs, runs[1:])]
        for (a, b), at in zip(ends, (990.2, 1012.7)):
            self.assertEqual(a, b)
            self.assertEqual(a[1], 0)
            self.assertAlmostEqual(a[0], at, delta=0.02)            # straight between two points half a point apart
        for x in runs:
            self.assertTrue(all(v * x["s"] >= 0 for _, v in x["pts"]))
        self.assertEqual((runs[0]["pts"][0][0], runs[-1]["pts"][-1][0]), (975, 1025))

    def test_what_it_says(self):
        r = answer(lambda p: (p - 990) * 1e8, factor=1.01)          # the levels and the prices of the page are futures prices: index times 1.01
        rows = [{"p": p, "names": n} for p, n in ((1015, ["C1", "CW"]), (1008, ["C2"]), (1003, ["P1"]), (999.9, ["ZG", "Flip"]), (995, ["P2"]), (990, ["PW"]), (985, ["P3"]))]
        say = lambda t, px=1005: run(f"ckGoSay(ckGo({json.dumps(r)}, 999.9, {px}, 10), {t}, {px}, {json.dumps(rows)})")
        self.assertEqual(say(1005), "At 1005 hedging leans against moves: +$505M per 1%")              # 1005 / 1.01 = 995.05, 5.05 above the change of sign
        self.assertEqual(say(1012), "At 1012 hedging leans against moves: +$1.20B per 1% · past C2")
        self.assertEqual(say(989), "At 989 hedging follows moves: -$1.08B per 1% · past P1, ZG, P2, PW")
        self.assertEqual(say(980), "At 980 hedging follows moves: -$1.97B per 1% · past P1, ZG, P2, PW and 1 more")
        self.assertEqual(say(1000.5), "At 1001 hedging changes sign: +$59M per 1% · past P1")          # within 0.15% of zero gamma: the engine calls no regime there either
        self.assertEqual(say(2000), "")                                                                  # never past what was calculated

    def test_wired_in(self):
        self.assertIn("ckGoNow = ckReplay == null ? ckGo(k.w.result, k.zg, k.price, k.sigma) : null;", CK)
        self.assertIn("This curve is not saved for past times.", CK)
        self.assertIn("ckGoNow.rows = every;", CK)                   # the levels on the way are the ones the page draws
        self.assertIn('{code: "IF", ', JS)


if __name__ == "__main__":
    unittest.main()
