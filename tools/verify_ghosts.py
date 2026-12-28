"""The Cockpit's card "Today against the sessions before" counted again from this PC's saved plans and minutes:
python tools/verify_ghosts.py [--base <gexsys folder>]

It shares only the raw files with the app: the saved plans (sessions/), the saved 1-minute futures bars (minutes/) and the replacement
bars of the roll days (trackrecord/corrected_minutes). The app's code is asked only for the answers being checked.

1. The server's answer (gexpro/ghosts.py, GET /api/ghosts), NQ and ES: which sessions count, the plan each one is measured by (its
   record, live or rebuilt), its 9:30 regime, its priced move in futures points, its open and every bar. Each of those plans must
   have been worked out before its own 9:30 AM. An OCC estimate's move under nine tenths of one session at the volatility saved
   with it (price x volatility / sqrt(252)) is taken as that one session: the mistake of 24 Dec 2026.
2. The page's numbers (dashboard/js/ghosts.js, its own functions run in node on that answer). Every session's way and range at every
   minute. Then each session in turn is the one looked at, at nine minutes of its day and after its close: its range so far, how
   many of those before had gone further, the quarter, half and three-quarter marks of theirs, the day's size in a word, the minutes
   of its high and its low, and the list, every range in it and its order. While it runs the others count up to the same minute; once
   it is over they are whole sessions, for a half day too.

Tolerances, fixed before the first run: names, counts, minutes, words and the order of the list equal; an open and every bar equal; a
priced move within 0.0001 points (the answer keeps four decimals); a share of one within 0.00001.

It reads only. The last line is ALL MATCH, how many differences there are, or SKIP without saved sessions or node."""
from __future__ import annotations

import json
import math
import os
import shutil
import statistics
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gexpro.site import page_js  # noqa: E402
from tools.verify_alpha import FOLDERS, NY, RANK, late, raw_sessions  # noqa: E402    (this side's own reading of the records)

COUNT, FEW, SOON, HOLE = 20, 5, 30, 10
MOMENTS = (1, 5, 29, 30, 95, 180, 209, 300, 389, None)          # minutes after the open; None: an hour after the close
POINTS, SHARE = 1e-4, 1e-5


def opened(day: str) -> datetime:
    return datetime.fromisoformat(day + "T09:30").replace(tzinfo=NY)


def whole(p: dict) -> bool:
    """A plan's move is the whole session's when its definition says so (close_v1), or when it priced 20 hours or more: (em / price / IV)^2 of a year."""
    return p.get("em_def") == "close_v1" or bool(p.get("em_iv")) and (p["em"] / p["ref"] / p["em_iv"]) ** 2 * 365 * 24 >= 20


def one(day: str, market: str, have: dict, base: Path) -> dict | None:
    """A session as its files have it, or None when it cannot be compared."""
    plans = sorted((r for r in have if have[r].get("plan")), key=lambda r: (late(have[r]), RANK.index(r)))
    fit = [r for r in plans if have[r]["plan"].get("em") and have[r]["plan"].get("ref") and whole(have[r]["plan"])]
    name = f"{day}_{market}.json"
    files = [f for f in (base / FOLDERS[r] / "minutes" / name for r in [*fit[:1], *FOLDERS]) if f.exists()]
    if not fit or not files:
        return None
    m, plan, swap = json.loads(files[0].read_text(encoding="utf-8")), have[fit[0]]["plan"], ROOT / "trackrecord" / "corrected_minutes" / name
    bars, ratio, first = m["bars"], m["ratio"], math.floor(m["index_open"] * m["ratio"] * 4 + 0.5) / 4
    if swap.exists():                                            # saved on the contract that was leaving
        new = json.loads(swap.read_text(encoding="utf-8"))["bars"]
        bars, first = [[b[0], *b[2:]] for b in new], new[0][1]
        ratio = round(first / m["index_open"], 6)
    n, at, year = m.get("close_min", 390), [b[0] for b in bars], plan["ref"] * (plan.get("em_iv") or 0)
    if not at or at[0] or max(b - a for a, b in zip(at, [*at[1:], n])) > HOLE + 1:
        return None
    short = fit[0] == "occ" and plan["em"] * 252 ** 0.5 < 0.9 * year
    return {"session": day, "n": n, "source": fit[0], "rebuilt": late(have[fit[0]]), "regime": have[plans[0]]["plan"].get("regime"),
            "unit": (year / 252 ** 0.5 if short else plan["em"]) * (plan.get("ratio") or ratio), "open": first, "bars": bars, "asof": plan["asof"]}


def far(s: dict, k: int) -> float:
    """High minus low of the bars that began before minute k, in the session's own priced moves."""
    seen = [b for b in s["bars"] if b[0] < k]
    return (max(b[1] for b in seen) - min(b[2] for b in seen)) / s["unit"]


def way(s: dict, k: int) -> float:
    return ([b[3] for b in s["bars"] if b[0] < k][-1] - s["open"]) / s["unit"]


def looked_at(me: dict, before: list, k: int | None) -> dict:
    """What the card says of a session k minutes after its open, or after its close, beside those before it."""
    over = k is None or k >= me["n"]
    k = me["n"] if over else min(k, me["bars"][-1][0] + 1)       # no further than its bars go
    r, theirs = far(me, k), [far(s, 390 if over else k) for s in before]
    marks = statistics.quantiles(theirs, n=4, method="inclusive") if len(theirs) >= FEW else None
    seen = [b for b in me["bars"] if b[0] < k]
    top, low = max(b[1] for b in seen), min(b[2] for b in seen)
    rows = sorted([(me["session"], r, r), *((s["session"], x, far(s, 390)) for s, x in zip(before, theirs))], key=lambda x: -x[1])
    return {"k": k, "over": over, "r": r, "w": way(me, k), "more": sum(x > r for x in theirs), "marks": marks,
            "size": "" if not marks or k < SOON else "a small" if r < marks[0] else "a big" if r > marks[2] else "an ordinary",
            "hi": next(b[0] for b in seen if b[1] == top), "lo": next(b[0] for b in seen if b[2] == low),
            "names": [x[0] for x in rows], "then": [x[1] for x in rows], "whole": [x[2] for x in rows]}


def app_answer(base: Path, market: str) -> dict:
    """GET /api/ghosts over the same folders, on this checkout's code."""
    from gexpro.ghosts import Ghosts
    from gexsys import marketcal
    from trackrecord.component import TrackRecordComponent
    records = {r: TrackRecordComponent(lambda d: {}, marketcal.is_trading_day, marketcal.rth_close_dt, store_dir=base / f) for r, f in FOLDERS.items()}
    return Ghosts(records).payload(market)


def page_answer(ans: dict) -> dict:
    """The page's own functions on that answer: every way and range, and each session looked at in turn."""
    js = page_js()
    sessions = {s["session"]: [opened(s["session"]).astimezone(timezone.utc).isoformat(), s["close_min"]] for s in ans["sessions"]}
    src = "function sessionOf(" + js.split("function sessionOf(", 1)[1].split("\n}", 1)[0] + "\n}\n//" + js.split("// ---------- ghosts: the numbers", 1)[1].split("// ---------- ghosts: the card", 1)[0] + f"""
const ans = {json.dumps(ans)}, days = {json.dumps(sessions)}, moments = {json.dumps(MOMENTS)}, t = (d, m) => Date.parse(days[d][0]) + m * 60000;
ans.sessions = ans.sessions.map(ghoPath);
const cal = {{past_sessions: ans.sessions.map(s => ({{date: s.session, open: days[s.session][0], close: new Date(t(s.session, s.close_min)).toISOString()}}))}};
console.log(JSON.stringify({{paths: ans.sessions.map(s => [s.w, s.r]), seen: ans.sessions.map(s => moments.map(m => {{
  const st = ghoState(ans, t(s.session, m == null ? s.close_min + 60 : m), cal, [], [], null), rows = ghoRows(st), e = ghoEnds(st.me, st.k);
  return {{day: st.day.date, k: st.k, over: st.over, r: st.r, w: ghoAt(st.me.w, st.k), more: st.more, marks: st.marks, size: ghoSize(st), hi: e.hi[0], lo: e.lo[0],
    names: rows.map(x => x.s.session), then: rows.map(x => x.x), whole: rows.map(x => x.z)}}; }}))}}));"""
    return json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)


def near(a, b, tol: float) -> bool:
    """Two numbers, or two lists of them, within tol; None only beside None."""
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(abs(x - y) <= tol for x, y in zip(a, b))
    return a is None and b is None if a is None or b is None or isinstance(a, list) or isinstance(b, list) else abs(a - b) <= tol


def compare(base: Path, market: str) -> tuple[list[str], str]:
    """Every difference, and what was compared in a line."""
    raw, ans = raw_sessions(base), app_answer(base, market)
    days = sorted({d for d, m in raw if m == market}, reverse=True)
    mine = [s for s in (one(d, market, raw[(d, market)], base) for d in days) if s][:COUNT + 1]
    bad = [] if [s["session"] for s in ans["sessions"]] == [s["session"] for s in mine] else [f"{market}: the sessions, mine {[s['session'] for s in mine]}, app {[s['session'] for s in ans['sessions']]}"]
    if bad or not mine:
        return bad, f"{market}: no session"
    for s, a in zip(mine, ans["sessions"]):
        for k in ("source", "rebuilt", "regime", "open", "bars"):
            if s[k] != a[k]:
                bad.append(f"{market} {s['session']}: {k}, mine {str(s[k])[:80]}, app {str(a[k])[:80]}")
        if s["n"] != a["close_min"] or not near(s["unit"], a["unit"], POINTS):
            bad.append(f"{market} {s['session']}: minutes and priced move, mine {s['n']}, {s['unit']}, app {a['close_min']}, {a['unit']}")
        if datetime.fromisoformat(s["asof"]) >= opened(s["session"]):
            bad.append(f"{market} {s['session']}: its plan was worked out at {s['asof']}, after its open")
    page, moments = page_answer(ans), 0
    for i, s in enumerate(mine):
        w, r = page["paths"][i]
        if not near(w, [0.0] + [way(s, k) for k in range(1, s["n"] + 1)], SHARE) or not near(r, [0.0] + [far(s, k) for k in range(1, s["n"] + 1)], SHARE):
            bad.append(f"{market} {s['session']}: its way or its range at some minute")
        for m, got in zip(MOMENTS, page["seen"][i]):
            want, moments = looked_at(s, mine[i + 1:], m), moments + 1
            off = [k for k, v in want.items() if not (near(v, got[k], SHARE) if k in ("r", "w", "marks", "then", "whole") else v == got[k])]
            if off or got["day"] != s["session"]:
                bad.append(f"{market} {s['session']} after {m or 'its close'}: " + "; ".join(f"{k}, mine {want[k]}, page {got[k]}" for k in off)[:400])
    return bad, f"{market}: {len(mine)} sessions, {mine[-1]['session']} to {mine[0]['session']}, looked at {moments} times"


def main() -> int:
    i = sys.argv.index("--base") + 1 if "--base" in sys.argv else 0
    base = Path(sys.argv[i]) if i else Path(os.environ.get("LOCALAPPDATA", ".")) / "gexsys"
    if not shutil.which("node") or not raw_sessions(base):
        print("SKIP node is not installed" if not shutil.which("node") else "SKIP no saved records on this PC")
        return 0
    count = 0
    for market in ("NQ", "ES"):
        for _ in range(2):                                       # a session saved while this runs would differ: a real difference is still there the second time
            bad, line = compare(base, market)
            if not bad:
                break
        print(line)
        for b in bad[:20]:
            print("FAIL", b)
        count += len(bad)
    print("ALL MATCH" if not count else f"{count} DIFFERENCES")
    return int(count > 0)


if __name__ == "__main__":
    sys.exit(main())
