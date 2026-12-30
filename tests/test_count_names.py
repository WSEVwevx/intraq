"""The same count has the same name on Alpha Ledger, Quant and Director, or its label says why it is another one (29 Dec 2026).

The page's own functions run in node on made-up rows."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from briefings import morning
from gexpro import level_days

JS = {f: (Path(__file__).resolve().parents[1] / "dashboard" / "js" / f"{f}.js").read_text(encoding="utf-8").replace("\r\n", "\n")
      for f in ("quant", "ledger", "director", "help", "levels")}
HELD = "Held at the close, if touched"
STUBS = """const esc = v => String(v), num = (v, d) => Number(v).toFixed(d), sday = d => d, pct = v => Math.round(100 * v) + "%", STATIC = false;
const el = {}, $ = id => el[id] ||= {children: [], innerHTML: "", textContent: ""}, store = {get: (k, d) => d, set(){}};
"""


def piece(file, start, end="\n}\n"):
    return start + JS[file].split(start, 1)[1].split(end, 1)[0] + end


def node(src):
    return json.loads(subprocess.run(["node"], input=STUBS + src, capture_output=True, encoding="utf-8", check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Names(unittest.TestCase):
    def odds(self, alpha, sessions):
        one = {"n": 4, "touched": 3, "rate": .75, "ci": [.3, .95], "model": .6, "brier": .2, "held": 1, "hold_n": 3, "hold_rate": 1 / 3, "hold_ci": [.1, .8]}
        o = {"status": "ok", "mode": "final", "session": "2026-03-04", "nearest": "CW", "ref": 100, "sigma_points": 2, "em": 2, "alpha": alpha,
             "levels": [{"key": "Ab1", "name": "largest |gamma| strike", "price": 99, "p": .5, "p_plan": .5}], "first_hit": {"lower": "Ab1", "upper": "CW", "p_lower": .3, "p_upper": .2, "p_neither": .5},
             "record": {"sessions": sessions, "first": "2026-03-02", "last": "2026-03-03", "roll_week_sessions": 0, "types": {"Ab1": one}, "all": one}}
        src = "".join(piece("quant", s, "\n") for s in ("const QT_NOW = ", "const qtPc = ", "const qtLt1 = ", "const qtCi = ", "const qtCn = ", "const qtTouch = "))
        return node("const qtFut = () => null, qtWhen = x => x, etTime = x => x;\n" + src + piece("quant", "function qtOdds(O, L){")
                    + f"console.log(JSON.stringify(qtOdds({json.dumps(o)})));")

    def test_quant_says_which_days_its_record_counts(self):
        got = self.odds(True, 57)
        self.assertIn("Record: 57 live sessions before this one, 2026-03-02 to 2026-03-03", got)
        self.assertIn(f"<th>{HELD}</th>", got)
        self.assertIn("Record: 1 live session before this one,", self.odds(True, 1))
        self.assertIn("Record: 2 graded sessions before this one,", self.odds(False, 2))      # another record than the ledger's: it may hold rebuilt days
        self.assertIn("Record: no live session before this one yet", self.odds(True, 0))
        self.assertIn('$("qtOdds").innerHTML = qtOdds(O.status === "ok" ? Object.assign({index: Q.index, alpha: Q.record === "alpha"}, O) : O, Q.ledger);', JS["quant"])

    def test_quant_calls_the_strike_ag_everywhere(self):
        got = self.odds(True, 2)
        for part in ("AG first 30%", "CW first 20%", "neither by the close 50%"):
            self.assertIn(part, got)
        self.assertNotIn("Ab1", got)

    def test_director_uses_the_same_names(self):
        src = piece("director", "const DR_MIN = ", "\n") + piece("director", "function drRecHtml(")
        q = {"record": "alpha", "odds": {"record": {"sessions": 7, "types": {"ZG": {}, "Ab1": {"held": 2, "hold_n": 5}}}}, "day": {"sessions": 3}}
        say = lambda q: node(src + f"console.log(JSON.stringify(drRecHtml({{visits: [], tests: []}}, null, {json.dumps(q)}, 'NQ')));")
        got = say(q)
        self.assertIn(f"<th>{HELD}</th>", got)
        self.assertIn("<tr><td>AG</td>", got)                          # these counts are the every-expiry strike's, not the first expiry's Ab1
        self.assertIn("Quant: NQ, 7 live sessions before this one, and 3 for the half hours.", got)
        self.assertIn("<th>Bounced, 60 min later</th>", got)            # where price stood an hour on (reactions.py), not at any time within it
        self.assertIn("Quant: NQ, 7 sessions before this one", say({**q, "record": "trackrecord-occ"}))
        src = "const etDay = () => '2026-03-04';" + piece("ledger", "const WALL_PARTS = ", "};\n") + piece("ledger", "function wallSum(") + src
        self.assertIn("3 for the half hours. CW on Alpha Ledger: 9 of 21, it already counts today.</p>", say({**q, "ledger": self.counts()}))

    def test_edge_tests_name_the_all_expiry_ranking(self):
        src = piece("ledger", "const studyLv = ", "\n") + piece("ledger", "const studyLvs = ", "\n")
        got = node(src + """console.log(JSON.stringify([["ZG", "CW", "PW", "Ab1", "C1", "P3"].map(studyLv),
            studyLvs("nearest level type P2: 30 touches at 12 in its 70 sessions"), studyLvs("level Ab1: more rejections; split zg_distance: the groups differ"), studyLvs(null)]));""")
        self.assertEqual(got, [["ZG", "CW", "PW", "AG", "C1, all expiries", "P3, all expiries"], "nearest level type P2, all expiries: 30 touches at 12 in its 70 sessions",
                               "level AG: more rejections; split zg_distance: the groups differ", ""])
        self.assertNotIn("<td>${r.type}</td>", JS["ledger"])            # no row of the study prints its key

    def counts(self, **more):
        """A block of gexpro/level_days.py counts, every number made up: CW 9 of 21 on Alpha Ledger, 8 of 20 on Quant, 16 in the Edge tests;
        PW the same everywhere."""
        zero = {"k": 0, "n": 0}
        same = {"close": {"k": 3, "n": 8}, "day": {"k": 3, "n": 8}, "hour": {"n": 8}, "close_to_day": {"shown": zero}, "close_to_hour": {"jumped": 0}}
        cw = {"close": {"k": 9, "n": 21}, "day": {"k": 8, "n": 20}, "hour": {"n": 16}, "close_to_day": {"shown": {"k": -1, "n": -1}, "near": zero},
              "close_to_hour": {"jumped": -6, "at_open": -3, "rebuilt": 4, "same_price": 0}}
        return {"before": "2026-03-04", "study_sessions": {"live": 52, "rebuilt": 9}, "bias": {"live": {"k": 7, "n": 18}}, "walls": {"CW": {**cw, **more}, "PW": same}}

    def total(self, sentence):
        """The end count and what the sentence itself adds up to: held and touched, or touches alone."""
        pairs = [(sign, int(k), int(n or 0)) for sign, k, n in re.findall(r"(held|,|Ledger's|less|plus) (\d+)(?: of (\d+))?", sentence)]
        self.assertIn(pairs[0][0], ("held", ","))
        way = {"Ledger's": 1, "plus": 1, "less": -1}
        return pairs[0][1:], tuple(sum(way[s] * x[i] for s, *x in pairs[1:]) for i in (0, 1))

    def why(self, c, to, now="2026-03-05"):
        return node(f"const etDay = () => '{now}';" + piece("ledger", "const WALL_PARTS = ", "};\n") + piece("ledger", "function wallSum(")
                    + f"console.log(JSON.stringify(wallSum({json.dumps(c)}, '{to}')));")

    def test_a_difference_is_a_sum_that_can_be_added_up(self):
        got = self.why(self.counts(), "day")
        self.assertEqual(got, "CW on Alpha Ledger: 9 of 21, it already counts 2026-03-04.")               # the one usual difference, from the grade to the next plan
        self.assertEqual(self.why(self.counts(), "day", "2026-03-04"), "CW on Alpha Ledger: 9 of 21, it already counts today.")
        hour = self.why(self.counts(), "hour")
        self.assertEqual(hour, "CW, 16 here: Alpha Ledger's 21 live touches, less 6 that price had jumped over before the open, less 3 at the opening price, plus 4 on rebuilt days.")
        full = self.why(self.counts(day={"k": 7, "n": 21}, close_to_day={"shown": {"k": 0, "n": -1}, "near": {"k": -2, "n": -2}, "past_plan": {"k": 1, "n": 3}, "on_level": {"k": -1, "n": 0}}), "day")
        self.assertEqual(full, "CW held 7 of 21 here: Alpha Ledger's 9 of 21, less 0 of 1 on 2026-03-04, less 2 of 2 that came within 5% of the expected move, not to the wall, "
                               "plus 1 of 3 already past when the plan was made, less 1 held by a close exactly on the wall.")
        end, sums = self.total(full)
        self.assertEqual(end, sums)
        self.assertIn(", less 0 of 1 today, less 2 of 2 that", self.why(self.counts(close_to_day={"shown": {"k": 0, "n": -1}, "near": {"k": -2, "n": -2}}), "day", "2026-03-04"))
        end, sums = self.total(hour)
        self.assertEqual(end[0], sums[0])

    def test_no_sentence_where_the_counts_are_the_same_or_missing(self):
        c = self.counts(day={"k": 9, "n": 21}, close_to_day={"shown": {"k": 0, "n": 0}}, hour=None, close_to_hour=None)
        self.assertEqual([self.why(x, to) for x in (c, None, {}) for to in ("day", "hour")], [""] * 6)

    def test_every_part_of_the_record_has_words(self):
        parts = level_days.counts({"days": [], "rows": [], "hours": True, "other": []}, "NQ")["walls"]["CW"]
        words = node("const etDay = () => '';" + piece("ledger", "const WALL_PARTS = ", "};\n") + "console.log(JSON.stringify(Object.keys(WALL_PARTS)));")
        self.assertEqual(sorted(words), sorted({*parts["close_to_day"], *parts["close_to_hour"]} - {"shown"}))        # shown: the day itself is named

    def edge(self, ledger, more=()):
        rows = [{"key": "bias", "name": "Bias call", "n": 8, "k": 5, "needed": 250, "status": "few", "verdict": "too few (8)"},
                {"key": "cw", "name": "CW turns price back (first touch)", "n": 4, "needed": 20, "unit": "touches", "have_sessions": None, "need_sessions": None, "status": "few", "verdict": "too few (4)"},
                {"key": "pw", "name": "PW turns price back (first touch)", "n": 25, "needed": 64, "unit": "sessions", "have_sessions": 40, "need_sessions": 64, "status": "none", "rate": .4, "verdict": "no edge found"},
                {"key": "pin", "name": "Pin", "n": 7, "needed": 40, "status": "few", "verdict": "too few (7)"}, *more]
        e = {"status": "ok", "record": "trackrecord-smile", "rows": rows, "tries": 9, "luck": .3, "sidak_alpha": .01}
        src = "const etDay = () => '', defVer = f => '';" + "".join(piece("quant", s, "\n") for s in ("const qtPc = ", "const qtCi = ", "const QT_REC = "))
        src += piece("ledger", "const WALL_PARTS = ", "};\n") + piece("ledger", "function wallSum(") + "".join(piece("quant", f"function {f}(") for f in ("qtRing", "qtEdgeTip", "qtEdge"))
        return node(src + f"console.log(JSON.stringify(qtEdge({json.dumps(e)}, {json.dumps(ledger)})));")

    def test_edge_lab_says_the_unit_the_record_and_the_sum(self):
        got = self.edge(self.counts())
        self.assertIn("<th>Collected / needed</th>", got)
        for title, shown in (("8 of 250 calls", "8 / 250"), ("4 of 20 touches", "4 / 20"), ("40 of 64 sessions", "40 / 64"), ("7 of 40 sessions", "7 / 40")):
            self.assertRegex(got, f'title="{title}">.*?<span>{shown} <span class="qt-dim">{title.split()[-1]}</span></span>')
        self.assertIn(">Bias call, OCC + LSE plans only</span>", got)
        self.assertIn("Rebuilt days are included. Alpha Ledger counts the live plans of every chain: 7 of 18 right.", got)
        self.assertEqual(got.count("9 of 61 sessions are rebuilt days."), 2)
        self.assertEqual(got.count("CW, 16 here: Alpha Ledger's 21 live touches"), 1)                    # on its own row only
        plain = self.edge(None)                                       # Quant on another record than the Alpha Ledger's: no counts to compare
        self.assertIn("within 60 minutes", plain)
        self.assertNotIn("Alpha Ledger", plain)
        none = self.edge({**self.counts(), "bias": {"live": {"k": 0, "n": 0}}})                          # no call is graded yet
        self.assertIn("Rebuilt days are included.", none)
        self.assertNotIn("0 of 0", none)
        done = self.edge(None, [{"key": "cw", "name": "CW tested", "n": 25, "needed": None, "unit": None, "have_sessions": None, "need_sessions": None, "status": "none", "rate": .4, "verdict": "no edge found"}])
        self.assertRegex(done, r'CW tested</span>.*?<td class="qt-rg">-</td>')                           # nothing that could be named is needed: no full ring

    def test_the_first_touch_counts_say_what_edge_tests_leave_out(self):
        cell = {"touches": 9, "bounce": {"k": 3, "n": 9, "rate": 1 / 3, "random": .3}, "break": {"k": 3, "n": 9, "rate": 1 / 3, "random": .3}, "verdict": "few"}
        trk = {"reactions": {"days": 4, "rules": {"min_touches": 15}, "types": [{"type": "cw", "name": "Call wall", "h": {"15": cell}}]}}
        got = node(f"const trk = {json.dumps(trk)}, sdayY = d => d;\n" + piece("ledger", "let rxH = ", "\n") + piece("ledger", "function renderReactions(){")
                   + "renderReactions(); console.log(JSON.stringify(el.trkRx.innerHTML));")
        self.assertIn("Levels that price had jumped over before the open count here, not in Edge tests; rebuilt days are included.", got)


class Words(unittest.TestCase):
    def test_the_ledgers_rows_have_the_shared_name(self):
        for row in ("Call wall", "Put wall"):
            self.assertIn(f'"{row} {HELD[0].lower()}{HELD[1:]}"', JS["ledger"])
        self.assertRegex(JS["ledger"], r'kpi\("Walls held at the close", .*\$\{wh\.k\} of \$\{wh\.n\} touches')      # the headline: one line at 1366 px, and "if touched" is the line under it
        self.assertNotRegex(JS["ledger"], "held when touched")
        self.assertTrue(morning.LABEL["wall_holds"].endswith(f" {HELD[0].lower()}{HELD[1:]}"))                # the briefs' score too

    def test_turned_back_is_not_called_held(self):
        for f in ("quant", "ledger", "levels"):
            self.assertNotRegex(JS[f], r"`held \$\{o\.reject\}|<th>Rejected</th>|Sessions / needed")
        self.assertIn("<th>Turned back</th>", JS["ledger"])

    def test_past_levels_judges_a_quarter_hour_later(self):
        self.assertIn(">First touch, 15 min later</th>", JS["ledger"])
        self.assertIn("<b>First touch, 15 min later</b>", JS["help"])

    def test_edge_lab_names_the_studys_own_series(self):
        self.assertIn("level reaction: ${Q.edge.studies_series ||", JS["quant"])
        self.assertNotIn("level reaction: main", JS["quant"])

    def test_the_volatility_card_and_its_help_have_one_title(self):
        page = (Path(__file__).resolve().parents[1] / "dashboard" / "index.html").read_text(encoding="utf-8")
        card = re.search(r'data-help="quant_regime".*?<h2>([^<]+)</h2>', page)[1]
        self.assertEqual(re.search(r'quant_regime: \{title: "([^"]+)"', JS["help"])[1], card)


if __name__ == "__main__":
    unittest.main()
