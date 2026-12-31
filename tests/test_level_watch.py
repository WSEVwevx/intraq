"""gexpro/level_watch.py: what the pages are told of price at the lines, from saved calculations and minutes. Made-up numbers: NQ at 27,000 with
an expected move of 200, no offset, so far is 20 points, at 2, back 50 and past 10."""
import json
import tempfile
import unittest
import unittest.mock
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

from gexpro import heavy_trial as T, level_watch as W
from gexsys import marketcal
from tests.test_heavy import summary

UTC, NY = timezone.utc, marketcal.NY
DAY = date(2026, 12, 29)


def et(day, h, m=0, s=0):
    return datetime(2026, 12, day, h, m, s, tzinfo=NY)


def save(root, at, calls=((27000, .2),), puts=((26800, .1),), market="NQ", **more):
    t = at.astimezone(UTC)
    f = root / f"{market}-TRADIER" / f"{t:%Y%m%d}" / f"{t:%H%M%S}_000000.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    s = summary(t, calls=calls, puts=puts, factor=1.0, zero_gamma={"price": None}, call_wall={"price": 27000}, put_wall={"price": 26800}, **more)
    s["futures_map"].update(offset=0.0, futures_ref_mode=f"measured {market}H27.CME")
    s["extras"]["expected_move"].update(daily_def="close_v1", daily_iv_expiry=more.get("of", "2026-12-29"), daily_iv=.2)
    s["extras"]["nearest"] = {"ranked": {"call": [{"price": 27000}], "put": [], "abs": []}}
    s["saved"] = (t + timedelta(seconds=30)).isoformat()
    f.write_text(json.dumps(s), encoding="utf-8")


def path(start, *ranges):
    """Minutes from `start` (ET): (low, high) each, one after the other."""
    t = int(start.timestamp())
    return [[t + 60 * i, (lo + hi) / 2, hi, lo, (lo + hi) / 2, 5] for i, (lo, hi) in enumerate(ranges)]


class TheDayOnShow(unittest.TestCase):
    def test_after_the_halt_it_stays_until_the_futures_open_again(self):
        shown = lambda *a: marketcal.shown_day(et(*a)).day
        self.assertEqual([shown(28, 9), shown(28, 17, 30), shown(28, 17, 59), shown(28, 18), shown(29, 3)], [28, 28, 28, 29, 29])
        self.assertEqual([shown(24, 18, 30), shown(26, 12), shown(27, 17, 59), shown(27, 18)], [24, 24, 24, 28])       # Christmas and a weekend
        self.assertEqual(marketcal.shown_day(datetime(2027, 1, 15, 18, 30, tzinfo=NY)), date(2027, 1, 15))
        self.assertEqual(marketcal.shown_day(datetime(2027, 1, 17, 18, 0, tzinfo=NY)), date(2027, 1, 19))              # Martin Luther King Day

    def test_when_its_futures_really_open(self):
        self.assertEqual(marketcal.globex_open(date(2026, 12, 28)), et(27, 18))                                         # its name begins on Christmas Eve
        self.assertEqual(marketcal.globex_open(DAY), et(28, 18))


class TheMinutes(unittest.TestCase):
    now = et(29, 10, 12, 30).timestamp()
    m = lambda self, i: int(et(29, 10).timestamp()) + 60 * i

    def go(self, free, feed, built=None, now=None):
        lo, hi = (t.timestamp() for t in marketcal.globex_day(DAY))
        done, open_, live = W.minutes([[self.m(i), 1, 1, 1, 1, 9] for i in free], self.now if built is None else built,
                                      [[self.m(i), 2, 2, 2, 2, whole] for i, whole in feed], now or self.now, lo, hi)
        return [((b[0] - self.m(0)) // 60, b[1]) for b in done], [(b[0] - self.m(0)) // 60 for b in open_], live

    def test_a_free_one_where_there_is_one_then_the_feeds(self):
        self.assertEqual(self.go([0, 1, 2], [(1, True), (2, True), (3, True), (4, False), (12, True)]), ([(0, 1), (1, 1), (2, 2), (3, 2)], [12], True))

    def test_the_newest_free_one_counts_once_it_is_whole(self):
        self.assertEqual(self.go([0, 1], [])[0], [(0, 1), (1, 1)])
        self.assertEqual(self.go([0, 1], [], built=self.m(1) + 659)[0], [(0, 1)])

    def test_a_minute_can_change_for_five_seconds_more(self):
        two = [(11, True), (12, True)]
        self.assertEqual(self.go([], two, now=self.m(12) + 4)[1], [11, 12])
        self.assertEqual(self.go([], two, now=self.m(12) + 5)[:2], ([(11, 2)], [12]))

    def test_without_the_feed_it_says_so(self):
        self.assertEqual(self.go([0, 1, 2], [])[2], False)
        self.assertEqual(self.go([], []), ([], [], False))

    def test_only_the_days_own(self):
        lo, hi = (t.timestamp() for t in marketcal.globex_day(DAY))
        self.assertEqual(W.minutes([[lo - 60, 1, 1, 1, 1, 1], [lo, 1, 1, 1, 1, 1], [hi, 1, 1, 1, 1, 1]], hi + 900, [], hi + 900, lo, hi)[0], [[lo, 1, 1, 1, 1]])


class Answer(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root, self.now, self.free, self.feed = Path(d.name), et(29, 10, 30), [], []
        w = NS(key="NQ-TRADIER", store=NS(root=self.root / "snapshots"), result=None)
        self.w = W.LevelWatch(self.root, lambda: {"NQ-TRADIER": w}, NS(last=lambda *a: None if self.free is None else {"candles": self.free, "built": self.now.isoformat()}),
                              NS(minutes=lambda m, since: self.feed), clock=lambda: self.now.timestamp())
        for h, m in ((9, 45), (10, 0), (10, 15)):
            save(self.root / "snapshots", et(29, h, m))

    def night(self, *ranges):
        """The free minutes from the reopening on, far from every line, and `ranges` as the last of them."""
        lo = marketcal.globex_open(DAY)
        n = int((self.now - lo).total_seconds() // 60) - 11 - len(ranges)
        return path(lo, *[(27100, 27110)] * n, *ranges)

    def ask(self, **q):
        code, x = self.w.routes()["/api/level-watch"]({k: [v] for k, v in q.items()})
        self.assertEqual(code, 200, x)
        return x

    def test_a_visit_from_the_feed_and_how_it_ended(self):
        self.feed = [[*b[:5], True] for b in path(et(29, 10, 20), (27025, 27040), (27001, 27026), (26995, 27010), (27005, 27050))]
        x = self.ask(market="NQ")
        v = x["visits"][0]
        self.assertEqual({k: v[k] for k in ("strike", "price", "from", "n", "ended", "far", "turned", "through", "side", "share", "title")},
                         {"strike": 27000, "price": 27000.0, "from": "above", "n": None, "ended": "turned", "far": 26995.0, "turned": 27050.0, "through": 26990.0,
                          "side": "call", "share": .2, "title": True})
        self.assertEqual((v["at"], v["end"]), (et(29, 10, 21).timestamp(), et(29, 10, 23).timestamp()))
        self.assertEqual([(t["names"], t["at"], t["ended"]) for t in x["tests"]], [(["C1", "CW"], v["at"], "turned")])
        self.assertEqual((x["day"], x["live"], x["stopped"]["why"], x["watched"], x["band"]), ("2026-12-29", True, "price", [4, 4], 40))      # quiet since 10:24
        self.assertEqual({k: x["heaviest"][k] for k in ("strike", "price", "share", "side", "visit")}, {"strike": 27000, "price": 27000.0, "share": .2, "side": "call", "visit": 0})

    def test_the_running_minute_leaves_nothing_behind(self):
        whole = [[*b[:5], True] for b in path(et(29, 10, 27), (27025, 27040), (27025, 27040), (27025, 27040), (27001, 27030))]
        self.feed = whole[:3]
        self.assertEqual((self.ask()["visits"], self.ask()["next"]), ([], [26802.0, 27002.0]))       # where a trade would change something
        self.now, self.feed = et(29, 10, 30, 40), whole
        x = self.ask()
        self.assertEqual([(v["ended"], v["at"]) for v in x["visits"]], [(None, et(29, 10, 30).timestamp())])
        self.assertEqual(x["next"], [26802.0, 26989.75, 27050.0])                                    # the first price past 26,990
        self.assertIsNone(x["stopped"])
        self.feed[-1][3] = 27003.0                                                                   # a price that was taken back
        self.assertEqual(self.ask()["visits"], [])

    def test_a_free_minute_takes_the_feeds_place(self):
        self.feed = [[*b[:5], True] for b in path(et(29, 10, 5), (27025, 27040), (27003, 27026), (27005, 27020))]
        self.assertEqual(self.ask()["visits"], [])
        self.now, self.free = et(29, 10, 31), path(et(29, 10, 5), (27025, 27040), (27002, 27026), (27005, 27020))
        self.assertEqual(len(self.ask()["visits"]), 1)

    def test_what_stops_it_is_named(self):
        self.assertEqual(self.ask()["stopped"], {"why": "price", "since": None})
        self.now = et(29, 11, 0)
        self.assertEqual(self.ask()["stopped"], {"why": "levels", "since": et(29, 10, 55).timestamp()})
        save(self.root / "snapshots", et(29, 11, 30))                                                # the PC woke up: a new one, which counts from the next minute on
        self.now = et(29, 11, 30, 20)
        self.assertEqual(self.ask()["stopped"], {"why": "levels", "since": et(29, 10, 55).timestamp()})
        self.now, self.free = et(29, 17, 30), path(et(29, 10, 5), (27025, 27040))
        self.assertEqual(self.ask()["stopped"], {"why": "over", "since": et(29, 17).timestamp()})
        self.free = []
        self.assertEqual(self.ask(day="2026-12-21")["stopped"], {"why": "price", "since": None})      # a day of which nothing is known is not simply over
        self.now = et(30, 9, 0)                                                                      # nothing saved for that day yet
        x = self.ask()
        self.assertEqual((x["stopped"], x["heaviest"], x["lines"], x["after"], x["asof"]), ({"why": "levels", "since": None}, None, [], None, None))

    def test_another_day_is_counted_from_its_own(self):
        self.now, self.free = et(30, 9, 0), path(et(29, 10, 5), (27025, 27040), (27001, 27026), (26985, 27010))
        x = self.ask(day="2026-12-29")
        self.assertEqual((x["day"], [(v["ended"], v["n"]) for v in x["visits"]], x["live"]), ("2026-12-29", [("through", None)], False))
        self.assertEqual(self.ask(day="2027-03-01")["day"], "2026-12-30")                            # never one that is still to come

    def test_visits_are_numbered_when_the_day_was_watched_from_its_start_on(self):
        for h in range(18, 24):
            for m in (0, 30):
                save(self.root / "snapshots", et(28, h, m))
        for h in range(0, 10):
            for m in (0, 30):
                save(self.root / "snapshots", et(29, h, m))
        twice = ((27025, 27040), (27001, 27026), (27005, 27060), (27025, 27040), (27001, 27026))
        self.free = self.night(*twice)
        x = self.ask()
        self.assertEqual([v["n"] for v in x["visits"]], [1, 2])
        self.assertEqual([v["n"] for v in x["tests"]], [1, 2])
        self.free = self.free[60:]                                                                   # the first hour is not known: there may have been more
        self.assertEqual([v["n"] for v in self.ask()["visits"]], [None, None])

    def test_the_day_begins_when_the_futures_reopen(self):
        self.now = et(28, 9, 0)
        self.assertEqual(self.ask()["from"], et(27, 18).timestamp())                                  # a Monday's on Sunday
        self.now = datetime(2027, 1, 19, 9, 0, tzinfo=NY)
        self.assertEqual((self.ask()["day"], self.ask()["from"]), ("2027-01-19", datetime(2027, 1, 17, 18, 0, tzinfo=NY).timestamp()))      # a holiday on the Monday

    def test_the_heaviest_line_has_one_price(self):
        self.feed = [[*b[:5], True] for b in path(et(29, 10, 27), (27025, 27040), (27001, 27026))]
        s = self.root / "snapshots" / "NQ-TRADIER" / "20261229" / "151500_000000.json"
        x = json.loads(s.read_text(encoding="utf-8"))
        save(self.root / "snapshots", et(29, 10, 29))
        f = s.with_name("152900_000000.json")
        f.write_text(json.dumps(dict(x, asof=et(29, 10, 29).astimezone(UTC).isoformat(), futures_map=dict(x["futures_map"], offset=1.5))), encoding="utf-8")
        got = self.ask()
        self.assertEqual((got["heaviest"]["price"], next(y["price"] for y in got["lines"] if y["title"]), got["visits"][0]["price"], got["visits"][0]["ended"]),
                         (27001.5, 27001.5, 27000.0, None))                                          # the visit under way keeps the price it began with

    def test_cancelled_is_what_the_rule_leaves_out(self):
        for m in (16, 20):                                                                           # the named line's own strike is one beside the name now, 50 from the put line
            save(self.root / "snapshots", et(29, 10, m), calls=((27025, .1),), puts=((26975, .06),))
        self.now = et(29, 10, 25)
        x = self.ask()
        self.assertEqual([(y["strike"], y["title"], y["across"]) for y in x["lines"]], [(27000, True, None), (26975, False, None)])
        self.assertEqual(x["heaviest"]["side"], "call")
        for m in (24, 28):
            save(self.root / "snapshots", et(29, 10, m), calls=((27025, .1),), puts=((27000, .06),))
        self.now = et(29, 10, 31)
        self.assertEqual([(y["strike"], y["title"], y["across"] and y["across"]["cancels"]) for y in self.ask()["lines"]], [(27025, True, True), (27000, False, True)])

    def test_just_started_it_says_so_instead_of_a_first_visit(self):
        self.free = None
        code, x = self.w.routes()["/api/level-watch"]({})
        self.assertEqual((code, x["why"]), (503, "INTRAQ has just started and this part is not ready yet"))

    def test_another_contracts_candles_are_not_the_levels(self):
        self.addCleanup(W.heatmap.STOOD_IN.clear)
        self.now, self.free = et(29, 10, 31), path(et(29, 10, 5), (27025, 27040), (27001, 27026))
        self.assertEqual(len(self.ask()["visits"]), 1)
        self.free = path(et(29, 10, 5), (26825, 26840), (26801, 26826))
        W.heatmap.STOOD_IN["NQ"] = "NQH27.CME HTTP 404"
        with unittest.mock.patch.object(W.marketcal, "roll_week", return_value=True):
            self.now = et(29, 10, 32)
            self.assertEqual([v["strike"] for v in self.ask()["visits"]], [27000])                    # the last good ones stay
        self.now = et(29, 10, 33)
        self.assertEqual([v["strike"] for v in self.ask()["visits"]], [26800])                        # outside a roll week it is the same contract

    def test_closed_early_is_no_missing_price(self):
        self.now, self.free = et(24, 14, 0), path(et(24, 13, 10), *[(27025, 27040)] * 5)
        self.assertEqual(self.ask()["stopped"], {"why": "closed", "since": et(24, 13, 15).timestamp()})

    def test_a_damaged_file_of_the_trial_leaves_the_watch_alone(self):
        folder = self.root / "registered"
        folder.mkdir()
        (folder / "heavy_lines_lookback.json").write_text('{"heavy": [1,', encoding="utf-8")
        with self.assertLogs("gexpro.level_watch", "ERROR") as said:
            x = [self.ask(), self.ask()][1]
        self.assertEqual((len(said.output), x["trial"]["last"], x["trial"]["error"][:15], x["day"]), (1, None, "JSONDecodeError", "2026-12-29"))
        self.assertEqual(self.w.sources()[0]["error"], x["trial"]["error"])
        (folder / "heavy_lines_lookback.json").write_text('{"heavy": [1, 2]}', encoding="utf-8")
        self.assertEqual((self.ask()["trial"]["error"], self.ask()["trial"]["look_back"]), (None, {"heavy": [1, 2]}))

    def test_a_file_held_for_a_moment_is_read_again_a_minute_later(self):
        with unittest.mock.patch.object(T, "state_of", side_effect=PermissionError("held")), self.assertLogs("gexpro.level_watch", "ERROR"):
            self.assertEqual(self.ask()["trial"]["error"], "PermissionError: held")
        self.now += timedelta(minutes=1)                                                               # no file has changed
        self.assertIsNone(self.ask()["trial"]["error"])

    def test_what_it_cannot_answer(self):
        ask = self.w.routes()["/api/level-watch"]
        self.assertEqual([ask({"market": ["ES"]})[0], ask({"market": ["CL"]})[0], ask({"day": ["today"]})[0]], [404, 404, 400])

    def test_the_lines_with_what_they_are_made_of(self):
        part = lambda k: {"price": k, "strikes": [k], "own": 100, "against": 10, "ends": ["2026-12-29T21:00:00+00:00", .8], "top": [["NDXP", "2026-12-29T21:00:00+00:00", k, 9, 0, .8]]}
        save(self.root / "snapshots", et(29, 10, 20), calls=((27000, .2), (27100, .05)), puts=((26800, .1), (27020, .15)),
             heavy={"next": "2026-12-29T21:00:00+00:00", "after": {"call": [[27100, .3], [27000, .01]], "put": []}, "call": [part(27000), part(27100)], "put": [part(26800), None]})
        x = self.ask()
        self.assertEqual([(y["strike"], y["title"], y["across"] and (y["across"]["strike"], y["across"]["cancels"]), y["after"], y["made"] and y["made"]["own"]) for y in x["lines"]],
                         [(27000, True, (27020, True), .01, 100), (27020, False, (27000, True), 0, None), (26800, False, None, 0, 100), (27100, False, None, .3, 100)])
        self.assertEqual(x["after"], {"at": "2026-12-29T21:00:00+00:00", "heaviest": {"strike": 27100, "price": 27100.0, "share": .3, "side": "call"}})
        self.assertEqual(x["heaviest"]["share"], None)                                               # the two at its place take each other away

    def test_when_the_open_interest_of_its_largest_contract_came(self):
        later, far = "2026-12-30T21:00:00+00:00", "2027-01-15T14:30:00+00:00"
        part = lambda k, settles, p: {"price": k, "strikes": [k], "own": 100, "against": 0, "ends": [settles, p], "top": [["NDX", settles, k, 900, 40, p]]}
        save(self.root / "snapshots", et(29, 10, 20), calls=((27000, .2), (27100, .15), (27200, .12), (27300, .11), (27400, .05)), puts=((26800, .1),),
             heavy={"next": far, "after": {"call": [], "put": []}, "call": [part(27000, far, .8), part(27100, far, .4), part(27200, later, .9), part(27300, far, .5), part(27400, far, .9)], "put": [part(26800, far, .9)]})
        block = [900, 850, "2026-12-17", "2026-12-18", [["C", 26000]], 870]
        self.w._came = {"NDX": {"from": "2026-12-01", "to": "2026-12-28", "sessions": 19, "came": {"NDX 2027-01-15 C 27000": block, "NDX 2027-01-15 C 27100": [900, 800], "NDX 2027-01-15 C 27300": [900]}}}
        made = {y["strike"]: y["made"] for y in self.ask()["lines"]}
        self.assertEqual({k: x["mostly"] for k, x in made.items()}, {27000: True, 26800: True, 27100: False, 27200: False, 27300: True, 27400: True})      # 30 Dec is the second session from now
        self.assertEqual({k: x["top"][0][6] for k, x in made.items()}, {27000: {"kind": "one", "n": 870, "on": "2026-12-18", "like": [["C", 26000]]}, 27100: {"kind": "old", "n": 800, "since": "2026-12-01"},
                                                                        27200: None, 27300: {"kind": "several"}, 27400: None, 26800: None})
        self.w._came["NDX"]["to"] = "2026-12-23"                                                     # the files stopped: what is open now is not in them
        self.assertEqual({y["made"]["top"][0][6] and 1 for y in self.ask()["lines"]}, {None})

    def test_the_fund_that_says_it_sold_its_largest_contract(self):
        far, asked = "2027-01-15T14:30:00+00:00", []
        part = lambda k, n=900: {"price": k, "strikes": [k], "own": 100, "against": 0, "ends": [far, .8], "top": [["NDX", far, k, n, 0, .8], ["NDX", far, k + 10, 5, 0, .1]]}
        save(self.root / "snapshots", et(29, 10, 20), calls=((27000, .2), (27100, .15)), puts=((26800, .1),), heavy={"next": far, "after": {"call": [], "put": []}, "call": [part(27000), part(27100, 800)], "put": [None]})
        self.assertEqual({y["made"] and y["made"]["holder"] for y in self.ask()["lines"]}, {None})      # an app without the lists: nobody is named
        self.w.holder = lambda top, side, d: asked.append((top, side, d)) or ({"fund": "ABCD"} if top[3] == 900 else None)
        self.assertEqual({y["strike"]: y["made"] and y["made"]["holder"] for y in self.ask()["lines"]}, {27000: {"fund": "ABCD"}, 27100: None, 26800: None})
        self.assertEqual(asked, [(["NDX", far, 27000, 900, 0, .8], "call", date(2026, 12, 29)), (["NDX", far, 27100, 800, 0, .8], "call", date(2026, 12, 29))])

    def test_every_line_that_had_the_name(self):
        for m in (20, 24, 28):
            save(self.root / "snapshots", et(29, 10, m), calls=((27000, .1), (27200, .2)))
        self.now = et(29, 10, 40)
        x = self.ask()
        self.assertEqual([(n["strike"], n["price"], n["side"], n["share"], n["why"], n["since"]) for n in x["names"]],
                         [(27000, 27000.0, "call", .2, "first", et(29, 9, 46).timestamp()), (27200, 27200.0, "call", .2, "heavier", et(29, 10, 31).timestamp())])
        self.assertEqual((x["heaviest"]["strike"], x["heaviest"]["since"]), (27200, et(29, 10, 31).timestamp()))

    def test_its_price_each_time_the_futures_ratio_moved_it(self):
        for m, off in ((20, 1.5), (24, 1.5), (28, -2.0)):
            save(self.root / "snapshots", et(29, 10, m), calls=((27000, .2),))
            f = sorted((self.root / "snapshots" / "NQ-TRADIER").rglob("*.json"))[-1]
            s = json.loads(f.read_text(encoding="utf-8")); s["futures_map"]["offset"] = off; f.write_text(json.dumps(s), encoding="utf-8")
        self.now = et(29, 10, 40)
        n, = self.ask()["names"]
        self.assertEqual((n["price"], [p for _, p in n["path"]]), (27000.0, [27000.0, 27001.5, 26998.0]))      # the same price twice is written once
        self.assertEqual([round(t - et(29, 10).timestamp()) for t, _ in n["path"][1:]], [21 * 60, 29 * 60])       # from the minute after it was saved, as every level here

    def test_the_trial_is_told_by_its_count_alone(self):
        x = self.ask()["trial"]
        self.assertEqual((x["have"], x["need"], x["result"], x["says"], x["look_back"], x["from"]), (0, 300, None, None, None, "2027-01-04"))
        (self.root / "registered").mkdir()
        (self.root / "registered" / "heavy_lines_lookback.json").write_text('{"heavy": [1, 2]}', encoding="utf-8")
        self.assertEqual(self.ask()["trial"]["look_back"], {"heavy": [1, 2]})


class TheTrialsDays(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root, self.now, self.arc = Path(d.name), et(30, 12), {}
        self.w = W.LevelWatch(self.root, dict, None, pulled=lambda: self.now, clock=lambda: self.now.timestamp(), archived=lambda day: self.arc)

    def test_the_health_row_before_and_after_its_first_day(self):
        self.assertEqual(self.w.sources()[0]["note"], "the first day is Mon 4 Jan 2027")
        self.now = datetime(2027, 1, 4, 17, 20, tzinfo=NY)
        self.assertEqual(self.w.close_days(), [])
        row = self.w.sources()[0]
        self.assertEqual((row["last_ok"], row["error"], row["note"]), (None, None, "0 of 300 visits on 0 days; 2027-01-04 waits for its minutes or the cloud's captures"))
        self.arc = {"NQ": [], "ES": []}
        self.assertEqual(self.w.close_days(), [date(2027, 1, 4)])
        row = self.w.sources()[0]
        self.assertEqual((row["last_ok"], row["note"]), (self.now.astimezone(UTC).isoformat(), "0 of 300 visits on 0 days"))

    def test_a_failure_is_told_and_tried_again(self):
        def broken(day):
            raise OSError("no git here")
        self.now, self.w.archived = datetime(2027, 1, 4, 18, tzinfo=NY), broken
        with self.assertLogs("gexpro.level_watch", "ERROR"):
            self.assertEqual(self.w.close_days(), [])
        self.assertEqual(self.w.sources()[0]["error"], "OSError: no git here")
        self.w.archived = lambda day: {"NQ": [], "ES": []}
        self.w.close_days()
        self.assertIsNone(self.w.sources()[0]["error"])

    def test_when_open_interest_came_is_read_from_the_files_here_and_kept_when_that_fails(self):
        self.w.arrived()
        self.assertEqual(self.w._came, {})                                                           # no files on this PC
        self.w._came = {"NDX": 1}
        with unittest.mock.patch.object(W.arrivals, "kept", side_effect=OSError("no disk")), self.assertLogs("gexpro.level_watch", "ERROR"):
            self.w.arrived()
        self.assertEqual(self.w._came, {"NDX": 1})

    def test_the_hosted_copy_has_none(self):
        self.assertEqual(self.w.build_static(self.root, self.root), {})
        self.assertEqual(T.closed(self.root), [])


if __name__ == "__main__":
    unittest.main()
