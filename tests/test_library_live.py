"""The Library's live figures (owner, STOP 2 B3, 19 Dec 2026): each is drawn from the loaded data, in futures prices, with the data's
own time; without data it says why and draws nothing. And the brief's positioning rows."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()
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
        paint = "".join(s + JS.split(s, 1)[1].split("\n", 1)[0] + "\n" for s in ("const HM_FLOOR = ", "const hmShare = "))
        body = STUBS + paint + block + f"\nconsole.log(JSON.stringify(LIVE[{json.dumps(lesson)}]({json.dumps(worker)}, {json.dumps(macro)}, {json.dumps(heat)})))"
        return json.loads(subprocess.run(["node"], input=body, capture_output=True, encoding="utf-8", check=True).stdout)

    def test_six_lessons_that_exist(self):
        keys = re.search(r'return \{("zero-gamma": zero.*?)\};\n\}\)\(\);', JS).group(1)
        ids = re.findall(r'"([a-z-]+)":', keys)
        self.assertEqual(len(ids), 6)
        for i in ids:
            self.assertIn(f'L({{id: "{i}"', LIBJS)

    def test_zero_gamma_in_futures_prices(self):
        f = self.fig("zero-gamma")
        self.assertEqual(f["text"], "Zero gamma 195.00. Price 200.00 is above it: positive gamma.")
        self.assertEqual(f["at"], "2026-12-21T15:00:00+00:00")
        # the curve runs from 180 to 220 over x 10 to 470: 195 sits at 10 + 460 * 15 / 40
        self.assertIn('x1="182.5"', f["svg"])

    def test_walls(self):
        f = self.fig("walls")
        self.assertTrue(f["text"].startswith("Call wall 205.00, above price; put wall 190.00, below. Price 200.00 is the solid line."))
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

    def test_the_heatmap_figure_puts_rows_and_strikes_at_their_price(self):
        f = self.fig("heatmap", heat=HEAT)
        self.assertIn("The last 8 snapshots around price 200.00", f["text"])
        # price 200 +- 1.6 (0.8%) over 130 px from y 10: the 199 row is drawn from 198.6 to 199.4 (top y 99.4), the 200 row from 199.6 to
        # 200.4 (y 58.8); the row that holds nothing is not drawn
        self.assertEqual((f["svg"].count('y="99.4"'), f["svg"].count('y="58.8"'), f["svg"].count("<rect")), (8, 8, 16))
        # single strikes: 99.5 and 100.25 (futures 199.5 and 200.25), an eighth of a row to each side: tops at 199.625 and 200.375
        s = self.fig("heatmap", heat=dict(HEAT, columns=[dict(c, k=[99.5, 100.25], g=[-3.0, 6.0]) for c in HEAT["columns"]]))
        self.assertEqual((s["svg"].count('y="90.2"'), s["svg"].count('y="59.8"'), s["svg"].count("<rect")), (8, 8, 16))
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
             "zero_dte": {"day": "2026-12-21", "through": "2027-02-01", "rows": [{"root": "SPX", "volume": 3460000, "share": .6283}]}}      # made-up volume and share
        h = self.js(f"briefPos({json.dumps(p)})")
        for part in ("−176,284", "+17,907 wk · 92nd pct", "left:92%", "width:62.8%", "63%", "of 3.5M", "expiries to 2027-02-01"):
            self.assertIn(part, h)
        h = self.js(f"briefPos({json.dumps({'cftc': {'why': 'HTTP 500'}, 'zero_dte': {'day': 'd', 'why': 'no chain'}})})")
        self.assertIn("CFTC report unavailable: HTTP 500", h)
        self.assertIn("0DTE share unavailable: no chain", h)
        self.assertEqual(self.js("briefPos(null)"), "")

    def test_a_rank_is_a_number_on_the_page(self):
        h = self.js("briefPos(" + json.dumps({"cftc": {"asof": "2026-12-16", "weeks": 156, "groups": [{"name": "A", "net": 1, "change": 2, "rank": "9%\"><img src=x>"}]}}) + ")")
        self.assertNotIn("<img", h)

    def test_since_when_past_days_are_counted_is_text_on_the_page(self):
        line = next(x for x in JS.splitlines() if x.strip().startswith('${!m.reach ? "" :'))
        m = {"reach": {"n": 2011, "since": ["<img src=x>"], "vol_name": "<b>", "vol": 20, "vol_day": "2026-12-31"}}
        js = f'const num = String, briefDay = String, esc = s => String(s).replace(/</g, "&lt;"), m = {json.dumps(m)};\nconsole.log(`{line}`)'
        h = subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout
        self.assertEqual(("sessions since &lt;img" in h, "<img" in h, "<b>" in h), (True, False, False), h)


if __name__ == "__main__":
    unittest.main()
