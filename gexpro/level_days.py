"""The record of a level and a day: every result that INTRAQ keeps of one level in one session, in one row. The
pages keep their own counts (trackrecord/score.py summarize, gexsys/quant/odds.py record, the Edge tests); this explains why two of
them differ and lets tools/verify_agree.py check them. GET /api/level-days?market=NQ, on this PC only: the Tradier record is in it.
The pages ask for &only=counts; the rows are read by the check.

It copies and never judges again. Each result has its own question, so a wall can be "held" in one and "broken" in another:
  close   Alpha Ledger's grade (trackrecord/score.py _wall): came within 5% of the expected move, closed on the near side. The two walls
  crossed the same grade's answer for zero gamma: the session traded through it
  day     Quant's Level odds (gexsys/quant/odds.py record): the price itself reached, counted from the plan's own price. ZG, CW, PW, AG
  first   the first touch, and what the price did 5, 15 and 60 minutes later (trackrecord/reactions.py react), as /api/alpha-pastes has it
  hour    the first touch in the session, turned or broken within 60 minutes (gexpro/reaction_lab.py classify): the Edge tests' own
          saved rows, null until that file and the tests' result belong together
Only `day` is worked out here, by Quant's own function: no file keeps it.

One plan per session and market: the Alpha Ledger's (trackrecord/joined.py choose). Keys: ZG CW PW AG of the plan; C1-C3 and P1-P3 of the
first expiry, as the 9:30 paste shows them; all:C1 to all:P3 of all expiries, the ones the Edge tests count. `price` is in futures at
the ratio frozen with the plan (before 28 Dec 2026: the first prints'). `hour.price` is the study's own, at the first prints' ratio: on some days the two lie points apart, and one
rule can see a touch where the other sees none."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Optional

from gexsys.quant import odds
from trackrecord import reactions
from trackrecord.joined import on_tick

from . import reaction_lab, studies

KEYS = (("ZG", "zg"), ("CW", "cw"), ("PW", "pw"), ("AG", "ag"))
WALLS = ("CW", "PW")
# why a wall that Alpha Ledger counts as touched is not in the Edge tests' count, by the study's own category
NOT_IN_HOUR = {"gap_through": "jumped", "at_open": "at_open", "no_prior_close": "no_prior_close", "untouched": "not_in_minutes"}


def study_rows(state: Path, saved: Optional[dict]) -> Optional[list]:
    """The Edge tests' rows, one per level and session, of the saved result `saved`; None until both files are of one run
    and while the tests are unavailable, which is no count of 0."""
    if (saved or {}).get("unavailable"):
        return None
    key, series = (saved or {}).get("key"), ((saved or {}).get("series") or {}).get("id")
    held = studies.read_saved(studies.levels_file(state, series)) if key and series else None
    return held["rows"] if held and held.get("key") == key else None


def _day(plan: dict, out: dict, level: Optional[float]) -> Optional[dict]:
    """Quant's rule (odds.record): None for a level at the plan's own price, or a session that is not graded."""
    ref = plan.get("ref")
    if not level or level == ref or not odds.graded({"plan": plan, "outcome": out}):
        return None
    hit = odds.reached(level, ref, out["low"], out["high"])
    return {"touched": hit, "held": (out["close"] > level if ref > level else out["close"] < level) if hit else None}


def build(plans: Iterable[dict], pastes: Iterable[dict] = (), hours: Optional[list] = None) -> dict:
    """{"days": one per session and market with a plan, "rows": one per level of it}, oldest first. plans: the Alpha Ledger's rows;
    pastes: /api/alpha-pastes' entries; hours: study_rows(), None while there are none ("hours" says so). "other": the study's rows of a
    plan that is not here: it reads the public records from git, the Alpha Ledger this PC's copy, and one can be a moment behind."""
    paste = {(p["session"], p["market"], p["source"]): p for p in pastes}
    study: dict = {}
    for h in hours or []:
        study.setdefault((h["session"], h["market"], h["source"]), {})["AG" if h["type"] == "Ab1" else h["type"]] = h
    days, rows = [], []
    for s in sorted((s for s in plans if s.get("plan")), key=lambda s: (s["session"], s["market"])):
        at, plan, out = (s["session"], s["market"], s["source"]), s["plan"], s.get("outcome") or {}
        p, h = paste.get(at) or {}, study.pop(at, {})
        ratio = plan.get("ratio") or p.get("ratio")
        head = {"session": s["session"], "market": s["market"], "source": s["source"], "rebuilt": s["rebuilt"]}
        days.append(dict(head, status=s.get("status"), bias=plan.get("bias"), bias_hit=out.get("bias_hit"), ratio=ratio,
                         ratio_of="plan" if plan.get("ratio") else "first prints" if ratio or h else None, in_study=bool(h)))
        first = {x["name"]: x for x in p.get("levels") or []}

        def row(key: str, index: Optional[float], x: Optional[dict] = None, **more) -> dict:
            price = index * ratio if index and ratio else x["level"] if x and not plan.get("ratio") else None
            hour = None if x is None else {"cat": x["cat"], "at": x.get("minute"), "out": x.get("outcome"),
                                           "dependent": bool(x.get("dependent")), "price": x["level"]}
            return dict(head, key=key, index=index, price=on_tick(price) if price else None,
                        **{"close": None, "crossed": None, "day": None, "first": (first.get(key) or {}).get("touch"), "hour": hour, **more})
        for key, name in KEYS:
            if plan.get(name):
                g = out.get(name) if key in WALLS else None
                rows.append(row(key, plan[name], h.get(key), day=_day(plan, out, plan[name]),
                                close={"touched": g["touched"], "held": g["held"] if g["touched"] else None} if g else None,
                                crossed=(out.get("zg") or {}).get("crossed") if key == "ZG" else None))
        rows += [row(k, x["index"]) for k, x in first.items() if k not in dict(KEYS)]
        strikes = reaction_lab.paste_levels(p["paste"]) if p.get("paste") else {}
        rows += [row(f"all:{k}", strikes.get(k), x) for k, x in h.items() if k not in dict(KEYS)]
    return {"days": days, "rows": rows, "hours": hours is not None, "other": [dict(h, key=k) for hs in study.values() for k, h in hs.items()]}


def shown(rec: dict, market: str) -> Optional[str]:
    """The session whose plan Quant shows: the newest one. Its own result is not in Quant's counts."""
    return max((d["session"] for d in rec["days"] if d["market"] == market), default=None)


def _wall(rows: list[dict], other: list[dict], before: Optional[str], hours: bool) -> dict:
    """One wall's counts, and between them the parts that lead from one to the next: close + its parts = day, close + its parts = hour
    (n; k too for `day`). `other`: the study's rows of this wall on a plan that is not here."""
    n = lambda: {"k": 0, "n": 0}
    close, late, day = n(), n(), n()
    to_day = {x: n() for x in ("shown", "near", "past_plan", "on_level")}
    to_hour = dict.fromkeys(("jumped", "at_open", "same_price", "no_prior_close", "not_in_minutes", "not_in_study", "past_plan", "only_minutes", "rebuilt", "other_plan"), 0)
    hour = {"n": 0, "reject": 0, "break": 0, "stall": 0}

    def add(to: dict, k: int, by: int = 1) -> None:
        to["k"], to["n"] = to["k"] + k, to["n"] + by
    for r in rows:
        c, d, h = r["close"], r["day"], r["hour"]
        if c and c["touched"]:
            add(late if r["rebuilt"] else close, c["held"])
        c_in = bool(c and c["touched"] and not r["rebuilt"])
        d_in = bool(d and d["touched"] and not r["rebuilt"] and (before is None or r["session"] < before))
        h_in = bool(h and h["cat"] == "touch" and not h["dependent"])
        if d_in:
            add(day, d["held"])
        if c_in and not d_in:
            add(to_day["near" if before is None or r["session"] < before else "shown"], -c["held"], -1)
        elif d_in and not c_in:
            add(to_day["past_plan"], d["held"])
        elif d_in and d["held"] != c["held"]:            # a close exactly on the wall: held for the grade, not for Quant
            add(to_day["on_level"], d["held"] - c["held"], 0)
        if h_in:
            hour["n"] += 1
            hour[h["out"]] += 1
        if c_in and not h_in:
            to_hour["not_in_study" if h is None else "same_price" if h["cat"] == "touch" else NOT_IN_HOUR[h["cat"]]] -= 1
        elif h_in and not c_in:
            to_hour["rebuilt" if r["rebuilt"] else "only_minutes" if c else "past_plan"] += 1
    for h in reaction_lab.counted(other):
        hour["n"] += 1
        hour[h["outcome"]] += 1
        to_hour["other_plan"] += 1
    return {"close": close, "close_rebuilt": late, "day": day, "close_to_day": to_day,
            "hour": hour if hours else None, "close_to_hour": to_hour if hours else None}


def counts(rec: dict, market: str, before: Optional[str] = None) -> dict:
    """What Alpha Ledger, Quant and the Edge tests count of one market's walls, and the parts between those counts. `before`: the
    session Quant shows (shown())."""
    days = [d for d in rec["days"] if d["market"] == market]
    graded = {late: [d for d in days if d["status"] == "graded" and d["rebuilt"] == late] for late in (False, True)}
    bias = {late: [d["bias_hit"] for d in ds if d["bias_hit"] is not None] for late, ds in graded.items()}
    return {"before": before, "through": max((d["session"] for ds in graded.values() for d in ds), default=None),
            "sessions": {"live": len(graded[False]), "rebuilt": len(graded[True])},
            "study_sessions": {"live": sum(d["in_study"] for d in days if not d["rebuilt"]),
                               "rebuilt": sum(d["in_study"] for d in days if d["rebuilt"])} if rec["hours"] else None,
            "bias": {name: {"k": sum(bias[late]), "n": len(bias[late])} for name, late in (("live", False), ("rebuilt", True))},
            "walls": {k: _wall(*([r for r in rec[of] if r["market"] == market and r["key"] == k] for of in ("rows", "other")), before, rec["hours"])
                      for k in WALLS}}


class LevelDays:
    """The route. Nothing is kept: each answer is put together from the records' own answers, in milliseconds."""
    name = "level_days"

    def __init__(self, plans: Callable[[], list], pastes: Callable[[], tuple], state: Path, series: str):
        self.plans, self.pastes, self.state, self.series = plans, pastes, Path(state), series

    def payload(self, market: str, only_counts: bool = False) -> dict:
        saved = studies.read_saved(studies.saved_file(self.state, self.series))
        hours = study_rows(self.state, saved)
        rec = build([s for s in self.plans() if s["market"] == market],
                    [] if only_counts else json.loads(self.pastes()[1])["pastes"],
                    None if hours is None else [h for h in hours if h["market"] == market])
        out = {"now": datetime.now(timezone.utc).isoformat(), "market": market, "counts": counts(rec, market, shown(rec, market)),
               "studies_at": (saved or {}).get("computed_at"),
               "why": None if hours is not None else "the Edge tests' rows are not worked out yet"}
        return out if only_counts else dict(out, days=rec["days"], rows=rec["rows"])

    def routes(self) -> dict:
        def get(q):
            m = (q.get("market") or [""])[0].upper()
            return (200, self.payload(m, q.get("only") == ["counts"])) if m in reactions.FUTURES else (404, {"error": "unknown market"})
        return {"/api/level-days": get}

    def sources(self) -> list:
        return []                                          # its results are the records' and the Edge tests', which have their own rows

    def start(self) -> None: ...
    def stop(self) -> None: ...

    def build_static(self, data: Path, state: Path) -> dict:
        return {}                                          # Tradier's levels never leave this PC
