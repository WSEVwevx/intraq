"""Every page shows the Cockpit's levels: tools/verify_agree.py finds a page that does not, and Quant prints futures prices."""
import copy
import json
import re
import shutil
import subprocess
import unittest
from datetime import datetime
from pathlib import Path

from tools import verify_agree as va
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()
PX = re.search(r"^const futPx = .*", JS, re.M).group(0)
F, AT, PLAN_AT = 1.01, "2026-10-27T15:00:00+00:00", "2026-10-27T13:20:00+00:00"
tick = lambda p: round(p * F * 4) / 4
IDX = {"ZG": 27468.8, "CW": 28010.0, "PW": 27970.0, "AG": 28010.0}
PLAN = {"asof": PLAN_AT, "regime": "POSITIVE", "zg": 27581.38, "cw": 27980.0, "pw": 27360.0, "ag": 27980.0, "em": 197.0, "em_def": "close_v1"}


def world():
    walls = {va.KEYS[k]: {"price": v} for k, v in IDX.items()}
    paste = "GEX1;fac=1.01;off=0.0000;ts=1792854000000;zg=27468.80;cw=28010.00;pw=27970.00;ag=28010.00;R0=C27900:20.0,C28010:10.0,C28100:1.0,C28200:0.9,P27700:12.0,A27900:30.0;END"
    levels = {k: tick(v) for k, v in IDX.items() if k != "AG"}
    r = {"summary": dict(walls, asof=AT, regime="POSITIVE", extras={"expected_move": {"daily_def": "close_v1", "anchor_kind": "last close", "daily_points": 197.0}}),
         "mapped": dict({va.KEYS[k]: {"price": tick(v)} for k, v in IDX.items()}, mapping={"factor": F, "offset": 0.0},
                        clock={"status": "ok", "levels_at": {"CW": tick(28010), "PW": tick(27970), "C1": tick(27900)}}), "pine": paste,
         "session": {"levels": dict(levels, regime="POSITIVE"),
                     "open": {"asof": PLAN_AT, "regime": "POSITIVE", "factor": F, "offset": 0.0, **{k: tick(PLAN[k.lower()]) for k in ("ZG", "CW", "PW")}}}}
    return {"r": r, "ledger": {"sessions": [{"session": "2026-10-27", "market": "NQ", "plan": dict(PLAN)}]},
            "pastes": {"pastes": [{"session": "2026-10-27", "market": "NQ", "paste": "zg=27581.38;cw=27980.00;pw=27360.00;ag=27980.00"}]},
            "quant": {"odds": {"status": "ok", "session": "2026-10-27", "asof": PLAN_AT, "em": 197.0,
                               "levels": [{"key": k, "price": PLAN[p]} for k, p in (("ZG", "zg"), ("CW", "cw"), ("PW", "pw"), ("Ab1", "ag"))]}},
            "heat": {"columns": [{"t": 1, "zg": 27468.8, "cw": 28010.0, "pw": 27970.0, "f": F, "o": 0.0}]},
            "hist": {"cols": ["Zero gamma", "Call wall", "Put wall"], "rows": [[90, levels["ZG"], levels["CW"], levels["PW"]]],
                     "session": {"close": "2026-10-27T16:00:00-04:00"}},
            "w": {"published": {"payload": paste}},
            "saved": {"levels": dict(levels, C1=tick(27900), C2=tick(28010), C3=tick(28100), P1=tick(27700)), "regime": "POSITIVE"}}


CLOSE = datetime.fromisoformat("2026-10-27T16:00:00-04:00")


def differ(x, close=CLOSE):
    c, at = va.Compare(), lambda m, t: x["saved"]
    va.now_side(c, "NQ", x["r"], {"summary": x["r"]["summary"]}, x["heat"], x["hist"], at)
    va.plan_side(c, "NQ", x["r"], x["ledger"], x["pastes"], x["quant"], close)
    va.then_side(c, "NQ", x["w"], {}, at)
    return c


class Agree(unittest.TestCase):
    def test_the_heavy_lines_are_the_calculations_own(self):
        x = world()["r"]
        x["summary"]["ranked"] = {"call": [{"price": 28010.0, "share": .10}, {"price": 27900.0, "share": .05}], "put": [{"price": 27700.0, "share": .02}]}
        x["pine"] = "R=C28010:10.0,C27900:5.0,P27700:2.0,A28010:9.0;END"
        line = lambda k, share, side, rank, title=False: {"strike": k, "price": round(k * F, 2), "share": share, "side": side, "rank": rank, "title": title}
        watch = {"levels_at": datetime.fromisoformat(AT).timestamp() + .4, "band": 40, "heaviest": {"price": round(27980 * F, 2)},
                 "lines": [line(27980.0, .10, "call", 1, True), line(27900.0, .05, "call", 2), line(27700.0, .02, "put", 1)]}     # the name stayed 30 points off
        def bad(w, r=x):
            c = va.Compare()
            va.heavy_side(c, "NQ", r, w)
            return c.bad, c.left
        self.assertEqual(bad(watch), ([], []))
        for i, change in ((0, {"strike": 27960.0}), (1, {"strike": 27890.0}), (1, {"share": .06}), (2, {"price": 27700.0}), (0, {"title": False})):
            other = copy.deepcopy(watch)
            other["lines"][i].update(change)
            self.assertTrue(bad(other)[0], change)
        self.assertTrue(bad(watch, dict(x, pine=x["pine"].replace("P27700", "P27710")))[0])
        self.assertEqual([len(bad(w)[1]) for w in (None, dict(watch, levels_at=1.0))], [1, 1])

    def test_after_the_close_bias_is_compared_at_the_close_and_its_range_is_the_cockpits(self):
        """24 Dec 2026, 1:03 PM ET: the replay ended at 1:00 PM and the levels moved on; the range was centred on two prices."""
        x, at_ = world(), []
        x["r"]["summary"]["asof"] = "2026-10-27T20:03:00+00:00"
        em = {"anchor_label": "last close", "anchor": 28000.0, "daily_points": 197.0, "anchor_fut": 28100.0, "daily_points_fut": 198.0}
        x["r"]["mapped"]["extras"] = {"expected_move": em}
        x["r"]["bias"] = {"session": {"live": False}, "cone": [[0, 28100.0, 28100.0], [390, 27902.0, 28298.0]]}
        c = va.Compare()
        go = lambda: va.now_side(c, "NQ", x["r"], {"summary": x["r"]["summary"]}, x["heat"], x["hist"], lambda m, t: at_.append(t) or x["saved"])
        go()
        self.assertEqual((c.bad, at_[-1]), ([], CLOSE.timestamp()))
        x["r"]["bias"]["cone"][-1] = [390, 27905.0, 28301.0]
        go()
        self.assertEqual(len(c.bad), 2)

    def test_one_set_of_levels_passes(self):
        c = differ(world())
        self.assertEqual((c.bad, c.left), ([], []))
        self.assertGreater(c.n, 40)

    def test_each_page_that_differs_is_named(self):
        def put(*path):
            def go(x):
                for k in path[:-2]:
                    x = x[k]
                x[path[-2]] = path[-1]
            return go
        for name, change in {
                "Cockpit CW": put("r", "session", "levels", "CW", 28254.0), "header PW": put("r", "mapped", "put_wall", {"price": 28031.75}),
                "live paste ZG": put("r", "pine", "zg=27400.00;cw=28010.00;pw=27970.00;ag=28010.00"), "Heatmap CW": put("heat", "columns", 0, "cw", 28040.0),
                "Bias PW": put("hist", "rows", 0, 3, 28000.0), "charm clock PW": put("r", "mapped", "clock", "levels_at", "PW", 28249.7), "plan PW on the Cockpit": put("r", "session", "open", "PW", 28031.75),
                "plan's time on the Cockpit": put("r", "session", "open", "asof", "2026-10-27T13:30:40+00:00"),
                "Quant expected move": put("quant", "odds", "em", 24.27), "Quant AG": put("quant", "odds", "levels", 3, "price", 28010.0),
                "plan's expected move": put("ledger", "sessions", 0, "plan", "em", 24.27),
                "saved paste CW": put("pastes", "pastes", 0, "paste", "zg=27581.38;cw=28000.00;pw=27360.00;ag=27980.00"),
                "half-hour paste CW": put("saved", "levels", "CW", 28000.0), "half-hour paste C3": put("saved", "levels", "C3", None),
                "half-hour paste C4": put("saved", "levels", "C4", tick(28200))}.items():
            x = copy.deepcopy(world())
            change(x)
            self.assertTrue(any(name in b for b in differ(x).bad), name)

    def test_a_tick_between_two_pages_is_named(self):
        """28 Dec 2026: zero gamma at 27,468.9355 is 27,743.75 in futures from its two decimals and was 27,743.50 on the Cockpit."""
        x = world()
        p = {"price": 27468.9355}
        x["r"]["summary"]["zero_gamma"], x["r"]["mapped"]["zero_gamma"] = p, {"price": 27743.75}
        x["r"]["pine"] = x["w"]["published"]["payload"] = x["r"]["pine"].replace("zg=27468.80", "zg=27468.94")
        x["heat"]["columns"][0]["zg"] = p["price"]
        x["hist"]["rows"][0][1] = x["r"]["session"]["levels"]["ZG"] = x["saved"]["levels"]["ZG"] = 27743.75
        self.assertEqual(differ(x).bad, [])
        x["r"]["session"]["levels"]["ZG"] = 27743.5
        self.assertEqual(len(differ(x).bad), 1)

    def test_after_an_early_close_the_move_is_the_next_sessions(self):
        x = world()
        x["r"]["summary"]["extras"]["expected_move"]["daily_points"] = 315.0
        self.assertTrue(differ(x).bad)
        self.assertEqual(differ(x, datetime.fromisoformat("2026-10-27T10:30:00-04:00")).bad, [])

    def test_a_plan_not_frozen_yet_is_left_out_not_passed(self):
        x = world()
        x["ledger"]["sessions"] = []
        self.assertEqual(differ(x).left, ["NQ plan: the Alpha Ledger has not frozen 2026-10-27 yet"])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class QuantPrices(unittest.TestCase):
    """24 Dec 2026: Quant gave the call wall in SPX prices under a header that gave it in ES prices."""
    def run_js(self, asof, op, mode="live"):
        fn = PX + "\n" + re.search(r"^const openMap = .*?; \};$", JS, re.S | re.M).group(0) + re.search(r"function qtFut\(O\)\{.*?\n\}", JS, re.S).group(0)
        js = f"""const ET = {{timeZone: "America/New_York"}}, etDay = d => d.toLocaleDateString("en-CA", ET), quant = {{market: "ES"}};
          const data = {{workers: [{{market: "ES", result: {{summary: {{asof: "{asof}"}}, mapped: {{mapping: {{factor: 1.02, offset: 0}}}}, session: {{open: {json.dumps(op)}}}}}}}]}};
          {fn}
          const f = qtFut({{session: "2026-12-24", mode: "{mode}"}}); console.log(JSON.stringify(f && [f.p(7500), f.d(10)]));"""
        return json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)

    def test_the_plan_is_printed_at_its_opens_ratio(self):
        op = {"factor": 1.008567222, "offset": 0.0, "asof": "2026-12-24T14:20:25+00:00"}
        p, d = self.run_js("2026-12-24T17:00:00+00:00", op)
        self.assertEqual((p, round(d, 2)), (7564.25, 10.09))
        self.assertEqual(self.run_js("2026-12-24T14:10:00+00:00", None, "plan")[0], 7650.0)            # before the open: the ratio of now
        self.assertIsNone(self.run_js("2026-12-28T14:40:00+00:00", dict(op, asof="2026-12-28T14:20:00+00:00")))   # another session's ratio: never
        self.assertIsNone(self.run_js("2026-12-24T23:30:00+00:00", None, "final"))                      # the evening after: index prices, named so

    def test_level_history_prints_todays_row_at_the_same_ratio(self):
        """24 Dec 2026: the put wall of the 9:30 plan was two ticks apart on Levels and on the Cockpit and Quant."""
        fut = re.search(r"  const fut = \(p, s\) => .*", JS).group(0)
        op = {"factor": 1.008567222, "offset": 0.0, "asof": "2026-12-24T14:20:25+00:00"}
        js = f"""const ET = {{timeZone: "America/New_York"}}, etDay = d => d.toLocaleDateString("en-CA", ET), mp = {{factor: 1.008505456, offset: 0}};
          const r = {{summary: {{asof: "2026-12-24T18:21:00+00:00"}}, session: {{open: {json.dumps(op)}}}}};
          {PX}
          {re.search(r"^const openMap = .*?; [}];$", JS, re.S | re.M).group(0)}
          {fut}
          console.log(JSON.stringify([fut(7400, {{session: "2026-12-24"}}), fut(7000, {{session: "2026-12-23"}}), fut(7400), fut(null, null)]));"""
        out = json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(out, [7463.5, 7059.5, 7463.0, None])
        self.assertNotIn("num(fut(p.pw), 0)", JS)

    def test_the_chart_by_strike_prints_prices_that_trade(self):
        """28 Dec 2026: its table and its tooltip gave a strike as 27,979.77 where the live table said 27,979.75."""
        line = re.search(r"^  const m = w\.result\.mapped, f = .*", JS, re.M).group(0)
        js = f"""{PX}
          const w = {{result: {{mapped: {{mapping: {{factor: 1.0101, offset: 0}}}}}}}};
          {line}
          console.log(JSON.stringify([f(27700), f(27710)]));"""
        out = json.loads(subprocess.run(["node"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual(out, [27979.75, 27989.75])

    def test_the_every_expiry_strike_has_one_name(self):
        self.assertIn('qtKey = k => k === "Ab1" ? "AG" : k', JS)
        self.assertNotIn("${esc(l.key)}", JS)


if __name__ == "__main__":
    unittest.main()
