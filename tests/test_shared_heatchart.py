"""The heatmap chart is one function that both the Heatmap tab and the Cockpit call (notes: cockpit PR 1).

The Heatmap tab must keep its own settings: its span, its levels and VWAP toggles, and a full redraw after a resize.
"""
import pathlib
import re
import unittest
from gexpro.site import page_js

JS = page_js()


class SharedHeatChart(unittest.TestCase):
    def test_one_chart_function(self):
        self.assertEqual(len(re.findall(r"\bfunction heatChart\(", JS)), 1)
        self.assertEqual(len(re.findall(r"addCandlestickSeries\(\{upColor: lcVar\(\"--good\"\)", JS)), 1)

    def test_the_heatmap_tab_keeps_its_settings(self):
        self.assertIn('const HMC = heatChart($("hmChart"), $("hmTip"), $("hmMsg"), {data: () => hm, span: () => hmSpan, showLv: () => hmShowLv, '
                      'showVw: () => hmShowVw, redraw: () => renderHeatmap(),\n  est: h => h._key === market + hmTf ? estBars(h) : [], now: (px, end) => ckTagPx(px, end)});', JS)

    def test_no_chart_state_outside_the_function(self):
        body = JS.split("function heatChart(", 1)[1].split("\n}\n", 1)[0]
        rest = JS.replace(body, "")
        for name in ("hmChart", "hmCandles", "hmPrim", "hmVw", "hmMarket", "hmReset"):
            self.assertNotRegex(rest, r"\b%s\b(?!\")" % name, name)

    def test_another_markets_chart_never_stands_in_while_one_loads(self):
        # 23 Dec 2026: with a slow load, ES's candles and level tags stood beside NQ's ladder, and a click on "Levels"
        # titled ES's chart "NQ futures"
        fn = lambda n: JS.split(f"function {n}(", 1)[1].split("\n}\n", 1)[0]
        for name, hold, ask in (("loadHeatmap", "if(hm && hm._key !== want){ HMC.hold(", "await hmGet("),
                                ("ckFetch", "if(ckHm && ckHm._key !== want) CKC.hold(", "await okJson(")):
            self.assertLess(fn(name).index(hold), fn(name).index(ask), name)
        self.assertLess(fn("renderHeatmap").index("hm._key !== market + hmTf"), fn("renderHeatmap").index("HMC.draw()"))
        self.assertIn('el.classList.remove("hm-wait");', fn("heatChart"))
        css = (pathlib.Path(__file__).resolve().parents[1] / "dashboard" / "assets" / "terminal.css").read_text(encoding="utf-8")
        self.assertIn(".hm-wait>:not(.hm-msg){visibility:hidden}", css)

    def test_a_page_draws_only_itself(self):
        # 24 Dec 2026: every switch and update of any page also drew the hidden Levels page (0.1 to 0.2 s), and opening the
        # Cockpit drew it twice and fetched its chart twice
        fn = lambda n: JS.split(f"function {n}(", 1)[1].split("\n}\n", 1)[0]
        block = fn("render").split('if(page === "levels"){', 1)[1].split("\n  }\n", 1)[0]
        for name in ("lvDraw", "renderMaxPain", "renderExpiry"):
            self.assertEqual((fn("render").count(name + "("), block.count(name + "(")), (1, 1), name)
        for name in ("renderHero", "renderPlan", "renderLevelMap", "renderLadder", "renderChart", "renderStats"):
            self.assertEqual((fn("render").count(name + "("), fn("lvDraw").count(name + "(")), (0, 1), name)
        self.assertIn('if(page === "levels" || page === "ladder"){', fn("ckTick"))
        self.assertIn('if(page !== "levels") return;', fn("renderLevelHistory"))
        # Bias and Briefings read the record it loads; no other page asks for it (29 Dec 2026: the Cockpit's start did, twice)
        self.assertIn("  if(LH_PAGES.includes(page)) loadLevelHistory();\n", fn("render").split('if(page === "levels"){', 1)[0])
        self.assertIn('const LH_PAGES = ["levels", "bias", "briefings"];', JS)
        self.assertEqual(fn("ckFetch").count("await okJson("), 1)
        self.assertIn("ckAsked !== market", fn("render"))
        self.assertNotIn("renderCockpit()", fn("loadCockpit"))

    def test_the_heat_reads_its_owner_settings(self):
        prim = JS.split("class HeatPrimitive {", 1)[1].split("\n}\n", 1)[0]
        self.assertNotIn("hmShowLv", prim)
        self.assertIn("this.cfg.showLv()", prim)


if __name__ == "__main__":
    unittest.main()
