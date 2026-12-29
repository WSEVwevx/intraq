"""docs/MAP.md stays true (owner, 2026-11-28: organize the project so later work is cheaper): every path it names
exists, every module and every /api/ route is listed, every file and section marker of the page's code it quotes is present."""
import re
import unittest
from pathlib import Path
from gexpro.site import page_files, page_js

ROOT = Path(__file__).resolve().parents[1]
MAP = (ROOT / "docs/MAP.md").read_text(encoding="utf-8")
PACKAGES = ["gexsys", "feeds", "briefings", "trackrecord", "gexpro"]


class Map(unittest.TestCase):
    def test_every_line_is_short(self):
        # a search for a word gives the owner of a thing, not a story (29 Dec 2026: 104 long rows held 34 of its 50 KB)
        long = [f"{n}: {line[:60]}... {len(line)}" for n, line in enumerate(MAP.splitlines(), 1) if len(line) > 160]
        self.assertEqual(long, [], "at most 160 characters a line: how a thing works stands in its file's docstring or ARCHITECTURE.md")

    def test_every_path_it_names_exists(self):
        paths = set(re.findall(r"`((?:[\w.-]+/)+[\w.-]*)`", MAP))
        paths = {p for p in paths if not re.search(r"[{}<>*]|%|~", p) and not p.startswith(("http", "/api"))
                 and not p.startswith(("data/", "notes/"))}       # gitignored: absent on GitHub's test runner
        self.assertGreater(len(paths), 50)
        missing = sorted(p for p in paths if not (ROOT / p).exists())
        self.assertEqual(missing, [], "MAP.md names paths that do not exist")

    def test_every_module_is_listed(self):
        missing = [f.relative_to(ROOT).as_posix() for pkg in PACKAGES for f in sorted((ROOT / pkg).rglob("*.py"))
                   if f.name != "__init__.py" and f"`{f.relative_to(ROOT).as_posix()}`" not in MAP]
        self.assertEqual(missing, [], "add a line for each new module to docs/MAP.md")

    def test_every_tool_config_and_workflow_is_listed(self):
        # the files a change usually starts from, outside the packages (owner, 7 Dec 2026: easy to find for both of us)
        files = [*sorted((ROOT / "tools").glob("*.py")), *sorted((ROOT / "configs").glob("*.json")),
                 *sorted((ROOT / ".github/workflows").glob("*.yml"))]
        self.assertGreater(len(files), 20)
        missing = [f.relative_to(ROOT).as_posix() for f in files if f"`{f.relative_to(ROOT).as_posix()}`" not in MAP]
        self.assertEqual(missing, [], "add a line for each to docs/MAP.md")

    def test_the_top_folder_stays_short(self):
        # docs live in docs/; the top keeps what tools expect there
        import subprocess
        try:
            tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("not a git checkout")
        top = sorted(f for f in tracked if "/" not in f and not f.startswith("."))     # files a stray local copy may add don't count
        self.assertEqual(top, ["CHANGELOG.md", "CLAUDE.md", "README.md", "START.bat", "pyproject.toml", "requirements.txt"])

    def test_every_api_route_is_listed(self):
        routes = {r for pkg in PACKAGES for f in (ROOT / pkg).rglob("*.py")
                  for r in re.findall(r'"(/api/[a-z0-9_-]+)"', f.read_text(encoding="utf-8"))}
        self.assertGreater(len(routes), 15)
        missing = sorted(r for r in routes if f"`{r}`" not in MAP)
        self.assertEqual(missing, [], "add each new route to docs/MAP.md")

    def test_every_quoted_section_marker_is_in_the_page(self):
        js = page_js()
        markers = re.findall(r"`(// ---------- [^`]+)`", MAP)
        missing = [m for m in markers if m not in js]
        self.assertEqual(missing, [], "MAP.md quotes section markers that are gone")

    def test_every_file_of_the_page_is_listed(self):
        missing = [f.name for f in page_files() if f"`dashboard/js/{f.name}`" not in MAP]
        self.assertEqual(missing, [], "add a line for each to docs/MAP.md")

    def test_every_page_view_is_listed(self):
        html = (ROOT / "dashboard/index.html").read_text(encoding="utf-8")
        missing = [v for v in re.findall(r'id="(\w+View)"', html) if f"`{v}`" not in MAP]
        self.assertEqual(missing, [], "add each new page to docs/MAP.md")


if __name__ == "__main__":
    unittest.main()
