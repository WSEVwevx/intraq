"""The level bubbles' plain functions (dashboard/js/level-bubbles.js), run in node with made-up numbers: how large a bubble is, where it stands (off the candles, inside the
picture, on the far side of its level, never on another), what an earlier time knew of it, its name and its words, and the rings of the next levels."""
import json
import math
import random
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "dashboard" / "js" / "level-bubbles.js").read_text(encoding="utf-8")
PURE = JS[:JS.index("// ---------- Level bubbles: asking")]
STUB = """const num = (v, d) => v.toLocaleString("en-US", {minimumFractionDigits: d, maximumFractionDigits: d}), lwT = s => `T${s}`, obClock = s => `X${s}`;
const obSize = q => q >= 9950 ? Math.round(q / 1000) + "k" : q >= 1000 ? (q / 1000).toFixed(1) + "k" : String(Math.round(q));\n"""
BUBBLE = {"price": 25010.5, "name": "P1", "from": "above", "at": 1000, "end": 1600, "ended": "turned", "t": 1180, "times": 3.6, "why": None, "symbol": "QQQ", "login": True, "asof": 1900,
          "orders": {"before": 152000, "after": 134000, "traded": 412000, "left": .88, "told": "refilled", "pulled": 0, "to": 1540}}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Plain(unittest.TestCase):
    def run_js(self, body, **given):
        js = STUB + PURE + "".join(f"\nconst {k} = {json.dumps(v)};" for k, v in given.items()) + "\nconsole.log(JSON.stringify((() => {" + body + "})()));"
        r = subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout)

    def test_the_area_grows_with_what_traded(self):
        r = self.run_js("return [1, 2, 4, 10, 50, .01].map(x => lbR(x)).concat(lbR(2, .5), lbNum(3.62), lbNum(11.4))")
        self.assertAlmostEqual(r[2] ** 2 / r[0] ** 2, 4)
        self.assertAlmostEqual(r[1] ** 2 / r[0] ** 2, 2)
        self.assertTrue(8 <= r[0] <= 11 and 33 <= r[3] <= 34 and r[4] == 34 and r[5] == 6, r)
        self.assertAlmostEqual(r[6], r[1] / 2)
        self.assertEqual(r[7:], ["3.6\u00d7", "11\u00d7"])

    def test_every_place_is_free_inside_and_on_the_far_side(self):
        for seed in range(25):
            r = random.Random(seed)
            y, boxes = 250.0, []
            for i in range(110):
                y = max(60, min(440, y + r.uniform(-16, 16)))
                boxes.append([10 * i + 1.5, y - r.uniform(3, 14), 7, r.uniform(8, 30)])
            items = []
            for k in range(12):
                b = boxes[r.randrange(5, 100)]
                items.append({"key": k, "X": b[0] + 3, "Y": b[1] + r.uniform(0, b[3]), "d": r.choice([1, -1]), "r": r.uniform(8, 40), "through": r.random() < .5})
            area = {"left": 0, "right": 1010, "top": 20, "low": 480}
            first, again = self.run_js("const had = new Map(), a = lbPlace(items, boxes, area, 1, had); return [a, lbPlace(items, boxes, area, 1, had)];", items=items, boxes=boxes, area=area)
            self.assertEqual([p and [round(p["x"], 6), round(p["y"], 6)] for p in first], [p and [round(p["x"], 6), round(p["y"], 6)] for p in again])      # the same picture twice: nothing moves
            put = [(q, p) for q, p in zip(items, first) if p]
            self.assertGreaterEqual(len(put), 3, seed)
            for q, p in put:
                self.assertTrue(p["x"] - q["r"] >= 0 and p["x"] + q["r"] <= 1010 and p["y"] - q["r"] >= 20 and p["y"] + q["r"] <= 480)
                self.assertGreaterEqual(abs(p["y"] - q["Y"]), q["r"])                         # clear of its own level's line too
                for left, top, w, h in boxes:
                    self.assertGreaterEqual(math.hypot(max(left - p["x"], 0, p["x"] - left - w), max(top - p["y"], 0, p["y"] - top - h)), q["r"])
                for q2, p2 in put:
                    if q2 is not q:
                        self.assertGreaterEqual(math.hypot(p["x"] - p2["x"], p["y"] - p2["y"]), q["r"] + q2["r"])

    def test_a_place_is_kept_while_it_is_free_and_none_is_none(self):
        got = self.run_js("""const area = {left: 0, right: 400, top: 0, low: 400}, had = new Map([["a", [30, 60]]]), q = {key: "a", X: 200, Y: 200, d: 1, r: 20};
            const kept = lbPlace([q], [], area, 1, had)[0], moved = lbPlace([q], [[220, 250, 20, 20]], area, 1, had)[0], none = lbPlace([q], [[0, 201, 400, 199], [0, 0, 400, 199]], area, 1, had)[0], near = lbPlace([q], [[0, 201, 400, 199]], area)[0], nearer = lbPlace([q], [], area, 1, new Map([[q.key, [0, 110]]]))[0];
            const left = lbPlace([{...q, key: "b", through: true}], [], area)[0], under = lbPlace([{...q, key: "c"}], [], area)[0]; return [kept, moved, none, left.x < 200, under.x, near, nearer];""")
        self.assertEqual(got[0], {"x": 230, "y": 260})
        self.assertNotEqual(got[1], got[0])
        self.assertEqual(got[2:5], [None, True, 200])
        self.assertLess(got[5]["y"], 180)                      # no room below: above, rather than not at all
        self.assertLess(got[6]["y"], 240)                      # a place that became far too long a stem is given up

    def test_the_visit_going_on_has_the_first_choice_and_room_to_grow(self):
        got = self.run_js("""const area = {left: 0, right: 500, top: 0, low: 400}, had = new Map(), q = (key, X, r, most) => ({key, X, Y: 200, d: 1, r, most}), old = [q("a", 200, 40), q("b", 260, 40)];
            const before = lbPlace(old, [], area, 1, had), now = lbPlace([q("open", 230, 25, 30), ...old], [], area, 1, had), grown = lbPlace([q("open", 230, 30, 40), ...old], [], area, 1, had);
            const wall = [[0, 0, 290, 199], [0, 201, 290, 199]], far = lbPlace([q("x", 230, 25, 30)], wall, area)[0], none = lbPlace([q("x", 230, 25)], wall.map(b => [0, b[1], 400, 199]), area)[0];
            return [before, now, grown, far, none, lbFirst([{at: 1, ended: "turned", times: 9}, {at: 2, times: 2.1}, {at: 3, ended: "cut", times: 12}]).map(b => b.at)];""")
        before, now, grown, far, none, first = got
        self.assertEqual(now[1:], before)                          # it pushes none of the others away
        self.assertIsNotNone(now[0])
        self.assertEqual(grown, now)                               # and grows where it is
        self.assertGreater(far["x"], 290 + 25)                     # right of the last candle, rather than not at all
        self.assertIsNone(none)
        self.assertEqual(first, [2, 3, 1])

    def test_an_earlier_time_knows_only_what_was_known(self):
        got = self.run_js("return [1000, 1001, 1329, 1330, 1540, 1600, 1601, null].map(t => { const q = lbAt(b, t); return q && [q.ended, q.times, q.orders && q.orders.left, q.end]; })", b=BUBBLE)
        self.assertEqual(got, [None, [None, None, None, None], [None, None, None, None], [None, None, None, None], [None, None, .88, None], [None, None, .88, None], ["turned", 3.6, .88, 1600], ["turned", 3.6, .88, 1600]])
        cut = self.run_js("return [1700, 2600].map(t => lbAt(b, t).ended)", b={**BUBBLE, "ended": "cut"})
        self.assertEqual(cut, [None, "cut"])                       # the level watch knows that only a quarter of an hour later (lwAt)
        # what is usual hangs on how long the visit lasted: a number of before that was settled is not one the page had then
        late = self.run_js("const f = (t, x) => { const q = lbAt({...b, ...x}, t); return [q.times, q.why]; }; return [f(1500, {}), f(2799, {end: 5000}), f(2800, {end: 5000}), f(2800, {end: null, ended: null}), f(1700, {t: 1590}), f(2900, {end: 2700, ended: 'cut'}), f(3700, {end: 2700, ended: 'cut'})]", b=BUBBLE)
        self.assertEqual(late, [[None, "not decided then"], [None, "not decided then"], [3.6, None], [3.6, None], [None, "its five minutes were not over"], [None, "not decided then"], [3.6, None]])

    def test_the_name_is_the_one_that_stood_there_then(self):
        steps = [{"t": 500000, "levels": {"C2": 25010, "P3": 24900, "Ab1": 25010}}, {"t": 900000, "levels": {"C5": 25011, "P3": 25010, "ZG": None}}, {"t": 1100000, "levels": {"CW": 25010}}]
        got = self.run_js("const same = (a, b) => Math.abs(a - b) <= a * 3e-4, f = x => lbCalled(lbNames(x, steps, same), n => n); return [f(b), f({...b, at: 600}), f({...b, at: 100}), f({...b, price: 26000}), f({...b, names: ['C1', 'Ab1', 'heavy']}), f({...b, at: 100, names: []})]",
                          b=BUBBLE, steps=steps)
        self.assertEqual(got, ["P3, C5", "C2", "Heavy line", "Heavy line", "C1", "Heavy line"])

    def test_words(self):
        w = lambda **k: self.run_js("return lbWords(b)", b={**BUBBLE, **k})  # noqa: E731
        o = BUBBLE["orders"]
        self.assertEqual(w(), ["P1 25,011 turned price back, T1600", "3.6 times the usual traded there", "QQQ: 152k shares waited, 412k traded, 134k still waited at T1540", "Orders refilled"])      # with the time of that look: the book need not reach the level to the end
        self.assertEqual(w(ended="through", orders={**o, "told": "pulled", "pulled": 52000})[0::3], ["Price went through P1 25,011, T1600", "Orders pulled: at least 52k shares taken back"])
        self.assertEqual(w(ended=None, end=None, look=1541), ["P1 25,011: reached T1000, not decided yet", "3.6 times the usual traded there so far, X1900", "QQQ: 152k shares waited, 412k traded, 134k wait there now", "Orders refilled"])
        self.assertEqual(w(ended=None, end=None, look=1600)[2], "QQQ: 152k shares waited, 412k traded, 134k still waited at X1540")      # the book is past it: nothing is said of now
        self.assertEqual(w(ended=None, end=None, look=1541, old=True), ["P1 25,011: reached T1000, not decided then", "3.6 times the usual traded there so far, X1900", "QQQ: 152k shares waited, 412k traded, 134k still waited at X1540", "No newer answer has come"])
        self.assertEqual(w(ended=None, end=None, over=True)[0], "P1 25,011: reached T1000, not decided")
        self.assertEqual(w(times=None, why="the feed was away", orders=None)[1:], ["Traded there against the usual: unavailable, the feed was away", "QQQ orders at this visit: not known", ""])
        self.assertEqual(w(orders=None, login=False)[2:], ["", ""])
        self.assertEqual([w(orders={**o, "told": t})[3] for t in ("stood", "eaten", None)], ["Orders stayed", "Orders were traded away", ""])
        self.assertIn("wait there now", self.run_js("return lbWaitWords({name: 'C1', price: 25000, shares: 96000, symbol: 'QQQ', times: 2.4, asof: 9})[0]"))
        self.assertNotRegex(re.sub(r"//.*", "", JS), r"(?i)\b(buyers?|sellers?|aggressi\w+|sold into|absorb\w*)\b")      # the side of a trade cannot be told

    def test_only_the_next_level_each_way_has_a_ring(self):
        got = self.run_js("""const w = {list: [25020, 25040, 24990].map((price, i) => ({price, side: price > 25000 ? -1 : 1, shares: 100 * (i + 1), times: 1}))}, f = (...a) => lbNext(...a).map(x => x.price);
            return [f(25000, [25040, 25020, 24990, 24950], w), f(25000, [25040, 25010, 24990], w), f(25000, [25020, 24990], w, [25020]), f(25000, [25020], null), f(null, [25020], w)];""")
        self.assertEqual(got, [[25020, 24990], [24990], [24990], [], []])      # 25,010 is not in the book's reach: the one after it does not take its place


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Picture(unittest.TestCase):
    """The whole file on a canvas that notes what is drawn, with made-up answers: what is a bubble, what a dot, and what goes when the answers stop."""

    def test_dots_bubbles_and_answers_that_stop(self):
        page = """let market = "NQ", page = "cockpit", clock = 1e9, drawn = 0, answer = null; Date.now = () => clock; const STATIC = false, TILE = null, EMBED = null, data = {}, ckMode = "", ckScreen = "chart", ckReplay = null, drNow = null, drGot = {}, ET = {};
            const el = {addEventListener(){}, classList: {remove(){}, add(){}}, dataset: {}}, document = {hidden: false, documentElement: {dataset: {}}, createElement: () => el}, $ = () => el, store = {get: (k, v) => v, set(){}}, setInterval = () => 0, HELP = {}, lcVar = n => n, cssVar = lcVar, esc = x => x;
            const ckOn = () => false, ckState = () => ({why: "none"}), drNear = () => true, drName = n => n, teSoon = () => {}, CKC = {update: () => { drawn++; }}, fetchFresh = async () => { if(!answer) throw new Error("500"); return {status: 200, json: async () => answer}; }, okJson = r => r.json();\n"""
        b = lambda i, **k: {"price": 100 + i, "names": ["P1"], "from": "above", "at": 1000 * i, "end": 1000 * i + 60, "ended": "turned", "t": 1000 * i, "times": 1.9, "why": None, "orders": {"before": 9, "after": 5, "traded": 4, "left": .5, "told": "eaten", "pulled": 0, "to": 5000}, **k}  # noqa: E731
        got = [b(1), b(2, times=2.0), b(3, times=None), b(4, times=4.0, ended=None, end=None)]
        body = """const v = {view: "chart", x: t => t / 10, y: p => 300 - (p - 100) * 20, left: 0, right: 900, top: 0, low: 400, u: 1, until: null, bg: "bg", price: 107, levels: [106, 108], key: "same", boxes: () => []};
            const arcs = [], cx = new Proxy({}, {get: (o, k) => k in o ? o[k] : k === "arc" ? (x, y, r) => arcs.push([x, y, r]) : () => {}, set: (o, k, x) => { o[k] = x; return true; }}), look = () => { arcs.length = 0; const s = lbPaint(cx, v); lbDots(cx, v); return {wait: s.filter(q => q.wait).length, bubbles: s.filter(q => q.b && q.x != null).map(q => q.txt), dots: s.filter(q => q.b && q.x == null).length, arcs: arcs.length, old: s.some(q => q.b && q.b.old)}; };
            answer = given; await lbAsk(); lbTick(); const live = look(), dot = lbViews.chart.spots.find(s => s.b && s.b.at === 1000); lbMark(dot); const on = look(); lbMark(null);
            answer = null; clock += 7000; await lbAsk(); const n = drawn; lbTick(); const asked = drawn - n; lbTick(); const quiet = drawn - n - asked, gone = look();
            v.boxes = () => [[600, 0, 300, 400]]; v.key = "other"; answer = given; await lbAsk(); lbTick(); const full = look().wait;
            v.boxes = () => [[820, 0, 80, 400]]; v.key = "room"; const left = look().wait; v.end = 810; v.key = "now"; return {live, on, asked, quiet, gone, full, left, past: look().wait};"""
        js = page + STUB.replace("obClock = s => `X${s}`", "obClock = String") + JS + f"\nconst given = {json.dumps({'market': 'NQ', 'day': '2026-01-05', 'live': True, 'asof': 5000, 'symbol': 'QQQ', 'bubbles': got, 'login': True, 'waiting': {'asof': 5001, 'list': [{'price': 106, 'side': 1, 'shares': 9, 'times': 2.0}, {'price': 108, 'side': -1, 'shares': 9, 'times': 2.0}]}})};\n(async () => {{{body}}})().then(x => console.log(JSON.stringify(x)));"
        r = subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        r = json.loads(r.stdout)
        self.assertEqual({k: r["live"][k] for k in ("wait", "bubbles", "dots", "old")}, {"wait": 2, "bubbles": ["4.0\u00d7", "2.0\u00d7"], "dots": 2, "old": False})      # under twice the usual: a dot on the level
        self.assertEqual(r["on"]["arcs"] - r["live"]["arcs"], 2)   # its ring, only while it is pointed at
        self.assertEqual([r["asked"], r["quiet"], r["gone"]["wait"], r["gone"]["old"], r["gone"]["dots"]], [1, 0, 0, True, 2])      # one repaint, and nothing waits "now" any more, with the picture itself unchanged
        self.assertEqual(r["full"], 0)                             # no free spot at the edge: no ring over something else
        self.assertEqual((r["left"], r["past"]), (2, 0))          # nor one back among the candles: it tells of now (30 Dec 2026)


if __name__ == "__main__":
    unittest.main()
