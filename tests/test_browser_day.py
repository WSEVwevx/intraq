"""The day as pictures: Director, the price chart's candle sizes and levels, today against the sessions before, each counted again from the app's own answers.
In a real browser on the made-up day (tests/browser_day.py)."""
import os
import re
import time
import unittest
from datetime import datetime

from tests import browser_day, replay_fixture
from tests.browser_day import STARTED, at_11, open_page, utc
from tests.page_look import go
from gexsys import export

MAIN = BROWSER = DAY = None                              # browser_day.start fills them
# the newest minutes come from a live feed, as in a real session, where the free candles end ten minutes ago. feedOn(): heard just now; feedOff(): without it again.
# Until then the page's own requests for candles wait: on GitHub one came back in the middle of a test, with the minutes that the feed was to bring
FEED = """(n => { const H = ckHm, mine = ckUrl(), px = livePx, at = livePxT, ask = window.fetch, held = [], cut = {...H, last: null, vol_k: 1, candles: H.candles.slice(0, -n), _times: H._times.slice(0, -n)};
  window.fetch = (u, ...a) => String(u).startsWith(mine) ? new Promise(go => held.push(() => go(ask(u, ...a)))) : ask(u, ...a);
  window.feedOn = () => { ckHm = cut; livePx = {...px, [market]: {price: H.candles.at(-1)[4], t: Date.now() / 1000, way: 'feed', k: 1, candles: H.candles.slice(-n).map(c => [...c.slice(0, 5), 1, c[5]])}}; livePxT = Date.now(); renderCockpit(); };
  window.feedOff = () => { window.fetch = ask; held.forEach(go => go()); ckHm = H; livePx = px; livePxT = at; drFree(); ckReplay = null; renderCockpit(); }; feedOn(); return true; })(%d)"""


def setUpModule():
    browser_day.start(globals())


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

    def test_every_picture_opens_its_own_scene(self):
        """1 Jan 2027: a scene that a level's move had cut short opened the next one. Its last moment is a millisecond before that, and was rounded up."""
        b = open_page(self.server)
        go(b, "cockpit")
        for m in ("NQ", "ES"):
            b.js(f"setMarket('{m}'), true")
            b.wait(f"drNow && drNow.S.id.startsWith('{m}') && drRow.length > 3", 20, f"{m}'s pictures")
            seen = b.js("""(() => { const all = drScenesNow.flatMap(S => S.shots.map(s => ({S, s}))), out = all.map(x => { drGo(x); return [x.s.end && x.s.still === x.s.end - 1, `${x.s.kind} ${drClock(x.s.start)}`, `${drNow.S.id === x.S.id && drNow.s.start === x.s.start ? x.s.kind : drNow.s.kind} ${drClock(drNow.s.start)}`]; });
              drFree(); ckReplay = null; renderCockpit(); return out; })()""")
            self.assertTrue(any(short for short, _, _ in seen), m)
            self.assertEqual([got for _, _, got in seen], [want for _, want, _ in seen], m)
            for n in (20, 40):                                        # in a real session the newest minutes are the live feed's: they were gone in a look back, and with them the scenes that began there
                b.js(FEED % n)
                seen, row, back, paid = b.js("""(() => { const say = x => [x.S.kind, x.s.kind, drClock(x.s.start)].join(' '), row = () => drRow.map(say), vw = () => drScenesNow.at(-1).bars.filter(x => x.vw != null).length;
                  feedOn(); const was = vw(), live = row(), all = drScenesNow.flatMap(S => S.shots.map(s => ({S, s}))), out = all.map(x => { drGo(x); return [say(x), say(drNow)]; }); drGo(drRow.at(-2)); const back = row(), paid = [was, vw(), drScenesNow.at(-1).bars.length]; feedOff(); return [out, live, back, paid]; })()""")
                self.assertEqual([got for _, got in seen], [want for want, _ in seen], (m, n))
                self.assertEqual(back, row, (m, n))                   # and the row of pictures stays as it was
                self.assertEqual(paid, paid[-1:] * 3, (m, n))         # each minute with its VWAP, live and in a look back
        self.assertEqual(b.errors, [])

    def test_a_look_back_of_a_few_minutes_keeps_every_candle(self):
        """1 Jan 2027: a step back in a session took the live feed's minutes, the last ten, off the price chart, Telescope and Auction, and the Cockpit's price was the
        one from before them."""
        b = open_page(self.server)
        go(b, "cockpit")
        b.js("setMarket('NQ'), ckSetView('director'), true")
        b.wait("drNow && drNow.live && ckHm.candles.at(-1)[0] >= Date.now() / 1000 - 720", 20, "the newest candles")
        b.js(FEED % 20)
        now, then, close = b.js("(feedOn(), (x => [x.at(-1)[0], x.at(-10)[0], x.at(-11)[4]])(ckEst(ckHm)))")
        last = {"director": ("drNow", "drNow.S.bars.findLast(x => x.t + 6e4 <= drNow.t).t / 1000"), "telescope": ("teNow && teTo", "teTo[0]"), "auction": ("auNow && auNow.run", "auNow.run[0]"),
                "tandem": ("tdNow && tdNow.ok.length === 2", "tdNow.ok.find(s => s.m === 'NQ').run[0]"),
                "chart": ("CKC.key === market && CKC.series", "CKC.series.data().filter(x => x.open != null && x.time + 60 <= (ckReplay ?? 1e12)).at(-1).time")}
        for view, (ready, candle) in last.items():
            b.js(f"(ckReplay = null, ckSetView('{view}'), true)")
            b.wait(f"(feedOn(), !!({ready}) && {candle} === {now})", 20, view)
            b.js(f"(ckReplay = {then}, feedOn(), true)")             # drawn once: Auction asks for a past time when it has stood still for a moment
            b.wait(f"'{view}' !== 'auction' || !!(auGot[market + {then}] || {{}}).a", 30, "Auction's answer for that time")
            # the page's own question about the live price comes back empty here and may have put the pretend feed away meanwhile: on before each look
            b.wait(f"(feedOn(), !!({ready}) && {candle} === {then - 60})", 15, f"{view}, looking back to ten minutes before its newest candle")
            self.assertEqual(b.js("(feedOn(), (k => [k.price, k.priceT / 1000])(ckState()))"), [close, then], view)
        b.js("(feedOff(), ckSetView('director'), true)")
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
        self.assertEqual(b.js("[...document.querySelectorAll('.te .ck-swap button')].map(x => [x.innerText, x.ariaSelected])"), [["Director", "false"], ["Price chart", "false"], ["Telescope", "true"], ["Auction", "false"], ["Tandem", "false"]])
        b.js(press % "v")
        b.wait("auNow && auNow.a", 20, "Auction, the next one round")
        self.assertEqual(b.js(seen), ["field-ladder", "auction", "changes"])
        a = self.server.get("/api/auction?market=NQ")
        self.assertRegex(b.js("document.getElementById('auSay').innerText"), rf"^Price is (inside|above|below) [\w ']+, {a['days'][-1]['value']['low']:,.0f} to ")
        self.assertIn("rows of 10 points", b.js("auSub.innerText"))
        self.assertTrue(b.js("(() => { const p = auPic.getContext('2d').getImageData(0, 0, auPic.width, auPic.height).data, seen = new Set(); for(let i = 0; i < p.length; i += 4 * 97) seen.add(p[i] << 16 | p[i + 1] << 8 | p[i + 2]); return seen.size > 8; })()"))      # drawn, not a blank
        b.js(press % "v")
        b.wait("tdNow && tdNow.ok.length === 2 && Math.abs(tdNow.ok[0].pt - tdNow.ok[1].pt) < 120", 20, "Tandem, the last one round, with both markets' calculation of the same minute")
        self.assertEqual(b.js(seen), ["field-ladder", "tandem", "changes"])
        self.assertRegex(b.js("document.getElementById('tdSay').innerText"), r"^(NQ and ES are about even|(NQ|ES) is stronger than (NQ|ES))\. NQ is (up|down) \d+% of its expected move from the open, ES (up|down) \d+%\. (SMT |No SMT with a CVD divergence so far\.)")
        self.assertRegex(b.js("tdSub.innerText"), r"^\d-minute candles, .* levels of [\d:]+\s[AP]M\sET")
        self.assertEqual(b.js("tdNow.ok.map(s => Math.round(s.em / (tdRes(s.m).mapped.mapping.factor) * 10) / 10)"), [170, 49])      # the whole session's, as the evening before priced it
        odd = b.js("""(() => { const say = () => [document.getElementById('tdSay').innerText, tdSub.innerText], now = Date.now, D = drGot.ES, day = '2026-12-21', out = [];
          drGot.ES = {...D, day, open: D.open - 864e5, z: D.z - 864e5, at: now()}; tdRender(ckState()); out.push(say());      // an answer of the day before
          drGot.ES = {...D, at: now()}; Date.now = () => D.z + 3e4; tdRender(ckState()); out.push(say());                                                                     // just after the close, the last candles not here yet
          Date.now = now; drGot.ES = D; tdRender(ckState()); return out; })()""")
        self.assertRegex(odd[0][0], r"^NQ is (up|down) \d+% of its expected move from the open\. ES is loading\.$")
        self.assertRegex(odd[1][0], r"^(NQ and ES are about even|(NQ|ES) is stronger than (NQ|ES))\. NQ is ")
        self.assertRegex(odd[1][1], r"candles, delayed, last \d+:\d\d\s[AP]M\sET")
        self.assertEqual(b.js("tdSub.innerText.includes(', prices of ')"), b.js("Math.min(...tdNow.ok.map(s => s.pt)) >= Math.min(...tdNow.ok.map(s => s.run[0])) + 120"))      # a price newer than the candles has its own time
        self.assertEqual(b.js("(() => { const box = document.getElementById('tdSet'); box.style.width = '320px'; tdRender(ckState()); const out = [document.getElementById('tdMsg').innerText, tdNow]; box.style.width = ''; tdRender(ckState()); return [...out, tdNow.x1 > 60]; })()"),
                         ["This window is too narrow for Tandem: make it wider.", None, True])      # time ran to the left in it
        b.js(press % "f")
        b.wait("tdNow.ok.every(s => s.rows.length === 3)", 10, "focus, in both halves")
        b.js(press % "f")
        b.js("document.querySelector('#tdKinds [data-k=\"lines\"]').click()")
        self.assertRegex(b.js("tdSub.innerText"), r"^one-minute closes, ")
        b.js("document.getElementById('tdPlay').click()")                                        # the session as a film, each minute with what was known then
        b.wait("tdPlaying && tdOwn > tdNow.D.open + 20 * 6e4", 20, "the film")
        film = b.js("[tdNow.ok.every(s => s.run[0] * 1000 + 6e4 <= tdOwn), tdNow.marks.every(q => q.seen * 1000 <= tdOwn), document.getElementById('tdPlay').innerText, document.getElementById('tdLive').hidden]")
        self.assertEqual(film, [True, True, "Stop", True])
        b.js("document.querySelector('#tdKinds [data-k=\"candles\"]').click()")
        b.js(press % "v")
        self.assertEqual(b.js("[tdPlaying, tdOwn]"), [0, None])       # another view ends it
        b.wait("drNow && drRow.length > 3 && !document.getElementById('ckDir').classList.contains('dr-wait')", 20, "Director again")
        b.wait("drNow.live && ckHm.candles.at(-1)[0] >= Date.now() / 1000 - 720", 20, "the newest candles there are: ten minutes late")      # with older ones the row has other pictures
        live, *at, was = b.js("""(() => { const on = () => [[...drStrip.children].findIndex(x => x.getAttribute('aria-current') === 'true'), drRow.map(x => [x.S.kind, x.s.kind, drClock(x.s.start)].join(' '))], live = drNow.live && drH.innerText, a = on(); %s;
          return [live, a, on(), {live: drNow.live, h: drH.innerText, sub: drSub.innerText, back: !drLive.hidden}]; })()""" % press % "ArrowLeft")
        (i, before), (j, after) = at
        self.assertEqual((was["live"], was["back"], after, j), (False, True, before, i - 1), at)      # the picture left of the one that was on screen, in the same row
        self.assertGreater(j, -1, at)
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
    AT = """(() => { const on = s => [...document.querySelectorAll(s)].find(e => e.offsetParent), r = e => e.getBoundingClientRect(), d = r(on('.ck-chart .ck-hm, .ck-chart .dr-set')), over = (on('.au-say') || {offsetHeight: 0}).offsetHeight, n = r(ckNew);
      const bar = r(on('.area')).top - 112;                              // the purple bar of a made-up day, which the real app has not
      return {top: d.top - bar, bottom: d.bottom - bar, share: 100 * d.width * (d.height + over) / innerWidth / innerHeight, says: parseFloat(getComputedStyle(cockpitView).getPropertyValue('--ck-top')),
        ladder: r(on('.ck-lad')).top - bar, bar: Math.min(...[...document.querySelectorAll('.ck-row .ck-bar')].map(e => e.clientWidth)), side: document.documentElement.scrollWidth - innerWidth + Math.max(0, on('.area').scrollWidth - on('.area').clientWidth),
        over, news: [n.top >= 0 && n.bottom <= innerHeight && n.height >= 12, ckNew.innerText, ...[ckNew, ckChg.firstElementChild].map(x => [...x.querySelectorAll('.ck-ct, .ck-chg b, .ck-chg .m')].map(e => e.textContent))]}; })()"""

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
            for m, view in (("NQ", "director"), ("NQ", "chart"), ("ES", "telescope"), ("NQ", "auction"), ("ES", "tandem")):
                b.js(f"setMarket('{m}'), ckSetView('{view}'), true")
                b.wait(f"ckHm && ckHm._key === '{m}' && !!document.querySelector('.ck-row .ck-bar')", 20, "the ladder")
                time.sleep(.3)
                at, where = b.js(self.AT), (w, m, view)
                self.assertGreaterEqual(at["share"], share, where)
                self.assertGreaterEqual(min(h, at["bottom"]) - at["top"] + at["over"], seen - slack, where)      # the sentence of Auction and Tandem is part of their place
                self.assertLess(abs(at["says"] + at["over"] - at["top"]), 30 + slack, (where, at["says"], at["top"]))      # --ck-top (terminal.css) and the real place; that sentence stands over it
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
                strike = {**want, **{f"{side}{i}": at(price) for side in "CP" for i, (_, price, _) in enumerate([x for x in ranks if x[0] == side], 1)}}
                rows = b.js("ckWeights.map(r => ({p: r.p, names: r.names.map(n => n === ckState().flip ? 'flip' : n), share: r.share, line: r.line !== false, since: r.since ?? null}))")
                px = b.js("ckState().price")
                for name, price in want.items():                      # one row for a price: levels within 0.03% of its first one share it, as there
                    row = next(r for r in rows if name in r["names"])
                    self.assertLess(abs(want[row["names"][0]] - price), px * 3e-4 + .26, (m, name))
                    bar = next((n for n in row["names"] if n in own), row["names"][0])      # and it stands at the strike its bar is of
                    self.assertLess(abs(row["p"] - strike[bar]), .26, (m, name))
                    self.assertTrue(row["line"], (m, name))
                    self.assertTrue(own.get(name) is None or row["share"] in [own.get(n) for n in row["names"]], (m, name))
                    self.assertTrue(row["since"] is None or row["since"] / 1000 <= utc(s["asof"]), (m, name))
                ladder = b.js("[...ckLad.querySelectorAll('.ck-row:not(.ck-px)')].map(e => ['.ck-n', '.ck-sh', '.ck-p'].map(q => e.querySelector(q).textContent))")
                self.assertEqual(ladder, [[" · ".join(n if n != "flip" else b.js("ckState().flip") for n in r["names"]), "" if r["share"] is None else "<1%" if r["share"] < .5 else f"{r['share'] + 1e-9:.0f}%", f"{r['p'] + 1e-9:,.0f}"] for r in rows])      # the ladder says what the chart draws
                col = b.wait("CKC.words().rows.length && ({rows: CKC.words().rows.map(q => ({y: q.y, h: q.h, names: q.fold ? q.fold.flatMap(f => f.names || []) : q.names || []})), H: CKC.chart.paneSize().height, pin: CKC.layout().map(q => [q.at, q.y, q.h, q.under, !!q.pin])})", 2, "the column beside the candles")      # once, under load, a read came between two drawings and was empty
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


if __name__ == "__main__":
    unittest.main()
