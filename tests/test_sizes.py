"""No file grows until nobody can read it (29 Dec 2026: cockpit.js had 110 KB and 187 names, and each change to it cost a session the whole
file). A page file, a Python module or a document stays under its kind's limit; those that were over it that day have one of their own.
A recount (tools/verify_*.py) may be longer: it stands alone, in one file, so that it can be read and checked whole."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KB = 1024
LIMIT = {".js": 40, ".css": 40, ".html": 40, ".py": 45, ".md": 25}       # KB, by kind
RECOUNT = 65
# over the limit on 29 Dec 2026: {file: (its own limit in KB, what it is)}. The list only gets shorter
OVER = {
    "dashboard/assets/terminal.css": (166, "looks"),
    "dashboard/index.html": (67, "markup"),
    "dashboard/assets/library.js": (71, "lessons"),
    "dashboard/js/help.js": (97, "words"),
    "dashboard/js/levels.js": (77, "uncut"),
    "dashboard/js/ledger.js": (69, "uncut"),
    "dashboard/js/director.js": (58, "uncut"),
    "dashboard/dev/dev.js": (49, "uncut"),
    "gexsys/providers/tradier.py": (60, "uncut"),
    "gexsys/bands.py": (49, "uncut"),
    "gexpro/cloud_capture.py": (57, "uncut"),
    "tests/test_browser.py": (102, "browser"),
    "tests/test_tradier.py": (65, "cases"),
    "tests/test_verify_tradier.py": (55, "cases"),
    "tests/test_verify_bands.py": (49, "cases"),
    "tests/test_cockpit.py": (58, "cases"),
    "tests/test_quant.py": (54, "cases"),
    "tests/test_pine_static.py": (50, "cases"),
    "docs/MAP.md": (37, "map"),
    "docs/history/JOURNAL.md": (65, "history"),
    "CHANGELOG.md": (125, "log"),
}
NOT_OURS = {"dashboard/assets/lightweight-charts-4.2.0.js"}


def general(name: str) -> int:
    """The limit in KB of a file that is not on the list."""
    return RECOUNT if name.startswith("tools/verify_") else LIMIT[Path(name).suffix]


def too_big(sizes: dict, over: dict = OVER) -> list:
    """The files over their limit, a line each: {file: bytes} against LIMIT and `over`."""
    out = []
    for name, size in sorted(sizes.items()):
        most = over[name][0] if name in over else general(name)
        if size > most * KB:
            out.append(f"{name}: {size / KB:.1f} KB, its limit is {most}")
    return out


class Sizes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            names = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, encoding="utf-8", check=True).stdout.split("\0")
        except (OSError, subprocess.CalledProcessError):
            raise unittest.SkipTest("not a git checkout")
        cls.sizes = {n: (ROOT / n).stat().st_size for n in names if Path(n).suffix in LIMIT and n not in NOT_OURS and (ROOT / n).is_file()}

    def test_no_file_grows_past_its_limit(self):
        self.assertGreater(len(self.sizes), 400)
        self.assertEqual(too_big(self.sizes), [], "cut a part out into a file of its own (as cockpit-*.js; tests/util.py reads the parts as one, "
                         "docs/MAP.md gets a line for each; older entries of the changelog go to docs/history/). Do not raise the number")

    def test_the_list_of_big_files_only_gets_shorter(self):
        self.assertEqual([n for n in OVER if n not in self.sizes or self.sizes[n] <= general(n) * KB], [],
                         "small enough now, or gone: take it off OVER, so that it stays so")

    def test_a_file_over_its_limit_is_told(self):
        over = {"a.md": (30, "x")}
        self.assertEqual(too_big({"a.md": 30 * KB, "b.py": 45 * KB, "c.js": 40 * KB, "tools/verify_d.py": 65 * KB}, over), [])
        self.assertEqual(too_big({"a.md": 30 * KB + 1, "b.py": 46 * KB, "c.js": 41 * KB}, over),
                         ["a.md: 30.0 KB, its limit is 30", "b.py: 46.0 KB, its limit is 45", "c.js: 41.0 KB, its limit is 40"])


if __name__ == "__main__":
    unittest.main()
