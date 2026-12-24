"""Independent recount of the live futures price (gexpro/live_price.py), on this PC only: its own code, from the raw files.

    python tools/verify_live_price.py [--day YYYY-MM-DD] [--base DIR]

For every minute the app recorded in live_price/{day}.jsonl (newest day by default):
  1. the ETF's price then and at the calculation, from Tradier's saved lines (tradier_raw_stream, /markets/events/shares: the
     last trade of each second, at the time it came to this PC, whose clock the calculations carry): the middle of its bid
     and ask;
  2. the calculation's own futures price, from its saved snapshot: ref_price x the mapping's factor + offset;
  3. price = 2 x ETF then / ETF at the calculation, against the recorded one;
  4. the day's miss against the futures' saved 1-minute closes, against what Data health says.
The app may have used an earlier trade of the same second than the one saved, so a row may differ by what an ETF moves in a
second. Tolerances, fixed on 24 Dec 2026 before any session was recorded: half the rows within 0.5 NQ / 0.15 ES points, 99%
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
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
PAIRS = {"NQ": ("NDX", "QQQ", 0.5, 5.0), "ES": ("SPX", "SPY", 0.15, 1.25)}


def etf_seconds(folder: Path, symbol: str) -> list:
    out = {}
    for f in sorted(folder.glob("*.gz")) if folder.is_dir() else []:
        head, _, body = gzip.decompress(f.read_bytes()).partition(b"\n")
        if json.loads(head).get("path") != "/markets/events/shares":
            continue
        for line in body.decode("utf-8").splitlines():
            row = json.loads(line)
            e, came = row["event"], row["received"] / 1000
            if e["symbol"] != symbol:
                continue
            bid, ask = float(e.get("bid") or 0), float(e.get("ask") or 0)
            if bid > 0 and ask >= bid and (ask - bid) / ask <= 0.001 and came - int(e["date"]) / 1000 <= 15:
                out[came] = 0.5 * (bid + ask)
    return sorted(out.items())


def then(series: list, t: float):
    """The value at t: of the same second when there is one (the saved trade is its last), else the newest before."""
    i = bisect_right(series, (int(t) + 1, 0.0))
    return series[i - 1][1] if i and t - series[i - 1][0] <= 11 else None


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
    said = {}
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from gexpro.live_price import LivePrice
        said = LivePrice(base, dict, lambda s: []).grade(datetime(y, mo, d).date())
    except Exception as e:                                # noqa: BLE001 - shown as a mismatch below
        out.append(("the app's own grade", False, f"{type(e).__name__}: {e}"))
    for m, (under, etf, half, most) in PAIRS.items():
        mine = [r for r in rows if r["market"] == m]
        if not mine:
            continue
        series = etf_seconds(base / "tradier_raw_stream" / under / ymd, etf)
        b = {}
        for u in {ymd, f"{datetime.fromtimestamp(mine[0]['base_t'], timezone.utc):%Y%m%d}"}:
            b.update(bases(base / "snapshots" / f"{m}-TRADIER" / u))
        diffs = []
        for r in mine:
            p0, e1, e0 = b.get(round(r["base_t"], 3)), then(series, r["t"]), then(series, r["base_t"])
            if p0 and e1 and e0:
                diffs.append(abs(p0 * e1 / e0 - r["price"]))
        n = len(diffs)
        ok = n >= 0.95 * len(mine) and n > 0 and q(diffs, 0.5) <= half and q(diffs, 0.99) <= most
        out.append((f"{m} price", ok, f"{n} of {len(mine)} minutes recounted" + (
            f", apart by {q(diffs, 0.5):.2f} points at the median and {q(diffs, 0.99):.2f} at 99%" if n else "")))
        f = base / "trackrecord-tradier" / "minutes" / f"{day}_{m}.json"
        if not f.exists():
            continue
        ends = {opened + 60 * (x[0] + 1): x[3] for x in json.loads(f.read_text(encoding="utf-8"))["bars"]}
        miss = [abs(r["price"] - ends[r["at"]]) for r in {r["at"]: r for r in mine}.values() if r["at"] in ends]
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
        print("SKIP: no recorded session" + (f" on {day}" if day else " yet"))
        print("ALL MATCH (nothing to compare)")
        return 0
    got = check(Path(a.base), day)
    for what, ok, text in got:
        print(f"{'ok  ' if ok else 'DIFF'} {day} {what}: {text}")
    good = bool(got) and all(ok for _, ok, _ in got)
    print("ALL MATCH" if good else "MISMATCH")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
