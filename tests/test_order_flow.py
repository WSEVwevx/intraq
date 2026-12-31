"""Who bought and who sold, minute by minute (gexpro/order_flow.py): the side of a call and of a put, whole minutes only, a day kept once, and the same
files counted by tools/verify_order_flow.py. All trades are made up."""
import gzip
import json
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from gexpro import order_flow as O
from tools import verify_order_flow as V

DAY = date(2026, 12, 8)
LO, CLOSE = O.hours(DAY)
OPEN = CLOSE - 390 * 60


def trade(t, symbol="QQQ261209C00500000", bid=1.0, ask=1.1, last=1.1, size=3, **more):
    return json.dumps({"type": "timesale", "symbol": symbol, "exch": "C", "bid": str(bid), "ask": str(ask), "last": str(last), "size": str(size), "date": str(int(t * 1000)),
                       "cancel": False, "correction": False, **more}, separators=(",", ":"))


def save(root, at, lines, path="/markets/events", under="NDX"):
    when = datetime.fromtimestamp(at, O.marketcal.NY)
    folder = Path(root) / "tradier_raw_stream" / under / f"{when:%Y%m%d}"
    folder.mkdir(parents=True, exist_ok=True)
    head = json.dumps({"fetched_at": datetime.fromtimestamp(at, timezone.utc).isoformat(), "path": path})
    (folder / f"{when:%H%M%S}_000001_1.gz").write_bytes(gzip.compress((head + "\n" + "\n".join(lines) + "\n").encode()))


class Sides(unittest.TestCase):
    def one(self, **k):
        got = O.defaultdict(lambda: [0, 0, 0])
        O.add(got, trade(OPEN + 61, **k), LO, CLOSE)
        return dict(got)

    def test_bought_and_sold_calls_and_puts(self):
        put = "QQQ261209P00500000"
        self.assertEqual(self.one(), {OPEN + 60: [3, 0, 0]})                          # a call bought
        self.assertEqual(self.one(last=1.0), {OPEN + 60: [0, 3, 0]})                  # a call sold
        self.assertEqual(self.one(symbol=put), {OPEN + 60: [0, 3, 0]})                # a put bought
        self.assertEqual(self.one(symbol=put, last=1.0), {OPEN + 60: [3, 0, 0]})      # a put sold
        self.assertEqual(self.one(last=1.05), {OPEN + 60: [0, 0, 3]})                 # at the middle: nobody can say

    def test_what_is_no_trade_of_the_day(self):
        self.assertEqual(self.one(cancel=True), {})
        self.assertEqual(self.one(type="trade"), {})
        got = {}
        O.add(got, trade(LO - 1), LO, CLOSE)
        O.add(got, trade(CLOSE), LO, CLOSE)
        self.assertEqual(got, {})

    def test_the_recount_reads_a_side_the_same_way(self):
        for symbol in ("QQQ261209C00500000", "SPXW261209P06000000"):
            for last in (0.9, 1.0, 1.04, 1.05, 1.06, 1.1, 1.3):
                mine = self.one(symbol=symbol, last=last)[OPEN + 60]
                self.assertEqual(mine.index(3), {1: 0, -1: 1, 0: 2}[V.direction(symbol, 1.0, 1.1, last)], (symbol, last))


class Days(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root, self.now = Path(t.name), OPEN + 200
        self.flow = O.OrderFlow(self.root, clock=lambda: self.now)

    def test_whole_minutes_only_and_each_file_once(self):
        save(self.root, OPEN + 70, [trade(OPEN + 5), trade(OPEN + 62)])
        self.assertEqual(self.flow.answer("NQ")[1]["why"], "being counted")
        self.flow.turn()
        self.assertEqual(self.flow.answer("NQ")[1]["minutes"], [[OPEN, 3, 0, 0]])     # the second minute still runs
        save(self.root, OPEN + 130, [trade(OPEN + 100, last=1.0)])
        self.flow.turn()
        self.flow.turn()
        self.assertEqual(self.flow.answer("NQ")[1]["minutes"], [[OPEN, 3, 0, 0], [OPEN + 60, 3, 3, 0]])

    def test_only_the_option_trades(self):
        save(self.root, OPEN + 130, ['{"received":1,"event":{}}'], path="/markets/events/shares")
        self.flow.turn()
        self.assertEqual(self.flow.answer("NQ")[1]["why"], "no option trades yet")

    def test_the_evening_before_is_the_days(self):
        save(self.root, LO + 4000, [trade(LO + 3700)])
        save(self.root, OPEN + 130, [trade(OPEN + 1)])
        self.flow.turn()
        self.assertEqual([r[0] for r in self.flow.answer("NQ")[1]["minutes"]], [LO + 3660, OPEN])

    def test_a_finished_day_is_kept_and_not_counted_again(self):
        save(self.root, OPEN + 130, [trade(OPEN + 1)])
        (self.root / "trade_stream.json").write_text(json.dumps({"days": {DAY.isoformat(): {"on": [["2026-12-08T14:00:00+00:00", "2026-12-08T21:00:00+00:00"]]}}}))
        self.now = CLOSE + O.AFTER_S + 86400
        self.flow.answer("NQ", DAY)
        self.flow.turn()
        first = self.flow.answer("NQ", DAY)[1]
        self.assertEqual((first["minutes"], first["on"], first["why"]), ([[OPEN, 3, 0, 0]], [[1796738400.0, 1796763600.0]], None))
        save(self.root, OPEN + 190, [trade(OPEN + 2)])
        again = O.OrderFlow(self.root, clock=lambda: self.now)
        self.assertEqual(again.answer("NQ", DAY)[1], first)                          # at once, before the loop's first turn
        again.turn()
        self.assertEqual(again.answer("NQ", DAY)[1], first)

    def test_a_broken_file_is_skipped(self):
        save(self.root, OPEN + 130, [trade(OPEN + 1)])
        f = next(self.root.rglob("*.gz"))
        f.with_name("093500_000001_1.gz").write_bytes(b"no gzip")
        with self.assertLogs("gexpro.order_flow", "WARNING"):
            self.flow.turn()
        self.assertEqual(self.flow.answer("NQ")[1]["minutes"], [[OPEN, 3, 0, 0]])

    def test_what_a_page_may_ask(self):
        self.assertEqual(self.flow.page({"market": ["YM"]})[0], 400)
        self.assertEqual(self.flow.page({"market": ["NQ"], "day": ["2026-12-06"]})[0], 400)       # a Sunday
        self.assertEqual(self.flow.page({"market": ["ES"], "day": ["2026-12-08"]})[0], 200)

    def test_nothing_goes_to_the_hosted_site(self):
        self.assertEqual(self.flow.build_static(self.root, self.root), {})


if __name__ == "__main__":
    unittest.main()
