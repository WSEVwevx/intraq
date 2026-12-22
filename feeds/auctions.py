"""US Treasury coupon auctions: what is sold next, and how the last one went against its own recent average.

TreasuryDirect (free, no key). Bills are left out: they come every week and rarely move the index futures.
  group     the same security type (Note, Bond, TIPS, FRN) and the same original term, so a TIPS or a floating-rate note
            is never compared with a nominal note, and a reopened 20-year counts as a 20-year
  average   the mean bid-to-cover of the last 6 results in the group BEFORE this auction, with how many there were
A result shows from the row's own update time. The tail needs the when-issued yield, which no free source has: not shown.
"""
from __future__ import annotations

import json
from datetime import datetime, time, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
BASE = "https://www.treasurydirect.gov/TA_WS/securities/"
UPCOMING, RECENT, HISTORY = BASE + "upcoming?format=json", BASE + "auctioned?format=json&days=7", BASE + "auctioned?format=json&days=400"
LAST = 6
WORD = {"Note": "note", "Bond": "bond", "TIPS": "TIPS", "FRN": "FRN"}


def _num(x) -> Optional[float]:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None                         # TreasuryDirect writes "0" or "" for "not set yet"


def _clock(s) -> Optional[str]:
    try:
        return datetime.strptime(str(s).strip(), "%I:%M %p").strftime("%H:%M")
    except ValueError:
        return None


def parse(raw: bytes) -> list:
    """The coupon rows: [{"id", "type", "term", "date", "time", "amount", "reopening", "cover", "yield", "at_high",
    "updated"}], oldest first. ValueError when the body is not the list of securities."""
    rows = json.loads(raw)
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ValueError("not a list of securities")
    out = []
    for r in rows:
        if r.get("securityType") == "Bill" or r.get("type") not in WORD:
            continue
        try:
            day = datetime.fromisoformat(r["competitiveAuctionCloseDate"]).date().isoformat()
        except (KeyError, TypeError, ValueError):
            continue
        try:
            updated = datetime.fromisoformat(r["updatedTimestamp"]).replace(tzinfo=NY).isoformat()
        except (KeyError, TypeError, ValueError):
            updated = None
        term = str(r.get("originalSecurityTerm") or r.get("securityTerm") or "").strip()
        if term:
            out.append({"id": f"{r.get('cusip')}|{day}", "type": r["type"], "term": term, "date": day,
                        "time": _clock(r.get("competitiveAuctionCloseTime")), "amount": _num(r.get("offeringAmount")),
                        "reopening": r.get("reopening") == "Yes", "cover": _num(r.get("bidToCoverRatio")), "yield": _num(r.get("highYield")),
                        "at_high": _num(r.get("allottedAtHighYieldPercentage")), "updated": updated})
    return sorted(out, key=lambda x: (x["date"], x["time"] or "", x["id"]))


def average(row: dict, results: list) -> dict:
    """{"avg", "n"}: the mean bid-to-cover of the last LAST results in the row's group dated before it."""
    past = [r["cover"] for r in results if (r["type"], r["term"]) == (row["type"], row["term"]) and r["date"] < row["date"]][-LAST:]
    return {"avg": round(sum(past) / len(past), 4) if past else None, "n": len(past)}


def closes_at(row: dict) -> Optional[datetime]:
    return datetime.combine(datetime.fromisoformat(row["date"]).date(), time.fromisoformat(row["time"]), NY) if row["time"] else None


def results(recent: Optional[list], history: Optional[list]) -> list:
    """Every auction with a result, oldest first; a row in both files is the newer file's."""
    rows = {r["id"]: r for r in (history or [])}
    rows.update({r["id"]: r for r in (recent or [])})
    return sorted((r for r in rows.values() if r["cover"]), key=lambda x: (x["date"], x["time"] or "", x["id"]))


def waiting(upcoming: Optional[list], done: list, now: datetime) -> bool:
    """An auction closed within the last 3 hours and its result is not here yet: read the results often."""
    have = {r["id"] for r in done}
    return any(t and timedelta(0) <= now - t <= timedelta(hours=3) for t in (closes_at(r) for r in upcoming or [] if r["id"] not in have))


def view(upcoming: Optional[list], done: list, now: datetime) -> dict:
    """{"next": the coming auctions, "last": every result of the latest auction day, "more": how many are left out}."""
    today, have = now.astimezone(NY).date().isoformat(), {r["id"] for r in done}
    coming = [r for r in upcoming or [] if r["date"] >= today and r["id"] not in have]
    out = []
    for r in coming[:3]:
        t = closes_at(r)
        out.append(dict(r, word=WORD[r["type"]], closed=bool(t and t <= now), **average(r, done)))
    last = [dict(r, word=WORD[r["type"]], **average(r, done)) for r in done if r["date"] == done[-1]["date"]]
    return {"next": out, "more": max(0, len(coming) - 3), "last": last}
