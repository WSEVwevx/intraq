# Methodology: The Greeks, and the forward of each expiry

Part of [METHODOLOGY.md](../METHODOLOGY.md), which has every heading.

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
