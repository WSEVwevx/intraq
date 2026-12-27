"""Gamma-exposure (GEX) calculation engine.

Conventions (see docs/METHODOLOGY.md for the full derivation)
-------------------------------------------------------------
For one contract i:

    base_i = s_i * OI_i * Gamma_i * M_i          change in underlying-equivalent delta per 1.0 point

    UNIT "delta_per_point" :  base_i
    UNIT "usd_per_point"   :  base_i * S          change in dollar delta per 1.0 point move
    UNIT "usd_per_1pct"    :  base_i * S * S * 0.01   change in dollar delta for a 1% move (default)

M_i is "notional units per point of underlying": 100 shares for SPX/NDX/SPY/QQQ
options, $50 for ES options, $20 for NQ options.  With that definition the same
formula yields dollars for equity-style and futures options alike.

s_i is the *assumed* dealer positioning sign.  Public open interest does not
reveal who is long or short; every sign convention is a modelling assumption.
"""
from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Optional

from .models import ChainSnapshot, OptionContract, OptionType, Quality, SourceKind
from . import marketcal, parity, pricing, strike_vol
from .providers.common import rebase_etf

try:                      # optional: the runtime is the standard library; numpy only makes the profile faster
    import numpy as _np
except ImportError:       # pragma: no cover - the hosted build has no numpy: the loop below gives the same numbers
    _np = None
NUMPY_MIN = 500           # contracts: below this the plain loop is as fast
NUMPY_CHUNK = 4096        # contracts per block: 201 x 4096 doubles per temporary, about 6.6 MB

YEAR_SECONDS = 365.0 * 24 * 3600

POSITIONING_MODELS = {
    # name: (call sign, put sign, description)
    "conventional": (1.0, -1.0, "Conventional approximation: dealers assumed long call gamma, short put gamma "
                                "(customers assumed to sell calls / buy puts). NOT observed positioning."),
    "dealer_short_all": (-1.0, -1.0, "Dealers assumed short all options (customers net long calls and puts)."),
    "dealer_long_all": (1.0, 1.0, "Dealers assumed long all options (customers net short calls and puts)."),
}

UNITS = {
    "usd_per_1pct": "USD change in dealer delta for a 1% underlying move",
    "usd_per_point": "USD change in dealer delta for a 1.0 point underlying move",
    "delta_per_point": "Underlying-equivalent units of delta change per 1.0 point move",
}


class ConfigError(ValueError):
    pass


@dataclass
class EngineConfig:
    positioning: str = "conventional"
    call_sign: Optional[float] = None       # only for positioning == "custom"
    put_sign: Optional[float] = None
    unit: str = "usd_per_1pct"
    include_0dte: bool = True
    max_dte: float = 45.0                   # calendar days
    expirations: Optional[list[str]] = None  # explicit ISO dates (YYYY-MM-DD) among those the chain was fetched for; max_dte then has no say
    grid_pct: float = 0.05                  # zero-gamma search range: spot * (1 +/- grid_pct)
    grid_steps: int = 201
    regime_band: float = 0.05               # |net|/gross below this -> INDETERMINATE
    zero_gamma_band_pct: float = 0.0015     # spot within this of zero gamma -> INDETERMINATE
    max_spot_age_s: float = 900.0
    min_profile_coverage: float = 0.8       # share of gross GEX that must be re-priceable for zero gamma
    recompute_greeks: str = "missing_only"  # missing_only | always
    max_far_share: float = 0.5              # >this share of gross from strikes >10% away -> data implausible
    forward_math: bool = False              # quoted options (Tradier): each expiry on its own parity forward and discount
                                            # (gexsys/parity.py), one volatility per strike (gexsys/strike_vol.py); the
                                            # same-day forward places the levels

    def signs(self) -> tuple[float, float]:
        if self.positioning == "custom":
            if self.call_sign is None or self.put_sign is None:
                raise ConfigError("positioning='custom' requires call_sign and put_sign")
            if self.call_sign not in (-1.0, 1.0, -1, 1) or self.put_sign not in (-1.0, 1.0, -1, 1):
                raise ConfigError("custom signs must be +1 or -1")
            return float(self.call_sign), float(self.put_sign)
        if self.positioning not in POSITIONING_MODELS:
            raise ConfigError(f"unknown positioning model {self.positioning!r}; "
                              f"choose one of {sorted(POSITIONING_MODELS) + ['custom']}")
        c, p, _ = POSITIONING_MODELS[self.positioning]
        return c, p

    def validate(self) -> None:
        self.signs()
        if self.unit not in UNITS:
            raise ConfigError(f"unknown unit {self.unit!r}; choose one of {sorted(UNITS)}")
        if not 0 < self.grid_pct <= 0.5:
            raise ConfigError("grid_pct must be in (0, 0.5]")
        if self.grid_steps < 11:
            raise ConfigError("grid_steps must be >= 11")
        if self.max_dte < 0:
            raise ConfigError("max_dte must be >= 0")
        if self.recompute_greeks not in ("missing_only", "always"):
            raise ConfigError("recompute_greeks must be 'missing_only' or 'always'")
        if self.expirations:
            for e in self.expirations:
                try:
                    datetime.strptime(e, "%Y-%m-%d")
                except ValueError as ex:
                    raise ConfigError(f"invalid expiration {e!r}: expected YYYY-MM-DD") from ex


def unit_scale(unit: str, s: float) -> float:
    if unit == "delta_per_point":
        return 1.0
    if unit == "usd_per_point":
        return s
    if unit == "usd_per_1pct":
        return s * s * 0.01
    raise ConfigError(f"unknown unit {unit!r}")


def convert_units(value: float, from_unit: str, to_unit: str, s: float) -> float:
    """Convert an aggregate exposure between units at the same reference price s."""
    return value / unit_scale(from_unit, s) * unit_scale(to_unit, s)


@dataclass
class ContractExposure:
    contract: OptionContract
    t_years: float
    dte: float
    gamma: float
    gamma_quality: Quality
    iv: Optional[float]
    sign: float
    exposure: float
    carry: Optional[tuple[float, float]] = None   # (c_T = F_T / the price it goes with, DF): priced on its own forward
    iv_source: str = ""                           # forward_math: "quote" | "between" | "beyond" (gexsys/strike_vol.py)
                                                  # | "vendor" | "nearest strike"


@dataclass
class GexResult:
    underlying: str
    source_kind: str
    source: str
    asof: datetime
    spot: float
    spot_quality: str
    unit: str
    positioning: str
    positioning_note: str
    basket: list[str]
    rows: list[ContractExposure]
    by_strike: dict[float, dict]
    by_expiry: dict[str, dict]
    by_dte_bucket: dict[str, dict]
    totals: dict
    profile: list[tuple[float, float]]
    profile_coverage: float
    zero_gamma: Optional[float]
    zero_gamma_crossings: list[float]
    zero_gamma_status: str
    regime: str
    expected_move: Optional[dict]
    gamma_weighted_distance: Optional[float]
    near_spot_concentration: Optional[float]
    excluded: dict
    warnings: list[str] = field(default_factory=list)
    status: str = "OK"   # OK | DEGRADED | UNAVAILABLE
    forward: Optional[dict] = None   # forward_math: the reference used and each (root, expiry)'s parity fit
    smiles: dict = field(default_factory=dict)   # forward_math: {(root, expiration): strike_vol.Smile}, the ETF's in its own prices


DTE_BUCKETS = [("0DTE", 0, 1), ("1DTE", 1, 2), ("2-7D", 2, 8), ("8-30D", 8, 31), ("31D+", 31, 10_000)]


def _bucket(dte_days: float) -> str:
    whole = math.floor(dte_days)
    for name, lo, hi in DTE_BUCKETS:
        if lo <= whole < hi:
            return name
    return "31D+"


def _is_futures(snap: ChainSnapshot) -> bool:
    return snap.source_kind == SourceKind.FUTURES


# warnings that make a result DEGRADED (the levels stand, but the inputs were not whole or not fresh)
DEGRADING = ("stale", "may be corrupt", "options not used")
MAX_IV = strike_vol.MAX_VOL     # 500%: delayed chains quoted 600-700% "IVs" for deep in-the-money SPX calls that are pure intrinsic
                                # value; gamma at such a vol is invented, so they count as missing (stress test B1, 2026-11-10)


def contract_q(c: OptionContract, snap: ChainSnapshot) -> float:
    """The carry yield for this contract: futures options use the rate (Black-76); a converted ETF option keeps
    its ETF's dividend yield (stress test B1, 2026-11-10: QQQ legs valued with NDX's 0.7% instead of QQQ's 0.6%
    had their gamma 0.13% off, so the conversion did not conserve dollar gamma)."""
    if _is_futures(snap):
        return snap.rate
    return c.div_yield if c.div_yield is not None else snap.div_yield


def _contract_gamma_at(c: OptionContract, s: float, t: float, iv: float, snap: ChainSnapshot) -> float:
    return pricing.model_gamma(s, c.strike, t, snap.rate, contract_q(c, snap), iv, _is_futures(snap))


def _solve_iv(c: OptionContract, s: float, t: float, snap: ChainSnapshot) -> Optional[float]:
    """The IV of a two-sided quote's mid (bid above zero, as the Tradier provider's "two-sided"). A 0.00 bid is no
    market: a far call quoted 0.00 / 4.00 has a 2.00 mid worth nothing, and its solve put IVs far too high into the
    smile beside strikes the vendor had right (NQ, 14 Dec 2026, just after the open: net GEX about 1% off the recount)."""
    mid = c.mid
    if mid is None or not (c.bid or 0) > 0:
        return None
    q = contract_q(c, snap)
    return pricing.implied_vol(mid, s, c.strike, t, snap.rate, q, c.option_type == OptionType.CALL,
                               pricing.QUOTE_TOL, pricing.QUOTE_MAX_VOL_ERR)


def select_basket(snap: ChainSnapshot, cfg: EngineConfig, asof: datetime) -> list[datetime]:
    exps = []
    explicit = set(cfg.expirations or [])
    # max_dte counts from the session's opening bell, so one session has one set, from the evening before (marketcal.globex_date).
    # Counted from now, the AM-settled monthly came in at 9:30:00 on a Tuesday, 45 days before it ends: at the bell the levels
    # jumped off the plan frozen minutes earlier (until 27 Dec 2026). In ET's own days: a clock change moves nothing
    last = marketcal.rth_open_dt(marketcal.globex_date(asof)) + timedelta(days=cfg.max_dte)
    for e in snap.expirations():
        if e <= asof:
            continue
        is_0dte = e.date() == asof.astimezone(e.tzinfo).date()
        if explicit:
            if e.date().isoformat() in explicit:
                exps.append(e)
            continue
        if is_0dte and not cfg.include_0dte:
            continue
        if e <= last:
            exps.append(e)
    return exps


def compute(snap: ChainSnapshot, cfg: Optional[EngineConfig] = None, asof: Optional[datetime] = None,
            move_to: Optional[dict] = None) -> GexResult:
    """move_to: {"price", "time", "label"}, an index price implied by the futures (gexsys/basis.py futures_implied).
    Used only on the forward path while these options do not trade: each IV stays solved on the last session's quotes and
    the forward they give, and gamma, the exposure scale, the walls and zero gamma are priced at this price (sticky
    strike, as gamma_profile). Without it the levels repeat the close all night (owner, 8 Dec 2026)."""
    cfg = cfg or EngineConfig()
    cfg.validate()
    asof = asof or snap.fetched_at
    if asof.tzinfo is None:
        raise ConfigError("asof must be timezone-aware")
    call_sign, put_sign = cfg.signs()
    pos_note = POSITIONING_MODELS.get(cfg.positioning, (0, 0, f"Custom signs: calls {call_sign:+.0f}, puts {put_sign:+.0f}"))[2]
    warnings = list(snap.warnings)
    excluded = {"zero_or_missing_oi": 0, "missing_greeks": 0, "expired_or_outside_basket": 0}

    if snap.spot is None or snap.spot <= 0 or not math.isfinite(snap.spot):
        return _unavailable(snap, cfg, asof, pos_note, "underlying reference price unavailable")
    s = snap.spot
    if snap.spot_time is not None and (asof - snap.spot_time).total_seconds() > cfg.max_spot_age_s:
        warnings.append(f"underlying price is stale ({(asof - snap.spot_time).total_seconds():.0f}s old)")
    if snap.spot_quality == Quality.SYNTHETIC and "SYNTHETIC data - not market data" not in warnings:
        warnings.append("SYNTHETIC data - not market data")

    basket = select_basket(snap, cfg, asof)
    basket_set = set(basket)
    if not basket:
        return _unavailable(snap, cfg, asof, pos_note, "no expirations in selected basket")

    smiles, fwd_info = {}, None
    if cfg.forward_math and not _is_futures(snap):
        quoted = s
        # fitted over the whole configured chain even when cfg.expirations picks one expiry (the first-expiry tags,
        # gexsys/extras.py): a short expiry's discount comes from the long ones, and the reference from today's
        fit_set = basket_set if not cfg.expirations else set(select_basket(snap, replace(cfg, expirations=None), asof))
        s, fits, fwd_info = forward_terms(snap, fit_set | basket_set, s, asof)
        warnings += fwd_info.pop("warnings")
        smiles = index_smiles(snap, basket_set, fits, fwd_info, asof)
        smiles.update((k, v) for k, v in (snap.etf_smiles or {}).items() if k[1] in basket_set)
        # converted ETF options onto the reference's basis (their ratio was taken against the quoted index price). In
        # the cash session only: outside it both prices of the ratio are the last close's, and only the reference has
        # moved since. Rebased then, every SPY strike sat well too low before the 22 Dec 2026 open
        basis = s / quoted if marketcal.session_state(asof) == "RTH" else 1.0
        snap = replace(snap, contracts=rebase_etf(snap.contracts, basis))
        fwd_info["etf_rebase"] = basis
    at, interest = s, 1.0                         # the price gamma is priced at, and what the carry of an earlier session's quotes loses
    if move_to and fwd_info is not None and fwd_info.get("options_live") is False:
        # the price is the next session's index, the futures over that session's ratio. An expiry's forward moves with
        # the futures themselves, so its ratio to that price loses the interest between the two sessions (23 to 24 Dec
        # 2026: four days, 11 NDX points)
        at, interest = float(move_to["price"]), float(move_to.get("interest") or 1.0)
        fwd_info.update(held_reference=s, reference=at, reference_source=move_to["label"],
                        moved_at=move_to["time"].isoformat(),
                        moved_futures=move_to.get("futures"), moved_basis=move_to.get("basis"),
                        moved_interest=interest)
    elif fwd_info is not None and fwd_info["options_live"]:
        # SPXW trades overnight and SPY's options do not: theirs are the last session's quotes under tonight's price
        interest = parity.settle_carry(snap.rate, snap.div_yield, marketcal.last_close(asof).astimezone(marketcal.NY).date(),
                                       marketcal.globex_date(asof))
    session = marketcal.globex_date(asof)
    if fwd_info is not None:
        lent = sister_smiles(smiles, snap.contracts, at, interest, session, asof)
        smiles.update(lent)
        fwd_info["lent"] = [{"root": k[0], "expiry": k[1].isoformat(), "by": s.lent_by[0], "quoted": len(s.quotes)} for k, s in sorted(lent.items())]
    rows: list[ContractExposure] = []
    scale = unit_scale(cfg.unit, at)
    # the fallback when a contract has no volatility of its own (a strike no quote speaks for in an expiry without any; on the
    # old path neither an IV nor a solvable mid, typically deep in the money, where the mid sits below intrinsic value):
    # every basket contract's own, by (root, expiry), read by borrow_iv (docs/METHODOLOGY.md, "IV order"). Built before
    # any contract borrows, so the result never depends on the order of the feed.
    n_borrowed = 0
    usable = lambda v: v is not None and 0 < v <= MAX_IV
    own: dict[int, tuple] = {}                    # id(contract) -> (volatility, where it is from)
    for c in snap.contracts:
        if c.expiration not in basket_set:
            continue
        sm = smiles.get((c.root, c.expiration))
        if sm is not None:
            iv, src = sm.vols.get(c.strike if c.own_strike is None else c.own_strike) or (None, "")
            if iv is None:
                iv, src = next((v for v in (c.vendor_iv, c.iv) if usable(v)), None), "vendor"
        else:
            iv, src = c.iv if usable(c.iv) else None, ""
            if iv is None:
                tq = (c.expiration - (c.greeks_time or asof)).total_seconds() / YEAR_SECONDS
                iv = _solve_iv(c, s, tq, snap) if tq > 0 else None
                iv = iv if usable(iv) else None
        if iv is not None:
            own[id(c)] = (iv, src)
    smile = iv_smiles((c, own[id(c)][0]) for c in snap.contracts if id(c) in own)
    for c in snap.contracts:
        if c.expiration not in basket_set:
            excluded["expired_or_outside_basket"] += 1
            continue
        if c.open_interest is None or c.open_interest <= 0:
            excluded["zero_or_missing_oi"] += 1
            continue
        t = (c.expiration - asof).total_seconds() / YEAR_SECONDS
        sm = smiles.get((c.root, c.expiration))
        if sm is not None:
            iv, src = own.get(id(c)) or (borrow_iv(smile, c.root, c.expiration, c.strike), "nearest strike")
            ct = sm.forward / sm.made_at * (interest if sm.made_on < session else 1.0)
            gamma = parity.spot_gamma(ct * at, c.strike, t, sm.df, iv, ct) if iv is not None else None
            if gamma is None or not math.isfinite(gamma) or gamma < 0:
                excluded["missing_greeks"] += 1
                continue
            n_borrowed += src == "nearest strike"
            fwd_info["iv_source"][src] = fwd_info["iv_source"].get(src, 0) + 1
            sign = call_sign if c.option_type == OptionType.CALL else put_sign
            rows.append(ContractExposure(c, t, t * 365.0, gamma, Quality.MODEL_CALC, iv, sign,
                                         sign * c.open_interest * gamma * c.multiplier * scale, (ct, sm.df), src))
            continue
        if fwd_info is not None:
            fwd_info["old_path"] += 1
        iv = c.iv if usable(c.iv) else None      # a vendor IV above MAX_IV is a placeholder, not a vol
        gamma, gq = c.gamma, c.greeks_quality
        need = gamma is None or cfg.recompute_greeks == "always"
        if need:
            if iv is None:
                # solved at the quote's own time (the feed is delayed: greeks_time), priced at asof (above)
                iv = own[id(c)][0] if id(c) in own else None
            if iv is None:
                iv = borrow_iv(smile, c.root, c.expiration, c.strike)
                n_borrowed += iv is not None
            if iv is not None and iv > 0:
                gamma, gq = _contract_gamma_at(c, at, t, iv, snap), Quality.MODEL_CALC
            elif cfg.recompute_greeks == "always":
                gamma = None              # never fall back to the vendor's rounded gamma in this mode
        if gamma is None or not math.isfinite(gamma) or gamma < 0:
            excluded["missing_greeks"] += 1
            continue
        sign = call_sign if c.option_type == OptionType.CALL else put_sign
        exp_val = sign * c.open_interest * gamma * c.multiplier * scale
        rows.append(ContractExposure(c, t, t * 365.0, gamma, gq, iv, sign, exp_val))

    if not rows:
        return _unavailable(snap, cfg, asof, pos_note, "no contracts with both open interest and gamma")
    s = at                                        # everything from here (walls, zero gamma, the result) is at that price
    # Plausibility guard: real chains concentrate gamma near the money.  If most exposure sits far
    # away, the source's OI/IV near the money is missing or broken (e.g. a feed blanked overnight) - refuse.
    gross0 = sum(abs(r.exposure) for r in rows)
    far = sum(abs(r.exposure) for r in rows if abs(r.contract.strike / s - 1.0) > 0.10)
    if gross0 > 0 and far / gross0 > cfg.max_far_share:
        return _unavailable(snap, cfg, asof, pos_note,
                            f"data implausible: {far / gross0:.0%} of exposure is >10% from price "
                            "(near-the-money open interest/IV missing at this source)")

    by_strike: dict[float, dict] = {}
    by_expiry: dict[str, dict] = {}
    by_bucket: dict[str, dict] = {}
    for r in rows:
        k = r.contract.level_strike
        d = by_strike.setdefault(k, {"call": 0.0, "put": 0.0, "net": 0.0, "abs": 0.0, "call_oi": 0.0, "put_oi": 0.0})
        side = "call" if r.contract.option_type == OptionType.CALL else "put"
        d[side] += r.exposure
        d[side + "_oi"] += r.contract.open_interest
        d["net"] += r.exposure
        d["abs"] += abs(r.exposure)
        ek = r.contract.expiration.date().isoformat()
        e = by_expiry.setdefault(ek, {"call": 0.0, "put": 0.0, "net": 0.0, "abs": 0.0, "dte": round(r.dte, 3)})
        e[side] += r.exposure
        e["net"] += r.exposure
        e["abs"] += abs(r.exposure)
        b = by_bucket.setdefault(_bucket(r.dte), {"net": 0.0, "abs": 0.0})
        b["net"] += r.exposure
        b["abs"] += abs(r.exposure)
    by_strike = dict(sorted(by_strike.items()))

    nets = [v["net"] for v in by_strike.values()]
    gross = sum(abs(r.exposure) for r in rows)
    totals = {
        "net": sum(r.exposure for r in rows),
        "call": sum(r.exposure for r in rows if r.contract.option_type == OptionType.CALL),
        "put": sum(r.exposure for r in rows if r.contract.option_type == OptionType.PUT),
        "gross": gross,
        "positive_strikes_sum": sum(n for n in nets if n > 0),
        "negative_strikes_sum": sum(n for n in nets if n < 0),
        "contracts_used": len(rows),
    }

    profile, coverage = gamma_profile(rows, snap, cfg, s)
    crossings = find_crossings(profile)
    if coverage < cfg.min_profile_coverage:
        zg, zg_status = None, f"UNAVAILABLE: only {coverage:.0%} of gross GEX has IV for re-pricing"
        warnings.append(zg_status)
    elif not crossings:
        zg, zg_status = None, f"NO CROSSING within +/-{cfg.grid_pct:.1%} of reference"
    else:
        zg = min(crossings, key=lambda x: abs(x - s))
        zg_status = "ESTIMATE" if len(crossings) == 1 else f"ESTIMATE ({len(crossings)} crossings; nearest to reference selected)"

    regime = classify_regime(totals["net"], gross, s, zg, cfg)
    em = expected_move(rows, snap, s, asof)
    gw = sum(abs(v["net"]) * abs(k - s) for k, v in by_strike.items())
    gabs = sum(abs(v["net"]) for v in by_strike.values())
    near = sum(v["abs"] for k, v in by_strike.items() if abs(k - s) <= 0.01 * s)

    status = "OK"
    if excluded["missing_greeks"] > 0:
        warnings.append(f"{excluded['missing_greeks']} contracts excluded for missing Greeks/IV")
    if n_borrowed:
        warnings.append(f"{n_borrowed} contracts without a usable IV used the nearest strike's IV (same expiration)")
    # stale prices, a damaged feed, or the ETF chain dropped because its price was wrong: say so
    if any(m in w for w in warnings for m in DEGRADING) or coverage < cfg.min_profile_coverage:
        status = "DEGRADED"

    return GexResult(
        underlying=snap.underlying, source_kind=snap.source_kind.value, source=snap.source, asof=asof,
        spot=s, spot_quality=snap.spot_quality.value, unit=cfg.unit, positioning=cfg.positioning,
        positioning_note=pos_note, basket=[e.date().isoformat() for e in basket], rows=rows,
        by_strike=by_strike, by_expiry=by_expiry, by_dte_bucket=by_bucket, totals=totals,
        profile=profile, profile_coverage=coverage, zero_gamma=zg, zero_gamma_crossings=crossings,
        zero_gamma_status=zg_status, regime=regime, expected_move=em,
        gamma_weighted_distance=(gw / gabs) if gabs else None,
        near_spot_concentration=(near / gross) if gross else None,
        excluded=excluded, warnings=warnings, status=status, forward=fwd_info, smiles=smiles,
    )


def forward_terms(snap: ChainSnapshot, basket: set, s: float, asof: datetime) -> tuple[float, dict, dict]:
    """Parity fits for the European index contracts in the basket (gexsys/parity.py), and two prices of the index: the
    reference, where the levels are placed (the same-day expiry's forward, its carry to the close being under a point; else
    the nearest expiry's, carried back; else the quoted price), and the price the quotes were made at. In the session they
    are one. While the options do not trade the reference is the index's last close, but the quotes are later: NDX options
    are quoted to 4:15 PM ET and SPXW to 5:00. Taken over the close, as until 26 Dec 2026, their forwards held the move in
    between, and the futures' price tonight holds it again: NQ's evening, premarket and 9:30 levels were off by that much.
    Returns (reference, {(root, expiry): Fit usable for pricing}, info for the result)."""
    groups: dict = {}
    v5 = {"pass": 0}
    for c in snap.contracts:
        if c.expiration not in basket or c.exercise_style != "european" or c.div_yield is not None:
            continue
        why = parity.quote_check(c.root, c.bid, c.ask)
        v5[why or "pass"] = v5.get(why or "pass", 0) + 1
        if why is None:
            t = (c.expiration - asof).total_seconds() / YEAR_SECONDS
            groups.setdefault((c.root, c.expiration), (t, {}))[1].setdefault(c.strike, {})[c.option_type] = c
    legs = {}
    for key, (t, by_k) in groups.items():
        lg = [parity.Leg(k, d[OptionType.CALL].mid, d[OptionType.PUT].mid,
                         d[OptionType.CALL].ask - d[OptionType.CALL].bid, d[OptionType.PUT].ask - d[OptionType.PUT].bid)
              for k, d in by_k.items() if OptionType.CALL in d and OptionType.PUT in d]
        legs[key] = (t, lg)
    fits = parity.fit_chain(legs, s, snap.rate) if legs else {}
    usable = {k: f for k, f in fits.items() if parity.close_enough(f)}
    today = asof.astimezone(marketcal.NY).date()
    # both prices come from an expiry that still trades. On a monthly expiry morning the AM-settled SPX is over since the
    # evening before: 18 Dec 2026, 9:20 ET, its quotes were Thursday 5:00 PM's and said another price than SPXW and the future
    nearest = min((f for k, f in usable.items() if _trades(k, asof)), key=lambda f: f.t, default=None)
    # live quotes: the cash session, or Cboe's overnight hours for its roots (from 20:15 ET: until then ES showed the 17:00
    # quotes as "now", off the future; 24 Dec 2026)
    live = marketcal.session_state(asof) == "RTH" or bool(nearest and nearest.root in marketcal.GTH_ROOTS and marketcal.gth_quotes(asof))
    ref, ref_src = s, "quoted price (no parity forward fitted)"
    made, day = s, marketcal.globex_date(asof) if live else marketcal.last_close(asof).astimezone(marketcal.NY).date()
    if nearest and live:
        ends = nearest.expiry.astimezone(marketcal.NY).date()
        if ends == today:
            made, ref_src = nearest.forward, f"{nearest.root} {today.isoformat()} parity forward"
        else:
            # no usable expiry today (the last minutes, a weekend): the nearest forward carried back, with the fit's own
            # rate and the configured dividend yield, never Tradier's index "last"
            made = nearest.forward / parity.carry(nearest.rate, snap.div_yield, day, nearest.expiry, nearest.t)
            paid = max(0, (marketcal.settlement_date(ends) - marketcal.settlement_date(day)).days)
            ref_src = (f"{nearest.root} {ends.isoformat()} parity forward carried back "
                       f"{paid} settlement day{'s' * (paid != 1)} (r {nearest.rate:.2%}, q {snap.div_yield:.2%})")
        ref = made
    elif nearest:
        # the cash market is closed and these options do not trade now: the levels stay at the index's close (or move
        # with the futures), and their quotes go with the price of their own last minutes
        ref_src = f"quoted price (the market is closed and {nearest.root} options do not trade now)"
        made = nearest.forward / parity.carry(nearest.rate, snap.div_yield, day, nearest.expiry, _left_then(nearest.expiry, asof))
    warnings = []
    failed = [f"{k[0]} {k[1].date().isoformat()}: {f.why}" for k, f in fits.items() if k not in usable]
    if failed:
        warnings.append(f"{len(failed)} expiries without a parity forward use the set rate and dividend yield: " + "; ".join(failed[:3]))
    info = {"reference": ref, "reference_source": ref_src, "options_live": live, "quoted_price": s, "made_at": made,
            "made_on": day.isoformat(), "v5": v5, "old_path": 0, "iv_source": {},
            "fits": [{"root": k[0], "expiry": k[1].isoformat(), "t_days": round(f.t * 365, 4), "forward": f.forward,
                      "df": f.df, "rate": f.rate, "method": f.method, "n": f.n, "resid_rms": f.resid_rms,
                      "ok": k in usable, "why": "" if k in usable else f.why, "fallback": f.fallback}
                     for k, f in sorted(fits.items(), key=lambda kv: kv[1].t)],
            "warnings": warnings}
    if snap.etf_fits:
        info["etf_fits"] = snap.etf_fits
    return ref, usable, info


def _trades(key: tuple, asof: datetime) -> bool:
    """Whether the options of a (root, expiration) can still trade."""
    return asof < marketcal.option_trades_until(key[1].astimezone(marketcal.NY).date(), key[0])


def _left_then(expiry: datetime, asof: datetime) -> float:
    """The years an expiry had left at the last close."""
    return (expiry - marketcal.last_close(asof)).total_seconds() / YEAR_SECONDS


def index_smiles(snap: ChainSnapshot, basket: set, fits: dict, info: dict, asof: datetime) -> dict:
    """{(root, expiration): strike_vol.Smile} for every index expiry in the basket. The price its quotes were made at is the pass's
    (info["made_at"]), but for a later expiry held from an earlier pass (OptionContract.asked_price), and for one that no
    longer trades while the others do: that one's quotes are older than any price at hand, so its forward goes with the price
    its own carry gives. An expiry without a forward of its own gets the price x the carry of the set rate and dividend yield."""
    by: dict = {}
    for c in snap.contracts:
        if c.expiration in basket and c.div_yield is None:
            by.setdefault((c.root, c.expiration), []).append(c)
    day, out = date.fromisoformat(info["made_on"]), {}
    for key, cs in by.items():
        t = (key[1] - asof).total_seconds() / YEAR_SECONDS
        fit, base = fits.get(key), cs[0].asked_price or info["made_at"]
        t_made = t if info["options_live"] else _left_then(key[1], asof)
        rate = fit.rate if fit else next((f.rate for f in fits.values() if f.method == "median"), snap.rate)
        own = parity.carry(rate, snap.div_yield, day, key[1], t_made)
        if fit is None:
            f, df = base * own, math.exp(-rate * t)
        else:
            f, df = fit.forward, fit.df
            if info["options_live"] and not _trades(key, asof):
                base = f / own
        out[key] = strike_vol.smile(strike_vol.quotes_of(cs, t), f, df, t, base, day)
    for x in info["fits"]:
        sm = out.get((x["root"], datetime.fromisoformat(x["expiry"])))
        if sm is not None:
            x.update(made_at=sm.made_at, quoted=len(sm.quotes))
    return out


def sister_smiles(smiles: dict, contracts: list, price: float, interest: float, session: date, asof: datetime) -> dict:
    """{(root, expiration): strike_vol.Smile} of the expiries that are read off their sister's quotes (strike_vol.lent): at most LEND_DAYS
    out, their own quotes of an earlier session, and the ETF's (for an index expiry) or the index's (for the ETF's) that ends at the
    same moment quoted in this one, at LINE_N strikes or more. price: the index price now; interest: what an earlier session's carry loses."""
    near = {k for k in smiles if k[1] - asof <= timedelta(days=strike_vol.LEND_DAYS)}
    old = {k for k in near if smiles[k].made_on < session}
    ready = {k for k in near - old if len(smiles[k].quotes) >= strike_vol.LINE_N}
    if not old or not ready:
        return {}
    strikes, ratio, etf = {}, {}, {}
    for c in contracts:
        key = (c.root, c.expiration)
        if key in near:
            own = c.strike if c.own_strike is None else c.own_strike
            strikes.setdefault(key, set()).add(own)
            ratio[key], etf[key] = own / c.strike, c.div_yield is not None      # an ETF's strike before its conversion: the price in its terms
    out = {}
    for key in old:
        by = next((k for k in sorted(ready) if k[1] == key[1] and etf[k] != etf[key]), None)
        if by is not None:
            sm, now = smiles[key], price * ratio[key]
            out[key] = strike_vol.lent(sm, strikes[key], by, smiles[by], sm.forward / sm.made_at * interest * now, now)
    return out


def iv_smiles(pairs) -> dict:
    """{(root, expiry): [(strike, iv), ...] by strike, and (None, expiry): the same over every root}; several IVs at
    one strike (the call and the put, or two roots) are averaged."""
    acc: dict = {}
    for c, iv in pairs:
        for key in ((c.root, c.expiration), (None, c.expiration)):
            acc.setdefault(key, {}).setdefault(c.strike, []).append(iv)
    return {k: sorted((x, sum(v) / len(v)) for x, v in d.items()) for k, d in acc.items()}


def borrow_iv(smile: dict, root: str, expiration, strike: float) -> Optional[float]:
    """The fallback IV (docs/METHODOLOGY.md, "IV order"): the same root and expiry if it has any IV, else the same
    expiry over every root; linear in strike between the nearest IVs below and above, flat beyond the ends."""
    pts = smile.get((root, expiration)) or smile.get((None, expiration))
    if not pts:
        return None
    i = bisect.bisect_left(pts, (strike, -math.inf))
    if i < len(pts) and pts[i][0] == strike:
        return pts[i][1]
    if i == 0:
        return pts[0][1]
    if i == len(pts):
        return pts[-1][1]
    (k0, v0), (k1, v1) = pts[i - 1], pts[i]
    return v0 + (v1 - v0) * (strike - k0) / (k1 - k0)


def gamma_profile(rows: list[ContractExposure], snap: ChainSnapshot, cfg: EngineConfig,
                  s: float) -> tuple[list[tuple[float, float]], float]:
    """Net modeled exposure as a function of a hypothetical underlying price.

    Method: sticky-strike.  Each contract keeps its implied volatility and time
    to expiry (no decay over the grid); gamma is *recomputed* with the pricing
    model at every grid price P, and the unit scale uses P.  Open interest and
    positioning signs are held constant.
    """
    priceable = [r for r in rows if r.iv is not None and r.iv > 0]
    gross = sum(abs(r.exposure) for r in rows)
    coverage = (sum(abs(r.exposure) for r in priceable) / gross) if gross else 0.0
    lo, hi = s * (1 - cfg.grid_pct), s * (1 + cfg.grid_pct)
    n = cfg.grid_steps
    # Each contract's terms that do not depend on the grid price, computed once instead of at every grid point.
    # The arithmetic is pricing.bsm_gamma's, term for term and in the same order (Black-76: q = r), so every
    # value is bit-identical to calling it; that call was ~60% of a refresh (perf_profile, 2026-11-13).
    prep = [profile_term(r, snap) for r in priceable]
    grid = [lo + (hi - lo) * i / (n - 1) for i in range(n)]
    if _np is not None and len(prep) >= NUMPY_MIN:
        return _profile_numpy(prep, grid, cfg.unit), coverage
    return _profile_loop(prep, grid, cfg.unit), coverage


def profile_term(r: ContractExposure, snap: ChainSnapshot, iv: Optional[float] = None, strike: Optional[float] = None,
                 oi: Optional[float] = None) -> tuple:
    """One contract's grid-independent terms for the profile: (K, drift, vol sqrt T, discount, vol, sqrt T, sign x OI,
    multiplier). iv / strike / oi replace the row's own (gexsys/bands.py draws); left out, the engine's own values.
    The arithmetic is pricing.bsm_gamma's, term for term and in the same order (Black-76: q = r)."""
    c = r.contract
    t = max(r.t_years, pricing.MIN_T)
    vol = max(r.iv if iv is None else iv, pricing.MIN_VOL)
    k = c.strike if strike is None else strike
    w = r.sign * (c.open_interest if oi is None else oi)
    sq = math.sqrt(t)
    if r.carry is not None:
        # on its own forward: F = c_T * P, Gamma_P = DF * c_T * n(d1) / (P vol sqrt T) with
        # d1 = (ln(P/K) + ln c_T + vol^2 T / 2) / (vol sqrt T): the same shape, drift ln c_T, discount DF * c_T
        ct, df = r.carry
        return (k, math.log(ct) + 0.5 * vol * vol * t, vol * sq, df * ct, vol, sq, w, c.multiplier)
    q = contract_q(c, snap)
    return (k, (snap.rate - q + 0.5 * vol * vol) * t, vol * sq, math.exp(-q * t), vol, sq, w, c.multiplier)


def _profile_loop(prep: list, grid: list[float], unit: str) -> list[tuple[float, float]]:
    """The reference: one contract at a time, pricing.bsm_gamma's arithmetic term for term."""
    log, exp, root2pi = math.log, math.exp, pricing.SQRT_2PI
    out = []
    for p in grid:
        sc = unit_scale(unit, p)
        tot = 0.0
        for k, drift, vs, dq, vol, sq, w, mult in prep:
            d1 = (log(p / k) + drift) / vs
            tot += w * (dq * (exp(-0.5 * d1 * d1) / root2pi) / (p * vol * sq)) * mult * sc
        out.append((p, tot))
    return out


def _profile_numpy(prep: list, grid: list[float], unit: str) -> list[tuple[float, float]]:
    """The same sum with numpy, in blocks of contracts. Equal to _profile_loop up to rounding: the order of the
    additions differs, so the recount bound is relative to the gross (sum of |terms|), never to the net, which can
    be near zero (tests/test_profile_numpy.py: 1e-12 x gross)."""
    a = _np.array([row[:6] for row in prep], dtype=float)
    k, drift, vs, dq, vol, sq = a.T
    wm = _np.array([row[6] * row[7] for row in prep], dtype=float)
    pg = _np.array(grid, dtype=float)[:, None]
    tot = _np.zeros(len(grid))
    for i in range(0, len(prep), NUMPY_CHUNK):
        j = slice(i, i + NUMPY_CHUNK)
        d1 = (_np.log(pg / k[j]) + drift[j]) / vs[j]
        tot += (wm[j] * (dq[j] * (_np.exp(-0.5 * d1 * d1) / pricing.SQRT_2PI) / (pg * vol[j] * sq[j]))).sum(axis=1)
    return [(p, float(t) * unit_scale(unit, p)) for p, t in zip(grid, tot)]


def find_crossings(profile: list[tuple[float, float]]) -> list[float]:
    """Prices where the profile changes sign, by linear interpolation between grid points."""
    xs = []
    for (p0, v0), (p1, v1) in zip(profile, profile[1:]):
        if v0 == 0.0:
            if not xs or abs(xs[-1] - p0) > 1e-9:
                xs.append(p0)
            continue
        if v0 * v1 < 0:
            xs.append(p0 + (p1 - p0) * (-v0) / (v1 - v0))
    return xs


def classify_regime(net: float, gross: float, s: float, zg: Optional[float], cfg: EngineConfig) -> str:
    if gross <= 0:
        return "INDETERMINATE"
    if abs(net) / gross < cfg.regime_band:
        return "INDETERMINATE"
    if zg is not None and abs(s - zg) / s < cfg.zero_gamma_band_pct:
        return "INDETERMINATE"
    return "POSITIVE" if net > 0 else "NEGATIVE"


def expected_move(rows: list[ContractExposure], snap: ChainSnapshot, s: float, asof: datetime) -> Optional[dict]:
    """1-sigma move to the nearest expiry from ATM IV, plus ATM straddle mid when quoted. The nearest whose options still trade: on a
    monthly expiry's morning the AM-settled one stopped the evening before, and at 9:20 AM its last ten minutes stood here as what
    was left of the day (until 26 Dec 2026)."""
    if not rows:
        return None
    ends = {(r.contract.root, r.contract.expiration) for r in rows}
    nearest = min(k[1] for k in ([k for k in ends if _trades(k, asof)] or ends))
    sub = [r for r in rows if r.contract.expiration == nearest]
    # nearest strike with both a call and a put: one side alone can carry a skewed vendor IV
    both = ({r.contract.strike for r in sub if r.contract.option_type == OptionType.CALL and r.iv}
            & {r.contract.strike for r in sub if r.contract.option_type == OptionType.PUT and r.iv})
    atm_k = min(both or {r.contract.strike for r in sub}, key=lambda k: abs(k - s))
    atm = [r for r in sub if r.contract.strike == atm_k]
    ivs = [r.iv for r in atm if r.iv]
    t = atm[0].t_years
    out = {"expiration": nearest.date().isoformat(), "atm_strike": atm_k, "t_years": t}
    if ivs:
        iv = sum(ivs) / len(ivs)
        out.update({"atm_iv": iv, "one_sigma_points": s * iv * math.sqrt(t)})
    mids = {r.contract.option_type: r.contract.mid for r in atm}
    if mids.get(OptionType.CALL) is not None and mids.get(OptionType.PUT) is not None:
        out["straddle_mid_points"] = mids[OptionType.CALL] + mids[OptionType.PUT]
    return out if len(out) > 3 else None


def _unavailable(snap, cfg, asof, pos_note, reason) -> GexResult:
    return GexResult(
        underlying=snap.underlying, source_kind=snap.source_kind.value, source=snap.source, asof=asof,
        spot=snap.spot or float("nan"), spot_quality=snap.spot_quality.value, unit=cfg.unit,
        positioning=cfg.positioning, positioning_note=pos_note, basket=[], rows=[], by_strike={},
        by_expiry={}, by_dte_bucket={}, totals={"net": None, "gross": None}, profile=[], profile_coverage=0.0,
        zero_gamma=None, zero_gamma_crossings=[], zero_gamma_status="UNAVAILABLE", regime="UNAVAILABLE",
        expected_move=None, gamma_weighted_distance=None, near_spot_concentration=None,
        excluded={}, warnings=list(snap.warnings) + [reason], status="UNAVAILABLE",
    )


def diff(prev: dict, cur: dict) -> dict:
    """Compare two level summaries (as produced by levels.summarize)."""
    out = {}
    for key in ("zero_gamma", "call_wall", "put_wall", "max_positive", "max_negative"):
        a, b = _lvl(prev, key), _lvl(cur, key)
        out[key] = None if a is None or b is None else b - a
    pn, cn = prev.get("net"), cur.get("net")
    out["net_change"] = None if pn is None or cn is None else cn - pn
    out["regime_changed"] = prev.get("regime") != cur.get("regime")
    out["prev_regime"] = prev.get("regime")
    # concentration shift: total-variation distance between normalized |net| by strike
    pa, ca = prev.get("abs_by_strike") or {}, cur.get("abs_by_strike") or {}
    sp, sc = sum(pa.values()), sum(ca.values())
    if sp > 0 and sc > 0:
        keys = set(pa) | set(ca)
        out["concentration_shift"] = 0.5 * sum(abs(pa.get(k, 0) / sp - ca.get(k, 0) / sc) for k in keys)
    else:
        out["concentration_shift"] = None
    return out


def _lvl(d: dict, key: str) -> Optional[float]:
    v = d.get(key)
    if isinstance(v, dict):
        return v.get("price")
    return v
