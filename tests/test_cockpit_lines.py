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


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class WallWords(unittest.TestCase):
    PIECES = [start + JS.split(start, 1)[1].split(end, 1)[0] + end for start, end in (("const wallPast = ", "\n"), ("const ckAvg = ", "\n"), ("function ckFacts(", "\n}\n"))]

    def test_a_wall_that_price_went_past_says_since_when(self):
        """A wall can wait about 15 minutes on price's wrong side (gexsys/steady.py): "the strike above price" was not true of it then (found 1 Jan 2027, before it was live)."""
        src = """const CK_HEAVY = "heaviest", ckRowSince = () => undefined, lwSold = () => null, lwLine = () => null, ckOwn = () => "", ckBandTip = () => "", tmET = t => new Date(t).toISOString().slice(11, 16); let ckReplay = null;
""" + "".join(self.PIECES) + """
const wall = crossed => ({s: {asof: "2027-01-04T15:54:00Z"}, M: {call_wall: {price: 100, crossed}, put_wall: {price: 90, crossed}}}), say = (k, n) => ckFacts(k, {names: [n], share: null}, null)[0], past = wall({since: "2027-01-04T15:53:00Z"});
const out = [say(wall(), "CW"), say(past, "CW"), say(past, "PW")]; ckReplay = 1; out.push(say(past, "CW")); console.log(JSON.stringify(out));"""
        got = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        call, put = (f"{w} wall: the strike at or {x} price with the most {w.lower()} gamma, all expiries. It can stay about 15 minutes after price went past it." for w, x in (("Call", "above"), ("Put", "below")))
        self.assertEqual(got, [call, call + " Price has been above it since 15:53 ET.", put + " Price has been below it since 15:53 ET.", call])      # a replayed moment does not know it

    def test_a_share_says_that_it_is_an_average(self):
        """1 Jan 2027, before it was live: from 4 Jan the share of a name is an average of the last minutes in the cash session, and every page told it as the share of that moment."""
        src = """const CK_HEAVY = "heaviest", ckRowSince = () => undefined, lwSold = () => null, lwLine = () => null, ckOwn = () => "", ckBandTip = () => "", wtPct = v => v + "%"; let ckReplay = null, ckRpLv = null;
""" + "".join(self.PIECES) + """
const k = {s: {asof: "2027-01-04T15:53:00Z"}, M: {}}, say = k => ckFacts(k, {names: ["C1"], share: 27}, null)[0], out = [say(k)];
ckReplay = 1; ckRpLv = {asof: "2026-12-31T15:53:00Z"}; out.push(say({...k, rpOk: true})); console.log(JSON.stringify(out));"""
        got = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        says = "27% of the first expiry's modeled net gamma, strikes nearby included"
        self.assertEqual(got, [says + "; in the cash session an average of the last minutes.", says + "."])      # a replay of a day from before the rule


if __name__ == "__main__":
    unittest.main()
