"""Every live option trade with its own bid and ask (gexpro/trade_stream.py). Tradier is faked: no network, no key."""
import io
import json
import tempfile
import unittest
import urllib.error
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from gexpro import trade_stream as ts, tradier_archive
from gexsys import marketcal
from gexsys.providers import lse_stream, tradier_raw
from gexsys.providers.base import AuthError, RateLimitError

ET = marketcal.NY
DAY = date(2026, 12, 22)                                            # a Tuesday, a full session


def at(text, d=DAY):
    return datetime.combine(d, datetime.strptime(text, "%H:%M:%S").time(), ET).astimezone(timezone.utc)


def trade(sym="SPXW261222C07300000", bid="1.0", ask="1.2", last="1.2", size="3", **kw):
    return json.dumps({"type": "timesale", "symbol": sym, "bid": bid, "ask": ask, "last": last, "size": size,
                       "date": "1797950000000", "cancel": False, "correction": False, **kw})


class NoWait:
    def wait(self):
        pass


class Clock:
    def __init__(self, t):
        self.t = t.timestamp()

    def __call__(self):
        return self.t


class FakeSocket:
    """Gives out `script`: text, None (a read timeout) or an exception; a number moves the clock on first."""
    def __init__(self, script, clock):
        self.script, self.clock, self.sent, self.closed = list(script), clock, [], False

    def __call__(self, url):
        self.url = url
        return self

    def send(self, text):
        self.sent.append(json.loads(text))

    def recv(self):
        x = self.script.pop(0) if self.script else ConnectionResetError("dropped")
        while isinstance(x, (int, float)):
            self.clock.t += x
            x = self.script.pop(0) if self.script else ConnectionResetError("dropped")
        if isinstance(x, Exception):
            raise x
        return x

    def close(self):
        self.closed = True


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.clock = Clock(at("10:00:00"))
        for x in (mock.patch.dict("os.environ", {}, clear=False), mock.patch("gexsys.providers.tradier.why_not_here", return_value=None)):
            x.start()
            self.addCleanup(x.stop)
        self.posts = []

    def saved_chain(self, when=None, vol=5, exp="2026-12-22", sym="SPX", root="SPXW", strikes=(7200, 7300, 7400), last=7300.0):
        store = tradier_raw.RawStore(self.base / "tradier_raw")
        when = when or at("09:59:00")
        under = ts.OF[sym]
        store.save(under, "/markets/quotes", {"symbols": sym}, 200, {}, json.dumps(
            {"quotes": {"quote": {"symbol": sym, "last": last}}}).encode(), when)
        rows = [{"symbol": f"{root}{exp[2:].replace('-', '')}C{k * 1000:08d}", "strike": k, "volume": vol} for k in strikes]
        store.save(under, "/markets/options/chains", {"symbol": sym, "expiration": exp}, 200, {},
                   json.dumps({"options": {"option": rows}}).encode(), when)

    def make(self, script=(), key="secret-key"):
        def post(req, timeout=None):
            self.posts.append(req)
            return io.BytesIO(b'{"stream": {"sessionid": "sid-1", "url": "x"}}')
        self.sock = FakeSocket(script, self.clock)
        return ts.TradeStream(self.base, key=lambda: key, connect=self.sock, opener=post, clock=self.clock, limiter=NoWait())

    def lines(self, m="SPX"):
        out = []
        for f in sorted((self.base / ts.FOLDER / m).rglob("*.gz")):
            head, body = tradier_raw.read(f)
            if head["path"] == ts.PATH:
                out += body.decode().splitlines()
        return out


class When(unittest.TestCase):
    def test_it_runs_from_the_futures_reopen_the_evening_before_to_an_hour_after_the_close(self):
        self.assertEqual(ts.trade_day(at("10:00:00")), DAY)
        self.assertEqual(ts.trade_day(at("16:59:00")), DAY)
        self.assertIsNone(ts.trade_day(at("17:00:00")))
        self.assertIsNone(ts.trade_day(at("17:59:59")))
        self.assertEqual(ts.trade_day(at("18:00:00")), date(2026, 12, 23))
        self.assertEqual(ts.trade_day(at("18:00:00", date(2026, 12, 27))), date(2026, 12, 28))    # a Sunday evening
        self.assertEqual(ts.trade_day(at("03:00:00", date(2026, 12, 23))), date(2026, 12, 23))

    def test_an_early_close_a_holiday_and_a_weekend(self):
        self.assertEqual(ts.trade_day(at("13:59:00", date(2026, 12, 24))), date(2026, 12, 24))    # closes 1 PM
        self.assertIsNone(ts.trade_day(at("14:00:00", date(2026, 12, 24))))
        self.assertIsNone(ts.trade_day(at("21:00:00", date(2026, 12, 24))))                       # Christmas next
        self.assertIsNone(ts.trade_day(at("12:00:00", date(2026, 12, 26))))
        self.assertEqual(ts.trade_day(at("20:30:00", date(2026, 12, 27))), date(2026, 12, 28))    # Sunday evening


class Which(Base):
    def test_most_traded_first_then_the_soonest_and_nearest(self):
        o = lambda s, k, v: {"symbol": s, "strike": k, "volume": v}
        chains = {("SPX", "2026-12-22"): [o("SPXW261222C07300000", 7300, 0), o("SPXW261222C07310000", 7310, 9), o("SPXW261222P05000000", 5000, 999)],
                  ("SPX", "2026-12-23"): [o("SPXW261223C07300000", 7300, 0)],
                  ("SPY", "2026-12-22"): [o("SPY261222C00730000", 730, 50), o("BAD1261222C00730000", 730, 5000)]}
        got = ts.choose({"SPX": 7300.0, "SPY": 728.0}, chains, n=4, by_volume=2)
        # 9 x 7300 beats 50 x 728; the 5,000 strike is too far away, an unknown root is never asked for
        self.assertEqual(got, ["SPXW261222C07310000", "SPY261222C00730000", "SPXW261222C07300000", "SPXW261223C07300000"])
        self.assertEqual(len(ts.choose({"SPX": 7300.0, "SPY": 728.0}, chains, n=3, by_volume=3)), 3)
        self.assertEqual(ts.choose({}, chains), [])                          # no price: nothing can be placed

    def test_only_recent_answers_and_expiries_of_the_next_week_are_read(self):
        self.saved_chain(at("09:40:00"), vol=1)                              # 20 minutes old in the session
        price, chains = ts.newest_chains(self.base, "SPX", at("10:00:00"), DAY)
        self.assertEqual((price, chains), ({}, {}))
        self.saved_chain(at("09:55:00"), vol=2)
        self.saved_chain(at("09:59:00"), vol=3)
        self.saved_chain(at("09:59:10"), exp="2026-12-30")
        price, chains = ts.newest_chains(self.base, "SPX", at("10:00:00"), DAY)
        self.assertEqual(price, {"SPX": 7300.0})
        self.assertEqual({k: v[0]["volume"] for k, v in chains.items()}, {("SPX", "2026-12-22"): 3})

    def test_who_listens_is_told_when_the_connection_ends(self):
        self.saved_chain()
        s, got = self.make([trade("SPY", last="730"), OSError("gone")]), []
        s.tap, s.cut = lambda *a: got.append("trade"), lambda: got.append("cut")
        s.turn(0)
        self.assertEqual(got, ["trade", "cut"])
        s.cut = lambda: 1 / 0
        with self.assertLogs("gexpro.trade_stream", "ERROR"):
            s.silent()                                     # a fault over there stops nothing

    def test_a_pass_still_coming_in_drops_nothing(self):
        # 29 Dec 2026, 9:30:56 AM ET: the session's first pass had saved NDX, QQQ came six seconds later, and QQQ was not listened to for five minutes
        qqq = dict(sym="QQQ", root="QQQ", strikes=(490, 500), last=495.0)
        ndx = dict(sym="NDX", root="NDXP", strikes=(20000, 20100), last=20050.0)
        roots = lambda: sorted({f"{ts.root_of(x)} {ts.chain_of(x)[1]}" for x in s.symbols["NDX"]})
        for n, exp in enumerate(("2026-12-22", "2026-12-23")):               # each answer its own second: its file's name
            self.saved_chain(at(f"09:00:1{n}"), exp=exp, **qqq)
            self.saved_chain(at(f"09:00:0{n}"), exp=exp, **ndx)
        s = self.make()
        s._pick(DAY, at("09:25:56"))
        four = ["NDXP 2026-12-22", "NDXP 2026-12-23", "QQQ 2026-12-22", "QQQ 2026-12-23"]
        self.assertEqual(roots(), four)
        self.saved_chain(at("09:30:40"), **dict(ndx, strikes=(20000, 20200)))
        self.assertTrue(s._pick(DAY, at("09:30:56")))
        self.assertEqual(roots(), four)
        self.assertIn("NDXP261222C20200000", s.symbols["NDX"])               # what did come in is chosen from
        self.assertNotIn("NDXP261222C20100000", s.symbols["NDX"])
        self.saved_chain(at("09:31:02"), **dict(qqq, strikes=()))            # an empty answer is no chain either
        s._pick(DAY, at("09:31:30"))
        self.assertEqual(roots(), four)
        with mock.patch.object(ts, "PER_MARKET", 7):                         # the kept ones count too: never more than the limit
            self.saved_chain(at("09:32:00"), **dict(ndx, strikes=(19900, 20000, 20100, 20200)))
            s._pick(DAY, at("09:32:10"))
            self.assertEqual((roots(), len(s.symbols["NDX"])), (four, 7))
        s._pick(date(2026, 12, 23), at("18:05:00"))                          # the next option day: what has expired goes
        self.assertEqual(roots(), ["NDXP 2026-12-23", "QQQ 2026-12-23"])

    def test_a_start_takes_what_there_is_and_chooses_again_after_a_minute(self):
        self.saved_chain(at("09:30:00"))                                     # half an hour old: better than none
        s = self.make([trade()] + [30, trade()] * 3)

        def pick(d, now, real=s._pick):
            if now > at("10:00:30"):
                self.saved_chain(at("10:00:40"), sym="SPY", root="SPY", strikes=(728, 730), last=729.0)
            return real(d, now)
        s._pick = pick
        s.turn(0)
        self.assertEqual([len(x["symbols"]) - 2 for x in self.sock.sent], [3, 5])

    def test_after_midnight_the_evening_folder_is_still_read(self):
        self.saved_chain(at("23:40:00"), exp="2026-12-23")
        now = at("00:10:00", date(2026, 12, 23))
        self.assertEqual(list(ts.newest_chains(self.base, "SPX", now, date(2026, 12, 23))[1]), [("SPX", "2026-12-23")])


class Side(unittest.TestCase):
    def test_a_trade_against_the_middle_of_its_own_quote(self):
        s = lambda b, a, p: ts.side({"bid": b, "ask": a, "last": p})
        self.assertEqual([s("1.0", "1.2", x) for x in ("1.2", "1.3", "1.0", "0.9", "1.1", "1.15")],
                         ["buy", "buy", "sell", "sell", "mid", "buy"])
        self.assertEqual(s("0", "0.05", "0.05"), "buy")                      # no bid is still a market
        self.assertEqual([s("0", "0", "1"), s(None, "1", "1"), s("2", "1", "1")], ["no quote"] * 3)


class Stream(Base):
    def test_trades_are_saved_as_they_came_and_counted(self):
        self.saved_chain()
        a, b, c = trade(), trade(last="1.0", size="2"), trade("QQQ261222C00668000", last="1.1")
        s = self.make([json.dumps({"type": "heartbeat"}), a + "\n" + b + "\n", c, trade(cancel=True)])
        fails, wait = s.turn(0)
        self.assertEqual((fails, wait), (1, ts.WAITS[0]))                    # the script ended: a dropped connection
        self.assertEqual(self.lines("SPX"), [a, b, trade(cancel=True)])      # a cancelled trade is kept, not counted
        self.assertEqual(self.lines("NDX"), [c])
        day = s.state["days"]["2026-12-22"]
        self.assertEqual((day["trades"], day["volume"]), (3, {"SPX": {"buy": 3, "sell": 2}, "NDX": {"mid": 3}}))
        self.assertTrue(self.sock.closed)

    def test_the_request_names_the_contracts_and_the_key_stays_in_the_header(self):
        self.saved_chain()
        s = self.make([])
        s.turn(0)
        self.assertEqual(self.posts[0].full_url, "https://api.tradier.com/v1/markets/events/session")
        self.assertEqual(self.posts[0].get_header("Authorization"), "Bearer secret-key")
        self.assertEqual(self.sock.url, ts.STREAM_URL)
        sent = self.sock.sent[0]
        self.assertEqual((sent["filter"], sent["sessionid"], len(sent["symbols"])), (["timesale"], "sid-1", 3 + 2))
        self.assertEqual(sent["symbols"][:2], ["SPY", "QQQ"])                # the ETFs' own trades, on the same connection
        disk = b"".join(tradier_raw.gzip.decompress(f.read_bytes()) if f.suffix == ".gz" else f.read_bytes()
                        for f in self.base.rglob("*") if f.is_file())
        for secret in (b"secret-key", b"sid-1"):
            self.assertNotIn(secret, disk)

    def test_a_new_list_is_sent_without_a_new_connection(self):
        self.saved_chain()
        s = self.make([trade()] + [80, trade()] * 4)
        real = s._pick

        def pick(d, now):
            if now > at("10:01:00"):
                self.saved_chain(now - timedelta(seconds=30), strikes=(7250, 7300, 7350))
            return real(d, now)
        s._pick = pick
        s.turn(0)
        self.assertEqual((len(self.posts), len(self.sock.sent)), (1, 2))
        self.assertIn("SPXW261222C07250000", self.sock.sent[1]["symbols"])

    def test_a_silent_stream_in_the_session_is_dropped_but_not_at_night(self):
        self.saved_chain()
        s = self.make([trade()] + [x for _ in range(10) for x in (10, None)] + [trade()])
        s.turn(0)
        self.assertIn("no message", s.why)
        self.clock.t = at("03:00:00").timestamp()
        self.saved_chain(at("02:50:00"))
        s = self.make([x for _ in range(12) for x in (10, None)] + [trade()])
        s.turn(0)
        self.assertIn("ConnectionResetError", s.why)                         # two quiet minutes: read on until the script ended
        self.saved_chain(at("03:00:00"))
        s = self.make([x for _ in range(91) for x in (10, None)] + [trade()])
        s.turn(0)
        self.assertIn("no message for 900 s", s.why)
        self.assertEqual(s.state["days"]["2026-12-22"]["on"][-1][1], s.state["days"]["2026-12-22"]["on"][-1][0])   # nothing heard

    def test_a_server_that_pings_all_the_time_is_no_sleep(self):
        from tests.test_lse_stream import Quiet
        for every in (5, 9):
            self.clock.t = at("03:00:00").timestamp()
            self.saved_chain(at("02:50:00"))
            s = self.make()
            s.connect = lambda url: lse_stream.WebSocket("ws://example.invalid/", connect=lambda addr, timeout: Quiet(self.clock, every))
            with mock.patch.object(lse_stream, "time", mock.Mock(monotonic=self.clock)):
                s.turn(0)
            self.assertIn("no message for 900 s", s.why, every)             # read on, as on any quiet night

    def test_time_asleep_is_a_gap_and_connects_again(self):
        self.saved_chain()
        s = self.make([30, trade(), 3600, None, trade()])
        s.turn(0)
        self.assertIn("slept", s.why)
        self.assertEqual(len(self.lines()), 1)
        a, b = (datetime.fromisoformat(x) for x in s.state["days"]["2026-12-22"]["on"][-1])
        self.assertEqual((b - a).total_seconds(), 30)                        # not the hour asleep
        self.clock.t = at("10:00:00").timestamp()
        s = self.make([30, trade(), 3600, ConnectionResetError("gone")])     # the server's reset comes first
        s.turn(0)
        a, b = (datetime.fromisoformat(x) for x in s.state["days"]["2026-12-22"]["on"][-1])
        self.assertEqual((b - a).total_seconds(), 30)

    def test_waits_start_over_after_a_connection_that_lasted(self):
        self.saved_chain()
        self.assertEqual(self.make([50, trade(), 50, trade()]).turn(5), (1, ts.WAITS[0]))
        self.clock.t = at("10:00:00").timestamp()
        self.assertEqual(self.make([trade()]).turn(5), (6, ts.WAITS[-1]))

    def test_it_ends_with_the_option_day(self):
        self.clock.t = at("16:59:30").timestamp()
        self.saved_chain(at("16:30:00"))
        s = self.make([trade()] + [x for _ in range(7) for x in (10, None)])
        self.assertEqual(s.turn(0), (0, 1.0))
        self.assertEqual(len(self.lines()), 1)
        self.assertEqual(s.turn(0), (0, 30.0))                               # and nothing is asked for afterwards
        self.assertEqual(len(self.posts), 1)

    def test_the_minutes_before_the_connection_come_from_tradiers_bars(self):
        self.saved_chain()
        a, asked = int(at("09:55:00").timestamp()), []

        class Provider:
            def _get(self, path, **params):
                asked.append((path, self._under, params))
                if params["symbol"] == "QQQ":
                    raise OSError("down")
                return {"series": {"data": [{"timestamp": a + 60 * k, "open": 730.0 + k, "high": 730.7 + k, "low": 729.8 + k - (k == 1) * 200,
                                             "close": 730.5 + k} for k in range(6)]}}
        s = self.make()
        s.provider, now = Provider(), at("10:00:02")
        s.past(now)
        self.assertEqual([(round(t - a, 1), p, round(h, 2), round(lo, 2)) for _, p, t, h, lo in s.recent_mids("SPY")][:4],
                         [(1.0, 730.0, 730.0, 730.0), (59.5, 730.5, 730.7, 729.8),              # the bar's high and low at its close: the candle's wicks
                          (61.0, 731.0, 731.0, 731.0), (119.5, 731.5, 731.7, 722.0)])            # 200 away: a trade reported late, cut at ten typical bars
        self.assertEqual(len(s.recent_mids("SPY")), 10)                                  # 9:55 to 9:59: the 10:00 bar has only just begun
        self.assertEqual(asked[0], ("/markets/timesales", "SPX", {"symbol": "SPY", "interval": "1min", "session_filter": "all", "start": "2026-12-22 08:00"}))
        self.assertEqual(s.recent_mids("QQQ"), [])                                       # one that fails holds nothing up
        s.past(at("10:00:30"))
        self.assertEqual([x[2]["symbol"] for x in asked], ["SPY", "QQQ", "QQQ"])         # SPY's hole is under 2 minutes now

    def test_the_etfs_own_trades_one_a_second_and_never_counted_as_options(self):
        self.saved_chain()
        spy = lambda ms, last, **kw: trade("SPY", bid="729.9", ask="730.1", last=last, size="100", date=str(ms), **kw)
        t = int(at("10:00:00").timestamp() * 1000)
        opt = trade()
        s = self.make([spy(t, "730.00"), spy(t + 900, "730.05"), opt, 2.0, spy(t + 1100, "730.10"), spy(t + 500, "1.00"),
                       spy(t + 2100, "730.20", cancel=True), spy(t + 3000, "730.30"), trade("QQQ", last="600", date=str(t))])
        s.turn(0)
        rows = [json.loads(x) for f in sorted((self.base / ts.FOLDER).rglob("*.gz")) for h, b in [tradier_raw.read(f)]
                if h["path"] == ts.PATH + "/shares" for x in b.decode().splitlines()]
        self.assertEqual([r["event"]["last"] for r in rows], ["730.05", "730.10"])       # the last of each finished second
        self.assertEqual([(r["high"], r["low"]) for r in rows], [(730.0, 730.0)] * 2)     # and how far the middle went in it
        self.assertEqual(rows[1]["received"], int(at("10:00:02").timestamp() * 1000))    # when it came, for its delay
        # by the time they came, on the clock the calculations carry; the 730.00 gave way to the last of its second
        self.assertEqual([(round(x[0] - t / 1000, 1), x[1]) for x in s.recent_mids("SPY")], [(0.0, 730.0), (2.0, 730.0), (2.0, 730.0)])
        self.assertEqual([round(x[2] * 1000) - t for x in s.recent_mids("SPY")], [900, 1100, 3000])       # and by their own time
        self.assertEqual(s.recent_mids("IWM"), [])
        self.assertEqual(self.lines("SPX"), [opt])
        day = s.state["days"]["2026-12-22"]
        self.assertEqual((day["trades"], day["volume"], day["shares"]), (1, {"SPX": {"buy": 3}}, {"SPY": 2}))
        self.assertIn("for the live futures price: SPY 2", s.row(self.clock_now())["detail"])
        s.handle(spy(t + 4000, "731.00"), DAY, at("10:00:30"))                               # 26 s on the way: no price of now
        self.assertEqual(len(s.recent_mids("SPY")), 3)

    def test_every_trade_of_the_etfs_is_handed_on_and_a_fault_there_stops_nothing(self):
        t = int(at("10:00:00").timestamp() * 1000)
        lines = [trade("SPY", last="730.05", size="7", exch="P", flag="@ I", date=str(t + ms), **kw) for ms, kw in ((0, {}), (300, {}), (1200, {}), (100, {}), (1300, {"cancel": True}), (1400, {"correction": True}))]
        kept = []
        for tap in (None, "hears", "fails"):
            s, got, cuts = self.make([]), [], []
            s.cut = lambda: cuts.append(1)
            s.tap = got.append if tap == "fails" else (lambda *a: got.append(a)) if tap else None      # "fails": append takes one thing, not six
            if tap == "fails":
                with self.assertLogs("gexpro.trade_stream", "ERROR") as said:
                    for line in [*lines, trade()]:
                        s.handle(line, DAY, at("10:00:02"))
                self.assertEqual((len(said.output), s.tap, cuts), (1, None, [1]))                  # and it is told that it hears no more
            else:
                for line in [*lines, trade()]:
                    s.handle(line, DAY, at("10:00:02"))
            if tap == "hears":
                self.assertEqual(got, [("SPY", (t + ms) / 1000, 730.05, 7.0, "P", "@ I") for ms in (0, 300, 1200, 100)])      # each one, the late one too
            kept.append((s.shares["SPX"], s.second, s.recent_mids("SPY"), s.buf))
        self.assertTrue(kept[0] == kept[1] == kept[2] and kept[0][0])

    def test_a_second_keeps_how_far_the_price_went_in_it(self):
        s, t = self.make([]), int(at("10:00:00").timestamp() * 1000)
        for ms, bid in ((0, 730.0), (200, 730.4), (500, 729.7), (900, 730.1), (1100, 730.2), (1050, 999.0)):       # the last one is late: not taken
            s.handle(trade("SPY", bid=str(bid), ask=str(round(bid + .02, 2)), last=str(bid), date=str(t + ms)), DAY, at("10:00:02"))
        self.assertEqual([tuple(round(v, 2) for v in (x[1], *x[3:])) for x in s.recent_mids("SPY")], [(730.11, 730.41, 729.71), (730.21, 730.21, 730.21)])
        row = json.loads(s.shares["SPX"][0])
        self.assertEqual((row["high"], row["low"], row["event"]["bid"]), (730.41, 729.71, "730.1"))

    def test_the_etfs_seconds_wait_too_when_the_disk_refuses(self):
        s = self.make([])
        for ms in (0, 1000):
            s.handle(trade("SPY", date=str(1797950000000 + ms)), DAY, self.clock_now())
        with mock.patch.object(s.raw, "save", return_value=None):
            s.flush(DAY, self.clock_now())
        self.assertTrue(s.unsaved)
        s.flush(DAY, self.clock_now())
        self.assertFalse(s.unsaved)

    def test_lines_that_could_not_be_written_wait_for_the_next_minute(self):
        self.saved_chain()
        s = self.make([])
        s.handle(trade(), DAY, self.clock_now())
        with mock.patch.object(s.raw, "save", return_value=None):
            s.flush(DAY, self.clock_now())
        self.assertEqual(self.lines(), [])
        self.assertIn("could not be saved", s.row(self.clock_now())["error"])
        s.flush(DAY, self.clock_now())
        self.assertEqual(self.lines(), [trade()])
        s.raw.failed = 1                                                     # it counts up for good; the row must not
        s.handle(trade(), DAY, self.clock_now())
        self.assertIsNone(s.row(self.clock_now())["error"])

    def clock_now(self):
        return datetime.fromtimestamp(self.clock.t, timezone.utc)

    def test_no_saved_chain_yet_asks_tradier_for_nothing(self):
        s = self.make([])
        self.assertEqual(s.turn(0)[0], 1)
        self.assertIn("no saved chain", s.why)
        self.assertEqual(self.posts, [])

    def test_a_refused_key_waits_and_says_so(self):
        self.saved_chain()
        s = self.make([])

        def no(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 401, "x", {}, io.BytesIO(b"secret-key"))
        s.opener = no
        self.assertEqual(s.turn(0), (0, ts.REFUSED_S))
        self.assertIn("refused the key", s.why)
        self.assertNotIn("secret-key", json.dumps(s.row(self.clock_now())))

    def test_an_error_from_tradier_is_named_and_waits_grow(self):
        self.saved_chain()
        s = self.make([json.dumps({"error": "too many symbols"})])
        self.assertEqual(s.turn(0), (1, 2.0))
        self.assertIn("too many symbols", s.why)
        self.assertEqual([s.turn(n)[1] for n in (1, 2, 3, 9)], [5.0, 15.0, 60.0, 60.0])


class Asker:
    """Tradier's /markets/quotes: `rows` as symbol: (bid, ask, seconds since it moved)."""
    def __init__(self, clock):
        self.clock, self.asked, self.fail, self.ratelimit = clock, [], None, None
        self.rows = {"QQQ": (675.0, 675.1, .3), "SPY": (737.0, 737.04, .3)}

    def _get(self, path, **kw):
        self.asked.append((path, kw["symbols"]))
        if self.fail:
            raise self.fail
        ms = lambda old: int(self.clock.t - old) * 1000                                  # whole seconds, as all 1,412 seen that night
        return {"quotes": {"quote": [{"symbol": s, "bid": b, "ask": a, "bid_date": ms(old + .1), "ask_date": ms(old), "last": 1.0} for s, (b, a, old) in self.rows.items()]}}


class Look(Base):
    """27 Dec 2026, the owner: "live candlestick data by the second". At 11:45 PM ET QQQ and SPY traded only every few seconds,
    while their bid and ask moved far more often."""
    def night(self, when="23:45:00"):
        self.clock.t = at(when).timestamp()
        s = self.make([])
        s.asker, s.limiter = Asker(self.clock), mock.Mock(free=lambda: self.free)
        self.free = 35
        for sym, bid, ask in (("QQQ", "674.9", "675.0"), ("SPY", "737.0", "737.02")):
            self.trade(s, sym, bid, ask, 5)
        return s

    def trade(self, s, sym, bid, ask, old, took=.1):
        """One of `old` seconds ago that took `took` seconds to come."""
        s.handle(trade(sym, bid=bid, ask=ask, last=ask, date=str(int((self.clock.t - old) * 1000))), DAY,
                 datetime.fromtimestamp(self.clock.t - old + took, timezone.utc))

    def test_their_bid_and_ask_move_the_price_between_trades(self):
        s, mids = self.night(), lambda: [round(x[1], 3) for x in s.recent_mids("QQQ")]
        t = self.clock.t
        self.assertTrue(s.look(s._now()))
        self.assertEqual(s.asker.asked, [("/markets/quotes", "SPY,QQQ")])
        self.assertEqual(mids(), [674.95, 675.05])
        self.assertEqual(s.recent_mids("QQQ")[1][:3:2], (t, t - 1))                        # seen now, as of its own time
        self.clock.t += 1
        self.trade(s, "QQQ", "675.2", "675.3", .5)                                         # a trade, and a quote of the same second
        s.asker.rows["QQQ"] = (675.1, 675.2, .3)
        s.look(s._now())
        self.assertEqual(mids(), [674.95, 675.05, 675.15])                               # the quote stands now: in that second it takes the trade's place
        self.clock.t += 2
        s.look(s._now())
        self.trade(s, "QQQ", "1", "1.0001", 1.5, took=1.5)
        self.assertEqual(mids(), [674.95, 675.05, 675.15, 675.15])                       # a trade from before a look comes after it: no step back
        self.assertIn("their bid and ask too, once a second while a page shows that price: 3 times", s.row(s._now())["detail"])

    def test_nor_do_two_in_a_row_and_none_brings_back_an_old_price(self):
        with tempfile.TemporaryDirectory() as tmp:
            s, t0 = ts.TradeStream(Path(tmp), key=lambda: None), 1798437600.0
            say = lambda i, b, a: s.note("QQQ", {"bid": b, "ask": a}, t0 + i, datetime.fromtimestamp(t0 + i, timezone.utc))
            for i in range(20):
                say(i, 700.0, 700.05)
            for i in (20, 21):
                self.assertEqual([round(x, 3) for x in say(i, 699.7, 700.05)], [700.025, 700.025])
            self.assertEqual([round(x, 3) for x in say(900, 709.7, 710.05)], [709.875, 709.875])     # the last sound price is 15 minutes old

    def test_a_market_far_wider_than_usual_draws_no_wick(self):
        s = self.night()
        def see(bid, ask):
            self.clock.t += 1
            s.asker.rows["QQQ"] = (bid, ask, 0)
            s.look(s._now())
            return [round(x, 3) for x in (lambda r: (r[1], *r[3:]))(s.recent_mids("QQQ")[-1])]
        for _ in range(12):
            see(674.95, 675.0)
        self.assertEqual(see(674.95, 675.15), [675.05, 674.975, 674.975])                 # four times as wide: the price goes there, no wick does
        self.assertEqual(see(675.03, 675.13), [675.08, 675.08, 675.08])                   # 10 cents: a market as at any hour
        got = [see(674.9, 675.3) for _ in range(20)]
        self.assertEqual((got[0][1], got[-1][1]), (675.08, 675.1))                        # wide for good: the usual width now

    def test_after_a_start_or_a_sleep_the_minutes_before_it_come_first(self):
        # past() fills from the newest price on: a look before it would hide the hole, and the live price its scale for 13 minutes
        s = self.night()
        bars = lambda path, **kw: {"series": {"data": [{"timestamp": int(self.clock.t) - 60 * k, "open": 675.0, "close": 675.1} for k in range(9, 1, -1)]}}
        for hole in ("a start", "a sleep"):
            if hole == "a start":
                s.recent["QQQ"].clear(), s.recent["SPY"].clear(), s.newest.clear()
            else:
                self.clock.t += 600
            had, asked = len(s.recent_mids("QQQ")), len(s.asker.asked)
            self.assertFalse(s.look(s._now()), hole)
            self.assertEqual((len(s.recent_mids("QQQ")), len(s.asker.asked)), (had, asked), hole)
            s.provider = mock.Mock(_get=bars)
            s.past(s._now())
            self.assertEqual(len(s.recent_mids("QQQ")), had + 16, hole)
            self.assertTrue(s.look(s._now()), hole)
            own = [x[2] for x in s.recent_mids("QQQ")]
            self.assertEqual((len(own), own), (had + 17, sorted(own)), hole)
        self.clock.t += 130                                                              # nobody traded SPY for two minutes, QQQ did
        self.trade(s, "QQQ", "675.0", "675.1", 1)
        n = {x: len(s.recent_mids(x)) for x in ("QQQ", "SPY")}
        self.clock.t += 1
        self.assertTrue(s.look(s._now()))
        self.assertEqual({x: len(s.recent_mids(x)) - n[x] for x in n}, {"QQQ": 1, "SPY": 0})

    def test_a_restart_has_the_prices_this_pc_had(self):
        # 28 Dec 2026, 1:22 AM ET, the owner: "why does it look like that?" After a restart the candles were dashes with minutes missing, made
        # from Tradier's bars. A few trades a minute and their bid and ask between them, over midnight; then a new start
        s = self.night("23:58:00")
        for i in range(240):
            self.clock.t += 1
            for x in ("QQQ", "SPY") if i % 20 == 0 or i == 239 else ():
                self.trade(s, x, "675.0", f"{675.02 + i / 1000:.3f}", .2)
            s.asker.rows["QQQ"] = (675 + i % 7 / 10, 675.1 + i % 7 / 10, .3)
            s.look(s._now())
            if i == 238:                                                                 # a second is saved once the next trade has come
                had = {x: s.recent_mids(x) for x in ("QQQ", "SPY")}
            if i % 60 == 59:
                s.flush(ts.trade_day(s._now()), s._now())
        self.saved_chain(when=s._now())                                                  # an option file between them: not a price
        (self.base / ts.FOLDER / "NDX" / "20261223" / "000130_000000_9.gz").write_bytes(b"cut off")
        self.clock.t += 20
        new, looks = self.make([]), []
        new.provider = mock.Mock(_get=lambda path, **kw: self.fail("Tradier's bars asked for minutes this PC had"))
        new.asker, new.limiter = Asker(self.clock), mock.Mock(free=lambda: 35)
        note = new.note
        new.note = lambda *a: (looks.append(new.look(new._now())), note(*a))[1]           # a page asks meanwhile: a look now would hide what is still to come
        new.heard(new._now())
        new.note = note
        new.past(new._now())
        self.assertEqual(set(looks), {False})
        for x in had:
            self.assertEqual([[round(v, 6) for v in r[1:]] for r in new.recent_mids(x)][:len(had[x])], [[round(v, 6) for v in r[1:]] for r in had[x]], x)
        self.assertTrue(new.look(new._now()))
        n = len(new.recent_mids("QQQ"))
        new.heard(new._now())                                                            # a connection made anew reads nothing twice
        self.assertEqual(len(new.recent_mids("QQQ")), n)

    def test_the_bar_still_open_fills_the_running_minute(self):
        s = self.night()
        s.recent["QQQ"].clear(), s.recent["SPY"].clear(), s.newest.clear()
        m = int(self.clock.t) // 60 * 60
        self.clock.t = m + 40.0
        s.provider = mock.Mock(_get=lambda path, **kw: {"series": {"data": [{"timestamp": m - 60, "open": 675.0, "close": 675.1}, {"timestamp": m, "open": 675.2, "close": 675.3}]}})
        s.past(s._now())
        self.assertEqual([(round(x[2] - m, 1), x[1]) for x in s.recent_mids("QQQ")], [(-59.0, 675.0), (-.5, 675.1), (1.0, 675.2), (39.0, 675.3)])

    def test_what_is_no_market_of_now_is_left_out(self):
        s = self.night()
        for bad in ((675.0, 675.1, 16), (675.0, 676.0, .3), (676.0, 675.0, .3), (None, 675.0, .3)):         # old (Friday's, on a Sunday evening), too wide, crossed, one side
            s.asker.rows["QQQ"] = bad
            self.assertTrue(s.look(s._now()))
        self.assertEqual((len(s.recent_mids("QQQ")), len(s.recent_mids("SPY"))), (1, 2))       # QQQ: the trade before them alone

    def test_never_in_the_session_nor_with_a_call_the_levels_could_need(self):
        for when in ("09:30:00", "12:00:00", "17:30:00"):                                    # they trade every second; the futures' daily halt
            s = self.night(when)
            self.assertFalse(s.look(s._now()), when)
        s = self.night("08:00:00")
        for sym in ("QQQ", "SPY"):
            self.trade(s, sym, "700", "700.1", .2)
        self.assertFalse(s.look(s._now()))                                         # both traded this very second
        s, now = self.night(), self.clock.t
        self.free = 20
        self.assertFalse(s.look(s._now()))                                         # a pass of the levels is under way
        self.free = 21
        for left, until, asks in (("39", now + 5, False), ("0", now + 5, False), ("40", now + 5, True), ("0", now - 1, True), (None, None, True)):
            s.asker.ratelimit = {"x-ratelimit-available": left, "x-ratelimit-expiry": until and str(int(until * 1000))}
            self.assertEqual(s.look(s._now()), asks, (left, until))
            self.clock.t += 1

    def test_each_look_is_saved_apart_from_the_trades(self):
        s = self.night()
        s.look(s._now())
        with mock.patch.object(s.raw, "save", return_value=None):
            s.flush(DAY, s._now())
        self.assertTrue(s.unsaved)
        s.flush(DAY, s._now())
        self.assertFalse(s.unsaved)
        saved = {m: [json.loads(x) for f in sorted((self.base / ts.FOLDER / m).rglob("*.gz")) for h, b in [tradier_raw.read(f)]
                     if h["path"] == ts.PATH + "/quotes" for x in b.decode().splitlines()] for m in ("NDX", "SPX")}
        self.assertEqual([[x["event"]["symbol"] for x in saved[m]] for m in ("NDX", "SPX")], [["QQQ"], ["SPY"]])
        self.assertEqual((saved["NDX"][0]["event"]["bid"], saved["NDX"][0]["received"]), (675.0, int(self.clock.t * 1000)))
        self.assertEqual(self.lines("NDX"), [])

    def test_one_that_fails_waits_as_little_as_it_can_and_says_so(self):
        # 27 Dec 2026, the first hour: one dropped call cost the price a whole minute of standing still
        s = self.night()

        def turn(fail=None):
            self.clock.t += 1
            s.asker.fail = fail
            return s.look_turn()
        self.assertEqual([turn(OSError("no answer")) for _ in range(5)], [2, 5, 15, 60, 60])
        self.assertEqual(turn(), .9)
        self.assertIn("1 times since the start, 5 more without an answer, the last at 11:45:05 PM ET, OSError: no answer", s.row(s._now())["detail"])
        self.assertEqual(turn(OSError("no answer")), 2)                                    # in a row, not since the start
        self.assertEqual((turn(), turn(AuthError("HTTP 401"))), (.9, 2))                    # a good key is refused now and then (12 Dec 2026)
        self.assertEqual((turn(), turn(RateLimitError("quota"))), (.9, 60))


class Health(Base):
    def row(self, s, now):
        return s.row(now)

    def test_the_row_counts_trades_side_and_session_minutes(self):
        self.saved_chain()
        s = self.make([trade()] + [60, trade(last="1.1")] * 10)
        s.turn(0)
        now = at("10:10:00")
        r = self.row(s, now)
        self.assertIn("11 trades, side clear for 9% of their volume", r["detail"])
        self.assertIn("10 of 40 session minutes connected", r["detail"])     # connected 10:00 to 10:10; open since 9:30
        self.assertIsNone(r["error"])                                        # down for seconds: a note
        self.assertIn("not connected", r["note"])
        self.assertIn("not connected", self.row(s, now + timedelta(minutes=6))["error"])

    def test_quiet_outside_the_option_day(self):
        r = self.row(self.make([]), at("17:30:00"))
        self.assertEqual((r["error"], r["note"]), (None, "waiting for the first trades"))

    def test_the_archive_takes_its_folder_and_can_pack_it(self):
        self.assertEqual(tradier_archive.RAW_FOLDERS[ts.FOLDER], "_STREAM")
        self.saved_chain()
        s = self.make([trade(), trade(last="1.0")])
        s.turn(0)
        day = self.base / ts.FOLDER / "SPX" / "20261222"
        p = tradier_archive.pack(day, "SPX_STREAM", "20261222", self.base / "out")
        self.assertEqual((p["bad"], p["responses"]), ([], 2))                # the list of contracts and one minute
        self.assertTrue(tradier_archive.v20(day, p["compact"])[0])

    def test_never_on_github(self):
        with mock.patch("gexsys.providers.tradier.why_not_here", return_value="not here"):
            s = self.make([])
            s.start()
            self.assertFalse(s.started)
            self.assertEqual(s.sources(), [])


if __name__ == "__main__":
    unittest.main()
