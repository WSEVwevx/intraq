"""The middle regime is "No clear regime" everywhere (owner, 22 Dec 2026). Before, the ticker said "~GAMMA", the Levels card
"Balanced" and the tables "indeterminate"; and never "FLIP", the Live table's name for the 0DTE flip level."""
import unittest
from gexpro.site import page_js

JS = page_js()


class TickerRegime(unittest.TestCase):
    def test_the_three_states(self):
        self.assertIn('const rg = {POSITIVE: "+GAMMA", NEGATIVE: "-GAMMA", INDETERMINATE: "NO CLEAR"}[s.regime] || "-";', JS)
        self.assertIn('INDETERMINATE:["No clear regime","~","var(--ink3)"', JS)
        self.assertIn('INDETERMINATE: "no clear regime"})[r]', JS)            # regWord: every other place
        # the Cockpit's two-market view said "+γ" in blue for a market with no clear regime (fixed 23 Dec 2026)
        self.assertNotIn('=== "NEGATIVE" ? "−γ" : "+γ"', JS)
        self.assertNotRegex(JS.replace("(in )?balanced gamma", ""), r'"Balanced"|balanced gamma|~GAMMA')   # a saved brief's old word, replaced as it is drawn

    def test_flip_means_only_the_0dte_flip(self):
        self.assertNotIn('INDETERMINATE: "FLIP"', JS)
        self.assertIn('["FLIP", "", (s, lv) => lv.flip]', JS)
        self.assertIn('name = nm || flipName(Date.now(), (s.extras || {}).nearest) + ", first expiry"', JS)      # "0DTE" only on its own day
