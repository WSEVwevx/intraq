"""Director (dashboard/js/director.js), the Cockpit's film of the day: what it cuts its shots from, run in node on made-up numbers.

A level's place comes from readings five minutes apart, a visit from the one-minute candles, the VWAP's side from the candles that had
closed. tests/test_browser_day.py counts the same again in Python from the app's own answers, for a whole made-up day on the page."""
import json
import random
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.util import cockpit_js

ROOT = Path(__file__).resolve().parents[1]
DR, WATCH, FRAME = ((ROOT / "dashboard" / "js" / f).read_text(encoding="utf-8") for f in ("director.js", "watch.js", "director-frame.js"))
STORY = DR.split("// ---------- Director: the story", 1)[1].split("\n", 1)[1].split("// ---------- Director: the picture", 1)[0] + FRAME
LADDER = (ROOT / "dashboard" / "js" / "cockpit-ladder.js").read_text(encoding="utf-8")      # which levels are one line: the ladder says
JOIN = "const THIN = 0.05;\n" + next(x for x in LADDER.splitlines() if x.startswith("const CK_ORDER")) + "\nfunction lvJoin(" + LADDER.split("\nfunction lvJoin(", 1)[1].split("\n}\n", 1)[0] + "\n}\n"
HELP = JOIN + """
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

    def test_one_odd_reading_is_no_move(self):
        got = self.run_js("""const C = [1000, 1000, 1040, 1000, 1000.1, 1050, 1050, 1050], S = scene({bars: flat(40, 900), steps: C.map((v, i) => step(i * 5, {C1: v}))});
            return [S.moves.map(m => [m.k, m.from, m.to, m.t / M, m.known / M]), S.runs.C1.map(r => [r.v, r.t / M]), drPlace(S, "C1", 12 * M), drPlace(S, "C1", 22 * M), drPlace(S, "C1", 26 * M)]""")
        self.assertEqual(got[0], [["C1", 1000.1, 1050, 25, 30]])      # 1040 stood for one reading; 1000 to 1000.1 is the futures ratio's step
        self.assertEqual(got[1], [[1000.1, 0], [1050, 25]])
        self.assertEqual(got[2:], [1000, 1000.1, 1050])               # the odd reading at minute 10 is never shown as a place

    def test_a_level_that_drifts_is_shown_where_it_is(self):
        """28 Dec 2026: zero gamma moved a little at every reading, no two agreed, and Director drew it where it had been in the morning."""
        got = self.run_js("""const Z = [1000, 990, 981, 970, 962, 950, 1010, 941], S = scene({bars: flat(45, 900), steps: Z.map((v, i) => step(i * 5, {ZG: v}))});
            return Z.map((v, i) => drPlace(S, "ZG", (i * 5 + 1) * M))""")
        self.assertEqual(got, [1000, 990, 981, 970, 962, 950, 1010, 1010])      # each reading's own, but for the last: nothing says yet that it is no odd one

    def test_a_calculation_counts_once_and_from_its_own_minute(self):
        """28 Dec 2026, 3:30 AM: "it stood there until 3:35 AM". The steps lie on the five-minute clock, and at night the same calculation stands behind six of them."""
        at = lambda m: f"1970-01-01T00:{m:02d}:12+00:00"
        steps = [{"t": m * 60000, "asof": at(0 if m < 30 else 30), "levels": {"C1": 1000 if m < 30 else 1050}, "sigma": 100} for m in range(0, 60, 5)]
        got = self.run_js(f"""const T = drCalcs({json.dumps(steps)}), S = scene({{bars: flat(70, 900), steps: T}}), again = scene({{bars: flat(70, 900), steps: [...T, {{...T[1], t: 60 * M}}]}});
            return [T.map(s => s.t / 1000), S.moves, again.moves.map(m => [m.t / 1000, m.known / M])]""")
        self.assertEqual(got[0], [12, 1812])                          # two calculations, each at the second it was made
        self.assertEqual(got[1:], [[], [[1812, 60]]])                 # one reading is not a move yet, however long it has stood; the next one makes it one

    def test_since_when_a_level_has_stood_at_a_price(self):
        got = self.run_js("""const s = [step(0, {C1: 1000}), step(5, {P2: 1000.1, C1: 1050}), step(10, {C1: 1050}), step(15, {C3: 1000}), step(20, {C3: 1000})];
            return [[1000, 7], [1000, 12], [1000, 40], [1050, 12], [1050, 40], [990, 40]].map(([v, t]) => { const x = drSince(s, v, t * M); return x == null ? null : x / M; })""")
        self.assertEqual(got, [0, None, 15, 5, None, None])           # under whatever name; gone in one reading: it starts anew

    def test_the_apps_own_minute_and_reason_of_a_move(self):
        got = self.run_js("""const S = scene({bars: flat(40, 1000), steps: [0, 5, 10, 15, 20].map(i => step(i, {CW: i < 15 ? 1080 : 1040})),
            moves: [{t: 12 * M, what: "CW", frm: 1080, to: 1040, why: "x"}, {t: 12 * M, what: "PW", frm: 1, to: 1040}, {t: 2 * M, what: "CW", frm: 1080, to: 1040}, {t: 13 * M, what: "CW", frm: 1080, to: 1060}]});
            return [S.moves[0].said, S.runs.CW[1].t / M, drPlace(S, "CW", 11 * M), drPlace(S, "CW", 13 * M)]""")
        self.assertEqual(got[0], {"t": 720000, "what": "CW", "frm": 1080, "to": 1040, "why": "x"})      # its own level, near it in time, to the same price
        self.assertEqual(got[1:], [12, 1080, 1040])                   # it stands there from that minute, not from the reading at 15
        drift = self.run_js("""const S = scene({bars: flat(40, 1000), steps: [0, 5, 10, 15, 20].map(i => step(i, {ZG: i < 15 ? 1080 : 1040})), moves: [{t: 12 * M, what: "ZG", frm: 1090, to: 1040, since: 2 * M}]});
            return [S.moves.length, S.moves[0].said ?? null]""")
        self.assertEqual(drift, [1, None])                            # a drift over several readings: "it stood at 1,090 until 12" would be wrong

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
            return [drLevels(S, 3 * M), drLevels(S, 3 * M, {C1: 1010, PW: 990})].map(L => L.map(({k, v, also}) => ({k, v, also})))""")
        self.assertEqual(got[0], [{"k": "CW", "v": 1040.1, "also": ["C1"]}, {"k": "C2", "v": 1060, "also": ["Ab1"]}])      # at C1's price, as on the ladder
        self.assertEqual(got[1], [{"k": "PW", "v": 990, "also": []}, {"k": "C1", "v": 1010, "also": []}])      # now: the ladder's own reading

    def test_the_heaviest_line_of_all_expiries_has_shots_of_its_own(self):
        """The owner's plan of 28 Dec 2026. Where it stands comes from the level watch's list of the lines that had the name, in epoch seconds."""
        got = self.run_js("""const bars = flat(90, 990).map((b, i) => [20, 60].includes(i) ? bar(i, 990, 1001, 989, 990) : i === 40 ? bar(i, 990, 991, 974, 990) : b), at = (m, v) => [m * 60, v];
            const S = scene({bars, steps: [step(0, {C1: 1100}), step(5, {C1: 1100})], named: [[at(-90, 940)], [at(-60, 999.8), at(-30, 1000), at(25, 1000.1)], [at(35, 975)], [at(50, 1000)]]});
            const one = scene({bars, steps: [step(0, {C1: 1000}), step(5, {C1: 1000})], named: [[at(-60, 1000)]]});
            return [told(S), S.runs.heavy.map(r => [r.v, r.pts.map(p => [p[0] / M, p[1]])]), [10, 30, 36, 55].map(m => drPlace(S, "heavy", m * M)), told(one).filter(s => s[1] === "heavy"), drLevels(one, 30 * M).map(({k, v, also}) => ({k, v, also}))]""")
        self.assertEqual([s for s in got[0] if s[0] == "level"], [["level", "heavy", 20, 34], ["level", "heavy", 40, 45], ["level", "heavy", 60, 74]])
        self.assertEqual(got[1], [[1000.1, [[0, 1000], [25, 1000.1]]], [975, [[35, 975]]], [1000, [[50, 1000]]]])      # one that had lost the name before the scene is not in it
        self.assertEqual(got[2], [1000, 1000.1, 975, 1000])           # each minute's own, never a later one
        self.assertEqual(got[3:], [[], [{"k": "C1", "v": 1000, "also": ["heavy"]}]])      # where a level with a name stands the shot is that level's

    def test_a_line_that_lost_the_name_to_none_leaves_the_picture(self):
        got = self.run_js("""const bars = flat(60, 990).map((b, i) => i >= 20 && i < 30 ? bar(i, 990, 1001, 989, 990) : b), S = scene({bars, steps: [step(0, {C1: 1100}), step(5, {C1: 1100})], named: [[[0, 1000], [25 * 60, null]]]});
            return [told(S), drPlace(S, "heavy", 24 * M), drPlace(S, "heavy", 26 * M), drLevels(S, 26 * M).map(l => l.k), told(scene({bars, steps: [step(0, {C1: 1100})]})).length]""")
        self.assertEqual(got, [[["wide", "", 0, 20], ["level", "heavy", 20, 25], ["wide", "", 25, None]], 1000, None, ["C1"], 1])      # and a copy without the watch has no such shot

    def test_the_weaker_ranks_are_in_the_picture_without_a_shot_of_their_own(self):
        got = self.run_js("""const lv = i => ({C1: 1040, C3: i < 20 ? 1020 : 1030, C4: i < 20 ? 1030 : 1020, P3: 1040.1, P4: i < 10 ? 960 : 970});
            const S = scene({bars: flat(40, 1020), steps: [0, 5, 10, 15, 20, 25, 30].map(i => step(i, lv(i)))}), see = l => l.map(x => [x.k, x.v, x.since / M]);
            return [told(S), see(drMore(S, 33 * M)), see(drMore(S, 7 * M)), see(drMore(S, 33 * M, {C1: 1020, C3: 1055, P4: 970, regime: "POSITIVE", ZG: null}, 31 * M)), S.moves.length, S.visits.length]""")
        self.assertEqual(got[0], [["wide", "", 0, None]])               # price stood on C3 all along, and names were traded at 20
        self.assertEqual(got[1], [["C3", 1030, 0], ["C4", 1020, 0], ["P4", 970, 10]])      # `since` is the price's, not the name's; P3 stands where C1 does
        self.assertEqual(got[2], [["C3", 1020, 0], ["C4", 1030, 0], ["P4", 960, 0]])       # nothing of a later reading
        self.assertEqual(got[3], [["C3", 1055, 31], ["P4", 970, 10]])   # the ladder's own reading, one price of it new
        self.assertEqual(got[4:], [0, 0])

    def test_a_weaker_rank_beside_a_level_is_that_level_as_on_the_ladder(self):
        """29 Dec 2026: Director drew P3 a hair from the flip, while the ladder and TradingView showed both as one level."""
        got = self.run_js("""const see = lv => drMore(scene({bars: flat(9, 5010), steps: [step(0, lv)]}), 3 * M).map(x => [x.k, x.v]);
            return [see({flip: 5000, P3: 4998.6, P4: 4990}), see({flip: 5000, P3: 4998.4})]""")
        self.assertEqual(got, [[["P4", 4990]], [["P3", 4998.4]]])

    def test_a_line_stands_at_the_strike_whose_share_it_shows(self):
        """29 Dec 2026: with C2 beside it, zero gamma's line was as thick as C2's share at zero gamma's price. Visits and shots keep each level's own (made-up prices)."""
        got = self.run_js("""const S = scene({bars: [...flat(5, 5010), ...flat(9, 5001.5, 5)], steps: [{...step(0, {ZG: 5001.5, C2: 5000, C1: 5050, PW: 4950, P3: 4951}), shares: {C1: 30, C2: 12, P3: 4}}]});
            return [drLevels(S, 9 * M).map(l => [l.k, l.v, l.also, l.own.ZG ?? null]), drMore(S, 9 * M), S.visits.filter(v => v.k === "ZG").map(v => v.v)]""")
        self.assertEqual(got, [[["PW", 4951, ["P3"], None], ["C1", 5050, [], None], ["ZG", 5000, ["C2"], 5001.5]], [], [5001.5]])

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

    def test_the_finish_lines_are_those_of_the_shots_own_visit(self):
        got = self.run_js("""const v = (price, at, end, more) => ({price, at, end, ...more}), s = {start: 1000e3};
            const x = {visits: [v(1000, 700, 750), v(1000, 850, null, {heavy: 1}), v(1040, 990, null)], tests: [v(1000, 990, 1200, {names: ["C1"]}), v(1060, 600, 1100, {names: ["CW"]}), v(1080, 600, 900, {names: ["PW"]})]};
            const f = (...a) => { const r = drFinish(...a); return r && [r.price, r.at, !!r.heavy]; };
            return [f(x, s, 1000.1), f(x, s, 1060), f(x, s, 1080), f(x, s, 1020), f(null, s, 1000), f({visits: [], tests: [v(1000, 1500, null)]}, s, 1000, 1400e3)]""")
        self.assertEqual(got[0], [1000, 850, True])                    # still open when the shot began, and a heavy line's before a named level's
        self.assertEqual(got[1], [1060, 600, False])                   # decided only after the shot began
        self.assertEqual(got[2:], [None, None, None, None])            # over before it, at another price, no answer, and a visit after the shot

    def test_a_close_shot_holds_both_finish_lines(self):
        got = self.run_js("""const S = scene({bars: flat(60, 1000), steps: [step(0, {C1: 1000}), step(5, {C1: 1000})]}), t = 25 * M, s = {...drShotAt(S, t), kind: "level", k: "C1"};
            const see = l => { const f = drFrame(S, s, t, null, null, undefined, undefined, 1, Infinity, l); return f.p0 < 960 && f.p1 > 1015; }; return [see([]), see([960, 1015])]""")
        self.assertEqual(got, [False, True])

    def test_bigger_candles_are_seen_from_further_back(self):
        # the owner, 28 Dec 2026: 1 or 5 minutes. fit: the most minutes a wide shot has room for; the spike at minute 50 counts only where it is in view
        got = self.run_js("""const at = {50: 1100, 500: 1001}, bars = flat(600, 990).map((b, i) => at[i] ? bar(i, 990, at[i], 989, 990) : b), S = scene({z: 1200 * M, bars, steps: [step(0, {C1: 1000}), step(5, {C1: 1000})]});
            const see = (m, n, fit) => { const s = drShotAt(S, m * M), f = drFrame(S, s, m * M, null, null, undefined, undefined, n, fit); return [s.kind, m - f.t0 / M, f.p0 < 989 && f.p1 > 1000, f.p1 > 1100]; };
            return [see(506, 1, 400), see(506, 5, 2000), see(490, 1, 300), see(490, 5, 1500), see(490)];""")
        self.assertEqual(got, [["level", 32, True, False], ["level", 128, True, False], ["wide", 300, True, False], ["wide", 493, True, True], ["wide", 493, True, True]])

    def test_the_camera_stands_still_while_its_picture_works(self):
        got = self.run_js("""const f = {t0: 0, t1: 100, p0: 0, p1: 100, lo: 20, hi: 80}, now = 80;
            return [{}, {hi: 99}, {hi: 101}, {t0: 15}, {p0: 30, p1: 100}, {t1: 130}, {need: .2}, {need: .21}].map(x => !!drHolds(f, {...f, ...x}, now))""")
        self.assertEqual(got, [True, True, False, False, False, False, True, False])      # the last: price would run into the names

    def test_the_names_have_the_room_they_need(self):
        """28 Dec 2026: with price on the flip, its dot stood on the first letter of the big name at the right."""
        code = "// a level's name as" + DR.split("// a level's name as", 1)[1].split("// one picture:", 1)[0]
        js = STORY + HELP + code + """
        const drName = k => ({CW: "Call wall", flip: "First-expiry flip"})[k] || k, drWhole = v => v.toLocaleString("en-US"), drInk = () => "x";
        const cx = {measureText(s){ return {width: s.length * parseInt(this.font.split(" ")[1], 10) * .5}; }}, S = scene({bars: flat(60, 27990), steps: [0, 5].map(i => step(i, {CW: 28010, C1: 28010, flip: 27990, PW: 26000}))});
        const of = (kind, k, W, u = 1) => drNeed(cx, {S, s: {kind, k}, t: 30 * M, lv: null}, {p0: 27900, p1: 28100}, W, u) * W;
        console.log(JSON.stringify([of("wide", null, 700), of("wide", null, 1400), of("level", "flip", 700), of("level", "CW", 700), of("level", "flip", 700, .8)]));"""
        got = json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)
        wide, big = lambda text, size: len(text) * size * .5, "First-expiry flip  27,990"
        self.assertEqual([round(x, 6) for x in got], [round(x, 6) for x in (
            wide(big, 18) + 58, wide(big, 18) + 58,               # the put wall is not in the picture: its name takes no room
            wide(big, 34) + 58, wide("Call wall  28,010", 34) + 58, wide(big, 27) + 56.8)])


class InThePage(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_words_stand_where_they_cover_nothing(self):
        """The owner, 28 Dec 2026, of a "was ..." on top of the candles: "you cant even see text"."""
        rnd, cases = random.Random(9), []
        box = lambda big: [rnd.uniform(0, 600), rnd.uniform(0, 300), rnd.uniform(4, big), rnd.uniform(4, big)]
        for _ in range(400):
            cases.append([rnd.uniform(30, 120), rnd.uniform(14, 40), [box(1)[:2] for _ in range(rnd.randint(1, 8))], [box(90) for _ in range(rnd.randint(0, 25))], 640, 330])
        fn = "function drSpot(" + DR.split("function drSpot(", 1)[1].split("\n}\n", 1)[0] + "\n}\n"
        got = json.loads(subprocess.run(["node"], input=fn + f"console.log(JSON.stringify({json.dumps(cases)}.map(c => drSpot(...c))));", capture_output=True, encoding="utf-8", check=True).stdout)
        held = lambda v, lo, hi: max(lo, min(hi, v))
        clear = 0
        for (w, h, spots, full, W, H), (x, y, i) in zip(cases, got):
            over = lambda X, Y: sum(max(0, min(X + w, a + c) - max(X, a)) * max(0, min(Y + h, b + d) - max(Y, b)) for a, b, c, d in full)
            places = [(held(a, 4, W - w - 4), held(b, 2, H - h)) for a, b in spots]
            self.assertAlmostEqual(abs(x - places[i][0]) + abs(y - places[i][1]), 0)      # one of those asked for, whole in the picture, and which
            free = [p for p in places if over(*p) == 0]
            if free:
                clear += 1
                self.assertAlmostEqual(abs(x - free[0][0]) + abs(y - free[0][1]), 0)
            else:
                self.assertAlmostEqual(over(x, y), min(over(*p) for p in places))
        self.assertGreater(clear, 100)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_live_price_keeps_its_place_beside_the_moving_dot(self):
        """28 Dec 2026: drawn at every trade, its words hopped from the right of the dot to above or below it and back, each time a level's name was near."""
        piece = lambda a, b: a + DR.split(a, 1)[1].split(b, 1)[0] + b
        got = json.loads(subprocess.run(["node"], input=piece("function drSpot(", "\n}\n") + piece("let drSeat = ", "\n") + piece("const drSeats = ", "\n") + """
          const five = Y => [[400, Y - 11], [400, Y + 9], [400, Y - 47], [320, Y - 47], [320, Y + 9]], name = [[400, 120, 60, 14]];      // a level's name, right where price goes to and fro
          const walk = Array.from({length: 200}, (_, i) => 96 + 6 * Math.sin(i / 3)), took = [], first = [];
          for(const [i, Y] of walk.entries()){ const t = i < 150 ? 1 : 2, seats = drSeats(t), at = drSpot(60, 38, seats.map(j => five(Y)[j]), name, 640, 330); drSeat = [seats[at[2]], t]; took.push([t, drSeat[0]]);
            first.push(drSpot(60, 38, five(Y), name, 640, 330)[2]); }
          const hops = a => a.filter((x, i) => i && x !== a[i - 1]).length;
          console.log(JSON.stringify({before: hops(first), now: hops(took.filter(x => x[0] === 1).map(x => x[1])), again: drSeats(3)}));""", capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertGreater(got["before"], 10)
        self.assertLessEqual(got["now"], 1)
        self.assertEqual(got["again"], [0, 1, 2, 3, 4])                                                           # a new candle: beside the dot again, if that is free

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_live_price_does_not_hop_where_no_place_is_free(self):
        """28 Dec 2026: with a name in the way of all five places its words took the one that covered least, by a pixel or two, anew in every picture."""
        piece = lambda a, b: a + DR.split(a, 1)[1].split(b, 1)[0] + b
        got = json.loads(subprocess.run(["node"], input=piece("function drSpot(", "\n}\n") + piece("let drSeat = ", "\n") + piece("const drSeats = ", "\n") + """
          const five = Y => [[400, Y - 11], [400, Y + 9], [400, Y - 47], [320, Y - 47], [320, Y + 9]], full = [[300, 40, 170, 4], [300, 70, 170, 4], [300, 100, 170, 4], [300, 130, 170, 4], [300, 160, 170, 4]];      // lines so close that each place lies on one
          const run = keep => { drSeat = [0, 0]; return Array.from({length: 300}, (_, i) => { const Y = 100 + 9 * Math.sin(i / 4), seats = drSeats(1), at = drSpot(60, 38, seats.map(j => five(Y)[j]), full, 640, 330, keep); drSeat = [seats[at[2]], 1]; return drSeat[0]; }); };
          const hops = a => a.filter((x, i) => i && x !== a[i - 1]).length, name = [[395, 80, 70, 60]];      // a name over the first place whole: here the words do go
          console.log(JSON.stringify({least: hops(run(1)), now: hops(run(.5)), buried: drSpot(60, 38, five(100), [...name, ...full], 640, 330, .5)[2]}));""", capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertGreater(got["least"], 10)
        self.assertLessEqual(got["now"], 1)
        self.assertNotEqual(got["buried"], 0)

    def painted(self, js):
        """What `js` prints of the calls the painter made on a canvas that only writes them down."""
        code = DR.split("// ---------- Director: the picture", 1)[1].split("\n", 1)[1].split("// the camera: a jump in time", 1)[0]
        js = """let news = null; const cssVar = () => "12", lcVar = () => "rgb(1, 2, 3)", chVw = lcVar, num = (v, d) => v.toFixed(d), document = {documentElement: {dataset: {theme: "dark"}}}, wtLine = () => 2, tmET = {}, etTime = String, lbFilm = () => null, lbDots = () => {}, lbSpot = () => false, lbTale = () => "";      // the level bubbles have a test of their own
        """ + STORY + HELP + code + """
        const calls = [], cx = new Proxy({}, {set: (o, k, v) => { o[k] = v; return true; }, get: (o, k) => k in o ? o[k] : k === "measureText" ? s => ({width: s.length * 8}) : k === "createLinearGradient" ? () => ({addColorStop(){}}) : (...a) => { calls.push(k === "fillText" ? [k, ...a, o.textAlign] : [k, ...a]); }});
        """ + js
        return json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_no_line_runs_through_the_headline(self):
        """28 Dec 2026: a level just under the picture's lowest price was drawn along the top of the large words below it, without a name."""
        got = self.painted("""
        const S = scene({vwName: "VWAP", bars: flat(60, 1000).map(b => ({...b, vw: 940})), steps: [0, 5].map(i => step(i, {C1: 1040, PW: 957, P2: 930, CW: 1200}))}), t = 50 * M;
        // 400 px high, the words take the last 100: prices 960 to 1060 lie between 46 and 274, so 957 is just under it and 930 and the VWAP, 940, lie where the words are
        drShoot(cx, 800, 400, {t0: 0, t1: 70 * M, p0: 960, p1: 1060}, {S, s: {kind: "wide"}, t, lv: null, cap: 100, clear: 0, size: 1, asof: 0, at: t}, {});
        const y = calls.map((c, i) => c[0] === "lineTo" && c[1] === 800 && calls[i - 1][0] === "moveTo" && calls[i - 1][2] === c[2] ? c[2] : null).filter(v => v != null), clip = calls.findIndex(c => c[0] === "clip");
        console.log(JSON.stringify([y.filter(v => v > 274), calls.filter(c => c[0] === "fillText").map(c => c[1]).filter(s => /[A-Z]/.test(s)), calls[clip - 1], calls.slice(clip).findIndex(c => c[0] === "restore") > 0]));""")
        self.assertEqual([round(v, 1) for v in got[0]], [280.8, 319.6])      # the put wall just under the lowest price, and the VWAP's dotted end, which the clip below cuts off
        self.assertEqual(got[1], ["C1  1040", "Put wall  957"])                # P2 at 930 and the VWAP have neither line nor name
        self.assertEqual(got[2], ["rect", 0, 0, 800, 288])
        self.assertTrue(got[3])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_heaviest_line_has_its_own_colour_and_no_place_in_another_ones_name(self):
        words = "const drTh = " + DR.split("const drTh = ", 1)[1].split("\n", 1)[0] + "\nfunction drHeaviest(" + DR.split("function drHeaviest(", 1)[1].split("\n}\n", 1)[0] + "\n}\n"
        got = self.painted(words + """const flipName = () => "flip", v = (at, ended, title = true) => ({at, ended, title});
        const say = (list, t = 1e9) => drHeaviest({visits: list}, 0, t);
        console.log(JSON.stringify([drTag(["heavy"], 1000, 0), drTag(["C1", "heavy"], 1000, 0), drTag(["CW", "C1", "heavy"], 1000, 0), drThe("heavy"), drSide("heavy"),
          say([]), say([v(1, "turned", false)]), say([v(1, "turned")]), say([v(1, null)]), say([v(1, "turned"), v(2, "through"), v(3, "turned"), v(4, "cut")]), say([v(1, "through"), v(2, "through")], 2000), drHeaviest(null, 0, 1)]));""")
        self.assertEqual(got[:5], ["Heaviest line  1000", "C1  1000", "Call wall, C1  1000", "the heaviest line", "all"])
        self.assertEqual(got[5:], ["", "", " Price came to the heaviest line once: it turned.", " Price came to the heaviest line once, not decided.",
                                   " Price came to the heaviest line 4 times: it turned twice and went through once, 1 not decided.", " Price came to the heaviest line once: it went through.", ""])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_closing_sentence_when_only_the_heaviest_line_was_reached(self):
        """It said that price came to no level, and in the next breath that it came to the heaviest line; and it knew an end that came after the close."""
        piece = lambda text, a, b: a + text.split(a, 1)[1].split(b, 1)[0] + b
        got = self.painted(piece(DR, "const drTh = ", "\n") + piece(DR, "function drHeaviest(", "\n}\n") + piece(DR, "function drSay(", "\n}\n") + piece(WATCH, "const lwPath = ", "\n") + piece(WATCH, "function lwAt(", "\n}\n") + """
        let x = null; const lwOf = () => x, lwNear = (x, a, b) => Math.abs(a - b) < 5, flipName = () => "flip", ET = {timeZone: "America/New_York"}, EMBED = false, market = "NQ";
        const bars = flat(390, 990).map((b, i) => i === 380 ? bar(i, 990, 1001, 989, 990) : b), end = 390 * M;
        const say = (levels, named, visits) => { const S = scene({bars, z: end, done: true, steps: [step(0, levels), step(5, levels)], named}); x = visits && {visits, tests: [], names: []};
          return drSay({S, s: {kind: "wide", close: true}, t: end, price: 990}, {})[1].replace(/ and closed.*/, "."); };
        const v = (end, ended) => ({title: true, strike: 1000, at: 380 * 60, end: end * 60, ended}), heavy = [[[0, 1000]]], far = {C1: 1100, P1: 900};
        console.log(JSON.stringify([say(far, heavy, [v(389, "turned")]), say(far, heavy, [v(410, "turned")]), say(far, [], null), say({C1: 1000}, heavy, [v(389, "turned")])]));""")
        self.assertEqual(got, ["Price came to the heaviest line once: it turned. It opened at 990.", "Price came to the heaviest line once, not decided. It opened at 990.",
                               "Price came to no level. It opened at 990.", "Price came to C1 once. Price came to the heaviest line once: it turned. It opened at 990."])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_a_levels_count_says_from_which_day(self):
        """Until 29 Dec 2026 it said "in the last 12 days" of counts that went back five dates."""
        js = {f: (ROOT / "dashboard" / "js" / f).read_text(encoding="utf-8") for f in ("clock.js", "core.js")}
        piece = lambda text, a, b: a + text.split(a, 1)[1].split(b, 1)[0] + b
        got = self.painted(piece(js["clock.js"], "const ET = ", "\n") + piece(js["clock.js"], "const etDay = ", "\n") + piece(js["core.js"], "const sday = ", "\n")
                           + piece(DR, "const drTh = ", "\n") + piece(DR, "function drSay(", "\n}\n") + """
        const esc = v => v, flipName = () => "flip", EMBED = false, market = "NQ", S = scene({bars: flat(60, 990).map((b, i) => i === 20 ? bar(i, 990, 1001, 989, 990) : b), steps: [step(0, {C1: 1000}), step(5, {C1: 1000})]});
        const say = session => drSay({S, s: {kind: "level", k: "C1", run: S.runs.C1[0]}, t: 50 * M, price: 990, lv: {C1: 1000}, live: true}, {S: session})[1].split(".").slice(1).join(".");
        const stats = {C1: {n: 9, held: 5}}, since = Date.parse("2026-12-18T02:30:00Z") / 1000;
        console.log(JSON.stringify([say({stats, stats_since: since}), say({stats}), say({stats: {}, stats_since: since})]));""")
        self.assertEqual(got, [" Since Dec 17 it held for an hour at 5 of 9 touches, every touch counted.", "", ""])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_reason_for_no_clear_regime_and_what_a_visit_counts(self):
        """Until 29 Dec 2026 the small window gave one reason for every unclear regime, "the two readings disagree", which was never the reason; and a visit was
        "the first since the reopen" at a price that had been met before, when no level stood there."""
        piece = lambda text, a, b: a + text.split(a, 1)[1].split(b, 1)[0] + b
        got = self.painted(piece(DR, "const drTh = ", "\n") + piece(DR, "const drMeans = ", "\n") + piece(DR, "function drSay(", "\n}\n") + """
        const flipName = () => "flip", esc = v => v, EMBED = true, market = "NQ", S = scene({bars: flat(60, 990), steps: [step(0, {C1: 1000}), step(5, {C1: 1000})]});
        const mood = (regime, why) => drSay({S, s: {kind: "wide"}, t: 50 * M, price: 990, regime, why}, {})[1].split(". ").at(-1);
        const visit = k => drSay({S, s: {kind: "level", k, run: S.runs.C1[0]}, t: 50 * M, price: 990, lv: {[k]: 1000}, fin: {from: "below", at: 600, n: 1, ended: "turned", end: 660}}, {})[1].split(". ")[0];
        console.log(JSON.stringify([mood("INDETERMINATE", "calls counted 20% less would turn it"), mood("INDETERMINATE", ""), mood("POSITIVE", "holds unless calls count 30% less"), visit("C1"), visit("heavy")]));""")
        self.assertEqual(got[:3], ["No clear regime: calls counted 20% less would turn it.", "No clear regime: the model cannot name a side safely.", "Positive gamma: modeled hedging leans against moves."])
        none = self.painted(piece(DR, "const drTh = ", "\n") + piece(DR, "const drMeans = ", "\n") + piece(DR, "function drSay(", "\n}\n") + """
        const flipName = () => "flip", esc = v => v, EMBED = true, market = "NQ", S = scene({bars: flat(60, 990), steps: []});
        console.log(JSON.stringify(drSay({S, s: {kind: "wide", open: true}, t: 50 * M, price: 990}, {})));""")
        # a level is told at its own price, though its line stands at the strike beside it (made-up prices)
        own = self.painted(piece(DR, "const drTh = ", "\n") + piece(DR, "const drMeans = ", "\n") + piece(DR, "function drSay(", "\n}\n") + """
        const flipName = () => "flip", esc = v => v, EMBED = true, market = "NQ", S = scene({bars: flat(60, 21003), steps: []}), lv = {ZG: 21006, C2: 21000, P1: 20900}, shares = {C2: 12, P1: 30};
        console.log(JSON.stringify([drLevels(S, 0, lv, shares).map(l => [l.k, l.v]), drSay({S, s: {kind: "wide"}, t: 50 * M, price: 21003, lv, shares}, {})]));""")
        self.assertEqual(own[0], [["P1", 20900], ["ZG", 21000]])
        self.assertIn("P1 20900 below, zero gamma 21006 above", own[1][1])
        self.assertNotRegex(none[1], r"\.\s*\.", none)                       # no level at all: "The session opened at 990. . Positive gamma"
        self.assertTrue(got[3].endswith(", the first visit as a level since the reopen") and got[4].endswith(", the first visit as a heavy line since the reopen"), got[3:])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_at_a_level_without_a_shot_the_headline_stands_still(self):
        """29 Dec 2026: at C3 the headline said "Between C2 and C3" and "Between C3 and C4" by turns, with every tick."""
        piece = lambda text, a, b: a + text.split(a, 1)[1].split(b, 1)[0] + b
        got = self.painted(piece(DR, "const drTh = ", "\n") + piece(DR, "const drMeans = ", "\n") + piece(DR, "function drSay(", "\n}\n") + """
        const flipName = () => "flip", esc = v => v, EMBED = false, market = "NQ", lv = {C1: 1040, C3: 1020, P1: 1000};
        const S = scene({bars: flat(60, 1010).map((b, i) => i === 48 ? bar(i, 1010, 1021, 1009, 1019) : b), steps: [step(0, lv), step(5, lv)]});
        const say = (t, price) => drSay({S, s: {kind: "wide"}, t: t * M, price, more: drMore(S, t * M)}, {});
        console.log(JSON.stringify([say(49, 1019.9), say(49, 1020.1), say(52, 1019.9), say(52, 1020.1)]));""")
        self.assertEqual(got[:2], [["At C3 1020", "P1 1000 below, C1 1040 above."]] * 2)
        self.assertEqual([x[0] for x in got[2:]], ["Between P1 and C3", "Between C3 and C1"])      # two minutes after the last touch
        self.assertTrue(got[2][1].startswith("At no level since "))
        # 29 Dec 2026: price left a level within the minute that still ran, and the sentence said "since" the minute to come. While that minute runs nobody knows: no word
        got = self.painted(piece(DR, "const drTh = ", "\n") + piece(DR, "const drMeans = ", "\n") + piece(DR, "function drSay(", "\n}\n") + """
        const flipName = () => "flip", esc = v => v, EMBED = false, market = "NQ", lv = {C1: 1040, P1: 1000};
        const S = scene({bars: flat(49, 1010).map((b, i) => i === 48 ? bar(i, 1010, 1041, 1009, 1020) : b), steps: [step(0, lv), step(5, lv)]});
        console.log(JSON.stringify([...[48.5, 49.5, 53].map(t => drSay({S, s: {kind: "wide"}, t: t * M, price: 1020}, {})[1].split(". ")[0]), drClock(48.5 * M), drClock(49 * M)]));""")      # the page's clock drops the seconds, this one does not
        self.assertEqual(got[:3], ["P1 1000 below, C1 1040 above."] + [f"At no level since {got[4]}"] * 2)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_nothing_runs_behind_the_words_in_the_small_windows_corner(self):
        """28 Dec 2026: in the window that stands on top of TradingView the call wall ran through "levels as of 6:31 AM ET"."""
        hit, words = self.painted("""
        const S = scene({vwName: "VWAP", bars: flat(60, 1000).map((b, i) => ({...b, vw: i < 40 ? 1064 : 1052, h: i === 3 ? 1075 : b.h})), steps: [0, 5].map(i => step(i, {CW: 1068, C1: 1040, P2: 1090}))}), t = 50 * M;
        news = {events: [[10, "Early"], [40, "Later"], [50, "A release whose name is so long that it reaches the corner"]].map(([n, title]) => ({country: "USD", impact: "High", time: new Date(n * M).toISOString(), title}))};
        // the words take 196 by 80 px, so 1060 lies at 80 and a price point is 1.94 px: 1068 at 64.5 and one candle's high at 51 are beside them, 1090 is out of the picture
        drShoot(cx, 800, 400, {t0: 0, t1: 70 * M, p0: 960, p1: 1060}, {S, s: {kind: "wide"}, t, lv: null, cap: 100, clear: 230, head: 80, size: 1, asof: 0, at: t}, {});
        const hit = [], stack = [], words = {}; let rects = [], path = [], kept = false;      // kept: the canvas itself leaves the corner out
        for(const [k, ...a] of calls){
          if(k === "save") stack.push(kept); else if(k === "restore") kept = stack.pop(); else if(k === "beginPath") rects = [], path = []; else if(k === "rect") rects.push(a);
          else if(k === "clip") kept = kept || a[0] === "evenodd" && JSON.stringify(rects) === "[[0,0,800,400],[0,0,196,80]]"; else if(k === "moveTo" || k === "lineTo") path.push(a);
          else if(k === "stroke" && !kept) path.forEach(([x, y], i) => { if(i && Math.min(x, path[i - 1][0]) < 196 && Math.min(y, path[i - 1][1]) < 80) hit.push([x, y]); });
          else if(k === "fillText"){ const w = a[0].length * 8, left = a[1] - (a[3] === "right" ? w : a[3] === "center" ? w / 2 : 0); if(left < 196 && a[2] - 6 < 80) hit.push(a[0]); if(/[A-Z]/.test(a[0])) words[a[0].replace(/^\\d+ /, "")] = Math.round(a[2] * 10) / 10; }
        }
        console.log(JSON.stringify([hit, words]));""")
        self.assertEqual(hit, [])
        self.assertEqual({k: words.get(k) for k in ("Call wall  1068", "Early", "Later")}, {"Call wall  1068": 64.5, "Early": 90, "Later": 44})      # the name at its line; the release under the corner, or at the top beside it
        self.assertEqual([y for k, y in words.items() if k.startswith("A release")], [90])
        self.assertFalse([k for k in words if "1090" in k])

    def test_the_time_under_a_picture_is_the_moves_own(self):
        """29 Dec 2026: under "Put wall moved" stood the minute its shot began, up to 31 minutes after the move its own sentence and What changed tell."""
        got = self.painted(re.search(r"^const drWhen = .*$", DR, re.M).group(0) + '''
        console.log(JSON.stringify([{start: 600}, {start: 600, move: {t: 500}}, {start: 600, move: {t: 500, said: {t: 480}}}].map(drWhen)));''')
        self.assertEqual(got, [601, 500, 480])
        self.assertIn("drClock(drWhen(x.s))}</b><br>${esc(drTale(x.S, x.s))}", DR)
        self.assertIn(".sort((a, b) => drWhen(a.s) - drWhen(b.s) || a.s.start - b.s.start)", DR)       # the row runs in the order of those times
        self.assertIn('new Date(drWhen(x.s)).toLocaleDateString("en-US", {...ET, weekday: "short"})', DR)      # Monday's move, its picture begun after midnight: "Mon 11:30 PM"

    def test_no_name_is_blurred(self):
        self.assertNotRegex(re.sub(r"//[^\n]*", "", DR), r"\.filter = |blur\(")

    def test_the_chart_loads_only_when_it_is_asked_for(self):
        ck = cockpit_js()
        self.assertIn('if(ckScreen === "chart" && !(await needCharts()))', ck)
        self.assertIn('window.LightweightCharts && ckScreen === "chart"){', ck)

    def test_the_command_bar_and_a_key_open_every_view(self):
        sh = (ROOT / "dashboard" / "js" / "shell.js").read_text(encoding="utf-8")
        for code, view in (("DIRECTOR", "director"), ("PRICE", "chart"), ("TELESCOPE", "telescope"), ("AUCTION", "auction"), ("TANDEM", "tandem")):
            self.assertRegex(sh, rf'code: "{code}", desc: "[^"]+", run: \(\) => ckSetView\("{view}"\)')
        self.assertIn('e.key === "V") && page === "cockpit") ckSetView();', sh)


if __name__ == "__main__":
    unittest.main()
