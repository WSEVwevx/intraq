"""What other components read from the GEX and feeds components: the briefings snapshot and the
track record's pre-open levels.

This is the only place that knows both sides, so feature packages stay independent of each other.
Shape: see briefings/compose.py.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from feeds import hostswitch, weekinfo
from gexsys import bias, datachecks, export, heatmap, marketcal, session, session_move
from gexsys.mapping import FUTURES, futures_price
from trackrecord import prices

log = logging.getLogger(__name__)


def _p(v):
    return v.get("price") if isinstance(v, dict) else v


def prev_close(w, now: datetime, factor: float, offset: float) -> dict | None:
    """The levels at the last cash close before `now`, in futures prices at TODAY's basis (so a change is a change in
    the level, not in the basis): the brief's "what changed". None when that session was not saved."""
    d = now.astimezone(marketcal.NY).date()
    for _ in range(10):
        if marketcal.is_trading_day(d):
            close = datetime.combine(d, marketcal.rth_close(d), marketcal.NY)
            if close <= now:
                s = session.close_snapshot(w.store.root / w.key, d)
                if not s:
                    return None
                tick = FUTURES[w.cfg.market].tick_size
                fut = lambda v: None if _p(v) is None else futures_price(_p(v), factor, offset, tick)
                em = ((s.get("extras") or {}).get("expected_move") or {}).get("daily_points")
                return {"day": d.isoformat(), "zero_gamma": fut(s.get("zero_gamma")), "call_wall": fut(s.get("call_wall")),
                        "put_wall": fut(s.get("put_wall")), "regime": s.get("regime"), "em": em * factor if em else None}
        d -= timedelta(days=1)
    return None


ON_TTL = 120                     # seconds: one Yahoo read per market while a brief waits for its levels
_on_cache: dict = {}             # market -> (read at, 1-minute candles, Yahoo's continuous series stood in)


def overnight(market: str, asof: str | None, fetch=None, clock=time.time) -> dict | None:
    """The futures' high and low since the Globex reopen of the levels' trading day, from Yahoo's 1-minute candles,
    up to the levels' own time: only bars that had ENDED by then, so the brief holds nothing newer than its levels.
    {"why"} when no bar is usable; None without a time. Prices in the levels' contract (heatmap.fetch_candles), or
    "continuous": True when Yahoo's continuous series stood in (its contract can be the other one in a roll week)."""
    if not asof:
        return None
    t = datetime.fromisoformat(asof)
    d = marketcal.globex_date(t)
    start, end = marketcal.globex_day(d)[0], min(t, marketcal.rth_open_dt(d))
    got = _on_cache.get(market)
    try:
        if not got or clock() - got[0] > ON_TTL:
            bars = (fetch or heatmap.fetch_candles)(market, "1m")
            # the stand-in flag of THIS read: the heatmap's own reads reset STOOD_IN while these bars are cached
            got = _on_cache[market] = (clock(), bars, bool(heatmap.STOOD_IN.get(market)))
    except Exception as e:
        log.warning("briefing context: %s overnight candles failed: %s", market, e)
        return {"why": f"Yahoo's 1-minute futures bars could not be read ({type(e).__name__})"}
    # Yahoo stamps its newest bar at its last trade (03:44:15 for the 03:44 minute): each bar is its whole minute
    mins = [(b[0] - b[0] % 60, b) for b in got[1]]
    bars = [(t0, b) for t0, b in mins if t0 >= start.timestamp() and t0 + 60 <= end.timestamp()]
    if not bars:
        return {"why": "no 1-minute futures bars since the Globex reopen"}
    utc = lambda s: datetime.fromtimestamp(s, timezone.utc).isoformat()
    bars, first, last = [b for _, b in bars], bars[0][0], bars[-1][0]
    return {"from": utc(first), "to": utc(last + 60), "high": max(b[2] for b in bars),
            "low": min(b[3] for b in bars), "bars": len(bars), "continuous": got[2],
            # the futures' price at the end of the last bar; the continuous series can be the other contract in a roll week
            "last": None if got[2] and marketcal.roll_week(d) else bars[-1][4]}


def at_close(s: dict) -> bool:
    """This calculation's price is the index's last close although its time is newer: the market is closed and no
    futures price could move it (gexsys/engine.py; an NDX chain before the open when Yahoo's bars fail)."""
    return str((s.get("forward") or {}).get("reference_source", "")).startswith("quoted price (the market is closed")


def market_snapshot(w) -> dict | None:
    r = w.result
    if not r or r["summary"].get("status") == "UNAVAILABLE":
        return None
    s = r["summary"]
    L = r.get("mapped") or s                          # futures prices when mapped, else index prices
    X = L.get("extras") or {}
    em, near, b = X.get("expected_move") or {}, X.get("nearest") or {}, r.get("bias")
    mp = (r.get("mapped") or {}).get("mapping") or {}
    factor, offset = mp.get("factor") or 1.0, mp.get("offset") or 0.0
    return {
        "factor": factor, "offset": offset,
        "prev": prev_close(w, datetime.fromisoformat(s["asof"]), factor, offset) if s.get("asof") else None,
        "market": w.cfg.market, "price": L.get("futures_equiv_of_ref") or s.get("ref_price"),
        "asof": s.get("asof"), "quality": s.get("ref_quality"),
        "options": (s.get("options_source") or w.cfg.source) + ("+" + s["etf"] if s.get("etf") else ""),
        "regime": s.get("regime"), "net": s.get("net"),
        "zero_gamma": _p(L.get("zero_gamma")), "call_wall": _p(L.get("call_wall")),
        "put_wall": _p(L.get("put_wall")), "abs_gamma": _p(L.get("abs_gamma")),
        "nearest": {"label": near.get("label"), "zero_gamma": _p(near.get("zero_gamma")),
                    "call_wall": _p(near.get("call_wall")), "put_wall": _p(near.get("put_wall"))},
        "em": {"anchor": em.get("anchor_fut", em.get("anchor")), "daily": em.get("daily_points_fut", em.get("daily_points")),
               "weekly": em.get("weekly_points_fut", em.get("weekly_points")), "weekly_expiry": em.get("weekly_expiry")},
        "bias": {k: b.get(k) for k in ("bias", "confidence", "day_type", "target", "range", "summary")} if b else None,
        "delta": r.get("delta"),
        "backup": bool(s.get("backup")),              # an estimate from the OCC backup (gexsys/providers/occ.py)
        "chain": s.get("chain"),                       # tradier, or occ+vix / occ+lse: which estimate (the brief's data line)
        "oi_close": oi_close(s),
        "at_close": at_close(s),
        "held": heatmap.held(s),                       # these options were not trading: the close's quotes (NDX overnight)
    }


def oi_close(s: dict) -> Optional[str]:
    """The day whose closing open interest a Tradier calculation used; None for an estimate (the OCC's file has its own)."""
    return datachecks.oi_close(datetime.fromisoformat(s["asof"])).isoformat() if s.get("chain") == "tradier" and s.get("asof") else None


def saved_market(w, s: dict) -> dict:
    """market_snapshot's shape from a SAVED calculation (its summary file): the futures prices at the mapping saved with
    it, as the live result maps them. For a brief rebuilt after the open from what was saved before it."""
    fm = s.get("futures_map") or {}
    factor, offset = fm.get("factor") or 1.0, fm.get("offset") or 0.0
    tick = FUTURES[w.cfg.market].tick_size
    fut = lambda v: None if _p(v) is None else futures_price(_p(v), factor, offset, tick)
    em = (s.get("extras") or {}).get("expected_move") or s.get("expected_move") or {}
    near = (s.get("extras") or {}).get("nearest") or {}
    scale = lambda x: None if x is None else x * factor
    return {
        "factor": factor, "offset": offset,
        "prev": prev_close(w, datetime.fromisoformat(s["asof"]), factor, offset),
        "market": w.cfg.market, "price": s["ref_price"] * factor + offset if s.get("ref_price") is not None else None,
        "asof": s.get("asof"), "quality": s.get("ref_quality"),
        "options": (s.get("options_source") or w.cfg.source) + ("+" + s["etf"] if s.get("etf") else ""),
        "regime": s.get("regime"), "net": s.get("net"),
        "zero_gamma": fut(s.get("zero_gamma")), "call_wall": fut(s.get("call_wall")),
        "put_wall": fut(s.get("put_wall")), "abs_gamma": fut(s.get("abs_gamma")),
        "nearest": {"label": near.get("label"), "zero_gamma": fut(near.get("zero_gamma")),
                    "call_wall": fut(near.get("call_wall")), "put_wall": fut(near.get("put_wall"))},
        "em": {"anchor": fut(em.get("anchor")),
               "daily": scale(em.get("daily_points")), "weekly": scale(em.get("weekly_points")),
               "weekly_expiry": em.get("weekly_expiry")},
        "bias": None, "delta": None,
        "backup": bool(s.get("backup")), "chain": s.get("chain"), "oi_close": oi_close(s),
        "capture": s.get("capture"),                   # "cloud": the private repo's capture while this PC was off
        "at_close": at_close(s),
        "held": heatmap.held(s),
    }


def snapshot_before_open(gex, feeds, d: date, now: datetime | None = None) -> dict | None:
    """The briefing context of session d as it stood before its 9:30 ET open, from saved calculations only (each
    worker's newest usable one before the open, a full Tradier chain before an estimate): for a NY AM brief written
    after the open, when this PC slept through 9:00 AM (upgrade plan 3.4, 18 Dec 2026). None before the open, when
    the live context is still the pre-open one."""
    now = now or datetime.now(timezone.utc)
    if now < marketcal.rth_open_dt(d):
        return None
    ctx = snapshot(gex, feeds, markets=[])
    for w in gex.workers.values():
        if getattr(w, "silent", False):
            continue
        best = None
        for _, s in _before_open(w, d):                  # newest first
            best = best or s
            if not s.get("backup"):
                best = s
                break
        if best:
            ctx["markets"].append(saved_market(w, best))
    for m in ctx["markets"]:
        m["overnight"] = overnight(m["market"], m.get("asof"))
    return ctx


def last_closed(now: datetime) -> date:
    """The newest trading day whose cash session is over at `now`."""
    d = now.astimezone(marketcal.NY).date()
    return d if marketcal.is_trading_day(d) and now >= marketcal.rth_close_dt(d) else marketcal.previous_trading_day(d)


def backdrop(feeds, now: datetime, dte=None) -> dict:
    """What a brief says beside its levels (briefings/backdrop.py): the News page's backdrop, the CFTC report and, on
    this PC, the 0DTE share of the last closed session's volume. Each may fail on its own and then says why."""
    out: dict = {}
    try:
        out["macro"] = feeds.macro.get(wait=True)          # only the parts that are due are read
    except Exception as e:
        log.warning("briefing context: the backdrop could not be read", exc_info=True)
        out["macro"] = {"off": f"it could not be read ({type(e).__name__})"}
    try:
        out["positioning"] = feeds.positioning.get()
    except Exception as e:
        log.warning("briefing context: positioning could not be read", exc_info=True)
        out["positioning"] = {"error": f"the CFTC report could not be read ({type(e).__name__})"}
    if dte:
        out["zero_dte"] = dte(last_closed(now))
    return out


def snapshot(gex, feeds, markets: list | None = None, dte=None) -> dict:
    """gex: GexComponent (its workers), feeds: FeedsComponent. markets: given (snapshot_before_open), or the live ones.
    dte(day): that session's 0DTE share of the option volume (gexpro/tradier_tape.py), on this PC only."""
    beside = {}
    if markets is None:                       # a brief rebuilt after the open gets no backdrop: it would be newer than its levels
        beside = backdrop(feeds, datetime.now(timezone.utc), dte)
        markets = [m for m in (market_snapshot(w) for w in gex.workers.values() if not getattr(w, "silent", False)) if m]
        for m in markets:
            m["overnight"] = overnight(m["market"], m.get("asof"))
    # an empty list must mean "nothing scheduled", never "the calendar did not load" (verify-all 3.3, 13 Dec 2026: the
    # brief said "no high- or medium-impact events" whatever the reason)
    cal_off = None
    try:
        cal = feeds.calendar.get()
        events = cal.get("events", [])
        if not cal.get("fetched_at"):
            cal_off = "the economic calendar has not loaded yet"
    except Exception:
        log.warning("briefing context: the economic calendar could not be read", exc_info=True)
        events, cal_off = [], "the economic calendar could not be read"
    try:
        posts = feeds.posts.get().get("posts", [])
    except Exception:
        log.warning("briefing context: the posts feed could not be read", exc_info=True)
        posts = []
    return {"now": datetime.now(timezone.utc).isoformat(), "markets": markets, "events": events, "posts": posts,
            "calendar_off": cal_off, **beside}


# ---------------------------------------------------------------- the weekly recap's prices
WEEK_INDEXES = {"S&P 500": "^GSPC", "Nasdaq-100": "^NDX", "Dow": "^DJI", "Russell 2000": "^RUT", "VIX": "^VIX"}
WEEK_MARKETS = {"10-year yield": "^TNX", "dollar": "DX-Y.NYB", "oil": "CL=F"}
WEEK_SECTORS = {"Technology": "XLK", "Communication": "XLC", "Consumer Discretionary": "XLY", "Consumer Staples": "XLP", "Financials": "XLF",
                "Health Care": "XLV", "Industrials": "XLI", "Energy": "XLE", "Materials": "XLB", "Real Estate": "XLRE", "Utilities": "XLU"}


def week_data(feeds, end: date) -> dict:
    """Everything the weekly recap reads for the week ending `end` (see briefings/weekly.py). Each source may fail on its own."""
    bars = lambda table: {name: prices.yahoo_daily(sym) for name, sym in table.items()}
    try:
        w = feeds.screener.weights()
    except Exception:
        log.warning("weekly recap: index weights could not be read", exc_info=True)
        w = {}
    weights = {"S&P 500": w.get("ES") or {}, "Nasdaq-100": w.get("NQ") or {}}
    monday = end - timedelta(days=end.weekday())
    try:
        held = feeds.positioning.get().get("markets") or {}
    except Exception:
        log.warning("weekly recap: positioning could not be read", exc_info=True)
        held = {}
    if hostswitch.why_off(weekinfo.ECONOMY):              # this PC: the releases GitHub matched, as the News page shows them
        try:
            r = feeds.macro.get(wait=True)["results"]
            rows, missing = weekinfo.from_results(r["items"], monday, end)
            economy = {"economy": rows, "economy_missing": missing, "economy_read": r["read"],
                       "economy_off": None if r["read"] else "the hosted site's copy could not be read"}
        except Exception:
            log.warning("weekly recap: the releases could not be read", exc_info=True)
            economy = {"economy": [], "economy_off": "the hosted site's copy could not be read"}
    else:
        economy = {"economy": weekinfo.economy(monday, end)}
    earnings_off = "this PC does not read the calendar of past reports" if hostswitch.why_off(weekinfo.EARNINGS) else None
    return {"positioning": held, "indexes": bars(WEEK_INDEXES), "markets": bars(WEEK_MARKETS), "sectors": bars(WEEK_SECTORS), "weights": weights,
            "closes": weekinfo.closes(sorted({s for t in weights.values() for s in t})),
            "earnings": [] if earnings_off else weekinfo.earnings(monday - timedelta(days=3), end), "earnings_off": earnings_off, **economy,
            "headlines": weekinfo.headlines}


# ---------------------------------------------------------------- track record: the levels known before an open

def plan_input(market: str, s: dict, bias: dict | None) -> dict:
    """A stored summary (index points) in the shape the track record freezes (see trackrecord/score.py)."""
    X = s.get("extras") or {}
    em = X.get("expected_move") or {}
    return {"market": market, "underlying": s.get("underlying"), "asof": s.get("asof"), "ref": s.get("ref_price"),
            "em": em.get("daily_points"), "em_iv": em.get("daily_iv"), "regime": s.get("regime"), "net": s.get("net"),
            "zg": _p(s.get("zero_gamma")), "cw": _p(s.get("call_wall")), "pw": _p(s.get("put_wall")),
            "em_def": em.get("daily_def"), "em_anchor": em.get("anchor") if em.get("anchor_kind") == "last close" else None, "regime_def": (s.get("regime_vote") or {}).get("version"),
            "regime_standard": (s.get("regime_vote") or {}).get("engine"), "wall_def": s.get("wall_hold"),
            "ag": _p(s.get("abs_gamma")), "bias": bias, **({"rebuilt": s["rebuilt"]} if s.get("rebuilt") else {})}


def open_paste(w, s: dict, d: date, open_: datetime) -> str | None:
    """The TradingView paste as it stood at d's 09:30 open, for backtesting: built from the same snapshot as the
    plan, marked bt=yyyymmdd (the indicator then labels it a backtest instead of stale and stays silent), with the
    closing levels (H) and the 9:30 plans (HO) of the sessions before it. No futures factor: the chart maps it live, like any paste."""
    try:
        p = export.pine_payload(s, w.cfg.market, w.cfg.source, w.cfg.method, provider=s.get("provider", ""))
    except (KeyError, TypeError, ValueError):
        return None
    folder = w.store.root / w.key
    return export.add_tokens(p, {"bt": f"{d:%Y%m%d}", "H": session.history_token(session.prior_levels(folder, open_)),
                                 "HO": session.plans_token(session.prior_plans(folder, open_))})


def plan_ratio(w, s: dict, open_: datetime) -> float | None:
    """The futures / index ratio frozen with the plan made from calculation `s`: the Cockpit's own (session.open_map). None
    for a mapping that is not a plain ratio, or when none was saved."""
    fm = session.open_map((x for _, x in _saved(w, open_, open_ + timedelta(hours=1, seconds=1))), open_, s) or {}
    return fm.get("factor") if fm.get("method") == "ratio" else None


LOCAL_ONLY = ("tradier",)            # the owner's Tradier chain is this PC's only: never in the public main record


def pre_open(gex, d: date, chain: str | None = None) -> dict:
    """{market: plan input or None} from the last saved calculation timestamped before d's 09:30 ET open.

    Reads the snapshot files every worker saves, so it works the same in the local app and in the hosted
    build, and for a session that has already started. The bias is recomputed for that open.
    chain="occ+lse": only the smile estimate's snapshots (this PC's separate series, trackrecord/smile_series.py),
    labelled with their chain and without a paste (that series grades levels, not pastes).
    chain="occ+vix": the OCC estimate's public series (trackrecord/occ_series.py OccPublicRecord): its snapshots, with
    the 09:30 paste (the owner, 4 Dec 2026), flagged on an early close.
    chain="tradier": this PC's Tradier record (trackrecord/tradier_series.py): full Tradier chains only (never the OCC
    fallback the same folder holds), from this PC or a cloud capture (with its seal), with the 09:30 paste (kept in
    that record's local folder only). Otherwise estimates are never used."""
    from .occ_seed import early_close, in_series
    open_ = marketcal.rth_open_dt(d)
    out: dict = {}
    for w in gex.workers.values():
        m = w.cfg.market
        if out.get(m):
            continue
        best = None
        take = (in_series if chain == "occ+vix" else (lambda s: s.get("chain") == chain and not (chain == "tradier" and s.get("backup")))) if chain \
            else (lambda s: not s.get("backup") and s.get("chain") not in LOCAL_ONLY)
        for t, s in _before_open(w, d):                  # newest first
            if take(s):
                best = (t, s)
                break
        if best:
            t, s = best
            if chain == "tradier" and ((s.get("extras") or {}).get("expected_move") or {}).get("daily_def") != session_move.DEF:
                # the sealed 9:20 capture is made in the cloud, which has no calculation of the last close; this PC has. On 24 Dec
                # 2026 ES's plan had only what was left from 9:20 AM ET, the Cockpit the whole session's
                session_move.apply(s, w.store.root / w.key, t)
            inp = dict(plan_input(m, s, bias.compute(s, open_ - timedelta(minutes=1))), ratio=plan_ratio(w, s, open_))
            if chain == "occ+vix":
                out[m] = dict(inp, chain=chain, early_close=early_close(d), paste=open_paste(w, s, d, open_))
            elif chain == "tradier":
                out[m] = dict(inp, chain=chain, paste=open_paste(w, s, d, open_),
                              frozen_from="cloud" if s.get("capture") == "cloud" else "pc",
                              **({"cloud_seal": s["cloud_seal"]} if s.get("cloud_seal") else {}))
            else:
                out[m] = dict(inp, chain=chain, paste=None) if chain else dict(inp, paste=open_paste(w, s, d, open_))
        else:
            out.setdefault(m, None)
    return out


def _before_open(w, d: date):
    """(asof, summary) of every usable calculation a worker saved in the pre-open window of session d, newest first."""
    lo, open_ = session.plan_window(d)             # the same window as the Cockpit's plan (session.open_levels)
    for t, s in _saved(w, lo, open_, newest_first=True):
        if ((s.get("extras") or {}).get("expected_move") or {}).get("daily_points"):
            yield t, s


def _saved(w, lo: datetime, hi: datetime, newest_first: bool = False):
    """(asof, summary) of every calculation a worker saved in [lo, hi), in order of time (a file is named by its time), read
    one by one. Whoever wants the first one stops there: reading them all, for each day a record looks back on, kept the
    Alpha Ledger's first answer after a start waiting 35 s (24 Dec 2026)."""
    def outside(day: str, stem: str) -> bool:
        try:
            t = datetime.strptime(day + stem[:6], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
        except ValueError:                         # not one of the store's own names: its asof decides
            return False
        return not lo - timedelta(seconds=1) < t < hi
    base, day, days = w.store.root / w.key, lo.astimezone(timezone.utc).date(), []
    while day <= hi.astimezone(timezone.utc).date():
        days, day = [*days, day], day + timedelta(days=1)
    for day in sorted(days, reverse=newest_first):
        for f in sorted((base / day.strftime("%Y%m%d")).glob("*.json"), reverse=newest_first):
            if f.name.endswith(".chain.json") or outside(f.parent.name, f.stem):
                continue
            try:
                s = json.loads(f.read_text(encoding="utf-8"))
                t = datetime.fromisoformat(s["asof"])
            except (OSError, ValueError, KeyError):
                continue
            if lo <= t < hi and s.get("status") != "UNAVAILABLE":
                yield t, s


def estimates_only(gex, d: date, market: str) -> str | None:
    """Why the main record has no plan for (d, market) when calculations were saved before the open but every one was
    an estimate (OCC open interest with modeled vols) or of this PC's Tradier chain: it grades full quoted chains from
    public sources only (defect 37, 2 Dec). None when that is not the reason. Until 29 Dec 2026 a Tradier calculation
    counted as one it could have graded, so 14, 23, 24 and 28 Dec say that the app had no usable calculation."""
    seen = {"estimate" if s.get("backup") else s.get("chain") for w in gex.workers.values() if w.cfg.market == market
            for _, s in _before_open(w, d)}
    if seen and seen <= set(LOCAL_ONLY):
        return ("only the Tradier chain on this PC was saved before the open, and it stays out of this record by design (full "
                "quoted option chains from public sources only): see the Tradier record")
    if seen and seen <= {"estimate", *LOCAL_ONLY}:
        return ("only estimates were saved before the open (OCC open interest with modeled vols); this record grades "
                "full quoted option chains only, from public sources (the Tradier chain on this PC stays out of it by design): "
                "see the OCC and smile records")
    return None
