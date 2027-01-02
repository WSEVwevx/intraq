"""Independent recount of the Cockpit's Tandem view: CVD, the SMT marks and each market's share of its expected move.

  python tools/verify_tandem.py [--url http://127.0.0.1:8765]

It shares only the raw input with the page and counts with code of its own, from the written rule (studies/smt_cvd/v2.json); the page's own code
(dashboard/js/tandem-count.js) runs in node on the same input.

1. Every saved day with both futures' one-minute bars and the exchange's volume (the archive branch and studies/backfill). The day's expected move is
   set to 0.5, 0.9 and 1.4% of its open: this part tests the rule, not the day. Each day is also cut at 10:07 AM, 11:30 AM and 1:45 PM: what the page
   marks then must be what the whole day has up to there.
2. What the running app shows now, when it runs: this session and the one before. The expected move is counted again from the calculations saved on this
   PC before the last cash close, in the futures' points by the ratio of the one the rule names, looked up in the files; and it has to be the Cockpit's own.

Tolerances, fixed before the first run: contracts to half a contract (whole ones are exact, estimated ones are rounded for the answer); every mark the
same in its minutes, its prices and whether CVD parted; an expected move within a millionth of it; a share within 0.000001. The minutes of this
PC's live feed are only in the page's memory: tests/test_tandem.py covers them. Reads only. The last line is ALL MATCH, MISMATCH, or SKIP when there
is no node, or nothing of what the app shows could be counted."""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
ET = ZoneInfo("America/New_York")
RULE = json.loads((ROOT / "studies" / "smt_cvd" / "v2.json").read_text(encoding="utf-8"))
BACK, NEAR = RULE["back"], RULE["near_minutes"]
MOVES, CUTS = (.005, .009, .014), ("10:07", "11:30", "13:45", None)


# ---------------------------------------------------------------- the recount
def net(minutes: list) -> list:
    """[(contracts bought less sold so far, minutes so far without contracts, with estimated ones)]. minutes: (start, open, high, low, close, contracts or None, estimated)."""
    side, total, none, guess, before, out = 0, 0, 0, 0, None, []
    for m in minutes:
        for than in (m[1], before):                                  # its own open first, then the close before
            if than is not None and m[4] != than:
                side = 1 if m[4] > than else -1
                break
        before = m[4]
        none, guess = none + (m[5] is None), guess + (m[5] is not None and m[6])
        total += side * (m[5] or 0)
        out.append((total, none, guess))
    return out


def parted(x: list, y: list, move: float) -> list:
    """Where x made a new high or low that y did not, oldest first: (known from, up, x's minute and price before, now, y's before, now, CVD before, now, True: CVD parted
    too / False / None: not known, part of it estimated). The rule's words, one after the other, for the minutes both have."""
    both = sorted({m[0] for m in x} & {m[0] for m in y})
    cvd, xs, ys, out = dict(zip((m[0] for m in x), net(x))), {m[0]: m for m in x}, {m[0]: m for m in y}, []
    for up in (True, False):
        s, far, near = (1, 2, 3) if up else (-1, 3, 2)
        top, dip, other = [s * xs[t][far] for t in both], [s * xs[t][near] for t in both], [s * ys[t][far] for t in both]
        first = lambda row, a, z: max(range(a, z), key=lambda j: (row[j], -j))           # the earliest of the highest
        old = 0
        while (new := next((i for i in range(old + 1, len(both)) if top[i] > top[old]), None)) is not None:
            if not any(top[old] - dip[j] >= BACK * move for j in range(old + 1, new)):
                old = new                                            # it only went on: no pullback, no new high of its own
                continue
            last = new + NEAR
            if last >= len(both):                                    # the other market still has time
                break
            high, since = first(top, new, last + 1), max(1, new - NEAR)
            was, now = first(other, 0, since), first(other, since, last + 1)
            span = range(min(old, since), last + 1)
            whole = all(both[j + 1] - both[j] == 60 for j in span[:-1])
            if other[now] <= other[was] and whole:
                a, b = cvd[both[old]], cvd[both[high]]
                says = None if b[1] > a[1] else s * b[0] < s * a[0]
                at = lambda rows, j: [both[j], rows[both[j]][far]]
                out.append((both[last] + 60, up, at(xs, old), at(xs, high), at(ys, was), at(ys, now), a[0], b[0], says, b[2] > a[2]))
            old = high
    return sorted(out, key=lambda q: q[0])


def minutes_of(answer: dict, a: float, z: float) -> list:
    """The session's minutes that were over, out of the app's answer or a saved day's {"candles"}: the exchange's contracts, else the answer's estimate."""
    guess = dict(answer.get("paid") or [])
    return [(*c[:5], (c[5:] or [0])[0] or guess.get(c[0]) or None, not (c[5:] or [0])[0]) for c in answer["candles"] if a <= c[0] < z and c[0] < answer["candles"][-1][0]]


# ---------------------------------------------------------------- the page's own code
def page_part() -> str:
    return (ROOT / "dashboard" / "js" / "tandem-count.js").read_text(encoding="utf-8")


def page_says(cases: list, code: str | None = None) -> list:
    """[per case: {"cvd": per market, "marks": NQ against ES, ES against NQ, "at": each market's newest share}]. A case: {"h": both answers, "a", "z", "to", "em"}."""
    js = (code or page_part()) + "\nconst all = " + json.dumps(cases) + """;
const one = q => {
  const cut = q.h.map(h => tdCut(tdMins(h), q.a, q.z, q.to ?? Infinity)), over = cut.map(c => c[1]);
  const mark = m => [m.seen, m.up, ...m.x, ...m.y, ...m.cvd, m.split, m.est];
  return {cvd: over.map(o => tdCvd(o).map(c => [c.t, c.sum, c.none, c.est])), marks: [[0, 1], [1, 0]].map(([i, j]) => tdMarks(over[i], over[j], q.em[i]).map(mark)),
    at: cut.map(([seen], i) => (o => o == null ? null : tdOf(o, q.em[i])(seen.at(-1)[4]))(tdOpen(seen, q.a)))};
};
console.log(JSON.stringify(all.map(one)));"""
    return json.loads(subprocess.run(["node", "--max-old-space-size=4096"], input=js, capture_output=True, encoding="utf-8", check=True).stdout)


def differences(case: dict, page: dict) -> list:
    """What the page's answer for one case is not, a line each."""
    out, to = [], case.get("to") or float("inf")
    rows = [[m for m in minutes_of(h, case["a"], case["z"]) if m[0] + 60 <= to] for h in case["h"]]
    for name, mine, theirs in zip(("NQ", "ES"), rows, page["cvd"]):
        own = [(m[0], *c) for m, c in zip(mine, net(mine))]
        bad = [o for o, p in zip(own, theirs) if o[0] != p[0] or abs(o[1] - p[1]) > .5 or [*o[2:]] != p[2:]]
        if bad or len(own) != len(theirs):
            out.append(f"{name}: CVD of {len(own)} minutes, {len(theirs)} shown, {len(bad)} differ")
    for (i, j), name, theirs in zip(((0, 1), (1, 0)), ("NQ against ES", "ES against NQ"), page["marks"]):
        mine = parted(rows[i], rows[j], case["em"][i])
        same = len(mine) == len(theirs) and all([*m[:6], *m[8:]] == [*p[:6], *p[8:]] and abs(m[6] - p[6]) <= .5 and abs(m[7] - p[7]) <= .5 for m, p in zip(map(list, mine), theirs))
        if not same:
            out.append(f"{name}: {len(mine)} times parted, {len(theirs)} shown, or not the same ones")
    for name, h, em, shown in zip(("NQ", "ES"), case["h"], case["em"], page["at"]):
        seen = [c for c in h["candles"] if case["a"] <= c[0] < case["z"] and c[0] + 60 <= to]
        share = (seen[-1][4] - seen[0][1]) / em if seen and seen[0][0] == case["a"] else None      # from the open of the very first minute, or there is none
        if (share is None) != (shown is None) or share is not None and abs(share - shown) > 1e-6:
            out.append(f"{name}: its share of the expected move differs")
    return out


# ---------------------------------------------------------------- 1. every saved day
def saved_days() -> dict:
    """{day: [NQ's bars, ES's]} of the days both have whole minutes with volume for."""
    got: dict = {}
    for f in (ROOT / "studies" / "backfill" / "bars").glob("*/??F-1m.json"):
        got[f.parent.name, f.name[:2]] = f.read_bytes()
    git = lambda *a, **k: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, **k)
    names = [n for n in git("ls-tree", "-r", "--name-only", "origin/archive", "days/", text=True).stdout.split() if n.endswith(("/NQF-1m.json", "/ESF-1m.json"))]
    raw = git("cat-file", "--batch", input="".join(f"origin/archive:{n}\n" for n in names).encode()).stdout if names else b""
    at = 0
    for n in names:
        end = raw.index(b"\n", at)
        size = int(raw[at:end].split()[-1])
        got[n.split("/")[1], n.split("/")[2][:2]] = raw[end + 1:end + 1 + size]
        at = end + size + 2
    return {d: [json.loads(got[d, m])["bars"] for m in ("NQ", "ES")] for d in sorted({k[0] for k in got}) if (d, "NQ") in got and (d, "ES") in got}


def hours(day: str) -> tuple:
    sys.path.insert(0, str(ROOT))
    from gexsys import marketcal
    d = datetime.fromisoformat(day).date()
    return marketcal.rth_open_dt(d).timestamp(), marketcal.rth_close_dt(d).timestamp()


def part_one() -> tuple:
    cases, names = [], []
    for day, bars in saved_days().items():
        a, z = hours(day)
        opens = [next((b[1] for b in m if b[0] == a), None) for m in bars]
        if None in opens:
            continue
        h = [{"candles": [b for b in m if a - 1800 <= b[0] < z + 1800]} for m in bars]
        for move in MOVES:
            for cut in CUTS if move == MOVES[1] else CUTS[-1:]:
                to = datetime.fromisoformat(f"{day}T{cut}").replace(tzinfo=ET).timestamp() if cut else None
                cases.append({"h": h, "a": a, "z": z, "to": to, "em": [o * move for o in opens]})
                names.append(f"{day} at {move:.1%}" + (f", cut at {cut}" if cut else ""))
    if not cases:
        return 0, "no saved day"
    pages, bad = page_says(cases), 0
    for name, case, page in zip(names, cases, pages):
        for line in differences(case, page):
            bad += 1
            print(f"   {name}: {line}")
    whole = {n: p for n, p in zip(names, pages) if "cut" not in n}
    for name, case, page in zip(names, cases, pages):                 # no mark before its time, none that goes
        if case["to"]:
            full = whole[name.split(",")[0]]["marks"]
            if page["marks"] != [[q for q in side if q[0] <= case["to"]] for side in full]:
                bad += 1
                print(f"   {name}: the marks of then are not those the whole day has up to there")
    days = len({n.split(" ")[0] for n in names})
    return bad, f"{days} saved days, {len(cases)} times counted, {sum(len(c) for p in pages for c in p['cvd'])} minutes of CVD, {sum(len(s) for p in pages for s in p['marks'])} times parted"


# ---------------------------------------------------------------- 2. what the app shows
FORWARD = "forward variance between session expirations"


def saved(market: str) -> Path | None:
    """The folder of this PC's own calculations of the full chain."""
    local = Path(os.environ.get("LOCALAPPDATA") or ".") / "gexsys" / "snapshots" / f"{market}-TRADIER"
    real = Path("//localhost") / local.as_posix().replace(":", "$", 1)             # what the Claude app starts sees a copy of the folder; this is the real one
    return next((f for f in (real, local) if f.is_dir()), None)


def files(folder: Path, lo: datetime, hi: datetime) -> list:
    """[(when, file)] of the calculations from lo up to, not with, hi."""
    out, day = [], lo.astimezone(timezone.utc).date()
    while day <= hi.astimezone(timezone.utc).date():
        for f in (folder / f"{day:%Y%m%d}").glob("*.json"):
            if not f.name.endswith(".chain.json"):
                t = datetime.strptime(f"{day:%Y%m%d}{f.name[:6]}", "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
                if lo <= t < hi:
                    out.append((t, f))
        day += timedelta(days=1)
    return sorted(out)


def own_move(s: dict, day: str) -> float | None:
    """What one calculation itself says the session `day` is worth, from the close before to its own close; the number it holds from another stands beside it."""
    em = (s.get("extras") or {}).get("expected_move") or {}
    if "daily_now" in em:
        points, how = em["daily_now"], (em.get("method_now", FORWARD), em.get("expiry_now", day))
    else:
        points, how = em.get("daily_points"), (em.get("daily_method"), em.get("daily_iv_expiry"))
    good = s.get("chain") == "tradier" and s.get("status") != "UNAVAILABLE" and how == (FORWARD, day) and points and math.isfinite(points)
    return points if good else None


def held_move(folder: Path, day: str) -> float | None:
    """The session's expected move in index points: the median of what the calculations of the last 15 minutes before the last cash close say it is worth,
    none there: the newest one from 9:45 AM ET on (docs/methodology/08-levels.md, "Session's expected move")."""
    sys.path.insert(0, str(ROOT))
    from gexsys import marketcal
    before = marketcal.previous_trading_day(datetime.fromisoformat(day).date())
    first, close, got = marketcal.rth_open_dt(before) + timedelta(minutes=15), marketcal.rth_close_dt(before), []
    for t, f in reversed(files(folder, first, close)):
        if got and t < close - timedelta(minutes=15):
            break
        x = own_move(json.loads(f.read_text(encoding="utf-8")), day)
        got += [x] if x else []
    return median(got) if got else None


def calc_taken(folder: Path, day: str) -> dict | None:
    """The saved calculation whose futures ratio counts for the session: the newest made by its open that holds the whole session's move, else the first after it."""
    from gexsys import marketcal
    d = datetime.fromisoformat(day).date()
    since, opens, closes = marketcal.rth_close_dt(marketcal.previous_trading_day(d)), marketcal.rth_open_dt(d), marketcal.rth_close_dt(d)
    for _, f in [*reversed(files(folder, since, opens)), *files(folder, opens, closes)]:
        s = json.loads(f.read_text(encoding="utf-8"))
        em = (s.get("extras") or {}).get("expected_move") or {}
        if (em.get("daily_def"), em.get("daily_iv_expiry"), s.get("status") == "UNAVAILABLE") == ("close_v1", day, False) and em.get("daily_points") and (s.get("futures_map") or {}).get("factor"):
            return s
    return None


def move_says(shown: float | None, took: dict | None, move: float | None) -> tuple:
    """(differs, words) of the expected move the app gives a session, in points of the future. took: the calculation whose ratio counts; move: the held one, index points."""
    if took is None or shown is None:
        return (took is None) != (shown is None), "no calculation holds its expected move" if took is None and shown is None else "MISMATCH, its expected move is in the app or in the files, not in both"
    if took.get("chain") != "tradier":
        return False, "from the backup's chain, its expected move is not counted here"
    same = bool(move) and abs(shown / (move * took["futures_map"]["factor"]) - 1) <= 1e-6
    return not same, "its expected move is the one the last close priced" if same else "MISMATCH, its expected move is not the one the last close priced"


def part_two(url: str) -> tuple:
    """(differences, what was found, sessions counted, the expected moves that could not be counted again)."""
    def ask(path):
        with urllib.request.urlopen(url + path, timeout=30) as r:
            return json.load(r)
    try:
        h = [ask(f"/api/heatmap?market={m}&tf=1m") for m in ("NQ", "ES")]
        newest = [ask(f"/api/levels-day?market={m}") for m in ("NQ", "ES")]
        before = [ask(f"/api/levels-day?market={m}&day={d['prev']}") for m, d in zip(("NQ", "ES"), newest)]
        now = {w["market"]: (((w.get("result") or {}).get("summary") or {}).get("extras") or {}).get("expected_move") or {} for w in ask("/api/all")["workers"]}
    except (OSError, ValueError, KeyError) as e:
        return 0, f"the app does not answer ({type(e).__name__})", 0, []
    bad, said, counted, left = 0, [], 0, []
    for days in (newest, before):
        day, a, z = days[0]["day"], *(datetime.fromisoformat(days[0][k]).timestamp() for k in ("open", "close"))
        if not all("sigma" in d for d in days):
            said.append(f"{day}: nothing to count, the app runs an older version")
            continue
        for m, d in zip(("NQ", "ES"), days):
            if (folder := saved(m)) is None:
                said.append(f"{m} {day}: no calculation saved on this PC to count its expected move from")
                left.append(f"{m}'s of {day}")
                continue
            move = held_move(folder, day)
            wrong, words = move_says(d["sigma"], calc_taken(folder, day), move)
            bad += wrong
            said.append(f"{m} {day}: {words}")
            left += [f"{m}'s of {day}"] * words.endswith("is not counted here")
            if move and now.get(m, {}).get("daily_iv_expiry") == day and abs(now[m]["daily_points"] / move - 1) > 1e-6:
                bad += 1
                said.append(f"{m} {day}: MISMATCH, the Cockpit's expected range has another one")
        if all(d["sigma"] for d in days) and all(any(a <= c[0] < z for c in x["candles"][:-1]) for x in h):
            case = {"h": [{k: x.get(k) for k in ("candles", "paid")} for x in h], "a": a, "z": z, "to": None, "em": [d["sigma"] for d in days]}
            lines = differences(case, page_says([case])[0])
            bad, counted = bad + len(lines), counted + 1
            said.append(f"{day}: " + ("; ".join(lines) or "the same marks, CVD and shares"))
    return bad, "; ".join(said), counted, left


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    url = ap.parse_args().url
    if not shutil.which("node"):
        print("SKIP node is not installed: the page's own code cannot run")
        return 0
    one, text = part_one()
    print(f"the rule on {text}: " + ("MATCH" if not one else f"{one} MISMATCH"))
    two, said, counted, left = part_two(url)
    print(f"the app now: {said}")
    if not one + two and not counted:
        print("SKIP nothing of what the app shows could be counted")
        return 0
    print(f"{one + two} MISMATCH" if one + two else "ALL MATCH" + (f", without the expected moves that could not be counted again: {', '.join(left)}" if left else ""))
    return 1 if one + two else 0


if __name__ == "__main__":
    sys.exit(main())
