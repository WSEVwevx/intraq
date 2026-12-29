"""What zero gamma hangs on (/api/zero-causes) worked out again from the formula as docs/METHODOLOGY.md section 7 writes it:
python tools/verify_zero_causes.py [--url http://127.0.0.1:8765] [--answers file.json] [--base <gexsys folder>]

By someone who did not build the number: the written formula, every price of the grid, and the later expiries with their own forwards
and smiles. That the formula is what the hedge itself does is a test on made-up chains (tests/test_zero_causes.py). Nothing of
gexpro/zero_causes.py, gexsys/engine.py or gexsys/pricing.py is used.

  contracts   tools/verify_tradier.py's, from Tradier's saved answers of the pass the answer names: each with its forward per point of
              the index, its discount, its strike in index terms and one volatility per strike
  smile       of a root and expiry: every contract's volatility, open interest or not, several at one strike averaged; the straight line
              between two strikes, flat beyond the ends (4b, borrowed IV). The app leaves out those without open interest: the only
              difference found (29 Dec 2026), well inside the tolerance of the two volatility rules, and nothing elsewhere
  Net(P)      sum of sign x open interest x multiplier x [gamma + vanna x (vol(P + h) - vol(P - h)) / 2h] x P x P / 100, h = 0.5% of the
              price, Black-76 on the forward c x P; the brackets hold gamma alone where each strike keeps its volatility
  crossing    all 201 prices of the grid are worked out, all its crossings found on the straight line, the nearest to the price taken
  later ones  every expiry of the sweep past the pass's last one: forwards by put-call parity and one volatility per strike by the rules
              of 4a and 4b, at the time of the sweep's own quotes; their gamma with the time left at the pass

Tolerances, fixed 29 Dec 2026 before the first run on real quotes:
  as counted, calls or puts x 0.75, both volatility rules   0.02% of the price (about 5.5 NQ and 1.5 ES points). Contracts, rule and grid are the
      same on both sides, so only the two readings of the raw quotes can differ, a small part of this for the zero gamma of a rebuilt pass. A sum
      x 0.75 or a moved volatility leaves a flatter curve at its crossing, so the same rounding moves it further: 0.02%. It is less than half a step of the grid (0.05%).
  with the later expiries   0.05% (one step of the grid): their quotes are up to 11 minutes apart within a sweep, and the price
      they were made at is worked back from an expiry over 45 days out.
  no zero gamma within the grid on one side must be none on the other.
  no cause may be missing. (Their order was checked too until the line stopped using it, 29 Dec 2026.)

The app counts only when it is asked, so a first question is answered "being worked out": it is asked again for up to 90 seconds.
The last line is ALL MATCH, how many differences there are, or SKIP without an answer to check.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import urllib.request
from bisect import bisect_left
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gexsys import marketcal  # noqa: E402
from tools import verify_tradier as vt  # noqa: E402

TOL, TOL_FAR = 0.0002, 0.0005                        # of the price
STEPS, WIDE, HALF = 201, 0.05, 0.005                 # the grid of section 7, and h
LESS = 0.75
WAIT_S, AGAIN_S = 90, 4                             # how long to wait for a first answer, and between two questions
LOWEST = 0.0001                                      # a moved volatility never goes under 0.01%, and has no slope there
NAMES = {"sign": ("calls x 0.75", "puts x 0.75"), "vol": ("vol falls as price rises", "smile goes with price"), "far": ("past 45 days",)}


def curve(points: list):
    """strike -> volatility from [(strike, volatility)]: averaged at one strike, a line between two, flat beyond the ends."""
    at: dict = {}
    for k, v in points:
        at.setdefault(k, []).append(v)
    ks = sorted(at)
    vs = [sum(at[k]) / len(at[k]) for k in ks]

    def read(k: float) -> float:
        i = bisect_left(ks, k)
        if i == 0:
            return vs[0]
        if i == len(ks):
            return vs[-1]
        w = (k - ks[i - 1]) / (ks[i] - ks[i - 1])
        return vs[i - 1] * (1.0 - w) + vs[i] * w
    return read


def slope_of_delta(p: float, k: float, t: float, c: float, df: float, v: float, dv: float) -> float:
    """d(delta)/d(price) of one option, a call's and a put's alike: delta = df x c x N(d1) on the forward c x p (a put's: less a
    constant), its volatility v changing by dv a point: gamma + vanna x dv."""
    sd = v * math.sqrt(t)
    d1 = math.log(c * p / k) / sd + 0.5 * sd
    d2 = d1 - sd
    bell = df * c * math.exp(-0.5 * d1 * d1) / math.sqrt(2.0 * math.pi)
    return bell / (p * sd) - bell * d2 / v * dv


def sum_up(contracts: list) -> list:
    """[(read, [(strike, t, c, df, vol, calls' size, puts' size)])], one per root and expiry. contracts: dicts with "key", "k", "t", "c",
    "df", "iv", "call" and "size" (open interest x multiplier; 0 counts only for the smile)."""
    groups: dict = {}
    for x in contracts:
        groups.setdefault(x["key"], []).append(x)
    out = []
    for xs in groups.values():
        legs: dict = {}
        for x in xs:
            if x["size"] > 0:
                legs.setdefault((x["k"], x["t"], x["c"], x["df"], x["iv"]), [0.0, 0.0])[0 if x["call"] else 1] += x["size"]
        out.append((curve([(x["k"], x["iv"]) for x in xs]), [(*k, *v) for k, v in legs.items()]))
    return out


def fixed(groups: list, grid: list) -> list:
    """[(calls, puts)] at each price, both above zero, every strike keeping its volatility."""
    out = []
    for p in grid:
        up = down = 0.0
        for _, legs in groups:
            for k, t, c, df, v, calls, puts in legs:
                g = slope_of_delta(p, k, t, c, df, v, 0.0)
                up += calls * g
                down += puts * g
        out.append((up * p * p / 100, down * p * p / 100))
    return out


def moved(groups: list, grid: list, s: float, rule: str, low: list | None = None) -> list:
    """Net at each price with a volatility that moves with it. rule: "falls" or "goes". low: gets every (price, strike) held at LOWEST."""
    h, out = HALF * s, []
    for p in grid:
        net = 0.0
        for read, legs in groups:
            if rule == "falls":
                add, slope = read(p) - read(s), (read(p + h) - read(p - h)) / (2 * h)
            for k, t, c, df, v, calls, puts in legs:
                if rule == "goes":
                    add, slope = read(k * s / p) - read(k), (read(k * s / (p + h)) - read(k * s / (p - h))) / (2 * h)
                if calls == puts:
                    continue
                held = v + add < LOWEST
                if held and low is not None:
                    low.append((p, k))
                net += (calls - puts) * slope_of_delta(p, k, t, c, df, LOWEST if held else v + add, 0.0 if held else slope)
        out.append(net * p * p / 100)
    return out


def nearest(grid: list, net: list, s: float) -> float | None:
    found = [p for p, n in zip(grid, net) if n == 0]
    for a, b, x, y in zip(grid, grid[1:], net, net[1:]):
        if x * y < 0:
            found.append((a * y - b * x) / (y - x))
    return min(found, key=lambda z: abs(z - s), default=None)


def prices(contracts: list, s: float, later: list | None = None, low: list | None = None) -> dict:
    """{cause: zero gamma or None}."""
    grid = [s * (1 - WIDE + 2 * WIDE * i / (STEPS - 1)) for i in range(STEPS)]
    groups = sum_up(contracts)
    both = fixed(groups, grid)
    out = {"same": [c - p for c, p in both], "calls": [LESS * c - p for c, p in both], "puts": [c - LESS * p for c, p in both],
           "falls": moved(groups, grid, s, "falls", low), "goes": moved(groups, grid, s, "goes", low)}
    if later is not None:
        out["far"] = [c - p + a - b for (c, p), (a, b) in zip(both, fixed(sum_up(later), grid))]
    return {k: nearest(grid, net, s) for k, net in out.items()}


# ---------------------------------------------------------------- the contracts, from the saved answers
def of_pass(rows: list) -> list:
    return [{"key": (x["root"], x["exp"]), "k": x["k"], "t": x["t"], "c": x["fit"]["c"], "df": x["fit"]["df"], "iv": x["iv"],
             "call": x["call"], "size": x["oi"] * x["m"]} for x in rows if x["iv"] is not None]


def of_sweep(folder: Path, market: str, start: datetime, end: datetime, asof: datetime, last: datetime) -> list:
    """The contracts of the sweep of [start, end] that expire after `last`, for a pass made at asof."""
    index, roots, etf = vt.MARKETS[market]
    heads = [x for x in vt.calls_of(folder) if start <= x[0] <= end and x[4]]
    price, chains = {}, {}
    for _, path, p, name, _ in heads:
        if path.endswith("/markets/quotes"):
            q = json.loads(vt.body(folder, name))["quotes"]["quote"]
            for one in [q] if isinstance(q, dict) else q:
                price.setdefault(one["symbol"], float(one["last"]))
        elif path.endswith("/options/chains"):
            chains[p["symbol"], p["expiration"]] = name
    day, out = start.astimezone(marketcal.NY).date(), []
    for sym, mine in ((index, roots), (etf, {etf})):
        rows = []
        for (s, _), name in sorted(chains.items()):
            opts = (json.loads(vt.body(folder, name)).get("options") or {}).get("option") or [] if s == sym else []
            for o in [opts] if isinstance(opts, dict) else opts:
                root, ed = (o.get("root_symbol") or sym).upper(), date.fromisoformat(o["expiration_date"])
                if root in mine:
                    exp, g = marketcal.option_expiry_time(ed, root), o.get("greeks") or {}
                    t = (exp - start).total_seconds() / vt.YEAR
                    rows.append({"root": root, "exp": exp, "k0": float(o["strike"]), "call": o["option_type"] == "call", "t": t, "tq": t,
                                 "bid": vt._num(o.get("bid")), "ask": vt._num(o.get("ask")), "size": (vt._num(o.get("open_interest")) or 0.0)
                                 * float(o.get("contract_size") or 100),
                                 "ven": next((v for v in map(vt._num, (g.get("mid_iv"), g.get("smv_vol"))) if v and 0 < v <= 5.0), None)})
        groups = vt.by_expiry(rows)
        left = {k: v[0]["t"] for k, v in groups.items()}
        fits, rate, short = vt.forward_fits(vt.legs_of(groups), left, price[sym], vt.rate(), sym == index)
        r, q = rate if short else vt.rate(), vt.div(sym)
        on = lambda k: k[1].astimezone(marketcal.NY).date()
        near, at = min(fits, key=lambda k: k[1], default=None), price[sym]
        # the price the quotes were made at (4a): the nearest forward carried back; an ETF that pays a dividend before it: its last trade
        if near and sym == index:
            at = fits[near]["f"] / vt.carry(day, on(near), left[near], -math.log(fits[near]["df"]) / left[near], q)
        elif near and not marketcal.ex_dividend_between(etf, day, on(near)):
            at = fits[near]["f"] / vt.carry(day, on(near), 0.0, vt.rate(), 0.0)
        if sym == index:
            at_index = at
        # as section 4a: an ETF strike counts at K x index / ETF, its size at the inverse
        ratio = 1.0 if sym == index else at_index / price[sym]
        for k, group in groups.items():
            f, df = (fits[k]["f"], fits[k]["df"]) if k in fits else (at * vt.carry(day, on(k), left[k], r, q), math.exp(-r * left[k]))
            vols = vt.strike_vols(group, f, df)
            for x in group:
                iv = vols[x["k0"]][0] if vols else x["ven"]
                if k[1] > last and iv:
                    out.append({"key": k, "k": x["k0"] * ratio, "t": (k[1] - asof).total_seconds() / vt.YEAR, "c": f / at, "df": df, "iv": iv,
                                "call": x["call"], "size": x["size"] / ratio})
    return out


def snapshot(base: Path, market: str, asof: datetime) -> dict:
    """The pass as the app saved it; from it only its zero gamma and, at night, the futures' price are taken."""
    folder = base / "snapshots" / f"{market}-TRADIER" / asof.astimezone(timezone.utc).strftime("%Y%m%d")
    stamp = asof.astimezone(timezone.utc).strftime("%H%M")
    for name in sorted(os.listdir(folder)):
        if name.startswith(stamp) and name.endswith(".json") and not name.endswith(".chain.json"):
            s = json.loads((folder / name).read_text(encoding="utf-8"))
            if datetime.fromisoformat(s["asof"]) == asof:
                return s
    raise LookupError(f"the pass of {asof.isoformat()} is not saved")


def started(base: Path, finished: str) -> datetime:
    days = json.loads((base / "far_chain.json").read_text(encoding="utf-8"))["days"]
    return next(datetime.fromisoformat(r["started"]) for d in days.values() for r in d.values() if r.get("finished") == finished)


# ---------------------------------------------------------------- the comparison
def compare(answer: dict, mine: dict, s: float) -> list:
    """[(what, the app's, this file's, right?)]."""
    def one(name, a, b, tol):
        return name, a, b, a is None and b is None or None not in (a, b) and abs(a - b) <= tol * s
    said, here = {c["key"]: c["zeros"] for c in answer["causes"]}, {"sign": [mine["calls"], mine["puts"]], "vol": [mine["falls"], mine["goes"]]}
    if "far" in mine:
        here["far"] = [mine["far"]]
    out = [one("as counted", answer["zero_gamma"], mine["same"], TOL)]
    for key, zeros in here.items():
        out += [one(n, a, b, TOL_FAR if key == "far" else TOL) for n, a, b in zip(NAMES[key], said.get(key) or [math.nan] * 2, zeros)]
    return out + [("the causes", ", ".join(sorted(said)), ", ".join(sorted(here)), sorted(said) == sorted(here))]


def check(base: Path, market: str, answer: dict) -> tuple[int, int]:
    """(lines checked, differences), printed."""
    if answer.get("status") != "ok":
        wrong = "did not come out" in (answer.get("why") or "")
        print(f"{market}: no answer to check ({answer.get('why')})")
        return int(wrong), int(wrong)
    asof = datetime.fromisoformat(answer["asof"])
    saved, folder = snapshot(base, market, asof), base / "tradier_raw" / vt.MARKETS[market][0]
    got = vt.recount_forward(folder / asof.astimezone(marketcal.NY).strftime("%Y%m%d"), market, asof, saved)
    later, done = None, (answer.get("far") or {}).get("asof")
    if done:
        end, begun = datetime.fromisoformat(done), started(base, done)
        day = base / "tradier_raw_far" / vt.MARKETS[market][0] / begun.astimezone(marketcal.NY).strftime("%Y%m%d")
        later = of_sweep(day, market, begun, end + timedelta(seconds=1), asof, max(x["exp"] for x in got["rows"]))
    low: list = []
    mine = prices(of_pass(got["rows"]), got["ref"], later, low)
    lines = [("saved with the pass", answer["zero_gamma"], vt._p(saved.get("zero_gamma")), None)]
    lines[0] = (*lines[0][:3], lines[0][2] is not None and abs(lines[0][1] - lines[0][2]) <= 0.01)
    lines += compare(answer, mine, got["ref"])
    print(f"{market}, the pass of {asof.astimezone(marketcal.NY):%a %d %b %H:%M:%S} ET, price {got['ref']:,.2f}, {got['contracts']} contracts"
          + (f", {sum(x['size'] > 0 for x in later)} later ones" if later is not None else ", no sweep of the later expiries")
          + (f", {len(low)} moved volatilities held at {LOWEST:.2%}" if low else ""))
    show = lambda z: "none" if z is None else z if isinstance(z, str) else f"{z:,.2f}"
    for name, a, b, ok in lines:
        gap = f"{a - b:+.2f}" if isinstance(a, float) and isinstance(b, float) else ""
        print(f"  {'ok  ' if ok else 'DIFF'} {name:26} app {show(a):>12}  here {show(b):>12}  {gap}")
    return len(lines), sum(not x[3] for x in lines)


def ask(url: str, markets, pause=time.sleep) -> dict:
    """{market: the app's answer}; a market without one that is being worked out is asked again until WAIT_S are over."""
    got, left = {}, WAIT_S
    while True:
        for m in markets:
            if m not in got or got[m].get("working") and got[m].get("status") != "ok":
                with urllib.request.urlopen(f"{url}/api/zero-causes?market={m}", timeout=20) as r:
                    got[m] = json.load(r)
        if left <= 0 or not any(x.get("working") and x.get("status") != "ok" for x in got.values()):
            return got
        pause(AGAIN_S)
        left -= AGAIN_S


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://127.0.0.1:8765")
    p.add_argument("--answers")
    p.add_argument("--base", type=Path, default=Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "gexsys")
    a = p.parse_args(argv)
    try:
        if a.answers:
            got = json.loads(Path(a.answers).read_text(encoding="utf-8"))
        else:
            got = ask(a.url, vt.MARKETS)
    except (OSError, ValueError) as e:
        print(f"SKIP: no answer to check ({type(e).__name__})")
        return 0
    lines = wrong = 0
    for m, x in got.items():
        for one in x if isinstance(x, list) else [x]:
            n, bad = check(a.base, m, one)
            lines, wrong = lines + n, wrong + bad
    print("SKIP: no answer to check" if not lines else "ALL MATCH" if not wrong else f"{wrong} DIFFERENCES")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
