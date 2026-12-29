"""gexsys/helper.py: long calculations in a process of their own. Same answers, and nothing is lost when that process fails."""
import os
import subprocess
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

from gexsys import helper


def dies_elsewhere(app: int) -> str:
    if os.getpid() != app:
        os._exit(1)
    return "done here"


class HelperProcess(unittest.TestCase):
    def setUp(self):
        self.h = helper.Helper()
        self.addCleanup(self.h.close)

    def test_the_answer_comes_from_one_other_process_and_its_errors_come_back(self):
        pid = self.h.call("os:getpid")
        self.assertNotEqual(pid, os.getpid())
        t = datetime(2026, 12, 26, tzinfo=timezone.utc)
        self.assertEqual(self.h.call("builtins:max", [t, t.replace(year=2025)]), t)
        self.assertIsNone(self.h.call("builtins:print", "a stray print never ends up in an answer"))
        with self.assertRaisesRegex(RuntimeError, "(?s)builtins:int: .*invalid literal"):
            self.h.call("builtins:int", "x")
        self.assertEqual(self.h.call("os:getpid"), pid)                 # still the same one: what its modules keep stays

    def test_a_process_that_dies_is_replaced_and_its_work_done_here(self):
        pid = self.h.call("os:getpid")
        self.h._p.kill()
        self.h._p.wait()
        self.assertNotIn(self.h.call("os:getpid"), (pid, os.getpid()))  # gone between two calls: a new one
        with self.assertLogs("gexsys.helper", "WARNING") as log:        # gone in the middle of one
            self.assertEqual(self.h.call("tests.test_helper:dies_elsewhere", os.getpid()), "done here")
        self.assertIn("done in the app's", log.output[0])
        self.assertNotEqual(self.h.call("os:getpid"), os.getpid())

    def test_no_process_and_arguments_it_cannot_be_sent(self):
        with mock.patch.object(helper.subprocess, "Popen", side_effect=OSError("no memory")), self.assertLogs("gexsys.helper", "WARNING"):
            self.assertEqual(self.h.call("builtins:len", "abc"), 3)
        with self.assertLogs("gexsys.helper", "WARNING"):
            self.assertEqual(self.h.call("builtins:len", [lambda: None]), 1)
        self.assertEqual(self.h.call("builtins:len", "abcd"), 4)

    def test_one_that_never_answers_is_ended_and_its_caller_is_told(self):
        # once() read the answer without a limit: a helper that hung stopped its caller's thread for good
        pid, p = self.h.call("os:getpid"), self.h._p
        with mock.patch.object(helper, "LIMIT_S", 1.0), mock.patch.object(helper, "here") as own:
            t = time.monotonic()
            with self.assertRaisesRegex(TimeoutError, "time:sleep: no answer within"):
                self.h.call("time:sleep", 60)
            self.assertLess(time.monotonic() - t, 30)
            with self.assertRaises(TimeoutError):
                helper.once("time:sleep", 60)
        own.assert_not_called()                                         # not tried again in the app, where it would hang as well
        self.assertIsNotNone(p.poll())
        self.assertNotIn(self.h.call("os:getpid"), (pid, os.getpid()))

    def test_once_leaves_no_process(self):
        with mock.patch.object(helper.Helper, "close", autospec=True, side_effect=helper.Helper.close) as closed:
            self.assertNotEqual(helper.once("os:getpid"), os.getpid())
            with self.assertRaises(RuntimeError):
                helper.once("builtins:int", "x")
        self.assertEqual(closed.call_count, 2)
        self.assertEqual([c.args[0]._p for c in closed.call_args_list], [None, None])

    def test_it_ends_when_the_app_does(self):
        self.h.call("os:getpid")
        p = self.h._p
        p.stdin.close()                                                 # what Windows does with a program that ended
        self.assertEqual(p.wait(timeout=20), 0)
        self.assertIsInstance(p, subprocess.Popen)


if __name__ == "__main__":
    unittest.main()
