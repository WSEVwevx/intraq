# Methodology: The News backdrop, and the briefs

Part of [METHODOLOGY.md](../METHODOLOGY.md), which has every heading.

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
