"""Errors in the page itself, recorded on this PC (the owner's plan of 22 Dec 2026, "a site that can't break quietly").

A script error in the browser used to leave a blank or frozen card and no trace: the console closes with the window, and
a card's own catch says "can't reach the service" although the service answered. index.html now sends each one here.

  POST /api/page-error?m=<message>&at=<file:line:column>&page=<page>&n=<page load>.<nth of it>
                                      the page only (gexpro/server.py's action header)
  <data>/logs/page-errors.jsonl       one line the first time an error is seen in an ET day; repeats are only counted
Nothing leaves this PC; the hosted site does not send. The Data health row is red while the newest error is under
RED_FOR old, then a note for the rest of the day. A fault in one file makes the files that use it fail too, so of one
page load's errors that came TOGETHER the row names the first: the cause, not what followed from it.
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from gexsys import marketcal

log = logging.getLogger("gexpro.page_errors")

RED_FOR = timedelta(hours=1)
TOGETHER = timedelta(seconds=5)
MAX_A_DAY = 200                         # different errors; a page in a loop cannot fill the disk
LONG = {"m": 300, "at": 120, "page": 40}


def _nth(s: str) -> tuple[str, int]:
    """("which page load", nth error of it) from the page's "<load>.<n>"; ("", 0) when it did not say."""
    load, _, n = str(s).partition(".")
    return (load, int(n)) if n.isdigit() else ("", 0)


class PageErrors:
    name = "page_errors"

    def __init__(self, folder: Callable[[], Path], clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.folder, self.clock = folder, clock
        self.day: Optional[str] = None
        self.seen: dict = {}                # (message, place) -> [times, first, last, page, (page load, nth of it)], today
        self.failed: Optional[str] = None
        self._lock = threading.Lock()

    @property
    def path(self) -> Path:
        return self.folder() / "page-errors.jsonl"

    def _today(self, now: datetime) -> str:
        """The ET day; a new one starts empty, and after a restart today's lines are read back."""
        day = now.astimezone(marketcal.NY).date().isoformat()
        if day != self.day:
            self.day, self.seen = day, {}
            try:
                lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
            except FileNotFoundError:
                lines = []
            except OSError as e:
                lines = []
                log.warning("page errors: the file could not be read (%s)", e)
            for line in lines:
                try:
                    r = json.loads(line)
                    if r["day"] == day:
                        t = datetime.fromisoformat(r["at"])
                        self.seen[(r["message"], r["where"])] = [1, t, t, r["page"], _nth(r.get("n", ""))]
                except (ValueError, KeyError, TypeError):       # a line cut off by a power loss
                    continue
        return day

    def record(self, q: dict) -> tuple[int, dict]:
        m, at, page = (" ".join((q.get(k) or [""])[0].split())[:n] for k, n in LONG.items())
        if not m:
            return 400, {"error": "no message"}
        n = (q.get("n") or [""])[0][:30]
        with self._lock:
            now = self.clock()
            day = self._today(now)
            hit = self.seen.get((m, at))
            if hit:
                hit[0], hit[2], hit[4] = hit[0] + 1, now, _nth(n)
                return 200, {"seen": hit[0]}
            if len(self.seen) >= MAX_A_DAY:
                return 200, {"seen": 0}
            self.seen[(m, at)] = [1, now, now, page, _nth(n)]
            log.warning("page error on %s: %s (%s)", page or "?", m, at or "?")
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                cut = self.path.exists() and not self.path.read_bytes().endswith(b"\n")
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(("\n" if cut else "") + json.dumps({"day": day, "at": now.isoformat(), "page": page, "message": m, "where": at, "n": n}) + "\n")
                self.failed = None
            except OSError as e:
                self.failed = f"{type(e).__name__}: {e}"[:120]
            return 200, {"seen": 1}

    def routes(self) -> dict:
        return {}

    def actions(self) -> dict:
        return {"/api/page-error": self.record}

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def build_static(self, data, state) -> dict:
        return {}

    def sources(self) -> list:
        now = self.clock()
        with self._lock:
            self._today(now)
            rows = sorted(self.seen.items(), key=lambda kv: kv[1][2])
        text = error = None
        then = 0
        if rows:
            newest = rows[-1][1]
            together = [r for r in rows if r[1][4][0] == newest[4][0] != "" and newest[2] - r[1][2] <= TOGETHER] or rows[-1:]
            (m, at), (_, _, last, page, _) = min(together, key=lambda kv: kv[1][4][1])
            then = len(together) - 1
            text = f"{marketcal.clock(last)} ET on {page or 'the page'}: {m[:120]}" + (f" ({at})" if at else "")
            if now - last < RED_FOR:
                error = text
        n, total = len(rows), sum(v[0] for _, v in rows)
        detail = "no script error today" if not n else f"{n} different today, {total} in all; the newest: {text}" + (f", with {then} more in the same {TOGETHER.seconds} seconds" if then else "")
        if self.failed:
            detail += f"; not written to disk: {self.failed}"
        return [{"name": "Page errors (this PC)", "provider": "the INTRAQ page itself", "pages": [], "last_ok": now.isoformat(),
                 "error": error, "fresh_h": 24, "note": text if text and not error else None, "detail": detail}]
