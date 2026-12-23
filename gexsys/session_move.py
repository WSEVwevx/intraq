"""One expected move for the session, for NQ and ES alike: from the previous cash close to this session's close.

What it replaces (23 Dec 2026): before the open NQ's number covered close to close (its options' quotes stand still
overnight) while ES's ran from the present minute (SPXW trades overnight), and in the session both showed the NEXT
session's move: on 23 Dec NQ read 194 points, the half day after it, where the plan had 315.

The options priced this session's move at the last close, so that is where it is read: the last calculation saved in
the previous session (9:45 AM ET to 20 minutes after its close). In a session the engine's number is the forward
variance from today's close to the next, and after the close the variance from it to the next, so the last one is the
move this session was priced at. It is then held to this session's close. What is still left of today is another number:
the same-day options' (summary["expected_move"]). Without a saved calculation the engine's own number stays, and
`daily_def` says so."""
from __future__ import annotations

import json
import logging
import math
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Optional

from . import marketcal

log = logging.getLogger("gexsys.session_move")
DEF = "close_v1"
FROM, AFTER = time(9, 45), timedelta(minutes=20)
ONE_SESSION = ("forward variance", "variance to the next session", "one session at VIX1D")     # expected_moves' methods that price one session
_found: dict = {}                 # {(folder, close, chain): source}: read once per close


def _raw(s: dict) -> Optional[dict]:
    em = ((s.get("extras") or {}).get("expected_move")) or {}
    pts = em.get("daily_now", em.get("daily_points"))
    if s.get("status") == "UNAVAILABLE" or not pts or not math.isfinite(pts) or not str(em.get("daily_method") or "").startswith(ONE_SESSION):
        return None
    return {"points": pts, "iv": em.get("iv_now", em.get("daily_iv")), "asof": s["asof"]}


def source(folder: Path, close: datetime, chain: Optional[str]) -> Optional[dict]:
    """{"points", "iv", "asof"} of the last usable calculation of the session that ended at `close`, or None."""
    lo = datetime.combine(close.date(), FROM, marketcal.NY)
    for f in sorted((folder / close.astimezone(timezone.utc).strftime("%Y%m%d")).glob("*.json"), reverse=True):
        if f.name.endswith(".chain.json"):
            continue
        try:
            at = datetime.strptime(f.parent.name + f.name[:6], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
            if at > close + AFTER:
                continue
            if at < lo:
                break
            s = json.loads(f.read_text(encoding="utf-8"))
            got = _raw(s) if s.get("chain") == chain else None
        except (OSError, ValueError, KeyError):
            continue
        if got:
            return got
    return None


def apply(summary: dict, folder: Optional[Path], asof: datetime) -> None:
    """Hold the session's move on the summary's extras.expected_move (index points)."""
    em = (summary.get("extras") or {}).get("expected_move")
    if not em or not em.get("daily_points"):
        return
    now, close = em["daily_points"], marketcal.last_close(asof)
    em.update(daily_now=now, iv_now=em.get("daily_iv"), daily_def="now")
    if asof <= close + AFTER:
        got = _raw(summary)                                  # this calculation is the last of its session so far
    else:
        key = (str(folder), close.isoformat(), summary.get("chain"))
        got = _found.get(key) or (source(folder, close, summary.get("chain")) if folder else None)
        if got:
            _found[key] = got
    if not got:
        return
    pts = got["points"]
    nxt = close.astimezone(marketcal.NY).date() + timedelta(days=1)
    while not marketcal.is_trading_day(nxt):
        nxt += timedelta(days=1)
    rth = marketcal.session_state(asof) == "RTH"
    if not rth:                                             # overnight the reference moves; the window starts at the close
        em["anchor"] = (summary.get("forward") or {}).get("quoted_price") or em["anchor"]
        em.update(anchor_kind="last close", anchor_label="last close")
    for k in ("weekly_points", "monthly_points"):           # both hold one session's move: put the held one in
        if em.get(k):
            em[k] = math.sqrt(max(em[k] ** 2 - now ** 2, 0.0) + pts ** 2) if rth else max(em[k], pts)
    em.update(daily_points=pts, daily_iv=got["iv"], daily_def=DEF, daily_from=got["asof"], daily_iv_expiry=nxt.isoformat(),
              variance_from=close.isoformat(), daily_method="priced at the last close, close to close")
    if rth:
        em["spot_sigma"] = (summary["ref_price"] - em["anchor"]) / pts
