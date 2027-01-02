# Methodology: Levels

Part of [METHODOLOGY.md](../METHODOLOGY.md), which has every heading.

## 8. Levels

| Level | Definition | Metric shown |
|---|---|---|
| Call wall | strike with max \|Σ call exposure\| in the basket | `|call exposure|` and call OI |
| Put wall | strike with max \|Σ put exposure\| | `|put exposure|` and put OI |
| Max +GEX / Max −GEX | strike with the largest positive / most negative net | net exposure |
| Concentrations | strikes with \|net\| ≥ `min_share` (4%) of Σ\|net\|, top `top_n` (6) | share |
| Near-price clusters | runs of adjacent significant strikes within ±`cluster_window_pct` (1.5%) | exposure-weighted centre |
| Expected move | S · IV_ATM · √T to the nearest expiry whose options still trade (an AM-settled monthly stops the evening before it ends), plus the ATM straddle mid when quoted. ATM: the strike of the nearest expiry closest to S that has both a call and a put with open interest and an IV (its own or borrowed, section 4b), over every root in the basket (ETF strikes in index terms, so a QQQ strike × the ratio can win over an NDXP strike; there is no straddle then, because a converted option carries no quote); IV_ATM: the mean of every IV at that strike (`gexsys/engine.py` `expected_move`) | points |
| Gamma-weighted distance | Σ\|net_k\|·\|K−S\| / Σ\|net_k\| | points |
| Near-spot concentration | gross at grouping strikes within ±1% of S, edges included / total gross | share |

Near-price clusters, gamma-weighted distance and near-spot concentration are computed and saved; no page shows them.

Walls use the magnitude of *gamma exposure*, not raw OI, and they do not depend on the sign model.
By default (`wall_side_filter=true`) the call wall is searched at or above S and the put wall at or
below S. Without the filter, deep in-the-money calls with large OI can put the "call wall" below price.
Set `"levels": {"wall_side_filter": false}` to search all strikes.

**When a wall may move** (`gexsys/steady.py`, `studies/wall_hold/v3.json`, sessions from 4 Jan 2027; the call wall, put wall and
absolute gamma strike of all expirations, and the first expiration's own two walls; NDX and SPX). Two strikes with almost the same
gamma traded places on nothing, and price going back and forth through a strike moved the wall each time. The level of the last
saved calculation of the same source stays, unless:
- price has been past it (the two walls only) in every calculation for 15 minutes, or is more than 0.25% past it: the largest
  strike on the right side takes its place. Until then the wall stands on the wrong side of price, and the page says since when;
- the largest strike is more than one listed step away (NDX 10, SPX 5) and has had more than 5% more gamma in every calculation
  for 5 minutes. Each strike's gamma is counted with its neighbours' one step away, because a QQQ or SPY strike changes index
  strike when the ratio moves a point;
- the largest strike is one step away and has been the largest in every calculation for 15 minutes. Shorter than that it is nearly
  always the same QQQ or SPY contracts in the next slot;
- that calculation is more than 2 hours old.

The waits of 15 and 5 minutes count in the cash session only, and not over a hole of more than 15 minutes between two calculations.
Outside it a wall moves at once, as in the second version (from 24 Dec 2026): the levels frozen for the 9:30 plan are made as before.

So the largest strike can have up to 5% more gamma than the one shown, each counted with its neighbours, or any amount more for as
long as it waits. The gamma and open interest given with a held level are those of the biggest strike within one step of it. The
largest strike is saved beside it (`top`), and what it waits for (`crossed`, `lead`, `beside`). Calculations saved before a rule are
never rewritten: a replay of an older session still jumps. The confidence bands (section 4f) redraw the largest strike without the
hold, so a held level can lie outside its own band.

Result: version 2 (definition SHA-256 `e986b47c`…) was chosen on 7, 14 and 15 Dec 2026; on the six test days, 16-18 and 21-23 Dec,
jumps that came back within 15 minutes had to fall by 70% in each market, and did. Version 3 was chosen on 14 to 24 Dec and
tested once, on 28 to 31 Dec: what was left had to fall by another 70% in each market, and did. That is steadiness only: it says
nothing about whether price reacts at a wall.

**When a name may move** (C1 to C7, P1 to P7 and Ab1 to Ab3 of the first expiration; `gexsys/steady.py`, `studies/name_hold/v1.json`,
sessions from 4 Jan 2027). On the day options expire, the gamma near the money swings with each few points of price, and strikes
about as strong as each other changed names again and again. In the cash session:
- each strike's share (its net gamma over the sum of all strikes' without their signs; for Ab its total gamma) is averaged over the
  session's calculations: average = the one before × e^(−minutes since ÷ 5) + now × (1 − the same), to six decimals;
- places are made from these averages as in "Ranked tags" below, but a strike that has a name goes before one that is not more than
  15% stronger, and a name goes to another place only when that one is more than 15% stronger;
- it starts from the plain pick, at the session's first calculation, with another first expiration or after 2 hours without one.

Shown with a name are the place's gamma of now and its averaged share; a place whose gamma has turned has none. A name follows a
lasting change some minutes late, and for that long another place can be stronger. The plain pick and the averages are saved with the
calculation (`names`). Tested as version 3 above, on the same days, with the same result. Zero gamma and the 0DTE flip are not held.

### Additional levels (`gexsys/extras.py`)

| Level | Definition |
|---|---|
| 0DTE / next-expiration ZG, call wall, put wall | The core definitions above, recomputed on the nearest expiration only. Labeled `0DTE` when it expires today (ET), else `next MM-DD`. When that expiration has no usable vols, the next of the first three stands in, under its own date. Its walls are held as above, from 4 Jan 2027. |
| Volume walls | The strike with the most call **volume** from S up to 5% above it, and the one with the most put volume from S down to 5% below it, over the basket. Today's volume, live from Tradier (expirations more than 7 days out up to 5 minutes old), so it moves intraday; outside RTH it is the last session's. None on the OCC chains, which have no volume. |
| OI walls | The same with raw open interest. |
| Max pain (per expiration) | argmin over that expiration's strikes K* of Σ calls OI·max(0, K*−K) + Σ puts OI·max(0, K−K*). Per expiration date: index and ETF options, AM and PM settled, together. A tie takes the lower strike. A popular statistic, not a price target. |
| Daily expected move | anchor ± S·√V, V = implied variance of one full session from w(e) = IV_atm(e)²·T(e) (T in calendar years, as the IVs are annualized). At the money: the strike nearest the price the options are quoted at, which is the reference price (section 4a), and with the market closed the last close, except for SPX options while they trade at night: their live forward (until 26 Dec 2026 the last close for them too, which read their move too large). Market closed: w of the expiration at the next session's close, with T counted from the quote time (never before the last close), since free quotes and IVs stay frozen overnight; on the OCC backup the vol curve is read at that same T. Market open: one full session of forward variance, (w(e₂) − w(e₁)) ÷ n, with e₁ < e₂ the first two session closes that have an expiration with an IV (normally today's and the next session's, n = 1) and n the sessions after e₁ through e₂ (until 13 Dec 2026, with no next-session expiration or no IV for today's, the variance from now was divided by the sessions left, which counted today's remaining hours as a whole session). Only one expiration, a second one with no more variance than the first, or nothing settling at the next close: w(first) ÷ sessions until it. OCC backup, market closed: V = VIX1D² ÷ 252, one session whatever the calendar gap (VIX1D × VXN/VIX for NDX; study weekend_move v1, `tools/stress/weekend_move.py`); without a VIX1D close, the rule above. |
| Session's expected move, as shown and saved with the plan (`gexsys/session_move.py`, from 24 Dec 2026) | One number per session, NQ and ES alike: the move from the previous cash close to this session's close. It is the median of the daily expected moves (row above, market open: forward variance from that close to the next) saved in the last 15 minutes before the previous close; none there, the last one after 9:45 AM ET; none at all, the row above as it is, marked `daily_def: now`. Only calculations whose number is that session's count: OCC + LSE, as long as it leaves today's options out, gives the one after it (23 Dec 2026: the holiday weekend's for the half day). A plan taken from the sealed 9:20 AM cloud capture gets this PC's held move. Held until this session's close, centred on the previous close. A median because NQ's quotes widen around the close. Before this, ES counted from the present minute overnight and both showed the *next* session's move in the session (23 Dec 2026). Weekly and monthly: the day's variance inside them is replaced by the held one, so a week that ends with this session is this session's move (until 26 Dec 2026 only while the market was open: outside it ES's week lost the hours that ran off and jumped back at the open). The OCC backup (`occ+vix`) has no quotes at the close, only a vol curve over calendar days, so its held move is the row above for a closed market, one session at the last close's VIX1D, and in the session the newest of those saved before the open (from 24 to 27 Dec 2026 its calendar days were held: 1.9 times one session for Mon 28 Dec, four days after the last close, and 0.8 times for Thu 24 Dec; only the public plans of 24 Dec were frozen with it, and they are never rewritten). ATM IV: the index's own options, an ETF's only without them. Recount, the week and the month too: `tools/verify_em.py`. |
| Each coming session's own move (`gexsys/extras.py` `priced_days`, from 25 Dec 2026, Tradier's chain only) | S·√(w(B) − w(A)) for two sessions in a row, A then B: the move from A's cash close to B's, 1σ. w is the total variance the index's own straddles hold at the money, from two-sided quotes alone (any open interest, no index price, no clock). Forward: the median of K + (call − put) ÷ DF over the 15 strikes where the call and the put cost most nearly the same, DF at the assumed rate. Each of the 9 strikes nearest it gives the σ√T of its straddle's mid (Black-76); the lowest two and the highest two are dropped, the rest averaged, squared (of 9 ways tried on 6 saved days, among the least noisy: read again 2 minutes later a day's price has hardly moved in nearly all cases, by several percent at worst; one or two bad quotes cannot move it). S: the reference price (section 4a) in the session, the index's last close outside it. Not the IV of the row above: that takes the strike nearest the index with open interest on both sides, which on NDX's newest expiries can lie a few percent away (7 Dec 2026). Today's own expiry, taken off in the session, needs one such strike, the others five. The session of the expected move itself shows that very number. At most 8 sessions, ending at the first without an expiration; no number where w(B) is not above w(A), or where the two days' quotes are more than 30 minutes apart. After the close it is held like the session's move: by date, the median of the calculations of the last 15 minutes. A session after a weekend or holiday carries the closed days too. What options charge, not a forecast. Shown on News. Recount: `tools/verify_em.py` (tolerance 0.5%). |
| Weekly expected move | anchor ± S·√V, V = w(this week's last expiration), never less than the daily V; during RTH today's full-session variance + w(week) − w(today). |
| Monthly expected move | As the weekly, through the next third Friday (the trading day before it when that is a holiday). |
| Expected-move anchor | Previous session close during RTH; the last close outside RTH. The bands stay fixed for the session. |
| GEX profile | Net exposure summed into equal-width bins over ±2.5% of S. The width is the one of 0.5/1/2/2.5/5/10/25/50/100/250 whose number of bins comes nearest to 40 (NDX at 28,000: 50 points, 29 bins; SPX at 7,400: 10 points, 38 bins). Scaled to −99..99 of the largest bin. |
| Absolute gamma strike | argmax over strikes of Σ\|exposure\| (calls and puts together). Independent of the sign assumption. |
| "thin" beside a C or P level (website, 23 Dec 2026) | its share is under 5% of the first expiry's strongest C or P level. Such a level rests on few contracts and can jump far between readings. A mark only: ranks, pastes and grades do not use it. In the Cockpit's ladder the share itself says it since 28 Dec. |
| Levels drawn (28 Dec 2026) | The Cockpit's chart and ladder, Director, Telescope and the Heatmap's right margin draw what the TradingView indicator draws of the first expiry: the walls, zero gamma, the 0DTE flip, C1, C2, P1, P2 and, of C3 to C7 and P3 to P7, each with 5% or more of the strongest one's share as the paste holds it, to a tenth of a percent (`thinLevels`, for a past time `gexsys/session.py` `weaker_ranks`). Ours add Ab1. The next level above and below (Cockpit, the plan, Levels near price) is always one of them. From the third rank down they are only drawn: What changed, touches, alerts, the 9:30 plan and the grades stay with the nine named ones. `tests/test_level_lines.py` and `tests/test_browser_day.py` count them again from the paste's own words. |
| By weight (Cockpit, 28 Dec 2026) | The indicator's own view and its rules, for the chart, the ladder, the map and the next levels alike (`ckWeight`, `ckRows` in `dashboard/js/cockpit-ladder.js`). A row is as heavy as its share, the percentage the paste holds (`level_shares` for a past time; saved without one: a thin line and no number): line 1 px for each 6.5% (1 to 8), larger type from 10% and again from 25%. Levels within 0.03% of the price of each other are one row, in the colour of the first of C1, P1, call wall, put wall, zero gamma, C2, P2, 0DTE flip, C3 to C7, P3 to P7; its share is the first one's that has one, and the row stands at that strike's price (29 Dec 2026; until then at the first one's, so a bar could stand up to 0.03% from its strike). A row without a share stands at its first name's price. Who joins is measured from the first one's price even when the row has moved, so no other row changes. The hover text gives every other name's own price; alerts, first touches and visits use each level's own price, never the row's. A rank under 5% of the strongest is only named on the row at its price, which gets no bar from it and does not move, or else is a tick with its name and no line. Ab1 is named only where nothing else stands. `tests/test_level_lines.py` makes the rows again by the rules it reads from the indicator's file, 400 random cases, and runs the indicator's own `joinRow` against the page on 500 more. |
| If price goes there (Cockpit, 28 Dec 2026) | The curve beside the regime: the zero-gamma search's own profile (`gamma_profile` in `gexsys/engine.py`: every contract's gamma counted again at each price, with its open interest, sign, volatility and time to expiry unchanged), in futures prices by the levels' mapping. A price between two of its 201 points is read on the straight line between them; past its ends (5% either side) nothing is said. Within 0.15% of a change of sign it says "changes sign", the engine's own limit for no clear regime. The curve at the calculation's own price is the published net gamma. Not saved for past times. `tests/test_if_price.py`. |
| Ranked tags (R: C1-C5, P1-P5, Ab1-Ab3; R0, first expiry only: C1-C7, P1-P7, Ab1-Ab3) | Strikes within 6% of the reference (R0: 3%), strongest first: C by positive net, P by negative net, Ab by total gamma. A strike within one band width (`gexsys/ladder.py` `band_width`) of a level already taken adds its exposure to that level instead of taking a rank, so a tag's value can exceed the single-strike Max ±GEX or absolute gamma strike, and Ab1 can name a different strike (`gexsys/levels.py` `ranked_levels`). R0's names are held in the cash session (above), R's are not. |

### The heatmap's colours (`gexsys/ladder.py`, `dashboard/js/heatmap.js`, 26 Dec 2026)

Every snapshot saves its net GEX per 1% move within ±4% of the price (`heat_profile`): strike by strike, those with at
least 2% of the largest one, and in rows one `band_width` high (NDX 40 points, 25 when it is below about 26,370; SPX 10),
each strike in the row whose centre is nearest. The Live table's rows (`build_ladder`, within ±3.5%) are the same ones:

```
row n = floor(K / w + 1/2)        holds the strikes from (n − ½)·w up to, not including, (n + ½)·w; its price is n·w
```

A strike halfway between two rows is always in the upper one, so with a strike every 5 points each 10-point row on the S&P 500
holds two. Until 29 Dec 2026 it went to the even row: three strikes and one in turn, and the row with the most gamma could be
another one only for that. No level, share or total of an expiration changed; at the two ends a strike halfway can now be inside
the rows or outside them. A profile made by the rule above says `half: "up"`; one saved without it
keeps its rows, and every reader and recount takes them by the old rule.
The page paints the strikes, each against the strongest one of the same moment:

```
shareₖ(t)    = |netₖ(t)| / maxⱼ |netⱼ(t)|
strengthₖ(t) = 0                               where shareₖ ≤ 0.12
             = ((shareₖ − 0.12) / 0.88)^1.2    elsewhere;  blue where netₖ > 0, orange where netₖ < 0
```

- netₖ(t) is the mean of the snapshots inside one candle, then of that candle and its nearest neighbours that have a
  snapshot (3 on each side at 1 minute, 2 at 5, 1 at 15): a few minutes each way in the session, up to an hour and a half
  overnight, when a snapshot comes every half hour. A strike that one of them left out counts as zero there.
- A strike is a line 10 (NQ) or 2.5 (ES) points high at K · factor + offset, with the mapping saved with its snapshot. One saved in
  the expiring contract's prices beside candles of the next (11 to 18 Dec 2026) has now's ratio, moved back by the interest.
  Where two lines meet the stronger one shows, never their sum.
- The hover and the bars on the right show the snapshot's own numbers, not the mean.

The colour says where the gamma is at a moment, not how much there is: the legend gives the latest strongest strike's
amount. Until 26 Dec 2026 one scale held for all days, and everything above one amount had the same full colour. On 24
Dec, a half day with options expiring at 1:00 PM ET, that was every row near the price: the session was one blue block,
although each row, recounted from the raw options, was right. Snapshots from before 26 Dec 2026 hold only the rows; they
are painted by the same rule, each row fading at its edges.

`tools/verify_heatmap.py` compares every column with its snapshot, and `tools/verify_tradier.py` the newest calculation's
rows and strikes with a recount from the raw options, within 0.5% of the largest.

### Second-order exposures (`extras.greek_exposures`)

These use the same positioning signs sᵢ as GEX, and only contracts with an IV. Their coverage of
gross GEX is reported.

| Quantity | Formula | Meaning |
|---|---|---|
| Vanna exposure | Σ sᵢ·OIᵢ·Mᵢ·vannaᵢ·S·0.01, with vanna = ∂Δ/∂σ = −e^(−qT)·φ(d1)·d2/σ | change in dealer dollar delta if implied vol rises 1 point |
| Charm exposure | Σ sᵢ·OIᵢ·Mᵢ·charmᵢ·S/365, with charm = ∂Δ/∂t (BSM with dividend q) | change in dealer dollar delta per calendar day at this moment's rate |
| Hedge flow | −(vanna exposure), −(charm exposure) | dealers trade opposite their delta change to stay hedged |
| On a 1% fall, on a 1% rise (since 27 Dec 2026) | −(D(0.99·S, 0) − D(S, 0))·S, −(D(1.01·S, 0) − D(S, 0))·S, with D(p, h) = Σ sᵢ·OIᵢ·Mᵢ·DF·c·N(d1) at the price p, h later: F = c·p on the contract's own c and DF (4a; without them (rate − q)·T and the rate), its own IV, T − h left, at least a minute | what dealers buy (+) or sell (−) over the whole move, IVs and time standing still |
| Charm to the close (since 27 Dec 2026) | −(D(S, h) − D(S, 0))·S, h = the time from now to the next cash close; not in its last 15 minutes | what they buy or sell until then because time passes, the price and the IVs standing still |

Both use the set rate and the set yield of the contract's own product, not its expiry's own forward (4a).
Both Greeks are validated against central finite differences of delta (`tests/test_pricing.py`), and the totals recounted from
Tradier's raw answers by `tools/verify_greeks.py`: a closed form, and differences of its own option price.
Both, like net GEX "per 1% move", are rates at this moment, not forecasts: an option with hours left cannot keep its
charm for a day, and gamma changes over a 1% move, sometimes its sign. The Levels page therefore shows the last two rows
(`extras.hedge_trades`), in futures contracts: until 27 Dec 2026 it showed the two rates as if they held for the whole 1%
and the whole day. A made-up case: a call 0.5% above the price, 6.5 hours left, 15% vol. Its
delta is 0.11 and its charm -0.43 a day, but it can lose no more than the 0.11.

### Reaction counts (`gexsys/session.py` `reaction_stats`)

How often price came to C1, P1, Ab1, the 0DTE flip, zero gamma and the two walls, and what it did in the hour after: the paste's `S`
(level:touches:held:median bounce) and Director's line under a level. A count of the past without a comparison, so no proof of anything.

* **Prices:** the free 5-minute futures candles, day and night, that this PC keeps (`quant/contract-bars-<M>.json`), with the source's newest
  answer over them. A candle that has not come 15 minutes after its end is made of the live feed's minutes, if it heard all five and its closes
  are the source's to within 0.03%; such ones are kept beside (`quant/own-bars-<M>.json`). The hosted build keeps none and asks for a month.
* **The level** at a candle is the one of the newest calculation saved before the candle began, in futures with the mapping saved with it.
  The calculations of the last 12 days count (the hosted site keeps 7 days of them); Director says from which day on there were
  candles too. One in another contract's prices than the candles of its time is left out: until 18 Dec 2026, 9:30 AM ET the levels
  stayed in December's prices, 1% under March's candles.
* **A touch:** the candle's range comes within 0.02% of the level, 6 candles or more after the last touch of the same level name.
* **Held:** none of the next 12 candles closes more than 0.05% beyond the level, seen from the side of the close before the touch. With
  fewer than 6 candles after it a touch is not counted yet.
* **Bounce:** how far those candles went back from the level at most, futures points; the median over the held touches.

Counted at most once an hour. Recounted, with the pastes of the two newest ledger days, by `tools/verify_greeks.py`. Until 29 Dec 2026 they
were made on Yahoo's answer of the moment alone: five dates, not 12 days, and after midnight ET that day without the evening's last hour.

### Futures-contract translation (website and indicator panel)

Dollar figures become contracts by dividing by one contract's notional, futures price × point value:
- point value is $20 for NQ, $2 for MNQ, $50 for ES and $5 for MES;
- the indicator uses `syminfo.pointvalue` of the chart, so it adapts automatically;
- example: −$1.2B per 1% ÷ (29,900 × $20) ≈ 2,000 NQ contracts per 1% move.

Zero-gamma distance in σ is (price − zero gamma) ÷ daily expected move. Under about 0.3σ, price sits
at the flip: the Bias's rule for a pivot day. The regime uses its own zone, 0.15% of the price (section 9).

### Considered and not added

A "volume-adjusted" 0DTE exposure (adding today's volume to stale open interest) was considered.
Practitioner sources agree that 0DTE positions are missing from OI, but no standard formula exists,
and volume cannot tell opening trades from closing ones. An invented adjustment would look precise
without being reliable, so the 0DTE levels stay OI-based and are labeled as such.
