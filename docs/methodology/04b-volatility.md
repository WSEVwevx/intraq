# Methodology: The volatility of each strike

Part of [METHODOLOGY.md](../METHODOLOGY.md), which has every heading.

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
([section 8](08-levels.md#additional-levels-gexsysextraspy)) are counted from the time of the expiry's own quotes and keep the volatilities of those.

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
