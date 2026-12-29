#!/usr/bin/env python
"""Every page shows the levels the Cockpit shows. Compared value by value on the running app's own answers:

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


def price(v):
    return v.get("price") if isinstance(v, dict) else v


def tokens(paste: str) -> dict:
    return dict(t.split("=", 1) for t in (paste or "").split(";") if "=" in t)


def fut(p, f: float, o: float):
    """An index price as every page prints it in futures: from two decimals, at this ratio, on the nearest tick (a tie goes up)."""
    return None if p is None else math.floor((round(p, 2) * f + o) / TICK + 0.5) * TICK


class Compare:
    def __init__(self):
        self.n, self.bad, self.left = 0, [], []

    def same(self, where: str, got, want, tol: float = 0.0):
        if want is None and got is None:
            return
        self.n += 1
        ok = got == want if isinstance(want, str) or want is None or got is None else abs(float(got) - float(want)) <= tol + 1e-9
        if not ok:
            self.bad.append(f"{where}: {got} where the Cockpit has {want}")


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


def plan_side(c: Compare, m: str, r: dict, ledger: dict, pastes: dict, quant: dict | None, close: datetime | None) -> None:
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
    x = next((x for x in ledger.get("sessions") or [] if (x["session"], x["market"]) == (odds.get("session"), m)), None)
    if odds.get("status") == "ok" and x and x.get("plan"):
        c.same(f"{m} Quant plan's time", odds["asof"], x["plan"]["asof"])
        c.same(f"{m} Quant expected move", odds["em"], x["plan"]["em"])
        for lv in odds["levels"]:
            k = "AG" if lv["key"] == "Ab1" else lv["key"]                  # the definition's key; the page prints AG
            c.same(f"{m} Quant {k}", lv["price"], x["plan"][k.lower()], 0.005)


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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    base = ap.parse_args().url.rstrip("/")

    def get(path: str):
        with urllib.request.urlopen(base + path, timeout=30) as r:
            return json.load(r)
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
    for w in every["workers"]:
        m, r = w["market"], w.get("result")
        if not r or r["summary"].get("status") == "UNAVAILABLE":
            c.left.append(f"{m}: no calculation")
            continue
        try:
            quant = get(f"/api/quant?market={m}")
        except urllib.error.HTTPError:
            quant = None                                      # the hosted copy has no Quant
        for _ in range(4):                                    # the answers of one calculation: a newer one may come between two of them
            heat, hist, other = get(f"/api/heatmap?market={m}"), get(f"/api/bias-history?market={m}"), get(f"/api/levels?market={m}")
            if other["summary"]["asof"] == r["summary"]["asof"]:
                break
            w = next(x for x in get("/api/all")["workers"] if x["market"] == m)
            r = w["result"]
        now_side(c, m, r, other, heat, hist, at)
        try:
            watch = get(f"/api/level-watch?market={m}")
        except urllib.error.HTTPError:
            watch = None                                      # no Tradier here, or the app has just started
        heavy_side(c, m, r, watch)
        end = (hist.get("session") or {}).get("close")            # the session's own close, an early one included
        plan_side(c, m, r, ledger, pastes, quant, datetime.fromisoformat(end) if end else None)
        then_side(c, m, w, briefs, at)
    for x in c.left:
        print("  left out:", x)
    for x in c.bad:
        print("  DIFFERS:", x)
    print(f"{c.n} values on every page against the Cockpit's: " + ("ALL MATCH" if c.n and not c.bad else f"{len(c.bad)} DIFFER" if c.n else "NOTHING TO CHECK"))
    return 0 if c.n and not c.bad else 1


if __name__ == "__main__":
    sys.exit(main())
