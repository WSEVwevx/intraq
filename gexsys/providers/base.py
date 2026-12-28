"""Provider interface plus shared HTTP plumbing: rate limiting, retries with
exponential backoff + jitter, Retry-After handling and error classification."""
from __future__ import annotations

import logging
import os
import threading
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable, Optional

from ..models import ChainSnapshot

log = logging.getLogger(__name__)


class ProviderError(Exception):
    pass


class AuthError(ProviderError):
    """Credentials missing/invalid or entitlement absent - never retried."""


class RateLimitError(ProviderError):
    def __init__(self, msg: str, retry_after: Optional[float] = None):
        super().__init__(msg)
        self.retry_after = retry_after


class ProviderUnavailable(ProviderError):
    """Network failure / 5xx after all retries."""


def clean_key(raw) -> Optional[str]:
    """The key in a key file or variable, or None when there is no usable one. Reads what Windows editors write (a BOM,
    PowerShell's UTF-16), takes the first line with text, and drops quotes or a pasted "Bearer ". Anything that is not
    one run of printable ASCII is refused here: urllib would quote it, key and all, in its error message."""
    if isinstance(raw, bytes):
        enc = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
        raw = raw.decode(enc, errors="replace")
    line = next((x.strip() for x in (raw or "").lstrip("\ufeff").splitlines() if x.strip()), "")
    k = line.strip("\"'").strip()
    if k[:7].lower() == "bearer ":
        k = k[7:].strip()
    return k if k and all("!" <= c <= "~" for c in k) else None


def stored_key(env: str, filename: str) -> Optional[str]:
    """$env, else the first line of %USERPROFILE%/filename, else None. Never logged."""
    k = clean_key(os.environ.get(env, ""))
    if k:
        return k
    try:
        return clean_key((Path.home() / filename).read_bytes())
    except OSError:
        return None


class RateLimiter:
    """Thread-safe limiter (requests per minute). `burst` requests may go back to back; the long-run rate never
    exceeds per_minute (a token bucket of size burst)."""

    def __init__(self, per_minute: float, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep, burst: int = 1):
        self.interval = 60.0 / per_minute if per_minute > 0 else 0.0
        self.burst = max(1, int(burst))
        self._next = 0.0
        self._lock = threading.Lock()
        self._clock, self._sleep = clock, sleep

    def wait(self) -> None:
        with self._lock:
            now = self._clock()
            self._next = max(now, self._next)
            delay = self._next - (self.burst - 1) * self.interval - now
            self._next += self.interval
        if delay > 0:
            self._sleep(delay)

    def free(self) -> float:
        """How many requests could go now without waiting: for one that may be left out when others need them."""
        with self._lock:
            return self.burst - max(0.0, self._next - self._clock()) / self.interval if self.interval else float("inf")


class Provider(ABC):
    name: str = "base"

    @abstractmethod
    def fetch_snapshot(self, source_key: str, max_dte: float, include_0dte: bool) -> ChainSnapshot:
        """Return a ChainSnapshot for the options source (e.g. 'SPX', 'NDX', 'QQQ')."""
