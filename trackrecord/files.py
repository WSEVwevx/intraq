"""A record's folders of small files, each file read once per version.

Opening a file takes about a quarter of a millisecond on Windows, reading its JSON a tenth of that. One Alpha Ledger answer
opened 433 files, mostly the same ones again and again, and took 0.2 s every time. A folder listing gives the time and size
of every file without opening any, so a file is opened again only when it changed. What is kept is the text: every caller
parses its own copy, so none can change what the next one gets.

Right after a start of the app five answers read the same 168 session files, each for itself, and every file opened lets the threads
that calculate go first: Data health took 1.6 s, the Alpha Ledger 8 s (29 Dec 2026). So one reader at a time, and a folder's texts
wait in one file for the next start, each still with its own file's time and size: a file that changed since is read itself."""
from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path
from typing import Callable, Optional

_KEPT: dict[str, tuple] = {}                       # full path -> (modified, size, text)
_ONE = threading.RLock()
_ASKED: set = set()                                # the folders whose one file was looked for since this start
keep: Callable[[], Optional[Path]] = lambda: None  # where those files are: set by the local app (gexpro/components.py)
FEW = 10                                           # a folder with fewer files needs none
unread = 0                                         # files and folders that are there and could not be opened, since this start


def missed() -> None:
    """Counts one: held by another program for a moment, say. What was made meanwhile lacks it, so nobody keeps that for the next start."""
    global unread
    unread += 1


def listing(folder: Path, ending: str) -> tuple:
    """(name, modified in ns, size) of each file whose name ends so, by name; empty for a folder that is not there."""
    try:
        with os.scandir(folder) as it:
            return tuple(sorted((e.name, st.st_mtime_ns, st.st_size) for e in it if e.name.endswith(ending) for st in (e.stat(),)))
    except FileNotFoundError:
        return ()
    except OSError:
        missed()
        return ()


def _bundle(folder: Path, ending: str) -> Optional[Path]:
    to = keep()
    return to / f"texts-{hashlib.sha1(f'{folder}|{ending}'.encode()).hexdigest()[:12]}.json" if to else None


def _load(f: Path, folder: Path) -> None:
    """What the last run kept of this folder. A lost or damaged file costs the time to read the folder's own."""
    try:
        for name, (at, size, text) in json.loads(f.read_text(encoding="utf-8")).items():
            if isinstance(text, str):
                _KEPT.setdefault(os.path.join(folder, name), (at, size, text))
    except (OSError, ValueError, TypeError, AttributeError):
        pass


def _store(f: Path, have: dict) -> None:
    tmp = f.with_name(f"{f.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(have), encoding="utf-8")
        tmp.replace(f)
    except OSError:                                # read one by one again at the next start
        pass


def texts(folder: Path, ending: str) -> list[tuple[str, str]]:
    """(name, text) of each file, by name. One that goes away or cannot be read meanwhile is left out."""
    with _ONE:
        have, new, f = {}, 0, _bundle(folder, ending)
        if f and f not in _ASKED:
            _ASKED.add(f)
            _load(f, folder)
        for name, at, size in listing(folder, ending):
            path = os.path.join(folder, name)
            hit = _KEPT.get(path)
            if hit is None or hit[:2] != (at, size):
                try:
                    hit = _KEPT[path] = (at, size, Path(path).read_text(encoding="utf-8"))
                except (FileNotFoundError, UnicodeDecodeError):
                    continue
                except OSError:
                    missed()
                    continue
                new += 1
            have[name] = hit
        if f and new and len(have) >= FEW:
            _store(f, have)
        return [(name, hit[2]) for name, hit in have.items()]
