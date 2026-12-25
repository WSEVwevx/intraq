"""Words that depend on the time of day say what is true at that time: run in node with the clock set.

Review of 24 Dec 2026: a page opened before the bell said "Before the open: the plan leads" all day; after an early close a plan still
"waited for the close"; the chain's volume was "traded today" on a holiday; and with the app stopped, two-hour old levels stayed
"real-time" and "just now"."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "dashboard" / "assets" / "app.js").read_text(encoding="utf-8")
CAL = {"past_sessions": [{"date": "2026-12-23", "open": "2026-12-23T14:30:00Z", "close": "2026-12-23T21:00:00Z"}],
       "sessions": [{"date": "2026-12-24", "open": "2026-12-24T14:30:00Z", "close": "2026-12-24T18:00:00Z", "early": True},
                    {"date": "2026-12-28", "open": "2026-12-28T14:30:00Z", "close": "2026-12-28T21:00:00Z"}]}
BASE = """
const RealDate = Date; let NOW = 0, lvPhase = null;
globalThis.Date = class extends RealDate { constructor(...a){ super(...(a.length ? a : [NOW])); } static now(){ return NOW; } };
const ET = {timeZone: "America/New_York"};
"""


def piece(start):
    """One top-level statement or function of app.js, from the line it starts on."""
    i = JS.index("\n" + start) + 1
    if start.startswith("function") or start.startswith("async"):
        return JS[i:JS.index("\n}", i) + 2]
    return re.match(r".*?;\n(?=\S)", JS[i:], re.S).group(0)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ByTheClock(unittest.TestCase):
    def run_js(self, pieces, expr, times):
        src = BASE + f"let data = {{calendar: {json.dumps(CAL)}}};\n" + "\n".join(piece(p) for p in pieces) + f"""
console.log(JSON.stringify({json.dumps(times)}.map(t => {{ NOW = RealDate.parse(t); return {expr}; }})));"""
        r = subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout)

    def test_the_phase_over_the_levels_follows_the_clock(self):
        got = self.run_js(("const etDay", "function sessionPhase", "const LV_PHASE", "const phaseLine"),
                          '(lvPhase = "before the open", phaseLine(sessionPhase(new Date(), data.calendar).phase))',
                          ["2026-12-24T13:00:00Z", "2026-12-24T15:00:00Z", "2026-12-24T19:00:00Z", "2026-12-25T15:00:00Z"])
        # opened before the bell: the plan stays first, so the later labels do not claim that something else leads
        self.assertEqual(got, ["Before the open: the plan leads", "Cash session", "After the close", "No cash session today"])
        got = self.run_js(("const etDay", "function sessionPhase", "const LV_PHASE", "const phaseLine"),
                          '(lvPhase = "after the close", phaseLine(sessionPhase(new Date(), data.calendar).phase))', ["2026-12-24T19:00:00Z", "2026-12-28T13:00:00Z"])
        self.assertEqual(got, ["After the close: how the levels held leads", "Before the open"])

    def test_whose_volume_it_is(self):
        got = self.run_js(("const etDay", "function sessionPhase", "const volDay"), "volDay()",
                          ["2026-12-24T13:00:00Z", "2026-12-24T15:00:00Z", "2026-12-24T19:00:00Z", "2026-12-25T15:00:00Z", "2026-12-27T23:30:00Z"])
        self.assertEqual(got, ["in the last session", "today", "today", "in the last session", "in the last session"])

    def test_what_an_ungraded_plan_waits_for(self):
        got = self.run_js(("const pendWord",), 'pendWord("2026-12-24")', ["2026-12-24T17:59:00Z", "2026-12-24T18:01:00Z"])
        self.assertEqual(got, ["waiting for the close", "closed, not graded yet"])


class Wiring(unittest.TestCase):
    def test_a_stopped_app_goes_on_counting_the_age(self):
        fn = piece("async function load(){")
        self.assertIn("catch(e){ down = offline(e, true); if(data) try { render(); }", fn)
        self.assertIn('$("banner").innerHTML = down ? downBanner() : !w.result ?', JS)          # and a page switch keeps the reason
        self.assertIn('rt ? (slow || down ? "not updating" : "real-time")', JS)

    def test_the_day_a_number_is_for(self):
        self.assertIn('Priced in ${ownMove ? "for its session" : moveDay === "today" ? "today" : "for " + esc(moveDay)}', JS)
        self.assertEqual(JS.count('Data ${nx ? esc(day) : "today"} (ET)'), 2)

    def test_the_screener_says_today_only_with_todays_prices(self):
        self.assertIn('&& Date.parse(scr.prices_asof) >= scrOpen;', JS)


if __name__ == "__main__":
    unittest.main()
