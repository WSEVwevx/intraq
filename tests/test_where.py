"""tools/where.py: the first five lines answer where a thing lives. Asked of a small made-up project and of this one."""
import contextlib
import functools
import io
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools import where

MADE_UP = {
    "gexsys/levels.py": '"""The levels of one calculation."""\n\n\ndef use_it():\n    return zero_gamma([1])\n\n\ndef zero_gamma(rows):\n    """Where the net gamma changes its sign."""\n    return {"call_wall": rows}\n',
    "gexsys/late.py": '"""Other things."""\nfrom .levels import zero_gamma\n\n\ndef draw(x):\n    # zero gamma, zero gamma\n    return zero_gamma(x)\n',
    "gexpro/desk.py": '"""The desk of the day."""\n\n\nclass Desk:\n    def routes(self):\n        return {"/api/desk": self._get}\n\n    def _get(self, q):\n        return 200, {}\n',
    "dashboard/index.html": '<nav><button data-p="desk"><span>Desk</span></button></nav>\n<div id="deskView">\n<section class="card" data-help="odds" data-card="desk.odds"><h2>Who holds</h2>'
                            '<div id="whoHolds"></div></section>\n<button id="copyAll">Copy for TradingView</button>\n</div>\n',
    "dashboard/js/core.js": '// Core.\nconst API = {desk: "/api/desk"};\nconst HELP = 1;\n',
    "dashboard/js/desk.js": '// The desk.\nasync function loadDesk(){\n  got = await fetch(API.desk);\n}\nfunction renderHolds(){\n  $("whoHolds").innerHTML = "";\n}\n$("copyAll").onclick = 1;\n'
                            '// Open the Desk Drawer by its handle.\nfunction drawer(){\n  $("whoHolds").innerHTML = `<b>Share of ${day} trades held</b><span>Left at the bell</span>`;\n}\n',
    "docs/METHODOLOGY.md": "# Method\n\n## 1. Zero gamma (`gexsys/levels.py`)\nZero gamma: [01-levels.md](methodology/01-levels.md).\n",
    "docs/methodology/01-levels.md": "# Levels\n\n## 1. Zero gamma (`gexsys/levels.py`)\nIt is a price.\n\n## 2. Who holds\nPeople.\n",
    "docs/history/old.md": "# Zero gamma\nzero gamma, as it was\n",
    "tests/test_levels.py": "from gexsys import levels\n\n\ndef test_zero_gamma_is_a_price():\n    levels.zero_gamma([])\n",
    "tests/test_other.py": "X = 1\n",
}


class MadeUp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        for name, text in MADE_UP.items():
            (cls.root / name).parent.mkdir(parents=True, exist_ok=True)
            (cls.root / name).write_text(text, encoding="utf-8")

    def ask(self, words):
        return {line.split()[0]: line for line in where.ask(words, self.root)[:5] if line[0] != " "}, where.ask(words, self.root)

    def test_where_it_is_made_comes_before_where_it_is_used(self):
        got, full = self.ask("zero gamma")
        self.assertIn("gexsys/levels.py  zero_gamma():8", got["code"])
        self.assertIn("docs/methodology/01-levels.md:3", got["docs"])            # the method, not its index or its history
        self.assertRegex(got["tests"], r"^tests +levels\b")
        self.assertNotIn("other", got["tests"])
        self.assertIn("tests/test_levels.py:4 test_zero_gamma_is_a_price", "\n".join(full))
        self.assertNotIn("late.py", "\n".join(full[:5]))

    def test_words_of_the_page(self):
        got, _ = self.ask("Who holds")
        self.assertIn('"Who holds" (desk.odds) dashboard/index.html:3, drawn by renderHolds() dashboard/js/desk.js:5', got["page"])
        self.assertIn('"Copy for TradingView" (copyAll)', self.ask("copy for tradingview")[0]["page"])

    def test_a_label_that_only_a_script_writes(self):
        """Until 29 Dec 2026 the texts of the scripts were not read: of 60 such labels 49 were not found."""
        got, _ = self.ask("Left at the bell")
        self.assertIn('"Left at the bell" dashboard/js/desk.js:11 in drawer:10, on "Who holds" (desk.odds)', got["page"])
        self.assertIn("/api/desk", got["route"])
        self.assertIn("run_tests.py --for dashboard/js/desk.js", got["tests"])
        self.assertIn("desk.js:11 in drawer:10", self.ask("Share of today's trades held")[0].get("page", "") + self.ask("trades held")[0]["page"])     # the script works out a word of it
        self.assertIn("desk.js:9 in drawer:10", self.ask("desk drawer")[0]["page"])           # words above a function are about that one

    def test_a_module_about_it_comes_before_one_that_mentions_it(self):
        with tempfile.TemporaryDirectory() as d:
            for name, text in {"gexsys/a_check.py": '"""Checks.\n\nThe feed against Black-Scholes gamma, Black-Scholes again.\n"""\n', "gexsys/prices.py": '"""Prices.\n\n* Black-Scholes for the index: gamma too.\n"""\n\n\ndef bsm():\n    pass\n'}.items():
                (Path(d) / name).parent.mkdir(exist_ok=True)
                (Path(d) / name).write_text(text, encoding="utf-8")
            for words in ("black scholes", "black scholes gamma"):
                self.assertIn("gexsys/prices.py", where.ask(words, Path(d))[0], words)

    def test_an_address(self):
        for words in ("/api/desk", "/api/desk?market=NQ", "C:/Program Files/Git/api/desk", "GET /api/desk", "GET C:/Program Files/Git/api/desk"):        # as Git Bash hands it over
            got, _ = self.ask(words)
            self.assertIn("gexpro/desk.py  _get():8", got["code"], words)
            self.assertIn("loadDesk() dashboard/js/desk.js:2", got["page"], words)
            self.assertIn("/api/desk  gexpro/desk.py:8 _get", got["route"], words)

    def test_a_value_every_calculation_carries(self):
        self.assertIn("call_wall:10", self.ask("call wall")[0]["code"])

    def test_what_a_thing_is_may_stand_behind_its_name(self):
        self.assertEqual(self.ask("zero-gamma table")[1], self.ask("zero-gamma")[1])
        self.assertNotEqual(self.ask("zero gamma zygote")[1], self.ask("zero gamma")[1])

    def test_nothing_is_called_that(self):
        self.assertEqual(len(self.ask("zygomorphic")[1]), 1)
        self.assertRegex(self.ask("zygomorphic")[1][0], "^Nothing in the code is called")


class ThisProject(unittest.TestCase):
    OWNERS = {"zero gamma": ("gexsys/engine.py", "docs/methodology/05-zero-gamma.md"), "expected move": ("gexsys/extras.py  expected_moves()",), "first touch": ("trackrecord/reactions.py  react()",), "first-touch table": ("trackrecord/reactions.py  react()",),
              "max pain": ("gexsys/extras.py  max_pain()", "renderMaxPain() dashboard/js/levels.js"), "Charm clock": ("gexsys/clock.py", '"Charm clock" (cockpit.charm-clock)'),
              "Data health": ("gexpro/health.py", "/api/sources"), "What changed": ('"What changed" (cockpit.changes)', "gexsys/session.py  changes()"), "call wall": ("gexsys/levels.py",),
              "level odds": ("gexsys/quant/odds.py  level_odds()", "renderQuant() dashboard/js/quant.js", "/api/quant"), "regime strength": ("gexsys/regime.py",),
              "/api/alpha-ledger": ("trackrecord/joined.py", "trkGet() dashboard/js/levels.js"), "/api/quant": ("gexpro/quant.py", "loadQuant() dashboard/js/quant.js"), "garch": ("gexsys/quant/", "/api/quant"),
              "economic calendar": ("feeds/forexfactory.py", "/api/news"), "live price": ("gexpro/live_price.py", "/api/live-price"), "holiday": ("gexsys/marketcal.py  nyse_holidays()",),
              "black scholes gamma": ("gexsys/pricing.py",), "command bar": ("dashboard/js/shell.js",), "Dealer gamma the levels assume": ("dashboard/js/quant.js", "(quant.flow)", "/api/quant"),
              "Expected stay": ("dashboard/js/quant.js",), "The three levels that matter": ("dashboard/js/briefings.js", "/api/briefings")}

    @classmethod
    def setUpClass(cls):
        kept = mock.patch.object(where.covers, "read", functools.lru_cache(None)(where.covers.read))      # each file read once for all the questions
        kept.start()
        cls.addClassCleanup(kept.stop)

    def test_the_first_five_lines_answer(self):
        for words, owners in self.OWNERS.items():
            with self.subTest(words):
                answer = where.ask(words)
                self.assertLessEqual(len(answer), where.MOST)
                for owner in owners:
                    self.assertIn(owner, "\n".join(answer[:5]))

    def test_every_label_of_the_scripts_is_found(self):
        """Every label (">Expected stay<") that stands in one script and not in index.html leads to that script first."""
        html = where.covers.read(where.ROOT, "dashboard/index.html")
        js = {n: where.covers.read(where.ROOT, n) for n in where.covers.files() if n.startswith("dashboard/js/")}
        at = {}
        for n, t in js.items():
            for x in () if n.endswith("/help.js") else re.findall(r">([A-Z][a-z]+(?: [a-zA-Z]+){1,5})<", t):
                at.setdefault(x, set()).add(n)
        labels = sorted(x for x, fs in at.items() if len(fs) == 1 and x not in html)
        self.assertGreater(len(labels), 40)
        for x in labels:
            with self.subTest(x):
                self.assertEqual({where.written(where.Question(x), js)[0].file}, at[x])

    def test_every_line_it_names_exists(self):
        for file, line in re.findall(r"([\w./-]+\.(?:py|js|md|html)):(\d+)", "\n".join(where.ask("level odds") + where.ask("zero gamma"))):
            self.assertLessEqual(int(line), len((where.ROOT / file).read_text(encoding="utf-8").splitlines()), file)

    def test_the_command(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(where, "ask", lambda words: [words]):
            self.assertEqual(where.main(["zero", "gamma"]), 0)
        self.assertEqual(out.getvalue(), "zero gamma\n")


if __name__ == "__main__":
    unittest.main()
