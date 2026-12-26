"""gexsys/bands.py: the level bands. Tolerances fixed before the first run."""
import dataclasses
import gzip
import hashlib
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from gexpro.site import page_js

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    import numpy as np  # noqa: E402
except ImportError:                    # GitHub's test runner has no numpy: the bands are local only
    np = None
NEEDS_NP = unittest.skipIf(np is None, "numpy is not installed")

from gexsys import bands as B, engine, levels, parity, pricing  # noqa: E402
from gexsys.extras import compute_extras  # noqa: E402
from gexsys.models import OptionType  # noqa: E402
from gexsys.providers.common import merge_etf  # noqa: E402
from gexsys.providers.synthetic import make_chain  # noqa: E402
from gexsys.session import key_levels  # noqa: E402


def calc(n_strikes=40, dtes=(0, 1, 3, 7, 14, 30), forward=False):
    snap = make_chain("SPX", dtes=dtes, n_strikes=n_strikes)
    if forward:                                   # IVs from the quotes, on the parity forward: the Tradier path
        snap = dataclasses.replace(snap, contracts=[dataclasses.replace(c, iv=None) for c in snap.contracts])
    cfg = engine.EngineConfig(recompute_greeks="always", forward_math=forward)
    res = engine.compute(snap, cfg)
    sm = levels.summarize(res)
    sm["extras"] = compute_extras(snap, cfg, res)
    return snap, cfg, res, sm


NY = B.marketcal.NY
HDR = "ProductSymbol\tyear\tMonth\tDay\tInteger\tDec\tC/P\tCall\tPut\tPosition Limit\n"   # OCC's own layout


def occ_file(folder: Path, name: str, session: date, oi: float, written: datetime) -> Path:
    """An OCC series file listing `session`'s expiring series (its earliest expiry) and a 31 Dec series with oi."""
    folder.mkdir(parents=True, exist_ok=True)
    rows = (f"SPXW  \t\t{session:%Y\t%m\t%d}\t5800\t000\tC P \t1\t1\t0\n"
            f"SPXW  \t\t2026\t12\t31\t5800\t000\tC P \t{oi}\t{oi}\t0\n")
    f = folder / name
    f.write_bytes(gzip.compress((HDR + rows).encode()))
    os.utime(f, (written.timestamp(), written.timestamp()))
    return f


def snapshot(snaps: Path, kind: str, asof: datetime, **fields) -> Path:
    """A saved snapshot where gexsys/storage.py puts it: <market-kind>/<UTC yyyymmdd>/<HHMMSS_ffffff>.json."""
    u = asof.astimezone(timezone.utc)
    d = snaps / kind / f"{u:%Y%m%d}"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{u:%H%M%S_%f}.json"
    f.write_text(json.dumps({"asof": u.isoformat(), **fields}), encoding="utf-8")
    return f


def et(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=NY)


@NEEDS_NP
class Seed(unittest.TestCase):
    def test_seed_is_sha256_not_hash(self):
        want = int.from_bytes(hashlib.sha256(b"ES|2026-12-09T15:05:00+00:00").digest()[:8], "big")
        self.assertEqual(B.seed_of("ES", "2026-12-09T15:05:00+00:00"), want)


@NEEDS_NP
class ZeroPerturbation(unittest.TestCase):
    """Every factor 1, no IV change: the draw equals the point estimate bit for bit (every level, the net)."""
    def check(self, **kw):
        snap, cfg, res, sm = calc(**kw)
        P = B.Prep(res, snap, cfg, sm)
        lv = B.run_draw(P, None, None, None)
        self.assertEqual(lv["ZG"], res.zero_gamma)
        self.assertEqual(lv["net"], res.totals["net"])
        for k, v in key_levels(sm).items():
            if k != "regime":
                self.assertEqual(lv[k], v, k)
        return P

    def test_plain_loop_path(self):
        self.assertFalse(self.check(n_strikes=30).numpy)

    def test_numpy_path(self):
        self.assertTrue(self.check(n_strikes=120).numpy)

    def test_forward_path(self):
        P = self.check(n_strikes=120, forward=True)
        self.assertTrue(P.fwd.all())

    def test_oi_factor_one_is_exact(self):
        snap, cfg, res, sm = calc(n_strikes=120)
        P = B.Prep(res, snap, cfg, sm)
        lv = B.run_draw(P, np.ones(len(P.rows)), None, None)
        self.assertEqual((lv["ZG"], lv["net"]), (res.zero_gamma, res.totals["net"]))


@NEEDS_NP
class Solver(unittest.TestCase):
    def test_matches_the_engines_solver(self):
        snap, cfg, res, sm = calc(n_strikes=60, forward=True)
        P = B.Prep(res, snap, cfg, sm)
        D = B.Draws(P, None, None, None, sm["extras"]["expected_move"]["daily_points"])
        u = np.random.Generator(np.random.PCG64(3)).uniform(D.qB, D.qA)
        v, ok = B.solve_iv(u, D.qF, D.qK, D.qT, D.qD, D.qC, D.qV)
        n = 0
        for i in range(len(u)):
            ref, _why = parity.implied_vol(float(u[i]), float(D.qF[i]), float(D.qK[i]), float(D.qT[i]), float(D.qD[i]),
                                           bool(D.qC[i]))
            if ok[i]:
                self.assertIsNotNone(ref, i)              # never answers where the engine refuses
                self.assertLess(abs(v[i] - ref), 1e-8)
                n += 1
        self.assertGreater(n, len(u) * 0.8)


@NEEDS_NP
class OiHistory(unittest.TestCase):
    def test_pair_factors_follow_the_same_contracts(self):
        d = date(2026, 12, 10)
        a = {("SPXW", d, 5800.0, True): 100.0, ("SPXW", d, 5805.0, True): 50.0}
        b = {("SPXW", d, 5800.0, True): 300.0, ("SPXW", d, 5805.0, True): 0.0 or 60.0, ("SPXW", d, 5810.0, True): 999.0}
        f, empty = B.pair_factors(a, b, d, 5800.0, 58.0)
        k0 = B.oi_key(True, 5800.0, 5800.0, 58.0, 0)
        k1 = B.oi_key(True, 5810.0, 5800.0, 58.0, 0)
        # 5800 and 5805 share a bucket (0 to +0.5 sigma); the new 5810 listing is left out of the factor
        self.assertEqual(B.oi_key(True, 5805.0, 5800.0, 58.0, 0), k0)
        self.assertAlmostEqual(f[k0], (300.0 + 60.0) / (100.0 + 50.0), places=12)
        self.assertEqual(k1 in f, k1 == k0)

    def test_buckets(self):
        self.assertEqual(B.m_bucket(5800.0, 5800.0, 58.0), 0)
        self.assertEqual(B.m_bucket(5785.0, 5800.0, 58.0), -1)       # -0.26 sigma: [-0.5, 0)
        self.assertEqual(B.m_bucket(5770.0, 5800.0, 58.0), -2)       # -0.52 sigma: [-1.0, -0.5)
        self.assertEqual(B.m_bucket(9000.0, 5800.0, 58.0), B.M_CAP - 1)
        self.assertEqual(B.m_bucket(1000.0, 5800.0, 58.0), -B.M_CAP)

    def test_history_pairs_one_publication_per_consecutive_session(self):
        """bands-v2: a file's session is its earliest expiry; copies of one session count once; a pair spans exactly one
        session; nothing written after the pass, and no session on or after its ET date, is used."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            raw, snaps = root / "occ_cache" / "raw", root / "snapshots"
            fri, mon, tue, wed, thu = (date(2026, 12, d) for d in (11, 14, 15, 16, 17))
            occ_file(raw / "20261212", "occ_SPX-a.txt.gz", fri, 100, et(2026, 12, 11, 22))
            occ_file(raw / "20261213", "occ_SPX-a.txt.gz", fri, 100, et(2026, 12, 12, 19))   # weekend copies
            occ_file(raw / "20261214", "occ_SPX-a.txt.gz", fri, 100, et(2026, 12, 13, 23))
            occ_file(raw / "20261215", "occ_SPX-b.txt.gz", mon, 150, et(2026, 12, 14, 22))
            occ_file(raw / "20261216", "occ_SPX-b.txt.gz", mon, 150, et(2026, 12, 15, 18, 44))  # a folder with two
            occ_file(raw / "20261216", "occ_SPX-c.txt.gz", tue, 300, et(2026, 12, 15, 22, 46))
            occ_file(raw / "20261219", "occ_SPX-d.txt.gz", wed, 330, et(2026, 12, 19, 1))     # written late: a gap
            occ_file(raw / "20261218", "occ_SPX-e.txt.gz", thu, 660, et(2026, 12, 17, 22))
            occ_file(raw / "20261213", "occ_SPX-z.txt.gz", date(2026, 12, 12), 9, et(2026, 12, 12, 1))   # a Saturday
            cut = raw / "20261215" / "occ_SPX-cut.txt.gz"                 # a copy cut short: passed over, never fatal
            cut.write_bytes(gzip.compress(b"x" * 5000)[:40])
            os.utime(cut, (et(2026, 12, 14, 23).timestamp(),) * 2)
            for d in (mon, tue, wed, thu):
                snapshot(snaps, "ES-TRADIER", et(d.year, d.month, d.day, 7), ref_price=9000.0,          # before the open
                         extras={"expected_move": {"daily_points": 90.0}})
                snapshot(snaps, "ES-TRADIER", et(d.year, d.month, d.day, 9, 31), ref_price=5800.0,
                         extras={"expected_move": {"daily_points": 58.0}})
            h = B.oi_history(raw, snaps, "ES", "SPX", et(2026, 12, 16, 12))
            self.assertEqual(h["sessions"], ["2026-12-11", "2026-12-14", "2026-12-15"])
            self.assertEqual([(p["from"], p["to"]) for p in h["pairs"]], [("2026-12-11", "2026-12-14"), ("2026-12-14", "2026-12-15")])
            self.assertEqual(h["pairs"][1]["files"], ["20261216/occ_SPX-b.txt.gz", "20261216/occ_SPX-c.txt.gz"])  # the newest copy
            k31 = B.oi_key(True, 5800.0, 5800.0, 58.0, (date(2026, 12, 31) - mon).days)
            self.assertEqual(h["pairs"][0]["factors"][k31], 1.5)     # bucketed at the later session's 09:31 price
            self.assertEqual(h["pairs"][1]["factors"][B.oi_key(True, 5800.0, 5800.0, 58.0, 16)], 2.0)
            self.assertEqual((h["gaps"], h["no_price"], h["not_session"]), (0, 0, 1))
            h2 = B.oi_history(raw, snaps, "ES", "SPX", et(2026, 12, 18, 12))
            self.assertEqual(h2["sessions"], ["2026-12-11", "2026-12-14", "2026-12-15", "2026-12-17"])
            self.assertEqual((len(h2["pairs"]), h2["gaps"]), (2, 1))         # 15 -> 17 Dec skips a session: no pair
            h3 = B.oi_history(raw, snaps, "ES", "SPX", et(2026, 12, 15, 12))
            self.assertEqual(h3["sessions"], ["2026-12-11", "2026-12-14"])   # Tuesday's own file is not before Tuesday
            h4 = B.oi_history(raw, snaps, "ES", "SPX", et(2026, 12, 14, 23))
            self.assertEqual(h4["sessions"], ["2026-12-11"])                 # Monday's file exists, but not before its ET date

    def test_session_price_is_the_first_snapshot_of_the_cash_session(self):
        with tempfile.TemporaryDirectory() as td:
            snaps = Path(td)
            d = date(2026, 12, 15)
            snapshot(snaps, "ES-OCCLSE", et(2026, 12, 15, 9, 0), ref_price=1.0, extras={"expected_move": {"daily_points": 1.0}})
            snapshot(snaps, "ES-OCCLSE", et(2026, 12, 15, 9, 35), ref_price=5801.0, extras={})          # no sigma
            snapshot(snaps, "ES-TRADIER", et(2026, 12, 15, 9, 30, ), ref_price=5800.0, extras={"expected_move": {"daily_points": 58.0}})
            snapshot(snaps, "ES-OCC", et(2026, 12, 15, 9, 30), ref_price=5799.0, extras={"expected_move": {"daily_points": 57.0}})
            self.assertEqual(B.session_price(snaps, "ES", d), (5800.0, 58.0))          # OCCLSE has none usable: TRADIER
            self.assertIsNone(B.session_price(snaps, "ES", date(2026, 12, 16)))

    def test_the_session_of_a_file_is_its_earliest_expiry(self):
        with tempfile.TemporaryDirectory() as td:
            f = occ_file(Path(td), "occ_SPX-a.txt.gz", date(2026, 12, 15), 5, et(2026, 12, 15, 22))
            self.assertEqual(B.publication_session(f, f.stat()), date(2026, 12, 15))

    def test_one_day_moves_a_bucket_together(self):
        snap, cfg, res, sm = calc(n_strikes=60)
        sig = sm["extras"]["expected_move"]["daily_points"]
        P = B.Prep(res, snap, cfg, sm)
        keys = [B.oi_key(r.contract.option_type == OptionType.CALL, r.contract.strike, P.s, sig, r.dte) for r in P.rows]
        hist = {"pairs": [{"from": "a", "to": "b", "factors": {k: 1.0 + 0.01 * i for i, k in enumerate(sorted(set(keys)))},
                           "empty": 0}]}
        D = B.Draws(P, hist, None, None, sig)
        f = D.oi_f[0]
        by: dict = {}
        for k, x in zip(keys, f):
            by.setdefault(k, set()).add(x)
        self.assertTrue(all(len(v) == 1 for v in by.values()))


@NEEDS_NP
class Compute(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap, cls.cfg, cls.res, cls.sm = calc(n_strikes=60, forward=True)

    def test_same_seed_same_band(self):
        a = B.compute(self.res, self.snap, self.cfg, self.sm, "ES", n_draws=30, n_group=10)
        b = B.compute(self.res, self.snap, self.cfg, self.sm, "ES", n_draws=30, n_group=10)
        a.pop("seconds"), b.pop("seconds")
        self.assertEqual(a, b)
        self.assertEqual(a["status"], "ok")

    def test_groups_that_cannot_draw_say_why(self):
        out = B.compute(self.res, self.snap, self.cfg, self.sm, "ES", n_draws=10, n_group=5)
        g = out["groups"]
        self.assertEqual(g["oi"]["why"], "no OCC open-interest history on this PC")
        self.assertEqual(g["ratio"]["why"], "no ETF options in this chain")
        self.assertTrue(g["iv"]["on"])

    def test_bands_hold_the_point_and_name_a_group(self):
        out = B.compute(self.res, self.snap, self.cfg, self.sm, "ES", n_draws=60, n_group=20)
        zg = out["levels"]["ZG"]
        self.assertLessEqual(zg["p10"], zg["p90"])
        self.assertIn(zg["most"], (None, "iv"))
        self.assertEqual(zg["point"], self.res.zero_gamma)

    def test_no_crossing_is_counted(self):
        real = B.run_draw
        calls = {"n": 0}

        def flaky(P, f, kf, vol):
            lv = real(P, f, kf, vol)
            calls["n"] += 1
            return dict(lv, ZG=None) if calls["n"] % 2 else lv
        with mock.patch.object(B, "run_draw", flaky):
            out = B.compute(self.res, self.snap, self.cfg, self.sm, "ES", n_draws=20, n_group=4)
        self.assertEqual(out["levels"]["ZG"]["no_crossing"], 0.5)
        self.assertEqual(out["levels"]["ZG"]["n"], 10)

    def test_nothing_to_draw_is_unavailable(self):
        snap, cfg, res, sm = calc(n_strikes=30)             # not the forward path, no residuals, no history
        out = B.compute(res, snap, cfg, sm, "ES", n_draws=5, n_group=2)
        self.assertEqual(out["status"], "unavailable")
        self.assertIn("no input could be drawn", out["reason"])


@NEEDS_NP
class Ratio(unittest.TestCase):
    def test_factor_one_keeps_the_levels(self):
        snap, cfg, res, sm = calc(n_strikes=120)
        # a third of the contracts marked as converted ETF options (div_yield set), with the yield they were priced at
        res = dataclasses.replace(res, rows=[dataclasses.replace(r, contract=dataclasses.replace(r.contract, div_yield=snap.div_yield))
                                             if i % 3 == 0 else r for i, r in enumerate(res.rows)])
        P = B.Prep(res, snap, cfg, sm)
        a, b = B.run_draw(P, None, None, None), B.run_draw(P, None, 1.0, None)
        self.assertAlmostEqual(a["ZG"], b["ZG"], delta=1e-6)
        self.assertAlmostEqual(a["net"], b["net"], delta=1e-9 * abs(a["net"]))
        c = B.run_draw(P, None, 1.002, None)                    # a real ratio move shifts the ETF strikes
        self.assertNotEqual(c["net"], a["net"])


@NEEDS_NP
class Runner(unittest.TestCase):
    def test_offer_tick_and_residuals(self):
        snap, cfg, res, sm = calc(n_strikes=40, forward=True)
        snap = dataclasses.replace(snap, source="tradier", etf_ratio=10.0)
        occ_snap, occ_cfg, occ_res, occ_sm = calc(n_strikes=40)
        occ_snap = dataclasses.replace(occ_snap, source="occ+lse")
        got = {}

        def fake(*a, **k):
            got.update(k)
            return {"status": "ok", "seconds": 0, "asof": a[0].asof.isoformat()}
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(B._INPUTS, clear=True), \
                mock.patch.dict(B._OUT, clear=True), mock.patch.object(B, "compute", fake):
            snapshot(Path(td) / "snapshots", "ES-TRADIER", res.asof - timedelta(minutes=5), etf_ratio=10.01)
            B.offer("ES", occ_res, occ_snap, occ_cfg, occ_sm)
            with mock.patch.object(B, "_now", lambda: res.asof + timedelta(seconds=70)):
                B.offer("ES", res, snap, cfg, sm)
            r = B.Runner(Path(td))
            with mock.patch.object(B, "_now", lambda: res.asof):    # Tradier is fresh: the OCC path is not computed
                r.tick()
            self.assertIsNotNone(B.latest("ES", "tradier"))
            self.assertIsNone(B.latest("ES", "occ+lse"))
            self.assertEqual(got["ratio_range"], (10.0, 10.01, 1))                   # this pass and one saved snapshot
            self.assertEqual(got["inputs_by"], res.asof + timedelta(seconds=70))
            saved = json.loads(r.resid_path("ES").read_text(encoding="utf-8"))
            self.assertEqual(list(saved["days"]), [res.asof.astimezone(B.marketcal.NY).date().isoformat()])
            self.assertTrue(all(isinstance(x, float) for xs in next(iter(saved["days"].values())).values() for x in xs))
            self.assertEqual(len(list((Path(td) / "bands" / "ES-tradier").glob("*.jsonl"))), 1)   # the pass is logged


@NEEDS_NP
class SavedRatios(unittest.TestCase):
    def test_the_same_et_date_at_or_before_the_pass_only(self):
        with tempfile.TemporaryDirectory() as td:
            snaps = Path(td)
            t = et(2026, 12, 18, 13, 29)
            snapshot(snaps, "NQ-TRADIER", et(2026, 12, 18, 0, 10), etf_ratio=40.99)
            snapshot(snaps, "NQ-TRADIER", et(2026, 12, 18, 10, 0), etf_ratio=41.11)
            snapshot(snaps, "NQ-TRADIER", et(2026, 12, 18, 11, 0))                       # saved before bands-v2: no field
            snapshot(snaps, "NQ-TRADIER", et(2026, 12, 17, 23, 59), etf_ratio=39.0)      # the ET day before
            snapshot(snaps, "NQ-TRADIER", et(2026, 12, 18, 13, 30), etf_ratio=45.0)      # after the pass
            snapshot(snaps, "NQ-TRADIER", t, etf_ratio=47.0)          # the pass's own: not read (may not be saved yet)
            snapshot(snaps, "NQ-OCCLSE", et(2026, 12, 18, 10, 0), etf_ratio=50.0)        # another chain
            self.assertEqual(sorted(B.saved_ratios(snaps, "NQ", "tradier", t)), [40.99, 41.11])
            self.assertEqual(B.ratio_range(snaps, "NQ", "tradier", t, 41.05), (40.99, 41.11, 2))
            self.assertIsNone(B.ratio_range(snaps, "NQ", "tradier", t, None))
            late = et(2026, 12, 18, 20, 30)                                               # 1:30 AM UTC: the next UTC folder
            snapshot(snaps, "NQ-TRADIER", et(2026, 12, 18, 20, 0), etf_ratio=41.2)
            self.assertEqual(max(B.saved_ratios(snaps, "NQ", "tradier", late)), 47.0)


def etf_rows(res, snap, every=3, spread=0.04):
    """res with every n-th row turned into a converted ETF option (carry None, its own yield) that carries the quote
    its IV solves at the mid, in ETF terms (ratio 10): bid / ask = the BSM price -/+ min(spread, price) / 2."""
    q, r = 0.013, snap.rate
    rows = []
    for i, x in enumerate(res.rows):
        if i % every == 0 and x.iv:
            c = x.contract
            t = max(x.t_years, pricing.MIN_T)
            s, k = res.spot / 10.0, c.strike / 10.0
            mid = pricing.bsm_price(s, k, t, r, q, x.iv, c.option_type == OptionType.CALL)
            half = min(spread / 2, mid / 2)                    # the bid stays above zero and the mid stays the price
            quote = (mid - half, mid + half, s, k, t, r, q)
            x = dataclasses.replace(x, carry=None, iv_source="", contract=dataclasses.replace(c, div_yield=q, etf_quote=quote))
        rows.append(x)
    return dataclasses.replace(res, rows=rows)


@NEEDS_NP
class EtfQuotes(unittest.TestCase):
    def test_merge_keeps_the_quote_it_solved(self):
        snap = make_chain("SPX", dtes=(3,), n_strikes=4)
        asof = snap.fetched_at
        c0 = dataclasses.replace(snap.contracts[0], root="SPY", underlying="SPY", strike=580.0, iv=None, bid=2.0, ask=2.2)
        out = merge_etf([], [c0, dataclasses.replace(c0, bid=0.0), dataclasses.replace(c0, iv=0.2)], 10.0, "SPX", 100.0,
                        etf_spot=580.0, asof=asof, etf_q=0.013)
        q = out[0].etf_quote
        self.assertEqual(q[:4], (2.0, 2.2, 580.0, 580.0))
        self.assertAlmostEqual(q[4], (c0.expiration - asof).total_seconds() / (365.0 * 86400), places=15)
        self.assertEqual(q[6], 0.013)
        self.assertAlmostEqual(pricing.implied_vol(2.1, 580.0, 580.0, q[4], q[5], 0.013, c0.option_type == OptionType.CALL,
                                                   pricing.QUOTE_TOL, pricing.QUOTE_MAX_VOL_ERR), out[0].iv, places=12)
        self.assertIsNone(out[1].etf_quote)                     # a 0.00 bid is no market: the IV is not drawn
        self.assertIsNone(out[2].etf_quote)                     # the vendor's IV: nothing was solved

    def test_etf_quotes_are_drawn_and_solve_as_the_engine(self):
        snap, cfg, res, sm = calc(n_strikes=60, forward=True)
        res2 = etf_rows(res, snap)
        P = B.Prep(res2, snap, cfg, sm)
        D = B.Draws(P, None, None, None, sm["extras"]["expected_move"]["daily_points"])
        n_etf = sum(1 for r in res2.rows if r.contract.etf_quote and r.iv)
        self.assertEqual(D.info["iv"]["etf_quoted"], n_etf)
        etf = np.array([P.rows[P.pr[j]].contract.etf_quote is not None for j in D.q_idx])
        u = np.random.Generator(np.random.PCG64(5)).uniform(D.qB, D.qA)
        v, ok = B.solve_iv(u, D.qF, D.qK, D.qT, D.qD, D.qC, D.qV)
        n = 0
        for i in np.nonzero(etf & ok)[0]:
            bid, ask, s, k, t, r, q = P.rows[P.pr[D.q_idx[i]]].contract.etf_quote
            ref = pricing.implied_vol(float(u[i]), s, k, max(t, pricing.MIN_T), r, q, bool(D.qC[i]), pricing.QUOTE_TOL,
                                      pricing.QUOTE_MAX_VOL_ERR)
            self.assertIsNotNone(ref, i)
            self.assertLess(abs(v[i] - ref), 1e-8)
            n += 1
        self.assertGreater(n, 0.5 * etf.sum())
        # the mid gives back the point IV: drawing the quote does not move the band's centre
        mid = 0.5 * (D.qB + D.qA)
        v0, ok0 = B.solve_iv(mid, D.qF, D.qK, D.qT, D.qD, D.qC, D.qV)
        self.assertLess(float(np.max(np.abs(v0 - D.qV)[etf & ok0])), 1e-7)

    def test_held_share_counts_what_is_not_drawn(self):
        snap, cfg, res, sm = calc(n_strikes=60, forward=True)
        sig = sm["extras"]["expected_move"]["daily_points"]
        with_q = B.Draws(B.Prep(etf_rows(res, snap), snap, cfg, sm), None, None, None, sig).info["iv"]
        res_no = etf_rows(res, snap)
        res_no = dataclasses.replace(res_no, rows=[dataclasses.replace(r, contract=dataclasses.replace(r.contract, etf_quote=None))
                                                   for r in res_no.rows])
        P = B.Prep(res_no, snap, cfg, sm)
        no_q = B.Draws(P, None, None, None, sig).info["iv"]
        self.assertLess(with_q["held_share"], no_q["held_share"])
        etf = np.array([P.rows[i].contract.div_yield is not None for i in P.pr])
        ae = np.abs(P.e0[P.pr])
        self.assertGreaterEqual(no_q["held_share"], ae[etf].sum() / ae.sum() - 1e-12)   # every ETF IV held without quotes
        self.assertIsNotNone(no_q["held_share_nearest"])


@NEEDS_NP
class Row(unittest.TestCase):
    def test_a_row_says_its_version_roll_week_and_inputs_time(self):
        snap, cfg, res, sm = calc(n_strikes=40, forward=True)
        out = B.compute(res, snap, cfg, sm, "ES", n_draws=6, n_group=2, inputs_by=res.asof + timedelta(seconds=95))
        self.assertEqual(out["version"], "bands-v2")
        self.assertEqual(out["inputs_by"], (res.asof + timedelta(seconds=95)).isoformat())
        self.assertEqual(out["roll_week"], B.marketcal.roll_week(res.asof.astimezone(NY).date()))
        self.assertEqual(out["numpy"], np.__version__)
        self.assertIn("held_share", out["groups"]["iv"])


@NEEDS_NP
class Api(unittest.TestCase):
    def test_bands_in_futures_with_the_results_mapping(self):
        from gexsys import component
        w = mock.Mock()
        w.cfg.market = "ES"
        w.result = {"summary": {"chain": "tradier"}, "mapped": {"mapping": {"factor": 1.01, "offset": 2.0}}}
        b = {"status": "ok", "levels": {"ZG": {"point": 5800.0, "p10": 5790.0, "p25": 5795.0, "p50": 5800.0, "p75": 5805.0,
                                               "p90": 5810.0, "n": 10, "width_by_group": {"iv": 20.0}, "most": "iv"}}}
        with mock.patch.object(B, "latest", lambda m, c: b if (m, c) == ("ES", "tradier") else None):
            out = component._with_bands(w.result, component._bands(w))
        zg = out["bands"]["levels"]["ZG"]
        self.assertEqual(zg["p10"], round((5790.0 * 1.01 + 2.0) * 4) / 4)
        self.assertAlmostEqual(zg["width_by_group"]["iv"], 20.2)
        self.assertNotIn("bands", w.result)                       # the saved result is never touched

@NEEDS_NP
class Apart(unittest.TestCase):
    def test_a_pass_in_its_own_process_gives_the_same_bands(self):
        from gexsys.helper import Helper
        snap, cfg, res, sm = calc(n_strikes=12, dtes=(0, 7), forward=True)
        h = Helper()
        self.addCleanup(h.close)
        with tempfile.TemporaryDirectory() as td, mock.patch.object(B, "_INPUTS", {}), mock.patch.object(B, "_OUT", {}):
            got = []
            for call in (B.here, h.call):
                B.offer("ES", res, snap, cfg, sm)
                r = B.Runner(Path(td), call)
                r.tick()
                got.append(B.latest("ES", snap.source))
        self.assertEqual(got[0]["status"], "ok")
        for g in got:
            g.pop("seconds"), g.pop("inputs_by")                  # each pass's own clock
        self.assertEqual(json.dumps(got[1]), json.dumps(got[0]))  # to the last digit


@NEEDS_NP
class LogAndStudies(unittest.TestCase):
    def test_each_pass_is_appended_and_counted_before_the_open(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        import band_studies
        with tempfile.TemporaryDirectory() as td:
            r = B.Runner(Path(td))
            v2 = {"status": "ok", "version": "bands-v2"}
            pre = dict(v2, asof="2026-12-14T14:20:00+00:00", inputs_by="2026-12-14T14:22:00+00:00")   # 9:20 AM ET, a Monday
            late = dict(v2, asof="2026-12-14T15:00:00+00:00", inputs_by="2026-12-14T15:01:00+00:00")  # after the open
            r.append_log("ES", "tradier", pre)
            r.append_log("ES", "tradier", late)
            r.append_log("ES", "tradier", {"status": "unavailable", "asof": pre["asof"]})   # never logged
            lines = r.log_path("ES", "tradier", date(2026, 12, 14)).read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            self.assertEqual(band_studies.band_sessions(Path(td)), {("ES", "tradier"): ["2026-12-14"]})
            r.append_log("NQ", "tradier", late)                                 # only after the open: not a session
            r.append_log("NQ", "tradier", dict(pre, version="bands-v1"))        # a v1 row belongs to band_width v1
            r.append_log("NQ", "tradier", dict(pre, inputs_by="2026-12-14T14:31:00+00:00"))   # started 9:20, done 9:31
            self.assertNotIn(("NQ", "tradier"), band_studies.band_sessions(Path(td)))

    def test_definitions_fix_their_rules_before_any_result(self):
        root = Path(__file__).resolve().parents[1] / "studies"
        bw = json.loads((root / "band_width" / "v2.json").read_text(encoding="utf-8"))
        v1 = json.loads((root / "band_width" / "v1.json").read_text(encoding="utf-8"))
        pf = json.loads((root / "pin_forecast" / "v1.json").read_text(encoding="utf-8"))
        self.assertEqual((bw["statistics"]["min_n"], pf["statistics"]["min_n"]), (40, 40))
        self.assertIn("never from the sample", bw["groups"]["cut_points"])
        self.assertEqual(bw["groups"]["cut_points"].split(" (as v1)")[0] + bw["groups"]["cut_points"].split(" (as v1)")[1],
                         v1["groups"]["cut_points"])                   # v2 changes the rows and the pick, not the groups
        self.assertIn("bands-v2", bw["inputs"]["bands"])
        self.assertIn("inputs_by", bw["inputs"]["bands"])
        self.assertIn("roll_week", bw["robustness"][0])
        self.assertEqual(set(pf["baselines"]), {"price_at_10", "most_oi", "round_strike"})


class Page(unittest.TestCase):
    def test_band_line_stripe_and_help(self):
        js = page_js()
        self.assertIn("${ckBandLine(bands, r, k.sigma)}", js)
        self.assertIn("const bands = ckReplay == null ? ckBandsOf(k) : null;", js)     # never on a replayed time
        self.assertIn("class BandStripe", js)
        self.assertIn("    ckBandStripe(bands, rows);", js)                             # after the chart redraws
        self.assertIn("<p><b>Band</b> (under a level", js)


if __name__ == "__main__":
    unittest.main()
