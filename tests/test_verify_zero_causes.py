"""tools/verify_zero_causes.py: the recount of what zero gamma hangs on. Made-up chains only."""
import json
import math
import random
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from gexpro import zero_causes
from tools import verify_zero_causes as V

S, ASOF = 1000.0, 1_800_000_000.0


def chain(seed: int, days=(1, 9, 30)) -> list:
    """Two roots' contracts with a skewed smile, calls heavy above the price and puts below, a few strikes without open interest."""
    rnd, out = random.Random(seed), []
    for d in days:
        t = d / 365
        for root, step, shift in (("IDX", 10, 0.0), ("ETF", 25, 3.7)):
            for i in range(int(400 / step) + 1):
                k = 800 + shift + i * step
                x = math.log(k / S) / math.sqrt(t + 0.02)
                iv = 0.16 - 0.10 * x + 0.12 * x * x + rnd.uniform(-0.002, 0.002)
                for call in (True, False):
                    near = math.exp(-abs(k - (1030 if call else 975)) / 40)
                    out.append({"key": (root, d), "k": k, "t": t, "c": math.exp(0.03 * t), "df": math.exp(-0.04 * t), "iv": iv, "call": call,
                                "size": 0.0 if rnd.random() < 0.15 else round(near * rnd.uniform(2e4, 6e4)) * (1.0 if call else 1.15)})
    return out


def cdf(x):
    return 0.5 * math.erfc(-x / math.sqrt(2))


def hedge(xs: list, p: float, vol) -> float:
    """Sum of sign x size x delta at the price p, vol(contract, p) its volatility: no gamma and no vanna in it."""
    total = 0.0
    for x in xs:
        v = vol(x, p) * math.sqrt(x["t"])
        d1 = math.log(x["c"] * p / x["k"]) / v + v / 2
        total += (1 if x["call"] else -1) * x["size"] * x["df"] * x["c"] * (cdf(d1) if x["call"] else cdf(d1) - 1)
    return total


class Formula(unittest.TestCase):
    def test_gamma_and_vanna_are_the_change_of_the_delta(self):
        p, k, t, c, df, v, dv, e = 1000.0, 1040.0, 0.05, 1.004, 0.99, 0.2, -0.0004, 1e-3
        delta = lambda q: df * c * cdf(math.log(c * q / k) / (z := (v + dv * (q - p)) * math.sqrt(t)) + z / 2)
        self.assertAlmostEqual(V.slope_of_delta(p, k, t, c, df, v, dv), (delta(p + e) - delta(p - e)) / (2 * e), places=9)

    def test_smile(self):
        read = V.curve([(100, 0.2), (110, 0.3), (100, 0.4)])
        for k, v in ((90, 0.3), (100, 0.3), (105, 0.3), (120, 0.3)):
            self.assertAlmostEqual(read(k), v)
        self.assertAlmostEqual(V.curve([(100, 0.2), (120, 0.3)])(105), 0.225)

    def test_nearest_of_two_crossings_and_none(self):
        self.assertAlmostEqual(V.nearest([1, 2, 3, 4], [-1, 1, 1, -3], 3.4), 3.25)
        self.assertEqual(V.nearest([1, 2, 3], [1, 0, 2], 3), 2)
        self.assertIsNone(V.nearest([1, 2], [1, 2], 1))

    def test_volatility_that_moves_with_price_is_the_change_of_the_whole_hedge(self):
        """At the price itself both rules leave each volatility where it is; only the slope is there: compared with the difference of the
        hedge, the volatility's part over h and gamma's over a hundredth of a point."""
        xs = chain(5)
        groups, smile = V.sum_up(xs), {k: V.curve([(x["k"], x["iv"]) for x in xs if x["key"] == k]) for k in {x["key"] for x in xs}}
        h, e = V.HALF * S, 0.01
        for rule, vol in (("falls", lambda x, p: x["iv"] + smile[x["key"]](p) - smile[x["key"]](S)),
                          ("goes", lambda x, p: smile[x["key"]](x["k"] * S / p))):
            gamma = (hedge(xs, S + e, lambda x, p: x["iv"]) - hedge(xs, S - e, lambda x, p: x["iv"])) / (2 * e)
            vanna = 0.0
            for x in xs:
                up, down = vol(x, S + h), vol(x, S - h)
                b = 1e-5
                vanna += (hedge([x], S, lambda *_: x["iv"] + b) - hedge([x], S, lambda *_: x["iv"] - b)) / (2 * b) * (up - down) / (2 * h)
            net = V.moved(groups, [S], S, rule)[0] / (S * S / 100)
            self.assertLess(abs(net - gamma - vanna), 1e-4 * abs(gamma) + 1e-4 * abs(vanna), rule)

    def test_same_prices_as_the_app_on_made_up_chains(self):
        for seed in (1, 2, 3):
            near, later = chain(seed), chain(seed + 50, (80, 200))
            rows = lambda xs: [(x["key"], ASOF + x["t"] * 365 * 86400, x["call"], x["k"], math.log(x["c"]), x["df"] * x["c"], x["iv"],
                                (1 if x["call"] else -1) * x["size"]) for x in xs]
            app = zero_causes.causes(rows(near), ASOF, S, (0.05, 201, "usd_per_1pct"), rows(later))
            mine = V.prices(near, S, later)
            for a, b in (("same", "same"), ("calls_less", "calls"), ("puts_less", "puts"), ("falls", "falls"), ("goes", "goes"), ("far", "far")):
                self.assertIsNotNone(mine[b], (seed, b))
                self.assertAlmostEqual(app[a], mine[b], places=4, msg=f"{seed} {a}")


class Compare(unittest.TestCase):
    MINE = {"same": 1000.0, "calls": 1010.0, "puts": 985.0, "falls": 1004.0, "goes": 994.0, "far": None}

    def answer(self, **new):
        zeros = {"sign": [1010.0, 985.0], "vol": [1004.0, 994.0], "far": [None], **new}
        return {"zero_gamma": 1000.0, "causes": [{"key": k, "zeros": zeros[k]} for k in ("far", "sign", "vol")]}

    def test_right_and_wrong(self):
        self.assertTrue(all(x[3] for x in V.compare(self.answer(), self.MINE, 1000.0)))
        for new in ({"sign": [1010.0, 985.3]}, {"vol": [None, 994.0]}, {"far": [1001.0]}):
            self.assertTrue(any(not x[3] for x in V.compare(self.answer(**new), self.MINE, 1000.0)), new)

    def test_the_far_cause_left_out_is_seen(self):
        a = self.answer()
        a["causes"].pop(0)
        self.assertTrue(any(not x[3] for x in V.compare(a, self.MINE, 1000.0)))

    def test_nothing_to_check_is_a_skip_and_a_failed_count_is_not(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.json"
            for why, code in (("no calculation on Tradier's quotes since INTRAQ started", 0),
                              ("this count did not come out at the levels' own zero gamma", 1)):
                f.write_text(json.dumps({"NQ": {"status": "unavailable", "why": why}}), encoding="utf-8")
                self.assertEqual(V.main(["--answers", str(f), "--base", d]), code)

    def test_the_sweep_is_found_by_its_end(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "far_chain.json").write_text(json.dumps({"days": {"2026-12-28": {
                "14:40": {"started": "2026-12-28T19:40:00+00:00", "finished": "2026-12-28T19:51:00+00:00"}, "15:40": {"started": "x"}}}}))
            self.assertEqual(V.started(Path(d), "2026-12-28T19:51:00+00:00"), datetime(2026, 12, 28, 19, 40, tzinfo=timezone.utc))


if __name__ == "__main__":
    unittest.main()
