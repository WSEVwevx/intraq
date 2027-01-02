# Data quality and limitations

## What the levels are

They are **model estimates** built from public open interest and an assumed dealer positioning.
They are not observed dealer hedging flows and not guaranteed support or resistance. Treat every
level as a *modeled concentration of option gamma*.

## Data categories, never substituted for one another

| Label | Meaning |
|---|---|
| RT | real-time value. On this PC only: Tradier's live option quotes and QQQ / SPY trades, and on LSE's stream each option trade and, since 28 Dec 2026, NQ's and ES's price (item 13 below). No free source gives real-time open interest |
| DL / DELAYED | exchange-delayed quote |
| EOD | end-of-day value. **Open interest is always EOD**: trading during the day does not change it. A close's open interest reaches the levels at about 6:30 AM ET the next trading day on Tradier's chain, between about 9:30 and 11:00 PM ET that evening on the OCC estimate. Until then they rest on the close before it. |
| PROV | Greek/IV computed by the vendor (LSE, this PC only; cross-checked against our own IV solve) |
| CALC | Greek/IV computed by this system from IV or from quote mids |
| SYN / SYNTHETIC | generated test data; never market data |
| STALE | older than the configured limit |
| NA / n/a | missing; shown as missing, never filled in |

## Main sources of error

1. **Positioning sign.** This is the largest effect. Run `sensitivity` to see how much the levels move. The regime names
   a side only when five guesses about that sign agree (METHODOLOGY section 9). All five could still be wrong together:
   nobody publishes what dealers hold.
2. **Stale OI.** 0DTE positions opened today are invisible until tomorrow's OI, and 0DTE volume
   often dwarfs OI. The live smile gives today's expiry a vol, but its positions are still yesterday's OI.
3. **Volatility.** On Tradier's chain each strike's volatility is solved from the middle of its own quote; the true one lies
   anywhere between bid and ask (the level bands show how much that moves a level). Far strikes without a usable quote follow
   the line through their neighbours, and while the options do not trade the last quotes stand. The OCC estimate has one
   volatility per expiry at the money and no quotes at all.
4. **Sticky-strike profile.** Zero gamma assumes IV per strike stays fixed as price moves, and
   ignores time decay across the grid. The "?" of the line under the Levels page's key levels says where it would be if
   volatility moved with price, on this PC (METHODOLOGY section 7).
5. **American exercise (SPY/QQQ).** The European formula is an approximation, for their gamma and for the forward read from
   their calls and puts. A test bounds the error near ATM.
6. **Proxy mapping.** Index and ETF options are not ES/NQ futures options. Basis drifts with rates
   and dividends, and ETF ratios drift with distributions and fees. Settlement, exercise style,
   trading hours and IV surfaces all differ.
7. **Reference price outside RTH.** Cash indices don't trade overnight. The levels are then priced at the index price the
   futures imply, from the close's options (SPX options trade at night and keep their own price). NDX options say nothing new
   until 9:30 AM ET: through the night NQ's nearest expiries go with the volatility of the evening, which gets too low as the
   hours pass, and from 7:30 AM ET with that of QQQ's morning quotes. Pine holds the last factor until a newer paste brings its own.
8. **TradingView is a snapshot.** Pine levels change only when you paste a new payload.
9. **Calendar.** NYSE holiday rules are coded from 2022 on. Unscheduled closures have to be added
   to `EXTRA_CLOSURES`. CME's abbreviated holiday sessions are modeled as Globex trading until 13:00 ET on
   every NYSE holiday except New Year's Day, Good Friday, Christmas and those special closures (closed all day, with no
   session the evening before); CME occasionally changes a holiday's hours, which is not picked up automatically.
10. **Rollover.** The website's futures prices are in the contract NQ1! / ES1! show: the next quarterly from the
    roll date (the Thursday 8 days before the third Friday). TradingView sets each continuous symbol's switch from
    its volume history and does not publish the day. If your chart switches on another day, the website's futures
    prices are a roll apart for those days (about 1%, 270 NQ points). The indicator still maps correctly, because it
    uses your chart. On the roll date the next contract can trade too thinly on Yahoo to pass the basis checks
    (10 Dec 2026, 4:00 PM ET); its carry model then stands in, about 70 NQ points low three months out.
    Futures-options payloads must name the same contract month as the chart, or use `calendar_offset`.
    Calculations saved from 11 to 18 Dec 2026 hold the December contract's prices, some under March's name. Nothing saved was changed: the
    Cockpit's replay shows those days in index prices, or leaves readings out, and says so; the Heatmap's columns of 11 to 14 Dec still
    carry December's prices.
11. **SPY/QQQ in index terms.** ETF options are converted with the live index/ETF price ratio. Dollar
    gamma is exact (exact converted strikes are used for all math), and each expiry keeps its own volatilities and
    forward. Levels group each ETF strike with the nearest listed index strike. On the morning SPY or QQQ first trades without
    its quarterly dividend, their strikes are converted with the evening's price until 9:30 AM ET and sit that dividend (about 0.3%
    for SPY, 0.15% for QQQ) off; next on 19 and 22 March 2027.
12. **Levels move late, by rule.** In the cash session a name from C1 to Ab3 stays until another strike is over 15% stronger on an average of
    the last minutes, a wall until another has had over 5% more gamma for 5 minutes (METHODOLOGY section 8). Until then it can be a little weaker
    than another one, for as long as that lasts. The share shown with a name is that average too: after a jump it is most of the way there in ten
    minutes. A wall can stand on the wrong side of price for about 15 minutes, longer when calculations are missing; the page says so. A paste
    made in those minutes keeps that wall until you copy the next one, and the indicator does not say so. Outside the session, and in the Live
    table's ranks of all expirations, two strikes nearly as heavy can still swap names.
13. **The futures price shown.** Free futures prices are about 10 minutes old. On this PC the price and the newest candles come from a
    live feed of NQ and ES that stands a tick high or low at random and leaves out some of the trades: nearly all of its one-minute highs and lows
    were within a few ticks of the exchange's for NQ and closer still for ES, until the official candle takes their place (METHODOLOGY section 11). When the feed is
    away they are an estimate from QQQ and SPY, a few NQ points off, faded, and named so. For three sessions a quarter, from the evening
    before the roll date, the feed still has the old contract: its price is converted and counts as an estimate, and on those two evenings
    there is none for about 13 minutes.
14. **Set rates.** Interest of 4% and dividend yields of 0.7% (NDX), 0.6% (QQQ) and 1.3% (SPX, SPY) are fixed numbers. The OCC
    estimate prices everything with them. Quoted options need them only where the quotes give no forward, to discount an ETF's
    options and for the interest between two sessions; the futures ratio only when it cannot be measured.

## What is left out

- Options listed at CME, on its NQ and ES futures and on the S&P 500 itself: positions held there are unseen. The largest
  known one, the JPMorgan Hedged Equity collar (23,300 contracts a leg on 30 Sep 2026), moved there in March 2026.
- Every index and ETF option but NDX, NDXP, SPX, SPXW, QQQ and SPY: no XSP, XND, VIX or FLEX options, no other or
  leveraged ETFs, no single stocks.
- Expirations more than 45 days away (`max_dte`).
- The futures' own order book. The bars beside the price and the rings of the level bubbles are orders in QQQ and SPY on Nasdaq and NYSE Arca: other
  exchanges and hidden orders are missing, any order can be gone before price is there, and no test here says that price turns where many wait.
- Who traded. A level bubble counts both sides of each trade and cannot tell buying from selling. Its contracts are those the live feed heard, a part of
  the exchange's. It says what happened at a level; nothing has shown that it forecasts. What it knows of the orders is lost when the app closes.
- How options were combined. Calls get one sign and puts the other at every strike, expiry and product, so spreads,
  collars and overwriting are not told apart.
- A zero gamma more than 5% from the price: it shows as none.

## Track record and backtest

- **Kept forever.** Every session is its own file plus a row in `history.csv`, in
  `%LOCALAPPDATA%\gexsys\trackrecord` and in the public `track-record` branch on GitHub. Neither is ever
  pruned. Of the calculation snapshots only the OCC + VIX estimate's are deleted, after 12 days; Tradier's and the OCC +
  LSE estimate's are kept for good. The local app copies in, every hour, any session the public record has that it is
  missing, so days the PC was off are filled from GitHub. The Tradier record is not public: this PC and the private repo
  hold it.
- **GitHub pauses scheduled workflows after 60 days without repository activity.** The workflow's own
  track-record commits may not count; push any change (or press "Run workflow") at least every couple
  of months so the public record keeps growing.

- **Short history.** Free historical open interest does not exist, so gamma levels can only be graded from
  the first saved session on (2026-10-21), one stretch of market. Each chain's own record needs about 20 sessions before
  its numbers mean much.
- **Only the 9:30 plan is graded.** Levels as they change during the day are counted in the half-hour studies only.
- **Rebuilt plans.** Sessions before the track record existed were frozen later from saved snapshots. They
  use only data timestamped before the open, and the page marks them "rebuilt".
- **Three early plans have another band.** The plan for 2026-10-23 was made at 11:08 PM ET the evening before and counts
  only the 17 hours left, so its band is about 16% narrower than a close-to-close band. Those for 10-21 and 10-22 use
  IV / √252 (one of 252 sessions a year). They stay as they were shown.
- **Index, not futures.** Plans are graded on SPX and NDX, so futures-only moves outside cash hours are not counted.
- **Price sources.** SPX and NDX daily bars, and the VIX / VXN closes, come from Yahoo (unofficial). Sessions to 19 Nov 2026
  were graded on Cboe's 1-minute bars; where those missed the closing print, the page grades on the official close and keeps
  the first one beside it. A bar that cannot be true (no number, over 25% away from the plan's price, a close outside high and low)
  is not graded: the session waits for a right one, and Data health says why.
- **The backtest is a proxy.** It uses the 30-day VIX / VXN, not INTRAQ's own same-day IV, and only tests
  the expected-move band. Hypothetical results: no orders, costs or slippage.
- **Heavy lines: no edge found.** A look back at 26 days found that price turned at the strikes with the most modeled gamma about as often as
  at other prices. The trial from 4 Jan 2027 on needs 300 visits, about two months. If 23 in 100 turn there instead of 15 it would most
  likely show; a trade at the line pays only from about 25 in 100, and that would show only from about 33. With this PC off NQ has no heavy line from the evening until 9:20 AM ET.
  Whose options make a line is public only where one of six funds says so in its own list: for one or two NQ lines at a time, seldom for ES. Such a list is a
  day old, and that a large holder would make price turn at a line is not shown.
- **Level reactions need months.** The study measures only the first touch of each level per session, so a level
  type gathers about one touch every few sessions; most types need 30+ sessions for 15 touches. The free 1-minute
  source keeps about 30 days, so a session whose bars were not saved in time is left out for good. Levels are
  converted to futures with one 9:30 ratio, so a basis change during the day shifts them by a few points. The Edge tests'
  tables and the half-hour regime test use the futures' first trade over the index's opening print, and so does everything
  read from a plan before 28 Dec 2026: on some days tens of NQ points off (METHODOLOGY 12). Bounce, break and stall are
  fixed rules, not a trading strategy: no entries, stops, costs or slippage. In the Edge tests a minute that both closes
  beyond a level and trades back from it counts as a break: the order inside a minute is unknown.

## Behaviour on bad data

| Condition | Behaviour |
|---|---|
| Missing spot | calculation UNAVAILABLE, no levels |
| No OI or no Greeks anywhere | UNAVAILABLE |
| More than half the exposure over 10% from the price | UNAVAILABLE, no levels |
| Some Greeks missing | those contracts are excluded, with a count in the warnings |
| IV coverage < 80% | no zero gamma |
| Stale spot | status DEGRADED, with a warning |
| Duplicate contracts | the most recently updated one is kept, with a count |
| Contracts without a valid strike, multiplier or expiry | dropped, with a count (an option symbol is not checked against its fields) |
| Over 2% of the contracts with invalid values | status DEGRADED, "the feed may be corrupt" |
| Crossed quotes or negative OI | the field becomes missing, with a count |
| Provider down | last good result is still served; health shows `degraded`, then `stale`; stale alert |
| Live stream down or no trades yet (this PC) | each strike's vol falls back to the previous session's smile, then the VIX-family curve; the "Vol live" chip turns amber, "Vol from HH:MM ET (stream quiet)", once the newest trade is 5 minutes old, and Data health says why |
| PC asleep or off at the open | the plan is frozen later from the private repo's 9:20 AM ET Tradier capture; it counts as live when GitHub had that capture by 11:00 AM ET. Without it the Tradier record marks the day missed and the ledger uses the OCC estimate's plan. The catch-up rebuilds only this PC's OCC estimate, from GitHub's save before the open, marked "rebuilt" |
| Refused (HTTP 401/403: a bad key, or a free source blocking automated requests) | `REFUSED` error, the same request retried every 15 min (sooner at a paste slot) |
| Wrong market in Pine | nothing drawn; the panel names the market the paste was for |
| Implausible mapping in Pine (the paste's index price, mapped, over 8% from the chart's price) | BLOCKED, nothing drawn; a single level over 8% away is left out by itself |
