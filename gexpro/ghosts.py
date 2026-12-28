"""The Cockpit's card "Today against the sessions before": the last finished sessions, each with its saved 1-minute futures bars
and the move its own 9:30 plan had priced. GET /api/ghosts?market=NQ, on this PC only: some plans are made from Tradier's data.

It only joins the two and hands them on. The page draws, counts and words them, with the same few functions for today as for the
sessions before (dashboard/js/ghosts.js); tools/verify_ghosts.py counts again from the files. The math: docs/METHODOLOGY.md.

A session's priced move is its plan's `em`, one standard deviation from the last close to this one, at the futures ratio frozen
with the plan (a plan before 28 Dec 2026 has none: the saved minutes' own). It was fixed before the open, so nothing here is known
earlier than it was. Which plan: the Alpha Ledger's order (live before rebuilt; Cboe, Tradier, the OCC estimate), but the first one
whose move covers the whole session (whole_session). Most of ES's Tradier plans to 24 Dec 2026 had priced only the hours left at
9:20 AM ET: another measure, never put beside these. The estimate's plans of 24 Dec 2026 are measured again (move). The regime is
the first plan's, the one the Alpha Ledger shows.

A session without such a plan, without its bars or with a hole in them is left out, and named with the reason."""
from __future__ import annotations

import math
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from gexsys import marketcal
from gexsys.quant.desk import whole_session
from trackrecord import reactions
from trackrecord.joined import NAMES, ORDER
from trackrecord.tradier_series import rebuilt

MOST = 20                       # sessions before that count
Plans = list[tuple[str, dict]]  # [(source, that record's session)], each with a plan


def in_order(plans: Plans) -> Plans:
    """The Alpha Ledger's order (trackrecord/joined.py choose): the first is the one it shows and grades."""
    return sorted(plans, key=lambda x: (rebuilt(x[1]), ORDER.index(x[0])))


def priced(plans: Plans) -> Optional[tuple[str, dict]]:
    """The first of them whose move is the whole session's; None without one."""
    return next(((src, s) for src, s in in_order(plans) if s["plan"].get("em") and s["plan"].get("ref") and whole_session(s["plan"])), None)


def move(src: str, plan: dict) -> float:
    """The move the plan had priced, in index points: its `em`. The OCC estimate's is one session at the last close's VIX1D, but its plans of 24 Dec
    2026 were frozen with the calendar hours since that close, 0.8 of it (gexsys/session_move.py). A saved plan is never rewritten, so theirs
    is worked out again here, from the volatility it saved."""
    session = plan["ref"] * (plan.get("em_iv") or 0) / math.sqrt(252)
    return session if src == "occ" and plan["em"] < .9 * session else plan["em"]


def join(d: date, plans: Plans, rec: Optional[dict]) -> dict:
    """One session: its unit in futures points and its bars, [[minute, high, low, close]], or `why` it cannot be compared."""
    n = int((marketcal.rth_close_dt(d) - marketcal.rth_open_dt(d)).total_seconds() // 60)
    out = {"session": d.isoformat(), "close_min": n, "early": n < 390, "roll": marketcal.roll_week(d)}
    got = priced(plans)
    if not got:
        return dict(out, why="no 9:30 plan was saved" if not plans else "its plan priced only a part of the session"
                    if any(s["plan"].get("em") for _, s in plans) else "its plan has no priced move")
    src, s = got
    rec = reactions.at_plan_ratio(reactions.corrected(rec), s["plan"])
    em, ratio = move(src, s["plan"]), (rec or s["plan"]).get("ratio")
    out.update(source=src, rebuilt=rebuilt(s), asof=s["plan"].get("asof"), regime=in_order(plans)[0][1]["plan"].get("regime"),
               em=em, ratio=ratio, unit=round(em * ratio, 4) if ratio else None)
    if ratio and em != s["plan"]["em"]:
        out["said"] = round(s["plan"]["em"] * ratio, 4)
    if not rec:
        return dict(out, why="its 1-minute bars were not saved")
    if not rec["bars"] or rec["bars"][0][0] != 0:
        return dict(out, why="no 1-minute bar at its open")
    gap = reactions.missing({**rec, "close_min": n})
    if gap > reactions.MISSING_OK:
        return dict(out, why=f"{gap} minutes in a row without a bar")
    # the futures' first trade: a minutes record keeps it as the index's print times the ratio (reactions.minutes_record)
    return dict(out, open=round(rec["index_open"] * rec["ratio"] * 4) / 4, bars=rec["bars"])


class Ghosts:
    name = "ghosts"

    def __init__(self, records: dict, clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.records, self.clock = records, clock          # {source: its record component}: the Alpha Ledger's own
        self._kept: dict = {}                              # (market, session) -> (its unit's source, the row): a finished session never changes

    def _minutes(self, d: date, market: str, first: str) -> Optional[dict]:
        """The session's saved bars, the unit's own record first: they all save the same futures, but two readings of one day can differ by a tick or
        more in an open or a close, so a recount takes the same file."""
        for src in sorted(self.records, key=lambda s: s != first):
            path = self.records[src]._minutes_path(d, market)
            if path.exists():
                return self.records[src]._read(path)
        return None

    def _session(self, d: date, market: str, plans: Plans) -> dict:
        src = (priced(plans) or ("",))[0]
        hit = self._kept.get((market, d))
        if hit and hit[0] == src:
            return hit[1]
        row = join(d, plans, self._minutes(d, market, src) if src else None)
        if "bars" in row:
            self._kept[(market, d)] = (src, row)
        return row

    def payload(self, market: str) -> dict:
        """{"sessions": the finished ones, newest first (one more than count: the newest may be the one looked at),
        "open": the newest session while its bars are not saved yet, "left_out": [{session, why}]}."""
        by: dict = {}
        for src, rec in self.records.items():
            for s in rec.sessions():
                if s["market"] == market and s.get("plan"):
                    by.setdefault(s["session"], []).append((src, s))
        now = self.clock()
        d = now.astimezone(marketcal.NY).date()
        if not marketcal.is_trading_day(d) or now < marketcal.rth_open_dt(d):
            d = marketcal.previous_trading_day(d)
        newest, first = d, min(by, default=None)
        out: dict = {"now": now.isoformat(), "market": market, "most": MOST, "names": {s: NAMES[s] for s in self.records},
                     "open": None, "sessions": [], "left_out": []}
        while first and d.isoformat() >= first and len(out["sessions"]) <= MOST:
            row = self._session(d, market, by.get(d.isoformat(), []))
            if "bars" in row:
                out["sessions"].append(row)
            elif d == newest:
                out["open"] = row
            else:
                out["left_out"].append({"session": row["session"], "why": row["why"]})
            d = marketcal.previous_trading_day(d)
        return out

    def routes(self) -> dict:
        def get(q):
            m = (q.get("market") or [""])[0].upper()
            return (200, self.payload(m)) if m in reactions.FUTURES else (404, {"error": "unknown market"})
        return {"/api/ghosts": get}

    def sources(self) -> list:
        return []                                          # its plans and bars are the records', which have their own rows

    def start(self) -> None: ...
    def stop(self) -> None: ...

    def build_static(self, data: Path, state: Path) -> dict:
        return {}                                          # the hosted card says that it is on this PC only
