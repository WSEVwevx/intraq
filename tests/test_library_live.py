"""The Library's live figures (owner, STOP 2 B3, 19 Dec 2026): each is drawn from the loaded data, in futures prices, with the data's
own time; without data it says why and draws nothing. And the brief's positioning rows."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "dashboard" / "assets" / "app.js").read_text(encoding="utf-8")
LIBJS = (ROOT / "dashboard" / "assets" / "library.js").read_text(encoding="utf-8")
STUBS = r"""
const num = (v, d = 2) => v == null ? "-" : v.toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d}), esc = s => String(s);
const etStamp = t => t, dayN = d => d, briefDay = d => d, curveSvg = (v, inv) => `<svg>${v} ${inv}</svg>`;
"""
WORKER = {"market": "NQ", "result": {
    "summary": {"asof": "2026-12-21T15:00:00+00:00", "ref_price": 100.0, "regime": "POSITIVE", "status": "OK"},
    "mapped": {"mapping": {"factor": 1.0, "offset": 100.0}, "zero_gamma": {"price": 195.0}, "call_wall": {"price": 205.0}, "put_wall": {"price": 190.0},
               "extras": {"expected_move": {"anchor": 199.0, "daily_points": 10.0, "weekly_points": 20.0, "weekly_expiry": "2026-12-24",
                                            "daily_iv": .2, "session": "2026-12-22", "anchor_label": "last close"}},
               "by_dte_bucket": {"0DTE": {"abs": 25.0}, "2-7D": {"abs": 75.0}}, "by_expiry": {"2026-12-21": {}, "2026-12-24": {}}},
    "profile": [{"price": 80.0 + 2 * i, "net": float(i - 7)} for i in range(21)],
    "by_strike": [{"strike": 105.0, "call": 9.0, "put": -1.0}, {"strike": 90.0, "call": 1.0, "put": -6.0}]}}
HEAT = {"factor": 1.0, "offset": 100.0, "candles": [[1000 + 300 * i, 0, 201.0, 199.0, 200.0, 1] for i in range(8)],
        "columns": [{"t": 1000 + 300 * i, "base": 99.0, "w": 1.0, "v": [2.0, -4.0, 0.0]} for i in range(8)]}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Live(unittest.TestCase):
    def fig(self, lesson, worker=WORKER, macro=None, heat=None):
        block = "const LIVE = " + JS.split("const LIVE = ", 1)[1].split("\nlet libHeat", 1)[0]
        body = STUBS + block + f"\nconsole.log(JSON.stringify(LIVE[{json.dumps(lesson)}]({json.dumps(worker)}, {json.dumps(macro)}, {json.dumps(heat)})))"
        return json.loads(subprocess.run(["node"], input=body, capture_output=True, encoding="utf-8", check=True).stdout)

    def test_six_lessons_that_exist(self):
        keys = re.search(r'return \{("zero-gamma": zero.*?)\};\n\}\)\(\);', JS).group(1)
        ids = re.findall(r'"([a-z-]+)":', keys)
        self.assertEqual(len(ids), 6)
        for i in ids:
            self.assertIn(f'L({{id: "{i}"', LIBJS)

    def test_zero_gamma_in_futures_prices(self):
        f = self.fig("zero-gamma")
        self.assertEqual(f["text"], "Zero gamma 195.00. Price 200.00 is 0.5 expected moves above it: positive gamma.")     # (200 - 195) / 10
        self.assertEqual(f["at"], "2026-12-21T15:00:00+00:00")
        # the curve runs from 180 to 220 over x 10 to 470: 195 sits at 10 + 460 * 15 / 40
        self.assertIn('x1="182.5"', f["svg"])

    def test_walls(self):
        f = self.fig("walls")
        self.assertTrue(f["text"].startswith("Call wall 205.00, 5 pts above price; put wall 190.00, 10 pts below. Price 200.00 is the solid line."))
        self.assertEqual(f["svg"].count('height="54.0"'), 1)                                    # the largest bar fills its half: the 105 strike's call
        self.assertEqual(f["svg"].count('height="36.0"'), 1)                                    # 6 of 9: the 90 strike's put

    def test_the_expected_move(self):
        f = self.fig("implied-volatility")
        self.assertEqual(f["text"], "2026-12-22: ±10 pts around 199.00 (last close), from 20.0% implied volatility. "
                                    "The shaded part is one expected move each way.")
        self.assertIn("to 2026-12-24: ±20 pts", f["svg"])

    def test_the_0dte_share_of_gamma(self):
        f = self.fig("zero-dte")
        self.assertIn("Options expiring 2026-12-21 hold 25.0% of the gamma counted", f["text"])
        self.assertIn('width="113.5"', f["svg"])                                                 # 25% of 460, less the 1.5 gap

    def test_the_vix_curve(self):
        c = {"values": {"9D": {"value": 20.0}, "30D": {"value": 18.0}, "3M": {"value": 19.0}}, "r_9d_30d": {"state": "inverted"}, "r_30d_3m": {"state": "normal"}, "asof": "t"}
        self.assertIn("20.0% for 9 days, 18.0% for 30 days, 19.0% for 3 months. The curve is inverted", self.fig("term-structure", macro={"vix": {"curve": c}})["text"])
        self.assertEqual(self.fig("term-structure", macro={"vix": {"curve": None, "error": "HTTP 500"}}), {"why": "HTTP 500"})
        self.assertEqual(self.fig("term-structure"), {"why": "reading the VIX indexes"})

    def test_heatmap_bands_are_centred_on_their_price(self):
        f = self.fig("heatmap", heat=HEAT)
        self.assertIn("The last 8 snapshots around price 200.00", f["text"])
        # price 200 +- 1.6 (0.8%) over 130 px from y 10: the 199 band is 198.5 to 199.5 (y 95.3), the 200 band 199.5 to 200.5 (y 54.7)
        self.assertEqual((f["svg"].count('y="95.3"'), f["svg"].count('y="54.7"')), (8, 8))
        self.assertEqual(self.fig("heatmap", heat=dict(HEAT, columns=HEAT["columns"][:3]))["why"], "fewer than 6 snapshots are saved for this chart")

    def test_the_heatmap_read(self):
        """The Heatmap page's older data is only the first picture; a failed read keeps the last good one and says why otherwise."""
        block = "let libHeat = null" + JS.split("let libHeat = null", 1)[1].split("\nfunction drawLive", 1)[0]
        js = """let market = "NQ", hmTf = "5m", hm = {_key: "NQ5m", old: 1}, reply; const drawLive = () => {}, offline = () => "offline", hmUrl = () => "u";
          const fetchFresh = async () => { if(!reply) throw 1; return reply; };\n""" + block + """
          (async () => { const out = [], go = async r => { reply = r; await libHeatmap(); out.push([libHeat.data, libHeat.at > 0]); };
            await go({ok: false, status: 500}); await go({ok: true, json: async () => ({n: 1})}); libHeat.at = 0; await go(null);
            console.log(JSON.stringify(out)); })();"""
        out = json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(out, [[{"why": "the heatmap answered HTTP 500"}, False], [{"n": 1}, True], [{"n": 1}, False]])

    def test_no_data_says_why(self):
        for k in ("zero-gamma", "walls", "implied-volatility", "zero-dte"):
            self.assertEqual(self.fig(k, worker=None), {"why": "no levels are loaded yet"})
            self.assertEqual(self.fig(k, worker={"market": "ES"}), {"why": "ES's levels are not calculated yet"})
        bare = json.loads(json.dumps(WORKER))
        bare["result"]["mapped"]["zero_gamma"] = None
        self.assertEqual(self.fig("zero-gamma", worker=bare)["why"], "there is no zero-gamma crossing near price now")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class BriefRows(unittest.TestCase):
    def js(self, call):
        fns = "function actualHtml(r, frozen){" + JS.split("function actualHtml(r, frozen){", 1)[1].split("\n}\n", 1)[0] + "\n}\n"
        fns += "function briefPos(p){" + JS.split("function briefPos(p){", 1)[1].split("\n// one line for where", 1)[0]
        return json.loads(subprocess.run(["node"], input=STUBS + fns + f"\nconsole.log(JSON.stringify({call}))", capture_output=True, encoding="utf-8", check=True).stdout)

    def test_the_result_beside_a_release(self):
        self.assertIn("(+0.2% vs F)", self.js('actualHtml({actual: "0.4%", surprise: 0.2, unit: "%", forecast: "0.2%"})'))
        self.assertIn("(−1.4 vs F)", self.js('actualHtml({actual: "100.2", surprise: -1.4, unit: "", forecast: "101.6"})'))
        self.assertIn("(as forecast)", self.js('actualHtml({actual: "0.2%", surprise: 0, unit: "%", forecast: "0.2%"})'))
        self.assertNotIn("vs F", self.js('actualHtml({actual: "0.4%", surprise: null, unit: "%", forecast: ""})'))
        self.assertIn("result pending", self.js('actualHtml({why: "x", unmatched: false})'))
        self.assertIn("no result when written", self.js('actualHtml({why: "x", unmatched: false}, true)'))

    def test_positioning_rows(self):
        p = {"cftc": {"asof": "2026-12-16", "weeks": 156, "groups": [{"name": "Leveraged funds", "net": -176284, "change": 17907, "rank": 92}]},
             "zero_dte": {"day": "2026-12-21", "through": "2027-02-01", "rows": [{"root": "SPX", "volume": 4870606, "share": .7776}]}}
        h = self.js(f"briefPos({json.dumps(p)})")
        for part in ("−176,284", "+17,907 wk · 92nd pct", "left:92%", "width:77.8%", "78%", "of 4.9M", "expiries through 2027-02-01 (Tradier)"):
            self.assertIn(part, h)
        h = self.js(f"briefPos({json.dumps({'cftc': {'why': 'HTTP 500'}, 'zero_dte': {'day': 'd', 'why': 'no chain'}})})")
        self.assertIn("CFTC report unavailable: HTTP 500", h)
        self.assertIn("0DTE share unavailable: no chain", h)
        self.assertEqual(self.js("briefPos(null)"), "")


if __name__ == "__main__":
    unittest.main()
