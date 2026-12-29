#!/usr/bin/env python
"""Every page shows the levels the Cockpit shows, and one count under one name. Compared value by value on the running app's own answers:

  now    the header, Cockpit and Levels (`mapped`, `session.levels`) are the calculation's index levels at its own ratio, the charm
         clock has them too, and the live paste, the /api/levels answer, and the newest Heatmap column and Bias row carry the same
         ones for their own minute
  heavy  the ten heavy lines of the level watch, which the Cockpit, Pro strategies and the alerts read, are the calculation's own ranks
         over all expiries, as the Live table's +G and -G and the paste's R token hold them, at its ratio; the line with the name stands at
         the strike that got it, less than a band from its own
  plan   the Cockpit's 9:30 plan is the plan the Alpha Ledger grades, the saved 9:30 paste holds and Quant's odds start from: the
         same calculation, walls, zero gamma, regime and expected move
  then   the half-hour paste and today's briefs hold the levels saved for the minute they name; of the paste's C and P levels
         the ones TradingView draws (from the third down 5% or more of the strongest one's share), and no other
  counts how often a wall was touched and held, zero gamma traded through and the bias right, counted here from the Alpha Ledger's
         sessions (plan, high, low, close) with this file's own rules: each session's marks, which Level history on Levels prints too,
         the Ledger's totals, live and rebuilt, and Quant's record, which the Director shows as well. The Ledger's count is Quant's
         and the sessions the two judge differently: the day Quant shows, a wall missed by 5% of the expected move or less, one that
         was past the plan's price already, a level only the opening gap passed, a close exactly on the wall. Edge lab's walls are
         the Edge tests', its bias call the record it names, live and rebuilt. Where two pages print two numbers, the reason is printed
  record /api/level-days, one row per level and session: each result in it is the one its own page has (the Ledger's session, Past
         levels' first touch, the Edge tests' touches), and the sums that Quant, Director and the Edge tests put in words (made-up numbers:
         "Alpha Ledger's 21 live touches, less 6 that price had jumped over before the open") add up and are recounted part by part

A level is one strike or one crossing, so they must be equal. Until 28 Dec 2026 a crossing could differ by the page's rounding,
half a tick: the header mapped it from two decimals, as the paste holds it, the Cockpit from all of them. Every page does the first
now (gexsys/mapping.py futures_price), and `fut` here works it out by itself. First run 24 Dec 2026: the Cockpit's plan had NQ's
put wall 400 points from the graded one, and Quant printed index prices beside the Cockpit's futures prices.

  python tools/verify_agree.py [--url http://127.0.0.1:8765]"""
from __future__ import annotations

import argparse
import json
import math
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
TICK = 0.25
KEYS = {"ZG": "zero_gamma", "CW": "call_wall", "PW": "put_wall", "AG": "abs_gamma"}
NEAR = 0.05                                                    # the Alpha Ledger's touch: this share of the expected move short of the wall is enough
# the parts of the sentence between the Alpha Ledger's count and Quant's (gexpro/level_days.py close_to_day), as quant_counts below names them
DAY_PARTS = {"the day Quant shows": "shown", "missed by 5% of the expected move or less": "near", "already past the plan's price": "past_plan", "closed exactly on it": "on_level"}
# and between it and the Edge tests' (close_to_hour), for a wall the Ledger counts as touched: the test's own answer for that day
HOUR_PARTS = {"gap_through": "jumped", "at_open": "at_open", "no_prior_close": "no_prior_close", "untouched": "not_in_minutes"}
NAMES = {"cw": "call wall", "pw": "put wall", "zg": "zero gamma", "ag": "AG"}


def price(v):
    return v.get("price") if isinstance(v, dict) else v


def tokens(paste: str) -> dict:
    return dict(t.split("=", 1) for t in (paste or "").split(";") if "=" in t)


def fut(p, f: float, o: float):
    """An index price as every page prints it in futures: from two decimals, at this ratio, on the nearest tick (a tie goes up)."""
    return None if p is None else math.floor((round(p, 2) * f + o) / TICK + 0.5) * TICK


class Compare:
    def __init__(self):
        self.n, self.bad, self.left, self.why = 0, [], [], []

    def same(self, where: str, got, want, tol: float = 0.0, by: str = "the Cockpit has"):
        if want is None and got is None:
            return
        self.n += 1
        ok = got == want if isinstance(want, str) or want is None or got is None else abs(float(got) - float(want)) <= tol + 1e-9
        if not ok:
            self.bad.append(f"{where}: {got} where {by} {want}")


def now_side(c: Compare, m: str, r: dict, other: dict, heat: dict, hist: dict, at) -> None:
    s, M, S = r["summary"], r.get("mapped"), r.get("session") or {}
    mp = (M or {}).get("mapping")
    at_ratio = lambda p: fut(p, mp["factor"], mp.get("offset") or 0.0) if mp else p
    pine = tokens(r.get("pine"))
    for k, key in KEYS.items():
        index = price(s.get(key))
        if M:
            c.same(f"{m} header {k}", price(M.get(key)), at_ratio(index))
        if k != "AG":
            c.same(f"{m} Cockpit {k}", (S.get("levels") or {}).get(k), at_ratio(index))
        c.same(f"{m} live paste {k}", pine.get(k.lower()), index, 0.005)
        c.same(f"{m} /api/levels {k}", price(other["summary"].get(key)), index)
    c.same(f"{m} Cockpit regime", (S.get("levels") or {}).get("regime"), s.get("regime"))
    clock = (M or {}).get("clock") or {}
    if clock.get("status") == "ok":
        lv = at(m, datetime.fromisoformat(s["asof"]).timestamp())["levels"]
        for k, v in clock["levels_at"].items():
            c.same(f"{m} charm clock {k}", v, lv.get(k))
    col = heat["columns"][-1] if heat.get("columns") else None
    if col:
        lv = at(m, col["t"])["levels"]
        for k in ("ZG", "CW", "PW"):
            if col.get(k.lower()) is not None:
                c.same(f"{m} Heatmap {k}", fut(col[k.lower()], col["f"], col["o"]), lv.get(k))
    rows, cols = hist.get("rows") or [], hist.get("cols") or []
    if rows:
        row = dict(zip(cols, rows[-1][1:]))
        shut = datetime.fromisoformat(hist["session"]["close"])          # the replay ends there, the Cockpit goes on
        lv = at(m, min(datetime.fromisoformat(s["asof"]), shut).timestamp())["levels"]
        for k, name in (("ZG", "Zero gamma"), ("CW", "Call wall"), ("PW", "Put wall")):
            if name in row:
                c.same(f"{m} Bias {k}", row[name], lv.get(k))
    b, em = r.get("bias") or {}, ((M or s).get("extras") or {}).get("expected_move") or {}
    if b and not b["session"]["live"] and em.get("anchor_label") == "last close":
        mid, day = em.get("anchor_fut") or em["anchor"], em.get("daily_points_fut") or em["daily_points"]
        for side, got, x in (("low", b["cone"][-1][1], mid - day), ("high", b["cone"][-1][2], mid + day)):
            c.same(f"{m} Bias expected range, {side}", got, x, 0.01)


def heavy_side(c: Compare, m: str, r: dict, watch: dict | None) -> None:
    s, mp = r["summary"], (r.get("mapped") or {}).get("mapping")
    ranks = {k: {x["price"]: x["share"] for x in s["ranked"][k]} for k in ("call", "put")}
    words = [w.split(":") for w in tokens(r.get("pine")).get("R", "").split(",") if ":" in w]
    for k, letter in (("call", "C"), ("put", "P")):
        said = {float(w[0][1:]): float(w[1]) / 100 for w in words if w[0][0] == letter}
        c.same(f"{m} live paste, heavy {k} lines", str(sorted(said)), str(sorted(ranks[k])))
        for p in said.keys() & ranks[k].keys():
            c.same(f"{m} live paste, share of {p:g}", said[p], ranks[k][p], 0.0005)
    if not watch or not mp or abs((watch.get("levels_at") or 0) - datetime.fromisoformat(s["asof"]).timestamp()) >= 1:
        c.left.append(f"{m} heavy lines: " + ("the level watch has no answer" if not watch else "the level watch counts from another calculation"))
        return
    c.same(f"{m} Pro strategies, how many lines", len(watch["lines"]), sum(map(len, ranks.values())))
    for x in watch["lines"]:
        k, share = list(ranks[x["side"]].items())[x["rank"] - 1]
        c.same(f"{m} Pro strategies, {x['side']} line {x['rank']}", x["strike"], k, watch["band"] - 0.01 if x["title"] else 0)
        c.same(f"{m} Pro strategies, share of {k:g}", x["share"], share, 1e-6)
        c.same(f"{m} Pro strategies, price of {x['strike']:g}", x["price"], fut(x["strike"], mp["factor"], mp.get("offset") or 0.0), 0.13)     # to the cent, not to the tick
    if watch.get("heaviest"):
        c.same(f"{m} heaviest line is one of the ten", next((x["price"] for x in watch["lines"] if x["title"]), None), watch["heaviest"]["price"])


def plan_side(c: Compare, m: str, r: dict, ledger: dict, pastes: dict, quant: dict | None, close: datetime | None, open_: datetime | None = None) -> None:
    op = (r.get("session") or {}).get("open")
    day = datetime.fromisoformat(r["summary"]["asof"]).astimezone(NY).date().isoformat()
    row = next((x for x in ledger.get("sessions") or [] if x["session"] == day and x["market"] == m), None)
    plan = (row or {}).get("plan")
    if not op or not plan:
        c.left.append(f"{m} plan: " + ("the Cockpit has none at this hour" if not op else f"the Alpha Ledger has not frozen {day} yet"))
    else:
        f, o = op.get("factor") or 1.0, op.get("offset") or 0.0
        c.same(f"{m} plan's time on the Cockpit", op["asof"], plan["asof"])
        c.same(f"{m} plan's regime on the Cockpit", op["regime"], plan["regime"])
        for k in ("ZG", "CW", "PW"):
            if plan.get(k.lower()) is not None:
                c.same(f"{m} plan {k} on the Cockpit", op.get(k), fut(plan[k.lower()], f, o))
        past = next((p for p in pastes.get("pastes") or [] if (p["session"], p["market"]) == (day, m)), None)
        if past and past.get("ratio_of") == "plan":
            c.same(f"{m} plan's futures ratio in the Alpha Ledger", past["ratio"], f, 1e-9)
            for lv in past["levels"]:
                if lv["name"] in ("ZG", "CW", "PW"):
                    c.same(f"{m} Past levels {lv['name']}", lv["price"], op.get(lv["name"]), TICK + 0.01 if lv["name"] == "ZG" else 0.01)
        held = (r["summary"].get("extras") or {}).get("expected_move") or {}
        before_close = close is not None and datetime.fromisoformat(r["summary"]["asof"]) < close          # after it the move is the next session's
        if plan.get("em_def") == held.get("daily_def") and held.get("anchor_kind") == "last close" and before_close:
            c.same(f"{m} plan's expected move", plan["em"], held["daily_points"], 0.005)
        elif plan.get("em_def") != "close_v1":
            c.left.append(f"{m} plan's expected move: frozen by the older rule ({plan.get('em_def')})")
    for p in pastes.get("pastes") or []:
        x = next((x for x in ledger.get("sessions") or [] if (x["session"], x["market"]) == (p["session"], m)), None)
        if p["market"] == m and x and x.get("plan"):
            t = tokens(p["paste"])
            for k in KEYS:
                if x["plan"].get(k.lower()) is not None:
                    c.same(f"{m} {p['session']} saved paste {k}", t.get(k.lower()), x["plan"][k.lower()], 0.01)
    odds = (quant or {}).get("odds") or {}
    if op and open_ and odds.get("status") == "ok" and datetime.fromisoformat(op["asof"]) >= open_ - timedelta(minutes=10) \
            and datetime.fromisoformat(quant["asof"]) >= open_ + timedelta(minutes=2):               # an older plan waits for the 9:20 AM capture, on Quant alone
        c.same(f"{m} Quant's session, against the Cockpit's plan", odds["session"], day)
    x = next((x for x in ledger.get("sessions") or [] if (x["session"], x["market"]) == (odds.get("session"), m)), None)
    if odds.get("status") == "ok" and x and x.get("plan"):
        c.same(f"{m} Quant plan's time", odds["asof"], x["plan"]["asof"])
        c.same(f"{m} Quant expected move", odds["em"], x["plan"]["em"])
        for lv in odds["levels"]:
            k = "AG" if lv["key"] == "Ab1" else lv["key"]                  # the definition's key; the page prints AG
            c.same(f"{m} Quant {k}", lv["price"], x["plan"][k.lower()], 0.005)
    elif odds.get("status") == "ok" and op and odds.get("session") == day:         # the first half hour: Quant has today's plan before the ledger does
        c.same(f"{m} Quant plan's time, against the Cockpit's", odds["asof"], op["asof"])


def then_side(c: Compare, m: str, w: dict, briefs: dict, at) -> None:
    t = tokens((w.get("published") or {}).get("payload"))
    if t.get("ts"):
        lv, f = at(m, int(t["ts"]) / 1000)["levels"], float(t["fac"])
        for k in ("ZG", "CW", "PW"):
            c.same(f"{m} half-hour paste {k}", fut(float(t[k.lower()]), f, float(t["off"])), lv.get(k))
        ranks = [(x[0], *map(float, x[1:].split(":"))) for x in (t.get("R0") or t.get("R0e") or "").split(",") if x[:1] in ("C", "P")]
        most, nth = max((x[2] for x in ranks), default=0.0), {"C": 0, "P": 0}
        for side, strike, share in ranks:
            nth[side] += 1
            k, drawn = f"{side}{nth[side]}", nth[side] < 3 or share >= 0.05 * most
            c.same(f"{m} half-hour paste {k}", fut(strike, f, float(t["off"])) if drawn else None, lv.get(k))
    today = datetime.now(timezone.utc) - timedelta(hours=24)
    for kind, b in (briefs.get("latest") or {}).items():
        for x in (b or {}).get("markets") or []:
            if x.get("market") == m and x.get("asof") and datetime.fromisoformat(x["asof"]) > today:
                lv = at(m, datetime.fromisoformat(x["asof"]).timestamp())
                c.same(f"{m} {kind} brief zero gamma", x.get("zero_gamma"), lv["levels"].get("ZG"), TICK)
                c.same(f"{m} {kind} brief regime", x.get("regime"), lv["regime"])


def at_close(p: dict, o: dict, k: str):
    """(touched, held) as the Alpha Ledger grades a level at the close; None: no such level, or price was past the wall at the plan."""
    level = p.get(k)
    if level is None:
        return None
    if k == "zg":
        return o["low"] <= level <= o["high"], None
    side = 1 if k == "cw" else -1
    if (level - p["ref"]) * side <= 0:
        return None
    touched = (level - (o["high"] if side > 0 else o["low"])) * side <= NEAR * p["em"]
    return touched, touched and (o["close"] - level) * side <= 0


def from_plan(p: dict, o: dict, k: str):
    """(touched, held) as Quant counts it: price came to the level itself between the plan's price and the day's range, then closed on
    the side it came from; None: no such level, or the plan was made exactly on it."""
    level, ref = p.get(k), p["ref"]
    if not level or level == ref:
        return None
    touched = min(ref, o["low"]) <= level <= max(ref, o["high"])
    return touched, touched and (o["close"] - level) * (ref - level) > 0


def bias_right(p: dict, o: dict):
    way = {"Bullish": 1, "Bearish": -1}.get(p.get("bias"), 0) * (o["close"] - p["ref"])
    return way > 0 if way else None


def total(marks) -> tuple:
    """(how many had the level, touched, held) of the days' marks."""
    marks = [x for x in marks if x]
    return len(marks), sum(x[0] for x in marks), sum(bool(x[1]) for x in marks)


def graded(ledger: dict, m: str) -> list:
    return [x for x in ledger.get("sessions") or [] if x["status"] == "graded" and m in ("ALL", x["market"])]


def ledger_counts(c: Compare, ledger: dict) -> None:
    rows = "the plan and the day's prices give"
    c.same("Alpha Ledger, how near is a touch", (ledger.get("rules") or {}).get("touch_em"), NEAR, by="the rule here is")
    for x in graded(ledger, "ALL"):
        p, o, day = x["plan"], x["outcome"], f"{x['market']} {x['session']}"
        for k in ("cw", "pw"):
            said, mark = o.get(k), at_close(p, o, k)
            c.same(f"{day} {NAMES[k]} touched, Alpha Ledger and Level history", said and said["touched"], mark and mark[0], by=rows)
            c.same(f"{day} {NAMES[k]} held, Alpha Ledger and Level history", said and said["held"], mark and mark[1], by=rows)
        crossed = at_close(p, o, "zg")
        c.same(f"{day} zero gamma traded through, Alpha Ledger", o.get("zg") and o["zg"]["crossed"], crossed and crossed[0], by=rows)
        c.same(f"{day} bias right, Alpha Ledger", o.get("bias_hit"), bias_right(p, o), by=rows)
    for name, late in (("stats", False), ("stats_rebuilt", True)):
        for m, said in (ledger.get(name) or {}).items():
            use = [x for x in graded(ledger, m) if bool(x.get("rebuilt")) == late]
            marks = {k: total(at_close(x["plan"], x["outcome"], k) for x in use) for k in ("cw", "pw", "zg")}
            calls = [b for x in use if (b := bias_right(x["plan"], x["outcome"])) is not None]
            both = [marks["cw"][i] + marks["pw"][i] for i in range(3)]
            for what, got, k, n in (("sessions", {"k": said["sessions"], "n": said["sessions"]}, len(use), len(use)),
                                    ("call wall touched", said["call_wall"]["touched"], marks["cw"][1], marks["cw"][0]),
                                    ("call wall held", said["call_wall"]["held"], marks["cw"][2], marks["cw"][1]),
                                    ("put wall touched", said["put_wall"]["touched"], marks["pw"][1], marks["pw"][0]),
                                    ("put wall held", said["put_wall"]["held"], marks["pw"][2], marks["pw"][1]),
                                    ("walls held", said["walls_held"], both[2], both[1]),
                                    ("zero gamma traded through", said["zg_crossed"], marks["zg"][1], marks["zg"][0]),
                                    ("bias right", said["bias"], sum(calls), len(calls))):
                where = f"Alpha Ledger {'NQ and ES' if m == 'ALL' else m}{', rebuilt' if late else ''}, {what}"
                c.same(where, f"{got['k']} of {got['n']}", f"{k} of {n}", by="its sessions count")


def quant_counts(c: Compare, m: str, ledger: dict, quant: dict | None) -> None:
    odds = (quant or {}).get("odds") or {}
    if odds.get("status") != "ok" or quant.get("record") != "alpha":
        c.left.append(f"{m} touch counts on Quant: " + ("no answer" if odds.get("status") != "ok" else "they come from another record than the Alpha Ledger"))
        return
    types, live = odds["record"]["types"], [x for x in graded(ledger, m) if not x.get("rebuilt")]
    note, why_not = quant.get("ledger"), "Quant has no counts of the Alpha Ledger's beside its own"
    if note and note["through"] != max((x["session"] for x in graded(ledger, m)), default=None):
        note, why_not = None, "a session was graded after Quant's last pass"
    if not note:
        c.left.append(f"{m} why the counts differ, in Quant's words: {why_not}")
    else:
        for late, stats in (("live", "stats"), ("rebuilt", "stats_rebuilt")):
            of = (ledger.get(stats) or {}).get(m) or {"bias": {"k": 0, "n": 0}, "sessions": 0}
            c.same(f"{m} Quant's note on the bias, {late}", f"{note['bias'][late]['k']} of {note['bias'][late]['n']}", f"{of['bias']['k']} of {of['bias']['n']}", by="the Alpha Ledger has")
            c.same(f"{m} Quant's note, {late} sessions", note["sessions"][late], of["sessions"], by="the Alpha Ledger has")
    before = [x for x in live if x["session"] < odds["session"]]
    c.same(f"{m} Quant's record, sessions", odds["record"]["sessions"], len(before), by="the Alpha Ledger's sessions count")
    for k, name in NAMES.items():
        q = types["Ab1" if k == "ag" else k.upper()]
        n, touched, held = total(from_plan(x["plan"], x["outcome"], k) for x in before)
        c.same(f"{m} Quant and Director, {name} touched", f"{q['touched']} of {q['n']}", f"{touched} of {n}", by="the Alpha Ledger's sessions count")
        c.same(f"{m} Quant and Director, {name} held", f"{q['held']} of {q['hold_n']}", f"{held} of {touched}", by="the Alpha Ledger's sessions count")
        if k == "ag":
            continue                                          # the Ledger counts no touch of it
        said = (ledger["stats"].get(m) or {})[{"cw": "call_wall", "pw": "put_wall", "zg": "zg_crossed"}[k]]
        page = (said["k"], 0) if k == "zg" else (said["touched"]["k"], said["held"]["k"])
        parts: dict = {}                                      # why -> [touches, of them held] the Ledger has more than Quant
        for x in live:
            a, b = (f(x["plan"], x["outcome"], k) or (False, False) for f in (at_close, from_plan))
            if x["session"] >= odds["session"]:
                why, b = "the day Quant shows", (False, False)
            elif a[0] and not b[0]:
                why = "missed by 5% of the expected move or less"
            elif b[0] and not a[0]:
                why = "only the opening gap passed it" if k == "zg" else "already past the plan's price"
            else:
                why = "closed exactly on it"
            more = (a[0] - b[0], 0 if k == "zg" else a[1] - b[1])
            if any(more):
                was = parts.setdefault(why, [0, 0])
                was[0], was[1] = was[0] + more[0], was[1] + more[1]
        sums = [sum(v[i] for v in parts.values()) for i in (0, 1)]
        c.same(f"{m} {name}, touches on the Alpha Ledger", page[0], q["touched"] + sums[0], by="Quant's count and the days between them give")
        if k != "zg":
            c.same(f"{m} {name}, held on the Alpha Ledger", page[1], q["held"] + sums[1], by="Quant's count and the days between them give")
        if note and k != "zg":
            wall, pair = note["walls"][k.upper()], lambda x: f"{x['k']} of {x['n']}"
            c.same(f"{m} Quant's note on the {name}, Alpha Ledger's count", pair(wall["close"]), f"{page[1]} of {page[0]}", by="the Alpha Ledger has")
            c.same(f"{m} Quant's note on the {name}, its own count", pair(wall["day"]), f"{q['held']} of {q['touched']}", by="its table has")
            for why, key in DAY_PARTS.items():
                was = parts.get(why, [0, 0])
                c.same(f"{m} Quant's note on the {name}, {why}", pair(wall["close_to_day"][key]), f"{-was[1]} of {-was[0]}", by="the days between them give")
        if parts:
            count = (lambda a, h: f"{a}") if k == "zg" else (lambda a, h: f"{h} of {a}")
            c.why.append(f"{m} {name} {'traded through' if k == 'zg' else 'held'}: Alpha Ledger {count(*page)}, Quant {count(q['touched'], q['held'])}: "
                         + ", ".join(f"{why} {v[0]:+d}" + ("" if k == "zg" else f" (held {v[1]:+d})") for why, v in parts.items()))


def edge_counts(c: Compare, m: str, ledger: dict, quant: dict | None, studies: dict | None, record: dict | None) -> None:
    edge = (quant or {}).get("edge") or {}
    rows = {r["key"]: r for r in edge.get("rows") or []}
    tests = {r["type"]: r for r in (((studies or {}).get("markets") or {}).get(m) or {}).get("level_reaction") or []}
    if not rows or not tests:
        c.left.append(f"{m} walls on Edge lab: no answer from " + ("Quant" if not rows else "the Edge tests"))
    elif edge.get("studies_at") != studies["computed_at"] and seconds(quant["asof"]) < seconds(studies["computed_at"]) + 90:
        c.left.append(f"{m} walls on Edge lab: the Edge tests were just counted again")         # Quant reads them twice a minute
    else:
        c.same(f"{m} Edge lab, when the tests were counted", edge.get("studies_at"), studies["computed_at"], by="the Edge tests have")
        for k in ("CW", "PW"):
            row, t = rows[k.lower()], tests.get(k)
            if not t:
                c.same(f"{m} Edge lab {k}", row["status"], "unavailable", by="the Edge tests have no row:")
                continue
            for what, a, b in (("first touches", "n", "touches"), ("sessions", "sessions", "sessions"), ("turned back", "rate", "reject"),
                               ("random levels", "baseline", "baseline"), ("difference", "difference", "difference"), ("p value", "p_value", "p_value")):
                c.same(f"{m} Edge lab {k}, {what}", row.get(a), t.get(b), 1e-9, by="the Edge tests have")
            c.same(f"{m} Edge lab {k}, 95% range", str(row.get("interval")), str(t.get("interval")), by="the Edge tests have")
    for k, t in tests.items():                                # the badge on Levels counts the outcomes, the other pages the touches
        ends = t.get("outcomes") or {}
        c.same(f"{m} Edge tests {k}, the outcomes the badge on Levels counts", sum(ends.values()), t["touches"], by="its touches are")
        if t.get("reject") is not None and t["touches"]:
            c.same(f"{m} Edge tests {k}, turned back", t["reject"], ends["reject"] / t["touches"], 5e-4, by="its outcomes give")
    b = rows.get("bias")
    if not b or not record:
        c.left.append(f"{m} bias on Edge lab: " + ("no answer from Quant" if not b else f"no answer from its record ({edge.get('record')})"))
        return
    calls = [hit for x in record["sessions"] if x["market"] == m and x.get("plan") and x.get("outcome")
             and not (x.get("graded_at") and seconds(x["graded_at"]) > seconds(quant["asof"]))          # graded after Quant's last pass
             and (hit := bias_right(x["plan"], x["outcome"])) is not None]
    c.same(f"{m} Edge lab, bias right", f"{b['k']} of {b['n']}", f"{sum(calls)} of {len(calls)}", by="its record's sessions count")
    own = next((s for s in ledger.get("sources") or [] if f"trackrecord-{s['id']}" == edge["record"]), None)
    late = ((record.get("stats_rebuilt") or {}).get(m) or {}).get("bias")
    if own and late:
        live = own["own"][m]["bias"]
        c.same(f"{m} bias right on the {own['name']} chain, Alpha Ledger's live and rebuilt", f"{live['k'] + late['k']} of {live['n'] + late['n']}",
               f"{sum(calls)} of {len(calls)}", by="the record's sessions count")
        said = ledger["stats"][m]["bias"]
        if (said["k"], said["n"]) != (b["k"], b["n"]):
            c.why.append(f"{m} bias right: Alpha Ledger {said['k']} of {said['n']} (the live plans of every chain), Edge lab {b['k']} of {b['n']} "
                         f"(the {own['name']} plans only, rebuilt days too)")


def record_side(c: Compare, m: str, ledger: dict, quant: dict | None, studies: dict | None, pastes: dict, rec: dict | None) -> None:
    """/api/level-days against the pages it was put together from, and the sums the Edge tests and Edge lab print."""
    if not rec:
        c.left.append(f"{m} the record of a level and a day: no answer (the hosted copy has none)")
        return
    rows = {(r["session"], r["key"]): r for r in rec["rows"]}
    result = lambda x: x and f"{x['touched']} {x['held']}"
    for x in graded(ledger, m):
        for k in NAMES:
            if not x["plan"].get(k):
                continue
            r, at = rows.get((x["session"], k.upper())) or {}, f"{m} {x['session']} record of the {NAMES[k]}"
            graded_as, by_model = at_close(x["plan"], x["outcome"], k) if k != "ag" else None, from_plan(x["plan"], x["outcome"], k)
            mark = lambda a: a and f"{a[0]} {a[1] if a[0] else None}"
            c.same(f"{at}, rebuilt or live", str(r.get("rebuilt")), str(bool(x.get("rebuilt"))), by="the Alpha Ledger has")
            if k == "zg":
                c.same(f"{at}, traded through", str(r.get("crossed")), str(graded_as[0]), by="the Alpha Ledger's session gives")
            elif k != "ag":
                c.same(f"{at}, at the close", result(r.get("close")), mark(graded_as), by="the Alpha Ledger's session gives")
            c.same(f"{at}, for the model", result(r.get("day")), mark(by_model), by="Quant's rule gives")
    for p in (p for p in pastes.get("pastes") or [] if p["market"] == m):
        for lv in p["levels"]:
            r = rows.get((p["session"], lv["name"])) or {}
            c.same(f"{m} {p['session']} record of {lv['name']}, first touch", str(r.get("first")), str(lv.get("touch")), by="Past levels has")
    n = rec["counts"]
    note = (quant or {}).get("ledger")
    same_run = (quant or {}).get("edge", {}).get("studies_at") == rec["studies_at"]
    if note and (note["before"], note["through"]) == (n["before"], n["through"]) and same_run and bool(note["study_sessions"]) == bool(n["study_sessions"]):
        c.same(f"{m} the record's counts", json.dumps(n, sort_keys=True), json.dumps(note, sort_keys=True), by="Quant has")
    else:
        c.left.append(f"{m} the record's counts against Quant's: " + ("Quant has none" if not note else "Quant's last pass was before the newest day or run of the tests"))
    mine = (((studies or {}).get("markets") or {}).get(m)) or {}
    if not n["study_sessions"] or not mine or studies["computed_at"] != rec["studies_at"]:
        c.left.append(f"{m} the record's Edge tests: " + (rec.get("why") or "the tests were just counted again"))
        return
    days = sum(d["in_study"] for d in rec["days"])
    c.same(f"{m} sessions of the Edge tests in the record", days, sum(n["study_sessions"].values()), by="its count says")
    if days != mine["sessions"]:
        c.left.append(f"{m} the record's Edge tests: {mine['sessions'] - days} of their sessions have another plan than the Alpha Ledger's copy here")
        return
    hour = lambda k: [r for r in rec["rows"] if r["key"] == k and r["hour"]]
    counted = lambda r: bool(r["hour"]) and r["hour"]["cat"] == "touch" and not r["hour"]["dependent"]
    for t in mine["level_reaction"]:
        k = {"Ab1": "AG"}.get(t["type"], t["type"] if t["type"] in ("ZG", "CW", "PW") else f"all:{t['type']}")
        hits = [r["hour"]["out"] for r in hour(k) if counted(r)]
        ends = t.get("outcomes") or {}
        c.same(f"{m} record of {k}, the Edge tests' touches", len(hits), t["touches"], by="the Edge tests have")
        for end in ("reject", "break", "stall"):
            c.same(f"{m} record of {k}, the Edge tests' touches: {end}", hits.count(end), ends.get(end, 0), by="the Edge tests have")
    for k in ("CW", "PW"):
        wall, name, own = n["walls"][k], NAMES[k.lower()], dict.fromkeys(n["walls"][k]["close_to_hour"], 0)
        said = {t["type"]: t for t in mine["level_reaction"]}.get(k) or {"touches": 0}
        c.same(f"{m} Edge tests' note on the {name}, their count", wall["hour"]["n"], said["touches"], by="their table has")
        c.same(f"{m} Edge tests' note on the {name}, the sum", wall["close"]["n"] + sum(wall["close_to_hour"].values()), wall["hour"]["n"], by="they count")
        for r in (r for r in rec["rows"] if r["key"] == k):
            at_the_close = bool(r["close"] and r["close"]["touched"] and not r["rebuilt"])
            if at_the_close and not counted(r):
                own["not_in_study" if not r["hour"] else HOUR_PARTS.get(r["hour"]["cat"], "same_price")] -= 1
            elif counted(r) and not at_the_close:
                own["rebuilt" if r["rebuilt"] else "only_minutes" if r["close"] else "past_plan"] += 1
        for part, want in own.items():
            c.same(f"{m} Edge tests' note on the {name}, {part}", wall["close_to_hour"][part], want, by="the record's rows give")


def seconds(at: str) -> float:
    return datetime.fromisoformat(at).timestamp()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    base = ap.parse_args().url.rstrip("/")

    def get(path: str):
        with urllib.request.urlopen(base + path, timeout=30) as r:
            return json.load(r)

    def maybe(path: str):
        try:
            return get(path)
        except urllib.error.HTTPError:
            return None
    try:
        every = get("/api/all")
    except (urllib.error.URLError, OSError) as e:
        print(f"SKIP the app does not answer at {base} ({type(e).__name__})")
        return 1
    c, saved = Compare(), {}

    def at(m: str, t: float) -> dict:
        key = (m, int(t) + 1)                                 # the end of the second a page names (columns and pastes drop the fraction)
        if key not in saved:
            saved[key] = get(f"/api/levels-at?market={m}&t={key[1]}")
        return saved[key]
    ledger, pastes, briefs = get("/api/alpha-ledger"), get("/api/alpha-pastes"), get("/api/briefings")
    ledger_counts(c, ledger)
    for w in every["workers"]:
        m, r = w["market"], w.get("result")
        if not r or r["summary"].get("status") == "UNAVAILABLE":
            c.left.append(f"{m}: no calculation")
            continue
        quant = maybe(f"/api/quant?market={m}")               # the hosted copy has none
        quant_counts(c, m, ledger, quant)
        name = ((quant or {}).get("edge") or {}).get("record")
        tests = maybe("/api/studies")
        edge_counts(c, m, ledger, quant, tests, maybe(f"/api/{name}") if name else None)
        record_side(c, m, ledger, quant, tests, pastes, maybe(f"/api/level-days?market={m}"))
        for _ in range(4):                                    # the answers of one calculation: a newer one may come between two of them
            heat, hist, other = get(f"/api/heatmap?market={m}"), get(f"/api/bias-history?market={m}"), get(f"/api/levels?market={m}")
            if other["summary"]["asof"] == r["summary"]["asof"]:
                break
            w = next(x for x in get("/api/all")["workers"] if x["market"] == m)
            r = w["result"]
        now_side(c, m, r, other, heat, hist, at)
        heavy_side(c, m, r, maybe(f"/api/level-watch?market={m}"))      # none without Tradier, or when the app has just started
        start, end = ((hist.get("session") or {}).get(k) for k in ("open", "close"))            # the session's own, an early close included
        plan_side(c, m, r, ledger, pastes, quant, datetime.fromisoformat(end) if end else None, datetime.fromisoformat(start) if start else None)
        then_side(c, m, w, briefs, at)
    for x in c.left:
        print("  left out:", x)
    for x in c.why:
        print("  two counts, and why:", x)
    for x in c.bad:
        print("  DIFFERS:", x)
    print(f"{c.n} values, every page against the Cockpit and every count against its sessions: " + ("ALL MATCH" if c.n and not c.bad else f"{len(c.bad)} DIFFER" if c.n else "NOTHING TO CHECK"))
    return 0 if c.n and not c.bad else 1


if __name__ == "__main__":
    sys.exit(main())
