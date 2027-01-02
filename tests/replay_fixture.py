"""A made-up trading day saved the way the app saves Tradier's answers, for the replay's browser tests. Every price comes
from the synthetic chain (gexsys/providers/synthetic.py): no real quote is in it, and no Tradier data is in this repo."""
from __future__ import annotations

import email.utils
import http.client
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import time
import urllib.request
import zlib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from gexpro.ghosts import MOST, join
from gexsys import marketcal
from gexsys.basis import model_basis
from gexsys.models import OptionType
from gexsys.providers import tradier_raw
from gexsys.providers.synthetic import make_chain

ROOT = Path(__file__).resolve().parents[1]
DAY = date(2026, 12, 22)
SPOT = {"NDX": 20000.0, "QQQ": 20000.0 / 41.0, "SPX": 5800.0, "SPY": 580.0}
PAIRS = {"NDX": "QQQ", "SPX": "SPY"}
# ET times of the passes: before the open, through the first hour (the browser tests make Tradier fail in it), midday
TIMES = ("09:25", "09:31", "09:33", "09:36", "09:41", "09:46", "10:01", "10:11", "10:21", "10:41", "10:51", "11:01")
DTES = (0, 1, 3, 9)
READY = 10                              # passes (both markets) after which every page has something to show: 9:41 AM
MOVE = {"NQ": 170.0, "ES": 49.0}        # the day's expected move in index points, as the evening before priced it


def price(sym: str, t: datetime) -> float:
    """The made-up path: a slow wave of about half a percent, the same for the index, its ETF and its futures."""
    return SPOT[sym] * (1 + 0.004 * math.sin(t.timestamp() / 2400.0) + 0.0005 * math.sin(t.timestamp() / 300.0))


def _chain(sym: str, t: datetime) -> dict:
    """{expiration: [row, ...]} as Tradier's chain rows."""
    out: dict = {}
    ms = int((t - timedelta(seconds=3)).timestamp() * 1000)
    for c in make_chain(sym, spot=price(sym, t), asof=t, dtes=DTES, n_strikes=40).contracts:
        exp = c.expiration.astimezone(marketcal.NY).date().isoformat()
        out.setdefault(exp, []).append({
            "symbol": c.symbol, "root_symbol": c.root, "option_type": "call" if c.option_type == OptionType.CALL else "put",
            "strike": c.strike, "expiration_date": exp, "contract_size": 100, "bid": round(c.bid, 2), "ask": round(c.ask, 2),
            "last": round(c.last, 2), "volume": int(c.volume), "open_interest": int(c.open_interest), "bid_date": ms,
            "ask_date": ms, "trade_date": ms,
            "greeks": {"mid_iv": round(c.iv, 4), "smv_vol": round(c.iv, 4), "updated_at": f"{t:%Y-%m-%d %H:%M:%S}"}})
    return out


def write_raw(root: Path) -> None:
    store = tradier_raw.RawStore(root)
    for n, hm in enumerate(TIMES):
        for m, (index, etf) in enumerate(PAIRS.items()):
            t = datetime.combine(DAY, datetime.strptime(hm, "%H:%M").time(), marketcal.NY).astimezone(timezone.utc) + timedelta(seconds=2 + 20 * m)

            def save(path: str, params: dict, body: dict) -> None:
                nonlocal t
                store.save(index, path, params, 200, {"Date": email.utils.format_datetime(t.replace(microsecond=0), usegmt=True)},
                           json.dumps(body).encode(), now=t)
                t += timedelta(milliseconds=150)
            start = t
            save("/markets/quotes", {"symbols": f"{index},{etf}"}, {"quotes": {"quote": [
                {"symbol": s, "last": round(price(s, start), 2), "prevclose": round(SPOT[s] * 0.997, 2),
                 "trade_date": 0 if s == "NDX" else int(start.timestamp() * 1000)} for s in (index, etf)]}})
            for s in (index, etf):
                rows = _chain(s, start)
                if n == 0:
                    save("/markets/options/expirations", {"symbol": s, "includeAllRoots": "true"}, {"expirations": {"date": sorted(rows)}})
                for exp, r in sorted(rows.items()):
                    save("/markets/options/chains", {"symbol": s, "expiration": exp, "greeks": "true"}, {"options": {"option": r}})


def write_evening(root: Path) -> None:
    """One calculation of each market from ten minutes before the last close, with no more in it than the expected move held for the day."""
    at = marketcal.last_close(marketcal.rth_open_dt(DAY)).astimezone(timezone.utc) - timedelta(minutes=10)
    for m, points in MOVE.items():
        folder = root / f"{m}-TRADIER" / f"{at:%Y%m%d}"
        folder.mkdir(parents=True)
        (folder / f"{at:%H%M%S}_000000.json").write_text(json.dumps({"asof": at.isoformat(), "status": "OK", "chain": "tradier", "extras": {"expected_move": {
            "daily_points": points, "daily_iv": 0.16, "daily_method": "forward variance between session expirations", "daily_iv_expiry": DAY.isoformat()}}}), encoding="utf-8")


def write_bars(root: Path, days: int = 3) -> None:
    """1-minute bars of the index (cash hours) and the futures (from 6 PM the evening before), the archive's format."""
    d = DAY
    for _ in range(days):
        folder = root / d.isoformat()
        folder.mkdir(parents=True)
        o, c = marketcal.rth_open_dt(d), marketcal.rth_close_dt(d)
        for name, sym, first in (("NDX", "NDX", o), ("GSPC", "SPX", o), ("NQF", "NDX", o - timedelta(hours=15, minutes=30)),
                                 ("ESF", "SPX", o - timedelta(hours=15, minutes=30))):
            f = model_basis(sym, o) if name.endswith("F") else 1.0
            bars, t = [], first
            while t < c:
                a, b = price(sym, t) * f, price(sym, t + timedelta(minutes=1)) * f
                bars.append([int(t.timestamp()), round(a, 2), round(max(a, b) * 1.0001, 2), round(min(a, b) * 0.9999, 2), round(b, 2),
                             500 if name.endswith("F") else 0])
                t += timedelta(minutes=1)
            (folder / f"{name}-1m.json").write_text(json.dumps({"bars": bars}), encoding="utf-8")
        d = marketcal.previous_trading_day(d)


def ghosts() -> dict:
    """GET /api/ghosts once the made-up day's plan is frozen: twenty sessions before it, each a random walk in 5-minute steps. The minutes name no
    session, so the roll week's real bars (reactions.corrected) stay out. One answer for both markets, as every page answer here."""
    def plan(d: date, i: int) -> list:
        return [("tradier" if i < 8 else "occ", {"session": d.isoformat(), "market": "NQ", "plan": {
            "em": 200.0, "ref": SPOT["NDX"], "em_def": "close_v1", "ratio": 1.0, "regime": ("POSITIVE", "NEGATIVE", "INDETERMINATE")[i % 3],
            "asof": f"{d}T14:20:00+00:00", "frozen_at": f"{d}T15:05:00+00:00", "rebuilt": i > 14}})]
    rnd, d, rows = random.Random(20261222), DAY, []
    for i in range(MOST):
        d = marketcal.previous_trading_day(d)
        n, p, bars = int((marketcal.rth_close_dt(d) - marketcal.rth_open_dt(d)).total_seconds() // 60), SPOT["NDX"], []
        for m in range(0, n, 5):
            q = p + rnd.gauss(0, 22)
            bars.append([m, round(max(p, q) + 5, 2), round(min(p, q) - 5, 2), round(q, 2)])
            p = q
        rows.append(join(d, plan(d, i), {"bars": bars, "index_open": SPOT["NDX"], "ratio": 1.0}))
    return {"now": f"{DAY}T15:05:00+00:00", "market": "NQ", "most": MOST, "names": {"tradier": "Tradier chain", "occ": "OCC estimate"},
            "open": join(DAY, plan(DAY, 0), None), "sessions": rows, "left_out": []}


def write_pages(path: Path) -> None:
    """tests/fixtures/replay/pages.json (what the hosted site showed on 22 Dec 2026, cut short, with made-up posts) with
    the four index and futures quotes on the made-up path."""
    pages = json.loads((ROOT / "tests" / "fixtures" / "replay" / "pages.json").read_text(encoding="utf-8"))
    t = marketcal.rth_open_dt(DAY) + timedelta(minutes=5)
    for q in pages["/api/quotes"]["quotes"]:
        sym = {"NQ": "NDX", "ES": "SPX", "NDX": "NDX", "SPX": "SPX"}.get(q["label"])
        if sym:
            f = model_basis(sym, t) if q["label"] in ("NQ", "ES") else 1.0
            p, was = round(price(sym, t) * f, 2), round(SPOT[sym] * 0.997 * f, 2)
            q.update(price=p, prev=was, change=p - was, pct=100 * (p / was - 1), time=t.astimezone(timezone.utc).isoformat())
    pages["/api/ghosts"] = ghosts()
    path.write_text(json.dumps(pages), encoding="utf-8")


def write_notes(root: Path) -> None:
    """Made-up plans for the developer dashboard: no test reads or marks the owner's."""
    (root / "ideas").mkdir(parents=True)
    (root / "looks").mkdir()
    (root / "ideas" / "ideas.json").write_text(json.dumps([
        {"id": "first", "title": "First idea", "size": "Small", "where": "Levels", "see": "What the trader sees.", "change": "What they do.", "look": "plain"},
        {"id": "second", "title": "Second idea", "size": "Large", "where": "News", "see": "Something else.", "sketch": [800, 400]},
        {"id": "done", "title": "Third idea", "size": "Small", "where": "News", "see": "It is there.", "built": "Built on 22 Dec."}]), encoding="utf-8")
    (root / "looks" / "looks.json").write_text(json.dumps([
        {"id": "plain", "name": "Plain", "file": "plain.html", "page": "cockpit", "shot": "plain.png", "for": "A page of its own. With more to say.", "better": ["Less"], "takes": "Little."},
        {"id": "skin", "name": "Skin", "file": "skin.css", "page": "levels", "skin": True, "for": "The app in other clothes.", "better": ["Calm"], "takes": "Little."},
        {"id": "rule", "name": "One rule", "file": "plain.html", "strategy": True, "for": "A way to trade."}]),
        encoding="utf-8")
    (root / "looks" / "pairs.json").write_text(json.dumps([
        {"id": "chart", "title": "The chart elsewhere", "day": "27 Dec", "what": "Its lines", "file": "plain.html", "size": [800, 400], "how": "Drawn by a test.", "code": "`one.pine`",
         "at": [{"name": "10:00 AM", "NQ": "Look at NQ.", "ES": "Look at ES."}, {"name": "12:30 PM", "NQ": "NQ at noon.", "ES": "ES at noon."}], "told": [["Better now", ["Fewer words", "One <b>"]]]}]),
        encoding="utf-8")
    (root / "todo.json").write_text(json.dumps([
        {"id": "todo-sounds", "what": "Hear each sound", "how": "In `Settings`.", "takes": "1 min"},
        {"id": "todo-old", "what": "Delete the old branches?", "how": "Nothing is lost.", "ask": True},
        {"id": "rule-build", "what": "Build it?", "how": "Its page says how.", "ask": True, "of": "rule"},
        {"id": "on-later", "what": "The first answers", "on": "2099-01-05T09:30:00-05:00"}]), encoding="utf-8")
    stands = "<p id=p></p><script>p.textContent = location.search; document.documentElement.dataset.ready = 1</script>"      # as notes/looks/look.js says it; only the sketch has the app's colours
    (root / "looks" / "idea.html").write_text("<!DOCTYPE html><meta charset=\"utf-8\"><title>sketch</title><style>:root{--page:#111}</style>" + stands, encoding="utf-8")
    (root / "looks" / "plain.html").write_text("<!DOCTYPE html><meta charset=\"utf-8\"><title>plain</title>" + stands, encoding="utf-8")
    (root / "looks" / "plain.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"".join(len(d).to_bytes(4, "big") + k + d + zlib.crc32(k + d).to_bytes(4, "big") for k, d in (
        (b"IHDR", (1).to_bytes(4, "big") * 2 + b"\x08\0\0\0\0"), (b"IDAT", zlib.compress(b"\0\x80")), (b"IEND", b""))))                    # one grey dot
    (root / "looks" / "skin.css").write_text("body{letter-spacing:7px}", encoding="utf-8")


# what the demo's level bubbles say: from which minute after the open to which, when most of it traded, the side price came from, how it ended, the
# names, a heavy line, times the usual (or why there is none), and the orders in thousands: before, after, traded
BUBBLES = ((3, 14, 7, "below", "turned", ("C2",), True, 3.6, None, (152, 134, 412)),
           (15, 21, 17, "above", "through", ("Ab1",), False, 4.1, None, (120, 18, 131)),
           (24, 33, 27, "above", "turned", ("P2",), False, 1.4, None, (90, 81, 40)),
           (43, 50, 46, "above", "through", (), True, 2.2, None, (140, 21, 35)),
           (57, 61, 59, "above", "through", ("P3",), False, 2.8, None, None),
           (68, 74, 71, "above", "through", ("P1",), False, None, "the live feed was away for some of these minutes", (80, 60, 30)),
           (87, 101, 91, "above", "turned", ("PW",), True, 11.5, None, (210, 175, 650)))


def level2(clock) -> dict:
    """{route: answer(query)} for the demo (tools/demo.py): an order book round the made-up path and a bubble of every kind on it."""
    etf, wide = {"NQ": "QQQ", "ES": "SPY"}, {"NQ": 5.0, "ES": 1.0}
    first = marketcal.rth_open_dt(DAY)

    def fut(m: str, t: datetime) -> float:
        sym = {"NQ": "NDX", "ES": "SPX"}[m]
        return price(sym, t) * model_basis(sym, first)

    def book(q: dict) -> tuple:
        now, m = clock(), (q.get("market") or [""])[0]
        out = {"on": True, "since": first.timestamp() - 3600, "ended": None, "why": None}
        if m not in etf:
            return 200, out
        t = datetime.fromtimestamp(now, timezone.utc)
        mid = round(price(etf[m], t), 2) + 0.005
        rows = []
        for side in (1, -1):
            for k in range(60):
                cents = round((mid - side * (0.005 + k / 100)) * 100)
                rnd = random.Random(cents * 7 + int(now // 20))
                rows.append([side, cents / 100, round(rnd.uniform(300, 2500) * (9 if cents % 25 == 0 else 1))])
        return 200, dict(out, market=m, symbol=etf[m], t=now, venues=["NYSE Arca", "Nasdaq"], bid=round(mid - 0.005, 2), ask=round(mid + 0.005, 2),
                         mid=mid, fut=round(fut(m, t), 2), reach=[round(mid - 0.595, 2), round(mid + 0.595, 2)], rows=rows, got=now)

    def bubbles(q: dict) -> tuple:
        now, m = clock(), (q.get("market") or [""])[0]
        if m not in etf:
            return 400, {"error": "market is NQ or ES"}
        out = []
        for i, (a, z, mid, came, ended, names, heavy, times, why, orders) in enumerate(BUBBLES):
            at, end, t = (int(first.timestamp()) + 60 * k for k in (a, z, mid))
            if at > now:
                break
            over, usual = now >= end, 400 + 30 * i
            grown = 1.0 if over else min(1.0, (now - at) / max(1, end - at))
            told = times is not None and now >= at + 300
            b = {"price": round(4 * fut(m, datetime.fromtimestamp(t, timezone.utc))) / 4, "names": list(names), "heavy": heavy, "from": came, "at": at,
                 "end": end if over else None, "ended": ended if over else None, "n": i + 1, "t": min(t, int(now)), "size": round(usual * (times or 1) * grown),
                 "usual": usual if told else None, "times": round(times * grown, 2) if told else None, "why": None if told else why or "its first five minutes are not over", "orders": None}
            if orders:
                before, after, traded = (1000 * x for x in orders)
                after, traded = round(before - (before - after) * grown), round(traded * grown)
                left = after / before
                word = ("refilled" if traded >= before else "stood") if left >= 0.7 else "eaten" if traded >= before - after else "pulled"
                b["orders"] = {"before": before, "after": after, "traded": traded, "left": round(left, 2), "told": word,
                               "pulled": max(0, before - after - traded) if word == "pulled" else 0, "to": int(min(now, end))}
            out.append(b)
        look, waiting = book({"market": [m]})[1], []
        for p in [float(x) for x in ",".join(q.get("at") or []).split(",") if x][:24]:
            side, f = 1 if p < look["fut"] else -1, look["mid"] / look["fut"]
            lo, hi = (p - wide[m]) * f, (p + wide[m]) * f
            if look["reach"][0] <= lo and hi <= look["reach"][1]:
                shares = sum(n for s, c, n in look["rows"] if s == side and lo <= c <= hi)
                waiting.append({"price": p, "side": side, "shares": shares, "times": round(shares / (2000 * 100 * (hi - lo)), 2)})
        return 200, {"market": m, "day": DAY.isoformat(), "live": True, "asof": int(now), "band": wide[m], "symbol": etf[m], "heard": 0.7, "why": None,
                     "bubbles": out, "waiting": {"asof": now, "list": waiting}, "login": True}
    return {"/api/order-book": book, "/api/level-bubbles": bubbles}


def write_day(folder: Path) -> None:
    write_raw(folder / "raw")
    write_evening(folder / "snapshots")
    write_bars(folder / "bars")
    write_pages(folder / "pages.json")
    write_notes(folder / "notes")


class Server:
    """gexpro/day_replay.py in a process of its own on the made-up day, stepped by the tests (--speed 0)."""

    def __init__(self, folder: Path, *args: str):
        fd, name = tempfile.mkstemp(prefix="replay-", suffix=".log", dir=folder)      # one each: its address is read from it
        self.log = open(fd, "w", encoding="utf-8")
        self.log_path = Path(name)
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "gexpro.day_replay", "--day", DAY.isoformat(), "--speed", "0", "--port", "0", "--raw", str(folder / "raw"),
             "--bars", str(folder / "bars"), "--snapshots", str(folder / "snapshots"), "--pages", str(folder / "pages.json"), "--notes", str(folder / "notes"), *args],
            cwd=ROOT, stdout=self.log, stderr=subprocess.STDOUT,
            env=dict(os.environ, TMP=str(folder), TEMP=str(folder), TMPDIR=str(folder), PYTHONUTF8="1"))
        end = time.monotonic() + 60
        while time.monotonic() < end:
            text = self.text()
            if "http://127.0.0.1:" in text:
                self.url = "http://127.0.0.1:" + text.split("http://127.0.0.1:", 1)[1].split()[0]
                return
            if self.proc.poll() is not None:
                break
            time.sleep(0.05)
        self.close()
        raise RuntimeError("the replay did not start:\n" + text[-3000:])

    def text(self) -> str:
        return self.log_path.read_text(encoding="utf-8", errors="replace")

    def get(self, path: str):
        with urllib.request.urlopen(self.url + path, timeout=30) as r:
            return json.loads(r.read())

    def post(self, path: str) -> dict:
        req = urllib.request.Request(self.url + path, method="POST", headers={"X-GEX-Action": "1"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())

    def next(self, n: int = 1) -> dict:
        return self.post(f"/api/replay/next?n={n}")

    def kill(self) -> None:
        """Gone without a word, as after a crash; its folder is inside the caller's (TMP)."""
        self.proc.kill()
        self.proc.wait(10)

    def close(self) -> None:
        try:
            if self.proc.poll() is None:
                self.post("/api/replay/stop")
                self.proc.wait(10)
        except (OSError, AttributeError, subprocess.TimeoutExpired, http.client.HTTPException, ValueError):
            self.kill()            # no url: it never started; or gone before its last answer was read (GitHub, 24 Dec 2026)
        self.log.close()
