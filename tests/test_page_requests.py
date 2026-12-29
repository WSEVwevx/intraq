"""What each page asks the app for (29 Dec 2026): opening the Heatmap brought its 528 KB twice, the Cockpit's start the Alpha Ledger's
235 KB twice though it shows nothing of it. A real browser on the made-up day (tests/replay_fixture.py) counts them from its own list, so
an ask from the page's head counts too. The made-up day is smaller than a real one: the KB here are limits for it."""
import os
import tempfile
import unittest
from pathlib import Path

from tests import replay_fixture
from tests.browser import Browser, find

EXE = find()
SERVER = BROWSER = None
STARTED = "typeof data !== 'undefined' && !!data && !document.documentElement.classList.contains('booting')"
QUIET = """(async () => { const n = () => performance.getEntriesByType('resource').length; let was = -1, same = 0;
  for(let i = 0; i < 80 && same < 6; i++){ await new Promise(r => setTimeout(r, 100)); same = n() === was ? same + 1 : 0; was = n(); } return true; })()"""
# every answer of the app asked since the mark, but for those that come on a clock of their own
ASKED = """performance.getEntriesByType('resource').filter(e => e.startTime >= %s && e.name.includes('/api/') && !/live-price|heartbeat|quotes/.test(e.name))
  .map(e => [e.name.slice(e.name.indexOf('/api/')), e.decodedBodySize])"""
PAGES = ("levels", "ladder", "heatmap", "screener", "bias", "track", "quant", "strategies", "briefings", "news", "indicator", "library", "glossary",
         "health", "settings")


def setUpModule():
    global SERVER, BROWSER
    if EXE is None:
        if os.environ.get("GITHUB_ACTIONS"):
            raise RuntimeError("no browser on GitHub's runner: the page's asks would go uncounted")
        raise unittest.SkipTest("no Chrome or Edge on this computer")
    tmp = tempfile.TemporaryDirectory(prefix="intraq-requests-", ignore_cleanup_errors=True)
    unittest.addModuleCleanup(tmp.cleanup)
    replay_fixture.write_day(Path(tmp.name))
    SERVER = replay_fixture.Server(Path(tmp.name))
    unittest.addModuleCleanup(SERVER.close)
    SERVER.next(replay_fixture.READY)
    BROWSER = Browser(EXE)
    unittest.addModuleCleanup(BROWSER.close)
    BROWSER.size(1366)


def start() -> list:
    """The page opened anew, and what it asked for until it was quiet."""
    BROWSER.open(SERVER.url)
    BROWSER.wait(STARTED, what="the first numbers")
    BROWSER.js(QUIET)
    return BROWSER.js(ASKED % 0)


class Requests(unittest.TestCase):
    MOST, KB = {"start": 18, "levels": 4, "health": 4, "quant": 6}, {"start": 1500}      # a page not named: 3 asks, 700 KB

    def held(self, page: str, asked: list):
        names = [u for u, _ in asked]
        self.assertEqual(sorted({u for u in names if names.count(u) > 1}), [], f"{page} asks twice")
        self.assertLessEqual(len(names), self.MOST.get(page, 3), f"{page}: {names}")
        self.assertLessEqual(sum(n for _, n in asked) / 1024, self.KB.get(page, 700), f"{page}: {asked}")

    def test_the_start_asks_once_and_early(self):
        asked = start()
        self.held("start", asked)
        self.assertNotIn("/api/alpha-ledger", [u for u, _ in asked])                    # the Cockpit shows nothing of it
        self.assertIn("/api/all", [u for u, _ in asked])
        # the first numbers are asked for while the code still loads
        self.assertTrue(BROWSER.js("""performance.getEntriesByType('resource').find(e => e.name.endsWith('/api/all')).startTime
            < performance.getEntriesByType('navigation')[0].domContentLoadedEventStart"""))

    def test_no_page_asks_twice_or_for_much_more(self):
        start()
        for p in PAGES:
            with self.subTest(page=p):
                at = BROWSER.js("performance.now()")
                BROWSER.js(f"setPage('{p}'), true")
                BROWSER.js(QUIET)
                self.held(p, BROWSER.js(ASKED % at))
        self.assertEqual(BROWSER.errors, [])


class Later(unittest.TestCase):
    """What comes after the first draw finds its place kept, and an old answer is replaced as soon as the new one is there."""

    def test_the_bias_page_keeps_the_place_of_its_record(self):
        start()
        BROWSER.js("setPage('bias'), true")
        BROWSER.js(QUIET)
        for width in (1920, 1875, 1366, 900):                                   # at 1875 px, and on Linux at 1920, the words before it once took a line more
            BROWSER.size(width)
            got = BROWSER.js("""(() => { const was = [trk, trkBad], out = [], see = () => { renderBias(curW());
                out.push([$("biasCard").getBoundingClientRect().height, $("biasCard").innerText]); };
              trk = null; trkBad = false; see();
              const st = {bias: {n: 40, k: 12, rate: 0.3, ci: [0.2, 0.4], baseline: 0.6}, em_close: {k: 25, n: 40}, target_beat: {k: 15, n: 40}};
              trk = {stats: {[market]: st, ALL: st}}; see(); trk = null; trkBad = true; see(); [trk, trkBad] = was; return out; })()""")
            (due, first), (came, record), (_, failed) = got
            self.assertEqual(due, came, width)
            self.assertIn("Loading its graded record", first)
            self.assertNotIn("00", first.split("Loading its graded record")[1].split("\n")[0])       # what only fills the line is not shown
            self.assertIn("No edge so far", record)
            self.assertIn("did not load", failed)
        BROWSER.size(1366)

    def test_edge_tests_wait_a_moment_for_the_counts_and_no_longer(self):
        start()
        BROWSER.js("setPage('backtest'), true")
        BROWSER.js(QUIET)
        for counts_after, draws in ((0, 1), (2200, 2), (None, 1)):              # at once, late, never
            with self.subTest(counts_after=counts_after):
                n, first = BROWSER.js("""(async after => { const real = window.fetch, draw = renderStudies, was = [studies, stDays], json = x => new Response(JSON.stringify(x), {headers: {"Content-Type": "application/json"}});
                    let n = 0, first = null; const t = performance.now();
                    window.fetch = (u, o) => String(u).includes("/api/studies") ? Promise.resolve(json({markets: {NQ: {}, ES: {}}})) : !String(u).includes("/api/level-days") ? real(u, o)
                      : new Promise(ok => { if(after != null) setTimeout(() => ok(json({counts: {}})), after); });
                    renderStudies = () => { n++; first = first ?? performance.now() - t; };
                    loadStudies(); await new Promise(r => setTimeout(r, 3000));
                    window.fetch = real; renderStudies = draw; [studies, stDays] = was; return [n, first]; })(%s)""" % ("null" if counts_after is None else counts_after))
                self.assertEqual(n, draws)
                self.assertLess(first, 1000 if counts_after == 0 else 2500)
        BROWSER.js("setPage('cockpit'), true")

    def test_the_heatmap_asks_again_for_a_chart_that_came_late(self):
        start()
        BROWSER.js("setPage('heatmap'), true")
        BROWSER.js(QUIET)
        asked = BROWSER.js("""(async () => { const real = window.fetch; let n = 0;
            window.fetch = (u, o) => !String(u).includes("/api/heatmap") ? real(u, o) : real(u, o).then(r => r.json())
              .then(d => new Response(JSON.stringify(++n < 2 ? {...d, late: true} : d), {headers: {"Content-Type": "application/json"}}));
            await loadHeatmap(); const first = [n, !!hm.late];
            await new Promise(r => setTimeout(r, 4500)); window.fetch = real; return [...first, n, !!hm.late]; })()""")
        self.assertEqual(asked, [1, True, 2, False])

    def test_the_first_draw_waits_a_moment_for_the_candles(self):
        """The levels come first since 29 Dec 2026: drawn at once, the Cockpit said that the bars were unavailable, then moved."""
        code = (Path(__file__).resolve().parents[1] / "dashboard" / "js" / "main.js").read_text(encoding="utf-8")
        body = code.split("async function load(){", 1)[1]
        self.assertLess(body.index("await firstRest(); data = got;"), body.index("render(); if(page"))


class Colours(unittest.TestCase):
    def test_the_title_bar_and_the_chart_have_their_look_s_colours(self):
        """hexOf keeps one canvas in memory: a canvas of its own for each colour came from the graphics card, 0.3 s at the start. The two
        round oklch apart by one step of 255 at most (the light title bar's red: 247.54 is f8 in memory, f7 on the card)."""
        start()
        got = BROWSER.js("""(() => {
          const fresh = css => { const c = document.createElement('canvas'); c.width = c.height = 1; const x = c.getContext('2d');
            x.fillStyle = css; x.fillRect(0, 0, 1, 1); return [...x.getImageData(0, 0, 1, 1).data.slice(0, 3)]; };
          const root = document.documentElement.dataset, was = [root.ui, root.theme], out = [];
          for(const ui of UI_LOOKS) for(const theme of ['dark', 'light']){ root.ui = ui; root.theme = theme;
            for(const css of [getComputedStyle(document.body).backgroundColor, chUp(), chDn(), chBg(), chVw()]) out.push([ui, theme, css, hexOf(css), fresh(css)]); }
          [root.ui, root.theme] = was; return out; })()""")
        self.assertEqual(len(got), 80)
        self.assertGreater(len({h for *_, h, _ in got}), 20)
        for ui, theme, css, h, want in got:
            self.assertLessEqual(max(abs(int(h[i:i + 2], 16) - w) for i, w in zip((1, 3, 5), want)), 1, (ui, theme, css, h, want))
        code = (Path(__file__).resolve().parents[1] / "dashboard" / "js" / "shell.js").read_text(encoding="utf-8")
        self.assertIn('HEX_PX = document.createElement("canvas").getContext("2d", {willReadFrequently: true})', code)


if __name__ == "__main__":
    unittest.main()
