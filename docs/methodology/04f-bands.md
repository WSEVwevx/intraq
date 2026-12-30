# Methodology: Level bands

Part of [METHODOLOGY.md](../METHODOLOGY.md), which has every heading.

### 4f. Level bands (`gexsys/bands.py`, bands-v4, 29 Dec 2026)

Each level's 80% band: how far the level moves when open interest changes more or less than it usually does, and other quotes
and ETF ratios are drawn: the 10th to 90th percentile of 400 recalculations. It tells how firm the level of this calculation
is; it is not a forecast of tomorrow's level. Every
draw recomputes zero gamma, the walls, the nearest expiry's C1, C2, P1, P2, Ab1 and its 0DTE flip with the engine's
own rules. The bands are computed in the background on this PC, at most every 5 minutes per market and chain, from the
newest calculation (the OCC path only while the Tradier chain is not fresh: no Tradier calculation in the last
10 minutes); the Cockpit tells a level's band when it is pointed at, in the ladder or on the chart, mapped to futures with
the result's own mapping. This section is the definition: `tools/verify_bands.py` regenerates passes from it alone.

**bands-v4 (29 Dec 2026).** The usual growth of open interest is taken out of the draws. Over a session open interest mostly
grows, above all in options on their last day. Up to and including bands-v3 each draw had a session's whole change in it, so nearly every
draw had more open interest than the calculation, and the band showed the next file's bigger count instead of the doubt about
the one in use: on NQ zero gamma mostly lay outside its own band. Now a bucket's change is divided by its usual one ("Its usual
growth", below). That lean of zero gamma's band was the reason for the change, and on saved calculations of three December days the
rule was seen to put it inside before it was adopted; whether price held at any level was not looked at. Nothing else changed,
the order of the random numbers included.

**No claim about the next file.** The bands no longer hold the level that the next file's open interest gives as often as
80% of the time, and are not meant to. Measured on the 18 session pairs of 1 to 28 Dec 2026 in each market, each with the other
pairs' changes only (index options, one volatility, open interest alone): the walls of the next file lay inside about two times
in three, with the rule of bands-v3 about nine in ten; zero gamma about two times in five, before two in three. So the older
claim is dropped.

**bands-v3 (26 Dec 2026).** The IVs are drawn as the engine now makes them (4b): one price per quoted strike, that of its
out-of-the-money option; the strikes between and past the quoted ones follow, and the call and the put at a strike share one
IV. And each contract's open interest changes as one real contract's did, no longer by its bucket's one factor: with that,
two strikes of one bucket could never change places. v2 rows are kept as they were.

**bands-v2 (20 Dec 2026), after an independent check of the bands-v1 rows (11 Dec 2026).** OCC files are dated by the session they
report and paired only across consecutive sessions (v1 paired capture-day folders: two of 14 pairs were weekend
copies of one file, factor 1 everywhere); the ETF-ratio range comes from the saved snapshots (v1 kept it in memory:
lost at every restart); QQQ / SPY IVs are drawn from their own quotes (v1 held them, at times most of NQ's nearest-expiry
gamma); each row says its roll week, when its inputs were all in and the numpy that drew it. The rows of a
version are never changed and belong to that version's study: `studies/band_width/v1.json` to `v4.json`.

**A level outside its own band.** Two cases remain, and the Cockpit says which when the level is pointed at. A wall that is held
([below](08-levels.md#8-levels)): a draw has no hold, its wall is the biggest strike of that draw. And now and then a ranked strike
that is only just ahead of the next one, such as C2: most draws give its place to another.

**Inputs of one pass.** The calculation (`engine.compute`): its contracts in the engine's order (`res.rows`: contract,
`t_years`, `dte`, `iv`, `sign`, `exposure`, `carry`), its price S (`res.spot`, the price gamma is priced
at), its asof, on the Tradier chain each (root, expiration)'s volatilities by strike with the quotes they come from
(`res.smiles`, 4b; QQQ and SPY in their own prices and strikes); the engine settings (`grid_pct` 0.05, `grid_steps` 201, `unit`
usd_per_1pct, `min_profile_coverage` 0.8); the chain's `rate` and `etf_ratio`; the summary's nearest expiry
(`extras.nearest.expiration`), its 1-sigma move sigma (`extras.expected_move.daily_points`, index points) and its
levels (`session.key_levels`); the OCC files (`occ_cache/raw/`), the saved snapshots (`snapshots/`) and, on the OCC
path, the saved residuals (`bands/resid-<market>.json`).

**The profile and the levels of one draw.** A draw changes some contracts' open interest OI, IV and (ETF options)
strike K. ETF options: the QQQ / SPY contracts `merge_etf` converted into index terms, the only rows with their own
yield (`div_yield`). Priceable contracts: those with an IV above 0, in row order. Per priceable contract, as
`engine.profile_term`: t = max(t_years, MIN_T) with MIN_T one minute (years of 365 days throughout); vol = max(IV, 1e-4) for the point IVs, a drawn IV
as drawn; on its forward (carry (c_T, DF)): drift = ln c_T + vol^2 t / 2, D = DF c_T; otherwise q = the contract's yield, else the chain's
`div_yield` (`engine.contract_q`) and drift = (rate - q + vol^2 / 2) t, D = e^(-q t).
* Grid: 201 prices P_i = lo + (hi - lo) i / 200 with lo = S (1 - 0.05), hi = S (1 + 0.05).
* Gamma at P: D n(d1) / (P vol sqrt t), d1 = (ln(P / K) + drift) / (vol sqrt t), n(x) = e^(-x^2/2) / sqrt(2 pi).
* Profile(P) = sum over priceable contracts of sign x OI x multiplier x gamma(P) x scale(P); scale(P) = P^2 / 100
  (usd_per_1pct).
* Exposure at the price, per contract: the engine's own `exposure` x the OI factor (/ the ratio factor for ETF
  options) when its IV and strike are unchanged; else sign x OI' x multiplier x gamma(S) x scale(S) with the drawn
  values. Non-priceable contracts keep the engine's exposure x the factors.
* ZG: the profile's sign changes (`engine.find_crossings`: linear interpolation between neighbouring grid points where
  v0 v1 < 0; a grid point other than the last where the profile is exactly 0 counts as one), the one nearest S (the
  first on a tie); none when there is no crossing, or when the
  priceable contracts carry less than 80% of the calculation's gross |exposure| (fixed for the pass).
* flip: the same on the nearest expiry's contracts alone (expiry date = `extras.nearest.expiration`), with the 80%
  rule on that expiry's own exposure.
* CW / PW: strikes grouped by level strike (`level_strike`: an ETF option's nearest listed index strike, else its
  strike). CW: among level strikes at or above S whose summed call exposure is not 0, the largest |call exposure|;
  PW: at or below S, among those whose summed put exposure is not 0, the largest |put exposure|; a tie goes to the
  lowest strike.
* C1, C2, P1, P2, Ab1 (`levels.ranked_levels` on the nearest expiry, window 0.03): per level strike
  of the nearest expiry, net = the sum of its exposures, abs = the sum of their absolute values; only strikes with
  |strike - S| <= 0.03 S. Calls: strikes with net > 0, strength net; puts: net < 0, strength -net; abs: abs > 0,
  strength abs. Taken strongest first (a stable sort: equal strengths keep ascending strike order); a strike less
  than one band width (`ladder.band_width(S)`: of 1, 2, 2.5, 5, 10, 20, 25, 40, 50, 100, 200, 250, 500 the w with
  0.07 S / w nearest to 60, the first on a tie: 25 on NDX below about 26,374 and 40 above it, 10 on SPX between about 5,714
  and 11,429) from a strike already kept adds its strength to
  the first such kept strike, in the order they were kept, instead of ranking; the kept strikes, each named by its own
  strike, are then sorted by summed strength, largest first (stable). Every strike in the window takes part, before
  any cap (the summary lists the first 7 / 7 / 3). C1 = the first call strike
  (`nearest.ranked.call[0]`), C2 the second, P1 / P2 the puts, Ab1 the first abs strike. A side with too few: none.

**OI.** One past session pair per draw, a whole session at once: each contract changes as one real contract of its bucket did,
and the bucket's total by more or less than it usually does.
* Files: each `occ_cache/raw/<UTC capture day>/occ_<NDX|SPX>-*.txt.gz` (`providers/occ.parse_series`: tab-separated
  product, year, month, day, strike integer and thousandths, C/P, call OI, put OI). A file's session is the earliest expiry it lists: OCC still lists the series that
  expired that day in that evening's file and drops them in the next (every NDX and SPX file of 1-18 Dec 2026).
* A pass at asof t, ET date D, uses a file only when it was written at or before t (its file time) and its session is
  a trading day before D. Files whose session is not a trading day are counted (`not_session`); a file that cannot be
  read or lists no series is passed over. Several files for one
  session (one publication fetched on several days: the same open interest): the newest by file time, then path. A
  capture-day folder that holds two files (e.g. 20261216: 15 Dec 6:44 PM CT, still the 14 Dec file, and 9:46 PM CT,
  the 15 Dec file) gives one to each of two sessions.
* Pairs: the newest 61 such sessions, each neighbouring two (a, b) a pair only when a is the trading day before b
  (`marketcal.previous_trading_day`); otherwise a gap, counted (`gaps`).
* Bucket price and sigma of pair (a, b): the earliest snapshot (`<folder>/<UTC yyyymmdd>/<UTC HHMMSS_ffffff>.json`) saved with asof from b's 09:30 open to its close, in the
  first of the folders `<market>-OCCLSE`, `-TRADIER`, `-OCC` that has one with both `ref_price` and
  `extras.expected_move.daily_points`; none: the pair is left out, counted (`no_price`).
* Buckets: key = (call or put, m, DTE bucket). m = min(5, max(-6, floor(ln(K/S) / (sigma / S) / 0.5))): 0.5-sigma steps,
  the outer two also taking everything beyond -2.5 and +2.5 sigma. DTE buckets by whole days (floor): 0DTE [0, 1),
  1DTE [1, 2), 2-7D [2, 8), 8-30D [8, 31), 31D+ from 31. For a pair: K the strike, S and sigma of b, DTE = expiry - b in
  calendar days (expiries before b left out). For the pass: K the contract's strike (an ETF option's converted
  strike), S and sigma of the pass, DTE = the row's `dte`.
* Factor of a bucket = sum of OI on b / sum of OI on a over the contracts (product, expiry, strike, type; every
  product the file lists: NDX, NDXP, ... or SPX, SPXW, ..., FLEX-style series such as 2NDX included) with OI above 0 in both files. A bucket with contracts
  on b (OI above 0 in b's file) but none in both: no factor, counted (`empty_buckets`, over all pairs). A contract whose bucket
  has no factor: 1. QQQ / SPY options take part in the index root's bucket, with their converted open interest.
* Its usual growth G = the geometric mean of the bucket's factors: exp of the mean of ln F over the pairs of this pass in which
  the bucket has a factor (F is above 0, both sums being so). In a draw the bucket's total changes by F / G, so its changes over
  the pairs are centered on no change. A bucket with a factor in only one pair never changes its total.
* Each contract's own change. The bucket's contracts with OI above 0 in both files, in the order of product, expiry and
  strike, have each a ratio x = OI on b / OI on a and a share of their summed OI on a. For every contract of the pass (row order)
  one uniform number u in [0, 1): it takes the x of the first of them whose cumulative share is above u. The OI factor of the
  pass's contract is then x (F / G) (sum of OI) / (sum of OI x), F the bucket's factor in the drawn pair, G its usual growth and both
  sums over the pass's contracts of that bucket, so the bucket's total changes by F / G.
* Measured 2-11 Dec (7 pairs): the typical bucket changes 1-4%; 0DTE at the money grows 1.4x to 24x over its last
  session. Its usual growth is taken out; what differs from session to session stays, so 0DTE-driven levels still get wide bands.

**IV, Tradier.** One price per quoted strike; every other IV follows from those as in the engine (4b).
* Drawn: every strike of a (root, expiration) whose IV is its own quote's (4b, "quote"): the bid and the ask of its
  out-of-the-money option, F, K, T_q, DF^(T_q / T) and the point IV v0. QQQ and SPY in their own prices and strikes.
  An expiry read off its sister (4b) draws nothing of its own: its strikes follow from the sister's drawn IVs as from her point
  ones, and `quoted` counts her strikes once.
* Quote draw: a price u uniform in [bid, ask]; 8 Newton steps from v0: p, d1 = Black-76(F, K, T_q, DF, v)
  (d1 = (ln(F/K) + v^2 T / 2) / (v sqrt T), call = DF (F N(d1) - K N(d1 - v sqrt T)), put = call - DF (F - K), N(x) =
  erfc(-x / sqrt 2) / 2), vega = DF F n(d1) sqrt T, v = clip(v - (p - u) / vega, 1e-4, 5.0) (no step where vega = 0).
  After the 8 steps, p and vega are evaluated again at the final v; the solve is kept when |p - u| <= 1e-9 max(u, 1) and
  vega > 0; otherwise the strike keeps v0 and is counted (`refused_share`: refusals in the 400 combined draws / (400 x the
  quoted strikes)). The solve agrees with the engine's own to 1e-8 (`tests/test_bands.py`).
* The other strikes of that expiration: "between" and "beyond" exactly as 4b has them, with the drawn IVs of the same
  quoted strikes in place of the point ones. The most a strike past the end may take, the IV of its own ask, is the point's:
  it is not drawn.
* Held: the contracts of an expiration without a quoted strike. Each row reports the count and the held
  share of |exposure at the price| over the priceable contracts (`held_share`) and over the nearest expiry's
  (`held_share_nearest`).

**IV, OCC path.** Per expiry, one residual (Tradier IV - OCC-path IV on the same index contracts, m in -1 or 0, same DTE
bucket), added to every priceable contract of that expiry and floored at 1e-4. The residuals are collected whenever
both chains ran within 10 minutes and saved by ET day in `bands/resid-<market>.json` (this PC only, the newest
comparison of a day, the last 60 days); the pool of a DTE bucket is every saved day's list for it, in the file's day
order. An expiry's bucket is that of its first priceable contract; expiries whose bucket has no residual are held.
Until one is saved, the IV group says so and is not drawn.

**ETF ratio.** Uniform in [lo, hi]: lo and hi are the lowest and highest of this calculation's ratio
(`ChainSnapshot.etf_ratio`, index price / ETF price, before the forward path's rebase) and the `etf_ratio` of every
snapshot of the same market and chain (folder `<market>-TRADIER` for tradier, `-OCCLSE` for occ+lse, `-OCC` for
occ+vix) saved with asof on the pass's ET date and before it (the pass's own snapshot is not read: it may not be saved yet
when the bands run, and its ratio is this calculation's). Snapshots saved before bands-v2 carry no
`etf_ratio` and are passed over. Off when lo = hi. Factor kf = the drawn ratio / this calculation's ratio: ETF strikes
x kf, ETF open interest / kf; grouping onto index strikes is kept.

**Held fixed:** the positioning sign, the rates, the forwards and the price.

**The draws, exactly.** numpy (`numpy.random.Generator` on `PCG64`; the row says the numpy version).
* seed = the first 8 bytes of sha256(f"{market}|{asof}"), big-endian, asof as `datetime.isoformat()`.
* A group is on when it can draw (OI: a sigma and at least one pair; ratio: ETF options, a ratio and lo < hi; IV: at
  least one quoted strike, or one residual expiry). No group on: the pass is "unavailable", with why.
* Combined: 400 draws on `Generator(PCG64(seed))`, every group that is on. Then, per group that is on, in the order
  oi, iv, ratio: 100 draws on `Generator(PCG64([seed, 1 + i]))`, i its place in (oi, iv, ratio) counted from 0 (so [seed, 1], [seed, 2],
  [seed, 3]), that group alone.
* One draw takes, in this order and only for its groups that are on: `integers(n_pairs)` (the pair, the pairs in
  date order, oldest first), then `random(n)` over all n contracts of the calculation in row order (their own changes);
  `uniform(lo, hi)` (the ratio); `uniform(bids, asks)` over the quoted strikes in the order of expiration, root and strike (index
  and ETF together); on the OCC path `integers(len(pool))` per residual expiry, in expiry order.
* A level's band: its draws without a value left out; `numpy.percentile(values, [10, 25, 50, 75, 90])` (linear
  interpolation); n = the values kept. ZG and flip also give `no_crossing` = draws without one / 400. A level is
  reported only when the calculation has it (`session.key_levels`).
* "most": for each group on, its width = p90 - p10 of its 100 draws; the widest names the band (the first in group
  order on a tie; none when every width is 0). The help shows every width.
* Speed, not a rule: the engine's per-contract profile terms are computed once; a draw that changes only open interest
  reweights them; one that changes IVs or strikes recomputes only the changed contracts whose d1 comes within 8 of
  zero somewhere on the grid (beyond that a term is below 1.3e-14 of its peak, and the contract keeps its terms and
  exposure). Recomputing every contract changes no level beyond that. A full-size ES pass: about 40 to 70 s.
* **Exactness.** With every factor 1 and no IV change, a draw goes through the engine's arithmetic element for element
  and equals the point estimate bit for bit: plain loop, numpy and forward paths (`tests/test_bands.py`).
  With every quote at its mid the drawn IVs are the point's to the 14th digit.

**A row.** Every pass that is "ok" is appended to `bands/<market>-<chain>/<ET yyyymmdd>.jsonl` (this PC only, never
rewritten): version, asof (the calculation's start: the engine prices at it), `inputs_by` (this PC's clock when the
calculation reached the bands, after every chain response of it had arrived: Tradier's chain calls end 1-3 minutes
after asof), `roll_week` (`marketcal.roll_week` of asof's ET date), numpy, seed, draws, the groups (on, why, counts:
pairs, from, to, empty_buckets, gaps, no_price, not_session; quoted, etf_quoted (strikes), held (contracts), held_share,
held_share_nearest, refused_share; lo, hi, now, snapshots) and per level the point, p10-p90, n, width_by_group and
most, and `held` on a wall that is held. `studies/band_width/v4.json` reads the bands-v4 rows (first session 30 Dec 2026; v3 ended
on 29 Dec 2026, ungraded, because the rows' meaning changed); the pin candidate's study is
`studies/pin_forecast/v1.json`. The pin study needs 40 sessions, the band study 40 graded touches in each width group; the Quant
tab and `tools/band_studies.py` count sessions against 40 for both.

**Proof.** `tests/test_bands.py`; `tools/verify_bands.py` (a step of `tools/check.py` and the math check) regenerates
the newest Tradier rows with its own code from this section and the same raw inputs (the calculation rebuilt from the
saved Tradier answers): seed, counts and strike levels exact, ZG and flip relative 1e-6.
