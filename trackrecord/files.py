"""A record's folders of small files, each file read once per version.

Opening a file takes about a quarter of a millisecond on Windows, reading its JSON a tenth of that. One Alpha Ledger answer
opened 433 files, mostly the same ones again and again, and took 0.2 s every time. A folder listing gives the time and size
of every file without opening any, so a file is opened again only when it changed. What is kept is the text: every caller
parses its own copy, so none can change what the next one gets."""
from __future__ import annotations

import os
from pathlib import Path

_KEPT: dict[str, tuple] = {}                       # full path -> (modified, size, text)


def listing(folder: Path, ending: str) -> tuple:
    """(name, modified in ns, size) of each file whose name ends so, by name; empty for a folder that is not there."""
    try:
        with os.scandir(folder) as it:
            return tuple(sorted((e.name, st.st_mtime_ns, st.st_size) for e in it if e.name.endswith(ending) for st in (e.stat(),)))
    except OSError:
        return ()


def texts(folder: Path, ending: str) -> list[tuple[str, str]]:
    """(name, text) of each file, by name. One that goes away or cannot be read meanwhile is left out."""
    out = []
    for name, at, size in listing(folder, ending):
        path = os.path.join(folder, name)
        hit = _KEPT.get(path)
        if hit is None or hit[:2] != (at, size):
            try:
                hit = _KEPT[path] = (at, size, Path(path).read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                continue
        out.append((name, hit[2]))
    return out
