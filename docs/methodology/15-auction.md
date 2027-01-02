## 15. The session as an auction (`gexpro/auction.py`, 29 Dec 2026, this PC only)
The Cockpit's Auction view (`dashboard/js/auction.js`, `/api/auction`). Market Profile, a way of reading a day from the 1980s, takes a market for an
auction: it goes up and down until it finds the prices where most trade is done, and a day is read against the value of the day before. All of it is
counted from NQ's and ES's own trades. No option, level, grade, study or alert is in it or reads it.

- **Volume by price.** The futures' one-minute candles with the exchange's volume (Yahoo, about 10 minutes late, the contract the levels are in). A
  minute's volume is spread evenly over the ticks from its low to its high, and added up in rows of 10 NQ or 2 ES points.
- **Most traded** (point of control): the row with the most contracts, shown as its middle. Of equal ones the nearest to the middle of the day's rows,
  then the lower.
- **Value** (value area): from there the next row above or the next below is taken in, whichever holds more, both when they are equal, until 70% of the
  session's contracts are inside: the steps [Sierra Chart](https://www.sierrachart.com/index.php?page=doc%2FStudiesReference%2FTimePriceOpportunityCharts.html)
  documents. Other programs differ: [TradingView](https://www.tradingview.com/support/solutions/43000502040-volume-profile-indicators-basic-concepts/) stops
  before the row that would pass 70%. Its edges go no further than price did. Only the cash session counts, by the exchange's calendar.
- **Two centers.** Another row at least 4 rows away with 90% or more of the most traded one's contracts is named as well. Which of the two leads can
  then turn on a few contracts, and value turns with it.
- **Value as it grew**: the same count every five minutes, from half an hour after the open.
- **First hour** (initial balance): its high and low, and the first minute that traded past each.
- **Where it opened**: against the value and the range of the session before.
- **Heavy trading** (absorption). There is no standard rule: [Bookmap](https://bookmap.com/knowledgebase/docs/KB-Indicators-Absorption) marks size above a
  threshold at one price, [ATAS](https://atas.net/volume-analysis/strategies-and-trading-patterns/absorption-of-demand-and-supply-in-the-footprint-chart)
  unusual volume at a candle's end with little progress. Ours: a finished minute whose low is no higher than the lows of the 10 minutes before (a high
  the other way round), with at least twice the usual size within 5 NQ or 1 ES points of it. The usual is the median of the same count at both ends of
  the up to 60 minutes before; the first 15 minutes have none. If one of the next five minutes trades more than half that distance past it, price
  **went through**, else it **held**.
  Counted on the live feed's trades with their sizes, from the files on this PC. The feed does not say who was the aggressor, so the view does not either.
  It hears only a part of the session's contracts: the share is shown, and under half of them there are no bubbles.

**What is known about it.** No peer-reviewed test of value, the point of control or the first hour on index futures was found.
- "80% of the days that come back into value cross it": public counts found
  [45% on NQ and 57% on ES](https://pitmate.io/odds/80-percent-rule) (49 of 108 and 58 of 102, by QQQ and SPY) and
  [39% on ES](https://teamlbr.blogspot.com/2008/09/mp-value-area-rule-80-rule.html) (16 of 41).
- Yesterday's most traded price is [reached about as often as another price as far away](https://pitmate.io/odds/point-of-control): near the open 81%
  against 82% on NQ (n = 163), 85% against 80% on ES (n = 177).
- The first hour's range is [left on nearly every day](https://tradingstats.net/initial-balance-breakout-statistics/), 96% on NQ and 98% on ES (2,833 and 2,686 days),
  which by itself says little.
- That absorption makes price turn: no test found. So the view says what traded and what price then did, and nothing about what comes next.

Recount: `tools/verify_auction.py` (check.py step `auction`), from the same candles and the saved trades, with code of its own.

### Who bought and who sold (`gexpro/order_flow.py`, `/api/order-flow`, 31 Dec 2026, this PC only)
Option trades near the money, up to 7 days to run, NDX and QQQ for NQ, SPX and SPY for ES, each with the bid and ask it met. Above the middle of its quote a trade was
bought, below it sold, at it nobody can say. Up = calls bought + puts sold, down = calls sold + puts bought, in contracts a minute; lean = (up - down) / (up + down).
It is not the futures' own delta: their feed always gives the bid as its price, and QQQ's and SPY's trades are mostly reported off the exchange, so neither shows a side.
The lean goes with price in the same minutes; nothing has shown that it says what comes next. No level, grade or alert reads it. Recount: `tools/verify_order_flow.py`.

### NQ and ES together (`dashboard/js/tandem.js`, 1 Jan 2027)
The Cockpit's Tandem view, counted in `dashboard/js/tandem-count.js`. It works on the hosted site too, from the bell on; the newest minutes, prices and volume, come from this PC's feed alone.
- **Share of the expected move**: (price - open of the session's first minute) / expected move, each market by its own. The expected move is the one held for the session
  (section 8, from the last close to this session's), of the newest calculation saved at or before 9:30, else of the first after it, so the picture's scale does not change.
  It counts from the open: a gap at the open is not in the share, while the Cockpit's Expected range counts from the last close. Where no move of the whole session was
  saved (only what the hours then left held, as the cloud's captures have it), or while the minute of 9:30 is missing, the market is unavailable.
- **CVD** (contracts bought less contracts sold since 9:30). The bars do not say who bought, so this is an estimate: a minute's whole volume counts as bought when it
  closed above its open, as sold when below. Unchanged, the close before decides, and if that is the same too, the side of the minute before. TradingView's volume delta
  has the same rule for the bars it is built from. The exchange's volume comes about ten minutes late: until then a minute takes what the feed heard, scaled to the
  exchange's count (the VWAP's estimate), and is drawn fainter. Without either it has none, which is said.
- **SMT mark**, by `studies/smt_cvd/v2.json`. One market trades above its session high after it had come back from it by 15% of its expected move; in the five minutes before
  that minute and the five after it, the other does not pass its own; and CVD at the new high, the highest of these minutes, is lower than at the high before. For lows all
  turned round. The mark is dated at the end of the fifth minute and never stands earlier, also in a replay; the other market can still follow later. While part of its
  volume is estimated it is decided again when the exchange's comes: it can go then, or come only then. Without the feed it comes about ten minutes later. A minute missing
  between the two highs, or one without volume, gives no mark. The five minutes count from the first minute above the high, not from the new high; of equal highs the first counts; in
  the session's first five minutes the other market's high of before is that of 9:30.
- **Who is stronger**: the one whose share is at least a tenth of the expected move higher. While the session runs it stays so down to .08, so that the words do not change
  with every trade at the limit. Two prices more than two minutes apart are not compared.
- **What is known about it.** It describes, it does not forecast: on the sessions counted before it was built, price turned back after a mark no more often than after
  any other minute. No level, grade, study or alert reads it.

Recount: `tools/verify_tandem.py` (check.py step `tandem`), from the written rule with code of its own, on every saved day and on what the app shows.
