"""The developer dashboard (http://127.0.0.1:8765/dev, command DEV): how this copy of INTRAQ runs, what is in its folders and its
log, and the owner's ideas and new looks. This PC only: the hosted build has neither the page nor its answers.

  GET  /api/dev/run     this process: its start part by part, how long each address and each calculation took, processor, memory
  GET  /api/dev/log     gexpro.log of the last days, the same message counted once, with what it means where that is known
  GET  /api/dev/files   the code (each file's tests and newest changes, the map, the changelog), then the data folders: counted in a
                        process of its own; the last count while a new one is made
  GET  /api/dev/notes   notes/ideas/ideas.json, notes/looks/looks.json, the owner's own (mine.json beside each), notes/built.json
                        (which of them are in INTRAQ now), notes/todo.json (what waits for the owner or for a day) and the marks
  GET  /api/dev/since   what reached this PC's copy of the code since a time (t, unix seconds)
  GET  /api/dev/works   what is being built on this PC and is not in the version here yet: its branches and work copies
  GET  /api/dev/replay  the saved days that can be played, and the one that plays
  GET  /api/dev/versions  every change that reached the pages (dashboard/), and the branches that would change them
  GET  /dev/was/<commit>/…  the pages as they were at that commit, from git; "now" is the folder as it stands
  POST /api/dev/mark    id, mark (yes, later, no or empty) and a note, kept in notes/ideas/marks.json for the next work session
  POST /api/dev/idea    an idea of the owner's: title, see, where, code; with id: that one changed, and with gone=1 taken away
  POST /api/dev/skin    a look the owner made: name and the tokens of dashboard/assets/terminal.css it sets; id and gone=1 as above
  POST /api/dev/replay  day and start: play it (gexpro/day_replay.py); without a day: stop

The page is dashboard/dev/. The designs it shows are single files in notes/looks/: the owner's plans, never in the
repository, so a new one needs no release."""
from __future__ import annotations

import ctypes
import io
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from gexpro import covers
from gexsys import atomic, marketcal
from gexsys.helper import here

log = logging.getLogger("gexpro.dev")
ROOT = Path(__file__).resolve().parents[1]
KEPT = 200                              # answers of one address whose times are kept
MARKS = ("yes", "later", "no", "")
COUNT_FOR = 3600.0                      # a count of the folders is good for an hour
LOG_DAYS = 14
WORKS_FOR = 3 * 86400                   # a branch nobody touched for three days is only counted

# what each data folder holds, and where else it is: the page's Data tab
HOLDS = {
    "snapshots": ("the levels of every calculation", "only here, until you run the backup"),
    "tradier_raw": ("every Tradier answer, byte for byte", "private GitHub repo, every night"),
    "tradier_raw_far": ("Tradier's later expiries, saved hourly", "private GitHub repo, every night"),
    "tradier_raw_stream": ("live option trades near the money", "private GitHub repo, every night"),
    "tradier_raw_cloud": ("what the cloud captured while this PC was off", "private GitHub repo"),
    "tradier_raw_cloud_far": ("the later expiries it captured then", "private GitHub repo"),
    "tradier_compact": ("the same Tradier answers, packed small", "private GitHub repo, every night"),
    "tradier_archive_staging": ("files on their way to the private repo", "no copy needed"),
    "ledger": ("one row of levels per half-hour", "Tradier's part: private GitHub repo; the rest when you run the backup"),
    "trackrecord": ("the public record's plans and grades", "public GitHub repo"),
    "trackrecord-tradier": ("the Tradier record's plans and grades", "private GitHub repo, every 10 minutes"),
    "trackrecord-occ": ("the open interest estimate's record", "only here, until you run the backup"),
    "trackrecord-occ-public": ("a copy of the record GitHub writes", "public GitHub repo"),
    "trackrecord-smile": ("the LSE estimate's record", "only here, until you run the backup"),
    "order_flow": ("option contracts bought and sold, a row a minute", "made again from the trades"),
    "lse": ("LSE option trades", "only here: LSE data stays on this PC"),
    "occ_cache": ("open interest files from OCC", "public GitHub repo has its own"),
    "briefings": ("the written briefings", "only here, until you run the backup"),
    "registered": ("the trials' closed days, a running test's hourly chances and the finished studies", "only here, until you run the backup"),
    "fund_lists": ("what six funds say they hold, a list a trading day", "only here: the lists stay on this PC"),
    "flow": ("who bought, who sold: the test's rows", "made again from the trades"),
    "bands": ("how far each level moves with other open interest, quotes and ratios, per calculation", "only here, until you run the backup"),
    "kept": ("what the charts read from the snapshots, so a start need not read them again", "made again from the snapshots"),
    "quant": ("price history for the Quant page", "loaded again when missing"),
    "live_price": ("the live futures price, a row a minute, against the free candles", "only here: LSE data stays on this PC"),
    "verify_smile": ("inputs of the LSE estimate's recount", "only here: LSE data stays on this PC"),
    "studies": ("inputs of an older study of the LSE estimate", "only here: LSE data stays on this PC"),
    "sessionlog": ("what the app said through a recorded session", "only here"),
    "backups": ("the zips of the backup", "none: put them on another drive"),
    "logs": ("this app's log", "no copy needed"),
    "window": ("the app window's browser profile", "no copy needed"),
}
CODE = {
    "gexsys": "options data, the gamma math, levels, the TradingView paste",
    "gexpro": "the app itself: the local server, archive, studies, Data health",
    "trackrecord": "plans frozen before the open and their grades",
    "briefings": "the morning and evening briefs, the weekly recap",
    "feeds": "news, posts, ticker quotes, the Screener",
    "dashboard": "the pages: plain JavaScript and CSS, no build step",
    "pine": "the TradingView indicator",
    "tests": "one file per subject, run by tools/run_tests.py",
    "tools": "recounts, checks, merge and deploy",
    "studies": "the rules of every edge test, fixed before its first result",
    "docs": "map, math, limits, style",
    "configs": "the settings of each market",
    ".github": "what runs on GitHub's servers",
}
# what a message means, the first that fits: (part of it or of its error's last line, the meaning, "fine": nothing to do | "watched": Data
# health says whether it still fails | "look": somebody has to)
MEANS = (
    ("MemoryError", "The PC had no memory left for a moment, so this piece was left out once. Too much ran beside INTRAQ.", "watched"),
    ("the PC may sleep again", "Normal. No session is near, so INTRAQ stops keeping the PC awake.", "fine"),
    ("keeping the PC awake", "Normal. INTRAQ keeps the PC awake around a session.", "fine"),
    ("outside the session: stopping", "Normal. The last window was closed with no session near, so the app closed itself.", "fine"),
    ("ALERT {", "A level or the regime moved. This is a market alert, not a fault.", "fine"),
    ("levels held at the close", "The futures price was too old to move the levels, so they stayed at the close's.", "fine"),
    ("measured basis", "The measured futures / index ratio looked wrong or was missing, so the calculated one was used.", "fine"),
    ("using trumpstruth.org archive", "Truth Social refused; posts came from its public archive.", "fine"),
    ("stands in", "Yahoo did not answer for this contract, so its continuous contract was used.", "fine"),
    ("tick calls failed in a row", "Tradier refused or was slow during the nightly trade record. It goes on later that night.", "watched"),
    ("being used by another process", "Another program had this file open for a moment. INTRAQ writes it again on its next round.", "watched"),
    ("page error on", "A page's own code failed. The message names the file and line.", "look"),
    ("tradier archive", "The nightly copy to the private repo failed. It tries again by itself.", "watched"),
    ("trade stream: Closed", "The line of the live option trades dropped. INTRAQ connects again by itself.", "watched"),
    ("refresh failed for", "A calculation failed. The last good levels stay on screen and it tries again.", "watched"),
    ("Too Many Requests", "The site asked INTRAQ to slow down. It waits and asks again.", "fine"),
    *((part, "The site did not answer in time, or the network dropped for a moment. It asks again by itself.", "fine")
      for part in ("timed out", "WinError 100", "Service Unavailable", "Service Temporarily Unavailable", "did not answer")),
)


class Answers:
    """How long every address took, measured by the server around the whole answer."""

    def __init__(self) -> None:
        self._by: dict = {}
        self._lock = threading.Lock()

    def add(self, path: str, seconds: float, size: int) -> None:
        with self._lock:
            r = self._by.setdefault(path, {"n": 0, "worst": 0.0, "size": 0, "times": deque(maxlen=KEPT)})
            r["n"], r["worst"], r["size"] = r["n"] + 1, max(r["worst"], seconds), size
            r["times"].append(seconds)

    def rows(self) -> list[dict]:
        with self._lock:
            got = [(p, dict(r, times=list(r["times"]))) for p, r in self._by.items()]
        ms = lambda s: round(s * 1000, 1)
        return sorted(({"path": p, "n": r["n"], "typical": ms(sorted(r["times"])[len(r["times"]) // 2]), "worst": ms(r["worst"]),
                        "last": ms(r["times"][-1]), "kb": round(r["size"] / 1024, 1), "times": [ms(t) for t in r["times"]]}
                       for p, r in got), key=lambda r: -r["typical"])


class _Memory(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_uint32), ("faults", ctypes.c_uint32), ("peak", ctypes.c_size_t), ("now", ctypes.c_size_t),
                ("rest", ctypes.c_size_t * 6)]


def process() -> dict:
    """This process as Windows sees it: when it started, processor seconds in all and of each running thread, memory."""
    out: dict = {"started": None, "up_s": None, "cpu_s": round(time.process_time(), 1), "memory_mb": None, "threads": []}
    if not hasattr(ctypes, "WinDLL"):
        return out
    k = ctypes.WinDLL("kernel32")                   # an own copy: the settings below touch nobody else's
    k.GetCurrentProcess.restype = k.OpenThread.restype = ctypes.c_void_p
    k.GetProcessTimes.argtypes = k.GetThreadTimes.argtypes = [ctypes.c_void_p] + [ctypes.POINTER(ctypes.c_uint64)] * 4
    k.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
    k.CloseHandle.argtypes = [ctypes.c_void_p]

    def times(fn, handle) -> Optional[list]:
        t = [ctypes.c_uint64() for _ in range(4)]           # made, ended, in the kernel, in the program: 100 ns steps
        return [x.value for x in t] if handle and fn(handle, *map(ctypes.byref, t)) else None
    me = k.GetCurrentProcess()
    got = times(k.GetProcessTimes, me)
    if got:
        out["started"] = got[0] / 1e7 - 11644473600          # Windows counts from 1601
        now = ctypes.c_uint64()
        k.GetSystemTimeAsFileTime(ctypes.byref(now))         # Windows' clock: a replay has one of its own
        out["up_s"] = round((now.value - got[0]) / 1e7, 1)
    m = _Memory(cb=ctypes.sizeof(_Memory))
    if k.K32GetProcessMemoryInfo(me, ctypes.byref(m), m.cb):
        out["memory_mb"] = round(m.now / 2**20)
    by: dict = {}
    for t in threading.enumerate():
        h = k.OpenThread(0x0800, False, t.native_id or 0)    # may read its times, nothing else
        spent = times(k.GetThreadTimes, h)
        if h:
            k.CloseHandle(h)
        if spent:
            name = re.sub(r"[-_ ]?\d[\d_]*( \(.*\))?$", "", t.name) or t.name
            by[name] = by.get(name, 0.0) + (spent[2] + spent[3]) / 1e7
    out["threads"] = sorted(({"name": n, "cpu_s": round(s, 2)} for n, s in by.items()), key=lambda r: -r["cpu_s"])
    return out


def read_log(folder: Path, days: int, now: datetime) -> list[dict]:
    """The log's last `days`: messages that differ only in their numbers are one row, the newest text of each."""
    since = (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
    rows: dict = {}
    for name in ("gexpro.log.1", "gexpro.log"):              # it starts a new file at 10 MB
        try:
            lines = (folder / name).read_text(encoding="utf-8", errors="replace").splitlines()
        except FileNotFoundError:
            continue
        for line in lines:
            try:
                r = json.loads(line)
                t, msg = r["t"], r["msg"]
            except (ValueError, KeyError, TypeError):        # cut off by a power loss
                continue
            if t < since:
                continue
            key = (r.get("lvl"), r.get("log"), re.sub(r"\d+", "#", msg)[:110])
            e = rows.setdefault(key, {"level": r.get("lvl"), "log": r.get("log"), "n": 0, "first": t, "trace": None, "days": {}})
            day = datetime.fromisoformat(t).astimezone(marketcal.NY).date().isoformat()
            e["days"][day] = e["days"].get(day, 0) + 1
            e.update(n=e["n"] + 1, last=t, msg=msg[:400], trace=(r.get("exc") or e["trace"] or "")[-3000:] or None)
    for e in rows.values():
        said = e["msg"] + "\n" + (e["trace"] or "").rstrip().split("\n")[-1]
        e["means"], e["is"] = next(((words, what) for part, words, what in MEANS if part in said), (None, "look"))
    return sorted(rows.values(), key=lambda e: e["last"], reverse=True)


def _git(root: Path, *args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _home(root: Path) -> str:
    """The repository's page on GitHub, or "" when this copy has none."""
    url = _git(root, "remote", "get-url", "origin").strip().removesuffix(".git")
    return url if url.startswith("https://") else ""


def _works(root: Path, now: float) -> dict:
    copies, at = {}, ""
    for line in _git(root, "worktree", "list", "--porcelain").splitlines():
        key, _, what = line.partition(" ")
        if key == "worktree":
            at = what
        elif key in ("branch", "detached"):
            copies[what.removeprefix("refs/heads/") or Path(at).name] = at
    rows = {}
    for line in _git(root, "for-each-ref", "--no-merged", "HEAD", "refs/heads", "--format=%(refname:short)%09%(committerdate:unix)%09%(subject)").splitlines():
        name, when, subject = line.split("\t", 2)
        rows[name] = {"branch": name, "at": float(when), "subject": subject, "files": 0}
    for name, folder in copies.items():
        changed = [line[3:].split(" -> ")[-1].strip('"') for line in _git(Path(folder), "status", "--porcelain").splitlines()]
        times = [f.stat().st_mtime for f in (Path(folder, c) for c in changed[:200]) if f.exists()]
        if changed:
            r = rows.setdefault(name, {"branch": name, "at": 0.0, "subject": ""})
            r.update(files=len(changed), at=max([r["at"], *times]), here=Path(folder) == root)
    new = sorted((r for r in rows.values() if now - r["at"] < WORKS_FOR), key=lambda r: -r["at"])
    for r in new:
        r["commits"] = int(_git(root, "rev-list", "--count", "--no-merges", f"HEAD..{r['branch']}").strip() or 0)
    return {"works": new, "older": len(rows) - len(new)}


def _weigh(folder: str) -> dict:
    n = size = 0
    newest, todo = 0.0, [folder]
    while todo:
        try:
            with os.scandir(todo.pop()) as entries:
                for e in entries:
                    if e.is_dir(follow_symlinks=False):
                        todo.append(e.path)
                    else:
                        s = e.stat()                         # from the folder's listing: no file is opened
                        n, size, newest = n + 1, size + s.st_size, max(newest, s.st_mtime)
        except OSError:                                      # gone meanwhile
            continue
    return {"files": n, "bytes": size, "newest": newest or None}


def count_data(data: str) -> dict:
    return {"counted": datetime.now(timezone.utc).isoformat(),
            "data": [dict(_weigh(e.path), name=e.name) for e in os.scandir(data) if e.is_dir()] if os.path.isdir(data) else []}


def changelog(text: str) -> list[dict]:
    """CHANGELOG.md as rows, the newest first: the day or the version, the kind of change, its words."""
    rows, at, kind = [], "", ""
    for line in text.splitlines():
        if line.startswith("## ") or line.startswith("### ") and line[4:5].isdigit():
            at, kind = line.lstrip("# "), ""
        elif line.startswith("###"):
            kind = line.lstrip("# ")
        elif line.startswith("- "):
            rows.append({"day": at, "kind": kind, "text": line[2:].strip()})
        elif line.startswith("  ") and rows and line.strip():
            rows[-1]["text"] += " " + line.strip()
    return rows


def count_code(root: str, covering: bool = True) -> dict:
    """The code: files, lines and the tests of each, the newest changes, the changelog, and what docs/MAP.md says each file owns.
    Without `covering` the tests of a file are None, not known yet: they take most of the time."""
    here_, files, tests, pages = Path(root), [], {}, {}
    tracked = _git(here_, "ls-files").splitlines() or \
        [f.relative_to(here_).as_posix() for at in CODE for f in (here_ / at).rglob("*") if f.is_file() and "__pycache__" not in f.parts]
    for name in tracked:                                     # without git (a downloaded copy): the folders as they are
        try:
            body = (here_ / name).read_bytes()
        except OSError:
            continue
        files.append({"path": name, "bytes": len(body), "lines": 0 if b"\0" in body[:4096] else body.count(b"\n")})
        if re.fullmatch(r"tests/test_\w+\.py", name):
            tests[name] = body.decode("utf-8", "replace")
        elif covers.PAGE.fullmatch(name):
            pages[name] = body.decode("utf-8", "replace")
    with covers.kept():
        covered = covers.tests_of([f["path"] for f in files], tests, pages) if covering else {}
    for f in files:                                          # its own tests: those that look through whole folders would stand at every file
        f["tests"] = sorted(t for t, why in covered.get(f["path"], {}).items() if why not in covers.WIDE) if covering else None
    merged, by = [], {f["path"]: f for f in files}
    for part in _git(here_, "log", "--no-merges", "--name-only", "--pretty=%x01%h%x09%aI%x09%s").split("\x01")[1:]:
        head, *names = part.splitlines()
        change = dict(zip(("commit", "at", "subject"), head.split("\t", 2)))
        merged.append(change)
        for f in (by[n] for n in names if n in by):          # each file: how often it changed in all, and the newest eight times
            f["changed"] = f.get("changed", 0) + 1
            f.setdefault("last", []).extend([len(merged) - 1] if f["changed"] <= 8 else [])
    text = lambda name: (here_ / name).read_text(encoding="utf-8") if (here_ / name).is_file() else ""
    rows = []
    try:
        for line in text("docs/MAP.md").splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split(" | ")] if line.startswith("| ") and "`" in line else []
            if len(cells) > 1:                               # a row of one of its tables: the cell that names a file, then the rest
                where = next((c for c in cells if c.startswith("`") and "/" in c), cells[0])
                rows.append({"where": where, "what": "; ".join(c for c in cells if c is not where)})
    except OSError:
        pass
    used = sorted({i for f in files for i in f.get("last", ())} | set(range(min(60, len(merged)))))
    at = {i: n for n, i in enumerate(used)}
    for f in files:
        f["last"] = [at[i] for i in f.get("last", ())]
    return {"code": files, "commits": [merged[i] for i in used], "map": rows, "built": changelog(text("CHANGELOG.md")), "repo": _home(here_)}


def in_session(now: datetime) -> Optional[str]:
    """Why nothing heavy starts now: from an hour before the open to a quarter past the close the live levels need this PC."""
    d = now.astimezone(marketcal.NY).date()
    end = marketcal.rth_close_dt(d) + timedelta(minutes=15)
    if marketcal.is_trading_day(d) and marketcal.rth_open_dt(d) - timedelta(hours=1) <= now < end:
        return f"Not in the session: the live levels need this PC until {marketcal.clock(end)} ET"
    return None


QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)      # what they start is as quiet


class TestRuns:
    """The tests of a file, or all of them, run by a click on the Code tab: tools/run_tests.py on the code in this folder, in a process
    of its own at low priority. One run at a time, and none around a session."""
    LONGEST_S = 900                                          # one that hangs is ended: nobody could start another

    def __init__(self, root: Path = ROOT, clock: Callable = lambda: datetime.now(timezone.utc), run: Optional[Callable] = None):
        self.root, self.clock, self._run = root, clock, run  # no `run`: subprocess.Popen when it is asked for, which a replay has shut
        self._p: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self.last: dict = {}                                 # the newest run: its names, when, how long, whether it passed, what it said

    def start(self, names: list[str]) -> Optional[str]:
        """None when they run, else why not. No names: all of them."""
        known = {p.stem[5:] for p in (self.root / "tests").glob("test_*.py")}
        with self._lock:
            why = in_session(self.clock()) or ("Tests are running already" if self._p else None) or (None if set(names) <= known else "There is no such test")
            if why:
                return why
            try:
                self._p = (self._run or subprocess.Popen)(
                    [sys.executable, "tools/run_tests.py", *names], cwd=self.root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", creationflags=QUIET)
            except OSError as e:
                return f"They could not be started: {e}"
            self.last = {"names": names, "at": time.time(), "took": None, "ok": None, "said": ""}
            threading.Thread(target=self._listen, args=(self._p, self.last), daemon=True, name="dev-tests").start()
        return None

    def _listen(self, p, mine: dict) -> None:
        late = threading.Timer(self.LONGEST_S, p.kill)
        late.daemon = True
        late.start()
        with p.stdout:
            said = "".join(p.stdout)                         # to its end: a full pipe would stop it
        code = p.wait()
        late.cancel()
        mine.update(said=said[-12000:], ok=code == 0, took=time.time() - mine["at"])
        with self._lock:
            self._p = None if self._p is p else self._p

    def stop(self) -> None:
        with self._lock:
            if self._p:
                self._p.kill()

    def state(self) -> dict:
        return {"on": self._p is not None, "not_now": in_session(self.clock()), **self.last}


class Replays:
    """A saved day played beside the app, to see the pages move while the market is shut (gexpro/day_replay.py): a process of its own
    at low priority, with its own clock, folder and address. It ends with the app, because its input closes."""
    DAYS = 20
    STARTS = ("09:25", "11:00", "13:00", "15:00")

    def __init__(self, raw: Callable[[], Path], clock: Callable = lambda: datetime.now(timezone.utc), run: Callable = subprocess.Popen):
        self.raw, self.clock, self._run = raw, clock, run
        self._p: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self.day = self.url = self.why = None

    def days(self) -> list[str]:
        """The sessions that are over and whose Tradier answers are saved for both markets, the newest first."""
        try:
            saved = [{e.name for e in os.scandir(self.raw() / root) if e.is_dir()} for root in ("NDX", "SPX")]
        except OSError:
            return []
        days = [datetime.strptime(n, "%Y%m%d").date() for n in saved[0] & saved[1] if re.fullmatch(r"\d{8}", n)]
        return [d.isoformat() for d in sorted(days, reverse=True) if marketcal.is_trading_day(d) and marketcal.rth_close_dt(d) < self.clock()][:self.DAYS]

    def not_now(self) -> Optional[str]:
        return in_session(self.clock())

    def play(self, day: str, start: str) -> Optional[str]:
        """None when it was started, else why not."""
        why = self.not_now() or (None if day in self.days() and start in self.STARTS else "That day is not saved on this PC")
        if why:
            return why
        with self._lock:
            self._end()
            self._p = self._run([sys.executable, "-m", "gexpro.day_replay", "--day", day, "--start", start, "--every", "5", "--while-asked"], cwd=ROOT,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                errors="replace", creationflags=QUIET)
            self.day, self.url, self.why = day, None, None
            threading.Thread(target=self._listen, args=(self._p,), daemon=True, name="dev-replay").start()
        return None

    def _listen(self, p) -> None:
        said = ""
        for line in p.stdout:                                # read to its end: a full pipe would stop it
            said = line.strip() or said
            if self._p is p and self.url is None and "http://" in line:
                self.url = "http://" + line.split("http://", 1)[1].split()[0]
        p.wait()
        if self._p is p:                                     # it ended by itself, not because it was told to
            self._p, self.url, self.why = None, None, said[-300:] or "It ended without a word"

    def _end(self) -> None:
        p, self._p = self._p, None
        self.day = self.url = self.why = None
        if p is None:
            return
        try:
            p.stdin.close()
            p.wait(5)                                        # it puts its folder away
        except (OSError, subprocess.TimeoutExpired):
            p.kill()

    def stop(self) -> None:
        with self._lock:
            self._end()

    def state(self) -> dict:
        return {"days": self.days(), "starts": self.STARTS, "not_now": self.not_now(), "day": self.day, "url": self.url, "why": self.why, "on": self._p is not None}


# a look the owner made: only these may go into its style sheet, so nothing else ever can
TOKEN = re.compile(r"--[a-z0-9-]{1,24}")
VALUE = re.compile(r'#[0-9a-f]{6}|\d{1,3}(\.\d{1,2})?px|transparent|"[A-Za-z0-9 ]{1,40}",(sans-serif|serif|monospace)')
WHERE = {"all": ":root", "dark": ':root:not([data-theme="light"])', "light": ':root[data-theme="light"]'}


def style_sheet(tokens: dict) -> str:
    """{"all" | "dark" | "light": {token: value}} as CSS laid over the app's own."""
    bad = [f"{k}: {v}" for at in tokens.values() for k, v in at.items() if not TOKEN.fullmatch(k) or not VALUE.fullmatch(str(v))]
    if bad or not set(tokens) <= set(WHERE) or not any(tokens.values()):
        raise ValueError("not a look: " + (", ".join(bad[:3]) or "nothing is changed"))
    return "".join(f"{WHERE[k]}{{{';'.join(f'{t}:{v}!important' for t, v in at.items())}}}\n" for k, at in tokens.items() if at)


class Versions:
    """INTRAQ's pages as they were before and after a change: the files of dashboard/ at any commit, read from git on this PC. A page
    gets dashboard/dev/fence.js in front of its own code, so that an old copy keeps nothing, sends nothing and makes no sound."""
    PAGE = re.compile(r"(now|[0-9a-f]{7,40})/((?:(?:assets|js)/)?[A-Za-z0-9_.-]*)")
    PATHS = ("--", "dashboard", ":!dashboard/dev")             # this dashboard's own page is not one of INTRAQ's
    KEPT = 6                                                 # about 1.3 MB each
    FENCE = b'<head><script src="/dev/fence.js"></script>'

    def __init__(self):
        self._at: dict = {}                                  # commit -> its files, the last asked for at the end
        self._lock = threading.Lock()

    def _files(self, commit: str) -> dict:
        with self._lock:
            files = self._at.pop(commit, None)
            if files is None:
                files = {}
                try:
                    tar = subprocess.run(["git", "archive", "--format=tar", commit, "dashboard"], cwd=ROOT, capture_output=True, timeout=30,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
                    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
                        files = {m.name.removeprefix("dashboard/"): t.extractfile(m).read() for m in t if m.isfile()}
                except (OSError, subprocess.SubprocessError, tarfile.TarError):
                    return {}                                # no git, or no such commit: nothing to keep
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
        return (body.replace(b"<head>", self.FENCE, 1) if page else body), name, m[1] != "now" and not page

    def rows(self) -> dict:
        """Every change that reached the pages, the newest first, each with the version before it; and the branches of the last days
        that would change them, each with where it left this version."""
        rows, name = [], lambda files: [f.removeprefix("dashboard/") for f in files if f]
        said = _git(ROOT, "log", "--first-parent", "-m", "--name-only", "--format=%x01%h%x09%p%x09%ct%x09%s%x02%b%x02", *self.PATHS)
        for block in said.split("\x01")[1:]:
            head, text, files = block.split("\x02")
            commit, parents, at, subject = head.split("\t", 3)
            merged = re.match(r"Merge pull request #(\d+)", subject)
            if parents:
                rows.append({"commit": commit, "before": parents.split()[0], "at": int(at), "pr": int(merged[1]) if merged else None,
                             "title": (text.strip() if merged else "").split("\n")[0] or subject, "files": name(files.split("\n"))})
        coming = []
        for line in _git(ROOT, "for-each-ref", "--no-merged", "HEAD", "refs/heads", "--format=%(refname:short)%09%(objectname:short)%09%(committerdate:unix)%09%(subject)").splitlines():
            branch, commit, at, subject = line.split("\t", 3)
            if time.time() - float(at) < WORKS_FOR and (left := _git(ROOT, "merge-base", "HEAD", commit).strip()):
                files = name(_git(ROOT, "diff", "--name-only", left, commit, *self.PATHS).splitlines())
                if files:
                    coming.append({"commit": commit, "before": left[:len(commit)], "at": int(at), "branch": branch, "title": subject, "files": files})
        return {"rows": rows, "coming": sorted(coming, key=lambda r: -r["at"]), "repo": _home(ROOT)}


class DevComponent:
    name = "dev"
    watches_server = True                                    # files(), answered() and started() are for the server (server.watcher)

    def __init__(self, workers: Callable[[], dict], data: Callable[[], Path], page: Path, notes: Path = ROOT / "notes",
                 call: Callable = here):
        self.workers, self.data, self.page, self.notes, self.call = workers, data, page, notes, call
        self.replays = Replays(lambda: self.data() / "tradier_raw")
        self.versions = Versions()
        self.test_runs = TestRuns()
        self.answers = Answers()
        self.parts: list = []                                # each component's start: (name, when, seconds)
        self.made: dict = {}                                 # which file answers an address
        self._counted: Optional[dict] = None
        self._counted_at = 0.0
        self._works: Optional[dict] = None
        self._works_at = 0.0
        self._counting = threading.Lock()
        self._marking = threading.Lock()                     # one change of the owner's files at a time

    # what the server tells it (gexpro/server.py)
    def answered(self, path: str, seconds: float, size: int) -> None:
        if not path.startswith("/api/dev/"):                 # the pages' answers, not this dashboard's own
            self.answers.add(path, seconds, size)

    def started(self, name: str, at: float, seconds: float) -> None:
        self.parts.append((name, at, seconds))

    def owned(self, components) -> None:
        # a replay's stand-ins answer for the real parts: no name here, and the page takes the one docs/MAP.md gives
        for c in components:
            module = type(c).__module__
            for path in c.routes():
                self.made[path] = "" if module in ("__main__", "gexpro.day_replay") else module.replace(".", "/") + ".py"

    def files(self) -> dict:
        return {"dev": self.page, "dev/looks": self.notes / "looks"}

    # the answers
    def run(self) -> dict:
        p = process()
        t0 = p["started"] or (self.parts[0][1] if self.parts else time.time())
        disk = shutil.disk_usage(self.data() if self.data().exists() else ROOT)
        return {"started": t0, "up_s": p["up_s"] or time.time() - t0, "python": platform.python_version(), "pid": os.getpid(), "cpu_s": p["cpu_s"],
                "cores": os.cpu_count(), "memory_mb": p["memory_mb"], "threads": p["threads"],
                "disk": {"free": disk.free, "total": disk.total},
                "start": [{"name": n, "from_ms": round((at - t0) * 1000), "took_ms": round(s * 1000)} for n, at, s in self.parts],
                "answers": self.answers.rows(), "made": self.made,
                "calculations": {k: list(getattr(w, "took", ())) for k, w in dict(self.workers()).items()}}

    def logged(self, q: dict) -> dict:
        days = min(max(int((q.get("days") or [LOG_DAYS])[0]), 1), 60)
        return {"days": days, "file": str(self.data() / "logs" / "gexpro.log"),
                "rows": read_log(self.data() / "logs", days, datetime.now(timezone.utc))}

    def counts(self) -> dict:
        """The last count at once; a new one behind it when that is older than an hour or there is none yet."""
        if (self._counted is None or time.monotonic() - self._counted_at > COUNT_FOR) and self._counting.acquire(blocking=False):
            def count() -> None:
                try:                                         # the files take a second or two, their tests and the folders ten
                    if self._counted is None:                # half the page waits for the files: they come without their tests first
                        self._counted = self.call("gexpro.dev:count_code", str(ROOT), False)
                    self._counted = {**(self._counted or {}), **self.call("gexpro.dev:count_code", str(ROOT))}
                    self._counted = {**self._counted, **self.call("gexpro.dev:count_data", str(self.data()))}
                    self._counted_at = time.monotonic()
                except Exception:                            # noqa: BLE001 - the page says it has no count
                    log.exception("the folders could not be counted")
                finally:
                    self._counting.release()
            threading.Thread(target=count, daemon=True, name="dev-count").start()
        return dict(self._counted or {}, counting=self._counting.locked(), holds=HOLDS, does=CODE)

    def _read(self, name: str, empty):
        try:
            return json.loads((self.notes / name).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return empty

    def notes_answer(self) -> dict:
        built = self._read("built.json", {})                 # by id, what of them is in INTRAQ now: the owner's own stay as they wrote them
        both = lambda at: [dict(x, built=built[x["id"]]) if x["id"] in built else x for x in
                           self._read(f"{at}/{at}.json", []) + [dict(x, mine=True, file=f"{x['id']}.css") for x in self._read(f"{at}/mine.json", [])]]
        return {"ideas": both("ideas"), "looks": both("looks"), "todo": self._read("todo.json", []), "marks": self._read("ideas/marks.json", {}),
                "pairs": self._read("looks/pairs.json", []),
                "folder": str(self.notes)}

    def since(self, q: dict) -> dict:
        """What reached this PC's copy of the code after `t`: by where its HEAD stood then, not by when a change was written."""
        t = max(float((q.get("t") or [0])[0]), time.time() - 30 * 86400)
        was = _git(ROOT, "rev-parse", "-q", "--verify", f"HEAD@{{{datetime.fromtimestamp(t, timezone.utc):%Y-%m-%d %H:%M:%S +0000}}}").strip()
        rows = _git(ROOT, "log", "--no-merges", "-n", "60", "--pretty=%h%x09%cI%x09%s", f"{was}..HEAD").splitlines() if was else []
        return {"since": t, "changes": [dict(zip(("commit", "at", "subject"), r.split("\t", 2))) for r in rows]}

    def works(self) -> dict:
        """The branches with changes this version does not have, and the work copies with files that are not committed, the last
        touched first. Read from git on this PC, at most twice a minute; GitHub is not asked."""
        if self._works is None or time.monotonic() - self._works_at > 30:
            self._works, self._works_at = _works(ROOT, time.time()), time.monotonic()
        return self._works

    def _own(self, at: str, q: dict, fields: Optional[dict], beside: Callable = lambda what: None) -> tuple[int, dict]:
        """The owner's own entry of notes/<at>/mine.json that `q` names, or a new one when it names none: `fields` put into it, or
        the entry taken away, and its mark with it (None). `beside` writes what belongs to it first."""
        what = (q.get("id") or [""])[0]
        with self._marking:
            mine = self._read(f"{at}/mine.json", [])         # one that cannot be read is an error, never written over
            was = next((x for x in mine if x["id"] == what), None)
            if was is None and (what or fields is None):
                return 400, {"error": "that is not one of yours"}
            if was is None:
                what = f"mine-{time.time_ns() // 10**6:x}"
                mine.append(was := {"id": what, "made": datetime.now(timezone.utc).isoformat()})
            if fields is None:
                mine.remove(was)
            else:
                beside(what)
                was.update(fields)
            atomic.write_text(self.notes / at / "mine.json", json.dumps(mine, indent=1, ensure_ascii=False))
            if fields is None and what in (marks := self._read("ideas/marks.json", {})):
                marks.pop(what)
                atomic.write_text(self.notes / "ideas/marks.json", json.dumps(marks, indent=1, ensure_ascii=False))
        return 200, dict(self.notes_answer(), id=what)

    def idea(self, q: dict) -> tuple[int, dict]:
        if q.get("gone"):
            return self._own("ideas", q, None)
        title, see, where, code = ((q.get(k) or [""])[0].strip() for k in ("title", "see", "where", "code"))
        if not title:
            return 400, {"error": "it needs a title"}
        return self._own("ideas", q, {"title": title[:120], "see": see[:3000], "size": "Yours", "where": where[:120] or "Anywhere", "code": code[:3000]})

    def skin(self, q: dict) -> tuple[int, dict]:
        if q.get("gone"):
            return self._own("looks", q, None)               # its style sheet stays in the folder
        try:
            tokens = json.loads((q.get("tokens") or ["{}"])[0])
            sheet = style_sheet(tokens)
        except (ValueError, AttributeError, TypeError) as e:
            return 400, {"error": str(e)}
        name = (q.get("name") or [""])[0].strip()[:40] or "My look"
        write = lambda what: atomic.write_text(self.notes / f"looks/{what}.css", sheet)
        return self._own("looks", q, {"name": name, "page": "cockpit", "skin": True, "tokens": tokens}, write)

    def replay(self, q: dict) -> tuple[int, dict]:
        day, start = ((q.get(k) or [""])[0].strip() for k in ("day", "start"))
        why = self.replays.play(day, start or Replays.STARTS[0]) if day else self.replays.stop()
        return (409, {"error": why}) if why else (200, self.replays.state())

    def mark(self, q: dict) -> tuple[int, dict]:
        what, mark, note = ((q.get(k) or [""])[0].strip() for k in ("id", "mark", "note"))
        known = {x["id"] for at in ("ideas", "looks", "todo") for x in self.notes_answer()[at]}
        if what not in known or mark not in MARKS:
            return 400, {"error": "no such idea" if what not in known else "no such mark"}
        with self._marking:
            marks = self._read("ideas/marks.json", {})       # one that cannot be read is an error, never written over
            if mark or note:
                marks[what] = {"mark": mark, "note": note[:2000], "at": datetime.now(timezone.utc).isoformat()}
            else:
                marks.pop(what, None)
            atomic.write_text(self.notes / "ideas/marks.json", json.dumps(marks, indent=1, ensure_ascii=False))
        return 200, {"marks": marks}

    def tests(self, q: dict) -> tuple[int, dict]:
        why = self.test_runs.start((q.get("names") or [""])[0].split())
        return (409, {"error": why}) if why else (200, self.test_runs.state())

    def routes(self) -> dict:
        return {"/api/dev/run": lambda q: (200, self.run()), "/api/dev/log": lambda q: (200, self.logged(q)),
                "/api/dev/files": lambda q: (200, self.counts()), "/api/dev/notes": lambda q: (200, self.notes_answer()),
                "/api/dev/since": lambda q: (200, self.since(q)), "/api/dev/works": lambda q: (200, self.works()),
                "/api/dev/replay": lambda q: (200, self.replays.state()), "/api/dev/versions": lambda q: (200, self.versions.rows()),
                "/api/dev/tests": lambda q: (200, self.test_runs.state())}

    def actions(self) -> dict:
        return {"/api/dev/mark": self.mark, "/api/dev/idea": self.idea, "/api/dev/skin": self.skin, "/api/dev/replay": self.replay,
                "/api/dev/tests": self.tests}

    def start(self) -> None:
        pass

    def stop(self) -> None:
        self.replays.stop()
        self.test_runs.stop()

    def build_static(self, data: Path, state: Path) -> dict:
        return {}

    def sources(self) -> list:
        return []
