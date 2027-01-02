"""Where a login and a request may go, and what is kept of a server's own words (gexsys/providers/base.py, tools/watchdog.py).

The servers are this test's own, on 127.0.0.1, and every login is made up. Nothing else is asked: a connection to any other address is
written down and refused."""
import contextlib
import json
import logging
import os
import runpy
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from gexpro import trade_stream
from gexpro.__main__ import main as app
from gexsys import helper
from gexsys.__main__ import main as engine
from gexsys.logfmt import UtcFormatter
from gexsys.providers import base, lse, lse_stream, moomoo, tradier, tradier_raw
from tools import check, probe_sources, verify_basis, verify_edge, verify_math, verify_quant, watchdog

ROOT = Path(__file__).resolve().parents[1]
LOGIN, OTHER = "made-up-login-4711-of-this-test", "another-made-up-one-0815-of-this-test"      # the second holds the start of the first
CLEAN = {k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", "GEX_NO_LSE", "GEX_TRADIER", "GEX_LSE", "TRADIER_KEY", "LSE_KEY")}


class NoWait:
    def wait(self):
        pass


class Site:
    """A web server on 127.0.0.1 with one answer for everything, (status, headers, body), or a function of the path that gives one."""

    def __init__(self, answer):
        self.asked, site = [], self                # [(method, path, headers)]

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                site.asked.append((self.command, self.path, self.headers))
                status, head, body = answer(self.path) if callable(answer) else answer
                self.send_response(status)
                for k, v in {**head, "Content-Length": str(len(body))}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)
            do_POST = do_GET

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        self.port = self.server.server_port
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        for own in (mock.patch.dict(os.environ, CLEAN, clear=True), mock.patch.dict(base._LOGINS, clear=True)):
            own.start()
            self.addCleanup(own.stop)
        urllib.request.install_opener(None)        # Python's own, whatever ran before
        self.addCleanup(urllib.request.install_opener, None)

    def site(self, answer=(200, {}, b"{}")):
        s = Site(answer)
        self.addCleanup(s.close)
        return s

    def start_app(self):
        """The app's own start, as far as the first command that needs nothing."""
        with mock.patch("gexpro.cloud_capture.trigger_plan", return_value=(0, None)), mock.patch("gexsys.logfmt.basic"), mock.patch("builtins.print"):
            self.assertEqual(app(["--env-file", str(self.tmp / "none"), "cloud-next"]), 0)


class TheLoginStaysHome(Case):
    """Each request with a login, to a server that sends it on to another one: the other one gets the request and no login."""

    def setUp(self):
        super().setUp()
        self.other = self.site((200, {}, b'{"stream": {"sessionid": "x"}}'))

    def home(self, code=302):
        return self.site((code, {"Location": self.other.url + "/elsewhere"}, b""))

    def check(self, home, header, value):
        self.assertEqual(home.asked[0][2].get(header), value)                 # it went where it belongs
        self.assertEqual([path for _, path, _ in self.other.asked], ["/elsewhere"])
        self.assertNotIn(LOGIN, str(self.other.asked[0][2]))
        self.other.asked.clear()

    def test_tradier(self):
        for code in (301, 302, 303, 307, 308):
            home = self.home(code)
            with mock.patch.object(tradier, "BASE", home.url):
                tradier.TradierProvider(token=LOGIN, limiter=NoWait())._get("/markets/quotes", symbols="SPY")
            self.check(home, "Authorization", f"Bearer {LOGIN}")

    def test_tradiers_stream(self):
        home = self.home()
        with mock.patch.object(trade_stream, "SESSION_URL", home.url + "/session"):
            trade_stream.TradeStream(self.tmp, key=lambda: LOGIN, limiter=NoWait())._session()
        self.check(home, "Authorization", f"Bearer {LOGIN}")

    def test_lse(self):
        home = self.home()
        with mock.patch.object(lse, "HOST", home.url):
            lse.LseClient(key=LOGIN, cache_dir=None).get("/v3/usage")
        self.check(home, "X-API-Key", LOGIN)

    def test_the_watchdogs(self):
        home = self.home()
        with mock.patch.object(watchdog, "API", home.url):
            watchdog.GitHub("o/r", LOGIN).call("GET", "/issues")
        self.check(home, "Authorization", f"Bearer {LOGIN}")

    def test_the_watchdogs_goes_along_inside_githubs_own_address(self):
        """GitHub answers the old name of a renamed repository with a redirect inside its API."""
        moved = {"/repos/o/old/issues": "/repositories/1/issues", "/repos/o/away/issues": self.other.url + "/elsewhere"}
        home = self.site(lambda path: (301, {"Location": moved[path]}, b"") if path in moved else (200, {}, b"[]"))
        with mock.patch.object(watchdog, "API", home.url), mock.patch.object(watchdog.InsideApi, "public", return_value=True):      # this test's servers are on this PC
            with mock.patch.object(watchdog, "stamp_age", return_value=timedelta(0)), mock.patch("builtins.print"), mock.patch.object(sys, "argv", ["watchdog.py"]), \
                    mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "o/r", "GITHUB_TOKEN": LOGIN}):
                watchdog.main()                    # its start
            home.asked.clear()
            self.assertEqual(watchdog.GitHub("o/old", LOGIN).call("GET", "/issues"), [])
            self.assertEqual([(path, h.get("Authorization")) for _, path, h in home.asked],
                             [("/repos/o/old/issues", f"Bearer {LOGIN}"), ("/repositories/1/issues", f"Bearer {LOGIN}")])
            home.asked.clear()
            watchdog.GitHub("o/away", LOGIN).call("GET", "/issues")
        self.check(home, "Authorization", f"Bearer {LOGIN}")

    def test_githubs_own_address_is_that_host_and_no_longer_name(self):
        req = urllib.request.Request(watchdog.API + "/repos/o/r")
        req.add_unredirected_header("Authorization", f"Bearer {LOGIN}")
        goes = lambda to: watchdog.InsideApi().redirect_request(req, None, 301, "Moved", {}, to).get_header("Authorization")
        self.assertEqual(goes("https://api.github.com/repositories/1"), f"Bearer {LOGIN}")
        for to in ("https://api.github.com.example.com/x", "https://api.github.com:8443/x", "https://github.com/x", "https://example.com/https://api.github.com/x"):
            self.assertIsNone(goes(to), to)

    def test_no_request_has_one_among_the_headers_that_go_along(self):
        for folder in ("gexpro", "gexsys", "feeds", "briefings", "trackrecord", "tools", ".github"):
            for f in (ROOT / folder).rglob("*.py"):
                self.assertNotRegex(f.read_text(encoding="utf-8"), r"(?i)Request\((?:[^()]|\([^()]*\))*(authorization|bearer|cookie|api.key)", f.name)


class RedirectsOfPublicReads(Case):
    """A redirect leads to a name on the internet, by https, or nowhere."""
    FOLLOWED = {"https://www.example.com/x": ("www.example.com", 443), "https://example.com:8443/x?y=1": ("example.com", 8443), "https://WWW.Example.Com./": ("WWW.Example.Com.", 443),
                "https://10.example.com/": ("10.example.com", 443), "https://localhost.example.com/": ("localhost.example.com", 443),
                "https://xn--bcher-kva.example/": ("xn--bcher-kva.example", 443), "https://local-news.example.co.uk/": ("local-news.example.co.uk", 443)}
    NOT_HTTPS = ("http://www.example.com/x", "//www.example.com/x", "/y", "ftp://127.0.0.1/x")      # the third: on, at the plain http address of this test
    THIS_PC = ("localhost", "LocalHost:8765", "localhost.", "app.localhost", "localhost.localdomain", "127.0.0.1", "127.0.0.1:8765", "127.9.9.9", "127.1", "127.0.0.1.",
               "2130706433", "0x7f000001", "0x7f.0.0.1", "0177.0.0.1", "127.0.0.0x1", "127.0.0.%31", "%6c%6f%63%61%6c%68%6f%73%74", "%EF%BC%91%EF%BC%92%EF%BC%97.0.0.1",
               "0.0.0.0", "0", "[::1]", "[::]", "[::ffff:127.0.0.1]", "[0:0:0:0:0:0:0:1]:8765", "www.example.com@127.0.0.1", "www.example.com%2F@127.0.0.1", "")
    PRIVATE = ("10.1.2.3", "172.16.0.1", "172.31.255.254", "192.168.1.1", "192.168.257", "0xc0a80101", "169.254.169.254", "[fe80::1]", "[fc00::1]", "[fd12:3456::1]",
               "[::ffff:192.168.1.1]", "router", "nas.local", "box.lan", "box.l%EF%BD%81n", "files.internal", "printer.home.arpa")

    def goes_to(self, location: str) -> list:
        """The addresses this PC would connect to next, when a public read is answered with a redirect to `location`."""
        home, asked, real = self.site((302, {"Location": location}, b"")), [], socket.create_connection

        def connect(address, *a, **k):
            asked.append(address)
            if address == ("127.0.0.1", home.port):
                return real(address, *a, **k)
            raise OSError("not in a test")
        with mock.patch.object(socket, "create_connection", connect):
            try:
                urllib.request.urlopen(home.url, timeout=5).close()
            except urllib.error.HTTPError as e:    # what the callers know to handle
                self.assertEqual(e.code, 302)
                e.close()
            except urllib.error.URLError as e:
                self.assertIn("not in a test", str(e))
        return asked[1:]

    def test_only_by_https(self):
        self.start_app()
        self.assertEqual({x: self.goes_to(x) for x in self.NOT_HTTPS}, dict.fromkeys(self.NOT_HTTPS, []))

    def test_never_to_this_pc_or_a_private_network_however_it_is_written(self):
        self.start_app()
        for host in self.THIS_PC + self.PRIVATE:
            with self.subTest(host):
                self.assertEqual(self.goes_to(f"https://{host}/x"), [])

    def test_to_a_name_on_the_internet_it_goes_on(self):
        self.start_app()
        self.assertEqual({x: self.goes_to(x) for x in self.FOLLOWED}, {x: [to] for x, to in self.FOLLOWED.items()})

    def test_every_program_starts_with_it(self):
        """The engine's own commands, what GitHub's workflows run besides the app, and the recounts. The app itself: start_app."""
        script = lambda name: lambda: runpy.run_path(str(ROOT / "tools" / f"{name}.py"))
        starts = {"gexsys": lambda: engine(["--env-file", str(self.tmp / "none"), "replay", "--market", "NQ", "--root", str(self.tmp)]), "watchdog": watchdog.main,
                  "probe_sources": probe_sources.main, "probe_vix": script("probe_vix"), "check": check.site, "verify_math": verify_math.fetch_all,
                  "verify_track": script("verify_track"), "verify_basis": verify_basis.main, "verify_edge": verify_edge.main, "verify_quant": verify_quant.main}
        env = {"GITHUB_REPOSITORY": "o/r", "GITHUB_TOKEN": LOGIN, "GITHUB_ACTIONS": "true", "LOCALAPPDATA": str(self.tmp)}
        off = OSError("not in a test")
        for name, start in starts.items():
            urllib.request.install_opener(None)
            with mock.patch.object(urllib.request, "urlopen", side_effect=off), mock.patch.object(verify_basis, "sweep", side_effect=off), mock.patch.object(verify_edge, "made_up", side_effect=off), \
                    mock.patch.object(verify_quant, "base", side_effect=off), \
                    mock.patch.dict(os.environ, env), mock.patch.object(sys, "argv", [name]), mock.patch("gexsys.logfmt.basic"), mock.patch("builtins.print"), \
                    contextlib.suppress(OSError, AttributeError):      # stopped at its first step; a captured stdout has no reconfigure
                start()
            with self.subTest(name):
                self.assertEqual((self.goes_to("https://127.0.0.1:9/x"), self.goes_to("https://www.example.com/x")), ([], [("www.example.com", 443)]))
        for f in (ROOT / "tools").glob("*.py"):    # a new one that asks an outside address itself belongs in the list above
            text = f.read_text(encoding="utf-8")
            self.assertTrue(f.stem in starts or "urlopen" not in text or "https://" not in text, f.name)

    def test_so_does_the_process_for_long_calculations(self):
        home = self.site((302, {"Location": "https://127.0.0.1:9/x"}, b""))
        with self.assertRaisesRegex(RuntimeError, "moved to https://127.0.0.1:9, which is not followed"):
            helper.once("urllib.request:urlopen", home.url)

    def test_it_is_the_same_urlopen_as_before(self):
        """Tradier's chains are asked for three at a time only through it, and a replay closes the network by taking its place."""
        before = urllib.request.urlopen
        self.start_app()
        self.assertIs(urllib.request.urlopen, before)
        self.assertEqual(tradier.TradierProvider(token=LOGIN).at_once, tradier.AT_ONCE)
        for close, said in (("from gexpro import day_replay\nday_replay.fence(lambda url: b'saved')", "saved"), ("from tools import parity\nparity.guard()", "parity: network blocked")):
            code = ("import urllib.request\nfrom gexsys.providers.base import guard_redirects\nguard_redirects()\n" + close +
                    "\ntry:\n    print(urllib.request.urlopen('https://a.example/x', timeout=3).read().decode())\nexcept Exception as e:\n    print(e)")
            out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(out.stdout.strip(), said, out.stderr)


class AServersOwnWords(Case):
    """A server that repeats the login in its answer: [key] stands there in all that is shown, logged or kept."""

    def setUp(self):
        super().setUp()
        os.environ.update(TRADIER_KEY=LOGIN, LSE_KEY=OTHER)

    def clean(self, *texts):
        for text in map(str, texts):
            for login in (LOGIN, OTHER):
                self.assertNotIn(login[:8], text)

    def refused(self, body: bytes, folder="raw"):
        """(what Tradier's refusal becomes, its answer as it is kept) when the server says `body`."""
        home, store = self.site((401, {}, body)), tradier_raw.RawStore(self.tmp / folder)
        with mock.patch.object(tradier, "BASE", home.url), self.assertRaises(base.AuthError) as e:
            tradier.TradierProvider(limiter=NoWait(), raw=store)._get("/markets/quotes", symbols="SPY")
        return e.exception, tradier_raw.read(next((self.tmp / folder).rglob("*.gz")))[1]

    def test_tradiers_refusal(self):
        said, kept = self.refused(json.dumps({"fault": {"faultstring": f"Invalid Access Token: {LOGIN}!"}}).encode())
        self.assertEqual(str(said), "HTTP 401: Tradier refused the key (Invalid Access Token: [key]!)")
        self.clean(repr(said), kept)
        self.assertEqual(json.loads(kept), {"fault": {"faultstring": "Invalid Access Token: [key]!"}})
        said, _ = self.refused(json.dumps({"fault": {"faultstring": "x" * 100 + " " + LOGIN}}).encode(), "cut")
        self.assertEqual(str(said), f"HTTP 401: Tradier refused the key ({'x' * 100} [key])")      # cut off inside the login

    def test_a_refusal_without_one_is_kept_byte_for_byte(self):
        body = b'\xff\x00 {"fault": "Invalid Access Token"}\r\n\xe9'
        self.assertEqual(self.refused(body)[1], body)

    def test_tradiers_stream(self):
        home = self.site((200, {}, json.dumps({"stream": {"sessionid": OTHER}}).encode()))
        line = mock.Mock(**{"recv.return_value": json.dumps({"error": f"session {OTHER} of {LOGIN} has ended"})})
        s = trade_stream.TradeStream(self.tmp, limiter=NoWait(), connect=lambda url: line, clock=lambda: datetime(2026, 12, 22, 15, tzinfo=timezone.utc).timestamp())
        s.symbols["NDX"] = ["QQQ261222C00668000"]
        with mock.patch.multiple(s, _pick=mock.DEFAULT, heard=mock.DEFAULT, past=mock.DEFAULT), mock.patch.object(trade_stream, "SESSION_URL", home.url), \
                self.assertLogs("gexpro.trade_stream") as logs:
            s.turn(0)
        self.assertEqual(s.why, "OSError: Tradier: session [key] of [key] has ended")
        with mock.patch.object(s, "look", side_effect=OSError(f"no quote for {LOGIN}")):
            s.look_turn()
        self.assertTrue(s.look_why.endswith("OSError: no quote for [key]"), s.look_why)
        self.clean(s.row(s._now()), *logs.output)

    def test_lses_stream(self):
        at, said = datetime(2026, 12, 1, 19, 30, tzinfo=timezone.utc), []
        for last in ({"type": "error", "code": "INVALID_KEY", "message": f"no account for {OTHER}"}, lse_stream.Closed(f"closed by the server (1008: {OTHER} is not known)")):
            line = mock.Mock(received=0, **{"recv.side_effect": [last if isinstance(last, Exception) else json.dumps(last)]})
            s = lse_stream.LiveStream(cache=self.tmp, connect=lambda: line, clock=at.timestamp, sleep=lambda s: None)
            s._turn(5.0)
            said.append(s.reason)
            self.clean(s.latest()[1], s.health_row())
        self.assertEqual(said, ["LSE refused: INVALID_KEY no account for [key]; stopped until tomorrow",
                                "connection lost (Closed: closed by the server (1008: [key] is not known))"])

    def test_moomoos(self):
        scope, words, renew = ["quote:read"], [f"{LOGIN} has ended"], [{"refresh_token": OTHER}]
        home = self.site(lambda path: (201, {}, b'{"client_id": "c"}') if path == moomoo.REGISTER else
                         (200, {}, json.dumps({"access_token": LOGIN, "scope": scope[0], **renew[0]}).encode()) if path == moomoo.TOKEN else
                         (500, {}, json.dumps({"code": words[0]}).encode()))
        api, again = moomoo.Moomoo(self.tmp, home.url), moomoo.Moomoo(self.tmp, home.url)      # the second: as after a restart, with the kept login alone
        self.addCleanup(api._hang_up)
        self.addCleanup(again._hang_up)
        sign_in = lambda: api.start("http://localhost:1/x") and api.finish(api._asked["state"], "code")
        sign_in()
        with self.assertRaises(moomoo.Wait) as e:
            api.book("QQQ")
        self.assertEqual(str(e.exception), "moomoo answered 500 ([key] has ended)")
        words[0], renew[0] = f"{OTHER} has ended", {}      # the one that renews is only sent now, and does not come back
        base._LOGINS.clear()
        with self.assertRaises(moomoo.Wait) as e:
            again.book("QQQ")
        self.assertEqual(str(e.exception), "moomoo answered 500 ([key] has ended)")
        scope[0], renew[0] = f"quote:read trade:read {LOGIN}", {"refresh_token": OTHER}
        with self.assertRaises(moomoo.Refused) as e:
            sign_in()
        self.clean(e.exception)

    def test_what_is_taken_out(self):
        for what, login in (("a", "one-service.first-11"), ("b", "one-service.second-22-and-longer"), ("c", "short"), ("a", "one-service.third-33")):      # the newest of each name
            self.assertEqual(base.remember_login(what, login), login)
        for text, left in (("", ""), ("no login, a short one", "no login, a short one"), ("one-service.third-33", "[key]"), ("xone-service.third-33x one-service.third-33", "x[key]x [key]"),
                           ("one-service.second-22-and-longer.", "[key]."), ("cut: one-service.second-2", "cut: [key]"), ("cut: one-serv", "cut: [key]"), ("cut: one-ser", "cut: one-ser")):
            self.assertEqual(base.without_logins(text), left)
        base.remember_login("d", "made/up+login-4711=")
        for written in ("made/up+login-4711=", "made%2Fup%2Blogin-4711%3D", "made%2fup%2blogin-4711%3d", "made\\/up+login-4711="):      # as it is, in an address, in JSON
            self.assertEqual(base.without_logins(f"no account for {written}."), "no account for [key].")

    def test_every_log_line(self):
        lse.read_key()
        try:
            raise ValueError(f"no account for {OTHER}")
        except ValueError:
            r = logging.LogRecord("gexsys.x", logging.WARNING, __file__, 1, "the server said: %s", (f"{OTHER}, {OTHER[:20]}",), sys.exc_info())
        text = UtcFormatter().format(r)
        self.clean(text)
        self.assertEqual(json.loads(text)["msg"], "the server said: [key], [key]")
        self.assertTrue(json.loads(text)["exc"].endswith("ValueError: no account for [key]"))


if __name__ == "__main__":
    unittest.main()
