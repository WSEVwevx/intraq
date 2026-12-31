# Methodology: How the levels are judged

Part of [METHODOLOGY.md](../METHODOLOGY.md), which has every heading.

## 12. Calibration and evaluation

`gexsys/replay.py` measures the calculations, not trading outcomes:
- level stability (mean and max absolute shift, share of snapshots in which a level moved);
- regime changes;
- unavailable and degraded frequency;
- latency.

Any strategy study has to be pre-registered before it runs:
- **Hypothesis:** for example, "after a zero-gamma cross in RTH, 30-minute realized range exceeds
  the median."
- **Sample split:** in-sample / out-of-sample by date.
- **Costs:** 1 tick of slippage per side plus commissions.
- **Look-ahead control:** use only snapshots whose `asof` precedes the signal bar.

### The Alpha Ledger: one plan per session (`trackrecord/joined.py`, 21 Dec 2026)

Three records grade the same thing, the 9:30 plan, on different option chains: the main record (Cboe's full chain,
21 Oct to 20 Nov 2026), the Tradier record (this PC, from 7 Dec) and the OCC estimate's public record (from 25 Nov).
Their files are never rewritten or merged. The ledger reads them and uses one plan per session and market:

1. a live plan before a rebuilt one. Live: frozen by 11:00 AM ET, or from a cloud capture GitHub had received by then.
   Rebuilt: frozen later, from data saved before the open;
2. then the source: Cboe full chain, Tradier chain, OCC estimate.

**One record of a level and a day (29 Dec 2026).** Three rules ask three things of a wall: the Alpha Ledger's grade (came within 5% of
the expected move, then the close), Quant's (reached from the plan's price, a gap included, then the close) and the Edge tests'
(reached in the session, then turned within 60 minutes). `gexpro/level_days.py` puts their results side by side, one row per level and
session, judges nothing again, and counts the days on which they part. Where two pages differ, the page prints the sum in words
(`wallSum` in `dashboard/js/ledger.js`): "CW on Alpha Ledger: 9 of 21, it already counts today" (made-up numbers), or part by part. Every rule, its numbers and
its copies: `gexpro/level_rules.py`.

**One plan on every page (24 Dec 2026).** The Cockpit's plan, its first touches, the alerts, the paste's `O` field, Quant's
odds and this ledger all read the same calculation: the last one before 9:30 AM ET from the evening before or later
(`gexsys/session.py` `plan_window`, `open_levels`), priced in futures at the ratio frozen at the open. `tools/verify_agree.py`
compares the pages value by value. The paste carries that ratio too (`fo`), and the same plan of each of the last five sessions
(`HO`, `prior_plans`, newest first): `yyyymmdd:ratio:C1:P1:call wall:put wall:0DTE flip`, index prices to one decimal, an empty
place for what that plan lacked, `z` before the zero gamma of a plan without a flip. The indicator multiplies each price with
its own day's ratio. Only if the chart's own ratio of that day is more than 0.4% away (another contract, or back-adjusted prices)
does it take the chart's, so the level stands where that day's bars were. A paste made from the full chain also names the heaviest
line of all expirations, the one the pages name (`HV`, `gexsys/heavy.py` `paste_token`): `strike:C or P:share %:the day's expected move
in index points:since when`, the last in epoch seconds. The indicator counts price's visits to it on the chart's 1-minute candles by
the rule of `gexpro/visits.py`; its price moves with the chart's own ratio, so a visit there can begin a minute apart from the app's.

**Futures prices in the ledger.** From 28 Dec 2026 a plan keeps the futures / index ratio frozen at its open (`ratio`; the same
rule as the Cockpit's, `gexsys/session.py` `open_map`), and Past levels and the first-touch reactions price every level with it. The
9:30 open is the futures' first trade; its index price is that trade / ratio. Older plans have no ratio and are read, as before, at the one in the
saved minutes: the futures' first trade / the index's opening print. That print still holds the last close of every stock that has
not opened yet. Against the median ratio of 10:15 to 11:00 AM ET, in index points:

| | 18 Dec | 21 Dec | 22 Dec | 23 Dec | 24 Dec |
|---|---|---|---|---|---|
| NQ, first trades | -33.9 | +56.1 | +63.2 | -5.1 | -6.3 |
| NQ, frozen with the plan | +9.3 | +2.3 | +1.3 | +8.3 | +5.7 |
| ES, first trades | +2.5 | +0.6 | +8.0 | 0.0 | +3.4 |
| ES, frozen with the plan | +4.1 | +2.8 | +1.2 | +1.8 | +1.6 |

The saved minutes keep their own ratio for good. `studies/level_reaction/v2.json` writes the formula and
`studies/regime_half_hour/v1.json` points at the field, so the Edge tests' tables and the half-hour regime test still read it;
`studies/first_expiry_levels/v2.json`, `studies/level_reaction/pooled_v2.json` and `studies/level_overshoot/v1.json` read the
ratio frozen with the plan. Five sessions' bars were saved wholly or partly on the December contract after NQ1! / ES1! had
moved to March (10 and 11 Dec 2026, both markets; NQ on 14 Dec). Those files stay too: every reader takes the March bars and
their ratio from `trackrecord/corrected_minutes/`.

The rule never looks at a result. The headline counts live plans only; rebuilt ones are counted beside it. The three
sources pooled here do not use the same expected move or the same number of levels. Cboe's plans (from 26 Oct) and NQ's
Tradier plans price close to close, ES's Tradier plans to 24 Dec 2026 mostly 9:20 AM ET to the close, the OCC estimate one
of 252 sessions a year. So the page also shows each chain's own record. The hosted site joins the two public records only.
The smile estimate (LSE vols, this PC) is compared, never joined. First-touch reactions and the Edge tests' tables use every
session, rebuilt ones included; the four tests that count from 28 Dec 2026 leave rebuilt plans out.

`tools/verify_alpha.py` recounts the pick, both headlines, and every 9:30 paste's levels, futures prices and first
touches from the raw files with its own code; every number must be equal (21 Dec 2026: 82 graded plans, 66 pastes,
564 levels, all equal).

### Today against the sessions before (`gexpro/ghosts.py`, `dashboard/js/ghosts.js`, 27 Dec 2026)
The Cockpit's card measures each session in the move its own options had priced: `u = em x ratio`, the `em` of its 9:30 plan (one standard
deviation, last close to this one, one way) at the futures ratio frozen with it, or at the saved minutes' own for a plan before 28 Dec 2026. Of the
1-minute futures bars that began in the first *k* minutes after 9:30, H and L are the highest high and the lowest low and C the last close; O is the
futures' first trade:

```
way(k) = (C - O) / u        range(k) = (H - L) / u
```

While a session runs, up to 20 sessions before it are taken at the same *k*; one that was over by then, a half day, keeps its last. Once it is
over, whole sessions are compared, for a half day too: its `em` covers its own hours. "Had gone further" counts the larger ranges. The grey shape is the
quarter, half and three-quarter mark of those ranges at each minute (straight between two of them), from 5 sessions on. From the 30th minute a day
under it is called small, over it big, within it ordinary. That says where it stands among a few sessions, nothing about how it ends.

The plan is the Alpha Ledger's, or the next in its order when that one's `em` does not cover the whole session: `em_def` close_v1, or
`(em / (ref x IV))^2` of a year from 20 hours on. Most of ES's Tradier plans to 24 Dec 2026 do not, so those sessions stand in the OCC
estimate's move. The two are measured differently and the card counts them apart. The estimate's plans of 24 Dec 2026 were frozen with calendar hours, 0.8 of
one session (section 8, session's expected move); they are measured by one session at the volatility saved with them, `ref x IV / sqrt(252)`, and the card says
what the plan had said. ES's rebuilt plan of 27 Nov 2026 holds VIX over the 44 hours across Thanksgiving, not one session at VIX1D. It saved no VIX1D to
measure it again by, so it stands as saved. A session without such a plan, without a bar at 9:30 or with more than 10 minutes in a row without one is left out and
named. `tools/verify_ghosts.py` counts everything again from the saved files.

### Walls held with a small slip (`trackrecord/wall_slip.py`, `studies/wall_slip/v1.json`, 23 Dec 2026)
A second reading of the same graded files, shown beside the closing rule and never in place of it. A wall is touched as the
closing rule counts it (the session's high or low came within `0.05 em` of it, or went past it). `through = max(0, high - wall)
/ em` for a call wall, `max(0, wall - low) / em` for a put wall, over the whole cash session. Held: touched and `through <=
0.05`. So a wall price had already passed at the open is broken, and a close back on the plan's side does not save it.
The comparison is plain price levels under the same rule: the index's daily history since 1990 (S&P 500, VIX) and 2001
(Nasdaq-100, VXN), levels every 0.25 expected moves from the previous close, each touched wall against the nearest one in its
own market. The plan's `em` does not cover the same hours in every source (the Alpha Ledger, above), so 5% of it is not
the same yardstick in every plan. Recounted by `tools/verify_alpha.py` (the walls) and `tools/verify_track.py` (the plain
levels).

### Backtesting studies (website: Alpha Ledger, Edge tests; `gexpro/studies.py`)

They run on the joined record. Its sessions come from more than one chain; the Verdict card shows how many from each.

Each study is fixed in a definition file before any result; its SHA-256 is shown with the result, so any number can
be rerun exactly. Every input is known before the session's 09:30 ET (`tools/stress/lookahead_audit.py` L7-L9).

| Study | Definition | Question | Reports only when |
|---|---|---|---|
| Levels vs random levels (`gexpro/reaction_lab.py`) | `studies/level_reaction/v2.json` | Is price rejected at a 09:30 level more often than at a random level the same distance from the open? | a level type has 20 counted touches |
| When it works (`gexpro/splits.py`) | `studies/splits/v1.json` | Does that difference change with regime, distance from zero gamma, VIX / VXN third, event days, weekday, opex week or 0DTE share? | every group of a split has 20 sessions; Benjamini-Hochberg q = 0.10 over the tests run |
| Rule tester (`gexpro/rules.py`) | `studies/rules/fade_first_touch_v1.json`, `studies/rules/tries.json` | Does fading the first touch make money out of sample after slippage and fees? Hypothetical. | 30 out-of-sample trades in an expanding walk-forward |
| All levels together, once (`gexpro/studies.py` `clean_pooled`) | `studies/level_reaction/pooled_v2.json` | The first question for every kind of level at once, on sessions from 28 Dec 2026 on | 400 counted touches |
| Four tests that count from 28 Dec 2026 (`gexpro/registered.py`, Tradier record on this PC) | `studies/regime_range/v2.json`, `studies/regime_half_hour/v1.json`, `studies/first_expiry_levels/v2.json`, `studies/level_overshoot/v1.json` | Does the regime say how far the day, or the next half hour, ranges? Do the first expiry's levels hold more often than plain strikes? Does price run less far past a level than past the price as far away on the other side? | each at its own minimum; it runs once and the saved result is never rewritten |
| Price at the heavy lines (`gexpro/heavy_trial.py`, Tradier's chain on this PC) | `studies/heavy_lines/v2.json` | Does price turn more often at a heavy line than at other prices, and does a trade there pay after costs? Hypothetical. | 300 decided first visits, NQ and ES together, from 4 Jan 2027 on (version 1 ended after 30 Dec 2026: [section 9](09-changes.md)); it runs once |
| Start at a later half-hour (`gexpro/slot_study.py`, Tradier record on this PC) | `studies/level_reaction/slots_v1.json` (v2's rules, named by their hash) | The same question from 10:00 AM to 3:00 PM ET, with that half-hour's levels | a half-hour x level type has 20 counted touches; Benjamini-Hochberg q = 0.10 over every half-hour x level type tested |

Intervals (`gexpro/uncertainty.py`): 95%, 10,000 whole-session resamples, expanded percentile (BCa when the
bootstrap's bias is large), seed 20261118; the method's coverage is checked by `tools/stress/uncertainty_coverage.py`.
An interval that includes 0 reads "no proven edge yet". The tab also shows how many sessions each study still needs
at the current rate.

**Second count.** `tools/verify_edge.py` (step edge of `tools/check.py` and of the math check) judges every real level and every
random one again from the raw records with its own code, and checks each share against its counts, each interval and
p-value against its own resamples (within five standard errors of the draws), and every group and half-hour. It does so
first on 220 made-up sessions, because the record is still too short for most tables. It also stops when a session's saved bars and its
plan's futures ratio belong to two contracts. The four tests that wait for their sessions are recounted on made-up ones by
`tools/verify_registered.py`.

**Each level's hit rate (Levels page, Levels near price).** Beside zero gamma and the walls, the levels-vs-random study's own first-touch counts for that market: "turned r of n" ("held" until 29 Dec 2026: held is the Alpha Ledger's word, for the close), where r is the
rejects and n the counted touches (reject + break + stall, as v2 defines them). Both sites read the Alpha
Ledger's joined sessions (above; the public site without Tradier's): the tip names the last session counted. Below 15
touches only the counts are shown; from 15 the share too (`HIT_MIN` in
`dashboard/js/levels.js`). Nothing is computed for it: the counts are the study's, kept in its rows below its own
20-touch minimum. C1-C3, P1-P3 and Ab1 show none since 23 Dec 2026: the study takes them from the all-expiry ranking
(the paste's R token), the page from the first expiry's, and those are usually other strikes. A count, not a forecast. Tested in `tests/test_level_hit_rate.py`.

The rule tester replays futures 1-minute bars. From 2026-11-18 they come from the history archive (captured on the
day). For 2026-10-21 to 2026-11-17 they were downloaded on 2026-11-19 from Yahoo's 30-day 1-minute history
(`tools/backfill_bars.py`, `studies/backfill/bars/`, each file marked "backfilled" with the raw response's SHA-256).
Those bars are outcomes only: the levels still come from each session's plan frozen at 09:30, so they add no look-ahead.
Checked against the minute records captured on the day: every cash-session minute is present; highs and lows are equal
on 99.54% of minutes (15,510 of 15,582), 98.46% in the worst session; the rest differ by 0.25 to 1 point (Yahoo
revises some bars after the day). Opens were not captured on the day, so they cannot be checked this way.

**Start at a later half-hour.** For each half-hour from 10:00 AM to the last one that leaves an hour to the close
(`gexsys/marketcal.py`: 3:00 PM ET on a full day, noon on an early close), the levels are the levels ledger's row of
that market's Tradier source at that half-hour (`calc` only), mapped with the session's 09:30 ratio, never a later
one. The move is the row's one-session move in the same units, the price is the futures close of the newest minute
before the half-hour (at most 5 minutes old), and the bars run from the half-hour to the close. A level already
traded between 09:30 and the half-hour, or gapped through overnight, is set aside as "reached before" and is never a
touch. Every other rule, the random-level baseline and the intervals are v2's. Every input is known at the half-hour:
`lookahead_audit.py` L18 rereads each session's inputs with every later bar scaled and every later row dropped, and
they must not change. Rows rebuilt by the ledger backfill (every row before 19 Dec 2026, some of 21 and 22 Dec) and
roll-week sessions are counted on the card.

The system makes no predictive claim; a study that finds nothing says so.
