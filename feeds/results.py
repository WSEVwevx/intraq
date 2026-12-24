"""Release results: the actual figure of a US release, matched to its row on the ForexFactory calendar.

ForexFactory's free feed has no results. Nasdaq.com's economic calendar has, with three traps: a release is filed under the
day AFTER it, its "gmt" field is Eastern Time, and a monthly and a yearly figure share one unlabelled name. So a High- or
Medium-impact USD release gets a result only when exactly one Nasdaq row fits it:
  1. it is in the file of the day after the release    2. it has the same time
  3. its name is in ALIASES for that release            4. its "actual" is filled
  5. its "previous" is the same number in the same unit; or, when no row's is (Nasdaq shows the revised figure),
     its "consensus" is the calendar's forecast; or, when neither is, the name is one of ONE and stands there once
Two rows that pass are never told apart, even when only one has its actual, nor a row chosen by its previous figure when
the forecast points to another. Anything else says why there is no result.
Rule 5 had only its first part until 24 Dec 2026. On the 34 High and Medium releases of 19 Nov to 23 Dec 2026 that found 14:
payrolls, PPI, JOLTS and retail sales had none, their previous figures were revised. The forecast adds 11, ONE 6. Where the
first two parts both find a row (all 14) it is the same one, and the 10 figures found by the forecast alone that ForexFactory
later named as the next release's previous one (Low-impact releases included) were equal.
surprise = actual - forecast, only in one unit; no z-score (the feed has no history to scale by).

Nasdaq.com is asked on GitHub's servers only (feeds/hostswitch.py); this PC reads the hosted build's matches.
"""
from __future__ import annotations

import html
import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Callable, Optional
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
URL = "https://api.nasdaq.com/api/calendar/economicevents?date={d}"
IMPACTS = ("High", "Medium")
KEEP_DAYS = 8
FRESH = timedelta(hours=12)          # a release this recent without its result is asked for on every build
# ForexFactory title -> Nasdaq.com event names (lower case). A name Nasdaq spells otherwise leaves the row unmatched, never wrong.
ALIASES = {
    "non-farm employment change": ("nonfarm payrolls",), "unemployment rate": ("unemployment rate",),
    "average hourly earnings m/m": ("average hourly earnings",), "unemployment claims": ("initial jobless claims",),
    "adp non-farm employment change": ("adp nonfarm employment change",), "jolts job openings": ("jolts job openings",),
    "cpi m/m": ("cpi",), "cpi y/y": ("cpi",), "core cpi m/m": ("core cpi",), "core cpi y/y": ("core cpi",),
    "ppi m/m": ("ppi",), "core ppi m/m": ("core ppi",), "core pce price index m/m": ("core pce price index",),
    "retail sales m/m": ("retail sales",), "core retail sales m/m": ("core retail sales",),
    "advance gdp q/q": ("gdp",), "prelim gdp q/q": ("gdp",), "final gdp q/q": ("gdp",),
    "advance gdp price index q/q": ("gdp price index",), "prelim gdp price index q/q": ("gdp price index",),
    "final gdp price index q/q": ("gdp price index",), "employment cost index q/q": ("employment cost index",),
    "cb consumer confidence": ("cb consumer confidence",),
    "prelim uom consumer sentiment": ("michigan consumer sentiment",), "revised uom consumer sentiment": ("michigan consumer sentiment",),
    "prelim uom inflation expectations": ("michigan 1-year inflation expectations",),
    "revised uom inflation expectations": ("michigan 1-year inflation expectations",),
    "ism manufacturing pmi": ("ism manufacturing pmi",), "ism manufacturing prices": ("ism manufacturing prices",),
    "ism services pmi": ("ism non-manufacturing pmi", "ism services pmi"),
    "flash manufacturing pmi": ("s&p global us manufacturing pmi", "manufacturing pmi"),
    "flash services pmi": ("s&p global services pmi", "services pmi"),
    "empire state manufacturing index": ("ny empire state manufacturing index",),
    "philly fed manufacturing index": ("philadelphia fed manufacturing index",),
    "existing home sales": ("existing home sales",), "new home sales": ("new home sales",), "pending home sales m/m": ("pending home sales",),
    "building permits": ("building permits",), "housing starts": ("housing starts",),
    "durable goods orders m/m": ("durable goods orders",), "core durable goods orders m/m": ("core durable goods orders",),
    "personal income m/m": ("personal income",), "personal spending m/m": ("personal spending",),
    "federal funds rate": ("fed interest rate decision",),
}
# names with one measure only. Not the GDP price index: 1.8% at Nasdaq for the second estimate of Q3 2026, 1.9% at ForexFactory
ONE = ("michigan consumer sentiment", "michigan 1-year inflation expectations", "gdp")
NUMBER = re.compile(r"^([+-]?)\$?((?:\d[\d,]*)(?:\.\d+)?|\.\d+)([%KMBT]?)$", re.I)


def text(x) -> str:
    return html.unescape(str(x or "")).replace("\xa0", " ").strip()


def number(s) -> Optional[tuple]:
    """("-1.690M") -> (Decimal("-1.690"), "M"); None when it is not one number with at most one unit."""
    m = NUMBER.match(text(s).replace("−", "-").replace(" ", ""))
    if not m:
        return None
    try:
        return Decimal(m.group(1) + m.group(2).replace(",", "")), m.group(3).upper()
    except InvalidOperation:
        return None


def parse(raw: bytes) -> list:
    """The US rows of one file: [{"time": "08:30", "name", "actual", "previous", "consensus"}]."""
    d = json.loads(raw).get("data")
    rows = (d or {}).get("rows") or []
    return [{"time": text(r.get("gmt")), "name": " ".join(text(r.get("eventName")).lower().split()),
             "actual": text(r.get("actual")), "previous": text(r.get("previous")), "consensus": text(r.get("consensus"))}
            for r in rows if r.get("country") == "United States"]


def release_day(event: dict) -> date:
    return datetime.fromisoformat(event["time"]).astimezone(NY).date()


def tracked(events: Optional[list], now: datetime) -> list:
    """The releases that can have a result: USD, High or Medium, already out, with a figure to compare."""
    return [e for e in events or [] if e.get("country") == "USD" and e.get("impact") in IMPACTS and (e.get("previous") or e.get("forecast"))
            and datetime.fromisoformat(e["time"]) <= now]


def match(event: dict, rows: Optional[list]) -> dict:
    """{"status": "matched" | "pending" | "unmatched", "actual", "surprise", "unit", "why"} for one release and the rows of the day
    after it (None: that file was not read)."""
    none = lambda status, why: {"status": status, "actual": None, "surprise": None, "unit": None, "why": why}
    names = ALIASES.get(" ".join(event["title"].lower().split()))
    if not names:
        return none("unmatched", "this release is not on the matching list")
    prev = number(event.get("previous"))
    if prev is None:
        return none("unmatched", "the calendar gives no previous figure to match on")
    if rows is None:
        return none("pending", "Nasdaq.com's file for this day has not been read")
    clock = datetime.fromisoformat(event["time"]).astimezone(NY).strftime("%H:%M")
    named = [r for r in rows if r["time"] == clock and r["name"] in names]
    fc = number(event.get("forecast"))
    fits = [r for r in named if number(r["previous"]) == prev]
    expected = [r for r in named if fc is not None and number(r.get("consensus")) == fc]
    if not fits:
        fits = expected or [r for r in named if r["name"] in ONE and (number(r["actual"]) or prev)[1] == prev[1]]
    elif expected and not any(r in expected for r in fits):
        fits += expected
    if len(fits) > 1:
        return none("unmatched", f"{len(fits)} rows fit")
    if not fits:
        return none("unmatched", "neither the previous figure nor the forecast is the same" if named else "no row with this name and time")
    got = number(fits[0]["actual"])
    if got is None:
        return none("pending", "no result published yet")
    same = fc is not None and fc[1] == got[1]
    return {"status": "matched", "actual": fits[0]["actual"], "surprise": float(got[0] - fc[0]) if same else None, "unit": got[1] if same else None, "why": None}


def wanted(events: Optional[list], days: dict, now: datetime) -> list:
    """The release days to ask for: one with a release still without its result, on every build while it is under 12 hours
    old (every 30 minutes when a row is there but does not fit), else every 6 hours; a day whose results are all in is not
    asked for again."""
    out = []
    todo: dict = {}
    for e in tracked(events, now):
        todo.setdefault(release_day(e).isoformat(), []).append(e)
    for d, es in sorted(todo.items()):
        got = days.get(d)
        if not got:
            out.append(d)
            continue
        said = {i: match(e, got["rows"])["status"] for i, e in enumerate(es)}
        open_ = [e for i, e in enumerate(es) if said[i] != "matched" and " ".join(e["title"].lower().split()) in ALIASES]
        age = now - datetime.fromisoformat(got["read"])
        # a file read before a release says nothing about it, whatever its age
        early = any(datetime.fromisoformat(got["read"]) < datetime.fromisoformat(e["time"]) for e in open_)
        fresh = [said[i] for i, e in enumerate(es) if e in open_ and now - datetime.fromisoformat(e["time"]) <= FRESH]
        every = timedelta(minutes=2) if "pending" in fresh else timedelta(minutes=30) if fresh else timedelta(hours=6)
        if open_ and (early or age >= every):
            out.append(d)
    return out


def fetch(read: Callable[[str], bytes], events: Optional[list], prev: Optional[dict], now: datetime) -> dict:
    """{"days": {release day: {"read", "rows"}}}: the wanted days read again, the others kept for KEEP_DAYS."""
    keep = (now.astimezone(NY).date() - timedelta(days=KEEP_DAYS)).isoformat()
    days = {d: x for d, x in ((prev or {}).get("days") or {}).items() if d >= keep}
    names = {n for t in ALIASES.values() for n in t}
    ask, failed = wanted(events, days, now), None
    for d in reversed(ask):                             # the newest first: one day that fails must not hold up the others
        try:
            rows = parse(read(URL.format(d=(date.fromisoformat(d) + timedelta(days=1)).isoformat())))
        except Exception as e:                          # noqa: BLE001
            ask, failed = [x for x in ask if x != d], e
            continue
        days[d] = {"read": now.isoformat(), "rows": [r for r in rows if r["name"] in names]}
    if failed and not ask:
        raise failed
    return {"days": days}


def view(events: Optional[list], data: Optional[dict], now: datetime) -> list:
    """One entry per release already out: what the page shows beside it. "read" is when that day's file was read."""
    days = (data or {}).get("days") or {}
    out = []
    for e in tracked(events, now):
        got = days.get(release_day(e).isoformat())
        # a file read before the release cannot say its result is missing, only that it was not read since
        rows = got["rows"] if got and datetime.fromisoformat(got["read"]) >= datetime.fromisoformat(e["time"]) else None
        out.append({"title": e["title"], "time": e["time"], "impact": e["impact"], "forecast": e.get("forecast") or "", "previous": e.get("previous") or "",
                    **match(e, rows), "read": got["read"] if rows is not None else None})
    return out
