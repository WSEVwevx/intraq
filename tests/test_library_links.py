"""Library links both ways (owner, STOP 2 B4, 19 Dec 2026): every formula lesson links to its section of
docs/METHODOLOGY.md, and that section exists; the anchor is GitHub's own; each lesson lists its glossary terms and
the Explain panels that suggest it."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()
LIBJS = (ROOT / "dashboard" / "assets" / "library.js").read_text(encoding="utf-8")
METHOD = (ROOT / "docs" / "METHODOLOGY.md").read_text(encoding="utf-8")
HEADINGS = [m.group(1).strip() for m in re.finditer(r"^#{2,3} (.+?)\r?$", METHOD, re.M)]
# GitHub's anchors for these headings, read from its own render of docs/METHODOLOGY.md (contents API, HTML) on
# 20 Dec 2026: the slug rule in dashboard/js/library.js must give exactly these
GITHUB = {
    "4a-2. Overnight: the close's options at the futures' price (`basis.futures_implied`, since 8 Dec 2026)":
        "4a-2-overnight-the-closes-options-at-the-futures-price-basisfutures_implied-since-8-dec-2026",
    "3. Positioning assumption (the dominant source of model risk)": "3-positioning-assumption-the-dominant-source-of-model-risk",
    "Second-order exposures (`extras.greek_exposures`)": "second-order-exposures-extrasgreek_exposures",
    "Additional levels (`gexsys/extras.py`)": "additional-levels-gexsysextraspy",
    "7. Zero gamma (estimate)": "7-zero-gamma-estimate",
    "4b. Inputs and missing IV": "4b-inputs-and-missing-iv",
    "13. Quant tab (`gexpro/quant.py`, `gexsys/quant/`, definition `studies/quant/v10.json`)":
        "13-quant-tab-gexproquantpy-gexsysquant-definition-studiesquantv10json",
}


def node(body):
    return json.loads(subprocess.run(["node"], input=body, capture_output=True, encoding="utf-8", check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Links(unittest.TestCase):
    def setUp(self):
        start = "const METHOD_URL ="
        self.fns = start + JS.split(start, 1)[1].split("\nlet libLesson", 1)[0]

    def test_the_anchor_rule_is_githubs(self):
        out = node(self.fns + f"\nconsole.log(JSON.stringify({json.dumps(list(GITHUB))}.map(ghSlug)))")
        self.assertEqual(out, list(GITHUB.values()))

    def test_every_formula_lesson_links_to_a_section_that_exists(self):
        got = node("const window = {};\n" + LIBJS + "\nconst L = window.GEX_LIBRARY;"
                   "\nconsole.log(JSON.stringify({m: L.methodFor, ids: L.lessons.map(l => l.id)}))")
        self.assertTrue(got["m"])
        for lesson, heads in got["m"].items():
            self.assertIn(lesson, got["ids"], lesson)
            self.assertTrue(heads, lesson)
            for h in heads:
                self.assertEqual(HEADINGS.count(h), 1, f"{lesson}: METHODOLOGY.md has no single heading {h!r}")

    def test_a_lesson_lists_its_terms_its_panels_and_its_math(self):
        help_ = {"regime": {"title": "Gamma regime"}, "levels": {"title": "Levels"}}
        out = node("const window = {};\n" + LIBJS + "\n" + self.fns
                   + "\nconst LIB = window.GEX_LIBRARY, L = LIB.lessons.find(l => l.id === 'positive-negative-gamma');"
                   + f"\nconsole.log(JSON.stringify({{k: libLinks(L, LIB, {json.dumps(help_)}),"
                   + " terms: LIB.glossary.filter(g => g[2] === L.id).map(g => g[0]),"
                   + " helps: Object.keys(LIB.forHelp).filter(k => LIB.forHelp[k] === L.id)}))")
        k = out["k"]
        self.assertEqual(k["terms"], out["terms"])
        # only panels that exist in HELP are offered; "regime" suggests this lesson
        self.assertIn("regime", out["helps"])
        self.assertEqual(k["panels"], [[h, help_[h]["title"]] for h in out["helps"] if h in help_])
        self.assertEqual(k["method"], [["9. Regime", "https://github.com/WSEVwevx/intraq/blob/main/docs/METHODOLOGY.md#9-regime"]])

    def test_every_panel_a_lesson_names_is_a_real_help_entry(self):
        keys = node("const window = {};\n" + LIBJS + "\nconsole.log(JSON.stringify(Object.keys(window.GEX_LIBRARY.forHelp)))")
        helps = set(re.findall(r"^  (\w+): \{title:", JS.split("const HELP = {", 1)[1].split("\n};", 1)[0], re.M)) | set(re.findall(r"^HELP\.(\w+) = \{title:", JS, re.M))
        self.assertTrue(helps)
        self.assertEqual([k for k in keys if k not in helps], [])


class Page(unittest.TestCase):
    def test_the_lesson_draws_its_links(self):
        self.assertIn("(libLinks(L, LIB, HELP))", JS)
        self.assertIn('querySelectorAll(".lib-links [data-g]")', JS)
        self.assertIn('querySelectorAll(".lib-links [data-k]")', JS)


if __name__ == "__main__":
    unittest.main()
