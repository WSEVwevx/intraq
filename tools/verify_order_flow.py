"""Independent recount of the order flow (/api/order-flow), from the option trades as Tradier sent them.

  python tools/verify_order_flow.py [--url http://127.0.0.1:8765] [--day YYYY-MM-DD]

It asks the running app for both markets' minutes of a day (the running one, or the newest finished one early in the evening), reads the saved trades and
counts who bought and who sold with code of its own (nothing imported from the product). Fixed before the first run: every whole minute the same, to the contract.
It also says how the lean of five minutes of the last six and a half hours went with the ETF's price in the same five minutes: by itself no pass or fail, a side that is read the
wrong way round would show there. SKIP without the app, the trades, or a count that is ready.
"""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import os
import re
import statistics
import sys
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UNDER = {"NQ": "NDX", "ES": "SPX"}
WORDS = {k: re.compile(rf'"{k}":"?([^",}}]*)"?') for k in ("symbol", "bid", "ask", "last", "size", "date", "cancel", "correction", "type")}


def ask(url: str):
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.loads(r.read())


def direction(contract: str, bid: float, ask: float, paid: float) -> int:
    """1: it leans up, -1: down, 0: nobody can say."""
    if not (0 < ask and bid <= ask):
        return 0
    twice = round((2 * paid - bid - ask) * 1e6)
    call = re.fullmatch(r"[A-Z]+\d{6}([CP])\d{8}", contract)[1] == "C"
    return 0 if twice == 0 else 1 if (twice > 0) == call else -1


def one(path: str) -> tuple[dict, dict]:
    """({minute: [up, down, neither]}, {minute: the ETF's last middle}) of one saved file."""
    n, etf = {}, {}
    with gzip.open(path, "rb") as z:
        head, _, body = z.read().decode("utf-8").partition("\n")
    way = json.loads(head).get("path")
    if way not in ("/markets/events", "/markets/events/shares"):
        return n, etf
    for line in body.splitlines():
        x = {k: (m[1] if (m := w.search(line)) else "") for k, w in WORDS.items()}
        if way.endswith("shares"):
            try:
                etf[int(x["date"]) // 60000 * 60] = (float(x["bid"]) + float(x["ask"])) / 2
            except ValueError:
                pass
            continue
        if x["type"] != "timesale" or "true" in (x["cancel"], x["correction"]):
            continue
        try:
            quote = [float(x[k]) for k in ("bid", "ask", "last")]
        except ValueError:
            quote = [0.0, 0.0, 0.0]
        k = {1: 0, -1: 1, 0: 2}[direction(x["symbol"], *quote)]
        n.setdefault(int(x["date"]) // 60000 * 60, [0, 0, 0])[k] += int(float(x["size"]))
    return n, etf


def market(job: tuple) -> tuple[str, bool]:
    url, m, day = job
    got = ask(f"{url}/api/order-flow?market={m}" + (f"&day={day}" if day else ""))
    if not got.get("minutes"):
        return f"SKIP {m} {got.get('day')}: {got.get('why')}", True
    root = os.path.join(os.environ["LOCALAPPDATA"], "gexsys", "tradier_raw_stream", UNDER[m])
    a, z = (datetime.fromtimestamp(t, ET) for t in (got["from"], got["to"] + 1900))
    names, d = [], a.date()
    while d <= z.date():
        names += [p for p in glob.glob(os.path.join(root, d.strftime("%Y%m%d"), "*.gz"))
                  if a.strftime("%Y%m%d%H%M%S") <= d.strftime("%Y%m%d") + os.path.basename(p)[:6] <= z.strftime("%Y%m%d%H%M%S")]
        d += timedelta(days=1)
    if not names:
        return f"SKIP {m}: no saved trades here", True
    mine, etf = {}, {}
    for p in names:
        n, e = one(p)
        etf.update(e)
        for t, v in n.items():
            mine[t] = [x + y for x, y in zip(mine.get(t, (0, 0, 0)), v)]
    theirs = {r[0]: r[1:] for r in got["minutes"]}
    mine = {t: v for t, v in mine.items() if got["from"] <= t and t + 60 <= got["to"]}
    off = [t for t in sorted({*mine, *theirs}) if mine.get(t) != theirs.get(t)]
    xs, ys = [], []
    for t in sorted(theirs):
        if got["close"] - 23400 <= t and t % 300 == 0 and t - 60 in etf and t + 240 in etf:      # each the last of its minute: from the end of the one before to the end of the fifth
            up, down = (sum(theirs.get(t + 60 * i, (0, 0))[k] for i in range(5)) for k in (0, 1))
            if up + down >= 100:
                xs.append((up - down) / (up + down))
                ys.append(etf[t + 240] - etf[t - 60])
    lean = f", lean and the ETF's price in the same five minutes: {statistics.correlation(xs, ys):+.2f} (n = {len(xs)})" if len(xs) > 9 else ""
    say = f"{m} {got['day']}: {len(theirs):,} minutes, {sum(map(sum, theirs.values())):,} contracts{lean}"
    return (say if not off else say + f"; {len(off)} DIFFER, first {datetime.fromtimestamp(off[0], ET):%H:%M} ET: app {theirs.get(off[0])}, recount {mine.get(off[0])}"), not off


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--url", default="http://127.0.0.1:8765")
    p.add_argument("--day")
    a = p.parse_args()
    try:
        ask(f"{a.url}/api/order-flow?market=NQ")
    except (OSError, ValueError) as e:
        print(f"SKIP: the app does not answer ({type(e).__name__})")
        return 0
    with ProcessPoolExecutor(2) as pool:
        out = list(pool.map(market, [(a.url, m, a.day) for m in UNDER]))
    print("\n".join(s for s, _ in out))
    if all(s.startswith("SKIP") for s, _ in out):
        return 0
    print("ALL MATCH" if all(ok for _, ok in out) else "FAILED")
    return 0 if all(ok for _, ok in out) else 1


if __name__ == "__main__":
    sys.exit(main())
