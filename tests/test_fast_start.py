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
        f = Path(self.tmp) / "kept" / "alpha-ledger.json"
        whole = f.read_text(encoding="utf-8")
        # damaged, or cut short by a power loss: the page got broken JSON, at every start
        for n, text in enumerate(("", "nothing\n", "a\nb\nc", whole[:-1], whole[:len(whole) // 2], "\n".join([*whole.split("\n", 2)[:2], "null"])), 5):
            f.write_text(text, encoding="utf-8")
            self.assertEqual(len(self.ask(self.start(self.tmp, code=[code]))["sessions"]), 2)
            self.assertEqual((self.made.call_count, f.read_text(encoding="utf-8")), (n, whole))

    def test_the_warm_up_s_long_rebuild_holds_no_page(self):
        """A morning's start: the backtest is a day old and its price source slow. A page that asked after the warm-up began waited for it."""
        first, a = self.ask(self.start(self.tmp)), self.start(self.tmp)
        go, busy, real = threading.Event(), threading.Event(), self.made.side_effect
        self.addCleanup(go.set)
        self.made.side_effect = lambda s: (busy.set(), go.wait(30), dict(real(s), started="the new one"))[2]
        a._files = lambda have=a._files()[:-1]: (*have, 1234)
        a._warming = True
        t = threading.Thread(target=a.warm, daemon=True)
        t.start()
        self.assertTrue(busy.wait(10))
        a._check = lambda: None
        self.assertEqual(self.ask(a), first)
        self.assertFalse(go.is_set())
        go.set()
        t.join(20)
        self.assertEqual(self.ask(a)["started"], "the new one")

    def test_the_page_after_a_rebuild_makes_nothing(self):
        """The rebuilt backtest is a new file behind the answer: the first page after it made the whole answer once more."""
        a, real, wrote = self.start(self.tmp), self.made.side_effect, []
        f = a.records["tradier"].dir / "backtest.json"

        def make(s):
            got = real(s)
            if not wrote:
                wrote.append(f.write_text("{}", encoding="utf-8"))
            return got
        self.made.side_effect = make
        a.warm()
        n = self.made.call_count
        self.ask(a)
        self.assertEqual((n, self.made.call_count), (2, 2))

    def test_an_answer_that_lacks_a_file_it_could_not_open_is_not_kept(self):
        """Held by another program for a moment: the short answer stood at every later start, until a record changed."""
        for held in ("sessions", "pastes", "minutes"):
            with self.subTest(held=held), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                Ledger().ledger(tmp, tradier=[ses("2026-12-08")], occ=[])
                for kind, ending in (("pastes", "txt"), ("minutes", "json")):
                    (Path(tmp) / "tradier" / kind).mkdir(exist_ok=True)
                    (Path(tmp) / "tradier" / kind / f"2026-12-08_NQ.{ending}").write_text("{}", encoding="utf-8")
                real = Path.read_text

                def read(p, *a, **k):
                    if p.parent.name == held:
                        raise PermissionError(13, "in use")
                    return real(p, *a, **k)
                a = self.start(tmp)
                with mock.patch.dict(files._KEPT, clear=True), mock.patch.object(Path, "read_text", read):
                    self.ask(a)
                self.assertFalse((Path(tmp) / "kept" / "alpha-ledger.json").exists())
                n = self.made.call_count
                a.warm()                                                           # and the same run mends it by itself
                a.warm()
                self.assertEqual(self.made.call_count, n + 1)
                self.assertEqual(len(self.ask(a)["sessions"]), 1)
                self.assertTrue((Path(tmp) / "kept" / "alpha-ledger.json").exists())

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
        asked, begun = [], threading.Event()
        c = H.HeatmapCache(get_hosted=lambda url: (asked.append(url), begun.set(), self.go.wait(30), b"{}")[3])
        with mock.patch.object(H, "HOSTED_WAIT_S", 0.01):
            c._hosted_soon("NQ", "5m")(), c._hosted_soon("NQ", "5m")()
        begun.wait(10)                                       # on a busy PC the first ask's thread can start after both answers
        self.assertEqual(len(asked), 1)

    def test_a_chart_over_its_minute_is_shown_while_the_next_is_made_and_never_an_old_one(self):
        w = SimpleNamespace(key="NQ-TRADIER", cfg=SimpleNamespace(market="NQ"))
        c = H.HeatmapCache(get_hosted=lambda url: b"{}")
        c._made = lambda worker, tf, key, building: (self.go.wait(10), c._data.__setitem__(key, (H.time.time(), {"built": "new"})), {"built": "new"})[2]
        with mock.patch.object(H, "WAIT_S", 0.01):
            c._data[w.key, "5m"] = (H.time.time() - c.ttl_s - 5, {"built": "before"})
            self.assertEqual(c.get(w, "5m"), {"built": "before", "late": True})        # so the page asks again at once, not in a minute
            self.go.set()
            c._asking[w.key, "5m"].join(10)
            self.assertEqual(c.get(w, "5m"), {"built": "new"})
            c._data[w.key, "1m"] = (H.time.time() - c.ttl_s - H.OLD_S - 5, {"built": "before"})
            self.assertEqual(c.get(w, "1m"), {"built": "new"})

    def test_a_chart_asks_the_disk_about_its_own_days_only(self):
        """Each question of the disk lets the calculations go first: 57 about older days took 0.2 s of the first Heatmap."""
        with tempfile.TemporaryDirectory() as tmp:
            for n in range(1, 29):
                (Path(tmp) / f"202611{n:02}").mkdir()
            asked, real = [], Path.is_dir
            with mock.patch.object(Path, "is_dir", lambda p: asked.append(p.name) or real(p)):
                self.assertEqual(H.columns_from(Path(tmp), datetime(2026, 11, 27, tzinfo=timezone.utc)), [])
            self.assertEqual([x for x in asked if x.startswith("2026")], ["20261127", "20261128"])

    def test_data_health_says_that_the_index_is_being_read(self):
        copy = hosted.HostedCopy(get=lambda url: (self.go.wait(30), b"{}")[1])
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(hosted, "SHARED", copy), mock.patch.object(archive, "ROW_WAIT_S", 0.01):
            a = archive.ArchiveComponent.__new__(archive.ArchiveComponent)
            a.__dict__.update(state=None, store=Path(tmp))
            with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}):
                self.assertEqual(a.sources(), [])               # a build never asks for its own copy: nothing is being read
            with mock.patch.dict(os.environ):
                os.environ.pop("GITHUB_ACTIONS", None)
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

    def test_who_waited_takes_the_answer_just_made_unless_it_is_an_old_one(self):
        """Each made its own in turn: the fourth page waited four times as long."""
        for share, made in ((60.0, 1), (-60.0, 4)):
            with self.subTest(share=share):
                looks, busy, go = [], threading.Event(), threading.Event()
                self.addCleanup(go.set)
                h = health.HealthComponent([SimpleNamespace(name="x", sources=lambda: (looks.append(1), busy.set(), go.wait(10))[:0] or [])])
                with mock.patch.object(health, "SHARE_S", share):
                    ts = [threading.Thread(target=h.answer) for _ in range(4)]
                    ts[0].start()
                    self.assertTrue(busy.wait(10))
                    real, waiting = h._one, threading.Semaphore(0)
                    h._one = SimpleNamespace(acquire=lambda blocking=True: real.acquire(blocking) if blocking else (real.acquire(False), waiting.release())[0],
                                             release=real.release)
                    [t.start() for t in ts[1:]]
                    [self.assertTrue(waiting.acquire(timeout=10)) for _ in ts[1:]]     # all three have asked
                    go.set()
                    [t.join(10) for t in ts]
                self.assertEqual(len(looks), made)
                h.answer()                                                          # and who did not wait gets every row as it is now
                self.assertEqual(len(looks), made + 1)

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
