"""Heatmap with the Tradier chain in use: where Tradier saved nothing, the backup's snapshots fill in (8 Dec 2026:
Tradier refused the key all day, the OCC + LSE backup saved every pass under NQ-OCCLSE, and the page showed the whole
session as "no saved GEX"). Tradier's own columns always win; each filled column names its source."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from gexsys import heatmap

UTC = timezone.utc


def put(root, folder, hhmm, provider):
    day = root / folder / "20261208"
    day.mkdir(parents=True, exist_ok=True)
    t = datetime(2026, 12, 8, int(hhmm[:2]), int(hhmm[2:]), tzinfo=UTC)
    (day / f"{hhmm}00_0.json").write_text(json.dumps({
        "asof": t.isoformat(), "status": "OK", "provider": provider, "heat": {"base": 100.0, "w": 5.0, "v": [1.0, -2.0]},
        "zero_gamma": 101.0, "call_wall": 110.0, "put_wall": 90.0}))
    return int(t.timestamp())


class FillFromBackup(unittest.TestCase):
    def test_gaps_only_labelled_and_occlse_first(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            t_tr = put(root, "NQ-TRADIER", "1000", "TRADIER")           # Tradier answered at 10:00 UTC, then refused
            near = put(root, "NQ-OCCLSE", "1005", "OCCLSE")              # within 10 min of Tradier: not used
            late = put(root, "NQ-OCCLSE", "1500", "OCCLSE")              # the refused session: fills in
            put(root, "NQ-OCC", "1500", "OCC")                           # the same moment: OCC + LSE wins
            only = put(root, "NQ-OCC", "1600", "OCC")
            since = datetime(2026, 12, 8, tzinfo=UTC)
            mine = heatmap.columns_from(root / "NQ-TRADIER", since, provider="TRADIER")
            cols = heatmap.fill_from_backup(mine, root, "NQ", "NQ-TRADIER", since)
        self.assertEqual([c["t"] for c in cols], [t_tr, late, only])
        self.assertNotIn(near, [c["t"] for c in cols])
        self.assertFalse(cols[0].get("backup"))
        self.assertEqual(cols[1]["src"], "this PC: OCC + previous session's smile (Tradier had nothing then)")
        self.assertEqual(cols[2]["src"], "this PC: OCC estimate (Tradier had nothing then)")
        self.assertTrue(cols[1]["backup"] and cols[2]["backup"])

    def test_a_backup_column_waits_for_the_calculation_still_being_saved(self):
        """24 Dec 2026, 1:22 PM ET: both workers calculate at the same second and the estimate is saved first; for up to a
        minute the page drew it, with a put wall far from the one it then showed."""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            put(root, "NQ-TRADIER", "1500", "TRADIER")
            t = put(root, "NQ-OCCLSE", "1530", "OCCLSE")
            since = datetime(2026, 12, 8, tzinfo=UTC)
            mine = heatmap.columns_from(root / "NQ-TRADIER", since, provider="TRADIER")
            for after, want in ((30, []), (300, [t])):
                with mock.patch.object(heatmap.time, "time", return_value=t + after):
                    cols = heatmap.fill_from_backup(mine, root, "NQ", "NQ-TRADIER", since)
                self.assertEqual([c["t"] for c in cols if c.get("backup")], want)

    def test_a_long_history_keeps_the_night_and_fills_no_hole_of_its_own_making(self):
        """24 Dec 2026: over 700 calculations every nth was kept, which dropped the night's (one in 30 minutes) and let the
        backup fill in "Tradier had nothing then" where Tradier had been saved. 28 Dec 2026, 3:18 AM ET: it also stood between
        two of the night's own, over 10 minutes from both, with walls far from the Cockpit's."""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            night = [put(root, "NQ-TRADIER", f"{h:02d}{m}", "TRADIER") for h in range(5, 13) for m in ("00", "30")]
            for i in range(0, 390):                                       # the session: one a minute, 14:30 to 21:00 UTC
                put(root, "NQ-TRADIER", f"{(870 + i) // 60:02d}{(870 + i) % 60:02d}", "TRADIER")
            put(root, "NQ-OCCLSE", "0601", "OCCLSE"), put(root, "NQ-OCCLSE", "0615", "OCCLSE")
            since = datetime(2026, 12, 8, tzinfo=UTC)
            with mock.patch.object(heatmap, "MAX_COLUMNS", 100):
                mine = heatmap.columns_from(root / "NQ-TRADIER", since, provider="TRADIER", thin=False)
                cols = heatmap.fill_from_hosted(heatmap.fill_from_backup(mine, root, "NQ", "NQ-TRADIER", since), [], since)
        t = [c["t"] for c in cols]
        self.assertLessEqual(len(t), 100)
        self.assertEqual((t, t[:16], t[-1]), (sorted(t), night, mine[-1]["t"]))
        self.assertLessEqual(max(b - a for a, b in zip(t[16:], t[17:])), 360)       # the session evenly, no hole
        self.assertFalse([c for c in cols if c.get("backup")])

    def test_a_night_that_tradier_refused_is_filled_in(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            put(root, "NQ-TRADIER", "0500", "TRADIER"), put(root, "NQ-TRADIER", "0900", "TRADIER")
            for h in ("05", "06", "07", "08"):
                put(root, "NQ-OCCLSE", f"{h}30", "OCCLSE")
            since = datetime(2026, 12, 8, tzinfo=UTC)
            cols = heatmap.fill_from_backup(heatmap.columns_from(root / "NQ-TRADIER", since, provider="TRADIER"), root, "NQ", "NQ-TRADIER", since)
        self.assertEqual([datetime.fromtimestamp(c["t"], UTC).strftime("%H:%M") for c in cols if c.get("backup")], ["06:30", "07:30"])      # 65 minutes from Tradier's

    def test_a_saved_calculation_is_read_once(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            put(root, "NQ-TRADIER", "1000", "TRADIER"), put(root, "NQ-TRADIER", "1030", "TRADIER")
            since, read = datetime(2026, 12, 8, tzinfo=UTC), mock.patch.object(heatmap, "_column", wraps=heatmap._column)
            with read as n:
                first = heatmap.columns_from(root / "NQ-TRADIER", since)
                first[0]["src"] = "a label the caller adds"
                put(root, "NQ-TRADIER", "1100", "TRADIER")
                again = heatmap.columns_from(root / "NQ-TRADIER", since)
                self.assertEqual((n.call_count, len(first), len(again), "src" in again[0]), (3, 2, 3, False))
                f = root / "NQ-TRADIER" / "20261208" / "110000_0.json"               # a file that did change is read again
                f.write_text(f.read_text().replace("110.0", "1115.0"))
                self.assertEqual((heatmap.columns_from(root / "NQ-TRADIER", since)[2]["cw"], n.call_count), (1115.0, 4))

    def test_nothing_else_saved_changes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            put(root, "NQ-TRADIER", "1000", "TRADIER")
            since = datetime(2026, 12, 8, tzinfo=UTC)
            mine = heatmap.columns_from(root / "NQ-TRADIER", since, provider="TRADIER")
            self.assertEqual(heatmap.fill_from_backup(mine, root, "NQ", "NQ-TRADIER", since), mine)
