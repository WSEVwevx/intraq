"""The Cockpit tab (dashboard/js/cockpit*.js and price.js, "// ---------- Cockpit:"): its numbers, run in node on fixed inputs.

The regime line is the one new number: (close of the last candle that had closed by a snapshot - that snapshot's
zero gamma in futures) / today's sigma. The first-touch rule is the track record's (trackrecord/reactions.py react),
checked against the Python function on random 1-minute days (fixed seed)."""
import json
import random
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from trackrecord import reactions
from gexpro.site import page_js
from tests.util import cockpit_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()
HTML = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
CK = cockpit_js()


def piece(start, end="\n}"):
    return start + JS.split(start, 1)[1].split(end, 1)[0] + end


SRC = "\n".join(["var ckReplay = null, STATIC = false;", next(l for l in JS.splitlines() if l.startswith("const lvPrice")), piece("function rankedLevels("), next(l for l in JS.splitlines() if l.startswith("const THIN")), piece("function thinLevels(")]
                + [next(l for l in CK.splitlines() if l.startswith("const CK_")) for _ in [0]]
                + [l for l in CK.splitlines() if l.startswith("const CK_")][1:]
                + [piece("const futPx = ", ";\n"), piece("const colMap = ", ";\n"), piece("function colFut("), piece("function ckRegimeLine("), piece("function ckTouches("), piece("function ckKept("), piece("function ckRows("), piece("function lvJoin("), piece("function ckWeight("), *[next(l for l in JS.splitlines() if l.startswith(x)) for x in ("const wtLine", "const drSame")],
                   next(l for l in CK.splitlines() if l.startswith("const ckNewest")), piece("const ckPassPrice", "};"),
                   *[next(l for l in CK.splitlines() if l.startswith(x)) for x in ("let livePx", "const hmTickPx", "const ckLive ", "const ckPxTxt", "const ckAtTxt", "const ckSide", "function ckLevels(")]])


def run(expr):
    js = SRC + "\nconsole.log(JSON.stringify(" + expr + "));"
    return json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TouchesAreOfTheOpenLevels(unittest.TestCase):
    def test_a_level_that_moved_keeps_no_touch(self):
        # 21 Dec 2026, 11:26 PM: "C2: broke 9:54 AM ET" of a level first computed that evening (round prices)
        t = {"C1": {"broke": 24}, "C2": {"broke": 40}, "P1": {"broke": 9}}
        got = run(f"ckKept({json.dumps(t)}, [['C1', 20000], ['C2', 20110], ['P1', null]], "
                  "[['C1', 20005], ['C2', 20100], ['P1', 19700], ['PW', 19500]], 200)")
        self.assertEqual(got, {"C1": {"broke": 24}})                # 5 points of basis drift: the same level

    def test_the_page_tests_the_open_levels(self):
        self.assertIn("touches = ckTouches(bars, day[0][1], at0, k.sigma, cm); kept = ckKept(touches, at0, ckLevels(k.lv, k.flip), k.sigma)", CK)
        self.assertIn("const every = ckRows(k, kept, Date.parse(ph.open)); let rows = every;", CK)
        self.assertRegex(CK, r"ckRibbon\([^\n]*\btouches\b")          # a touch that happened stays on the ribbon


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LivePrice(unittest.TestCase):
    """The price between two calculations (gexpro/live_price.py) is the one shown while it is there, and never when it is not."""
    HAVE = '(livePx = {NQ: {price: 28143.62, t: Date.now() / 1000 - 1}, ES: {price: null, why: "x"}}, livePxT = Date.now() - AGE, X)'

    def test_it_is_the_newest_while_the_app_answers(self):
        pick = 'ckNewest([{price: 28100, t: Date.now() - 30000}, ckLive("NQ")])'
        self.assertEqual(run(self.HAVE.replace("AGE", "3000").replace("X)", pick + ")"))["price"], 28143.5)       # on a whole tick, as the futures print
        self.assertEqual(run(self.HAVE.replace("AGE", "21000").replace("X)", pick + ")"))["price"], 28100)      # the app stopped answering
        self.assertIsNone(run(self.HAVE.replace("AGE", "0").replace("X)", 'ckLive("ES"))')))
        self.assertIsNone(run('ckLive("NQ")'))

    def test_the_feed_is_live_an_estimate_says_so(self):
        # 28 Dec 2026: NQ and ES from a futures feed; in a roll week it can be the old contract's, converted
        src = 'let market = "NQ";' + "\n".join([next(l for l in JS.splitlines() if l.startswith("const num = ")), next(l for l in CK.splitlines() if l.startswith("const liveTail = ")), piece("function ckLiveTip(")])
        go = lambda x: json.loads(subprocess.run(["node"], input=SRC + src + f"""const say = (way, k) => {{ livePx = {{NQ: {{price: 28143.25, t: 1, way, k, credit: way === "feed" ? "Data: X" : undefined}}}}; livePxT = Date.now();
            const q = ckLive("NQ"); return [q.src, ckPxTxt("NQ", q), ckLiveTip("NQ")]; }}; console.log(JSON.stringify({x}));""", capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(go('say("feed", 1)'), ["live", "28,143.25", "Live: NQ from a futures feed, to the second, a tick or two from the exchange's own print, nearly all closes within a few ticks of it. Data: X, this PC only."])
        got = go('say("feed", 1.0101)')
        self.assertEqual(got[:2], ["live estimate", "28,143"])
        self.assertIn("Live estimate: a futures feed that still has the NQ contract expiring next, converted to the new one", got[2])
        got = go('say("bars", 40.1)')
        self.assertEqual((got[:2], got[2].startswith("Live estimate: QQQ's live price")), (["live estimate", "28,143"], True))
        self.assertEqual(go("[[], [[0, 0, 0, 0, 0, 1]], [[0, 0, 0, 0, 0, 1], [60, 0, 0, 0, 0, 0]], [[0, 0, 0, 0, 0, 0]]].map(liveTail)"),
                         ["", ", then live", ", then live, 1 of 2 candles estimated from QQQ (faded)", ", then estimated from QQQ (faded)"])

    def test_the_card_drawn_anew_has_the_ticks_text_at_once(self):
        # 28 Dec 2026: each new drawing showed NQ without its decimals until the next second's tick
        js = SRC + """const data = {}, ckView = null, ckHm = null, ckRpLv = null, curW = () => null, emWindow = () => "", pickP = () => null, ckPhase = () => ({}), flipName = () => "", ckNowPx = ckLive, lwOf = () => null;
          let market = "NQ"; """ + piece("function ckState(") + piece("function levelShares(") + """
          const say = (way, k) => { livePx = {NQ: {price: 28143.25, t: 1, way, k}}; livePxT = Date.now(); return [ckPxTxt("NQ", ckState()), ckPxTxt("NQ", ckLive("NQ"))]; };
          """ + next(l for l in JS.splitlines() if l.startswith("const num = ")) + """
          console.log(JSON.stringify([say("feed", 1), say("bars", 40)]));"""
        got = json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(got, [["28,143.25"] * 2, ["28,143"] * 2])

    def test_it_is_asked_every_second_one_question_at_a_time(self):
        # the owner, 27 Dec 2026: candles by the second, at night too (until then: every 2 s, and only from 4 AM ET to the close)
        js = """let now = 1e12, asked = [], reply, page = "cockpit", market = "NQ", ckHm = null, hm = null, hmTf = "5m"; Date.now = () => now;
          const STATIC = false, data = {}, okJson = async r => r, calcNew = () => false, load = () => 0, fetchFresh = url => { asked.push(url); return reply(); }, lineOpen = () => 0;
          let line = false; const lineOn = () => line;
          """ + "\n".join([*[next(l for l in CK.splitlines() if l.startswith(x)) for x in ("let livePx", "let liveOff", "const liveSince")], piece("function hmReach("), piece("function liveClock("), piece("async function loadLivePx(")]) + """
          const say = p => async () => ({markets: {NQ: {price: p}, ES: {price: null}}}), n = [];
          const ask = async s => { now = 1e12 + s * 1000; const p = loadLivePx(); n.push(asked.length); return p; };
          (async () => {
            reply = say(28100); await ask(0); ckHm = {_key: "NQ", tf: "1m", candles: [[540], [600]], last: [642, 28100]}; await ask(1);
            let done; reply = () => new Promise(r => done = r); const slow = ask(2); await ask(3); await ask(4); done({markets: {NQ: {price: 28101}}}); await slow;
            reply = say(null); await ask(5); await ask(14); reply = async () => { throw 1; }; await ask(15); await ask(44); reply = say(28102);
            page = "heatmap"; hm = {_key: "NQ5m", tf: "5m", candles: [[300]], last: [402, 28100]}; await ask(45);
            line = true; await ask(46);                      // the open line speaks: nothing is asked
            console.log(JSON.stringify({n, asked, price: livePx.NQ.price}));
          })();"""
        got = json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)
        #                              0, 1, 2; 3 and 4 while 2 waits; 5: no price; 14 too soon, 15 fails; 44 too soon, 45
        self.assertEqual(got["n"], [1, 2, 3, 3, 3, 4, 4, 5, 5, 6, 6])
        since = [int(u.split("?since=")[1]) for u in got["asked"]]
        self.assertEqual(since, [10 ** 9 - 1200, 359, 359, 359, 359, 119])     # the minutes after the one of the last free trade, and five more for the other market
        self.assertEqual(got["price"], 28102)
        self.assertIn("setInterval(() => { if(!document.hidden){ loadLivePx().then(ckTick); lwTurn(); } }, 1000);", JS)

    def test_the_running_tape_shows_the_same_price(self):
        # 27 Dec 2026: the tape ran at Yahoo's 28,117 of 10 minutes ago above a bar that said 28,121 (made-up prices here)
        src = 'const ET = {timeZone: "America/New_York"}, tmET = t => "T" + t, etTime = t => "T" + t, noChange = () => true;' + "\n".join(
            [next(l for l in JS.splitlines() if l.startswith(x)) for x in ("const num = ", "const signed = ", "const etDay = ", "const tapeEve = ", "const tapeNow = ")] + [piece("function tapeTxt(")])
        q = '{label: "NQ", symbol: "NQ=F", kind: "future", price: 28000, prev: 28200, change: -200, pct: -0.709, time: "2026-12-28T16:07:02+00:00", stale: true}'
        go = lambda x: json.loads(subprocess.run(["node"], input=SRC + src + f"console.log(JSON.stringify({x}));", capture_output=True, encoding="utf-8", check=True).stdout)
        have = self.HAVE.replace("t: Date.now() / 1000 - 1}", 't: Date.parse("2026-12-28T16:18:00Z") / 1000}')
        got = go(have.replace("AGE", "3000").replace("X)", f"(x => [x, tapeTxt(x)])(tapeNow({q})))"))
        self.assertEqual((got[0]["price"], round(got[0]["pct"], 4), got[0]["stale"]), (28143.5, round((28143.5 / 28200 - 1) * 100, 4), False))
        self.assertEqual((got[1]["px"], got[1]["chg"], got[1]["cls"]), ("$28,144", "▼ -0.20%", "dn"))
        self.assertTrue(got[1]["tip"].startswith("NQ=F · live estimate, "), got[1]["tip"])
        old = go(have.replace("AGE", "21000").replace("X)", f"tapeNow({q}))"))                       # no answer for 21 s: Yahoo's again
        self.assertEqual((old["price"], old["pct"], old["stale"]), (28000, -0.709, True))
        self.assertEqual(go(self.HAVE.replace("AGE", "0").replace("X)", 'tapeNow({label: "Gold", kind: "future", price: 3600, prev: 3646}))'))["price"], 3600)
        for age, px in ((3000, 28143.5), (21000, 28000)):                 # 6 PM ET to midnight: Yahoo measures from an older close
            x = go(have.replace("AGE", str(age)).replace("X)", f"(x => [x, tapeTxt(x)])(tapeNow({q.replace('T16', 'T23')})))"))
            self.assertEqual((x[0]["price"], x[0]["pct"], x[1]["chg"], "comes at 12:00 AM ET" in x[1]["tip"]), (px, None, "–", True))
        self.assertIn('both("ticker"); tapeTick();', CK)

    def test_a_newer_calculation_is_read_at_once_and_only_once(self):
        js = """let calcSeen = {}, livePx = {NQ: {calc_at: "2026-12-24T15:01:02.123456+00:00"}, ES: {calc_at: null}};
          const at = t => ({market: "NQ", result: {summary: {asof: t}}}), data = {workers: [at("2026-12-24T15:00:02.5+00:00"), {market: "ES", result: null}]};
          """ + piece("function calcNew(") + """
          const a = [calcNew(), calcNew()]; livePx.NQ.calc_at = "2026-12-24T15:02:02+00:00"; a.push(calcNew()); calcSeen = {};
          data.workers[0] = at("2026-12-24T15:02:02+00:00"); a.push(calcNew()); console.log(JSON.stringify(a));"""
        self.assertEqual(json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout), [True, False, True, False])
        self.assertIn("if(calcNew()) load();", JS)

    def test_estimated_candles_follow_the_last_real_one(self):
        # the free candles end about 10 minutes ago; on 24 Dec 2026 they had stopped at 11:58 PM ET
        src = piece("function hmReach(") + piece("function estBars(") + "\n" + next(l for l in CK.splitlines() if l.startswith("const ckEst ")) + "\n" + piece("function ckHole(") + """
            let market = "NQ", old = "old"; const overAge = () => old, tmET = t => String(t / 1000), esc = x => x;
            const h = {_key: "NQ", tf: "1m", candles: [[0, 1, 2, 0, 1], [60, 1, 2, 0, 1]], last: [102, 1]}, est = [60, 120, 180].map(t => [t, 5.1, 6.2, 3.9, 5.13]);"""
        have = "livePx = {NQ: {price: 5, t: 190, candles: est}}, livePxT = Date.now()"
        go = lambda x: json.loads(subprocess.run(["node"], input=SRC + src + f"console.log(JSON.stringify(({x})));", capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(go(f"{have}, ckEst(h)"), [[120, 5, 6.25, 4, 5.25, 0], [180, 5, 6.25, 4, 5.25, 0]])     # on whole ticks; the minute of the last free trade is there
        self.assertEqual([c[0] for c in go(f"{have}, ckEst({{...h, last: null}})")], [120, 180])
        self.assertEqual([c[0] for c in go(f"{have}, ckEst({{...h, last: [130, 1]}})")], [120, 180])       # its bar has not come yet: that minute is estimated
        self.assertEqual(go(f"{have}, ckEst({{...h, candles: []}})"), [])
        self.assertEqual(go(f"{have}, livePxT -= 21000, ckEst(h)"), [])                       # the app stopped answering
        self.assertEqual([len(go(f"{have}, ckReplay = {t}, ckEst(h)")) for t in (179, 180, 240)], [0, 1, 2])  # closed by then
        self.assertEqual(go(f"{have}, ckEst({{...h, _key: 'ES'}})"), [])
        self.assertEqual(go("ckEst(h)"), [])
        self.assertEqual(go("ckHole(h.candles, est.slice(1))"), "")
        self.assertEqual(go("ckHole(h.candles, [[600, 5, 6, 4, 5]])"), ", but no candles from 120 to 600 ET")
        self.assertEqual(go("ckHole(h.candles, [])"), ", but no candles after 120 ET")
        self.assertEqual(go("(old = '', ckHole(h.candles, []))"), "")                          # within the free candles' own delay

    def test_the_heatmaps_open_bar_goes_on_in_the_estimated_minutes(self):
        src = piece("function hmReach(") + piece("function estBars(") + """
            let market = "NQ";      // free 5-minute bars, the last from 600 with the prices to 840, where the last trade says; estimated minutes from there on
            const h = {tf: "5m", candles: [[300, 1, 2, 0, 1], [600, 10, 14, 9, 11]], last: [790, 12]}, est = [[780, 0, 99, 0, 0], [840, 12, 15, 11, 13], [900, 13, 16, 13, 14], [960, 14, 14, 8, 9]], own = est.map((c, i) => [...c, i !== 3]);"""
        have = "livePx = {NQ: {price: 5, t: 190, candles: est}}, livePxT = Date.now()"
        go = lambda x: json.loads(subprocess.run(["node"], input=SRC + src + f"console.log(JSON.stringify(({x})));", capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(go(f"{have}, estBars(h)"), [[600, 10, 15, 9, 13, 0], [900, 13, 16, 8, 9, 0]])
        self.assertEqual(go(f"{have}, estBars({{...h, last: null}})"), [[900, 13, 16, 8, 9, 0]])               # a free bar that is over stays as it is
        self.assertEqual(go(f"{have}, estBars({{tf: '15m', candles: [[0, 1, 14, 0, 11]], last: [790, 12]}})"), [[0, 1, 15, 0, 13, 0], [900, 13, 16, 8, 9, 0]])
        self.assertEqual([c[5] for c in go(f"{have.replace('candles: est', 'candles: own')}, estBars(h)")], [1, 0])          # real only when every minute of it is: 960 is estimated
        self.assertEqual(go(f"{have}, livePxT -= 21000, estBars(h)"), [])
        self.assertEqual(go(f"{have.replace('NQ', 'ES')}, [estBars(h), estBars(h, 'ES').length]"), [[], 2])      # each market's own (Tandem)
        self.assertEqual(go("estBars(h)"), [])
        self.assertEqual(go("livePx = {NQ: {price: null}}, livePxT = Date.now(), estBars(h)"), [])

    def test_the_newest_free_price_carries_its_own_time(self):
        # a bar's close is of its end; while the bars have stopped (24 Dec 2026) the last trade is newer
        go = lambda last: json.loads(subprocess.run(["node"], input=piece("const ckBar = ", "}); };") + f"""
            const b = ckBar({{_key: "NQ", candles: [[60, 1, 2, 0, 1.5]], last: {last}}}, "NQ"); console.log(JSON.stringify([b.price, b.t]));""",
                                                     capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual([go(x) for x in ("null", "[102, 1.25]", "[700, 9]")], [[1.5, 120000], [1.5, 120000], [9, 700000]])

    def test_the_readers_zoom_stays_on_the_same_times(self):
        keep = lambda r, was, now: json.loads(subprocess.run(["node"], input=piece("function hmKeep(") + f"console.log(JSON.stringify(hmKeep({json.dumps(r)}, {was}, {now})))",
                                                             capture_output=True, encoding="utf-8", check=True).stdout)
        was, now = "[...Array(100).keys()].map(i => i * 60)", "[...Array(82).keys()].map(i => (i + 20) * 60)"       # 20 old bars cut, 2 new ones
        self.assertEqual(keep({"from": 60.5, "to": 110}, was, now), {"from": 42.5, "to": 92})            # it reached the last bar: it follows
        self.assertEqual(keep({"from": 30, "to": 50}, was, now), {"from": 10, "to": 30})                 # the same times
        self.assertIsNone(keep({"from": 30, "to": 50}, was, "[1]"))
        self.assertIsNone(keep(None, was, now))
        self.assertIn("est: ckEst, key: () => market});", JS)       # without its key every redraw of the Cockpit lost the zoom

    def test_an_estimate_shows_no_false_decimals(self):
        num = "globalThis.num = (x, d) => x.toFixed(d), "
        self.assertEqual(run(f'({num}[ckPxTxt("NQ", {{price: 28143.62, live: true}}), ckPxTxt("ES", {{price: 7393.47, live: true}}), ckPxTxt("NQ", {{price: 28143.5}})])'),
                         ["28144", "7393.47", "28143.50"])                  # NQ within a point, ES within a tick: half the time

    def test_the_rest_is_drawn_again_only_when_the_price_changes_side(self):
        k = lambda p: f'ckSide({{price: {p}, zg: 5980.5, sigma: 100, lv: {{CW: 6050, PW: 5920}}, M: {{extras: {{expected_move: {{anchor_fut: 5990}}}}}}}})'
        got = run(f"[{k(5990)}, {k(6020)}, {k(5970)}, {k(6055)}, {k(6049.5)}, {k(6095)}]")
        self.assertEqual((got[0], got[4]), (got[1], got[1]))                      # nothing passed, at a level or not: only the price's text changes
        self.assertEqual(len({got[1], got[2], got[3], got[5]}), 4)                # under zero gamma, over CW, over the range

    def test_the_page_uses_it_everywhere_the_price_is_read_and_never_in_a_replay(self):
        self.assertIn("(ckReplay == null ? ckNowPx(market, r) : ckThen(H, market))", CK)
        self.assertEqual(JS.count("ckNewest(["), 1)                              # one choice, in ckNowPx: 24 Dec 2026, the bar on
        for user in ("const q = ckNowPx(w.market, w.result);", "price: w => ckNowPx(w.market, w.result)", "const q = ckNowPx(m, r)"):
            self.assertIn(user, JS)                                              # top was some points from the Cockpit
        self.assertIn('if(page !== "cockpit" || ckReplay != null) return;', CK)
        self.assertIn('${q ? ckPxTxt(w.market, q) : num(ref)}', JS)             # and in the bar on top of every page


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NewestPrice(unittest.TestCase):
    # 23 Dec 2026, 9:40 AM ET, ES: the levels' own price was above zero gamma (positive gamma); the Cockpit measured from
    # the 9:31 candle and read a price below it (made-up prices)
    R = ('{mapped: {futures_equiv_of_ref: 7400.25}, summary: {ref_time: "2026-12-23T14:40:03+00:00", '
         'options_source: "SPX", market: "ES"}}')
    CANDLE = '{price: 7380.5, t: Date.parse("2026-12-23T14:31:34Z"), src: "candle"}'

    def test_in_the_session_the_levels_own_price_is_the_newest(self):
        got = run(f'ckNewest([{self.CANDLE}, null, ckPassPrice({self.R}, "rth")])')
        self.assertEqual((got["price"], got["src"], got["pass"]), (7400.25, "SPX in ES prices", True))

    def test_a_newer_candle_or_quote_wins(self):
        late = '{price: 7401, t: Date.parse("2026-12-23T14:41:00Z"), src: "quote"}'
        self.assertEqual(run(f'ckNewest([{self.CANDLE}, {late}, ckPassPrice({self.R}, "rth")])')["price"], 7401)

    def test_outside_the_session_the_index_price_is_never_used(self):
        for phase in ("pre", "post", "closed", "unknown"):          # its stamp runs on after the bell, its price does not
            self.assertEqual(run(f'ckNewest([{self.CANDLE}, ckPassPrice({self.R}, "{phase}")])')["price"], 7380.5)

    def test_a_price_without_a_stamp_is_as_old_as_its_live_quotes(self):
        # NDX: Tradier derives it and gives no time; the levels read it from NDXP's live quotes
        r = ('{mapped: {futures_equiv_of_ref: 27900.25}, summary: {ref_time: null, asof: "2026-12-23T14:41:55+00:00", '
             'options_source: "NDX", market: "NQ", forward: {options_live: LIVE}}}')
        self.assertEqual(run(f'ckNewest([{self.CANDLE}, ckPassPrice({r.replace("LIVE", "true")}, "rth")])')["price"], 27900.25)
        self.assertEqual(run(f'ckNewest([{self.CANDLE}, ckPassPrice({r.replace("LIVE", "false")}, "rth")])')["price"], 7380.5)

    def test_mission_control_without_a_dated_price_stays_in_futures_prices(self):
        # the index price measured against levels in futures prices would be off by the whole basis (about 290 NQ points)
        js = page_js()
        body = js[js.index("function ckMission("):]
        self.assertIn("px = q ? q.price : M.futures_equiv_of_ref ?? M.ref_price;", body[:body.index("\n}")])

    def test_nothing_on_hand_and_no_mapping(self):
        self.assertIsNone(run('ckNewest([null, undefined, {price: null, t: 5}, {price: 3, t: NaN}])'))
        self.assertIsNone(run('ckNewest([ckPassPrice({mapped: null, summary: {ref_time: "2026-12-23T14:40:03Z"}}, "rth")])'))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class RegimeLine(unittest.TestCase):
    CANDLES = [[1000, 0, 0, 0, 100.0], [1060, 0, 0, 0, 110.0], [1120, 0, 0, 0, 90.0], [5000, 0, 0, 0, 95.0]]

    def line(self, cols, frm=0, to=10 ** 9, sigma=10.0, factor=1.0, offset=0.0):
        return run(f"ckRegimeLine({json.dumps(self.CANDLES)}, {json.dumps(cols)}, {factor}, {offset}, {sigma}, 60, {frm}, {to})")

    def test_the_formula(self):
        # a snapshot at 1125 sees the candle that closed at 1120 (opened 1060, close 110), not the one still open
        self.assertEqual(self.line([{"t": 1125, "zg": 100.0}]), [[1125, 1.0]])
        # in futures: zg x factor + offset
        self.assertEqual(self.line([{"t": 1125, "zg": 50.0}], factor=2.0, offset=-5.0), [[1125, (110 - 95) / 10]])

    def test_a_crossing_is_price_on_the_other_side(self):
        """30 Dec 2026: a touch to the tick counted as two crossings, and the next session's zero gamma at the close as one."""
        js = piece("const ckCrossings = ", ";\n")
        at = lambda vs, close="null": json.loads(subprocess.run(["node"], input=f"{js}\nconsole.log(JSON.stringify(ckCrossings({json.dumps([[i, v] for i, v in enumerate(vs)])}, {close}).map(x => x[0])));",
                                                                capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(at([1, 1, -1, -1, 1]), [2, 4])
        self.assertEqual(at([1, 0, 1, 0, 0, -1, 0]), [5])                     # on it and back, on it and through
        self.assertEqual(at([0, 0, 1, -1]), [3])                              # no side yet
        self.assertEqual(at([-1, -1, 1, 1, -1], 2), [4])                      # the close at 2: other levels, then a crossing of these
        self.assertEqual(at([-1, 0, 0, 1], 2), [])
        self.assertEqual((at([]), at([1, -1], 5), at([1, -1], "undefined")), ([], [1], [1]))

    def test_no_look_ahead_and_no_stale_candle(self):
        self.assertEqual(self.line([{"t": 1059, "zg": 100.0}]), [])           # no candle has closed yet
        self.assertEqual(self.line([{"t": 3000, "zg": 100.0}]), [])           # the last close is 1,820 s old
        # candles come about 10 minutes late: a snapshot made meanwhile waits for its own instead of taking an old one
        self.assertEqual(len(self.line([{"t": 1180 + 180, "zg": 100.0}])), 1)
        self.assertEqual(self.line([{"t": 1180 + 181, "zg": 100.0}]), [])
        self.assertEqual(self.line([{"t": 1125, "zg": None}]), [])
        self.assertEqual(self.line([{"t": 1125, "zg": 100.0}], frm=2000), [])
        self.assertEqual(self.line([{"t": 1125, "zg": 100.0}], sigma=0), [])

    def test_columns_in_any_order(self):
        got = self.line([{"t": 1185, "zg": 100.0}, {"t": 1125, "zg": 100.0}])
        self.assertEqual(got, [[1125, 1.0], [1185, -1.0]])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Ladder(unittest.TestCase):
    def test_states(self):
        k = {"lv": {"CW": 1300, "C1": 1110, "ZG": 1010, "P1": 960, "PW": 960, "P2": 700}, "shares": {"C1": 30, "P1": 12}, "price": 1000, "sigma": 100, "flip": "Flip"}
        rows = run(f'ckRows({json.dumps(k)}, {{"C1": {{"broke": 45}}}}, 1e12)')
        by = {r["name"]: r for r in rows}
        self.assertEqual([r["name"] for r in rows], ["CW", "C1", "ZG", "P1 · PW", "P2"])     # merged, high to low
        self.assertEqual(by["ZG"]["state"], "")                                             # 0.1 sigma: only the price stands out (28 Dec 2026)
        self.assertEqual(by["P1 · PW"]["state"], "")                                         # 0.4 sigma
        self.assertEqual(by["P2"]["state"], "dim")                                           # 3 sigma
        self.assertEqual(by["CW"]["state"], "dim")
        self.assertEqual((by["C1"]["state"], by["C1"]["over"]), ("broken", 1e12 + 45 * 60000))
        self.assertAlmostEqual(by["P1 · PW"]["sig"], -0.4)
        self.assertEqual(by["P1 · PW"]["pts"], -40)

    def test_edges(self):
        rows = lambda price, **lv: {r["name"]: r for r in run(f'ckRows({json.dumps({"lv": lv, "shares": {}, "price": price, "sigma": 100, "flip": "Flip"})})')}
        by = rows(1000, CW=1200, C1=1200.5, PW=700)
        self.assertEqual(by["CW"]["state"], "")                                              # exactly 2 sigma: not dim
        self.assertEqual(by["C1"]["state"], "dim")
        self.assertEqual(rows(None, CW=1000)["CW"]["state"], "")                             # no price: no state

    def test_small_type_is_for_what_weighs_little(self):
        k = {"lv": {"CW": 1300, "C1": 1100, "C2": 1050, "C3": 1020, "P1": 980, "P3": 950, "ZG": 900}, "shares": {"C1": 30, "C2": 9.9, "C3": 10, "P1": 3}, "price": 1000, "sigma": 100, "flip": "Flip"}
        self.assertEqual({r["name"]: r["weak"] for r in run(f"ckRows({json.dumps(k)})")}, {"CW": False, "C1": False, "C2": True, "C3": False, "P1": True, "P3": True, "ZG": False})


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Touches(unittest.TestCase):
    def test_same_as_the_track_record(self):
        rnd = random.Random(20261209)
        checked = 0
        for day in range(60):
            em, o, n = 100.0, 1000.0, 390
            bars, p = [], o
            for m in range(n):
                hi, lo = p + rnd.uniform(0, 6), p - rnd.uniform(0, 6)
                p = rnd.uniform(lo, hi)
                bars.append([m, round(hi, 2), round(lo, 2), round(p, 2)])
            bars[0][1] = max(bars[0][1], o); bars[0][2] = min(bars[0][2], o)
            levels = [[f"L{i}", round(o + rnd.uniform(-60, 60), 2)] for i in range(6)]
            js = run(f"ckTouches({json.dumps(bars)}, {o}, {json.dumps(levels)}, {em}, {n})")
            rec = {"ratio": 1.0, "em": em, "index_open": o, "bars": bars, "close_min": n}
            for name, L in levels:
                py = reactions.react(rec, L)
                got = js.get(name)
                if py is None or not py["touched"]:
                    self.assertIsNone(got, (day, name))
                    continue
                self.assertEqual(got["minute"], py["minute"], (day, name))
                want = py["out"].get(15)
                self.assertEqual(got["out"], want, (day, name))
                self.assertEqual(got["broke"], py["minute"] + 15 if want == "break" else None)
                checked += 1
        self.assertGreater(checked, 100)

    def test_pending_until_the_horizon_has_a_bar(self):
        bars = [[0, 1001, 999, 1000], [1, 1012, 1000, 1011]]
        got = run(f"ckTouches({json.dumps(bars)}, 1000, [[\"C1\", 1010]], 100, 390)")
        self.assertEqual(got["C1"], {"minute": 1, "side": 1, "out": "pending", "broke": None})

    def both(self, bars, level):
        """(minute, out) of the first touch by the page's rule and by the record's; the open is at 1,000 and one move is 100 points."""
        js = run(f"ckTouches({json.dumps(bars)}, 1000, [['C1', {level}]], 100, 390)").get("C1")
        py = reactions.react({"ratio": 1.0, "em": 100.0, "index_open": 1000.0, "bars": bars, "close_min": 390}, level)
        return js and (js["minute"], js["out"]), (py["minute"], py["out"].get(15)) if py and py["touched"] else None

    def test_a_touch_exactly_at_the_tolerance(self):
        day = lambda high, low: [[m, high if m == 5 else 1000, low if m == 5 else 1000, 1000] for m in range(390)]
        self.assertEqual(self.both(day(1009, 1000), 1010), ((5, "bounce"),) * 2)               # 1% of the move is 1 point
        self.assertEqual(self.both(day(1008.99, 1000), 1010), (None, None))
        self.assertEqual(self.both(day(1000, 991), 990), ((5, "bounce"),) * 2)
        self.assertEqual(self.both(day(1000, 991.01), 990), (None, None))
        self.assertEqual(self.both(day(1009, 991), 1001), (None, None))                        # a level that close to the open has no side

    def test_a_touch_too_late_for_15_minutes_is_not_judged(self):
        day = lambda at: [[m, 1010 if m == at else 1000, 1000, 1000] for m in range(390)]
        self.assertEqual(self.both(day(374), 1010), ((374, "bounce"),) * 2)
        self.assertEqual(self.both(day(375), 1010), ((375, None),) * 2)                        # its 15 minutes would end at the close
        self.assertIsNone(run(f"ckTouches({json.dumps(day(375))}, 1000, [['C1', 1010]], 100, 390)")["C1"]["broke"])

    def test_a_missing_minute_takes_the_close_before_it(self):
        # touched in minute 5, past the level in 19, back under it from 21 on: minute 20, which decides, was never saved
        bars = [[m, 1010, 1000, 1030 if m == 19 else 1000] for m in range(5, 390) if m != 20]
        self.assertEqual(self.both([[0, 1000, 1000, 1000], *bars], 1010), ((5, "break"),) * 2)
        self.assertEqual(self.both([[0, 1000, 1000, 1000], *bars[:15], [20, 1010, 1000, 1000], *bars[15:]], 1010), ((5, "bounce"),) * 2)


def room(expr):
    js = chr(10).join([SRC, piece("function ckRoom("), piece("function ckPlace("), "const lv = (xs, price, sigma) => ckRows({lv: Object.fromEntries(xs), shares: {}, price, sigma, flip: '0DTE flip'});",
                       "console.log(JSON.stringify(" + expr + "));"])
    return json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class RoomToTheNextLevel(unittest.TestCase):
    """The strip under the banner (owner, 24 Dec 2026: a trader could tell nothing from the two charts it replaced)."""
    LV = '[["CW", 20220], ["C1", 20220], ["C2", 20040], ["ZG", 19300], ["P1", 19760], ["P2", 19970], ["PW", 19900]]'

    def names(self, xs):
        return [x["name"] for x in xs]

    def test_the_next_levels_each_way_nearest_first(self):
        r = room(f"ckRoom(lv({self.LV}, 20100, 300), 20100, 300, [19700, 20300], [19920, 20190])")
        self.assertEqual(self.names(r["up"]), ["C1 · CW"])
        self.assertEqual(self.names(r["dn"]), ["C2", "P2", "PW", "P1", "ZG"])
        self.assertEqual([r["up"][0]["pts"], r["dn"][0]["pts"], r["at"]], [120, -60, []])
        self.assertLess(r["lo"], 19700)                               # the whole expected range is on the map
        self.assertGreater(r["hi"], 20300)
        self.assertEqual(self.names(r["marks"]), ["P1", "PW", "P2", "C2", "C1 · CW"])      # zero gamma is off it, not drawn at its edge

    def test_a_price_at_a_level_names_the_one_after_it(self):
        r = room(f"ckRoom(lv({self.LV}, 20042.75, 300), 20042.75, 300, null, null)")     # 2.75 points: under 1% of 300
        self.assertEqual((self.names(r["at"]), r["dn"][0]["name"], r["up"][0]["name"]), (["C2"], "P2", "C1 · CW"))
        r = room(f"ckRoom(lv({self.LV}, 20043.25, 300), 20043.25, 300, null, null)")     # 3.25 points: past it
        self.assertEqual((r["at"], r["dn"][0]["name"]), ([], "C2"))

    def test_a_far_level_does_not_squeeze_the_map(self):
        r = room("ckRoom(lv([['PW', 27000]], 28000, 200), 28000, 200, null, null)")          # 5 moves away
        self.assertEqual((r["dn"][0]["pts"], r["marks"], r["up"]), (-1000, [], []))
        self.assertGreater(r["lo"], 27700)

    def test_what_traded_outside_the_range_is_on_the_map(self):
        r = room("ckRoom([], 100, 10, [95, 115], [80, 101])")
        self.assertLess(r["lo"], 80)

    def test_names_never_overlap_each_other_or_the_price(self):
        rnd, cases = random.Random(5), []
        for _ in range(400):
            ps = sorted(rnd.uniform(0, 100) for _ in range(rnd.randint(1, 9)))
            cases.append([[{"name": f"L{i}", "p": p} for i, p in enumerate(ps)], rnd.choice([300, 640, 1150]), rnd.uniform(0, 100)])
        got = room(f"{json.dumps(cases)}.map(([m, W, px]) => ckPlace(m, 0, 100, W, r => 30 + 10 * r.name.length, px / 100 * W))")
        for (marks, W, px), out in zip(cases, got):
            self.assertEqual(sorted(m["name"] for o in out for m in o["rows"]), sorted(m["name"] for m in marks))     # none lost
            for row in (0, 1):
                box = [(o["x"], (30 + 10 * len(" · ".join(m["name"] for m in o["rows"]))) / 2) for o in out if o["row"] == row]
                self.assertTrue(all(b - bw >= a + aw - 1e-6 for (a, aw), (b, bw) in zip(box, box[1:])), (marks, W, box))
                self.assertTrue(all(x - w >= -1e-6 for x, w in box))
                if W > 300:                                                                    # nine names cannot fit 300 px in two rows
                    self.assertTrue(all(x + w <= W + 1e-6 for x, w in box), (marks, W, box))
            alone = [o for o in out if o["row"] == 0 and len(o["rows"]) == 1]
            self.assertTrue(all(abs(o["x"] - px / 100 * W) >= 25 - 1e-6 for o in alone), (marks, W, px, out))

    def test_the_banner_says_when_the_session_closes_early(self):
        # 24 Dec 2026 closed at 1:00 PM ET: Levels said so, the start page did not
        js = chr(10).join([
            "const ET = {timeZone: 'America/New_York'}, etDay = d => d.toLocaleDateString('en-CA', ET), oldDay = () => null;",
            "const sessionPhase = () => ({phase: 'before the open', session: {open: '2026-12-24T14:30:00Z', close: '2026-12-24T18:00:00Z', early: EARLY}});",
            piece("const tmET = ms =>"), piece("function ckPhase("),
            "console.log(JSON.stringify(ckPhase(Date.now(), {}, null).early));"])
        for early, want in ((True, "1:00 PM"), (False, None)):
            out = subprocess.run(["node"], input=js.replace("EARLY", json.dumps(early)), capture_output=True, encoding="utf-8", check=True).stdout
            got = json.loads(out)
            self.assertTrue(got is None if want is None else got.endswith(want), got)
        self.assertIn('ph.early && ph.key !== "post"', CK)

    def test_no_distance_to_a_level_is_shown(self):
        # owner, 24 Dec 2026: "i dont ever really give a shit about the stats of how close the levels are since they arent
        # live": the price is delayed. The banner, the ladder and mission control name levels by price
        shown = "".join(JS[JS.index(a):JS.index(a) + n] for a, n in (("function ckMission(", 2600), ("function ckRoomHtml(", 3600)))
        shown += JS[JS.index("function ckRender("):JS.index('$("ckLadSub").classList')]
        self.assertNotRegex(shown, r"ckSg\([a-z.]*(pts|sig)\b|points away|\} pts")
        self.assertNotIn("ck-ring", JS)
        self.assertIn('${m.t ? ` · ${tmET(m.t)}` : ""}', JS)                                        # the map's price says when it is from

    def test_the_next_level_is_one_that_the_charts_draw(self):
        """26 Dec 2026: "NEXT LEVEL ABOVE CW, then none" with C3, C6 and C4 between the price and the call wall: the tiles knew C1, C2, P1
        and P2 alone. 28 Dec 2026: "then P7, thin", which no chart draws. A past time has the levels that were saved for it."""
        r = lambda *xs: [{"price": abs(p), "value": .3 if p < 0 else 9} for p in xs]             # a minus: next to nothing behind it
        k = {"lv": {"CW": 1300, "C1": 1000, "C2": 1040, "ZG": 900, "flip": 950, "Ab1": 1000, "P1": 940, "P2": 980, "PW": 930}, "flip": "Flip",
             "M": {"extras": {"nearest": {"ranked": {"call": r(1000, 1040, 1150, -1120), "put": r(940, 980, 1090, -1095), "abs": r(1000, 1040, 1175)}}}}}
        got = run(f"(globalThis.num = String, k => [ckRanks(k.M), {{}}].map(more => {{ const L = ckRows({{lv: {{...k.lv, ...more}}, shares: {{}}, price: 1100, sigma: 100, flip: k.flip}}); const n = r => [r.p, r.names]; "
                  f"return [L.filter(x => x.pts > 0).reverse().map(n), L.filter(x => x.pts < 0).map(n)]; }}))({json.dumps(k)})")
        up, down = got[0]
        self.assertEqual(up, [[1150, ["C3"]], [1300, ["CW"]]])
        self.assertEqual(down[:3], [[1090, ["P3"]], [1040, ["C2"]], [1000, ["C1"]]])      # Ab1 there has no name of its own
        self.assertEqual([x[0] for x in run(f"(globalThis.num = String, rankedLevels({json.dumps(k['M'])}))")], ["C1", "C2", "C3", "P1", "P2", "P3", "Ab1"])      # Levels near price and the plan
        self.assertEqual(got[1][0], [[1300, ["CW"]]])

    def test_the_level_watch_says_which_level_price_went_through(self):
        """Where it answers (watch.js) its visits decide, the newest at that price, and no longer the open's first touches (made-up prices)."""
        k = {"lv": {"C1": 21100, "P1": 20900}, "shares": {"C1": 30, "P1": 12}, "price": 21000, "sigma": 200, "flip": "Flip",
             "tests": [{"price": 21101, "ended": "through", "end": 1000}, {"price": 20900, "ended": "through", "end": 1000}, {"price": 20901, "ended": "turned", "end": 2000}]}
        by = {r["name"]: r for r in run(f'ckRows({json.dumps(k)}, {{"P1": {{"broke": 9}}}}, 1e12)')}
        self.assertEqual([(by[n]["state"], by[n]["over"]) for n in ("C1", "P1")], [("broken", 1000 * 1000), ("", None)])

    def test_a_row_that_moved_to_its_strike_keeps_the_visits_to_its_first_level(self):
        """29 Dec 2026: the row stands at C2's strike, the visit was counted at zero gamma's own price (made-up prices)."""
        k = {"lv": {"C1": 21100, "ZG": 21005, "C2": 21000}, "shares": {"C1": 30, "C2": 12}, "price": 21030, "sigma": 200, "flip": "Flip", "tests": [{"price": 21005, "ended": "through", "end": 1000}]}
        row = next(r for r in run(f"ckRows({json.dumps(k)}, {{}}, 0)") if "C2" in r["names"])
        self.assertEqual((row["p"], row["names"], row["state"], row["over"]), (21000, ["ZG", "C2"], "broken", 1000 * 1000))
        # the newest visit counts, whichever of the two prices it was at (21,006: too far from 21,000 to be the same place)
        k["lv"]["ZG"] = 21006
        for tests, want in (([(21000, "turned", 1), (21006, "through", 9)], ("broken", 9000)), ([(21000, "through", 1), (21006, "turned", 9)], ("", None))):
            k["tests"] = [{"price": p, "ended": e, "end": t} for p, e, t in tests]
            row = next(r for r in run(f"ckRows({json.dumps(k)}, {{}}, 0)") if "C2" in r["names"])
            self.assertEqual((row["state"], row["over"]), want)

    def test_the_heaviest_line_is_one_row(self):
        """Of all expiries, so without a share of the first one's; at a level's own price it is that level's row (made-up prices)."""
        rows = lambda heavy: run(f"ckWeight({{C1: 21100, P1: 20900, heavy: {heavy}}}, {{C1: 30, P1: 12}}, 21000, 'Flip')")
        own, joined = rows(21050), rows(21103)
        self.assertEqual([(r["names"], r["share"], r.get("heavy")) for r in own], [(["C1"], 30, None), (["Heaviest line"], None, True), (["P1"], 12, None)])
        self.assertEqual((own[1]["says"], own[1]["css"], own[1].get("line")), (["Heaviest line", "Heaviest"], "--ink2", None))
        self.assertEqual([(r["names"], r["p"], r["share"], r.get("heavy")) for r in joined], [(["C1"], 21100, 30, True), (["P1"], 20900, 12, None)])

    def test_the_timeline_says_whose_session_it_is(self):
        """26 Dec 2026, a Saturday: Thursday's price with no day, and "0 first touches · 0 level moves" that nobody had counted."""
        js = chr(10).join(["const ET = {timeZone: 'America/New_York'}, chgPair = () => '', whyShort = () => '', flipName = () => '0DTE flip', CK_TALL = {};",
                           "const esc = x => String(x ?? ''), num = x => String(Math.round(x)), tmET = t => new Date(t).toISOString().slice(11, 16), ckReplay = null, noCal = () => false; let wide = 1600; const $ = () => ({clientWidth: wide});",
                           piece("const ckTlW = ", "|| 1600;"), piece("const ckHr = ", ";\n"), piece("function ckShape("), piece("const ckCrossings = ", ";\n"), piece("function ckRibbon("), """
const from = Date.parse("2026-12-24T14:30:00Z") / 1000, to = from + 12600, bars = [...Array(210).keys()].map(i => [from + i * 60, 100, 101 + i % 7, 99, 100]);
const day = {bars, open: [["C1", 100]], close: "2026-12-24T18:00:00Z", moves: [], name: "Thu, Dec 24"}, line = [[from + 60, 0.5], [from + 120, 0.6]];
const say = d => ckRibbon(from, to, to, [], {}, "2026-12-24T14:30:00Z", line, false, {...day, ...d});
console.log(JSON.stringify([say({over: true, noTc: "first touches: Alpha Ledger, Past levels"}), say({}),
  ckRibbon(from, to, to, [{time: "2026-12-24T15:00:00Z", title: "CPI"}], {}, "2026-12-24T14:30:00Z", [[from, 0.5], [from + 60, -0.5], [from + 120, 0.5]], false, day),
  ...[1600, 640].map(w => { wide = w; return ckRibbon(from - 54000, to, to, [], {}, "2026-12-24T14:30:00Z", line, false, day).match(/ck-hrs.*?<\\/div>/)[0].replace(/<[^>]+>/g, " "); })]));"""])
        over, live, some, *hours = json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertRegex(some, "1 high-impact release · 2 zero-gamma crossings · no first touch or level move<")
        self.assertIn("<b>Thu, Dec 24</b>", over)
        self.assertIn("listed for the current session only", over)
        self.assertIn("first touches: Alpha Ledger, Past levels", over)
        self.assertNotRegex(over, "no [^<]*(first touch|level move)")
        self.assertIn("no high-impact release, first touch, zero-gamma crossing or level move<", live)                # counted, and none
        self.assertNotIn("current session only", live)
        self.assertEqual([[h in x for h in (" 7 AM ", " 11 AM ", "open")] for x in hours], [[True, True, True], [True, False, True]], hours)      # 29 Dec 2026, at 900 px: "8 AM" lay under the open's words

    def test_wired_in(self):
        self.assertIn("${ckRoomHtml(every, k, line, from, wait)}`;", CK)
        self.assertIn('a ? "then none" : "&nbsp;"}</span></div>`; };', JS)      # one level on that side: its price stood lower than the other side's
        self.assertIn("\n  ckRoomFill();\n", CK)
        self.assertIn("ckWeights = rows.map(", CK)             # and the chart draws the ladder's own rows
        for gone in ("ckLineSvg", "function ckStrip("):
            self.assertNotIn(gone, JS)


def run2(expr):
    # the PR 2 helpers need num / money; plain stand-ins (their formatting is tested elsewhere)
    head = "const num=(x,d)=>Number(x).toFixed(d);const money=x=>String(x);"
    js = chr(10).join([head, piece("function ckAt("), piece("const futPx = ", ";\n"), piece("const colMap = ", ";\n"), piece("function colFut("), piece("function ckSavedLevels("), piece("function ckGauges("),
                     "console.log(JSON.stringify(" + expr + "));"])
    return json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Replay(unittest.TestCase):
    def test_only_what_was_known_at_t(self):
        hm = {"candles": [[0, 1, 1, 1, 1], [60, 1, 1, 1, 1], [120, 1, 1, 1, 1]], "columns": [{"t": 50}, {"t": 120}, {"t": 121}]}
        r = run2("(h=>{const v=ckAt(h,120);return [v.candles.map(c=>c[0]),v.columns.map(c=>c.t),h.candles.length]})(" + json.dumps(hm) + ")")
        self.assertEqual(r, [[0, 60], [50, 120], 3])                  # the 120 candle closes at 180; the source is untouched

    def test_saved_levels_in_futures(self):
        r = run2('ckSavedLevels({zg:100,cw:110,pw:null},1.5,10)')
        self.assertEqual(r, {"ZG": 160, "CW": 175, "PW": None})
        self.assertEqual(run2("ckSavedLevels(null,1,0)"), {})


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Gauges(unittest.TestCase):
    S = {"call_total": 200.0, "put_total": -300.0, "gross": 1000.0, "net": -100.0,
         "by_dte_bucket": {"1DTE": {"abs": 250.0}, "2-7D": {"abs": 400.0}}}

    def test_values(self):
        g = run2("ckGauges(" + json.dumps(self.S) + ")")
        self.assertEqual([x["key"] for x in g], ["pc", "near", "hedge"])       # σ to zero gamma is in the banner, once
        self.assertEqual(g[0]["text"], "1.50"); self.assertAlmostEqual(g[0]["frac"], 0.75)        # |put| / call
        self.assertEqual(g[1]["text"], "25.0%"); self.assertEqual(g[1]["label"], "1DTE share")    # 250 / 1000
        self.assertAlmostEqual(g[2]["frac"], 0.1); self.assertEqual(g[2]["tone"], "neg")          # |net| / gross

    def test_missing_says_unavailable(self):
        g = run2("ckGauges({})")
        self.assertTrue(all(x["text"] == "-" and "unavailable" in x["note"] for x in g))


class Page(unittest.TestCase):
    def test_wired_in(self):
        self.assertIn('data-p="cockpit"', HTML)
        self.assertIn('id="cockpitView"', HTML)
        self.assertIn('["cockpit", "Cockpit", "CKPT"], ["settings", "Settings", "SET"], ["strategies", "Pro strategies", "PRO"], ["sandbox", "Sandbox", "SBX"]];', JS)   # last: the number keys keep their pages
        self.assertIn('{code: "COCKPIT",', JS)
        self.assertIn("cockpitView:[", JS.split("narrow:", 1)[0])
        self.assertIn("cockpitView:[", JS.split("narrow:", 1)[1])

    def test_no_advice_words(self):
        help_ = JS.split("  cockpit: {title:", 1)[1].split("\n  paste:", 1)[0]
        for text in (CK, help_):
            words = " ".join(re.findall(r'"([^"]*)"|`([^`]*)`', text) and [a + b for a, b in re.findall(r'"([^"]*)"|`([^`]*)`', text)])
            self.assertNotRegex(words.lower(), r"\b(buy|sell|should|target|will)\b")

    def test_clean_chart(self):
        # the Cockpit's chart (owner, 9 Dec 2026): no heat image, no heatmap level marks; the Heatmap tab keeps both
        self.assertIn('showLv: () => false, showVw: () => true, heat: () => false,', CK)
        self.assertIn("heat = !this.cfg.heat || this.cfg.heat();", JS)
        self.assertIn("const A = heat ? hm._atlas : null;", JS)
        self.assertNotIn("heat:", JS.split("const HMC = heatChart(", 1)[1].split(");", 1)[0])
        # by weight, as TradingView's view (owner, 28 Dec 2026): no lines of the chart library's own, no σ grid, no gamma bars
        self.assertIn("weight: () => ckWeights, tell: q => ckTell(q)", CK)
        self.assertNotIn("createPriceLine", CK)
        self.assertEqual(JS.count("new WeightRows("), 4)                         # this chart's, Telescope's, Auction's and Tandem's with the same painter

    def test_replay_resets_on_another_market(self):
        self.assertIn("if(ckHm && ckHm._key !== want) ckReplay = null;", CK)

    def test_vix_gauge_is_hosted_only(self):
        # the VIX card is the hosted site's only (owner, 8 Dec): one guarded function, called nowhere else
        fn = piece("function ckVixGauge(")
        self.assertIn('  if(!STATIC) return "";', fn)
        rest = CK.replace(fn, "")
        self.assertEqual(rest.count("ckVixGauge()"), 1)
        self.assertNotIn("vixspx", rest)

    def test_times_come_from_the_calendar(self):
        self.assertNotRegex(CK, r"9:30|09:30|16:00|4:00 PM")          # labels from data.calendar via ckPhase
        self.assertIn("sessionPhase(new Date(nowMs), cal)", CK)

    def test_unavailable_says_why(self):
        self.assertIn("Unavailable: ${esc(k.why)}.", CK)
        self.assertIn('"Chart: " + offline(e)', CK)

class ClockCard(unittest.TestCase):
    """The charm clock card: in the page, rendered from the mapped clock, its height reserved, its help written."""
    def test_card_render_height_help(self):
        root = Path(__file__).resolve().parents[1] / "dashboard"
        html = (root / "index.html").read_text(encoding="utf-8")
        js = page_js()
        self.assertIn('id="ckClk"', html)
        self.assertIn("function ckClock(c, replay)", js)
        self.assertIn("k.M && k.M.clock", js)
        self.assertIn("ns.join(\" · \")", js)            # levels on one strike share a row

        self.assertIn("  clock: {title: \"Charm clock\"", js)
        view = html[html.index('<div id="cockpitView"'):html.index("<!-- SCREENER")]
        cards = view.count('class="card ')
        import re
        for w in ("wide", "narrow"):
            seg = js[js.index(w + ": {"):]
            hs = re.search(r"cockpitView:\[([0-9,]+)\]", seg).group(1).split(",")
            self.assertEqual(len(hs), cards, w)

class RibbonDrag(unittest.TestCase):
    """The replay slider survives its own drag (owner, 11 Dec 2026: it only jumped on click)."""
    def test_slider_not_rebuilt_while_in_use(self):
        js = page_js()
        self.assertIn('if(document.activeElement !== $("ckRp")) $("ckRib").innerHTML = ckRibbon(', js)
        self.assertIn("ckDrag = true; renderCockpit(); ckDrag = false;", js)   # one light render per frame while dragging
        self.assertIn("if(!ckDrag || !h._cols) hmPrep(h, ckEst(h));\n    if(!ckDrag){ $(\"ckMsg\").hidden = true; CKC.draw(); CKC.update(); }", js)   # no chart rebuild
        self.assertIn("ckCurtainAt(ckReplay);", js)                 # the chart follows the replay with a curtain
        self.assertIn("rp.onchange = full;", js)                    # the full redraw on release
        self.assertIn('lv.classList.toggle("ck-off", ckReplay == null);', js)   # no resize at the live end
        self.assertIn('rp.onblur = e => { if(!(e.relatedTarget && e.relatedTarget.closest(".ck-tl, .ck-rib-ctl"))) renderCockpit(); };', js)    # the ribbon catches up once the slider is left, and leaves a button of its own its click

    def test_slider_stays_under_the_pointer(self):
        """Owner, 18 Dec 2026: the slider moved while dragging (cards above and below changed height)."""
        rc = piece("function renderCockpit(")
        self.assertIn("ckFreeze(ckReplay != null);", rc)                      # page and gauges keep their live heights
        self.assertIn("sc.scrollTop += d", rc)                                # the scroll follows the slider's move
        self.assertIn('ckReplay != null || ckFrozen || document.activeElement === $("ckRp") ? ckHeld()', rc)      # also as a replay ends; a real browser does it in test_browser_cards
        fz = piece("function ckFreeze(")
        self.assertIn('sc.classList.add("ck-noanchor")', fz)                  # no browser anchoring on top of it
        self.assertIn('held.forEach(e => e.style.minHeight = "")', fz)        # released back at live
        self.assertIn('v.querySelector(".ck-main")', fz)                      # the block above the slider is held too
        self.assertIn('const m = ckFrozen && $("cockpitView").querySelector(".ck-main"); if(m) m.style.minHeight = m.offsetHeight + "px";', rc)


def run_held(expr):
    js = piece("function ckRpHeld(") + "\nconst CK_RP_KEEP_MS = 600000;\nconsole.log(JSON.stringify(" + expr + "));"
    return json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class HeldLevels(unittest.TestCase):
    """While a minute's levels load, an answer already had is shown: never a snapshot saved after that minute."""
    T = 1797609600                                               # 18 Dec 2026 16:00 UTC

    def seen(self, *rows):
        return "new Map(" + json.dumps([[f"{m}|{t}", {"t": t, "market": m, "levels": {"ZG": 1}, "space": sp, "asof": a, "got": g}]
                                       for m, t, sp, a, g in rows]) + ")"

    def test_newest_saved_by_the_minute(self):
        s = self.seen(("NQ", self.T - 600, "futures", "2026-12-18T15:50:00Z", 0), ("NQ", self.T - 60, "futures", "2026-12-18T15:58:00Z", 0))
        self.assertEqual(run_held(f"ckRpHeld({s}, {self.T}, 'NQ', 1000).asof"), "2026-12-18T15:58:00Z")

    def test_never_a_later_snapshot(self):
        s = self.seen(("NQ", self.T + 600, "futures", "2026-12-18T16:05:00Z", 0))
        self.assertIsNone(run_held(f"ckRpHeld({s}, {self.T}, 'NQ', 1000)"))
        s = self.seen(("NQ", self.T + 600, "futures", "2026-12-18T15:59:00Z", 0))    # a later minute, its snapshot earlier: fine
        self.assertEqual(run_held(f"ckRpHeld({s}, {self.T}, 'NQ', 1000).asof"), "2026-12-18T15:59:00Z")

    def test_other_market_index_space_and_old_answers_are_not_used(self):
        s = self.seen(("ES", self.T, "futures", "2026-12-18T15:58:00Z", 0), ("NQ", self.T - 60, "index", "2026-12-18T15:58:00Z", 0),
                      ("NQ", self.T - 120, "futures", "2026-12-18T15:57:00Z", 0))
        self.assertIsNone(run_held(f"ckRpHeld({s}, {self.T}, 'NQ', 600001)"))     # the one NQ futures answer is too old
        self.assertEqual(run_held(f"ckRpHeld({s}, {self.T}, 'NQ', 1000).asof"), "2026-12-18T15:57:00Z")


def run_closed(expr, now_utc):
    """ckRibEnd and ckRpOld in node, with the real calendar (gexsys.component._calendar at now_utc) and age limits."""
    from datetime import datetime
    from gexsys import freshness
    from gexsys.component import _calendar
    data = {"calendar": _calendar(datetime.fromisoformat(now_utc)), "freshness": freshness.page()}
    js = "\n".join([next(l for l in JS.splitlines() if l.startswith("const dur =")), "const STATIC = false;",
                    next(l for l in JS.splitlines() if l.startswith("const STATE_WORD =")),
                    piece("function stateAt("), piece("function stateSpan("), piece("function ageLimit("),
                    piece("function overAge("), piece("function ckRibEnd("), piece("function ckRpOld("),
                    f"const data = {json.dumps(data)};", f"console.log(JSON.stringify({expr}));"])
    return json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ClosedMarket(unittest.TestCase):
    """Owner, 19 Dec 2026: the slider kept sliding with the market closed; are the replay's levels those of its time?"""
    SAT = "2026-12-19T06:00:00+00:00"                                   # Sat 1:00 AM ET: the futures shut since Fri 5 PM
    BAR = 1797631140                                                    # Fri 18 Dec 2026 4:59 PM ET, the last 1-minute bar

    def test_the_end_stops_at_the_last_bar_while_shut(self):
        now = 1797660000                                                # Sat 19 Dec 1:00 AM ET
        self.assertEqual(run_closed(f"ckRibEnd({now}, 'CLOSED', {self.BAR})", self.SAT), self.BAR + 60)      # Fri 5:00 PM
        self.assertEqual(run_closed(f"ckRibEnd({now + 86400}, 'CLOSED', {self.BAR})", self.SAT), self.BAR + 60)  # a day on: the same
        self.assertEqual(run_closed(f"ckRibEnd({now}, 'HOLIDAY', {self.BAR})", self.SAT), self.BAR + 60)
        self.assertEqual(run_closed(f"ckRibEnd({now}, 'ETH', {self.BAR})", self.SAT), now)                   # trading: now
        self.assertEqual(run_closed(f"ckRibEnd({now}, 'RTH', {self.BAR})", self.SAT), now)
        self.assertEqual(run_closed(f"ckRibEnd({now}, 'CLOSED', null)", self.SAT), now)                      # no bars: now
        self.assertEqual(run_closed(f"ckRibEnd({self.BAR + 30}, 'CLOSED', {self.BAR})", self.SAT), self.BAR + 30)  # never past now

    def test_a_replay_keeps_its_range(self):
        rc = piece("function ckRender(")
        self.assertIn("ckReplay != null && ckRpEnd != null ? ckRpEnd", rc)
        self.assertIn("stateAt(Date.now())", rc)
        self.assertNotIn("ckRibbon(fullFrom, Math.max(Date.now() / 1000", rc)

    def ms(self, iso):
        from datetime import datetime
        return int(datetime.fromisoformat(iso).timestamp() * 1000)

    def old(self, asof, t, now=SAT):
        return run_closed(f"ckRpOld({self.ms(asof)}, {self.ms(t)})", now)

    def test_a_hole_in_the_saved_levels_is_marked(self):
        # the PC asleep: nothing saved from Fri 12:31 AM to the cloud's 9:20 AM capture (ledger 18 Dec 2026)
        got = self.old("2026-12-18T00:31:00-05:00", "2026-12-18T06:00:00-05:00")
        self.assertEqual(got, "5h 29m old: over its 35-minute limit overnight")
        self.assertIn("over its 35-minute limit overnight", self.old("2026-12-17T18:00:00-05:00", "2026-12-17T22:00:00-05:00"))
        # still judged by Friday's states on Sunday afternoon (the calendar reaches 4 days back)
        self.assertIn("over its 35-minute limit overnight", self.old("2026-12-18T00:31:00-05:00", "2026-12-18T06:00:00-05:00",
                                                                     "2026-12-20T20:00:00+00:00"))

    def test_the_cloud_cadence_is_not_a_hole(self):
        self.assertEqual(self.old("2026-12-18T10:15:00-05:00", "2026-12-18T10:30:00-05:00"), "")   # 15 min: the cloud's step
        self.assertEqual(self.old("2026-12-18T09:20:00-05:00", "2026-12-18T09:35:00-05:00"), "")   # the 9:20 seal after the open
        self.assertEqual(self.old("2026-12-18T14:43:00-05:00", "2026-12-18T14:45:00-05:00"), "")
        self.assertIn("16-minute limit in the cash session", self.old("2026-12-18T10:15:00-05:00", "2026-12-18T10:40:00-05:00"))

    def test_the_ladder_says_so(self):
        rc = piece("function ckRender(")
        self.assertIn('k.rpOld + "; nothing was saved in between"', rc)
        self.assertIn('$("ckLadSub").classList.toggle("c-warn", ckReplay != null && !!k.rpOld);', rc)


if __name__ == "__main__":
    unittest.main()
