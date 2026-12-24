"""The page's alerts (dashboard/assets/app.js, "// ---------- alerts"): which events hold, run in node on fixed inputs."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "dashboard" / "assets" / "app.js").read_text(encoding="utf-8")
HTML = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
BLOCK = JS.split("// ---------- alerts", 1)[1].split("// ---------- light / dark mode", 1)[0]
FN = "function alertEvents(" + BLOCK.split("function alertEvents(", 1)[1].split("\n}", 1)[0] + "\n}"
SRC = """
const AL_LEVELS = {CW: "call wall", PW: "put wall", ZG: "zero gamma", C1: "C1", P1: "P1"};
const num = (x, d) => x.toFixed(d), tmET = t => new Date(t).toISOString().slice(11, 16), regWord = r => r;
const STATIC = false, data = null, dur = ms => Math.round(ms / 60000) + "m";
""" + "\n".join(re.search(rf"^{p}.*?^\}}\n" if p.startswith("function") else rf"^{p}.*?\n", JS, re.S | re.M).group(0)
               for p in ("function stateAt", "function stateSpan", "const STATE_WORD", "function ageLimit", "function overAge")) + """
const ckPhase = (now, cal, asof) => ({key: cal.key, open: cal.open, old: cal.old || ""});
""" + FN + """
const T = Date.parse("2026-12-23T16:00:00Z"), iso = m => new Date(T - m * 60000).toISOString();
const w = (o = {}) => ({market: "NQ", result: {summary: {asof: iso(o.age ?? 1), extras: {expected_move: {daily_points: 200}}},
  session: {since: "2026-12-22T23:00:00Z", open: o.noOpen ? null : {CW: 28100, PW: 27600, ZG: 27700, C1: 28100, P1: 27500}, levels: {CW: 28300, ZG: 27710}, changes: o.changes || []}}});
const run = (px, o = {}, prev = {}) => alertEvents({now: T, workers: [w(o)], news: o.news || [], price: () => px == null ? null : {price: px, t: T - (o.pxAge ?? 1) * 60000, pass: true},
  freshness: {levels: {pc: {RTH: 10, ETH: 35, CLOSED: 65}}},
  calendar: {key: o.key || "rth", open: "2026-12-23T14:30:00Z", old: o.old, states: [["2026-12-20T23:00:00Z", o.state || "RTH"]]}}, prev);
"""


class Hidden(unittest.TestCase):
    def test_a_window_behind_another_one_still_looks_every_10_seconds(self):
        """A page's own timers run once a minute there (24 Dec 2026: 60 s apart, and the live price counted as too old)."""
        body = JS.split("const look = () => {", 1)[1].split("\n}", 1)[0]
        self.assertIn("if(document.hidden) loadLivePx().then(alertsRun);", body)
        self.assertRegex(body, r'new Worker\(.*setInterval\(\(\) => postMessage\(0\), 10000\).*hiddenTick\.onmessage = look')


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Events(unittest.TestCase):
    def run_js(self, expr):
        got = subprocess.run(["node", "-e", SRC + f"console.log(JSON.stringify({expr}))"], capture_output=True, encoding="utf-8")
        self.assertEqual(got.returncode, 0, got.stderr[-800:])
        return json.loads(got.stdout)

    def titles(self, expr):
        return [e["title"] for e in self.run_js(expr)["out"]]

    def test_a_level_is_reached_within_5_percent_of_the_expected_move_and_levels_at_one_price_are_one_alert(self):
        self.assertEqual(self.titles("run(28090)"), ["NQ at call wall and C1 28100"])            # 10 = 0.05 x 200
        self.assertEqual(self.titles("run(28089)"), [])

    def test_a_level_jumped_over_between_two_readings_counts(self):
        self.assertEqual(self.titles("run(27750, {}, {NQ: 27650})"), ["NQ through zero gamma 27700"])
        self.assertEqual(self.titles("run(27750, {}, {})"), [])

    def test_the_session_uses_the_open_s_levels_and_the_evening_the_latest(self):
        self.assertEqual(self.titles("run(28300)"), [])
        self.assertEqual(self.titles("run(28300, {key: 'post'})"), ["NQ at call wall 28300"])
        self.assertEqual(self.titles("run(28300, {noOpen: true})"), ["NQ at call wall 28300"])     # nothing saved at the open
        a, b = (self.run_js(f"run(27705, {{key: '{k}'}})")["out"][0]["key"] for k in ("rth", "post"))
        self.assertNotEqual(a, b)

    def test_old_prices_and_old_days_reach_nothing(self):
        self.assertEqual(self.titles("run(28100, {pxAge: 21})"), [])
        self.assertEqual(self.titles("run(28100, {old: 'Tue'})"), [])
        self.assertEqual(self.titles("run(null)"), [])

    def test_only_a_recent_confirmed_regime_change(self):
        ch = "[{what: 'regime', t: iso(%d), frm: 'POSITIVE', to: 'INDETERMINATE'}, {what: 'CW', t: iso(1), frm: 1, to: 2}]"
        self.assertEqual(self.titles(f"run(28000, {{changes: {ch % 5}}})"), ["NQ: INDETERMINATE"])
        self.assertEqual(self.titles(f"run(28000, {{changes: {ch % 16}}})"), [])

    def test_stopped_data_in_the_session_and_outside_it(self):
        self.assertEqual(self.titles("run(28000, {age: 10})"), ["NQ: levels stopped updating"])
        self.assertEqual(self.titles("run(28000, {age: 9})"), [])
        # outside the cash session at the page's own limits (24 Dec 2026: levels from 10 PM still told nobody at 8 AM)
        for state, age, told in (("ETH", 34, 0), ("ETH", 36, 1), ("CLOSED", 64, 0), ("CLOSED", 66, 1)):
            self.assertEqual(len(self.titles(f"run(28000, {{age: {age}, key: 'post', state: '{state}'}})")), told, (state, age))

    def test_big_us_news_in_the_next_5_minutes(self):
        ev = "[{country: '%s', impact: '%s', time: iso(%s), title: 'CPI'}]"
        self.assertEqual(self.titles(f"run(28000, {{news: {ev % ('USD', 'High', -5)}}})"), ["Big news at 16:05 ET"])
        for e in (("USD", "High", -6), ("USD", "High", 1), ("USD", "Medium", -3), ("EUR", "High", -3)):
            self.assertEqual(self.titles(f"run(28000, {{news: {ev % e}}})"), [], e)


class Settings(unittest.TestCase):
    def test_everything_is_off_until_switched_on(self):
        self.assertRegex(BLOCK, r"AL_DEF = \{on: \{\}")

    def test_the_alerts_ask_no_source_for_anything(self):
        self.assertNotRegex(BLOCK, r"\bfetch|XMLHttp|okJson")

    def test_a_switch_set_in_one_window_reaches_the_others(self):
        self.assertIn('addEventListener("storage", e => { if(e.key === "intraq.alerts"){ alSet = alRead(', BLOCK)

    def test_a_sandbox_tile_never_alerts(self):
        self.assertIn("if(TILE || EMBED || !data) return;", BLOCK)

    def test_every_control_exists(self):
        for i in set(re.findall(r'\$\("(al\w+)"\)', BLOCK)):
            self.assertIn(f'id="{i}"', HTML, i)


if __name__ == "__main__":
    unittest.main()
