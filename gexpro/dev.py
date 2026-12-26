"""The developer dashboard (http://127.0.0.1:8765/dev, command DEV): how this copy of INTRAQ runs, what is in its folders and its
log, and the owner's ideas and new looks. This PC only: the hosted build has neither the page nor its answers.

  GET  /api/dev/run     this process: its start part by part, how long each address and each calculation took, processor, memory
  GET  /api/dev/log     gexpro.log of the last days, the same message counted once, with what it means where that is known
  GET  /api/dev/files   the data folders and the code, counted in a process of its own; the last count while a new one is made
  GET  /api/dev/notes   notes/ideas/ideas.json, notes/looks/looks.json and the owner's marks
  POST /api/dev/mark    id, mark (yes, later, no or empty) and a note, kept in notes/ideas/marks.json for the next work session

The page is dashboard/dev/. The designs it shows are single files in notes/looks/: the owner's plans, never in the
repository, so a new one needs no release."""
from __future__ import annotations

import ctypes
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from gexsys import atomic
from gexsys.helper import here

log = logging.getLogger("gexpro.dev")
ROOT = Path(__file__).resolve().parents[1]
KEPT = 200                              # answers of one address whose times are kept
MARKS = ("yes", "later", "no", "")
COUNT_FOR = 3600.0                      # a count of the folders is good for an hour
LOG_DAYS = 14

# what each data folder holds, and where else it is: the page's Data tab
HOLDS = {
    "snapshots": ("the levels of every calculation", "only here, until you run the backup"),
    "tradier_raw": ("every Tradier answer, byte for byte", "private GitHub repo, every night"),
    "tradier_raw_far": ("Tradier's later expiries, saved hourly", "private GitHub repo, every night"),
    "tradier_raw_stream": ("live option trades near the money", "private GitHub repo, every night"),
    "tradier_raw_cloud": ("what the cloud captured while this PC was off", "private GitHub repo"),
    "tradier_compact": ("the same Tradier answers, packed small", "private GitHub repo, every night"),
    "tradier_archive_staging": ("files on their way to the private repo", "no copy needed"),
    "ledger": ("one row of levels per half-hour", "Tradier's part: private GitHub repo"),
    "trackrecord": ("the public record's plans and grades", "public GitHub repo"),
    "trackrecord-tradier": ("the Tradier record's plans and grades", "private GitHub repo, every 10 minutes"),
    "trackrecord-occ": ("the open interest estimate's record", "only here, until you run the backup"),
    "trackrecord-occ-public": ("a copy of the record GitHub writes", "public GitHub repo"),
    "trackrecord-smile": ("the LSE estimate's record", "only here: LSE data stays on this PC"),
    "lse": ("LSE option trades", "only here: LSE data stays on this PC"),
    "occ_cache": ("open interest files from OCC", "public GitHub repo has its own"),
    "briefings": ("the written briefings", "only here"),
    "flow": ("who bought, who sold: the test's rows", "made again from the trades"),
    "bands": ("how far each level could sit off, per calculation", "only here"),
    "kept": ("what the charts read from the snapshots, so a start need not read them again", "made again from the snapshots"),
    "quant": ("price history for the Quant page", "loaded again when missing"),
    "live_price": ("the futures price made from SPY and QQQ trades", "only here"),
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
# what a message means, the first that fits: (part of it, the meaning, "fine": nothing to do | "watched": Data health says whether
# it still fails | "look": somebody has to)
MEANS = (
    ("the PC may sleep again", "Normal. No session is near, so INTRAQ stops keeping the PC awake.", "fine"),
    ("keeping the PC awake", "Normal. INTRAQ keeps the PC awake around a session.", "fine"),
    ("outside the session: stopping", "Normal. The last window was closed with no session near, so the app closed itself.", "fine"),
    ("ALERT {", "A level or the regime moved. This is a market alert, not a fault.", "fine"),
    ("levels held at the close", "The futures price was too old to move the levels, so they stayed at the close's.", "fine"),
    ("measured basis", "The measured futures / index ratio looked wrong or was missing, so the calculated one was used.", "fine"),
    ("using trumpstruth.org archive", "Truth Social refused; posts came from its public archive.", "fine"),
    ("stands in", "Yahoo did not answer for this contract, so its continuous contract was used.", "fine"),
    ("tick calls failed in a row", "Tradier refused or was slow during the nightly trade record. It goes on later that night.", "watched"),
    ("page error on", "A page's own code failed. The message names the file and line.", "look"),
    ("tradier archive", "The nightly copy to the private repo failed. It tries again by itself.", "watched"),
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
    out: dict = {"started": None, "cpu_s": round(time.process_time(), 1), "memory_mb": None, "threads": []}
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
            e = rows.setdefault(key, {"level": r.get("lvl"), "log": r.get("log"), "n": 0, "first": t, "trace": None})
            e.update(n=e["n"] + 1, last=t, msg=msg[:400], trace=(r.get("exc") or e["trace"] or "")[-3000:] or None)
    for e in rows.values():
        e["means"], e["is"] = next(((words, what) for part, words, what in MEANS if part in e["msg"]), (None, "look"))
    return sorted(rows.values(), key=lambda e: e["last"], reverse=True)


def _git(root: Path, *args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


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


def count_files(data: str, root: str) -> dict:
    """The data folders, and the code: files, lines, the newest merges and what docs/MAP.md says each file owns."""
    folders = [dict(_weigh(e.path), name=e.name) for e in os.scandir(data) if e.is_dir()] if os.path.isdir(data) else []
    here_, files = Path(root), []
    tracked = _git(here_, "ls-files").splitlines() or \
        [f.relative_to(here_).as_posix() for at in CODE for f in (here_ / at).rglob("*") if f.is_file() and "__pycache__" not in f.parts]
    for name in tracked:                                     # without git (a downloaded copy): the folders as they are
        try:
            body = (here_ / name).read_bytes()
        except OSError:
            continue
        files.append({"path": name, "bytes": len(body), "lines": 0 if b"\0" in body[:4096] else body.count(b"\n")})
    merged = [dict(zip(("commit", "at", "subject"), line.split("\t", 2)))
              for line in _git(here_, "log", "--no-merges", "-n", "60", "--pretty=%h%x09%aI%x09%s").splitlines()]
    rows = []
    try:
        for line in (here_ / "docs/MAP.md").read_text(encoding="utf-8").splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split(" | ")] if line.startswith("| ") and "`" in line else []
            if len(cells) > 1:                               # a row of one of its tables: the cell that names a file, then the rest
                where = next((c for c in cells if c.startswith("`") and "/" in c), cells[0])
                rows.append({"where": where, "what": "; ".join(c for c in cells if c is not where)})
    except OSError:
        pass
    return {"counted": datetime.now(timezone.utc).isoformat(), "data": folders, "code": files, "commits": merged, "map": rows}


class DevComponent:
    name = "dev"
    watches_server = True                                    # files(), answered() and started() are for the server (server.watcher)

    def __init__(self, workers: Callable[[], dict], data: Callable[[], Path], page: Path, notes: Path = ROOT / "notes",
                 call: Callable = here):
        self.workers, self.data, self.page, self.notes, self.call = workers, data, page, notes, call
        self.answers = Answers()
        self.parts: list = []                                # each component's start: (name, when, seconds)
        self._counted: Optional[dict] = None
        self._counted_at = 0.0
        self._counting = threading.Lock()
        self._marking = threading.Lock()

    # what the server tells it (gexpro/server.py)
    def answered(self, path: str, seconds: float, size: int) -> None:
        if not path.startswith("/api/dev/"):                 # the pages' answers, not this dashboard's own
            self.answers.add(path, seconds, size)

    def started(self, name: str, at: float, seconds: float) -> None:
        self.parts.append((name, at, seconds))

    def files(self) -> dict:
        return {"dev": self.page, "dev/looks": self.notes / "looks"}

    # the answers
    def run(self) -> dict:
        p = process()
        t0 = p["started"] or (self.parts[0][1] if self.parts else time.time())
        disk = shutil.disk_usage(self.data() if self.data().exists() else ROOT)
        return {"now": time.time(), "started": t0, "python": platform.python_version(), "pid": os.getpid(), "cpu_s": p["cpu_s"],
                "cores": os.cpu_count(), "memory_mb": p["memory_mb"], "threads": p["threads"],
                "disk": {"free": disk.free, "total": disk.total},
                "start": [{"name": n, "from_ms": round((at - t0) * 1000), "took_ms": round(s * 1000)} for n, at, s in self.parts],
                "answers": self.answers.rows(),
                "calculations": {k: list(getattr(w, "took", ())) for k, w in dict(self.workers()).items()}}

    def logged(self, q: dict) -> dict:
        days = min(max(int((q.get("days") or [LOG_DAYS])[0]), 1), 60)
        return {"days": days, "file": str(self.data() / "logs" / "gexpro.log"),
                "rows": read_log(self.data() / "logs", days, datetime.now(timezone.utc))}

    def counts(self) -> dict:
        """The last count at once; a new one behind it when that is older than an hour or there is none yet."""
        if (self._counted is None or time.monotonic() - self._counted_at > COUNT_FOR) and self._counting.acquire(blocking=False):
            def count() -> None:
                try:
                    self._counted = self.call("gexpro.dev:count_files", str(self.data()), str(ROOT))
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
        return {"ideas": self._read("ideas/ideas.json", []), "looks": self._read("looks/looks.json", []),
                "marks": self._read("ideas/marks.json", {}), "folder": str(self.notes)}

    def mark(self, q: dict) -> tuple[int, dict]:
        what, mark, note = ((q.get(k) or [""])[0].strip() for k in ("id", "mark", "note"))
        known = {x["id"] for x in self._read("ideas/ideas.json", []) + self._read("looks/looks.json", [])}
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

    def routes(self) -> dict:
        return {"/api/dev/run": lambda q: (200, self.run()), "/api/dev/log": lambda q: (200, self.logged(q)),
                "/api/dev/files": lambda q: (200, self.counts()), "/api/dev/notes": lambda q: (200, self.notes_answer())}

    def actions(self) -> dict:
        return {"/api/dev/mark": self.mark}

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def build_static(self, data: Path, state: Path) -> dict:
        return {}

    def sources(self) -> list:
        return []
