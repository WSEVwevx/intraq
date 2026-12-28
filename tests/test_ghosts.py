"""The Cockpit's card "Today against the sessions before": the plans and bars it joins (gexpro/ghosts.py) and the numbers and words the
page makes of them (dashboard/js/ghosts.js, run in node). Every price and plan here is made up; tools/verify_ghosts.py counts the real ones."""
import json
import random
import re
import shutil
import statistics
import subprocess
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

from gexpro.ghosts import MOST, Ghosts, join, move
from gexpro.site import page_js
from gexsys import marketcal
from tools import verify_ghosts
from trackrecord import reactions

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()
GHO = JS.split("// ---------- ghosts: the numbers", 1)[1]
FULL, HALF, ROLL = date(2026, 12, 23), date(2026, 12, 24), date(2026, 12, 15)


def utc(d, hm="14:20"):
    return f"{d}T{hm}:00+00:00"


def plan(d, em=200.0, regime="POSITIVE", **more):
    """A plan as a record keeps it: its move is the whole session's (close_v1) unless `more` says otherwise."""
    return {"session": d.isoformat(), "market": "NQ", "plan": {"em": em, "ref": 20000.0, "em_def": "close_v1", "regime": regime, "asof": utc(d), "frozen_at": utc(d, "15:05"), **more}}


def part(d, em=80.0, **more):
    return plan(d, em, em_def="now", em_iv=0.2, **more)             # (80 / (20000 x 0.2))^2 of a year: 3.5 hours


def rec(bars, d=None, ratio=1.01, opened=20000.0):
    return {"bars": bars, "index_open": opened, "ratio": ratio, **({"session": d.isoformat(), "market": "NQ"} if d else {})}


def walk(rnd, n, at=20200.0, step=6.0):
    """[[minute, high, low, close]] of n minutes, the first one at the open."""
    out, p = [], at
    for m in range(n):
        q = round((p + rnd.gauss(0, step)) * 4) / 4
        out.append([m, max(p, q) + 1.0, min(p, q) - 1.0, q])
        p = q
    return out


class TheJoin(unittest.TestCase):
    def test_the_unit_is_the_frozen_move_at_the_frozen_ratio(self):
        bars = walk(random.Random(1), 390)
        row = join(FULL, [("tradier", plan(FULL, 200.0, ratio=1.02))], rec(bars))
        self.assertEqual((row["unit"], row["ratio"], row["source"], row["rebuilt"], row["regime"]), (204.0, 1.02, "tradier", False, "POSITIVE"))
        self.assertEqual((row["close_min"], row["early"], row["roll"], row["bars"]), (390, False, False, bars))
        self.assertEqual(row["open"], 20200.0)                      # the futures' first trade, whichever ratio the plan has
        self.assertEqual(join(FULL, [("tradier", plan(FULL, 200.0))], rec(bars))["unit"], 202.0)     # a plan before 28 Dec 2026: the minutes' own ratio

    def test_a_half_day_and_a_roll_week(self):
        row = join(HALF, [("occ", plan(HALF))], rec(walk(random.Random(2), 210)))
        self.assertEqual((row["close_min"], row["early"], len(row["bars"])), (210, True, 210))
        self.assertTrue(join(ROLL, [("occ", plan(ROLL))], rec(walk(random.Random(3), 390)))["roll"])
        # a day whose bars were saved from the wrong contract gets the replacement's, and its unit the replacement's ratio
        d = date(2026, 12, 10)
        fix = json.loads((ROOT / "trackrecord" / "corrected_minutes" / "2026-12-10_NQ.json").read_text(encoding="utf-8"))["bars"]
        opened = fix[0][1] / 1.01
        row = join(d, [("occ", plan(d, 300.0))], rec(walk(random.Random(4), 390), d, opened=opened))
        self.assertEqual(row["bars"], [[m, h, lo, c] for m, _, h, lo, c in fix])
        self.assertEqual((row["open"], row["unit"]), (fix[0][1], round(300.0 * round(fix[0][1] / opened, 6), 4)))

    def test_the_first_plan_that_priced_the_whole_session(self):
        bars = walk(random.Random(5), 390)
        pick = lambda *plans: (lambda r: (r.get("source"), r.get("em"), r.get("regime"), r.get("why")))(join(FULL, list(plans), rec(bars)))
        live, late = plan(FULL, 210.0, "NEGATIVE"), plan(FULL, 220.0, rebuilt=True)
        self.assertEqual(pick(("occ", live), ("tradier", plan(FULL, 200.0))), ("tradier", 200.0, "POSITIVE", None))
        self.assertEqual(pick(("occ", live), ("tradier", late)), ("occ", 210.0, "NEGATIVE", None))                     # live before rebuilt
        self.assertEqual(pick(("occ", live), ("tradier", part(FULL))), ("occ", 210.0, "POSITIVE", None))              # its regime is still the one the Alpha Ledger shows
        self.assertEqual(pick(("tradier", part(FULL))), (None, None, None, "its plan priced only a part of the session"))
        self.assertEqual(pick(("tradier", plan(FULL, None))), (None, None, None, "its plan has no priced move"))
        self.assertEqual(pick(), (None, None, None, "no 9:30 plan was saved"))

    def test_an_estimate_that_counted_hours_is_measured_again(self):
        """24 Dec 2026: the estimate's plans held 21 calendar hours, not one session (pull request 434). By hand: 20000 x 0.2 / sqrt(252) = 251.976."""
        p = lambda em, **more: plan(HALF, em, em_iv=0.2, ratio=1.01, **more)["plan"]
        self.assertAlmostEqual(move("occ", p(195.6)), 251.9763, places=4)
        self.assertEqual([move("occ", p(251.98)), move("tradier", p(195.6)), move("occ", plan(HALF, 195.6)["plan"])], [251.98, 195.6, 195.6])
        row = join(HALF, [("occ", plan(HALF, 195.6, em_iv=0.2, ratio=1.01))], rec(walk(random.Random(8), 210)))
        self.assertEqual((row["unit"], row["said"]), (254.4961, 197.556))                  # what it is measured by, and what the plan had said
        self.assertNotIn("said", join(HALF, [("occ", plan(HALF, 251.98, em_iv=0.2))], rec(walk(random.Random(8), 210))))

    def test_bars_with_a_hole_are_not_compared(self):
        bars, why = walk(random.Random(6), 390), lambda b: join(FULL, [("occ", plan(FULL))], b and rec(b)).get("why")
        self.assertIsNone(why([b for b in bars if not 100 <= b[0] < 110]))                                             # ten in a row are let pass
        self.assertEqual(why([b for b in bars if not 100 <= b[0] < 111]), "11 minutes in a row without a bar")
        self.assertEqual(why(bars[:370]), "20 minutes in a row without a bar")                                         # the end of the session counts too
        self.assertEqual(why(bars[1:]), "no 1-minute bar at its open")
        self.assertEqual(why(None), "its 1-minute bars were not saved")


class Record:
    """A record component as Ghosts reads it, with how often a minutes file was read."""
    def __init__(self, plans, minutes):
        self.plans, self.minutes, self.reads = plans, minutes, 0

    def sessions(self):
        return self.plans

    def _minutes_path(self, d, market):
        rec = self.minutes.get(d) if market == "NQ" else None
        return type("Path", (), {"exists": staticmethod(lambda: rec is not None), "rec": rec})

    def _read(self, path):
        self.reads += 1
        return path.rec


class TheAnswer(unittest.TestCase):
    def setUp(self):
        self.days, d = [], HALF
        while len(self.days) < 24:
            self.days.append(d)
            d = marketcal.previous_trading_day(d)
        bars = {d: rec(walk(random.Random(i), 210 if d in (HALF, date(2026, 11, 27)) else 390)) for i, d in enumerate(self.days)}
        self.occ = Record([plan(d) for d in self.days], bars)
        self.tradier = Record([plan(self.days[2], 240.0)], {self.days[2]: rec(walk(random.Random(99), 390))})

    def ask(self, now, market="NQ"):
        g = Ghosts({"tradier": self.tradier, "occ": self.occ}, lambda: datetime.fromisoformat(now))
        return g, g.payload(market)

    def test_the_last_twenty_and_the_newest(self):
        g, a = self.ask("2026-12-27T18:00:00+00:00")                                       # a Sunday
        self.assertEqual([r["session"] for r in a["sessions"]], [d.isoformat() for d in self.days[:MOST + 1]])
        self.assertEqual((a["open"], a["left_out"], a["most"]), (None, [], 20))
        self.assertEqual((a["sessions"][2]["source"], a["sessions"][2]["em"]), ("tradier", 240.0))
        self.assertEqual(a["sessions"][2]["bars"], self.tradier.minutes[self.days[2]]["bars"])   # the bars its own record saved
        reads = self.occ.reads
        g.payload("NQ")
        self.assertEqual(self.occ.reads, reads)                                            # a finished session is read once
        self.assertEqual(g.payload("ES")["sessions"], [])

    def test_a_session_without_bars_is_the_open_one_or_left_out_with_the_reason(self):
        del self.occ.minutes[self.days[0]], self.occ.minutes[self.days[4]]
        _, a = self.ask("2026-12-24T16:00:00+00:00")                                       # 11:00 AM on the half day
        self.assertEqual((a["open"]["session"], a["open"]["why"]), ("2026-12-24", "its 1-minute bars were not saved"))
        self.assertEqual(a["left_out"], [{"session": self.days[4].isoformat(), "why": "its 1-minute bars were not saved"}])
        self.assertEqual(a["sessions"][0]["session"], "2026-12-23")
        self.assertEqual(len(a["sessions"]), MOST + 1)
        _, a = self.ask("2026-12-24T14:00:00+00:00")                                       # 9:00 AM: the session is not open yet
        self.assertEqual((a["open"], a["sessions"][0]["session"]), (None, "2026-12-23"))

    def test_the_route(self):
        get = Ghosts({"occ": self.occ}, lambda: datetime(2026, 12, 27, 18, tzinfo=timezone.utc)).routes()["/api/ghosts"]
        self.assertEqual(get({"market": ["nq"]})[1]["market"], "NQ")
        self.assertEqual((get({}), get({"market": ["YM"]})), ((404, {"error": "unknown market"}),) * 2)
        self.assertEqual(Ghosts({}).payload("NQ")["sessions"], [])                         # a first day: no record at all


def line(start):
    return next(x for x in JS.splitlines() if x.startswith(start))


def piece(start, end="\n}"):
    return start + JS.split(start, 1)[1].split(end, 1)[0] + end


SRC = "\n".join([line("const ET = "), line("const etTime = "), line("const dayName = "), line("const esc = "), line("const num = "), piece("function sessionOf("),
                 "// " + GHO.split("// ---------- ghosts: the card", 1)[0]])


def node(body, **given):
    js = SRC + "\n" + "".join(f"const {k} = {json.dumps(v)};\n" for k, v in given.items()) + f"console.log(JSON.stringify((() => {{ {body} }})()));"
    return json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)


def calendar(days):
    return {"past_sessions": [{"date": d.isoformat(), "open": marketcal.rth_open_dt(d).isoformat(), "close": marketcal.rth_close_dt(d).isoformat()} for d in days]}


def at(d, hm):
    return int(datetime.combine(d, datetime.strptime(hm, "%I:%M %p").time(), marketcal.NY).timestamp() * 1000)


SUNDAY = at(date(2026, 12, 27), "10:00 AM")                         # the last session is Thursday's, not this day's


def candles(d, bars, opened=20200.0):
    """The page's own 1-minute candles: [unix s, open, high, low, close]."""
    o, out = int(marketcal.rth_open_dt(d).timestamp()), []
    for m, h, lo, c in bars:
        out.append([o + 60 * m, opened, h, lo, c])
        opened = c
    return out


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ThePage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days, d, rnd, rows = [], HALF, random.Random(20261224), []
        while len(cls.days) < 21:
            cls.days.append(d)
            d = marketcal.previous_trading_day(d)
        for i, d in enumerate(cls.days):
            n = int((marketcal.rth_close_dt(d) - marketcal.rth_open_dt(d)).total_seconds() // 60)
            rows.append(join(d, [("occ" if i % 3 else "tradier", plan(d, rnd.choice((120.0, 160.0, 240.0)), rebuilt=i > 14))], rec(walk(rnd, n))))
        cls.cal = calendar(cls.days)
        cls.answer = {"most": 20, "names": {"tradier": "Tradier chain", "occ": "OCC estimate"}, "open": None, "sessions": rows, "left_out": []}

    def state(self, now, more="", answer=None, cs=(), est=(), unit=None):
        """ghoState at `now` with what the card says and lists; more: extra fields, in the page's own words."""
        return node("ans.sessions = ans.sessions.map(ghoPath); const st = ghoState(ans, now, cal, cs, est, unit), rows = ghoRows(st);"
                    f"return {{no: st.no, k: st.k, over: st.over, r: st.r, more: st.more, marks: st.marks, size: ghoSize(st), day: st.day && st.day.date, n: st.before.length,"
                    f"above: rows.findIndex(r => r.s === st.me), rows: rows.map(r => [r.s.session, r.x, r.z]), says: ghoSays(st, today), {more}}};",
                    ans=answer or self.answer, now=now, cal=self.cal, cs=list(cs), est=list(est), unit=unit, today=now > at(HALF, "9:30 AM") and now < at(HALF, "11:59 PM"))

    def far(self, row, k):
        """The range after k minutes, counted here: high minus low of the bars that began before it, in the session's own move."""
        b = [x for x in row["bars"] if x[0] < k]
        return (max(x[1] for x in b) - min(x[2] for x in b)) / row["unit"]

    def test_a_path_by_hand(self):
        got = node("return ghoPath(s)", s={"open": 100, "unit": 10, "close_min": 5, "bars": [[0, 104, 99, 102], [1, 103, 101, 101], [3, 108, 100, 107], [4, 107, 95, 95]]})
        self.assertEqual(got["w"], [0, .2, .1, .1, .7, -.5])                              # minute 2 has no bar: it stands still
        self.assertEqual(got["r"], [0, .5, .5, .5, .9, 1.3])
        self.assertEqual(node("return [2, 4, 5].map(k => ghoEnds(s, k))", s={"bars": [[0, 104, 99, 102], [1, 104, 99, 101], [3, 108, 90, 107], [4, 108, 90, 95]]}),
                         [{"hi": [0, 104], "lo": [0, 99]}, {"hi": [3, 108], "lo": [3, 90]}, {"hi": [3, 108], "lo": [3, 90]}])      # the first minute it came

    def test_the_marks_are_the_usual_quartiles(self):
        rnd = random.Random(7)
        for n in (5, 6, 7, 20):
            xs = [round(rnd.uniform(.3, 2.4), 3) for _ in range(n)]
            for mine, theirs in zip(node("return ghoMarks(xs)", xs=xs), statistics.quantiles(xs, n=4, method="inclusive")):
                self.assertAlmostEqual(mine, theirs, places=12)

    def test_a_finished_half_day_is_compared_with_whole_sessions(self):
        """27 Dec 2026: the sentence counted the others at 1 PM and the list beside it their whole sessions, so the two disagreed."""
        got = self.state(at(HALF, "6:00 PM"))
        me, before = self.answer["sessions"][0], self.answer["sessions"][1:]
        want = [self.far(s, 390) for s in before]
        r = self.far(me, 210)
        more = sum(x > r for x in want)
        self.assertNotEqual(more, sum(self.far(s, 210) > r for s in before))               # (the two counts differ on these days, or this proves nothing)
        self.assertEqual((got["k"], got["over"], got["more"], got["above"]), (210, True, more, more))
        self.assertAlmostEqual(got["r"], r, places=12)
        for a, b in zip(got["marks"], statistics.quantiles(want, n=4, method="inclusive")):
            self.assertAlmostEqual(a, b, places=12)
        self.assertIn(f"{more} of the 20 sessions before went further.", got["says"])
        self.assertTrue(all(x == z for _, x, z in got["rows"]))

    def test_while_it_runs_every_session_counts_up_to_the_same_minute(self):
        for hm, k in (("9:31 AM", 1), ("10:20 AM", 50), ("12:59 PM", 209)):                # the half day
            got = self.state(at(HALF, hm))
            self.held(got, 0, k)
        cal, self.cal = self.cal, calendar(self.days[1:])                                  # a full day (the calendar ends with it): after 1 PM a half day before it keeps its last
        try:
            for hm, k in (("11:05 AM", 95), ("2:30 PM", 300), ("3:59 PM", 389)):
                self.held(self.state(at(FULL, hm)), 1, k)
            self.assertIn(self.days.index(date(2026, 11, 27)), range(2, 21))
        finally:
            self.cal = cal

    def held(self, got, i, k):
        me, before = self.answer["sessions"][i], self.answer["sessions"][i + 1:]
        r, want = self.far(me, k), [self.far(s, k) for s in before]
        self.assertEqual((got["k"], got["over"], got["n"]), (k, False, len(before)))
        self.assertAlmostEqual(got["r"], r, places=12)
        self.assertEqual((got["more"], got["above"]), (sum(x > r for x in want),) * 2)
        size = "" if k < 30 else "a small" if r < got["marks"][0] else "a big" if r > got["marks"][2] else "an ordinary"
        self.assertEqual(got["size"], size)                                                # no word for the day in its first half hour
        self.assertEqual(sorted(got["rows"], key=lambda x: -x[1]), got["rows"])
        for d, x, z in got["rows"]:
            row = next(s for s in self.answer["sessions"] if s["session"] == d)
            self.assertAlmostEqual(x, self.far(row, k), places=12)
            self.assertAlmostEqual(z, self.far(row, k if d == me["session"] else 390), places=12)

    def test_before_the_open_it_shows_the_last_session_named(self):
        self.cal["sessions"] = calendar([date(2026, 12, 28)])["past_sessions"]
        try:
            got = self.state(at(date(2026, 12, 28), "9:15 AM"))
        finally:
            del self.cal["sessions"]
        self.assertEqual((got["day"], got["over"], got["no"]), ("2026-12-24", True, ""))
        self.assertRegex(got["says"], r"^Thu, Dec 24 was (a small|an ordinary|a big) day: its range was \d\.\d\d of the priced move, and \d+ of the 20 sessions before it went further\.$")

    def test_today_is_drawn_from_the_minutes_that_are_over(self):
        me = self.answer["sessions"][0]
        a = {**self.answer, "sessions": self.answer["sessions"][1:], "open": {**me, "bars": None, "open": None, "why": "its 1-minute bars were not saved"}}
        cs = candles(HALF, me["bars"])
        cs[40][0] += 7                                                                      # a stamp that is not on the minute
        real, est = cs[:86], [[*c[:4], c[4] + .25] for c in cs[86:96]]
        now = at(HALF, "11:05 AM") + 20000                                                  # 95 minutes are over, the 96th is not
        got = self.state(now, "me: {est: st.me.est, unit: st.me.unit, open: st.me.open, last: st.me.bars.at(-1)}", a, real, est)
        self.assertEqual((got["k"], got["me"]["est"], got["me"]["unit"], got["me"]["open"]), (95, 9, me["unit"], 20200.0))
        self.assertEqual(got["me"]["last"], [94, *est[8][2:]])
        for own, left in ((4, 5), (10, 0)):                                                 # the futures' own feed for the first of them: from the first estimated one on
            self.assertEqual(self.state(now, "e: st.me.est", a, real, [[*c, i < own] for i, c in enumerate(est)])["e"], left)
        self.assertAlmostEqual(got["r"], self.far(me, 95), places=12)
        self.assertRegex(got["says"], r"^(A small|An ordinary|A big) day so far: by 11:05 AM ET the range is \d\.\d\d of the priced move, and \d+ of the 20 sessions before had gone further by then\.$")
        # the page's own move until the plan is frozen; the plan's own from then on
        self.assertEqual(self.state(now, "u: st.me.unit", {**a, "open": {"session": "2026-12-24", "why": "no 9:30 plan was saved"}}, real, unit=150.0)["u"], 150.0)
        self.assertEqual(self.state(now, "u: st.me.unit", a, real, unit=150.0)["u"], me["unit"])

    def test_what_cannot_be_compared_says_why(self):
        me = self.answer["sessions"][0]
        a, cs, now = {**self.answer, "sessions": self.answer["sessions"][1:]}, candles(HALF, me["bars"]), at(HALF, "11:00 AM")
        usual = " Half of the 20 sessions before went "
        for more, unit, why in ((cs[1:90], 150.0, "no 1-minute bar at its open"), ([], 150.0, "no 1-minute bar yet"), (cs[:90], None, "no priced move yet"),
                                (cs[:30] + cs[41:90], 150.0, "11 minutes in a row without a bar")):
            got = self.state(now, answer=a, cs=more, unit=unit)
            self.assertEqual((got["no"], got["above"], len(got["rows"])), (why, -1, 20))
            self.assertTrue(got["says"].startswith(f"Today: {why}.{usual}"), got["says"])
        self.assertEqual(self.state(now, answer=a, cs=cs[:30] + cs[40:90], unit=150.0)["no"], "")
        # its last bars never came: it is not over with what is there; twenty minutes after the close ten missing ones are let pass
        self.assertEqual([self.state(at(HALF, hm), answer=a, cs=cs[:n], unit=150.0)[x] for hm, n in (("5:00 PM", 150), ("1:19 PM", 205), ("1:20 PM", 205)) for x in ("k", "over")],
                         [150, False, 205, False, 210, True])
        self.assertEqual(node("return ghoSays(ghoState({sessions: [], most: 20}, 0, {}, [], [], 1), false)"), "Unavailable: session times unavailable.")

    def test_few_sessions(self):
        rows = self.answer["sessions"]
        for n, end in ((0, ". There is no session before it to compare with yet."), (1, ". There is only one session before it to compare with yet."), (4, " sessions before it went further."), (5, None)):
            got = self.state(SUNDAY, answer={**self.answer, "sessions": rows[:n + 1]})
            self.assertEqual((got["n"], got["marks"] is None, got["size"] == ""), (n, n < 5, n < 5))
            if end:
                self.assertTrue(got["says"].startswith("On Thu, Dec 24 the range was ") and got["says"].endswith(end), got["says"])

    def test_none_and_all(self):
        flat = lambda k: [{**s, "bars": [[m, h if s is not self.answer["sessions"][0] else 20200 + k, lo if s is not self.answer["sessions"][0] else 20199, c] for m, h, lo, c in s["bars"]]} for s in self.answer["sessions"]]
        self.assertIn(", and none of the 20 sessions before it went further.", self.state(SUNDAY, answer={**self.answer, "sessions": flat(9999)})["says"])
        self.assertIn(", and all 20 sessions before it went further.", self.state(SUNDAY, answer={**self.answer, "sessions": flat(1)})["says"])

    def test_one_session_in_a_line(self):
        s = {"session": "2026-12-23", "close_min": 390, "early": False, "roll": True, "source": "occ", "rebuilt": True, "asof": utc(FULL), "open": 20000.0, "unit": 250.0,
             "bars": [[0, 20010.0, 19990.0, 20000.0], [30, 20260.0, 20000.0, 20250.0], [389, 20250.0, 20100.0, 20125.0]]}
        t = {**s, "session": "2026-12-24", "close_min": 210, "early": True, "roll": False, "rebuilt": False, "source": "tradier", "bars": s["bars"][:2]}
        u = {**s, "early": True, "said": 194.4, "roll": False, "rebuilt": False}
        say = ("const b = ghoPath(s), me = ghoPath(t), day = {date: '2026-12-24', open: '2026-12-24T14:30:00Z'}, st = (k, over) => ({day, k, over, no: '', till: over ? Infinity : k, me});"
               "return [ghoNote(b, st(20, false), true, names, 'negative gamma at 9:30'), ghoNote(b, st(210, true), true, names, ''), ghoNote(me, st(31, false), true, names, 'positive gamma now'),"
               "ghoNote(me, st(210, true), false, names, 'positive gamma at 9:30'), ghoNote({...me, source: undefined}, {...st(31, false), me: null}, true, names, ''), ghoNote(ghoPath(u), st(210, true), true, names, '')];")
        self.assertEqual(node(say, s=s, t=t, u=u, names=self.answer["names"]), [
            "<b>Wed, Dec 23:</b> range 1.08 priced moves (0.08 by 9:50 AM), closed 0.50 above its open, high 10:00 AM, low 9:30 AM, negative gamma at 9:30 (modeled). One priced move: 250 points (OCC estimate, rebuilt; roll week).",
            "<b>Wed, Dec 23:</b> range 1.08 priced moves, closed 0.50 above its open, high 10:00 AM, low 9:30 AM. One priced move: 250 points (OCC estimate, rebuilt; roll week).",
            "<b>Today, a half day:</b> high 10:00 AM, low 9:30 AM, positive gamma now (modeled). One priced move: 250 points (Tradier chain at 9:20 AM).",
            "<b>Thu, Dec 24, a half day:</b> closed 1.00 priced moves above its open, high 10:00 AM, low 9:30 AM, positive gamma at 9:30 (modeled). One priced move: 250 points (Tradier chain at 9:20 AM).",
            "<b>Thu, Dec 24, a half day:</b> range 1.08 priced moves (1.08 by 10:01 AM), closed 1.00 above its open, high 10:00 AM, low 9:30 AM. One priced move: 250 points (latest calculation, until the 9:30 plan is saved).",
            "<b>Wed, Dec 23, a half day:</b> range 1.08 priced moves, closed 0.50 above its open, high 10:00 AM, low 9:30 AM. One priced move: 250 points (OCC estimate; its plan said 194, since corrected)."])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TheRecount(unittest.TestCase):
    def test_it_agrees_on_made_up_sessions_and_sees_what_is_wrong(self):
        """tools/verify_ghosts.py on files made here, so GitHub runs it too. The roll days among them take their real replacement bars."""
        with tempfile.TemporaryDirectory() as tmp:
            base, rnd, d, days = Path(tmp), random.Random(20261225), HALF, []
            for i in range(24):
                n, reg = int((marketcal.rth_close_dt(d) - marketcal.rth_open_dt(d)).total_seconds() // 60), rnd.choice(("POSITIVE", "NEGATIVE"))
                for folder in ("trackrecord-occ-public", "trackrecord-tradier")[:1 if i % 3 else 2]:
                    s = (part(d, regime=reg) if i == 6 and "tradier" in folder else plan(d, 160.0, reg, em_iv=0.2) if i == 7
                         else plan(d, rnd.choice((120.0, 160.0, 240.0)), reg, rebuilt=i > 14, **({"ratio": 1.02} if i < 2 else {})))
                    for kind, what in (("sessions", s), ("minutes", {**rec(walk(rnd, n), d), "close_min": n})):
                        (base / folder / kind).mkdir(parents=True, exist_ok=True)
                        (base / folder / kind / f"{d}_NQ.json").write_text(json.dumps(what), encoding="utf-8")
                days.append(d)
                d = marketcal.previous_trading_day(d)
            (base / "trackrecord-occ-public" / "minutes" / f"{days[4]}_NQ.json").unlink()                      # one without its bars
            bad, line = verify_ghosts.compare(base, "NQ")
            self.assertEqual((bad, line), ([], f"NQ: 21 sessions, {days[21]} to {days[0]}, looked at 210 times"))
            as_it_was = page_js().replace("till = no || over ? Infinity : k", "till = no ? Infinity : k")        # the mistake of 27 Dec 2026: whole half days
            with mock.patch.object(verify_ghosts, "page_js", lambda: as_it_was):                                   # beside the others' ranges at 1 PM
                self.assertEqual({x.split()[1] for x in verify_ghosts.compare(base, "NQ")[0]}, {"2026-12-24", "2026-11-27"})
            f = base / "trackrecord-tradier" / "sessions" / f"{days[0]}_NQ.json"
            s = json.loads(f.read_text(encoding="utf-8"))
            f.write_text(json.dumps({**s, "plan": {**s["plan"], "asof": utc(days[0], "14:31")}}), encoding="utf-8")
            self.assertEqual(verify_ghosts.compare(base, "NQ")[0], [f"NQ {days[0]}: its plan was worked out at {utc(days[0], '14:31')}, after its open"])


class TheCard(unittest.TestCase):
    HTML = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")

    def test_it_stands_between_the_timeline_and_the_plan(self):
        order = re.findall(r'data-card="cockpit\.([\w-]+)"', self.HTML)
        i = order.index("ghosts")
        self.assertEqual(order[i - 1:i + 2], ["ribbon", "ghosts", "plan"])

    def test_the_hosted_copy_says_where_it_is_and_asks_for_nothing(self):
        self.assertIn('if(STATIC || !wide || !data) return;', GHO)                         # no request there: some of these numbers are Tradier's
        self.assertIn("Not on this site: some of its priced moves come from quotes that stay on INTRAQ's own PC.", GHO)
        self.assertEqual(Ghosts({}).build_static(None, None), {})

    def test_the_page_and_the_server_agree_on_what_a_hole_is(self):
        self.assertEqual(int(re.search(r"GHO_GAP = (\d+)", GHO).group(1)), reactions.MISSING_OK)

    def test_the_help_says_the_numbers_the_code_uses(self):
        text = JS[JS.index("  ghosts: {title:"):JS.index("  clock: {title:")]
        few = int(re.search(r"GHO_FEW = (\d+)", GHO).group(1))
        for words in (f"the last {MOST} sessions", f"from {few} of them on", "once half an hour is over", "more than ten minutes in a row"):
            self.assertIn(words, text)
        self.assertEqual((reactions.MISSING_OK, re.search(r"GHO_SOON = (\d+)", GHO).group(1)), (10, "30"))


if __name__ == "__main__":
    unittest.main()
