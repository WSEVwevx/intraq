"""Telescope (dashboard/js/telescope.js, 28 Dec 2026): one-minute, five-minute and fifteen-minute candles in one picture. Its pure part, run in node,
against a recount of the same made-up minutes in Python: every minute stands in exactly one candle, no candle is cut by a seam, the last minutes are the last
that traded also after a weekend, the price scale holds still, and a past time shows nothing that came later."""
import json
import random
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "dashboard" / "js" / "telescope.js").read_text(encoding="utf-8")
START, END = "// ---------- Telescope: the lenses", "// ---------- Telescope: the picture"
PURE = START + JS.split(START, 1)[1].split(END, 1)[0]
OPEN = 1796684400          # a made-up Monday evening on a whole hour


def run(body, **given):
    js = PURE + "".join(f"\nconst {k} = {json.dumps(v)};" for k, v in given.items()) + "\nconsole.log(JSON.stringify((() => {" + body + "})()));"
    return json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)


def minutes(n=2600, seed=3, pauses=((900, 3600), (1700, 49 * 3600)), live=8):
    """Minutes on whole ticks with an hour's break and a weekend between them, some minutes missing, the last `live` of them live ones, two of these estimates."""
    r, p, out, shift = random.Random(seed), 20000.0, [], 0
    for i in range(n):
        shift += sum(s for at, s in pauses if at == i)
        o = p
        p = c = p + r.randint(-14, 14) / 4
        if r.random() > .04:
            out.append([OPEN + 60 * i + shift, o, max(o, c) + r.randint(0, 9) / 4, min(o, c) - r.randint(0, 9) / 4, c, r.randint(1, 80)])
    return out[:-live] + [[*m[:5], 0, int(k % 4 != 0)] for k, m in enumerate(out[-live:])]


def bar(mins, t, size):
    """What the candle of `size` minutes from t must be, and the minutes it is made of."""
    got = [m for m in mins if t <= m[0] < t + size * 60]
    return [t, got[0][1], max(m[2] for m in got), min(m[3] for m in got), got[-1][4], size, any(len(m) > 6 and m[6] == 0 for m in got)], got


class Lenses(unittest.TestCase):
    def test_every_minute_stands_in_exactly_one_candle(self):
        for seed, n in enumerate([(44, 37, 41), (20, 20, 25), (9, 7, 13), (61, 50, 58)]):
            mins = minutes(seed=seed)
            one, five, old = run("return teCut(mins, n);", mins=mins, n=n)
            used = []
            for size, lens in ((15, old), (5, five), (1, one)):
                for c in lens:
                    want, got = bar(mins, c[0], size)
                    self.assertEqual(c, want)
                    self.assertEqual(c[0] % (size * 60), 0)
                    used += got
            self.assertEqual(used, mins[-len(used):])                       # none twice, none left out, up to the newest
            self.assertTrue(one[-1][0] == mins[-1][0] and n[0] - 5 < len(one) <= n[0] and n[1] - 3 < len(five) <= n[1] and len(old) >= n[2])

    def test_the_last_minutes_are_the_last_that_traded(self):
        """Counted in candles, not hours: twenty minutes after a weekend the one-minute part still holds its forty."""
        mins = minutes(1720, live=2)
        one, five, _ = run("return teCut(mins, [44, 37, 41]);", mins=mins)
        self.assertGreater(one[-1][0] - one[0][0], 48 * 3600)
        self.assertGreaterEqual(len(one), 40)
        self.assertGreaterEqual(len(five), 35)

    def test_a_short_day_and_none(self):
        self.assertEqual(run("return teCut([], [44, 37, 41]);"), [[], [], []])
        mins = minutes(30, live=1)
        one, five, old = run("return teCut(mins, [44, 37, 41]);", mins=mins)
        self.assertEqual(([c[0] for c in one], five, old), ([m[0] for m in mins], [], []))
        self.assertEqual(run("const cut = teCut(mins, [44, 37, 41]), P = tePlace(cut, [44, 37, 41], 610); return [P.seam5, P.at.length, teX(P, mins[0][0]) === P.seam];", mins=mins), [None, len(mins), True])

    def test_between_two_marks_only_the_running_candle_changes(self):
        """A new minute must not move the hours before it, or the picture walks to the left all day."""
        mins = minutes()
        k = next(i for i in range(len(mins) - 60, len(mins)) if mins[i][0] % 900 == 300)
        a, b = (run("const cut = teCut(mins, [44, 37, 41]), P = tePlace(cut, [44, 37, 41], 610); return {cut, seam: P.seam, at: P.at.map(x => [x[0], x[1][0]])};", mins=mins[:k + j]) for j in (2, 3))
        self.assertEqual(a["cut"][1:], b["cut"][1:])
        self.assertEqual(a["at"], b["at"][:-1])
        self.assertEqual(a["seam"], b["seam"])

    def test_the_places(self):
        got = run("const n = teLens(610), cut = teCut(mins, n), P = tePlace(cut, n, 610); return {n, P, x: [cut[0][0][0], cut[1][3][0], mins.at(-1)[0] + 600, 0].map(t => teX(P, t)), mid: teX(P, cut[1][3][0] + 150)};", mins=minutes())
        P, xs = got["P"], [x for x, _ in got["P"]["at"]]
        self.assertAlmostEqual(P["slot"] * sum(got["n"]), 610, 6)
        for a, b in zip(xs, xs[1:]):
            self.assertAlmostEqual(b - a, P["slot"], 6)                      # equally wide, no gap at a seam
        self.assertTrue(-P["slot"] < xs[0] <= 0 and xs[-1] + P["slot"] <= 610.001)
        five = next(x for x, c in P["at"] if c[5] == 5)
        self.assertAlmostEqual(five, P["seam5"], 6)
        for x, want in zip(got["x"], (P["seam"], P["seam5"] + 3 * P["slot"], xs[-1] + P["slot"])):
            self.assertAlmostEqual(x, want, 6)
        self.assertIsNone(got["x"][3])                                      # before the first candle there is no place
        self.assertAlmostEqual(got["mid"] - got["x"][1], P["slot"] / 2, 6)

    def test_how_many_fit(self):
        for w in (120, 300, 520, 640, 900, 1500):
            n = run("return teLens(w);", w=w)
            self.assertTrue(all(isinstance(k, int) and k > 0 for k in n) and sum(n) >= 30)
            self.assertTrue(w < 160 or 4.9 <= w / sum(n) <= 11.1, (w, n))

    def test_the_prices_it_spans(self):
        bars = [[0, 100, 104, 98, 101], [60, 101, 106, 100, 103]]
        span = lambda levels, was=None, em=10, b=bars: run("return teSpan(b, levels, 103, em, was);", levels=levels, was=was, em=em, b=b)
        lo, hi = span([107, 109, 112, 99, 96, 90, 130])
        self.assertTrue(lo < 96 and 109 < hi < 112 and lo > 90)               # two levels each side
        lo, hi = span([140, 60])
        self.assertTrue(97 < lo < 98 and 106 < hi < 107)                      # none so far away that it flattens the candles
        self.assertEqual(span([107], [97, 108.5]), [97, 108.5])               # it holds still while all of it fits
        self.assertNotEqual(span([107], [60, 160]), [60, 160])                # not when it became far too wide
        self.assertNotEqual(span([107], [99, 110]), [99, 110])                # nor when a candle would leave it

    def test_the_times_never_touch(self):
        """28 Dec 2026: "3:00 AM" and "6:00 AM" stood on one another at the left edge."""
        for w in (240, 420, 610, 820):
            got = run("""const n = teLens(w), P = tePlace(teCut(mins, n), n, w), must = new Set([P.at[2][1][0], P.at[P.at.length - 9][1][0]]);
              return {must: [...must], marks: teMarks(P, t => t / 60 % 1440, must, () => 46), at: P.at.map(x => [x[0], x[1][0]])};""", mins=minutes(), w=w)
            marks, place = got["marks"], {t: x for x, t in got["at"]}
            self.assertTrue(set(got["must"]) <= {t for _, t, _ in marks})      # the open and the reopening always have theirs
            xs = sorted(x for x, _, _ in marks)
            self.assertGreaterEqual(xs[0], 25)
            self.assertTrue(all(b - a >= 54 for a, b in zip(xs, xs[1:])), xs)
            self.assertTrue(all(abs(place[t] - x) < 1e-6 for x, t, _ in marks if t not in got["must"]))


class PastTimes(unittest.TestCase):
    def mins(self, replay, est=()):
        piece = "function teMins(" + JS.split("function teMins(", 1)[1].split("\n}", 1)[0] + "\n}"
        return run(piece + "\nreturn teMins(est);", ckHm={"candles": minutes(90, live=1)[:-1]}, ckReplay=replay, est=list(est))

    def test_nothing_from_after_the_time(self):
        every = self.mins(None)
        t = every[40][0]
        self.assertEqual(self.mins(t), [m for m in every if m[0] + 60 <= t])          # a minute counts once it has closed
        self.assertEqual(self.mins(t + 59), self.mins(t))
        self.assertEqual(self.mins(every[0][0]), [])

    def test_the_live_minutes_follow_the_free_ones(self):
        every = self.mins(None)
        live = [[every[-2][0], 1, 2, .5, 1.5, 0], [every[-1][0] + 60, 1.5, 2, 1, 1.75, 1]]
        got = self.mins(None, live)
        self.assertEqual(got[:-2], every[:-2])                                       # where both have a minute the live one stands, once
        self.assertEqual(got[-2:], [[*live[0][:5], 0, 0], [*live[1][:5], 0, 1]])


class InThePage(unittest.TestCase):
    def test_it_draws_with_the_charts_own_painters(self):
        self.assertEqual((JS.count("new WeightRows("), JS.count("new AxisTags(")), (1, 1))      # one look for the levels and the price's tag
        self.assertNotRegex(JS, r"\.filter = |blur\(|shadowBlur")

    def test_a_change_of_theme_redraws_it_without_the_chart(self):
        """The painter needs no chart library, so a theme change may not wait for one: 28 Dec 2026, a dark page with a light picture."""
        heat = (ROOT / "dashboard" / "js" / "heatmap.js").read_text(encoding="utf-8")
        self.assertIn('if(data && $("cockpitView") && !$("cockpitView").hidden) renderCockpit(); };', heat.split("window.__hmTheme = ", 1)[1].split("\n", 1)[0])


if __name__ == "__main__":
    unittest.main()
