"""Every expiry the levels leave out, saved about hourly in the cash session (the owner, 22 Dec 2026: "Save every expiry.
Near ones at today's pace, far ones about hourly").

The engine reads options that expire within `max_dte` days (45). Tradier lists expiries out to 2032, and a quote that was
never saved is gone. This component asks for the rest, NDX and QQQ, SPX and SPY, and only saves the answers: nothing here
reaches a level, a page or the paste. Checked 22 Dec 2026: 158 expirations listed, 83 of them later than 45 days.

  when      marketcal: 10 minutes after the open, then hourly, the last one at least 15 minutes before the close
            (9:40 AM to 3:40 PM ET, 7 a day; 4 on a 1 PM close). An app started late takes the newest missed slot at once,
            and never an older one: the quotes would be today's, not that hour's.
  pace      FAR_RATE a minute, inside the shared 90 every Tradier caller queues for: a call here can hold one of the
            levels' back by up to 0.7 s. A sweep takes about 10 minutes; each answer carries its own time, and each index its own quote at its start.
  where     tradier_raw_far/{NDX,SPX}/{ET day}/, byte for byte (tradier_raw.RawStore). Its own folder: the nightly tape asks
            for the trades of every contract it finds in tradier_raw/, and the replays take that folder for the levels' own
            passes. The nightly archive packs it as {NDX,SPX}_FAR (gexpro/tradier_archive.py).
  failures  one that does not answer is asked again at the end of the sweep; what is still missing is named in Data health
            and stays missing. FAILS_IN_A_ROW, a refused key or MAX_SWEEP (the PC slept) ends the sweep; a sweep that did
            not finish is started again after RETRY, TRIES times in all.
Local only, when Tradier is on. Nothing here deletes anything.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from gexsys import atomic, marketcal
from gexsys.providers import tradier, tradier_raw
from gexsys.providers.base import AuthError, ProviderError, RateLimiter
from gexsys.providers.common import ETF_FOR

log = logging.getLogger("gexpro.far_chain")

FOLDER = "tradier_raw_far"
FIRST = timedelta(minutes=10)            # after the open: the open's own passes come first
EVERY = timedelta(hours=1)
LAST = timedelta(minutes=15)             # no slot later than this before the close
FAR_RATE = 8                             # a minute
FAILS_IN_A_ROW = 5                       # the network, not one expiry
LATE = timedelta(minutes=30)             # a slot this old without a finished sweep is late in Data health
KEEP_DAYS = 60                           # days of sweep records in the state file (the answers themselves are kept for good)
TICK_S = 20
RETRY = timedelta(minutes=5)             # an unfinished sweep (network, restart, sleep) is started again this long after it began
TRIES = 3                                # sweeps started for one slot
MAX_SWEEP = timedelta(minutes=45)        # the rest of a sweep this old (the PC slept) would not be that hour's quotes


def slots(d: date) -> list[datetime]:
    """The sweep times of a trading day (ET); [] on any other day."""
    if not marketcal.is_trading_day(d):
        return []
    out, t, end = [], marketcal.rth_open_dt(d) + FIRST, marketcal.rth_close_dt(d) - LAST
    while t <= end:
        out.append(t)
        t += EVERY
    return out


def later(listed: list[str], today: date, max_dte: float) -> list[str]:
    """The expirations the levels do not ask for: exactly those gexsys/providers/tradier.py _chain leaves out as too far."""
    return [d for d in listed if (date.fromisoformat(d) - today).days > max_dte]


class _Pace:
    """This component's own pace first, then the queue every Tradier caller shares."""
    def __init__(self):
        self.own = RateLimiter(FAR_RATE)

    def wait(self) -> None:
        self.own.wait()
        tradier._SHARED.wait()


class FarChain:
    name = "far_chain"

    def __init__(self, base: Path, max_dte: dict, provider: Optional[tradier.TradierProvider] = None,
                 clock: Callable[[], float] = time.time):
        """max_dte: {"NDX": 45, "SPX": 45}, each market's own setting (configs/free_*.json)."""
        self.base = Path(base)
        self.max_dte = dict(max_dte)
        self.provider = provider
        self.clock = clock
        self.state_path = self.base / "far_chain.json"
        self.state = self._load()
        self.started = False
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def _load(self) -> dict:
        try:
            st = json.loads(self.state_path.read_text(encoding="utf-8"))
            return st if isinstance(st.get("days"), dict) else {"days": {}}
        except (OSError, ValueError, AttributeError):
            return {"days": {}}

    def _save(self) -> None:
        for d in sorted(self.state["days"])[:-KEEP_DAYS]:
            del self.state["days"][d]
        atomic.write_text(self.state_path, json.dumps(self.state, indent=1, sort_keys=True))

    def _now(self) -> datetime:
        return datetime.fromtimestamp(self.clock(), timezone.utc)

    # ------------------------------------------------------------------------------------------- when
    def due(self, now: datetime) -> Optional[datetime]:
        """The newest slot at or before now that has no finished sweep, while the session is open; else None."""
        if marketcal.session_state(now) != "RTH":
            return None
        d = now.astimezone(marketcal.NY).date()
        past = [t for t in slots(d) if t <= now]
        if not past:
            return None
        r = self.state["days"].get(d.isoformat(), {}).get(f"{past[-1]:%H:%M}")
        if r and (r.get("finished") or r.get("tries", 1) >= TRIES or now - datetime.fromisoformat(r["started"]) < RETRY):
            return None
        return past[-1]

    def busy(self) -> bool:
        """Keeps the app up (gexpro/server.py watch_idle) while a sweep runs."""
        return self._lock.locked()

    # ------------------------------------------------------------------------------------------- work
    def _client(self) -> tradier.TradierProvider:
        if self.provider is None:
            self.provider = tradier.TradierProvider(raw=tradier_raw.RawStore(self.base / FOLDER), limiter=_Pace())
        return self.provider

    @staticmethod
    def _kept(p: tradier.TradierProvider, call: Callable, *a, **kw):
        """call()'s answer, once it is on disk: one that could not be written is a failure, since saving is all this does."""
        bad = p.raw.failed
        out = call(*a, **kw)
        if p.raw.failed != bad:
            raise ProviderError(f"not saved: {p.raw.last_error}")
        return out

    def _ask(self, p: tradier.TradierProvider, sym: str, exp: str) -> int:
        """One expiry's chain, asked for and saved; the number of contracts in it."""
        body = self._kept(p, p._get, "/markets/options/chains", symbol=sym, expiration=exp, greeks="true")
        return len(tradier._list((body.get("options") or {}).get("option")))

    def sweep(self, slot: datetime) -> dict:
        """Every later expiry of both markets once. Returns the sweep's record, kept in the state file under its slot."""
        with self._lock:
            p, today = self._client(), slot.astimezone(marketcal.NY).date()
            days, hm = self.state["days"].setdefault(today.isoformat(), {}), f"{slot.astimezone(marketcal.NY):%H:%M}"
            rec = {"started": self._now().isoformat(), "finished": None, "want": 0, "saved": 0, "contracts": 0, "missing": {},
                   "tries": (days.get(hm) or {}).get("tries", 0) + 1}
            days[hm] = rec                                # written before the first call: a crash counts as a try
            self._save()
            try:
                self._run(p, today, rec)
                rec["finished"] = self._now().isoformat()
            except ProviderError as e:                    # the key, no answers, too slow: due() starts it again
                rec["error"] = str(e)[:200]
            except Exception as e:                        # noqa: BLE001 - shown in Data health, never raised into the loop
                log.exception("far chain sweep")
                rec["error"] = f"{type(e).__name__}: {e}"[:200]
            self._save()
            return rec

    def _jobs(self, p: tradier.TradierProvider, under: str, sym: str, today: date, rec: dict) -> Optional[list]:
        """What to ask for one symbol, counted in the record; None (and named as missing) when its list did not come."""
        p._under, what = under, f"{sym} list of expirations"
        try:
            listed = self._kept(p, p.expirations, sym, self._now())
            if not listed:
                raise ProviderError("Tradier listed no expirations")
        except AuthError:
            raise
        except ProviderError as e:                        # the other symbols are still saved
            rec["missing"][what] = str(e)[:120]
            return None
        rec["missing"].pop(what, None)
        out = [(under, sym, d) for d in later(listed, today, self.max_dte[under])]
        rec["want"] += len(out)
        return out

    def _run(self, p: tradier.TradierProvider, today: date, rec: dict) -> None:
        again, unlisted, row = [], [], 0
        jobs, symbols = [], [(u, s) for u in sorted(self.max_dte) for s in (u, ETF_FOR[u])]
        for under, sym in symbols:
            p._under = under
            if sym == under:                              # the prices these chains go with, in the same folder
                try:
                    self._kept(p, p.quotes, under, ETF_FOR[under])
                except AuthError:
                    raise
                except ProviderError as e:                # the chains are worth saving without it: the levels save it too
                    rec["missing"][f"{under} price"] = str(e)[:120]
            new = self._jobs(p, under, sym, today, rec)
            if new is None:
                unlisted.append((under, sym))
            else:
                jobs += new
        if not jobs:
            raise ProviderError("no list of expirations: " + "; ".join(sorted(set(rec["missing"].values())))[:150])
        for last, todo in ((False, jobs), (True, again)):
            for under, sym in unlisted if last else ():   # a list that did not come is asked again too
                todo += self._jobs(p, under, sym, today, rec) or []
            for under, sym, exp in todo:
                if self._stop.is_set():
                    raise ProviderError("the app stopped during the sweep")
                if self._now() - datetime.fromisoformat(rec["started"]) > MAX_SWEEP:
                    raise ProviderError("it took too long (this PC slept?)")
                p._under = under
                try:
                    n = self._ask(p, sym, exp)
                except AuthError:
                    raise
                except ProviderError as e:
                    row += 1
                    rec["missing"][f"{sym} {exp}"] = str(e)[:120]
                    if row == FAILS_IN_A_ROW and not last:       # the second pass holds only the ones that failed
                        raise ProviderError(f"{FAILS_IN_A_ROW} expiries in a row did not answer ({e})") from e
                    if not last:
                        again.append((under, sym, exp))
                    continue
                row = 0
                rec["missing"].pop(f"{sym} {exp}", None)
                rec["saved"] += 1
                rec["contracts"] += n

    # ------------------------------------------------------------------------------------------- app component
    def routes(self) -> dict:
        return {}

    def start(self) -> None:
        if tradier.why_not_here() or not tradier.enabled():
            return
        self.started = True

        def loop():
            while not self._stop.wait(TICK_S):
                try:
                    slot = self.due(self._now())
                    if slot:
                        self.sweep(slot)
                except Exception:          # noqa: BLE001 - the loop must outlive any error
                    log.exception("far chain loop")
        threading.Thread(target=loop, daemon=True, name="far-chain").start()

    def stop(self) -> None:
        self._stop.set()

    def build_static(self, data, state) -> dict:
        return {}

    def sources(self) -> list:
        return [self.row(self._now())] if self.started else []

    def row(self, now: datetime) -> dict:
        """The Data health row: the newest sweep, today's count against the calendar, what is missing."""
        d = now.astimezone(marketcal.NY).date()
        # (day, slot, record), oldest first; a slot is stored as "HH:MM" ET and read as a trader reads it
        recs = [(day, hm, r) for day, x in sorted(self.state["days"].items()) for hm, r in sorted(x.items())]
        said = lambda x: marketcal.slot_text(f"{x[0]} {x[1]}") + " ET"
        done = [x for x in recs if x[2].get("finished")]
        today = {hm: r for day, hm, r in recs if day == d.isoformat()}
        past = [t for t in slots(d) if t <= now]
        got = sum(bool(r.get("finished")) for r in today.values())
        error = note = None
        newest = recs[-1][2] if recs else None
        if newest and newest.get("error"):
            error = f"the {said(recs[-1])} sweep stopped after {newest['saved']} of {newest['want']}: {newest['error']}"
        elif past and marketcal.session_state(now) == "RTH" and now - past[-1] > LATE \
                and not (today.get(f"{past[-1]:%H:%M}") or {}).get("finished"):
            error = f"the {marketcal.clock(past[-1])} ET sweep has not finished"
        elif newest and newest.get("finished") and newest["missing"]:
            k = sorted(newest["missing"])
            note = f"{len(k)} missing at {said(recs[-1])}: {', '.join(k[:3])}{' ...' if len(k) > 3 else ''}"
        elif newest and not newest.get("finished") and not self.busy():
            note = f"the {said(recs[-1])} sweep was cut off after {newest['saved']} of {newest['want']}"
        detail = []
        if done:
            r = done[-1][2]
            detail.append(f"last sweep {said(done[-1])}: {r['saved']} of {r['want']} expiries, {r['contracts']:,} contracts")
        if past:
            detail.append(f"today {got} of {len(past)} sweeps so far")
        if not recs:
            detail.append("the first sweep runs 10 minutes after the next open")
        detail.append("saved for later study; no level uses them")
        return {"name": "Tradier later expiries (saved hourly)", "provider": "Tradier options chains (your key, this PC only)",
                "pages": [], "last_ok": done[-1][2]["finished"] if done else None, "error": error, "fresh_h": 96,
                "note": note or (None if recs else "waiting for the first sweep"), "detail": "; ".join(detail)}
