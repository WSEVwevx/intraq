"""Director (dashboard/js/director.js), the Cockpit's film of the day: what it cuts its shots from, run in node on made-up numbers.

A level's place comes from readings five minutes apart, a visit from the one-minute candles, the VWAP's side from the candles that had
closed. tests/test_browser.py counts the same again in Python from the app's own answers, for a whole made-up day on the page."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DR = (ROOT / "dashboard" / "js" / "director.js").read_text(encoding="utf-8")
STORY = DR.split("// ---------- Director: the story", 1)[1].split("\n", 1)[1].split("// ---------- Director: the picture", 1)[0]
HELP = """
const M = 60e3, bar = (i, o, h, l, c, vw) => ({t: i * M, o, h, l, c, vw}), flat = (n, p, from = 0) => Array.from({length: n}, (_, i) => bar(from + i, p, p + 1, p - 1, p));
const step = (i, levels, sigma = 100) => ({t: i * M, levels, sigma, regime: "POSITIVE", asof: ""});
const scene = o => drScene({id: "x", kind: "day", a: 0, z: 390 * M, done: false, moves: [], ...o});
const told = S => S.shots.map(s => [s.kind, s.k || "", s.start / M, s.end == null ? null : s.end / M]);
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Story(unittest.TestCase):
    def run_js(self, body):
        js = STORY + HELP + "\nconsole.log(JSON.stringify((() => {" + body + "})()));"
        return json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)

    def test_it_needs_nothing_of_the_page(self):
        self.assertEqual(re.findall(r"\b(?:document|window|market|data|ckReplay|Date\.now)\b", re.sub(r"//[^\n]*", "", STORY)), [])

    def test_a_level_moved_only_when_two_readings_agree(self):
        got = self.run_js("""const C = [1000, 1000, 1040, 1000, 1000.1, 1050, 1050, 1050], S = scene({bars: flat(40, 900), steps: C.map((v, i) => step(i * 5, {C1: v}))});
            return [S.moves.map(m => [m.k, m.from, m.to, m.t / M, m.known / M]), S.runs.C1.map(r => [r.v, r.t / M]), drPlace(S, "C1", 12 * M), drPlace(S, "C1", 22 * M), drPlace(S, "C1", 26 * M)]""")
        self.assertEqual(got[0], [["C1", 1000.1, 1050, 25, 30]])      # 1040 stood for one reading; 1000 to 1000.1 is the futures ratio's step
        self.assertEqual(got[1], [[1000.1, 0], [1050, 25]])
        self.assertEqual(got[2:], [1000, 1000.1, 1050])               # the odd reading at minute 10 is never shown as a place

    def test_the_apps_own_minute_and_reason_of_a_move(self):
        got = self.run_js("""const S = scene({bars: flat(40, 1000), steps: [0, 5, 10, 15, 20].map(i => step(i, {CW: i < 15 ? 1080 : 1040})),
            moves: [{t: 12 * M, what: "CW", frm: 1080, to: 1040, why: "x"}, {t: 12 * M, what: "PW", frm: 1, to: 1040}, {t: 2 * M, what: "CW", frm: 1080, to: 1040}, {t: 13 * M, what: "CW", frm: 1080, to: 1060}]});
            return [S.moves[0].said, S.runs.CW[1].t / M, drPlace(S, "CW", 11 * M), drPlace(S, "CW", 13 * M)]""")
        self.assertEqual(got[0], {"t": 720000, "what": "CW", "frm": 1080, "to": 1040, "why": "x"})      # its own level, near it in time, to the same price
        self.assertEqual(got[1:], [12, 1080, 1040])                   # it stands there from that minute, not from the reading at 15

    def test_a_visit_ends_after_ten_minutes_without_a_touch(self):
        got = self.run_js("""const touch = new Set([5, 12, 23, 40]), bars = flat(60, 990).map((b, i) => touch.has(i) ? bar(i, 990, 1001, 989, 990) : b);
            const S = scene({bars, steps: [step(0, {C1: 1000}), step(5, {C1: 1000})]});
            return [S.visits.map(v => [v.k, v.at.map(x => x / M), v.up, v.n]), drSeen(S, 12 * M).map(v => v.at.map(x => x / M))]""")
        self.assertEqual(got[0], [["C1", [5, 12], True, 1], ["C1", [23], True, 2], ["C1", [40], True, 3]])      # 12 to 23 is eleven minutes
        self.assertEqual(got[1], [[5]])                               # a picture of minute 12 knows the candles that began before it

    def test_the_camera_goes_close_at_a_level_and_wide_when_price_has_left_it(self):
        got = self.run_js("""const bars = flat(60, 990).map((b, i) => i === 20 ? bar(i, 990, 1001, 989, 990) : b);
            return told(scene({bars, steps: [step(0, {C1: 1000}), step(5, {C1: 1000})]}))""")
        self.assertEqual(got, [["wide", "", 0, 20], ["level", "C1", 20, 34], ["wide", "", 34, None]])      # 14 quiet minutes after the touch
        far = self.run_js("""const bars = flat(60, 960).map((b, i) => i === 20 ? bar(i, 990, 1001, 980, 985) : b);
            return told(scene({bars, steps: [step(0, {C1: 1000}), step(5, {C1: 1000})]}))""")
        self.assertEqual(far, [["wide", "", 0, 20], ["level", "C1", 20, 25], ["wide", "", 25, None]])      # five, when price is well away

    def test_a_moved_wall_near_price_gets_a_shot_and_a_far_one_does_not(self):
        body = """const S = scene({bars: flat(60, 1000), steps: [0, 5, 10, 15, 20, 25].map(i => step(i, {CW: i < 15 ? %s : %s}))}); return told(S)"""
        self.assertEqual(self.run_js(body % (1080, 1040)), [["wide", "", 0, 20], ["move", "CW", 20, 27], ["wide", "", 27, None]])      # known at 20, seven minutes long
        self.assertEqual(self.run_js(body % (1180, 1140)), [["wide", "", 0, None]])      # over 0.6 of the day's move away

    def test_the_minute_a_level_moves_away_no_longer_shows_it_as_met(self):
        # 27 Dec 2026, found on Thursday's NQ: at 9:38, the minute the call wall moved, the replay named the new price with the old one's visit
        got = self.run_js("""const S = scene({bars: flat(40, 1000), steps: [0, 5, 10, 15, 20].map(i => step(i, {CW: i < 10 ? 1000 : 1200}))});
            return [9, 10, 11].map(m => { const s = drShotAt(S, m * M); return [s.kind, s.k === "CW" ? s.run === drAt(S.runs.CW, m * M) : null]; })""")
        self.assertEqual(got, [["level", True], ["wide", None], ["wide", None]])

    def test_no_close_shot_is_shorter_than_four_minutes(self):
        got = self.run_js("""let p = 1000, x = 7; const rnd = () => (x = x * 16807 %% 2147483647) / 2147483647, bars = [];
            for(let i = 0; i < 390; i++){ const o = p, c = p += (rnd() - .5) * 16; bars.push(bar(i, o, Math.max(o, c) + rnd() * 5, Math.min(o, c) - rnd() * 5, c)); }
            const lv = i => ({CW: 1040 - 10 * (i %% 7 > 3), C1: 1015 + 8 * (i %% 11 > 5), C2: 1022, P1: 985 - 6 * (i %% 9 > 4), PW: 960, ZG: 1003 + i / 9});
            const S = scene({bars, done: true, steps: Array.from({length: 78}, (_, i) => step(i * 5, lv(i)))});
            return S.shots.map((s, i) => [s.kind, s.start / M, s.end == null ? null : s.end / M, s.still / M])""".replace("%%", "%"))
        self.assertGreater(len(got), 12)
        for (kind, start, end, still), after in zip(got, got[1:] + [None]):
            self.assertLess(start, still)                                # each picture is of a time inside its own shot
            if end is not None:
                self.assertLessEqual(still, end)
                self.assertEqual(end, after[1])                          # one shot ends where the next begins
            if after and (kind == "move" or kind == "level" and after[0] != "wide"):      # a level that moves away ends its shot at once
                self.assertGreaterEqual(end - start, 4)
        self.assertEqual((got[-1][0], got[-1][3]), ("wide", 390))         # the close

    def test_levels_at_one_price_are_one_line(self):
        got = self.run_js("""const S = scene({bars: flat(9, 1000), steps: [step(0, {CW: 1040, C1: 1040.1, C2: 1060, Ab1: 1060})]});
            return [drLevels(S, 3 * M), drLevels(S, 3 * M, {C1: 1010, PW: 990})]""")
        self.assertEqual(got[0], [{"k": "CW", "v": 1040, "also": ["C1"]}, {"k": "C2", "v": 1060, "also": ["Ab1"]}])
        self.assertEqual(got[1], [{"k": "PW", "v": 990, "also": []}, {"k": "C1", "v": 1010, "also": []}])      # now: the ladder's own reading

    def test_the_weaker_ranks_are_in_the_picture_without_a_shot_of_their_own(self):
        got = self.run_js("""const lv = i => ({C1: 1040, C3: i < 20 ? 1020 : 1030, C4: i < 20 ? 1030 : 1020, P3: 1040.1, P4: i < 10 ? 960 : 970});
            const S = scene({bars: flat(40, 1020), steps: [0, 5, 10, 15, 20, 25, 30].map(i => step(i, lv(i)))}), see = l => l.map(x => [x.k, x.v, x.since / M]);
            return [told(S), see(drMore(S, 33 * M)), see(drMore(S, 7 * M)), see(drMore(S, 33 * M, {C1: 1020, C3: 1055, P4: 970, regime: "POSITIVE", ZG: null}, 31 * M)), S.moves.length, S.visits.length]""")
        self.assertEqual(got[0], [["wide", "", 0, None]])               # price stood on C3 all along, and names were traded at 20
        self.assertEqual(got[1], [["C3", 1030, 0], ["C4", 1020, 0], ["P4", 970, 10]])      # `since` is the price's, not the name's; P3 stands where C1 does
        self.assertEqual(got[2], [["C3", 1020, 0], ["C4", 1030, 0], ["P4", 960, 0]])       # nothing of a later reading
        self.assertEqual(got[3], [["C3", 1055, 31], ["P4", 970, 10]])   # the ladder's own reading, one price of it new
        self.assertEqual(got[4:], [0, 0])

    def test_which_side_of_the_vwap_and_since_when(self):
        got = self.run_js("""const S = {bars: [[10, 11], [12, 11], [13, 11], [11, 11], [10, 11], [9, null]].map(([c, vw], i) => bar(i, c, c, c, c, vw))};
            return [1, 2, 3, 4, 5, 6].map(m => drVwap(S, m * M)).map(v => v && [v.v, v.side, v.since && v.since / M])""")
        self.assertEqual(got, [[11, -1, None], [11, 1, 2], [11, 1, 2], [11, 1, 2], [11, -1, 5], [11, -1, 5]])      # a close at it changes nothing
        self.assertIsNone(self.run_js("return drVwap({bars: [bar(0, 1, 1, 1, 1, 1)]}, 30e3)"))                 # that candle had not closed

    def test_a_candle_of_several_minutes_holds_no_later_one(self):
        got = self.run_js("""const bars = [[1, 5, 0, 4], [4, 9, 3, 8], [8, 8, 2, 3], [3, 4, 1, 2]].map((x, i) => bar(9 + i, ...x));
            return [drCandles(bars, 5, 12 * M), drCandles(bars, 5, 13 * M)].map(l => l.map(c => [c.t / M, c.o, c.h, c.l, c.c]))""")
        self.assertEqual(got[0], [[5, 1, 5, 0, 4], [10, 4, 9, 2, 3]])   # on the clock's marks: 9:09 belongs to 9:05
        self.assertEqual(got[1], [[5, 1, 5, 0, 4], [10, 4, 9, 1, 2]])

    def test_price_and_the_level_are_in_the_picture_with_room_for_the_names(self):
        got = self.run_js("""const bars = flat(60, 990).map((b, i) => i === 20 ? bar(i, 990, 1001, 989, 990) : b), S = scene({bars, steps: [step(0, {C1: 1000, PW: 950}), step(5, {C1: 1000, PW: 950})]});
            return [18, 25, 50].map(m => { const s = drShotAt(S, m * M), f = drFrame(S, s, m * M); return [s.kind, f.p0 < 989 && f.p1 > 1001, (f.t1 - m * M) / (f.t1 - f.t0)]; })""")
        self.assertEqual([x[0] for x in got], ["wide", "level", "wide"])
        for kind, inside, free in got:
            self.assertTrue(inside)
            self.assertGreaterEqual(round(free, 3), .17 if kind == "wide" else .25)

    def test_bigger_candles_are_seen_from_further_back(self):
        # the owner, 28 Dec 2026: 1 or 5 minutes. fit: the most minutes a wide shot has room for; the spike at minute 50 counts only where it is in view
        got = self.run_js("""const at = {50: 1100, 500: 1001}, bars = flat(600, 990).map((b, i) => at[i] ? bar(i, 990, at[i], 989, 990) : b), S = scene({z: 1200 * M, bars, steps: [step(0, {C1: 1000}), step(5, {C1: 1000})]});
            const see = (m, n, fit) => { const s = drShotAt(S, m * M), f = drFrame(S, s, m * M, null, null, undefined, undefined, n, fit); return [s.kind, m - f.t0 / M, f.p0 < 989 && f.p1 > 1000, f.p1 > 1100]; };
            return [see(506, 1, 400), see(506, 5, 2000), see(490, 1, 300), see(490, 5, 1500), see(490)];""")
        self.assertEqual(got, [["level", 32, True, False], ["level", 128, True, False], ["wide", 300, True, False], ["wide", 493, True, True], ["wide", 493, True, True]])

    def test_the_camera_stands_still_while_its_picture_works(self):
        got = self.run_js("""const f = {t0: 0, t1: 100, p0: 0, p1: 100, lo: 20, hi: 80}, now = 80;
            return [{}, {hi: 99}, {hi: 101}, {t0: 15}, {p0: 30, p1: 100}, {t1: 130}].map(x => !!drHolds(f, {...f, ...x}, now))""")
        self.assertEqual(got, [True, True, False, False, False, False])


class InThePage(unittest.TestCase):
    def test_the_chart_loads_only_when_it_is_asked_for(self):
        ck = (ROOT / "dashboard" / "js" / "cockpit.js").read_text(encoding="utf-8")
        self.assertIn("if(!ckOn() && !(await needCharts()))", ck)
        self.assertIn("window.LightweightCharts && !ckOn()){", ck)

    def test_the_command_bar_and_a_key_open_both(self):
        sh = (ROOT / "dashboard" / "js" / "shell.js").read_text(encoding="utf-8")
        for code, view in (("DIRECTOR", "director"), ("PRICE", "chart")):
            self.assertRegex(sh, rf'code: "{code}", desc: "[^"]+", run: \(\) => ckSetView\("{view}"\)')
        self.assertIn('e.key === "V") && page === "cockpit") ckSetView();', sh)


if __name__ == "__main__":
    unittest.main()
