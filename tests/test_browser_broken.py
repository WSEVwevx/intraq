"""Cards broken on purpose, to prove that the other browser tests would notice, and a run that is cut off.
In a real browser on the made-up day (tests/browser_day.py)."""
import os
import re
import shutil
import subprocess
import sys
import time
import unittest

from tests import browser_day, replay_fixture
from tests.browser import Browser
from tests.browser_day import ROOT, STARTED
from tests.page_look import problems
from gexpro.site import page_files

MAIN = BROWSER = DAY = None                              # browser_day.start fills them


def setUpModule():
    browser_day.start(globals())


class BrokenOnPurpose(unittest.TestCase):
    """The finish line: break a card and the checks above fail, name it, and Data health has the error."""

    @classmethod
    def setUpClass(cls):
        cls.dash = DAY / "broken-dashboard"
        shutil.copytree(ROOT / "dashboard", cls.dash)
        cls.server = replay_fixture.Server(DAY, "--dashboard", str(cls.dash))
        cls.addClassCleanup(cls.server.close)
        cls.server.next(replay_fixture.READY)

    def broken(self, name: str, code: str) -> Browser:
        """The page with one of its files replaced, the others as they are."""
        shutil.copytree(ROOT / "dashboard" / "js", self.dash / "js", dirs_exist_ok=True)
        (self.dash / "js" / name).write_bytes(code.encode("utf-8"))
        BROWSER.size(1366)
        BROWSER.open(self.server.url)
        return BROWSER

    def first_line(self, fn: str, code: str) -> tuple[str, str]:
        """(the file that holds the function, its text with `code` put first in the function)."""
        for f in page_files():
            out, n = re.subn(rf"^((?:async )?function {fn}\([^\n]*?\)\{{)", lambda m: m.group(1) + code, f.read_text(encoding="utf-8"),
                             count=1, flags=re.M)
            if n:
                return f.name, out
        self.fail(f"no function {fn}")

    def test_a_card_that_quietly_draws_nothing_is_noticed(self):
        for fn, page, part in (("renderLevelMap", "levels", "levels.level-map is still loading"), ("renderMaxPain", "levels", "#maxpain is empty"),
                               ("renderExpiry", "levels", "#byExpiry is empty"), ("renderFlow", "quant", "quant.flow is still loading")):
            with self.subTest(fn):
                b = self.broken(*self.first_line(fn, " return;"))
                b.wait(STARTED)
                got = problems(b, page, seconds=1.5)
                self.assertTrue(any(part in x for x in got), got)

    def test_a_card_that_throws_is_noticed_and_recorded(self):
        b = self.broken(*self.first_line("renderLevelMap", " throw new Error('broken on purpose');"))
        b.wait(STARTED)
        got = problems(b, "levels", seconds=1.5)
        self.assertTrue(got)
        b.js("load().then(() => true)")                              # what the page's own 20-second timer calls
        self.assertIn("Drawing this failed, not the connection (broken on purpose)", b.js("document.querySelector('#banner').textContent"))
        row = next(r for r in self.server.get("/api/sources")["sources"] if r["name"] == "Page errors (this PC)")
        self.assertEqual(row["status"], "failing")
        self.assertIn("broken on purpose", row["error"])

    def test_a_blank_page_is_noticed_and_recorded(self):
        b = self.broken("core.js", "let let = 1;")                   # the first file does not even parse
        self.assertTrue(problems(b, "levels", seconds=1.0))
        self.assertTrue(any("SyntaxError" in e for e in b.errors), b.errors)
        row = next(r for r in self.server.get("/api/sources")["sources"] if r["name"] == "Page errors (this PC)")
        self.assertIn("core.js", row["detail"])


@unittest.skipUnless(os.name == "nt", "GitHub throws its whole runner away")
class CutOff(unittest.TestCase):
    def test_a_run_that_is_cut_off_leaves_no_browser_behind(self):
        """26 Dec 2026: eight windowless browsers of runs that a time limit had ended held 20 GB of this PC's memory."""
        code = "import time; from tests.browser import Browser, find; b = Browser(find()); print(b.proc.pid, flush=True); time.sleep(60)"
        run = subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, stdout=subprocess.PIPE, text=True)
        pid = run.stdout.readline().strip()
        there = lambda: f'"{pid}"' in subprocess.run(["tasklist", "/fi", f"PID eq {pid}", "/fo", "csv", "/nh"], capture_output=True, text=True).stdout
        self.assertTrue(there())
        run.kill()                                                                # as a time limit does: nothing is tidied up
        run.communicate()
        end = time.monotonic() + 10
        while there() and time.monotonic() < end:
            time.sleep(0.2)
        self.assertFalse(there())


if __name__ == "__main__":
    unittest.main()
