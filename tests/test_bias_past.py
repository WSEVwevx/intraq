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


class Drawn(unittest.TestCase):
    def test_the_price_counts_for_the_axis_and_has_its_legend(self):
        self.assertIn("...pp];", DRAW)
        self.assertIn('$("biasPast").hidden = past.length < 2', DRAW)
        self.assertIn('id="biasPast"', (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
