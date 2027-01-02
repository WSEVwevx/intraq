"""Long calculations in a Python process of their own, so they never hold up a page or a levels pass.

Python runs one thread at a time: a long calculation in a background thread takes turns with everything else the app does. On
23 Dec 2026 the level bands were being computed for 5.1 hours of the day, and an answer given meanwhile took 3 to 10 times as
long. The same function in a second process of low priority gives the same numbers and leaves the app alone.

    helper = Helper()
    helper.call("gexsys.bands:one_pass", ...)         # waits for the answer; the app's other threads run on
    once("gexpro.studies:current", ...)               # the same, for what runs a few times a day: its process ends with the answer

A helper does one thing at a time, in the order asked, and keeps its process between calls (what the function's module keeps in
memory stays there). The process ends by itself when the app does: its input closes. When it cannot be started or dies, the
work is done here instead: slower, never missing. One that gives no answer within LIMIT_S is ended and the caller gets a
TimeoutError, as any error of the function itself: done here, the same work could hang the app's own thread too."""
from __future__ import annotations

import importlib
import logging
import os
import pickle
import subprocess
import sys
import threading
import traceback
from pathlib import Path

from .providers.base import guard_redirects

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent.parent
LIMIT_S = 1800                   # every calculation given to a helper takes seconds to a few minutes, on a busy PC some more


def here(name: str, *args):
    """The answer of "module:function" with these arguments, worked out in this process."""
    module, fn = name.split(":")
    return getattr(importlib.import_module(module), fn)(*args)


class Helper:
    def __init__(self):
        self._p: subprocess.Popen | None = None
        self._lock = threading.Lock()

    def _start(self) -> subprocess.Popen:
        quiet = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
        return subprocess.Popen([sys.executable, "-m", "gexsys.helper"], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                creationflags=quiet)

    def call(self, name: str, *args):
        """As `here`, but worked out in the other process. The function's own error is raised here, with its text; TimeoutError when
        no answer came within LIMIT_S."""
        with self._lock:
            late, limit = threading.Event(), None
            try:
                if self._p is None or self._p.poll() is not None:
                    self._end()
                    self._p = self._start()
                limit = threading.Timer(LIMIT_S, lambda p: (late.set(), p.kill()), (self._p,))     # its end ends the wait below
                limit.daemon = True
                limit.start()
                pickle.dump((name, args), self._p.stdin, protocol=5)
                self._p.stdin.flush()
                done, got = pickle.load(self._p.stdout)
            except (OSError, EOFError, pickle.PickleError, TypeError, AttributeError) as e:
                if late.is_set():
                    self._end()
                    raise TimeoutError(f"{name}: no answer within {LIMIT_S / 60:g} minutes, its process was ended") from None
                log.warning("%s: no answer from its own process (%s: %s); done in the app's", name, type(e).__name__, e)
                self._end()
                done = None
            finally:
                if limit:
                    limit.cancel()
        if done is None:
            return here(name, *args)
        if not done:
            raise RuntimeError(f"{name}: {got}")
        return got

    def _end(self) -> None:
        p, self._p = self._p, None
        if p is not None:
            p.kill()
            for pipe in (p.stdin, p.stdout):
                try:
                    pipe.close()
                except OSError:                       # what was left in it had nowhere to go
                    pass
            p.wait()

    def close(self) -> None:
        with self._lock:
            self._end()


def once(name: str, *args):
    """As `here`, but worked out in a process that ends with the answer."""
    helper = Helper()
    try:
        return helper.call(name, *args)
    finally:
        helper.close()


def main() -> None:
    """The other side: one question after the other from stdin, until the app closes it."""
    answers = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno() if sys.stderr else os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())   # a stray print goes to the log
    guard_redirects()
    while True:
        try:
            name, args = pickle.load(sys.stdin.buffer)
        except EOFError:
            return
        try:
            got = True, here(name, *args)
        except Exception:                             # noqa: BLE001 - its text goes back to the app
            got = False, traceback.format_exc()
        pickle.dump(got, answers, protocol=5)
        answers.flush()


if __name__ == "__main__":
    main()
