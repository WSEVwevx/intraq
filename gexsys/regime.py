"""Is the regime's sign safe from the guess about which side dealers hold? (studies/regime_vote/v1.json)

The model assumes dealers own the calls and are short the puts. If the bigger side should count for less, "positive" and
"negative" trade places. So a side is named only when five versions of that guess agree; otherwise the reading is
"no clear regime" and `why` says which guess it hangs on. Pure functions; gexsys/pipeline.py calls apply()."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Iterable, Optional

from . import marketcal
from .models import OptionType

VERSION = "regime_vote v1"
LESS = 0.25                       # the two "counts less" guesses, and the strength a side needs to be named
STAY = 0.15                       # the strength below which a named side is dropped
KEEP = timedelta(hours=2)         # how old the previous reading may be to count as "already named"
SIDES = ("POSITIVE", "NEGATIVE")


def sums(rows: Iterable, asof: datetime) -> dict:
    """Absolute call and put gamma: all, without the options that expire today, and without the ETF's."""
    today = asof.astimezone(marketcal.NY).date()
    out = {k: [0.0, 0.0] for k in ("all", "no_same_day", "index_only")}
    for r in rows:
        c, i, v = r.contract, 0 if r.contract.option_type == OptionType.CALL else 1, abs(r.exposure)
        out["all"][i] += v
        if c.expiration.astimezone(marketcal.NY).date() != today:
            out["no_same_day"][i] += v
        if c.group_strike is None:                 # an ETF option carries the index strike it is grouped at
            out["index_only"][i] += v
    return out


def decide(engine: str, s: dict, before: Optional[str]) -> dict:
    """engine: the engine's own label. s: sums(). before: the side the previous reading named, or None."""
    C, P = s["all"]
    nets = {"standard": C - P, "calls_less": (1 - LESS) * C - P, "puts_less": C - (1 - LESS) * P,
            "no_same_day": s["no_same_day"][0] - s["no_same_day"][1], "index_only": s["index_only"][0] - s["index_only"][1]}
    big = max(C, P)
    strength = 1 - min(C, P) / big if big > 0 else 0.0
    out = {"version": VERSION, "engine": engine, "strength": strength, "bigger": "calls" if C >= P else "puts", "nets": nets}
    if engine not in SIDES:
        return dict(out, label=engine, why="balanced" if engine == "INDETERMINATE" else None)
    sign = 1 if engine == "POSITIVE" else -1
    # nothing left in a guess (no ETF, or only same-day options) is no vote, not a "no"
    against = [k for k in ("no_same_day", "index_only") if any(s[k]) and nets[k] * sign <= 0]
    if against:
        return dict(out, label="INDETERMINATE", why=against[0])
    if strength < (STAY if before == engine else LESS):
        return dict(out, label="INDETERMINATE", why="weak")
    return dict(out, label=engine, why=None)


def named_before(prev: Optional[dict], asof: datetime) -> Optional[str]:
    """The side the previous saved reading of this source named, when it is recent enough."""
    v = (prev or {}).get("regime_vote") or {}
    try:
        age = asof - datetime.fromisoformat(prev["asof"])
    except (KeyError, TypeError, ValueError):
        return None
    return v.get("label") if v.get("version") == VERSION and v.get("label") in SIDES and timedelta(0) <= age <= KEEP else None


def apply(summary: dict, rows: Iterable, asof: datetime, prev: Optional[dict]) -> None:
    """Put the vote on the summary; its label becomes the reading's regime (the engine's stays in regime_vote)."""
    if summary.get("regime") not in SIDES + ("INDETERMINATE",):
        return
    v = decide(summary["regime"], sums(rows, asof), named_before(prev, asof))
    summary["regime_vote"], summary["regime"] = v, v["label"]
