"""Why a level moved, on the page (gexsys/why.py; Levels "What changed today" and the Cockpit): the page's own
whyText, run in node, names the parts largest first, gives the price move in points, says "open interest unchanged"
only when it is exactly zero, and passes a "split unavailable" reason through."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "dashboard" / "assets" / "app.js").read_text(encoding="utf-8")


def cut(pattern):
    m = re.search(pattern, JS, re.S)
    if m is None:
        raise AssertionError(f"{pattern!r} moved: update this test")
    return m.group(0)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class WhyText(unittest.TestCase):
    def page(self, changes):
        src = "\n".join([cut(r"\nconst num = [^\n]*"), cut(r"\nconst money = [^\n]*"), cut(r"\nconst signed = [^\n]*"),
                         cut(r"\nconst WHY_PART = [^\n]*"), cut(r"\nconst WHY_MEASURE = [^\n]*"),
                         cut(r"\nfunction whyText\(c\)\{\n.*?\n\}\n"),
                         f"console.log(JSON.stringify({json.dumps(changes)}.map(whyText)));"])
        return json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)

    def test_a_level_going_back_and_forth_is_one_line(self):
        row = lambda m, what, a, b: {"t": f"2026-12-24T16:{m:02d}:01+00:00", "what": what, "frm": a, "to": b, "why": {"at": m}}
        ch = [row(1, "PW", 7462.0, 7059.0), row(5, "PW", 7059.25, 7462.25), row(6, "CW", 7512.0, 7492.0),
              row(9, "PW", 7462.5, 7058.75), row(12, "PW", 7058.75, 7411.0), row(20, "PW", 7411.0, 7058.75),
              row(21, "regime", "POSITIVE", "NEGATIVE"), row(30, "regime", "NEGATIVE", "POSITIVE"), row(31, "CW", 7492.0, 7482.0)]
        src = "\n".join([cut(r"\nfunction chgFold\(ch\)\{\n.*?\n\}\n"), f"console.log(JSON.stringify(chgFold({json.dumps(ch[::-1])})));"])
        got = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual([(c["t"][14:16], c["what"], c["frm"], c["to"], c["n"], c["first"][14:16], c["why"]["at"]) for c in got],
                         [("31", "CW", 7492.0, 7482.0, 1, "31", 31),                 # on to a third strike: its own line
                          ("30", "regime", "NEGATIVE", "POSITIVE", 2, "21", 30),
                          ("20", "PW", 7411.0, 7058.75, 2, "12", 20),
                          ("09", "PW", 7462.5, 7058.75, 3, "01", 9),                 # the newest move and its own split
                          ("06", "CW", 7512.0, 7492.0, 1, "06", 6)])
        self.assertEqual(sum(c["n"] for c in got), len(ch))                          # no move is lost

    def test_a_wall_moved_by_the_etf_conversion(self):
        part = lambda b, a, oi, pr, etf, iv: dict(before=b, after=a, oi=oi, price=pr, etf=etf, iv_time=iv)
        c = {"what": "CW", "frm": 27925, "to": 27920, "why": {"kind": "strike", "measure": "call", "px": [27300.0, 27312.4],
             "new": part(0.0, 2.2409e9, 0.0, 0.0, 2.323e9, -8.21e7), "old": part(2.338e9, 4.3e7, 0.0, 1e6, -2.3244e9, 2.84e7)}}
        self.assertEqual(self.page([c])[0],
                         "27,920 call gamma $0M → $2.24B: ETF conversion +$2.32B, IV and time -$82M. "
                         "27,925 $2.34B → $43M: ETF conversion -$2.32B, IV and time +$28M, price (+12 pts) +$1M; "
                         "open interest unchanged.")

    def test_a_crossing_in_points_and_open_interest_that_moved(self):
        c = {"what": "ZG", "frm": 27194.5, "to": 27215.0, "why": {"kind": "crossing", "px": [27300.0, 27300.2],
             "before": 27194.5, "after": 27215.0, "oi": 1.2, "price": -0.02, "etf": -2.69, "iv_time": 22.0}}
        self.assertEqual(self.page([c])[0], "IV and time +22.0 pts, ETF conversion -2.7 pts, open interest +1.2 pts.")

    def test_the_steps_left_out_are_counted_by_level(self):
        src = "\n".join(["const esc = x => x, market = 'NQ';", cut(r"\nfunction chgSteps\(S, nm\)\{\n.*?\n\}\n"),
                         "console.log(JSON.stringify([chgSteps({ratio_steps: {P1: 1, PW: 24}}, {PW: 'Put wall'}), chgSteps({}, {}), chgSteps(null, {})]));"])
        got = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertIn("Left out: 25 one-strike steps (Put wall 24, P1 1). The QQQ ratio alone", got[0])
        self.assertEqual(got[1:], ["", ""])

    def test_a_band_to_one_side_of_its_level_says_so(self):
        src = "\n".join(["const esc = x => x, num = x => String(Math.round(x)), tmET = () => '1:38 PM', ckBandHeld = () => '', CK_GROUP = {oi: 'OI'};",
                         "const ckBandFor = (b, r) => b.levels[r];", cut(r"\nfunction ckBandLine\(.*?\n\}\n"),
                         "const b = {draws: 400, asof: '2026-12-23T18:38:08Z', levels: {PW: {point: 27642.25, p10: 27844.25, p90: 27965.5, most: 'oi'},"
                         " C1: {point: 28056.5, p10: 28056.5, p90: 28056.5}, P1: {point: 28100, p10: 27844, p90: 27966, most: 'iv'}}};",
                         "console.log(JSON.stringify(['PW', 'C1', 'P1'].map(r => ckBandLine(b, r, 196))));"])
        pw, c1, p1 = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertIn("band 27844–27966 ↑</span>", pw)
        self.assertIn("the level sits below its own band: on past sessions open interest near the price grew", pw)
        self.assertNotRegex(c1, "[↑↓]|own band")
        self.assertIn("band 27844–27966 ↓</span>", p1)
        self.assertIn("the inputs that can move it", p1)

    def test_a_level_with_next_to_nothing_behind_it_is_thin(self):
        src = "\n".join([cut(r"\nconst num = [^\n]*"), cut(r"\nconst THIN = [^\n]*"), cut(r"\nfunction thinLevels\(M\)\{\n.*?\n\}\n"),
                         "const x = v => ({price: 1, value: v}), M = (call, put) => ({extras: {nearest: {ranked: {call: call.map(x), put: put.map(x)}}}});",
                         # NQ, 23 Dec 2026, 1:44 PM ET; a morning book; the mirror case; no levels at all
                         "console.log(JSON.stringify([thinLevels(M([1726.7e6, 553.6e6], [-8.92e6, -0.5e6])), thinLevels(M([600e6], [-275e6])),"
                         " thinLevels(M([10e6], [-900e6])), thinLevels({}), thinLevels(undefined), thinLevels({extras: {nearest: {ranked: {call: [{price: 1}], put: []}}}})]));"])
        got = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(got, [{"P1": "0.5% of C1", "P2": "<0.1% of C1"}, {}, {"C1": "1.1% of P1"}, {}, {}, {}])

    def test_unavailable_and_absent(self):
        got = self.page([{"what": "C1", "frm": 1, "to": 2, "why": {"unavailable": "the first expiry changed between the two passes"}},
                         {"what": "C1", "frm": 1, "to": 2}])
        self.assertEqual(got, ["Split unavailable: the first expiry changed between the two passes.", None])

    def test_the_help_states_the_order(self):
        body = cut(r"\n  changes: \{title: \"What changed today\".*?\n  glossary:")
        order = [body.index(w) for w in ("<b>contracts in or out</b> first", "then <b>open interest</b>", "then <b>price</b>",
                                         "then the <b>ETF conversion</b>", "the contracts that joined", "last <b>IV and time</b>")]
        self.assertEqual(order, sorted(order))


if __name__ == "__main__":
    unittest.main()
