#!/usr/bin/env python
"""The session's expected move, recounted from Tradier's raw answers with separate code (tools/verify_tradier.py's rows).

The app takes the median of the calculations of the previous session's last 15 minutes and holds it to this session's close
(gexsys/session_move.py). For each market this finds those calculations itself, takes the median, prices the middle one
from its raw chains, and checks that every pass saved since the close holds that number. The same for the price of each
coming session alone (extras.priced_days, from 25 Dec 2026): held by date at the median, the middle pass's own priced again.
And the week's and the month's move in the newest pass since that close: the held one, then what that pass's chains hold from
this session's close to the last expiry (from 26 Dec 2026, when they were found to shrink overnight on ES).

Tolerance: 0.1% of the move for a pass priced again (six sessions of 18 to 22 Dec 2026 matched to 0.01%), 0.5% for a coming
session, the difference of two such prices (fixed before the first run); the medians exact. A middle pass from before
verify_tradier's RULES_SINCE was made by earlier rules and is never rewritten, so it is held against its median only.

  python tools/verify_em.py [--market NQ|ES]"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import NormalDist, median

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gexsys import marketcal                                      # noqa: E402  the exchange calendar only
from tools import verify_tradier as vt                            # noqa: E402

TOL, DAY_TOL = 0.001, 0.005
NY = marketcal.NY


def passes(folder: Path, lo: datetime, hi: datetime) -> list:
    """[(time, file)] of the saved calculations from lo to hi, by file name."""
    out = []
    for d in {(lo + timedelta(days=i)).astimezone(timezone.utc).strftime("%Y%m%d") for i in range((hi - lo).days + 2)}:
        for f in (folder / d).glob("*_*.json"):
            if not f.name.endswith(".chain.json"):
                t = datetime.strptime(d + f.name[:6], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
                if lo <= t <= hi:
                    out.append((t, f))
    return sorted(out)


def move(atm: dict, ref: float, at: datetime, close: datetime) -> float:
    """One session's move from the variance left at each expiry: after the close, what is left to the next one; in the
    session, the next expiry's less today's, over the sessions between."""
    left: dict = {}
    for e in sorted(atm):
        left[e.astimezone(NY).date()] = atm[e]                    # the afternoon's expiry is the later one
    days = sorted(left)
    if at >= close:
        return ref * math.sqrt(left[next(d for d in days if d > close.date())])
    n = sum(marketcal.is_trading_day(days[0] + timedelta(days=i)) for i in range(1, (days[1] - days[0]).days + 1))
    return ref * math.sqrt((left[days[1]] - left[days[0]]) / n)


def coming(raw: Path, m: str, at: datetime, ref: float) -> dict:
    """{date: points} of each session after the first expiry's day, alone, from the saved chains: what the straddles of its
    last expiry hold more than those of the day before, at the recounted reference price."""
    index, roots, _ = vt.MARKETS[m]
    left: dict = {}
    for (sym, day), name in vt.pass_files(raw, at)[1].items():
        if sym != index or name is None:
            continue
        mids: dict = {}
        for o in (json.loads(vt.body(raw, name)).get("options") or {}).get("option") or []:
            if (o.get("root_symbol") or sym) in roots and (o.get("bid") or 0) > 0 and (o.get("ask") or 0) >= o["bid"]:
                end = marketcal.option_expiry_time(date.fromisoformat(day), o.get("root_symbol") or sym)
                mids.setdefault(end, {}).setdefault(float(o["strike"]), {})[o["option_type"]] = (o["bid"] + o["ask"]) / 2
        if mids and max(mids) > at:                               # the afternoon's expiry, not the monthly morning one
            left[date.fromisoformat(day)] = held_variance(mids[max(mids)], math.exp(-vt.rate() * (max(mids) - at).total_seconds() / (365 * 86400)))
    out, days = {}, sorted(left)
    for a, b in zip(days, days[1:]):
        if len(out) == 8 or left[a] is None or left[b] is None or sum(marketcal.is_trading_day(a + timedelta(days=i)) for i in range(1, (b - a).days + 1)) != 1:
            break
        out[b.isoformat()] = ref * math.sqrt(left[b] - left[a]) if left[b] > left[a] else None
    return out


def spans(atm: dict, ref: float, em: dict) -> dict:
    """{"weekly": points, "monthly": points}: the held session's move, then the variance left between this session's close and the
    period's last expiry, on the price the range is centred on (ref). A date without quotes at the money gives none."""
    left = {e.astimezone(NY).date().isoformat(): atm[e] for e in sorted(atm)}
    return {k: math.sqrt(em["daily_points"] ** 2 + ref ** 2 * max(left[last] - left[em["session"]], 0.0))
            for k in ("weekly", "monthly") if (last := em.get(f"{k}_expiry")) in left and em.get("session") in left and em.get(f"{k}_points")}


def held_variance(mids: dict, df: float) -> float | None:
    """The total variance at the money: Newton's method on the straddles of the 9 strikes nearest the forward, the mean of
    the middle ones (without the lowest and highest quarter)."""
    two = [(abs(x["call"] - x["put"]), k, x["call"], x["put"]) for k, x in mids.items() if len(x) == 2]
    if not two:
        return None
    fwd = median(k + (c - p) / df for _, k, c, p in sorted(two)[:15])
    got, n = [], NormalDist()
    for _, k, c, p in sorted(two, key=lambda x: abs(x[1] - fwd))[:9]:
        price, v = (c + p) / df, (c + p) / df / fwd * math.sqrt(math.pi / 2)
        for _ in range(60):
            d1 = math.log(fwd / k) / v + v / 2
            worth = fwd * (2 * n.cdf(d1) - 1) - k * (2 * n.cdf(d1 - v) - 1)
            v = max(v + (price - worth) / (2 * fwd * n.pdf(d1) + 1e-12), v / 4)
        got.append(v)
    got.sort()
    while len(got) > 4 and len(got) > 9 - 2 * (9 // 4):
        got = got[1:-1]
    return (sum(got) / len(got)) ** 2


def check_days(src: list, held: list, own: list, mine: dict, session: tuple | None = None) -> tuple[bool | None, str]:
    """src: the days of each pass that priced the close; held: those shown since; own: the middle pass's; mine: its recount.
    session: (date, held move) of the session after that close. The first coming day is that session, and shows its held move (one
    session, one number), which two medians of the same passes need not hit to the last digit: a tenth of a percent apart on 28 Dec 2026."""
    if not own:
        return None, "the coming sessions' prices were not saved yet"
    by: dict = {}
    for d in (d for days in src for d in days if d["points"]):
        by.setdefault(d["date"], []).append(d["points"])
    want, have = {k: median(v) for k, v in by.items()}, {d["date"]: d["points"] for d in held if d["points"]}
    if session and session[0] in want:
        if abs(want[session[0]] / session[1] - 1) > DAY_TOL:
            return False, f"the {session[0]} session alone is priced at {want[session[0]]:.2f}, its held move is {session[1]:.2f}"
        want[session[0]] = session[1]
    if have and (set(have) != set(want) or any(abs(have[k] - want[k]) > 1e-6 for k in want)):
        return False, f"the coming sessions held {have} are not the medians {want}"
    app = {d["date"]: d["points"] for d in own}
    if list(app) != list(mine) or any((app[k] is None) != (mine[k] is None) for k in app):
        return False, f"coming sessions {app}, recount {mine}"
    off = max((abs(mine[k] / app[k] - 1) for k in app if app[k]), default=0.0)
    return off <= DAY_TOL, f"{len(app)} coming sessions, {off:.2%} off at most"


def check(base: Path, m: str, now: datetime) -> tuple[bool | None, str]:
    folder = base / "snapshots" / f"{m}-TRADIER"
    close = marketcal.last_close(now)
    held, newest, since = [], None, passes(folder, close, now)
    for t, f in since:
        s = json.loads(f.read_text(encoding="utf-8"))
        em = (s.get("extras") or {}).get("expected_move") or {}
        if em.get("daily_def") == "close_v1":
            held.append((t, em["daily_points"], em["daily_from"], (em.get("days") or []) if em.get("days_from") == em["daily_from"] else []))
            if s.get("chain") == "tradier" and s.get("capture") != "cloud" and s.get("status") != "UNAVAILABLE":      # its raw answers are on this PC
                newest = (datetime.fromisoformat(s["asof"]), s)
    if len({(p, a) for _, p, a, _ in held}) > 1:
        return False, f"{m}: {len(held)} passes since the close hold different moves: {sorted({round(p, 2) for _, p, _, _ in held})}"
    src = []
    for t, f in passes(folder, close - timedelta(minutes=15), close - timedelta(seconds=1)):
        s = json.loads(f.read_text(encoding="utf-8"))
        em = (s.get("extras") or {}).get("expected_move") or {}
        if s.get("status") != "UNAVAILABLE" and s.get("chain") == "tradier" and em.get("daily_points"):
            src.append((em.get("daily_now", em["daily_points"]), s["asof"], em.get("days") or []))
    if not src or not since:
        return None, f"{m}: no Tradier pass saved in the last 15 minutes before {close.astimezone(NY):%a %H:%M} ET, or none since"
    if not held:                                                  # so it would have gone unseen on 28 Dec 2026
        return False, f"{m}: none of the {len(since)} passes since the close holds a move, though {len(src)} priced it"
    src.sort(key=lambda x: x[:2])
    mid = (src[(len(src) - 1) // 2], src[len(src) // 2])
    if abs((mid[0][0] + mid[1][0]) / 2 - held[-1][1]) > 1e-6:
        return False, f"{m}: held ±{held[-1][1]:.2f}, the median of the {len(src)} passes is ±{(mid[0][0] + mid[1][0]) / 2:.2f}"
    app, at = mid[1][0], datetime.fromisoformat(mid[1][1])
    raw = base / "tradier_raw" / vt.MARKETS[m][0]
    ok2, longer = check_spans(raw, m, *newest) if newest else (None, "")
    raw = raw / f"{at.astimezone(NY):%Y%m%d}"
    got = vt.recount_forward(raw, m, at)
    mine = move(got["atm"], got["ref"], at, close)
    after = next(d for i in range(1, 9) if marketcal.is_trading_day(d := close.astimezone(NY).date() + timedelta(days=i)))
    ok, days = check_days([d for _, _, d in src], held[-1][3], mid[1][2], coming(raw, m, at, got["ref"]) if mid[1][2] else {}, (after.isoformat(), held[-1][1]))
    old = at < vt.RULES_SINCE
    every = {None if old else abs(mine / app - 1) <= TOL, ok, ok2}
    return False if False in every else True if True in every else None, (
        f"{m}: {len(held)} passes hold ±{held[-1][1]:.2f} index points, the median of {len(src)}; the "
        f"{at.astimezone(NY):%a %H:%M} ET one ±{app:.2f}, " + (f"made by the rules before {vt.RULES_SINCE.astimezone(NY):%d %b %Y %H:%M} ET, not priced again"
        if old else f"recount ±{mine:.2f} ({app / mine - 1:+.2%})") + f"; {days}{longer}")


def check_spans(raw: Path, m: str, at: datetime, s: dict) -> tuple[bool | None, str]:
    """The newest pass's week and month, priced again from its own chains. s: that pass, for its futures price at night."""
    em = s["extras"]["expected_move"]
    try:
        got = vt.recount_forward(raw / f"{at.astimezone(NY):%Y%m%d}", m, at, s)
    except (LookupError, OSError) as e:
        return None, f"; week and month not counted: {e}"
    mine = spans(got["atm"], got["ref" if marketcal.session_state(at) == "RTH" else "index"], em)
    off = {k: em[f"{k}_points"] / v - 1 for k, v in mine.items()}
    return (all(abs(x) <= TOL for x in off.values()) if off else None), "".join(
        f"; {k} of {at.astimezone(NY):%a %H:%M} ET ±{em[f'{k}_points']:.2f}, recount ±{mine[k]:.2f} ({x:+.2%})" for k, x in off.items())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--market", default="both", choices=("NQ", "ES", "both"))
    ap.add_argument("--base", default=rf"\\localhost\C$\Users\{Path.home().name}\AppData\Local\gexsys")
    a = ap.parse_args(argv)
    got = []
    for m in ("NQ", "ES") if a.market == "both" else (a.market,):
        try:
            ok, text = check(Path(a.base), m, datetime.now(timezone.utc))
        except (LookupError, OSError, ValueError, KeyError, StopIteration) as e:
            ok, text = False, f"{m}: {type(e).__name__}: {e}"
        got.append(ok)
        print({True: "OK  ", False: "FAIL", None: "SKIP"}[ok], text)
    print("MISMATCH" if False in got else "ALL MATCH" if True in got else "NOTHING TO CHECK")
    return 1 if False in got else 0


if __name__ == "__main__":
    sys.exit(main())
