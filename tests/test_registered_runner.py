"""gexpro/registered.py: the registered studies follow their definition files, by hand-made sessions."""
import json
import math
import re
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from gexpro import registered as G
from gexpro import studies
from gexsys import marketcal
from gexpro.site import page_js
from tests.test_heavy_trial import made_day


def days(n, start="2026-12-28"):
    out, d = [], date.fromisoformat(start)
    while len(out) < n:
        if marketcal.is_trading_day(d) and not G.early(d.isoformat()):
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def rec(bars, em=100.0, ratio=1.0, op=1000.0):
    return {"index_open": op, "ratio": ratio, "em": em, "close_min": 390, "bars": bars}


def flat(p=1000.0, half=1.0, n=390):
    return [[m, p + half, p - half, p] for m in range(n)]


class Definitions(unittest.TestCase):
    def test_the_constants_are_the_files(self):
        d = {k: json.loads(p.read_text(encoding="utf-8")) for k, p in G.DEFS.items()}
        for k in d.keys() - {"heavy_lines"}:                                                       # it has its own words: tests/test_heavy_trial.py
            self.assertIn(G.START, d[k]["sessions"])
        r, h, f = d["regime_range"], d["regime_half_hour"], d["first_expiry_levels"]
        self.assertIn(f"seed {G.RR_SEED}", r["test"]["null"])
        self.assertIn(f"p < {G.RR_PASS}", r["test"]["pass"])
        self.assertIn(f"{G.RR_MIN} sessions in each group", r["minimum"])
        self.assertIn(f"seed {G.HH_SEED}", h["test"]["null"])
        self.assertIn(f"seed {G.HH_CI_SEED}", h["shown"])
        self.assertIn(f"p < {G.HH_PASS}", h["test"]["pass"])
        self.assertIn(f"{G.HH_MIN} sessions, of which at least {G.HH_SIDE}", h["minimum"])
        self.assertIn(f"fewer than {G.HH_BARS} bars", h["outcome"])
        self.assertEqual((len(G.SLOTS), G.SLOTS[0], G.SLOTS[-1]), (12, 30, 360))                    # 10:00 AM to 3:30 PM ET
        self.assertEqual([x.total_seconds() / 60 for x in G.AGE], [3, 15])
        self.assertIn(f"seed {G.FE_SEED}", f["test"]["interval"])
        self.assertIn(f"p < {G.FE_PASS}", f["test"]["pass"])
        self.assertIn(f"{G.FE_MIN} sessions and {G.FE_TOUCHES} real touches", f["minimum"])
        self.assertIn(f"{G.FE_TOUCH} x em", f["touch"])
        self.assertIn(f"{G.FE_SLIP} x em", f["held"])
        self.assertEqual(re.findall(r"NDX (\d+), SPX (\d+)", f["baseline"]), [(str(G.STEP["NQ"]), str(G.STEP["ES"]))])


class Overshoot(unittest.TestCase):
    """level_overshoot v1: how far price runs past a level after touching it, against the price across from it."""
    CALC = staticmethod(lambda **at: {"calc": {"levels": [{"name": k, "index": v} for k, v in at.items()]}})

    def test_the_constants_are_the_file_s(self):
        d = json.loads(G.DEFS["level_overshoot"].read_text(encoding="utf-8"))
        self.assertIn(f"seed {G.LO_SEED}", d["test"])
        self.assertIn(f"{G.REPS:,} resamples of whole days", d["test"])
        self.assertIn(f"first {G.LO_MIN} sessions", d["sample"])
        self.assertIn(f"within {G.LO_NEAR} expected moves", d["touch"])
        self.assertIn(f"at least {G.LO_NEAR} expected moves away", d["levels"])
        self.assertIn(f"fewer than {G.LO_BARS} bars", d["touch"])
        self.assertIn(f"the {G.LO_ROOM} minutes from the touch", d["past"])
        self.assertIn(G.START, d["sessions"])

    def test_the_prices_of_a_half_hour(self):
        bars = flat()
        bars[29][3] = 1000.5                                                                          # the last close before 10:00
        got = lambda **at: G.lo_prices(bars, 30, self.CALC(**at)["calc"], 100.0)
        self.assertEqual(got(nearest_call_1=1010, call_wall=1010, nearest_put_1=980), [("level", 1, 1010), ("mirror", -1, 991.0), ("level", -1, 980), ("mirror", 1, 1021.0)])
        self.assertEqual(got(nearest_call_1=990, put_wall=1005, call_wall=1002), [])                  # the wrong side of the price, or nearer than 2
        self.assertEqual(G.lo_prices(bars[30:], 30, self.CALC(call_wall=1010)["calc"], 100.0), [])    # nothing before the half hour
        bars[30][3] = bars[31][1] = 1200.0
        self.assertEqual(len(got(call_wall=1010)), 2)
        self.assertEqual(got(call_wall=1010)[1], ("mirror", -1, 991.0))                               # what comes after moves nothing

    def test_how_far_past(self):
        def past(level, side=1, **at):                                                                # at: {minute: high}, or {minute: low} on side -1
            bars = flat(half=0.5)
            for m, v in at.items():
                bars[int(m[1:])][1 if side > 0 else 2] = v
            return G.lo_past(bars, 30, side, level, 100.0)
        self.assertAlmostEqual(past(1010, m40=1008.5), -0.015)                                        # 2 near enough, never reached
        self.assertIsNone(past(1010, m40=1007.5))
        self.assertIsNone(past(1010, m30=1020.0))                                                     # the minute the levels were made in
        self.assertIsNone(past(1010, m60=1020.0))                                                     # the next half hour's
        self.assertAlmostEqual(past(1010, m40=1010, m69=1030, m70=1050), 0.20)                         # 30 bars, the touching one the first
        self.assertAlmostEqual(past(990, -1, m40=989, m45=970), 0.20)
        late = flat(half=0.5)
        late[389][1] = 1013.0
        self.assertAlmostEqual(G.lo_past(late, 360, 1, 1010, 100.0), 0.03)                            # to the close, no further

    def test_a_session_in_index_points_at_its_plan_s_ratio(self):
        bars = [[m, (p + 0.5) * 1.25, (p - 0.5) * 1.25, p * 1.25] for m in range(390) for p in [1015.0 if 35 <= m < 40 else 1000.0]]
        row = lambda m: self.CALC(nearest_call_1=1010) if m == 30 else {"calc": None} if m == 60 else None if m == 90 else self.CALC(call_wall=1100)
        got, none = G.lo_session(rec(bars, ratio=1.25), row)
        self.assertEqual((none, [k for k, _ in got]), (2, ["level"]))
        self.assertAlmostEqual(got[0][1], 0.055)
        thin = [b for b in bars if not 40 <= b[0] < 46]                                               # 24 bars
        self.assertEqual(G.lo_session(rec(thin, ratio=1.25), row)[0], [])

    def test_the_days_that_count(self):
        ds, some, no = days(70), {"touches": [("level", 0.1)], "em": 100.0}, {"touches": [], "em": 100.0}
        per = {d: {"NQ": some, "ES": no} for d in ds[:50]}
        self.assertEqual(len(G.lo_days(per)), 50)
        self.assertEqual(len(G.lo_days({**per, ds[50]: {"NQ": some}})), 50)                           # ES is not graded yet
        self.assertEqual(len(G.lo_days({**per, ds[50]: {"NQ": some}, ds[51]: {"NQ": some, "ES": some}})), 52)
        self.assertEqual(len(G.lo_days({**per, ds[50]: {"NQ": no, "ES": no}})), 50)                   # no touch at all
        full = {d: {"NQ": some, "ES": some} for d in ds}
        self.assertEqual([d for d, _ in G.lo_days(full)], ds[:60])
        self.assertEqual(G.lo_days({}), [])

    def test_the_test_finds_a_difference_and_only_then(self):
        def day(i, gap):
            t = [("level", (i * 7 + k) % 11 / 20) for k in range(3)] + [("mirror", gap + (i * 5 + k) % 11 / 20) for k in range(3)]
            return {"NQ": {"touches": t, "em": 300.0}, "ES": {"touches": t[:1], "em": 50.0}}
        ds = days(60)
        r = G.lo_test([(d, day(i, 0.2)) for i, d in enumerate(ds)], 200)
        self.assertAlmostEqual(r["statistic"], -0.2)
        self.assertEqual((r["pass"], r["sessions"], r["touches"]), (True, 60, {"level": 240, "mirror": 180}))
        self.assertAlmostEqual(r["room"]["NQ"]["level"]["points"]["median"], 300 * r["room"]["NQ"]["level"]["moves"]["median"])
        self.assertEqual((r["room"]["ES"]["level"]["touches"], r["room"]["ES"]["mirror"]), (60, {"touches": 0, "moves": None, "points": None}))
        self.assertEqual(r["roll_weeks"]["sessions"], sum(marketcal.roll_week(date.fromisoformat(d)) for d in ds))
        self.assertIn("passed: half the touches ran 0.25 of the day's expected move past a level, 0.45 past", G.says("level_overshoot", r))
        same = G.lo_test([(d, day(i, 0.0)) for i, d in enumerate(ds)], 200)
        self.assertFalse(same["pass"])
        self.assertTrue(same["interval"][0] <= same["statistic"] <= same["interval"][1])


class RegimeRange(unittest.TestCase):
    def session(self, d, regime="POSITIVE", **kw):
        p = {"regime": regime, "em": 100.0, "em_def": "close_v1", "regime_def": "regime_vote v1", "frozen_at": f"{d}T15:04:00+00:00"}
        return {"session": d, "market": "NQ", "status": "graded", "plan": dict(p, **kw), "outcome": {"high": 1150.0, "low": 1000.0}}

    def test_what_counts_and_what_is_left_out(self):
        a, b, c, e = days(4)
        half = "2027-11-26"                                                                          # the day after Thanksgiving
        rows, left = G.rr_rows([self.session("2026-12-23"), self.session(a), self.session(b, "INDETERMINATE"), self.session(c, em_def=None),
                                self.session(e, rebuilt=True), self.session(half)], "NQ")
        self.assertEqual(rows, [(a, "POSITIVE", 1.5)])
        self.assertEqual(left, {"no clear regime": 1, "another plan rule": 1, "rebuilt plan": 1, "early close": 1})

    def test_the_sample_is_the_shortest_run_and_never_moves(self):
        ds = days(60)
        rows = [(d, "NEGATIVE" if i % 2 else "POSITIVE", 1 + (i % 2) * 0.5 + i / 1000) for i, d in enumerate(ds)]
        self.assertIsNone(G.rr_sample(rows[:39]))
        self.assertEqual(G.rr_sample(rows[:40]), rows[:40])
        self.assertEqual(G.rr_sample(rows), rows[:40])
        r = G.rr_test(rows[:40], 400)
        self.assertAlmostEqual(r["statistic"], 0.501, places=9)
        self.assertEqual((r["p"], r["pass"]), (1 / 401, True))
        same = G.rr_test([(d, k, 1.0) for d, k, _ in rows[:40]], 100)
        self.assertEqual((same["statistic"], same["p"], same["pass"]), (0.0, 1.0, False))


class HalfHour(unittest.TestCase):
    def test_ranges_are_logs_over_the_move_and_need_25_bars(self):
        w = G.hh_session(rec(flat(), em=50.0, ratio=2.0), ["POSITIVE"] + [None] * 11)
        self.assertEqual(w[0], ["POSITIVE", math.log(2 / 100), math.log(2 / 100)])                   # high - low 2, em 50 x 2
        self.assertIsNone(w[5][0])
        thin = [b for b in flat() if not 60 <= b[0] < 66]                                            # 24 bars from 10:30 to 11:00
        got = G.hh_session(rec(thin), ["NEGATIVE"] * 12)
        self.assertEqual([i for i, x in enumerate(got) if x[1] is None], [1, 2])                     # as "next", then as "last"
        self.assertEqual([x[0] for x in got], ["NEGATIVE"] * 12)                                       # its label stays with the row
        self.assertFalse(G.hh_usable(G.hh_session(rec([]), ["NEGATIVE"] * 12)))

    def test_the_baseline_removes_the_clock_and_the_last_half_hour(self):
        rows = [(d, [["NEGATIVE" if (i + k) % 3 == 0 else "POSITIVE", (i * 7 + k * 5) % 11 / 10, 0.0] for k in range(12)]) for i, d in enumerate(days(40))]
        for i, (_, w) in enumerate(rows):
            for k, x in enumerate(w):
                x[2] = 0.2 * k + 0.6 * x[1]
        self.assertTrue(all(abs(r) < 1e-9 for rs in G.hh_residuals(rows) for r in rs))
        for _, w in rows:
            for x in w:
                x[2] += 0.3 * (x[0] == "NEGATIVE")
        r = G.hh_test(rows, 200)
        self.assertAlmostEqual(r["statistic"], 0.3, delta=0.02)
        self.assertTrue(r["interval"][0] <= r["statistic"] <= r["interval"][1])

    def test_the_label_is_the_newest_usable_one_3_to_15_minutes_old(self):
        d = days(1)[0]
        ten = marketcal.rth_open_dt(date.fromisoformat(d)) + timedelta(minutes=30)
        def snap(root, mins, label, **kw):
            t = (ten - timedelta(minutes=mins)).astimezone(timezone.utc)
            f = root / t.strftime("%Y%m%d") / f"{t:%H%M%S}_000000.json"
            f.parent.mkdir(exist_ok=True)
            f.write_text(json.dumps({"asof": t.isoformat(), "chain": "tradier", "status": "OK", "regime": label,
                                     "regime_vote": {"version": "regime_vote v1", "label": label}, **kw}), encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap(root, 16, "NEGATIVE")
            self.assertIsNone(G.labels_of(root, d)[0])                                                # too old
            snap(root, 14, "NEGATIVE")
            snap(root, 2, "POSITIVE")                                                                 # too fresh: its quotes may be later
            snap(root, 5, "POSITIVE", status="UNAVAILABLE")
            self.assertEqual(G.labels_of(root, d)[0], "NEGATIVE")
            snap(root, 6, "INDETERMINATE")
            self.assertEqual(G.labels_of(root, d)[0], "INDETERMINATE")                                # no clear regime: not an older one
            self.assertEqual(G.labels_of(root, d)[1:], [None] * 11)


class FirstExpiry(unittest.TestCase):
    def test_levels_from_the_paste(self):
        self.assertEqual(G.r0_levels("GEX1;R0=C1010.00:9,C1020.00:8,C1010.00:7,C1040.00:6,P990.00:5,P1020.00:4,P970.00:1,P960.00:1,A1.00:1;x0=0DTE"),
                         [("C", 1010.0), ("C", 1020.0), ("P", 990.0), ("P", 970.0)])

    def test_touch_and_held(self):
        def at(lv, *bumps):
            b = flat()
            for m, hi in bumps:
                b[m] = [m, hi, 999.0, 1000.0]
            return G.reach(rec(b), lv)
        self.assertEqual(at(1050.0), "untouched")
        self.assertEqual(at(1050.0, (100, 1048.9)), "untouched")
        self.assertEqual(at(1050.0, (100, 1049.0)), "held")                                          # within 1% of the move
        self.assertEqual(at(1050.0, (100, 1055.0)), "held")                                          # 5% past is a slip
        self.assertEqual(at(1050.0, (100, 1055.1)), "broke")
        self.assertEqual(at(1050.0, (100, 1049.0), (160, 1056.0)), "broke")                          # the 60th minute counts
        self.assertEqual(at(1050.0, (100, 1049.0), (161, 1056.0)), "held")
        self.assertEqual((at(1050.0, (330, 1049.0)), at(1050.0, (331, 1049.0))), ("held", "late"))
        self.assertEqual(at(1001.0), "no side")
        low = flat()
        low[50] = [50, 1001.0, 944.0, 1000.0]
        self.assertEqual(G.reach(rec(low), 950.0), "broke")

    def test_plain_strikes_skip_their_own_session_and_its_levels(self):
        rows = [("a", rec(flat()), [("C", 1050.0)]), ("b", rec(flat(2000.0), op=2000.0), [("C", 2072.0)])]
        with mock.patch.object(G, "reach", wraps=G.reach) as r:
            got = G.fe_plain(rows, "NQ")
        self.assertEqual([len(x) for x in got], [1, 1])
        self.assertEqual({c.args[1] for c in r.call_args_list}, {1050.0, 2072.0, 1070.0, 2050.0})     # +72 -> 1070, +50 -> 2050
        rows[1] = ("b", rec(flat(2000.0), op=2000.0), [("C", 2051.0)])                                # 1050 is session a's own C1
        self.assertEqual([len(x) for x in G.fe_plain(rows, "NQ")], [0, 0])

    def test_one_run_saved_for_good(self):
        with tempfile.TemporaryDirectory() as tmp:
            made = []
            make = lambda: made.append(1) or {"p": 0.5}
            a = G._once(Path(tmp) / "registered", "first_expiry_levels", "NQ", make)
            b = G._once(Path(tmp) / "registered", "first_expiry_levels", "NQ", lambda: {"p": 0.0})
            self.assertEqual((a, len(made)), (b, 1))
            self.assertEqual(a["sha256"], G.sha("first_expiry_levels"))


class WholeRun(unittest.TestCase):
    """Forty-five full sessions through run(), as the page calls it."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root, self.files, self.joined, self.days = Path(self.tmp.name), {}, [], days(45)
        labels = {}
        for i, d in enumerate(self.days):
            k = "NEGATIVE" if i % 2 else "POSITIVE"
            s = {"session": d, "market": "NQ", "status": "graded", "outcome": {"high": 1100.0 + 10 * (i % 2) + i / 100, "low": 1000.0},
                 "plan": {"regime": k, "em": 100.0, "em_def": "close_v1", "regime_def": "regime_vote v1", "frozen_at": f"{d}T13:20:00+00:00", "ratio": 1.0}}
            self.joined.append(s)
            r = dict(rec([[m, 1002.0 + (i * 7 + m // 30) % 5, 998.0, 1000.0] for m in range(390)]), session=d, market="NQ")
            r["bars"][100][1], r["bars"][200][2] = 1030.0, 960.0
            self.files.update({f"sessions/{d}_NQ.json": json.dumps(s).encode(), f"minutes/{d}_NQ.json": json.dumps(r).encode(),
                               f"pastes/{d}_NQ.txt": f"GEX1;R0=C{1010 + 10 * (i % 3)}.00:9,P{960 + 10 * (i % 3)}.00:5".encode()})
            labels[d] = [k] * 12
        p = mock.patch.object(G, "labels_kept", side_effect=lambda folder, d: labels[d])
        p.start(); self.addCleanup(p.stop)
        for name in ("rr_test", "hh_test", "fe_test", "lo_test"):                                     # 50 draws are enough here
            real = getattr(G, name)
            p = mock.patch.object(G, name, side_effect=lambda *a, real=real: real(*a, 50))
            p.start(); self.addCleanup(p.stop)

    def go(self, vol):
        row = lambda d, m, t: {"calc": {"levels": [{"name": "nearest_call_1", "index": 1003.0}]}}
        return G.run(self.joined, self.files, self.root / "snapshots", self.root, lambda m: vol, row)

    def test_the_two_markets_test_waits_for_both_and_runs_once(self):
        x = self.go({})
        self.assertIs(x["NQ"]["level_overshoot"], x["ES"]["level_overshoot"])
        for name in list(self.files):                                                                 # ES too: the newest day counts
            if "_NQ" in name:
                self.files[name.replace("_NQ", "_ES")] = self.files[name]
        self.assertEqual(self.go({})["NQ"]["level_overshoot"]["have"], 45)
        with mock.patch.object(G, "LO_MIN", 45):
            r = self.go({})["ES"]["level_overshoot"]["result"]
            self.assertEqual((r["sessions"], r["market"], r["sha256"]), (45, "NQ+ES", G.sha("level_overshoot")))
            with mock.patch.object(G, "lo_test", side_effect=AssertionError("a second run")):
                self.assertEqual(self.go({})["NQ"]["level_overshoot"]["result"], r)

    def test_the_trial_of_the_heavy_lines_is_worked_out_once_when_it_is_full(self):
        T, real = G.T, G.T.test
        days = [made_day(i, [("turned", 3.0)] * 4 + [("through", -1.0)] * 6, ["turned"] + ["through"] * 9) for i in range(29)]
        with mock.patch.object(T, "closed", lambda state: days), mock.patch.object(T, "test", side_effect=lambda ds: real(ds, 50)) as made:
            x = self.go({})
            self.assertIs(x["NQ"]["heavy_lines"], x["ES"]["heavy_lines"])
            self.assertEqual((x["NQ"]["heavy_lines"]["have"], x["NQ"]["heavy_lines"]["result"], made.call_count), (290, None, 0))
            self.assertIn("290 so far on 29 days", x["NQ"]["heavy_lines"]["basis"])
            days += [made_day(29, [("turned", 3.0)] * 10, ["through"] * 10), made_day(30, [("through", -1.0)] * 10, ["through"] * 10)]     # the 31st is not in it
            r = self.go({})["ES"]["heavy_lines"]["result"]
            self.assertEqual((r["turns"]["heavy"], r["days"], r["market"], r["sha256"]), ([126, 300], 30, "NQ+ES", G.sha("heavy_lines")))
            self.assertEqual((self.go({})["NQ"]["heavy_lines"]["result"], made.call_count), (r, 1))
            self.assertTrue(G.says("heavy_lines", r).startswith("Price turned at heavy lines more often than at other prices, and a trade there paid"))
        self.assertTrue((self.root / "registered" / "heavy_lines_v2_NQ+ES.json").exists())            # where the level watch reads it

    def test_a_damaged_day_of_that_trial_hides_no_other_study(self):
        want = {k: x for k, x in self.go({})["NQ"].items() if k != "heavy_lines"}
        f = G.T.folder(self.root) / "2026-12-30.json"
        f.parent.mkdir(parents=True)
        f.write_text('{"day": ', encoding="utf-8")
        with self.assertLogs(G.log, "ERROR"):
            got = self.go({})["NQ"]
        x = got.pop("heavy_lines")
        self.assertEqual((got, x["have"], x["result"], x["basis"]), (want, 0, None, "not counted now: a closed day of the trial cannot be read (JSONDecodeError)"))

    def test_a_half_hour_that_may_still_come_is_waited_for(self):
        """A day captured by the cloud can be graded here before its ledger rows arrive, and the result is saved for good."""
        for name in list(self.files):
            self.files[name.replace("_NQ", "_ES")] = self.files[name]
        lost = self.days[-1]
        row = lambda d, m, t: None if d == lost else {"calc": {"levels": [{"name": "nearest_call_1", "index": 1003.0}]}}
        go = lambda: G.run(self.joined, self.files, self.root / "snapshots", self.root, lambda m: {}, row)["NQ"]["level_overshoot"]
        with mock.patch.object(G, "LO_MIN", 44):
            self.assertEqual(go()["result"]["sessions"], 44)                                          # the gap is after the sample
            next((self.root / "registered").glob("level_overshoot*")).unlink()
            lost = self.days[42]
            x = go()
            self.assertEqual((x["have"], x["result"]), (44, None))
            self.assertIn("the result waits", x["basis"])
            lost = self.days[20]                                                                      # long gone: it will not come
            self.assertEqual(go()["result"]["sessions"], 44)

    def test_a_result_waits_for_the_volatility_history_and_the_counts_do_not(self):
        nq = self.go({})["NQ"]
        self.assertEqual([(k, x["have"], x["result"] is None) for k, x in nq.items()],
                         [("regime_range", 22, True), ("regime_half_hour", 45, True), ("first_expiry_levels", 45, False), ("level_overshoot", 44, True),
                          ("heavy_lines", 0, True)])
        self.assertIn("waits", nq["regime_range"]["basis"])
        self.assertEqual([f.name for f in (self.root / "registered").iterdir()], ["first_expiry_levels_v2_NQ.json"])
        nq = self.go({self.days[0]: 20.0})["NQ"]
        self.assertEqual(nq["regime_range"]["result"]["vol_median"], {"POSITIVE": 20.0, "NEGATIVE": None})
        for f in (self.root / "registered").iterdir():
            json.loads(f.read_text(encoding="utf-8"), parse_constant=self.fail)                       # no NaN in a saved result
        for k, x in nq.items():
            if k not in ("level_overshoot", "heavy_lines"):                                           # ES has none here: 44 of its 60 days; no day of the trial is closed
                self.assertEqual(x["result"]["sessions"], 40)
                self.assertIn(" sessions", G.says(k, x["result"]))
        self.assertEqual(self.go({})["NQ"], nq)                                                      # saved: no second run, no download

    def test_the_levels_are_read_at_the_ratio_frozen_with_the_plan(self):
        """first_expiry_levels v2 (24 Dec 2026): the record's own ratio was up to 63 NQ points off. The half-hour study keeps v1's record."""
        d = self.days[0]
        s = json.loads(self.files[f"sessions/{d}_NQ.json"])
        own = json.loads(self.files[f"minutes/{d}_NQ.json"])
        s["plan"]["ratio"] = own["ratio"] * 1.002
        self.files[f"sessions/{d}_NQ.json"] = json.dumps(s).encode()
        g = G.tradier_rows(self.files, "NQ")[0][0]
        self.assertEqual((g["rec"]["ratio"], g["at_plan"]["ratio"]), (own["ratio"], own["ratio"] * 1.002))
        self.assertAlmostEqual(g["at_plan"]["index_open"] * g["at_plan"]["ratio"], own["index_open"] * own["ratio"], delta=0.13)   # the same first trade
        with mock.patch.object(G, "fe_real", side_effect=G.fe_real) as fe:
            self.go({})
        self.assertEqual(fe.call_args_list[0][0][0][0][1]["ratio"], own["ratio"] * 1.002)
        del s["plan"]["ratio"]
        self.files[f"sessions/{d}_NQ.json"] = json.dumps(s).encode()
        for f in (self.root / "registered").iterdir():
            f.unlink()
        x = self.go({})["NQ"]
        self.assertEqual((x["first_expiry_levels"]["have"], x["first_expiry_levels"]["left_out"], x["regime_half_hour"]["have"]),
                         (44, {"no futures ratio in the plan": 1}, 45))

    def test_a_corrected_contract_is_used(self):
        with mock.patch.object(G, "corrected", side_effect=lambda r: dict(r, bars=[])) as c:
            got, left = G.tradier_rows(self.files, "NQ")
        self.assertEqual((got, left, c.call_count), ([], {"no 1-minute record": 45}, 45))


class OnThePage(unittest.TestCase):
    def test_counts_only_before_the_minimum(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = {"markets": {"NQ": {"needs": []}, "ES": {"needs": []}}}
            now = datetime(2026, 12, 24, 5, tzinfo=timezone.utc)
            with mock.patch.object(studies, "tradier_dir", return_value=Path(tmp) / "trackrecord-tradier"):
                studies.with_registered(out, {}, now)
            rows = out["markets"]["NQ"]["needs"]
            self.assertEqual([(r["study"], r["have"], r["need"], r["reached"]) for r in rows],
                             [("regime_range", 0, 20, False), ("regime_half_hour", 0, 40, False), ("first_expiry_levels", 0, 40, False),
                              ("level_overshoot", 0, 60, False), ("heavy_lines", 0, 300, False)])
            # 20 sessions of each regime take 40 at best (it said 26 Jan, 24 Dec 2026)
            self.assertEqual({r["study"]: r["est_date"] for r in rows}, dict.fromkeys(("regime_range", "regime_half_hour", "first_expiry_levels"), "2027-02-24")
                             | {"level_overshoot": "2027-03-24", "heavy_lines": "2027-02-26"})      # its first day is 4 Jan 2027
            self.assertFalse((Path(tmp) / "registered").exists())
            self.assertNotIn("%", " ".join(r["basis"] for r in rows))

    def test_the_clean_test_of_all_levels_runs_once_at_its_minimum(self):
        """studies/level_reaction/pooled_v1.json named it and nothing would have run it (24 Dec 2026)."""
        L = studies.L
        rows = lambda s, rules: [{"cat": "touch", "outcome": "reject"}] * 30
        day = lambda d, m: {"session": d, "market": m}
        ran = []
        def run(ss):
            ran.append(sorted({s["session"] for s in ss}))
            return {"pooled": {"touches": 30 * len(ss), "days": len(ran[-1]), "difference": 0.05, "interval": [0.01, 0.09]}}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(L, "session_levels", rows), mock.patch.object(L, "run", run):
            go = lambda ss: studies.clean_pooled(ss, Path(tmp))
            old = [day("2026-12-24", m) for m in ("NQ", "ES")]
            self.assertEqual(go(old), {"from": "2026-12-28", "touches": 0, "need": 400, "days": 0, "result": None})
            days = [f"2027-01-{n:02d}" for n in range(4, 14)]
            six = [day(d, m) for d in days[:6] for m in ("NQ", "ES")]
            self.assertEqual((go(old + six)["touches"], ran), (360, []))
            half = go(old + six + [day(days[6], "NQ")])                       # ES not graded yet: that day waits
            self.assertEqual((half["touches"], half["result"], ran), (360, None, []))
            full = [day(d, m) for d in days for m in ("NQ", "ES")]
            x = go(old + full)
            self.assertEqual((x["touches"], x["days"], ran), (420, 7, [days[:7]]))     # the shortest run of days, no more
            self.assertEqual((x["result"]["touches"], x["result"]["market"]), (420, "NQ+ES"))
            self.assertEqual((go(old + full)["result"], len(ran)), (x["result"], 1))   # saved: never run again

    def test_a_failure_leaves_the_other_studies(self):
        out = {"markets": {"NQ": {"needs": [1]}}}
        with mock.patch.object(G, "run", side_effect=ValueError("x")), self.assertLogs("gexpro.studies"):
            studies.with_registered(out, {})
        self.assertEqual((out["markets"]["NQ"]["needs"], out["registered"]), ([1], {"unavailable": "ValueError: x"}))

    def test_the_card_reserves_room_for_the_rows(self):
        js = page_js()
        self.assertIn("backtestView:[259,571,", js)                    # eight rows, measured at 1366 and 1920 px on 29 Dec 2026
        self.assertIn("if(STATIC) DEFAULT_H.wide.backtestView[1] = 262;", js)                        # three on the hosted site
        self.assertLess(js.index("const STATIC"), js.index("if(STATIC) DEFAULT_H"))

    def test_every_study_has_a_name_and_a_line(self):
        js = page_js()
        names = js.split("const STUDY_NAME = {", 1)[1].split("};", 1)[0]
        for k in G.DEFS:
            self.assertIn(k + ":", names)
        self.assertIn("no edge found", G.says("regime_range", {"pass": False, "p": 0.4, "sessions": 40, "medians": {"POSITIVE": 1.0, "NEGATIVE": 1.1}}))


if __name__ == "__main__":
    unittest.main()
