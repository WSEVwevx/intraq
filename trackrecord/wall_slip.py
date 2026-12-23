"""Walls held with a small slip allowed (studies/wall_slip/v1.json; the owner, 22 Dec 2026: "a small slip is fine").

A second reading of the graded files, never a regrade: the closing rule (score.py) asks where the session closed, this one
how far price went through the wall at its worst. Touched is the closing rule's own touch. Held: no more than SLIP of the
plan's expected move past the wall, over the whole cash session.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Optional

from .score import TOUCH, rate

SLIP = 0.05
DEFINITION = Path(__file__).resolve().parents[1] / "studies" / "wall_slip" / "v1.json"
EPS = 1e-9                                      # float dust at the exact 5%, never a point of price


def definition() -> dict:
    raw = DEFINITION.read_bytes().replace(b"\r\n", b"\n")          # the same hash on every checkout
    d = json.loads(raw)
    return {"name": f"{d['study']} v{d['version']}", "sha256": hashlib.sha256(raw).hexdigest(), "slip_em": SLIP}


def through(plan: dict, outcome: dict, key: str) -> Optional[float]:
    """How far the session went past the call wall ("cw") or put wall ("pw"), in expected moves: 0 when it stopped short of
    it, None when the wall was not touched (or was already behind the price the plan was made at)."""
    w = outcome.get(key)
    if not w or not w.get("touched"):
        return None
    past = outcome["high"] - w["level"] if key == "cw" else w["level"] - outcome["low"]
    return max(0.0, past) / plan["em"]


def held(x: float) -> bool:
    return x <= SLIP + EPS


def level_table(rows: list[dict], step: float, top: float) -> dict:
    """Plain price levels under the same rule: at each distance above and below the previous close, how many days
    touched the level, and on how many of those the day's extreme went at most SLIP past it (rows: backtest.days)."""
    out = {"above": [], "below": []}
    for i in range(1, round(top / step) + 1):
        d = i * step
        for side, far in (("above", [r["high_em"] for r in rows]), ("below", [-r["low_em"] for r in rows])):
            hit = [x for x in far if x >= d - TOUCH]
            out[side].append({"d": d, "touched": len(hit), "held": sum(held(x - d) for x in hit)})
    return out


def summarize(graded: list[dict], markets: dict) -> dict:
    """Held of touched over graded sessions, and what plain levels at the same distances score (markets: the backtest's)."""
    flags, base, days = [], [], {}
    for s in graded:
        p, o = s.get("plan"), s.get("outcome")
        if not p or not o:
            continue
        b = markets.get(s["market"]) or {}
        for key, side in (("cw", "above"), ("pw", "below")):
            x = through(p, o, key)
            if x is None:
                continue
            flags.append(held(x))
            tab = (b.get("slip_levels") or {}).get(side)
            row = min(tab, key=lambda t: abs(t["d"] - o[key]["dist_em"])) if tab and o[key].get("dist_em") is not None else None
            if row and row["touched"]:
                base.append(row["held"] / row["touched"])
                days[s["market"]] = b["overall"]["n"]
    out = rate(flags)
    out["baseline"] = {"rate": round(sum(base) / len(base), 4), "walls": len(base), "days": sum(days.values())} if base else None
    return out
