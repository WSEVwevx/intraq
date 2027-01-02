"""Session context: watched levels, steady changes, the open's levels, the sessions' before and reaction stats."""
import json
import random
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from gexsys import session
from gexsys.export import add_tokens, parse_payload
from gexsys.marketcal import NY
from gexsys.service import MarketWorker
from gexsys.storage import SnapshotStore


def snap(t, c1=100.0, p1=90.0, regime="POSITIVE", zg=95.0, etf_share=0.6):
    rk = {"call": [{"price": c1}, {"price": c1 + 5}], "put": [{"price": p1}], "abs": [{"price": c1}]}
    return {"asof": t.isoformat(), "regime": regime, "zero_gamma": {"price": zg}, "call_wall": {"price": 110.0},
            "put_wall": {"price": 80.0}, "em_daily": 12.0,
            "extras": {"expected_move": {"daily_points": 12.0}, "nearest": {"ranked": rk, "ranked_etf": {"call": [{"price": 1.0}]}, "etf_share": etf_share,
                                   "zero_gamma": {"price": 96.0}}}}


T0 = datetime(2026, 10, 27, 9, 0, tzinfo=NY)          # a Tuesday


class TestSession(unittest.TestCase):
    def test_prior_levels_take_each_sessions_close(self):
        import tempfile
        from pathlib import Path
        from gexsys.storage import SnapshotStore
        with tempfile.TemporaryDirectory() as tmp:
            st = SnapshotStore(tmp)
            mon, tue = datetime(2026, 10, 26, tzinfo=NY), datetime(2026, 10, 27, tzinfo=NY)
            for day, zg in ((mon, 95.0), (tue, 97.0)):
                st.save("NQ-OCC", dict(snap(day.replace(hour=11), zg=zg - 1), status="OK"))
                st.save("NQ-OCC", dict(snap(day.replace(hour=16, minute=10), zg=zg), status="OK"))      # the session's last
                st.save("NQ-OCC", dict(snap(day.replace(hour=19), zg=zg + 5), status="OK"))             # evening: not the close
            folder = Path(tmp) / "NQ-OCC"
            # Tuesday 12:00: only Monday has closed
            pr = session.prior_levels(folder, tue.replace(hour=12))
            self.assertEqual([(d.isoformat(), lv["ZG"]) for d, lv in pr], [("2026-10-26", 95.0)])
            pr = session.prior_levels(folder, tue.replace(hour=20), n=5)                                 # newest first
            self.assertEqual([(d.isoformat(), lv["ZG"]) for d, lv in pr], [("2026-10-27", 97.0), ("2026-10-26", 95.0)])
            self.assertEqual(session.history_token(pr), "20261027:97.0:110.0:80.0,20261026:95.0:110.0:80.0")
            self.assertEqual(session.prior_levels(folder, tue.replace(hour=20), n=1), pr[:1])

    def test_a_close_priced_on_an_untimed_quote_is_not_the_close(self):
        # 21 Dec 2026: 14 s after the close Tradier's NDX, which carries no time, was far off, and the brief said
        # the walls had moved since. The evening's first reading on the official close is that session's close.
        import tempfile
        from pathlib import Path
        from gexsys.storage import SnapshotStore
        day = datetime(2026, 10, 26, tzinfo=NY)
        q = "quoted price (the market is closed and NDXP options do not trade now)"

        def save(st, at, zg, src=q, timed=False, chain="tradier"):
            st.save("NQ-T", dict(snap(at, zg=zg), status="OK", chain=chain, ref_time=at.isoformat() if timed else None,
                                 forward={"reference_source": src}))
        zgs = lambda st: [lv["ZG"] for _, lv in session.prior_levels(Path(st.root) / "NQ-T", day + timedelta(hours=36), n=1)]
        with tempfile.TemporaryDirectory() as tmp:
            st = SnapshotStore(tmp)
            save(st, day.replace(hour=15, minute=59), 95.0, "NDXP 2026-10-27 parity forward")
            save(st, day.replace(hour=16, minute=0, second=14), 70.0)
            self.assertEqual(zgs(st), [95.0])                       # nothing better: the last reading before it
            save(st, day.replace(hour=17), 71.0)                    # still untimed
            save(st, day.replace(hour=17, minute=30), 88.0, "NQ futures 20,000.00 (5:22 PM ET) / the close's basis", True)
            self.assertEqual(zgs(st), [95.0])                       # an evening futures price is not the close either
            save(st, day.replace(hour=18), 94.0, timed=True)
            save(st, day.replace(hour=19), 93.0, timed=True)
            self.assertEqual(zgs(st), [94.0])                       # the first on the official close
        with tempfile.TemporaryDirectory() as tmp:
            st = SnapshotStore(tmp)                                 # a timed close, and the other chains: as before
            save(st, day.replace(hour=15, minute=59), 95.0, "NDXP 2026-10-27 parity forward")
            save(st, day.replace(hour=16, minute=5), 96.0, timed=True)
            self.assertEqual(zgs(st), [96.0])
            save(st, day.replace(hour=16, minute=10), 97.0, chain="occ+lse")
            self.assertEqual(zgs(st), [97.0])

    def test_only_the_snapshots_of_the_time_asked_for_are_opened(self):
        """26 Dec 2026: the days around it were read too, 1.3 s in the first seconds of every start for the catch-up alone."""
        import tempfile
        from pathlib import Path
        from unittest import mock
        from gexsys.storage import SnapshotStore
        with tempfile.TemporaryDirectory() as tmp:
            st, at = SnapshotStore(tmp), [T0 + timedelta(hours=h) for h in range(-40, 41, 4)]          # New York times, on both sides of UTC's midnight
            for t in at:
                st.save("NQ-T", dict(snap(t), status="OK"))
            folder = Path(tmp) / "NQ-T"
            (folder / f"{T0:%Y%m%d}" / "by hand.json").write_text("{}", encoding="utf-8")               # a name that is no time: opened, and nothing in it
            for since, until in ((at[3], at[7]), (at[3] + timedelta(seconds=1), at[7] - timedelta(seconds=1)), (at[5], None), (at[-1] + timedelta(days=3), None)):
                want = [t.isoformat() for t in at if since <= t and (until is None or t <= until)]
                with mock.patch.object(session.LIGHT, "get", wraps=session.LIGHT.get) as rd:
                    self.assertEqual([s["asof"] for s in session.summaries_since(folder, since, until)], want)
                self.assertLessEqual(rd.call_count, len(want) + 1)

    def test_key_levels_use_index_and_etf_together(self):
        # NDX stays in even when QQQ holds most of the expiry's gamma (it held 64% on 2026-11-18)
        lv = session.key_levels(snap(T0, etf_share=0.64))
        self.assertEqual((lv["C1"], lv["C2"], lv["P1"], lv["Ab1"], lv["flip"], lv["ZG"], lv["CW"]), (100.0, 105.0, 90.0, 100.0, 96.0, 95.0, 110.0))
        s = snap(T0)
        s["extras"]["nearest"]["ranked"] = None                                          # no index chain: the ETF alone
        self.assertEqual(session.key_levels(s)["C1"], 1.0)

    def test_changes_need_two_snapshots(self):
        s = [snap(T0), snap(T0 + timedelta(minutes=5), c1=104), snap(T0 + timedelta(minutes=10)),   # one-off flicker
             snap(T0 + timedelta(minutes=15), c1=120), snap(T0 + timedelta(minutes=20), c1=120, regime="NEGATIVE"),
             snap(T0 + timedelta(minutes=25), c1=120, regime="NEGATIVE")]
        ch = session.changes(s)
        self.assertEqual([(c["what"], c["frm"], c["to"]) for c in ch],
                         [("regime", "POSITIVE", "NEGATIVE"), ("C1", 100.0, 120), ("C2", 105.0, 125), ("Ab1", 100.0, 120)])

    def test_every_change_is_counted_not_the_newest_forty(self):
        # 23 Dec 2026, 1:42 PM ET: "40 changes since Tue 6:00 PM ET" with far more in the saved passes: the open's were cut off
        s = [snap(T0 + timedelta(minutes=5 * i), c1=100 + (i // 2)) for i in range(120)]
        self.assertEqual(len(session.changes(s)), 3 * 59)                                # C1, C2 and Ab1 each time

    def crossing(self, values, split=lambda i: True, every=5, **more):
        """Snapshots `every` minutes apart, an expected move of 12 points, zero gamma at these values, each with a split against the one before."""
        out = []
        for i, v in enumerate(values):
            s = snap(T0 + timedelta(minutes=every * i), zg=v)
            if i and split(i) and None not in (v, values[i - 1]):
                s["why"] = {"prev": out[-1]["asof"], "px": [200.0 + i, 201.0 + i], "levels": {"ZG": {
                    "kind": "crossing", "before": values[i - 1], "after": v, "oi": v - values[i - 1] - 0.5, "price": 0.0, "etf": 0.25, "chain": 0.0, "iv_time": 0.25}}}
            out.append({**s, **more})
        return out

    def test_zero_gamma_counts_from_a_quarter_of_the_expected_move_on(self):
        """28 Dec 2026, 6:30 AM ET: the new open interest moved NQ's zero gamma a long way, and What changed did not say a word.
        Its rule was the strikes', the same value twice, and no crossing ever has that."""
        got = lambda *v, **more: [(c["frm"], c["to"], c["t"][14:16], c.get("since", "")[14:16]) for c in session.changes(self.crossing(v, **more)) if c["what"] == "ZG"]
        self.assertEqual(got(95.0, 95.1, 98.2, 98.3), [(95.1, 98.2, "10", "")])            # 3 of 12 points: from the pass before to this one
        self.assertEqual(got(95.0, 95.1, 97.9, 97.9), [])                                  # 2.8 since the pass before, and 2.9 since the first
        self.assertEqual(got(95.0, 95.1, 98.2), [])                                        # the next reading is still to come
        self.assertEqual(got(95.0, 95.1, 98.2, 95.2, 95.0), [])                            # one odd reading
        self.assertEqual(got(95.0, 95.1, 98.2, 91.8, 91.7), [(95.1, 91.8, "15", "05")])    # and no place to come from
        self.assertEqual(got(95.0, 94.8, 96.0, 97.0, 98.1, 98.0), [(94.8, 98.1, "20", "05")])   # in small steps, since when
        self.assertEqual(got(95.0, 98.0, 101.5, 101.6, 98.4, 98.3), [(101.6, 98.4, "20", ""), (98.0, 101.5, "10", ""), (95.0, 98.0, "05", "")])     # each once, newest first
        self.assertEqual(got(95.0, None, 99.0, 99.1), [(95.0, 99.0, "10", "00")])          # a reading without a crossing
        self.assertEqual(got(95.0, 95.1, 98.2, 98.3, em_daily=None), [])                   # nothing to judge it by
        self.assertEqual(got(95.0, 95.1, 98.2, 98.3, em_daily=13.0), [])

    def test_a_crossing_has_to_hold_for_five_minutes(self):
        """28 Dec 2026, the recount: with two readings in a row enough, ES's flip was listed again and again on 24 Dec, most of them undone minutes later."""
        got = lambda *v: [(c["frm"], c["to"], c["t"][14:16]) for c in session.changes(self.crossing(v, every=1)) if c["what"] == "ZG"]
        self.assertEqual(got(95.0, 95.1, 98.2, 98.3, 98.2, 98.4, 98.3), [])                # 4 minutes so far
        self.assertEqual(got(95.0, 95.1, 98.2, 98.3, 98.2, 98.4, 98.3, 98.2), [(95.1, 98.2, "02")])      # 5: listed at the minute it moved
        self.assertEqual(got(95.0, 95.1, 98.2, 98.3, 98.2, 97.0, 98.3, 98.2, 98.4), [])    # nearly back in between
        self.assertEqual(got(95.0, 95.1, 98.2, 98.3, 98.2, 98.4, 95.2, 95.0, 95.1, 95.0, 95.1, 95.0, 95.1), [])
        early = self.crossing([95.0, 95.1, 98.2, 98.3, 98.2, 98.4, 98.3, 98.2], every=1)
        early[7]["asof"] = (T0 + timedelta(minutes=7, milliseconds=-40)).isoformat()       # a calculation a little early counts as five minutes too
        self.assertEqual([c["frm"] for c in session.changes(early) if c["what"] == "ZG"], [95.1])
        n = [snap(T0 + timedelta(minutes=m), zg=v) for m, v in ((0, 95.0), (30, 98.5), (60, 98.4))]      # every half hour at night: the next one
        self.assertEqual([(c["frm"], c["to"], c["t"][14:16]) for c in session.changes(n) if c["what"] == "ZG"], [(95.0, 98.5, "30")])

    def test_the_reason_of_a_crossings_move_is_all_its_steps_together(self):
        why = lambda *v, **k: [c.get("why") for c in session.changes(self.crossing(v, **k)) if c["what"] == "ZG"]
        one, = why(95.0, 95.1, 98.2, 98.3)
        self.assertEqual({k: round(v, 9) if isinstance(v, float) else v for k, v in one.items()},
                         {"kind": "crossing", "before": 95.1, "after": 98.2, "px": [202.0, 203.0], "oi": 2.6, "price": 0.0, "etf": 0.25, "chain": 0.0, "iv_time": 0.25})
        all_, = why(95.0, 94.8, 96.0, 97.0, 98.1, 98.0)                                    # three steps
        self.assertAlmostEqual(sum(all_[k] for k in ("oi", "price", "etf", "chain", "iv_time")), 98.1 - 94.8)
        self.assertEqual((all_["etf"], all_["px"]), (0.75, [202.0, 205.0]))
        self.assertEqual(why(95.0, 94.8, 96.0, 97.0, 98.1, 98.0, split=lambda i: i != 3), [None])      # the app started again in between
        self.assertEqual(len([w for w in why(95.0, 95.1, 98.2, 98.3, split=lambda i: i == 2) if w]), 1)      # before the move it does not matter
        s = self.crossing([95.0, 94.8, 96.0, 97.0, 98.1, 98.0], split=lambda i: i != 3)    # the first expiry's end is the reason, whatever is missing
        s[4]["why"]["levels"]["ZG"] = {"kind": "expiry", "was": "2026-10-26", "now": "2026-10-27"}
        self.assertEqual(session.changes(s)[0]["why"], {"kind": "expiry", "was": "2026-10-26", "now": "2026-10-27", "px": [204.0, 205.0]})
        s = self.crossing([95.0, 95.1, 98.2, 98.3])
        s[2]["why"]["exp0"] = ["2026-10-26", "2026-10-27"]
        self.assertEqual(session.changes(s)[0]["why"]["exp0"], ["2026-10-26", "2026-10-27"])
        s[2]["why"]["levels"]["ZG"] = {"kind": "expiry", "was": "2026-10-26", "now": "2026-10-27"}      # the flip after the close: another expiry's
        self.assertEqual(session.changes(s)[0]["why"], {"kind": "expiry", "was": "2026-10-26", "now": "2026-10-27", "px": [202.0, 203.0]})

    def test_a_crossing_not_long_at_a_new_place_is_named_as_unconfirmed(self):
        got = lambda *v, **k: [(c["what"], c["frm"], c["to"]) for c in session.unconfirmed(self.crossing(v, **k))]
        self.assertEqual(got(95.0, 95.1, 98.2, 98.3, 98.6, every=1), [("ZG", 95.1, 98.6)])     # from where, to where it stands now
        self.assertEqual(got(95.0, 95.1, 98.2), [("ZG", 95.1, 98.2)])
        self.assertEqual(got(95.0, 95.1, 97.9), [])
        self.assertEqual(got(95.0, 95.1, 98.2, 98.4), [])                                  # confirmed: changes() has it
        self.assertEqual(got(95.0, 95.1, 98.2, 95.0), [])                                  # back again

    def test_a_step_by_the_etf_ratio_alone(self):
        part = lambda b, a, etf: {"before": b, "after": a, "etf": etf, "oi": 0.0, "price": 0.0, "chain": 0.0, "iv_time": a - b - etf}
        c = lambda frm, to, new, old: {"what": "PW", "frm": frm, "to": to, "why": {"kind": "strike", "new": new, "old": old}}
        # the put wall's gamma goes one strike up with the QQQ ratio (seen on 23 Dec 2026; round example amounts)
        self.assertTrue(session.ratio_step(c(20000.0, 20010.0, part(-1e6, -401e6, -395e6), part(-430e6, -30e6, 405e6))))
        self.assertFalse(session.ratio_step(c(19900.0, 20010.0, part(-1e6, -401e6, -395e6), part(-430e6, -30e6, 405e6))))     # far
        self.assertFalse(session.ratio_step(c(20000.0, 20010.0, part(-200e6, -400e6, -120e6), part(-430e6, -30e6, 405e6))))    # other gamma
        self.assertFalse(session.ratio_step(c(20000.0, 20010.0, part(5.0, 5.0, 0.0), part(-430e6, -30e6, 405e6))))            # no change there
        self.assertFalse(session.ratio_step({"what": "PW", "frm": 20000.0, "to": 20010.0}))                                   # no split
        self.assertFalse(session.ratio_step({"what": "regime", "frm": "POSITIVE", "to": "NEGATIVE"}))
        self.assertFalse(session.ratio_step({"what": "ZG", "frm": 1.0, "to": 1.0, "why": {"kind": "crossing"}}))

    def test_a_level_read_once_is_named_as_unconfirmed(self):
        """23 Dec 2026: the Cockpit showed C2 at its new strike while What changed still ended at the old one."""
        s = [snap(T0), snap(T0 + timedelta(minutes=5)), snap(T0 + timedelta(minutes=10), c1=104, zg=97)]
        self.assertEqual(session.changes(s), [])
        got = session.unconfirmed(s)
        self.assertEqual([(c["what"], c["frm"], c["to"]) for c in got], [("C1", 100.0, 104), ("C2", 105.0, 109), ("Ab1", 100.0, 104)])
        self.assertEqual(got[0]["t"], s[-1]["asof"])
        s.append(snap(T0 + timedelta(minutes=15), c1=104))                  # read again: a change now, no longer unconfirmed
        self.assertEqual(session.unconfirmed(s), [])
        self.assertEqual({c["what"] for c in session.changes(s)}, {"C1", "C2", "Ab1"})
        s.append(snap(T0 + timedelta(minutes=20)))                          # and back once: measured from the steady 104
        self.assertEqual([(c["frm"], c["to"]) for c in session.unconfirmed(s) if c["what"] == "C1"], [(104, 100.0)])
        self.assertEqual(session.unconfirmed([]), [])
        self.assertEqual(session.unconfirmed(s[:1]), [])

    def test_open_levels_window(self):
        s = [snap(T0), snap(datetime(2026, 10, 27, 9, 33, tzinfo=NY), c1=101)]
        got = session.open_levels(s, datetime(2026, 10, 27, 11, 0, tzinfo=NY))
        self.assertEqual((got["C1"], got["asof"]), (100, T0.isoformat()))       # the last one before 9:30, never the first after it
        self.assertIsNone(session.open_levels(s, datetime(2026, 10, 27, 9, 0, tzinfo=NY)))     # before the open
        self.assertIsNone(session.open_levels(s, datetime(2026, 10, 27, 18, 30, tzinfo=NY)))   # next session
        self.assertIsNone(session.open_levels(s[1:], datetime(2026, 10, 27, 11, 0, tzinfo=NY)))  # none saved before it
        old = snap(datetime(2026, 10, 26, 15, 59, tzinfo=NY))
        self.assertIsNone(session.open_levels([old], datetime(2026, 10, 27, 11, 0, tzinfo=NY)))  # the session before's, a day old

    def test_the_plan_is_the_one_the_alpha_ledger_grades(self):
        """24 Dec 2026: the Cockpit's plan came from 9:30:40 AM ET, the graded one from 9:20:25, and NQ's put wall was another
        strike in each. Both now read the same calculation, with the mapping frozen at the open."""
        import tempfile
        from types import SimpleNamespace
        from gexpro.context import pre_open
        from gexsys.storage import SnapshotStore
        at = lambda h, m: datetime(2026, 10, 27, h, m, tzinfo=NY)
        cases = [(at(8, 0), 101.0, {}), (at(9, 20), 102.0, {"capture": "cloud"}), (at(9, 25), 103.0, {"chain": "occ+vix", "backup": True}), (at(9, 31), 104.0, {})]
        with tempfile.TemporaryDirectory() as tmp:
            st = SnapshotStore(tmp)
            for t, wall, more in cases:
                s = dict(snap(t), status="OK", chain="tradier", net=1.0, ref_price=100.0, call_wall={"price": wall}, futures_map={"factor": wall / 100, "offset": 0.0})
                st.save("NQ-TRADIER", dict(s, **more))
            w = SimpleNamespace(store=st, key="NQ-TRADIER", cfg=SimpleNamespace(market="NQ", source="NDX", method="ratio"))
            plan = pre_open(SimpleNamespace(workers={"NQ": w}), date(2026, 10, 27), chain="tradier")["NQ"]
            got = session.open_levels(session.summaries_since(st.root / "NQ-TRADIER", at(4, 0)), at(11, 0))
        self.assertEqual((plan["asof"], plan["cw"]), (at(9, 20).isoformat(), 102.0))       # not the stand-in's of 9:25
        self.assertEqual((got["asof"], got["CW"], got["ZG"]), (plan["asof"], plan["cw"], plan["zg"]))
        self.assertEqual(got["map"]["factor"], 1.04)                                        # the ratio of the open itself

    def test_open_and_changes_keep_their_own_futures_mapping(self):
        """The open's levels use the mapping saved at the open and each change the one saved with it, not the
        latest ratio: on 2026-11-19 the NQ open levels moved ~4 points between refreshes as the basis moved."""
        import tempfile
        from types import SimpleNamespace
        from gexsys.service import MarketWorker
        from gexsys.storage import SnapshotStore
        at = lambda h, m: datetime(2026, 10, 27, h, m, tzinfo=NY)
        with tempfile.TemporaryDirectory() as tmp:
            st = SnapshotStore(tmp)
            for t, c1, fm in ((at(9, 20), 100.0, {"factor": 1.0}), (at(9, 33), 100.0, {"factor": 1.01, "offset": 0.0}), (at(10, 0), 110.0, {"factor": 1.02, "offset": 2.0}),
                              (at(10, 5), 110.0, {"factor": 1.03, "offset": 0.0}), (at(10, 30), 120.0, None), (at(10, 35), 120.0, None)):
                st.save("NQ-OCC", dict(snap(t, c1=c1), status="OK", **({"futures_map": fm} if fm else {})))
            w = SimpleNamespace(store=st, key="NQ-OCC", _stats=lambda *a: {})
            r = {"summary": dict(snap(at(11, 0), c1=120.0), status="OK"), "mapped": {"mapping": {"factor": 1.05, "offset": 0.0}}}
            MarketWorker._add_session(w, r, at(11, 0))
            S = r["session"]
            self.assertEqual(S["open"]["C1"], 101.0)                                   # 100 x 1.01, frozen at the open
            self.assertNotIn("map", S["open"])
            c1 = [c for c in S["changes"] if c["what"] == "C1"]
            self.assertEqual([(c["frm"], c["to"]) for c in c1], [(115.5, 126.0), (104.0, 114.25)])  # no saved map: 1.05 now
            self.assertTrue(all("map" not in c for c in S["changes"]))
            self.assertEqual(S["levels"]["C1"], 126.0)                                 # the live levels: today's mapping
            r2 = {"summary": dict(snap(at(11, 0), c1=120.0), status="OK"), "mapped": None}      # no mapping now: index prices
            MarketWorker._add_session(w, r2, at(11, 0))
            self.assertEqual(r2["session"]["open"]["C1"], 100.0)

    def test_a_failed_retry_after_the_close_is_not_news(self):
        """In the daily break the delayed quotes are frozen at the close: if the shown result has them, a failed
        retry (a source refusing this PC, as on 2026-11-19 at 17:30) is not worth a banner. Before it has them, it is."""
        from gexsys.service import holds_latest
        at = lambda d, h, m: datetime(2026, 11, d, h, m, tzinfo=NY)
        close = {"ref_time": at(19, 16, 14).isoformat()}                     # Thu: the 16:15 quotes, after the close
        self.assertTrue(holds_latest(close, at(19, 17, 30)))                 # daily break
        self.assertTrue(holds_latest(close, at(20, 3, 0)))                   # overnight Globex, before Friday's open
        self.assertFalse(holds_latest(close, at(20, 10, 0)))                 # Friday's cash session: newer quotes exist
        self.assertFalse(holds_latest({"ref_time": at(19, 15, 50).isoformat()}, at(19, 16, 5)))   # the close not yet in
        self.assertTrue(holds_latest({"ref_time": at(20, 16, 14).isoformat()}, at(22, 12, 0)))    # Sunday: Friday's close
        self.assertFalse(holds_latest({}, at(19, 17, 30)))                   # no time: never assume it is current

    def test_session_start(self):
        self.assertEqual(session.session_start(datetime(2026, 10, 27, 10, 0, tzinfo=NY)), datetime(2026, 10, 26, 18, 0, tzinfo=NY))
        self.assertEqual(session.session_start(datetime(2026, 10, 27, 19, 0, tzinfo=NY)), datetime(2026, 10, 27, 18, 0, tzinfo=NY))

    def test_reaction_stats_hold_and_break(self):
        t = T0.timestamp()
        bar = lambda i, h, lo, c: [int(t + 300 * i), c, h, lo, c]
        # C1 at 100: price rises into it, rejects to 96 (held, bounce 4); later breaks through and closes 101
        candles = [bar(0, 98, 97, 97.5), bar(1, 100.01, 98, 99), *[bar(2 + k, 99, 96, 96.5) for k in range(12)],
                   bar(14, 98, 97, 97.5), bar(15, 98, 97, 97.5), bar(16, 98, 97, 97.5), bar(17, 98, 97, 97.5), bar(18, 98, 97, 97.5),
                   bar(19, 98, 97, 97.5), bar(20, 100.02, 99, 99.5), *[bar(21 + k, 101.5, 100.5, 101) for k in range(12)]]
        st = session.reaction_stats([snap(T0 - timedelta(hours=1))], candles, 1.0)["C1"]
        self.assertEqual((st["n"], st["held"]), (2, 1))
        self.assertAlmostEqual(st["bounce"], 4.0)
        self.assertEqual(session.stats_token({"C1": st}), "C1:2:1:4.0")
        self.assertEqual(session.open_token({"C1": 100.0, "P1": 90.0}), "C1:100.00,P1:90.00")
        # the heatmap's candles carry volume since 8 Dec 2026 (VWAP): the same bars with it give the same stats
        # (the 5-value unpack raised on every refresh overnight on 8 Dec)
        st6 = session.reaction_stats([snap(T0 - timedelta(hours=1))], [b + [1000] for b in candles], 1.0)["C1"]
        self.assertEqual(st6, st)

    def test_reaction_stats_price_a_past_level_with_its_own_ratio(self):
        """23 Dec 2026: today's ratio priced every past level, 1% too high for the days before the 18 Dec roll."""
        t = T0.timestamp()
        candles = [[int(t + 300 * i), 98, h, 97, 97.5] for i, h in enumerate([98, 100.01] + [98] * 12)]
        s = dict(snap(T0 - timedelta(hours=1)), futures_map={"factor": 1.0, "offset": 0.0})
        self.assertEqual(session.reaction_stats([s], candles, 1.01)["C1"]["n"], 1)          # its own: 100 was touched
        self.assertNotIn("C1", session.reaction_stats([dict(s, futures_map=None)], candles, 1.01))   # none saved: now's, 101

    def test_the_counts_go_back_twelve_days_and_say_so(self):
        """Until 29 Dec 2026 they were made on the source's answer of five dates while Director said "in the last 12 days"."""
        now, t = T0 + timedelta(days=12), T0.timestamp()
        candles = [[int(t + 300 * i), 98, h, 97, 97.5, 1] for i, h in enumerate([98, 100.01] + [98] * 12)]
        with tempfile.TemporaryDirectory() as tmp:
            st, asked = SnapshotStore(tmp), []
            for s in (snap(T0 - timedelta(seconds=1), c1=98.0), snap(T0 + timedelta(seconds=200))):       # the first is a second too old
                st.save("NQ-T", s)
            w = SimpleNamespace(store=st, key="NQ-T", cfg=SimpleNamespace(market="NQ"), candles_fn=lambda m: asked.append(m) or candles)
            got = MarketWorker._stats(w, st.root / "NQ-T", now, 1.0, 0.0)
            self.assertEqual((got["at"], got["since"], got["stats"]["C1"]["n"]), (now.timestamp(), t + 300, 1))
            again = lambda at: MarketWorker._stats(w, st.root / "NQ-T", at, 1.0, 0.0)
            self.assertEqual(again(now + timedelta(minutes=59)), got)
            self.assertEqual(asked, ["NQ"])
            self.assertEqual(again(now + timedelta(minutes=61))["stats"], {})                             # no calculation left in the 12 days before
            file = st.root / "stats-NQ-T.json"
            file.write_text(json.dumps({"at": now.timestamp(), "stats": {"C1": {"n": 99, "held": 1, "bounce": 1.0}}}), encoding="utf-8")
            self.assertEqual(again(now), got)                                                             # an older version's file: made again
            self.assertEqual(json.loads(file.read_text(encoding="utf-8")), got)
            file.unlink()
            w.candles_fn = mock.Mock(side_effect=OSError("offline"))
            self.assertEqual(again(now), {})

    def test_a_level_in_another_contracts_prices_is_not_counted_on_these_candles(self):
        """Until 18 Dec 2026, 9:30 AM ET the levels stayed in December's prices, 1% under March's candles, which are the kept ones: the
        first count over 12 days (29 Dec) took touches at prices no level had."""
        dec, mar = datetime(2026, 12, 17, 10, 0, tzinfo=NY), datetime(2026, 12, 18, 9, 30, tzinfo=NY)
        said = {dec: {"factor": 1.0, "futures_ref_mode": "carry-model fair value for NQZ6 (r 4.00%, dividend 0.70%); market price differs by a few points"},
                mar: {"factor": 1.01, "futures_ref_mode": "measured NQ=F / ^NDX basis (15-minute median to Dec 18, 9:20 AM ET)"}}
        candles = [[int(t.timestamp()) + 300 * i, 99, h, 98, 98.5, 1] for t in (dec, mar) for i, h in enumerate([99, 99, 101.5] + [99] * 12)]
        with tempfile.TemporaryDirectory() as tmp:
            st = SnapshotStore(tmp)
            for t, m in said.items():
                st.save("NQ-T", dict(snap(t + timedelta(seconds=20)), futures_map=m))            # C1 at 100: 100 in December's prices, 101 in March's
            w = SimpleNamespace(store=st, key="NQ-T", cfg=SimpleNamespace(market="NQ"), candles_fn=lambda m: candles)
            got = MarketWorker._stats(w, st.root / "NQ-T", mar + timedelta(hours=3), 1.01, 0.0)
        self.assertEqual((got["stats"]["C1"]["n"], got["since"]), (1, mar.timestamp() + 300))

    def test_a_damaged_side_file_costs_the_counts_and_not_the_levels(self):
        """The counts are made inside the calculation of the levels: until 29 Dec 2026 what they raised ended it."""
        good = [[int(T0.timestamp() + 300 * i), 98, 98, 97, 97.5, 1] for i in range(20)]
        with tempfile.TemporaryDirectory() as tmp:
            st = SnapshotStore(tmp)
            st.save("NQ-T", snap(T0 - timedelta(seconds=1)))
            w = SimpleNamespace(store=st, key="NQ-T", cfg=SimpleNamespace(market="NQ"), candles_fn=lambda m: good)
            count = lambda: MarketWorker._stats(w, st.root / "NQ-T", T0 + timedelta(hours=3), 1.0, 0.0)
            for text in ("null", "[]", '"x"', '{"at": null, "since": 1}', '{"at": 12'):
                (st.root / "stats-NQ-T.json").write_text(text, encoding="utf-8")
                self.assertEqual(count()["since"], good[1][0], text)                             # made again
            for bad in ({"a": 1}, [*good[:3], None, *good[4:]], [[1], [2], [3]]):
                (st.root / "stats-NQ-T.json").unlink(missing_ok=True)
                w.candles_fn = lambda m: bad
                self.assertEqual(count(), {})


class TestEarlierPlans(unittest.TestCase):
    """The paste's HO: the 9:30 plan of each of the last few sessions, as the indicator's earlier 9:30 levels need it."""

    def store(self, tmp, rows):
        """rows: (time, C1 or None, more). C1 names the calculation; the other levels stand at a fixed distance from it."""
        st = SnapshotStore(tmp)
        for t, c1, more in rows:
            s = snap(t, c1=c1, p1=c1 - 20)
            s["call_wall"], s["put_wall"], near = {"price": c1 + 5}, {"price": c1 - 25.25}, s["extras"]["nearest"]
            near.update(zero_gamma={"price": c1 - 7.46}, label="0DTE", expiration=f"{t:%Y-%m-%d}")
            for x in (*near["ranked"]["call"], *near["ranked"]["put"], *near["ranked"]["abs"], *near["ranked_etf"]["call"]):
                x["share"] = 0.2
            s["extras"]["expected_move"]["anchor"] = c1
            st.save("NQ-T", dict(s, status="OK", net=1.0, ref_price=100.0, **more))
        return st, Path(tmp) / "NQ-T"

    def test_each_session_has_its_own_plan(self):
        at = lambda d, h, m=0: datetime(2026, 10, d, h, m, tzinfo=NY)
        ratio = lambda f, **more: {"futures_map": {"factor": f, "offset": 0.0, "method": "ratio"}, **more}
        rows = [(at(22, 15), 90.0, ratio(1.09)),                                       # Thursday afternoon: a day old, no plan of Friday's
                (at(23, 8), 99.0, ratio(1.01)), (at(23, 9, 25), 100.0, ratio(1.02)),   # Friday: the last one before 9:30
                (at(23, 9, 27), 101.0, ratio(1.5, backup=True)),                       # a stand-in's comes after the folder's own
                (at(23, 9, 40), 102.0, ratio(1.03)), (at(23, 12), 103.0, ratio(1.04)), # the ratio frozen at the open is the first after it
                (at(26, 9, 20), 110.0, ratio(1.05)), (at(26, 11), 111.0, ratio(1.06)), # Monday: nothing in the hour after the open
                (at(27, 9, 10), 120.0, ratio(1.07)), (at(27, 9, 31), 121.0, {"futures_map": {"factor": 1.0, "offset": 87.15, "method": "offset"}})]
        with tempfile.TemporaryDirectory() as tmp:
            _, folder = self.store(tmp, rows)
            got = session.prior_plans(folder, at(27, 12))                              # Tuesday noon: today's is no earlier session's
            self.assertEqual([(d.isoformat(), lv["C1"], lv["CW"], lv["map"]["factor"]) for d, lv in got],
                             [("2026-10-26", 110.0, 115.0, 1.05), ("2026-10-23", 100.0, 105.0, 1.03)])
            self.assertEqual(session.plans_token(got), "20261026:1.050000:110:90:115:84.8:102.5,20261023:1.030000:100:80:105:74.8:92.5")
            self.assertEqual(session.prior_plans(folder, at(27, 12), n=1), got[:1])
            after = session.plans_token(session.prior_plans(folder, at(27, 16, 5)))     # closed: now it is one
            self.assertTrue(after.startswith("20261027::120:100:125:94.8:112.5,20261026:"), after)    # an offset is no ratio: left empty
            self.assertEqual(session.prior_plans(Path(tmp) / "none", at(27, 12)), [])
        self.assertEqual(session.plans_token([]), "")

    def test_what_a_plan_lacks_stays_empty(self):
        t = datetime(2026, 10, 23, 9, 20, tzinfo=NY)
        with tempfile.TemporaryDirectory() as tmp:
            st, folder = self.store(tmp, [(t, 100.0, {})])
            s = dict(snap(t + timedelta(minutes=5)), status="OK", put_wall=None)
            s["extras"]["nearest"].update(zero_gamma=None, ranked={"call": [{"price": 101.0}], "put": [], "abs": []})
            st.save("NQ-T", s)
            got = session.prior_plans(folder, t + timedelta(days=1))
            self.assertEqual(session.plans_token(got), "20261023::101::110::z95")        # no ratio, no P1, no put wall; no 0DTE flip: its zero gamma
            got[0][1]["ZG"] = None
            self.assertEqual(session.plans_token(got), "20261023::101::110::")
        self.assertEqual([session.ratio_token(p) for p in (None, {}, {"map": None}, {"map": {"factor": 1.0}})], ["", "", "", "1.000000"])

    def test_the_open_follows_the_calendar(self):
        """9:30 in New York is another UTC hour after the clocks change, and a half day closes at 1:00 PM."""
        utc = lambda m, d, h, mi: datetime(2026, m, d, h, mi, tzinfo=timezone.utc)
        rows = [(utc(10, 30, 13, 29), 100.0, {}), (utc(10, 30, 13, 31), 101.0, {}),      # Friday: 9:30 is 13:30 UTC
                (utc(11, 2, 14, 29), 110.0, {}), (utc(11, 2, 14, 31), 111.0, {}),        # Monday, after the change: 14:30
                (utc(11, 27, 14, 20), 120.0, {})]                                        # the day after Thanksgiving
        with tempfile.TemporaryDirectory() as tmp:
            _, folder = self.store(tmp, rows)
            c1 = lambda now, n=5: [(f"{d:%m%d}", lv["C1"]) for d, lv in session.prior_plans(folder, now, n)]
            self.assertEqual(c1(datetime(2026, 11, 3, 12, 0, tzinfo=NY)), [("1102", 110.0), ("1030", 100.0)])
            self.assertEqual(c1(datetime(2026, 11, 27, 12, 59, tzinfo=NY)), [])            # still trading; the others are over 16 days old
            self.assertEqual(c1(datetime(2026, 11, 27, 13, 0, tzinfo=NY)), [("1127", 120.0)])

    def test_the_service_and_the_saved_9_30_paste_carry_it(self):
        from unittest import mock
        from gexpro.context import open_paste
        from gexsys.service import MarketWorker
        at = lambda d, h, m=0: datetime(2026, 10, d, h, m, tzinfo=NY)
        ratio = lambda f: {"futures_map": {"factor": f, "offset": 0.0, "method": "ratio"}}
        with tempfile.TemporaryDirectory() as tmp:
            st, _ = self.store(tmp, [(at(26, 9, 20), 100.0, ratio(1.01)), (at(27, 9, 20), 110.0, ratio(1.02)), (at(27, 9, 33), 111.0, ratio(1.03))])
            w = SimpleNamespace(store=st, key="NQ-T", _stats=lambda *a: {}, cfg=SimpleNamespace(market="NQ", source="NDX", method="ratio", publish=None))
            r = {"summary": dict(snap(at(27, 11)), status="OK"), "mapped": None, "pine": "GEX1;mkt=NQ;END"}
            with mock.patch("gexsys.publish.next_token", return_value=""):
                MarketWorker._add_session(w, r, at(27, 11))
            d = parse_payload(r["pine"])
            self.assertEqual((d["fo"], d["HO"]), ("1.030000", "20261026:1.010000:100:80:105:74.8:92.5"))
            self.assertEqual(d["O"].split(",")[0], "C1:110.00")                             # and today's, as before
            r = {"summary": dict(snap(at(27, 8)), status="OK"), "mapped": None, "pine": "GEX1;mkt=NQ;END"}
            with mock.patch("gexsys.publish.next_token", return_value=""):
                MarketWorker._add_session(w, r, at(27, 8))
            self.assertNotIn("fo", parse_payload(r["pine"]))                                # before the open nothing is frozen yet
            s = json.loads(next((Path(tmp) / "NQ-T" / "20261027").glob("132*.json")).read_text(encoding="utf-8"))
            d = parse_payload(open_paste(w, s, date(2026, 10, 27), at(27, 9, 30)))
            self.assertEqual((d["bt"], d["HO"]), ("20261027", "20261026:1.010000:100:80:105:74.8:92.5"))


class TestEarlierPlansRecount(unittest.TestCase):
    """HO recounted from saved files by code of its own, which shares only the files with gexsys/session.py: it reads every file,
    decides by the time inside it, and knows the sessions of these three weeks from a list written here."""
    SESSIONS = [("2026-10-19", "13:30", "20:00"), ("2026-10-20", "13:30", "20:00"), ("2026-10-21", "13:30", "20:00"), ("2026-10-22", "13:30", "20:00"),
                ("2026-10-23", "13:30", "20:00"), ("2026-10-26", "13:30", "20:00"), ("2026-10-27", "13:30", "20:00"), ("2026-10-28", "13:30", "20:00"),
                ("2026-10-29", "13:30", "20:00"), ("2026-10-30", "13:30", "20:00"), ("2026-11-02", "14:30", "21:00"), ("2026-11-03", "14:30", "21:00"),
                ("2026-11-04", "14:30", "21:00"), ("2026-11-05", "14:30", "21:00"), ("2026-11-06", "14:30", "21:00")]      # open and close, UTC
    TOL = {"price": 0.05 + 1e-9, "ratio": 0.0000005 + 1e-12}                             # half of each number's last digit, fixed before the run

    def files(self, tmp, rng):
        """Three weeks of made-up calculations at random times, some of a stand-in, some unusable, some without a mapping."""
        st, t, end = SnapshotStore(tmp), datetime(2026, 10, 18, 22, 0, tzinfo=timezone.utc), datetime(2026, 11, 6, 21, 30, tzinfo=timezone.utc)
        while t < end:
            t += timedelta(seconds=rng.choice([95, 330, 900, 1800, 7200, 26000]) * rng.uniform(0.4, 1.6))
            price = lambda lo, hi: rng.choice([round(rng.uniform(lo, hi)), rng.uniform(lo, hi)])
            some = lambda v, p=0.9: v if rng.random() < p else None
            side = lambda lo, hi: [{"price": price(lo, hi), "share": 0.2} for _ in range(rng.choice([0, 1, 1, 2, 2]))]
            near = {"ranked": some({"call": side(28500, 29500), "put": side(27500, 28500), "abs": []}), "ranked_etf": {"call": side(28500, 29500), "put": side(27500, 28500)},
                    "zero_gamma": some({"price": price(28000, 29000)}, 0.6)}
            em = some({"daily_points": rng.uniform(150, 400)}, 0.93)
            st.save("NQ-T", {"asof": t.isoformat(), "status": rng.choice(["OK"] * 8 + ["DEGRADED", "UNAVAILABLE"]), "regime": "POSITIVE", "net": 1.0, "ref_price": 28400.0,
                             "zero_gamma": some({"price": price(28000, 29000)}), "call_wall": some({"price": price(28500, 29500)}), "put_wall": some({"price": price(27500, 28500)}),
                             "futures_map": some({"factor": round(rng.uniform(1.004, 1.012), 9), "offset": 0.0, "method": "ratio"}, 0.8),
                             "extras": {"expected_move": em, "nearest": near}, **({"backup": True} if rng.random() < 0.25 else {})})
        return Path(tmp) / "NQ-T"

    def recount(self, folder, now):
        """[(yyyymmdd, ratio or None, [C1, P1, call wall, put wall, 0DTE flip], zero gamma)], newest first, for the five sessions closed
        before now."""
        every = sorted((json.loads(f.read_text(encoding="utf-8")) for f in folder.rglob("*.json")), key=lambda s: datetime.fromisoformat(s["asof"]))
        when = lambda day, hm: datetime.fromisoformat(f"{day}T{hm}:00+00:00")
        out = []
        for i in range(len(self.SESSIONS) - 1, 0, -1):
            day, opens, closes = self.SESSIONS[i]
            if when(day, closes) > now or len(out) == 5:
                continue
            o = when(day, opens)
            since = max(o - timedelta(hours=30), when(self.SESSIONS[i - 1][0], self.SESSIONS[i - 1][2]))
            ok = [s for s in every if s["status"] != "UNAVAILABLE" and s["extras"]["expected_move"] and since <= datetime.fromisoformat(s["asof"]) < o]
            own = [s for s in ok if not s.get("backup")]
            if not ok:
                continue
            plan = (own or ok)[-1]
            maps = [s["futures_map"] for s in every if s["status"] != "UNAVAILABLE" and s["futures_map"] and o <= datetime.fromisoformat(s["asof"]) <= o + timedelta(hours=1)]
            fm = maps[0] if maps else plan["futures_map"]
            near = plan["extras"]["nearest"]
            rank = near["ranked"] if near["ranked"] and (near["ranked"]["call"] or near["ranked"]["put"]) else near["ranked_etf"]
            first = lambda rows: rows[0]["price"] if rows else None
            at = lambda x: x["price"] if x else None
            out.append((day.replace("-", ""), fm["factor"] if fm else None,
                        [first(rank["call"]), first(rank["put"]), at(plan["call_wall"]), at(plan["put_wall"]), at(near["zero_gamma"])], at(plan["zero_gamma"])))
        return out

    def test_the_field_says_what_the_files_say(self):
        rng, seen, zero = random.Random(20261227), 0, 0
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.files(tmp, rng)
            for now in (datetime(2026, 10, 28, 15, 0, tzinfo=timezone.utc), datetime(2026, 11, 2, 20, 30, tzinfo=timezone.utc),
                        datetime(2026, 11, 3, 3, 0, tzinfo=timezone.utc), datetime(2026, 11, 6, 21, 0, tzinfo=timezone.utc)):
                token = session.plans_token(session.prior_plans(folder, now))
                got = [e.split(":") for e in token.split(",")]
                want = self.recount(folder, now)
                self.assertEqual([e[0] for e in got], [w[0] for w in want], now)
                self.assertEqual(len(want), 5)
                for e, (day, ratio, levels, zg) in zip(got, want):
                    self.assertEqual(len(e), 7, e)
                    self.assertEqual(e[6].startswith("z"), levels[4] is None and zg is not None, (day, e))      # no 0DTE flip: the zero gamma, marked
                    if e[6].startswith("z"):
                        e[6], levels[4], zero = e[6][1:], zg, zero + 1
                    for text, value, tol in [(e[1], ratio, self.TOL["ratio"]), *((x, v, self.TOL["price"]) for x, v in zip(e[2:], levels))]:
                        self.assertEqual(text == "", value is None, (day, e, levels))
                        if text:
                            self.assertLessEqual(abs(float(text) - value), tol, (day, e, levels))
                            seen += 1
        self.assertGreater(seen, 90)                                                     # 20 plans, most with every number
        self.assertGreater(zero, 0)


class TestPasteSize(unittest.TestCase):
    def test_nq_and_es_stay_far_inside_tradingviews_box(self):
        """Its input holds 40,960 characters (4,096 until August 2025), NQ and ES go into it as one paste, and tools/check.py
        holds the live one under 8,000. Here the longest there can be: pine_payload refuses more than MAX_LEN before these fields."""
        from gexsys.export import MAX_LEN
        plan = {"C1": 29300.25, "P1": 28600.75, "Ab1": 29300.25, "CW": 29500.25, "PW": 28100.75, "flip": 28812.41, "ZG": 28712.41, "map": {"factor": 1.00812345}}
        days = [(date(2026, 12, 24) - timedelta(days=k), plan) for k in range(5)]
        added = {"O": session.open_token(plan), "fo": session.ratio_token(plan), "S": session.stats_token({k: {"n": 100, "held": 100, "bounce": 100.5} for k in session.STAT_KINDS}),
                 "H": session.history_token(days), "HO": session.plans_token(days), "nx": "1798498800000", "HV": "20000:C:100.0:250.25:1798498800"}
        self.assertEqual((len(added["fo"]), len(added["HO"])), (8, 5 * 57 + 4))              # the most the two new ones take; a paste has about 1,900
        longest = add_tokens("GEX1;" + "x" * (MAX_LEN - 8) + "END", added)
        self.assertLess(2 * len(longest) + 1, 8000)


if __name__ == "__main__":
    unittest.main()
