"""Quant after a switch between NQ and ES (23 Dec 2026): ES's odds and dollar figures stood under "NQ" until NQ's own
answer came, and a late answer for the market just left could overwrite the one on screen. Runs the page's own loadQuant."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "dashboard" / "assets"
JS = (ASSETS / "app.js").read_text(encoding="utf-8")
FN = "async function loadQuant(){" + JS.split("async function loadQuant(){", 1)[1].split("\n}\n", 1)[0] + "\n}\n"

STUB = """
const STATIC = false, API = {quant: "/api/quant"}, waiting = {}, shown = [], cls = new Set();
let quant = null, market = "NQ";
const el = {classList: {add: c => cls.add(c), remove: c => cls.delete(c)}, innerHTML: ""}, $ = () => el;
const loadFlow = () => {}, offline = e => String(e), renderQuant = () => shown.push(quant.is);
const fetchFresh = u => new Promise(r => { waiting[u.slice(-2)] = r; }), okJson = async x => x;
const tick = () => new Promise(r => setTimeout(r, 0));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class QuantSwitch(unittest.TestCase):
    def run_js(self, body):
        out = subprocess.run(["node", "-e", STUB + FN + "(async () => {" + body + "})();"], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_a_late_answer_for_the_market_left_is_dropped(self):
        got = self.run_js("""loadQuant(); market = "ES"; loadQuant(); await tick();
            waiting.ES({is: "ES"}); await tick(); waiting.NQ({is: "NQ"}); await tick();
            console.log(JSON.stringify({shown, now: quant.is, waits: cls.has("qt-wait")}));""")
        self.assertEqual(got, {"shown": ["ES"], "now": "ES", "waits": False})

    def test_the_other_markets_numbers_are_hidden_until_the_answer(self):
        got = self.run_js("""loadQuant(); await tick(); waiting.NQ({is: "NQ"}); await tick();
            const a = cls.has("qt-wait"); loadQuant(); const refresh = cls.has("qt-wait");
            market = "ES"; loadQuant(); const b = cls.has("qt-wait"); await tick(); waiting.ES({is: "ES"}); await tick();
            console.log(JSON.stringify([a, refresh, b, cls.has("qt-wait"), shown]));""")
        self.assertEqual(got, [False, False, True, False, ["NQ", "ES"]])

    def test_the_wait_hides_the_numbers_and_keeps_the_height(self):
        css = (ASSETS / "terminal.css").read_text(encoding="utf-8")
        self.assertIn(".qt-wait .card>:not(.head),.qt-wait .head .sub:not(#qtSub){visibility:hidden}", css)


if __name__ == "__main__":
    unittest.main()
