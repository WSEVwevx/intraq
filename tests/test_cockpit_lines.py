"""The Cockpit chart redraws without stacking anything (owner, 13 Dec 2026).

On 12 Dec the statement that removes the last draw's price lines ended up inside a comment, so every refresh added a
full set of level lines and the price axis filled with P1 / P2 tags. Since 28 Dec the levels are one drawing (WeightRows)
of one list, which each redraw makes anew: tests/test_level_lines.py checks what it draws.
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
    def test_nothing_is_added_to_the_chart_at_a_redraw(self):
        draw = JS.split("\n  if(!ckOn()) ckWeights = rows.map(", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("\n    ckCurtainAt(ckReplay);\n", draw)
        self.assertNotRegex(draw, r"createPriceLine|attachPrimitive|\.push\(")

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


if __name__ == "__main__":
    unittest.main()
