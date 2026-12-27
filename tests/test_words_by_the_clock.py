"""Words that depend on the time of day say what is true at that time: run in node with the clock set.

Review of 24 Dec 2026: a page opened before the bell said "Before the open: the plan leads" all day; after an early close a plan still
"waited for the close"; the chain's volume was "traded today" on a holiday; and with the app stopped, two-hour old levels stayed
"real-time" and "just now"."""
import json
import re
import shutil
import subprocess
import unittest
from gexpro.site import page_js

JS = page_js()
CAL = {"past_sessions": [{"date": "2026-12-23", "open": "2026-12-23T14:30:00Z", "close": "2026-12-23T21:00:00Z"}],
       "sessions": [{"date": "2026-12-24", "open": "2026-12-24T14:30:00Z", "close": "2026-12-24T18:00:00Z", "early": True},
                    {"date": "2026-12-28", "open": "2026-12-28T14:30:00Z", "close": "2026-12-28T21:00:00Z"}]}
BASE = """
const RealDate = Date; let NOW = 0, lvPhase = null;
globalThis.Date = class extends RealDate { constructor(...a){ super(...(a.length ? a : [NOW])); } static now(){ return NOW; } };
const ET = {timeZone: "America/New_York"};
"""


def piece(start):
    """One top-level statement or function of the page's code, from the line it starts on."""
    i = JS.index("\n" + start) + 1
    if start.startswith("function") or start.startswith("async"):
        return JS[i:JS.index("\n}", i) + 2]
    return re.match(r".*?;\n(?=[^\s}])", JS[i:], re.S).group(0)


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
        self.assertEqual(got, ["Before the open: the plan comes first", "Cash session", "After the close", "No cash session today"])
        got = self.run_js(("const etDay", "function sessionPhase", "const LV_PHASE", "const phaseLine"),
                          '(lvPhase = "after the close", phaseLine(sessionPhase(new Date(), data.calendar).phase))', ["2026-12-24T19:00:00Z", "2026-12-28T13:00:00Z"])
        self.assertEqual(got, ["After the close: level history comes first", "Before the open"])

    def test_whose_volume_it_is(self):
        got = self.run_js(("const etDay", "function sessionPhase", "const volDay"), "volDay()",
                          ["2026-12-24T13:00:00Z", "2026-12-24T15:00:00Z", "2026-12-24T19:00:00Z", "2026-12-25T15:00:00Z", "2026-12-27T23:30:00Z"])
        self.assertEqual(got, ["in the last session", "today", "today", "in the last session", "in the last session"])

    # 24 Dec 2026 closed early, the futures at 1:15 PM ET; the 25th is a holiday, then the weekend
    STATES = [["2026-12-23T23:00:00Z", "ETH"], ["2026-12-24T14:30:00Z", "RTH"], ["2026-12-24T18:00:00Z", "ETH"], ["2026-12-24T18:15:00Z", "HOLIDAY"],
              ["2026-12-26T05:00:00Z", "CLOSED"], ["2026-12-27T23:00:00Z", "ETH"], ["2026-12-28T14:30:00Z", "RTH"]]
    HEAD = ("const etDay", "const etTime", "const tmET", "const wdTime", "const calDay", "const noCash", "const flipName", "function stateAt", "function shutTxt",
            "const shutSince", "const noChange", "const sinceTxt", "function sessionPhase")

    def with_states(self, expr, times):
        return self.run_js(self.HEAD, f"(data.calendar.states = {json.dumps(self.STATES)}, {expr})", times)

    def test_a_quote_that_stands_still_because_the_market_is_shut(self):
        """Christmas 2026: "0.00 pts 0.00%" for NQ, ES and gold all weekend. Yahoo measures a futures quote from the last close, which
        over a shut market is the quote itself: there is no change to show. While it trades, 0 is a real flat."""
        q = lambda c, t: json.dumps({"change": c, "time": t})
        at = ["2026-12-26T15:00:00Z"]
        self.assertEqual(self.with_states(f"noChange({q(0, '2026-12-24T18:14:00Z')})", at), [True])
        self.assertEqual(self.with_states(f"noChange({q(-12.5, '2026-12-24T18:14:00Z')})", at), [False])
        self.assertEqual(self.with_states(f"noChange({q(0, '2026-12-24T15:59:00Z')})", ["2026-12-24T16:00:00Z"]), [False])
        self.assertIn('still = (q.kind === "future" || q.label === "DXY") && noChange(q)', JS)      # an index's 0 is from the day before's close: real

    def test_where_the_list_of_moves_begins(self):
        """"since Fri 6:00 PM ET / the session start": on a Saturday no session has started, and the futures are shut."""
        got = self.with_states('[sinceTxt({since: "2026-12-25T23:00:00Z"}), shutTxt()]', ["2026-12-26T15:00:00Z"])
        self.assertEqual(got, [[" since Fri 6:00 PM ET", "The futures are shut until Sun 6:00 PM ET."]])
        got = self.with_states('[sinceTxt({since: "2026-12-27T23:00:00Z"}), shutTxt()]', ["2026-12-28T15:00:00Z"])
        self.assertEqual(got, [[" since Sun 6:00 PM ET", ""]])
        self.assertNotRegex(JS, r"ET[^\n]{0,12}/ the session start")

    def test_nothing_is_0dte_on_a_day_without_an_expiry(self):
        got = self.with_states("flipName(Date.now())", ["2026-12-26T15:00:00Z", "2026-12-24T15:00:00Z", "2026-12-24T19:00:00Z", "2026-12-28T15:00:00Z"])
        self.assertEqual(got, ["Flip", "0DTE flip", "Flip", "0DTE flip"])          # Saturday, the 24th before and after its early close, Monday
        got = self.with_states('[{label: "next 12-28"}, {label: "0DTE"}].map(n => flipName(Date.now(), n))', ["2026-12-26T15:00:00Z"])
        self.assertEqual(got, [["Flip", "0DTE flip"]])                              # a reading that names its own first expiry
        zone = "const zoneGamma" + JS.split("const zoneGamma", 1)[1].split("\n", 1)[0]
        out = subprocess.run(["node"], input=zone + "\nconsole.log(JSON.stringify(['0DTE flip', 'Flip'].map(zoneGamma)));", capture_output=True, encoding="utf-8", check=True).stdout
        self.assertEqual(json.loads(out), ["0DTE ", "first-expiry "])

    def test_whose_trades_the_desk_counts(self):
        """Quant, 26 Dec 2026: "Today's trades put dealers on the same side" under a session of two days before."""
        self.assertIn('now = L.session === etDay(new Date()), day = now ? "today" : sday(L.session);', JS)
        self.assertIn("${now ? \"Today\" : day}'s trades put dealers on the", JS)
        self.assertNotIn(">Today's trades", JS)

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
