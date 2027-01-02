"""Level reaction study: touch / outcome rules on synthetic days with known answers, and the random baseline."""
import json
import math
import random
import unittest
import urllib.error
from datetime import date, datetime

from trackrecord import reactions as R


def rec(path, session="2026-11-04", market="NQ", open_=1000.0, em=100.0, underlying="NDX"):
    """A session whose futures equal the index (ratio 1): path = closes per minute from 09:30."""
    bars = [[m, max(p, path[m - 1] if m else p), min(p, path[m - 1] if m else p), p] for m, p in enumerate(path)]
    return {"session": session, "market": market, "underlying": underlying, "index_open": open_, "ratio": 1.0, "em": em, "bars": bars}


def walk(*legs, start=1000.0):
    """Straight-line path through (minutes, price) legs, 390 minutes long."""
    out, p = [start], start
    for mins, target in legs:
        step = (target - p) / mins
        for _ in range(mins):
            p += step
            out.append(p)
    return (out + [p] * 390)[:390]


def read_on(r, level):
    """The first touch by reading every bar in turn, written from the rule in docs/METHODOLOGY.md: what `react` must find by halving."""
    up, tol = level * r["ratio"] > r["index_open"] * r["ratio"], R.TOUCH * r["em"] * r["ratio"]
    for m, high, low, _ in r["bars"]:
        if (high >= level * r["ratio"] - tol) if up else (low <= level * r["ratio"] + tol):
            return m
    return None


class TestReact(unittest.TestCase):
    def test_the_first_touch_is_the_one_reading_every_minute_finds(self):
        rnd = random.Random(26)
        found = 0
        for _ in range(60):
            p, path = 1000.0, []
            for _ in range(390):
                p += rnd.gauss(0, 3)
                path.append(p)
            r = dict(rec(path), ratio=rnd.choice([1.0, 1.0083, 0.9971]))
            r["bars"] = [b for b in r["bars"] if rnd.random() > 0.05]                      # minutes without a bar
            seen = R.scan(r)
            edges = [rnd.choice(r["bars"])[k] / r["ratio"] for k in (1, 2)]                # a level exactly at a high and at a low
            for level in [rnd.uniform(900, 1100) for _ in range(20)] + edges:
                got = R.react(r, level)
                self.assertEqual(R.react(r, level, seen), got)
                if got is not None:
                    self.assertEqual(got["minute"], read_on(r, level))
                    found += got["touched"]
        self.assertGreater(found, 300)

    def test_random_strikes_near_that_days_own_levels_are_left_out(self):
        """The nearest level on each side decides; written out in full here."""
        rnd = random.Random(7)
        recs = [rec(walk((60, 1000 + rnd.uniform(-90, 90)), (90, 1000 + rnd.uniform(-90, 90))), session=f"2026-11-{d:02d}") for d in range(2, 14)]
        levels = {(r["session"], "NQ"): [(t, 1000 + rnd.uniform(-90, 90)) for t in ("CW", "PW", "AG", "C1", "P1")] for r in recs}
        want = 0
        for r in recs:
            for _, p in levels[(r["session"], "NQ")]:
                x = R.react(r, p)
                want += bool(x and x["touched"])
                for o in recs if x else []:
                    q = round((o["index_open"] + x["dist"] * o["em"]) / R.GRID["NDX"]) * R.GRID["NDX"]
                    if o is not r and all(abs(q - lp) > R.TOUCH * o["em"] for _, lp in levels[(o["session"], "NQ")]):
                        want += bool((R.react(o, q) or {}).get("touched"))
        self.assertEqual(len(R.observations(recs, levels)), want)

    def test_bounce_off_a_level_above(self):
        r = R.react(rec(walk((10, 1020), (20, 990))), 1020.0)        # up to 1020 at 09:40, then quickly back down
        self.assertEqual((r["side"], r["touched"], r["minute"]), (1, True, 10))
        self.assertEqual(r["out"], {5: "bounce", 15: "bounce", 60: "bounce"})

    def test_break_through_a_level_below(self):
        r = R.react(rec(walk((10, 980), (60, 940))), 980.0)
        self.assertEqual((r["side"], r["out"][5], r["out"][60]), (-1, "break", "break"))

    def test_stall_and_horizon_past_the_close(self):
        r = R.react(rec(walk((360, 1020))), 1020.0)                   # reaches it at 15:30 and stays there
        self.assertEqual(r["out"], {5: "stall", 15: "stall"})           # no 60-minute result: it would end after 16:00

    def test_level_at_the_open_and_untouched_level(self):
        self.assertIsNone(R.react(rec(walk((10, 1005))), 1000.5))       # within the touch distance at the open: no side
        self.assertFalse(R.react(rec(walk((10, 1005))), 1050.0)["touched"])

    def test_early_close_ends_the_horizons_at_13_00(self):
        r = rec(walk((165, 1020), (30, 990)))                           # touch at about 12:15 on a 13:00 close
        r["close_min"] = 210
        self.assertEqual(sorted(R.react(r, 1020.0)["out"]), [5, 15])     # 12:00 + 60 min would pass the close
        close = lambda h: datetime(2026, 11, 27, h, 0, tzinfo=R.NY)
        self.assertEqual((R.session_minutes(close(13)), R.session_minutes(close(16))), (210, 390))

    def test_early_close_scales_the_threshold_by_its_own_session(self):
        # stress test E2: a 13:00 close's expected move covers 210 minutes, so a 60-minute move is judged against
        # em x sqrt(60/210); scaling by 390 called a move a break that was a stall
        mid = 1010 + R.MOVE * 100 * ((60 / 390) ** 0.5 + (60 / 210) ** 0.5) / 2
        r = rec(walk((10, 1010))[:12] + [1010.0] * 57 + [mid] * 141)             # touched at minute 9: minute 69 decides
        r["close_min"] = 210
        self.assertEqual(R.react(r, 1010.0)["out"][60], "stall")
        r["close_min"] = 390
        self.assertEqual(R.react(r, 1010.0)["out"][60], "break")

    def test_futures_mapping_uses_the_open_ratio(self):
        r = rec(walk((10, 1022))); r["ratio"] = 1.002                  # futures 0.2% over the index
        self.assertTrue(R.react(r, 1020.0)["touched"])                  # the level sits at 1022.04 in futures
        self.assertFalse(R.react(dict(r, bars=[b for b in r["bars"] if b[1] < 1021]), 1020.0)["touched"])


class TestLevels(unittest.TestCase):
    def test_plan_and_paste_levels(self):
        plan = {"zg": 1010.0, "cw": 1050.0, "pw": 950.0, "ag": 950.0}
        paste = "GEX1;R=C1050.00:4.0,C1030.00:1.2,P950.00:9.0,P960.00:3.0,A1000.00:5;z0=1005;c0=1030;p0=0;ema=1000;emd=40;vc=1060;END"
        lv = R.session_levels(plan, paste)
        self.assertIn(("calls", 1030.0), lv)
        self.assertNotIn(("calls", 1050.0), lv)                         # already the call wall
        self.assertIn(("puts", 960.0), lv)
        self.assertIn(("em", 1040.0), lv)
        self.assertIn(("em", 960.0), lv)
        self.assertNotIn(("odte", 0.0), lv)                             # a zero is a missing value, not a level
        self.assertEqual(R.session_levels(plan), [("zg", 1010.0), ("cw", 1050.0), ("pw", 950.0), ("ag", 950.0)])


class TestStudy(unittest.TestCase):
    def days(self, n, bounce_at_level):
        """n sessions; every day price rises to 1020 then falls back. The level sits at 1020 (a bounce), the
        random strikes land at the same distance on other days, which see the same bounce, so no edge."""
        recs, levels = [], {}
        for i in range(n):
            s = f"2026-10-{i + 1:02d}"
            path = walk((10, 1020), (60, 990)) if bounce_at_level else walk((10, 1020), (60, 1060))
            recs.append(rec(path, session=s))
            levels[(s, "NQ")] = [("cw", 1020.0)]
        return recs, levels

    def test_same_tape_everywhere_is_no_edge(self):
        recs, levels = self.days(20, True)
        res = R.summarize(R.observations(recs, levels))
        cw = next(t for t in res["types"] if t["type"] == "cw")["h"]["15"]
        self.assertEqual(cw["touches"], 20)
        self.assertEqual(cw["bounce"]["rate"], 1.0)
        self.assertEqual(cw["verdict"], "few" if cw["touches"] < R.MIN_TOUCHES else "none")   # random strikes did the same

    def test_level_that_holds_where_random_strikes_do_not(self):
        # price tags the level and turns; on the other days the same distance is crossed on the way to 1060
        recs, levels = [], {}
        for i in range(24):
            s = f"2026-10-{i + 1:02d}"
            lvl = 1020.0 + 4 * (i % 2)                                   # alternate 1020 / 1024 so the strikes differ
            recs.append(rec(walk((10, lvl), (60, 990)), session=s))
            levels[(s, "NQ")] = [("cw", lvl)]
        res = R.summarize(R.observations(recs, levels))
        cw = next(t for t in res["types"] if t["type"] == "cw")["h"]["15"]
        self.assertEqual(cw["bounce"]["rate"], 1.0)
        self.assertLess(cw["bounce"]["random"], 1.0)
        self.assertEqual(cw["verdict"], "bounce")

    def test_random_strike_on_a_real_level_is_dropped(self):
        recs = [rec(walk((10, 1020), (60, 990)), session="2026-10-01"), rec(walk((10, 1020), (60, 990)), session="2026-10-02")]
        levels = {("2026-10-01", "NQ"): [("cw", 1020.0)], ("2026-10-02", "NQ"): [("pw", 1020.0)]}
        obs = R.observations(recs, levels)
        self.assertEqual([o for o in obs if not o["real"]], [])          # the only same-distance strike is a real level

    def test_minutes_record_and_parse(self):
        ts0 = 1793802600                                                  # 2026-11-04 09:30 ET
        raw = {"chart": {"result": [{"timestamp": [ts0 - 60, ts0, ts0 + 60, ts0 + 390 * 60],
                                     "indicators": {"quote": [{"open": [1, 2002, 2003, 9], "high": [1, 2004, 2005, 9],
                                                               "low": [1, 2001, 2002, 9], "close": [1, 2003, 2004, 9]}]}}]}}
        bars = R.parse_minutes(json.dumps(raw).encode(), date(2026, 11, 4))
        self.assertEqual([b[0] for b in bars], [0, 1])                    # before 09:30 and from 16:00 are dropped
        r = R.minutes_record({"session": "2026-11-04", "market": "NQ", "plan": {"ref": 1990.0, "em": 50.0, "underlying": "NDX"},
                              "outcome": {"open": 2000.0}}, bars)
        self.assertEqual((r["ratio"], r["bars"][0]), (1.001, [0, 2004.0, 2001.0, 2003.0]))

    def test_a_minute_that_cannot_be_true_is_not_kept(self):
        graded = {"session": "2026-11-04", "market": "NQ", "plan": {"ref": 2000.0, "em": 50.0}, "outcome": {"open": 2000.0}}
        bars = [[0, 2002.0, 2004.0, 2001.0, 2003.0], [1, 2003.0, 2005.0, 0, 2004.0], [2, 2003.0, math.nan, 2002.0, 2004.0],
                [3, 2003.0, math.inf, 2002.0, 2004.0], [4, 2003.0, 2005.0, 2002.0, 20.04], [5, 2003.0, 2501.0, 2002.0, 2004.0],
                [6, 2003.0, 2005.0, -2002.0, 2004.0], [7, 2003.0, 10 ** 400, 2002.0, 2004.0], [8, 2003.0, 2499.0, 1501.0, 2004.0]]
        r = R.minutes_record(graded, bars)
        self.assertEqual((r["ratio"], [b[0] for b in r["bars"]]), (1.001, [0, 8]))      # the last: wild, but within a quarter of the plan's price
        self.assertIsNone(R.minutes_record(graded, [[0, 20.02, *bars[0][2:]], *bars[1:]]))      # its first price makes the ratio: asked for again

    def test_an_answer_without_a_bar_is_asked_for_once_more_from_further_back(self):
        """30 Dec 2026: Yahoo answered for the day alone without a bar, and with all of them when asked for almost 8 days."""
        d, asked = date(2026, 12, 14), []
        o = int(datetime(2026, 12, 14, 9, 30, tzinfo=R.NY).timestamp())

        def get(url):
            p1, p2 = (int(url.split(f"{k}=")[1].split("&")[0]) for k in ("period1", "period2"))
            asked.append(((o - p1) / 3600, p2 - o))
            q = {k: [1.0, 2.0] for k in ("open", "high", "low", "close")}
            return json.dumps({"chart": {"result": [{"timestamp": [o - 86400, o], "indicators": {"quote": [q]}} if p1 < o - 1800 else {"indicators": {"quote": [{}]}}]}}).encode()
        self.assertEqual(R.fetch_minutes("NQ", d, get=get), [[0, 2.0, 2.0, 2.0, 2.0]])
        self.assertEqual(asked, [(0.5, 7.5 * 3600), (0.5 + 7 * 24 + 14, 7.5 * 3600)])

    def test_an_expired_contract_s_session_comes_from_the_continuous_series(self):
        raw, asked = json.dumps({"chart": {"result": [{"indicators": {"quote": [{}]}}]}}).encode(), []

        def get(url, code=404):
            asked.append(url.split("/chart/")[1].split("?")[0])
            if asked[-1].endswith(".CME"):
                raise urllib.error.HTTPError(url, code, "", None, None)
            return raw
        self.assertEqual(R.fetch_minutes("NQ", date(2026, 12, 8), get=get), [])
        self.assertEqual(asked, ["NQZ26.CME", "NQ%3DF", "NQ%3DF"])        # without a bar: once more, from further back
        with self.assertRaises(urllib.error.HTTPError):                   # any other failure waits for the next try
            R.fetch_minutes("NQ", date(2026, 12, 14), get=lambda u: get(u, 500))

    def test_a_session_saved_on_another_contract_is_read_through_its_replacement(self):
        saved = {"session": "2026-12-14", "market": "NQ", "index_open": 26349.0, "ratio": 1.000579, "em": 300.0, "close_min": 390,
                 "bars": [[0, 26370.0, 26360.0, 26364.25]]}
        got = R.corrected(saved)
        self.assertEqual((got["contract"], got["ratio"], got["em"]), ("NQH27.CME", round(26642.25 / 26349.0, 6), 300.0))
        self.assertEqual(saved["ratio"], 1.000579)                        # the saved record itself is not changed
        other = {**saved, "session": "2026-12-15"}
        self.assertIs(R.corrected(other), other)
        self.assertIsNone(R.corrected(None))

    def test_the_replacements_are_whole_sessions_on_one_contract(self):
        files = sorted(R.CORRECTED.glob("*.json"))
        self.assertEqual(len(files), 5)
        for f in files:
            r = json.loads(f.read_text(encoding="utf-8"))
            self.assertEqual(f.stem, f"{r['session']}_{r['market']}")
            self.assertEqual(r["contract"], R.contract(r["market"], date.fromisoformat(r["session"])))
            mins = [b[0] for b in r["bars"]]
            self.assertEqual((mins[0], mins[-1], mins == sorted(set(mins))), (0, 389, True))
            self.assertGreaterEqual(len(mins), 386)
            self.assertTrue(all(lo <= min(o, c) and max(o, c) <= h for _, o, h, lo, c in r["bars"]))
            steps = [abs(b[4] / a[4] - 1) for a, b in zip(r["bars"], r["bars"][1:])]
            self.assertLess(max(steps), 0.005, f.stem)                    # a contract change is a 1% step


if __name__ == "__main__":
    unittest.main()
