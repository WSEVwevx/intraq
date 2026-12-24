"""A frozen brief says "Yesterday, graded" only when the graded session was the day right before it.

Hosted sweep, 28 Nov 2026: the NY AM briefs of Nov 23-27 were frozen before briefs carried a gap flag, so they kept "Yesterday, graded" for
Fri Nov 20. And 24 Dec 2026: every Monday's brief said it over Friday's grade."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "dashboard" / "assets" / "app.js").read_text(encoding="utf-8")


def piece(head):
    return head + JS.split(head, 1)[1].split("\n}\n", 1)[0] + "\n}"


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class GapLabel(unittest.TestCase):
    def gap(self, y, session):
        src = piece("function yGap(y, session){") + f"\nconsole.log(JSON.stringify(yGap({json.dumps(y)}, {json.dumps(session)})))"
        return json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)

    def test_the_day_before_is_yesterday(self):
        self.assertFalse(self.gap({"session": "2026-12-22"}, "2026-12-23"))

    def test_an_earlier_day_is_the_last_session(self):
        self.assertTrue(self.gap({"session": "2026-12-18"}, "2026-12-21"))      # Friday's grade on Monday
        self.assertTrue(self.gap({"session": "2026-11-25"}, "2026-11-27"))      # over Thanksgiving
        self.assertTrue(self.gap({"session": "2026-11-20"}, "2026-11-27"))      # a week old

    def test_the_briefs_own_flag_wins_and_nothing_known_says_nothing(self):
        self.assertTrue(self.gap({"session": "2026-12-22", "gap": True}, "2026-12-23"))
        self.assertFalse(self.gap(None, "2026-11-27"))
        self.assertFalse(self.gap({"session": "2026-12-18"}, None))

    def test_the_label_uses_it(self):
        self.assertIn('yGap(m.yesterday, session) ? "Last session, graded"', JS)
        self.assertIn("briefMarket2(m, ((brief.score || {}).grades || {})[bid], b.kind, b.session)", JS)


if __name__ == "__main__":
    unittest.main()
