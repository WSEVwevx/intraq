"""The local server answers only requests addressed to this PC (gexpro/server.py _local): a web page that points its own
name at 127.0.0.1 (DNS rebinding) must not read the levels or start an action. And it answers only INTRAQ's own pages and who is no page
at all (from_elsewhere)."""
import http.client
import inspect
import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

from gexpro import server
from gexpro.__main__ import main
from gexsys.providers import base

FOR_ITS_OWN = ("SAMEORIGIN", "frame-ancestors 'self'; object-src 'none'; base-uri 'self'; form-action 'self'")           # what every page says of itself


class TheAddress(unittest.TestCase):
    def test_the_app_listens_on_this_pc_when_nobody_names_an_address(self):
        self.assertEqual(inspect.signature(server.bind).parameters["host"].default, "127.0.0.1")
        for start in (["serve", "--auto"], ["--log-level", "WARNING", "serve", "--auto", "--window"]):                # START.bat, the icon
            with mock.patch.object(server, "bind", side_effect=InterruptedError) as b, self.assertRaises(InterruptedError):
                main(start)
            b.assert_called_once_with("127.0.0.1", 8765)


class LocalOnly(unittest.TestCase):
    def setUp(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler([]))
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def status(self, host, method="GET", path="/api/heartbeat"):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            c.putrequest(method, path, skip_host=True)
            if host is not None:
                c.putheader("Host", host)
            c.endheaders()
            return c.getresponse().status
        finally:
            c.close()

    def test_this_pc_by_name(self):
        for h in (f"127.0.0.1:{self.port}", f"localhost:{self.port}", "LOCALHOST", None):
            self.assertEqual(self.status(h), 200, h)

    def test_any_other_name_is_refused(self):
        for h in ("evil.example", f"evil.example:{self.port}", "127.0.0.1.evil.example", "localhost.evil.example:8765"):
            self.assertEqual(self.status(h), 403, h)
            self.assertEqual(self.status(h, path="/"), 403, h)
            self.assertEqual(self.status(h, "POST", "/api/mathcheck/run"), 403, h)


LINK = (("navigate", "document"), ("navigate", "empty"))                 # a click on one; "empty" when it came by way of the page's service worker
THE_APP = ("/", "/?m=ES", "/index.html", "/api/order-book/signed-in?code=1")


def asks(site, mode="no-cors", dest="script") -> dict:
    """What a browser says with a request: whose page asks, how, and what for."""
    return {"Sec-Fetch-Site": site, "Sec-Fetch-Mode": mode, "Sec-Fetch-Dest": dest}


class WhoIsAnswered(unittest.TestCase):
    def setUp(self):
        self.reached = []

        class Part:
            name = "part"
            routes = lambda part: {"/api/made-up": self.reach, "/api/order-book/signed-in": self.reach}
            actions = lambda part: {"/api/made-up/start": self.reach}
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler([Part()]))
        self.port = self.httpd.server_port
        threading.Thread(target=self.httpd.serve_forever, args=(.02,), daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def reach(self, q):
        self.reached.append(q)
        return 200, {"a": 1}

    def ask(self, path, headers=None, method="GET"):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.request(method, path, headers=headers or {})
            r = c.getresponse()
            return r.status, r.headers, r.read().decode("utf-8")
        finally:
            c.close()

    def start(self, **headers):
        return self.ask("/api/made-up/start", {server.ACTION_HEADER: "1"} | headers, "POST")[0]

    def test_its_own_pages_and_who_is_no_page(self):
        own = {"Origin": f"http://127.0.0.1:{self.port}"}
        for h in ({}, own, asks("none", *LINK[0]), asks("none", *LINK[1]), asks("same-origin"), asks("same-origin", "cors", "empty") | own, asks("same-origin", *LINK[0]), asks("same-origin", "navigate", "iframe")):
            for path in (*THE_APP, "/js/core.js", "/sw.js", "/api/heartbeat", "/api/made-up"):
                self.assertEqual(self.ask(path, h)[0], 200, (path, h))
            self.assertEqual(self.start(**h), 200, h)
        for name in ("127.0.0.1", "localhost"):
            self.assertEqual(self.ask("/api/made-up", {"Host": f"{name}:{self.port}", "Origin": f"http://{name}:{self.port}"})[0], 200, name)

    def test_in_a_browser_who_is_no_page_gets_an_answer_to_a_visit_only(self):
        for how in (("cors", "empty"), ("no-cors", "empty"), ("no-cors", "script"), ("same-origin", "empty"), ("navigate", "iframe"), ("websocket", "websocket")):
            for path in (*THE_APP, "/js/core.js", "/dev", "/api/heartbeat", "/api/made-up"):
                self.assertEqual(self.ask(path, asks("none", *how))[0], 403, (how, path))
            self.assertEqual(self.start(**asks("none", *how)), 403, how)
        self.assertEqual(self.reached, [])

    def test_a_number_that_is_not_finite_is_null(self):
        for bad in (float("inf"), float("-inf"), float("nan")):
            self.reach = lambda q: (200, {"a": [bad, 1.5], "b": {"c": bad}, "d": "Infinity"})
            self.httpd.RequestHandlerClass = server.make_handler([type("Part", (), {"name": "part", "routes": lambda part: {"/api/odd": self.reach}, "actions": lambda part: {"/api/odd/start": self.reach}})()])
            self.assertEqual(json.loads(self.ask("/api/odd")[2], parse_constant=self.fail), {"a": [None, 1.5], "b": {"c": None}, "d": "Infinity"})
            self.assertEqual(json.loads(self.ask("/api/odd/start", {server.ACTION_HEADER: "1"}, "POST")[2], parse_constant=self.fail)["a"], [None, 1.5])

    def test_an_error_that_reaches_a_page_holds_no_login(self):
        login = "made-up/login-0123456789"

        def fails(q):
            raise OSError(f"no answer to {login}, it said")
        self.httpd.RequestHandlerClass = server.make_handler([type("Part", (), {"name": "part", "routes": lambda part: {"/api/odd": fails}, "actions": lambda part: {"/api/odd/start": fails}})()])
        with mock.patch.dict(base._LOGINS, clear=True), self.assertLogs("gexsys", "ERROR") if server.log.name.startswith("gexsys") else self.assertLogs(server.log, "ERROR"):
            base.remember_login("a test", login)
            for path, h, method in (("/api/odd", {}, "GET"), ("/api/odd/start", {server.ACTION_HEADER: "1"}, "POST")):
                code, _, text = self.ask(path, h, method)
                self.assertEqual((code, json.loads(text)), (500, {"error": "OSError: no answer to [key], it said"}))

    def test_a_page_of_another_site_gets_no_answer(self):
        for site in ("cross-site", "same-site"):                         # same-site: another port of this PC
            for how in (("no-cors", "script"), ("no-cors", "image"), ("cors", "empty"), ("navigate", "iframe"), ("navigate", "object"), ("same-origin", "empty")):
                for path in (*THE_APP, "/js/core.js", "/sw.js", "/dev", "/dev/was/now/", "/api/heartbeat", "/api/made-up", "/nothing"):
                    self.assertEqual(self.ask(path, asks(site, *how))[0], 403, (site, how, path))
                self.assertEqual(self.start(**asks(site, *how)), 403, (site, how))
        self.assertEqual(self.reached, [])

    def test_a_link_on_another_site_leads_to_the_app_only(self):
        for site in ("cross-site", "same-site"):
            for how in LINK:
                for path in THE_APP:
                    self.assertEqual(self.ask(path, asks(site, *how))[0], 200, (site, how, path))
                self.reached.clear()
                for path in ("/dev", "/dev/", "/dev/looks/one.html", "/dev/was/now/", "/js/core.js", "/sw.js", "/api/made-up", "/api/order-book/signed-in/", "/index.html/"):
                    self.assertEqual(self.ask(path, asks(site, *how))[0], 403, (site, how, path))
                self.assertEqual(self.reached, [])

    def test_what_a_browser_loads_ahead_gets_no_answer(self):
        for purpose in ("prefetch", "prefetch;prerender", "prefetch;anonymous-client-ip"):
            for h in ({}, asks("none", *LINK[0]), asks("none", *LINK[1]), asks("same-origin", *LINK[0]), asks("cross-site", *LINK[0])):
                for path in (*THE_APP, "/dev", "/js/core.js", "/api/made-up"):
                    self.assertEqual(self.ask(path, h | {"Sec-Purpose": purpose})[0], 403, (purpose, h, path))
        self.assertEqual(self.reached, [])
        self.assertEqual(self.ask("/", asks("none", *LINK[0]))[0], 200)                # the visit itself

    def test_the_page_that_asks_has_this_very_address(self):
        line = {"Upgrade": "websocket", "Connection": "Upgrade", "Sec-WebSocket-Version": "13", "Sec-WebSocket-Key": "a" * 22 + "=="}
        for origin in ("http://example.com", f"http://example.com:{self.port}", f"https://127.0.0.1:{self.port}", f"http://localhost:{self.port}", f"http://127.0.0.1:{self.port + 1}", "http://127.0.0.1", "null", ""):
            for h in ({}, line, asks("same-origin", "cors", "empty"), asks("cross-site", *LINK[0])):
                for path in ("/", "/js/core.js", "/api/made-up"):
                    self.assertEqual(self.ask(path, h | {"Origin": origin})[0], 403, (origin, path, h))
            self.assertEqual(self.start(Origin=origin), 403, origin)
        self.assertEqual(self.reached, [])

    def test_a_refusal_is_one_plain_sentence(self):
        code, head, text = self.ask("/dev", asks("cross-site", *LINK[0]))
        self.assertEqual((code, head["Content-Type"], text), (403, "text/plain; charset=utf-8", "INTRAQ answers only its own pages. Type the address yourself."))

    def test_every_answer_is_for_its_own_pages_and_every_page_for_its_own_frames(self):
        for path, h, page in (("/", {}, True), ("/index.html", {}, True), ("/js/core.js", {}, False), ("/api/made-up", {}, False), ("/nothing", {}, False), ("/", asks("cross-site"), False)):
            head = self.ask(path, h)[1]
            self.assertEqual(head["Cross-Origin-Resource-Policy"], "same-origin", path)
            self.assertEqual((head["X-Frame-Options"], head["Content-Security-Policy"]), FOR_ITS_OWN if page else (None, None), path)
            self.assertEqual(head["Cross-Origin-Opener-Policy"], "same-origin-allow-popups" if page else None, path)


if __name__ == "__main__":
    unittest.main()
