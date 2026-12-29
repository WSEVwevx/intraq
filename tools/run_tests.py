"""The test suite with its files side by side: the same tests as `python -m unittest discover -s tests`, one process per
file, as many at once as the machine has cores. GitHub's `tests` check runs this on every PR and on main.

    python tools/run_tests.py                       every file
    python tools/run_tests.py cockpit level_map     only tests/test_cockpit.py and tests/test_level_map.py
    python tools/run_tests.py --for gexsys/why.py   only the tests that cover this file (gexpro/covers.py)
    python tools/run_tests.py --for                 only those that cover what differs from origin/main; with --list it says which and runs none
    python tools/run_tests.py --for x.py --near     of those only the nearest, for a first look: the rest still has to run before a merge

Exits 1 when a test fails, a file cannot be loaded or runs no test, or a named file does not exist. On this PC it runs at
idle priority, so the live app comes first; the files with a browser one step above it, still below the app: a starved page looks broken."""
from __future__ import annotations

import argparse
import contextlib
import functools
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIRST = ("test_still_pages", "test_verify_bands", "test_hard_days", "test_verify_smile", "test_browser_cards", "test_browser_pages", "test_browser_failures",
         "test_browser_dev_looks", "test_browser_day", "test_browser_broken", "test_browser_dev", "test_verify_edge", "test_where", "test_covers", "test_cloud_workflow", "test_gex_invariants", "test_catchup", "test_cockpit", "test_page_requests", "test_flow", "test_dev")      # the longest, so none is left running alone at the end
BROWSERS = 3                             # tests with a browser at once, at most (and a quarter of the places): each is a server and a browser of its own, and a starved page looks broken
BELOW = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
ALONE = ("test_performance",)            # it times the engine: anything beside it would make the engine look slow
LIMIT_S = 300                            # a file still running after this hangs (the slowest takes about a minute here): stopped and named
RAN = re.compile(r"^Ran (\d+) tests? in", re.M)
SKIPPED = re.compile(r"^OK \(skipped=", re.M)


def files(names: list[str], tests: Path) -> tuple[list[str], list[str]]:
    """(the test modules to run, the slowest first; the names that match no file)."""
    have = sorted(p.stem for p in tests.glob("test_*.py"))
    want = [n if n.startswith("test_") else "test_" + n for n in (Path(x).stem for x in names)]
    run = [m for m in have if not want or m in want]
    return sorted(run, key=lambda m: FIRST.index(m) if m in FIRST else len(FIRST)), [w for w in want if w not in have]


def covering(asked: list[str], root: Path = ROOT, near: bool = False) -> tuple[list[str], list[str]]:
    """(the test files that cover the asked files, or else all that differ from origin/main, the nearest first; what to say about it)."""
    sys.path.insert(0, str(ROOT))
    from gexpro import covers
    start, differ = covers.changed(root)
    paths = [Path(os.path.abspath(x)) for x in asked]
    names = [p.relative_to(root).as_posix() if p.is_relative_to(root) else p.as_posix() for p in paths] if asked else differ
    gone = [n for n in names if n not in differ and not (root / n).is_file()]
    if gone or not names:
        return [], ["no such file: " + ", ".join(gone) if gone else "nothing differs from origin/main" if start else "origin/main is not known here: name the files"]
    got, said = covers.pick(names, root, start), []
    for name, why in got.items():
        by: dict[str, list[str]] = {}
        for t, w in why.items():
            by.setdefault(w.split(" ")[0] + ("" if covers.steps(w) <= covers.NEAR else " from afar") if w.startswith(("says ", "seeks ", "uses ")) else w, []).append(t)
        parts = [f"{len(ts)} {w}: {', '.join(ts[:5])}{' ...' if len(ts) > 5 else ''}" for w, ts in by.items()]
        said.append(f"  {name}: {'; '.join(parts) or 'no test covers it'}"[:300])
    far: dict[str, int] = {}
    for t, w in (x for why in got.values() for x in why.items()):
        far[t] = min(far.get(t, 99), covers.steps(w))
    tests = sorted(far, key=lambda t: (far[t], t))
    left = [t for t in tests if near and far[t] > covers.NEAR]
    more = [f"  ... and {len(said) - 12} more files"] if len(said) > 12 else []
    if left:
        more.append(f"  --near leaves out {len(left)} of them, more than {covers.NEAR} steps away: a break can show there only, so run them all before a merge")
    return [t for t in tests if t not in left], [f"{len(tests)} test files cover {len(names)} file{'s' if len(names) > 1 else ''}:", *said[:12], *more]


RUNNING: set[subprocess.Popen] = set()


def end(p: subprocess.Popen) -> None:
    """The process and all it started: the server and the browser of a page test would run on, half a GB each (29 Dec 2026: seven were left)."""
    with contextlib.suppress(OSError):
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        else:
            os.killpg(p.pid, signal.SIGKILL)
    p.kill()


@functools.lru_cache(maxsize=None)
def shows(module: str, tests: Path) -> bool:
    """Whether the file starts a browser: test_browser_* (through tests/browser_day.py), and any other that makes one itself."""
    with contextlib.suppress(OSError):
        return module.startswith("test_browser_") or "= Browser(" in (tests / f"{module}.py").read_text(encoding="utf-8")
    return False


def run_file(module: str, tests: Path) -> tuple[str, int, bool, str, float]:
    """(module, tests run, passed, its output, seconds). A file that runs no test has not passed, unless it says that this PC cannot run it
    (no browser, no numpy); on GitHub nothing may be left out like that."""
    t0, late = time.time(), False
    with tempfile.TemporaryFile() as fo, tempfile.TemporaryFile() as fe:       # files, not pipes: a program it left running holds a pipe open, and that wait has no end
        p = subprocess.Popen([sys.executable, "-m", "unittest", "discover", "-s", str(tests), "-p", module + ".py"], creationflags=BELOW if shows(module, tests) else 0,
                             cwd=tests.parent, stdout=fo, stderr=fe, start_new_session=os.name != "nt")
        RUNNING.add(p)
        try:
            p.wait(LIMIT_S)
        except subprocess.TimeoutExpired:
            late = True
            end(p)
            with contextlib.suppress(subprocess.TimeoutExpired):
                p.wait(30)                                   # Windows lets go of its folder a moment later
        except BaseException:                                # the runner itself is ended: nothing of it stays behind
            end(p)
            raise
        finally:
            RUNNING.discard(p)
        out, err = (f.seek(0) or f.read().decode("utf-8", "replace").replace("\r\n", "\n") for f in (fo, fe))
    if late:
        return module, 0, False, f"{out}{err}\nstill running after {LIMIT_S} s: stopped", time.time() - t0
    m = RAN.search(err)
    n = int(m.group(1)) if m else 0
    whole = SKIPPED.search(err) and not os.environ.get("GITHUB_ACTIONS")
    return module, n, p.returncode == 0 and (n > 0 or bool(whole)), out + err, time.time() - t0


def side_by_side(mods: list[str], tests: Path, j: int) -> list[tuple]:
    """Every file run, j at a time in this order, but only a few of them with a browser: the next other file goes first then."""
    todo, done, lock, browsers, most = list(mods), [], threading.Condition(), [0], min(BROWSERS, max(2, j // 4))

    def worker() -> None:
        while True:
            with lock:
                while todo and not (m := next((m for m in todo if not shows(m, tests) or browsers[0] < most), None)):
                    lock.wait()
                if not todo:
                    return
                todo.remove(m)
                browsers[0] += shows(m, tests)
            got = run_file(m, tests)
            with lock:
                done.append(got)
                browsers[0] -= shows(m, tests)
                lock.notify_all()
    with ThreadPoolExecutor(max(1, j)) as ex:
        runs = left = {ex.submit(worker) for _ in range(max(1, j))}
        try:
            while left:                                      # half a second at a time: Windows hears Ctrl+C between two waits only
                ready, left = wait(left, 0.5, FIRST_EXCEPTION)
                for w in ready:
                    w.result()                               # an error of the runner itself is not lost
        except BaseException:                                # no further file is begun, and those under way are ended
            with lock:
                todo.clear()
                lock.notify_all()
            while True:
                for p in list(RUNNING):
                    end(p)
                if not wait(runs, 0.5).not_done:
                    raise
    return done


def main(argv: list[str] | None = None, tests: Path = ROOT / "tests") -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("names", nargs="*", help="test files to run, with or without test_ and .py; none = all")
    ap.add_argument("-j", type=int, default=os.cpu_count() or 4, help="files at once")
    ap.add_argument("--for", dest="cover", nargs="*", metavar="FILE", help="only the tests that cover these files; no file: what differs from origin/main")
    ap.add_argument("--near", action="store_true", help="with --for: only the tests nearest to the change; it says how many it leaves out")
    ap.add_argument("--list", action="store_true", help="with --for: say which tests and why, run none")
    a = ap.parse_args(argv)
    if a.cover == [] and a.names and all(Path(x).is_file() for x in a.names):      # --list or --near stood between --for and the files
        a.cover, a.names = a.names, []
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)     # idle, and the test processes inherit it
    if a.cover is not None:
        got, said = covering(a.cover, tests.parent, a.near)
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(errors="replace")
        print("\n".join([*said, "  all: " + " ".join(got)] if a.list and got else said), flush=True)
        if a.list or not got:
            return 0 if got or said[0][:1].isdigit() or "nothing differs" in said[0] else 1
        a.names += got
    mods, unknown = files(a.names, tests)
    if unknown or not mods:
        print("no such test file: " + ", ".join(unknown) if unknown else f"no test files in {tests}")
        return 1
    if a.cover is not None:                                  # the nearest first: a break shows there soonest
        mods.sort(key=lambda m: a.names.index(m[5:]) if m[5:] in a.names else -1)
    t0 = time.time()
    done = [run_file(m, tests) for m in mods if m in ALONE]
    done += side_by_side([m for m in mods if m not in ALONE], tests, a.j)
    bad = [d for d in done if not d[2]]
    if hasattr(sys.stdout, "reconfigure"):          # a Windows console cannot print every character a failure can hold
        sys.stdout.reconfigure(errors="replace")
    for module, _, _, out, _ in bad:
        print(f"{'=' * 30} {module}\n{out[-6000:]}")
    slow = ", ".join(f"{d[0]} {d[4]:.0f}s" for d in sorted(done, key=lambda d: -d[4])[:5])
    print(f"{sum(d[1] for d in done)} tests in {len(done)} files, {time.time() - t0:.0f} s, {a.j} at once. Slowest: {slow}")
    if none := [d[0] for d in done if d[2] and not d[1]]:
        print("Not run here, they say why: " + ", ".join(none))
    print("FAILED: " + ", ".join(d[0] for d in bad) if bad else "OK")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
