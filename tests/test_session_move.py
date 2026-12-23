"""The session's expected move (gexsys/session_move.py): read at the last close, held to this one, NQ and ES alike."""
import json
import math
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from gexsys import marketcal, session_move

NY = marketcal.NY
FWD, NIGHT = "forward variance between session expirations", "variance to the next session's expiration"      # expected_moves' own words


def summary(at, pts, method=FWD, chain="tradier", **em):
    return {"asof": at.astimezone(timezone.utc).isoformat(), "status": "OK", "chain": chain, "ref_price": 7360.0, "forward": {"quoted_price": 7355.0},
            "extras": {"expected_move": {"daily_points": pts, "daily_iv": 0.1, "daily_method": method, "anchor": 7340.0, "anchor_kind": "previous close",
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


class Plan(unittest.TestCase):
    def test_the_plan_keeps_the_close_its_move_counts_from(self):
        from gexpro.context import plan_input
        from trackrecord.score import make_plan
        em = {"daily_points": 197.0, "daily_def": session_move.DEF, "anchor": 27865.0, "anchor_kind": "last close"}
        plan = lambda e: make_plan(plan_input("NQ", {"asof": "x", "ref_price": 27485.3, "extras": {"expected_move": e}}, None), "2026-12-24", "x")
        self.assertEqual((plan(em)["em_anchor"], plan(em)["ref"]), (27865.0, 27485.3))
        self.assertNotIn("em_anchor", plan(dict(em, anchor_kind="price")))


if __name__ == "__main__":
    unittest.main()
