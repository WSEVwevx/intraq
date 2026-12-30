"""Why a level moved, on the page (gexsys/why.py; Levels "What changed today" and the Cockpit): the page's own
whyText, run in node, names the parts largest first, gives the price move in points, says "open interest unchanged"
only when it is exactly zero, and passes a "split unavailable" reason through."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()


def cut(pattern):
    m = re.search(pattern, JS, re.S)
    if m is None:
        raise AssertionError(f"{pattern!r} moved: update this test")
    return m.group(0)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class WhyText(unittest.TestCase):
    def page(self, changes, fn="whyText"):
        src = "\n".join([cut(r"\nconst num = [^\n]*"), cut(r"\nconst money = [^\n]*"), cut(r"\nconst signed = [^\n]*"),
                         cut(r"\nconst WHY_PART = [^\n]*"), cut(r"\nconst WHY_MEASURE = [^\n]*"), cut(r"\nconst dayName = [^\n]*"),
                         *(cut(rf"\nfunction {f}\(c\)\{{\n.*?\n\}}\n") for f in ("whyText", "whyCross", "whyShort")),
                         f"console.log(JSON.stringify({json.dumps(changes)}.map({fn})));"])
        return json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)

    def test_a_level_going_back_and_forth_is_one_line(self):
        row = lambda m, what, a, b: {"t": f"2026-12-24T16:{m:02d}:01+00:00", "what": what, "frm": a, "to": b, "why": {"at": m}}
        ch = [row(1, "PW", 7462.0, 7059.0), row(5, "PW", 7059.25, 7462.25), row(6, "CW", 7512.0, 7492.0),
              row(9, "PW", 7462.5, 7058.75), row(12, "PW", 7058.75, 7411.0), row(20, "PW", 7411.0, 7058.75),
              row(21, "regime", "POSITIVE", "NEGATIVE"), row(30, "regime", "NEGATIVE", "POSITIVE"), row(31, "CW", 7492.0, 7482.0)]
        src = "\n".join([cut(r"\nfunction chgFold\(ch\)\{\n.*?\n\}\n"), f"console.log(JSON.stringify(chgFold({json.dumps(ch[::-1])})));"])
        got = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual([(c["t"][14:16], c["what"], c["frm"], c["to"], c["n"], c["first"][14:16], c["why"]["at"]) for c in got],
                         [("31", "CW", 7492.0, 7482.0, 1, "31", 31),                 # on to a third strike: its own line
                          ("30", "regime", "NEGATIVE", "POSITIVE", 2, "21", 30),
                          ("20", "PW", 7411.0, 7058.75, 2, "12", 20),
                          ("09", "PW", 7462.5, 7058.75, 3, "01", 9),                 # the newest move and its own split
                          ("06", "CW", 7512.0, 7492.0, 1, "06", 6)])
        self.assertEqual(sum(c["n"] for c in got), len(ch))                          # no move is lost
        # 29 Dec 2026: Levels counted every move and the Cockpit's timeline these lines, more than twice as many for the same list
        self.assertIn('$("chgSub").textContent = list.length ? `${list.length} change', JS)
        self.assertIn("list = chgFold(ch)", JS)
        self.assertIn("moves: k.S && chgFold(k.S.changes || [])", JS)

    def test_a_crossings_move_says_since_when_if_it_took_several_readings(self):
        at = "2026-12-28T11:30:01+00:00"
        rows = [{"n": 1}, {"n": 1, "since": at}, {"n": 3, "first": at}, {"n": 3, "first": at, "since": "2026-12-28T12:30:01+00:00"}]
        src = "\n".join(['const esc = x => x, tmET = t => new Date(t).toISOString().slice(11, 16);', cut(r"\nconst chgTimes = [^\n]*"),
                         f"console.log(JSON.stringify({json.dumps(rows)}.map(chgTimes)));"])
        got = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual([re.sub("<[^>]+>", "", x).strip() for x in got], ["", "since 11:30", "3× since 11:30", "3× since 11:30"])

    def test_a_wall_moved_by_the_etf_conversion(self):
        part = lambda b, a, oi, pr, etf, iv: dict(before=b, after=a, oi=oi, price=pr, etf=etf, iv_time=iv)
        c = {"what": "CW", "frm": 27925, "to": 27920, "why": {"kind": "strike", "measure": "call", "px": [27300.0, 27312.4],
             "new": part(0.0, 2.2409e9, 0.0, 0.0, 2.323e9, -8.21e7), "old": part(2.338e9, 4.3e7, 0.0, 1e6, -2.3244e9, 2.84e7)}}
        self.assertEqual(self.page([c])[0],
                         "27,920 call gamma $0M → $2.24B: ETF conversion +$2.32B, IV and time -$82M. "
                         "27,925 $2.34B → $43M: ETF conversion -$2.32B, IV and time +$28M, price (+12 pts) +$1M; "
                         "open interest unchanged.")

    def test_a_new_strike_that_holds_less_says_why_it_leads(self):
        """26 Dec 2026, ES: Ab1 moved to a strike with less gamma than the one it left, and the line only showed the two amounts."""
        part = lambda b, a: dict(before=b, after=a, oi=0.0, price=0.0, etf=a - b, iv_time=0.0)
        c = lambda what, new, old: {"what": what, "frm": 1005, "to": 1000, "why": {"kind": "strike", "measure": "abs", "px": [990.0, 991.0],
                                    "new": part(3e6, new), "old": part(9e6, old)}}
        said = "Ab1 counts the strikes beside it too: alone, 1,000 holds less."
        less, more, wall, put = self.page([c("Ab1", 4e6, 6e6), c("Ab1", 7e6, 6e6), c("CW", 4e6, 6e6), c("P1", -4e6, -6e6)])
        self.assertTrue(less.endswith(said), less)
        self.assertNotIn("holds less", more)
        self.assertNotIn("holds less", wall)                                        # a wall is one strike alone
        self.assertTrue(put.endswith(said.replace("Ab1", "P1")), put)                # a P level counts negative gamma

    def test_a_crossing_in_points_and_open_interest_that_moved(self):
        c = {"what": "ZG", "frm": 27194.5, "to": 27215.0, "why": {"kind": "crossing", "px": [27300.0, 27300.2],
             "before": 27194.5, "after": 27215.0, "oi": 1.2, "price": -0.02, "etf": -2.69, "iv_time": 22.0}}
        self.assertEqual(self.page([c])[0], "IV and time +22.0 pts, ETF conversion -2.7 pts, open interest +1.2 pts.")

    def test_the_reason_in_a_few_words(self):
        """24 Dec 2026: 47 of NQ's 120 moves and 43 of ES's 97 had no reason on the Cockpit. Each says one now, or why there is none."""
        part = lambda oi=0.0, pr=0.0, etf=0.0, iv=0.0, ch=0.0: dict(before=0.0, after=1e9, oi=oi, price=pr, etf=etf, iv_time=iv, chain=ch)
        wall = lambda what, frm, to, new, old, px=(27800.0, 27810.0), measure="call", **kw: {
            "what": what, "frm": frm, "to": to, "why": {"kind": "strike", "measure": measure, "px": list(px), "new": new, "old": old, **kw}}
        cases = [
            # the call wall can't be below the price: price went past it, then came back
            (wall("CW", 27900.0, 27950.0, part(iv=5e8), part(iv=-1e8), px=(27890.0, 27905.0)), "price went above 27,900"),
            (wall("CW", 27950.0, 27900.0, part(iv=5e8), part(iv=-1e8), px=(27905.0, 27890.0)), "price came back below 27,900"),
            (wall("PW", 27700.0, 27650.0, part(iv=-5e8), part(iv=1e8), px=(27705.0, 27690.0), measure="put"), "price went below 27,700"),
            # what put the new strike ahead: its gains less the old one's losses, the two biggest, from a fifth of it
            (wall("CW", 28000.0, 28050.0, part(iv=6e8, pr=1e8), part(iv=-1e8, pr=-1e8)), "IV and time 78%, price 22%"),
            (wall("PW", 27500.0, 27450.0, part(etf=-9e8), part(etf=1e8), measure="put"), "ETF conversion"),       # put gamma is negative: it gains by falling
            (wall("C2", 28100.0, 28200.0, part(iv=-3e8), part(iv=1e8)), "its rank, not its own gamma"),
            (wall("CW", 28000.0, 28050.0, part(ch=8e8), part(ch=-2e8), exp0=["2026-12-24", "2026-12-28"]), "Thu, Dec 24's options expired"),
            ({"what": "flip", "frm": 1.0, "to": 2.0, "why": {"kind": "expiry", "was": "2026-12-24", "now": "2026-12-28"}}, "Thu, Dec 24's options expired"),
            ({"what": "CW", "frm": 28000.0, "to": 28100.0, "via": 28050.0, "why": None}, "in two steps, through 28,050"),
            ({"what": "CW", "frm": 28000.0, "to": 28100.0, "why": None}, ""),
            ({"what": "CW", "frm": 28000.0, "to": 28100.0, "why": {"unavailable": "the chain was not kept"}}, "reason unavailable"),
            ({"what": "ZG", "frm": 27400.0, "to": 27380.0, "why": {"kind": "crossing", "px": [27800.0, 27801.0], "oi": 0.0, "price": 1.0, "etf": 0.0, "iv_time": -21.0}},
             "IV and time"),
            ({"what": "regime", "frm": "POSITIVE", "to": "INDETERMINATE"}, ""),
        ]
        got = self.page([c for c, _ in cases], "whyShort")
        for (c, want), said in zip(cases, got):
            self.assertEqual(said, want, c)

    def test_the_steps_left_out_are_counted_by_level(self):
        src = "\n".join(["const esc = x => x, market = 'NQ';", cut(r"\nfunction chgSteps\(S, nm\)\{\n.*?\n\}\n"),
                         "console.log(JSON.stringify([chgSteps({ratio_steps: {P1: 1, PW: 24}}, {PW: 'Put wall'}), chgSteps({}, {}), chgSteps(null, {})]));"])
        got = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertIn("Left out: 25 one-strike steps (Put wall 24, P1 1).<span class=\"note\"> The QQQ ratio alone", got[0])
        self.assertEqual(got[1:], ["", ""])

    def test_a_band_says_what_it_is_and_when_its_level_lies_outside(self):
        src = "\n".join(["const esc = x => x, num = x => String(Math.round(x)), tmET = () => '1:38 PM', ckBandHeld = () => '', CK_GROUP = {oi: 'OI'};",
                         "const ckBandFor = (b, r) => b.levels[r];", cut(r"\nfunction ckBandTip\(.*?\n\}\n"),
                         "const b = {draws: 400, asof: '2026-12-23T18:38:08Z', levels: {PW: {point: 20100.25, p10: 20300.25, p90: 20421.5, most: 'oi', held: true},"
                         " C1: {point: 20500.5, p10: 20500.5, p90: 20500.5}, P1: {point: 20600, p10: 20300, p90: 20422, most: 'oi'},"
                         " CW: {point: 20600, p10: 20300, p90: 20422, held: true}}};",
                         "console.log(JSON.stringify(['PW', 'C1', 'P1', 'CW'].map(r => ckBandTip(b, r, 196))));"])
        pw, c1, p1, cw = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertIn("80% band 20300–20422, a wide one: how far the level moves when open interest changes more or less than it usually does, "
                      "and other quotes and ratios are drawn (model, 400 draws)", pw)
        self.assertIn("the level sits below its own band: a wall stays until another strike is clearly bigger", pw)
        self.assertNotRegex(c1, "a wide one|own band")
        self.assertIn("the level sits above its own band: nine draws in ten put it lower", p1)
        self.assertIn("the level sits above its own band", cw)

    def test_a_level_with_next_to_nothing_behind_it_is_thin(self):
        src = "\n".join([cut(r"\nconst num = [^\n]*"), cut(r"\nconst THIN = [^\n]*"), cut(r"\nfunction thinLevels\(M\)\{\n.*?\n\}\n"),
                         "const x = v => ({price: 1, value: v}), M = (call, put) => ({extras: {nearest: {ranked: {call: call.map(x), put: put.map(x)}}}});",
                         # NQ, 23 Dec 2026, 1:44 PM ET; a morning book; the mirror case; no levels at all
                         "console.log(JSON.stringify([thinLevels(M([1726.7e6, 553.6e6], [-8.92e6, -0.5e6])), thinLevels(M([600e6], [-275e6])),"
                         " thinLevels(M([10e6], [-900e6])), thinLevels({}), thinLevels(undefined), thinLevels({extras: {nearest: {ranked: {call: [{price: 1}], put: []}}}})]));"])
        got = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(got, [{"P1": "0.5% of C1", "P2": "<0.1% of C1"}, {}, {"C1": "1.1% of P1"}, {}, {}, {}])

    def test_unavailable_and_absent(self):
        got = self.page([{"what": "C1", "frm": 1, "to": 2, "why": {"unavailable": "the first expiry changed between the two passes"}},
                         {"what": "C1", "frm": 1, "to": 2}])
        self.assertEqual(got, ["Split unavailable: the first expiry changed between the two passes.", None])

    def test_the_help_states_the_order(self):
        body = cut(r"\n  changes: \{title: \"What changed today\".*?\n  glossary:")
        order = [body.index(w) for w in ("<b>contracts in or out</b> first", "then <b>open interest</b>", "then <b>price</b>",
                                         "then the <b>ETF conversion</b>", "the contracts that joined", "last <b>IV and time</b>")]
        self.assertEqual(order, sorted(order))


if __name__ == "__main__":
    unittest.main()
