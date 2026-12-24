"""The Bias page's live chart shows the session's price up to now (24 Dec 2026: left of "now" it was empty until the slider was dragged)."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "dashboard" / "assets" / "app.js").read_text(encoding="utf-8")
FN = "const rpPast = " + JS.split("const rpPast = ", 1)[1].split("\n", 1)[0]
DRAW = JS.split("function drawBias(", 1)[1].split("\n}", 1)[0]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class PriceSoFar(unittest.TestCase):
    def past(self, open_="2026-12-24T14:30:00+00:00", live=True, now=139):
        src = f"""const rp = {{tl: {{session: {{open: "2026-12-24T09:30:00-05:00"}}, price: [[0, 28232.5], [128, 28335.75], [139, 28320]]}}}};
{FN}
console.log(JSON.stringify(rpPast({{session: {{live: {json.dumps(live)}, open: "{open_}"}}, path: [[{now}, 28324]]}})))"""
        got = subprocess.run(["node", "-e", src], capture_output=True, encoding="utf-8")
        self.assertEqual(got.returncode, 0, got.stderr[-600:])
        return json.loads(got.stdout)

    def test_only_this_session_s_closed_bars_up_to_now(self):
        self.assertEqual(self.past(), [[0, 28232.5], [128, 28335.75]])           # the 139th minute is not over
        self.assertEqual(self.past(open_="2026-12-23T14:30:00+00:00"), [])       # another day's
        self.assertEqual(self.past(live=False), [])


LOAD = "async function rpLoad(){" + JS.split("async function rpLoad(){", 1)[1].split("\n}\n", 1)[0] + "\n}\n"
SYNC = "function rpSync(b, col){" + JS.split("function rpSync(b, col){", 1)[1].split("\n}\n", 1)[0] + "\n}\n"


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Loaded(unittest.TestCase):
    def run_js(self, body):
        src = """const rp = {tl: null, key: null, stale: true, min: null, empty: false, idx: -1, at: 0, busy: null, ver: null}, asked = [], drawn = [];
let market = "NQ", page = "bias", data = {now: 1}, answer = () => ({rows: [1], price: [[0, 1], [1, 2]]});
const rpUrl = () => market, okJson = r => r, rpMarks = () => 0, rpLive = () => 0, $ = () => ({}), sleep = ms => new Promise(r => setTimeout(r, ms));
const fetchFresh = async m => { asked.push(m); await sleep(20); return {m, ...answer()}; };
const drawBias = () => drawn.push(rp.tl.m), b = {session: {live: true}};
""" + LOAD + SYNC + "(async () => {" + body + "})().then(x => console.log(JSON.stringify(x)));"
        got = subprocess.run(["node", "-e", src], capture_output=True, encoding="utf-8")
        self.assertEqual(got.returncode, 0, got.stderr[-600:])
        return json.loads(got.stdout)

    def test_the_other_market_chosen_while_one_loads_gets_its_own_price(self):
        self.assertEqual(self.run_js('rpSync(b); await sleep(5); market = "ES"; rpSync(b); await sleep(80); return [asked, rp.tl.m, drawn.at(-1)];'),
                         [["NQ", "ES"], "ES", "ES"])

    def test_an_answer_without_a_price_is_asked_again_soon(self):
        again = 'await sleep(40); const n = asked.length; data = {now: 2}; rp.at -= %d; rpSync(b); await sleep(40); return [n, asked.length];'
        empty = 'answer = () => ({rows: [1], price: []}); rpSync(b); '
        fails = 'answer = () => { throw Error("starting"); }; rpSync(b); '
        for first in (empty, fails):
            self.assertEqual(self.run_js(first + again % 12000), [1, 2])
        self.assertEqual(self.run_js("rpSync(b); " + again % 12000), [1, 1])         # a good answer lasts its minute
        self.assertEqual(self.run_js("rpSync(b); " + again % 56000), [1, 2])


class Drawn(unittest.TestCase):
    def test_the_price_counts_for_the_axis_and_has_its_legend(self):
        self.assertIn("...pp];", DRAW)
        self.assertIn('$("biasPast").hidden = past.length < 2', DRAW)
        self.assertIn('id="biasPast"', (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8"))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NowButton(unittest.TestCase):
    def test_it_says_live_only_in_the_session(self):
        # 24 Dec 2026: a green "Live" stood under the chart an hour after the close
        word = "const rpWord = " + JS.split("const rpWord = ", 1)[1].split("\n", 1)[0]
        src = f"let rp = {{}}; {word}\nconst out = []; for(const b of [null, {{session: {{live: true}}}}, {{session: {{live: false}}}}]){{ rp = {{b}}; out.push(rpWord()); }} console.log(JSON.stringify(out));"
        got = subprocess.run(["node", "-e", src], capture_output=True, encoding="utf-8", check=True).stdout
        self.assertEqual(json.loads(got), ["Latest", "Live", "Latest"])
        css = (ROOT / "dashboard" / "assets" / "terminal.css").read_text(encoding="utf-8")
        self.assertIn(".rp-live:not(.off)[aria-pressed=true] i{background:var(--good)}", css)
        self.assertIn('class="rp-live off" id="rpLive"', (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
