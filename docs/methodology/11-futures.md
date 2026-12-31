# Methodology: Index prices turned into futures prices

Part of [METHODOLOGY.md](../METHODOLOGY.md), which has every heading.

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
they are recent enough. (On 21 Dec 2026 one time-out put a whole ES pass on the carry model, 19 points low.) When its answer has no bar
at all, it is asked once more over 7 days 22 hours (`basis.RANGES`): from 11 AM ET on 30 Dec 2026 Yahoo had futures bars only in the longer
answers, up to an hour late. Until that evening the ratio of 11:08 AM stood instead, levels up to 2.3 NQ and 1.7 ES points off.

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
