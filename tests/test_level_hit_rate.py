"""Each level's hit rate on the Levels plan (Phase 5, owner 19 Dec 2026): the page's own hitText, run in node on a study
payload, shows counts only below HIT_MIN touches and the share from there; the study row keeps its counts below 20."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()


def payload(rows, sessions=7):
    return {"series": {"name": "Tradier record (this PC)"},
            "markets": {"NQ": {"data_through": "2026-12-18", "level_reaction": [dict(type=t, sessions=sessions, outcomes=o) for t, o in rows]}}}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class HitText(unittest.TestCase):
    def run_page(self, planHit, names):
        m = re.search(r"\nconst HIT_MIN = (\d+);\n", JS)
        fn = re.search(r"\nfunction hitText\(market, name\)\{\n.*?\n\}\n", JS, re.S)
        self.assertIsNotNone(m, "HIT_MIN moved: update this test")
        self.assertIsNotNone(fn, "hitText moved: update this test")
        src = (f"const HIT_MIN = {m.group(1)};\nlet planHit = {json.dumps(planHit)};" + fn.group(0)
               + f"\nconsole.log(JSON.stringify({json.dumps(names)}.map(n => hitText('NQ', n))));")
        return json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)

    def test_counts_only_below_fifteen_then_the_share(self):
        p = payload([("P1", {"reject": 1, "break": 1, "stall": 0}), ("CW", {"reject": 9, "break": 4, "stall": 2}),
                     ("ZG", {"reject": 0, "break": 0, "stall": 0}), ("C1", {"reject": 2, "break": 1, "stall": 1})])
        p["markets"]["NQ"]["level_reaction"].append(dict(type="PW", sessions=7, outcomes={"reject": 1, "break": 1, "stall": 0}))
        got = self.run_page(p, ["PW", "CW", "ZG", "C1", "P1", "Ab1", "Ab3"])
        # C1, P1 and Ab1: the study's are the all-expiry ranking's strikes, the page's the first expiry's (23 Dec 2026)
        self.assertEqual([g and g["txt"] for g in got], ["turned 1 of 2", "turned 9 of 15 (60%)", "no touch yet", None, None, None, None])
        self.assertIn("the share shows from 15 touches", got[0]["tip"])
        self.assertNotIn("the share shows", got[1]["tip"])
        self.assertIn("7 sessions of the Tradier record (this PC), through Dec 18, 2026", got[1]["tip"])
        self.assertIn("A count, not a forecast", got[2]["tip"])
        self.assertIn("PW: 1 of its 2 first touches after 9:30 AM ET turned price back within 60 minutes", got[0]["tip"])
        self.assertIn("not when it had jumped over it before the open", got[0]["tip"])
        self.assertNotIn("rebuilt", got[0]["tip"])
        p["markets"]["NQ"].update(sessions=37, rebuilt=4)
        self.assertIn("; 4 of 37 sessions are rebuilt days; the share shows", self.run_page(p, ["PW"])[0]["tip"])

    def test_no_study_no_text(self):
        self.assertEqual(self.run_page(None, ["PW"]), [None])
        self.assertEqual(self.run_page({"markets": {}}, ["PW"]), [None])


class Help(unittest.TestCase):
    def test_the_help_states_the_threshold(self):
        n = int(re.search(r"\nconst HIT_MIN = (\d+);\n", JS).group(1))
        h = JS[JS.index("  plan: {title"):JS.index("\n  level_map: {title")]
        self.assertIn(f"Below {n} touches it shows the counts only; the share appears from {n}.", h)
        self.assertIn("studies/level_reaction/v2.json", h)


if __name__ == "__main__":
    unittest.main()
