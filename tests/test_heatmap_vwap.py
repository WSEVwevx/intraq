"""Heatmap VWAP (owner, 8 Dec 2026): the futures VWAP from each session start, with a toggle beside Levels.
The chart's code is run in node and checked against a recount written here from the definition alone."""
import json
import random
import shutil
import subprocess
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from gexpro.site import page_js
from gexsys.heatmap import holes

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()
HTML = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")


def js_vwap(candles, starts):
    fn = "function hmVwap(candles, starts){" + JS.split("function hmVwap(candles, starts){", 1)[1].split("\n}\n", 1)[0] + "\n}"
    src = fn + f"\nconsole.log(JSON.stringify(hmVwap({json.dumps(candles)}, {json.dumps(starts)})))"
    return json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)


def recount(candles, starts):
    """VWAP = sum((H+L+C)/3 * V) / sum(V) since the session's first bar; the first bar of a later session is a break."""
    out, num, den = [], 0.0, 0.0
    for i, (t, _o, h, low, c, v) in enumerate(candles):
        if i in starts:
            num = den = 0.0
        num += (h + low + c) / 3 * v
        den += v
        out.append(None if (i in starts and i > 0) or den == 0 else num / den)
    return out


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Vwap(unittest.TestCase):
    def test_by_hand(self):
        c = [[0, 10, 12, 9, 11, 100], [60, 11, 13, 10, 12, 300]]
        got = js_vwap(c, [0])
        self.assertAlmostEqual(got[0]["value"], 32 / 3, places=2)                       # (12+9+11)/3
        self.assertAlmostEqual(got[1]["value"], (32 / 3 * 100 + 35 / 3 * 300) / 400, places=2)

    def test_against_the_recount_over_sessions_and_zero_volume(self):
        rng = random.Random(20261208)                                                    # fixed seed
        c, p = [], 26000.0
        for i in range(300):
            o = p; cl = o + rng.uniform(-8, 8); h = max(o, cl) + rng.uniform(0, 4); low = min(o, cl) - rng.uniform(0, 4)
            c.append([i * 60, round(o, 2), round(h, 2), round(low, 2), round(cl, 2), 0 if i % 37 == 0 else rng.randint(1, 900)])
            p = cl
        starts = [0, 120, 250]
        got, want = js_vwap(c, starts), recount(c, set(starts))
        self.assertEqual([g["time"] for g in got], [x[0] for x in c])                    # one point per candle
        for g, w in zip(got, want):
            if w is None:
                self.assertNotIn("value", g)
            else:
                self.assertLessEqual(abs(g["value"] - w), 0.006)                         # rounded to the cent

    def test_the_line_does_not_cross_a_session_break(self):
        c = [[i * 60, 10, 12, 9, 11, 0 if i == 3 else 100] for i in range(8)]            # bar 3, the last before the break, has no volume
        got = js_vwap(c, [0, 4, 6])
        self.assertEqual([i for i, g in enumerate(got) if g.get("color") == "transparent"], [3, 5])
        self.assertNotIn("color", js_vwap(c, [0])[-1])

    def test_no_volume_yet_means_no_value(self):
        self.assertEqual(js_vwap([[0, 1, 2, 0.5, 1.5, 0]], [0]), [{"time": 0}])


def bars(*spans, step=300):
    """Bar times (unix s) of each "2026-12-23 18:00" to "2026-12-23 23:55" New York span, both ends in."""
    at = lambda s: int(datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("America/New_York")).timestamp())
    return [t for a, b in spans for t in range(at(a), at(b) + 1, step)]


def js_sessions(times, step=300):
    """The chart's own session rules on these bars, with the holes the server finds in them."""
    fn = lambda n: f"function {n}(" + JS.split(f"function {n}(", 1)[1].split("\n}\n", 1)[0] + "\n}\n"
    missing = holes([[t] for t in times], step)
    src = ("const ET = {timeZone: 'America/New_York'}, etDay = d => d.toLocaleDateString('en-CA', ET);\n"
           + "const hmFmt = {" + JS.split("const hmFmt = {", 1)[1].split("\n};\n", 1)[0] + "\n};\n" + "".join(map(fn, ("hmSessions", "hmHoleTxt", "hmVwName")))
           + f"const times = {json.dumps(times)}, s = hmSessions(times), h = {{_times: times, _starts: s.starts, _days: s.days, missing: {missing}}};\n"
           + "console.log(JSON.stringify({...s, text: hmHoleTxt(h), name: hmVwName(h)}))")
    return dict(json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout), missing=missing)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class MissingBars(unittest.TestCase):
    """26 Dec 2026: on an early close Yahoo has the futures from 9:30 AM to 1:00 PM only. The chart hid nine and a half
    traded hours, called a VWAP counted from 9:30 AM the session's, and "2 days" showed one."""
    TUE, WED = ("2026-12-21 18:00", "2026-12-22 16:55"), ("2026-12-22 18:00", "2026-12-23 16:55")

    def told(self, spans, missing, days, text, name, step=300):
        one = lambda x: bars((x, x))[0]
        t = bars(*spans, step=step)
        got = js_sessions(t, step)
        self.assertEqual(got["missing"], [[one(a), one(b)] for a, b in missing])
        self.assertEqual([t[i] for i in got["days"]], [one(d) for d in days])
        self.assertEqual((got["text"], got["name"]), (text, name))
        self.assertEqual(sorted({*got["days"], *(t.index(one(b)) for _, b in missing)}), got["starts"])      # VWAP and the traded range count from the bars there are

    def test_an_early_close(self):
        spans = (self.TUE, self.WED, ("2026-12-23 18:00", "2026-12-23 23:55"), ("2026-12-24 09:30", "2026-12-24 13:00"))
        days = ("2026-12-21 18:00", "2026-12-22 18:00", "2026-12-23 18:00")
        self.told(spans, [("2026-12-24 00:00", "2026-12-24 09:30")], days, ", no candles Thu 12:00 AM to 9:30 AM", "VWAP from 9:30 AM")
        spans = (*spans[:2], ("2026-12-23 18:00", "2026-12-23 23:58"), spans[3])                               # one-minute bars end at 11:58 PM
        self.told(spans, [("2026-12-23 23:59", "2026-12-24 09:30")], days, ", no candles Wed 11:59 PM to Thu 9:30 AM", "VWAP from 9:30 AM", step=60)

    def test_a_cash_holiday(self):
        """The futures trade to 1 PM and again from 6 PM; Yahoo has no bar of that date at all."""
        self.told((("2026-11-24 18:00", "2026-11-25 16:55"), ("2026-11-25 18:00", "2026-11-25 23:55"), ("2026-11-27 09:30", "2026-11-27 13:00")),
                  [("2026-11-26 00:00", "2026-11-27 09:30")], ("2026-11-24 18:00", "2026-11-25 18:00", "2026-11-27 09:30"),
                  ", no candles Thu 12:00 AM to Fri 9:30 AM", "VWAP from 9:30 AM")
        self.told((("2027-01-14 18:00", "2027-01-15 16:55"), ("2027-01-17 18:00", "2027-01-17 23:55"), ("2027-01-19 00:00", "2027-01-19 12:00")),
                  [("2027-01-18 00:00", "2027-01-19 00:00")], ("2027-01-14 18:00", "2027-01-17 18:00", "2027-01-19 00:00"),
                  ", no candles Mon 12:00 AM to Tue 12:00 AM", "VWAP from 12:00 AM")

    def test_a_session_whose_first_bars_are_missing(self):
        self.told((self.TUE, self.WED, ("2026-12-24 09:30", "2026-12-24 13:00")), [("2026-12-23 18:00", "2026-12-24 09:30")],
                  ("2026-12-21 18:00", "2026-12-22 18:00", "2026-12-24 09:30"), ", no candles Wed 6:00 PM to Thu 9:30 AM", "VWAP from 9:30 AM")

    def test_the_hours_the_futures_are_shut_are_no_hole(self):
        for name, a, b in (("daily halt", self.TUE, self.WED), ("a first bar ten minutes late", self.TUE, ("2026-12-22 18:10", "2026-12-23 16:55")),
                           ("weekend", ("2026-12-17 18:00", "2026-12-18 16:55"), ("2026-12-20 18:00", "2026-12-21 16:55")),
                           ("Christmas", ("2026-12-23 18:00", "2026-12-24 13:10"), ("2026-12-27 18:00", "2026-12-28 16:55")),
                           ("New Year's Day", ("2026-12-30 18:00", "2026-12-31 16:55"), ("2027-01-03 18:00", "2027-01-04 16:55")),
                           ("Good Friday", ("2027-03-24 18:00", "2027-03-25 16:55"), ("2027-03-28 18:00", "2027-03-29 16:55")),
                           ("a holiday's early halt", ("2027-01-17 18:00", "2027-01-18 12:55"), ("2027-01-18 18:00", "2027-01-19 16:55")),
                           ("the clocks go forward", ("2027-03-11 18:00", "2027-03-12 16:55"), ("2027-03-14 18:00", "2027-03-15 16:55"))):
            with self.subTest(name):
                self.told((a, b), [], (a[0], b[0]), "", "VWAP")

    def test_an_old_hole_is_not_told_for_good(self):
        t = bars(("2026-12-21 18:00", "2026-12-21 23:55"), ("2026-12-22 09:30", "2026-12-22 16:55"), self.WED, ("2026-12-23 18:00", "2026-12-24 13:10"))
        got = js_sessions(t)
        self.assertEqual((len(got["missing"]), got["text"], got["name"]), (1, "", "VWAP"))


class Toggle(unittest.TestCase):
    def test_the_box_beside_levels_and_its_memory(self):
        self.assertIn('id="hmVwap" checked> VWAP</label>', HTML)
        self.assertLess(HTML.index('id="hmLevels"'), HTML.index('id="hmVwap"'))
        self.assertIn('store.set("gex.hmvw"', JS)
        self.assertIn("const vw = hmVwapOf(hm); hmVw.setData(vw);", JS)
        self.assertIn("if(!h._of) return hmVwap(h.candles, h._starts || [0]);", JS)


if __name__ == "__main__":
    unittest.main()
