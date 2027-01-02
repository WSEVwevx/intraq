"""The News page's backdrop: the VIX curve, release results, Treasury auctions, the Fed, net liquidity and the large
companies about to report. One payload (/api/macro, hosted data/macro.json) built from small kept copies (feeds/kept.py).

refresh() reads whatever is due. page() only computes from the copies already here, with the clock it is given, so an auction
turns "closed" and a meeting passes without a new read. The local app serves page() at once and refreshes behind it.

Two parts are read on GitHub's servers only, and the local app copies them from the hosted site's own macro.json with the
time they were read there: release results (this PC never asks api.nasdaq.com) and the Fed's balance sheet (FRED refuses
this PC with HTTP 403, 20 Dec 2026).
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from . import auctions, fed, liquidity, results, vixcurve
from .drivers import HONEST
from .kept import UA, Kept, read as http_read

log = logging.getLogger("feeds.macro")
HOSTED = "https://wsevwevx.github.io/intraq/data/macro.json"         # $GEXPRO_MACRO_MIRROR
MIN, HOUR = 60, 3600
BIG = 1.0                            # a name of at least this % of either index
FROM_HOSTED = ("walcl", "results")


def on_github() -> bool:
    return os.environ.get("GITHUB_ACTIONS") == "true"


def big_reports(scr: Optional[dict], sessions: Optional[list], today: date) -> dict:
    """The names of at least BIG % of the Nasdaq-100 or S&P 500 that report from today through the second session ahead, else the
    next one. points per 1% = weight x futures price x 1%: arithmetic, not a forecast of the move (no free source prices one).
    scr: the Screener's page; sessions: the coming trading days."""
    if not scr:
        return {"error": "the Screener's first load has not finished"}
    if not sessions:
        return {"error": "no session calendar"}
    until = sessions[min(1, len(sessions) - 1)].isoformat()
    through = scr.get("earnings_through")
    if not scr.get("earnings_asof"):
        return {"error": scr.get("earnings_error") or "no earnings dates"}
    if not through or through < until:                  # a calendar that stops early must not read as "nobody reports"
        return {"error": f"the earnings calendar ends {through or 'on an unknown day'}, before {until}"}
    fut = {m: ((scr.get("totals") or {}).get(m) or {}).get("futures") or {} for m in ("NQ", "ES")}
    rows, unknown, big = [], [], 0
    for s in (scr.get("stocks") or []) + (scr.get("more") or []):
        w = {"NQ": s.get("w_nq") or 0.0, "ES": s.get("w_es") or 0.0}
        if max(w.values()) < BIG:
            continue
        big += 1
        e = s.get("earnings")
        if not e:
            if not s.get("earn_known"):
                unknown.append(s["symbol"])
            continue
        if e["date"] < today.isoformat():
            continue
        rows.append({"symbol": s["symbol"], "name": s.get("name"), "date": e["date"], "when": e.get("when") or "", "status": e.get("status"),
                     "w_nq": w["NQ"], "w_es": w["ES"],
                     **{f"pts_{m.lower()}": round(w[m] / 100 * fut[m]["price"] * 0.01, 2) if fut[m].get("price") and w[m] else None for m in w}})
    if not big:
        return {"error": "no index weights"}
    rows.sort(key=lambda r: (r["date"], -max(r["w_nq"], r["w_es"]), r["symbol"]))
    soon = [r for r in rows if r["date"] <= until]
    return {"through": until, "soon": soon, "next": None if soon or not rows else rows[0], "unknown": unknown,
            "calendar_through": through, "dates_asof": scr.get("earnings_asof"), "weights_asof": scr.get("weights_asof"),
            "futures_asof": {m: fut[m].get("time") for m in fut}, "error": None}


class Macro:
    def __init__(self, state: Optional[Path] = None, events: Callable[[], Optional[list]] = lambda: None, screener: Callable[[], Optional[dict]] = lambda: None,
                 sessions: Optional[Callable[[date], list]] = None, github: Optional[bool] = None,
                 read: Callable[..., bytes] = http_read, clock: Callable[[], float] = time.time):
        """events() and screener() give what the calendar and the Screener already hold (never a fetch); sessions(day) the
        trading days from that day on (gexsys/marketcal.py, handed in by gexpro). state: the folder of the kept copies."""
        self.events, self.screener, self.sessions, self.clock, self._read = events, screener, sessions, clock, read
        self.github = on_github() if github is None else github
        every = lambda s: (lambda data, age: age >= s)
        get = lambda url, parse, headers=UA: (lambda prev: parse(self._read(url, headers)))
        parts = {
            "vix": (lambda prev: vixcurve.fetch(lambda u: self._read(u, UA), prev), every(4 * MIN)),
            "upcoming": (get(auctions.UPCOMING, auctions.parse), every(3 * HOUR)),
            "recent": (get(auctions.RECENT, auctions.parse), lambda data, age: age >= (4 * MIN if self._auction_waits() else 3 * HOUR)),
            "history": (get(auctions.HISTORY, auctions.parse), every(24 * HOUR)),
            "press": (get(fed.PRESS, fed.parse_feed), every(30 * MIN)),
            "speeches": (get(fed.SPEECHES, fed.parse_feed), every(30 * MIN)),
            "meetings": (get(fed.MEETINGS, fed.parse_meetings), every(24 * HOUR)),
            "rrp": (get(liquidity.RRP, liquidity.parse_rrp), every(HOUR)),
            "tga": (self._tga, every(HOUR)),
        }
        if self.github:
            parts["walcl"] = (get(liquidity.WALCL, liquidity.parse_walcl), every(3 * HOUR))
            parts["results"] = (lambda prev: results.fetch(lambda u: self._read(u, HONEST), self.events(), prev, self._now()),
                                lambda data, age: bool(results.wanted(self.events(), data["days"], self._now())))
        else:
            parts["hosted"] = (self._from_hosted, every(4 * MIN))
        self.kept = {k: Kept(f"macro {k}", f, due, state / f"macro-{k}.json" if state else None, clock) for k, (f, due) in parts.items()}
        self._lock, self._busy = threading.Lock(), False

    def _now(self) -> datetime:
        return datetime.fromtimestamp(self.clock(), timezone.utc)

    def _tga(self, prev):
        since = (self._now().date() - timedelta(days=24)).isoformat()
        return liquidity.parse_tga(self._read(liquidity.TGA.format(since=since), UA))

    def _from_hosted(self, prev):
        d = json.loads(self._read(os.environ.get("GEXPRO_MACRO_MIRROR") or HOSTED, UA))
        got = d.get("github")
        if not isinstance(got, dict) or not all(isinstance(got.get(k), dict) for k in FROM_HOSTED):
            raise ValueError("the hosted copy has no results or balance sheet part")
        parts = {k: {"data": got[k].get("data"), "fetched_at": got[k].get("fetched_at"), "error": got[k].get("error")} for k in FROM_HOSTED}
        # what the page and Data health do with them, once before they are kept: a part they cannot read raises here, and the last good copy stays
        liquidity.net(parts["walcl"]["data"], None, None)
        rows = [r["status"] + r["title"] for r in parts["results"]["data"] or []]
        "".join(rows + [p[k] or "" for p in parts.values() for k in ("fetched_at", "error")])
        return parts

    def _auction_waits(self) -> bool:
        k = self.kept
        return auctions.waiting(k["upcoming"].data, auctions.results(k["recent"].data, k["history"].data), self._now())

    def due(self) -> bool:
        return any(k.due() for k in self.kept.values())

    def refresh(self) -> None:
        with ThreadPoolExecutor(max_workers=6) as ex:
            list(ex.map(lambda k: k.refresh(), [k for k in self.kept.values() if k.due()]))

    def _behind(self) -> None:
        try:
            self.refresh()
        except Exception:                               # noqa: BLE001 - the page keeps what it has
            log.exception("macro refresh failed")
        finally:
            with self._lock:
                self._busy = False

    def get(self, wait: bool = False) -> dict:
        """The page now. wait=False (the local app): what is due is read behind it and the page says "refreshing"."""
        if wait:
            self.refresh()
            return self.page()
        with self._lock:
            if not self._busy and self.due():
                self._busy = True
                threading.Thread(target=self._behind, name="macro-refresh", daemon=True).start()
            busy = self._busy
        return dict(self.page(), refreshing=busy)

    # ---- a part's copy: (data, when it was read, why the last try failed)
    def part(self, key: str) -> tuple:
        if key in FROM_HOSTED and not self.github:
            h = self.kept["hosted"]
            got = (h.data or {}).get(key) or {}
            return got.get("data"), got.get("fetched_at"), (f"the hosted site's copy could not be read ({h.error})" if h.error else got.get("error"))
        k = self.kept[key]
        return k.data, k.fetched_at, k.error

    def page(self) -> dict:
        now, P = self._now(), {k: self.part(k) for k in ("vix", "upcoming", "recent", "history", "press", "speeches", "meetings", "rrp", "tga", "walcl", "results")}
        D = {k: v[0] for k, v in P.items()}
        errors = lambda *ks: "; ".join(P[k][2] for k in ks if P[k][2]) or None
        oldest = lambda *ks: min((P[k][1] for k in ks if P[k][1]), default=None)
        events = self.events()
        done = auctions.results(D["recent"], D["history"])
        today = now.astimezone(fed.NY).date()
        res = {"items": results.view(events, D["results"], now) if self.github else [r for r in D["results"] or []],
               "read": P["results"][1], "error": errors("results"), "hosted": not self.github}
        out = {"now": now.isoformat(),
               "vix": {"curve": vixcurve.curve(D["vix"]), "read": P["vix"][1], "error": errors("vix")},
               "results": res,
               "auctions": {**auctions.view(D["upcoming"], done, now), "read": oldest("upcoming", "recent"), "error": errors("upcoming", "recent", "history"),
                            "ready": D["upcoming"] is not None},
               "fed": {"meeting": fed.next_meeting(D["meetings"], now), "speech": (D["speeches"] or [None])[0], "press": (D["press"] or [None])[0],
                       "speakers": fed.speakers(events, now), "read": oldest("press", "speeches"), "error": errors("press", "speeches"),
                       "meeting_error": errors("meetings") or ("no coming meeting on the Fed's calendar" if D["meetings"] and not fed.next_meeting(D["meetings"], now) else None)},
               "liquidity": {**liquidity.net(D["walcl"], D["tga"], D["rrp"]), "read": {k: P[k][1] for k in ("walcl", "tga", "rrp")},
                             "error": errors("walcl", "tga", "rrp"), "hosted": not self.github},
               "earnings": big_reports(self.screener(), self.sessions(today) if self.sessions else None, today)}
        if self.github:                                 # what the local app copies: each with the time it was read here
            out["github"] = {"walcl": dict(zip(("data", "fetched_at", "error"), P["walcl"])),
                             "results": {"data": res["items"], "fetched_at": P["results"][1], "error": P["results"][2]}}
        return out

    def sources(self) -> list:
        """Data health rows. Each names every part that failed; "worked" is the oldest of its parts' last good reads."""
        def row(name, provider, keys, fresh_h, detail=None, hosted=False, pages=("News",)):
            P = {k: self.part(k) for k in keys}
            ok = [p[1] for p in P.values()]
            errs = [f"{k}: {p[2]}" for k, p in P.items() if p[2]]
            first = not errs and not all(ok)
            return {"name": name, "provider": provider + (" via the hosted site" if hosted and not self.github else ""), "pages": list(pages),
                    "last_ok": min(ok) if all(ok) else None, "error": "; ".join(errs) or None, "fresh_h": fresh_h, "detail": detail,
                    "note": "first load in progress" if first else None}
        vix = row("VIX curve", "Yahoo Finance", ("vix",), 1, "delayed; 9-day, 30-day, 3-month and VVIX", pages=("News",))
        miss = (self.kept["vix"].data or {}).get("failed")
        if miss and not vix["error"]:
            vix["note"] = f"{', '.join(miss)} did not answer on the last try"
        cal = self.part("results")
        got = [r for r in (results.view(self.events(), cal[0], self._now()) if self.github else cal[0] or [])]
        n = sum(r["status"] == "matched" for r in got)
        # results are read only when a release is due, so a quiet week is not "late"
        res = row("Release results", "Nasdaq.com", ("results",), None, f"{n} of {len(got)} releases matched this week" if got else "no High or Medium release out yet this week", True)
        return [vix, res,
                row("Treasury auctions", "TreasuryDirect", ("upcoming", "recent", "history"), 48, "notes, bonds, TIPS and floating-rate notes; bills left out"),
                row("Fed", "federalreserve.gov", ("press", "speeches", "meetings"), 48, "FOMC dates, policy releases, speeches"),
                row("Reverse repo", "NY Fed", ("rrp",), 6, "each business day, 1:15 PM ET"),
                row("Treasury cash (TGA)", "Treasury Fiscal Data", ("tga",), 6, "each business day, for the day before"),
                row("Fed balance sheet", "FRED", ("walcl",), 12, "weekly: Wednesday's level, out Thursday 4:30 PM ET", True)]
