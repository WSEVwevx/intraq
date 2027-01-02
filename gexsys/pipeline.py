"""One end-to-end calculation cycle: fetch -> normalize -> GEX -> levels ->
mapping -> diff -> Pine payload -> store -> alerts."""
from __future__ import annotations

import dataclasses
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from . import clock as clk
from . import engine as eng
from . import marketcal, regime, session_move, steady
from .alerts import AlertEngine
from .config import MarketConfig
from .export import pine_payload
from .ladder import build_ladder, heat_profile
from .bias import compute as compute_bias, lean as bias_lean
from .extras import compute_extras
from .levels import summarize
from .mapping import FUTURES, SOURCES, MappingContext, MappingError, futures_price, map_summary
from .marketcal import last_close, session_state
import time as _time
from .models import Quality
from .normalize import normalize
from .storage import SnapshotStore

log = logging.getLogger(__name__)


def _carry(cfg: MarketConfig, s, st, at, note: str = "") -> Optional[tuple]:
    from .basis import carry_fair_value
    fv = carry_fair_value(cfg.market, cfg.source, s, at, cfg.futures_ref.get("rate"), cfg.futures_ref.get("div_yield"))
    if not fv:
        return None
    fp, code, r, q = fv
    return fp, st, f"carry-model fair value for {code} (r {r:.2%}, dividend {q:.2%}){note}; market price differs by a few points", s, st


_odd_bars: dict = {}                                       # (market, measure) -> why its bars could not be read, while they cannot


def _from_bars(cfg: MarketConfig, measure, *args) -> tuple:
    """(what `measure` of basis.py makes of Yahoo's minute bars, None), or (None, why) when a bar among them cannot be read: that is
    no measurement, and the levels go on without one. In the log once, not at every calculation: a bar stays in the answers for days."""
    try:
        got = measure(cfg.source, *args)
    except Exception as e:                                     # noqa: BLE001 - whatever is wrong with the bars
        why = f"the futures' or the index's minute bars cannot be read ({type(e).__name__})"
        if _odd_bars.get((cfg.market, measure)) != why:
            _odd_bars[cfg.market, measure] = why
            log.exception("%s: %s", cfg.market, why)
        return None, why
    _odd_bars.pop((cfg.market, measure), None)
    return got, None


KEPT_FOR = timedelta(days=5)


def _kept_ratio(cfg: MarketConfig, snap, at: datetime, prev: Optional[dict]) -> Optional[tuple]:
    """(futures / index ratio, its words) of the last saved calculation, when none can be measured (a start while Yahoo is
    down: the bars of its last answer are gone with the old process). Only one measured on the bars of the contract the levels
    are in now, moved by the interest from its session to this one like any earlier session's (basis.settle_carry)."""
    from .basis import settle_carry, yahoo_contract
    m = (prev or {}).get("futures_map") or {}
    words = m.get("futures_ref_mode") or ""
    if m.get("method") != "ratio" or not m.get("factor") or f"measured {yahoo_contract(cfg.market, at)} / " not in words:
        return None
    was = datetime.fromisoformat(prev["asof"])
    if not timedelta(0) <= snap.fetched_at - was <= KEPT_FOR:
        return None
    a, b = marketcal.globex_date(was), marketcal.globex_date(at)
    return (m["factor"] * (settle_carry(cfg.source, a, b) if b > a else 1.0),
            words if words.startswith("kept") else f"kept from an earlier calculation, no usable minute bars now: {words}")


def _futures_ref(cfg: MarketConfig, snap, override: Optional[tuple], provider=None, prev: Optional[dict] = None) -> tuple:
    """(futures price, futures time, mode, source price, source time) used for the basis."""
    s, st = snap.spot, snap.spot_time
    if override:
        return override[0], override[1], "manual", s, st
    mode = cfg.futures_ref.get("mode", "none")
    # Tradier's NDX is a derived value with no quote time: the basis is then looked up at the snapshot's fetch time
    # (the 15-minute futures / index median up to then, so the last close's outside cash hours). Without it NQ had
    # no futures mapping at all on the Tradier path (fac=0 in the paste, 7 Dec 2026). The shown "as of" is unchanged.
    if mode in ("observed", "carry") and st is None and s:
        st = snap.fetched_at
    # the session these levels are for: from 5:00 PM ET on the next one's, although the index price is still the close's.
    # Looked up at the close, the premarket ratio lacked the interest between the two (24 Dec 2026, 4:01 AM ET: NQ levels
    # 11.8 points above the futures their own price came from)
    at = snap.fetched_at if st is None or marketcal.globex_date(snap.fetched_at) > marketcal.globex_date(st) else st
    if mode == "manual" and cfg.futures_ref.get("price"):
        t = cfg.futures_ref.get("time")
        return float(cfg.futures_ref["price"]), datetime.fromisoformat(t) if t else st, "manual", s, st
    if mode == "synthetic_basis" and s:
        return s * float(cfg.futures_ref.get("factor", 1.0105)), st, "synthetic", s, st
    if mode == "observed" and s and st:
        from .basis import observed_basis
        ob, _ = _from_bars(cfg, observed_basis, at)
        if ob:
            return s * ob[0], st, ob[2], s, st
        kept = _kept_ratio(cfg, snap, at, prev)
        if kept:
            return s * kept[0], st, kept[1], s, st
        c = _carry(cfg, s, st, at, " - measured basis unavailable")
        if c:
            return c
    if mode == "carry" and s and st:
        c = _carry(cfg, s, st, at)
        if c:
            return c
    return None, None, "none", s, st


def backup_trim(summary: dict, note: str = "OCC open interest + VIX-family vols: an estimate (one vol per expiry, no skew)") -> None:
    """The OCC chain (no per-strike vols): keep only the levels that matched the full chain's in the 2026-11-19 comparison
    (all-expiry zero gamma, walls, absolute-gamma and largest +GEX strikes; the first-expiry C1 and P1, within 0.06
    expected moves) and drop the rest (0DTE flip, the lower ranks, Ab1, largest -GEX: 0.2 to 1.5 expected moves off)."""
    summary["max_negative"] = None
    n = (summary.get("extras") or {}).get("nearest")
    if n:
        n["zero_gamma"] = n["call_wall"] = n["put_wall"] = None
        for key in ("ranked", "ranked_etf"):
            if n.get(key):
                n[key] = {"call": n[key].get("call", [])[:1], "put": n[key].get("put", [])[:1], "abs": []}
    if summary.get("ranked"):
        summary["ranked"] = {side: v[:1] for side, v in summary["ranked"].items()}
    summary["backup"] = note


def _saved_map(m: dict) -> dict:
    """The mapping as it was shown, with its inputs (launch audit P3, 8 Dec 2026): the factor alone could not be
    re-checked, because the futures price and the options price it came from were not kept."""
    keep = ("factor", "offset", "method", "futures_ref", "futures_time", "source_ref", "source_time", "futures_ref_mode")
    return {k: m.get(k) for k in keep}


def _forward_overnight(fwd: Optional[dict], asof: datetime) -> bool:
    """True when the reference is a parity forward from options trading outside the cash session (Cboe's GTH)."""
    import re
    # "SPXW 2026-12-14 parity forward", never "quoted price (no parity forward fitted)"
    return bool(fwd and fwd.get("options_live") and re.match(r"\S+ \d{4}-\d{2}-\d{2} parity forward", fwd.get("reference_source") or "")
                and marketcal.session_state(asof) != "RTH")


def run_once(cfg: MarketConfig, provider, store: Optional[SnapshotStore] = None,
             alerts: Optional[AlertEngine] = None, futures_ref: Optional[tuple] = None, took: Optional[dict] = None) -> dict:
    """One calculation, from the chain to the levels as shown. `took` is filled with the seconds of its parts when given
    (gexpro/dev.py): never part of the result, which comes out the same to the byte from the same data."""
    src = SOURCES[cfg.source]
    clock = [_time.perf_counter()]
    snap = provider.fetch_snapshot(cfg.source, cfg.engine.max_dte, cfg.engine.include_0dte)
    clock.append(_time.perf_counter())
    snap = normalize(snap)
    ecfg = cfg.engine
    if src.kind.value != "FUT" and session_state(snap.fetched_at) != "RTH":
        # cash index / ETF is not trading: its last close is the correct reference, not "stale" - but anything
        # older than that close is (a flat 4-day allowance let a Tuesday-evening chain stamped Sunday pass)
        since_close = (snap.fetched_at - last_close(snap.fetched_at)).total_seconds()
        ecfg = dataclasses.replace(cfg.engine, max_spot_age_s=since_close + cfg.engine.max_spot_age_s)
        snap.warnings.append("cash market closed - reference is the last close; levels from last session's data")
    if ecfg.forward_math and snap.source != "tradier":
        # the parity forward needs live two-sided quotes: only the Tradier chain has them (OCC has none; LSE's are
        # trades), so every other chain keeps the quoted price and the old rate/dividend path (docs/METHODOLOGY.md 4a)
        ecfg = dataclasses.replace(ecfg, forward_math=False)
    move_to = None
    if ecfg.forward_math and snap.source == "tradier" and session_state(snap.fetched_at) == "ETH":
        # the options are the close's but the futures trade: price their gamma where the futures are (the engine
        # applies it only while these options do not trade; SPXW trades overnight and keeps its own forward)
        from .basis import futures_implied
        move_to, odd = _from_bars(cfg, futures_implied, snap.spot, snap.fetched_at)
        move_to = {"why": odd} if odd else move_to
    held_why = move_to.pop("why", None) if move_to else None
    move_to = move_to or None
    res = eng.compute(snap, ecfg, asof=snap.fetched_at, move_to=move_to)
    summary = summarize(res, cfg.levels)
    if held_why and res.forward and res.forward.get("options_live") is False:
        # held at the close, and why: in the log and with the levels (the 8 Dec 1:16 AM CT pass held without a word);
        # only where these options are not trading (SPXW trades overnight from 8:15 PM ET, so ES is held only between 6 PM and then)
        log.warning("%s levels held at the close: %s", cfg.market, held_why)
        summary["warnings"].append(f"levels held at the close: {held_why}")
    summary["extras"] = compute_extras(snap, ecfg, res)
    summary["chain"] = snap.source
    if snap.source == "tradier" and res.status != "UNAVAILABLE":
        from . import heavy
        try:
            summary["heavy"] = heavy.made_of(res.rows, res.by_strike, res.spot, summary.get("ranked") or {})     # what the heavy lines are made of
        except Exception:                                         # noqa: BLE001 - it never costs a pass
            log.exception("%s: the parts of the heavy lines failed", cfg.market)
    summary["provider"] = getattr(provider, "last_label", None) or getattr(provider, "label", getattr(provider, "name", "?").upper())
    store_key = f"{cfg.market}-{summary['provider']}"   # each source has its own history
    # compare with the last USABLE result: one blanked refresh must not make the next good one look like
    # every level "appeared" and the regime changed from UNAVAILABLE (stress test F1)
    prev = store.latest(store_key, usable=True) if store else None
    regime.apply(summary, res.rows, snap.fetched_at, prev)               # a side only when five sign guesses agree
    steady.apply(summary, res.by_strike, snap.fetched_at, prev)          # a wall stays until another strike is clearly bigger
    near = summary["extras"].get("nearest") or {}
    if near.get("expiration"):                                           # and C1 to Ab3 until another place is
        steady.apply_names(summary, steady.of_expiry(res.rows, near["expiration"]), snap.fetched_at, prev)
    session_move.apply(summary, store.root / store_key if store else None, snap.fetched_at)   # one expected move a session
    summary["heat"] = heat_profile(res)                    # net GEX by price band, for the heatmap history
    summary["clock"] = _clock(res, snap, ecfg, summary)    # the charm clock: today's chain at later times (model)
    from . import bands
    bands.offer(cfg.market, res, snap, ecfg, summary)      # the level bands: computed in the background (local app)
    if snap.source == "occ+vix":
        backup_trim(summary)
    elif snap.source == "occ+lse":
        # the full ladder (C1-C7, P1-P7, Ab1-Ab3, the 0DTE flip, the largest -GEX): each strike has its own vol here,
        # unlike the VIX-family curve that the trim was set for (owner, 2 Dec 2026: "get my levels back"). Still an
        # estimate: the note marks it, and the paste says prov=OCCLSE and zgs=E. The smile's fit report stays local.
        info = getattr(provider, "smile_info", None) or None
        live = (info or {}).get("live")
        summary["backup"] = ("OCC open interest + today's live per-strike smile (LSE trades): an estimate"
                             + ("" if live["zero_dte"] else " (no 0DTE smile yet)") if live else
                             "OCC open interest + the previous session's per-strike smile: an estimate (0DTE left out)")
        summary["smile"] = info
    summary["etf_ratio"] = snap.etf_ratio                  # exact, for the level bands' ratio range (gexsys/bands.py)
    summary["market"] = cfg.market
    summary["options_source"] = cfg.source
    summary["tv_ref_symbol"] = src.tv_symbol
    summary["ref_time"] = snap.spot_time.isoformat() if snap.spot_time else None
    if res.forward and res.forward.get("moved_at"):
        summary["ref_time"] = res.forward["moved_at"]          # the futures bar the reference came from
    elif _forward_overnight(res.forward, snap.fetched_at):
        # Cboe's overnight session: the reference is the option quotes' own parity forward, so it has their time, not
        # the index's Friday close (site sweep, 14 Dec 2026: "Dec 11, 4:00 PM ET" over a Monday 1:31 AM price)
        summary["ref_time"] = snap.fetched_at.isoformat()

    summary["etf"] = next((c.root for c in snap.contracts if c.group_strike is not None), None)
    mapped, map_note = None, ""
    fprice, ftime, fmode, sprice, stime = _futures_ref(cfg, snap, futures_ref, provider, prev)
    method = cfg.method
    try:
        ctx = MappingContext(cfg.market, cfg.source, method, fprice, ftime, sprice, stime,
                             max_skew_s=float(cfg.mapping.get("max_skew_s", 60)),
                             calendar_spread=cfg.mapping.get("calendar_spread"))
        if method in ("ratio", "offset") and fprice is None:
            map_note = "no futures reference in service; mapping is done live in TradingView"
        elif res.status != "UNAVAILABLE":
            mapped = map_summary(summary, ctx)
            mapped.pop("names", None)                          # the averages behind C1 to Ab3, in index prices: for the next calculation only
            mapped["mapping"]["futures_ref_mode"] = fmode
            # futures-space equivalent of the options reference price (for distances on the website)
            mapped["futures_equiv_of_ref"] = ctx.map_price(res.spot or snap.spot)   # the engine's reference (forward path: F0)
            mapped["clock"] = _clock_mapped(summary.get("clock"), lambda p: futures_price(p, ctx.factor, ctx.offset, mapped["tick_size"]))
    except MappingError as e:
        map_note = f"mapping refused: {e}"
        summary["warnings"].append(map_note)
    summary["mapping_note"] = map_note

    from . import why
    try:
        moved = why.offer(store_key, res, snap, ecfg, summary)   # why each moved level moved since the last pass
    except Exception:                                             # noqa: BLE001 - the split never costs a pass
        log.exception("%s: the why-moved split failed", store_key)
        moved = None
    if moved:
        summary["why"] = moved
    if prev and prev.get("seeded"):           # history restored from the state-seed branch: levels only, not a full result
        prev = None
    # the direction shown: a new one counts once it has lasted (from the index prices, as saved and as the plan reads them)
    lean = bias_lean(summary, snap.fetched_at, prev)
    if lean:
        summary["lean"] = lean
        if mapped:
            mapped["lean"] = lean
    delta = eng.diff(prev, summary) if prev else None
    gq = "SYN" if snap.spot_quality == Quality.SYNTHETIC else _greeks_label(res)
    factor = mapped["mapping"]["factor"] if mapped else None
    offset = mapped["mapping"]["offset"] if mapped else 0.0
    payload = pine_payload(summary, cfg.market, cfg.source, method, factor=factor, offset=offset,
                           greeks_quality=gq, delta=delta,
                           provider=summary["provider"]) if res.status != "UNAVAILABLE" else ""
    clock.append(_time.perf_counter())
    if store:
        # the saved copy keeps the mapping it was shown with, so a replay maps each snapshot as it was (gexsys/timeline.py)
        store.save(store_key, dict(summary, futures_map=_saved_map(mapped["mapping"])) if mapped else summary, raw=snap)
    # compare like with like: the stored previous summary is in index points, so is `summary`
    # (comparing it with the futures-mapped levels reported the basis as a several-hundred-tick "shift")
    # an outage is reported by the stale check, not as level alerts
    fired = alerts.evaluate(cfg.market, prev, summary, FUTURES[cfg.market].tick_size) if alerts and res.status != "UNAVAILABLE" else []
    clock.append(_time.perf_counter())
    if took is not None:
        took.update({part: round(b - a, 3) for part, a, b in zip(("chain", "levels", "saved"), clock, clock[1:])})
    return {
        "summary": summary, "mapped": mapped, "delta": delta, "pine": payload, "alerts": fired,
        "bias": compute_bias(mapped or summary, datetime.now(timezone.utc)),
        "profile": [{"price": p, "net": v} for p, v in res.profile],
        "by_strike": [{"strike": k, "call": v["call"], "put": v["put"], "net": v["net"]}
                      for k, v in res.by_strike.items()],
        "ladder": build_ladder(res, snap) if res.status != "UNAVAILABLE" else None,
        "computed_at": datetime.now(timezone.utc).isoformat(),
    }


def _clock(res, snap, ecfg, summary: dict) -> dict:
    """The charm clock for this calculation (gexsys/clock.py), timed; a failure is reported, never raised."""
    if res.status == "UNAVAILABLE":
        return {"status": "unavailable", "reason": "no calculation", "version": clk.VERSION}
    t0 = _time.perf_counter()
    try:
        em = (summary.get("extras") or {}).get("expected_move") or {}
        out = clk.clock(res, snap, ecfg, levels=clk.levels_of(summary), sigma=em.get("daily_points"), walls=clk.walls_of(summary))
    except Exception as e:                               # the levels must not fail because the clock did
        log.exception("charm clock failed")
        out = {"status": "unavailable", "reason": f"clock failed: {type(e).__name__}", "version": clk.VERSION}
    clk.TIMING[summary.get("underlying") or "?"] = round(_time.perf_counter() - t0, 3)   # for Data health, not the result
    return out


def _clock_mapped(c: Optional[dict], to_fut) -> Optional[dict]:
    """The clock's prices in futures, as every other live level's (mapping.futures_price); percentages and flow unchanged."""
    if not c or c.get("status") != "ok":
        return c
    m = lambda x: None if x is None else to_fut(x)
    hs = [dict(h, zero_gamma=m(h["zero_gamma"]), call_wall=m(h["call_wall"]), put_wall=m(h["put_wall"])) for h in c["horizons"]]
    return dict(c, horizons=hs, pin_candidate=m(c.get("pin_candidate")), ref_price=m(c.get("ref_price")),
                levels_at={k: m(v) for k, v in (c.get("levels_at") or {}).items()})


def _greeks_label(res) -> str:
    qs = {r.gamma_quality for r in res.rows}
    if qs == {Quality.PROVIDER_CALC}:
        return "PROV"
    if qs == {Quality.MODEL_CALC}:
        return "CALC"
    return "MIX" if qs else "NA"
