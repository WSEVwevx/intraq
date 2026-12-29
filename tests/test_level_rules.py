"""gexpro/level_rules.py, the register of the rules that say what price did at a level, held against the code: its names and numbers,
who calls what, eight made-up days with every rule's answer, and the copies of a rule against the rule."""
import ast
import functools
import importlib
import inspect
import json
import math
import random
import re
import shutil
import unittest
from datetime import datetime, timezone
from pathlib import Path

from briefings import morning
from gexpro import flow_study, reaction_lab, registered, visits
from gexpro.level_rules import KINDS, RULES
from gexsys import session
from gexsys.quant import odds
from tests import test_cockpit as cockpit
from trackrecord import backtest, reach, reactions, score, wall_slip

ROOT = Path(__file__).resolve().parents[1]
PRODUCT = [f.relative_to(ROOT).as_posix() for p in ("gexsys", "gexpro", "trackrecord", "briefings", "feeds") for f in sorted((ROOT / p).rglob("*.py"))]
FIELDS = {"words", "fn", "decided", "version", "constants", "prices", "kind", "used_by", "copies"}


def text(file):
    return (ROOT / file).read_text(encoding="utf-8")


def split(fn):
    file, name = fn.split(":")
    return file, name


def module(file):
    return importlib.import_module(file.removesuffix(".py").replace("/", "."))


@functools.cache
def tree(file):
    return ast.parse(text(file))


def function(file, name):
    """The function's part of the syntax tree, wherever in the file it stands; None without one."""
    return next((n for n in ast.walk(tree(file)) if isinstance(n, ast.FunctionDef) and n.name == name), None)


def reached_through(file, name):
    """The names at the top of a rule's file that end in the rule: itself, what calls it, what calls that."""
    top = {n.name: {x.id for x in ast.walk(n) if isinstance(x, ast.Name)} for n in tree(file).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    got = {name}
    while more := {k for k, uses in top.items() if k not in got and uses & got}:
        got |= more
    return got


def imported(file):
    """{(module, name)}: what a file takes from other modules, by `from module import name` or as `module.name`."""
    package, got, own = file.split("/")[:-1], set(), {}
    every = list(ast.walk(tree(file)))
    for n in every:
        if isinstance(n, ast.ImportFrom):
            base = ".".join((package[:len(package) - n.level + 1] if n.level else []) + ([n.module] if n.module else []))
            for x in n.names:
                got.add((base, x.name))
                own[x.asname or x.name] = f"{base}.{x.name}"
        elif isinstance(n, ast.Import):
            own.update({x.asname: x.name for x in n.names if x.asname})
    return got | {(own[n.value.id], n.attr) for n in every if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in own}


class TheRegisterIsTheCode(unittest.TestCase):
    def test_every_entry_is_whole(self):
        for k, r in RULES.items():
            self.assertEqual(set(r), FIELDS, k)
            self.assertIn(r["kind"], KINDS, k)
            self.assertTrue(r["words"].endswith(".") and r["prices"] and r["used_by"], k)
            datetime.strptime(r["decided"], "%Y-%m-%d")
        self.assertEqual(set(KINDS), {r["kind"] for r in RULES.values()})
        self.assertEqual(len({r["fn"] for r in RULES.values()}), len(RULES))

    def test_every_function_and_file_is_there(self):
        for k, r in RULES.items():
            for fn in [r["fn"], *r["copies"]]:
                file, name = split(fn)
                there = f"\nfunction {name}(" in text(file) if file.endswith(".js") else function(file, name)
                self.assertTrue(there, f"{k}: no {fn}")
            for file in r["used_by"]:
                self.assertTrue((ROOT / file).is_file(), f"{k}: no {file}")

    def test_the_numbers_are_the_codes(self):
        for k, r in RULES.items():
            file, name = split(r["fn"])
            for c, want in r["constants"].items():
                with self.subTest(rule=k, constant=c):
                    if c.endswith("()"):                                     # written inside a function
                        inside = [n.value for n in ast.walk(function(file, c[:-2])) if isinstance(n, ast.Constant)]
                        self.assertLessEqual(set(want), set(inside))
                    elif c.startswith("rules."):                             # in the definition the code reads
                        self.assertEqual(json.loads(text(r["version"]))["rules"][c[6:]], want)
                    elif file.endswith(".js"):
                        self.assertEqual(float(re.search(rf"^const (?:.*, )?{c} = ([\d.]+)[,;]", text(file), re.M)[1]), want)
                    else:
                        m = module(file)
                        self.assertEqual(getattr(m, c) if hasattr(m, c) else inspect.signature(getattr(m, name)).parameters[c].default, want)

    def test_the_definition_is_the_one_the_code_reads(self):
        for k, r in RULES.items():
            if r["version"]:
                d = json.loads(text(r["version"]))
                self.assertEqual(f"v{d['version']}", Path(r["version"]).stem, k)
                self.assertGreaterEqual(d["written"][:10], r["decided"], k)
        read = {"slip": wall_slip.DEFINITION, "hour": reaction_lab.DEFINITION, "expiry_hour": registered.DEFS["first_expiry_levels"],
                "overshoot": registered.DEFS["level_overshoot"], "visit": registered.DEFS["heavy_lines"]}
        for k, path in read.items():
            self.assertEqual((ROOT / RULES[k]["version"]).resolve(), path.resolve(), k)
        self.assertEqual({k for k, r in RULES.items() if r["version"]}, {*read, "day"})
        # Quant has one definition for all its panels, with a new number for each change: this rule's words in the newest are still the first ones
        newest = max((ROOT / "studies" / "quant").glob("v*.json"), key=lambda f: int(f.stem[1:]))
        first, now = json.loads(text(RULES["day"]["version"]))["odds"], json.loads(newest.read_text(encoding="utf-8"))["odds"]
        self.assertEqual([first[x] for x in ("touched", "held")], [now[x] for x in ("touched", "held")])

    def test_everyone_who_calls_a_rule_is_named(self):
        takes = {f: imported(f) for f in PRODUCT}
        for k, r in RULES.items():
            file, name = split(r["fn"])
            if file.endswith(".js"):
                callers = {f.relative_to(ROOT).as_posix() for f in (ROOT / "dashboard" / "js").glob("*.js") if f"{name}(" in f.read_text(encoding="utf-8")}
            else:
                want = {(file.removesuffix(".py").replace("/", "."), n) for n in reached_through(file, name)}
                callers = {f for f, got in takes.items() if got & want}
            with self.subTest(rule=k):
                self.assertTrue(callers)
                missing = callers - set(r["used_by"]) - {split(c)[0] for c in r["copies"]}
                self.assertEqual(missing, set(), f'name it in RULES["{k}"]["used_by"] of gexpro/level_rules.py, with what it does there')


# ---------------------------------------------------------------- made-up days
EM, REF, LEVEL, T0 = 100.0, 1000.0, 1040.0, 1_799_999_700                     # T0: the 9:30 open, on a whole five minutes
# A day is {minutes after the open: price}, straight lines between them. One move is 100 points; the plan was made, and the day before closed,
# at 1,000; the level, call wall and zero gamma in one, is at 1,040.
DAYS = {
    "turns at the level": {0: 1010, 60: 1040, 90: 1000, 389: 990},
    "comes near, no more": {0: 1010, 60: 1036, 90: 1000, 389: 990},
    "through by 8, back by the close": {0: 1010, 60: 1048, 120: 1000, 389: 990},
    "goes through and stays": {0: 1010, 60: 1040, 120: 1070, 389: 1070},
    "jumped over before the open": {0: 1060, 60: 1045, 90: 1080, 389: 1080},
    "opens at the level": {0: 1040, 30: 1010, 389: 1010},
    "opens near the level, turns there": {0: 1028, 30: 1028, 60: 1040, 90: 1000, 389: 990},      # 12 points off: more than twice the widest touch
    "comes half an hour before the close": {0: 1010, 340: 1010, 360: 1040, 389: 1025},
}
# worked out by hand from the rules' words before the code was asked
ANSWERS = {
    "turns at the level": {
        "close": "held", "crossed": True, "first": "bounce bounce bounce", "page": "bounce", "slip": "held", "hour": "reject", "expiry_hour": "held",
        "overshoot": 0.0, "visit": "turned", "twelve_days": "1 of 1", "day": "held", "reach": False, "brief": "held"},
    "comes near, no more": {
        "close": "held", "crossed": False, "first": "untouched", "page": None, "slip": "held", "hour": "reject", "expiry_hour": "untouched",
        "overshoot": None, "visit": None, "twelve_days": None, "day": "untouched", "reach": False, "brief": "held"},
    "through by 8, back by the close": {
        "close": "held", "crossed": True, "first": "stall break bounce", "page": "break", "slip": "broke", "hour": "break", "expiry_hour": "broke",
        "overshoot": 0.08, "visit": "through", "twelve_days": "0 of 1", "day": "held", "reach": True, "brief": "held"},
    "goes through and stays": {
        "close": "broke", "crossed": True, "first": "stall break break", "page": "break", "slip": "broke", "hour": "break", "expiry_hour": "broke",
        "overshoot": 0.125, "visit": "through", "twelve_days": "0 of 1", "day": "broke", "reach": True, "brief": "broke"},
    "jumped over before the open": {
        "close": "broke", "crossed": False, "first": "untouched", "page": None, "slip": "broke", "hour": "gap_through", "expiry_hour": "untouched",
        "overshoot": None, "visit": None, "twelve_days": None, "day": "broke", "reach": False, "brief": "broke"},
    "opens at the level": {
        "close": "held", "crossed": True, "first": "no side", "page": None, "slip": "held", "hour": "at_open", "expiry_hour": "no side",
        "overshoot": None, "visit": None, "twelve_days": None, "day": "held", "reach": False, "brief": "held"},
    "opens near the level, turns there": {
        "close": "held", "crossed": True, "first": "bounce bounce bounce", "page": "bounce", "slip": "held", "hour": "reject", "expiry_hour": "held",
        "overshoot": 0.0, "visit": "turned", "twelve_days": "1 of 1", "day": "held", "reach": False, "brief": "held"},
    "comes half an hour before the close": {
        "close": "held", "crossed": True, "first": "stall bounce", "page": "bounce", "slip": "held", "hour": "stall", "expiry_hour": "late",
        "overshoot": 0.0, "visit": "open", "twelve_days": "1 of 1", "day": "held", "reach": False, "brief": "held"},
}


def price(day, m):
    at = sorted(day.items())
    (a, p), (b, q) = next((x, y) for x, y in zip(at, at[1:]) if x[0] <= m <= y[0])
    return p + (q - p) * (m - a) / (b - a)


def minutes(day, ratio=1.0):
    """[[minute, high, low, close]] in the futures' prices: each bar goes from its minute's price to the next one's."""
    ends = [(price(day, m), price(day, min(m + 1, 389))) for m in range(390)]
    return [[m, max(x) * ratio, min(x) * ratio, x[1] * ratio] for m, x in enumerate(ends)]


def word(held):
    return "held" if held else "broke"


def answers(day, ratio):
    bars, idx = minutes(day, ratio), minutes(day)
    o, h, lo, c = day[0], max(b[1] for b in idx), min(b[2] for b in idx), idx[-1][3]
    plan, bar = {"session": "2026-12-22", "ref": REF, "em": EM, "cw": LEVEL, "zg": LEVEL}, {"open": o, "high": h, "low": lo, "close": c}
    rec, out = {"ratio": ratio, "em": EM, "index_open": o, "bars": bars, "close_min": 390}, score.grade(plan, bar)
    past = wall_slip.through(plan, out, "cw")
    got = {"close": word(out["cw"]["held"]) if out["cw"]["touched"] else "untouched", "crossed": out["zg"]["crossed"],
           "slip": "untouched" if past is None else word(wall_slip.held(past)), "expiry_hour": registered.reach(rec, LEVEL)}
    x = reactions.react(rec, LEVEL)
    got["first"] = "no side" if x is None else " ".join(x["out"].values()) if x["touched"] else "untouched"
    x = reaction_lab.classify(LEVEL * ratio, {"market": "NQ", "em": EM * ratio, "open": o * ratio, "prev_close": REF * ratio, "bars": bars},
                              reaction_lab.definition()[0]["rules"])
    got["hour"] = x.get("outcome", x["cat"])
    before = lambda m: next(b[3] for b in reversed(idx) if b[0] < m)
    runs = [registered.lo_past(idx, m, 1 if LEVEL > before(m) else -1, LEVEL, EM) for m in registered.SLOTS]
    got["overshoot"] = next((round(r, 6) for r in runs if r is not None), None)
    w = visits.through_day([[T0 + 60 * m, 0, a, b, e] for m, a, b, e in bars],
                           visits.in_force([(T0 + t, EM * ratio, [(LEVEL, LEVEL * ratio)]) for t in range(-120, 390 * 60, 1800)]))
    got["visit"] = w.visits[0]["ended"] or "open" if w.visits else None
    fives = [[T0 + 60 * m, 0, max(b[1] for b in bars[m:m + 5]), min(b[2] for b in bars[m:m + 5]), bars[m + 4][3]] for m in range(0, 390, 5)]
    saved = {"asof": datetime.fromtimestamp(T0 - 600, timezone.utc).isoformat(), "call_wall": {"price": LEVEL}, "futures_map": {"factor": ratio, "offset": 0.0}}
    x = session.reaction_stats([saved], fives, 1.0).get("CW")
    got["twelve_days"] = x and f"{x['held']} of {x['n']}"
    x = odds.record([{"session": plan["session"], "plan": plan, "outcome": out}], "2026-12-23")["types"]["CW"]
    got["day"] = word(x["held"]) if x["touched"] else "untouched"
    past_day = reach.excursions({"2026-12-21": bar, "2026-12-22": bar}, {"2026-12-21": 100 * EM / o * math.sqrt(reach.YEAR)})      # one unit: 100 points
    got["reach"] = reach.share(past_day, True, (LEVEL - REF) / EM - morning.TOUCH) == (1, 1)
    x = morning.grade({"price": REF * ratio, "claims": {"factor": ratio, "em": EM * ratio}, "levels": [{"price": LEVEL * ratio, "wall": True, "reach": .5}]}, out)
    got["brief"] = word(x[1]["hit"]) if x[0]["hit"] else "untouched"
    return got


class MadeUpDays(unittest.TestCase):
    maxDiff = None

    def test_each_rule_says_what_its_words_say(self):
        for name, day in DAYS.items():
            for ratio in (1.0, 1.0117):                                      # a rule must not hang on how far the futures are from the index
                want = {k: v for k, v in ANSWERS[name].items() if k != "page"}
                with self.subTest(day=name, ratio=ratio):
                    self.assertEqual(set(ANSWERS[name]), set(RULES))
                    self.assertEqual(answers(day, ratio), want)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_page_says_the_same(self):
        for name, day in DAYS.items():
            got = cockpit.run(f"ckTouches({json.dumps(minutes(day))}, {day[0]}, [['CW', {LEVEL}]], {EM}, 390)")
            self.assertEqual(got.get("CW", {}).get("out"), ANSWERS[name]["page"], name)

    def test_a_close_on_the_level_is_where_two_rules_part(self):
        out = score.grade({"ref": REF, "em": EM, "cw": LEVEL}, {"open": 1010, "high": 1044, "low": 1000, "close": LEVEL})
        self.assertTrue(out["cw"]["held"])
        got = odds.record([{"plan": {"session": "2026-12-22", "ref": REF, "em": EM, "cw": LEVEL}, "outcome": out}], "2026-12-23")["types"]["CW"]
        self.assertEqual((got["touched"], got["held"]), (1, 0))


# ---------------------------------------------------------------- the copies of "close"
class TheCopiesOfClose(unittest.TestCase):
    """Random days, and days exactly at the tolerance or closed on the wall. The rule itself is the measure."""
    def setUp(self):
        rnd = random.Random(20261229)
        self.days = []
        for _ in range(600):
            p, em = rnd.uniform(900, 1100), rnd.uniform(5, 20)
            c = p + rnd.gauss(0, em)
            self.days.append((p, em, max(p, c) + abs(rnd.gauss(0, em / 2)), min(p, c) - abs(rnd.gauss(0, em / 2)), c))

    def judged(self, p, em, h, lo, c, level, above):
        x = score._wall(level, p, em, h, lo, c, above)
        return x["touched"], x["held"]

    def test_the_dealer_sign_tests(self):
        rnd, seen = random.Random(1), set()
        edge = [(1000.0, 100.0, h, lo, c) for h, lo, c in ((1035, 965, 1000), (1034.99, 965.01, 1000), (1045, 955, 1040), (1045, 955, 960), (1045, 955, 1040.01))]
        for p, em, h, lo, c in [*self.days, *edge]:
            up, dn = (p + 40.0, p - 40.0) if em == 100 else (p + rnd.uniform(.01, 2) * em, p - rnd.uniform(.01, 2) * em)
            got = flow_study.wall_outcomes({"call_wall": up, "put_wall": dn}, p, em, h, lo, c)
            for k, lv in (("call_wall", up), ("put_wall", dn)):
                want = self.judged(p, em, h, lo, c, lv, k == "call_wall")
                self.assertEqual((got[k]["touched"], got[k]["held"]), want)
                seen.add((k, *want))
        self.assertEqual(len(seen), 6)                                       # both walls: not touched, held, broke

    def rows(self):
        return [{"high_em": (h - p) / em, "low_em": (lo - p) / em, "move_em": (c - p) / em} for p, em, h, lo, c in self.days]

    def test_the_plain_prices_tables(self):
        close, slip = backtest.level_table(self.rows()), wall_slip.level_table(self.rows(), backtest.LEVEL_STEP, backtest.LEVEL_MAX)
        for side, sg in (("above", 1), ("below", -1)):
            for a, b in zip(close[side], slip[side]):
                got = [self.judged(p, em, h, lo, c, p + sg * a["d"] * em, sg > 0) for p, em, h, lo, c in self.days]
                self.assertEqual((a["touched"], a["held"]), (sum(t for t, _ in got), sum(k for _, k in got)))
                far = [((h - p) if sg > 0 else (p - lo)) / em - a["d"] for (p, em, h, lo, c), (t, _) in zip(self.days, got) if t]
                self.assertEqual((b["d"], b["touched"], b["held"]), (a["d"], len(far), sum(x <= .05 for x in far)))
        self.assertGreater(close["above"][3]["touched"], 50)

    def test_the_plain_price_beside_each_touched_wall(self):
        walls = [{"market": "NQ", "outcome": score.grade({"ref": p, "em": em, "cw": p + .6 * em, "pw": p - 1.1 * em}, {"open": p, "high": h, "low": lo, "close": c})}
                 for p, em, h, lo, c in self.days[:40]]
        got = backtest.wall_baseline(walls, {"NQ": {"levels": backtest.level_table(self.rows()), "overall": {"n": len(self.days)}}})
        share = {}
        for sg, d in ((1, .5), (-1, 1.0)):                                   # the plain prices nearest 0.6 above and 1.1 below
            x = [self.judged(p, em, h, lo, c, p + sg * d * em, sg > 0) for p, em, h, lo, c in self.days]
            share[sg] = sum(k for _, k in x) / sum(t for t, _ in x)
        each = [share[sg] for w in walls for k, sg in (("cw", 1), ("pw", -1)) if w["outcome"][k]["touched"]]
        self.assertGreater(len(each), 10)
        self.assertEqual((got["walls"], got["rate"], got["days"]), (len(each), round(sum(each) / len(each), 4), len(self.days)))


if __name__ == "__main__":
    unittest.main()
