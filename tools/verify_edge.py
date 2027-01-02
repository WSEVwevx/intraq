"""Second count of the Alpha Ledger's Edge tests, with code of its own.

It shares with the app the raw files, the studies' definitions and the market calendar, nothing else. Counted again:
  levels      every 9:30 level of every session: at the open, passed in the gap, never reached, or reached, and then what
              price did (reject, break, stall), read from the 1-minute record (studies/level_reaction/v2.json)
  random      every random level the app drew, judged again; and its rates against the whole list a draw is taken from
              (every session with every distance), which no luck touches
  tables      sessions, touches, outcomes, rates and differences; the ranges and p-values by resamples of its own
  together    all levels against random ones (pooled_v1.json), and its clean test that runs once (pooled_v2.json)
  days        the group each session falls in (studies/splits/v1.json), the shuffled p-values, the correction for many tests
  half-hours  the same tables from the levels of each later half-hour (slots_v1.json), on this PC's levels ledger
  chains      the Tradier chain's plans against the estimate's (studies/tradier_vs_occ_v1.json)

A table the records cannot fill yet (20 touches, 20 sessions a group) is tried on made-up sessions, a random walk with a
fixed seed that both sides read as files. So its code is proven before its first real result, and none is looked at early.

Tolerances, fixed on 26 Dec 2026 before the first comparison. Every count, outcome, rate and difference: equal, to the four
decimals the page keeps. A drawn rate against the whole list: a binomial chance of 1 in 10 million or more. The end of a
range and a p-value: within 5 standard errors of the two sides' resampling, as the share of this side's resamples beyond it.
A plan's futures ratio against the ratio of the two closing prices: 0.5% (in 88 sessions it moved 0.32% in a day at most; two
futures contracts are 0.9% apart, and 14 to 18 Dec 2026 had one in the plan and the other in the bars).

Run: python tools/verify_edge.py [--base <gexsys folder>] [--made-up]      (--made-up: only the made-up sessions)"""
from __future__ import annotations

import io
import json
import math
import os
import random
import re
import subprocess
import sys
import tarfile
import tempfile
from bisect import bisect_left
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import NormalDist
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gexsys import marketcal as cal  # noqa: E402
from tools.verify_alpha import my_pick  # noqa: E402    (this side's own pick of the record a session is read from)

NY = ZoneInfo("America/New_York")
KINDS = "ZG CW PW Ab1 C1 C2 C3 P1 P2 P3".split()               # also who counts when two levels lie on one spot
IN_LEDGER = dict(zip(KINDS, "zero_gamma call_wall put_wall abs_gamma call_1 call_2 call_3 put_1 put_2 put_3".split()))
MARKETS = ("NQ", "ES")
BELL = NormalDist()
RARE = 1e-7
MINE = 20_000                                                  # this side's resamples (made-up sessions: fewer, see main)


# ---- the raw files ----------------------------------------------------------------------------------------------------
def branch(ref: str, *paths: str) -> dict[str, bytes]:
    tar = subprocess.run(["git", "archive", "--format=tar", ref, *paths], cwd=ROOT, capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        return {m.name: t.extractfile(m).read() for m in t if m.isfile()}


def folder(at: Path) -> dict[str, bytes]:
    return {f"{d}/{f.name}": f.read_bytes() for d in ("sessions", "minutes", "pastes") for f in sorted((at / d).glob("*.*"))}


def ranked(paste: str, side: str) -> list[float]:
    row = re.search(r"(?:^|;)R=([^;]*)", paste.strip())
    return [float(x) for x in re.findall(rf"(?:^|,){side}([\d.]+)", row.group(1))[:3]] if row else []


class Day:
    """One session of one market in futures points: where it opened, the size of its expected move, its minutes, its levels."""

    def __init__(self, day, market, start, em, prior, bars, levels, tick=0.25, **more):
        self.day, self.market, self.start, self.em, self.prior, self.levels = day, market, start, em, prior, levels
        self.near = max(2 * tick, 0.05 * em)                   # as close as a level has to be to count as reached
        # a level below is a level above in the mirror, so that one rule judges both
        self.path = {1: [(m, h, lo, c) for m, h, lo, c in bars], -1: [(m, -lo, -h, -c) for m, h, lo, c in bars]}
        self.top = {}
        for way, path in self.path.items():
            best, tops = -math.inf, []
            for b in path:
                best = max(best, b[1])
                tops.append(best)
            self.top[way] = tops
        self.reached = None                                    # a later half-hour: (lowest, highest, price at 9:30) before it
        for k, v in more.items():
            setattr(self, k, v)

    def judge(self, price: float) -> tuple:
        """(category, side, minute reached, outcome, minutes it took)."""
        between = lambda a, b: min(a, b) < price < max(a, b)
        if abs(price - self.start) <= self.near:
            return ("at_open", None, None, None, None)
        if self.prior is None:
            return ("no_prior_close", None, None, None, None)
        if self.reached is None:
            if between(self.prior, self.start):
                return ("gap_through", None, None, None, None)
        else:
            low, high, first = self.reached
            if low - self.near <= price <= high + self.near or between(self.prior, first):
                return ("reached_before", None, None, None, None)
        way = 1 if price > self.start else -1
        side, level, path = "above" if way > 0 else "below", way * price, self.path[way]
        i = bisect_left(self.top[way], level - self.near)
        if i == len(path):
            return ("untouched", side, None, None, None)
        at = path[i][0]
        for n, (m, _, low, close) in enumerate(path[i:]):
            if m > at + 60:
                break
            if close > level + self.near:                      # beyond it at the close of a minute, even if price also came back
                return ("touch", side, at, "break", m - at)
            if n and low <= level - 4 * self.near:
                return ("touch", side, at, "reject", m - at)
        return ("touch", side, at, "stall", None)

    def on_a_level(self, price: float) -> bool:
        return any(abs(price - x) <= self.near for x in self.levels.values())

    def rows(self) -> list[tuple]:
        """(kind, dependent, verdict) of its levels; one that lies on an earlier one is not counted again."""
        out, before = [], []
        for k in KINDS:
            if k in self.levels:
                x = self.levels[k]
                out.append((k, any(abs(x - y) <= self.near for y in before), self.judge(x)))
                before.append(x)
        return out


def days_of(records: dict[str, dict[str, bytes]], shift: dict | None = None, at_plan: bool = False) -> list[Day]:
    """The graded sessions with a 1-minute record and an expected move. at_plan: read at the futures ratio frozen with the plan
    (a plan without one keeps the record's), the futures' first trade as the open."""
    raw: dict = {}
    for rec, files in records.items():
        for name, b in files.items():
            if name.startswith("sessions/"):
                s = json.loads(b)
                raw.setdefault((s["session"], s["market"]), {})[rec] = s
    picks = {k: rec for k, (rec, _) in my_pick(raw).items() if rec and raw[k][rec]["status"] == "graded"}
    out = []
    for (day, m), rec in sorted(picks.items()):
        s, name, files = raw[(day, m)][rec], f"{day}_{m}", records[rec]
        if f"minutes/{name}.json" not in files or not s["plan"].get("em"):
            continue
        p, saved = s["plan"], json.loads(files[f"minutes/{name}.json"])
        k, bars, swap = saved["ratio"], saved["bars"], ROOT / "trackrecord" / "corrected_minutes" / f"{name}.json"
        if swap.exists():                                      # saved on another contract than the chart's: read in its place
            new = json.loads(swap.read_text(encoding="utf-8"))["bars"]
            k, bars = round(new[0][1] / saved["index_open"], 6), [[b[0], b[2], b[3], b[4]] for b in new]
        start = saved["index_open"] * k
        if at_plan and p.get("ratio"):
            k, start = p["ratio"], math.floor(start * 4 + 0.5) / 4
        d = date.fromisoformat(day)
        eve = (cal.previous_trading_day(d).isoformat(), m)
        levels = {"ZG": p.get("zg"), "CW": p.get("cw"), "PW": p.get("pw"), "Ab1": p.get("ag")}
        if f"pastes/{name}.txt" in files:
            text = files[f"pastes/{name}.txt"].decode()
            levels.update({f"{side}{i}": x for side in "CP" for i, x in enumerate(ranked(text, side), 1)})
        out.append(Day(day, m, start, p["em"] * k, raw[eve][picks[eve]]["outcome"]["close"] * k if eve in picks else None,
                       bars, {t: x * k + (shift or {}).get(m, 0.0) for t, x in levels.items() if x is not None},
                       regime=p.get("regime"), roll=cal.roll_week(d), plan=p, record=rec, ratio=k, raw_bars=bars, closed=s["outcome"]["close"]))
    return out


# ---- the statistics -----------------------------------------------------------------------------------------------------
def binomial_tails(k: int, n: int, p: float) -> float:
    """The smaller of the chances of k or fewer and of k or more, of n."""
    if p <= 0 or p >= 1:
        return 1.0 if k == round(n * p) else 0.0
    one = [math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * math.log(p) + (n - i) * math.log(1 - p)) for i in range(n + 1)]
    return min(sum(one[:k + 1]), sum(one[k:]))


def student(q: float, df: int) -> float:
    """The q quantile of Student's t: its density added up (Simpson), the point found by halving."""
    c = math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi)
    f = lambda x: c * (1 + x * x / df) ** (-(df + 1) / 2)

    def below(t, n=400):
        h = t / n
        return 0.5 + h / 3 * (f(0) + f(t) + sum((4 if i % 2 else 2) * f(i * h) for i in range(1, n)))
    lo, hi = 0.0, 60.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if below(mid) < q else (lo, mid)
    return (lo + hi) / 2


def gap(rows: list[tuple]) -> float | None:
    """The real reject rate minus the random one over these sessions' (rejects, touches, random rejects, random touches)."""
    a, n, b, k = (sum(r[i] for r in rows) for i in range(4))
    return a / n - b / k if n and k else None


def again(rows: list, value, reps: int, seed: int) -> list[float]:
    """`value` on resamples of whole rows, in order of size."""
    rng, n = random.Random(seed), len(rows)
    got = (value([rows[int(rng.random() * n)] for _ in range(n)]) for _ in range(reps))
    return sorted(x for x in got if x is not None)


def end_fits(x: float, draws: list[float], q: float, reps: int, slack: float = 5.0, grain: float = 5e-5) -> bool:
    """Whether x can be the q quantile of what `draws` are resamples of (the other side made its own `reps`)."""
    room = slack * math.sqrt(q * (1 - q) * (1 / reps + 1 / len(draws)))
    return bisect_left(draws, x - grain) / len(draws) <= q + room and bisect_left(draws, x + grain) / len(draws) >= q - room


def p_fits(p: float, draws: list[float], reps: int) -> bool:
    low, high = sum(x <= 1e-12 for x in draws) / len(draws), sum(x >= -1e-12 for x in draws) / len(draws)
    t = min(low, high)
    return abs(p - min(1.0, 2 * t)) <= 2 * (5 * math.sqrt(max(t * (1 - t), 1 / reps) * (1 / reps + 1 / len(draws))) + 1 / reps)


def benjamini_hochberg(ps: dict, q: float = 0.10) -> set:
    """Every test whose p-value is no larger than some p-value that stays under its own line (rank x q / tests)."""
    under = [p for p in ps.values() if p <= sum(x <= p for x in ps.values()) * q / len(ps)]
    return {k for k, p in ps.items() if under and p <= max(under)}


# ---- one table row ------------------------------------------------------------------------------------------------------
class Row:
    """What one kind of level did: real = [(day, dependent, verdict)], drawn = [(day, verdict)]."""

    def __init__(self, real: list, drawn: list):
        hits = [(d, v) for d, dep, v in real if v[0] == "touch" and not dep]
        self.days, self.levels, self.touches = {d for d, _, _ in real}, len(real), len(hits)
        self.outcomes = {o: sum(v[3] == o for _, v in hits) for o in ("reject", "break", "stall")}
        self.categories, self.dependent = Counter(v[0] for _, _, v in real), sum(dep for _, dep, _ in real)
        rand = [(d, v) for d, v in drawn if v[0] == "touch"]
        self.random_touches = len(rand)
        per = {d: [0, 0, 0, 0] for d in sorted(self.days)}
        for d, v in hits:
            per[d][0], per[d][1] = per[d][0] + (v[3] == "reject"), per[d][1] + 1
        for d, v in rand:
            if d in per:
                per[d][2], per[d][3] = per[d][2] + (v[3] == "reject"), per[d][3] + 1
        self.per = [tuple(x) for x in per.values()]

    def against(self, app: dict, reps: int, seed: int, mine: int, ranges: bool = True) -> list[str]:
        """What differs from the app's row."""
        want = {"sessions": len(self.days), "levels": self.levels, "touches": self.touches, "outcomes": self.outcomes,
                "dependent": self.dependent, "baseline_touches": self.random_touches}
        bad = [f"{k} {v}, app {app[k]}" for k, v in want.items() if k in app and app[k] != v]
        bad += [f"{k} {self.categories.get(k, 0)}, app {v}" for k, v in (app.get("categories") or {}).items() if self.categories.get(k, 0) != v]
        if bool(app.get("small")) != (self.touches < 20):
            bad.append(f"{self.touches} touches, app says small: {app.get('small')}")
        if self.touches < 20 or app.get("small"):
            return bad
        g, k = gap(self.per), sum(r[3] for r in self.per)
        for name, v in (("reject", self.outcomes["reject"] / self.touches), ("baseline", sum(r[2] for r in self.per) / k if k else None), ("difference", g)):
            if (v is None) != (app.get(name) is None) or v is not None and abs(v - app[name]) > 5.1e-5:
                bad.append(f"{name} {v}, app {app.get(name)}")
        if bad or not ranges or not app.get("interval"):
            return bad
        draws, n = again(self.per, gap, mine, seed), len(self.per)
        z = math.sqrt(n / (n - 1)) * student(0.975, n - 1)
        lean = BELL.inv_cdf(min(max((bisect_left(draws, g - 1e-12) + bisect_left(draws, g + 1e-12)) / 2 / len(draws), 1e-6), 1 - 1e-6))
        if app["interval_method"] == "BCa":
            one_out = [x for x in (gap(self.per[:i] + self.per[i + 1:]) for i in range(n)) if x is not None]
            mid = sum(one_out) / len(one_out)
            a = sum((mid - x) ** 3 for x in one_out) / (6 * sum((mid - x) ** 2 for x in one_out) ** 1.5)
            ends, slack = [BELL.cdf(lean + (lean + s * z) / (1 - a * (lean + s * z))) for s in (-1, 1)], 10.0
        else:
            ends, slack = [BELL.cdf(-z), BELL.cdf(z)], 5.0
        if (abs(lean) > 0.25) != (app["interval_method"] == "BCa") and not 0.15 < abs(lean) < 0.35:
            bad.append(f"range by {app['interval_method']}, though the resamples lean by {lean:.2f}")
        bad += [f"range end {x}: not where {q:.3f} of the resamples lie below" for x, q in zip(app["interval"], ends) if not end_fits(x, draws, q, reps, slack)]
        if not p_fits(app["p_value"], draws, reps):
            bad.append(f"p-value {app['p_value']}: not what the resamples say")
        mean = sum(draws) / len(draws)
        need = n * (BELL.inv_cdf(0.975) + BELL.inv_cdf(0.8)) ** 2 * sum((x - mean) ** 2 for x in draws) / (len(draws) - 1) / g ** 2 if g else None
        if need and abs(app["sessions_needed_80pct"] / need - 1) > 5 * math.sqrt(2 / reps + 2 / len(draws)) + 1 / need:
            bad.append(f"sessions needed {need:.0f}, app {app['sessions_needed_80pct']}")
        return bad


# ---- real levels, random ones and their tables ----------------------------------------------------------------------------
told = lambda n: f"{n['levels']} levels and {n['random']} random ones judged again, {n['rows']} table rows, {n['full']} of them with 20 touches"
TIMES = (("09:30-10:30", 60), ("10:30-15:00", 330), ("15:00-close", 999))
clock = lambda minute: next(name for name, end in TIMES if minute < end)


def levels_against(days: list[Day], app_real: list[dict], app_drawn: list[dict], bad: list[str], say: str, n: Counter) -> tuple[dict, dict]:
    """Every level and every random level judged again. Back come {(market, kind): [(day, dependent, verdict)]} and
    {(market, kind): [(day, verdict)]} for the app's draws, both with this side's verdicts."""
    real: dict = {}
    mine = {}
    for d in days:
        for kind, dep, v in d.rows():
            real.setdefault((d.market, kind), []).append((d.day, dep, v))
            mine[(d.day, d.market, kind)] = (dep, v)
    said = lambda r: (r["cat"], r.get("side"), r.get("minute"), r.get("outcome"), r.get("minutes_to_resolution"))
    theirs = {(r["session"], r["market"], r["type"]): (bool(r.get("dependent")), said(r)) for r in app_real}
    bad += [f"{say} {k}: {mine.get(k)}, app {theirs.get(k)}" for k in sorted(set(mine) | set(theirs)) if mine.get(k) != theirs.get(k)]
    drawn: dict = {}
    for r in app_drawn:
        drawn.setdefault((r["market"], r["type"]), []).append(r)
    seen = 0
    for key in real:
        ds = [d for d in days if d.market == key[0] and key[1] in d.levels]
        far = [(d.levels[key[1]] - d.start) / d.em for d in ds]
        whole = {}                                             # {(day, price): [verdict, how many of the pairs give it]}
        for d in ds:
            for x in far:
                price = d.start + x * d.em
                if not d.on_a_level(price):
                    whole.setdefault((d.day, round(price, 4)), [d.judge(price), 0])[1] += 1
        got = []
        for r in drawn.get(key, []):
            w = whole.get((r["session"], r["level"]))
            if w is None or w[0] != said(r):
                bad.append(f"{say} random {key} {r['session']} {r['level']}: {w and w[0]}, app {said(r)}")
                break
            got.append((r["session"], w[0]))
        seen += len(got)
        drawn[key] = got
        pairs, touched = sum(c for _, c in whole.values()), sum(c for v, c in whole.values() if v[0] == "touch")
        turned, hits = sum(c for v, c in whole.values() if v[3] == "reject"), [v for _, v in got if v[0] == "touch"]
        if bool(whole) != bool(got) or got and min(binomial_tails(len(hits), len(got), touched / pairs),
                                                   binomial_tails(sum(v[3] == "reject" for v in hits), len(hits), turned / touched) if hits and touched else 1.0) < RARE:
            bad.append(f"{say} random {key}: {len(hits)} of {len(got)} reached, in the whole list {touched} of {pairs} ({turned} turned back)")
    n.update({"levels": len(mine), "random": seen})
    return real, drawn


def tables_against(real: dict, drawn: dict, table: list[dict], days: list[Day], bad: list[str], say: str, n: Counter, reps: int, mine: int) -> None:
    info = {(d.day, d.market): d for d in days}
    if {(t["market"], t["type"]) for t in table} != set(real):
        bad.append(f"{say}: rows {sorted(real)}, app {[(t['market'], t['type']) for t in table]}")
    for t in table:
        key = (t["market"], t["type"])
        R, B = real.get(key, []), drawn.get(key, [])
        day = lambda x: info[(x[0], key[0])]
        parts = {"all": (R, B, t["all"], True)}
        if "no_roll_weeks" in t:
            parts["no roll weeks"] = ([x for x in R if not day(x).roll], [x for x in B if not day(x).roll], t["no_roll_weeks"], False)
        for g, c in t.get("by_regime", {}).items():
            parts[g] = ([x for x in R if day(x).regime == g], [x for x in B if day(x).regime == g], c, False)
        for g, c in t.get("by_time", {}).items():
            at = lambda v, g=g: v[0] == "touch" and clock(v[2]) == g
            parts[g] = ([x for x in R if at(x[2])], [x for x in B if at(x[1])], c, False)
        for i, (name, (r, b, app, ranges)) in enumerate(parts.items()):
            bad += [f"{say} {key} {name}: {x}" for x in Row(r, b).against(app, reps, 1000 + i, mine, ranges)]
            n.update({"rows": 1, "full": not app.get("small")})


def pooled_against(real: dict, drawn: dict, app: dict, bad: list[str], say: str, reps: int, mine: int) -> None:
    rate = {}
    for key, b in drawn.items():
        hits = [v for _, v in b if v[0] == "touch"]
        if hits:
            rate[key] = sum(v[3] == "reject" for v in hits) / len(hits)
    per: dict = {}
    for key, rows in real.items():
        for d, dep, v in rows:
            if v[0] == "touch" and not dep and key in rate:
                x = per.setdefault(d, [0, 0, 0.0])
                x[0], x[1], x[2] = x[0] + 1, x[1] + (v[3] == "reject"), x[2] + rate[key]
    n = sum(x[0] for x in per.values())
    if (app["days"], app["touches"]) != (len(per), n):
        bad.append(f"{say}: {n} touches on {len(per)} days, app {app['touches']} on {app['days']}")
    if not n:
        return
    diff = lambda rows: sum(x[1] - x[2] for x in rows) / sum(x[0] for x in rows)
    rows = [per[d] for d in sorted(per)]
    for name, v in (("reject", sum(x[1] for x in rows) / n), ("random", sum(x[2] for x in rows) / n), ("difference", diff(rows))):
        if abs(app[name] - v) > 1e-9:
            bad.append(f"{say}: {name} {v}, app {app[name]}")
    draws = again(rows, diff, mine, 7)
    bad += [f"{say}: range end {x} is not where {q} of the resamples lie below" for x, q in zip(app["interval"], (0.025, 0.975)) if not end_fits(x, draws, q, reps, grain=1e-9)]
    print(f"{say}: {n} touches on {len(rows)} days, {app['reject']:.1%} turned price back, random ones {app['random']:.1%}")


def clean_against(records: dict, files: dict, start: str, bad: list[str], say: str, mine: int) -> None:
    """The clean test of all levels together: the shortest run of days from its start that holds 400 touches, the newest day
    only once both markets are graded. Its result is made in an empty folder here; the app's saved one is not touched."""
    from gexpro import reaction_lab as L
    from gexpro import studies as T
    per: dict = {}
    for d in days_of(records, at_plan=True):
        if d.plan.get("ratio") and abs(d.raw_bars[-1][3] / d.closed / d.ratio - 1) > 0.005:
            bad.append(f"{d.day} {d.market}: the plan's ratio {d.ratio} and the saved bars are of two futures contracts")
        if d.day >= start:
            per.setdefault(d.day, []).append(d)
    if per and len(per[max(per)]) < len(MARKETS):
        del per[max(per)]
    take, n = [], 0
    for day in sorted(per):
        if n >= 400:
            break
        n, take = n + sum(v[0] == "touch" and not dep for d in per[day] for _, dep, v in d.rows()), take + per[day]
    theirs, was = L.load(files=files, at_plan=True), T.CLEAN_FROM
    with tempfile.TemporaryDirectory() as tmp:
        try:
            T.CLEAN_FROM = start
            app = T.clean_pooled(theirs, Path(tmp))
        finally:
            T.CLEAN_FROM = was
    used = sorted({d.day for d in take})
    if (app["touches"], app["days"], bool(app["result"])) != (n, len(used), n >= 400):
        bad.append(f"{say}: {n} touches on {len(used)} days, app {app['touches']} on {app['days']}, result {bool(app['result'])}")
    elif app["result"]:
        rules, theirs = L.definition()[0]["rules"], [s for s in theirs if s["session"] in used]
        real = [r for s in theirs for r in L.session_levels(s, rules)]
        pooled_against(*levels_against(take, real, L.baseline(theirs, real, rules, L.DRAWS, L.SEED), bad, say, Counter()), app["result"], bad, say, L.REPS, mine)
    else:
        print(f"{say}: {n} of 400 touches so far")


# ---- kinds of day ---------------------------------------------------------------------------------------------------------
def third(v: float, past: list[float]) -> str:
    xs = sorted(past)

    def cut(q):
        at = q * (len(xs) - 1)
        i = int(at)
        return xs[i] + (at - i) * (xs[min(i + 1, len(xs) - 1)] - xs[i])
    return "low" if v <= cut(1 / 3) else "mid" if v <= cut(2 / 3) else "high"


def groups_of(d: Day, closes: dict, cals: dict, shares: dict) -> dict[str, str | None]:
    """The group of every split, from what was known before 9:30 (None: not known)."""
    day, p, out = date.fromisoformat(d.day), d.plan, {}
    out["regime"] = d.regime if d.regime in ("POSITIVE", "NEGATIVE") else None
    out["zg_distance"] = None if p.get("zg") is None or p.get("ref") is None else "near" if abs(p["ref"] - p["zg"]) < p["em"] / 2 else "far"
    eve, vol = cal.previous_trading_day(day).isoformat(), closes.get(d.market, {})
    past = [vol[k] for k in sorted(vol) if k <= eve][-252:]
    out["vol_tercile"] = third(vol[eve], past) if eve in vol and len(past) == 252 else None
    c = cals.get(d.day)
    when = [(datetime.fromisoformat(e["time"]).astimezone(NY).date(), e) for e in (c or {}).get("events", []) if e.get("time")]
    first = day - timedelta(days=day.isoweekday() % 7)                                    # the Sunday of its week
    covers = any(first <= t < first + timedelta(days=7) for t, _ in when)
    out["event_day"] = None if not covers else "event" if any(t == day and e.get("country") == "USD" and e.get("impact") == "High" for t, e in when) else "no_event"
    out["weekday"] = day.strftime("%a")
    friday = next(x for x in (date(day.year, day.month, n) for n in range(15, 22)) if x.weekday() == 4)
    out["opex_week"] = "opex_week" if friday.isocalendar()[:2] == day.isocalendar()[:2] else "other"
    mine = shares.get(d.market, {})
    earlier = [mine[k] for k in sorted(mine) if k < d.day][-252:]
    out["zero_dte_tercile"] = third(mine[d.day], earlier) if d.day in mine and len(earlier) >= 60 else None
    return out


def days_against(days: list[Day], real: dict, app_drawn: list[dict], app: dict, app_label: dict, closes: dict, cals: dict, shares: dict, bad: list[str], perms: int, mine: int) -> None:
    """The group of every session under every split (app_label: the app's), then each split's sizes, differences and p-value."""
    per: dict = {}
    for (m, _), rows in real.items():
        for d, dep, v in rows:
            if v[0] == "touch" and not dep:
                x = per.setdefault((d, m), [0, 0, 0, 0])
                x[0], x[1] = x[0] + (v[3] == "reject"), x[1] + 1
    for r in app_drawn:                                        # judged again above
        if r["cat"] == "touch":
            x = per.setdefault((r["session"], r["market"]), [0, 0, 0, 0])
            x[2], x[3] = x[2] + (r["outcome"] == "reject"), x[3] + 1
    label = {(d.day, d.market): groups_of(d, closes, cals, shares) for d in days}
    bad += [f"days {split}, {k}: {g}, app {app_label[k][split]}" for k, v in sorted(label.items()) for split, g in v.items() if app_label[k][split] != g]

    def spread(parts):
        g = [gap(x) for x in parts]
        if None in g:
            return None
        n = [len(x) for x in parts]
        mid = sum(a * b for a, b in zip(n, g)) / sum(n)
        return sum(a * (b - mid) ** 2 for a, b in zip(n, g))
    ps, tested = {}, 0
    for t in app["tests"]:
        parts = {g: [per.get(k, [0, 0, 0, 0]) for k, v in sorted(label.items()) if k[1] == t["market"] and v[t["split"]] == g] for g in t["groups"]}
        name, have = f"days {t['split']} {t['market']}", {g: len(x) for g, x in parts.items()}
        if have != {g: v["sessions"] for g, v in t["groups"].items()}:
            bad.append(f"{name}: {have}, app {t['groups']}")
        lost = sum(k[1] == t["market"] and v[t["split"]] is None for k, v in label.items())
        if lost != sum(t["unavailable"].values()):
            bad.append(f"{name}: {lost} sessions without a group, app {t['unavailable']}")
        if (min(have.values()) >= 20) != (t["status"] in ("tested", "unavailable")):
            bad.append(f"{name}: smallest group {min(have.values())}, app {t['status']}")
            continue
        if min(have.values()) < 20:
            continue
        rng, silent = random.Random(tested), spread(list(parts.values())) is None         # silent: a group without one touch
        if silent:
            if t["status"] == "tested":
                bad.append(f"{name}: a group has no touch, app tested it")
            continue
        for g, x in parts.items() if t["status"] == "tested" else ():
            if abs(gap(x) - t["groups"][g]["difference"]) > 5.1e-5:
                bad.append(f"{name} {g}: difference {gap(x)}, app {t['groups'][g]['difference']}")
        seen, pool, more, used = spread(list(parts.values())), [x for v in parts.values() for x in v], 0, 0
        for _ in range(mine):
            rng.shuffle(pool)
            i, cut = 0, []
            for n in have.values():
                cut.append(pool[i:i + n])
                i += n
            s = spread(cut)
            if s is not None:
                used, more = used + 1, more + (s >= seen - 1e-12)
        if abs(used / mine - 0.9) > 5 * math.sqrt(0.09 * (1 / mine + 1 / perms)) and (used >= 0.9 * mine) != (t["status"] == "tested"):
            bad.append(f"{name}: {used} of {mine} shuffles leave every group a touch, app {t['status']}")
        if t["status"] != "tested":
            continue
        tested, ps[t["id"]] = tested + 1, t["p_value"]
        p = (1 + more) / (1 + used)
        if abs(p - t["p_value"]) > 5 * math.sqrt(max(p * (1 - p), 1 / perms) * (1 / perms + 1 / used)) + 1e-4:
            bad.append(f"{name}: p-value {p:.4f}, app {t['p_value']}")
    keep = benjamini_hochberg(ps) if ps else set()
    if keep != set(app["survivors"]) or any(bool(t.get("survives")) != (t["id"] in keep) for t in app["tests"]):
        bad.append(f"days: after the correction for many tests {sorted(keep)}, app {app['survivors']}")
    print(f"days: {len(app['tests'])} ways to group them, {tested} with 20 sessions a group")


# ---- later half-hours -------------------------------------------------------------------------------------------------------
def at_half_hour(d: Day, minute: int, ledger: dict) -> Day | None:
    """The session as it stood `minute` minutes after the open: the ledger's levels of that half-hour, the price of the
    newest minute before it (at most 5 minutes old), and what had been reached by then. None when a part is missing."""
    slot = cal.rth_open_dt(date.fromisoformat(d.day)) + timedelta(minutes=minute)
    row = ledger.get((d.market, slot.timestamp()))
    c = (row or {}).get("calc") or {}
    move = (c.get("em") or {}).get("daily_points")
    before, after = [b for b in d.raw_bars if b[0] < minute], [b for b in d.raw_bars if b[0] >= minute]
    if not c or not move or not before or not after or minute - before[-1][0] > 5:
        return None
    named = {x["name"]: x["index"] for x in reversed(c.get("levels") or []) if (x.get("index") or 0) > 0}
    return Day(d.day, d.market, before[-1][3], move * d.ratio, d.prior, after, {k: named[n] * d.ratio for k, n in IN_LEDGER.items() if n in named},
               roll=d.roll, regime=d.regime, rebuilt=bool(row.get("rebuilt") or c.get("rebuilt")),
               reached=(min(b[2] for b in before), max(b[1] for b in before), d.start))


def slots_against(days: list[Day], base: Path, theirs: list[dict], bad: list[str]) -> None:
    """The half-hour tables. The app keeps their levels to itself, so its rows and draws are made again by its own code."""
    from gexpro import reaction_lab as L
    from gexpro import slot_study as SL
    ledger, n = {}, Counter()
    for m in MARKETS:
        for f in (base / "ledger" / f"{m}-TRADIER").glob("*.jsonl"):
            for line in f.read_text(encoding="utf-8").splitlines():
                try:
                    r = json.loads(line)
                    ledger[(m, datetime.fromisoformat(r["slot"]).timestamp())] = r        # the last row of a half-hour holds
                except (ValueError, KeyError, TypeError):
                    continue
    rows, rules = SL.rows_reader(base / "ledger"), L.definition()[0]["rules"]
    app, length = SL.run(theirs, rows), lambda day: (cal.rth_close_dt(day) - cal.rth_open_dt(day)).seconds // 60
    for s in app["slots"]:
        minute = (int(s["slot"][:2]) * 60 + int(s["slot"][3:])) - 570
        ins = [x for x in (at_half_hour(d, minute, ledger) for d in days if minute + 60 <= length(date.fromisoformat(d.day))) if x]
        have = {m: {"sessions": len(z), "rebuilt": sum(x.rebuilt for x in z), "roll_week": sum(x.roll for x in z)} for m in sorted({x.market for x in ins}) for z in [[x for x in ins if x.market == m]]}
        if have != s["by_market"]:
            bad.append(f"half-hour {s['slot']}: {have}, app {s['by_market']}")
        them = [x for t in theirs for day in [date.fromisoformat(t["session"])] if minute + 60 <= length(day)
                for x in [SL.slot_input(t, rows(t["session"], t["market"], cal.rth_open_dt(day) + timedelta(minutes=minute)), minute)[0]] if x]
        a_real = [r for x in them for r in L.session_levels(x, rules, classify_fn=SL.classify_slot)]
        a_drawn = L.baseline(them, a_real, rules, L.DRAWS, L.SEED, classify_fn=SL.classify_slot)
        real, drawn = levels_against(ins, a_real, a_drawn, bad, f"half-hour {s['slot']}", n)
        tables_against(real, drawn, s["table"], ins, bad, f"half-hour {s['slot']}", n, L.REPS, MINE)
    print(f"half-hours: {len(app['slots'])}, " + told(n))


# ---- Tradier's chain against the estimate --------------------------------------------------------------------------------------
def chains_against(base: Path, app: dict, bad: list[str], mine: int = MINE) -> None:
    defn = json.loads((ROOT / "studies" / "tradier_vs_occ_v1.json").read_text(encoding="utf-8"))

    def graded(at):
        got = [json.loads(f.read_text(encoding="utf-8")) for f in (at / "sessions").glob("*.json")]
        return {(s["session"], s["market"]): s for s in got if s["status"] == "graded"}

    def tell(s):
        """[(inside the range?)], [(wall held?)], [(call right?)] from the plan and the session's prices."""
        p, o = s["plan"], s["outcome"]
        walls = [o["close"] <= p["cw"]] if p.get("cw") and p["cw"] > p["ref"] and o["high"] >= p["cw"] - 0.05 * p["em"] else []
        walls += [o["close"] >= p["pw"]] if p.get("pw") and p["pw"] < p["ref"] and o["low"] <= p["pw"] + 0.05 * p["em"] else []
        call = [(o["close"] > p["ref"]) == (p["bias"] == "Bullish")] if p.get("bias") in ("Bullish", "Bearish") and o["close"] != p["ref"] else []
        return [abs(o["close"] - (p.get("em_anchor") or p["ref"])) <= p["em"]], walls, call      # the range lies around the last close since 27 Dec 2026
    ours, est = graded(base / "trackrecord-tradier"), graded(base / "trackrecord-occ-public")
    both = sorted(set(ours) & set(est))
    days: dict = {}
    for k in both:
        days.setdefault(k[0], []).append((tell(ours[k]), tell(est[k])))
    if (app["n"], app.get("days", 0)) != (len(both), len(days)):
        bad.append(f"chains: {len(both)} pairs on {len(days)} days, app {app['n']} on {app.get('days')}")
        return
    if not both:
        return
    names, share = ("em_calibration", "walls_held", "bias_right"), lambda xs: sum(xs) / len(xs) if xs else None

    def differs(i, rows):
        a, b = (share([x for pair in rows for x in pair[side][i]]) for side in (0, 1))
        return None if a is None or b is None else abs(a - defn["fair_coverage"]) - abs(b - defn["fair_coverage"]) if i == 0 else a - b
    for i, name in enumerate(names):
        flat, got = [p for d in days.values() for p in d], app["measures"][name]
        v = differs(i, flat)
        if (v is None) != (got["diff"] is None) or v is not None and abs(v - got["diff"]) > 1e-9:
            bad.append(f"chains {name}: {v}, app {got['diff']}")
        elif got.get("ci"):
            draws = again(list(days.values()), lambda picked, i=i: differs(i, [p for d in picked for p in d]), mine, 11 + i)
            if not all(end_fits(x, draws, q, got["draws"], grain=1e-9) for x, q in zip(got["ci"], (0.025, 0.975))) or not p_fits(got["p"], draws, got["draws"]):
                bad.append(f"chains {name}: range {got['ci']} and p-value {got['p']} do not fit the resamples")
    few = len(both) < defn["test"]["min_pairs"]
    if few != (app["status"] == "few"):
        bad.append(f"chains: {len(both)} pairs, app {app['status']}")
    print(f"chains: {len(both)} pairs on {len(days)} days, {len(names)} measures" + (", too few to test" if few else ""))


# ---- made-up sessions -----------------------------------------------------------------------------------------------------------
def made_up(days: int, seed: int) -> tuple[dict, dict, dict, dict]:
    """(records, VIX/VXN closes, calendars, 0DTE shares) of a market that is a random walk, in the files' own shapes."""
    rng, files, day, last = random.Random(seed), {}, date(2025, 1, 1), {"NQ": 21000.0, "ES": 5900.0}
    closes, cals, shares = {m: {} for m in MARKETS}, {}, {m: {} for m in MARKETS}
    d = date(2023, 12, 1)
    while d < date(2026, 6, 1):
        if cal.is_trading_day(d):
            for m in MARKETS:
                closes[m][d.isoformat()] = round(rng.uniform(12, 30), 2)
        d += timedelta(days=1)
    made = 0
    while made < days:
        day += timedelta(days=1)
        if not cal.is_trading_day(day) or (cal.rth_close_dt(day) - cal.rth_open_dt(day)).seconds != 390 * 60:
            continue
        made, iso = made + 1, day.isoformat()
        event = {"title": "CPI m/m", "country": "USD", "impact": "High" if rng.random() < 0.4 else "Low", "time": f"{iso}T13:30:00+00:00"}
        cals[iso] = {"events": [event]}
        for m in MARKETS:
            em, k = last[m] * 0.009, 1.0 + rng.uniform(0.001, 0.01)
            ref, x = last[m], last[m] + rng.gauss(0, 0.4) * em
            first, bars = x, []
            for minute in range(390):
                steps = [x := x + rng.gauss(0, em / math.sqrt(390 * 4)) for _ in range(4)]
                if rng.random() < 0.004:                        # a wild minute: far out and back again before it closes
                    steps[1:1] = [x + 0.4 * em, x - 0.4 * em]
                bars.append([minute, *(round(v * k * 4) / 4 for v in (max(steps), min(steps), steps[-1]))])
            at = lambda lo, hi: round((first + rng.uniform(lo, hi) * em) / 5) * 5.0
            plan = {"ref": ref, "em": em, "cw": at(0.05, 0.9), "pw": at(-0.9, -0.05), "zg": at(-0.8, 0.8) if rng.random() < 0.95 else None,
                    "regime": rng.choice(["POSITIVE", "NEGATIVE", "NEGATIVE", "INDETERMINATE"]), "frozen_at": f"{iso}T09:28:00-05:00"}
            plan.update(ag=rng.choice([plan["cw"], plan["pw"], at(-0.5, 0.5)]), ratio=round(k * (1 + rng.uniform(-0.002, 0.002)), 6))
            name, shares[m][iso] = f"{iso}_{m}", rng.random()
            files[f"sessions/{name}.json"] = json.dumps({"session": iso, "market": m, "status": "graded", "plan": plan, "outcome": {"close": x}}).encode()
            files[f"minutes/{name}.json"] = json.dumps({"session": iso, "market": m, "index_open": first, "ratio": k, "em": em, "close_min": 390, "bars": bars}).encode()
            if made > days // 4:
                ups, downs = [plan["cw"], at(0.1, 1), at(0.1, 1)], [at(-1, -0.1), plan["pw"], at(-1, -0.1), at(-1, -0.1)]
                files[f"pastes/{name}.txt"] = ("GEX1;R=" + ",".join([f"C{v:.2f}:9.1" for v in ups] + [f"P{v:.2f}:4.0" for v in downs]) + ";x0=0DTE").encode()
            last[m] = x
    return {"cboe": files}, closes, cals, shares


# ---- both sides -------------------------------------------------------------------------------------------------------------------
def compare(records: dict, files: dict, closes: dict, cals: dict, shares: dict, reps: int | None, perms: int, mine: int, say: str,
            clean_from: str | None = None) -> tuple[list[str], list[Day], list[dict]]:
    """Everything but the half-hours and the chains, on one set of records (files: the same ones as the app joins them)."""
    from gexpro import reaction_lab as L
    from gexpro import splits as S
    from gexpro import studies as T
    bad: list[str] = []
    n, theirs, rules = Counter(), L.load(files=files), L.definition()[0]["rules"]
    days = days_of(records)
    if [(d.day, d.market) for d in sorted(days, key=lambda d: (d.day, d.market))] != sorted((s["session"], s["market"]) for s in theirs):
        return [f"{say}: {len(days)} sessions, app {len(theirs)}, or not the same ones"], days, theirs
    lab = L.run(theirs, reps=reps)
    drawn_by_app = L.baseline(theirs, lab["levels"], rules, L.DRAWS, L.SEED)
    real, drawn = levels_against(days, lab["levels"], drawn_by_app, bad, say, n)
    tables_against(real, drawn, lab["table"], days, bad, say, n, reps or L.REPS, mine)
    pooled_against(real, drawn, lab["pooled"], bad, "together", reps or L.REPS, mine)
    clean_against(records, files, clean_from or T.CLEAN_FROM, bad, "together, the clean test", mine)
    dte = {m: S.dte_labels(v) for m, v in shares.items()}
    label = {(s["session"], s["market"]): {k: v[0] for k, v in S.labels(s, closes[s["market"]], cals.get(s["session"]), dte[s["market"]]).items()} for s in theirs}
    days_against(days, real, drawn_by_app, S.run(theirs, S.counts(lab["levels"], drawn_by_app), closes, cals, dte, perms), label, closes, cals, shares, bad, perms, min(mine, perms))
    for by in (T.SHIFT_UP, T.SHIFT_DOWN):                      # the same levels a little higher and lower
        other = L.run(theirs, by, reps=2)
        moved, tag = days_of(records, by), f"{say}, shifted {by['NQ']:+g} and {by['ES']:+g}"
        shifted = [dict(s, levels={t: v + by[s["market"]] for t, v in s["levels"].items()}) for s in theirs]
        r2, d2 = levels_against(moved, other["levels"], L.baseline(shifted, [], rules, L.DRAWS, L.SEED), bad, tag, n)
        rows = [{**t, "all": {k: v for k, v in t["all"].items() if k != "interval"}, "by_regime": {}, "by_time": {}} for t in other["table"]]
        tables_against(r2, d2, rows, moved, bad, tag, n, 2, 2)
    print(f"{say}: {len(days)} sessions, " + told(n))
    return bad, days, theirs


def main() -> int:
    from gexsys.providers.base import guard_redirects
    from trackrecord import joined, prices
    guard_redirects()
    sys.stdout.reconfigure(errors="replace")
    made, *known = made_up(110, 20261226)
    bad, *_ = compare(made, joined.join_files(made)[0], *known, 2000, 2000, 4000, "made-up sessions", "2025-01-01")
    i = sys.argv.index("--base") + 1 if "--base" in sys.argv else 0
    base = Path(sys.argv[i]) if i else Path(os.environ.get("LOCALAPPDATA", ".")) / "gexsys"
    if "--made-up" not in sys.argv and (base / "trackrecord-tradier" / "sessions").is_dir():
        from tools.verify_alpha import app_answer
        public = branch("origin/track-record")
        records = {"cboe": {k: v for k, v in public.items() if not k.startswith("occ/")},
                   "occ": {k[4:]: v for k, v in public.items() if k.startswith("occ/")}, "tradier": folder(base / "trackrecord-tradier")}
        cals, shares = {}, {m: {} for m in MARKETS}
        for name, b in branch("origin/archive", ":(glob)days/*/calendar.json", ":(glob)days/*/??-open.json").items():
            _, day, what = name.split("/")
            x = json.loads(b)
            if what == "calendar.json":
                cals[day] = x
            elif sum(v.get("abs") or 0 for v in (x.get("by_dte_bucket") or {}).values()):
                parts = x["by_dte_bucket"]
                shares[what[:2]][day] = (parts.get("0DTE", {}).get("abs") or 0) / sum(v.get("abs") or 0 for v in parts.values())
        closes = {m: prices.vol_index(u) for m, u in (("NQ", "NDX"), ("ES", "SPX"))}      # raw: Yahoo's daily closes of VXN and VIX
        more, days, theirs = compare(records, joined.join_files(records)[0], closes, cals, shares, None, 10_000, MINE, "the record")
        bad += more
        if not more:
            tradier = {(d.day, d.market) for d in days if d.record == "tradier"}
            slots_against([d for d in days if d.record == "tradier"], base, [s for s in theirs if (s["session"], s["market"]) in tradier], bad)
            chains_against(base, app_answer(base)[0]["paired"], bad)
    else:
        print("no record on this PC: the made-up sessions only")
    for b in bad[:20]:
        print("FAIL", b[:400])
    print("ALL MATCH" if not bad else f"{len(bad)} DIFFERENCES")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
