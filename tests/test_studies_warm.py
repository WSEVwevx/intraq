"""The studies answer from a saved result kept fresh in the background (12 Dec 2026).

Every request ran `git fetch` (about 0.6 s), and the first visitor after a new track-record commit waited 2-7 s for
the recompute, so the Backtesting page showed loading bars for up to 7 s. Now: one fetch per FETCH_EVERY_S, a
background run per WARM_EVERY_S, and one run per series at a time (a request waits for it, never starts a second).
"""
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from gexpro import studies


class Fetch(unittest.TestCase):
    def test_fetched_at_most_once_per_interval(self):
        calls = []
        def run(args, **kw):
            calls.append(args[1])
            return SimpleNamespace(stdout="abc\n", returncode=0)
        with mock.patch.object(studies.subprocess, "run", run), mock.patch.dict(studies._fetched, {"at": None}):
            k1, k2 = studies.key(), studies.key()
            self.assertEqual(calls.count("fetch"), 1)
            self.assertEqual(k1, k2)
            studies._fetched["at"] -= studies.FETCH_EVERY_S
            studies.key()
            self.assertEqual(calls.count("fetch"), 2)


class OneRunAtATime(unittest.TestCase):
    def test_two_requests_compute_once(self):
        n = []
        def compute(series):
            n.append(series)
            time.sleep(0.2)
            return {"markets": {}}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(studies, "key", lambda s="main": "k1"), \
                mock.patch.object(studies, "compute", compute):
            out = []
            ts = [threading.Thread(target=lambda: out.append(studies.current(Path(tmp), "main"))) for _ in range(2)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            self.assertEqual(n, ["main"])
            self.assertEqual([o["key"] for o in out], ["k1", "k1"])


class Warm(unittest.TestCase):
    def test_warms_the_series_the_page_reads(self):
        seen = []
        with mock.patch.object(studies, "current", lambda state, s="main": seen.append(s) or {}):
            self.assertEqual(studies.StudiesComponent(Path("."), tradier=True).warm(), ["joined"])
            self.assertEqual(studies.StudiesComponent(Path("."), tradier=False).warm(), ["joined-public"])
        self.assertEqual(seen, ["joined", "joined-public"])

    def test_a_failure_is_logged_and_retried_later(self):
        def current(state, s="main"):
            raise RuntimeError("boom")
        with mock.patch.object(studies, "current", current), self.assertLogs("gexpro.studies", "ERROR"):
            self.assertEqual(studies.StudiesComponent(Path("."), tradier=True).warm(), [])

    def test_a_page_gets_the_saved_result_at_once_and_the_check_runs_behind_it(self):
        """24 Dec 2026: after a restart the first visitor waited 15 seconds for the recompute."""
        go, done = threading.Event(), []
        def current(state, s="main"):
            done.append(s)
            go.wait(5)
            return {}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(studies, "current", current):
            c = studies.StudiesComponent(Path(tmp), tradier=True)
            studies.saved_file(Path(tmp), "joined").write_text('{"computed_at": "x"}', encoding="utf-8")
            self.assertEqual(c.answer(), {"computed_at": "x", "checking": True})
            self.assertEqual(c.answer(), {"computed_at": "x", "checking": True})        # still running: not started twice
            go.set()
            for _ in range(100):
                if c._checked is not None:
                    break
                time.sleep(0.02)
            self.assertEqual((c.answer(), done), ({"computed_at": "x"}, ["joined"]))    # checked a moment ago: no new check
            c._checked -= studies.RECHECK_S
            self.assertTrue(c.answer()["checking"])

    def test_the_first_run_ever_is_waited_for(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(studies, "current", lambda state, s="main": {"fresh": s}):
            self.assertEqual(studies.StudiesComponent(Path(tmp), tradier=True).answer(), {"fresh": "joined"})

    def test_a_fetch_that_hangs_ends_and_the_copy_here_is_read(self):
        from gexpro import catchup, reaction_lab
        for part in (reaction_lab, catchup):
            def run(args, **kw):
                if args[1] == "fetch":
                    self.assertEqual(kw["timeout"], 30)
                    raise part.subprocess.TimeoutExpired(args, kw["timeout"])
                return SimpleNamespace(stdout=b"", returncode=0)
            with mock.patch.object(part.subprocess, "run", run):
                self.assertEqual(part.read_branch(), {})

    def test_the_loop_runs_every_warm_interval(self):
        self.assertEqual(studies.WARM_EVERY_S, 300)
        self.assertEqual(studies.FETCH_EVERY_S, 300)


if __name__ == "__main__":
    unittest.main()
