"""A level stays until it has to move (gexsys/steady.py): the walls by studies/wall_hold/v3.json, C1 to Ab3 by studies/name_hold/v1.json.
Made-up strikes and gamma."""
import json
import math
import random
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from gexsys import steady
from gexsys.levels import RANK0_N, RANK0_WINDOW, ranked_levels
from tools import levels_recount as L
from tools import verify_tradier as V

UTC = timezone.utc
AT = datetime(2026, 12, 23, 15, 3, tzinfo=UTC)                  # 10:03 AM in New York, a full session
EARLY = datetime(2026, 12, 23, 13, 3, tzinfo=UTC)               # 8:03 AM: before the cash session
ROOT = Path(__file__).resolve().parents[1]
MINUTE = timedelta(minutes=1)


def strikes(**calls):
    """{"s30770": 1.1} -> by_strike with that call gamma (billions) and a small put side."""
    return {float(k[1:]): {"call": v * 1e9, "put": -1e7, "abs": v * 1e9 + 1e7, "net": 0, "call_oi": v * 100, "put_oi": 1} for k, v in calls.items()}


def one(by, spot=30690.0, prev=None, at=AT, underlying="NDX"):
    """One calculation: levels.summarize's own pick, then the hold."""
    pick = lambda side, ok: max((k for k in by if ok(k)), key=lambda k: abs(by[k][side]), default=None)
    level = lambda k, side: None if k is None else {"price": k, "metric": side, "value": abs(by[k][side])}
    s = {"underlying": underlying, "status": "OK", "ref_price": spot, "asof": at.isoformat(),
         "call_wall": level(pick("call", lambda k: k >= spot), "call"), "put_wall": level(pick("put", lambda k: k <= spot), "put"),
         "abs_gamma": level(pick("abs", lambda k: True), "abs")}
    if s["call_wall"]:
        s["call_wall"]["oi"] = by[s["call_wall"]["price"]]["call_oi"]
    steady.apply(s, by, at, prev)
    return s


def run(days, spot=lambda i: 30690.0, start=AT, prev=None):
    """The call wall of each minute's calculation: days[i] is its strikes."""
    out = []
    for i, by in enumerate(days):
        prev = one(by, spot=spot(i), prev=prev, at=start + i * MINUTE)
        out.append(prev["call_wall"])
    return out


class Walls(unittest.TestCase):
    def test_two_strikes_that_are_almost_tied_do_not_take_turns(self):
        # 23 Dec 2026, NQ: the call wall went back and forth between two strikes all session
        got = run([strikes(s30770=a, s30970=b) for a, b in [(1.14, 1.10), (1.10, 1.14)] * 10])
        self.assertEqual({x["price"] for x in got}, {30770.0})
        self.assertEqual({x["top"] for x in got}, {30770.0, 30970.0})           # the raw pick did jump, and is kept on file
        self.assertEqual(got[-1]["value"], 1.10e9)                              # the held strike's own gamma, never the larger one's
        self.assertAlmostEqual(got[-1]["oi"], 110)

    def test_a_clearly_bigger_strike_moves_it_once_that_has_lasted(self):
        m = steady.MARGIN
        small, big = strikes(s30770=1.0, s30970=1 + m - 0.01), strikes(s30770=1.0, s30970=1 + m + 0.01)
        self.assertEqual({x["price"] for x in run([strikes(s30770=1.0, s30970=0.9)] + [small] * 30)}, {30770.0})
        got = run([strikes(s30770=1.0, s30970=0.9)] + [big] * 8)
        self.assertEqual([x["price"] for x in got], [30770.0] * 6 + [30970.0] * 3)
        self.assertEqual(got[3]["lead"], {"price": 30970.0, "since": (AT + MINUTE).isoformat()})
        self.assertNotIn("lead", got[-1])
        # one calculation in which it is not starts the clock again; another strike that takes the lead goes on with it
        self.assertEqual({x["price"] for x in run([strikes(s30770=1.0, s30970=0.9)] + ([big] * 4 + [small]) * 5)}, {30770.0})
        got = run([strikes(s30770=1.0, s30970=0.9)] + [big] * 3 + [strikes(s30770=1.0, s31070=1.5)] * 3)
        self.assertEqual([x["price"] for x in got][-2:], [30770.0, 31070.0])

    def test_price_through_a_wall_has_to_stay_there(self):
        by = strikes(s30770=1.0, s30970=0.98)
        at_it = run([by] * 20, spot=lambda i: 30690.0 if i == 0 else 30770.0)
        self.assertEqual({x["price"] for x in at_it}, {30770.0})
        self.assertNotIn("crossed", at_it[-1])                                  # at it is not through it
        through = run([by] * 20, spot=lambda i: 30690.0 if i == 0 else 30775.0)
        self.assertEqual([x["price"] for x in through], [30770.0] * 16 + [30970.0] * 4)
        self.assertEqual((through[5]["crossed"], through[5]["top"]), ({"since": (AT + MINUTE).isoformat()}, 30970.0))
        back = run([by] * 60, spot=lambda i: 30775.0 if i % 10 else 30765.0)    # in and out of it all the time: the same wall
        self.assertEqual({x["price"] for x in back}, {30770.0})
        far = 30770.0 * (1 + steady.FAR)
        self.assertEqual([x["price"] for x in run([by] * 3, spot=lambda i: [30690.0, far - 1, far + 1][i])], [30770.0, 30770.0, 30970.0])

    def test_outside_the_cash_session_and_after_a_hole_it_moves_at_once(self):
        # so the levels of the 9:30 plan are made as before the clocks came in
        a, b = strikes(s30770=1.0, s30970=0.9), strikes(s30770=1.0, s30970=1.5)
        self.assertEqual([x["price"] for x in run([a, b], start=EARLY)], [30770.0, 30970.0])
        self.assertEqual([x["price"] for x in run([a, a], spot=lambda i: [30690.0, 30771.0][i], start=EARLY)], [30770.0, 30970.0])
        first = one(a)
        self.assertEqual(one(b, prev=first, at=AT + steady.GAP)["call_wall"]["price"], 30770.0)
        self.assertEqual(one(b, prev=first, at=AT + steady.GAP + MINUTE)["call_wall"]["price"], 30970.0)

    def test_an_etf_strike_that_moves_one_step_is_the_same_wall(self):
        # a QQQ strike sits at 30,560 or at 30,570 as the ratio moves: the printed level stays
        first = one(strikes(s30800=0.5, s30850=0.9))
        moved = one({**strikes(s30800=0.5), **strikes(s30860=0.9)}, prev=first)["call_wall"]
        self.assertEqual((moved["price"], moved["top"], moved["value"]), (30850.0, 30860.0, 0.9e9))

    def test_a_strike_one_step_away_moves_it_after_15_minutes(self):
        got = run([strikes(s30800=0.5, s30850=0.9)] + [strikes(s30800=0.5, s30850=0.2, s30860=0.9)] * 18)
        self.assertEqual([x["price"] for x in got], [30850.0] * 16 + [30860.0] * 3)
        self.assertNotIn("beside", got[-1])

    def test_a_slot_that_changes_back_starts_the_clock_again(self):
        got = run([strikes(s30850=0.9) if i % 10 == 0 else strikes(s30860=0.9) for i in range(60)])
        self.assertEqual({(x["price"], x["value"]) for x in got}, {(30850.0, 0.9e9)})

    def test_a_reading_too_old_or_unreadable_holds_nothing(self):
        first, by = one(strikes(s30770=1.0, s30970=0.99)), strikes(s30770=0.99, s30970=1.0)
        self.assertEqual(one(by, prev=first, at=AT + steady.KEEP)["call_wall"]["price"], 30770.0)
        for prev, at in ((first, AT + steady.KEEP + timedelta(seconds=1)), (first, AT - timedelta(seconds=1)), (None, AT), ({"call_wall": None}, AT)):
            self.assertEqual(one(by, prev=prev, at=at)["call_wall"]["price"], 30970.0)

    def test_a_held_strike_with_no_gamma_left_is_dropped(self):
        first = one(strikes(s30770=1.0, s30970=0.5))
        self.assertEqual(one(strikes(s30970=0.5), prev=first)["call_wall"]["price"], 30970.0)
        self.assertEqual(one(strikes(s30970=0.5), prev=first, spot=30771.0)["call_wall"]["price"], 30970.0)      # nor one price is through

    def test_only_indexes_with_a_known_step(self):
        s = one(strikes(s30770=1.0), underlying="AAPL")
        self.assertNotIn("wall_hold", s)
        self.assertNotIn("top", s["call_wall"])


def book(**nets):
    """{"s30700": 2.0} -> the first expiration's strikes: its net gamma in billions, calls above zero and puts below it."""
    return {float(k[1:]): {"call": max(v, 0) * 1e9, "put": min(v, 0) * 1e9, "net": v * 1e9, "abs": abs(v) * 1e9, "call_oi": 1, "put_oi": 1} for k, v in nets.items()}


def first(by, spot=30690.0, prev=None, at=AT, exp="2026-12-23", underlying="NDX"):
    """One calculation's first expiration: the plain pick (levels.ranked_levels) and its walls, then the hold."""
    wall = lambda side, ok: max(({"price": k, "value": abs(v[side])} for k, v in by.items() if v[side] and ok(k)), key=lambda x: x["value"], default=None)
    s = {"underlying": underlying, "status": "OK", "ref_price": spot, "asof": at.isoformat(),
         "extras": {"nearest": {"expiration": exp, "ranked": ranked_levels(by, spot, RANK0_WINDOW, RANK0_N), "zero_gamma": None,
                                "call_wall": wall("call", lambda k: k >= spot), "put_wall": wall("put", lambda k: k <= spot)}}}
    steady.apply_names(s, by, at, prev)
    return s


def names(s):
    return {code + str(i): x["price"] for side, code in (("call", "C"), ("put", "P"), ("abs", "Ab")) for i, x in enumerate(s["extras"]["nearest"]["ranked"][side], 1)}


def through(days, start=AT, spot=lambda i: 30690.0):
    prev, out = None, []
    for i, by in enumerate(days):
        prev = first(by, spot(i), prev, start + i * MINUTE)
        out.append(prev)
    return out


class Names(unittest.TestCase):
    def test_the_first_calculation_and_those_outside_the_session_are_the_plain_pick(self):
        by = book(s30700=2.0, s30800=1.5, s30600=-1.0)
        plain = ranked_levels(by, 30690.0, RANK0_WINDOW, RANK0_N)
        got = first(by)["extras"]["nearest"]["ranked"]
        self.assertEqual({k: [x["price"] for x in v] for k, v in got.items()}, {k: [x["price"] for x in v] for k, v in plain.items()})
        for side in got:
            for x, y in zip(got[side], plain[side]):
                self.assertAlmostEqual(x["share"], y["share"], 5)
                self.assertAlmostEqual(x["value"], y["value"])
        early = through([by, book(s30700=1.5, s30800=2.0, s30600=-1.0)], EARLY)
        self.assertEqual([names(s)["C1"] for s in early], [30700.0, 30800.0])
        self.assertNotIn("names", early[-1])
        self.assertEqual(early[-1]["extras"]["nearest"]["ranked"], ranked_levels(book(s30700=1.5, s30800=2.0, s30600=-1.0), 30690.0, RANK0_WINDOW, RANK0_N))

    def test_two_places_about_as_strong_keep_their_names(self):
        a, b = book(s30700=2.0, s30800=1.9, s30600=-1.0, s30500=-0.9), book(s30700=1.8, s30800=2.1, s30600=-0.9, s30500=-1.0)
        got = through([a, b] * 20)
        self.assertEqual({(names(s)["C1"], names(s)["P1"], names(s)["Ab1"]) for s in got}, {(30700.0, 30600.0, 30700.0)})
        self.assertEqual([s["names"]["pick"]["call"][0] for s in got[:3]], [30700.0, 30800.0, 30700.0])       # the pick did jump, and is kept on file

    def test_a_short_jump_moves_no_name_and_a_lasting_one_does(self):
        a, b = book(s30700=2.0, s30800=1.0, s30600=-1.0), book(s30700=1.0, s30800=2.0, s30600=-1.0)
        self.assertEqual({names(s)["C1"] for s in through([a] * 5 + [b] + [a] * 10)}, {30700.0})
        c1 = [names(s)["C1"] for s in through([a] * 5 + [b] * 15)]
        turn = c1.index(30800.0)
        self.assertTrue(5 < turn < 15, turn)
        self.assertEqual(set(c1[turn:]), {30800.0})                              # once, and not back

    def test_a_name_is_taken_only_by_a_place_that_is_more_than_pass_stronger(self):
        for more, want in ((steady.PASS - 0.01, 30700.0), (steady.PASS + 0.01, 30800.0)):
            got = through([book(s30700=2.0, s30800=1.0)] + [book(s30700=1.0, s30800=1.0 + more)] * 60)
            self.assertEqual(names(got[-1])["C1"], want)
            self.assertEqual({names(got[-1])["C1"], names(got[-1])["C2"]}, {30700.0, 30800.0})

    def test_a_place_keeps_its_strike_when_the_one_beside_it_grows(self):
        # a QQQ strike that changes the NDX slot it is counted at: 30,700 and 30,710 are one place, whichever holds more
        got = through([book(s30700=2.0, s30710=1.9, s30900=1.0), book(s30700=1.9, s30710=2.0, s30900=1.0)] * 10)
        self.assertEqual({names(s)["C1"] for s in got}, {30700.0})
        self.assertAlmostEqual(got[-1]["extras"]["nearest"]["ranked"]["call"][0]["value"], 3.9e9)       # the gamma of both, now

    def test_shown_are_the_gamma_of_now_and_the_averaged_share(self):
        a, b = book(s30700=3.0, s30600=-1.0), book(s30700=1.0, s30600=-1.0)
        got = through([a, b])[-1]["extras"]["nearest"]["ranked"]["call"][0]
        keep = math.exp(-1 / steady.TAU)
        self.assertAlmostEqual(got["value"], 1e9)
        self.assertAlmostEqual(got["share"], keep * 0.75 + (1 - keep) * 0.5, 5)

    def test_a_place_whose_gamma_has_turned_has_no_name(self):
        got = through([book(s30700=3.0, s30800=1.0, s30600=-1.0), book(s30700=-0.5, s30800=1.0, s30600=-1.0)])
        self.assertGreater(dict((x[0], x[1]) for x in got[-1]["names"]["shares"])[30700.0], 0)          # its average still is a call's
        self.assertEqual(names(got[-1])["C1"], 30800.0)
        self.assertNotIn(30700.0, [v for k, v in names(got[-1]).items() if k[0] in "CP"])

    def test_another_expiration_an_old_or_a_foreign_calculation_hold_nothing(self):
        a, b = book(s30700=2.0, s30800=1.0), book(s30700=1.0, s30800=2.0)
        was = first(a)
        self.assertEqual(names(first(b, prev=was, at=AT + MINUTE))["C1"], 30700.0)
        for kw in ({"exp": "2026-12-24"}, {"at": AT + steady.KEEP + MINUTE}, {"prev": None}, {"prev": {**was, "names": {**was["names"], "rule": "another"}}}):
            self.assertEqual(names(first(b, **{"prev": was, "at": AT + MINUTE, **kw}))["C1"], 30800.0, kw)

    def test_the_band_width_of_the_first_calculation_stays(self):
        # the width changes from 25 to 40 points near 26,370: with price there, places would be made one way and the other
        by = book(s26400=2.0, s26430=1.5, s26300=-1.0)
        got = through([by] * 6, spot=lambda i: 26360.0 if i % 2 == 0 else 26390.0)
        self.assertEqual({len(s["extras"]["nearest"]["ranked"]["call"]) for s in got}, {2})
        self.assertEqual({s["names"]["width"] for s in got}, {25})

    def test_the_first_expirations_walls_are_held_as_the_others(self):
        a, b = book(s30800=2.0, s30900=1.0, s30600=-1.0), book(s30800=1.0, s30900=2.0, s30600=-1.0)
        got = [s["extras"]["nearest"]["call_wall"] for s in through([a] + [b] * 7)]
        self.assertEqual([x["price"] for x in got], [30800.0] * 6 + [30900.0] * 2)
        self.assertEqual(got[2]["lead"]["price"], 30900.0)

    def test_plain_gives_every_level_as_its_calculation_alone_has_it(self):
        from gexsys.session import key_levels
        a, b = book(s30700=2.0, s30800=1.0, s30600=-1.0, s30500=-0.5), book(s30700=1.0, s30800=2.0, s30600=-0.5, s30500=-1.0)
        s = {**one(strikes(s30770=1.0, s30970=1.5), prev=one(strikes(s30770=1.0, s30970=0.9)), at=AT + MINUTE), **{k: v for k, v in through([a, b])[-1].items() if k in ("extras", "names")}}
        alone = key_levels(steady.plain(s))
        self.assertEqual([key_levels(s)[k] for k in ("CW", "C1", "P1")], [30770.0, 30700.0, 30600.0])
        self.assertEqual([alone[k] for k in ("CW", "C1", "C2", "P1", "P2")], [30970.0, 30800.0, 30700.0, 30500.0, 30600.0])
        self.assertEqual(steady.plain({"call_wall": None, "extras": {"nearest": None}})["call_wall"], None)


class Definition(unittest.TestCase):
    def test_the_code_and_the_recount_use_the_written_definitions(self):
        d = json.loads((ROOT / "studies" / "wall_hold" / "v3.json").read_text(encoding="utf-8"))
        self.assertEqual(steady.VERSION, f"wall_hold v{d['version']}")
        minutes = lambda t: t.total_seconds() / 60
        self.assertEqual((steady.MARGIN, minutes(steady.CROSS), steady.FAR, minutes(steady.LEAD)), (d["margin"], d["cross_minutes"], d["far"], d["lead_minutes"]))
        self.assertEqual((L.HOLD_MARGIN, L.HOLD_STEP, L.HOLD_CROSS, L.HOLD_FAR, L.HOLD_LEAD, L.HOLD_BESIDE),
                         (steady.MARGIN, steady.STEP, minutes(steady.CROSS), steady.FAR, minutes(steady.LEAD), minutes(steady.SETTLE)))
        d = json.loads((ROOT / "studies" / "name_hold" / "v1.json").read_text(encoding="utf-8"))
        self.assertEqual(steady.NAMES, f"name_hold v{d['version']}")
        self.assertEqual((steady.TAU, steady.PASS), (d["tau_minutes"], d["pass_margin"]))
        self.assertEqual((L.NAME_TAU, L.NAME_PASS, L.NAME_LEAST, L.NAME_NEAR, L.NAME_N, L.NAME_WINDOW), (steady.TAU, steady.PASS, steady.LEAST, steady.NEAR, RANK0_N, RANK0_WINDOW))

    def test_the_plan_says_which_rule_its_walls_came_from(self):
        from trackrecord import score
        plan = score.make_plan({"market": "NQ", "ref": 30700.0, "em": 200.0, "cw": 30770.0, "wall_def": steady.VERSION}, "2026-12-24", "x")
        self.assertEqual(plan["wall_def"], "wall_hold v3")


class Recount(unittest.TestCase):
    """tools/levels_recount.py works both rules out by itself; it must agree here and catch a wrong level."""
    def check(self, app, by, before, near=None):
        part = lambda d, side: {k: v[side] for k, v in d.items()}
        sides, cw, pw = V.by_side(part(by, "call"), part(by, "put"), app["ref_price"])
        mine = {"ref": app["ref_price"], "net": 1.0, "zero_gamma": None, "call_wall": cw, "put_wall": pw, "sides": sides,
                **({"firsts": {"2026-12-23": (part(near, "call"), part(near, "put"))}, "flip": None} if near else {})}
        return {n: ok for n, ok, _ in V.compare(dict(app, net=1.0, zero_gamma=None), mine, before)}

    def session(self, seed, n, spot):
        rnd, prev = random.Random(seed), None
        for i in range(n):
            by = strikes(**{f"s{k}": rnd.uniform(.8, 1.2) for k in range(30500 + 10 * (i // 9 % 3), 31031, 50)})
            near = book(**{f"s{k}": (1 if k > 30690 else -1) * rnd.uniform(.5, 1.5) for k in range(30400 + 10 * (i // 7 % 2), 31000, 30)})
            s, at = spot(rnd, i), AT + i * MINUTE
            app = {**one(by, s, prev, at), **{k: v for k, v in first(near, s, prev, at).items() if k in ("extras", "names")}}
            yield i, app, by, near, prev
            prev = app

    def test_it_agrees_through_a_session(self):
        held = {"CW": 0, "C1": 0, "crossed": 0, "lead": 0, "beside": 0}
        for i, app, by, near, prev in self.session(7, 340, lambda rnd, i: 30690.0 + 60 * math.sin(i / 11) + rnd.uniform(-9, 9)):
            got = self.check(app, by, prev, near)
            self.assertEqual({k for k, ok in got.items() if not ok}, set(), i)
            self.assertLessEqual({"names", "names, averages", "names, plain pick", "first expiry's call wall", "first expiry's flip"}, set(got))
            held["CW"] += app["call_wall"]["price"] != app["call_wall"]["top"]
            held["C1"] += names(app)["C1"] != app["names"]["pick"]["call"][0]
            for k in ("crossed", "lead", "beside"):
                held[k] += k in app["call_wall"]
        self.assertTrue(all(n > 10 for n in held.values()), held)

    def test_it_catches_a_wrong_hold_and_a_wrong_name(self):
        *_, (i, app, by, near, prev) = self.session(3, 30, lambda rnd, i: 30690.0)
        wrong = json.loads(json.dumps(app))
        wrong["call_wall"]["price"] = next(k for k in by if k > 30690 and k not in (app["call_wall"]["price"], app["call_wall"]["top"]))
        self.assertFalse(self.check(wrong, by, prev, near)["call_wall"])
        for what, change in (("names", lambda s: s["extras"]["nearest"]["ranked"]["call"].reverse()),
                             ("names", lambda s: s["extras"]["nearest"]["ranked"]["put"].pop()),
                             ("names", lambda s: s["extras"]["nearest"]["ranked"]["put"][2].update(value=s["extras"]["nearest"]["ranked"]["put"][2]["value"] * 1.1)),
                             ("names, averages", lambda s: s["names"]["shares"][9].__setitem__(1, s["names"]["shares"][9][1] * 1.1)),
                             ("names, averages", lambda s: s["names"].update(width=25)),
                             ("names, plain pick", lambda s: s["names"]["pick"]["call"].reverse()),
                             ("first expiry's put wall", lambda s: s["extras"]["nearest"]["put_wall"].update(price=30400.0))):
            wrong = json.loads(json.dumps(app))
            change(wrong)
            self.assertFalse(self.check(wrong, by, prev, near)[what], what)
        late = json.loads(json.dumps(app))                                       # a wall that waits and does not say so
        late["call_wall"].update(price=30770.0, top=30970.0)
        late["call_wall"] = {k: v for k, v in late["call_wall"].items() if k not in ("lead", "beside", "crossed")}
        big = strikes(s30770=1.0, s30970=1.5)
        self.assertFalse(self.check(late, big, one(strikes(s30770=1.0, s30970=0.9), at=AT + 28 * MINUTE))["call_wall"])

    def test_a_strike_between_two_others_sits_where_the_plain_pick_has_it(self):
        # 5,015 belongs to the stronger of its two neighbours, 5,020; the tolerance for the named strikes alone sat it down at 5,010
        g = {5040.0: 120.0, 5020.0: 80.2, 5010.0: 80.0, 5005.0: 30.0, 5015.0: 25.0, 5080.0: 1000.0}
        self.assertTrue(L.pick_ok([5080.0, 5040.0, 5010.0, 5020.0], g, 10, 7))
        self.assertFalse(L.pick_ok([5080.0, 5010.0, 5020.0], g, 10, 7))                       # one is missing
        self.assertFalse(L.pick_ok([5040.0, 5080.0, 5010.0, 5020.0], g, 10, 7))               # wrong order

    def test_a_calculation_from_before_the_third_version_is_recounted_by_the_second(self):
        by, by2 = strikes(s30770=1.0, s30970=0.99), strikes(s30770=1.0, s30970=1.5)
        before, app = one(by), one(by2, prev=None, at=AT + MINUTE)
        app["wall_hold"] = "wall_hold v2"                                        # it moved at once, and was right to
        self.assertTrue(self.check(app, by2, before)["call_wall"])
        app["wall_hold"] = steady.VERSION
        self.assertFalse(self.check(app, by2, before)["call_wall"])


if __name__ == "__main__":
    unittest.main()
