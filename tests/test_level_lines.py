"""The levels our charts draw are the ones the TradingView indicator draws, and every label stands by its own line.

28 Dec 2026, the owner with both charts side by side: P3, P4 and P6 stood on TradingView and not on the Cockpit, which knew nine names. Which ranks get a
line is counted here again from the paste, the only thing the indicator has. tests/test_browser_day.py does the same on the page itself.
The same day the Cockpit took over the indicator's By weight view: its rules are read here from the indicator's own file."""
import json
import math
import random
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from gexpro.site import page_js
from gexsys import export, session

JS = page_js()
PINE = (Path(__file__).resolve().parents[1] / "pine" / "nq_es_gex_levels.pine").read_text(encoding="utf-8")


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


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ByWeight(unittest.TestCase):
    """The rows of the Cockpit's chart and ladder against the indicator's rules: joinRow and fillRows of the Pine file, done again here."""
    ORDER = re.search(r'for k in array\.from\(("C1", "P1", [^)]*)\)', PINE)[1].replace('"', "").split(", ")
    MERGE, THIN = (float(re.search(rf"^{name}\s*= ([\d.]+)", PINE, re.M)[1]) for name in ("mergePct", "THIN"))
    SRC = "\n".join([line("const num = "), line("const THIN"), line("const CK_ORDER"), line("const wtLine"), piece("function lvJoin("), piece("function ckWeight("), line("const ckOff"), piece("function ckOwn(")])

    def by_hand(self, lv: dict, shares: dict, price: float) -> list:
        top, rows = max(shares.values(), default=0), []
        thin = [n for n in shares if shares[n] < top * self.THIN]

        def join(name, own):
            near = [r for r in rows if abs(r["began"] - lv[name]) <= price * self.MERGE / 100]
            if near:
                r = min(near, key=lambda r: abs(r["began"] - lv[name]))
                if name != "Ab1":
                    r["names"].append(name)
                    if r["share"] is None and own is not None and name not in thin:
                        r["share"], r["side"], r["p"] = own, name[0], lv[name]      # the row goes to the strike its bar is of
                return
            rows.append({"p": lv[name], "began": lv[name], "names": [name], "share": own, "side": name[0], "line": name not in thin})
        for name in [n for n in self.ORDER if n not in thin] + thin + ["Ab1"]:
            if lv.get(name) is not None:
                join(name, shares.get(name))
        return sorted(rows, key=lambda r: -r["p"])

    def test_the_rows_are_those_of_the_indicator(self):
        rnd, cases = random.Random(6), []
        for _ in range(400):
            price, at = rnd.uniform(5000, 30000), {}
            for n in [*self.ORDER, "Ab1"]:
                if rnd.random() < .75:                                # often beside one that stands already, near the edge of joining it
                    base = rnd.choice(list(at.values())) if at and rnd.random() < .5 else price * (1 + rnd.uniform(-.02, .02))
                    at[n] = round((base + price * rnd.choice((0, 0, 2e-4, 2.9e-4, 3.2e-4, 5e-4)) * rnd.choice((1, -1))) * 4) / 4
            shares = {n: round(rnd.choice((.3, 3, 12, 40)) * rnd.random(), 1) for n in at if re.fullmatch("[CP][1-7]", n) and rnd.random() < .95}
            cases.append((at, {n: shares[n] for n in sorted(shares)}, price))
        got = run(self.SRC + f"\nconsole.log(JSON.stringify({json.dumps(cases)}.map(([lv, sh, p]) => ckWeight(lv, sh, p, 'flip'))));")
        joined = thin = 0
        for (lv, shares, price), rows in zip(cases, got):
            want = self.by_hand(lv, shares, price)
            self.assertEqual([(r["p"], r["names"], r["share"], r.get("line", True)) for r in rows], [(r["p"], r["names"], r["share"], r["line"]) for r in want], (lv, shares, price))
            for r, w in zip(rows, want):
                if w["share"] is not None:
                    self.assertEqual(r["tone"], {"C": "--pos", "P": "--neg"}[w["side"]])
                self.assertEqual(r["dash"], r["names"][0] in ("ZG", "flip"))
            joined += sum(len(r["names"]) > 1 for r in rows)
            thin += sum(r.get("line") is False for r in rows)
        self.assertGreater(min(joined, thin), 100)

    def test_a_bar_stands_at_its_own_strike(self):
        """29 Dec 2026: C2's bar stood at zero gamma's price, and P2's at the put wall's (made-up prices)."""
        def of(lv, shares, price=21000):
            return run(self.SRC + f"\nconsole.log(JSON.stringify(ckWeight({json.dumps(lv)}, {json.dumps(shares)}, {price}, '0DTE flip').map(r => ({{...r, off: ckOwn(r)}}))));")
        top = {"C1": 40}
        row, = [r for r in of({"C1": 21300, "ZG": 21003.25, "C2": 21000, "C3": 20998}, {**top, "C2": 12, "C3": 5}) if "C2" in r["names"]]
        self.assertEqual((row["p"], row["names"], row["share"], row["css"], row["tone"], row["dash"]), (21000, ["ZG", "C2", "C3"], 12, "--zg", "--pos", True))
        self.assertEqual((row["says"][0], row["off"]), ("Zero gamma, C2, C3", "At a price of its own here: zero gamma 21,003.25, C3 20,998.00."))
        # who joins is measured from where the row began: 20,997.5 is 5.75 from zero gamma and 21,009 is, too, but 11.5 from each other
        both = of({"C1": 21300, "ZG": 21003.25, "C2": 20997.5, "flip": 21009}, {**top, "C2": 12})
        self.assertEqual([(r["p"], r["names"]) for r in both], [(21300, ["C1"]), (20997.5, ["ZG", "C2", "0DTE flip"])])
        # a thin one brings no bar and moves nothing: the page has no C3 to C7 so small and the script does, so the two would draw one wall at two prices
        thin = of({"C1": 21300, "PW": 20900, "P4": 20903, "ZG": 21100, "flip": 21104}, {**top, "P4": 0.4})
        self.assertEqual([(r["p"], r["names"], r["share"], r.get("line", True)) for r in thin[1:]], [(21100, ["ZG", "0DTE flip"], None, True), (20900, ["PW", "P4"], None, True)])
        self.assertEqual(thin[1]["off"], "At a price of its own here: 0DTE flip 21,104.00.")
        # the heaviest line and Ab1 come last: they join by where the row began, bring no bar, and only the heaviest tells its price
        late = of({"C1": 21300, "CW": 21203, "C2": 21200, "Ab1": 21206, "heavy": 21208}, {**top, "C2": 9})
        self.assertEqual([(r["p"], r["names"], r.get("heavy")) for r in late], [(21300, ["C1"], None), (21200, ["CW", "C2"], True)])
        self.assertEqual(late[1]["off"], "At a price of its own here: call wall 21,203.00, heaviest line 21,208.00.")
        self.assertEqual(of({"C1": 21300, "CW": 21300}, top)[0]["off"], "")

    def pine(self, price: float):
        """joinRow and nearIdx of the script as they stand there, only written as Python, and the rows they fill."""
        def python(name):
            head, body = re.search(rf"^{name}\(([^)]*)\) =>\n((?:    .*\n)+)", PINE.replace("\r", ""), re.M).groups()
            out = [f"def {name}({', '.join(p.split()[-1] for p in head.split(','))}):"]
            for x in body.splitlines():
                x = re.sub(r"^(\s*)(?:int|float|Row) (\w+ =)", r"\1\2", x).split("  //")[0].replace(":=", "=").replace("else if", "elif")
                x = re.sub(r"^(\s*)for \[i, q\] in a", r"\1for i, q in enumerate(a)", x)
                if re.match(r"\s*//", x):
                    continue
                out.append(x + ":" if re.match(r"\s*(if|elif|else|for)\b", x) else x)
            out[-1] = "    return " + out[-1].strip()
            return "\n".join(out).replace("true", "True")

        class Rows(dict):
            __getattr__, __setattr__ = dict.__getitem__, dict.__setitem__
        space = type("space", (), {})
        array, math_, row, ticks = space(), space(), space(), space()
        array.get, array.set, array.push = lambda a, i: a[i], lambda a, i, v: a.__setitem__(i, v), lambda a, v: a.append(v)
        math_.max, math_.abs, ticks.mintick = max, abs, 0.25
        row.new = lambda *a: Rows(zip(("p", "name", "col", "share", "side", "st", "tr", "tip"), a))
        class na:                                                     # na is a value and a function there
            def __new__(cls, x):
                return x is None
        env = {"array": array, "math": math_, "Row": row, "syminfo": ticks, "na": na, "close": price, "mergePct": self.MERGE, "rows": [], "rowP": [], "rowAt": [],
               "cap": lambda t: t[:1].upper() + t[1:], "fmtPx": lambda p: f"{p:,.2f}".rstrip("0").rstrip(".")}
        exec(python("nearIdx").replace("best = na\n", "best = None\n") + "\n" + python("joinRow"), env)
        return env

    def pine_rows(self, lv: dict, shares: dict, price: float, late=()) -> list:
        """fillRows' order: the lines, the late ones (HV, AG), and then the thin ranks, each only where a line stands."""
        env, top = self.pine(price), max(shares.values(), default=0)
        join = lambda n, share: env["joinRow"](lv[n], n, n, share, None if share is None else n[0], "dash" if n in ("ZG", "flip") else "solid", 20, f"about {n}")
        for n in [n for n in self.ORDER if n in lv and not shares.get(n, top) < top * self.THIN] + [n for n in late if n in lv]:
            join(n, shares.get(n))
        for n in [n for n in shares if shares[n] < top * self.THIN]:
            if env["nearIdx"](env["rowP"], lv[n]) >= 0:
                join(n, None)
        self.assertEqual(env["rowAt"], [r["p"] for r in env["rows"]])      # what the drawing sorts by
        for r in env["rows"]:                                         # the hover text as drawRows ends it
            px = env["fmtPx"](r["p"])
            r["tip"] = ("\n" + r["tip"]).replace("\n" + px + "  ", "\n")[1:].split("\n")
        return sorted(env["rows"], key=lambda r: -r["p"])

    def test_the_script_and_the_page_on_made_up_levels(self):
        self.assertIn('str.replace_all("\\n" + r.tip, "\\n" + px + "  ", "\\n")', PINE)
        self.assertEqual(PINE.count("array.sort_indices(rowAt"), 2)
        self.assertNotIn("array.sort_indices(rowP", PINE)
        self.assertIn("joinRow(p, k, cZG, na, na, ", PINE)                 # a thin rank: only its name
        small = lambda n, sh: re.fullmatch("[CP][3-7]", n) and sh.get(n, 99) < self.THIN * max(sh.values())      # the page never has these (rankedLevels)
        rnd, cases = random.Random(29), []
        for _ in range(500):
            price = rnd.uniform(24000, 26000)
            ranks = [f"{s}{i}" for s in "CP" for i in range(1, 8) if rnd.random() < .8]
            at = dict(zip(ranks, (float(x) for x in rnd.sample(range(24000, 26000, 10), len(ranks)))))      # a strike has one rank
            shares = {n: round(rnd.choice((.2, 3, 12, 40)) * rnd.random(), 1) for n in ranks}
            for n in ("CW", "PW", "ZG", "flip", "HV", "AG"):
                if rnd.random() < .85:
                    at[n] = (rnd.choice(list(at.values())) if at and rnd.random() < .8 else price) + rnd.choice((0, 1.5, 3.25, 6.5, 7, 9)) * rnd.choice((1, -1))
            cases.append((at, shares, price))
        page = run(self.SRC + f"\nconsole.log(JSON.stringify({json.dumps([[{n: p for n, p in lv.items() if n not in ('HV', 'AG') and not small(n, sh)}, sh, p] for lv, sh, p in cases])}.map(([lv, sh, p]) => ckWeight(lv, sh, p, 'flip'))));")
        moved = 0
        for (lv, shares, price), rows in zip(cases, page):
            pine = self.pine_rows(lv, shares, price)
            self.assertEqual([(r["p"], [n for n in r["name"].split(", ") if not small(n, shares)], r["share"], r["st"] == "dash") for r in pine],
                             [(r["p"], r["names"], r["share"], r["dash"]) for r in rows if r.get("line") is not False] if "flip" not in [r["name"][:4].lower() for r in pine] else
                             [(r["p"], [r["names"][0].capitalize() if r["names"][0] == "flip" else r["names"][0], *r["names"][1:]], r["share"], r["dash"]) for r in rows if r.get("line") is not False])
            for r in [*pine, *self.pine_rows(lv, shares, price, ("HV", "AG"))]:
                names = [n[0].lower() + n[1:] if n == "Flip" else n for n in r["name"].split(", ")]
                bar = next((n for n in names if n in shares and shares[n] >= self.THIN * max(shares.values())), None)
                self.assertEqual((r["p"], r["share"]), (lv[bar or names[0]], shares.get(bar)))      # the bar is at its strike, and a row without one at its first name's price
                own = lambda n: "" if lv[n] == r["p"] else f"{lv[n]:,.2f}".rstrip("0").rstrip(".") + "  "
                self.assertEqual(r["tip"], [f"{own(n)}about {n}" for n in names])      # and no other price is lost
                moved += lv[names[0]] != r["p"]
            for r in rows:
                self.assertEqual(r["own"], {n: lv[n] for n in r["names"]})
            self.assertEqual(len({r["p"] for r in rows}), len(rows))      # no two rows end at one price
        self.assertGreater(moved, 300)

    def test_directors_lines_are_the_ladders(self):
        """29 Dec 2026: beside the ladder's one row of zero gamma and the flip Director drew two lines, and a line of C1 and the call wall stood at the
        wall's price, not at C1's as on the ladder and on TradingView."""
        rnd, cases = random.Random(8), []
        for _ in range(400):
            price, at = rnd.uniform(20000, 30000), {}
            for n in ("C1", "P1", "CW", "PW", "ZG", "C2", "P2", "flip", "C3", "P3", "P4"):
                if rnd.random() < .8:
                    base = rnd.choice(list(at.values())) if at and rnd.random() < .5 else price * (1 + rnd.uniform(-.01, .01))
                    at[n] = base + price * rnd.choice((0, 1.1e-4, 2.3e-4, 2.7e-4, 3.3e-4, 5e-4)) * rnd.choice((1, -1))
            shares = {n: round(rnd.uniform(6, 40), 1) for n in at if n[1:].isdigit()} if rnd.random() < .8 else {}
            if "P1" in shares and rnd.random() < .3:
                shares["P1"] = .2                                     # next to nothing: it joins last
            if any(2.95e-4 < abs(a - b) / price < 3.05e-4 for a in at.values() for b in at.values()):
                continue                                              # Director measures the 0.03% from the level, the ladder from the price
            cases.append((at, price, shares))
        got = run(self.SRC + "\n".join([line("const DR_MIN"), line("const drNear"), line("const drAt"), line("const drSame"), line("function drSince("), line("const drRank"), line("const drShare"), piece("function drRows("), piece("function drLevels("), piece("function drMore(")]) + f"\nconst cases = {json.dumps(cases)};" + """
            const weak = n => /^[CP][3-9]$/.test(n), named = r => { const main = r.names.filter(n => !weak(n)), bar = r.names.find(n => r.share != null && n[1] > 0); return !main.length ? [r.names[0]] : bar && weak(bar) ? [...main, bar] : main; };
            console.log(JSON.stringify(cases.map(([lv, p, sh]) => [ckWeight(lv, sh, p, "flip").map(r => [r.p, named(r).sort(), r.share]),
              [...drLevels(null, 0, lv, sh), ...drMore({steps: []}, 0, lv, 0, sh)].map(l => [l.v, [l.k, ...l.also].sort(), drShare({shares: sh}, l)]).sort((a, b) => b[0] - a[0])])));""")
        for case, (ladder, film) in zip(cases, got):
            self.assertEqual(film, ladder, case)
        self.assertGreater(sum(len(names) > 1 for ladder, _ in got for _, names, _ in ladder), 100)

    def test_the_words_and_no_shares(self):
        rows = run(self.SRC + """\nconsole.log(JSON.stringify(ckWeight({C2: 104, flip: 104.01, P1: 96, PW: 96, ZG: 90, Ab1: 96, CW: 120}, undefined, 101, "0DTE flip")))""")
        self.assertEqual([r["says"] for r in rows], [["Call wall", "CW"], ["C2, 0DTE flip", "C2, flip"], ["P1, put wall", "P1, PW"], ["Zero gamma", "ZG"]])
        self.assertTrue(all(r["share"] is None and "line" not in r for r in rows))      # a past time saved without shares: thin lines, no made-up weight

    def test_as_heavy_as_on_tradingview(self):
        px = re.search(r"math\.max\(1, math\.round\(share / ([\d.]+)\)\)", PINE)[1]
        big, mid = re.search(r"share >= (\d+) \? \(small \? size\.normal : size\.large\) : share >= (\d+) \?", PINE).groups()
        self.assertIn('string t = share < 0.5 ? "<1%" : str.tostring(math.round(share)) + "%"', PINE)
        shares = [None, *(x / 10 for x in range(0, 700, 3))]
        got = run(line("const wtLine") + f"\nconsole.log(JSON.stringify({json.dumps(shares)}.map(s => [wtLine(s), wtSize(s), s == null ? null : wtPct(s)])));")
        up = lambda x: math.floor(x + .5)                             # as both languages round
        for s, g in zip(shares, got):
            self.assertEqual(g, [1 if s is None else min(8, max(1, up(s / float(px)))), 0 if s is None else 2 if s >= int(big) else 1 if s >= int(mid) else 0,
                                 None if s is None else "<1%" if s < .5 else f"{up(s)}%"], s)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class WhereTheRowsStand(unittest.TestCase):
    """The By weight column: every level once, each as near to its own height as the others leave it."""
    SRC = "\n".join([piece("function tagPlaces("), line("const wtLine"), line("const WT_TYPE"), piece("function wtPlaces(")])

    def test_no_row_touches_another_and_none_is_lost_in_silence(self):
        rnd, cases = random.Random(7), []
        for _ in range(400):
            H, fs = rnd.choice((190, 330, 560)), rnd.choice((11, 12, 14))
            rows = [{"p": 1000 - at, "at": at, "share": rnd.choice((None, rnd.uniform(0, 9), rnd.uniform(0, 60)))} for at in (rnd.uniform(-1.2 * H, 2.2 * H) for _ in range(rnd.randint(1, 19)))]
            cases.append((sorted(rows, key=lambda r: -r["p"]), H, fs))
        got = run(self.SRC + f"\nconsole.log(JSON.stringify({json.dumps(cases)}.map(c => wtPlaces(...c))));")
        folds = dropped = 0
        for (rows, H, fs), out in zip(cases, got):
            self.assertEqual([r["p"] for r in out if "fold" not in r], sorted((r["p"] for r in out if "fold" not in r), reverse=True))
            for a, b in zip(out, out[1:]):
                self.assertGreaterEqual(b["y"] - a["y"], (a["h"] + b["h"]) / 2 - 1e-6)
            self.assertGreaterEqual(out[0]["y"] - out[0]["h"] / 2, -1e-6)
            self.assertLessEqual(out[-1]["y"] + out[-1]["h"] / 2, H + 1e-6)
            for side, beyond in ((1, lambda r: r["at"] < 0), (-1, lambda r: r["at"] > H)):
                far, here = [r["p"] for r in rows if beyond(r)], [r for r in out if r["out"] == side]
                self.assertLessEqual(len(here), 4)                      # three and the line that names the others: seven had pushed the picture's own levels away
                named = [r["p"] for r in here if "fold" not in r] + [f["p"] for r in here for f in r.get("fold", [])]
                self.assertLessEqual(set(named), set(far))
                folds += any("fold" in r for r in here)
            seen = {r["p"] for r in out} | {f["p"] for r in out for f in r.get("fold", [])}
            left = [r for r in rows if r["p"] not in seen]
            if left:                                                    # only where the column is full, and nothing in the picture before what is outside it
                dropped += 1
                self.assertGreater(sum(r["h"] for r in out) + 2.1 * fs, H)
                if any(0 <= r["at"] <= H for r in left):
                    self.assertFalse(any(r["out"] for r in out))
        self.assertGreater(min(folds, dropped), 20)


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

    def test_no_name_stands_over_the_words_on_top(self):
        """29 Dec 2026: "GEX Tue 10:32 AM" ran under the name of the highest level on the Heatmap."""
        got = run(piece("function tagPlaces(") + piece("function tagLayout(") + "\nconsole.log(JSON.stringify([0, 20].map(top => tagLayout([3, 9, 60].map(at => ({at: Math.max(top, at)})), 16, 385, top).map(q => q.y))));")
        self.assertEqual(got, [[8, 24, 60], [28, 44, 60]])
        self.assertIn("at: at < 0 || at > Hpx ? -1 : Math.max(lab, Math.min(at, low))}; }), fs * 1.25, low, lab)", JS)      # `lab`: the bottom of those words

    def test_a_days_label_keeps_clear_of_the_names(self):
        """29 Dec 2026: "Tue Dec 29 open" ran under the names of the price chart from the bell until after 10 AM ET."""
        got = run(line("const openX = ") + "\nconsole.log(JSON.stringify([[100, 50, 4, 300, -Infinity], [250, 50, 4, 300, 160], [250, 50, 4, 300, 190], [30, 50, 4, 60, -Infinity], [310, 50, 4, 300, 0]].map(a => openX(...a))));")
        self.assertEqual(got, [104, 196, None, None, None])      # right of its line; left of it; the label before in the way; past the edge; the line under the names

    def test_one_alone_keeps_its_own_place(self):
        self.assertEqual([[q["at"], q["y"]] for q in self.layouts([[{"name": "a", "at": 50}, {"name": "b", "at": 70}, {"name": "c", "at": 78}, {"name": "d", "at": 400}]])[0]], [[50, 50], [70, 66], [78, 82]])


if __name__ == "__main__":
    unittest.main()
