"""The developer dashboard (dashboard/dev): the pages beside each other, two versions, the looks and drawings, pointing at a card.
In a real browser on the made-up day (tests/browser_day.py)."""
import json
import time
import unittest

from tests import browser_day
from tests.browser_day import open_page
from tests.page_look import PAGES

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

    def test_every_page_stands_beside_the_others_and_a_fault_is_named(self):
        b = BROWSER
        b.open(MAIN.url + "/dev?pages#pages")
        b.wait("!!stills && document.querySelectorAll('.pages iframe').length === stills.list.length", 60, "the pictures of all pages")
        got = json.loads(b.js("JSON.stringify(stills.list.map(s => [s.id, s.bad]))"))
        self.assertEqual((sorted(p for p, _ in got), [x for x in got if x[1]]), (sorted(p for p in PAGES if " " not in p), []))
        self.assertEqual(json.loads(b.js("JSON.stringify([...document.querySelectorAll('.pages iframe')].map(f => f.contentDocument.scripts.length))")), [0] * len(got))        # still: no code runs in them
        w = "document.querySelector('.walker')"
        b.js("(async () => { window.w = await walker('NQ', 'dark'); await settled(w); [...w.contentDocument.querySelectorAll('#cockpitView [data-card]')].find(c => c.checkVisibility()).append('NaN pts'); window.said = faults(w); w.remove(); })()")
        b.wait("!!window.said", 30, "the faults of a page with a broken number")
        self.assertIn("NaN", b.js("window.said.join()"))
        self.assertEqual((b.js(f"!{w}"), b.errors), (True, []))

    def test_two_versions_lie_on_each_other_and_only_what_differs_is_named(self):
        b = BROWSER
        b.open(MAIN.url + "/dev?was#now")
        opens = {"js/cockpit.js": ["cockpit", "Cockpit"], "js/cockpit-ladder.js": ["cockpit", "Cockpit"], "js/chart.js": ["cockpit", "The chart"], "js/chart-axis.js": ["cockpit", "The chart"],
                 "js/price.js": ["cockpit", "The price"], "js/heatmap.js": ["heatmap", "Heatmap"], "js/levels.js": ["levels", "Levels"], "js/live-table.js": ["", "Live-table"], "js/core.js": ["", "Shared code"],
                 "assets/library.js": ["", "The library"], "js/chart.js js/cockpit-map.js js/cockpit.js js/levels.js": ["cockpit", "The chart, cockpit, levels"], "js/chart.js js/levels.js": ["levels", "The chart, levels"]}
        self.assertEqual(json.loads(b.js(f"JSON.stringify(Object.fromEntries({json.dumps(list(opens))}.map(k => [k, [wasPage({{files: k.split(' ')}}), wasParts({{files: k.split(' ')}})]])))")), opens)
        b.js(self.SAME + ", WAS.page = 'levels', location.hash = 'was'")          # a change to a part of the Cockpit opens at the Cockpit
        b.wait("Object.values(WAS.found).some(f => f.why || f.pages.slice(0, 4).every(p => p.n !== null)) && WAS.looks > 0", 45, "the first four pages of both compared")
        self.assertEqual(json.loads(b.js("JSON.stringify(Object.values(WAS.found).map(f => [f.why || '', f.pages.slice(0, 4).map(p => [p.id, p.n])]))")),
                         [["", [["levels", 0], ["ladder", 0], ["heatmap", 0], ["cockpit", 0]]]])                # the same code on the same numbers
        got = json.loads(b.js("""(() => {
          const [, now] = WAS.two, card = [...now.contentDocument.querySelectorAll('#cockpitView [data-card] b, #cockpitView [data-card] span')].find(e => e.checkVisibility() && !e.children.length && /^[a-z ]{4,}$/i.test(e.textContent));
          card.textContent = 'ANOTHER WORD HERE';
          wasCompare();
          return JSON.stringify([WAS.page, WAS.parts.map(p => [p.kind, p.said]), card.classList.contains('was-r'), document.getElementById('wasList').innerText.includes('ANOTHER WORD HERE')]); })()"""))
        self.assertEqual(got, ["cockpit", [["other words", "ANOTHER WORD HERE"]], True, True])
        b.js("window.kept = localStorage.length, WAS.two[0].contentWindow.eval(`localStorage.setItem('left', '1')`), WAS.two[0].contentWindow.fetch('/api/dev/mark', {method: 'POST'}).then(() => { window.sent = 'sent'; }, e => { window.sent = e.message; }), true")
        b.wait("!!window.sent", 10, "the answer to a copy that wants to send something")
        self.assertEqual(json.loads(b.js("JSON.stringify([/only looks/.test(sent), localStorage.length === kept, localStorage.getItem('left')])")), [True, True, None])
        turns = "document.dispatchEvent(new KeyboardEvent('keydown', {key: 'b', bubbles: true})), WAS.show"
        self.assertEqual([b.js("WAS.show"), b.js(turns), b.js(turns)], ["both", "before", "after"])
        b.js("location.hash = 'now'")                          # leaving ends the walk and takes its copies away
        b.wait("!document.querySelector('.walker, iframe')", 30, "no copy of the app left")
        b.js("location.hash = 'was'")                          # and leaving while a page is still being compared ends that too
        b.wait("WAS.two && WAS.two.every(f => f.isConnected && f.contentDocument.querySelector('.area') && f.contentDocument.readyState !== 'loading')", 30, "both versions loading again, their code there")
        b.js("wasTurn('levels'), location.hash = 'now'")
        b.wait("!document.querySelector('iframe')", 30, "no copy of the app left")
        time.sleep(1)
        self.assertEqual(b.errors, [])

    def test_what_is_drawn_elsewhere_has_its_two_pictures_and_what_was_found(self):
        b = BROWSER
        b.open(MAIN.url + "/dev?pair#now")
        b.js(self.SAME + ", tone = 'light', location.hash = 'was=chart'")
        two = "WAS.two.length === 2 && WAS.two.every(f => f.isConnected && /side=/.test((f.contentDocument.body || {}).textContent))"
        seen = lambda: json.loads(b.js("JSON.stringify(WAS.two.map(f => f.contentDocument.getElementById('p').textContent))"))
        b.wait(two, 20, "the two pictures")
        self.assertEqual(seen(), [f"?m=NQ&theme=light&side={s}&at=0" for s in ("before", "after")])
        said = b.js(self.TAB + ".innerText")
        for words in ("On TradingView's chart", "The chart elsewhere", "Drawn by a test.", "Look at NQ.", "Better now", "One <b>", "The same twice"):
            self.assertIn(words, said)
        b.js("document.querySelector('[data-moment=\"1\"]').click(), document.querySelector('[data-mkt=ES]').click()")
        b.wait(two, 20, "the other market's two at the other moment")
        self.assertEqual(seen(), [f"?m=ES&theme=light&side={s}&at=1" for s in ("before", "after")])
        self.assertIn("ES at noon.", b.js(self.TAB + ".innerText"))
        self.assertIn("`one.pine`", b.js("ASKS.was()"))
        turns = "document.dispatchEvent(new KeyboardEvent('keydown', {key: 'b', bubbles: true})), [WAS.show, WAS.two[1].style.clipPath].join()"
        self.assertEqual([b.js(turns), b.js(turns)], ["before,inset(0px 0px 0px 100%)", "after,inset(0px 0px 0px 0%)"])
        b.js("mkt = 'NQ', document.querySelector('[data-was=now]').click()")                 # from it to a change of the pages, and back
        b.wait("WAS.two.every(f => f.isConnected && f.src.endsWith('/dev/was/now/'))", 20, "both versions of the pages")
        b.js("document.querySelector('[data-was=chart]').click()")
        b.wait(two, 20, "the two pictures again")
        b.wait("!document.querySelector('.walker')", 30, "no version still being gone through")
        b.js("WAS.moment = 0, WAS.show = 'both', location.hash = 'now'")
        self.assertEqual(b.errors, [])

    def test_all_looks_stand_as_pictures_until_one_is_opened(self):
        b = BROWSER
        b.open(MAIN.url + "/dev#looks")
        b.js("localStorage.removeItem('intraq.dev.opened')")
        b.open(MAIN.url + "/dev?wall#looks")
        said = self.tab("looks")
        self.assertIn("To decide, 2", said)
        self.assertEqual(json.loads(b.js("JSON.stringify([...document.querySelectorAll('.wall button')].map(x => x.innerText.replace(/\\s+/g, ' ').trim()))")),
                         ["Plain not opened yet A page of its own.", "Skin not opened yet The app in other clothes."])
        b.wait("document.querySelector('.wall img').naturalWidth === 1", 10, "the picture of the first look")
        b.js("document.querySelector('.wall [data-pick=plain]').click()")
        b.wait("document.querySelector('.stage iframe')?.contentDocument.body.innerText.includes('m=NQ')", what="the look itself")
        b.js("document.querySelector('[data-mark=later]').click()")
        b.wait("S.notes.marks.plain?.mark === 'later'", 10, "the answer kept")
        b.js("document.activeElement.blur(), document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))")
        self.assertEqual(b.js("[...document.querySelectorAll('.looks h2')].map(x => x.textContent).join(' | ')"), "To decide, 1 | Not now, 1")
        self.assertNotIn("not opened yet", b.js("document.querySelector('.wall [data-pick=plain]').innerText"))
        b.js("mark('plain', {mark: '', note: ''})")
        b.wait("!(S.notes.marks.plain || {}).mark", 10, "the answer taken back")
        self.assertEqual(b.js("""(() => { const l = S.notes.looks.find(x => x.id === 'plain'), n = () => +document.querySelector('[data-only=skin] sup').textContent, was = n();
          l.whole = true; drawLooks(); const now = n(); delete l.whole; drawLooks(); return [was, now]; })()"""), [1, 2])      # a look for every page, though it is no skin
        self.assertEqual(json.loads(b.js("""(() => { const l = S.notes.looks.find(x => x.id === 'skin'), n = undecided().length; l.built = 'Built on 22 Dec.'; drawLooks();
          const groups = [...document.querySelectorAll('.looks h2')].map(x => x.textContent); document.querySelector('.wall [data-pick=skin]').click(); const side = document.querySelector('.look aside');
          return JSON.stringify([groups, n - undecided().length, side.innerText.includes('Built on 22 Dec.'), side.querySelectorAll('[data-mark], textarea').length]); })()""")),
                         [["To decide, 1", "Built, 1"], 1, True, 0])
        self.assertEqual(b.errors, [])

    def test_every_drawing_is_drawn_again_and_one_without_the_apps_colours_is_named(self):
        b = BROWSER
        b.open(MAIN.url + "/dev?redraw#looks")                 # 27 Dec 2026: one changed line in terminal.css took the colours of every look, and nothing said so
        self.tab("looks")
        b.js("document.getElementById('redraw').click()")
        b.wait("/ in \\d+ drawings/.test(document.getElementById('redrawn').innerText)", 30, "the end of the check")
        self.assertIn("4 faults in 6 drawings", b.js("document.querySelector('#redrawn h2').textContent"))
        self.assertEqual(sorted(json.loads(b.js("JSON.stringify([...document.querySelectorAll('#redrawn .rows > div')].map(r => [...r.children].map(x => x.textContent)))"))),
                         [[name, t, "it has none of the app's colours"] for name in ("One rule", "Plain") for t in ("dark", "light")])
        self.assertIn("Plain: dark: it has none of the app's colours", b.js("ASKS.redraw()"))
        self.assertFalse(b.js("!!document.querySelector('.walker')"))
        self.assertEqual(b.errors, [])

    def test_a_skin_dresses_the_app_and_changes_nothing_the_owner_chose(self):
        b, memory = open_page(MAIN), "JSON.stringify({...localStorage, 'intraq.dev.opened': 0, 'intraq.dev.here': 0})"        # all but the dashboard's own two: looks opened, last visit
        b.js("localStorage.setItem('gex.ui', 'rose')")         # a look lies over the usual one, whatever the owner uses
        self.addCleanup(b.js, "localStorage.removeItem('gex.ui')")
        kept = b.js(memory)
        b.open(MAIN.url + "/dev#looks")
        self.tab("looks")
        b.js("document.querySelector('[data-pick=skin]').click()")
        inside = "document.querySelector('.stage iframe').contentWindow"
        b.wait(f"{inside}.eval('page') === 'levels' && {inside}.getComputedStyle({inside}.document.body).letterSpacing === '7px'", 20, "the app in the skin")
        b.js("document.querySelector('[data-mkt=ES]').click()")
        b.wait(f"{inside}.eval(\"typeof market !== 'undefined' && market\") === 'ES' && {inside}.eval('page') === 'levels'", 20, "the other market")
        self.assertEqual(b.js(f"{inside}.document.documentElement.dataset.ui"), "holo")
        self.assertEqual(json.loads(b.js(memory)), json.loads(kept))
        self.assertEqual(b.errors, [])

    def inside(self, b, page: str) -> str:
        """The app in the dashboard's frame, once the dashboard has put it on this page."""
        b.wait(f"(document.querySelector('.stage iframe') || {{dataset: {{}}}}).dataset.shows === '{page}'", 20, "the app in its frame")
        return "document.querySelector('.stage iframe').contentWindow"

    def test_pointing_at_a_card_names_its_code_and_puts_a_wish_on_the_list(self):
        b = BROWSER
        b.open(MAIN.url + "/dev#point")
        w = self.inside(b, "cockpit")
        b.js(f"{w}.eval(\"setPage('levels')\")")
        click = "(() => { const e = %s.document.querySelector('%s'); for(const k of ['pointerdown', 'mousedown', 'click']) e.dispatchEvent(new (%s.MouseEvent)(k, {bubbles: true, cancelable: true})); })()"
        b.js(click % (w, "[data-card=\"levels.level-map\"] .head", w))
        b.wait("!!document.getElementById('wish')", 10, "the card's own panel")
        named = json.loads(b.js("JSON.stringify(Object.fromEntries([...document.querySelector('.stage iframe').contentDocument.querySelectorAll('[data-card]')].map(c => [c.dataset.card, drawnBy(c).map(x => x.name)])))"))
        self.assertGreater(len(named), 70)
        self.assertEqual([c for c, by in named.items() if not by], ["indicator.install"])         # fixed words: no code draws it
        for card, by in {"cockpit.changes": ["ckRender", "ckChanges", "lwPassed"], "cockpit.chart": ["CKC", "heatChart"], "bias.regime-strip": ["renderLedger"], "levels.changes": ["renderPlan"]}.items():
            self.assertEqual(named[card], by)
        self.assertRegex(b.js("document.getElementById('spot').innerText"), r"(?s)^Level map.*renderLevelMap\s+levels\.js, line \d+")
        b.js("document.getElementById('wish').value = 'Bigger names. Two lines are fine.', document.getElementById('wish').dispatchEvent(new Event('input'))")
        b.js("document.querySelector('[data-try=bigger]').click(), document.querySelector('[data-try=up]').click()")        # tried on the card itself
        card = "document.querySelector('.stage iframe').contentDocument.querySelector('[data-card=\"levels.level-map\"]')"
        self.assertTrue(b.js(f"{card}.style.getPropertyValue('--fs-base').endsWith('px')"))
        text = b.js("ASKS.spot()")
        for part in ("What I want: Bigger names. Two lines are fine.", 'Levels, the card "Level map" (data-card="levels.level-map"', "renderLevelMap() in dashboard/js/levels.js line ",
                     "want: its letters at 110% of today's; 1 place further up, "):
            self.assertIn(part, text)
        b.js("document.querySelector('[data-try=\"\"]').click()")
        self.assertEqual(json.loads(b.js(f"JSON.stringify([{card}.style.length, tried()])")), [0, ""])
        b.js("document.getElementById('keep').click()")
        b.wait("/On your list/.test(document.getElementById('saved').textContent)", 10, "the wish on the list")
        got = MAIN.get("/api/dev/notes")
        own = got["ideas"][-1]
        self.assertEqual((own["title"], own["where"], got["marks"][own["id"]]["mark"]), ("Bigger names", "Levels: Level map", "yes"))
        self.tab("ideas")                                                                        # the one just written is the open one, and its text can be changed
        self.assertEqual(b.js("document.getElementById('ownSee').value"), "Bigger names. Two lines are fine.")
        b.js("(e => { e.value = 'Bigger names on the ladder too.'; e.dispatchEvent(new Event('change')); })(document.getElementById('ownSee'))")
        b.wait("S.notes.ideas.some(i => i.see === 'Bigger names on the ladder too.')", 10, "the changed text kept")
        self.assertEqual([(i["title"], i["see"]) for i in MAIN.get("/api/dev/notes")["ideas"] if i.get("mine")], [("Bigger names", "Bigger names on the ladder too.")])
        b.js("document.getElementById('gone').click(), document.getElementById('gone').click()")
        b.wait(f"!{self.TAB}.innerText.includes('Bigger names')", 10, "the wish gone")
        self.assertEqual([i["id"] for i in MAIN.get("/api/dev/notes")["ideas"]], ["first", "second", "done"])
        self.assertEqual(b.errors, [])

    def test_a_look_made_by_hand_dresses_the_app_and_can_be_kept(self):
        b = BROWSER
        b.open(MAIN.url + "/dev#looks")
        self.tab("looks")
        b.js("document.querySelector('[data-pick=make]').click()")
        w = self.inside(b, "cockpit")
        b.wait("!document.querySelector('[data-colour=page]').disabled", 10, "the maker")
        b.js("(() => { const set = (s, v) => { const i = document.querySelector(s); i.value = v; i.oninput(); i.onchange(); }; set('[data-colour=page]', '#10231c'); set('[data-colour=ink]', '#31473d'); set('[data-size=fs]', 110); })()")
        self.assertEqual(b.js(f"{w}.getComputedStyle({w}.document.body).backgroundColor"), "rgb(16, 35, 28)")
        self.assertIn("too faint", b.js("document.getElementById('faint').textContent"))
        b.js("document.getElementById('lookName').value = 'Felt', document.getElementById('keepLook').click()")
        b.wait("document.querySelector('.look aside h2').textContent === 'Felt'", 10, "the look on the list")
        look = MAIN.get("/api/dev/notes")["looks"][-1]
        w = self.inside(b, "cockpit")
        b.wait(f"{w}.getComputedStyle({w}.document.body).backgroundColor === 'rgb(16, 35, 28)'", 10, "the app in the kept look")
        self.assertRegex(b.js("ASKS[look]()"), "Give INTRAQ this look: Felt")
        b.js("document.getElementById('gone').click(), document.getElementById('gone').click()")
        b.wait("!document.querySelector(`[data-pick='" + look["id"] + "']`)", 10, "the look gone")
        self.assertEqual(b.errors, [])


if __name__ == "__main__":
    unittest.main()
