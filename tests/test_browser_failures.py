"""When a source, an answer or the whole service fails, the page says so and old numbers never look current.
In a real browser on the made-up day (tests/browser_day.py)."""
import unittest

from tests import browser_day, replay_fixture
from tests.browser_day import open_page
from tests.page_look import PAGES, go, look, problems

MAIN = BROWSER = DAY = None                              # browser_day.start fills them


def setUpModule():
    browser_day.start(globals())


class WhenThingsFail(unittest.TestCase):
    def test_a_source_that_fails_mid_session_is_said_and_old_numbers_never_look_current(self):
        s = replay_fixture.Server(DAY, "--start", "09:55", "--fail", "10:05-10:45")
        self.addCleanup(s.close)
        s.next(2)                                                   # 10:01, answered
        b = open_page(s)
        go(b, "levels")
        state = ("({banner: document.querySelector('#banner').textContent, old: document.body.classList.contains('stale-data'), "
                 "tag: document.body.style.getPropertyValue('--stale-text'), dot: document.querySelector('#status .dot').className, "
                 "price: document.querySelector('#lvHead .lvh-big').textContent})")
        before = b.js(state)
        self.assertEqual((before["banner"], before["old"], before["dot"]), ("", False, "dot ok"))
        s.next(4)                                                   # 10:11 and 10:21: Tradier does not answer
        b.js("load().then(() => true)")
        during = b.wait(f"{state}.old && {state}", what="the page to say its numbers are old")
        self.assertIn("source failed", during["banner"])
        self.assertEqual(during["tag"], '"data from 10:01 AM ET"')
        self.assertEqual(during["dot"], "dot warn")
        self.assertEqual(during["price"], before["price"])          # the last good numbers stay on the screen
        rows = {r["name"]: r["status"] for r in s.get("/api/sources")["sources"]}
        self.assertEqual(rows["NQ options chain"], "failing")
        self.assertEqual(problems(b, "health"), [])
        self.assertIn("Last try failed", b.js("document.querySelector('#healthView').textContent"))
        s.next(4)                                                   # 10:41 fails, 10:51 is answered again
        go(b, "levels")
        b.js("load().then(() => true)")
        after = b.wait(f"!{state}.old && {state}", what="the page to be current again")
        self.assertEqual((after["banner"], after["dot"]), ("", "dot ok"))

    def test_an_error_answer_for_the_levels_says_which_numbers_are_on_screen(self):
        b = open_page(MAIN)
        go(b, "levels")
        b.js("(window.asked = window.fetch, window.fetch = u => String(u).startsWith('/api/all') ? Promise.resolve(new Response('{}', {status: 500})) : asked(u), load().then(() => true))")
        self.assertIn("answered with an error (HTTP 500). Showing the 9:41 AM ET numbers.", b.js("document.querySelector('#banner').textContent"))
        self.assertTrue(b.js("!!document.querySelector('#keyStrip .stat')"))

    def test_a_part_that_answers_with_an_error_says_so_and_nothing_loads_for_good(self):
        # as a real day's replay, which has no Alpha Ledger, briefings, studies or stock prices: those routes answer 503
        (DAY / "none.json").write_text("{}", encoding="utf-8")
        s = replay_fixture.Server(DAY, "--start", "09:55", "--pages", str(DAY / "none.json"))
        self.addCleanup(s.close)
        s.next(2)
        b = open_page(s)
        self.assertEqual([x for p in PAGES[:-1] for x in problems(b, p, parts={})], [])
        self.assertEqual(b.errors, [])
        go(b, "briefings")
        b.wait("document.querySelector('#briefTitle').textContent === 'Briefings unavailable'")
        self.assertIn("not part of a replay", b.js("document.querySelector('#briefLead').textContent"))
        go(b, "quant")
        b.wait("document.querySelector('#qtFlow').textContent.includes('not part of a replay')")      # its reason, not "INTRAQ did not answer"
        go(b, "screener")
        b.wait("document.querySelector('#drvRows').textContent.includes('Yahoo gave no stock prices')")

    def test_each_source_failing_alone_leaves_no_blank_card_and_no_error(self):
        """23 Dec 2026: an error answer was taken for data. The indicator page threw, the Alpha Ledger showed nine empty
        cards and a failed news or macro refresh wiped the good copy off the screen."""
        b = BROWSER
        hurt = {"news": "news", "macro": "news", "posts": "news", "indicator": "indicator", "briefings": "briefings",
                "alpha-ledger": "track", "archive": "backtest", "studies": "backtest", "sources": "health", "quotes": "cockpit"}
        # every card in sight has words besides its title, or a drawing, or its reason in the title row
        blank = """(() => { const v = document.querySelector("[id$=View]:not([hidden])");
          return [...v.querySelectorAll("[data-card]")].filter(c => c.getClientRects().length && c.innerText.trim() && !c.matches(".fold:not(.open)"))
            .filter(c => { const h = c.querySelector(".head h2, .eyebrow"), t = c.innerText.replace(h ? h.innerText : "", "").replace("?", "").trim();
              return /NaN|undefined/.test(c.innerText) || t.length < 3 && c.querySelectorAll("svg *, canvas").length < 3; }).map(c => c.dataset.card); })()"""
        for route, page in hurt.items():
            with self.subTest(route):
                open_page(MAIN, b)
                b.js(f"(window.asked = window.fetch, window.fetch = u => String(u).startsWith('/api/{route}') ? Promise.resolve(new Response('{{\"error\": \"x\"}}', {{status: 500}})) : asked(u), true)")
                b.js("news = macro = posts = ind = brief = trk = studies = sources = null, indShown = null, true")
                n = len(b.errors)
                go(b, page)
                b.js("Promise.all([loadNews(), loadPosts(), loadIndicator(), loadBriefings(), loadTrack(), loadSources(), loadQuotes()]).then(() => true)")
                look(b, page)
                self.assertEqual(b.errors[n:], [])
                self.assertEqual(b.js(blank), [])

    def test_no_page_throws_before_the_first_levels_or_with_one_market_missing(self):
        """23 Dec 2026: the Cockpit threw in the minute before the first calculation, seen only on a full day's replay."""
        for gone in ("true", "x.market === 'ES'"):
            with self.subTest(gone):
                b = open_page(MAIN)
                b.js(f"(window.asked = window.fetch, window.fetch = async u => {{ const r = await asked(u); if(!String(u).startsWith('/api/all')) return r; "
                     f"const d = await r.json(); for(const x of d.workers) if({gone}) x.result = null; return new Response(JSON.stringify(d), {{status: 200}}); }}, load().then(() => true))")
                n = len(b.errors)
                for m in ("NQ", "ES"):
                    b.js(f"setMarket('{m}'), true")
                    for p in PAGES[:-1]:
                        go(b, p)
                        b.js("render(), true")
                self.assertEqual(b.errors[n:], [])

    def test_a_failed_refresh_keeps_the_good_copy_and_says_so(self):
        b = open_page(MAIN)
        go(b, "news")
        b.js("loadNews().then(() => true)")
        rows = b.js("news.events.length")
        b.js("(window.asked = window.fetch, window.fetch = u => String(u).startsWith('/api/news') ? Promise.resolve(new Response('{}', {status: 500})) : asked(u), loadNews().then(() => true))")
        self.assertEqual(b.js("news.events.length"), rows)
        self.assertIn("HTTP 500", b.js("document.querySelector('#newsFoot').textContent"))

    def test_a_missing_calendar_is_never_a_quiet_day(self):
        b = open_page(MAIN)
        b.js("(window.asked = window.fetch, window.fetch = u => String(u).startsWith('/api/news') ? Promise.resolve(new Response('{}', {status: 500})) : asked(u), news = null, loadNews().then(() => true))")
        for page, where in (("news", "#news"), ("cockpit", "#ckRib"), ("levels", "#planCard")):
            with self.subTest(page):
                go(b, page)
                b.js("render(), true")
                b.wait(f"/calendar unavailable/i.test(document.querySelector('{where}').textContent)")
                self.assertNotIn("0 high-impact", b.js(f"document.querySelector('{where}').textContent"))
        self.assertNotIn("Showing the", b.js("document.querySelector('#news').textContent + document.querySelector('#newsFoot').textContent"))

    def test_every_kept_copy_says_its_last_refresh_failed(self):
        b = open_page(MAIN)
        kept = {"macro": ("news", "loadMacro", "#macroSub", "#macro"), "alpha-ledger": ("track", "loadTrack", "#trkAsof", "#trkScore"),
                "briefings": ("briefings", "loadBriefings", "#briefMeta", "#briefTitle")}
        b.js("(window.asked = window.fetch, true)")
        for route, (page, load, says, holds) in kept.items():
            with self.subTest(route):
                b.js("(window.fetch = asked, true)")
                go(b, page)
                b.js(f"{load}().then(() => true)")
                before = b.js(f"document.querySelector('{holds}').textContent")
                self.assertNotIn("refresh failed", b.js(f"document.querySelector('{says}').textContent"))
                b.js(f"(window.fetch = u => String(u).startsWith('/api/{route}') ? Promise.resolve(new Response('{{}}', {{status: 500}})) : asked(u), {load}().then(() => true))")
                self.assertIn("last refresh failed", b.js(f"document.querySelector('{says}').textContent"))
                self.assertEqual(b.js(f"document.querySelector('{holds}').textContent"), before)
                b.js(f"(window.fetch = asked, {load}().then(() => true))")
                self.assertNotIn("refresh failed", b.js(f"document.querySelector('{says}').textContent"))

    def test_a_dead_service_is_said_and_the_last_numbers_stay(self):
        s = replay_fixture.Server(DAY, "--start", "09:55")
        self.addCleanup(s.close)
        s.next(2)
        b = open_page(s)
        go(b, "levels")
        price = b.js("document.querySelector('#lvHead .lvh-big').textContent")
        s.kill()
        b.js("load().then(() => true)")
        text = b.wait("document.querySelector('#banner').textContent")
        self.assertIn("Can't reach the INTRAQ service on this PC", text)
        self.assertIn("Showing the 10:01 AM ET numbers", text)
        self.assertEqual(b.js("document.querySelector('#lvHead .lvh-big').textContent"), price)


if __name__ == "__main__":
    unittest.main()
