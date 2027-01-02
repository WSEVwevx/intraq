"""The desktop app window (gexpro/window.py) and the server's heartbeat and idle stop (gexpro/server.py).

No browser, no real port beyond an ephemeral one on 127.0.0.1, no network."""
import json
import os
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from gexpro import server, window
from gexsys.component import GexComponent
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Beats(unittest.TestCase):
    def test_idle_only_after_the_limit(self):
        c = Clock()
        b = server.Beats(clock=c)
        self.assertFalse(b.idle(180))                    # never beaten: watch_idle starts the clock itself
        b.beat()
        c.t += 180
        self.assertFalse(b.idle(180))
        c.t += 0.5
        self.assertTrue(b.idle(180))
        b.beat()
        self.assertFalse(b.idle(180))

    def test_the_limit_outlasts_a_throttled_window(self):
        # a minimised window's timers may fire once a minute; 15 s beats then arrive every 60 s at worst
        self.assertGreaterEqual(server.IDLE_EXIT, 3 * 60)


class Busy(unittest.TestCase):
    def test_busy_components_hold_the_stop(self):
        class C:
            def __init__(self, b):
                self.b = b

            def busy(self):
                return self.b
        self.assertFalse(server.busy([C(False), object()]))
        self.assertTrue(server.busy([C(False), C(True)]))

    def test_every_part_of_the_app_answers_whether_it_is_busy(self):
        """30 Dec 2026: a part of the app kept a set under this name. The idle check failed every five seconds, and with its
        last window closed the app would never have ended. With Tradier's own parts too: they exist only on the owner's PC."""
        from gexpro import components
        from gexsys import config
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp, "GEX_NO_LSE": "1", "GITHUB_ACTIONS": ""}), \
                mock.patch.object(components, "tradier_series_on", lambda: True):
            parts = components.default_components([config.load(ROOT / "configs/free_nq.json")])
            self.assertIn("zero-causes", {c.name for c in parts})
            for c in parts:
                self.assertIn(server.busy([c]), (True, False), c.name)

    def test_the_gex_component_is_busy_while_a_worker_steps(self):
        g = GexComponent.__new__(GexComponent)
        w = type("W", (), {"stepping": False})()
        g.workers = {"NQ": w}
        self.assertFalse(g.busy())
        w.stepping = True
        self.assertTrue(g.busy())

    def test_a_step_marks_itself(self):
        from gexsys.service import MarketWorker
        seen = []
        w = MarketWorker.__new__(MarketWorker)
        w._step = lambda *a, **k: seen.append(w.stepping)
        w.step()
        self.assertEqual(seen, [True])
        self.assertFalse(w.stepping)

        def boom(*a, **k):
            raise RuntimeError("x")
        w._step = boom
        with self.assertRaises(RuntimeError):
            w.step()
        self.assertFalse(w.stepping)                     # a failed step never holds the stop forever

    def test_the_catch_up_is_busy_while_it_runs(self):
        from gexpro.catchup import CatchUpComponent
        c = CatchUpComponent(workers=dict, fetch=False)
        self.assertFalse(c.busy())
        with c._lock:
            self.assertTrue(c.busy())


class Serve(unittest.TestCase):
    def start(self, components, beats):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(components, beats))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        return httpd

    def test_the_heartbeat_route(self):
        c = Clock()
        b = server.Beats(clock=c)
        httpd = self.start([], b)
        self.addCleanup(httpd.shutdown)
        url = f"http://127.0.0.1:{httpd.server_address[1]}/api/heartbeat"
        with urllib.request.urlopen(url, timeout=5) as r:
            self.assertEqual(json.loads(r.read()), {"ok": True})
        self.assertEqual(b.last, 1000.0)

    def test_the_idle_stop_waits_for_busy_then_stops(self):
        c = Clock()
        b = server.Beats(clock=c)
        state = {"busy": True}
        comp = type("C", (), {"busy": lambda self: state["busy"], "routes": lambda self: {}})()
        httpd = self.start([comp], b)
        t = server.watch_idle(httpd, [comp], b, after=10, every=0.02, hold=lambda: False)
        c.t += 11                                         # idle, but busy: keeps serving
        time.sleep(0.15)
        self.assertTrue(t.is_alive())
        state["busy"] = False
        t.join(5)
        self.assertFalse(t.is_alive())                    # shutdown() returned: serve_forever has ended

    def test_a_window_that_never_beats_still_ends_it(self):
        c = Clock()
        b = server.Beats(clock=c)
        httpd = self.start([], b)
        t = server.watch_idle(httpd, [], b, after=10, every=0.02, hold=lambda: False)
        self.assertEqual(b.last, 1000.0)                  # the clock started with the watch
        c.t += 11
        t.join(5)
        self.assertFalse(t.is_alive())


    def test_no_stop_near_the_session_without_a_window(self):
        # 1 Dec: the app stopped mid-session 3 minutes after its window closed; the 09:30 freeze and the live stream
        # need it running from 05:00 ET to 30 min after the close
        c = Clock()
        b = server.Beats(clock=c)
        hold = {"on": True}
        httpd = self.start([], b)
        t = server.watch_idle(httpd, [], b, after=10, every=0.02, hold=lambda: hold["on"])
        c.t += 11
        time.sleep(0.15)
        self.assertTrue(t.is_alive())
        hold["on"] = False                                # the session is over: the idle stop applies again
        t.join(5)
        self.assertFalse(t.is_alive())


class Start(unittest.TestCase):
    """serve(): the first screen never waits for the parts that go out to the network (26 Dec 2026)."""

    @staticmethod
    def part(name, path, start=lambda: None):
        return type("C", (), {"name": name, "routes": lambda self: {path: lambda q: (200, [name])}, "start": lambda self: start(),
                              "stop": lambda self: None, "sources": lambda self: []})()

    def run_app(self, components, fails=False):
        self.addCleanup(sys.setswitchinterval, sys.getswitchinterval())
        httpd, out = server.bind("127.0.0.1", 0), {}

        def run():
            try:
                server.serve(components, httpd)
            except Exception as e:                       # noqa: BLE001 - handed to the test
                out["error"] = e
        with mock.patch("gexpro.awake.start"), mock.patch("feeds.hostswitch.install"), mock.patch("builtins.print"):
            t = threading.Thread(target=run, daemon=True)
            t.start()
            url = f"http://127.0.0.1:{httpd.server_address[1]}"
            if fails:
                t.join(5)
            else:
                with urllib.request.urlopen(url + "/api/heartbeat", timeout=5):
                    pass                                 # serving: the patches above have done their work
        self.addCleanup(httpd.server_close)
        return httpd, url, t, out

    def get(self, url):
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_answers_get_their_turn_beside_a_computing_pass(self):
        self.run_app([self.part("gex", "/api/all")])
        self.assertAlmostEqual(sys.getswitchinterval(), server.TURN_S)
        with mock.patch.object(server, "ctypes", object()):           # not Windows: the clock step is left alone
            server.short_turns()

    def test_the_first_screen_answers_while_a_slow_part_still_starts(self):
        gate, order = threading.Event(), []
        parts = [self.part("gex", "/api/all", lambda: order.append("gex")),
                 self.part("catchup", "/api/slow", lambda: (gate.wait(5), order.append("catchup"))),
                 self.part("trackrecord", "/api/record", lambda: order.append("trackrecord")),
                 self.part("about", "/api/about", lambda: order.append("about"))]
        httpd, url, t, _ = self.run_app(parts)
        self.addCleanup(httpd.shutdown)
        self.assertEqual(self.get(url + "/api/all"), (200, ["gex"]))
        self.assertEqual(self.get(url + "/api/about"), (200, ["about"]))         # after the slow one in the list, started before it
        with mock.patch.object(server, "READY_WAIT_S", 0.05):
            code, body = self.get(url + "/api/record")                           # reads what the slow one may still rebuild
        self.assertEqual((code, "not ready yet" in body["why"]), (503, True))
        self.assertEqual(order, ["gex", "about"])
        got = {}
        late = threading.Thread(target=lambda: got.update(r=self.get(url + "/api/record")))
        late.start()                                                             # asked while it still starts: it waits, then answers
        gate.set()
        late.join(5)
        self.assertEqual(got["r"], (200, ["trackrecord"]))
        self.assertEqual(order, ["gex", "about", "catchup", "trackrecord"])      # the records still start after the catch-up

    def test_a_part_that_cannot_start_ends_the_app_with_its_error(self):
        def fail():
            raise ValueError("duplicate worker")
        _, _, t, out = self.run_app([self.part("gex", "/api/all"), self.part("ledger", "/api/ledger", fail)], fails=True)
        self.assertFalse(t.is_alive())
        self.assertIsInstance(out.get("error"), ValueError)

    def test_the_app_starts_with_every_part_this_pc_has(self):
        """26 Dec 2026: the dashboard's methods were looked for by name, and parts that exist only with a Tradier key had the same
        names. No test had them all, and the first start with the real key stopped at once."""
        from gexpro.__main__ import FREE_CONFIGS
        from gexpro.components import default_components
        from gexsys import config
        here = {"GITHUB_ACTIONS": "", "GEX_NO_LSE": "", "GEX_TRADIER": "1", "TRADIER_KEY": "made-up", "GEX_LSE": "1", "LSE_KEY": "made-up"}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {**here, "LOCALAPPDATA": tmp}):
            parts = default_components([config.load(ROOT / p) for p in FREE_CONFIGS])
            for c in parts:
                c.start = c.stop = lambda: None                                  # nothing asks the outside
            names = [c.name for c in parts]
            self.assertEqual((names[0], set(server.START_FIRST) - set(names)), ("gex", set()))
            httpd, url, t, out = self.run_app(parts)
            try:
                for page in ("/", "/dev"):
                    with urllib.request.urlopen(url + page, timeout=5) as r:
                        self.assertIn(b"<title>", r.read())
                started = [p["name"] for p in self.get(url + "/api/dev/run")[1]["start"]]
            finally:
                httpd.shutdown()
                t.join(5)
        self.assertNotIn("error", out)
        self.assertEqual(sorted(started), sorted(names))

    def test_a_second_copy_stops_before_it_loads_the_app(self):
        httpd = server.bind("127.0.0.1", 0)
        self.addCleanup(httpd.server_close)
        with mock.patch("builtins.print") as said, self.assertRaises(SystemExit) as e:
            server.bind("127.0.0.1", httpd.server_address[1])
        self.assertEqual(e.exception.code, 3)
        self.assertIn("ALREADY RUNNING", said.call_args[0][0])


class Hold(unittest.TestCase):
    def at(self, y, m, d, hh, mm):
        from gexsys import marketcal
        return server.in_session_hold(datetime(y, m, d, hh, mm, tzinfo=marketcal.NY))

    def test_the_hold_window(self):
        self.assertEqual([self.at(2026, 12, 2, h, m) for h, m in ((4, 59), (5, 0), (8, 20), (12, 0), (16, 30), (16, 31))],
                         [False, True, True, True, True, False])

    def test_it_matches_the_keep_awake_window(self):
        # a window closed after signing in (~08:15 ET) must not stop the app before the open (1 Dec night)
        from datetime import timedelta
        from gexpro import awake, rawsave
        self.assertEqual(timedelta(seconds=server.HOLD_BEFORE), rawsave.WINDOW)
        self.assertEqual(timedelta(seconds=server.HOLD_AFTER), awake.AFTER)

    def test_an_early_close_and_a_holiday(self):
        self.assertTrue(self.at(2026, 11, 27, 13, 30))    # 13:00 close + 30
        self.assertFalse(self.at(2026, 11, 27, 13, 31))
        self.assertFalse(self.at(2026, 11, 26, 12, 0))    # Thanksgiving
        self.assertFalse(self.at(2026, 11, 28, 12, 0))    # Saturday

    def test_summer_is_the_same_et_window(self):
        self.assertTrue(self.at(2026, 7, 6, 5, 0))
        self.assertFalse(self.at(2026, 7, 6, 4, 59))


class StayUp(unittest.TestCase):
    """The app stays up through the night before a session, not over the weekend (6 Dec)."""
    def at(self, y, m, d, hh, mm):
        from gexsys import marketcal
        return server.stay_up(datetime(y, m, d, hh, mm, tzinfo=marketcal.NY))

    def test_weeknights_and_sunday_evening_hold_weekends_do_not(self):
        self.assertTrue(self.at(2026, 12, 7, 16, 31))     # Monday after the session: Tuesday opens in 17 h
        self.assertTrue(self.at(2026, 12, 8, 3, 0))
        self.assertTrue(self.at(2026, 12, 6, 18, 0))      # Sunday evening: Monday opens in 15.5 h
        self.assertFalse(self.at(2026, 12, 6, 13, 29))    # Sunday afternoon: more than 20 h
        self.assertFalse(self.at(2026, 12, 4, 16, 31))    # Friday night
        self.assertFalse(self.at(2026, 12, 5, 12, 0))     # Saturday

    def test_an_early_close_and_a_holiday(self):
        self.assertTrue(self.at(2026, 11, 27, 13, 30))    # Black Friday: 13:00 close + 30, the session hold
        self.assertFalse(self.at(2026, 11, 27, 13, 31))   # then the weekend: Monday opens in 68 h
        self.assertFalse(self.at(2026, 11, 25, 16, 31))   # Wednesday before Thanksgiving: Friday opens in 41 h
        self.assertFalse(self.at(2026, 12, 24, 13, 31))   # Christmas Eve 13:00 close, Christmas a holiday
        self.assertTrue(self.at(2026, 12, 27, 18, 0))     # Sunday evening before Monday 28 Dec

    def test_the_idle_stop_uses_it(self):
        import inspect
        self.assertIs(inspect.signature(server.watch_idle).parameters["hold"].default, server.stay_up)


class FakeOther(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"<html>not INTRAQ</html>"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class Launcher(unittest.TestCase):
    def serve(self, handler):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return httpd.server_address[1]

    def test_ours_tells_gex_pro_from_another_program(self):
        port = self.serve(FakeOther)
        self.assertFalse(window.ours(f"http://127.0.0.1:{port}"))
        self.assertTrue(window.port_busy("127.0.0.1", port))
        comp = type("C", (), {"routes": lambda self: {"/api/markets": lambda q: (200, ["NQ", "ES"])}})()
        port2 = self.serve(server.make_handler([comp]))
        self.assertTrue(window.ours(f"http://127.0.0.1:{port2}"))

    def test_the_windows_log_starts_again_past_a_megabyte(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(window, "local_dir", return_value=Path(tmp)), \
                mock.patch.object(window.subprocess, "Popen") as run:
            logs = Path(tmp) / "logs"
            def start(old):
                if old is not None:
                    (logs / "window.log").write_bytes(old)
                window.start_service()
                run.call_args[1]["stdout"].close()
                return sorted((f.name, f.stat().st_size) for f in logs.iterdir())
            self.assertEqual(start(None), [("window.log", 0)])
            self.assertEqual(start(b"x" * 900_000), [("window.log", 900_000)])
            self.assertEqual(start(b"x" * 1_000_001), [("window.log", 0), ("window.log.1", 1_000_001)])

    def test_main_reuses_a_running_service(self):
        with mock.patch.object(window, "ours", return_value=True), \
                mock.patch.object(window, "port_busy", return_value=True), \
                mock.patch.object(window, "open_window") as ow, \
                mock.patch.object(window, "start_service") as ss:
            self.assertEqual(window.main(), 0)
        ow.assert_called_once()
        ss.assert_not_called()

    def test_main_refuses_a_port_held_by_another_program(self):
        with mock.patch.object(window, "ours", return_value=False), \
                mock.patch.object(window, "port_busy", return_value=True), \
                mock.patch.object(window, "message") as msg, \
                mock.patch.object(window, "start_service") as ss:
            self.assertEqual(window.main(), 1)
        ss.assert_not_called()
        self.assertIn("port 8765", msg.call_args[0][0])

    def test_main_starts_waits_and_opens(self):
        # no real port is asked: ours() is mocked for the wait too (on 2026-11-29 the wait's default bound the real
        # one, so this passed only on a PC with INTRAQ running and timed out on GitHub's runner)
        proc = mock.Mock()
        proc.poll.return_value = None
        seen, busy, answers = [], iter([False, False, True]), iter([False, True])       # asked once before the start
        ask = lambda name, it: lambda *a, **k: seen.append(name) or next(it)
        with mock.patch.object(window, "ours", side_effect=ask("answers", answers)), \
                mock.patch.object(window, "port_busy", side_effect=ask("port", busy)), \
                mock.patch.object(window, "start_service", side_effect=lambda: seen.append("start") or proc), \
                mock.patch.object(window.time, "sleep"), \
                mock.patch.object(window, "open_window", side_effect=lambda: seen.append("window")), \
                mock.patch.object(window.urllib.request, "urlopen", side_effect=AssertionError("network")):
            self.assertEqual(window.main(), 0)
        # the window opens as soon as the service has the port: its first request waits there for the rest of the start
        self.assertEqual(seen, ["port", "start", "port", "port", "window", "answers", "answers"])

    def test_a_service_that_dies_after_the_window_opened_says_so(self):
        proc = mock.Mock()
        proc.poll.return_value = 1
        with mock.patch.object(window, "ours", return_value=False), \
                mock.patch.object(window, "port_busy", side_effect=[False, True]), \
                mock.patch.object(window, "start_service", return_value=proc), \
                mock.patch.object(window, "open_window") as ow, mock.patch.object(window, "message") as msg:
            self.assertEqual(window.main(), 1)
        ow.assert_called_once()
        self.assertIn("window.log", msg.call_args[0][0])

    def test_a_closed_port_costs_a_quarter_second_not_three(self):
        # Windows takes 2 s to say that a closed port of this PC is closed: the start asked it twice, 3 s before anything ran
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        t = time.monotonic()
        self.assertFalse(window.ours(f"http://127.0.0.1:{port}"))
        self.assertLess(time.monotonic() - t, 1.0)

    def test_a_service_that_dies_is_reported(self):
        proc = mock.Mock()
        proc.poll.return_value = 1
        self.assertFalse(window.wait_for(proc, timeout=5, every=0, check=lambda: False))

    def test_the_service_runs_as_start_bat_does_plus_the_idle_stop(self):
        cmd = window.service_cmd(r"C:\Py\python.exe")
        self.assertEqual(cmd[1:], ["-m", "gexpro", "--log-level", "WARNING", "serve", "--auto", "--window"])
        env = window.service_env({"PATH": "x"})
        self.assertEqual((env["GEX_OFF_HOSTS"], env["GEX_LSE"]), ("api.nasdaq.com,cboe.com", "1"))
        bat = (ROOT / "START.bat").read_text(encoding="utf-8")
        self.assertIn('set "GEX_OFF_HOSTS=api.nasdaq.com,cboe.com"', bat)
        self.assertIn('set "GEX_LSE=1"', bat)
        self.assertIn("serve --auto", bat)

    def test_the_window_is_an_app_window_with_its_own_profile(self):
        cmd = window.window_cmd("msedge.exe", "http://127.0.0.1:8765")
        self.assertIn("--app=http://127.0.0.1:8765", cmd)
        self.assertTrue(any(a.startswith("--user-data-dir=") and a.endswith("window") for a in cmd))
        self.assertLessEqual({"--disable-extensions", "--disable-sync"}, set(cmd))      # no add-ons of the browser, no sync of its profile

    def test_the_page_beats_only_when_served_locally(self):
        js = page_js()
        line = next(x for x in js.splitlines() if "/api/heartbeat" in x)
        self.assertTrue(line.startswith("if(!STATIC && !EMBED)"))      # nor from a Sandbox tile
        self.assertIn("15000", line)


class Icon(unittest.TestCase):
    def test_the_ico_holds_the_pngs(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("make_shortcut", ROOT / "tools/make_shortcut.py")
        ms = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ms)
        pngs = [p.read_bytes() for p in ms.PNGS]
        b = ms.ico(pngs)
        self.assertEqual(struct.unpack("<HHH", b[:6]), (0, 1, 2))
        for i, png in enumerate(pngs):
            w, h, _, _, planes, bpp, size, off = struct.unpack("<BBBBHHII", b[6 + 16 * i:22 + 16 * i])
            pw, ph = ms.png_size(png)
            self.assertEqual((w, h), (pw if pw < 256 else 0, ph if ph < 256 else 0))
            self.assertEqual((planes, bpp, size), (1, 32, len(png)))
            self.assertEqual(b[off:off + size], png)
        self.assertEqual(ms.png_size(pngs[1]), (512, 512))
        # OneDrive moves the Desktop: the first run on the owner's PC failed on Path.home() / "Desktop" (2026-11-29)
        src = (ROOT / "tools/make_shortcut.py").read_text(encoding="utf-8")
        self.assertIn("[Environment]::GetFolderPath('Desktop')", src)
        self.assertNotIn('"Desktop" / "INTRAQ.lnk"', src)
        with self.assertRaises(ValueError):
            ms.png_size(b"GIF89a" + b"\0" * 30)


if __name__ == "__main__":
    unittest.main()
