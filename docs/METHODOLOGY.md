# Mathematical methodology

Each section names the files that hold its math. Most are in `gexsys/` (`engine.py`, `pricing.py`, `parity.py`,
`levels.py`, `extras.py`) and `gexsys/quant/`, the rest in `gexpro/`, `trackrecord/`, `feeds/` and `briefings/`;
[MAP.md](MAP.md) says what each file owns. The tests are in `tests/`; the `tools/verify_*.py` recount the numbers with
code of their own.

Contents

1. [Notation](#1-notation)
2. [Exposure per contract](#2-exposure-per-contract)
3. [The assumed dealer side](#3-positioning-assumption-the-dominant-source-of-model-risk), the largest source of error
4. [Greeks](#4-greeks): [ETF options in index terms](#4a-etf-options-in-index-terms), [overnight](#4a-2-overnight-the-closes-options-at-the-futures-price-basisfutures_implied-since-8-dec-2026), [inputs and missing IV](#4b-inputs-and-missing-iv),
   [an independent check](#4c-independent-check-2026-10-23-live-cboe-data), [the previous session's smile](#4d-the-previous-sessions-smile-gexsyssmilepy-rules-v2-this-pc-only), [today's live smile](#4d-2-todays-live-smile-gexsyslivevolpy-this-pc-only-since-1-dec-2026),
   [the charm clock](#4e-the-charm-clock-gexsysclockpy-clock-v1-9-dec-2026), [level bands](#4f-level-bands-gexsysbandspy-bands-v3-26-dec-2026)
5. [Adding up](#5-aggregation)
6. [Which expirations count](#6-expiration-basket)
7. [Zero gamma](#7-zero-gamma-estimate)
8. [Levels](#8-levels): [additional levels](#additional-levels-gexsysextraspy), [the heatmap's colours](#the-heatmaps-colours-gexsysladderpy-dashboardjsheatmapjs-26-dec-2026), [vanna and charm](#second-order-exposures-extrasgreek_exposures), [reaction counts](#reaction-counts-gexsyssessionpy-reaction_stats),
   [in futures contracts](#futures-contract-translation-website-and-indicator-panel), [daily bias](#daily-bias-gexsysbiaspy-website-bias-tab)
9. [Regime](#9-regime)
10. [What changed](#10-snapshot-changes), [why a level moved](#why-a-level-moved-gexsyswhypy-19-dec-2026), and [price at the heavy lines](#price-at-the-heavy-lines-gexprovisitspy-gexsysheavypy-28-dec-2026-this-pc-only)
11. [Index prices turned into futures prices](#11-mapping-to-futures): [the basis](#the-contract-and-its-basis-gexsysbasispy-roll-week-fix-of-20-dec-2026), [the live price](#the-live-futures-price-gexprolive_pricepy-24-dec-2026-this-pc-only)
12. [How the levels are judged](#12-calibration-and-evaluation): [the Alpha Ledger](#the-alpha-ledger-one-plan-per-session-trackrecordjoinedpy-21-dec-2026), [today against the sessions before](#today-against-the-sessions-before-gexproghostspy-dashboardjsghostsjs-27-dec-2026), [walls](#walls-held-with-a-small-slip-trackrecordwall_slippy-studieswall_slipv1json-23-dec-2026), [the Edge tests](#backtesting-studies-website-alpha-ledger-edge-tests-gexprostudiespy)
13. [The Quant tab](#13-quant-tab-gexproquantpy-gexsysquant-definition-studiesquantv16json)
14. [The News backdrop](#14-the-news-backdrop-feedsmacropy-21-dec-2026), [reach odds](#reach-odds-in-the-ny-am-brief-trackrecordreachpy-v2-21-dec-2026), [the briefs](#in-the-session-briefs-briefingsbackdroppy)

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

## 4. Greeks

* The vendor's own gamma is not used (`recompute_greeks = "always"` in `configs/`): every contract is priced with a
  volatility (4b) and the time left now. A contract without any volatility is left out and counted.
* Models:
  - **Black-76 on the expiry's own forward** for every quoted option (Tradier: NDX, NDXP, SPX, SPXW, QQQ, SPY). F = c S, so
    `Γ = DF φ(d1) c² / (F σ √T)`, `d1 = (ln(F/K) + σ² T / 2) / (σ √T)`; F, c and the discount DF come from the options (4a).
  - **Black-Scholes-Merton** with continuous dividend yield q for the open-interest estimates (OCC): `Γ = e^{-qT} φ(d1) / (S σ √T)`;
    vanna, charm and delta use it on every chain.
  - **Black-76** for options on futures: the same formula with S = F and q = r.
  - SPY and QQQ options are American, and the European formula is an approximation for them. Their volatility comes from the
    out-of-the-money option (4b), where the right to exercise early is worth least. `crr_american` (a binomial tree) quantifies
    the error, and a test asserts it stays under 5% for near-dated ATM ETF puts. Deep ITM American puts and calls near
    ex-dividend dates can diverge more.
* T has a floor of one minute, so 0DTE gamma stays finite. Expiry reference times are set per
  product:
  - SPX/NDX standard monthlies and ES/NQ quarterly options: 09:30 ET (AM, special opening quotation).
  - Everything else: the close, which is 13:00 ET on early-close days.
* Rates and dividends: `GEX_RISK_FREE_RATE` (default 4%) and `GEX_DIV_YIELD_<SOURCE>` (defaults SPX 1.3%, NDX 0.7%, SPY 1.3%,
  QQQ 0.6%). For quoted options they matter only where the quotes give no forward, for a short expiry's discount without
  a long one to read it from, and for the interest between two sessions; for the OCC estimates they price everything.

Validation: `tests/test_pricing.py` compares analytic gamma against central finite differences of
the price (relative error < 1e-3), checks put-call parity, the IV round trip, and the hand value
Γ(100,100,1y,σ=0.2) = φ(0.1)/20.

### 4a. ETF options in index terms

ES uses SPX and SPY options; NQ uses NDX and QQQ. With r = index price / ETF price, each ETF option
becomes an index-equivalent contract: strike K·r (exact; it is only *grouped* with the nearest listed
index strike when levels, walls and max-pain candidates are built: the nearest of every listed index strike in the
chain, the lower one on a tie, if it is within 0.75 × the median gap between listed strikes, else K·r itself to the
cent), open interest OI/r, same IV. Gamma is homogeneous of degree -1 in (S, K), so
Γ(rS, rK) = Γ(S, K)/r and

  (OI/r) · Γ(rS, rK) · 100 · (rS)² = OI · Γ(S, K) · 100 · S²

The converted contract carries exactly the ETF option's dollar gamma. Vanna and charm are degree 0, and
their exposures use OI·multiplier·S, which is also unchanged.

**Every expiry on its own forward** (Tradier chains; `gexsys/parity.py`; the ETFs' since 26 Dec 2026, `gexsys/providers/common.py`
`on_own_forwards`). A call minus the put at the same strike is worth DF (F - K), whatever the volatility. So the quotes of an
expiry say what its forward F is, interest and dividends included, with no rate or yield assumed:
* Quotes: a strike counts when its call and its put both pass V5 (bid above 0, ask above bid, spread at most one tick or 25% of
  the mid; ticks: 0.01 on the ETFs, on the indexes 0.05 for a mid below 3.00 and 0.10 from there) and it lies within 2% of F.
  Weight 1 / (call spread² + put spread²), at least 5 strikes. F decides the 2%, so the fit is repeated from its own answer
  until the strikes stay the same (3 times at most, from the quoted price).
* 30 days or more, index options: a weighted straight line through C - P over K: slope -DF, DF F at K = 0. Shorter, and every
  ETF expiry: DF = e^(-rT) and F is the weighted median of K + (C - P) / DF. r is the median rate of the long index expiries that
  passed V6 and V7, the set rate without one and for the ETFs. A long expiry whose line fails V6 or V7, or gives a DF outside
  0.80 to 1.02, is done the short way.
* V6: the residuals' RMS is at most half the median of (call spread + put spread). V7: a long expiry's rate is within 1.5 points
  of the set one.
* The forward is used when V6 and V7 pass, or when its own error, residual RMS / sqrt(strikes), is at most 0.01% of F
  (`parity.close_enough`): in a fast market the quotes are a few cents uneven, and an ETF's American options never are as even
  as V6 asks. Until 26 Dec 2026 a refused expiry was priced with the set rate and yield, as every ETF expiry was. SPY and QQQ pay
  a quarter's dividend on one day, so in the weeks before it a yearly yield spread over the days put their later forwards too high.

**The price those quotes were made at** (S_q). What an expiry's carry is, F over the price of the underlying, only comes out
right with the price its quotes were made at, not another one:
* The options trade: in the cash session, and while the nearest expiry is SPX's or SPXW's also whenever the futures do, but for 6:00
  to 8:15 PM ET (until then the quotes are the 5:00 PM ones). S_q is the forward of the nearest expiry when that is today's (its
  carry to the close is under a point), else that forward carried back from its date E to the day D of the pass:
  S_q = F / carry(D, E, T),  carry(D, E, T) = exp(r · max(0, days from the payment day of D to that of E) / 365 - q T).
  D is a trading day (an evening from 5:00 PM ET on, a weekend and a holiday belong to the next one), T the expiry's years left, r
  the rate of its fit (-ln DF / T), q the set yield. A
  stock is paid for one trading day after the trade (T+1, `marketcal.settlement_date`), so the interest runs between the two
  payment days: 23 Dec 2026 to the 24th is one night and four days' interest, a Friday to its Monday one day's.
* They do not trade: the quotes are the last session's, but later than the index's close. NDX options are quoted to 4:15 PM ET and
  SPXW to 5:00. S_q is the nearest expiry's F carried back to that session, D its date and T counted from its close.
* The nearest expiry is the first usable one that still trades (`marketcal.option_trades_until`: on a monthly expiry morning
  the AM-settled SPX stopped the evening before). Without any, S_q is the quoted index price.
* A later expiry held from an earlier pass of the session (over 7 days out, asked for at least every 5 minutes; none asked before
  the open is held after it) goes with the price of the pass that asked for it: the forward of the options expiring that day as
  they stood then, on the set rate (`OptionContract.asked_price`), also on the first pass after the close. For one asked for outside
  the session, or when that pass had no usable one, this pass's S_q stands. An expiry that no longer trades while the others do has older quotes than any price at hand:
  its price is F / carry(D, E, T), with its own fit's rate.
* ETFs: S_q is the forward of the nearest usable expiry over exp(r · days / 365), without the yield: no dividend falls inside it.
  Only when the ETF trades without its quarterly dividend for the first time after D and up to that expiry
  (`marketcal.ex_dividend_between`) does the quoted ETF price stand in, as it does without any usable forward. The quotes'
  session D is today in the cash session and from 7:30 AM ET, when QQQ and SPY options are quoted anew (4b); otherwise the
  last one. T counts from the pass at every hour. Later expiries held from an earlier pass as above, on the ETF's own options.
* An expiry without a usable forward gets F = S_q · carry(D, E, T) with the set yield (T from the last close while the options do
  not trade), DF = e^(-r T now), and for r the rate of the expiries fitted the short way, the set one for the ETFs and without such a
  fit.

c = F / S_q is what the expiry's forward is per point of the index; it stays when the price moves (zero gamma, the night). When the
price is a later session's than the quotes, c loses the interest between the two (4a-2). Until 26 Dec 2026 F was taken over the
index's close, or over a later pass's price: the move in between then counted as carry, and at night the futures' price added
it a second time.

**The reference price S** (`engine.forward_terms`), where the levels are placed:
1. while the options trade: S_q, so today's forward, else the nearest one carried back (NQ takes that for the last 10 to 35
   minutes of a session, ES rarely). A forward that only V6 refused counts as above: it lies as near the passes around it as any
   other, which the next expiry's, the stand-in until 24 Dec 2026, does not;
2. while they do not: the index's close (Tradier's, or Yahoo's while Tradier has none), or the price the futures
   imply (4a-2);
3. without a forward: the quoted index price (Yahoo's, at most 2 minutes old, while Tradier's quote is empty).

With the forward path on (`EngineConfig.forward_math`) the reference price is therefore the parity
forward F0, not the quoted index price the ratio was taken against. The converted ETF options are moved onto
F0 (`rebase_etf`): r becomes r·F0/S_quoted, so K and OI scale by F0/S_quoted and its inverse and each ETF option keeps
its own moneyness K/S and, by the identity above, its dollar gamma. Without this, a quoted index off the forward
shifts every ETF strike against every index strike: on 7 Dec 2026 Tradier's derived NDX read above
both F0 and Yahoo's ^NDX on all 17 passes checked, which put every QQQ strike too high.

Outside the cash session r stays index close / ETF close (factor 1). Both prices of the ratio are then the last
close's, while SPXW trades and F0 moves: rebased, r became F0 / SPY's close, so every SPY strike followed the overnight
move instead of standing still. Before the 22 Dec 2026 open the engine's ratio was well below the one of
the close before and of the session: SPY strikes sat too low, in the 9:30 plan too. Fixed
23 Dec 2026 (#341); ES plans and levels frozen outside the session before it keep the old conversion.

### 4a-2. Overnight: the close's options at the futures' price (`basis.futures_implied`, since 8 Dec 2026)

Outside the cash session NDX and NDXP options do not trade, so every overnight quote is the close's. The futures do
trade. While the futures trade (session state ETH) and these options do not, the
close's chain is priced at the index price the futures imply:

  P = F_fut / b_close

F_fut is the newest 1-minute close (when Yahoo's bars are over 20 minutes old, the last trade the same answer names, if
that is newer: since 24 Dec 2026) of the levels' futures contract (Yahoo's bars of it, NQH27.CME from the 10 Dec 2026
roll date, about 10 minutes behind, at or before the snapshot; section 11), and b_close is the measured futures / index
basis of the last close, on the same bars, moved to the next session by the interest i between the two (section 11). That
is the same ratio the levels are mapped with, so the
levels' futures price is the futures' own. Each IV stays solved on the last session's quotes and their own forward F.
Gamma is then priced sticky-strike at P: F' = c·P with c = i·F / S_q (4a), so each forward moves exactly as the futures
did since the quotes were made (i = 1 until 5 PM ET). With the close in place of S_q, as until 26 Dec 2026, the futures' move
between the close and the last quotes counted twice. The same i applies to SPY's options at night, whose quotes are the last
session's while SPXW trades: i = exp(-(r · days between the two payment days - q · days between the two sessions) / 365)
(`parity.settle_carry`), with the index's set yield. The same holds for the exposure
scale (P²), the walls, the first-expiry tags and the heat bands. Zero gamma is a sweep over prices of the same
contracts, so it does not move with P.

The levels stay held at the close in these cases:
- no futures bar from after the close has arrived yet (about the first 10 minutes);
- the futures bar and the last trade are both over 20 minutes old;
- the basis is unavailable;
- P is more than 5% from the close (a bad print);
- the futures are closed.

SPXW trades overnight (Cboe GTH, from 8:15 PM ET), so ES keeps its own live parity forward then and in the curb after the
close (to 5 PM ET). From the futures' reopen at 6 PM until 8:15 PM ET its quotes are still the 5 PM ones: since 24 Dec 2026 ES
takes this path too in those two hours (before, the evening's levels stood off the future). The reference
text names the futures price and its time; the heatmap marks these stretches "options closed: the close's chain at
the futures' price". Tests: `tests/test_overnight_move.py` recounts each gamma with its own Black-76.

### 4b. Inputs and missing IV

**One volatility per strike** (every quoted chain; `gexsys/strike_vol.py`, since 26 Dec 2026). A call and a put at the same
strike and expiry have the same volatility (put-call parity). The one that is out of the money says it best: all of its price is
time value and its spread is the narrower. So per root and expiry, on its own F and DF (4a):
* Each strike's quote is that of its out-of-the-money option: the call at K ≥ F, the put below.
* The quote's time, with or without a bid: in the cash session now. Outside it the bid's time stamp, but never before the last close,
  never after now, never after the option stopped trading, and for every root but SPX and SPXW never more than 15 minutes after the
  last close (a stamp set anew at night is no new quote). T_q is the time from there to the expiry (T, if that is not above 0), at least a
  minute, and the discount DF^(T_q / T).
* From 7:30 AM ET to the open QQQ and SPY options are quoted anew while their last price is still the evening's. When 5 strikes or
  more of the nearest expiry are (the call's and the put's bid stamped since 7:30, both passing V5), every option with such a stamp
  counts as quoted now and the ETF's others as not quoted. Tradier stamps the evening's quotes anew at 3:00 and 6:30 AM ET, so
  only stamps from 7:30 on count.
* **quote**: the mid of a two-sided quote (ask above bid, bid above 0) solved with Black-76, when half its spread is worth at
  most 5 volatility points (half the spread ≤ 0.05 × vega, vega the price per 1.00 of volatility at that solution) and the
  volatility is at most 500%.
* **between**: a strike without such a quote, between two that have one: the straight line in the strike between the nearest two.
* **beyond**: past the last such strike: its volatility plus the slope of the least-squares line through the 6 last ones on that
  side (all of them when there are fewer; one alone: flat) times the distance; at most the volatility at which the strike's own
  out-of-the-money option costs its ask (any ask above 0, bid or not; none when it has no solution), but never under half of the
  last one's, and at most 500%.
* The call and the put at a strike both take it. An expiry in which no quote says enough: the vendor's own volatility
  (ORATS' mid_iv, else smv_vol, the first with 0 < IV ≤ 500%), else the borrowed IV below.
* **Read off its sister** (`strike_vol.lent`): an expiry that ends within 7 × 24 hours and whose own quotes are of an earlier session
  than the one now under way or next (`marketcal.globex_date`: from 5:00 PM ET the next trading day's), when the other product's expiry
  that ends at the same moment (QQQ's for NDXP and the reverse, SPXW's for SPY and the reverse) is quoted in this one, with at least 6
  strikes of the kind "quote". Quoted in this one: SPXW from 8:15 PM ET (until then its quotes are the 5:00 PM ones, the ended
  session's), QQQ and SPY from 7:30 AM once they are quoted anew as above, NDXP from the open. It takes the sister's volatilities at the same share of the forward: with F_now this expiry's own forward
  now (S_now × its c, 4a; before the open i × F / S_q × the futures' price, 4a-2) and F_s the sister's, each of the sister's quoted
  strikes K_s counts at K_s × F_now / F_s, and this expiry's strikes are "between" or "beyond" those (no ask holds a "beyond" back: its own
  are the earlier session's; the half and the 500% do). Its forward, discount and time left stay its own. In practice: NDXP on QQQ's
  quotes from 7:30 AM ET to the open, and SPY on SPXW's from 8:15 PM to 7:30 AM ET.

Why the last one: a night takes two thirds of a day's hours and little of its movement. The volatility an option was quoted at in the
evening, spread evenly over those hours, is therefore far too low for what is left by the morning, and the gamma of today's expiry
too high and too narrow. Until 26 Dec 2026 NQ's morning levels, and the move left today, were priced that way. An expiry a week out
or more loses little by a night, and QQQ's morning quotes of those are wide. The session's, week's and month's expected moves
([section 8](#additional-levels-gexsysextraspy)) are counted from the time of the expiry's own quotes and keep the volatilities of those.

The result counts each kind (`forward.iv_source`) and names every expiry's forward, price and quotes (`forward.fits`, `etf_fits`) and
each one read off its sister (`forward.lent`).
Until 26 Dec 2026 each contract took the volatility of its own quote, else the other type's, else the vendor's. The two at a strike
then disagreed, and far strikes quoted in pennies changed theirs with every tick: that, not the market, moved most of zero
gamma from one minute to the next.

**The OCC estimates** (and any chain without its own quotes) keep the older order: the vendor's IV (0 < IV ≤ 500%, since chains
carry 1000% placeholders); else solved from a two-sided quote's mid with the set rate and yield, European, in log-vol, on
[0.01%, 500%], refused when half a cent of price moves it more than 2 points (`gexsys/pricing.py`); else the **borrowed IV**,
counted in the warnings, which never depends on the order of the feed:
* the smile: every basket contract's own IV, open interest or not, grouped by (root, expiration); several at one strike are averaged.
  "Expiration" is the exact expiry time, so SPX (AM) and SPXW (PM) on one date are two curves;
* the curve used: the contract's own root and expiration if it has any IV, else the same expiration over every root;
* the value: the IV at the same strike if there is one; else linear in strike between the nearest IVs below and above; beyond
  the ends, the end's IV.

With `recompute_greeks = "always"` the vendor's own gamma is never used: Cboe rounded it to 4 decimals, which overstated deep
in-the-money 0DTE gamma by ~40x.

### 4c. Independent check (2026-10-23, live Cboe data)

A separate script recomputed everything from the raw Cboe responses with its own OCC parsing, expiry
times, Black-Scholes gamma, IV solver and zero-gamma search, valuing ETF options in their own prices.
Results vs the engine: net GEX within 0.006% (ES) and 0.002% (NQ); call wall, put wall and absolute-gamma
strike identical; zero gamma within 0.001 points (ES) and 1.2 points (NQ, from QQQ's 0.6% vs NDX's
0.7% dividend yield); futures mapping exact; vanna, charm and max pain identical.

That was Cboe's own chain, in use until 20 Nov 2026. `tools/verify_tradier.py` recounts the Tradier chain,
`tools/verify_math.py` and `tools/verify_smile.py` the OCC estimates.

### 4d. The previous session's smile (`gexsys/smile.py`, rules v2, this PC only)

For each expiry of session P. P is the last completed session, read from LSE's Greeks file or, until that is out, from
its last trades as this PC saved them; without either, the session before it, in the same order:

* Rows: out of the money against the forward F = S·e^((r−q)T), IV in [0.03, 3.0], last trade inside P's
  cash session, expiry after P's close. S is the row's own underlying price; T = (expiry − last trade) / 365 days.
* x = ln(K/F)/√T, so expiries of different length share one axis. Rows from P's last hour are used; the whole session
  only when the last hour cannot make a smile.
* Bins of width 0.1·σ_ref (σ_ref = the VIX-family vol at that expiry). In a bin, rows further than max(2 vol pts,
  3 MAD) from the median are cut; the bin is the mean of the rest, x and IV alike. Every row weighs 1 (rules v2,
  1 Dec 2026: LSE's volume is the download day's, 0 on a chain fetched the next day, so it is neither a filter nor
  a weight).
* Screen: a bin is compared with a Theil–Sen line through up to 3 bins on each side (itself left out); the worst one
  goes while it misses by more than max(3 vol pts, 4 × the median miss), at most a quarter of the bins.
* Fit: at least 5 bins, 2 on each side of x = 0; monotone cubic (PCHIP) through the bins, flat beyond the ends.
* Today, contract with strike K, expiry e: x from today's price and time left; IV from e's own fit, else total
  variance interpolated in time at equal x between the nearest fitted expiries, else the nearest fit. If P is the
  session before the vol date, the result is multiplied by curve_vd(T)/curve_P(T) of the VIX-family curve.
* 0DTE: no vol (left out). Fit quality per expiry (RMS miss in vol points, outliers) is in the
  snapshot's `smile` block.

Checked by the verifier with its own code on synthetic rows shaped like LSE's (3 expiries, 51 claims: bins, screen,
fit, IV and gamma), all within the tolerances fixed beforehand. Since 22 Dec 2026 `tools/verify_smile.py saved` recounts
the newest session's own LSE trades, as this PC saved them, after the close: all matched on 22, 23 and 24 Dec.

### 4d-2. Today's live smile (`gexsys/livevol.py`, this PC only, since 1 Dec 2026)

In session, LSE's WebSocket stream (`gexsys/providers/lse_stream.py`) sends every option trade with its price, the
underlying price and LSE's IV. The newest trade per contract today is kept, and each minute's changes are saved on
this PC.

* Rows: the 4d rules on today's trades, with one change: today's own expiry is kept (until 15 minutes before it
  expires). T runs from the trade to the expiry (`marketcal.option_expiry_time`: AM-settled SPX/NDX monthlies at
  09:30, the rest at the close).
* Cross-check: each row's IV is solved again from its price; a row more than 5 vol points from LSE's is dropped and
  counted.
* Fit: 4d's bins, screen and PCHIP, on the last 30 minutes' trades, the session when that is too few.
* Each contract's IV, in order: its expiry's fresh fit (a trade within 30 minutes); yesterday's shape at today's
  at-the-money level; for 0DTE, today's neighbouring fits; yesterday's surface; live fits interpolated in total
  variance; the VIX-family curve.
* The levels then come from section 5 on, unchanged, with OCC open interest. Plans graded in the track record freeze
  before 09:30 and never use live trades.

Recounted independently from the saved minutes by `tools/verify_livevol.py` (tolerances: IVs 1e-6, GEX 1e-6
relative, walls identical, zero gamma 0.01 points).

### 4e. The charm clock (`gexsys/clock.py`, clock-v1, 9 Dec 2026)

Today's chain repriced at later times in the cash session. **Only time changes:** each contract keeps its IV, open
interest, positioning sign and the price it was priced at (sticky strike, as `gamma_profile`).

* **Horizons** (`clock.horizons`, from `marketcal`, so early closes work): now + 30 min, each full hour after it, the
  close - 15 min, the close - 1 min. Before the open they start from the open; from the close - 1 min, none ("the
  session is over").
* **At a horizon h:**
  * T = (expiry - h) / `YEAR_SECONDS`, floored at `pricing.MIN_T`.
  * A contract whose expiry (its own settlement time; AM-settled roots go at the open) is at or before h drops out.
  * A contract on its own forward keeps its carry rates: c_T(h) = c_T^(T_h/T), DF(h) = DF^(T_h/T).
* **Outputs per horizon:**
  * zero gamma (the engine's crossing rule, without its 80% coverage test: a row without an IV is left out here);
  * the walls (the largest call / put exposure at or above / below the price, held as in section 8);
  * each named level's strength change: CW, PW, C1, C2, P1, P2 and Ab1, as total |exposure| of the strikes within
    half a band width, `ladder.band_width`. Sign is ignored, so a percentage stays meaningful.
* **Pin candidate:** the strike with the largest |net exposure| within 0.5 sigma of the price at the close - 15 min.
* **Charm flow:** sum of sign x OI x multiplier x S x charm x 3600 / `YEAR_SECONDS`, the modeled dealers' delta change
  per hour from time passing alone. charm is `pricing.bsm_charm` (per year, time passing). The Cockpit shows its
  negative, the hedge trade (+ = dealers buy), the same sign as `charm_flow_usd_per_day` on Levels and Bias.
  * Black-76 futures options use q = r.
  * On the forward path the rates the carry implies are used: r = -ln DF / T, q = r - ln c_T / T. DF x c_T = e^(-qT) is
    then exactly the delta factor of an option on F = c_T x S.
* **Futures:** prices map with the same mapping as the other live levels.
* **Proof:** `tests/test_clock.py`; recounted from the raw answers by `tools/verify_greeks.py` (check.py step greeks).
  * At h = now every row's gamma and exposure equal the engine's, bit for bit, and zero gamma and the net equal the
    calculation's.
  * Charm matches a finite difference of delta in time (relative 1e-4) for BSM, Black-76 and the forward path.
  * At-the-money 0DTE gamma rises into expiry while off-strike gamma falls.
* **Labelled "model":** "time decay only; price, IV and open interest held". A pin candidate is not a prediction.

### 4f. Level bands (`gexsys/bands.py`, bands-v3, 26 Dec 2026)

Each level's 80% band: the 10th to 90th percentile of 400 recalculations in which the uncertain inputs move. Every
draw recomputes zero gamma, the walls, the nearest expiry's C1, C2, P1, P2, Ab1 and its 0DTE flip with the engine's
own rules. The bands are computed in the background on this PC, at most every 5 minutes per market and chain, from the
newest calculation (the OCC path only while the Tradier chain is not fresh: no Tradier calculation in the last
10 minutes); the Cockpit tells a level's band when it is pointed at, in the ladder or on the chart, mapped to futures with
the result's own mapping. This section is the definition: `tools/verify_bands.py` regenerates passes from it alone.

**bands-v3 (26 Dec 2026).** The IVs are drawn as the engine now makes them (4b): one price per quoted strike, that of its
out-of-the-money option; the strikes between and past the quoted ones follow, and the call and the put at a strike share one
IV. And each contract's open interest changes as one real contract's did, no longer by its bucket's one factor: with that,
two strikes of one bucket could never change places. Tested on the December sessions, each with the other sessions' changes only:
the old bands held the wall that the next file's open interest gave clearly less often than the 80% they claim, these about
as often. v2 rows are kept as they were.

**bands-v2 (20 Dec 2026), after an independent check of the bands-v1 rows (11 Dec 2026).** OCC files are dated by the session they
report and paired only across consecutive sessions (v1 paired capture-day folders: two of 14 pairs were weekend
copies of one file, factor 1 everywhere); the ETF-ratio range comes from the saved snapshots (v1 kept it in memory:
lost at every restart); QQQ / SPY IVs are drawn from their own quotes (v1 held them, at times most of NQ's nearest-expiry
gamma); each row says its roll week, when its inputs were all in and the numpy that drew it. The rows of a
version are never changed and belong to that version's study: `studies/band_width/v1.json`, `v2.json`, `v3.json`.

**A level outside its own band.** The draws also move open interest near the price by what past sessions did, and it mostly
grows, so all 80% of them can sit on one side of the level. That is not an error: today's new positions show only in
tomorrow's open interest, so the level may lag. The Cockpit marks such a band with ↑ or ↓ and says so. A wall that is held
([below](#8-levels)) can lie outside its band as well: a draw has no hold, its wall is the biggest strike of that draw.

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
and the bucket's total as its own total did.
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
* Each contract's own change. The bucket's contracts with OI above 0 in both files, in the order of product, expiry and
  strike, have each a ratio x = OI on b / OI on a and a share of their summed OI on a. For every contract of the pass (row order)
  one uniform number u in [0, 1): it takes the x of the first of them whose cumulative share is above u. The OI factor of the
  pass's contract is then x F (sum of OI) / (sum of OI x), F the bucket's factor and both sums over the pass's contracts of that
  bucket, so the bucket's total changes by F.
* Measured 2-11 Dec (7 pairs): the typical bucket changes 1-4%; 0DTE at the money grows 1.4x to 24x over its last
  session, so 0DTE-driven levels get wide bands. That is real, not noise.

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
most. `studies/band_width/v3.json` reads the bands-v3 rows; the pin candidate's study is
`studies/pin_forecast/v1.json`. The pin study needs 40 sessions, the band study 40 graded touches in each width group; the Quant
tab and `tools/band_studies.py` count sessions against 40 for both.

**Proof.** `tests/test_bands.py`; `tools/verify_bands.py` (a step of `tools/check.py` and the math check) regenerates
the newest Tradier rows with its own code from this section and the same raw inputs (the calculation rebuilt from the
saved Tradier answers): seed, counts and strike levels exact, ZG and flip relative 1e-6.

## 5. Aggregation

Exposure is kept per contract and aggregated by strike (call/put/net/abs plus OI), by expiration,
and by DTE bucket (0DTE, 1DTE, 2–7D, 8–30D, 31D+). Totals: net, call, put, gross, and the sums of
positive-net and negative-net strikes.

The buckets count whole 24-hour days left, not dates: after the close "0DTE" here is the next day's expiration, and on a
Friday evening Monday's is still in 2–7D. The first expiry's levels (section 8) are called 0DTE only when it expires today.

NDX and QQQ options are added up together, and so are SPX and SPY, once each ETF option is in index terms (section 4a).
NQ and ES are never mixed.

## 6. Expiration basket

Expirations with T ≤ 0 are always excluded. On the Tradier chain, a chain whose response came at or after an
expiry that the pass still prices (T > 0 at the pass's own time) is left out too, with a warning: it holds no live
quote (the 3:59:57 PM ET pass of 7 Dec 2026 priced QQQ's 0DTE chain answered at 4:00:19 PM). By default the basket is every expiration that
settles by 9:30 AM ET of the date `max_dte` (45) days after the session's, including 0DTE: one that settles at the close is in up to 44
days out, an AM-settled one up to 45. The session is the one under way or next, from 5:00 PM ET the next trading day's, so a session has
one set of expirations, from the evening before to its own 5:00 PM. Until 27 Dec 2026 the days counted from now: the AM-settled monthly,
the largest block of open interest, then came in at the opening bell itself, on a Tuesday 45 days before it ends, and the levels jumped
off the plan frozen before it. `include_0dte=false` removes the same-day expiry. An explicit
`expirations: ["YYYY-MM-DD", …]` list overrides both, among the expirations fetched with these two settings.

## 7. Zero gamma (estimate)

The method is sticky-strike re-pricing over a price grid:

1. Grid: Pᵢ = S(1−g) + 2gS · i/(n−1) for i = 0 … n−1, with g = `grid_pct` (default 5%) and n = `grid_steps`
   (default 201).
2. At each P, every contract keeps its IV, T, OI and sign. **Gamma is recomputed** with BSM/Black-76
   at P, and the unit scale uses P. Time does not decay across the grid.
3. Net(P) = Σ sᵢ · OIᵢ · Γᵢ(P) · Mᵢ · scale(P).
4. Crossings are sign changes between adjacent grid points, located by linear interpolation; a grid point where
   Net(P) is exactly 0 is itself a crossing.
5. **Selection rule:** the crossing nearest the reference price. All crossings are exported as
   alternatives.
6. Zero gamma is **not** returned in these cases:
   - there is no crossing in range (status `NO CROSSING`);
   - contracts with IV make up less than `min_profile_coverage` (80%) of gross exposure (status
     `UNAVAILABLE`), because contracts without IV can't be re-priced.

With the settings in use the second case cannot happen (`recompute_greeks: "always"`): a contract without any IV is left
out altogether. The whole calculation is refused (`UNAVAILABLE`, no levels) when more than half of its gross exposure sits
at strikes over 10% from the price (`max_far_share`): the source has then lost open interest or vols near the money.

The current sign of net GEX is never used as a zero-gamma level.

## 8. Levels

| Level | Definition | Metric shown |
|---|---|---|
| Call wall | strike with max \|Σ call exposure\| in the basket | `|call exposure|` and call OI |
| Put wall | strike with max \|Σ put exposure\| | `|put exposure|` and put OI |
| Max +GEX / Max −GEX | strike with the largest positive / most negative net | net exposure |
| Concentrations | strikes with \|net\| ≥ `min_share` (4%) of Σ\|net\|, top `top_n` (6) | share |
| Near-price clusters | runs of adjacent significant strikes within ±`cluster_window_pct` (1.5%) | exposure-weighted centre |
| Expected move | S · IV_ATM · √T to the nearest expiry whose options still trade (an AM-settled monthly stops the evening before it ends), plus the ATM straddle mid when quoted. ATM: the strike of the nearest expiry closest to S that has both a call and a put with open interest and an IV (its own or borrowed, section 4b), over every root in the basket (ETF strikes in index terms, so a QQQ strike × the ratio can win over an NDXP strike; there is no straddle then, because a converted option carries no quote); IV_ATM: the mean of every IV at that strike (`gexsys/engine.py` `expected_move`) | points |
| Gamma-weighted distance | Σ\|net_k\|·\|K−S\| / Σ\|net_k\| | points |
| Near-spot concentration | gross at grouping strikes within ±1% of S, edges included / total gross | share |

Near-price clusters, gamma-weighted distance and near-spot concentration are computed and saved; no page shows them.

Walls use the magnitude of *gamma exposure*, not raw OI, and they do not depend on the sign model.
By default (`wall_side_filter=true`) the call wall is searched at or above S and the put wall at or
below S. Without the filter, deep in-the-money calls with large OI can put the "call wall" below price.
Set `"levels": {"wall_side_filter": false}` to search all strikes.

**A wall is held until another strike is clearly bigger** (`gexsys/steady.py`, `studies/wall_hold/v2.json`, sessions from
24 Dec 2026; the call wall, put wall and absolute gamma strike, NDX and SPX). Two strikes with almost the same gamma traded
places on nothing: on 23 Dec 2026 the NQ call wall went back and forth between two strikes dozens of times. The level of the last
saved calculation of the same source now stays, unless:
- price has crossed it (the two walls only: the absolute gamma strike has no side), or that calculation is more than 2
  hours old: the largest strike is taken;
- the largest strike is more than one listed step away (NDX 10, SPX 5) and has more than 5% more gamma. Each strike's gamma
  is counted with its neighbours' one step away, because a QQQ or SPY strike changes index strike when the ratio moves a point;
- the largest strike is one step away and has been the largest in every saved calculation for 15 minutes. Shorter than that
  it is nearly always the same QQQ or SPY contracts in the next slot.

So the largest strike can have up to 5% more gamma than the one shown, each counted with its neighbours (the shown strike
alone can hold less than that), or any amount more for up to 15 minutes while it is one step away. The gamma and open
interest given with a held level are those of the biggest strike within one step of it. The largest strike is saved beside
it (`top`). Calculations saved before this rule are never rewritten: a replay of an older session still jumps. The
confidence bands (section 4f) redraw the largest strike without the hold, so a held wall can lie outside its own band.

Result (definition SHA-256 `e986b47c`…, saved cash sessions recalculated on today's code): the 5% was chosen on 7, 14 and 15
Dec 2026. On the six test days, 16-18 and 21-23 Dec, jumps that came back within 15 minutes fell from 426 to 45 in NQ and
from 70 to 8 in ES, 89% each (at least 70% was needed), over about 890 calculations a market. That is steadiness only: it
says nothing about whether price reacts at a wall.

### Additional levels (`gexsys/extras.py`)

| Level | Definition |
|---|---|
| 0DTE / next-expiration ZG, call wall, put wall | The core definitions above, recomputed on the nearest expiration only. Labeled `0DTE` when it expires today (ET), else `next MM-DD`. When that expiration has no usable vols, the next of the first three stands in, under its own date. The wall hold (above) does not apply to these walls. |
| Volume walls | The strike with the most call **volume** from S up to 5% above it, and the one with the most put volume from S down to 5% below it, over the basket. Today's volume, live from Tradier (expirations more than 7 days out up to 5 minutes old), so it moves intraday; outside RTH it is the last session's. None on the OCC chains, which have no volume. |
| OI walls | The same with raw open interest. |
| Max pain (per expiration) | argmin over that expiration's strikes K* of Σ calls OI·max(0, K*−K) + Σ puts OI·max(0, K−K*). Per expiration date: index and ETF options, AM and PM settled, together. A tie takes the lower strike. A popular statistic, not a price target. |
| Daily expected move | anchor ± S·√V, V = implied variance of one full session from w(e) = IV_atm(e)²·T(e) (T in calendar years, as the IVs are annualized). At the money: the strike nearest the price the options are quoted at, which is the reference price (section 4a), and with the market closed the last close, except for SPX options while they trade at night: their live forward (until 26 Dec 2026 the last close for them too, which read their move too large). Market closed: w of the expiration at the next session's close, with T counted from the quote time (never before the last close), since free quotes and IVs stay frozen overnight; on the OCC backup the vol curve is read at that same T. Market open: one full session of forward variance, (w(e₂) − w(e₁)) ÷ n, with e₁ < e₂ the first two session closes that have an expiration with an IV (normally today's and the next session's, n = 1) and n the sessions after e₁ through e₂ (until 13 Dec 2026, with no next-session expiration or no IV for today's, the variance from now was divided by the sessions left, which counted today's remaining hours as a whole session). Only one expiration, a second one with no more variance than the first, or nothing settling at the next close: w(first) ÷ sessions until it. OCC backup, market closed: V = VIX1D² ÷ 252, one session whatever the calendar gap (VIX1D × VXN/VIX for NDX; study weekend_move v1, `tools/stress/weekend_move.py`); without a VIX1D close, the rule above. |
| Session's expected move, as shown and saved with the plan (`gexsys/session_move.py`, from 24 Dec 2026) | One number per session, NQ and ES alike: the move from the previous cash close to this session's close. It is the median of the daily expected moves (row above, market open: forward variance from that close to the next) saved in the last 15 minutes before the previous close; none there, the last one after 9:45 AM ET; none at all, the row above as it is, marked `daily_def: now`. Only calculations whose number is that session's count: OCC + LSE, as long as it leaves today's options out, gives the one after it (23 Dec 2026: the holiday weekend's for the half day). A plan taken from the sealed 9:20 AM cloud capture gets this PC's held move. Held until this session's close, centred on the previous close. A median because NQ's quotes widen around the close. Before this, ES counted from the present minute overnight and both showed the *next* session's move in the session (23 Dec 2026). Weekly and monthly: the day's variance inside them is replaced by the held one, so a week that ends with this session is this session's move (until 26 Dec 2026 only while the market was open: outside it ES's week lost the hours that ran off and jumped back at the open). The OCC backup (`occ+vix`) has no quotes at the close, only a vol curve over calendar days, so its held move is the row above for a closed market, one session at the last close's VIX1D, and in the session the newest of those saved before the open (from 24 to 27 Dec 2026 its calendar days were held: 1.9 times one session for Mon 28 Dec, four days after the last close, and 0.8 times for Thu 24 Dec; only the public plans of 24 Dec were frozen with it, and they are never rewritten). ATM IV: the index's own options, an ETF's only without them. Recount, the week and the month too: `tools/verify_em.py`. |
| Each coming session's own move (`gexsys/extras.py` `priced_days`, from 25 Dec 2026, Tradier's chain only) | S·√(w(B) − w(A)) for two sessions in a row, A then B: the move from A's cash close to B's, 1σ. w is the total variance the index's own straddles hold at the money, from two-sided quotes alone (any open interest, no index price, no clock). Forward: the median of K + (call − put) ÷ DF over the 15 strikes where the call and the put cost most nearly the same, DF at the assumed rate. Each of the 9 strikes nearest it gives the σ√T of its straddle's mid (Black-76); the lowest two and the highest two are dropped, the rest averaged, squared (of 9 ways tried on 6 saved days, among the least noisy: read again 2 minutes later a day's price moves under 1.5% in 9 of 10 cases, at most 7%; one or two bad quotes cannot move it). S: the reference price (section 4a) in the session, the index's last close outside it. Not the IV of the row above: that takes the strike nearest the index with open interest on both sides, which on NDX's newest expiries can lie a few percent away (7 Dec 2026). Today's own expiry, taken off in the session, needs one such strike, the others five. The session of the expected move itself shows that very number. At most 8 sessions, ending at the first without an expiration; no number where w(B) is not above w(A), or where the two days' quotes are more than 30 minutes apart. After the close it is held like the session's move: by date, the median of the calculations of the last 15 minutes. A session after a weekend or holiday carries the closed days too. What options charge, not a forecast. Shown on News. Recount: `tools/verify_em.py` (tolerance 0.5%). |
| Weekly expected move | anchor ± S·√V, V = w(this week's last expiration), never less than the daily V; during RTH today's full-session variance + w(week) − w(today). |
| Monthly expected move | As the weekly, through the next third Friday (the trading day before it when that is a holiday). |
| Expected-move anchor | Previous session close during RTH; the last close outside RTH. The bands stay fixed for the session. |
| GEX profile | Net exposure summed into equal-width bins over ±2.5% of S. The width is the one of 0.5/1/2/2.5/5/10/25/50/100/250 whose number of bins comes nearest to 40 (NDX at 28,000: 50 points, 29 bins; SPX at 7,400: 10 points, 38 bins). Scaled to −99..99 of the largest bin. |
| Absolute gamma strike | argmax over strikes of Σ\|exposure\| (calls and puts together). Independent of the sign assumption. |
| "thin" beside a C or P level (website, 23 Dec 2026) | its net gamma is under 5% of the first expiry's strongest C or P level. Such a level rests on few contracts and can jump far between readings. A mark only: ranks, pastes and grades do not use it. In the Cockpit's ladder the share itself says it since 28 Dec. |
| Levels drawn (28 Dec 2026) | The Cockpit's chart and ladder, Director, Telescope and the Heatmap's right margin draw what the TradingView indicator draws of the first expiry: the walls, zero gamma, the 0DTE flip, C1, C2, P1, P2 and, of C3 to C7 and P3 to P7, each with 5% or more of the strongest one's share as the paste holds it, to a tenth of a percent (`thinLevels`, for a past time `gexsys/session.py` `weaker_ranks`). Ours add Ab1. The next level above and below (Cockpit, the plan, Levels near price) is always one of them. From the third rank down they are only drawn: What changed, touches, alerts, the 9:30 plan and the grades stay with the nine named ones. `tests/test_level_lines.py` and `tests/test_browser.py` count them again from the paste's own words. |
| By weight (Cockpit, 28 Dec 2026) | The indicator's own view and its rules, for the chart, the ladder, the map and the next levels alike (`ckWeight`, `ckRows` in `dashboard/js/cockpit.js`). A row is as heavy as its share, the percentage the paste holds (`level_shares` for a past time; saved without one: a thin line and no number): line 1 px for each 6.5% (1 to 8), larger type from 10% and again from 25%. Levels within 0.03% of the price of each other are one row, at the price and in the colour of the first of C1, P1, call wall, put wall, zero gamma, C2, P2, 0DTE flip, C3 to C7, P3 to P7; its share is the first one's that has one. A rank under 5% of the strongest joins the row at its price, or else is a tick with its name and no line. Ab1 is named only where nothing else stands. `tests/test_level_lines.py` makes the rows again by the rules it reads from the indicator's file, 400 random cases. |
| If price goes there (Cockpit, 28 Dec 2026) | The curve beside the regime: the zero-gamma search's own profile (`gamma_profile` in `gexsys/engine.py`: every contract's gamma counted again at each price, with its open interest, sign, volatility and time to expiry unchanged), in futures prices by the levels' mapping. A price between two of its 201 points is read on the straight line between them; past its ends (5% either side) nothing is said. Within 0.15% of a change of sign it says "changes sign", the engine's own limit for no clear regime. The curve at the calculation's own price is the published net gamma. Not saved for past times. `tests/test_if_price.py`. |
| Ranked tags (R: C1-C5, P1-P5, Ab1-Ab3; R0, first expiry only: C1-C7, P1-P7, Ab1-Ab3) | Strikes within 6% of the reference (R0: 3%), strongest first: C by positive net, P by negative net, Ab by total gamma. A strike within one band width (`gexsys/ladder.py` `band_width`) of a level already taken adds its exposure to that level instead of taking a rank, so a tag's value can exceed the single-strike Max ±GEX or absolute gamma strike, and Ab1 can name a different strike (`gexsys/levels.py` `ranked_levels`). |

### The heatmap's colours (`gexsys/ladder.py`, `dashboard/js/heatmap.js`, 26 Dec 2026)

Every snapshot saves its net GEX per 1% move within ±4% of the price (`heat_profile`): strike by strike, those with at
least 2% of the largest one, and in rows one `band_width` high (NDX 40 points, 25 when it is below about 26,370; SPX 10),
each strike in the row whose centre is nearest.
The page paints the strikes, each against the strongest one of the same moment:

```
shareₖ(t)    = |netₖ(t)| / maxⱼ |netⱼ(t)|
strengthₖ(t) = 0                               where shareₖ ≤ 0.12
             = ((shareₖ − 0.12) / 0.88)^1.2    elsewhere;  blue where netₖ > 0, orange where netₖ < 0
```

- netₖ(t) is the mean of the snapshots inside one candle, then of that candle and its nearest neighbours that have a
  snapshot (3 on each side at 1 minute, 2 at 5, 1 at 15): a few minutes each way in the session, up to an hour and a half
  overnight, when a snapshot comes every half hour. A strike that one of them left out counts as zero there.
- A strike is a line 10 (NQ) or 2.5 (ES) points high at K · factor + offset, with the mapping saved with its snapshot. One saved in
  the expiring contract's prices beside candles of the next (11 to 18 Dec 2026) has now's ratio, moved back by the interest.
  Where two lines meet the stronger one shows, never their sum.
- The hover and the bars on the right show the snapshot's own numbers, not the mean.

The colour says where the gamma is at a moment, not how much there is: the legend gives the latest strongest strike's
amount. Until 26 Dec 2026 one scale held for all days, and everything above one amount had the same full colour. On 24
Dec, a half day with options expiring at 1:00 PM ET, that was every row near the price: the session was one blue block,
although each row, recounted from the raw options, was right. Snapshots from before 26 Dec 2026 hold only the rows; they
are painted by the same rule, each row fading at its edges.

`tools/verify_heatmap.py` compares every column with its snapshot, and `tools/verify_tradier.py` the newest calculation's
rows and strikes with a recount from the raw options, within 0.5% of the largest.

### Second-order exposures (`extras.greek_exposures`)

These use the same positioning signs sᵢ as GEX, and only contracts with an IV. Their coverage of
gross GEX is reported.

| Quantity | Formula | Meaning |
|---|---|---|
| Vanna exposure | Σ sᵢ·OIᵢ·Mᵢ·vannaᵢ·S·0.01, with vanna = ∂Δ/∂σ = −e^(−qT)·φ(d1)·d2/σ | change in dealer dollar delta if implied vol rises 1 point |
| Charm exposure | Σ sᵢ·OIᵢ·Mᵢ·charmᵢ·S/365, with charm = ∂Δ/∂t (BSM with dividend q) | change in dealer dollar delta per calendar day at this moment's rate |
| Hedge flow | −(vanna exposure), −(charm exposure) | dealers trade opposite their delta change to stay hedged |
| On a 1% fall, on a 1% rise (since 27 Dec 2026) | −(D(0.99·S, 0) − D(S, 0))·S, −(D(1.01·S, 0) − D(S, 0))·S, with D(p, h) = Σ sᵢ·OIᵢ·Mᵢ·DF·c·N(d1) at the price p, h later: F = c·p on the contract's own c and DF (4a; without them (rate − q)·T and the rate), its own IV, T − h left, at least a minute | what dealers buy (+) or sell (−) over the whole move, IVs and time standing still |
| Charm to the close (since 27 Dec 2026) | −(D(S, h) − D(S, 0))·S, h = the time from now to the next cash close; not in its last 15 minutes | what they buy or sell until then because time passes, the price and the IVs standing still |

Both use the set rate and the set yield of the contract's own product, not its expiry's own forward (4a).
Both Greeks are validated against central finite differences of delta (`tests/test_pricing.py`), and the totals recounted from
Tradier's raw answers by `tools/verify_greeks.py`: a closed form, and differences of its own option price.
Both, like net GEX "per 1% move", are rates at this moment, not forecasts: an option with hours left cannot keep its
charm for a day, and gamma changes over a 1% move, sometimes its sign. The Levels page therefore shows the last two rows
(`extras.hedge_trades`), in futures contracts: until 27 Dec 2026 it showed the two rates as if they held for the whole 1%
and the whole day. A made-up case: a call 0.5% above the price, 6.5 hours left, 15% vol. Its
delta is 0.11 and its charm -0.43 a day, but it can lose no more than the 0.11.

### Reaction counts (`gexsys/session.py` `reaction_stats`)

How often price came to C1, P1, Ab1, the 0DTE flip, zero gamma and the two walls, and what it did in the hour after: the paste's `S`
(level:touches:held:median bounce) and Director's line under a level. A count of the past without a comparison, so no proof of anything.

* **Prices:** the free 5-minute futures candles, day and night, that this PC keeps (`quant/contract-bars-<M>.json`), with the source's newest
  answer over them. The hosted build keeps none and asks for a month.
* **The level** at a candle is the one of the newest calculation saved before the candle began, in futures with the mapping saved with it.
  The calculations of the last 12 days count (the hosted site keeps 7 days of them); Director says from which day on there were
  candles too. One in another contract's prices than the candles of its time is left out: until 18 Dec 2026, 9:30 AM ET the levels
  stayed in December's prices, 1% under March's candles.
* **A touch:** the candle's range comes within 0.02% of the level, 6 candles or more after the last touch of the same level name.
* **Held:** none of the next 12 candles closes more than 0.05% beyond the level, seen from the side of the close before the touch. With
  fewer than 6 candles after it a touch is not counted yet.
* **Bounce:** how far those candles went back from the level at most, futures points; the median over the held touches.

Counted at most once an hour. Recounted, with the pastes of the two newest ledger days, by `tools/verify_greeks.py`. Until 29 Dec 2026 they
were made on Yahoo's answer of the moment alone: five dates, not 12 days, and after midnight ET that day without the evening's last hour.

### Futures-contract translation (website and indicator panel)

Dollar figures become contracts by dividing by one contract's notional, futures price × point value:
- point value is $20 for NQ, $2 for MNQ, $50 for ES and $5 for MES;
- the indicator uses `syminfo.pointvalue` of the chart, so it adapts automatically;
- example: −$1.2B per 1% ÷ (29,900 × $20) ≈ 2,000 NQ contracts per 1% move.

Zero-gamma distance in σ is (price − zero gamma) ÷ daily expected move. Under about 0.3σ, price sits
at the flip: the Bias's rule for a pivot day. The regime uses its own zone, 0.15% of the price (section 9).

### Daily bias (`gexsys/bias.py`, website Bias tab)

A transparent, rule-based reading of positioning. It is **not a forecast**: every factor, score and
reason is shown.

| Factor | Score |
|---|---|
| Gamma side | σ = (price − zero gamma) ÷ daily expected move. Above +0.3 is a range day, below −0.3 a trend day, otherwise a pivot day. Without a zero gamma the regime names the type of day. Sets the day **type**, not direction. |
| Magnet | Range days: +1/−1 × min(1, distance to the magnet ÷ 0.5σ). Other days: half weight. The magnet is the absolute gamma strike when it is within 1σ, else the largest +GEX strike when that is, else there is none. |
| Charm | Context only from the 21 Dec 2026 session: listed, scored 0. For index options this flow is a dealer buy almost every day: at ±1 it made nearly every read Bullish (5 of 14 graded calls right, 2026-10-21 to 11-06), and study bias v1 found it pointing up on 17 of 17 NQ and 16 of 17 ES sessions. Sessions before 21 Dec keep ±0.25 (`bias.charm_weight`), so a replay of a graded plan gives the recorded bias. |
| Walls | −0.5 within 0.25σ under the call wall; +0.5 within 0.25σ over the put wall |
| Vanna | ±0.5: hedge flow if IV eases (range day) or rises (trend day); not counted on a pivot day |
| 0DTE max pain | ±0.5 × min(1, distance ÷ 0.5σ) toward today's max pain, only within 1σ |

**Reading the score:**
- Score ≥ +0.75 is bullish, ≤ −0.75 bearish, otherwise neutral.
- Confidence is from |score|: below 1.25 low, below 2 medium, otherwise high. Pivot days are always
  low.
- In the cash session a new direction counts once it has lasted 15 minutes (`bias.lean`, the walls' SETTLE; 24 Dec 2026). The
  score is live and the page says what it points to meanwhile, with low confidence. Before this, NQ's direction (this PC's
  own calculations) changed many times a session from 18 to 24 Dec, most of them undone within minutes; with it, about
  once a session in both markets. A last calculation over 2 hours old holds nothing. The state
  is saved with each calculation (`lean`), so a restart keeps it. The plan taken before the open is the score's own
  direction, as always: no graded call changes.

**Base case and range by day type:**
- **Range day:** the magnet, within ±0.7σ capped by the walls. Without a magnet: price + (score ÷ 3, at most ±1) × 0.4σ.
- **Trend day:** ±0.8σ in the bias direction, range up to 1.2σ on that side and 0.8σ on the other. With a neutral bias the
  base case is the price, range ±1.2σ.
- **Pivot day:** zero gamma, range ±0.9σ.
- **Override:** the base case always moves in the bias direction; otherwise it is price + lean ×
  min(|score|/3, 1) × 0.4σ.

**The chart:**
- An eased path from now (or the 09:30 open) to the base case. In the session the base case is kept inside the 1σ that
  today's own options price for the time left (23 Dec 2026).
- Before the open, a ±1σ·√(elapsed/session) cone of the daily expected move, either side of the last close: at the bell it is
  the Cockpit's expected range (until 24 Dec 2026 it was centred on the price). In the session, the cone starts at the price
  now and ends at ± S·IV·√T of today's own expiration (section 8, Expected move: at-the-money IV, time left), growing with
  √(elapsed/time left). A clock share of the day's expected move is not used: that move counts from the last close, not
  from now. Without a quoted chain expiring today (the OCC backup), the clock share stays.
  The graded plan is frozen before the open, so no record changes. Early closes shorten the session.

Tested in `tests/test_bias.py`; recounted with independent code by `tools/verify_bias.py` (the live Bias and every
snapshot of the last 3 days; first run 19 Dec 2026: 630 readings, 2 live, all match), the direction in force a calculation at
a time.

**Study bias v1** (`studies/bias/v1.json`, `gexpro/bias_study.py`, 19 Dec 2026). Every graded session of the OCC
estimate's record, 25 Nov to 18 Dec 2026 (17 a market), replayed from its archived 9:30 AM ET snapshot with the call
its plan was made with; every replay matched the recorded bias. Each factor's sign is graded on the session after the
open (close − open) against its own calls shuffled across sessions (10,000, seed 20261219) and an exact binomial test,
at the Sidak level over 16 tries (0.003201). Result: no edge found for any rule; 17 sessions can prove only a large
edge (15 of 17 right). Charm met the standing-tilt rule (same sign on at least 80% of sessions in both markets) and
became context. The day-type test had too few positive-gamma sessions (NQ 3, ES 1). From the open, the close was
within one expected move on 14 of 17 NQ and 13 of 17 ES sessions; the move is a whole-day figure (overnight and
session), so more than 68% is expected for the session alone, and 17 sessions cannot tell whether it is a little wide.
The base case was not closer to the close than the open was (NQ +0.26 expected moves, 95% 0.03 to 0.48; ES +0.11,
−0.12 to 0.31). An independent recount (verifier, own code) matched all 92 numbers. Limits: the archive branch
started on 11 Dec, so the snapshots before it prove their pre-open time by their own asof field only; on 27 Nov the
NQ expected move (879 points, VIX1D of the day before Thanksgiving) was about 1.5 times usual. Its sessions end on 18 Dec (`python -m gexpro.bias_study`); more sessions need a v2 that grades each factor's `lean`
(its direction before its weight), since charm counts 0 from 21 Dec. The look-ahead audit
checks it (L16).

### Considered and not added

A "volume-adjusted" 0DTE exposure (adding today's volume to stale open interest) was considered.
Practitioner sources agree that 0DTE positions are missing from OI, but no standard formula exists,
and volume cannot tell opening trades from closing ones. An invented adjustment would look precise
without being reliable, so the 0DTE levels stay OI-based and are labeled as such.

## 9. Regime

The regime is `INDETERMINATE` when either:
- \|net\| / gross < `regime_band` (5%), or
- S is within `zero_gamma_band_pct` (0.15%) of the zero-gamma estimate.

Otherwise the engine's side is `POSITIVE` or `NEGATIVE` by the sign of net.

**The five guesses** (`gexsys/regime.py`, `studies/regime_vote/v1.json`, from 24 Dec 2026). The sign of net rests on a guess:
dealers own every call (C) and are short every put (P). A side is named only when it survives four others: calls count
25% less (0.75C − P), puts count 25% less (C − 0.75P), without the options that expire today, without the ETF's options. A
guess with nothing left in it (no ETF options, or only same-day ones) has no vote.
The first two are one number, strength = 1 − min(C, P) / max(C, P): how much less the bigger side would have to count for
the sign to turn. A side needs 25% to be named and, once named, stays down to 15% (the previous reading at most 2 hours
old), although one of the first two guesses then already says the other side: with one line the label went back and forth
through the session of 21 Dec 2026. In \|net\| / gross, 25% is 14.3% and 15% is 8.1%, so these lines decide, not the 5%
above. Otherwise the regime is `INDETERMINATE` and the reason is shown. Over 63 rebuilt readings of nine sessions the old
rule named a side in 57; in 13 of those the five guesses split. The engine's own side stays beside it
(`regime_vote.engine`; `regime_standard` in the plans), so the two can be compared later. Recount:
`tools/verify_tradier.py`.

It shows the side does not hang on these guesses. It does not measure what dealers hold, and a modeled regime does not
guarantee any price behaviour.

## 10. Snapshot changes

`engine.diff` reports:
- the shift of zero gamma, the walls and max ± (in points);
- the change in net;
- whether the regime changed;
- the concentration shift: the total-variation distance between the two calculations' shares of total gamma by strike
  (calls plus puts, sign ignored; 0 = identical, 1 = disjoint). Computed, not shown on a page.

### Why a level moved (`gexsys/why.py`, 19 Dec 2026)

Each change on "What changed today" (a watched level that moved and held for two snapshots, `gexsys/session.py`;
for zero gamma and the 0DTE flip see "When a crossing has moved" below)
carries a split against the pass just before it, of the same market and source. The app keeps the previous pass's
engine rows in memory; the two passes are compared one input at a time, in this fixed order, and the parts add up to
the whole change exactly:

| Step | State | Part |
|---|---|---|
| X0 | the previous pass as it was | |
| X1 | X0 without the contracts that left the rows (at the old price and time) | contracts in or out, first half = m(X1) − m(X0) |
| X2 | X1 with the new pass's open interest, contract by contract | open interest = m(X2) − m(X1) |
| X3 | X2 at the new reference price | price = m(X3) − m(X2) |
| X4 | X3 with the new ETF conversion (strikes, open interest, grouping) | ETF conversion = m(X4) − m(X3) |
| X5 | X4 with the new pass's contracts that joined, as it has them | contracts in or out, second half = m(X5) − m(X4) |
| X6 | the new pass as it is (the remaining contracts' new IV, time to expiry, forward) | IV and time = m(X6) − m(X5) |

- **m** is the measure that picked the level, at the strike itself: net gamma (C1, C2, P1, P2, first expiry), total
  gamma (Ab1, first expiry), call or put gamma (the walls, every expiry in the basket); for zero gamma and the 0DTE
  flip, the crossing itself (the engine's grid, profile and nearest-crossing rule). A ranked level also counts
  neighbouring strikes within a band; the split is of the strike's own gamma. A strike level is split at both
  strikes: the new one and the one it left.
- Every contract is repriced with the engine's own terms (`engine.profile_term`: sticky strike, its IV, time to expiry
  and forward). X0 and X6 must give back the two passes' own numbers (strike values within 1e-9 of the gross, the
  crossing within 1e-6 of its price); otherwise the entry says "split unavailable" and why. When the first expiry
  ended between the passes, its levels are another expiry's: the entry names both days and nothing is split.
- **When a crossing has moved** (28 Dec 2026). Zero gamma and the 0DTE flip are read a little elsewhere at every pass, practically never
  at the same value twice, and until that day no move of theirs was listed. A pass lists one when it and every pass after it, up to the
  first one 5 minutes later (at least 295 seconds: passes come a little early or late), stand at least a quarter of the day's expected move (index points, as saved with that pass) from the
  crossing's place, all on the same side. Its place is its first value of the futures day, then the value of the pass that listed its last
  move. The move starts at the latest earlier pass, from the one that set the place on, that still stood nearer to the place than that and
  from which all those passes stand at least that far, on one side. The split is the sum of the passes' splits from there on (a pass that
  left the value unchanged adds nothing); when the first expiry ended on the way, that is the reason instead; otherwise, if one of those
  passes has no split, neither has the move. With two readings in a row enough, as for a strike, there would have been 69 moves in NQ and ES
  on 21 to 28 Dec, more than a third of them half undone within 15 minutes of being listed; with the 5 minutes it is 3 of 37.
- A change of a strike level is confirmed by a second pass with the same value. A level that stood at a third value for one pass on its way
  carries that value (`via`) and no split: the one saved is of its last step only.
- The Cockpit's line in few words ("ETF conversion 67%, IV and time 31%") is what put the new strike ahead of the old: per part,
  the new strike's change less the old one's, as a share of all parts that pushed that way; the two biggest, from 20% on.
- An ETF option in index terms has strike = its own × ratio and open interest = its own ÷ ratio
  (`gexsys/providers/common.py`): in X2 it takes the new pass's own open interest in the previous conversion (open
  interest × strike is the same in every conversion), so a moved ratio lands in the ETF part, never in open
  interest. A contract that joined or left the engine's rows (an expiry that ended, a new listing, open interest
  that went to zero) moves in "contracts in or out", never in price or IV and time: one that left is taken out
  before the price step (the verifier's recount of 18 Dec found the expiring 18-Dec monthlies otherwise made up most
  of the price part across the open).
- For zero gamma and the 0DTE flip the price part is near zero by construction: the crossing comes from a profile over a
  range of prices, which the reference price only re-centres.
- Tradier's open interest is fixed for the session (17 Dec 2026: no NDX contract changed between 2:47 and
  3:59 PM ET), so during the session the open-interest part is zero; the page then says "open interest unchanged".
- First run, 18 Dec 2026 replayed from the saved Tradier responses (11 pairs of passes about 10 minutes apart each):
  NDX 64 level changes, 63 split (parts adding up within 7e-15 of the whole) and one "split unavailable": a P2 at
  a QQQ strike that the full pass's rows group on another index strike; SPX 58 level changes, every one
  split (within 2e-14). The call wall moving one step and back came from the ETF conversion: QQQ options grouped onto the
  other strike as the ratio moved.
- **Ratio steps** (`gexsys/session.py` `ratio_step`, 23 Dec 2026): an ETF strike in index terms is its own strike × ratio,
  grouped at the nearest index strike, so a ratio that moves a hair can put the same contracts at the next strike. When a
  strike level moves by at most 0.1% of its price and the ETF part is at least 70% of the gamma change at both strikes, it is
  the ratio's wobble, not a move: the page leaves the step out of "What changed" and counts it by level under the list. A
  change without a split is never left out. The level itself is shown as computed.
- **Since the wall hold** (section 8, 24 Dec 2026) a wall changes when the hold lets go, often some minutes after its gamma
  moved. The split covers the last pass only, so it may not show what moved the gamma. The hold counts each strike with its
  neighbours, the split the strike alone. A step to the next strike, let go after 15 minutes, can be listed as a move
  although the ETF ratio caused it.
- Not kept across a restart: the first pass after the app starts has no split, nor does any change on the public
  site, which runs each pass on its own. Nor does a change whose level held another value, or none, in the snapshot
  just before (a one-snapshot flicker): the split would be from that value. The page counts the changes without one.
  A strike level whose strike holds no contracts in the pass's rows says "split unavailable" (a level picked by the
  first-expiry sub-compute must be at a strike those rows hold). Tested in `tests/test_why.py` and
  `tests/test_why_page.py`.

### Director (`dashboard/js/director.js`, 27 Dec 2026)

The film in the Cockpit adds no number of its own. It cuts the futures day into shots from the one-minute futures candles and
from `/api/levels-day`: what `/api/levels-at` answers every 5 minutes from 6 PM ET to the cash close, each reading with its own
futures mapping, and the day's moves as "What changed" lists them. *em* is the day's expected move.

- **Where a level stood:** its price in the newest calculation of that minute; a calculation counts once, from the time it was made. It has
  moved unless the next calculation has it back at the old price (one odd reading is never shown); a step under 0.022% is the futures ratio's.
  Until 28 Dec 2026 the next one had to agree on the new price, so a level that drifted at every reading was drawn where it had been hours before.
  The move has the minute, prices and reason of "What changed" where that lists it.
- **The heaviest line** of all expirations is one of its levels since 29 Dec 2026: each line that had the name stands where it stood in that minute, from the
  level watch's `names`, and gets a shot where no other level has its price. The closing sentence counts its visits by the level watch's rule (below).
- **A visit:** candles whose low to high holds the level as it stood in that minute. Candles up to 10 minutes apart are one visit.
- **The shots:** close at a level from the candle that reached it until 14 minutes without a touch, or 5 when price is more than
  0.13 *em* away; 7 minutes for a move of the call wall, put wall, C1, P1 or zero gamma, when it is over 0.04 *em* and the new
  price is within 0.6 *em* of price (or the old one within 0.3); else wide. A close shot lasts 4 minutes or more, unless its
  level moves away.
- **The picture:** candles of 1 or 5 minutes, as the reader chose (the small pictures: as many minutes as can be seen). It spans the last 32 minutes
  at a level and 46 at a move, with 5-minute candles four times that; between levels the whole scene, or as much of it as fits with 2.4 px for a candle.
  C3 to C7 and P3 to P7 (section 8, "Levels drawn") count in the sentence, but cut no shot and have no visits. A line is as thick as its level's
  share of the modeled gamma (section 8, "By weight").
- **Words on it:** "was ..." and the live price stand where they cover no candle and no name (`drSpot`), and no name is blurred.
- **VWAP:** the heatmap's, from the candles that have closed. "Above since 10:12 AM" counts from the first close across it that
  no close has undone.

The limits (0.13 *em*, 14 minutes and the others) were picked by eye on two days in December: they choose pictures, not levels.
`tests/test_browser.py` counts the pictures and the sentence again from the app's own answers.

### Price at the heavy lines (`gexpro/visits.py`, `gexsys/heavy.py`, 28 Dec 2026, this PC only)

The heavy lines are the ten of section 8's "Ranked tags" that rank all expirations of the next 45 days together, five a side. C1 to C7 and
P1 to P7 on the pages rank the first expiration alone, so they are often other strikes. Nothing here changes a level. *em* is the futures
day's one held expected move (section 8), in futures points.

- **What a line is made of.** The calls and puts of one strike and expiration are taken together first. *Own* is the sum of those with the line's
  sign, *against* the sum of the others; own − against is the line's value, or else nothing is said about it. Named are the three strikes and
  expirations that make most of its own side, as they are listed (an ETF's in its own strike), each with its part, and the settlement at which most
  of its own side ends. The lines are ranked once more as if the next settlement were over: that is what is left after it.
- **Two that cancel.** Where a call line and a put line stand less than a band apart and the smaller has at least half of the other's share, they
  take each other away: neither is a line for what follows. A day has one band, that of its first calculation's reference price.
- **The heaviest line** keeps its name until another one, a band or more away, has had 1.10 times its share for 10 minutes and in two calculations
  in a row. The newest calculation alone would pass the name on 30 times a day, because the first two often weigh about the same. When the
  options that made it a line have expired it loses the name at once. A line needs 2% of the modeled gamma to get it.
- **What price did there.** A *visit* begins in the first minute that comes within 0.01 *em* of a line, or jumps over it, after a whole minute
  lay 0.10 *em* or more from it; the line's price and *em* stay as they are then until it is decided. *Through*: a minute goes more than 0.05 *em* past the line.
  *Turned*: a later minute gets back by 0.25 *em*, to the side price came from. Both in one minute counts as through. *Cut*: more than 15
  minutes without a price. A line that comes to price is no visit. Lines less than a band apart are one place.
- **Which calculation counts:** the newest one, from a minute after its own time, or from when it was saved if that was later, for 40 minutes at
  most. One whose futures price is only the carry model's estimate never does. With none, no visit begins. With this PC off there is none for NQ from the evening until 9:20 AM ET.
- **Where a minute comes from:** the free one-minute candle, which comes about 10 minutes late; until then the live feed's (section 11), if it heard
  all of that minute in the levels' contract. An estimated price never decides.
- **When a contract's open interest came** (`gexsys/arrivals.py`): from OCC's public file of each evening against the one before. A rise of 100
  contracts or more counts as far as it has not been closed since; when it is six tenths of what is open now, its session is named. If that much
  was open before the first saved session (1 Dec 2026, for QQQ and SPY 7 Dec), that is said instead; else it came over several sessions. Strikes of
  the same expiration that rose by the same number, within 1%, in that session are named too: probably one spread. Whose the options are, or
  whether they are one trade, is not in these files.
- **Who sold it** (`feeds/holdings.py`, `gexpro/holders.py`, since 29 Dec 2026). Six funds publish each day which options they hold: QQQI, SPYI, QQQH and
  CSHI (NEOS), QYLD and XYLD (Global X). A line gets a fund's name when two things are so: its largest contract makes at least half of the line's own
  side, and the fund holds at least half of the open contracts and not more than all of them. Root, settlement day, strike and call or put must be the
  same. A list counts when it is at most two trading days old and no later than the next trading day's (NEOS dates its list for the day ahead). Of
  several funds the one with the most is named. *Its part of the line* = the contract's part × its contracts / the open interest. *Fits the model*: it
  sold the calls or bought the puts, which goes with the side the levels assume for dealers (who took the other side is not published); the other way
  round is said too. QYLD's prospectus has it buy the old call back on the day before it settles, and that is said beside its name. A name changes no
  level, share or sign. Recount: `tools/verify_holders.py`.

`/api/level-watch` counts all this from the day's saved calculations and minutes each time it is asked, and remembers nothing: a restart or a
second window gives the same answer. The levels with a name are counted by the same rule beside the heavy lines.

**The trial** (`gexpro/heavy_trial.py`, definition `studies/heavy_lines/v1.json`). From Wed 30 Dec 2026 on, the first visit of a day to each heavy
line is compared with the first visits to ordinary prices between the lines, by the same rule in the same minutes. At 300 visits that were
decided, NQ and ES together, one test runs once: does price turn there more often, and does a trade at the line pay after its costs? Until
then only the number of visits is told. INTRAQ gives no signal at a heavy line unless both answers are yes. A look back at 26 past days
found no difference; the definition says where its inputs were others than the trial's. A calculation counts from when it was saved, not from when
its chain was asked for; one that does not say when it was saved is not used. A day is counted once, after its close, from the archive's minutes. `tools/verify_heavy.py` counts it
again with code of its own, and `lookahead_audit.py` L20 takes away what came later and expects the same visits.

## 11. Mapping to futures

See `gexsys/mapping.py`. Methods:
- `ratio`: L·F/U. This is the only method allowed for ETFs.
- `offset`: L + (F − U). Allowed only for the same index.
- `identity`: futures options on the charted contract.
- `calendar_offset`: futures options on another contract month.

Basis mapping is refused when F and U carry times more than `max_skew_s` apart. The website's ratio is measured on minutes
both traded (below), so this can only stop a futures price entered by hand. Mapped levels round to the futures tick (0.25
for NQ/MNQ/ES/MES), from the index price to two decimals as the paste holds it: `futures_price`, and `futPx` in the pages, are the
only two places, so every page, the paste and the indicator show the same price. Until 28 Dec 2026 the Cockpit rounded from all
decimals: zero gamma or the flip stood a tick beside the header's in 59 of 5,646 readings, the strikes in none of 19,767. The levels come from index and ETF options, not from options on the futures: the site's footer calls
them proxy levels.

### The contract and its basis (`gexsys/basis.py`, roll-week fix of 20 Dec 2026)

The website's futures prices are in the contract TradingView's NQ1! / ES1! show: the expiring quarterly until the roll
date (the Thursday 8 days before the third Friday), then the next one from that day's Globex open, 6 PM ET the evening
before (`marketcal.chart_contract`). TradingView switches a continuous chart by a volume rule set per symbol, "on
average 6 business days before the expiration": the roll date. The factor F/U is the median futures / index ratio of
the last 15 minutes both traded, from Yahoo's 1-minute bars of that contract (NQH27.CME / ^NDX, ESH27.CME / ^GSPC).
The 15 minutes are always one session's: until today's has 15, the last session's median stands (since 23 Dec 2026, the
indicator too), moved to the new session (below; the indicator takes the paste's ratio when the paste is newer). The index opens on stocks that have not traded yet, so the first minutes alone were up to 26 NQ / 4 ES
points off over 20 sessions; the last close's median was at most 8 / 2 off.

From one session to the next the ratio falls by interest: a futures price holds the interest from the day a stock bought
now is paid for (T+1) to the expiry. So the median of session a, read for a later session b (from 5 PM ET, the futures'
next day), is multiplied by i = exp(-(r D - q N) / 365), D the days between the two payment days
(`marketcal.settlement_date`: the next trading day that is not Columbus Day or Veterans Day, when the banks are closed), N the
days between the two sessions, r 4%, q 0.7% NDX / 1.3% SPX (`basis.settle_carry`, since 24 Dec 2026). Most nights D is 1. It is
3 from a Thursday to its Friday, whose trades are paid for on Monday, and 4 from 23 to 24 Dec 2026. The held ratio
against the next session's own 9:45 to 10:15 AM ET median, in index points, 19 Nov to 23 Dec 2026 (the same weeks the rule was
found on, so its next sessions are the real test):

| | sessions | mean | rms |
|---|---|---|---|
| NQ, as it was | 24 | 3.6 high | 5.1 |
| NQ, moved | 24 | 0.1 high | 2.8 |
| ES, as it was | 23 | 1.2 high | 1.7 |
| ES, moved | 23 | 0.4 high | 1.2 |

Recounted by separate code from the archived bars. The smaller miss beats chance for both (D shuffled across the sessions: NQ
p 0.001, ES p 0.009). Payment days beat plain calendar days for NQ (closer on 10 of the 11 sessions where they differ); for
ES, 7 of 10, that is not proven. No 4-day gap and no bank holiday fell in these weeks: 24 Dec 2026 is the first.

When Yahoo does not answer, the bars of its last answer stand, with their own times, and the checks below decide whether
they are recent enough. (On 21 Dec 2026 one time-out put a whole ES pass on the carry model, 19 points low.)

When nothing can be measured at all (a start while Yahoo is down), the ratio of the last saved calculation stands, if it was
measured on the same contract's own bars at most 5 days before, moved by the same interest (`pipeline._kept_ratio`, 27 Dec
2026). Data health says so in amber. Only without one does the carry model stand in. Over four sessions to
24 Dec 2026 (134 readings of each market) the ratio kept from the session before missed the one measured later by 5 NQ / 1 ES
points in the median and 13 / 3 at most, the carry model by 71 / 19 in the median.

It is accepted when:
- its newest minute is no more than an hour before the last close;
- it lies in 0.98-1.05;
- the minute moves agree in sign in at least 75% of the last 120 (at least 20);
- it is within 0.4% of that contract's carry model exp((r - q)·T), with T to the contract's 9:30 AM ET expiry. The
  limit was 0.3% until 20 Dec 2026. From the roll date the next contract sat up to +0.29% from its 4% model; the
  other contract sat 0.65% or more away.

Yahoo's continuous NQ=F / ES=F is used only when it passes the same checks against the same contract's model. Its
1-minute series rolls on the live volume crossover (11:30 AM ET on 14 Dec 2026 for NQ, 5:30 AM ET for ES). Its daily
series rolls on the Monday after expiry. Neither is the chart's day. When both fail, the carry model for that contract
stands in.

The Heatmap, the Bias replay and the reaction statistics draw the levels on candles of the same contract, joined at
the roll (`heatmap.fetch_candles`). When that contract's bars fail, Yahoo's continuous series stands in, and the
candles' Data health row says so: in a roll week it can be the other contract. The Quant tab's returns
use that contract's own bars too (section 13).

The old rule kept the expiring contract until its expiry. From 14 Dec 2026 to the 18 Dec open it rejected Yahoo's
March bars and showed the website's futures levels about 279 NQ / 63 ES points below March.

Recount: `tools/verify_basis.py` (check.py step basis). Look-ahead: audit L19.

### The live futures price (`gexpro/live_price.py`, 24 Dec 2026, this PC only)

**The futures' own feed (since 28 Dec 2026).** London Strategic Edge streams a price of NQ and ES at each trade, within half a second, to this PC's
free key, whenever the futures trade (`gexsys/providers/lse_stream.py`). Where it comes, the price is the feed's last, at most 10 s old in the
session and 2 minutes outside it, and each live candle is its minute's first, highest, lowest and last:

    price(t) = P(t) x k,  k = 1 while the feed and the levels are in the same contract

P is not the exchange's own print. Its price field is always the bid, and the whole quote stands exact, a tick high or a tick low, at random and
another way every minute or two (ES in the session: 40, 26 and 25% of the closes; the same way again a minute later in 73% of the minutes, after 5
minutes in 37%, which is about chance), without a lean over a day (at most 0.05 ticks in the mean of a full day's ES closes). Nothing free is quick enough to measure that tick, so it is left in. LSE's
1-minute candles against the contract's own (Yahoo's NQH27 and ESH27), 15 Dec, 6 PM ET, to 24 Dec 2026, size at the median / 95%:

| | n | high | low | close |
|---|---|---|---|---|
| NQ, in the session | 2,551 | 0.25 / 0.50 points | 0.25 / 0.50 | 0.25 / 1.25 |
| NQ, outside it | 6,237 | 0.25 / 1.00 points | 0.25 / 0.75 | 0.25 / 1.50 |
| ES, in the session | 2,551 | 0.25 / 0.25 points | 0.25 / 0.25 | 0.25 / 0.50 |
| ES, outside it | 6,238 | 0.25 / 0.25 points | 0.25 / 0.25 | 0.25 / 0.25 |

The feed carries about 70% of the volume in the session and 40 to 47% outside it, so a wick can be missing until the official candle takes the
minute's place about 10 minutes later.

*Contract.* The levels change contract at the evening open before the roll date (Wednesday 9 Dec 2026, 6 PM ET), the feed on the Monday evening
of the expiry week (14 Dec; the same in all four rolls of 2026), so for three sessions a quarter it is the old contract's, about 1% lower. Nothing is
taken from a calendar here, it is measured each minute:

    k = median of F(s) / P(s) over the minutes s of the last 2 hours, since this evening's open, that both have (at least 3)

F the free 1-minute closes of the levels' contract. Within 0.03% of 1 it is the same contract and k = 1; else the price and candles are P x k and
marked an estimate. A contract changes only at an evening's open, so nothing from before it counts. Until 3 minutes have come (about 13 minutes)
k is 1 outside a roll week, and in one there is no price from the feed, unless both were in the same contract before the open. 9 Dec, 9 PM, to
14 Dec 2026, the closes converted this way, median / 95%: ES 0.25 / 0.85 points in the session, 0.30 / 1.16 outside it; NQ 1.8 / 10.3 and 2.1 / 12.6, most of
it the new contract's own thin trading (on 10 Dec one lot in twenty), whose last trade was old.

Every price anywhere follows the levels' contract: the candles bar by bar (`heatmap.fetch_candles`), and since 28 Dec 2026 the running tape and the
Screener too, with that contract's own previous close (`feeds/quotes.py`; Yahoo's NQ=F and ES=F changed on 14 Dec at 11:30 and 5:30 AM ET).

*Candle sizes and the time left (28 Dec 2026).* The Cockpit's chart draws 1, 2, 3, 5 or 15 minutes, made on the page from the same 1-minute candles
(`hmGroup`, `estBars`): on the clock's marks, the first open, highest high, lowest low and last close; the live minutes go on in the candle still open.
Beside Yahoo's own 5- and 15-minute candles of 22 to 28 Dec 2026, for NQ and ES alike 693 of 695 and 230 of 232 are the same; the others lack the last
trades in the 1-minute data (24 Dec's early close; 27 Dec, 11:40 PM ET). VWAP is the minutes' own as it stood at each candle's end: one line at every
size. The time left runs to the candle's end by the feed's clock, which is this PC's less its lead: the smallest age a live price came in with (3 s at
most to begin with), allowed to rise by 20 ms an answer.

*Names at the chart's edge (28 Dec 2026).* The chart library moves labels that would touch away from the middle of the axis, so with a few levels around
it the live price's stood up to 24 px off its own line. Ours (`tagLayout`) keep it at its height; the others share the room above and below it, each as
near to its own price as the rest allow (least sum of squares), with a short line back to it. Where there is no room for all, the thin ones go first.
The time left stands under the live price, as on TradingView. On the Cockpit's chart the levels are the By weight column beside the newest candle instead
(`WeightRows`, `wtPlaces`): each at its own height as far as the others leave room, none over another. Of more than four outside the picture on one
side the three heaviest keep their rows and one line names the others.

**Without the feed**, the estimate below stands in, drawn faded and named "live estimate"; it is kept beside the feed in the record. Free futures
prices are about 10 minutes old; QQQ and SPY trade live on this PC:

    price(t) = E(t) x median of F(s) / E(s) over the 10 newest futures minutes s there are, none older than 40 minutes

E is the middle of the bid and ask that the newest QQQ (NQ) or SPY (ES) trade met (none when that market is wider than 0.1%), F
the futures' free 1-minute closes at their minute's end; when those have stopped, the last trade Yahoo still names in each
answer (24 Dec 2026: every futures bar ended at 11:58 PM ET, that trade went on, 10 minutes old). At least 3 such minutes
are needed. Until there are, a calculation's own price is moved:

    price(t) = F0 x E(t) / E(t0)

F0 is the calculation's reference price through the levels' mapping (the options' parity forward, section 4a), t0 its time, E the
middle of the bid and ask that the newest QQQ (NQ) or SPY (ES) trade met, from Tradier's stream. Only in the cash session, with
a calculation at most 10 minutes old, an ETF trade at most 10 s old, and one at most 10 s before t0 (an ETF trade counts from
when it came to this PC, whose clock stamps the calculations too: it ran up to 3 s ahead of the exchange's in Dec 2026); otherwise the newest of the
calculation's own price, the quote and the candle is shown, with its source and time. It is an estimate and says so.

Measured before it was built, on 18, 21, 22 and 23 Dec 2026, against the futures' own 1-minute closes read between minutes, at
20, 40, 60 and 80 s after a calculation (the ETF's price then came from the saved quotes, read between passes):

| | n | F0 left standing, median / 95% | moved by the ETF |
|---|---|---|---|
| NQ | 2,554 | 4.1 / 17.7 points | 2.9 / 10.6 |
| ES | 2,485 | 0.7 / 3.3 points | 0.5 / 2.0 |

The miss of the moved price did not grow with the calculation's age: at 0, 60, 180, 300 and 600 s its median stayed at 2.7 to
3.1 (NQ) and 0.5 (ES); left standing, F0 missed by 14.3 and 2.7 after 10 minutes. The middle of the last 3 to 15 calculations
was no closer. Yahoo's 10-minute-old candle missed NQ by 15 to 29 points at the median. Tradier's own NDX quote is not used anywhere for this:
it was up to 200 NQ points away. Each session's own miss is on Data health. Recount: `tools/verify_live_price.py` (check.py step
liveprice).

The two ways compared on the same moments of those four sessions, the futures' closes taken 11 minutes old:

| | n | the calculation's price moved, median / 95% | E x median F / E |
|---|---|---|---|
| NQ | 2,313 | 2.8 / 9.8 points | 2.4 / 8.9 |
| ES | 2,257 | 0.50 / 1.86 points | 0.41 / 1.76 |

The second leaned to neither side (a day's mean miss -0.6 to +0.4 NQ points; the first -5.0 to +2.5). Medians of 3, 5 and 15 minutes did
no better than 10 at the 95% end by more than 0.02 points. Both are recorded every minute, and both are recounted.

F(s) and E(s) are paired by the exchange's clock, each ETF trade by its own time: this PC's clock ran 2.7 s ahead that day.

Outside the cash session, while the futures trade, the ETF's last trade may be 2 minutes old (the trades the scale is taken from: 60 s) and only
this way is used: NDX options do not trade then. Until 27 Dec 2026 that was so from 4 AM ET to the open alone. QQQ and SPY trade all night on
weekdays and from 8 PM ET on a Sunday; where they do not, there is no live price. Measured on 24 Dec 2026, 4:11 to 7:59 AM ET, against the
futures' last trades as Yahoo gave them 10 minutes later (one morning so far):

| | n | the 10-minute-old price, median / 95% | E x median F / E |
|---|---|---|---|
| NQ | 622 | 9.0 / 24.3 points | 0.8 / 2.9 |
| ES | 626 | 1.3 / 3.3 points | 0.2 / 0.6 |

The other hours were measured before they were added, on 20 to 23 and 27 Dec 2026, E from its 1-minute bars and F from Yahoo's, taken 11 minutes old.
To be used, the miss had to be at most 3.0 NQ and 0.6 ES points at the median and 10.0 and 2.0 at 95%, and smaller than the 10-minute-old price's:

| ET | | n | the 10-minute-old price, median / 95% | E x median F / E |
|---|---|---|---|---|
| 4 to 5 PM | NQ | 177 | 7.8 / 59.2 points | 1.2 / 3.6 |
| | ES | 177 | 1.5 / 6.8 points | 0.2 / 0.8 |
| 6 to 8 PM | NQ | 317 | 15.0 / 44.0 points | 2.0 / 6.2 |
| | ES | 314 | 2.0 / 6.8 points | 0.3 / 1.2 |
| 8 PM to 4 AM | NQ | 1,802 | 15.5 / 48.8 points | 2.0 / 8.8 |
| | ES | 1,710 | 1.8 / 6.5 points | 0.5 / 1.9 |

The worst minute was 24.4 NQ and 4.5 ES points off. Against another vendor's CME minute bars (TradingView, NQ1! and ES1!, 27 Dec 2026, 9:56 to 11:10 PM
ET), E from the trades themselves: NQ 0.8 / 3.3 points (n = 74), ES 0.2 / 0.6 (66); an estimated candle's high and low fell short of the
real ones by 0.8 and 0.9 NQ points at the median.

By the second outside the session (28 Dec 2026): E's trades come every 4 to 7 seconds there, at times 25, while its bid and ask move nearly every
second. So while a page shows the price, both ETFs' bid and ask are read once a second (`/markets/quotes`, `TradeStream.look`), and their middle
counts like a trade's, at Tradier's own time for the quote: never with a call the levels could need, never across a hole the stream has still to
fill. One evening so far, the minutes of 27 Dec 2026 that ended from 11:48 to 11:58 PM ET: both ways through the app's own code on the same
recorded prices, against the same futures minutes. Limits set before: with the quotes the miss at most 0.2 NQ and 0.05 ES points more at the median
and 0.5 and 0.1 at 95%, a candle's high and low not further off at the median, and a new NQ price in 60% of the seconds.

| | n | E from | miss, median / 95% | a candle's high and low off by, median | a new price in |
|---|---|---|---|---|---|
| NQ | 11 | its trades | 0.93 / 5.44 points | 1.06 and 0.85 | 18% of the seconds |
| | 11 | its trades and quotes | 0.45 / 1.78 points | 0.48 and 0.56 | 92% of the seconds |
| ES | 11 | its trades | 0.17 / 0.77 points | 0.42 and 0.12 | 8% of the seconds |
| | 11 | its trades and quotes | 0.09 / 0.32 points | 0.20 and 0.08 | 64% of the seconds |

How a live candle is printed (28 Dec 2026). It opens and closes at its first and last price and reaches as far as the ETF's middle went in
between, each second's highest and lowest included, times the scale. The chart, the price above it and the tape show whole ticks (0.25; the record keeps
the price as computed). The free candles stand up to the minute of Yahoo's last trade and the live ones start with the next: Yahoo repeats that trade
as a candle of its own, which drew its minute twice until then (`gexsys/heatmap.py` `split_last`). Minutes Yahoo leaves out before that (11:59 PM to
12:08 AM ET in the night to 29 Dec 2026) are the live feed's on this PC (`with_feed`): holes of up to an hour, where the feed's close beside the hole is
within 0.03% of the candle's. They have no volume, so VWAP goes by the others. The feed remembers them for 50 hours, after a restart from the start of
the futures day on show; an older night has its hole again. After a start or a sleep the minutes nobody
here heard come from Tradier's 1-minute bars, now with their highs and lows, though never more than 10 typical bars beyond the open and close: a trade
reported late, at an old price, can be one. An ETF market over 3 times as wide as usual, and over 0.02% of the price, moves the candle but draws
no wick. Those minutes' highs and lows against the futures' own, 21 to 24 Dec 2026, E's bars and F 11 minutes old:

| | n | open and close alone, as until then: median / 95% | with the bars' highs and lows |
|---|---|---|---|
| NQ, in the session | 977 | 2.8 / 11.5 points | 0.7 / 2.4 |
| ES, in the session | 977 | 0.5 / 2.0 points | 0.2 / 0.6 |
| NQ, outside it | 941 | 2.5 / 7.8 points | 1.6 / 6.2 |
| ES, outside it | 857 | 0.4 / 1.4 points | 0.4 / 1.2 |

The candles made from what the stream heard, by the app's own code on its saved lines and counted again by other code, against the futures' own (only
each second's last price was saved then; its highest and lowest are saved from 28 Dec on, so their gain is not measured yet):

| | n | close off by, median / 95% | high and low off by |
|---|---|---|---|
| NQ, 24 Dec, 9:45 AM to 1 PM ET | 194 | 0.5 / 1.6 points | 0.7 / 2.6 |
| NQ, 27 Dec, 9:20 PM to 1 AM ET | 208 | 0.8 / 3.1 points | 0.9 / 3.1 |
| ES, 24 Dec, 9:45 AM to 1 PM ET | 194 | 0.2 / 0.7 points | 0.2 / 0.8 |
| ES, 27 Dec, 9:20 PM to 1 AM ET | 206 | 0.1 / 0.6 points | 0.2 / 0.7 |

Tried by rules set before, and left out: a scale from 20 or 30 minutes or from the bars' high, low and close together (no closer); trade prices instead of
the market's middle for the wicks (closer in some hours, further off in others); wide markets left out altogether (2% of a half day's afternoon
would have gone without a price); and, for the first minutes after the 6 PM ET reopen, the scale of before the break (2.6 NQ and 0.6 ES points off
at the median, 45 and 43 minutes; at most 2.0 and 0.3 were allowed). So on a weekday the live price is back about 13 minutes after the reopen,
when three free futures minutes have come.

After a start the last two hours are read back from what this PC saved: the feed's trades (`lse/futures/`), the ETFs' trades and quotes. Tradier's
1-minute bars stand in only for minutes nothing was saved of; at night they leave trades out (28 Dec 2026, midnight to 1:08 AM ET: SPY in 46 of 68
minutes, the stream 67). Tried on that night's restart, 10 minutes: highs and lows off by 0.6 NQ and 0.2 ES points at the median, 3.9 and 1.4 from the bars alone,
which left 4 of the 10 ES minutes out. Up to two minutes in which the ETF did not trade stand at its last price; a longer hole stays a hole.

From then on the app measures itself: each futures price that arrives is set against what was said at its time, and Data health
shows the day's median and 95% miss, before the bell, in the session and in the evening apart, from 30 on.

The Cockpit's two charts and the Heatmap page draw the same: after the last free candle the feed's minutes, in full colour, or the estimate's, faded,
up to now. Each trade of the feed is sent to the page as it comes in, at most 60 times a second; without that line the page asks once a second. The running
candle glides to the last trade in about a fifth of a second and never past a price that traded; the number beside it is that trade's at once. An estimated candle's
high and low are E's, not the futures' own prints. VWAP, the regime line and the first touches use the free candles only; the traded range uses both.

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
| Price at the heavy lines (`gexpro/heavy_trial.py`, Tradier's chain on this PC) | `studies/heavy_lines/v1.json` | Does price turn more often at a heavy line than at other prices, and does a trade there pay after costs? Hypothetical. | 300 decided first visits, NQ and ES together, from 30 Dec 2026 on; it runs once |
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

## 13. Quant tab (`gexpro/quant.py`, `gexsys/quant/`, definition `studies/quant/v16.json`)

"Session move" is measured against the one expected move the Cockpit shows (`gexsys/session_move.py`), from the Tradier plan of
the same session, and counts from the last cash close saved with it (`em_anchor`), overnight included. Without that plan it uses the record's own and names it. The Vol desk and the Level odds read the Alpha Ledger's plans
(v13, 24 Dec 2026), one a session as on every other page: the live ones, and a rebuilt one only while its session is the
newest. The Edge lab's bias test keeps the OCC + LSE record it was registered on.

Local app only: its inputs include Tradier data, which never leaves this PC. Every number names its window, unit,
sample size and time; the definition file's SHA-256 is shown under the cards.

* **Implied vs realized, one window.** Implied = a frozen pre-open plan's `em` (index points, the record's own
  method, e.g. one session at VIX1D, `em_iv / sqrt(252)`): the move from the last cash close to this one's. Realized =
  `ref * sqrt(sum r^2)` of 5-minute futures log returns over that same session, the previous cash close to this one's:
  the steps over the daily halt and a weekend are in it, the step across a futures roll (a price gap between two
  contracts) is not; at least 80% of the 5-minute steps futures traded. Until v10 the realized side began at the plan's
  as-of time (mostly 7 to 9 AM ET) and left the night out, so it read too small. The bars are the levels' contract's own,
  as the newest fetch has them, never Yahoo's continuous series (it changes contract inside a session). The engine's IVs are annualized on calendar time, so
  annualized vols on a 252-session clock would differ by up to sqrt(8760 / 5796) = 1.23x, so both sides must cover the
  same hours. Since v16 (27 Dec 2026) a plan counts only when they do: the held move does, any other from 20 hours on
  (`(em / (ref em_iv))^2` years; the shortest session, close to close, has 21). Most of ES's Tradier plans to 24 Dec 2026 priced
  only about 9:20 AM ET to the close: they are left out, and the card says how many. Parkinson inside the same bars
  (not the jumps between them): `sum (ln H/L)^2 / (4 ln 2)`.
* **Dealer gamma P&L (a model).** The engine's net exposure is `G = sum s * OI * M * Gamma * S^2 * 0.01`, so
  `1/2 Gamma S^2 = 50 G` and the P&L over the window is `50 G ((realized/ref)^2 - (em/ref)^2)`. It assumes one vol for
  every strike. Checked against a Black-76 repricing of a delta-hedged book, the up and down moves averaged
  (`tests/test_quant.py`).
* **GARCH(1,1), Student-t.** Daily index log returns (Tradier `/markets/history`, the last 1,000), mean fixed at the
  sample mean, `h_0` = the sample variance, `omega` estimated (no variance targeting); maximum likelihood by
  Nelder-Mead, restarted at most 8 times until a restart gains less than 1e-9; a fit whose gradient is still above 1e-3 is
  not shown. Forecast `h_{T+1} = omega + alpha eps_T^2 + beta h_T`;
  long-run `omega / (1 - alpha - beta)`, annualized over 252 sessions.
* **VIX premium.** VIX at a close against `100 sqrt(252 mean r^2)` of the S&P 500's next 21 daily log returns, the
  last 504 completed windows (overlapping: about 24 independent). Tradier has no VXN, so NQ shows the S&P 500's.
* **Level odds.** The frozen plan's ZG, CW, PW and Ab1 as the chance of being reached before the close: first
  passage of a martingale price whose log has total standard deviation `s = em / ref` over the plan's window (times
  0.78 for a plan marked `em_def` close_v1, from 28 Dec 2026 on; older plans keep their whole move, though NQ's already
  counted from the last close: by 9:20 AM ET the night's part of the move is behind; the open-to-close move's 68.27% point
  over the close-to-close one's, 2,006 sessions of 2019-2026, is 0.787 for SPX and 0.767 for NDX; v14),
  `Phi((m - b)/s) + (S/H) Phi((-b - m)/s)` above (mirrored below), `b = ln(H/S)`, `m = -s^2/2`; in cash hours from the
  index now with `s` = the at-the-money IV of the options expiring at this close x sqrt(time left), from the newest quoted
  calculation (at most 15 minutes old), carried to now by the square root of the time left; without one, the plan's `s` by
  the square root of the share of the session left. For the nearest level above and below, the upper is reached first with
  chance `(S - L)/(U - L)`. Beside it, over graded sessions before the plan: touched (the level between the plan's price
  and the cash high/low), held (the close on the plan's side), with Wilson intervals, the model's mean chance and its
  Brier score. Checked by a seeded Monte Carlo (the discrete-step paths against the Broadie-Glasserman-shifted barrier,
  within 3 standard errors). The index is seen only in cash hours (overnight it shows up as the opening gap), so a path
  that touches a level overnight and returns is not graded as a touch. A plan from before 28 Dec 2026 still holds the
  night's move in `s` (most of ES's Tradier plans excepted): for those the model's chance runs above the record, which is
  why the two are shown side by side.
* **Levels through the day** (`gexsys/quant/day.py`, v8 "day"). Finished sessions only, from this PC's levels ledger
  (the shown source's calculation at each half-hour, `calc` only) and the public archive's index 1-minute bars.
  *Persistence*: over consecutive half-hours of the cash session (the open, every 30 minutes, the close) the move
  `|L(t + 30 min) - L(t)|` of ZG, CW, PW and Ab1 in index points; stayed = at most 25 (NQ) or 5 (ES) points, with a
  95% range and n steps, the median move, and the sessions whose level stayed within that distance of its 9:30
  value at every half-hour. *Touch odds by half-hour*: at 9:45 and each half-hour before the close, `S` = the index's
  close in the newest minute that ended by the slot (at most 300 s old), `s = 0.78 (em / ref) sqrt(share of the cash
  session left)` from that half-hour's row (the cash hours' part of its close-to-close move, spread evenly), the Level odds
  first passage from `S`; touched = the level between `S` and the index's high and low from the slot to the close.
  Pooled per slot over the four levels, a shared price counted once and a level at `S` left out: n, the touched rate
  with its 95% range, the model's mean chance and the Brier score. The same level is scored at many half-hours of a
  session, so every range is a session bootstrap (whole sessions drawn with replacement, 2,000 draws, seed 20261219,
  the 2.5th and 97.5th percentiles), and the sessions are the sample size. Rows the backfill wrote are counted as
  rebuilt, and sessions missing half-hours are named. A description, not a tested edge. Recounted by
  `tools/verify_quant.py` (day) and covered by the look-ahead audit (L17).
* **Edge lab, system signals.** One pre-registered study per row. Below the study's minimum sample: "too few (n)".
  Otherwise "edge" only when the hit rate's Wilson interval at the Sidak level `1 - 0.95^(1/N)` clears the baseline,
  where N is every try in `studies/rules/tries.json` (the bias test is registered there as `bias_direction` v1);
  else "no edge found". Rows: the plan's bias call against 50% (minimum 30); CW and PW from the level-reaction study
  with its own verdict; band width and pin as sessions collected against 40, graded once each reaches its own minimum (pin: 40
  sessions; band width: 40 graded touches in each width group).
  The ring is what is collected against what is needed: the minimum, or the 80%-power sample for the effect named (a wall: its
  touches against 20, then its own sessions; until 29 Dec 2026 both walls showed those of the level type nearest to done)
  (bias: 60% against 50% needs 323 at N = 9, 398 at today's N = 33, at the verdict's Sidak level). The chance at least one
  result is luck is `1 - 0.95^N` (an upper-bound style figure: the tries are correlated).
* **Edge lab strategies (hypothetical).** Four rules, each written in `studies/rules/<name>_v1.json` before its
  first run and registered with one try (N = 14 then; 30 since study bias v1's 16 tries, 19 Dec 2026; 33 since the heavy lines' 3, 28 Dec 2026): gamma-regime reversion (positive gamma: fade a 1-sigma stretch from
  the running average price), opening-range trend (a first 30 minutes at least half the expected move wide: follow its direction
  from 10:00 AM ET to the close, stop at its other end), variance
  premium (a call: rich implied move, range day; 50% by the model's own median) and expiry-day pin drift (the last
  hour toward the largest gamma strike). They run in the rule tester's runner on the rule tester's sessions (one trade
  a session, next-bar entries, 1 tick each way, $4 fees). A trade row's verdict needs 30 trades, a Sidak-level hit
  rate above 50% and a Deflated Sharpe above 0.95; means carry Newey-West errors; half-Kelly comes from the lower end
  of the hit-rate interval. The wall-touch rule shows its own walk-forward result. The NDX-SPX pair is an
  Engle-Granger test (one-lag ADF on the residuals, MacKinnon 2010 critical value): no pair rule while it fails.
  Look-ahead: audit L11.
* **Options (hypothetical, local only).** From the newest Tradier chain pass the app saved (no extra call): the
  nearest PM expiry (NDXP, SPXW) settling at least a day after the quotes. The forward and discount factor come from
  the levels' parity method (`gexsys/parity.fit_chain`, section 4a) over that root's expiries of the pass; each of the 11
  strikes nearest F shows its parity gap (C_mid - P_mid) - DF (F - K) against half the call's plus half the put's
  spread. The smile: our Black-76 IV from each out-of-the-money mid, Tradier's mid IV and the IV of LSE's last trade
  at or before the quotes (never a later one). One at-the-money straddle, x100: delta and gamma against the forward
  (the index quote can be stale out of hours; one more than 0.3% from F is flagged), theta over one calendar day,
  vega per vol point. The one-day Taylor P&L delta dF + gamma dF^2/2 + theta for dF = +/- F sigma sqrt(1/365) is shown
  beside a full repricing (DF held); the gap is the Taylor error. The quotes' time is the newest sized bid/ask; Tradier's
  end-of-day rows (size 0) count as the 4:15 pm option close.
* **Regime.** A 2-state Gaussian hidden Markov model (calm, stormy: ordered by variance) on 5-minute futures log
  returns. Baum-Welch in logs (log-sum-exp) on up to 20 sessions before the one shown, never that one; runs split at
  every gap, each starting from pi0; a fixed start, so no random draws. The ribbon is the filtered probability
  P(stormy_t | returns up to t), never smoothed; across a gap of k bars the filter applies A^k (across a futures
  roll with no observation). After a big print
  (more than 3 calm sd), the prior of a switch is P(calm_{t-1}) a_01, written down before the print; the posterior
  is P(calm_{t-1}, stormy_t | up to t).
* **Checks.** Unit tests for every number; a seeded GARCH parameter recovery; `tools/verify_quant.py` (the
  `quant` step of `tools/check.py`) recounts the panels from the saved files with independent code, GARCH and the regime
  model at the app's own fitted parameters. The strategies' trades have unit tests and the look-ahead audit, no recount.

Changelog: v1 (12 Dec 2026) Vol desk and Distribution. v2 (12 Dec 2026) adds Level odds; v1's definitions unchanged. v3 (12 Dec 2026) adds the Edge lab's system signals. v4 (12 Dec 2026) adds Risk. v5 (12 Dec 2026) adds Regime. v6 (12 Dec 2026) adds the Edge lab strategies. v7 (12 Dec 2026) adds Options. v8 (19 Dec 2026) adds Levels through the day. v9 (20 Dec 2026) counts the band-width row from its v2 study. v10 (23 Dec 2026) corrects the Vol desk's window and the 5-minute bars. v11 (23 Dec 2026) takes the live odds' move from today's own options, not a clock share of the plan's. v12 (23 Dec 2026) removes Risk and Distribution. v13 (24 Dec 2026) reads the Vol desk's and the Level odds' plans from the Alpha Ledger, one a session as on every other page, instead of the OCC + LSE record; no formula changed. v14 (24 Dec 2026) gives the Level odds 0.78 of a plan's move when that move counts from the last cash close, the part still ahead at the open, and Levels through the day 0.78 of each half-hour's move; plans made before keep their own number.

## 14. The News backdrop (`feeds/macro.py`, 21 Dec 2026)

Context beside the levels. Nothing here changes a level, the bias or a grade. Each value carries its own time or date, a
failed read keeps the last good copy with its time, and each source has a Data health row.

- **VIX curve** (`feeds/vixcurve.py`; Yahoo, delayed): VIX9D / VIX and VIX / VIX3M. Above 1 is "inverted", at or below 1 "normal";
  no other bands. VVIX is a level. When the four times are more than 15 minutes apart the tile says "not the same minute"
  and shows each one. 18 Dec 2026: 14.29 / 17.39 = 0.8217, 17.39 / 20.29 = 0.8571.
- **Release results** (`feeds/results.py`; Nasdaq.com's economic calendar, read on GitHub only): ForexFactory's feed has no
  actual figures. A High- or Medium-impact USD release gets one only when exactly one Nasdaq row fits: it sits in the file of
  the day after the release, at the same Eastern time, under a name in a fixed table, with the same "previous" in the same unit
  or, when no row has it (Nasdaq shows the revised figure), with a "consensus" equal to the calendar's forecast; and its actual is
  filled. Michigan sentiment, its inflation expectations and GDP have one figure each: there the name and the time are enough. Two
  rows that fit are never told apart. Otherwise the reason is shown. 34 releases, 19 Nov to 23 Dec 2026: 31 matched, by "previous"
  alone 14. Where both ways find a row it is the same one (14 of 14).
  surprise = actual - forecast, in one unit only; not scaled, because the feed has no history.
- **Auctions** (`feeds/auctions.py`; TreasuryDirect): bid-to-cover against the mean of the last 6 results of the same security type
  (Note, Bond, TIPS, FRN) and original term before that auction, with n. Bills are left out. 10 Dec 2026, 30-year: 2.57 against
  (2.36 + 2.54 + 2.61 + 2.39 + 2.44 + 2.33) / 6 = 2.445. No tail: it needs the when-issued yield, which is not free.
- **Fed** (`feeds/fed.py`; federalreserve.gov): the blackout runs from the second Saturday before a meeting's first day through the
  day after its last. Speakers come from ForexFactory's week and are left out when its copy is over a day old. 26-27 Jan
  2027: Sat 16 Jan through Thu 28 Jan. When the meeting page no longer reads as the calendar, its last good copy stays in
  use and only Data health says so; without a copy the tile says that the next FOMC is unavailable, and why.
- **Liquidity** (`feeds/liquidity.py`): net = Fed assets (FRED WALCL) - Treasury cash (TGA closing balance) - overnight reverse repo, in
  $ billions, each at its newest date. The week's change uses each term's value 7 days before its own date (up to 4 days older
  when that day has none); "adds" is that change by term, minus for a rise in Treasury cash or reverse repo. 18 Dec 2026: 6,749.679 - 902.930 - 0.468 = 5,846.281, change -90.909.
- **Big reports** (`feeds/macro.py` `big_reports`): names of at least 1% of the Nasdaq-100 or S&P 500 that report today or
  in the next session (on a weekend or holiday: in the next two sessions), else the next one. Points per 1% = weight x
  futures price x 1%. It is what a 1% move is worth, not a forecast of the move: no free source prices one. An earnings
  calendar that ends before the later of the two sessions reads as unavailable, never as "none".

### Reach odds in the NY AM brief (`trackrecord/reach.py`, v2, 21 Dec 2026)

Beside each of the brief's three levels: the share of similar past sessions that got that far.

- One unit is a session's implied move: `price * V / 100 / sqrt(252)`, `V` the previous session's close of VXN (NQ) or
  VIX (ES).
- History: every session since January 2017 and before the brief's own (about 2,500). For each, how far the index went
  above and below its open, in that session's own unit. It does not start earlier because Yahoo's S&P 500 open is often
  the previous close, wholly to 2007 and partly until 2016.
- Of those, the half whose `V` was nearest to today's by ratio (about 1,250). In calm markets sessions travel a little
  less, in these units, than in volatile ones.
- The distance is from the price at the brief to the level, less the grade's touch tolerance (5% of the expected move),
  in index points, over today's unit. The odds are the share of those sessions that went at least that far on that side.
- The price at the brief is the futures' price at the end of the last 1-minute bar when the levels are an OCC estimate or an
  NDX chain still held at the last close; otherwise the calculation's own. Older than 90 minutes: no odds.
- Test on real 9:00 AM ET futures prices, limit of 5 points set beforehand: about 580 sessions of two years, nine distances, both
  sides, each session judged only on the ones before it. The worst of ten bands of stated odds was 4.8 points from what
  happened on NQ and 2.5 on ES. Measured from the open on about 1,750 sessions: 5.1 and 2.0. The formula used before,
  `2 * (1 - Phi(distance))`, missed by 23 and 27.
- A level within 0.15 units of the price says "at the level now" and has no odds: price can jump past it before the
  open. On NQ such levels traded on 86 to 88% of days where the count said 94 to 97%.
- Read it as typically within about 5 points. Single years were worse (2022: levels were reached more often than stated),
  as were the calmest and wildest days. Matching by volatility halves the bias between calm and wild days; its gain in
  overall accuracy is too small to be proven. The start year and the matching were chosen on these same sessions, so the
  test that counts is the live score from 22 December 2026 on.
- Version 1 used every session since 2014. Its independent recount showed that it read too high on calm days and too low
  on wild ones, and that briefs written on GitHub measured from the last close. It was never shown.
- What it leaves out: early closes (counted as whole sessions) and anything about the level itself. It says how often
  price goes that far, not that a level attracts it.
- The score compares the levels reached with the odds printed beside them. Levels and markets of one day move
  together, so the interval of the difference is clustered by session, and there is no verdict before 20 sessions.
  Grades made with the old formula (30, from 5 sessions of November and December 2026) stay in the file and are not shown.

### In the session briefs (`briefings/backdrop.py`)

Context, never graded, and left out of a brief rebuilt after the open (it would be newer than the levels it is built from).

- **0DTE share of volume** (`gexpro/tradier_tape.py` `zero_dte`; this PC only): for the last closed session D, per product (NDX with
  NDXP, QQQ, SPX with SPXW, SPY), contracts traded that expired on D / all contracts traded, in contracts. A contract's
  volume is the largest one in the chains saved from D's open to 8:15 PM ET on the evening before the next session: from then
  Cboe's overnight trades count in the next day. Only expiries the app reads count (about 45 days; the last one is named), so
  the share of the whole market is lower. A product needs a chain expiring on D and a later one, both read after D's close +
  15 minutes, or it has no figure. It is a share of trading; the Library's 0DTE figure is a share of gamma.
- **CFTC groups**: net = long - short contracts in the E-mini; "pct" is the percentage of the weeks before (up to 156,
  those with a report) that had a lower net position, "wk" the change over one week. The CFTC publishes twice a week since
  16 Dec 2026, so each week before counts once: the report nearest to the same weekday, 3 days off at most.
- **Release results** are shown only for releases out before the brief was written, and compared with the forecast only when the
  matched row's forecast is still the calendar's.
