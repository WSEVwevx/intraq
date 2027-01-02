"""The Fed: the next FOMC meeting and its blackout, the last speech and the last policy release (federalreserve.gov).

Blackout (the Fed's own published rule): from midnight ET of the second Saturday before the meeting's first day through
the end of the day after the meeting. A "*" on the Fed's calendar marks a meeting with economic projections.
The scheduled speakers are ForexFactory's "... Speaks" rows for this week. When the meeting page can't be read, its last
good copy stays in use (feeds/kept.py) and Data health names the error; without a copy the tile says unavailable and why.
"""
from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Iterator, Optional
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
SITE = "https://www.federalreserve.gov/"
PRESS, SPEECHES, MEETINGS = SITE + "feeds/press_monetary.xml", SITE + "feeds/speeches.xml", SITE + "monetarypolicy/fomccalendars.htm"
MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
YEAR = re.compile(r"(\d{4}) FOMC Meetings")
ROW = re.compile(r'fomc-meeting__month[^<>]{0,300}>\s*<strong>([^<]+)</strong>(?:(?!fomc-meeting__month).)*?fomc-meeting__date[^<>]{0,300}>([^<]{1,100})<', re.S)
SPEAKER = re.compile(r"^(?:FOMC Member|Fed Chair\w*|Fed Vice Chair\w*|Fed Governor)\b.*\b(?:Speaks|Testifies)$")


def inside(text: str, tag: str) -> Iterator[str]:
    """What stands between each <tag> and the </tag> after it, in order."""
    at, begin, end = 0, f"<{tag}>", f"</{tag}>"
    while (a := text.find(begin, at)) >= 0 and (b := text.find(end, a)) >= 0:
        yield text[a + len(begin):b]
        at = b + len(end)


def parse_feed(raw: bytes) -> list:
    """[{"title", "url", "time"}] from one of the Fed's RSS feeds, newest first."""
    text = raw.decode("utf-8-sig", "replace")
    if "<rss" not in text:
        raise ValueError("not a feed")
    out = []
    for item in inside(text, "item"):
        f = {tag: html.unescape(re.sub(r"^\s*<!\[CDATA\[(.*?)\]\]>\s*$", r"\1", next(inside(item, tag), ""), flags=re.S)).strip()
             for tag in ("title", "link", "pubDate")}
        try:
            t = parsedate_to_datetime(f["pubDate"])
        except (TypeError, ValueError):
            continue
        t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
        if f["title"]:
            out.append({"title": f["title"], "url": f["link"] if f["link"].startswith(SITE) else None, "time": t.astimezone(timezone.utc).isoformat()})
    if not out:
        raise ValueError("the feed has no items")
    return sorted(out, key=lambda x: x["time"], reverse=True)


def parse_meetings(raw: bytes) -> list:
    """[{"start", "end", "projections"}] of every scheduled meeting on the Fed's calendar page, in date order. Notation votes,
    unscheduled and cancelled entries carry words beside their dates and are left out. ValueError when the page no longer
    reads as that calendar."""
    text, out = raw.decode("utf-8-sig", "replace"), []
    heads = [m for m in YEAR.finditer(text) if "<h4" in text[max(0, m.start() - 60):m.start()]]
    for i, h in enumerate(heads):
        year = int(h.group(1))
        for month, days in ROW.findall(text[h.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]):
            d = re.fullmatch(r"(\d{1,2})(?:-(\d{1,2}))?(\*?)", html.unescape(days).strip())
            names = [MONTHS.get(x.strip()[:3].lower()) for x in month.split("/")]
            if not d or None in names:
                continue
            try:
                a = date(year, names[0], int(d.group(1)))
                b = date(year + (names[-1] < names[0]), names[-1], int(d.group(2) or d.group(1)))
            except ValueError:
                continue
            if timedelta(0) <= b - a <= timedelta(days=4):
                out.append({"start": a.isoformat(), "end": b.isoformat(), "projections": bool(d.group(3))})
    if len(out) < 8:                                    # a year has 8: fewer means the page changed
        raise ValueError(f"can't read the meeting dates ({len(out)} found)")
    return sorted(out, key=lambda x: x["start"])


def blackout(start: date, end: date) -> tuple[date, date]:
    """First and last day of the blackout around a meeting held from start to end."""
    saturday = start - timedelta(days=(start.weekday() - 5) % 7 or 7)        # the last Saturday before the meeting
    return saturday - timedelta(days=7), end + timedelta(days=1)


def next_meeting(meetings: Optional[list], now: datetime) -> Optional[dict]:
    """The meeting not over yet (its last day counts), with its blackout; or, the day after one, "in_blackout" of that one."""
    today = now.astimezone(NY).date()
    for m in meetings or []:
        a, b = date.fromisoformat(m["start"]), date.fromisoformat(m["end"])
        if b >= today:
            x, y = blackout(a, b)
            prev = [p for p in meetings if date.fromisoformat(p["end"]) + timedelta(days=1) == today]
            until = y if x <= today else today if prev else None
            return dict(m, blackout_start=x.isoformat(), blackout_end=y.isoformat(), in_blackout=until is not None,
                        blackout_until=until.isoformat() if until else None)
    return None


def speakers(events: Optional[list], now: datetime) -> Optional[list]:
    """The Fed speakers still to come on this week's calendar; None when there is no calendar to read."""
    if events is None:
        return None
    return [{"title": e["title"], "time": e["time"]} for e in events
            if e.get("country") == "USD" and SPEAKER.match(e.get("title") or "") and datetime.fromisoformat(e["time"]) > now]
