"""Economic calendar from ForexFactory's public weekly export (the feed behind its calendar export).

  GET https://nfs.faireconomy.media/ff_calendar_thisweek.json
  -> [{"title", "country", "date": ISO with ET offset, "impact": High|Medium|Low|Holiday,
       "forecast", "previous"}, ...]          (checked 2026-10-21; no "actual" values in this feed)

The feed asks for light use, so it is fetched at most every `ttl_s` (default 30 min) and the last good
copy is kept in memory and on disk (%LOCALAPPDATA%/gexsys/ff_calendar.json). Personal use. It holds one week:
a copy whose week is over is not this week's calendar, which is then unavailable, with the reason.

keep_copy(): the hosted build also saves each new fetch, unchanged, under its fetch time, so the history archive can
keep the copy that was current before each 09:30 (what was listed before the open; the feed has no history).
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median_high
from typing import Callable, Optional
from zoneinfo import ZoneInfo

log = logging.getLogger("feeds.forexfactory")
NY = ZoneInfo("America/New_York")
FEED_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
IMPACTS = ("High", "Medium", "Low", "Holiday")
KEEP_DAYS = 7                                    # = gexpro.archive.LOOKBACK_DAYS: long enough for any due day
RETRY_S = 300                                    # with no calendar of this week in hand; no sooner, the source allows few requests
MOST, EVENTS, LONGEST = 2_000_000, 500, 200      # bytes of an answer, events of a week, letters of a text; a week has some 100 events


def _cache_path() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or str(Path.home())) / "gexsys" / "ff_calendar.json"


def normalize_events(raw) -> list[dict]:
    """Keep well-formed events, sorted by time; never invent fields. One that cannot be read takes no other along."""
    out = []
    for e in raw[:EVENTS] if isinstance(raw, list) else []:
        try:
            t = datetime.fromisoformat(str(e["date"]))
            if t.tzinfo is None:
                continue
            impact = str(e.get("impact", ""))
            out.append({"title": str(e.get("title", "")).strip()[:LONGEST], "country": str(e.get("country", "")).strip()[:LONGEST],
                        "time": t.astimezone(NY).astimezone(timezone.utc).isoformat(), "impact": impact if impact in IMPACTS else "Low",
                        "forecast": str(e.get("forecast") or "")[:LONGEST], "previous": str(e.get("previous") or "")[:LONGEST]})
        except Exception:                        # noqa: BLE001 - whatever is wrong with it
            continue
    return sorted(out, key=lambda x: x["time"])


def week_end(events: list) -> date:
    """The Saturday a calendar's week (Sunday to Saturday) ends on in New York: the one of its middle event. An event dated outside the week
    is a slip and does not move it."""
    middle = median_high(datetime.fromisoformat(e["time"]).astimezone(NY).date() for e in events)
    return middle + timedelta(days=(5 - middle.weekday()) % 7)


def keep_copy(data: dict, folder: Path, now: Optional[datetime] = None) -> Optional[Path]:
    """Save a fetched copy as folder/YYYYMMDD/HHMMSS_us.json (UTC, from fetched_at), once; drop folders older than
    KEEP_DAYS. Nothing is saved without a fetch time (no copy yet)."""
    if not data.get("fetched_at") or not data.get("events"):
        return None
    t = datetime.fromisoformat(data["fetched_at"]).astimezone(timezone.utc)
    f = folder / t.strftime("%Y%m%d") / t.strftime("%H%M%S_%f.json")
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"fetched_at": data["fetched_at"], "events": data["events"]}), encoding="utf-8")
    old = ((now or datetime.now(timezone.utc)) - timedelta(days=KEEP_DAYS)).strftime("%Y%m%d")
    for d in folder.iterdir():
        if d.is_dir() and d.name < old:
            for x in d.glob("*.json"):
                x.unlink()
            d.rmdir()
    return f


class Calendar:
    def __init__(self, ttl_s: float = 1800.0, opener: Callable = urllib.request.urlopen,
                 clock: Callable[[], float] = time.time, cache_path: Optional[Path] = None):
        self.ttl_s, self.opener, self.clock = ttl_s, opener, clock
        self.cache_path = cache_path or _cache_path()
        self._lock = threading.Lock()
        self._data: Optional[dict] = None        # the last good copy
        self._end: Optional[date] = None         # the Saturday its week ends on
        self._why: Optional[str] = None          # why the last try gave none
        self._last_try = -1e18
        try:
            got = json.loads(self.cache_path.read_text(encoding="utf-8"))
            self._data, self._end = got, week_end(got["events"])
        except (OSError, ValueError, KeyError, TypeError, OverflowError):
            pass

    def get(self) -> dict:
        with self._lock:
            have = self.peek()
            if self.clock() - self._last_try >= (self.ttl_s if have and have["events"] else min(self.ttl_s, RETRY_S)):
                self._last_try = self.clock()
                self._refresh()
            return dict(self.peek() or {"events": [], "fetched_at": None},
                        source="ForexFactory calendar (faireconomy.media weekly export)")

    def peek(self) -> Optional[dict]:
        """The last copy without fetching (None before the first load); no events and no time, but the reason, when it is none of this week."""
        failed = f"latest refresh failed ({self._why})" if self._why else ""
        if self._data is None:
            return {"events": [], "fetched_at": None, "error": f"calendar unavailable ({self._why})"} if failed else None
        if datetime.fromtimestamp(self.clock(), NY).date() > self._end:
            over = f"the last copy is of the week that ended on Saturday, {self._end:%B} {self._end.day}"
            return {"events": [], "fetched_at": None, "error": f"{over}; {failed}" if failed else over}
        return dict(self._data, error=f"{failed}; showing the copy from {self._data.get('fetched_at')}") if failed else dict(self._data)

    def _refresh(self) -> None:
        req = urllib.request.Request(FEED_URL, headers={"User-Agent": "Mozilla/5.0 (gexsys personal use)",
                                                        "Accept": "application/json"})
        try:
            with self.opener(req, timeout=20) as r:
                raw = r.read(MOST + 1)
            if len(raw) > MOST:
                raise ValueError("the answer is longer than any week's calendar")
            events = normalize_events(json.loads(raw.decode("utf-8")))
            if not events:
                raise ValueError("no usable events in the answer")
            end = week_end(events)
        except Exception as e:                   # noqa: BLE001 - 429, network, nothing readable: the last copy stays
            log.warning("calendar refresh failed: %s", e)
            self._why = str(e) or type(e).__name__
            return
        self._end, self._why, self._data = end, None, {"events": events, "fetched_at": datetime.now(timezone.utc).isoformat()}
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(self._data), encoding="utf-8")
        except OSError:
            pass
