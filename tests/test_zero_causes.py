"""What zero gamma hangs on (gexpro/zero_causes.py, the line under the Levels page's key levels), on made-up chains: nothing changed
must be the engine's own zero gamma, the search outward must find what the whole grid has, and the change of the hedge must be what
the hedge itself does. Tolerances fixed before the first run."""
import io
import json
import math
import os
import pickle
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from gexpro import zero_causes as Z
from gexpro.site import page_js
from gexsys import engine, pricing, regime
from gexsys.models import OptionType
from gexsys.providers import tradier_raw
from gexsys.providers.synthetic import make_chain
from tools import verify_zero_causes as R

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()
CFG = engine.EngineConfig(recompute_greeks="always")
GRID = (CFG.grid_pct, CFG.grid_steps, CFG.unit)


def passes():
    """Results with a crossing below price, above it, with each expiry on its own carry, and without any."""
    for spot, seed, tilt, carry in ((5800, 7, 1.0, False), (5650, 3, 1.0, False), (5800, 5, 1.6, False), (5800, 7, 1.0, True), (5800, 7, 0.0, False)):
        snap = make_chain("SPX", spot=spot, dtes=(0, 1, 3, 7, 14, 30), n_strikes=60, seed=seed)
        # tilt: puts weigh so many times their made-up open interest
        snap = replace(snap, contracts=[c if c.option_type == OptionType.CALL else c.but(open_interest=c.open_interest * tilt) for c in snap.contracts])
        res = engine.compute(snap, CFG, snap.fetched_at)
        if carry:
            rows = [replace(r, carry=(1 + 0.03 * r.t_years, math.exp(-0.04 * r.t_years))) for r in res.rows]
            prof, _ = engine.gamma_profile(rows, snap, CFG, res.spot)
            res = replace(res, rows=rows, zero_gamma=min(engine.find_crossings(prof), key=lambda x: abs(x - res.spot)))
        yield res, snap


def hedge(rows, asof, s, p, how, at=None):
    """The modeled hedge itself: the sum of sign x size x delta at the price p, each volatility where `how` puts it at the price `at`."""
    sm, at, tot = Z.smiles(rows), p if at is None else at, 0.0
    for g, exp, _, k, lnc, dq, vol, w in rows:
        v = vol + (0 if how is None else Z.read(sm[g], at) - Z.read(sm[g], s) if how == "falls" else Z.read(sm[g], k * s / at) - Z.read(sm[g], k))
        sv = max(v, pricing.MIN_VOL) * math.sqrt(Z.years(exp, asof))
        tot += w * dq * pricing.norm_cdf((math.log(p / k) + lnc) / sv + 0.5 * sv)
    return tot


class TheCount(unittest.TestCase):
    def test_nothing_changed_is_the_engines_zero_gamma(self):
        found = 0
        for res, snap in passes():
            got = Z.causes(Z.pack(res, snap), res.asof.timestamp(), res.spot, GRID)["same"]
            if res.zero_gamma is None:
                self.assertIsNone(got)
            else:
                found += 1
                self.assertLess(abs(got - res.zero_gamma), 1e-6)        # the app asks for 0.01
        self.assertGreaterEqual(found, 3)

    def test_a_quarter_less_is_the_engine_with_a_quarter_less_open_interest(self):
        res, snap = next(passes())
        got = Z.causes(Z.pack(res, snap), res.asof.timestamp(), res.spot, GRID)
        for name, side in (("calls_less", OptionType.CALL), ("puts_less", OptionType.PUT)):
            less = replace(snap, contracts=[c.but(open_interest=c.open_interest * (1 - regime.LESS)) if c.option_type == side else c for c in snap.contracts])
            self.assertAlmostEqual(got[name], engine.compute(less, CFG, snap.fetched_at).zero_gamma, 6)

    def test_the_search_outward_finds_what_the_whole_grid_has(self):
        n = 0
        for res, snap in passes():
            rows, asof, s = Z.pack(res, snap), res.asof.timestamp(), res.spot
            pct, steps, unit = GRID
            grid = [s * (1 - pct) + 2 * pct * s * i / (steps - 1) for i in range(steps)]
            for how in ("falls", "goes"):
                f = Z.moving(rows, asof, s, how)
                xs = engine.find_crossings([(p, f(p) * engine.unit_scale(unit, p)) for p in grid])
                want, got = min(xs, key=lambda x: abs(x - s), default=None), Z.nearest(f, s, *GRID)
                n += want is not None
                self.assertEqual(got is None, want is None)
                if want is not None:
                    self.assertAlmostEqual(got, want, 6)
        self.assertGreaterEqual(n, 6)

    def test_of_several_crossings_the_nearest_on_either_side(self):
        for zeros, want in (((-3.1, 1.4), 1.4), ((-1.2, 1.4), -1.2), ((-0.04, 0.03), 0.03), ((4.7,), 4.7), ((-4.99,), -4.99), ((), None)):
            def f(p):                                           # changes sign at 100 + each of them, in a price of 100
                return math.prod((p - 100 - z) for z in zeros) + (0 if zeros else 1)
            got = Z.nearest(f, 100.0, 0.05, 201, "delta_per_point")
            self.assertEqual(got is None, want is None)
            if want is not None:
                self.assertLess(abs(got - 100 - want), 0.025)            # a straight line over a cell of 0.05

    def test_it_asks_only_for_the_prices_up_to_the_crossing(self):
        asked = []
        Z.nearest(lambda p: asked.append(p) or p - 100.42, 100.0, 0.05, 201, "delta_per_point")
        self.assertLess(len(asked), 25)
        self.assertEqual(len(asked), len(set(asked)))


class TheVolatility(unittest.TestCase):
    def test_the_smile_is_read_as_the_engine_reads_it(self):
        res, snap = next(passes())
        mine, theirs = Z.smiles(Z.pack(res, snap)), engine.iv_smiles((r.contract, r.iv) for r in res.rows)
        for (root, exp), sm in mine.items():
            e = datetime.fromisoformat(exp)
            for k in (3000, sm[0][0], sm[0][3], sm[0][3] + 1.7, sm[0][-1], 9000):
                self.assertAlmostEqual(Z.read(sm, k), engine.borrow_iv(theirs, root, e, k), 12)

    def test_it_is_what_the_hedge_itself_does(self):
        """gamma + vanna x the volatility's slope against the hedge worked out a little to either side of the price."""
        for res, snap in list(passes())[:4]:
            rows, asof, s = Z.pack(res, snap), res.asof.timestamp(), res.spot
            for how in ("falls", "goes"):
                f = Z.moving(rows, asof, s, how)
                for p in (0.97 * s, s, 1.012 * s):
                    e, h, sm = 1e-3, Z.HALF * s, Z.smiles(rows)
                    size = sum(abs(r[7]) for r in rows) / s * 1e-3
                    by_price = (hedge(rows, asof, s, p + e, how, p) - hedge(rows, asof, s, p - e, how, p)) / (2 * e)
                    # the slope is that over a 1% move; the volatility then moves by a little of it
                    by_vol, tiny = 0.0, 1e-5
                    for g, exp, _, k, lnc, dq, vol, w in rows:
                        at = (lambda q: Z.read(sm[g], q) - Z.read(sm[g], s)) if how == "falls" else (lambda q: Z.read(sm[g], k * s / q) - Z.read(sm[g], k))
                        slope, v, sq = (at(p + h) - at(p - h)) / (2 * h), vol + at(p), math.sqrt(Z.years(exp, asof))
                        d = lambda x: pricing.norm_cdf((math.log(p / k) + lnc) / (x * sq) + 0.5 * x * sq)
                        by_vol += w * dq * (d(v + tiny) - d(v - tiny)) / (2 * tiny) * slope
                    self.assertLess(abs(f(p) - by_price - by_vol), size)

    def test_a_flat_smile_has_nothing_to_move(self):
        res, snap = next(passes())
        flat = [(*r[:6], 0.18, r[7]) for r in Z.pack(res, snap)]
        got = Z.causes(flat, res.asof.timestamp(), res.spot, GRID)
        self.assertAlmostEqual(got["falls"], got["same"], 6)
        self.assertAlmostEqual(got["goes"], got["same"], 6)

    def test_the_two_ways_stand_on_either_side(self):
        """With volatility higher at lower strikes, one way adds what the other takes off, to first order."""
        res, snap = next(passes())
        got = Z.causes(Z.pack(res, snap), res.asof.timestamp(), res.spot, GRID)
        self.assertLess((got["falls"] - got["same"]) * (got["goes"] - got["same"]), 0)


class TheLaterExpiries(unittest.TestCase):
    def test_added_they_are_the_engine_over_all_of_them(self):
        snap = make_chain("SPX", spot=5800, dtes=(0, 1, 3, 7, 14, 30, 60, 90), n_strikes=60)
        wide = replace(CFG, max_dte=100.0)
        near, every = engine.compute(snap, CFG, snap.fetched_at), engine.compute(snap, wide, snap.fetched_at)
        got = Z.work(Z.pack(near, snap), near.asof.timestamp(), near.spot, GRID, pickle.dumps(Z.pack(every, snap)), None)
        # the saved sweep given here holds the near ones too: what the levels already count is not counted twice
        self.assertEqual(got["far_n"], len(every.rows) - len(near.rows))
        self.assertAlmostEqual(got["zeros"]["same"], near.zero_gamma, 6)
        self.assertAlmostEqual(got["zeros"]["far"], every.zero_gamma, 6)

    def test_a_saved_sweep_is_read_by_the_levels_own_path(self):
        """Made-up answers saved as gexpro/far_chain.py saves them; the expirations' list is not among them (it is asked once a day)."""
        t0 = datetime(2026, 12, 22, 14, 40, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"GITHUB_ACTIONS": ""}):       # Tradier's reader refuses to run there; nothing real is read here
            raw = tradier_raw.RawStore(Path(tmp))
            save = lambda path, params, body, s: raw.save("NDX", path, params, 200, {"Date": f"{t0 + timedelta(seconds=s):%a, %d %b %Y %H:%M:%S} GMT"},
                                                          json.dumps(body).encode(), t0 + timedelta(seconds=s))
            save("/markets/quotes", {"symbols": "NDX,QQQ"}, {"quotes": {"quote": [
                {"symbol": "NDX", "last": 25000.0}, {"symbol": "QQQ", "last": 610.0}]}}, 0)
            for i, (sym, exp, mid) in enumerate((("NDX", "2027-03-19", 25000.0), ("QQQ", "2027-03-19", 610.0), ("NDX", "2027-06-17", 25000.0))):
                days, opts = (datetime.fromisoformat(exp + "T20:00+00:00") - t0).total_seconds() / 86400, []
                for j in range(-8, 9):
                    k = mid * (1 + 0.01 * j)
                    for kind in ("call", "put"):
                        px = pricing.bsm_price(mid, k, days / 365, 0.04, 0.007, 0.2, kind == "call")
                        opts.append({"symbol": f"{sym}{exp}{kind}{j}", "root_symbol": sym, "option_type": kind, "strike": k, "expiration_date": exp,
                                     "contract_size": 100, "open_interest": 50 + j, "bid": px * .999, "ask": px * 1.001, "bid_date": int(t0.timestamp() * 1000)})
                save("/markets/options/chains", {"symbol": sym, "expiration": exp, "greeks": "true"}, {"options": {"option": opts}}, 10 + i)
            got = {"day": "2026-12-22", "started": (t0 - timedelta(seconds=1)).isoformat(), "finished": (t0 + timedelta(seconds=60)).isoformat()}
            rows = Z.far_rows(tmp, "NDX", got, replace(CFG, forward_math=True, max_dte=45.0))
        self.assertEqual({r[0][0] for r in rows}, {"NDX", "QQQ"})
        self.assertEqual(len({r[1] for r in rows if r[0][0] == "NDX"}), 2)
        self.assertEqual(len(rows), 3 * 17 * 2)
        for r in rows:
            self.assertAlmostEqual(r[6], 0.2, 2)                                    # the volatility its quotes were made with
        self.assertGreater(min(r[3] for r in rows), 20000)                         # the ETF's strikes in index prices

    def test_which_sweep(self):
        now = datetime(2026, 12, 28, 16, 0, tzinfo=timezone.utc)
        rec = lambda saved, done: {"started": "a", "finished": done, "want": 100, "saved": saved}
        state = {"days": {"2026-12-24": {"09:40": rec(100, "t1"), "12:40": rec(97, "t2")}, "2026-12-28": {"09:40": rec(60, "t3"), "10:40": rec(99, None)}}}
        self.assertEqual(Z.sweep(state, now)["finished"], "t2")                     # today's: one too thin, one not finished
        self.assertIsNone(Z.sweep(state, now + timedelta(days=3)))
        self.assertIsNone(Z.sweep({}, now))


class TheAnswer(unittest.TestCase):
    ZEROS = {"same": 100.0, "calls_less": 104.0, "puts_less": 97.0, "falls": 101.0, "goes": 94.0, "far": 100.5}

    def test_calls_or_puts_come_first_and_a_missing_sweep_is_left_out(self):
        self.assertEqual([c["key"] for c in Z.answer(self.ZEROS, 100.0)["causes"]], ["sign", "vol", "far"])
        self.assertEqual([c["key"] for c in Z.answer({k: v for k, v in self.ZEROS.items() if k != "far"}, 100.0)["causes"]], ["sign", "vol"])

    def test_no_answer_when_the_path_does_not_come_out_at_the_saved_zero_gamma(self):
        self.assertEqual(Z.answer(self.ZEROS, 100.009)["status"], "ok")
        for same in (100.011, None):
            self.assertEqual(Z.answer(self.ZEROS, same)["status"], "unavailable")
        self.assertEqual(Z.answer({**self.ZEROS, "same": None}, 100.0)["status"], "unavailable")


class TheComponent(unittest.TestCase):
    def setUp(self):
        _, self.snap = next(passes())
        self.t, self.calls, self.inp = datetime(2026, 10, 20, 15, 1, tzinfo=timezone.utc), [], {}
        self.give(self.t)
        self.c = Z.ZeroCauses(Path("nowhere"), dict, call=self.call, inputs=self.inp.get, now=lambda: self.t)

    def give(self, asof):
        self.inp["NQ"] = {"res": engine.compute(self.snap, CFG, asof), "snap": self.snap, "cfg": CFG}

    def call(self, name, *args):
        self.calls.append(name)
        return Z.work(*args)

    def ask(self, m="NQ"):
        code, first = self.c.serve({"market": [m]})
        while self.c.counting:
            time.sleep(.01)
        return code, first, self.c.latest(m) if code == 200 else None

    def test_once_a_half_hour_and_only_for_a_new_pass(self):
        _, first, a = self.ask()
        self.assertEqual((first["status"], first["working"]), ("unavailable", True))       # nobody waits for it
        self.assertEqual((a["status"], a["asof"], a["working"]), ("ok", self.t.isoformat(), False))
        self.assertIn("no complete sweep", a["far"]["why"])
        self.give(self.t + timedelta(minutes=10))
        self.t += timedelta(minutes=10)
        self.assertEqual(self.ask()[2]["asof"], a["asof"])                                  # the same half hour
        self.t += timedelta(minutes=30)
        self.assertEqual(self.ask()[2]["asof"], (self.t - timedelta(minutes=30)).isoformat())
        self.t += timedelta(minutes=30)
        self.ask()                                                                          # a new half hour, no new pass
        self.assertEqual(len(self.calls), 2)

    def test_an_answer_long_before_the_levels_is_not_shown(self):
        self.ask()
        self.t += timedelta(hours=2)
        self.give(self.t)
        self.assertEqual(self.ask()[1]["why"], "being worked out")

    def test_without_the_data_it_says_why(self):
        self.assertEqual(self.ask("XX")[0], 404)
        self.assertEqual(self.c.latest("ES")["status"], "unavailable")
        self.assertIn("Tradier", self.c.latest("ES")["why"])

    def test_no_new_count_in_the_last_15_minutes_before_options_expire(self):
        _, _, before = self.ask()
        end = min(r.contract.expiration for r in self.inp["NQ"]["res"].rows)
        self.t = end - timedelta(minutes=14)
        self.give(self.t)
        self.assertEqual(self.ask()[2]["why"], "not counted in the last 15 minutes before options expire")      # nothing young enough is kept
        self.c.kept["NQ"] = {**before, "asof": (end - timedelta(minutes=40)).isoformat()}
        self.assertEqual((self.ask()[2]["status"], len(self.calls)), ("ok", 1))                                 # the last answer stays, with its time
        self.t = end + timedelta(minutes=1)
        self.give(self.t)
        self.assertEqual((self.ask()[2]["asof"], len(self.calls)), (self.t.isoformat(), 2))

    def test_too_few_volatilities_is_not_no_zero_gamma_near_price(self):
        for status, want in (("UNAVAILABLE: only 40% of gross GEX has IV for re-pricing", "too few contracts have a volatility"),
                             ("NO CROSSING within +/-5.0% of reference", "found no zero gamma near price")):
            self.inp["NQ"]["res"] = replace(self.inp["NQ"]["res"], zero_gamma=None, zero_gamma_status=status)
            self.assertIn(want, self.c.work("NQ", self.inp["NQ"])["why"])

    def test_a_failed_calculation_is_named(self):
        self.c.call = lambda *a: 1 / 0
        with self.assertLogs("gexpro.zero_causes", "ERROR"):
            a = self.ask()[2]
        self.assertEqual((a["status"], a["why"]), ("unavailable", "the calculation failed (ZeroDivisionError)"))

    def test_the_hosted_site_gets_nothing(self):
        self.assertEqual((self.c.build_static(None, None), self.c.sources()), ({}, []))


class TheQuestion(unittest.TestCase):
    """The recount asks the app: a first question starts the calculation, so "being worked out" is not yet "nothing to check"."""
    def asked(self, answers):
        """answers: {market: [its answers in turn, the last one for good]}. (what ask() gave, seconds waited)."""
        waited = []

        def opened(url, timeout):
            of = answers[url[-2:]]
            return io.BytesIO(json.dumps(of.pop(0) if len(of) > 1 else of[0]).encode())
        with mock.patch.object(R.urllib.request, "urlopen", opened):
            return R.ask("http://x", ("NQ", "ES"), waited.append), sum(waited)

    def test_it_waits_for_a_first_answer(self):
        busy, ok = {"status": "unavailable", "why": "being worked out", "working": True}, {"status": "ok", "working": False}
        self.assertEqual(self.asked({"NQ": [busy, busy, ok], "ES": [busy, ok]}), ({"NQ": ok, "ES": ok}, 2 * R.AGAIN_S))
        late = {"status": "unavailable", "why": "no calculation", "working": False}
        self.assertEqual(self.asked({"NQ": [{**ok, "working": True}], "ES": [late]})[1], 0)      # an answer is there, or none will come
        got, waited = self.asked({"NQ": [busy], "ES": [ok]})
        self.assertEqual(got["NQ"], busy)
        self.assertTrue(R.WAIT_S <= waited < R.WAIT_S + R.AGAIN_S)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TheSentence(unittest.TestCase):
    A = {"status": "ok", "asof": "2026-12-28T15:58:00+00:00", "zero_gamma": 100.0, "far": {"asof": "2026-12-24T17:51:00+00:00", "contracts": 5},
         "causes": [{"key": "sign", "zeros": [104.0, 97.0]}, {"key": "vol", "zeros": [101.0, 99.0]}, {"key": "far", "zeros": [100.5]}]}

    def run_js(self, what):
        """The page's own code, with a clock that says the 28th is today."""
        src = "\n".join([re.search(rf"^const {n} = .*$", JS, re.M).group(0) for n in ("num", "esc", "futPx", "ZC_IF", "zcGot", "zcFarAt", "zcFut")]
                        + ["const STATIC = false, zcLoad = () => {}, el = {zcRow: {}, zcLine: {}}, $ = id => el[id];",
                           "const refWhen = t => t.includes('-28T') ? '10:58 AM ET' : 'Dec 24, 12:51 PM ET';"]
                        + ["function " + n + JS.split("function " + n, 1)[1].split("\n}\n", 1)[0] + "\n}" for n in ("zcSay", "zcPx", "zcAll", "zcDraw")]
                        + [f"console.log(JSON.stringify({what}))"])
        return json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)

    def say(self, a, chain="tradier"):
        return self.run_js(f"zcSay({json.dumps(a)}, {json.dumps(chain)}, z => z * 10)")

    def text(self, *zeros, **more):
        """The line's words for the prices of sign, vol and far."""
        return re.sub(r"<[^>]+>", "", self.say({**self.A, "causes": [{"key": k, "zeros": z} for k, z in zip(("sign", "vol", "far"), zeros)], **more}))

    def test_the_words(self):
        html = self.say(self.A)
        self.assertEqual(re.sub(r"<[^>]+>", "", html),
                         "Zero gamma: 970 to 1,040 if calls or puts count a quarter less. "
                         "Between these prices modeled gamma can be positive or negative. Estimate, 10:58 AM ET")
        self.assertEqual(re.findall(r"<b>(.*?)</b>", html), ["970 to 1,040"])
        self.assertNotRegex(html, r"(?i)\b(buy|sell|should|target|firm)\b|pts|points away")

    def test_another_cause_is_named_only_past_those_two_prices(self):
        self.assertIn("less, 1,041 with the expiries past 45 days (their quotes: Dec 24, 12:51 PM ET). Between", self.text([104, 97], [101, 99], [104.1]))
        self.assertIn("less, 960 to 1,010 if volatility moves with price. Between", self.text([104, 97], [101, 96], [104]))
        self.assertIn("less, 990 or none near price if volatility moves with price. Estimate", self.text([104, 97], [None, 99]))
        three = self.text([104, 97], [101, 96], [104.1])                      # all three named: without the closing sentence, or the line takes a row more and the page moves
        self.assertIn("less, 960 to 1,010 if volatility moves with price, 1,041 with the expiries past 45 days (their quotes: Dec 24, 12:51 PM ET). Estimate", three)

    def test_none_near_price_and_missing(self):
        one = self.text([None, 97], [99, 101], [96])                          # open above 970: only a price under it lies outside
        self.assertIn("Zero gamma: 970 or none near price if calls or puts count a quarter less, 960 with the expiries", one)
        self.assertNotIn("volatility", one)
        self.assertNotIn("Between", one)                                                    # no prices to stand between
        self.assertIn("Zero gamma: 1,040 or none near price if calls or puts count a quarter less. Estimate", self.text([104, None], [99, 101], [96]))
        self.assertIn("Zero gamma: none near price if calls or puts count a quarter less. Estimate", self.text([None, None], [None, 101], [96]))
        self.assertEqual(self.say({"status": "unavailable", "why": "being worked out"}), "What zero gamma hangs on: unavailable, being worked out.")
        self.assertIn("needs Tradier", self.say(self.A, "occ+lse"))
        self.assertEqual(self.say(None), "")

    def world(self, a, mapping):
        return "{market: 'NQ', result: {summary: {chain: 'tradier'}, mapped: " + (json.dumps({"mapping": mapping}) if mapping else "null") + "}}"

    def test_the_page_prints_futures_prices(self):
        """The answer is in index prices; the tiles above the line are futures (found by planting the fault, 29 Dec 2026)."""
        for mapping, want in (({"factor": 10.0, "offset": 25.0}, "995 to 1,065"), (None, "97 to 104")):
            got = self.run_js(f"(zcGot.NQ = {{at: 0, ans: {json.dumps(self.A)}}}, zcDraw({self.world(self.A, mapping)}), [el.zcLine.innerHTML, zcAll({self.world(self.A, mapping)})])")
            self.assertIn(f"<b>{want}</b>", got[0])
            self.assertIn(f"less: {want}\n", got[1])

    def test_the_question_mark_has_every_price_and_the_age_of_the_later_quotes(self):
        ask = lambda a: self.run_js(f"(zcGot.NQ = {{at: 0, ans: {json.dumps(a)}}}, zcAll({self.world(a, {'factor': 10.0, 'offset': 0})}))")
        self.assertEqual(ask(self.A).split("\n"), ["Zero gamma as counted, 10:58 AM ET: 1,000", "Calls or puts count a quarter less: 970 to 1,040",
                                                   "Volatility moves with price: 990 to 1,010",
                                                   "With the expiries past 45 days (their quotes: Dec 24, 12:51 PM ET): 1,005"])
        self.assertIn("With the expiries past 45 days: unavailable, no sweep", ask({**self.A, "far": {"why": "no sweep"}, "causes": self.A["causes"][:2]}))
        self.assertIn("unavailable, being worked out", ask({"status": "unavailable", "why": "being worked out"}))
        self.assertEqual(ask(None), "No answer yet")

    def test_the_help_says_the_models_own_numbers(self):
        text = re.sub(r"<[^>]+>", "", JS[JS.index("  zero_causes: {title"):JS.index("  by_strike: {title")])
        self.assertEqual(regime.LESS, 0.25)
        self.assertIn("a quarter less", text)
        for m in ("nq", "es"):
            self.assertEqual(json.loads((ROOT / f"configs/free_{m}.json").read_text(encoding="utf-8"))["engine"]["max_dte"], 45)
        self.assertIn("past 45 days", text)
        self.assertEqual(Z.SLOT_S, 1800)
        self.assertIn("at most every half hour", text)
        self.assertEqual(Z.LAST, timedelta(minutes=15))
        self.assertIn("not in the last 15 minutes before options expire", text)
        self.assertIn("two assumptions wrong at once can move it further", text)            # never surer than the count
        self.assertNotIn("firm", text)
        self.assertEqual(regime.STAY, 0.15)
        self.assertIn("until 15% less would turn it", text)


if __name__ == "__main__":
    unittest.main()
