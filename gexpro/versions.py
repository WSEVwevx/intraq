"""INTRAQ's pages as they were at a commit of ours, read from git on this PC. gexpro/dev.py answers with them: `/api/dev/versions` and
`/dev/was/<commit>/`."""
from __future__ import annotations

import io
import os
import re
import subprocess
import tarfile
import threading
import time
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
WORKS_FOR = 3 * 86400                   # a branch nobody touched for three days is only counted


def git(root: Path, *args: str, **env: str) -> str:
    """What git says, "" when it cannot. `env` is added to its environment."""
    try:
        return subprocess.run(["git", *args], cwd=root, env={**os.environ, **env}, capture_output=True, text=True, encoding="utf-8", timeout=30,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def home(root: Path) -> str:
    """The repository's page on GitHub, or "" when this copy has none."""
    url = git(root, "remote", "get-url", "origin").strip().removesuffix(".git")
    return url if url.startswith("https://") else ""


class Versions:
    """INTRAQ's pages as they were before and after a change: the files of dashboard/ at a commit of ours, read from git on this PC. A page
    gets dashboard/dev/fence.js in front of its own code, so that an old copy keeps nothing, sends nothing and makes no sound."""
    PAGE = re.compile(r"(now|[0-9a-f]{7,40})/((?:(?:assets|js)/)?[A-Za-z0-9_.-]*)")
    PATHS = ("--", "dashboard", ":!dashboard/dev")             # this dashboard's own page is not one of INTRAQ's
    KEPT = 6                                                 # about 1.3 MB each
    FENCE = b'<head><script src="/dev/fence.js"></script>'
    # the chart library as the oldest pages name it, and the same file here: a page loads nothing from another host
    CHARTS = b"https://unpkg.com/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js", b"/assets/lightweight-charts-4.2.0.js"

    def __init__(self):
        self._at: dict = {}                                  # commit -> its files, the last asked for at the end
        self._lock = threading.Lock()

    def _ours(self, commit: str) -> str:
        """The full number of a commit that is here and in HEAD or a branch of this PC, "" for any other. The question itself fetches nothing."""
        ask = lambda *a: git(ROOT, *a, GIT_NO_LAZY_FETCH="1").strip()
        full = ask("rev-parse", "-q", "--verify", commit + "^{commit}")
        return full if full and (ask("for-each-ref", "--contains", full, "--count=1", "refs/heads") or ask("merge-base", "HEAD", full) == full) else ""

    def _files(self, commit: str) -> dict:
        with self._lock:
            files = self._at.pop(commit, None)
            if files is None:
                full = self._ours(commit)
                if not full:
                    return {}
                try:                                         # a file of an old commit may still have to come
                    tar = subprocess.run(["git", "archive", "--format=tar", full, "dashboard"], cwd=ROOT, capture_output=True, timeout=30,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
                    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
                        files = {m.name.removeprefix("dashboard/"): t.extractfile(m).read() for m in t if m.isfile()}
                except (OSError, subprocess.SubprocessError, tarfile.TarError):
                    return {}                                # no git, or no pages at that commit: nothing to keep
            self._at[commit] = files
            for old in list(self._at)[:-self.KEPT]:
                del self._at[old]
            return files

    def file(self, path: str) -> Optional[tuple[bytes, str, bool]]:
        """(the file, its name, whether it can never change) for what follows /dev/was/, or None."""
        m = self.PAGE.fullmatch(path)
        if not m:
            return None
        name = m[2] or "index.html"
        if m[1] == "now":
            f = ROOT / "dashboard" / name
            body = f.read_bytes() if f.is_file() else None
        else:
            body = self._files(m[1]).get(name)
        if body is None:
            return None
        page = name == "index.html"
        return (body.replace(b"<head>", self.FENCE, 1).replace(*self.CHARTS) if page else body), name, m[1] != "now" and not page

    def rows(self) -> dict:
        """Every change that reached the pages, the newest first, each with the version before it; and the branches of the last days
        that would change them, each with where it left this version."""
        rows, name = [], lambda files: [f.removeprefix("dashboard/") for f in files if f]
        said = git(ROOT, "log", "--first-parent", "-m", "--name-only", "--format=%x01%h%x09%p%x09%ct%x09%s%x02%b%x02", *self.PATHS)
        for block in said.split("\x01")[1:]:
            head, text, files = block.split("\x02")
            commit, parents, at, subject = head.split("\t", 3)
            merged = re.match(r"Merge pull request #(\d+)", subject)
            if parents:
                rows.append({"commit": commit, "before": parents.split()[0], "at": int(at), "pr": int(merged[1]) if merged else None,
                             "title": (text.strip() if merged else "").split("\n")[0] or subject, "files": name(files.split("\n"))})
        coming = []
        for line in git(ROOT, "for-each-ref", "--no-merged", "HEAD", "refs/heads", "--format=%(refname:short)%09%(objectname:short)%09%(committerdate:unix)%09%(subject)").splitlines():
            branch, commit, at, subject = line.split("\t", 3)
            if time.time() - float(at) < WORKS_FOR and (left := git(ROOT, "merge-base", "HEAD", commit).strip()):
                files = name(git(ROOT, "diff", "--name-only", left, commit, *self.PATHS).splitlines())
                if files:
                    coming.append({"commit": commit, "before": left[:len(commit)], "at": int(at), "branch": branch, "title": subject, "files": files})
        return {"rows": rows, "coming": sorted(coming, key=lambda r: -r["at"]), "repo": home(ROOT)}
