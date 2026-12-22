"""What stands beside the levels in a session brief: how today's releases came out, the day's Treasury auctions, the Fed,
the large companies about to report, and who holds what. Context only: nothing here is a graded statement.

Inputs (gexpro/context.py puts them in the snapshot; a brief rebuilt after the open has none of them, because they
would be newer than the levels it is built from):
  "macro"        the News page's backdrop payload (feeds/macro.py)
  "positioning"  the CFTC summary (feeds/positioning.py): {"markets": {"ES": {"asof", "weeks", "groups"}}, "error"}
  "zero_dte"     the last closed session's option volume (gexpro/tradier_tape.py zero_dte), this PC only:
                 {"day", "through", "roots": {"SPX": {"volume", "share"}}} or {"day", "why"}
A missing source says "unavailable" and why.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Optional

from .schedule import NY

ROOTS = {"NQ": ("NDX", "QQQ"), "ES": ("SPX", "SPY")}
INDEX = {"nq": "NDX", "es": "SPX"}
OLD = timedelta(hours=24)           # an auction list read longer ago than this can lack today's: it says nothing about today


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%a %b} {d.day}"


def _clock(t: datetime) -> str:
    return t.strftime("%I:%M %p").lstrip("0")


def add_results(items: list, macro: Optional[dict], now: datetime) -> None:
    """Each US release that was out when the brief was written gets "result": the matched actual figure, or why there is none."""
    res = (macro or {}).get("results")
    if not res:
        return
    by = {(r["title"], datetime.fromisoformat(r["time"])): r for r in res.get("items") or []}
    for e in items:
        t = datetime.fromisoformat(e["time"])
        if e.get("country") != "USD" or t > now or not e.get("detail"):       # no figures at all: a speech, a report
            continue
        r = by.get((e["title"], t))
        if r and r["status"] == "matched":
            same = r.get("surprise") is not None and r.get("forecast") == e.get("forecast")
            e["result"] = {"actual": r["actual"], "surprise": r["surprise"] if same else None, "unit": r.get("unit") or "",
                           "forecast": r.get("forecast")}
        else:
            e["result"] = {"why": r["why"] if r else res.get("error") or "not read since the release",
                           "unmatched": bool(r and r["status"] == "unmatched")}


def auctions_line(macro: dict, session: date) -> str:
    a = macro.get("auctions") or {}
    if not a.get("ready"):
        return f"Unavailable: {a.get('error') or 'not read yet'}."
    read, now = a.get("read"), macro.get("now")
    if read and now and datetime.fromisoformat(now) - datetime.fromisoformat(read) > OLD:
        t = datetime.fromisoformat(read).astimezone(NY)
        return f"Unavailable: last read {_day(t.date().isoformat())}{', ' + a['error'] if a.get('error') else ''}."
    rows = [r for r in a.get("next") or [] if r["date"] == session.isoformat()]
    if not rows:
        return "No note, bond, TIPS or floating-rate auction."
    out = []
    for r in rows:
        s = f"{r['term'].replace('-Year', '-year').replace('-Month', '-month')} {r['word']}{' (reopening)' if r.get('reopening') else ''}"
        s += f", ${r['amount'] / 1e9:,.0f}B" if r.get("amount") else ""
        s += f" at {_clock(datetime.combine(session, datetime.strptime(r['time'], '%H:%M').time()))} ET" if r.get("time") else ""
        s += f"; its last {r['n']} drew {r['avg']:.2f} bids per dollar sold" if r.get("avg") else ""
        out.append(s + ".")
    if a.get("more") and len(rows) == len(a["next"]):
        out.append("More may follow: see News.")
    return " ".join(out)


def fed_line(macro: dict, session: date) -> str:
    f = macro.get("fed") or {}
    m, out = f.get("meeting"), []
    if not m:
        out.append(f"Next FOMC unavailable: {f.get('meeting_error') or 'not read yet'}.")
    else:
        a, b = date.fromisoformat(m["start"]), date.fromisoformat(m["end"])
        when = _day(m["start"]) if a == b else f"{a:%a}-{b:%a} {a:%b} {a.day}-{b.day if a.month == b.month else f'{b:%b} {b.day}'}"
        n = (a - session).days
        lead = "FOMC meeting in session" if n <= 0 <= (b - session).days else f"Next FOMC {when}, {'tomorrow' if n == 1 else f'in {n} days'}"
        if n <= 0 <= (b - session).days and b != session:
            lead += f", decision {_day(m['end'])}"
        elif b == session:
            lead = "FOMC decision day"
        elif b < session:                                  # the evening it ended: the brief is for the next session
            lead = f"The FOMC meeting ended {_day(m['end'])}"
        quiet = m["blackout_start"] <= session.isoformat() <= m["blackout_end"]
        out.append(lead + (f"; blackout through {_day(m['blackout_end'])}." if quiet else f"; blackout from {_day(m['blackout_start'])}."
                           if session.isoformat() < m["blackout_start"] else "."))
    if f.get("speakers") is None:
        out.append("Speakers unavailable: the calendar has not loaded.")
    else:
        said = [(datetime.fromisoformat(s["time"]).astimezone(NY), re.sub(r"^(FOMC Member|Fed) | (Speaks|Testifies)$", "", s["title"]))
                for s in f["speakers"]]
        said = [f"{who} {_clock(t)}" for t, who in said if t.date() == session]
        if said:
            out.append(f"Speaking: {', '.join(said)} ET.")
    return " ".join(out)


def reports_line(macro: dict, session: date) -> str:
    e = macro.get("earnings") or {}
    if e.get("error") or not e:
        return f"Unavailable: {e.get('error') or 'not read yet'}."
    rows = [r for r in e.get("soon") or [] if r["date"] >= session.isoformat()]

    def one(r):
        weights = ", ".join(f"{r['w_' + k]:.1f}% of {INDEX[k]}" for k in INDEX if r.get("w_" + k))
        pts = " / ".join(f"{r['pts_' + k]:.1f} {k.upper()}" for k in INDEX if r.get("pts_" + k) is not None)
        when = f" {r['when']}" if r.get("when") else ""
        return (f"{r['symbol']} {_day(r['date'])}{when}{' (estimated date)' if r.get('status') == 'estimated' else ''}, {weights}"
                + (f": each 1% it moves = {pts} pts" if pts else "") + ".")
    if rows:
        out = [one(r) for r in rows[:4]]
        if len(rows) > 4:
            out.append(f"Also {', '.join(r['symbol'] for r in rows[4:])}.")
    else:
        out = [f"No name of 1% or more of either index through {_day(e['through'])}."]
        if e.get("next"):
            out.append("Next: " + one(e["next"]))
    if e.get("unknown"):
        out.append(f"No date read for {', '.join(e['unknown'])}.")
    return " ".join(out)


def also(macro: Optional[dict], session: date) -> list:
    """[{"label", "text"}] under the day's releases; [] when this brief has no backdrop (rebuilt after the open)."""
    if macro is None:
        return []
    if macro.get("off"):
        return [{"label": "Backdrop", "text": f"Unavailable: {macro['off']}."}]
    return [{"label": "Auctions", "text": auctions_line(macro, session)}, {"label": "Fed", "text": fed_line(macro, session)},
            {"label": "Big reports", "text": reports_line(macro, session)}]


def positioning(market: str, ctx: dict) -> Optional[dict]:
    """The brief's last block for one market: the CFTC groups against their own last 3 years, and the share of the last
    session's option volume that expired that day. None when the brief has neither."""
    cot, z = ctx.get("positioning"), ctx.get("zero_dte")
    if cot is None and z is None:
        return None
    out: dict = {}
    if cot is not None:
        m = (cot.get("markets") or {}).get(market)
        out["cftc"] = {"asof": m["asof"], "weeks": m["weeks"], "groups": [{k: g[k] for k in ("name", "net", "change", "rank")} for g in m["groups"]]} \
            if m else {"why": cot.get("error") or "no report read yet"}
    if z is not None:
        rows = [{"root": r, **z["roots"][r]} for r in ROOTS.get(market, ()) if r in (z.get("roots") or {})]
        out["zero_dte"] = {"day": z["day"], "through": z.get("through"), "rows": rows} if rows else \
            {"day": z["day"], "why": z.get("why") or f"no {' or '.join(ROOTS.get(market, ()))} volume was saved"}
    return out
