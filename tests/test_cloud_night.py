"""Overnight ES every 30 minutes in the private repo (owner, STOP 1, 14 Dec 2026: "Add ES Tradier every 30 min",
6 PM-9 AM ET), on since 24 Dec 2026. It may never use the free minutes the session's captures need."""
import json
import subprocess
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

from gexpro import cloud_capture as cc
from gexsys import marketcal


def et(y, mo, d, h, mi):
    return datetime(y, mo, d, h, mi, tzinfo=marketcal.NY).astimezone(timezone.utc)


ON = mock.patch.object(cc, "OVERNIGHT_ES", True)


class Night(unittest.TestCase):
    def test_on_and_can_be_switched_off(self):
        self.assertTrue(cc.OVERNIGHT_ES)
        with mock.patch.object(cc, "OVERNIGHT_ES", False):
            self.assertEqual(cc.night_slots(date(2026, 12, 15)), [])
            self.assertFalse(cc.at_night(et(2026, 12, 14, 20, 0)))
            self.assertEqual(cc.next_slot(et(2026, 12, 14, 17, 10)), et(2026, 12, 15, 9, 20))

    def test_the_night_never_takes_the_sessions_minutes(self):
        now = et(2026, 12, 29, 20, 10)                       # two full sessions left in December: 29 captures each
        left = 2 * 29 * cc.DAY_BILLED
        self.assertEqual(sum(len(cc.slots(date(2026, 12, d))) for d in (30, 31)), 58)
        most = cc.MINUTES_FREE - cc.MINUTES_SPARE - left - cc.NIGHT_BILLED
        self.assertTrue(cc.night_affordable(now, most))
        self.assertFalse(cc.night_affordable(now, most + 1))
        # the last evening of the month: tomorrow's sessions bill to January
        self.assertTrue(cc.night_affordable(et(2026, 12, 31, 18, 10), cc.MINUTES_FREE - cc.MINUTES_SPARE - cc.NIGHT_BILLED))
        # past midnight UTC on the 1st the new month's own sessions count: 19 of 29 captures in January 2027
        jan = sum(len(cc.slots(date(2027, 1, d))) for d in range(1, 32))
        self.assertGreater(jan, 500)
        first = cc.MINUTES_FREE - cc.MINUTES_SPARE - cc.NIGHT_BILLED - jan * cc.DAY_BILLED
        self.assertTrue(cc.night_affordable(et(2026, 12, 31, 20, 10), first))
        self.assertFalse(cc.night_affordable(et(2026, 12, 31, 20, 10), first + 1))

    def test_the_chain_passes_the_night_over_without_minutes_or_an_answer(self):
        now, night, seal = et(2026, 12, 15, 8, 40), et(2026, 12, 15, 9, 0), et(2026, 12, 15, 9, 20)

        def refused():
            raise RuntimeError("HTTP 403")

        def hung():
            raise subprocess.TimeoutExpired("gh", 1)
        self.assertEqual(cc.trigger_plan(now, used=lambda: 100), (1200, int(night.timestamp())))
        with self.assertLogs(cc.log, "WARNING"):
            for used in (None, refused, hung, lambda: 1990):
                self.assertEqual(cc.trigger_plan(now, used=used), (2400, int(seal.timestamp())))
        # a day slot is never held back, and asks for no count
        self.assertEqual(cc.trigger_plan(et(2026, 12, 15, 9, 40), used=refused)[1], int(et(2026, 12, 15, 9, 45).timestamp()))

    def test_the_minutes_count_every_run_that_ran_this_month(self):
        def run(day, secs, end="success"):
            return {"createdAt": f"2026-{day}T10:00:00Z", "startedAt": f"2026-{day}T10:00:00Z",
                    "updatedAt": f"2026-{day}T10:{secs // 60:02d}:{secs % 60:02d}Z", "conclusion": end}
        runs = [run("12-15", 74), run("12-15", 12, "failure"), run("12-16", 5, "skipped"), run("11-30", 200), run("12-17", 60)]
        gh = mock.Mock(run=lambda args: json.dumps(runs))
        self.assertEqual(cc.minutes_used(et(2026, 12, 20, 12, 0), gh), 2 + 1 + 1)
        # every start of the busiest month fits in the list, skipped ones too: a short list would count too few minutes
        busiest = max(sum(len(cc.slots(d)) + len(cc.night_slots(d)) for i in range(31) if (d := date(2027, m, 1) + timedelta(days=i)).month == m)
                      for m in range(1, 13))
        self.assertGreater(busiest, 1000)
        self.assertLess(busiest * 1.5, cc.RUNS)

    def test_data_health_says_it_is_on(self):
        import tempfile
        from pathlib import Path
        from tests.test_cloud_capture import FakeGh
        with tempfile.TemporaryDirectory() as tmp:
            cap = cc.CloudCapture(base=Path(tmp), workers=lambda: {}, gh=FakeGh({}))
        cap.started, cap.state = True, {}
        self.assertIn("ES also every 30 minutes overnight (6 PM to 9 AM ET)", cap.sources()[0]["detail"])

    def test_every_30_minutes_from_6_pm_to_9_am_where_es_trades(self):
        with ON:
            s = cc.night_slots(date(2026, 12, 15))                        # Monday night, before Tuesday
            self.assertEqual((s[0], s[-1], len(s)), (et(2026, 12, 14, 18, 0), et(2026, 12, 15, 9, 0), 31))
            self.assertTrue(all(marketcal.session_state(t) == "ETH" for t in s))
            m = cc.night_slots(date(2026, 12, 14))                        # Monday: from Sunday's reopen
            self.assertEqual(m[0], et(2026, 12, 13, 18, 0))
            self.assertEqual(cc.night_slots(date(2026, 12, 19)), [])     # Saturday: no session after Friday night
            t = cc.night_slots(date(2027, 1, 19))                         # Tuesday after Martin Luther King Day
            self.assertEqual(t[0], et(2027, 1, 17, 18, 0))                # from Sunday's reopen, both evenings
            self.assertIn(et(2027, 1, 18, 18, 0), t)
            self.assertTrue(all(not (9 < x.astimezone(marketcal.NY).hour < 18) for x in t))
            self.assertTrue(cc.at_night(et(2027, 1, 17, 21, 0)))          # Sunday evening: the Tuesday session's
            self.assertEqual(cc.next_slot(et(2026, 12, 14, 17, 10)), et(2026, 12, 14, 18, 0))
            self.assertEqual(cc.next_slot(et(2026, 12, 15, 9, 1)), et(2026, 12, 15, 9, 20))     # then the seal

    def test_a_night_capture_asks_es_only_and_a_day_capture_both(self):
        with ON:
            self.assertTrue(cc.at_night(et(2026, 12, 14, 20, 3)))         # the evening (the next day's night)
            self.assertTrue(cc.at_night(et(2026, 12, 15, 4, 31)))         # the morning
            self.assertFalse(cc.at_night(et(2026, 12, 15, 9, 20)))        # the seal: both markets
            self.assertFalse(cc.at_night(et(2026, 12, 15, 11, 0)))
            with mock.patch("gexsys.providers.tradier.cloud_capture_here", return_value=True), \
                    mock.patch("gexsys.pipeline.run_once", side_effect=RuntimeError("no call in a test")):
                import tempfile
                with tempfile.TemporaryDirectory() as tmp:
                    rep = cc.capture(tmp, now=et(2026, 12, 15, 4, 31))
            self.assertEqual(list(rep["markets"]), ["ES"])


if __name__ == "__main__":
    unittest.main()
