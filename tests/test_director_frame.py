"""Director's camera (dashboard/js/director-frame.js), run in node on made-up numbers: how much of the day and which levels its picture holds.

29 Dec 2026, the owner's recording: at the reopen a few candles filled the picture for an hour, and C3, P1 and P3 stood on TradingView but not on Director."""
import shutil
import unittest

from tests import test_director as told      # its helpers: the story and the painter, run in node


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Frame(unittest.TestCase):
    run_js, painted = told.Story.run_js, told.InThePage.painted

    def test_a_scene_of_a_few_minutes_has_the_candles_before_it(self):
        """29 Dec 2026, the owner's recording: at the reopen three candles filled the picture, and for an hour they were too wide to read."""
        got = self.run_js("""const A = 1000, bars = flat(200, 1000, A), before = flat(300, 1002, A - 360), o = {a: A * M, z: (A + 900) * M, bars, steps: [step(A, {C1: 1040}), step(A + 5, {C1: 1040})]}, S = scene({...o, before});
            const see = (S, m, x = {least: 110}) => { const f = drFrame(S, {kind: "wide"}, (A + m) * M, null, null, .2, undefined, 1, 400, [], undefined, x); return [Math.round(A + m - f.t0 / M), Math.round((f.t1 - f.t0) / M)]; };
            return [S.lead.gap / M, S.lead.bars.length, S.lead.bars.at(-1).t / M, see(S, 3), see(S, 60), see(S, 180), see(scene(o), 3), see(S, 3, {}), [A - 1, A - 61, A].map(m => drOwnTime(S, m * M) / M), [A - 70, A - 30, A + 2].map(m => { const t = drSpotOf(S, m * M); return t && t / M; }), S.visits.length, drVwap(S, (A + 5) * M)]""")
        self.assertEqual(got[:3], [60, 300, 999])                      # the hour of rest is left out: the last candle before it stands beside the first after it
        self.assertEqual(got[3:6], [[110, 138], [110, 138], [183, 229]])      # the same size of candle from the first minute on; later the whole scene, as before
        self.assertEqual(got[6], [6, 138])                             # no candles before it: the few stand at the left, none wider
        self.assertEqual(got[7], [6, 33])                              # what it was: 3 minutes in a picture of 33
        self.assertEqual(got[8], [939, 879, 1000])                     # the clock above them is their own
        self.assertEqual(got[9], [990, None, 1002])                    # and a release stands at its own candle, or nowhere if it came in the rest
        self.assertEqual(got[10:], [0, None])                          # they are no part of the scene: no visit, no VWAP

    def test_no_candles_of_another_contract_and_a_hole_of_minutes_stays(self):
        got = self.run_js("""const b = (n, p, end) => flat(n, p, end - n); return [drLead(b(50, 1000, 940), 1000 * M, 100, 1079), drLead(b(50, 1000, 940), 1000 * M, 100, 1081), drLead(b(50, 1000, 988), 1000 * M, 100, 1000), drLead([], 1000 * M, 100, null)].map(l => [l.bars.length, l.gap / M])""")
        self.assertEqual(got, [[50, 60], [0, 0], [50, 0], [0, 0]])

    def test_a_close_shot_is_no_closer_than_its_candles_allow(self):
        got = self.run_js("""const S = scene({bars: flat(300, 1000), steps: [step(0, {C1: 1000}), step(5, {C1: 1000})]}), s = {kind: "level", k: "C1"};
            return [{}, {near: 60}].map(x => { const f = drFrame(S, s, 200 * M, null, null, .25, undefined, 1, Infinity, [], undefined, x); return [200 - f.t0 / M, Math.round((f.t1 - f.t0) / M)]; })""")
        self.assertEqual(got, [[32, 43], [60, 80]])

    def test_the_first_levels_are_in_the_picture_while_the_candles_stay_readable(self):
        """The same day: only the nearest level above and below was in the picture. em is 100, the candles span 40: the picture may span 130."""
        got = self.run_js("""const bars = flat(60, 1000).map((b, i) => i === 30 ? bar(i, 1000, 1020, 980, 1000) : b), lv = {C1: 1030, C2: 1075, C3: 1200, P1: 960, P2: 948, P4: 941, P3: 800}, S = scene({bars, steps: [step(0, lv), step(5, lv)]});
            const see = all => { const f = drFrame(S, {kind: "wide"}, 50 * M, null, null, .2, undefined, 1, 400, [], undefined, {least: 40, all}); return [f.lo, f.hi]; }; return [see(false), see(true)]""")
        self.assertEqual(got, [[960, 1030], [948, 1075]])              # C3 and P3 are too far away: named at the edge. P4 alone makes no room

    def test_every_level_outside_the_picture_is_named_at_its_edge(self):
        got = self.run_js("""const l = (v, first = false, wide = 50) => ({v, first, wide}), list = [l(1100), l(1060), l(1300, true), l(900, true), l(950), l(800, true)];
            return [1000, 160, 110, 0].map(w => drEdge(list, 1000, w).map(r => r.map(l => l.v)))""")
        self.assertEqual(got[0], [[1060, 1100, 1300], [950, 900, 800]])      # the nearest first
        self.assertEqual(got[2], [[1060, 1300], [900, 800]])           # too narrow for all: the first levels stay
        self.assertEqual(got[3], [[], []])

    def test_each_level_is_drawn_or_named_at_the_edge(self):
        """29 Dec 2026: C2, C3, P1 and P3 stood on TradingView and nowhere on Director, whose picture ended below and above them."""
        got = self.painted("""
        const lv = {CW: 1200, C1: 1040, C2: 1200, C3: 1100, P1: 957, P2: 930, P3: 800, P4: 990, C6: 1010, P6: 1010}, sh = {C1: 30, C2: 9, C3: 7, C6: 2, P1: 5, P2: 4, P3: 3, P4: 2, P6: 2.5}, S = scene({vwName: "VWAP", bars: flat(60, 1000), steps: [step(0, lv), step(5, lv)]}), t = 50 * M;
        drShoot(cx, 900, 440, {t0: 0, t1: 70 * M, p0: 960, p1: 1060}, {S, s: {kind: "wide"}, t, lv, shares: sh, more: drMore(S, t, lv, t, sh), cap: 100, clear: 34, rim: 18, size: 1, asof: 0, at: t}, {});
        console.log(JSON.stringify(calls.filter(c => c[0] === "fillText" && !/^[0-9]+$/.test(c[1])).map(c => [c[1], Math.round(c[3])])));""")
        self.assertEqual({w for w, _ in got}, {"C1  1040", "P1  957", "P4  990", "C6, P6  1010", "\u2191", "C3  1100", "Call wall, C2  1200", "\u2193", "P2  930", "P3  800"})
        rows = {w: y for w, y in got}
        self.assertEqual(rows["\u2191"], rows["C3  1100"])
        self.assertEqual(rows["\u2193"], rows["P3  800"])
        self.assertLess(rows["C3  1100"], 46)
        self.assertGreater(rows["P3  800"], rows["P1  957"])
