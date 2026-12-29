"""gexsys/heavy.py: what a heavy line is made of, which lines are left after the next expiration, and which one has the name. Made-up numbers."""
import json
import tempfile
import unittest
import unittest.mock
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

from gexsys import engine, heavy as H, levels, marketcal
from gexsys.models import OptionType
from tests.test_forward_engine import ASOF, CFG, chain

UTC = timezone.utc
TODAY, LATER = datetime(2026, 12, 7, 21, 0, tzinfo=UTC), datetime(2026, 12, 18, 14, 30, tzinfo=UTC)


def row(strike, expires, kind, exposure, oi=100, root="NDXP", own=None):
    at = strike if own is None else 25.0 * round(strike / 25.0)
    return NS(contract=NS(level_strike=at, root=root, expiration=expires, option_type=OptionType(kind), open_interest=oi, own_strike=own, strike=strike), exposure=exposure)


def made(rows, spot=21000.0):
    by = defaultdict(lambda: {"net": 0.0})
    for r in rows:
        by[r.contract.level_strike]["net"] += r.exposure
    by = {k: dict(v, abs=abs(v["net"])) for k, v in by.items()}
    ranked = levels.ranked_levels(by, spot)
    return ranked, H.made_of(rows, by, spot, ranked)


class WhatALineIsMadeOf(unittest.TestCase):
    def test_a_real_chain_adds_up(self):
        snap = chain()
        res = engine.compute(snap, CFG, ASOF)
        ranked = levels.ranked_levels(res.by_strike, res.spot)
        got = H.made_of(res.rows, res.by_strike, res.spot, ranked)
        self.assertEqual(got["next"], marketcal.option_expiry_time(date(2026, 12, 7), "NDXP").astimezone(UTC).isoformat())
        for side, sign in H.SIDES:
            self.assertEqual([x["price"] for x in ranked[side]], [x["price"] for x in got[side]])
            for r, x in zip(ranked[side], got[side]):
                self.assertAlmostEqual((x["own"] - x["against"]) / abs(r["value"]), 1, places=5)            # both are whole dollars
                self.assertEqual(x["strikes"][0], x["price"])
                self.assertTrue(all(0 <= t[5] <= 1 for t in x["top"]) and 0 < x["ends"][1] <= 1)
                self.assertEqual([t[5] for t in x["top"]], sorted((t[5] for t in x["top"]), reverse=True))
        # the lines that are left once today's options are gone: the same ranking of a chain that never had them
        rest = defaultdict(float)
        for r in res.rows:
            if r.contract.expiration.astimezone(UTC).isoformat() != got["next"]:
                rest[r.contract.level_strike] += r.exposure
        want = levels.ranked_levels({k: {"net": v, "abs": abs(v)} for k, v in rest.items()}, res.spot)
        for side, _ in H.SIDES:
            self.assertEqual([(k, round(v, 4)) for k, v in got["after"][side]], [(x["price"], round(x["share"], 4)) for x in want[side]])

    def test_both_sides_of_a_line(self):
        rows = [row(21000, TODAY, "C", 60.0, 30), row(21000, TODAY, "P", -20.0, 10),      # one strike and day: calls and puts taken together, 40
                row(21000, LATER, "C", 100.0, 70, "NDX"), row(21010, LATER, "P", -30.0, 25, "NDX"),
                row(21500, TODAY, "C", 5.0)]
        _, got = made(rows)
        line = got["call"][0]
        self.assertEqual((line["price"], line["strikes"], line["own"], line["against"]), (21000, [21000], 140, 0))
        self.assertEqual(line["top"], [["NDX", LATER.isoformat(), 21000, 70, 0, 0.7143], ["NDXP", TODAY.isoformat(), 21000, 30, 10, 0.2857]])
        self.assertEqual(line["ends"], [LATER.isoformat(), 0.7143])
        self.assertEqual(got["put"][0]["top"][0][2:5], [21010, 0, 25])

    def test_what_stands_against_it_is_named(self):
        rows = [row(21000, TODAY, "C", 100.0), row(21000, LATER, "P", -40.0, 9, "NDX")]
        _, got = made(rows)
        self.assertEqual((got["call"][0]["own"], got["call"][0]["against"], got["call"][0]["top"][0][5]), (100, 40, 1.0))
        self.assertEqual(got["after"], {"call": [], "put": [[21000, 1.0]]})                          # tomorrow a put line stands there

    def test_an_etfs_open_interest_is_the_listed_one(self):
        _, got = made([row(21000.0, LATER, "C", 50.0, 10, "QQQ", own=511.0)])
        self.assertEqual(got["call"][0]["top"][0], ["QQQ", LATER.isoformat(), 511.0, round(10 * 21000 / 511), 0, 1.0])

    def test_a_line_that_does_not_add_up_is_none(self):
        rows = [row(21000, TODAY, "C", 100.0)]
        ranked = {"call": [{"price": 21000, "value": 90.0, "share": 1.0}], "put": []}
        self.assertEqual(H.made_of(rows, {21000: {"net": 100.0}}, 21000.0, ranked)["call"], [None])


def summary(at, calls=((21000, .2),), puts=((20900, .1),), move=200.0, factor=1.01, **more):
    rk = {"call": [{"price": p, "value": 1.0, "share": s} for p, s in calls], "put": [{"price": p, "value": -1.0, "share": s} for p, s in puts]}
    return dict({"asof": at.isoformat(), "status": "OK", "chain": "tradier", "ref_price": 27000.0, "ranked": rk, "regime": "POSITIVE",
                 "zero_gamma": {"price": 20950.0}, "call_wall": {"price": 21000}, "put_wall": {"price": 20900},
                 "extras": {"expected_move": {"daily_points": move}, "nearest": {"ranked": {"call": [{"price": 21000}], "put": [], "abs": []}}},
                 "futures_map": {"factor": factor, "offset": 2.0, "futures_ref_mode": "measured NQH27.CME / ^NDX basis"}}, **more)


class OneSavedCalculation(unittest.TestCase):
    T = datetime(2026, 12, 29, 15, 0, tzinfo=UTC)

    def test_its_lines_in_the_futures_points(self):
        t, em, ten, known, more = H.lines(summary(self.T, calls=((21000, .2), (21100, .05)), saved=(self.T + timedelta(seconds=20)).isoformat()))
        self.assertEqual((t, em, known), (self.T.timestamp(), 202.0, self.T.timestamp() + 20))
        self.assertEqual(ten, [[21000, 21212.0, .2, "call", 1, None, None], [20900, 21111.0, .1, "put", 1, None, None], [21100, 21313.0, .05, "call", 2, None, None]])
        self.assertEqual((more["contract"], more["band"], more["held"], more["after"]), ("NQH7", 40, None, None))
        self.assertEqual(more["named"], [[21000, 21212.0, ["C1", "CW"]], [20950.0, 21161.5, ["ZG"]], [20900, 21111.0, ["PW"]]])

    def test_with_its_parts(self):
        top = lambda k: {"top": [["NDX", LATER.isoformat(), k, 5, 0, .9]]}
        s = summary(self.T, calls=((21000, .2), (21100, .05)), heavy={"next": TODAY.isoformat(), "after": {"call": [[21010, .3]], "put": [[20500, .1]]},
                                                                       "call": [top(21000), None], "put": [top(20900)]})
        _, _, ten, _, more = H.lines(s)
        self.assertEqual([(x[0], x[5], x[6]) for x in ten], [(21000, [.9, LATER.isoformat()], .3), (20900, [.9, LATER.isoformat()], 0), (21100, None, 0)])
        self.assertEqual((more["next"], more["after"]), (TODAY.isoformat(), [[21010, .3, "call"], [20500, .1, "put"]]))

    def test_an_estimated_futures_price_is_none(self):
        s = summary(self.T)
        for words, usable in (("measured NQH27.CME / ^NDX basis", True), ("kept from an earlier calculation, no usable minute bars now: measured NQH27.CME / ^NDX basis", True),
                              ("carry-model fair value for NQH7 (r 3.60%, dividend 0.60%); market price differs by a few points", False)):
            self.assertEqual(H.lines(dict(s, futures_map=dict(s["futures_map"], futures_ref_mode=words))) is not None, usable, words)

    def test_one_that_cannot_say(self):
        for bad in ({"status": "UNAVAILABLE"}, {"chain": "occ+vix"}, {"futures_map": None}, {"ref_price": None}, {"extras": {}}):
            self.assertIsNone(H.lines(dict(summary(self.T), **bad)), bad)


class ADay(unittest.TestCase):
    """day(): one move for the whole futures day, its own contract, from 40 minutes before it on."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.folder = Path(d.name) / "NQ-TRADIER"

    def save(self, et, move, **more):
        t = datetime.fromisoformat(f"2026-12-{et}").replace(tzinfo=marketcal.NY).astimezone(UTC)
        f = self.folder / f"{t:%Y%m%d}" / f"{t:%H%M%S}_000000.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        s = summary(t, move=move, **more)
        s["extras"]["expected_move"].update(daily_def=more.get("rule"), daily_iv_expiry=more.get("of"), daily_iv=.2)
        f.write_text(json.dumps(s), encoding="utf-8")

    def test_the_first_calculations_move_without_a_held_one(self):
        self.save("29T17:10", 150.0)                                                  # too early
        self.save("29T17:30", 160.0)
        self.save("29T17:31", 170.0, futures_map={"factor": 1.0, "offset": 0, "futures_ref_mode": "NQZ26.CME"})      # another contract
        self.save("30T10:00", 200.0, factor=1.02)
        self.save("30T17:20", 210.0)                                                  # the next day's
        got, of = H.day(self.folder, date(2026, 12, 30))
        self.assertEqual((of, [round(c[1], 6) for c in got]), ("first", [161.6, 163.2]))
        self.assertEqual(len(H.day(self.folder, date(2026, 12, 30), until=datetime(2026, 12, 29, 23, 0, tzinfo=UTC))[0]), 1)

    def test_the_move_held_for_that_session(self):
        self.save("29T17:30", 160.0)
        self.save("29T18:30", 180.0, rule="close_v1", of="2026-12-30")
        self.save("30T16:30", 210.0, rule="close_v1", of="2026-12-31")
        got, of = H.day(self.folder, date(2026, 12, 30))
        self.assertEqual((of, {round(c[1], 6) for c in got}), ("held", {181.8}))

    def test_one_width_of_a_band_for_the_day(self):
        left = {"next": TODAY.isoformat(), "after": {"call": [[21030, .3]], "put": []}, "call": [None], "put": [None]}
        self.save("30T10:00", 200.0, ref_price=26300.0, heavy=left)                                    # 25 points wide, as the day's first
        self.save("30T11:00", 200.0, ref_price=26500.0, heavy=left)                                    # 40, had it been the first
        got, _ = H.day(self.folder, date(2026, 12, 30))
        self.assertEqual([(c[4]["band"], c[2][0][0], c[2][0][6]) for c in got], [(25, 21000, 0), (25, 21000, 0)])      # 21,030 is another place then
        self.assertEqual([c[2][0][6] for c in H.day(self.folder, date(2026, 12, 30), until=datetime(2026, 12, 30, 15, 30, tzinfo=UTC))[0]], [0])

    def test_who_asks_every_minute_reads_the_move_once(self):
        self.save("30T10:00", 200.0)
        asked = []
        source = lambda folder, close, chain: asked.append((folder.name, close.isoformat(), chain)) or {"points": 190.0}
        self.assertEqual(H.day(self.folder, date(2026, 12, 30), source=source)[0][0][1], 190.0 * 1.01)
        self.assertEqual(asked, [("NQ-TRADIER", "2026-12-29T16:00:00-05:00", "tradier")])
        with unittest.mock.patch.object(H.session_move, "source", side_effect=[None, {"points": 7}]) as once:
            close = marketcal.rth_close_dt(date(2026, 12, 29))
            self.assertEqual([H.session_move.held(self.folder, close, "tradier") for _ in range(4)], [None, {"points": 7}, {"points": 7}, {"points": 7}])
            self.assertEqual(once.call_count, 2)
        H.session_move._found.clear()

    def test_none(self):
        self.assertEqual(H.day(self.folder, date(2026, 12, 30)), ([], None))


def calc(m, *ten, nxt=None, band=40):
    """At minute m: lines (strike, share[, side]), the heaviest first."""
    t = 60.0 * m
    return t, [t, 100.0, [[x[0], x[0] + .5, x[1], x[2] if len(x) > 2 else "call", 1, None, None] for x in sorted(ten, key=lambda x: -x[1])], None,
               {"band": band, "next": nxt, "f": 1.0, "o": 0.5}]


class TheName(unittest.TestCase):
    def names(self, *calcs, now=float("inf")):
        return [(t / 60, k) for t, k, _ in H.heaviest(list(calcs), now)]

    def why(self, *calcs):
        return [w for *_, w in H.heaviest(list(calcs))]

    def test_it_is_kept_until_another_is_a_tenth_heavier_for_ten_minutes(self):
        a, b = 20900, 20600
        self.assertEqual(self.names(calc(0, (a, .10), (b, .09)), calc(1, (a, .10), (b, .109)), calc(30, (a, .10), (b, .109))), [(0, a)])
        self.assertEqual(self.names(calc(0, (a, .10), (b, .09)), calc(5, (a, .10), (b, .12)), calc(9, (a, .10), (b, .12))), [(0, a), (15, b)])
        self.assertEqual(self.names(calc(0, (a, .10), (b, .09)), calc(5, (a, .10), (b, .12)), calc(9, (a, .10), (b, .12)), now=60 * 14.9), [(0, a)])
        self.assertEqual(self.names(calc(0, (a, .10), (b, .09)), calc(5, (a, .10), (b, .12)), calc(14, (a, .11), (b, .12)), calc(20, (a, .10), (b, .12)), calc(26, (a, .10), (b, .12))), [(0, a), (30, b)])

    def test_the_paste_carries_the_name_the_pages_show(self):
        """The largest share alone would name another one 30 times a day: the paste for TradingView has the line that has the name, since when, and its own share."""
        a, b, told = 20900, 20600, lambda *calcs: H.paste_token(Path("NQ-TRADIER"), datetime.fromtimestamp(calcs[-1][0], UTC))
        def day(*calcs):
            with unittest.mock.patch.object(H, "day", return_value=([c for _, c in calcs], "held")):
                return told(*calcs)
        self.assertEqual(day(calc(0, (a, .10), (b, .09)), calc(5, (a, .10), (b, .105, "put"))), "20900:C:10.0:100.00:60")
        self.assertEqual(day(calc(0, (a, .10), (b, .09)), calc(5, (a, .10), (b, .12, "put")), calc(20, (a, .10), (b, .12, "put"))), "20600:P:12.0:100.00:1260")
        self.assertEqual(day(calc(0, (a, .10), (b, .09)), calc(5, (a, .10), (a + 10, .08, "put"))), "")          # taken away by puts at its place
        with unittest.mock.patch.object(H, "day", return_value=([], None)):
            self.assertEqual(H.paste_token(Path("NQ-TRADIER"), datetime(2026, 12, 29, 15, tzinfo=UTC)), "")

    def test_one_calculation_alone_never_passes_it_on(self):
        a, b = 20900, 20600                                                        # the cloud's come 15 minutes apart
        self.assertEqual(self.names(calc(0, (a, .10), (b, .09)), calc(15, (a, .10), (b, .12)), calc(30, (a, .10), (b, .09))), [(0, a)])
        self.assertEqual(self.names(calc(0, (a, .10), (b, .09)), calc(15, (a, .10), (b, .12)), calc(30, (a, .10), (b, .12))), [(0, a), (30, b)])

    def test_between_two_strikes_of_one_place_too(self):
        a, near = 20900, 20875
        self.assertEqual(self.names(calc(0, (a, .10)), calc(3, (near, .2)), calc(12, (a, .1)), calc(20, (near, .2)), calc(28, (near, .2))), [(0, a), (30, near)])

    def test_no_line_any_more_waits_too_but_not_when_it_expired(self):
        a, b = 20900, 20600
        self.assertEqual(self.names(calc(0, (a, .10), (b, .09)), calc(5, (b, .09)), calc(8, (a, .10), (b, .09)), calc(20, (b, .09)), calc(21, (b, .09))), [(0, a), (30, b)])
        over = datetime.fromtimestamp(60 * 5, UTC).isoformat()
        self.assertEqual(self.names(calc(0, (a, .10), (b, .09), nxt=over), calc(6, (b, .09))), [(0, a), (6, b)])

    def test_why_it_passed_on(self):
        a, near, b, over = 20900, 20875, 20600, datetime.fromtimestamp(60 * 5, UTC).isoformat()
        self.assertEqual(self.why(calc(0, (a, .10), (b, .09)), calc(5, (a, .10), (b, .12)), calc(16, (a, .10), (b, .12))), ["first", "heavier"])
        self.assertEqual(self.why(calc(0, (a, .10)), calc(5, (near, .2)), calc(16, (near, .2))), ["first", "beside"])
        self.assertEqual(self.why(calc(0, (a, .10), (b, .09)), calc(5, (b, .09)), calc(16, (b, .09))), ["first", "gone"])
        self.assertEqual(self.why(calc(0, (a, .10), (b, .09), nxt=over), calc(6, (b, .09))), ["first", "expired"])

    def test_a_call_line_and_a_put_line_at_one_place_have_no_name(self):
        self.assertEqual(self.names(calc(0, (20900, .10), (20880, .06, "put"), (20600, .05))), [(0, 20600)])
        self.assertEqual(self.names(calc(0, (20900, .10), (20880, .04, "put"), (20600, .05))), [(0, 20900)])
        self.assertEqual(H.opposite(calc(0, (20900, .10), (20880, .04, "put"))[1][2][0], calc(0, (20900, .10), (20880, .04, "put"))[1][2], 40)[0], 20880)

    def test_two_that_take_each_other_away_are_no_lines_for_a_visit(self):
        (_, c), = H.named([calc(0, (20900, .10), (20880, .06, "put"), (20600, .05), (20610, .01, "put"))])
        self.assertEqual([x[0] for x in c[2]], [20600])                               # 20,610 has a line five times as heavy beside it: none either
        self.assertEqual([x[0] for x in c[4]["ten"]], [20900, 20880, 20600, 20610])

    def test_too_light_for_a_name(self):
        self.assertEqual(self.names(calc(0, (20900, .019))), [])

    def test_the_line_stands_where_its_name_does(self):
        force = [calc(0, (20900, .10)), calc(3, (20875, .2), (20600, .1)), calc(4, (20875, .2), (20600, .1))]
        got = H.named(force)
        self.assertEqual([(t / 60, [x[:2] for x in c[2]], c[4]["title"], c[4]["since"] / 60) for t, c in got],
                         [(0, [[20900, 20900.5]], 20900, 0), (3, [[20900, 20900.5], [20600, 20600.5]], 20900, 0),
                          (4, [[20900, 20900.5], [20600, 20600.5]], 20900, 0), (13, [[20875, 20875.5], [20600, 20600.5]], 20875, 13)])
        self.assertEqual(force[1][1][2][0][0], 20875)                                 # what came in is as it was
        self.assertEqual((got[1][1][4]["at"], [x[0] for x in got[1][1][4]["own"]]), ([20600.5, 20875.5, 20900.5], [20875, 20600]))      # both its strikes

    def test_what_takes_a_line_away_goes_by_its_own_strike(self):
        force = [calc(0, (20900, .10)), calc(3, (20930, .1), (20870, .06, "put"))]       # 60 points from the put line, though its name stands 30 from it
        self.assertEqual([x[0] for x in H.named(force)[1][1][2]], [20900, 20870])


if __name__ == "__main__":
    unittest.main()
