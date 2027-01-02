# Mathematical methodology

Each section names the files that hold its math. Most are in `gexsys/` (`engine.py`, `pricing.py`, `parity.py`,
`levels.py`, `extras.py`) and `gexsys/quant/`, the rest in `gexpro/`, `trackrecord/`, `feeds/` and `briefings/`;
[MAP.md](MAP.md) says what each file owns. The tests are in `tests/`; the `tools/verify_*.py` recount the numbers with
code of their own.

The math stands in one file per topic, in `docs/methodology/`. The headings here are the ones that code, tests and documents cite.

## 1. Notation
The letters used in every formula below: [01-basics.md](methodology/01-basics.md#1-notation).

## 2. Exposure per contract
One contract's gamma in dollars per 1% move: [01-basics.md](methodology/01-basics.md#2-exposure-per-contract).

## 3. Positioning assumption (the dominant source of model risk)
Calls counted plus, puts minus: a guess, and the largest source of error: [01-basics.md](methodology/01-basics.md#3-positioning-assumption-the-dominant-source-of-model-risk).

## 4. Greeks
Gamma by Black-76 on each expiry's own forward (quoted chains); Black-Scholes-Merton for vanna, charm, delta and the estimates: [04a-greeks.md](methodology/04a-greeks.md#4-greeks).

### 4a. ETF options in index terms
QQQ and SPY strikes in index prices; each expiry's own forward and discount from its calls and puts: [04a-greeks.md](methodology/04a-greeks.md#4a-etf-options-in-index-terms).

### 4a-2. Overnight: the close's options at the futures' price (`basis.futures_implied`, since 8 Dec 2026)
At night the last quotes are repriced at the futures' price: [04a-greeks.md](methodology/04a-greeks.md#4a-2-overnight-the-closes-options-at-the-futures-price-basisfutures_implied-since-8-dec-2026).

### 4b. Inputs and missing IV
One volatility per strike from its out-of-the-money quote, and what stands in when there is none: [04b-volatility.md](methodology/04b-volatility.md#4b-inputs-and-missing-iv).

### 4c. Independent check (2026-10-23, live Cboe data)
Net GEX, walls and zero gamma recounted from raw answers by separate code, 23 Oct 2026: [04b-volatility.md](methodology/04b-volatility.md#4c-independent-check-2026-10-23-live-cboe-data).

### 4d. The previous session's smile (`gexsys/smile.py`, rules v2, this PC only)
The estimate's volatilities from the last finished session's trades: [04b-volatility.md](methodology/04b-volatility.md#4d-the-previous-sessions-smile-gexsyssmilepy-rules-v2-this-pc-only).

### 4d-2. Today's live smile (`gexsys/livevol.py`, this PC only, since 1 Dec 2026)
The same from today's trades: [04b-volatility.md](methodology/04b-volatility.md#4d-2-todays-live-smile-gexsyslivevolpy-this-pc-only-since-1-dec-2026).

### 4e. The charm clock (`gexsys/clock.py`, clock-v1, 9 Dec 2026)
The levels later today, if only time passes: [04e-charm-clock.md](methodology/04e-charm-clock.md#4e-the-charm-clock-gexsysclockpy-clock-v1-9-dec-2026).

### 4f. Level bands (`gexsys/bands.py`, bands-v4, 29 Dec 2026)
How far a level moves in 400 recalculations when open interest changes more or less than usual, and other quotes and ratios are drawn: [04f-bands.md](methodology/04f-bands.md#4f-level-bands-gexsysbandspy-bands-v4-29-dec-2026).

## 5. Aggregation
Contracts added up by strike and expiry: [05-zero-gamma.md](methodology/05-zero-gamma.md#5-aggregation).

## 6. Expiration basket
Up to 45 days, and when an expiry stops counting: [05-zero-gamma.md](methodology/05-zero-gamma.md#6-expiration-basket).

## 7. Zero gamma (estimate)
The price at which modeled net gamma changes sign, and how it is found: [05-zero-gamma.md](methodology/05-zero-gamma.md#7-zero-gamma-estimate).

### What zero gamma hangs on (`gexpro/zero_causes.py`, 29 Dec 2026, this PC only)
Where it would be with another assumption: [05-zero-gamma.md](methodology/05-zero-gamma.md#what-zero-gamma-hangs-on-gexprozero_causespy-29-dec-2026-this-pc-only).

## 8. Levels
Call and put wall, and the rules that keep them from jumping: [08-levels.md](methodology/08-levels.md#8-levels).

### Additional levels (`gexsys/extras.py`)
Ranked levels, zones, the 0DTE flip, the expected move: [08-levels.md](methodology/08-levels.md#additional-levels-gexsysextraspy).

### The heatmap's colours (`gexsys/ladder.py`, `dashboard/js/heatmap.js`, 26 Dec 2026)
How a strike's gamma becomes a colour: [08-levels.md](methodology/08-levels.md#the-heatmaps-colours-gexsysladderpy-dashboardjsheatmapjs-26-dec-2026).

### Second-order exposures (`extras.greek_exposures`)
Vanna and charm in dollars and in futures contracts: [08-levels.md](methodology/08-levels.md#second-order-exposures-extrasgreek_exposures).

### Reaction counts (`gexsys/session.py` `reaction_stats`)
How often price touched a level and held: [08-levels.md](methodology/08-levels.md#reaction-counts-gexsyssessionpy-reaction_stats).

### Futures-contract translation (website and indicator panel)
Dollars of gamma as NQ and ES contracts: [08-levels.md](methodology/08-levels.md#futures-contract-translation-website-and-indicator-panel).

### Daily bias (`gexsys/bias.py`, website Bias tab)
The parts of the bias, their weights and what each is worth: [08-bias.md](methodology/08-bias.md#daily-bias-gexsysbiaspy-website-bias-tab).

### Considered and not added
Today's volume added to the open interest of 0DTE options, and why it is left out: [08-levels.md](methodology/08-levels.md#considered-and-not-added).

## 9. Regime
Positive or negative modeled gamma, when a side is named and when it is not clear: [09-changes.md](methodology/09-changes.md#9-regime).

## 10. Snapshot changes
This calculation against the last one: [09-changes.md](methodology/09-changes.md#10-snapshot-changes).

### Why a level moved (`gexsys/why.py`, 19 Dec 2026)
The move split into price, volatility, time, open interest and the ratio: [09-changes.md](methodology/09-changes.md#why-a-level-moved-gexsyswhypy-19-dec-2026).

### Director (`dashboard/js/director.js`, 27 Dec 2026)
Which level the camera follows, and how a visit is told: [09-changes.md](methodology/09-changes.md#director-dashboardjsdirectorjs-27-dec-2026).

### Price at the heavy lines (`gexpro/visits.py`, `gexsys/heavy.py`, 28 Dec 2026, this PC only)
The heaviest strikes of all expiries, and when a visit turned or went through: [09-changes.md](methodology/09-changes.md#price-at-the-heavy-lines-gexprovisitspy-gexsysheavypy-28-dec-2026-this-pc-only).

## 11. Mapping to futures
The ratio that turns an index price into a futures price, frozen at 9:30: [11-futures.md](methodology/11-futures.md#11-mapping-to-futures).

### The contract and its basis (`gexsys/basis.py`, roll-week fix of 20 Dec 2026)
Which contract, and roll weeks: [11-futures.md](methodology/11-futures.md#the-contract-and-its-basis-gexsysbasispy-roll-week-fix-of-20-dec-2026).

### The live futures price (`gexpro/live_price.py`, 24 Dec 2026, this PC only)
Which source is shown, how old it may be, how candles are joined: [11-live-price.md](methodology/11-live-price.md#the-live-futures-price-gexprolive_pricepy-24-dec-2026-this-pc-only).

### Level 2 beside the price (`gexpro/order_book.py`, 29 Dec 2026, this PC only)
Whose orders, at which futures price, how far: [11-live-price.md](methodology/11-live-price.md#level-2-beside-the-price-gexproorder_bookpy-29-dec-2026-this-pc-only).

### Level bubbles (`gexpro/level_bubbles.py`, 30 Dec 2026, this PC only)
What traded at a level against the usual, and what became of the orders that waited there: [11-live-price.md](methodology/11-live-price.md#level-bubbles-gexprolevel_bubblespy-30-dec-2026-this-pc-only).

## 12. Calibration and evaluation
How steady the calculations are; nothing about trading results: [12-record.md](methodology/12-record.md#12-calibration-and-evaluation).

### The Alpha Ledger: one plan per session (`trackrecord/joined.py`, 21 Dec 2026)
Which plan counts for a session: [12-record.md](methodology/12-record.md#the-alpha-ledger-one-plan-per-session-trackrecordjoinedpy-21-dec-2026).

### Today against the sessions before (`gexpro/ghosts.py`, `dashboard/js/ghosts.js`, 27 Dec 2026)
Today's path beside earlier ones: [12-record.md](methodology/12-record.md#today-against-the-sessions-before-gexproghostspy-dashboardjsghostsjs-27-dec-2026).

### Walls held with a small slip (`trackrecord/wall_slip.py`, `studies/wall_slip/v1.json`, 23 Dec 2026)
A second reading: a wall that held to within 5% of the expected move: [12-record.md](methodology/12-record.md#walls-held-with-a-small-slip-trackrecordwall_slippy-studieswall_slipv1json-23-dec-2026).

### Backtesting studies (website: Alpha Ledger, Edge tests; `gexpro/studies.py`)
Levels against random prices, with sample size and correction for many tries: [12-record.md](methodology/12-record.md#backtesting-studies-website-alpha-ledger-edge-tests-gexprostudiespy).

## 13. Quant tab (`gexpro/quant.py`, `gexsys/quant/`, definition `studies/quant/v18.json`)
Every panel of the Quant tab: odds, volatility, edge lab, regime, options, levels through the day: [13-quant.md](methodology/13-quant.md#13-quant-tab-gexproquantpy-gexsysquant-definition-studiesquantv18json).

## 14. The News backdrop (`feeds/macro.py`, 21 Dec 2026)
The figures behind the News page: [14-news.md](methodology/14-news.md#14-the-news-backdrop-feedsmacropy-21-dec-2026).

### Reach odds in the NY AM brief (`trackrecord/reach.py`, v2, 21 Dec 2026)
How often a move of this size was reached since 2017: [14-news.md](methodology/14-news.md#reach-odds-in-the-ny-am-brief-trackrecordreachpy-v2-21-dec-2026).

### In the session briefs (`briefings/backdrop.py`)
Context the briefs quote and nobody grades, such as the 0DTE share of volume: [14-news.md](methodology/14-news.md#in-the-session-briefs-briefingsbackdroppy).

## 15. The session as an auction (`gexpro/auction.py`, 29 Dec 2026, this PC only)
Value area, most traded price, first hour, heavy trading at new lows and highs, and what is known of them: [15-auction.md](methodology/15-auction.md#15-the-session-as-an-auction-gexproauctionpy-29-dec-2026-this-pc-only).

### NQ and ES together (`dashboard/js/tandem.js`, 1 Jan 2027)
Shares of the expected move, CVD from one-minute bars, and the SMT mark: [15-auction.md](methodology/15-auction.md#nq-and-es-together-dashboardjstandemjs-1-jan-2027).
