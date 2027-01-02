"""Independent recount of the live futures price (gexpro/live_price.py), on this PC only: its own code, from the raw files.

    python tools/verify_live_price.py [--day YYYY-MM-DD] [--base DIR]

For every minute the app recorded in live_price/{day}.jsonl (newest day by default):
  0. while the price came from the futures' feed (way "feed", since 28 Dec 2026): that trade in the minutes this PC saved from
     LSE's stream (lse/futures/), at the time the row names; outside a roll week at its own price, in one times what the row
     says, which has to be another quarter's distance (0.3% to 2%). Every one of them to the cent, at least 95% of the rows
     recountable. And it was the newest that can have come by the row's minute: none was made after it, but LAG_S before that
     minute by the exchange's clock. The minute is this PC's, so how far it ran ahead just then comes off (`ahead`: on 29 Dec 2026
     it was 3 s, and right minutes were called wrong). A line can stand still, and the files do not keep when a trade
     came: up to LATE of the rows may be behind, and the text says how many. The estimate kept beside it goes through 1 to 3;
  1. the ETF's price then and at the calculation, from Tradier's saved lines (tradier_raw_stream, /markets/events/shares: the
     last trade of each second, at the time it came to this PC, whose clock the calculations carry): the middle of its bid
     and ask;
  2. the calculation's own futures price, from its saved snapshot: ref_price x the mapping's factor + offset;
  3. price = 2 x ETF then / ETF at the calculation, against the recorded one;
  4. the day's miss against the futures' saved 1-minute closes, against what Data health says.
From 4 Jan 2027 a row names the ETF's prices it stands on (etf_px, etf_px0): each has to be one the ETF had just then, between the lowest and the
highest middle saved for that second, and steps 1 and 3 go on with it. At most 1% of a day's rows may fail that, and those are recounted as
the rows before, which do not name them (30 and 31 Dec 2026: on fast days a second's saved last trade was not always the one used).
There the app may have used an earlier trade of the same second than the one saved, or the one before it when the saved one came
after the calculation; the files cannot tell. So at 99% a row counts with the nearer of the two (24 Dec 2026, the first
session: a few NQ minutes were past the limit of 5 points given below only because of a trade made within a second after the app's moment); the
median counts the second's saved trade alone. Tolerances, fixed on 24 Dec 2026 before any session was recorded: half the rows within 0.5 NQ / 0.15 ES points, 99%
within 5 / 1.25, at least 95% of the rows recountable; the day's median and 95% miss within 0.05 points of the app's.
Prints no price: only counts and differences. Exit 1 on a mismatch; a day without a record is a skip."""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
from bisect import bisect_right
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
PAIRS = {"NQ": ("NDX", "QQQ", 0.5, 5.0), "ES": ("SPX", "SPY", 0.15, 1.25)}
LAG_S = 3                                 # a trade reached this PC well within a second of being made (28 Dec 2026), at most this for the check
STRANGE = 0.01                            # of a day's rows: an ETF price no saved second had. Set on 1 Jan 2027, before a row named one
LATE = 0.01                               # of a day's rows: the line stood still for some seconds. Set on 29 Dec 2026, when that was seen for the first time


@lru_cache(maxsize=2)
def saved(folder: Path, symbol: str) -> tuple:
    """([(when it came to this PC, its own time, bid, ask, lowest middle of its second, highest)] of the ETF's trades, {minute: close} of Tradier's saved
    1-minute bars), read once."""
    trades, bars = [], {}
    for f in sorted(folder.glob("*.gz")) if folder.is_dir() else []:
        head, _, body = gzip.decompress(f.read_bytes()).partition(b"\n")
        h = json.loads(head)
        if h.get("path") == "/markets/timesales" and h["params"].get("symbol") == symbol and body:
            data = (json.loads(body).get("series") or {}).get("data") or []
            bars.update({int(x["timestamp"]): float(x["close"]) for x in (data if isinstance(data, list) else [data])})
        if h.get("path") == "/markets/events/shares":
            trades += [(r["received"] / 1000, int(e["date"]) / 1000, float(e.get("bid") or 0), float(e.get("ask") or 0), r.get("low"), r.get("high"))
                       for r in map(json.loads, body.decode("utf-8").splitlines()) for e in [r["event"]] if e["symbol"] == symbol]
    return trades, bars


def etf_seconds(folder: Path, symbol: str, own: bool = False) -> list:
    """[(epoch s, middle)] by when each trade came to this PC, or by its own time (the futures' clock): then the minutes
    without one, when the app was not running, have the close of Tradier's saved 1-minute bar."""
    trades, bars = saved(folder, symbol)
    out = {made if own else came: 0.5 * (bid + ask) for came, made, bid, ask, *_ in trades if bid > 0 and ask >= bid and (ask - bid) / ask <= 0.001 and came - made <= 15}
    heard = {int(t // 60) for t in out}
    return sorted([*out.items(), *((a + 59.5, c) for a, c in (bars if own else {}).items() if a // 60 not in heard)])


def had(folder: Path, symbol: str):
    """f(t, price): did the ETF's market stand at that middle when the app took it, at t? The second t lies in ends at or after t; a trade that came late
    belongs to the one before."""
    secs = sorted((came, lo, hi) for came, _, _, _, lo, hi in saved(folder, symbol)[0] if lo and hi)

    def f(t: float, price: float) -> bool:
        i = bisect_right(secs, (t - 0.0011, 0.0, 0.0))
        return any(lo - 0.0002 <= price <= hi + 0.0002 and abs(came - t) <= 11 for came, lo, hi in secs[max(0, i - 1):i + 2])
    return f


def feed(folder: Path, market: str) -> dict:
    """{a trade's own time in ms: the prices named for it} of the futures' trades this PC saved from LSE's stream."""
    out: dict = {}
    for f in sorted(folder.glob("*.json.gz")) if folder.is_dir() else []:
        for ms, p, *_ in json.loads(gzip.decompress(f.read_bytes())).get(market) or []:
            out.setdefault(int(ms), []).append(float(p))
    return out


def ahead(folder: Path, symbol: str):
    """f(t): how many seconds this PC's clock ran ahead of the exchange's in the minute before t: the least an ETF trade of that minute took from
    the exchange (`date`) to this PC (`received`). None can come before it is made, so what the quickest took is the clock's. 0 without one."""
    took = sorted((came, came - made) for came, made, *_ in saved(folder, symbol)[0])
    return lambda t: max(0.0, min((s for _, s in took[bisect_right(took, (t - 60, 1e9)):bisect_right(took, (t, 1e9))]), default=0.0))


def fed(rows: list, trades: dict, roll: bool, ahead=lambda t: 0.0) -> tuple:
    """(rows recounted, those that are wrong, those behind the line) of the rows that show the feed's last price."""
    times, seen, wrong, late = sorted(trades), 0, 0, 0
    for r in rows:
        ms = round(r["t"] * 1000)
        got = [p for x in (ms - 1, ms, ms + 1) for p in trades.get(x, [])]
        if not got:
            continue
        seen += 1
        k, i = r["k"], bisect_right(times, (r["at"] - ahead(r["at"]) - LAG_S) * 1000)
        newest = times[i - 1] if i else 0
        fine = k == 1 or roll and 0.003 < abs(k - 1) < 0.02
        if not fine or min(abs(p * k - r["price"]) for p in got) > 0.0051:
            wrong += 1
        elif newest > ms + 1:
            late += 1
    return seen, wrong, late


def then(series: list, t: float):
    """The value at t: of the same second when there is one (the saved trade is its last), else the newest before."""
    i = bisect_right(series, (int(t) + 1, 0.0))
    return series[i - 1][1] if i and t - series[i - 1][0] <= 11 else None


def either(series: list, t: float) -> list:
    """The trades the app can have had at t: the second's saved one (its last, maybe after t) and the newest from before it."""
    i, j, one = bisect_right(series, (int(t) + 1, 0.0)), bisect_right(series, (float(int(t)), 0.0)), then(series, t)
    return [] if one is None else [one] + ([series[j - 1][1]] if 0 < j < i and t - series[j - 1][0] <= 11 else [])


def bases(folder: Path) -> dict:
    out = {}
    for f in folder.glob("*.json") if folder.is_dir() else []:
        s = json.loads(f.read_text(encoding="utf-8"))
        m = s.get("futures_map") or {}
        if s.get("ref_price") and m.get("factor"):
            out[round(datetime.fromisoformat(s["asof"]).timestamp(), 3)] = s["ref_price"] * m["factor"] + (m.get("offset") or 0)
    return out


def q(xs: list, p: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))]


def check(base: Path, day: str) -> list:
    """[(what, ok, text)] of one recorded day."""
    rows = []
    for x in (base / "live_price" / f"{day}.jsonl").read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(x))
        except ValueError:
            pass                                          # a line cut off when the PC stopped
    out, ymd = [], day.replace("-", "")
    y, mo, d = map(int, day.split("-"))
    opened = datetime(y, mo, d, 9, 30, tzinfo=NY).timestamp()     # the bars count minutes from the cash open
    said, roll = {}, False
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from gexpro.live_price import LivePrice
        from gexsys import marketcal
        roll = marketcal.roll_week(datetime(y, mo, d).date())
        said = LivePrice(base, dict, lambda s: []).grade(datetime(y, mo, d).date())
    except Exception as e:                                # noqa: BLE001 - shown as a mismatch below
        out.append(("the app's own grade", False, f"{type(e).__name__}: {e}"))
    for m, (under, etf, half, most) in PAIRS.items():
        mine = [r for r in rows if r["market"] == m]
        if not mine:
            continue
        series = etf_seconds(base / "tradier_raw_stream" / under / ymd, etf)
        b, first = {}, next((r["base_t"] for r in mine if r.get("base_t")), None)
        for u in {ymd} | ({f"{datetime.fromtimestamp(first, timezone.utc):%Y%m%d}"} if first else set()):
            b.update(bases(base / "snapshots" / f"{m}-TRADIER" / u))
        def say(name, rows_, diffs, note=""):                          # diffs: (with the second's saved trade, with the nearer)
            n, mid, far = len(diffs), [x for x, _ in diffs], [x for _, x in diffs]
            ok = n >= 0.95 * len(rows_) and n > 0 and q(mid, 0.5) <= half and q(far, 0.99) <= most
            out.append((name, ok, f"{n} of {len(rows_)} minutes recounted" + (
                f", apart by {q(mid, 0.5):.2f} points at the median and {q(far, 0.99):.2f} at 99%" if n else "") + note))

        own = [r for r in mine if r.get("way") == "feed"]
        if own:
            seen, wrong, late = fed(own, feed(base / "lse" / "futures" / day, m), roll, ahead(base / "tradier_raw_stream" / under / ymd, etf))
            out.append((f"{m} price from the feed", seen >= 0.95 * len(own) and not wrong and late <= LATE * len(own),
                        f"{seen} of {len(own)} minutes recounted, {wrong} wrong" + (f", {late} behind the line" if late else "")))
        shown = mine
        mine = [r if r.get("way") != "feed" else {**r, "t": r["est_t"], "price": r["est"], "way": "bars" if r.get("est_k") else "calculation", "k": r.get("est_k"), "k_to": r.get("est_to")}
                for r in mine if r.get("way") != "feed" or r.get("est")]        # the estimate kept beside the feed
        # the calculation's own price, moved by the ETF ("calc"; all a row had before 24 Dec 2026)
        calc = [r for r in mine if r.get("calc", r["price"]) and r.get("base_t")]
        diffs, real = [], had(base / "tradier_raw_stream" / under / ymd, etf)
        named = [(r["at"], real(t, r[k])) for r in mine for k, t in (("etf_px", r["t"]), ("etf_px0", r.get("base_t"))) if r.get(k) and t]
        stood = lambda r, k, t: [r[k]] if r.get(k) and real(t, r[k]) else either(series, t)
        if named:
            odd = {at for at, ok in named if not ok}
            out.append((f"{m} ETF prices the estimate stands on", len(odd) <= STRANGE * len({at for at, _ in named}),
                        f"{len({at for at, _ in named})} minutes, {len(odd)} with a price no saved second had"))
        for r in calc:
            p0, e1, e0 = b.get(round(r["base_t"], 3)), stood(r, "etf_px", r["t"]), stood(r, "etf_px0", r["base_t"])
            if p0 and e1 and e0:
                off = [abs(p0 * x / y - r.get("calc", r["price"])) for x in e1 for y in e0]
                diffs.append((off[0], min(off)))
        if calc:
            say(f"{m} price from the calculation", calc, diffs)
        f = base / "trackrecord-tradier" / "minutes" / f"{day}_{m}.json"
        ends = {opened + 60 * (x[0] + 1): x[3] for x in json.loads(f.read_text(encoding="utf-8"))["bars"]} if f.exists() else {}
        # the ETF on the scale of the futures' ten newest minutes to k_to: only where all ten are the session's saved bars
        theirs = etf_seconds(base / "tradier_raw_stream" / under / ymd, etf, own=True)
        ratio = {t: p / e for t, p in ends.items() for e in [then(theirs, t - 1)] if e}      # up to t, never its own second
        way, diffs = [], []
        for r in mine:
            if r.get("way") != "bars" or r["k_to"] < opened + 11 * 60 or not any(r["k_to"] - 90 <= t <= r["k_to"] for t in ratio):
                continue
            way.append(r)
            ks, e1 = sorted((t, k) for t, k in ratio.items() if t <= r["k_to"] + 1)[-10:], stood(r, "etf_px", r["t"])
            mid = sorted(k for _, k in ks)
            if len(mid) == 10 and e1:
                off = [abs(0.5 * (mid[4] + mid[5]) * x - r["price"]) for x in e1]
                diffs.append((off[0], min(off)))
        if way:
            say(f"{m} price from the futures' minutes", way, diffs)
        if not ends:
            continue
        miss = [abs(r["price"] - ends[r["at"]]) for r in {r["at"]: r for r in shown}.values() if r["at"] in ends]
        s = said.get(m)
        if len(miss) < 30:
            continue
        ok = bool(s) and s["n"] == len(miss) and abs(s["median"] - q(miss, 0.5)) <= 0.05 and abs(s["p95"] - q(miss, 0.95)) <= 0.05
        out.append((f"{m} miss against its own bars", ok, f"{len(miss)} minutes: median {q(miss, 0.5):.2f}, 95% {q(miss, 0.95):.2f} points"
                    + ("" if ok else f"; the app says {s}")))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--day")
    ap.add_argument("--base", default=os.path.join(os.environ.get("LOCALAPPDATA", ""), "gexsys"))
    a = ap.parse_args(argv)
    days = sorted(p.stem for p in (Path(a.base) / "live_price").glob("*.jsonl"))
    day = a.day or (days[-1] if days else None)
    if day not in days:
        print("SKIP no recorded session" + (f" on {day}" if day else " yet"))
        return 0
    got = check(Path(a.base), day)
    for what, ok, text in got:
        print(f"{'ok  ' if ok else 'DIFF'} {day} {what}: {text}")
    good = bool(got) and all(ok for _, ok, _ in got)
    print("ALL MATCH" if good else "MISMATCH")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
