"""What options charge for each coming session alone (gexsys/extras.py priced_days): the math, the holding after the close,
the futures points, the recount's own version and the News row that shows it."""
import json
import math
import shutil
import subprocess
import tempfile
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import NormalDist
from types import SimpleNamespace
from unittest import mock

from gexsys import extras as ex
from gexsys import session_move
from gexsys.mapping import map_extras
from gexsys.marketcal import NY
from tests.util import ASOF, chain, contract            # ASOF: Tue 20 Oct 2026, 11:00 AM ET
from tools import verify_em
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parent.parent
JS = page_js()
CLOSE = datetime(2026, 10, 20, 16, tzinfo=NY)


def at4(day):
    return datetime.fromisoformat(day + "T16:00:00").replace(tzinfo=NY)


def straddles(day, var, skew=0.0, oi=10.0, at=None):
    """Two-sided quotes of one expiry, strikes 90 to 110, forward 100: total variance var at the money, tilted by strike."""
    n, out = NormalDist(), []
    for k in range(90, 111):
        v = math.sqrt(var) * (1 - skew * math.log(k / 100))
        d = math.log(100 / k) / v + v / 2
        call = 100 * n.cdf(d) - k * n.cdf(d - v)
        for cp, p in (("C", call), ("P", call - 100 + k)):
            c = contract(k, cp, oi=oi, iv=0.2, exp=at4(day), bid=p * 0.98, ask=p * 1.02)
            out.append(replace(c, greeks_time=at))
    return out


def moves(held, asof=ASOF, source="tradier", stamps=None, skew=0.0):
    """expected_moves of a chain whose expiries hold these total variances: {day: variance}; stamps: {day: time of its quotes}."""
    cs = [c for d, v in held.items() for c in straddles(d, v, skew, at=(stamps or {}).get(d))]
    return ex.expected_moves(replace(chain(cs, spot=100.0), prev_close=98.0, source=source), list(held), asof, cs)


class Math(unittest.TestCase):
    def test_each_session_is_the_difference_of_two_expiries(self):
        em = moves({"2026-10-20": .0001, "2026-10-21": .0005, "2026-10-22": .0012, "2026-10-23": .0011, "2026-10-27": .002})
        got = {d["date"]: d["points"] for d in em["days"]}
        self.assertEqual(list(got), ["2026-10-21", "2026-10-22", "2026-10-23"])            # Monday has no expiry: the list ends
        self.assertAlmostEqual(got["2026-10-21"], 100 * math.sqrt(.0004), 6)
        self.assertAlmostEqual(got["2026-10-22"], 100 * math.sqrt(.0007), 6)
        self.assertIsNone(got["2026-10-23"])                                               # Friday holds less variance than Thursday
        self.assertEqual(datetime.fromisoformat(em["days_from"]), ASOF)

    def test_after_the_close_the_first_is_all_that_is_left(self):
        em = moves({"2026-10-21": .0004, "2026-10-22": .0009, "2026-10-23": .0012, "2026-10-26": .0016}, CLOSE + timedelta(hours=3))
        pts = [d["points"] for d in em["days"]]
        self.assertAlmostEqual(pts[0], 2.0, 6)
        self.assertAlmostEqual(sum(p * p for p in pts[:3]), 100 ** 2 * .0012, 6)           # the days add up to the whole
        self.assertEqual([d["date"] for d in em["days"]][-1], "2026-10-26")                # over the weekend, one session

    def test_the_last_seconds_of_today_do_not_bend_tomorrow(self):
        # an IV is solved with at least a minute left: times the seconds really left it read up to 0.7% off (24 Dec 2026)
        em = moves({"2026-10-20": .000009, "2026-10-21": .000409}, CLOSE - timedelta(seconds=15))
        self.assertAlmostEqual(em["days"][0]["points"], 2.0, 4)

    def test_the_only_open_interest_far_from_the_price_does_not_set_the_day(self):
        # 7 Dec 2026: NDX's 15 Dec expiry had open interest on both sides only well above the index, and its lower IV went in
        held = {"2026-10-21": .0004, "2026-10-22": .0008, "2026-10-23": .0012}
        cs = [c for d, v in held.items() for c in straddles(d, v, skew=3.0, oi=0.0)]
        cs = [replace(c, open_interest=10.0, iv=0.1) if c.strike == 104 and "20261022" in c.symbol else c for c in cs]
        snap = replace(chain(cs, spot=100.0), prev_close=98.0, source="tradier")
        em = ex.expected_moves(snap, list(held), CLOSE + timedelta(hours=1), [c for c in cs if c.open_interest or "20261022" not in c.symbol])
        for d in em["days"]:
            self.assertAlmostEqual(d["points"], 2.0, 2)

    def test_two_bad_quotes_do_not_move_a_day(self):
        held = {"2026-10-21": .0004, "2026-10-22": .0008}
        cs = [replace(c, ask=60.0) if c.strike in (100, 101) and "20261022" in c.symbol and c.option_type.name == "CALL" else c
              for d, v in held.items() for c in straddles(d, v)]
        snap = replace(chain(cs, spot=100.0), source="tradier")
        for d in ex.priced_days(snap, date(2026, 10, 21), False, CLOSE + timedelta(hours=1))[0]:
            self.assertAlmostEqual(d["points"], 2.0, 6)

    def test_in_the_last_two_minutes_one_strike_of_today_is_enough(self):
        # ES keeps 1 to 4 strikes with a bid on both sides then (6 sessions of December 2026)
        today = [c for c in straddles("2026-10-20", .000001) if c.strike == 100]
        snap = replace(chain(today + straddles("2026-10-21", .000401), spot=100.0), source="tradier")
        at = CLOSE - timedelta(seconds=40)
        self.assertAlmostEqual(ex.priced_days(snap, date(2026, 10, 20), True, at)[0][0]["points"], 2.0, 6)
        few = replace(snap, contracts=[c for c in snap.contracts if c.strike in (99, 100, 101)])          # another day needs five
        self.assertEqual(ex.priced_days(few, date(2026, 10, 20), True, at)[0], [])

    def test_at_most_eight_and_only_on_live_quotes(self):
        days = [d.isoformat() for i in range(21) if (d := (CLOSE + timedelta(days=i)).date()).weekday() < 5]
        held = {d: .0001 * (i + 1) for i, d in enumerate(days)}
        self.assertEqual(len(moves(held)["days"]), 8)
        self.assertNotIn("days", moves(held, source="occ+vix"))
        self.assertEqual(moves({d: held[d] for d in days[1:]})["days"], [])                # no expiry today to count from

    def test_quotes_of_different_hours_give_no_number(self):
        now, old = CLOSE + timedelta(hours=9), CLOSE + timedelta(hours=8)
        held = {"2026-10-21": .0004, "2026-10-22": .0009, "2026-10-23": .0012, "2026-10-26": .0016}
        got = moves(held, now, stamps={"2026-10-21": now, "2026-10-22": old, "2026-10-23": now, "2026-10-26": now})["days"]
        self.assertEqual([d["points"] is None for d in got], [False, True, True, False])


class Held(unittest.TestCase):
    FWD = session_move.FORWARD

    def saved(self, at, pts, days):
        return {"asof": at.astimezone(timezone.utc).isoformat(), "status": "OK", "chain": "tradier", "ref_price": 7360.0,
                "forward": {"quoted_price": 7355.0}, "extras": {"expected_move": {
                    "daily_points": pts, "daily_iv": 0.1, "daily_method": self.FWD, "daily_iv_expiry": "2026-12-23", "anchor": 7340.0,
                    "days": [{"date": d, "points": p} for d, p in days], "days_from": at.isoformat()}}}

    def test_the_close_sets_them_and_the_night_does_not_move_them(self):
        tue = lambda h, m: datetime(2026, 12, 22, h, m, tzinfo=NY)
        with tempfile.TemporaryDirectory() as tmp:
            session_move._found.clear()
            for m, a, b in ((46, 54.0, 60.0), (52, 90.0, None), (59, 55.0, 64.0)):
                s = self.saved(tue(15, m), a, [("2026-12-23", a), ("2026-12-24", b)])
                f = Path(tmp) / f"{tue(15, m).astimezone(timezone.utc):%Y%m%d/%H%M%S}_000001.json"
                f.parent.mkdir(exist_ok=True)
                f.write_text(json.dumps(s), encoding="utf-8")
            night = self.saved(tue(21, 0), 41.0, [("2026-12-23", 41.0), ("2026-12-24", 70.0)])
            session_move.apply(night, Path(tmp), tue(21, 0))
            em = night["extras"]["expected_move"]
            self.assertEqual(em["days"], [{"date": "2026-12-23", "points": 55.0}, {"date": "2026-12-24", "points": 62.0}])
            self.assertEqual((em["daily_points"], em["days_from"]), (55.0, em["daily_from"]))
            wed = lambda h, m: datetime(2026, 12, 23, h, m, tzinfo=NY)
            live = self.saved(wed(11, 0), 47.0, [("2026-12-24", 47.0)])                    # in the session: the live quotes
            session_move.apply(live, Path(tmp), wed(11, 0))
            self.assertEqual(live["extras"]["expected_move"]["days"], [{"date": "2026-12-24", "points": 47.0}])
            self.assertEqual(live["extras"]["expected_move"]["daily_points"], 55.0)

    def test_futures_points(self):
        ctx = SimpleNamespace(factor=1.02, map_price=lambda p: p * 1.02)
        em = map_extras({"expected_move": {"anchor": 100.0, "daily_points": 10.0, "days": [
            {"date": "2026-12-23", "points": 10.0}, {"date": "2026-12-24", "points": None}]}}, ctx, 0.25)["expected_move"]
        self.assertEqual([d["points_fut"] for d in em["days"]], [em["daily_points_fut"], None])


class Recount(unittest.TestCase):
    def test_from_the_saved_answers_its_own_code_gives_the_same_days(self):
        held = {"2026-10-20": .0001, "2026-10-21": .0005, "2026-10-22": .0012, "2026-10-23": .0011}
        cs = {d: straddles(d, v, skew=2.0) for d, v in held.items()}
        snap = replace(chain([c for x in cs.values() for c in x], spot=100.0, rate=0.04), source="tradier")
        app = ex.priced_days(snap, ASOF.astimezone(NY).date(), True, ASOF)[0]
        files = {d: json.dumps({"options": {"option": [{"root_symbol": "NDXP", "strike": c.strike, "bid": c.bid, "ask": c.ask,
                 "option_type": c.option_type.name.lower()} for c in x]}}) for d, x in cs.items()}
        with mock.patch.object(verify_em.vt, "pass_files", lambda raw, at: ("q", {("NDX", d): d for d in cs})), \
                mock.patch.object(verify_em.vt, "body", lambda raw, name: files[name]):
            mine = verify_em.coming(Path("."), "NQ", ASOF, 100.0)
        self.assertEqual([d["date"] for d in app], list(mine))
        for d in app:
            self.assertAlmostEqual(d["points"] or 0, mine[d["date"]] or 0, 6)
        self.assertTrue(verify_em.check_days([app], app, app, mine)[0])

    def test_it_sees_a_wrong_day_and_a_wrong_median(self):
        app = moves({"2026-10-20": .0001, "2026-10-21": .0005, "2026-10-22": .0012})["days"]
        mine, bad = {d["date"]: d["points"] for d in app}, [dict(app[0], points=app[0]["points"] * 1.01), *app[1:]]
        self.assertIs(verify_em.check_days([bad], bad, bad, mine)[0], False)
        self.assertIs(verify_em.check_days([app], bad, app, mine)[0], False)
        self.assertIsNone(verify_em.check_days([[]], [], [], mine)[0])

    def test_the_first_coming_day_shows_the_sessions_held_move(self):
        # 28 Dec 2026, the first close with the coming days saved: the held move was called a mismatch of the same session's own median
        app = moves({"2026-10-20": .0001, "2026-10-21": .0005, "2026-10-22": .0012})["days"]
        mine, first = {d["date"]: d["points"] for d in app}, app[0]
        for off, shown, want in ((1.001, 1.001, True), (1.001, 1.0, False), (1.006, 1.006, False)):
            held = [dict(first, points=first["points"] * shown), *app[1:]]
            self.assertIs(verify_em.check_days([app], held, app, mine, (first["date"], first["points"] * off))[0], want)

    def test_a_pass_made_by_earlier_rules_is_held_against_its_median_only(self):
        # 27 Dec 2026: the rules changed on a Sunday, and Thursday's move, held till Monday's close, was called a mismatch
        at, since = datetime(2026, 12, 24, 17, 49, tzinfo=timezone.utc), datetime(2026, 12, 24, 19, tzinfo=timezone.utc)
        em = {"daily_points": 100.0, "daily_def": "close_v1", "daily_from": "2026-12-24"}
        with tempfile.TemporaryDirectory() as tmp:
            day = Path(tmp) / "snapshots" / "NQ-TRADIER" / "20261224"
            day.mkdir(parents=True)
            for t, x in ((at, {"daily_points": 100.0}), (since, em)):
                (day / f"{t:%H%M%S}_a.json").write_text(json.dumps({"status": "OK", "chain": "tradier", "asof": t.isoformat(), "extras": {"expected_move": x}}), encoding="utf-8")
            for rules, off, longer, want in ((since, 1.01, True, True), (since, 1.01, None, None), (since, 1.01, False, False), (at, 1.01, True, False), (at, 1.0, True, True)):
                with mock.patch.object(verify_em.vt, "RULES_SINCE", rules), mock.patch.object(verify_em.vt, "recount_forward", lambda *a: {"atm": {}, "ref": 100.0}), \
                        mock.patch.object(verify_em, "move", lambda *a: 100.0 * off), mock.patch.object(verify_em, "check_spans", lambda *a: (longer, "")):
                    ok, text = verify_em.check(Path(tmp), "NQ", since + timedelta(hours=1))
                self.assertIs(ok, want, text)
                self.assertEqual("not priced again" in text, rules == since)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    NOW = "2026-12-28T15:00:00Z"                                                            # Mon 28 Dec, 10:00 AM ET

    def html(self, days, events, nh=None, now=NOW, held=True):
        src = "function pricedDays(){" + JS.split("function pricedDays(){", 1)[1].split("\n// ---------- News: the backdrop", 1)[0]
        em = {"daily_points": 190, "daily_points_fut": 200, "days": days, "days_from": "2026-12-28T14:59:00+00:00"}
        em.update({"daily_def": "close_v1", "daily_iv_expiry": "2026-12-28"} if held else {})
        data = {"workers": [{"market": "NQ", "result": {"mapped": {"extras": {"expected_move": em}}}}, {"market": "ES"}]}
        js = f"""const num = (x, d) => Number(x).toFixed(d), esc = s => String(s), ET = {{timeZone: "America/New_York"}}, dur = () => "1h", emDay = () => "today";
          const etTime = t => new Date(t).toLocaleTimeString("en-US", {{...ET, hour: "numeric", minute: "2-digit"}});
          const data = {json.dumps(data)}, news = {{events: {json.dumps(events)}}};
          {src}
          console.log(newsHero({json.dumps(nh)}, Date.parse("{now}")));"""
        return subprocess.run(["node", "-e", js], capture_output=True, encoding="utf-8", check=True).stdout

    DAYS = [{"date": "2026-12-29", "points": 180, "points_fut": 189}, {"date": "2026-12-30", "points": 210, "points_fut": 221},
            {"date": "2026-12-31", "points": None, "points_fut": None}, {"date": "2027-01-04", "points": 200, "points_fut": 211}]
    EVENTS = [{"country": "USD", "impact": "High", "title": "CPI", "time": "2026-12-30T13:30:00Z"},
              {"country": "USD", "impact": "Medium", "title": "Old", "time": "2026-12-27T23:30:00Z"}]

    def test_the_row_has_today_and_each_coming_session(self):
        h = self.html(self.DAYS, self.EVENTS, self.EVENTS[0])
        self.assertEqual([x.split("</b>")[0] for x in h.split("<b>")[1:]][-5:], ["28 Mon", "29 Tue", "30 Wed", "31 Thu", "4 Mon"])
        for text in ("NQ ±200", "NQ ±189", "NQ ±211", '<span class="m hi">NQ ±221</span>', '<span class="m">NQ -</span>'):
            self.assertIn(text, h)
        self.assertEqual(h.count("m hi"), 1)
        self.assertIn("Priced in for its session", h)                                       # CPI on Wednesday: Wednesday's price
        self.assertIn('<b class="m">NQ ±221</b>', h)
        self.assertIn("as of Mon 9:59 AM ET", h)
        self.assertIn("listed through Sat, Jan 2", h)                                       # 4 Jan is past the calendar's week
        self.assertIn("its US releases are not listed yet", h)
        self.assertIn("no US release of high or medium impact", h)

    def test_without_prices_it_is_the_calendar_week_as_before(self):
        h = self.html([], self.EVENTS)
        self.assertNotIn("What options charge", h)
        self.assertIn('class="past"', h)
        self.assertIn("This week's US releases", h)


if __name__ == "__main__":
    unittest.main()
