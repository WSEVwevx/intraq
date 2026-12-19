"""Does the daily Bias call the session's direction? Study bias v1 (studies/bias/v1.json: every rule and test is there
first).

  python -m gexpro.bias_study [--out results.json]

Each graded session of the OCC estimate's public record (branch track-record, occ/sessions) is replayed from that day's
9:30 AM ET snapshot in the history archive with the very call its plan was made with, bias.compute(snapshot, open - 1
minute); a replay that differs from the plan's recorded bias stops the study. Every factor then becomes a rule whose
calls are graded on the session's direction after the open (close - open), against the rule's own calls shuffled
across the sessions (seeded) and an exact binomial test, at the Sidak level over the 16 registered tries.
tools/stress/bias_eval.py (stress test D2) grades the main record's published calls; this study grades each factor.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, Optional

from gexsys import bias, marketcal
from trackrecord.score import wilson

ROOT = Path(__file__).resolve().parent.parent
DEFINITION = ROOT / "studies" / "bias" / "v1.json"
RECORD, ARCHIVE = "origin/track-record", "origin/archive"
SEED, PERMS, BOOT = 20261219, 10_000, 10_000                  # as written in the definition (tests check the text)
TRIES = 16
ALPHA = 1 - 0.95 ** (1 / TRIES)                                # 0.003201
DAY_ALPHA = 1 - 0.95 ** (1 / 2)                                # 0.02532
MIN_CALLS, MIN_SIDE, TILT = 10, 5, 0.80
FIRST = date(2026, 11, 25)                                     # the occ+vix series' first session
LAST = date(2026, 12, 18)        # v1's sessions end here (the definition's inputs): from 21 Dec charm counts 0, so more
                                 # sessions need a v2 that reads each factor's lean (gexsys/bias.py), not its score
MARKETS = ("NQ", "ES")
RULES = ("R0_bias", "R1_magnet", "R2_charm", "R3_walls", "R4_vanna", "R5_max_pain", "R6_zero_gamma_side",
         "R7_bias_without_tilts")
TILTED = ("Charm flow", "Vanna")
FACTORS = ("Magnet strike", "Charm flow", "Walls", "Vanna", "0DTE max pain")


def definition() -> tuple[dict, str]:
    raw = DEFINITION.read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def _sign(x: Optional[float]) -> Optional[int]:
    return None if x is None or x == 0 else (1 if x > 0 else -1)


def _score(r: dict, name: str) -> Optional[float]:
    return next((f["score"] for f in r["factors"] if f["name"] == name), None)


def _walls(r: dict) -> Optional[float]:
    s = [v for v in (_score(r, "Call wall overhead"), _score(r, "Put wall below")) if v is not None]
    return sum(s) if s else None


def calls(r: dict) -> dict[str, Optional[int]]:
    """Each rule's call for one replayed bias: +1 up, -1 down, None no call (the definition's rules, in order). R6
    reads the price and zero gamma the bias itself used."""
    zg, ref = r["levels"].get("Zero gamma"), r["ref"]
    tilt = sum(_score(r, n) or 0.0 for n in TILTED)
    rest = r["score"] - tilt
    return {
        "R0_bias": {"Bullish": 1, "Bearish": -1}.get(r["bias"]),
        "R1_magnet": _sign(_score(r, "Magnet strike")),
        "R2_charm": _sign(_score(r, "Charm flow")),
        "R3_walls": _sign(_walls(r)),
        "R4_vanna": _sign(_score(r, "Vanna")),
        "R5_max_pain": _sign(_score(r, "0DTE max pain")),
        "R6_zero_gamma_side": None if zg is None or ref is None else _sign(ref - zg),
        "R7_bias_without_tilts": 1 if rest >= 0.75 else (-1 if rest <= -0.75 else None),
    }


def factor_value(r: dict, name: str) -> Optional[float]:
    return _walls(r) if name == "Walls" else _score(r, name)


def replay(record: dict, snap: Optional[dict], day: date) -> tuple[Optional[dict], str]:
    """(session row, "") or (None, why it is skipped). Raises when the replay disagrees with the record's plan."""
    open_ = marketcal.rth_open_dt(day)
    if snap is None:
        return None, "no 9:30 AM ET snapshot in the archive"
    if snap.get("status") == "UNAVAILABLE":
        return None, "the archive's 9:30 AM ET snapshot is unavailable"
    if datetime.fromisoformat(snap["asof"]) >= open_:
        return None, f"the archive's snapshot ({snap['asof']}) is not before the open"
    r = bias.compute(snap, open_ - timedelta(minutes=1))
    plan, out = record["plan"], record.get("outcome") or {}
    if r is None:
        return None, "the bias could not be computed from the snapshot"
    if r["bias"] != plan.get("bias"):
        raise ValueError(f"{record['session']} {record['market']}: replayed {r['bias']}, the record says {plan.get('bias')}")
    if not all(out.get(k) is not None for k in ("open", "high", "low", "close")):
        return None, "no graded bar"
    o, c, ref, em = out["open"], out["close"], plan["ref"], plan["em"]
    return {"session": record["session"], "market": record["market"], "roll_week": marketcal.roll_week(day),
            "early_close": day in marketcal.early_closes(day.year), "side": r["side"], "score": r["score"],
            "target": r["target"], "open": o, "high": out["high"], "low": out["low"], "close": c, "ref": ref, "em": em,
            "up": _sign(c - o), "up_ref": _sign(c - ref), "calls": calls(r),
            "factors": {n: factor_value(r, n) for n in FACTORS}}, ""


# ---------------------------------------------------------------------------- statistics
def binom_p(k: int, n: int) -> float:
    """Exact two-sided binomial p against 50%."""
    lo = sum(math.comb(n, i) for i in range(0, k + 1)) / 2 ** n
    hi = sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n
    return min(1.0, 2 * min(lo, hi))


def _hits(cs: list, ups: list) -> tuple[int, int]:
    pairs = [(c, u) for c, u in zip(cs, ups) if c is not None and u is not None]
    return sum(1 for c, u in pairs if c == u), len(pairs)


def perm_p(cs: list, ups: list, perms: int = PERMS, seed: int = SEED) -> float:
    """Two-sided: the share of shuffles of the calls across sessions whose hit rate is at least as far from the
    shuffles' mean hit rate as the real one."""
    k, n = _hits(cs, ups)
    rng, cs2, rates = random.Random(seed), list(cs), []
    for _ in range(perms):
        rng.shuffle(cs2)
        k2, n2 = _hits(cs2, ups)
        rates.append(k2 / n2 if n2 else 0.0)
    mean = sum(rates) / len(rates)
    d = abs(k / n - mean) - 1e-12
    return sum(1 for x in rates if abs(x - mean) >= d) / perms


def rule_test(rows: list[dict], rule: str, key: str = "up") -> dict:
    cs, ups = [s["calls"][rule] for s in rows], [s[key] for s in rows]
    k, n = _hits(cs, ups)
    out = {"calls": n, "hits": k, "rate": round(k / n, 4) if n else None, "ci": wilson(k, n),
           "up_calls": sum(1 for c, u in zip(cs, ups) if c == 1 and u is not None)}
    if n < MIN_CALLS:
        return dict(out, verdict=f"too few ({n})")
    pb, pp = binom_p(k, n), perm_p(cs, ups)
    out.update(p_binomial=round(pb, 5), p_permutation=round(pp, 5))
    sig = pb < ALPHA and pp < ALPHA
    out["verdict"] = "edge" if sig and k / n > 0.5 else ("reliably wrong" if sig and k / n < 0.5 else "no edge found")
    return out


def day_type(rows: list[dict]) -> dict:
    pos = [(s["high"] - s["low"]) / s["em"] for s in rows if s["side"] == "positive"]
    neg = [(s["high"] - s["low"]) / s["em"] for s in rows if s["side"] == "negative"]
    piv = [(s["high"] - s["low"]) / s["em"] for s in rows if s["side"] == "pivot"]
    mean = lambda v: round(sum(v) / len(v), 3) if v else None
    out = {"positive": {"n": len(pos), "mean_range_em": mean(pos)}, "negative": {"n": len(neg), "mean_range_em": mean(neg)},
           "pivot": {"n": len(piv), "mean_range_em": mean(piv)}}
    if len(pos) < MIN_SIDE or len(neg) < MIN_SIDE:
        return dict(out, verdict=f"too few (positive {len(pos)}, negative {len(neg)})")
    obs = sum(pos) / len(pos) - sum(neg) / len(neg)
    rng, both, hit = random.Random(SEED), pos + neg, 0
    for _ in range(PERMS):
        rng.shuffle(both)
        a, b = both[:len(pos)], both[len(pos):]
        hit += (sum(a) / len(a) - sum(b) / len(b)) <= obs + 1e-12
    p = hit / PERMS
    return dict(out, difference=round(obs, 3), p_one_sided=round(p, 5),
                verdict="positive-gamma days are calmer" if p < DAY_ALPHA else "no difference found")


def coverage(rows: list[dict]) -> dict:
    a = [abs(s["close"] - s["open"]) <= s["em"] for s in rows]
    b = [abs(s["close"] - s["ref"]) <= s["em"] for s in rows]
    f = lambda v: {"k": sum(v), "n": len(v), "rate": round(sum(v) / len(v), 4) if v else None, "ci": wilson(sum(v), len(v))}
    return {"nominal": 0.683, "close_vs_open": f(a), "close_vs_ref": f(b)}


def target(rows: list[dict]) -> dict:
    d = [(abs(s["close"] - s["target"]) - abs(s["close"] - s["open"])) / s["em"] for s in rows]
    if not d:
        return {"n": 0}
    rng, means = random.Random(SEED), []
    for _ in range(BOOT):
        x = [d[rng.randrange(len(d))] for _ in d]
        means.append(sum(x) / len(x))
    means.sort()
    return {"n": len(d), "mean_em": round(sum(d) / len(d), 3),
            "ci": [round(means[int(0.025 * BOOT)], 3), round(means[int(0.975 * BOOT) - 1], 3)],
            "reads": "negative: the target was closer to the close than the open was"}


def tilt(rows: list[dict]) -> dict:
    out = {}
    for n in FACTORS:
        s = [_sign(r["factors"][n]) for r in rows]
        pos, neg = s.count(1), s.count(-1)
        out[n] = {"present": pos + neg, "up": pos, "down": neg, "sessions": len(rows),
                  "same_sign_share": round(max(pos, neg) / len(rows), 4) if rows else None}
    return out


def run(records: list[dict], snaps: dict[tuple[str, str], dict]) -> dict:
    d, sha = definition()
    rows, skipped = {m: [] for m in MARKETS}, []
    for rec in sorted(records, key=lambda r: (r["session"], r["market"])):
        day = date.fromisoformat(rec["session"])
        if rec.get("status") != "graded" or not FIRST <= day <= LAST or rec["market"] not in MARKETS:
            continue
        row, why = replay(rec, snaps.get((rec["session"], rec["market"])), day)
        if row:
            rows[row["market"]].append(row)
        else:
            skipped.append(f"{rec['session']} {rec['market']}: {why}")
    res = {"study": "bias", "version": d["version"], "definition_sha256": sha, "seed": SEED, "permutations": PERMS,
           "alpha_sidak": round(ALPHA, 6), "skipped": skipped, "markets": {}}
    for m in MARKETS:
        rs = rows[m]
        roll, other = [s for s in rs if s["roll_week"]], [s for s in rs if not s["roll_week"]]
        res["markets"][m] = {
            "sessions": len(rs), "from": rs[0]["session"] if rs else None, "through": rs[-1]["session"] if rs else None,
            "up_days": sum(1 for s in rs if s["up"] == 1), "down_days": sum(1 for s in rs if s["up"] == -1),
            "early_closes": [s["session"] for s in rs if s["early_close"]],
            "rules": {r: rule_test(rs, r) for r in RULES},
            "bias_vs_ref": rule_test(rs, "R0_bias", "up_ref"),
            "roll_week": {r: dict(zip(("hits", "calls"), _hits([s["calls"][r] for s in roll], [s["up"] for s in roll])))
                          for r in RULES},
            "other_weeks": {r: dict(zip(("hits", "calls"), _hits([s["calls"][r] for s in other], [s["up"] for s in other])))
                            for r in RULES},
            "day_type": day_type(rs), "expected_move": coverage(rs), "target": target(rs), "tilt": tilt(rs)}
    by = {m: {s["session"]: s["up"] for s in rows[m]} for m in MARKETS}
    both = [d_ for d_ in by["NQ"] if d_ in by["ES"]]
    res["nq_es_same_direction"] = {"days": len(both), "same": sum(1 for d_ in both if by["NQ"][d_] == by["ES"][d_])}
    res["standing_tilts"] = [n for n in FACTORS
                             if all((res["markets"][m]["tilt"][n]["same_sign_share"] or 0) >= TILT for m in MARKETS)]
    res["sessions_rows"] = rows
    return res


# ---------------------------------------------------------------------------- inputs
def read_inputs(read: Optional[Callable] = None) -> tuple[list[dict], dict[tuple[str, str], dict]]:
    """(the OCC record's sessions, {(day, market): the archive's 9:30 AM ET snapshot})."""
    from . import reaction_lab as L
    read = read or L.read_branch
    rec = read(RECORD, lambda f: f.startswith("occ/sessions/"))
    arc = read(ARCHIVE, lambda f: f.startswith("days/") and f.endswith(("/NQ-open-estimate.json", "/ES-open-estimate.json")))
    snaps = {}
    for f, b in arc.items():
        _, day, name = f.split("/")
        snaps[(day, name.split("-")[0])] = json.loads(b)
    return [json.loads(b) for b in rec.values()], snaps


def days_read(res: dict) -> list[str]:
    return sorted({s["session"] for m in MARKETS for s in res["sessions_rows"][m]})


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="gexpro.bias_study")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    res = run(*read_inputs())
    print(f"bias study v{res['version']}  definition sha256 {res['definition_sha256']}  seed {res['seed']}  "
          f"Sidak level {res['alpha_sidak']}")
    for m, v in res["markets"].items():
        print(f"\n{m}: {v['sessions']} sessions ({v['from']} to {v['through']}), up {v['up_days']}, down {v['down_days']}; "
              f"early closes {v['early_closes']}")
        for r, t in v["rules"].items():
            ps = f"  p binom {t['p_binomial']}  p perm {t['p_permutation']}" if "p_binomial" in t else ""
            rw, ow = v["roll_week"][r], v["other_weeks"][r]
            print(f"  {r:24} {t['hits']:>2} of {t['calls']:>2} ({t['up_calls']} up)  {t['verdict']:16}{ps}  "
                  f"roll {rw['hits']}/{rw['calls']}, other {ow['hits']}/{ow['calls']}")
        b = v["bias_vs_ref"]
        print(f"  bias vs ref (the record's grade): {b['hits']} of {b['calls']}")
        print(f"  day type: {json.dumps(v['day_type'])}")
        print(f"  expected move: {json.dumps(v['expected_move'])}")
        print(f"  target: {json.dumps(v['target'])}")
        print(f"  tilt: {json.dumps(v['tilt'])}")
    print(f"\nNQ and ES same direction: {res['nq_es_same_direction']}")
    print(f"standing tilts (same sign on >= 80% of sessions, both markets): {res['standing_tilts']}")
    print(f"skipped: {res['skipped']}")
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
