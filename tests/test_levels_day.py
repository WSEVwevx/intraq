"""A whole futures day's levels in one answer (route /api/levels-day, gexsys/component.py levels_day): each step is what
/api/levels-at answers for its time, the moves are those /api/all lists, and nothing saved after a time is in its step."""
import json
import random
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from zoneinfo import ZoneInfo

from gexsys import component, session
from gexsys.marketcal import NY
from gexsys.service import MarketWorker
from gexsys.storage import SnapshotStore
from tests.test_integration import synth_cfg

TUE = date(2026, 10, 27)                                            # a full session, its Monday one too


def et(d: date, h: int, m: int = 0, s: int = 0) -> datetime:
    return datetime(d.year, d.month, d.day, h, m, s, tzinfo=NY)


def made(t: datetime, n: float = 0, **more) -> dict:
    """A made-up calculation of time t; n moves its levels, `more` replaces its fields."""
    p = lambda x: {"price": x}
    near = {"zero_gamma": p(19990.0 + n), "ranked": {"call": [p(20100.0 + n), p(20200.0 + n)], "put": [p(19900.0 + n)], "abs": [p(20000.0 + n)]}}
    return {"asof": t.astimezone(timezone.utc).isoformat(), "status": "OK", "regime": "POSITIVE", "zero_gamma": p(19950.0 + n),
            "call_wall": p(20300.0), "put_wall": p(19700.0), "extras": {"nearest": near, "expected_move": {"daily_points": 150.0 + n}},
            "futures_map": {"factor": 1.0103, "offset": 1.5}, **more}


class Saved(unittest.TestCase):
    """A folder of saved calculations and the worker that wrote them."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "NQ-T"
        self.w = SimpleNamespace(store=SnapshotStore(tmp.name), key="NQ-T", cfg=SimpleNamespace(market="NQ"), _stats=lambda *a: {})

    def save(self, t, n=0, **more) -> dict:
        s = made(t, n, **more)
        self.w.store.save("NQ-T", s)
        return s


class OldContract(Saved):
    def test_what_was_saved_in_the_expiring_contracts_prices_is_left_out_and_said(self):
        d = date(2026, 12, 16)                                                 # the levels were March's from 10 Dec on
        fm = lambda code, f: {"factor": f, "offset": 0.0, "futures_ref_mode": f"carry-model fair value for {code} (r 4.00%)"}
        self.save(et(d, 9, 40), 0, futures_map=fm("NQZ6", 1.0002))
        self.save(et(d, 9, 50), 100, futures_map=fm("NQZ6", 1.0002))
        self.save(et(d, 10, 0), 100, futures_map=fm("NQZ6", 1.0002))
        self.save(et(d, 10, 30), 200, futures_map=fm("NQH7", 1.0085))
        self.save(et(d, 10, 40), 200, futures_map=fm("NQH7", 1.0085))
        got = component.levels_day(self.w, d, et(d, 17))
        self.assertEqual(got["steps"][0]["t"], int(et(d, 10, 30).timestamp()))
        self.assertTrue(got["note"].startswith("3 of the day's calculations were saved in the prices of the futures contract before the roll"))
        self.assertEqual({c["t"] for c in got["changes"]}, {et(d, 10, 30).astimezone(timezone.utc).isoformat()})


class WholeMove(Saved):
    def test_a_day_names_its_sessions_whole_move(self):
        """1 Jan 2027: Tandem took the newest move before the bell. Where nothing of the last close was saved that is only what the hours then left held, so its shares were too large."""
        def save(t, points, factor, of=TUE, how="close_v1"):
            em = {"daily_points": points, "daily_iv_expiry": of.isoformat(), **({"daily_def": how} if how else {})}
            self.save(t, extras={"nearest": {}, "expected_move": em}, futures_map={"factor": factor, "offset": 1.5} if factor else None)
        says = lambda now=et(TUE, 17): component.levels_day(self.w, TUE, now)["sigma"]
        save(et(TUE - timedelta(days=1), 15), 90.0, 1.01, TUE - timedelta(days=1)), save(et(TUE, 9, 3), 150.0, 1.02, how=None), save(et(TUE, 9, 20), 130.0, 1.02, how="now")
        self.assertIsNone(says())                                               # the day before's, and what the hours left hold, are no measure for this one
        save(et(TUE, 10, 1), 171.0, None), save(et(TUE, 10, 7), 171.0, 1.03), save(et(TUE, 10, 9), 171.0, 1.04)
        self.assertAlmostEqual(says(), 171.0 * 1.03)                            # none by the open: the first after it that has a futures price, not the one of the next five minutes' mark
        self.assertIsNone(says(et(TUE, 10, 5)))
        save(et(TUE, 8), 171.0, 1.05), save(et(TUE, 9, 29, 59), 171.0, 1.06), save(et(TUE, 16, 2), 88.0, 1.07, TUE + timedelta(days=1))
        self.assertAlmostEqual(says(), 171.0 * 1.06)                            # the newest by the open; after the close the calculations hold the next session's


class Steps(Saved):
    def test_each_is_what_levels_at_answers(self):
        mon = TUE - timedelta(days=1)
        for i, t in enumerate((et(mon, 11, 58), et(mon, 18, 2), et(mon, 23, 41), et(TUE, 9, 20), et(TUE, 9, 31), et(TUE, 15, 59, 59), et(TUE, 16, 0, 1))):
            self.save(t, 10 * i)
        self.save(et(TUE, 10, 2), 99, status="UNAVAILABLE")                     # never used: the one before it stands
        self.save(et(TUE, 12, 1), 99, futures_map=None)                         # index prices only: its half hour is left out
        self.save(et(TUE, 12, 31), 5, extras={"nearest": {}})                   # few levels and no expected move
        got = component.levels_day(self.w, TUE, et(TUE, 17))
        want, t = [], et(mon, 18)
        while t <= et(TUE, 16):
            a = session.levels_at(self.folder, t)
            if a.pop("space") == "futures":
                want.append({"t": int(t.timestamp()), **a})
            t += timedelta(minutes=5)
        self.assertEqual(got["steps"], want)
        self.assertEqual(len(want), 22 * 12 + 1 - 6)
        self.assertEqual(len({s["asof"] for s in want}), 7)                     # not the one after the close, nor the two above

    def test_nothing_saved_later_is_in_it(self):
        t = et(TUE, 10)
        self.save(t - timedelta(minutes=7), 1)
        at = self.save(t, 2)                                                     # saved at a step's own time: in it
        late = self.save(t + timedelta(minutes=5, microseconds=1), 3)            # a microsecond after the next: only from the one after
        now = t + timedelta(minutes=12)
        got = component.levels_day(self.w, TUE, now)
        self.assertEqual([s["asof"] for s in got["steps"][-3:]], [at["asof"], at["asof"], late["asof"]])
        self.assertEqual(got["steps"][-1]["t"], (t + timedelta(minutes=10)).timestamp())                    # as far as now
        for m in (13, 14, 200, 500):                                             # in the folder, but not yet at that time
            self.save(t + timedelta(minutes=m), 50, regime="NEGATIVE")
        self.assertEqual(component.levels_day(self.w, TUE, now), got)
        self.assertEqual(component.levels_day(self.w, TUE, t + timedelta(minutes=10))["steps"], got["steps"])        # at the very second

    def test_thirty_hours_are_thirty_hours_when_the_clocks_change(self):
        # 29.5 hours before the Sunday evening the futures reopen: Saturday 1:31 PM in autumn, 11:31 AM in spring
        for sat, h in ((date(2026, 10, 31), 13), (date(2027, 3, 13), 11)):
            s = self.save(et(sat, h, 31))
            steps = component.levels_day(self.w, sat + timedelta(days=2), et(sat + timedelta(days=2), 17))["steps"]
            self.assertEqual([(x["t"], x["asof"]) for x in steps], [(et(sat + timedelta(days=1), 18, m).timestamp(), s["asof"]) for m in range(0, 31, 5)])

    def test_a_close_between_two_steps_has_its_own(self):
        s = self.save(et(TUE, 9))
        steps = lambda now: [x["t"] - int(et(TUE, 12).timestamp()) for x in session.day_steps([s], et(TUE, 12), et(TUE, 12, 12), now)]
        self.assertEqual(steps(et(TUE, 12, 11)), [0, 300, 600])
        self.assertEqual(steps(et(TUE, 12, 12)), [0, 300, 600, 720])
        self.assertEqual(steps(et(TUE, 12, 30)), [0, 300, 600, 720])


class Days(Saved):
    def head(self, d, now=None) -> dict:
        got = component.levels_day(self.w, d, now or et(d, 17))
        self.steps, self.changes, _ = got.pop("steps"), got.pop("changes"), got.pop("sigma")
        return got

    def test_a_full_day(self):
        self.save(et(TUE - timedelta(days=1), 17, 30))
        self.assertEqual(self.head(TUE), {"market": "NQ", "day": "2026-10-27", "from": "2026-10-26T22:00:00Z", "open": "2026-10-27T13:30:00Z",
                                          "close": "2026-10-27T20:00:00Z", "early": False, "prev": "2026-10-26"})
        self.assertEqual([self.steps[i]["t"] for i in (0, -1)], [et(TUE - timedelta(days=1), 18).timestamp(), et(TUE, 16).timestamp()])
        self.assertEqual(len(self.steps), 265)

    def test_a_day_that_closes_early_ends_there(self):
        d = date(2026, 12, 24)
        self.save(et(d - timedelta(days=1), 17, 30))
        self.assertEqual(self.head(d), {"market": "NQ", "day": "2026-12-24", "from": "2026-12-23T23:00:00Z", "open": "2026-12-24T14:30:00Z",
                                        "close": "2026-12-24T18:00:00Z", "early": True, "prev": "2026-12-23"})
        self.assertEqual((len(self.steps), self.steps[-1]["t"]), (19 * 12 + 1, et(d, 13).timestamp()))

    def test_a_monday_begins_on_sunday_evening(self):
        mon, sun, sat, fri = date(2026, 11, 2), date(2026, 11, 1), date(2026, 10, 31), date(2026, 10, 30)   # the clocks went back that Sunday
        for d, h, n in ((fri, 15, 1), (fri, 16, 2), (fri, 17, 2), (fri, 19, 3), (fri, 20, 3), (sat, 16, 3), (sun, 12, 4), (sun, 13, 4), (sun, 19, 4), (sun, 20, 5), (mon, 9, 5)):
            self.save(et(d, h, 10), n)
        self.assertEqual(self.head(mon), {"market": "NQ", "day": "2026-11-02", "from": "2026-11-01T23:00:00Z", "open": "2026-11-02T14:30:00Z",
                                          "close": "2026-11-02T21:00:00Z", "early": False, "prev": "2026-10-30"})
        self.assertEqual((self.steps[0]["t"], self.steps[0]["asof"], len(self.steps)), (et(sun, 18).timestamp(), "2026-11-01T18:10:00+00:00", 265))
        self.assertEqual({c["t"] for c in self.changes}, {"2026-11-02T01:10:00+00:00"})                    # Sunday 8:10 PM: not the weekend's own
        self.head(fri, et(mon, 17))
        self.assertEqual({c["t"] for c in self.changes}, {"2026-10-30T20:10:00+00:00"})                    # Friday's, after its cash close too

    def test_without_a_date_the_newest_that_has_begun(self):
        for now, day in ((et(date(2026, 10, 25), 12), "2026-10-23"), (et(date(2026, 10, 25), 17, 59, 59), "2026-10-23"),        # a Sunday
                         (et(date(2026, 10, 25), 18), "2026-10-26"), (et(date(2026, 10, 25), 18, 5), "2026-10-26"),
                         (et(TUE, 9), "2026-10-27"), (et(TUE, 17, 59), "2026-10-27"), (et(TUE, 18), "2026-10-28"),
                         (et(date(2026, 12, 24), 18), "2026-12-24"), (et(date(2026, 12, 27), 17), "2026-12-24"),                # Christmas, then a weekend
                         (et(date(2026, 12, 27), 18), "2026-12-28"),
                         (et(date(2027, 1, 18), 17), "2027-01-15"), (et(date(2027, 1, 18), 18), "2027-01-19")):                 # a holiday Monday
            with self.subTest(str(now)):
                self.assertEqual(component.levels_day(self.w, now=now.astimezone(timezone.utc))["day"], day)

    def test_a_day_to_come_or_without_a_snapshot_is_empty(self):
        self.save(et(TUE, 10))
        for d, now in ((TUE + timedelta(days=1), et(TUE, 11)), (date(2026, 10, 1), et(TUE, 11)), (date(2030, 3, 5), et(TUE, 11))):
            self.head(d, now)
            self.assertEqual((self.steps, self.changes), ([], []), d)


class Moves(Saved):
    """A day with every kind of move in it."""

    def setUp(self):
        super().setUp()
        part = lambda b, a, etf: {"before": b, "after": a, "oi": 0.0, "price": a - b - etf, "etf": etf, "chain": 0.0, "iv_time": 0.0}
        own = {"kind": "strike", "measure": "net", "new": part(1e6, 9e6, 0.0), "old": part(5e6, 4e6, 0.0)}
        ratio = {"kind": "strike", "measure": "put", "new": part(-1e6, -9e6, -8e6), "old": part(-9e6, -1e6, 8e6)}
        cross = dict(part(19950.0, 20000.0, 0.0), kind="crossing")                                                          # a quarter of the expected move at once
        p, was = lambda x: {"price": x}, None
        for i, (h, m, n, more, why) in enumerate((
                (9, 20, 0, {}, {}), (9, 31, 0, {}, {}), (9, 36, 10, {}, {"C1": own, "ZG": cross}), (9, 41, 10, {}, {}),     # every level but the walls
                (9, 46, 10, {"put_wall": p(19710.0)}, {"PW": ratio}), (9, 51, 10, {"put_wall": p(19710.0)}, {}),                # the ETF ratio alone
                (10, 1, 30, {"put_wall": p(19710.0)}, {}), (10, 6, 40, {"put_wall": p(19710.0)}, {}),                           # by way of a third value
                (10, 11, 40, {"put_wall": p(19710.0), "regime": "NEGATIVE"}, {}), (10, 16, 40, {"put_wall": p(19710.0), "regime": "NEGATIVE"}, {}),
                (16, 20, 55, {"put_wall": p(19710.0), "regime": "NEGATIVE"}, {"C1": own}), (16, 40, 55, {"put_wall": p(19710.0), "regime": "NEGATIVE"}, {}))):
            t = et(TUE, h, m)
            split = {"why": {"prev": was, "px": [19980.0, 19990.0], "levels": why}} if why else {}
            was = self.save(t, n, **{"futures_map": {"factor": 1.01 + i / 10000, "offset": i / 4}, "zero_gamma": p(19950.0 if i < 2 else 20000.0), **more, **split})["asof"]

    def all(self, now) -> dict:
        """What /api/all has for this day at `now`."""
        r = {"summary": made(now), "mapped": {"mapping": {"factor": 1.02, "offset": 0.0}}}
        MarketWorker._add_session(self.w, r, now)
        return r["session"]

    def test_they_are_the_ones_api_all_lists(self):
        now = et(TUE, 17, 30)
        got, listed = component.levels_day(self.w, TUE, now)["changes"], self.all(now)
        self.assertEqual(json.dumps(got), json.dumps(listed["changes"]))
        self.assertEqual(listed["ratio_steps"], {"PW": 1})                                       # counted there, a move in neither
        self.assertEqual([c for c in got if c["what"] in ("PW", "regime")],
                         [{"t": et(TUE, 10, 11).astimezone(timezone.utc).isoformat(), "what": "regime", "frm": "POSITIVE", "to": "NEGATIVE"}])
        c1 = [c for c in got if c["what"] == "C1"]
        fut = lambda x, i: round((x * (1.01 + i / 10000) + i / 4) * 4) / 4                        # the mapping of the pass it was read in
        self.assertEqual([(c["frm"], c["to"], c.get("via")) for c in c1],
                         [(fut(20140.0, 10), fut(20155.0, 10), None), (fut(20110.0, 7), fut(20140.0, 7), fut(20130.0, 7)), (fut(20100.0, 2), fut(20110.0, 2), None)])
        self.assertEqual(c1[-1]["why"]["px"], [19980.0 * 1.0102 + 0.5, 19990.0 * 1.0102 + 0.5])
        zg, = [c for c in got if c["what"] == "ZG"]
        self.assertEqual((zg["frm"], zg["to"], zg["why"]["before"], zg["why"]["price"]), (fut(19950.0, 2), fut(20000.0, 2), 19950.0 * 1.0102 + 0.5, 50.0 * 1.0102))
        flip, = [c for c in got if c["what"] == "flip"]                                           # in small steps, one of them without a split
        self.assertEqual((flip["frm"], flip["to"], flip["since"], "why" in flip),
                         (fut(19990.0, 10), fut(20045.0, 10), et(TUE, 9, 31).astimezone(timezone.utc).isoformat(), False))
        self.assertNotIn("map", {k for c in got for k in c})

    def test_one_saved_without_a_mapping_has_no_price(self):
        for m, n in ((50, 70), (55, 70)):                                                        # every level but the walls, and the regime
            self.save(et(TUE, 16, m), n, regime="POSITIVE", put_wall={"price": 19710.0}, futures_map=None)
        t = et(TUE, 16, 50).astimezone(timezone.utc).isoformat()
        got = component.levels_day(self.w, TUE, et(TUE, 17, 30))["changes"]
        self.assertEqual([c for c in got if c["t"] == t], [{"t": t, "what": "regime", "frm": "NEGATIVE", "to": "POSITIVE"}])
        listed = self.all(et(TUE, 17, 30))["changes"]
        self.assertGreater(len([c for c in listed if c["t"] == t]), 1)                           # /api/all prices them at the ratio of now
        self.assertEqual(got, [c for c in listed if c["t"] != t or c["what"] == "regime"])


class Route(Saved):
    def ask(self, **q):
        return component.GexComponent.from_workers({"NQ-T": self.w}).routes()["/api/levels-day"]({k: [v] for k, v in q.items()})

    def test_a_date_it_can_answer(self):
        self.save(et(TUE, 10))
        code, got = self.ask(market="NQ", day="2026-10-27")
        self.assertEqual((code, got), (200, component.levels_day(self.w, TUE)))
        self.assertEqual(len(got["steps"]), 6 * 12 + 1)
        with mock.patch.object(session, "futures_day", lambda now: TUE):                         # none given: the newest
            self.assertEqual(self.ask(market="nq"), (200, got))

    def test_a_date_or_market_it_cannot(self):
        for day in ("x", "2026-13-01", "27.10.2026", "1798131600", "2026-10-24", "2026-12-25"):                 # no date, a Saturday, a holiday
            code, got = self.ask(market="NQ", day=day)
            self.assertEqual((code, list(got)), (400, ["error"]), day)
        self.assertEqual(self.ask(market="XX", day="2026-10-27"), (404, {"error": "unknown market"}))


class Hosted(unittest.TestCase):
    """The hosted build's copy of the newest day. The synthetic chain is always of 20 Oct 2026, 11:00 AM ET."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data, self.gex = Path(tmp.name) / "data", component.GexComponent([synth_cfg(tmp.name)])
        self.build = lambda: self.gex.build_static(self.data, Path(tmp.name) / "state")
        for p in (mock.patch.object(component, "_prune"), mock.patch.object(SnapshotStore, "prune"),        # it is older than what a build keeps
                  mock.patch.object(session, "futures_day", lambda now: date(2026, 10, 20))):
            p.start()
            self.addCleanup(p.stop)

    def test_the_file_is_the_routes_answer(self):
        self.build()
        code, want = self.gex.routes()["/api/levels-day"]({"market": ["NQ"]})
        self.assertEqual((self.data / "levels-day-NQ.json").read_text(encoding="utf-8"), json.dumps(want, separators=(",", ":")))
        self.assertEqual((code, want["day"], len(want["steps"])), (200, "2026-10-20", 5 * 12 + 1))

    def test_a_failure_costs_that_file_alone(self):
        with mock.patch.object(session, "day_steps", side_effect=ValueError("broken")), self.assertLogs("gexsys.component", "WARNING") as log:
            self.build()
        self.assertIn("levels day NQ-SYNTHETIC: ValueError: broken", log.output[-1])
        names = {f.name for f in self.data.iterdir()}
        self.assertLessEqual({"all.json", "bias-history-NQ.json", "pine-latest-NQ.txt"}, names)
        self.assertNotIn("levels-day-NQ.json", names)


class Recount(Saved):
    """The steps again from the files alone: nothing here is the feature's code, or shares any with it."""

    def by_hand(self, first: datetime, last: datetime) -> list:
        saved = [json.loads(f.read_text(encoding="utf-8")) for f in self.folder.glob("*/*.json")]
        out, t = [], first.timestamp()
        while t <= last.timestamp():
            age = {t - datetime.fromisoformat(s["asof"]).timestamp(): s for s in saved if s["status"] == "OK"}
            newest = min((a for a in age if 0 <= a <= 30 * 3600), default=None)
            s = age.get(newest) or {}
            if s.get("futures_map"):
                f, o = s["futures_map"]["factor"], s["futures_map"]["offset"] or 0
                n = s["extras"]["nearest"]
                rows = n["ranked"] or n["ranked_etf"]
                tenths = lambda x: int(x["share"] * 1000 + 0.5)             # a rank from the third down needs a twentieth of the strongest's share, as pasted
                least = max(tenths(x) for x in rows["call"] + rows["put"]) / 20
                lv = {"CW": s["call_wall"], "PW": s["put_wall"], "ZG": s["zero_gamma"], "flip": n["zero_gamma"], "Ab1": rows["abs"][0],
                      **{f"{c}{i}": x for c, side in (("C", "call"), ("P", "put")) for i, x in enumerate(rows[side], 1) if i < 3 or tenths(x) >= least}}
                out.append((int(t), s["asof"], s["regime"], s["extras"]["expected_move"]["daily_points"] * f,
                            {k: int((x["price"] * f + o) * 4 + 0.5) / 4 for k, x in lv.items() if x}))
            t += 300
        return out

    def test_a_monday_with_holes_in_it(self):
        dice, zone = random.Random(20261102), ZoneInfo("America/New_York")
        p = lambda x: {"price": round(20000 + x + dice.uniform(-300, 300), 2)}
        # Saturday 2:07 PM stands until Sunday 7:07 PM (30 hours, over the change of the clocks), then nothing until 10:13 PM
        times = [datetime(2026, 10, 31, 14, 7, tzinfo=zone), datetime(2026, 11, 1, 22, 13, tzinfo=zone)]
        while times[-1] < datetime(2026, 11, 2, 17, tzinfo=zone):
            times.append(times[-1] + timedelta(seconds=dice.uniform(20, 2400)))
        for i, t in enumerate(times):
            side = lambda n, x: [{**p(x), "share": round(q, 4)} for q in sorted((dice.random() ** 4 / 3 for _ in range(n)), reverse=True)]
            rows = lambda n: {"call": side(n, 100), "put": side(dice.randint(0, 7), -100), "abs": [p(0)]}
            near = {"zero_gamma": p(0) if dice.random() < 0.9 else None, "ranked": rows(6) if dice.random() < 0.8 else None, "ranked_etf": rows(1)}
            self.save(t, status="UNAVAILABLE" if i > 1 and dice.random() < 0.1 else "OK", regime=dice.choice(("POSITIVE", "NEGATIVE", "MIXED")),
                      zero_gamma=p(0) if dice.random() < 0.9 else None, call_wall=p(200), put_wall=p(-200),
                      extras={"nearest": near, "expected_move": {"daily_points": dice.uniform(100, 300)}},
                      futures_map={"factor": dice.uniform(1.005, 1.015), "offset": dice.choice((None, 0.0, 2.5))} if i < 2 or dice.random() < 0.9 else None)
        got = [(s["t"], s["asof"], s["regime"], s["sigma"], s["levels"]) for s in component.levels_day(self.w, date(2026, 11, 2), datetime(2026, 11, 3, tzinfo=zone))["steps"]]
        want = self.by_hand(datetime(2026, 11, 1, 18, tzinfo=zone), datetime(2026, 11, 2, 16, tzinfo=zone))
        self.assertEqual(got, want)
        have = {x[0] for x in want}
        hole = [t for t in range(int(datetime(2026, 11, 1, 18, tzinfo=zone).timestamp()), int(datetime(2026, 11, 1, 23, tzinfo=zone).timestamp()), 300) if t not in have]
        self.assertEqual([datetime.fromtimestamp(t, zone).strftime("%H:%M") for t in (hole[0], hole[-1])], ["19:10", "22:10"])
        self.assertGreater(len(times), 40)
        self.assertLess(len(have), 265 - len(hole))                      # and some without a mapping
        self.assertGreater(len({k for x in want for k in x[4]} & {"C3", "C4", "C5", "P3", "P4", "P5"}), 4)      # the weaker ranks among them


if __name__ == "__main__":
    unittest.main()
