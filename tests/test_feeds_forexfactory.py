"""ForexFactory calendar: normalization, caching, keeping the last copy when the feed fails, and the week a copy is for."""
import http.client
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path

from datetime import date, datetime, timedelta, timezone

from feeds.forexfactory import MOST, Calendar, keep_copy, normalize_events, week_end

SAMPLE = [
    {"title": "CPI m/m", "country": "USD", "date": "2026-10-22T08:30:00-04:00", "impact": "High", "forecast": "0.3%", "previous": "0.4%"},
    {"title": "IMF Meetings", "country": "All", "date": "2026-10-18T10:15:00-04:00", "impact": "Low", "forecast": "", "previous": ""},
    {"title": "Bad date", "country": "USD", "date": "soon", "impact": "High"},
    {"title": "No tz", "country": "USD", "date": "2026-10-22T08:30:00", "impact": "High"},
    {"title": "Bank Holiday", "country": "JPY", "date": "2026-10-20T00:00:00-04:00", "impact": "Holiday"},
]


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestNews(unittest.TestCase):
    def test_normalize(self):
        ev = normalize_events(SAMPLE)
        self.assertEqual([e["title"] for e in ev], ["IMF Meetings", "Bank Holiday", "CPI m/m"])   # sorted, bad rows dropped
        cpi = ev[-1]
        self.assertEqual((cpi["impact"], cpi["country"], cpi["forecast"]), ("High", "USD", "0.3%"))
        self.assertEqual(cpi["time"], "2026-10-22T12:30:00+00:00")                               # ET -> UTC
        self.assertEqual(normalize_events({"not": "a list"}), [])

    def test_one_that_cannot_be_read_takes_no_other_along(self):
        odd = [None, 5, "x", ["date"], {}, {"date": None}, {"date": "9999-12-31T23:59:00-05:00"}, {"date": "0001-01-01T00:00:00+14:00"}, {"date": "0001-01-01T00:00:00+00:00"}, {"date": {"a": 1}}]
        self.assertEqual(normalize_events(odd + SAMPLE), normalize_events(SAMPLE))

    def test_no_more_than_a_week_can_hold(self):
        long = dict(SAMPLE[0], title="t" * 5_000, country="c" * 5_000, forecast="f" * 5_000, previous="p" * 5_000)
        ev = normalize_events([long] * 2_000)
        self.assertEqual((len(ev), {len(ev[0][k]) for k in ("title", "country", "forecast", "previous")}), (500, {200}))

    def test_cache_ttl_and_failure_keeps_last_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls, t = [], [1000.0]

            def opener(req, timeout=None):
                calls.append(req.full_url)
                if len(calls) == 2:
                    raise urllib.error.URLError("HTTP 429")
                return _Resp(json.dumps(SAMPLE).encode())
            cal = Calendar(ttl_s=1800, opener=opener, clock=lambda: t[0], cache_path=Path(tmp) / "c.json")
            self.assertEqual(len(cal.get()["events"]), 3)
            cal.get()
            self.assertEqual(len(calls), 1)                       # cached within the TTL
            t[0] += 1801
            d = cal.get()                                         # refresh fails -> last copy + note
            self.assertEqual(len(d["events"]), 3)
            self.assertIn("failed", d["error"])
            self.assertIn("ForexFactory", d["source"])
            again = Calendar(opener=opener, clock=lambda: t[0], cache_path=Path(tmp) / "c.json")   # restart: disk copy
            self.assertEqual(len(again._data["events"]), 3)


class TestTheWeek(unittest.TestCase):
    """SAMPLE's last event is on Thursday, 22 Oct 2026, so its week ends with Saturday the 24th in New York."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.file, self.calls, self.says = Path(d.name) / "c.json", 0, json.dumps(SAMPLE).encode()
        self.now = datetime(2026, 10, 22, 13, tzinfo=timezone.utc)
        self.cal = self.made()
        self.assertEqual(len(self.cal.get()["events"]), 3)

    def made(self):
        return Calendar(opener=self.open, clock=lambda: self.now.timestamp(), cache_path=self.file)

    def open(self, req, timeout=None):
        self.calls += 1
        if isinstance(self.says, Exception):
            raise self.says
        return _Resp(self.says)

    def later(self, **k):
        self.now += timedelta(**k)
        return self.cal.get()

    def test_a_copy_whose_week_is_over_is_not_this_weeks_calendar(self):
        self.says, self.now = urllib.error.URLError("HTTP 429"), datetime(2026, 10, 25, 3, 59, tzinfo=timezone.utc)
        d = self.later()                                          # Saturday, 11:59 PM in New York
        self.assertEqual((len(d["events"]), bool(d["fetched_at"]), "showing the copy from" in d["error"]), (3, True, True))
        for cal in (self.cal, self.made()):                       # the second: as after a restart
            self.now = datetime(2026, 10, 25, 4, 0, tzinfo=timezone.utc)
            for d in (cal.get(), cal.peek()):                     # peek: what Data health and the Fed's speakers read
                self.assertEqual((d["events"], d["fetched_at"]), ([], None))
                self.assertRegex(d["error"], r"^the last copy is of the week that ended on Saturday, October 24; latest refresh failed \(.*HTTP 429")
            self.assertIsNone(keep_copy(cal.get(), self.file.parent / "calendar", self.now))

    def test_with_none_of_this_week_in_hand_it_asks_again_after_five_minutes(self):
        new = json.dumps([dict(SAMPLE[0], date="2026-10-28T08:30:00-04:00")]).encode()
        self.says = urllib.error.URLError("HTTP 429")
        self.assertEqual((len(self.later(minutes=31)["events"]), self.calls), (3, 2))
        self.assertEqual((len(self.later(minutes=29)["events"]), self.calls), (3, 2))      # this week's is in hand: every half hour
        self.now = datetime(2026, 10, 26, 12, 20, tzinfo=timezone.utc)
        for n, says in enumerate((self.says, b"null", b"[]", b"<html>", b"[" * 100_000, http.client.IncompleteRead(b""), json.dumps(SAMPLE).encode(), b" " * (MOST + 1)), 3):
            self.says = says
            self.assertEqual((self.later(minutes=5)["events"], self.calls), ([], n), str(says)[:40])
            self.assertTrue(self.cal.peek()["error"])
            self.assertEqual((self.later(seconds=299)["events"], self.calls), ([], n))
            self.now -= timedelta(seconds=299)
        self.says = new
        d = self.later(minutes=5)
        self.assertEqual(([e["title"] for e in d["events"]], bool(d["fetched_at"]), d.get("error")), (["CPI m/m"], True, None))
        self.later(minutes=29)
        self.assertEqual(self.calls, 11)

    def test_one_that_never_loaded_is_asked_for_as_often(self):
        self.file.unlink()
        self.says, self.cal = b"[]", self.made()
        self.assertEqual(self.cal.get()["error"], "calendar unavailable (no usable events in the answer)")
        self.assertEqual((self.later(seconds=299)["fetched_at"], self.calls, self.later(seconds=1)["events"], self.calls), (None, 2, [], 3))

    def test_an_event_dated_far_away_does_not_make_a_week_longer_or_shorter(self):
        for far in ("2099-10-22T08:30:00-04:00", "1999-10-22T08:30:00-04:00", "9999-12-31T08:30:00-05:00"):
            self.says = json.dumps([dict(SAMPLE[0], date=far), *SAMPLE]).encode()
            self.now = datetime(2026, 10, 24, 12, tzinfo=timezone.utc)
            self.cal = self.made()
            self.assertEqual((len(self.cal.get()["events"]), self.later(days=1)["events"]), (4, []), far)

    def test_an_event_dated_into_another_week_does_not_move_the_end_of_its_own(self):
        sunday, at = date(2026, 10, 18), lambda d: {"time": f"{d}T14:30:00+00:00"}
        week = [at(sunday + timedelta(days=k)) for k in (0, 1, 2, 3, 3, 4, 5)]
        for k in range(-9, 16):
            self.assertEqual(week_end([*week, at(sunday + timedelta(days=k))]), date(2026, 10, 24), k)

    def test_the_week_ends_on_saturday_whatever_days_its_events_are_on(self):
        for sunday in (date(2026, 11, 22), date(2026, 12, 20), date(2026, 12, 27)):       # Thanksgiving, Christmas, New Year
            for days in ((0,), (6,), (0, 6), (0, 0, 0, 1), (1, 1, 2, 3, 3), (0, 1, 2, 3, 4, 5, 6)):
                events = [{"time": f"{sunday + timedelta(days=k)}T23:00:00-05:00"} for k in days]
                self.assertEqual(week_end(events), sunday + timedelta(days=6), (sunday, days))

    def test_a_saved_copy_that_cannot_be_read_is_none(self):
        for text in ("[]", "null", "{}", '{"events": []}', '{"events": [{}]}', '{"events": [5]}', "{"):
            self.file.write_text(text, encoding="utf-8")
            self.assertIsNone(self.made().peek(), text)


class TestKeepCopy(unittest.TestCase):
    def test_saved_once_under_its_fetch_time_and_old_days_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            folder, now = Path(d), datetime(2026, 11, 19, 14, 0, tzinfo=timezone.utc)
            data = {"fetched_at": "2026-11-19T13:05:01.5+00:00", "events": [{"title": "CPI m/m"}], "source": "x"}
            f = keep_copy(data, folder, now)
            self.assertEqual(f.relative_to(folder).as_posix(), "20261119/130501_500000.json")
            self.assertEqual(json.loads(f.read_text()), {"fetched_at": data["fetched_at"], "events": data["events"]})
            self.assertEqual(keep_copy(data, folder, now), f)
            old = keep_copy({"fetched_at": (now - timedelta(days=9)).isoformat(), "events": [{}]}, folder, now - timedelta(days=9))
            self.assertTrue(old.exists())
            keep_copy(data, folder, now)
            self.assertFalse(old.parent.exists())
            self.assertIsNone(keep_copy({"fetched_at": None, "events": []}, folder, now))


if __name__ == "__main__":
    unittest.main()
