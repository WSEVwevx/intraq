"""The Alpha Ledger (owner, 21 Dec 2026: one tab from Track record and Backtesting, named Receipts for an evening): one
record, one date drop-down, nothing lost, old ways in still work."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from gexpro.site import page_css, page_js

DASH = Path(__file__).resolve().parents[1] / "dashboard"
HTML = (DASH / "index.html").read_text(encoding="utf-8")
JS = page_js()
CSS = page_css()


class TestAlphaLedger(unittest.TestCase):
    def test_one_tab_three_parts(self):
        side = HTML[HTML.index('id="pages"'):HTML.index('id="pagebar"')]
        self.assertIn("<span>Alpha Ledger</span><kbd>LDGR</kbd>", side)
        self.assertNotIn('data-p="backtest"', side)
        parts = re.findall(r'<button role="tab" aria-selected="false" data-r="(\w+)">([^<]+)<', HTML)
        self.assertEqual(parts, [("record", "Live record"), ("tests", "Edge tests"), ("past", "Past levels")])
        self.assertIn('const LEDGER_PARTS = {record: "track", tests: "backtest", past: "backtest"};', JS)

    def test_the_old_codes_open_their_part(self):
        for code, run in (("TRK", 'setPage("track")'), ("BT", 'setPage("backtest")'), ("PASTES", "showPastes")):
            line = next(x for x in JS.splitlines() if x.strip().startswith(f'{{code: "{code}"'))
            self.assertIn(run, line)
        self.assertIn('["track", "Alpha Ledger", "LDGR"]', JS)
        self.assertIn('function showPastes(day){ if(typeof day === "string") pdDay = day; setPage("backtest", "past"); }', JS)

    def test_saved_tiles_still_find_their_cards(self):
        # Sandbox layouts keep card ids, and a tile never hides its card for being in another part
        view = HTML[HTML.index('id="backtestView"'):HTML.index('id="quantView"')]
        cards = dict(re.findall(r'data-card="(backtest\.[\w-]+)"( data-rc="past")?', view))
        self.assertEqual({c for c, p in cards.items() if p}, {"backtest.archive", "backtest.weeks", "backtest.pastes"})
        self.assertEqual({c for c, p in cards.items() if not p}, {"backtest.verdict", "backtest.sample", "backtest.levels-vs-random",
                                                                  "backtest.splits", "backtest.rules", "backtest.vix-spx"})
        self.assertEqual(len(re.findall(r'data-card="track\.', HTML)), 10)
        # three record cards became one row each of "Where the plans come from": a tile saved under an old name opens it
        self.assertIn('const SBX_NOW = {"track.tradier": "track.sources", "track.smile": "track.sources", "track.occ": "track.sources"};', JS)
        self.assertIn("card = sbxHas(SBX_NOW, was) ? SBX_NOW[was] : was", JS)
        self.assertIn('if(p === "backtest" && !EMBED) $("backtestView").dataset.part = part;', JS)
        self.assertIn('b.dataset.p === "track" ? ["track", "backtest"]', JS)

    def test_a_past_levels_tile_opens_past_levels(self):
        self.assertIn("return {card: c.dataset.card, page: pg, part: c.dataset.rc,", JS)
        self.assertIn("setPage(c.page, c.part); };", JS)

    def test_explain_follows_the_part(self):
        self.assertIn('p === "backtest" && rcPart === "past" ? "pastes" : PAGE_HELP[p] || "regime"', JS)
        self.assertEqual(JS.count("PAGE_HELP["), 1)                      # every way to Explain goes through pageHelp

    def test_no_text_names_the_old_tabs(self):
        for text in ("Track record page", "Backtesting page", "Backtesting tab", ">Backtesting<", ">Track record<", "Receipts", "RCPT"):
            self.assertNotIn(text, HTML + JS + (DASH / "assets" / "library.js").read_text(encoding="utf-8"), text)


class OneRecord(unittest.TestCase):
    def test_every_part_reads_the_joined_record(self):
        for line in ('track: "/api/alpha-ledger"', 'pastes: "/api/alpha-pastes"', 'track: "data/alpha-ledger.json"', 'pastes: "data/alpha-pastes.json"'):
            self.assertIn(line, JS)
        for gone in ("?series=", "stSeries", "stHasTradier", "/api/trackrecord", "tradierOff"):
            self.assertNotIn(gone, JS + HTML)

    def test_the_headline_counts_live_plans_only(self):
        self.assertIn("const live = ss.filter(s => !s.rebuilt);", JS)
        self.assertIn("renderStrip(ss); renderTrackMoves(live); renderTrackSplit(live);", JS)
        self.assertIn('kpi("Sessions graded live"', JS)
        self.assertIn("Rebuilt, counted apart: ", JS)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_a_sessions_points_start_where_its_sigma_does(self):
        # since 28 Dec 2026 σ counts from the last cash close; the points beside it still came from the plan's price, once with the other sign (29 Dec 2026)
        rows = [{"plan": {"ref": 98, "em_anchor": 100}, "outcome": {"close": 99, "move": 1, "move_em": -.5}}, {"plan": {"ref": 98}, "outcome": {"close": 99}},
                {"plan": {"ref": 98}, "outcome": None}, {"plan": None, "outcome": {"close": 99}}, {"plan": {"ref": 98}, "outcome": {"close": None}}]
        src = "\n".join(next(x for x in JS.splitlines() if x.startswith(s)) for s in ("const bandMid = ", "const lgMove = "))
        got = subprocess.run(["node", "-e", f"{src}\nconsole.log(JSON.stringify({json.dumps(rows)}.map(lgMove)))"], capture_output=True, encoding="utf-8", check=True).stdout
        self.assertEqual(json.loads(got), [-1, 1, None, None, None])
        self.assertIn('o.move_em >= 0 ? "c-good" : "c-bad"', JS)
        self.assertNotRegex(JS, r"\bo\.move\b")

    def test_a_day_of_the_strip_opens_its_levels(self):
        self.assertIn("b.onclick = () => showPastes(b.dataset.d)", JS)
        self.assertIn(".al-c.in{background:var(--pos)}.al-c.out{background:var(--warn)}", CSS)

    def test_an_open_page_keeps_itself_current(self):
        i = JS.index("// left open all day: today's plan, then its grade, appear by themselves")
        self.assertIn('if(page === "track") loadTrack();', JS[i:i + 300])


class DatePicker(unittest.TestCase):
    """Owner, 21 Dec 2026: "a nice clean selection for a drop down list of dates for 9:30 am new york time"."""
    def test_past_levels_opens_on_one_dropdown_of_dates(self):
        view = HTML[HTML.index('id="backtestView"'):HTML.index('id="quantView"')]
        past = re.findall(r'data-card="(backtest\.[\w-]+)" data-rc="past"', view)
        self.assertEqual(past, ["backtest.pastes", "backtest.weeks", "backtest.archive"])                 # the dates first
        self.assertIn('<select class="bsel" id="pdDate" aria-label="Session date"></select>', HTML)
        self.assertIn("<h2>9:30 AM New York levels</h2>", HTML)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_dates_are_grouped_by_month_newest_first(self):
        src = "\n".join(["const esc = x => String(x);", JS[JS.index("const dayLabel ="):JS.index("async function loadPastes")],
                         'console.log(JSON.stringify([byMonth(["2026-12-21", "2026-12-18", "2026-11-30"], dayLabel), byMonth([], dayLabel), openAt(0), openAt(150), openAt(210)]))'])
        got = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(got[0], '<optgroup label="December 2026"><option value="2026-12-21">Mon, Dec 21</option>'
                                 '<option value="2026-12-18">Fri, Dec 18</option></optgroup><optgroup label="November 2026">'
                                 '<option value="2026-11-30">Mon, Nov 30</option></optgroup>')
        self.assertEqual(got[1:], ["", "9:30 AM", "12:00 PM", "1:00 PM"])

    def test_a_day_without_a_paste_is_said_never_swapped_silently(self):
        self.assertIn("No paste was saved for ${dayLabel(pdDay)}: this is the newest. ", JS)

    def test_both_markets_copy_as_one_paste(self):
        self.assertIn('copyText(ps.map(p => p.paste).join("|")', JS)


if __name__ == "__main__":
    unittest.main()
