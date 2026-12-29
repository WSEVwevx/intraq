"""About INTRAQ (1.0 R1 to R3): the version, where its data lives on this PC, the logs, and the backup.

  python -m gexpro backup [--out DIR]     zips the snapshots, every track record, the levels ledger, the trials' closed days, the
                                          bands' log and the briefings (BACKED_UP)
  python -m gexpro restore FILE.zip       puts them back; a file that already exists is never overwritten (graded
                                          track-record files stay as they are), so a restore only fills gaps

Everything lives in one folder, %LOCALAPPDATA%\\gexsys (data_dir()). The local log rotates at 10 MB x 5.
The About card on Data health shows the version and its commit, whether this folder is behind GitHub's main or newer than
the code that runs (the app never updates itself: `git pull`, then start it again), the data folder with a button to
open it, and the line "Not investment advice. Levels are estimates." The hosted site gets the version and commit only."""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from gexsys import atomic
from gexsys.logfmt import UtcFormatter

from . import __version__
from .catchup import run_git

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = ("gexsys", "feeds", "briefings", "trackrecord", "gexpro")      # loaded at the start; the pages are read from the folder each time
# what cannot be made again. Never `lse` or `live_price`: LSE's own prices do not leave this PC, and a backup is
# made to be taken elsewhere. docs/ARCHITECTURE.md "What is kept on this PC" says of every store whether it is here, and why not
BACKED_UP = ("snapshots", "trackrecord", "trackrecord-smile", "trackrecord-tradier", "trackrecord-occ", "ledger", "registered", "bands", "briefings")
OLDER = ("studies", "studies.json")            # in backups made before 22 Dec 2026: still restored
LAST = "last_backup.json"
LOG_BYTES, LOG_KEEP = 10 * 1024 * 1024, 5
DISCLAIMER = "Not investment advice. Levels are estimates."


def data_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "gexsys"


def label(version: str = __version__) -> str:
    """1.0.0rc1 -> "1.0 rc1", 1.0.0 -> "1.0", 1.2.3 -> "1.2.3": what the window title shows."""
    core, _, pre = version.partition("rc")
    nums = core.rstrip(".").split(".")
    short = ".".join(nums[:2]) if nums[2:] == ["0"] else ".".join(nums)
    return f"{short} rc{pre}" if pre else short


def running(git_fn) -> str:
    """The version of the code this process started with: the release's first two numbers, then how many pull requests were
    merged since that release (1.0.176), so two copies with the same number run the same code. It read "1.0" for 176
    updates in a row. Without git or the release's tag: the release's own number."""
    n = git_fn("rev-list", "--count", "--first-parent", f"v{__version__}..HEAD")
    return ".".join(__version__.split(".")[:2] + [n]) if n.isdigit() and n != "0" else __version__


def setup_logs(folder: Optional[Path] = None, level: int = logging.WARNING) -> Path:
    """The local app's log: <data>/logs/gexpro.log, 10 MB x 5, the same JSON lines as the console."""
    folder = folder or data_dir() / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "gexpro.log"
    h = logging.handlers.RotatingFileHandler(path, maxBytes=LOG_BYTES, backupCount=LOG_KEEP, encoding="utf-8")
    h.setLevel(level)
    h.setFormatter(UtcFormatter())                 # UTC with its zone (the PC may not run on ET)
    logging.getLogger().addHandler(h)
    return path


def backup(out: Optional[Path] = None, src: Optional[Path] = None, now: Optional[datetime] = None) -> Path:
    src = src or data_dir()
    out = out or src / "backups"
    out.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%d-%H%M%SZ")
    path = out / f"gexpro-backup-{stamp}.zip"

    def add(f: Path) -> None:
        for left in (5, 4, 3, 2, 1, 0):
            try:
                return z.write(f, f.relative_to(src).as_posix())
            except FileNotFoundError:                                # the running app took it away since the folder was listed: an
                return                                               # estimate older than 12 days, the 41st newest briefing
            except PermissionError:                                  # it replaces this file at this very moment
                if not left:
                    raise
                time.sleep(.2)
    try:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for p in (src / name for name in BACKED_UP):
                for f in [p] if p.is_file() else sorted(p.rglob("*")):
                    if f.is_file() and f.suffix != ".tmp":           # one that is being written has its own name until it is whole
                        add(f)
    except BaseException:                                            # a part of a backup opens like a whole one
        path.unlink(missing_ok=True)
        raise
    atomic.write_text(src / LAST, json.dumps({"at": (now or datetime.now(timezone.utc)).isoformat(), "file": str(path.resolve())}))
    return path


def last_backup(src: Optional[Path] = None) -> Optional[dict]:
    """{"at", "file", "here": whether the file is still there} of the newest backup, None when none was ever made."""
    try:
        x = json.loads(((src or data_dir()) / LAST).read_text(encoding="utf-8"))
        return dict(x, here=Path(x["file"]).exists())
    except (OSError, ValueError, KeyError):
        return None


def restore(zip_path: Path, dest: Optional[Path] = None) -> dict:
    """{"restored": n, "kept": n}: only names under BACKED_UP (or OLDER), never outside dest, never over an existing file."""
    dest = (dest or data_dir()).resolve()
    done = {"restored": 0, "kept": 0}
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            name = info.filename
            target = (dest / name).resolve()
            if name.split("/")[0] not in BACKED_UP + OLDER or dest not in target.parents:
                raise ValueError(f"not a INTRAQ backup entry: {name}")
            if target.exists():
                done["kept"] += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(info))
            done["restored"] += 1
    return done


def git(*a: str) -> str:
    r = run_git(*a, cwd=ROOT, timeout=60)
    return r.stdout.decode("utf-8", "replace").strip() if r.returncode == 0 else ""


class AboutComponent:
    name = "about"
    FETCH_EVERY = 3600.0
    COUNT_EVERY = 60.0                                   # asking git takes 60 ms, and the page asks each time it opens

    def __init__(self, git_fn=git, opener=None):
        self.git, self.opener = git_fn, opener or (lambda p: os.startfile(p))      # noqa: S606 (Windows only)
        self._fetched = float("-inf")                    # the clock counts from this PC's start: 0 held the first look back for an hour
        self._behind: tuple = (None, None)               # (counted at, commits behind)
        self._restart: tuple = (None, None)              # (counted at, commits not running)
        self._lock = threading.Lock()
        self.commit = self.git("rev-parse", "--short", "HEAD") or None
        self.version = running(self.git)                 # at the start: a later git pull does not change the running code

    def behind(self) -> Optional[int]:
        """Commits on GitHub's main that this folder does not have (None when unknown). Fetches at most hourly."""
        if time.monotonic() - self._fetched > self.FETCH_EVERY and self._lock.acquire(blocking=False):
            def fetch():
                try:
                    self.git("fetch", "-q", "origin", "main")
                finally:
                    self._fetched = time.monotonic()
                    self._lock.release()
            threading.Thread(target=fetch, daemon=True, name="about-fetch").start()
        self._behind = self._count(self._behind, "HEAD..origin/main")
        return self._behind[1]

    def restart(self) -> Optional[int]:
        """Commits in this folder that changed the program after this run started, so it does not run them yet. After a pull
        without a restart the card said "up to date" over the old code (26 Dec 2026)."""
        if self.commit:
            self._restart = self._count(self._restart, f"{self.commit}..HEAD", "--", *PROGRAM)
        return self._restart[1]

    def _count(self, last: tuple, *what: str) -> tuple:
        if last[0] is not None and time.monotonic() - last[0] <= self.COUNT_EVERY:
            return last
        got = self.git("rev-list", "--count", *what)
        return time.monotonic(), int(got) if got.isdigit() else None

    def payload(self, local: bool) -> dict:
        out = {"version": self.version, "label": label(self.version), "commit": self.commit, "disclaimer": DISCLAIMER}
        if local:
            from . import awake
            out.update(data_dir=str(data_dir()), behind=self.behind(), restart=self.restart(), backed_up=list(BACKED_UP), last_backup=last_backup(),
                       logs=str(data_dir() / "logs"), awake=awake.status())
        return out

    def routes(self) -> dict:
        return {"/api/about": lambda q: (200, self.payload(local=True))}

    def actions(self) -> dict:
        def open_folder(q):
            data_dir().mkdir(parents=True, exist_ok=True)
            self.opener(str(data_dir()))
            return 200, {"opened": True}
        return {"/api/about/open-folder": open_folder}

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def build_static(self, data: Path, state: Path) -> dict:
        data.mkdir(parents=True, exist_ok=True)
        (data / "about.json").write_text(json.dumps(self.payload(local=False)), encoding="utf-8")
        return {}

    def sources(self) -> list:
        return []
