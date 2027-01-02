"""What six funds say they hold: their own daily lists, read once a trading day, on this PC only (owner, 29 Dec 2026). They trade index options in
size, so for a few heavy lines the seller is public (gexpro/holders.py).

  NEOS       QQQI, SPYI, QQQH, CSHI: one address a fund, always its newest list, by the night dated for the trading day ahead. Its robots.txt
             asks for 10 seconds between two requests
  Global X   QYLD, XYLD: one address a fund and trading day, there before midnight ET. Its files say that they may not be passed on

  once       one answer a fund and trading day, whatever it is. An error, a refusal, a page that is no list or an answer that broke off is
             written down and not tried another way, and after GIVE_UP of them in a row that fund is not asked any more (its entry in
             state.json has to go first). Only when the connection failed is it asked again, RETRY_S later: as often as it takes while
             this PC has no network, else TRIES times that day, because a site can say no by hanging up. Where nothing can be written down
             nothing is asked: the next start would not know of it
  asked as   a plain request under a general name, at these two sites alone: an address that has moved to another site is not followed
  kept       every answer byte for byte in <folder>/<fund>/<UTC time>.csv before anything is read from it, for the recount
             (tools/verify_holders.py). state.json says when each was asked, for which day, what came, and which file is the newest list

Nothing of them is in the repo, on the hosted site or in a log."""
from __future__ import annotations

import csv
import errno
import http.client
import io
import json
import logging
import re
import socket
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlsplit

from . import hostswitch

log = logging.getLogger("feeds.holdings")
NEOS, GLOBAL_X = "NEOS", "Global X"
FUNDS = {"QQQI": NEOS, "SPYI": NEOS, "QQQH": NEOS, "CSHI": NEOS, "QYLD": GLOBAL_X, "XYLD": GLOBAL_X}
ADDRESS = {NEOS: "https://neosfunds.com/wp-admin/admin-ajax.php?action=download_holdings_csv&ticker={fund}",
           GLOBAL_X: "https://assets.globalxetfs.com/funds/holdings/{low}_full-holdings_{day:%Y%m%d}.csv"}
UA = {"User-Agent": "Mozilla/5.0 (market dashboard, one read a day)", "Accept": "text/csv, */*"}
PACE_S = 10                              # between any two requests
RETRY_S = 600                            # after no answer at all
TRIES = 3                                # requests a day that went out and got none
GIVE_UP = 5                              # answers in a row that were no list
MOST = 2_000_000                         # bytes; the longest list has 69,000

TITLE = {"QYLD": "Global X Nasdaq 100 Covered Call ETF", "XYLD": "Global X S&P 500 Covered Call ETF"}     # line 1 of their lists; NEOS names the fund in every row
COLUMNS = {NEOS: ("StockTicker", "Shares", "Date", "Account"), GLOBAL_X: ("Name", "Shares Held")}
OCC = re.compile(r"([A-Z0-9]{1,6}) *(\d{6})([CP])(\d{8})")                                              # "XYZ   300419C00125000"
NAMED = re.compile(r"([A-Z0-9]{1,6}) (?:US )?(\d\d/\d\d/)(?:20)?(\d\d) ([CP])(\d+(?:\.\d+)?)")          # "XYZ US 04/19/30 C125"
DATED = r"(?:\d{1,2}/\d{1,2}(?:/\d{2,4})?|\d{4}-\d\d-\d\d|\d{1,2}-?[A-Z]{3}-?\d{2,4})"
LIKE = re.compile(rf"\d{{6}}[CP]\d{{4}}|\b(?:CALL|PUT)S?\b|{DATED} \$?(?:[CP] ?\$?\d|\d[\d.,]* ?[CP]\b)", re.I)      # an option in one form or another
MONEY = re.compile("cash|payable|receivable|currency|dollar", re.I)                                     # what may be under zero and is no option
NUMBER = re.compile(r"[-($]*\d[\d.,]*[%)]*")


def address(fund: str, day: date) -> str:
    return ADDRESS[FUNDS[fund]].format(fund=fund, low=fund.lower(), day=day)


def _option(text: str) -> Optional[list]:
    """[root, settlement day, "C" or "P", strike] of either form, or None."""
    m = OCC.fullmatch(text)
    if m:
        return [m[1], datetime.strptime(m[2], "%y%m%d").date().isoformat(), m[3], int(m[4]) / 1000]
    m = NAMED.fullmatch(text)
    return m and [m[1], datetime.strptime(m[2] + m[3], "%m/%d/%y").date().isoformat(), m[4], float(m[5])]


def _whole(text: str) -> int:
    n = float(text.replace(",", ""))
    if not n.is_integer():                           # nor is one without an end
        raise ValueError(f"not a number of contracts: {text}")
    return int(n)


def parse(fund: str, raw: bytes) -> dict:
    """{"day": the list's own date, "options": [[root, settlement day, "C" or "P", strike, contracts]]}, a minus for sold. ValueError for anything
    that is no readable list of this fund: a page, another fund's list, a row in another form, anything sold that is not known here (it must not
    pass for "holds none")."""
    if len(raw) > MOST:
        raise ValueError("it is longer than any list")
    try:
        rows, need = [[c.strip() for c in r] for r in csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""))], COLUMNS[FUNDS[fund]]
    except csv.Error as e:
        raise ValueError(e) from None
    head = next((i for i, r in enumerate(rows) if set(need) <= set(r)), None)
    if head is None:
        raise ValueError("its columns are missing")
    at, wide = [rows[head].index(c) for c in need], len(rows[head])
    odd = next((r for r in rows[head + 1:] if len(r) != wide and (any(map(NUMBER.fullmatch, r)) or LIKE.search("|".join(r)))), None)      # a notice at the end has neither
    if odd:
        raise ValueError(f"a row has {len(odd)} columns, not {wide}")
    held = [([r[i] for i in at], r) for r in rows[head + 1:] if len(r) == wide]
    if not held:
        raise ValueError("it has no holdings")
    if FUNDS[fund] == NEOS:
        days, names, own = {x[2] for x, _ in held}, {x[3] for x, _ in held}, fund
    else:
        names, own = {",".join(rows[0]).casefold()} if head else {"nobody"}, TITLE[fund].casefold()
        days = set(re.findall(r"as of (\d\d/\d\d/\d{4})", " ".join(c for r in rows[:head] for c in r)))
    if names != {own}:
        raise ValueError(f"it is the list of {', '.join(sorted(names))[:60]}")
    if len(days) != 1:
        raise ValueError("it has no date" if not days else "it has several dates")
    options = []
    for x, r in held:
        o = _option(x[0])
        if o:
            options.append([*o, _whole(x[1])])
        elif LIKE.search("|".join(r)) or x[1].startswith(("-", "(")) and not MONEY.search(x[0]):
            raise ValueError(f"an option or something else sold, in a form not known here: {x[0][:40]}")
    return {"day": datetime.strptime(days.pop(), "%m/%d/%Y").date().isoformat(), "options": options}


def _went_out(e: Exception) -> bool:
    """Did a request that got no answer leave this PC? Not where the host is switched off or there is no network here: no name, no way."""
    e = getattr(e, "reason", None) or e
    return not isinstance(e, (socket.gaierror, hostswitch.HostOff)) and getattr(e, "errno", None) not in (errno.ENETDOWN, errno.ENETUNREACH, errno.EHOSTUNREACH)


class _Stay(urllib.request.HTTPRedirectHandler):
    """The owner's yes is for these two sites, by https: a redirect to anything else is not followed."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        site = lambda url: (urlsplit(url).hostname or "").removeprefix("www.")
        if site(newurl) != site(req.full_url) or urlsplit(newurl).scheme != "https":
            to = re.match(r"[\w.-]{0,60}", site(newurl), re.A)[0]        # a name, no sentence
            raise urllib.error.HTTPError(req.full_url, code, f"moved to {to} ({urlsplit(newurl).scheme})", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class FundLists:
    def __init__(self, folder: Path, day_out: Callable[[float], date], clock: Callable[[], float] = time.time,
                 opener: Optional[Callable] = None, wait: Callable[[float], object] = time.sleep):
        """day_out(now): the newest trading day whose lists are out (the calendar is the shell's). wait: a pause; a true answer ends the round."""
        self.folder, self.day_out, self.clock, self.wait = Path(folder), day_out, clock, wait
        self.opener = opener or urllib.request.build_opener(_Stay()).open
        self.lists: dict = {}                    # {fund: its newest readable list (parse)}
        self.state: dict = {}                    # {fund: {"tried", "tries": {day: n}, "for", "ok", "day", "file", "error", "bad"}}
        self.unsaved: Optional[str] = None       # why state.json could not be written the last time
        try:                                     # a hand may have been at it (GIVE_UP): what is no entry of a fund does not count
            got = json.loads((self.folder / "state.json").read_text(encoding="utf-8-sig"))
            self.state = {f: x for f, x in got.items() if f in FUNDS and isinstance(x, dict)}
        except (OSError, ValueError, AttributeError):
            pass
        for fund, x in self.state.items():
            try:
                if x.get("file"):
                    self.lists[fund] = parse(fund, (self.folder / fund / x["file"]).read_bytes())
            except (OSError, ValueError, TypeError) as e:
                x["error"] = f"the kept list cannot be read: {type(e).__name__}: {e}"[:200]

    def due(self) -> list:
        """The funds to ask now."""
        now = self.clock()
        day = self.day_out(now).isoformat()
        said = lambda f, k, none: self.state.get(f, {}).get(k) or none
        return [f for f in FUNDS if said(f, "for", "") < day and said(f, "bad", 0) < GIVE_UP and now - said(f, "tried", 0.0) >= RETRY_S]

    def refresh(self) -> None:
        if self.unsaved:
            self._save()
        for i, fund in enumerate(self.due()):
            if i and self.wait(PACE_S):
                return
            self._ask(fund)

    def _ask(self, fund: str) -> None:
        now = self.clock()
        day, x, raw, why = self.day_out(now), self.state.setdefault(fund, {}), None, None
        x["tried"] = now
        if not self._save():
            x["error"] = f"not asked, nothing can be written down: {self.unsaved}"
            return
        try:
            raw = self._get(address(fund, day))
        except urllib.error.HTTPError as e:              # an answer, and it is no
            why = f"HTTP {e.code} {e.reason}"[:120]
        except http.client.IncompleteRead as e:          # a list without its end would pass for one that holds less
            why = f"what came broke off after {len(e.partial):,} bytes"
        except Exception as e:                           # noqa: BLE001 - no answer
            why, n = f"no answer: {type(e).__name__}: {e}"[:200], (x.get("tries") or {}).get(day.isoformat(), 0) + _went_out(e)
            x["tries"] = {day.isoformat(): n}
            if n < TRIES:
                x["error"] = why
                self._save()
                return
        x["for"], when = day.isoformat(), datetime.fromtimestamp(now, timezone.utc)
        if raw is not None:
            f = self.folder / fund / f"{when:%Y%m%dT%H%M%SZ}.csv"
            try:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.with_suffix(".part").write_bytes(raw)
                f.with_suffix(".part").replace(f)        # whole or not at all
                got = parse(fund, raw)
                self.lists = {**self.lists, fund: got}
                x.update(ok=when.isoformat(), day=got["day"], file=f.name)
            except OSError as e:
                why = f"what came could not be kept: {e.strerror or e}"[:200]
            except ValueError as e:
                why = f"what came is no list: {e}"[:200]
        x["error"], x["bad"] = why, (x.get("bad") or 0) + 1 if why else 0
        self._save()

    def _get(self, url: str) -> bytes:
        hostswitch.check(url)
        with self.opener(urllib.request.Request(url, headers=UA), timeout=30) as r:
            raw = r.read(MOST + 1)
            left = getattr(r, "length", None)            # http.client says nothing when the end comes before the size it was told
            if left and len(raw) <= MOST:
                raise http.client.IncompleteRead(raw, left)
            return raw

    def _save(self) -> bool:
        """False when the state could not be written: self.unsaved says why, and the next round tries again."""
        tmp = self.folder / "state.json.tmp"
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(self.state, indent=1), encoding="utf-8")
            tmp.replace(self.folder / "state.json")
            self.unsaved = None
        except OSError as e:
            self.unsaved = e.strerror or str(e)
            log.warning("the state of the funds' lists could not be written: %s", self.unsaved)
        return self.unsaved is None
