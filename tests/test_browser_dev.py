"""The developer dashboard (dashboard/dev): its tabs, answers, marks, search and lists.
In a real browser on the made-up day (tests/browser_day.py)."""
import json
import unittest
import urllib.parse

from tests import browser_day

MAIN = BROWSER = DAY = None                              # browser_day.start fills them


def setUpModule():
    browser_day.start(globals())


class DeveloperDashboard(unittest.TestCase):
    """dashboard/dev on the made-up day. A replay has no recounts and no edge tests: their tab has to say so, not break."""
    TAB = "document.getElementById('tab')"
    # what git says differs between computers, and GitHub's has no history: here the folder as it stands, against itself
    SAME = """(() => { const same = {rows: [{commit: 'now', before: 'now', at: Date.now() / 1000, pr: null, title: 'The same twice', files: ['js/cockpit-ladder.js']}], coming: [], repo: ''};
      Object.defineProperty(S, 'versions', {get: () => same, set(){}}); })(), true"""

    def tab(self, name: str):
        b = BROWSER
        b.js(f"location.hash = '{name}'")
        b.wait(f"document.querySelector('[data-k={name}]').getAttribute('aria-selected') === 'true' && {self.TAB}.innerText.length > 30 && !/Counting/.test({self.TAB}.innerText)",
               20, f"the {name} tab")
        return b.js(self.TAB + ".innerText")

    def test_every_tab_draws_at_every_width(self):
        b, said, bad = BROWSER, {}, []
        listen = b.call("Page.addScriptToEvaluateOnNewDocument", source="window.asked = []; const real = window.fetch; window.fetch = (...a) => { asked.push(a[0]); return real(...a); };")
        b.open(MAIN.url + "/dev")
        self.assertIn("/api/heartbeat", b.js("asked"))        # at once: 26 Dec 2026 INTRAQ closed itself seconds after this page was opened
        b.call("Page.removeScriptToEvaluateOnNewDocument", identifier=listen["identifier"])
        b.js(self.SAME)
        b.js("document.documentElement.style.setProperty('--num', 'Verdana')")      # a PC without Bahnschrift: GitHub's wider letters pushed the tabs out of a 1366 px window on 28 Dec 2026
        for w in (1920, 1366, 900):
            b.size(w)
            for name in b.js("Object.keys(TABS)"):
                said[name] = self.tab(name)
                if "could not be drawn" in said[name] or b.js("document.documentElement.scrollWidth > innerWidth"):
                    bad.append((w, name, said[name][:200]))
        self.assertEqual((bad, b.errors), ([], []))
        self.assertEqual([name for name in said if "NaN" in said[name]], [])
        self.tab("code")                                      # a copy with only its newest commit (GitHub's) has no share of the work to show
        alone = b.js("(() => { for(const c of S.files.code) c.changed = 0; drawCode(); return document.getElementById('tab').innerText; })()")
        self.assertEqual(("NaN" in alone, "What costs the most" in alone, "lines" in alone), (False, False, True))
        for name, words in {"now": "Only you can do these", "decide": "4 to go", "pages": "Check every size, market and theme", "ideas": "First idea", "looks": "A page of its own.", "strategies": "Build it?", "was": "The same twice", "point": "Click a card", "speed": "/api/all", "errors": "What went wrong",
                            "checks": "not part of a replay", "data": "on this PC", "answers": "addresses", "code": "gexsys/"}.items():
            self.assertIn(words, said[name])
        self.assertRegex(b.js("document.getElementById('say').textContent"), "needs? a look|Everything works")

    def test_an_answer_opens_as_a_tree_and_says_what_changed(self):
        b = BROWSER
        b.open(MAIN.url + "/dev#answers=" + urllib.parse.quote("/api/about", safe=""))
        b.wait("document.querySelectorAll('#ansTree > div').length > 3", 20, "the answer of /api/about")
        self.assertIn("gexpro/", b.js("document.getElementById('ansSays').textContent"))                       # the file that answers it
        b.js("ANS.flat.set('version', 'old'), askAt(ANS.at, true)")                                            # as if it had said something else before
        b.wait("document.getElementById('ansNews').innerText.includes('1 value changed')", 20, "what changed")
        self.assertRegex(b.js("document.getElementById('ansNews').innerText"), r"version\s+old\s+\S+")
        b.js("(async () => { for(let i = 0; i < 2; i++){ ANS.flat.set('version', 'old'); await askAt(ANS.at, true); } })()")     # a value that is new every time is a clock
        self.assertRegex(b.js("document.getElementById('ansNews').innerText"), r"Nothing changed[\s\S]*One value is different every time: version")
        b.js("document.getElementById('ansSift').value = 'VERSION', document.getElementById('ansSift').dispatchEvent(new Event('input'))")
        self.assertIn("1 value of", b.js("document.getElementById('ansTree').innerText"))
        b.js("location.hash = 'answers=' + encodeURIComponent('https://example.com/')")                        # nothing but the app's own
        b.wait("document.getElementById('ansSays').innerText.includes('begins with /api/')")
        b.js("location.hash = 'answers=' + encodeURIComponent('/api/all')")
        b.wait("!!document.querySelector('#ansTree summary')", 20, "a longer answer")
        b.js("[...document.querySelectorAll('#ansTree summary')].find(s => /^workers/.test(s.innerText)).click()")
        b.wait("/NQ/.test(document.querySelector('#ansTree details[open]').innerText)", 10, "the branch, drawn when it was opened")
        self.assertEqual(b.errors, [])

    def test_the_keys_and_the_tests_of_a_file(self):
        b, key = BROWSER, lambda k: f"document.dispatchEvent(new KeyboardEvent('keydown', {{key: '{k}'}}))"
        b.open(MAIN.url + "/dev?keys#now")
        self.tab("now")
        self.assertEqual(len(set(b.js("Object.values(TABS).map(t => t.key)"))), len(b.js("Object.keys(TABS)")))      # no letter twice
        b.js(key("g"))
        self.assertTrue(b.js("getComputedStyle(document.querySelector('#tabs kbd')).display !== 'none'"))        # the letters stand on the tabs
        b.js(key("s"))
        b.wait("tab === 'speed'", 10, "g then s")
        b.js(key("]"))
        b.wait("tab === 'answers'", 10, "the tab beside it")
        b.js(key("?"))
        self.assertIn("Before and after", b.js("document.querySelector('#keys[open]').innerText"))
        b.js("document.querySelector('#keys button').click()")
        self.tab("code")
        b.wait("S.files.code.every(c => c.tests)", 60, "the tests of each file, counted after the files")
        # the run itself is tests/test_dev.py's; here what the page makes of its answer
        b.js("act = async (path, f) => ({on: false, ok: false, names: f.names.split(' '), at: Date.now() / 1000 - 3, took: 3, said: 'AssertionError: 2 != 3\\n4 tests in 1 files, 3 s\\nFAILED: test_levels'}), "
             "file = 'gexsys/levels.py', drawCode(), document.querySelector('[data-run]').click()")
        b.wait("document.getElementById('ran').innerText.includes('Failed: test_levels')", 10, "a failed run")
        self.assertIn("2 != 3", b.js("document.querySelector('#ran pre').innerText"))
        self.assertEqual(b.errors, [])

    def test_a_mark_saved_while_the_page_refreshes_stays_on_the_screen(self):
        """26 Dec 2026: the click went into the notes the page held when it was sent; a refresh answered in between showed it undone."""
        b = BROWSER
        b.open(MAIN.url + "/dev?mark#ideas")
        self.tab("ideas")
        got = b.js("""(async () => { const sent = act; act = async (...a) => { const j = await sent(...a); S.notes = await get(READ.notes); S.notes.marks = {}; return j; };        // a refresh in between
          try{ await mark('second', {mark: 'yes'}); return S.notes.marks.second.mark; } finally { act = sent; await mark('second', {mark: '', note: ''}); } })()""")
        self.assertEqual((got, MAIN.get("/api/dev/notes")["marks"].get("second")), ("yes", None))

    def test_a_mark_is_saved_and_the_search_finds_a_file(self):
        b = BROWSER
        b.open(MAIN.url + "/dev#ideas")
        self.assertIn("To decide, 2", self.tab("ideas"))
        b.js("document.getElementById('note').value = 'soon & small', document.querySelector('[data-mark=yes]').click()")
        b.wait(f"{self.TAB}.innerText.includes('To build, 1')")
        self.assertEqual({k: v["note"] for k, v in MAIN.get("/api/dev/notes")["marks"].items()}, {"first": "soon & small"})
        b.js("document.querySelector('[data-idea=first]').click(), document.querySelector('[data-look]').click()")
        b.wait("document.querySelector('.stage iframe')?.contentDocument.body.innerText.includes('m=NQ')", what="the idea's own look")
        b.js("mark('first', {mark: '', note: ''})")
        b.wait("!S.notes.marks.first", 10, "the mark taken back")
        self.assertEqual(b.errors, [])

    def find(self, b, words: str, until: str) -> str:
        b.js(f"seek.value = {json.dumps(words)}, seek.dispatchEvent(new Event('input'))")
        b.wait(f"{self.TAB}.hidden && !hits.hidden && hits.innerText.includes({json.dumps(until)})", 20, f"{until} for {words}")
        return b.js("hits.innerText")

    def test_one_box_finds_files_ideas_pages_and_where_a_number_comes_from(self):
        b = BROWSER
        b.open(MAIN.url + "/dev?find#now")
        self.tab("code")                                      # the files are counted
        for words, first in (("wall call", "gexsys/levels.py"), ("levels normalize", "tests/test_levels_normalize.py"), ("api hedging", "/api/hedging"), ("second idea", "Something else."), ("make the heatmap calmer", "open it here and click a card")):
            self.find(b, words, first)
        request = b.js("ASKS.words()")                         # the words as a request, with the file they are about
        self.assertRegex(request, r"^Make the heatmap calmer\.\n\nWhere it probably is, by docs/MAP\.md:\n- `dashboard/js/heatmap\.js`")
        price = MAIN.get("/api/all")["workers"][0]["result"]["mapped"]["call_wall"]["price"]
        said = self.find(b, f"{price:,.0f}" if price % 1 != .5 else f"{price:,.1f}", "/api/all shown on Cockpit")
        self.assertRegex(said, r"workers\[(NQ|ES)\]\.result\.mapped\.call_wall\.price")
        self.assertIn("made by gexsys/component.py", b.js("ASKS.number()"))
        self.find(b, "qqzz", "Nothing has")
        b.js("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))")
        self.assertEqual(json.loads(b.js(f"JSON.stringify([hits.hidden, {self.TAB}.hidden, seek.value])")), [True, False, ""])
        self.find(b, "levels.py", "gexsys/levels.py")          # a result leads to its place, and the box is empty again
        b.js("[...hits.querySelectorAll('a')].find(a => /levels\\.py/.test(a.hash)).click()")
        b.wait(f"!{self.TAB}.hidden && /call wall/.test({self.TAB}.querySelector('.file').innerText)", 20, "the file's own panel")
        b.wait(f"/run_tests/.test({self.TAB}.querySelector('.file').innerText)", 60, "its tests, counted after the files")
        self.assertIn("python tools/run_tests.py", b.js(f"{self.TAB}.querySelector('.file').innerText"))
        self.assertEqual(b.errors, [])

    def test_deciding_one_by_one_with_the_keys_and_taking_an_answer_back(self):
        b, key = BROWSER, "document.dispatchEvent(new KeyboardEvent('keydown', {key: '%s', bubbles: true}))"
        b.open(MAIN.url + "/dev?decide#decide")
        self.tab("decide")
        at = lambda: b.js("document.querySelector('#tab h2').textContent")
        self.assertEqual(at(), "Plain")
        b.wait("document.querySelector('.stage iframe')?.contentDocument.body.innerText.includes('m=NQ')", what="the look itself, large")
        for name, after in (("1", "Skin"), ("ArrowRight", "First idea"), ("3", "Second idea")):
            b.js(key % name)
            b.wait(f"document.querySelector('#tab h2').textContent === '{after}'", 10, f"{after} after {name}")
        b.wait("document.querySelector('.stage iframe')?.contentDocument.body.innerText.includes('id=second&m=NQ')", what="the idea's sketch")
        self.assertEqual({k: v["mark"] for k, v in MAIN.get("/api/dev/notes")["marks"].items()}, {"plain": "yes", "first": "no"})
        self.assertIn("Give INTRAQ this look: Plain", b.js("ASKS.all()"))
        b.js(key % "ArrowLeft")
        b.wait("document.querySelector('#tab h2').textContent === 'First idea'", 10, "the last answer taken back")
        b.js("mark('plain', {mark: ''})")
        b.wait("Object.keys(S.notes.marks).length === 0", 10, "no marks left")
        self.assertEqual((MAIN.get("/api/dev/notes")["marks"], b.errors), ({}, []))

    def test_what_waits_for_the_owner_is_ticked_or_answered(self):
        b = BROWSER
        b.open(MAIN.url + "/dev?todo#now")
        said = self.tab("now")
        for part in ("Hear each sound", "Delete the old branches?", "The first answers"):
            self.assertIn(part, said)
        b.js("document.querySelector('[data-done=todo-sounds]').click()")
        b.wait("(S.notes.marks['todo-sounds'] || {}).mark === 'yes' && document.querySelector('[data-done=todo-sounds]').checked", 10, "the tick kept")
        b.js("document.querySelector('[data-of=todo-old][data-answer=yes]').click()")
        b.wait("!!document.querySelector('[data-ask=decided]')", 10, "the answer, to hand on")
        self.assertIn("1. Delete the old branches? Yes.", b.js("ASKS.decided()"))
        b.js("document.querySelector('[data-of=todo-old][data-answer=yes]').click()")
        b.wait("!S.notes.marks['todo-old']", 10, "the answer taken back")
        b.js("document.querySelector('[data-done=todo-sounds]').click()")
        b.wait("!S.notes.marks['todo-sounds']", 10, "the tick taken back")
        self.assertEqual(b.errors, [])

    def test_a_strategy_is_read_and_its_questions_are_answered_in_its_own_tab(self):
        b, page = BROWSER, "document.querySelector('.plan-page')"
        b.open(MAIN.url + "/dev?strategy#now")
        said = self.tab("now")
        self.assertEqual(("Strategy: One rule" in said, "Build it?" in said), (True, False))
        self.assertNotIn("One rule", self.tab("looks"))                         # it is not one of the looks
        b.js("location.hash = 'strategies=rule'")
        b.wait(f"!!{page}", 10, "its page")
        b.js(f"{page}.kept = true; {page}.contentWindow.eval(\"parent.postMessage({{look: 'tall', h: 1234}}, '*')\")")
        b.wait(f"{page}.style.height === '1234px'", 10, "as tall as it is")
        b.js("document.querySelector('[data-of=rule-build][data-answer=yes]').click()")
        b.wait("!!document.querySelector('[data-ask=strategy]')", 10, "the answer, to hand on")
        self.assertRegex(b.js("ASKS.strategy()"), r"1\. Build it\? Yes\. \(Its page says how\. .*notes/looks/plain\.html")
        self.assertTrue(b.js(f"{page}.kept"))                                    # an answer does not load the page again
        b.js("document.querySelector('[data-of=rule-build][data-answer=yes]').click()")
        b.wait("!S.notes.marks['rule-build'] && !document.querySelector('[data-ask=strategy]')", 10, "the answer taken back")
        self.assertEqual(b.errors, [])


if __name__ == "__main__":
    unittest.main()
