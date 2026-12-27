"""One expected move for the session, for NQ and ES alike: from the previous cash close to this session's close.

What it replaces (23 Dec 2026): before the open NQ's number covered close to close (its options' quotes stand still
overnight) while ES's ran from the present minute (SPXW trades overnight), and in the session both showed the NEXT
session's move: on 23 Dec NQ read 194 points, the half day after it, where the plan had 315.

The options priced this session's move at the last close, so that is where it is read: the median of the calculations
saved in the last 15 minutes of the previous session (none there: its last one after 9:45 AM ET). In the session the
engine's number is the forward variance from today's close to the next, so those are the move this session was priced at.
A median, because NQ's quotes widen around the close: on 21 Dec 2026 it read 264 at 3:59:54 PM ET and 290 at 4:00:14.
It is then held to this session's close. What is still left of today is another number: the same-day options'
(summary["expected_move"]). Without a saved calculation the engine's own number stays, and `daily_def` says so."""
from __future__ import annotations

import json
import logging
import math
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import Optional

from . import marketcal

log = logging.getLogger("gexsys.session_move")
DEF = "close_v1"
FORWARD = "forward variance between session expirations"     # gexsys/extras.py's words for it
FROM, LAST = time(9, 45), timedelta(minutes=15)
_found: dict = {}                 # {(folder, close, chain): source}: read once per close


def _next(close: datetime) -> date:
    d = close.astimezone(marketcal.NY).date() + timedelta(days=1)
    while not marketcal.is_trading_day(d):
        d += timedelta(days=1)
    return d


def _raw(s: dict, session: date) -> Optional[dict]:
    """The engine's own move in a saved calculation, when it is the one of `session`. As long as OCC + LSE leaves the same-day
    options out, its two nearest closes are one session further on: on 23 Dec 2026 it gave the holiday weekend's 416 points for
    the half day of the 24th, where Tradier had 197. A calculation that shows a held move has the engine's own beside it."""
    em = ((s.get("extras") or {}).get("expected_move")) or {}
    pts = em.get("daily_now", em.get("daily_points"))
    method, expiry = (em.get(k) for k in (("method_now", "expiry_now") if "method_now" in em else ("daily_method", "daily_iv_expiry")))
    if em.get("daily_def") == DEF and "method_now" not in em and s.get("chain") == "tradier":
        method, expiry = FORWARD, session.isoformat()       # saved on 23 and 24 Dec 2026 without them; Tradier's chain has both closes
    if s.get("status") == "UNAVAILABLE" or not pts or not math.isfinite(pts) or (method, expiry) != (FORWARD, session.isoformat()):
        return None
    return {"points": pts, "iv": em.get("iv_now", em.get("daily_iv")), "asof": s["asof"], "days": em.get("days") or []}


def _held_days(got: list) -> list:
    """Each coming session's own price (extras.priced_days), held like the move: by date, the median of the calculations."""
    by: dict = {}
    for x in got:
        for d in x["days"]:
            by.setdefault(d["date"], []).append(d["points"])
    return [{"date": k, "points": median(v) if (v := [p for p in by[k] if p]) else None} for k in sorted(by)]


def source(folder: Path, close: datetime, chain: Optional[str]) -> Optional[dict]:
    """{"points", "iv", "asof", "n"} of the session that ended at `close`, or None. asof: its newest calculation used."""
    lo, got = datetime.combine(close.date(), FROM, marketcal.NY), []
    for f in sorted((folder / close.astimezone(timezone.utc).strftime("%Y%m%d")).glob("*.json"), reverse=True):
        if f.name.endswith(".chain.json"):
            continue
        try:
            at = datetime.strptime(f.parent.name + f.name[:6], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
            if at >= close:
                continue
            if at < lo or (got and at < close - LAST):
                break
            s = json.loads(f.read_text(encoding="utf-8"))
            one = _raw(s, _next(close)) if s.get("chain") == chain else None
        except (OSError, ValueError, KeyError):
            continue
        if one:
            got.append(one)
            if at < close - LAST:
                break
    if not got:
        return None
    return {"points": median(x["points"] for x in got), "iv": median(x["iv"] for x in got), "asof": got[0]["asof"], "n": len(got),
            "days": _held_days(got)}


def apply(summary: dict, folder: Optional[Path], asof: datetime) -> None:
    """Hold the session's move on the summary's extras.expected_move (index points)."""
    em = (summary.get("extras") or {}).get("expected_move")
    if not em or not em.get("daily_points"):
        return
    now, close = em["daily_points"], marketcal.last_close(asof)
    em.update(daily_now=now, iv_now=em.get("daily_iv"), method_now=em.get("daily_method"), expiry_now=em.get("daily_iv_expiry"), daily_def="now")
    key = (str(folder), close.isoformat(), summary.get("chain"))
    got = _found.get(key) or (source(folder, close, summary.get("chain")) if folder else None)
    if got:
        _found[key] = got
    if not got:
        return
    pts, nxt = got["points"], _next(close)
    rth = marketcal.session_state(asof) == "RTH"
    if not rth:                                             # overnight the reference moves; the window starts at the close
        em["anchor"] = (summary.get("forward") or {}).get("quoted_price") or em["anchor"]
        em.update(anchor_kind="last close", anchor_label="last close")
    # The week's and the month's: the held session, then what the quotes hold after its close. Until 26 Dec 2026 they were taken
    # as quoted outside the session: ES's options trade all night, so its week shrank (66.8 points at the close of 22 Dec, 59.8 at
    # 9:20 AM ET) around a centre that stood still, and jumped back at the open
    for k in ("weekly_points", "monthly_points"):
        if em.get(k):
            em[k] = math.sqrt(max(em[k] ** 2 - now ** 2, 0.0) + pts ** 2)
    em.update(daily_points=pts, daily_iv=got["iv"], daily_def=DEF, daily_from=got["asof"], daily_n=got["n"], daily_iv_expiry=nxt.isoformat(),
              variance_from=close.isoformat(), daily_method="priced at the last close, close to close")
    if not rth and em.get("days"):                          # the coming days as priced at that close too; its first is this session
        em["days"] = [dict(d) for d in got.get("days") or em["days"]]
        em["days_from"] = got["asof"] if got.get("days") else em["days_from"]
        if em["days"][0]["date"] == nxt.isoformat():
            em["days"][0]["points"] = pts
    if rth:
        em["spot_sigma"] = (summary["ref_price"] - em["anchor"]) / pts
