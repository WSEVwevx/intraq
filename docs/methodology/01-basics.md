# Methodology: Notation, exposure, the assumed dealer side

Part of [METHODOLOGY.md](../METHODOLOGY.md), which has every heading.

## 1. Notation

| Symbol | Meaning | Unit |
|---|---|---|
| S | options-underlying reference price (index, ETF or futures) | points |
| K | strike | points |
| OIᵢ | open interest of contract i | contracts |
| Γᵢ | gamma: ∂Δ/∂S per one option unit, per 1.0 point | 1/point |
| Mᵢ | multiplier: notional units per point (100 shares for SPX/NDX/SPY/QQQ, $50 for ES options, $20 for NQ options) | units/contract |
| sᵢ | assumed dealer sign (+1 dealer long gamma, −1 dealer short gamma) | – |
| T | time to expiry in years, ACT/365, computed from timezone-aware datetimes | years |

## 2. Exposure per contract

```
baseᵢ = sᵢ · OIᵢ · Γᵢ · Mᵢ                     change in delta (underlying units) per 1.0-point move
GEX_delta_per_point = baseᵢ
GEX_usd_per_point   = baseᵢ · S                change in dollar delta per 1.0-point move
GEX_usd_per_1pct    = baseᵢ · S · S · 0.01     change in dollar delta per 1% move   (default)
```

Defining M as "notional units per point" lets one formula serve both equity-style and futures
options. For futures options, dollar delta = Δ · M · F, so Γ · OI · M · F is the change in dollar
delta per point, which is the same expression.

Units are never mixed. `convert_units()` converts aggregates at a single reference price.

**Hand check** (in `tests/test_engine.py`): one call with OI = 1,000, Γ = 0.002, M = 100, S = 5,000.
- delta/point = 1000 · 0.002 · 100 = 200
- $/point = 200 · 5000 = $1,000,000
- $/1% = 1,000,000 · 50 points = **$50,000,000**

## 3. Positioning assumption (the dominant source of model risk)

Public OI does not show who is long or who is short. Every sign convention is an assumption.

| Model | calls | puts | Interpretation |
|---|---|---|---|
| `conventional` (default) | +1 | −1 | Dealers long call gamma and short put gamma. This is the common public "GEX" convention. |
| `dealer_short_all` | −1 | −1 | Customers net long all options. |
| `dealer_long_all` | +1 | +1 | Customers net short all options. |
| `custom` | ±1 | ±1 | Set explicitly. |

`python -m gexsys sensitivity --config …` re-runs one chain under every model, so you can see how
much the levels depend on this choice. Labels always say "modeled".
