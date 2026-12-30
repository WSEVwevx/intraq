"""Heatmap data: candle parsing, the per-snapshot heat profile, and columns read back from saved snapshots."""
import io
import json
import random
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from gexsys import heatmap, marketcal
from gexsys.ladder import HEAT_SHARE, HEAT_WINDOW
from gexsys.service import MarketWorker
from tests.test_integration import synth_cfg


class TestHeatmap(unittest.TestCase):
    def test_parse_candles_skips_empty_bars(self):
        raw = json.dumps({"chart": {"result": [{"timestamp": [100, 160, 220], "indicators": {"quote": [
            {"open": [1, None, 3], "high": [2, None, 4], "low": [0.5, None, 2.5], "close": [1.5, None, 3.5]}]}}]}}).encode()
        self.assertEqual(heatmap.parse_candles(raw), [[100, 1, 2, 0.5, 1.5, 0], [220, 3, 4, 2.5, 3.5, 0]])

    def test_a_dropped_connection_is_asked_again_before_another_contract_stands_in(self):
        # five times from 19 to 24 Dec 2026 one reset connection put NQ=F on the chart: in a roll week that is the other contract
        now, bar = datetime(2026, 12, 23, 20, 8, tzinfo=timezone.utc), [[1798056000, 1, 1, 1, 1, 0]]
        def run(*answers):
            asked, left = [], list(answers)
            def fetch(sym, tf):
                asked.append(sym)
                a = left.pop(0)
                if isinstance(a, Exception):
                    raise a
                return a
            self.addCleanup(heatmap.STOOD_IN.pop, "ES", None)
            return heatmap.fetch_candles("ES", "1m", now, fetch), asked, heatmap.STOOD_IN["ES"]
        reset = ConnectionResetError(10054, "forcibly closed")
        self.assertEqual(run(reset, bar), (bar, ["ESH27.CME"] * 2, None))
        with self.assertLogs("gexsys.heatmap", "WARNING"):
            self.assertEqual(run(reset, reset, bar)[1], ["ESH27.CME"] * 2 + [heatmap.SYMBOL["ES"]])
            self.assertEqual(run(TimeoutError("timed out"), bar)[1], ["ESH27.CME", heatmap.SYMBOL["ES"]])     # not another 20 s

    def test_the_last_trade_is_no_candle_of_its_own(self):
        # Yahoo ends its answer with it: the chart drew that minute twice, the second time as a dash (28 Dec 2026; made-up prices)
        bars = [[600, 10, 12, 9, 11, 40], [660, 11, 13, 10, 12, 0]]
        self.assertEqual(heatmap.split_last(bars + [[702, 11.5, 11.5, 11.5, 11.5, 0]], 60), (bars, [702, 11.5]))
        self.assertEqual(heatmap.split_last(bars + [[720, 12, 12, 12, 12, 0]], 60), (bars, [720, 12]))            # in a minute's very first second
        self.assertEqual(heatmap.split_last(bars, 60), (bars, None))                                            # the newest bar has no volume yet either
        quiet = bars + [[720, 12, 12, 12, 12, 3]]
        self.assertEqual(heatmap.split_last(quiet, 60), (quiet, None))                                           # a minute with one price is a candle
        self.assertEqual(heatmap.split_last([[600, 10, 12, 9, 11, 40], [702, 11.5, 11.5, 11.5, 11.5, 0]], 300), ([[600, 10, 12, 9, 11, 40]], [702, 11.5]))
        self.assertEqual((heatmap.split_last([], 60), heatmap.split_last(bars[:1], 60)), (([], None), (bars[:1], None)))

    def test_a_bar_left_out_is_made_from_its_minutes(self):
        # 27 Dec 2026: Yahoo's 5-minute answer had no bar from 11:45 PM ET to midnight, its 1-minute answer had the trades (made-up prices)
        at = lambda h, mi, d=27: int(datetime(2026, 12, d, h, mi, tzinfo=marketcal.NY).timestamp())
        five = [[at(23, 40), 10, 12, 9, 11, 50], [at(0, 0, 28), 13, 14, 12, 13, 60]]
        ones = [[at(23, 44), 99, 99, 1, 99, 9], [at(23, 45), 11, 13, 11, 12, 4], [at(23, 47), 12, 12.5, 10, 10.5, 6], [at(23, 56), 10.5, 11, 10, 11, 0],
                [at(0, 1, 28), 99, 99, 1, 99, 9], [at(0, 7, 28), 13, 13, 13, 13, 5]]
        made = [[at(23, 45), 11, 13, 10, 10.5, 10], [at(23, 55), 10.5, 11, 10, 11, 0]]
        self.assertEqual(heatmap.fill_from_minutes(five, 300, lambda: ones), [five[0], *made, five[1]])          # what it gave stays as it is
        self.assertEqual(heatmap.fill_from_minutes(five, 300, lambda: []), five)
        shut = [[at(16, 55, 28), 10, 12, 9, 11, 50], [at(18, 0, 28), 13, 14, 12, 13, 60]]
        self.assertEqual(heatmap.fill_from_minutes(shut, 300, lambda: self.fail("asked for nothing")), shut)      # the daily break is no hole

    def test_minutes_left_out_come_from_this_pcs_feed(self):
        # the night to 29 Dec 2026: Yahoo had no minute from 11:59 PM to 12:08 AM ET, this PC's own feed heard them all (made-up prices)
        at = lambda h, mi, d=28: int(datetime(2026, 12, d, h, mi, tzinfo=marketcal.NY).timestamp())
        bar = lambda t, p, last=5: [t, p, p + 2, p - 2, p + 1, last]
        free = [bar(at(16, 59), 990), bar(at(18, 0), 991), bar(at(23, 57), 1000), bar(at(23, 58), 1001), bar(at(0, 2, 29), 1004), bar(at(0, 3, 29), 1005)]
        heard = {t: bar(t, 1003 + i / 10, True) for i, t in enumerate(range(at(23, 58), at(0, 5, 29), 60))} | {at(22, 0): bar(at(22, 0), 1000, True)}
        heard[at(23, 58)][4], heard[at(0, 2, 29)][4] = 1002.2, 1004.8                                           # beside the hole the two agree to a tick or so
        heard[at(0, 0, 29)][5] = False                                                                          # the stream broke off in this one
        asked = []
        def feed(since):
            asked.append(since)
            return sorted(heard.values())
        mine = [at(23, 59), at(0, 1, 29)]
        got, own = heatmap.with_feed(free, feed)
        self.assertEqual((own, asked), (mine, [at(18, 0)]))                                                     # not in the daily break, nor where it did not hear the minutes beside it
        self.assertEqual(got, sorted(free + [[*heard[t][:5], 0] for t in mine]))                                # what Yahoo gave stays, and theirs have no volume
        self.assertEqual(heatmap.with_feed(free[2:4], lambda since: self.fail("asked for nothing")), (free[2:4], []))
        heard[at(23, 58)][4] = 1012.0                                                                           # another contract's prices, 1% off
        self.assertEqual(heatmap.with_feed(free, feed), (free, []))
        self.assertEqual(heatmap.with_feed(free, lambda since: [heard[at(0, 1, 29)]]), (free, []))              # heard neither minute beside it: nobody can say

    def test_an_answer_without_a_bar_is_asked_for_over_a_longer_range(self):
        bar = {"timestamp": [1798640000], "indicators": {"quote": [{"open": [1.0], "high": [2.0], "low": [1.0], "close": [2.0], "volume": [3]}]}}
        none, asked = {"meta": {}, "indicators": {"quote": [{}]}}, []
        def answers(empty):
            def urlopen(req, timeout):
                asked.append(req.full_url.split("range=")[1])
                return io.BytesIO(json.dumps({"chart": {"result": [none if asked[-1] in empty else bar]}}).encode())
            return mock.patch.object(heatmap.urllib.request, "urlopen", urlopen)
        got = [[1798640000, 1.0, 2.0, 1.0, 2.0, 3]]
        for empty, tf, rng, want, tried in (((), "1m", None, got, ["5d"]), (("5d",), "1m", None, got, ["5d", "7d"]), (("5d",), "5m", None, got, ["5d", "10d"]),
                                            (("5d", "7d"), "1m", None, [], ["5d", "7d"]), (("1mo",), "5m", "1mo", [], ["1mo"])):
            asked.clear()
            with answers(empty):
                self.assertEqual((heatmap._fetch("NQH27.CME", tf, rng), asked), (want, tried))

    def test_where_yahoo_has_stopped_this_pcs_feed_goes_on(self):
        """30 Dec 2026: from about 10 AM CT on Yahoo sent no futures candle at all, and every chart was empty."""
        at = lambda h, mi: int(datetime(2026, 12, 30, h, mi, tzinfo=marketcal.NY).timestamp())
        bar = lambda t, v=7: [t, 100, 102, 99, 101, v]
        free, now = [bar(t) for t in range(at(9, 30), at(11, 0), 60)], at(13, 0) + 30
        free[-1] = [free[-1][0], 100, 100.5, 100, 100.5, 1]                                                     # half a minute
        heard = [[t, 100, 102, 99, 101.01, t != at(12, 0)] for t in range(at(9, 0), at(13, 1), 60)]              # the stream broke off at noon
        got, since = heatmap.stand_in(free, lambda lo: [m for m in heard if m[0] >= lo], now)
        self.assertEqual((since, got[:89]), (at(10, 59), free[:89]))                                            # what Yahoo gave stays, but for its half one
        self.assertEqual([c[0] for c in got[89:]], [t for t in range(at(10, 59), at(13, 0), 60) if t != at(12, 0)])      # not the one still running
        self.assertEqual({tuple(c[1:]) for c in got[89:]}, {(100, 102, 99, 101.01, 0)})
        none = lambda lo: self.fail("asked for nothing")
        self.assertEqual(heatmap.stand_in(free, none, at(11, 12)), (free, None))                                # its usual 11 minutes
        shut = free + [bar(t) for t in range(at(16, 0), at(17, 0), 60)]
        self.assertEqual(heatmap.stand_in(shut, none, at(18, 10)), (shut, None))                                # the daily break is no stop
        other = [[*m[:4], 102.1, m[5]] for m in heard]                                                          # another contract's prices, 1% off
        self.assertEqual(heatmap.stand_in(free, lambda lo: other, now), (free, None))
        got, since = heatmap.stand_in([], lambda lo: heard, now)                                                # after a start there is nothing of Yahoo's
        self.assertEqual((since, len(got)), (at(9, 0), 239))
        self.assertEqual(heatmap.stand_in([], lambda lo: [], now), ([], None))

    def test_the_bigger_candles_go_on_with_it_too(self):
        at = lambda h, mi: int(datetime(2026, 12, 30, h, mi, tzinfo=marketcal.NY).timestamp())
        r, now = random.Random(30), at(13, 3) + 20
        ones = [[t, *(lambda o, c: (o, max(o, c) + r.randint(0, 3), min(o, c) - r.randint(0, 3), c))(r.randint(95, 105), r.randint(95, 105)),
                 5 if t < at(11, 2) else 0] for t in range(at(9, 32), at(13, 3), 60)]
        five = [[t, 1, 1, 1, 1, 9] for t in range(at(9, 0), at(11, 5), 300)]                                     # the last one ends in the middle of its minutes
        got, since = heatmap.stand_in_bars(five, 300, {"candles": ones, "feed_from": at(11, 2)}, now)
        self.assertEqual((since, got[:-24]), (at(11, 0), five[:-1]))
        want = []
        for t in range(at(11, 0), at(13, 0), 300):                                                               # 1:00 PM's is still running
            m = [o for o in ones if t <= o[0] < t + 300]
            want.append([t, m[0][1], max(x[2] for x in m), min(x[3] for x in m), m[-1][4], sum(x[5] for x in m)])
        self.assertEqual(got[-24:], want)
        self.assertEqual(heatmap.stand_in_bars([], 300, {"candles": ones, "feed_from": at(11, 2)}, now)[0][0][0], at(9, 35))      # 9:30's lacks minutes
        self.assertEqual(heatmap.stand_in_bars(five, 300, {"candles": ones, "feed_from": None}, now), (five, None))
        self.assertEqual(heatmap.stand_in_bars(five, 300, None, now), (five, None))

    def test_a_hole_of_any_length_is_filled(self):
        t0 = int(datetime(2026, 12, 28, 20, 0, tzinfo=marketcal.NY).timestamp())
        full = [[t0 + 60 * i, 100, 101, 99, 100, 1] for i in range(90)]
        for gone in (1, 60, 61, 80):                                     # until 30 Dec 2026 none of more than an hour
            got, own = heatmap.with_feed(full[:5] + full[5 + gone:], lambda since: [[*m[:5], True] for m in full])
            self.assertEqual((len(own), heatmap.holes(got, 60)), (gone, []), gone)
        free = full[:5] + full[70:]
        self.assertEqual(len(heatmap.holes(heatmap.with_feed(free, lambda since: [])[0], 60)), 1)                # not heard either: named

    def test_minutes_beside_the_break_and_those_of_days_ago(self):
        at = lambda h, mi, d=29: int(datetime(2026, 12, d, h, mi, tzinfo=marketcal.NY).timestamp())
        bar = lambda t, last=5: [t, 1000, 1002, 998, 1001, last]
        full = [bar(t) for t in [*range(at(16, 30), at(17, 0), 60), *range(at(18, 0), at(18, 30), 60)]]
        gone = {at(16, 59), at(18, 0), at(18, 1)}                                                               # 63 minutes on the clock, three of them traded
        free, heard = [b for b in full if b[0] not in gone], [bar(b[0], True) for b in full]
        self.assertEqual(heatmap.with_feed(free, lambda since: heard)[1], sorted(gone))
        asked = []                                                                                              # no longer in memory: out of the files, the half hours beside it too
        def saved(lo, hi):
            asked.append((lo, hi))
            return heard
        got, own = heatmap.with_feed(free, lambda since: [], saved)
        self.assertEqual((own, len(got), asked), (sorted(gone), 60, [(at(16, 29), at(18, 31))]))
        sunday = [bar(at(16, 59, 24)), bar(at(18, 0, 27))]
        self.assertEqual(heatmap.with_feed(sunday, lambda since: self.fail("asked for nothing"), saved), (sunday, []))

    def test_the_vwap_takes_the_feeds_contracts_where_the_exchanges_are_missing(self):
        at = lambda h, mi: int(datetime(2026, 12, 29, h, mi, tzinfo=marketcal.NY).timestamp())
        rng, mins = random.Random(30), range(at(10, 0), at(11, 30), 60)
        heard = {t: rng.randint(50, 200) for t in mins}
        many = {t: round(heard[t] * (1.2 if t < at(10, 45) else 1.5)) for t in mins}                            # the feed's share changes over the day
        none = {at(10, 20), at(11, 10), at(11, 11)}
        cs = [[t, 100, 101, 99, 100, 0 if t in none else many[t]] for t in mins]
        cs[-1][5] = 1                                                                                           # the newest, seconds old
        feed = lambda since: [[t, 100, 101, 99, 100, True, n] for t, n in heard.items()]
        got, k = heatmap.volumes(cs, feed)
        self.assertEqual([t for t, _ in got], sorted(none))
        for t, v in got:
            self.assertLessEqual(abs(v / many[t] - 1), 0.02, t)
        self.assertAlmostEqual(k, 1.5, delta=0.02)
        self.assertEqual(heatmap.volumes(cs, lambda since: [], lambda lo, hi: feed(0)), (got, k))               # out of the files
        self.assertEqual(heatmap.volumes(cs, lambda since: [m[:6] for m in feed(0)]), ([], None))               # no contracts known
        self.assertEqual(heatmap.volumes(cs, lambda since: feed(0)[:9]), ([], None))                            # nine minutes say too little
        self.assertEqual(heatmap.volumes([], feed), ([], None))

    def test_a_bar_with_such_a_minute_is_made_of_all_of_its_minutes(self):
        rng, t0 = random.Random(29), int(datetime(2026, 12, 28, 23, 30, tzinfo=marketcal.NY).timestamp())
        full, p = {}, 1000.0
        for i in range(75):
            o, p = p, p + rng.uniform(-3, 3)
            full[t0 + 60 * i] = [o, max(o, p) + rng.random(), min(o, p) - rng.random(), p, rng.randint(1, 9)]
        def bars(ones, step):
            out = {}
            for t, (o, h, low, c, v) in sorted(ones.items()):
                b = out.setdefault(t - t % step, [o, h, low, c, 0])
                b[1:] = [max(b[1], h), min(b[2], low), c, b[4] + v]
            return [[t, *b] for t, b in sorted(out.items())]
        gone = set(range(t0 + 29 * 60, t0 + 39 * 60, 60))
        yahoo = {t: b for t, b in full.items() if t not in gone}
        ones, own = heatmap.with_feed(bars(yahoo, 60), lambda since: [[t, *b[:4], True] for t, b in full.items()])
        self.assertEqual(own, sorted(gone))
        whole = {t: [*b[:4], 0 if t in gone else b[4]] for t, b in full.items()}
        self.assertEqual(ones, bars(whole, 60))
        # whenever each of the two was asked: the bars at any minute after the hole, the minutes then or up to 6 minutes before. A bar's newest prices are its own
        upto = lambda ones, n: {t: b for t, b in ones.items() if t < t0 + 60 * n}
        for step in (300, 900):
            self.assertNotEqual(bars(yahoo, step), bars(whole, step))
            for n in range(40, 76):
                for old in range(40, n + 1)[-7:]:
                    got = heatmap.fill_from_minutes(bars(upto(yahoo, n), step), step, lambda: bars(upto(whole, old), 60), own)
                    self.assertEqual(got, bars(upto(whole, n), step), (step, n, old))

    def test_a_missing_bar_is_made_once_its_minutes_are_over(self):
        t0 = int(datetime(2026, 12, 28, 20, 0, tzinfo=marketcal.NY).timestamp())
        ones = [[t0 + 60 * i, 100 + i, 101 + i, 99 + i, 100 + i, 1] for i in range(20)]
        five = [[t0, 100, 105, 99, 104, 5], [t0 + 600, 110, 115, 109, 114, 5]]                                  # nothing for 8:05
        self.assertEqual(heatmap.fill_from_minutes(five, 300, lambda: ones[:10]), five)                         # the minute of 8:09 may still go on
        self.assertEqual(heatmap.fill_from_minutes(five, 300, lambda: ones[:11]), [five[0], [t0 + 300, 105, 110, 104, 109, 5], five[1]])

    def test_bad_open_fixed(self):
        # the real 2026-10-30 15:00 ET NQ 5m bar: Yahoo's open (= high) was a stale 29562, the market ~28240
        bars = [[0, 28250.0, 28262.0, 28228.0, 28234.5], [300, 29562.0, 29562.0, 28283.25, 28307.75],
                [600, 28307.75, 28320.0, 28290.0, 28300.0]] + [[900 + 300 * i, 28300.0, 28330.0, 28290.0, 28310.0] for i in range(20)]
        out = heatmap.clean_candles([b[:] for b in bars])
        self.assertEqual(out[1], [300, 28234.5, 28307.75, 28234.5, 28307.75])
        self.assertEqual(out[0], bars[0])
        self.assertEqual(out[2:], bars[2:])

    def test_real_spike_kept(self):
        # a headline spike opens at the market and reverses inside the bar (NQ 2025-04-07 14:00 ET-like): kept as is
        bars = [[300 * i, 17200.0, 17260.0, 17180.0, 17240.0] for i in range(20)]
        bars[10] = [3000, 17273.0, 18361.5, 17163.0, 17658.5]
        bars[11] = [3300, 17658.0, 17700.0, 17500.0, 17550.0]
        self.assertEqual(heatmap.clean_candles([b[:] for b in bars]), bars)

    def test_profile_saved_and_read_back(self):
        # the synthetic chain is dated 2026-10-20: the worker's age-based cleanup must not delete it by the wall clock
        with tempfile.TemporaryDirectory() as tmp, mock.patch("gexsys.storage.SnapshotStore.prune"):
            w = MarketWorker(synth_cfg(tmp))
            w.step()
            s = w.result["summary"]
            h = s["heat"]
            self.assertLessEqual(h["base"], s["ref_price"] * (1 - HEAT_WINDOW) + h["w"])
            lo, hi = h["base"] - h["w"] / 2, h["base"] + (len(h["v"]) - 0.5) * h["w"]
            inside = sum(r["net"] for r in w.result["by_strike"] if lo <= r["strike"] < hi)     # the same refresh's strikes
            self.assertAlmostEqual(sum(h["v"]) * 1e6, inside, delta=1e5 * len(h["v"]))
            # and strike by strike, lowest first: only those under 2% of the largest are left out
            net = {r["strike"]: r["net"] / 1e6 for r in w.result["by_strike"] if lo <= r["strike"] < hi}
            most = max(map(abs, net.values()))
            self.assertEqual(h["k"], sorted(k for k, v in net.items() if abs(v) >= HEAT_SHARE * most))
            self.assertGreater(len(h["k"]), 3)
            for k, g in zip(h["k"], h["g"], strict=True):
                self.assertAlmostEqual(g, net[k], delta=0.051)
            t0 = datetime.fromisoformat(s["asof"])
            out = heatmap.build(w, "5m", candles=[[int((t0 - timedelta(minutes=10)).timestamp()), 1, 2, 0.5, 1.5]])
            self.assertEqual(len(out["columns"]), 1)
            c = out["columns"][0]
            self.assertEqual((c["base"], c["w"], c["v"], c["k"], c["g"]), (h["base"], h["w"], h["v"], h["k"], h["g"]))
            self.assertNotIn("rel", c)
            self.assertEqual((h["half"], c["half"]), ("up", "up"))         # which row has a strike halfway: one saved before says nothing
            self.assertIsNotNone(c["zg"] if s.get("zero_gamma") else 0)
            # candles long before the GEX history are dropped, but the last two days of price action stay
            bar = lambda h: [int((t0 + timedelta(hours=h)).timestamp()), 1, 2, 0.5, 1.5]
            trimmed = heatmap.build(w, "5m", candles=[bar(-72), bar(-40), bar(-2), bar(1)])
            self.assertEqual(([c[0] for c in trimmed["candles"]], trimmed["last"]), ([bar(-40)[0], bar(-2)[0], bar(1)[0]], None))
            at = bar(1)[0] + 162
            told = heatmap.build(w, "5m", candles=[bar(-2), bar(1), [at, 1.25, 1.25, 1.25, 1.25, 0]])
            self.assertEqual(([c[0] for c in told["candles"]], told["last"]), ([bar(-2)[0], bar(1)[0]], [at, 1.25]))
            # a snapshot older than the first candle is left out
            later = heatmap.build(w, "5m", candles=[[int((t0 + timedelta(hours=3)).timestamp()), 1, 2, 0.5, 1.5]])
            self.assertEqual(later["columns"], [])

    def test_columns_are_capped(self):
        with tempfile.TemporaryDirectory() as tmp:
            from pathlib import Path
            day = Path(tmp) / "20261023"
            day.mkdir()
            t = datetime(2026, 10, 23, 13, tzinfo=timezone.utc)
            for i in range(heatmap.MAX_COLUMNS + 50):
                ts = t + timedelta(seconds=i)
                (day / f"{ts:%H%M%S}_{i:06d}.json").write_text(json.dumps({"asof": ts.isoformat(), "status": "OK",
                                                                            "heat": {"base": 0, "w": 1, "v": [1]}}))
            cols = heatmap.columns_from(Path(tmp), t - timedelta(hours=1))
            self.assertNotIn("half", cols[0])
            self.assertLessEqual(len(cols), heatmap.MAX_COLUMNS + 1)
            self.assertEqual(cols[-1]["t"], int((t + timedelta(seconds=heatmap.MAX_COLUMNS + 49)).timestamp()))   # newest kept


if __name__ == "__main__":
    unittest.main()
