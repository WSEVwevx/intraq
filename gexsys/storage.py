"""Snapshot storage: one JSON document per calculation, grouped by market and day.

By default only *derived* summaries are stored.  Raw chains are stored only if
`store_raw=True`, because many vendor licences restrict redistribution and
retention of raw quotes - check yours before enabling it.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator, Optional

from . import atomic
from .models import ChainSnapshot, to_jsonable

KEEP_FOREVER = ("-TRADIER", "-OCCLSE")      # snapshot folders never pruned (owner, 6 Dec 2026)
FRESH = timedelta(minutes=15)               # saved longer after its own time than this, it was worked out later from kept data


def folder(root) -> Path:
    """The folder a configuration names as %LOCALAPPDATA%/... (it keeps churn out of OneDrive). os.path.expandvars reads %NAME% on Windows only: on
    GitHub every replay of the made-up day kept its calculations in one folder of that very name, and the second one found the first one's whole day."""
    return Path(os.path.expandvars(re.sub(r"%(\w+)%", lambda m: os.environ.get(m[1], m[0]), str(root))))


class SnapshotStore:
    def __init__(self, root: str = "data/snapshots", store_raw: bool = False):
        self.root = folder(root)
        self.store_raw = store_raw

    def _dir(self, market: str, asof: datetime) -> Path:
        d = self.root / market / asof.strftime("%Y%m%d")
        d.mkdir(parents=True, exist_ok=True)
        return d

    def save(self, market: str, summary: dict, raw: Optional[ChainSnapshot] = None) -> Path:
        asof = datetime.fromisoformat(summary["asof"])
        if asof.tzinfo:                          # its folder and name are its time in UTC: the readers choose by them (session.saved)
            asof = asof.astimezone(timezone.utc)
        d, now = self._dir(market, asof), datetime.now(timezone.utc)
        stem = asof.strftime("%H%M%S_%f")
        path = d / f"{stem}.json"
        if asof.tzinfo and now - asof < FRESH:   # since when anybody could know it (gexsys/heavy.py): its own time is when its chain was asked for
            summary = dict(summary, saved=now)
        atomic.write_text(path, json.dumps(to_jsonable(summary), separators=(",", ":")))
        if raw is not None and self.store_raw:
            (d / f"{stem}.chain.json").write_text(json.dumps(to_jsonable(raw)), encoding="utf-8")
        return path

    def iter_summaries(self, market: str) -> Iterator[dict]:
        base = self.root / market
        if not base.exists():
            return
        for p in sorted(base.glob("*/*.json")):
            if p.name.endswith(".chain.json"):
                continue
            try:
                yield json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue

    def prune(self, market: str, keep_days: int = 12) -> int:
        """Delete this market's day folders older than keep_days (the track record needs the last 10
        days of pre-open snapshots). Returns how many folders went.

        Never for the Tradier chain or the OCC + LSE smile (KEEP_FOREVER): the owner, 6 Dec 2026, "make sure this
        data never gets deleted" (backtests and the track record; notes/prompts/tradier.md "Keep every byte")."""
        if market.upper().endswith(KEEP_FOREVER):
            return 0
        cutoff = (datetime.now(timezone.utc) - timedelta(days=keep_days)).strftime("%Y%m%d")
        gone = 0
        for day in (self.root / market).glob("????????"):
            if day.is_dir() and day.name.isdigit() and day.name < cutoff:
                shutil.rmtree(day, ignore_errors=True)
                gone += 1
        return gone

    def latest(self, market: str, usable: bool = False) -> Optional[dict]:
        """The newest summary (usable=True: the newest that is not UNAVAILABLE). Reads from the newest file
        back: reading the whole history on every refresh slowed each one as the 12 days filled up (stress test F1)."""
        base = self.root / market
        if not base.exists():
            return None
        for day in sorted((d for d in base.iterdir() if d.is_dir()), reverse=True):    # newest day first: the
            for p in sorted(day.glob("*.json"), reverse=True):                         # rest of history is not listed
                if p.name.endswith(".chain.json"):
                    continue
                try:
                    s = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if not usable or s.get("status") != "UNAVAILABLE":
                    return s
        return None
