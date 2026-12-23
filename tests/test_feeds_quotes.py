"""Ticker quotes: parsing, the change from the previous close, caching, and a failed symbol kept as stale."""
import io
import json
import unittest

from feeds.quotes import SYMBOLS, Quotes, by_days, parse


def body(price, prev, t=1792792800):
    return json.dumps({"chart": {"result": [{"meta": {"regularMarketPrice": price, "chartPreviousClose": prev,
                                                     "regularMarketTime": t}}]}}).encode()


NIGHT = 1797975415                       # Tue 22 Dec 2026 4:36:55 PM ET, SPX's own time that evening
OPENS = [1797604200, 1797863400, 1797949800]        # the daily bars of Fri 18, Mon 21 and Tue 22 Dec (9:30 AM ET)


def days(price, closes, t=NIGHT, stuck=7301.33, off=-18000):
    """A 5-day answer; chartPreviousClose is the close before the whole range, or a stale one."""
    return json.dumps({"chart": {"result": [{"meta": {"regularMarketPrice": price, "chartPreviousClose": stuck, "gmtoffset": off,
                                                     "regularMarketTime": t}, "timestamp": OPENS,
                                             "indicators": {"quote": [{"close": closes}]}}]}}).encode()


class FakeOpener:
    def __init__(self, table):
        self.table, self.calls = table, 0

    def __call__(self, req, timeout=None):
        self.calls += 1
        sym = req.full_url.split("/chart/")[1].split("?")[0]
        v = self.table.get(sym)
        if v is None:
            raise OSError("down")
        return io.BytesIO(v)


class TestQuotes(unittest.TestCase):
    def test_parse(self):
        q = parse(body(7623.68, 7663.43))
        self.assertAlmostEqual(q["change"], -39.75, places=2)
        self.assertAlmostEqual(q["pct"], -0.5187, places=3)
        self.assertIsNone(parse(b'{"chart": {"result": []}}'))
        self.assertIsNone(parse(body(0, 1)))

    def test_the_previous_close_is_the_day_before_the_price(self):
        # 22 Dec 2026: Yahoo's own field still held Friday's 7,301.33 and the tape said +0.23%; the day's bar was not in yet
        q = parse(days(7318.07, [7301.33, 7349.16, None]), days=True)
        self.assertEqual(q["prev"], 7349.16)
        self.assertAlmostEqual(q["pct"], -0.4231, places=3)
        self.assertEqual(parse(days(7318.07, [7301.33, 7349.16, 7318.07]), days=True)["prev"], 7349.16)
        # before the open the newest price is still Monday's: its change is Monday's
        self.assertEqual(parse(days(7349.16, [7301.33, 7349.16, None], t=OPENS[1] + 23400), days=True)["prev"], 7301.33)

    def test_a_missing_close_gives_no_change_never_an_older_days(self):
        q = parse(days(7318.07, [7301.33, None, None]), days=True)
        self.assertEqual((q["price"], q["prev"], q["change"], q["pct"]), (7318.07, None, None, None))

    def test_only_what_closes_once_a_day_is_asked_by_days(self):
        self.assertEqual([s[0] for s in SYMBOLS if not by_days(s[1])], ["ES", "NQ", "DXY", "Gold", "OIL", "BTC", "ETH", "SOL"])

    def test_cache_and_stale(self):
        now = [1000.0]
        op = FakeOpener({"%5EGSPC": days(100, [98, 99, 100]), "BTC-USD": body(50000, 51000)})
        syms = [("SPX", "^GSPC", 2, "index"), ("BTC", "BTC-USD", 0, "crypto")]
        q = Quotes(ttl_s=60, opener=op, clock=lambda: now[0], symbols=syms)
        a = q.get()
        self.assertEqual([x["label"] for x in a["quotes"]], ["SPX", "BTC"])
        q.get()
        self.assertEqual(op.calls, 2)                                   # cached within the ttl
        now[0] += 61
        op.table.pop("BTC-USD")                                         # BTC fails on the next refresh
        b = {x["label"]: x for x in q.get()["quotes"]}
        self.assertFalse(b["SPX"]["stale"])
        self.assertTrue(b["BTC"]["stale"])                              # last good price kept, marked stale
        self.assertEqual(b["BTC"]["price"], 50000)


if __name__ == "__main__":
    unittest.main()
