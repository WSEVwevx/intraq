"""gexsys/kept.py: what the readers took from the saved snapshots, from one start to the next. A kept file may only ever save time."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from gexsys import heatmap, kept, session
from gexsys.storage import SnapshotStore
from tests import golden

ROOT = Path(__file__).resolve().parents[1]
UTC = timezone.utc
NOW = datetime.now(UTC).replace(microsecond=0)


def number(path: Path):
    """A small reader: the snapshot's own number, doubled."""
    return double(json.loads(path.read_text(encoding="utf-8"))["n"])


def double(n):
    return 2 * n


class Kept(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        kept.keep_in(self.root / "kept")
        self.addCleanup(setattr, kept, "FOLDER", None)

    def day(self, back: int, n: int) -> Path:
        d = self.root / "NQ-X" / (NOW - timedelta(days=back)).strftime("%Y%m%d")
        d.mkdir(parents=True, exist_ok=True)
        for i in range(n):
            (d / f"{i:06d}_000000.json").write_text(json.dumps({"n": i}), encoding="utf-8")
        return d

    def look(self, day: Path, fn=number):
        """A new start of the app: a new reader's look at the folder. (what it got, how many snapshots it opened)"""
        opened = []
        r = kept.Reader("x", fn, 1000)
        r.read = lambda p: opened.append(p.name) or fn(p)
        got = [r.get(e) for e in sorted(os.scandir(day), key=lambda e: e.name)]
        r.keep(str(day))
        return got, len(opened)

    def test_the_next_start_opens_none_of_them(self):
        d = self.day(1, 5)
        self.assertEqual(self.look(d), ([0, 2, 4, 6, 8], 5))
        self.assertEqual(self.look(d), ([0, 2, 4, 6, 8], 0))
        self.assertEqual([f.name for f in (self.root / "kept").iterdir()], [f"x-NQ-X-{d.name}.json"])

    def test_a_snapshot_that_changed_or_is_new_is_opened(self):
        d = self.day(1, 5)
        self.look(d)
        (d / "000002_000000.json").write_text('{"n": 1000}', encoding="utf-8")
        (d / "000009_000000.json").write_text('{"n": 9}', encoding="utf-8")
        self.assertEqual(self.look(d), ([0, 2, 2000, 6, 8, 18], 2))
        self.assertEqual(self.look(d)[1], 0)

    def test_other_code_or_a_damaged_file_reads_the_snapshots_again(self):
        d = self.day(1, 3)
        self.look(d)
        with mock.patch.dict(number.__globals__, {"double": lambda n: 3 * n}):          # a function it uses
            number.__globals__["double"].__module__ = number.__module__
            self.assertEqual(self.look(d), ([0, 3, 6], 3))
        self.assertEqual(self.look(d), ([0, 2, 4], 3))
        f = self.root / "kept" / f"x-NQ-X-{d.name}.json"
        for damage in (b"", b'{"version"', b"[]", b"\xff\xfe"):
            f.write_bytes(damage)
            self.assertEqual(self.look(d), ([0, 2, 4], 3), damage)

    def test_today_goes_to_disk_in_steps_and_old_days_never(self):
        d, old = self.day(0, 3), self.day(kept.DAYS + 1, 3)
        self.look(d), self.look(old)
        self.assertEqual(list((self.root / "kept").glob("*.json")), [])
        self.look(self.day(0, kept.GROWN))
        self.assertEqual(self.look(d)[1], 0)
        gone = self.root / "kept" / f"x-NQ-X-{old.name}.json"
        gone.write_text("{}", encoding="utf-8")
        kept.keep_in(self.root / "kept")
        self.assertEqual((gone.exists(), len(list((self.root / "kept").glob("*.json")))), (False, 1))

    def test_nothing_is_written_unless_the_app_says_where(self):
        kept.FOLDER = None                                                            # the hosted build, the cloud, a replay
        self.look(self.day(1, 5))
        self.assertFalse((self.root / "kept").exists())

    def test_too_many_in_memory_starts_over(self):
        r = kept.Reader("x", number, 4)
        for back in (1, 2, 3):
            for e in os.scandir(self.day(back, 5)):
                r.get(e)
        self.assertEqual(len(r._days), 1)


class TheAppsReaders(unittest.TestCase):
    def test_a_version_is_the_same_in_every_process_and_covers_what_the_reader_calls(self):
        code = "from gexsys import heatmap, session; print(heatmap.COLUMNS.version, session.LIGHT.version)"
        here = {f"{heatmap.COLUMNS.version} {session.LIGHT.version}"}
        for seed in ("1", "2"):
            r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=dict(os.environ, PYTHONHASHSEED=seed), capture_output=True, text=True)
            here.add(r.stdout.strip())
        self.assertEqual(len(here), 1, here)

        def held(s):
            return False
        held.__module__ = heatmap.__name__
        with mock.patch.object(heatmap, "held", held):
            self.assertNotEqual(kept.version(heatmap.COLUMNS.read), heatmap.COLUMNS.version)

    def test_what_they_keep_comes_back_the_same(self):
        """A real calculation, saved as the app saves it: from the snapshots and from the kept file, the same to the last digit."""
        with tempfile.TemporaryDirectory() as tmp:
            store, r = SnapshotStore(str(Path(tmp) / "snapshots")), golden.run()
            for i in range(3):
                store.save("NQ-X", dict(r["summary"], asof=(NOW - timedelta(days=1, minutes=i)).isoformat(), futures_map=r["mapped"]["mapping"]))
            folder, since = store.root / "NQ-X", NOW - timedelta(days=2)

            def look():
                heatmap.COLUMNS.forget(), session.LIGHT.forget()
                return heatmap.columns_from(folder, since), session.summaries_since(folder, since)
            try:
                kept.keep_in(Path(tmp) / "kept")
                first = look()
                with mock.patch.object(Path, "read_text", side_effect=AssertionError("opened again")):
                    again = look()
            finally:
                kept.FOLDER = None
                heatmap.COLUMNS.forget(), session.LIGHT.forget()
        self.assertEqual([len(x) for x in first], [3, 3])
        self.assertEqual(first, again)
        self.assertEqual(json.dumps(first), json.dumps(again))


if __name__ == "__main__":
    unittest.main()
