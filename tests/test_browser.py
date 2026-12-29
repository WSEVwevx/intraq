"""The page in a real browser (the owner's plan of 22 Dec 2026, "a site that can't break quietly"): the app's own server,
engine and page play a made-up day (gexpro/day_replay.py, tests/replay_fixture.py) and Chrome or Edge looks at the result.

The other page tests read the page's code as text, so a card could stay blank with every one of them green. Here a card that stops
drawing fails the run, and BrokenOnPurpose breaks cards to prove that these checks would notice."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.parse
from datetime import datetime
from pathlib import Path

from tests import replay_fixture
from tests.browser import Browser, find
from tests.page_look import PAGES, WORDS, go, look, problems, shut_folds
from gexpro.site import page_files
from gexsys import export

ROOT = Path(__file__).resolve().parents[1]
STARTED = "typeof data !== 'undefined' && !!data && !document.documentElement.classList.contains('booting')"
EXE = find()
TMP = DAY = BROWSER = MAIN = LATE = None


def setUpModule():
    global TMP, DAY, BROWSER, MAIN
    if EXE is None:
        if os.environ.get("GITHUB_ACTIONS"):
            raise RuntimeError("no browser on GitHub's runner: the page would go out untested")
        raise unittest.SkipTest("no Chrome or Edge on this computer")
    TMP = tempfile.TemporaryDirectory(prefix="intraq-browser-tests-", ignore_cleanup_errors=True)
    unittest.addModuleCleanup(TMP.cleanup)
    DAY = Path(TMP.name)
    replay_fixture.write_day(DAY)
    MAIN = replay_fixture.Server(DAY)
    unittest.addModuleCleanup(MAIN.close)
    MAIN.next(replay_fixture.READY)
    BROWSER = Browser(EXE)
    unittest.addModuleCleanup(BROWSER.close)


def at_11():
    """The made-up day played to 11:01 AM, one for every class that needs its morning."""
    global LATE
    if LATE is None:
        LATE = replay_fixture.Server(DAY)
        unittest.addModuleCleanup(LATE.close)
        LATE.next(2 * len(replay_fixture.TIMES))
    return LATE


def open_page(server, b=None):
    b = b or BROWSER
    b.size(1366)
    b.open(server.url)
    b.wait(STARTED, what="the first numbers")
    b.js("setMarket('NQ'), true")
    return b


def utc(text: str) -> float:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def number(text: str) -> float:
    m = re.search(r"-?[\d,]+(?:\.\d+)?", text or "")
    if not m:
        raise AssertionError(f"no number in {text!r}")
    return float(m.group(0).replace(",", ""))


def worker(server, market: str) -> dict:
    return next(w for w in server.get("/api/all")["workers"] if w["market"] == market)


class PatchBay(unittest.TestCase):
    NAMED = {"GitHub": ("github", "git:", "hosted site", "archive branch", "this site's own"), "Tradier": ("tradier",), "Yahoo Finance": ("yahoo",), "London Strategic Edge": ("london strategic",),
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
        b.js("document.querySelector('#hlWays [data-v=list]').click()")
        self.assertEqual(b.errors, [])


class EveryPage(unittest.TestCase):
    def test_every_card_of_every_page_draws_for_both_markets(self):
        b, bad = open_page(MAIN), []
        for m in ("NQ", "ES"):
            b.js(f"setMarket('{m}'), true")
            for p in PAGES:
                bad += [f"{m} {x}" for x in problems(b, p)]
        self.assertEqual(bad, [])
        self.assertEqual(b.errors, [])
        row = next(r for r in MAIN.get("/api/sources")["sources"] if r["name"] == "Page errors (this PC)")
        self.assertEqual((row["status"], row["detail"]), ("ok", "no script error today"))

    def test_the_cards_that_carry_the_levels_say_their_time_with_notes_off(self):
        """23 Dec 2026: shortening the pages took the "as of" off four of them; in a Sandbox tile nothing else gives it."""
        b = open_page(MAIN)
        self.assertFalse(b.js("document.body.classList.contains('notes')"))
        for page, cards in {"cockpit": ("banner", "field-ladder", "gauges", "charm-clock"), "levels": ("plan",), "bias": ("verdict", "scenarios"),
                            "heatmap": ("heatmap",)}.items():
            look(b, page)
            for c in cards:
                self.assertRegex(b.js(f"document.querySelector('[data-card=\"{page}.{c}\"]').innerText"), r"\d:\d\d\s?[AP]M", f"{page}.{c}")

    def test_no_page_grows_wordy(self):
        """Words on each page as it opens on the made-up day (folds shut, notes off, the wordier market), as cut on 23 Dec
        2026, plus a tenth. Over the limit: cut a sentence, or give it the .note class if it explains a method. A sample
        size, an "as of" time or the reason a number is missing is never the thing to cut: quant went up by nine on 26 Dec,
        when "Who bought, who sold" began to give its reason, and the Cockpit by 35 on 27 Dec, when Director's headline and sentence
        took the place of the price chart, and by 200 the same day for "Today against the sessions before": over half of its words are the
        numbers on its axes and its list of 21 days. The Indicator page has no limit (the owner, 27 Dec 2026). On 28 Dec the heaviest line took a
        row of the ladder (Cockpit, 5), a card of its own (Quant, 18) and an alert with two switches (Settings, 20).
        The Cockpit's by one word the same day: Director's button Record; and by 24 on 29 Dec, when What changed went under the bigger chart and its
        newest line, with up to five moves of one reading, into the regime card."""
        cut = {"cockpit": 755, "levels": 925, "ladder": 398, "heatmap": 84, "screener": 381, "bias": 421, "track": 895,
               "backtest": 428, "quant": 138, "strategies": 296, "briefings": 677, "news": 370, "health": 546, "settings": 220,
               "past levels": 179}
        b, words = open_page(MAIN), {}
        shut_folds(b)
        for m in ("NQ", "ES"):
            b.js(f"setMarket('{m}'), true")
            for p in (*cut, "indicator"):
                look(b, p)
                words[p] = max(words.get(p, 0), b.js(WORDS))
        self.assertEqual({p: (n, "limit", round(cut[p] * 1.1)) for p, n in words.items() if p in cut and n > cut[p] * 1.1}, {})
        self.assertEqual([p for p, n in words.items() if n < 40], [])       # an empty page is not a short one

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

    def test_no_page_is_wider_than_the_window_in_dark_or_light(self):
        b, bad = open_page(MAIN), []
        for theme, width in (("dark", 1920), ("light", 1366), ("dark", 900)):
            b.size(width)
            b.js(f"setTheme('{theme}'), true")
            bad += [f"{theme} {width}: {x}" for p in PAGES for x in problems(b, p) if "wider than" in x]
        self.assertEqual(bad, [])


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


@unittest.skipUnless(os.name == "nt", "GitHub throws its whole runner away")
class CutOff(unittest.TestCase):
    def test_a_run_that_is_cut_off_leaves_no_browser_behind(self):
        """26 Dec 2026: eight windowless browsers of runs that a time limit had ended held 20 GB of this PC's memory."""
        code = "import time; from tests.browser import Browser, find; b = Browser(find()); print(b.proc.pid, flush=True); time.sleep(60)"
        run = subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, stdout=subprocess.PIPE, text=True)
        pid = run.stdout.readline().strip()
        there = lambda: f'"{pid}"' in subprocess.run(["tasklist", "/fi", f"PID eq {pid}", "/fo", "csv", "/nh"], capture_output=True, text=True).stdout
        self.assertTrue(there())
        run.kill()                                                                # as a time limit does: nothing is tidied up
        run.communicate()
        end = time.monotonic() + 10
        while there() and time.monotonic() < end:
            time.sleep(0.2)
        self.assertFalse(there())


class Director(unittest.TestCase):
    """The film of the day against the app's own answers, counted again here: which candle was at which level, where price stands and the VWAP."""

    @classmethod
    def setUpClass(cls):
        cls.server = at_11()

    def test_every_picture_and_sentence_is_what_the_answers_say(self):
        b, et, kinds, between = open_page(self.server), replay_fixture.marketcal.NY, set(), 0
        go(b, "cockpit")
        clock = lambda s: f"{datetime.fromtimestamp(s, et):%I:%M %p}".lstrip("0")
        whole = lambda v: f"{v:,.0f}"
        for m in ("NQ", "ES"):
            b.js(f"setMarket('{m}'), true")
            b.wait(f"drNow && drNow.S.id.startsWith('{m}') && drRow.length > 3", 20, f"{m}'s pictures")
            day, heat = self.server.get(f"/api/levels-day?market={m}"), self.server.get(f"/api/heatmap?market={m}&tf=1m")
            steps, opens = day["steps"], utc(day["open"])
            candles = [c for c in heat["candles"] if c[0] >= opens]
            steps = [{**s, "t": utc(s["asof"])} for s, was in zip(steps, [{"asof": ""}, *steps]) if s["asof"] != was["asof"]]      # each calculation once, from the time it was made
            stood = lambda k, t: next(s["levels"].get(k) for s in reversed(steps) if s["t"] <= max(t, steps[0]["t"]))
            film = b.js("drScenesNow.at(-1).shots.map(s => ({kind: s.kind, k: s.k, start: s.start / 1000, end: s.end && s.end / 1000, from: s.move && s.move.from, to: s.move && s.move.to}))")
            self.assertEqual(film[0]["start"], opens)
            for s, after in zip(film, film[1:]):
                self.assertEqual(s["end"], after["start"])
            for s in film:
                kinds.add(s["kind"])
                if s["kind"] == "level":                              # that minute's candle was at the level as it stood
                    c = next(c for c in candles if c[0] == s["start"])
                    self.assertTrue(c[3] <= stood(s["k"], s["start"]) <= c[2], (m, s))
                if s["kind"] == "move":                               # it had left its place, and the next reading did not have it back
                    old, new, now = (x["levels"].get(s["k"]) for x in [x for x in steps if x["t"] <= s["start"]][-3:])
                    self.assertGreater(min(abs(new - old), abs(now - old)), now * 2.2e-4)
            now = b.js("({kind: drNow.s.kind, price: drNow.price, lv: ckState().lv, h: drH.innerText, s: drS.innerText})")
            if now["kind"] != "wide":
                continue
            between += 1
            names = b.js("Object.fromEntries(Object.keys(DR_KEYS).map(k => [k, drThe(k, drNow.t)]))")
            nine = {k: v for k, v in now["lv"].items() if k in names and v is not None}
            weaker = {k: v for k, v in now["lv"].items() if re.fullmatch("[CP][3-7]", k) and all(abs(v - x) > v * 2.2e-4 for x in nine.values())}
            names.update({k: k for k in weaker})                      # C3 to C7 and P3 to P7 go by their own names
            own = {**nine, **weaker}
            below, above = max(v for v in own.values() if v <= now["price"]), min(v for v in own.values() if v > now["price"])
            self.assertIn(now["h"], {f"Between {names[x]} and {names[y]}" for x in own for y in own if own[x] == below and own[y] == above})
            self.assertIn(f" {whole(below)} below, ", now["s"])
            self.assertIn(f" {whole(above)} above. ", now["s"])
            last = max(c[0] for c in candles for k in nine if stood(k, c[0]) is not None and c[3] <= stood(k, c[0]) <= c[2])
            for v in weaker.values():                                 # from when some level has stood at that price without a break
                here = []
                for s in reversed(steps):
                    if not any(abs(x - v) <= v * 2.2e-4 for x in s["levels"].values()):
                        break
                    here.append(s["t"])
                last = max([last, *(c[0] for c in candles if here and c[0] >= here[-1] and c[3] <= v <= c[2])])
            self.assertIn(f"At no level since {clock(last + 60)}. ", now["s"])
            paid, size, side, since = 0.0, 0.0, 0, None               # the VWAP from the futures day's start, and the last candle to close across it
            for t, _, h, l, c, v in (x[:6] for x in heat["candles"] if x[0] >= utc(day["from"])):
                paid, size = paid + (h + l + c) / 3 * v, size + v
                now_side = (c > paid / size) - (c < paid / size)
                if t >= opens and now_side and now_side != side:
                    since, side = side and t + 60, now_side
            self.assertEqual((now["price"] > paid / size) - (now["price"] < paid / size), side)
            self.assertTrue(now["s"].endswith(f" {m} has been {'above' if side > 0 else 'below'} VWAP {'since ' + clock(since) if since else 'all session'}."), now["s"])
        self.assertGreater(between, 0)
        self.assertEqual(kinds, {"wide", "level", "move"})
        self.assertEqual(b.errors, [])

    def test_no_word_lies_on_a_candle_or_on_a_name(self):
        """The owner, 28 Dec 2026, of a "was ..." across the candles: "this is not clean, you cant even see text". Every move of the day, as it is told."""
        b = open_page(self.server)
        go(b, "cockpit")
        for m in ("NQ", "ES"):
            b.js(f"setMarket('{m}'), true")
            b.wait(f"drNow && drNow.S.id.startsWith('{m}') && drRow.length > 3", 20, f"{m}'s pictures")
            seen = b.js("""(() => { const place = drSpot, out = []; let last = null;
              drSpot = (w, h, spots, full, W, H) => { const [x, y] = place(w, h, spots, full, W, H); last = full.reduce((a, [l, t, ww, hh]) => a + Math.max(0, Math.min(x + w, l + ww) - Math.max(x, l)) * Math.max(0, Math.min(y + h, t + hh) - Math.max(y, t)), 0); return [x, y]; };
              for(const s of drScenesNow.flatMap(S => S.shots.filter(s => s.kind === "move"))) for(const t of [s.start + 6e4, s.still]){ last = null; drTo(t, true); drCam = {...drAim}; drTurn(performance.now()); if(drNow.s.kind === "move") out.push(last); }
              drSpot = place; drFree(); renderCockpit(); return out; })()""")
            self.assertGreater(len(seen), 1, m)
            self.assertEqual([x for x in seen if x != 0], [], m)
        self.assertEqual(b.errors, [])

    def test_the_bell_before_the_first_candle(self):
        """27 Dec 2026, a rehearsal: the free candles come ten minutes late, and at 9:33 AM the picture was still the night's last one."""
        b = open_page(self.server)
        go(b, "cockpit")
        b.js("setMarket('NQ'), true")
        b.wait("drNow && drNow.S.id.startsWith('NQ')", 20, "the pictures")
        got = b.js("""(() => { const D = drGot.NQ, open = D.open / 1000, H = ckHm, now = Date.now, a = D.steps, cut = n => ({...H, candles: H.candles.filter(c => c[0] < n)});
          D.steps = [{...a[0], t: D.a + 60e3}, ...a]; D.at++; Date.now = () => D.open + 200e3;
          const see = () => { const m = drMoment(ckState(), drScenes(ckState())); return [m.S.kind, m.live, Math.round((m.t - D.open) / 1e3)]; };
          ckHm = cut(open); const before = see(); ckHm = cut(open + 60); const after = see(); ckHm = H; D.steps = a; D.at++; Date.now = now; return [before, after]; })()""")
        self.assertEqual(got, [["night", True, 200], ["day", True, 200]])
        b.open(self.server.url)

    def test_the_button_the_keys_and_a_picture(self):
        b = open_page(self.server)
        go(b, "cockpit")
        b.js("setMarket('NQ'), true")
        b.wait("drNow && drNow.S.id.startsWith('NQ') && drRow.length > 3", 20, "the pictures")
        seen = "[...document.querySelectorAll('.ck-main > .card')].filter(c => c.getClientRects().length).map(c => c.dataset.card.split('.')[1])"
        self.assertEqual(b.js(seen), ["field-ladder", "director", "changes"])
        self.assertFalse(b.js("!!window.LightweightCharts"))          # the chart's library waits until the chart is asked for
        b.js("document.querySelector('.dr .ck-swap [data-v=\"chart\"]').click()")
        b.wait("CKC.key === market", 20, "the price chart")
        self.assertEqual(b.js(seen), ["field-ladder", "chart", "changes"])
        b.open(self.server.url)                                       # this browser remembers the choice
        b.wait(STARTED)
        self.assertEqual(b.js(seen)[1], "chart")
        press = "document.dispatchEvent(new KeyboardEvent('keydown', {key: '%s', bubbles: true}))"
        b.js(press % "v")
        b.wait("teNow && teAt", 20, "Telescope, the next one round")
        self.assertEqual(b.js(seen), ["field-ladder", "telescope", "changes"])
        self.assertEqual(b.js("[...document.querySelectorAll('.te .ck-swap button')].map(x => [x.innerText, x.ariaSelected])"), [["Director", "false"], ["Price chart", "false"], ["Telescope", "true"]])
        b.js(press % "v")
        b.wait("drNow && drRow.length > 3 && !document.getElementById('ckDir').classList.contains('dr-wait')", 20, "Director again")
        live = b.js("drNow.live && drH.innerText")
        b.js(press % "ArrowLeft")
        was = b.js("({live: drNow.live, h: drH.innerText, sub: drSub.innerText, back: !drLive.hidden, on: [...drStrip.children].findIndex(x => x.getAttribute('aria-current') === 'true') - drRow.length})")
        self.assertEqual((was["live"], was["back"], was["on"]), (False, True, -2))
        self.assertNotEqual(was["h"], live)
        self.assertRegex(was["sub"], r"^NQ [\d,]+ at Tue \d+:\d\d\sAM, levels as of Tue \d+:\d\d\sAM\sET$")
        b.js("drLive.click()")
        self.assertEqual(b.js("[drNow.live, drH.innerText, drLive.hidden]"), [True, live, True])
        self.assertEqual(b.errors, [])

    def test_the_other_market_while_the_camera_moves(self):
        """27 Dec 2026: the frame after a switch of market found no camera, and the switch left a script error."""
        b = open_page(self.server)
        go(b, "cockpit")
        b.wait("drNow && drNow.S.id.startsWith('NQ') && drCam", 20, "the pictures")
        b.js("(delete drGot.ES, drCam.t0 -= 600, drDraw(drNow), setMarket('ES'), new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))).then(() => true))")
        b.wait("drNow && drNow.S.id.startsWith('ES')", 20, "ES's pictures")
        self.assertEqual(b.errors, [])


class ChartFirst(unittest.TestCase):
    """The owner, 29 Dec 2026: "make the chart bigger on the cockpit screen. Make all the other things a little smaller." The chart's height counts on where it
    begins (--ck-top): a line more above it pushes its end out of the first screen, and nothing else would say so."""
    AT = """(() => { const on = s => [...document.querySelectorAll(s)].find(e => e.offsetParent), r = e => e.getBoundingClientRect(), d = r(on('.ck-chart .ck-hm, .ck-chart .dr-set')), n = r(ckNew);
      const bar = r(on('.area')).top - 112;                              // the purple bar of a made-up day, which the real app has not
      return {top: d.top - bar, bottom: d.bottom - bar, share: 100 * d.width * d.height / innerWidth / innerHeight, says: parseFloat(getComputedStyle(cockpitView).getPropertyValue('--ck-top')),
        ladder: r(on('.ck-lad')).top - bar, bar: Math.min(...[...document.querySelectorAll('.ck-row .ck-bar')].map(e => e.clientWidth)), side: document.documentElement.scrollWidth - innerWidth + Math.max(0, on('.area').scrollWidth - on('.area').clientWidth),
        news: [n.top >= 0 && n.bottom <= innerHeight && n.height >= 12, ckNew.innerText, ...[ckNew, ckChg.firstElementChild].map(x => [...x.querySelectorAll('.ck-ct, .ck-chg b, .ck-chg .m')].map(e => e.textContent))]}; })()"""

    # five moves of one reading, one of them for the third time: what the newest line shows of them, and the words of the regime's curve
    FIVE = """(() => { const S = curW().result.session, was = S.changes, un = S.unconfirmed, t = curW().result.summary.asof, at = n => new Date(Date.parse(t) - n * 6e4).toISOString();
      S.unconfirmed = []; S.changes = [["C1", 20158, 20208], ["C2", 20108, 20158], ["P1", 20057, 19956], ["P2", 19956, 20057], ["CW", 20158, 20208]].map(([what, frm, to]) => ({t, what, frm, to}));
      S.changes.unshift({t: at(20), what: "C1", frm: 20158, to: 20208}, {t: at(10), what: "C1", frm: 20208, to: 20158}); renderCockpit();
      const q = ckNew.getBoundingClientRect(), whole = [...ckNew.querySelectorAll('.ck-chg')].filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.right <= q.right + 1 && r.bottom <= q.bottom + 1; }).length;
      const out = [whole, ckNew.classList.contains('cut'), (ckNew.querySelector('.ck-x') || {}).textContent, ckNew.title.split('\\n').length, document.getElementById('ckGo').textContent]; S.changes = was; S.unconfirmed = un; renderCockpit(); return out; })()"""

    def test_the_chart_fills_the_first_screen(self):
        b, slack = open_page(at_11()), 0 if os.name == "nt" else 40            # GitHub's letters are wider: a line there can wrap
        self.addCleanup(b.js, "ckSetView('director'), true")
        go(b, "cockpit")
        for w, h, share, seen in ((1920, 1080, 30, 500), (1366, 768, 20, 245), (900, 1000, 24, 300)):
            b.size(w, h)
            for m, view in (("NQ", "director"), ("NQ", "chart"), ("ES", "telescope")):
                b.js(f"setMarket('{m}'), ckSetView('{view}'), true")
                b.wait(f"ckHm && ckHm._key === '{m}' && !!document.querySelector('.ck-row .ck-bar')", 20, "the ladder")
                time.sleep(.3)
                at, where = b.js(self.AT), (w, m, view)
                self.assertGreaterEqual(at["share"], share, where)
                self.assertGreaterEqual(min(h, at["bottom"]) - at["top"], seen - slack, where)
                self.assertLess(abs(at["says"] - at["top"]), 30 + slack, (where, at["says"], at["top"]))      # --ck-top (terminal.css) and the real place
                if w == 1920:
                    self.assertLessEqual(at["bottom"], h + slack, where)
                if w == 900:
                    self.assertLess(at["top"], at["ladder"], where)
                self.assertGreaterEqual(at["bar"], 40, where)                     # the ladder's share bars: gone in a card of 300 px, and no check of cut-off words sees it
                self.assertLessEqual(at["side"], 0, where)
                shown, line, first, card = at["news"]
                self.assertTrue(shown, where)                                    # what just changed, with its time, is the card's own newest line
                self.assertTrue(line.lower().startswith("what changed"), line)
                self.assertEqual(first, card, where)
                self.assertGreaterEqual(len(first), 3, where)
                if view == "director" and os.name == "nt":                        # every move whole, never a price cut in half; and the curve keeps both its words
                    whole, cut, times, lines, curve = b.js(self.FIVE)
                    self.assertEqual([whole, cut, times, lines], [5, False, "3×", 6], where)
                    self.assertIn("follows", curve, where)
                    self.assertIn("leans", curve, where)
        self.assertEqual(b.errors, [])


class CandleSizes(unittest.TestCase):
    """The owner, 28 Dec 2026: 2, 3, 5 and 15-minute candles on the price chart, 1 and 5 in Director, and the time left in a live one."""

    def test_the_chart_holds_the_minutes_counted_again(self):
        b = open_page(MAIN)
        go(b, "the price chart")
        for m in ("NQ", "ES"):
            b.js(f"setMarket('{m}'), true")
            b.wait("CKC.key === market", 20, f"{m}'s chart")
            minutes = MAIN.get(f"/api/heatmap?market={m}&tf=1m")["candles"]
            for size in (15, 5, 3, 2, 1):
                b.js(f"document.querySelector('#ckTfs [data-k=\"{size}m\"]').click()")
                want = {}
                for t, o, h, lo, c, *_ in minutes:
                    bar = want.setdefault(t - t % (60 * size), [o, h, lo, c])
                    bar[1:] = [max(bar[1], h), min(bar[2], lo), c]
                self.assertEqual({x[0]: x[1:] for x in b.js("CKC.series.data().map(c => [c.time, c.open, c.high, c.low, c.close])")}, want, (m, size))
                self.assertTrue(b.js("ckChSub.textContent").startswith(f"{size}m candles"), size)
        self.assertEqual(b.errors, [])

    def test_a_level_at_the_price_keeps_its_name_readable_on_the_heatmap(self):
        """28 Dec 2026: with price at P1 the price's dotted line ran through the words "P1 · Ab1". The names stand over it now, each on a plate of the chart's colour."""
        b = open_page(MAIN)
        got = b.js("""(() => {
          const p = new HeatPrimitive({data: () => null}), cv = document.createElement("canvas"), cx = cv.getContext("2d"); cv.width = 200; cv.height = 60;
          cx.fillStyle = "#f0f"; cx.fillRect(0, 29, 200, 2);                                   // the price's line, through the middle of the name
          p.says = [{label: "P1 \u00b7 Ab1", col: "#c44716", weak: false, font: "600 14px monospace", fs: 14, x: 40, y: 35}];
          p.names({useBitmapCoordinateSpace: f => f({context: cx})});
          cx.font = "600 14px monospace"; const w = cx.measureText("P1 \u00b7 Ab1").width, px = cx.getImageData(0, 29, 200, 2).data, line = [];
          for(let x = 0; x < 200; x++) if(px[4 * x] === 255 && px[4 * x + 1] === 0 && px[4 * x + 2] === 255) line.push(x);
          return {order: p.paneViews().map(v => v.zOrder()), w, line};
        })()""")
        self.assertEqual(got["order"], ["bottom", "top"])
        self.assertEqual([x for x in got["line"] if 38 <= x <= 40 + got["w"] + 2], [])                       # no piece of the line within the name
        self.assertTrue(got["line"][0] == 0 and got["line"][-1] == 199)                                       # and the line itself goes on beside it
        self.assertEqual(b.errors, [])

    def test_every_level_the_indicator_draws_is_on_the_chart_and_in_the_ladder(self):
        """28 Dec 2026, the owner with TradingView beside the Cockpit: levels were missing. What the indicator draws is counted from the paste's own words."""
        for server in (MAIN, at_11()):
            b = open_page(server)
            go(b, "the price chart")
            for m in ("NQ", "ES"):
                b.js(f"setMarket('{m}'), true")
                b.wait("CKC.key === market && ckWeights.length && CKC.words().rows.length", 20, f"{m}'s chart")
                r = next(w for w in server.get("/api/all")["workers"] if w["market"] == m)["result"]
                s, to = r["summary"], r["mapped"]["mapping"]          # a day played back makes no paste: its ranks go through the paste's own maker here
                at, nth, want = lambda p: p * to["factor"] + to["offset"], {"C": 0, "P": 0}, {}
                ranks = [(x[0], *map(float, x[1:].split(":"))) for x in export.ranked_token(s["extras"]["nearest"]["ranked"]).split(",") if x[0] in "CP"]
                for side, price, share in ranks:
                    nth[side] += 1
                    if share >= max(r[2] for r in ranks) * 0.05:
                        want[f"{side}{nth[side]}"] = at(price)
                want.update({name: at(x["price"]) for name, x in (("CW", s["call_wall"]), ("PW", s["put_wall"]), ("ZG", s["zero_gamma"]), ("flip", s["extras"]["nearest"]["zero_gamma"])) if x})
                self.assertGreater(len(want), 8, m)
                own = {f"{side}{i}": share for side in "CP" for i, (_, _, share) in enumerate([x for x in ranks if x[0] == side], 1)}
                rows = b.js("ckWeights.map(r => ({p: r.p, names: r.names.map(n => n === ckState().flip ? 'flip' : n), share: r.share, line: r.line !== false, since: r.since ?? null}))")
                px = b.js("ckState().price")
                for name, price in want.items():                      # one row for a price: levels within 0.03% of it share one, as there
                    row = next(r for r in rows if name in r["names"])
                    self.assertLess(abs(row["p"] - price), px * 3e-4 + .26, (m, name))
                    self.assertTrue(row["line"], (m, name))
                    self.assertTrue(own.get(name) is None or row["share"] in [own.get(n) for n in row["names"]], (m, name))
                    self.assertTrue(row["since"] is None or row["since"] / 1000 <= utc(s["asof"]), (m, name))
                ladder = b.js("[...ckLad.querySelectorAll('.ck-row:not(.ck-px)')].map(e => ['.ck-n', '.ck-sh', '.ck-p'].map(q => e.querySelector(q).textContent))")
                self.assertEqual(ladder, [[" · ".join(n if n != "flip" else b.js("ckState().flip") for n in r["names"]), "" if r["share"] is None else "<1%" if r["share"] < .5 else f"{r['share'] + 1e-9:.0f}%", f"{r['p'] + 1e-9:,.0f}"] for r in rows])      # the ladder says what the chart draws
                col = b.js("({rows: CKC.words().rows.map(q => ({y: q.y, h: q.h, names: q.fold ? q.fold.flatMap(f => f.names || []) : q.names || []})), H: CKC.chart.paneSize().height, pin: CKC.layout().map(q => [q.at, q.y, q.h, q.under, !!q.pin])})")
                self.assertEqual([n for r in col["rows"] for n in r["names"]], b.js("ckWeights.flatMap(r => r.names)"))      # each named once beside the candles, the highest first
                for one, two in zip(col["rows"], col["rows"][1:]):
                    self.assertGreaterEqual(two["y"] - one["y"], (one["h"] + two["h"]) / 2 - 1e-6)      # and none over the next
                for true, y, h, under, pin in col["pin"]:             # the live price's label on its own line, nothing else on the axis
                    self.assertTrue(pin)
                    self.assertAlmostEqual(y, min(max(true, h / 2), col["H"] - h / 2 - under))
                b.js("setPage('heatmap'), true")                        # and beside the Heatmap's newest snapshot
                b.wait("hm && hm._key.startsWith(market) && hm._marks.length", 20, f"{m}'s Heatmap")
                marks = {n: p for names, p in b.js("hm._marks.map(m => [m.label, m.p])") for n in names.split(" · ")}
                ours = {n for n in marks if n[0] in "CP"} - ({"C1", "C2", "P1", "P2"} - set(want))      # the first two of a side are always there, thin or not
                self.assertEqual(ours, {n for n in want if n[0] in "CP" and n[1:].isdigit()})
                for n in ours:
                    self.assertAlmostEqual(marks[n], want[n], delta=.51, msg=(m, n))
                go(b, "the price chart")
            self.assertEqual(b.errors, [])

    def test_the_time_left_stands_under_a_live_price_only(self):
        b = open_page(MAIN)
        go(b, "the price chart")
        b.wait("CKC.key === market", 20, "the chart")
        for size, left in ((1, "00:40"), (5, "04:40"), (15, "14:40")):
            b.js(f"document.querySelector('#ckTfs [data-k=\"{size}m\"]').click()")
            got = b.js("""(() => { const now = Date.now, at = ckShown()._end, say = () => (CKC.clock(), (CKC.tags().find(t => t.pin) || {left: ""}).left), out = [];       // the last candle is 20 seconds old, by a clock stopped for a moment
              Date.now = () => (at + 20) * 1000; livePx[market] = {price: 1, t: at + 20, way: "feed", k: 1, candles: []}; livePxT = Date.now(); liveOff = 0; out.push(say());
              ckReplay = at; out.push(say()); ckReplay = null; livePx[market].price = null; out.push(say()); livePx[market].price = 1; out.push(say());
              Date.now = () => (at + 3 * %d) * 1000; livePxT = Date.now(); out.push(say()); Date.now = now; livePxT = 0; out.push(say()); return out; })()""" % (size * 60))
            self.assertEqual(got, [left, "", "", left, "", ""], size)      # live; a replay; no live price; live again; its candle long over; the app stopped answering
        self.assertEqual(b.errors, [])

    def test_where_the_price_comes_from_follows_the_price(self):
        """28 Dec 2026: a live price, with its seconds, stood over "Yahoo 1-min bar, delayed" until the next minute's drawing."""
        b = open_page(MAIN)
        for mode, tag in (("m", "document.querySelector('#ckBan [data-pxt]').closest('.ck-tag')"), ("mc", "document.querySelector('#ckMc [data-pxt=\"NQ\"]').closest('.ck-tag')")):
            go(b, "cockpit")
            b.wait("ckHm && ckHm._key === market && !!document.querySelector('#ckBan [data-pxt]')", 8, "the price")
            if mode == "mc": b.js("ckSetMode('mc')")
            got = b.js("""(() => { const say = () => %s.textContent.split(" · ")[0], x = livePx[market], out = [say()], q = ckNowPx(market, curW().result);
              livePx[market] = {price: q.price, t: Date.now() / 1000, way: "feed", k: 1, candles: []}; livePxT = Date.now(); renderTicker(); ckTick(); out.push(say()); const top = () => /^Live/.test($("ticker").querySelector('[data-px="NQ"]').title), lit = top();
              livePx[market] = x; ckTick(); out.push(say(), lit, top()); return out; })()""" % tag)
            self.assertNotEqual(got[0], "live"); self.assertEqual(got[1], "live", mode)
            self.assertEqual(got[2], got[0])                     # the feed stopped: the older price says so at once
            self.assertEqual(got[3:], [True, False], mode)       # and on top of every page
        self.assertEqual(b.errors, [])

    def test_directors_two_sizes_and_the_command_bar(self):
        b = open_page(MAIN)
        go(b, "cockpit")
        b.wait("drNow && drNow.size === 1 && drCam", 20, "Director")
        near = b.js("drCam.t1 - drCam.t0")
        b.js("document.querySelector('#drTfs [data-k=\"5m\"]').click()")
        b.wait(f"drNow.size === 5 && drCam.t1 - drCam.t0 > {near}", 20, "the camera further back")
        b.js("COMMANDS.find(c => c.code === '15M').run()")
        b.wait("!ckOn() && CKC.key === market && ckShown().tf === '15m'", 20, "the price chart at 15 minutes")
        b.js("COMMANDS.find(c => c.code === 'DIRECTOR').run()")
        b.wait("ckOn() && drNow.size === 5", 20, "Director as it was left")
        b.open(MAIN.url)                                              # this browser remembers both
        b.wait(STARTED)
        self.assertEqual(b.js("[ckTf, drTf, ...document.querySelectorAll('#ckTfs [aria-selected=true], #drTfs [aria-selected=true]')].map(x => x.textContent || x)"), ["15m", "5m", "5m", "15m"])
        self.assertEqual(b.errors, [])


class SessionsBefore(unittest.TestCase):
    """The Cockpit's "Today against the sessions before", counted again here from the app's own answers: its plans, its bars and its candles."""
    ready = "ghoNow && ghoNow.st.me && ghoDrawn.startsWith(market)"

    def test_the_sentence_the_list_and_the_colour(self):
        server, day = at_11(), replay_fixture.DAY
        b, opens = open_page(server), replay_fixture.marketcal.rth_open_dt(day).timestamp()
        go(b, "cockpit")
        for m in ("NQ", "ES"):
            b.js(f"ckReplay = null, setMarket('{m}'), true")
            ans = server.get(f"/api/ghosts?market={m}")
            mine = {"session": day.isoformat(), "unit": ans["open"]["unit"], "bars": [[(c[0] - opens) / 60, c[2], c[3]] for c in server.get(f"/api/heatmap?market={m}&tf=1m")["candles"] if c[0] >= opens]}
            for at in (None, 50):                                         # as it stands, then the replay at 10:20 AM
                b.wait(self.ready, 20, f"{m}'s card")
                if at:
                    b.js(f"ckReplay = {opens + 60 * at}, renderCockpit(), true")
                    b.wait("ckState().rpOk", 20, "the levels of that time")
                k = at or round(mine["bars"][-1][0]) + 1
                far = {s["session"]: (max(x[1] for x in s["bars"] if x[0] < k) - min(x[2] for x in s["bars"] if x[0] < k)) / s["unit"] for s in [mine, *ans["sessions"]]}
                r = far[mine["session"]]
                above = {d for d, x in far.items() if x > r}
                got = b.js("({h: document.querySelector('.gho-h').textContent, rows: [...document.querySelectorAll('.gho-r[data-d]')].map(e => [e.dataset.d, +e.querySelector('b').textContent]),"
                           "me: document.querySelector('.gho-v .dot').getAttribute('class').replace('dot', '').trim(), ban: document.querySelector('#ckBan .ck-reg b').className.replace('ck-big', '').trim()})")
                by, x, n = re.search(r"by (\d+:\d\d AM) ET the range is ([\d.]+) of the priced move, and (all|none|\d+) (?:of the )?20 sessions before had gone further by then\.$", got["h"]).groups()
                self.assertEqual(by, f"{datetime.fromtimestamp(opens + 60 * k, replay_fixture.marketcal.NY):%I:%M %p}".lstrip("0"))
                self.assertAlmostEqual(float(x), r, delta=0.0051)
                self.assertEqual({"all": 20, "none": 0}.get(n) if n in ("all", "none") else int(n), len(above))
                self.assertEqual([d for d, _ in got["rows"]].index(mine["session"]), len(above))      # as many rows above today's as the sentence says
                self.assertEqual({d for d, _ in got["rows"][:len(above)]}, above)
                for d, v in got["rows"]:
                    self.assertAlmostEqual(v, far[d], delta=0.0051, msg=d)
                self.assertIn(got["ban"], ("pos", "neg", "dim"))
                self.assertEqual(got["me"], got["ban"].replace("dim", ""))                            # today in the colour the banner gives its regime
        self.assertEqual(b.errors, [])

    def test_the_command_opens_it_and_the_keys_bring_a_session_forward(self):
        b = open_page(at_11())
        b.call("Emulation.setFocusEmulationEnabled", enabled=True)          # a page without a window has no focus, so no focus events
        self.addCleanup(b.call, "Emulation.setFocusEmulationEnabled", enabled=False)
        go(b, "cockpit")
        b.js("ckSetMode('focus'), true")
        self.assertFalse(b.js("!!document.querySelector('.ck-gho').getClientRects().length"))         # focus mode is the chart alone
        b.js("COMMANDS.find(c => c.code === 'GHOSTS').run(), true")
        b.wait(self.ready, 20, "the card")
        self.assertTrue(b.js("(r => r.top < innerHeight && r.bottom > 0)(document.querySelector('.ck-gho').getBoundingClientRect())"))
        note = "document.querySelector('#ckGhoN').textContent"
        self.assertTrue(b.js(note).startswith("Today: high "))
        b.js("document.querySelector('.gho-r[data-d]').focus(), true")
        b.js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowDown', bubbles: true, cancelable: true})), true")
        got = b.js(f"({{at: [...document.querySelectorAll('.gho-r')].indexOf(document.activeElement), on: [...document.querySelectorAll('.gho-r')].findIndex(r => r.classList.contains('on')), "
                   f"note: {note}, name: dayName(document.activeElement.dataset.d), drawn: [...document.querySelectorAll('.gho-v .pk')].every(p => p.getAttribute('d').startsWith('M'))}})")
        self.assertEqual((got["at"], got["on"], got["drawn"]), (1, 1, True))
        self.assertTrue(got["note"].startswith(got["name"]), got)
        b.js("document.activeElement.blur(), true")
        self.assertTrue(b.js(note).startswith("Today: high "))
        self.assertEqual(b.errors, [])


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


class BrokenOnPurpose(unittest.TestCase):
    """The finish line: break a card and the checks above fail, name it, and Data health has the error."""

    @classmethod
    def setUpClass(cls):
        cls.dash = DAY / "broken-dashboard"
        shutil.copytree(ROOT / "dashboard", cls.dash)
        cls.server = replay_fixture.Server(DAY, "--dashboard", str(cls.dash))
        cls.addClassCleanup(cls.server.close)
        cls.server.next(replay_fixture.READY)

    def broken(self, name: str, code: str) -> Browser:
        """The page with one of its files replaced, the others as they are."""
        shutil.copytree(ROOT / "dashboard" / "js", self.dash / "js", dirs_exist_ok=True)
        (self.dash / "js" / name).write_bytes(code.encode("utf-8"))
        BROWSER.size(1366)
        BROWSER.open(self.server.url)
        return BROWSER

    def first_line(self, fn: str, code: str) -> tuple[str, str]:
        """(the file that holds the function, its text with `code` put first in the function)."""
        for f in page_files():
            out, n = re.subn(rf"^((?:async )?function {fn}\([^\n]*?\)\{{)", lambda m: m.group(1) + code, f.read_text(encoding="utf-8"),
                             count=1, flags=re.M)
            if n:
                return f.name, out
        self.fail(f"no function {fn}")

    def test_a_card_that_quietly_draws_nothing_is_noticed(self):
        for fn, page, part in (("renderLevelMap", "levels", "levels.level-map is still loading"), ("renderMaxPain", "levels", "#maxpain is empty"),
                               ("renderExpiry", "levels", "#byExpiry is empty"), ("renderFlow", "quant", "quant.flow is still loading")):
            with self.subTest(fn):
                b = self.broken(*self.first_line(fn, " return;"))
                b.wait(STARTED)
                got = problems(b, page, seconds=1.5)
                self.assertTrue(any(part in x for x in got), got)

    def test_a_card_that_throws_is_noticed_and_recorded(self):
        b = self.broken(*self.first_line("renderLevelMap", " throw new Error('broken on purpose');"))
        b.wait(STARTED)
        got = problems(b, "levels", seconds=1.5)
        self.assertTrue(got)
        b.js("load().then(() => true)")                              # what the page's own 20-second timer calls
        self.assertIn("Drawing this failed, not the connection (broken on purpose)", b.js("document.querySelector('#banner').textContent"))
        row = next(r for r in self.server.get("/api/sources")["sources"] if r["name"] == "Page errors (this PC)")
        self.assertEqual(row["status"], "failing")
        self.assertIn("broken on purpose", row["error"])

    def test_a_blank_page_is_noticed_and_recorded(self):
        b = self.broken("core.js", "let let = 1;")                   # the first file does not even parse
        self.assertTrue(problems(b, "levels", seconds=1.0))
        self.assertTrue(any("SyntaxError" in e for e in b.errors), b.errors)
        row = next(r for r in self.server.get("/api/sources")["sources"] if r["name"] == "Page errors (this PC)")
        self.assertIn("core.js", row["detail"])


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
        b.wait("WAS.two && WAS.two.every(f => f.isConnected && f.contentDocument.querySelector('.area'))", 30, "both versions loading again")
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
        for card, by in {"cockpit.changes": ["ckRender", "ckChanges", "lwPassed"], "cockpit.chart": ["CKC", "heatChart"], "bias.regime-strip": ["renderLedger"], "levels.changes": ["renderPlan", "chgFold"]}.items():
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


class HandsOn(unittest.TestCase):
    def type(self, b, key: str, code: str = "", text: str = "") -> None:
        for kind in ("keyDown", "keyUp"):
            b.call("Input.dispatchKeyEvent", type=kind, key=key, code=code or key, **({"text": text or key} if kind == "keyDown" and len(text or key) == 1 else {}),
                   **({"windowsVirtualKeyCode": 13} if key == "Enter" else {}))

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


class MarkedAsReplay(unittest.TestCase):
    def test_every_page_says_replay_and_no_paste_exists(self):
        b = open_page(MAIN)
        for p in PAGES:
            go(b, p)
            strip = b.js("(() => { const s = document.querySelector('#replayStrip'), r = s.getBoundingClientRect(); "
                         "return document.elementFromPoint(innerWidth / 2, 12) === s && r.width >= innerWidth - 20 && s.textContent; })()")
            self.assertRegex(strip or "", r"^REPLAY . Tue, Dec 22, 2026, 9:41:\d\d AM ET . saved data of Tue, Dec 22, not live$", p)
        self.assertRegex(b.wait("document.title.startsWith('REPLAY') && document.title"), "INTRAQ")
        self.assertTrue(b.js("copyAll.disabled"))
        self.assertNotIn("GEX1;", json.dumps(MAIN.get("/api/all")))
        self.assertEqual(b.js("fetch('/api/pine/all?which=published').then(r => r.status)"), 503)
        self.assertEqual(b.js("navigator.serviceWorker.getRegistrations().then(r => r.length)"), 0)


if __name__ == "__main__":
    unittest.main()
