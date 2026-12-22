"""One outside source and its last good copy: what every part of feeds/macro.py is made of.

A Kept holds the parsed data, when it was read and why the last try failed. A failed read never replaces a good copy and
never moves its time, so a page can always say how old a number is. The copy is saved to disk, so the hosted build (a new
process every few minutes) asks a source only when its copy is due.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from . import hostswitch

log = logging.getLogger("feeds.kept")
UA = {"User-Agent": "Mozilla/5.0 (INTRAQ market dashboard)", "Accept": "*/*"}
RETRY_S = 300                        # after a failure: the next try


def read(url: str, headers: dict = UA, timeout: float = 15, opener: Callable = urllib.request.urlopen) -> bytes:
    hostswitch.check(url)
    with opener(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
        return r.read()


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


class Kept:
    """fetch(previous data or None) -> new data (JSON-able); it raises when the source did not answer usefully.
    due(data, age in seconds) -> whether a good copy of that age should be read again."""

    def __init__(self, name: str, fetch: Callable[[Optional[dict]], object], due: Callable[[object, float], bool],
                 cache_path: Optional[Path] = None, clock: Callable[[], float] = time.time):
        self.name, self.fetch, self._due, self.cache_path, self.clock = name, fetch, due, cache_path, clock
        self._lock = threading.Lock()
        self.data, self.at, self.error, self._tried = None, None, None, None
        try:
            got = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path else None
            if got:
                self.data, self.at = got["data"], float(got["at"])
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def due(self) -> bool:
        now = self.clock()
        if (self.data is None or self.error) and self._tried is not None:
            return now - self._tried >= RETRY_S
        return self.data is None or now < self.at or self._due(self.data, now - self.at)

    def refresh(self) -> None:
        """Read the source if its copy is due; one reader at a time."""
        with self._lock:
            if not self.due():
                return
            self._tried = self.clock()
            try:
                data = self.fetch(self.data)
            except Exception as e:                      # noqa: BLE001 - any failure: the last good copy and its time stay
                log.info("%s failed: %s", self.name, e)
                self.error = f"{type(e).__name__}: {e}"[:200]
                return
            self.data, self.at, self.error = data, self._tried, None
            if self.cache_path:
                try:
                    self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                    self.cache_path.write_text(json.dumps({"data": data, "at": self.at}), encoding="utf-8")
                except OSError:
                    pass

    @property
    def fetched_at(self) -> Optional[str]:
        return iso(self.at) if self.at is not None else None
