"""gexpro/heavy_trial.py: the trial of the heavy lines by its definition (studies/heavy_lines/v1.json). Made-up numbers: em is 100 points and a
line stands at 1,000, so far is 10 points, at 1, back 25 and past 5."""
import hashlib
import json
import random
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "stress"))
import lookahead_audit as audit  # noqa: E402
from gexpro import heavy_trial as T, visits as V
from gexsys import heavy, marketcal
from tests.test_level_watch import path, save

UTC, NY, T0 = timezone.utc, marketcal.NY, 1_800_000_000 - 1_800_000_000 % 60


def bars(*ranges):
    return [[T0 + 60 * i, (lo + hi) / 2, hi, lo, (lo + hi) / 2, 1] for i, (lo, hi) in enumerate(ranges)]


def calc(m, *ten, band=10, em=100.0, nxt=None):
    t = T0 + 60.0 * m
    return [t, em, [[k, float(k), s, side, 1, part, after] for k, s, side, part, after in ten], None, {"band": band, "f": 1.0, "o": 0.0, "next": nxt}]


LINE = (1000, .2, "call", [.7, "x"], 0)


class ATrade(unittest.TestCase):
    """In at the line only when a trade went a tick past it. Cost 2 points: a loss is 7 points of risk, a win 23."""

    def of(self, *ranges):
        b = bars((1012, 1015), *ranges)
        w = V.through_day(b, V.in_force([calc(-2, LINE)]))
        return w.visits[0]["ended"], T.trade(b, w.visits[0], 2.0)

    def test_filled_and_turned(self):
        ended, t = self.of((1000, 1008), (999.75, 1004), (1003, 1026))
        self.assertEqual((ended, t["in"], t["out"], t["r"], t["worst"]), ("turned", T0 + 120, T0 + 180, 23 / 7, 23 / 7))

    def test_turned_without_a_fill_is_no_trade(self):
        ended, t = self.of((1000, 1008), (999.8, 1004), (1003, 1026), (990, 1001))
        self.assertEqual((ended, t["in"], t["r"]), ("turned", None, None))

    def test_a_fill_in_the_minute_it_turned_goes_on(self):
        ended, t = self.of((1000, 1008), (999, 1026), (1001, 1005), (994, 1002))
        self.assertEqual((ended, t["in"], t["out"], t["r"]), ("turned", T0 + 120, T0 + 240, -1.0))
        self.assertEqual(t["worst"], -8 / 7)                                          # 6 points past and 2 of cost

    def test_filled_and_stopped_in_one_minute(self):
        ended, t = self.of((994, 1008),)
        self.assertEqual((ended, t["in"], t["out"], t["r"], t["worst"]), ("through", T0 + 60, T0 + 60, -1.0, -8 / 7))

    def test_neither_end_by_the_days_last_minute(self):
        ended, t = self.of((999, 1008), (1001, 1009))
        self.assertEqual((ended, t["in"], t["r"]), (None, T0 + 60, None))

    def test_from_below_it_is_the_mirror(self):
        b = bars((985, 988), (992, 1000), (996, 1000.25), (974, 997))
        w = V.through_day(b, V.in_force([calc(-2, LINE)]))
        t = T.trade(b, w.visits[0], 2.0)
        self.assertEqual((w.visits[0]["ended"], t["in"], t["r"]), ("turned", T0 + 120, 23 / 7))


class ADaysCount(unittest.TestCase):
    def test_only_first_visits_with_all_the_test_needs(self):
        b = bars((1012, 1015), (999, 1008), (1003, 1026), (1012, 1015), (994, 1008))
        got = T.count(b, [calc(-2, LINE, (900, .05, "put", None, None))], "NQ")
        self.assertEqual([{k: v[k] for k in ("strike", "ended", "share", "kind", "heaviest", "part", "after", "far")} for v in got["heavy"]],
                         [{"strike": 1000, "ended": "turned", "share": .2, "kind": "call", "heaviest": True, "part": .7, "after": 0, "far": 999}])
        self.assertEqual((got["minutes"], got["covered"], got["heavy"][0]["trade"]["r"]), (5, 5, 23 / 7))
        self.assertEqual(T.count(b, [], "NQ"), {"heavy": [], "ordinary": [], "minutes": 5, "covered": 0})

    def test_the_ordinary_prices_are_clear_of_every_line(self):
        b = bars((1012, 1015))                                                       # the first price is 1013.5: a grid of 5 points around it
        force = heavy.named(V.in_force([calc(-2, LINE, (1006, .15, "put", None, None), band=30)]))
        prices = [x[1] for x in T.others(b, force, 30)[0][1][2]]
        self.assertEqual(force[0][1][2], [])                                         # the two take each other away: no line for a visit, and yet no ordinary place
        self.assertEqual((len(prices), min(prices), max(prices)), (161 - 13, 613.5, 1413.5))
        self.assertEqual([p for p in prices if 960 < p < 1045], [963.5, 968.5, 1038.5, 1043.5])
        near = [x[1] for x in T.others(b, heavy.named(V.in_force([calc(-2, LINE, band=1)])), 1)[0][1][2]]
        self.assertEqual([p for p in near if 990 < p < 1010], [993.5, 1008.5])       # at least 0.05 of the move away, whatever the band
        self.assertEqual(T.others(b, [], 30), [])

    def test_they_keep_away_from_the_named_lines_own_strike_too(self):
        force = heavy.named(V.in_force([calc(-9, LINE, band=40), calc(-2, (1030, *LINE[1:]), band=40)]))
        self.assertEqual((force[-1][1][2][0][0], force[-1][1][4]["at"]), (1000, [1000.0, 1030.0]))    # the name stays at the first strike, its line is 30 beside it now
        self.assertEqual([x[1] for x in T.others(bars((999, 1001)), force[-1:], 40)[0][1][2] if 940 < x[1] < 1090], [945, 950, 955, 960, 1070, 1075, 1080, 1085])

    def test_an_ordinary_price_has_its_own_first_visit(self):
        b = bars((1013, 1014), (1030, 1034), (1013.4, 1029), (1012, 1040))
        got = T.count(b, [calc(-2, LINE)], "NQ")["ordinary"]
        self.assertEqual([(v["price"], v["side"], v["ended"]) for v in got if v["price"] < 1025], [(1013.5, 1, "turned"), (1018.5, 1, "through")])
        self.assertEqual([(v["price"], v["side"], v["ended"]) for v in got if v["price"] > 1025], [(1028.5, -1, "through"), (1033.5, -1, "through"), (1038.5, -1, None)])

    def test_two_days_that_were_random_agree_with_a_second_count(self):
        """The heavy visits of made-up days against the rule applied to each line on its own: with one line there is nothing to block."""
        rnd = random.Random(3)
        for _ in range(20):
            p, out = 1000 + rnd.uniform(-30, 30), []
            for _ in range(400):
                q = p + rnd.gauss(0, 4)
                out.append((min(p, q) - rnd.random(), max(p, q) + rnd.random()))
                p = q
            b = bars(*out)
            got = T.count(b, [calc(i, LINE) for i in range(-2, 400, 20)], "ES")["heavy"]
            w = V.through_day(b, V.in_force([calc(i, LINE) for i in range(-2, 400, 20)]))
            self.assertEqual([(v["at"], v["ended"]) for v in got], [(v["at"], v["ended"]) for v in w.visits[:1]])


class ClosingADay(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root, self.first = Path(d.name), T.START
        self.assertEqual((self.first, marketcal.globex_day(self.first)[0]), (date(2027, 1, 4), datetime(2026, 12, 31, 18, tzinfo=NY)))
        self.bars = path(datetime(2027, 1, 4, 10, 5, tzinfo=NY), (27025, 27040), (26999, 27026), (27005, 27050))
        for m in T.MARKETS:
            save(self.root / "snapshots", datetime(2027, 1, 4, 9, 45, tzinfo=NY), market=m, of="2027-01-04")

    def close(self, now, minutes, pulled="now"):
        return T.close(self.root, self.root / "snapshots", lambda d: minutes, now if pulled == "now" else pulled, now)

    def test_it_waits_for_both_markets_and_the_clouds_captures(self):
        at = lambda *a: datetime(2027, 1, 4, *a, tzinfo=NY)
        both = {"NQ": self.bars, "ES": self.bars}
        self.assertIsNone(T.due(self.root, at(16, 59)))
        self.assertEqual(T.due(self.root, at(17, 0)), self.first)
        self.assertEqual(self.close(at(16, 59), both), [])
        self.assertEqual(self.close(at(17, 30), {"NQ": self.bars}), [])
        self.assertEqual(self.close(at(17, 30), both, pulled=at(16, 55)), [])
        self.assertEqual(self.close(at(17, 30), both, pulled=None), [])
        self.assertEqual(self.close(at(17, 30), both), [self.first])
        self.assertEqual(self.close(at(18, 30), both), [])                            # once
        day, = T.closed(self.root)
        self.assertEqual((day["day"], day["roll_week"], day["version"], len(day["definition_sha256"]), len(day["rules"])), ("2027-01-04", False, 2, 64, 16))
        x = day["markets"]["NQ"]
        self.assertEqual((x["why"], x["move"], len(x["calculations"]), x["minutes"], x["covered"], [v["ended"] for v in x["heavy"]]), (None, "held", 1, 3, 3, ["turned"]))
        self.assertEqual(x["minutes_sha256"], T.digest(self.bars))

    def test_after_a_week_it_closes_with_what_there_is(self):
        late = datetime(2027, 1, 11, 17, 0, tzinfo=NY)
        self.assertEqual(self.close(late - timedelta(minutes=1), {"ES": self.bars}), [])
        self.assertEqual(self.close(late, {"ES": self.bars}, pulled=None), [])                    # back after a week off: first the cloud's captures
        self.assertEqual(self.close(late, {"ES": self.bars}, pulled=late - timedelta(days=7, minutes=5)), [])
        self.assertEqual(self.close(late, {"ES": self.bars}), [self.first])                       # the next day has its own week
        x = T.closed(self.root)[0]["markets"]
        self.assertEqual((x["NQ"]["why"], x["NQ"]["heavy"], x["ES"]["why"], len(x["ES"]["heavy"])), ("no minutes", [], None, 1))

    def test_a_calculation_that_does_not_say_when_it_was_saved_is_not_used(self):
        """28 Dec 2026: one asked for at 1:30 AM and worked out at 5:17 AM, the PC had slept, counted from 1:31 AM on."""
        for f in (self.root / "snapshots" / "NQ-TRADIER").rglob("*.json"):
            s = json.loads(f.read_text(encoding="utf-8"))
            del s["saved"]
            f.write_text(json.dumps(s), encoding="utf-8")
        self.close(datetime(2027, 1, 4, 18, tzinfo=NY), {"NQ": self.bars, "ES": self.bars})
        x = T.closed(self.root)[0]["markets"]
        self.assertEqual((x["NQ"]["why"], x["NQ"]["heavy"], x["ES"]["why"], len(x["ES"]["heavy"])), ("no calculation", [], None, 1))
        self.assertEqual(len(heavy.day(self.root / "snapshots" / "NQ-TRADIER", self.first)[0]), 1)              # the pages still show it

    def test_files_that_are_none_of_ours_do_not_stop_it(self):
        folder = next((self.root / "snapshots" / "NQ-TRADIER").iterdir())
        for i, text in enumerate(("null", "[]", '{"asof": "2027-01-04T14:46:00+00:00", "chain": "tradier", "ref_price": 1, "futures_map": {"factor": 1}, "extras": {"expected_move": {"daily_points": 1}}, "ranked": {"call": [null]}}')):
            (folder / f"14460{i}_000000.json").write_text(text, encoding="utf-8")
        s = json.loads((f := next(folder.glob("1445*.json"))).read_text(encoding="utf-8"))
        f.write_text(json.dumps(dict(s, heavy={"call": [{"top": []}]})), encoding="utf-8")                      # a line with an empty list of contracts
        self.assertEqual(self.close(datetime(2027, 1, 4, 18, tzinfo=NY), {"NQ": self.bars, "ES": self.bars}), [self.first])
        x = T.closed(self.root)[0]["markets"]["NQ"]
        self.assertEqual((x["why"], len(x["calculations"]), [v["part"] for v in x["heavy"]]), (None, 1, [None]))

    def test_a_damaged_day_is_counted_again_and_a_closed_one_never(self):
        now, both, f = datetime(2027, 1, 4, 18, tzinfo=NY), {"NQ": self.bars, "ES": self.bars}, T.folder(self.root) / "2027-01-04.json"
        self.close(now, both)
        first = json.loads(f.read_text(encoding="utf-8"))
        f.write_bytes(bytes(40))                                                       # a power loss leaves a file of zero bytes
        self.assertEqual(self.close(now, both), [self.first])
        self.assertEqual(json.loads(f.read_text(encoding="utf-8")), first)
        self.assertTrue(f.with_name("2027-01-04.json.broken").exists())
        with mock.patch.object(T, "due", side_effect=[self.first, None]):              # a second copy of the app, a moment later and with less
            self.assertEqual(self.close(now, {"NQ": [], "ES": []}), [])
        self.assertEqual(json.loads(f.read_text(encoding="utf-8")), first)

    def test_days_of_another_definition_are_not_added_up(self):
        self.close(datetime(2027, 1, 4, 18, tzinfo=NY), {"NQ": self.bars, "ES": self.bars})
        with mock.patch.object(T, "DEFINED", "another"), self.assertRaisesRegex(ValueError, "2027-01-04 was closed under another definition"):
            T.closed(self.root)

    def test_minutes_outside_the_day_are_not_counted(self):
        before = path(datetime(2026, 12, 31, 17, 50, tzinfo=NY), (27025, 27040), (26999, 27026))
        self.close(datetime(2027, 1, 4, 18, tzinfo=NY), {"NQ": before + self.bars, "ES": self.bars})
        x = T.closed(self.root)[0]["markets"]["NQ"]
        self.assertEqual((x["minutes"], x["minutes_sha256"]), (3, T.digest(before + self.bars)))

    def test_in_order_and_with_a_reason_for_a_day_without(self):
        now = datetime(2027, 1, 5, 18, tzinfo=NY)
        self.assertEqual(self.close(now, {"NQ": self.bars, "ES": self.bars}), [date(2027, 1, 4), date(2027, 1, 5)])
        self.assertEqual([d["markets"]["NQ"]["why"] for d in T.closed(self.root)], [None, "no calculation"])

    def test_a_day_without_a_held_move_is_left_out(self):
        for f in (self.root / "snapshots").rglob("*.json"):
            s = json.loads(f.read_text(encoding="utf-8"))
            s["extras"]["expected_move"]["daily_def"] = "now"
            f.write_text(json.dumps(s), encoding="utf-8")
        self.close(datetime(2027, 1, 4, 18, tzinfo=NY), {"NQ": self.bars, "ES": self.bars})
        x = T.closed(self.root)[0]["markets"]["NQ"]
        self.assertEqual((x["why"], x["heavy"], x["ordinary"]), ("no expected move held since the close before", [], []))

    def test_the_look_ahead_audit_reads_a_closed_day(self):
        both = {"NQ": self.bars, "ES": self.bars}
        self.close(datetime(2027, 1, 4, 18, tzinfo=NY), both)
        go = lambda: audit.audit_heavy(self.root, lambda d: both, cuts=3)
        with mock.patch("builtins.print") as said:
            self.assertEqual(go(), [])
            self.assertEqual(said.call_args[0][0], "heavy lines: 1 day(s), 6 random minutes, 0 with a violation")
            real = T.count                                                            # a count that knows how the day went on
            with mock.patch.object(T, "count", lambda bars, calcs, m: dict(real(bars, calcs, m), ordinary=[], heavy=[dict(v, price=v["price"] + len(bars)) for v in real(bars, calcs, m)["heavy"]])):
                self.assertTrue(all(x.startswith("L20 2027-01-04") for x in go()) and go())
            self.assertEqual(audit.audit_heavy(self.root / "nowhere"), [])

    def test_minutes_of_another_contract_are_none(self):
        f = lambda c: json.dumps({"bars": [[1, 2, 3, 4, 5, 6]], "contracts": [{"contract": c}]}).encode()
        got = T.archived(date(2026, 12, 30), read=lambda branch, want: {n: f(c) for n, c in (("days/2026-12-30/NQF-1m.json", "NQH7"), ("days/2026-12-30/ESF-1m.json", "ESZ6"),
                                                                                                ("days/2026-12-30/NDX-1m.json", "x"), ("days/2026-12-29/NQF-1m.json", "NQH7")) if want(n)})
        self.assertEqual(got, {"NQ": [[1, 2, 3, 4, 5, 6]], "ES": []})


def made_day(i, heavy_, ordinary, roll=False):
    """heavy_: (ended, result or None) each; ordinary: how each ended."""
    v = lambda e, r=None: {"at": T0 + 86400 * i, "ended": e, "heaviest": False, "part": None, "after": None, "trade": {"in": None if r is None else T0, "out": None, "r": r, "worst": r}}
    return {"day": f"d{i:03d}", "roll_week": roll, "markets": {"NQ": {"heavy": [v(*x) for x in heavy_], "ordinary": [v(e) for e in ordinary]}, "ES": {"heavy": [], "ordinary": []}}}


class TheSample(unittest.TestCase):
    def test_it_ends_with_the_day_that_brings_the_300th(self):
        day = lambda i, **k: made_day(i, [("turned", 3.0)] * 60 + [(None, None), ("cut", None)], ["through"], **k)
        days = [day(0), day(1), made_day(2, [], []), day(3, roll=True), day(4), day(5), day(6), day(7)]
        take, n, full = T.sample(days)
        self.assertEqual(([d["day"] for d in take], n, full), (["d000", "d001", "d004", "d005", "d006"], 300, True))
        self.assertEqual(T.sample(days[:5])[1:], (180, False))

    def test_the_two_answers(self):
        days = [made_day(i, [("turned", 3.0)] * 4 + [("turned", None)] + [("through", -1.0)] * 5, ["turned"] + ["through"] * 9) for i in range(30)]
        r = T.test(days, reps=200)
        self.assertEqual((r["pass"], r["turns"]["heavy"], r["turns"]["ordinary"], r["turns"]["statistic"], r["turns"]["interval"]), (True, [150, 300], [30, 300], .4, [.4, .4]))
        self.assertEqual((r["pays"]["trades"], r["pays"]["won"], r["pays"]["not_filled"], r["pays"]["statistic"]), (270, 120, 30, (12 - 5) / 9))
        self.assertEqual((r["turns"]["p"], r["days"], r["first_day"], r["last_day"]), (1 / 201, 30, "d000", "d029"))
        self.assertEqual(T.says(r), "Price turned at heavy lines more often than at other prices, and a trade there paid after costs in this sample. "
                                    "Price turned at 150 of 300 heavy lines, at 30 of 300 other prices; the mean trade: +0.78 of the risk.")
        but = lambda turns, pays, top=.1: T.says(dict(r, turns=dict(r["turns"], **{"pass": turns}, interval=[-.2, top]), pays=dict(r["pays"], **{"pass": pays}))).split(" Price turned at")[0]
        read = json.loads(T.DEFINITION.read_text(encoding="utf-8"))["reading"]
        for said in (but(True, False), but(False, True), but(False, False), but(False, False, -.05)):
            self.assertIn(said, read)                                                  # word for word what was registered

    def test_no_difference_is_an_answer(self):
        rnd = random.Random(5)
        draw = lambda n, p: ["turned" if rnd.random() < p else "through" for _ in range(n)]
        days = [made_day(i, [(e, 4.0 if e == "turned" else -1.0) for e in draw(9, .15)], draw(30, .15)) for i in range(34)]
        r = T.test(days, reps=1000)
        self.assertFalse(r["pass"])
        self.assertGreater(r["turns"]["p"], .05)
        self.assertTrue(T.says(r).startswith("No difference found. A difference of 8 in 100"))

    def test_the_draws_are_whole_days_by_the_seed_it_names(self):
        days = [made_day(0, [("turned", 3.0)], ["through"]), made_day(1, [("through", -1.0)], ["turned"]), made_day(2, [("through", -1.0)], ["through"])]
        rng, got = random.Random(20261229), []
        for _ in range(50):
            pick = [rng.randrange(3) for _ in days]
            got.append((pick.count(0) - pick.count(1)) / 3)
        r = T.test(days, reps=50)
        self.assertAlmostEqual(r["turns"]["p"], (1 + sum(x <= 0 for x in got)) / 51)
        self.assertEqual([round(x, 12) for x in r["turns"]["interval"]], [round(sorted(got)[int(.025 * 50)], 12), round(sorted(got)[int(.975 * 50)], 12)])

    def test_until_it_is_full_only_the_count_is_told(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(T, "closed", lambda s: [made_day(i, [("turned", 3.0)] * 8, []) for i in range(6)] + [made_day(6, [("turned", 3.0)], [], roll=True)]):
            x = T.state_of(Path(tmp))
        self.assertEqual(x, {"have": 48, "need": 300, "days": 6, "from": "2027-01-04", "last": "d006", "left_out": {"roll week": 1}, "more": 32})
        self.assertEqual(T.state_of(Path("nowhere"))["more"], 38)


class TheDefinition(unittest.TestCase):
    def test_version_2_is_version_1_with_another_first_day(self):
        one, two = (json.loads((T.DEFINITION.parent / f"v{n}.json").read_text(encoding="utf-8")) for n in (1, 2))
        self.assertEqual([k for k in one if one[k] != two[k]], ["version", "written", "day"])
        self.assertEqual(one.keys(), two.keys())
        self.assertEqual(hashlib.sha256((T.DEFINITION.parent / "v1.json").read_bytes()).hexdigest(), "bf4ff6ada3ea8dacd978c3bea361aecf7ece6e4d107a5545578ae6e07f3ba15a")      # it stays as it was
        self.assertEqual(T.folder(Path("x")).name, "heavy_lines_v2")                       # its one closed day is not counted here

    def test_the_code_has_its_numbers(self):
        d = json.loads(T.DEFINITION.read_text(encoding="utf-8"))
        self.assertEqual((d["study"], d["version"]), ("heavy_lines", 2))
        self.assertEqual(T.DEFINED, "75668cd695afb194da22adfbd017c026679d4f66df458b8240924753e8ebc384")      # its first day begins on 31 Dec 2026, 6 PM ET: never changed from then on
        self.assertGreater(marketcal.globex_day(T.START)[0].date(), date.fromisoformat(d["written"][:10]))      # written before the first day it counts
        self.assertIn(f"The first day is {T.START:%A}, {T.START.day} {T.START:%b %Y}", d["day"])
        for seed in T.SEEDS:
            self.assertIn(f"random.Random({seed})", d["test"])
        self.assertIn(f"{T.REPS:,} times", d["test"])
        self.assertIn(f"are {T.NEED} or more", d["sample"])
        self.assertIn(f"c + k x {T.STEP} em, k from -{T.GRID} to {T.GRID}", d["ordinary"])
        self.assertIn(f"at least one tick ({T.TICK} points)", d["trade"])
        self.assertIn(f"{T.COST['NQ']:g} points on NQ, {T.COST['ES']} on ES", d["trade"])
        for x, where in ((V.FAR, "visit"), (V.AT, "visit"), (V.PAST, "decided"), (V.BACK, "decided"), (heavy.LEAD, "name")):
            self.assertIn(f"{x:.2f}", d[where])
        self.assertIn(f"more than {V.HOLE} minutes", d["decided"])
        self.assertIn(f"counts from {V.KNOWN_S} seconds", d["calculations"])
        self.assertIn(f"at most until {V.OLD_S // 60} minutes", d["calculations"])
        self.assertIn(f"within {100 * V.SAME:.3f}%", d["first"])


if __name__ == "__main__":
    unittest.main()
