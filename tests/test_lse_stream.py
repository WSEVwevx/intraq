"""LSE's live stream (gexsys/providers/lse_stream.py) on fake sockets: no test reaches the network, and no LSE value
sits in the repo (the ticks are synthetic, shaped like the 2026-12-01 probe's)."""
import gzip
import itertools
import json
import os
import struct
import tempfile
import threading
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from gexsys import marketcal
from gexsys.providers import lse_stream as LS

UTC = timezone.utc
KEY = "synthetic-key-123"
IN = datetime(2026, 12, 1, 19, 30, tzinfo=UTC)            # Tuesday 14:30 ET


def tick(sym="SPXW261201C07410000", ts="2026-12-01T19:29:59+00:00", iv=0.15, price=3.2):
    return {"type": "tick", "symbol": sym, "ts": ts, "price": price, "bid": None, "ask": None, "volume": 3,
            "underlying_price": 7405.8, "iv": iv, "delta": 0.37, "gamma": 0.03, "theta": -48.1, "vega": 0.33}


class FakeWs:
    """Answers recv() from a script; records what was sent; `received` grows as LSE's byte count would."""

    def __init__(self, script, clock=None, step=0.0):
        self.script, self.sent, self.closed, self.received = list(script), [], False, 0
        self.clock, self.step = clock, step

    def send(self, text):
        self.sent.append(json.loads(text))

    def recv(self):
        if self.clock:
            self.clock.t += self.step
        if not self.script:
            raise LS.Closed("connection closed")
        m = self.script.pop(0)
        if m is None:
            return None
        raw = json.dumps(m)
        self.received += len(raw) + 4
        return raw

    def close(self):
        self.closed = True


class Clock:
    def __init__(self, at):
        self.t = at.timestamp()

    def __call__(self):
        return self.t


def stream(tmp, at=IN, script=(), key=KEY, step=0.0):
    clk = Clock(at)
    ws = FakeWs(script, clk, step)
    s = LS.LiveStream(key=lambda: key, cache=Path(tmp), connect=lambda: ws, clock=clk, sleep=lambda s: None)
    return s, ws, clk


class Protocol(unittest.TestCase):
    def test_auth_then_six_option_roots_and_ticks_kept_newest_per_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            s, ws, _ = stream(tmp, script=[{"type": "welcome"}, {"type": "authenticated", "tier": "registered",
                                                                    "max_subscriptions": 16},
                                           tick(ts="2026-12-01T19:29:50+00:00", price=3.0),
                                           tick(ts="2026-12-01T19:29:59+00:00", price=3.2),
                                           tick(ts="2026-12-01T19:29:55+00:00", price=3.1),     # late, older trade
                                           tick(sym="NDXP261202P27000000")])
            with self.assertRaises(LS.Closed):
                s.session(IN + timedelta(hours=1))
            self.assertEqual(ws.sent[0], {"action": "auth", "api_key": KEY})
            self.assertEqual(ws.sent[1:7], [{"action": "subscribe_options", "underlying": r} for r in LS.ROOTS])
            self.assertEqual(ws.sent[7:], [{"action": "subscribe", "symbol": s} for s in ("NASDAQ100.F", "SP500.F")])
            self.assertLessEqual(len(ws.sent) - 1, 16)
            ticks, st = s.latest()
            self.assertEqual(ticks["SPXW261201C07410000"]["price"], 3.2)
            self.assertEqual(len(ticks), 2)
            self.assertTrue(st["live"])
            self.assertEqual(st["per_minute"], 4)
            self.assertTrue(ws.closed)

    def test_the_key_is_never_in_state_health_or_saved_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            s, _, _ = stream(tmp, script=[{"type": "authenticated"}, tick(),
                                          {"type": "error", "code": "SOMETHING", "message": "bad"}])
            with self.assertRaises(LS.Closed):
                s.session(IN + timedelta(hours=1))
            blob = json.dumps([s.latest()[1], s.health_row()], default=str) + "".join(
                p.read_text(encoding="utf-8") for p in Path(tmp).iterdir())
            self.assertNotIn(KEY, blob)

    def test_a_new_day_starts_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            s, _, clk = stream(tmp, script=[{"type": "authenticated"}, tick()])
            with self.assertRaises(LS.Closed):
                s.session(IN + timedelta(hours=1))
            clk.t = (IN + timedelta(days=1)).timestamp()
            self.assertEqual(s.latest()[0], {})


class Refusals(unittest.TestCase):
    def run_error(self, code, authed=True):
        with tempfile.TemporaryDirectory() as tmp:
            s, ws, _ = stream(tmp, script=([{"type": "authenticated"}] if authed else [])
                              + [{"type": "error", "code": code, "message": "refused"}])
            wait = s.session(IN + timedelta(hours=1))
            return s, wait, ws

    def test_quota_and_bad_keys_stop_for_the_day(self):
        for code in ("QUOTA_EXCEEDED", "INVALID_KEY", "MISSING_KEY"):
            s, wait, ws = self.run_error(code)
            self.assertEqual(s.stopped_for_day, date(2026, 12, 1), code)
            self.assertIn(code, s.latest()[1]["reason"])
            self.assertTrue(ws.closed)

    def test_limits_wait_ten_minutes(self):
        for code in ("LIMIT_REACHED", "TOO_MANY_CONNECTIONS"):
            s, wait, _ = self.run_error(code)
            self.assertEqual(wait, 600.0, code)
            self.assertIsNone(s.stopped_for_day)
            self.assertFalse(s.latest()[1]["live"])

    def test_an_error_before_authenticating_waits_five_minutes(self):
        s, wait, _ = self.run_error("WHATEVER", authed=False)
        self.assertEqual(wait, 300.0)

    def test_no_key_means_no_connection(self):
        with tempfile.TemporaryDirectory() as tmp:
            s, ws, _ = stream(tmp, key=None, script=[{"type": "authenticated"}])
            s.session(IN + timedelta(hours=1))
            self.assertEqual(ws.sent, [])
            self.assertIn("no LSE key", s.latest()[1]["reason"])

    def test_drops_reconnect_with_growing_backoff_and_never_spin(self):
        with tempfile.TemporaryDirectory() as tmp:
            waits, n = [], [0]
            clk = Clock(IN)

            def connect():
                n[0] += 1
                if n[0] > 4:
                    s.stop()
                raise OSError("network down")
            s = LS.LiveStream(key=lambda: KEY, cache=Path(tmp), connect=connect, clock=clk, sleep=waits.append)
            s.run()
            self.assertEqual(waits[:4], [5.0, 10.0, 20.0, 40.0])
            self.assertIn("connection lost", s.latest()[1]["reason"])


class Window(unittest.TestCase):
    def test_streams_from_five_before_the_open_to_five_after_the_close(self):
        s = LS.LiveStream(key=lambda: KEY, cache=Path("."), connect=None)
        w = s.window(IN)
        self.assertEqual(w, (marketcal.rth_open_dt(date(2026, 12, 1)) - timedelta(minutes=5),
                             marketcal.rth_close_dt(date(2026, 12, 1)) + timedelta(minutes=5)))
        self.assertIsNone(s.window(datetime(2026, 11, 26, 18, 0, tzinfo=UTC)))          # Thanksgiving
        early = s.window(datetime(2026, 11, 27, 16, 0, tzinfo=UTC))
        self.assertEqual(early[1].astimezone(marketcal.NY).strftime("%H:%M"), "13:05")  # early close

    def test_outside_the_window_it_never_connects(self):
        with tempfile.TemporaryDirectory() as tmp:
            sleeps = []
            clk = Clock(datetime(2026, 12, 1, 22, 0, tzinfo=UTC))                      # 17:00 ET
            s = LS.LiveStream(key=lambda: KEY, cache=Path(tmp), connect=lambda: self.fail("connected"), clock=clk,
                              sleep=lambda x: (sleeps.append(x), s.stop()))
            s.run()
            self.assertEqual(sleeps, [60])
            self.assertIn("outside the session", s.latest()[1]["reason"])

    def test_the_session_ends_at_the_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            s, ws, _ = stream(tmp, script=[{"type": "authenticated"}] + [tick()] * 5, step=60.0)
            self.assertEqual(s.session(IN + timedelta(minutes=2)), 0.0)
            self.assertTrue(ws.closed)
            self.assertIn("session is over", s.latest()[1]["reason"])

    def test_health_says_down_in_the_session_and_waiting_outside(self):
        with tempfile.TemporaryDirectory() as tmp:
            s, _, clk = stream(tmp)
            row = s.health_row()
            self.assertTrue(row["error"])
            self.assertEqual(row["name"], "Live option vol (LSE stream)")
            clk.t = datetime(2026, 12, 1, 23, 0, tzinfo=UTC).timestamp()
            row = s.health_row()
            self.assertIsNone(row["error"])
            self.assertIn("session only", row["detail"])

    def test_no_tick_for_five_minutes_is_down(self):
        with tempfile.TemporaryDirectory() as tmp:
            s, _, clk = stream(tmp, script=[{"type": "authenticated"}, tick()])
            with self.assertRaises(LS.Closed):
                s.session(IN + timedelta(hours=1))
            s.connected_since = IN
            self.assertTrue(s.latest()[1]["live"])
            clk.t += 5 * 60 + 1
            st = s.latest()[1]
            self.assertFalse(st["live"])


def future(t, price, sym="NASDAQ100.F", size=1):
    """A futures trade as LSE sent them on 28 Dec 2026, its price made up."""
    return {"type": "tick", "symbol": sym, "ts": t.isoformat(), "price": price, "bid": price, "ask": price + .25, "volume": size}


class Feed:
    """A socket that says each (moment, message) when its time comes, answers pings, and is silent between: recv() waits up to 10 s, as the real one."""
    def __init__(self, clock, script=(), dead=None):
        self.clock, self.script, self.dead, self.sent, self.closed, self.received, self.due = clock, list(script), dead, [], False, 0, []

    def send(self, text):
        self.sent.append((self.clock.t, json.loads(text)))
        if self.sent[-1][1]["action"] in ("auth", "ping"):
            self.due.append({"type": "authenticated"} if self.sent[-1][1]["action"] == "auth" else {"type": "pong"})

    def recv(self):
        if self.dead and self.clock.t >= self.dead.timestamp():
            self.clock.t += 10
            return None
        if self.due:
            return json.dumps(self.due.pop(0))
        at = self.script[0][0].timestamp() if self.script else self.clock.t + 1e9
        if at > self.clock.t + 10:
            self.clock.t += 10
            return None
        self.clock.t = max(self.clock.t, at)
        return json.dumps(self.script.pop(0)[1])

    def close(self):
        self.closed = True

    def said(self, action):
        return [(datetime.fromtimestamp(t, marketcal.NY).strftime("%H:%M:%S"), m.get("underlying") or m.get("symbol")) for t, m in self.sent if m["action"] == action]


class Futures(unittest.TestCase):
    """28 Dec 2026, the owner: "as accurate as possible to real live nq futures chart". LSE streams NQ and ES all night too."""
    D = date(2026, 12, 28)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def at(self, clock, day=None):
        return datetime.combine(day or self.D, datetime.strptime(clock, "%H:%M:%S").time(), marketcal.NY)

    def make(self, start, script=(), dead=None):
        clk = Clock(self.at(start) if isinstance(start, str) else start)
        feeds = []

        def connect():
            feeds.append(Feed(clk, script if not feeds else (), dead if not feeds else None))
            return feeds[-1]

        def sleep(s):
            clk.t += s
        return LS.LiveStream(key=lambda: KEY, cache=self.tmp, connect=connect, clock=clk, sleep=sleep), feeds, clk

    def bars(self, s, m="NQ"):
        return [(datetime.fromtimestamp(b[0], marketcal.NY).strftime("%H:%M"), *b[1:6]) for b in s.futures(m)["bars"]]

    def test_the_futures_stream_from_the_evening_open_to_the_next_close(self):
        for now, until in (("2026-12-27 17:59:00", None), ("2026-12-27 18:00:00", "2026-12-28 17:00:00"), ("2026-12-28 16:59:59", "2026-12-28 17:00:00"),
                           ("2026-12-28 17:00:00", None), ("2026-12-24 12:00:00", "2026-12-24 13:15:00"), ("2026-12-25 12:00:00", None), ("2026-12-26 12:00:00", None)):
            got = LS.LiveStream.until(datetime.fromisoformat(now).replace(tzinfo=marketcal.NY).astimezone(UTC))
            self.assertEqual(got and got.astimezone(marketcal.NY).strftime("%Y-%m-%d %H:%M:%S"), until, now)

    def test_a_minutes_candle_from_its_trades_by_their_own_time(self):
        T = [("09:59:50", 100.0), ("10:00:00.000100", 100.5), ("10:00:20", 102.0), ("10:00:40", 99.25), ("10:00:59.999", 101.0), ("10:01:00.5", 101.25), ("10:00:59.998", 101.75), ("10:01:30", 101.5)]
        of = lambda x: datetime.combine(self.D, datetime.strptime(x, "%H:%M:%S.%f" if "." in x else "%H:%M:%S").time(), marketcal.NY)
        s, feeds, clk = self.make("09:58:10", [(max(of(t) for t, _ in T[:i + 1]), future(of(t), p)) for i, (t, p) in enumerate(T)] + [(of("10:02:10"), future(of("10:02:10"), 7000.0, "SP500.F"))])
        s.session(self.at("10:03:00"))
        self.assertEqual(self.bars(s), [("09:59", 100.0, 100.0, 100.0, 100.0, True), ("10:00", 100.5, 102.0, 99.25, 101.0, True), ("10:01", 101.25, 101.5, 101.25, 101.5, True)])
        self.assertEqual(s.futures("NQ")["last"], (self.at("10:01:30").timestamp(), 101.5))
        self.assertEqual([b[4] for b in self.bars(s, "ES")], [7000.0])
        self.assertEqual(s.futures("NQ")["trades"], 5)

    def test_the_option_chains_join_and_leave_the_nights_connection(self):
        s, feeds, clk = self.make("09:20:00", [(self.at("09:26:00"), dict(tick(sym="SPXW261228C07410000", ts=self.at("09:26:00").isoformat())))])
        s.session(self.at("16:10:00"))
        self.assertEqual(len(feeds), 1)
        joined, left = feeds[0].said("subscribe_options"), feeds[0].said("unsubscribe_options")
        self.assertEqual([r for _, r in joined], list(LS.ROOTS))
        self.assertEqual([r for _, r in left], list(LS.ROOTS))
        self.assertLessEqual("09:25:00", joined[0][0]); self.assertLess(joined[0][0], "09:25:15")
        self.assertLessEqual("16:05:00", left[0][0]); self.assertLess(left[0][0], "16:05:15")
        self.assertEqual(feeds[0].said("subscribe"), [("09:20:00", "NASDAQ100.F"), ("09:20:00", "SP500.F")])
        self.assertIn("SPXW261228C07410000", s.latest()[0])
        self.assertEqual(s.futures("NQ")["bars"], [])                                       # an option's trade is never the futures'
        self.assertTrue(list((self.tmp / "stream" / "2026-12-28").glob("*.json.gz")))

    def test_at_night_the_options_are_outside_their_session_and_say_so(self):
        s, feeds, clk = self.make("02:00:00", [(self.at("02:00:05"), future(self.at("02:00:05"), 100.0))])
        s.session(self.at("02:01:00"))
        self.assertEqual(feeds[0].said("subscribe_options"), [])
        s2, feeds, clk = self.make("02:00:00")
        s2._in, s2._chains = True, False
        s2._join_or_leave(Feed(clk), s2.now())
        self.assertIn("outside the session", s2.latest()[1]["reason"])
        self.assertIsNone(s2.health_row()["error"])

    def test_a_silent_connection_is_dead_and_made_anew(self):
        T = self.at
        s, feeds, clk = self.make("02:00:10", [(T("02:01:05"), future(T("02:01:05"), 100.0)), (T("02:02:05"), future(T("02:02:05"), 101.0))], dead=T("02:02:20"))
        s._turn(5.0)
        self.assertIn("nothing heard for 60 s", s.reason)
        self.assertIsNone(s.futures("NQ")["since"])
        self.assertIn("nothing heard", s.futures("NQ")["why"])
        self.assertLess(clk.t, T("02:03:45").timestamp())                                      # 60 s of silence and the 5 s wait
        self.assertEqual([(b[0], b[5]) for b in self.bars(s)], [("02:01", True), ("02:02", False)])     # 2:02 is not whole

    def test_after_a_restart_the_futures_day_is_read_back(self):
        T = self.at
        s, _, clk = self.make("02:00:30", [(T("02:01:05"), future(T("02:01:05"), 100.0)), (T("02:01:50"), future(T("02:01:50"), 102.5)), (T("02:02:20"), future(T("02:02:20"), 101.0)),
                                           (T("02:03:20"), future(T("02:03:20"), 102.0))])
        s.session(T("02:03:50"))
        s._futures_off()
        new, feeds, clk = self.make("02:05:10", [(T("02:05:11"), future(T("02:05:09"), 102.5)), (T("02:06:01"), future(T("02:06:01"), 104.0))])
        self.assertEqual(new.reseed_futures(new.now()), 4)
        self.assertEqual(self.bars(new), [("02:01", 100.0, 102.5, 100.0, 102.5, True), ("02:02", 101.0, 101.0, 101.0, 101.0, True), ("02:03", 102.0, 102.0, 102.0, 102.0, False)])
        new.session(T("02:07:10"))
        self.assertEqual([(b[0], b[4], b[5]) for b in self.bars(new)][3:], [("02:05", 102.5, False), ("02:06", 104.0, True)])
        late = self.make("04:30:00", [(T("04:30:20"), future(T("04:30:20"), 105.0))])[0]
        self.assertEqual(late.reseed_futures(T("04:30:00")), 6)
        self.assertEqual([b[0] for b in self.bars(late)], ["02:01", "02:02", "02:03", "02:05", "02:06"])      # the newest there is, and two hours before it
        late.session(T("04:31:10"))
        self.assertEqual([b[0] for b in self.bars(late)], ["04:30"])
        self.assertEqual([(b[1], b[5]) for b in late.minutes("NQ", T("02:03:00").timestamp())], [(102.0, False), (102.5, False), (104.0, False), (105.0, False)])
        evening = datetime(2026, 12, 28, 21, 0, tzinfo=marketcal.NY)                              # the next futures day has begun: not read
        again = self.make(evening)[0]
        self.assertEqual(again.reseed_futures(evening), 0)
        # but asked for by its time, out of the files: with the contracts heard, whole only where the stream stood all through
        got = [(datetime.fromtimestamp(b[0], marketcal.NY).strftime("%H:%M"), *b[4:]) for b in again.saved("NQ", T("02:01:00").timestamp(), T("02:06:00").timestamp())]
        self.assertEqual(got, [("02:01", 102.5, True, 2), ("02:02", 101.0, True, 1), ("02:03", 102.0, False, 1), ("02:05", 102.5, False, 1), ("02:06", 104.0, False, 1)])      # the last file was saved in 2:06
        self.assertEqual(again.saved("NQ", T("02:02:00").timestamp(), T("02:02:59").timestamp())[0][4], 101.0)
        self.assertEqual(again.minutes("NQ", 0), [])                                              # the memory is as it was
        for f in (self.tmp / "futures" / "2026-12-28").glob("*.gz"):
            f.write_bytes(f.read_bytes()[:-9])                                                 # cut off: skipped, no error
        self.assertEqual(self.make("02:05:10")[0].reseed_futures(T("02:05:10")), 0)

    def test_a_minute_that_lost_its_end_is_not_whole_though_this_pcs_clock_is_ahead(self):
        # 30 Dec 2026: 5.86 s ahead. The line broke at 2:02:02 by this PC's clock, which was 2:01:56, and was back at 2:03:03, which was 2:02:57
        T, ahead = self.at, timedelta(seconds=5.86)
        s, _, clk = self.make("02:00:10", [(T(a) + ahead, future(T(a), p)) for a, p in (("02:00:20", 100.0), ("02:01:05", 101.0), ("02:01:55", 102.0))])
        s.session(T("02:02:02"))
        s._heard = T("02:02:02").timestamp()
        s._futures_off()
        self.assertEqual([(b[0], b[5]) for b in self.bars(s)], [("02:00", False), ("02:01", False)])
        self.assertAlmostEqual(s.late(), 5.86, delta=0.05)
        again, _, _ = self.make("02:03:03", [(T(a) + ahead, future(T(a), p)) for a, p in (("02:02:58", 103.0), ("02:03:10", 104.0), ("02:04:01", 105.0))])
        again.session(T("02:05:09"))
        again.save_futures(again.now())
        want = {"02:00": False, "02:01": False, "02:02": False, "02:03": False}
        for one in (again, self.make("02:06:00")[0]):                                             # as it heard them, and read back after a start
            one.reseed_futures(T("02:06:00")) if one is not again else None
            got = {b[0]: b[5] for b in self.bars(one)}
            self.assertEqual({k: v for k, v in got.items() if k in want}, {k: v for k, v in want.items() if k in got})
        self.assertIn("02:01", got)

    def test_it_stays_on_past_the_close_and_takes_no_trade_of_the_future(self):
        close = datetime(2026, 12, 28, 17, 0, 0, tzinfo=marketcal.NY).astimezone(UTC)
        at = lambda s: close + timedelta(seconds=s)
        s, _, _ = self.make(at(-90), [(at(-30), future(at(-31), 100.0)), (at(-20), future(at(3600), 90.0)), (at(5), future(at(-1), 101.0))])      # this PC 6 s ahead: the last trade comes after its 5:00:00
        s.session(close)
        s._futures_off()
        self.assertEqual(self.bars(s), [("16:59", 100.0, 101.0, 100.0, 101.0, True)])
        end = self.make("02:00:10", [(self.at("02:00:20"), future(self.at("02:00:20"), 100.0))])[0]
        end.session(self.at("02:00:30"))
        end.end()                                                                                 # the app ends within the minute: nothing is lost
        self.assertEqual(self.make("02:01:00")[0].reseed_futures(self.at("02:01:00")), 1)

    def test_the_last_trade_before_a_connection_is_no_candle(self):                       # LSE sends it first: at the evening's open it is an hour old
        early = datetime(2026, 12, 27, 17, 58, 40, tzinfo=marketcal.NY)
        old = datetime(2026, 12, 24, 13, 14, 59, tzinfo=marketcal.NY)
        s, _, _ = self.make(early, [(early + timedelta(seconds=1), future(old, 100.0)), (early + timedelta(seconds=81), future(early + timedelta(seconds=81), 101.0)),
                                    (early + timedelta(seconds=200), future(early + timedelta(seconds=200), 101.5))])
        s.session(early + timedelta(minutes=5))
        self.assertEqual([(b[0], b[4], b[5]) for b in self.bars(s)], [("18:00", 101.0, True), ("18:02", 101.5, True)])

    def test_one_price_far_off_is_not_believed_two_are(self):
        T = self.at
        s, _, _ = self.make("02:00:30", [(T("02:01:05"), future(T("02:01:05"), 100.0)), (T("02:01:06"), future(T("02:01:06"), 10.0)), (T("02:01:07"), future(T("02:01:07"), 100.5)),
                                         (T("02:02:06"), future(T("02:02:06"), 90.0)), (T("02:02:07"), future(T("02:02:07"), 90.25)), (T("02:02:08"), future(T("02:02:08"), 1.0) | {"price": "x"})])
        s.session(T("02:03:00"))
        self.assertEqual(self.bars(s), [("02:01", 100.0, 100.5, 100.0, 100.5, True), ("02:02", 90.25, 90.25, 90.25, 90.25, True)])

    def test_every_trade_is_saved_once_with_its_quote(self):
        T = self.at
        s, _, _ = self.make("02:00:30", [(T("02:01:05") + timedelta(seconds=20 * i), future(T("02:01:05") + timedelta(seconds=20 * i), 100.0 + i, size=i + 1)) for i in range(9)])
        s.session(T("02:05:00"))
        s._futures_off()
        lines = [x for f in sorted((self.tmp / "futures" / "2026-12-28").glob("*.json.gz")) for x in json.loads(gzip.decompress(f.read_bytes()))["NQ"]]
        self.assertEqual([x[1:] for x in lines], [[100.0 + i, i + 1, 100.0 + i, 100.25 + i] for i in range(9)])
        self.assertEqual(lines[0][0], int(T("02:01:05").timestamp() * 1000))
        self.assertNotIn(KEY, "".join(json.dumps(json.loads(gzip.decompress(f.read_bytes()))) for f in self.tmp.rglob("*.gz")))


class Quota(unittest.TestCase):
    def test_bytes_are_counted_per_month_on_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            s, ws, _ = stream(tmp, script=[{"type": "authenticated"}] + [tick()] * 50, step=2.0)
            with self.assertRaises(LS.Closed):
                s.session(IN + timedelta(hours=1))
            saved = json.loads((Path(tmp) / "stream-2026-12.json").read_text(encoding="utf-8"))["bytes"]
            self.assertEqual(saved, ws.received)
            s2, ws2, _ = stream(tmp, script=[{"type": "authenticated"}, tick()])
            with self.assertRaises(LS.Closed):
                s2.session(IN + timedelta(hours=1))
            self.assertEqual(json.loads((Path(tmp) / "stream-2026-12.json").read_text())["bytes"], saved + ws2.received)

    def test_it_stops_at_80_percent_of_the_allowance(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "stream-2026-12.json").write_text(json.dumps({"bytes": int(0.8 * LS.ALLOWANCE)}))
            sleeps = []
            clk = Clock(IN)
            s = LS.LiveStream(key=lambda: KEY, cache=Path(tmp), connect=lambda: self.fail("connected"), clock=clk,
                              sleep=lambda x: (sleeps.append(x), s.stop()))
            s.run()
            self.assertEqual(sleeps, [300])
            self.assertIn("80%", s.latest()[1]["reason"])


class FakeSock:
    """A raw socket for the WebSocket class: the server's handshake answer, then the frames given."""

    def __init__(self, frames, accept=True):
        self.out, self.inbox, self.accept, self.frames = b"", [], accept, frames

    def sendall(self, b):
        self.out += b
        if b.startswith(b"GET "):
            import base64, hashlib
            key = [ln.split(b": ")[1] for ln in b.split(b"\r\n") if ln.startswith(b"Sec-WebSocket-Key")][0]
            acc = base64.b64encode(hashlib.sha1(key + LS._GUID.encode()).digest()) if self.accept else b"wrong"
            self.inbox = [b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          b"Sec-WebSocket-Accept: " + acc + b"\r\n\r\n" + self.frames[0]] + self.frames[1:]

    def recv(self, n):
        return self.inbox.pop(0) if self.inbox else b""

    def close(self):
        pass


class Quiet(FakeSock):
    """A line on which nothing is traded: the server sends a ping every few seconds, and answers the one INTRAQ sends."""

    def __init__(self, clock, every):
        super().__init__([b""])
        self.clock, self.every = clock, every

    def sendall(self, b):
        super().sendall(b)
        if b[0] == 0x81 and b'"ping"' in bytes(c ^ b[2 + i % 4] for i, c in enumerate(b[6:])):
            self.inbox.append(frame(0x1, b'{"type":"pong"}'))

    def recv(self, n):
        if self.inbox:
            return self.inbox.pop(0)
        self.clock.t += self.every
        return frame(0x9, b"")


def frame(op, data, fin=True):
    n = len(data)
    head = bytes([(0x80 if fin else 0) | op]) + (bytes([n]) if n < 126 else bytes([126]) + struct.pack(">H", n))
    return head + data


class Frames(unittest.TestCase):
    def ws(self, frames, accept=True):
        sock = FakeSock(frames, accept)
        return LS.WebSocket("ws://example.invalid/", connect=lambda addr, timeout: sock), sock

    def test_text_fragments_pings_and_close(self):
        big = json.dumps(tick()).encode() * 2
        ws, sock = self.ws([frame(0x1, b'{"type":"welcome"}') + frame(0x9, b"hi"),
                            frame(0x1, big[:100], fin=False), frame(0x0, big[100:]),
                            frame(0x8, struct.pack(">H", 1000) + b"bye")])
        self.assertEqual(ws.recv(), '{"type":"welcome"}')
        self.assertEqual(ws.recv(), big.decode())
        self.assertIn(bytes([0x8A, 0x80 | 2]), sock.out)        # the ping was answered with a masked pong
        with self.assertRaises(LS.Closed) as e:
            ws.recv()
        self.assertIn("1000", str(e.exception))
        self.assertGreater(ws.received, len(big))

    def line(self, pieces, every, hello=frame(0x1, b"hello")):
        """A line whose bytes come piece by piece, each after `every` seconds of a pretend clock (None: nothing came while it waited)."""
        now, pieces = [0.0], iter(pieces)

        def recv(n):
            now[0] += every
            b = next(pieces)
            if b is None:
                raise TimeoutError
            return b
        p = mock.patch.multiple(LS, time=SimpleNamespace(monotonic=lambda: now[0]), MOST=100_000)
        p.start()
        self.addCleanup(p.stop)
        ws, sock = self.ws([hello])
        self.assertEqual(ws.recv(), "hello")
        sock.recv = recv
        return ws, now

    def test_a_message_ends_in_time_and_in_size(self):
        slow, big = frame(0x1, b"x" * 100), bytes([0x81, 127]) + struct.pack(">Q", 10 ** 12)
        for what, pieces, every, by in (("a letter now and then", (slow[i:i + 1] for i in range(len(slow))), 5, 70),
                                        ("no last part", itertools.repeat(frame(0x0, b"x", fin=False)), .01, 61),
                                        ("no last part, and pings", itertools.cycle([frame(0x0, b"x", fin=False), frame(0x9, b"")]), 1, 63),
                                        ("silence in the middle", itertools.chain([slow[:9]], itertools.repeat(None)), 10, 90),
                                        ("no end", itertools.chain([big], itertools.repeat(b"x" * 1000)), .001, 1),
                                        ("empty parts", itertools.repeat(frame(0x0, b"", fin=False) * 500), .001, 1)):
            ws, now = self.line(pieces, every)
            with self.assertRaises(LS.Closed, msg=what) as e:
                while ws.recv() is None:
                    self.assertLess(now[0], by, what)
            self.assertIn("not whole", str(e.exception))
            self.assertLessEqual(now[0], by, what)
            self.assertLess(len(ws.buf) + len(ws.parts), 110_000, what)

    def test_a_slow_message_within_the_limits_and_a_quiet_line_stay(self):
        text = frame(0x1, b"y" * 125)
        ws, now = self.line([*(text[i:i + 20] for i in range(0, len(text), 20)), None, None, frame(0x1, b"z")], 7)
        self.assertEqual([ws.recv() for _ in range(4)], ["y" * 125, None, None, "z"])          # 49 s on its way; then two silences
        ws, now = self.line(itertools.chain([frame(0x9, b"")] * 720, [frame(0x1, b"z")]), 5)
        got = [None]
        while got[-1] is None:                       # an hour of pings: the reader gets to look at its clock as often as without them
            at = now[0]
            got.append(ws.recv())
            self.assertLessEqual(now[0] - at, LS.READ_S)
        self.assertEqual((got[-1], now[0]), ("z", 721 * 5))

    def test_a_server_that_pings_all_the_time_is_no_dead_line(self):
        """INTRAQ's own ping has to go out between the server's, or its answer is missed and a healthy line is made anew."""
        for every in (5, 9):
            clk = Clock(IN)
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(LS, "time", SimpleNamespace(monotonic=clk)):
                s = LS.LiveStream(key=lambda: KEY, cache=Path(tmp), clock=clk, sleep=lambda s: None,
                                  connect=lambda: LS.WebSocket("ws://example.invalid/", connect=lambda addr, timeout: Quiet(clk, every)))
                self.assertEqual(s.session(IN + timedelta(minutes=10)), 0.0, every)

    def test_a_handshake_in_drops_and_a_long_ping(self):
        now = [0.0]

        class Drops(FakeSock):
            def recv(self, n):
                now[0] += 5
                return b"H"
        with mock.patch.object(LS, "time", SimpleNamespace(monotonic=lambda: now[0])), self.assertRaises(LS.Closed):
            LS.WebSocket("ws://example.invalid/", connect=lambda addr, timeout: Drops([b""]))
        self.assertLessEqual(now[0], 70)
        for op in (0x8, 0x9):
            ws, sock = self.ws([frame(op, b"\x03\xe8" + b"x" * 124)])
            sent = len(sock.out)
            with self.assertRaises(LS.Closed) as e:
                ws.recv()
            self.assertEqual((len(sock.out), "xxx" in str(e.exception)), (sent, False))

    def test_a_wrong_handshake_is_refused(self):
        with self.assertRaises(LS.Closed):
            self.ws([b""], accept=False)

    def test_sent_frames_are_masked_text(self):
        ws, sock = self.ws([b""])
        sock.out = b""
        ws.send('{"action":"ping"}')
        self.assertEqual(sock.out[0], 0x81)
        self.assertEqual(sock.out[1], 0x80 | 17)
        mask, body = sock.out[2:6], sock.out[6:]
        self.assertEqual(bytes(c ^ mask[i % 4] for i, c in enumerate(body)), b'{"action":"ping"}')


class Saved(unittest.TestCase):
    """The per-minute save (v1-finish §2, required since v13): the raw input of gate 2's recount."""

    def feed(self, s, at, *ticks):
        for t in ticks:
            s._tick(t, at)

    def test_each_minute_saves_only_what_traded_and_replay_rebuilds_any_minute(self):
        with tempfile.TemporaryDirectory() as tmp:
            s, _, _ = stream(tmp)
            a, b = IN, IN + timedelta(minutes=1)
            self.feed(s, a, tick(sym="SPXW261201C07410000", price=3.0), tick(sym="SPXW261201P07400000", price=2.0))
            s.save_minute(a)
            self.feed(s, b, tick(sym="SPXW261201C07410000", ts="2026-12-01T19:30:30+00:00", price=3.5))
            s.save_minute(b)
            s.save_minute(b + timedelta(minutes=1))                     # nothing traded: no file
            files = sorted((Path(tmp) / "stream" / "2026-12-01").glob("*.json.gz"))
            self.assertEqual([f.name for f in files], ["143000.json.gz", "143100.json.gz"])
            import gzip
            with gzip.open(files[1], "rt", encoding="utf-8") as fh:
                self.assertEqual(list(json.load(fh)["ticks"]), ["SPXW261201C07410000"])   # only the contract that traded
            at_a = LS.replay(Path(tmp), date(2026, 12, 1), a)
            self.assertEqual(at_a["SPXW261201C07410000"]["price"], 3.0)
            end = LS.replay(Path(tmp), date(2026, 12, 1))
            self.assertEqual((end["SPXW261201C07410000"]["price"], end["SPXW261201P07400000"]["price"]), (3.5, 2.0))
            self.assertNotIn("_rx", end["SPXW261201P07400000"])
            self.assertNotIn(KEY, "".join(gzip.open(f, "rt").read() for f in files))

    def test_a_restart_mid_session_reloads_the_morning(self):
        # LSE resends no earlier trades: without the reload, an app restarted at 14:32 would lose every trade before it
        with tempfile.TemporaryDirectory() as tmp:
            s, _, _ = stream(tmp)
            a = IN
            self.feed(s, a, tick(sym="SPXW261201C07410000", price=3.0), tick(sym="SPXW261201P07400000", price=2.0))
            s.save_minute(a)
            later = IN + timedelta(minutes=2)
            fresh, _, _ = stream(tmp, at=later)                       # a new process: empty memory
            self.assertEqual(fresh.reseed(later), 2)
            ticks, state = fresh.latest()
            self.assertEqual(sorted((k, v["price"]) for k, v in ticks.items()),
                             [("SPXW261201C07410000", 3.0), ("SPXW261201P07400000", 2.0)])
            self.assertFalse(state["live"])                            # not live until a real tick arrives
            self.assertEqual(state["newest"], a)                       # the time it was saved, not now
            self.feed(fresh, later, tick(sym="SPXW261201C07410000", ts="2026-12-01T19:31:50+00:00", price=3.4))
            fresh.save_minute(later)
            files = sorted((Path(tmp) / "stream" / "2026-12-01").glob("*.json.gz"))
            import gzip
            with gzip.open(files[-1], "rt", encoding="utf-8") as fh:
                self.assertEqual(list(json.load(fh)["ticks"]), ["SPXW261201C07410000"])   # only the new trade
            self.assertEqual(LS.replay(Path(tmp), date(2026, 12, 1))["SPXW261201C07410000"]["price"], 3.4)

    def test_reseed_ignores_other_days_and_later_minutes(self):
        with tempfile.TemporaryDirectory() as tmp:
            s, _, _ = stream(tmp)
            s._tick(tick(), IN)
            s.save_minute(IN)
            fresh, _, _ = stream(tmp, at=IN - timedelta(minutes=5))
            self.assertEqual(fresh.reseed(IN - timedelta(minutes=5)), 0)   # saved after "now": never read ahead
            nextday, _, _ = stream(tmp, at=IN + timedelta(days=1))
            self.assertEqual(nextday.reseed(IN + timedelta(days=1)), 0)

    def test_old_days_are_kept_for_good(self):
        """The owner, 6 Dec 2026: "make sure this data never gets deleted" (saved minutes used to go after 10 days)."""
        with tempfile.TemporaryDirectory() as tmp:
            for d in ("2026-01-02", "2026-11-20", "2026-11-21", "2026-11-25"):
                (Path(tmp) / "stream" / d).mkdir(parents=True)
            s, _, _ = stream(tmp)
            self.feed(s, IN, tick())
            s.save_minute(IN)
            self.assertEqual(sorted(p.name for p in (Path(tmp) / "stream").iterdir()),
                             ["2026-01-02", "2026-11-20", "2026-11-21", "2026-11-25", "2026-12-01"])

    def test_the_session_saves_every_minute(self):
        with tempfile.TemporaryDirectory() as tmp:
            s, _, _ = stream(tmp, script=[{"type": "authenticated"}] + [tick()] * 4, step=31.0)
            with self.assertRaises(LS.Closed):
                s.session(IN + timedelta(hours=1))
            self.assertTrue(list((Path(tmp) / "stream" / "2026-12-01").glob("*.json.gz")))


class Local(unittest.TestCase):
    def test_never_on_github_or_in_the_hosted_build(self):
        for env in ({"GITHUB_ACTIONS": "true"}, {"GEX_NO_LSE": "1"}):
            with mock.patch.dict(os.environ, env):
                s = LS.LiveStream(key=lambda: KEY, cache=Path("."), connect=lambda: self.fail("connected"))
                s.start()
                self.assertIsNone(s._thread)
                self.assertIn("local only", s.latest()[1]["reason"])

    def test_two_first_passes_at_once_open_one_connection(self):
        # 23 Dec 2026: NQ's and ES's first passes each started a thread; LSE refused the second connection, and that
        # refusal marked the working stream as down for the day
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(LS.lse, "why_not_here", return_value=None):
            s, _, _ = stream(tmp)
            both, ran, end = threading.Barrier(2), [], threading.Event()

            def run():
                ran.append(1)
                end.wait(10)

            def pass_():
                both.wait(10)
                s.start()

            s.run, s.reseed = run, lambda now: end.wait(0.2)         # reading the saved minutes takes a moment
            passes = [threading.Thread(target=pass_) for _ in range(2)]
            for t in passes:
                t.start()
            for t in passes:
                t.join(10)
            end.set()
            s._thread.join(10)
            self.assertEqual(len(ran), 1)

    def test_building_the_shared_stream_does_not_connect(self):
        with mock.patch.object(LS, "_SHARED", None), mock.patch.object(LS.LiveStream, "start") as start:
            LS.shared()
            start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
