# User guide

For the trader. Nothing here needs the code. Times are New York (ET); subtract one hour for Central.

[Start it](#start-it) · [A trading day](#a-trading-day-by-the-clock) · [The levels](#the-levels) ·
[The pages](#which-page-answers-what) · [Keys](#keys-and-commands) · [TradingView](#the-paste-for-tradingview) ·
[Alerts](#alerts) · [Where the numbers come from](#where-the-numbers-come-from) ·
[When something looks wrong](#when-something-looks-wrong) · [Your data](#your-data)

## Start it

- **From the shortcut.** `python tools/make_shortcut.py` puts INTRAQ on the desktop; it opens in its own window. A copy
  of the shortcut in Windows' Startup folder (press Win+R, type `shell:startup`) starts it when you sign in.
  INTRAQ's own window opens without browser add-ons and without the browser's sync.
- **From `START.bat`.** The same app, in your browser at http://127.0.0.1:8765, with a black window that must stay open.
- **Without this PC.** https://wsevwevx.github.io/intraq/ is a copy GitHub builds from free data. It has no Tradier
  chain, no live futures price, and no Quant or Pro strategies page ([the differences](HOSTING.md#differences-from-the-local-version-startbat)).

Only one copy runs at a time; a second one says `INTRAQ is ALREADY RUNNING` and stops.

**When it stops.** With no window open it keeps running from 5:00 AM to 30 minutes after the close on trading days, and
through any night before one. At other times it stops 3 minutes after the last window closes.

**On trading days, keep the PC plugged in and the lid open.** INTRAQ keeps it from falling asleep while it runs, but
cannot wake it. A morning it misses is rebuilt later, only from data saved before that open, and is marked "Rebuilt".

## A trading day, by the clock

| ET | What INTRAQ does by itself |
|---|---|
| 6:00 PM the evening before | the futures session starts; "What changed" starts counting from here |
| 7:00 PM | the Asia briefing |
| 6:30 AM | the new open interest arrives (yesterday's positions, counted overnight) and the levels are made again |
| 9:00 AM | the morning briefing |
| **9:30 AM** | the open. The last calculation before it becomes **today's plan**: frozen, never changed, graded after the close |
| 9:45 AM | an extra paste, 15 minutes into the session |
| every 30 minutes | a new paste for TradingView, all day and night while the futures trade |
| after the close | the plan is graded, the numbers are recounted by separate code, the session is archived |
| after the week's last close | the weekly recap |

In the cash session the levels are calculated about once a minute. An early close or a holiday moves all of this by
itself.

## The levels

Every level is a model: public open interest times an assumed dealer side. It says where hedging would be largest if
the assumption holds, not what dealers are doing. [What that means](LIMITATIONS.md).

| Level | What it is |
|---|---|
| **Regime** | Positive gamma: modeled hedging leans against moves. Negative: it follows them. "No clear regime" when five guesses about the dealers' side don't agree |
| **ZG**, zero gamma | the price where the regime would flip |
| **CW**, call wall | the strike with the most call gamma, at or above price |
| **PW**, put wall | the strike with the most put gamma, at or below price |
| **C1, C2 …** | the strikes with the most positive gamma in the first expiry (today's, when one expires today) |
| **P1, P2 …** | the same, most negative |
| **Ab1** | the strike with the most gamma in total, calls and puts together |
| **0DTE flip** | zero gamma of today's expiring options alone |
| **Expected range** | what options charge for the day, one standard deviation either side of the last close. About two closes in three should land inside |

Levels come from index options and are shown in futures prices, at the ratio between the two over the last 15 minutes
both traded. The 9:30 plan keeps the ratio it had at the open.

Every **?** on a card says what the card shows, what it is not, and what to watch for, with today's numbers.

## Which page answers what

**Where will price react?**
- **Cockpit** (the start page): regime, zero gamma, the expected range, the next level each way, a map of today's gamma,
  every level as a ladder with its first touch, the chart, and what changed. `F` keeps the essentials, `M` puts NQ and
  ES side by side. A slider plays the day back. Bubbles mark each level that price came to: how much
  traded there and how it ended. With your own free moomoo login (**Settings**, Level 2) the orders waiting in QQQ or SPY
  stand beside the price, round each bubble and in the ladder. `V` goes to **Auction**: value area, first hour, volume by
  price and heavy trading at new lows and highs, from the futures' own trades. Then to **Tandem**: NQ and ES on one clock, as candles or as lines, each
  as a share of its own expected move from the open, with a mark where only one makes a new high or low and its estimated CVD did not follow. `Play` runs the session as a film.
- **Levels**: today's plan in words, the level map, the list, gamma by price and by expiry, and how past sessions
  traded around their levels.
- **Live table**: gamma, delta, open interest and volume strike by strike, for the expirations you pick.
- **Heatmap**: candles over the gamma at each price, through the day.

**What regime are we in?**
- The strip under the search bar, for both markets, on every page.
- **Bias**: the day type and the factors behind it, the range to the close, the regime by half-hour for the last five
  days. Its direction call has not been shown to beat a coin, and the page says so.

**What just changed?**
- "What changed" on the Cockpit and on Levels: each move with its time and its cause (price, open interest, implied
  vol and time, the ETF's ratio, contracts in or out).

**Can I trust it?**
- **Alpha Ledger**: *Live record* grades every session's plan against what the market did. *Edge tests* asks whether the
  levels beat random ones. *Past levels* has the 9:30 levels of any past day, ready to paste.
- **Data health**: every source, when it last worked, and why it failed.

**What else moves the market today?**
- **News** (calendar, what options charge for the coming sessions, Trump's posts, the Fed, auctions), **Screener** (the
  stocks that move the index, and their earnings), **Briefings** (before New York, before Asia, and the week).

**And:** **Quant** (chances of touching each level, option trades, volatility; this PC only), **Pro strategies** (price at the
heaviest strikes, no edge found so far; this PC only), **Sandbox** (your own
screen, built from any card), **Indicator** (the TradingView script), **Library** (27 short lessons), **Glossary** (87
words), **Settings** (alerts, look, colours, level 2).

## Keys and commands

| Key | Does |
|---|---|
| `/` or `Ctrl K` | search: a page, a level, a word, a command |
| `1` … `9`, `0` | Levels, Live table, Heatmap, Screener, Bias, Alpha Ledger, Briefings, News, Indicator, Library |
| `N`, `E` | NQ, ES |
| `X` | explain this page |
| `C` | copy the paste for TradingView |
| `T`, `D` | light or dark, notes under the numbers |
| `F`, `M`, `V` | on the Cockpit: focus, NQ and ES side by side, the next chart view (Director, price chart, Telescope, Auction, Tandem) |
| `?` | this list |

In the search bar, `CW`, `ZG` or `C1` shows today's price of that level. `COPYNQ` and `COPYES` copy one market,
`GLANCE`, `WORK` and `STUDY` show less or more on Levels, `ALERTS` opens the alerts, `PASTES` the past levels.

## The paste for TradingView

1. Once: put the script on your chart ([how](TRADINGVIEW_SETUP.md#install)). The **Indicator** page always has the
   current one.
2. Press **Copy for TradingView** (or `C`).
3. In the indicator's settings, click into **Levels payload**, press `Ctrl A`, `Ctrl V`, then OK.

One paste serves NQ and ES charts. Between pastes the indicator keeps converting the levels to your live futures price;
after 90 minutes, when a newer paste exists, it says that they are old. TradingView cannot fetch the levels by itself,
so the paste is needed.

A new paste comes at :00 and :30, and at 9:45 AM, from Sunday 6:00 PM to Friday 5:00 PM; none in the daily break from
5:00 to 6:00 PM or while the futures are shut. Windows shows a notification with each one. To change the times or turn
the notification off, edit `"publish"` in `configs/free_nq.json` and `configs/free_es.json` (`times_et`, `all_day`,
`desktop_notify`) and start INTRAQ again.

## Alerts

**Settings**, Alerts: a sound and a pop-up, each with its own switch, for a regime change, price reaching a level or
(this PC only) the heaviest line, big US news in 5 minutes, and levels that stop updating. All are off until you switch
them on. They work while INTRAQ is open; after a start, click once in the page so the browser may play sound. **Try** plays each one.

## Where the numbers come from

The line under the price on Levels names the source:

| It says | It means |
|---|---|
| `Tradier full chain (this PC) · quotes real-time` | every quoted contract from your Tradier account, read-only. The usual one on this PC |
| `… quotes outside cash hours` | the same chain; index options quote in the cash session |
| `Estimate · OCC OI (end of day) + LSE live smile (10:42:05 AM ET)` | the backup, with each strike's vol from today's option trades (this PC, with an LSE key) |
| `Estimate · … + LSE smile (Dec 23)` | the backup, with the vols of that session |
| `Estimate · … + VIX-family vols` | free data only: one vol per expiry. The hosted site's |
| `Rebuilt 2:02 PM ET` | made later, from data saved before that morning's open |

Open interest is counted once a day in every source. Positions opened today are invisible until tomorrow, 0DTE ones too.

The futures price is about 10 minutes old on the hosted copy. On this PC it is live (with an LSE key), a few ticks off the
exchange's at most times, and says when it is only an estimate. Read the levels here and the price on your chart.

A **level bubble** is one visit of price to a level (command `BUBBLES` switches them off and on; this PC only):

| You see | It means |
|---|---|
| a full disc | price turned back there |
| a hollow disc | price went through |
| a dashed edge | not decided yet |
| its size and number, `3.6x` | what traded at the level against the usual for that time of day |
| a small dot on the level | under 2x the usual, or the usual is not known; point at it for its ring and numbers |
| the ring round it | how much of what waited there is still there |
| an empty ring at the right edge | price is not there yet: the orders waiting at the nearest level above and below, against the usual |

So a big disc with a full ring: much traded and the orders are still there. A big disc with an empty ring: they were traded away. A dot with an
empty ring: they were pulled. No ring: the orders are not known. Point at a bubble for its numbers, or press `B` for the newest one. It says what happened, not what comes next.

The rings and the bars at the right edge need your moomoo login. They are orders waiting in QQQ (for NQ) and SPY (for ES) on two exchanges, not the
futures' own book. Orders are often pulled before price gets there, and no level uses them. The app watches them from half an hour before the open
to the close while it runs, and forgets them when it closes.

## When something looks wrong

1. Open **Data health**. Red means a source failed and says why; its page keeps the last good copy, with its time.
2. **Math check**, on the same page, recounts today's numbers with separate code. It runs by itself after every close.
3. **About**, on the same page, says which version runs and whether GitHub has a newer one. INTRAQ never updates itself:
   `git pull` in its folder, then start it again.
4. [Troubleshooting](TROUBLESHOOTING.md) lists the messages and what to do about each.

## Your data

Everything INTRAQ keeps is in `%LOCALAPPDATA%\gexsys` on this PC: the saved calculations, the record, the studies, logs.

```powershell
python -m gexpro backup
```

makes a zip of what is worth keeping, in the `backups` folder there (`--out D:\` puts it on another drive). Your keys and logins are never
in it: they are small files in your user folder (`.tradier_key`, `.lse_key`, `.moomoo_login`).

**The zip is private.** It holds data that may not be passed on, such as the levels of your Tradier chains. Keep it on a drive of your own,
not in a shared folder, a mail or this project's folder.

```powershell
python -m gexpro restore C:\path\to\the.zip
```

puts it back. It never overwrites a file that is there.

*Not investment advice. Levels are estimates.*
