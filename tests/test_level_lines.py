"""The levels our charts draw are the ones the TradingView indicator draws, and every label stands by its own line.

28 Dec 2026, the owner with both charts side by side: P3, P4 and P6 stood on TradingView and not on the Cockpit, which knew nine names. Which ranks get a
line is counted here again from the paste, the only thing the indicator has. tests/test_browser.py does the same on the page itself."""
import json
import random
import shutil
import subprocess
import unittest

from gexpro.site import page_js
from gexsys import export, session

JS = page_js()


def piece(start: str, end: str = "\n}\n") -> str:
    return start + JS.split("\n" + start, 1)[1].split(end, 1)[0] + end


def run(js: str):
    return json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)


def line(start: str) -> str:
    return next(x for x in JS.splitlines() if x.startswith(start))


def book(rnd: random.Random) -> dict:
    """One first expiry's ranking, made up: up to seven a side, strongest first, the shares of one total."""
    side = lambda n: sorted((rnd.random() ** rnd.choice((1, 3, 8)) for _ in range(n)), reverse=True)
    c, p = side(rnd.randint(0, 7)), side(rnd.randint(1, 7))
    all_of = sum(c) + sum(p)
    at = iter(rnd.sample(range(20000, 24000, 10), 17))
    of = lambda xs, way: [{"price": float(next(at)), "value": way * x * 1e6, "share": x / all_of} for x in xs]
    ranked = {"call": of(c, 1), "put": of(p, -1)}
    ranked["abs"] = of(side(3), 1)
    return ranked


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class WhatGetsALine(unittest.TestCase):
    def test_the_same_ranks_as_the_indicator_from_the_paste_alone(self):
        rnd = random.Random(28)
        books = [book(rnd) for _ in range(300)]
        edge = {"call": [{"price": 1.0, "value": 340.0, "share": .34}, {"price": 2.0, "value": 20.0, "share": .02}, {"price": 3.0, "value": 16.96, "share": .01696}],
                "put": [{"price": 4.0, "value": -17.4, "share": .0174}, {"price": 5.0, "value": -17.0, "share": .017}, {"price": 6.0, "value": -16.4, "share": .0164}], "abs": []}
        books.append(edge)                                            # 1.7% in the paste beside 34.0%: the indicator's 34 * 0.05 is a hair over 1.7
        page = run("\n".join([line("const num = "), line("const lvPrice"), line("const THIN"), piece("function thinLevels("), piece("function rankedLevels("), line("const CK_RANK")])
                   + f"\nconsole.log(JSON.stringify({json.dumps(books)}.map(ranked => ckRanks({{extras: {{nearest: {{ranked}}}}}}))));")
        few = 0
        for ranked, ours in zip(books, page):
            top, nth, want = 0.0, {"C": 0, "P": 0}, {}
            text = [x for x in export.ranked_token(ranked).split(",") if x[0] in "CP"]      # as the indicator reads it (fillRows)
            for x in text:
                top = max(top, float(x.split(":")[1]))
            for x in text:
                nth[x[0]] += 1
                price, share = map(float, x[1:].split(":"))
                if nth[x[0]] > 2 and share >= top * 0.05:
                    want[f"{x[0]}{nth[x[0]]}"] = price
            self.assertEqual(ours, want)
            self.assertEqual(session.weaker_ranks({"extras": {"nearest": {"ranked": ranked}}}), want)      # and what a past time gets
            few += sum(nth.values()) - 4 > len(want)
        self.assertGreater(few, 100)                                  # the rule had something to leave out
        self.assertEqual(session.weaker_ranks({}), {})

    def test_the_nine_come_first_and_give_a_shared_price_its_name(self):
        rows = run("\n".join([line("const CK_NEAR"), line("const CK_RANK"), line("function ckLevels("), piece("function ckLadder(")])
                   + """\nconst lv = {regime: "POSITIVE", CW: 120, C1: 110, C2: 104, ZG: 90, flip: 100, Ab1: 96, P1: 96, P2: 92, PW: 96, C3: 115, C4: 110.2, P3: 98};
                   console.log(JSON.stringify(ckLadder(ckLevels(lv), 101, 10).map(r => [r.names, r.p, r.weak])));""")
        self.assertEqual(rows, [[["CW"], 120, False], [["C3"], 115, True], [["C1", "C4"], 110, False], [["C2"], 104, False], [["0DTE flip"], 100, False], [["P3"], 98, True],
                                [["P1", "PW", "Ab1"], 96, False], [["P2"], 92, False], [["ZG"], 90, False]])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class WhereTheLabelsStand(unittest.TestCase):
    H, h = 385, 16

    def layouts(self, cases: list) -> list:
        return run(piece("function tagPlaces(") + piece("function tagLayout(") + f"\nconsole.log(JSON.stringify({json.dumps(cases)}.map(c => tagLayout(c, {self.h}, {self.H}))));")

    def test_the_live_price_is_on_its_line_and_nothing_touches(self):
        rnd, cases = random.Random(5), []
        for _ in range(400):
            tags = [{"name": str(i), "at": rnd.gauss(190, rnd.choice((20, 60, 200))), "weak": rnd.random() < .4} for i in range(rnd.randint(0, 34))]
            cases.append(tags + ([{"name": "px", "at": rnd.uniform(0, self.H), "pin": True}] if rnd.random() < .8 else []))
        full = 0
        for tags, got in zip(cases, self.layouts(cases)):
            seen = [t for t in tags if 0 <= t["at"] <= self.H]
            ys = [q["y"] for q in got]
            self.assertEqual([q["at"] for q in got], sorted(q["at"] for q in got))      # in the order of their prices
            for a, b in zip(ys, ys[1:]):
                self.assertGreaterEqual(b - a, self.h - 1e-6)
            for y in ys:
                self.assertTrue(self.h / 2 - 1e-6 <= y <= self.H - self.h / 2 + 1e-6)
            pin = next((q for q in got if q.get("pin")), None)
            self.assertEqual(pin is not None, any(t.get("pin") for t in tags))
            if pin:
                self.assertAlmostEqual(pin["y"], min(max(pin["at"], self.h / 2), self.H - self.h / 2))
            left = [t for t in seen if t["name"] not in {q["name"] for q in got}]
            if not left:
                self.nearest(got, pin)
                continue
            full += 1                                                 # one is left out only where its side is full, and a weak one before any other
            for t in left:
                side = [q for q in got if not q.get("pin") and (pin is None or (q["at"] < pin["at"]) == (t["at"] < pin["at"]))]
                room = self.H if pin is None else pin["y"] - self.h / 2 if t["at"] < pin["at"] else self.H - pin["y"] - self.h / 2
                self.assertGreater((len(side) + 1) * self.h, room - 1e-6)
                if not t["weak"]:
                    self.assertFalse(any(q["weak"] for q in side))
        self.assertGreater(full, 20)

    def nearest(self, got: list, pin):
        """No label, and no run of touching ones, can move a little nearer to its own place."""
        free, e = [q for q in got if q is not pin], .01
        cost = lambda m: sum((q["y"] + m.get(q["name"], 0) - q["at"]) ** 2 for q in free)
        fits = lambda m: all(self.h / 2 - 1e-6 <= q["y"] + m.get(q["name"], 0) <= self.H - self.h / 2 + 1e-6 for q in free) and all(
            b["y"] + m.get(b["name"], 0) - a["y"] - m.get(a["name"], 0) >= self.h - 1e-6 for a, b in zip(got, got[1:]))
        for i in range(len(free)):
            for j in range(i, min(len(free), i + 8)):
                for step in (e, -e):
                    m = {q["name"]: step for q in free[i:j + 1]}
                    if fits(m):
                        self.assertGreater(cost(m), cost({}) - 1e-9)

    def test_one_alone_keeps_its_own_place(self):
        self.assertEqual([[q["at"], q["y"]] for q in self.layouts([[{"name": "a", "at": 50}, {"name": "b", "at": 70}, {"name": "c", "at": 78}, {"name": "d", "at": 400}]])[0]], [[50, 50], [70, 66], [78, 82]])


if __name__ == "__main__":
    unittest.main()
