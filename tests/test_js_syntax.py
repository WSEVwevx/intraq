"""Every script the site loads parses (node --check). A syntax error stops the whole page, and no other test notices:
on 2026-11-21 a second "const day" and on 2026-11-29 a newline inside a string blanked every page. The page's own files are each
loaded once, in an order that ends with the one that starts the page."""
import shutil
import subprocess
import unittest
from pathlib import Path

from gexpro.site import page_files

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = [*page_files(), ROOT / "dashboard/assets/library.js", ROOT / "dashboard/sw.js"]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Syntax(unittest.TestCase):
    def test_every_script_parses(self):
        for f in SCRIPTS:
            with self.subTest(f.name):
                r = subprocess.run(["node", "--check", str(f)], capture_output=True, encoding="utf-8")
                self.assertEqual(r.returncode, 0, r.stderr[:600])

    def test_the_check_catches_a_broken_string(self):
        r = subprocess.run(["node", "--check", "-"], input='const a = "x\ny";', capture_output=True, encoding="utf-8")
        self.assertNotEqual(r.returncode, 0)


class PageFiles(unittest.TestCase):
    def test_every_file_is_loaded_once_and_main_last(self):
        names = [f.name for f in page_files()]
        self.assertEqual(sorted(names), sorted(f.name for f in (ROOT / "dashboard/js").iterdir()))
        self.assertEqual((names[0], names[-1]), ("core.js", "main.js"))

    def test_every_file_opens_by_saying_what_it_holds(self):
        for f in page_files():
            first = f.read_text(encoding="utf-8").split("\n", 1)[0]
            self.assertRegex(first, r"^// [A-Z].{20,}", f.name)


if __name__ == "__main__":
    unittest.main()
