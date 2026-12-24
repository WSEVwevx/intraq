"""A first run from a fresh clone (1.0, R4, 2026-11-29). Two defects only a clean install showed:
- Git for Windows' default core.autocrlf=true rewrote line endings on checkout, so the hash-pinned studies and
  backfills failed three tests; .gitattributes now checks every file out byte for byte.
- With an empty data folder the track record copies the public 1-minute records, and those saved before close_min
  existed made save_minutes raise KeyError, ending that tick."""
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

from trackrecord.component import TrackRecordComponent

ROOT = Path(__file__).resolve().parents[1]


class Checkout(unittest.TestCase):
    def test_every_file_is_checked_out_as_committed(self):
        lines = [l.strip() for l in (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()]
        self.assertIn("* -text", lines)
        self.assertFalse([l for l in lines if l and not l.startswith("#") and l != "* -text"])  # nothing turns it back on


class OldMinuteRecords(unittest.TestCase):
    def run_once(self, rec, now=datetime(2026, 11, 29, 3, tzinfo=timezone.utc)):
        session = {"session": "2026-10-21", "market": "NQ", "status": "graded"}
        src = mock.Mock()
        src.minutes.return_value = rec
        with tempfile.TemporaryDirectory() as tmp:
            c = TrackRecordComponent(pre_open=lambda d: {}, is_trading_day=lambda d: True,
                                     session_close=lambda d: datetime(2026, 10, 21, 20, tzinfo=timezone.utc),
                                     store_dir=Path(tmp), clock=lambda: now,
                                     source=src)
            with mock.patch.object(c, "sessions", return_value=[session]):
                done = c.save_minutes()
            return done, c._minutes_path(date(2026, 10, 21), "NQ").exists()

    def test_a_record_without_close_min_counts_as_a_390_minute_day(self):
        full = {"session": "2026-10-21", "market": "NQ", "bars": [[m, 1, 1, 1] for m in range(390)]}
        self.assertEqual(self.run_once(full), (["2026-10-21_NQ minutes"], True))

    def test_a_partial_old_record_is_still_refused(self):
        part = {"session": "2026-10-21", "market": "NQ", "bars": [[m, 1, 1, 1] for m in range(200)]}
        self.assertEqual(self.run_once(part), ([], False))

    def test_an_early_close_keeps_its_own_length(self):
        short = {"session": "2026-11-27", "market": "NQ", "close_min": 210, "bars": [[m, 1, 1, 1] for m in range(200)]}
        self.assertEqual(self.run_once(short), (["2026-10-21_NQ minutes"], True))

    def test_a_day_with_a_hole_waits_for_the_rest(self):
        """A saved day is never rewritten: a level reached in the hole would stay "not touched"."""
        day = lambda skip: {"session": "2026-10-21", "market": "NQ", "bars": [[m, 1, 1, 1] for m in range(390) if m not in skip]}
        evening, later = datetime(2026, 10, 21, 21, tzinfo=timezone.utc), datetime(2026, 10, 26, 21, tzinfo=timezone.utc)
        saved = (["2026-10-21_NQ minutes"], True)
        self.assertEqual(self.run_once(day(range(100, 110)), evening), saved)           # ten in a row: a normal day
        self.assertEqual(self.run_once(day(range(0, 390, 5)), evening), saved)          # many, one at a time
        for hole in (range(100, 111), range(379, 390), range(330, 390)):                # inside, or bars that stop early
            self.assertEqual(self.run_once(day(hole), evening), ([], False), hole)
            self.assertEqual(self.run_once(day(hole), later), saved, hole)              # five days on it will not come back


if __name__ == "__main__":
    unittest.main()
