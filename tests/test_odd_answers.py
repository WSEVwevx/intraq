"""One value of another kind than an answer's own documents say never leaves the levels standing still: the backup stands in for that
calculation, and a check that only compares two sources says so and ends nothing."""
import io
import json
import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from gexsys.models import ChainSnapshot, Quality, SourceKind
from gexsys.providers import tradier, tradier_raw
from gexsys.providers.base import AuthError
from tests.test_tradier import CLEAN, NOW, Fake, provider


class Spoiled(Fake):
    """A whole answer but for one value, while `spoil` is set: (a part of the address, what is done to the answer)."""
    spoil = None

    def __call__(self, req, timeout=None):
        got = super().__call__(req, timeout)
        if self.spoil and self.spoil[0] in req.full_url:
            body = json.loads(got.read())
            self.spoil[1](body)
            got = io.BytesIO(json.dumps(body).encode())
        return got


def first(**odd):
    """The NDX chain's first contract with these values."""
    return "chains?symbol=NDX", lambda body: body["options"]["option"][0].update(odd)


def every(kind="", **odd):
    """Every contract of this kind, in the index's chain and the ETF's, with these values."""
    return "chains?", lambda body: [o.update(odd) for o in body["options"]["option"] if kind in o["option_type"]]


ODD = {
    "a date that is none": ("expirations?symbol=NDX", lambda body: body["expirations"]["date"].insert(0, None)),
    "a contract that is none": ("chains?symbol=NDX", lambda body: body["options"]["option"].append(None)),
    "options as a word": ("chains?symbol=NDX", lambda body: body.update(options="none")),
    "greeks as a word": first(greeks="n/a"),
    "a strike of 400 digits": first(strike=int("7" * 400)),
    "a quote's time out of range": first(bid_date=1e300),
    "a contract size without end": first(contract_size=float("inf")),
    "an open interest beyond any": first(open_interest=1e300),
    "no open interest in any contract": every(open_interest=0),
    "no open interest in a call": every("call", open_interest=None),
    "a price below every strike": ("/quotes", lambda body: body["quotes"]["quote"][0].update(last=1)),
}


class OddAnswers(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, CLEAN, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.fresh()

    def fresh(self):
        self.net = Spoiled()
        self.p = provider(self.net)
        estimate = ChainSnapshot(underlying="NDX", source_kind=SourceKind.INDEX, spot=1.0, spot_time=None, spot_quality=Quality.DELAYED,
                                 contracts=[], source="occ+vix")
        self.both = tradier.WithFallback(self.p, SimpleNamespace(fetch_snapshot=lambda *a: estimate, label="OCC"))

    def test_the_backup_stands_in_until_the_next_whole_answer(self):
        for what, spoil in ODD.items():
            with self.subTest(what):
                self.fresh()
                self.net.spoil = spoil
                with self.assertLogs(tradier.log, "ERROR") as said:
                    s = self.both.fetch_snapshot("NDX")
                self.assertEqual((s.source, self.both.last_label, len(said.output)), ("occ+vix", "OCC", 1))
                self.assertIn("Traceback", said.output[0])
                self.assertRegex(s.warnings[0], r"^Tradier unavailable \(its answer could not be used, \w+Error: .*\): the OCC estimate is used")
                self.assertLess(len(s.warnings[0]), 300)                        # however long the value is
                self.assertIn("could not be used", self.p.health_row()["error"])
                self.net.spoil = None
                self.assertEqual((self.both.fetch_snapshot("NDX").source, self.p.health_row()["error"]), ("tradier", None))

    def test_an_answer_without_a_price_or_a_call_and_a_put_brings_in_the_backup(self):
        capitals = lambda body: [o.update(option_type=o["option_type"].upper()) for o in body["options"]["option"]]
        for what, spoil, why in (("a price without end", ("/quotes", lambda body: body["quotes"]["quote"][0].update(last=float("inf"))), "no Tradier price for NDX"),
                                 ("a price of 400 digits", ("/quotes", lambda body: body["quotes"]["quote"][0].update(last=10 ** 400)), "no Tradier price for NDX"),
                                 ("kinds in other words", ("chains?", capitals), "Tradier returned no NDX options")):
            with self.subTest(what):
                self.fresh()
                self.net.spoil = spoil
                s = self.both.fetch_snapshot("NDX")
                self.assertEqual(s.source, "occ+vix")
                self.assertIn(f"Tradier unavailable ({why}", s.warnings[0])

    def test_a_contract_of_an_unknown_kind_is_left_out_alone(self):
        whole = self.both.fetch_snapshot("NDX")
        self.net.spoil = "chains?symbol=NDX", lambda body: body["options"]["option"].append(dict(body["options"]["option"][0], option_type="C", symbol="odd"))
        got = self.both.fetch_snapshot("NDX")
        self.assertEqual((got.source, [c.symbol for c in got.contracts]), ("tradier", [c.symbol for c in whole.contracts]))

    def test_a_previous_close_no_day_can_start_from_counts_as_none(self):
        for prev, want in ((25_900.0, 25_900.0), (21_000, 21_000.0), (32_500, 32_500.0), (None, None), (0, None), (-5, None), (259, None), (1e12, None),
                           (float("inf"), None), (10 ** 400, None), ("x", None)):
            with self.subTest(str(prev)[:9]):
                self.fresh()
                self.net.spoil = "/quotes", lambda body: body["quotes"]["quote"][0].update(prevclose=prev)
                s = self.both.fetch_snapshot("NDX")
                self.assertEqual((s.source, s.prev_close), ("tradier", want))

    def test_a_refused_key_says_so_in_tradiers_words_and_without_a_trace(self):
        self.net.fail = 401, '{"fault": {"faultstring": "Invalid Access Token"}}'
        with self.assertNoLogs(tradier.log):
            s = self.both.fetch_snapshot("NDX")
        self.assertIn("Tradier unavailable (HTTP 401: Tradier refused the key (Invalid Access Token)): ", s.warnings[0])
        self.assertTrue(self.p.refused)
        with self.assertRaises(AuthError):
            self.p.fetch_snapshot("NDX")

    def test_of_the_rate_limit_only_numbers_are_kept(self):
        said = {"X-Ratelimit-Allowed": "120", "x-ratelimit-available": "101", "X-Ratelimit-Used": "Bearer made-up", "X-Ratelimit-Expiry": ""}
        with tempfile.TemporaryDirectory() as tmp:
            p = provider(Fake())
            p.raw = tradier_raw.RawStore(Path(tmp))
            p._keep("/markets/quotes", {}, 200, said, b"{}")
            head, _ = tradier_raw.read(next(Path(tmp).rglob("*.gz")))
        self.assertEqual(head["ratelimit"], {"X-Ratelimit-Allowed": "120", "x-ratelimit-available": "101"})
        self.assertEqual(p.health_row()["ratelimit"], {"allowed": "120", "available": "101"})

    def test_open_interest_that_cannot_be_compared_with_occs_ends_nothing(self):
        line = "NDXP\tx\t2026\t12\t07\t{}\t000\tC P\t{}\t100\t0\n"
        could_not, none = "could not be compared with OCC's file, ", "no contract in both lists"      # a row no series can have is left out
        for what, row, why in (("no number", ("26000", "nan"), could_not), ("without end", ("26000", "inf"), none), ("a strike of 400 digits", ("7" * 400, "1"), none)):
            with self.subTest(what), tempfile.TemporaryDirectory() as tmp:
                f = Path(tmp) / "occ_NDX.txt"
                f.write_text(line.format(*row))
                at = (NOW - timedelta(hours=2)).timestamp()
                os.utime(f, (at, at))
                self.p.occ_cache = Path(tmp)
                self.assertEqual(self.both.fetch_snapshot("NDX").source, "tradier")
                v1 = self.p.checks["NDX"][0]
                self.assertEqual((v1["id"], v1["status"]), ("V1", "not comparable"))
                self.assertIn(why, v1["detail"])


if __name__ == "__main__":
    unittest.main()
