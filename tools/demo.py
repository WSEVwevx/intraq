"""The app on a made-up trading day, to look around: no key, no account, no request to anyone.

  python tools/demo.py              the first hour and a half of a session in about three minutes, http://127.0.0.1:8770

Prices and option chains are invented (tests/replay_fixture.py, the day the browser tests play), so no number means
anything. They go through the real engine and the real page: gexpro/day_replay.py plays them and marks every page. The orders
waiting (level 2) and the level bubbles are made up whole, answers and all, so they show without a login. Ctrl+C ends it, and
nothing of it is kept. Its options work here too: --speed 60, --port 8790."""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# written by another process: the replay must set its clock before anything of the app is loaded here
WRITE = "import sys; from pathlib import Path; from tests import replay_fixture as F; F.write_day(Path(sys.argv[1])); print(F.DAY)"


def main(argv=None) -> int:
    with tempfile.TemporaryDirectory(prefix="intraq-demo-", ignore_cleanup_errors=True) as tmp:
        day = subprocess.run([sys.executable, "-c", WRITE, tmp], cwd=ROOT, check=True, stdout=subprocess.PIPE, text=True).stdout.strip()
        from gexpro import day_replay
        return day_replay.main(["--day", day, "--made-up", "--start", "09:25", "--speed", "30", "--raw", f"{tmp}/raw", "--bars", f"{tmp}/bars", "--snapshots",
                                f"{tmp}/snapshots", "--pages", f"{tmp}/pages.json", "--notes", f"{tmp}/notes", *(sys.argv[1:] if argv is None else argv)])


if __name__ == "__main__":
    sys.exit(main())
