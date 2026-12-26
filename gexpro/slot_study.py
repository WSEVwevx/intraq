"""Backtesting at any half-hour: the level-reaction study started at a later half-hour of the cash session
(studies/level_reaction/slots_v1.json; every rule of studies/level_reaction/v2.json applies unchanged, gexpro/reaction_lab.py).

  python -m gexpro.slot_study [--out results.json]

Inputs, this PC only: the Tradier record's sessions (reaction_lab.load on trackrecord-tradier: the 09:30 ratio, the
futures 1-minute bars, the previous close) and, per slot, the levels ledger's row of that market's Tradier source
(gexpro/ledger.py; `calc` only, never the paste). A slot's session is the v2 session with:
  levels   the row's levels (index points) x the session's 09:30 ratio
  em       the row's one-session move x the same ratio
  open     the futures close in the newest minute before the slot, at most 5 minutes old
  bars     the minutes from the slot to the close
and one more category before v2's: reached_before, a level within tol of the range traded from 09:30 to the slot or
strictly between the previous close and the 09:30 price (v2's gap_through). The random-level baseline, the session
resamples and the minimum of 20 touches are v2's. A slot x level type x market cell claims an edge only with an interval
that excludes 0 and a p-value that survives Benjamini-Hochberg (q = 0.10) across every tested cell of that market.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, Optional

from gexsys import marketcal

from . import ledger
from . import reaction_lab as L
from . import splits

DEFINITION = L.ROOT / "studies" / "level_reaction" / "slots_v1.json"
STEPS = range(1, 13)               # open + 30 x k minutes: 10:00 AM to 3:30 PM ET on a full day
LAST_BEFORE_CLOSE = 60             # a slot must leave this many minutes to the close
PRICE_MAX_MIN = 5
NAMES = {"ZG": "zero_gamma", "CW": "call_wall", "PW": "put_wall", "Ab1": "abs_gamma", "C1": "call_1", "C2": "call_2",
         "C3": "call_3", "P1": "put_1", "P2": "put_2", "P3": "put_3"}
Q = 0.10


def definition() -> tuple[dict, str]:
    raw = DEFINITION.read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def slot_times(d: date, leave: int = LAST_BEFORE_CLOSE) -> list[datetime]:
    """The half-hours after the open that leave this many minutes to the close (marketcal)."""
    op, cl = marketcal.rth_open_dt(d), marketcal.rth_close_dt(d)
    return [op + timedelta(minutes=30 * k) for k in STEPS if op + timedelta(minutes=30 * k + leave) <= cl]


def label(t: datetime) -> str:
    return t.astimezone(marketcal.NY).strftime("%H:%M")


def level_of(calc: dict, name: str) -> Optional[float]:
    for x in calc.get("levels") or []:
        if x.get("name") == name and isinstance(x.get("index"), (int, float)) and x["index"] > 0:
            return float(x["index"])
    return None


def slot_input(s: dict, row: Optional[dict], minute: int) -> tuple[Optional[dict], Optional[str]]:
    """(the session as v2 reads it, started at `minute` after the open, or None, and why not)."""
    c = (row or {}).get("calc")
    if not c:
        return None, "no ledger row with a calculation at the slot"
    before = [b for b in s["bars"] if b[0] < minute]
    after = [b for b in s["bars"] if b[0] >= minute]
    if not before or minute - before[-1][0] > PRICE_MAX_MIN or not after:
        return None, "no futures minute just before the slot, or none after it"
    em = (c.get("em") or {}).get("daily_points")
    if not em:
        return None, "the row has no expected move"
    r = s["ratio"]
    levels = {t: v * r for t, n in NAMES.items() if (v := level_of(c, n)) is not None}
    return dict(s, open=before[-1][3], open_930=s["open"], bars=after, levels=levels, em=em * r, start=minute,
                reached=(min(b[2] for b in before), max(b[1] for b in before)),
                rebuilt=bool(row.get("rebuilt") or c.get("rebuilt"))), None


def classify_slot(level: float, s: dict, rules: dict) -> dict:
    """v2's categories from the slot's price, with reached_before ahead of the touch rules."""
    tol = L.tol_of(s, rules)
    if abs(level - s["open"]) <= tol:
        return {"cat": "at_open"}
    if s["prev_close"] is None:
        return {"cat": "no_prior_close"}
    lo, hi = s["reached"]
    if lo - tol <= level <= hi + tol or min(s["prev_close"], s["open_930"]) < level < max(s["prev_close"], s["open_930"]):
        return {"cat": "reached_before"}
    return L.classify(level, dict(s, prev_close=s["open"]), rules)      # the gap rule is void here: already applied


def rows_reader(base: Path) -> Callable[[str, str, datetime], Optional[dict]]:
    """rows(day, market, slot) from this PC's ledger folder (ledger/<M>-TRADIER/<day>.jsonl), each day file read once."""
    cache: dict = {}

    def rows(day: str, market: str, slot: datetime) -> Optional[dict]:
        k = (day, market)
        if k not in cache:
            cache[k] = {}
            for r in ledger.read_rows(base / f"{market}-TRADIER" / f"{day}.jsonl"):
                try:
                    cache[k][datetime.fromisoformat(r["slot"]).timestamp()] = r
                except ValueError:                    # a damaged slot: that row is not read
                    continue
        return cache[k].get(slot.timestamp())
    return rows


def rows_key(base: Path, sessions: list[str]) -> bytes:
    """A digest of only the rows that studies read, this one to 3:00 PM ET and level_overshoot to 3:30: the half-hours of each
    graded "<day>_<market>" (a day file keeps gaining evening rows after the close; those never change a result)."""
    h, rows = hashlib.sha256(), rows_reader(base)
    for sm in sorted(sessions):
        day, _, m = sm.partition("_")
        try:
            d = date.fromisoformat(day)
        except ValueError:
            continue
        for t in slot_times(d, 30):
            r = rows(day, m, t)
            h.update(f"{sm} {label(t)} ".encode() + json.dumps(r, sort_keys=True).encode())
    return h.digest()


def run(sessions: list[dict], rows: Callable[[str, str, datetime], Optional[dict]], reps: Optional[int] = None) -> dict:
    d, sha = definition()
    v2, v2sha = L.definition()
    rules, st = v2["rules"], v2["statistics"]
    out = {"study": d["study"], "version": d["version"], "definition_sha256": sha, "rules_sha256": v2sha,
           "seed": L.SEED, "baseline_per_type": L.DRAWS, "slots": []}
    labels = sorted({label(t) for s in sessions for t in slot_times(date.fromisoformat(s["session"]))})
    for lab in labels:
        ins, skipped = [], []
        for s in sessions:
            d0 = date.fromisoformat(s["session"])
            t = next((x for x in slot_times(d0) if label(x) == lab), None)
            if t is None:
                skipped.append(f"{s['session']}_{s['market']}: no {lab} slot (early close)")
                continue
            minute = int((t - marketcal.rth_open_dt(d0)).total_seconds() // 60)
            x, why = slot_input(s, rows(s["session"], s["market"], t), minute)
            if x is None:
                skipped.append(f"{s['session']}_{s['market']}: {why}")
                continue
            ins.append(x)
        real = [r for x in ins for r in L.session_levels(x, rules, classify_fn=classify_slot)]
        rand = L.baseline(ins, real, rules, L.DRAWS, L.SEED, classify_fn=classify_slot) if ins else []
        table = []
        for m in sorted({x["market"] for x in ins}):
            for typ in L.TYPES:
                R = [r for r in real if r["market"] == m and r["type"] == typ]
                if not R:
                    continue
                B = [r for r in rand if r["market"] == m and r["type"] == typ]
                c = L.cell(R, B, st, L.SEED, reps or L.REPS)
                c["categories"]["reached_before"] = sum(r["cat"] == "reached_before" for r in R)
                table.append({"market": m, "type": typ, "all": c})
        mk = sorted({x["market"] for x in ins})
        out["slots"].append({"slot": lab, "sessions": len(ins),
                             "by_market": {m: {"sessions": sum(x["market"] == m for x in ins),
                                               "rebuilt": sum(x["rebuilt"] for x in ins if x["market"] == m),
                                               "roll_week": sum(bool(x["roll_week"]) for x in ins if x["market"] == m)}
                                           for m in mk},
                             "data_from": min((x["session"] for x in ins), default=None),
                             "data_through": max((x["session"] for x in ins), default=None),
                             "skipped": skipped, "table": table})
    out["verdict"] = verdict(out)
    return out


def verdict(res: dict) -> dict:
    """Per market: the cells that claim an edge (interval excludes 0, p survives BH across that market's tested cells)."""
    out = {}
    for m in sorted({r["market"] for s in res["slots"] for r in s["table"]}):
        tested = {f"{s['slot']} {r['type']}": r["all"] for s in res["slots"] for r in s["table"]
                  if r["market"] == m and r["all"].get("p_value") is not None}
        keep = splits.bh({k: v["p_value"] for k, v in tested.items()}, Q)
        edges = [f"from {k}: {'more' if tested[k]['difference'] > 0 else 'fewer'} rejections than random levels"
                 for k in sorted(keep) if tested[k].get("interval")
                 and not (tested[k]["interval"][0] <= 0 <= tested[k]["interval"][1])]
        out[m] = {"tested": len(tested), "edges": edges,
                  "text": "evidence: " + "; ".join(edges) if edges else
                          ("no proven edge yet" if tested else "not enough data: no cell has 20 touches yet")}
    return out


def main(argv: list[str]) -> int:
    from . import studies
    sessions = L.load(files=studies.record_files("tradier"))
    res = run(sessions, rows_reader(studies.tradier_dir().parent / "ledger"))
    text = json.dumps(res, indent=1, default=str)
    if "--out" in argv:
        Path(argv[argv.index("--out") + 1]).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
