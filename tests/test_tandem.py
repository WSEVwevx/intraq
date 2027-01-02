"""Tandem (dashboard/js/tandem.js, 1 Jan 2027): NQ and ES on one clock, and SMT only where the CVD parts too. What it counts (tandem-count.js), run in node on
made-up minutes: by hand, turned upside down, cut at every minute of the day, and against the recount of tools/verify_tandem.py, which is written from the rule alone."""
import contextlib
import io
import json
import random
import re
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from tools import verify_tandem as recount

ROOT = Path(__file__).resolve().parents[1]
JS, DIRECTOR, WATCH, LADDER = ((ROOT / "dashboard" / "js" / f).read_text(encoding="utf-8") for f in ("tandem.js", "director.js", "watch.js", "cockpit-ladder.js"))
PURE = recount.page_part()
OPEN = 1796740200          # a made-up Tuesday, 9:30 AM ET


def run(body, **given):
    js = PURE + "".join(f"\nconst {k} = {json.dumps(v)};" for k, v in given.items()) + "\nconsole.log(JSON.stringify((() => {" + body + "})()));"
    return json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)


def piece(text, start, end):
    return start + text.split(start, 1)[1].split(end, 1)[0] + end


def flat(n, p, v=10):
    """n quiet minutes at one price, as tandem.js holds them: [start, open, high, low, close, contracts, 1: estimated, 1: its price is]."""
    return [[OPEN + 60 * i, p, p, p, p, v, 0, 0] for i in range(n)]


def put(mins, **at):
    """Minute m3=(open, high, low, close, contracts) in the place of the third."""
    for k, v in at.items():
        mins[int(k[1:])][1:6] = v
    return mins


def walk(seed, n=390, gaps=(), dry=()):
    """A made-up day of both markets that mostly go together, with half an hour before the bell and after the close: what the app answers for each."""
    r, p, out = random.Random(seed), [20000.0, 5000.0], ([], [])
    for i in range(-30, n + 30):
        both = r.gauss(0, 1)
        for k, tick in ((0, 24), (1, 6)):
            o = p[k]
            c = p[k] = o + round(tick * (.8 * both + .6 * r.gauss(0, 1))) / 4
            if (k, i) not in gaps:
                out[k].append([OPEN + 60 * i, o, max(o, c) + r.randint(0, tick // 2) / 4, min(o, c) - r.randint(0, tick // 2) / 4, c, 0 if (k, i) in dry else r.randint(50, 900)])
    return [{"candles": m} for m in out]


@unittest.skipUnless(shutil.which("node"), "node runs the page's own code")
class Cvd(unittest.TestCase):
    def test_by_hand(self):
        mins = put(flat(7, 100), m0=(100, 100, 100, 100, 9), m1=(100, 102, 99, 101, 50), m2=(101, 101, 98, 99, 30), m3=(100, 100, 100, 100, 7), m4=(100, 101, 99, 100, 5), m5=(99, 99, 99, 99, None))
        #        unchanged, nothing before: no side | up | down | unchanged, above the close before | the same as before too: the side of the minute before | no volume
        self.assertEqual([c["sum"] for c in run("return tdCvd(mins);", mins=mins)], [0, 50, 20, 27, 32, 32, 42])
        self.assertEqual([[c["none"], c["known"]] for c in run("return tdCvd(mins);", mins=mins)][4:], [[0, True], [1, False], [1, True]])

    def test_where_the_contracts_come_from(self):
        """The exchange's; else the answer's own estimate; the live minutes' as the feed heard them, scaled; else none, and that is said."""
        h = {"candles": [[OPEN, 1, 1, 1, 1, 40], [OPEN + 60, 1, 1, 1, 1, 0], [OPEN + 120, 1, 1, 1, 1], [OPEN + 180, 1, 1, 1, 1, 9]], "paid": [[OPEN + 60, 33]], "vol_k": 1.5}
        live = [[OPEN + 180, 2, 2, 2, 2, 1, 10], [OPEN + 240, 2, 2, 2, 2, 0, 4], [OPEN + 300, 2, 2, 2, 2, 1, 0]]
        got = run("return [tdMins(h), tdMins(h, live), tdMins({...h, vol_k: null}, live)];", h=h, live=live)
        self.assertEqual([m[5:] for m in got[0]], [[40, 0, 0], [33, 1, 0], [None, 1, 0], [9, 0, 0]])
        self.assertEqual([m[1:2] + m[5:] for m in got[1]], [[1, 40, 0, 0], [1, 33, 1, 0], [1, None, 1, 0], [2, 15, 1, 0], [2, 6, 1, 1], [2, None, 1, 0]])      # from its first minute on the feed's own
        self.assertEqual([m[5] for m in got[2]], [40, 33, None, None, None, None])

    def test_the_session_and_what_was_over(self):
        mins = [[OPEN + 60 * i, 1, 1, 1, 1, 1, 0, 0] for i in range(-2, 8)]
        seen = lambda *to: [[(m[0] - OPEN) // 60 for m in part] for part in run("return tdCut(mins, a, a + 300, ...to);", mins=mins, a=OPEN, to=list(to))]
        self.assertEqual(seen(), [[0, 1, 2, 3, 4], [0, 1, 2, 3, 4]])                      # the hours before and after are not in it
        self.assertEqual(seen(OPEN + 179), [[0, 1], [0, 1]])                              # a past time: only minutes that were over then
        mins = mins[:5]
        self.assertEqual(seen(), [[0, 1, 2], [0, 1]])                                     # the newest on hand can still be running


@unittest.skipUnless(shutil.which("node"), "node runs the page's own code")
class Measure(unittest.TestCase):
    def test_from_the_open_of_the_very_first_minute(self):
        """1 Jan 2027, before it was live: where the minute of 9:30 was missing the shares were counted from a later one's open, and two markets then from two different minutes."""
        opens = lambda mins: run("return [tdOpen(mins, a), tdOpen(mins.slice(1), a), tdOpen([], a)];", mins=mins, a=OPEN)
        self.assertEqual(opens(put(flat(3, 100), m0=(97, 101, 96, 100, 5))), [97, None, None])
        self.assertEqual(run("return [tdMove({sigma: 250.5}), tdMove({sigma: null}), tdMove({})];"), [250.5, None, None])


@unittest.skipUnless(shutil.which("node"), "node runs the page's own code")
class Marks(unittest.TestCase):
    """An expected move of 100 points: 15 back make a high new again."""
    def nq(self, back=985, now=(1009, 1012, 1008, 1009.5, 60)):
        return put(flat(30, 1000), m3=(1000, 1010, 1000, 1008, 500), m6=(1008, 1008, back, 990, 300), m10=now)      # CVD 500 at the first high, then sellers

    def es(self, **at):
        return put(flat(30, 500), m3=(500, 505, 500, 504, 50), **at)

    def marks(self, x, y, em=100):
        return run("return tdMarks(x, y, em);", x=x, y=y, em=em)

    def test_a_split_by_hand(self):
        x, y = self.nq(), self.es()
        x[11][2] = 1013                                       # the top of the five minutes is the new high, not the first one over the old
        m, = self.marks(x, y)
        cvd = [c["sum"] for c in run("return tdCvd(x);", x=x)]
        self.assertEqual((m["up"], m["split"], m["est"], m["seen"]), (True, True, False, OPEN + 16 * 60))                # minute 10 is over at 9:41, its five more at 9:46
        self.assertEqual((m["x"], m["y"]), ([[OPEN + 180, 1010], [OPEN + 660, 1013]], [[OPEN + 180, 505], [OPEN + 300, 500]]))
        self.assertEqual(m["cvd"], [cvd[3], cvd[11]])
        self.assertLess(cvd[11], cvd[3])

    def test_what_is_no_split(self):
        self.assertEqual(self.marks(self.nq(back=995.25), self.es()), [])                 # back by less than 15 from 1,010
        self.assertEqual(len(self.marks(self.nq(back=995), self.es())), 1)                # by 15
        for minute, n in ((4, 1), (5, 0), (8, 0), (15, 0), (16, 1)):                      # the other market went along: five minutes before and after count, a sixth does not
            self.assertEqual(len(self.marks(self.nq(), self.es(**{f"m{minute}": (504, 506, 504, 504, 10)}))), n, minute)
        self.assertEqual(self.marks(self.nq()[:15], self.es()[:15]), [])                  # the fifth minute is not over
        self.assertEqual(len(self.marks(self.nq()[:16], self.es()[:16])), 1)

    def test_cvd_decides(self):
        self.assertTrue(self.marks(self.nq(), self.es())[0]["split"])
        self.assertFalse(self.marks(self.nq(now=(1009, 1012, 1008, 1011, 900)), self.es())[0]["split"])      # more buyers than at the high before: no mark
        dry, guess = self.nq(), self.nq()
        dry[8][5] = None
        guess[8][6] = 1
        self.assertIsNone(self.marks(dry, self.es())[0]["split"])                         # a minute between the two without volume: not known
        dry = self.nq()
        dry[2][5] = None
        self.assertTrue(self.marks(dry, self.es())[0]["split"])                           # one before both changes neither against the other
        self.assertEqual([self.marks(guess, self.es())[0][k] for k in ("split", "est")], [True, True])
        gone = self.es()
        del gone[7]
        self.assertEqual(self.marks(self.nq(), gone), [])                                 # it could have held the other market's high

    def test_upside_down_it_is_the_same(self):
        """A low is a high turned round: the same minutes, the same answer, CVD with the other sign."""
        turn = lambda m, p: [m[0], 2 * p - m[1], 2 * p - m[3], 2 * p - m[2], 2 * p - m[4], *m[5:]]
        for seed in range(6):
            x, y = ([[*c, 0, 0] for c in h["candles"] if c[0] >= OPEN] for h in walk(seed))
            a, b = self.marks(x, y, 180), self.marks([turn(m, 20000) for m in x], [turn(m, 5000) for m in y], 180)
            key = lambda q, s: (q["seen"], q["up"] if s > 0 else not q["up"], [t for t, _ in q["x"] + q["y"]], [s * v for v in q["cvd"]], q["split"])
            self.assertEqual(sorted((key(q, 1) for q in a), key=str), sorted((key(q, -1) for q in b), key=str))

    def test_no_mark_before_its_time_and_none_that_goes(self):
        """The day as far as each of its minutes: what is marked then is what the whole day has up to there."""
        n = 0
        for seed in (1, 2):
            nq, es = walk(seed)
            whole, parts = run("""
              const day = to => { const o = [nq, es].map(h => tdCut(tdMins(h), a, a + 23400, to)[1]); return [...tdMarks(o[0], o[1], 180), ...tdMarks(o[1], o[0], 45)]; };
              return [day(Infinity), Array.from({length: 390}, (_, i) => day(a + 60 * (i + 1)))];""", nq=nq, es=es, a=OPEN)
            for i, part in enumerate(parts):
                self.assertEqual(part, [q for q in whole if q["seen"] <= OPEN + 60 * (i + 1)], (seed, i))
            n += len(whole)
        self.assertGreater(n, 8)


@unittest.skipUnless(shutil.which("node"), "node runs the page's own code")
class Recount(unittest.TestCase):
    def cases(self):
        r, out = random.Random(7), []
        for seed in range(24):
            hole = lambda n: {(r.randint(0, 1), r.randint(5, 380)) for _ in range(n)}
            out.append({"h": walk(seed, gaps=hole(seed % 3), dry=hole(seed % 4)), "a": OPEN, "z": OPEN + 390 * 60, "to": None if seed % 2 else OPEN + 60 * r.randint(30, 380), "em": [r.choice((120, 180, 260)), r.choice((30, 45, 65))]})
        return out

    def test_it_agrees_and_sees_every_change(self):
        cases = self.cases()
        pages = recount.page_says(cases)
        self.assertEqual([recount.differences(c, p) for c, p in zip(cases, pages)], [[]] * len(cases))
        marks = [m for p in pages for side in p["marks"] for m in side]
        self.assertTrue(len(marks) > 60 and {m[8] for m in marks} == {True, False, None} and {m[1] for m in marks} == {True, False})
        for old, new in (("TD_BACK = .15", "TD_BACK = .2"), ("TD_NEAR = 5", "TD_NEAR = 4"), ("q.sum < p.sum : q.sum > p.sum", "q.sum > p.sum : q.sum < p.sum"), ("(was == null ? 0 : Math.sign(c[4] - was)) || side", "0"),
                         ("<= top(B[y0])", "< top(B[y0])"), ("p.none < q.none ? null : ", ""), ("(p - o) / em", "(p - o) / em * 1.00001")):
            self.assertIn(old, PURE)
            wrong = recount.page_says(cases, PURE.replace(old, new))
            self.assertTrue(any(recount.differences(c, p) for c, p in zip(cases, wrong)), new)

    def test_the_expected_move_is_counted_from_the_files(self):
        """Tue 8 Dec 2026: what the calculations of Monday's last 15 minutes say Tuesday is worth, by their median; the ones after the bell, for another day and of another source do not count."""
        how, day = "forward variance between session expirations", "2026-12-08"
        old = lambda points, expiry=day, **kw: {"daily_points": points, "daily_method": how, "daily_iv_expiry": expiry, **kw}
        held = lambda now, expiry=day: {"daily_points": 1.0, "daily_method": "held", "daily_iv_expiry": "2026-12-07", "daily_now": now, "method_now": how, "expiry_now": expiry}
        with tempfile.TemporaryDirectory() as t:
            folder = Path(t) / "NQ-TRADIER"

            def save(clock, em, date=7, chain="tradier", factor=1.01):
                at = datetime(2026, 12, date, *map(int, clock.split(":")), tzinfo=recount.ET).astimezone(timezone.utc)
                f = folder / f"{at:%Y%m%d}" / f"{at:%H%M%S}_000000.json"
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(json.dumps({"asof": at.isoformat(), "status": "OK", "chain": chain, "futures_map": {"factor": factor}, "extras": {"expected_move": em}}), encoding="utf-8")
                return at.isoformat()

            self.assertIsNone(recount.held_move(folder, day))
            save("9:40", old(500.0)), save("11:00", old(150.0)), save("12:00", old(140.0)), save("12:30", old(900.0, "2026-12-07"))
            self.assertEqual(recount.held_move(folder, day), 140.0)                                       # none of the last 15 minutes: the newest before them
            save("15:46", old(170.0)), save("15:50", held(171.0)), save("15:55", held(190.0)), save("15:57", held(900.0, "2026-12-07"))
            save("15:58", held(900.0), chain="occ+vix"), save("16:00", held(900.0)), save("9:20", old(900.0), 8)
            self.assertEqual(recount.held_move(folder, day), 171.0)
            whole = lambda x, of=day, how="close_v1": {"daily_points": x, "daily_def": how, "daily_iv_expiry": of}
            self.assertIsNone(recount.calc_taken(folder, day))                                            # none of them says it holds the whole one
            save("9:28", whole(5.0, how="now"), 8, 1.01), save("15:59", whole(5.0, "2026-12-09"), 8, 1.02)
            self.assertIsNone(recount.calc_taken(folder, day))                                            # the hours left, and the next session's
            at = [save(t, whole(171.0), 8, f) for t, f in (("10:03", 1.03), ("10:06", 1.04))]
            self.assertEqual(recount.calc_taken(folder, day)["asof"], at[0])                              # none by the open: the first after it
            at = [save(t, whole(171.0), 8, f) for t, f in (("8:00", 1.05), ("9:10", 1.06))]
            self.assertEqual(recount.calc_taken(folder, day)["asof"], at[1])                              # the newest by the open
        says = lambda shown, chain="tradier", move=171.0: recount.move_says(shown, chain and {"chain": chain, "futures_map": {"factor": 1.06}}, move)
        self.assertEqual([says(*a)[0] for a in ((171.0 * 1.06,), (171.0 * 1.06001,), (None,), (181.0, None), (None, None), (500.0, "occ+vix"), (181.26, "tradier", None))], [False, True, True, True, False, False, True])

    def test_the_rule_is_the_written_one(self):
        rule = json.loads((ROOT / "studies" / "smt_cvd" / "v2.json").read_text(encoding="utf-8"))
        self.assertEqual(run("return [TD_BACK, TD_NEAR];"), [rule["back"], rule["near_minutes"]])
        self.assertEqual((rule["version"], rule["used_from"], recount.RULE), (2, "2027-01-04", rule))


@unittest.skipUnless(shutil.which("node"), "node runs the page's own code")
class Picture(unittest.TestCase):
    def test_how_much_of_the_day_and_how_big_a_candle(self):
        self.assertEqual(run("return [0, 59, 60, 119, 120, 209, 210, 389].map(m => tdSpan(m, 390));"), [60, 60, 120, 120, 210, 210, 390, 390])
        self.assertEqual(run("return [5, 130, 205].map(m => tdSpan(m, 210));"), [60, 210, 210])                       # a day that ends at 1 PM
        self.assertEqual(run("return [[60, 900], [390, 1000], [390, 500], [390, 300], [390, 90]].map(([s, w]) => tdSize(s, w, 5));"), [1, 2, 5, 10, 15])

    def test_a_pixel_is_the_same_share_in_both(self):
        need = [[-.6, .1], [-.2, .05]]
        a = run("return tdFrame(need, .06, null);", need=need)
        self.assertAlmostEqual(a[0][1] - a[0][0], a[1][1] - a[1][0])
        for (lo, hi), (x, y) in zip(need, a):
            self.assertTrue(x < lo and hi < y)
        keep, more = run("return [tdFrame([[-.6, .11], [-.2, .05]], .06, was), tdFrame([[-.6, .3], [-.2, .05]], .06, was)];", was=a)
        self.assertEqual(keep, a)                                                          # a new high inside the picture does not move it
        self.assertNotEqual(more, a)
        self.assertGreater(more[0][1], .3)
        self.assertGreaterEqual(run("return tdFrame([[0, .01]], .1, null)[0].reduce((a, b) => b - a);"), .5)           # the first minutes do not fill it: they would look wild

    def test_the_nearest_level_on_each_side_is_in_it(self):
        self.assertEqual(run("return [tdNeed({lo: -.1, hi: .1, at: 0, levels: [-.5, -.3, .2, .6]}), tdNeed({lo: -.1, hi: .1, at: 0, levels: [-.5, .6]}), tdNeed({lo: -.1, hi: .1, at: 0, levels: []})];"),
                         [[-.3, .2], [-.1, .1], [-.1, .1]])
        # 1 Jan 2027, before it was live: with delayed candles the newest price could lie outside the picture, and its label was gone
        self.assertEqual(run("return [tdNeed({lo: -.2, hi: .1, at: -.45, levels: []}), tdNeed({lo: -.2, hi: .1, at: .3, levels: [.5, -.9]})];"), [[-.45, .1], [-.2, .5]])

    def test_a_low_window_never_turns_it_over(self):
        """1 Jan 2027, before it was live: in a low pop-out the free part above and below was more than the whole height, and a falling day was drawn rising."""
        rows = run("""const out = [], fs = 10.5;
          for(const lines of [false, true]) for(let H0 = 40; H0 <= 900; H0 += 2){ const low = H0 - Math.round(fs * 2), [H, strip] = tdRoom(H0, low, fs, lines), need = [[-.8, .1], [-.5, .1]].slice(lines);
            out.push([H0, H, strip, lines ? low - H - (strip && strip + 6) : low - 2 * (H + strip) - 18, tdFrame(need, tdPad(H, fs), null).every(([lo, hi], i) => lo < need[i][0] && hi > need[i][1])]); }
          return out;""")
        self.assertEqual([r for r in rows if not r[4] or r[1] < 20], [])                        # the right way up, with room for all of it, at every height
        self.assertEqual([r for r in rows if r[0] >= 120 and r[3] < -1e-9], [])                 # and it fits
        self.assertTrue(all(r[2] > 0 for r in rows if r[0] >= 300))                             # the CVD is left out only where prices have no room beside it
        self.assertTrue(any(r[2] == 0 for r in rows))

    def test_what_it_says(self):
        say = lambda *a: run("return tdSay(...a);", a=list(a))
        self.assertEqual(say(-.2, -.35, False), ["NQ is stronger than ES.", "NQ is down 20% of its expected move from the open, ES down 35%.", 1])
        self.assertEqual(say(.1, .31, True), ["ES ended stronger than NQ.", "NQ ended up 10% of its expected move from the open, ES up 31%.", -1])
        self.assertEqual(say(.1, .19, False)[::2], ["NQ and ES are about even.", 0])
        self.assertEqual(say(0, -.5, False)[1], "NQ is unchanged, ES down 50% of its expected move from the open.")
        self.assertEqual(say(None, .4, False), ["ES is up 40% of its expected move from the open.", "", 0])
        self.assertEqual(say(None, None, True), ["", "", 0])

    def test_prices_of_two_times_are_not_compared(self):
        """1 Jan 2027, before it was live: with delayed candles each market has its newest price, and where one came ten minutes before the other the picture called the older one stronger."""
        say = lambda tn, te, was=0: run("return tdSay(-.7, -.5, false, was, tn, te);", tn=tn, te=te, was=was)
        self.assertEqual(say(1000, 400), ["ES's price is 10 minutes older: not compared.", "NQ is down 70% of its expected move from the open, ES down 50%.", 0])
        self.assertEqual(say(400, 530, -1)[::2], ["NQ's price is 2 minutes older: not compared.", 0])
        self.assertEqual(say(400, 520)[::2], ["ES is stronger than NQ.", -1])

    def test_at_the_limit_the_word_stays(self):
        """Two ticks to and fro at a tenth apart changed the bold words 38 times in 20 seconds: who was stronger stays so down to .08."""
        got = run("""let was = 0; return [.05, .099, .101, .099, .085, .0801, .079, .09, .1, -.09, -.1, -.09, -.07].map(gap => was = tdSay(.2 + gap, .2, false, was)[2]);""")
        self.assertEqual(got, [0, 0, 1, 1, 1, 1, 0, 0, 1, 0, -1, -1, 0])
        self.assertEqual(run("return [.099, .101].map(gap => tdSay(.2 + gap, .2, true)[2]);"), [0, 1])      # a past time says the same whatever came before it
        self.assertEqual(run("return [tdMarkSays({up: true}, 'NQ'), tdMarkSays({up: false}, 'ES')];"),
                         ["only NQ made a new high, its CVD lower than at the high before", "only ES made a new low, its CVD higher than at the low before"])
        self.assertEqual(run("return tdMarkSays({up: true}, 'NQ', true);"), "only NQ made a new high, its CVD lower")      # where there is no room for more


class LastLine(unittest.TestCase):
    def test_nothing_counted_is_no_pass(self):
        """1 Jan 2027, before it was live: with the app off the recount ended on ALL MATCH, and tools/check.py called that a PASS."""
        def says(one, two):
            with mock.patch.object(recount, "part_one", lambda: one), mock.patch.object(recount, "part_two", lambda url: two), mock.patch("shutil.which", lambda x: x), mock.patch("sys.argv", ["x"]), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                code = recount.main()
            return code, out.getvalue().strip().splitlines()[-1]
        days = (0, "50 saved days")
        self.assertEqual(says(days, (0, "the app does not answer (URLError)", 0, [])), (0, "SKIP nothing of what the app shows could be counted"))
        self.assertEqual(says((2, "50 saved days"), (0, "", 0, [])), (1, "2 MISMATCH"))
        self.assertEqual(says(days, (1, "NQ: MISMATCH", 0, [])), (1, "1 MISMATCH"))
        self.assertEqual(says(days, (0, "", 2, [])), (0, "ALL MATCH"))
        self.assertEqual(says(days, (0, "", 1, ["NQ's of 2026-12-08"])), (0, "ALL MATCH, without the expected moves that could not be counted again: NQ's of 2026-12-08"))


class InThePage(unittest.TestCase):
    def test_it_says_what_it_is(self):
        words = JS.split("HELP.tandem = ", 1)[1].split("};", 1)[0]
        self.assertIn("Not a forecast.", words)
        self.assertIn("An estimate from one-minute bars", words)
        self.assertNotRegex(words.replace("${TD_NEAR}", "").replace("${TD_BACK * 100}%", ""), r"\d+ (of|days|sessions|marks)|n = |%")      # no counts: they are the owner's own
        for w in ("signal", "buy ", "sell ", "long", "short", "dealer"):
            self.assertNotIn(w, words.lower())
        self.assertIn("estimate${lines ? \", each on its own scale\" : \" from one-minute bars\"}", JS)
        self.assertIn(" was an SMT is not known: part of its volume is missing.", JS)
        self.assertIn("a gap at the open is not in these shares", words)

    @unittest.skipUnless(shutil.which("node"), "node runs the page's own code")
    def test_focus_leaves_three_levels_in_both_markets(self):
        near = piece(LADDER, "const ckNearest = ", "\n")
        got = run(near + """const rows = [30, 20, 12, 9, 5, -4].map(p => ({p})); let ckMode = "focus"; const three = ckNearest(rows, 10), none = ckNearest(rows, null).length; ckMode = "all"; return [three.map(r => r.p), none, ckNearest(rows, 10).length];""")
        self.assertEqual(got, [[12, 9, 5], 6, 6])
        for f in (JS, (ROOT / "dashboard" / "js" / "cockpit.js").read_text(encoding="utf-8")):
            self.assertEqual(f.count("ckNearest("), 1)

    @unittest.skipUnless(shutil.which("node"), "node runs the page's own code")
    def test_what_did_not_come_is_asked_for_again_soon(self):
        """1 Jan 2027: one failed answer, and a past session's levels were asked for again only after 59 minutes, its level watch never. Half of Tandem hangs on them overnight."""
        js = """const STATIC = false, okJson = async r => r, offline = e => "Unavailable: " + e.message + ".", tdOn = () => false, lwGot = {}, lwLoad = (m, day) => { asked.push("watch"); lwGot[m + day] = {at: now, ...(down ? {bad: "no"} : {x: 1})}; };
            let data = null, page = "", market = "NQ", drGot = {}, drBad = "", now = 1e12, asked = [], down = true; Date.now = () => now;
            const fetchFresh = async u => { asked.push("levels"); if(down) throw new Error("it did not answer"); return {day: "d", prev: "p", from: 0, open: 0, close: 0, steps: [], changes: []}; };
            """ + piece(DIRECTOR, "const drCalcs = ", "\n") + piece(DIRECTOR, "async function drLoad(", "\n}\n") + piece(WATCH, "function lwPast(", "\n") + """
            (async () => { const out = [], look = async s => { now += s * 1e3; asked = []; await drLoad("x"); lwPast("NQ", "x"); out.push([...asked, drGot.NQx.bad || ""]); };
              await look(0); await look(10); await look(6); down = false; await look(16); await look(60); await look(3000); await look(600); console.log(JSON.stringify(out)); })();"""
        got = json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)
        bad = "Unavailable: it did not answer."
        self.assertEqual(got, [["levels", "watch", bad], [bad], ["levels", "watch", bad], ["levels", "watch", ""], [""], [""], ["levels", ""]])      # once it is here: an hour
        js = """const STATIC = true, offline = e => e.message, tdOn = () => false, tdGot = {}; let data = null, ckHm = null, market = "NQ", now = 1e12, asked = 0, down = true; Date.now = () => now;
            const hmGet = async u => { asked++; if(down) throw new Error("no"); return {}; };
            """ + piece(JS, "function tdAsk(", "\n}\n") + """
            (async () => { const out = [], look = async s => { now += s * 1e3; asked = 0; tdAsk("ES"); await 0; await 0; await 0; out.push([asked, tdGot.ES.bad || ""]); };
              await look(0); await look(10); await look(6); down = false; await look(16); await look(60); await look(200); await look(50); console.log(JSON.stringify(out)); })();"""
        got = json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(got, [[1, "no"], [0, "no"], [1, "no"], [1, ""], [0, ""], [0, ""], [1, ""]])      # the other market's candles too: on the hosted copy they were gone for five minutes

    @unittest.skipUnless(shutil.which("node"), "node runs the page's own code")
    def test_a_level_whose_day_did_not_come_says_nothing_of_its_age(self):
        """Its card said "here since before the futures reopened" for every level (found 1 Jan 2027)."""
        got = run("""let ckReplay = null, market = "NQ"; const k = {s: {asof: "2026-12-08T15:00:00Z"}}, drSince = (steps, p) => steps[0]; let drGot = {}; """ + piece(LADDER, "function ckSince(", "\n}\n") + """
            const out = [ckSince(1, k)]; for(const d of [{busy: true}, {bad: "no"}, {steps: [5], a: 5}, {steps: [7], a: 5}]){ drGot = {NQ: d, ES: {bad: "no"}}; out.push(ckSince(1, k)); } return out.map(x => x === undefined ? "not yet" : x);""")
        self.assertEqual(got, ["not yet", "not yet", 0, None, 7])

    def test_both_markets_are_asked_for_only_while_it_shows(self):
        self.assertRegex(JS, r"if\(document\.hidden \|\| !tdOn\(\) \|\| !W0\) return;")
        self.assertIn("Date.now() - g.at < wait)", JS)
        self.assertEqual(len(re.findall(r"hmGet\(", JS)), 1)


if __name__ == "__main__":
    unittest.main()
