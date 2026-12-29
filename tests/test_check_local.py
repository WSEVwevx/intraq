"""tools/check.py --local: every part stays off the hosts START.bat switches off on this computer."""
import importlib.util
import inspect
import io
import re
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_tool", ROOT / "tools/check.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


class Local(unittest.TestCase):
    def test_adds_the_local_hosts_once_and_keeps_others(self):
        self.assertEqual(check.local_env({})["GEX_OFF_HOSTS"], "api.nasdaq.com,cboe.com")
        self.assertEqual(check.local_env({"GEX_OFF_HOSTS": "x.org"})["GEX_OFF_HOSTS"], "x.org,api.nasdaq.com,cboe.com")
        self.assertEqual(check.local_env({"GEX_OFF_HOSTS": "api.nasdaq.com,cboe.com"})["GEX_OFF_HOSTS"], "api.nasdaq.com,cboe.com")

    def test_the_same_hosts_as_start_bat(self):
        bat = (ROOT / "START.bat").read_text(encoding="utf-8")
        self.assertIn(f'set "GEX_OFF_HOSTS={",".join(check.LOCAL_OFF)}"', bat)


class Options(unittest.TestCase):
    """26 Dec 2026: `check.py --help` started the whole run, the live parts too."""

    def main(self, *args):
        out = io.StringIO()
        with mock.patch.object(check.sys, "argv", ["check.py", *args]), mock.patch.object(check, "run", side_effect=AssertionError("a step ran")), \
             mock.patch.object(check.sys, "stdout", out):
            out.reconfigure = lambda **k: None
            return check.main(), out.getvalue()

    def test_help_prints_the_steps_and_runs_nothing(self):
        for flag in ("--help", "-h"):
            code, text = self.main(flag)
            self.assertEqual((code, "--only=a,b runs only the named steps" in text), (0, True))

    def test_the_help_names_every_step(self):
        # "lint" stood there for two steps, alpha and livevol were missing: --only= refused the one and nobody knew the others (29 Dec 2026)
        steps = re.findall(r'[\[ ]\("([a-z][a-z-]*)", ', inspect.getsource(check.main))
        self.assertGreater(len(steps), 25)
        self.assertEqual(sorted(re.findall(r"^  ([a-z-]+) ", check.__doc__, re.M)), sorted(steps))

    def test_a_mistyped_option_runs_nothing(self):
        code, text = self.main("--onyl=math")
        self.assertEqual((code, text.strip()), (1, "FAILED: no such option: --onyl=math (--help lists them)"))


class FuturesHours(unittest.TestCase):
    """Defect 26: the site step's own weekday rule called the day after Thanksgiving open at 14:00 (Globex closed at
    13:15 ET), so a slow build then failed against the 30-minute bar. It now asks the market calendar."""

    def test_from_the_market_calendar(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        ny = ZoneInfo("America/New_York")
        at = lambda *t: datetime(*t, tzinfo=ny)
        self.assertFalse(check.futures_open(at(2026, 11, 27, 14, 0)))       # early close day, after Globex closed
        self.assertFalse(check.futures_open(at(2026, 11, 28, 12, 0)))       # Saturday
        self.assertFalse(check.futures_open(at(2026, 12, 4, 17, 30)))       # Friday after 17:00
        self.assertTrue(check.futures_open(at(2026, 11, 29, 19, 0)))        # Sunday evening
        self.assertTrue(check.futures_open(at(2026, 12, 2, 10, 0)))         # in session


class Paste(unittest.TestCase):
    """The site step's paste rule. Since 2 Dec 2026 an estimate is pasted like any calculation, so an old paste fails
    whatever the source (the hold of 1 Dec 2026 is gone)."""

    def test_an_old_paste_fails_even_for_an_estimate(self):
        from datetime import datetime, timezone
        now = datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)
        old = {"slot_et": "2026-11-19 16:30", "published_at": "2026-11-19T21:30:00+00:00"}
        w = lambda backup, pub: {"market": "NQ", "published": pub, "result": {"summary": {"backup": backup}}}
        ok, line = check.paste_line(w("OCC open interest + VIX-family vols: an estimate", old), now)
        self.assertFalse(ok)
        self.assertNotIn("on hold", line)
        self.assertFalse(check.paste_line(w(None, old), now)[0])                     # real levels: 12 days old fails
        self.assertFalse(check.paste_line(w(None, None), now)[0])                    # never published fails
        fresh = {"slot_et": "2026-12-02 09:30", "published_at": "2026-12-02T14:30:00+00:00"}
        self.assertTrue(check.paste_line(w(None, fresh), now)[0])
        self.assertTrue(check.paste_line(w("an estimate", fresh), now)[0])


if __name__ == "__main__":
    unittest.main()
