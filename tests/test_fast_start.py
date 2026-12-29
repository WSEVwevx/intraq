"""The first answers after a start of the app (29 Dec 2026). The Alpha Ledger took 8.6 s, the price chart 2.7 s and Data health 1.6 s,
each for its own reason. The tests count files opened and work done, or hold a source back, and never measure seconds."""
import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from briefings.component import BriefingsComponent
from gexpro import archive, health
from gexsys import heatmap as H, hosted, marketcal
from gexsys.quant import edge
from tests.test_joined import Ledger, ses
from trackrecord import files
from trackrecord.joined import AlphaLedger

DAY = datetime(2026, 12, 8, tzinfo=marketcal.NY)


class Opened:
    """Every file read through Path.read_text while it is on."""

    def __enter__(self) -> list:
        self.names, real = [], Path.read_text
        self.patch = mock.patch.object(Path, "read_text", autospec=True,
                                       side_effect=lambda p, *a, **k: (self.names.append(p.name), real(p, *a, **k))[1])
        self.patch.start()
        return self.names

    def __exit__(self, *exc):
        self.patch.stop()


class Pins(unittest.TestCase):
    """edge.pin_sessions opened every saved snapshot, 8,800 of them, for five minutes a day."""

    def save(self, base: Path, at: datetime, pin=None):
        t = at.astimezone(timezone.utc)
        f = base / "snapshots" / "NQ-TRADIER" / f"{t:%Y%m%d}" / f"{t:%H%M%S_%f}.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"asof": t.isoformat(), "clock": {"pin_candidate": pin}}), encoding="utf-8")

    def test_only_the_five_minutes_are_opened_and_their_edges_count(self):
        for hour, minute, second, pin, want in ((9, 55, 0, 100.0, True), (10, 0, 0, 100.0, True), (9, 57, 0, 0.0, True), (9, 57, 0, None, False),
                                                (9, 54, 59, 100.0, False), (10, 0, 1, 100.0, False)):
            with self.subTest(at=(hour, minute, second), pin=pin), tempfile.TemporaryDirectory() as tmp:
                self.save(Path(tmp), DAY.replace(hour=hour, minute=minute, second=second), pin)
                for m in range(0, 300, 5):                                          # the rest of the day, all with a pin
                    self.save(Path(tmp), DAY.replace(hour=10, minute=30) + timedelta(minutes=m), 100.0)
                with Opened() as names:
                    got = edge.pin_sessions(Path(tmp))
                self.assertEqual([d for days in got.values() for d in days], ["2026-12-08"] if want else [])
                self.assertLessEqual(len(names), 1)


class AlphaStart(unittest.TestCase):
    """Its two answers took 2 s of computing, made up to three times beside each other."""

    def start(self, tmp, **more) -> AlphaLedger:
        """The Alpha Ledger of one more start of the app, over the records already on disk."""
        with mock.patch.object(Path, "mkdir"):
            made = Ledger().ledger(tmp, tradier=[], occ=[])
        return AlphaLedger(list(made.records.items()), made.session_close, clock=made.clock, keep=lambda: Path(tmp) / "kept", **more)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        Ledger().ledger(self.tmp, tradier=[ses("2026-12-08")], occ=[])
        p = mock.patch.object(AlphaLedger, "payload", autospec=True, side_effect=AlphaLedger.payload)
        self.made = p.start()
        self.addCleanup(p.stop)

    def ask(self, a) -> dict:
        got = json.loads(a.routes()["/api/alpha-ledger"]({})[1])
        got.pop("now")
        return got

    def test_the_next_start_shows_what_the_last_one_made(self):
        first = self.ask(self.start(self.tmp))
        self.assertEqual(self.made.call_count, 1)
        self.assertEqual(self.ask(self.start(self.tmp)), first)
        self.assertEqual(self.made.call_count, 1)

    def test_a_new_file_other_code_or_a_damaged_copy_makes_it_again(self):
        self.ask(self.start(self.tmp))
        (Path(self.tmp) / "tradier" / "sessions" / "2026-12-09_NQ.json").write_text(json.dumps(ses("2026-12-09")), encoding="utf-8")
        self.assertEqual(len(self.ask(self.start(self.tmp))["sessions"]), 2)
        self.assertEqual(self.made.call_count, 2)
        code = Path(self.tmp) / "rules.py"
        for n, text in ((3, "a = 1"), (3, "a = 1"), (4, "a = 2")):
            code.write_text(text, encoding="utf-8")
            self.ask(self.start(self.tmp, code=[code]))
            self.assertEqual(self.made.call_count, n, text)
        for text in ("", "nothing\n", "a\nb\nc"):
            (Path(self.tmp) / "kept" / "alpha-ledger.json").write_text(text, encoding="utf-8")
            self.assertEqual(len(self.ask(self.start(self.tmp, code=[code]))["sessions"]), 2)
        self.assertEqual(self.made.call_count, 7)

    def test_asks_at_the_same_moment_share_one(self):
        a, go, got = self.start(self.tmp), threading.Event(), []
        real = AlphaLedger.payload.side_effect
        self.made.side_effect = lambda s: (go.wait(10), real(s))[1]
        ts = [threading.Thread(target=lambda: got.append(self.ask(a))) for _ in range(4)]
        [t.start() for t in ts]
        go.set()
        [t.join(20) for t in ts]
        self.assertEqual((len(got), self.made.call_count), (4, 1))

    def test_a_slow_price_source_does_not_hold_the_page(self):
        a, go = self.start(self.tmp), threading.Event()
        self.addCleanup(go.set)
        a.records["tradier"].tick = lambda: go.wait(30)
        with mock.patch("trackrecord.joined.LOOK_S", 0.01):
            self.assertEqual(len(self.ask(a)["sessions"]), 1)
        self.assertFalse(go.is_set())


class RecordTexts(unittest.TestCase):
    """Five answers read the same 168 session files, each file opened by itself."""

    def test_a_folder_is_one_file_at_the_next_start_and_a_changed_file_is_read_itself(self):
        with tempfile.TemporaryDirectory() as tmp:
            d, to = Path(tmp) / "sessions", Path(tmp) / "kept"
            d.mkdir(), to.mkdir()
            for i in range(20):
                (d / f"{i:02}.json").write_text(f"day {i}", encoding="utf-8")

            def start():
                files._KEPT.clear(), files._ASKED.clear()
                with Opened() as names:
                    got = files.texts(d, ".json")
                self.assertEqual(got, [(f.name, f.read_text(encoding="utf-8")) for f in sorted(d.glob("*.json"))])
                return [n for n in names if not n.startswith("texts-")]
            with mock.patch.object(files, "keep", lambda: to), mock.patch.dict(files._KEPT, clear=True), mock.patch.object(files, "_ASKED", set()):
                self.assertEqual(len(start()), 20)
                self.assertEqual(start(), [])
                (d / "03.json").write_text("another day", encoding="utf-8")
                (d / "04.json").unlink()
                self.assertEqual(start(), ["03.json"])
                self.assertEqual(start(), [])
                for f in to.glob("texts-*"):
                    f.write_text("[1, 2", encoding="utf-8")
                self.assertEqual(len(start()), 19)


class Waits(unittest.TestCase):
    """No first answer waits for the hosted site, which can take 20 s to say nothing."""

    def setUp(self):
        self.go = threading.Event()
        self.addCleanup(self.go.set)

    def test_the_chart_comes_without_the_hosted_copy_and_says_so(self):
        c = H.HeatmapCache(get_hosted=lambda url: (self.go.wait(30), b"{}")[1])
        with mock.patch.object(H, "HOSTED_WAIT_S", 0.01):
            self.assertEqual(c._hosted_soon("NQ", "5m")(), ([], H.NOT_YET))
        self.assertFalse(self.go.is_set())

    def test_two_asks_fetch_the_hosted_copy_once(self):
        asked = []
        c = H.HeatmapCache(get_hosted=lambda url: (asked.append(url), self.go.wait(30), b"{}")[2])
        with mock.patch.object(H, "HOSTED_WAIT_S", 0.01):
            c._hosted_soon("NQ", "5m")(), c._hosted_soon("NQ", "5m")()
        self.assertEqual(len(asked), 1)

    def test_a_chart_over_its_minute_is_shown_while_the_next_is_made_and_never_an_old_one(self):
        w = SimpleNamespace(key="NQ-TRADIER", cfg=SimpleNamespace(market="NQ"))
        c = H.HeatmapCache(get_hosted=lambda url: b"{}")
        c._made = lambda worker, tf, key, building: (self.go.wait(10), c._data.__setitem__(key, (H.time.time(), {"built": "new"})), {"built": "new"})[2]
        with mock.patch.object(H, "WAIT_S", 0.01):
            c._data[w.key, "5m"] = (H.time.time() - c.ttl_s - 5, {"built": "before"})
            self.assertEqual(c.get(w, "5m"), {"built": "before"})
            self.go.set()
            c._data[w.key, "1m"] = (H.time.time() - c.ttl_s - H.OLD_S - 5, {"built": "before"})
            self.assertEqual(c.get(w, "1m"), {"built": "new"})

    def test_data_health_says_that_the_index_is_being_read(self):
        copy = hosted.HostedCopy(get=lambda url: (self.go.wait(30), b"{}")[1])
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(hosted, "SHARED", copy), mock.patch.object(archive, "ROW_WAIT_S", 0.01):
            a = archive.ArchiveComponent.__new__(archive.ArchiveComponent)
            a.__dict__.update(state=None, store=Path(tmp))
            row = a.sources()[0]
        self.assertIn("being read", row["note"])
        self.assertFalse(self.go.is_set())


class HealthRows(unittest.TestCase):
    def test_the_first_look_starts_with_the_app(self):
        looked = threading.Event()
        part = SimpleNamespace(name="x", sources=lambda: looked.set() or [])
        h = health.HealthComponent([])
        h.components = [part]
        h.start()
        self.assertTrue(looked.wait(10))

    def test_the_newest_brief_opens_its_own_day_only_and_a_new_one_is_seen(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BriefingsComponent.__new__(BriefingsComponent)
            b.__dict__.update(dir=Path(tmp), _newest=(None, None))
            put = lambda day, kind: (Path(tmp) / f"{day}-{kind}.json").write_text(json.dumps({"slot": f"{day}T{kind}", "generated_at": f"{day} {kind}"}),
                                                                                  encoding="utf-8")
            for n in range(1, 25):
                put(f"2026-12-{n:02}", "a")
            with Opened() as names:
                self.assertEqual(b.newest(), "2026-12-24 a")
                b.newest()
            self.assertEqual(names, ["2026-12-24-a.json"])
            put("2026-12-24", "b")
            self.assertEqual(b.newest(), "2026-12-24 b")
            for f in Path(tmp).glob("2026-12-24*"):
                os.unlink(f)
            self.assertEqual(b.newest(), "2026-12-23 a")


if __name__ == "__main__":
    unittest.main()
