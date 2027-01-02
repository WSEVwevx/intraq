"""gexpro/day_replay.py without a browser: the replay cannot touch, reach or look like the live app, and shows nothing
from after its own clock."""
import http.client
import json
import os
import posixpath
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from gexpro import day_replay as R
from gexsys import marketcal
from gexsys.storage import SnapshotStore
from tests import replay_fixture as F
from tests.test_local_only import FOR_ITS_OWN

ROOT = Path(__file__).resolve().parents[1]
T = marketcal.rth_open_dt(datetime(2026, 12, 22).date()).timestamp() + 3600         # 10:30 AM ET


class TheClock(unittest.TestCase):
    def test_it_runs_at_its_rate_and_stands_still_while_a_pass_is_made(self):
        mono = [100.0]
        c = R.Clock(real=lambda: 5.0, mono=lambda: mono[0])
        self.assertEqual(c.now(), 5.0)                      # real time until it is set
        c.set(T)
        c.rate = 60.0
        c.run(True)
        mono[0] += 2
        self.assertEqual(c.now(), T + 120)
        c.run(False)
        mono[0] += 50
        self.assertEqual(c.now(), T + 120)
        c.follow(T + 121.5)                                 # the pass's next answer came 1.5 s later
        self.assertEqual(c.now(), T + 121.5)
        c.follow(T)                                         # an answer kept from an earlier pass: never back
        self.assertEqual(c.state(), (T + 121.5, 0.0))

    def test_every_module_imported_after_it_reads_it(self):
        code = ("from gexpro.day_replay import Clock, install\nc = Clock(); install(c); c.set(%r)\n"
                "from datetime import datetime, timezone\nimport time, email.utils\nfrom gexsys import marketcal, service\n"
                "assert time.time() == %r and datetime.now(timezone.utc).timestamp() == %r\n"
                "assert service.datetime.now(marketcal.NY).strftime('%%H:%%M') == '10:30'\n"
                "d = email.utils.parsedate_to_datetime('Tue, 22 Dec 2026 15:30:00 GMT')\n"
                "assert isinstance(d, datetime) and isinstance(d - (d - d), datetime) and not isinstance(5, datetime)\n"
                "print(marketcal.session_state(datetime.now(timezone.utc)))" % (T, T, T))
        r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "RTH"), r.stderr)


class KeptApart(unittest.TestCase):
    def test_every_folder_moves_and_no_key_or_setting_stays(self):
        env = {"LOCALAPPDATA": r"C:\real", "USERPROFILE": r"C:\me", "TRADIER_KEY": "x", "GEX_PUBLISH_WEBHOOK_URL": "https://x",
               "GITHUB_TOKEN": "x", "GH_TOKEN": "x", "GEXPRO_TRACK_DIR": "x", "GEX_TRADIER": "1", "PATH": "p"}
        R.own_folder(Path("/replay"), env)
        here = str(Path("/replay"))
        self.assertEqual(env, {"PATH": "p", "LOCALAPPDATA": here, "APPDATA": here, "USERPROFILE": here, "HOME": here})

    def test_its_calculations_are_kept_in_its_folder_on_linux_too(self):
        """GitHub, 1 Jan 2027: %LOCALAPPDATA% stayed as it stands in the configuration, so all replays there shared one folder. The second found the
        whole day of the first, every level of it newer than its own, and held nothing: other levels than here, from the same saved day."""
        here = str(Path("/replay").absolute())
        with mock.patch("os.path.expandvars", posixpath.expandvars), mock.patch.dict("os.environ", {"LOCALAPPDATA": here}):
            self.assertEqual(SnapshotStore("%LOCALAPPDATA%/gexsys/snapshots").root, Path(here) / "gexsys" / "snapshots")
            del os.environ["LOCALAPPDATA"]                            # the hosted build: as it was
            self.assertEqual(SnapshotStore("%LOCALAPPDATA%/gexsys/snapshots").root, Path("%LOCALAPPDATA%/gexsys/snapshots"))

    def test_no_request_and_no_program_leaves_it(self):
        code = ("import os, socket, subprocess, urllib.request\nfrom gexpro import day_replay as R\nR.fence(lambda url: b'saved ' + url.encode())\n"
                "assert urllib.request.urlopen('https://a.example/x', timeout=3).read() == b'saved https://a.example/x'\n"
                "for f in (lambda: socket.create_connection(('127.0.0.1', 9)), lambda: socket.getaddrinfo('a.example', 443),\n"
                "          lambda: subprocess.run(['git', 'push']), lambda: subprocess.Popen(['gh']), lambda: os.startfile('x')):\n"
                "    try:\n        f()\n    except OSError as e:\n        assert 'replay' in str(e)\n    else:\n        raise SystemExit('it got out')\n"
                "print('kept')")
        r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "kept"), r.stderr)

    def test_the_apps_own_port_is_refused(self):
        with mock.patch("sys.stderr"), self.assertRaises(SystemExit):
            R.main(["--day", "2026-12-22", "--port", "8765"])

    def test_every_route_of_the_app_is_answered_or_named_as_not_here(self):
        # a new page's route must be decided on: played from the saved day, or said to be missing
        import re
        text = "".join(f.read_text(encoding="utf-8") for d in ("gexsys", "feeds", "briefings", "trackrecord", "gexpro")
                       for f in (ROOT / d).glob("*.py") if f.name != "day_replay.py")
        routes = set(re.findall(r'"(/api/[a-z/-]+)": ?(?:lambda|self\.|get\b|fn\b)', text))
        self.assertGreater(len(routes), 25)
        real = {"/api/all", "/api/markets", "/api/levels", "/api/indicator", "/api/heatmap", "/api/hedging", "/api/bias-history", "/api/levels-at", "/api/levels-day", "/api/level-watch", "/api/auction",
                "/api/news", "/api/posts", "/api/quotes", "/api/screener", "/api/screener/chart", "/api/macro",
                "/api/about", "/api/ledger", "/api/sources", "/api/page-error",
                "/api/dev/run", "/api/dev/log", "/api/dev/files", "/api/dev/notes", "/api/dev/since", "/api/dev/works", "/api/dev/replay", "/api/dev/versions", "/api/dev/tests"}
        actions = {"/api/mathcheck/run", "/api/about/open-folder", "/api/dev/mark", "/api/dev/idea", "/api/dev/skin", "/api/order-book/connect", "/api/order-book/off"}
        self.assertEqual(routes - real - actions, set(R.NOT_HERE))

    def test_the_page_is_marked_before_any_other_script(self):
        c = R.Clock()
        c.set(T)
        html = (ROOT / "dashboard" / "index.html").read_bytes()
        out = R.mark(html, c, "not live").decode("utf-8")
        self.assertLess(out.index("replay-strip"), out.index("theme before first paint"))
        self.assertIn(f"now = {T:f}", out)
        self.assertNotIn(b"REPLAY", html)                    # the app's own page has none of it
        with self.assertRaises(ValueError):                  # and a page it cannot mark is never shown
            R.mark(b"<html></html>", c, "not live")

    def test_it_answers_its_own_pages_only_as_the_app_does(self):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), R.handler([], R.Clock(), "not live"))
        threading.Thread(target=httpd.serve_forever, args=(.02,), daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        link = {"Sec-Fetch-Site": "same-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}              # the developer dashboard opens it by one, from another port
        for path, asks, code in (("/", {}, 200), ("/js/core.js", {}, 200), ("/", link, 200), ("/dev", link, 403), ("/", {"Sec-Fetch-Site": "cross-site"}, 403), ("/js/core.js", {"Sec-Fetch-Site": "same-site"}, 403),
                                 ("/", {"Origin": "http://example.com"}, 403)):
            c = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=10)
            self.addCleanup(c.close)
            c.request("GET", path, headers=asks)
            r = c.getresponse()
            self.assertEqual((r.status, r.headers["Cross-Origin-Resource-Policy"], "X-Replay-Now" in r.headers), (code, "same-origin", True), (path, asks))
            self.assertEqual((r.headers["X-Frame-Options"], r.headers["Content-Security-Policy"]), FOR_ITS_OWN if path == "/" and code == 200 else (None, None), (path, asks))


class NothingFromLater(unittest.TestCase):
    def prices(self, now: float):
        c = R.Clock()
        c.set(now)
        bar = lambda t, p: [int(t), p, p + 1, p - 1, p + 0.5, 10]
        yday = [bar(T - 86400 + 60 * i, 90.0) for i in range(5)]
        today = [bar(T - 3600 + 60 * i, 100.0 + i) for i in range(120)]
        return R.Prices({"NQF": yday + today, "NDX": yday + today, "ESF": [], "GSPC": []}, c)

    def chart(self, p, sym: str, q: str = "interval=1m&range=5d") -> dict:
        return json.loads(p(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?{q}"))["chart"]["result"][0]

    def test_an_index_bar_shows_once_its_minute_is_over_and_a_futures_bar_ten_minutes_later(self):
        p = self.prices(T + 30)                              # half a minute into the 10:30 bar
        idx, fut = self.chart(p, "%5ENDX"), self.chart(p, "NQ%3DF")
        self.assertEqual(idx["timestamp"][-1], T - 60)
        self.assertEqual(idx["meta"]["regularMarketTime"], T)
        self.assertEqual(idx["meta"]["regularMarketPrice"], 159.5)
        self.assertEqual(idx["meta"]["chartPreviousClose"], 90.5)
        self.assertEqual(fut["timestamp"][-1], T - 660)

    def test_the_futures_close_before_is_the_last_evenings(self):
        fri, mon, tue = ([[int(T - d * 86400 + s + 60 * i), p, p, p, p, 1] for i in range(3)] for d, s, p in
                         ((4, 23000, 90.0), (1, 23000, 95.0), (1, 23000 + 3780, 96.0)))      # Mon 5 PM, then Mon 6 PM on
        c = R.Clock()
        c.set(T)
        p = R.Prices({"NQF": fri + mon + tue}, c)
        self.assertEqual(self.chart(p, "NQ%3DF")["meta"]["chartPreviousClose"], 95.0)

    def test_the_tape_reads_an_index_change_from_the_day_before(self):
        from feeds import quotes
        day = [[int(T - d * 86400 + 60 * i), p, p, p, p, 1] for d, p in ((4, 80.0), (1, 100.0), (0, 101.0)) for i in range(-9, 0)]
        c = R.Clock()
        c.set(T)
        q = quotes.parse(R.Prices({"NDX": day}, c)(quotes.DAYS_URL.format(sym="%5ENDX")), days=True)
        self.assertEqual((q["price"], q["prev"]), (101.0, 100.0))

    def test_five_minute_bars_add_up_the_minutes(self):
        r = self.chart(self.prices(T), "%5ENDX", "interval=5m&range=5d")
        q = r["indicators"]["quote"][0]
        self.assertEqual((q["open"][-1], q["high"][-1], q["low"][-1], q["close"][-1], q["volume"][-1]), (155.0, 160.0, 154.0, 159.5, 50))

    def test_the_reaction_counts_get_the_month_they_ask_for(self):
        """Without a kept file they ask for range=1mo (gexsys/counted.py counted_bars). It was read as int("1m") until 29 Dec 2026, so a
        replay and the demo had no counts."""
        from gexsys import counted, heatmap
        c = R.Clock()
        c.set(T)
        p = R.Prices({"NQF": [[int(T - d * 86400), 90.0, 91.0, 89.0, 90.5, 1] for d in (40, 11, 2, 1)]}, c)
        ask = lambda sym, tf, rng=None: heatmap.parse_candles(p(heatmap.YAHOO.format(sym=sym, tf=tf, rng=rng or heatmap.RANGE[tf])))
        got = counted.counted_bars(ROOT / "nowhere", "NQ", datetime.fromtimestamp(T, timezone.utc), ask)
        self.assertEqual([(T - b[0]) / 86400 for b in got], [11, 2])                 # not the one before the month, nor the newest

    def test_what_was_not_saved_fails_as_a_source_would(self):
        p = self.prices(T)
        for url in ("https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC?interval=1m&range=5d",
                    "https://api.tradier.com/v1/markets/quotes?symbols=NDX", "https://wsevwevx.github.io/intraq/data/all.json"):
            with self.assertRaises(urllib.error.URLError):
                p(url)


class EndsWithTheApp(unittest.TestCase):
    def test_it_stops_when_the_program_that_started_it_is_gone(self):
        """The developer dashboard plays a day in a process of its own: it must never outlive the app (gexpro/dev.py Replays)."""
        with tempfile.TemporaryDirectory() as tmp:
            F.write_day(Path(tmp))
            p = subprocess.Popen([sys.executable, "-m", "gexpro.day_replay", "--day", F.DAY.isoformat(), "--speed", "0", "--port", "0", "--raw", f"{tmp}/raw", "--bars", f"{tmp}/bars",
                                  "--snapshots", f"{tmp}/snapshots", "--pages", f"{tmp}/pages.json", "--notes", f"{tmp}/notes", "--while-asked"], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, encoding="utf-8", env=dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp, PYTHONUTF8="1"))
            try:
                said = next(line for line in p.stdout if "http://" in line or "Error" in line)
                self.assertIn("http://127.0.0.1:", said)
                self.assertIsNone(p.poll())
                p.stdin.close()
                self.assertEqual(p.wait(20), 0)
            finally:
                p.kill()
                p.stdout.close()


class TheDemo(unittest.TestCase):
    def test_it_plays_and_says_that_it_is_made_up(self):
        """tools/demo.py, the first thing someone new to the project runs (README.md)."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            p = subprocess.Popen([sys.executable, "tools/demo.py", "--port", "0", "--speed", "0", "--while-asked"], cwd=ROOT, stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", env=dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp, PYTHONUTF8="1"))
            try:
                said = next(line for line in p.stdout if "http://" in line or "Error" in line)
                self.assertIn("http://127.0.0.1:", said)
                url = "http://127.0.0.1:" + said.split("http://127.0.0.1:")[1].split()[0]
                with urllib.request.urlopen(url, timeout=20) as r:
                    page = r.read().decode("utf-8")
                self.assertIn("a made-up day, every number is invented", page)
                self.assertNotIn("saved data of", page)
                self.level2(lambda path: json.loads(urllib.request.urlopen(url + path, timeout=20).read()))
                p.stdin.close()
                self.assertEqual(p.wait(20), 0)
            finally:
                p.kill()
                p.stdout.close()
            self.assertEqual([x.name for x in Path(tmp).iterdir() if x.name.startswith("intraq-")], [], "nothing of it is kept")


    def level2(self, get):
        book = get("/api/order-book?market=NQ")
        self.assertTrue(book["on"] and book["rows"] and book["symbol"] == "QQQ")
        near = round(book["fut"]) - 10
        got = get(f"/api/level-bubbles?market=NQ&at={near},100")
        self.assertEqual(([w["price"] for w in got["waiting"]["list"]], got["bubbles"]), ([near], []))      # only a level in the book's reach; no visit before the open

    def test_its_bubbles_are_of_every_kind_and_none_is_from_later(self):
        now = [marketcal.rth_open_dt(F.DAY).timestamp() + 60 * 104]
        ask = F.level2(lambda: now[0])["/api/level-bubbles"]
        for m in ("NQ", "ES"):
            now[0] = marketcal.rth_open_dt(F.DAY).timestamp() + 60 * 104
            bubbles = ask({"market": [m]})[1]["bubbles"]
            self.assertEqual({b["orders"]["told"] for b in bubbles if b["orders"]}, {"refilled", "stood", "eaten", "pulled"})
            self.assertEqual({b["ended"] for b in bubbles}, {"turned", "through"})
            self.assertTrue(any(b["times"] is None and b["why"] for b in bubbles) and any(b["orders"] is None for b in bubbles) and any((b["times"] or 9) < 2 for b in bubbles))
            for b in bubbles:
                o = b["orders"]
                if o:
                    left = o["after"] / o["before"]
                    word = ("refilled" if o["traded"] >= o["before"] else "stood") if left >= .7 else "eaten" if o["traded"] >= o["before"] - o["after"] else "pulled"
                    self.assertEqual((o["told"], o["pulled"]), (word, o["before"] - o["after"] - o["traded"] if word == "pulled" else 0))
            now[0] -= 60 * 14                                # 11:00 AM: the last one is under way
            early = ask({"market": [m]})[1]["bubbles"]
            self.assertEqual((early[-1]["ended"], early[-1]["end"], early[-1]["times"]), (None, None, None))
            self.assertLessEqual(max(b["t"] for b in early), now[0])


class TheMadeUpDay(unittest.TestCase):
    """One run of the replay itself on the browser tests' day: the passes are the app's own, at their own times."""

    def test_each_pass_has_its_own_time_and_the_folder_is_gone_afterwards(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            F.write_day(Path(tmp))
            s = F.Server(Path(tmp), "--start", "9:59", "--end", "10:15")          # one digit for the hour is an hour too
            try:
                self.assertEqual(s.next()["passes"], 4)
                s.next()
                got = {w["market"]: w for w in s.get("/api/all")["workers"]}
                for m, sec in (("NQ", 2), ("ES", 22)):
                    asof = datetime.fromisoformat(got[m]["result"]["summary"]["asof"])
                    self.assertEqual(asof.astimezone(marketcal.NY).replace(tzinfo=None), datetime(2026, 12, 22, 10, 1, sec))
                    self.assertEqual(got[m]["result"]["summary"]["chain"], "tradier")
                    self.assertIn("measured", got[m]["result"]["mapped"]["mapping"]["futures_ref_mode"])
                    em = got[m]["result"]["summary"]["extras"]["expected_move"]      # the one the evening before priced, held as the live app held it
                    self.assertEqual((em["daily_def"], em["daily_points"], em["daily_iv_expiry"]), ("close_v1", F.MOVE[m], "2026-12-22"))
                    self.assertIsNone(got[m]["published"])
                folder = Path(s.get("/api/about")["data_dir"])
                self.assertIn("intraq-replay-", str(folder))
                self.assertEqual(folder.parents[1].resolve(), Path(tmp).resolve())     # (the fixture's TMP)
                st = s.next(9)
                self.assertTrue(st["done"])
                self.assertEqual(st["made"], 4)
                for m in ("NQ", "ES"):
                    self.assertAlmostEqual(s.get(f"/api/levels-day?market={m}")["sigma"], F.MOVE[m] * got[m]["result"]["mapped"]["mapping"]["factor"], 3)
            finally:
                s.close()
            self.assertEqual(s.proc.returncode, 0)
            self.assertFalse(folder.exists())


if __name__ == "__main__":
    unittest.main()
