"""What every tests/test_browser_*.py starts with (the owner's plan of 22 Dec 2026, "a site that can't break quietly"): the app's own
server, engine and page play a made-up day (gexpro/day_replay.py, tests/replay_fixture.py) and Chrome or Edge looks at the result.

The other page tests read the page's code as text, so a card could stay blank with every one of them green. In these a card that stops
drawing fails the run, and tests/test_browser_broken.py breaks cards to prove that they would notice. They are several files so that the
suite can run them side by side: each has its own copy of the day, its own server and its own browser."""
import os
import re
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from tests import replay_fixture
from tests.browser import Browser, find
from tests.page_look import look

ROOT = Path(__file__).resolve().parents[1]
STARTED = "typeof data !== 'undefined' && !!data && !document.documentElement.classList.contains('booting')"
EXE = find()
DAY = BROWSER = LATE = None


def start(names: dict) -> None:
    """A test file's setUpModule: its MAIN (the server at the first calculation), BROWSER and DAY (the folder of the made-up day)."""
    global DAY, BROWSER, LATE
    if EXE is None:
        if os.environ.get("GITHUB_ACTIONS"):
            raise RuntimeError("no browser on GitHub's runner: the page would go out untested")
        raise unittest.SkipTest("no Chrome or Edge on this computer")
    tmp = tempfile.TemporaryDirectory(prefix="intraq-browser-tests-", ignore_cleanup_errors=True)
    unittest.addModuleCleanup(tmp.cleanup)
    DAY, LATE = Path(tmp.name), None
    replay_fixture.write_day(DAY)
    main = replay_fixture.Server(DAY)
    unittest.addModuleCleanup(main.close)
    main.next(replay_fixture.READY)
    BROWSER = Browser(EXE)
    unittest.addModuleCleanup(BROWSER.close)
    for page in ("cockpit", "health"):                      # the first answers of a new server and the heights of the cards, which the page keeps
        look(open_page(main), page, 30)
    names.update(MAIN=main, BROWSER=BROWSER, DAY=DAY)


def at_11():
    """The made-up day played to 11:01 AM, one for every class that needs its morning."""
    global LATE
    if LATE is None:
        LATE = replay_fixture.Server(DAY)
        unittest.addModuleCleanup(LATE.close)
        LATE.next(2 * len(replay_fixture.TIMES))
    return LATE


def open_page(server, b=None):
    b = b or BROWSER
    b.size(1366)
    b.open(server.url)
    b.wait(STARTED, what="the first numbers")
    b.wait("news", 30, "the first calendar")                # its answer may come late, over whatever a test has put in its place
    b.js("setMarket('NQ'), true")
    return b


def utc(text: str) -> float:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def number(text: str) -> float:
    m = re.search(r"-?[\d,]+(?:\.\d+)?", text or "")
    if not m:
        raise AssertionError(f"no number in {text!r}")
    return float(m.group(0).replace(",", ""))


def worker(server, market: str) -> dict:
    return next(w for w in server.get("/api/all")["workers"] if w["market"] == market)
