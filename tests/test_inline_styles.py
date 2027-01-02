"""Phase 6 of the 2040 redesign: static inline styles live in terminal.css as classes; only data-driven ones (a colour
from a variable, a width or position in %, a custom property) stay inline. Every class the page's code uses for colour exists."""
import re
import unittest
from pathlib import Path
from gexpro.site import page_css, page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()
CSS = page_css()


class InlineStyles(unittest.TestCase):
    def test_the_count_does_not_grow(self):
        lines = [l for l in JS.splitlines() if re.search(r"style=|\.style\b", l)]
        # 58: the page bar's measured height (7 Dec 2026); +4: the Cockpit replay's frozen heights, measured px (18-19 Dec 2026);
        # +2: the Sandbox tiles' spans and order from the saved layout, and the dragged tile's offset (19 Dec 2026)
        # +2: a brief's positioning bars, their width and position in %, and the live figures' label colour, that of the line
        # each one names (21 Dec 2026)
        # +2: the Alpha Ledger's strip: its number of days, and how many days each option chain spans (21 Dec 2026)
        # +1: the Bias headline's colour, that of the gamma side it names (23 Dec 2026)
        # +3: the Cockpit's price map: its bands, ticks and names at their prices (24 Dec 2026)
        # +8: the Cockpit's session timeline: its marks, hours, cash session, sides of zero gamma and playhead at their times (24 Dec 2026)
        # +1: the price's mark on that map, moved at each trade (28 Dec 2026)
        # +1: the word REPLAY's place, under the page's bar as high as it is just then (29 Dec 2026)
        # +1: how far the words beside the small regime curve run: that curve's measured width, px (1 Jan 2027)
        self.assertLessEqual(len(lines), 83, "a new inline style: use a class in terminal.css unless the value is data")

    def test_no_static_colour_or_display_toggle(self):
        self.assertNotRegex(JS, r'style="color:var\(--[a-z0-9]+\)"')         # a fixed colour is a class
        self.assertNotIn(".style.opacity", JS)                                 # tooltips go through tipAt
        self.assertNotIn('.style.display = ', JS)                              # toggles use the hidden attribute

    def test_tooltips_show_with_a_class(self):
        self.assertIn('const tipAt = (el, x, y) => { el.classList.add("on");', JS)
        self.assertIn(".tip.on{opacity:1}", CSS)


class ColourClasses(unittest.TestCase):
    def test_every_colour_class_used_exists(self):
        used = set(re.findall(r'\bc-(pos|neg|zg|ink2|ink3|good|bad|warn|mp)\b', JS))
        for k in used:
            self.assertRegex(CSS, r"\.c-%s(\.c-%s)?\{color:var\(--%s\)" % (k, k, k), k)

    def test_they_beat_a_containers_bold_colour(self):
        # 2026-11-21 review: ".tk b{color:var(--ink2)}" outranked ".c-pos" and the ticker's walls lost their colour
        self.assertIn(".tk b{", CSS)
        for k in ("pos", "neg", "good", "bad"):
            self.assertIn(f".c-{k}.c-{k}{{color:var(--{k})}}", CSS)


if __name__ == "__main__":
    unittest.main()
