"""Level history reads the Alpha Ledger's own rows (21 Dec 2026): one plan per session, whichever option chain made it.

Until then the page merged four records by itself, with its own order, so it could show another plan for a day than the
page that grades it. The pick is trackrecord/joined.py's (tests/test_joined.py); here: one market, newest first, the
days no record saved counted in the header with the dates on hover, a borrowed day tagged.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "dashboard" / "assets" / "app.js").read_text(encoding="utf-8")
HTML = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")


def rows(rec, market="NQ"):
    line = re.search(r"^const lhRows = .*$", JS, re.M).group(0)
    src = "\n".join([line, f"const m = lhRows({json.dumps(rec)}, {json.dumps(market)});",
                     "console.log(JSON.stringify({rows: m.rows.map(s => [s.session, s.source, s.plan.zg]), "
                     "gaps: m.gaps.map(s => s.session)}))"])
    return json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)


def s(day, zg=None, source=None, market="NQ", status=None):
    return {"session": day, "market": market, "source": source, "status": status or ("graded" if zg else "missed"),
            "plan": {"zg": zg} if zg else None}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Rows(unittest.TestCase):
    def test_newest_first_with_its_source(self):
        out = rows({"sessions": [s("2026-11-20", 1, "cboe"), s("2026-12-08", 2, "tradier"), s("2026-11-25", 4, "occ")]})
        self.assertEqual(out, {"rows": [["2026-12-08", "tradier", 2], ["2026-11-25", "occ", 4], ["2026-11-20", "cboe", 1]], "gaps": []})

    def test_gaps_are_inside_the_range_and_not_pending(self):
        out = rows({"sessions": [s("2026-10-20"), s("2026-10-21", 1, "cboe"), s("2026-10-22"), s("2026-10-23", 2, "cboe"),
                                 s("2026-10-26", status="pending")]})
        self.assertEqual(out["gaps"], ["2026-10-22"])          # 20 Oct is before the first plan; 26 Oct is today

    def test_one_market_only_and_nothing_loaded(self):
        self.assertEqual(rows({"sessions": [s("2026-12-08", 1, "occ"), s("2026-12-08", 9, "occ", "ES")]}, "ES")["rows"], [["2026-12-08", "occ", 9]])
        self.assertEqual(rows(None), {"rows": [], "gaps": []})


class Page(unittest.TestCase):
    def test_no_missing_paragraph_or_note_under_the_table(self):
        self.assertNotIn("Missing: ${gaps.map(", JS)
        self.assertNotIn("lhNote", JS + HTML)

    def test_the_days_not_saved_are_counted_in_the_header_with_the_dates_on_hover(self):
        self.assertIn('${gaps.length} not saved</span>', JS)
        self.assertIn("No calculation from before the open was saved for ${gaps.map(s => day(s.session)).join(", JS)

    def test_borrowed_days_are_tagged_and_the_help_says_where_each_day_comes_from(self):
        self.assertIn('LH_TAG = {tradier: "Tradier", occ: "estimate"}', JS)
        self.assertIn("<td>${esc(day(s.session))}${tag(s)}</td>", JS)
        self.assertIn("<b>Where each day comes from.</b>", JS)

    def test_chart_dates_are_spaced_from_the_newest_day(self):
        self.assertIn("if((ss.length - 1 - i) % Math.max(1, Math.ceil(ss.length / Math.max(2, Math.floor((W - pl - pr) / 70)))) === 0)", JS)
        self.assertNotIn("=== 0 || i === ss.length - 1)", JS)

    def test_the_page_never_asks_for_a_single_record(self):       # one record, one request; hosted, its public copy
        self.assertNotIn("/api/trackrecord", JS)
        self.assertIn('track: "data/alpha-ledger.json"', JS)


if __name__ == "__main__":
    unittest.main()
