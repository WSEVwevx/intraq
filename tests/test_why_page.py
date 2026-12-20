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
