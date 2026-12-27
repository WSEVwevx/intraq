"""The News page's top card (3 Dec 2026): the next high/medium US release, the move priced in, and the week strip with
one dot per release. The dots are <i> elements, so they need display:inline-block or their size is ignored (the first
build showed an empty strip)."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()
CSS = (ROOT / "dashboard" / "assets" / "terminal.css").read_text(encoding="utf-8")
HTML = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")


class NewsHero(unittest.TestCase):
    def test_the_card_has_its_place(self):
        self.assertIn('<div id="newsHero" class="news-hero"></div>', HTML)
        self.assertIn("function newsHero(nh, now){", JS)

    def test_week_dots_are_visible(self):
        self.assertIn('<i class="dot ${e.impact === "High" ? "bad" : "warn"}', JS)
        rule = re.search(r"\.nh-week \.dot\{([^}]*)\}", CSS)
        self.assertIsNotNone(rule)
        self.assertIn("display:inline-block", rule.group(1))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class FedTile(unittest.TestCase):
    MEETING = {"start": "2027-01-26", "end": "2027-01-27", "blackout_start": "2027-01-16", "blackout_until": "2027-01-28", "in_blackout": False}

    def tile(self, **fed):
        need = [re.search(rf"\n(?:const|let) {n} = [^\n]*", JS).group(0) for n in ("ET", "esc", "link", "mcWord", "dayS", "etStamp", "dayN")]
        src = "\n".join([*need, re.search(r"\nconst tile = .*?`;\n", JS, re.S).group(0), re.search(r"\nfunction fedTile\(f, now\)\{\n.*?\n\}\n", JS, re.S).group(0),
                         f"console.log(fedTile({json.dumps({'press': {'time': '2026-12-16T19:00:00Z', 'title': 'Statement'}, **fed})}, Date.parse('2026-12-27T15:00:00Z')));"])
        return subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout

    def test_a_kept_meeting_date_says_that_the_last_read_failed(self):
        self.assertNotIn("last try failed", self.tile(meeting=self.MEETING))
        for err in ({"meeting_error": "HTTP 500"}, {"error": "HTTP 500"}):
            got = self.tile(meeting=self.MEETING, **err)
            self.assertIn("30 days", got)
            self.assertIn('title="HTTP 500">federalreserve.gov <b class="c-warn">last try failed</b>', got)
        none = self.tile(meeting=None, meeting_error="HTTP 500")
        self.assertEqual((none.count("HTTP 500"), "Next FOMC unavailable: HTTP 500" in none), (1, True))


if __name__ == "__main__":
    unittest.main()
