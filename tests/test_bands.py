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

from gexsys import bands as B, engine, levels, strike_vol  # noqa: E402
from gexsys.extras import compute_extras  # noqa: E402
from gexsys.models import OptionType  # noqa: E402
from gexsys.providers.common import merge_etf, on_own_forwards  # noqa: E402
from gexsys.providers.synthetic import make_chain  # noqa: E402
from gexsys.session import key_levels  # noqa: E402


def calc(n_strikes=40, dtes=(0, 1, 3, 7, 14, 30), forward=False, etf=False):
    snap = make_chain("SPX", dtes=dtes, n_strikes=n_strikes)
    if forward:                                   # IVs from the quotes, on the parity forward: the Tradier path
        snap = dataclasses.replace(snap, contracts=[c.but(iv=None, greeks_time=None) for c in snap.contracts])
    if etf:                                       # SPY's options beside them, on their own forwards, as gexsys/providers/tradier.py
        now, spy = snap.fetched_at, make_chain("SPY", dtes=dtes, n_strikes=n_strikes)
        cs, smiles, fits = on_own_forwards([c.but(iv=None, greeks_time=None) for c in spy.contracts], "SPY", spy.spot, now,
                                           now.astimezone(B.marketcal.NY).date(), snap.rate, 0.0)
        snap = dataclasses.replace(snap, etf_smiles=smiles, etf_fits=fits, etf_ratio=snap.spot / spy.spot, contracts=snap.contracts
                                   + merge_etf(snap.contracts, cs, snap.spot / spy.spot, "SPX", 100.0, etf_q=0.013))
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

    def test_forward_path_with_etf_options(self):
        P = self.check(n_strikes=60, forward=True, etf=True)
        self.assertTrue(P.etf.any() and P.fwd.all())

    def test_oi_factor_one_is_exact(self):
        snap, cfg, res, sm = calc(n_strikes=120)
        P = B.Prep(res, snap, cfg, sm)
        lv = B.run_draw(P, np.ones(len(P.rows)), None, None)
        self.assertEqual((lv["ZG"], lv["net"]), (res.zero_gamma, res.totals["net"]))


def drawing(P, sm, **kw):
    return B.Draws(P, kw.get("oi"), kw.get("ratio"), None, sm["extras"]["expected_move"]["daily_points"])


@NEEDS_NP
class Volatility(unittest.TestCase):
    """bands-v3: one price per quoted strike, and every other volatility from those as the engine has it."""
    @classmethod
    def setUpClass(cls):
        cls.snap, cls.cfg, cls.res, cls.sm = calc(n_strikes=60, forward=True, etf=True)
        cls.P = B.Prep(cls.res, cls.snap, cls.cfg, cls.sm)
        cls.D = drawing(cls.P, cls.sm)

    def test_matches_the_engines_solver(self):
        D = self.D
        u = np.random.Generator(np.random.PCG64(3)).uniform(D.qB, D.qA)
        v, ok = B.solve_iv(u, D.qF, D.qK, D.qT, D.qD, D.qC, D.qV)
        self.assertGreater(ok.mean(), 0.99)
        for i in np.nonzero(ok)[0]:
            ref = strike_vol.solve(float(u[i]), float(D.qF[i]), float(D.qK[i]), float(D.qT[i]), float(D.qD[i]), bool(D.qC[i]))
            self.assertIsNotNone(ref, i)
            self.assertLess(abs(v[i] - ref), 1e-8)

    def test_one_price_per_quoted_strike_by_expiration_root_and_strike(self):
        want = [(e, r, q[0]) for (r, e), s in sorted(self.res.smiles.items(), key=lambda x: (x[0][1], x[0][0])) for q in s.quotes]
        self.assertEqual(want, sorted(want))
        self.assertEqual([k for _, _, k in want], self.D.qK.tolist())
        iv = self.D.info["iv"]
        self.assertEqual(iv["quoted"], len(want))
        self.assertEqual(iv["etf_quoted"], sum(r == "SPY" for _, r, _ in want))
        self.assertTrue(0 < iv["etf_quoted"] < iv["quoted"])
        self.assertTrue((self.D.qC == (self.D.qK >= self.D.qF)).all())              # the out-of-the-money option

    def test_the_points_own_volatilities_give_the_point_back(self):
        """Quoted, between and beyond: the engine's volatility of every contract, from the quoted strikes' alone."""
        self.assertLess(float(np.abs(self.D.by_strike(self.D.qV) - self.P.vol).max()), 1e-13)
        kinds = {self.res.rows[i].iv_source for i in self.P.pr}
        self.assertTrue({"quote", "beyond"} <= kinds, kinds)

    def test_a_drawn_strike_moves_its_call_its_put_and_the_strikes_that_follow_it(self):
        P, D, k = self.P, self.D, strike_vol
        v = D.qV.copy()
        s = next(s for (r, e), s in sorted(self.res.smiles.items(), key=lambda x: (x[0][1], x[0][0])) if r != "SPY" and s.caps)
        key = next(x for x, y in self.res.smiles.items() if y is s)
        at = np.nonzero((D.qF == s.forward) & (D.qK == s.quotes[-1][0]))[0][0]
        v[at] += 0.03                                                     # the last quoted strike of this expiration
        vol = D.by_strike(v)
        ks = [q[0] for q in s.quotes]
        vs = [q[5] for q in s.quotes[:-1]] + [s.quotes[-1][5] + 0.03]
        seen = set()
        for j, i in enumerate(P.pr):
            c = P.rows[i].contract
            if (c.root, c.expiration) != key:
                self.assertAlmostEqual(vol[j], P.vol[j], places=13)
                continue
            strike = c.strike if c.own_strike is None else c.own_strike
            if strike in ks:
                want = vs[ks.index(strike)]
            else:
                want = sum(w * vs[n] for n, w in k.weights(ks, strike))
                if not ks[0] < strike < ks[-1]:
                    want = k.past_end(want, vs[0] if strike < ks[0] else vs[-1], s.caps.get(strike))
            self.assertAlmostEqual(vol[j], want, places=12)
            seen.add((strike == ks[-1], strike > ks[-1]))
        self.assertIn((True, False), seen)

    def test_an_expiration_read_off_its_sister_has_her_draws(self):
        """Before the open NDX's nearest expirations take QQQ's volatilities (strike_vol.lent): one market, one draw, never two."""
        smiles = self.res.smiles
        key, hers = next((k, ("SPY", k[1])) for k in sorted(smiles, key=lambda x: x[1]) if k[0] != "SPY" and ("SPY", k[1]) in smiles)
        own, mine = smiles[key], [r for r in self.res.rows if (r.contract.root, r.contract.expiration) == key]
        lent = strike_vol.lent(own, {r.contract.strike for r in mine}, hers, smiles[hers], own.forward, own.made_at)
        rows = [dataclasses.replace(r, iv=lent.vols[r.contract.strike][0]) if r in mine else r for r in self.res.rows]
        P = B.Prep(dataclasses.replace(self.res, smiles={**smiles, key: lent}, rows=rows), self.snap, self.cfg, self.sm)
        D, was = drawing(P, self.sm), self.D.info["iv"]
        self.assertEqual((D.info["iv"]["quoted"], D.info["iv"]["etf_quoted"]), (was["quoted"] - len(own.quotes), was["etf_quoted"]))
        self.assertLess(float(np.abs(D.by_strike(D.qV) - P.vol).max()), 1e-13)
        v, n = D.qV.copy(), len(lent.quotes) // 2
        at = np.nonzero((D.qF == smiles[hers].forward) & (D.qK == smiles[hers].quotes[n][0]))[0][0]
        v[at] += 0.03
        vol, ks = D.by_strike(v), [q[0] for q in lent.quotes]
        moved = set()
        for j, i in enumerate(P.pr):
            c = P.rows[i].contract
            if (c.root, c.expiration) != key:
                if (c.root, c.expiration) != hers:
                    self.assertAlmostEqual(vol[j], P.vol[j], places=13)
                continue
            w = sum(w for m, w in strike_vol.weights(ks, c.strike) if m == n)
            self.assertAlmostEqual(vol[j] - P.vol[j], 0.03 * w, places=9)
            moved.add(w > 0)
        self.assertEqual(moved, {True, False})

    def test_past_an_end_the_ask_the_floor_and_the_most_there_is(self):
        self.assertEqual(strike_vol.past_end(0.40, 0.20, 0.30), 0.30)     # its own ask allows no more
        self.assertEqual(strike_vol.past_end(0.40, 0.20, None), 0.40)
        self.assertEqual(strike_vol.past_end(0.05, 0.20, 0.30), 0.10)     # half of the end's
        self.assertEqual(strike_vol.past_end(9.0, 0.20, None), 5.0)

    def test_an_expiration_without_a_quote_is_held_and_counted(self):
        first = min(e for _, e in self.res.smiles)
        bare = {k: (strike_vol.Smile(s.forward, s.df, s.t, s.made_at, s.made_on) if k[1] == first else s) for k, s in self.res.smiles.items()}
        P = B.Prep(dataclasses.replace(self.res, smiles=bare), self.snap, self.cfg, self.sm)
        D = drawing(P, self.sm)
        gone = np.array([P.rows[i].contract.expiration == first for i in P.pr])
        self.assertEqual(D.info["iv"]["held"], int(gone.sum()))
        self.assertTrue((D.held == gone).all())
        ae = np.abs(P.e0[P.pr])
        self.assertAlmostEqual(D.info["iv"]["held_share"], ae[gone].sum() / ae.sum(), places=12)
        self.assertEqual(D.info["iv"]["held_share_nearest"], 1.0)
        vol = D.draw(np.random.default_rng(1), {"iv"})[2]
        self.assertTrue((vol[gone] == P.vol[gone]).all())
        self.assertGreater(float(np.abs(vol - P.vol)[~gone].max()), 1e-4)
        self.assertEqual(self.D.info["iv"]["held"], 0)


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

    def test_each_contracts_own_change_and_its_share(self):
        d, late = date(2026, 12, 10), date(2026, 12, 17)
        a = {("SPXW", d, 5805.0, True): 50.0, ("SPXW", d, 5800.0, True): 100.0, ("SPX", d, 5800.0, True): 50.0, ("SPXW", late, 5800.0, True): 7.0}
        b = {("SPXW", d, 5800.0, True): 300.0, ("SPXW", d, 5805.0, True): 60.0, ("SPX", d, 5800.0, True): 5.0,
             ("SPXW", d, 5810.0, True): 999.0, ("SPXW", d - timedelta(days=1), 5800.0, True): 3.0}
        ch = B.pair_changes(a, b, d, 5800.0, 58.0)
        ratio, share = ch[B.oi_key(True, 5800.0, 5800.0, 58.0, 0)]
        self.assertEqual(ratio.tolist(), [0.1, 3.0, 1.2])                  # by product, expiry and strike
        self.assertEqual(share.tolist(), [0.25, 0.75, 1.0])                # of the open interest on the first day
        self.assertEqual(len(ch), 1)                                       # only contracts with open interest on both days

    def test_a_bucket_keeps_its_total_and_each_contract_changes_as_a_real_one(self):
        snap, cfg, res, sm = calc(n_strikes=60)
        sig = sm["extras"]["expected_move"]["daily_points"]
        P = B.Prep(res, snap, cfg, sm)
        keys = np.array([B.oi_key(r.contract.option_type == OptionType.CALL, r.contract.strike, P.s, sig, r.dte) for r in P.rows])
        known = sorted(set(keys))[:-1]                                     # one bucket without a contract on both days
        ch = {k: (np.array([0.5, 2.0, 5.0]), np.array([0.3, 0.9, 1.0])) for k in known}
        hist = {"pairs": [{"from": "a", "to": "b", "factors": {k: 1.0 + 0.01 * i for i, k in enumerate(known)}, "changes": ch, "empty": 1}]}
        usual = {k: (1.0 + 0.01 * i) / (1.0 + 0.02 * i) for i, k in enumerate(known)}       # the bucket's change over it: 1 + 0.02 i
        with mock.patch.object(B, "usual_growth", lambda pairs: usual):
            D = B.Draws(P, hist, None, None, sig)
        f = D.draw(np.random.default_rng(3), {"oi"})[0]
        for i, k in enumerate(known):
            m = keys == k
            self.assertAlmostEqual((f[m] * P.oi0[m]).sum() / P.oi0[m].sum(), 1.0 + 0.02 * i, places=12)     # the bucket's own factor over its usual one
            r = f[m] / f[m].min()
            self.assertTrue(all(min(abs(x - y) for y in (1, 2.5, 4, 10)) < 1e-9 for x in r), r)             # and only real changes in it
        self.assertTrue((f[~np.isin(keys, known)] == 1.0).all())
        many = np.array([D.draw(np.random.default_rng(s), {"oi"})[0] for s in range(200)])
        big = many[:, keys == max(known, key=lambda k: (keys == k).sum())]
        x = big / big.min(axis=1, keepdims=True)
        x = x[x.max(axis=1) == 10]                                         # where all three were drawn
        self.assertAlmostEqual(float((x == 1).mean()), 0.3, delta=0.05)    # as often as their share of the open interest

    def test_a_buckets_usual_growth_is_taken_out(self):
        """29 Dec 2026: every session's options on their last day grew, so every draw had more open interest than the calculation and
        NQ's zero gamma lay outside its own band in most of a day's calculations."""
        g = B.usual_growth([{"factors": {"a": 2.0, "b": 3.0}}, {"factors": {"a": 8.0}}, {"factors": {"a": 4.0, "b": 12.0}}])
        self.assertAlmostEqual(g["a"], 4.0, places=12)                     # the geometric mean over the pairs that have the bucket
        self.assertAlmostEqual(g["b"], 6.0, places=12)
        snap, cfg, res, sm = calc(n_strikes=60)
        sig = sm["extras"]["expected_move"]["daily_points"]
        P = B.Prep(res, snap, cfg, sm)
        keys = np.array([B.oi_key(r.contract.option_type == OptionType.CALL, r.contract.strike, P.s, sig, r.dte) for r in P.rows])
        day0 = np.array([k.endswith("|0DTE") for k in keys])
        self.assertTrue(day0.any())
        same = np.array([1.0]), np.array([1.0])
        one = lambda grew: {"from": "a", "to": "b", "changes": {k: same for k in set(keys[day0])}, "empty": 0,
                            "factors": {k: grew * (1 if k[0] == "C" else 0.8) for k in set(keys[day0])}}
        D = B.Draws(P, {"pairs": [one(5.0), one(5.0)]}, None, None, sig)
        for s in range(4):                                                 # grew alike in every session: no doubt, so no change
            np.testing.assert_allclose(D.draw(np.random.default_rng(s), {"oi"})[0], 1.0, rtol=1e-12)
        D = B.Draws(P, {"pairs": [one(4.0), one(9.0), {**one(1.0), "factors": {}, "changes": {}}]}, None, None, sig)
        got = {round(float(D.draw(np.random.default_rng(s), {"oi"})[0][day0][0]), 9) for s in range(30)}
        self.assertEqual(got, {round(4 / 6, 9), 1.5, 1.0})                 # around no change; a pair without the bucket keeps 1

    def test_the_first_contract_whose_share_is_above_the_number(self):
        D = B.Draws.__new__(B.Draws)
        D.P, D.oi_b, D.oi_ix, D.oi_sum = mock.Mock(oi0=np.ones(4)), np.array(["a", "b"]), np.array([0, 0, 1, 1]), np.array([2.0, 2.0])
        D.oi_pairs = [D._oi_pair({"factors": {"a": 1.0, "b": 1.0}, "changes": {"a": (np.array([1.0, 3.0]), np.array([0.5, 1.0])),
                                                                           "b": (np.array([2.0, 6.0]), np.array([0.25, 1.0]))}}, {"a": 1.0, "b": 1.0})]
        rng = mock.Mock(integers=lambda n: 0, random=lambda n: np.array([0.5, 0.49, 0.25, 1 - 2 ** -53]))
        r = D._oi_draw(rng)
        self.assertEqual((r[0] / r[1], r[2] / r[3]), (3.0, 1.0))           # 0.5 is past the first one's share; the last stays in its bucket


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


@NEEDS_NP
class Row(unittest.TestCase):
    def test_a_row_says_its_version_roll_week_and_inputs_time(self):
        snap, cfg, res, sm = calc(n_strikes=40, forward=True)
        out = B.compute(res, snap, cfg, sm, "ES", n_draws=6, n_group=2, inputs_by=res.asof + timedelta(seconds=95))
        self.assertEqual(out["version"], "bands-v4")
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
            v4 = {"status": "ok", "version": "bands-v4"}
            pre = dict(v4, asof="2026-12-14T14:20:00+00:00", inputs_by="2026-12-14T14:22:00+00:00")   # 9:20 AM ET, a Monday
            late = dict(v4, asof="2026-12-14T15:00:00+00:00", inputs_by="2026-12-14T15:01:00+00:00")  # after the open
            r.append_log("ES", "tradier", pre)
            r.append_log("ES", "tradier", late)
            r.append_log("ES", "tradier", {"status": "unavailable", "asof": pre["asof"]})   # never logged
            lines = r.log_path("ES", "tradier", date(2026, 12, 14)).read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            self.assertEqual(band_studies.band_sessions(Path(td)), {("ES", "tradier"): ["2026-12-14"]})
            r.append_log("NQ", "tradier", late)                                 # only after the open: not a session
            r.append_log("NQ", "tradier", dict(pre, version="bands-v1"))        # an older row belongs to its own study
            r.append_log("NQ", "tradier", dict(pre, version="bands-v2"))
            r.append_log("NQ", "tradier", dict(pre, version="bands-v3"))
            r.append_log("NQ", "tradier", dict(pre, inputs_by="2026-12-14T14:31:00+00:00"))   # started 9:20, done 9:31
            self.assertNotIn(("NQ", "tradier"), band_studies.band_sessions(Path(td)))

    def test_definitions_fix_their_rules_before_any_result(self):
        root = Path(__file__).resolve().parents[1] / "studies"
        v1, v2, bw = (json.loads((root / "band_width" / f"v{n}.json").read_text(encoding="utf-8")) for n in (1, 2, 3))
        pf = json.loads((root / "pin_forecast" / "v1.json").read_text(encoding="utf-8"))
        self.assertEqual((bw["statistics"]["min_n"], pf["statistics"]["min_n"]), (40, 40))
        self.assertIn("never from the sample", bw["groups"]["cut_points"])
        self.assertEqual(v2["groups"]["cut_points"].replace(" (as v1)", ""), v1["groups"]["cut_points"])    # v2 changed the rows and the pick
        self.assertIn("bands-v2", v2["inputs"]["bands"])
        self.assertIn("bands-v3", bw["inputs"]["bands"])               # v3 the rows and the groups, not how a touch is graded
        self.assertEqual({k for k in bw["inputs"] if bw["inputs"][k] != v2["inputs"][k]}, {"bands", "rules"})
        v4 = json.loads((root / "band_width" / "v4.json").read_text(encoding="utf-8"))
        self.assertIn(B.VERSION + " only", v4["inputs"]["bands"])      # v4 the rows and the groups again, nothing of the grading
        self.assertEqual({k for k in v4["inputs"] if v4["inputs"][k] != bw["inputs"][k]}, {"bands", "rules", "levels"})
        self.assertTrue(v4["inputs"]["levels"].startswith(bw["inputs"]["levels"] + "; a wall the row marks as held "))      # the one thing left out more
        self.assertEqual({k: v for k, v in v4["statistics"].items() if k != "interval"}, {k: v for k, v in bw["statistics"].items() if k != "interval"})
        self.assertIn("never from the sample", v4["groups"]["cut_points"])
        self.assertEqual(v4["first_session"], "2026-12-30")
        self.assertIn("ended on 29 Dec 2026, ungraded", v4["supersedes"])
        self.assertIn("inputs_by", bw["inputs"]["bands"])
        self.assertIn("roll_week", bw["robustness"][0])
        self.assertEqual(set(pf["baselines"]), {"price_at_10", "most_oi", "round_strike"})


class Page(unittest.TestCase):
    def test_a_band_is_told_at_its_level_and_explained(self):
        """Since 28 Dec 2026 in the words a level shows when pointed at, in the ladder and on the chart: a line of text under each level and a stripe at the chart's edge were too much."""
        js = page_js()
        self.assertIn('since ? `A level has stood here since ${tmET(since)} ET.` : "", ckBandTip(bands, r, k.sigma)]', js)
        self.assertIn("const bands = ckReplay == null ? ckBandsOf(k) : null;", js)     # never on a replayed time
        self.assertIn("ckFacts(k, q, ckReplay == null ? ckBandsOf(k) : null)", js)
        self.assertIn("<p><b>Band</b> (point at a level", js)


if __name__ == "__main__":
    unittest.main()
