"""What single cards show and do: their numbers against the app's own answers, folds, the chart as it stands, the banner, the wires of Data health, the keys.
In a real browser on the made-up day (tests/browser_day.py)."""
import json
import unittest

from tests import browser_day, replay_fixture
from tests.browser_day import STARTED, open_page, number, worker
from tests.page_look import go, look, shut_folds

MAIN = BROWSER = DAY = None                              # browser_day.start fills them


def setUpModule():
    browser_day.start(globals())


class PatchBay(unittest.TestCase):
    NAMED = {"NEOS": ("neos",), "Global X": ("global x",), "GitHub": ("github", "git:", "hosted site", "archive branch", "this site's own"), "Tradier": ("tradier",), "Yahoo Finance": ("yahoo",), "London Strategic Edge": ("london strategic",),
             "Truth Social": ("truth social",), "ForexFactory": ("forexfactory",), "CFTC": ("cftc",)}

    def test_every_wire_is_a_source_the_app_names(self):
        """Data health's second view, counted again from /api/sources: which provider feeds which page, and what goes dark without one."""
        b = open_page(MAIN)
        go(b, "health")
        self.assertFalse(b.js("document.getElementById('hlList').hidden"))                     # the list comes first, as ever
        b.js("document.querySelector('#hlWays [data-v=board]').click()")
        page = lambda p: {"TradingView paste": "Copy for TradingView", "Weekly recap": "Briefings", "Top ticker": "The ticker"}.get(p, p[0].upper() + p[1:])
        want = {}
        for r in MAIN.get("/api/sources")["sources"]:
            for who, words in self.NAMED.items():
                if any(w in r["provider"].lower() for w in words):
                    for p in map(page, r["pages"]):
                        for q in (p, "Cockpit") if p == "Levels" else (p,):
                            want.setdefault((who, q), set()).add(r["name"])
        wires = b.js("[...document.querySelectorAll('#hlBoard path')].map(e => [e.dataset.f, e.dataset.p, (e.getAttribute('d') || '').startsWith('M')])")
        self.assertEqual({(f, p) for f, p, _ in wires if f in self.NAMED}, set(want))
        self.assertTrue(all(drawn for _, _, drawn in wires))
        b.js("document.querySelector('#hlBoard [data-n=\"Yahoo Finance\"]').click()")
        lost = dict(b.js("[...document.querySelectorAll('#hlBoard .lost')].map(e => [e.dataset.n, +e.querySelector('small').textContent.match(/\\d+/)[0]])"))
        self.assertEqual(lost, {p: len(names) for (who, p), names in want.items() if who == "Yahoo Finance"})
        # 29 Dec 2026: with the 19th provider a row was 29.5 px high and its two lines of words 32.7
        room = b.js("(() => { const c = document.querySelector('#hlBoard .hb-c'), last = c.lastElementChild; while(c.children.length < 24) c.append(last.cloneNode(true));"
                    " return Math.min(...[...c.children].map(e => e.getBoundingClientRect().height - e.querySelector('span').getBoundingClientRect().height)); })()")
        self.assertGreater(room, 2)
        b.js("document.querySelector('#hlWays [data-v=list]').click()")
        self.assertEqual(b.errors, [])


class EveryPage(unittest.TestCase):
    def test_the_cards_that_carry_the_levels_say_their_time_with_notes_off(self):
        """23 Dec 2026: shortening the pages took the "as of" off four of them; in a Sandbox tile nothing else gives it."""
        b = open_page(MAIN)
        self.assertFalse(b.js("document.body.classList.contains('notes')"))
        for page, cards in {"cockpit": ("banner", "field-ladder", "gauges", "charm-clock"), "levels": ("plan",), "bias": ("verdict", "scenarios"),
                            "heatmap": ("heatmap",)}.items():
            look(b, page)
            for c in cards:
                self.assertRegex(b.js(f"document.querySelector('[data-card=\"{page}.{c}\"]').innerText"), r"\d:\d\d\s?[AP]M", f"{page}.{c}")

    def test_an_unclear_day_has_the_models_reason_and_a_new_minute_moves_nothing(self):
        """29 Dec 2026: the Bias page said "net gamma and the distance to zero gamma do not both point one way" of a day on which they did, and only a weak vote left
        the side open. "just now" became "1 min ago" once a minute, and the page's bar got a second row. The mark of a line on its way measured 0 x 0."""
        b = open_page(MAIN)
        look(b, "bias")
        say = lambda why: b.js(f"(() => {{ const w = curW(), s = w.result.summary, was = [s.regime, s.regime_vote]; s.regime = 'INDETERMINATE'; s.regime_vote = {json.dumps(why)}; renderBias(w);"
                               " const t = document.querySelector('#biasCard .bv-rec').textContent; [s.regime, s.regime_vote] = was; renderBias(w); return t; })()")
        self.assertEqual(say({"version": "v1", "why": "weak", "bigger": "calls", "strength": .132}), "The model does not call a side: calls counted 13% less would turn it.")
        self.assertEqual(say({}), "The net gamma and the distance to zero gamma do not both point one way.")            # a reading saved before the rule
        for width in (1920, 1366, 900):
            b.size(width)
            look(b, "levels")
            size = "['just now', '1 min ago', '59 min ago'].map(t => { const a = document.querySelector('#status .ago'), was = a.textContent; a.textContent = t; const r = [a.offsetWidth, document.querySelector('.pagebar').offsetHeight]; a.textContent = was; return r.join(); })"
            self.assertEqual(len(set(b.js(size))), 1, width)
        b.size(1366)
        self.assertEqual(b.js("['h2', 'p', 'span'].map(t => { const e = document.createElement(t); e.innerHTML = '<span class=\"skeleton sk-line\">Loading</span>'; document.body.append(e); const r = [e.firstChild.offsetWidth, e.firstChild.offsetHeight]; e.remove(); return r; })"),
                         [[120, 12]] * 3)
        self.assertEqual(b.errors, [])

    def test_a_folded_card_opens_and_stays_open(self):
        b = open_page(MAIN)
        shut_folds(b)
        go(b, "quant")
        card = "document.querySelector('[data-card=\"quant.regime\"]')"
        body = f"!!{card}.querySelector('#qtReg').getClientRects().length"
        self.assertFalse(b.js(body))
        self.assertLess(b.js(f"{card}.getBoundingClientRect().height"), 80)       # no blank space kept for what is shut
        b.js(f"{card}.querySelector('h2').click(), true")
        self.assertTrue(b.js(body))
        open_page(MAIN)
        go(b, "quant")
        self.assertTrue(b.js(body))                                               # this browser remembers it
        self.assertEqual(b.js(f"{card}.querySelector('.foldbtn').getAttribute('aria-expanded')"), "true")
        shut_folds(b)

    def test_a_chart_stands_still_once_it_is_drawn(self):
        """26 Dec 2026: the price axis takes its width from its labels, after the chart's view was set. It cut the day's first bars off, and the next
        refresh, 15 seconds later, moved the whole chart: after every opening and every switch of market. A reader's own zoom stays."""
        view = """(async () => { const now = () => { const r = %s.chart.timeScale().getVisibleLogicalRange(), p = y => Math.round(%s.series.coordinateToPrice(y));
            return JSON.stringify([Math.round(r.from), Math.round(r.to), p(0), p(200)]); };
          let was = now(), still = 0; for(let i = 0; i < 100 && still < 8; i++){ await new Promise(r => setTimeout(r, 100)); const v = now(); still = v === was ? still + 1 : 0; was = v; }
          return was; })()"""                                     # once it has been the same for 0.8 s: a busy test computer draws late
        b = open_page(MAIN)
        for page, chart, again, ready in (("the price chart", "CKC", "renderCockpit()", "CKC.key === market"), ("heatmap", "HMC", "renderHeatmap()", "HMC.key === market + hmTf")):
            go(b, page)
            for m in ("ES", "NQ"):
                b.js(f"setMarket('{m}'), true")
                b.wait(ready, 20, f"{m}'s chart on {page}")
                was = b.js(view % (chart, chart))
                b.js(f"{again}, true")
                self.assertEqual(b.js(view % (chart, chart)), was, (page, m))
            b.js(f"{chart}.mine(), {chart}.chart.timeScale().setVisibleLogicalRange({{from: 40, to: 80}}), true")
            for _ in range(2):                                       # as zoomed, then after a refresh
                self.assertEqual(json.loads(b.js(view % (chart, chart)))[:2], [40, 80], page)
                b.js(f"{again}, true")

    def test_a_view_asked_for_on_a_busy_computer_is_the_one_painted(self):
        """27 Dec 2026: the timer that makes room beside a reader's zoom ran before the chart's own new view was painted, and the whole chart stood
        one candle aside. On GitHub's busy servers two copies of the same page differed by it, and a merge was refused."""
        b = open_page(MAIN)
        go(b, "heatmap")
        b.wait("HMC.key === market + hmTf", 20, "the chart")
        own, now, held = json.loads(b.js("""(async () => {
          const ts = HMC.chart.timeScale(), raf = window.requestAnimationFrame, held = [], nap = ms => new Promise(r => setTimeout(r, ms));
          const view = () => { const r = ts.getVisibleLogicalRange(); return [Math.round(r.from), Math.round(r.to)]; }, draw = () => { HMC.reset(); HMC.draw(); };
          draw(); await new Promise(r => raf(() => raf(r))); await nap(700); const own = view();
          ts.setVisibleLogicalRange({from: own[0], to: own[1] - 8}); await new Promise(r => raf(() => raf(r)));       // painted with too little room: the timer runs
          try { window.requestAnimationFrame = f => held.push(f); draw(); await nap(400); }                          // nothing is painted while it ends
          finally { window.requestAnimationFrame = raf; held.forEach(f => raf(f)); }
          await nap(700);
          return JSON.stringify([own, view(), held.length]); })()"""))
        self.assertGreater(held, 0)
        self.assertEqual(now, own)

    def test_the_glossary_has_one_heading_per_letter(self):
        b = open_page(MAIN)
        go(b, "glossary")
        heads = b.js("[...document.querySelectorAll('#glList .gl-letter')].map(e => e.textContent)")
        self.assertEqual(heads, sorted(set(heads)))                 # "#" once, for 0DTE, 3-year rank and 80% band together
        self.assertEqual(heads[0], "#")

    def test_a_weekly_recap_shows_its_changes_as_they_were_saved(self):
        """26 Dec 2026: 1.946% was saved as 1.95 and rounded again, so +2.0% stood above "The Dow rose 1.9%"."""
        b = open_page(MAIN)
        go(b, "briefings")
        got = b.js("""(() => { const was = [brief, briefPick]; try { const x = {kind: "weekly", id: "w", title: "Weekly recap", session: "2026-12-24", slot: "2026-12-24T22:00:00+00:00",
              generated_at: "2026-12-24T22:41:00+00:00", headline: "The Dow rose 1.9%.", indexes: [{name: "Dow", close: 50539.15, pct: 1.95}, {name: "VIX", close: 14.82, pct: -14.78}],
              sections: [{title: "Price action", text: "The Dow rose 1.9%."}], headlines: [], markets: [], calendar: [], posts: {}};
            brief = {latest: {weekly: x}, by_id: {w: x}, history: [], next: {}}; briefPick = "weekly"; renderBriefings(); return $("briefMeta").textContent; }
          finally { [brief, briefPick] = was; } })()""")
        self.assertIn("Dow +1.95%", got)
        self.assertIn("14.78%", got)

    def test_no_word_lies_over_a_number_in_a_narrow_banner(self):
        """26 Dec 2026: in the Sandbox's half-width tiles "+γ positive gamma" ran into the zero gamma beside it, and ranges were cut off.
        Also with the wide letters of a computer that lacks Bahnschrift (GitHub's), where a range was cut off after the first repair."""
        over = """(() => { const out = [], tiles = [...document.querySelectorAll('#sandboxView iframe')].map(f => f.contentDocument.querySelector('.ck-nums')).filter(n => n && n.offsetParent);
          for(const n of tiles){ const W = n.getBoundingClientRect(), box = [...n.querySelectorAll('.ck-ro > *')].filter(e => e.textContent.trim()).map(e => { const r = n.ownerDocument.createRange(); r.selectNodeContents(e); return [e.textContent.trim(), r.getBoundingClientRect()]; });
            for(const [t, r] of box){ if(r.right > W.right + 1) out.push('cut off: ' + t); for(const [s, q] of box) if(t < s && r.left < q.right - 1 && q.left < r.right - 1 && r.top < q.bottom - 3 && q.top < r.bottom - 3) out.push(t + ' over ' + s); } }
          return JSON.stringify([tiles.length, out]); })()"""
        b = open_page(MAIN)
        for width in (1366, 900):
            b.size(width)
            look(b, "sandbox")
            b.wait("[...document.querySelectorAll('#sandboxView iframe')].filter(f => f.contentDocument && f.contentDocument.querySelector('.ck-nums')).length >= 2", 20, "both markets' banner tiles")
            for letters in ("", "Courier New"):
                b.js(f"document.querySelectorAll('#sandboxView iframe').forEach(f => f.contentDocument.documentElement.style.setProperty('--num', '{letters}')), true")
                b.wait("[...document.querySelectorAll('#sandboxView iframe')].map(f => f.contentDocument.getElementById('ckGo')).every(g => !g || !g.firstChild || !g.offsetParent || Math.abs(g.clientWidth - g.firstChild.clientWidth) <= 1)",
                       5, "the small curve to fit its place again")
                self.assertEqual(json.loads(b.js(over)), [2, []], (width, letters or "the page's own letters"))

    def test_the_orders_at_a_level_stand_in_their_own_row(self):
        """30 Dec 2026: at 1366 and 900 px the ladder's "... waiting" of one level lay on the next row, on the live price too, and read as that one's.
        With the wide letters of GitHub's computer it ran into a long name of its own row."""
        look_at = """(() => { const out = [], box = e => { const r = document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect(); }, rows = [...document.querySelectorAll('#ckLad .ck-row')];
          lbOrders = () => ({side: 1, shares: 500000, times: 10}); ckWaits();      // "500k waiting, 10.0×": made up, and long on purpose
          const words = rows.flatMap(row => [...row.querySelectorAll('.ck-n,.ck-sh,.ck-p,.ck-d,.ck-hv,.ck-bar,.ck-ow')].filter(e => e.textContent.trim() || e.matches('.ck-bar')).map(e => [row, e, e.matches('.ck-bar') ? e.getBoundingClientRect() : box(e)])), ow = words.filter(w => w[1].matches('.ck-ow'));
          for(const [row, e, r] of ow){ const R = row.getBoundingClientRect(); if(r.top < R.top - 1 || r.bottom > R.bottom + 1) out.push('out of its row: ' + row.textContent);
            for(const [, f, q] of words) if(f !== e && r.left < q.right - 1 && q.left < r.right - 1 && r.top < q.bottom - 3.5 && q.top < r.bottom - 3.5) out.push(e.textContent + ' over ' + f.textContent + ' in ' + row.textContent); }      // a letter's box has some 3 px of air above and below
          return JSON.stringify([ow.length > 3 && ow.length === rows.filter(r => !r.matches('.ck-px')).length, out]); })()"""
        b = open_page(MAIN)
        go(b, "the price chart")
        for width in (1920, 1366, 900):
            b.size(width)
            for m in ("NQ", "ES"):
                b.js(f"setMarket('{m}'), true")
                b.wait("document.querySelectorAll('#ckLad .ck-ow').length > 3", 20, f"{m}'s ladder")
                for letters in ("", "Courier New"):
                    b.js(f"for(const x of ['--num', '--sans', '--mono']) document.documentElement.style.setProperty(x, '{letters}'); document.querySelectorAll('#ckLad .ck-ow').forEach(e => {{ e.dataset.t = '' }}), true")
                    self.assertEqual(json.loads(b.js(look_at)), [True, []], (width, m, letters or "the page's own letters"))


class Numbers(unittest.TestCase):
    def test_the_levels_page_shows_the_numbers_the_app_worked_out(self):
        b = open_page(MAIN)
        for m in ("NQ", "ES"):
            b.js(f"setMarket('{m}'), true")
            go(b, "levels")
            r = worker(MAIN, m)["result"]["mapped"]
            tiles = b.js("Object.fromEntries([...document.querySelectorAll('#keyStrip .stat')].map(s => "
                         "[s.querySelector('.eyebrow').textContent.trim(), s.querySelector('.v').textContent]))")
            want = {"Zero gamma (est.)": r["zero_gamma"]["price"], "Call wall": r["call_wall"]["price"], "Put wall": r["put_wall"]["price"]}
            for name, v in want.items():
                self.assertAlmostEqual(number(tiles[name]), v, delta=0.26, msg=f"{m} {name}")
            self.assertAlmostEqual(number(tiles["Expected move today"]), 
                                   worker(MAIN, m)["result"]["summary"]["extras"]["expected_move"]["daily_points"] * r["mapping"]["factor"], delta=0.6)
            self.assertAlmostEqual(number(b.js("document.querySelector('#lvHead .lvh-big').textContent")), r["futures_equiv_of_ref"], delta=0.26)

    def test_a_new_pass_reaches_the_screen_without_a_reload(self):
        s = replay_fixture.Server(DAY, "--start", "09:30", "--end", "09:42")
        self.addCleanup(s.close)
        s.next(2)
        b = open_page(s)
        go(b, "levels")
        read = "[document.querySelector('#lvHead .lvh-big').textContent, document.querySelector('#status').textContent]"
        price, chips = b.js(read)
        self.assertIn("Updated 9:31 AM ET", chips)
        s.next(6)                                                   # to 9:41
        b.js("load().then(() => true)")                             # what the page's own 20-second timer calls
        b.wait(f"{read}[1].includes('Updated 9:41 AM ET')", what="the new pass")
        b.wait(f"{read}[0] !== {json.dumps(price)}", what="the new price")

    def test_the_price_on_the_levels_pages_is_the_price_now(self):
        """The owner, 28 Dec 2026, 6:01 PM ET: "the reference price isn't live, it doesn't update by the second". The card, the head of Levels and the
        Live table showed the price of the last calculation, 4:00 PM, beside a chart that moved. The price now leads, the reference price stands under it."""
        b = open_page(MAIN)
        go(b, "levels")
        b.js("""(() => { openFold("lvMore"); const t = s => document.querySelector(s).textContent.replace(/\\s+/g, " ").trim();
          window.feed = p => { livePx[market] = {price: p, t: Date.now() / 1000, way: "feed", k: 1, candles: []}; livePxT = Date.now(); if(lvWas) lvWas.at = -1e9; if(ldWas) ldWas.at = -1e9; ckTick(); };
          window.say = () => ({head: t("#lvHead .lvh-big"), from: t("#lvHead .eyebrow"), card: t("#priceCard .big"), row: t("#priceCard .kv"), ladder: t("#ladder .now"), pill: t("#lvMap .m-pillt"), top: t('#ticker [data-px="NQ"]'),
            wall: t("#keyStrip .stat:nth-child(2) .s"), over: [...document.querySelectorAll("#ladder > *")].findIndex(e => e.matches(".now")) < [...document.querySelectorAll("#ladder > *")].findIndex(e => /Call wall/.test(e.textContent))});
          return true; })()""")
        r = worker(MAIN, "NQ")["result"]["mapped"]
        ref, wall = f"{r['futures_equiv_of_ref']:,.2f}", round(r["call_wall"]["price"] * 4) / 4
        was = b.js("say()")
        self.assertEqual((was["head"], was["card"]), (ref, ref))                     # no other price: the reference price, by its name
        self.assertNotIn("live", was["from"])
        for p, side in ((wall - 5, "above the price"), (wall + 5, "below the price"), (wall + 6.25, "below the price")):
            got, want = b.js(f"(feed({p}), say())"), f"{p:,.2f}"
            self.assertEqual({got[k] for k in ("head", "card", "top")}, {want}, got)       # one price, wherever it stands
            self.assertEqual((got["ladder"], got["pill"].split()[-1]), (f"PRICE {want}", want))
            self.assertRegex(got["from"], r"^NQ futures · live · \d+:\d\d:\d\d [AP]M ET")
            self.assertTrue(got["row"].startswith("Reference price · ") and got["row"].endswith(ref), got["row"])
            self.assertEqual((got["wall"], got["over"]), (side, side == "below the price"))       # its place among the levels moves with it
        zg = r["zero_gamma"]["price"]; other = zg + (25 if r["futures_equiv_of_ref"] < zg else -25)
        self.assertRegex(b.js(f"(feed({other}), document.querySelector('.lvh-rg .lvh-sub').textContent)"), r"^at \d+:\d\d [AP]M ET; price has crossed zero gamma since$")
        self.assertEqual(b.js("(livePx = {}, ckTick(), say())"), was)                  # the feed stopped: the older price, with its own time
        go(b, "ladder")
        read = "[document.querySelector('#ldPrice .big').textContent, document.querySelector('.ld-row.px .ld-chip.px').textContent, document.querySelector('.ld-pxr em').textContent, document.querySelector('.ld-row.px .ld-k').textContent]"
        rows = []
        for p in (wall - 60, wall + 60):
            *got, row = b.js(f"(feed({p}), {read})")
            self.assertEqual(set(got), {f"{p:,.2f}"}); rows.append(number(row))
        self.assertGreater(rows[1], rows[0])                                           # another row is marked
        self.assertEqual(b.errors, [])

    def test_the_level_odds_keep_six_columns_in_a_narrow_tile(self):
        """A tile is 327 px wide in a window of 900: with the seventh its last column was out of sight, in the session and after it (until 29 Dec 2026)."""
        b = open_page(MAIN)
        b.size(327, 700)
        b.open(MAIN.url + "?embed=quant.odds&m=NQ")
        b.wait(STARTED, what="the first numbers")
        for mode, columns in (("live", ["Level", "9:30 AM plan", "Now", "Touch by close model", "Record: touched", "Held at the close, if touched"]),
                              ("final", ["Level", "9:30 AM plan", "Plan's chance model", "Session", "Record: touched", "Held at the close, if touched"])):
            got = b.js("""(mode => { const was = quant, keys = ["C2", "C1", "CW", "ZG", "PW", "P1", "P2", "Ab1"], rec = {n: 40, rate: .35, ci: [.2, .5], model: .4, hold_n: 14, hold_rate: .6, hold_ci: [.3, .8]};
                quant = {status: "ok", market: "NQ", index: "NDX", odds: {status: "ok", mode, session: "2026-12-22", ref: 20088, em: 160, sigma_points: 90, left: .6, price: 20090, nearest: "CW", close: {asof: data.now}, record: {sessions: 40, types: Object.fromEntries(keys.map(k => [k, rec])), all: rec},
                  levels: keys.map((key, i) => ({key, name: key, price: 20300 - 40 * i, p: .27, close: {p: .23, flat: .31, side: "above"}}))}};
                renderQuant(); const got = [...document.querySelector("#qtOdds table").rows[0].cells].filter(c => c.offsetWidth).map(c => c.textContent.trim()); quant = was; return got; })('%s')""" % mode)
            self.assertEqual(got, columns)
        b.size(1366)

    def test_the_quant_tiles_are_drawn_again_with_the_levels_answer(self):
        """A Sandbox tile often had Quant's own answer first and kept the index's prices for a minute: the futures' come with the levels (29 Dec 2026)."""
        b = open_page(MAIN)
        go(b, "quant")
        b.js("(() => { const was = quant; quant = {status: 'unavailable', why: 'first', _market: market}; renderQuant(); quant.why = 'second'; render(); window._first = $('qtHero').textContent;"
             " quant._market = 'other'; quant.why = 'third'; render(); window._then = $('qtHero').textContent; quant = was; renderQuant(); })(), true")
        self.assertEqual((b.js("_first"), b.js("_then")), ("second", "second"))       # the other market's answer waits for its own
        self.assertEqual(b.errors, [])

    def test_the_ten_lines_fit_a_half_width_tile(self):
        b = open_page(MAIN)
        for w in (543, 440, 360):                                                    # half of the Sandbox at 1366 px: they were 81 px wider than the tile
            b.size(w, 700)
            b.open(MAIN.url + "?embed=strategies.lines&m=NQ")
            b.wait(STARTED, what="the first numbers")
            got = b.js("""(() => { const row = `<button type="button" class="st-row"><b class="st-p">20,500</b><span>calls</span><svg class="ck-bar" viewBox="0 0 100 4"></svg><span class="st-sh">12%</span>
                <span>Wed Dec 23, 50%</span><span>through Dec 22 10:00 AM ET</span></button>`; $("stLines").innerHTML = row; const d = document.scrollingElement, box = $("stLines").getBoundingClientRect();
                return [d.scrollWidth - d.clientWidth, [...document.querySelectorAll("#stLines .st-row > *")].filter(e => e.scrollWidth > e.clientWidth + 1 || e.getBoundingClientRect().right > box.right + 1).map(e => e.textContent)]; })()""")
            self.assertEqual(got, [0, []], w)
        b.size(1366)

    def test_a_sandbox_tile_shows_the_same_number_as_its_page(self):
        # a card is added for both markets: each tile against its own market's page (reading whichever tile drew first
        # compared ES with NQ when ES won, 24 Dec 2026)
        b = open_page(MAIN)
        want = {}
        for m in ("NQ", "ES"):
            b.js(f"setMarket('{m}'), true")
            go(b, "levels")
            want[m] = number(b.js("document.querySelector('#planCard .plan-kv b.m').textContent"))
        self.assertNotEqual(want["NQ"], want["ES"])
        go(b, "sandbox")
        b.js("sbxAdd('levels.plan'), true")
        for m in want:
            text = b.wait("(() => { for(const f of document.querySelectorAll('#sbxGrid iframe')){ const q = new URL(f.src).searchParams; "
                          f"if(q.get('embed') !== 'levels.plan' || q.get('m') !== '{m}') continue; "
                          "const c = f.contentDocument && f.contentDocument.querySelector('#planCard .plan-kv b.m'); if(c) return c.textContent; } })()",
                          15, f"the {m} tile to draw")
            self.assertEqual(number(text), want[m], m)


class HandsOn(unittest.TestCase):
    def type(self, b, key: str, code: str = "", text: str = "") -> None:
        for kind in ("keyDown", "keyUp"):
            b.call("Input.dispatchKeyEvent", type=kind, key=key, code=code or key, **({"text": text or key} if kind == "keyDown" and len(text or key) == 1 else {}),
                   **({"windowsVirtualKeyCode": 13} if key == "Enter" else {}))

    def mouse(self, ask, kind: str, x: float, y: float) -> None:
        ask("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", buttons=int(kind != "mouseReleased"), clickCount=1)

    def click(self, b, x: float, y: float) -> None:
        """Press and release in one go: a machine that stands still between two calls is no hand that holds the button down."""
        for kind in ("mousePressed", "mouseReleased"):
            self.mouse(b.send, kind, x, y)

    def timeline(self, b):
        """Opens the Cockpit at its timeline; where a part of it stands: left, middle height, width."""
        b.js("setPage('cockpit'), true")
        b.wait("!!document.getElementById('ckRp')", what="the timeline")
        b.js("document.getElementById('ckRp').scrollIntoView({block: 'center'}), true")
        return lambda i: b.js(f"(() => {{ const r = document.getElementById('{i}').getBoundingClientRect(); return [r.left, r.top + r.height / 2, r.width]; }})()")

    def test_one_click_brings_the_dragged_timeline_back_to_live(self):
        """The slider lost the focus to the button, was drawn anew, and the button was gone before its click came (until 29 Dec 2026)."""
        b = open_page(MAIN)
        box = self.timeline(b)
        x, y, w = box("ckRp")
        self.mouse(b.call, "mousePressed", x + w - 9, y)
        for part in (0.9, 0.7, 0.5):
            self.mouse(b.call, "mouseMoved", x + w * part, y)
        self.mouse(b.call, "mouseReleased", x + w * 0.5, y)
        b.wait("ckReplay != null", what="the past")
        x, y, w = box("ckLive")
        self.click(b, x + w / 2, y)
        b.wait("ckReplay == null", what="live again after one click")

    def test_a_drawing_in_the_middle_of_a_press_loses_no_click(self):
        """Shortly after a drag the answers for the past time come in, and each draws the Cockpit: between a press and its release the button was
        replaced, and its click never came (GitHub's tests, 2 Jan 2027)."""
        b = open_page(MAIN)
        box = self.timeline(b)
        b.js("(() => { ckReplay = Date.parse(data.now) / 1000 - 600; renderCockpit(); addEventListener('mousedown', () => {"
             " const pressed = document.getElementById('ckLive'); renderCockpit(); window.stayed = pressed.isConnected; }, {once: true}); })(), true")
        x, y, w = box("ckLive")
        self.click(b, x + w / 2, y)
        b.wait("ckReplay == null", what="live again after one click")
        self.assertTrue(b.js("stayed"))
        self.assertEqual(b.errors, [])

    def test_a_drawing_waits_for_the_release_of_this_press_and_a_second_at_most(self):
        """On a busy page the next press comes before the timer of the release before it, which ended that press too: 9 of 34 clicks went lost (2 Jan 2027)."""
        b = open_page(MAIN)
        self.timeline(b)
        self.assertEqual(b.js("""(async () => {
            const live = () => document.getElementById('ckLive'), soon = () => new Promise(r => setTimeout(r, 20)), now = () => performance.now();
            const point = (e, kind) => e.dispatchEvent(new PointerEvent(kind, {bubbles: true}));
            ckReplay = Date.parse(data.now) / 1000 - 600; renderCockpit();
            const one = live(); point(document.getElementById('ckRp'), 'pointerup'); point(one, 'pointerdown'); await soon(); renderCockpit();
            const held = one.isConnected; point(one, 'pointerup'); await soon(); const drawn = !one.isConnected;
            const two = live(), t = now(); point(two, 'pointerdown'); renderCockpit();                      // and a release that never comes
            while(two.isConnected && now() - t < 9000) await soon();
            return {held, drawn, late: now() - t > 900 && !two.isConnected}; })()"""), {"held": True, "drawn": True, "late": True})
        self.assertEqual(b.errors, [])

    def tall_in_the_past(self, b):
        """The ladder beside the picture is often taller in a past time: here by a fixed measure, as long as a replay holds the heights. Returns where a part of the page stands."""
        b.js("document.head.insertAdjacentHTML('beforeend', '<style>.ck-noanchor .ck-lad{min-height:1500px}</style>'), true")
        return lambda e: b.js(f"document.querySelector(`{e}`).getBoundingClientRect().top")

    def test_what_is_used_stays_where_it_is(self):
        """At "Back to live" the timeline jumped up by what the blocks above it gave back, and a Director picture slid up as the timeline below it was held,
        its own "Back to live" under the page bar (2 Jan 2027)."""
        b = open_page(MAIN)
        box, top = self.timeline(b), self.tall_in_the_past(b)
        at, tall = top("#ckRp"), b.js("document.querySelector('#cockpitView .ck-main').offsetHeight")
        for to in (.5, .3, .6):                                                # several rounds: half a pixel lost in each would add up
            x, y, w = box("ckRp")
            for kind, px in (("mousePressed", x + w - 9), ("mouseMoved", x + w * .7), ("mouseMoved", x + w * to), ("mouseReleased", x + w * to)):
                self.mouse(b.call, kind, px, y)
            b.wait("ckReplay != null", what="the past")
            self.assertGreater(b.js("document.querySelector('#cockpitView .ck-main').offsetHeight"), tall + 100)      # else this tests nothing
            self.assertAlmostEqual(top("#ckRp"), at, delta=1)
            x, y, w = box("ckLive")
            self.click(b, x + w / 2, y)
            b.wait("ckReplay == null", what="live")
            self.assertAlmostEqual(top("#ckRp"), at, delta=1)
        b.js("ckSetView('director'), true")
        b.wait("document.querySelectorAll('#drStrip .dr-f').length > 1", 20, "the Director's pictures")
        b.js("document.getElementById('drStrip').scrollIntoView({block: 'center'}), true")
        pressed = b.js("""`#drStrip .dr-f[data-i="${drRow.findIndex(x => !x.s.ahead && !x.s.close && x.s.still / 1000 >= +ckRp.min && x.s.still / 1000 < +ckRp.max - 60)}"]`""")
        at = top("#drFilm"), top(pressed)
        for _ in range(2):
            self.click(b, *b.js(f"(() => {{ const r = document.querySelector(`{pressed}`).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()"))
            b.wait("ckReplay != null", what="the picture's time")
            self.assertAlmostEqual(top("#drFilm"), at[0], delta=1)
            self.assertAlmostEqual(top(pressed), at[1], delta=1)               # not only the film: the strip under it slid away with the card's end
            b.js("document.getElementById('drLive').click(), true")
            b.wait("ckReplay == null", what="live")
            self.assertAlmostEqual(top("#drFilm"), at[0], delta=1)
            self.assertAlmostEqual(top(pressed), at[1], delta=1)
        b.js("ckSetView('chart'), true")
        self.assertEqual(b.errors, [])

    def test_what_fills_the_window_stays_at_a_market_switch_and_by_keyboard(self):
        """Three finds of a review (2 Jan 2027): at a market switch the timeline is gone for a moment, a picture can be in sight only under the page bar, and a
        keyboard presses nothing."""
        b = open_page(MAIN)
        self.timeline(b)
        top = self.tall_in_the_past(b)
        b.js("ckSetView('director'), true")
        b.wait("document.querySelectorAll('#drStrip .dr-f').length > 1", 20, "the Director's pictures")
        drawn = "!!document.getElementById('ckRp') && ckHm && ckHm._key === market && !!drNow && drNow.S.id.startsWith(market + ',')"
        for held in ("#drFilm", "#ckRp"):
            for key, name in (("e", "ES"), ("n", "NQ")):
                b.js("(() => { document.activeElement.blur(); ckReplay = +ckRp.min + (ckRp.max - ckRp.min) * .4; renderCockpit(); })(), true")
                b.js(f"document.querySelector('{held}').scrollIntoView({{block: 'center'}}), true")
                at = top(held)
                self.type(b, key)
                b.wait(f"market === '{name}' && ckReplay == null && {drawn}", 20, name)
                self.assertAlmostEqual(top(held), at, delta=1, msg=f"{held} at the switch to {name}")
        # the picture's last 60 px, all of them under the page bar, and the Director's own key
        b.js("""(() => { document.activeElement.blur(); const s = ckRp.closest("main"); s.scrollTop += ckDir.getBoundingClientRect().bottom - 60; })(), true""")
        self.assertGreater(b.js("pagebar.getBoundingClientRect().bottom"), 60)
        at = top("#ckRp")
        for _ in range(3):
            self.type(b, "ArrowLeft")
        b.wait("ckReplay != null", what="the past by the Director's key")
        self.assertAlmostEqual(top("#ckRp"), at, delta=1)
        # the timeline by keyboard alone, at the end of a tall window: more of it belongs to the picture, in use is the timeline
        b.size(1366, 1300)
        b.wait("innerHeight === 1300", what="the tall window")
        b.js("(() => { ckReplay = null; renderCockpit(); ckRp.scrollIntoView({block: 'end'}); ckRp.focus({preventScroll: true}); })(), true")
        self.assertTrue(b.js("ckDir.getBoundingClientRect().bottom > (pagebar.getBoundingClientRect().bottom + innerHeight) / 2"))
        at = top("#ckRp")
        b.js("(() => { ckRp.value = +ckRp.min + (ckRp.max - ckRp.min) * .4; ckRp.oninput(); ckRp.onchange(); })(), true")
        self.assertAlmostEqual(top("#ckRp"), at, delta=1)
        b.js("(() => { const live = document.getElementById('ckLive'); live.focus({preventScroll: true}); live.click(); })(), true")      # what Tab and Enter do
        self.assertTrue(b.js("ckReplay == null"))
        self.assertAlmostEqual(top("#ckRp"), at, delta=1)
        b.size(1366)
        b.js("ckSetView('chart'), true")
        self.assertEqual(b.errors, [])

    def test_a_market_switch_ends_the_replay_before_it_is_drawn(self):
        """The first drawing had the new market and the past time of the old one: no price, and the banner without its map until the next drawing (2 Jan 2027)."""
        b = open_page(MAIN)
        self.timeline(b)
        b.js("(() => { ckReplay = ckRp.max - 120; renderCockpit(); })(), true")
        seen = "[ckReplay == null, !!document.getElementById('ckMap'), document.getElementById('ckBan').offsetHeight]"
        past, tall = b.js(seen)[:2], b.js(seen)[2]
        self.assertEqual(past, [False, True])                                  # else this tests nothing
        live, there, now = b.js(f"(() => {{ setMarket('ES'); return {seen}; }})()")
        self.assertEqual((live, there), (True, True))
        self.assertAlmostEqual(now, tall, delta=40)                            # a word more or less, never the whole map
        b.js("setMarket('NQ'), true")
        self.assertEqual(b.errors, [])

    def test_the_line_beside_the_title_has_room_in_a_past_time(self):
        """In windows of 1101 to 1350 px it stood in up to ten lines as "Back to live" joined the buttons, one of them over it (until 2 Jan 2027)."""
        b = open_page(MAIN)
        self.timeline(b)
        look = """(() => { const h = [...document.querySelectorAll(".ck-main > .ck-chart")].find(c => c.offsetParent).querySelector(".head"), s = h.querySelector(".sub"), g = document.createRange();
          g.selectNodeContents(s); const t = g.getBoundingClientRect(), on = [...h.children].filter(e => e !== s && e.offsetParent).map(e => e.getBoundingClientRect());
          return {height: h.offsetHeight, said: s.textContent.length > 20, covered: on.some(r => r.left < t.right - 1 && r.right > t.left + 1 && r.top < t.bottom - 1 && r.bottom > t.top + 1)}; })()"""
        for width, letters in ((900, 0), (1101, 0), (1101, 1), (1180, 0), (1280, 0)):      # 1 px more a letter: another computer's fonts, and the buttons need a second row
            b.size(width)
            b.js(f"document.querySelectorAll('.ck-chart > .head > *, .ck-chart > .head button').forEach(e => e.style.letterSpacing = '{letters}px'), true")
            for view in ("director", "tandem"):
                b.js(f"(() => {{ ckReplay = null; ckSetView('{view}'); renderCockpit(); }})(), true")
                b.wait(look + ".said", what=f"{view}'s line")
                live = b.js(look)
                b.js("(() => { ckReplay = ckRp.max - 120; renderCockpit(); })(), true")
                b.wait(f"!document.getElementById('{'drLive' if view == 'director' else 'tdLive'}').hidden", what="the button")
                self.assertEqual((live["covered"], b.js(look)), (False, live), f"{view} at {width} px, {letters} px more a letter")
        b.js("(() => { ckReplay = null; ckSetView('chart'); renderCockpit(); document.querySelectorAll('.ck-chart > .head > *, .ck-chart > .head button').forEach(e => e.style.letterSpacing = ''); })(), true")
        self.assertEqual(b.errors, [])

    def test_the_page_bar_never_covers_the_word_replay(self):
        """Between 1001 and 1180 px the bar's chips take two rows, and past levels stood there unmarked once the page was scrolled (29 Dec 2026)."""
        b = open_page(MAIN)
        b.js("setPage('cockpit'), true")
        b.wait("!!document.getElementById('ckRp')", what="the timeline")
        b.js("(() => { ckReplay = Date.parse(data.now) / 1000 - 600; renderCockpit(); })(), true")
        for w in (1366, 1050, 1001, 900):
            b.size(w, 768)
            b.wait(f"innerWidth === {w}", what="the new width")
            got = b.js("""(async () => { const el = $("pagebar"), frame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); let s = el.parentElement; while(!/auto|scroll/.test(getComputedStyle(s).overflowY)) s = s.parentElement;
                window.dispatchEvent(new Event("resize")); await frame(); s.scrollTop = 260; await frame(); const bar = el.getBoundingClientRect(), badge = $("ckBadge").getBoundingClientRect(), was = s.scrollTop; s.scrollTop = 0;
                return {scrolled: was > 100, words: $("ckBadge").textContent.startsWith("REPLAY"), room: Math.round(badge.top - bar.bottom), tall: Math.round(bar.height)}; })()""")
            self.assertEqual((got["scrolled"], got["words"]), (True, True), (w, got))
            self.assertTrue(0 <= got["room"] <= 8, (w, got))
        b.size(1366)
        b.js("(() => { ckReplay = null; renderCockpit(); })(), true")
        self.assertEqual(b.errors, [])

    def test_a_replay_takes_the_heights_of_a_new_window(self):
        """The heights a replay holds were those of the window it began in: made wider, the cards stood over an empty half page (1 Jan 2027)."""
        b = open_page(MAIN)
        b.size(900, 768)
        b.js("setPage('cockpit'), true")
        b.wait("!!document.getElementById('ckRp') && innerWidth === 900", what="the timeline")
        b.js("(() => { ckReplay = Date.parse(data.now) / 1000 - 600; renderCockpit(); })(), true")
        tall = b.js("document.querySelector('#cockpitView .ck-main').offsetHeight")
        b.size(1366, 768)
        b.wait("innerWidth === 1366", what="the new width")
        held, own = b.js("""(async () => { const frame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))), m = document.querySelector("#cockpitView .ck-main"); await frame();
            const held = m.offsetHeight; m.style.minHeight = ""; return [held, m.offsetHeight]; })()""")
        b.js("(() => { ckReplay = null; renderCockpit(); })(), true")
        self.assertLess(own, tall - 200)                                       # the wide page is the shorter one: else this tests nothing
        self.assertLess(held - own, 40, (tall, held, own))
        self.assertEqual(b.errors, [])

    def test_the_keyboard_opens_pages_and_switches_market_and_theme(self):
        b = open_page(MAIN)
        self.type(b, "e")
        self.assertEqual(b.js("market"), "ES")
        self.type(b, "/")
        self.assertEqual(b.js("document.activeElement.id"), "cmd")
        for c in "heat":
            self.type(b, c)
        self.assertIn("Open Heatmap", b.js("document.querySelector('#cmdList').textContent"))
        self.type(b, "Enter", text="\r")
        self.assertEqual((b.js("page"), b.js("!heatmapView.hidden")), ("heatmap", True))
        b.js("document.activeElement.blur(), true")
        was = b.js("document.documentElement.dataset.theme")
        self.type(b, "t")
        now = b.js("document.documentElement.dataset.theme")
        self.assertNotEqual(now, was)
        b.open(MAIN.url)                                             # both choices are still there after a reload
        b.wait(STARTED)
        self.assertEqual((b.js("document.documentElement.dataset.theme"), b.js("market")), (now, "ES"))


if __name__ == "__main__":
    unittest.main()
