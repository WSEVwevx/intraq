"""What options charge for each coming session alone (gexsys/extras.py priced_days): the math, the holding after the close,
the futures points, the recount's own version and the News row that shows it."""
import json
import math
import shutil
import subprocess
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from gexsys import extras as ex
from gexsys import session_move
from gexsys.mapping import map_extras
from gexsys.marketcal import NY
from tests.util import ASOF, chain, contract            # ASOF: Tue 20 Oct 2026, 11:00 AM ET
from tools import verify_em

ROOT = Path(__file__).resolve().parent.parent
JS = (ROOT / "dashboard/assets/app.js").read_text(encoding="utf-8")
CLOSE = datetime(2026, 10, 20, 16, tzinfo=NY)


def at4(day):
    return datetime.fromisoformat(day + "T16:00:00").replace(tzinfo=NY)


def moves(ivs, asof=ASOF, source="tradier", stamps=None, prev=98.0):
    """expected_moves of a chain with one at-the-money pair per expiry: {day: IV}; stamps: {day: time of its quotes}."""
    cs = [contract(100, cp, oi=10, iv=iv, exp=at4(d)) for d, iv in ivs.items() for cp in "CP"]
    cs = [replace(c, greeks_time=(stamps or {}).get(c.expiration.date().isoformat())) for c in cs]
    return ex.expected_moves(replace(chain(cs, spot=100.0), prev_close=prev, source=source), list(ivs), asof, cs)


def var(iv, hours):
    return iv ** 2 * hours / 8760


class Math(unittest.TestCase):
    def test_each_session_is_the_difference_of_two_expiries(self):
        em = moves({"2026-10-20": 0.25, "2026-10-21": 0.20, "2026-10-22": 0.22, "2026-10-23": 0.18, "2026-10-27": 0.2})
        got = {d["date"]: d["points"] for d in em["days"]}
        self.assertEqual(list(got), ["2026-10-21", "2026-10-22", "2026-10-23"])            # Monday has no expiry: the list ends
        self.assertAlmostEqual(got["2026-10-21"], 100 * math.sqrt(var(.20, 29) - var(.25, 5)))
        self.assertAlmostEqual(got["2026-10-21"], em["daily_points"])                      # the expected move itself
        self.assertAlmostEqual(got["2026-10-22"], 100 * math.sqrt(var(.22, 53) - var(.20, 29)))
        self.assertIsNone(got["2026-10-23"])                                               # Friday holds less variance than Thursday
        self.assertEqual(datetime.fromisoformat(em["days_from"]), ASOF)

    def test_after_the_close_the_first_counts_from_the_close(self):
        em = moves({"2026-10-21": 0.20, "2026-10-22": 0.22, "2026-10-23": 0.23, "2026-10-26": 0.2}, CLOSE + timedelta(hours=3))
        pts = [d["points"] for d in em["days"]]
        self.assertAlmostEqual(pts[0], 100 * math.sqrt(var(.20, 24)))
        self.assertAlmostEqual(pts[0], em["daily_points"])
        self.assertAlmostEqual(sum(p * p for p in pts[:3]), 100 ** 2 * var(.23, 72))       # the days add up to the whole
        self.assertEqual([d["date"] for d in em["days"]][-1], "2026-10-26")                # over the weekend, one session

    def test_at_most_eight_and_only_on_live_quotes(self):
        days = [d.isoformat() for i in range(21) if (d := (CLOSE + timedelta(days=i)).date()).weekday() < 5]
        self.assertEqual(len(moves({d: 0.2 for d in days})["days"]), 8)
        self.assertNotIn("days", moves({d: 0.2 for d in days}, source="occ+vix"))
        self.assertEqual(moves({d: 0.2 for d in days[1:]})["days"], [])                    # no expiry today to count from

    def test_quotes_of_different_hours_give_no_number(self):
        now, old = CLOSE + timedelta(hours=9), CLOSE + timedelta(hours=8)
        ivs = {"2026-10-21": 0.20, "2026-10-22": 0.22, "2026-10-23": 0.23, "2026-10-26": 0.24}
        got = moves(ivs, now, stamps={"2026-10-21": now, "2026-10-22": old, "2026-10-23": now, "2026-10-26": now})["days"]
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
    ATM = {at4("2026-10-20"): var(.25, 5), at4("2026-10-21"): var(.20, 29), at4("2026-10-22"): var(.22, 53), at4("2026-10-23"): var(.18, 77)}

    def test_its_own_code_gives_the_same_days(self):
        app = moves({"2026-10-20": 0.25, "2026-10-21": 0.20, "2026-10-22": 0.22, "2026-10-23": 0.18})["days"]
        mine = verify_em.coming(self.ATM, 100.0)
        self.assertEqual([d["date"] for d in app], list(mine))
        for d in app:
            self.assertAlmostEqual(d["points"] or 0, mine[d["date"]] or 0)
        ok, text = verify_em.check_days([app], app, app, {"atm": self.ATM, "ref": 100.0})
        self.assertTrue(ok, text)

    def test_it_sees_a_wrong_day_and_a_wrong_median(self):
        app = moves({"2026-10-20": 0.25, "2026-10-21": 0.20, "2026-10-22": 0.22, "2026-10-23": 0.18})["days"]
        bad = [dict(app[0], points=app[0]["points"] * 1.01), *app[1:]]
        got = {"atm": self.ATM, "ref": 100.0}
        self.assertIs(verify_em.check_days([bad], bad, bad, got)[0], False)
        self.assertIs(verify_em.check_days([app], bad, app, got)[0], False)
        self.assertIsNone(verify_em.check_days([[]], [], [], got)[0])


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
