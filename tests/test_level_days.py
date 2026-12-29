"""The record of a level and a day (gexpro/level_days.py): made-up days, one for each reason why Alpha Ledger, Quant and the Edge
tests count the same wall differently; then many random ones against the records' own counts."""
import json
import random
import tempfile
import unittest
from pathlib import Path

from gexpro import level_days as D
from gexpro import reaction_lab, studies
from gexsys.quant import odds
from trackrecord import reactions, score
from trackrecord.joined import on_tick

RULES = json.loads(reaction_lab.DEFINITION.read_text(encoding="utf-8"))["rules"]
BAR = {"open": 20000.0, "high": 20250.0, "low": 19950.0, "close": 20100.0}


def day(n, bar=BAR, rebuilt=False, market="NQ", status="graded", **plan):
    """A session of the Alpha Ledger, graded by the record's own rule. The call wall at 20200, the put wall at 19700."""
    d = f"2026-12-{n:02d}"
    p = {"session": d, "market": market, "ref": 20000.0, "em": 200.0, "zg": 20050.0, "cw": 20200.0, "pw": 19700.0, "ag": 20300.0,
         "bias": "Bullish", **plan}
    return {"session": d, "market": market, "status": status, "source": "tradier", "rebuilt": rebuilt, "plan": p,
            "outcome": score.grade(p, bar) if status == "graded" else None}


def hour(s, kind="CW", cat="touch", out="reject", **more):
    return {"session": s["session"], "market": s["market"], "source": s["source"], "type": kind, "cat": cat, "level": 20260.0,
            **({"outcome": out, "minute": 7} if cat == "touch" else {}), **more}


def wall(days, hours=None, before=None, key="CW"):
    return D.counts(D.build(days, hours=hours), "NQ", before)["walls"][key]


def left(parts):
    """The parts that are not zero."""
    return {k: v for k, v in parts.items() if v not in (0, {"k": 0, "n": 0})}


class Parts(unittest.TestCase):
    def test_a_wall_counted_by_all_three(self):
        s = day(1)
        w = wall([s], [hour(s)], "2026-12-02")
        self.assertEqual((w["close"], w["day"], w["hour"]), ({"k": 1, "n": 1}, {"k": 1, "n": 1}, {"n": 1, "reject": 1, "break": 0, "stall": 0}))
        self.assertEqual((left(w["close_to_day"]), left(w["close_to_hour"])), ({}, {}))

    def test_quant_leaves_out_the_day_it_shows(self):
        w = wall([day(1), day(2)], before="2026-12-02")
        self.assertEqual((w["close"], w["day"], left(w["close_to_day"])), ({"k": 2, "n": 2}, {"k": 1, "n": 1}, {"shown": {"k": -1, "n": -1}}))

    def test_a_near_touch_counts_in_alpha_ledger_only(self):
        w = wall([day(1, dict(BAR, high=20195.0))])                          # 5 points short, 10 count as touched (5% of 200)
        self.assertEqual((w["close"]["n"], w["day"]["n"], left(w["close_to_day"])), (1, 0, {"near": {"k": -1, "n": -1}}))

    def test_a_wall_already_past_the_plans_price_counts_in_quant_only(self):
        s = day(1, cw=19980.0)                                                # a call wall below the price: the grade leaves it out
        w = wall([s], [hour(s)])
        self.assertIsNone(s["outcome"]["cw"])
        self.assertEqual((w["close"]["n"], w["day"], left(w["close_to_day"])), (0, {"k": 1, "n": 1}, {"past_plan": {"k": 1, "n": 1}}))
        self.assertEqual(left(w["close_to_hour"]), {"past_plan": 1})

    def test_a_close_exactly_on_the_wall(self):
        w = wall([day(1, dict(BAR, close=20200.0))])                           # held for the grade (not beyond), not for Quant (not below)
        self.assertEqual((w["close"], w["day"], left(w["close_to_day"])), ({"k": 1, "n": 1}, {"k": 0, "n": 1}, {"on_level": {"k": -1, "n": 0}}))

    def test_why_a_touch_is_not_in_the_edge_tests(self):
        s = day(1)
        for h, part in ((hour(s, cat="gap_through"), "jumped"), (hour(s, cat="at_open"), "at_open"), (hour(s, dependent=True), "same_price"),
                        (hour(s, cat="no_prior_close"), "no_prior_close"), (hour(s, cat="untouched"), "not_in_minutes"),
                        (hour(s, "PW"), "not_in_study")):
            w = wall([s], [h])
            self.assertEqual((w["hour"]["n"], left(w["close_to_hour"])), (0, {part: -1}), part)

    def test_what_only_the_edge_tests_count(self):
        far, late = day(1, dict(BAR, high=20100.0)), day(2, rebuilt=True)
        w = wall([far, late], [hour(far, out="break"), hour(late)])
        self.assertEqual((w["close"]["n"], w["close_rebuilt"], w["day"]["n"]), (0, {"k": 1, "n": 1}, 0))
        self.assertEqual((w["hour"], left(w["close_to_hour"])), ({"n": 2, "reject": 1, "break": 1, "stall": 0}, {"only_minutes": 1, "rebuilt": 1}))

    def test_bias_and_sessions(self):
        days = [day(1), day(2, bias="Bearish"), day(3, bias="Neutral"), day(4, rebuilt=True), day(7, status="pending"), day(1, market="ES")]
        c = D.counts(D.build(days, hours=[hour(days[0])]), "NQ", "2026-12-07")
        self.assertEqual((c["bias"], c["sessions"]), ({"live": {"k": 1, "n": 2}, "rebuilt": {"k": 1, "n": 1}}, {"live": 3, "rebuilt": 1}))
        self.assertEqual((c["study_sessions"], c["through"]), ({"live": 1, "rebuilt": 0}, "2026-12-04"))
        self.assertEqual(D.shown(D.build(days), "NQ"), "2026-12-07")            # waiting for its close: the one Quant shows


class Many(unittest.TestCase):
    def test_the_counts_are_the_records_own(self):
        rng, seen = random.Random(29), set()
        days, hours = [], []
        for i in range(1, 29):
            near = lambda side: round(20000 + side * rng.choice((-20, 40, 100, 100, 160)), 2)
            o, c = 20000 + rng.choice((-60, 0, 60)), 20000 + rng.choice((-120, -40, 40, 100, 120))
            bar = {"open": o, "close": c, "high": max(o, c) + rng.choice((0, 32, 55)), "low": min(o, c) - rng.choice((0, 32, 55))}
            s = day(i, bar, rebuilt=rng.random() < 0.2, cw=near(1), pw=near(-1), bias=rng.choice(("Bullish", "Bearish", "Neutral")))
            days.append(s)
            hours += [hour(s, k, rng.choice(("touch", "touch", "touch", "gap_through", "at_open", "untouched", "no_prior_close")),
                           rng.choice(("reject", "break", "stall")), dependent=rng.random() < 0.2) for k in ("CW", "PW", "Ab1")]
        live, before = [s for s in days if not s["rebuilt"]], days[-1]["session"]
        c = D.counts(D.build(days, hours=hours), "NQ", before)
        summary, late = score.summarize(live), score.summarize([s for s in days if s["rebuilt"]])
        quant = odds.record(live, before)["types"]
        self.assertEqual([c["bias"]["live"][x] for x in "kn"], [summary["bias"][x] for x in "kn"])
        for key, name in (("CW", "call_wall"), ("PW", "put_wall")):
            w = c["walls"][key]
            self.assertEqual([w["close"][x] for x in "kn"], [summary[name]["held"][x] for x in "kn"])
            self.assertEqual([w["close_rebuilt"][x] for x in "kn"], [late[name]["held"][x] for x in "kn"])
            self.assertEqual((w["day"]["k"], w["day"]["n"]), (quant[key]["held"], quant[key]["hold_n"]))
            self.assertEqual(w["hour"]["n"], len(reaction_lab.counted([h for h in hours if h["type"] == key])))
            for x in "kn":
                self.assertEqual(w["close"][x] + sum(p[x] for p in w["close_to_day"].values()), w["day"][x])
            self.assertEqual(w["close"]["n"] + sum(w["close_to_hour"].values()), w["hour"]["n"])
            seen |= set(left(w["close_to_day"])) | set(left(w["close_to_hour"]))
        self.assertLessEqual({"shown", "near", "past_plan", "on_level", "jumped", "at_open", "same_price", "rebuilt"}, seen)      # the days hold them


class Rows(unittest.TestCase):
    def test_a_day_whose_two_ratios_give_two_results(self):
        """The index's opening print was old, so the first prints' ratio lies 0.1% above the plan's: 20 points on every level. Price
        came to within a point of the call wall by the plan's ratio, and never near it by the other one."""
        s = day(28, ratio=1.0, cw=20100.0)
        raw = {"session": s["session"], "market": "NQ", "underlying": "NDX", "index_open": 19980.0, "ratio": 1.001, "em": 200.0,
               "bars": [[m, h, h - 5, h - 2] for m, h in ((0, 20002.0), (1, 20050.0), (2, 20099.0), (3, 20060.0), (9, 20020.0))]}
        rec = reactions.at_plan_ratio(raw, s["plan"])
        x = reactions.react(rec, 20100.0)
        paste = {"session": s["session"], "market": "NQ", "source": "tradier", "ratio": 1.0, "paste": "cw=20100;R=C20100:9,C20300:5,P19700:4",
                 "levels": [{"name": "CW", "index": 20100.0, "touch": {"at": x["minute"], "out": x["out"]}},
                            {"name": "C1", "index": 20300.0, "touch": {"at": None, "out": {}}}]}
        inp = reaction_lab.session_input(s, raw, paste["paste"], 19990.0)
        hours = [dict(r, source="tradier") for r in reaction_lab.session_levels(inp, RULES)]
        rec = D.build([s], [paste], hours)
        rows = {r["key"]: r for r in rec["rows"]}
        self.assertEqual((rows["CW"]["price"], rows["CW"]["first"]["at"]), (20100.0, 2))
        self.assertEqual((rows["CW"]["hour"]["price"], rows["CW"]["hour"]["cat"]), (20120.1, "untouched"))
        self.assertEqual((rec["days"][0]["ratio_of"], rec["days"][0]["ratio"]), ("plan", 1.0))
        # C1 of the first expiry is another strike than C1 of all expiries; the study's Ab1 is AG
        self.assertEqual((rows["C1"]["index"], rows["C1"]["hour"], rows["all:C1"]["index"], rows["all:C1"]["first"]), (20300.0, None, 20100.0, None))
        self.assertEqual(rows["all:C1"]["price"], 20100.0)                      # the same strike as the wall: the same price on every page
        self.assertEqual((rows["AG"]["index"], rows["AG"]["hour"]["price"], "Ab1" in rows), (20300.0, 20320.3, False))
        self.assertEqual((rows["ZG"]["crossed"], rows["ZG"]["close"], rows["CW"]["crossed"]), (True, None, None))

    def test_a_day_without_a_saved_paste_has_the_studys_ratio(self):
        s = day(1)
        rec = D.build([s], hours=[hour(s)])
        cw = next(r for r in rec["rows"] if r["key"] == "CW")
        self.assertEqual((cw["price"], cw["first"], rec["days"][0]["ratio_of"]), (on_tick(20260.0), None, "first prints"))
        self.assertIsNone(next(r for r in rec["rows"] if r["key"] == "PW")["price"])      # no ratio is known: no price is made up

    def test_a_row_of_another_plan_is_not_this_plans(self):
        s = day(1)
        other = [dict(hour(s), source="occ"), hour(day(2), out="stall"), dict(hour(day(3)), dependent=True)]
        self.assertTrue(all(r["hour"] is None for r in D.build([s], hours=other)["rows"]))
        w = wall([s], other)                                                       # but the Edge tests count it: the sum still ends at their number
        self.assertEqual((w["hour"], left(w["close_to_hour"])), ({"n": 2, "reject": 1, "break": 0, "stall": 1}, {"not_in_study": -1, "other_plan": 2}))

    def test_a_day_waiting_for_its_close_has_no_result(self):
        r = D.build([day(1, status="pending")])["rows"]
        self.assertEqual(({x["key"] for x in r}, {(x["close"], x["crossed"], x["day"], x["first"], x["hour"]) for x in r}),
                         ({"ZG", "CW", "PW", "AG"}, {(None,) * 5}))


class Files(unittest.TestCase):
    def test_hour_is_empty_until_both_files_are_of_one_run(self):
        s = day(1)
        with tempfile.TemporaryDirectory() as tmp:
            put = lambda name, x: Path(tmp, name).write_text(json.dumps(x), encoding="utf-8")
            c = D.LevelDays(lambda: [s], lambda: (200, b'{"pastes": []}'), Path(tmp), "joined")
            get = c.routes()["/api/level-days"]
            hours = lambda q: get({"market": ["NQ"], **q})[1]["counts"]["walls"]["CW"]["hour"]
            self.assertIsNone(hours({}))                                            # neither file yet
            self.assertIn("not worked out yet", get({"market": ["NQ"]})[1]["why"])
            put("studies-joined.json", {"key": "a", "series": {"id": "joined"}, "computed_at": "t"})
            put("studies-joined-levels.json", {"key": "b", "rows": [hour(s)]})
            got = get({"market": ["NQ"]})[1]
            self.assertEqual((got["counts"]["walls"]["CW"]["close_to_hour"], {r["hour"] and 1 for r in got["rows"]}), (None, {None}))
            put("studies-joined-levels.json", {"key": "a", "rows": [hour(s)]})
            self.assertEqual(hours({})["n"], 1)
            self.assertIsNone(D.study_rows(Path(tmp), {"key": "a", "series": {"id": "joined"}, "unavailable": "no graded session"}))      # no count of 0
            only = get({"market": ["NQ"], "only": ["counts"]})[1]
            self.assertEqual((only["counts"], "rows" in only, only["why"]), (get({"market": ["NQ"]})[1]["counts"], False, None))
            Path(tmp, "studies-joined-levels.json").write_text("{", encoding="utf-8")      # cut short: as if it were not there
            self.assertIsNone(hours({}))
            self.assertEqual(get({"market": ["YM"]})[0], 404)
            self.assertEqual(c.build_static(Path(tmp), Path(tmp)), {})

    def test_the_file_names_are_the_studies_own(self):
        self.assertEqual(studies.levels_file(Path("x"), "joined"), Path("x", "studies-joined-levels.json"))


if __name__ == "__main__":
    unittest.main()
