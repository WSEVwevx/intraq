"""Who bought, who sold: the live count and the adjusted GEX on a synthetic chain by hand, the walls equal to the engine's rule, the measures on fixtures with a known answer,
the bootstrap reproducible, nothing public (studies/positioning_v2.json)."""
import io
import json
import math
import os
import tempfile
import threading
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from gexsys import config, engine, levels, marketcal
from gexsys.helper import here, once
from gexsys.models import OptionType
from gexsys.normalize import normalize
from gexsys.providers import tradier, tradier_raw
from gexsys.providers.synthetic import make_chain
from gexsys.storage import SnapshotStore
from gexpro import flow_study as F
from tools.replay_recount import Kept

START = F.START                                    # the study's own; the tests below play December days before it


def setUpModule():
    F.START = date(2026, 12, 1)


def tearDownModule():
    F.START = START



def synthetic_pass():
    snap = make_chain("SPX", dtes=(0, 1, 3, 7, 14), n_strikes=30)
    cfg = engine.EngineConfig(recompute_greeks="always")
    res = engine.compute(snap, cfg)
    return res, F.pass_dict({"session": "2026-12-14", "market": "ES"}, res, res.totals["net"], 55.0)


class Adjusted(unittest.TestCase):
    def test_walls_equal_the_engine_rule(self):
        res, p = synthetic_pass()
        s = levels.summarize(res)
        self.assertEqual(F.walls(p["by_strike"], p["spot"]),
                         {"call_wall": s["call_wall"]["price"], "put_wall": s["put_wall"]["price"]})
        self.assertEqual(p["walls_oi"], F.walls(p["by_strike"], p["spot"]))

    def test_one_contract_by_hand(self):
        res, p = synthetic_pass()
        self.assertTrue(F.scale_ok(res))
        r = max(res.rows, key=lambda r: abs(r.exposure))
        sym = r.contract.symbol
        net, bs = F.adjust(p, {sym: 250.0})                       # customers bought 250: dealers sold 250
        want = -250.0 * r.gamma * r.contract.multiplier * p["spot"] * p["spot"] * 0.01
        self.assertAlmostEqual((net - p["net"]) / want, 1.0, places=12)
        side = "call" if r.contract.option_type.name == "CALL" else "put"
        k = str(r.contract.level_strike)
        self.assertAlmostEqual(bs[k][side] - p["by_strike"][k][side], want, delta=abs(want) * 1e-12)
        self.assertEqual(F.adjust(p, {}), (p["net"], p["by_strike"]))


def day(p, sym, ticks, stream, index):
    return {"ticks": {sym: ticks}, "stream": {sym: stream} if stream else {}, "index": index}


class Session(unittest.TestCase):
    D = date(2026, 12, 14)

    def t(self, h, m, s=0):
        return datetime(2026, 12, 14, h, m, s, tzinfo=marketcal.NY).timestamp()

    def test_a_session_end_to_end_and_the_window(self):
        res, p = synthetic_pass()
        near = [r for r in res.rows if r.dte <= 7 and abs(r.contract.level_strike / p["spot"] - 1) <= 0.05]
        sym = near[0].contract.symbol
        ticks = [(self.t(9, 29, 59), 1.15, 50),               # before the open: out
                 (self.t(9, 45, 30), 1.15, 10), (self.t(9, 46), 1.05, 4), (self.t(11, 0), 1.15, 99)]   # 11:00: out
        idx = [(self.t(11, 0), p["spot"]), (self.t(13, 0), p["spot"] + 10), (self.t(16, 0), p["spot"] - 5)]
        row = F.session(p, day(p, sym, ticks, [10, 4, 0], idx), self.D)
        self.assertEqual(row["counts"]["buy"] + row["counts"]["sell"], 14)
        self.assertEqual((row["coverage"], row["qualifies"], row["why"]), (1.0, True, None))
        self.assertEqual(row["customers_net"]["calls" if near[0].contract.option_type.name == "CALL" else "puts"], 6)
        self.assertAlmostEqual(row["afternoon"]["range_em"], 15 / p["em"])
        self.assertEqual(row["net_adj"], F.adjust(p, {sym: 6.0})[0])

    def test_low_coverage_and_a_missing_pass_are_named(self):
        res, p = synthetic_pass()
        sym = next(r.contract.symbol for r in res.rows if r.dte <= 7 and abs(r.contract.level_strike / p["spot"] - 1) <= .05)
        idx = [(self.t(11, 0), p["spot"]), (self.t(16, 0), p["spot"])]
        row = F.session(p, day(p, sym, [(self.t(10, 0), 1.15, 10)], [3, 2, 1], idx), self.D)
        self.assertEqual((row["qualifies"], row["why"]), (False, "50% of near-term volume has a side (80% needed)"))      # 4 traded unstreamed, 1 at the middle
        self.assertEqual(F.session({"session": "2026-12-14", "market": "ES", "why": "x"}, {}, self.D)["why"], "x")
        row = F.session(p, day(p, sym, [], [], idx), self.D)                       # nothing read is not "0% classified"
        self.assertEqual((row["coverage"], row["why"]), (None, "no trade of a near-term contract was read"))


class EtfShare(unittest.TestCase):
    """Until 23 Dec 2026 no QQQ or SPY trade was counted: the pass names them QQQ...@NDX, the trades QQQ..."""
    def test_an_etf_contract_counts_as_its_open_interest_does(self):
        _, p = synthetic_pass()
        self.assertEqual(F.traded("QQQ261214C00700000@NDX"), "QQQ261214C00700000")
        sym, k = "QQQ261214C00700000@NDX", 700.0 * 41.0                          # as the pass holds it: strike x ratio
        row = [sym, k, "call", k, 0.1, 0.002, 100.0, 0.0]
        q = dict(p, rows=[row], by_strike={str(k): {"call": 0.0, "put": 0.0}}, net=0.0)
        net, _ = F.adjust(q, {sym: 41.0})                                        # 41 QQQ contracts = 1 index contract
        self.assertAlmostEqual(net, -1.0 * 0.002 * 100.0 * p["scale"], places=3)
        self.assertEqual(F.etf_ratio("SPXW261214P07400000", 7400.0), 1.0)


class Today(unittest.TestCase):
    def test_the_other_side_of_the_day_s_trades_by_hand(self):
        res, _ = synthetic_pass()
        d = res.asof.astimezone(marketcal.NY).date()
        p = NS(asof=res.asof.isoformat(), spot=res.spot, rows=res.rows, snap=NS(contracts=[x.contract for x in res.rows]), cfg=NS(unit=res.unit))
        x = next(r for r in res.rows if r.contract.option_type.name == "PUT" and r.dte <= 7 and abs(r.contract.level_strike / res.spot - 1) <= .05)
        total = sum(c.volume or 0 for c in p.snap.contracts)
        counts = {"to": 1.0, "all": {x.contract.symbol: [100.0, 400.0, 0.0]}}
        got = F.today(counts, p, d)
        self.assertEqual(got["customers"]["all"]["put"], [100.0, 400.0])
        self.assertAlmostEqual(got["gamma"]["trades"], 300.0 * x.gamma * x.contract.multiplier * res.spot ** 2 * 0.01, places=2)   # dealers bought 300
        self.assertAlmostEqual(got["gamma"]["assumed"], res.totals["net"], delta=1e-6 * abs(res.totals["gross"]))
        if not total:
            self.assertEqual((got["coverage"], got["enough"]), (1.0, True))

    def test_no_pass_or_an_old_one_says_why(self):
        self.assertIn("app started", F.today({"all": {}, "to": None}, None, date(2026, 12, 24))["why"])
        old = NS(asof="2026-12-23T20:59:00+00:00")
        self.assertIn("since the session opened", F.today({"all": {}, "to": None}, old, date(2026, 12, 24))["why"])


class AfterTheClose(unittest.TestCase):
    D = date(2026, 12, 14)

    def test_the_evening_shows_the_session_s_count_not_what_is_left_of_it(self):
        res, _ = synthetic_pass()
        rows = [r for r in res.rows if r.dte <= 7 and abs(r.contract.level_strike / res.spot - 1) <= .05][:2]
        at = lambda h, m: datetime(2026, 12, 14, h, m, tzinfo=marketcal.NY)
        p = lambda t, rr: NS(asof=t.astimezone(timezone.utc).isoformat(), spot=res.spot, rows=rr, snap=NS(contracts=[x.contract for x in rr]), cfg=NS(unit=res.unit))
        now = [at(15, 58)]
        with tempfile.TemporaryDirectory() as tmp:
            new = lambda: F.FlowStudy(Path(tmp), Path(tmp), lambda: {}, clock=lambda: now[0])
            f = Path(tmp) / "flow" / "stream" / "2026-12-14.json"
            f.parent.mkdir(parents=True)
            put = lambda n: f.write_text(json.dumps({"day": "2026-12-14", "to": 1.0, "to11": {}, "all": {r.contract.symbol: [n, 0, 0] for r in rows}}))
            put(5.0)
            c, last = new(), {"NQ-TRADIER": p(at(15, 58), rows)}
            bought = lambda x: sum(v[0] for v in x["NQ"]["customers"]["all"].values())
            with mock.patch.object(F.why_moved, "latest", last.get):
                c.keep()
                self.assertEqual(bought(c.live()), 10.0)
                put(7.0)
                now[0], last["NQ-TRADIER"] = at(16, 1), p(at(16, 1), rows[:1])        # the options of the day are gone
                c.keep()                                                          # too early: the last minute is not on the disk
                self.assertEqual(bought(c.live()), 10.0)
                now[0] = at(16, 3)
                c.keep()
                self.assertEqual(bought(c.live()), 14.0)
                now[0], again = at(20, 0), new()                                  # a restart in the evening
                again.keep()
                self.assertEqual((bought(again.live()), again.live()["NQ"]["session"]), (14.0, "2026-12-14"))
                self.assertIn("no count was saved", again.live()["ES"]["why"])


class ExpectedMove(unittest.TestCase):
    def test_the_move_is_the_one_saved_with_the_pass(self):
        t = datetime(2026, 12, 14, 15, 59, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "NQ-TRADIER" / "20261214" / "155900_000000.json"
            f.parent.mkdir(parents=True)
            f.write_text(json.dumps({"chain": "tradier", "asof": t.isoformat(), "net": 3.0, "extras": {"expected_move": {"daily_points": 250.0, "daily_now": 120.0}}}))
            self.assertEqual(F.saved_pass(Path(tmp), "NQ", t), (3.0, 250.0))
            self.assertEqual(F.saved_pass(Path(tmp), "NQ", t + timedelta(minutes=1)), (None, None))


def mk(day_, market, net_oi, net_adj, range_em, held_oi, held_adj):
    w = lambda h: {"call_wall": {"touched": True, "held": h}, "put_wall": None}
    return {"session": day_, "market": market, "qualifies": True, "roll_week": False, "net_oi": net_oi, "net_adj": net_adj,
            "afternoon": {"range_em": range_em, "walls_oi": w(held_oi), "walls_adj": w(held_adj)}}


class Measures(unittest.TestCase):
    def test_spearman_and_fisher(self):
        self.assertAlmostEqual(F.spearman([1, 2, 3, 4], [10, 20, 30, 40]), 1.0)
        self.assertAlmostEqual(F.spearman([1, 2, 3, 4], [4, 3, 2, 1]), -1.0)
        self.assertAlmostEqual(F.spearman([1, 2, 2, 3], [1, 2, 3, 4]), 0.9486832980505138)   # ties: mean ranks
        self.assertIsNone(F.spearman([1, 2], [1, 2]))

    def test_known_answers(self):
        # adjusted net ranks the ranges perfectly in reverse (rho -1), OI-only perfectly forward (rho +1)
        rows = [mk(f"2026-12-{14 + i:02d}", m, i, -i, i, False, True) for i in range(4) for m in ("NQ", "ES")]
        z = F.fisher(-1.0) - F.fisher(1.0)
        self.assertAlmostEqual(F.m1(rows), z)
        self.assertEqual(F.m2(rows), 1.0)
        defn = F.definition()[0]
        got = F.measures(rows, defn)
        self.assertEqual((got["status"], got["qualifying_days"], got["need"]), ("unproven", 4, 60))

    def test_the_test_at_60_days_reproducible(self):
        defn = F.definition()[0]
        days = [date.fromordinal(date(2027, 1, 1).toordinal() + i).isoformat() for i in range(60)]
        rows = [mk(d, m, i, -i, i, i % 2 == 0, True) for i, d in enumerate(days) for m in ("NQ", "ES")]
        a, b = F.measures(rows, defn), F.measures(rows, defn)
        self.assertEqual(a, b)
        self.assertEqual((a["status"], a["test_days"]), ("tested", 30))
        self.assertEqual(a["test"]["M2"]["verdict"], "the flow helps")
        self.assertEqual(a["test"]["M1"]["verdict"], "the flow helps")

    def test_definition(self):
        d, h = F.definition()
        self.assertTrue(d["written_before_any_result"])
        self.assertEqual((d["version"], d["test"]["sessions"], len(h)), (2, 60, 12))
        self.assertEqual((F.QUALIFY, F.NEAR, F.NEAR_DTE, START.isoformat()), (0.80, 0.05, 7.0, "2026-12-24"))
        self.assertIn(START.isoformat(), d["qualifies"])


class Component(unittest.TestCase):
    def test_never_public_and_writes_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            st = {"days": {"2026-12-04": {"status": "done", "want": {}}, "2026-12-07": {"status": "done", "settled": True}}}
            for u in ("NDX", "SPX"):
                (Path(tmp) / "tradier_raw" / u / "20261207").mkdir(parents=True)   # Tradier's first day here
            c = F.FlowStudy(Path(tmp), Path(tmp) / "snapshots", lambda: st,
                            clock=lambda: datetime(2026, 12, 8, 3, 0, tzinfo=timezone.utc))
            self.assertEqual(c.build_static(Path(tmp), Path(tmp)), {})
            self.assertEqual(list(c.routes()), ["/api/flow"])
            self.assertEqual(c.run_once(), ["pass/2026-12-07_NQ.json", "pass/2026-12-07_ES.json",
                                            "2026-12-07_NQ.json", "2026-12-07_ES.json"])
            self.assertEqual(c.run_once(), [])
            row = json.loads((Path(tmp) / "flow" / "v2" / "2026-12-07_NQ.json").read_text())
            self.assertEqual((row["qualifies"], row["why"]),
                             (False, "no complete calculation pass was saved between 10:55 and 11:00 AM ET"))
            self.assertFalse((Path(tmp) / "flow" / "v2" / "2026-12-04_NQ.json").exists())   # before Tradier: not a session
            p = c.payload()
            self.assertEqual((p["measures"]["status"], p["measures"]["qualifying"], p["waiting_for_tape"]),
                             ("unproven", 0, []))

    def test_the_pass_waits_for_11_and_part_2_for_the_tape(self):
        with tempfile.TemporaryDirectory() as tmp:
            st = {"days": {"2026-12-14": {"status": "partial"}}}
            for u in ("NDX", "SPX"):
                (Path(tmp) / "tradier_raw" / u / "20261214").mkdir(parents=True)
            now = {"t": datetime(2026, 12, 14, 16, 5, tzinfo=timezone.utc)}       # 11:05 AM ET
            c = F.FlowStudy(Path(tmp), Path(tmp), lambda: st, clock=lambda: now["t"])
            self.assertEqual(c.run_once(), [])                                    # not 11:10 yet
            now["t"] = datetime(2026, 12, 14, 16, 10, tzinfo=timezone.utc)
            self.assertEqual(c.run_once(), ["pass/2026-12-14_NQ.json", "pass/2026-12-14_ES.json"])
            now["t"] = datetime(2026, 12, 15, 3, 0, tzinfo=timezone.utc)
            self.assertEqual(c.run_once(), [])                                    # the tape is not final
            self.assertEqual(c.payload()["waiting_for_tape"], ["2026-12-14"])


    def test_the_app_leaves_the_rebuild_to_another_process_unless_the_code_on_the_disk_has_changed(self):
        """That process would rebuild the day with other code than the one that made its snapshots."""
        c = F.FlowStudy(Path("."), Path("."), lambda: {})
        self.assertIs(c.call, here)
        c.start()
        c.stop()
        self.assertIs(c.call, once)
        c.call = lambda *asked: asked
        with mock.patch.object(F, "capture_pass", return_value="the app's own") as own:
            self.assertEqual(c.capture("NQ"), ("gexpro.flow_study:capture_pass", "NQ"))
            own.assert_not_called()
            with mock.patch.object(F, "RULES", "of the code at the start"):
                self.assertEqual(c.capture("NQ"), "the app's own")
            own.assert_called_once_with("NQ")


class LateTape(unittest.TestCase):
    """14 Dec 2026's trades were fetched on 18 and 19 Dec; the study read the folders of 14 to 17 Dec only and saved
    "0% of near-term volume classified" for good."""
    D = date(2026, 12, 14)

    def save(self, root, when, price=1.15):
        start, end = (x.strftime("%Y-%m-%d %H:%M") for x in marketcal.option_trade_window(self.D))
        body = {"series": {"data": [{"timestamp": 1000 * datetime(2026, 12, 14, 10, 0, tzinfo=marketcal.NY).timestamp(),
                                     "price": price, "volume": 7}]}}
        tradier_raw.RawStore(root).save("NDX", "/markets/timesales", {"symbol": "X", "interval": "tick", "start": start, "end": end},
                                        200, {}, json.dumps(body).encode(), now=when)

    def test_trades_fetched_on_the_last_night_are_read(self):
        cut = datetime(2026, 12, 14, 11, 0, tzinfo=marketcal.NY)
        for day_ in (14, 15, 18, 19, 21):                             # 21 Dec: five sessions on, Tradier's last
            with tempfile.TemporaryDirectory() as tmp:
                self.save(Path(tmp), datetime(2026, 12, day_, 23, 0, tzinfo=marketcal.NY))
                got = F.read_day(Path(tmp), "NDX", self.D, cut)["ticks"]
                self.assertEqual([x[1:] for x in got.get("X", [])], [(1.15, 7.0)], day_)

    def test_the_window_counts_sessions_over_a_holiday(self):
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(20):
                (Path(tmp) / "NDX" / (date(2026, 12, 22) + timedelta(days=i)).strftime("%Y%m%d")).mkdir(parents=True)
            got = [f.name for f in F.day_folders(Path(tmp), "NDX", date(2026, 12, 22))]
            self.assertEqual((got[0], got[-1]), ("20261222", "20261230"))      # 23, 24, 28, 29, 30 Dec: Christmas is closed

    def test_lost_contracts_count_as_unclassified(self):
        """14 Dec 2026: thousands of contracts had expired before their trades were asked for."""
        res, p = synthetic_pass()
        near = [r.contract.symbol for r in res.rows if r.dte <= 7 and abs(r.contract.level_strike / p["spot"] - 1) <= .05][:2]
        at = lambda h, m: datetime(2026, 12, 14, h, m, tzinfo=marketcal.NY).timestamp()
        data = day(p, near[0], [(at(9, 46), 1.15, 10)], [10, 0, 0], [(at(11, 0), p["spot"]), (at(16, 0), p["spot"])])
        tape = {"want": {near[0]: ["NDX", 30], near[1]: ["NDX", 70]}, "done": {near[0]: [1, 30, 30], near[1]: [None, None, 70]}}
        row = F.session(p, data, self.D, tape)
        self.assertAlmostEqual(row["coverage"], 0.3)
        self.assertEqual((row["qualifies"], row["why"]),
                         (False, "30% of near-term volume has a side (80% needed); trades saved for 30% of it"))
        tape["done"][near[1]] = [4, 70, 70]
        self.assertEqual((F.session(p, data, self.D, tape)["coverage"], F.session(p, data, self.D)["coverage"]), (1.0, 1.0))

    def test_a_damaged_result_is_kept_and_the_other_days_go_on(self):
        tape = {"days": {"2026-12-14": {"status": "done", "settled": True, "done": {"X": 1}, "want": {}}}}
        with tempfile.TemporaryDirectory() as tmp:
            c = F.FlowStudy(Path(tmp), Path(tmp), lambda: tape, clock=lambda: datetime(2026, 12, 15, 3, 0, tzinfo=timezone.utc))
            (Path(tmp) / "tradier_raw" / "NDX" / "20261214").mkdir(parents=True)
            c.results.mkdir(parents=True)
            (c.results / "2026-12-14_NQ.json").write_text('{"session": "2026-')
            done = c.run_once()
            self.assertIsNone(c.error)
            self.assertIn("2026-12-14_ES.json", done)
            self.assertEqual((c.results / "2026-12-14_NQ.json").read_text(), '{"session": "2026-')

    def test_a_result_that_read_nothing_is_worked_out_again_once(self):
        zero, some = {"buy": 0.0, "sell": 0.0}, {"buy": 3.0, "sell": 0.0}
        tape = {"days": {"2026-12-14": {"status": "done", "settled": True, "done": {"X": 1}, "want": {}}}}
        row = {"session": "2026-12-14", "market": "NQ", "computed_at": "then", "counts": zero}
        self.assertTrue(F.unread(row, tape))
        self.assertFalse(F.unread(dict(row, counts=some), tape))
        self.assertFalse(F.unread(row, {"days": {}}))                          # no trades on this PC: nothing to read
        self.assertFalse(F.unread({"session": "2026-12-14", "why": "no pass"}, tape))
        with tempfile.TemporaryDirectory() as tmp:
            c = F.FlowStudy(Path(tmp), Path(tmp), lambda: tape, clock=lambda: datetime(2026, 12, 22, 3, 0, tzinfo=timezone.utc))
            (Path(tmp) / "tradier_raw" / "NDX" / "20261214").mkdir(parents=True)
            _, p = synthetic_pass()
            c.results.mkdir(parents=True)
            (c.dir / "pass").mkdir()
            for m, saved in (("NQ", row), ("ES", dict(row, market="ES", counts=some))):
                (c.dir / "pass" / f"2026-12-14_{m}.json").write_text(json.dumps(dict(p, session="2026-12-14", market=m)))
                (c.results / f"2026-12-14_{m}.json").write_text(json.dumps(saved))
            for d in ("15", "16", "17", "18", "21"):                           # their passes: not this test's
                for m in ("NQ", "ES"):
                    (c.dir / "pass" / f"2026-12-{d}_{m}.json").write_text(json.dumps({"session": f"2026-12-{d}", "market": m, "why": "x"}))
            done = c.run_once()
            self.assertIsNone(c.error)
            self.assertEqual([x for x in done if "12-14" in x], ["2026-12-14_NQ.json"])       # ES had read trades: kept
            new = json.loads((c.results / "2026-12-14_NQ.json").read_text())
            self.assertIn("then", new["again"])
            self.assertEqual([x for x in c.run_once() if "12-14" in x], [])                   # once, never in a loop


class AuditL12(unittest.TestCase):
    def test_a_pass_after_11_or_before_the_open_fails(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "stress"))
        import lookahead_audit as audit
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "pass").mkdir()
            ok = {"session": "2026-12-14", "start": "2026-12-14T15:56:00+00:00", "end": "2026-12-14T15:58:00+00:00",
                  "asof": "2026-12-14T15:56:00+00:00"}
            (Path(tmp) / "pass" / "2026-12-14_NQ.json").write_text(json.dumps(ok))
            (Path(tmp) / "pass" / "2026-12-14_ES.json").write_text(json.dumps({"session": "2026-12-14", "why": "x"}))
            self.assertEqual(audit.audit_flow(Path(tmp)), [])
            late = dict(ok, end="2026-12-14T16:00:01+00:00")
            (Path(tmp) / "pass" / "2026-12-15_NQ.json").write_text(json.dumps(dict(late, session="2026-12-14")))
            early = dict(ok, start="2026-12-14T14:29:00+00:00")
            (Path(tmp) / "pass" / "2026-12-16_NQ.json").write_text(json.dumps(early))
            bad = audit.audit_flow(Path(tmp))
            self.assertEqual(len(bad), 2)
            self.assertTrue(all(b.startswith("L12") for b in bad))

    def test_the_data_time_is_the_pass_own_clock_just_before_its_first_response(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "stress"))
        import lookahead_audit as audit
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "pass").mkdir()
            p = {"session": "2026-12-14", "start": "2026-12-14T15:56:00.565+00:00", "end": "2026-12-14T15:57:00+00:00",
                 "asof": "2026-12-14T15:55:59.746+00:00"}                     # 0.8 s before (12 Dec: as live)
            (Path(tmp) / "pass" / "2026-12-14_NQ.json").write_text(json.dumps(p))
            self.assertEqual(audit.audit_flow(Path(tmp)), [])
            (Path(tmp) / "pass" / "2026-12-14_NQ.json").write_text(json.dumps(dict(p, asof="2026-12-14T15:55:29+00:00")))
            self.assertEqual(len(audit.audit_flow(Path(tmp))), 1)                # 31 s before: not this pass


class RebuildClock(unittest.TestCase):
    """The rebuild is dated at the saved snapshot's as-of time, as the live pass was (12 Dec 2026: dated at its first
    response instead, 0.8 s later, the real 9:49 PM ET pass gave a net 5.9e-7 (NQ) and 2.4e-7 (ES) off the saved one,
    so every session would have failed the 1e-9 check; dated at the as-of, both matched exactly)."""
    def snap(self, root, asof, **kw):
        a = datetime.fromisoformat(asof)
        folder = root / "NQ-TRADIER" / a.astimezone(timezone.utc).strftime("%Y%m%d")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / (a.astimezone(timezone.utc).strftime("%H%M%S_%f") + ".json")).write_text(
            json.dumps(dict({"asof": asof, "chain": "tradier", "net": -1.0}, **kw)))

    def test_saved_asof_is_the_pass_just_before_its_first_response(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            t0 = datetime(2026, 12, 14, 15, 56, 0, 565000, tzinfo=timezone.utc)
            self.assertIsNone(F.saved_asof(root, "NQ", t0))
            self.snap(root, "2026-12-14T15:55:00+00:00")                       # the pass before: too early
            self.snap(root, "2026-12-14T15:55:59.900000+00:00", backup=True)    # the OCC fallback: never
            self.snap(root, "2026-12-14T15:55:59.746000+00:00", chain="occ+vix")
            self.assertIsNone(F.saved_asof(root, "NQ", t0))
            self.snap(root, "2026-12-14T15:55:59.746655+00:00")
            self.assertEqual(F.saved_asof(root, "NQ", t0), datetime(2026, 12, 14, 15, 55, 59, 746655, tzinfo=timezone.utc))
            # a pass just after midnight UTC finds its snapshot in the previous UTC day's folder
            self.snap(root, "2026-12-14T23:59:59.500000+00:00")
            self.assertEqual(F.saved_asof(root, "NQ", datetime(2026, 12, 15, 0, 0, 0, 300000, tzinfo=timezone.utc)),
                             datetime(2026, 12, 14, 23, 59, 59, 500000, tzinfo=timezone.utc))

    def test_the_rebuild_is_dated_at_the_saved_asof(self):
        t0, t1 = (datetime(2026, 12, 14, 15, 56, 0, 565000, tzinfo=timezone.utc),
                  datetime(2026, 12, 14, 15, 57, 0, tzinfo=timezone.utc))
        asof = datetime(2026, 12, 14, 15, 55, 59, 746655, tzinfo=timezone.utc)
        seen = {}

        class Prov:
            def __init__(self, **kw):
                self.clock = kw["clock"]

            def fetch_snapshot(self, *a):
                seen["clock"] = self.clock()
                raise RuntimeError("stop here")

        cut, cfg = datetime(2026, 12, 14, 16, 0, tzinfo=timezone.utc), NS(max_dte=45, include_0dte=True)
        with mock.patch.object(F, "load", return_value=({}, [(t0, "NDX,x"), (t1, "NDX,x")])), \
                mock.patch.object(F.tradier, "TradierProvider", Prov):
            res, why, span = F.pass_at(Path("."), "NDX", cut, cfg, when=lambda t: asof if t == t0 else None)
            self.assertEqual((res, span, seen["clock"]), (None, (t0, t1), asof.timestamp()))
            self.assertIn("could not be rebuilt", why)
            F.pass_at(Path("."), "NDX", cut, cfg)                                 # no saved snapshot: its first response
            self.assertEqual(seen["clock"], t0.timestamp())


class HeldExpiries(unittest.TestCase):
    """The app asks for a few of the later expiries on each pass and holds the others at the price of the pass that asked for them (since
    27 Dec 2026). Rebuilt alone, the 11:00 AM ET pass gave all of them its own price: NQ and ES were refused on 28 Dec 2026. Here the app's
    own provider makes a morning of made-up prices, saved as the app saves it."""
    DAY, OUT = date(2026, 12, 7), (0, 1, 3, 8, 9, 10, 11, 14, 15, 16, 17)      # days to the expiries: eight of them are later ones
    NAMES = {"NDX": 20000.0, "QQQ": 487.0}

    def served(self, clock, lost):
        """Tradier's answers at the made-up price of that minute; lost(minute, symbol, days out): one that never comes."""
        price = lambda sym: round(self.NAMES[sym] * (1 + 0.004 * math.sin(clock[0].minute / 3.0)), 2)
        ms = lambda: int(clock[0].timestamp() * 1000)

        def opener(req, timeout=None):
            path, _, q = req.full_url.partition("?")
            q = dict(x.split("=") for x in q.split("&"))
            if path.endswith("/quotes"):
                body = {"quotes": {"quote": [{"symbol": s, "last": price(s), "prevclose": price(s), "trade_date": ms()} for s in self.NAMES]}}
            elif path.endswith("/expirations"):
                body = {"expirations": {"date": [(self.DAY + timedelta(days=n)).isoformat() for n in self.OUT]}}
            else:
                n = (date.fromisoformat(q["expiration"]) - self.DAY).days
                if lost(clock[0].minute, q["symbol"], n):
                    raise ConnectionResetError("made up")
                body = {"options": {"option": [
                    {"symbol": c.symbol, "root_symbol": c.root, "option_type": "call" if c.option_type == OptionType.CALL else "put", "strike": c.strike,
                     "expiration_date": q["expiration"], "contract_size": 100, "bid": round(c.bid, 2), "ask": round(c.ask, 2),
                     "volume": 1, "open_interest": int(c.open_interest) * (3 if c.option_type == OptionType.CALL else 2), "bid_date": ms()}
                    for c in make_chain(q["symbol"], price(q["symbol"]), clock[0], (n,), 16).contracts]}}
            return io.BytesIO(json.dumps(body).encode())
        return opener

    def rebuilt(self, lost=lambda minute, sym, n: False, restart=0, call=here, at_once=1, late=0):
        """The study's own look, at 11:14, at a morning's passes from 10:48 to 11:01 AM ET. restart: the minute the app starts anew; at_once:
        chains asked for together; late: seconds the 10:57 pass starts late."""
        clean = {k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", "GEX_NO_LSE")}
        cfg = config.load(F.ROOT / "configs" / "free_nq.json").engine
        with mock.patch.dict(os.environ, clean, clear=True), tempfile.TemporaryDirectory() as tmp:
            raw, store, clock, p = Path(tmp) / "tradier_raw", SnapshotStore(str(Path(tmp) / "snapshots")), [None], None
            for t in (datetime(2026, 12, 7, 15, 48, 2, 250000, tzinfo=timezone.utc) + timedelta(minutes=i, seconds=late * (i == 9)) for i in range(14)):
                clock[0] = t
                if p is None or t.minute == restart:
                    p = tradier.TradierProvider(token="not-a-key", opener=self.served(clock, lost), clock=lambda: clock[0].timestamp(),
                                                limiter=NS(wait=lambda: None), raw=Kept(raw))
                    p.sleep, p.at_once = lambda s: None, at_once
                p.raw.at = t + timedelta(milliseconds=482)          # its first answer is saved half a second after the pass took its clock
                try:
                    snap = normalize(p.fetch_snapshot("NDX", cfg.max_dte, cfg.include_0dte))
                except tradier.ProviderUnavailable:
                    continue                                        # no levels, no snapshot
                net = engine.compute(snap, cfg, t).totals["net"] if t.minute == 58 else 0.0        # the others only lend their time
                store.save("NQ-TRADIER", {"asof": t.isoformat(), "chain": "tradier", "net": net})
            c = F.FlowStudy(Path(tmp), store.root, lambda: {}, clock=lambda: datetime(2026, 12, 7, 16, 14, tzinfo=timezone.utc))
            c.call = call
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network in a rebuild")):
                self.assertEqual(c.run_once(flow_part=False), ["pass/2026-12-07_NQ.json", "pass/2026-12-07_ES.json"], c.error)
            got = json.loads((c.dir / "pass" / "2026-12-07_NQ.json").read_text(encoding="utf-8"))
        self.assertIsNone(got["why"])
        self.assertEqual((got["asof"], got["net"]), ("2026-12-07T15:58:02.250000+00:00", got["saved_net"]))         # not one bit off
        return {r[0].partition("2612")[0] for r in got["rows"]}

    def test_a_pass_is_rebuilt_with_what_it_held_from_the_passes_before_it(self):
        self.assertEqual(self.rebuilt(call=once), {"NDXP", "QQQ"})                 # in a process of its own, as in the app

    def test_an_expiry_left_unanswered_stays_as_it_was_held(self):
        """Last answered at 10:51 (NDX) and 10:49 AM (QQQ): at 10:58 the app has asked again in vain, and holds those batches and their price."""
        self.rebuilt(lost=lambda minute, sym, n: minute in range(52, 60) and (sym, n) in (("NDX", 14), ("QQQ", 9)))

    def test_an_etf_left_unanswered_is_left_out(self):
        self.assertEqual(self.rebuilt(lost=lambda minute, sym, n: minute == 58 and (sym, n) == ("QQQ", 0)), {"NDXP"})

    def test_a_pass_that_lost_a_near_expiry_lends_nothing(self):
        """Later ones, asked for together with it, were answered and saved at 10:57, but the pass failed on tomorrow's: the app kept none."""
        later = threading.Event()

        def lost(minute, sym, n):
            if (minute, sym) != (57, "NDX") or n not in (1, 8, 9, 10, 11, 14, 15, 16, 17):
                return False
            return later.wait(10) if n == 1 else later.set()       # not before a later one is on its way
        self.rebuilt(lost, at_once=11, late=30)
        self.assertTrue(later.is_set())

    def test_an_app_started_minutes_before_holds_only_its_own(self):
        self.rebuilt(restart=56)


class Days(unittest.TestCase):
    def test_a_refused_day_names_the_cause_and_old_days_are_final(self):
        with tempfile.TemporaryDirectory() as tmp:
            for u in ("NDX", "SPX"):
                (Path(tmp) / "tradier_raw" / u / "20261209").mkdir(parents=True)
            why = "Tradier refused the key that day, so no chain was saved"
            st = {"days": {"2026-12-09": {"status": "no chain", "settled": True, "want": {}, "why": why},
                           "2026-12-10": {"status": "no chain", "want": {}}}}           # never settled
            c = F.FlowStudy(Path(tmp), Path(tmp), lambda: st, clock=lambda: datetime(2026, 12, 19, 3, 0, tzinfo=timezone.utc))
            c.run_once()
            self.assertEqual(json.loads((Path(tmp) / "flow" / "v2" / "2026-12-09_NQ.json").read_text())["why"], why)
            self.assertTrue(c.final(date(2026, 12, 10)))         # out of Tradier's 5-day window: nothing can change
            self.assertNotIn("2026-12-10", c.payload()["waiting_for_tape"])   # 14-18 Dec still wait: in the window
            self.assertFalse(F.FlowStudy(Path(tmp), Path(tmp), lambda: st,
                                         clock=lambda: datetime(2026, 12, 11, 3, 0, tzinfo=timezone.utc)).final(date(2026, 12, 10)))

    def test_rows_written_before_the_rule_are_served_with_the_cause(self):
        """8-10 Dec 2026 were written before #254 and said "no complete calculation pass..."; files are written once,
        so the cause is applied where the rows are served."""
        why = "Tradier refused the key that day, so no chain was saved"
        st = {"days": {"2026-12-08": {"status": "no chain", "why": why}, "2026-12-07": {"status": "done"}}}
        with tempfile.TemporaryDirectory() as tmp:
            c = F.FlowStudy(Path(tmp), Path(tmp), lambda: st, clock=lambda: datetime(2026, 12, 19, 3, 0, tzinfo=timezone.utc))
            c.results.mkdir(parents=True)
            old = "no complete calculation pass was saved between 10:55 and 11:00 AM ET"
            for d in ("2026-12-08", "2026-12-07"):
                (c.results / f"{d}_NQ.json").write_text(json.dumps({"session": d, "market": "NQ", "qualifies": False, "why": old}))
            got = {r["session"]: r["why"] for r in c.payload()["sessions"]}
            self.assertEqual(got, {"2026-12-08": why, "2026-12-07": old})
            self.assertEqual(json.loads((c.results / "2026-12-08_NQ.json").read_text())["why"], old)     # the file is untouched
        self.assertIsNone(F.cause({"session": "2026-12-08", "qualifies": True, "why": None}, st))
