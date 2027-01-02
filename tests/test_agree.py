"""Every page shows the Cockpit's levels and one count under one name: tools/verify_agree.py finds a page that does not, and Quant
prints futures prices."""
import copy
import json
import re
import shutil
import subprocess
import unittest
from datetime import datetime
from pathlib import Path

from tools import verify_agree as va
from gexpro import level_days
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()
PX = re.search(r"^const futPx = .*", JS, re.M).group(0)
F, AT, PLAN_AT = 1.01, "2026-10-27T15:00:00+00:00", "2026-10-27T13:20:00+00:00"
tick = lambda p: round(p * F * 4) / 4
# made-up levels; at this ratio the walls fall between two ticks, so a page that leaves the rounding out differs
IDX = {"ZG": 20150.6, "CW": 20680.0, "PW": 20320.0, "AG": 20680.0}
PLAN = {"asof": PLAN_AT, "regime": "POSITIVE", "zg": 20075.4, "cw": 20740.0, "pw": 19910.0, "ag": 20740.0, "em": 150.0, "em_def": "close_v1"}


def world():
    walls = {va.KEYS[k]: {"price": v} for k, v in IDX.items()}
    paste = "GEX1;fac=1.01;off=0.0000;ts=1792854000000;zg=20150.60;cw=20680.00;pw=20320.00;ag=20680.00;R0=C20490:20.0,C20680:10.0,C20840:1.0,C20970:0.9,P20220:12.0,A20490:30.0;END"
    levels = {k: tick(v) for k, v in IDX.items() if k != "AG"}
    r = {"summary": dict(walls, asof=AT, regime="POSITIVE", extras={"expected_move": {"daily_def": "close_v1", "anchor_kind": "last close", "daily_points": 150.0}}),
         "mapped": dict({va.KEYS[k]: {"price": tick(v)} for k, v in IDX.items()}, mapping={"factor": F, "offset": 0.0},
                        clock={"status": "ok", "levels_at": {"CW": tick(20680), "PW": tick(20320), "C1": tick(20490)}}), "pine": paste,
         "session": {"levels": dict(levels, regime="POSITIVE"),
                     "open": {"asof": PLAN_AT, "regime": "POSITIVE", "factor": F, "offset": 0.0, **{k: tick(PLAN[k.lower()]) for k in ("ZG", "CW", "PW")}}}}
    return {"r": r, "ledger": {"sessions": [{"session": "2026-10-27", "market": "NQ", "plan": dict(PLAN)}]},
            "pastes": {"pastes": [{"session": "2026-10-27", "market": "NQ", "paste": "zg=20075.40;cw=20740.00;pw=19910.00;ag=20740.00"}]},
            "quant": {"odds": {"status": "ok", "session": "2026-10-27", "asof": PLAN_AT, "em": 150.0,
                               "levels": [{"key": k, "price": PLAN[p]} for k, p in (("ZG", "zg"), ("CW", "cw"), ("PW", "pw"), ("Ab1", "ag"))]}},
            "heat": {"columns": [{"t": 1, "zg": 20150.6, "cw": 20680.0, "pw": 20320.0, "f": F, "o": 0.0}]},
            "hist": {"cols": ["Zero gamma", "Call wall", "Put wall"], "rows": [[90, levels["ZG"], levels["CW"], levels["PW"]]],
                     "session": {"close": "2026-10-27T16:00:00-04:00"}},
            "w": {"published": {"payload": paste}},
            "saved": {"levels": dict(levels, C1=tick(20490), C2=tick(20680), C3=tick(20840), P1=tick(20220)), "regime": "POSITIVE"}}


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
        x["summary"]["ranked"] = {"call": [{"price": 20680.0, "share": .10}, {"price": 20490.0, "share": .05}], "put": [{"price": 20220.0, "share": .02}]}
        x["pine"] = "R=C20680:10.0,C20490:5.0,P20220:2.0,A20680:9.0;END"
        line = lambda k, share, side, rank, title=False: {"strike": k, "price": round(k * F, 2), "share": share, "side": side, "rank": rank, "title": title}
        watch = {"levels_at": datetime.fromisoformat(AT).timestamp() + .4, "band": 40, "heaviest": {"price": round(20650 * F, 2)},
                 "lines": [line(20650.0, .10, "call", 1, True), line(20490.0, .05, "call", 2), line(20220.0, .02, "put", 1)]}     # the name stayed 30 points off
        def bad(w, r=x):
            c = va.Compare()
            va.heavy_side(c, "NQ", r, w)
            return c.bad, c.left
        self.assertEqual(bad(watch), ([], []))
        for i, change in ((0, {"strike": 20630.0}), (1, {"strike": 20480.0}), (1, {"share": .06}), (2, {"price": 20220.0}), (0, {"title": False})):
            other = copy.deepcopy(watch)
            other["lines"][i].update(change)
            self.assertTrue(bad(other)[0], change)
        self.assertTrue(bad(watch, dict(x, pine=x["pine"].replace("P20220", "P20230")))[0])
        self.assertEqual([len(bad(w)[1]) for w in (None, dict(watch, levels_at=1.0))], [1, 1])

    def test_before_the_ledger_has_todays_plan_quants_is_compared_with_the_cockpits(self):
        x = world()
        x["ledger"]["sessions"] = []
        own = lambda: differ(x)
        self.assertEqual([b for b in own().bad if "Quant" in b], [])
        x["quant"]["odds"]["asof"] = "2026-12-24T14:00:00+00:00"
        self.assertTrue([b for b in own().bad if "Quant plan's time, against the Cockpit's" in b])

    def test_quant_with_the_session_before_is_found_once_the_plan_can_change_no_more(self):
        """29 Dec 2026: 2,504 values agreed at 9:45 AM ET with Quant one session behind, each page true to its own plan."""
        x, open_ = world(), CLOSE.replace(hour=9, minute=30)
        x["quant"]["odds"]["session"] = "2026-10-26"
        def behind(plan_at, pass_at):
            c = va.Compare()
            x["r"]["session"]["open"]["asof"], x["quant"]["asof"] = plan_at, pass_at
            va.plan_side(c, "NQ", x["r"], x["ledger"], x["pastes"], x["quant"], CLOSE, open_)
            return [b for b in c.bad if "Quant's session" in b]
        self.assertTrue(behind(PLAN_AT, "2026-10-27T09:45:00-04:00"))
        self.assertEqual(behind(PLAN_AT, "2026-10-27T09:30:40-04:00"), [])                         # its first pass after the open is a minute away
        self.assertEqual(behind("2026-10-27T08:50:00-04:00", "2026-10-27T09:45:00-04:00"), [])     # the 9:20 AM capture may still come

    def test_after_the_close_bias_is_compared_at_the_close_and_its_range_is_the_cockpits(self):
        """24 Dec 2026, 1:03 PM ET: the replay ended at 1:00 PM and the levels moved on; the range was centred on two prices."""
        x, at_ = world(), []
        x["r"]["summary"]["asof"] = "2026-10-27T20:03:00+00:00"
        em = {"anchor_label": "last close", "anchor": 20000.0, "daily_points": 150.0, "anchor_fut": 20200.0, "daily_points_fut": 151.5}
        x["r"]["mapped"]["extras"] = {"expected_move": em}
        x["r"]["bias"] = {"session": {"live": False}, "cone": [[0, 20200.0, 20200.0], [390, 20048.5, 20351.5]]}
        c = va.Compare()
        go = lambda: va.now_side(c, "NQ", x["r"], {"summary": x["r"]["summary"]}, x["heat"], x["hist"], lambda m, t: at_.append(t) or x["saved"])
        go()
        self.assertEqual((c.bad, at_[-1]), ([], CLOSE.timestamp()))
        x["r"]["bias"]["cone"][-1] = [390, 20049.0, 20352.0]                         # around a price half a point higher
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
                "Cockpit CW": put("r", "session", "levels", "CW", 20850.0), "header PW": put("r", "mapped", "put_wall", {"price": 20400.25}),
                "live paste ZG": put("r", "pine", "zg=20100.00;cw=20680.00;pw=20320.00;ag=20680.00"), "Heatmap CW": put("heat", "columns", 0, "cw", 20650.0),
                "Bias PW": put("hist", "rows", 0, 3, 20600.0), "charm clock PW": put("r", "mapped", "clock", "levels_at", "PW", 20523.2),      # 20,320 x 1.01, not on a tick
                "plan PW on the Cockpit": put("r", "session", "open", "PW", 20400.25),
                "plan's time on the Cockpit": put("r", "session", "open", "asof", "2026-10-27T13:30:40+00:00"),
                "Quant expected move": put("quant", "odds", "em", 50.0), "Quant AG": put("quant", "odds", "levels", 3, "price", 20680.0),
                "plan's expected move": put("ledger", "sessions", 0, "plan", "em", 50.0),
                "saved paste CW": put("pastes", "pastes", 0, "paste", "zg=20075.40;cw=20700.00;pw=19910.00;ag=20740.00"),
                "half-hour paste CW": put("saved", "levels", "CW", 20700.0), "half-hour paste C3": put("saved", "levels", "C3", None),
                "half-hour paste C4": put("saved", "levels", "C4", tick(20970))}.items():
            x = copy.deepcopy(world())
            change(x)
            self.assertTrue(any(name in b for b in differ(x).bad), name)

    def test_a_tick_between_two_pages_is_named(self):
        """28 Dec 2026: the header mapped zero gamma from its two decimals, the Cockpit from all of them, and the two stood a tick apart."""
        x = world()
        p = {"price": 20150.6155}                                      # made up: x 1.01 it is 20,352.122, from two decimals 20,352.126, and the next tick begins at 20,352.125
        x["r"]["summary"]["zero_gamma"], x["r"]["mapped"]["zero_gamma"] = p, {"price": 20352.25}
        x["r"]["pine"] = x["w"]["published"]["payload"] = x["r"]["pine"].replace("zg=20150.60", "zg=20150.62")
        x["heat"]["columns"][0]["zg"] = p["price"]
        x["hist"]["rows"][0][1] = x["r"]["session"]["levels"]["ZG"] = x["saved"]["levels"]["ZG"] = 20352.25
        self.assertEqual(differ(x).bad, [])
        x["r"]["session"]["levels"]["ZG"] = 20352.0
        self.assertEqual(len(differ(x).bad), 1)

    def test_after_an_early_close_the_move_is_the_next_sessions(self):
        x = world()
        x["r"]["summary"]["extras"]["expected_move"]["daily_points"] = 200.0
        self.assertTrue(differ(x).bad)
        self.assertEqual(differ(x, datetime.fromisoformat("2026-10-27T10:30:00-04:00")).bad, [])

    def test_a_plan_not_frozen_yet_is_left_out_not_passed(self):
        x = world()
        x["ledger"]["sessions"] = []
        self.assertEqual(differ(x).left, ["NQ plan: the Alpha Ledger has not frozen 2026-10-27 yet"])


def day(session, high, low, close, bias, call=None, put=None, crossed=False, hit=None, market="NQ", rebuilt=False, **levels):
    """A made-up session planned at 1,000 with an expected move of 100: call and put are the walls' grades by hand, (touched, held)."""
    wall = lambda x: x and {"touched": x[0], "held": x[1]}
    return {"session": session, "market": market, "source": "tradier", "status": "graded", "rebuilt": rebuilt, "graded_at": f"{session}T21:15:00+00:00",
            "plan": {"ref": 1000.0, "em": 100.0, "cw": 1050.0, "pw": 950.0, "zg": 990.0, "ag": 1050.0, "bias": bias, **levels},
            "outcome": {"high": high, "low": low, "close": close, "cw": wall(call), "pw": wall(put), "zg": {"crossed": crossed}, "bias_hit": hit}}


NO, HELD, BROKE = (False, False), (True, True), (True, False)


def counts():
    """Six live days of NQ, one for each way two pages can count apart, a rebuilt one and one of ES. Every total below was counted by hand."""
    rows = [day("2026-10-30", 1060.0, 999.0, 1055.0, "Bullish", BROKE, NO, hit=True, rebuilt=True),
            day("2026-11-02", 1052.0, 980.0, 1040.0, "Bullish", HELD, NO, True, True),                 # both pages: reached and held
            day("2026-11-03", 1046.0, 1001.0, 1030.0, "Bearish", HELD, NO, hit=False),                 # 4 points short of the wall
            day("2026-11-04", 1030.0, 994.0, 1020.0, "Neutral", None, NO, cw=995.0),                   # the wall already past the plan's price
            day("2026-11-05", 1060.0, 1020.0, 1055.0, "Neutral", BROKE, NO, zg=1010.0),                # the gap at the open passed zero gamma
            day("2026-11-06", 1051.0, 1000.0, 1050.0, "Bullish", HELD, NO, hit=True),                  # closed exactly on the wall
            day("2026-11-09", 1010.0, 948.0, 960.0, "Bearish", NO, HELD, True, True),                  # the day Quant shows
            day("2026-11-09", 1010.0, 940.0, 945.0, "Bullish", NO, BROKE, True, False, "ES"),
            {"session": "2026-11-10", "market": "NQ", "status": "missed", "plan": None, "outcome": None}]
    kn = lambda k, n: {"k": k, "n": n}

    def stats(n, cw, pw, walls, zg, bias):
        return {"sessions": n, "call_wall": {"touched": kn(*cw[0]), "held": kn(*cw[1])}, "put_wall": {"touched": kn(*pw[0]), "held": kn(*pw[1])},
                "walls_held": kn(*walls), "zg_crossed": kn(*zg), "bias": kn(*bias)}
    late = stats(1, ((1, 1), (0, 1)), ((0, 1), (0, 0)), (0, 1), (0, 1), (1, 1))
    ledger = {"rules": {"touch_em": 0.05}, "sessions": rows, "stats_rebuilt": {"NQ": late, "ALL": copy.deepcopy(late)},
              "stats": {"NQ": stats(6, ((4, 5), (3, 4)), ((1, 6), (1, 1)), (4, 5), (2, 6), (3, 4)),
                        "ES": stats(1, ((0, 1), (0, 0)), ((1, 1), (0, 1)), (0, 1), (1, 1), (0, 1)),
                        "ALL": stats(7, ((4, 6), (3, 4)), ((2, 7), (1, 2)), (4, 6), (3, 7), (3, 5))},
              "sources": [{"id": "smile", "name": "OCC + LSE vols", "own": {"NQ": {"bias": kn(1, 1)}}}]}
    kind = lambda n, touched, held: {"n": n, "touched": touched, "held": held, "hold_n": touched}
    wall = lambda k, n: {"key": k, "status": "none", "n": n, "sessions": 40, "rate": .4, "baseline": .3, "difference": .1, "interval": [-.1, .3], "p_value": .4}
    test = lambda k, n, back: {"type": k, "touches": n, "sessions": 40, "reject": .4, "baseline": .3, "difference": .1, "interval": [-.1, .3], "p_value": .4,
                               "outcomes": {"reject": back, "break": n - back - 1, "stall": 1}}
    quant = {"record": "alpha", "asof": "2026-11-10T12:00:00+00:00",
             "odds": {"status": "ok", "session": "2026-11-09", "record": {"sessions": 5, "types": {
                 "CW": kind(5, 4, 2), "PW": kind(5, 0, 0), "ZG": kind(5, 2, 1), "Ab1": kind(5, 3, 1)}}},
             "edge": {"record": "trackrecord-smile", "studies_at": "2026-11-10T11:00:00+00:00", "rows": [{"key": "bias", "k": 1, "n": 2}, wall("cw", 20), wall("pw", 25)]}}
    own = [day("2026-11-05", 1010.0, 990.0, 1005.0, "Bullish"), day("2026-11-06", 1010.0, 990.0, 1005.0, "Bearish"), day("2026-11-09", 1010.0, 990.0, 1005.0, "Neutral"),
           dict(day("2026-11-04", 1010.0, 990.0, 1005.0, "Bullish"), graded_at="2026-11-10T12:00:20+00:00")]                       # graded after Quant's last pass
    return {"ledger": ledger, "quant": quant, "record": {"sessions": own, "stats_rebuilt": {"NQ": {"bias": kn(0, 1)}}},
            "studies": {"computed_at": "2026-11-10T11:00:00+00:00", "markets": {"NQ": {"level_reaction": [test("CW", 20, 8), test("PW", 25, 10)]}}}}


def recorded():
    """counts() with the app's own record of those days (gexpro/level_days.py): what the Edge tests and Past levels say of them is made up."""
    x = counts()
    live = [s for s in x["ledger"]["sessions"] if s["market"] == "NQ"]
    hour = {("2026-10-30", "CW"): ("touch", "reject"), ("2026-11-02", "CW"): ("touch", "reject"), ("2026-11-04", "CW"): ("touch", "break"), ("2026-11-05", "CW"): ("gap_through", None),
            ("2026-11-06", "CW"): ("touch", "reject"), ("2026-11-09", "CW"): ("touch", "stall"), ("2026-11-09", "PW"): ("at_open", None), ("2026-11-02", "C1"): ("touch", "reject")}
    hours = [{"session": s["session"], "market": "NQ", "source": "tradier", "type": k, "level": 1050.0, "minute": 30 if (got := hour.get((s["session"], k), ("untouched", None)))[1] else None,
              "cat": got[0], "outcome": got[1], "dependent": (s["session"], k) == ("2026-11-06", "CW")} for s in live if s["plan"] for k in ("CW", "PW", "ZG", "C1")]
    first = lambda name, at: {"name": name, "index": 1050.0, "price": 1050.0, "level": 1050.0, "touch": {"at": at, "out": {"5": "bounce"} if at else {}}}
    pastes = [{"session": "2026-11-02", "market": "NQ", "source": "tradier", "ratio": 1.0, "levels": [first("CW", 30), first("PW", None), first("C1", 5)]}]
    test = lambda k, *ends: {"type": k, "touches": sum(ends), "sessions": 7, "reject": None, "outcomes": dict(zip(("reject", "break", "stall"), ends))}
    at = x["studies"]["computed_at"]
    x["studies"]["markets"]["NQ"].update(sessions=7, level_reaction=[test("ZG", 0, 0, 0), test("CW", 2, 1, 1), test("PW", 0, 0, 0), test("C1", 1, 0, 0)])
    for r, t in zip(x["quant"]["edge"]["rows"][1:], x["studies"]["markets"]["NQ"]["level_reaction"][1:3]):
        r.update({a: t.get(b) for a, b in (("n", "touches"), ("sessions", "sessions"), ("rate", "reject"), ("baseline", "baseline"), ("difference", "difference"), ("interval", "interval"), ("p_value", "p_value"))})
    rec = level_days.build(live, pastes, hours)
    said = level_days.counts(rec, "NQ", level_days.shown(rec, "NQ"))
    x["quant"]["ledger"], x["pastes"] = said, {"pastes": pastes}
    x["rec"] = {"counts": copy.deepcopy(said), "studies_at": at, "why": None, "days": rec["days"], "rows": rec["rows"]}
    return x


def apart(x):
    c = va.Compare()
    va.ledger_counts(c, x["ledger"])
    va.quant_counts(c, "NQ", x["ledger"], x["quant"])
    va.edge_counts(c, "NQ", x["ledger"], x["quant"], x["studies"], x["record"])
    if "rec" in x:
        va.record_side(c, "NQ", x["ledger"], x["quant"], x["studies"], x["pastes"], x["rec"])
    return c


class Counts(unittest.TestCase):
    def test_pages_that_count_apart_say_why(self):
        c = apart(counts())
        self.assertEqual((c.bad, c.left), ([], ["NQ why the counts differ, in Quant's words: Quant has no counts of the Alpha Ledger's beside its own"]))      # recorded() has them
        self.assertGreater(c.n, 90)
        self.assertEqual(c.why, [
            "NQ call wall held: Alpha Ledger 3 of 4, Quant 2 of 4: missed by 5% of the expected move or less +1 (held +1), "
            "already past the plan's price -1 (held -1), closed exactly on it +0 (held +1)",
            "NQ put wall held: Alpha Ledger 1 of 1, Quant 0 of 0: the day Quant shows +1 (held +1)",
            "NQ zero gamma traded through: Alpha Ledger 2, Quant 2: only the opening gap passed it -1, the day Quant shows +1",
            "NQ bias right: Alpha Ledger 3 of 4 (the live plans of every chain), Edge lab 1 of 2 (the OCC + LSE vols plans only, rebuilt days too)"])

    def test_a_planted_wrong_count_is_named(self):
        for path, wrong, name in (
                (("ledger", "stats", "NQ", "call_wall", "held", "k"), 4, "Alpha Ledger NQ, call wall held"),
                (("ledger", "stats", "NQ", "call_wall", "touched", "k"), 5, "NQ call wall, touches on the Alpha Ledger"),
                (("ledger", "stats", "ALL", "put_wall", "touched", "n"), 6, "Alpha Ledger NQ and ES, put wall touched"),
                (("ledger", "stats", "ES", "walls_held", "k"), 1, "Alpha Ledger ES, walls held"),
                (("ledger", "stats", "NQ", "zg_crossed", "k"), 3, "NQ zero gamma, touches on the Alpha Ledger"),
                (("ledger", "stats", "NQ", "bias", "k"), 2, "Alpha Ledger NQ, bias right"),
                (("ledger", "stats_rebuilt", "NQ", "bias", "k"), 0, "Alpha Ledger NQ, rebuilt, bias right"),
                (("ledger", "rules", "touch_em"), .1, "how near is a touch"),
                (("ledger", "sessions", 1, "outcome", "cw", "held"), False, "NQ 2026-11-02 call wall held"),
                (("ledger", "sessions", 3, "outcome", "cw"), {"touched": True, "held": True}, "NQ 2026-11-04 call wall touched"),
                (("ledger", "sessions", 5, "outcome", "bias_hit"), None, "NQ 2026-11-06 bias right"),
                (("ledger", "sessions", 6, "outcome", "zg", "crossed"), False, "NQ 2026-11-09 zero gamma traded through"),
                (("ledger", "sources", 0, "own", "NQ", "bias", "k"), 0, "NQ bias right on the OCC + LSE vols chain"),
                (("quant", "odds", "record", "types", "CW", "held"), 3, "Quant and Director, call wall held"),
                (("quant", "odds", "record", "types", "PW", "touched"), 1, "Quant and Director, put wall touched"),
                (("quant", "odds", "record", "types", "Ab1", "touched"), 4, "Quant and Director, AG touched"),
                (("quant", "odds", "record", "sessions"), 6, "Quant's record, sessions"),
                (("quant", "edge", "rows", 0, "k"), 2, "Edge lab, bias right"),
                (("quant", "edge", "rows", 1, "n"), 19, "Edge lab CW, first touches"),
                (("quant", "edge", "rows", 2, "interval"), [-.1, .2], "Edge lab PW, 95% range"),
                (("quant", "edge", "studies_at"), "2026-11-09T11:00:00+00:00", "when the tests were counted"),
                (("studies", "markets", "NQ", "level_reaction", 0, "outcomes", "reject"), 9, "Edge tests CW, the outcomes the badge")):
            x = at = counts()
            for k in path[:-1]:
                at = at[k]
            at[path[-1]] = wrong
            self.assertTrue(any(name in b for b in apart(x).bad), (path, apart(x).bad))

    def test_the_record_of_a_level_and_day_is_its_pages_own(self):
        """The app's own record of the made-up days against this file's rules: every way a wall can count on one page only."""
        x = recorded()
        walls = x["rec"]["counts"]["walls"]
        self.assertEqual({k: v for k, v in walls["CW"]["close_to_hour"].items() if v},                       # by hand, from the rows of recorded()
                         {"not_in_minutes": -1, "past_plan": 1, "jumped": -1, "same_price": -1, "only_minutes": 1, "rebuilt": 1})
        self.assertEqual((walls["CW"]["close"]["n"], walls["CW"]["hour"]), (4, {"n": 4, "reject": 2, "break": 1, "stall": 1}))
        self.assertEqual((walls["PW"]["close"]["n"], walls["PW"]["close_to_hour"]["at_open"], walls["PW"]["hour"]["n"]), (1, -1, 0))
        self.assertEqual({k: v for k, v in walls["CW"]["close_to_day"].items() if v != {"k": 0, "n": 0}},
                         {"near": {"k": -1, "n": -1}, "past_plan": {"k": 1, "n": 1}, "on_level": {"k": -1, "n": 0}})
        self.assertEqual(walls["PW"]["close_to_day"]["shown"], {"k": -1, "n": -1})
        c = apart(x)
        self.assertEqual((c.bad, c.left), ([], []))

    def test_a_planted_wrong_result_in_the_record_is_named(self):
        def row(key, session):
            return lambda x: next(r for r in x["rec"]["rows"] if (r["key"], r["session"]) == (key, session))
        note, wall = lambda x: x["quant"]["ledger"], lambda x: x["quant"]["ledger"]["walls"]["CW"]
        for of, key, wrong, name in (
                (row("CW", "2026-11-03"), "close", {"touched": False, "held": None}, "2026-11-03 record of the call wall, at the close"),
                (row("CW", "2026-11-03"), "day", {"touched": True, "held": True}, "2026-11-03 record of the call wall, for the model"),
                (row("ZG", "2026-11-05"), "crossed", True, "2026-11-05 record of the zero gamma, traded through"),
                (row("AG", "2026-11-02"), "day", None, "2026-11-02 record of the AG, for the model"),
                (row("CW", "2026-10-30"), "rebuilt", False, "2026-10-30 record of the call wall, rebuilt or live"),
                (row("C1", "2026-11-02"), "first", {"at": 6, "out": {}}, "2026-11-02 record of C1, first touch"),
                (row("all:C1", "2026-11-02"), "hour", None, "record of all:C1, the Edge tests' touches"),
                (lambda x: row("CW", "2026-11-04")(x)["hour"], "out", "reject", "record of CW, the Edge tests' touches: reject"),
                (lambda x: x["rec"]["counts"]["walls"]["CW"]["close_to_hour"], "jumped", 0, "Edge tests' note on the call wall, the sum"),
                (lambda x: x["rec"]["counts"]["walls"]["PW"]["close_to_hour"], "jumped", -1, "Edge tests' note on the put wall, jumped"),
                (lambda x: x["rec"]["counts"]["walls"]["CW"]["hour"], "n", 5, "Edge tests' note on the call wall, their count"),
                (wall, "close", {"k": 4, "n": 4}, "Quant's note on the call wall, Alpha Ledger's count"),
                (wall, "day", {"k": 3, "n": 4}, "Quant's note on the call wall, its own count"),
                (lambda x: wall(x)["close_to_day"], "near", {"k": 0, "n": -1}, "Quant's note on the call wall, missed by 5%"),
                (lambda x: note(x)["bias"], "live", {"k": 2, "n": 4}, "Quant's note on the bias, live"),
                (lambda x: note(x)["sessions"], "rebuilt", 2, "Quant's note, rebuilt sessions")):
            x = recorded()
            x["quant"]["ledger"] = copy.deepcopy(x["quant"]["ledger"])
            of(x)[key] = wrong
            self.assertTrue(any(name in b for b in apart(x).bad), (name, apart(x).bad))

    def test_the_record_of_another_moment_is_left_out(self):
        for change, said in ((lambda x: x["quant"]["ledger"].update(before="2026-11-06"), "Quant's last pass was before the newest day or run of the tests"),
                             (lambda x: x["quant"].update(ledger=None), "Quant has none"),
                             (lambda x: x["rec"].update(studies_at="2026-11-10T10:00:00+00:00"), "the tests were just counted again"),
                             (lambda x: x["studies"]["markets"]["NQ"].update(sessions=8), "1 of their sessions have another plan"),
                             (lambda x: x.update(rec=None), "no answer")):
            x = recorded()
            x["quant"]["ledger"] = copy.deepcopy(x["quant"]["ledger"])
            change(x)
            c = apart(x)
            self.assertEqual(c.bad, [])
            self.assertTrue(any(said in line for line in c.left), (said, c.left))

    def test_what_cannot_be_compared_now_is_left_out_not_passed(self):
        x = counts()
        x["studies"]["computed_at"] = "2026-11-10T11:59:50+00:00"                  # counted again 10 seconds before Quant's last pass
        self.assertEqual((apart(x).bad, len(apart(x).left)), ([], 2))
        x.update(quant=None, record=None)                                          # the hosted copy
        self.assertEqual((apart(x).bad, len(apart(x).left)), ([], 3))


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
