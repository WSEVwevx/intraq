"""Independent recount of the level bubbles (gexpro/level_bubbles.py).

  python tools/verify_level_bubbles.py [--url http://127.0.0.1:8765] [--day 2026-01-05] [--answer <file>]

It counts again with code of its own (nothing imported from the product) from the raw inputs: the live feed's files on this PC, the exchange's 1-minute
volume (the archive in this repository's copy, else the app's candles), the level watch's visits, and, for the running day, the looks at the order book and
the ETF trades the app still has in memory (`raw=`). With --answer the bubbles come from a saved answer and not from the app; its orders are then taken
as they are, because nothing of them is ever stored.

Tolerances, written down before the first run on 30 Dec 2026: one contract in `size` and `usual`; the shares exact; 0.02 in the part heard; 2% in `shape`
and 0.05 plus 2% in `times`, because Yahoo corrects a minute's volume afterwards; half a minute in the middle of the window. SKIP where there is nothing to count.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parents[1]
BAND = {"NQ": 5.0, "ES": 1.0}


def middle(xs: list) -> float:
    s = sorted(xs)
    return (s[(len(s) - 1) // 2] + s[len(s) // 2]) / 2


# ---------------------------------------------------------------- the raw inputs
def trades(lo: float, hi: float) -> tuple[dict, list] | None:
    """({market: {minute: [(own time, price, contracts)]}}, [(from, to)] when the feed was away) from the files on this PC."""
    local = Path(os.environ.get("LOCALAPPDATA") or ".") / "gexsys" / "lse" / "futures"
    real = Path("//localhost") / local.as_posix().replace(":", "$", 1)            # what the Claude app starts sees a copy of the folder; this is the real one
    folder = next((f for f in (real, local) if f.is_dir()), None)
    if not folder:
        return None
    recs = []
    for day in sorted(folder.iterdir()):
        if not datetime.fromtimestamp(lo - 86400, ET).strftime("%Y-%m-%d") <= day.name <= datetime.fromtimestamp(hi + 86400, ET).strftime("%Y-%m-%d"):
            continue
        for f in day.glob("*.json.gz"):
            try:
                rec = json.loads(gzip.decompress(f.read_bytes()))
                saved = datetime.fromisoformat(rec["saved_at"]).timestamp()
            except (OSError, ValueError, KeyError, EOFError):
                continue
            if lo <= saved <= hi + 600:
                recs.append((saved, datetime.fromisoformat(rec["since"]).timestamp() if rec.get("since") else saved, rec))
    recs.sort(key=lambda r: r[0])
    out, away, last, stood = {m: {} for m in BAND}, [], lo, lo
    for saved, since, rec in recs:
        if since > stood:
            away.append((min(last, stood), since + 3))          # its time is this PC's, whose clock may be seconds behind
        stood = saved
        for m in BAND:
            for t, p, n, *_ in rec.get(m) or []:
                if lo <= t / 1000 < hi:
                    out[m].setdefault(int(t / 1000 // 60) * 60, []).append((t / 1000, p, n or 0))
                    last = max(last, t / 1000)
    return out, away


def volumes(m: str, day: str, candles: list) -> list:
    """[(date, {seconds from that day's 9:30 AM ET: contracts})], the day itself first, then the ones before it, newest first."""
    names = subprocess.run(["git", "ls-tree", "-r", "--name-only", "origin/archive"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    have, out = {n.split("/")[1] for n in names if n.endswith(f"/{m}F-1m.json")}, []
    d = datetime.strptime(day, "%Y-%m-%d")
    for back in range(15):
        x = d - timedelta(days=back)
        opens, name = x.replace(hour=9, minute=30, tzinfo=ET).timestamp(), x.strftime("%Y-%m-%d")
        if x.weekday() > 4:
            continue
        bars = candles
        if name in have:
            bars = json.loads(subprocess.run(["git", "show", f"origin/archive:days/{name}/{m}F-1m.json"], cwd=ROOT, capture_output=True, text=True).stdout)["bars"]
        long = 88 * 3600 if x.weekday() == 0 else 16 * 3600      # Monday's futures day begins on Sunday evening
        got = {b[0] - opens: b[5] for b in bars if b[5] and -long <= b[0] - opens < 7.5 * 3600}
        if got:
            out.append((name, got))
    return out


# ---------------------------------------------------------------- the recount
class Count:
    def __init__(self, m: str, lo: float, day: str, by: dict, away: list, vol: list):
        self.m, self.lo, self.by, self.away, self.vol, self.b = m, lo, by, away, vol, BAND[m]
        self.open = datetime.strptime(day, "%Y-%m-%d").replace(hour=9, minute=30, tzinfo=ET).timestamp()
        self.day = day
        self.short = lambda v: not any(5 * 3600 <= s < 6 * 3600 for s in v)      # closed at 1 PM that day
        self.length = 3.5 * 3600 if vol and vol[0][0] == day and max(vol[0][1]) > 7 * 3600 and self.short(vol[0][1]) else 6.5 * 3600
        self.never = {self.open, self.open + self.length - 60}

    def at(self, v: float, k: float, to: float) -> float:
        if k > to or k in self.never:
            return 0
        return sum(n for _, p, n in self.by.get(k, ()) if abs(p - v) <= self.b + 1e-7)

    def busiest(self, v: float, a: float, z: float, to: float) -> tuple:
        got = []
        k = a
        while k <= min(z, to):
            got.append((-sum(self.at(v, k + 60 * i, to) for i in range(5)), k))
            k += 60
        return min(got) if got else (0, None)

    def before(self, k: float):
        k -= 60
        while k >= self.lo:
            if self.by.get(k):
                return max(enumerate(self.by[k]), key=lambda x: (x[1][0], x[0]))[1][1]      # several in one millisecond: the last to come
            k -= 60
        return None

    def gone(self, a: float, z: float) -> bool:
        """The feed was away at some time in the minutes from a to z."""
        return any(x // 60 * 60 <= z and y // 60 * 60 >= a for x, y in self.away)

    def common(self, first: float, minutes: int):
        out, a = [], first - 3600
        while a + 60 * (minutes + 4) < first:
            p = self.before(a) if a > self.lo and not self.gone(a - 60, a + 60 * (minutes + 3)) else None
            if p is not None:
                out.append(-self.busiest(p, a, a + 60 * (minutes - 1), first - 60)[0])
            a += 60
        return middle(out) if len(out) >= 15 else None

    def form(self, first: float):
        s, out = first - self.open, []
        for name, v in [x for x in self.vol if x[0] < self.day and self.short(x[1]) == (self.length < 6 * 3600)][:5]:
            use = lambda a, z: [k for k in range(int(a), int(z), 60) if k not in (0, self.length - 60)]
            hour, then = use(max(s - 3600, self.lo - self.open), s), use(s, s + 900)
            x, y = [v[k] for k in hour if k in v], [v[k] for k in then if k in v]
            if len(x) >= 15 and 2 * len(x) >= len(hour) and y and 2 * len(y) >= len(then):
                out.append((sum(y) / len(y)) / (sum(x) / len(x)))
        return middle(out) if len(out) >= 3 else None

    def part(self, a: float, z: float):
        mine = dict(self.vol[0][1]) if self.vol and self.vol[0][0] == self.day else {}
        both = [k for k in range(int(a), int(z) + 1, 60) if mine.get(k - self.open)]
        return sum(sum(n for *_, n in self.by.get(k, ())) for k in both) / sum(mine[k - self.open] for k in both) if len(both) >= 10 else None

    def visit(self, v: dict, to: float) -> dict:
        """{"t", "size", "usual", "shape", "times"}, None for what must not be told."""
        first, end = v["at"] // 60 * 60, to if v["end"] is None else min(to, v["end"] // 60 * 60)
        out = dict.fromkeys(("t", "usual", "shape", "times"), None)
        if first > to:
            return dict(out, size=0)
        n, k = self.busiest(v["price"], first, end, to)
        out.update(size=-n, t=(k + min(k + 300, to + 60)) / 2)
        a, z = max(first - 3600, self.lo), min(end + 240, to)
        if self.gone(first, z):
            return out
        ps = [p for _, p, n in self.by.get(first, ()) if n]
        if ps and (min(ps) > v["price"] * 1.002 or max(ps) < v["price"] * .998):
            return dict(out, size=0)
        part = self.part(a, z)
        u = None if part is not None and part < .5 else self.common(first, int(min(30, (end - first) / 60 + 1)))
        if u:
            out["usual"], s = u, self.form(first)
            if s:
                out.update(shape=s, times=-n / u / s)
        return out


def merged(watch: dict) -> list:
    """[(at, price, from, end, ended, n, sorted names, heavy)]: the level watch's visits, a heavy line's within 3 minutes and 0.03% of a named one in it."""
    named = [[v["at"], v["price"], v["from"], v["end"], v["ended"], v["n"], sorted(v["names"]), False] for v in watch["tests"]]
    alone = []
    for v in watch["visits"]:
        near = sorted((abs(x[1] - v["price"]), abs(x[0] - v["at"]), i) for i, x in enumerate(named) if abs(x[0] - v["at"]) <= 180 and abs(x[1] - v["price"]) <= .0003 * v["price"])
        if near:
            named[near[0][2]][7] = True
        else:
            alone.append([v["at"], v["price"], v["from"], v["end"], v["ended"], v["n"], [], True])
    return sorted(named + alone, key=lambda x: x[:2])


def shares(look: dict, side: int, v: float, b: float):
    k = look["mid"] / look["fut"]
    a, z = (v - b) * k, (v + b) * k
    return sum(n for s, p, n in look["rows"] if s == side and a - 1e-9 <= p <= z + 1e-9) if look["reach"][0] <= a + 1e-9 and z <= look["reach"][1] + 1e-9 else None


def fate(raw: dict, b: dict, band: float) -> dict:
    """The orders at one bubble from the looks (the first is from before the visit's first minute) and the trades of the ETF, with the stretches
    they were heard in. {} when nothing may be said: a pause in the looks until price was there, or trades that were not heard."""
    side, v, looks = 1 if b["from"] == "above" else -1, b["price"], raw["looks"]
    came = [n for n, x in enumerate(looks) if x["t"] >= b["at"] and (x["fut"] - v) * side <= .01 * raw["em"] + 1e-6]
    if not came or not came[0] or max([b["at"] - looks[0]["t"]] + [y["t"] - x["t"] for x, y in zip(looks, looks[1:came[0] + 1])]) > 10:
        return {}
    old, there = looks[came[0] - 1], looks[came[0]:]
    known = [z for a, z in raw["heard"] if a <= old["t"] <= z]
    if not known or there[-1]["t"] > known[0] + 15:
        return {}
    still = [x for x in there if x["t"] <= known[0] and shares(x, side, v, band) is not None]
    before = shares(old, side, v, band)
    if not still or not before:
        return {}
    after, end, n = shares(still[-1], side, v, band), still[-1]["t"], 0
    for t, p, size in raw["trades"]:
        if old["t"] < t <= end:
            x = [y for y in [old, *there] if y["t"] < t][-1]
            n += size * ((v - band) * x["mid"] / x["fut"] - 1e-9 <= p <= (v + band) * x["mid"] / x["fut"] + 1e-9)
    left, gone = after / before, before - after - n
    word = ("refilled" if n >= before else "stood") if left >= .7 else "pulled" if gone > 0 else "eaten"
    return {"before": before, "after": after, "traded": n, "told": word, "pulled": gone if word == "pulled" else 0, "to": end}


def waiting(h: dict, price: float, band: float) -> tuple:
    """(side, shares, times) at a price now: the middle of the looks of the last 15 s with the futures where they are now, against those of the last hour:
    as many points from the middle, or a mean strip of that side of the book, whichever holds more."""
    now = h["now"][-1]
    side = 1 if price <= now["fut"] else -1
    seen = [q for x in h["now"] if now["t"] - x["t"] <= 15 and abs(now["fut"] - x["fut"]) <= band / 2 + 1e-6 and (q := shares(x, side, price, band)) is not None]
    n = middle(seen) if seen and shares(now, side, price, band) is not None else None
    k, stood, mean = now["mid"] / now["fut"], [], []
    for x in h["looks"]:
        a, z = (price - band) * k - now["mid"] + x["mid"], (price + band) * k - now["mid"] + x["mid"]
        if x["reach"][0] <= a + 1e-9 and z <= x["reach"][1] + 1e-9:
            stood.append(sum(q for s, p, q in x["rows"] if s == side and a - 1e-9 <= p <= z + 1e-9))
        points = abs(x["reach"][0 if side == 1 else 1] - x["mid"]) * x["fut"] / x["mid"]
        mean.append(sum(q for s, _, q in x["rows"] if s == side) / (points / (2 * band)) if points > 1e-6 else 0)
    usual = max(middle(stood), middle(mean)) if len(stood) >= 60 else None
    return side, n, n / usual if usual and n is not None else None


# ---------------------------------------------------------------- against what is shown
def differences(a: dict, watch: dict, c: Count, raws: dict) -> list:
    """raws: {(at, price): what raw= gave for that bubble}, "hour": the same for `waiting`."""
    out, to = [], a["asof"] - 60
    shown = [[b["at"], b["price"], b["from"], b["end"], b["ended"], b["n"], sorted(b["names"]), b["heavy"]] for b in a["bubbles"]]
    if shown != merged(watch):
        out.append(f"the visits are not the level watch's: {[x for x in shown if x not in merged(watch)][:3]}")
    for b in a["bubbles"]:
        mine, name = c.visit(b, to), f"{datetime.fromtimestamp(b['at'], ET):%H:%M} {b['price']}"
        for k, tol in (("t", 31), ("size", 1.01), ("usual", 1.01), ("shape", None), ("times", None)):
            x, y = mine[k], b[k]
            if (x is None) != (y is None) or x is not None and abs(x - y) > (tol or {"shape": .001, "times": .0501}[k] + .02 * abs(x)):
                out.append(f"{name}: {k} recounted {x}, shown {y} ({b['why']})")
        if (b["times"] is None) != bool(b["why"]):
            out.append(f"{name}: a missing number without its reason, or a reason beside a number")
        r = raws.get((b["at"], b["price"]))
        if r:
            got = fate(r, b, c.b)
            if bool(got) != bool(b["orders"]) or got and any(abs(got[k] - b["orders"][k]) > 1e-6 if k != "told" else got[k] != b["orders"][k] for k in got):
                out.append(f"{name}: its orders do not agree ({got.get('told')}, shown {(b['orders'] or {}).get('told')})")
    part = c.part(c.lo, to)
    if (part is None) != (a["heard"] is None) or part is not None and abs(part - a["heard"]) > .02:
        out.append(f"the part of the contracts heard: recounted {part}, shown {a['heard']}")
    for w in (a.get("waiting") or {}).get("list", []) if "hour" in raws else []:
        side, n, times = waiting(raws["hour"], w["price"], c.b)
        if side != w["side"] or n is None or abs(n - w["shares"]) > .51 or (times is None) != (w["times"] is None) or times is not None and abs(times - w["times"]) > .0501:
            out.append(f"waiting at {w['price']} does not agree")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--day", default="")
    ap.add_argument("--answer", help="a saved answer of /api/level-bubbles")
    args = ap.parse_args()
    saved, bad, seen = args.answer and json.loads(Path(args.answer).read_text(encoding="utf-8")), 0, 0

    def ask(path):
        with urllib.request.urlopen(args.url + path, timeout=60) as r:
            return json.load(r)
    for m in [saved["market"]] if saved else BAND:
        day = f"&day={args.day or saved['day']}" if args.day or saved else ""
        try:
            for _ in range(4):                       # a minute may end between the questions
                a, watch = saved or ask(f"/api/level-bubbles?market={m}{day}"), ask(f"/api/level-watch?market={m}{day}")
                if saved or [[b["at"], b["end"]] for b in a["bubbles"]] == [[x[0], x[3]] for x in merged(watch)]:
                    break
            if a.get("asof") and a["live"] and not saved:      # the prices to ask for: every bubble's; and the same moment with what it was counted from
                at = ",".join(str(p) for p in sorted({b["price"] for b in a["bubbles"]})[:24])
                a = ask(f"/api/level-bubbles?market={m}&at={at}&raw=0")
            candles = ask(f"/api/heatmap?market={m}&tf=1m").get("candles") or []
        except urllib.error.HTTPError as e:
            print(f"SKIP {m}: the running app does not have this answer ({e.code})")
            continue
        except (OSError, ValueError) as e:
            print(f"SKIP the app does not answer ({type(e).__name__})")
            return 0
        got = trades(watch["from"], watch["to"]) if a.get("asof") else None
        if not got or not got[0][m]:
            print(f"{m}: nothing to count ({a.get('why') or 'no saved trades of the live feed on this PC'})")
            continue
        raws = {}
        if a.get("hour"):
            raws["hour"] = a["hour"]
        for b in [] if saved else a["bubbles"]:
            if b["orders"]:
                r = ask(f"/api/level-bubbles?market={m}&raw={b['at']}")
                now = {(x["at"], x["price"]): x for x in r["bubbles"]}
                for x in r.get("raw") or []:
                    if x["price"] == b["price"]:
                        raws[b["at"], b["price"]] = x
                        b.update({k: now[b["at"], b["price"]][k] for k in ("orders", "end")})      # an open visit's orders move between two questions
        seen += 1
        diff = differences(a, watch, Count(m, watch["from"], a["day"], got[0][m], got[1], volumes(m, a["day"], candles)), raws)
        bad += len(diff)
        n = [b["times"] for b in a["bubbles"] if b["times"] is not None]
        print(f"{m} {a['day']}: {len(a['bubbles'])} visits, {len(n)} with a size against the usual, {sum(x >= 2 for x in n)} heavy, {len(raws) - ('hour' in raws)} with orders recounted, "
              f"{len((a.get('waiting') or {}).get('list', []))} prices waited at: " + ("MATCH" if not diff else "MISMATCH"))
        for line in diff:
            print("   " + line)
    if not seen:
        print("SKIP nothing to count")
        return 0
    print("ALL MATCH" if not bad else f"{bad} MISMATCH")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
