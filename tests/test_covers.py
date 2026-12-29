"""gexpro/covers.py: which tests cover which file, on a small made-up project and on this one. A missed test is worse than one too many."""
import ast
import subprocess
import tempfile
import unittest
from pathlib import Path

from gexpro import covers

ROOT = Path(__file__).resolve().parents[1]
MADE_UP = {
    "app/__init__.py": "",
    "app/math.py": "RATE = 2\n\n\ndef double(x):\n    return x * RATE\n\n\ndef half(x):\n    return x / 2\n",
    "app/levels.py": "from .math import double\nfrom . import math as m\n\n\ndef wall(x):\n    return double(x)\n\n\ndef floor(x):\n    return m.half(x)\n",
    "app/shell.py": "from app import levels\nfrom pathlib import Path\nROOT = Path(__file__).parents[1]\n\n\nclass Shell:\n    def answer(self):\n        return levels.wall(1)\n\n\ndef settings():\n    return ROOT / 'configs' / f'free_{1}.json'\n",
    "tools/verify_x.py": "from app.math import half\n\n\ndef recount():\n    return half(4)\n",
    "configs/free_nq.json": "{}",
    ".github/workflows/night.yml": "run: python -m app.shell\n",
    "dashboard/index.html": '<script src="js/core.js"></script>\n<div id="hero" data-card="a.b"></div>\n',
    "dashboard/js/core.js": "// Core.\nconst ET = 1, num = (x, d) => x.toFixed(d), page = \"levels\";\nfunction shared(a){\n  return a;\n}\n",
    "dashboard/js/news.js": "// News.\nfunction newsHero(n){\n  $(\"hero\").innerHTML = \"Nothing on the calendar today\";\n}\n",
    "dashboard/js/quiet.js": "// Nobody tests this one.\nfunction hushed(){\n}\n",
    "tests/test_math.py": "from app import math\n",
    "tests/test_wall.py": "from app.levels import wall\n",
    "tests/test_floor.py": "from app import levels\nlevels.floor(3)\n",
    "tests/test_shell.py": "from app.shell import Shell\nShell().answer()\n",
    "tests/test_recount.py": "import sys\nsys.path.insert(0, 'tools')\nimport verify_x as V\nV.recount()\n",
    "tests/test_settings.py": "from app import shell\nshell.settings()\n",
    "tests/test_night.py": "ROOT = 1\nTEXT = ROOT / '.github' / 'workflows' / 'night.yml'\n",
    "tests/test_every_file.py": "from pathlib import Path\nROOT = Path(__file__).parents[1]\nALL = (ROOT / 'app').rglob('*.py')\n",
    "tests/test_words.py": "from app.site import page_js\nJS = page_js()\nassert 'Nothing on the calendar today' in JS\n",
    "tests/test_borrows.py": "from tests.test_words import JS\n",
    "tests/test_short.py": "from app.site import page_js\nJS = page_js()\nneed = [f'const {n} = ' for n in ('ET',)]\n",
    "tests/test_never.py": "import re\nfrom app.site import page_js\nclass T:\n    def t(self):\n        self.assertNotRegex(page_js(), r'hero.*innerHTML')\n",
    "tests/test_files.py": "from app.site import page_files\nfor f in page_files():\n    pass\n",
}


def reached(*changed, **names):
    files = {k: v for k, v in MADE_UP.items()}
    return covers.Reach(files, files.get).tests({f: names.get("only") for f in changed})


class Direct(unittest.TestCase):
    def setUp(self):
        tests = {k: v for k, v in MADE_UP.items() if covers.TEST.fullmatch(k)}
        self.got = covers.tests_of(MADE_UP, tests, {k: v for k, v in MADE_UP.items() if covers.PAGE.fullmatch(k)})

    def test_loading_naming_and_looking_through_a_folder(self):
        self.assertEqual(self.got["app/math.py"], {"math": "loads it", "every_file": covers.FOLDER})
        self.assertEqual(self.got["tools/verify_x.py"], {"recount": "loads it"})                 # by its bare name: tools put their own folder on the path
        self.assertEqual(self.got[".github/workflows/night.yml"], {"night": "names it"})         # ROOT / ".github" / ...

    def test_the_tests_of_a_file_are_those_that_load_it_or_name_it(self):
        names = ["gexsys/levels.py", "gexsys/__init__.py", "dashboard/js/news.js", "docs/MAP.md", "tests/test_a.py", "tests/test_b.py"]
        got = covers.tests_of(names, {"tests/test_a.py": "from gexsys import levels\nPAGE = 'js/news.js'\n", "tests/test_b.py": "import gexsys.levels\nopen('docs/MAP.md')\n",
                                      "tests/test_c.py": "this is not Python: gexsys.levels"})
        self.assertEqual({f: sorted(t) for f, t in got.items()}, {"gexsys/levels.py": ["a", "b", "c"], "gexsys/__init__.py": ["a"], "dashboard/js/news.js": ["a"], "docs/MAP.md": ["b"]})

    def test_a_page_file_has_the_tests_that_say_something_only_it_has(self):
        self.assertEqual(set(self.got["dashboard/js/news.js"]), {"words", "never", "files", "borrows"})     # `never` would fail on it: its pattern is there
        self.assertEqual(self.got["dashboard/js/news.js"]["words"], "says Nothing on the calendar today")
        self.assertEqual(self.got["dashboard/js/news.js"]["files"], covers.EVERY)
        self.assertEqual(set(self.got["dashboard/js/core.js"]), {"short", "files"})              # a name of two letters, asked for by itself

    def test_a_page_file_nobody_speaks_of_has_every_page_test(self):
        self.assertEqual(set(self.got["dashboard/js/quiet.js"]), {"words", "short", "never", "files"})

    def test_what_a_page_file_makes_at_its_top(self):
        self.assertEqual(covers.made("const a = f(b, c), d = {e: 1};\nlet g, h = 2;\n  const inside = 1;\nasync function go(){\n"), {"a", "d", "g", "h", "go"})


FORBIDS = {
    "itself": "def test_a(self):\n        self.assertNotIn('abc', JS.lower())",
    "both": "def test_a(self):\n        self.assertNotIn('abc', JS + HTML)",
    "loop": "def test_a(self):\n        for gone in ('zz1', 'abc'):\n            self.assertNotIn(gone, APP, gone)",
    "listed": "def test_a(self):\n        self.assertEqual([w for w in GONE if w in JS], [])",
    "counted": "def test_a(self):\n        self.assertEqual(JS.count('abc'), 0)",
    "pattern": "def test_a(self):\n        self.assertNotRegex(JS, r'a[b]c')",
    "patterns": "def test_a(self):\n        for w in GONE:\n            self.assertIsNone(re.search(rf'\\b{w}\\b', JS))",
    "helper": "def none(self, word):\n        self.assertNotIn(word, self.js)\n    def test_a(self):\n        self.none('abc')",
    "each": "def test_a(self):\n        for text in (HTML, JS):\n            self.assertNotIn('abc', text)",
}


class Forbidden(unittest.TestCase):
    """A test can forbid a short word that no page file has ("cboe"): it covers the file that a change puts it in. Until 29 Dec 2026 it was missed."""
    HEAD = "import re\nfrom app.site import page_js\nJS = page_js()\nHTML = 'x'\nAPP = HTML + JS\nGONE = ('zz2', 'abc')\n\n\nclass T:\n    js = page_js()\n    "
    PAGES = {"dashboard/js/one.js": "function one(){\n  return 1;\n}\n", "dashboard/js/two.js": "function two(){\n}\n"}

    def picked(self, body, was, now):
        f = "dashboard/js/one.js"
        tests = {"tests/test_it.py": self.HEAD + body + "\n", "tests/test_names.py": "from app.site import page_js\nassert 'one(' in page_js()\n"}
        return covers.page_tests(tests, {**self.PAGES, f: now + "\n" + was}, {f}, {f: covers.Change.of(was, now)})[f]

    def test_a_forbidden_word_that_a_change_adds_or_takes_out(self):
        text = self.PAGES["dashboard/js/one.js"]
        for how, body in FORBIDS.items():
            with self.subTest(how):
                self.assertIn("it", self.picked(body, text, text + 'const NOTE = "from Abc ";\n'))
                self.assertIn("it", self.picked(body, text + "// ABC\n", text))
                self.assertNotIn("it", self.picked(body, text, text + "const other = 1;\n"))

    def test_a_part_of_the_code_is_not_all_of_it(self):
        body = "def test_a(self):\n        self.assertNotIn('abc', JS.split('function two(', 1)[1])"
        self.assertEqual(covers._wants(self.HEAD + body), (["function two("], []))


class Reaching(unittest.TestCase):
    def test_a_changed_function_is_reached_through_what_uses_it(self):
        self.assertEqual(set(reached("app/math.py", only={"half"})), {"floor", "recount"})
        self.assertEqual(set(reached("app/math.py", only={"RATE"})), {"wall", "shell", "night"})      # night.yml runs app.shell
        self.assertLessEqual({"math", "floor", "recount", "wall", "shell"}, set(reached("app/math.py")))

    def test_a_settings_file_is_reached_through_the_code_that_builds_its_path(self):
        self.assertIn("settings", reached("configs/free_nq.json"))


class Asked(unittest.TestCase):
    """pick() on a small repository: only what differs counts, and what was taken out counts too."""

    def test_only_the_changed_function_and_what_it_took_out(self):
        with tempfile.TemporaryDirectory() as d:
            root, git = Path(d), lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false", *a], cwd=d, capture_output=True, check=True)
            for name, text in MADE_UP.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(text, encoding="utf-8", newline="\n")
            try:
                git("init", "-b", "main"), git("add", "-A"), git("commit", "-m", "a"), git("update-ref", "refs/remotes/origin/main", "HEAD")
            except (OSError, subprocess.CalledProcessError):
                self.skipTest("no git")
            start, differ = covers.changed(root)
            self.assertEqual(differ, [])
            (root / "app/math.py").write_text(MADE_UP["app/math.py"].replace("x / 2", "x / 2.0"), encoding="utf-8", newline="\n")
            (root / "dashboard/js/news.js").write_text(MADE_UP["dashboard/js/news.js"].replace("Nothing on the calendar today", "Quiet"), encoding="utf-8", newline="\n")
            start, differ = covers.changed(root)
            self.assertEqual(differ, ["app/math.py", "dashboard/js/news.js"])
            got = covers.pick(differ, root, start)
            self.assertEqual({t for t, why in got["app/math.py"].items() if why.startswith("uses ")}, {"floor", "recount"})      # not `wall`: double() is as it was
            self.assertIn("words", got["dashboard/js/news.js"])                                  # the sentence is gone from the file, and that is what fails
            self.assertIn("wall", covers.pick(["app/levels.py"], root, start)["app/levels.py"])  # asked for as it stands: all of it

    def test_how_far_a_test_is(self):
        self.assertEqual([covers.steps(x) for x in ("loads it", "says cboe", covers.FOLDER, "uses half", "uses half, 3 steps away")], [0, 0, 1, 1, 3])

    def test_a_comment_is_no_change_of_the_code(self):
        a = "def f():\n    \"\"\"Words.\"\"\"\n    return 1\n"
        self.assertEqual(covers.symbols(a), covers.symbols(a.replace("Words", "Other words") + "# and a comment\n"))
        self.assertNotEqual(covers.symbols(a), covers.symbols(a.replace("1", "2")))


class ThisProject(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.names = covers.files(ROOT)
        cls.tests = {n: covers.read(ROOT, n) for n in cls.names if covers.TEST.fullmatch(n)}
        cls.got = covers.tests_of(cls.names, cls.tests, {n: covers.read(ROOT, n) for n in cls.names if covers.PAGE.fullmatch(n)})

    def test_every_page_file_has_tests_of_its_own_and_not_every_one(self):
        """Until 29 Dec 2026 the map found no test for 10 of the 25 page files."""
        for n in (n for n in self.names if n.startswith("dashboard/js/")):
            own = [t for t, why in self.got[n].items() if why not in covers.WIDE]
            self.assertGreater(len(own), 1, n)
            self.assertLess(len(own), 100, n)
            self.assertTrue([t for t in own if not t.startswith("browser")], n)

    def test_the_tests_a_person_would_name(self):
        for file, test in {"dashboard/js/alerts.js": "alerts_page", "dashboard/js/clock.js": "news_hero", "dashboard/js/director.js": "director", "gexsys/why.py": "why",
                           "dashboard/dev/was.js": "browser_dev_looks", ".github/workflows/cloud.yml": "cloud_workflow", "tools/run_tests.py": "run_tests"}.items():
            self.assertIn(test, self.got[file], file)

    def test_the_page_never_says_cboe(self):
        """The house rule, added to each page file in turn: the test that holds it is among those picked."""
        pages = {n: covers.read(ROOT, n) for n in self.names if covers.PAGE.fullmatch(n)}
        for f in (n for n in pages if n.startswith("dashboard/js/")):
            now = pages[f] + 'const SRC_NOTE = "Prices from Cboe";\n'
            some = {n: t for n, t in self.tests.items() if n.endswith("test_occ_chain.py")}
            self.assertRegex(covers.page_tests(some, {**pages, f: now}, {f}, {f: covers.Change.of(pages[f], now)})[f]["occ_chain"], "^(says|seeks cboe)", f)

    def test_the_short_walk_through_a_file_loses_nothing(self):
        for n in ("gexpro/covers.py", "gexsys/levels.py", "tests/test_covers.py"):
            f = covers.facts(covers.read(ROOT, n))
            self.assertEqual(len(f.parts), sum(type(x) in covers.KEPT for x in ast.walk(f.tree)), n)


if __name__ == "__main__":
    unittest.main()
