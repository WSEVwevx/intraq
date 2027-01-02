"""Provider interface plus shared HTTP plumbing: rate limiting, retries with
exponential backoff + jitter, Retry-After handling and error classification, the
logins, and where a redirect may lead."""
from __future__ import annotations

import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable, Optional

from ..models import ChainSnapshot

log = logging.getLogger(__name__)


_LOGINS: dict[str, tuple] = {}           # {what it is: the newest one this process signs in with, in every spelling}, for without_logins() alone


def remember_login(what: str, login: str) -> str:
    """The login as it came; without_logins() knows it from now on. Under 8 characters it is none of these services' and could stand in plain words."""
    if len(login) >= 8:
        at = urllib.parse.quote(login, safe="")      # as an address writes it, in capitals or not, and as JSON may
        _LOGINS[what] = login, at, re.sub("%..", lambda m: m[0].lower(), at), login.replace("/", "\\/")
    return login


def without_logins(text: str) -> str:
    """The text with [key] in the place of every login of this process, or of the first part of one where the text was cut off. A server may
    repeat a login when it refuses it, and a refusal is shown, logged and kept: it goes through here first."""
    known, out = [k for spellings in list(_LOGINS.values()) for k in spellings], ""
    while starts := [at for k in known if (at := text.find(k[:8])) >= 0]:      # the first one in the text, and as much of it as stands there
        at = min(starts)
        end = at + max(len(os.path.commonprefix([k, text[at:]])) for k in known)
        out, text = out + text[:at] + "[key]", text[end:]
    return out + text


class ProviderError(Exception):
    """What went wrong at a source, in words that may be the server's own: no login is in them."""

    def __init__(self, *said):
        super().__init__(*(without_logins(x) if isinstance(x, str) else x for x in said))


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
    if not k:
        try:
            k = clean_key((Path.home() / filename).read_bytes())
        except OSError:
            return None
    return k and remember_login(env, k)


class Redirects(urllib.request.HTTPRedirectHandler):
    """Where a redirect may lead: by https to a name on the internet. This PC and the devices of a private network go by a name without a dot,
    by one with an ending of their own, or by a number in any spelling: none of these is followed."""
    NAME = re.compile(r"(?:[\w-]+\.)+(?!(?:localhost|localdomain|local|internal|intranet|private|lan|home|corp|arpa)\b)[a-z][\w-]*\.?(?::\d+)?",
                      re.A | re.I)

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if not self.public(new):
            raise urllib.error.HTTPError(req.full_url, code, f"moved to {new.type}://{str(new.host)[:60]}, which is not followed", headers, fp)
        return new

    def public(self, new: urllib.request.Request) -> bool:
        return new.type == "https" and bool(self.NAME.fullmatch(new.host or ""))      # the host as it will be asked for, %31 already read as 1


def guard_redirects(rule: type = Redirects) -> None:
    """Once, at the start of a program: every urlopen() of it follows this rule from then on. urlopen stays the same function."""
    urllib.request.install_opener(urllib.request.build_opener(rule))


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
