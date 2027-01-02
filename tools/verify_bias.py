"""The Daily Bias recounted with independent code (upgrade plan 3.6; written by the verifier from SPEC + METHODOLOGY):
python tools/verify_bias.py [--days 3] [--url http://127.0.0.1:8765] [--root <gexsys folder>]

Shares only the raw input with gexsys/bias.py: each market's newest levels result in /api/all (result.mapped, what
the page's Bias reads) and every snapshot this PC saved in the last --days days (<root>/snapshots/<M>-<SOURCE>/<day>/,
index points, as the plans read them). This file's own code (bias() below: the standard library and the exchange
calendar only, never gexsys/bias.py) recomputes each Bias and compares it with:
  live       the engine's Bias for the page's levels at computed_at (the claim), and what the page shows
             (result.bias in /api/all) against that claim in every field that does not depend on the clock: the
             engine made it a few milliseconds before computed_at, so its path, cone and session start may differ
  snapshot   the engine's Bias for that snapshot at its own asof (gexsys.bias.compute, the claim)
  lean       the direction in force saved with each session calculation, a step at a time from the one before (steps)
Tolerance, fixed before running: categorical fields exact; numbers exact after their rounding (2 decimals); a
one-unit difference in the last digit whose unrounded value sits within 1e-9 of a .5 boundary is reported as a
rounding tie, never as a match. First run, 19 Dec 2026: 630 readings (2 live), all match; the verifier's own
one-off recount of 2,565 readings (its SPEC.md, the same code) matched too.
Prints ALL MATCH, or each mismatch; SKIP when neither the app nor any snapshot is there.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gexsys import marketcal  # noqa: E402  (the exchange calendar only)

CFG = dict(side_cut=0.3, charm_weight=0.25, charm_cut="2026-12-21", magnet_w_pos=1.0, magnet_w_other=0.5,
           wall_band=0.25, wall_score=0.5, vanna_score=0.5, mp_weight=0.5, bull=0.75, bear=-0.75,
           conf_low=1.25, conf_med=2.0, pos_range=0.7, neg_far=1.2, neg_near=0.8, neg_target=0.8,
           piv_range=0.9, target_scale=0.4, target_clip=1.0, override_clip=1.0, step=10, clip_target=1)

MC = marketcal


def px(v):
    if isinstance(v, dict):
        v = v.get("price")
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)) and math.isfinite(v):
        return float(v)
    return None


def clip(x, a=-1.0, b=1.0):
    return max(a, min(b, x))


def session_window(now: datetime):
    ny = MC.NY
    t = now.astimezone(ny)
    d = t.date()
    if not MC.is_trading_day(d) or t.time() >= MC.rth_close(d):
        d += timedelta(days=1)
        while not MC.is_trading_day(d):
            d += timedelta(days=1)
    o = datetime.combine(d, MC.RTH_OPEN, ny)
    c = datetime.combine(d, MC.rth_close(d), ny)
    live = o <= now < c
    return o, c, live, (now if live else o)


def bias(L, now: datetime, cfg=CFG, trace=None):
    if trace is None:
        trace = {}
    if not L or L.get("status") == "UNAVAILABLE":
        return None
    ex = L.get("extras") or {}
    em = ex.get("expected_move") or {}
    emd = px(em.get("daily_points_fut"))
    if emd is None:
        emd = px(em.get("daily_points"))
    ref = px(L.get("futures_equiv_of_ref"))
    if ref is None:
        ref = px(L.get("ref_price"))
    if emd is None or ref is None or emd <= 0:
        return None
    zg, cw, pw = px(L.get("zero_gamma")), px(L.get("call_wall")), px(L.get("put_wall"))
    # from 4 Jan 2027 a wall price went through waits up to 15 minutes ("crossed"): the largest strike on its own side counts meanwhile
    past = lambda k: (L.get(k) or {}).get("top") if isinstance(L.get(k), dict) and L[k].get("crossed") else None
    if "mapping" in L and "tick_size" in L:
        t, f, add = L["tick_size"], L["mapping"]["factor"], L["mapping"].get("offset") or 0.0
        fut = lambda x: math.floor((x * f + add) / t + 0.5) * t
    else:
        fut = float
    cw, pw = (cw if past("call_wall") is None else fut(past("call_wall"))), (pw if past("put_wall") is None else fut(past("put_wall")))
    ag, mpos = px(L.get("abs_gamma")), px(L.get("max_positive"))
    o, c, live, start = session_window(now)
    factors = []

    # 1 Gamma side
    if zg is not None:
        sig = (ref - zg) / emd
        side = "positive" if sig > cfg["side_cut"] else "negative" if sig < -cfg["side_cut"] else "pivot"
    else:
        sig = None
        reg = L.get("regime")
        side = "positive" if reg == "POSITIVE" else "negative" if reg == "NEGATIVE" else "pivot"
    factors.append(["Gamma side", 0.0])
    trace["side"] = side
    trace["zg_missing"] = zg is None

    # 2 Magnet
    magnet = None
    if ag is not None and abs(ag - ref) <= emd:
        magnet = ag
    elif mpos is not None and abs(mpos - ref) <= emd:
        magnet = mpos
    if magnet is not None:
        w = cfg["magnet_w_pos"] if side == "positive" else cfg["magnet_w_other"]
        factors.append(["Magnet strike", w * clip((magnet - ref) / (0.5 * emd))])
        trace["magnet_src"] = "ag" if magnet is ag else "mpos"

    # 3 Charm
    g = ex.get("greeks") or {}
    if "charm_to_close_usd" in g:                              # saved since 27 Dec 2026: the trade from now to the close; none in its last 15 minutes
        flow = px(g["charm_to_close_usd"])
        if flow is None:
            factors.append(["Charm flow", 0.0])
            trace["charm_lean"] = 0
    else:
        flow = px(g.get("charm_flow_usd_per_day"))
    if flow is not None and flow != 0:
        trace["charm_lean"] = 1 if flow > 0 else -1
        cut = date.fromisoformat(cfg["charm_cut"])
        cw_ = 0.0 if o.date() >= cut else cfg["charm_weight"]
        s = (cw_ if flow > 0 else -cw_) + 0.0
        if s == 0:
            s = 0.0
        factors.append(["Charm flow", s])
        trace["charm"] = "zero" if cw_ == 0 else "weighted"

    # 4/5 walls
    if cw is not None and 0 <= cw - ref < cfg["wall_band"] * emd:
        factors.append(["Call wall overhead", -cfg["wall_score"]])
        trace["cw_factor"] = 1
    if pw is not None and 0 <= ref - pw < cfg["wall_band"] * emd:
        factors.append(["Put wall below", cfg["wall_score"]])
        trace["pw_factor"] = 1

    # 6 Vanna
    v = px(g.get("vanna_usd_per_vol_pt"))
    if v is not None and v != 0:
        f = v if side == "positive" else -v if side == "negative" else 0.0
        if f != 0:
            factors.append(["Vanna", cfg["vanna_score"] if f > 0 else -cfg["vanna_score"]])

    # 7 0DTE max pain
    near = ex.get("nearest") or {}
    mpl = ex.get("max_pain")
    if near.get("label") == "0DTE" and isinstance(mpl, list) and mpl:
        mp = px(mpl[0])
        trace["mp_candidate"] = 1
        if mp is not None and abs(mp - ref) <= emd:
            factors.append(["0DTE max pain", cfg["mp_weight"] * clip((mp - ref) / (0.5 * emd))])
            trace["mp_factor"] = 1

    raw_factor = [s for _, s in factors]
    factors = [[n, round(s, 2)] for n, s in factors]
    score = sum(s for _, s in factors)
    trace["score_unrounded"] = score
    trace["factor_raw"] = raw_factor
    says = b = "Bullish" if score >= cfg["bull"] else "Bearish" if score <= cfg["bear"] else "Neutral"
    held = L.get("lean")                                       # the direction in force, saved with the levels (steps() recounts it)
    if live and held and held["session"] == o.strftime("%Y-%m-%d"):
        b = held["bias"]
    a = abs(score)
    conf = "Low" if side == "pivot" or a < cfg["conf_low"] or says != b else "Medium" if a < cfg["conf_med"] else "High"

    if side == "positive":
        lo, hi = ref - cfg["pos_range"] * emd, ref + cfg["pos_range"] * emd
        if pw is not None and lo < pw < ref:
            lo = pw; trace["lo_pw"] = 1
        if cw is not None and ref < cw < hi:
            hi = cw; trace["hi_cw"] = 1
        target = magnet if magnet is not None else ref + clip(score / 3, -cfg["target_clip"], cfg["target_clip"]) * cfg["target_scale"] * emd
        day = "Range / mean reversion"
    elif side == "negative":
        lo = ref - emd * (cfg["neg_near"] if b == "Bullish" else cfg["neg_far"])
        hi = ref + emd * (cfg["neg_near"] if b == "Bearish" else cfg["neg_far"])
        target = ref + cfg["neg_target"] * emd if b == "Bullish" else ref - cfg["neg_target"] * emd if b == "Bearish" else ref
        day = "Trend / expansion"
    else:
        lo, hi = ref - cfg["piv_range"] * emd, ref + cfg["piv_range"] * emd
        target = zg if zg is not None else ref
        day = "Pivot around zero gamma"
    lean = 1 if b == "Bullish" else -1 if b == "Bearish" else 0
    if lean != 0 and (target - ref) * lean <= 0:
        target = ref + lean * min(abs(score) / 3, cfg["override_clip"]) * cfg["target_scale"] * emd
        trace["override"] = 1
    if cfg["clip_target"]:
        t2 = min(hi, max(lo, target))
        if t2 != target:
            trace["target_clipped"] = 1
        target = t2
    trace["target_unrounded"], trace["lo_unrounded"], trace["hi_unrounded"] = target, lo, hi

    total = (c - o).total_seconds() / 60
    m0 = (start - o).total_seconds() / 60
    span = max(1, total - m0)
    # the cone in the session: what today's own expiration prices for the time left, S x IV x sqrt(T) x the futures factor
    # from its at-the-money IV and years left (not the engine's own points); never on the backup's VIX-family vol
    x, rest = L.get("expected_move") or {}, None
    if live and not L.get("backup") and x.get("expiration") == c.date().isoformat() and x.get("atm_iv") and x.get("t_years"):
        rest = L["ref_price"] * x["atm_iv"] * math.sqrt(x["t_years"]) * ((L.get("mapping") or {}).get("factor") or 1.0)
        target = min(ref + rest, max(ref - rest, target))           # the base case stays inside that move
        trace["target_unrounded"] = target
    # before the session: the day's move either side of the last close, which the close-to-close move starts from
    y = (L.get("extras") or {}).get("expected_move") or {}
    base = (y.get("anchor_fut") if y.get("daily_points_fut") else y.get("anchor")) if not live and y.get("anchor_label") == "last close" else None
    base = base or ref
    path, cone = [], []
    m = m0
    while True:
        u = (m - m0) / span
        e = u * u * (3 - 2 * u) if side == "positive" else u ** 1.5 if side == "negative" else 1 - (1 - u) ** 2
        path.append([round(m), round(ref + (target - ref) * e, 2)])
        w = rest * math.sqrt(max(0, m - m0) / span) if rest else emd * math.sqrt(max(0, m - m0) / total)
        cone.append([round(m), round(base - w, 2), round(base + w, 2)])
        trace.setdefault("path_raw", []).append(ref + (target - ref) * e)
        trace.setdefault("cone_raw", []).append((base - w, base + w))
        if m >= total:
            break
        m = min(total, m + cfg["step"])

    return dict(bias=b, says=says, confidence=conf, score=round(score, 2), side=side,
                sigma_from_zero_gamma=None if sig is None else round(sig, 2), target=round(target, 2),
                range=[round(lo, 2), round(hi, 2)], day_type=day, factors=factors, path=path, cone=cone,
                session=dict(minutes=round(total), start_minute=round(m0), live=live,
                             open=o.isoformat(), close=c.isoformat()),
                ref=ref, expected_move=emd, cone_from="0dte" if rest else "daily")


def is_tie(raw, nd=2):
    """True when raw sits within 1e-9 (relative) of a rounding .5 boundary at nd decimals."""
    if raw is None:
        return False
    s = raw * 10 ** nd
    frac = s - math.floor(s)
    return abs(frac - 0.5) <= 1e-9 * max(1.0, abs(s))


def compare(mine, claim, trace):
    """List of (field, mine, claim, kind) where kind is 'mismatch' or 'tie'."""
    out = []
    if mine is None or claim is None:
        if mine is not claim and not (mine is None and claim is None):
            out.append(("result", mine is None and "null" or "result", claim is None and "null" or "result", "mismatch"))
        return out

    def num(field, a, b, raw=None):
        if a == b:
            return
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and raw is not None \
                and abs(a - b) <= 0.0100000001 and is_tie(raw):
            out.append((field, a, b, "tie"))
        else:
            out.append((field, a, b, "mismatch"))

    for k in ("bias", "says", "confidence", "side", "day_type"):
        if mine[k] != claim.get(k):
            out.append((k, mine[k], claim.get(k), "mismatch"))
    num("score", mine["score"], claim.get("score"), trace.get("score_unrounded"))
    s1, s2 = mine["sigma_from_zero_gamma"], claim.get("sigma_from_zero_gamma")
    if s1 != s2:
        out.append(("sigma_from_zero_gamma", s1, s2, "mismatch"))
    num("target", mine["target"], claim.get("target"), trace.get("target_unrounded"))
    cr = claim.get("range") or [None, None]
    num("range.lo", mine["range"][0], cr[0], trace.get("lo_unrounded"))
    num("range.hi", mine["range"][1], cr[1], trace.get("hi_unrounded"))
    cf = [[f.get("name"), f.get("score")] for f in claim.get("factors") or []]
    if [n for n, _ in mine["factors"]] != [n for n, _ in cf]:
        out.append(("factors.names", [n for n, _ in mine["factors"]], [n for n, _ in cf], "mismatch"))
    else:
        for i, ((n, a), (_, b)) in enumerate(zip(mine["factors"], cf)):
            num(f"factor[{n}]", a, b, trace["factor_raw"][i])
    lean = next((f.get("lean") for f in claim.get("factors") or [] if f.get("name") == "Charm flow"), None)
    if lean is not None and lean != trace.get("charm_lean"):              # counted 0, so the score cannot show its side
        out.append(("factor[Charm flow].lean", trace.get("charm_lean"), lean, "mismatch"))
    for key, raws in (("path", trace.get("path_raw")), ("cone", trace.get("cone_raw"))):
        mp, cp = mine[key], claim.get(key) or []
        if len(mp) != len(cp):
            out.append((key + ".len", len(mp), len(cp), "mismatch"))
            continue
        for i, (a, b) in enumerate(zip(mp, cp)):
            if list(a) == list(b):
                continue
            if a[0] != b[0]:
                out.append((f"{key}[{i}].minute", a[0], b[0], "mismatch"))
            for j in range(1, len(a)):
                rv = raws[i] if key == "path" else raws[i][j - 1]
                num(f"{key}[{i}].v{j}", a[j], b[j] if j < len(b) else None, rv)
    cs = claim.get("session") or {}
    for k in ("live", "minutes", "start_minute", "open", "close"):
        if mine["session"][k] != cs.get(k):
            out.append((f"session.{k}", mine["session"][k], cs.get(k), "mismatch"))
    for k in ("ref", "expected_move", "cone_from"):
        if k in claim and mine[k] != claim[k]:
            out.append((k, mine[k], claim[k], "mismatch"))
    return out


def default_root() -> Path:
    """The app's real data folder: through the admin share, since a Claude-run process sees a redirected LOCALAPPDATA."""
    unc = Path(f"//localhost/C$/Users/{os.environ.get('USERNAME', '')}/AppData/Local/gexsys")
    return unc if unc.is_dir() else Path(os.environ.get("LOCALAPPDATA", "")) / "gexsys"


def snapshots(root: Path, days: int, now: datetime):
    """(name, summary) for every saved snapshot of the last `days` days, every market and source."""
    first = (now - timedelta(days=days)).strftime("%Y%m%d")
    for folder in sorted(p for p in (root / "snapshots").glob("*-*") if p.is_dir()):    # not last_good_*.json
        for day in sorted(p for p in folder.iterdir() if p.is_dir() and p.name >= first):
            for f in sorted(day.glob("*.json")):
                if f.name.endswith(".chain.json"):
                    continue
                try:
                    s = json.loads(f.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(s, dict) and s.get("asof"):
                    yield f"{folder.name}/{day.name}/{f.name}", s


CLOCK_FREE = ("bias", "confidence", "score", "side", "sigma_from_zero_gamma", "target", "range", "day_type", "factors")


def shown_vs_engine(name: str, shown, engine_now) -> list[str]:
    """The page's Bias against the engine's for the same levels, in the fields the clock cannot move."""
    if shown is None or engine_now is None:
        return [] if shown is engine_now else [f"{name} shown: {'none' if shown is None else 'a result'} vs engine "
                                               f"{'none' if engine_now is None else 'a result'}"]
    return [f"{name} shown {k}: {shown.get(k)!r} vs engine {engine_now.get(k)!r}" for k in CLOCK_FREE
            if json.dumps(shown.get(k)) != json.dumps(engine_now.get(k))]


def check(items) -> tuple[int, list, list]:
    """items: (name, L, now, claim). Returns (count, mismatches, ties)."""
    n, bad, ties = 0, [], []
    for name, L, now, claim in items:
        n += 1
        tr = {}
        mine = bias(L, now, CFG, tr)
        for f, a, b, kind in compare(mine, claim, tr):
            (ties if kind == "tie" else bad).append(f"{name} {f}: recount {a!r} vs claim {b!r}")
    return n, bad, ties


def steps(rows) -> tuple[int, list]:
    """The direction in force, recounted a calculation at a time from the saved files: (count, mismatches). rows: (name,
    summary) of one folder and day in the order saved. The one before it had `was`; the score's own direction replaces
    it when it is a new session, when that one is over 2 hours old, or once it has been the same other one for 15 minutes."""
    n, bad, was = 0, [], None
    for name, s in rows:
        if s.get("status") == "UNAVAILABLE":
            continue
        if s.get("lean") and (was is None or was.get("capture") != "cloud"):      # a capture pulled later was not there then
            t, L = datetime.fromisoformat(s["asof"]), {k: v for k, v in s.items() if k != "lean"}
            day, says = t.astimezone(MC.NY).strftime("%Y-%m-%d"), bias(L, t)["says"]
            old, want = (was or {}).get("lean"), {"bias": says}
            if old and old["session"] == day and old["bias"] != says and t - datetime.fromisoformat(was["asof"]) <= timedelta(hours=2):
                b = old.get("beside")
                began = b["since"] if b and b["bias"] == says else s["asof"]
                if t - datetime.fromisoformat(began) < timedelta(minutes=15):
                    want = {"bias": old["bias"], "beside": {"bias": says, "since": began}}
            got = {k: v for k, v in s["lean"].items() if k != "session"}
            n += 1
            if got != want or s["lean"]["session"] != day:
                bad.append(f"{name} lean: recount {want!r} vs saved {s['lean']!r}")
        was = s
    return n, bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--root", type=Path, default=None)
    ap.add_argument("--days", type=int, default=3)
    a = ap.parse_args(argv)
    from gexsys import bias as engine                  # the claim only: never used by the recount
    items, shown_bad = [], []
    try:
        with urllib.request.urlopen(a.url + "/api/all", timeout=20) as f:
            for w in json.load(f).get("workers") or []:
                r = w.get("result") or {}
                L = r.get("mapped") or r.get("summary")
                if L and r.get("computed_at"):
                    t, name = datetime.fromisoformat(r["computed_at"]), f"live {w.get('market')}"
                    claim = engine.compute(L, t)
                    shown_bad += shown_vs_engine(name, r.get("bias"), claim)
                    items.append((name, L, t, claim))
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"live: the app does not answer at {a.url} ({getattr(e, 'reason', e)}); snapshots only")
    root = a.root or default_root()
    now = datetime.now(timezone.utc)
    held, runs = 0, {}
    if (root / "snapshots").is_dir():
        for name, s in snapshots(root, a.days, now):
            t = datetime.fromisoformat(s["asof"])
            items.append((name, s, t, engine.compute(s, t)))
            runs.setdefault(name.rsplit("/", 1)[0], []).append((name, s))
    for rows in runs.values():
        k, wrong = steps(rows)
        held, shown_bad = held + k, shown_bad + wrong
    if not items:
        print("SKIP: no live answer and no saved snapshot")
        return 0
    n, bad, ties = check(items)
    bad = shown_bad + bad
    for b in bad[:60]:
        print("MISMATCH", b)
    for t in ties[:20]:
        print("TIE", t)
    print(f"{n} Bias reading(s), {sum(1 for i in items if i[0].startswith('live'))} live, {held} direction(s) in force: "
          + ("ALL MATCH" if not bad and not ties else f"{len(bad)} MISMATCH, {len(ties)} rounding tie(s)"))
    return 1 if bad or ties else 0


if __name__ == "__main__":
    sys.exit(main())
