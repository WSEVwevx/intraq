"""The registered studies, on this PC only (they read the Tradier record, which never leaves it), three written on 23 Dec 2026
and level_overshoot the day after:

  regime_range v2          does the regime frozen before 9:30 say how far the session ranges?      studies/regime_range/v2.json
  regime_half_hour v1      ... and the regime on screen, how far the next half hour ranges?         studies/regime_half_hour/v1.json
  first_expiry_levels v2   does a first touch of the first expiry's C1-C3 / P1-P3 hold more often than one of a plain
                           strike the same distance from the open?                                  studies/first_expiry_levels/v2.json
  level_overshoot v1       after a touch, does price run less far past a level than past the price as far away on the
                           other side? NQ and ES together                                           studies/level_overshoot/v1.json
  heavy_lines v1           does price turn at a heavy line more often than at other prices, and does a trade there pay? Both
                           markets together, from 30 Dec 2026; counted in gexpro/heavy_trial.py, day by day  studies/heavy_lines/v1.json

Until a market has its minimum only counts are given, never a rate. The sample is then fixed: the shortest run of
sessions from the start date that reaches the minimum, so later sessions cannot move it. The test runs once and its
result is saved in <state>/registered/<study>_v<n>_<market>.json, which is never rewritten. An independent recount is
in tools/verify_registered.py (tools/check.py runs it). The definitions decide everything here; nothing is tuned.

Where a definition can be read two ways, the reading used, settled on 24 Dec 2026 before any session it counts:
  - a session without one usable half hour is not one of regime_half_hour's sessions (left out and counted);
  - "less than 60 minutes to the close" is measured from the start of the touching 1-minute bar, so 3:00 PM ET counts;
  - "the first three C": three entries are taken, then a repeated price is dropped, so there can be fewer than three.
And of level_overshoot, settled on 26 Dec 2026:
  - a session is a day, NQ and ES together; the newest day counts once both markets are in, an older one with what it has;
  - "the 30 minutes from the touch" are 30 one-minute bars, the touching one the first;
  - the result waits while a half hour up to its last day has no calculation and that day is under a week older than the
    newest graded one: the cloud's rows can come after the grade;
  - a mirror price that is itself a level stays in, and so does a row the ledger wrote late (from what was saved then).
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import random
import statistics
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, Optional

from gexsys import atomic, marketcal
from trackrecord.reactions import at_plan_ratio, corrected, paste_tokens
from trackrecord.tradier_series import rebuilt

from . import heavy_trial as T

log = logging.getLogger("gexpro.registered")
ROOT = Path(__file__).resolve().parents[1]
DEFS = {"regime_range": ROOT / "studies" / "regime_range" / "v2.json",
        "regime_half_hour": ROOT / "studies" / "regime_half_hour" / "v1.json",
        "first_expiry_levels": ROOT / "studies" / "first_expiry_levels" / "v2.json",
        "level_overshoot": ROOT / "studies" / "level_overshoot" / "v1.json",
        "heavy_lines": T.DEFINITION}
START = "2026-12-28"
REPS = 10_000
SIDES = ("POSITIVE", "NEGATIVE")
EM_DEF, VOTE = "close_v1", "regime_vote v1"
# regime_range
RR_MIN, RR_SEED, RR_PASS = 20, 20261223, 0.025
# regime_half_hour: twelve half hours from 10:00 AM ET, minutes after the open
SLOTS = tuple(range(30, 390, 30))
HH_BARS, HH_MIN, HH_SIDE, HH_SEED, HH_CI_SEED, HH_PASS = 25, 40, 15, 20261224, 20261225, 0.0125
AGE = (timedelta(minutes=3), timedelta(minutes=15))         # how old the regime on screen may be at the start
# first_expiry_levels
FE_TOUCH, FE_SLIP, FE_HOLD, FE_MIN, FE_TOUCHES, FE_SEED, FE_PASS = 0.01, 0.05, 60, 40, 60, 20261226, 0.0125
STEP = {"NQ": 10, "ES": 5}
# level_overshoot
LO_NEAR, LO_BARS, LO_ROOM, LO_MIN, LO_SEED = 0.02, 25, 30, 60, 20261227
LO_LATE = timedelta(days=7)                                 # a half hour without a row is waited for this long: the cloud's come later
LO_LEVELS = {1: ("nearest_call_1", "call_wall"), -1: ("nearest_put_1", "put_wall")}      # by side: above the price, below it


def sha(study: str) -> str:
    return hashlib.sha256(DEFS[study].read_bytes()).hexdigest()


def early(d: str) -> bool:
    day = date.fromisoformat(d)
    return marketcal.rth_close_dt(day) - marketcal.rth_open_dt(day) < timedelta(minutes=390)


def _interval(xs: list[float]) -> list[float]:
    xs = sorted(xs)
    return [xs[int(0.025 * len(xs))], xs[min(len(xs) - 1, int(0.975 * len(xs)))]]


# ---------------------------------------------------------------- regime_range v2
def rr_rows(sessions: Iterable[dict], market: str) -> tuple[list[tuple[str, str, float]], dict]:
    """([(session, regime, range / expected move)], what was left out, by reason) from the joined record's files."""
    rows, left = [], {}
    for s in sorted((s for s in sessions if s["market"] == market and s["session"] >= START), key=lambda s: s["session"]):
        p, o = s.get("plan") or {}, s.get("outcome") or {}
        why = ("rebuilt plan" if rebuilt(s) else "early close" if early(s["session"])
               else "another plan rule" if p.get("em_def") != EM_DEF or p.get("regime_def") != VOTE
               else "no graded high and low" if s.get("status") != "graded" or o.get("high") is None or o.get("low") is None or not p.get("em")
               else "no clear regime" if p.get("regime") not in SIDES else None)
        if why:
            left[why] = left.get(why, 0) + 1
        else:
            rows.append((s["session"], p["regime"], (o["high"] - o["low"]) / p["em"]))
    return rows, left


def rr_sample(rows: list) -> Optional[list]:
    n = {k: 0 for k in SIDES}
    for i, r in enumerate(rows):
        n[r[1]] += 1
        if min(n.values()) >= RR_MIN:
            return rows[:i + 1]
    return None


def rr_test(rows: list, reps: int = REPS) -> dict:
    lab, x = [r[1] for r in rows], [r[2] for r in rows]

    def stat(ls):
        return (statistics.median(v for v, k in zip(x, ls) if k == "NEGATIVE")
                - statistics.median(v for v, k in zip(x, ls) if k == "POSITIVE"))
    real, rng, ls, n = stat(lab), random.Random(RR_SEED), list(lab), 0
    for _ in range(reps):
        rng.shuffle(ls)
        n += stat(ls) >= real
    p = (1 + n) / (reps + 1)
    return {"statistic": real, "p": p, "pass": p < RR_PASS, "sessions": len(rows),
            "groups": {k: lab.count(k) for k in SIDES},
            "medians": {k: statistics.median(v for v, q in zip(x, lab) if q == k) for k in SIDES}}


# ---------------------------------------------------------------- regime_half_hour v1
def window_range(bars: list, start: int, em: float) -> Optional[float]:
    b = [x for x in bars if start <= x[0] < start + 30]
    if len(b) < HH_BARS:
        return None
    span = max(x[1] for x in b) - min(x[2] for x in b)
    return math.log(span / em) if span > 0 else None


def hh_session(rec: dict, labels: list[Optional[str]]) -> list:
    """Twelve [label or None, last, next] of one session's 1-minute record. A window missing either range has neither, and
    keeps its label: the null hands a session's twelve labels over whole."""
    em = rec["em"] * rec["ratio"]
    out = []
    for t, lab in zip(SLOTS, labels):
        last, nxt = window_range(rec["bars"], t - 30, em), window_range(rec["bars"], t, em)
        ok = last is not None and nxt is not None
        out.append([lab if lab in SIDES else None, last if ok else None, nxt if ok else None])
    return out


def hh_usable(w: list, side: Optional[str] = None) -> bool:
    """Has the session a window with both ranges (of this label, when one is asked for)?"""
    return any(x[1] is not None and side in (None, x[0]) for x in w)


def hh_sample(rows: list) -> Optional[list]:
    """rows: [(session, twelve windows)] by date."""
    n = 0
    side = {k: 0 for k in SIDES}
    for i, (_, w) in enumerate(rows):
        n += 1
        for k in SIDES:
            side[k] += hh_usable(w, k)
        if n >= HH_MIN and min(side.values()) >= HH_SIDE:
            return rows[:i + 1]
    return None


def hh_residuals(rows: list) -> list[list[Optional[float]]]:
    """next minus the baseline a_slot + b x last, each session predicted by a fit that leaves it out."""
    S = [[0.0] * 5 for _ in SLOTS]                                  # n, sum x, sum y, sum xx, sum xy of each slot

    def add(w, sign):
        for k, x in enumerate(w):
            if x[1] is not None:
                for j, v in enumerate((1.0, x[1], x[2], x[1] * x[1], x[1] * x[2])):
                    S[k][j] += sign * v
    for _, w in rows:
        add(w, 1)
    out = []
    for _, w in rows:
        add(w, -1)
        sxx = sum(s[3] - s[1] * s[1] / s[0] for s in S if s[0] > 0.5)
        sxy = sum(s[4] - s[1] * s[2] / s[0] for s in S if s[0] > 0.5)
        b = sxy / sxx if sxx > 1e-12 else 0.0
        out.append([x[2] - (S[k][2] / S[k][0] + b * (x[1] - S[k][1] / S[k][0])) if x[1] is not None and S[k][0] > 0.5 else None
                    for k, x in enumerate(w)])
        add(w, 1)
    return out


def hh_stat(labels: list, resid: list) -> Optional[float]:
    s = {k: [0.0, 0] for k in SIDES}
    for ls, rs in zip(labels, resid):
        for k, r in zip(ls, rs):
            if k and r is not None:
                s[k][0] += r
                s[k][1] += 1
    return s["NEGATIVE"][0] / s["NEGATIVE"][1] - s["POSITIVE"][0] / s["POSITIVE"][1] if all(v[1] for v in s.values()) else None


def hh_test(rows: list, reps: int = REPS) -> dict:
    lab, resid = [[x[0] for x in w] for _, w in rows], hh_residuals(rows)
    real, rng, order, n = hh_stat(lab, resid), random.Random(HH_SEED), list(range(len(rows))), 0
    for _ in range(reps):
        rng.shuffle(order)
        v = hh_stat([lab[i] for i in order], resid)
        n += v is None or v >= real                               # an order that cannot be scored never helps
    p, rng, boot = (1 + n) / (reps + 1), random.Random(HH_CI_SEED), []
    for _ in range(reps):
        pick = [rng.randrange(len(rows)) for _ in rows]
        v = hh_stat([lab[i] for i in pick], [resid[i] for i in pick])
        if v is not None:
            boot.append(v)
    used = [(k, r) for ls, rs in zip(lab, resid) for k, r in zip(ls, rs) if r is not None]
    roll = [i for i, (d, _) in enumerate(rows) if marketcal.roll_week(date.fromisoformat(d))]
    return {"statistic": real, "p": p, "pass": p < HH_PASS, "interval": _interval(boot), "sessions": len(rows),
            "range_pct": 100 * (math.exp(real) - 1), "range_pct_interval": [100 * (math.exp(v) - 1) for v in _interval(boot)],
            "windows": {k: sum(q == k for q, _ in used) for k in SIDES}, "windows_without_label": sum(q is None for q, _ in used),
            "windows_without_bars": sum(x[1] is None for _, w in rows for x in w),
            "roll_weeks": {"sessions": len(roll), "statistic": hh_stat([lab[i] for i in roll], [resid[i] for i in roll])}}


_labels: dict = {}                                               # (folder, day) -> (files that day, labels)


def labels_kept(folder: Path, d: str) -> list[Optional[str]]:
    """labels_of, read again only when the day has another number of saved calculations (110 a day, 5 MB)."""
    n = sum(1 for _ in (folder / d.replace("-", "")).glob("*.json"))
    if _labels.get((folder, d), (None,))[0] != n:
        _labels[(folder, d)] = (n, labels_of(folder, d))
    return _labels[(folder, d)][1]


def labels_of(folder: Path, d: str) -> list[Optional[str]]:
    """The regime on screen at each window's start: the newest usable saved Tradier calculation 3 to 15 minutes old."""
    opens, seen = marketcal.rth_open_dt(date.fromisoformat(d)), []
    a, b = opens + timedelta(minutes=SLOTS[0]) - AGE[1], opens + timedelta(minutes=SLOTS[-1]) - AGE[0]
    for f in sorted((folder / a.astimezone(timezone.utc).strftime("%Y%m%d")).glob("*.json")):
        t = f.name[:6]                                             # when it was saved, UTC: at or after its as-of time
        if not (t.isdigit() and a.astimezone(timezone.utc).strftime("%H%M%S") <= t <= (b + timedelta(hours=1)).astimezone(timezone.utc).strftime("%H%M%S")):
            continue
        try:
            s = json.loads(f.read_bytes())
        except (OSError, ValueError):
            continue
        if s.get("chain") != "tradier" or s.get("status") in (None, "UNAVAILABLE") or s.get("regime") == "UNAVAILABLE":
            continue
        v = s.get("regime_vote") or {}
        seen.append((datetime.fromisoformat(s["asof"]), v.get("label") if v.get("version") == VOTE else None))
    out = []
    for m in SLOTS:
        start = opens + timedelta(minutes=m)
        ok = [x for x in seen if start - AGE[1] <= x[0] <= start - AGE[0]]
        out.append(max(ok, key=lambda x: x[0])[1] if ok else None)
    return out


# ---------------------------------------------------------------- first_expiry_levels v2
def r0_levels(paste: str) -> list[tuple[str, float]]:
    """[(side C or P, index price)]: the first three C and the first three P of R0; a price listed twice counts once."""
    n, out = {"C": 0, "P": 0}, []
    for item in (paste_tokens(paste).get("R0") or "").split(","):
        k, v = item[:1], item[1:].split(":")[0]
        if k in n and n[k] < 3:
            n[k] += 1
            p = float(v)
            if all(p != q for _, q in out):
                out.append((k, p))
    return out


def reach(rec: dict, level: float) -> str:
    """held, broke, late (first touched with under 60 minutes left), untouched, or side-less, of an index price."""
    r, em = rec["ratio"], rec["em"] * rec["ratio"]
    lv, op = level * r, rec["index_open"] * r
    if abs(lv - op) <= FE_TOUCH * em:
        return "no side"
    up = lv > op
    for i, b in enumerate(rec["bars"]):
        if (b[1] >= lv - FE_TOUCH * em) if up else (b[2] <= lv + FE_TOUCH * em):
            if rec["close_min"] - b[0] < FE_HOLD:
                return "late"
            after = [x for x in rec["bars"][i:] if x[0] <= b[0] + FE_HOLD]
            past = max(x[1] for x in after) - lv if up else lv - min(x[2] for x in after)
            return "broke" if past > FE_SLIP * em else "held"
    return "untouched"


def fe_real(rows: list) -> list[list[tuple[str, str]]]:
    return [[(k, reach(rec, p)) for k, p in lv] for _, rec, lv in rows]


def fe_plain(rows: list, market: str) -> list[list[tuple[str, str]]]:
    """For each session, how the other sessions' distances fared as plain strikes on it."""
    dist = [[(k, (p - rec["index_open"]) / rec["em"]) for k, p in lv if reach(rec, p) != "no side"] for _, rec, lv in rows]
    out = []
    for i, (_, rec, own) in enumerate(rows):
        got = []
        for j, ds in enumerate(dist):
            for k, x in ds if j != i else ():
                p = math.floor((rec["index_open"] + x * rec["em"]) / STEP[market] + 0.5) * STEP[market]
                if all(abs(p - q) > FE_TOUCH * rec["em"] for _, q in own):
                    got.append((k, reach(rec, p)))
        out.append([x for x in got if x[1] != "no side"])
    return out


def _tally(xs: Iterable) -> tuple[int, int]:
    h = [x[1] for x in xs if x[1] in ("held", "broke")]
    return h.count("held"), len(h)


def fe_sample(rows: list) -> Optional[list]:
    """rows: [(session, 1-minute record, levels)] by date."""
    n = 0
    for i, r in enumerate(fe_real(rows)):
        n += _tally(r)[1]
        if i + 1 >= FE_MIN and n >= FE_TOUCHES:
            return rows[:i + 1]
    return None


def fe_test(rows: list, market: str, reps: int = REPS) -> dict:
    real, plain = fe_real(rows), fe_plain(rows, market)
    per = [(*_tally(a), *_tally(b)) for a, b in zip(real, plain)]

    def diff(xs):
        a, b, c, d = (sum(x[k] for x in xs) for k in range(4))
        return a / b - c / d if b and d else None
    stat, rng, boot, n = diff(per), random.Random(FE_SEED), [], 0
    for _ in range(reps):
        v = diff([per[rng.randrange(len(per))] for _ in per])
        n += v is None or v <= 0
        if v is not None:
            boot.append(v)
    p, tot = (1 + n) / (reps + 1), [sum(x[k] for x in per) for k in range(4)]
    side = lambda src, k: list(_tally(x for r in src for x in r if x[0] == k))
    roll = [x for x, (d, _, _) in zip(per, rows) if marketcal.roll_week(date.fromisoformat(d))]
    return {"statistic": stat, "p": p, "pass": p < FE_PASS, "interval": _interval(boot), "sessions": len(rows),
            "real": tot[:2], "plain": tot[2:], "late": sum(x[1] == "late" for r in real for x in r),
            "sides": {k: {"real": side(real, k), "plain": side(plain, k)} for k in "CP"},
            "roll_weeks": {"sessions": len(roll), "statistic": diff(roll) if roll else None}}


# ---------------------------------------------------------------- level_overshoot v1
def lo_past(bars: list, start: int, side: int, level: float, em: float) -> Optional[float]:
    """How far price ran past a level (side 1: above the price at the half hour, -1: below) in the 30 minutes from its first
    touch, in expected moves; below 0 when it stopped short of it, None without a touch in the half hour from `start`."""
    ahead = lambda b: (b[1] - level if side > 0 else level - b[2]) / em
    t = next((b[0] for b in bars if start < b[0] < start + 30 and ahead(b) >= -LO_NEAR), None)
    return None if t is None else max(ahead(b) for b in bars if t <= b[0] < t + LO_ROOM)


def lo_prices(bars: list, start: int, calc: dict, em: float) -> list[tuple[str, int, float]]:
    """[("level" or "mirror", side, price)] at a half hour, all known then: the calculation's levels against the last bar before it."""
    before, at, out = [b for b in bars if b[0] < start], {x["name"]: x["index"] for x in calc.get("levels") or []}, []
    for side, names in LO_LEVELS.items() if before else ():
        price = before[-1][3]
        for lv in sorted({at[n] for n in names if at.get(n) is not None and side * (at[n] - price) >= LO_NEAR * em}):
            out += [("level", side, lv), ("mirror", -side, 2 * price - lv)]
    return out


def lo_session(rec: dict, row: Callable[[int], Optional[dict]]) -> tuple[list[tuple[str, float]], int]:
    """([("level" or "mirror", past)], half hours without a calculation) of one market's session at its plan's ratio, in index points.
    row(minute): the levels ledger's row at that many minutes after the open."""
    r, em, out, none = rec["ratio"], rec["em"], [], 0
    bars = [[b[0], *(x / r for x in b[1:])] for b in rec["bars"]]
    for m in SLOTS:
        calc, after = (row(m) or {}).get("calc"), [b for b in bars if m <= b[0] < m + 30 + LO_ROOM]
        none += not calc
        if calc and sum(b[0] < m + 30 for b in after) >= LO_BARS:
            got = [(kind, lo_past(after, m, side, lv, em)) for kind, side, lv in lo_prices(bars, m, calc, em)]
            out += [x for x in got if x[1] is not None]
    return out, none


def lo_days(per: dict[str, dict[str, dict]]) -> list[tuple[str, dict[str, dict]]]:
    """{session: {market: its touches and expected move}} as the sample's days: the first 60 with a touch, the newest one only
    when both markets are in."""
    if per and len(per[max(per)]) < len(STEP):
        per = {d: x for d, x in per.items() if d != max(per)}
    return [(d, x) for d, x in sorted(per.items()) if any(v["touches"] for v in x.values())][:LO_MIN]


def lo_test(days: list, reps: int = REPS) -> dict:
    kinds = ("level", "mirror")
    pasts = [{k: [p for v in x.values() for q, p in v["touches"] if q == k] for k in kinds} for _, x in days]

    def diff(ds):
        a, b = ([p for d in ds for p in d[k]] for k in kinds)
        return statistics.median(a) - statistics.median(b) if a and b else None
    rng, boot = random.Random(LO_SEED), []
    for _ in range(reps):
        v = diff([pasts[rng.randrange(len(pasts))] for _ in pasts])
        if v is not None:
            boot.append(v)
    stat, ends = diff(pasts), _interval(boot)

    def shown(xs):
        q = statistics.quantiles(xs, n=20, method="inclusive") if len(xs) > 1 else None
        return {"median": q[9], "p75": q[14], "p90": q[17]} if q else None
    room = {m: {k: {"touches": sum(q == k for _, x in days if m in x for q, _ in x[m]["touches"]),
                    "moves": shown([p for _, x in days if m in x for q, p in x[m]["touches"] if q == k]),
                    "points": shown([p * x[m]["em"] for _, x in days if m in x for q, p in x[m]["touches"] if q == k])} for k in kinds} for m in STEP}
    roll = [d for (s, _), d in zip(days, pasts) if marketcal.roll_week(date.fromisoformat(s))]
    return {"statistic": stat, "interval": ends, "pass": ends[1] < 0, "sessions": len(days),
            "medians": {k: statistics.median(p for d in pasts for p in d[k]) for k in kinds}, "touches": {k: sum(len(d[k]) for d in pasts) for k in kinds},
            "room": room, "roll_weeks": {"sessions": len(roll), "statistic": diff(roll)}}


# ---------------------------------------------------------------- the record
def tradier_rows(files: dict[str, bytes], market: str, any_rule: bool = False) -> tuple[list[dict], dict]:
    """The live sessions from START of this PC's Tradier record with plan and minutes, early closes and gaps counted. any_rule: a
    plan the cloud made while this PC was off counts too, though its expected move is from that morning."""
    out, left = [], {}
    for f in sorted(x for x in files if x.startswith("sessions/") and x.endswith(f"_{market}.json")):
        d = f[len("sessions/"):][:10]
        if d < START:
            continue
        s, m = json.loads(files[f]), files.get(f"minutes/{d}_{market}.json")
        rec = corrected(json.loads(m)) if m else None              # a contract Yahoo swapped is replaced, as in the other studies
        why = ("rebuilt plan" if rebuilt(s) else "early close" if early(d)
               else "another plan rule" if not any_rule and (s.get("plan") or {}).get("em_def") != EM_DEF
               else "no 1-minute record" if not rec or not rec.get("bars") or not rec.get("em") or not rec.get("ratio") else None)
        if why:
            left[why] = left.get(why, 0) + 1
        else:
            paste = files.get(f"pastes/{d}_{market}.txt")
            out.append({"session": d, "rec": rec, "paste": paste.decode("utf-8") if paste else None,
                        "at_plan": at_plan_ratio(rec, s["plan"]) if s["plan"].get("ratio") else None})     # first_expiry_levels v2
    return out, left


def _once(folder: Path, study: str, market: str, make: Optional[Callable[[], dict]], path: Optional[Path] = None) -> Optional[dict]:
    """The saved result, or the test run now and saved for good; None with nothing to run (make None)."""
    raw = (path or DEFS[study]).read_bytes()
    version = json.loads(raw)["version"]
    f = folder / f"{study}_v{version}_{market}.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    if make is None:
        return None
    res = {"study": study, "version": version, "market": market, "sha256": hashlib.sha256(raw).hexdigest(),
           "computed_at": datetime.now(timezone.utc).isoformat(), **make()}
    folder.mkdir(parents=True, exist_ok=True)
    atomic.write_text(f, json.dumps(res, indent=1))
    return res


class Waits(Exception):
    """A result that is due but cannot be made yet: nothing is saved, and the counts still show."""


def _with_vol(res: dict, days: dict[str, list[str]], vol: Callable[[], dict[str, float]]) -> dict:
    v = vol()
    if not v:
        raise Waits("the result waits: the VIX / VXN history did not download")
    got = {k: [v[d] for d in ds if d in v] for k, ds in days.items()}
    return dict(res, vol_median={k: statistics.median(x) if x else None for k, x in got.items()})


def run(joined: list[dict], files: dict[str, bytes], snapshots: Path, state: Path, vol: Callable[[str], dict],
        ledger: Callable[[str, str, datetime], Optional[dict]]) -> dict:
    """{market: {study: {"have", "need", "basis", "left_out", "result" or None, "from"}}}. joined: the Alpha Ledger's session files;
    files: this PC's Tradier record; vol(market): the volatility index by date; ledger(session, market, half hour): the levels
    ledger's Tradier row. A study of both markets together is the same entry under each."""
    out, folder = {}, state / "registered"

    def entry(study, m, have, need, left, basis, make, more=None, since=START):      # more: sessions still needed at best, when not need - have
        try:
            res = _once(folder, study, m, make)
        except Waits as e:
            res, basis = None, f"{basis} · {e}"
        return {"have": have, "need": need, "left_out": left, "result": res, "basis": basis, "more": max(1, need - have if more is None else more), "from": since}
    for m in ("NQ", "ES"):
        rows, left = rr_rows(joined, m)
        n = {k: sum(r[1] == k for r in rows) for k in SIDES}
        rr = rr_sample(rows)
        out[m] = {"regime_range": entry(
            "regime_range", m, min(n.values()), RR_MIN, left,
            f"{RR_MIN} sessions of each regime: {n['POSITIVE']} positive, {n['NEGATIVE']} negative so far",
            rr and (lambda: _with_vol(rr_test(rr), {k: [r[0] for r in rr if r[1] == k] for k in SIDES}, lambda: vol(m))),
            sum(max(0, RR_MIN - v) for v in n.values()))}           # a session has one regime: 20 and 20 take 40 of them
        got, left = tradier_rows(files, m)
        every = [(g["session"], hh_session(g["rec"], labels_kept(snapshots / f"{m}-TRADIER", g["session"]))) for g in got]
        hh = [x for x in every if hh_usable(x[1])]
        n = {k: sum(hh_usable(w, k) for _, w in hh) for k in SIDES}
        half = hh_sample(hh)
        out[m]["regime_half_hour"] = entry(
            "regime_half_hour", m, len(hh), HH_MIN, dict(left, **{"no usable half hour": len(every) - len(hh)} if len(hh) < len(every) else {}),
            f"{HH_MIN} sessions, {HH_SIDE} with a half hour of each regime: {n['POSITIVE']} positive, {n['NEGATIVE']} negative so far",
            half and (lambda: _with_vol(hh_test(half), {k: [d for d, w in half for x in w if x[0] == k and x[1] is not None] for k in SIDES},
                                        lambda: vol(m))))
        fe = [(g["session"], g["at_plan"], r0_levels(g["paste"])) for g in got if g["paste"] and g["at_plan"]]
        for g in got:
            if not g["at_plan"] and g["paste"]:
                left = dict(left, **{"no futures ratio in the plan": left.get("no futures ratio in the plan", 0) + 1})
        touches, first = sum(_tally(r)[1] for r in fe_real(fe)), fe_sample(fe)
        out[m]["first_expiry_levels"] = entry(
            "first_expiry_levels", m, len(fe), FE_MIN, dict(left, **{"no 9:30 paste": n} if (n := sum(not g["paste"] for g in got)) else {}),
            f"{FE_MIN} sessions and {FE_TOUCHES} touches: {touches} touch{'' if touches == 1 else 'es'} so far", first and (lambda: fe_test(first, m)))
    per, left, none, gaps = {}, {}, 0, set()
    for m in STEP:
        got, why = tradier_rows(files, m, any_rule=True)
        for g in got:
            if not g["at_plan"]:
                why["no futures ratio in the plan"] = why.get("no futures ratio in the plan", 0) + 1
                continue
            at = marketcal.rth_open_dt(date.fromisoformat(g["session"]))
            t, n = lo_session(g["at_plan"], lambda k: ledger(g["session"], m, at + timedelta(minutes=k)))
            per.setdefault(g["session"], {})[m], none = {"touches": t, "em": g["at_plan"]["em"]}, none + n
            gaps |= {g["session"]} if n else set()
        for k, n in why.items():
            left[k] = left.get(k, 0) + n
    take = lo_days(per)

    def once():
        late = [d for d in gaps if d <= take[-1][0] and date.fromisoformat(max(per)) - date.fromisoformat(d) < LO_LATE]
        if late:
            raise Waits(f"the result waits: {max(late)} has half hours without a calculation, and they may still come")
        return lo_test(take)
    n = {k: sum(q == k for _, x in take for v in x.values() for q, _ in v["touches"]) for k in ("level", "mirror")}
    both = entry("level_overshoot", "NQ+ES", len(take), LO_MIN, dict(left, **{"half hours without a calculation": none} if none else {}),
                 f"NQ and ES together, {LO_MIN} sessions with a touch: {n['level']} touch{'' if n['level'] == 1 else 'es'} of a level so far, {n['mirror']} of the price as far off on the other side",
                 once if len(take) >= LO_MIN else None)
    try:
        x = T.state_of(state)
        said = f"NQ and ES together, {x['need']} first visits of price to a heavy line, each turned or gone through: {x['have']} so far on {x['days']} days"
    except Exception as e:                           # noqa: BLE001 - a damaged day of this trial must not hide the other studies
        log.exception("the closed days of the heavy lines' trial cannot be read")
        x = {"have": 0, "need": T.NEED, "left_out": {}, "more": T.NEED, "from": T.START.isoformat()}
        said = f"not counted now: a closed day of the trial cannot be read ({type(e).__name__})"
    trial = entry("heavy_lines", "NQ+ES", x["have"], x["need"], x["left_out"], said,
                  (lambda: T.test(T.sample(T.closed(state))[0])) if x["have"] >= x["need"] else None, x["more"], x["from"])
    for m in out:
        out[m].update(level_overshoot=both, heavy_lines=trial)
    return out


def says(study: str, r: dict) -> str:
    """The result in a line, for the page."""
    if study == "heavy_lines":
        return T.says(r)
    v = "passed" if r["pass"] else "no edge found"
    if study == "regime_range":
        a, b = r["medians"]["NEGATIVE"], r["medians"]["POSITIVE"]
        return f"{v}: median range {a:.2f}x the expected move in negative gamma, {b:.2f}x in positive · p {r['p']:.4f} · {r['sessions']} sessions"
    if study == "regime_half_hour":
        lo, hi = r["range_pct_interval"]
        return (f"{v}: negative-gamma half hours range {r['range_pct']:+.0f}% ({lo:+.0f} to {hi:+.0f}) against positive ones, after the clock and "
                f"the last half hour · p {r['p']:.4f} · {r['sessions']} sessions")
    if study == "level_overshoot":
        (a, b), (lo, hi), room = (r["medians"][k] for k in ("level", "mirror")), r["interval"], {m: r["room"][m]["level"]["points"] for m in STEP}
        return (f"{v}: half the touches ran {a:.2f} of the day's expected move past a level, {b:.2f} past the price across from it "
                f"(difference {r['statistic']:+.2f}, 95% range {lo:+.2f} to {hi:+.2f}) · {r['sessions']} sessions · past a level, half / one in four / "
                f"one in ten went " + ", ".join(f"{x['median']:.0f} / {x['p75']:.0f} / {x['p90']:.0f} {m} points" for m, x in room.items() if x))
    (a, b), (c, d) = r["real"], r["plain"]
    return f"{v}: held {100 * a / b:.0f}% of {b} touches, plain strikes {100 * c / d:.0f}% of {d} · p {r['p']:.4f} · {r['sessions']} sessions"
