"""moomoo's live line (gexsys/providers/moomoo_push.py) against a made-up server: made-up prices and sizes, nothing of a real answer."""
import json
import unittest

from gexsys.providers import moomoo_push as mp
from gexsys.providers.lse_stream import Closed
from gexsys.providers.moomoo import Refused, read_book

T = 1_767_628_800_000                    # a moment, in ms


def rows(first, step, sizes):
    return [{"price": round(first + step * i, 2), "volume": n, "order_count": 1} for i, n in enumerate(sizes)]


def push(symbol="QQQ", code="AAA", t=T, bids=(100, 200, 300, 400), asks=(150, 250, 350, 450), sent=None, mid=500.0, **more):
    d = {"data_time_ms": t, "bid_list": rows(mid - .01, -.01, bids), "ask_list": rows(mid + .01, .01, asks)}
    if code:
        for r in d["bid_list"] + d["ask_list"]:
            r["mpid"] = code
    return {"timestamp": sent or t + 5, "type": "ORDER_BOOK", "symbol": f"US.{symbol}", "data": dict(d, **more)}


def asked(**books):
    """An answer asked for: {exchange as moomoo names it: a push message}."""
    return [{"code": "US.QQQ", "books": [mp.as_asked(m, x) for x, m in books.items()]}]


class Server:
    """What the line talks to: `script` answers each frame that it sends, `then` are the messages after the subscription."""

    def __init__(self, then=(), script=None):
        self.then, self.sent, self.queue, self.received, self.closed, self.pings = list(then), [], [], 0, False, 0
        self.script = script or {"auth": {"id": "auth", "session_id": "1", "server_time": 1}, "refresh": {"id": "refresh", "session_id": "1"},
                                 "subscribe": {"ret_code": 0, "ret_msg": "success", "data": {"id": "books"}}}
        self.sock = self

    def settimeout(self, s):
        pass

    def send(self, text):
        m = json.loads(text)
        self.sent.append(m)
        self.queue.append(self.script[m["action"]])
        if m["action"] == "subscribe":
            self.queue += self.then

    def _send(self, op, data):
        self.pings += op == 0x9

    def recv(self):
        if not self.queue:
            return None
        x = self.queue.pop(0)
        if isinstance(x, Exception):
            raise x
        self.received += 100
        return json.dumps(x)

    def close(self):
        self.closed = True


class LineTest(unittest.TestCase):
    def line(self, server, **more):
        self.now = 1000.0
        self.tokens = []

        def token(new=False):
            self.tokens.append(new)
            return "made-up"
        ln = mp.Line(token, ("QQQ", "SPY"), clock=lambda: self.now, connect=lambda url: server, **more)
        return ln

    def open(self, *messages):
        """A line with these messages heard, as it stands while it is open."""
        ln = self.line(Server())
        ln.since = self.now
        for m in messages:
            ln.hear(m)
        return ln

    def test_signs_in_subscribes_order_books_only_and_closes(self):
        s = Server(then=[push()])
        left = iter([True, True, True, False])
        ln = self.line(s, wanted=lambda: next(left))
        ln._turn()
        self.assertEqual([m["action"] for m in s.sent], ["auth", "subscribe"])
        self.assertEqual(s.sent[0]["data"], {"auth_type": "oauth2", "authorization": "Bearer made-up"})
        self.assertEqual({k: v for k, v in s.sent[1].items() if k != "id"}, {"action": "subscribe", "order_book": ["US.QQQ", "US.SPY"]})
        self.assertTrue(s.closed)
        self.assertIsNone(ln.since)
        self.assertIsNone(ln.answer("QQQ"))

    def test_the_token_is_told_again_and_life_is_asked_for(self):
        s = Server()
        ln = self.line(s)
        n = iter(range(30))

        def wanted():
            self.now += 20
            s.received += 1
            return next(n) < 29
        ln.wanted = wanted
        ln._turn()
        self.assertGreaterEqual(sum(m["action"] == "refresh" for m in s.sent), 1)       # 580 s: well inside moomoo's 10 minutes
        self.assertGreaterEqual(s.pings, 10)

    def test_a_dead_line_is_given_up(self):
        s = Server()
        ln = self.line(s)

        def wanted():
            self.now += 20
            return True
        ln.wanted = wanted
        with self.assertRaises(Closed):
            ln._turn()
        self.assertTrue(s.closed)

    def test_refusals(self):
        for code, new, wait in ((4002, True, False), (4003, False, True)):
            s = Server(script={"auth": {"id": "auth", "code": code, "msg": "made-up"}})
            ln = self.line(s)
            waits = []
            ln._stop.wait = lambda w: (waits.append(w), ln._stop.set())
            ln.run()
            self.assertIn(str(code), ln.why)
            self.assertEqual(ln._new_token, new)
            self.assertEqual(waits[0] >= 600, wait)
        s = Server(script={"auth": {"session_id": "1"}, "subscribe": {"ret_code": -12, "error": {"code": "sub_quota_exceeded"}}})
        ln = self.line(s)
        waits = []
        ln._stop.wait = lambda w: (waits.append(w), ln._stop.set())
        ln.run()
        self.assertIn("sub_quota_exceeded", ln.why)
        self.assertEqual(waits, [600])

    def test_no_login_is_no_crash(self):
        ln = self.line(Server())
        ln.token = lambda new=False: (_ for _ in ()).throw(Refused("not connected"))
        ln.connect = lambda url: self.fail("a line without a login")
        ln._stop.wait = lambda w: ln._stop.set()
        ln.run()
        self.assertEqual(ln.why, "not connected")

    def test_nothing_is_used_before_the_check(self):
        ln = self.open(push(code="AAA"), push(code="BBB", bids=(10, 20, 30, 40), asks=(50, 60, 70, 80)))
        self.assertIsNone(ln.answer("QQQ"))

    def test_the_check_learns_whose_book_is_whose(self):
        a, b = push(code="AAA"), push(code="BBB", bids=(10, 20, 30, 40), asks=(50, 60, 70, 80), sent=T + 90)
        ln = self.open(a, b)
        self.assertTrue(ln.check("QQQ", asked(NASDAQ=b, ARCA=a)))
        got = read_book(ln.answer("QQQ"))
        self.assertEqual(got["Nasdaq"]["bids"], read_book(asked(NASDAQ=b))["Nasdaq"]["bids"])
        self.assertEqual(got["NYSE Arca"]["asks"], read_book(asked(ARCA=a))["NYSE Arca"]["asks"])
        self.assertEqual({x["sent"] for x in got.values()}, {(T + 90) / 1000})      # what came last says that all of it still stands
        self.assertEqual(ln.state()["whose"], {"QQQ": {"Nasdaq": "BBB", "NYSE Arca": "AAA"}})
        self.assertIsNone(ln.answer("SPY"))

    def test_the_moment_of_the_answer_counts_not_the_newest(self):
        a = push(code="AAA")
        later = push(code="AAA", t=T + 1500, bids=(1, 2, 3, 4), asks=(5, 6, 7, 8))
        ln = self.open(a, later)
        self.assertTrue(ln.check("QQQ", asked(NASDAQ=a)))
        self.assertEqual(read_book(ln.answer("QQQ"))["Nasdaq"]["t"], (T + 1500) / 1000)

    def test_parts_of_a_book_are_never_taken_for_the_book(self):
        whole = push(code="AAA", bids=(100, 200, 300, 400, 500, 600), asks=(100, 200, 300, 400, 500, 600))
        part = push(code="AAA", bids=(100, 999), asks=(100, 999))
        ln = self.open(part)
        self.assertFalse(ln.check("QQQ", asked(NASDAQ=whole)))
        self.assertIsNone(ln.answer("QQQ"))

    def test_a_line_that_no_longer_fits_is_not_used(self):
        a = push(code="AAA")
        ln = self.open(a)
        self.assertTrue(ln.check("QQQ", asked(NASDAQ=a)))
        self.assertFalse(ln.check("QQQ", asked(NASDAQ=push(bids=(7, 7, 7, 7), asks=(7, 7, 7, 7)))))
        self.assertIsNone(ln.answer("QQQ"))

    def test_without_a_book_of_the_same_moment_nothing_is_decided(self):
        a = push(code="AAA")
        ln = self.open(a)
        far = push(code="AAA", t=T + 60_000)
        self.assertFalse(ln.check("QQQ", asked(NASDAQ=far)))
        self.assertTrue(ln.check("QQQ", asked(NASDAQ=a)))
        near = push(code="AAA", t=T - 9000, sent=T + 900)             # another moment of the book, yet the line is not behind
        self.assertTrue(ln.check("QQQ", asked(NASDAQ=near)))
        self.assertIsNotNone(ln.answer("QQQ"))

    def test_a_line_that_is_behind_is_not_used(self):
        a = push(code="AAA")
        ln = self.open(a)
        self.assertTrue(ln.check("QQQ", asked(NASDAQ=a)))
        self.assertFalse(ln.check("QQQ", asked(NASDAQ=push(code="AAA", t=T + 90_000))))
        self.assertIsNone(ln.answer("QQQ"))

    def test_messages_that_come_late_are_not_taken_for_now_but_a_clock_set_anew_is_forgiven(self):
        self_t = lambda k: push(code="AAA", t=T + k * 1000)
        ln = self.line(Server())
        ln.since = self.now = T / 1000 + 4                             # this PC runs 4 s ahead
        ln.hear(self_t(0))
        self.assertTrue(ln.check("QQQ", asked(NASDAQ=self_t(0))))
        self.now += 100                                                # asleep: then what had piled up
        ln.hear(self_t(1))
        self.assertIsNone(ln.answer("QQQ"))
        self.assertEqual(ln.state()["kinds"]["QQQ came late"], 1)
        ln.hear(self_t(100))
        self.assertIsNotNone(ln.answer("QQQ"))
        for k in range(101, 221):                                      # the clock is set 5 s ahead
            self.now = T / 1000 + 9 + k
            ln.hear(self_t(k))
        self.assertIsNotNone(ln.answer("QQQ"))

    def test_the_log_says_why_the_line_is_not_believed_and_no_price(self):
        ln = self.open(push(code=None))
        with self.assertLogs("gexsys.moomoo_push", "WARNING") as got:              # the app's log keeps nothing below
            ln.since = self.now - 21
            ln.check("QQQ", asked(NASDAQ=push(code="AAA", bids=(7, 8, 9))))
            ln.check("QQQ", asked(NASDAQ=push(code="AAA")))                # not again within the half hour
        text = " ".join(got.output)
        self.assertEqual(len(got.output), 2)
        self.assertIn("no name", text)
        self.assertIn("bid_list: [4 of {", text)
        self.assertNotRegex(text, r"\b50\d\b|\d{3}\.\d\d")

    def test_trust_ends_and_a_ban_outlasts_a_good_check(self):
        a = push(code="AAA")
        ln = self.open(a)
        ln.check("QQQ", asked(NASDAQ=a))
        self.now += mp.TRUST_S + 1
        a = push(code="AAA", t=T + 661_000)
        ln.hear(a)
        self.assertIsNone(ln.answer("QQQ"))
        ln.check("QQQ", asked(NASDAQ=a))
        self.assertIsNotNone(ln.answer("QQQ"))
        ln.drop("QQQ", ban=True)
        ln.check("QQQ", asked(NASDAQ=a))
        self.assertIsNone(ln.answer("QQQ"))
        self.now += mp.BAN_S + 1
        a = push(code="AAA", t=T + 962_000)
        ln.hear(a)
        ln.check("QQQ", asked(NASDAQ=a))
        self.assertIsNotNone(ln.answer("QQQ"))

    def test_a_part_after_a_whole_book_is_not_the_book(self):
        whole = push(code="AAA", bids=(1, 2, 3, 4, 5, 6), asks=(1, 2, 3, 4, 5, 6))
        ln = self.open(whole)
        self.assertTrue(ln.check("QQQ", asked(NASDAQ=whole)))
        ln.hear(push(code="AAA", bids=(1, 2), asks=(1, 2)))
        self.assertIsNone(ln.answer("QQQ"))

    def test_a_line_that_is_deeper_than_an_answer_is_believed(self):
        """The first real minutes, 30 Dec 2026: 60 prices a side over the line, some 35 in an answer; it was refused as not alike in length."""
        deep = [(i * 7) % 900 + 100 for i in range(60)]
        ln = self.open(push(code="NSDQ", bids=deep, asks=deep), push(code="ARCA", bids=deep[::-1], asks=deep[::-1]))
        self.assertTrue(ln.check("QQQ", asked(NASDAQ=push(bids=deep[:35], asks=deep[:35]), ARCA=push(bids=deep[::-1][:35], asks=deep[::-1][:35]))))
        self.assertEqual([len(b["bid_list"]) for b in ln.answer("QQQ")[0]["books"]], [60, 60])
        ln.hear(push(code="NSDQ", bids=deep[:20], asks=deep[:20]))      # a third of what it had been: no whole book
        self.assertIsNone(ln.answer("QQQ"))

    def test_in_a_fast_minute_half_the_prices_do_if_the_other_exchange_has_none_of_them(self):
        """At the open of 30 Dec 2026 orders changed between an answer and the line: well over half alike, and the line was refused for minutes."""
        a, b = push(code="NSDQ"), push(code="ARCA", bids=(5, 6, 7, 8), asks=(8, 7, 6, 5))
        moved = push(bids=(100, 200, 301, 401), asks=(150, 250, 351, 451))
        self.assertTrue(self.open(a, b).check("QQQ", asked(NASDAQ=moved, ARCA=b)))
        near = push(code="ARCA", bids=(100, 6, 7, 8), asks=(150, 7, 6, 5))      # a quarter of them stand there too: whose is it?
        self.assertFalse(self.open(a, near).check("QQQ", asked(NASDAQ=moved, ARCA=near)))

    def test_a_book_that_names_its_market_makers_is_nasdaqs(self):
        a, b = push(code="NSDQ"), push(code="ARCA", bids=(5, 6, 7, 8), asks=(8, 7, 6, 5))
        a["data"]["bid_list"][1]["mpid"] = "MAKE"
        self.assertEqual((mp.label(a), mp.label(b)), ("NSDQ", "ARCA"))
        ln = self.open(a, b)
        self.assertTrue(ln.check("QQQ", asked(NASDAQ=a, ARCA=b)))
        a["data"]["ask_list"][0]["mpid"] = "ARCA"
        self.assertEqual(mp.label(a), "SEVERAL")

    def test_a_name_that_says_nothing_is_never_believed(self):
        for code in (None, "SEVERAL"):
            a = push(code=code)
            ln = self.open(a)
            self.assertFalse(ln.check("QQQ", asked(NASDAQ=a)))

    def test_one_symbol_left_out_does_not_cost_the_other(self):
        s = Server(then=[push()], script={"auth": {"session_id": "1"}, "subscribe": {"ret_code": 0, "skipped": [{"code": "US.SPY", "reason": "unsupported"}]}})
        left = iter([True, True, False])
        ln = self.line(s, wanted=lambda: next(left))
        ln._turn()                                                     # no Wait
        self.assertEqual(s.queue, [])

    def test_a_new_token_is_not_asked_for_over_and_over(self):
        s = Server(script={"auth": {"id": "auth", "code": 4002, "msg": "made-up"}})
        ln = self.line(s)
        end = self.now + 6 * 3600

        def wait(w):
            self.now += w
            if self.now > end:
                ln._stop.set()
        ln._stop.wait = wait
        ln.run()
        self.assertLessEqual(sum(self.tokens), 37)                     # one in ten minutes
        self.assertGreater(sum(self.tokens), 5)

    def test_a_renewal_that_fails_once_does_not_close_the_line(self):
        for how in ("no token", 5003):
            s = Server()
            ln = self.line(s)
            n, real, fail = iter(range(40)), ln.token, [True]

            def token(new=False):
                if self.now > 1100 and fail and how == "no token":
                    fail.clear()
                    raise mp.Wait("made-up", 10)
                return real(new)
            ln.token = token
            if how == 5003:
                s.script["refresh"] = {"id": "refresh", "code": 5003}

            def wanted():
                self.now += 20
                s.received += 1
                if self.now > 1330:
                    s.script["refresh"] = {"id": "refresh", "session_id": "1"}
                return next(n) < 39
            ln.wanted = wanted
            ln._turn()
            self.assertGreaterEqual(sum(m["action"] == "refresh" for m in s.sent), 2, how)

    def test_one_code_for_both_exchanges_is_no_answer(self):
        a, b = push(code="AAA"), push(code="AAA", bids=(10, 20, 30, 40), asks=(50, 60, 70, 80))
        ln = self.open(a, b)
        self.assertFalse(ln.check("QQQ", asked(NASDAQ=a, ARCA=b)))
        self.assertIsNone(ln.answer("QQQ"))

    def test_a_book_that_stopped_coming_is_asked_for_instead(self):
        a, b = push(code="AAA"), push(code="BBB", bids=(10, 20, 30, 40), asks=(50, 60, 70, 80))
        ln = self.open(a, b)
        ln.check("QQQ", asked(NASDAQ=a, ARCA=b))
        self.now += mp.LIVE_S - 1
        ln.hear(push(code="AAA", t=T + 9000))
        self.assertIsNotNone(ln.answer("QQQ"))
        self.now += 2
        self.assertIsNone(ln.answer("QQQ"))

    def test_only_the_best_price_is_no_book(self):
        ln = self.open(push(bids=(5,), asks=(6,)), {"type": "MARKET_STATE", "data": {}}, {"type": "ORDER_BOOK", "symbol": "US.QQQ", "data": None})
        self.assertFalse(ln.check("QQQ", asked(NASDAQ=push())))
        self.assertEqual(ln.state()["kinds"], {"QQQ best price only": 2, "MARKET_STATE": 1})

    def test_the_name_of_an_exchange(self):
        self.assertEqual(mp.label(push(code="abc")), "ABC")
        self.assertEqual(mp.label(push(code=None)), "")
        self.assertEqual(mp.label(push(code="abc", exchange="ARCA")), "ARCA")
        m = push(code="abc")
        m["data"]["bid_list"][0]["mpid"] = "x"
        self.assertEqual(mp.label(m), "NSDQ")                          # market makers: only Nasdaq names them

    def test_the_state_holds_no_price(self):
        ln = self.open(push())
        ln.check("QQQ", asked(NASDAQ=push()))
        self.assertNotIn("500", json.dumps(ln.state()))


if __name__ == "__main__":
    unittest.main()
