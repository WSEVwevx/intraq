"""Medium and low defects from the hosted audit of 2026-11-20: pages that ignored the market switch, a label cut off
the Bias chart, heatmap day labels drawn on top of each other, placeholder heights from before the redesign, and four
labels under 4.5:1."""
import re
import unittest
from pathlib import Path
from gexpro.site import page_css, page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()
CSS = page_css()
HTML = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")


class MarketSwitch(unittest.TestCase):
    def test_track_backtest_and_studies_follow_the_site_market(self):
        fn = JS.split("function setMarket(m){", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("trkM = btM = stM = m;", fn)
        for k in ('store.set("gex.trkm", m)', 'store.set("gex.btm", m)', 'store.set("gex.stm", m)',
                  'if(trk && page === "track") renderTrack();', 'if(studies && page === "backtest") renderStudies();'):
            self.assertIn(k, fn)


class Charts(unittest.TestCase):
    def test_a_bias_label_too_long_for_the_margin_uses_short_names(self):
        self.assertIn("const fits = t => t.length * 6.4 <= padR - 12;", JS)
        self.assertIn("return fits(t) ? t : `${names.map(n => SHORT[n] || n).join(\" · \")} ${num(p,0)}`;", JS)
        # the ES label of 2026-11-20 does not fit the 132 px desktop margin in full, and does in short
        self.assertGreater(len("Call wall · Abs gamma 7,017") * 6.4, 132 - 12)
        self.assertLessEqual(len("CW · AG 7,017") * 6.4, 132 - 12)

    def test_heatmap_day_labels_never_overlap_each_other_or_the_gex_label(self):
        self.assertIn("x0 = openX(X, w, 4 * hr, gexX, labEnd);", JS)         # where it may stand: tests/test_level_lines.py runs it
        self.assertIn("if(x0 != null){ ctx.fillText(txt, x0, fs + 2 * vr); labEnd = x0 + w; }", JS)
        self.assertIn("gx0 != null && hm._profile && !this.cfg.weight && W / hr - gx0 - 6 >= 50 ? gx0 * hr : Infinity;", JS)


class Heights(unittest.TestCase):
    def test_every_page_reserves_at_least_one_height_per_card(self):
        m = re.search(r"const DEFAULT_H = \{wide: (\{.*?\}),\s+narrow: (\{.*?\})\};", JS, re.S)
        idx = [(x.start(), x.group(1)) for x in re.finditer(r'<div id="(\w+View)"', HTML)] + [(len(HTML), None)]
        for block in m.groups():
            got = {k: v.split(",") for k, v in re.findall(r"(\w+View):\[([\d,]+)\]", block)}
            for (s, view), (e, _) in zip(idx, idx[1:]):
                self.assertGreaterEqual(len(got[view]), len(re.findall(r'class="card\b', HTML[s:e])), view)

    def test_the_heights_say_when_they_were_measured(self):
        self.assertIn("every page re-measured 2026-12-23", JS)


class Contrast(unittest.TestCase):
    def test_small_coloured_labels_use_ink(self):
        self.assertIn(".plan-sc em{font-style:normal;font:700 var(--fs-xs) var(--mono);color:var(--ink2);", CSS)
        self.assertIn('<span class="tag" style="border-color:${R[2]}">', JS)
        self.assertNotRegex(JS, r'class="tag" style="color:')
        self.assertIn("// ink: --em text read 4.4:1 in light", JS)


class Times(unittest.TestCase):
    def test_the_screener_future_says_when_it_was_fetched(self):
        # the price's own time first (on a Sunday, Friday's close is not "fetched 4:28 PM"); the fetch time only when
        # Yahoo gave none; both carry their day when it is not today (tmET)
        self.assertIn('const fAt = F && F.time ? ` · ${tmET(Date.parse(F.time))} ET` : scr.fetched ? ` · fetched ${tmET(Date.parse(scr.fetched))} ET` : "";', JS)
        self.assertIn('${market} future${fAt}', JS)
        self.assertIn('F = q && q.time && tapeEve(q.time) ? {...q, change: null', JS)          # the tape's rule for the evening (30 Dec 2026)
        self.assertIn('F.change == null || noChange(F) ? `<span class="dim">${esc(F.note || (F.change == null ? "change unavailable" : "no change to show: shut since then"))}</span>`', JS)
        self.assertIn("const when = tmET(Date.parse(scr.prices_asof || scr.fetched));", JS)


if __name__ == "__main__":
    unittest.main()
