"""Who bought, who sold: the dealer-sign test (studies/positioning_v2.json, written before any result; v1 could never
qualify and stays with its files in flow/). Local only: it reads Tradier's saved responses (never public).

The levels assume dealers own the calls and are short the puts. Every trade near the money arrives with the bid and ask it
met (gexpro/trade_stream.py): above the middle a customer bought, below it a customer sold, and the market maker holds the
other side.
  live     the count so far today, and the dealer gamma it adds: sum (-N_c) x gamma_c x multiplier_c x scale over the newest
           pass's contracts (gexsys/why.py keeps it). Shown beside the assumed gamma; no level or regime uses it.
  the test, for each session whose tape is final (gexpro/tradier_tape.py), per market:
  1. the 11:00 AM ET pass: the last calculation pass that ends at or before 11:00, rebuilt from the saved responses
     through the Tradier provider and gexsys/engine.py compute, after the passes whose later expiries it still held; its
     net must equal the saved snapshot's within 1e-9 relative, else the session is excluded and named;
  2. N_c = customers' buys - sells from the open to 11:00, in index contracts (a QQQ or SPY contract is 1 / ETF ratio);
  3. GEX_adj = GEX_OI + sum (-N_c) x gamma_c x multiplier_c x scale, and walls from the engine's own rule on each;
  4. the afternoon from the index quotes saved with each pass, 11:00 to the close (index points).
A session qualifies when >= 80% of the tape's 0-7 DTE volume within 5% of the 11:00 spot has a side.
Measures M1 (Spearman of net GEX vs range / EM, Fisher z, adjusted - OI) and M2 (walls held, adjusted - OI): one
confirmatory test at 60 qualifying sessions (31-60 the test half), Holm at 0.05; before that descriptive, "unproven".
Results per session are written once, when the session's tape is final, to <base>/flow/v2/<day>_<market>.json.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import random
import threading
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import parse_qsl, urlsplit

from gexsys import atomic, config as gconfig, engine, levels, marketcal, why as why_moved
from gexsys.helper import here, once
from gexsys.models import ChainSnapshot, OptionType
from gexsys.normalize import normalize
from gexsys.providers import tradier, tradier_raw
from gexsys.providers.tradier_replay import Opener, load

from .trade_stream import load_counts

log = logging.getLogger("gexpro.flow_study")

ROOT = Path(__file__).resolve().parents[1]
DEFINITION = ROOT / "studies" / "positioning_v2.json"
START = date(2026, 12, 24)            # the first session v2 counts
CUTOFF = dtime(11, 0)
MARKETS = (("NQ", "NDX", "free_nq.json"), ("ES", "SPX", "free_es.json"))
NEAR, NEAR_DTE, QUALIFY = 0.05, 7.0, 0.80
NET_TOL = 1e-9
MAX_PASS_AGE = timedelta(minutes=5)   # the pass ends within 5 minutes before 11:00 (and starts after the open)
EVERY_S = 10 * 60
SETTLE = timedelta(minutes=2)         # after the close the stream's last minute is on the disk


def definition() -> tuple[dict, str]:
    raw = DEFINITION.read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()[:12]


def rules() -> str:
    """A mark of the code on the disk that makes a calculation, and of this study's."""
    return hashlib.sha256(b"".join(f.read_bytes() for f in (*sorted((ROOT / "gexsys").rglob("*.py")), Path(__file__)))).hexdigest()


RULES = rules()                       # of the code that runs, not of files changed since


# ---------------------------------------------------------------- reading the saved responses
def day_folders(raw_root: Path, under: str, d: date) -> list[Path]:
    """The ET-day folders that may hold day d's responses: d's own (index quotes) and every one until Tradier stops
    serving its trades, TAPE_DAYS sessions on (a tape is fetched on any night of that window). Three calendar days until
    22 Dec 2026: 14 Dec's trades were fetched on 18 and 19 Dec, so none was read and the result said 0% classified."""
    from .tradier_tape import TAPE_DAYS, next_session
    last = d
    for _ in range(TAPE_DAYS):
        last = next_session(last)
    out = [raw_root / under / (d + timedelta(days=i)).strftime("%Y%m%d") for i in range((last - d).days + 1)]
    return [f for f in out if f.is_dir()]


def unread(row: dict, tape_state: dict) -> bool:
    """A saved result that read no trade of a day whose trades are on this PC: a failed read, not a result (14 Dec 2026).
    It is worked out again, once; every other result is written once and kept."""
    tape = (tape_state.get("days") or {}).get(row.get("session")) or {}
    return bool(tape.get("done")) and not any((row.get("counts") or {"": 1}).values()) and not row.get("again")


def read_day(raw_root: Path, under: str, d: date, cutoff: datetime) -> dict:
    """{"ticks": {symbol: [(t, price, size)]} of d's trade
    window up to the cutoff, "index": [(t, last)] for the whole of d}. Times: epoch seconds."""
    first, last = (x.strftime("%Y-%m-%d %H:%M") for x in marketcal.option_trade_window(d))
    parts: dict = {}                                            # {symbol: {(start, end): trades}}
    index: list = []
    c = cutoff.timestamp()
    folders = day_folders(raw_root, under, d)
    for i, folder in enumerate(folders):
        for f in sorted(folder.glob("*.gz")):
            try:
                head, body = tradier_raw.read(f)
                if body is None and head.get("same_as"):
                    body = tradier_raw.read(folder / head["same_as"])[1]
            except Exception:              # noqa: BLE001 - unreadable: skipped (the archive flags it)
                continue
            if body is None or head.get("status") != 200:
                continue
            path, params = head.get("path"), head.get("params") or {}
            t = datetime.fromisoformat(head["fetched_at"]).timestamp()
            if path == "/markets/timesales":
                a, b = params.get("start") or "", params.get("end") or ""
                if params.get("interval") != "tick" or not first <= a < b <= last:
                    continue
                data = json.loads(body)
                rows = ((data.get("series") or {}) if isinstance(data.get("series"), dict) else {}).get("data") or []
                rows = rows if isinstance(rows, list) else [rows]
                got = [(x["timestamp"] / 1000.0, float(x["price"]), float(x.get("volume") or 0)) for x in rows
                       if x.get("timestamp") is not None and x.get("price") is not None and x["timestamp"] / 1000.0 < c]
                own = parts.setdefault(params.get("symbol"), {})
                if (a, b) not in own or len(got) > len(own[a, b]):         # a settled refetch is complete: the longer wins
                    own[a, b] = got
                continue
            if i:                                               # the index quotes: day d's own folder only
                continue
            if path == "/markets/quotes" and params.get("symbols", "").split(",")[0] == under:
                q = ((json.loads(body).get("quotes") or {}).get("quote"))
                q = q[0] if isinstance(q, list) else q
                if q and q.get("last") is not None:
                    index.append((t, float(q["last"])))
    index.sort()
    ticks = {s: sorted(t) for s, own in parts.items() if (t := join_parts(own, first, last)) is not None}
    return {"ticks": ticks, "index": index}


def join_parts(own: dict, first: str, last: str) -> Optional[list]:
    """One contract's trades of a day from {(start, end): trades}: the whole day's answer, or the parts it was fetched in
    where one answer would have been too big (gexpro/tradier_tape.py _trades); None when they do not cover the day. A try
    that stopped half way leaves parts with other borders: any unbroken row of parts will do."""
    by = {first: None}                                          # a border reached: the part that ends there
    for a, b in sorted(own):
        if a in by and b not in by:
            by[b] = (a, b)
    if last not in by:
        return None
    out, part = [], by[last]
    while part:
        out += own[part]
        part = by[part[0]]
    return out


def cause(row: dict, tape_state: dict) -> Optional[str]:
    """A non-qualifying row's reason, or the cause when the tape knows it: a day with no chain (a refused key) is
    named as such, not by its symptom (no 11:00 AM pass)."""
    tape = (tape_state.get("days") or {}).get(row.get("session")) or {}
    if not row.get("qualifies") and tape.get("status") == "no chain" and tape.get("why"):
        return tape["why"]
    return row.get("why")


# ---------------------------------------------------------------- the 11:00 pass
def pass_at(folder: Path, under: str, cutoff: datetime, cfg,
            when: Callable[[datetime], Optional[datetime]] = lambda t0: None
            ) -> tuple[Optional[engine.GexResult], str, Optional[tuple]]:
    """(result, why, (start, end)): the last pass whose next pass starts at or before the cutoff (so every response
    of it was fetched before the cutoff), rebuilt through the provider and the engine, dated when(start) if given (the
    saved snapshot's as-of time: the live pass took its clock just before its first response, and a rebuild dated at
    that response, 0.8 s later, gave a net 6e-7 off, so every session would have failed the 1e-9 check; 12 Dec 2026).
    The passes whose expiries it still held are made before it (as_live)."""
    until, since = cutoff.astimezone(marketcal.NY).strftime("%H%M%S"), cutoff - 3 * MAX_PASS_AGE
    calls, starts = load(folder, until=until, since=since)
    st = sorted(t for t, s in starts if s.split(",")[0] == under)
    open_ = marketcal.rth_open_dt(cutoff.astimezone(marketcal.NY).date())
    ok = [(a, b) for a, b in zip(st, st[1:]) if b <= cutoff and a >= open_ and cutoff - b <= MAX_PASS_AGE]
    if not ok:
        return None, "no complete calculation pass was saved between 10:55 and 11:00 AM ET", None
    t0, t1 = ok[-1]
    spans = held_from(chain_times(calls), st, t0, t1)
    if spans[0][0] < since:                    # a pass that ran long: the answers were not all kept
        calls, _ = load(folder, until=until, since=spans[0][0])
    try:
        snap = as_live(calls, spans, under, cfg, when)
    except Exception as e:                 # noqa: BLE001 - named, never hidden
        return None, f"the 11:00 AM ET pass could not be rebuilt: {type(e).__name__}", (t0, t1)
    snap = normalize(snap)                     # as gexsys/pipeline.py run_once, before the engine
    if snap.fetched_at > cutoff:
        return None, "the rebuilt pass is dated after 11:00 AM ET", (t0, t1)
    res = engine.compute(snap, cfg, snap.fetched_at)
    return res, "", (t0, t1)


def chain_times(calls: dict) -> dict:
    """{(symbol, expiration): [when each good answer for its options was saved]} of load()'s calls."""
    out = {}
    for k, answers in calls.items():
        path, _, params = k.partition("?")
        if path == "/markets/options/chains":
            p = dict(parse_qsl(params))
            out[p["symbol"], p["expiration"]] = [x[0] for x in answers if x[3] in (None, 200)]
    return out


def held_from(times: dict, st: list, t0: datetime, t1: datetime) -> list[tuple]:
    """[(start, end)] of the pass from t0 to t1 and of those before it, back to the one that asked for the oldest expiry it still held."""
    last = [max((t for t in v if t < t1), default=t0) for v in times.values()]
    oldest = min((t for t in last if t > t0 - timedelta(seconds=tradier.FAR_KEEP_S)), default=t0)
    return [(a, b) for a, b in zip(st, st[1:]) if oldest < b <= t1]


def as_live(calls: dict, spans: list, under: str, cfg, when: Callable, run: Optional[Callable] = None) -> ChainSnapshot:
    """The chain of the last of these passes, made after the others on one provider. The app asks for a few of the later expiries on
    each pass and holds the rest, each at the price of the pass that asked for it (since 27 Dec 2026). Made alone, the pass asked for
    all of them and gave them its own price: 28 Dec 2026 was refused for NQ and ES. So each pass here asks again for exactly those that
    the live one got an answer for; left to the provider's own turns, which begin with the first pass here, it would ask for others.
    One that lost an expiry up to NEAR_DTE days out fails here too: the app kept none of the later ones it had asked for with it.
    run(provider, pass): what each pass is made with and what is given back of the last one, if not its chain alone (tools/verify_bands.py)."""
    times, now = chain_times(calls), {}

    def got(of: tuple) -> bool:
        return any(now["span"][0] <= t < now["span"][1] for t in times.get(of, ()))

    def near(d: str) -> bool:
        return (date.fromisoformat(d) - datetime.fromtimestamp(now["at"], marketcal.NY).date()).days <= tradier.NEAR_DTE

    def answer(req, timeout=None):
        q = dict(parse_qsl(urlsplit(req.full_url).query))
        of = q.get("symbol"), q.get("expiration")
        if of[1] and not got(of) and (of in p._far or now["span"] == spans[-1] or near(of[1])):
            raise OSError("no answer was saved")           # nor had the app one: it kept what it held, or did without the ETF
        return Opener(calls, *now["span"])(req, timeout)

    p = tradier.TradierProvider(token="replay", opener=answer, clock=lambda: now["at"],
                                limiter=type("L", (), {"wait": lambda self: None})())
    p.retry_wait_s = ()                                    # nothing to wait for: all the answers there are, are saved
    p._early = lambda sym, _: {d for s, d in times if s == sym and got((s, d))}
    for span in spans:
        now.update(span=span, at=(when(span[0]) or span[0]).timestamp())
        try:
            snap = run(p, span) if run else p.fetch_snapshot(under, cfg.max_dte, cfg.include_0dte)
        except Exception:                                  # noqa: BLE001 - one of the others failed, as it did live: the check on the net decides
            if span == spans[-1]:
                raise
    return snap


def saved_between(snap_root: Path, market: str, lo: datetime, hi: datetime) -> list[tuple[datetime, dict]]:
    """[(as of, the calculation)] of the calculations on Tradier's chain saved as of lo to hi, oldest first. A file is named by that time in
    UTC (gexsys/storage.py): only these are read, not the whole day for every pass."""
    a, b = (f"{x.astimezone(timezone.utc):%Y%m%d%H%M%S_%f}" for x in (lo, hi))
    out = []
    for day in sorted({a[:8], b[:8]}):
        folder = snap_root / f"{market}-TRADIER" / day
        for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
            if f.name.endswith(".chain.json") or not a <= day + f.name[:13] <= b:
                continue
            try:
                s = json.loads(f.read_text(encoding="utf-8"))
                t = datetime.fromisoformat(s["asof"])
            except (OSError, ValueError, KeyError):
                continue
            if s.get("chain") == "tradier" and not s.get("backup"):
                out.append((t, s))
    return out


def saved_asof(snap_root: Path, market: str, t0: datetime) -> Optional[datetime]:
    """The as-of time of the saved Tradier snapshot of the pass whose first response was saved at t0: the latest
    as-of from 30 s before t0 to 1 s after (passes in the session are about a minute apart)."""
    return max((t for t, _ in saved_between(snap_root, market, t0 - timedelta(seconds=30), t0 + timedelta(seconds=1))), default=None)


def saved_pass(snap_root: Path, market: str, asof: datetime) -> tuple[Optional[float], Optional[float]]:
    """(net, the session's expected move) of the saved Tradier snapshot of the same pass (same asof, within 1 s)."""
    for _, s in saved_between(snap_root, market, asof - timedelta(seconds=1), asof + timedelta(seconds=1)):
        return s.get("net"), ((s.get("extras") or {}).get("expected_move") or {}).get("daily_points")
    return None, None


def walls(by_strike: dict, spot: float, side_filter: bool = True) -> dict:
    """gexsys/levels.py's rule on {strike: {"call", "put"}}: the largest |call| (|put|) exposure strike, at or above
    (at or below) spot when side_filter. Equal to levels.summarize's walls (tests/test_flow.py checks it)."""
    out = {}
    for side, above, key in (("call", True, "call_wall"), ("put", False, "put_wall")):
        c = [(float(k), v[side]) for k, v in by_strike.items() if v[side] != 0]
        if side_filter:
            c = [(k, v) for k, v in c if (k >= spot if above else k <= spot)]
        out[key] = max(c, key=lambda kv: abs(kv[1]))[0] if c else None
    return out


def scale_ok(res: engine.GexResult) -> bool:
    """Every row's exposure is sign x OI x gamma x multiplier x the unit scale at the result's spot (1e-9 rel)."""
    s = engine.unit_scale(res.unit, res.spot)
    return all(abs(r.exposure - r.sign * r.contract.open_interest * r.gamma * r.contract.multiplier * s)
               <= 1e-9 * max(1.0, abs(r.exposure)) for r in res.rows)


# ---------------------------------------------------------------- part 1, the same day: the 11:00 pass
def capture_pass(raw_root: Path, snap_root: Path, d: date, market: str, under: str, cfg) -> dict:
    """The 11:00 AM ET pass, rebuilt by the code that made the day's snapshots (run the same day, after 11:00) and
    checked against the saved snapshot; kept per contract so the later flow step needs no engine at all."""
    out = {"session": d.isoformat(), "market": market}
    cut, close = datetime.combine(d, CUTOFF, marketcal.NY), marketcal.rth_close_dt(d)
    if close <= cut:
        return dict(out, why="an early close at or before 11:00 AM ET")
    folder = raw_root / under / d.strftime("%Y%m%d")
    if not folder.is_dir():
        return dict(out, why="no Tradier response was saved that day")
    res, why, span = pass_at(folder, under, cut, cfg, when=lambda t0: saved_asof(snap_root, market, t0))
    if res is None:
        return dict(out, why=why)
    out.update(start=span[0].isoformat(), end=span[1].isoformat(), asof=res.asof.isoformat())
    if not res.rows or res.status == "UNAVAILABLE":
        return dict(out, why="the 11:00 AM ET pass has no usable contracts")
    if not scale_ok(res):
        return dict(out, why="the engine's exposures do not follow its own unit rule at this pass")
    sv, em = saved_pass(snap_root, market, res.asof)
    if sv is None:
        return dict(out, why="no saved snapshot of the 11:00 AM ET pass to check the rebuild against")
    if abs(res.totals["net"] - sv) > NET_TOL * max(1.0, abs(sv)):
        return dict(out, why=f"the rebuilt net {res.totals['net']:.6g} differs from the saved {sv:.6g}")
    return pass_dict(out, res, sv, em)


def pass_dict(out: dict, res: engine.GexResult, saved: Optional[float], em: Optional[float]) -> dict:
    """What part 2 needs from a checked pass: per contract [symbol, level strike, side, strike, dte, gamma,
    multiplier, exposure], per strike call and put exposure, and the OI-only walls from levels.summarize."""
    summ = levels.summarize(res)
    return dict(out, why=None, saved_net=saved, asof=res.asof.isoformat(), spot=res.spot, unit=res.unit, scale=engine.unit_scale(res.unit, res.spot),
                em=em, net=res.totals["net"],
                walls_oi={k: (summ.get(k) or {}).get("price") for k in ("call_wall", "put_wall")},
                by_strike={str(k): {"call": v["call"], "put": v["put"]} for k, v in res.by_strike.items()},
                rows=[[r.contract.symbol, r.contract.level_strike,
                       "call" if r.contract.option_type == OptionType.CALL else "put", r.contract.strike, r.dte,
                       r.gamma, r.contract.multiplier, r.exposure] for r in res.rows])


def traded(symbol: str) -> str:
    """The symbol a contract trades under: the pass names an ETF option in index terms QQQ261214C00700000@NDX."""
    return symbol.split("@")[0]


def etf_ratio(symbol: str, strike: float) -> float:
    """Index points per ETF point, from the contract itself: its strike in the pass over the one in its symbol (1 for an
    index option). The pass holds an ETF option in index terms (strike x ratio, open interest / ratio, gamma / ratio), so
    a count of its trades is divided by the ratio too."""
    return strike / (int(traded(symbol)[-8:]) / 1000.0)


def adjust(p: dict, n: dict[str, float]) -> tuple[float, dict]:
    """(net, {strike: {"call", "put"}}) with today's flow: each contract's exposure + (-N_c) x gamma x multiplier x
    scale."""
    bs = {k: dict(v) for k, v in p["by_strike"].items()}
    net = p["net"]
    for sym, lk, side, strike, _, gamma, mult, _ in p["rows"]:
        add = -(n.get(sym) or 0.0) / etf_ratio(sym, strike) * gamma * mult * p["scale"]
        if add:
            bs[str(lk)][side] += add
            net += add
    return net, bs


# ---------------------------------------------------------------- part 2, once the tape is final
def is_near(row: list, s: float) -> bool:
    """A pass row that counts for coverage: 0-7 DTE, its index-scaled strike (QQQ, SPY: x the ratio) within 5% of s."""
    return row[4] <= NEAR_DTE and abs(row[1] / s - 1.0) <= NEAR


def tape_share(p: dict, tape: dict) -> float:
    """The share of the near-term contracts' volume that day whose trades are on this PC. A tape fetched days late has
    lost the contracts that expired meanwhile (thousands of 14 Dec 2026's): unread volume is unclassified volume, so the
    session's coverage is multiplied by this. 1 when the tape names no volume for them."""
    want, done = tape.get("want") or {}, tape.get("done") or {}
    vol = {k: want[k][1] or 0 for k in (traded(r[0]) for r in p["rows"] if is_near(r, p["spot"])) if k in want}
    total = sum(vol.values())
    return sum(v for k, v in vol.items() if (done.get(k) or [None])[0] is not None) / total if total else 1.0


def load_row(f: Path) -> Optional[dict]:
    """A saved result; {} when it cannot be read (kept as it is: one bad file must not stop the other days), None without one."""
    if not f.exists():
        return None
    try:
        row = json.loads(f.read_text(encoding="utf-8"))
        return row if isinstance(row, dict) else {}
    except (OSError, ValueError):
        return {}


def session(p: dict, data: dict, d: date, tape: Optional[dict] = None) -> dict:
    """One session's flow result from its saved 11:00 pass, the stream's counts, the tape's ticks, the index quotes, and the tape's own
    record of the day (what it asked for and what it got)."""
    out = {"session": p["session"], "market": p["market"], "roll_week": marketcal.roll_week(d), "qualifies": False}
    if p.get("why"):
        return dict(out, why=p["why"])
    o = marketcal.rth_open_dt(d).timestamp()
    c, close = datetime.combine(d, CUTOFF, marketcal.NY).timestamp(), marketcal.rth_close_dt(d).timestamp()
    s = p["spot"]
    tot = {"buy": 0.0, "sell": 0.0, "no_side": 0.0, "not_streamed": 0.0}
    near_vol = near_cls = at_mid = 0.0
    n: dict[str, float] = {}
    calls_net = puts_net = 0.0
    for r in p["rows"]:
        sym, side = r[0], r[2]
        vol = sum(x[2] for x in data["ticks"].get(traded(sym)) or [] if o <= x[0] < c)       # the tape: every trade of it
        bought, sold, none = data["stream"].get(traded(sym)) or (0, 0, 0)
        if not vol and not bought + sold + none:
            continue
        tot["buy"] += bought
        tot["sell"] += sold
        tot["no_side"] += none
        tot["not_streamed"] += max(0.0, vol - bought - sold - none)
        n[sym] = bought - sold
        if side == "call":
            calls_net += n[sym]
        else:
            puts_net += n[sym]
        if is_near(r, s):
            near_vol += max(vol, bought + sold + none)
            near_cls += bought + sold
            at_mid += none
    net_adj, bs = adjust(p, n)
    em = p.get("em")
    share = tape_share(p, tape or {})
    cover = share * near_cls / near_vol if near_vol else None
    out.update(asof=p["asof"], spot=s, scale=p["scale"], em=em, counts=tot, near_volume=near_vol,
               near_classified=near_cls, near_no_side=at_mid, coverage=cover, tape_share=share,
               customers_net={"calls": calls_net, "puts": puts_net}, contracts_with_flow=sum(1 for v in n.values() if v),
               net_oi=p["net"], net_adj=net_adj, walls_oi=p["walls_oi"], walls_adj=walls(bs, s))
    after = [(t, x) for t, x in data["index"] if c <= t <= close]
    if len(after) < 2 or not em:
        return dict(out, why="no index quotes saved from 11:00 AM ET to the close" if len(after) < 2
                    else "the 11:00 AM ET pass has no expected move")
    hi, lo, last = max(x for _, x in after), min(x for _, x in after), after[-1][1]
    out["afternoon"] = {"high": hi, "low": lo, "close": last, "n": len(after), "range_em": (hi - lo) / em,
                        "walls_oi": wall_outcomes(out["walls_oi"], s, em, hi, lo, last),
                        "walls_adj": wall_outcomes(out["walls_adj"], s, em, hi, lo, last)}
    if cover is None or cover < QUALIFY:
        return dict(out, why="no trade of a near-term contract was read" if cover is None else
                    f"{100 * cover:.0f}% of near-term volume has a side ({100 * QUALIFY:.0f}% needed)"
                    + (f"; trades saved for {100 * share:.0f}% of it" if share < 0.995 else ""))
    return dict(out, qualifies=True, why=None)


def wall_outcomes(walls: dict, s: float, em: float, hi: float, lo: float, close: float) -> dict:
    """The track record's rule (trackrecord/score.py) from 11:00: touched within 0.05 EM, held if the close stays on
    the near side."""
    out = {}
    for k, above in (("call_wall", True), ("put_wall", False)):
        lv = walls.get(k)
        if lv is None:
            out[k] = None
            continue
        tol = 0.05 * em
        touched = hi >= lv - tol if above else lo <= lv + tol
        beyond = close > lv if above else close < lv
        out[k] = {"level": lv, "touched": touched, "held": touched and not beyond}
    return out


def today(counts: dict, p, d: date) -> dict:
    """The session so far for one market: what customers bought and sold (in index contracts), and the gamma the other
    side of it gives market makers at the newest pass, in all and for the options that expire that day."""
    if p is None:
        return {"why": "no calculation since the app started"}
    if p.asof[:10] < d.isoformat():
        return {"why": "no calculation since the session opened"}
    day = lambda c: c.expiration.astimezone(marketcal.NY).date() == d
    vol = sided = 0.0
    side = {k: {"call": [0.0, 0.0], "put": [0.0, 0.0]} for k in ("all", "same_day")}
    for c in p.snap.contracts:
        k = etf_ratio(c.symbol, c.strike)
        bought, sold, none = counts["all"].get(traded(c.symbol)) or (0.0, 0.0, 0.0)
        kind = "call" if c.option_type == OptionType.CALL else "put"
        for part in ("all", "same_day") if day(c) else ("all",):
            side[part][kind][0] += bought / k
            side[part][kind][1] += sold / k
        if abs(c.level_strike / p.spot - 1.0) <= NEAR and (c.expiration - datetime.fromisoformat(p.asof)).total_seconds() <= NEAR_DTE * 86400:
            vol += max((c.volume or 0.0) * k, bought + sold + none)
            sided += bought + sold
    scale = engine.unit_scale(p.cfg.unit, p.spot)
    got = {k: 0.0 for k in ("trades", "trades_same_day", "assumed", "assumed_same_day")}
    for r in p.rows:
        bought, sold, _ = counts["all"].get(traded(r.contract.symbol)) or (0.0, 0.0, 0.0)
        g = (sold - bought) / etf_ratio(r.contract.symbol, r.contract.strike) * r.gamma * r.contract.multiplier * scale
        for k, v in (("trades", g), ("assumed", r.exposure)):
            got[k] += v
            if day(r.contract):
                got[k + "_same_day"] += v
    cover = sided / vol if vol else None
    return {"why": None if cover else "no trade counted yet", "asof": p.asof, "to": counts["to"], "coverage": cover,
            "enough": bool(cover and cover >= QUALIFY), "customers": side, "gamma": got}


# ---------------------------------------------------------------- the measures
def spearman(x: list[float], y: list[float]) -> Optional[float]:
    if len(x) < 3:
        return None

    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2 + 1
            i = j + 1
        return r
    rx, ry = ranks(x), ranks(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx, syy = sum((a - mx) ** 2 for a in rx), sum((b - my) ** 2 for b in ry)
    return sxy / math.sqrt(sxx * syy) if sxx and syy else None


def fisher(r: float) -> float:
    r = max(-0.999999, min(0.999999, r))
    return 0.5 * math.log((1 + r) / (1 - r))


def m1(rows: list[dict]) -> Optional[float]:
    zs = []
    for m in ("NQ", "ES"):
        ss = [r for r in rows if r["market"] == m]
        y = [r["afternoon"]["range_em"] for r in ss]
        a, b = spearman([r["net_adj"] for r in ss], y), spearman([r["net_oi"] for r in ss], y)
        if a is not None and b is not None:
            zs.append(fisher(a) - fisher(b))
    return sum(zs) / len(zs) if zs else None


def m2(rows: list[dict]) -> Optional[float]:
    def rate(key):
        xs = [w["held"] for r in rows for w in r["afternoon"][key].values() if w and w["touched"]]
        return sum(xs) / len(xs) if xs else None
    a, b = rate("walls_adj"), rate("walls_oi")
    return None if a is None or b is None else a - b


def measures(rows: list[dict], defn: dict) -> dict:
    """Descriptive below the test's session count; at it, the test half with a day bootstrap and Holm."""
    q = sorted((r for r in rows if r.get("qualifies")), key=lambda r: (r["session"], r["market"]))
    days = sorted({r["session"] for r in q})
    need = defn["test"]["sessions"]
    out = {"qualifying_days": len(days), "qualifying": len(q), "need": need, "roll_week": sum(r["roll_week"] for r in q),
           "M1": m1(q), "M2": m2(q)}
    if len(days) < need:
        return dict(out, status="unproven")
    test = set(days[need // 2:need])
    rows_t = [r for r in q if r["session"] in test]
    by_day: dict = {}
    for r in rows_t:
        by_day.setdefault(r["session"], []).append(r)
    keys = sorted(by_day)
    rng, b = random.Random(defn["bootstrap"]["seed"]), defn["bootstrap"]["B"]
    alpha = defn["test"]["alpha"]
    draws = {"M1": [], "M2": []}
    for _ in range(b):
        pick = [r for _ in keys for r in by_day[keys[rng.randrange(len(keys))]]]
        for k, f in (("M1", m1), ("M2", m2)):
            v = f(pick)
            if v is not None:
                draws[k].append(v)
    res = {}
    for k, f in (("M1", m1), ("M2", m2)):
        xs = sorted(draws[k])
        v = f(rows_t)
        if v is None or not xs:
            res[k] = {"value": v, "p": None}
            continue
        lo_q, hi_q = alpha / 4, 1 - alpha / 4                 # a 1 - alpha/2 interval
        p = min(1.0, 2 * min(sum(x <= 0 for x in xs), sum(x >= 0 for x in xs)) / len(xs))
        res[k] = {"value": v, "ci": [xs[int(lo_q * (len(xs) - 1))], xs[int(hi_q * (len(xs) - 1))]], "p": p}
    tested = sorted((m["p"], k) for k, m in res.items() if m["p"] is not None)
    still = True
    for i, (p, k) in enumerate(tested):
        ok = still and p <= alpha / (len(tested) - i)
        still = ok
        good = res[k]["value"] < 0 if k == "M1" else res[k]["value"] > 0
        res[k]["verdict"] = ("the flow helps" if good else "the flow hurts") if ok else "no difference found"
    return dict(out, status="tested", test_days=len(keys), test=res)


# ---------------------------------------------------------------- the app component
class FlowStudy:
    name = "flow_study"

    def __init__(self, base: Path, snap_root: Path, tape_state: Callable[[], dict],
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.base = Path(base)
        self.raw_root = self.base / "tradier_raw"
        self.snap_root = Path(snap_root)
        self.dir = self.base / "flow"
        self.results = self.dir / "v2"
        self.tape_state = tape_state
        self.clock = clock
        self.call: Callable = here                  # where part 1 is worked out; once(), in a process of its own, when the app runs
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.error: Optional[str] = None
        self.last_ok: Optional[str] = None
        self.passes: dict = {}                      # {market: the newest pass made while its session was open}
        self.kept: Optional[datetime] = None        # when keep() last wrote

    def final(self, d: date) -> bool:
        """The day's tape will not change: finished and settled, or out of Tradier's tick window (nothing more can be
        fetched: 30 Nov to 4 Dec 2026 left it unsettled and showed "waiting for the tape" for good)."""
        from .tradier_tape import TradierTape
        st = (self.tape_state().get("days") or {}).get(d.isoformat()) or {}
        if st.get("status") in ("done", "missed", "no chain") and (st.get("settled") or "want" not in st):
            return True
        now = self.clock()
        return marketcal.rth_close_dt(d) + timedelta(hours=1) <= now and d not in TradierTape.window(now)

    def first(self) -> Optional[date]:
        """The first ET day with Tradier responses saved on this PC (the study has nothing before it)."""
        days = [date(int(f.name[:4]), int(f.name[4:6]), int(f.name[6:8]))
                for under in {u for _, u, _ in MARKETS} for f in ((self.raw_root / under).iterdir()
                                                                if (self.raw_root / under).is_dir() else [])
                if f.is_dir() and len(f.name) == 8 and f.name.isdigit()]
        return min(days, default=None)

    def days(self) -> list[date]:
        """Every trading day from the first with Tradier on this PC through the newest whose session is over."""
        first = self.first()
        now = self.clock()
        out, d = [], first
        while d and d <= now.astimezone(marketcal.NY).date():
            if marketcal.is_trading_day(d) and marketcal.rth_close_dt(d) <= now:
                out.append(d)
            d += timedelta(days=1)
        return out

    def pass_days(self) -> list[date]:
        """Trading days whose 11:00 AM ET pass is over (10 minutes after, so its snapshot is saved), from the first
        day with Tradier on this PC."""
        first = self.first()
        now = self.clock()
        out, d = [], first
        while d and d <= now.astimezone(marketcal.NY).date():
            if marketcal.is_trading_day(d) and datetime.combine(d, CUTOFF, marketcal.NY) + timedelta(minutes=10) <= now:
                out.append(d)
            d += timedelta(days=1)
        return out

    def run_once(self, flow_part: bool = True) -> list[str]:
        """Part 1 for each day past 11:00 without a saved pass (no network: allowed in the session); part 2 for each
        day whose tape is final and has a saved pass but no result. Each file is written once (unread() excepted)."""
        done = []
        with self._lock:
            try:
                cfgs = {m: gconfig.load(ROOT / "configs" / f).engine for m, _, f in MARKETS}
                for d in self.pass_days():
                    for m, under, _ in MARKETS:
                        f = self.dir / "pass" / f"{d.isoformat()}_{m}.json"
                        if not f.exists():
                            p = self.capture(self.raw_root, self.snap_root, d, m, under, cfgs[m])
                            p["computed_at"] = self.clock().isoformat()
                            f.parent.mkdir(parents=True, exist_ok=True)
                            atomic.write_text(f, json.dumps(p, separators=(",", ":")))
                            done.append("pass/" + f.name)
                for d in self.days() if flow_part else []:
                    if d < START or not self.final(d):
                        continue
                    for m, under, _ in MARKETS:
                        f, pf = self.results / f"{d.isoformat()}_{m}.json", self.dir / "pass" / f"{d.isoformat()}_{m}.json"
                        old = load_row(f)
                        if not pf.exists() or (old is not None and not unread(old, self.tape_state())):
                            continue
                        p = json.loads(pf.read_text(encoding="utf-8"))
                        data = read_day(self.raw_root, under, d, datetime.combine(d, CUTOFF, marketcal.NY)) \
                            if not p.get("why") else {}
                        data["stream"] = load_counts(self.base, d)["to11"]
                        tape = (self.tape_state().get("days") or {}).get(d.isoformat()) or {}
                        row = dict(session(p, data, d, tape), computed_at=self.clock().isoformat())
                        row["why"] = cause(row, self.tape_state())
                        if old is not None:
                            row["again"] = f"the result of {old.get('computed_at')} had read none of the day's trades"
                        self.results.mkdir(parents=True, exist_ok=True)
                        atomic.write_text(f, json.dumps(row, sort_keys=True))
                        done.append(f.name)
                self.last_ok, self.error = self.clock().isoformat(), None
            except Exception as e:                 # noqa: BLE001 - shown on Data health, retried
                log.exception("flow study")
                self.error = f"{type(e).__name__}: {str(e)[:200]}"
        return done

    def capture(self, *what) -> dict:
        """capture_pass, in the running app in a process of its own: no levels pass waits for it. That process reads its code from the disk. Once
        that has changed since the app started, the app does it: the definition wants the code that made the day's snapshots."""
        return (self.call if rules() == RULES else here)("gexpro.flow_study:capture_pass", *what)

    def rows(self) -> list[dict]:
        out = []
        for f in sorted(self.results.glob("*.json")) if self.results.is_dir() else []:
            try:
                out.append(json.loads(f.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return out

    def newest(self) -> tuple[date, bool]:
        """(the newest session that has opened, whether it still runs)"""
        now, d = self.clock(), self.clock().astimezone(marketcal.NY).date()
        if not marketcal.is_trading_day(d) or now < marketcal.rth_open_dt(d):
            d = marketcal.previous_trading_day(d)
        return d, now < marketcal.rth_close_dt(d)

    def count(self, d: date) -> dict:
        """{market: today()} from the stream's counts and the newest pass made while the session was open."""
        counts, o, c = load_counts(self.base, d), marketcal.rth_open_dt(d), marketcal.rth_close_dt(d)
        for m, _, _ in MARKETS:
            p = why_moved.latest(f"{m}-TRADIER")
            if p is not None and o <= datetime.fromisoformat(p.asof) < c:
                self.passes[m] = p
        return {m: dict(today(counts, self.passes.get(m), d), session=d.isoformat()) for m, _, _ in MARKETS}

    def day_file(self, d: date) -> Path:
        return self.dir / "today" / f"{d.isoformat()}.json"

    def keep(self) -> None:
        """The session's count to disk, every 10 minutes and once after the close. A later pass no longer holds the options
        that expired that day, most of what traded, so after the close the page shows this file."""
        (d, runs), now = self.newest(), self.clock()
        end = marketcal.rth_close_dt(d) + SETTLE
        if self.kept and (now - self.kept < timedelta(seconds=EVERY_S) if runs else now < end or self.kept >= end):
            return
        got = {m: r for m, r in self.count(d).items() if r.get("coverage")}
        if got and (runs or now >= end):
            self.day_file(d).parent.mkdir(parents=True, exist_ok=True)
            atomic.write_text(self.day_file(d), json.dumps(dict(self.saved(d), **got), sort_keys=True))
            self.kept = now

    def saved(self, d: date) -> dict:
        try:
            got = json.loads(self.day_file(d).read_text(encoding="utf-8"))
            return got if isinstance(got, dict) else {}
        except (OSError, ValueError):
            return {}

    def live(self) -> dict:
        """{market: today()} of the newest session that has opened: counted now while it runs, then as keep() saved it."""
        d, runs = self.newest()
        got = self.count(d) if runs else self.saved(d)
        return {m: got.get(m) or {"why": "no count was saved for the last session", "session": d.isoformat()} for m, _, _ in MARKETS}

    def payload(self) -> dict:
        defn, h = definition()
        tape = self.tape_state()
        rows = [dict(r, why=cause(r, tape)) for r in self.rows()]        # rows written before #254 too (12 Dec 2026)
        waiting = [d.isoformat() for d in self.days() if d >= START and not self.final(d)]
        newest = max((r for r in rows if r.get("qualifies")), key=lambda r: (r["session"], r["market"] == "NQ"),
                     default=None)
        return {"now": self.clock().isoformat(), "definition": DEFINITION.name, "hash": h,
                "measures": measures(rows, defn), "newest": newest,
                "sessions": [{k: r.get(k) for k in ("session", "market", "qualifies", "why", "coverage", "roll_week")}
                             for r in sorted(rows, key=lambda r: (r["session"], r["market"]), reverse=True)],
                "live": self.live(), "waiting_for_tape": waiting, "error": self.error}

    def routes(self) -> dict:
        return {"/api/flow": lambda q: (200, self.payload())}

    def busy(self) -> bool:
        return self._lock.locked()

    def start(self) -> None:
        self.call = once

        def loop():
            due = self.clock() + timedelta(seconds=120)
            while not self._stop.wait(60):
                try:
                    self.keep()
                except Exception:                  # noqa: BLE001 - the study goes on; the page shows the count's own time
                    log.exception("keeping the session's count")
                if self.clock() >= due:
                    self.run_once(flow_part=not tradier_quiet(self.clock()))   # reading the tape: outside the session
                    due = self.clock() + timedelta(seconds=EVERY_S if self.last_ok else 120)
        threading.Thread(target=loop, daemon=True, name="flow-study").start()

    def stop(self) -> None:
        self._stop.set()

    def build_static(self, data, state) -> dict:
        return {}                                   # Tradier-derived: never on the hosted site

    def sources(self) -> list:
        rows = self.rows()
        q = sum(1 for r in rows if r.get("qualifies"))
        return [{"name": "Who bought, who sold (flow test)", "provider": "Tradier's live trades, chains and nightly tape saved on this PC",
                 "pages": ["Quant"], "last_ok": self.last_ok, "error": self.error,
                 "detail": f"{q} qualifying session-market(s) of {len(rows)} computed; the test needs 60 days",
                 "note": None}]


def tradier_quiet(now: datetime) -> bool:
    from gexpro.tradier_archive import quiet_hours
    return quiet_hours(now)
