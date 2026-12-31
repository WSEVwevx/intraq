"""The page's alerts (dashboard/js/alerts.js): which events hold, run in node on fixed inputs."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()
HTML = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
BLOCK = (ROOT / "dashboard" / "js" / "alerts.js").read_text(encoding="utf-8")
FN = "function alertEvents(" + BLOCK.split("function alertEvents(", 1)[1].split("\n}", 1)[0] + "\n}"
SAY = "function alSay(" + BLOCK.split("function alSay(", 1)[1].split("\n}", 1)[0] + "\n}\n"
TOLD = "".join(re.search(rf"^const {n} .*?\n", BLOCK, re.M).group(0) for n in ("alOn", "alTold")) + SAY
SRC = """
const flipName = () => "0DTE flip";
const num = (x, d) => x.toFixed(d), tmET = t => new Date(t).toISOString().slice(11, 16), regWord = r => r;
const STATIC = false, data = null, dur = ms => Math.round(ms / 60000) + "m";
""" + "\n".join(re.search(rf"^{p}.*?^\}}\n" if p.startswith("function") else rf"^{p}.*?\n", JS, re.S | re.M).group(0)
               for p in ("function stateAt", "function stateSpan", "const STATE_WORD", "function ageLimit", "function overAge", "const DR_MIN",
                         "const drSame", "const drNear", "const drName", "const alTold", "const THIN", "const CK_ORDER", "function lvJoin", "const drRank", "function drRows", "function drLevels")) + """
const ckPhase = (now, cal, asof) => ({key: cal.key, open: cal.open, old: cal.old || ""});
""" + FN + """
const T = Date.parse("2026-12-23T16:00:00Z"), iso = m => new Date(T - m * 60000).toISOString();
const w = (o = {}) => ({market: "NQ", result: {summary: {asof: iso(o.age ?? 1), extras: {expected_move: {daily_points: 200}}},
  session: {since: "2026-12-22T23:00:00Z", open: {CW: 28300, PW: 27400, ZG: 27500, C1: 28300, P1: 27500}, levels: o.levels || {regime: "POSITIVE", CW: 28100, PW: 27600, ZG: 27700, C1: 28100, P1: 27500}, changes: o.changes || []}}});
const run = (px, o = {}, prev = {}) => alertEvents({now: T, workers: [w(o)], news: o.news || [], price: () => px == null ? null : {price: px, t: T - (o.pxAge ?? 1) * 60000, pass: true},
  freshness: {levels: {pc: {RTH: 10, ETH: 35, CLOSED: 65}}},
  calendar: {key: o.key || "rth", open: "2026-12-23T14:30:00Z", old: o.old, states: [["2026-12-20T23:00:00Z", o.state || "RTH"]]}}, prev);
"""


class Hidden(unittest.TestCase):
    def test_a_window_behind_another_one_still_looks_every_10_seconds(self):
        """A page's own timers run once a minute there (24 Dec 2026: 60 s apart, and the live price counted as too old)."""
        body = JS.split("const look = () => {", 1)[1].split("\n}", 1)[0]
        self.assertIn("if(document.hidden){ loadLivePx().then(alertsTurn); lwTurn(); }", body)
        self.assertRegex(body, r'new Worker\(.*setInterval\(\(\) => postMessage\(0\), 10000\).*hiddenTick\.onmessage = look')


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TwoWindows(unittest.TestCase):
    def test_an_alert_comes_once_though_both_hear_the_trade_at_once(self):
        """28 Dec 2026: the open line wakes every window at the same trade, and what one writes to the browser's store reaches the other a moment
        later, so 9 of 11 alerts came twice. Two windows here, each with its own copy of the store, 60 ms behind the other's, and one set of locks.
        A window behind another one leaves the alert, and its pop-up, to one that is on the screen, whichever of them hears the trade first. A Sandbox
        tile and a card in a window of its own tell nothing and leave the page its turn."""
        fn = lambda name: f"function {name}(" + BLOCK.split(f"function {name}(", 1)[1].split("\n}", 1)[0] + "\n}"
        shown = "let alGone" + BLOCK.split("let alGone", 1)[1].split("alertsShown();\n", 1)[0] + "alertsShown();"
        got = subprocess.run(["node", "-e", """
          const vm = require("vm"), told = [], held = {}, stores = [{}, {}], tiles = [];
          const locks = {async request(name, how, job){                                    // the browser's rules: one holder, or any number that share
            const kind = how.mode || "exclusive", all = held[name] ||= [], free = () => !all.length || kind === "shared" && all.every(x => x === kind); await 0;
            if(!free() && how.ifAvailable) return job(null); while(!free()) await new Promise(done => setTimeout(done, 1));
            all.push(kind); try { return await job({name}); } finally { all.splice(all.indexOf(kind), 1); } }};
          const pages = stores.map(() => ({hidden: false, addEventListener(what, f){ this.turned = f; }})), hide = (i, yes) => { pages[i].hidden = yes; pages[i].turned(); };
          const windows = stores.map((mine, i) => vm.createContext({navigator: %s, document: pages[i], setTimeout, Promise, console, TILE: null, EMBED: false, data: {workers: []}, news: null, alPrimed: true, alPrev: {}, alAt: 0, alSet: {on: {}},
            alertEvents: () => ({out: now ? [{key: "level|" + now, kind: "level"}] : [], next: {}}), alRead: (k, d) => JSON.parse(mine[k] || JSON.stringify(d)), ckNowPx: () => null,
            store: {set(k, v){ mine[k] = v; setTimeout(() => { stores[1 - i][k] = v; }, 60); }}, alertTell: e => told.push([i, e.key])}));
          let now = 0; for(const w of windows) vm.runInContext(CODE, w);
          const trade = async (i, first) => { now = i; for(let k = 0; k < 2; k++){ for(const w of [...tiles, ...first ? [...windows].reverse() : windows]) vm.runInContext("alertsTurn()", w); await new Promise(done => setTimeout(done, 300)); } };
          (async () => {
            await trade(1); await trade(2, true);                                          // both on the screen
            hide(0, true); await trade(3); await trade(4, true);                           // the first behind another window
            hide(1, true); hide(1, false); hide(1, true); await trade(5); await trade(6, true);      // both; the second went and came quicker than a lock is given
            hide(0, false); await trade(7); await trade(8, true);
            tiles.push(...[{TILE: {}, EMBED: true}, {TILE: null, EMBED: true}].map(x => { const c = vm.createContext({navigator: {locks}, document: {hidden: false, addEventListener(){}}, setTimeout, Promise, console, data: {workers: []}, ...x}); vm.runInContext(CODE, c); return c; }));
            await trade(9); await trade(10, true);                                         // with a Sandbox tile and a card in its own window, which hear the trade first
            console.log(JSON.stringify(told)); })();
        """.replace("CODE", json.dumps(TOLD + fn("alWaits") + "\n" + fn("alertsRun") + "\n" + fn("alertsTurn") + "\n" + shown)) % "{locks}"], capture_output=True, encoding="utf-8")
        self.assertEqual(got.returncode, 0, got.stderr[-800:])
        told = json.loads(got.stdout)
        self.assertEqual([key for _, key in told], [f"level|{i}" for i in range(1, 11)])
        self.assertEqual([i for i, key in told if key in ("level|3", "level|4", "level|7", "level|8")], [1, 1, 0, 0])

    def test_a_window_that_takes_over_compares_with_no_old_price(self):
        """28 Dec 2026: a window behind another one does not look. When the front one closed, it compared the price of its last look with levels that had
        come meanwhile, and told of a wall the price had never reached."""
        run = "function alertsRun(" + BLOCK.split("function alertsRun(", 1)[1].split("\n}", 1)[0] + "\n}"
        got = subprocess.run(["node", "-e", "let now = 1e12; Date.now = () => now; const TILE = null, EMBED = false, data = {workers: []}, news = null, was = [], store = {set(){}}, alRead = () => ({}), alertTell = () => {}, alSet = {on: {}};\n"
          "let alPrimed = true, alPrev = {}, alAt = 0; const alertEvents = (x, prev) => { was.push(prev.NQ ?? null); return {out: [], next: {NQ: x.now - 1e12}}; };\n" + TOLD + run +
          "\nfor(const s of [0, 1, 11, 40, 41]){ now = 1e12 + s * 1000; alertsRun(); } console.log(JSON.stringify(was));"], capture_output=True, encoding="utf-8")
        self.assertEqual(got.returncode, 0, got.stderr[-800:])
        self.assertEqual(json.loads(got.stdout), [None, 0, 1000, None, 40000])                                   # a look every ten seconds (a lone window behind TradingView) still sees a level jumped over

    def test_the_heaviest_line_and_a_level_at_its_price_are_one_alert(self):
        """The first answer of the level watch, like the page's own first look, is only noted; a level where the heaviest line stands keeps quiet when that one
        speaks as loudly, and is told when the line's alert is off or has no sound of its own (made-up prices)."""
        say = lambda events, primed=True, on=None: json.loads(subprocess.run(["node", "-e", next(l for l in JS.splitlines() if l.startswith("const drSame")) + "\n" + SAY +
            f"console.log(JSON.stringify(alSay({json.dumps(events)}, {json.dumps(primed)}, {json.dumps(on or {'heavy': {'sound': True, 'pop': True}, 'level': {'pop': True}})}).map(e => e.key)))"],
            capture_output=True, encoding="utf-8", check=True).stdout)
        line, level = {"kind": "heavy", "key": "h", "m": "NQ", "px": 21100, "v": 21000}, {"kind": "level", "key": "l", "m": "NQ", "v": 21103}
        self.assertEqual(say([line, level]), ["h"])
        self.assertEqual(say([line, dict(level, v=21150)]), ["h", "l"])                                          # another price
        self.assertEqual(say([line, dict(level, m="ES")]), ["h", "l"])
        self.assertEqual(say([line, level], on={"heavy": {"pop": True}, "level": {"sound": True, "pop": True}}), ["h", "l"])      # it would lose its sound
        self.assertEqual(say([dict(line, quiet=True), level]), ["h", "l"])                                       # how the visit ended is no news of the level
        self.assertEqual(say([dict(line, first=True), level]), ["l"])                                            # the watch's first answer: noted, not told
        self.assertEqual(say([line, level, {"kind": "news", "key": "n"}], primed=False), ["n"])

    def test_an_alert_says_which_orders_wait_there(self):
        """Level 2 in a level's alert and in the Cockpit's ladder, in the same words (made-up numbers): only of the market on the page, only when it is
        known, never in how a visit ended; and a fault in it takes no alert away."""
        cut = lambda name: f"function {name}(" + JS.split(f"function {name}(", 1)[1].split("\n}", 1)[0] + "\n}\n"
        got = subprocess.run(["node", "-e", "const STATIC = false, market = 'NQ', CK_ETF = {NQ: 'QQQ', ES: 'SPY'}, obSize = q => Math.round(q / 1000) + 'k', known = {25010: {side: 1, shares: 96000, times: 2.4}, 24980: {side: 1, shares: 31000, times: null}};\n"
          + cut("ckWait") + cut("alWaits") + """const e = (kind, v, more = {}) => alWaits({kind, v, px: v, m: 'NQ', line: 'Price.', ...more}).line, out = [ckWait(25010), e('level', 25010)];
          globalThis.lbOrders = p => { if(p === 1) throw new Error('x'); return known[p] || null; };
          out.push(ckWait(25010), ckWait(24980), e('level', 25010), e('heavy', 9, {px: 24980}), e('level', 25100), e('level', 25010, {m: 'ES'}), e('heavy', 25010, {quiet: true}), e('news', 25010), e('level', 1));
          console.log(JSON.stringify(out));"""], capture_output=True, encoding="utf-8")
        self.assertEqual(got.returncode, 0, got.stderr[-800:])
        says = "QQQ orders for 96k shares wait there now on Nasdaq and NYSE Arca, 2.4 times what usually waits near price."
        self.assertEqual(json.loads(got.stdout), [None, "Price.", {"row": "96k waiting, 2.4\u00d7", "brief": "96k, 2.4\u00d7", "says": says, "big": True},
            {"row": "31k waiting", "brief": "31k", "says": "QQQ orders for 31k shares wait there now on Nasdaq and NYSE Arca.", "big": False}, "Price. " + says,
            "Price. QQQ orders for 31k shares wait there now on Nasdaq and NYSE Arca.", *["Price."] * 5])

    def test_every_look_takes_a_turn(self):
        self.assertEqual(len(re.findall(r"\balertsRun\b(?!\)|\()", JS)), 0)                          # never handed to a timer by itself
        self.assertEqual(len(re.findall(r"\balertsRun\(\)", JS)), 3)                                # its own definition, and the two in alertsTurn


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Events(unittest.TestCase):
    def run_js(self, expr):
        got = subprocess.run(["node", "-e", SRC + f"console.log(JSON.stringify({expr}))"], capture_output=True, encoding="utf-8")
        self.assertEqual(got.returncode, 0, got.stderr[-800:])
        return json.loads(got.stdout)

    def titles(self, expr):
        return [e["title"] for e in self.run_js(expr)["out"]]

    def test_a_level_is_reached_where_price_counts_as_the_same_place_and_levels_at_one_price_are_one_alert(self):
        self.assertEqual(self.titles("run(28094)"), ["NQ at call wall and C1 28100"])            # 0.022% of the price: 6.2 points
        self.assertEqual(self.titles("run(28093)"), [])
        self.assertEqual(self.titles("run(20000, {levels: {PW: 20001, P1: 20001, Ab1: 20001}})"), ["NQ at put wall, P1 and Ab1 20001"])
        self.assertEqual(self.titles("run(20000, {levels: {flip: 20001}})"), ["NQ at 0DTE flip 20001"])

    def test_the_alert_names_the_level_director_shows(self):
        """28 Dec 2026, the owner: an alert named C1 while Director stood at P2. The levels of now, by their names of now, the nearest alone (prices made up)."""
        now = "{levels: {C1: 20007, P2: 20000, P1: 19960, PW: 19960, Ab1: 19960, CW: 20100}}"
        self.assertEqual(self.titles(f"run(19999, {now})"), ["NQ at P2 20000"])
        self.assertEqual(self.titles(f"run(20004, {now})"), ["NQ at C1 20007"])                  # both are in reach: the nearer one speaks
        self.assertEqual(self.titles(f"run(20009, {now}, {{NQ: 19990}})"), ["NQ at C1 20007", "NQ passed P2 20000"])
        self.assertEqual(self.run_js(f"run(19998.5, {now})")["out"][0]["line"], "Price 19998.50 at 15:59 ET.")

    def test_a_place_is_told_once_though_it_drifts_and_changes_its_name(self):
        """The levels of now move a little at every calculation: that is no new level. One that went elsewhere is."""
        told = lambda first, then: self.run_js(f"(() => {{ const a = run({first[0]}, {{levels: {first[1]}}}).out[0], b = run({then[0]}, {{levels: {then[1]}}}).out[0]; return alTold(b, {{[a.key]: 1}}); }})()")
        self.assertTrue(told((20000, "{P2: 20000}"), (20003, "{P1: 20003.5}")))
        self.assertFalse(told((20000, "{P2: 20000}"), (20007, "{P2: 20007}")))
        self.assertFalse(self.run_js("alTold(run(20000, {levels: {P2: 20000}}).out[0], {'level|NQ|2026-12-22|rth|P2': 1, 'level|ES|2026-12-22|rth|20000': 1, 'level|NQ|2026-12-22|eth|20000': 1})"))

    def test_a_level_jumped_over_between_two_readings_counts(self):
        self.assertEqual(self.titles("run(27750, {}, {NQ: 27650})"), ["NQ passed zero gamma 27700"])
        self.assertEqual(self.titles("run(27750, {}, {})"), [])

    def test_the_session_and_the_evening_both_use_the_levels_of_now(self):
        self.assertEqual(self.titles("run(28300)"), [])                                            # the call wall of the open: Director does not draw it any more
        self.assertEqual(self.titles("run(28300, {key: 'post'})"), [])
        a, b = (self.run_js(f"run(27705, {{key: '{k}'}})")["out"][0]["key"] for k in ("rth", "post"))
        self.assertNotEqual(a, b)

    def test_old_prices_and_old_days_reach_nothing(self):
        self.assertEqual(self.titles("run(28100, {pxAge: 21})"), [])
        self.assertEqual(self.titles("run(28100, {old: 'Tue'})"), [])
        self.assertEqual(self.titles("run(null)"), [])

    def test_only_a_recent_confirmed_regime_change(self):
        ch = "[{what: 'regime', t: iso(%d), frm: 'POSITIVE', to: 'INDETERMINATE'}, {what: 'CW', t: iso(1), frm: 1, to: 2}]"
        self.assertEqual(self.titles(f"run(28000, {{changes: {ch % 5}}})"), ["NQ: INDETERMINATE"])
        self.assertEqual(self.titles(f"run(28000, {{changes: {ch % 16}}})"), [])

    def test_stopped_data_in_the_session_and_outside_it(self):
        self.assertEqual(self.titles("run(28000, {age: 10})"), ["NQ: levels stopped updating"])
        self.assertEqual(self.titles("run(28000, {age: 9})"), [])
        # outside the cash session at the page's own limits (24 Dec 2026: levels from 10 PM still told nobody at 8 AM)
        for state, age, told in (("ETH", 34, 0), ("ETH", 36, 1), ("CLOSED", 64, 0), ("CLOSED", 66, 1)):
            self.assertEqual(len(self.titles(f"run(28000, {{age: {age}, key: 'post', state: '{state}'}})")), told, (state, age))

    def test_big_us_news_in_the_next_5_minutes(self):
        ev = "[{country: '%s', impact: '%s', time: iso(%s), title: 'CPI'}]"
        self.assertEqual(self.titles(f"run(28000, {{news: {ev % ('USD', 'High', -5)}}})"), ["Big news at 16:05 ET"])
        for e in (("USD", "High", -6), ("USD", "High", 1), ("USD", "Medium", -3), ("EUR", "High", -3)):
            self.assertEqual(self.titles(f"run(28000, {{news: {ev % e}}})"), [], e)


class Settings(unittest.TestCase):
    def test_everything_is_off_until_switched_on(self):
        self.assertRegex(BLOCK, r"AL_DEF = \{on: \{\}")

    def test_the_alerts_ask_no_source_for_anything(self):
        self.assertNotRegex(BLOCK, r"\bfetch|XMLHttp|okJson")

    def test_a_switch_set_in_one_window_reaches_the_others(self):
        self.assertIn('addEventListener("storage", e => { if(e.key === "intraq.alerts"){ alSet = alRead(', BLOCK)

    def test_a_sandbox_tile_never_alerts(self):
        self.assertIn("if(TILE || EMBED || !data) return;", BLOCK)

    def test_every_control_exists(self):
        for i in set(re.findall(r'\$\("(al\w+)"\)', BLOCK)):
            self.assertIn(f'id="{i}"', HTML, i)


if __name__ == "__main__":
    unittest.main()
