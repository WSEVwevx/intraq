"""The open line between the app and a page (gexpro/live_line.py, 28 Dec 2026): the futures' price at each trade, as it comes in. The
server's half over a real socket, the page's half in node (made-up prices)."""
import base64
import json
import math
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace as NS

from gexpro import live_line, live_price, server
from gexpro.site import page_js
from gexsys import marketcal
from gexsys.providers.lse_stream import Closed, LiveStream, WebSocket

T0 = marketcal.rth_open_dt(datetime(2026, 12, 22).date()).astimezone(timezone.utc) + timedelta(minutes=30, seconds=20)      # 10:00:20 AM ET


def ask(port, path="/api/live", **headers):
    """What a browser sends to open a WebSocket. Returns (the answer's first line and headers, a socket to read frames from)."""
    h = {"Host": f"127.0.0.1:{port}", "Origin": f"http://127.0.0.1:{port}", "Upgrade": "websocket", "Connection": "Upgrade",
         "Sec-WebSocket-Key": base64.b64encode(os.urandom(16)).decode(), "Sec-WebSocket-Version": "13"} | {k.replace("_", "-"): v for k, v in headers.items()}
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    s.sendall((f"GET {path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in h.items() if v is not None) + "\r\n").encode())
    head = b""
    while b"\r\n\r\n" not in head:
        head += s.recv(1)
    ws = WebSocket.__new__(WebSocket)                      # the app's own client, past its handshake
    ws.sock, ws.buf, ws.received, ws.parts = s, bytearray(), 0, []
    return head.decode(), h["Sec-WebSocket-Key"], ws


class Served(unittest.TestCase):
    """A stream that was fed by hand, the component on it, and the app's server around both."""
    def setUp(self):
        end = time.time() + 5
        while live_line.Line._open._value < live_line.Line._open._initial_value and time.time() < end:       # the test before may still be closing its lines
            time.sleep(.01)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.now = [T0.timestamp()]
        self.lse = LiveStream(key=lambda: None, cache=Path(t.name), clock=lambda: self.now[0])
        self.lse.futures_since = T0 - timedelta(hours=1)
        for i in range(-300, 1):                              # five minutes of a price a second, both markets
            self.trade("NQ", 28000 + i % 4, i)
            self.trade("ES", 7000 + i % 2, i)
        self.calc = {m: {"summary": {"asof": "2026-12-22T14:59:00+00:00"}} for m in ("NQ", "ES")}
        self.asked = []
        self.c = live_price.LivePrice(Path(t.name), lambda: {f"{m}-TRADIER": NS(cfg=NS(market=m), result=r) for m, r in self.calc.items()}, lambda s: [],
                                      clock=lambda: self.now[0], futures=lambda ix, now: [], asked=lambda: self.asked.append(1), lse=self.lse)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler([self.c]))
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, args=(.02,), daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.addCleanup(self.c.stop)

    def trade(self, m, p, s):
        self.lse._trade(m, {"ts": datetime.fromtimestamp(T0.timestamp() + s, timezone.utc).isoformat(), "price": p, "volume": 1})

    def open(self, **h):
        head, key, ws = ask(self.port, **h)
        self.addCleanup(ws.sock.close)
        return ws

    def read(self, ws):
        return json.loads(ws.recv())

    def joined(self, n):
        """Waits until `n` pages hear of every trade. A page has its first answer a moment before it joins the others."""
        end = time.time() + 5
        while len(self.c._ears) != n and time.time() < end:
            time.sleep(.002)
        self.assertEqual(len(self.c._ears), n)


class TheServersHalf(Served):
    def test_everything_first_then_each_trade_as_it_comes(self):
        ws = self.open()
        first, got = self.read(ws), self.c.payload()
        self.assertEqual((first["markets"], first["from"]), (json.loads(json.dumps(got["markets"])), 60))       # as /api/live-price answers
        self.assertEqual(len(first["markets"]["NQ"]["candles"]), 6)
        self.now[0] += 1.5
        t = time.perf_counter()
        self.trade("NQ", 28005.25, 1.5)
        msg = self.read(ws)
        self.assertLess(time.perf_counter() - t, .5)
        self.assertEqual(set(msg), {"at", "ticks"})
        self.assertEqual(set(msg["ticks"]), {"NQ"})                                                           # ES did not trade
        x = msg["ticks"]["NQ"]
        self.assertEqual((x["price"], x["t"], len(x["candles"])), (28005.25, T0.timestamp() + 1.5, 2))
        self.assertEqual(x["candles"], self.c.payload()["markets"]["NQ"]["candles"][-2:])                       # the same candles as the whole answer's

    def test_a_burst_is_one_message_that_holds_its_highs_and_lows(self):
        ws = self.open()
        self.read(ws)
        self.now[0] += 2
        for i, p in enumerate((28010, 27990, 28001.5)):
            self.trade("NQ", p, 1 + i / 10)
        seen, end = [], time.time() + 5
        while (not seen or seen[-1]["price"] != 28001.5) and time.time() < end:
            seen.append(self.read(ws)["ticks"]["NQ"])
        self.assertLessEqual(len(seen), 3)
        self.assertEqual(seen[-1]["candles"][-1][2:5], [28010.0, 27990.0, 28001.5])

    def test_a_quiet_second_says_that_the_price_still_counts(self):
        ws = self.open()
        self.read(ws)
        t = time.monotonic()
        self.assertEqual(set(self.read(ws)), {"at"})
        self.assertTrue(.7 < time.monotonic() - t < 3)

    def test_more_than_the_price_is_a_whole_answer_again(self):
        ws = self.open()
        self.read(ws)
        self.calc["NQ"] = {"summary": {"asof": "2026-12-22T15:00:19+00:00"}}                                  # a new calculation: the page reads its levels at once
        got = self.read(ws)
        self.assertEqual(got["markets"]["NQ"]["calc_at"], "2026-12-22T15:00:19+00:00")
        self.assertEqual(got["from"], (int(self.now[0]) - 1200) // 60 * 60 + 60)                                # its candles only from twenty minutes back
        self.now[0] += 30                                                                                    # the feed's last trade is 30 s old now
        got = self.read(ws)
        self.assertEqual((got["markets"]["NQ"]["price"], got["from"]), (None, 60))
        self.assertTrue(self.asked)                                                                          # the estimate needs the ETF's quotes

    def test_a_minute_heard_in_part_comes_with_the_estimate_not_alone(self):
        self.lse._cut.add(int(T0.timestamp()) // 60 * 60)
        self.assertEqual(self.c.ticks(datetime.fromtimestamp(self.now[0], timezone.utc))[1]["NQ"], None)
        ws = self.open()
        self.read(ws)
        self.assertIn("markets", self.read(ws))                                                              # a second later, all of it again
        self.now[0] += 41
        self.trade("NQ", 28002, 41)                                                                          # a new minute, whole
        self.trade("ES", 7002, 41)
        marks, new = self.c.ticks(datetime.fromtimestamp(self.now[0], timezone.utc))
        self.assertEqual([len(new[m]["candles"]) for m in ("NQ", "ES")], [1, 1])

    def test_many_windows_read_a_trade_once(self):
        """28 Dec 2026: each open line had a thread that worked the price out for itself at every trade. With eight windows open while the levels were
        calculated, the feed's own thread waited for theirs, and trades came in up to six seconds late."""
        others = set(threading.enumerate())                                                                  # the test before may still be closing its own
        lines = [self.open() for _ in range(8)]
        for ws in lines:
            self.read(ws)
        made, own = [], self.c.ticks
        self.c.ticks = lambda now: (made.append(1), own(now))[1]
        t = time.monotonic()
        for i in range(1, 11):
            self.trade("NQ", 28000 + i, i / 100)
            got = [self.read(ws) for ws in lines]
            while any("ticks" not in x for x in got):                                                        # a quiet second came between
                got = [x if "ticks" in x else self.read(ws) for x, ws in zip(got, lines)]
            self.assertEqual([x["ticks"]["NQ"]["price"] for x in got], [28000 + i] * 8)
        self.assertLessEqual(len(made), 2 * 10 + (time.monotonic() - t) / live_price.LOOK_S + 1)               # a trade that came in while it was read is looked at again
        self.assertEqual(sum(t.name == "live-line" and t not in others for t in threading.enumerate()), 1)

    def test_a_window_that_takes_nothing_does_not_hold_up_the_others(self):
        class Page:
            def __init__(self, stuck):
                self.stuck, self.got, self.slow = stuck, [], False

            def send(self, msg):
                if self.slow and self.stuck:
                    raise self.stuck
                self.got.append(msg)

            def hurry(self):
                self.slow = True

            def gone(self):
                return False
        pages = [Page(BlockingIOError()), Page(None), Page(ValueError("a mistake of ours"))]
        at = [threading.Thread(target=self.c.line, args=(p,), daemon=True) for p in pages]
        with self.assertLogs("gexpro.live_price", "ERROR"):
            for x in at:
                x.start()
            end = time.time() + 5
            while (at[0].is_alive() or at[2].is_alive()) and time.time() < end:
                self.now[0] += .01
                self.trade("NQ", 28000 + len(pages[1].got) % 9, self.now[0] - T0.timestamp())
                time.sleep(.02)
        self.assertEqual([x.is_alive() for x in at], [False, True, False])                                    # theirs are over, the good one goes on
        n = len(pages[1].got)
        self.trade("NQ", 28111, self.now[0] - T0.timestamp())
        end = time.time() + 5
        while not any(x.get("ticks", {}).get("NQ", {}).get("price") == 28111 for x in pages[1].got[n:]) and time.time() < end:
            time.sleep(.01)
        self.assertTrue(any(x.get("ticks", {}).get("NQ", {}).get("price") == 28111 for x in pages[1].got[n:]))

    def test_a_mistake_in_the_reading_ends_the_lines_and_the_next_one_works(self):
        """One thread reads the price for every page. An error there must not leave the pages with open lines that nobody speaks to."""
        lines, own = [self.open() for _ in range(3)], self.c.ticks
        for ws in lines:
            self.read(ws)
        self.joined(3)                                                                                       # one that joins later hears of a mistake of its own
        with self.assertLogs("gexpro.live_price", "ERROR") as said:
            self.c.ticks = lambda now: 1 / 0
            self.trade("NQ", 28001, .1)
            for ws in lines:                                                                                 # each page hears that its line is over, and opens another
                with self.assertRaises(Closed):
                    for _ in range(5):
                        ws.recv()
        self.assertEqual(sum("could not read the price" in x for x in said.output), 1)
        self.c.ticks = own
        ws = self.open()
        self.read(ws)
        self.trade("NQ", 28002, .2)
        got = self.read(ws)
        while "ticks" not in got:
            got = self.read(ws)
        self.assertEqual(got["ticks"]["NQ"]["price"], 28002)

    def test_only_a_page_of_this_server_gets_it(self):
        for h in ({"Origin": "https://example.com"}, {"Origin": None}, {"Origin": "null"}, {"Origin": f"http://localhost:{self.port}"},
                  {"Host": "evil.example", "Origin": "http://evil.example"}, {"Upgrade": None}, {"Sec_WebSocket_Key": None}, {"Sec_WebSocket_Version": "8"}):
            head, _, ws = ask(self.port, **h)
            ws.sock.close()
            self.assertIn(" 403 ", head.splitlines()[0], h)
        head, key, ws = ask(self.port)
        ws.sock.close()
        self.assertEqual(head.splitlines()[0], "HTTP/1.1 101 Switching Protocols")
        self.assertIn("Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=", live_line.welcome("dGhlIHNhbXBsZSBub25jZQ==").decode())      # the RFC's own example

    def test_a_page_that_leaves_gives_its_place_back(self):
        free = live_line.Line._open._value
        got = [self.open() for _ in range(3)]
        for ws in got:
            self.read(ws)
        self.assertEqual(live_line.Line._open._value, free - 3)
        got[0].close()                                       # says so
        got[1].sock.close()                                  # just gone
        end = time.time() + 5
        while live_line.Line._open._value != free - 1 and time.time() < end:
            time.sleep(.02)
        self.assertEqual(live_line.Line._open._value, free - 1)
        self.c.stop()                                        # the app ends: the page hears it
        with self.assertRaises(Closed):
            for _ in range(5):
                got[2].recv()

    def test_no_more_lines_than_there_are_places(self):
        was, live_line.Line._open = live_line.Line._open, threading.BoundedSemaphore(1)
        self.addCleanup(setattr, live_line.Line, "_open", was)
        self.read(self.open())
        head, _, ws = ask(self.port)
        ws.sock.close()
        self.assertIn(" 503 ", head.splitlines()[0])

    def test_without_the_feed_there_is_no_line(self):
        self.c.lse = None
        self.assertEqual(server.collect_lines([self.c, NS()]), {})

    def test_long_messages_carry_their_length(self):
        for n in (0, 125, 126, 65535, 65536):
            ws = WebSocket.__new__(WebSocket)
            ws.buf = bytearray(live_line.frame(b"x" * n))
            fin, op, data = ws._frame()
            self.assertEqual((fin, op, len(data), len(ws.buf)), (True, 1, n, 0))

    def test_a_number_that_is_not_finite_is_null_in_a_message(self):
        sent, ws = [], WebSocket.__new__(WebSocket)
        live_line.Line(NS(sendall=sent.append)).send({"price": math.nan, "bars": [[1, math.inf, 2.5]], "src": "x"})
        ws.buf = bytearray(b"".join(sent))
        self.assertEqual(ws._frame()[2], b'{"price":null,"bars":[[1,null,2.5]],"src":"x"}')


JS = page_js()


def piece(start, end="\n}"):
    return start + JS.split(start, 1)[1].split(end, 1)[0] + end


def node(src):
    got = subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8")
    if got.returncode:
        raise AssertionError(got.stderr[-1500:])
    return json.loads(got.stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ThePagesHalf(unittest.TestCase):
    def test_a_message_changes_only_what_it_names(self):
        c = lambda m, x, live=True: [m, x, x + 2, x - 2, x + 1, live]
        have = {"NQ": {"price": 1, "t": 1, "way": "feed", "candles": [c(60, 10), c(120, 11), c(180, 12)]}, "ES": {"price": 5, "t": 1, "candles": [c(180, 5)]}}
        join = lambda msg, h=have: node(piece("function lineJoin(") + f"\nconsole.log(JSON.stringify(lineJoin({json.dumps(h)}, {json.dumps(msg)})));")
        got = join({"at": 9, "ticks": {"NQ": {"price": 13.5, "t": 200, "candles": [c(180, 13), c(240, 14)]}}})
        self.assertEqual(got["NQ"], {"price": 13.5, "t": 200, "way": "feed", "candles": [c(60, 10), c(120, 11), c(180, 13), c(240, 14)]})
        self.assertEqual(got["ES"], have["ES"])
        got = join({"at": 9, "ticks": {"NQ": {"price": 15, "t": 250, "candles": [c(120, 9), c(240, 15)]}}})             # a minute without a trade between the newest two
        self.assertEqual(got["NQ"]["candles"], [c(60, 10), c(120, 9), c(180, 12), c(240, 15)])                         # its estimated candle stays
        got = join({"at": 9, "from": 120, "markets": {"NQ": {"price": 20, "t": 9, "way": "bars", "candles": [c(120, 21, False)]}, "ES": {"price": None, "why": "x"}}})
        self.assertEqual(got["NQ"], {"price": 20, "t": 9, "way": "bars", "candles": [c(60, 10), c(120, 21, False)]})      # the older ones stay
        self.assertEqual(got["ES"], {"price": None, "why": "x"})                                                       # no candles in it: none
        self.assertEqual(join({"at": 9}), have)
        self.assertEqual(join({"at": 9, "ticks": {"ES": {"price": 6, "t": 2, "candles": []}}}, {}), {})                    # before the first whole answer
        whole = {"at": 9, "from": 60, "markets": {"NQ": {"price": 1, "candles": [c(60 * i, i) for i in range(1, 400)]}}}
        self.assertEqual(len(join(whole)["NQ"]["candles"]), 240)

    def test_the_candle_glides_to_the_price_and_never_shows_one_that_did_not_trade(self):
        src = piece("function onWay(") + "\nconst REDUCED = false;\n" + next(x for x in JS.splitlines() if x.startswith("const GLIDE_MS")) + """
          let was = [60, 100, 104, 98, 101, 1], out = []; const to = [60, 100, 108, 98, 107, 1];
          for(let i = 0; i < 40 && !atRest(was, to); i++){ was = onWay(was, to, glideBy(1000 / 60), .05); out.push(was); }
          const next = [onWay(to, [120, 107.25, 107.5, 106, 106.5, 0], glideBy(1000 / 60), .05), onWay(to, [120, 107.25, 107.5, 106, 106.5, 0], 1, .05)];
          console.log(JSON.stringify({out, next, first: onWay(null, to, .1, .05), by: [glideBy(16), glideBy(500), glideBy(-5)]}));"""
        got = node(src)
        out = got["out"]
        self.assertEqual(out[-1], [60, 100, 108, 98, 107, 1])                                       # at rest: the very prices
        self.assertTrue(8 <= len(out) <= 20, len(out))                                              # there in a fifth of a second, 60 pictures a second
        closes = [x[4] for x in out]
        self.assertEqual(closes, sorted(closes))                                                    # no way back
        self.assertGreater(closes[2], 101 + 6 * .55)                                                # over half of it after 50 ms
        for _, o, h, l, c, _ in out:
            self.assertTrue(98 <= l <= min(o, c) and max(o, c) <= h <= 108)
        t, o, h, l, c, own = got["next"][0]
        self.assertEqual((t, o, own), (120, 107.25, 0))                                              # the next one sets out from its open
        self.assertTrue(106.5 < c < 107.25 and 107.25 <= h <= 107.5 and 106 <= l <= c)
        self.assertEqual(got["next"][1], [120, 107.25, 107.5, 106, 106.5, 0])
        self.assertEqual(got["first"], [60, 100, 108, 98, 107, 1])                                   # nothing drawn before: there at once
        self.assertAlmostEqual(got["by"][0], 1 - math.exp(-16 / 50), 6)
        self.assertEqual(got["by"][2], 0)

    def test_a_tile_nobody_sees_reads_no_calculation_and_an_empty_one_asks_its_page_for_all_prices(self):
        got = node("""let lineSaid = 0, livePxT = 0, livePxNext = 0, lineLook = 1e15, livePx = {}, seen = true, loads = 0, asked = 0; const lineEars = new Map(), window = {}, data = {}, alertsTurn = () => {}, ckSoon = () => {}, liveClock = () => {};
          const TILE = {shown: () => seen, live: (w, hear) => { asked++; hear(JSON.stringify({from: 0, markets: {NQ: {price: 5}}})); }}, calcNew = () => true, load = () => loads++;
          const lineJoin = (have, msg) => msg.markets || Object.assign({}, have, {NQ: {price: msg.ticks.NQ.price}}), out = [];
          """ + piece("function lineTake(") + """
          lineTake('{"ticks": {"NQ": {"price": 6}}}'); out.push([livePx.NQ.price, asked, loads]); lineTake('{"ticks": {"NQ": {"price": 7}}}'); out.push([livePx.NQ.price, asked, loads]);
          seen = false; lineTake('{"markets": {"NQ": {"price": 8}}}'); out.push([livePx.NQ.price, asked, loads]); console.log(JSON.stringify(out));""")
        self.assertEqual(got, [[5, 1, 1], [7, 1, 1], [8, 1, 1]])                                               # its page's prices first, then each trade; hidden: the price, no new reading of the levels

    def test_a_new_minute_is_on_the_chart_with_its_first_trade(self):
        """It waited for the next frame, and what stands beside the last candle was placed by a candle that was not there yet. And the data of another
        market or size, not drawn yet, moves nothing on the chart that shows."""
        got = node("""const set = [], frames = [], hmCandles = {update: b => set.push(b), coordinateToPrice: y => -y / 4}, estBar = c => c.slice(0, 5);
          const requestAnimationFrame = f => frames.push(f), REDUCED = false; let est = [];
          let hm = {_end: 60, _est: 60, _own: new Map([[60, 1]])}; const cfg = {data: () => hm, est: () => est}, hmDrawnT = [0, 60], hmBars = new Map();
          let hmOf = hm, hmLast = null, hmAt = [60, 10, 11, 9, 10, 1], hmTo = null, hmGo = 0, hmThen = 0; const vw = [], vwGrow = (h, now) => vw.push(now);
          """ + piece("function onWay(") + "\n" + next(x for x in JS.splitlines() if x.startswith("const GLIDE_MS")) + "\n"
          + piece("  function grow(){", "\n  }") + piece("  function glideTo(", "\n") + piece("  function glide(now){", "\n  }") + """
          est = [[60, 10, 11, 9, 10.5, 1], [120, 20, 22, 19, 21, 1]]; grow(); const first = JSON.parse(JSON.stringify(set));
          let t = performance.now(); while(frames.length) frames.shift()(t += 16);
          const last = set.at(-1), n = set.length; hm = {_end: 60}; est = [[60, 1, 1, 1, 1, 1]]; grow();
          console.log(JSON.stringify({first, last, more: hmOf._more, end: hmOf._end, times: hmDrawnT, still: set.length === n && !frames.length, vw}));""")
        self.assertEqual(got.pop("vw"), [True])                                         # the VWAP goes on with the new candle, and not for another market's data
        self.assertEqual(got, {"first": [[60, 10, 11, 9, 10.5], [120, 20, 20, 20, 20]], "last": [120, 20, 22, 19, 21], "more": True, "end": 120, "times": [0, 60, 120], "still": True})

    def test_the_line_is_tried_again_and_a_silent_one_given_up(self):
        lines = "\n".join(x for x in JS.splitlines() if x.startswith(("let lineWs", "const lineEars")))
        got = node("""let now = 1e12; Date.now = () => now; const STATIC = false, TILE = null, location = {host: "h"}, made = [];
          class WebSocket { constructor(u){ made.push(this); this.u = u; } close(){ this.shut = true; } }
          const lineTake = t => { lineSaid = now; };
          """ + lines + "\n" + piece("function lineOpen(") + """
          const out = [], look = s => { now = 1e12 + s * 1000; lineOpen(); out.push([made.length, lineOn()]); };
          look(0); look(1); made[0].onclose(); look(2); look(9); look(10);          // refused: again after ten seconds
          made[1].onmessage({data: "{}"}); look(11); look(12.5); look(13.5);        // open, then quiet: after 3 s the question is asked again
          made[1].onclose(); look(14);                                             // it had spoken: tried again at once
          made[2].onmessage({data: "{}"}); look(20); look(25);                     // silent for ten seconds: a new one
          now = 1e12 + 26000; made[3].onmessage({data: "{}"}); const spoke = lineOn(); made[3].onclose(); out.push([spoke, lineOn()]);      // the app ended: nothing counts as said a moment ago
          console.log(JSON.stringify({out, u: made[0].u, shut: made.map(w => !!w.shut)}));""")
        self.assertEqual(got["u"], "ws://h/api/live")
        self.assertEqual(got["out"], [[1, False], [1, False], [1, False], [1, False], [2, False], [2, True], [2, True], [2, False], [3, False], [3, False], [4, False], [True, False]])
        self.assertEqual(got["shut"], [False, False, True, False])


if __name__ == "__main__":
    unittest.main()
