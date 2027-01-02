"""Overnight, NQ's options do not trade but the futures do (owner, 8 Dec 2026: "gex is never still"). The close's chain
is priced at the index price the futures imply: IVs stay solved at the close, gamma and everything after it move.
The gammas are recounted here with this file's own Black-76 (math only), sharing only the synthetic chain.
Tolerances fixed before running: 1e-9 relative on gammas and sums, exact on prices."""
import math
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from gexsys import basis, engine, extras, heatmap, marketcal
import tests.test_forward_engine as tfe

NIGHT = datetime(2026, 12, 8, 6, 30, tzinfo=timezone.utc)          # Tue 1:30 AM ET: futures trade, NDX options do not
CFG = engine.EngineConfig(forward_math=True, max_dte=60)


def night_chain():
    keep = tfe.ASOF
    tfe.ASOF = NIGHT
    try:
        snap = tfe.chain()
    finally:
        tfe.ASOF = keep
    return snap


def b76_spot_gamma(f, k, t, df, vol, c):
    sv = vol * math.sqrt(t)
    d1 = (math.log(f / k) + 0.5 * sv * sv) / sv
    return df * math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi) / (f * sv) * c * c


class EngineMove(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = night_chain()
        cls.s0 = cls.snap.spot
        cls.held = engine.compute(cls.snap, CFG, NIGHT)
        cls.p = cls.s0 * 1.008                                          # futures up 0.8%
        cls.mv = {"price": cls.p, "time": NIGHT - timedelta(minutes=9), "label": "NQ futures test"}
        cls.moved = engine.compute(cls.snap, CFG, NIGHT, move_to=cls.mv)

    def test_the_held_result_is_the_close(self):
        self.assertFalse(self.held.forward["options_live"])
        self.assertEqual(self.held.spot, self.s0)
        self.assertNotIn("held_reference", self.held.forward)

    def test_the_reference_is_the_futures_price_and_says_so(self):
        self.assertEqual(self.moved.spot, self.p)
        f = self.moved.forward
        self.assertEqual((f["reference"], f["held_reference"], f["reference_source"]), (self.p, self.s0, "NQ futures test"))
        self.assertEqual(f["moved_at"], (NIGHT - timedelta(minutes=9)).isoformat())

    def test_the_inputs_are_kept_as_numbers(self):
        # launch audit P3: the futures price and the basis are saved, so the reference can be recounted later
        bs = 1.001426
        fut = round(self.p * bs, 2)                                      # a futures print, in ticks
        r = engine.compute(self.snap, CFG, NIGHT, move_to=dict(self.mv, price=fut / bs, futures=fut, basis=bs))
        self.assertEqual((r.forward["moved_futures"], r.forward["moved_basis"]), (fut, bs))
        self.assertAlmostEqual(r.forward["reference"] * r.forward["moved_basis"], fut, delta=1e-9 * fut)
        self.assertIsNone(self.moved.forward["moved_futures"])          # a move given without them says so

    def test_ivs_stay_and_gammas_are_recounted_at_the_futures_price(self):
        held = {r.contract.symbol: r for r in self.held.rows}
        n = 0
        for r in self.moved.rows:
            h = held[r.contract.symbol]
            self.assertEqual(r.iv, h.iv)                                  # solved at the close's quotes either way
            self.assertEqual(r.carry, h.carry)                            # cT = F / close, DF
            ct, df = r.carry
            want = b76_spot_gamma(ct * self.p, r.contract.strike, r.t_years, df, r.iv, ct)
            self.assertLess(abs(r.gamma / want - 1), 1e-9, r.contract.symbol)
            # exposure per 1%: sign x OI x gamma x multiplier x P^2 x 1%
            ex = r.sign * r.contract.open_interest * want * r.contract.multiplier * self.p * self.p * 0.01
            self.assertLess(abs(r.exposure - ex), 1e-9 * abs(ex) + 1e-9)
            n += 1
        self.assertGreater(n, 200)
        self.assertNotEqual(self.moved.totals["net"], self.held.totals["net"])

    def test_the_forwards_keep_the_interest_to_the_next_session(self):
        # the futures stand still from one session to the next: the index they imply rises by the interest that session
        # no longer owes, and each expiry's forward does not move
        i = 0.9996
        r = engine.compute(self.snap, CFG, NIGHT, move_to=dict(self.mv, price=self.s0 / i, interest=i))
        self.assertEqual(r.forward["moved_interest"], i)
        held, n = {x.contract.symbol: x for x in self.held.rows}, 0
        for x in r.rows:
            h = held[x.contract.symbol]
            if x.carry is None:
                continue
            self.assertAlmostEqual(x.carry[0] * r.spot, h.carry[0] * self.s0, delta=1e-8 * self.s0)     # the forward
            want = b76_spot_gamma(h.carry[0] * self.s0, x.contract.strike, x.t_years, h.carry[1], h.iv, h.carry[0] * i)
            self.assertLess(abs(x.gamma / want - 1), 1e-9, x.contract.symbol)
            n += 1
        self.assertGreater(n, 200)

    def test_the_sweep_agrees_at_the_new_reference(self):
        mid = self.moved.profile[len(self.moved.profile) // 2]
        self.assertLess(abs(mid[0] / self.p - 1), 1e-12)
        self.assertLess(abs(mid[1] - self.moved.totals["net"]), 1e-9 * self.moved.totals["gross"])
        # zero gamma is a sweep over prices of the same contracts: it does not depend on where the reference sits
        if self.held.zero_gamma is not None and self.moved.zero_gamma is not None:
            self.assertLess(abs(self.held.zero_gamma - self.moved.zero_gamma), self.p * 0.001)

    def test_moving_to_the_close_changes_nothing(self):
        same = engine.compute(self.snap, CFG, NIGHT, move_to=dict(self.mv, price=self.s0))
        self.assertEqual(same.totals["net"], self.held.totals["net"])

    def test_live_options_ignore_it(self):
        day = tfe.chain()                                               # Mon 10:00 AM ET: the options trade
        a = engine.compute(day, CFG, tfe.ASOF)
        b = engine.compute(day, CFG, tfe.ASOF, move_to=dict(self.mv, price=day.spot * 1.01))
        self.assertEqual((a.spot, a.totals["net"]), (b.spot, b.totals["net"]))
        self.assertNotIn("held_reference", b.forward)

    def test_the_first_expiry_tags_move_the_same_way(self):
        ex = extras.compute_extras(self.snap, CFG, self.moved)
        n = ex["nearest"]
        exp0 = n["expiration"]
        self.assertLess(abs(n["net"] - self.moved.by_expiry[exp0]["net"]), 1e-9 * self.moved.totals["gross"])
        at_close = extras.compute_extras(self.snap, CFG, self.held)
        held = at_close["nearest"]
        self.assertLess(abs(held["net"] - self.held.by_expiry[exp0]["net"]), 1e-9 * self.held.totals["gross"])
        self.assertEqual(ex["expected_move"], at_close["expected_move"])      # quotes of the close: at the money is the close's strike


class FuturesImplied(unittest.TestCase):
    T = int(datetime(2026, 12, 8, 6, 38, tzinfo=timezone.utc).timestamp())
    ASOF = datetime(2026, 12, 8, 6, 48, tzinfo=timezone.utc)
    BASIS = (1.001426, datetime(2026, 12, 7, 20, 59, tzinfo=timezone.utc), "measured")

    def run_with(self, bars, asof=None, ob=BASIS, held=26454.18):
        with mock.patch.object(basis, "_yahoo_1m", return_value=bars), mock.patch.object(basis, "observed_basis", return_value=ob):
            return basis.futures_implied("NDX", held, asof or self.ASOF)

    def test_futures_over_the_close_basis(self):
        got = self.run_with({self.T - 60: 26690.0, self.T: 26701.0, self.T + 1200: 26999.0})   # a bar after asof is not used
        self.assertEqual(got["futures"], 26701.0)
        self.assertEqual(got["price"], 26701.0 / 1.001426)
        self.assertEqual(got["time"], datetime.fromtimestamp(self.T, timezone.utc))
        self.assertIn("1:38 AM ET", got["label"])

    def test_the_levels_scale_gives_the_futures_price_back(self):
        # 24 Dec 2026, 4:01 AM ET: the price was 28,182.50 / the ratio with 4 days of interest, but the levels were put on
        # the futures scale with the close's ratio without it: 11.8 NQ points above the futures. Both must be one ratio.
        from types import SimpleNamespace
        from gexsys import pipeline
        close, now = datetime(2026, 12, 23, 21, 0, tzinfo=timezone.utc), datetime(2026, 12, 24, 9, 1, tzinfo=timezone.utc)
        mins = [int(close.timestamp()) - 60 * i for i in range(30)]
        for src, market, s, ratio in (("NDX", "NQ", 27865.0, 1.010222), ("SPX", "ES", 7378.44, 1.008957)):
            wave = {t: s + 0.001 * s * math.sin(t / 240) for t in mins}
            index, fut = wave, {t: p * ratio for t, p in wave.items()} | {int(now.timestamp()) - 600: s * 1.0114}
            cfg = SimpleNamespace(futures_ref={"mode": "observed"}, source=src, market=market)
            snap = SimpleNamespace(spot=s, spot_time=close, fetched_at=now)
            with mock.patch.object(basis, "_yahoo_1m", side_effect=lambda sym, asof: index if sym.startswith("^") else fut):
                fp, _, mode, sp, st = pipeline._futures_ref(cfg, snap, None)
                implied = basis.futures_implied(src, s, now)
            self.assertAlmostEqual(implied["price"] * fp / sp, s * 1.0114, places=6, msg=market)
            self.assertIn("4 days of interest to Dec 24's session", mode)
            self.assertEqual(st, close)                                    # the index price is still the close's, and says so
            snap.fetched_at = close + timedelta(minutes=30)               # until 5:00 PM ET it is the close's own session
            with mock.patch.object(basis, "_yahoo_1m", side_effect=lambda sym, asof: index if sym.startswith("^") else fut):
                self.assertAlmostEqual(pipeline._futures_ref(cfg, snap, None)[0] / s, ratio, places=9)

    def test_held_when_it_cannot_be_trusted(self):
        why = lambda r: (self.assertNotIn("price", r), r["why"])[1]
        self.assertEqual(why(self.run_with({self.T - 1500: 26701.0})), "the newest NQZ26.CME bar is 1:13 AM ET, 35 minutes old")
        self.assertIn("basis is unavailable", why(self.run_with({self.T: 26701.0}, ob=None)))
        self.assertIn("+7.6% from the close", why(self.run_with({self.T: 28500.0})))
        self.assertIn("no NQZ26.CME bar", why(self.run_with({})))
        rth = datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc)
        self.assertEqual(why(self.run_with({int(rth.timestamp()) - 60: 26701.0}, asof=rth)), "the futures are not trading")
        sat = datetime(2026, 12, 12, 15, 0, tzinfo=timezone.utc)
        self.assertEqual(why(self.run_with({int(sat.timestamp()) - 60: 26701.0}, asof=sat)), "the futures are not trading")
        with mock.patch.object(basis, "_yahoo_1m", side_effect=OSError("offline")):
            self.assertIn("unavailable (OSError: offline)", why(basis.futures_implied("NDX", 26454.18, self.ASOF)))

    def test_the_last_trade_when_the_bars_stop(self):
        # 24 Dec 2026, 12:30 AM ET: Yahoo's NQ bars ended at 11:58 PM, the last trade in the same answer was 10 minutes old
        old, at = {self.T - 1500: 26690.0}, lambda m: self.ASOF - timedelta(minutes=m)
        def got(bars, *q):
            with mock.patch.dict(basis._last, {"NQZ26.CME": q or None}, clear=True):
                return self.run_with(bars)
        r = got(old, at(10), 26701.0)
        self.assertEqual((r["futures"], r["price"], r["time"]), (26701.0, 26701.0 / 1.001426, at(10)))
        self.assertIn("1:38 AM ET, last trade", r["label"])
        self.assertEqual(got({}, at(10), 26701.0)["futures"], 26701.0)
        self.assertEqual(got({self.T: 26690.0}, at(1), 26701.0)["futures"], 26690.0)     # fresh bars come first
        self.assertIn("35 minutes old", got(old, at(21), 26701.0)["why"])                 # stale too
        self.assertIn("35 minutes old", got(old, at(-1), 26701.0)["why"])                 # after asof: never used
        self.assertIn("35 minutes old", got(old)["why"])

    def test_only_inputs_before_asof(self):
        self.assertEqual(marketcal.session_state(self.ASOF), "ETH")
        got = self.run_with({self.T: 26701.0})
        self.assertLessEqual(got["time"], self.ASOF)


class BarsThatCannotBeRead(unittest.TestCase):
    def test_the_levels_are_held_at_the_close_and_say_why(self):
        from dataclasses import replace
        from pathlib import Path
        from types import SimpleNamespace
        from gexsys import config, pipeline
        cfg = config.load(Path(__file__).resolve().parents[1] / "configs" / "free_nq.json")
        source = SimpleNamespace(label="TRADIER", fetch_snapshot=lambda *a: replace(night_chain(), source="tradier"))
        t = int(NIGHT.timestamp()) - 300
        for odd in ("x", [1]):
            with self.subTest(str(odd)[:9]), mock.patch.dict(pipeline._odd_bars, clear=True), \
                    mock.patch.object(basis, "_yahoo_1m", return_value={t: 26500.0, t - 86400: odd}), self.assertLogs("gexsys.pipeline"):
                s = pipeline.run_once(cfg, source)["summary"]
                self.assertNotEqual(s["status"], "UNAVAILABLE")
                self.assertTrue(any(w.startswith("levels held at the close: the futures' or the index's minute bars cannot be read (") for w in s["warnings"]),
                                s["warnings"])


class BarCache(unittest.TestCase):
    def test_a_copy_fetched_to_the_close_does_not_serve_now(self):
        # 8 Dec 2026 1:41 AM CT: the basis at the close cached NQ=F bars to 4:59 PM; the futures price then read them
        import io, json as js
        calls = []

        def fake(req, timeout=15):
            p2 = int(req.full_url.split("period2=")[1])
            calls.append(p2)
            body = {"chart": {"result": [{"timestamp": [p2 - 120, p2 - 60], "indicators": {"quote": [{"close": [1.0, 2.0]}]}}]}}
            return io.BytesIO(js.dumps(body).encode())
        close = datetime(2026, 12, 7, 22, 0, tzinfo=timezone.utc)
        now = datetime(2026, 12, 8, 7, 41, tzinfo=timezone.utc)
        basis._cache.clear()
        with mock.patch.object(basis.urllib.request, "urlopen", fake):
            basis._yahoo_1m("NQ=F", close)
            got = basis._yahoo_1m("NQ=F", now)
            again = basis._yahoo_1m("NQ=F", now)
        basis._cache.clear()
        self.assertEqual(len(calls), 2)                                  # refetched for now, then served from the cache
        self.assertEqual(max(got), int(now.timestamp()) - 60 - (int(now.timestamp()) - 60) % 60)
        self.assertIs(got, again)

    def test_an_answer_without_bars_is_asked_for_once_more_over_a_longer_range(self):
        """30 Dec 2026, from 11 AM ET: no futures bar in five days, thousands in almost eight. The ratio of that hour stood into the night."""
        import io, json as js
        now, asked = datetime(2026, 12, 30, 20, 0, tzinfo=timezone.utc), []
        p2 = int(now.timestamp())

        def yahoo(long, short=()):
            def fake(req, timeout=15):
                back = p2 - int(req.full_url.split("period1=")[1].split("&")[0])
                asked.append(back)
                bars = long if back > 7 * 86400 else short
                if bars is None:
                    raise OSError("429")
                quote = {"close": [c for _, c in bars]} if bars else {}                     # an empty answer names no close at all
                body = {"chart": {"result": [{"meta": {"regularMarketTime": p2 - 600, "regularMarketPrice": 9.0}, "timestamp": [t for t, _ in bars], "indicators": {"quote": [quote]}}]}}
                return io.BytesIO(js.dumps(body).encode())
            asked.clear()
            with mock.patch.dict(basis._cache, clear=True), mock.patch.dict(basis._last, clear=True), mock.patch.object(basis.log, "warning"), \
                    mock.patch.object(basis.urllib.request, "urlopen", fake):
                return basis._yahoo_1m("NQH27.CME", now), basis._last["NQH27.CME"][1], len(asked)
        bars = [(p2 - 3600, 1.0), (p2 - 3540, 2.0)]
        self.assertEqual(yahoo(bars), ({p2 - 3600: 1.0, p2 - 3540: 2.0}, 9.0, 2))
        self.assertEqual(asked, list(basis.RANGES))
        self.assertLess(basis.RANGES[1], 8 * 86400)                                         # Yahoo refuses 1-minute bars over more
        self.assertEqual(yahoo(None, bars), ({p2 - 3600: 1.0, p2 - 3540: 2.0}, 9.0, 1))     # one question while the usual one has bars
        self.assertEqual(yahoo(()), ({}, 9.0, 2))
        self.assertEqual(yahoo(None), ({}, 9.0, 2))                                         # refused the second time: the first answer stands

    def test_the_last_trade_is_read_from_the_same_answer(self):
        import io, json as js
        now = datetime(2026, 12, 24, 5, 30, tzinfo=timezone.utc)
        for meta, want in (({"regularMarketTime": 1798089731, "regularMarketPrice": 28174.5},
                            (datetime(2026, 12, 24, 5, 22, 11, tzinfo=timezone.utc), 28174.5)),
                           ({"regularMarketTime": None, "regularMarketPrice": 28174.5}, None), ({}, None)):
            body = {"chart": {"result": [{"meta": meta, "timestamp": [], "indicators": {"quote": [{"close": []}]}}]}}
            with mock.patch.dict(basis._cache, clear=True), mock.patch.dict(basis._last, clear=True), \
                    mock.patch.object(basis.urllib.request, "urlopen", lambda req, timeout=15: io.BytesIO(js.dumps(body).encode())):
                basis._yahoo_1m("NQH27.CME", now)
                self.assertEqual(basis._last["NQH27.CME"], want)

class HeatmapSaysWhich(unittest.TestCase):
    def test_moved_columns_are_marked(self):
        s = {"forward": {"options_live": False, "held_reference": 26454.18}}
        self.assertTrue(heatmap.held(s))
        import json, tempfile
        from pathlib import Path
        snap = {"asof": "2026-12-08T06:30:00+00:00", "status": "OK", "heat": {"base": 1, "w": 1, "v": [1]}, **s}
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "20261208").mkdir()
            (Path(d) / "20261208" / "063000_0.json").write_text(json.dumps(snap))
            col = heatmap.columns_from(Path(d), datetime(2026, 12, 8, tzinfo=timezone.utc))[0]
        self.assertTrue(col["held"] and col["moved"])


if __name__ == "__main__":
    unittest.main()
