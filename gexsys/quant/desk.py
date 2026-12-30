"""The Quant tab's Vol desk and the session's move, from plain inputs (no I/O here: gexpro/quant.py gathers them).

Vol desk (studies/quant/v18.json "vol"):
  * implied vs realized over one window: a frozen pre-open plan's expected move `em` prices one whole session, from the
    last cash close (e.g. one session at VIX1D), so the move beside it is realized from the previous session's cash close
    to this one's: ref * sqrt(sum r^2) of 5-minute futures log returns, the overnight halt's and a weekend's jumps
    included, a roll's left out (futures returns stand in for the index: same variance). Until quant-v10 (23 Dec 2026)
    the realized side began at the plan's as-of time, mostly 7 to 9 AM ET, and missed the night: too small.
    Parkinson inside the same bars beside it. A window counts only when its bars cover >= MIN_COVER of the 5-minute
    steps futures traded, and only when the plan's move covers the session too (whole_session, quant-v16). Key number: implied - realized (points) for the newest complete window.
  * dealer gamma P&L over that window (a model): 50 * net * ((realized/ref)^2 - (em/ref)^2) dollars, net = the plan's
    net gamma exposure in $ per 1% move (so 1/2 Gamma S^2 = 50 * net). In the session's own row, still running, only the share of
    (em/ref)^2 whose time has gone is charged (elapsed: its 5-minute steps), or decay yet to come reads as lost.
  * GARCH(1,1)-t next-session vol (gexsys/quant/garch.py) on the last GARCH_N daily index returns, in % and points.
  * variance premium: VIX at a close against the S&P 500's realized vol over the next VRP_DAYS sessions,
    100 * sqrt(252 * mean(r^2)) (RMS, zero mean, as VIX is defined); completed windows only (no look-ahead).
The session's move in sigma: (close or price now - plan ref) / plan em.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timezone
from functools import lru_cache
from typing import Optional, Sequence

from .. import marketcal
from . import stats

MIN_COVER = 0.8
GARCH_N = 1000
VRP_DAYS = 21
WHOLE_H = 20                      # a move covers its session from this many hours on: the shortest one, close to close, has 21
RECENT = 10                       # complete windows listed on the panel


def _ts(iso: str) -> float:
    return datetime.fromisoformat(iso).timestamp()


def _close_ts(session: str) -> float:
    return marketcal.rth_close_dt(date.fromisoformat(session)).timestamp()


def _start_ts(session: str) -> float:
    """Where the move a pre-open plan prices begins: the previous session's cash close."""
    return marketcal.rth_close_dt(marketcal.previous_trading_day(date.fromisoformat(session))).timestamp()


@lru_cache(maxsize=512)
def open_steps(start: int, end: int) -> int:
    """The 5-minute steps in [start, end] while index futures trade (not the daily halt, a weekend or a holiday's)."""
    return sum(marketcal.session_state(datetime.fromtimestamp(t, timezone.utc)) in ("RTH", "ETH")
               for t in range(start, end - stats.BAR_S + 1, stats.BAR_S))


def gamma_pnl(net: Optional[float], real: float, ref: float, em: float, gone: float = 1.0) -> Optional[float]:
    """Dollars; gone: the share of the window behind, whose implied variance alone is charged."""
    return 50.0 * net * ((real / ref) ** 2 - gone * (em / ref) ** 2) if net is not None else None


def window(plan: dict, bars: Sequence, end_ts: float) -> Optional[dict]:
    """Implied vs realized from the previous session's close to end_ts (the close, or now for a live session)."""
    start = _start_ts(plan["session"])
    if end_ts <= start:
        return None
    rv = stats.realized(bars, start, end_ts)
    steps = open_steps(int(start), int(end_ts))
    if not rv or steps <= 0:
        return {"status": "unavailable", "why": "no 5-minute bars for this window", "steps": steps}
    if rv["n"] < MIN_COVER * steps:
        return {"status": "unavailable", "why": f"bars cover {rv['n']} of {steps} five-minute steps", "steps": steps}
    ref, em = plan["ref"], plan["em"]
    real = ref * math.sqrt(rv["var"])
    park = ref * math.sqrt(rv["parkinson_var"]) if rv.get("parkinson_var") is not None else None
    net = plan.get("net")
    gpl = gamma_pnl(net, real, ref, em)
    return {"status": "ok", "session": plan["session"], "asof": plan["asof"], "from": start, "ref": ref, "implied": em,
            "em_iv": plan.get("em_iv"), "realized": real, "parkinson": park, "diff": em - real,
            "ratio": em / real if real > 0 else None, "n": rv["n"], "steps": steps, "net": net, "gamma_pnl": gpl,
            "chain": plan.get("chain")}


def whole_session(plan: dict) -> bool:
    """Whether the plan's move is the whole session's, close to close, as the realized one beside it: the held move is
    (em_def close_v1), any other by the hours in it, (em / (ref * em_iv))^2 years. ES's Tradier plans to 24 Dec 2026 mostly
    held the 4 to 11 hours left at their own time and read too small beside a whole session."""
    if plan.get("em_def") == "close_v1":
        return True
    return bool(plan.get("em_iv")) and (plan["em"] / (plan["ref"] * plan["em_iv"])) ** 2 * 8760 >= WHOLE_H


def vol_desk(sessions: Sequence[dict], bars: Sequence, now: datetime, index_now: Optional[dict],
             fit: Optional[dict], index_close: Optional[float], vix: Sequence, spx: Sequence) -> dict:
    now_ts = now.timestamp()
    done, live, left_out, no_bars = [], None, 0, []
    for s in sessions:
        p = s.get("plan")
        if not p or not p.get("em") or not p.get("ref") or not p.get("asof"):
            continue
        close = _close_ts(p["session"])
        if now_ts >= close:
            w = window(p, bars, close)
            if w and w["status"] == "ok":
                if whole_session(p):
                    done.append(w)
                else:
                    left_out += 1
            elif w and whole_session(p):
                no_bars.append({"session": p["session"], "why": w["why"]})
        elif _ts(p["asof"]) < now_ts and whole_session(p):
            w = window(p, bars, now_ts)
            if w and w["status"] == "ok":
                w["elapsed"] = w["steps"] / open_steps(int(w["from"]), int(close))
                w["gamma_pnl"] = gamma_pnl(w["net"], w["realized"], w["ref"], w["implied"], w["elapsed"])
                live = w
    done.sort(key=lambda x: x["session"])
    shown = done[-RECENT:]
    out = {"windows": shown, "n": len(done), "left_out": left_out, "live": live,      # a day missing between the rows shown says why
           "no_bars": sorted((x for x in no_bars if shown and x["session"] > shown[0]["session"]), key=lambda x: x["session"])}
    if done:
        diffs = [w["diff"] for w in done]
        out["mean_diff"] = sum(diffs) / len(diffs)
        out["implied_wider"] = sum(1 for d in diffs if d > 0)
    out["garch"] = _garch_view(fit, index_close)
    out["vrp"] = vrp(vix, spx)
    return out


def _garch_view(fit: Optional[dict], close: Optional[float]) -> dict:
    if not fit:
        return {"status": "unavailable", "why": "no daily history yet"}
    if fit.get("status") != "ok":
        return {k: fit.get(k) for k in ("status", "why", "n", "asof", "symbol")}
    v = math.sqrt(fit["next_var"])
    return {"status": "ok", "symbol": fit.get("symbol"), "asof": fit.get("asof"), "n": fit["n"],
            "next_pct": 100 * v, "next_points": v * close if close else None,
            "longrun_ann_pct": 100 * math.sqrt(252 * fit["longrun_var"]), "alpha": fit["alpha"], "beta": fit["beta"],
            "nu": fit["nu"], "persistence": fit["persistence"], "half_life_days": fit.get("half_life_days"),
            "ll": fit["ll"], "iterations": fit.get("iterations")}


def vrp(vix: Sequence, spx: Sequence, days: int = VRP_DAYS) -> dict:
    """VIX at each close vs the S&P 500's realized vol over the next `days` sessions; inputs [(date, close)]."""
    px = {d: c for d, c in spx}
    dates = [d for d, _ in spx]
    pos = {d: i for i, d in enumerate(dates)}
    r = [math.log(spx[i + 1][1] / spx[i][1]) for i in range(len(spx) - 1)]
    rows = []
    for d, v in vix:
        i = pos.get(d)
        if i is None or i + days > len(r) or d not in px:
            continue
        seg = r[i:i + days]                               # returns from close d to the next `days` closes
        rv = 100 * math.sqrt(252 * sum(x * x for x in seg) / days)
        rows.append((d, v, rv))
    if not rows:
        return {"status": "unavailable", "why": "no VIX and S&P 500 history yet"}
    last2y = rows[-504:]
    diff = [v - rv for _, v, rv in last2y]
    return {"status": "ok", "n": len(last2y), "first": last2y[0][0], "last": last2y[-1][0], "days": days,
            "mean": sum(diff) / len(diff), "positive": sum(1 for x in diff if x > 0),
            "independent_n": len(last2y) // days,
            "recent": [{"date": d, "vix": v, "realized": rv} for d, v, rv in rows[-5:]],
            "vix_now": vix[-1][1] if vix else None, "vix_date": vix[-1][0] if vix else None}


def session_move(sessions: Sequence[dict], now: datetime, index_now: Optional[dict]) -> Optional[dict]:
    """The newest plan's move in units of its em: final (graded close) or live (index price now)."""
    for s in reversed(list(sessions)):
        p, o = s.get("plan"), s.get("outcome")
        if not p or not p.get("em") or not p.get("ref"):
            continue
        if o and o.get("close"):
            return {"session": p["session"], "final": True, "points": o["close"] - p["ref"],
                    "sigma": (o["close"] - p["ref"]) / p["em"], "em": p["em"], "ref": p["ref"]}
        if index_now and index_now.get("price") and now.timestamp() >= _ts(p["asof"]):
            pts = index_now["price"] - p["ref"]
            return {"session": p["session"], "final": False, "points": pts, "sigma": pts / p["em"], "em": p["em"],
                    "ref": p["ref"], "asof": index_now.get("asof")}
        return None
    return None
