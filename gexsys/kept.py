"""What the readers take from the saved snapshots, kept from one start of the app to the next.

A saved snapshot never changes, so what a reader takes from it is worked out once: it stays in memory while the app runs, and
one file per day folder and reader holds it for the next start. Until 26 Dec 2026 every start read some 3,000 snapshots again,
6 s in which the Cockpit's chart stayed empty. Each entry carries the time and size of the snapshot it came from, and each file
the version of the code that read it; where one differs, the snapshot itself is read again. So a lost, damaged or old file
costs a second and can never show a number that its snapshot does not hold."""
from __future__ import annotations

import hashlib
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import CodeType, FunctionType
from typing import Callable, Optional

from . import atomic

log = logging.getLogger(__name__)
FOLDER: Optional[Path] = None           # where the files are, set by the local app's start (keep_in). None: in memory only
DAYS = 16                               # an older day is read too seldom to be kept on disk
GROWN = 25                              # today's file is written again after this many new snapshots


def _day(back: int = 0) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=back)).strftime("%Y%m%d")


def keep_in(folder: Path) -> None:
    """From now on on disk too, in this folder. The files of days that are too old go."""
    global FOLDER
    FOLDER = Path(folder)
    for f in FOLDER.glob("*-????????.json"):
        if f.stem[-8:] < _day(DAYS):
            f.unlink(missing_ok=True)


def version(fn: FunctionType) -> str:
    """Of a function as it runs, with its own module's functions and plain values that it uses: a change in any gives another."""
    inner = lambda code: [c for c in code.co_consts if isinstance(c, CodeType)]
    plain = lambda v: repr(sorted(v, key=repr) if isinstance(v, frozenset) else v)       # a set's own order differs from start to start
    names = lambda code: set(code.co_names).union(*map(names, inner(code)))
    marks = lambda code: [code.co_code.hex(), code.co_names, [marks(c) if isinstance(c, CodeType) else plain(c) for c in code.co_consts]]
    todo, seen = [fn], {}
    while todo:
        f = todo.pop()
        seen[f.__qualname__] = marks(f.__code__)
        for n in names(f.__code__):
            v = f.__globals__.get(n)
            if isinstance(v, FunctionType) and v.__module__ == fn.__module__ and v.__qualname__ not in seen:
                todo.append(v)
            elif isinstance(v, (str, int, float, tuple, frozenset)):
                seen[n] = plain(v)
    return hashlib.sha1(json.dumps(seen, sort_keys=True).encode()).hexdigest()[:12]


class Reader:
    """`read(path)` of a saved snapshot, once. `name` names its files; what it returns has to be plain JSON (lists, no tuples).
    Over `most` snapshots in memory it starts over."""

    def __init__(self, name: str, read: Callable[[Path], object], most: int):
        self.name, self.read, self.most, self.version = name, read, most, version(read)
        self._days: dict = {}                    # day folder -> {snapshot: [its time, its size, what was read]}
        self._new: dict = {}                     # day folder -> how many of them the disk does not have

    def forget(self) -> None:
        self._days.clear()
        self._new.clear()

    def _file(self, day: str) -> Optional[Path]:
        d = Path(day)
        return FOLDER / f"{self.name}-{d.parent.name}-{d.name}.json" if FOLDER and d.name >= _day(DAYS) else None

    def _of(self, day: str) -> dict:
        got = self._days.get(day)
        if got is None:
            if sum(map(len, list(self._days.values()))) > self.most:
                self.forget()
            f, got = self._file(day), {}
            if f is not None:
                try:
                    d = json.loads(f.read_bytes())
                    got = d["read"] if d["version"] == self.version else {}
                except FileNotFoundError:
                    pass
                except (OSError, ValueError, KeyError, TypeError) as e:
                    log.info("%s cannot be used, its snapshots are read again: %s", f.name, e)
            got = self._days.setdefault(day, got)
        return got

    def get(self, e: os.DirEntry):
        """What `read` takes from this snapshot; raises what `read` raises."""
        day, st = os.path.dirname(e.path), e.stat()      # it comes with the folder's listing: asking for each file took 0.2 s a look
        seen = self._of(day)
        had = seen.get(e.name)
        if had is None or had[0] != st.st_mtime_ns or had[1] != st.st_size:
            had = seen[e.name] = [st.st_mtime_ns, st.st_size, self.read(Path(e.path))]
            self._new[day] = self._new.get(day, 0) + 1
        return had[2]

    def keep(self, day: str) -> None:
        """After a look at a day folder: what is new goes to disk, of a day that still grows every GROWN snapshots."""
        f, new = self._file(day), self._new.get(day, 0)
        if f is None or not new or (new < GROWN and Path(day).name >= _day()):
            return
        self._new[day] = 0
        try:
            atomic.write_text(f, json.dumps({"version": self.version, "read": dict(self._days.get(day) or {})}, separators=(",", ":")))
        except OSError as e:
            log.info("%s could not be written: %s", f.name, e)
