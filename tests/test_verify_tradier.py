"""tools/verify_tradier.py: its own pricing, its tolerances, and a whole recount on a tiny saved pass."""
import gzip
import hashlib
import json
import math
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import NormalDist

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import verify_tradier as V  # noqa: E402
from gexsys import marketcal  # noqa: E402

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

    def test_a_strike_halfway_is_taken_by_the_rule_the_profile_names(self):
        # 29 Dec 2026: halves always go up. 7195 stays with 7200, 7205 goes to 7210; the same rows by the other rule are wrong, each way
        up = dict(half="up", v=[40.0, 0.0, 600.0, 305.0])
        ok, text = V.heat_ok(self.heat(**up), self.MINE)
        self.assertTrue(ok, text)
        self.assertFalse(V.heat_ok(self.heat(half="up"), self.MINE)[0])
        self.assertFalse(V.heat_ok(self.heat(v=up["v"]), self.MINE)[0])
        self.assertFalse(V.heat_ok(self.heat(**{**up, "half": "down"}), self.MINE)[0])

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


class WhatIsPriced(unittest.TestCase):
    """Which of a pass's answers count, before and on the forward path."""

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

    def test_an_expiry_of_the_day_counts_only_when_the_pass_itself_asked_for_it(self):
        """30 Dec 2026, 11:12 PM ET: the app, started again that evening, no longer had the strikes of the expiry that ended at 4 PM."""
        with tempfile.TemporaryDirectory() as tmp:
            folder, at = Path(tmp), datetime(2026, 12, 31, 4, 12, tzinfo=UTC)
            def call(name, t, day):
                save(folder, name, t, "/v1/markets/options/chains", {"symbol": "NDX", "expiration": day}, {"options": None})
            for i, t in enumerate((at - timedelta(minutes=12), at)):
                save(folder, f"{i}0.gz", t, "/v1/markets/quotes", {"symbols": "NDX,QQQ"}, {})
                call(f"{i}1.gz", t + timedelta(seconds=1), "2026-12-31")
            for i, day in enumerate(("2026-12-30", "2027-01-15")):
                call(f"02{i}.gz", at - timedelta(minutes=11), day)
            quotes, chains = V.pass_files(folder, at)
            self.assertEqual((quotes, chains), ("10.gz", {("NDX", "2026-12-31"): "11.gz", ("NDX", "2027-01-15"): "021.gz"}))
            call("12.gz", at + timedelta(seconds=2), "2026-12-30")                       # an app that ran on still asks for it: its strikes count
            self.assertEqual(V.pass_files(folder, at)[1][("NDX", "2026-12-30")], "12.gz")

    def test_a_session_has_one_set_of_expirations(self):
        """What settles by the opening bell of the date 45 days after the session's, and a session starts at 5:00 PM ET the evening before
        (docs/METHODOLOGY.md 6, since 27 Dec 2026; before, the AM-settled monthly came in at the bell itself, on a Tuesday)."""
        feb, jan = date(2027, 2, 1), date(2027, 1, 15)
        for root, exp, asof, kept in (("SPXW", feb, when(2026, 12, 18, 10), False), ("SPXW", feb, when(2026, 12, 18, 16, 59), False),
                                      ("SPXW", feb, when(2026, 12, 18, 17, 1), True), ("SPXW", feb, when(2026, 12, 19, 11), True),     # Saturday: Monday's
                                      ("SPX", jan, when(2026, 11, 30, 16, 59), False), ("SPX", jan, when(2026, 11, 30, 17, 1), True),
                                      ("SPX", jan, when(2026, 12, 1, 9, 29), True), ("SPXW", jan, when(2026, 12, 1, 15), False)):
            leg = {"root_symbol": root, "option_type": "call", "strike": 7200.0, "expiration_date": exp.isoformat(),
                   "open_interest": 1000, "contract_size": 100, "bid": None, "ask": None, "greeks": {"mid_iv": 0.2}}
            out = Book(self, "ES").add(asof, 7200.0, 720.0, [leg]).recount(asof)
            self.assertEqual((out["net"] != 0.0, out["basket"]), (kept, [exp.isoformat()] if kept else []), (root, asof))

    def test_an_older_pass_counts_its_45_days_from_the_pass(self):
        """A pass without a forward block: an expiry was in the basket only while at most 45 x 24 h remained to its settlement.
        18 Dec 2026, 3:59:30 PM ET: SPXW 1 Feb 2027 was 45 days and 30 s away."""
        from gexsys import config as gconfig, marketcal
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
                self.assertEqual(V.recount(f, "ES", asof)["net"] != 0.0, kept, secs)
            dte = (exp - asof).total_seconds() / 86400.0                     # the engine's own test until 27 Dec 2026, the same answer
            self.assertEqual(dte <= V.MAX_DTE + 1e-9, kept)

def when(y, mo, d, h, mi=0, s=0) -> datetime:
    """A New York time."""
    return datetime(y, mo, d, h, mi, s, tzinfo=marketcal.NY).astimezone(UTC)


def left(day: date, root: str, at: datetime) -> float:
    return max((marketcal.option_expiry_time(day, root) - at).total_seconds(), 60.0) / V.YEAR


def smile(k, f):
    return 0.2 - 0.3 * (k - f) / f


def wide(k, f):
    return smile(k, f) + 0.05


def quotes(root, day, at, f, ks, rate=0.04, vol=smile, spread=None, made=None, stamp=None, **over) -> list:
    """Both options of every strike, quoted around the Black price on the forward f, the discount of `rate` and vol(strike, f).
    Their open interest differs from strike to strike and from call to put: a net of nothing would prove nothing.
    at: the pass; made: when the quotes were made (the pass, if not given); stamp: the bid's time stamp (made's)."""
    t, spread = left(day, root, made or at), spread or (0.01 if root in ("SPY", "QQQ") else 0.05)
    out = []
    for k in ks:
        for call in (True, False):
            mid = V.black(call, f, float(k), t, math.exp(-rate * t), vol(k, f))
            out.append({"root_symbol": root, "option_type": "call" if call else "put", "strike": float(k), "expiration_date": day.isoformat(),
                        "open_interest": 100 + k * 7 % 90 if call else 60 + k * 3 % 50, "contract_size": 100, "bid": mid - spread / 2, "ask": mid + spread / 2,
                        "bid_date": int((stamp or made or at).timestamp() * 1000), "greeks": {}, **over})
    return out


class Book:
    """A folder of saved answers, filled one pass at a time."""
    def __init__(self, test: unittest.TestCase, market: str):
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.folder, self.n, self.market = Path(tmp.name), 0, market
        self.index, _, self.etf = V.MARKETS[market]

    def add(self, at: datetime, last: float, etf_last: float, *chains, close=None):
        """One pass: the two quoted prices, then a chain answer per list of options."""
        both = [{"symbol": self.index, "last": last, "close": close}, {"symbol": self.etf, "last": etf_last}]
        self.save(at, "/v1/markets/quotes", {"symbols": f"{self.index},{self.etf}"}, {"quotes": {"quote": both}})
        for i, opts in enumerate(chains):
            sym = self.etf if opts[0]["root_symbol"] == self.etf else self.index
            self.save(at + timedelta(milliseconds=i + 1), "/v1/markets/options/chains",
                      {"symbol": sym, "expiration": opts[0]["expiration_date"]}, {"options": {"option": opts}})
        return self

    def save(self, at, path, params, content):
        self.n += 1
        save(self.folder, f"{self.n:04d}.gz", at, path, params, content)

    def recount(self, at: datetime, **forward) -> dict:
        return V.recount_forward(self.folder, self.market, at, {"forward": forward} if forward else None)


def exposure(opts, at, price, c, ratio=1.0, rate=0.04, vol=None) -> float:
    """The dollar gamma of these options by hand: Black-76 on the forward c x price, an ETF's strike x ratio and size / ratio."""
    total = 0.0
    for o in opts:
        t = left(date.fromisoformat(o["expiration_date"]), o["root_symbol"], at)
        f, k = c * price, o["strike"] * ratio
        sd = vol(o["strike"]) * math.sqrt(t)
        d1 = math.log(f / k) / sd + sd / 2
        g = math.exp(-rate * t) * math.exp(-d1 * d1 / 2) / math.sqrt(2 * math.pi) * c * c / (f * sd)
        total += (1 if o["option_type"] == "call" else -1) * o["open_interest"] / ratio * 100 * g * price * price * 0.01
    return total


class ForwardFits(unittest.TestCase):
    """docs/METHODOLOGY.md 4a: the forward, the discount and the short expiries' rate from the calls and the puts alone."""
    S = 20000.0

    def legs(self, r, days, noise=0.0, f=S, ks=None):
        """Exact parity C - P = DF (F - K) at 13 strikes, spreads 0.2, plus +-noise on C - P."""
        df = math.exp(-r * days / 365.0)
        ks = ks or range(int(self.S) - 300, int(self.S) + 301, 50)
        return {float(k): (400.0 + df * (f - k) + noise * (-1) ** i, 400.0, 0.2, 0.2) for i, k in enumerate(ks)}

    def fits(self, spec, **kw):
        return V.forward_fits({n: x[0] for n, x in spec.items()}, {n: x[1] / 365.0 for n, x in spec.items()}, self.S, 0.04, **kw)

    def test_the_median_rate_of_the_kept_lines_prices_the_short_ones(self):
        spec = {n: (self.legs(r, d), d) for n, r, d in (("a", 0.042, 40), ("b", 0.040, 45), ("c", 0.0345, 32), ("e", 0.040, 3))}
        fits, rr, short = self.fits(spec)
        self.assertAlmostEqual(rr, 0.040, places=9)                  # the mean would be 0.0388
        self.assertTrue(short)
        self.assertAlmostEqual(fits["c"]["df"], math.exp(-0.0345 * 32 / 365), places=9)      # a line keeps its own discount
        self.assertAlmostEqual(fits["e"]["f"], self.S, places=6)

    def test_a_line_v6_or_v7_refuses_is_done_the_short_way(self):
        for r, noise in ((0.05, 2.0), (0.056, 0.0)):                 # RMS 2 over half of 0.4; 1.6 points from the set rate
            fits, rr, short = self.fits({"d": (self.legs(r, 36, noise), 36)})
            self.assertEqual((rr, short), (0.04, True))
            self.assertAlmostEqual(fits["d"]["df"], math.exp(-0.04 * 36 / 365), places=12)

    def test_an_even_split_is_the_middle_of_the_two(self):
        fits, *_ = self.fits({"e": (self.legs(0.04, 1, noise=0.1, ks=range(19850, 20101, 50)), 1)})
        self.assertAlmostEqual(fits["e"]["f"], self.S, places=9)     # 3 of 6 strikes say +0.1 and 3 say -0.1

    def test_an_uneven_forward_counts_while_its_own_error_is_small(self):
        # 7 of 13 strikes say +5.3 and 6 say -5.3: the median takes +5.3, the RMS is 10.6 sqrt(6/13), over sqrt(13) 1.997
        near, *_ = self.fits({"e": (self.legs(0.04, 1, noise=5.3), 1)})             # 0.01% of 20,005 is 2.0005
        self.assertFalse(near["e"]["v6"])
        far, _, short = self.fits({"e": (self.legs(0.04, 1, noise=5.4), 1)})        # 2.035
        self.assertEqual((far, short), ({}, False))

    def test_an_etfs_long_expiry_has_the_set_rate(self):
        fits, rr, _ = self.fits({"d": (self.legs(0.05, 40), 40)}, lines=False)
        self.assertEqual(rr, 0.04)
        self.assertAlmostEqual(fits["d"]["df"], math.exp(-0.04 * 40 / 365), places=12)

    def test_the_strikes_are_those_within_2_percent_of_the_forward_not_of_the_quoted_price(self):
        true = 20300.0                                               # quoted 20,000: 19,600 to 20,400 first, then 19,894 to 20,706
        two = self.legs(0.04, 1, f=true, ks=range(19500, 20801, 50))
        x = V.one_fit(two, self.S, math.exp(-0.04 / 365))
        self.assertAlmostEqual(x["f"], true, places=6)
        self.assertEqual(x["n"], len(range(19900, 20701, 50)))
        self.assertIsNone(V.one_fit({k: v for k, v in two.items() if 20000 <= k <= 20150}, self.S, 1.0))       # 4 strikes

    def test_a_line_outside_the_discounts_range_is_none(self):
        self.assertIsNone(V.one_fit(self.legs(-0.3, 40), self.S, None))                                 # DF 1.033

    def test_the_carry_runs_between_the_payment_days(self):
        for a, b, days in ((date(2026, 12, 23), date(2026, 12, 24), 4), (date(2026, 12, 11), date(2026, 12, 14), 1),
                           (date(2026, 12, 9), date(2026, 12, 9), 0)):
            self.assertAlmostEqual(V.carry(a, b, 0.01, 0.04, 0.013), math.exp(0.04 * days / 365 - 0.00013), places=15)


class StrikeVols(unittest.TestCase):
    """4b: one volatility per strike, from the option that is out of the money."""
    F, T, DF = 7200.0, 5 / 365, 0.9995

    def rows(self, ks, vol, spread=0.05, **over):
        out = []
        for k in ks:
            for call in (True, False):
                mid = V.black(call, self.F, k, self.T, self.DF, vol(k))
                out.append({"k0": float(k), "call": call, "bid": mid - spread / 2, "ask": mid + spread / 2, "t": self.T, "tq": self.T, **over})
        return out

    @staticmethod
    def pick(rows, k, call):
        return next(x for x in rows if (x["k0"], x["call"]) == (k, call))

    def test_the_out_of_the_money_quote_says_it_for_both(self):
        rows = self.rows(range(7000, 7401, 50), lambda k: 0.2)
        self.pick(rows, 7100, True).update(bid=5.0, ask=900.0)       # in the money: not looked at
        self.pick(rows, 7300, False).update(bid=0.0, ask=0.0)
        got = V.strike_vols(rows, self.F, self.DF)
        self.assertEqual({kind for _, kind in got.values()}, {"quote"})
        for v, _ in got.values():
            self.assertAlmostEqual(v, 0.2, places=8)

    def test_between_two_quotes_a_straight_line(self):
        vol = lambda k: 0.2 - 0.0002 * (k - 7200)
        rows = self.rows((7100, 7120, 7200, 7300), vol)
        self.pick(rows, 7120, False).update(bid=0.0)
        got = V.strike_vols(rows, self.F, self.DF)
        self.assertEqual(got[7120][1], "between")
        self.assertAlmostEqual(got[7120][0], 0.22 + (0.2 - 0.22) * 0.2, places=8)

    def test_a_spread_worth_more_than_5_points_of_volatility_is_no_quote(self):
        k, v = 7300.0, 0.2
        sd = v * math.sqrt(self.T)
        vega = self.DF * self.F * math.exp(-0.5 * (math.log(self.F / k) / sd + sd / 2) ** 2) / V.SQ2PI * math.sqrt(self.T)
        for share, kind in ((0.99, "quote"), (1.01, "between")):
            rows = self.rows((7200, 7300, 7350), lambda _: v)
            wide = self.rows((7300,), lambda _: v, spread=2 * 0.05 * vega * share)
            self.assertGreater(self.pick(wide, k, True)["bid"], 0)
            self.pick(rows, k, True).update(self.pick(wide, k, True))
            self.assertEqual(V.strike_vols(rows, self.F, self.DF)[k][1], kind)

    def beyond(self, vols: dict, far: dict):
        """The volatilities past the last quote: vols are quoted, far is {strike: its call's ask}."""
        rows = self.rows(vols, vols.get)
        for k, ask in far.items():
            rows += [{"k0": k, "call": c, "bid": 0.0, "ask": ask, "t": self.T, "tq": self.T} for c in (True, False)]
        got = V.strike_vols(rows, self.F, self.DF)
        self.assertEqual({got[k][1] for k in far}, {"beyond"})
        return [got[k][0] for k in far]

    def test_beyond_the_last_quote_the_slope_of_the_last_six(self):
        bend = {7200.0 + 10 * i: v for i, v in enumerate((0.90, 0.20, 0.21, 0.20, 0.22, 0.23, 0.23))}        # 0.90 is the seventh from the end
        xs, ys = range(6), (0.20, 0.21, 0.20, 0.22, 0.23, 0.23)
        slope = sum((x - 2.5) * (y - sum(ys) / 6) for x, y in zip(xs, ys)) / 17.5 / 10
        self.assertAlmostEqual(self.beyond(bend, {7300.0: None})[0], 0.23 + slope * 40, places=7)

    def test_beyond_one_quote_it_is_flat(self):
        self.assertAlmostEqual(self.beyond({7200.0: 0.2}, {7300.0: None})[0], 0.2, places=8)

    def test_beyond_never_costs_more_than_the_ask(self):
        steep = {7200.0 + 10 * i: 0.20 + 0.02 * i for i in range(6)}                                         # 0.30 at 7250, 0.40 at 7300
        for vol_of_ask, want in ((0.35, 0.35), (0.60, 0.40), (0.10, 0.15)):                                  # the ask, the line, half of the last
            ask = V.black(True, self.F, 7300.0, self.T, self.DF, vol_of_ask)
            self.assertAlmostEqual(self.beyond(steep, {7300.0: ask})[0], want, places=7)
        self.assertAlmostEqual(self.beyond(steep, {40000.0: None})[0], 5.0, places=9)                        # at most 500%

    def test_the_ask_is_priced_with_the_time_left_now_in_the_session(self):
        # 26 Dec 2026: the engine counted it from the vendor's last greeks, up to an hour before, when the option had no bid
        steep = {7200.0 + 10 * i: 0.20 + 0.02 * i for i in range(6)}
        ask = V.black(True, self.F, 7300.0, self.T, self.DF, 0.35)
        self.assertAlmostEqual(self.beyond(steep, {7300.0: ask})[0], 0.35, places=7)

    def test_quotes_made_earlier_are_solved_with_the_time_they_had(self):
        t0, d0 = 6 / 365, self.DF ** (6 / 5)
        rows = [{"k0": k, "call": c, "bid": m - 0.02, "ask": m + 0.02, "t": self.T, "tq": t0} for k in (7150.0, 7200.0, 7250.0)
                for c in (True, False) for m in (V.black(c, self.F, k, t0, d0, 0.2),)]
        for v, _ in V.strike_vols(rows, self.F, self.DF).values():
            self.assertAlmostEqual(v, 0.2, places=8)

    def test_no_quote_no_curve(self):
        rows = self.rows((7150, 7200, 7250), lambda k: 0.2)
        for x in rows:
            x["bid"] = 0.0
        self.assertEqual(V.strike_vols(rows, self.F, self.DF), {})


class InTheSession(unittest.TestCase):
    """recount_forward on made-up chains whose forwards, discounts and volatilities are known. Wednesday 9 Dec 2026, 11:00 AM ET."""
    AT = when(2026, 12, 9, 11)
    TODAY, FRI, LATER, LONG = date(2026, 12, 9), date(2026, 12, 11), date(2026, 12, 21), date(2027, 1, 15)
    KS, EKS = range(7150, 7271, 10), range(714, 727)

    def test_every_expiry_on_its_own_forward(self):
        r = 0.044                                                    # the 15 Jan line's rate, so every index expiry's; the ETF's is the set one
        spx = [quotes("SPXW", self.TODAY, self.AT, 7210.0, self.KS, r), quotes("SPXW", self.FRI, self.AT, 7212.0, self.KS, r),
               quotes("SPXW", self.LONG, self.AT, 7240.0, range(7100, 7381, 10), r)]
        spy = [quotes("SPY", self.TODAY, self.AT, 719.5, self.EKS), quotes("SPY", self.FRI, self.AT, 719.6, self.EKS)]
        out = Book(self, "ES").add(self.AT, 7190.0, 719.0, *spx, *spy).recount(self.AT)
        self.assertAlmostEqual(out["ref"], 7210.0, places=6)         # today's forward, not the quoted 7,190
        self.assertEqual((out["fits"], out["etf_fits"]), (3, 2))
        self.assertEqual(out["kinds"], {"quote": 2 * (13 + 13 + 29 + 13 + 13), "between": 0, "beyond": 0, "vendor": 0, "nearest strike": 0})
        ratio, want = 7210.0 / 719.0, 0.0                            # the ETF's options in index terms at its quoted price
        for opts, f in zip(spx, (7210.0, 7212.0, 7240.0)):
            want += exposure(opts, self.AT, 7210.0, f / 7210.0, rate=r, vol=lambda k: smile(k, f))
        for opts, f in zip(spy, (719.5, 719.6)):
            want += exposure(opts, self.AT, 7210.0, f / 719.5, ratio, vol=lambda k: smile(k, f))
        self.assertAlmostEqual(out["net"], want, delta=abs(want) * 1e-6)

    def test_an_expiry_without_a_forward_of_its_own_is_carried(self):
        far = quotes("SPXW", self.FRI, self.AT, 7300.0, (7200.0, 7210.0, 7220.0))                             # 3 strikes say no forward
        out = Book(self, "ES").add(self.AT, 7190.0, 719.0, quotes("SPXW", self.TODAY, self.AT, 7210.0, self.KS), far).recount(self.AT)
        x = out["forwards"]["SPXW", marketcal.option_expiry_time(self.FRI, "SPXW").isoformat()]
        self.assertFalse(x["usable"])
        self.assertAlmostEqual(x["f"], 7210.0 * math.exp(0.04 * 4 / 365 - 0.013 * left(self.FRI, "SPXW", self.AT)), places=6)
        # (a trade of Wednesday the 9th is paid on the 10th, one of Friday the 11th on Monday the 14th: 4 days)

    def test_in_the_last_minute_the_carry_counts_the_seconds_left(self):
        """Only the Greeks and a quote's own time have the floor of a minute."""
        at = when(2026, 12, 9, 15, 59) + timedelta(seconds=20)
        out = Book(self, "ES").add(at, 7190.0, 719.0, quotes("SPXW", self.TODAY, at, 7210.0, (7200, 7210, 7220)),
                                   quotes("SPXW", self.FRI, at, 7212.0, self.KS)).recount(at)
        x = out["forwards"]["SPXW", marketcal.option_expiry_time(self.TODAY, "SPXW").isoformat()]
        self.assertFalse(x["usable"])
        self.assertAlmostEqual(-math.log(x["c"]) / 0.013 * V.YEAR, 40.0, places=2)

    def test_without_todays_forward_the_next_one_is_carried_back(self):
        out = Book(self, "ES").add(self.AT, 7190.0, 719.0, quotes("SPXW", self.FRI, self.AT, 7212.0, self.KS)).recount(self.AT)
        self.assertAlmostEqual(out["ref"], 7212.0 / math.exp(0.04 * 4 / 365 - 0.013 * left(self.FRI, "SPXW", self.AT)), places=6)
        self.assertAlmostEqual(Book(self, "ES").add(self.AT, 7190.0, 719.0, quotes("SPXW", self.FRI, self.AT, 7212.0, (7200, 7210), bid=None))
                               .recount(self.AT)["ref"], 7190.0, places=9)                                   # no forward at all: the quoted price

    def test_a_held_expiry_goes_with_the_price_of_the_pass_that_asked_for_it(self):
        """21 Dec is asked for at 10:58, at 7,190; at 11:00 the index is at 7,210 and that chain is still the 10:58 one."""
        for asked, made in ((when(2026, 12, 9, 10, 58), 7190.0), (when(2026, 12, 9, 9, 1), 7210.0)):        # asked before the open: this pass's price
            then = [quotes("SPXW", self.TODAY, asked, 7190.0, self.KS), quotes("SPXW", self.LATER, asked, 7198.0, self.KS),
                    quotes("SPY", self.TODAY, asked, 717.5, self.EKS), quotes("SPY", self.LATER, asked, 718.0, self.EKS)]
            now = [quotes("SPXW", self.TODAY, self.AT, 7210.0, self.KS), quotes("SPY", self.TODAY, self.AT, 719.5, self.EKS)]
            out = Book(self, "ES").add(asked, 7185.0, 717.4, *then).add(self.AT, 7205.0, 719.4, *now).recount(self.AT)
            self.assertAlmostEqual(out["ref"], 7210.0, places=6)
            x, y = (out["forwards"][root, marketcal.option_expiry_time(self.LATER, root).isoformat()] for root in ("SPXW", "SPY"))
            self.assertAlmostEqual(x["f"], 7198.0, places=2)         # (its discount counts from this pass: a hair off)
            self.assertAlmostEqual(x["made_at"], made, places=6)
            self.assertAlmostEqual(x["c"], x["f"] / made, places=12)
            self.assertAlmostEqual(y["made_at"], 717.5 if made == 7190.0 else 719.5, places=6)

    def test_the_vendors_volatility_only_where_no_quote_says_enough(self):
        near = quotes("SPXW", self.TODAY, self.AT, 7210.0, self.KS, greeks={"mid_iv": 0.9})
        dead = quotes("SPXW", self.FRI, self.AT, 7212.0, (7200, 7220), bid=0.0)
        for o, g in zip(dead, ({"mid_iv": 0.25}, {"mid_iv": 0.0, "smv_vol": 0.27}, {"mid_iv": 10.0}, {})):    # 1000% is no volatility
            o["greeks"] = g
        out = Book(self, "ES").add(self.AT, 7190.0, 719.0, near, dead).recount(self.AT)
        self.assertEqual(out["kinds"], {"quote": 26, "between": 0, "beyond": 0, "vendor": 2, "nearest strike": 2})
        c = math.exp(0.04 * 4 / 365 - 0.013 * left(self.FRI, "SPXW", self.AT))
        # the two at 7,220 borrow the end of the same expiry's own curve: the mean of 25% and 27% at 7,200
        want = exposure(near, self.AT, 7210.0, 1.0, vol=lambda k: smile(k, 7210.0)) + sum(
            exposure([o], self.AT, 7210.0, c, vol=lambda k: v) for o, v in zip(dead, (0.25, 0.27, 0.26, 0.26)))
        self.assertAlmostEqual(out["net"], want, delta=abs(want) * 1e-6)

    def test_an_etf_strike_goes_to_every_listed_strike_also_an_expired_ones(self):
        """24 Dec 2026, 4:37 PM ET: a QQQ strike stood on an NDX strike that only the chain that expired at 1:00 PM still listed."""
        at = when(2026, 12, 9, 16, 30)
        spy = quotes("SPY", self.FRI, at, 720.0, (719.0,), made=when(2026, 12, 9, 16), greeks={"mid_iv": 0.2}, bid=0.0)
        live = quotes("SPXW", self.FRI, at, 7200.0, range(7100, 7301, 25))
        for expired, slot in (([], 7200.0), ([quotes("SPXW", self.TODAY, self.AT, 7200.0, (7185.0, 7190.0))], 7190.0)):
            out = Book(self, "ES").add(at, 7200.0, 720.0, live, spy, *expired).recount(at)
            self.assertEqual(out["contracts"], 20)                   # the expired options themselves are not priced
            self.assertIn(slot, out["strikes"])
            self.assertEqual(7190.0 in out["strikes"], slot == 7190.0)


class OutsideTheSession(unittest.TestCase):
    """The quotes are older than the price: the time they had, the price they were made at, and the interest since."""
    MON, TUE, FRI = date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 11)

    def ndx(self, at, close=27000.0, **forward):
        """NDX and QQQ options of Monday's close (index 27,000, QQQ 650), stamped anew at night, seen at `at`."""
        shut = when(2026, 12, 7, 16, 15)                             # a stamp after 4:15 PM is no new quote
        grow = lambda d, n: math.exp(0.04 * n / 365 - 0.007 * (marketcal.option_expiry_time(d, "NDXP") - when(2026, 12, 7, 16)).total_seconds() / V.YEAR)
        self.f = {"NDXP": 27000.0 * grow(self.TUE, 1), "QQQ": 650.0 * math.exp(0.04 / 365)}
        self.far = 27000.0 * grow(self.FRI, 5) * 1.0005              # its forward says more than the carry: a dividend less
        # (a trade of Monday the 7th is paid on the 8th, Tuesday's on the 9th, Friday's on Monday the 14th: 1 and 6 days, less the first)
        self.opts = [quotes("NDXP", self.TUE, at, self.f["NDXP"], range(26700, 27301, 50), made=shut, stamp=at),
                     quotes("NDXP", self.FRI, at, self.far, range(26700, 27301, 50), made=shut, stamp=at),
                     quotes("QQQ", self.TUE, at, self.f["QQQ"], range(643, 658), made=shut, stamp=at)]
        return Book(self, "NQ").add(at, 26800.0, 650.0, *self.opts, close=close).recount(at, options_live=False, **forward)

    def by_hand(self, at, price, i):
        ratio = 27000.0 / 650.0
        return (exposure(self.opts[0], at, price, i * self.f["NDXP"] / 27000.0, vol=lambda k: smile(k, self.f["NDXP"]))
                + exposure(self.opts[1], at, price, i * self.far / 27000.0, vol=lambda k: smile(k, self.far))
                + exposure(self.opts[2], at, price, i * self.f["QQQ"] / 650.0, ratio, vol=lambda k: smile(k, self.f["QQQ"])))

    def test_the_closes_options_at_the_futures_price(self):
        at = when(2026, 12, 7, 19)
        out = self.ndx(at, quoted_price=27000.0, moved_futures=27540.0, moved_basis=1.01)
        self.assertAlmostEqual(out["ref"], 27540.0 / 1.01, places=9)
        near = out["forwards"]["NDXP", marketcal.option_expiry_time(self.TUE, "NDXP").isoformat()]
        self.assertAlmostEqual(near["made_at"], 27000.0, places=3)   # the forward carried back to Monday, T from its close
        self.assertAlmostEqual(out["forwards"]["QQQ", marketcal.option_expiry_time(self.TUE, "QQQ").isoformat()]["made_at"], 650.0, places=5)
        self.assertEqual(out["kinds"]["quote"], out["contracts"])
        i = math.exp(-(0.04 - 0.007) / 365)                          # one day's interest less in the price of Tuesday's session
        want = self.by_hand(at, 27540.0 / 1.01, i)
        self.assertAlmostEqual(out["net"], want, delta=abs(want) * 1e-6)
        self.assertEqual(out["index"], 27000.0)
        self.assertAlmostEqual(min(out["atm"].values()), smile(27000, self.f["NDXP"]) ** 2 * 23.75 / 24 / 365, places=9)        # from 4:15 PM

    def test_before_5_pm_it_is_still_mondays_price(self):
        at = when(2026, 12, 7, 16, 40)
        out = self.ndx(at, quoted_price=27000.0, moved_futures=27540.0, moved_basis=1.01)
        want = self.by_hand(at, 27540.0 / 1.01, 1.0)
        self.assertAlmostEqual(out["net"], want, delta=abs(want) * 1e-6)

    def test_without_a_futures_price_it_stays_at_the_close(self):
        at = when(2026, 12, 7, 19)
        out = self.ndx(at, quoted_price=26999.0)
        self.assertEqual(out["ref"], 27000.0)                        # Tradier's own close
        want = self.by_hand(at, 27000.0, 1.0)
        self.assertAlmostEqual(out["net"], want, delta=abs(want) * 1e-6)
        self.assertEqual(self.ndx(at, close=None, quoted_price=26999.0)["ref"], 26999.0)     # not posted yet

    def test_the_app_must_know_when_they_trade(self):
        for market, at, live in (("NQ", when(2026, 12, 7, 19), True), ("ES", when(2026, 12, 7, 19), True), ("ES", when(2026, 12, 7, 21), False)):
            root = "NDXP" if market == "NQ" else "SPXW"
            book = Book(self, market).add(at, 7200.0, 720.0, quotes(root, self.TUE, at, 7200.0, range(7150, 7251, 10)))
            with self.assertRaises(ValueError):
                book.recount(at, options_live=live)

    def test_spxw_trades_at_night_and_spys_options_do_not(self):
        """Monday 9 PM ET: SPXW's own forward is Tuesday's price, SPY's quotes are Monday's and hold a day's interest more. SPY
        takes the volatilities SPXW's options say now, at the same share of the forward."""
        at, shut = when(2026, 12, 7, 21), when(2026, 12, 7, 16, 15)
        spxw = quotes("SPXW", self.TUE, at, 7230.0, range(7170, 7291, 10), vol=wide)
        spy = quotes("SPY", self.TUE, at, 720.1, range(714, 727), made=shut, stamp=at)
        out = Book(self, "ES").add(at, 7190.0, 720.0, spxw, spy, close=7200.0).recount(at, options_live=True)
        ref = 7230.0 / math.exp(-0.013 * left(self.TUE, "SPXW", at))              # Tuesday's price to Tuesday's expiry: no interest between
        self.assertAlmostEqual(out["ref"], ref, places=6)
        i, ratio = math.exp(-(0.04 - 0.013) / 365), 7200.0 / 720.0                # the closes' ratio
        c = i * 720.1 / (720.1 / math.exp(0.04 / 365))
        want = exposure(spxw, at, ref, 7230.0 / ref, vol=lambda k: wide(k, 7230.0)) \
            + exposure(spy, at, ref, c, ratio, vol=lambda k: wide(k * ratio, c * ref))
        self.assertAlmostEqual(out["net"], want, delta=abs(want) * 1e-6)
        self.assertEqual(out["lent"], [{"root": "SPY", "expiry": marketcal.option_expiry_time(self.TUE, "SPY").isoformat(), "by": "SPXW", "quoted": 13}])
        self.assertEqual((out["kinds"]["quote"], out["kinds"]["between"], out["kinds"]["beyond"]), (26, 18, 8))    # 714 to 717 lie under 7,170

    def test_the_monthly_that_stopped_trading_and_spys_dividend(self):
        """Thursday 17 Dec 2026, 9 PM ET: SPX's Friday morning options stopped at 5 PM, and SPY trades without its dividend from Friday on."""
        at, fri = when(2026, 12, 17, 21), date(2026, 12, 18)
        spx = quotes("SPX", fri, at, 7190.0, range(7130, 7251, 10), made=when(2026, 12, 17, 16, 59))
        spy = quotes("SPY", fri, at, 717.0, range(711, 724), made=when(2026, 12, 17, 16, 15))
        both = quotes("SPXW", fri, at, 7230.0, range(7170, 7291, 10)) + spx          # one answer holds both of a date's expiries
        out = Book(self, "ES").add(at, 7195.0, 719.0, both, spy, close=7200.0).recount(at)
        x = {root: out["forwards"][root, marketcal.option_expiry_time(fri, root).isoformat()] for root in ("SPXW", "SPX", "SPY")}
        self.assertAlmostEqual(out["ref"], 7230.0 / math.exp(-0.013 * left(fri, "SPXW", at)), places=6)      # not the monthly's 7,190
        self.assertAlmostEqual(x["SPX"]["c"], math.exp(-0.013 * left(fri, "SPX", at)), places=12)            # it moves with the index
        self.assertEqual(x["SPY"]["made_at"], 719.0)                 # the quoted price, which still holds the dividend

    def morning(self, fresh: int):
        """Tuesday 8:00 AM ET: `fresh` strikes of QQQ's own day are stamped since 7:30, at 655; the rest are Monday's, at 650."""
        at, shut = when(2026, 12, 8, 8), when(2026, 12, 7, 16, 15)
        ks = range(645, 660)
        old, new = quotes("QQQ", self.TUE, at, 650.0 * math.exp(0.04 / 365), ks, made=shut), quotes("QQQ", self.TUE, at, 655.0, ks, stamp=when(2026, 12, 8, 7, 41))
        keep = set(list(ks)[8 - fresh // 2:][:fresh])
        qqq = [n if n["strike"] in keep else o for o, n in zip(old, new)]
        ndx = quotes("NDXP", self.TUE, at, 27000.0 * math.exp(0.04 / 365 - 0.007 / 365), range(26700, 27301, 50), made=shut)
        out = Book(self, "NQ").add(at, 27000.0, 650.0, ndx, qqq, close=27000.0).recount(at, options_live=False, moved_futures=27400.0, moved_basis=1.01)
        return out, out["forwards"]["QQQ", marketcal.option_expiry_time(self.TUE, "QQQ").isoformat()]

    def test_the_etfs_options_quoted_anew_from_7_30(self):
        out, x = self.morning(5)
        self.assertAlmostEqual(x["made_at"], 655.0, places=6)        # their own price this morning
        self.assertAlmostEqual(x["c"], 1.0, places=9)                # no interest since: it is today's session
        self.assertEqual((out["kinds"]["quote"], out["kinds"]["beyond"]), (26 + 10, 20))       # Monday's count as not quoted
        out, x = self.morning(4)                                     # 4 strikes are not enough: Monday's quotes stand
        self.assertAlmostEqual(x["made_at"], 650.0, delta=0.2)
        self.assertLess(x["c"], 1.0001)


    def test_ndxp_reads_the_mornings_volatilities_off_qqq(self):
        """Tuesday 8:00 AM ET, QQQ's options quoted anew at 655. Of three NDXP expiries only today's reads its own off QQQ: QQQ's Friday
        has 5 quoted strikes, not 6, and the 15th is 7 days and 8 hours away. The day's expected move keeps NDXP's own."""
        at, shut, far = when(2026, 12, 8, 8), when(2026, 12, 7, 16, 15), date(2026, 12, 15)
        grow = lambda d, n: math.exp(0.04 * n / 365 - 0.007 * (marketcal.option_expiry_time(d, "NDXP") - when(2026, 12, 7, 16)).total_seconds() / V.YEAR)
        own = {self.TUE: 27000.0 * grow(self.TUE, 1), self.FRI: 27000.0 * grow(self.FRI, 6), far: 27000.0 * grow(far, 8)}
        etf = {self.TUE: 655.0, self.FRI: 655.3, far: 655.6}
        ndx = {d: quotes("NDXP", d, at, f, range(26700, 27301, 50), made=shut) for d, f in own.items()}
        qqq = {d: quotes("QQQ", d, at, f, range(653, 658) if d == self.FRI else range(645, 660), vol=wide) for d, f in etf.items()}
        out = Book(self, "NQ").add(at, 27000.0, 650.0, *ndx.values(), *qqq.values(), close=27000.0) \
            .recount(at, options_live=False, moved_futures=27400.0, moved_basis=1.01)
        ref, ratio, i = 27400.0 / 1.01, 27000.0 / 650.0, math.exp(-(0.04 - 0.007) / 365)
        want = sum(exposure(qqq[d], at, ref, f / 655.0, ratio, vol=lambda k, f=f: wide(k, f)) for d, f in etf.items())
        want += sum(exposure(ndx[d], at, ref, i * own[d] / 27000.0, vol=lambda k, f=own[d]: smile(k, f)) for d in (self.FRI, far))
        now = i * own[self.TUE] / 27000.0 * ref                      # today's NDXP forward at the futures' price
        want += exposure(ndx[self.TUE], at, ref, now / ref, vol=lambda k: wide(k, now))
        self.assertAlmostEqual(out["net"], want, delta=abs(want) * 1e-6)
        self.assertEqual([(x["root"], x["expiry"][:10], x["by"], x["quoted"]) for x in out["lent"]], [("NDXP", "2026-12-08", "QQQ", 15)])
        self.assertAlmostEqual(out["atm"][marketcal.option_expiry_time(self.TUE, "NDXP")], smile(27000, own[self.TUE]) ** 2 * 23.75 / 24 / 365, places=9)
        k = min((o["strike"] * (1 if o["root_symbol"] == "NDXP" else ratio) for o in ndx[self.TUE] + qqq[self.TUE]), key=lambda z: abs(z - ref))
        self.assertAlmostEqual(out["move"]["strike"], k, places=2)   # what is left of today is on this morning's volatility: here a
        self.assertAlmostEqual(out["move"]["points"], ref * wide(k / ratio, 655.0) * math.sqrt(8 / 24 / 365), places=6)       # QQQ strike, 653,
        self.assertIsNone(out["move"]["straddle"])                   # is the nearest, and a converted option carries no quote

    def test_the_move_left_runs_to_an_expiry_that_still_trades(self):
        """Friday 18 Dec 2026, 8:45 AM ET: SPX's monthly ends at the opening bell but stopped the evening before."""
        at, fri = when(2026, 12, 18, 8, 45), date(2026, 12, 18)
        both = quotes("SPXW", fri, at, 7230.0, range(7170, 7291, 10)) + quotes("SPX", fri, at, 7190.0, range(7130, 7251, 10), made=when(2026, 12, 17, 16, 59))
        out = Book(self, "ES").add(at, 7195.0, 719.0, both, close=7200.0).recount(at)
        vol, t = smile(7230.0, 7230.0), left(fri, "SPXW", at)
        self.assertEqual((out["move"]["expiration"], out["move"]["strike"]), ("2026-12-18", 7230.0))
        self.assertAlmostEqual(out["move"]["points"], out["ref"] * vol * math.sqrt(t), places=3)          # 7 h 15 min, not 45 minutes
        self.assertAlmostEqual(out["move"]["straddle"], sum(0.5 * (o["bid"] + o["ask"]) for o in both if o["root_symbol"] == "SPXW" and o["strike"] == 7230), places=9)


class DealerTrades(unittest.TestCase):
    """docs/METHODOLOGY.md, Second-order exposures (27 Dec 2026): whole trades from the delta itself, not slopes at the price."""
    S, OPEN = 7200.0, when(2026, 12, 9, 9, 30)

    def row(self, call, k, hours, iv=0.15, oi=1000.0, c=1.0, df=1.0):
        return {"call": call, "k": k, "iv": iv, "oi": oi, "m": 100.0, "t": hours / 24 / 365, "fit": {"c": c, "df": df}}

    def delta(self, x, p, hours):
        """DF x c x N(d1) of one contract with these hours left."""
        sd = x["iv"] * math.sqrt(hours / 24 / 365)
        return x["fit"]["df"] * x["fit"]["c"] * NormalDist().cdf(math.log(x["fit"]["c"] * p / x["k"]) / sd + sd / 2)

    def test_a_call_that_ends_today_loses_its_delta_and_no_more(self):
        """The document's own case: 0.5% above the price, 6.5 hours left, 15%: a delta of 0.11, bought back by the close."""
        got = V.hedge_trades([self.row(True, 1.005 * self.S, 6.5)], self.S, self.OPEN)
        self.assertAlmostEqual(got["charm_to_close_usd"][0] / (1000 * 100 * self.S), 0.1115, places=4)
        self.assertEqual(got["charm_until"], when(2026, 12, 9, 16))

    def test_each_trade_is_the_change_of_the_delta(self):
        rows = [self.row(True, 7230.0, 6.5), self.row(False, 7150.0, 6.5, iv=0.2, oi=700.0), self.row(False, 7000.0, 54.5, iv=0.18, c=1.002, df=0.999)]
        got = V.hedge_trades(rows, self.S, self.OPEN)
        for name, p, gone in (("fall_1pct_usd", 0.99, 0.0), ("rise_1pct_usd", 1.01, 0.0), ("charm_to_close_usd", 1.0, 6.5)):
            left_then = lambda x: max(x["t"] * 24 * 365 - gone, 1 / 60)                        # hours, at least a minute
            each = [(1 if x["call"] else -1) * x["oi"] * 100 * (self.delta(x, p * self.S, left_then(x)) - self.delta(x, self.S, x["t"] * 24 * 365)) for x in rows]
            self.assertAlmostEqual(got[name][0], -sum(each) * self.S, delta=1.0, msg=name)
            self.assertAlmostEqual(got[name][1], sum(map(abs, each)) * self.S, delta=1.0, msg=name)

    def test_until_which_close(self):
        rows = [self.row(True, 7230.0, 200.0)]
        for at, until, none in ((when(2026, 12, 9, 8, 45), when(2026, 12, 9, 16), False), (when(2026, 12, 9, 15, 44), when(2026, 12, 9, 16), False),
                                (when(2026, 12, 9, 15, 50), when(2026, 12, 9, 16), True), (when(2026, 12, 9, 16, 5), when(2026, 12, 10, 16), False),
                                (when(2026, 12, 12, 11), when(2026, 12, 14, 16), False), (when(2026, 12, 24, 9, 45), when(2026, 12, 24, 13), False)):
            got = V.hedge_trades(rows, self.S, at)
            self.assertEqual((got["charm_until"], got["charm_to_close_usd"] is None), (until, none), at)
            self.assertIsNotNone(got["fall_1pct_usd"])


class NewChecks(unittest.TestCase):
    """compare: the volatilities by kind and every forward, on a pass whose forward block names them (from 26 Dec 2026)."""
    MINE = {("SPXW", "2026-12-09T16:00:00-05:00"): {"f": 7210.0, "made_at": 7210.0, "usable": True},
            ("SPXW", "2026-12-11T16:00:00-05:00"): {"f": 7213.0, "made_at": 7210.0, "usable": False},
            ("SPY", "2026-12-09T16:00:00-05:00"): {"f": 719.5, "made_at": 719.5, "usable": True}}

    def forward(self, **kw):
        one = lambda r, d, f, m, ok: {"root": r, "expiry": f"2026-12-{d}T16:00:00-05:00", "forward": f, "made_at": m, "ok": ok}
        return {"fits": [one("SPXW", "09", 7210.0, 7210.0, True), one("SPXW", "11", None, 7210.0, False)],
                "etf_fits": [one("SPY", "09", 719.5, 719.5, True)], "iv_source": {"quote": 40, "beyond": 3}, **kw}

    def test_equal_forwards_pass(self):
        self.assertEqual(V.forwards_ok(self.forward(), self.MINE), (True, "3 expiries, index 0.0000 at most, ETF 0.0000 at most"))
        self.assertTrue(V.forwards_ok(self.forward(fits=self.forward()["fits"][:1]), self.MINE)[0])          # one without a forward may go unnamed
        f = self.forward()
        f["fits"][1]["forward"] = 7333.0      # the refused one
        self.assertTrue(V.forwards_ok(f, self.MINE)[0])

    def test_a_wrong_forward_price_or_flag_fails(self):
        for part, i, key, value in (("fits", 0, "forward", 7210.02), ("fits", 0, "made_at", 7209.98), ("fits", 1, "made_at", 7210.02),
                                    ("etf_fits", 0, "forward", 719.502), ("fits", 1, "ok", True)):
            f = self.forward()
            f[part][i][key] = value
            ok, text = V.forwards_ok(f, self.MINE)
            self.assertFalse(ok, (part, key))
            self.assertIn("1 off", text)
        self.assertFalse(V.forwards_ok(self.forward(fits=[]), self.MINE)[0])                                  # today's own forward left out

    def test_the_basket_the_move_left_and_the_sister_quotes(self):
        base, lent = Tolerances(), [{"root": "NDXP", "expiry": "2026-12-24T13:00:00-05:00", "by": "QQQ", "quoted": 34}]
        move = {"expiration": "2026-12-24", "atm_strike": 7200.0, "one_sigma_points": 40.0, "straddle_mid_points": 63.5}
        mine = base.mine(kinds={"quote": 40, "beyond": 3}, forwards=self.MINE, basket=["2026-12-24", "2026-12-28"], lent=lent,
                         move={"expiration": "2026-12-24", "strike": 7200.0, "points": 40.1, "straddle": 63.5})
        for kw, bad in (({}, set()), ({"basket": ["2026-12-24"]}, {"basket"}), ({"forward": self.forward()}, {"sister quotes"}),
                        ({"forward": self.forward(lent=[{**lent[0], "quoted": 33}])}, {"sister quotes"}),
                        ({"expected_move": {**move, "one_sigma_points": 40.4}}, {"move left"}), ({"expected_move": {**move, "atm_strike": 7205.0}}, {"move left"}),
                        ({"expected_move": {**move, "expiration": "2026-12-28"}}, {"move left"}), ({"expected_move": {**move, "straddle_mid_points": None}}, {"move left"})):
            app = base.app(**{"forward": self.forward(lent=lent), "basket": ["2026-12-24", "2026-12-28"], "expected_move": move, **kw})
            self.assertEqual({n for n, ok, _ in V.compare(app, mine) if not ok}, bad, kw)

    def test_the_dealer_trades_within_half_a_percent_of_all_of_them(self):
        base, until = Tolerances(), when(2026, 12, 9, 16)
        mine = base.mine(trades={"fall_1pct_usd": (4e9, 6e9), "rise_1pct_usd": (-5e9, 7e9), "charm_to_close_usd": (1e7, 8e9), "charm_until": until})
        right = {"fall_1pct_usd": 4.02e9, "rise_1pct_usd": -5.03e9, "charm_to_close_usd": -2e7, "charm_until": "2026-12-09T16:00:00-05:00"}
        for kw, ok in (({}, True), ({"fall_1pct_usd": 4.04e9}, False), ({"charm_to_close_usd": 6e7}, False), ({"charm_to_close_usd": None}, False),
                       ({"charm_until": "2026-12-10T16:00:00-05:00"}, False)):
            got = {n: good for n, good, _ in V.compare(base.app(extras={"greeks": {**right, **kw}}), mine)}
            self.assertIs(got["dealer trades"], ok, kw)
        self.assertNotIn("dealer trades", {n for n, *_ in V.compare(base.app(extras={"greeks": {"vanna": 1.0}}), mine)})       # a pass saved before

    def test_a_net_of_nothing_is_compared_without_a_percentage(self):
        """A call and a put at one strike share one volatility: equal open interest nets exactly 0."""
        base = Tolerances()
        for app, ok in ((0.0, True), (1e6, False)):
            got = {n: (good, text) for n, good, text in V.compare(base.app(net=app), base.mine(net=0.0))}
            self.assertEqual(got["net"], (ok, f"app {app / 1e9:.3f}B recount 0.000B"))

    def test_the_kinds_are_counted_exactly(self):
        base = Tolerances()
        for beyond, ok in ((3, True), (4, False)):
            mine = base.mine(kinds={"quote": 40, "between": 0, "beyond": beyond, "vendor": 0, "nearest strike": 0}, forwards=self.MINE)
            got = {n: good for n, good, _ in V.compare(base.app(forward=self.forward()), mine)}
            self.assertEqual((got["volatilities"], got["forwards"]), (ok, True))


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
        self.assertEqual(V.RULES_SINCE, datetime(2026, 12, 27, 14, 30, 0, tzinfo=UTC))      # one volatility per strike, 27 Dec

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
