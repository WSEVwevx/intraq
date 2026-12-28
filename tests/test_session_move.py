"""The session's expected move (gexsys/session_move.py): read at the last close, held to this one, NQ and ES alike."""
import json
import math
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from gexsys import marketcal, session_move
from tools import verify_em

NY = marketcal.NY
FWD, NIGHT = "forward variance between session expirations", "variance to the next session's expiration"      # expected_moves' own words


def summary(at, pts, method=FWD, chain="tradier", **em):
    return {"asof": at.astimezone(timezone.utc).isoformat(), "status": "OK", "chain": chain, "ref_price": 7360.0, "forward": {"quoted_price": 7355.0},
            "extras": {"expected_move": {"daily_points": pts, "daily_iv": 0.1, "daily_method": method, "daily_iv_expiry": session_move._next(at).isoformat(), "anchor": 7340.0, "anchor_kind": "previous close",
                                         "anchor_label": "prior close", "weekly_points": 80.0, **em}}}


class Held(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        session_move._found.clear()

    def save(self, *a, **k):
        s = summary(*a, **k)
        at = datetime.fromisoformat(s["asof"])
        f = self.dir / f"{at:%Y%m%d}" / f"{at:%H%M%S}_000001.json"
        f.parent.mkdir(exist_ok=True)
        f.write_text(json.dumps(s), encoding="utf-8")

    def em(self, at, pts=30.0, **k):
        s = summary(at, pts, **k)
        session_move.apply(s, self.dir, at)
        return s["extras"]["expected_move"]

    def test_the_median_of_the_last_15_minutes_is_held_all_day(self):
        tue = lambda h, m: datetime(2026, 12, 22, h, m, tzinfo=NY)
        self.save(tue(15, 44), 11.0)                            # before the last 15 minutes
        for m, v in ((45, 54.0), (52, 90.0), (59, 55.0)):       # one odd reading does not set the day
            self.save(tue(15, m), v)
        self.save(tue(16, 0), 99.0, NIGHT)                      # from the close on: another number (quotes widen, hours run off)
        for at in (tue(19, 0), datetime(2026, 12, 23, 9, 20, tzinfo=NY), datetime(2026, 12, 23, 10, 0, tzinfo=NY), datetime(2026, 12, 23, 15, 59, tzinfo=NY)):
            em = self.em(at)
            self.assertEqual((em["daily_points"], em["daily_now"], em["daily_def"], em["daily_iv_expiry"]), (55.0, 30.0, "close_v1", "2026-12-23"), at)
            self.assertEqual(datetime.fromisoformat(em["variance_from"]), tue(16, 0))

    def test_at_the_close_the_next_session_s_move_takes_over(self):
        self.save(datetime(2026, 12, 22, 15, 50, tzinfo=NY), 55.0)
        self.save(datetime(2026, 12, 23, 15, 50, tzinfo=NY), 41.0)
        self.assertEqual(self.em(datetime(2026, 12, 23, 15, 59, 59, tzinfo=NY))["daily_points"], 55.0)
        em = self.em(datetime(2026, 12, 23, 16, 0, tzinfo=NY), method=NIGHT)
        self.assertEqual((em["daily_points"], em["daily_def"], em["daily_iv_expiry"]), (41.0, "close_v1", "2026-12-24"))

    def test_nothing_in_the_last_15_minutes_takes_the_session_s_last(self):
        for h, v in ((9, 11.0), (12, 48.0), (14, 50.0)):        # 9:30 is before 9:45: the open's quotes are still wide
            self.save(datetime(2026, 12, 22, h, 30, tzinfo=NY), v)
        em = self.em(datetime(2026, 12, 23, 11, 0, tzinfo=NY))
        self.assertEqual((em["daily_points"], em["daily_n"]), (50.0, 1))

    def test_a_half_day_and_a_holiday(self):
        self.save(datetime(2026, 12, 24, 12, 50, tzinfo=NY), 70.0)          # closes 1:00 PM ET; Friday is Christmas
        em = self.em(datetime(2026, 12, 28, 9, 0, tzinfo=NY))
        self.assertEqual((em["daily_points"], em["daily_iv_expiry"]), (70.0, "2026-12-28"))

    def test_the_centre_is_the_close_overnight_and_the_previous_close_in_the_session(self):
        self.save(datetime(2026, 12, 22, 15, 59, tzinfo=NY), 55.0)
        self.assertEqual(self.em(datetime(2026, 12, 22, 22, 0, tzinfo=NY))["anchor"], 7355.0)
        em = self.em(datetime(2026, 12, 23, 11, 0, tzinfo=NY))
        self.assertEqual(em["anchor"], 7340.0)
        self.assertAlmostEqual(em["spot_sigma"], 20 / 55)

    def test_the_week_holds_the_same_day(self):
        self.save(datetime(2026, 12, 22, 15, 59, tzinfo=NY), 55.0)
        self.assertAlmostEqual(self.em(datetime(2026, 12, 23, 11, 0, tzinfo=NY))["weekly_points"], math.sqrt(80 ** 2 - 30 ** 2 + 55 ** 2))
        # the hours that run off overnight run off the day and the week alike (26 Dec 2026: the week shrank, then jumped at the open)
        rest, night = 58.0, datetime(2026, 12, 23, tzinfo=NY)
        for h, m, day in ((0, 0, 50.0), (6, 0, 47.0), (9, 20, 43.4)):
            em = self.em(night.replace(hour=h, minute=m), day, method=NIGHT, weekly_points=math.hypot(day, rest), monthly_points=math.hypot(day, 250.0))
            self.assertAlmostEqual(em["weekly_points"], math.hypot(55, rest))
            self.assertAlmostEqual(em["monthly_points"], math.hypot(55, 250.0))

    def test_a_week_that_ends_with_this_session_is_this_session(self):
        self.save(datetime(2026, 12, 23, 15, 59, tzinfo=NY), 55.0)
        em = self.em(datetime(2026, 12, 23, 19, 0, tzinfo=NY), 60.0, method=NIGHT, weekly_points=60.0, weekly_expiry="2026-12-24")
        self.assertAlmostEqual(em["weekly_points"], em["daily_points"])        # one date, one number

    def test_the_recount_of_the_week_and_the_month(self):
        """tools/verify_em.py prices them from the variance left at each expiry: the same numbers, by night and in the session."""
        self.save(datetime(2026, 12, 21, 15, 59, tzinfo=NY), 55.0)
        end = lambda d, m=12, y=2026: datetime(y, m, d, 16, 0, tzinfo=NY)
        for at, sd, left in ((datetime(2026, 12, 22, 3, 0, tzinfo=NY), 22, {22: 44.0, 24: 80.0, 15: 260.0}), (datetime(2026, 12, 22, 11, 0, tzinfo=NY), 22, {22: 20.0, 24: 70.0, 15: 255.0})):
            atm = {end(d) if d > 15 else end(15, 1, 2027): (p / 7360.0) ** 2 for d, p in left.items()}
            now = left[22] if at.hour == 3 else 41.0             # in the session: the next session's, whatever is left of this one
            em = self.em(at, now, method=NIGHT if at.hour == 3 else FWD, weekly_expiry="2026-12-24", monthly_expiry="2027-01-15", session=f"2026-12-{sd}",
                         **{f"{k}_points": math.sqrt(now ** 2 + left[d] ** 2 - left[22] ** 2) for k, d in (("weekly", 24), ("monthly", 15))})
            mine = verify_em.spans(atm, 7360.0, em)
            self.assertEqual(sorted(mine), ["monthly", "weekly"])
            for k, v in mine.items():
                self.assertAlmostEqual(v, em[f"{k}_points"], places=6)
            self.assertNotAlmostEqual(verify_em.spans(atm, 7360.0, dict(em, daily_points=60.0))["weekly"], em["weekly_points"], places=1)
        self.assertEqual(verify_em.spans({end(23): 1e-4}, 7360.0, em), {})      # an expiry without quotes: nothing to compare

    def test_nothing_saved_another_chain_or_a_many_session_average_is_not_used(self):
        at = datetime(2026, 12, 23, 11, 0, tzinfo=NY)
        for k in ({}, {"chain": "occ+vix"}, {"method": "average per session over 3 sessions"}):
            if k:
                self.save(datetime(2026, 12, 22, 15, 0, tzinfo=NY), 55.0, **{"method": FWD, **k})
            em = self.em(at)
            self.assertEqual((em["daily_points"], em["daily_def"]), (30.0, "now"), k)

    def test_a_held_reading_is_never_passed_on(self):
        """Tuesday's last pass itself shows Monday's held number: Wednesday must take the engine's own beside it."""
        self.save(datetime(2026, 12, 22, 15, 59, tzinfo=NY), 99.0, daily_now=55.0, iv_now=0.2)
        em = self.em(datetime(2026, 12, 23, 11, 0, tzinfo=NY))
        self.assertEqual((em["daily_points"], em["daily_iv"]), (55.0, 0.2))

    def test_a_day_that_holds_one_prices_the_next(self):
        """As the app saves it: from the second day on every calculation shows a held move, under the held one's words. The
        next session found nothing, and its plan would have had the moving number again (28 Dec 2026)."""
        self.save(datetime(2026, 12, 22, 15, 59, tzinfo=NY), 55.0)
        at = datetime(2026, 12, 23, 15, 59, tzinfo=NY)
        for old in (False, True):                               # old: without the engine's own words, as saved on 24 Dec 2026
            s = summary(at, 41.0)
            session_move.apply(s, self.dir, at)
            em = s["extras"]["expected_move"]
            self.assertEqual((em["daily_points"], em["daily_def"], em["expiry_now"]), (55.0, "close_v1", "2026-12-24"))
            if old:
                del em["method_now"], em["expiry_now"]
            for f in (self.dir / "20261223").glob("*.json"):
                f.unlink()
            (self.dir / "20261223").mkdir(exist_ok=True)
            (self.dir / "20261223" / "205900_000001.json").write_text(json.dumps(s), encoding="utf-8")
            session_move._found.clear()
            got = self.em(datetime(2026, 12, 24, 9, 0, tzinfo=NY))
            self.assertEqual((got["daily_points"], got["daily_def"], got["daily_iv_expiry"]), (41.0, "close_v1", "2026-12-24"), old)

    def test_the_move_of_a_later_session_is_not_this_one_s(self):
        """OCC + LSE has no same-day options: on 23 Dec 2026 its number was the move of Monday the 28th."""
        self.save(datetime(2026, 12, 23, 15, 55, tzinfo=NY), 400.0, daily_iv_expiry="2026-12-28")
        em = self.em(datetime(2026, 12, 24, 9, 0, tzinfo=NY), 290.0)
        self.assertEqual((em["daily_points"], em["daily_def"]), (290.0, "now"))

    def test_the_estimate_holds_one_session_whatever_the_calendar(self):
        """27 Dec 2026: the hosted copy held 508 NQ points for Monday, the vol curve over the four days since Thursday's 1 PM close.
        One session at that close's VIX1D is 268 (study weekend_move v1), and Monday's plan would have frozen the 508."""
        one, iv = 28003.512 * 0.1520692 / math.sqrt(252), 0.1520692
        self.assertAlmostEqual(one, 268.26, places=1)
        vix = lambda at, pts, method, **k: ((at, pts, method, "occ+vix"), dict({"daily_iv": iv}, **k))
        thu, sun, mon = datetime(2026, 12, 24, 12, 58, tzinfo=NY), datetime(2026, 12, 27, 18, 41, tzinfo=NY), lambda h, m: datetime(2026, 12, 28, h, m, tzinfo=NY)
        for a, k in (vix(thu, 508.0, FWD, daily_iv=0.1707), vix(sun, one, session_move.ONE_SESSION), vix(mon(9, 29), one + 1, session_move.ONE_SESSION, daily_iv_expiry="2026-12-28"), vix(mon(9, 31), 231.0, FWD)):
            self.save(*a, **k)
        a, k = vix(sun, one, session_move.ONE_SESSION, weekly_points=600.0)
        em = self.em(*a[:2], method=a[2], chain=a[3], **k)
        self.assertEqual((em["daily_points"], em["daily_iv"], em["daily_def"], em["daily_iv_expiry"]), (one, iv, "close_v1", "2026-12-28"))
        self.assertAlmostEqual(em["weekly_points"], 600.0)
        self.assertIn("VIX1D", em["daily_method"])
        for at in (mon(9, 30), mon(15, 59)):                    # in the session: the newest before the open, the one its plan took
            em = self.em(at, 231.0, chain="occ+vix", weekly_points=600.0)
            self.assertEqual((em["daily_points"], em["daily_now"], em["daily_def"], em["daily_iv_expiry"]), (one + 1, 231.0, "close_v1", "2026-12-28"), at)
            self.assertAlmostEqual(em["weekly_points"], math.sqrt(600.0 ** 2 - 231.0 ** 2 + (one + 1) ** 2))
        a, k = vix(mon(16, 5), 240.0, session_move.ONE_SESSION)
        self.assertEqual(self.em(*a[:2], method=a[2], chain=a[3], **k)["daily_points"], 240.0)      # after the close: Tuesday's
        self.assertEqual(self.em(mon(18, 0), 240.0, method=NIGHT, chain="occ+vix")["daily_def"], "now")      # no VIX1D: nothing to hold


class Plan(unittest.TestCase):
    def test_a_sealed_cloud_capture_gets_this_pc_s_held_move(self):
        from types import SimpleNamespace
        from gexpro.context import pre_open
        session_move._found.clear()
        with tempfile.TemporaryDirectory() as tmp:
            save = lambda at, s: ((f := Path(tmp) / "ES-TRADIER" / f"{at.astimezone(timezone.utc):%Y%m%d}").mkdir(parents=True, exist_ok=True),
                                  (f / f"{at.astimezone(timezone.utc):%H%M%S}_000001.json").write_text(json.dumps(s), encoding="utf-8"))
            close, seal = datetime(2026, 12, 23, 15, 58, tzinfo=NY), datetime(2026, 12, 24, 9, 20, tzinfo=NY)
            save(close, summary(close, 40.0))
            save(seal, dict(summary(seal, 25.0, NIGHT, daily_now=25.0, daily_def="now"), capture="cloud"))
            w = SimpleNamespace(cfg=SimpleNamespace(market="ES"), key="ES-TRADIER", store=SimpleNamespace(root=Path(tmp)))
            with mock.patch("gexpro.context.open_paste", return_value=None), mock.patch("gexpro.context.bias.compute", return_value=None):
                got = pre_open(SimpleNamespace(workers={w.key: w}), seal.date(), chain="tradier")["ES"]
        self.assertEqual((got["em"], got["em_def"], got["frozen_from"]), (40.0, session_move.DEF, "cloud"))

    def test_the_plan_keeps_the_close_its_move_counts_from(self):
        from gexpro.context import plan_input
        from trackrecord.score import make_plan
        em = {"daily_points": 200.0, "daily_def": session_move.DEF, "anchor": 27865.0, "anchor_kind": "last close"}
        plan = lambda e: make_plan(plan_input("NQ", {"asof": "x", "ref_price": 27500.0, "extras": {"expected_move": e}}, None), "2026-12-24", "x")
        self.assertEqual((plan(em)["em_anchor"], plan(em)["ref"]), (27865.0, 27500.0))
        self.assertNotIn("em_anchor", plan(dict(em, anchor_kind="price")))


if __name__ == "__main__":
    unittest.main()
