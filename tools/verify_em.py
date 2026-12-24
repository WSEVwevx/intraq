#!/usr/bin/env python
"""The session's expected move, recounted from Tradier's raw answers with separate code (tools/verify_tradier.py's rows).

The app takes the median of the calculations of the previous session's last 15 minutes and holds it to this session's close
(gexsys/session_move.py). For each market this finds those calculations itself, takes the median, prices the middle one
from its raw chains, and checks that every pass saved since the close holds that number.

Tolerance: 0.1% of the move for the pass priced again (six sessions of 18 to 22 Dec 2026 matched to 0.01%); the median exact.

  python tools/verify_em.py [--market NQ|ES]"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gexsys import marketcal                                      # noqa: E402  the exchange calendar only
from tools import verify_tradier as vt                            # noqa: E402

TOL = 0.001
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


def check(base: Path, m: str, now: datetime) -> tuple[bool | None, str]:
    folder = base / "snapshots" / f"{m}-TRADIER"
    close = marketcal.last_close(now)
    held, since = [], passes(folder, close, now)
    for t, f in since:
        s = json.loads(f.read_text(encoding="utf-8"))
        em = (s.get("extras") or {}).get("expected_move") or {}
        if em.get("daily_def") == "close_v1":
            held.append((t, em["daily_points"], em["daily_from"]))
    if len({(p, a) for _, p, a in held}) > 1:
        return False, f"{m}: {len(held)} passes since the close hold different moves: {sorted({round(p, 2) for _, p, _ in held})}"
    src = []
    for t, f in passes(folder, close - timedelta(minutes=15), close - timedelta(seconds=1)):
        s = json.loads(f.read_text(encoding="utf-8"))
        em = (s.get("extras") or {}).get("expected_move") or {}
        if s.get("status") != "UNAVAILABLE" and s.get("chain") == "tradier" and em.get("daily_points"):
            src.append((em.get("daily_now", em["daily_points"]), s["asof"]))
    if not src or not since:
        return None, f"{m}: no Tradier pass saved in the last 15 minutes before {close.astimezone(NY):%a %H:%M} ET, or none since"
    if not held:                                                  # so it would have gone unseen on 28 Dec 2026
        return False, f"{m}: none of the {len(since)} passes since the close holds a move, though {len(src)} priced it"
    src.sort()
    mid = (src[(len(src) - 1) // 2], src[len(src) // 2])
    if abs((mid[0][0] + mid[1][0]) / 2 - held[-1][1]) > 1e-6:
        return False, f"{m}: held ±{held[-1][1]:.2f}, the median of the {len(src)} passes is ±{(mid[0][0] + mid[1][0]) / 2:.2f}"
    app, at = mid[1][0], datetime.fromisoformat(mid[1][1])
    raw = base / "tradier_raw" / vt.MARKETS[m][0] / f"{at.astimezone(NY):%Y%m%d}"
    got = vt.recount_forward(raw, m, at)
    mine = move(got["atm"], got["ref"], at, close)
    return abs(mine / app - 1) <= TOL, (f"{m}: {len(held)} passes hold ±{held[-1][1]:.2f} index points, the median of {len(src)}; the "
                                        f"{at.astimezone(NY):%a %H:%M} ET one ±{app:.2f}, recount ±{mine:.2f} ({app / mine - 1:+.2%})")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--market", default="both", choices=("NQ", "ES", "both"))
    ap.add_argument("--base", default=r"\\localhost\C$\Users\justf\AppData\Local\gexsys")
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
