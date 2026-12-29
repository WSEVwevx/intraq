"""The heavy lines: the strikes near price with the most modeled net gamma over all expirations the levels hold (45 days), five a side
(summary["ranked"], made by levels.ranked_levels). They are not the C1 to C7 and P1 to P7 of the pages, which rank the first
expiration alone.

  made_of        what a line is made of, and which lines are left once the next expiration is gone. Saved with each calculation
  day            the lines of every saved calculation of a futures day, for the rule that says what price did there (gexpro/visits.py)
  heaviest       which line has the name "the heaviest", and since when
  paste_token    the same for the TradingView indicator

Nothing here changes a level.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Optional, Sequence

from . import kept, marketcal, session, session_move
from .ladder import band_width
from .levels import RANK_WINDOW, ranked_levels

SIDES = (("call", 1), ("put", -1))
TOP = 3
BEFORE = timedelta(minutes=40)            # a calculation from before the day begins still counts in its first minutes
KNOWN_S = 60                              # a calculation counts from this long after its time (s): it takes that long to be made and saved
LEAD, WAIT, LEAST, CANCEL = 1.10, 600, 0.02, 0.5      # heaviest: how much heavier the next line has to be, for how long (s), its least share


def _utc(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat()


def _joined(by_strike: dict, spot: float, sign: int) -> dict:
    """{line's strike: its strikes, the strongest first}, joined the way levels.ranked_levels does it."""
    near = [(k, sign * v["net"]) for k, v in by_strike.items() if sign * v["net"] > 0 and abs(k - spot) <= RANK_WINDOW * spot]
    out: dict = {}
    for k, _ in sorted(near, key=lambda x: -x[1]):
        out.setdefault(next((x for x in out if abs(x - k) < band_width(spot)), k), []).append(k)
    return out


def _line(price: float, value: float, strikes: list, rows: list, sign: int) -> Optional[dict]:
    nets: dict = {}
    for r in rows:
        c = r.contract
        own = c.own_strike or c.strike
        s = nets.setdefault((c.root, c.expiration, own), {"C": 0.0, "P": 0.0, "net": 0.0})
        s[c.option_type.value] += (c.open_interest or 0) * c.strike / own      # an ETF's is index-equivalent (providers/common.merge_etf)
        s["net"] += sign * r.exposure
    mine = sorted(((k, s) for k, s in nets.items() if s["net"] > 0), key=lambda x: -x[1]["net"])
    own, against, days = sum(s["net"] for _, s in mine), -sum(s["net"] for s in nets.values() if s["net"] < 0), defaultdict(float)
    if not own or abs(own - against - abs(value)) > 1e-6 * abs(value):
        return None
    for (_, t, _), s in mine:
        days[t] += s["net"]
    last = max(days, key=lambda t: days[t])
    return {"price": price, "strikes": strikes, "own": round(own), "against": round(against), "ends": [_utc(last), round(days[last] / own, 4)],
            "top": [[root, _utc(t), k, round(s["C"]), round(s["P"]), round(s["net"] / own, 4)] for (root, t, k), s in mine[:TOP]]}


def made_of(rows: list, by_strike: dict, spot: float, ranked: dict) -> dict:
    """{"next": the next settlement of an expiration (UTC), "after": {"call": [[strike, share]], "put": ...}: the lines ranked once
    more as if it were over, "call": [...], "put": [...] beside ranked's own entries}, each

      {"price": the line's strike, "strikes": those joined to it, the strongest first,
       "own", "against": its modeled gamma ($ per 1%): what has the line's sign and what stands against it, calls and puts of one
              strike and expiration taken together first. The line itself is the difference
       "top": [[root, settles (UTC), strike, calls, puts, part]]: the TOP that make most of its own side (an ETF's in its own strike
              and contracts, as listed), "ends": [the settlement at which most of it ends, that part]}

    A part is of the line's own side, so always between 0 and 1. None for a line whose contracts do not sum to its value: that would
    be a mistake, not an answer."""
    of: dict = defaultdict(list)
    for r in rows:
        of[r.contract.level_strike].append(r)
    nxt = min((r.contract.expiration for r in rows), default=None)
    left = {k: sum(r.exposure for r in rs if r.contract.expiration != nxt) for k, rs in of.items() if any(r.contract.expiration != nxt for r in rs)}
    ranks = ranked_levels({k: {"net": n, "abs": abs(n)} for k, n in left.items()}, spot)
    out: dict = {"next": nxt and _utc(nxt), "after": {side: [[x["price"], round(x["share"], 4)] for x in ranks[side]] for side, _ in SIDES}}
    for side, sign in SIDES:
        joined = _joined(by_strike, spot, sign)
        out[side] = [_line(x["price"], x["value"], ks := joined.get(x["price"], []), [r for k in ks for r in of[k]], sign) for x in ranked.get(side) or []]
    return out


def _month(mode: Optional[str]) -> Optional[str]:
    """The contract a calculation's futures price was in, as marketcal names it: "NQH7" from "measured NQH27.CME / ^NDX basis"."""
    m = re.search(r"\b(NQ|ES)([HMUZ])\d?(\d)\b", mode or "")
    return m and "".join(m.groups())


def lines(s: dict) -> Optional[list]:
    """One saved calculation as the rule takes it, in the futures' points; None when it is not from the full chain, or has no levels,
    no move or no measured futures price (the carry model's estimate put ES lines 19 points off, 21 Dec 2026, 10:22 AM ET):

      [its time (epoch s), the day's expected move, its lines, the heaviest first, when it was saved (epoch s) or None, {"em": the
       move in index points, "held": [the held move, the session it is for] or None, "f", "o": the futures mapping, "contract", "band":
       in index points, "next", "after": [[strike, share, side]] or None, "named": [[price in the index, in the futures, names]] of the
       levels a trader watches by name (session.key_levels), a price once}]

    A line: [strike, price, share, "call" or "put", rank on its side, [the largest contract's part, when it settles] or None, its share
    once the next expiration is gone: 0 when it is no line then; None when the calculation does not say]."""
    fm, em = s.get("futures_map") or {}, (s.get("extras") or {}).get("expected_move") or {}
    f, o, move, ref = fm.get("factor"), fm.get("offset") or 0.0, em.get("daily_points"), s.get("ref_price")
    if s.get("status") == "UNAVAILABLE" or s.get("chain") != "tradier" or not isinstance(f, (int, float)) or not move or not ref or (fm.get("futures_ref_mode") or "").startswith("carry-model"):
        return None
    made, band, out, named = s.get("heavy") or {}, band_width(ref), [], {}
    for name, p in session.key_levels(s).items():
        if isinstance(p, (int, float)):
            named.setdefault(p, []).append(name)
    after = None if made.get("after") is None else sorted(([k, v, side] for side, _ in SIDES for k, v in made["after"][side]), key=lambda x: -x[1])
    for side, _ in SIDES:
        for i, x in enumerate((s.get("ranked") or {}).get(side) or []):
            m = (made.get(side) or [])[i:i + 1]
            top = m[0]["top"][0] if m and m[0] and m[0].get("top") else None
            out.append([x["price"], x["price"] * f + o, x["share"], side, i + 1, top and [top[5], top[1]], _left(after, x["price"], side, band)])
    return [datetime.fromisoformat(s["asof"]).timestamp(), move * f, sorted(out, key=lambda x: -x[2]),
            datetime.fromisoformat(s["saved"]).timestamp() if s.get("saved") else None,
            {"em": move, "held": [move, em.get("daily_iv_expiry")] if em.get("daily_def") == session_move.DEF else None, "f": f, "o": o,
             "contract": _month(fm.get("futures_ref_mode")), "band": band, "next": made.get("next"), "after": after,
             "named": [[p, p * f + o, names] for p, names in named.items()]}]


def _left(after: Optional[list], strike: float, side: str, band: float) -> Optional[float]:
    """What is left of a line once the next expiration is gone: the share of the heaviest line of its side less than a band from it then, or 0."""
    return None if after is None else next((v for k, v, s in after if s == side and abs(k - strike) < band), 0)


LINES = kept.Reader("heavy", lambda f: lines(json.loads(f.read_text(encoding="utf-8"))), most=8_000)
LINES.version += kept.version(band_width) + kept.version(session.key_levels)      # what `lines` takes from other modules


def day(folder: Path, d: date, until: Optional[datetime] = None, source=session_move.source, stamped: bool = False) -> tuple[list, Optional[str]]:
    """(the lines of every usable calculation of trading day d's futures day (marketcal.globex_day), by its own time, those of BEFORE its
    first minute too, in that day's contract; where the day's move is from).

    All get one expected move and one band, the first one's, so that the rule's distances do not change in the middle of a day: a calculation the cloud made carries
    the move of its moment, and from 4 PM ET on every one has the next session's. It is the one held since the last close before the day
    ("held", session_move.source, or .held for who asks every minute), else the first the day's calculations give for that session ("held" too), else simply the first one's ("first").
    stamped: only those that say when they were saved. One without that was worked out more than 15 minutes after its own time
    (gexsys/storage.py FRESH), as after a sleep of the PC, or by an older app: nobody can say since when it could be known."""
    start, end = marketcal.globex_day(d)
    since, until = start - BEFORE, min(end, until or end)
    month = marketcal.chart_contract(folder.name[:2], start)
    got = sorted((x for x in session.saved(folder, since, until, reader=LINES) if x and since.timestamp() <= x[0] <= until.timestamp()
                  and x[4]["contract"] in (None, month) and (x[3] or not stamped)), key=lambda x: x[0])
    if not got:
        return [], None
    held = source(folder, marketcal.rth_close_dt(marketcal.previous_trading_day(d)), "tradier")
    move = held["points"] if held else next((x[4]["held"][0] for x in got if x[4]["held"] and x[4]["held"][1] == d.isoformat()), None)
    band = got[0][4]["band"]
    ten = lambda x: x[2] if x[4]["band"] == band else [[*y[:6], _left(x[4]["after"], y[0], y[3], band)] for y in x[2]]
    return [[x[0], (move or got[0][4]["em"]) * x[4]["f"], ten(x), x[3], dict(x[4], band=band)] for x in got], "held" if move else "first"


def in_force(calcs: Iterable) -> list:
    """[(from when it counts, the calculation)], each until the next one does. One saved after a newer one never counts."""
    starts = lambda c: max(c[0] + KNOWN_S, (c[3] if len(c) > 3 else None) or 0)
    out: list = []
    for t, c in sorted(((starts(c), c) for c in calcs), key=lambda x: (x[0], x[1][0])):
        if not out or c[0] > out[-1][1][0]:
            out.append((t, c))
    return out


def opposite(line: Sequence, ten: Sequence, band: float) -> Optional[list]:
    """The heaviest line of the other sign less than a band away from this one, or None."""
    return next((x for x in ten if x[3] != line[3] and abs(x[0] - line[0]) < band), None)


def cancelled(line: Sequence, ten: Sequence, band: float) -> bool:
    """A call line and a put line at one place take each other away: with one at least half as heavy there, the model has little."""
    x = opposite(line, ten, band)
    return bool(x) and x[2] >= CANCEL * line[2]


def pile(strike: float, ten: Sequence, band: float) -> Optional[list]:
    """The heaviest line less than a band from this strike that no other cancels."""
    return next((x for x in ten if abs(x[0] - strike) < band and not cancelled(x, ten, band)), None)


def heaviest(force: Sequence, now: float = float("inf")) -> list:
    """[[since (epoch s), strike, why]], the newest last: which line has the name. The newest calculation alone would give it to another one 30
    times a day, for the first two often weigh about the same. So a line keeps the name until another one was LEAD times as heavy (or it
    was no line at all) in every calculation that counted for WAIT seconds, and in two of them at least; between two strikes of one place
    it changes after as long. Only when its options have expired it loses the name at once. why: "first", "heavier", "beside" (another strike
    of the same place), "gone" (the one before was no line any more) or "expired". force: [(from when it counts, the calculation)],
    in_force."""
    out: list = []
    wait = last = None                                                   # (since, the strike that would have it, in how many); the last calculation with its line
    for i, (t, c) in enumerate(force):
        if t > now:
            break
        ten, band = c[2], c[4]["band"]
        free = [x for x in ten if x[2] >= LEAST and not cancelled(x, ten, band)]
        if not free:
            continue
        if not out:
            out.append([t, free[0][0], "first"])
            last = c
            continue
        cur = out[-1][1]
        mine, rival = pile(cur, ten, band), next((x for x in free if abs(x[0] - cur) >= band), None)
        want = rival[0] if rival and (mine is None or rival[2] >= LEAD * mine[2]) else mine[0] if mine and mine[0] != cur else None
        over = mine is None and last[4]["next"] and c[0] >= datetime.fromisoformat(last[4]["next"]).timestamp()
        last = c if mine else last
        if want is None:
            wait = None
            continue
        same = wait and abs(wait[1] - want) < band and (abs(wait[1] - cur) < band) == (abs(want - cur) < band)
        wait = (wait[0], want, wait[2] + 1) if same else (t, want, 1)
        due, nxt = t if over else max(t, wait[0] + WAIT), force[i + 1][0] if i + 1 < len(force) else float("inf")
        if due <= now and due < nxt and (over or wait[2] > 1):
            out.append([due, want, "expired" if over else "beside" if abs(want - cur) < band else "heavier" if mine else "gone"])
            wait, last = None, c
    return out


def named(force: Sequence, now: float = float("inf")) -> list:
    """force once more as the rule of a visit takes it (gexpro/visits.py): of the lines only those no other cancels, and in the last part all
    of them ("ten"), the same at their own strikes ("own": which take each other away goes by these), where they stand, the named one at its own
    strike too ("at"), the strike that has the name ("title"), since when ("since") and why ("why"); split where the name changes. The line of the
    name's place stands at that strike's price: what the pages show and what price is held against are one number."""
    names, out, j = heaviest(force, now), [], -1
    for i, (t, c) in enumerate(force):
        nxt = force[i + 1][0] if i + 1 < len(force) else float("inf")
        at = [t]
        while j + 1 < len(names) and names[j + 1][0] < nxt:
            j += 1
            at = [t] if names[j][0] <= t else at + [names[j][0]]
        for x in at:
            since, k, why = next((n for n in reversed(names[:j + 1]) if n[0] <= x), (None, None, None))
            mine = k and pile(k, c[2], c[4]["band"])
            ten = [[k, k * c[4]["f"] + c[4]["o"], *y[2:]] if y is mine else y for y in c[2]]
            free = [z for y, z in zip(c[2], ten) if not cancelled(y, c[2], c[4]["band"])]
            out.append((x, [c[0], c[1], free, c[3], dict(c[4], ten=ten, own=c[2], at=sorted({y[1] for y in [*c[2], *ten]}), title=k, since=since, why=why)]))
    return out


def paste_token(folder: Path, now: datetime) -> str:
    """The heaviest line for the TradingView indicator, "strike:C or P:share %:the day's expected move in index points:since when (epoch s)":
    the one the pages name, a minute after now, when this calculation counts. Empty when none has the name or another takes it away."""
    calcs = day(folder, marketcal.globex_date(now), now)[0]
    force = in_force(calcs)
    names = heaviest(force, now.timestamp() + KNOWN_S)
    c = force[-1][1] if force else None
    mine = names and pile(names[-1][1], c[2], c[4]["band"])
    return f"{names[-1][1]:g}:{'C' if mine[3] == 'call' else 'P'}:{100 * mine[2]:.1f}:{c[1] / c[4]['f']:.2f}:{names[-1][0]:.0f}" if mine else ""
