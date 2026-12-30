"""The candles of the reaction counts (gexsys/counted.py): the kept ones, the free source's, and this PC's own feed where that is late."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from gexsys import counted, heatmap
from gexsys.component import GexComponent
from gexsys.config import from_dict
from gexsys.service import MarketWorker

UTC = timezone.utc


class CountedBars(unittest.TestCase):
    def test_the_reaction_counts_read_the_kept_bars_under_the_newest_answer(self):
        """29 Dec 2026: Yahoo's answer after midnight ET lacked the evening's last hour, and the counts made on it alone the touches there."""
        now = datetime(2026, 12, 29, 6, tzinfo=UTC)
        at = lambda minutes: int(now.timestamp()) - 60 * minutes
        kept = [[at(m), 1, 1, 1, 1, 0] for m in (100, 95, 90)]
        answer = [[at(m), 2, 2, 2, 2, 0] for m in (90, 30, 25, 20)]
        with tempfile.TemporaryDirectory() as tmp:
            count = lambda fetch: counted.counted_bars(Path(tmp), "NQ", now, fetch)
            with self.assertRaises(OSError):
                count(mock.Mock(side_effect=OSError("offline")))
            asked = []
            self.assertEqual(count(lambda *a: asked.append(a) or answer), answer[:-1])                  # nothing kept: a month, without the forming bar
            self.assertEqual(asked, [("NQH27.CME", "5m", "1mo")])
            heatmap.kept_bars(tmp, "NQ").parent.mkdir()
            heatmap.kept_bars(tmp, "NQ").write_text(json.dumps(kept))
            self.assertEqual(count(lambda *a: answer), kept[:2] + answer[:-1])
            self.assertEqual(count(mock.Mock(side_effect=OSError("offline"))), kept)
            self.assertEqual(json.loads(heatmap.kept_bars(tmp, "NQ").read_text()), kept)                # read only

    def test_the_reaction_counts_go_on_with_the_feeds_candles_where_yahoo_is_late(self):
        """30 Dec 2026: for hours Yahoo sent no futures candle, and the touches of that time were in no count."""
        now = datetime(2026, 12, 30, 18, tzinfo=UTC)
        t0 = int(now.timestamp()) - 3600
        yahoo = [[t0 + 300 * i, 100.0, 101.0, 99.0, 100.0, 9] for i in range(3)]                          # its last one goes as unfinished
        minute = lambda t, whole=True, c=100.0: [t, c, c + (t - t0) / 6000, c - 1, c, whole]
        feed = [minute(t0 + 60 * i, whole=i != 27) for i in range(60)]                                   # it missed a part of a minute in the sixth
        with tempfile.TemporaryDirectory() as tmp:
            file = counted.own_bars(tmp, "NQ")
            file.parent.mkdir()
            asked = []
            count = lambda f, source=yahoo, at=now: counted.counted_bars(Path(tmp), "NQ", at, lambda *a: source, f)
            offs = lambda bars: [(b[0] - t0) // 300 for b in bars]
            self.assertEqual(offs(count(lambda *a: [])), [0, 1])
            self.assertEqual(offs(count(mock.Mock(side_effect=OSError("no feed")))), [0, 1])
            self.assertEqual(offs(count(lambda m, since: [minute(t0 + 60 * i, c=101.0) for i in range(60)])), [0, 1])     # another contract's
            self.assertFalse(file.exists())
            got = count(lambda *a: asked.append(a) or feed)
            self.assertEqual(asked, [("NQ", now.timestamp() - 2 * 86400)])
            self.assertEqual(offs(got), [0, 1, 2, 3, 4, 6, 7, 8])                                         # none younger than 15 minutes, none half heard
            self.assertEqual(got[2], [t0 + 600, 100.0, 100.0 + 840 / 6000, 99.0, 100.0, 0])
            kept = json.loads(file.read_text())
            self.assertEqual([b[6:] for b in kept], [[now.timestamp(), None]] * 6)
            self.assertFalse(heatmap.kept_bars(tmp, "NQ").exists())                                       # the source's own file never holds one
            # the next hour: Yahoo has sent four of them, the feed was started again and knows nothing of that time
            later = now + timedelta(hours=1)
            more = yahoo[:2] + [[t0 + 300 * i, 5.0, 5.0, 5.0, 5.0, 9] for i in (2, 3, 4, 5, 6)]
            got = count(lambda *a: [], more, later)
            self.assertEqual([(o, b[4]) for o, b in zip(offs(got), got)],
                             [(0, 100.0), (1, 100.0), (2, 5.0), (3, 5.0), (4, 5.0), (5, 5.0), (6, 100.0), (7, 100.0), (8, 100.0)])
            self.assertEqual([b[7] for b in json.loads(file.read_text())], [later.timestamp()] * 3 + [None] * 3)
            count(lambda *a: [], more, now + timedelta(days=14))
            self.assertEqual(json.loads(file.read_text()), [])                                            # older than any count looks back

    def test_a_workers_counts_ask_the_apps_feed(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = MarketWorker(from_dict({"market": "NQ", "source": "NDX", "provider": {"name": "synthetic"}, "storage": {"root": tmp}}))
            gex, got = GexComponent.from_workers({w.key: w}), []
            with mock.patch.object(w, "start"), mock.patch.object(gex, "_keep_heat"), mock.patch("gexsys.component.kept.keep_in"), mock.patch("gexsys.component._BANDS_STARTED", True):
                gex.start()
            self.assertEqual(w.feed("NQ", 5.0), [])                       # an app without a feed: the hosted build
            gex.heat.feed = lambda *a: got.append(a) or [1]               # set later, by the app (gexpro/components.py)
            self.assertEqual((w.feed("NQ", 5.0), got), ([1], [("NQ", 5.0)]))


if __name__ == "__main__":
    unittest.main()
