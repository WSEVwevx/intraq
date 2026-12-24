"""Tradier's own trade tape, every night (notes/prompts/tradier.md step 6, "Tradier's own full tape, nightly").

For each of the last TAPE_DAYS trading days whose session is over, every contract the app fetched that traded that
day (the largest `volume` in that ET day's saved chain responses) gets one /markets/timesales tick call. The
responses are saved byte for byte with the rest (tradier_raw/, so the nightly archive keeps them for good).
Raw sample, 6 Dec 2026 (NDXP261207P23600000, Friday 4 Dec): series.data = [{"time": "2026-12-04T14:30:17" (UTC),
"timestamp": 1796394617022 (ms), "price": 1.03, "volume": 3}, ...]; the 5 ticks' volumes sum to 21, the chain's
`volume` for that day, and the last tick's timestamp is the chain's `trade_date`: a tick's volume is its own size.
Check (part of V13): per contract, the ticks' summed volume equals the chain's volume ("failed": contracts whose call
failed; "gone": expired contracts Tradier no longer served, counted apart).
SPX/SPXW also trade in Cboe's overnight session, which opens at 20:15 ET the evening before and counts in the next
day's volume: the window starts there (marketcal.option_trade_window). With a midnight start, 4 Dec 2026 matched for
only 92.8% of contracts, all the misses SPX/SPXW and short; the wider window matched SPXW261207P07350000 exactly
(4187, checked 6 Dec). Days fetched with the midnight window (no "window" key) get their mismatched contracts again.
A day's contract list is read when its tape is first fetched (the close + 30 min) and once more after the next
session's open, when its chain window is complete: contracts first seen later are fetched then, and the chain volumes
the check compares with grow to their final value. Read only at the close, 7 Dec 2026 missed 455 traded contracts and
compared 416 with a volume taken before the curb's last trades (343 of its 434 "mismatches"); 11 Dec was marked
"no chain" for good because the app restarted at 5:14 pm ET a few seconds before its first chain was saved.
An SPX or SPXW contract's chain volume starts again at 20:15 ET with the next session's trades, so only chains from before
that are compared with (_read). Until 24 Dec 2026 the later ones counted too: SPXW261224P07035000 had 74 traded on 22 Dec and
5,501 in the check, most of it the next night's, and a complete day never passed 98.1%.
Tradier stops serving an expired contract: on Monday 14 Dec 2026 every 11 Dec expiry answered HTTP 400 "symbol not
found" (on 7 Dec, the same evening, they were served). Such a contract is recorded "gone" at once, never as a network
failure: before, every one of them took three tries and five in a row ended each run, so the 11 Dec tape moved 5
contracts every 6 minutes and the 14 Dec tape never started. After GONE_AFTER of those answers for one expiry date with
none served, its other expired contracts are recorded gone without a call. Within a day the soonest expiries go first,
so a day's own expiries are fetched the same evening, while Tradier still has them.
Runs in the app's own thread on the shared rate limiter, never from 08:30 ET to 15 minutes after the close on a
trading day; resumes where it stopped (state file). Local only, when Tradier is on. Nothing here deletes anything.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from gexsys import atomic, marketcal
from gexpro.cloud_capture import CLOUD_RAW
from gexpro.tradier_archive import quiet_hours
from gexsys.providers import tradier, tradier_raw
from gexsys.providers.base import AuthError, ProviderError, ProviderUnavailable, RateLimiter, RateLimitError

log = logging.getLogger("gexpro.tradier_tape")

TAPE_DAYS = 5                     # Tradier serves ticks for 5 trading days (checked 6 Dec 2026)
READY_AFTER = timedelta(minutes=30)   # index options quote until 16:15: a day's tape is fetched from close + 30 min
SAVE_EVERY = 200                  # calls between state saves
TRIES = 3                         # a contract that fails this often is recorded as failed
IN_A_ROW = 5                      # this many failures in a row end the run (the network, not one contract)
TAPE_RATE = 55                    # a minute, on top of the shared 80: at least 25 a minute, and the burst, stay for the live map
ROOTS = {"NDX", "NDXP", "SPX", "SPXW", "QQQ", "SPY"}
FAMILY = {"NDX": ("NDX", "NDXP"), "QQQ": ("QQQ",), "SPX": ("SPX", "SPXW"), "SPY": ("SPY",)}
WINDOW = 2                        # 1 (no key): from midnight ET; 2: from Cboe's overnight open the evening before
TOO_BIG = b"toobigbody"           # in Tradier's HTTP 502 for an answer over about 88,000 trades: the day's most traded contracts
SPLITS = 10                       # halvings of one contract's day before that answer counts as a failure
REREAD_S = 3600                   # a day read before its last chains were here is read again at most this often (90 s of disk)
GONE_AFTER = 3                    # "symbol not found" answers for one expired expiry date before the rest are not asked
_OCC = re.compile(r"^[A-Z]+(\d{2})(\d{2})(\d{2})[CP]")


class SymbolNotFound(ProviderUnavailable):
    """Tradier's HTTP 400 "Invalid parameter, <symbol>: symbol not found": it does not know the contract (any more)."""


class _LastAnswer:
    """The provider's raw store, noting the last answer's status and first bytes, so the tape can tell "symbol not
    found" from another HTTP 400 without changing the provider (gexsys/providers/tradier.py is one of
    tools/verify_tradier.py RULE_FILES: the code behind the levels)."""

    def __init__(self, store):
        self.store, self.last, self.kept = store, None, None

    def save(self, underlying, path, params, status, headers, body, now=None):
        self.last = (status, bytes(body[:300]))
        self.kept = self.store.save(underlying, path, params, status, headers, body, now=now)      # None: not written
        return self.kept

    def __getattr__(self, name):
        return getattr(self.store, name)


def expiry(sym: str) -> Optional[date]:
    """The expiry date in an OCC option symbol (NDXP261211C26575000 -> 2026-12-11), or None."""
    m = _OCC.match(sym)
    try:
        return date(2000 + int(m[1]), int(m[2]), int(m[3])) if m else None
    except ValueError:
        return None


def ticks(body: dict) -> list:
    d = (body.get("series") or {}).get("data") if isinstance(body.get("series"), dict) else None
    return [] if d is None else d if isinstance(d, list) else [d]


def day_volume(seen: dict, d: date) -> dict:
    """What traded(seen=) noted, by product: {"SPX": {"volume", "zero": of it in contracts expiring on d, "through": the last
    expiry, "at": when the older of its newest same-day and newest later chains was read ("": one of them never was)}}."""
    of = {r: name for name, roots in FAMILY.items() for r in roots}
    out = {name: {"volume": 0, "zero": 0, "through": d.isoformat(), "at": min(seen["at"].get((name, same), "") for same in (True, False))}
           for name in FAMILY}
    for sym, v in seen["vol"].items():
        x, exp = out.get(of.get(re.match(r"[A-Z]*", sym).group())), expiry(sym)
        if x is None or exp is None:
            continue
        x["volume"] += v
        x["zero"] += v if exp == d else 0
        x["through"] = max(x["through"], exp.isoformat())
    return out


def too_early(st: dict, d: date) -> list:
    """The products without a chain of both kinds (expiring on d, and later) from after day d's close + 15 min (index and ETF
    options trade to 16:15): their volumes are not the whole day's."""
    need = (marketcal.rth_close_dt(d) + timedelta(minutes=15)).astimezone(timezone.utc).isoformat()
    return [name for name in FAMILY if ((st.get("odte") or {}).get(name) or {}).get("at", "") < need]


def zero_dte(st: Optional[dict], d: date) -> dict:
    """The share of day d's option volume that was in contracts expiring that day, by product, in contracts:
    {"day", "through": the last expiry counted, "roots": {"SPX": {"volume", "share"}, ...}}; {"day", "why"} when unknown.
    A product whose last chains are from before the close is left out, never shown as the day."""
    out, got = {"day": d.isoformat()}, (st or {}).get("odte")
    if not got or not any(x["volume"] for x in got.values()):
        return dict(out, why=(st or {}).get("why") or "that day's option volumes have not been read yet")
    early = too_early(st, d)
    rows = {n: x for n, x in got.items() if x["volume"] and n not in early}
    if not rows:
        return dict(out, why="not every option chain was saved again after that day's close, so its volumes are not complete")
    return dict(out, through=max(x["through"] for x in rows.values()),
                roots={n: {"volume": round(x["volume"]), "share": round(x["zero"] / x["volume"], 4)} for n, x in rows.items()})


def next_session(d: date) -> date:
    x = d + timedelta(days=1)
    while not marketcal.is_trading_day(x):
        x += timedelta(days=1)
    return x


def traded(raw_root: Path, day: date, seen: Optional[dict] = None) -> dict:
    """{option symbol: (underlying folder, chain volume)} for contracts with volume > 0 in the chain responses saved
    from that day's open to the next session's open: evening, night and weekend chains still carry that day's volume
    (the app first saved Tradier chains on Sunday 6 Dec, so Friday 4 Dec's volumes are in Sunday's folder). The
    largest volume seen counts.
    From the next session's overnight open (20:15 ET the evening before it) a chain can already carry that session's
    volume (SPXW 7390 call of 21 Dec 2026: 2,058 on Friday evening, 333 on Sunday night, 3,745 on Monday at 9:20). The
    contract list keeps those chains, as it always has; `seen`, when given ({"vol": {}, "at": {}}, for day_volume()), stops
    there: the largest volume of each contract and the newest chain's time by (product, expires that day)."""
    start, end = marketcal.rth_open_dt(day), marketcal.rth_open_dt(next_session(day))
    overnight, of = marketcal.option_trade_window(next_session(day))[0], {r: name for name, roots in FAMILY.items() for r in roots}
    folders, x = [], day
    while x <= end.date():
        folders.append(x.strftime("%Y%m%d"))
        x += timedelta(days=1)
    out: dict = {}
    for under in sorted(p for p in raw_root.iterdir() if p.is_dir()) if raw_root.exists() else []:
        for name in folders:
            folder = under / name
            for f in sorted(folder.glob("*.gz")) if folder.exists() else []:
                try:
                    head, body = tradier_raw.read(f)
                    if body is None and head.get("same_as"):
                        body = tradier_raw.read(folder / head["same_as"])[1]
                    at = datetime.fromisoformat(head["fetched_at"])
                except Exception:         # noqa: BLE001 - an unreadable file is the archive's to flag
                    continue
                if body is None or head.get("status") != 200 or not head.get("path", "").endswith("/options/chains")                         or not start <= at < end:
                    continue
                rows = ((json.loads(body).get("options") or {}).get("option")) or []
                for o in (rows if isinstance(rows, list) else [rows]) if seen is not None and at < overnight else []:
                    exp = expiry(o["symbol"])
                    if o.get("root_symbol") in ROOTS and exp:
                        key = (of[o["root_symbol"]], exp == day)
                        seen["at"][key] = max(seen["at"].get(key, ""), at.astimezone(timezone.utc).isoformat())
                        if (o.get("volume") or 0) > seen["vol"].get(o["symbol"], 0):
                            seen["vol"][o["symbol"]] = o["volume"]
                for o in rows if isinstance(rows, list) else [rows]:
                    v = o.get("volume") or 0
                    if v > 0 and o.get("root_symbol") in ROOTS and v > out.get(o["symbol"], ("", 0))[1]:
                        out[o["symbol"]] = (under.name, v)
    return out


def refused(raw_root: Path, day: date) -> bool:
    """Whether Tradier refused the key (HTTP 401/403) on a call saved in `day`'s chain window (traded())."""
    start, end = marketcal.rth_open_dt(day), marketcal.rth_open_dt(next_session(day))
    x = start.date()
    while x <= end.date():
        for under in sorted(p for p in raw_root.iterdir() if p.is_dir()) if raw_root.exists() else []:
            for f in sorted((under / x.strftime("%Y%m%d")).glob("*.gz")):
                try:
                    head = tradier_raw.read(f)[0]
                    if head.get("status") in (401, 403) and start <= datetime.fromisoformat(head["fetched_at"]) < end:
                        return True
                except Exception:         # noqa: BLE001 - an unreadable file is the archive's to flag
                    continue
        x += timedelta(days=1)
    return False


def settles(d: date) -> datetime:
    """When day d's chain window (traded()) is complete: the next session's open."""
    return marketcal.rth_open_dt(next_session(d))


class _Both:
    """The tape's own cap first, then the shared budget every Tradier caller uses: the tape yields to the workers."""
    own = RateLimiter(TAPE_RATE)

    def wait(self) -> None:
        self.own.wait()
        tradier._SHARED.wait()


class TradierTape:
    name = "tradier_tape"

    def __init__(self, base: Path, provider: Optional[tradier.TradierProvider] = None,
                 clock: Callable[[], float] = time.time, wait: Callable[[], bool] = lambda: False):
        self.base = Path(base)
        # True until the app's first cloud pull since it started: a day the PC was off is read only once its captures'
        # chains are here (a first read after the next open settles the day's contract list for good)
        self.wait = wait
        self.raw_root = self.base / "tradier_raw"
        self.cloud_root = self.base / CLOUD_RAW      # the cloud captures' responses, for days this PC was off
        self.provider = provider
        self.clock = clock
        self.state_path = self.base / "tradier_tape.json"
        self.state = self._load()
        self.started = False
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def _load(self) -> dict:
        try:
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
            for st in state.get("days", {}).values():
                if (st.get("check") or {}).get("failed", 0) < 0:          # 18 Dec 2026, saved with a contract counted twice
                    st["check"] = self._check(st)
            return state
        except (OSError, ValueError):
            return {"days": {}, "last_ok": None, "error": None}

    def _save(self) -> None:
        atomic.write_text(self.state_path, json.dumps(self.state, separators=(",", ":"), sort_keys=True))

    # ------------------------------------------------------------------------------------------- when
    quiet = staticmethod(quiet_hours)     # 08:30 ET to the close + 15 min on a trading day: no tape

    def busy(self) -> bool:
        """Keeps the app up (gexpro/server.py watch_idle) while the tape runs or a day in Tradier's window is still
        unfinished and the last run did not fail."""
        if self._lock.locked():
            return True
        if not self.started or self.state.get("error"):
            return False
        now = datetime.now(timezone.utc)
        if self.quiet(now):
            return False
        final = ("done", "missed", "no chain")
        days = [(d, self.state["days"].get(d.isoformat(), {})) for d in self.window(now)]
        return any(st.get("status") not in final or ("want" in st and not st.get("settled") and now >= settles(d))
                   for d, st in days)

    @staticmethod
    def window(now: datetime) -> list[date]:
        """The trading days Tradier still serves ticks for (the last TAPE_DAYS, today included), oldest first,
        whose session is over."""
        d = now.astimezone(marketcal.NY).date()
        days = []
        while len(days) < TAPE_DAYS:
            if marketcal.is_trading_day(d):
                days.append(d)
            d -= timedelta(days=1)
        return [x for x in reversed(days) if now >= marketcal.rth_close_dt(x) + READY_AFTER]

    # ------------------------------------------------------------------------------------------- work
    def run_once(self, now: Optional[datetime] = None, max_calls: Optional[int] = None) -> dict:
        """Fetch what is missing for every day in the window, oldest first, until done, quiet hours or max_calls."""
        now = now or datetime.fromtimestamp(self.clock(), timezone.utc)
        calls, in_a_row = 0, 0
        not_found, served = {}, set()                  # by expiry date, this run: "symbol not found" answers, any served
        with self._lock:
            try:
                in_window = {d.isoformat() for d in self.window(now)}
                for key, st in self.state["days"].items():            # out of Tradier's window and not finished
                    if key not in in_window and st.get("status") == "partial":
                        st.update(status="missed", why=f"older than Tradier's {TAPE_DAYS}-day tick window")
                # first every day's contracts that expire today or earlier (Tradier may soon stop serving them), then
                # the rest: 11 Dec's 16,700 live-expiry contracts would otherwise hold 14 Dec's own expiries for hours
                for urgent, d in [(u, x) for u in (True, False) for x in self.window(now)]:
                    key = d.isoformat()
                    st = self.state["days"].setdefault(key, {"status": "partial", "done": {}, "window": WINDOW, "split": True})
                    if st.get("window") != WINDOW and st["status"] in ("done", "partial"):
                        self._requeue(st)
                    if not st.get("split") and st["status"] in ("done", "partial"):
                        self._ask_in_parts(st)
                    if "want" in st and not st.get("settled") and now >= settles(d) and st["status"] != "missed":
                        self._settle(st, self._read(st, d))
                        if st["status"] == "no chain":
                            st["why"] = self._why_none(d)
                    elif "want" in st and not st.get("settled") and d == self.window(now)[-1] and too_early(st, d) \
                            and self.clock() - st.get("read_at", 0) >= REREAD_S:
                        # the newest day was read before a chain from after its close was here (the PC was off at the
                        # close, or the day was kept before "odte" was): its volumes are not the full day's yet
                        self._settle(st, self._read(st, d), final=False)
                    if st["status"] in ("done", "missed", "no chain"):
                        continue
                    if "want" not in st:
                        st["want"] = {s: [u, v] for s, (u, v) in self._read(st, d).items()}
                        st["settled"] = now >= settles(d)
                    if not st["want"]:
                        st.update(status="no chain", why=self._why_none(d))
                        continue
                    for sym, (under, vol) in sorted(st["want"].items(), key=lambda kv: (expiry(kv[0]) or date.max, kv[0])):
                        if sym in st["done"]:
                            continue
                        exp = expiry(sym)
                        today = datetime.fromtimestamp(self.clock(), timezone.utc).astimezone(marketcal.NY).date()
                        if urgent and (exp is None or exp > today):
                            continue
                        expired = exp is not None and exp < today
                        if expired and exp not in served and not_found.get(exp, 0) >= GONE_AFTER:
                            st["done"][sym] = [None, None, vol]                  # gone: Tradier no longer has it
                            st["gone"] = st.get("gone", 0) + 1
                            continue
                        if self._stop.is_set() or self.quiet(datetime.fromtimestamp(self.clock(), timezone.utc)) \
                                or (max_calls is not None and calls >= max_calls):
                            self._save()
                            return dict(self.state)
                        calls += 1
                        try:
                            st["done"][sym] = self._fetch(sym, under, d, vol)
                            in_a_row = 0
                            served.add(exp)
                        except (AuthError, RateLimitError):
                            raise
                        except SymbolNotFound as e:
                            if not expired:                                 # a live contract: an ordinary failure
                                in_a_row = self._failed(st, sym, vol, in_a_row, e)
                            else:                                           # expired and no longer served: not retried
                                st["done"][sym] = [None, None, vol]
                                st["gone"] = st.get("gone", 0) + 1
                                not_found[exp] = not_found.get(exp, 0) + 1
                                in_a_row = 0
                        except ProviderError as e:
                            in_a_row = self._failed(st, sym, vol, in_a_row, e)
                        if calls % SAVE_EVERY == 0:
                            self._save()
                    if all(sym in st["done"] for sym in st["want"]):
                        st["status"] = "done"
                        st["check"] = self._check(st)
                self.state["error"] = None
                self.state["last_ok"] = datetime.now(timezone.utc).isoformat()
            except (AuthError, RateLimitError, ProviderError, OSError) as e:
                log.warning("tradier tape: %s", e)
                self.state["error"] = f"{type(e).__name__}: {e}"[:300]
            self._save()
            return dict(self.state)

    def zero_dte(self, d: date) -> dict:
        """Day d's 0DTE share of the option volume, from the volumes this component already keeps."""
        return zero_dte(self.state["days"].get(d.isoformat()), d)

    @staticmethod
    def _failed(st: dict, sym: str, vol: float, in_a_row: int, e: Exception) -> int:
        """One failed try: TRIES of them record the contract as failed; IN_A_ROW in a row end the run."""
        fails = st.setdefault("fail", {})
        fails[sym] = fails.get(sym, 0) + 1
        if fails[sym] >= TRIES:
            st["done"][sym] = [None, None, vol]          # recorded as failed, not retried
        in_a_row += 1
        if in_a_row >= IN_A_ROW:
            raise ProviderError(f"{IN_A_ROW} tick calls failed in a row; last: {e}") from e
        return in_a_row

    def _read(self, st: dict, d: date) -> dict:
        """_traded(), noting the time and the day's volume by product."""
        seen: dict = {"vol": {}, "at": {}}
        st["read_at"] = self.clock()
        out = self._traded(d, seen)
        for s, (u, _) in out.items():
            if re.match(r"[A-Z]*", s).group() in marketcal.GTH_ROOTS:
                out[s] = (u, seen["vol"].get(s, 0))       # 0: seen only in chains of the next session's night
        st["odte"] = day_volume(seen, d)
        return out

    def _traded(self, d: date, seen: Optional[dict] = None) -> dict:
        """traded() over this PC's own chains and the cloud captures' (the larger volume of a contract counts): a day
        the PC was off still gets its tape when the PC is back within TAPE_DAYS."""
        out = traded(self.raw_root, d, seen)
        for s, (u, v) in traded(self.cloud_root, d, seen).items():
            if v > out.get(s, ("", 0))[1]:
                out[s] = (u, v)
        return out

    def _why_none(self, d: date) -> str:
        return ("Tradier refused the key that day, so no chain was saved" if refused(self.raw_root, d)
                else "no Tradier chain was saved on this PC that day")

    def _settle(self, st: dict, seen: dict, final: bool = True) -> None:
        """The day's chain window is complete (final), or a later chain of it arrived: add the contracts first seen since,
        and raise each chain volume to its final value (a fetched contract's ticks were complete already: they are
        fetched after the close)."""
        for s, (u, v) in seen.items():
            old = st["want"].get(s)
            if old is None or v != old[1]:
                st["want"][s] = [u, v]
                if s in st["done"] and st["done"][s][0] is not None:
                    st["done"][s][2] = v
        st["settled"] = st.get("settled") or final
        new = [s for s in st["want"] if s not in st["done"]]
        if new:
            st.pop("why", None)
            st.pop("check", None)
            st.update(status="partial", added=len(new))
        elif st["status"] == "done":
            st["check"] = self._check(st)

    @staticmethod
    def _requeue(st: dict) -> None:
        """A day fetched with the midnight window: its contracts whose ticks did not sum to the chain's volume are
        fetched again with the overnight one (the old responses stay in the raw files)."""
        redo = [s for s, x in st["done"].items() if x[0] is None or x[1] != x[2]]
        for s in redo:
            del st["done"][s]
        st.pop("fail", None)
        st.pop("check", None)
        st.pop("gone", None)
        st.update(status="partial", window=WINDOW, redone=len(redo))

    @staticmethod
    def _ask_in_parts(st: dict) -> None:
        """A day fetched before 24 Dec 2026, when an answer too big for Tradier counted as a failure after three tries: its
        failed contracts are asked for once more, now in parts."""
        st["split"] = True
        redo = [s for s, x in st["done"].items() if x[0] is None and s in st.get("fail", {})]
        if redo:
            for s in redo:
                del st["done"][s]
            for k in ("fail", "check"):
                st.pop(k, None)
            st["status"] = "partial"

    def _fetch(self, sym: str, under: str, d: date, chain_vol: float) -> list:
        """[ticks, summed volume, chain volume]."""
        p = self.provider or tradier.TradierProvider(raw=tradier_raw.RawStore(self.raw_root), limiter=_Both())
        self.provider = p
        p.retry_wait_s = ()                   # the tape counts its own tries (TRIES, IN_A_ROW): one call per try
        p._under = under                      # the raw folder: the contract's underlying
        if p.raw is not None and not isinstance(p.raw, _LastAnswer):
            p.raw = _LastAnswer(p.raw)
        t = self._trades(p, sym, *marketcal.option_trade_window(d))
        return [len(t), sum(x.get("volume") or 0 for x in t), chain_vol]

    def _trades(self, p, sym: str, start: datetime, end: datetime, left: int = SPLITS) -> list:
        """The contract's trades from start up to end. Where the answer is too big for Tradier, its two halves: up to the
        middle, and from it (checked 24 Dec 2026 on that day's four largest contracts: no trade in both parts, and their sizes
        sum to the chain's volume exactly). The middle is of the time already past: Tradier refuses a start in the future."""
        try:
            body = p._get("/markets/timesales", symbol=sym, interval="tick", start=start.strftime("%Y-%m-%d %H:%M"),
                          end=end.strftime("%Y-%m-%d %H:%M"), session_filter="all")
        except ProviderUnavailable as e:
            last = p.raw.last if p.raw is not None else None
            if last and last[0] == 400 and b"symbol not found" in last[1].lower():
                raise SymbolNotFound(f"HTTP 400 from Tradier: {last[1].decode('utf-8', 'replace').strip()[:120]}") from e
            now = datetime.fromtimestamp(self.clock(), timezone.utc)
            mid = (start + (min(end, now) - start) / 2).replace(second=0, microsecond=0)
            if last and last[0] == 502 and TOO_BIG in last[1].lower() and left and start < mid < end:
                return self._trades(p, sym, start, mid, left - 1) + self._trades(p, sym, mid, end, left - 1)
            raise
        if p.raw is not None and p.raw.kept is None:
            raise ProviderError("Tradier's answer could not be written to this disk, so it does not count as fetched")
        return ticks(body)

    @staticmethod
    def _check(st: dict) -> dict:
        got = [x for x in st["done"].values() if x[0] is not None]
        n = len(got)
        known = [(v, c) for _, v, c in got if c]          # 0: no chain of that day carried it, nothing to compare with
        equal = sum(1 for v, c in known if v == c)
        vol = sum(c or 0 for _, _, c in st["done"].values())
        # from the contracts' own marks: the running count took one that was asked for again as two (18 Dec 2026)
        failed = sum(x[0] is None and st.get("fail", {}).get(s, 0) >= TRIES for s, x in st["done"].items())
        gone = len(st["done"]) - n - failed
        if gone:
            st["gone"] = gone
        else:
            st.pop("gone", None)
        return {"n": n, "failed": failed, "gone": gone, "equal": equal,
                "lost": round(sum(c or 0 for v, _, c in st["done"].values() if v is None) / vol, 4) if vol else 0,
                "share": round(equal / len(known), 4) if known else None,
                "ticks": sum(t for t, _, _ in got)}

    # ------------------------------------------------------------------------------------------- app component
    def routes(self) -> dict:
        return {}

    def start(self) -> None:
        if tradier.why_not_here() or not tradier.enabled():
            return
        self.started = True

        def loop():
            while not self._stop.wait(120):
                try:
                    self.step()
                except Exception:          # noqa: BLE001 - the loop must outlive any error
                    log.exception("tradier tape loop")
        threading.Thread(target=loop, daemon=True, name="tradier-tape").start()

    def step(self, now: Optional[datetime] = None) -> bool:
        """One turn of the loop: run_once, unless in quiet hours or waiting for the first cloud pull. True if it ran."""
        if self.quiet(now or datetime.now(timezone.utc)) or self.wait():
            return False
        self.run_once()
        return True

    def stop(self) -> None:
        self._stop.set()

    def build_static(self, data, state) -> dict:
        return {}

    def sources(self) -> list:
        if not self.started:
            return []
        days = dict(self.state.get("days", {}))
        done = sorted(k for k, v in days.items() if v.get("status") == "done")
        missed = sorted(k for k, v in days.items() if v.get("status") == "missed")
        no_chain = sorted(k for k, v in days.items() if v.get("status") == "no chain")
        part = {k: v for k, v in days.items() if v.get("status") == "partial"}
        last = days[done[-1]]["check"] if done else None
        lost = f"missed (older than Tradier's {TAPE_DAYS}-day window): {', '.join(missed[-5:])}"
        detail = (f"{len(done)} days complete" + (f"; last {done[-1]}: {last['n']} contracts, {last['ticks']} trades, "
                                                  f"tick sizes sum to the chain's volume for {last['share']:.1%}"
                                                  if last and last["share"] is not None else "")
                  + "".join(f"; {k}: {len(v['done'])} of {len(v.get('want', {}))} fetched" for k, v in sorted(part.items()))
                  + "".join(f"; {k}: {v['gone']:,} contracts had expired and Tradier no longer serves their trades"
                            + (f", {c['lost']:.0%} of the day's volume" if c.get("lost") and not c.get("failed") else "")
                            for k, v, c in ((k, v, v.get("check") or {}) for k, v in sorted(days.items())) if v.get("gone"))
                  + "".join(f"; {k}: Tradier gave no trades for {c['failed']:,} contracts" + (f", {c['lost']:.0%} of the day's volume" if c.get("lost") else "")
                            for k, c in ((k, v.get("check") or {}) for k, v in sorted(days.items())) if c.get("failed"))
                  + (f"; no chain saved: {', '.join(k + (' (Tradier refused the key)' if 'refused' in days[k].get('why', '') else '') for k in no_chain[-5:])}" if no_chain else "")
                  + (f"; {lost}" if missed else "")
                  + ". Every trade of every contract the app fetches, from Tradier's timesales, each night; kept for good")
        note = None
        gone = {k: v["gone"] for k, v in sorted(days.items()) if v.get("gone")}
        if done and done[-1] in gone:        # the newest finished day lost trades: look. Older losses stay in the detail
            note = f"trades lost: {done[-1]} {gone[done[-1]]:,} contracts (expired before the tape reached them)"
        elif last and last.get("failed"):
            note = (f"trades lost: {done[-1]} {last['failed']:,} contracts" + (f", {last['lost']:.0%} of the day's volume" if last.get("lost") else "")
                    + " (Tradier gave no answer for them)")
        elif missed and (not done or missed[-1] > done[-1]):
            note = lost
        elif last and last["share"] is not None and last["share"] < 0.99:
            note = f"tick sizes match the chain's volume for only {last['share']:.1%} of contracts"
        return [{"name": "Tradier trade tape (nightly)", "provider": "Tradier /markets/timesales (your key, this PC only)",
                 "pages": [], "last_ok": self.state.get("last_ok"), "error": self.state.get("error"),
                 "fresh_h": 96, "detail": detail, "note": note}]
