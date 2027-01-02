"""The walls and the names C1 to Ab3, worked out again from a recount's own strikes by their written rules alone, never with gexsys/steady.py
or gexsys/levels.py: when a wall may move (studies/wall_hold/v2.json, v3.json) and when a name may (studies/name_hold/v1.json).

tools/verify_tradier.py makes the strikes from Tradier's raw answers and calls `held_ok` for each wall and `first_expiry` for the rest. Its
tolerances TOL_NET (a share of net gamma) and TOL_ZG (of the price) stand here, as both files hold to them.
"""
from __future__ import annotations

import math
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gexsys import marketcal  # noqa: E402

TOL_NET, TOL_ZG = 0.005, 0.0005
HOLD_STEP, HOLD_MARGIN = {"NDX": 10.0, "SPX": 5.0}, 0.05    # studies/wall_hold/v2.json and v3.json
HOLD_CROSS, HOLD_FAR, HOLD_LEAD, HOLD_BESIDE = 15, 0.0025, 5, 15      # v3: minutes, a share of the price, minutes, minutes (as v2)
NAME_TAU, NAME_PASS, NAME_LEAST, NAME_NEAR = 5.0, 0.15, 1e-4, 0.045   # studies/name_hold/v1.json
NAME_N, NAME_WINDOW = {"call": 7, "put": 7, "abs": 3}, 0.03           # C1 to C7, P1 to P7, Ab1 to Ab3: within 3% of price


def _p(x):
    return x.get("price") if isinstance(x, dict) else x


def per_strike(calls: dict, puts: dict) -> dict:
    return {k: calls.get(k, 0.0) + puts.get(k, 0.0) for k in {*calls, *puts}}


def by_side(calls: dict, puts: dict, s: float) -> tuple:
    """Each level's candidate strikes with their gamma (sign ignored), "every": those of a wall on both sides of price; and the largest call and put strike."""
    both = {k: abs(calls.get(k, 0.0)) + abs(puts.get(k, 0.0)) for k in {*calls, *puts}}
    every = {"call_wall": {k: abs(v) for k, v in calls.items()}, "put_wall": {k: abs(v) for k, v in puts.items()}, "abs_gamma": both}
    sides = {"call_wall": {k: v for k, v in every["call_wall"].items() if k >= s}, "put_wall": {k: v for k, v in every["put_wall"].items() if k <= s},
             "abs_gamma": both, "every": every}
    top = lambda d: max(d, key=d.get, default=None)
    return sides, top(sides["call_wall"]), top(sides["put_wall"])


def minutes_between(before: dict | None, app: dict) -> float | None:
    """Minutes from the pass saved before to this one; None without one, or when it is too old (two hours) or not older at all to hold anything."""
    try:
        m = (datetime.fromisoformat(app["asof"]) - datetime.fromisoformat(before["asof"])).total_seconds() / 60
    except (KeyError, TypeError, ValueError):
        return None
    return m if 0 <= m <= 120 else None


def allowed(app: dict, gap: float | None, key: str, level: dict, was: dict | None, sides: dict, ref: float) -> list:
    """What the written rule (studies/wall_hold/v2.json, v3.json) lets this wall show, worked out again: [(strike, what it waits for)]. Two
    answers where a strength is within TOL_NET of the margin, as net gamma may go either way there."""
    top, step, now, v3 = level["top"], HOLD_STEP[app["underlying"]] + 0.01, datetime.fromisoformat(app["asof"]), app["wall_hold"] != "wall_hold v2"
    g, every, k = sides[key], sides["every"][key], _p(was)
    gather = lambda d, at: math.fsum(v for j, v in d.items() if abs(j - at) < step)
    clocks = v3 and gap is not None and gap <= 15 and marketcal.session_state(now) == "RTH"

    def waits(what: str, limit: float, strike: float | None = None) -> tuple:
        before = (was or {}).get(what) or {}
        since = before["since"] if before and strike in (None, before.get("price")) else app["asof"]
        over = (now - datetime.fromisoformat(since)).total_seconds() >= 60 * limit
        return (top, {}) if over else (k, {what: {**({"price": top} if what != "crossed" else {}), "since": since}})
    if k is None or gap is None:
        return [(top, {})]
    if key != "abs_gamma" and k != ref and (k < ref) == (key == "call_wall"):                 # price is through it
        return [waits("crossed", HOLD_CROSS) if clocks and abs(ref - k) <= HOLD_FAR * k and gather(every, k) > 0 else (top, {})]
    if not gather(g, k) or top == k:
        return [(top, {})]
    if abs(top - k) < step:
        return [waits("beside", HOLD_BESIDE, top)]
    ahead = gather(g, top) / gather(g, k) - 1
    goes, stays = waits("lead", HOLD_LEAD) if clocks else (top, {}), (k, {})
    return [goes, stays] if abs(ahead - HOLD_MARGIN) <= 2 * TOL_NET else [goes if ahead > HOLD_MARGIN else stays]


def held_ok(app: dict, before: dict | None, key: str, level: dict, was: dict | None, sides: dict, ref: float) -> bool:
    """Is the level shown one the rule allows, given the pass saved before it, and does it say what it waits for?"""
    return (_p(level), {k: level[k] for k in ("beside", "lead", "crossed") if k in level}) in allowed(app, minutes_between(before, app), key, level, was, sides, ref)


def width_of(price: float) -> float:
    """The band width near a price: of the round widths, the one that cuts 7% of it into the nearest to 60 rows."""
    return min((1, 2, 2.5, 5, 10, 20, 25, 40, 50, 100, 200, 250, 500), key=lambda w: abs(0.07 * price / w - 60))


def seats(g: dict, width: float, rank) -> dict:
    """{strike: (strength, its strikes)}: the strikes by rank(strike), the first first; one within a width of a seat already taken sits down there."""
    out: dict = {}
    for k in sorted(g, key=lambda k: (-rank(k), k)):
        at = next((s for s in out if abs(s - k) < width), k)
        v, ks = out.get(at, (0.0, []))
        out[at] = (v + g[k], [*ks, k])
    return out


def pick_ok(said: list, g: dict, width: float, n: int) -> bool:
    """The plain pick of one side: two strikes, or two places, closer than TOL_NET of the largest may change places, and one weaker than that may be missing."""
    tol = TOL_NET * max(g.values(), default=0.0)

    def fits(mine: dict) -> bool:
        best = sorted((v for v, _ in mine.values()), reverse=True)[:n]
        return len(set(said)) == len(said) >= sum(b > tol for b in best) and len(said) <= n \
            and all(mine.get(k, (0.0,))[0] >= (best[i] if i < len(best) else 0.0) - tol for i, k in enumerate(said))
    # as the strikes stand, or with the strikes named a hair stronger: that alone would seat a strike between two others elsewhere (ES, 30 Dec 2026)
    return fits(seats(g, width, lambda k: g[k])) or fits(seats(g, width, lambda k: g[k] + tol * (k in said)))


def by_rule(g: dict, held: list, width: float) -> list:
    """studies/name_hold/v1.json worked out again: [(strike, share, its strikes)] in the order of the names."""
    found = seats(g, width, lambda k: g[k] * (1 + NAME_PASS if k in held else 1))
    line: list = []
    for k in [*(k for k in held if k in found), *sorted((k for k in found if k not in held), key=lambda k: -found[k][0])]:
        at = len(line)
        while at and found[k][0] > (1 + NAME_PASS) * found[line[at - 1]][0]:
            at -= 1
        line.insert(at, k)
    return [(k, *found[k]) for k in line]


def first_expiry(app: dict, mine: dict, before: dict | None) -> list:
    """[(name, ok, text)] for the first expiration: the plain pick of C1 to C7, P1 to P7, Ab1 to Ab3, the names as they are shown, its own flip and walls."""
    n, names, ref = app["extras"]["nearest"], app.get("names"), mine["ref"]
    calls, puts = mine["firsts"].get(n["expiration"][:10], ({}, {}))
    net, tot = per_strike(calls, puts), {k: abs(calls.get(k, 0.0)) + abs(puts.get(k, 0.0)) for k in {*calls, *puts}}
    near = lambda k: abs(k - ref) <= NAME_WINDOW * ref
    now = {"call": {k: v for k, v in net.items() if v > 0 and near(k)}, "put": {k: -v for k, v in net.items() if v < 0 and near(k)}, "abs": {k: v for k, v in tot.items() if near(k)}}
    pick = names["pick"] if names else {side: [x["price"] for x in v] for side, v in n["ranked"].items()}
    bad = [side for side in NAME_N if not pick_ok(pick[side], now[side], width_of(ref), NAME_N[side])]
    out = [("names, plain pick", not bad, f"{sum(map(len, pick.values()))} strikes of {n['expiration'][:10]}" + (f", not the recount's: {', '.join(bad)}" if bad else ""))]
    if names:
        gap, last = minutes_between(before, app), ((before or {}).get("extras") or {}).get("nearest") or {}
        was = (before or {}).get("names") if gap is not None and last.get("expiration") == n["expiration"] else None
        old, a = {x[0]: x[1:] for x in (was or {}).get("shares") or []}, math.exp(-gap / NAME_TAU) if was else 0.0
        all_net, all_tot = math.fsum(map(abs, net.values())), math.fsum(tot.values())
        want = {k: (a * old.get(k, (0, 0))[0] + (1 - a) * net.get(k, 0.0) / all_net, a * old.get(k, (0, 0))[1] + (1 - a) * tot.get(k, 0.0) / all_tot)
                for k in {*old, *net} if abs(k - ref) <= NAME_NEAR * ref}
        saved, tol = {x[0]: x[1:] for x in names["shares"]}, TOL_NET * max(max(abs(x), abs(y)) for x, y in want.values())
        miss = max(max(abs(p - q) for p, q in zip(saved.get(k, (0, 0)), want.get(k, (0, 0)))) - (0 if k in saved else NAME_LEAST) for k in {*saved, *want})
        ok = miss <= tol and names["width"] == (was or {}).get("width", width_of(ref))
        out.append(("names, averages", ok, f"{len(saved)} strikes, furthest off {max(miss, 0.0) / tol * TOL_NET:.2%} of the largest, " + (f"{gap:.1f} minutes on" if was else "from the start")))
        bad = []
        for side, i, sign, d in (("call", 0, 1, net), ("put", 0, -1, net), ("abs", 1, 1, tot)):
            held, got, j, fine, tol = [x["price"] for x in (last.get("ranked") or {}).get(side) or []] if was else [], n["ranked"][side], 0, True, TOL_NET * max(map(abs, d.values()))
            for k, share, ks in by_rule({k: sign * v[i] for k, v in saved.items() if sign * v[i] > 0 and near(k)}, held, names["width"]):
                if j == NAME_N[side] or not fine:
                    break
                v, here = sign * math.fsum(d.get(q, 0.0) for q in ks), j < len(got) and got[j]["price"] == k
                fine = v >= -tol and abs(got[j]["share"] - share) <= 1e-9 and abs(sign * got[j]["value"] - v) <= tol if here else v <= tol
                j += here
            bad += [] if fine and j == len(got) else [side]
        out.append(("names", not bad, f"C1 {_p((n['ranked']['call'] or [None])[0])} P1 {_p((n['ranked']['put'] or [None])[0])} Ab1 {_p((n['ranked']['abs'] or [None])[0])}"
                    + (f", not by the rule: {', '.join(bad)}" if bad else "")))
    a, b = _p(n.get("zero_gamma")), mine["flip"]
    out.append(("first expiry's flip", a is b is None or None not in (a, b) and abs(a - b) <= TOL_ZG * ref, f"app {a} recount {b}"))
    sides, cw, pw = by_side(calls, puts, ref)
    last = ((before or {}).get("extras") or {}).get("nearest") or {}
    for key, b in (("call_wall", cw), ("put_wall", pw)):
        x = n.get(key)
        if x is None or b is None:
            ok, top = x is None and b is None, None
        else:
            top = x.get("top", x["price"])
            ok = top in sides[key] and sides[key][top] >= sides[key][b] * (1 - TOL_NET)
            ok = ok and ("top" not in x or held_ok(app, before, key, x, last.get(key) if last.get("expiration") == n["expiration"] else None, sides, ref))
        out.append((f"first expiry's {key.replace('_', ' ')}", ok, f"app {_p(x)} (largest {top}) recount largest {b}"))
    return out
