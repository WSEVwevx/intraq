"""The Cockpit's Auction view (gexpro/auction.py, dashboard/js/auction.js): value by hand on small examples, a made-up week against the recount of
tools/verify_auction.py, heavy trading at a new low or high, and the picture's clock and words in node. All prices are made up."""
import gzip
import json
import random
import subprocess
import tempfile
import unittest
import unittest.mock
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS

from gexpro import auction as A
from gexsys import marketcal
from tools import verify_auction as V

ROOT = Path(__file__).resolve().parents[1]
MON, TUE = date(2026, 12, 7), date(2026, 12, 8)


def bar(t, low, high, volume, o=None, c=None):
    return [int(t), low if o is None else o, high, low, high if c is None else c, volume]


def week(seed=3, last=TUE, until=None):
    """Made-up minutes of three futures days up to `last`."""
    r, out, p = random.Random(seed), [], 20000.0
    for d in (date(2026, 12, 4), MON, TUE):
        a, z = (t.timestamp() for t in marketcal.globex_day(d))
        for t in range(int(a), int(z), 60):
            o = p
            path = [o] + [o + r.randrange(-24, 25) / 4 for _ in range(3)]
            p = path[-1]
            out.append([t, o, max(path), min(path), p, r.choice([0, None] if r.random() < .01 else [r.randrange(100, 260)])])
    return [b for b in out if until is None or b[0] + 60 <= until]


def feed(bars, d, seed=5, bursts=range(20, 330, 6)):
    """Made-up trades of session d at those minutes' prices, some minutes with a heavy end: {minute: [[ms, price, size, bid, ask]]}."""
    r, (_, o, c), out = random.Random(seed), A.limits(d), {}
    for i, b in enumerate(b for b in bars if o <= b[0] < c):
        n = [[(b[0] + s) * 1000, b[3] + r.randrange(0, round((b[2] - b[3]) * 4) + 1) / 4, r.randrange(1, 9), 0, 0] for s in range(0, 60, 2)]
        n += [[(b[0] + 59) * 1000, x, 4, 0, 0] for x in (b[2], b[3])] + ([[(b[0] + 58) * 1000, r.choice((b[2], b[3])), 900, 0, 0]] if i in bursts else [])
        out[b[0]] = n
    return out


def save(folder, trades, market="NQ", each=1):
    """As LiveStream.save_futures keeps them, a file for each minute."""
    for t, rows in trades.items():
        at = datetime.fromtimestamp(t + 60, marketcal.NY)
        f = Path(folder) / f"{at.date()}" / f"{at:%H%M%S}.json.gz"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(gzip.compress(json.dumps({"saved_at": at.isoformat(), "since": None, "NQ": rows if market == "NQ" else [], "ES": rows if market == "ES" else []}).encode()))


class Value(unittest.TestCase):
    def test_a_minutes_volume_lies_evenly_on_its_ticks(self):
        self.assertEqual(A.by_price([bar(0, 108.0, 111.75, 160)], 10), {10: 80, 11: 80})          # 8 ticks of 16 in each row
        self.assertEqual(A.by_price([bar(0, 100.0, 109.75, 40), bar(60, 105.0, 105.0, 3), bar(120, 90.0, 99.0, None)], 10), {10: 43})
        self.assertAlmostEqual(sum(A.by_price([bar(0, 99.25, 131.5, 777)], 10).values()), 777)

    def test_value_by_hand(self):
        for v, want in (({0: 5, 1: 10, 2: 40, 3: 20, 4: 20, 5: 5}, (2, 2, 4)),                      # 40, then the row above twice: 80 of 100
                        ({0: 20, 1: 50, 2: 20, 3: 10}, (0, 1, 2)),                                 # equal on both sides: both
                        ({0: 30, 1: 10, 2: 30, 3: 10, 4: 20}, (0, 2, 3)),                          # two with the most: the one nearer the middle
                        ({0: 5, 1: 30, 2: 10, 3: 30, 4: 5}, (1, 1, 3)),                            # as near as each other: the lower
                        ({0: 100, 1: 1}, (0, 0, 0)), ({7: 3}, (7, 7, 7))):
            self.assertEqual(A.value(v), want, v)

    def test_a_second_center_is_heavy_and_apart(self):
        self.assertEqual(A.second({0: 100, 4: 95, 8: 91}, 0), 4)
        self.assertIsNone(A.second({0: 100, 3: 99, 9: 89}, 0))

    def test_the_edges_go_no_further_than_price_went(self):
        got = A.area([bar(0, 101.25, 108.5, 100)], 10)
        self.assertEqual((got["low"], got["most"], got["high"], got["two"], got["rows"], got["contracts"]), (101.25, 105, 108.5, None, [[100, 100]], 100))
        self.assertIsNone(A.area([bar(0, 101.25, 108.5, None)], 10))


class Session(unittest.TestCase):
    def test_only_the_cash_session_counts(self):
        _, o, c = A.limits(MON)
        flat = [bar(t, 100, 102, 10) for t in range(int(o), int(c), 60)]
        got = A.session([bar(o - 60, 50, 60, 9e6), *flat, bar(c, 200, 210, 9e6)], MON, 2.0)
        self.assertEqual((got["top"], got["bottom"], got["value"]["contracts"], got["whole"], got["steps"][0][0], len(got["steps"])), (102, 100, 3900, True, o + 1800, 73))
        self.assertFalse(A.session(flat[:300], MON, 2.0)["whole"])                                 # not over yet
        self.assertFalse(A.session(flat[:200] + flat[260:], MON, 2.0)["whole"])                    # an hour of it is missing

    def test_an_early_close_ends_it(self):
        eve = date(2026, 12, 24)
        self.assertEqual((A.limits(eve)[2] - A.limits(eve)[1]) / 3600, 3.5)

    def test_the_first_hour_and_when_price_left_it(self):
        _, o, _ = A.limits(MON)
        cash = [bar(o + 60 * i, 100, 110, 10) for i in range(70)] + [bar(o + 4200, 99, 111, 10), bar(o + 4260, 98, 112, 10)]
        self.assertEqual(A.session(cash, MON, 2.0)["hour"], {"low": 100, "high": 110, "over": True, "above": o + 4200, "below": o + 4200})
        self.assertFalse(A.session(cash[:59], MON, 2.0)["hour"]["over"])

    def test_where_it_opened(self):
        before = {"top": 120, "bottom": 80, "value": {"low": 95, "high": 105}}
        self.assertEqual([A.opened(p, before) for p in (121, 120, 105, 95, 94.75, 79)],
                         ["above range", "above value", "inside value", "inside value", "below value", "below range"])


class Heavy(unittest.TestCase):
    """Forty quiet minutes from 100 to 110 with 10 contracts at each end, then one that makes a new low with 25 of them there."""

    def minutes(self, after=(), size=25, low=95.0):
        by = {60 * i: Counter({400: 10, 440: 10, 420: 7}) for i in range(40)}
        by[2400] = Counter({round(low * 4): size, 440: 1})
        by.update({2460 + 60 * i: Counter({round(p * 4): 5, 430: 1}) for i, p in enumerate(after)})
        return by

    def got(self, by, band=1.0, until=1e9):
        return [(q["t"], q["side"], q["p"], q["size"], q["times"], q["end"]) for q in A.heavy(by, band, until) if q["t"] == 2400]

    def test_it_held_went_through_or_is_open(self):
        self.assertEqual(self.got(self.minutes([95, 96, 95, 94.5, 97])), [(2400, -1, 95.0, 25, 2.5, "held")])
        self.assertEqual(self.got(self.minutes([95, 96, 95, 94.25, 97]))[0][5], "through")          # more than half a band past it
        self.assertEqual(self.got(self.minutes([95, 96, 95, 96]))[0][5], "open")
        self.assertEqual(self.got(self.minutes([94, 96]))[0][5], "through")                          # at once, not after five minutes

    def test_what_is_not_heavy_trading(self):
        self.assertEqual(self.got(self.minutes([95] * 5, size=19)), [])                             # under twice the usual
        self.assertEqual(self.got(self.minutes([95] * 5, low=100.25)), [])                          # not a new low
        self.assertEqual(self.got(self.minutes([95] * 5), until=2459), [])                          # its minute is not over
        few = {k: v for k, v in self.minutes([95] * 5).items() if k >= 2400 - 14 * 60}
        self.assertEqual(self.got(few), [])                                                         # fifteen minutes have to come before


class Part(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root, self.now = Path(d.name), marketcal.rth_open_dt(TUE).timestamp() + 5 * 3600
        self.bars = week(until=self.now - 600)
        self.heat = {"candles": self.bars, "built": datetime.fromtimestamp(self.now, timezone.utc).isoformat()}
        self.trades = feed(week(), TUE)
        save(self.root, {t: x for t, x in self.trades.items() if t + 60 <= self.now})
        self.part = A.Auction(lambda: {"x": NS(cfg=NS(market="NQ"))}, NS(last=lambda w, tf: self.heat), lambda: self.root, clock=lambda: self.now)

    def rows(self, d=TUE, to=None):
        return [(t[0] / 1000, t[1], t[2]) for x in self.trades.values() for t in x if t[0] / 1000 < (to or self.now)]

    def test_the_recount_agrees_and_sees_every_change(self):
        code, a = self.part.page({"market": ["NQ"]})
        self.assertEqual((code, [d["date"] for d in a["days"]], a["today"], a["heavy"]["why"]), (200, ["2026-12-04", "2026-12-07", "2026-12-08"], "2026-12-08", None))
        self.assertGreater(len(a["heavy"]["list"]), 2)
        self.assertEqual(V.differences(a, self.bars, self.rows()), [])
        for change in (lambda x: x["days"][1]["value"].update(low=1.0), lambda x: x["days"][2]["value"]["rows"][3].__setitem__(1, 7), lambda x: x["days"][2]["steps"][5].__setitem__(2, 3.0),
                       lambda x: x["days"][2]["hour"].update(above=5), lambda x: x["days"][1].update(opened="in the dark"), lambda x: x["night"].update(top=1),
                       lambda x: x["heavy"]["list"].pop(), lambda x: x["heavy"]["list"][0].update(end="open"), lambda x: x["heavy"].update(heard=.99), lambda x: x["days"][0].update(close=1)):
            b = json.loads(json.dumps(a))
            change(b)
            self.assertTrue(V.differences(b, self.bars, self.rows()))

    def test_a_past_time_knows_nothing_later(self):
        to = int(self.now) - 5400
        got = self.part.answer("NQ", to)[1]
        self.heat = {**self.heat, "candles": [b for b in self.bars if b[0] + 60 <= to]}
        self.assertEqual(self.part.answer("NQ", to)[1], got)
        self.assertEqual(got["asof"], to)
        self.assertTrue(all(q["t"] + 60 <= to for q in got["heavy"]["list"]))

    def test_minutes_without_a_volume_are_no_auction(self):
        """Where Yahoo has stopped the feed's minutes go on in the charts, without a volume: value ends with the last one that has it."""
        to = int(self.now) - 5400 - int(self.now) % 60
        whole, had = self.heat, self.part.answer("NQ", to)[1]
        self.heat = {**whole, "candles": [b if b[0] < to else [*b[:5], 0] for b in whole["candles"]], "feed_from": to}
        got = self.part.answer("NQ")[1]
        self.assertEqual((got["asof"], got["days"][-1]["value"]), (to, had["days"][-1]["value"]))
        self.heat = {**self.heat, "feed_from": whole["candles"][0][0]}
        self.assertEqual(self.part.answer("NQ")[1]["why"], "Yahoo sends no futures volume at the moment")

    def test_every_file_is_read_once(self):
        self.part.answer("NQ")
        with unittest.mock.patch.object(A.gzip, "decompress", side_effect=AssertionError("read again")):
            self.part.answer("NQ")
        n = len(self.part.kept[TUE].seen)
        self.now += 60
        save(self.root, {t: x for t, x in self.trades.items() if t + 60 == self.now})
        self.part.answer("NQ")
        self.assertEqual(len(self.part.kept[TUE].seen), n + 1)

    def test_a_broken_file_leaves_its_minute_out(self):
        f = sorted((self.root / "2026-12-08").iterdir())[50]
        f.write_bytes(b"cut")
        with self.assertLogs("gexpro.auction", "WARNING"):
            self.assertIsNone(self.part.answer("NQ")[1]["heavy"]["why"])

    def test_no_bubbles_without_most_of_the_trades(self):
        for b in self.bars:
            b[5] = 90000
        self.assertIn("heard only", self.part.answer("NQ")[1]["heavy"]["why"])
        self.part = A.Auction(self.part.workers, self.part.heat, lambda: None, clock=lambda: self.now)
        self.assertIn("not on this PC", self.part.answer("NQ")[1]["heavy"]["why"])

    def test_the_bell_rings_before_its_minutes_are_here(self):
        self.now = marketcal.rth_open_dt(TUE).timestamp() + 60
        self.heat = {"candles": week(until=self.now - 600), "built": self.heat["built"]}
        d = self.part.answer("NQ")[1]["days"]
        self.assertEqual((d[-1]["date"], d[-1]["value"], d[-1]["opened"], d[-2]["whole"]), ("2026-12-08", None, None, True))
        self.now -= 120
        self.assertEqual(self.part.answer("NQ")[1]["days"][-1]["date"], "2026-12-07")               # before it the last session is the picture

    def test_the_newest_candle_waits_until_it_is_whole(self):
        last = self.bars[-1][0] + 60
        self.assertEqual(self.part.answer("NQ")[1]["asof"], last)
        self.heat["built"] = datetime.fromtimestamp(self.bars[-1][0] + A.WHOLE_S - 1, timezone.utc).isoformat()
        self.assertEqual(self.part.answer("NQ")[1]["asof"], last - 60)

    def test_what_it_answers_when_it_cannot(self):
        self.assertEqual(self.part.page({"market": ["CL"]})[0], 400)
        self.assertEqual(self.part.page({"market": ["NQ"], "to": ["now"]})[0], 400)
        self.heat = None
        self.assertIn("not here yet", self.part.page({"market": ["NQ"]})[1]["why"])
        self.assertEqual((self.part.build_static(None, None), self.part.sources()), ({}, []))


JS = (ROOT / "dashboard" / "js" / "auction.js").read_text(encoding="utf-8")
START, END = "// ---------- Auction: the day's clock", "HELP.auction = "


class Page(unittest.TestCase):
    def run_js(self, body, **given):
        js = START + JS.split(START, 1)[1].split(END, 1)[0] + "".join(f"\nconst {k} = {json.dumps(v)};" for k, v in given.items())
        return json.loads(subprocess.run(["node"], input=js + "\nconsole.log(JSON.stringify((() => {" + body + "})()));", capture_output=True, encoding="utf-8", check=True).stdout)

    def answer(self, now):
        cut = week(until=now)
        part = A.Auction(lambda: {"x": NS(cfg=NS(market="NQ"))}, NS(last=lambda w, tf: {"candles": cut, "built": datetime.fromtimestamp(now + 900, timezone.utc).isoformat()}), lambda: None, clock=lambda: now)
        return part.answer("NQ")[1], cut

    def test_the_places_stand_still_and_hold_every_minute(self):
        _, o, c = A.limits(TUE)
        for now, order in ((o + 7200, [True, False]), (c + 300, [True, False]), (o - 7200, [False, True])):
            a, mins = self.answer(now)
            for sizes in ([5, 15], [10, 30], [15, 60]):
                s, got, at = self.run_js("const s = auSlots(a, sizes); return [s, auFill(s, m), s.map(x => auAt(s, x[0]))];", a=a, m=mins, sizes=sizes)
                self.assertEqual([k for i, k in enumerate(x[2] for x in s) if not i or k != s[i - 1][2]], order)
                self.assertTrue(all(b[0] >= x[0] + x[1] * 60 for x, b in zip(s, s[1:])), "no place reaches into the next")
                self.assertEqual(at, list(range(len(s))))
                for (t, m, _), g in zip(s, got):
                    mine = [b for b in mins if t <= b[0] < t + m * 60]
                    self.assertEqual(g and g[:5], [t, mine[0][1], max(b[2] for b in mine), min(b[3] for b in mine), mine[-1][4]] if mine else None)

    def test_the_candles_grow_when_there_is_little_room(self):
        a = self.answer(A.limits(TUE)[1] + 7200)[0]
        self.assertEqual(self.run_js("return [900, 400, 150].map(w => auSizes(a, w));", a=a), [[5, 15], [10, 30], [15, 60]])

    def test_a_question_that_failed_is_asked_again_soon(self):
        part = JS.split("// the answer for now, asked every half minute", 1)[1].split("function auRender(", 1)[0]
        js = """
            let now = 0, down = true, ckReplay, market = "NQ", auWait, auBad = "", data = null; const asked = [], auGot = {}, due = [];
            Date.now = () => now; const setTimeout = f => { due.push(f); }, clearTimeout = () => {}, auOn = () => false, okJson = async r => r, offline = e => "down";
            const fetchFresh = async url => { asked.push(now / 1000); if(down) throw 1; return {a: 1}; }; //""" + part + """
            const turn = async s => { now = s * 1000; const got = auLoad(); for(const f of due.splice(0)) await f(); return got; };
            (async () => { const out = []; for(const at of [null, 1766000000]){
              ckReplay = at; down = true; now = 0; for(const k in auGot) delete auGot[k]; asked.length = 0;
              for(const s of [1e6, 1e6 + 9, 1e6 + 11]) await turn(s);
              down = false; for(const s of [1e6 + 22, 1e6 + 40, 1e6 + 60]) await turn(s); out.push(asked.map(s => s - 1e6));
            } console.log(JSON.stringify(out)); })();"""
        got = json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(got, [[0, 11, 22, 60], [0, 11, 22]])           # now: every half minute once it answers; a past time: it has answered for good

    def test_the_words(self):
        day = lambda d, **x: {"date": d, "whole": True, "opened": None, "value": {"low": 100, "most": 105, "high": 110.5, "two": None}, "hour": {"low": 99, "high": 109, "over": True, "above": None, "below": None}, **x}
        mon, tue = day("2026-12-07"), day("2026-12-08", opened="above value", hour={"low": 99, "high": 109, "over": True, "above": 20, "below": 10})
        tue["value"] = {**tue["value"], "two": 101}
        say = lambda a, px: self.run_js("return auSay(a, px, d => d.slice(8), t => 't' + t).concat([auNames(a, d => d.slice(8))]);", a=a, px=px)
        lead, rest, names = say({"today": "2026-12-09", "days": [mon, tue]}, 111)
        self.assertEqual((lead, rest), ("Price is above 08's value, 100 to 110.50.", "Most traded 105, then 101. Opened above 07's value. First hour's low broke t10, its high t20."))
        self.assertEqual([n[1] for n in names], ["08 value high", "08 most traded", "08 value low"])          # before the bell the last session's value is what counts
        lead, rest, names = say({"today": "2026-12-08", "days": [mon, {**tue, "whole": False, "opened": "below range"}]}, 105)
        self.assertEqual(lead, "Price is inside today's value so far, 100 to 110.50.")
        self.assertIn("Opened below 07's range.", rest)
        self.assertEqual([n[2] for n in names], ["07 VAH", "07 POC", "07 VAL", "Today VAH", "Today POC", "Today VAL"])
        lead, rest, names = say({"today": "2026-12-08", "days": [mon, {**tue, "value": None, "hour": None}]}, 105)
        self.assertIn("ten minutes late", lead)
        self.assertIn("07's value: 100 to 110.50", rest)
        self.assertEqual(len(names), 3)


if __name__ == "__main__":
    unittest.main()
