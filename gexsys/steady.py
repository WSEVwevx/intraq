"""A wall stays where it was until another strike is clearly bigger, or price crosses it (studies/wall_hold/v2.json).

gexsys/levels.py picks the strike with the most gamma. When two strikes are almost tied, that pick jumps between them on
nothing: on 23 Dec 2026 the NQ call wall changed dozens of times in one session. So the level the last saved calculation
showed is kept unless the new pick has more than MARGIN more gamma. A pick one step away is usually the same QQQ or SPY
contracts in the next slot, so it counts once it has lasted SETTLE. Pure functions; gexsys/pipeline.py calls apply()."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

VERSION = "wall_hold v2"
MARGIN = 0.05
KEEP = timedelta(hours=2)                     # how old the last calculation may be, as for the regime (gexsys/regime.py)
SETTLE = timedelta(minutes=15)                # a largest strike one step away moves the level once it has lasted this long
STEP = {"NDX": 10.0, "SPX": 5.0}              # the listed strike step near the money, index points; no step: nothing is held
LEVELS = (("call_wall", "call", True), ("put_wall", "put", False), ("abs_gamma", "abs", None))


def side_of(by_strike: dict, side: str, spot: float, above: Optional[bool]) -> dict:
    """{strike: gamma, sign ignored} on the side of price where the level may sit (above None: anywhere)."""
    return {k: abs(v[side]) for k, v in by_strike.items()
            if v[side] != 0 and (above is None or (k >= spot if above else k <= spot))}


def strength(g: dict, k: float, step: float) -> float:
    """A strike's gamma with its direct neighbours': an ETF strike moves to the next index strike when the ETF's ratio
    to the index moves a point, and that must not look like lost gamma."""
    return sum(v for j, v in g.items() if abs(j - k) <= step + 1e-6)


def choose(g: dict, held: Optional[float], step: Optional[float]) -> Optional[float]:
    """The level: the held strike, or the strongest one (the first of a tie, as levels.summarize picks it)."""
    if not g:
        return None
    top = max(g, key=g.get)
    if held is None or not step or (h := strength(g, held, step)) <= 0:
        return top
    return top if abs(top - held) > step + 1e-6 and strength(g, top, step) > (1 + MARGIN) * h else held


def held_before(prev: Optional[dict], key: str, asof: datetime, spot: float, above: Optional[bool]) -> Optional[float]:
    """The level the last saved calculation of this source showed, if it is recent and price has not crossed it."""
    try:
        k, age = float(prev[key]["price"]), asof - datetime.fromisoformat(prev["asof"])
    except (KeyError, TypeError, ValueError):
        return None
    crossed = above is not None and (k < spot if above else k > spot)
    return None if crossed or not timedelta(0) <= age <= KEEP else k


def apply(summary: dict, by_strike: dict, asof: datetime, prev: Optional[dict]) -> None:
    """Hold the walls and the most-gamma strike. `top` on a level is the largest strike, saved so the pick and the hold
    can each be recounted (tools/verify_tradier.py)."""
    spot, step = summary.get("ref_price"), STEP.get(summary.get("underlying"))
    if not step or summary.get("status") == "UNAVAILABLE":
        return
    for key, side, above in LEVELS:
        now = summary.get(key)
        if not now:
            continue
        g = side_of(by_strike, side, spot, above)
        held = held_before(prev, key, asof, spot, above)
        k, top = choose(g, held, step), now["price"]
        now["top"] = top
        if k != top and abs(top - k) <= step + 1e-6:
            was = prev[key].get("beside") or {}                                   # the strike beside it that was the largest
            since = was["since"] if was.get("price") == top else asof.isoformat()
            if asof - datetime.fromisoformat(since) >= SETTLE:
                k = top
            else:
                now["beside"] = {"price": top, "since": since}
        if k != top:
            v = by_strike[max((j for j in g if abs(j - k) <= step + 1e-6), key=g.get)]      # its gamma, in the slot it is in now
            now.update(price=k, value=abs(v[side]))
            if "oi" in now:
                now["oi"] = v[side + "_oi"]
    summary["wall_hold"] = VERSION
