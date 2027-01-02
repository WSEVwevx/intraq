"""Answers kept until what they are made of changes (26 Dec 2026): the page gets them at once, and never an old one.
Each test counts how often the work is done and checks that a change is seen by the very next answer."""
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
from gexpro import about
from gexsys import component, indicator
from gexsys.providers import lse_stream
from gexsys.service import MarketWorker
from tests.test_integration import synth_cfg
from tests.test_joined import NOW, PASTE, Ledger, ses
from trackrecord import files
from trackrecord.component import BACKTEST_MAX_AGE
from trackrecord.joined import AlphaLedger


def counted(obj, name):
    """The real function, with its calls counted."""
    return mock.patch.object(obj, name, wraps=getattr(obj, name))


class Levels(unittest.TestCase):
    """/api/all: a finished calculation's part of the answer is written once."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.w = MarketWorker(synth_cfg(self.tmp.name))
        self.bands = None
        p = mock.patch.object(component, "_bands", lambda w: self.bands)
        p.start()
        self.addCleanup(p.stop)

    def same(self, text) -> dict:
        """The answer equals the plain one, apart from the second it was made in and the worker's running age."""
        got, want = json.loads(text), json.loads(json.dumps(component._all([self.w]), default=str))
        for a in (got, want):
            a.pop("now")
            a["workers"][0].pop("health")
        self.assertEqual(got, want)
        return got

    def test_it_is_the_plain_answer_and_a_new_result_or_new_bands_are_in_the_next_one(self):
        answer = component._AllText()
        self.assertIsNone(self.same(answer([self.w]))["workers"][0]["result"])                    # before the first pass
        self.w.step()
        with counted(component, "_with_bands") as made:
            first = self.same(answer([self.w]))["workers"][0]["result"]
            n = made.call_count                                                                   # with the plain answer's own
            for _ in range(3):
                answer([self.w])
            self.assertEqual(made.call_count, n)                                                  # kept
        self.bands = {"status": "ok", "levels": {}, "groups": {}}
        self.assertEqual(self.same(answer([self.w]))["workers"][0]["result"]["bands"]["status"], "ok")
        self.assertNotIn("bands", first)
        self.w.result = dict(self.w.result, summary=dict(self.w.result["summary"], asof="the next pass"))
        self.assertEqual(self.same(answer([self.w]))["workers"][0]["result"]["summary"]["asof"], "the next pass")

    def test_the_averages_behind_the_names_stay_here(self):
        """The next calculation needs them, no page does; with and without bands."""
        self.w.step()
        self.w.result = dict(self.w.result, summary=dict(self.w.result["summary"], names={"shares": [[1.0, 2.0, 3.0]]}))
        for self.bands in (None, {"status": "ok", "levels": {}, "groups": {}}):
            got = self.same(component._AllText()([self.w]))["workers"][0]["result"]["summary"]
            self.assertNotIn("names", got)
            self.assertEqual(got["asof"], self.w.result["summary"]["asof"])
        self.assertIn("names", self.w.result["summary"])

    def test_each_worker_has_its_own_result(self):
        self.w.step()
        other = SimpleNamespace(key="ES", cfg=SimpleNamespace(market="ES", source="SPX", description="d"), label="X", health=lambda: {},
                                published=None, result={"summary": {"asof": "ES's own"}})
        got = json.loads(component._AllText()([other, self.w]))["workers"]
        self.assertEqual([w["key"] for w in got], ["ES", self.w.key])
        self.assertEqual(got[0]["result"], other.result)
        self.assertEqual(got[1]["result"]["summary"]["asof"], self.w.result["summary"]["asof"])


class RecordFiles(unittest.TestCase):
    def test_a_file_is_opened_once_per_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "b.txt").write_text("two", encoding="utf-8")
            (d / "a.txt").write_text("one", encoding="utf-8")
            (d / "a.txt.tmp").write_text("half", encoding="utf-8")
            with mock.patch.object(Path, "read_text", autospec=True, side_effect=Path.read_text) as opened:
                self.assertEqual(files.texts(d, ".txt"), [("a.txt", "one"), ("b.txt", "two")])
                files.texts(d, ".txt")
                self.assertEqual(opened.call_count, 2)
                (d / "a.txt").write_text("changed", encoding="utf-8")
                self.assertEqual(files.texts(d, ".txt"), [("a.txt", "changed"), ("b.txt", "two")])
                self.assertEqual(opened.call_count, 3)
            (d / "b.txt").unlink()
            self.assertEqual([n for n, _ in files.texts(d, ".txt")], ["a.txt"])
            self.assertEqual(files.texts(d / "not there", ".txt"), [])


class Alpha(unittest.TestCase):
    def test_the_answer_is_kept_until_a_file_behind_it_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Ledger().ledger(tmp, tradier=[ses("2026-12-08")])
            get = lambda path: json.loads(a.routes()[path]({})[1])
            with mock.patch.object(AlphaLedger, "payload", autospec=True, side_effect=AlphaLedger.payload) as made, \
                    mock.patch.object(AlphaLedger, "pastes_payload", autospec=True, side_effect=AlphaLedger.pastes_payload) as listed:
                first = get("/api/alpha-ledger")
                self.assertEqual(first, json.loads(json.dumps(a.payload(), default=str)))
                a.clock = lambda: NOW + timedelta(minutes=1)
                again = get("/api/alpha-ledger")
                self.assertEqual(made.call_count, 2)                                       # one of them this test's own
                self.assertEqual(again.pop("now"), (NOW + timedelta(minutes=1)).isoformat())      # its own time, always
                first.pop("now")
                self.assertEqual(again, first)
                self.assertEqual(get("/api/alpha-pastes")["pastes"], [])
                t = Path(tmp) / "tradier"
                (t / "pastes").mkdir()
                (t / "pastes" / "2026-12-08_NQ.txt").write_text(PASTE, encoding="utf-8")
                self.assertEqual([p["session"] for p in get("/api/alpha-pastes")["pastes"]], ["2026-12-08"])
                get("/api/alpha-pastes")
                self.assertEqual(listed.call_count, 2)
                (t / "sessions" / "2026-12-09_NQ.json").write_text(json.dumps(ses("2026-12-09")), encoding="utf-8")
                self.assertEqual(len(get("/api/alpha-ledger")["sessions"]), 2)

    def test_the_daily_rebuild_of_the_backtest_still_comes_and_a_failed_one_is_tried_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Ledger().ledger(tmp, cboe=[ses("2026-11-18")])
            rec, f = a.records["cboe"], Path(tmp) / "cboe" / "backtest.json"
            asked = []
            rec.backtest = lambda: asked.append(1) or {}
            at = lambda t: setattr(rec, "clock", lambda: t)
            f.write_text("{}", encoding="utf-8")
            os.utime(f, (NOW.timestamp(), NOW.timestamp()))
            for t, times in ((NOW, 1), (NOW + timedelta(hours=1), 1), (NOW + BACKTEST_MAX_AGE, 2), (NOW + BACKTEST_MAX_AGE, 2),
                             (NOW + BACKTEST_MAX_AGE + timedelta(minutes=16), 3)):
                at(t)
                a.routes()["/api/alpha-ledger"]({})
                self.assertEqual(len(asked), times, t)
            f.unlink()
            self.assertGreater(rec.backtest_due(), 0)                                      # never built: due


class Briefs(unittest.TestCase):
    def test_a_saved_brief_is_opened_once_per_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = BriefingsComponent(lambda: {}, lambda d: True, store_dir=tmp)
            c._save("2026-12-08-nyam", {"kind": "nyam", "slot": "2026-12-08"})
            c._save("2026-12-09-nyam", {"kind": "nyam", "slot": "2026-12-09"})
            with mock.patch.object(Path, "read_text", autospec=True, side_effect=Path.read_text) as opened:
                self.assertEqual([b["slot"] for b in c.history()], ["2026-12-09", "2026-12-08"])
                c.history()[0]["slot"] = "changed by a reader"                             # its own copy
                self.assertEqual([b["slot"] for b in c.history()], ["2026-12-09", "2026-12-08"])
                self.assertEqual(opened.call_count, 2)
                c._save("2026-12-09-nyam", {"kind": "nyam", "slot": "2026-12-09", "title": "written again"})
                self.assertEqual(c.history()[0]["title"], "written again")
            c._path("2026-12-08-nyam").unlink()
            self.assertEqual(len(c.history()), 1)


class Health(unittest.TestCase):
    def test_the_newest_saved_minute_is_found_in_the_newest_day_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = lse_stream.LiveStream(key=lambda: None, cache=Path(tmp))
            self.assertIsNone(s.last_saved())
            t = datetime(2026, 12, 23, 20, 0, tzinfo=timezone.utc)
            for day, name, at in (("2026-12-22", "a.json.gz", t - timedelta(days=1)), ("2026-12-23", "a.json.gz", t - timedelta(minutes=1)),
                                  ("2026-12-23", "b.json.gz", t), ("2026-12-23", "b.json.gz.tmp", t + timedelta(minutes=5))):
                f = Path(tmp) / "stream" / day / name
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b"")
                os.utime(f, (at.timestamp(), at.timestamp()))
            (Path(tmp) / "stream" / "2026-12-24").mkdir()                                   # a day with nothing saved yet
            self.assertEqual(s.last_saved(), t)


class AskingGit(unittest.TestCase):
    """Asking git takes 60 to 70 ms: at most once a minute, however many windows ask."""

    def test_how_far_the_code_is_behind(self):
        asked, answer, now = [], ["3"], [100.0]
        c = about.AboutComponent(git_fn=lambda *a: (a[0] == "rev-list" and "origin/main" in a[-1] and asked.append(a)) or answer[0])
        with mock.patch.object(about.time, "monotonic", lambda: now[0]):
            self.assertEqual([c.payload(local=True)["behind"] for _ in range(3)], [3, 3, 3])
            answer[0] = "4"
            now[0] += c.COUNT_EVERY + 1
            self.assertEqual(c.payload(local=True)["behind"], 4)
        self.assertEqual(len(asked), 2)

    def test_github_is_asked_at_the_first_look_however_short_this_pc_has_run(self):
        """time.monotonic counts from the PC's start: in its first hour the card did not ask."""
        asked, done = [], threading.Event()
        c = about.AboutComponent(git_fn=lambda *a: "3" if a[0] != "fetch" else (asked.append(a), done.set()))
        with mock.patch.object(about.time, "monotonic", lambda: 600.0):
            c.behind()
            self.assertTrue(done.wait(10), "GitHub was not asked")
            with c._lock:                                    # held until that fetch is over
                pass
            c.behind()
        self.assertEqual(asked, [("fetch", "-q", "origin", "main")])

    def test_the_scripts_last_changes(self):
        rows, now = [{"date": "a"}], [100.0]
        with mock.patch.object(indicator, "_CHANGES", (None, None, [])), mock.patch.object(indicator, "recent_changes", side_effect=lambda: list(rows)) as asked, \
                mock.patch.object(indicator.time, "monotonic", lambda: now[0]):
            self.assertEqual([indicator.info()["changes"] for _ in range(3)], [rows] * 3)
            self.assertEqual(asked.call_count, 1)
            rows.append({"date": "b"})
            now[0] += indicator.CHANGES_EVERY + 1
            self.assertEqual(len(indicator.info()["changes"]), 2)


if __name__ == "__main__":
    unittest.main()
