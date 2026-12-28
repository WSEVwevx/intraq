"""tools/run_tests.py: it must never call a failing, broken or empty test file a pass, and must run every file."""
import contextlib
import importlib.util
import io
import tempfile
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
        with tempfile.TemporaryDirectory() as d:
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

    def test_nothing_to_run_is_not_a_pass(self):
        self.assertEqual(self.go({})[0], 1)

    def test_github_runs_every_file(self):
        yml = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
        self.assertIn("      - run: python tools/run_tests.py\n", yml.replace("\r\n", "\n"))
        self.assertEqual(len(R.files([], ROOT / "tests")[0]), len(list((ROOT / "tests").glob("test_*.py"))))


if __name__ == "__main__":
    unittest.main()
