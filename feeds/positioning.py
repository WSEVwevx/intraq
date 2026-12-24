"""Who holds E-mini S&P 500 and Nasdaq-100 futures: the CFTC's Traders in Financial Futures report.

Free US government data (publicreporting.cftc.gov). Two reports a week since 16 Dec 2026: Monday's positions come out on
Wednesday at 3:30 PM ET, Wednesday's on Friday; before that one a week, Tuesday's on Friday. So this is background,
never an intraday signal. Changes and ranks stay in weeks (weekly()). E-mini contracts only, not the micros.

Raw net positions mislead: leveraged funds run a large short against cash holdings year after year, so a big
short in ES can be perfectly normal. Each net position is therefore ranked against its own last 3 years.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger("feeds.positioning")
URL = "https://publicreporting.cftc.gov/resource/gpe5-46if.json"
UA = {"User-Agent": "Mozilla/5.0 (INTRAQ)", "Accept": "application/json"}
CONTRACTS = {"ES": ("13874A", "E-mini S&P 500"), "NQ": ("209742", "E-mini Nasdaq-100")}
GROUPS = (("lev_money", "Leveraged funds"), ("asset_mgr", "Asset managers"))
WEEKS = 156             # 3 years to rank against, one report a week
ROWS = 2 * WEEKS + 10   # enough reports for them at two a week
MIN_WEEKS = 26
TTL_S = 6 * 3600        # two reports a week; a few checks a day catch one soon after it appears


def label(rank: float, net: int = 0) -> str:
    """The rank in words, never against the sign: a net short that is small for them is "less short", not "long"."""
    if net < 0 and rank >= 70:
        return "much less short than usual" if rank >= 90 else "less short than usual"
    if net > 0 and rank <= 30:
        return "much less long than usual" if rank <= 10 else "less long than usual"
    return ("very long for them" if rank >= 90 else "longer than usual" if rank >= 70
            else "very short for them" if rank <= 10 else "shorter than usual" if rank <= 30 else "normal range")


def parse_rows(rows: list) -> list:
    """[{date, oi, nets: {group: net contracts}}], oldest first; rows with missing numbers are dropped."""
    out = []
    for r in rows:
        try:
            nets = {g: int(r[f"{g}_positions_long"]) - int(r[f"{g}_positions_short"]) for g, _ in GROUPS}
            out.append({"date": r["report_date_as_yyyy_mm_dd"][:10], "oi": int(r["open_interest_all"]), "nets": nets})
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(out, key=lambda x: x["date"])


def weekly(reports: list) -> list:
    """For each of the WEEKS weeks before the newest report, the report nearest to that weekday (3 days at most), newest
    first; None for a week without one. Counting every report would give the weeks with two of them double weight."""
    days = [date.fromisoformat(r["date"]) for r in reports]
    out = []
    for k in range(1, WEEKS + 1):
        want = days[-1] - timedelta(weeks=k)
        i = min(range(len(days)), key=lambda j: abs(days[j] - want))
        out.append(reports[i] if abs(days[i] - want) <= timedelta(days=3) else None)
    return out


def summarize(market: str, reports: list) -> Optional[dict]:
    before = weekly(reports) if reports else []
    past = [r for r in before if r]
    if len(past) < MIN_WEEKS:
        return None
    now, prev = reports[-1], before[0]
    groups = []
    for g, name in GROUPS:
        net = now["nets"][g]
        rank = round(100 * sum(w["nets"][g] < net for w in past) / len(past))
        groups.append({"key": g, "name": name, "net": net, "change": net - prev["nets"][g] if prev else None,
                       "pct_oi": round(100 * net / now["oi"], 1) if now["oi"] else None, "rank": rank, "label": label(rank, net)})
    return {"market": market, "contract": CONTRACTS[market][1], "asof": now["date"], "open_interest": now["oi"], "weeks": len(past), "groups": groups}


class Positioning:
    def __init__(self, cache_path: Optional[Path] = None, clock: Callable[[], float] = time.time,
                 fetch: Optional[Callable[[str], bytes]] = None):
        self.cache_path, self.clock = cache_path, clock
        self._fetch = fetch or self._get
        self._lock = threading.Lock()
        self._at = 0.0
        self._out: Optional[dict] = None
        if cache_path and cache_path.exists():
            try:
                self._out = json.loads(cache_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._out = None
        if self._out is not None and not self._out.get("fetched_at"):      # a copy saved before fetch times were kept:
            self._out["fetched_at"] = datetime.fromtimestamp(cache_path.stat().st_mtime, timezone.utc).isoformat()  # written on a good fetch

    @staticmethod
    def _get(url: str) -> bytes:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
            return r.read()

    def _market(self, market: str) -> Optional[dict]:
        q = urllib.parse.urlencode({"cftc_contract_market_code": CONTRACTS[market][0], "$order": "report_date_as_yyyy_mm_dd DESC", "$limit": ROWS})
        return summarize(market, parse_rows(json.loads(self._fetch(f"{URL}?{q}"))))

    def peek(self) -> Optional[dict]:
        """The last result without fetching (None before the first load)."""
        return self._out

    def get(self) -> dict:
        """{"markets": {"ES": summary, "NQ": summary}, "fetched_at": UTC time of the last good fetch}; the last good copy
        when the source fails."""
        with self._lock:
            if self._out is not None and self.clock() - self._at < TTL_S:
                return self._out
            self._at = self.clock()
            fresh, errors = {}, []
            for m in CONTRACTS:
                try:
                    got = self._market(m)
                    if got:
                        fresh[m] = got
                except Exception as e:
                    log.warning("CFTC positioning %s failed: %s", m, e)
                    errors.append(f"{m}: {e}")
            merged = dict((self._out or {}).get("markets") or {}, **fresh)     # a market that failed keeps its last report
            fetched_at = datetime.fromtimestamp(self._at, timezone.utc).isoformat() if fresh else (self._out or {}).get("fetched_at")
            self._out = {"markets": merged, "source": "CFTC Traders in Financial Futures",
                         "error": "; ".join(errors) or None, "fetched_at": fetched_at}
            if fresh and self.cache_path:
                self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                self.cache_path.write_text(json.dumps(self._out), encoding="utf-8")
            return self._out
