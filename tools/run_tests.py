"""The test suite with its files side by side: the same tests as `python -m unittest discover -s tests`, one process per
file, as many at once as the machine has cores. GitHub's `tests` check runs this on every PR and on main.

    python tools/run_tests.py                       every file
    python tools/run_tests.py cockpit level_map     only tests/test_cockpit.py and tests/test_level_map.py

Exits 1 when a test fails, a file cannot be loaded or runs no test, or a named file does not exist. On this PC it runs at
idle priority, so the live app comes first."""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIRST = ("test_browser", "test_hard_days", "test_verify_smile", "test_verify_bands", "test_gex_invariants", "test_catchup",
         "test_cloud_workflow")                  # the longest, so none is left running alone at the end
ALONE = ("test_performance",)            # it times the engine: anything beside it would make the engine look slow
LIMIT_S = 300                            # a file still running after this hangs (the slowest takes about a minute here): stopped and named
RAN = re.compile(r"^Ran (\d+) tests? in", re.M)


def files(names: list[str], tests: Path) -> tuple[list[str], list[str]]:
    """(the test modules to run, the slowest first; the names that match no file)."""
    have = sorted(p.stem for p in tests.glob("test_*.py"))
    want = [n if n.startswith("test_") else "test_" + n for n in (Path(x).stem for x in names)]
    run = [m for m in have if not want or m in want]
    return sorted(run, key=lambda m: FIRST.index(m) if m in FIRST else len(FIRST)), [w for w in want if w not in have]


def run_file(module: str, tests: Path) -> tuple[str, int, bool, str, float]:
    """(module, tests run, passed, its output, seconds). A file that runs no test has not passed."""
    t0 = time.time()
    try:
        r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", str(tests), "-p", module + ".py"],
                           cwd=tests.parent, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=LIMIT_S)
    except subprocess.TimeoutExpired as e:             # what it had said comes as bytes on Linux
        said = "".join(x.decode("utf-8", "replace") if isinstance(x, bytes) else x or "" for x in (e.stdout, e.stderr))
        return module, 0, False, f"{said}\nstill running after {LIMIT_S} s: stopped", time.time() - t0
    m = RAN.search(r.stderr)
    n = int(m.group(1)) if m else 0
    return module, n, r.returncode == 0 and n > 0, r.stdout + r.stderr, time.time() - t0


def main(argv: list[str] | None = None, tests: Path = ROOT / "tests") -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("names", nargs="*", help="test files to run, with or without test_ and .py; none = all")
    ap.add_argument("-j", type=int, default=os.cpu_count() or 4, help="files at once")
    a = ap.parse_args(argv)
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x40)     # idle, and the test processes inherit it
    mods, unknown = files(a.names, tests)
    if unknown or not mods:
        print("no such test file: " + ", ".join(unknown) if unknown else f"no test files in {tests}")
        return 1
    t0 = time.time()
    done = [run_file(m, tests) for m in mods if m in ALONE]
    with ThreadPoolExecutor(max(1, a.j)) as ex:
        done += ex.map(lambda m: run_file(m, tests), [m for m in mods if m not in ALONE])
    bad = [d for d in done if not d[2]]
    if hasattr(sys.stdout, "reconfigure"):          # a Windows console cannot print every character a failure can hold
        sys.stdout.reconfigure(errors="replace")
    for module, _, _, out, _ in bad:
        print(f"{'=' * 30} {module}\n{out[-6000:]}")
    slow = ", ".join(f"{d[0]} {d[4]:.0f}s" for d in sorted(done, key=lambda d: -d[4])[:5])
    print(f"{sum(d[1] for d in done)} tests in {len(done)} files, {time.time() - t0:.0f} s, {a.j} at once. Slowest: {slow}")
    print("FAILED: " + ", ".join(d[0] for d in bad) if bad else "OK")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
