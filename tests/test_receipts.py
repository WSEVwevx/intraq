"""Receipts (owner, 21 Dec 2026: one tab from Track record and Backtesting): nothing is lost, old ways in still work."""
import re
import unittest
from pathlib import Path

DASH = Path(__file__).resolve().parents[1] / "dashboard"
HTML = (DASH / "index.html").read_text(encoding="utf-8")
JS = (DASH / "assets" / "app.js").read_text(encoding="utf-8")
CSS = (DASH / "assets" / "terminal.css").read_text(encoding="utf-8")


class TestReceipts(unittest.TestCase):
    def test_one_tab_three_parts(self):
        side = HTML[HTML.index('id="pages"'):HTML.index('id="pagebar"')]
        self.assertIn("<span>Receipts</span><kbd>RCPT</kbd>", side)
        self.assertNotIn('data-p="backtest"', side)
        parts = re.findall(r'<button role="tab" aria-selected="false" data-r="(\w+)">([^<]+)<', HTML)
        self.assertEqual(parts, [("record", "Live record"), ("tests", "Edge tests"), ("past", "Past levels")])
        self.assertIn('const RECEIPTS = {record: "track", tests: "backtest", past: "backtest"};', JS)

    def test_the_old_codes_open_their_part(self):
        for code, run in (("TRK", 'setPage("track")'), ("BT", 'setPage("backtest")'), ("PASTES", "showPastes")):
            line = next(x for x in JS.splitlines() if x.strip().startswith(f'{{code: "{code}"'))
            self.assertIn(run, line)
        self.assertIn('function showPastes(){ setPage("backtest", "past"); }', JS)

    def test_saved_tiles_still_find_their_cards(self):
        # Sandbox layouts keep card ids: none was renamed, and a tile never hides its card for being in another part
        view = HTML[HTML.index('id="backtestView"'):HTML.index('id="quantView"')]
        cards = dict(re.findall(r'data-card="(backtest\.[\w-]+)"( data-rc="past")?', view))
        self.assertEqual({c for c, p in cards.items() if p}, {"backtest.archive", "backtest.weeks", "backtest.pastes"})
        self.assertEqual({c for c, p in cards.items() if not p}, {"backtest.verdict", "backtest.sample", "backtest.levels-vs-random",
                                                                  "backtest.splits", "backtest.rules", "backtest.vix-spx"})
        self.assertEqual(len(re.findall(r'data-card="track\.', HTML)), 13)
        self.assertIn('if(p === "backtest" && !EMBED) $("backtestView").dataset.part = part;', JS)
        self.assertIn('b.dataset.p === "track" ? ["track", "backtest"]', JS)

    def test_a_past_levels_tile_opens_past_levels(self):
        self.assertIn("return {card: c.dataset.card, page: pg, part: c.dataset.rc,", JS)
        self.assertIn("setPage(c.page, c.part); };", JS)

    def test_explain_follows_the_part(self):
        self.assertIn('p === "backtest" && rcPart === "past" ? "pastes" : PAGE_HELP[p] || "regime"', JS)
        self.assertEqual(JS.count("PAGE_HELP["), 1)                      # every way to Explain goes through pageHelp

    def test_no_text_names_the_old_tabs(self):
        for text in ("Track record page", "Backtesting page", "Backtesting tab", ">Backtesting<", ">Track record<"):
            self.assertNotIn(text, HTML + JS + (DASH / "assets" / "library.js").read_text(encoding="utf-8"), text)


if __name__ == "__main__":
    unittest.main()
