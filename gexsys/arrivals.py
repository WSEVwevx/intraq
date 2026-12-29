"""When the open interest of a contract came: the public open-interest files (OCC) that are saved here every evening, one session against
the one before. "Open interest rose by 5,117 on Fri 18 Dec, and 5,196 are open now" is a fact of those files; whose they are is not in them,
nor whether they are one trade: a rise is what was opened that day less what was closed.

A file does not say which session it is for, and one fetched before about 9:30 PM ET still holds the session before. But it lists the
options that expired in its session and none older, and the four symbols have an expiration every trading day: its earliest expiration
is its session (as in gexsys/bands.py; true of all 126 files saved from 1 to 28 Dec 2026, whenever they were fetched).
"""
from __future__ import annotations

import gzip
import json
import logging
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, Iterator, Optional

from . import atomic, marketcal
from .helper import once
from .providers.occ import STANDARD_ROOTS, parse_series

log = logging.getLogger(__name__)
SYMBOLS = ("NDX", "SPX", "QQQ", "SPY")
SESSIONS = 45                     # how far back a block is looked for: the levels hold expirations up to 45 days away
LEAST, PART = 100, 0.6            # a block: so many contracts at least, and so much of what is open now, in one session
AHEAD = timedelta(days=46)        # only expirations the levels can hold
LIKE, LEGS = 0.01, 3              # rises of one session this near each other are probably one spread; more than so many others are chance


def name(root: str, expiration: str, right: str, strike: float) -> str:
    """One contract: "NDX 2027-01-15 C 21000"."""
    return f"{root} {expiration} {right} {strike:g}"


def read(text: str, sym: str) -> tuple[Optional[date], dict]:
    """(the session the file is for, {contract: open interest}), the listed series only (no FLEX)."""
    roots = STANDARD_ROOTS[sym]
    rows = [r for r in parse_series(text) if r[0] in roots]
    day = min((r[1] for r in rows), default=None)
    if day is None or not marketcal.is_trading_day(day):
        return None, {}
    return day, {sys.intern(name(root, e.isoformat(), right, k)): int(n) for root, e, k, c, p in rows for right, n in (("C", c), ("P", p)) if n > 0}


def sessions(raw: Path, sym: str, most: int = SESSIONS, until: Optional[datetime] = None) -> Iterator[tuple[date, dict]]:
    """Each session's open interest once, oldest first, from the files under raw/<UTC day>/ (one that cannot be read is left out), of
    those saved by `until`."""
    seen, found = set(), {}
    for f in sorted(raw.glob(f"*/occ_{sym}-*.txt.gz"), key=lambda f: f.parent.name, reverse=True):
        if f.name in seen or until and f.stat().st_mtime > until.timestamp():      # the name holds the content's hash: the same file, fetched again
            continue
        if not f.name.endswith("-raw.txt.gz"):                # the four sessions copied from the archive (tools/import_occ_raw.py) have none
            seen.add(f.name)
        try:
            day, oi = read(gzip.decompress(f.read_bytes()).decode("utf-8", "replace"), sym)
        except (OSError, EOFError, ValueError) as e:
            log.info("%s cannot be read, left out: %s", f.name, e)
            continue
        if day and day <= marketcal.last_close(datetime.fromtimestamp(f.stat().st_mtime, timezone.utc)).astimezone(marketcal.NY).date():
            found.setdefault(day, oi)
            if len(found) == most:
                break
    yield from sorted(found.items(), key=lambda x: x[0])


def came(days: Iterable[tuple[date, dict]]) -> dict:
    """{contract: how what is open now came}, for contracts with LEAST open now and an expiration AHEAD at most:

      [open now, still open of it, the session before, the session it came in, [[right, strike]], how much it rose that session]
                                      a block: most of what is open now came in one session and has not been closed since; with it the other
                                      strikes of the same expiration that rose by the same number that session
      [open now, still open of it]    most of it was open before the record began
      [open now]                      it came over several sessions

    What is not in the table is not known."""
    had, best, prev, now, old, rose = {}, {}, None, {}, {}, {}
    for day, now in days:
        old = {k: min(n, now[k]) for k, n in (now if prev is None else old).items() if k in now}
        best = {k: (min(x[0], now[k]), *x[1:]) for k, x in best.items() if k in now}
        for k, n in now.items() if prev is not None else ():
            up = n - had.get(k, 0)
            if up >= LEAST:
                rose[k, day] = up
                if up > best.get(k, (0,))[0]:
                    best[k] = (up, prev, day)
        had, prev = now, day
    out, last, legs = {}, prev and (prev + AHEAD).isoformat(), {}
    for (k, day), up in rose.items():
        root, e, right, strike = k.split()
        legs.setdefault((root, e, day), []).append((up, right, float(strike)))
    for k, n in now.items():
        root, e, right, strike = k.split()
        x, before = best.get(k), old.get(k, 0)
        if n < LEAST or e > last:
            continue
        if x and x[0] >= PART * n:
            up = rose[k, x[2]]
            like = [[r, s] for u, r, s in legs[root, e, x[2]] if (r, s) != (right, float(strike)) and abs(u - up) <= LIKE * up]
            out[k] = [n, x[0], x[1].isoformat(), x[2].isoformat(), sorted(like, key=lambda y: abs(y[1] - float(strike))) if len(like) <= LEGS else [], up]
        else:
            out[k] = [n, before] if before >= PART * n else [n]
    return out


def table(raw: Path, symbols: Iterable[str] = SYMBOLS, until: Optional[datetime] = None) -> dict:
    """{symbol: {"from", "to", "sessions", "came"}}: 45 sessions of the four symbols take some 7 s and 200 MB, so not in the app's process."""
    out = {}
    for sym in symbols:
        days = list(sessions(raw, sym, until=until))
        if days:
            out[sym] = {"from": days[0][0].isoformat(), "to": days[-1][0].isoformat(), "sessions": len(days), "came": came(days)}
    return out


def kept(raw: Path, keep: Path, call: Callable = once) -> dict:
    """The table in the file `keep`, made again when another open-interest file is there than when it was made."""
    files = sorted(f"{f.parent.name}/{f.name}" for d in sorted(raw.glob("*"))[-3:] for f in d.glob("occ_*.txt.gz"))
    try:
        had = json.loads(keep.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        had = {}
    if had.get("files") != files:
        had = {"files": files, "table": call("gexsys.arrivals:table", raw) if files else {}}
        keep.parent.mkdir(parents=True, exist_ok=True)
        atomic.write_text(keep, json.dumps(had, separators=(",", ":")))
    return had["table"]
