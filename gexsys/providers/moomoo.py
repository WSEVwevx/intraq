"""The order books of US stocks and ETFs from moomoo's Web API: up to 60 prices a side from Nasdaq (TotalView) and from NYSE Arca, free with a
moomoo login while its promotion lasts (owner, 29 Dec 2026: free level 2). This PC only. Nothing of it is stored.

  read      https://open.moomoo.com/api on 29 Dec 2026: overview/getting-started, overview/api-authority, overview/rate-limit,
            quote/realtime/order-book, quote/basic-data/permissions. That day the address answered this PC with a refusal for want of a login.
            The first answers with a login (30 Dec 2026) have the shapes its documents show.
  sign-in   OAuth 2.1 with PKCE, on moomoo's own page in the owner's own browser (`start`, `finish`): no password ever comes here. The token
            for asking lasts 2 hours and stays in memory; the one that renews it (14 days, by its documents) is kept in ~/.moomoo_login.
  never     a sign-in that allows more than reading quotes. One that could trade or read an account is thrown away (`only_quotes`), and no
            address but those in PATHS is ever asked: none of them can place an order or see an account.
  limits    100 requests a minute from one address, and a tighter one for the order book whose number is not published (30 Dec 2026): a refusal
            says how long to wait (`Wait`). So the books come over the live line (moomoo_push.py), and asking is only the way when that is shut.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import re
import secrets
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from .. import atomic
from .base import ProviderError, remember_login

HOST = "https://webapi.moomoo.com"
PATHS = REGISTER, TOKEN, RIGHTS, BOOK = "/oauth2/register", "/oauth2/token", "/api/v1.0/quote/permissions", "/api/v1.0/quote/order-book"
ALLOW = "/oauth2/authorize/confirm"      # opened in the owner's browser, never asked from here
NAME = "Order book reader"               # what moomoo's page calls this program
FILE = ".moomoo_login"
LEVELS = 60                              # prices a side, the most it gives
UNIT = 10_000                            # a price is kept as a whole number of hundredths of a cent
EARLY_S = 300                            # a token is renewed this long before it ends
SIGN_IN_S = 3600                         # a sign-in that takes longer is started again: the first one has a login to make and questions to answer
VENUES = {"NASDAQ": "Nasdaq", "ARCA": "NYSE Arca"}
HARMLESS = r"quote:[a-z]+|accid:[\w*.-]+|offline_access"      # what a scope may hold: quotes, the accounts it is for, that it may be renewed


class Refused(ProviderError):
    """No for good: the owner has to sign in (again)."""


class Wait(ProviderError):
    """No for now: ask again in `seconds`."""

    def __init__(self, why: str, seconds: float):
        super().__init__(why)
        self.seconds = seconds


class Busy(Wait):
    """Asked too often: from here on more slowly."""


def only_quotes(scope: str, every_word: bool = False) -> None:
    """Raises Refused unless the sign-in allows reading quotes and nothing that trades or reads an account. every_word, for the sign-in itself: any
    word but the HARMLESS ones counts as such a right, however it is written. Not while a login is renewed, where a refusal ends the login."""
    have = re.findall(r"[a-z]+:[a-z*]+", scope)
    more = [s for s in have if not s.startswith(("quote:", "accid:"))]
    if every_word:
        more = [w for w in re.split(r"[\s,;'\"()\[\]]+", scope) if w and not re.fullmatch(HARMLESS, w)]
    if more:
        raise Refused(f"the sign-in also allowed {', '.join(more)[:80]}, which is never taken: connect again and allow market data only (quote:read)")
    if "quote:read" not in have:
        raise Refused("the sign-in did not allow market data: connect again and allow quote:read")


def _number(x) -> float:
    """x as a number no larger than a price, a size or a time in ms can be; a ValueError for any other, as for a word."""
    try:
        n = float(x)
    except OverflowError:                          # hundreds of digits
        n = float("inf")
    if not abs(n) < 1e15:
        raise ValueError("a number no order book holds")
    return n


def read_book(data) -> dict:
    """{exchange: {"t": its own time (epoch s) or None, "sent": when moomoo sent it, "bids": {price in UNITs: shares}, "asks": the same}} from an
    answer's `data`. An exchange may list a price more than once: its rows are added up. One without orders is left out."""
    out: dict = {}
    for b in ((data or [{}])[0] or {}).get("books") or []:
        places = re.fullmatch(r"(\d|1[0-2])(\.0)?", str(b.get("order_volume_precision") or 0), re.A)
        if not places:
            raise ValueError("a volume with that many decimals")
        size = 10 ** int(places[1])
        sent = b.get("server_send_to_client_time_ms")
        t = b.get("exchange_data_time_ms") or sent
        side = {"bids": {}, "asks": {}}
        for name, rows in (("bids", b.get("bid_list")), ("asks", b.get("ask_list"))):
            for r in rows or []:
                p, n = round(_number(r["price"]) * UNIT), _number(r["volume"]) / size
                if p > 0 and n > 0:
                    side[name][p] = side[name].get(p, 0) + n
        if side["bids"] or side["asks"]:
            name = str(b.get("exchange") or "")
            out[VENUES.get(name, name)] = {"t": _number(t) / 1000 if t else None, "sent": _number(sent) / 1000 if sent else None, **side}
    return out


class Moomoo:
    """One login and one connection. Every question takes its turn (`_lock`)."""

    def __init__(self, home: Optional[Path] = None, host: str = HOST, clock: Callable[[], float] = time.time):
        self.file, self.host, self.clock = Path(home or Path.home()) / FILE, host, clock
        self._lock = threading.RLock()
        self._http: Optional[http.client.HTTPConnection] = None
        self._asked: Optional[dict] = None         # a sign-in on its way: {"state", "verifier", "until"}
        self._token: Optional[tuple] = None        # (the token, when it ends)
        self._forced = -1e12                       # when one was last renewed because moomoo refused it

    # ---------------------------------------------------------------- what is kept
    def kept(self) -> dict:
        """{"client", "back"} once this program was made known to moomoo, "renew" and "since" while signed in, "ended" after a sign-in ran out."""
        for again in (True, True, False):
            try:
                got = json.loads(self.file.read_text(encoding="utf-8"))
                return got if isinstance(got, dict) else {}
            except FileNotFoundError:
                return {}
            except (OSError, ValueError):
                if again:                          # it is being written at this moment
                    time.sleep(.02)
        return {}

    def _keep(self, d: dict) -> None:
        atomic.write_text(self.file, json.dumps(d))

    def connected(self) -> bool:
        return bool(self.kept().get("renew"))

    def forget(self) -> None:
        with self._lock:
            self._token = self._asked = None
            for again in range(20):
                try:
                    return self.file.unlink(missing_ok=True)
                except PermissionError:            # somebody reads it at this moment
                    if again == 19:
                        raise
                    time.sleep(.02)

    # ---------------------------------------------------------------- one question
    def _hang_up(self) -> None:
        c, self._http = self._http, None
        if c:
            c.close()

    def _ask(self, path: str, body: Optional[dict] = None, form: Optional[dict] = None, token: str = "") -> tuple[int, dict, dict]:
        """(status, headers, the answer). On the connection of before, or a new one where that was closed meanwhile."""
        if path not in PATHS:
            raise ValueError(f"never asked: {path}")
        head = {"Accept": "application/json", "User-Agent": "python", **({"Authorization": f"Bearer {token}"} if token else {})}
        data = None
        if form is not None or body is not None:
            data = urllib.parse.urlencode(form) if form is not None else json.dumps(body)
            head["Content-Type"] = "application/x-www-form-urlencoded" if form is not None else "application/json"
        while True:
            new = self._http is None
            if new:
                u = urllib.parse.urlsplit(self.host)
                self._http = (http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection)(u.netloc, timeout=8)
            try:
                self._http.request("GET" if data is None else "POST", path, data, head)
                r = self._http.getresponse()
                got = r.read()
                break
            except (OSError, http.client.HTTPException) as e:
                self._hang_up()
                if new:
                    raise Wait(f"moomoo does not answer ({type(e).__name__})", 10) from None
        if r.will_close:
            self._hang_up()
        try:
            out = json.loads(got)
        except ValueError:
            out = None
        out = out if isinstance(out, dict) else {}
        for k, v in (*(form or {}).items(), *out.items()):
            if k in ("access_token", "refresh_token"):
                remember_login(f"moomoo's {k}", str(v))
        return r.status, {k.lower(): v for k, v in r.getheaders()}, out

    # ---------------------------------------------------------------- the sign-in
    def start(self, back: str) -> str:
        """The address of moomoo's sign-in page. back: where that page sends the browser afterwards, on this PC."""
        with self._lock:
            kept = self.kept()
            if not kept.get("client") or kept.get("back") != back:
                status, _, got = self._ask(REGISTER, {"redirect_uris": [back], "token_endpoint_auth_method": "none", "client_name": NAME,
                                                      "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"]})
                if status not in (200, 201) or not got.get("client_id"):
                    raise Wait(f"moomoo did not open a sign-in (answer {status})", 10)
                kept = {"client": got["client_id"], "back": back}
                self._keep(kept)
            verifier, state = secrets.token_urlsafe(48), secrets.token_urlsafe(24)
            self._asked = {"state": state, "verifier": verifier, "until": self.clock() + SIGN_IN_S}
            mark = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
            return f"{self.host}{ALLOW}?" + urllib.parse.urlencode({
                "client_id": kept["client"], "code_challenge": mark, "code_challenge_method": "S256", "redirect_uri": back,
                "response_type": "code", "state": state})

    def finish(self, state: str, code: str) -> None:
        """The browser is back from moomoo's page: the code it brings becomes the login, if the page was opened from here and allows reading only."""
        with self._lock:
            a = self._asked
            ours = bool(a) and secrets.compare_digest(state.encode(), a["state"].encode())
            if ours:
                self._asked = None                 # one try; a visit with another state changes nothing, and the sign-in on its way goes on
            if not ours or not code or self.clock() > a["until"]:
                raise Refused("this sign-in was not started here, or too long ago: press Connect again")
            kept = self.kept()
            status, _, got = self._ask(TOKEN, form={"grant_type": "authorization_code", "code": code, "client_id": kept.get("client") or "",
                                                    "redirect_uri": kept.get("back") or "", "code_verifier": a["verifier"]})
            if status != 200 or not got.get("access_token") or not got.get("refresh_token"):
                raise Refused(f"moomoo did not accept the sign-in (answer {status}): connect again")
            only_quotes(str(got.get("scope") or ""), every_word=True)
            self._keep({"client": kept["client"], "back": kept["back"], "renew": got["refresh_token"],
                        "since": datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(timespec="seconds")})
            self._token = got["access_token"], self.clock() + float(got.get("expires_in") or 7200)

    def _access(self, new: bool = False) -> str:
        if self._token and not new and self.clock() < self._token[1] - EARLY_S:
            return self._token[0]
        kept = self.kept()
        if not kept.get("renew"):
            raise Refused("not connected")
        good = self._token and not new and self.clock() < self._token[1]      # the one there is still serves for some minutes
        try:
            status, _, got = self._ask(TOKEN, form={"grant_type": "refresh_token", "refresh_token": kept["renew"], "client_id": kept["client"]})
        except Wait:
            if good:
                return self._token[0]
            raise
        if good and (status >= 500 or status == 429):
            return self._token[0]
        try:
            if status in (400, 401, 403):
                raise Refused("the sign-in has run out, as it does after about two weeks: connect again")
            if status != 200 or not got.get("access_token"):
                raise Wait(f"moomoo did not renew the sign-in (answer {status})", 15)
            if got.get("scope"):
                only_quotes(str(got["scope"]))
        except Refused:
            self._token = None
            self._keep({"client": kept["client"], "back": kept["back"], "ended": datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(timespec="seconds")})
            raise
        if got.get("refresh_token") not in (None, "", kept["renew"]):
            self._keep(dict(kept, renew=got["refresh_token"]))
        self._token = got["access_token"], self.clock() + float(got.get("expires_in") or 7200)
        return self._token[0]

    def token(self, new: bool = False) -> str:
        """The token for asking, renewed in time: the live line signs in with it (moomoo_push.py)."""
        with self._lock:
            return self._access(new)

    # ---------------------------------------------------------------- quotes
    def _data(self, path: str, body: Optional[dict] = None):
        with self._lock:
            status, head, got = self._ask(path, body, token=self._access())
            if status == 401 and not 0 <= self.clock() - self._forced < 600:      # ended before its time: renewed once, not over and over
                self._forced = self.clock()
                status, head, got = self._ask(path, body, token=self._access(new=True))
        code = got.get("ret_code", got.get("code"))
        if status == 429 or code == -11:
            after = head.get("retry-after") or ""
            raise Busy("moomoo's limit of requests is reached", max(2.0, float(after)) if after.isdigit() else 10)
        if code == -9:
            raise Wait("moomoo gives this login no order book", 600)
        if status != 200 or code not in (0, None) or "data" not in got:
            raise Wait(f"moomoo answered {status} ({code})", 15)
        return got["data"]

    def book(self, symbol: str):
        """The answer's `data` as it came, for `read_book` and for a recount."""
        return self._data(BOOK, {"code": f"US.{symbol}", "num": LEVELS})

    def rights(self) -> dict:
        """{"granted", "nasdaq", "arca"}: what moomoo says this login may read."""
        d = self._data(RIGHTS) or {}
        us = d.get("us_lv2_books") or {}
        return {"granted": bool(d.get("open_api_granted")), "nasdaq": bool(us.get("nasdaq_totalview")), "arca": bool(us.get("arca"))}
