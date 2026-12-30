# TradingView setup and validation

> **Checked in TradingView on 27 Dec 2026.** `pine/nq_es_gex_levels.pine` (Pine v6) shows no error and no warning in the Pine
> Editor. A copy without its comments ran on TradingView's own NQ prices, each of its lines at the price recounted from the
> paste. Not checked: how the words fall on a signed-in chart, and a live cash session. Run the checklist below before you
> rely on it.

## Install

1. Open TradingView and load an NQ, MNQ, ES or MES chart. Continuous contracts such as
   `CME_MINI:NQ1!` work, and so do specific months such as `CME_MINI:NQZ2026`.
2. Open **Pine Editor**, choose **New → Indicator**, and replace the contents with
   `pine/nq_es_gex_levels.pine`.
3. **Save**, then **Add to chart**.
4. On the INTRAQ website (hosted, or START.bat's http://127.0.0.1:8765) click **Copy for TradingView**. One
   paste serves both NQ and ES charts: the indicator picks its own market. A new paste is published every
   30 minutes, and at 9:45 AM ET, while the futures trade.
5. In the indicator settings, paste the whole `GEX1;...` text into **Levels payload**.
6. Give the words room: the default view writes right of the last bar, about 450 pixels wide. In the chart's settings
   (Canvas, Margins) set the right margin to about 75 bars, or drag the chart to the left.
7. After pasting newer code over an older version: if the chart still shows the old look, open the settings, choose
   **Defaults → Reset settings**, and paste the levels again.

## Mapping modes

| Mode | Use when | Behaviour |
|---|---|---|
| Live reference (default) | NDX/SPX/QQQ/SPY sources | Reads `tv=` from the payload (for example `NASDAQ:NDX`) through `request.security`. Ratio = chart close / reference close on bars where both trade. Outside cash hours the last factor is **held**, and the dashboard says so. |
| Snapshot factor | Service had a futures price | Uses `fac`/`off` from the payload. If the service had no futures reference, the dashboard shows UNAVAILABLE. |
| None | Chart is the options underlying itself | Draws raw strikes. |

Futures-options payloads (`map=identity`) are drawn as-is.

The chart needs data for the reference symbol. Index data (NDX, SPX) and real-time CME data may
need TradingView exchange add-ons. Without them, quotes are delayed.

## What you will see

### Settings

Everything is on the **Inputs** tab, in eight numbered groups. The first is all a new chart needs: the paste, the view, how
many earlier sessions show their 9:30 levels. The others have one row per level type: an on/off switch and a
colour swatch, plus line style and thickness for the four key levels (zero gamma, call wall, put wall, absolute
gamma). The style works in every view; By weight takes the thickness from the level's share. The other level types use fixed
styles: IV bands dashed, the rest solid (the 0DTE flip is dashed; By weight gives it zero gamma's style). A setting that does
nothing in the chosen view is greyed out. The dialog's separate Style tab has nothing to change.

Fixed, no longer settings (2026-11-10): levels within 0.03% of each other merge; confluence dots count levels
within 0.10%; the weakest ranked line is 85% opaque; an update is STALE after 90 minutes; a level more than 8%
from price has no line; a paste with two sources draws extra levels and the profile from the first (By weight: only the
first source).

| Group | Contents |
|---|---|
| 1 - Levels | Levels payload, price mapping, View (By weight / Minimal / Standard / Full); for By weight: earlier 9:30 levels (on/off, 0 to 5 sessions), extra levels (off), bars on your screen, the heaviest line |
| 2 - Key levels | Zero gamma, call wall, put wall, absolute gamma (on/off, colour, style, width each); ranked levels (on/off, ranked from, call and put levels, absolute-gamma levels); largest ±GEX strikes (on/off) |
| 3 - More levels | 0DTE levels, volume walls, OI walls, max pain, IV range bands (on/off + colour each), max-pain expirations, IV bands (day / day + week / day + week + month), ±2σ |
| 4 - Lines & labels | Where lines start (set by the view / across the chart / session open / full chart / right of price), labels (short / full / off), label size, label background (the plate behind each label), label offset, gamma-zone column, levels at the open, past sessions |
| 5 - GEX profile | On/off, width, gap, opacity |
| 6 - Info panel | On/off, detail, position, text size |
| 7 - Alerts | Approach (ticks), wall cross, zero-gamma cross, stale update, cooldown, touch of C1 / P1 / Ab1, gamma zone change, IV band touch, the heaviest line (off) |
| 8 - Advanced | Reference symbol override, manual levels |

### On the chart: By weight (the default view)

* **A level is as heavy as its share of the modeled gamma**: the first expiry's, strikes nearby included, the same shares as on
  the website. Its line is one pixel thick for every 6.5% (50% is 8 px, 20% is 3 px, anything small 1 px), its price is larger
  from 10% and again from 25%, and beside it stand the percentage and a bar, one block for every 3% (for more when one level
  holds over 45%, so that its bar stays left of the price scale). A name too long to leave the bar its room is written shorter:
  first without what price did at the heaviest line, then in letters (`C1, CW, HV`); after that all bars get shorter. The
  hover text has all of it. You see which line holds something before you read a number.
* **The price comes first, in the level's colour, then who stands there**: `29,900 Call wall, C2`. Two levels within 0.03% of
  each other are one line with both names. It stands at the strike whose share the bar shows, and where another name on it has
  a price of its own, the hover text says which. Alerts go by each level's own price.
  Blue is calls, orange is puts, grey is where gamma changes sign. The bar has the
  colour of the side whose gamma it counts, so a put wall on a call level has a blue bar. Hover any of it for the exact
  share, the level's record and the time of the levels.
* **Zero gamma and the 0DTE flip are dashed and have no bar**: the modeled gamma changes sign there, they hold none of their
  own. A wall where no ranked level stands is a thin solid line without a bar.
* **Levels with next to nothing** (under a twentieth of the strongest one's share) are no line. Each is a small tick beside the
  last bar, and one line at the foot of the screen names them: `C6, C7, P1 to P7: under 3% each, not drawn`. Hover it for
  their prices and shares. Where one stands on another level's line it is named there, without a bar: `29,500 Put wall, P1`. The foot
  also says when there is no zero gamma or flip near price.
* **Levels off the screen** are named in the corners: `↑ 30,000 C4 8%` top right, `↓` bottom right. The script takes
  the price range of the last 170 bars for the screen: what a 1920 px wide TradingView shows at its normal zoom with the
  watchlist open. Without the watchlist it is 220. Set **Bars on your screen** to about what your chart shows: set too high,
  a level just off the screen is not named there; too low, one on the screen is named twice.
* **Top right**: the regime, then which levels these are: `levels of 12:30 PM ET, a new paste is ready`. Old levels say so
  there in yellow and beside every name (`C1 (old)`), and a backtest carries its day (`C1 (12/23)`).
* Words that would print over each other move apart, each tied to its line by a thin leader.
* **Earlier 9:30 levels** (on, 3 sessions): where C1, P1, the two walls and the 0DTE flip stood at the 9:30 AM ET open of the
  sessions before, from the plans the Alpha Ledger grades. Faint dotted lines across that session's own bars, without words:
  hover a line's middle or right end for the day, the name and the price. They stop at that day's close, because the
  expiry they come from was gone by then. The futures price is the one of that open: the ratio is frozen with the plan. A
  plan without a flip shows its zero gamma. Where today's C1, P1 or flip has moved since 9:30, the same kind of line marks
  where it stood. They come in the paste (fields `HO` and `fo`); an older paste has none. Not on daily or higher charts.
* **The heaviest line** (on): the strike with the most modeled net gamma of all expiries of the next 45 days, the one the Cockpit
  names. Its row also says what price did there, by the rule of INTRAQ's level watch on 1-minute candles: `27,900 Heaviest line, turned
  2:10 PM`. *Reached*: price came to it. *Through*: more than 5% of the day's expected move beyond it. *Turned*: a quarter of that
  move back. Hover it for the prices at which each counts. It is a place to look, no signal: whether price turns there more often than
  elsewhere is what a trial counts from 30 Dec 2026. It comes in the paste (field `HV`), only in pastes made on this PC from the full
  chain. The visits need an intraday chart from 1 minute up.
* **Extra levels** (off) adds today's ±1σ IV range, absolute gamma and the first expiry's own walls as light lines without a
  bar. Volume walls, OI walls, max pain, the largest ±GEX strikes, the GEX profile and your own levels work here too, each
  with its own switch.
* **Its settings**: every level's switch and colour, line style, where lines start (**Right of price** keeps the candles free),
  label size, offset and rounding work as in the other views. **Labels: Short** writes `CW, C2` for `Call wall, C2`, which
  needs less room; **Off** leaves only the lines. With the panel in another corner than the top right, the words near the top
  stay at their lines.
* Not in this view: tags, gamma zones, the pressure meter, Ab1 to Ab3, the closing levels of past sessions. The alerts are the
  same in every view.

### On the chart: Minimal, Standard and Full

* **Lines** run across the chart's history and on past the current bar to the zone column by default
  ("Across the chart, end at price"), with the level's price written on top of the line where it ends (plain
  digits, e.g. `29885`). The zone column starts 11 bars right of price and the tags 16 bars right ("Label
  offset"), so the last candles stay clear; with the GEX profile on, everything starts at "Profile gap"
  (13 bars). Other choices: from the session open, the full chart, or right
  of price only. Key levels and max pain are 2 px, others 1 px. The GEX profile is off by default.
* **Colours, style and width**: every level type has its colour in settings; the four key levels also have line
  style and thickness, picked from drawn previews: `────` solid, `╌╌╌╌` dashed, `┈┈┈┈` dotted; `───` 1 px up to
  `███` 4 px. The defaults follow one visual system, the same colours as the website:

  | | Meaning |
  |---|---|
  | **Colour** | blue = calls / positive gamma; orange = puts / negative gamma; grey = zero gamma; white = absolute gamma; gold = max pain; green = volume walls; violet = OI walls; slate = IV bands |
  | **Weight** | heavy (2 px) = zero gamma, call wall, put wall; regular (1 px) = ranked levels, absolute gamma, first-expiry levels (ranks from the third down a little fainter); light (1 px, faded) = IV bands, volume / OI walls, max pain, largest +/- GEX |
  | **Style** | solid = a strike level in force now; dashed = a computed estimate (zero gamma, IV bands); dotted = where a level stood earlier (the 9:30 open, past sessions, backtest days) |
  | **Labels** | `NAME  price`, plus the distance from price where the label is not on its own line; every label sits on a plate, so its colour reads the same on any chart background |

  On a light chart, a colour left at its default switches to the website's light-theme shade (a colour you picked
  stays as picked); a mid-grey chart counts as dark. Largest +/- GEX, volume walls and max pain are off by default
  (the ranked levels cover them).
* **Tags + hover info** (the default label style): each level gets a short tag right of price with a
  strength bar, e.g. `━━━━ C1  Ab2`. Ranked levels: `C1`-`C7` (most positive net GEX), `P1`-`P7` (most
  negative net GEX), `Ab1`-`Ab3` (most total gamma). **Ranked from** picks their source. *First expiry*
  means today's expiring options (the next expiry when none expire today): their gamma sits close to
  price, so many nearby levels for intraday trading. *index + ETF* (default) ranks both chains together on
  the index grid: NDX with QQQ (neighbouring strikes folded 40 points apart), SPX with SPY (10 points).
  *ETF only* draws QQQ / SPY strikes alone (QQQ's are about 41 NQ points apart); *All expirations* ranks
  every expiry out to 45 days (fewer, bigger levels further out). The hover header names the chain, e.g. `NDX + QQQ · first expiry 0DTE`.
  The bar's length is the level's share of gamma, relative to the strongest. `••` dots mark confluence
  (that many levels at or within 0.10% of the price).
* **Hover a tag** for its analysis, laid out like this: the expiry it comes from; the price and its
  distance from price; how many levels sit within 0.1% of it; each level stacked there with its rank and
  meaning; the **zone context**; and the regime, data age and how to refresh. Zones, measured from the
  gamma flip and the ranked levels: *Positive Gamma Zone* (flip to C1: modeled hedging leans against moves),
  *Positive Gamma Extension Zone* (C1 to the next call level up), *Negative Gamma
  Zone* (P1 to the flip: modeled hedging follows moves) and *Negative Gamma Extension Zone* (P1 to the
  next put level down). A level on a zone edge says it is a boundary between two zones. "Shade gamma zones"
  draws them as a narrow column right of the last bar. For C1, P1, Ab1, the 0DTE flip, ZG, CW and PW the box
  opens with its record, e.g. `held 7 of 10 recent touches (70%), too few to rely on, median bounce 18 pts` (held = no
  close beyond the level within an hour; under 20 touches it says too few, under 3 it shows no rate). A count of the
  past, not compared with ordinary prices, so not proof that a level works.
* **Tag colours:** each name in a tag has its level's colour (C and CW blue, P and PW orange, Ab white, ZG grey,
  IV bands slate), on a dark plate, with the strength bar drawn as a slim line before them. Tags too close together
  to print apart sit side by side instead of on top of each other; the later one carries its own price.
* **View** (in the first group): **Standard** draws every level switched on, and lists any level
  further than 1.5 daily expected moves from price in a small marker above or below (`↑ CW  29,104  +1,070`)
  instead of drawing it; it comes back as a line when price approaches. **Full** draws everything at any distance,
  plus the weekly / monthly and ±2σ IV bands and every past session set. **Minimal** shows the regime panel and
  only the three gamma levels nearest price. Alerts are the same in every view.
* **Levels at the 9:30 open:** when C1, P1, Ab1 or the gamma flip has moved since the cash open, a faint dotted
  line marks where it stood at 9:30 ("C1 open  29,800"), so you can see how the map has shifted.
* **Backtesting an earlier day:** the website's **Alpha Ledger** page, **Past levels**, lists the 9:30 paste of every
  past session. Paste one into **Levels payload** and scroll back to that day: the panel's Data row reads
  `Backtest 11/04 9:30`, nothing is marked stale and alerts stay off. **Whole weeks** copies a week at once: each
  day's zero gamma, walls, abs gamma and top three call / put levels are drawn across that day's 9:30-16:00 ET
  session only, and the Data row reads `Backtest week 11/02-11/06`. Click Copy for TradingView to return to live
  levels. During Bar Replay, a paste from a later day than the replayed bar reads `NEWER THAN CHART`.
* **Past sessions' levels** (Standard shows the last session; Full as many as set, up to 5; 0 = off): zero gamma and the call and put walls at the close
  of each earlier session, as faint dotted lines across that day's 9:30-16:00 ET session ("CW at close 29,793"): known only at that close, not
  during the day. They come in the paste (field `H`) and are converted with the ratio the chart itself had that day, or
  today's when the chart does not reach back that far.
* **Pressure** (info panel): a small five-block meter, e.g. `▰▰▰▱▱ Against moves`. Above the gamma flip modeled dealer
  hedging leans against moves, below it follows them; each block is 0.2 daily expected moves from the flip, and within 0.1
  it reads Neutral. It is an estimate from price and the flip, not measured flow.
* **Merged levels:** levels within 0.03% of each other (about 9 NQ / 2 ES points) share one line and one tag,
  e.g. P1 from QQQ and the put wall from NDX converting 3 points apart.
* **Labels** ("Short" / "Full") sit right of the GEX profile on a dark pill: short code plus price with separators,
  e.g. `CW  29,883.25`. Codes: `ZG`, `CW`, `PW`, `+GEX`, `-GEX`, `+G 12%`, `0D ZG` / `0D CW` / `0D PW`,
  `VOL C` / `VOL P`, `OI C` / `OI P`, `MP 10-21`, IV bands `D+1σ` / `D-1σ` / `D+2σ` / `D-2σ` (`W` week, `M` month).
* **IV range bands:** the range implied volatility prices in, from the previous close (the last close outside
  cash hours): ±1σ (about 68% of the time price ends inside) and ±2σ (about 95%), for today's session, through
  this week's last expiry and through the monthly (third Friday). Each horizon uses its own expiry's
  at-the-money IV (calls and puts at the same strike). Day and week are on by default, month off; weekly and
  monthly are slightly lighter, 2σ dashed. Hover a band for its IV, expiry and points.
  "Full" spells them out.
* **Shared prices:** levels at the same price share one line, e.g. `CW · +GEX  29,883.25`.
* **Source names** appear in labels only when two sources are drawn. `STALE` is added once the update
  is older than 90 minutes (about three missed pastes).
* **Safety:** a level more than 8% from price is skipped, not drawn (By weight names it in the corner, without a line).
* **GEX profile**: boxes right of the last bar, one per price bin. Positive exposure extends right of
  the centre line, negative extends left.
* **Info panel** (top right by default): one column per source, headed with the source and its options
  (e.g. `CBOE NDX`). Settings under **6 - Info panel**:
  - **Show panel**: off hides it completely; the levels stay on the chart.
  - **Detail**:
    - **Minimal:** regime, zero gamma, data.
    - **Compact** (the default): adds the call and put walls.
    - **Full:** adds net GEX, hedging per 1% (in contracts of your chart), charm flow per day, absolute
      gamma, ±GEX strikes, 0DTE levels, volume walls, max pain, expected move and mapping.

    The zero-gamma row also shows its distance in daily expected moves, e.g. `(0.2σ)`.
  - **Position** and **Text size**.

  Level rows show the price and its distance from the last close in points (`29883.25  +186`).
  The **Data** row reads like `DL 12m`: delayed quotes, snapshot 12 minutes old. It adds **STALE**
  when old, and **CUT OFF** when a payload lacks its `END` marker (TradingView shortened the paste;
  copy one market only: type `COPYNQ` or `COPYES` in the website's command box).
* Nothing is drawn if:
  - the paste has no levels for this chart's market: the panel reads `no NQ levels` and `Pasted: ES (this chart
    is NQ)`; a paste it cannot read at all reads `paste not recognised`;
  - the index price the levels were made at, converted to this chart, is more than 8% from price, which almost always means
    the mapping is wrong: the panel says **BLOCKED** (By weight: `levels not drawn: they do not fit this chart's price`).
* Two copies of the same market's paste in the box (an old one left behind) draw once, from the newer.

## Repainting and execution model

* GEX levels are drawn on the last bar only, as horizontal lines. They are not plotted
  historically, because the snapshot says nothing about past bars. There is no history to repaint.
* The live mapping factor uses `request.security(..., lookahead_off, gaps_on)` on the chart
  timeframe. On the real-time bar the factor updates intrabar.
* The indicator draws options levels only. It has no price-action or ICT tools.

## Alerts

* Create an alert on the indicator and choose **"Any alert() function call"**. That gives the
  approach, wall-cross, zero-gamma-cross, stale-snapshot, C1 / P1 / Ab1 touch, gamma-zone change and IV-band
  touch alerts, each with a per-type cooldown,
  on real-time bars only. **An alert keeps the paste it was created with**: after pasting a new update, delete the
  alert and create it again. An alert whose levels have gone stale says so once.
* Two `alertcondition`s are also available: zero-gamma cross and wall cross.
* Webhooks: TradingView can POST alert messages to a URL on plans that support it. **Alerts can be
  delayed, missed, duplicated, or triggered by changing conditions. They are informational and
  place no orders.**
* Level-shift and regime-change alerts between snapshots come from the **service**: a log line,
  plus a POST to `GEX_ALERT_WEBHOOK_URL` if you set one.

## Manual validation checklist

Record pass/fail for each item. Items that read a row of the panel (Data, Mapping) need View on Standard.

1. The script compiles in the Pine Editor with no errors. Note any warnings.
2. With an empty payload, the panel shows "no payload" (By weight: "no levels yet") and no lines are drawn; with random text,
   "paste not recognised". Turning off "Show panel" hides the panel completely.
3. Paste the output of `python -m gexsys demo --market NQ` onto an NQ1! chart:
   - the Data row starts with "SYN";
   - lines are drawn (or BLOCKED appears if the synthetic prices sit more than 8% from the real NQ
     price, which is the safety check working);
   - the label prices equal payload price × mapping factor, rounded to 0.25.
4. Paste an NQ-only payload on an ES chart. Expect `no ES levels`, `Pasted: NQ (this chart is ES)` and no lines.
5. Switch Mapping to "Snapshot factor" with a payload that has `fac=0`. Expect the Mapping row (Detail: Full) to
   read UNAVAILABLE and no lines.
6. Watch the mapping row cross 09:30 and 16:00 ET. It should read `live …` in RTH and `held …`
   outside RTH.
7. With every module on, nothing disappears: the worst case is about 140 lines and 150 labels, under the script's
   limit of 500 each (TradingView silently deletes the oldest past it).
8. Change the timeframe (1s, 1m, 5m, 1h, D) and try a tick chart. The levels stay the same, the factor stays
   consistent, and lines and labels sit right of price.
9. Run Bar Replay with today's paste: the Data row adds `NEWER THAN CHART`. With a Past levels paste of the
   replayed day it does not.
10. Copy a whole week from Alpha Ledger, Past levels onto NQ1!: each day's levels sit only over that day's session.
11. Set alerts and let a real-time approach or cross happen. Exactly one alert fires per cooldown
    window.
12. Leave a paste un-updated for 90 minutes while the futures trade: the Data row reads `STALE` and the stale
    alert fires.
13. Check MNQ and MES charts. Tick distances use a 0.25 tick.
14. By weight, on a dark and a light chart: the names stand right of their prices and the percentages and bars in a column,
    whatever the size of the price; no words over candles or over each other; the corners hold the regime, the levels off the
    screen and the ones without a line.
15. By weight on a 5-minute chart with a few sessions in sight: each earlier session has its faint dotted 9:30 levels over its own
    bars, and the box on hover names the day, the level and the price.
