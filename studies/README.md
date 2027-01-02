# Studies

A study answers one question of the form "does this work?". It is written down as a JSON file **before** any result:
the rule, the sample, what it has to beat and what counts as an answer. A changed rule is a new version; the old file and
its result stay. The site shows each file's hash beside its result, so a result can always be run again exactly.

"No edge found" is an answer. Where each study stands: the Alpha Ledger's Edge tests, and the Quant page's Edge lab.

How to add one, step by step: `.claude/skills/backtest-study/SKILL.md`.

## Do the levels work?

| Study | Asks | Counted by |
|---|---|---|
| `level_reaction/v2.json` | does price turn at a 9:30 level more often than at a random one as far away? | `gexpro/reaction_lab.py`, `gexpro/studies.py` |
| `level_reaction/pooled_v2.json` | the same, all levels together | `gexpro/studies.py` |
| `level_reaction/slots_v1.json` | the same, for the levels of each half-hour | `gexpro/slot_study.py` |
| `splits/v1.json` | is the effect different on some days (regime, volatility, events, weekday)? | `gexpro/splits.py` |
| `first_expiry_levels/v2.json` | do C1 to C3 and P1 to P3 hold more often than plain strikes? | `gexpro/registered.py` |
| `level_overshoot/v1.json` | does price go less far past a level than past an ordinary price? | `gexpro/registered.py` |
| `heavy_lines/v2.json` | does price turn more often at a heavy line, and does a trade there pay? | `gexpro/heavy_trial.py`, `gexpro/registered.py` |
| `wall_slip/v1.json` | how often does a wall hold when a small slip is allowed? | `trackrecord/wall_slip.py` |
| `band_width/v4.json` | do levels with a narrow band hold more often? | `tools/band_studies.py` |

## Does the regime, or the bias, say anything?

| Study | Asks | Counted by |
|---|---|---|
| `regime_range/v2.json` | does the regime at the open say how far the day will range? | `gexpro/registered.py` |
| `regime_half_hour/v1.json` | does it say how far the next half-hour will? | `gexpro/registered.py` |
| `bias/v1.json` | does the daily bias, or one of its factors, call the direction? | `gexpro/bias_study.py` |
| `pin_forecast/v1.json` | is the charm clock's pin closer to the close than simple guesses? | `tools/band_studies.py` |
| `positioning_v2.json` | do the day's own option trades say more about the dealers' side than open interest? | `gexpro/flow_study.py` |
| `rules/` | six hypothetical trading rules, and `tries.json`, the count of everything ever tried | `gexpro/rules.py`, `gexsys/quant/strategies.py` |

## How good are the inputs?

| Study | Asks | Counted by |
|---|---|---|
| `tradier_vs_occ_v1.json` | does the full chain's plan grade better than the free estimate's? | `trackrecord/tradier_series.py` |
| `occ_lse_accuracy/v3.json` | is the free estimate closer to real quotes with a vol per strike? | `tools/stress/occ_lse_accuracy.py` |
| `weekend_move/v1.json` | which rule sizes a weekend's move better? | `tools/stress/weekend_move.py` |

## Not questions, but fixed the same way

`regime_vote/` (when the regime may name a side), `wall_hold/` (when a wall may move), `name_hold/` (when C1 to Ab3 may), `smt_cvd/` (when Tandem
marks that NQ and ES part) and `quant/` (the Quant page's formulas) define rules the app follows. `backfill/` holds 1-minute futures bars from before the archive began, pinned by
hash.
