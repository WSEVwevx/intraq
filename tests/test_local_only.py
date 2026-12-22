"""The local server answers only requests addressed to this PC (gexpro/server.py _local): a web page that points its own
name at 127.0.0.1 (DNS rebinding) must not read the levels or start an action."""
import http.client
import threading
import unittest
from http.server import ThreadingHTTPServer

from gexpro import server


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


if __name__ == "__main__":
    unittest.main()
