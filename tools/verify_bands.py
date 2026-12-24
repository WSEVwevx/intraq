"""The level bands recounted with independent code (the recount, tools/bands_recount.py, was written by the
verifier from docs/METHODOLOGY.md 4f alone, 20 Dec 2026):

    python tools/verify_bands.py [--root <gexsys folder>] [--n 1]           the newest bands-v2 Tradier rows, per market
    python tools/verify_bands.py --replay 20261218 --at 15:30 [--market NQ]  a saved session pass on today's code
                                 (--replay newest --at last: the newest saved session's last pass, as tools/check.py)
    add --dump <folder> to write each pass's inputs and claim as JSON

Shares only the raw inputs with gexsys/bands.py: the calculation, rebuilt from the saved Tradier answers by the app's
own provider and pipeline at the row's asof (as tools/replay_recount.py; its key levels must equal the saved
snapshot's, else the row was made by older code and is a SKIP), the OCC files (occ_cache/raw) and the saved snapshots. The
recount (tools/bands_recount.py: numpy, the standard library and the exchange calendar only, never gexsys/bands.py) reads
those files itself, draws every pass again and compares with the row. A live row's inputs_by must also be at or after
the last saved answer of its pass. --replay makes the claim with today's gexsys.bands.compute: the session's earlier
passes (every --every-th) are replayed first into a temporary snapshot folder, which then holds the ETF ratios.
Tolerance, fixed before running: seed, counts and strike levels exact; ZG and flip relative 1e-6; the held shares
relative 1e-9.
Prints ALL MATCH, or each mismatch; SKIP when there is no bands-v2 row (or no saved answers) to recount.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gexsys import marketcal  # noqa: E402  (the exchange calendar; the harness below also uses the app to rebuild)

MARKETS = {"NQ": ("NDX", "free_nq.json"), "ES": ("SPX", "free_es.json")}
BASE = r"\\localhost\C$\Users\justf\AppData\Local\gexsys"


# ------------------------------------------------------------------------------- the harness: the app rebuilds inputs
class _NoWait:
    def wait(self):
        return None


def _clock_at(t: datetime):
    """A provider clock that gives back exactly t (a float timestamp can miss the microsecond)."""
    ts = t.timestamp()
    for d in (0.0, 1e-7, -1e-7, 2e-7, -2e-7, 4e-7, -4e-7):
        if datetime.fromtimestamp(ts + d, timezone.utc) == t:
            return lambda: ts + d
    raise ValueError(f"no timestamp gives back {t.isoformat()}")


def _starts(raw_root: Path, sym: str, asof: datetime, since: datetime = None):
    """The day's answers and pass starts; since: only what a pass from then on can use (tradier_replay.load)."""
    from gexsys.providers.tradier_replay import load
    folder = raw_root / sym / asof.astimezone(marketcal.NY).strftime("%Y%m%d")
    if not folder.is_dir():
        return None, []
    calls, starts = load(folder, since=since)
    return calls, sorted(t for t, s in starts if s.split(",")[0] == sym)


def _night_move(fwd: dict) -> dict:
    """What gexsys.basis.futures_implied gave a live pass, from its saved snapshot (`forward`). Overnight NDX's options do
    not trade and NQ is priced at the futures' newest bar, which came 10 minutes late: asked again now, Yahoo gives a
    later bar and another price, so every NQ pass after the close was a skip that blamed older code (22 Dec 2026)."""
    if not fwd.get("moved_at") or not fwd.get("moved_futures") or not fwd.get("moved_basis"):
        return {"why": "this pass was not priced on the futures"}
    price = fwd["moved_futures"] / fwd["moved_basis"]
    if abs(price / fwd["reference"] - 1) > 1e-12:
        raise ValueError(f"the saved reference {fwd['reference']} is not the futures {fwd['moved_futures']} / {fwd['moved_basis']}")
    return {"price": price, "time": datetime.fromisoformat(fwd["moved_at"]), "futures": fwd["moved_futures"],
            "basis": fwd["moved_basis"], "interest": fwd.get("moved_interest", 1.0), "label": fwd["reference_source"]}


def _yahoo_close(saved: dict, sym: str):
    """Yahoo's close as the live pass had it, for the index between the close and Tradier posting its own
    (providers/tradier.py index_reference): its answer is not among Tradier's saved files, and without it the rebuild was
    priced at Tradier's rougher value and blamed older code (23 Dec 2026, 5:02 PM ET). None when the pass did not use it."""
    fwd = saved.get("forward") or {}
    if not fwd.get("quoted_price") or not any(f"{sym} outside cash hours: Yahoo's close" in w for w in saved.get("warnings") or ()):
        return None
    at = marketcal.last_close(datetime.fromisoformat(saved["asof"]))
    return lambda symbol: (fwd["quoted_price"], at) if symbol == sym else None


def run_pass(market: str, calls: dict, starts: list, t0: datetime, clock_at: datetime, store_dir: Path, fwd: dict = None,
             yahoo=None):
    """One pass through the app's own pipeline from the saved answers in [t0, next start): (res, snap, cfg, summary).
    `fwd`: the live pass's saved `forward`, for the futures price it used overnight."""
    from unittest import mock

    from gexsys import bands, config as gconfig, pipeline
    from gexsys.providers import tradier
    from gexsys.providers.tradier_replay import Opener
    from gexsys.storage import SnapshotStore
    i = starts.index(t0)
    t1 = starts[i + 1] if i + 1 < len(starts) else datetime.max.replace(tzinfo=timezone.utc)
    cfg = gconfig.load(ROOT / "configs" / MARKETS[market][1])
    op = Opener(calls, t0, t1, faithful=True)
    p = tradier.TradierProvider(token="replay", opener=op, clock=_clock_at(clock_at), limiter=_NoWait(), yahoo=yahoo)
    p.sleep = lambda s: None
    with bands._LOCK:
        bands._INPUTS.pop((market, "tradier"), None)
    with mock.patch("gexsys.basis.futures_implied", lambda *a: _night_move(fwd)) if fwd is not None else contextlib.nullcontext():
        pipeline.run_once(cfg, p, store=SnapshotStore(str(store_dir)), futures_ref=(None, None))
    with bands._LOCK:
        inp = bands._INPUTS.pop((market, "tradier"), None)
    if inp is None:
        raise RuntimeError("the replayed pass made no calculation")
    # the last answer this pass itself read (its window also holds answers of other parts, e.g. the tape's timesales)
    last = max((x[0] for k in op.seen for x in calls[k] if t0 <= x[0] < t1), default=t0)
    return inp["res"], inp["snap"], inp["cfg"], inp["summary"], last


def inputs(market: str, res, snap, cfg, summary, folders: dict) -> dict:
    """The calculation as plain data: what METHODOLOGY 4f names as a pass's inputs, nothing computed by the bands."""
    from gexsys.models import OptionType
    ex = summary.get("extras") or {}
    rows = []
    for r in res.rows:
        c = r.contract
        rows.append({"root": c.root, "type": "C" if c.option_type == OptionType.CALL else "P",
                     "strike": c.strike, "level_strike": c.level_strike, "expiry": c.expiration.isoformat(),
                     "multiplier": c.multiplier, "oi": c.open_interest, "sign": r.sign, "iv": r.iv,
                     "t_years": r.t_years, "dte": r.dte, "exposure": r.exposure,
                     "carry": list(r.carry) if r.carry is not None else None, "iv_source": r.iv_source,
                     "bid": c.bid, "ask": c.ask, "greeks_time": c.greeks_time.isoformat() if c.greeks_time else None,
                     "vendor_iv": c.vendor_iv, "contract_iv": c.iv, "div_yield": c.div_yield,
                     "etf_quote": list(c.etf_quote) if c.etf_quote is not None else None})
    fits = [{"root": f["root"], "expiry": f["expiry"], "forward": f["forward"], "df": f["df"]}
            for f in (res.forward or {}).get("fits") or []]
    return {"market": market, "chain": snap.source, "asof": res.asof.isoformat(), "S": res.spot, "unit": cfg.unit,
            "grid_pct": cfg.grid_pct, "grid_steps": cfg.grid_steps, "min_profile_coverage": cfg.min_profile_coverage,
            "rate": snap.rate, "div_yield": snap.div_yield, "futures": snap.source_kind.value == "FUT",
            "etf_ratio": snap.etf_ratio, "fits": fits, "nearest_expiration": (ex.get("nearest") or {}).get("expiration"),
            "sigma": (ex.get("expected_move") or {}).get("daily_points"),
            "points": _levels_of(summary), "largest": _levels_of(_largest(summary)), "rows": rows, **folders}


def _levels_of(summary: dict) -> dict:
    from gexsys.session import key_levels
    return {k: v for k, v in key_levels(summary).items() if k != "regime"}


def _largest(summary: dict) -> dict:
    """The summary with each wall at the largest strike, before gexsys/steady.py held it: what one pass alone gives."""
    return {**summary, **{k: {**summary[k], "price": summary[k].get("top", summary[k]["price"])}
                          for k in ("call_wall", "put_wall") if summary.get(k)}}


def _saved(snaps: Path, market: str, asof: datetime):
    f = snaps / f"{market}-TRADIER" / asof.astimezone(timezone.utc).strftime("%Y%m%d") / \
        (asof.astimezone(timezone.utc).strftime("%H%M%S_%f") + ".json")
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None


def live_rows(root: Path, market: str, n: int) -> list[dict]:
    """The newest n bands-v2 rows of this market's Tradier chain."""
    folder = root / "bands" / f"{market}-tradier"
    out = []
    for f in sorted(folder.glob("*.jsonl"), reverse=True) if folder.is_dir() else []:
        for line in reversed(f.read_text(encoding="utf-8").splitlines()):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("version") == "bands-v2" and r.get("status") == "ok":
                out.append(r)
                if len(out) >= n:
                    return out
    return out


# ------------------------------------------------------------------------------------- the recount (the verifier's)
try:                                             # tools/bands_recount.py: 4f alone, never gexsys/bands.py
    from bands_recount import compare, recount  # noqa: E402
except ImportError:                              # no numpy (GitHub's test runner): the bands are local only
    def recount(inp: dict) -> dict:
        raise RuntimeError("numpy is not installed: the bands recount needs it")

    compare = None


# ------------------------------------------------------------------------------------------------------- the runs
def check_live(root: Path, market: str, n: int, dump) -> tuple[int, int, int]:
    sym = MARKETS[market][0]
    rows = live_rows(root, market, n)
    if not rows:
        print(f"SKIP {market}: no bands-v2 row on the Tradier chain yet")
        return 0, 0, 1
    good = bad = 0
    for row in rows:
        asof = datetime.fromisoformat(row["asof"])
        calls, starts = _starts(root / "tradier_raw", sym, asof, since=asof)
        t0 = next((t for t in starts if asof <= t <= asof + timedelta(seconds=30)), None)
        if t0 is None:
            print(f"SKIP {market} {row['asof']}: no saved Tradier answers for this pass")
            continue
        saved = _saved(root / "snapshots", market, asof)
        if saved is None:
            print(f"SKIP {market} {row['asof']}: this pass has no saved snapshot to rebuild it from")
            continue
        with tempfile.TemporaryDirectory(prefix="verify_bands_") as tmp:
            res, snap, cfg, summary, last = run_pass(market, calls, starts, t0, asof, Path(tmp) / "snapshots",
                                                     saved.get("forward") or {}, _yahoo_close(saved, sym))
        if res.asof != asof or _levels_of(_largest(saved)) != _levels_of(_largest(summary)):
            # today's engine does not rebuild the pass: the app's code then was older (it keeps its code until the
            # restart after the close; 18 Dec 2026 12:29 and 12:45 PM CT ES passes, before 235c15c changed the smile)
            print(f"SKIP {market} {row['asof']}: its calculation does not rebuild on today's code (the key levels differ "
                  f"from the saved snapshot: made by older code, or from an input that was not saved), so its bands "
                  f"cannot be recounted")
            continue
        # the saved calculation, not the rebuilt one: the expected move and a held wall come from passes before this one,
        # which the empty folder does not have (23 Dec 2026: every pass after the close differed, by the session's move)
        inp = inputs(market, res, snap, cfg, saved, {"occ_raw": str(root / "occ_cache" / "raw"),
                                                     "price_snapshots": str(root / "snapshots"),
                                                     "ratio_snapshots": str(root / "snapshots")})
        problems = compare(row, recount(inp))
        if row.get("inputs_by") is None or datetime.fromisoformat(row["inputs_by"]) < last:
            problems.append(f"inputs_by {row.get('inputs_by')} is before the pass's last saved answer {last.isoformat()}")
        _dump(dump, market, inp, row)
        _report(market, row, problems)
        good += not problems
        bad += bool(problems)
    return good, bad, int(not good and not bad)


def _session_days(raw_root: Path, sym: str, day: str) -> list[str]:
    """The ET day folders to try: the one named, or with "newest" every folder holding a file saved in cash hours
    (file names start with the ET time of the call), newest first."""
    if day != "newest":
        return [day]
    folder = raw_root / sym
    days = sorted((d.name for d in folder.iterdir() if d.name.isdigit()), reverse=True) if folder.is_dir() else []
    return [d for d in days if any("093000" <= f.name[:6] <= "160000" for f in (folder / d).glob("*.gz"))]


def check_replay(root: Path, market: str, day: str, at: str, every: int, dump) -> tuple[int, int, int]:
    from gexsys import bands
    sym = MARKETS[market][0]
    t0 = None
    for d in _session_days(root / "tradier_raw", sym, day):
        noon = datetime.strptime(d + "12", "%Y%m%d%H").replace(tzinfo=marketcal.NY)
        calls, starts = _starts(root / "tradier_raw", sym, noon)
        rth = [t for t in starts if marketcal.session_state(t) == "RTH"]
        if at == "last":
            t0 = rth[-1] if rth else None
        else:
            target = datetime.strptime(d + at.replace(":", ""), "%Y%m%d%H%M%S" if at.count(":") == 2 else "%Y%m%d%H%M")
            t0 = next((t for t in rth if t >= target.replace(tzinfo=marketcal.NY)), None)
        if t0 is not None:
            break
    if t0 is None:
        print(f"SKIP {market}: no saved session pass at or after {at} ET on {day}")
        return 0, 0, 1
    with tempfile.TemporaryDirectory(prefix="verify_bands_") as tmp:
        snaps = Path(tmp) / "snapshots"
        before = rth[:rth.index(t0)][::max(1, every)]
        for t in before:                                  # the session's earlier passes: their saved ETF ratios
            run_pass(market, calls, starts, t, t, snaps)
        res, snap, cfg, summary, _ = run_pass(market, calls, starts, t0, t0, snaps)
        occ = root / "occ_cache" / "raw"
        claim = bands.compute(res, snap, cfg, summary, market,
                              oi_hist=bands.oi_history(occ, root / "snapshots", market, sym, res.asof),
                              ratio_range=bands.ratio_range(snaps, market, "tradier", res.asof, snap.etf_ratio))
        claim.pop("seconds", None)
        inp = inputs(market, res, snap, cfg, summary, {"occ_raw": str(occ), "price_snapshots": str(root / "snapshots"),
                                                       "ratio_snapshots": str(snaps)})
        _dump(dump, market, inp, claim, ratio_snaps=snaps)
        problems = compare(claim, recount(inp))
    _report(market, claim, problems, f" (replayed, {len(before)} earlier passes)")
    return int(not problems), int(bool(problems)), 0


def _dump(dump, market: str, inp: dict, claim: dict, ratio_snaps: Path = None) -> None:
    if not dump:
        return
    import shutil
    d = Path(dump)
    d.mkdir(parents=True, exist_ok=True)
    stem = f"{market}_{datetime.fromisoformat(inp['asof']).strftime('%Y%m%dT%H%M%S')}"
    if ratio_snaps is not None:                          # keep the replayed snapshots the ratios came from
        keep = d / f"{stem}_snapshots"
        shutil.rmtree(keep, ignore_errors=True)
        shutil.copytree(ratio_snaps, keep)
        inp = dict(inp, ratio_snapshots=str(keep))
    (d / f"{stem}_inputs.json").write_text(json.dumps(inp), encoding="utf-8")
    (d / f"{stem}_claim.json").write_text(json.dumps(claim, indent=1), encoding="utf-8")


def _report(market: str, row: dict, problems: list, note: str = "") -> None:
    et = datetime.fromisoformat(row["asof"]).astimezone(marketcal.NY).strftime("%d %b %I:%M:%S %p ET")
    if problems:
        print(f"MISMATCH {market} {et}{note}: {len(problems)} difference(s)")
        for p in problems[:40]:
            print("   ", p)
    else:
        print(f"OK {market} {et}{note}: seed, counts and {len(row.get('levels') or {})} levels match")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=BASE)
    ap.add_argument("--n", type=int, default=1, help="live rows per market")
    ap.add_argument("--market", default="both", choices=("NQ", "ES", "both"))
    ap.add_argument("--replay", help="ET day folder, YYYYMMDD, or newest: a saved session pass on today's code")
    ap.add_argument("--at", default="15:30", help="with --replay: the first pass at or after this ET time, or last")
    ap.add_argument("--every", type=int, default=10, help="with --replay: every n-th earlier pass is replayed first")
    ap.add_argument("--dump", help="write each pass's inputs and claim here")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(errors="replace")
    root = Path(a.root)
    good = bad = skip = 0
    for m in (("NQ", "ES") if a.market == "both" else (a.market,)):
        try:
            g, b, s = (check_replay(root, m, a.replay, a.at, a.every, a.dump) if a.replay else
                       check_live(root, m, a.n, a.dump))
        except Exception as e:                    # noqa: BLE001 - a pass that cannot be rebuilt is a failure, shown
            print(f"MISMATCH {m}: could not recount: {type(e).__name__}: {e}")
            g, b, s = 0, 1, 0
        good, bad, skip = good + g, bad + b, skip + s
    if bad:
        print(f"{bad} MISMATCH(ES), {good} match")
        return 1
    if not good:
        print("SKIP no bands-v2 pass to recount yet")
        return 0
    print(f"ALL MATCH ({good} pass{'es' if good != 1 else ''})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
