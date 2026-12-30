# Changelog

User-visible changes, newest first ([Keep a Changelog](https://keepachangelog.com/en/1.1.0/)). Each line names its
pull request on GitHub (WSEVwevx/intraq).

## [Unreleased]

By the day each change was merged, New York time. Repairs that nobody would notice are only in git.

### 30 Dec 2026

#### Added
- Level bubbles in Director, the price chart and Telescope: one round bubble for each time price comes to a level, off the candles and tied to the spot. Its size and number
  say how much traded there against the usual for that time of day; under twice the usual it is only a small dot on the level. It is full where price turned back, hollow where it went through, dashed while that is open. BUBBLES
  switches them off and on. It says what happened, not what comes next. On this PC only. (#487)
- Level 2 in the bubbles: a ring shows how much of what waited at the level is still there, and pointing at it says whether the orders refilled, stood, were traded away or were pulled.
  The nearest level above and below price has a ring before price is there. The orders are QQQ's (for NQ) and SPY's (for ES) on Nasdaq and NYSE Arca. (#487)
- Cockpit: the ladder shows the orders waiting at each level near price, against the usual, and a level's alert says it too. When an alert rings has not changed. (#487)
- The order bars beside the price also stand in the price chart, Telescope and Auction. (#487)
- `tools/demo.py`: a made-up order book and level bubbles, so that they show without a login. (#487)

#### Changed
- Level 2 is read for both markets from 30 minutes before the cash open to the cash close while the app runs, not only while Director shows it: what waited at a level before
  price came cannot be asked for later. Still never stored. (#487)
- Level 2 now comes by itself over moomoo's live line, a look a second at both markets, instead of being asked for all the time. While that line is shut the app asks at most
  30 times a minute, and more slowly after each refusal. (#487)
- The orders waiting now at a level are the middle of the last 15 seconds, no longer one look: a large order that stands for a second does not double the number. The empty ring
  for them stands beside the newest candle or not at all, never back among older ones. In fast minutes the live line of level 2 keeps its place instead of being asked for. (#491)

#### Fixed
- The Cockpit counts how often price crossed zero gamma from every saved calculation of the session: until now from one in five minutes, which missed those in between. (#495)
- Level 2 stays a look a second in the fastest minutes: a moment in which the two exchanges' books cross is passed over, it no longer puts the live line aside for five minutes. (#494)
- The charts no longer go empty when Yahoo stops sending futures candles, as on 30 Dec from about 10 AM CT: this PC's own live feed goes on from there, says so, and the last good candles stay.
  VWAP and the auction's value end where the volume ends. Data health names the outage; it said ok. (#492)
- When Yahoo's usual answer holds no futures candle it is asked for a longer stretch, which had them on 30 Dec: volume, VWAP, the auction and Quant go on, up to an hour behind. (#493)
- The orders beside the price vanished every few seconds behind "moomoo's limit of requests is reached": an order book may be asked for far less often than moomoo's
  documents say. A short pause now leaves the last orders on screen, with their own time, for up to 15 seconds. (#487)
- INTRAQ closes itself again when its last window is closed and no session is near. Since 29 Dec that check failed every five seconds without a window, so the app would
  have gone on in the background, over a weekend too. (#486)
- Director: level 2 works with a real moomoo login, at night too, and the words no longer say it ends at 8 PM ET. How old an exchange's orders are is told by moomoo's
  clock now: this PC's runs a little ahead, and after some days the orders would have counted as standing still. (#484)
- Saved option trades: right after the open QQQ's could be left out for up to five minutes, when INTRAQ chose its contracts while its first reading of the session was still
  coming in. It happened on 23 and 29 Dec, from about 9:31 AM ET, and those minutes cannot be had back. Now a contract stays until a newer answer replaces it. (#485)

### 29 Dec 2026

#### Added
- Cockpit: Auction, a fourth view of the chart's place (V, or type AUCTION). It reads the session as an auction, from the futures' own trades: what traded at each price, in
  the session before at the left and in this one at the right; the value area, which holds 70% of the contracts, as it grew; the most traded price, and a second one where
  two are almost equal; the first hour and when price left it. Bubbles mark heavy trading at a new low or high: full where price held for five minutes, hollow where it went
  through. One sentence says where price is against value and how the day opened. It describes what traded and forecasts nothing; its "?" says what public counts found.
  On this PC only. (#483)
- Library: a lesson on the session as an auction, and five new words in the Glossary: value area, point of control, initial balance, absorption, level 2. (#483)
- Director: level 2. Bars at the picture's right edge show the orders waiting around the price, so that a level's line runs into the orders at its price. The heaviest on
  each side has its size in shares, and so has the one at the level the picture is about. They are orders in QQQ (for NQ) and SPY (for ES) on Nasdaq and NYSE Arca, not the
  futures' own book. It is off until you connect your own free moomoo login in Settings, on this PC only; INTRAQ can only read prices with it. (#482)
- Pro strategies and the Cockpit: who sold a heavy line, where a fund says so itself. Six funds publish each day which options they hold. Where one of them holds at
  least half of a line's largest contract, the line says "sold by" with the fund's name; Pro strategies adds its part of the line as a bar and the date of its list.
  Most lines have no name, and a name does not say that price turns there. On this PC only. (#473)
- Director: the heaviest line of all expiries is a level of its own. The camera goes close when price comes to it, the sentence says how the visit ended, and the
  closing picture and the Record count its visits. (#473)
- Quant, Level odds: in the cash session each level also has the chance that the index closes past it, as today's own options price it, read from every strike's volatility.
  The chance to touch is never shown below it. A price of risk, not a forecast. It is recounted a second way, from the prices of call and put spreads. Two tests were
  written down before their first session: this chance against the one made with a single volatility, and a measured day's clock against the even one. (#478)
- Levels: one line says where zero gamma would be if calls or puts counted a quarter less; between those prices modeled gamma can be positive or negative. Its "?" adds
  volatility that moves with price and the expiries past 45 days, with the time of their quotes. On this PC only, at most every half hour; no level changes. (#478)
- Alpha Ledger, Quant, Director and Edge tests: where two pages count a wall apart, the page says why, in a sum you can add up. On this PC only. (#478)

#### Changed
- Director: in small windows the live price's words keep clear of the names of the levels. (#482)
- Director: the levels outside the picture are named with their prices at its upper and lower edge, as TradingView names those off the screen, and between levels the
  picture makes room for C1 to C3 and P1 to P3 where they are near enough. Weaker ranks that share a price are all named. (#481)
- A level's range now lies around the level. Open interest usually grows over a session, and that growth was in every draw, so NQ's zero gamma mostly lay outside its own
  range. The usual growth is taken out. The range says how far a level moves when open interest changes more or less than it usually does, and with other quotes and
  ratios; it is no forecast of tomorrow's level. No level moves. The study of narrow and wide ranges starts again on 30 Dec. (#480)
- Levels names the expiration of its at-the-money volatility, and the put / call ratios say that QQQ and SPY contracts count at index size. (#480)
- Cockpit: a bigger chart. On a 1920 x 1080 screen Director, the price chart and Telescope take a third of the screen instead of a fifth and end inside it; on a laptop
  nearly twice as much of the chart is in view, and in a narrow window it comes before the ladder. The regime card, the page bar, the ladder and the gaps are a little
  smaller, and no number or word is gone. What changed stands under the chart at its full width; its newest line, with its time, is in the regime card. The three view
  tabs beside the chart stand at its top, so all of them are in view. (#476)
- Developer dashboard, Looks: "The whole app" also lists the drawings that are for every page. (#476)
- Documents: the project map is one short line a row (a test holds it), what this PC keeps where is a table in ARCHITECTURE, and the outdated status page is gone. (#476)
- Faster start: the price shows sooner, the Alpha Ledger opens at once after a restart, also while the morning's backtest is rebuilt, and no page asks for the same data
  twice. (#477)
- Math check: vanna, charm, the charm clock and the counts of how often a level held have their own recount now, with code that shares nothing with the app's. (#477)
- One name for one count: "Held at the close, if touched" for the close, "turned price back" for the first touch within the hour. Director's "Bounced within 60 min" now says
  what it is: the price 60 minutes later. Quant's Edge lab shows each wall with its own sample and its unit, and the bias call names the plans it counts. (#478)
- The check that all pages agree counts too: touches, holds and bias on every page, recounted from the Alpha Ledger's sessions. (#478)
- Backup: takes the level bands' log and the briefings too. (#478)
- Pages stand still: opened for the first time, a page shows once its numbers are in, after 0.3 s at the latest with a loading line where one is missing, and what stands does
  not move when the rest comes. The Sandbox shows each card where it stays, the first row first. (#478)
- Data health answers sooner in the first minute after a start. (#478)
- Developers: `/change` (.claude/skills/change) is the one way from a task to the running app, in 35 lines, and CONTRIBUTING no longer repeats it. (#478)
- Developers: `python tools/where.py <word>` says where a thing lives, the labels that scripts write and the rule behind a word like "held" included. `python tools/run_tests.py
  --for` runs only the tests that cover a change, the nearest first. The browser tests are seven files, and a test that is stopped leaves no server or browser running. (#478)
- Quant shows today's plan from the open on, the one the Cockpit has. Until now its odds were those of the session before until about 10:05 AM ET, in the busiest half hour.
  The check that all pages agree reports a Quant that is a session behind. (#478)
- Documents: a table of everything this PC keeps, who writes and reads it and whether the backup has it, and a register of every rule for what price did at a level. (#478)
- Code and documents: the two largest page files, the style file and the methodology are cut into parts of a size one can work in, and a test holds the size. No pixel and no
  word of the math changed. (#478)

#### Fixed
- Director: after the reopen and the bell the picture begins with the candles before it, so candles have a normal size from the first minute. For about an hour a few
  candles had filled the whole width. Close shots stand a little further back, too. (#481)
- By weight, on TradingView and on the Cockpit: a level's bar stands at its own strike. Until now a ranked strike within 0.03% of zero gamma, the flip or a wall was
  drawn at that line's price, up to about 8 points away on NQ and 2 on ES. Names, colors and order are as before, and pointing at the line tells the price of every other
  level on it. Alerts do not change. Copy the script again to get it on TradingView. (#480)
- Live table and Heatmap: a strike halfway between two rows always counts in the upper one, so every ES row holds two strikes. Until now rows held three and one in turn.
  No level changes, and rows saved before stay as they were. (#480)
- Quant, Level odds: which of two levels comes first now ends at the close, with "neither by the close" as its own part. Until now it was the chance of a day without an
  end: late in the day it named large chances for levels that the same card gave under 1%. (#480)
- Quant, Vol desk: the running row takes off only the implied variance whose time has gone, and compares the whole day's move after the close only. (#480)
- Bias reads charm as the modeled trade to the close, like Levels, and the Cockpit's charm clock shows no hourly rate in the last 15 minutes. (#480)
- The charts on this PC: the ten minutes around midnight ET that the free candles leave out (11:59 PM to 12:08 AM) come from the live feed. The night's range, Director's
  visits and the bigger candles count them too. (#474, #475)
- Data health: a night's option quotes that make no Quant panel no longer count as a failed source. The row says why there is none. (#474, #475)
- TradingView indicator: a long name at a line no longer pushes the bars under the price scale. It is written shorter where the bar needs the room, first without what
  price did there, then in letters (`C1, CW, HV`); the hover text keeps all of it. Copy the script again to get it. (#476)
- Quant, "Who bought, who sold", on this PC: the dealer-sign test can count sessions again. It works a day's 11:00 AM ET calculation out a second time from the saved
  quotes and counts the day only when both give the same net gamma. Since the change of 27 Dec they did not: the second one gave every later expiry the price of 11:00,
  while the app keeps some of them for a few minutes, at the price of then. 28 Dec stays out of the test, by name. The second calculation now runs beside the app, so the
  live levels do not wait for it. (#477)
- TradingView paste and Director: how often a level held is counted on the candles this PC keeps, over 12 days instead of five dates, and only where level and candles are
  of the same futures contract. Director says from which day on. (#477)
- The first record (full public chains, none since 19 Nov): a day without a plan gives the real reason. 14, 23, 24 and 28 Dec said the app had no usable calculation,
  while estimates were there that this record does not grade. Saved days keep their words. (#478)
- Replay and the designs on the developer dashboard: levels of 11 to 18 Dec no longer stand in the prices of the expired December contract; they are given in index prices or
  left out, and the answer says so. No saved level or count changes. (#478)
- A long calculation that never answers is ended after 30 minutes, and a call of git after two, instead of stopping its part of the app for good. (#478)
- `git pull` in the app's folder no longer fails with "refusing to merge unrelated histories". About compares with GitHub in the first hour after the PC starts, too. (#478)
- Backup: no longer stops half way when the running app replaces a file meanwhile, and leaves no part of a backup behind when it fails. (#478)
- Director: its small window, Play and past scenes give the real reason for "No clear regime"; they always said that two readings disagree. A visit counts "as a level since the
  reopen": price may have been there before a level stood there. The headline holds still while price is at a weaker level. Levels close together
  are one line at one price, as on the ladder and on TradingView; an alert names them the same way. (#478)
- Live futures price: a clock of this PC that runs fast no longer makes fresh trades look old. The app takes its lead off by the time in Tradier's answers. (#478)
- What changed: the line under the list also says that a move can lack its reason because the calculation before came from the cloud. (#478)
- Alpha Ledger: today is no longer "no plan" in the minutes before its plan is frozen, and Data health does not turn amber for it. (#478)
- Price chart and Heatmap: the day's name, the profile's time and the axis no longer run under a level's name or half out of the picture. (#478)
- The first minute after a start: the page says that the first calculation is running and from when its levels are, not that the data source failed. (#478)
- Words and places, page by page: Bias gives the model's own reason for a day without a clear regime; the Field ladder's "?" tells this PC's rule for a level struck through;
  a picture in Director's strip carries the minute its level moved; the last chip of the Live table says OTHER, since most of its expirations lie between the days shown; the
  hedging tiles on Levels say "(model)" in their titles; the bar no longer gets a second row for a moment, and in Replay the badge leaves the time readable. (#478)
- Cockpit: after the session timeline was dragged, one click on "Back to live" or on a mark is enough; the first one was lost. The bar of a middle-sized window no longer
  covers the word REPLAY. (#478)
- Alpha Ledger: a session's move in points starts at the last cash close, as its σ does. Since 28 Dec the two could show opposite signs. The saved grades are as they were. (#478)
- Quant, Level odds: the model's average over the record says "Record: model said" and no longer reads as today's chance, and a chance under one percent is "<1%", never
  "0%". In the Sandbox the levels stand in futures prices as soon as the page has them. A day missing in the Vol desk or in Levels through the day is named, with why. (#478)
- Edge tests: a rule that has its trades no longer says it needs one more session. Data health, Patch bay: the two fund lists have their wires. Pro strategies: its cards fit
  half of the Sandbox on a laptop. (#478)
- Math check: a clock of this PC that runs fast no longer makes it call right live prices wrong; it names the minutes in which the feed stood still. (#479)
- Director: "At no level since" never names a minute that is still to come. Data health, Patch bay: the providers' names have room again. (#479)
- One number for one thing on every page: the heavy lines' prices are rounded to the futures' quarter point like every other level (a line could read a point lower on Pro strategies than in the bar on top), and Levels counts its changes as its list and the Cockpit show them. (#479)
- Pro strategies says which line holds more just now while another one still has the name. Data health: the daily index history says from when its copy is, also right after a start. (#479)

### 28 Dec 2026

#### Added
- Pro strategies, a new page on this PC (PRO in the command bar): price at the heavy lines, the strikes with the most modeled gamma of all expiries. It shows the heaviest
  one, what it is made of and when that ends, each visit of the day with how it ended, and how far the trial is. The Cockpit names the heaviest line on its ladder, chart
  and Telescope; Settings, Alerts has a switch for price reaching it, off until you turn it on. (#468)
- Director: finish lines. A close shot shows the two prices at which the visit counts as through or as turned, and rings the minute it was decided; the strip says the same.
  The button Record lists every visit since the reopen, with what the Alpha Ledger and Quant have counted of each level. (#469)
- Alpha Ledger, Edge tests: a new test, "Price at the heavy lines". It counts from Wed 30 Dec whether price turns at the strikes with the most modeled gamma of all
  expiries more often than at other prices, and whether a trade there would pay after its costs. Until it has 300 visits, about the end of February, only their number is
  shown. A look back at 26 days found no difference. (#467)
- Developer dashboard: the tab Strategies. A way to trade the levels stands there as one page with all it takes to judge it before anyone builds it, and the questions
  only the owner can answer under it. (#450)
- Cockpit, beside the regime: a small curve for "if price goes there". It shows at which prices the modeled hedging leans against moves and at which it follows them, with
  the price of now on it. Point at a price, or type IF and use the arrow keys, for its number and the levels on the way. (#464)
- Telescope, a third view beside Director and the price chart: the last minutes in one-minute candles, the hours before in five-minute ones and the day before that in
  fifteen-minute ones, on one price scale with the levels through all three. Tabs along the card's right edge, V or the command TELESCOPE open it; Pop out keeps it in a
  small window. (#465)
- TradingView indicator: the heaviest line of all expiries, with what price did there (reached, turned or through, and when). Two alerts for it, off until you switch
  them on. It needs the new script and a new paste. (#471)

#### Changed
- TradingView indicator: near the close the longest bar no longer runs under the price scale, percentages no longer touch their names or bars, and prices round as on the
  website. (#471)
- The hedging calendar and the help no longer say that JPMorgan's quarterly collar moves the levels here: since March 2026 its options are at the CME, not among the SPX
  options the levels are made of. (#467)
- Live candles: each trade is on the page as it comes in. The app sends it over a line that stays open; asked for once a second, as before, a trade was up to a second late
  and three of four were never drawn. On the Cockpit's chart, the Heatmap and in Director the running candle glides to the new price instead of jumping, never past a
  price that traded, and the numbers change with it, up to ten times a second; in Director they keep their place beside the dot. A price alert comes with the trade, also in
  a window behind another one; with two INTRAQ windows open it comes once, in the one on the screen. (#459, #460)
- A price alert names the level Director shows: from the levels of now, no longer those of the 9:30 open, and with C2, P2, Ab1 and the 0DTE flip among them. With several
  near price the nearest one speaks, and only once price stands at it, 0.02% of the price around it, where it was 5% of the day's expected move. Each price is told once
  a session, also when the level drifts or changes its name. (#462)
- The live price and the candle's time on the chart's axis: cream with near-black letters in every look, whether the candle rises or falls. (#462)
- Levels, the Live table and the price card (in the Sandbox too): the big number is the futures price of now and changes with every trade. It was the reference price, the
  one the last calculation measured the levels at, and outside the cash session that is the close's. The reference price stands under it with its time. Which side of a
  level price is on, the row "price is here", the ladder, the map's pin and the marked row of the table follow the live price as well; the levels do not move between two
  calculations. (#466)
- Director: beside the moving dot the live price's words stay where they are also when a name or a line lies on every place they could take. (#462)
- Cockpit: the price chart has the TradingView indicator's By weight view. A level is as heavy as its share of the modeled gamma, in its line, the size of its name and
  a bar with the percentage; levels closer together than 0.03% of the price are one row. The name tags, the gamma bars, the σ lines, the band stripe and the text under
  each level are gone; point at a level for its share, since when it has stood there and its band. The ladder is the same list, with the same shares. (#449)
- The time left in the candle stands under the live price, as on TradingView, on the Cockpit's chart, the Heatmap and in Director. (#449)
- Director: a line is as thick as its level's share of the modeled gamma. (#449)
- The live price and the newest candles of NQ and ES come from a live feed of the futures themselves, to the second, no longer estimated from QQQ and SPY. 95% of its
  one-minute highs and lows were within 0.75 NQ and 0.25 ES points of the exchange's (the estimate: 2.6 for NQ), closes within 1.25 and 0.5 (8,788 minutes, 15 to
  24 Dec). They are drawn in full colour; when the feed is away the estimate stands in, faded, and says so. There from the 6 PM ET reopen on, Sundays too. On this PC only,
  no level uses it. (#444)

#### Fixed
- The evening math check failed on the coming days' expected moves although they were right: it read them for the wrong session. (#467)
- After the futures' last trade of the day the charts' price tag shows that trade, as the rest of the page does. It showed the close of the last delayed candle, a minute
  or two older. (#465)
- Settings' help says how a level alert works since #462. (#465)
- When the live price ends, the pages say so at once: the last one stood on in the bar on top, the tape and mission control for up to half a minute. (#459)
- The first calculation of a session waits until 40 seconds after the bell again, whatever ran before it. With this PC on through the night it came one second after the
  bell, on option quotes from before it: on 28 Dec NQ's levels stood 175 points off for a minute, and three alerts told of moves that were none. (#459)
- Heatmap: the names beside the gamma bars stand over the price's dotted line, each on a plate of the chart's colour. With price at a level the line ran through its name.
  (#461)
- Heatmap: in the 15-minute view the colours and walls before the open of 18 Dec lay 1% under the candles (about 270 NQ and 65 ES points). Those calculations were saved
  in the December contract's prices, and the candles are March's. They stand in March's prices now. (#451)
- Director: a level just under the picture's lowest price was a line without a name along the top of the headline. What would run there is left out now. (#452)
- One price for a level everywhere: the charm clock kept the decimals and could print a wall one point lower than the header above it, and zero gamma and the 0DTE flip stood a quarter point apart between the header and the Cockpit in 1 reading of 100. Every page, the paste and the indicator round the same way now, the table of the chart by strike too, and `tools/verify_agree.py` asks for equal prices, the charm clock's as well. (#458)
- What changed: zero gamma and the 0DTE flip were never in the list, although its explanation named them: a move had to hold the very same number twice, which only strikes do.
  They are listed now once they have stood a quarter of the day's expected move or more from their last place for five minutes, with what moved them. (#456)
- Director in its own small window: lines and candles ran behind the price and the times in the corner. The picture starts under them now. (#455)
- Data health: from 6:00 to 6:31 AM ET the check of the open interest could fail on correct data, because the clearing house's file has the new counts before Tradier does. It
  waits for both now. (#454)
- Heatmap: with a longer line beside the title the last box, VWAP, fell onto a row of its own. In a window 1200 px or wider the controls stay in one row. (#453)
- Cockpit: a live price could stand over "Yahoo 1-min bar, delayed" until the next minute. The words under a price change with it. (#451)
- Director: with the price at a level, its dot stood on the first letter of that level's large name in a narrow window. The picture keeps clear what the name needs. (#450)
- Director: "was 27,000" lay across the candles, and the names of the levels a picture is not about were blurred. No text covers a candle or a name now, and none is blurred. (#449)
- Director: a level that moves a little at every calculation, as zero gamma and the 0DTE flip do, was drawn where it had stood hours before in half of a day's readings: it
  only moved when two calculations in a row agreed on the price. And a move had the time of the next five-minute step, not of its calculation. (#449)
- After a restart the last minutes were dashes with holes between them. The app now reads back the prices it had saved itself. (#444)
- On a roll date every price changes contract in the same evening as the levels. The running tape and the Screener followed Yahoo's own series, which changed on Monday 14 Dec
  at 11:30 AM ET, three sessions later: until then their NQ and ES were 1% low. (#444)
- Live candles print like a real chart's: whole ticks, each minute once, and the wicks some were missing. The minute where the free candles end was drawn twice, the
  second time as a dash, and the minutes filled in after a start had bodies only: against the futures' own their highs and lows were 2.8 NQ and 0.5 ES
  points off at the median in the session, now 0.7 and 0.2 (977 minutes, 21 to 24 Dec). (#443)
- A single quote far wider than usual no longer draws a long wick that no trade made. (#443)
- Heatmap: the gamma behind the candles goes on under the live ones, each snapshot from its own minute. It ended at the last free candle, 10 minutes ago. (#443)
- Heatmap, 5 and 15 minutes: bars that Yahoo leaves out though it has their minutes are made from these (27 Dec, 11:45 PM ET to midnight). (#443)
- After a switch between NQ and ES one minute could be missing for a second. (#443)
- Cockpit: NQ's price lost its decimals for a second at every refresh of the card. (#445)
- The explanations ("?") of the Cockpit, Director and the Heatmap still called every live candle an estimate from QQQ or SPY. (#446)
- Director: in a window 1366 px wide the line beside its title ended in "levels as of 2:30 A...". It wraps now, and never inside a time. (#446)
- The Cockpit's chart and ladder, Director and the Heatmap draw every level the TradingView indicator draws. C3 to C7 and P3 to P7 were left out, and on the chart
  any level more than 3σ from the price. They are thin lines with small names; past times have them too. (#447)
- The live price's label stands on its own line. With levels close to it the chart pushed it up to 24 px away; now the levels' names make way, each with a short line
  to its price. (#447)
- In a replay the names of the levels stay readable to the right of the time shown. (#447)
- The next level above or below, on the Cockpit, in the plan and in Levels near price, is always one that the charts draw. It could name one with next to nothing behind it. (#448)
- Heatmap and the gamma beside the Cockpit's chart: at night the backup estimate could stand between two Tradier calculations for up to 12 minutes, with walls of its own
  (14 of 597 columns in a week, both markets). It fills in only where Tradier saved nothing for 65 minutes, or 10 in the session. (#448)

#### Added
- Cockpit: candles of 1, 2, 3, 5 or 15 minutes on the price chart, 1 or 5 in Director, from the buttons in the card's head or by typing 5M in the command bar. Every size is
  made of the same 1-minute candles, the live ones too, so a change is there at once: of Yahoo's own 5- and 15-minute candles 923 of 927 were the same, for NQ and for ES (22 to
  28 Dec). VWAP is one line at every size, and a replay draws the candle still open as it stood. (#446)
- The time left in the candle, in front of the live price on the Cockpit's chart and the Heatmap, and beside the price in Director. (#446)
- Live candles, the live price and the running tape move nearly every second at night too, no longer only when QQQ or SPY trades (every 4 to 7 seconds
  then): while a page shows them, the bid and ask of the two are read once a second. The estimate was no further from the real minutes for it: 0.45 NQ
  and 0.09 ES points at the median, 0.93 and 0.17 by trades alone (11 minutes of one evening). On this PC only; no level uses it. (#441)

### 27 Dec 2026

#### Added
- Live candles. Director, the Cockpit's price chart, the Heatmap page and the Sandbox go on to this second: after the free candles, about 10 minutes old,
  come the minutes of QQQ or SPY in futures prices, a little fainter, and the last one moves as they trade. At night too: until now only from 4 AM ET to
  the close. An estimate, not the futures' own prints: over five nights half the minutes were within 2.0 NQ and 0.5 ES points, 95% within 8.8 and 1.9.
  On this PC only, and not on a Sunday before 8 PM ET, when neither trades. (#439)
- The running tape shows NQ and ES at that live price too, with the change from the same close, no longer Yahoo's of 10 minutes ago above a bar that said
  another. (#439)
- Settings, Look: Quiet, from the developer dashboard. Nothing has moved, but the frames, the grid, the running tape and the capitals are gone, one
  face serves for words and one for headings and big numbers, and small letters are a step larger. (#430)
- Settings, Look: Blueprint, from the developer dashboard. White ink on blue squared paper, by day blue ink on film; each title stands in a box at its
  card's corner. (#430)
- Settings, Look: Salmon, from the developer dashboard. A financial newspaper: pink paper, headlines in a book face, a black rule over each story
  instead of a box; in the dark theme cream on warm black. Puts are red there, and the help and the lessons say so. (#430)
- Cockpit: Director stands in the price chart's place. It films the day by itself: wide while price is between two levels, close when it reaches one, with
  that level sharp and the others blurred, and a cut when a level moves, with where it stood and what moved it. VWAP is in every picture. The day
  stays below as a row of pictures (a click, or the arrow keys), Play runs the session in 40 seconds, and Pop out keeps one picture and one sentence
  above TradingView. The button along the card's edge, or V, puts the price chart back, and this browser remembers it. (#432)
- Cockpit: Today against the sessions before, under the timeline. One sentence says whether it is a big day or a small one: how much of the move that
  options had priced the range has used, and how many of the last 20 sessions had gone further by the same minute. Today's line runs over theirs, each
  in its own priced move; a second drawing shows the range so far over the middle half of theirs, and a list has every session's. Point at one, or
  use the arrow keys, and it comes forward with its regime, its close, its high and its low. It follows the replay. On this PC only;
  `GHOSTS` in the search bar goes to it. (#435)
- TradingView indicator: By weight, its main look from now on. A level is as heavy as its share of the modeled gamma, in its line, the size of its price
  and a bar with the percentage: you see which one holds something before you read a number. Levels with next to nothing are a tick and one line of words
  at the foot, one off the screen is named in the corner, zero gamma and the 0DTE flip are dashed. Faint dots across each of the last three sessions show
  where its C1, P1, walls and flip stood at 9:30 AM ET. Minimal, Standard and Full are as they were. Copy the script again to get it, choose By weight
  under View, and take a new paste for the earlier sessions. Every setting that does nothing in the chosen view is now
  greyed out; line style, where the lines start and short names work in By weight too. (#436)
- Developer dashboard, Before and after: the TradingView indicator has its two pictures there as well, at the same moments, with what the comparison found. (#436)
- Indicator page: how to give the new view's words their room on the chart, and what to do when an update still shows the old look. (#437)
- NQ's levels at night: when Tradier's quote of the index comes back empty, as on Sunday 27 Dec from 8:23 PM ET, the last close is used, Tradier's own or Yahoo's. Until now NQ stood on the OCC estimate. (#437)
- The same in the session: while Tradier's index quote is empty, Yahoo's price is used if it is at most 2 minutes old, and the page says so. (#438)
- Data health: a second view, Patch bay (`WIRES` in the search bar). Every provider, every page and the wires between; pull a provider's plug to see which
  pages would miss something, or click a page to see all it needs. (#431)
- A start while Yahoo does not answer: the levels' futures prices use the last measured futures / index ratio of the same contract, with the interest
  since, no longer the model that sits about 70 NQ points low. Over four sessions such a kept ratio was 5 NQ and 1 ES points off (median). Data health
  says when it is in use. (#424)
- Settings, Look: a fifth look, Rose, made in the developer dashboard. Navy and lilac, blue-violet for calls, pink for puts, Trebuchet numbers, small
  letters set close together. It has a light side too, and the help and the lessons say pink there where the other looks say orange. (#422)
- Developer dashboard, Answers: every address of the app with its time, its size and the file that answers it. Pick one and its answer opens as a tree;
  sift it by any words, ask again or watch it, and every value that changed stands there, old beside new. (#422)
- Developer dashboard, Code: a file's tests, or all of them, run with a click and say how they went. Never around a session, one run at a time. (#422)
- Developer dashboard: keys for everything. `g` and a letter opens a tab, `[` and `]` the one beside it, `r` asks again, `?` shows them all. (#422)
- Developer dashboard, Now: whether the next session is covered, with this PC on and with it off, one line for each thing that does it. Decide: a few
  picks come first, each with its reason. New looks: one that has a small form opens in a small window that stays above TradingView. (#426)
- Developer dashboard, Now: all that waits for Claude (what is broken, what is due, your answers, your yes) copies as one prompt for one session, and a
  dated task stays in sight until it is ticked. New looks: point at a picture and it plays the last session in its place. (#427)
- Developer dashboard, New looks: one click draws every look and every sketch again, dark and light, and names each that no longer draws, shows a broken
  number or has lost the app's colours. (#423)

#### Changed
- The levels read each option quote more exactly (on this PC, where the quotes are). Every strike has one volatility for its call and its put, from the
  option that is out of the money, whose price is all time value; before, each had its own and the two disagreed. Far strikes quoted in pennies follow the
  line through their neighbours instead of changing with every tick, which was most of what moved zero gamma from one minute to the next. QQQ and SPY
  options are priced with the interest and the dividend their own calls and puts show for each expiry, not with fixed numbers that missed the quarterly
  dividend. At night and before the open the options go with the price they were last quoted at, not with the official close. From 7:30 AM ET NQ's
  nearest expiries follow QQQ's morning quotes: NDX options do not trade before the open, and the evening's volatility is far too low for what is left
  of the day by then. That was in NQ's morning levels, and in the move left today. The level bands draw their
  prices and their open interest the same way: a contract's open interest changes as one real contract like it did, not as its whole group. What a level
  means is the same. The estimate from public open interest, on the hosted site and as the backup here, is not touched. The recounts by separate code
  were written anew from the methodology. The band study starts again with these bands, before its first counted session. (#421)
- Which expirations count is settled once for a session, from the evening before. Until now the monthly options that settle at the open, the largest block
  of open interest, came in at the opening bell itself, on a Tuesday 45 days before they end, and the levels jumped off the plan made minutes earlier. The
  next such morning would have been 5 Jan 2027. (#421)
- Levels, More numbers: what modeled dealers trade if the price falls 1% and if it rises 1%, each over the whole move, and what time passing alone has them
  trade until the close. The two tiles before took the pace of the moment for a whole 1% and a whole day, and could name the wrong side. (#421)
- A little more room in every look but Rose: 4 px more between the cards, inside them, and in the rows of tables and ladders. The Cockpit's first screen
  still ends with its chart, and a low window keeps the closer room it had there. (#422)

#### Fixed
- The hosted copy and the public record count one session in the day's expected move again. Since 24 Dec they held the calendar days since the last close:
  for Monday 28 Dec, after the holiday weekend, ±508 NQ points where one session is ±268, and too little on ordinary nights. The levels and the Tradier
  numbers on this PC were right. (#434)
- INTRAQ's name at the top left is one word again: there was a gap before the Q. (#424)
- Quant, Vol desk: a session counts only when the plan's expected move covers all of it, from close to close. Most of ES's plans to 24 Dec had priced only
  the hours left at 9:20 AM ET and looked too small beside a whole session. They are left out, and the card's top line says how many. (definition v16, #424, #425)
- Every page was looked through on a day without a session, and what was wrong or badly put is right again. The Cockpit looks for the next level among all
  of them, C3 to C7 and P3 to P7 too: it said "none" with three in between. Its timeline names its session and no longer says 0 of what nobody counted.
  The Live table names the biggest strike, not the middle of its row. A quote from before the market shut says there is no change to show, not 0.00%. Day
  marks on the charts stand at midnight New York time. "0DTE" and "today" are gone on a day without an expiry or a session. A new level that holds less
  gamma than the old one says why it leads. Walls outside the heatmap's prices are named at its edge. Dates read "Mon Dec 28", and names, headlines and the
  chart's hover box are no longer cut off or covered. (#422)
- Developer dashboard: a look is always laid over INTRAQ's usual one. With Rose chosen in Settings it showed half of each. The search finds the app's
  addresses too, by their name, the page that shows them or the file that makes them. (#423)
- Developer dashboard: a look that is in INTRAQ stands under "Built". Rose was in Settings and still under "To build". (#423)
- News, Fed: when only the Fed's meeting page cannot be read, the kept date says so too ("last try failed"). (#423)
- Data health, Math check: the expected move is held from one close to the next, so after a change of the rules it is still the old rules' number for a
  session. It is held against its own median then, not called a mismatch. (#423)

### 26 Dec 2026

#### Added
- Developer dashboard, this PC only (`DEV` in the search bar, or Data health, About; http://127.0.0.1:8765/dev). How this copy of INTRAQ runs: one number's
  way from the quote to your screen, every answer's speed, the log's messages with what they mean, the recounts, what each data folder holds and where its
  second copy is, and a search for which file does what. Beside it, ideas and new looks on live numbers, to mark "Build it", "Not now" or "No". (#411)
- Developer dashboard: one search box over everything (press `/`). Words find the page, the idea, the file, the change or the log message, and become a
  request for Claude with the files, tests and last changes they belong to. A number, typed as it stands on a page, shows where in the app's answers it is,
  which pages show it and which file makes it. (#418)
- Developer dashboard, Decide: ideas and looks that have no answer yet, one after the other and large, with the keys 1 Build it, 2 Not now, 3 No, and
  one key to take an answer back. (#418)
- Developer dashboard, Before and after: pick any change of the pages since October and both versions run on top of each other on the same numbers, with a
  line between them to drag, or press `B`. It goes through every page of both, says which ones the change touched, rings what differs and lists it, and
  copies it for Claude with what you want back. Work that is not in INTRAQ yet can be looked at the same way. (#419)
- Developer dashboard: new looks by the page they are for, ideas that a count has ruled out with that count, and what share of all reading the longest
  files cost Claude. (#419)
- Developer dashboard, All pages: every page of INTRAQ side by side, in either market and theme, at 1920, 1366 or 900 px, as it is or in a new look. One
  button goes through all of them at every size, 150 views in about a minute, and names a page that is too wide, shows a broken number or has an error. (#418)
- Developer dashboard: what only you can do, to tick or answer Yes or No; what other sessions are building; on which days an error came; what a file does,
  its tests, its changes and what it costs Claude to read. Point at it: hide a card, move it or change its letters to try it, and that goes into the
  prompt. (#418)
- New looks in the developer dashboard open as a wall of pictures, by what you said to each, with the ones you have not opened yet marked. Escape goes
  back to it. (#417)
- Helpers in the developer dashboard. Point at a card: the app opens inside it, a click on any card names the exact lines that draw it and the data it
  reads, and your wish becomes a ready prompt or goes on your list. Every trouble, error and slow answer can be copied for Claude the same way. Write
  your own ideas; make your own look with colours, lettering, spacing and corners on the live app, with a warning where text gets too faint. Play any of the
  last 20 saved sessions beside the app, sixty times as fast. What reached this PC since your last visit. (#412)
- News: what options charge for each of the coming sessions, NQ and ES, beside that day's US releases, the largest in bold; "Next up" shows the price of the release's own
  session. Read like the expected move, so the first one is the Cockpit's number. This PC only (it needs Tradier's quotes). (#409)
- Alpha Ledger, Edge tests: every table there now has a second count by separate code, after each close and in `tools/check.py`: levels against random ones,
  alone and all together, by kind of day, by half-hour, and Tradier's chain against the estimate. First run on the whole record: every one of 3,918 level
  readings and 280,000 random ones came out the same. It also names a session whose saved price bars and plan belong to two futures contracts. (#414)
- The test "How far past a level price runs", written down on 24 Dec, has its code and its recount before its first session on 28 Dec. Edge tests shows how
  many of its 60 sessions are in. (#414)
- `python tools/demo.py`: the whole app on a made-up trading day, for a first look. No key, no request to anyone, and every page says that its numbers
  are invented. It replaces two demo settings that showed made-up levels beside real prices. (#413)

#### Changed
- METHODOLOGY and LIMITATIONS, checked line by line against the code. What had gone stale is right again: how a wall is held and what that does to "why a
  level moved", the Bias's special cases, how the regime names a side, which plans' expected moves cover the same hours, which test reads which futures
  ratio, what happens on a morning this PC missed. The limits now also list what the levels leave out: options on the futures themselves, other products,
  expirations past 45 days, how options were combined. No number changed.
- Heatmap: clear levels instead of a blue block. Each strike is now a line at its own price, and the brightest one is the strongest strike of that moment;
  before, everything above one fixed amount had the same full blue, in rows 40 NQ or 10 ES points high, so on 24 Dec the strikes near the price ran together.
  That day's numbers were right: recounted from the raw options, every row matched. The bars on the right are single strikes too, hover names the strike and
  how strong it is against the strongest, and the legend says how much gamma that one has. Days saved before today have only rows; each now keeps its own
  edge. The Library's lesson shows the same picture, and the recount checks the heatmap's strikes as well. (#420)
- The documents, for whoever opens this project for the first time: a short front page with a picture, a user guide (a trading day by the clock, the
  pages, the keys, the paste), a guide to the code that follows one number from the quote to the screen, an index of everything written down, and a
  page each for the tests, the tools and the studies. The journal and finished plans are in `docs/history/`. A test keeps every link and list true.
  The methodology's sections are in order, with a contents list, and this file goes by days, with the lines for 6 to 20 Dec that were missing. (#413)
- Faster everywhere, measured on this PC. A cold start: the window after 0.6 s (was 7.4), the levels after 1.5 s (was 7.5), the Cockpit's chart less than
  2 s after the window. Pages answer from what is already worked out: Heatmap 15 ms (was 2 s), Data health's sources 23 ms (was 613). What was read
  from the saved calculations is kept for the next start, and the start waits for GitHub only when a morning is missing. The level bands, the edge tests
  and the pin counts, hours of computing a day, run in a second process and no longer hold up a page or a calculation. Same numbers to the last
  digit. (#411)
- For whoever reads the code: the page's one script of 5,851 lines is 20 files in `dashboard/js/`, one per page plus the shared ones. (#411)

#### Fixed
- Data health no longer calls the Screener's prices late for a few minutes in every hour while nobody looks at that page: they are read again after 50
  minutes instead of an hour. (#418)
- INTRAQ no longer closes itself in the first seconds after the developer dashboard is opened. The dashboard now says at once that it is there, not
  only after 15 seconds. (#418)
- Expected high and low this week: on ES the range shrank through the night while its centre stood still and
  jumped back at the open. It now holds, like the session's own range, and a week that ends with this session shows the same number for both. At night,
  when S&P options trade, their price at the money is read at the price now, no longer at the close. A second count by separate code covers the week
  and the month too. (#416)
- The Cockpit's and the Heatmap's charts stand still after they open and after a switch between NQ and ES. Their view left no room for the price scale's
  own width, so the session's first minutes were cut off until the next refresh, up to 15 seconds later, moved the whole chart. (#415)
- Data health, About: after a `git pull` without a restart it said "up to date with GitHub" while the old code still ran. It now says how many commits
  wait for a restart, and so does the developer dashboard. (#415)
- Cockpit: with only one level left above or below the price, the two "next level" prices stood at different heights. The side with one level now says
  "then none". "Next high-impact US" is "Next big US news", as in the alerts: the long name took two lines and pushed its time down.
  On the chart, no gamma bar lies behind the time of the profile any more, and coloured cards lost a blue blob in their corner. (#415)
- Quant, "Who bought, who sold": an answer with a reason read "INTRAQ did not answer". It now shows the reason, like the other cards. (#415)
- Glossary: the terms that start with a number stand under one "#" instead of four. (#415)
- Charts, on an early close (24 Dec) or a holiday (26 Nov): Yahoo leaves out hours the futures traded, and nothing said so. The chart now names the missing hours,
  a VWAP that starts after them is labelled "VWAP from 9:30 AM", and "Today" and "2 days" begin at 6 PM again. (#415)
- Weekly recap: the index changes at the top were rounded twice, so the Dow read +2.0% above a text that says 1.9%. They now show the stored
  number with both decimals, +1.95%. (#415)
- Sandbox: in half-width tiles of the Cockpit's banner the regime ran into the zero gamma beside it, and at 900 px ranges were cut off. The regime now has a
  line of its own there. The grey loading bars no longer show behind a card that is already drawn. (#413)
- `python tools/check.py --help` started the whole check, and a misspelled option was passed over in silence. (#413)
- Data health showed the options chains amber for the first minute after every start ("first refresh in progress") while levels a few minutes old were on
  the screen. The last saved levels now count by their age until the first calculation is through, and the row says so. (#412)
- `python -m gexpro restore <zip>` and `backup --out <folder>` stopped with an error before doing anything: a backup on another drive could not be made. Both
  work again. The nightly copies to the private repository were never affected. (#411)
- Data health named the last script error of a page load. With one file broken the files that use it fail too, so it now names the first, the cause. (#411)
- Tradier backup: the month's list of saved files had grown past what a Windows command line can carry, so from 25 Dec no day could be marked as
  saved. The files themselves were uploaded and checked. The list now goes as a file (#410).

### 24 Dec 2026

#### Added
- A new test, registered before its first session (28 Dec): does price go less far past INTRAQ's levels than past the price just as far away on the other
  side? `studies/level_overshoot/v1.json`, 60 sessions, about 24 March 2027. (#404)
- New versions of two tests, registered before their first session (28 Dec): first_expiry_levels v2 and the clean test of all levels (pooled_v2) read the
  levels at the futures ratio frozen with the plan, as the Cockpit does. The old ratio was up to 63 NQ points off on a morning. Nothing else changes, and
  the first versions, which had counted nothing, are never run. (#405)
- A check that every page, paste and brief shows the Cockpit's levels, value by value (`tools/verify_agree.py`, step agree). (#391)
- Briefs: on a half day the first side note is the early close, with its time. (#389)
- Alpha Ledger: a session's 1-minute candles are saved once and for good, so a day with more than 10 minutes in a row missing now waits up to five
  days for the rest. Yahoo's futures candles stopped for hours on 24 Dec; a level reached in such a hole would have stayed "not touched". (#380)
- The live futures price is back sooner after the app starts or the PC wakes (5.5 minutes on 24 Dec before the bell, with no free candles; it took 13). QQQ's and SPY's minutes from before come from
  Tradier's 1-minute bars. (#382)
- The live futures price now starts before the bell, with QQQ's and SPY's first trades at 4 AM ET, on the chart too. On 24 Dec, 4:11 to 4:59 AM ET,
  it was within 1.0 NQ and 0.2 ES points of the futures half the time and 3.3 and 0.6 in 95% (n = 98 and 102); the 10-minute-old price shown
  until now: 9.5 and 1.3, 24.5 and 2.8. Data health now measures the estimate against each futures price that arrives. (#379)
- Cockpit: a futures price that is seconds old, in the cash session, in place of one that was a minute to ten minutes old. It is an
  estimate: QQQ (NQ) or SPY (ES) now, on the scale of the futures' newest free minutes. The bar on top of every
  page, the next levels, the ladder, the map and the level alerts follow it. Data health shows how far it was from the futures' own bars. This PC only. (#372, #377)
- Cockpit chart: in the cash session it now reaches the current minute. After the last free candle, about 10 minutes old, it draws estimated ones,
  faded, made the same way as the live price. On 18 to 23 Dec that price was within 2.4 NQ and 0.4 ES points half the time and 8.9 and
  1.8 in 95% (4,570 moments). When the free candles stop, as on 24 Dec at 11:58 PM ET, the chart goes on and the page names the gap. (#377)
- With this PC off, the private cloud capture now also saves ES overnight, every 30 minutes from 6 PM to 9 AM ET. It stops for the
  month when the free minutes left are needed for the day sessions. (#368)
- With this PC off, the cloud also saves every expiry past 45 days once a day, with the session's last capture. (#371)
- Alpha Ledger, Edge tests, "Sample needed": the three tests written down on 23 Dec now count their sessions by themselves (does the
  regime say how far the day, or the next half hour, will range; do the first expiry's C1-C3 and P1-P3 hold better than plain
  strikes). Counts only until each has its minimum, about 40 sessions from 28 Dec; then one result per market, kept as it is.
  This PC only. (#364, #365)

#### Changed
- Cockpit, redrawn around one picture: the gamma field. A strip across the page shows the modeled gamma at every price, the levels standing in it, the
  expected range, where price traded since 9:30 AM ET and where it is now; the next level below and above are at its two ends, by their own price. Under
  the chart, the session timeline: price, every level move and the side of zero gamma (drag it to replay the day). "What changed" gives each move its
  reason. (#404)
- Alpha Ledger: every hit rate is drawn with its 95% range and the mark it has to beat (68% for a fair band, plain levels, always picking the commoner
  side), so "not proven" is something you see. Edge tests open with all levels against random ones: one number, one bar. (#404)
- No page gives a distance from the delayed futures price any more, in points or in σ: the briefs, Bias and the level map lead with the level's own
  price. The level map's click-to-measure tape is gone with it. (#404)
- Cockpit: no more "points away" and σ distances to levels, in the banner, the ladder and mission control: the price they were
  measured from is delayed. The next level each way and zero gamma now lead with their own price, and the price on the map and
  in the ladder carries its time. (#366)
- Levels, Live table, Quant, Briefings and Library: points and σ from the price to a level are gone here too (the sentence, the tiles, the level
  map, the level ladder, the plan's near levels, search). They name the level's price and its side. Pointing at or tapping the level map still measures. (#366)
- Cockpit: the two charts under the banner are gone (a flat line of the distance to zero gamma, and unlabeled ticks in σ). In
  their place: the next level below and above and the one after it, with a price map of today
  between them: the expected range, what has traded, every level by name and price, and where price is now. (#363)
- Cockpit: the Session readout says when today's session closes early, and at what time. (#363)

#### Fixed
- Data health said "Tradier gave no trades for -1 contracts" for 18 Dec: a contract asked for twice was counted twice. The saved day is put right at the
  next start, and the lost share of the volume stands beside the contracts that had expired. The saved trades were never affected. (#407)
- The weekly recap said the week's economic data was unavailable, with the name of a setting: it now takes the big releases from the results the News
  page already shows, with the time they were read. Past earnings stay unavailable on this PC, said in plain words. (#408)
- The first look quoted in `studies/level_overshoot/v1.json` (price runs 0.04 expected moves less far past our levels than past plain prices) was wrong: it
  read 14 Dec on the old futures contract and the levels at the saved futures ratio. Counted again, twice and separately: -0.01, 95% range -0.09 to 0.03, so
  no difference seen. The test itself stays as registered; it uses the ratio frozen with the plan. (#406)
- Words that were untrue at some hour: "15-min delayed" before any price had come, "waiting for the close" after it, "0DTE" on a weekend for an expiry
  days away, a heatmap's held levels in the present tense, "traded today" on a Saturday, a 1:00 PM close called 4:00. (#404)
- With INTRAQ stopped, an open page looked alive: its ages stood still. They go on counting, the header says "not updating", and the banner stays when
  you change pages. (#404)
- Failures that hid: calculations that gave nothing usable left Data health green while the page kept the last good one; two background checks passed over
  every error in silence; a `git fetch` that hung held the Edge tests for as long as it hung; the window's log only ever grew. The levels ledger's row
  keeps the last five sessions' missing half-hours, and Data health shows the last backup, or that there never was one. (#404)
- Edge tests: the page gets the saved result at once and a check runs behind it (15 seconds after a restart on 24 Dec). The clean test that
  pooled_v1 names (sessions from 28 Dec on, once, at 400 touches) had no code: it has, and its count shows. "Regime and the day's range" said 26 Jan;
  20 sessions of each regime cannot be there before 24 Feb. Tradier vs OCC says "can't tell yet" with its ranges, where it said "no difference
  found" from 11 days. (#404)
- GitHub's tests run with numpy too, as this PC does: 36 of the level bands' and the profile's 45 tests only skipped there. (#404)
- NQ's levels between 7:30 and 9:30 AM ET, and the plan made from them, read this morning's QQQ options at this morning's QQQ price. Tradier's own QQQ price
  is still the evening's then, so the options' volatility came out wrong or not at all: on 24 Dec the 9:20 AM ET put wall and 0DTE flip
  were not the ones the same options gave right after the open. ES uses SPY the same way and gains the same. (#403)
- ES between 6:00 and 8:15 PM ET follows the future. SPX options are not quoted anew until 8:15, and until now the 5:00 PM quotes were shown as the price now,
  well off. On a monthly expiry morning ES's price no longer comes from the SPX options that stopped trading the evening before (too low on
  18 Dec, 9:20 AM ET). (#403)
- Alpha Ledger: from Monday 28 Dec a session's levels are read on the future at the ratio frozen with its 9:30 plan, the one the Cockpit and the paste use. The
  grading took a later ratio, up to a few NQ points off. Days already graded and the registered studies stay as they are. (#403)
- Alpha Ledger: from 28 Dec the expected range is graded around the last cash close, where the Cockpit, the paste and Quant draw it, no longer around the
  9:20 AM ET price. On 24 Dec NQ's high passed the range shown and the record said the day stayed inside. (#403)
- A morning this PC is off counts in the three registered studies again. The cloud's grade of such a day has another expected move, and
  once filed here the day was left out for good. This PC now makes the plan itself from the same sealed 9:20 AM capture. (#403)
- Quant: the Level odds from a plan use the part of its move that is still ahead. The expected move now runs from close to close, and with all of it a level one
  move away read 32% where 2,006 sessions since 2019 touched it 18 to 20% of the time. Levels through the day had the same error (model 41%, touched 26%). (#403)
- The hosted copy is built hourly, not every 3 minutes, while the market is shut on a holiday or after an early close. Its timer went by weekday and hour, so
  it rebuilt all afternoon on 24 Dec and would have all Christmas Day, some 45 requests to Yahoo each time. (#403)
- Data health says when a QQQ or SPY answer from Tradier arrives cut short (by replay, half of SPY's chain moved ES's zero gamma without a word), and
  when an answer could not be saved on this PC. (#403)
- The nightly trade record keeps the day's most traded contracts. Tradier refuses an answer of more than about 88,000 trades, so every night the app gave
  up on exactly those (a handful of contracts with a good part of the day's volume) while Data health said all was well. They are now fetched in parts, and
  lost trades show in Data health with their share of the day's volume. 18 to 23 Dec cannot be repaired: Tradier drops a contract the day after it expires. (#402)
- Quant: the Level odds and the Vol desk read the Alpha Ledger's plan of the session, the levels every other page shows, not the
  OCC + LSE comparison's (24 Dec, ES: another call wall there than on the Cockpit and in the plan). The odds'
  own record goes from 15 to 32 sessions. No formula changed; the Edge lab's bias test keeps the record it was registered on. (#389)
- The session's one expected move works on every day, not only the first. A calculation that shows the held move no longer said how its own was made, so the
  next session found none: Monday 28 Dec's levels and plan would have had the moving number again. (#389)
- The plan graded for the day has the Cockpit's expected move also when it comes from the sealed 9:20 AM cloud capture (on 24 Dec ES had one in the plan, another on the
  Cockpit). And the OCC + LSE comparison no longer takes a later session's move for this one's (24 Dec, NQ: the holiday weekend's). (#389)
- The OCC + LSE calculation kept beside Tradier's for comparison runs 2.5 minutes after the open. On its 30-minute overnight pace it slept until 9:54 AM ET
  on 24 Dec, so its record had no 9:45 levels. (#389)
- Alerts: INTRAQ behind another window checked the price once a minute, and with one up to two minutes old, because browsers slow a hidden page's
  timers. It now looks every 10 seconds there too, so a short touch of a level is not missed. (#389)
- Briefs: the change and the 3-year rank of the CFTC's groups are in weeks again. Since 16 Dec 2026 the CFTC publishes two reports a week, and the 24 Dec
  brief showed a 5-day change as a week's (NQ asset managers +1,003; over the week it was -6,059). (#389)
- The briefs and the calculation's notes name the day of their open interest. A close's figures come out about 6:30 AM ET on the next trading day, so
  the 7:00 PM ET brief used those of the close before, and said "from the last close". (#388)
- The morning and evening briefs wait up to five minutes for the calculation of their own time. On 23 Dec the 9:00 AM ET brief had the levels of
  8:31, from before the 8:30 news was traded: the new calculation was still running. (#387)
- The 6:30 AM ET levels and paste: the new day's open interest arrives at Tradier just then, one expiry after another, and the calculation of
  6:30:01 took part of it (24 Dec: NQ's zero gamma was another one a minute later, when all was in). A complete calculation now follows
  within a minute and replaces the paste; before, the mix would have stood until 7:00. (#386)
- Charts: a dropped connection to Yahoo is asked again before the continuous futures series stands in, which can be the other contract in a roll
  week (5 times from 19 to 24 Dec). (#385)
- Data health: the nightly record of every option trade always read "partial". An S&P option's volume starts again at 8:15 PM ET, and the check
  compared a day's trades with the next night's volume. 22 Dec now adds up for 99.6% of contracts (it said 98.0%); no trade was missing. (#383)
- News and Briefings: the result of a US release was missing whenever its earlier figure had been revised, so payrolls, PPI, JOLTS and retail sales
  had none in December. It is now found by the forecast too: 31 of the 34 High- and Medium-impact releases of 19 Nov to 23 Dec, it was 14. (#381)
- Levels in futures prices, before 9:45 AM ET: they sat too high, by 3.6 NQ and 1.2 ES points on average (24 and 23 sessions, 19 Nov to
  23 Dec) and by 6 to 13 NQ on Fridays, in the 9:30 plan too. The last close's futures/index ratio was used as it was, without
  the interest between the two days. On those sessions the average miss is now 0.1 NQ and 0.4 ES. Index levels do not change. The same
  before the bell and overnight. (#373, #376)
- TradingView indicator: the same, whenever the paste is newer than the last session. Paste the script again to get it. (#374)
- New levels are on the page within about 2 seconds of being calculated; the page looked for them every 20. (#384)
- Levels are newer in the cash session: a calculation every 60 seconds (it was 85). Each does half the work for the same numbers, and the
  later expiries are asked for a few at a time: all at once they made every fifth calculation 30 to 50 seconds late. The opening
  calculation still waits 40 seconds, for NDX options to open. (#375)
- ES and NQ prices that jumped for one calculation: when today's options were quoted unevenly (about 1 ES calculation in 20) or, on NQ, in the
  last half hour, the price came from the next expiry and could be some points off. (#373)
- One failed request to Yahoo no longer moves every level for a calculation (21 Dec, 9:22 AM CT: ES 19 points low). (#373)
- Cockpit chart: your zoom and position stay when the page refreshes. They were lost about once a minute. Zooming into the morning no
  longer jumps back to now. A double click returns to the whole session. The same on the Heatmap. (#377)
- Data health: futures candles that have stopped are now marked late, with the time of the newest one. The rows said "ok" as long as Yahoo
  answered, and on 24 Dec its answers held no candle after 11:58 PM ET. (#377)
- The app no longer takes 1 GB more memory for a moment after 11:00 AM ET: the flow study read a whole morning of saved Tradier
  answers to rebuild one calculation; it keeps only the ones that calculation can use. (#389)
- The Alpha Ledger opens at once after a restart: its reaction counts, about 5 seconds the first time, are now made in the
  background. (#389)
- Cockpit chart and Heatmap: each saved calculation is read once, not all of them again every minute (2 s of processor time a
  time, up to 9 s of waiting). A long history is thinned by time: it kept every nth calculation, so the night's went missing and
  the backup could stand in with "Tradier had nothing then" where Tradier's was saved. (#389)
- Bias: the live chart shows the session's futures price up to now, beside the levels and the rest of the day's range. That side was
  empty until the replay slider was dragged. (#389)
- Bias: the direction lean no longer flips back and forth in the session. A new one counts once it has lasted 15 minutes, as a wall
  does; the score stays live and the card says what it points to meanwhile. NQ on 23 Dec: 49 changes, now 2. The 9:30 plan
  that is graded is unchanged. (#389)
- What changed (Cockpit and Levels): a level that goes back and forth between the same two places is one line, at its newest move,
  with how often and since when ("5× since 10:54 AM"). By 11:55 AM ET on 24 Dec, ES 69 lines, now 42. (#389)
- Bias: the session's price line shows at once after switching NQ/ES while it loads, and soon after the app starts; it could stay away
  for a minute. (#390)
- One plan for the open on every page: the Cockpit's "frozen at the open" levels, first touches, alerts and the paste's open levels now
  come from the last calculation before 9:30 AM ET, the plan the Alpha Ledger grades and Quant's odds use. They came from the first
  one after the open: on 24 Dec NQ's put wall was far from the graded plan's. The PC also fetches the 9:20 AM ET
  capture before the bell, so the plan is settled when the session starts. (#391)
- Quant: the plan's levels and the session's move are in futures prices, as everywhere else, with where each level is now beside
  it. It printed index prices under a header in futures prices. The largest-gamma strike of every
  expiry is AG on every page; Quant and the saved pastes called it Ab1, the first expiry's name on the Cockpit. (#391)
- Bias: before the open its expected range is the Cockpit's, either side of the last close; it was centred on the price (24 Dec,
  ES: a few points apart). In the session it says "now to the close". (#392)
- Alpha Ledger: its first answer after a start took 35 s, because three records looked for the morning calculation of 8 past days
  again. Days on file are skipped, and the search reads the newest file first: the same plans, 87 s of work now 17. (#392)
- The check that every page agrees compares the Bias replay at the session's close, where it ends. (#392)
- One price per market everywhere: the bar on top showed the price of the last calculation when there was no live one (24 Dec,
  1:19 PM ET, ES: another than the Cockpit and the tape). It now takes the Cockpit's: the newest on hand. (#393)
- Levels come out sooner: each market asks Tradier for three expiries at a time instead of one after another (14 to 18 of the 22 s
  between a price and its levels were that wait). The rows, their order and their times are the same, and the quotes of one
  calculation lie closer together. At most 115 calls in any minute; the key allows 120. (#393)
- Heatmap: at the start of a calculation the backup estimate stood in for up to a minute, with its own walls. It waits 3 minutes. (#393)
- Level history (Levels page): today's row uses the futures ratio frozen at the open, as the Cockpit and Quant do. The same put wall
  read a point apart there and on Quant. (#393)
- Checks: the Alpha Ledger's recount still called the every-expiry strike by its old name and reported 72 differences with every price
  equal; the live price's recount took a trade from after the calculation's moment; a result on Data health is the check's own
  last word, not a warning printed after it. (#394)
- The math check after every close now also compares what every page shows with the Cockpit, and recounts the day's live futures prices:
  19 parts. (#395)
- Pages open faster: a page no longer also draws the hidden Levels page, the Cockpit draws and fetches its chart once when
  it opens, and numbers and times are written with one kept formatter (the same text, 42,073 values compared) (#396).
- The hosted site: when two builds save the track record at once, the slower one still goes live instead of losing its
  deploy; its record is left as the other build saved it (#396).
- The Quant tab's recount no longer reports a difference when the day's grade is saved while it reads (#397).
- The last heading of three tables ("Close", "Bias right", "Avg |move|") stands over its numbers again (#398).
- Bias: the button under the chart says "Latest" outside the session; a green "Live" stood there with the market shut (#399).
- Levels, after the close: the expected move, high and low name the session and week they are for ("Mon", "next week"), where
  they said "today" over Monday's range; the Bias page's time-decay figure says "a day", which is what it measures (#399).
- Live table: its key levels show the price only, around the price row; the percent away from a price that can be minutes old
  is gone, as on the Cockpit (#400).
- The header's "Next paste" names its day when that is not today: over a weekend or holiday it read as tonight (#401).
- Charts: the VWAP line no longer draws a near-vertical spike from yesterday's last value to the new session's first one at
  6 PM ET. (#363)
- NQ's overnight levels no longer fall back to the 4 PM close when Yahoo's 1-minute bars stop while its last price keeps
  coming (23 Dec, 11:58 PM to after 12:30 AM ET): that last price is used, with its own time. (#362)

### 23 Dec 2026

#### Added
- Alerts, in Settings: the regime changes, price reaches a level, big US news in 5 minutes, the levels stop updating. Each has
  its own sound and pop-up switch, with a volume, a pop-up size and an optional Windows notification. All off until switched
  on; they use only what the page already loads. (#353)
- Replay mode: a saved Tradier day played through the real app, faster than real time, in its own window and temporary
  folder. Every page is marked REPLAY and nothing in it can reach the live app. The tests now open every page in a real
  browser on such a day, for NQ and ES, and fail when a card stays blank. (#331)
- Alpha Ledger: a second way to read the walls, beside the first and never instead of it. "Walls held to within 5%"
  counts a wall as held only when price never went further through it than 5% of the expected move, at any time in the
  cash session. To 22 Dec 2 of 43 touched walls held that way (5%); plain price levels at the same distances: 13%. "Every
  session" now shows how far price went through each wall. The rule was written down before any result
  (`studies/wall_slip/v1.json`); no graded file changed. (#333)
- Two tests written down before their first session: does the regime say how far price goes in the next half hour, and do the first expiry's levels
  hold more often than plain strikes as far away. (#358)

#### Changed
- The call wall, put wall and absolute gamma strike stay where they are until another strike has over 5% more gamma or price
  crosses them. Two near-equal strikes used to trade places many times a session: on 23 Dec the NQ call wall changed dozens
  of times. On six test days such jumps fell 89% in NQ and in ES. From 24 Dec on; a replay of an earlier session still shows its old jumps, because saved
  sessions are never rewritten. (`studies/wall_hold/v2.json`, #360)
- Indicator: an alert names the one level and what happened: "crossed above the call wall 28,000 (price 28,004)". It said
  "crossed a GEX wall" and listed both. Paste the script again to get it. (#357)
- Cockpit: the gauges are one slim strip under the chart, so the chart is about a quarter wider at 1920 px. The ladder's
  prices are larger and its calls and puts keep their colours. Level history: the wall prices line up. Quant: the large
  numbers are plain ink, since blue means positive gamma. (#356)
- **Regime: a side is named only when five guesses about the dealers agree.** The model assumes dealers own the calls and
  are short the puts. It now also tries calls counted 25% less, puts counted 25% less, no same-day options and no ETF
  options. If any of them turns the side, it says "No clear regime" and which one. A named side shows how wrong the guess
  would have to be: "holds unless calls count 32% less". Of 57 past readings with a side, 13 would now have none. The
  rule was written before its results (`studies/regime_vote/v1.json`). (#353)
- **One expected move a session, for NQ and ES alike.** It is what the options priced at the previous close for close to
  close, and it stands still until this session's close. Before, both showed the next session's move from 9:30 AM (NQ on
  23 Dec: 186 at 2:15 PM ET, 313 priced for the day) and ES's shrank all night. Distances in σ use it everywhere. Saved
  plans keep the numbers they were graded with; new ones say which rule they used. (#353)
- **Quant, "Who bought, who sold": counted live.** Each option trade near the money is set against the bid and ask it met,
  so the card shows what customers bought and sold today and the gamma that leaves dealers with, beside the one the levels
  assume. The old card could never fill: it had quotes for about a third of the volume and missed QQQ and SPY trades. No
  level uses it; its test needs 60 sessions (`studies/positioning_v2.json`). (#353)
- Cockpit: today's expected range is in the top row, in prices, with a warning when price is outside it. The readouts line
  up, and small capitals no longer turn σ into Σ. (#353)
- Alpha Ledger, "Levels vs random": all levels are now also tested together, not only type by type, where every sample is
  too small to say anything. To 22 Dec they turned price back at 46% of 98 touches, random levels at 39%; the 95% range
  of the difference, −5 to +19 points, includes zero: no proven edge yet. (#353)
- Quant: "Session move" names the price it counts from. Its plan can start from the last close while the Alpha Ledger's
  starts from the price before the open: on 22 Dec NQ that read -1.27σ on one page and -0.14σ on the other, both right. (#338)
- Indicator, "held N of M recent touches": each past level is now priced with the futures ratio of its own time, not
  today's. The ratio jumps about 1% at a roll and drifts from day to day by as much as a touch's own window, so some
  touches were counted at prices the level never had. On 23 Dec NQ's C1 went from 7 of 16 held to 11 of 24. (#337)
- Bias: "Model range" is now "Expected range by the close": the plain ±1σ range around the price it was worked out at, with
  how many closes it held. The old one was squeezed by the regime and the walls, did not fit the ± number beside it, and
  over 78 graded market-days held 53 closes against 56 for the plain range. The plan and its grades are unchanged. (#336)
- The app's log is one readable JSON object a line again: quotes in an alert and error traces used to break it. (#336)
- The math check no longer turns red when Yahoo has listed the last session but not yet filled in its close: a day
  without its close is still a session, and what cannot be recounted yet is named as not checked. (#335)
- NQ's overnight expected move is about 0.5% narrower: its clock now starts when the quotes behind it were made (4:15 PM
  ET), not at QQQ's 4:00 PM. The cash session is unchanged. (#335)
- The TradingView indicator no longer blanks itself when one far strike is more than 8% from price: on saved readings that
  hid good levels about one time in ten. Its colour zones stay on their own side of the gamma flip, past sessions are
  drawn at the ratio of their own day, closing levels say "at close", a part-day expected move says from when, and it no
  longer calls a paste stale when no newer one exists. Touch alerts look at price now, not at the whole bar. It says once
  that an alert keeps its old paste and must be created again. Its words match the site's ("No clear regime"). Copy the
  script again to get this. (#334)
- Bias: the chart is called "Today's range and levels". The direction lean has no colour until its record beats always
  picking the more common direction, and the base case shows how often it beat "no change". No call changed. (#334)
- "What changed" shows a level read at a new place once as a grey "one reading, not confirmed" line, so it no longer
  disagrees with the levels beside it. Sandbox tiles say when their levels were worked out. Quant's session move names
  the plan it uses. (#334)
- Every page says less. Method text now sits behind "Notes" (key D) or "?", and a test holds the words 15 pages open with
  to today's count plus a tenth. Sample sizes and the reason a number is missing stay
  in sight, and so do the "as of" times of the Cockpit, the headline cards and the records. (#333)
  On the same night's data at 1920 px: Quant went from 3.5 screens to 1.6, Data health from 5.8 to 1.3, Levels from 3.2
  to 2.4. No level and no other number changed. (#333)
- Quant opens with Level odds, Options and Vol desk; the other six cards show their title and open on a click, and this
  browser remembers which. Data health shows problems open on top and folds what works to one line each. (#333)
- Bias leads with the type of day, not with "Bullish" or "Bearish", and says "No clear regime" when the other pages do
  (or when the net gamma and price's side of zero gamma point opposite ways).
  The direction lean is still there, in normal size, beside its record (4 of 12 calls right for NQ to 22 Dec). (#333)
- No text on the site says a level holds, slows or pulls price any more, because the record has not shown it. One name for
  the unclear state on every page: "No clear regime", in grey (it was also "Balanced", "~GAMMA" and "indeterminate"). The
  TradingView script is unchanged and still has its old words. (#333)
- The version now counts the updates since 1.0, for example 1.0.177, in the window title and on Data health. It read "1.0"
  for 176 updates, so two copies of the app could not be told apart. (#332)

#### Fixed
- The "Recounted" check now runs day and night, not only in the cash session. The first evening it checked, the NQ recount
  itself was wrong: it priced the closed NDX options at the close, while the app prices their gamma where the futures are.
  With that fixed, the NQ and ES evening passes match. No level changes. (#361)
- Data health: "Morning catch-up" no longer turns red when two parts of the app fetch the same branch from GitHub in the
  same second. It asks once more. (#359)
- Live option trades: for expiries after 14 March, when the clocks change, a trade counted as one hour newer than it was, so
  "the last 30 minutes" was really 90. The evening recount found it. The level strikes were the same. (#359)
- The "Recounted" note at the top of Levels would have read "did not finish" from the next session on: the recount prints one
  more check since the regime's five guesses (#353), and the app accepted exactly five. (#356)
- Quant, "Session move": it measured the day against another plan's expected move (287 on 23 Dec, when the Cockpit said
  313). From 24 Dec it uses the Cockpit's own number, and names the plan when it cannot. (#356)
- Cockpit: while the 1-minute bars load it says "loading". It said the ribbon and the touches were "unavailable". (#356)
- Levels and Cockpit, "What changed": the list was cut at 40 but said it reached back to 6:00 PM. On 23 Dec NQ had 118
  changes by 1:45 PM ET and everything before 11:26 AM, the open included, was missing. All are counted now. 48 of the 118
  were no move at all: the QQQ ratio alone put the same contracts at the next index strike (24 of the put wall's 26).
  Those are left out, with a line that counts them by level. No level changed. (#349)
- Data health: "Morning catch-up" read "down", as if it had never worked, after one dropped connection. It keeps its last good
  time now and reads "failing" until the next try, 10 minutes later. (#352)
- Bias: in the session the base case can no longer lie beyond the range today's options price for the time left. (#352)
- Bias: in the session "Expected range by the close" and the cone are now what today's own options price for the time left.
  They were a clock share of the next session's move: on the afternoon of 23 Dec far more than the 0DTE options
  priced. The graded 9:30 AM plan is untouched, and the record beside the range now
  says it is that plan's. (#350)
- Quant, Level odds (definition v11): the live chances use the same move. In the afternoon of 23 Dec a far NQ level read a fair
  chance to be touched by the close; today's options gave next to none. The odds at the plan and the record are unchanged; "Levels through the day" still
  tests the clock (8 NQ sessions: it said 42%, 26% were touched). (#351)
- Library and Glossary: they said stacked levels and overlapping bands are "stronger" (nothing shows it), that futures options
  feed the levels (they do not), that skew is why put walls are heavy (open interest is), and gave the wrong zone colours.
  The walls lesson now says why a wall jumps when price crosses it. New terms: 80% band, thin level, 5% slip. (#352)
- Docs: README, status, hosting, daily use, data sources, setup and method brought in line with the code. They still said
  the data was free-only, pastes came hourly, VXN began in 2009 and no trades were streamed, and left out four pages. (#352)
- Live table, light theme: the largest net-gamma number and the level chips read below 4.5:1 on tinted rows. (#351)
- Expected move: in the session the tile says which session it is priced from ("priced from Thu's half session"). The
  engine takes one full session between today's and the next session's expirations, so on 23 Dec "today" came from
  Christmas Eve's half day, far under the 9:30 AM plan's. The calculation is unchanged. (#349)
- Bias: the big-trader card no longer says "Tuesday's positions" beside a Wednesday date. (#349)
- Levels near price and the Cockpit's ladder mark a C or P level as "thin" when it holds under 5% of the first expiry's
  strongest one. On the afternoon of 23 Dec NQ's P1 held next to nothing beside C1 and jumped hundreds of points between readings,
  drawn like any other level. No level changed. (#349)
- Cockpit: a band that lies wholly above or below its level now says so (↑ or ↓) and why: open interest near the price
  grows during a session and today's shows only tomorrow, so the level may lag. It looked like a mistake. (#349)
- Top ticker: no index or stock showed its change on 23 Dec, because Yahoo's daily bar for the day before stayed empty all
  session. The ticker then takes Yahoo's own previous close, only when its percent change agrees and it is not an older
  day's. The Screener's 20-day lines no longer leave out yesterday when they were read before the open. (#348)
- Cockpit and Heatmap: after a switch between NQ and ES, the other market's chart stayed on screen until the new one had
  loaded, up to several seconds, beside the new market's numbers. A loading bar now stands there instead. (#346)
- Quant: the same after a switch, and a late answer for one market can no longer overwrite the other's. (#347)
- Website and indicator, first 15 minutes of the session: levels in futures prices jumped with the futures / index
  ratio of one or two opening minutes. On 23 Dec at 9:41 AM ET that moved NQ's levels by 26 points and ES's by 5, though
  no level had changed in index prices. The last session's ratio now stands until today's has its 15 minutes. The
  indicator needs a fresh copy of the script. (#345)
- Cockpit, in the session: the distance to zero gamma and to every level was measured from Yahoo's futures candle, about
  10 minutes old, while the levels were current. On 23 Dec at 9:40 AM ET ES read "positive gamma" and below zero
  gamma at once; the levels' own price was above it. The Cockpit now takes the newest price on hand, with its
  source and time. (#344)
- Data health, "Live option vol (LSE stream)": NQ and ES could each open the stream at start-up. LSE allows one, so the
  refused one marked the working one as down for the whole day (23 Dec), and the OCC estimate went back to the evening
  before's volatility. Now only one is opened. Tradier's levels do not use it. (#343)
- Levels, "Levels near price": "held 1 of 3" beside C1-P3 and Ab1 was the record of other strikes (the study ranks every
  expiry, this list the first one), so it is gone there. Zero gamma and the walls keep theirs. (#342)
- ES levels outside the session: SPY's strikes were turned into ES prices at the overnight price over SPY's last close, so
  they slid with the night's move: well too low before the 22 Dec open, with another first call
  level and a large net gamma where there was about none. They now stay where they
  belong until the bell. Levels during the session were right and do not change. (#341)
- NQ and ES outside the session: volatility from QQQ and SPY option quotes was worked out as if they were made at
  8:00 PM ET, but they stop at 4:15 PM, so the next day's read about 12% too high. The independent recount now also
  checks the overnight passes: before, it only saw the session's. (#341)
- Quant, "Implied − realized" and the Vol desk: the priced move covers a whole session, close to close, but the move beside
  it was only counted from the plan's time, about 8 AM ET, so options looked more overpriced than they were. Both now
  cover the same session. NQ went from "priced wider in 10 of 11 sessions, by 109 points" to 5 of 8, by 40. (#339)
- Quant, 5-minute bars: they came from Yahoo's continuous chart, which changed contract in the middle of 14 Dec (a 279-point
  NQ "jump" that never traded), and 4 in 10 were saved before they were finished. Now they are the levels' own contract's,
  completed. The return distribution and the volatility state start again from the 10 Dec roll. (#339)
- Alpha Ledger, "Past levels": C1-C3 and P1-P3 are now the strikes the indicator drew that morning (the first expiry's).
  Before, the page listed the all-expiries ranking, so its C1 was usually not the C1 on the chart. (#340)
- Alpha Ledger, futures prices and first touches of 10, 11 and 14 Dec: Yahoo's continuous chart was still on the December
  contract, and NQ changed to March in the middle of 14 Dec. Those sessions are now read on the March contract NQ1! /
  ES1! showed, and later sessions are saved on the right contract. NQ first reached its 14 Dec put wall at 11:46 AM ET,
  not 3:55 PM. The saved files are unchanged and no grade moves. (#340)
- Backtesting: the rule tester and the strategies traded through that same contract change as if it were a real 277-point
  move. They now use the March contract's bars, and leave out any session whose bars and levels are on different contracts. (#340)
- ES overnight: its expected move counts only the rest of the day while NQ's covers the whole day. The Levels, Cockpit and
  Bias pages now say so beside the number. The number itself is unchanged. (#333)
- When one source failed, its page could throw an error (Indicator), show nine empty cards (Alpha Ledger) or lose the last
  good copy (News, Posts). Now the good copy stays and the card says its last refresh failed; the macro cards, Alpha Ledger
  and Briefings kept an old copy without a word before. (#333)
- With no calendar, News said "No events this week" and the Cockpit "0 high-impact releases". Both, and the plan on Levels,
  now say the calendar is unavailable. (#333)
- A failed card said "Showing the 1:48 AM ET numbers" with nothing to show. Only the levels' own banner says that now. (#333)
- Alpha Ledger: "Sessions graded live" gave the date of the first rebuilt session (21 Oct); it now gives the first live one,
  27 Oct for NQ. (#333)
- Big trader positioning called a net short "very long for them" when it was only smaller than usual. (#333)
- The Cockpit threw an error in the first moments after a start, before the first levels. (#333)
- Live table, "Key levels": the price row was squashed at the bottom; it is back in its place between the levels. (#333)
- Cockpit with both markets side by side showed "+γ" in blue for a market with no clear regime. (#333)
- The clock said "Globex · Asia" from the 4 PM close to 5 PM ET; it now says "after the close". (#333)
- The price tape's change for SPX, the Dow, the Russell and the VIX was wrong in the evening of 22 Dec (SPX +0.23%, really
  -0.42%): Yahoo's "previous close" was still Friday's. The tape now takes the close of the trading day before from
  Yahoo's daily bars, and shows a dash when that close is missing. No level used it. (#332)
- Math check, "Level bands": NQ was skipped after every close, with a message that blamed older code. It is now recounted
  on the futures price the app itself used for that pass. (#332)
- With several cards or windows open, the page could say "Can't reach the INTRAQ service" or wait half a second while
  the service was running: it let only 5 connections wait. It now lets 128. (#331)
- Briefings, Screener, the Edge tests and the level history said "Loading" for good, or drew nothing, when their data
  came back as an error. They now say it is unavailable and why. (#331)

#### Removed
- Four cards that changed nothing a day trader does: Quant "Risk" (what one contract could lose overnight, for a trader who is
  flat by the close, and its tile), Quant "Distribution" (the shape of 5-minute returns), Bias "Big trader positioning" (weekly
  data, never part of the bias; the weekly recap still reads it) and Alpha Ledger "Size of the daily move". (#354)

### 22 Dec 2026

#### Added
- Every option expiry Tradier lists is now saved on this PC, not only the next 45 days: the later ones about hourly in
  the session, for later study. No level uses them, so no level moves. Data health, "Tradier later expiries", counts
  each day's sweeps. (#326)
- Every option trade near the money is now saved live on this PC with the bid and ask it met, so later work can measure
  who bought and who sold instead of assuming it. No level uses it, so no level moves. Data health, "Tradier live option
  trades", counts them and the session minutes covered. (#328)
- An error in the page itself is now recorded on this PC and shown in Data health, "Page errors (this PC)". Before, a
  card could stay blank, or say the service was not answering, and leave no trace. (#329)

#### Fixed
- Math check, "Level bands": the recount could name the wrong Ab1 and report a difference that was its own mistake
  (22 Dec, ES). It now adds up neighbouring strikes before it ranks them, as the app does; no level changed. (#330)
- When Tradier does not answer in the session, it is asked again after 1 minute instead of 5, so the backup estimate is
  up for less time. The backup's own sources are asked no more often than before. (#328)
- Levels test "who bought, who sold": a day whose trades were downloaded more than three days later was counted as having
  none (14 Dec, "0% classified"). It now reads the whole time Tradier serves them, and works that day out again. (#327)
- The brief's "since the close" and the paste's past levels: NQ's closing levels came from a reading 14 seconds after the
  close, priced on Tradier's NDX, which carries no time and was off on 14-21 Dec (on 21 Dec both walls seemed to
  have moved). They now come from that evening's first reading on the official close. (#324)
- Cockpit: the ladder's "broke 9:54 AM" is said only of a level that stood there at 9:30, not of a later one. (#324)
- The local server answers only requests addressed to this PC (127.0.0.1 or localhost). (#324)
- Wording that said more than the record shows: the indicator's hold rate called a level "reliable" from 3 touches (now
  no such word below 20), the regime test's "as modeled" tag, and "price tends to stall or pin" on the heatmap. (#324)

### 21 Dec 2026

#### Added
- Briefings, NY AM: beside each of the three levels, how often sessions get that far ("78% of days go this far"),
  counted from the roughly 1,250 sessions since 2017 whose VXN or VIX was nearest to today's. The score's "A key level
  was reached" line now compares the levels with those odds instead of a random-walk formula that was up to 27 points
  too high, and it concludes nothing before 20 sessions. The math check recounts the odds. (#319)
- Briefings: each market's card ends with a Positioning block. It shows leveraged funds' and asset managers' net futures
  positions (CFTC, weekly) with their place among their own last 156 weeks, and how much of the last session's option
  volume expired that same day, by product (this PC only: it comes from the Tradier chains kept here). (#317)
- Briefings: under the day's US releases, the result of each one already out, the day's Treasury auctions, the Fed line
  and the large companies about to report. A brief rebuilt after the open leaves all of this out. (#317)
- Library: six lessons (zero gamma, walls, expected move, 0DTE, term structure, heatmap) show the figure they explain,
  drawn from the site's own data for the market on screen, with its time. Without data it says why. (#317)
- News: a Backdrop card on top, five tiles, the key number first and each value with its own time or date. The VIX curve drawn (9-day, 30-day,
  3-month, VVIX; normal or inverted), the next FOMC meeting with its blackout, speakers and last releases, Treasury
  auctions (coming ones, and the last result against the average of the 6 before it), the companies of 1% or more
  of either index that report next with what a 1% move is worth in NQ and ES points, and net liquidity (Fed assets
  less Treasury cash and reverse repo) with what each term added or took in the week. (#316)
- News: the actual figure beside each High- or Medium-impact US release, and how far it was from the forecast. It comes from
  Nasdaq.com's calendar and is shown only when exactly one of its rows fits the release; otherwise the row says
  why. This PC reads the hosted site's copy. (#316)
- Data health: seven rows for the sources above. (#316)
- Library: each lesson links both ways. Under the lesson: its terms in the glossary, the Explain panels that suggest
  it (each opens the panel), and for the 14 lessons that describe a formula, its section of docs/METHODOLOGY.md on
  GitHub. A test fails when a linked section is renamed or removed. (#314)
- Briefings, NY AM: the "since the close" list adds the futures' overnight high and low with its size in today's
  expected move and its times, from Yahoo's 1-minute bars that ended before the levels' own time (Yahoo runs about
  10 minutes behind, so the end time is shown). On NQ it also says that NDX and QQQ options do not trade overnight,
  so its levels and expected move are the last close's quotes until the open. The expected-move change shows its
  percent. (#313)

#### Changed
- The tab with the graded levels is now called **Alpha Ledger** (`LDGR`; it was Receipts for an evening), and its records are
  joined: one plan per session whichever option chain made it (the first full chain, Tradier, the OCC estimate), live
  before rebuilt, by a rule that never looks at the result. The headline, the Edge tests, the hit rates beside the
  levels and the Levels page's history all read it, so nothing stops at 20 Nov any more. Rebuilt plans (22 of 82) are
  counted apart. (#322)
- Alpha Ledger, Live record: every session in one strip (inside or outside the band, which chain), and one table of
  what each chain contributed, in place of three separate record cards. (#322)
- Alpha Ledger, Past levels: one drop-down of dates for the 9:30 AM New York levels. Pick a day to see NQ and ES as
  price ladders with the open, each level's first touch and what followed, and copy one or both. (#322)
- Track record and Backtesting are one tab in three parts: Live record (each session's levels graded after the close),
  Edge tests (do the levels beat random ones) and Past levels (each day's and week's 9:30 AM paste). `TRK`, `BT` and
  `PASTES` still open their part, and saved Sandbox tiles keep working. (#320, #321)

#### Fixed
- Data health: three warnings that were not problems are gone: Tradier's open interest checked late at night against the
  next day's OCC file, its chain compared with a record too old to compare, and a trade tape day that can no longer be
  fetched (still named in the details). (#323)
- `python -m gexpro backup` now includes the Tradier and OCC track records and the levels ledger; it left them out. (#323)
- Quant on a PC without a Tradier key reads the current Edge tests, not an old file. (#323)
- The log gets one line when a source does not answer, not a page of code; that was half its size. (#323)
- Tradier: a key pasted with quotes, spaces or a stray character still works and never shows in an error; a dropped
  connection is tried again, a full rate limit waits its turn, and one late expiry that does not answer no longer
  costs the whole update. (#322)
- Data health, Tradier: the completeness check no longer fails a whole chain after a big expiry, and the clock check
  allows for the server's whole-second times. (#322)
- OCC and LSE estimates: a failed download falls back to the same day's saved copy, and when LSE has not published a
  session the vols come from the option trades this PC saved from its live stream, NQ and ES. (#322)
- Data health: one dropped connection to GitHub no longer turns the cloud capture red; it is asked again first. (#322)
- History archive: days that hold the OCC estimate are counted (it stood at 20 Nov). (#322)
- Briefings: a brief written on GitHub while this PC is off showed the last close as the price (21 Dec: NQ 28,119.83
  with the futures about 110 points higher). It now shows the futures' price with its time, and picks the nearest levels
  from it; without a fresh one it says the price is the last close, and why. The same for an NQ brief written here when
  no futures price could be read. (#319, #320)
- NQ levels between the 4 PM ET close and about 6 PM ET: until Tradier posts the Nasdaq-100's close, the price is now
  Yahoo's close instead of Tradier's own estimate, which could be well off it (14 to 21 Dec). The evening brief's
  "since the close" no longer shows a move that did not happen. ES and the 9:30 plans were never affected. (#318)

### 20 Dec 2026

#### Added
- Library: a course path under the title, one step per chapter with its count read ("Volatility 2/4"; a step opens
  that chapter's next lesson), a Continue button that opens the first lesson not read yet, and the quick checks
  answered right kept in this browser beside the lessons read ("12 of 26 read · 9 of 26 quick checks right"). (#312)
- Screener, "Earnings ahead": the card says where its dates come from and when they were read. On this PC they are
  the hosted site's copy ("hosted copy, 9:45 AM ET"), because this computer never asks Nasdaq.com; the public site
  says "dates read" with its own time. (#311)
- Data health, "Check the math": the level bands are recounted too, thirteen recounts in all. Independent code
  draws the newest band row of each market again from the same saved answers and must match it. (#310)
- News: the next hedging dates above the calendar (monthly expiry, quad witching with the index rebalances, VIX
  expiry, the futures roll, the quarter-end JPMorgan collar reset), from exchange rules and the holiday calendar; point
  at one for its rule. (#307)
- Levels: why each level moved. Under every change in "What changed today" (and on the Cockpit, when you point at a
  change) a muted line splits it against the pass before into open interest, price, the ETF conversion, contracts
  in or out, and IV and time, largest first: "28,000 call gamma $0M → $2B: ETF conversion +$2B ...". The parts add up to the whole
  change; the order is fixed and stated in the help. (#306)
- Levels: each level's own record beside it in "Levels near price": "held 1 of 2" is how many of that level's first
  touches after 9:30 AM ET held, from the same study as Backtesting's Levels vs random (this PC: the Tradier record;
  the public site: the main track record, with the last session it includes). The share shows from 15 touches;
  below that, the counts only. (#305)
- Data health, "Check the math": two more independent recounts, twelve in all. The Daily Bias (live, and every
  snapshot of the last three days) and the four Cockpit gauges are each recomputed by their own code and must match
  what the page shows. (#304)

#### Changed
- Levels: the 80% bands are now version 2. The open-interest draws pair one OCC file per pair of consecutive
  sessions; weekend copies no longer count as days. QQQ and SPY options are drawn from their own quotes, which
  are most of NQ's nearest-expiry exposure. The ETF ratio range comes from the session's saved snapshots, so a
  restart no longer resets it. The band tooltip says how much of the exposure kept its IV. Older band rows stay
  as they are, and the band-width study starts again on version 2 rows (definition v2). (#310)

#### Fixed
- Roll weeks: the levels stand in prices of the contract NQ1! and ES1! show, measured on that contract's own prices. From 14 Dec to the open of 18 Dec
  they had stood about 279 NQ and 63 ES points too low on the site. (#309)

### 19 Dec 2026

#### Added
- Quant: a "Levels through the day" card. From the half-hour levels this PC saved, how often each level (zero
  gamma, the walls, the largest gamma strike) stayed within 25 NQ or 5 ES points from one half-hour to the next,
  and its median move. Beside it, at each half-hour from 9:45 AM, the model's chance that a level is reached by the
  close, against how often it was. With sample sizes; every row before 19 Dec is rebuilt from saved snapshots.
  On this PC only. The Quant definition is now v8. (#302)
- Backtesting: "Start at" half-hours on the Levels vs random card (Tradier record). The same test from 10:00 AM to
  3:00 PM ET, with that half-hour's levels and the price just before it; a level already traded that day is set
  aside. Every count has a sample size. On this PC only. (#303)
- Screener: earnings dates from two sources. Robinhood says whether the company has confirmed the date; Nasdaq.com's
  calendar is the other. A date not yet confirmed reads "est.", and when the two disagree the other date is shown
  beside it. Data health has a row for the second source. The hosted earnings were stuck since 17 Dec because
  Nasdaq.com did not answer GitHub when asked with a browser's User-Agent; it is now asked with INTRAQ's own. (#300)
- Levels: a "Recounted 10:30 AM ET: match" chip beside the as-of time when the levels come from Tradier. Every
  5 minutes in the cash session, independent code recounts the newest pass from the same raw responses; a
  difference shows "mismatch, see Data health", where a new row has the lines. On this PC only. (#298)
- Sandbox: a page where you build your own screen from the cards of the other pages. Pick any card for NQ, ES or
  both, drag tiles to swap them, drag a corner to size them (or use the keyboard), and keep up to 20 named layouts
  in this browser. Three templates are always there: NQ, ES and NQ + ES side by side. Each tile is the real card
  with its live data, help, Explain and links; tiles share one request per address, so a full screen costs no
  more than one page. Layouts export and import as text. (#297)
- Data health, "Check the math": every recount runs by itself after each cash close. (#294)

#### Changed
- Bias: charm flow is listed as context only from the 21 Dec 2026 session and no longer moves the score. It pointed
  up on 17 of 17 NQ and 16 of 17 ES sessions, so it acted as a standing Bullish tilt. The record line under the call
  now shows its 95% range and reads "No proven edge yet" until a study shows one: study bias v1 replayed every
  session from 25 Nov to 18 Dec from its 9:30 AM ET snapshot and found no factor that calls the direction better
  than chance (17 sessions a market, too few to prove anything but a large edge). (#301)

#### Fixed
- Cockpit: the replay slider stays under the pointer, and with the market closed it ends at the last bar. (#295, #296)

### 18 Dec 2026

#### Added
- With this PC off, the private repository also writes the ledger's rows and grades the session. (#288)
- Bias shows the regime by half-hour, from the levels ledger. Separate code recounts every row of the ledger and every column of the heatmap. (#287,
  #289)

#### Changed
- The product is now called INTRAQ (it was GEX PRO): the window, the website, the indicator, the Library, the
  docs and the messages. Old records keep the old name; the internal package and folder names are unchanged. (#291)
- The GitHub repositories are renamed `intraq` and `intraq-data` (were `gex-pro` and `gex-pro-data`). The public site moved
  to https://wsevwevx.github.io/intraq/; the old address no longer answers. (#293)
- Explain: one line, what it is not, one paragraph, and the rest behind More. (#282)
- Captures with this PC off read both markets at once. (#283)
- An implied vol is taken only from a quote with both sides. (#285)

#### Fixed
- Briefings read the record that is still growing, not the one that stopped on 20 Nov. A morning slept through is rebuilt from what was saved before
  the open. (#284)
- The nightly download of trades stopped at contracts that had expired; they are now counted as gone. (#281)
- Cockpit: the plan's outer zones start where the Levels page's do. (#286)

### 15 Dec 2026

#### Added
- The levels ledger on GitHub too, for the free estimate: each finished day is added once. (#276)

#### Changed
- One table says how old each number may be in each part of the day; past that, the page says it is behind. (#279)
- Live table: put/call counts every strike of the chosen expirations. (#278)

#### Fixed
- Heatmap and Cockpit: each column's levels stand at the futures ratio of their own time, never a later one. (#280)

### 14 Dec 2026

#### Added
- The levels ledger: one row for every half-hour of every day, kept for good. (#275)

#### Fixed
- Cockpit's replay: nothing after the slider's time is drawn or used, and every level is the one saved by then. (#277)
- Tradier: a dropped call is asked again instead of losing the calculation. (#269)
- Prices carry their own time, and every dash says its reason. (#271, #273)

### 13 Dec 2026

#### Changed
- Level history shows every session, each from the fullest record that has it. (#258)
- Shorter, plainer texts on Data health, Quant and the Track record. (#259, #260, #261, #262, #263)

#### Fixed
- The paste and the site put every level on the same tick; some were a quarter point apart. (#268)
- Cockpit's chart: one label per level, not a pile of tags. (#264)

### 12 Dec 2026

#### Added
- Quant, this PC only: implied against realized moves, the distribution, the odds of reaching each level, an edge lab, risk, regime and options.
  (#237, #238, #239, #240, #241, #242, #243)
- The levels from Tradier have a graded record of their own, compared with the free estimate's, and the Edge tests read it. (#250, #251)
- A test of the assumption under every level: who bought and who sold, from the morning's real trades. (#252, #254, #256)

#### Changed
- What was captured while this PC was off carries GitHub's own upload time, so a morning caught that way counts as frozen before the open. (#249,
  #253, #255)
- Settings: the chart's colours can be chosen. (#235)

#### Fixed
- Data health names its gaps, and levels that went stale in the session say so. (#236)

### 11 Dec 2026

#### Added
- Charm clock: today's options priced again at later times of the session, with nothing changing but time. (#230, #231)
- An 80% band around each level: how far it moves when open interest, implied vol and the ETF ratio move the way they have before. (#233)

#### Changed
- Cockpit: the replay slider can be dragged. (#232, #234)

### 9 Dec 2026

#### Added
- Cockpit, now the start page: the session on one screen, with the regime, the ladder of levels, the chart, what changed, gauges and a slider that
  replays the day. (#224, #225, #229)
- Settings: four looks (Holo terminal, Gamma field, σ-space, Classic), dark or light. A look changes how things are drawn, never a number. (#226,
  #227)

### 8 Dec 2026

#### Added
- The hosted copy shows the VIX against the S&P 500 over five years. (#222, #223)
- Heatmap: VWAP, with a switch. Hours in which this PC slept are filled with the hosted estimate and marked. (#206, #220, #221)

#### Changed
- NQ's levels move with the futures overnight: the close's options, priced at the futures' price. When they are held at the close instead, the page
  says why. (#208, #210)
- A contract whose own quote is unusable takes the implied vol of the other option at the same strike before the vendor's figure. (#216)

#### Fixed
- A chain that was answered after its expiry is never priced. (#201)
- Old futures prices kept from before a restart no longer hold NQ's levels at the close. (#212)

### 7 Dec 2026

#### Added
- With this PC off, the private repository reads Tradier in its place, every 15 minutes of the session, and this PC collects what it missed. (#200)
- `tools/verify_tradier.py`: the levels from Tradier's chain, recounted by separate code. (#190, #199)

#### Changed
- Each expiry is priced on its own forward price and discount rate, taken from the options themselves (put-call parity), and the ETF options are moved
  onto the same base. Tradier's chain only: the free sources have no quotes for it. (#168, #170, #192)
- Times are 12-hour everywhere a trader reads them. (#195)
- The documents are in `docs/`, with a map of every file. (#196)

#### Fixed
- Indicator: old levels never alert as current, a new paste that moves a level past the price is not a cross, and hiding a line no longer switches its
  alert off. (#191)
- Outside cash hours: NQ uses the Nasdaq-100's last close with its own time, and each implied vol is solved at the time of its quote. (#179, #180,
  #182, #186, #194)
- ES: the 0DTE levels stand in futures prices like the others. (#181)

### 6 Dec 2026

#### Added
- Levels from Tradier's full option chain, on this PC: every strike with its quotes, open interest and implied vol. When Tradier does not answer, the
  free estimate takes over and says so. Every answer is kept byte for byte. (#166)
- Each night the day's Tradier answers go to the owner's private repository and are checked there, and every option trade of the day is saved. (#167,
  #172)

#### Changed
- Expiries up to a week away are read every minute in the session, later ones every five. (#174)
- INTRAQ stays up, and this PC awake, through the night before a session. (#173, #175, #176)

### 5 Dec 2026

#### Changed
- Track record: the OCC estimate's own record is now graded on GitHub and shown on the public site too. It starts on 25 Nov 2026, from the archive's
  pre-open snapshots (labelled rebuilt, counted apart from plans frozen live), keeps each session's 09:30 paste and flags early closes. Your PC keeps a copy. (#165)

#### Fixed
- Backtesting: a study whose track record has stopped growing says "paused since <date>" (with the reason behind
  its ?) instead of a "~date" it could never reach; the Rule tester's "Have" counts the sessions it can use. (#164)

### 3 Dec 2026

#### Changed
- Indicator panel: "Day vs ±1σ" (how much of today's expected move the day's high and low have used, up and
  down) and, in the Data row, when the next paste comes ("next 12m"), or NEW PASTE READY once it is out. The
  paste carries the next slot from the market calendar (nx; paste format 6). (#162)
- Indicator: a "Next levels" row in the info panel (Compact and Full): the nearest level above and below price and how far. (#161)
- The Data chip says "OCC + LSE" on your own PC (the public site, which has no LSE data, keeps "OCC"). (#159)
- No yellow estimate banner: the tag under the price names the source and now also whether 0DTE is in. (#158)
- Today's plan lists the three levels nearest above and below the price, with their distance. (#158)
- News: a "Next up" card (the next high-impact US release, countdown, forecast and previous, today's priced-in
  move for NQ and ES) and the week's US releases at a glance. (#158)
- Data health checks the Heatmap's sources seconds after the first levels, not minutes later. (#158)

#### Fixed
- Indicator: alert cooldowns now hold on a live bar (they were reset between ticks, so a touch alert could
  repeat every bar); no "-$NaN" in the hover text when a paste has no net GEX. (#161)
- News: the week strip's release dots were invisible (zero size); they show now. (#160)
- After midnight the first expiry (today's) has no vols in the previous session's smile; the next expiry now stands
  in, so the plan and the paste keep C1-C7, P1-P7 and Ab before the open. (#158)

### 2 Dec 2026

#### Fixed
- The full ladder is back on the OCC + LSE smile chain: C1-C7, P1-P7, Ab1-Ab3, the 0DTE flip and the largest -GEX
  are in the TradingView paste and on the site again (1.0.0 still trimmed them to C1 and P1). The VIX-family fallback
  keeps only the levels that matched a full chain. (#155)
- NQ keeps its smile (and so its full ladder) in the evening: until Yahoo posts the day's VXN close, hours after
  the VIX family's, the NDX smile is moved by the VIX family's change instead of falling back to the one-vol curve.
  Data health says so. (#156)
- After a restart the app replaces the current slot's TradingView paste with its first new calculation, so an update
  never leaves the older paste on the Copy button until the next slot. (#157)

## [1.0.0] - 2026-12-02

### Changed
- The pages are back in a sidebar on the left, grouped (Market, Insight, Resources) with their icons and keys, and
  the ticker strip with both markets is back under the top bar (owner, 2 Dec 2026). (#153)
- The TradingView paste is published again: the OCC estimate (with the live smile on this PC) is pasted every 30
  minutes and at 09:45 ET like any calculation. Cboe is gone for good, so holding estimates back left the
  indicator on 16 Nov levels. The paste marks its provider and that zero gamma is an estimate. (#153)
- Data health: a row that works now is "Working" even when it has history (past days saved with gaps, past
  mornings without a GitHub save, the live stream outside the session); that history moves to the row's details.
  Real errors still show. `tools/check.py` no longer excuses an old paste. (#153)
- The zero gamma help says that today's expiring options count when the live smile is in, and how far they moved
  it on the one day measured. (#152)

## [1.0.0rc2] - 2026-12-02

### Added
- Live implied vol (this PC only): in session each strike's vol comes from today's option trades on LSE's stream,
  0DTE included. The Levels page shows "Vol live HH:MM:SS ET" and whether 0DTE is in; Data health has a stream row.
  (#133)
- Each minute's traded contracts are saved on this PC for 10 days and can be replayed; a restart in session reloads
  them. (#135, #142)
- The app keeps the PC and its screen awake from 05:00 ET to 30 minutes after the close on trading days. (#143)
- A separate track record for the OCC estimate. (#129)
- Tools: `tools/verify_livevol.py` recounts the live path independently; `tools/session_watch.py` records a session.
  (#135, #143)

### Changed
- The app keeps running from 05:00 ET to 30 minutes after the close on trading days, even with no window open; any
  stop is logged. (#140, #146)
- The morning save runs in the cloud chain, which starts its own next run; `morning.yml` is gone. (#131, #137)
- Smile rules v2: LSE's `volume_today` is no longer a filter or a weight. (#132)
- Logs are stamped in UTC. (#141)
- Local Data health keeps every row current without its page open. (#134)

### Fixed
- The Levels vol chip reads "Vol from HH:MM ET (stream quiet)" once the newest trade is 5 minutes older than the
  calculation, instead of still saying "live". (#150)
- A missed track-record day says why: the app started after the open, was not running that day, or ran without a
  usable calculation. On the main record, a day with only estimates saved says that it grades full quoted chains
  only. (#150)
- The daily expected range names its vol source and expiry behind its "?". (#150)
- `GEX_OFF_HOSTS` now keeps the app off a host for every fetch, not only the few that checked it. (#150)
- A crash inside the market worker, the live stream, keep-awake or the idle check no longer ends that thread for
  good; it is logged and retried. (#150)
- The studies and archive state files are written whole, so two requests at once cannot leave half a file. (#150)
- `tools/check.py` asks the market calendar whether futures trade (holidays included). (#150)
- On an early close (13:00) a missed NY AM briefing is no longer written after the close; the window ends at the
  session's close from the market calendar, not 16:00. (#149)
- The Live table's expiry strip keeps a week's expiry that moved to Thursday because Friday is a holiday, and marks
  the monthly that moved with it (Juneteenth, 19 Jun 2026). (#149)
- QQQ / SPY strikes now group with the nearest listed NDX / SPX strike, as documented, even one with no open
  interest. Before, only strikes with open interest counted, so a near-tie "largest +GEX" could land on another
  strike than the independent recount. (#147)
- `tools/check.py` no longer fails the site while the TradingView paste is on hold because the levels are an
  estimate. (#147)
- "ES options chain failing" from two writers sharing one temporary file. (#136, #138)
- NQ losing its smile after the close while Yahoo had not posted VXN's close. (#139)
- An old TradingView paste is labelled with its date; tabs fit a 900 px window. (#127)
- Accessibility: dialogs keep the focus; the heatmap names itself. (#122)
- A first-run crash on a clean install; the desktop shortcut finds the Desktop. (#123, #125)

### Removed
- The v2 preview. (#120)

## [1.0.0rc1] - 2026-11-29

The release candidate. 1.0.0 ships after three live sessions on this version with no open defect above "polish"
(docs/decisions/005-gex-pro-1.0.md).

### Added
- A desktop app window: `pythonw -m gexpro.window` opens GEX PRO in its own window, reuses a running copy, and stops
  the service 3 minutes after the last window closes, never mid-write. `python tools/make_shortcut.py` makes the
  desktop shortcut. START.bat still works as before. (#116)
- The morning catch-up: a morning this PC slept through is rebuilt from GitHub's save made before the open, labelled
  "rebuilt", and graded apart from live mornings. (#115)
- Math check on Data health (this PC only): one button re-derives today's levels and the smile path with code that
  shares nothing with the engine, and says "all match" or names each difference. (#117)
- About on Data health: the version and its commit, whether GitHub has a newer one, where the data lives on this PC
  (with a button to open the folder), and "Not investment advice. Levels are estimates."
- `python -m gexpro backup` and `restore`: the snapshots, both track records and the studies in one dated zip.
  A restore never overwrites a file. The local log rotates at 10 MB x 5.
- One source badge under the key price: "Estimate · OCC OI (end of day) + VIX-family vols", or "+ LSE smile (Nov 27)",
  and "Rebuilt 2:02 PM ET" on a rebuilt morning. (#118)
- On this PC only: each strike's implied vol from the previous session's smile (LSE), with its own track record.
  Study occ_lse_accuracy v3 found it closer to Cboe's closing IVs than the VIX curve (n = 13). (#99, #105, #113)
- The morning save: the OCC estimate's raw inputs are kept on GitHub before every open. (#106)
- Studies with versioned definitions and independent recounts, shown on Backtesting. (#6-#11, #76, #100-#113)
- The command bar (Ctrl+K or /), density modes, the measuring tape and the gamma field on Levels. (#49-#55)
- The history archive: daily snapshots and 1-minute bars, append-only. (#4, #5, #95)

### Changed
- The chain is OCC open interest with Yahoo's VIX-family closes (Cboe removed). Levels from it are labelled an
  estimate, and the TradingView paste stays on hold while they are. (#31, #91, #104)
- The banner names the smile when the smile made the numbers; it used to say "no skew" either way. (#118)
- The window title shows the version and the market: "GEX PRO 1.0 rc1 · NQ".
- The Meridian design: OKLCH colour tokens, 8 font sizes, a 4 px spacing scale, borderless cards, and a phone layout
  with a bottom bar and 44 px touch targets. (#32, #38-#41, #48, #60, #66, #118)
- An earlier session's reading names its day and is never shown as current. (#92, #94, #98)
- The TradingView paste every 30 minutes, plus 09:45 ET. (#23)

### Removed
- Cboe as a source (it refused automated requests from GitHub). (#91)

### Fixed
- A plan could be built from the previous morning's snapshot when this PC was off on the morning itself (the 30-hour
  window reached back a day). No published plan was affected. (#115)
- The status chip said "Data OCCLSE", an internal name. (#118)
- A newline inside a JavaScript string could blank every page; a test now checks that every script parses. (#117)
- The heatmap's blank chart, layout jumps on first load, and dozens of wording and contrast fixes from the site
  sweeps. (#12, #43-#45, #56, #59, #63, #67-#69, #73)

### Known issues
- The level colours (call wall, put wall, zero gamma), used as text, reach 3.8 to 4.4:1 contrast on raised surfaces:
  below WCAG AA's 4.5:1 for small text. They meet it on the page and cards.
- About 260 spacing values are still off the 4 px grid. A test stops the number from growing.
- The smile needs LSE's Greeks for the previous session. Without them the levels fall back to the VIX curve, and Data
  health says why.
- No real per-strike quotes: every level is an estimate from end-of-day open interest (docs/LIMITATIONS.md).
