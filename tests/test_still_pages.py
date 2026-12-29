"""Nothing moves on a page after it stands (29 Dec 2026). The cards of a page opened for the first time keep the usual heights until its answers are
in; those were let go 0.9 s later, so News jumped by 172 px, Levels by 125 px and Data health when its list came, and the Sandbox pushed its tiles
about as each one was ready. A real browser on the made-up day opens the pages with heights that fit none of them: what stands may not move."""
import os
import tempfile
import unittest
from pathlib import Path

from tests import replay_fixture
from tests.browser import Browser, find

EXE = find()
SERVER = None
STARTED = "typeof data !== 'undefined' && !!data && !document.documentElement.classList.contains('booting')"
# every answer whose address has `only` in it comes `late` ms later than it would, one with `never` not at all, one with `refused` fails; the page's own
# refreshes (15 s and more) stay out, so nothing is put right by the next one; its waits are WAIT (core.js). The shifts the browser counts, and the frames it painted
WATCH = """(() => { window.late = 0; window.only = ''; window.never = ''; window.refused = window.refused || ''; window.moved = []; window.frames_ = 0;
  const ask = window.fetch, every = window.setInterval, wait = window.setTimeout, has = (u, x) => x && String(u.url || u).includes(x);
  window.setInterval = (f, ms, ...a) => ms >= 15000 ? 0 : every(f, ms, ...a);
  window.fetch = (...a) => has(a[0], never) ? new Promise(() => {}) : has(a[0], refused) ? Promise.reject(new TypeError('refused'))
    : ask(...a).then(async r => { if(late && String(a[0].url || a[0]).includes(only)) await new Promise(z => wait(z, late)); return r; });
  new PerformanceObserver(l => l.getEntries().forEach(e => moved.push([e.startTime, e.value]))).observe({type: 'layout-shift', buffered: true});
  const f = () => { frames_++; requestAnimationFrame(f); }; requestAnimationFrame(f); })()"""
# opens a page and looks at it after every painted frame: the places of its cards (or tiles) from the first frame that shows them
OPEN = """(async (p, ms, late) => { const paint = () => new Promise(r => requestAnimationFrame(() => setTimeout(r)));
  document.querySelectorAll('[id$=View][hidden] .card').forEach(c => { c.style.minHeight = '700px'; });
  await paint(); window.late = late; const n = moved.length, frames = frames_, seen = new Map(), went = [], places = new Map(); let asked = 0;
  document.querySelector(`#pages button[data-p=${p}]`).click(); const t0 = performance.now(); await paint(); const first = performance.now();
  const look = () => { const v = document.getElementById(p + 'View'), top = v.getBoundingClientRect().top; if(getComputedStyle(v).visibility === 'hidden') return;
    asked = asked || Math.round(performance.now() - t0);
    v.querySelectorAll(p === 'sandbox' ? '.sbx-tile:not(.coming)' : '.card').forEach((c, i) => { if(!c.offsetParent) return;
      const r = c.getBoundingClientRect(), k = c.dataset.id || c.dataset.card || c.id || 'card ' + i, at = Math.round(r.top - top) + ' ' + (p === 'sandbox' ? Math.round(r.height) : '');
      if(places.get(k) === at) return;
      if(seen.get(k) !== at){ seen.set(k, at); return; }                       // a place counts once two looks saw it: between a script and its frame it is not on the screen yet
      if(places.has(k)) went.push([Math.round(performance.now() - t0), k, places.get(k), at]); places.set(k, at); }); };
  while(performance.now() - t0 < ms || (frames_ - frames < 20 || !asked) && performance.now() - t0 < 20000){ look(); await paint(); }      // a busy computer paints seldom
  const v = document.getElementById(p + 'View'), held = () => [...v.querySelectorAll('.card')].filter(c => c.offsetParent && c.style.minHeight).map(c => c.dataset.card);
  while(!never && held().length && performance.now() - t0 < 20000){ look(); await paint(); }      // its answer is still under way
  return {went, shown: asked, cards: places.size, frames: frames_ - frames, shift: moved.slice(n).filter(m => m[0] > first).reduce((a, m) => a + m[1], 0),
    held: held(), waits: v.querySelectorAll('.sbx-tile.coming').length}; })"""


def setUpModule():
    global SERVER
    if EXE is None:
        if os.environ.get("GITHUB_ACTIONS"):
            raise RuntimeError("no browser on GitHub's runner: nobody would see a page jump")
        raise unittest.SkipTest("no Chrome or Edge on this computer")
    tmp = tempfile.TemporaryDirectory(prefix="intraq-still-", ignore_cleanup_errors=True)
    unittest.addModuleCleanup(tmp.cleanup)
    replay_fixture.write_day(Path(tmp.name))
    SERVER = replay_fixture.Server(Path(tmp.name))
    unittest.addModuleCleanup(SERVER.close)
    SERVER.next(replay_fixture.READY)


class StillPages(unittest.TestCase):
    def setUp(self):                                                 # a new profile: no heights and no Sandbox of an earlier visit
        self.b = Browser(EXE)
        self.addCleanup(self.b.close)
        self.b.call("Page.addScriptToEvaluateOnNewDocument", source=WATCH)

    def start(self, width: int, own: bool = False, ready: str = STARTED):       # own: the page's own waits; else long enough for the answers on any computer
        self.b.size(width)
        self.b.open(SERVER.url)
        self.b.wait(ready, 30, what="the first numbers")
        if not own:
            self.b.js("WAIT.unseen = WAIT.held = 10000, true")

    def opened(self, page: str, ms: int = 1300, late: int = 60) -> dict:
        r = self.b.js(f"{OPEN}('{page}', {ms}, {late})")
        self.assertGreater(r["frames"], 10, f"{page} was hardly painted: its stillness says nothing")
        self.assertGreater(r["cards"], 0, page)
        return r

    def test_a_page_opened_for_the_first_time_does_not_move(self):
        for width, pages in ((1366, ("levels", "quant", "news", "health", "briefings", "track", "heatmap", "bias")), (900, ("levels", "news", "heatmap"))):
            self.start(width)
            for page in pages:
                with self.subTest(page=page, width=width):
                    r = self.opened(page)
                    self.assertEqual(r["went"], [])
                    self.assertLess(r["shift"], 0.0005)
                    self.assertEqual(r["held"], [], "a height that is no longer needed: empty space")
        self.assertEqual(self.b.errors, [])

    def test_quant_waits_for_the_heavy_lines_too(self):
        """Their answer was left out of the page's own: the card under the odds grew after the page was shown."""
        self.start(1366)
        self.b.wait("!Object.keys(lwBusy).length", 20, "the start's own questions for them")          # one still under way is not late
        self.b.js("lwGot = {}, window.only = 'level-watch', true")
        r = self.opened("quant", 1300, 400)
        self.assertGreaterEqual(r["shown"], 350)
        self.assertEqual((r["went"], r["held"]), ([], []))

    def test_a_slow_answer_leaves_no_empty_page(self):
        self.start(1366, True)
        self.b.js("sources = null, true")
        r = self.opened("health", 3600, 3000)
        self.assertGreaterEqual(r["shown"], 200)                         # unseen while its answers may still come
        self.assertLess(r["shown"], 2800)                                # its loading lines before the answers are in
        self.assertLessEqual(self.b.js("WAIT.unseen"), 300)              # nobody looks at an empty page for longer
        self.assertEqual(r["held"], [])

    def test_a_card_that_waits_keeps_its_place(self):
        """Without a loading line of its own a card of the Alpha Ledger closed up to its title at 0.8 s and opened again with the answer."""
        self.start(1366, True)
        self.b.js("window.never = 'alpha-ledger', trk = trkAsk = null, true")
        r = self.opened("track", 1300)
        self.assertIn("track.scorecard", r["held"])
        self.assertTrue(self.b.js("document.querySelector('[data-card=\"track.scorecard\"]>.skeleton').offsetHeight > 50"), "it says that it is loading")
        self.assertEqual(self.b.js("[...document.querySelectorAll('#trackView .card:has(>.waits)')].filter(c => c.offsetParent && !c.matches('.fold') && c.getBoundingClientRect().height < 699).map(c => c.dataset.card + ' ' + c.style.minHeight)"), [])
        self.b.js("window.never = '', trkAsk = null, pageLoad('track', loadTrack()), true")
        self.b.wait("!document.querySelector('#trackView .waits') && ![...document.querySelectorAll('#trackView .card')].some(c => c.offsetParent && c.style.minHeight)",
                    20, "the cards let go once they are drawn")

    def test_an_answer_that_never_comes_holds_only_its_own_card(self):
        for page, never, card in (("health", "mathcheck", "health.math-check"), ("quant", "api/flow", "quant.flow")):
            with self.subTest(page=page):
                self.start(1366, True)
                self.b.js(f"window.never = '{never}', true")
                self.assertEqual(self.opened(page, 5000)["held"], [card])

    def test_no_empty_space_while_the_levels_do_not_come(self):
        """Data health is where a trader looks then."""
        self.b.call("Page.addScriptToEvaluateOnNewDocument", source="window.refused = '/api/all'")
        self.start(1366, ready="!document.documentElement.classList.contains('booting')")
        for page in ("health", "news", "briefings", "library", "track"):
            with self.subTest(page=page):
                self.assertEqual(self.opened(page)["held"], [])

    def test_the_sandbox_shows_a_tile_where_it_stays(self):
        self.start(1366)
        self.b.js("SBX_TPL['NQ + ES'].forEach(t => { if(t.fit) t.h = 20; }), true")       # template heights that fit no card
        r = self.opened("sandbox", 6000, 0)
        self.assertGreaterEqual(r["cards"], 4)
        self.assertEqual(r["waits"], 0)
        self.assertEqual([w for w in r["went"] if w[0] < 2900], [])       # after 3 s every tile is shown, ready or not
        self.assertEqual(self.b.errors, [])


if __name__ == "__main__":
    unittest.main()
