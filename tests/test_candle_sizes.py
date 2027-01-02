"""Candles of 2, 3, 5 and 15 minutes in the Cockpit, and the time left in one (the owner, 28 Dec 2026), run in node on made-up minutes.

What the page makes of the 1-minute candles is counted again here, in Python, from the same minutes. tests/test_browser_day.py does the same for
what the chart holds once it is drawn."""
import json
import math
import random
import shutil
import subprocess
import unittest

from gexpro.site import page_js

JS = page_js()
SIZES = (2, 3, 5, 15)
OPEN = 1798326000                                                     # Sat 26 Dec 2026, 6 PM ET: any evening's hour will do


def piece(start, end="\n}"):
    return start + JS.split(start, 1)[1].split(end, 1)[0] + end


def line(start):
    return next(l for l in JS.splitlines() if l.startswith(start))


PAGE = """let market = "NQ", page = "cockpit", data = {}, ckReplay = null, ckHm = null, ckScreen = "chart", state = "GLOBEX";
const said = [], kept = {}, store = {get: k => kept[k], set: (k, v) => said.push(k + "=" + v)}, CKC = {chart: null, reset: () => said.push("anew")};
const ckOn = () => ckScreen === "director", tfMark = () => 0, renderCockpit = () => said.push("draw"), ckSetView = v => said.push(v), stateAt = () => state;"""
SRC = "\n".join([PAGE, "const etDay = d => d.toLocaleDateString('en-CA', {timeZone: 'America/New_York'}), hmFmt = {hm: new Intl.DateTimeFormat('en-GB', {timeZone: 'America/New_York', hour: '2-digit', minute: '2-digit'})};",
                 *[line(x) for x in ("let livePx", "let liveOff", "const hmTail", "const hmTickPx", "const CK_LIVE_MS", "const ckLive ", "const CK_TF", "const tfKept", "const ckStep")],
                 "let ckTf = '1m', drTf = '1m', ckBars = null;",
                 *[piece(x) for x in ("function hmReach(", "function estBars(", "function liveClock(", "function ckLeft(", "function hmVwap(", "function hmPaid(", "function hmSessions(", "function hmGroup(", "function hmVwapOf(",
                                      "function ckShown(", "function ckBarAt(", "function ckForming(", "function ckRange(", "function ckSetTf(")]])


def run(body, **given):
    js = SRC + "".join(f"\nconst {k} = {json.dumps(v)};" for k, v in given.items()) + "\nconsole.log(JSON.stringify((() => {" + body + "})()));"
    return json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)


def minutes(n=700, seed=7):
    """Two evenings of 1-minute candles on whole ticks, some of them missing: [t, open, high, low, close, volume]."""
    r, p, out = random.Random(seed), 28000.0, []
    for i in range(n):
        t = OPEN + 60 * i + (86400 - 350 * 60 if i >= 350 else 0)
        o, c = p, p + r.randint(-12, 12) / 4
        p = c
        if r.random() > .06:
            out.append([t, o, max(o, c) + r.randint(0, 8) / 4, min(o, c) - r.randint(0, 8) / 4, c, r.randint(1, 90)])
    return out


def recount(mins, size):
    """{start: [open, high, low, close, volume]} of `size` minutes, on the clock's marks."""
    by = {}
    for m in sorted(mins):
        by.setdefault(m[0] - m[0] % (size * 60), []).append(m)
    return {t: [g[0][1], max(x[2] for x in g), min(x[3] for x in g), g[-1][4], sum(x[5] for x in g)] for t, g in by.items()}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Sizes(unittest.TestCase):
    MIN = minutes()

    def test_each_size_is_the_same_minutes_counted_again(self):
        got = run("return SIZES.map(n => { const g = hmGroup({_key: 'NQ', tf: '1m', candles: MIN}, n); return [g.tf, g._key, hmReach(g), g.candles]; })", MIN=self.MIN, SIZES=SIZES)
        for size, (tf, key, reach, cs) in zip(SIZES, got):
            self.assertEqual((tf, key, reach), (f"{size}m", "NQ", self.MIN[-1][0] + 60))      # it reaches as far as its last minute, not to its own end
            self.assertEqual({c[0]: c[1:] for c in cs}, recount(self.MIN, size), size)
            self.assertEqual([c[0] for c in cs], sorted(c[0] for c in cs))

    def test_the_live_minutes_go_on_in_the_candle_still_open(self):
        # the free minutes end anywhere in a candle, at its own end too; the live ones begin five minutes before (as asked for)
        cut = list(range(600, 616))
        got = run("""livePxT = Date.now(); return cut.map(k => { const free = MIN.slice(0, k); livePx = {NQ: {price: 1, candles: MIN.slice(k - 5, k + 9).map(c => [...c.slice(0, 5), 1])}};
            return SIZES.map(n => { const g = hmGroup({_key: 'NQ', tf: '1m', candles: free}, n), est = estBars(g); return [...g.candles.filter(c => c[0] < est[0][0]), ...est].map(c => c.slice(0, 5)); }); })""",
                  MIN=self.MIN, SIZES=SIZES, cut=cut)
        for k, sizes in zip(cut, got):
            for size, cs in zip(SIZES, sizes):
                self.assertEqual({c[0]: c[1:] for c in cs}, {t: v[:4] for t, v in recount(self.MIN[:k + 9], size).items()}, (k, size))

    def test_vwap_is_one_line_at_every_size(self):
        starts = [0, next(i for i, m in enumerate(self.MIN) if m[0] >= OPEN + 86400)]
        own, pv, vol = {}, 0.0, 0                                     # the minutes' VWAP, counted again: from each evening's first candle
        for i, (t, _, hi, lo, c, v) in enumerate(self.MIN):
            if i in starts:
                pv, vol = 0.0, 0
            pv, vol = pv + (hi + lo + c) / 3 * v, vol + v
            own[t] = pv / vol
        got = run("return SIZES.map(n => hmVwapOf(hmGroup({_key: 'NQ', tf: '1m', candles: MIN, _starts: starts}, n)))", MIN=self.MIN, SIZES=SIZES, starts=starts)
        for size, line_ in zip(SIZES, got):
            last = {}
            for t in own:
                last[t - t % (size * 60)] = own[t]
            self.assertEqual([p["time"] for p in line_], sorted(last), size)
            for p in line_:
                self.assertAlmostEqual(p["value"], last[p["time"]], delta=.0051, msg=(size, p))
            gap = [p["time"] for p in line_ if p.get("color") == "transparent"]
            self.assertEqual(gap, [max(t for t in last if t < OPEN + 80000)], size)      # nothing joins two evenings

    def test_a_replay_shows_the_open_candle_as_it_stood(self):
        at = [self.MIN[400][0] // 900 * 900 + 60 * i for i in range(16)]
        for size in SIZES:
            got = run("ckTf = size + 'm'; ckHm = {_key: 'NQ', tf: '1m', candles: MIN}; return at.map(t => [ckForming(t), ckShown()._times[ckBarAt(t)]])", MIN=self.MIN, at=at, size=size)
            for t, (now, bar) in zip(at, got):
                start = t - t % (size * 60)
                known = [m for m in self.MIN if start <= m[0] and m[0] + 60 <= t]
                self.assertEqual(now, [start, *recount(known, size)[start][:4]] if known else None, (size, t))
                self.assertEqual(bar, min(b for b in recount(self.MIN, size) if b + size * 60 > t), (size, t))      # what the curtain covers begins here
        self.assertEqual(run("ckHm = {candles: MIN}; return at.map(ckForming)", MIN=self.MIN, at=at), [None] * 16)      # a 1-minute candle is never half known

    def test_the_replays_axis_counts_the_minutes_in_view(self):
        view = {"from": self.MIN[380][0] // 900 * 900, "to": self.MIN[420][0] // 900 * 900}
        for size in (1, 5, 15):
            for t in (view["to"] + 240, view["to"] + 3600):
                got = run("ckTf = size + 'm'; ckHm = {candles: MIN}; CKC.chart = {timeScale: () => ({getVisibleRange: () => view})}; return ckRange(t).priceRange", MIN=self.MIN, view=view, t=t, size=size)
                seen = [m for m in self.MIN if view["from"] <= m[0] < view["to"] + size * 60 and m[0] + 60 <= t]
                self.assertEqual(got, {"minValue": min(m[3] for m in seen), "maxValue": max(m[2] for m in seen)}, (size, t))

    def test_a_change_of_size_and_the_view_it_opens(self):
        def ask(size, film, where="cockpit", view=None):
            return run("ckScreen = view; page = where; ckSetTf(size); return [said, ckTf, drTf];", size=size, view=view or ("director" if film else "chart"), where=where)
        self.assertEqual(ask("5m", False), [["gex.cktf=5m", "anew", "draw"], "5m", "1m"])
        self.assertEqual(ask("5m", True), [["gex.drtf=5m", "anew", "draw"], "1m", "5m"])                      # Director's own
        self.assertEqual(ask("15m", True), [["gex.cktf=15m", "anew", "chart"], "15m", "1m"])                  # one it does not have: the price chart
        self.assertEqual(ask("1m", True, "levels"), [["gex.drtf=1m", "anew", "director"], "1m", "1m"])        # typed on another page
        self.assertEqual(run("return [...CK_TF, '4m', undefined].map(t => (kept.x = t, tfKept('x', CK_TF)))"), ["1m", "2m", "3m", "5m", "15m", "1m", "1m"])      # an unknown one is 1 minute


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TimeLeft(unittest.TestCase):
    @staticmethod
    def want(at, size):
        s = math.ceil(size * 60 - at % (size * 60))
        return f"{s // 60:02d}:{s % 60:02d}"                         # as TradingView writes it (the owner, 28 Dec 2026)

    def test_it_counts_to_the_end_of_the_candle(self):
        at = [OPEN + x for x in (0, .2, 1, 17.9, 59, 59.5, 60, 299.99, 300, 899.4)]
        got = run("""return at.map(x => { Date.now = () => x * 1000; livePx = {NQ: {price: 1, way: 'feed', t: x}}; livePxT = Date.now(); liveClock(); return [1, 2, 3, 5, 15].map(n => ckLeft(n)); })""", at=at)
        self.assertEqual(got, [[self.want(x, n) for n in (1, 2, 3, 5, 15)] for x in at])
        self.assertEqual((got[0][0], got[5][0], got[7][3]), ("01:00", "00:01", "00:01"))      # a new candle starts whole, and it is never 00:00

    def test_each_market_by_its_own_live_price(self):
        """Tandem shows both: with a live price for ES alone, the page on NQ, ES's candle has its time left and NQ's has none."""
        got = run("""Date.now = () => OPEN * 1000; livePx = {ES: {price: 1, way: 'feed', t: OPEN}}; livePxT = Date.now(); liveClock(); return [ckLeft(2), ckLeft(2, 'NQ'), ckLeft(2, 'ES')];""", OPEN=OPEN)
        self.assertEqual(got, ["", "", "02:00"])

    def test_the_apps_own_measure_of_the_lead_counts_at_once(self):
        # 30 Dec 2026: this PC 5.9 s ahead, and a page that had just opened took 3 s of it, then 20 ms a second
        got = run("""const out = []; Date.now = () => (OPEN + 100) * 1000; livePx = {NQ: {price: 1, way: 'feed', t: OPEN + 93}}; livePxT = Date.now();
            liveClock(5.9); out.push(liveOff); livePxT += 1000; livePx.NQ.t += .5; liveClock(); out.push(liveOff); livePxT += 1000; livePx.NQ.t += 2.9; liveClock(); out.push(liveOff); return out""", OPEN=OPEN)
        self.assertEqual([round(x) for x in got], [5900, 5920, 5600])      # between two measures a trade that comes in younger still says so

    def test_by_the_feeds_clock_not_this_pcs(self):
        # this PC 2.3 s ahead; each second's newest trade is some tenths old, in one quiet stretch up to 6 seconds
        ages = [.4, .2, .9, .3] + [i + .3 for i in range(1, 7)] + [.2] * 20
        got = run("""return ages.map((a, i) => { const true_ = OPEN + 100 + i; Date.now = () => (true_ + 2.3) * 1000; livePx = {NQ: {price: 1, way: 'feed', t: true_ - a}, ES: {price: null, way: 'feed', t: 0}}; livePxT = Date.now(); liveClock(); return liveOff / 1000; })""", ages=ages, OPEN=OPEN)
        self.assertAlmostEqual(got[0], 2.7, places=6)                 # near it from the first answer on
        self.assertAlmostEqual(got[1], 2.5, places=6)
        self.assertLess(max(got[1:]), 2.5 + .02 * 9 + 1e-6)           # the quiet stretch moved it by less than two tenths
        self.assertAlmostEqual(got[-1], 2.5, places=6)
        self.assertEqual(run("livePxT = 9e6; livePx = {NQ: {price: 1, way: 'feed', t: 0}}; liveClock(); return liveOff"), 3000)      # an old first price: 3 s at most

    def test_only_beside_a_live_price(self):
        got = run("""livePxT = Date.now(); const say = x => { livePx = {NQ: x}; return ckLeft(5) !== ""; };
            return [say({price: 1, t: 1}), say({price: null}), say(undefined), ...["CLOSED", "HOLIDAY", "RTH"].map(x => (state = x, say({price: 1, t: 1}))), (livePxT -= 20001, say({price: 1, t: 1}))]""")
        self.assertEqual(got, [True, False, False, False, False, True, False])      # at the 5 PM ET halt the last price is still live for two minutes
        body = piece("function heatChart(").split("function clock(){", 1)[1].split("\n  }\n", 1)[0]
        self.assertIn('!past && hm && hm._key === hmDrawn && hm._end + min * 120 > Date.now() / 1000 ? ckLeft(min) : ""', body)      # not in a replay, not beside an old candle
        self.assertIn("setInterval(() => { if(!document.hidden && data) ckClocks(); }, 250);", JS.split("if(!STATIC){", 1)[1])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Late(unittest.TestCase):
    """The minutes after the last free candle (30 Dec 2026)."""
    FREE = [[OPEN + 60 * i, 100 + i, 104 + i, 98 + i, 102 + i, 0 if i == 2 else 50] for i in range(8)]
    LIVE = [[OPEN + 60 * i, 100 + i, 105 + i, 97 + i, 101 + i, True, 10 * i] for i in range(6, 13)]
    HAVE = "livePx = {NQ: {price: 1, way: 'feed', t: 1, candles: LIVE}}; livePxT = Date.now(); const h = {_key: 'NQ', tf: '1m', candles: FREE, last: null, paid: [[FREE[2][0], 80]], vol_k: 2, _starts: [0]};"

    def test_the_vwap_goes_on_to_the_live_price(self):
        pv = vol = 0.0
        want = {}
        for t, _, hi, lo, c, v in [[*b[:5], b[5] or 80] for b in self.FREE] + [[*b[:5], b[6] * 2] for b in self.LIVE if b[0] > self.FREE[-1][0]]:
            pv, vol = pv + (hi + lo + c) / 3 * v, vol + v
            want[t] = pv / vol
        got = run(self.HAVE + "return [1, 5].map(n => hmVwapOf(n === 1 ? h : hmGroup(h, n), hmTail(h)))", FREE=self.FREE, LIVE=self.LIVE)
        self.assertEqual([p["time"] for p in got[0]], sorted(want))
        for p in got[0]:
            self.assertLessEqual(abs(p["value"] - want[p["time"]]), 0.0051)
        self.assertEqual([p["value"] for p in got[1]][-1], got[0][-1]["value"])                              # the same line at every size
        got = run(self.HAVE + "const n = x => hmVwapOf({...h, ...x}, hmTail({...h, ...x})).length; return [n({vol_k: null}), n({vol_k: null, feed_from: FREE[5][0]}), n({feed_from: FREE[5][0]}), (livePxT -= 21000, n({}))]", FREE=self.FREE, LIVE=self.LIVE)
        self.assertEqual(got, [8, 5, 13, 8])                                                                  # no share known: it ends with the exchange's volume

    def test_an_evening_begins_anew_in_the_live_minutes(self):
        free = [[OPEN - 7200 + 60 * i, 200, 201, 199, 200, 50] for i in range(5)]
        got = run("livePx = {NQ: {price: 1, candles: LIVE}}; livePxT = Date.now(); const h = {tf: '1m', candles: FREE, vol_k: 1, _starts: [0]}; return hmVwapOf(h, hmTail(h))",
                  FREE=free, LIVE=[[OPEN + 60 * i, 100, 103, 97, 100, True, 5] for i in range(3)])
        self.assertEqual([p.get("value") for p in got], [200] * 5 + [None, 100, 100])

    def test_a_whole_live_minute_does_not_shrink_to_yahoos_half(self):
        have = "livePx = {NQ: {price: 5, candles: LIVE}}; livePxT = Date.now(); const h = {tf: '1m', candles: FREE, last: [LAST, 101]};"
        free, live = [[OPEN, 100, 101, 100, 101, 5]], [[OPEN, 100, 110, 90, 105, True, 9], [OPEN + 60, 105, 106, 104, 105, True, 9]]
        go = lambda live, size=1: run(have + f"return estBars({size} === 1 ? h : hmGroup(h, {size}))", FREE=free, LIVE=live, LAST=OPEN + 20)
        self.assertEqual(go(live), [[OPEN, 100, 110, 90, 105, 1], [OPEN + 60, 105, 106, 104, 105, 1]])
        self.assertEqual(go(live, 5), [[OPEN, 100, 110, 90, 105, 1]])
        self.assertEqual(go([[*live[0][:5], False], live[1]]), [[OPEN + 60, 105, 106, 104, 105, 1]])          # heard in part itself: Yahoo's stays

    def test_a_look_back_stands_at_the_last_minute_that_had_closed(self):
        """In a session the free candles end ten minutes ago: until 1 Jan 2027 a step back of two minutes showed the price of ten minutes ago."""
        src = "const CK_ETF = {NQ: 'QQQ'}; " + piece("const ckBar = ", "}); };") + "\n" + line("const ckEst ") + "\n" + line("const ckThen ") + "\n"
        go = lambda at: run(src + "livePx = {NQ: {price: 5, candles: LIVE}}; livePxT = Date.now(); ckHm = {_key: 'NQ', tf: '1m', candles: FREE, last: null}; ckReplay = AT; return ckThen({...ckHm, candles: FREE.filter(c => c[0] + 60 <= AT)}, 'NQ')",
                            FREE=[[OPEN, 1, 2, 0, 1.25, 5], [OPEN + 60, 1, 2, 0, 1.5, 5]], LIVE=[[OPEN + 120, 1, 2, 0, 1.75, True, 5], [OPEN + 180, 1, 2, 0, 2, False, 0]], AT=at)
        yahoo = "Yahoo 1-min bar, delayed"
        self.assertEqual([list(go(OPEN + s).values()) for s in (60, 120, 179, 180, 240, 900)],
                         [[1.25, (OPEN + 60) * 1000, yahoo], *[[1.5, (OPEN + 120) * 1000, yahoo]] * 2, [1.75, (OPEN + 180) * 1000, "the live feed's 1-min bar"], *[[2, (OPEN + 240) * 1000, "1-min bar estimated from QQQ"]] * 2])


class Around(unittest.TestCase):
    def test_every_size_has_its_button_and_its_command(self):
        from tests.test_cockpit import HTML
        head = lambda i: HTML.split(f'id="{i}"', 1)[1].split("</div>", 1)[0]
        self.assertEqual([x.split('"')[0] for x in head("ckTfs").split('data-k="')[1:]], ["1m", "2m", "3m", "5m", "15m"])
        self.assertEqual([x.split('"')[0] for x in head("drTfs").split('data-k="')[1:]], ["1m", "5m"])
        self.assertIn('...["1M", "2M", "3M", "5M", "15M"].map(c => ({code: c,', JS)
        self.assertIn('const CK_TF = ["1m", "2m", "3m", "5m", "15m"], DR_TF = ["1m", "5m"];', JS)

    def test_a_window_of_its_own_follows_the_page(self):
        self.assertIn('else if(e.key === "gex.cktf" || e.key === "gex.drtf"){ ckTfRead(); CKC.reset(); if(data) renderCockpit(); }', JS)


if __name__ == "__main__":
    unittest.main()
