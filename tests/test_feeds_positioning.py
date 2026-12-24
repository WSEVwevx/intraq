"""CFTC positioning: net positions ranked against their own history, and a failing source keeps the last report."""
import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from feeds import positioning as pos


def rows(nets, oi=1000):
    """One raw CFTC row per week, newest first as the API sends them; lev net = n, asset net = -n."""
    d = date(2026, 10, 27)
    out = []
    for i, n in enumerate(reversed(nets)):
        out.append({"report_date_as_yyyy_mm_dd": f"{d - timedelta(weeks=i)}T00:00:00.000", "open_interest_all": str(oi),
                    "lev_money_positions_long": str(100 + n), "lev_money_positions_short": "100",
                    "asset_mgr_positions_long": "100", "asset_mgr_positions_short": str(100 + n)})
    return out


class TestPositioning(unittest.TestCase):
    def test_ranks_against_its_own_history_not_zero(self):
        nets = [-500 + i for i in range(40)]                          # always short, and today the least short of 40 weeks
        s = pos.summarize("ES", pos.parse_rows(rows(nets)))
        lev, asset = s["groups"]
        self.assertEqual(s["asof"], "2026-10-27")
        self.assertEqual((lev["net"], lev["change"], lev["rank"], lev["label"]), (-461, 1, 100, "much less short than usual"))
        self.assertEqual((asset["net"], asset["rank"], asset["label"]), (461, 0, "much less long than usual"))
        self.assertEqual(lev["pct_oi"], -46.1)

    def test_two_reports_a_week_count_as_one_week(self):
        """The CFTC's own dates of December 2026: Tuesday the 8th, then Monday the 14th, Wednesday the 16th, Monday the 21st."""
        def raw(day, n):
            return {"report_date_as_yyyy_mm_dd": f"{day}T00:00:00.000", "open_interest_all": "1000", "lev_money_positions_long": str(n),
                    "lev_money_positions_short": "0", "asset_mgr_positions_long": "0", "asset_mgr_positions_short": "0"}
        old = [raw(date(2026, 12, 8) - timedelta(weeks=i), 100 + i) for i in range(200)]
        new = [raw("2026-12-14", 500), raw("2026-12-16", 900), raw("2026-12-21", 600)]
        lev = lambda rs: (lambda s: (s["weeks"], s["groups"][0]["change"], s["groups"][0]["rank"]))(pos.summarize("ES", pos.parse_rows(rs)))
        self.assertEqual(lev(old + new), (156, 100, 100))              # against the 14th, not the 16th; the 16th's 900 is not a week of its own
        self.assertEqual(lev(old + new[:2]), (156, 800, 100))          # Wednesday the 16th against Tuesday the 8th
        twice = [raw(date(2026, 12, 21) - timedelta(weeks=i, days=d), 100 + i) for i in range(200) for d in (0, 5)]
        self.assertEqual(lev(twice)[:2], (156, -1))                    # three years, not a year and a half
        self.assertGreaterEqual(pos.ROWS, 2 * pos.WEEKS + 1)
        gone = [r for r in old if r["report_date_as_yyyy_mm_dd"][:10] != "2026-12-01"]
        self.assertEqual(lev(gone)[:2], (155, None))                   # a week without a report has no change, it does not borrow an older one

    def test_labels(self):
        self.assertEqual([pos.label(r) for r in (95, 75, 50, 25, 5)],
                         ["very long for them", "longer than usual", "normal range", "shorter than usual", "very short for them"])

    def test_needs_enough_history_and_skips_bad_rows(self):
        self.assertIsNone(pos.summarize("ES", pos.parse_rows(rows([1] * 10))))
        bad = rows([1] * 30)
        bad[0]["lev_money_positions_long"] = None
        self.assertEqual(len(pos.parse_rows(bad)), 29)

    def test_refreshes_slowly_and_keeps_the_last_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            now, calls = [0.0], []
            def fetch(url):
                calls.append(url)
                if len(calls) > 2:
                    raise OSError("down")
                return json.dumps(rows(list(range(40)))).encode()
            cache = Path(tmp) / "p.json"
            p = pos.Positioning(cache_path=cache, clock=lambda: now[0], fetch=fetch)
            now[0] = 100000.0
            first = p.get()
            self.assertEqual(sorted(first["markets"]), ["ES", "NQ"])
            self.assertIn("13874A", calls[0])
            p.get()
            self.assertEqual(len(calls), 2)                            # inside the refresh time
            now[0] += pos.TTL_S + 1
            self.assertEqual(p.get()["markets"], first["markets"])     # source down: last good report
            again = pos.Positioning(cache_path=cache, clock=lambda: 0.0, fetch=fetch)
            self.assertEqual(again._out["markets"], first["markets"])  # and it survives a restart
            self.assertEqual(first["fetched_at"], "1970-01-02T03:46:40+00:00")    # clock 100000 s, in UTC
            self.assertEqual(p.get()["fetched_at"], first["fetched_at"])          # a failed fetch keeps the last good time
            cache.write_text(json.dumps({"markets": first["markets"], "error": None}), encoding="utf-8")
            os.utime(cache, (1_800_000_000, 1_800_000_000))
            older = pos.Positioning(cache_path=cache, clock=lambda: 0.0, fetch=fetch)
            self.assertEqual(older.peek()["fetched_at"], "2027-01-15T08:00:00+00:00")  # a copy without one: when it was written


if __name__ == "__main__":
    unittest.main()
