"""The Cockpit chart redraws its level lines without stacking them (owner, 13 Dec 2026).

On 12 Dec the statement that removes the last draw's price lines ended up inside a comment, so every refresh added a
full set of level lines and the price axis filled with P1 / P2 tags. This runs the page's own redraw block twice against
a stand-in chart and counts what is left.
"""
import json
import re
import shutil
import subprocess
import unittest
from gexpro.site import page_js

JS = page_js()


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class CockpitLines(unittest.TestCase):
    def block(self):
        m = re.search(r"\n    const se = CKC\.series;\n    ckCurtainAt\(ckReplay\);\n(.*?)\n    ckBandStripe\(bands, rows\);", JS, re.S)
        self.assertIsNotNone(m, "the Cockpit redraw block moved: update this test")
        return m.group(1)

    def test_a_redraw_replaces_the_lines(self):
        src = """
let live = new Set(), made = 0, ckLines = [], ckTags = [], ckReplay = null;
const se = {applyOptions(){}, createPriceLine(o){ const l = {o}; live.add(l); made++; return l; }, removePriceLine(l){ live.delete(l); }};
const cssVar = () => "1,1,1", lcVar = () => "rgb(1,2,3)";
const CKC = {vwSeries: {applyOptions(){}}}, ckRange = () => null;
const k = {price: 26000, sigma: 100};
const rows = [{p: 26226.25, sig: 2.3, names: ["P1"], state: ""}, {p: 25896, sig: -1.0, names: ["P2"], state: ""},
              {p: 26500, sig: 5, names: ["C1", "CW"], state: ""}, {p: 25950, sig: -.5, names: ["P3"], state: "near", weak: true}];
const draw = () => { BLOCK };
const after = [];
for(let i = 0; i < 3; i++){ draw(); after.push(live.size); }
console.log(JSON.stringify({after, made, tags: ckTags, lines: [...live].slice(4).map(l => [l.o.price, l.o.color, l.o.lineWidth, l.o.axisLabelVisible])}));
""".replace("BLOCK", self.block())
        out = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(out["after"], [8, 8, 8])        # 4 σ grid lines and every level, however far off, every time
        self.assertEqual(out["made"], 24)
        self.assertEqual([(t["p"], t["name"], t.get("weak", False)) for t in out["tags"]], [(26226.25, "P1", False), (25896, "P2", False), (26500, "C1 · CW", False), (25950, "P3", True)])
        self.assertEqual(out["lines"], [[26226.25, "rgb(1,2,3)", 1, False], [25896, "rgb(1,2,3)", 1, False], [26500, "rgb(1,2,3)", 1, False], [25950, "rgba(1,2,3,.55)", 1, False]])

    def test_a_hidden_heatmap_waits_with_one_observer(self):
        # verify-all 3.2: each redraw while the heatmap had no width added a ResizeObserver; showing the page then ran
        # one redraw per refresh missed. Twenty redraws while hidden must leave one observer and give one redraw.
        m = re.search(r"\n    else if\(el\.clientWidth < 100\)\{[^\n]*\n(.*?)\n    \} else \{", JS, re.S)
        self.assertIsNotNone(m, "the heatmap's hidden-page branch moved: update this test")
        src = """
let hmWait = null, hmReset = false, made = 0, redraws = 0, watching = [];
class ResizeObserver { constructor(f){ this.f = f; made++; } observe(){ watching.push(this); } disconnect(){ watching = watching.filter(o => o !== this); } }
const el = {clientWidth: 0}, cfg = {redraw(){ redraws++; }};
for(let i = 0; i < 20; i++){ BLOCK }
el.clientWidth = 1200;
for(const o of [...watching]) o.f();
console.log(JSON.stringify({made, redraws, left: watching.length}));
""".replace("BLOCK", m.group(1))
        out = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(out, {"made": 1, "redraws": 1, "left": 0})

    def test_no_statement_hides_in_a_comment(self):
        line = next(l for l in JS.splitlines() if "removePriceLine(l)" in l and "ckLines" in l)
        self.assertNotIn("//", line.split("ckLines.forEach")[0])


if __name__ == "__main__":
    unittest.main()
