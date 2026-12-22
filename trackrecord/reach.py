"""How often price reaches a level this far away, counted from past sessions: the NY AM brief's odds beside each level.

The rule (v2, fixed 21 Dec 2026 before its result; docs/METHODOLOGY.md, "Reach odds"):
  unit       one session's implied move: price * (the previous session's VXN or VIX close) / 100 / sqrt(252)
  history    sessions since 2017 and before the brief's own: how far the index went above and below its open, each in
             its own unit. Not earlier: Yahoo's S&P 500 "open" is partly the previous close until 2016
  similar    the half of them whose VXN or VIX was nearest to today's (by ratio): calm days go a little less far in
             these units than wild ones
  distance   from the price at the brief to the level, less the touch tolerance of the grade (5% of the expected move)
  odds       the share of the similar sessions that went at least that far on the level's side
  near       a level within 0.15 units of the price gets no odds: price can jump past it before the open, and on NQ
             such levels traded 86 to 88% of the time where the count said 94 to 97%

It replaces 2 * (1 - Phi(distance)), a random walk's odds, which were up to 27 points too high. v1 (all sessions since
2014, whatever the volatility) was dropped after its independent recount, before it was ever shown.
"""
from __future__ import annotations

import json
import math
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
START = "2017-01-01"
YEAR = 252
MIN_SESSIONS = 500
NEAR = 0.15
SETTLE = timedelta(minutes=60)         # VIX and VXN settle about 15 minutes after the close; Yahoo's daily row later
RETRY = timedelta(minutes=10)
UNDER = {"NQ": ("NDX", "VXN"), "ES": ("SPX", "VIX")}


def excursions(bars: dict, vol: dict, start: str = START) -> list:
    """[session, up, down, vol]: how far the session went above and below its open, in units of the previous session's
    vol index, for every session from `start` whose previous session has one."""
    ds, out = sorted(bars), []
    for prev, d in zip(ds, ds[1:]):
        v = vol.get(prev)
        if d < start or not v:
            continue
        b = bars[d]
        unit = b["open"] * v / 100 / math.sqrt(YEAR)
        out.append([d, round((b["high"] - b["open"]) / unit, 6), round((b["open"] - b["low"]) / unit, 6), v])
    return out


def similar(rows: list, before: str, vol: float) -> list:
    """The half of the sessions before `before` whose vol index was nearest to `vol` (by ratio; the older on a tie)."""
    past = sorted((r for r in rows if r[0] < before), key=lambda r: (abs(math.log(r[3] / vol)), r[0]))
    return past[:len(past) // 2]


def share(rows: list, up: bool, distance: float) -> tuple:
    """(k, n): how many of these sessions went at least `distance` units to that side of their open."""
    i = 1 if up else 2
    return sum(r[i] >= distance for r in rows), len(rows)


class Reach:
    """The saved history (reach.json, recomputable) and the odds from it. folder(): where it is kept."""

    def __init__(self, src, folder: Callable[[], Path], is_trading_day: Callable[[date], bool],
                 session_close: Callable[[date], datetime], clock: Callable[[], datetime]):
        self.src, self.folder, self.is_trading_day, self.session_close, self.clock = src, folder, is_trading_day, session_close, clock
        self._lock = threading.Lock()
        self._tried: dict = {}

    def _before(self, d: date) -> date:
        d -= timedelta(days=1)
        while not self.is_trading_day(d):
            d -= timedelta(days=1)
        return d

    def _path(self) -> Path:
        return self.folder() / "reach.json"

    def _saved(self) -> dict:
        try:
            return json.loads(self._path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def history(self, market: str, session: date) -> dict:
        """{"rows", "vol", "vol_name"} holding the vol index's close of the session before `session`, or {"why"}."""
        und, name = UNDER[market]
        need = self._before(session).isoformat()
        with self._lock:
            saved = self._saved()
            got = saved.get(market) or {}
            now = self.clock()
            if need not in (got.get("vol") or {}):
                if now < self.session_close(date.fromisoformat(need)) + SETTLE:
                    return {"why": f"the {name} close of {need} is not final yet"}
                last = self._tried.get((market, need))
                if last is None or now - last >= RETRY:
                    self._tried[(market, need)] = now
                    bars, vol = self.src.daily(und, since=date(2016, 12, 1)), self.src.vol_index(und)
                    today = now.astimezone(NY).date().isoformat()             # a day still trading is neither history nor a final vol
                    final = {d: v for d, v in vol.items() if START[:4] <= d and (d < today or d == need)}
                    rows = excursions({d: b for d, b in bars.items() if d < today or d == need}, vol)
                    if rows and need in final:
                        got = saved[market] = {"vol_name": name, "rows": rows, "vol": final, "built": now.isoformat()}
                        path = self._path()
                        path.parent.mkdir(parents=True, exist_ok=True)
                        tmp = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
                        tmp.write_text(json.dumps(saved, separators=(",", ":")), encoding="utf-8")
                        tmp.replace(path)
            if need not in (got.get("vol") or {}):
                return {"why": f"Yahoo has no {name} close for {need} yet"}
            return got

    def refresh(self) -> None:
        """Have the next session's history ready before its brief: read once the last session's vol index is final."""
        d = self.clock().astimezone(NY).date()
        if not self.is_trading_day(d) or self.clock() < self.session_close(d) + SETTLE:
            d = self._before(d)
        nxt = d + timedelta(days=1)
        while not self.is_trading_day(nxt):
            nxt += timedelta(days=1)
        for market in UNDER:
            self.history(market, nxt)

    def odds(self, market: str, session: date, price: float, level: float, tol: float) -> dict:
        """{"p", "k", "n", "since", "vol", "vol_name", "vol_day"} for one level (index points), or {"why"}. A level this
        near to the price has "near" and no "p"."""
        h = self.history(market, session)
        if h.get("why"):
            return h
        need = self._before(session).isoformat()
        v = h["vol"][need]
        unit = price * v / 100 / math.sqrt(YEAR)
        k, n = share(similar(h["rows"], session.isoformat(), v), level >= price, max(0.0, abs(level - price) - tol) / unit)
        if n < MIN_SESSIONS:
            return {"why": f"only {n} similar past sessions are held ({MIN_SESSIONS} needed)"}
        got = {"near": True} if abs(level - price) / unit < NEAR else {"p": round(k / n, 4), "k": k}
        return {**got, "n": n, "since": h["rows"][0][0], "vol": v, "vol_name": h["vol_name"], "vol_day": need}
