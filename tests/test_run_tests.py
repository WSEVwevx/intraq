"""tools/run_tests.py: it must never call a failing, broken or empty test file a pass, and must run every file."""
import contextlib
import importlib.util
import io
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("run_tests", ROOT / "tools" / "run_tests.py")
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)

HEAD = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        "


class Runner(unittest.TestCase):
    def go(self, files, *names):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:          # what a stopped file started may hold it a moment longer
            tests = Path(d) / "tests"
            tests.mkdir()
            for n, body in files.items():
                (tests / f"test_{n}.py").write_text(body, encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = R.main(["-j", "4", *names], tests)
            return code, out.getvalue()

    def test_a_pass_counts_every_test(self):
        code, out = self.go({"a": HEAD + "pass\n", "b": HEAD + "pass\n    def test_b(self):\n        pass\n"})
        self.assertEqual(code, 0)
        self.assertIn("3 tests in 2 files", out)

    def test_one_bad_file_fails_the_run_and_is_named(self):
        for body in (HEAD + "self.fail('no')\n", "import not_a_module\n", "x = 1\n"):      # fails, cannot load, holds no test
            code, out = self.go({"good": HEAD + "pass\n", "bad": body})
            self.assertEqual(code, 1, body)
            self.assertIn("FAILED: test_bad\n", out)

    def test_a_file_that_hangs_is_stopped_and_named(self):
        # 28 Dec 2026: one hung on GitHub until its 15 minutes were over, and nothing said which
        with mock.patch.object(R, "LIMIT_S", 3):
            code, out = self.go({"good": HEAD + "pass\n", "stuck": "import time\n" + HEAD + "time.sleep(60)\n"})
        self.assertEqual(code, 1)
        self.assertIn("still running after 3 s: stopped", out)
        self.assertIn("FAILED: test_stuck\n", out)

    def test_what_a_stopped_file_started_is_stopped_too(self):
        # 29 Dec 2026: seven replay servers of ended page tests were still running
        with tempfile.TemporaryDirectory() as d, mock.patch.object(R, "LIMIT_S", 4):
            beat = Path(d) / "beat"
            child = f"import time\nwhile True:\n    open({str(beat)!r}, 'a').write('x')\n    time.sleep(.05)"
            self.go({"stuck": f"import subprocess, sys, time\n{HEAD}subprocess.Popen([sys.executable, '-c', {child!r}])\n        time.sleep(60)\n"})
            n = beat.stat().st_size
            time.sleep(.5)
            self.assertGreater(n, 0)
            self.assertEqual(beat.stat().st_size, n)

    def test_a_program_a_file_left_running_holds_nobody_up(self):
        """Its starter has ended, so no list of children has it, and it kept the pipe open: the limit had no end of its own (29 Dec 2026)."""
        orphan = "import subprocess, sys; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(25)'], cwd=sys.prefix)"
        start = f"import subprocess, sys, time\n{HEAD}subprocess.run([sys.executable, '-c', {orphan!r}])\n"
        t = time.time()
        with mock.patch.object(R, "LIMIT_S", 8):
            code, out = self.go({"left": start, "stuck": start + "        time.sleep(60)\n"})
        self.assertLess(time.time() - t, 20)
        self.assertEqual((code, out.count("FAILED: "), "still running after 8 s: stopped" in out), (1, 1, True))
        self.assertIn("FAILED: test_stuck\n", out)

    def test_ctrl_c_ends_the_run(self):
        """It went on through every file that was left (29 Dec 2026)."""
        with tempfile.TemporaryDirectory() as d:
            body = f"import time\n{HEAD}open({d!r} + '/began', 'a').write('x')\n        time.sleep(30)\n"
            real, first = R.wait, [True]

            def wait(*a, **kw):
                if first.pop() if first else False:
                    while not (Path(d) / "began").exists():
                        time.sleep(.05)
                    raise KeyboardInterrupt
                return real(*a, **kw)
            t = time.time()
            with mock.patch.object(R, "wait", wait), self.assertRaises(KeyboardInterrupt):
                self.go({n: body for n in "abcdefgh"}, "-j", "2")
            self.assertLess(time.time() - t, 25)
            self.assertLessEqual(len((Path(d) / "began").read_text()), 2)
        self.assertEqual(R.RUNNING, set())

    def test_names_pick_files_and_an_unknown_name_fails(self):
        two = {"a": HEAD + "pass\n", "b": HEAD + "self.fail('no')\n"}
        self.assertEqual(self.go(two, "a")[0], 0)
        self.assertEqual(self.go(two, "tests/test_a.py")[0], 0)
        self.assertEqual(self.go(two, "a", "c")[0], 1)

    def test_the_speed_test_runs_with_nothing_beside_it(self):
        busy, seen = [], {}

        def run(m, tests):
            busy.append(m)
            time.sleep(0.05)
            seen[m] = list(busy)
            busy.remove(m)
            return m, 1, True, "", 0.0
        with tempfile.TemporaryDirectory() as d, mock.patch.object(R, "run_file", run), contextlib.redirect_stdout(io.StringIO()):
            for n in ("a", "b", "c", "performance"):
                (Path(d) / f"test_{n}.py").write_text("", encoding="utf-8")
            self.assertEqual(R.main(["-j", "4"], Path(d)), 0)
        self.assertEqual(seen["test_performance"], ["test_performance"])
        self.assertEqual(len(seen), 4)

    def test_only_a_few_browsers_at_once(self):
        now, most, ran, last = [], [0], [], threading.Event()

        def run(m, tests):
            now.append(m)
            most[0] = max(most[0], sum(x.startswith("test_browser_") for x in now))
            if m == "test_b":
                last.set()
            waited.append(last.wait(20) if m.startswith("test_browser_") else True)     # the others do not wait for a browser: test_b runs while they do
            now.remove(m)
            ran.append(m)
            return m, 1, True, "", 0.0
        waited = []
        mods = [f"test_browser_{i}" for i in range(7)] + ["test_a", "test_b"]
        with mock.patch.object(R, "run_file", run):
            done = R.side_by_side(mods, Path("."), 12)
        self.assertEqual((sorted(ran), len(done), most[0]), (sorted(mods), 9, 3))
        self.assertTrue(all(waited))

    def test_a_file_with_a_browser_goes_before_the_others(self):
        """At idle priority beside fifteen others a page was starved, and its test said broken (29 Dec 2026: 2 of 2 runs)."""
        got = {}

        def run(cmd, **kw):
            got[cmd[-1]] = kw["creationflags"]
            kw["stderr"].write(b"Ran 1 test in 1 s")
            return mock.Mock(returncode=0)
        with mock.patch.object(R.subprocess, "Popen", run), mock.patch.object(R, "BELOW", 0x4000):
            R.run_file("test_browser_a", Path("tests")), R.run_file("test_b", Path("tests"))
        self.assertEqual(got, {"test_browser_a.py": 0x4000, "test_b.py": 0})
        have = {p.stem for p in (ROOT / "tests").glob("test_*.py")}
        self.assertEqual([m for m in R.FIRST if m not in have], [])
        self.assertEqual([m for m in sorted(have) if R.shows(m, ROOT / "tests") and not m.startswith("test_browser_")], ["test_page_requests", "test_still_pages"])
        self.assertEqual(R.BROWSERS, 3)

    def test_for_a_file_only_the_tests_that_cover_it(self):
        made = {"a": "import mod\n" + HEAD + "pass\n", "b": HEAD + "self.fail('no')\n"}
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            for n, text in {"tools/mod.py": "X = 1\n", "alone.txt": "", **{f"tests/test_{n}.py": t.replace("import mod", "import sys; sys.path.insert(0, 'tools'); import mod") for n, t in made.items()}}.items():
                (root / n).parent.mkdir(exist_ok=True)
                (root / n).write_text(text, encoding="utf-8")
            for asked, code, said in ((["tools/mod.py"], 0, "1 test files cover 1 file:\n  tools/mod.py: 1 loads it: a\n1 tests in 1 files"), (["tests/test_b.py"], 1, "FAILED: test_b"),
                                      (["alone.txt"], 0, "0 test files cover 1 file:\n  alone.txt: no test covers it"), (["gone.py"], 1, "no such file: ")):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(R.main(["--for", *(str(root / x) for x in asked)], root / "tests"), code, asked)
                self.assertIn(said, out.getvalue())
            out = io.StringIO()
            with contextlib.redirect_stdout(out):            # an option before the file: it was passed over, "nothing differs from origin/main" (29 Dec 2026)
                self.assertEqual(R.main(["--for", "--list", str(root / "tools/mod.py")], root / "tests"), 0)
            self.assertEqual(out.getvalue(), "1 test files cover 1 file:\n  tools/mod.py: 1 loads it: a\n  all: a\n")

    def test_near_leaves_out_the_far_ones_and_says_so(self):
        why = {"x.py": {"b": "uses f, 4 steps away", "c": "uses f", "a": "loads it"}}
        with mock.patch("gexpro.covers.changed", lambda root: ("start", ["x.py"])), mock.patch("gexpro.covers.pick", lambda *a: why):
            self.assertEqual(R.covering([])[0], ["a", "c", "b"])                 # the nearest first
            got, said = R.covering([], near=True)
        self.assertEqual(got, ["a", "c"])
        self.assertIn("--near leaves out 1 of them, more than 2 steps away", said[-1])

    def test_a_file_this_pc_cannot_run_is_named_and_not_failed_but_never_on_github(self):
        skips = "import unittest\ndef setUpModule():\n    raise unittest.SkipTest('no browser')\n" + HEAD.partition("import unittest\n")[2] + "pass\n"
        with mock.patch.dict(os.environ):
            os.environ.pop("GITHUB_ACTIONS", None)
            code, out = self.go({"a": skips})
            self.assertEqual(code, 0, out)
            self.assertIn("Not run here, they say why: test_a", out)
            os.environ["GITHUB_ACTIONS"] = "true"
            self.assertEqual(self.go({"a": skips})[0], 1)

    def test_nothing_to_run_is_not_a_pass(self):
        self.assertEqual(self.go({})[0], 1)

    def test_github_runs_every_file(self):
        yml = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
        self.assertIn("      - run: python tools/run_tests.py\n", yml.replace("\r\n", "\n"))
        self.assertEqual(len(R.files([], ROOT / "tests")[0]), len(list((ROOT / "tests").glob("test_*.py"))))


if __name__ == "__main__":
    unittest.main()
