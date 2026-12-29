"""Levels through the day (gexsys/quant/day.py, studies/quant/v8.json "day") and its reader in gexpro/quant.py."""
import json
import math
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from gexpro import catchup
from gexpro.quant import DAY_FETCH_S, QuantComponent
from gexsys import marketcal
from gexsys.quant import day, odds

D = date(2026, 12, 16)                                   # a Wednesday, a full session
OPEN, CLOSE = marketcal.rth_open_dt(D), marketcal.rth_close_dt(D)


def at(h, m, d=D):
    return datetime(d.year, d.month, d.day, h, m, tzinfo=marketcal.NY)


def row(t, lv, em=300.0, ref=20000.0, rebuilt=None):
    names = ("zero_gamma", "call_wall", "put_wall", "abs_gamma")
    return {"slot": t.isoformat(), "rebuilt": rebuilt,
            "calc": {"ref": ref, "em": {"daily_points": em}, "levels": [{"name": n, "index": v} for n, v in zip(names, lv)]}}


def bar(t, o, h, lo, c):
    return [int(t.timestamp()), o, h, lo, c, 0]


ROWS = [row(at(9, 30), (20000, 20100, 19900, 19900)),
        row(at(10, 0), (20010, 20100, 19900, 19900), rebuilt={"file": "x", "on": "2026-12-19"}),
        row(at(10, 30), (20050, 20150, 19900, 19850)),
        {"slot": at(11, 0).isoformat(), "calc": None, "why": "no usable calculation"}]
BARS = [bar(at(9, 59), 20015, 20025, 20010, 20020), bar(at(10, 0), 20020, 20120, 20000, 20100),
        bar(at(10, 29), 20070, 20075, 20055, 20060), bar(at(10, 30), 20060, 20070, 19995, 20000),
        bar(at(15, 59), 20000, 20005, 19990, 20000)]


def s_at(t, em=300.0, ref=20000.0):
    return odds.SESSION_PART * em / ref * math.sqrt((CLOSE - t).total_seconds() / (CLOSE - OPEN).total_seconds())     # the cash hours' part


class Slots(unittest.TestCase):
    def test_half_hours_and_touch_slots_follow_the_calendar(self):
        hh = day.half_hours(D)
        self.assertEqual((hh[0], hh[-1], len(hh)), (OPEN, CLOSE, 14))
        ts = day.touch_slots(D)
        self.assertEqual((ts[0], ts[1], ts[-1], len(ts)), (at(9, 45), at(10, 0), at(15, 30), 13))
        early = date(2026, 11, 27)                          # the day after Thanksgiving closes at 1:00 PM ET
        self.assertEqual((day.half_hours(early)[-1], len(day.half_hours(early))), (at(13, 0, early), 8))
        self.assertEqual((day.touch_slots(early)[-1], len(day.touch_slots(early))), (at(12, 30, early), 7))

    def test_level_of_and_by_slot(self):
        c = ROWS[0]["calc"]
        self.assertEqual((day.level_of(c, "call_wall"), day.level_of(c, "max_pain"), day.level_of(None, "x")),
                         (20100.0, None, None))
        self.assertIsNone(day.level_of({"levels": [{"name": "zero_gamma", "index": None}]}, "zero_gamma"))
        got = day.by_slot(ROWS + [{"slot": "not a time", "calc": {}}])
        self.assertEqual(sorted(got), sorted(t.timestamp() for t in (at(9, 30), at(10, 0), at(10, 30))))   # no calc: left out

    def test_price_is_the_newest_minute_that_ended_by_the_slot_and_not_older_than_five_minutes(self):
        t = at(10, 0).timestamp()
        self.assertEqual(day.price_at(BARS, t), 20020.0)                    # the 9:59 bar ends at 10:00
        self.assertIsNone(day.price_at([bar(at(9, 53), 1, 1, 1, 7)], t))     # ended 9:54: 360 s, older than 300
        self.assertEqual(day.price_at([bar(at(9, 54), 1, 1, 1, 7)], t), 7.0)  # ended 9:55: exactly 300 s
        self.assertIsNone(day.price_at([bar(at(10, 0), 1, 1, 1, 9)], t))     # the 10:00 bar ends after the slot

    def test_the_range_after_a_slot_is_the_bars_that_open_from_it_to_the_close(self):
        self.assertEqual(day.after(BARS, at(10, 0).timestamp(), CLOSE.timestamp()), (19990, 20120))
        self.assertEqual(day.after(BARS, at(10, 30).timestamp(), CLOSE.timestamp()), (19990, 20070))
        self.assertIsNone(day.after(BARS, CLOSE.timestamp(), CLOSE.timestamp()))


class Record(unittest.TestCase):
    def setUp(self):
        self.r = day.record([{"day": D.isoformat(), "rows": ROWS, "bars": BARS}], "NQ")

    def test_persistence_by_hand(self):
        P = self.r["persist"]
        # steps 9:30 -> 10:00 and 10:00 -> 10:30 (11:00 has no calculation): ZG 10, 40; CW 0, 50; PW 0, 0; Ab1 0, 50
        self.assertEqual({k: (v["steps"], v["stayed"], v["median_move"]) for k, v in P.items()},
                         {"ZG": (2, 1, 25.0), "CW": (2, 1, 25.0), "PW": (2, 2, 0.0), "Ab1": (2, 1, 25.0)})
        self.assertEqual(P["PW"]["rate"], 1.0)
        self.assertEqual(P["ZG"]["kept_n"], 0)                              # not every half-hour: not counted
        self.assertEqual(self.r["tolerance_pts"], 25.0)

    def test_touch_odds_by_hand(self):
        s10 = {x["slot"]: x for x in self.r["slots"]}
        self.assertEqual(sorted(s10), ["10:00", "10:30"])
        a, b = s10["10:00"], s10["10:30"]
        # 10:00: S 20020, range [19990, 20120]: ZG 20010 and CW 20100 reached, PW = Ab1 19900 (counted once) not
        self.assertEqual((a["n"], a["touched"]), (3, 2))
        pa = [odds.touch(20020.0, L, s_at(at(10, 0))) for L in (20010, 20100, 19900)]
        self.assertAlmostEqual(a["model"], sum(pa) / 3, places=12)
        self.assertAlmostEqual(a["brier"], ((pa[0] - 1) ** 2 + (pa[1] - 1) ** 2 + pa[2] ** 2) / 3, places=12)
        # 10:30: S 20060, range [19990, 20070]: only ZG 20050
        self.assertEqual((b["n"], b["touched"]), (4, 1))
        self.assertEqual((self.r["all"]["n"], self.r["all"]["touched"]), (7, 3))
        self.assertAlmostEqual(self.r["all"]["rate"], 3 / 7)

    def test_counts_and_honesty_fields(self):
        r = self.r
        self.assertEqual((r["status"], r["sessions"], r["first"], r["last"]), ("ok", 1, "2026-12-16", "2026-12-16"))
        self.assertEqual((r["rows_used"], r["rebuilt_rows"]), (3, 1))
        self.assertEqual(r["partial"], [{"day": "2026-12-16", "rows": 3, "of": 15}])
        self.assertEqual(r["skipped"], {"no_row": 11, "no_price": 0, "no_bars": 0})
        self.assertEqual(r["roll_week_sessions"], int(marketcal.roll_week(D)))

    def test_a_level_at_the_price_is_left_out(self):
        rows = [row(at(10, 0), (20020, 20100, 19900, 19800))]
        r = day.record([{"day": D.isoformat(), "rows": rows, "bars": BARS}], "NQ")
        self.assertEqual(r["slots"][0]["n"], 3)                             # ZG = S: its chance is 1 by definition

    def test_a_slot_uses_nothing_after_it_but_the_outcome(self):
        later = [dict(x) for x in ROWS]
        later[2] = row(at(10, 30), (1, 2, 3, 4))                             # a later row changes
        bars = [b for b in BARS] + [bar(at(9, 40), 1, 99999, 1, 5)]           # an earlier bar changes nothing but the past
        r = day.record([{"day": D.isoformat(), "rows": later, "bars": bars}], "NQ")
        a, b = {x["slot"]: x for x in r["slots"]}["10:00"], {x["slot"]: x for x in self.r["slots"]}["10:00"]
        self.assertEqual((a["n"], a["touched"], a["model"]), (b["n"], b["touched"], b["model"]))

    def test_no_price_no_bars_and_nothing_at_all(self):
        r = day.record([{"day": D.isoformat(), "rows": ROWS, "bars": []}], "NQ")
        self.assertEqual(r["skipped"]["no_price"], 2)
        self.assertEqual(r["slots"], [])
        self.assertEqual(day.record([], "ES")["status"], "unavailable")
        self.assertEqual(day.record([{"day": "2026-12-19", "rows": ROWS, "bars": BARS}], "NQ")["status"], "unavailable")
        self.assertEqual(day.record([{"day": D.isoformat(), "rows": [row(at(10, 0), (1, 2, 3, 4), em=0)], "bars": BARS}],
                                    "ES")["skipped"]["no_price"], 1)

    def test_es_tolerance_and_kept(self):
        rows = [row(t, (6800, 6850, 6750, 6750), ref=6800.0, em=60.0) for t in day.half_hours(D)]
        rows[5] = row(day.half_hours(D)[5], (6806, 6850, 6750, 6750), ref=6800.0, em=60.0)
        r = day.record([{"day": D.isoformat(), "rows": rows, "bars": []}], "ES")
        P = r["persist"]
        self.assertEqual((P["ZG"]["kept"], P["ZG"]["kept_n"], P["CW"]["kept"]), (0, 1, 1))   # 6 points > 5
        self.assertEqual((P["ZG"]["steps"], P["ZG"]["stayed"]), (13, 11))


class SessionRanges(unittest.TestCase):
    def test_one_session_gives_its_own_rate_and_draws_repeat(self):
        self.assertEqual(day.session_ci([(3, 4)]), (0.75, 0.75))
        self.assertIsNone(day.session_ci([]))
        self.assertIsNone(day.session_ci([(0, 0)]))
        per = [(1, 4), (4, 4), (0, 3), (2, 5), (3, 3), (1, 2)]
        a = day.session_ci(per)
        self.assertEqual(a, day.session_ci(per))                             # seeded: the same range every time
        self.assertTrue(0 <= a[0] < 11 / 21 < a[1] <= 1)

    def test_the_range_is_by_session_not_by_row(self):
        # one session with 40 rows all touched and one with 40 none: a row-level range would be narrow around 50%,
        # but two sessions can only say "somewhere from 0 to 1"
        lo, hi = day.session_ci([(40, 40), (0, 40)])
        self.assertEqual((lo, hi), (0.0, 1.0))

    def test_record_rows_carry_their_sessions(self):
        r = day.record([{"day": D.isoformat(), "rows": ROWS, "bars": BARS}], "NQ")
        self.assertEqual((r["all"]["sessions"], r["persist"]["ZG"]["sessions"]), (1, 1))
        self.assertEqual(r["all"]["ci"], (3 / 7, 3 / 7))


class Definition(unittest.TestCase):
    def test_v8_has_the_day_section_and_keeps_v7(self):
        root = Path(__file__).resolve().parent.parent / "studies" / "quant"
        v7, v8 = (json.loads((root / f).read_text(encoding="utf-8")) for f in ("v7.json", "v8.json"))
        self.assertEqual(v8["version"], 8)
        self.assertIn("25", v8["day"]["persistence"])
        self.assertIn("300 s", v8["day"]["price"])
        self.assertIn("seed 20261219", v8["day"]["ci"])
        self.assertIn("2000 draws", v8["day"]["ci"])
        self.assertEqual((day.BOOT_REPS, day.BOOT_SEED), (2000, 20261219))
        for k in v7:
            if k not in ("version", "written", "changes"):
                self.assertEqual(v8[k], v7[k], k)
        self.assertEqual((day.TOL, day.PRICE_MAX_S), ({"NQ": 25.0, "ES": 5.0}, 300))


class Reader(unittest.TestCase):
    def test_the_component_reads_finished_days_and_the_archive_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "ledger" / "NQ-TRADIER"
            folder.mkdir(parents=True)
            (folder / "2026-12-16.jsonl").write_text("".join(json.dumps(r) + "\n" for r in ROWS))
            (folder / "2026-12-17.jsonl").write_text(json.dumps(row(at(10, 0, date(2026, 12, 17)), (1, 2, 3, 4))) + "\n")
            calls = []

            def archive(want):
                calls.append(1)
                files = {"days/2026-12-16/NDX-1m.json": json.dumps({"bars": BARS}).encode(),
                         "days/2026-12-16/GSPC-1m.json": json.dumps({"bars": []}).encode(),
                         "days/2026-12-16/NQF-1m.json": b"{}"}
                return {f: b for f, b in files.items() if want(f)}

            class W:
                cfg = type("c", (), {"market": "NQ"})()
            w = W()
            c = QuantComponent(workers=lambda: {"NQ-TRADIER": w}, root=Path(tmp), record_dirs=[], tradier=lambda: None,
                               quiet=lambda n: True, local=True, fetch=lambda m, tf, *_: [], archive=archive)
            mid17 = at(12, 0, date(2026, 12, 17)).astimezone(timezone.utc)
            c.through_day("NQ", w, mid17)                                   # starts the archive read, in its own thread
            c._arc_thread.join(5)
            got = c.through_day("NQ", w, mid17)                              # 17 Dec not finished: not wanted
            self.assertEqual((got["status"], got["sessions"], got["source"], got["waiting"]), ("ok", 1, "TRADIER", []))
            self.assertEqual(len(calls), 1)
            self.assertNotIn("NQF", json.dumps(sorted(c._arc)))
            after17 = marketcal.rth_close_dt(date(2026, 12, 17)) + timedelta(minutes=5)
            got = c.through_day("NQ", w, after17)                            # finished, no bars yet: named, not re-read yet
            self.assertEqual((len(calls), got["waiting"], got["sessions"]), (1, ["2026-12-17"], 1))
            c._arc_at -= DAY_FETCH_S
            c.through_day("NQ", w, after17)
            c._arc_thread.join(5)
            self.assertEqual(len(calls), 2)                                  # half an hour later: read again
            with (folder / "2026-12-16.jsonl").open("a") as f:               # a changed day file is counted again
                f.write(json.dumps(row(at(11, 30), (20000, 20100, 19900, 19900))) + "\n")
            self.assertEqual(c.through_day("NQ", w, after17)["rows_used"], 4)
            self.assertEqual(got["unsaved"], [])
            (folder / "2026-12-22.jsonl").write_text(json.dumps(row(at(10, 0, date(2026, 12, 22)), (1, 2, 3, 4))) + "\n")
            late = c.through_day("NQ", w, marketcal.rth_close_dt(date(2026, 12, 22)) + timedelta(minutes=5))
            self.assertEqual(late["unsaved"], ["2026-12-18", "2026-12-21"])      # two sessions without a row between days that have one: named, the weekend is not
            names = [x["name"] for x in c.sources()]
            self.assertIn("Quant: index 1-minute bars", names)
            self.assertEqual(c.through_day("ES", type("X", (), {})(), after17)["status"], "unavailable")

    def test_an_archive_failure_keeps_what_is_held_and_says_why(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "ledger" / "NQ-TRADIER"
            folder.mkdir(parents=True)
            (folder / "2026-12-16.jsonl").write_text(json.dumps(ROWS[0]) + "\n")

            def archive(want):
                raise RuntimeError("git failed")
            w = type("W", (), {"cfg": type("c", (), {"market": "NQ"})()})()
            c = QuantComponent(workers=lambda: {"NQ-TRADIER": w}, root=Path(tmp), record_dirs=[], tradier=lambda: None,
                               quiet=lambda n: True, local=True, fetch=lambda m, tf, *_: [], archive=archive)
            c.through_day("NQ", w, CLOSE + timedelta(hours=1))
            c._arc_thread.join(5)
            got = c.through_day("NQ", w, CLOSE + timedelta(hours=1))
            self.assertEqual((got["status"], got["waiting"]), ("unavailable", ["2026-12-16"]))
            self.assertIn("git failed", c.arc_status["error"])


class Audit(unittest.TestCase):
    """L17 of tools/stress/lookahead_audit.py."""
    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools" / "stress"))
        import lookahead_audit
        self.audit = lookahead_audit
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        (self.folder / "NQ-TRADIER").mkdir()
        (self.folder / "NQ-TRADIER" / "2026-12-16.jsonl").write_text("".join(json.dumps(r) + "\n" for r in ROWS))
        self._read = catchup.read_branch
        catchup.read_branch = lambda branch, want=None: {"days/2026-12-16/NDX-1m.json": json.dumps({"bars": BARS}).encode()}

    def tearDown(self):
        catchup.read_branch = self._read
        self.tmp.cleanup()

    def test_clean_days_pass_and_a_faulty_ledger_day_is_named(self):
        self.assertEqual(self.audit.audit_day([], self.folder), [])
        bad = self.audit.audit_day(["L13 NQ-TRADIER/2026-12-16 2026-12-16T10:00:00-05:00: calculation after its slot"], self.folder)
        self.assertEqual(len(bad), 1)
        self.assertIn("L17 levels through the day read NQ-TRADIER/2026-12-16", bad[0])
        self.assertEqual(self.audit.audit_day([], self.folder / "none"), [])                 # no ledger: SKIP

    def test_a_price_that_peeks_at_later_bars_is_caught(self):
        real = day.price_at
        day.price_at = lambda bars, t: float(max(bars, key=lambda b: b[0])[4])            # the last bar of the day
        try:
            bad = self.audit.audit_day([], self.folder)
        finally:
            day.price_at = real
        self.assertTrue(bad and all(b.startswith("L17 NQ-TRADIER/2026-12-16") for b in bad), bad)


if __name__ == "__main__":
    unittest.main()
