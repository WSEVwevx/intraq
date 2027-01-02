"""Tradier market data: a full quoted NDX / SPX chain, on this PC only (owner, 5 Dec 2026: "Yes, local only").

The owner's own Tradier brokerage account. Read-only: only GET /v1/markets/... is ever called (and the market stream's own
session, gexpro/trade_stream.py), never an order, account or trading endpoint. The token is read from %USERPROFILE%/.tradier_key (or $TRADIER_KEY) and never logged, printed,
committed or put in a URL. Never on GitHub's servers, in the hosted build or the archive (why_not_here): Tradier data
stays off the public site, the archive and every git branch.

Endpoints (docs.tradier.com/brokerage-api/market-data, read 5 Dec 2026; field names from a live response that day):
  GET /v1/markets/quotes?symbols=NDX,QQQ        last, bid, ask, trade_date (ms), prevclose
  GET /v1/markets/options/expirations?symbol=NDX&includeAllRoots=true
  GET /v1/markets/options/chains?symbol=NDX&expiration=YYYY-MM-DD&greeks=true
      one row per contract: symbol, root_symbol, option_type, strike, expiration_date, contract_size, bid, ask, last,
      volume, open_interest, bid_date / ask_date / trade_date (ms), greeks {delta, gamma, mid_iv, smv_vol, updated_at}

What the docs say, and what follows from it:
  * Options are real-time on a brokerage account (sandbox: 15-minute delayed). The response doesn't say which, so each
    snapshot measures it: the median age of the near-the-money quotes' bid_date at fetch time (FRESH_S).
  * Greeks and IV (ORATS) update once an hour from about 10:15 ET: older than the quotes. So a contract with a two-sided
    quote gets no IV here and the engine solves one from the live mid at the current price (configs: recompute_greeks
    "always"); ORATS' mid_iv is kept only for a contract without a usable quote. Vendor gamma is never used.
  * NDX is a Tradier-derived value (the docs: "NDX, RUT, and COMP are derived values"); its quote has no time.
  * Rate limits come back as HTTP 400 with "Quota Violation" in the body; requests are paced under RATE_PER_MIN.
  * Open interest is the OCC's from the previous close (end of day), as with every source.
  * Tiers (notes/prompts/tradier.md step 3): expiries 0-NEAR_DTE days out are fetched on every refresh (TIER_RTH_S in
    the session), later ones at least every FAR_S, a few on each pass, the expirations list once per ET day. Measured 6 Dec 2026 from the
    raw files: a full refresh is 41 calls for NDX+QQQ and 44 for SPX+SPY (1 quote, 2 expiration lists, 38/41 chains),
    12 of them chains within 7 days; so about 38 calls a minute for both markets in the session, inside RATE_PER_MIN.
    Each expiry's quotes come from one response, so its parity forward and IVs stay internally consistent; each
    tier's as-of time is in the snapshot's warnings and in Data health. Tradier's own window is per clock minute
    (X-Ratelimit-Allowed 120, -Used, -Available, -Expiry in epoch ms at the minute's end).
QQQ / SPY options are priced on their own expiries' forwards (providers/common.py on_own_forwards), then merged in index terms
as the OCC chain's are (merge_etf).
"""
from __future__ import annotations

import email.utils
import http.client
import json
import logging
import math
import os
import statistics
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from time import monotonic
from typing import Callable, Optional

from .. import atomic, datachecks, marketcal, parity, strike_vol
from ..mapping import SOURCES
from ..models import ChainSnapshot, OptionContract, OptionType, Quality
from .base import AuthError, ProviderError, ProviderUnavailable, RateLimiter, RateLimitError, stored_key, without_logins
from .common import ETF_FOR, ETF_RATIO, STANDARD_ROOTS, dividend_yield, merge_etf, on_own_forwards, risk_free_rate
from .occ import no_more, one_day
from .tradier_raw import rate_limits

log = logging.getLogger(__name__)

BASE = "https://api.tradier.com/v1"
RATE_PER_MIN = 80             # the key allows 120 a minute; one limiter for every caller: at most 80 + BURST in any 60 s
BURST = 35                    # this many may go back to back: about one pass of both markets (15 until 24 Dec 2026)
AT_ONCE = 3                   # chains of one market asked for together. One after another, the 18 of a pass took 14 to 18 s of the
                              # 22 between a price and its levels, and their quotes were that far apart (24 Dec 2026)
FRESH_S = 120                 # near-the-money quotes this fresh at fetch time, in the session: real-time
NEAR = 0.02                   # "near the money": strikes within 2% of the price
NEAR_DTE = 7                  # tiers: expiries this many calendar days out or fewer are fetched on every refresh
FAR_S = 300                   # later expiries: never older than this, the oldest few asked again on every pass (_early)
SPREAD_OVER = 5               # up to this many later expiries are simply asked for together
FAR_KEEP_S = 600              # one that does not answer keeps its last batch until it is this old
TIER_RTH_S = 60               # the Tradier worker's refresh in the session (gexsys/service.py asks refresh_s)
RETRY_S = 60                  # after a failed refresh in the session Tradier is asked again this soon (5 minutes until 22 Dec 2026)
OI_AGAIN_S = 60               # outside the session: a pass that saw open interest change is followed by a whole one this soon
BACKUP_S = 300                # and the backup's answer serves this long, so a retry never asks the backup's sources more often
SOURCE, LABEL = "tradier", "TRADIER"
# a dropped or refused connection, a timeout, or a gateway error (502/503/504) is tried again after these waits (13 Dec
# 2026: one connection reset right after the PC woke left QQQ and SPY out of a pass, so both markets' levels came from
# the index options alone; 7 Dec 2026: two 504s from Tradier's gateway cost QQQ in one pass and ES its levels in another)
RETRY_WAIT_S = (1.0, 3.0)
RETRY_HTTP = (502, 503, 504)
# 21 Dec 2026: one refusal right after Tradier accepted the same key (12 Dec, SPY left out of a pass) is asked once
# more; a refusal that stands, or the first answer ever, is final. A rate limit that says when it ends is waited out once.
ACCEPTED_S = 600.0
QUOTA_WAIT_S = 61.0
_SHARED = RateLimiter(RATE_PER_MIN, burst=BURST)   # NQ and ES share it: two limiters of 100 could send 200 a minute


@lru_cache(maxsize=4096)
def _day(s: str) -> date:
    """A chain's expiration_date (the same few dozen texts in 20,000 rows)."""
    return datetime.strptime(s, "%Y-%m-%d").date()


def _fault(body: str) -> Optional[str]:
    """Tradier's faultstring from an error body, or None."""
    try:
        f = (json.loads(body) or {}).get("fault") or {}
    except (ValueError, AttributeError):
        return None
    s = f.get("faultstring") if isinstance(f, dict) else None
    return s[:120] if isinstance(s, str) and s else None


def read_key() -> Optional[str]:
    """$TRADIER_KEY, else the first line of %USERPROFILE%/.tradier_key, else None. Never logged."""
    return stored_key("TRADIER_KEY", ".tradier_key")


CLOUD_REPO = "WSEVwevx/intraq-data"   # the PRIVATE repo: the nightly archive and the capture while this PC is off


def cloud_capture_here() -> bool:
    """The private repo's capture job (gexpro/cloud_capture.py, its capture.yml): on GitHub, in that repository only,
    and only when the job asks for it. The owner allowed Tradier captures there while the PC is off (5 Dec 2026)."""
    return (bool(os.environ.get("GITHUB_ACTIONS")) and os.environ.get("GITHUB_REPOSITORY") == CLOUD_REPO
            and os.environ.get("GEX_TRADIER_CLOUD") == "1")


def why_not_here() -> Optional[str]:
    """Tradier data is local only: the same fences as the LSE data (GEX_NO_LSE marks the hosted build and archive).
    The one exception is the private repo's capture job (cloud_capture_here): never the public repo or the site."""
    if os.environ.get("GITHUB_ACTIONS") and not cloud_capture_here():
        return "Tradier data is local only: not on GitHub's servers"
    if os.environ.get("GEX_NO_LSE"):
        return "Tradier data is local only: not in the hosted build or the archive"
    return None


def enabled() -> bool:
    """START.bat sets GEX_TRADIER=1; a key on this PC; never on GitHub, the hosted build or the archive."""
    return os.environ.get("GEX_TRADIER") == "1" and why_not_here() is None and read_key() is not None


def _list(x) -> list:
    return [] if x is None else x if isinstance(x, list) else [x]


def _f(x) -> Optional[float]:
    try:
        v = None if x is None else float(x)
    except (TypeError, ValueError, OverflowError):
        return None
    return v if v is not None and math.isfinite(v) else None


def _ms(x) -> Optional[datetime]:
    v = _f(x)
    return datetime.fromtimestamp(v / 1000.0, tz=timezone.utc) if v and v > 0 else None


KINDS = {"call": OptionType.CALL, "put": OptionType.PUT}         # a row of any other kind is left out
CHECK_NAMES = {"V1": "open interest vs OCC", "V2": "chain complete", "V3": "quote age", "V4": "index price vs Yahoo"}


def check_summary(sym: str, res: list[dict]) -> str:
    """One market's data checks in words (the Data health row): "NDX: 1 of 4 checks passed; failed: quote age;
    not comparable now: open interest vs OCC, index price vs Yahoo". Was "NDX checks: V1 fail, V2 pass" (12 Dec 2026)."""
    name = lambda r: CHECK_NAMES.get(r["id"], r["id"])
    ok = sum(r["status"] == "pass" for r in res)
    out = f"{sym}: {ok} of {len(res)} check{'' if len(res) == 1 else 's'} passed"
    bad = [name(r) for r in res if r["status"] == "fail"]
    nc = [name(r) for r in res if r["status"] not in ("pass", "fail")]
    return out + (f"; failed: {', '.join(bad)}" if bad else "") + (f"; not comparable now: {', '.join(nc)}" if nc else "")


class _Dropped(Exception):
    """A call that got no answer (connection dropped or refused, timeout) or a gateway error: tried again."""


class TradierProvider:
    name = "tradier"
    label = LABEL

    def __init__(self, token: Optional[str] = None, opener: Callable = urllib.request.urlopen,
                 clock: Callable[[], float] = None, limiter: Optional[RateLimiter] = None, raw=None,
                 yahoo: Optional[Callable] = None, occ_cache: Optional[Path] = None):
        import time
        self._token = token
        self.opener = opener
        self.clock = clock or time.time
        self.sleep = time.sleep             # between tries of a call whose connection dropped (RETRY_WAIT_S)
        self.retry_wait_s = RETRY_WAIT_S    # () for a caller that counts its own tries (gexpro/tradier_tape.py)
        self.limiter = limiter or _SHARED
        self.at_once = AT_ONCE if opener is urllib.request.urlopen else 1      # a replay asks in order
        self._answer = threading.local()    # .at: the server's clock at this thread's last answer
        self.raw = raw                      # tradier_raw.RawStore: every response kept byte for byte (V17)
        self._under = None                  # the underlying being fetched: the raw folder
        self.server_now: Optional[datetime] = None   # the last response's HTTP Date (V3 times quotes by it)
        self.clock_offset_s: Optional[float] = None  # server Date minus this PC's clock at the response
        self.yahoo = yahoo                  # (symbol) -> (price, time, previous close) or None: V4's second opinion, no key sent
        self.occ_cache = Path(occ_cache) if occ_cache else None   # the OCC worker's files: V1's open interest
        self.checks: dict[str, list] = {}   # underlying -> the last fetch's V1-V4 results
        self.no_etf: dict[str, tuple] = {}  # underlying -> (ETF, why) while the last pass had to do without it
        self._v1: dict[str, tuple] = {}     # underlying -> (ET day, result) once V1 was comparable that day
        self._v4: dict[str, tuple] = {}     # underlying -> (ET day, [|gap|, ...]) this session
        self._age: Optional[float] = None
        self._accepted: Optional[float] = None       # when Tradier last answered with this key (ACCEPTED_S)
        self.last_ok: Optional[datetime] = None
        self.last_error: Optional[str] = None
        self.refused = False                # the last error was a refused key: only the owner can fix that
        self.last_quality: Optional[str] = None
        self.calls = 0
        self._exps: dict = {}               # symbol -> (ET day, expirations): the list once a day
        self._far: dict = {}                # (symbol, expiration) -> (fetched at, rows): the far tier's last batch, each row with
                                            # the price its quotes go with (_today)
        self._chained: dict = {}            # symbol -> when its last pass began
        self._oi: dict = {}                 # (symbol, expiration) -> {contract: open interest} at its last answer
        self._oi_at = self._pass_at = None  # the last pass that saw open interest change; the last pass
        self.tiers: dict = {}               # symbol -> the last fetch's tiers: as-of times, counts, quote ages
        self.ratelimit: Optional[dict] = None   # the last response's X-Ratelimit-* headers (Data health headroom)

    # ---------------------------------------------------------------- HTTP (read-only market data)
    def _get(self, path: str, **params) -> dict:
        if not path.startswith("/markets/"):
            raise ProviderError("tradier: only market-data endpoints are allowed")      # never orders or accounts
        why = why_not_here()
        if why:
            raise AuthError(why)
        token = self._token or read_key()
        if not token:
            raise AuthError("no usable Tradier key on this PC (%USERPROFILE%\\.tradier_key: missing, empty or not plain text)")
        waits = self.retry_wait_s
        attempt, again, began = 0, set(), monotonic()
        while True:
            try:
                out = self._get_once(path, params, token)
                self._accepted = self.clock()
                return out
            except _Dropped as e:
                if attempt == len(waits) or no_more(monotonic() - began):
                    raise ProviderUnavailable(f"{e}" + (f" (tried {attempt + 1} times)" if attempt else "")) from None
                self.sleep(waits[attempt])
                attempt += 1
            except AuthError as e:
                if not waits or "key" in again or not str(e).startswith("HTTP 401") or self._accepted is None \
                        or self.clock() - self._accepted > ACCEPTED_S or no_more(monotonic() - began):
                    raise
                again.add("key")
                self.sleep(waits[-1])
            except RateLimitError as e:
                if not waits or "quota" in again or e.retry_after is None:
                    raise
                again.add("quota")
                self.sleep(e.retry_after)
                began = monotonic()

    def _get_once(self, path: str, params: dict, token: str) -> dict:
        self.limiter.wait()
        self.calls += 1
        req = urllib.request.Request(f"{BASE}{path}?{urllib.parse.urlencode(params)}", headers={"Accept": "application/json"})
        req.add_unredirected_header("Authorization", f"Bearer {token}")      # for this address alone, not for one a redirect names
        try:
            with self.opener(req, timeout=30) as r:
                data = r.read()
                hdrs = dict(getattr(r, "headers", None) or {})
                self._keep(path, params, getattr(r, "status", 200), hdrs, data)
                return json.loads(data.decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            body = ""
            try:
                raw = e.read()
                self._keep(path, params, e.code, dict(e.headers or {}), raw)
                body = raw[:300].decode("utf-8", errors="replace")
            except Exception:
                pass
            if e.code in (401, 403):
                # Tradier's own reason, e.g. "Access Token not approved" (8 Dec 2026: a valid key whose market-data
                # approval was withdrawn; only the owner can fix that, in the Tradier account)
                fault = _fault(body)
                raise AuthError(f"HTTP {e.code}: Tradier refused the key" + (f" ({fault})" if fault else "")) from e
            if e.code == 429 or (e.code == 400 and "quota" in body.lower()):
                raise RateLimitError("Tradier rate limit (Quota Violation)", self._quota_wait()) from e
            if e.code in RETRY_HTTP:                 # the gateway, not Tradier's answer: tried again
                raise _Dropped(f"HTTP {e.code} from Tradier") from e
            raise ProviderUnavailable(f"HTTP {e.code} from Tradier") from e
        except json.JSONDecodeError as e:            # a cut-off or gateway page where JSON belongs: tried again
            raise _Dropped("Tradier: the answer is not JSON") from e
        except (OSError, http.client.HTTPException) as e:      # no answer, or one cut off part-way: tried again
            raise _Dropped(f"Tradier: {str(e).replace(token, '[key]')}") from e
        except ValueError as e:                      # e.g. a header urllib refuses: its message quotes the header
            raise ProviderUnavailable(f"Tradier: {str(e).replace(token, '[key]')}") from None

    def _quota_wait(self) -> Optional[float]:
        """Seconds until the rate limit's own end (X-Ratelimit-Expiry, epoch ms), 1 to QUOTA_WAIT_S; None without one."""
        t = _f((self.ratelimit or {}).get("x-ratelimit-expiry"))
        if not t:
            return None
        left = t / 1000.0 - (self.server_now.timestamp() if self.server_now else self.clock()) + 1.0
        return left if 1.0 <= left <= QUOTA_WAIT_S else None

    def _keep(self, path: str, params: dict, status: int, headers: dict, body: bytes) -> None:
        """Save the response (never the key: it is a header, not a parameter) and note the server's clock."""
        rl = {k.lower(): v for k, v in rate_limits(headers).items()}
        if rl:
            self.ratelimit = rl
        d = headers.get("Date")
        if d:
            try:
                srv = email.utils.parsedate_to_datetime(d)
                self.server_now = self._answer.at = srv
                self.clock_offset_s = (srv - datetime.fromtimestamp(self.clock(), timezone.utc)).total_seconds()
            except (TypeError, ValueError):
                pass
        if self.raw is not None:
            self.raw.save(self._under or "OTHER", path, dict(params), status, headers, body)

    def quotes(self, *symbols: str) -> dict[str, dict]:
        data = self._get("/markets/quotes", symbols=",".join(symbols))
        return {q.get("symbol"): quote_fields(q) for q in _list((data.get("quotes") or {}).get("quote"))}

    def history(self, symbol: str, start: str, end: str) -> list[dict]:
        """Daily bars from /markets/history, oldest first: [{"date": "YYYY-MM-DD", "open", "high", "low", "close"}].
        Shape (made-up numbers): history.day = [{"date": "2026-01-02", "open": 100.0, "high": 101.5, "low": 99.25,
        "close": 100.75, "volume": 0}, ...]; one day comes as a dict, none as "history": null.
        Rows with a missing or non-positive price are left out."""
        data = self._get("/markets/history", symbol=symbol, interval="daily", start=start, end=end)
        out = []
        for d in _list((data.get("history") or {}).get("day") if isinstance(data.get("history"), dict) else None):
            row = {"date": str(d.get("date") or "")}
            for k in ("open", "high", "low", "close"):
                row[k] = _f(d.get(k))
            if len(row["date"]) == 10 and all(row[k] and row[k] > 0 for k in ("open", "high", "low", "close")):
                out.append(row)
        return sorted(out, key=lambda x: x["date"])

    def expirations(self, symbol: str, now: Optional[datetime] = None) -> list[str]:
        """The listed expirations, fetched once per ET day (a list that came back empty is asked again)."""
        day = (now or datetime.fromtimestamp(self.clock(), timezone.utc)).astimezone(marketcal.NY).date()
        hit = self._exps.get(symbol)
        if hit and hit[0] == day:
            return hit[1]
        data = self._get("/markets/options/expirations", symbol=symbol, includeAllRoots="true")
        out = [str(d) for d in _list((data.get("expirations") or {}).get("date"))]
        if out:
            self._exps[symbol] = (day, out)
        return out

    # ---------------------------------------------------------------- the chain
    def _contract(self, o: dict, sym: str, mult: float) -> Optional[OptionContract]:
        try:
            root = (o.get("root_symbol") or sym).upper()
            if root not in STANDARD_ROOTS.get(sym, {sym}):
                return None
            exp = _day(o["expiration_date"])
            bid, ask = _f(o.get("bid")), _f(o.get("ask"))
            g = o.get("greeks") or {}
            two_sided = bid is not None and ask is not None and bid > 0 and ask >= bid
            orats = next((v for v in (_f(g.get("mid_iv")), _f(g.get("smv_vol"))) if v is not None and 0 < v <= strike_vol.MAX_VOL), None)
            return OptionContract(
                symbol=o["symbol"], root=root, underlying=sym,
                option_type=KINDS[o["option_type"]],
                strike=float(o["strike"]), expiration=marketcal.option_expiry_time(exp, root),
                multiplier=float(o.get("contract_size") or mult),
                open_interest=_f(o.get("open_interest")), volume=_f(o.get("volume")),
                bid=bid, ask=ask, last=_f(o.get("last")), last_time=_ms(o.get("trade_date")),
                # a live two-sided quote: the engine solves the IV from its mid at the current price;
                # otherwise ORATS' hourly IV (never its gamma)
                iv=None if two_sided else orats, gamma=None, delta=None, vendor_iv=orats,
                quote_quality=Quality.MISSING, oi_quality=Quality.EOD,
                greeks_quality=Quality.MISSING if two_sided or not orats else Quality.PROVIDER_CALC,
                # greeks_time is the quote's own time: now in the session, else set by fetch_snapshot (quote_clock). Until 27 Dec 2026
                # an option without a bid carried greeks.updated_at, up to an hour old, and its ask was solved with that much too long
                # to go: far strikes got too low a volatility, and zero gamma moved with them (found by the independent recount)
                exercise_style=SOURCES[sym].exercise if sym in SOURCES else "american",
            )
        except (KeyError, ValueError, TypeError):
            return None

    def _chain(self, sym: str, mult: float, now: datetime, max_dte: float, include_0dte: bool, price: float) -> list[OptionContract]:
        """Rows (contract, bid time, the server's clock at that response) for every expiry in range: 0-NEAR_DTE days
        fetched now, later ones from their last batch while it is younger than FAR_S and not in turn (_early). `price`: the
        quoted one, near which today's options are read (_today)."""
        today = now.astimezone(marketcal.NY).date()
        took, listed = [], set()
        tier = {"near_at": None, "far_at": None, "near_n": 0, "far_n": 0, "far_fetched": 0}
        early = self._early(sym, now)
        # a batch asked outside the session says the last session's prices: in the session it no longer stands
        since = marketcal.rth_open_dt(today) if marketcal.session_state(now) == "RTH" else None
        days = [(d, n <= NEAR_DTE) for d in self.expirations(sym, now) for n in [(_day(d) - today).days]
                if n >= 0 and _day(d) <= marketcal.basket_end(now, max_dte) and (n or include_0dte)]
        def held(d: str, near: bool):
            hit = None if near else self._far.get((sym, d))
            return hit, bool(hit and d not in early and 0 <= (now - hit[0]).total_seconds() < FAR_S and not (since and hit[0] < since)
                             and not (self._oi_at and hit[0] <= self._oi_at))
        ask = [d for d, near in days if not held(d, near)[1]]
        pool = ThreadPoolExecutor(self.at_once) if self.at_once > 1 and len(ask) > 1 else None
        try:
            ahead = {d: pool.submit(self._ask, sym, d) for d in ask} if pool else {}
            self._take(days, held, ahead, sym, mult, now, listed, tier, took)
        finally:
            if pool:
                pool.shutdown(cancel_futures=True)          # one that failed ends the pass: nothing is asked after it
        for key in [x for x in self._far if x[0] == sym and x[1] not in listed]:
            del self._far[key]                 # expired or out of range: never served again
        self.tiers[sym] = tier
        was = self._today(took, now, price) if any(not near and at is now for _, near, at, _ in took) else None
        out = []
        for d, near, at, rows in took:
            if was and not near and at is now:
                rows = [(r[0].but(asked_price=was), *r[1:]) for r in rows]
                self._far[(sym, d)] = (now, rows)
            out.extend(rows)
        return out

    @staticmethod
    def _today(took: list, now: datetime, price: float) -> Optional[float]:
        """The underlying's price as the options expiring today say it on this pass, in the session: the later expiries asked with
        them keep it while they are held. Measured against a later pass's price, a forward up to FAR_S old read whatever the
        market had moved since as interest, and the levels moved with it (26 Dec 2026). None outside the session or
        without a usable forward: the engine then takes its own reference."""
        if marketcal.session_state(now) != "RTH":
            return None
        by: dict = {}
        for _, near, _, rows in took:
            for c, *_ in rows if near else ():
                if c.expiration.astimezone(marketcal.NY).date() == now.astimezone(marketcal.NY).date() and c.expiration > now \
                        and now < marketcal.option_trades_until(now.astimezone(marketcal.NY).date(), c.root):
                    by.setdefault((c.expiration, c.root), []).append(c)
        for (exp, root), cs in sorted(by.items()):
            fit = parity.fit_expiry(root, exp, (exp - now).total_seconds() / parity.YEAR_S, parity.legs(cs), price,
                                    short_rate=risk_free_rate(), fixed_rate=True)
            if parity.close_enough(fit):
                return fit.forward
        return None

    def _take(self, days: list, held: Callable, ahead: dict, sym: str, mult: float, now: datetime, listed: set, tier: dict,
              took: list) -> None:
        """The answers in the order of their expiries, however they came in: `ahead` holds those already asked for, `took` gets
        (expiration, near?, when it was asked, rows). Whether a later expiry's batch still stands is decided at its turn: new open
        interest in an earlier one ends it."""
        for d, near in days:
            listed.add(d)
            hit, stands = held(d, near)
            if stands:
                at, rows = hit
            else:
                try:
                    at, rows = now, self._chain_rows(sym, d, mult, now, ahead.get(d))
                except ProviderUnavailable:
                    # one later expiry unanswered: its last batch stands once more, with its own time shown (far_at),
                    # rather than the whole chain giving way to the estimate; asked again on the next pass
                    if not (hit and 0 <= (now - hit[0]).total_seconds() < FAR_KEEP_S):
                        raise
                    at, rows = hit
                if not near and at is now:
                    self._far[(sym, d)] = (now, rows)
                    tier["far_fetched"] += 1
            # a chain that arrived at or after the expiry its pass still prices has no live quote: the 3:59:57 PM ET
            # pass of 7 Dec 2026 fetched QQQ's 0DTE chain at 4:00:19 PM and priced it (docs/METHODOLOGY.md 4a).
            # Contracts already expired at the pass's own time are left to the engine, as before.
            kept = [r for r in rows if not now < r[0].expiration <= r[2]]
            tier["late"] = tier.get("late", 0) + len(rows) - len(kept)
            rows = kept
            k = "near" if near else "far"
            tier[k + "_n"] += 1
            tier[k + "_at"] = at if tier[k + "_at"] is None else min(tier[k + "_at"], at)
            took.append((d, near, at, rows))

    def _early(self, sym: str, now: datetime) -> set[str]:
        """The later expiries asked again on this pass although their batch is younger than FAR_S: the oldest, as many as
        the share of FAR_S since the last pass, so that all come round in FAR_S and no pass asks for all of them. All
        together (28 chains on every fifth pass) that pass took 30 to 50 s to fetch, and its near quotes were that old by
        the time its levels were made (23 Dec 2026)."""
        last, self._chained[sym] = self._chained.get(sym), now
        held = sorted((at, d) for (s, d), (at, _) in self._far.items() if s == sym)
        share = (now - last).total_seconds() / FAR_S if last else 0.0
        return {d for _, d in held[:math.ceil(len(held) * share)]} if len(held) > SPREAD_OVER and 0 < share < 1 else set()

    @property
    def oi_coming(self) -> bool:
        """Whether the last pass saw open interest change outside the session. The new day's arrives at about 6:30 AM ET, one
        expiry after another: the 6:30:01 pass of 24 Dec 2026 took most of NDX's and QQQ's expiries new and some old (another
        zero gamma than a minute later) and would have stood until 7:00. So a whole pass follows until one sees no change."""
        return self._oi_at is not None and self._oi_at == self._pass_at

    def _oi_seen(self, sym: str, d: str, rows: list, now: datetime) -> None:
        new, old = {r[0].symbol: r[0].open_interest for r in rows}, self._oi.get((sym, d)) or {}
        self._oi[(sym, d)] = new
        if marketcal.session_state(now) != "RTH" and any(new[s] != v for s, v in old.items() if s in new):
            self._oi_at = now

    def _ask(self, sym: str, d: str) -> tuple[dict, Optional[datetime]]:
        """One expiry's answer and the server's clock at it (its own, not that of another answer that came in meanwhile)."""
        self._answer.at = None
        got = self._get("/markets/options/chains", symbol=sym, expiration=d, greeks="true")
        return got, self._answer.at or self.server_now

    def _chain_rows(self, sym: str, d: str, mult: float, now: datetime, asked=None) -> list:
        rows, at = asked.result() if asked else self._ask(sym, d)
        out = []
        for o in _list((rows.get("options") or {}).get("option")):
            c = self._contract(o, sym, mult)
            if c is not None:              # with the server's clock at that response (V3), else this PC's
                out.append((c, _ms(o.get("bid_date")), at or now))
        self._oi_seen(sym, d, out, now)
        return out

    def tier_ages(self, rows: list, spot: float, now: datetime) -> dict:
        """Median age in seconds, now, of the near-the-money quotes in each tier: what the map is built on. V3's
        quote_age measures the feed (age at each response); this adds the far tier's time in the cache."""
        today = now.astimezone(marketcal.NY).date()
        cur = self.server_now or now
        out = {}
        for k in ("near", "far"):
            sel = [(r[0], r[1], cur) for r in rows
                   if ((r[0].expiration.astimezone(marketcal.NY).date() - today).days <= NEAR_DTE) == (k == "near")]
            a = self.quote_age(sel, spot, now)
            out[k] = None if a is None else round(a, 1)
        return out

    def refresh_s(self, now: datetime) -> Optional[int]:
        """The worker's cadence in the session: every minute while Tradier answers (the near tier), and as soon again after a
        failure; None (the config's cadence) for a refused key and outside the session, unless open interest is coming in."""
        if self.refused:
            return None
        if marketcal.session_state(now) != "RTH":
            return OI_AGAIN_S if self.oi_coming else None
        return TIER_RTH_S if self.last_error is None else RETRY_S

    @staticmethod
    def quote_age(rows: list, spot: float, now: datetime) -> Optional[float]:
        """Median age in seconds of the near-the-money quotes (bid_date) when they were served: rows are
        (contract, bid time) or (contract, bid time, the server's clock at that response); `now` when it has none."""
        ages = [((r[2] if len(r) > 2 and r[2] else now) - r[1]).total_seconds() for r in rows
                if r[1] and abs(r[0].strike / spot - 1) <= NEAR]
        return statistics.median(ages) if ages else None

    def fetch_snapshot(self, source_key: str, max_dte: float = 45, include_0dte: bool = True) -> ChainSnapshot:
        if source_key not in ("NDX", "SPX"):
            raise ProviderError(f"the Tradier chain here covers NDX and SPX, not {source_key}")
        try:
            snap = self._fetch(source_key, max_dte, include_0dte)
        except ProviderError as e:
            self.last_error, self.refused = str(e), isinstance(e, AuthError)
            raise
        self.last_ok, self.last_error, self.refused = snap.fetched_at, None, False
        return snap

    def _fetch(self, source_key: str, max_dte: float, include_0dte: bool) -> ChainSnapshot:
        now = datetime.fromtimestamp(self.clock(), timezone.utc)
        self._under, self.server_now, self._pass_at = source_key, None, now   # server_now: set by each response's Date
        src, etf = SOURCES[source_key], ETF_FOR[source_key]
        q = self.quotes(source_key, etf)
        spot_q, got = q.get(source_key) or {}, []            # got: Yahoo's answer, when the rule asks for it
        spot, spot_t, derived_note = index_reference(source_key, spot_q, now,
                                                     self.yahoo and (lambda s: got.append(self.yahoo(s)) or got[0]))
        if not spot:
            raise ProviderUnavailable(f"no Tradier price for {source_key}")
        rows = self._chain(source_key, src.multiplier, now, max_dte, include_0dte, spot)
        if not rows:
            raise ProviderUnavailable(f"Tradier returned no {source_key} options")
        in_rth = marketcal.session_state(now) == "RTH"
        # V3: quotes are timed against the server's own clock (its Date header), not this PC's
        age = self.quote_age(rows, spot, now)
        self._age = age
        tier = self.tiers.get(source_key) or {}
        tier["age_s"] = self.tier_ages(rows, spot, now)
        rt = in_rth and age is not None and age <= FRESH_S
        qual = Quality.REALTIME if rt else Quality.DELAYED
        self.last_quality = qual.value
        contracts = [r[0].but(quote_quality=qual) for r in rows]
        closed = marketcal.last_close(now)
        own_time = lambda c, r: c.but(greeks_time=quote_clock(c.root, r[1], closed, now, marketcal.option_trades_until(
            c.expiration.astimezone(marketcal.NY).date(), c.root)))
        if not in_rth:
            # outside cash hours the quotes are the last session's: solve each IV at its own quote time (the bid's, at least
            # the last close), then price gamma now (engine: greeks_time). Solved at now, Sunday 6 Dec 2026 read an
            # NDX daily IV and an NQ day more than twice too large: Friday's prices squeezed into Monday's few hours.
            # Only SPX/SPXW trade overnight (Cboe GTH): any other root's quote time is capped at its last trading minute
            # (the close + the 15-minute index/ETF curb). Mon 7 Dec 2026 08:00 UTC Tradier restamped Friday's NDXP
            # quotes (unchanged) to 03:00 ET, and the NQ daily IV more than doubled.
            contracts = [own_time(c, r) for c, r in zip(contracts, rows)]
        of = datachecks.oi_close(now)
        warnings = ["Tradier full quoted chain (this PC only): IV solved from each live quote; open interest is from the "
                    f"close of {of:%a}, {of:%b} {of.day}"]
        if derived_note:
            warnings.append(derived_note)
        elif source_key == "NDX":
            warnings.append("NDX price is Tradier's derived value (no time stamp)")
        if tier.get("far_at") and tier.get("near_at") and tier["far_at"] < tier["near_at"]:
            warnings.append(f"expiries 0-{NEAR_DTE} days out: this refresh; later expiries as of "
                            f"{marketcal.clock(tier['far_at'], seconds=True)} ET (refreshed every {FAR_S // 60} min)")
        if self.oi_coming:
            warnings.append("open interest changed during this refresh, so some of it may still be the day before's; "
                            "calculated again in a minute")
        if not rt:
            warnings.append(f"quotes not shown to be real-time: near-the-money quotes {age:.0f}s old"
                            if age is not None and in_rth else "market closed: quotes are from the last session")
        checks = self._checks(source_key, spot_q.get("price"), spot_q.get("time"), contracts, now)    # V4: Tradier's own price
        warnings += datachecks.warnings(checks)
        listed = {c.strike for c in contracts}
        late = {source_key: tier.get("late", 0)}           # contracts whose chain came after their expiry
        etf_ratio = etf_smiles = etf_fits = None
        try:
            eq = q.get(etf) or {}
            if not eq.get("price"):
                raise ProviderUnavailable(f"no Tradier price for {etf}")
            r = spot / eq["price"]
            lo, hi = ETF_RATIO[source_key]
            if not lo <= r <= hi:
                raise ProviderUnavailable(f"price ratio {r:.2f} outside {lo:g}-{hi:g}")
            er = self._chain(etf, 100, now, max_dte, include_0dte, eq["price"])
            ec = [r[0].but(quote_quality=qual) for r in er]
            whole = self.checks[etf] = [self._v2_check(etf, ec, now)]
            late[etf] = (self.tiers.get(etf) or {}).get("late", 0)
            new = morning_quotes(ec, er, now)
            if new:                                # QQQ and SPY options are quoted anew from 7:30 ET: what was not says nothing now
                ec = [c if c.symbol in new else c.but(bid=None, ask=None) for c in ec]
            elif not in_rth:
                ec = [own_time(c, r) for c, r in zip(ec, er)]
            day = now.astimezone(marketcal.NY).date() if in_rth or new else closed.astimezone(marketcal.NY).date()
            ec, etf_smiles, etf_fits = on_own_forwards(ec, etf, eq["price"], now, day, risk_free_rate(), dividend_yield(etf))
            contracts += merge_etf(contracts, ec, r, source_key, src.multiplier, etf_q=dividend_yield(etf), index_strikes=listed)
            warnings.append(f"includes {etf} options in {source_key} terms ({r:.2f} {etf} contracts = 1 {source_key} contract)")
            warnings += [f"{etf}: {w}" for w in datachecks.warnings(whole)]
            if new and etf_fits:
                warnings.append(f"{len(new):,} {etf} options are quoted anew this morning, at {etf_fits[0]['made_at']:.2f} "
                                f"({etf} last traded at {eq['price']:.2f})")
            etf_ratio = r
            self.no_etf.pop(source_key, None)
        except ProviderError as e:
            self.checks.pop(etf, None)
            self.no_etf[source_key] = (etf, str(e))
            warnings.append(f"tradier: {etf} options not used ({e}); levels from {source_key} only")
        for sym, n in late.items():
            if n:
                warnings.append(f"{n} {sym} contract{'s' if n != 1 else ''} left out: the chain arrived after the expiry")
        prevs = [spot_q.get("prev")] + [y[2] for y in got if y and in_rth]
        return ChainSnapshot(underlying=src.vendor_symbol, source_kind=src.kind, spot=spot,
                             spot_time=spot_t, spot_quality=qual, contracts=contracts, source=SOURCE,
                             fetched_at=now, warnings=warnings,
                             prev_close=next((p for p in prevs if one_day(p, spot)), None),
                             rate=risk_free_rate(), div_yield=dividend_yield(source_key), etf_ratio=etf_ratio,
                             etf_smiles=etf_smiles, etf_fits=etf_fits)

    # ---------------------------------------------------------------- data checks V1-V4 (gexsys/datachecks.py)
    def _checks(self, sym: str, spot: Optional[float], spot_t, contracts: list, now: datetime) -> list:
        today = now.astimezone(marketcal.NY).date()
        out = [self._v1_check(sym, contracts, now), self._v2_check(sym, contracts, now),
               datachecks.v3_quote_age(self._age, self.clock_offset_s, now)]
        y = None
        rth = marketcal.session_state(now) == "RTH"
        if self.yahoo is not None and rth and spot:     # V4 runs in the session only: no Yahoo request outside it
            try:
                y = self.yahoo(sym)
            except Exception:              # noqa: BLE001 - V4 then says "no Yahoo price"
                y = None
        day, gaps = self._v4.get(sym, (today, []))
        gaps = gaps if day == today else []
        v4 = datachecks.v4_spot(spot, spot_t, y[0] if y else None, y[1] if y else None, gaps, now)
        timed = y and y[0] and spot_t is not None and y[1] is not None             and abs((spot_t - y[1]).total_seconds()) <= datachecks.V4_SAME_TIME_S
        if rth and timed:                            # the session median is of time-matched gaps only
            self._v4[sym] = (today, gaps + [abs(spot / y[0] - 1)])
        out.append(v4)
        self.checks[sym] = out
        self._log_checks(sym, now, out)
        return out

    def _v2_check(self, sym: str, contracts: list, now: datetime) -> dict:
        """V2 for an index's chain, or its ETF's: an answer cut short moves the levels as much from either. 24 Dec 2026, by replay:
        SPY's chain cut in half moved ES's zero gamma and no check said a word."""
        today = now.astimezone(marketcal.NY).date()
        exps = [c.expiration.astimezone(marketcal.NY).date() for c in contracts]
        prev = self._sessions(sym, today, len(contracts), len(set(exps)),
                              record=marketcal.session_state(now) == "RTH", by_expiry=Counter(d.isoformat() for d in exps))
        return datachecks.v2_complete(len(contracts), exps, prev, today, now)

    def _v1_check(self, sym: str, contracts: list, now: datetime) -> dict:
        today = now.astimezone(marketcal.NY).date()
        done = self._v1.get(sym)
        if done and done[0] == today:
            return done[1]
        f = self.occ_cache / f"occ_{sym}.txt" if self.occ_cache else None
        from .occ import parse_series
        try:
            if not f or not f.exists():
                return datachecks.v1_open_interest({}, {}, now, None)
            occ_at = datetime.fromtimestamp(f.stat().st_mtime, timezone.utc)
            if datachecks.oi_day(occ_at, datachecks.OCC_OI_UNTIL) != datachecks.oi_day(now):     # not comparable: no need to read the file
                return datachecks.v1_open_interest({}, {}, now, occ_at)
            occ_oi = {}
            for prod, ed, k, c_oi, p_oi in parse_series(f.read_text(encoding="utf-8")):
                occ_oi[(prod, ed, k, "C")] = c_oi
                occ_oi[(prod, ed, k, "P")] = p_oi
            mine = {(c.root, c.expiration.astimezone(marketcal.NY).date(), c.strike,
                     "C" if c.option_type == OptionType.CALL else "P"): c.open_interest
                    for c in contracts if c.open_interest is not None}
            r = datachecks.v1_open_interest(mine, occ_oi, now, occ_at)
        except Exception as e:             # noqa: BLE001 - a check never ends a pass, whatever either list holds
            return datachecks._r("V1", datachecks.NC, f"could not be compared with OCC's file, {type(e).__name__}: {e}"[:200])
        if r["status"] == "pass":              # a failure is judged again: the OCC file is refreshed through the morning
            self._v1[sym] = (today, r)
        return r

    def _sessions(self, sym: str, today, contracts: int, expiries: int, record: bool = True,
                  by_expiry: Optional[dict] = None) -> Optional[dict]:
        """The previous session's chain size for V2, and today's recorded (raw folder: sessions.json; an ETF's beside its index's)."""
        if self.raw is None:
            return None
        f = self.raw.root / sym / "sessions.json" if sym in ETF_FOR else self.raw.root / self._under / f"sessions-{sym}.json"
        try:
            seen = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        except (OSError, ValueError):
            seen = {}
        prev_days = sorted(d for d in seen if d < today.isoformat())
        prev = seen[prev_days[-1]] if prev_days else None
        if record and marketcal.is_trading_day(today):   # in the session only: after the close today's expiry may go
            seen[today.isoformat()] = {"contracts": contracts, "expiries": expiries,
                                       **({"by_expiry": dict(sorted(by_expiry.items()))} if by_expiry else {})}
            try:
                atomic.write_text(f, json.dumps(seen, sort_keys=True))
            except OSError:
                pass
        return prev

    def _log_checks(self, sym: str, now: datetime, out: list) -> None:
        """Every check result, one line a fetch, kept with the raw responses (the Monday proof reads it)."""
        if self.raw is None:
            return
        try:
            f = self.raw.root / sym / f"{now.astimezone(marketcal.NY):%Y%m%d}" / "checks.jsonl"
            f.parent.mkdir(parents=True, exist_ok=True)
            with open(f, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"at": now.isoformat(), "checks": out}) + "\n")
        except OSError:
            pass

    def health_row(self) -> dict:
        bits = [f"{self.calls} call{'' if self.calls == 1 else 's'} since the app started"]
        # amber only for what needs a look (21 Dec 2026: every fact sat in the note, so a perfect chain read as partial)
        look = []
        for sym, res in sorted(self.checks.items()):
            bits.append(check_summary(sym, res))
            look += [f"{sym} {CHECK_NAMES.get(r['id'], r['id'])}: {r['detail']}" for r in res if r["status"] == "fail"]
        look += [f"{etf} not in the last {sym} pass: {why}" for sym, (etf, why) in sorted(self.no_etf.items())]
        if self.raw is not None and self.raw.failed:            # they can't be asked for again: the day's record has a hole
            n = self.raw.failed
            look.append(f"{n} answer{'s' * (n != 1)} could not be saved on this PC since the app started ({self.raw.last_error})")
        if self.last_quality:
            bits.append({"RT": "quotes measured real-time",
                         "DL": "quote times not confirmed real-time (measured in the cash session only)"}[self.last_quality])
        tiers = {}
        for sym, t in sorted(self.tiers.items()):
            et = lambda x: marketcal.clock(x, seconds=True) if x else None
            tiers[sym] = {"near_at": et(t.get("near_at")), "far_at": et(t.get("far_at")), "near_n": t.get("near_n"),
                          "far_n": t.get("far_n"), "age_s": t.get("age_s")}
            if t.get("near_n") or t.get("far_n"):
                bits.append(f"{sym}: {t.get('near_n')} expiries 0-{NEAR_DTE} days as of {et(t.get('near_at'))} ET, "
                            f"{t.get('far_n')} later as of {et(t.get('far_at'))} ET")
        rl = self.ratelimit or {}
        if rl.get("x-ratelimit-available") and rl.get("x-ratelimit-allowed"):
            bits.append(f"rate limit: {rl['x-ratelimit-available']} of {rl['x-ratelimit-allowed']} a minute left "
                        f"at the last call")
        return {"name": "Tradier options chain (this PC only)", "provider": "Tradier brokerage API (your account, read-only)",
                "pages": ["Levels", "Live table", "Heatmap"], "fresh_h": 2,
                "last_ok": self.last_ok.isoformat() if self.last_ok else None, "error": self.last_error,
                "detail": "; ".join(bits), "note": "; ".join(look) or None, "tiers": tiers,
                "ratelimit": {k[len("x-ratelimit-"):]: v for k, v in rl.items()} or None}


def yahoo_price(sym: str) -> Optional[tuple]:
    """(price, time, previous close) of the index from Yahoo's chart metadata, for V4 and index_reference; no Tradier key is
    ever sent there."""
    from .occ import PRICE_URL, UA, YAHOO_SYM
    try:
        url = PRICE_URL.format(sym=urllib.parse.quote(YAHOO_SYM[sym]))
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=15) as r:
            m = json.loads(r.read())["chart"]["result"][0]["meta"]
        return (float(m["regularMarketPrice"]), datetime.fromtimestamp(int(m["regularMarketTime"]), timezone.utc),
                _f(m.get("chartPreviousClose")))
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None


_recent: dict = {}                          # symbol -> (read at, yahoo_price's answer)


def yahoo_recent(sym: str, ttl: float = 300.0) -> Optional[tuple]:
    """yahoo_price, asked at most every ttl seconds: for the Quant tab, which reads a pass again as its files arrive."""
    hit = _recent.get(sym)
    if not hit or monotonic() - hit[0] >= ttl:
        hit = _recent[sym] = (monotonic(), yahoo_price(sym))
    return hit[1]


GTH_ROOTS = marketcal.GTH_ROOTS           # Cboe Global Trading Hours: these quotes can be new overnight
CURB = timedelta(minutes=15)               # index and broad-ETF options trade 15 minutes past the cash close


def quote_fields(q: dict) -> dict:
    """One /markets/quotes entry: {"price" (last, else the bid/ask mid), "prev", "close", "time" (trade_date)}."""
    last, bid, ask = _f(q.get("last")), _f(q.get("bid")), _f(q.get("ask"))
    price = last if last and last > 0 else (0.5 * (bid + ask) if bid and ask else None)
    return {"price": price, "prev": _f(q.get("prevclose")), "close": _f(q.get("close")), "time": _ms(q.get("trade_date"))}


AT_CLOSE = timedelta(minutes=2)            # an index reading this near the bell, or later, is that day's close (NDX prints to it)
MAX_YAHOO_GAP = 0.03                       # a reading further than this from Tradier's own estimate is a bad one


def index_reference(symbol: str, spot_q: dict, now: datetime,
                    yahoo: Optional[Callable[[str], Optional[tuple]]] = None) -> tuple[Optional[float], Optional[datetime], Optional[str]]:
    """(price, its time, note) of an index quote (quote_fields) read at `now`; the levels and the Quant tab's Options
    panel use the same rule. yahoo(symbol) -> (price, time, ...) is asked only while Tradier has none of its own: no close
    outside cash hours, no price at all in the session."""
    spot, spot_t, note = spot_q.get("price"), spot_q.get("time"), None
    rth = marketcal.session_state(now) == "RTH"
    if not rth and (spot_t is None or not spot):
        # Tradier's derived NDX keeps moving outside cash hours (Sun 6 Dec 2026, 22:31 ET: far from Friday's
        # close and from what NQ futures implied). The levels say "reference is the last close", so
        # use it: today's close when Tradier has one, else the previous close before today's session.
        closed_today = marketcal.last_close(now).astimezone(marketcal.NY).date() == now.astimezone(marketcal.NY).date()
        ref = spot_q.get("close") if closed_today else (spot_q.get("close") or spot_q.get("prev"))
        if ref:
            note = (f"{symbol} outside cash hours: the last close {ref:,.2f} "
                    + (f"(Tradier's derived value {spot:,.2f} not used)" if spot else "(Tradier's quote has no other price)"))
            spot, spot_t = ref, marketcal.last_close(now)
        elif closed_today or not spot:
            # Tradier posts NDX's close between 5 and 6 PM ET. Its derived value until then could be well off the
            # close (14, 17 and 21 Dec 2026), and every NQ level with
            # it. Yahoo's ^NDX reading is live (within 2-3 points of the same minute's bar, 398 readings of 17-21 Dec).
            # Its stamp runs on past the bell (5:15:59 PM ET on 21 Dec) while the price stands, so any of that day's will do.
            # And with no price at all: from Sunday 27 Dec 2026, 8:23 PM ET, on (Tradier had gone over to the new day) every
            # NDX quote came back empty, and NQ stood on the OCC estimate.
            bell = marketcal.last_close(now)
            try:
                y = yahoo(symbol) if yahoo else None
            except Exception:                  # noqa: BLE001 - a broken answer is no answer, never a pass without levels
                y = None
            if y and bell - AT_CLOSE <= y[1] and y[1].astimezone(marketcal.NY).date() == bell.astimezone(marketcal.NY).date() \
                    and (not spot or abs(y[0] / spot - 1) <= MAX_YAHOO_GAP):
                note = f"{symbol} outside cash hours: Yahoo's close {y[0]:,.2f} " + (
                    f"until Tradier posts its own (Tradier's derived value {spot:,.2f} not used)" if spot else "(Tradier's quote is empty)")
                spot, spot_t = y[0], min(y[1], bell)
            elif spot:
                note = (f"{symbol} price is Tradier's derived value: the day's close is not posted yet and Yahoo gave none, "
                        "so the levels can be off by up to about 1%")
    elif rth and not spot and yahoo:
        # An empty quote in the session: Yahoo's live reading (above), only while it is as fresh as a quote must be
        try:
            y = yahoo(symbol)
        except Exception:                      # noqa: BLE001 - as above
            y = None
        if y and y[0] and abs((now - y[1]).total_seconds()) <= FRESH_S:
            spot, spot_t, note = y[0], y[1], f"{symbol} price is Yahoo's {y[0]:,.2f}: Tradier's quote is empty"
    if spot_t and not rth and spot_t > marketcal.last_close(now):
        spot_t = marketcal.last_close(now)   # an index prints nothing after its close: a later stamp (SPX read
        # Sunday 23:44 ET on 6 Dec) is not a new price, and the day range must count from the close as for NDX
    return spot, spot_t, note


def quote_clock(root: str, quoted: Optional[datetime], closed: datetime, now: datetime, until: Optional[datetime] = None) -> datetime:
    """Outside cash hours: the time a quote's IV is solved at, with or without a bid. At least the last close; later only for a
    root that trades then (GTH roots: up to now; others: up to the close + CURB), so a restamped stale quote never
    shrinks the time to expiry. until: when the option stops trading (marketcal.option_trades_until): an AM-settled SPX
    option has no newer quote on its last night, whatever its stamp says."""
    t = max(quoted or closed, closed)
    return min(t, now if root in GTH_ROOTS else closed + CURB, now, *([max(until, closed)] if until else []))


def morning_quotes(contracts: list, rows: list, now: datetime) -> Optional[frozenset]:
    """The ETF options quoted anew this morning, before the open (their symbols), once the nearest expiry has enough of them for
    a forward of its own; None at any other time. From 7:30 ET QQQ and SPY options are requoted while Tradier's "last" for the
    ETF stays the last session's: solved at that price and at the last close's clock, as until 24 Dec 2026, the calls at the money
    read far too low a volatility and the puts none. Tradier stamps the evening's old quotes anew at 3:00 and 6:30 ET: only
    stamps from 7:30 on count."""
    start = marketcal.etf_quotes_from(now)
    new = [c for c, r in zip(contracts, rows) if r[1] and r[1] >= start] if start else []
    first = min((c.expiration for c in contracts if c.expiration > now), default=None)
    near = parity.legs(c for c in new if c.expiration == first)
    return frozenset(c.symbol for c in new) if len(near) >= parity.MIN_STRIKES else None


class WithFallback:
    """Tradier first; when it fails (no key, refused, rate limit, network, an answer no calculation can be made from), the OCC
    estimate for that fetch.
    One worker and one snapshot folder ({M}-TRADIER); each snapshot's own `chain` says which source made it."""
    name = "tradier"
    label = LABEL
    MOST = 1e10                      # a contract's size times its open interest: the largest there are stay under 1e9

    def __init__(self, primary: TradierProvider, fallback, clock: Callable[[], float] = monotonic):
        self.primary, self.fallback, self.clock = primary, fallback, clock
        self.last_label = LABEL
        self.smile_info: dict = {}
        self._backup: dict = {}          # call -> (taken at, the backup's snapshot, its label, its smile info)

    def fetch_snapshot(self, source_key: str, max_dte: float = 45, include_0dte: bool = True) -> ChainSnapshot:
        try:
            snap = self.primary.fetch_snapshot(source_key, max_dte, include_0dte)
            if snap.contracts and not self._usable(snap.spot, snap.contracts):
                raise ValueError("a price outside its strikes, no open interest in calls or in puts, or an impossible one")
            self.last_label, self.smile_info = LABEL, {}
            self._backup.clear()                     # older than this pass now: the next failure asks for a new one
            return snap
        except Exception as e:                       # noqa: BLE001 - an answer nobody foresaw is a source that failed, never a stop
            why = str(e)
            if not isinstance(e, ProviderError):
                log.exception("%s: Tradier's answer could not be used", source_key)
                why = without_logins(f"its answer could not be used, {type(e).__name__}: {e}")[:200]
                self.primary.last_error, self.primary.refused = why, False      # for Data health
                self.primary._exps.clear()           # kept for the day, and the odd value may be in it: asked again
            call, t = (source_key, max_dte, include_0dte), self.clock()
            kept = self._backup.get(call)
            if not kept or not 0 <= t - kept[0] < BACKUP_S - RETRY_S / 2:       # the retry nearest BACKUP_S asks it again
                snap = self.fallback.fetch_snapshot(source_key, max_dte, include_0dte)
                kept = self._backup[call] = (t, snap, getattr(self.fallback, "label", "OCC"),
                                             getattr(self.fallback, "smile_info", {}) or {})
            _, snap, self.last_label, self.smile_info = kept
            return replace(snap, warnings=[f"Tradier unavailable ({why}): the OCC estimate is used for this calculation",
                                           *snap.warnings])

    def _usable(self, spot: float, contracts: list) -> bool:
        """Whether a calculation can be made from it: strikes on both sides of the price, open interest in calls and in puts, and no
        contract of a size that none has."""
        return any(c.strike <= spot for c in contracts) and any(c.strike >= spot for c in contracts) \
            and {c.option_type for c in contracts if c.open_interest} == {*OptionType} \
            and all(c.multiplier * (c.open_interest or 1) < self.MOST for c in contracts)

    def refresh_s(self, now: datetime) -> Optional[int]:
        return self.primary.refresh_s(now)

    @property
    def oi_coming(self) -> bool:
        return self.primary.oi_coming

    def __getattr__(self, k):          # vol_date, live_info, ... from the OCC provider for the pages that read them
        if k in ("primary", "fallback") or k.startswith("__"):
            raise AttributeError(k)
        return getattr(self.fallback, k)
