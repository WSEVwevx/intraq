"""`git pull` in the folder the app runs from said now and then "refusing to merge unrelated histories" (Dec 2026): a pull fetches,
then reads in the file FETCH_HEAD what to merge, and the app's own fetch of a data branch wrote its branch there in between. With
two real git folders: whatever the app fetches in the middle of a pull, the pull merges main."""
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from gexpro import about, catchup, occ_seed, studies

ROOT = Path(__file__).resolve().parents[1]
ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
       **{f"GIT_{who}_{what}": v for who in ("AUTHOR", "COMMITTER") for what, v in (("NAME", "t"), ("EMAIL", "t@example.com"))}}


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class APullMeetsTheAppsFetch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.github, self.pc = Path(tmp.name) / "github", Path(tmp.name) / "pc"
        env = mock.patch.dict(os.environ, ENV, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.github.mkdir()
        self.git(self.github, "init", "-q", "-b", "main")
        self.commit("main", "app.txt", "1", "track-record", "archive", "raw")
        self.git(self.github, "clone", "-q", str(self.github), str(self.pc))
        self.commit("main", "app.txt", "2")
        for b in catchup.BRANCHES:
            self.commit(b, "sessions/new.json", "{}")

    def git(self, at, *a, ok=True):
        r = subprocess.run(["git", *a], cwd=at, capture_output=True, text=True)
        self.assertTrue(r.returncode == 0 or not ok, r.stderr)
        return r.stdout.strip() if ok else r

    def commit(self, branch, name, text, *data):
        """A commit on GitHub's `branch`; `data`: branches that share no history with it, as the app's data branches."""
        self.git(self.github, "checkout", "-q", branch, ok=False)
        (self.github / name).parent.mkdir(exist_ok=True)
        (self.github / name).write_text(text)
        self.git(self.github, "add", "-A")
        self.git(self.github, "commit", "-q", "-m", f"{branch} {text}")
        for b in data:
            self.git(self.github, "checkout", "-q", "--orphan", b)
            self.git(self.github, "commit", "-q", "-m", f"{b} 1")
        self.git(self.github, "checkout", "-q", "main")

    def pull(self, meanwhile):
        """`git pull` in its two steps, with something of the app's between them."""
        self.git(self.pc, "fetch", "-q", "origin", "main")
        meanwhile()
        return self.git(self.pc, "merge", "-q", "FETCH_HEAD", ok=False)

    def test_as_it_failed(self):
        r = self.pull(lambda: self.git(self.pc, "fetch", "-q", "origin", "track-record", "archive"))
        self.assertIn("refusing to merge unrelated histories", r.stderr)

    def test_no_fetch_of_the_app_stands_in_its_way(self):
        def card():
            with mock.patch.object(about, "ROOT", self.pc):
                c = about.AboutComponent()
                c.behind()
                with c._lock:                                    # held until its fetch is over
                    pass
        def key():
            here = lambda *a, **k: real(*a, **{**k, "cwd": self.pc})
            real = catchup.run_git
            with mock.patch.object(catchup, "run_git", here), mock.patch.dict(studies._fetched, {"at": None}):
                studies.key()
        start = self.git(self.pc, "rev-parse", "HEAD")
        for name, fetch, branch in (("the catch-up", lambda: catchup.RawBranch(cwd=self.pc).fetch(), "raw"),
                                    ("the archive", lambda: occ_seed.ArchiveBranch(cwd=self.pc).fetch(), "archive"),
                                    ("a record is read", lambda: self.assertEqual(catchup.read_branch(cwd=self.pc), {"sessions/new.json": b"{}"}), "track-record"),
                                    ("the studies", key, "archive"), ("the About card", card, "main")):
            with self.subTest(name):
                self.git(self.pc, "reset", "-q", "--hard", start)
                self.git(self.pc, "update-ref", f"refs/remotes/origin/{branch}", "HEAD")
                r = self.pull(fetch)
                self.assertEqual((r.returncode, (self.pc / "app.txt").read_text()), (0, "2"), r.stderr)
                self.assertEqual(self.git(self.pc, "rev-parse", f"origin/{branch}"), self.git(self.github, "rev-parse", branch))    # and it did fetch

    def test_no_git_is_waited_for_without_a_limit(self):
        def spy(args, **kw):
            asked.append((args[1], kw.get("timeout")))
            return real(args, **kw)
        asked, real = [], subprocess.run
        with mock.patch.object(subprocess, "run", spy), mock.patch.dict(studies._fetched, {"at": 1e12}):
            catchup.read_branch(cwd=self.pc)
            studies.key()
        self.assertEqual({a for a, _ in asked}, {"fetch", "ls-tree", "cat-file", "rev-parse"})
        self.assertEqual([a for a, t in asked if not t], [])

    def test_the_limit_ends_the_wait_for_a_github_that_takes_the_call_and_stays_silent(self):
        """Until 29 Dec 2026 it did not on Windows: the git that talks to the network outlived the one that was ended, and held its pipes."""
        with socket.create_server(("127.0.0.1", 0)) as silent:
            calls = []
            self.addCleanup(lambda: [c.close() for c in calls])
            threading.Thread(target=lambda: [calls.append(silent.accept()[0]) for _ in range(9)], daemon=True).start()
            self.git(self.pc, "remote", "set-url", "origin", f"http://127.0.0.1:{silent.getsockname()[1]}/x")
            said = []

            def ask():
                catchup.fetch("raw", cwd=self.pc, timeout=2)                     # the copy on this disk stands
                said.append("fetched")
                try:
                    catchup.git("ls-remote", "origin", cwd=self.pc, timeout=2)
                except subprocess.TimeoutExpired:
                    said.append("no answer")
            t = threading.Thread(target=ask, daemon=True)
            t.start()
            t.join(30)
            self.assertEqual((said, bool(calls)), (["fetched", "no answer"], True))      # the server has not hung up yet

    def test_a_git_that_does_not_know_the_option_still_fetches(self):
        def old(args, **kw):
            asked.append(args)
            return SimpleNamespace(returncode=129 if "--no-write-fetch-head" in args else 0, stdout=b"", stderr=b"error: unknown option")
        asked: list = []
        with mock.patch.object(catchup.subprocess, "run", old):
            catchup.git("fetch", "-q", "origin", "raw")
        self.assertEqual(asked[1:], [["git", "fetch", "-q", "origin", "raw"]])

    def test_every_fetch_in_the_code_goes_this_way(self):
        """The three left out: a registered count's own file, which the app no longer fetches with, and two that run on GitHub's servers."""
        own = {"gexpro/reaction_lab.py", "gexpro/archive.py", "gexpro/rawsave.py"}
        bad = [f"{f.relative_to(ROOT).as_posix()}: {line.strip()}" for d in ("gexpro", "gexsys", "trackrecord", "feeds", "briefings", "tools") for f in (ROOT / d).rglob("*.py")
               if f.relative_to(ROOT).as_posix() not in own for line in f.read_text(encoding="utf-8").splitlines()
               if re.search(r'"fetch", "-', line) and "--no-write-fetch-head" not in line and not re.search(r'\b(run_git|catchup\.git|self\.git)\("fetch"', line)
               and not (f.name == "catchup.py" and line.strip().startswith('git("fetch"'))
               or re.search(r"\b(L|reaction_lab)\.(fetch|read_branch)\(|\bL\.load\(\)|reaction_lab\.load\(\)", line)]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
