"""The app's server lets a burst of connections wait (22 Dec 2026). Python's default queue is 5: a page with Sandbox tiles
opened more at once, Windows refused the rest while a pass was being worked out, and the page said "Can't reach the INTRAQ
service on this PC" with the service running."""
import http.server
import socket
import unittest

from gexpro.server import ExclusiveHTTPServer


class ABurstOfConnections(unittest.TestCase):
    def test_forty_wait_while_the_server_is_busy(self):
        s = ExclusiveHTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)     # bound, not serving: fully busy
        self.addCleanup(s.server_close)
        for i in range(40):
            c = socket.create_connection(s.server_address, timeout=1)       # with 5 waiting places the 7th fails
            self.addCleanup(c.close)


if __name__ == "__main__":
    unittest.main()
