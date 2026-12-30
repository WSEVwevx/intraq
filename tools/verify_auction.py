"""Independent recount of the Cockpit's Auction view, from the minutes and the saved trades.

  python tools/verify_auction.py [--url http://127.0.0.1:8765]

It asks the running app for each market's answer and for the one-minute candles that answer was made from, reads the live feed's trades from the files
on this PC, and counts again with code of its own (nothing imported from the product): contracts by price, the most traded row, value, value every five
minutes, the first hour, where the day opened, the night, and heavy trading at new lows and highs. Exact in every price, to one contract in every sum.
SKIP without the app or its candles.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import urllib.request
from datetime import datetime
from fractions import Fraction as F
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
BAND = {"NQ": 5, "ES": 1}


PARTS: dict = {}                             # a minute's rows, counted once: value every five minutes needs them again and again


def rows_of(minute: tuple, row: F) -> list:
    """[(lower price of a row, the minute's contracts in it)], every tick from its low to its high with the same part of its volume."""
    if (minute, row) not in PARTS:
        _, _, high, low, _, volume = minute
        ticks = [F(low) + F(n, 4) for n in range(int((F(high) - F(low)) * 4) + 1)] if volume else []
        inside = [p // row * row for p in ticks]
        PARTS[minute, row] = [(p, volume * inside.count(p) / len(ticks)) for p in sorted(set(inside))]
    return PARTS[minute, row]


def profile(minutes: list, row: F) -> dict:
    """{lower price of the row: contracts}."""
    got: dict = {}
    for b in minutes:
        for p, n in rows_of(tuple(b[:6]), row):
            got[p] = got.get(p, 0) + n
    return got


def value(minutes: list, row: F) -> tuple:
    """(low edge, middle of the most traded row, high edge, its rival, {row: contracts}) or None."""
    v = profile(minutes, row)
    if not v:
        return None
    rows = [min(v) + n * row for n in range(int((max(v) - min(v)) / row) + 1)]
    n = [v.get(p, 0) for p in rows]
    middle = F(len(rows) - 1, 2)
    best = sorted(range(len(rows)), key=lambda i: (-n[i], abs(i - middle), i))[0]
    left, right = best, best
    while sum(n[left:right + 1]) * 10 < sum(n) * 7:
        below = n[left - 1] if left else None
        above = n[right + 1] if right + 1 < len(rows) else None
        go_up = above is not None and (below is None or above >= below)
        go_down = below is not None and (above is None or below >= above)
        right, left = right + go_up, left - go_down
    rivals = [i for i in range(len(rows)) if abs(i - best) >= 4 and n[i] and n[i] * 10 >= n[best] * 9]
    rival = sorted(rivals, key=lambda i: (-n[i], i))[0] if rivals else None
    low, high = min(F(b[3]) for b in minutes), max(F(b[2]) for b in minutes)
    return max(rows[left], low), rows[best] + row / 2, min(rows[right] + row, high), None if rival is None else rows[rival] + row / 2, dict(zip(rows, n))


def heavy(trades: list, band: int, until: float) -> list:
    """trades: [(s, price, size)] of the session. The rule of docs/methodology/15-auction.md, word for word."""
    minutes: dict = {}
    for t, p, n in trades:
        minutes.setdefault(int(t) - int(t) % 60, []).append((F(p), n))
    ks = [k for k in sorted(minutes) if k + 60 <= until]
    lows, highs = {k: min(p for p, _ in minutes[k]) for k in ks}, {k: max(p for p, _ in minutes[k]) for k in ks}
    near = {k: {"low": sum(n for p, n in minutes[k] if p - lows[k] <= band), "high": sum(n for p, n in minutes[k] if highs[k] - p <= band)} for k in ks}
    out = []
    for i in range(15, len(ks)):
        k, before, after = ks[i], ks[max(0, i - 60):i], ks[i + 1:i + 6]
        sizes = sorted(near[b][end] for b in before for end in ("low", "high"))
        usual = F(sizes[len(sizes) // 2 - 1] + sizes[len(sizes) // 2]) / 2      # an even number of them, always
        for end, extreme, sign in (("low", lows, -1), ("high", highs, 1)):
            newest = all(sign * extreme[k] >= sign * extreme[b] for b in ks[i - 10:i])
            if newest and usual and near[k][end] >= 2 * usual:
                through = any(sign * (extreme[a] - extreme[k]) > F(band, 2) for a in after)
                out.append((k, sign, float(extreme[k]), near[k][end], float(near[k][end] / usual), "through" if through else "held" if len(after) == 5 else "open"))
    return out


def differences(a: dict, candles: list, trades: list | None) -> list:
    """What of the answer `a` is not what the candles and trades say, a line each. trades: of its last session, None when they are not there."""
    out, row = [], F(a["row"])
    same = lambda x, y: x is None and y is None or x is not None and y is not None and abs(float(x) - float(y)) < 1e-9

    def says(name, mine, shown):
        if not same(mine, shown):
            out.append(f"{name}: recounted {mine if mine is None else float(mine)}, shown {shown}")
    bars = [b for b in candles if b[0] + 60 <= a["asof"]]
    before = None
    for d in a["days"]:
        at = datetime.fromtimestamp(d["from"], ET)
        if at.strftime("%Y-%m-%d %H:%M") != d["date"] + " 09:30" or datetime.fromtimestamp(d["until"], ET).strftime("%H:%M") not in ("16:00", "13:00"):
            out.append(f"{d['date']}: its hours are {at} to {datetime.fromtimestamp(d['until'], ET)}")
        mine = [b for b in bars if d["from"] <= b[0] < d["until"]]
        got = value(mine, row) if mine else None
        if (got is None) != (d["value"] is None):
            out.append(f"{d['date']}: value recounted {got is not None}, shown {d['value'] is not None}")
        if got is None or d["value"] is None:
            before = None
            continue
        for k, x in zip(("low", "most", "high", "two"), got):
            says(f"{d['date']} value {k}", x, d["value"][k])
        shown = {F(p): n for p, n in d["value"]["rows"]}
        wrong = [p for p in shown.keys() | {p for p, n in got[4].items() if n} if abs(got[4].get(p, 0) - shown.get(p, 0)) > 1]
        if wrong or abs(sum(got[4].values()) - d["value"]["contracts"]) > 1:
            out.append(f"{d['date']}: {len(wrong)} rows with other contracts")
        for k, x in (("open", mine[0][1]), ("close", mine[-1][4]), ("top", max(b[2] for b in mine)), ("bottom", min(b[3] for b in mine))):
            says(f"{d['date']} {k}", x, d[k])
        first, later = [b for b in mine if b[0] < d["from"] + 3600], [b for b in mine if b[0] >= d["from"] + 3600]
        if first:
            hi, lo = max(b[2] for b in first), min(b[3] for b in first)
            for k, x in (("high", hi), ("low", lo), ("above", next((b[0] for b in later if b[2] > hi), None)), ("below", next((b[0] for b in later if b[3] < lo), None))):
                says(f"{d['date']} first hour {k}", x, (d["hour"] or {}).get(k))
        due = [d["from"] + 1800 + 300 * n for n in range(100) if d["from"] + 1800 + 300 * n <= mine[-1][0] + 60]
        if [s[0] for s in d["steps"]] != due:
            out.append(f"{d['date']}: {len(d['steps'])} steps of value, {len(due)} are due")
        for s in d["steps"]:
            x = value([b for b in mine if b[0] < s[0]], row)
            if not all(same(p, q) for p, q in zip(x[:3], s[1:])):
                out.append(f"{d['date']}: value at {datetime.fromtimestamp(s[0], ET):%H:%M} recounted {[float(p) for p in x[:3]]}, shown {s[1:]}")
        if before:
            low, high, bottom, top = before
            o = mine[0][1]
            where = "above range" if o > top else "below range" if o < bottom else "above value" if o > high else "below value" if o < low else "inside value"
            if where != d.get("opened"):
                out.append(f"{d['date']}: opened {where}, shown {d.get('opened')}")
        before = got[0], got[2], min(b[3] for b in mine), max(b[2] for b in mine)
    night = [b for b in bars if a["from"] <= b[0] < a["open"]]
    for k, x in (("top", max((b[2] for b in night), default=None)), ("bottom", min((b[3] for b in night), default=None))):
        says(f"night {k}", x, (a["night"] or {}).get(k))
    h = a["heavy"]
    if trades is not None and not h.get("why"):
        mine = heavy(trades, BAND[a["market"]], h["to"])
        theirs = [(q["t"], q["side"], q["p"], q["size"], q["times"], q["end"]) for q in h["list"]]
        if [x[:4] + x[5:] for x in mine] != [x[:4] + x[5:] for x in theirs] or any(abs(x[4] - y[4]) > .0500001 for x, y in zip(mine, theirs)):
            out.append(f"heavy trading: recounted {len(mine)}, shown {len(theirs)}: {[x for x in mine if x[:4] not in [y[:4] for y in theirs]][:3]}")
        d = a["days"][-1]
        heard = {}
        for t, _, n in trades:
            heard[int(t) - int(t) % 60] = heard.get(int(t) - int(t) % 60, 0) + n
        both = [b for b in bars if d["from"] <= b[0] < d["until"] and b[5] and b[0] in heard and b[0] + 60 <= h["to"]]
        share = sum(heard[b[0]] for b in both) / sum(b[5] for b in both) if both else None
        if share is not None and abs(share - (h.get("heard") or 0)) > .0050001:
            out.append(f"the share of the contracts heard: recounted {share:.3f}, shown {h.get('heard')}")
    return out


def saved(day: str, market: str, start: float, until: float, to: float) -> list | None:
    """[(s, price, size)] of the live feed, from its files on this PC."""
    local = Path(os.environ.get("LOCALAPPDATA") or ".") / "gexsys" / "lse" / "futures" / day
    real = Path("//localhost") / local.as_posix().replace(":", "$", 1)            # what the Claude app starts sees a copy of the folder; this is the real one
    folder = next((f for f in (real, local) if f.is_dir()), None)
    if not folder:
        return None
    out = []
    for f in folder.glob("*.json.gz"):
        try:
            rec = json.loads(gzip.decompress(f.read_bytes()))
        except (OSError, ValueError, EOFError):
            continue
        if datetime.fromisoformat(rec["saved_at"]).timestamp() <= to + .001:
            out += [(t[0] / 1000, t[1], t[2]) for t in rec.get(market) or [] if t[2] and start <= t[0] / 1000 < until]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    url, bad, seen = ap.parse_args().url, 0, 0

    def ask(path):
        with urllib.request.urlopen(url + path, timeout=30) as r:
            return json.load(r)
    for m in ("NQ", "ES"):
        try:
            for _ in range(4):                       # both answers from the same candles
                a, h = ask(f"/api/auction?market={m}"), ask(f"/api/heatmap?market={m}&tf=1m")
                if a.get("built") == h.get("built"):
                    break
        except (OSError, ValueError) as e:
            print(f"SKIP the app does not answer ({type(e).__name__})")
            return 0
        if not a.get("days") or a["built"] != h["built"]:
            print(f"{m}: nothing to count now ({a.get('why') or 'the candles changed meanwhile'})")
            continue
        seen += 1
        d = a["days"][-1]
        trades = None if a["heavy"].get("why") else saved(d["date"], m, d["from"], d["until"], a["heavy"]["to"])
        diff = differences(a, h["candles"], trades)
        bad += len(diff)
        print(f"{m}: {len(a['days'])} sessions, {sum(len(x['steps']) for x in a['days'])} steps of value, {len(a['heavy']['list'])} times heavy trading"
              f"{'' if trades is not None else ' (not recounted: no saved trades)'}: " + ("MATCH" if not diff else "MISMATCH"))
        for line in diff:
            print("   " + line)
    if not seen:
        print("SKIP no candles to count")
        return 0
    print("ALL MATCH" if not bad else f"{bad} MISMATCH")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
