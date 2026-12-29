"""gexpro/holders.py: which fund a heavy line is named after. Made-up contracts and lists."""
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from feeds import holdings
from gexpro import health, holders as H
from gexsys import marketcal
from tests.test_holdings import globalx, neos

D = date(2026, 12, 29)                                       # a Tuesday; Friday 25 Dec was Christmas
TOP = ["XYZ", "2027-01-15T14:30:00+00:00", 125.0, 1000, 40, .9]


def lists(n=-800, fund="QYLD", day="2026-12-28", option=("XYZ", "2027-01-15", "C", 125.0)):
    return {fund: {"day": day, "options": [["ABC", "2027-01-15", "C", 125.0, -900], [*option, n]]}}


class TheRule(unittest.TestCase):
    def test_a_fund_that_sold_most_of_the_contract(self):
        self.assertEqual(H.named(TOP, "call", lists(), D), {"fund": "QYLD", "by": "Global X", "did": "sold", "n": 800, "open": 1000, "part": .72, "list": "2026-12-28", "fits": True, "back": True})

    def test_each_condition_alone_takes_the_name_away(self):
        ok = lambda top=TOP, side="call", **x: H.named(top, side, lists(**x), D) is not None
        self.assertEqual([ok(n=n) for n in (-499, -500, -1000, -1001, 0)], [False, True, True, False, False])                    # half of what is open, and no more than all
        self.assertEqual([ok(top=[*TOP[:5], p]) for p in (.4999, .5)], [False, True])                                               # half of the line
        self.assertEqual([ok(day=f"2026-12-{d}") for d in (23, 24, 28, 29, 30, 31)], [False, True, True, True, True, False])        # two trading days old, or for the next one
        self.assertIsNotNone(H.named(TOP, "call", lists(day="2027-01-04"), date(2026, 12, 31)))                                     # shown over the weekend of New Year: Monday's list
        for other in (("XYZW", "2027-01-15", "C", 125.0), ("XYZ", "2027-01-14", "C", 125.0), ("XYZ", "2027-01-15", "P", 125.0), ("XYZ", "2027-01-15", "C", 130.0)):
            self.assertFalse(ok(option=other), other)
        self.assertFalse(ok(side="put"))                                                                                            # the line is one of puts

    def test_against_the_model_is_said(self):
        put = ("XYZ", "2027-01-15", "P", 125.0)
        got = [H.named(top, side, lists(n, option=o), D) for top, side, n, o in (
            (TOP, "call", -800, ("XYZ", "2027-01-15", "C", 125.0)), (TOP, "call", 800, ("XYZ", "2027-01-15", "C", 125.0)),
            ([*TOP[:3], 10, 1000, .8], "put", 800, put), ([*TOP[:3], 10, 1000, .8], "put", -800, put))]
        self.assertEqual([(x["did"], x["fits"], x["back"]) for x in got], [("sold", True, True), ("bought", False, False), ("bought", True, False), ("sold", False, False)])

    def test_rows_of_one_option_belong_together_and_the_larger_holder_is_named(self):
        two = lists(-300)
        two["QYLD"]["options"].append(two["QYLD"]["options"][1])
        self.assertEqual(H.named(TOP, "call", two, D)["n"], 600)
        self.assertEqual(H.named(TOP, "call", {**two, **lists(-500, "QQQI")}, D)["fund"], "QYLD")
        self.assertEqual((H.named(TOP, "call", {**two, **lists(-700, "QQQI")}, D) or {})["back"], False)                              # only one fund's own rule says so

    def test_the_day_whose_lists_are_out(self):
        at = lambda *a: H.day_out(datetime(*a, tzinfo=marketcal.NY).timestamp()).isoformat()
        self.assertEqual([at(2026, 12, 29, 5, 59), at(2026, 12, 29, 6), at(2026, 12, 29, 23)], ["2026-12-24", "2026-12-28", "2026-12-28"])
        self.assertEqual([at(2026, 12, 25, 7), at(2026, 12, 27, 12), at(2026, 12, 28, 6)], ["2026-12-24"] * 3)                       # one read for the days off


class InTheApp(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.now, self.says = datetime(2026, 12, 29, 8, tzinfo=marketcal.NY), lambda fund, by: neos(fund, "12/28/2026") if by == "NEOS" else globalx("12/28/2026", fund=fund)
        self.x = H.Holders(Path(d.name), lambda: self.now.timestamp(), self.open)
        self.x.lists.wait = lambda s: None

    def open(self, req, timeout):
        import io
        url = req.full_url
        fund = url.split("ticker=")[1] if "ticker=" in url else url.split("/")[-1][:4].upper()
        return io.BytesIO(self.says(fund, holdings.FUNDS[fund]))

    def rows(self):
        return [(r["name"], health.status(r, self.now), r["note"]) for r in self.x.sources()]

    def test_its_health_rows(self):
        first = "not read yet: INTRAQ asks a minute after its start, then every trading day after 6 AM ET"
        self.assertEqual(self.rows(), [("Fund lists (NEOS)", "waiting", first), ("Fund lists (Global X)", "waiting", first)])
        self.x.lists.refresh()
        self.assertEqual([r[1:] for r in self.rows()], [("ok", None)] * 2)
        self.assertIn("lists of Dec 28; read once a trading day", self.x.sources()[0]["detail"])
        self.now, self.says = datetime(2026, 12, 30, 8, tzinfo=marketcal.NY), lambda fund, by: neos(fund, "12/28/2026") if fund in ("QQQI", "SPYI") else b"a page"
        self.x.lists.refresh()
        (_, a, note), (_, b, _) = self.rows()
        self.assertEqual((a, b), ("partial", "failing"))
        self.assertRegex(note, "^QQQH: what came is no list.*; CSHI: ")
        self.now = datetime(2027, 1, 4, 8, tzinfo=marketcal.NY)
        self.assertIn("QQQI's newest list is from Dec 28: too old to name anybody", self.rows()[0][2])

    def test_the_line_is_asked_for_by_its_largest_contract(self):
        self.x.lists.lists = lists()
        self.assertEqual(self.x.of(TOP, "call", D)["fund"], "QYLD")
        self.assertEqual((self.x.routes(), self.x.build_static(None, None)), ({}, {}))


if __name__ == "__main__":
    unittest.main()
