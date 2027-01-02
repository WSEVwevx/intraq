"""INTRAQ's pages at a commit (gexpro/versions.py): every change of them with the pages before and after it, and for which commits."""
import functools
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from gexpro import versions

ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
       **{f"GIT_{who}_{what}": v for who in ("AUTHOR", "COMMITTER") for what, v in (("NAME", "t"), ("EMAIL", "t@example.com"))}}


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class Repositories(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        env = mock.patch.dict(os.environ, ENV, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def git(self, at, *args, ago=0.0) -> str:
        day = f"{int(time.time() - ago * 86400)} +0000"
        return subprocess.run(["git", *args], cwd=at, env={**os.environ, "GIT_AUTHOR_DATE": day, "GIT_COMMITTER_DATE": day}, check=True, capture_output=True, text=True).stdout.strip()

    def pages_of(self, root) -> versions.Versions:
        here = mock.patch.object(versions, "ROOT", root)
        here.start()
        self.addCleanup(here.stop)
        return versions.Versions()

    def repository(self, name) -> Path:
        self.git(self.dir, "init", "-q", "-b", "main", name)
        return self.dir / name

    def page(self, at, text) -> str:
        """A commit that changes the page; its number."""
        (at / "dashboard").mkdir(exist_ok=True)
        (at / "dashboard/index.html").write_text(f"<html><head></head>{text}", encoding="utf-8")
        self.git(at, "add", "dashboard")
        self.git(at, "commit", "-q", "-m", text)
        return self.git(at, "rev-parse", "HEAD")


class BeforeAndAfter(Repositories):
    def test_every_change_of_the_pages_with_the_pages_before_and_after_it(self):
        code = self.repository("code")
        git = functools.partial(self.git, code)

        def write(name, text):
            (code / name).parent.mkdir(parents=True, exist_ok=True)
            (code / name).write_text(text, encoding="utf-8")
            git("add", name)
        write("dashboard/index.html", "<html><head><title>1</title></head>one")
        git("commit", "-q", "-m", "first", ago=9)
        write("dashboard/assets/terminal.css", "a{}")
        write("gexsys/levels.py", "n = 1")
        git("commit", "-q", "-m", "Colours", ago=8)
        git("checkout", "-q", "-b", "work")
        write("dashboard/index.html", "<html><head><title>2</title></head>two")
        git("commit", "-q", "-m", "wip", ago=7)
        git("checkout", "-q", "main")
        git("commit", "-q", "--allow-empty", "-m", "no page", ago=6)
        git("merge", "-q", "--no-ff", "-m", "Merge pull request #12 from x/work", "-m", "A second page", "work", ago=5)
        write("dashboard/dev/dev.js", "x")
        git("commit", "-q", "-m", "the dashboard's own page", ago=4)
        git("checkout", "-q", "-b", "soon")
        write("dashboard/assets/terminal.css", "b{}")
        git("commit", "-q", "-m", "Other colours", ago=1)
        git("checkout", "-q", "main")
        v = self.pages_of(code)
        got = v.rows()
        self.assertEqual([(r["title"], r["pr"], r["files"]) for r in got["rows"]], [("A second page", 12, ["index.html"]), ("Colours", None, ["assets/terminal.css"])])        # the newest first
        self.assertEqual([(r["title"], r["branch"], r["files"]) for r in got["coming"]], [("Other colours", "soon", ["assets/terminal.css"])])
        merged, colours, soon = *got["rows"], got["coming"][0]
        text = lambda commit, name="": v.file(f"{commit}/{name}")[0].decode()
        self.assertEqual([text(merged[k])[-3:] for k in ("before", "commit")] + [text("now")[-3:]], ["one", "two", "two"])
        self.assertEqual([text(soon[k], "assets/terminal.css") for k in ("before", "commit")], ["a{}", "b{}"])
        self.assertRegex(text(merged["commit"]), "^<html><head><script src=\"/dev/fence.js\"></script><title>2")      # before any script of the page itself
        self.assertEqual([v.file(p)[1:] for p in (f"{colours['commit']}/assets/terminal.css", f"{colours['commit']}/", "now/assets/terminal.css")],
                         [("assets/terminal.css", True), ("index.html", False), ("assets/terminal.css", False)])        # a file of a commit never changes; the folder does
        for path in ("now/../gexsys/levels.py", f"{merged['commit']}/../gexsys/levels.py", f"{merged['commit']}/gexsys/levels.py", f"{merged['commit']}/dev/dev.js", "now/dev/dev.js", "now/..", "now/assets/..",
                     "main/", "HEAD/", "--output=x/", "0000000/", "now/nothing.js", f"{colours['before']}/assets/terminal.css", "now", ""):
            self.assertIsNone(v.file(path), path)
        with mock.patch.object(v, "KEPT", 1):
            self.assertEqual((text(colours["commit"])[-3:], list(v._at)), ("one", [colours["commit"]]))       # the others are read again when asked for
        alone = self.pages_of(self.dir)                      # a copy without git
        self.assertEqual((alone.rows(), alone.file("0000000/")), ({"rows": [], "coming": [], "repo": ""}, None))

    def test_an_old_page_takes_the_chart_library_from_this_pc(self):
        code = self.repository("code")
        old = self.page(code, '<script src="https://unpkg.com/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>')
        self.assertEqual(re.findall(r'src="([^"]*)"', self.pages_of(code).file(old + "/")[0].decode()), ["/dev/fence.js", "/assets/lightweight-charts-4.2.0.js"])
        self.assertTrue((Path(versions.__file__).parents[1] / "dashboard/assets/lightweight-charts-4.2.0.js").is_file())


class WhichCommits(Repositories):
    """A clone that has every commit of its branches, while the files of an old one come when they are asked for."""

    def setUp(self):
        super().setUp()
        there = self.repository("there")
        for key in ("uploadpack.allowFilter", "uploadpack.allowAnySHA1InWant"):        # a clone may leave files out and ask for anything by its number
            self.git(there, "config", key, "true")
        self.old, self.new = self.page(there, "one"), self.page(there, "two")
        self.git(there, "checkout", "-q", "--orphan", "other")
        self.other = self.page(there, "other")
        self.git(there, "update-ref", "refs/pull/1/head", self.other)
        self.git(there, "checkout", "-q", "main")
        self.git(there, "branch", "-q", "-D", "other")
        self.file = self.git(there, "rev-parse", f"{self.old}:dashboard/index.html")
        try:
            self.git(self.dir, "clone", "-q", "--filter=blob:none", there.as_uri(), "here")
        except subprocess.CalledProcessError as e:
            self.skipTest(f"this git makes no partial clone: {e.stderr[-200:]}")
        self.here = self.dir / "here"
        if self.has(self.file):
            self.skipTest("this git took every file along")

    def has(self, number) -> bool:
        return subprocess.run(["git", "cat-file", "-e", number], cwd=self.here, env={**os.environ, "GIT_NO_LAZY_FETCH": "1"}, capture_output=True).returncode == 0

    def said(self, commit, v=None) -> str:
        got = (v or self.pages_of(self.here)).file(f"{commit}/")
        return got and got[0].decode().rpartition(">")[2]

    def test_a_commit_of_ours_has_its_pages_by_its_long_or_short_number(self):
        self.assertEqual([self.said(c) for c in (self.old, self.new)], ["one", "two"])
        self.assertTrue(self.has(self.file))                 # it was not here before
        self.assertEqual([self.said(self.old[:n]) for n in (7, 12)], ["one", "one"])
        self.git(self.here, "checkout", "-q", "-b", "work")
        mine = self.page(self.here, "mine")
        self.git(self.here, "checkout", "-q", "main")
        self.assertEqual((self.said(mine), self.said(mine[:7])), ("mine", "mine"))                # on a branch of this PC only
        self.git(self.here, "checkout", "-q", "--detach")
        loose = self.page(self.here, "loose")
        self.assertEqual(self.said(loose), "loose")          # the version here, on no branch
        self.git(self.here, "checkout", "-q", "main")
        self.assertIsNone(self.said(loose))                  # no longer

    def test_any_other_number_has_none_and_nothing_is_fetched_for_it(self):
        v = self.pages_of(self.here)
        tree = self.git(self.here, "rev-parse", "HEAD^{tree}")
        for number in (self.other, self.other[:12], "1" * 40, "1" * 7, tree, tree[:12]):
            self.assertIsNone(self.said(number, v), number)
        self.assertFalse(self.has(self.other))
        self.git(self.here, "fetch", "-q", "origin", "refs/pull/1/head")                          # here now, but on no branch
        self.assertTrue(self.has(self.other))
        self.assertEqual((self.said(self.other, v), self.said(self.other[:12], v), v._at), (None, None, {}))        # and no refusal is kept


if __name__ == "__main__":
    unittest.main()
