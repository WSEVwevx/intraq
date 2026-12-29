"""The level watch in the page (dashboard/js/watch.js): every sentence about price at the heavy lines, run in node on made-up answers, and when the
page asks again. The answer itself is tested in tests/test_level_watch.py; that both fit is tested here on one the app's own code makes."""
import json
import os
import re
import shutil
import subprocess
import unittest
from datetime import datetime
from pathlib import Path

from gexpro.site import page_js
from gexsys.marketcal import NY

ROOT = Path(os.environ.get("WATCH_ROOT") or Path(__file__).resolve().parents[1] / "dashboard" / "js")
SRC = (ROOT / "watch.js").read_text(encoding="utf-8")
WORDS = SRC.split("// ---------- the words", 1)[1].split("\n", 1)[1].split("// ---------- asking for it", 1)[0]
DUE = "function lwDue(" + SRC.split("function lwDue(", 1)[1].split("\n}", 1)[0] + "\n}\n"
JS = page_js()
NOW = datetime(2026, 12, 29, 14, 30, tzinfo=NY)
HELP = f"const NOW = {int(NOW.timestamp() * 1000)}; Date.now = () => NOW; const RealDate = Date; globalThis.Date = class extends RealDate {{ constructor(...a){{ a.length ? super(...a) : super(NOW); }} static now(){{ return NOW; }} }};\n" + \
    "\n".join(re.search(rf"^const {n} = .*?(?=^(?:const|let|function|//|async))", JS, re.S | re.M).group(0) for n in ("ET", "etTime", "etDay", "dayName", "expDay", "num", "tmET", "drSame", "drUp", "wtLine"))


def at(h, m=0, day=29):
    return int(datetime(2026, 12, day, h, m, tzinfo=NY).timestamp())


def iso(h, m=0, day=29, month=12, year=2026):
    return datetime(year, month, day, h, m, tzinfo=NY).isoformat()


def visit(t, strike=21000, **o):
    return dict({"strike": strike, "price": strike + 100.25, "from": "below", "at": t, "n": 1, "ended": None, "end": None, "far": strike + 100.25, "turned": strike + 38.25,
                 "through": strike + 113.25, "side": "call", "share": .12, "title": True}, **o)


def answer(**o):
    x = {"market": "NQ", "day": "2026-12-29", "from": at(18, 0, 28), "to": at(17), "asof": at(14, 30), "live": True, "levels_at": at(14, 28), "stopped": None, "watched": [1200, 1219],
         "band": 25, "next": [21098.5], "visits": [], "tests": [], "names": [{"since": at(18, 1, 28), "strike": 21000, "price": 21100, "side": "call", "share": .11, "why": "first"}],
         "heaviest": {"strike": 21000, "price": 21100, "since": at(18, 1, 28), "side": "call", "share": .12, "after": .02, "visit": None},
         "lines": [{"strike": 21000, "price": 21100, "share": .12, "side": "call", "rank": 1, "after": .02, "title": True, "across": None,
                    "made": {"strikes": [21000], "own": 5, "against": 1, "ends": [iso(16), .71], "mostly": False, "top": [["NDXP", iso(16), 21000, 900, 120, .4, None]]}}],
         "after": {"at": iso(16), "heaviest": {"strike": 20600, "price": 20700, "share": .101, "side": "call"}},
         "trial": {"have": 41, "need": 300, "days": 4, "from": "2026-12-30", "last": "2027-01-05", "left_out": {}, "more": 28, "version": "v1", "result": None, "says": None,
                   "look_back": {"days": 9, "from": "2026-11-02", "to": "2026-12-24", "heavy": [7, 50], "ordinary": [31, 210]}}}
    return dict(x, **o)


def seen(v, **o):
    """An answer whose heaviest line has that newest visit."""
    x = answer(visits=v if isinstance(v, list) else [v], **o)
    return dict(x, heaviest=dict(x["heaviest"], visit=len(x["visits"]) - 1))


class Reason(unittest.TestCase):
    def test_a_reason_stands_in_a_sentence_once(self):
        """All five cards of Pro strategies said "Unavailable: Unavailable: INTRAQ has just started ... by itself.." (found 29 Dec 2026)."""
        fn = "const lwBad = " + SRC.split("const lwBad = ", 1)[1].split("\n", 1)[0]
        whys = ["Unavailable: INTRAQ has just started and this part is not ready yet. Retrying by itself.", "Can't reach the INTRAQ service on this PC (is INTRAQ still running?). Retrying by itself.", None]
        got = subprocess.run(["node"], input=f"{fn}\nconsole.log(JSON.stringify({json.dumps(whys)}.map(bad => lwBad({{bad}}))));", capture_output=True, encoding="utf-8")
        self.assertEqual(json.loads(got.stdout), ["INTRAQ has just started and this part is not ready yet. Retrying by itself",
                                                  "Can't reach the INTRAQ service on this PC (is INTRAQ still running?). Retrying by itself", ""])
        page = (ROOT / "strategies.js").read_text(encoding="utf-8")
        self.assertEqual(page.count("lwBad(g)"), 2)
        self.assertNotIn("${g.bad}", page)


class InNode(unittest.TestCase):
    def js(self, body, *args):
        code = HELP + WORDS + "\nconst A = " + json.dumps(args) + ";\nconsole.log(JSON.stringify((() => {" + body + "})()));"
        got = subprocess.run(["node"], input=code, capture_output=True, encoding="utf-8")
        self.assertEqual(got.returncode, 0, got.stderr[-1500:])
        return json.loads(got.stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Words(InNode):
    def test_nothing_of_the_pages_state_is_in_the_words(self):
        self.assertEqual(re.findall(r"(?<!\.)\b(?:document|window|market|data|ckReplay|livePx|page)\b", re.sub(r"//[^\n]*|`[^`]*`|\"[^\"]*\"", "", WORDS)), [])

    def test_the_cockpits_second_line(self):
        a = visit(at(2, 52))
        rows = [answer(), seen(a), seen(dict(a, ended="turned", end=at(2, 59))), seen(dict(a, ended="through", end=at(3, 46))), seen(visit(at(21, 38, 28), ended="turned", end=at(21, 54, 28))),
                seen(dict(a, ended="cut", end=at(2, 58))), answer(stopped={"why": "levels", "since": at(2, 40)}), seen(a, stopped={"why": "price", "since": at(2, 40)}), seen(a, stopped={"why": "over", "since": at(17)})]
        got = self.js("return A[0].flatMap(x => [lwRow(x, false), lwRow(x, true)])", rows)
        self.assertEqual(got[::2], ["all expiries · 71% of it ends today", "all expiries · reached 2:52 AM ET", "all expiries · turned 2:59 AM ET", "all expiries · through 3:46 AM ET",
                                    "all expiries · turned Mon 9:54 PM ET", "all expiries · no price after 2:59 AM ET", "not watched since 2:40 AM ET", "no price since 2:40 AM ET", "all expiries · reached 2:52 AM ET"])
        self.assertEqual(got[1], "heaviest line · 71% of it ends today")
        self.assertLessEqual(max(map(len, got)), 41)

    def test_when_a_line_ends(self):
        def ends(when, part):
            x = answer()
            x["lines"][0]["made"]["ends"] = [when, part]
            return x
        got = self.js("return A[0].map(x => [lwEnds(lwLine(x), x), lwEnds(lwLine(x), x, true)])",
                      [ends(iso(16), .71), ends(iso(9, 30, 15, 1, 2027), .97), ends(iso(9, 30, 15, 1, 2027), .9991), ends(iso(16), 1), ends(iso(16, 0, 31), .36), answer(lines=[])])
        self.assertEqual(got, [["71% of it ends today at 4:00 PM ET", "71% of it ends today"], ["97% of it ends Fri Jan 15 at 9:30 AM ET", "97% of it ends Fri Jan 15"],
                               ["Nearly all of it ends Fri Jan 15 at 9:30 AM ET", "all of it ends Fri Jan 15"], ["All of it ends today at 4:00 PM ET", "all of it ends today"],
                               ["Several expiries; the largest part, 36%, ends Thu Dec 31 at 4:00 PM ET", ""], ["", ""]])

    def test_what_stays_after_the_next_settlement(self):
        same = answer(after={"at": iso(16), "heaviest": {"strike": 21020, "price": 21120, "share": .101, "side": "call"}})
        got = self.js("return A[0].map(lwAfter)", [answer(), same, answer(after={"at": iso(16), "heaviest": None}), answer(after=None), answer(heaviest=None)])
        self.assertEqual(got, ["After 4:00 PM ET 20,700 is the heaviest, with 10%", "After 4:00 PM ET it stays the heaviest, with 10%", "After 4:00 PM ET no line of weight is left", "", ""])

    def test_a_line_with_the_larger_share_is_named_beside_the_heaviest(self):
        """29 Dec 2026: "the heaviest line" stood over a table with a heavier one, and only the help said why."""
        line = answer()["lines"][0]
        two = lambda **o: [line, dict(line, strike=20500, price=20600.25, side="put", title=False, **o)]
        got = self.js("return A[0].map(lwMore)", [answer(lines=two(share=.14)), answer(), answer(lines=two(share=.1)), answer(lines=two(share=.121)),      # 12% and 12%: nothing to see
                      answer(lines=two(share=.14, across={"strike": 20510, "cancels": True})), answer(lines=two(share=.14), stopped={"why": "over", "since": at(17)}), answer(heaviest=None, lines=two(share=.14))])
        self.assertEqual(got, ["20,600 holds more now, 14%: it takes the name once it has been a tenth heavier for 10 minutes"] + [""] * 6)

    def test_a_lines_price_is_a_quarter_like_every_levels(self):
        """Until 29 Dec 2026 a line read a point lower on Pro strategies than the same strike in the bar on top."""
        raw = 28101.46
        x = answer(visits=[visit(at(3), price=raw)], tests=[visit(at(4), price=raw)], names=[{"since": at(3), "strike": 1, "price": raw, "why": "first", "path": [[at(3), raw]]}],
                   heaviest=dict(answer()["heaviest"], price=raw), lines=[dict(answer()["lines"][0], price=raw)], after={"at": iso(16), "heaviest": {"strike": 1, "price": raw, "share": .1}})
        cut = JS.split("const futPx = ", 1)[1].split("\n", 1)[0]
        got = self.js(f"const futPx = {cut}\nconst y = lwTicks(A[0]); return [futPx(28101.46, 1), [y.heaviest, y.after.heaviest, y.lines[0], y.visits[0], y.tests[0], y.names[0]].map(o => o.price), y.names[0].path[0][1],"
                      " num(y.heaviest.price, 0), y.day, lwTicks(A[1])]", x, answer(heaviest=None, after=None))
        self.assertEqual(got[:5], [28101.5, [28101.5] * 6, 28101.5, "28,102", x["day"]])
        self.assertEqual((got[5]["heaviest"], got[5]["after"]), (None, None))
        self.assertIn("{x: lwTicks(await okJson(r))", SRC)                      # every page has its lines from this one place

    def test_the_card_of_the_heaviest_line(self):
        a = visit(at(14, 23), n=2)
        got = self.js("return A[0].map(x => { const s = lwStory(x); return [s.title, ...s.lines]; })",
                      [answer(), answer(watched=[600, 1219]), seen(a), seen(dict(a, ended="turned", end=at(14, 29))), seen(dict(a, ended="through", end=at(14, 23))), seen(dict(a, ended="cut", end=at(14, 25))),
                       seen(a, stopped={"why": "over", "since": at(17)}), answer(heaviest=None, stopped={"why": "levels", "since": None}), seen(a, stopped={"why": "price", "since": at(14, 24)}),
                       seen(dict(a, n=None)), seen(dict(a, ended="turned", end=at(14, 29)), stopped={"why": "closed", "since": at(13, 15)})])
        self.assertEqual(got[0], ["Not reached", "Price has not come to it since the futures reopened."])
        self.assertEqual(got[1], ["Not reached", "Price has not come to it in the minutes watched."])           # half a day without levels: nobody knows
        self.assertEqual(got[2], ["Reached 2:23 PM ET", "From below, the second time that day as a heavy line. Not decided yet.", "Counts as turned at 21,038, as through at 21,113."])
        self.assertEqual(got[3], ["Turned 2:29 PM ET", "Reached 2:23 PM ET, 6 minutes before, from below, the second time that day as a heavy line."])
        self.assertEqual(got[4], ["Went through 2:23 PM ET", "Reached and passed in one minute, from below, the second time that day as a heavy line."])
        self.assertEqual(got[5], ["Not decided", "Reached 2:23 PM ET, from below, the second time that day as a heavy line. No price after 2:26 PM ET."])
        self.assertEqual(got[6][1:], ["From below, the second time that day as a heavy line. Not decided by the end of the day.", "Counts as turned at 21,038, as through at 21,113.",
                                      "This futures day is over. The next one starts when the futures reopen."])
        self.assertEqual(got[7], ["-", "Not watched yet: no levels from this futures day."])
        self.assertEqual(got[8][-1], "No price since 2:24 PM ET. A visit after that is not seen.")
        self.assertEqual(got[9][1], "From below. Not decided yet.")                                             # part of the day was not watched: it may not be the second
        self.assertEqual(got[10][-1], "The futures are closed since 1:15 PM ET.")

    def test_the_days_list(self):
        x = answer(visits=[visit(at(20, 1, 28), ended="through", end=at(20, 2, 28)), visit(at(2, 52), ended="turned", end=at(2, 59)), visit(at(14, 23))])
        got = self.js("return [lwLog(A[0]).map(v => [v.time, v.did]), lwCount(A[0]), lwCount(A[1]), lwCount(A[2])]", x, answer(), answer(visits=[visit(at(3), ended="turned", end=at(4))]))
        self.assertEqual(got[0], [["2:23 PM", "not decided yet"], ["2:52 AM", "turned 2:59 AM"], ["Mon 8:01 PM", "through 8:02 PM"]])
        self.assertEqual(got[1:], ["3 visits: 1 turned, 1 through, 1 not decided", "Price came to none of them yet.", "1 visit: 1 turned, 0 through"])

    def test_what_a_line_hangs_on(self):
        def made(calls, puts, mostly, came=None, across=None):
            x = answer()["lines"][0]
            x["made"].update(mostly=mostly, top=[["NDX", iso(9, 30, 15, 1, 2027), 20800, calls, puts, .9, came]])
            return dict(x, across=across)
        one = {"kind": "one", "n": 2400, "on": "2026-12-18", "like": []}
        got = self.js("return A[0].map(lwMade)", [made(2500, 40, True, one), made(2500, 40, True, dict(one, like=[["C", 20100]])), made(2500, 40, True, {"kind": "old", "n": 1900, "since": "2026-12-01"}),
                                                  made(2500, 40, True, {"kind": "several"}), made(2500, 40, False, one), made(2500, 1900, True, one), made(40, 2500, True),
                                                  made(900, 100, False, None, {"strike": 20990, "share": .1, "cancels": True})])
        self.assertEqual(got[0], ["Mostly one contract: 2,500 NDX calls at 20,800, ending Fri Jan 15.", "Open interest rose by 2,400 on Fri Dec 18."])
        self.assertEqual(got[1][1], "Open interest rose by 2,400 on Fri Dec 18. The same number came at 20,100 that day: probably one spread.")
        self.assertEqual(got[2][1], "1,900 of them were open before Tue Dec 1, when this record starts.")
        self.assertEqual(got[3][1], "They came over several sessions.")
        self.assertEqual(got[4], [])                                          # no contract stands out: nothing is claimed
        self.assertEqual(got[5][0], "Its largest contract holds both: 2,500 calls and 1,900 puts at NDX 20,800, ending Fri Jan 15.")
        self.assertEqual(got[6], ["Mostly one contract: 2,500 NDX puts at 20,800, ending Fri Jan 15."])
        self.assertEqual(got[7], ["A put line of 10% stands at the same place: they cancel, so it is not watched."])

    def test_who_sold_it(self):
        def sold(calls=2500, puts=40, side="call", x=None, **o):
            x = x or answer()
            x["lines"][0].update(side=side)
            x["lines"][0]["made"].update(mostly=True, top=[["NDX", iso(9, 30, 15, 1, 2027), 20800, calls, puts, .9, {"kind": "several"}]],
                                         holder=dict({"fund": "QYLD", "by": "Global X", "did": "sold", "n": 2000, "open": 2500, "part": .72, "list": "2026-12-28", "fits": True, "back": True}, **o))
            return x
        for x, title, text in [(sold(), "Sold by QYLD: 2,000 of the 2,500 NDX calls at 20,800", "72% of the line. Ends Fri Jan 15; the fund buys back the day before. Its list of Mon Dec 28. Fits the model."),
                               (sold(40, 2500, "put", fund="QQQH", did="sold", fits=False, back=False), "Sold by QQQH: 2,000 of the 2,500 NDX puts at 20,800", "72% of the line. Ends Fri Jan 15. Its list of Mon Dec 28. The other way round than the model assumes.")]:
            got = self.js("return [lwSold(A[0].lines[0]), lwMade(A[0].lines[0])]", x)
            self.assertEqual(got, [{"title": title, "text": text, "list": "its list of Mon Dec 28"}, ["They came over several sessions."]])      # its contract is told once
        a = visit(at(2, 52), ended="through", end=at(3, 46))
        got = self.js("return A[0].flatMap(x => [lwRow(x, false), lwRow(x, true)])", [sold(), sold(x=seen(a)), answer()])
        self.assertEqual(got, ["all expiries · sold by QYLD", "heaviest line · sold by QYLD", "sold by QYLD · through 3:46 AM ET", "heaviest line · through 3:46 AM ET", "all expiries · 71% of it ends today", "heaviest line · 71% of it ends today"])
        self.assertEqual(self.js("return [lwSold(A[0].lines[0]), lwSold(null), lwBy(undefined)]", answer()), [None, None, ""])

    def test_the_trial_and_the_look_back(self):
        t = answer()["trial"]
        self.assertEqual(self.js("return lwTrial(A[0])", {"error": "JSONDecodeError: x", "have": 0, "need": 300, "last": None, "look_back": None}), "The trial's files cannot be read (Data health says why)")
        got = self.js("return [...A[0].map(lwTrial), ...A[0].map(lwLook)]", [t, dict(t, last=None, have=0, days=0), dict(t, result={}, says="No difference to other prices found."), dict(t, look_back=None), None])
        self.assertEqual(got[:5], ["On trial: 41 of 300 visits", "The trial starts Wed Dec 30", "Trial over. No difference to other prices found.", "On trial: 41 of 300 visits", ""])
        self.assertEqual(got[5], "Look back, 9 days: price turned at 7 of 50 first visits to a heavy line (14%) and at 31 of 210 to other prices (15%).")
        self.assertEqual(got[8:], ["", ""])

    def test_the_name_passes_on(self):
        n = lambda t, k, why: {"since": t, "strike": k, "price": k + 100, "side": "call", "share": .1, "why": why}
        got = self.js("return lwPassed(A[0])", answer(names=[n(at(18, 1, 28), 21000, "first"), n(at(3), 21025, "beside"), n(at(10), 21300, "heavier"), n(at(16, 1), 20600, "expired")]))
        self.assertEqual([(x["t"], x["frm"], x["to"], x["why"]) for x in got], [(at(10) * 1000, 21125, 21400, "a tenth heavier for 10 minutes"), (at(16, 1) * 1000, 21400, 20700, "its options expired")])

    def test_an_earlier_time_knows_nothing_of_later(self):
        n = lambda t, k: {"since": t, "strike": k, "price": k + 100, "side": "call", "share": .1, "why": "heavier"}
        x = answer(names=[n(at(18, 1, 28), 21000), n(at(10), 21300)], visits=[visit(at(2, 52), ended="turned", end=at(2, 59)), visit(at(3, 40), ended="cut", end=at(3, 50)), visit(at(11), 21300, ended="through", end=at(11, 9))],
                   tests=[dict(visit(at(2, 52), ended="turned", end=at(2, 59)), names=["C1"])])
        got = self.js("return A[1].map(t => { const y = lwAt(A[0], t), v = lwVisit(y); return [y.heaviest && y.heaviest.strike, v && [v.at, v.ended], y.visits.length, y.tests.map(q => q.ended), y.lines.length, lwRow(y, false)]; })",
                      x, [at(18, 0, 28), at(2, 52), at(2, 53), at(2, 59), at(3, 0), at(3, 55), at(4, 7), at(10, 30), at(11, 5), at(12)])
        self.assertEqual(got[0][:4], [None, None, 0, []])
        self.assertEqual(got[1][1:4], [None, 0, []])                        # the minute it begins in has not begun
        self.assertEqual(got[2][1:4], [[at(2, 52), None], 1, [None]])
        self.assertEqual(got[3][1], [at(2, 52), None])
        self.assertEqual(got[4][1:4], [[at(2, 52), "turned"], 1, ["turned"]])
        self.assertEqual(got[4][5], "all expiries · turned 2:59 AM ET")
        self.assertEqual([got[5][1], got[6][1]], [[at(3, 40), None], [at(3, 40), "cut"]])                 # nobody knows of a hole while it opens
        self.assertEqual(got[7][0:2], [21300, None])
        self.assertEqual([got[8][1], got[9][1]], [[at(11), None], [at(11), "through"]])

    def test_the_heaviest_lines_price_is_the_one_of_that_time(self):
        """The futures ratio moves it a little; a replayed ladder that showed the first one stood beside Director's."""
        n = {"since": at(3), "strike": 21000, "price": 21100.5, "side": "call", "share": .1, "why": "first", "path": [[at(3, 1), 21100.5], [at(9), 21102], [at(12), None], [at(13), 21103.25]]}
        got = self.js("return A[1].map(t => { const h = lwAt(A[0], t).heaviest; return h && h.price; })", answer(names=[n]), [at(2), at(3), at(3, 1), at(8, 59), at(9), at(12, 30), at(14)])
        self.assertEqual(got, [None, 21100.5, 21100.5, 21100.5, 21102, None, 21103.25])
        del n["path"]
        self.assertEqual(self.js("return [lwPath(A[0].names[0]), lwAt(A[0], A[1]).heaviest.price]", answer(names=[n]), at(14)), [[[at(3), 21100.5]], 21100.5])      # an app of before the restart


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Alerts(InNode):
    RTH = "t => { const h = +new RealDate(t).toLocaleString('en-US', {timeZone: 'America/New_York', hour: 'numeric', hour12: false}); return h >= 9 && h < 16; }"

    def told(self, x, now, seen=None):
        return self.js(f"return lwAlerts(A[0], A[1] * 1000, A[2], {self.RTH})", x, now, seen or {})

    def test_reached_then_how_it_ended(self):
        a = visit(at(14, 23))
        got = self.told(seen(a), at(14, 23) + 20)
        self.assertEqual([(e["title"], e["line"], e.get("quiet")) for e in got], [("NQ reached 21,100", "The heaviest line of all expiries, from below, 2:23 PM ET. 71% of it ends today. "
                                                                                 "Look back, 9 days: price turned at 7 of 50 first visits to a heavy line (14%) and at 31 of 210 to other prices (15%).", None)])
        told = {got[0]["key"]: (at(14, 23) + 20) * 1000}
        done = seen(dict(a, ended="turned", end=at(14, 30)))
        late = self.told(done, at(14, 30) + 30, told)
        self.assertEqual([(e["title"], e["line"], e["quiet"]) for e in late], [("NQ turned at 21,100", "2:30 PM ET, 7 minutes after it was reached.", True)])
        self.assertEqual(self.told(done, at(14, 30) + 30), [])                                      # its start was never told: neither is its end
        self.assertEqual(self.told(done, at(14, 30) + 30, {got[0]["key"]: at(11) * 1000}), [])      # an earlier visit there was
        self.assertEqual(self.told(done, at(14, 33) + 30, told), [])                                # too old to speak of
        self.assertEqual(self.told(dict(done, live=False), at(14, 30) + 30, told), [])              # a delayed minute decides nothing aloud

    def test_both_in_one_minute_is_one_pop_up(self):
        got = self.told(seen(visit(at(9, 48), ended="through", end=at(9, 48)), market="ES"), at(9, 49))
        self.assertEqual([(e["title"], e["line"].split(". ")[0]) for e in got], [("ES went through 21,100", "The heaviest line of all expiries, reached and passed at 9:48 AM ET")])

    def test_only_the_line_that_had_the_name_then(self):
        self.assertEqual(self.told(seen(visit(at(14, 23), title=False)), at(14, 23) + 20), [])

    def test_a_key_is_the_place_the_side_and_the_half_of_the_day(self):
        key = lambda t, **o: self.told(seen(visit(t, **o)), t + 20)[0]["key"]
        self.assertEqual(key(at(14, 23)), "heavy|NQ|2026-12-29|session|below|21000")
        self.assertEqual(key(at(2, 52)), "heavy|NQ|2026-12-29|night|below|21000")
        self.assertEqual(key(at(14, 23), **{"from": "above"}), "heavy|NQ|2026-12-29|session|above|21000")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class WhenItAsks(unittest.TestCase):
    def test_after_each_minute_and_when_price_passes_a_mark(self):
        x = answer(next=[21098.5, 21150])
        rows = [[None, 0, None], [6500, 6900, 1], [6500, 7600, 1], [6500, 59000, 1], [6500, 65900, 1], [6500, 66000, 1], [3000, 5900, 1], [3000, 6000, 1]]      # when the last answer came, now (ms after a full minute), the price
        price = [[21090, 21098.25, False], [21090, 21098.5, True], [21090, 21099, True], [21099, 21090, True], [21099, 21149, False], [21160, 21140, True], [21090, None, False], [None, 21160, False], [21098.5, 21098.5, False]]
        code = DUE + f"""const x = {json.dumps(x)}, T = 1000 * 60e3;
          console.log(JSON.stringify([{json.dumps(rows)}.map(([at, now]) => lwDue(at == null ? null : {{x, at: T + at, px: 1}}, T + now, 1)),
            {json.dumps(price)}.map(([was, px]) => lwDue({{x, at: T + 10e3, px: was}}, T + 12e3, px)), lwDue({{none: true, at: T + 10e3}}, T + 12e3, 5),
            [2900, 3000].map(ms => lwDue({{bad: "just started", at: T + 10e3}}, T + 10e3 + ms, null))]))"""
        got = json.loads(subprocess.run(["node", "-e", code], capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(got[0], [True, False, False, False, False, True, False, True])
        self.assertEqual(got[1], [p[2] for p in price])
        self.assertFalse(got[2])
        self.assertEqual(got[3], [False, True])                                                       # the app has just started: again after three seconds


if __name__ == "__main__":
    unittest.main()
