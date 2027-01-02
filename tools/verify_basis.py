"""Independent recount of the futures mapping (gexsys/basis.py, marketcal.chart_contract; roll-week fix, 20 Dec 2026).

  python tools/verify_basis.py               Yahoo's last 5 days (almost 8 where it has none for 5), fetched once and fed to both sides
  python tools/verify_basis.py --raw DIR     saved Yahoo responses instead: DIR/<symbol without ^ = .>_1m.json

Shares NOTHING with gexsys's code but the raw Yahoo bytes:
  calendar  its own third Fridays, roll dates (third Friday - 8 days), Globex day (17:00 ET on belongs to the next day,
            weekends skipped) and June expiries moved to Thursday for Juneteenth; every 15 minutes from 1 Sep 2026 to
            31 Dec 2027, NQ and ES: the contract, Yahoo's symbol, the 09:30 ET expiry and exp((r - q) T) against
            gexsys's. (It skips no exchange holiday: no holiday sits next to a roll date in the range, so the contract
            cannot differ; the sweep would show it.)
  measured  the responses for the contract, NQ=F / ES=F and the index, parsed here: the 15-minute median of
            futures / index over the minutes both traded (the newest 15 without an hour's gap between them; from 23 Dec
            2026 a session's first minutes no longer count alone), not older than an hour
            before the last close (its own closes: 16:00 ET, 13:00 ET on a day the index stopped by 13:05), inside
            0.98-1.05, the minute moves agreeing in sign 75% of the last 120 (at least 20), within 0.4% of the
            contract's own carry model; the contract first, the continuous series second. At every half hour of
            each session in the responses and 30 minutes after each close: the ratio, its time and the series used;
            30 minutes after a 16:00 close also the futures-implied index price (newest futures minute, at most 20
            minutes old and after the close, over the close's ratio). Times run to the newest bar in the responses,
            from the first session whose previous close they hold.
  settle    (24 Dec 2026) the day a stock bought in a session is paid for (T+1), from the exchange and bank holidays
            written out below, every session of 2026 and 2027, against marketcal.settlement_date. At 8:00 and 9:35 ET,
            when a session has no 15 minutes of its own: the last session's ratio times exp(-(r D - q N) / 365), D the
            days between the two payment days and N between the two sessions; at 8:00 also the futures-implied index.
Tolerances (fixed before running): contracts, symbols, expiries, series used, times and every accept / reject exact;
ratios, models and prices 1e-12 relative.
"""
from __future__ import annotations

import io
import json
import math
import statistics
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gexsys import basis, marketcal  # noqa: E402
from gexsys.providers.base import guard_redirects  # noqa: E402

NY = ZoneInfo("America/New_York")
R, Q = 0.04, {"NDX": 0.007, "SPX": 0.013}
ROOT = {"NDX": "NQ", "SPX": "ES"}
INDEX = {"NDX": "^NDX", "SPX": "^GSPC"}
CODE = {3: "H", 6: "M", 9: "U", 12: "Z"}
TOL = 1e-12
UA = {"User-Agent": "Mozilla/5.0 (INTRAQ verify)"}


# ------------------------------------------------------------------------------------------- calendar, own code
def third_friday(y: int, m: int) -> date:
    d = date(y, m, 15)
    return d + timedelta(days=(4 - d.weekday()) % 7)


def expiry_day(y: int, m: int) -> date:
    f = third_friday(y, m)
    if m == 6 and (f.day == 19 or (f.day == 18 and date(y, 6, 19).weekday() == 5)):    # Juneteenth, or its Friday
        f -= timedelta(days=1)
    return f


def globex(t: datetime) -> date:
    e = t.astimezone(NY)
    d = e.date() + timedelta(days=1 if e.time() >= time(17, 0) else 0)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def contract(root: str, t: datetime) -> tuple[str, str, datetime]:
    """(code, Yahoo symbol, expiry at 09:30 ET): the first quarterly whose roll date is after t's Globex day."""
    g = globex(t)
    y, m = g.year, ((g.month - 1) // 3 + 1) * 3
    while third_friday(y, m) - timedelta(days=8) <= g:
        y, m = (y + 1, 3) if m == 12 else (y, m + 3)
    return f"{root}{CODE[m]}{y % 10}", f"{root}{CODE[m]}{y % 100:02d}.CME", datetime.combine(expiry_day(y, m), time(9, 30), NY)


# the exchange's full closures, and the two days it trades while the banks (so the payments) are closed, by hand
SHUT = {date(*x) for x in ((2026, 1, 1), (2026, 1, 19), (2026, 2, 16), (2026, 4, 3), (2026, 5, 25), (2026, 6, 19), (2026, 7, 3),
                           (2026, 9, 7), (2026, 11, 26), (2026, 12, 25), (2027, 1, 1), (2027, 1, 18), (2027, 2, 15), (2027, 3, 26),
                           (2027, 5, 31), (2027, 6, 18), (2027, 7, 5), (2027, 9, 6), (2027, 11, 25), (2027, 12, 24))}
BANKS = {date(2026, 10, 12), date(2026, 11, 11), date(2027, 10, 11), date(2027, 11, 11)}


def trades(d: date) -> bool:
    return d.weekday() < 5 and d not in SHUT


def paid_on(d: date) -> date:
    """The payment day of a stock bought on session d (known to the end of 2027)."""
    return next(x for x in (d + timedelta(days=i) for i in range(1, 12)) if trades(x) and x not in BANKS)


def session_of(t: datetime) -> date:
    """The session t belongs to: from 17:00 ET on, and on days without one, the next."""
    e = t.astimezone(NY)
    first = e.date() + timedelta(days=int(e.hour >= 17 and trades(e.date())))
    return next(x for x in (first + timedelta(days=i) for i in range(12)) if trades(x))


def interest(src: str, a: date, b: date) -> float:
    """The ratio's change from session a to session b."""
    return math.exp((Q[src] * (b - a).days - R * (paid_on(b) - paid_on(a)).days) / 365)


def model(src: str, t: datetime) -> float:
    return math.exp((R - Q[src]) * max(0.0, (contract(ROOT[src], t)[2] - t).total_seconds()) / (365 * 86400))


def sweep() -> list[str]:
    bad, n = [], 0
    t, end = datetime(2026, 9, 1, tzinfo=NY), datetime(2027, 12, 31, 23, 45, tzinfo=NY)
    while t <= end:
        for src, root in ROOT.items():
            n += 1
            code, sym, exp = contract(root, t)
            got = (basis.futures_expiry(root, t), basis.yahoo_contract(root, t))
            if got != ((code, exp), sym):
                bad.append(f"calendar {root} {t:%Y-%m-%d %H:%M}: gexsys {got}, here {(code, exp), sym}")
            m = basis.model_basis(src, t)
            if abs(m / model(src, t) - 1) > TOL:
                bad.append(f"model {src} {t:%Y-%m-%d %H:%M}: gexsys {m!r}, here {model(src, t)!r}")
        t += timedelta(minutes=15)
    d, k = date(2026, 1, 2), 0
    while d < date(2027, 12, 23):
        if trades(d) or marketcal.is_trading_day(d):
            k += 1
            if not (trades(d) and marketcal.is_trading_day(d)) or paid_on(d) != marketcal.settlement_date(d):
                bad.append(f"payment day of {d}: gexsys {marketcal.settlement_date(d)}, here {paid_on(d)}")
        d += timedelta(days=1)
    print(f"calendar: {n} times x contract, symbol, expiry and model, {k} payment days; {len(bad)} differ")
    return bad


# ------------------------------------------------------------------------------------------- measured, own code
def parse(raw: bytes) -> dict:
    r = json.loads(raw)["chart"]["result"][0]
    out = {}
    for ts, c in zip(r.get("timestamp") or [], r["indicators"]["quote"][0].get("close") or []):
        if c is not None and c > 0:
            out[ts // 60 * 60] = c
    return out


def closes(idx: dict) -> list[datetime]:
    """The sessions' closes: days with at least 100 index minutes (Yahoo appends one stray newest bar to a response
    that ends earlier: 18 Dec 2026's lone bar in a 9-13 Dec request)."""
    days: dict = {}
    for ts in idx:
        d = datetime.fromtimestamp(ts, NY).date()
        days.setdefault(d, []).append(ts)
    return sorted(datetime.combine(d, time(13, 0) if datetime.fromtimestamp(max(v), NY).time() <= time(13, 5)
                                   else time(16, 0), NY) for d, v in days.items() if len(v) >= 100)


def measure(fut: dict, idx: dict, t: datetime, last_close: datetime, mdl: float):
    end = t.timestamp()
    both = sorted(x for x in idx if x <= end and x in fut)
    if not both:
        return None
    sessions = [[both[0]]]                                  # oldest first, split at every gap of more than an hour
    for a, b in zip(both, both[1:]):
        if b - a > 3600:
            sessions.append([])
        sessions[-1].append(b)
    full = [s for s in sessions if len(s) >= 15]
    run = (full or sessions)[-1][-15:]
    ratio = statistics.median([fut[x] / idx[x] for x in run])
    newest = datetime.fromtimestamp(run[-1], timezone.utc)
    if newest < last_close - timedelta(hours=1) or not 0.98 < ratio < 1.05:
        return None
    pairs = [x for x in sorted(idx) if x <= end and x - 60 in idx and x in fut and x - 60 in fut][-120:]
    moves = [(fut[x] - fut[x - 60], idx[x] - idx[x - 60]) for x in pairs]
    moves = [(a, b) for a, b in moves if a != 0 and b != 0]
    if len(moves) < 20 or sum((a > 0) == (b > 0) for a, b in moves) < 0.75 * len(moves):
        return None
    if abs(ratio / mdl - 1) > 0.004:
        return None
    return ratio, newest


def own(src: str, raw: dict, t: datetime, cl: list[datetime]):
    last = max((c for c in cl if c <= t), default=None)
    if last is None:
        return None
    idx = parse(raw[INDEX[src]])
    sym = contract(ROOT[src], t)[1]
    for s in (sym, ROOT[src] + "=F"):
        if s in raw:
            got = measure(parse(raw[s]), idx, t, last, model(src, t))
            if got:
                a, b = got[1].astimezone(NY).date(), session_of(t)
                return got[0] * (interest(src, a, b) if b > a else 1.0), got[1], s
    return None


def own_implied(src: str, raw: dict, t: datetime, cl: list[datetime], got):
    if not got:
        return None
    fut = parse(raw[got[2]])
    seen = {x: p for x, p in fut.items() if x <= t.timestamp()}
    if not seen or t.timestamp() - max(seen) > 1200:        # the bars stopped: the last trade the answer names
        meta = json.loads(raw[got[2]])["chart"]["result"][0].get("meta") or {}
        if meta.get("regularMarketPrice") and 0 <= t.timestamp() - meta.get("regularMarketTime", 0) <= 1200:
            seen = {meta["regularMarketTime"]: meta["regularMarketPrice"]}
    if not seen:
        return None
    when = datetime.fromtimestamp(max(seen), timezone.utc)
    if t - when > timedelta(minutes=20) or when < max(c for c in cl if c <= t):
        return None
    return seen[max(seen)] / got[0]


def recount(raw: dict) -> list[str]:
    bad, n, m = [], 0, 0

    def opener(req, timeout=15):
        sym = urllib.parse.unquote(req.full_url.split("/chart/")[1].split("?")[0])
        if sym not in raw:
            raise OSError(f"{sym} not in the responses")
        return io.BytesIO(raw[sym])
    newest = max(max(parse(b)) for b in raw.values() if parse(b)) + 60
    for src in ROOT:
        if INDEX[src] not in raw:
            bad.append(f"no {INDEX[src]} response")
            continue
        cl = closes(parse(raw[INDEX[src]]))
        times = []
        for c in cl:
            o = datetime.combine(c.date(), time(9, 30), NY)
            times += [o + timedelta(minutes=30 * k) for k in range(1, 14) if o + timedelta(minutes=30 * k) <= c]
            times += [c + timedelta(minutes=30), o - timedelta(minutes=90), o + timedelta(minutes=5)]
        times = [t for t in times if t.timestamp() <= newest and any(c <= t for c in cl)]
        for t in times:
            basis._cache.clear()
            with mock.patch.object(basis.urllib.request, "urlopen", opener), mock.patch.object(basis.log, "warning"):
                ob = basis.observed_basis(src, t)
                after = t.astimezone(NY).time() in (time(16, 30), time(8, 0))
                if after:
                    i = parse(raw[INDEX[src]])
                    held = i[max(x for x in i if x <= t.timestamp())]
                    fi = basis.futures_implied(src, held, t)
            mine = own(src, raw, t, cl)
            n += 1
            g = (ob[0], ob[1], ob[3]) if ob else None
            if (g is None) != (mine is None) or (g and (g[1:] != mine[1:] or abs(g[0] / mine[0] - 1) > TOL)):
                bad.append(f"{src} {t.astimezone(NY):%m-%d %H:%M} ET: gexsys {g}, here {mine}")
            if after:
                m += 1
                p = own_implied(src, raw, t, cl, mine)
                gp = fi.get("price")
                if (gp is None) != (p is None) or (gp is not None and abs(gp / p - 1) > TOL):
                    bad.append(f"{src} {t.astimezone(NY):%m-%d %H:%M} ET implied: gexsys {gp or fi.get('why')}, here {p}")
        used = {}
        for t in times:
            x = own(src, raw, t, cl)
            used[x[2] if x else "carry model"] = used.get(x[2] if x else "carry model", 0) + 1
        print(f"{src}: {len(times)} times, series used here {used}")
    print(f"measured: {n} bases and {m} futures-implied prices; {len(bad)} differ")
    return bad


def fetch_raw(now: datetime) -> dict:
    raw = {}
    for src, root in ROOT.items():
        for s in (contract(root, now)[1], f"{root}=F", INDEX[src]):
            for hours in (120, 190):                     # 30 Dec 2026: futures bars only in answers of seven days or more
                url = ("https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.request.quote(s, safe="")
                       + f"?interval=1m&period1={int(now.timestamp()) - hours * 3600}&period2={int(now.timestamp())}")
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                    raw[s] = r.read()
                if parse(raw[s]):
                    break
    return raw


def main() -> int:
    guard_redirects()
    bad = sweep()
    if "--raw" in sys.argv:
        d = Path(sys.argv[sys.argv.index("--raw") + 1])
        names = ["NQ=F", "ES=F", "^NDX", "^GSPC", "NQZ26.CME", "NQH27.CME", "ESZ26.CME", "ESH27.CME"]
        raw = {s: (d / f"{s.translate(str.maketrans('', '', '^=.'))}_1m.json").read_bytes() for s in names
               if (d / f"{s.translate(str.maketrans('', '', '^=.'))}_1m.json").exists()}
    else:
        raw = fetch_raw(datetime.now(timezone.utc))
    bad += recount(raw)
    for b in bad[:40]:
        print("  " + b)
    print("ALL MATCH" if not bad else f"FAILED: {len(bad)} differ")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
