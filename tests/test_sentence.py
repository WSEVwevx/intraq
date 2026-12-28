"""The sentence under the Levels price (2040 redesign, Phase 4): fixed templates, never a banned word, and every number
a level's own price. No distances: the price they would be measured from is delayed (owner, 24 Dec 2026)."""
import itertools
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()
BANNED = ("buy", "sell", "should", "target", "will")


def _src(name):
    head = f"function {name}(o){{"
    return head + JS.split(head, 1)[1].split("\n}\n", 1)[0] + "\n}"


def say(cases):
    num = re.search(r"^const num = .*$", JS, re.M).group(0)
    gamma = "const SAY_GAMMA = " + JS.split("const SAY_GAMMA = ", 1)[1].split(";\n", 1)[0] + ";"
    src = "\n".join([num, gamma, _src("stateSentence"), f"console.log(JSON.stringify({json.dumps(cases)}.map(stateSentence)))"])
    return json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)


BASE = {"m": "NQ", "regime": "NEGATIVE", "ref": 25099.91, "zg": None, "zgStatus": "NO CROSSING within +/-5.0% of reference",
        "emd": 1254.4, "cw": 28881.5, "pw": 24770.0}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Templates(unittest.TestCase):
    def test_no_crossing(self):
        self.assertEqual(say([BASE])[0],
                         "NQ has no zero-gamma crossing within ±5.0% of the price; modeled dealer gamma is negative throughout "
                         "that range, where hedging tends to add to moves. The put wall, 24,770.00, is below the price; "
                         "the call wall, 28,881.50, is above the price.")

    def test_an_earlier_sessions_reading_is_past_tense_with_its_day(self):
        got = say([dict(BASE, past="Wed, Nov 25"), dict(BASE, zgStatus="", past="Wed, Nov 25")])
        self.assertEqual(got[0], "As of Wed, Nov 25, NQ had no zero-gamma crossing within ±5.0% of the price; modeled dealer "
                                 "gamma was negative throughout that range, where hedging tends to add to moves. The put wall, "
                                 "24,770.00, was below the price; the call wall, 28,881.50, was above the price.")
        self.assertTrue(got[1].startswith("As of Wed, Nov 25, zero gamma for NQ was unavailable;"), got[1])
        self.assertNotRegex(got[0], r"\b(is|has)\b")

    def test_a_crossing_and_its_side(self):
        below, above = say([{**BASE, "zg": 25510.25, "regime": "NEGATIVE"}, {**BASE, "zg": 24600.0, "regime": "POSITIVE"}])
        self.assertTrue(below.startswith("NQ is below zero gamma (25,510.25); modeled dealer gamma is negative, "
                                         "where hedging tends to add to moves."), below)
        self.assertTrue(above.startswith("NQ is above zero gamma (24,600.00); modeled dealer gamma is positive, "
                                         "where hedging tends to lean against moves."), above)

    def test_price_across_zero_gamma_since_the_calculation(self):
        # the price is the one of now, the regime the last calculation's: never "below zero gamma; gamma is positive" in one breath
        got = say([{**BASE, "zg": 25510.25, "regime": "POSITIVE", "over": "6:00 PM ET"}])[0]
        self.assertTrue(got.startswith("NQ is below zero gamma (25,510.25) now; at the last calculation, 6:00 PM ET, it was on the other side, "
                                       "and modeled dealer gamma was positive. The put wall,"), got)
        self.assertNotIn("lean", got)

    def test_on_a_level_reads_at(self):
        s = say([{**BASE, "zg": 25100.2, "pw": 25099.6}])[0]
        self.assertIn("NQ is at zero gamma (25,100.20)", s)
        self.assertIn("The put wall, 25,099.60, is at the price;", s)

    def test_missing_parts_say_unavailable(self):
        a, b, c = say([{**BASE, "zgStatus": "UNAVAILABLE", "regime": "UNAVAILABLE"}, {**BASE, "cw": None, "pw": None},
                       {**BASE, "emd": None}])
        self.assertTrue(a.startswith("Zero gamma for NQ is unavailable; modeled dealer gamma is unavailable."), a)
        self.assertIn("The put wall is unavailable; the call wall is unavailable.", b)
        self.assertEqual(c, say([BASE])[0])                      # the expected move is not in the sentence

    def test_an_estimate_reads_like_any_reading(self):
        # the owner's call (27 Nov 2026): the levels are known to be an estimate; the source line names it, not the sentence
        a, b = say([{**BASE, "backup": True}, BASE])
        self.assertEqual(a, b)
        self.assertTrue(a.startswith("NQ has no zero-gamma crossing"), a)

    def test_no_banned_word_in_any_template(self):
        cases = [{**BASE, "m": m, "regime": r, "zg": zg, "zgStatus": st, "cw": cw, "pw": pw, "emd": em}
                 for m, r, (zg, st), cw, pw, em in itertools.product(
                     ("NQ", "ES"), ("POSITIVE", "NEGATIVE", "INDETERMINATE", "UNAVAILABLE", None),
                     ((25500.0, "ESTIMATE"), (24000.0, "ESTIMATE"), (25099.9, "ESTIMATE"), (None, BASE["zgStatus"]), (None, "UNAVAILABLE"), (None, "")),
                     (28881.5, None), (24770.0, None), (1254.4, None))]
        for s in say(cases):
            for w in BANNED:
                self.assertNotRegex(s.lower(), rf"\b{w}\b", s)
            self.assertNotIn("undefined", s)
            self.assertNotIn("NaN", s)

    def test_the_sides_are_the_tiles_sides_and_no_distance_is_written(self):
        strip = JS.split('$("keyStrip").innerHTML', 1)[0].rsplit("function renderStats", 1)[1]
        self.assertIn('const away = v => v == null ? "" : num(Math.abs(v - px), 0) === "0" ? "at the price" : `${v > px ? "above" : "below"} the price`;', strip)
        self.assertIn("const px = oldDay(s.asof) ? fut : pxNow(w).price;", strip)          # the sentence and the tiles: one price, the one of now
        self.assertIn("rOld = oldDay(s.asof), px = rOld ? ref : q.price;", JS)
        for s in say([BASE, {**BASE, "zg": 25510.25}]):
            self.assertNotRegex(s, r"pts|σ")


class Placement(unittest.TestCase):
    def test_under_the_price_and_escaped(self):
        hero = JS.split("function renderHero(", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('<p class="lvh-say" id="lvSay">${esc(stateSentence({m: market, regime: s.regime, ref: px, zg: zgp,', hero)
        self.assertIn("cw: lvPrice(L.call_wall), pw: lvPrice(L.put_wall), past: rOld, over}))}</p>", hero)


if __name__ == "__main__":
    unittest.main()
