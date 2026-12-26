"""Session context: watched levels, steady changes, the open's levels and reaction stats."""
import unittest
from datetime import date, datetime, timedelta

from gexsys import session
from gexsys.marketcal import NY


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
        # 21 Dec 2026: 14 s after the close Tradier's NDX, which carries no time, was 195 points off, and the brief said
        # the walls had moved 192 points since. The evening's first reading on the official close is that session's close.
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
            save(st, day.replace(hour=17, minute=30), 88.0, "NQ futures 28,254.00 (5:22 PM ET) / the close's basis", True)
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
                with mock.patch.object(session, "_read_light", wraps=session._read_light) as rd:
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
        # 23 Dec 2026, 1:42 PM ET: "40 changes since Tue 6:00 PM ET" with 118 in the saved passes: the open's were cut off
        s = [snap(T0 + timedelta(minutes=5 * i), zg=95 + (i // 2)) for i in range(120)]
        self.assertEqual(len(session.changes(s)), 59)

    def test_a_step_by_the_etf_ratio_alone(self):
        part = lambda b, a, etf: {"before": b, "after": a, "etf": etf, "oi": 0.0, "price": 0.0, "chain": 0.0, "iv_time": a - b - etf}
        c = lambda frm, to, new, old: {"what": "PW", "frm": frm, "to": to, "why": {"kind": "strike", "new": new, "old": old}}
        # 23 Dec 2026, 1:12 PM ET: the put wall's $598M went 27,350 -> 27,360 with the QQQ ratio
        self.assertTrue(session.ratio_step(c(27350.0, 27360.0, part(-0.4e6, -594e6, -592e6), part(-598e6, -15e6, 590e6))))
        self.assertFalse(session.ratio_step(c(27150.0, 27360.0, part(-0.4e6, -594e6, -592e6), part(-598e6, -15e6, 590e6))))   # far
        self.assertFalse(session.ratio_step(c(27350.0, 27360.0, part(-300e6, -594e6, -90e6), part(-598e6, -15e6, 590e6))))    # other gamma
        self.assertFalse(session.ratio_step(c(27350.0, 27360.0, part(5.0, 5.0, 0.0), part(-598e6, -15e6, 590e6))))            # no change there
        self.assertFalse(session.ratio_step({"what": "PW", "frm": 27350.0, "to": 27360.0}))                                   # no split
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
        """24 Dec 2026: the Cockpit's plan came from 9:30:40 AM ET, the graded one from 9:20:25, and NQ's put wall stood at 27,760
        on one and 27,360 on the other. Both now read the same calculation, with the mapping frozen at the open."""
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


if __name__ == "__main__":
    unittest.main()
