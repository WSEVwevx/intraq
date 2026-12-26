"""tools/verify_tradier.py: its own pricing, its tolerances, and a whole recount on a tiny saved pass."""
import gzip
import hashlib
import json
import math
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import verify_tradier as V  # noqa: E402

UTC = timezone.utc


def save(folder: Path, name: str, t: datetime, path: str, params: dict, body: dict):
    b = json.dumps(body).encode()
    h = {"fetched_at": t.isoformat(), "path": path, "params": params, "status": 200, "sha256": hashlib.sha256(b).hexdigest()}
    (folder / name).write_bytes(gzip.compress(json.dumps(h).encode() + b"\n" + b))


class Pricing(unittest.TestCase):
    def test_the_solver_returns_the_vol_it_was_priced_at(self):
        for call, k in ((True, 7300.0), (False, 7100.0), (True, 7200.0)):
            p = V.bsm(call, 7200.0, k, 0.02, 0.04, 0.013, 0.22)
            self.assertAlmostEqual(V.solve(call, p, 7200.0, k, 0.02, 0.04, 0.013), 0.22, places=6)

    def test_a_mid_below_intrinsic_is_refused(self):
        self.assertIsNone(V.solve(True, 150.0, 7200.0, 7000.0, 0.01, 0.04, 0.013))

    def test_gamma_matches_a_finite_difference_of_the_price(self):
        h, s, k, t, v = 0.5, 7200.0, 7250.0, 0.05, 0.2
        fd = (V.bsm(True, s + h, k, t, 0.04, 0.013, v) - 2 * V.bsm(True, s, k, t, 0.04, 0.013, v)
              + V.bsm(True, s - h, k, t, 0.04, 0.013, v)) / (h * h)
        self.assertAlmostEqual(V.gamma(s, k, t, 0.04, 0.013, v), fd, delta=1e-7)


class Tolerances(unittest.TestCase):
    def mine(self, **kw):
        m = {"ref": 7200.0, "net": -1e9, "call_wall": 7300.0, "put_wall": 7000.0, "zero_gamma": 7250.0}
        m.update(kw)
        return m

    def app(self, **kw):
        a = {"ref_price": 7200.0, "net": -1e9, "call_wall": {"price": 7300.0}, "put_wall": {"price": 7000.0},
             "zero_gamma": {"price": 7250.0}}
        a.update(kw)
        return a

    def test_net_within_half_a_percent_and_zero_gamma_within_one_grid_step(self):
        # 13 Dec 2026: 0.5% and 0.05% of price (one step of the 201-point grid: 3.6 points at 7,200), were 2% and 0.3%
        self.assertTrue(all(ok for _, ok, _ in V.compare(self.app(net=-1.0049e9), self.mine())))
        self.assertFalse(dict((n, ok) for n, ok, _ in V.compare(self.app(net=-1.0051e9), self.mine()))["net"])
        self.assertTrue(dict((n, ok) for n, ok, _ in V.compare(self.app(zero_gamma={"price": 7253.5}), self.mine()))["zero_gamma"])
        self.assertFalse(dict((n, ok) for n, ok, _ in V.compare(self.app(zero_gamma={"price": 7253.7}), self.mine()))["zero_gamma"])

    def test_walls_and_the_reference_are_exact(self):
        r = dict((n, ok) for n, ok, _ in V.compare(self.app(call_wall={"price": 7305.0}, ref_price=7200.02), self.mine()))
        self.assertFalse(r["call_wall"])
        self.assertFalse(r["reference"])


class TheHeatmap(unittest.TestCase):
    """26 Dec 2026: the heatmap's rows and strikes were the only per-strike numbers on a page that no recount touched."""
    MINE = {7180.0: 40e6, 7195.0: -100e6, 7200.0: 700e6, 7205.0: 300e6, 7211.0: 5e6, 9000.0: 9e9}       # 9000 is outside the rows

    def heat(self, **kw):
        # rows 10 points wide from 7180: 7195 and 7205 lie on an edge and go to the even row beside it, as Python rounds
        return {"base": 7180, "w": 10, "v": [40.0, 0.0, 900.0, 5.0], "k": [7180, 7195, 7200, 7205], "g": [40.0, -100.0, 700.0, 300.0], **kw}

    def test_a_right_one_passes(self):
        ok, text = V.heat_ok(self.heat(), self.MINE)
        self.assertTrue(ok, text)
        self.assertIn("4 strikes, 0.00%; largest left out 0.71%", text)                   # 7211: 5 of 700
        self.assertTrue(V.heat_ok({k: v for k, v in self.heat().items() if k not in "kg"}, self.MINE)[0])      # one saved before had rows only

    def test_a_wrong_row_strike_or_a_missing_one_fails(self):
        self.assertFalse(V.heat_ok(self.heat(v=[40.0, 0.0, 906.0, 5.0]), self.MINE)[0])
        self.assertFalse(V.heat_ok(self.heat(g=[40.0, -100.0, 700.0, 296.0]), self.MINE)[0])
        self.assertFalse(V.heat_ok(self.heat(k=[7180, 7195, 7200, 7206]), self.MINE)[0])                       # not a strike
        self.assertFalse(V.heat_ok(self.heat(k=[7180, 7200, 7205], g=[40.0, 700.0, 300.0]), self.MINE)[0])     # 7195 left out
        self.assertFalse(V.heat_ok(self.heat(g=[40.0, 100.0, 700.0, 300.0]), self.MINE)[0])                    # its sign


class WholePass(unittest.TestCase):
    def test_a_tiny_pass_recounts_by_hand(self):
        asof = datetime(2026, 12, 7, 16, 0, 0, tzinfo=UTC)          # Monday 11:00 ET, the session
        exp = "2026-12-11"
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp)
            save(f, "a.gz", asof, "/v1/markets/quotes", {"symbols": "SPX,SPY"},
                 {"quotes": {"quote": [{"symbol": "SPX", "last": 7200.0}, {"symbol": "SPY", "last": 720.0}]}})
            call = {"root_symbol": "SPXW", "option_type": "call", "strike": 7300.0, "expiration_date": exp,
                    "open_interest": 1000, "contract_size": 100, "bid": None, "ask": None, "greeks": {"mid_iv": 0.2}}
            put = dict(call, option_type="put", strike=7100.0, open_interest=2000, greeks={"mid_iv": 0.25})
            itm = dict(call, strike=7100.0, open_interest=500, greeks={})          # no IV: borrows the put's at 7100
            save(f, "b.gz", asof, "/v1/markets/options/chains", {"symbol": "SPX", "expiration": exp},
                 {"options": {"option": [call, put, itm]}})
            out = V.recount(f, "ES", asof)
        from gexsys import marketcal
        t = (marketcal.option_expiry_time(datetime(2026, 12, 11).date(), "SPXW") - asof).total_seconds() / V.YEAR
        g = lambda k, v: V.gamma(7200.0, k, t, 0.04, 0.013, v) * 7200.0 ** 2 * 0.01 * 100
        want = 1000 * g(7300, 0.2) - 2000 * g(7100, 0.25) + 500 * g(7100, 0.25)
        self.assertAlmostEqual(out["net"], want, delta=abs(want) * 1e-9)
        self.assertEqual((out["call_wall"], out["put_wall"], out["borrowed"]), (7300.0, 7100.0, 1))
        self.assertTrue(math.isfinite(out["ref"]))
        self.assertEqual(sorted(out["strikes"]), [7100.0, 7300.0])                         # the call and the put of one strike together
        self.assertAlmostEqual(out["strikes"][7100.0], -2000 * g(7100, 0.25) + 500 * g(7100, 0.25), delta=abs(want) * 1e-9)


class ForwardPass(unittest.TestCase):
    """recount_forward on a same-day chain priced with a known forward F and discount: the reference is F (not the
    quoted index price), every IV is the one it was priced at, and the SPY option sits at strike x F / SPY."""

    def test_a_chain_answered_after_its_expiry_is_left_out(self):
        asof = datetime(2026, 12, 7, 20, 59, 57, tzinfo=UTC)        # 3:59:57 PM ET, the 0DTE expires at 4:00 PM
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp)
            save(f, "a.gz", asof, "/v1/markets/quotes", {"symbols": "SPX,SPY"},
                 {"quotes": {"quote": [{"symbol": "SPX", "last": 7200.0}, {"symbol": "SPY", "last": 720.0}]}})
            leg = {"root_symbol": "SPXW", "option_type": "call", "strike": 7200.0, "expiration_date": "2026-12-07",
                   "open_interest": 1000, "contract_size": 100, "bid": None, "ask": None, "greeks": {"mid_iv": 0.2}}
            save(f, "b.gz", asof, "/v1/markets/options/chains", {"symbol": "SPX", "expiration": "2026-12-07"},
                 {"options": {"option": [leg]}})
            self.assertNotEqual(V.recount(f, "ES", asof)["net"], 0.0)      # answered 3:59:57 PM: priced
            save(f, "b.gz", datetime(2026, 12, 7, 21, 0, 19, tzinfo=UTC), "/v1/markets/options/chains",
                 {"symbol": "SPX", "expiration": "2026-12-07"}, {"options": {"option": [leg]}})
            self.assertEqual(V.recount(f, "ES", asof)["net"], 0.0)         # answered 4:00:19 PM: left out

    def test_the_basket_is_45_days_by_the_time_left_as_the_engine(self):
        """An expiry 45 calendar days out is in the basket only while at most 45 x 24 h remain to its settlement
        (gexsys/engine.py select_basket). 18 Dec 2026, 3:59:30 PM ET: SPXW 1 Feb 2027 was 45 days and 30 s away;
        counted by date, the recount kept its fit, which moved the short rate and the ES reference 0.03 pt."""
        from gexsys import config as gconfig, engine as E, marketcal
        exp = marketcal.option_expiry_time(datetime(2027, 2, 1).date(), "SPXW")          # 4:00 PM ET
        self.assertEqual(gconfig.load(Path(__file__).resolve().parents[1] / "configs" / "free_es.json").engine.max_dte, V.MAX_DTE)
        leg = {"root_symbol": "SPXW", "option_type": "call", "strike": 7200.0, "expiration_date": "2027-02-01",
               "open_interest": 1000, "contract_size": 100, "bid": None, "ask": None, "greeks": {"mid_iv": 0.2}}
        for secs, kept in ((30, False), (-30, True)):
            asof = exp - timedelta(days=45) - timedelta(seconds=secs)       # 45 days and 30 s before / 30 s after
            with tempfile.TemporaryDirectory() as tmp:
                f = Path(tmp)
                save(f, "a.gz", asof, "/v1/markets/quotes", {"symbols": "SPX,SPY"},
                     {"quotes": {"quote": [{"symbol": "SPX", "last": 7200.0}, {"symbol": "SPY", "last": 720.0}]}})
                save(f, "b.gz", asof, "/v1/markets/options/chains", {"symbol": "SPX", "expiration": "2027-02-01"},
                     {"options": {"option": [leg]}})
                for fn in (V.recount, V.recount_forward):
                    self.assertEqual(fn(f, "ES", asof)["net"] != 0.0, kept, (fn.__name__, secs))
            dte = (exp - asof).total_seconds() / 86400.0                     # the engine's own test, the same answer
            self.assertEqual(dte <= V.MAX_DTE + 1e-9, kept)
            self.assertIn("dte <= cfg.max_dte + 1e-9", Path(E.__file__).read_text(encoding="utf-8"))

    def test_a_tiny_forward_pass(self):
        from gexsys import marketcal
        asof = datetime(2026, 12, 7, 16, 0, 0, tzinfo=UTC)          # Monday 11:00 ET
        exp = marketcal.option_expiry_time(datetime(2026, 12, 7).date(), "SPXW")
        t = (exp - asof).total_seconds() / V.YEAR
        f, df, vol = 7210.0, math.exp(-0.04 * t), 0.30
        opts = []
        for k in range(7150, 7275, 25):
            for call in (True, False):
                mid = V.black(call, f, float(k), t, df, vol)
                if mid < 0.2:
                    continue
                opts.append({"root_symbol": "SPXW", "option_type": "call" if call else "put", "strike": float(k),
                             "expiration_date": "2026-12-07", "open_interest": 100 + k % 7, "contract_size": 100,
                             "bid": mid - 0.05, "ask": mid + 0.05, "greeks": {}})
        spy = {"root_symbol": "SPY", "option_type": "call", "strike": 725.0, "expiration_date": "2026-12-07",
               "open_interest": 1000, "contract_size": 100, "bid": None, "ask": None, "greeks": {"mid_iv": 0.2}}
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            save(d, "a.gz", asof, "/v1/markets/quotes", {"symbols": "SPX,SPY"},
                 {"quotes": {"quote": [{"symbol": "SPX", "last": 7230.0}, {"symbol": "SPY", "last": 720.0}]}})
            save(d, "b.gz", asof, "/v1/markets/options/chains", {"symbol": "SPX", "expiration": "2026-12-07"},
                 {"options": {"option": opts}})
            save(d, "c.gz", asof, "/v1/markets/options/chains", {"symbol": "SPY", "expiration": "2026-12-07"},
                 {"options": {"option": [spy]}})
            out = V.recount_forward(d, "ES", asof)
        self.assertLess(abs(out["ref"] - f), 1e-6)                   # the quoted 7230 is not the reference
        self.assertEqual(out["fits"], 1)
        # by hand: index contracts on the forward (cc = 1 at the reference), the SPY call by BSM at the reference
        sv = vol * math.sqrt(t)
        g = lambda k: df * math.exp(-0.5 * ((math.log(f / k) + 0.5 * sv * sv) / sv) ** 2) / (V.SQ2PI * f * sv)
        want = sum((1 if o["option_type"] == "call" else -1) * o["open_interest"] * g(o["strike"]) * 100 * f * f * 0.01
                   for o in opts)
        ratio = f / 720.0
        want += 1000 / ratio * V.gamma(f, 725.0 * ratio, t, 0.04, V.div("SPY"), 0.2) * 100 * f * f * 0.01
        self.assertAlmostEqual(out["net"], want, delta=abs(want) * 1e-6)


class AsleepOptions(unittest.TestCase):
    """NDX options do not trade at night: the close's IVs, gamma priced where the futures are (23 Dec 2026, 6:31 PM ET)."""

    def recount(self, forward, close=27000.0):
        from gexsys import marketcal
        asof = datetime(2026, 12, 8, 0, 0, 0, tzinfo=UTC)            # Monday 7 PM ET
        exp = marketcal.option_expiry_time(datetime(2026, 12, 11).date(), "NDXP")
        self.t = (exp - asof).total_seconds() / V.YEAR
        opt = {"root_symbol": "NDXP", "option_type": "call", "strike": 27100.0, "expiration_date": "2026-12-11", "open_interest": 50,
               "contract_size": 100, "bid": None, "ask": None, "greeks": {"mid_iv": 0.2}}
        pairs = [dict(opt, strike=k, option_type=c, open_interest=1e-9, greeks={"mid_iv": iv}) for k, iv in ((27000.0, 0.3), (27275.0, 0.1)) for c in ("call", "put")]
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            save(d, "a.gz", asof, "/v1/markets/quotes", {"symbols": "NDX,QQQ"},
                 {"quotes": {"quote": [{"symbol": "NDX", "last": 26800.0, "close": close}, {"symbol": "QQQ", "last": 650.0}]}})
            save(d, "b.gz", asof, "/v1/markets/options/chains", {"symbol": "NDX", "expiration": "2026-12-11"},
                 {"options": {"option": [opt] + pairs}})
            return V.recount_forward(d, "NQ", asof, {"forward": forward})

    def test_gamma_is_priced_at_the_futures_with_the_closes_vol(self):
        out = self.recount({"options_live": False, "quoted_price": 27000.0, "moved_futures": 27540.0, "moved_basis": 1.01})
        at = 27540.0 / 1.01
        self.assertAlmostEqual(out["ref"], at, places=9)
        want = 50 * V.gamma(at, 27100.0, self.t, V.rate(), V.div("NDX"), 0.2) * 100 * at * at * 0.01
        self.assertAlmostEqual(out["net"], want, delta=want * 1e-9)
        # these quotes are the close's: at the money is the strike at 27,000, not the one at the futures' 27,267
        self.assertEqual(out["index"], 27000.0)
        self.assertAlmostEqual(list(out["atm"].values())[0], 0.3 ** 2 * 4 / 365, places=12)          # counted from the close

    def test_without_a_futures_price_it_stays_at_the_close(self):
        self.assertEqual(self.recount({"options_live": False, "quoted_price": 26999.0})["ref"], 27000.0)      # Tradier's own close
        self.assertEqual(self.recount({"options_live": False, "quoted_price": 26999.0}, close=None)["ref"], 26999.0)     # not posted yet


class SecondsBeforeExpiry(unittest.TestCase):
    """The IV order of docs/METHODOLOGY.md on the forward path's old (BSM) leg, 3 s before a 0DTE expiry (T floored
    at 60 s), where many quoted mids cannot pin a vol: a refused solve borrows linearly in strike from the same root
    and expiry; never the vendor's IV, never the nearest strike's (7 Dec 2026, 3:59:57 PM ET: NQ 3.3% off)."""
    ASOF = datetime(2026, 12, 7, 20, 59, 57, tzinfo=UTC)

    def net(self, opts):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            save(d, "a.gz", self.ASOF, "/v1/markets/quotes", {"symbols": "SPX,SPY"},
                 {"quotes": {"quote": [{"symbol": "SPX", "last": 7200.0}, {"symbol": "SPY", "last": 720.0}]}})
            listed = dict(self.opt("call", 7200.0, 0), root_symbol="SPXW")         # an index strike, nothing else
            save(d, "b.gz", self.ASOF, "/v1/markets/options/chains", {"symbol": "SPX", "expiration": "2026-12-07"},
                 {"options": {"option": [listed]}})
            save(d, "c.gz", self.ASOF, "/v1/markets/options/chains", {"symbol": "SPY", "expiration": "2026-12-07"},
                 {"options": {"option": opts}})
            return V.recount_forward(d, "ES", self.ASOF)

    @staticmethod
    def opt(kind, k, oi, bid=None, ask=None, ven=None):
        return {"root_symbol": "SPY", "option_type": kind, "strike": k, "expiration_date": "2026-12-07",
                "open_interest": oi, "contract_size": 100, "bid": bid, "ask": ask,
                "greeks": {"mid_iv": ven} if ven else {}}

    @staticmethod
    def want(k, iv, oi):
        """A put's exposure by hand: no index fit, so the reference is 7200 and the ratio 7200 / 720 = 10."""
        ratio = 10.0
        return -oi / ratio * V.gamma(7200.0, k * ratio, 60.0 / V.YEAR, V.rate(), V.div("SPY"), iv) * 100 * 7200.0 ** 2 * 0.01

    def test_a_mid_below_intrinsic_borrows_linearly_not_the_nearest_strike(self):
        self.assertIsNone(V.solve(False, 0.45, 720.0, 720.5, 60.0 / V.YEAR, V.rate(), V.div("SPY")))   # intrinsic 0.5
        out = self.net([self.opt("call", 715.0, 0, ven=0.30), self.opt("call", 725.0, 0, ven=0.50),   # the smile
                        self.opt("put", 720.5, 1000, 0.40, 0.50, ven=0.90)])
        want = self.want(720.5, 0.30 + 0.20 * 5.5 / 10, 1000)   # 0.41; the nearest strike (725) gives 0.50, the vendor 0.90
        self.assertAlmostEqual(out["net"], want, delta=abs(want) * 1e-9)
        self.assertEqual(out["borrowed"], 1)

    def test_a_mid_half_a_cent_cannot_pin_is_refused(self):
        t, mid = 60.0 / V.YEAR, 0.015
        self.assertIsNotNone(V.solve_on(lambda v: V.bsm(False, 720.0, 712.0, t, V.rate(), V.div("SPY"), v), mid))
        self.assertIsNone(V.solve(False, mid, 720.0, 712.0, t, V.rate(), V.div("SPY")))   # a vol exists, not pinned
        out = self.net([self.opt("put", 715.0, 0, ven=0.30), self.opt("put", 725.0, 0, ven=0.50),
                        self.opt("put", 712.0, 1000, 0.01, 0.02, ven=0.90)])
        want = self.want(712.0, 0.30, 1000)                           # below the smile's lowest strike: its IV
        self.assertAlmostEqual(out["net"], want, delta=abs(want) * 1e-9)


class ShortRate(unittest.TestCase):
    """forward_fits: the short expiries' rate is the median implied rate of the long fits that pass V6 and V7
    (gexsys/parity.py rate_curve), not their mean."""
    S = 20000.0

    def legs(self, r, days, noise=0.0):
        """Exact parity C - P = DF (F - K) at 13 strikes within 2% of F, spreads 0.2, plus +-noise on C - P."""
        df = math.exp(-r * days / 365.0)
        return {float(k): {"C": (400.0 + df * (self.S - k) + noise * (-1) ** i, 0.2), "P": (400.0, 0.2)}
                for i, k in enumerate(range(int(self.S) - 300, int(self.S) + 301, 50))}

    def test_the_median_of_the_kept_long_rates(self):
        spec = {"a": (0.042, 40), "b": (0.040, 45), "c": (0.0345, 50)}
        fits, rr, _ = V.forward_fits({n: self.legs(r, d) for n, (r, d) in spec.items()},
                                  {n: d / 365.0 for n, (_, d) in spec.items()}, self.S, 0.04)
        self.assertAlmostEqual(rr, 0.040, places=9)                  # the mean would be 0.0388
        self.assertEqual(len(fits), 3)

    def test_v6_drops_a_long_fit_whose_residuals_exceed_half_the_spread(self):
        _, kept, _ = V.forward_fits({"d": self.legs(0.05, 55)}, {"d": 55 / 365.0}, self.S, 0.04)
        self.assertAlmostEqual(kept, 0.05, places=9)                 # clean: kept (V7: within 1.5 points of 4%)
        _, noisy, _ = V.forward_fits({"d": self.legs(0.05, 55, noise=2.0)}, {"d": 55 / 365.0}, self.S, 0.04)
        self.assertEqual(noisy, 0.04)                                 # RMS 2 > half of 0.4: dropped, the fallback rate

    def test_v6_drops_a_short_fit_too(self):
        clean, *_ = V.forward_fits({"e": self.legs(0.04, 1)}, {"e": 1 / 365.0}, self.S, 0.04)
        self.assertAlmostEqual(clean["e"][0], self.S, places=6)       # F = K + (C - P) / DF at every strike
        noisy, *_ = V.forward_fits({"e": self.legs(0.04, 1, noise=2.0)}, {"e": 1 / 365.0}, self.S, 0.04)
        self.assertNotIn("e", noisy)                                  # no fit: the old path, as gexsys/parity.py


class RulesAge(unittest.TestCase):
    """A pass saved before the newest rule change was made by older code; it is a SKIP, never a mismatch or a pass."""
    def pass_at(self, asof):
        d = Path(tempfile.mkdtemp()); s = d / "snapshots" / "NQ-TRADIER" / "20261207"; s.mkdir(parents=True)
        (s / "205957_1.json").write_text(json.dumps({"asof": asof.isoformat(), "provider": "TRADIER", "status": "OK"}), encoding="utf-8")
        return d

    def test_an_old_pass_is_skipped(self):
        import contextlib, io
        base, buf = self.pass_at(datetime(2026, 12, 7, 20, 59, 57, tzinfo=UTC)), io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = V.main(["--market", "NQ", "--base", str(base)])
        self.assertEqual(rc, 0)
        self.assertIn("SKIP NQ", buf.getvalue()); self.assertIn("NOTHING TO CHECK", buf.getvalue())
        self.assertNotIn("ALL MATCH", buf.getvalue())

    def test_the_cutoff_is_the_last_rule_change(self):
        self.assertEqual(V.RULES_SINCE, datetime(2026, 12, 24, 22, 30, 0, tzinfo=UTC))      # the morning's QQQ quotes, ES's evening price, 24 Dec

    def test_a_failed_call_is_handled_as_the_app_handles_it(self):
        # 7 Dec 2026: Tradier's gateway answered 504 (an HTML page) for one chain call of two passes
        self.assertTrue(V.failed_legs({("NDX", "2026-12-14"): "a.gz", ("QQQ", "2026-12-14"): None}, "NDX", "QQQ"))
        self.assertFalse(V.failed_legs({("NDX", "2026-12-14"): "a.gz", ("QQQ", "2026-12-14"): "b.gz"}, "NDX", "QQQ"))
        with self.assertRaises(LookupError):
            V.failed_legs({("SPX", "2026-12-07"): None, ("SPY", "2026-12-07"): "b.gz"}, "SPX", "SPY")

    def test_a_change_to_the_rules_is_never_left_unseen(self):
        # verify-all 1.4: the code that makes the Tradier levels is hashed next to RULES_SINCE. A change to it fails
        # here until someone recounts the newest saved session on the new code (tools/replay_recount.py) and either
        # sets RULES_HASH (still a match) or fixes the recount and moves RULES_SINCE (the rule changed)
        self.assertEqual(V.rules_hash(), V.RULES_HASH,
                         "the code behind the Tradier levels changed: run python tools/replay_recount.py; if it is "
                         "ALL MATCH set RULES_HASH = rules_hash(), else fix tools/verify_tradier.py and move RULES_SINCE")

    def test_the_hash_ignores_comments_docstrings_and_layout_but_not_code(self):
        import shutil
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        here = Path(V.__file__).resolve().parent.parent
        for name in V.RULE_FILES:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(here / name, root / name)
        base = V.rules_hash(root)
        f = root / "gexsys/levels.py"
        src = f.read_text(encoding="utf-8")
        f.write_text('"""another docstring"""\n# a new comment\n\n' + src.replace("\n", "\r\n"), encoding="utf-8")
        self.assertEqual(V.rules_hash(root), base)
        f.write_text(src + "\nRANK_EXTRA = 1\n", encoding="utf-8")
        self.assertNotEqual(V.rules_hash(root), base)

    def test_any_age_recounts_it_anyway(self):
        import contextlib, io
        base, buf = self.pass_at(datetime(2026, 12, 7, 20, 59, 57, tzinfo=UTC)), io.StringIO()
        with contextlib.redirect_stdout(buf):
            V.main(["--market", "NQ", "--base", str(base), "--any-age"])
        self.assertNotIn("SKIP NQ", buf.getvalue())                  # it tried: no raw responses here, so a FAIL


if __name__ == "__main__":
    unittest.main()
