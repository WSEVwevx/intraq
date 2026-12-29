"""The hedging calendar (News A6): every date from exchange rules (gexsys/marketcal.py), checked against Cboe's
published VIX settlement dates and the holiday cases, the window the page reads, and the page's own line in node."""
import json
import re
import shutil
import subprocess
import unittest
from datetime import date, datetime
from pathlib import Path

from gexsys.component import hedging
from gexsys import marketcal as mc
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]


class Rules(unittest.TestCase):
    def test_vix_settlement_2025_as_cboe_published(self):
        want = ["2025-01-22", "2025-02-19", "2025-03-18", "2025-04-16", "2025-05-21", "2025-06-18", "2025-07-16",
                "2025-08-20", "2025-09-17", "2025-10-22", "2025-11-19", "2025-12-17"]
        self.assertEqual([mc.vix_expiry(2025, m).isoformat() for m in range(1, 13)], want)

    def test_holidays_move_a_date_to_the_trading_day_before(self):
        self.assertEqual(mc.quarterly_expiry(2025, 4), date(2025, 4, 17))      # Good Friday 18 Apr 2025
        self.assertEqual(mc.quarterly_expiry(2026, 6), date(2026, 6, 18))      # Juneteenth, Friday 19 Jun 2026
        self.assertEqual(mc.vix_expiry(2026, 5), date(2026, 5, 19))            # 30 days before Thu 18 Jun: a Tuesday
        self.assertEqual(date(2028, 9, 30).weekday(), 5)
        self.assertEqual(mc.quarter_end(2028, 9), date(2028, 9, 29))           # a Saturday quarter end: the Friday
        self.assertEqual(mc.quarter_end(2026, 12), date(2026, 12, 31))

    def test_the_window_from_a_saturday(self):
        got = [(d["date"], d["kind"]) for d in mc.hedging_dates(date(2026, 12, 19), 100)]
        self.assertEqual(got, [("2026-12-31", "collar"), ("2027-01-15", "opex"), ("2027-01-20", "vix"),
                               ("2027-02-17", "vix"), ("2027-02-19", "opex"), ("2027-03-11", "roll"),
                               ("2027-03-17", "vix"), ("2027-03-19", "quad")])

    def test_today_counts_and_same_day_order_is_fixed(self):
        got = mc.hedging_dates(date(2026, 12, 18), 0)
        self.assertEqual([d["kind"] for d in got], ["quad"])                 # 18 Dec 2026 was quad witching
        self.assertIn("rebalance", got[0]["label"])

    def test_the_route(self):
        r = hedging(datetime(2026, 12, 19, 23, 30, tzinfo=mc.NY))
        self.assertEqual(r["dates"][0]["date"], "2026-12-31")
        self.assertIn("exchange rules", r["source"])
        self.assertTrue(r["as_of"].startswith("2026-12-19T23:30"))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Line(unittest.TestCase):
    def test_the_next_four_from_today_with_today_marked(self):
        js = page_js()
        fn = re.search(r"\nfunction hedgeLine\(now\)\{\n.*?\n\}\n", js, re.S)
        esc = re.search(r"\nconst esc = [^\n]*", js)
        self.assertIsNotNone(fn, "hedgeLine moved: update this test")
        hedge = {"dates": mc.hedging_dates(date(2026, 12, 18), 60)}
        src = (esc.group(0) + '\nconst ET = {timeZone: "America/New_York"};\n' + f"let hedge = {json.dumps(hedge)};"
               + fn.group(0) + "\nconsole.log(JSON.stringify([hedgeLine(Date.parse('2026-12-18T15:00:00Z')),"
               " hedgeLine(Date.parse('2026-12-19T15:00:00Z'))]));")
        today, sat = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertIn("Fri, Dec 18</b> quad witching (today)", today)
        self.assertEqual(today.count("<b class"), 4)
        self.assertNotIn("Dec 18", sat)
        self.assertIn("Thu, Dec 31</b> JPM collar reset", sat)
        self.assertIn('title="quarter end: the JPMorgan Hedged Equity collar resets', sat)
        self.assertNotIn("SPX options position", sat + js)                    # it left the SPX chain in March 2026: no level holds it


class Space(unittest.TestCase):
    def test_the_line_keeps_room_for_two_rows(self):
        # measured on the hosted site 20 Dec 2026: one row at 1920 px (18.75 px), two at 1366 and 900 (41.5 px); the
        # room is kept before the dates load, so the calendar below does not move
        css = (Path(__file__).resolve().parent.parent / "dashboard/assets/terminal.css").read_text(encoding="utf-8")
        self.assertGreaterEqual(int(re.search(r"\.hedge-line\{[^}]*min-height:(\d+)px", css).group(1)), 42)


if __name__ == "__main__":
    unittest.main()
