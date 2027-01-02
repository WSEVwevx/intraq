"""Level 2 (gexsys/providers/moomoo.py, gexpro/order_book.py, dashboard/js/order-book.js) against a server of its own with made-up prices.

The server here answers as moomoo's documents say; the first answers with a login (30 Dec 2026) look the same."""
import base64
import hashlib
import json
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import unittest.mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

from gexpro.order_book import HOLD_S, MOST, PACE_S, SHUT, SLOWEST_S, USELESS_S, OrderBook, merged
from gexpro.server import ExclusiveHTTPServer, make_handler
from gexsys.providers import moomoo
from gexsys.providers.moomoo import FILE, Moomoo, only_quotes, read_book
from tools import verify_order_book

ROOT = Path(__file__).resolve().parents[1]
NOW = 1_800_000_000.0
READ = "quote:read accid:*"


def venue(name, bid, ask, n=60, size=100, t=NOW, step=0.01):
    """An exchange's answer: n prices a side, a cent apart, `size` shares at each."""
    side = lambda p, d: [{"price": f"{p + d * i * step:.3f}", "volume": str(size), "order_count": 1} for i in range(n)]
    return {"exchange": name, "bid_flag": True, "ask_flag": True, "order_volume_precision": 0, "exchange_data_time_ms": int(t * 1000),
            "bid_list": side(bid, -1), "ask_list": side(ask, 1)}


class Fake:
    """moomoo's Web API as its documents show it."""

    def __init__(self):
        self.asked, self.scope, self.expires, self.book, self.refuse, self.dead, self.n = [], READ, 7200, [venue("NASDAQ", 500, 500.01)], None, set(), 0
        fake = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def answer(self, code, body, head=()):
                b = json.dumps(body).encode()
                self.send_response(code)
                for k, v in (("Content-Type", "application/json"), ("Content-Length", str(len(b))), *head):
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                self.do_POST()

            def do_POST(self):
                got = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
                form = {k: v[0] for k, v in parse_qs(got).items()} if "urlencoded" in (self.headers.get("Content-Type") or "") else json.loads(got or "{}")
                fake.asked.append((self.path, form, dict(self.headers)))
                if self.path == moomoo.REGISTER:
                    return self.answer(201, {"client_id": "made-up-client", "pkce_required": True})
                if self.path == moomoo.TOKEN:
                    if form["grant_type"] == "authorization_code":
                        fake.verifier = form["code_verifier"]
                        if form["code"] != "good":
                            return self.answer(400, {"error": "invalid_grant"})
                    elif form["refresh_token"] in fake.dead:
                        return self.answer(400, {"error": "invalid_grant"})
                    fake.n += 1
                    return self.answer(200, {"access_token": f"t{fake.n}", "refresh_token": "r1", "expires_in": fake.expires, "scope": fake.scope})
                if self.headers.get("Authorization") != f"Bearer t{fake.n}":
                    return self.answer(401, {"code": -12006})
                if fake.refuse and self.path == moomoo.BOOK:
                    return self.answer(*fake.refuse)
                if self.path == moomoo.RIGHTS:
                    return self.answer(200, {"ret_code": 0, "data": {"open_api_granted": True, "us_lv2_books": {"nasdaq_totalview": True, "arca": False}}})
                self.answer(200, {"ret_code": 0, "data": [{"code": form["code"], "books": fake.book}]})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        self.host = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def paths(self):
        return [p for p, *_ in self.asked]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Case(unittest.TestCase):
    def setUp(self):
        self.fake, self.home, self.t, self.fut = Fake(), Path(tempfile.mkdtemp()), NOW, 25_000.0
        self.api = Moomoo(self.home, self.fake.host, lambda: self.t)
        self.part = OrderBook(lambda m: self.fut, self.api, lambda: self.t, line=Shut())

    def tearDown(self):
        self.api._hang_up()
        self.fake.close()
        shutil.rmtree(self.home)

    def sign_in(self, code="good"):
        url = self.part.connect({"port": ["8765"]})[1]["url"]
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        return q, self.part.signed_in({"state": [q["state"]], "code": [code]})


class SignIn(Case):
    def test_the_whole_way(self):
        self.assertEqual(self.part.page({"market": ["NQ"]}), (200, {"on": False, "since": None, "ended": None, "why": None}))
        self.assertEqual(self.fake.asked, [])                      # nothing is asked before the owner presses Connect
        q, (code, said) = self.sign_in()
        self.assertEqual((code, said[:10]), (200, "Connected."))
        self.assertEqual(q["redirect_uri"], "http://localhost:8765/api/order-book/signed-in")
        self.assertEqual((q["code_challenge_method"], q["response_type"], q["client_id"]), ("S256", "code", "made-up-client"))
        self.assertEqual(q["code_challenge"], base64.urlsafe_b64encode(hashlib.sha256(self.fake.verifier.encode()).digest()).decode().rstrip("="))
        kept = json.loads((self.home / FILE).read_text())
        self.assertEqual((kept["renew"], "t1" in json.dumps(kept)), ("r1", False))      # the token for asking is never written down
        self.assertTrue(self.part.page({})[1]["on"])
        self.assertNotIn("r1", json.dumps(self.part.page({"market": ["NQ"]})[1]) + json.dumps(self.part.sources()))
        self.part.connect({"port": ["8765"]})
        self.assertEqual(self.fake.paths().count(moomoo.REGISTER), 1)      # made known once
        self.assertEqual(self.part.off({})[1]["on"], False)
        self.assertFalse((self.home / FILE).exists())

    def test_what_is_sent_names_neither_the_owner_nor_the_project(self):
        self.sign_in()
        self.part.page({"market": ["NQ"]})
        sent = json.dumps(self.fake.asked).lower()
        for word in ("intraq", "gexpro", "gexsys", "wsev", "@", Path.home().name.lower()):
            self.assertNotIn(word, sent)

    def test_a_sign_in_from_elsewhere_changes_nothing_and_the_right_one_counts_once(self):
        self.assertEqual(self.part.signed_in({"state": ["x"], "code": ["good"]})[0], 400)
        q = {k: v[0] for k, v in parse_qs(urlsplit(self.api.start("http://localhost:1/x")).query).items()}
        for state in (["other"], [""], [], [q["state"][:-1]], [q["state"] + "x"]):
            self.assertEqual(self.part.signed_in({"state": state, "code": ["good"]})[0], 400)
            self.assertFalse(self.api.connected())
        self.assertEqual(self.part.signed_in({"state": [q["state"]], "code": ["good"]})[0], 200)      # the one on its way still counts
        self.assertEqual(self.part.signed_in({"state": [q["state"]], "code": ["good"]})[0], 400)      # once
        self.assertTrue(self.api.connected())

    def test_an_old_sign_in_and_a_refused_one(self):
        q = {k: v[0] for k, v in parse_qs(urlsplit(self.api.start("http://localhost:1/x")).query).items()}
        self.t += moomoo.SIGN_IN_S + 1
        self.assertEqual(self.part.signed_in({"state": [q["state"]], "code": ["good"]})[0], 400)
        self.assertEqual(self.sign_in("bad")[1][0], 400)
        self.assertEqual(self.part.signed_in({"error": ["access_denied"]}), (400, "Not connected: moomoo's page was left without allowing it."))
        self.assertFalse(self.api.connected())

    def test_a_sign_in_that_could_trade_is_thrown_away(self):
        for scope in ("quote:read trade:read accid:*", "quote:read,trade:write", "trade:read", "accid:*", "", "quote:read trade", "quote:read TRADE:WRITE", "quote:read Trade:read",
                      "quote:read trade.write", "quote:read|trade:write", "quote:read+trade:read", "['quote:read', 'trade']", "quote:read accid:*;orders", "quote:read *"):
            self.fake.scope = scope
            self.assertEqual(self.sign_in()[1][0], 400, scope)
            self.assertFalse(self.api.connected())
            self.assertIsNone(self.api._token)
        for scope in ("quote:read", "quote:read quote:write accid:*", "['quote:read']", "quote:read,accid:12-ab offline_access"):
            only_quotes(scope, every_word=True)
            only_quotes(scope)

    def test_while_a_login_is_renewed_only_a_known_right_to_more_ends_it(self):
        self.sign_in()
        for scope, on in (("quote:read something", True), ("quote:read trade:read", False)):
            self.fake.scope = scope
            self.t += 7200
            self.part.page({"market": ["NQ"]})
            self.assertEqual(self.api.connected(), on, scope)

    def test_no_other_address_is_ever_asked(self):
        for path in ("/api/v1.0/trade/place-order", "/api/v1.0/accounts", "/", moomoo.BOOK + "/../accounts"):
            with self.assertRaises(ValueError):
                self.api._ask(path)
        self.assertFalse([p for p in moomoo.PATHS if "trade" in p or "order/" in p or "account" in p])

    def test_the_token_is_renewed_before_it_ends_and_when_it_is_refused(self):
        self.sign_in()
        self.api.book("QQQ")
        self.t += 7200 - moomoo.EARLY_S + 1
        self.api.book("QQQ")
        self.assertEqual(self.fake.n, 2)
        self.fake.n = 7                                            # ended before its time
        self.api.book("QQQ")
        self.assertEqual(self.fake.n, 8)

    def test_a_sign_in_that_ran_out_says_so_until_the_next(self):
        self.sign_in()
        self.fake.dead.add("r1")
        self.t += 7200
        got = self.part.page({"market": ["NQ"]})[1]
        self.assertEqual((got["on"], got["rows"], bool(got["ended"])), (False, [], True))
        self.assertIn("run out", got["why"])
        self.assertIn("run out", self.part.sources()[0]["error"])
        self.assertEqual(self.part.page({"market": ["NQ"]})[1]["on"], False)      # and nothing more is asked
        n = len(self.fake.asked)
        self.part.page({"market": ["NQ"]})
        self.assertEqual(len(self.fake.asked), n)
        self.fake.dead.clear()
        self.sign_in()
        self.assertEqual((self.part.state()["on"], self.part.state()["ended"]), (True, None))


class ThroughTheApp(Case):
    def test_connect_come_back_and_see_the_book(self):
        app = ExclusiveHTTPServer(("127.0.0.1", 0), make_handler([self.part]))
        threading.Thread(target=app.serve_forever, args=(0.02,), daemon=True).start()
        at = f"http://127.0.0.1:{app.server_port}"
        ask = lambda path, **k: urlopen(Request(at + path, **k), timeout=10).read().decode()
        try:
            with self.assertRaises(HTTPError) as other:            # another site's page cannot press the button
                ask(f"/api/order-book/connect?port={app.server_port}", method="POST")
            self.assertEqual(other.exception.code, 403)
            other.exception.close()
            url = json.loads(ask(f"/api/order-book/connect?port={app.server_port}", method="POST", headers={"X-GEX-Action": "1"}))["url"]
            q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
            back = urlsplit(q["redirect_uri"])
            self.assertEqual((back.hostname, back.port), ("localhost", app.server_port))
            self.assertIn("Connected.", ask(f"{back.path}?code=good&state={q['state']}"))
            got = json.loads(ask("/api/order-book?market=ES"))
            self.assertEqual((got["on"], got["symbol"], got["venues"], len(got["rows"]), got["mid"], got["fut"], "raw" in got), (True, "SPY", ["Nasdaq"], 120, 500.005, 25_000.0, False))
            self.assertEqual(verify_order_book.differences(json.loads(ask("/api/order-book?market=ES&raw=1"))), [])
        finally:
            app.shutdown()
            app.server_close()


class Asking(Case):
    def setUp(self):
        super().setUp()
        self.sign_in()
        self.fake.asked.clear()

    def get(self, m="NQ", **q):
        return self.part.page({"market": [m], **{k: [v] for k, v in q.items()}})[1]

    def books(self):
        return self.fake.paths().count(moomoo.BOOK)

    def test_a_quiet_pace_and_only_what_is_looked_at(self):
        for i in range(300):                                       # half a minute of ten pages a second
            self.get()
            self.t += 0.1
        self.assertTrue(12 <= self.books() <= 13, self.books())
        self.assertEqual({f["code"] for p, f, _ in self.fake.asked if p == moomoo.BOOK}, {"US.QQQ"})
        self.fake.asked.clear()
        for i in range(300):
            self.get("NQ")
            self.get("ES")
            self.t += 0.1
        self.assertLessEqual(self.books(), 13)
        self.assertEqual({f["code"] for p, f, _ in self.fake.asked if p == moomoo.BOOK}, {"US.QQQ", "US.SPY"})

    def test_a_refusal_is_waited_for_and_said_once_the_last_look_is_old(self):
        for refuse, wait, word in (((429, {}, (("Retry-After", "7"),)), 7, "limit"), ((200, {"ret_code": -11}), 10, "limit"),
                                   ((200, {"ret_code": -9}), 600, "no order book"), ((500, {}), 15, "500"),
                                   ((200, {"ret_code": 0, "data": [{"books": [{"exchange": "NASDAQ", "bid_list": [{}]}]}]}), 60, "could not be read")):
            with self.subTest(word=word, wait=wait):
                self.part.pace = PACE_S
                self.t += 700
                self.fake.refuse, self.fake.book = None, [venue("NASDAQ", 500, 500.01, t=self.t)]
                first = self.get()
                self.assertTrue(first["rows"])
                self.fake.refuse = refuse
                self.t += 4
                held = self.get()
                self.assertEqual((held["rows"], held["t"]), (first["rows"], first["t"]))     # still there, with its own time
                self.assertIn(word, self.part.sources()[0]["error"])
                n = self.books()
                self.t += min(wait, HOLD_S - 4) - 0.5
                self.assertTrue(self.get()["rows"])
                self.assertEqual(self.books(), n, "asked again too early")
                self.t += 600
                got = self.get()                                       # asked again, refused again, and nothing young is left
                self.assertEqual(got["rows"], [])
                self.assertIn(word, got["why"])

    def test_every_refusal_for_the_limit_slows_the_asking_and_calm_brings_it_back(self):
        self.get()
        self.fake.refuse = (429, {}, (("Retry-After", "2"),))
        paces = []
        for _ in range(8):
            self.t += 60
            self.get()
            paces.append(round(self.part.pace, 2))
        self.assertEqual(paces[:3], [3.6, 5.4, 8.1])
        self.assertEqual(paces[-1], SLOWEST_S)
        self.fake.refuse = None
        for _ in range(60):
            self.t += 130
            self.get()
        self.assertEqual(self.part.pace, PACE_S)

    def test_a_limit_met_with_the_first_question_is_kept_too(self):
        with unittest.mock.patch.object(self.api, "rights", side_effect=moomoo.Busy("moomoo's limit of requests is reached", 9)):
            self.assertEqual(self.get()["rows"], [])
        self.assertEqual(self.books(), 0)
        self.assertEqual(self.part.after, self.t + 9)

    def test_no_answer_at_all_is_no_old_book_for_long(self):
        self.assertTrue(self.get()["rows"])
        self.api._hang_up()
        self.fake.close()
        self.t += HOLD_S + 1
        got = self.get()
        self.assertEqual((got["rows"], "does not answer" in got["why"]), ([], True))
        self.fake = Fake()                                         # for tearDown

    def test_a_dropped_connection_is_opened_again(self):
        self.get()
        self.api._http.sock.close()
        self.t += 3
        self.assertTrue(self.get()["rows"])

    def test_only_the_best_price_at_night(self):
        self.fake.book = [venue("US", 500, 500.01, n=1)]
        got = self.get()
        self.assertEqual((got["rows"], got["shut"]), ([], True))
        self.assertEqual(got["why"], SHUT)
        n = self.books()
        self.t += 30
        self.get()
        self.assertEqual(self.books(), n)
        self.t += 31
        self.get()
        self.assertEqual(self.books(), n + 1)

    def test_health_row(self):
        self.get()
        row = self.part.sources()[0]
        self.assertEqual((row["error"], row["note"]), (None, None))
        self.assertIn("this login reads Nasdaq", row["detail"])
        self.assertIn("QQQ: 120 prices from Nasdaq, 499.41 to 500.60", row["detail"])
        self.part.off({})
        self.assertEqual(self.part.sources(), [])

    def test_nothing_is_written_but_the_login(self):
        self.get()
        self.assertEqual([p.name for p in self.home.iterdir()], [FILE])


class Shut:
    """A live line that never opens: no test reaches for the real one."""
    why = "shut"

    def answer(self, symbol):
        return None

    def check(self, symbol, data):
        return False

    def state(self):
        return {"why": self.why}

    def start(self):
        pass
    stop = start


class Turns(unittest.TestCase):
    """Whose turn it is, over simulated minutes: the loop looks five times a second, each page asks every second."""
    CASH = 1_800_024_300.0                                          # Friday 15 Jan 2027, 9:45 AM ET
    NIGHT = NOW                                                     # the same day, 3:00 AM ET

    def setUp(self):
        self.t, self.asked, self.told, self.on, self.fail = self.CASH, [], [], True, None
        test = self

        class Api:
            def connected(self):
                return test.on

            def kept(self):
                return {"renew": "r"}

            def rights(self):
                return {"granted": True, "nasdaq": True, "arca": True}

            def book(self, symbol):
                test.asked.append((test.t, symbol))
                if test.fail:
                    raise test.fail
                return [{"code": symbol, "books": [venue("NASDAQ", 500, 500.01, n=test.n, t=test.t)]}]
        self.n = 60
        self.part = OrderBook(lambda m: 25_000.0, Api(), lambda: self.t, lambda m, got: self.told.append((m, got["t"])), Shut())

    def run_for(self, seconds, shown=lambda i: ()):
        """{symbol: requests}, and never more than MOST in any 60 s."""
        self.asked.clear()
        for i in range(round(seconds * 10)):
            if i % 2 == 0:
                self.part.turn()
            for m in shown(i / 10) if i % 10 == 5 else ():
                self.part.page({"market": [m]})
            self.t += 0.1
        ts = [t for t, _ in self.asked]
        self.assertLessEqual(max((sum(a <= t < a + 60 for t in ts) for a in ts), default=0), MOST)
        return {s: sum(x == s for _, x in self.asked) for s in ("QQQ", "SPY")}

    def test_every_mix_of_pages_stays_under_the_limit(self):
        for start, shown, qqq, spy in ((self.CASH, ("NQ",), (14, 18), (6, 8)), (self.CASH, ("ES",), (6, 8), (14, 18)), (self.CASH, ("NQ", "ES"), (11, 13), (11, 13)),
                                       (self.CASH, (), (11, 13), (11, 13)), (self.NIGHT, (), (0, 0), (0, 0)), (self.NIGHT, ("NQ",), (23, 25), (0, 0)), (self.NIGHT, ("NQ", "ES"), (11, 13), (11, 13))):
            with self.subTest(shown=shown, night=start == self.NIGHT):
                self.setUp()
                self.t = start
                self.run_for(30, lambda i, s=shown: s)
                got = self.run_for(60, lambda i, s=shown: s)
                self.assertTrue(qqq[0] <= got["QQQ"] <= qqq[1] and spy[0] <= got["SPY"] <= spy[1], got)

    def test_pages_that_come_and_go(self):
        self.run_for(300, lambda i: ("NQ",) if i // 3 % 2 else ("ES",))
        self.run_for(300, lambda i: (("NQ",), ("NQ", "ES"), (), ("ES",))[int(i // 7) % 4])

    def test_from_half_an_hour_before_the_open_to_the_close(self):
        o = self.CASH - 900
        for t, on in ((o - 1801, False), (o - 1800, True), (o + 6.5 * 3600 - 1, True), (o + 6.5 * 3600, False), (o + 86400, False), (o + 3 * 86400, False), (o + 4 * 86400, True)):      # a weekend and Martin Luther King Day
            self.assertEqual(self.part.session(t), on, t - o)

    def test_each_readable_look_is_handed_on_and_a_fault_there_costs_the_page_nothing(self):
        self.run_for(20)
        self.assertEqual(len(self.told), len(self.asked))
        self.assertEqual({m for m, _ in self.told}, {"NQ", "ES"})
        self.n = 1                                                  # only the best price: nothing to hand on, and once a minute
        had = len(self.told)
        self.run_for(10)
        self.assertEqual((self.run_for(120), len(self.told)), ({"QQQ": 2, "SPY": 2}, had))

        def breaks(m, got):
            raise ZeroDivisionError
        self.setUp()
        self.part.tell = breaks
        with self.assertLogs("gexpro.order_book", "ERROR"):
            self.assertTrue(self.part.page({"market": ["NQ"]})[1]["rows"])

    def test_quiet_while_moomoo_says_wait_or_no(self):
        for fail, still in ((moomoo.Wait("a limit", 30), 29), (moomoo.Refused("no"), 59)):
            self.setUp()
            self.fail = fail
            self.run_for(1)
            self.assertEqual(len(self.asked), 1)
            self.run_for(still - 1, lambda i: ("NQ", "ES"))
            self.assertEqual(self.asked, [])
            self.fail = None
            self.run_for(12)
            self.assertTrue(self.asked)

    def test_the_loop_asks_nothing_without_a_login_and_ends(self):
        self.on = False
        with unittest.mock.patch("gexpro.order_book.TURN_S", .01), unittest.mock.patch("gexpro.order_book.NO_LOGIN_S", .01), unittest.mock.patch("gexpro.order_book.PACE_S", 0):
            self.part.start()
            time.sleep(1.2)
            self.assertEqual(self.asked, [])
            self.on, self.part.pace = True, 0
            time.sleep(.3)
            self.part.stop()
        self.assertEqual({s for _, s in self.asked}, {"QQQ", "SPY"})


class OverTheLine(Turns):
    """The same clock with moomoo's live line open: `came` is what it gives, `fits` what the check says."""

    def setUp(self):
        super().setUp()
        test = self
        self.came, self.checked, self.dropped = {}, [], []

        class Line(Shut):
            def answer(self, symbol):
                return test.came.get(symbol)

            def check(self, symbol, data):
                test.checked.append(symbol)
                return True

            def drop(self, symbol, ban=False):
                test.dropped.append(symbol)
                test.came.pop(symbol, None)

            def state(self):
                return {"why": None if test.came else "the live line was cut (Closed)"}
        self.part.line = Line()

    def flow(self, *symbols):
        for x in symbols:
            self.came[x] = [{"code": x, "books": [venue("NASDAQ", 500, 500.01, t=self.t), venue("ARCA", 500, 500.01, t=self.t)]}]

    def test_a_look_a_second_and_hardly_a_request(self):
        self.asked.clear()
        for i in range(6000):                                       # ten minutes
            self.flow("QQQ", "SPY")
            if i % 2 == 0:
                self.part.take()
                self.part.turn()
            if i % 10 == 5:
                self.assertTrue(self.part.page({"market": ["NQ"]})[1]["rows"])
            self.t += .1
        self.assertLessEqual(len(self.asked), 6)
        self.assertEqual(set(self.checked), {"QQQ", "SPY"})
        for m in ("NQ", "ES"):
            ts = [t for x, t in self.told if x == m]
            self.assertGreaterEqual(len(ts), 480)
            self.assertLess(max(b - a for a, b in zip(ts, ts[1:])), 1.6)
        detail = self.part.sources()[0]["detail"]
        self.assertIn("QQQ and SPY: the book comes over moomoo's live line", detail)

    def test_when_the_line_is_cut_it_is_asked_for_within_seconds(self):
        self.flow("QQQ", "SPY")
        self.part.take()
        self.part.turn()
        self.run_for(20, lambda i: ("NQ",))
        n = len(self.told)
        self.came.clear()
        got = self.run_for(60, lambda i: ("NQ",))
        self.assertGreaterEqual(got["QQQ"], 14)
        self.assertGreater(len(self.told), n + 14)
        self.assertIn("the live line was cut", self.part.sources()[0]["detail"])

    def test_the_line_is_open_in_the_session_and_a_while_after_the_last_page(self):
        self.assertTrue(self.part.wanted())
        self.t = self.NIGHT
        self.assertFalse(self.part.wanted())
        self.part.page({"market": ["ES"]})
        self.assertTrue(self.part.wanted())
        self.t += 119
        self.assertTrue(self.part.wanted())
        self.t += 2
        self.assertFalse(self.part.wanted())
        self.t, self.on = self.CASH, False
        self.assertFalse(self.part.wanted())

    def test_a_book_of_the_line_that_is_no_use_is_dropped_and_asked_for(self):
        old = [{"books": [venue("NASDAQ", 500, 500.01, t=self.t - 900)]}]
        old[0]["books"][0]["server_send_to_client_time_ms"] = round(self.t * 1000)
        for bad, after in (([{"books": [{"exchange": "NASDAQ", "bid_list": [{}], "ask_list": [{}]}]}], 0), (old, USELESS_S)):
            self.dropped.clear()
            self.came["QQQ"] = bad
            end = self.t + after
            while self.t < end:
                self.part.take()
                self.assertEqual(self.dropped, [])
                self.t += .25
            with self.assertLogs("gexpro.order_book", "WARNING"):
                self.part.take()
            self.assertEqual((self.told, self.dropped), ([], ["QQQ"]))
            self.assertNotIn("QQQ", self.came)
        self.assertIsNotNone(self.part.late("NQ"))

    def test_a_moment_in_which_the_exchanges_cross_is_passed_over(self):
        """30 Dec 2026, 2:50 PM CT: one such look of thousands had put the line aside for five minutes."""
        crossed = [{"books": [venue("NASDAQ", 500, 500.01, t=self.t), venue("ARCA", 500.2, 500.21, t=self.t)]}]
        for i in range(400):                                        # every other quarter of a second for 100 s, never two seconds on end
            self.flow("QQQ")
            if i % 2:
                self.came["QQQ"] = crossed
            self.part.take()
            self.t += .25
        ts = [t for x, t in self.told if x == "NQ"]
        self.assertEqual(self.dropped, [])
        self.assertGreaterEqual(len(ts), 95)
        self.assertLess(max(b - a for a, b in zip(ts, ts[1:])), 1.6)

    def test_a_clock_set_back_stops_nothing(self):
        self.flow("QQQ")
        self.part.take()
        self.run_for(10, lambda i: ("NQ",))
        self.t -= 600
        n = len(self.told)
        self.flow("QQQ")
        self.part.take()
        self.assertEqual(len(self.told), n + 1)
        self.came.clear()
        self.assertIsNotNone(self.part.late("NQ"))


class Numbers(unittest.TestCase):
    def book(self, *venues):
        return read_book([{"code": "US.QQQ", "books": list(venues)}])

    def test_two_exchanges_are_added_up_to_where_both_are_known(self):
        a, b = venue("NASDAQ", 500, 500.01, n=60, size=100), venue("ARCA", 499.99, 500.02, n=20, size=30, t=NOW - 2)
        got = merged(self.book(a, b), 25_000.25, NOW)
        self.assertEqual((got["bid"], got["ask"], got["mid"]), (500, 500.01, 500.005))
        self.assertEqual(got["reach"], [499.80, 500.21])           # Arca's last prices
        rows = {(s, p): n for s, p, n in got["rows"]}
        self.assertEqual((rows[1, 500], rows[1, 499.99], rows[1, 499.8], rows[-1, 500.01], rows[-1, 500.02], rows[-1, 500.21]), (100, 130, 130, 100, 130, 130))
        self.assertEqual(len(rows), 21 + 21)
        self.assertEqual((got["t"], got["venues"]), (NOW - 2, ["NYSE Arca", "Nasdaq"]))      # as old as its older half
        self.assertEqual(got["at"], max(x["sent"] or x["t"] for x in self.book(a, b).values()))      # all of it stood when the newest was sent
        a["server_send_to_client_time_ms"], b["server_send_to_client_time_ms"] = int((NOW - .5) * 1000), int((NOW - .4) * 1000)
        self.assertEqual({k: merged(self.book(a, b), 1, NOW)[k] for k in ("t", "at")}, {"t": NOW - 2, "at": NOW - .4})

    def test_a_joined_book_is_never_added_to_an_exchange_s_own(self):
        a, u = venue("NASDAQ", 500, 500.01, size=100), venue("UTP", 500, 500.01, size=900)
        self.assertEqual({n for *_, n in merged(self.book(a, u), 1, NOW)["rows"]}, {100})
        got = merged(self.book(u), 1, NOW)
        self.assertEqual((got["venues"], {n for *_, n in got["rows"]}), (["UTP"], {900}))

    def test_an_exchange_that_stands_still_is_left_out(self):
        a, b = venue("NASDAQ", 500, 500.01), venue("ARCA", 490, 490.01, t=NOW - 31)
        self.assertEqual(merged(self.book(a, b), 1, NOW)["venues"], ["Nasdaq"])
        got = merged(self.book(b), 1, NOW)
        self.assertEqual((got["rows"], got["why"]), ([], "the book has not moved for half a minute"))

    def test_its_age_is_told_by_moomoos_clock(self):
        """30 Dec 2026: this PC ran 4 seconds ahead, and gains about two a day. At 30 the orders would have gone for good."""
        a, b = venue("NASDAQ", 500, 500.01, t=NOW - 40.4), venue("ARCA", 500, 500.01, t=NOW - 75)
        for v in (a, b):
            v["server_send_to_client_time_ms"] = int((NOW - 40) * 1000)      # the PC is 40 seconds ahead; ARCA stood still for 35 before it was sent
        raw = [{"books": [a, b]}]
        got = merged(read_book(raw), 1, NOW)
        self.assertEqual((got["venues"], len(got["rows"])), (["Nasdaq"], 120))
        self.assertEqual(verify_order_book.differences({**got, "raw": raw, "got": NOW}), [])
        late = merged(read_book(raw), 1, NOW + 90)                            # sent over two minutes ago: no clock is off by that much, it is an old answer
        self.assertEqual(late["rows"], [])
        self.assertEqual(verify_order_book.differences({**late, "raw": raw, "got": NOW + 90}), [])

    def test_no_futures_price_and_prices_that_do_not_fit(self):
        self.assertIn("no live futures price", merged(self.book(venue("NASDAQ", 500, 500.01)), None, NOW)["why"])
        self.assertIn("do not fit", merged(self.book(venue("NASDAQ", 500, 500.01), venue("ARCA", 500.2, 500.21)), 1, NOW)["why"])
        self.assertTrue(merged(self.book(venue("NASDAQ", 500, 500.01), venue("ARCA", 500.02, 500.03)), 1, NOW)["rows"])      # a cent over, for an instant

    def test_the_shares_scale_a_price_listed_twice_and_half_cents(self):
        a = venue("NASDAQ", 500, 500.005, n=3, step=0.005, size=5000)
        a["order_volume_precision"] = 1
        a["bid_list"].append({"price": 500, "volume": 100, "order_count": 1})
        b = self.book(a)["Nasdaq"]
        self.assertEqual(b["bids"], {5_000_000: 510, 4_999_950: 500, 4_999_900: 500})
        self.assertEqual(min(b["asks"]), 5_000_050)

    def test_a_number_of_decimals_no_volume_has_is_refused(self):
        a = venue("NASDAQ", 500, 500.01, size=120)
        for n in (13, -1, 10 ** 400, float("inf"), float("nan"), "9" * 30, "0" * 20 + "10000000", "x"):
            a["order_volume_precision"] = n
            with self.assertRaises(ValueError, msg=str(n)[:30]):      # as any answer that is not of the known shape
                self.book(a)
        for n in (0, 12, "2", 2.0, None):
            a["order_volume_precision"] = n
            self.assertEqual(self.book(a)["Nasdaq"]["bids"][5_000_000], 120 / 10 ** int(n or 0))

    def test_a_number_no_book_holds_is_refused(self):
        for k, n in (("price", float("inf")), ("price", "1e999"), ("price", 1e300), ("price", 10 ** 400), ("volume", "inf"), ("volume", 1e300), ("volume", 10 ** 400)):
            a = venue("NASDAQ", 500, 500.01)
            a["ask_list"][3][k] = n
            with self.assertRaises(ValueError, msg=(k, str(n)[:9])):
                self.book(a)
        for k in ("exchange_data_time_ms", "server_send_to_client_time_ms"):
            for n in (float("inf"), 1e300, 10 ** 400):
                with self.assertRaises(ValueError, msg=(k, str(n)[:9])):
                    self.book({**venue("NASDAQ", 500, 500.01), k: n})

    def test_the_recount_agrees_and_finds_a_wrong_number(self):
        raw = [{"code": "US.QQQ", "books": [venue("NASDAQ", 500, 500.01, size=120), venue("ARCA", 499.98, 500.03, n=35, size=70), venue("US", 500, 500.01, n=1)]}]
        got = {**merged(read_book(raw), 25_000.0, NOW), "raw": raw, "got": NOW}
        self.assertEqual(verify_order_book.differences(got), [])
        for bad in ({"rows": got["rows"][1:]}, {"rows": [[s, p, n + 1] for s, p, n in got["rows"]]}, {"mid": 500.01}, {"reach": [499.0, 501.0]}, {"venues": ["Nasdaq"]}):
            self.assertTrue(verify_order_book.differences({**got, **bad}), bad)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    JS = (ROOT / "dashboard" / "js" / "order-book.js").read_text(encoding="utf-8")

    def node(self, body, whole=False, before=""):
        code = self.JS if whole else self.JS[:self.JS.index("// Director calls it")]
        r = subprocess.run(["node", "-e", f"const ET = {{timeZone: 'America/New_York'}};\n{before}\n{code}\n(async () => {{{body}}})().then(x => console.log(JSON.stringify(x)))"], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout)

    def test_bars_hold_whole_steps_and_the_middle_splits_one(self):
        rows = [[1, 499.9 + i / 100, 10] for i in range(11)] + [[-1, 500.01 + i / 100, 20] for i in range(11)]
        got = self.node(f"""const b = {{mid: 500.005, reach: [499.9, 500.11], rows: {json.dumps(rows)}}};
            return [obBars(b, 5).map(x => [x.side, +x.lo.toFixed(3), +x.hi.toFixed(3), x.q]), obBars(b, 1).length, [...obTold(obBars(b, 5), 500.03)].map(x => +x.lo.toFixed(3))];""")
        self.assertEqual(got[0], [[1, 499.895, 499.945, 50], [1, 499.945, 499.995, 50], [1, 499.995, 500.005, 10], [-1, 500.005, 500.045, 80], [-1, 500.045, 500.095, 100]])
        self.assertEqual(got[1], 22)                               # and 500.10 to 500.14 is left out: of it only two cents are known
        self.assertEqual(got[2], [499.895, 500.045, 500.005])      # the heaviest of each side, and the one at the level

    def test_sizes_steps_and_words(self):
        got = self.node("""return [[950, 1000, 9949, 9950, 41600].map(obSize), [7, 3.2, 1.9, .9, .2, .001].map(obStep),
            obWords({symbol: "QQQ", venues: ["Nasdaq"], rows: [1], t: 1798560000}), obWords({symbol: "SPY", venues: ["NYSE Arca", "Nasdaq"], rows: [1], t: 1798560000}), obWords({symbol: "SPY", rows: [], why: "shut"})]""")
        self.assertEqual(got[0], ["950", "1.0k", "9.9k", "10k", "42k"])
        self.assertEqual(got[1], [1, 2, 5, 10, 50, 500])
        self.assertRegex(got[2], r"^QQQ orders on Nasdaq only, \d+:\d\d:\d\d [AP]M$")
        self.assertRegex(got[3], r"^SPY orders, \d+:\d\d:\d\d [AP]M$")
        self.assertEqual(got[4], "SPY orders: shut")

    def test_directors_caption_never_lies_on_a_levels_name(self):
        """30 Dec 2026: at 1366 px it cut into the price of the name beside it, because only one place under the bars was tried."""
        seats = "".join(f"function {f}(" + self.JS.split(f"function {f}(", 1)[1].split("\n}\n", 1)[0] + "\n}\n" for f in ("obSeats", "obCaption"))
        spot = "function drSpot(" + (ROOT / "dashboard" / "js" / "director.js").read_text(encoding="utf-8").replace("\r\n", "\n").split("function drSpot(", 1)[1].split("\n}\n", 1)[0] + "\n}\n"
        got = self.node("""const W = 700, w = 124, low = 260, names = [[470, 80, 140, 20], [470, 200, 140, 24]], bars = [W - 110, 120, 110, 60];
            const b = {symbol: "SPY", venues: ["Nasdaq", "NYSE Arca"], rows: [1], t: 1798560000}, all = [330, 50, 260, 210];
            return [...[names, [...names, [560, 225, 60, 40]]].map(n => drSpot(w, 18, obSeats(120, 180, W - w - 4, 100, low), [...n, bars], W, low, 1).slice(0, 2)), ...[names, [all]].map(n => obCaption(b, t => t.length * 5.5, 120, 180, W, 100, low, [...n, bars]))];""", before=spot + seats)
        self.assertEqual(got[0], [572, 226])                       # under the bars and under the name
        for (x, y), names in zip(got, ([[470, 80, 140, 20], [470, 200, 140, 24]], [[470, 200, 140, 24], [560, 225, 60, 40]])):
            for left, top, wide, high in [*names, [590, 120, 110, 60]]:
                self.assertFalse(x < left + wide and left < x + 124 and y < top + high and top < y + 18, (x, y))
        self.assertRegex(got[2][0], r"^SPY orders, ")
        self.assertRegex(got[3][0], r"^SPY, \d+:\d\d:\d\d [AP]M$")      # names from top to bottom: shorter, beside them
        self.assertGreaterEqual(got[3][2], 590)

    def test_the_page_asks_with_a_login_and_while_a_sign_in_is_open(self):
        """Beside every picture, Tandem's too, which draws no orders itself (ckSeen is false there): the ladder and the alerts show them (1 Jan 2027)."""
        page = """let EMBED = null; const ckSeen = () => false, STATIC = true, CK_ETF = {NQ: "QQQ", ES: "SPY"}, document = {hidden: false}, card = {}, $ = () => card, ckOn = () => true, lbHere = () => page === "cockpit" && !document.hidden, lbPast = () => !drNow.live, lbDraw = () => {}, store = {get: () => null, set: () => {}}, CKC = {reset: () => {}}, data = null, drSoon = () => {};
            let market = "NQ", page = "cockpit", drNow = {live: true}, asked = [], answer = {on: false};
            const fetchFresh = async u => { asked.push(u.split("=").pop()); return {ok: true, status: 200, json: async () => answer}; };"""
        got = self.node("""const said = [], tick = async () => { asked = []; await obTick(); said.push([asked.length, !!obBook]); };
            await tick(); await tick();                                  // no login: asked once, then no more
            obUrl = "https://moomoo.test"; obTill = Date.now() + 9000; await tick(); await tick();      // Settings left while moomoo's page is open: asked on
            answer = {on: true, market: "NQ", rows: [], why: "being asked for"}; await tick(); said.push([obUrl]);
            document.hidden = true; await tick(); document.hidden = false; drNow = {live: false}; await tick(); drNow = {live: true}; await tick();      // only what is looked at
            answer = {on: false, ended: "2026-12-29T20:00:00+00:00"}; await tick(); await tick(); said.push([obBook.why]);      // it ran out: said, asked no more
            market = "ES"; await tick(); await tick(); said.push([obBook.symbol]);
            market = "NQ"; EMBED = {card: "cockpit.tandem"}; await tick(); EMBED = null; await tick();      // a tile of Tandem shows none of them; the page asks on
            return said;""", whole=True, before=page)
        self.assertEqual(got, [[1, False], [0, False], [1, False], [1, False], [1, True], [""], [0, True], [0, True], [1, True], [1, True], [0, True],
                               ["the sign-in ran out, connect again in Settings"], [1, True], [0, True], ["SPY"], [0, True], [1, True]])


if __name__ == "__main__":
    unittest.main()
