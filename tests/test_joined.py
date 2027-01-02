"""The Alpha Ledger's join (trackrecord/joined.py): one plan per session, picked by a fixed rule that never looks at the
result; live and rebuilt counted apart; nothing written; Tradier data only where this PC asks for it. Synthetic data.
The real folders are recounted by tools/verify_alpha.py."""
import json
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

from gexsys import marketcal
from trackrecord import joined as J
from trackrecord.component import TrackRecordComponent
from trackrecord.score import grade

NOW = datetime(2026, 12, 9, 23, 0, tzinfo=timezone.utc)
PASTE = "GEX1;fv=6;mkt=NQ;zg=25900.00;cw=26300.00;pw=25600.00;ag=26000.00;R=C26300.00:9.1,C26400.00:5.0,P25600.00:8.0,P25500.00:2.0"


def ses(day, market="NQ", close=26050.0, frozen="15:00", status="graded", **plan):
    p = {"session": day, "market": market, "underlying": "NDX", "asof": f"{day}T14:00:00+00:00", "frozen_at": f"{day}T{frozen}:00+00:00",
         "ref": 26000.0, "em": 300.0, "regime": "POSITIVE", "zg": 25900.0, "cw": 26300.0, "pw": 25600.0, "ag": 26000.0, "bias": "Bullish", **plan}
    bar = {"open": 26010.0, "high": max(26100.0, close), "low": min(25950.0, close), "close": close, "source": "Yahoo daily"}
    return {"session": day, "market": market, "status": status, "plan": p, "outcome": grade(p, bar) if status == "graded" else None,
            "graded_at": f"{day}T21:30:00+00:00" if status == "graded" else None}


def missed(day, why="PC off", market="NQ"):
    return {"session": day, "market": market, "status": "missed", "plan": None, "outcome": None, "why": why}


class Pick(unittest.TestCase):
    def pick(self, **recs):
        return {(r["session"], r["market"]): (r["source"], r["rebuilt"]) for r in J.choose(recs)}

    def test_the_order_is_full_chain_then_tradier_then_the_estimate(self):
        d = "2026-12-08"
        self.assertEqual(self.pick(occ=[ses(d)], tradier=[ses(d)], cboe=[ses(d)]), {(d, "NQ"): ("cboe", False)})
        self.assertEqual(self.pick(occ=[ses(d)], tradier=[ses(d)], cboe=[missed(d)]), {(d, "NQ"): ("tradier", False)})
        self.assertEqual(self.pick(occ=[ses(d)], tradier=[missed(d)]), {(d, "NQ"): ("occ", False)})

    def test_a_live_plan_beats_a_rebuilt_one_from_a_better_chain(self):
        d = "2026-12-08"                                       # 11:00 AM ET is 16:00 UTC: frozen after it is rebuilt
        self.assertEqual(self.pick(tradier=[ses(d, frozen="16:01")], occ=[ses(d)]), {(d, "NQ"): ("occ", False)})
        self.assertEqual(self.pick(tradier=[ses(d, frozen="16:00")], occ=[ses(d)]), {(d, "NQ"): ("tradier", False)})
        self.assertEqual(self.pick(tradier=[ses(d, frozen="16:01")], occ=[ses(d, rebuilt={"late": True})]), {(d, "NQ"): ("tradier", True)})
        seal = {"uploaded_at": f"{d}T14:22:00+00:00"}          # GitHub had the cloud capture before the open
        self.assertEqual(self.pick(tradier=[ses(d, frozen="22:00", cloud_seal=seal)], occ=[ses(d)]), {(d, "NQ"): ("tradier", False)})

    def test_the_result_never_decides(self):
        d = "2026-12-08"
        for good, poor in ((26050.0, 27000.0), (27000.0, 26050.0)):
            self.assertEqual(self.pick(tradier=[ses(d, close=good)], occ=[ses(d, close=poor)]), {(d, "NQ"): ("tradier", False)})

    def test_each_market_on_its_own_and_a_gap_keeps_the_newest_reason(self):
        d = "2026-12-08"
        got = J.choose({"tradier": [ses(d), missed(d, "PC off", "ES")], "occ": [ses(d, "ES")], "cboe": [missed("2026-11-23", "blocked")]})
        self.assertEqual([(r["session"], r["market"], r["source"]) for r in got], [(d, "NQ", "tradier"), (d, "ES", "occ"), ("2026-11-23", "NQ", None)])
        gap = J.choose({"cboe": [missed("2026-11-24", "blocked")], "occ": [missed("2026-11-24", "not started")]})[0]
        self.assertEqual((gap["status"], gap["why"], gap["plan"]), ("missed", "not started", None))


class Files(unittest.TestCase):
    def test_only_the_picked_records_files_and_never_a_session_twice(self):
        b = lambda x: json.dumps(x).encode()
        d = "2026-12-08"
        recs = {"tradier": {f"sessions/{d}_NQ.json": b(ses(d)), f"minutes/{d}_NQ.json": b"T", f"pastes/{d}_NQ.txt": b"T"},
                "occ": {f"sessions/{d}_NQ.json": b(ses(d)), f"minutes/{d}_NQ.json": b"O", "sessions/2026-11-25_NQ.json": b(ses("2026-11-25"))}}
        out, picked = J.join_files(recs)
        self.assertEqual(picked, {(d, "NQ"): "tradier", ("2026-11-25", "NQ"): "occ"})
        self.assertEqual(out[f"minutes/{d}_NQ.json"], b"T")
        self.assertEqual(sorted(out), ["history.csv", f"minutes/{d}_NQ.json", f"pastes/{d}_NQ.txt", "sessions/2026-11-25_NQ.json", f"sessions/{d}_NQ.json"])
        self.assertEqual(out["history.csv"].decode().splitlines(), ["session,market,status,note", "2026-11-25,NQ,graded,", f"{d},NQ,graded,"])


class Levels(unittest.TestCase):
    def test_the_listed_strikes_are_the_first_expiry_s_as_the_indicator_draws_them(self):
        two = PASTE + ";R0=C26150.00:6.0,C26200.00:4.0,P25800.00:7.0"
        self.assertEqual(J.day_levels({}, two)[4:], [("C1", 26150.0), ("C2", 26200.0), ("P1", 25800.0)])
        day = J.weeks.day_entry("bt=20261208;" + two.split(";", 1)[1]).split(":")
        self.assertEqual(day[5:], ["26150.00/26200.00", "25800.00"])      # the week's paste carries the same strikes
        self.assertEqual(J.day_levels({}, PASTE)[4], ("C1", 26300.0))     # an older paste without R0


class Ledger(unittest.TestCase):
    def ledger(self, tmp, **recs):
        close = lambda d: datetime.combine(d, marketcal.rth_close(d), marketcal.NY)
        out = []
        for src, ss in recs.items():
            folder = Path(tmp) / src
            (folder / "sessions").mkdir(parents=True)
            for s in ss:
                (folder / "sessions" / f"{s['session']}_{s['market']}.json").write_text(json.dumps(s), encoding="utf-8")
            c = TrackRecordComponent(lambda d: {}, is_trading_day=marketcal.is_trading_day, session_close=close,
                                     store_dir=folder, clock=lambda: NOW)
            c.backtest = lambda: {}
            if src == "tradier":
                c.paired = lambda ss: {"n": 0}
            out.append((src, c))
        return J.AlphaLedger(out, close, clock=lambda: NOW)

    def test_live_and_rebuilt_are_counted_apart(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = self.ledger(tmp, cboe=[ses("2026-11-18")], tradier=[ses("2026-12-08", close=27000.0), ses("2026-12-09", status="pending")],
                            occ=[ses("2026-12-08"), ses("2026-12-07", rebuilt={"late": True})])
            p = a.payload()
            self.assertEqual((p["stats"]["NQ"]["sessions"], p["stats"]["NQ"]["em_close"]["k"]), (2, 1))
            self.assertEqual((p["stats_rebuilt"]["ALL"]["sessions"], p["stats_rebuilt"]["ALL"]["em_close"]["k"]), (1, 1))
            by = {s["id"]: s for s in p["sources"]}
            self.assertEqual({k: v["ledger"]["ALL"] for k, v in by.items()}, {"cboe": {"live": 1, "rebuilt": 0}, "tradier": {"live": 1, "rebuilt": 0},
                                                                              "occ": {"live": 0, "rebuilt": 1}})
            self.assertEqual(by["occ"]["own"]["ALL"]["sessions"], 1)            # its own record keeps the day the ledger reads elsewhere
            self.assertEqual(p["started"], "2026-11-18")

    def test_todays_gap_waits_for_the_record_that_waits_for_its_inputs(self):
        """29 Dec 2026, 10:00 to 10:10 AM ET: "no plan" in the strip and amber on Data health, while the Tradier plan was on its way. As every day."""
        with tempfile.TemporaryDirectory() as tmp:
            a = self.ledger(tmp, cboe=[missed("2026-12-08", "stopped"), missed("2026-12-09", "stopped")], tradier=[ses("2026-12-07")])
            gaps = lambda: [(r["session"], r["why"]) for r in a.rows() if not r["source"]]
            self.assertEqual(gaps(), [("2026-12-09", "stopped"), ("2026-12-08", "stopped")])            # GitHub's copy: nothing waits there
            a.records["tradier"].defer = lambda d: True
            self.assertEqual(gaps(), [("2026-12-08", "stopped")])                                      # an older day is a gap whatever waits
            self.assertNotIn("2026-12-09", a.sources()[0]["note"])
            a.records["tradier"]._path(date(2026, 12, 9), "NQ").write_text(json.dumps(missed("2026-12-09", "no capture")), encoding="utf-8")
            self.assertEqual(gaps(), [("2026-12-09", "no capture"), ("2026-12-08", "stopped")])         # its word is the one that counts

    def test_todays_plan_is_picked_before_it_is_written_down_as_it_will_be_then(self):
        """29 Dec 2026: Quant went from the session before to the OCC estimate's plan of today and only then to the Tradier one."""
        with tempfile.TemporaryDirectory() as tmp:
            a = self.ledger(tmp, tradier=[ses("2026-12-07")], occ=[ses("2026-12-07"), ses("2026-12-08", status="pending", cw=27100.0)])
            rec, plan = a.records["tradier"], ses("2026-12-08", status="pending")
            rec.coming = lambda: [dict(plan, coming=True)]
            pick = lambda **kw: [(r["session"], r["source"], r["rebuilt"], bool(r.get("coming"))) for r in a.rows(**kw)]
            before = ("2026-12-07", "tradier", False, False)
            self.assertEqual(pick(), [("2026-12-08", "occ", False, False), before], "the graded record holds what is written down")
            self.assertEqual(pick(today=True), [("2026-12-08", "tradier", False, True), before])
            rec._path(date(2026, 12, 8), "NQ").write_text(json.dumps(plan), encoding="utf-8")             # written down after it was asked for: there once
            self.assertEqual(pick(today=True), [("2026-12-08", "tradier", False, False), before])

    def test_the_records_are_never_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = self.ledger(tmp, cboe=[ses("2026-11-18")], occ=[ses("2026-12-08")])
            before = {f: f.read_bytes() for f in Path(tmp).rglob("*.json")}
            a.payload(), a.pastes_payload(), a.sources()
            self.assertEqual({f: f.read_bytes() for f in Path(tmp).rglob("*.json")}, before)

    def test_a_day_has_its_levels_in_futures_and_their_first_touch(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = self.ledger(tmp, tradier=[ses("2026-12-08")])
            t = Path(tmp) / "tradier"
            (t / "pastes").mkdir()
            (t / "pastes" / "2026-12-08_NQ.txt").write_text(PASTE, encoding="utf-8")
            one = a.pastes_payload()["pastes"][0]
            self.assertEqual([(x["name"], x["price"], x["touch"]) for x in one["levels"]][:2], [("ZG", None, None), ("CW", None, None)])   # no bars yet
            self.assertEqual([x["name"] for x in one["levels"]], ["ZG", "CW", "PW", "AG", "C1", "C2", "P1", "P2"])
            from tools import verify_alpha                                        # its recount names them the same (24 Dec 2026: "Ab1")
            self.assertEqual([n for n, _ in verify_alpha.my_levels(PASTE)], [x["name"] for x in one["levels"]])
            # open 26,010 x 1.01 = 26,270.10; the call wall 26,300 x 1.01 = 26,563 is reached at 9:32 and price then falls back
            bars = [[i, 26280.0, 26260.0, 26270.0] for i in range(2)] + [[2, 26565.0, 26500.0, 26560.0]] + [[i, 26450.0, 26400.0, 26410.0] for i in range(3, 390)]
            (t / "minutes").mkdir()
            (t / "minutes" / "2026-12-08_NQ.json").write_text(json.dumps({"session": "2026-12-08", "market": "NQ", "underlying": "NDX", "index_open": 26010.0,
                                                                          "ratio": 1.01, "em": 300.0, "close_min": 390, "bars": bars}), encoding="utf-8")
            one = a.pastes_payload()["pastes"][0]
            lv = {x["name"]: x for x in one["levels"]}
            self.assertEqual((lv["CW"]["price"], lv["CW"]["touch"]["at"], lv["CW"]["touch"]["out"]["15"]), (26563.0, 2, "bounce"))
            self.assertEqual(lv["PW"]["touch"], {"at": None, "out": {}})
            self.assertEqual((one["open"], one["open_index"], one["source"], one["rebuilt"]), (26270.0, 26010.0, "tradier", False))

    def test_a_plan_with_its_ratio_is_read_at_it(self):
        """22 Dec 2026: the index's opening print put NQ's levels 63 points above the Cockpit's plan. A plan frozen with its ratio is
        priced and touched at it, its open is the futures' first trade, and the saved minutes are left as they are."""
        with tempfile.TemporaryDirectory() as tmp:
            a = self.ledger(tmp, tradier=[ses("2026-12-29", ratio=1.008)])
            t = Path(tmp) / "tradier"
            (t / "pastes").mkdir()
            (t / "pastes" / "2026-12-29_NQ.txt").write_text(PASTE, encoding="utf-8")
            one = a.pastes_payload()["pastes"][0]                                 # before the minutes: the prices are there already
            self.assertEqual([(x["name"], x["price"], x["touch"]) for x in one["levels"]][1], ("CW", 26510.5, None))        # 26,300 x 1.008 = 26,510.4
            self.assertEqual((one["ratio_of"], one["open"], one["open_index"]), ("plan", None, None))
            # the futures open at 26,270 against a print of 26,010 (1.01): at 1.008 that is 26,061.51. Price reaches 26,511 at 9:32,
            # the plan's call wall, and never the 26,563 the print's ratio made of it
            bars = [[i, 26280.0, 26260.0, 26270.0] for i in range(2)] + [[2, 26511.0, 26480.0, 26500.0]] + [[i, 26450.0, 26400.0, 26410.0] for i in range(3, 390)]
            (t / "minutes").mkdir()
            f = t / "minutes" / "2026-12-29_NQ.json"
            f.write_text(json.dumps({"session": "2026-12-29", "market": "NQ", "underlying": "NDX", "index_open": 26010.0, "ratio": 1.009996,
                                     "em": 300.0, "close_min": 390, "bars": bars}), encoding="utf-8")
            saved = f.read_bytes()
            one = a.pastes_payload()["pastes"][0]
            lv = {x["name"]: x for x in one["levels"]}
            self.assertEqual((lv["CW"]["price"], lv["CW"]["touch"]["at"]), (26510.5, 2))
            self.assertEqual((one["ratio"], one["open"], one["open_index"]), (1.008, 26270.0, 26061.51))
            self.assertEqual(f.read_bytes(), saved)
            from tools import verify_alpha
            rec = verify_alpha.my_scale(json.loads(saved), {"ratio": 1.008})       # the recount's own code says the same
            self.assertEqual((verify_alpha.my_touch(rec, 26300.0)[0], round(rec["index_open"], 2)), (2, 26061.51))
            self.assertIs(J.reactions.at_plan_ratio(rec, {"em": 300.0}), rec)       # an older plan: the record as saved

    def test_the_recount_measures_the_days_range_from_the_last_close_as_the_grade_does(self):
        # 31 Dec 2026: the check was red because it still measured from the plan's 9:20 price (made-up prices)
        from tools import verify_alpha
        from trackrecord import score
        bar = {"open": 99.0, "high": 102.0, "low": 98.5, "close": 101.5, "source": "x"}
        for more, inside in (({"em_anchor": 100.0}, 1), ({}, 0)):
            plan = {"ref": 98.0, "em": 2.0, "underlying": "NDX", **more}
            s = {("2026-12-29", "NQ"): {"tradier": {"status": "graded", "plan": plan, "outcome": dict(bar)}}}
            self.assertEqual(verify_alpha.my_counts(s, {("2026-12-29", "NQ"): ("tradier", False)}, "NQ", False)["in"], inside)
            self.assertEqual(score.grade(plan, bar)["em_close"], bool(inside))

    def test_the_slow_counts_are_ready_before_the_page_asks(self):
        """24 Dec 2026: the first look at the Alpha Ledger after a restart took 5 s, the reaction counts built from cold."""
        with tempfile.TemporaryDirectory() as tmp:
            a = self.ledger(tmp, tradier=[ses("2026-12-08")])
            (Path(tmp) / "tradier" / "minutes").mkdir()
            (Path(tmp) / "tradier" / "minutes" / "2026-12-08_NQ.json").write_text(json.dumps({
                "session": "2026-12-08", "market": "NQ", "underlying": "NDX", "index_open": 26010.0, "ratio": 1.01, "em": 300.0,
                "close_min": 390, "bars": [[i, 26280.0, 26260.0, 26270.0] for i in range(390)]}), encoding="utf-8")
            a.warm()
            with mock.patch.object(J.reactions, "summarize", side_effect=AssertionError("built again")):
                self.assertIsNotNone(a.payload()["reactions"])
            a._kept.clear()
            with mock.patch.object(a, "rows", side_effect=OSError("disk")), self.assertLogs("trackrecord.joined", "ERROR"):
                a.warm()                                                       # a failure is logged, the loop goes on

    def test_health_names_what_is_late(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = self.ledger(tmp, tradier=[ses("2026-12-07"), ses("2026-12-08", status="pending")])
            row = a.sources()[0]
            self.assertIn("1 session(s) past the close still waiting", row["error"])
            self.assertEqual(row["last_ok"], "2026-12-07T21:30:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            row = self.ledger(tmp, cboe=[ses("2026-11-20"), missed("2026-12-08")], tradier=[ses("2026-12-08")]).sources()[0]
            self.assertEqual((row["error"], row["note"]), (None, None))          # another record has the plan: nothing is missing
            self.assertIn("2 graded through 2026-12-08: 1 Cboe full chain, 1 Tradier chain", row["detail"])


class Tick(unittest.TestCase):
    def test_nearest_quarter_half_up(self):
        self.assertEqual([J.on_tick(x) for x in (100.0, 100.12, 100.125, 100.37, 100.38)], [100.0, 100.0, 100.25, 100.25, 100.5])


if __name__ == "__main__":
    unittest.main()
