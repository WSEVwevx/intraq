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
                         "const tmET = ms => new Date(ms).toLocaleTimeString('en-US', {hour: 'numeric', minute: '2-digit', timeZone: 'America/New_York'});",
                         cut(r"\nconst WHY_PART = [^\n]*"), cut(r"\nconst WHY_MEASURE = [^\n]*"), cut(r"\nconst dayName = [^\n]*"),
                         *(cut(rf"\nfunction {f}\(c\)\{{\n.*?\n\}}\n") for f in ("whyText", "whyCross", "whyShort")),
                         f"console.log(JSON.stringify({json.dumps(changes)}.map({fn})));"])
        return json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)

    def test_a_level_going_back_and_forth_is_one_line(self):
        row = lambda m, what, a, b: {"t": f"2026-12-24T16:{m:02d}:01+00:00", "what": what, "frm": a, "to": b, "why": {"at": m}}
        # made-up walls; a strike's futures price differs by a tick or two between two moves, as the mapping does
        ch = [row(1, "PW", 6000.0, 5990.0), row(5, "PW", 5990.5, 6000.25), row(6, "CW", 6200.0, 6195.0),
              row(9, "PW", 5999.75, 5990.25), row(12, "PW", 5990.25, 5995.0), row(20, "PW", 5995.0, 5990.25),
              row(21, "regime", "POSITIVE", "NEGATIVE"), row(30, "regime", "NEGATIVE", "POSITIVE"), row(31, "CW", 6195.0, 6190.0)]
        src = "\n".join([cut(r"\nfunction chgFold\(ch\)\{\n.*?\n\}\n"), f"console.log(JSON.stringify(chgFold({json.dumps(ch[::-1])})));"])
        got = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual([(c["t"][14:16], c["what"], c["frm"], c["to"], c["n"], c["first"][14:16], c["why"]["at"]) for c in got],
                         [("31", "CW", 6195.0, 6190.0, 1, "31", 31),                 # on to a third strike: its own line
                          ("30", "regime", "NEGATIVE", "POSITIVE", 2, "21", 30),
                          ("20", "PW", 5995.0, 5990.25, 2, "12", 20),
                          ("09", "PW", 5999.75, 5990.25, 3, "01", 9),                # the newest move and its own split
                          ("06", "CW", 6200.0, 6195.0, 1, "06", 6)])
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
        c = {"what": "CW", "frm": 20050, "to": 20000, "why": {"kind": "strike", "measure": "call", "px": [19600.0, 19607.6],
             "new": part(0.0, 1.4e9, 0.0, 0.0, 1.5e9, -1e8), "old": part(1.65e9, 6e7, 0.0, 1.2e6, -1.6312e9, 4e7)}}
        self.assertEqual(self.page([c])[0],
                         "20,000 call gamma $0M → $1.40B: ETF conversion +$1.50B, IV and time -$100M. "
                         "20,050 $1.65B → $60M: ETF conversion -$1.63B, IV and time +$40M, price (+8 pts) +$1M; "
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

    def test_a_held_levels_split_says_since_when_it_runs(self):
        """A name or a wall waits in the cash session before it moves (gexsys/steady.py): its split is over those minutes, not over the last one."""
        part = lambda b, a: dict(before=b, after=a, oi=0.0, price=a - b, etf=0.0, iv_time=0.0)
        over = {"from": "2027-01-04T15:42:10+00:00", "px": [980.0, 992.0]}
        why = {"kind": "strike", "measure": "net", "px": [991.0, 992.0], "new": part(3e6, 9e6), "old": part(8e6, 5e6), "over": over}
        c1, cw = self.page([{"what": "C1", "frm": 1005, "to": 1000, "why": why},
                            {"what": "CW", "frm": 990, "to": 1000, "why": {**why, "measure": "call"}}])
        self.assertEqual(c1, "Since 10:42 AM ET: 1,000 net gamma $3M → $9M: price (+12 pts) +$6M. 1,005 $8M → $5M: price (+12 pts) -$3M; open interest unchanged.")
        self.assertTrue(cw.startswith("The call wall belongs at or above the price, and price went above 990. Since 10:42 AM ET: 1,000 call gamma"), cw)
        # price was past it before those minutes began: the calculation before says since when
        gone = {"what": "CW", "frm": 975, "to": 1000, "why": {**why, "measure": "call", "through": "2027-01-04T15:40:10+00:00"}}
        self.assertTrue(self.page([gone])[0].startswith("The call wall belongs at or above the price, and price went above 975 at 10:40 AM ET. Since 10:42 AM ET: "))
        self.assertEqual(self.page([gone], "whyShort"), ["price went above 975"])

    def test_a_crossing_in_points_and_open_interest_that_moved(self):
        c = {"what": "ZG", "frm": 20100.0, "to": 20130.0, "why": {"kind": "crossing", "px": [20300.0, 20300.5],
             "before": 20100.0, "after": 20130.0, "oi": 4.0, "price": -0.03, "etf": -6.47, "iv_time": 32.5}}      # a part under 0.05 is not named
        self.assertEqual(self.page([c])[0], "IV and time +32.5 pts, ETF conversion -6.5 pts, open interest +4.0 pts.")

    def test_the_reason_in_a_few_words(self):
        """24 Dec 2026: many of NQ's and of ES's moves had no reason on the Cockpit. Each says one now, or why there is none."""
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
                         "console.log(JSON.stringify([chgSteps({ratio_steps: {P1: 2, PW: 30}}, {PW: 'Put wall'}), chgSteps({}, {}), chgSteps(null, {})]));"])
        got = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertIn("Left out: 32 one-strike steps (Put wall 30, P1 2).<span class=\"note\"> The QQQ ratio alone", got[0])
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
        self.assertIn("the level sits below its own band: a level stays until another is clearly stronger for some minutes", pw)
        self.assertNotRegex(c1, "a wide one|own band")
        self.assertIn("the level sits above its own band: nine draws in ten put it lower", p1)
        self.assertIn("the level sits above its own band", cw)

    def test_a_level_with_next_to_nothing_behind_it_is_thin(self):
        src = "\n".join([cut(r"\nconst num = [^\n]*"), cut(r"\nconst THIN = [^\n]*"), cut(r"\nfunction thinLevels\(M\)\{\n.*?\n\}\n"),
                         "const x = v => ({price: 1, value: v}), M = (call, put) => ({extras: {nearest: {ranked: {call: call.map(x), put: put.map(x)}}}});",
                         # next to nothing on the put side; a book with both; the mirror case; no levels at all
                         "console.log(JSON.stringify([thinLevels(M([2000e6, 700e6], [-12e6, -0.8e6])), thinLevels(M([500e6], [-200e6])),"
                         " thinLevels(M([10e6], [-900e6])), thinLevels({}), thinLevels(undefined), thinLevels({extras: {nearest: {ranked: {call: [{price: 1}], put: []}}}})]));"])
        got = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(got, [{"P1": "0.6% of C1", "P2": "<0.1% of C1"}, {}, {"C1": "1.1% of P1"}, {}, {}, {}])
        # a held C1 (gexsys/steady.py) can stand before a C2 that is a little stronger: the cut is 5% of the strongest, as the indicator and the history have it
        from gexsys.session import weaker_ranks
        near = {"ranked": {"call": [{"price": k, "value": v, "share": v / 1000} for k, v in ((1, 200.0), (2, 220.0), (3, 10.4), (4, 11.2))], "put": [], "abs": []}}
        src = src.split("console.log")[0] + f"console.log(JSON.stringify(thinLevels({json.dumps({'extras': {'nearest': near}})})));"
        got = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual((got, weaker_ranks({"extras": {"nearest": near}})), ({"C3": "4.7% of C2"}, {"C4": 4}))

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
