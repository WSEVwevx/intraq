# Methodology: The live futures price

Part of [METHODOLOGY.md](../METHODOLOGY.md), which has every heading.

### The live futures price (`gexpro/live_price.py`, 24 Dec 2026, this PC only)

**The futures' own feed (since 28 Dec 2026).** London Strategic Edge streams a price of NQ and ES at each trade, within half a second, to this PC's
free key, whenever the futures trade (`gexsys/providers/lse_stream.py`). Where it comes, the price is the feed's last, at most 10 s old in the
session and 2 minutes outside it (by this PC's clock less the lead that the time in Tradier's newest answer proves), and each live candle is its minute's first, highest, lowest and last:

    price(t) = P(t) x k,  k = 1 while the feed and the levels are in the same contract

P is not the exchange's own print. Its price field is always the bid, and the whole quote stands exact, a tick high or a tick low, at random and
another way every minute or two (in the session ES's stands exact more often than high or low, and those two about equally often; a minute later it mostly
still stands the same way, after 5 minutes only as often as by chance), without a lean over a day. Nothing free is quick enough to measure that tick, so it is
left in. LSE's 1-minute candles were held against the contract's own (Yahoo's NQH27 and ESH27) over seven sessions and the nights before them, 15 Dec, 6 PM ET,
to 24 Dec 2026: in most minutes the high, the low and the close were each within a tick. Nearly all highs and lows were within a few ticks for NQ and closer still
for ES, NQ's a little further off at night than in the session. Closes were a little further off than those, NQ's above all.

The feed carries most of the volume in the session and less than half of it outside, so a wick can be missing until the official candle takes the
minute's place about 10 minutes later.

*Contract.* The levels change contract at the evening open before the roll date (Wednesday 9 Dec 2026, 6 PM ET), the feed on the Monday evening
of the expiry week (14 Dec; the same in all four rolls of 2026), so for three sessions a quarter it is the old contract's, about 1% lower. Nothing is
taken from a calendar here, it is measured each minute:

    k = median of F(s) / P(s) over the minutes s of the last 2 hours, since this evening's open, that both have (at least 3)

F the free 1-minute closes of the levels' contract. Within 0.03% of 1 it is the same contract and k = 1; else the price and candles are P x k and
marked an estimate. A contract changes only at an evening's open, so nothing from before it counts. Until 3 minutes have come (about 13 minutes)
k is 1 outside a roll week, and in one there is no price from the feed, unless both were in the same contract before the open. From 9 Dec, 9 PM, to
14 Dec 2026 the closes converted this way were mostly within a tick or so of the contract's own for ES and within a few points for NQ, at times several times
that: most of it the new contract's own thin trading (on 10 Dec one lot in twenty), whose last trade was old.

Every price anywhere follows the levels' contract: the candles bar by bar (`heatmap.fetch_candles`), and since 28 Dec 2026 the running tape and the
Screener too, with that contract's own previous close (`feeds/quotes.py`; Yahoo's NQ=F and ES=F changed on 14 Dec at 11:30 and 5:30 AM ET).

*Candle sizes and the time left (28 Dec 2026).* The Cockpit's chart draws 1, 2, 3, 5 or 15 minutes, made on the page from the same 1-minute candles
(`hmGroup`, `estBars`): on the clock's marks, the first open, highest high, lowest low and last close; the live minutes go on in the candle still open.
Beside Yahoo's own 5- and 15-minute candles of 22 to 28 Dec 2026, for NQ and ES alike 693 of 695 and 230 of 232 are the same; the others lack the last
trades in the 1-minute data (24 Dec's early close; 27 Dec, 11:40 PM ET). VWAP is the minutes' own as it stood at each candle's end: one line at every
size. The time left runs to the candle's end by the feed's clock, which is this PC's less its lead: the smallest age a live price came in with (3 s at
most to begin with), allowed to rise by 20 ms an answer. The app sends its own measure of it: the least age of the feed's trades in five minutes,
within the second that Tradier's answers leave open (30 Dec 2026: 5.9 s, and a page just opened had ended its candles 2 to 3 s early).

*Names at the chart's edge (28 Dec 2026).* The live price's label stands at its own height (`tagLayout`); the others share the room above and below it, each as
near to its own price as the rest allow (least sum of squares), with a short line back to it. Without room for all, the thin ones go first.
On the Cockpit's chart the levels are the By weight column beside the newest candle (`WeightRows`, `wtPlaces`): of more than four outside the picture on one side
the three heaviest keep their rows and one line names the others.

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
20, 40, 60 and 80 s after a calculation (the ETF's price then came from the saved quotes, read between passes): moved by the ETF,
the price was mostly within a few points for NQ and within one for ES, at times several times that, and clearly closer than F0 left
standing. Its miss did not grow with the calculation's age, up to 10 minutes; left standing that long, F0 missed by several times as
much. The middle of the last 3 to 15 calculations was no closer. Yahoo's 10-minute-old candle missed NQ by several times as much as
the moved price. Tradier's own NDX quote is not used anywhere for this: at times it was far away. Each session's own miss is on Data
health. Recount: `tools/verify_live_price.py` (check.py step liveprice).

The two ways were compared on the same moments of those four sessions, the futures' closes taken 11 minutes old: E x median F / E came a
little closer than the calculation's price moved, for NQ and for ES, and leaned to neither side; the calculation's price moved leaned to
one on some days. Medians of 3, 5 and 15 minutes did no better than 10 by anything that counts. Both are recorded every minute, and both
are recounted.

F(s) and E(s) are paired by the exchange's clock, each ETF trade by its own time: this PC's clock ran 2.7 s ahead on 24 Dec 2026.

Outside the cash session, while the futures trade, the ETF's last trade may be 2 minutes old (the trades the scale is taken from: 60 s) and only
E x median F / E is used: NDX options do not trade then. Until 27 Dec 2026 that was so from 4 AM ET to the open alone. QQQ and SPY trade all night on
weekdays and from 8 PM ET on a Sunday; where they do not, there is no live price. Measured on 24 Dec 2026, 4:11 to 7:59 AM ET, against the
futures' last trades as Yahoo gave them 10 minutes later (one morning so far), it was nearly always within a few points for NQ and within one for
ES, several times closer than the 10-minute-old price.

The other hours were measured before they were added, on 20 to 23 and 27 Dec 2026, E from its 1-minute bars and F from Yahoo's, taken 11 minutes old.
To be used, the miss had to be at most 3.0 NQ and 0.6 ES points at the median and 10.0 and 2.0 at 95%, and smaller than the 10-minute-old price's.
It was, for NQ and for ES, in each of the three stretches: 4 to 5 PM, 6 to 8 PM and 8 PM to 4 AM ET. The miss was smallest right after the cash close and
largest after 8 PM, and in all three several times smaller than the 10-minute-old price's. Single minutes were much further off. Against another vendor's
CME minute bars (TradingView, NQ1! and ES1!, 27 Dec 2026, 9:56 to 11:10 PM ET), E from the trades themselves, it was smaller still; an estimated NQ
candle's high and low fell a little short of the real ones.

By the second outside the session (28 Dec 2026): E's trades come only every few seconds there, at times much further apart, while its bid and ask move nearly every
second. So while a page shows the price, both ETFs' bid and ask are read once a second (`/markets/quotes`, `TradeStream.look`), and their middle
counts like a trade's, at Tradier's own time for the quote: never with a call the levels could need, never across a hole the stream has still to
fill. One evening so far, the minutes of 27 Dec 2026 that ended from 11:48 to 11:58 PM ET: both ways through the app's own code on the same
recorded prices, against the same futures minutes. Limits set before: with the quotes the miss at most 0.2 NQ and 0.05 ES points more at the median
and 0.5 and 0.1 at 95%, a candle's high and low not further off at the median, and a new NQ price in 60% of the seconds. All were met: with the
quotes the miss was smaller for NQ and for ES, a candle's high and low were closer too, and a new price came in most of the seconds, where the
trades alone brought one in few of them.

How a live candle is printed (28 Dec 2026). It opens and closes at its first and last price and reaches as far as the ETF's middle went in
between, each second's highest and lowest included, times the scale. The chart, the price above it and the tape show whole ticks (0.25; the record keeps
the price as computed). The free candles stand up to the minute of Yahoo's last trade and the live ones start with the next: Yahoo repeats that trade
as a candle of its own, which drew its minute twice until then (`gexsys/heatmap.py` `split_last`). Minutes Yahoo leaves out before that (11:59 PM to
12:08 AM ET in the night to 29 Dec 2026) are the live feed's on this PC (`gexsys/own_minutes.py` `with_feed`): holes of any length, the first and last minutes
beside the hour's break too, where the feed's close beside the hole is within 0.03% of the candle's. Where
Yahoo has stopped (no candle for over 30 minutes of trading: 30 Dec 2026, from about 10 AM CT on, not even the morning's), the feed's whole minutes go on
from its last candle (`stand_in`), if the closes of the ten before agree to 0.03%; the auction's value ends there. Against Yahoo's 5-minute
candles of that day, before it stopped, open, high, low and close were mostly within a tick, nearly all within a few points for NQ and a tick or two for ES. The feed remembers them for 50 hours, after a restart from the start of
the futures day on show; an older night's come out of its saved files (since 28 Dec 2026). A minute counts as whole only if the feed stood all through it, by this
PC's clock and by the trades' own time. After a start or a sleep the minutes nobody
here heard come from Tradier's 1-minute bars, now with their highs and lows, though never more than 10 typical bars beyond the open and close: a trade
reported late, at an old price, can be one. An ETF market over 3 times as wide as usual, and over 0.02% of the price, moves the candle but draws
no wick. In the sessions of 21 to 24 Dec 2026 (E's bars, F 11 minutes old) those minutes' highs and lows came much closer to the futures' own than
with open and close alone, as until then; outside the session only somewhat closer for NQ and about the same for ES.

The candles made from what the stream heard, by the app's own code on its saved lines and counted again by other code, were close to the futures' own in
the session of 24 Dec and on the evening of 27 Dec 2026: close, high and low mostly within a point for NQ and a tick for ES, nearly all within a few points
for NQ and one for ES. Only each second's last price was saved then; its highest and lowest are saved from 28 Dec on, so their gain is not measured yet.

Tried by rules set before, and left out: a scale from 20 or 30 minutes or from the bars' high, low and close together (no closer); trade prices instead of
the market's middle for the wicks (closer in some hours, further off in others); wide markets left out altogether (a small part of a half day's
afternoon would have gone without a price); and, for the first minutes after the 6 PM ET reopen, the scale of before the break (it missed by more than
the 2.0 NQ and 0.3 ES points at the median that were allowed). So on a weekday the live price is back about 13 minutes after the reopen,
when three free futures minutes have come.

After a start the last two hours are read back from what this PC saved: the feed's trades (`lse/futures/`), the ETFs' trades and quotes. Tradier's
1-minute bars stand in only for minutes nothing was saved of; at night they leave trades out (in the first hour of 28 Dec 2026 SPY had no bar in many
minutes in which the stream heard it trade). Tried on that night's restart, 10 minutes: highs and lows were several times closer to the futures' own than
from the bars alone, which left some of the ES minutes out. Up to two minutes in which the ETF did not trade stand at its last price; a longer hole stays a hole.

From then on the app measures itself: each futures price that arrives is set against what was said at its time, and Data health
shows the day's median and 95% miss, before the bell, in the session and in the evening apart, from 30 on.

The Cockpit's two charts and the Heatmap page draw the same: after the last free candle the feed's minutes, in full colour, or the estimate's, faded,
up to now. Each trade of the feed is sent to the page as it comes in, at most 60 times a second; without that line the page asks once a second. The running
candle glides to the last trade in about a fifth of a second and never past a price that traded; the number beside it is that trade's at once. An estimated candle's
high and low are E's, not the futures' own prints. The regime line and the first touches use the free candles only; the traded range uses both.

*VWAP up to now (30 Dec 2026).* A minute without the exchange's volume (one of the feed's, the first after the 6 PM ET reopen, those after the last free candle)
counts by an estimate:

    contracts(t) = heard(t) x sum of V(s) / sum of heard(s) over the 30 nearest minutes s that have both (at least 10)

V the exchange's volume, heard the feed's contracts. Without them the line ends with the last free candle, as it always did until then. Beside a VWAP counted
from TradingView's minutes, every 15th minute of the cash sessions of 28, 29 and 30 Dec 2026, the line made this way was mostly within a tick or two for NQ
and always within one for ES. Ending with the last free candle it was several times further off on the 28th, whose first hours from the feed were not saved,
and many times on the other two days.

*Our candles beside TradingView's (23 to 30 Dec 2026, 5,399 minutes a market).* The finished ones are Yahoo's: highs and lows are the same in 99%; opens in 70% (NQ) and 88% (ES),
closes in 81% and 91%, the others mostly a tick or two off. The live ones close on the same price in fewer than half of the minutes, but within a tick in most
for NQ and in nearly all for ES: the random tick above. Taking it out with QQQ and SPY, by a rule written before its day (30 Dec, one session), gave NQ nothing;
for ES clearly more closes were the same, but more highs were two ticks off: left out. The price on screen is for reading the market;
an order goes by the broker's quote.

### Level 2 beside the price (`gexpro/order_book.py`, 29 Dec 2026, this PC only)
The orders waiting in the market, as bars at the right edge of the live picture of four Cockpit views (`dashboard/js/order-book.js`). NQ's and ES's own book is not
free anywhere, so these are QQQ's orders for NQ and SPY's for ES, on Nasdaq (TotalView) and NYSE Arca, from moomoo's Web API with the owner's own
login. The page says whose they are and when. No level, grade or study reads them. A level's alert says how many wait there; when it rings does not hang on them.

- **An order's place.** Price p of the ETF stands at `F x p / M`: F the live futures price and M the middle of the ETF's best bid and best ask over
  both exchanges, both of the same look. F's own last trade is at most 10 seconds old in the session and 2 minutes outside it, else nothing is drawn.
  One cent of QQQ is about 0.4 NQ points.
- **How far.** Each exchange shows its 60 best prices a side. The shares at a price are added over the exchanges as far as both still show orders: down to
  the higher of their two lowest bids, up to the lower of their two highest offers. Past that only a part is known, and it is left out. With an order at
  every cent that is 60 cents each way, about 25 NQ points or 6 ES points.
- **Bars.** Whole steps of 1, 2, 5, 10, 20, 50 ... cents of the ETF's price, the smallest that is 6 pixels high. A step partly past the reach is left out;
  the one in which the market stands is split at M. The heaviest bar of each side has its shares, and the bar at the level the picture is about.
- **Not shown**: a look older than 15 seconds (up to then it stays, with its own time beside it); an exchange whose own time is more than 30 seconds before moomoo sent it (then the words name the other
  one alone; this PC's clock has no part in it, as long as it is less than two minutes ahead); prices of the two exchanges more than 5 cents over each other; no
  live futures price; exchanges that show only their best price.
- **At night** both show orders too. They are fewer and stand further apart, so 60 prices reach further than by day.
- **Read** for both markets from 30 minutes before the cash open to the cash close while the app runs, because what waited before price came cannot be
  asked for later; at other times only while a view of the Cockpit shows a live picture. The books come by themselves over moomoo's live line, and a
  look a second is taken from it. The line does not say which exchange a book is from, so it is held against an asked answer when it opens and every
  5 minutes: over the prices both reach, at least 35% must carry the same shares at the same exchange time (within 2 seconds), and three times as many as in
  the other exchange's book (at the open of 30 Dec 2026 well over half did, against few or none; orders change within milliseconds). Before that, and when it
  does not fit or a book has not come for 10 seconds, the books are asked for: at most 30 requests a minute in all, the market on screen about every
  3.4 seconds and the other every 8.4, and half as slow again after each refusal. Nothing is stored: the looks of the day are in
  memory until the app closes.

What a book does not say: hidden orders and the other exchanges are missing, and orders are pulled. Published studies find it tells about the next
second, not the next minutes. Recount: `tools/verify_order_book.py` (check.py step `orderbook`), exact, from the answer as it came.

### Level bubbles (`gexpro/level_bubbles.py`, 30 Dec 2026, this PC only)
One round bubble for each visit of price to a level: how much traded there against the usual, and what became of the orders that waited there
(`/api/level-bubbles`, drawn by `dashboard/js/level-bubbles.js` in Director, the price chart and Telescope).

- **Visits** are the level watch's ([09-changes.md](09-changes.md#price-at-the-heavy-lines-gexprovisitspy-gexsysheavypy-28-dec-2026-this-pc-only)), by its
  rule: came, turned, went through. A heavy line's visit within 3 minutes and 0.03% of a named level's is that one's.
- **Traded.** The busiest five minutes in a row within B of the level (B = 5 NQ or 1 ES points) from the visit's first minute to its last, in contracts
  the live feed heard. It may run past the end, never past the newest whole minute. The cash session's first and last minute never count.
- **The usual.** The same count at an ordinary price: for each minute of the hour before the visit, the busiest five minutes within B of the last price
  before that minute, watched as long as the visit lasted (30 minutes at most). The usual is the median of at least 15 of them, and each ends before the visit
  begins. It is multiplied by the shape of the day: the exchange's contracts a minute in the 15 minutes from this clock time on, over those in the hour
  before it, as the median of at least 3 earlier sessions. **Times the usual** = traded / (usual x shape); 2 or more counts as heavy.
- **None is given**, with the reason, when the feed was away for a minute that counts, when it heard under half of the exchange's contracts (known about
  10 minutes later), or when there are too few minutes or days to compare with.
- **Waited** = the shares on the side price came to (bids at a level under price, offers at one above it) within B of the level, set into the ETF's price by
  the middle and the futures price of that same look. Before: the last look before the futures first came within 1% of the day's expected move of the
  level, 10 seconds old at most. The looks have to reach back to before the visit's first minute without a pause of more than 10 seconds: after a
  start of the app in mid-visit the orders are unknown. After: the last look up to the decision that still shows the whole zone. A look counts by
  when moomoo sent it, because all of it still stood then.
- **Traded against them**: QQQ's or SPY's shares traded on Nasdaq and NYSE Arca in that zone between these two looks, by Tradier's trades of the running market
  (no auction, no late or average price, nothing cancelled or corrected). The same two exchanges as the orders. Each trade is held against the zone of the look before it. If Tradier's stream
  was away for any part of that time, or silent for 15 seconds, nothing is said of the orders: a trade not heard would pass for orders pulled.
- **What became of them**, from left = after / before:

| Word | Rule |
|---|---|
| refilled | left 0.7 or more, and at least as many shares traded as had waited |
| stood | left 0.7 or more, fewer traded |
| eaten | left under 0.7, and at least as many traded as are missing |
| pulled | left under 0.7, and more are missing than traded: at least that many were taken back |

  The trades count both sides, so "at least" holds. A visit with fewer than 5 looks has no orders.
- **Waiting now**, against the usual: the shares in the zone, the median of the looks of the last 15 seconds in which the futures stood within half a band
  (2.5 NQ, 0.5 ES points) of where they are now, over the larger of two medians of the last hour (a look every 10 seconds or more, 60 at
  least): the shares as far from the middle, and that side's mean strip as wide.
- **The side of a trade is not told.** Tested on 28 and 29 Dec 2026, also Nasdaq's and Arca's alone: no relation to the
  price move. So no bubble says who bought or sold.

It says what happened at a level. Nothing here has shown that a level holds more often after it. Recount: `tools/verify_level_bubbles.py`
(check.py step `bubbles`), from the saved trades and the looks the app kept.
