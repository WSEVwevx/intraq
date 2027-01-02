# Methodology: The regime, and what changed

Part of [METHODOLOGY.md](../METHODOLOGY.md), which has every heading.

## 9. Regime

The regime is `INDETERMINATE` when either:
- \|net\| / gross < `regime_band` (5%), or
- S is within `zero_gamma_band_pct` (0.15%) of the zero-gamma estimate.

Otherwise the engine's side is `POSITIVE` or `NEGATIVE` by the sign of net.

**The five guesses** (`gexsys/regime.py`, `studies/regime_vote/v1.json`, from 24 Dec 2026). The sign of net rests on a guess:
dealers own every call (C) and are short every put (P). A side is named only when it survives four others: calls count
25% less (0.75C − P), puts count 25% less (C − 0.75P), without the options that expire today, without the ETF's options. A
guess with nothing left in it (no ETF options, or only same-day ones) has no vote.
The first two are one number, strength = 1 − min(C, P) / max(C, P): how much less the bigger side would have to count for
the sign to turn. A side needs 25% to be named and, once named, stays down to 15% (the previous reading at most 2 hours
old), although one of the first two guesses then already says the other side: with one line the label went back and forth
through the session of 21 Dec 2026. In \|net\| / gross, 25% is 14.3% and 15% is 8.1%, so these lines decide, not the 5%
above. Otherwise the regime is `INDETERMINATE` and the reason is shown. Over the rebuilt readings of nine sessions the old
rule nearly always named a side; in some of those the five guesses split. The engine's own side stays beside it
(`regime_vote.engine`; `regime_standard` in the plans), so the two can be compared later. Recount:
`tools/verify_tradier.py`.

It shows the side does not hang on these guesses. It does not measure what dealers hold, and a modeled regime does not
guarantee any price behaviour.

## 10. Snapshot changes

`engine.diff` reports:
- the shift of zero gamma, the walls and max ± (in points);
- the change in net;
- whether the regime changed;
- the concentration shift: the total-variation distance between the two calculations' shares of total gamma by strike
  (calls plus puts, sign ignored; 0 = identical, 1 = disjoint). Computed, not shown on a page.

### Why a level moved (`gexsys/why.py`, 19 Dec 2026)

Each change on "What changed today" (a watched level that moved and held for two snapshots, `gexsys/session.py`;
for zero gamma and the 0DTE flip see "When a crossing has moved" below)
carries a split against the pass just before it, of the same market and source. The app keeps the previous pass's
engine rows in memory; the two passes are compared one input at a time, in this fixed order, and the parts add up to
the whole change exactly:

| Step | State | Part |
|---|---|---|
| X0 | the previous pass as it was | |
| X1 | X0 without the contracts that left the rows (at the old price and time) | contracts in or out, first half = m(X1) − m(X0) |
| X2 | X1 with the new pass's open interest, contract by contract | open interest = m(X2) − m(X1) |
| X3 | X2 at the new reference price | price = m(X3) − m(X2) |
| X4 | X3 with the new ETF conversion (strikes, open interest, grouping) | ETF conversion = m(X4) − m(X3) |
| X5 | X4 with the new pass's contracts that joined, as it has them | contracts in or out, second half = m(X5) − m(X4) |
| X6 | the new pass as it is (the remaining contracts' new IV, time to expiry, forward) | IV and time = m(X6) − m(X5) |

- **m** is the measure that picked the level, at the strike itself: net gamma (C1, C2, P1, P2, first expiry), total
  gamma (Ab1, first expiry), call or put gamma (the walls, every expiry in the basket); for zero gamma and the 0DTE
  flip, the crossing itself (the engine's grid, profile and nearest-crossing rule). A ranked level also counts
  neighbouring strikes within a band; the split is of the strike's own gamma. A strike level is split at both
  strikes: the new one and the one it left.
- Every contract is repriced with the engine's own terms (`engine.profile_term`: sticky strike, its IV, time to expiry
  and forward). X0 and X6 must give back the two passes' own numbers (strike values within 1e-9 of the gross, the
  crossing within 1e-6 of its price); otherwise the entry says "split unavailable" and why. When the first expiry
  ended between the passes, its levels are another expiry's: the entry names both days and nothing is split.
- **When a crossing has moved** (28 Dec 2026). Zero gamma and the 0DTE flip are read a little elsewhere at every pass, practically never
  at the same value twice, and until that day no move of theirs was listed. A pass lists one when it and every pass after it, up to the
  first one 5 minutes later (at least 295 seconds: passes come a little early or late), stand at least a quarter of the day's expected move (index points, as saved with that pass) from the
  crossing's place, all on the same side. Its place is its first value of the futures day, then the value of the pass that listed its last
  move. The move starts at the latest earlier pass, from the one that set the place on, that still stood nearer to the place than that and
  from which all those passes stand at least that far, on one side. The split is the sum of the passes' splits from there on (a pass that
  left the value unchanged adds nothing); when the first expiry ended on the way, that is the reason instead; otherwise, if one of those
  passes has no split, neither has the move. With two readings in a row enough, as for a strike, there would have been nearly twice as many moves in
  NQ and ES on 21 to 28 Dec, more than a third of them half undone within 15 minutes of being listed; with the 5 minutes only a few are.
- A change of a strike level is confirmed by a second pass with the same value. A level that stood at a third value for one pass on its way
  carries that value (`via`) and no split: the one saved is of its last step only.
- The Cockpit's line in few words ("ETF conversion 67%, IV and time 31%") is what put the new strike ahead of the old: per part,
  the new strike's change less the old one's, as a share of all parts that pushed that way; the two biggest, from 20% on.
- An ETF option in index terms has strike = its own × ratio and open interest = its own ÷ ratio
  (`gexsys/providers/common.py`): in X2 it takes the new pass's own open interest in the previous conversion (open
  interest × strike is the same in every conversion), so a moved ratio lands in the ETF part, never in open
  interest. A contract that joined or left the engine's rows (an expiry that ended, a new listing, open interest
  that went to zero) moves in "contracts in or out", never in price or IV and time: one that left is taken out
  before the price step (the verifier's recount of 18 Dec found the expiring 18-Dec monthlies otherwise made up most
  of the price part across the open).
- For zero gamma and the 0DTE flip the price part is near zero by construction: the crossing comes from a profile over a
  range of prices, which the reference price only re-centres.
- Tradier's open interest is fixed for the session (17 Dec 2026: no NDX contract changed between 2:47 and
  3:59 PM ET), so during the session the open-interest part is zero; the page then says "open interest unchanged".
- First run, 18 Dec 2026 replayed from the saved Tradier responses (11 pairs of passes about 10 minutes apart each):
  every level change of SPX was split, and every one of NDX but one (the parts add up within 2e-14 of the whole). That one is
  "split unavailable": a P2 at a QQQ strike that the full pass's rows group on another index strike. The call wall moving one
  step and back came from the ETF conversion: QQQ options grouped onto the other strike as the ratio moved.
- **Ratio steps** (`gexsys/session.py` `ratio_step`, 23 Dec 2026): an ETF strike in index terms is its own strike × ratio,
  grouped at the nearest index strike, so a ratio that moves a hair can put the same contracts at the next strike. When a
  strike level moves by at most 0.1% of its price and the ETF part is at least 70% of the gamma change at both strikes, it is
  the ratio's wobble, not a move: the page leaves the step out of "What changed" and counts it by level under the list. A
  change without a split is never left out. The level itself is shown as computed.
- **A level that waits** (section 8; walls from 24 Dec 2026, names from 4 Jan 2027) changes some minutes after its gamma did. In
  the cash session its split is therefore made against a calculation 10 to 20 minutes old, and the line says since when; without one
  (the app has just started, or the strike was more than 8% from price then) against the one just before. A wall that left because
  price stayed past it says since when that was. The hold counts each strike with its neighbours, the split the strike alone. A step
  to the next strike, let go after 15 minutes, can be listed as a move although the ETF ratio caused it.
- Not kept across a restart: the first pass after the app starts has no split, nor does any change on the public
  site, which runs each pass on its own. Nor does a change whose level held another value, or none, in the snapshot
  just before (a one-snapshot flicker): the split would be from that value. The page counts the changes without one.
  A strike level whose strike holds no contracts in the pass's rows says "split unavailable" (a level picked by the
  first-expiry sub-compute must be at a strike those rows hold). Tested in `tests/test_why.py` and
  `tests/test_why_page.py`.

### Director (`dashboard/js/director.js`, 27 Dec 2026)

The film in the Cockpit adds no number of its own. It cuts the futures day into shots from the one-minute futures candles and
from `/api/levels-day`: what `/api/levels-at` answers every 5 minutes from 6 PM ET to the cash close, each reading with its own
futures mapping, and the day's moves as "What changed" lists them. *em* is the day's expected move.

- **Where a level stood:** its price in the newest calculation of that minute; a calculation counts once, from the time it was made. It has
  moved unless the next calculation has it back at the old price (one odd reading is never shown); a step under 0.022% is the futures ratio's.
  Until 28 Dec 2026 the next one had to agree on the new price, so a level that drifted at every reading was drawn where it had been hours before.
  The move has the minute, prices and reason of "What changed" where that lists it.
- **The heaviest line** of all expirations is one of its levels since 29 Dec 2026: each line that had the name stands where it stood in that minute, from the
  level watch's `names`, and gets a shot where no other level has its price. The closing sentence counts its visits by the level watch's rule (below).
- **A visit:** candles whose low to high holds the level as it stood in that minute. Candles up to 10 minutes apart are one visit.
- **The shots:** close at a level from the candle that reached it until 14 minutes without a touch, or 5 when price is more than
  0.13 *em* away; 7 minutes for a move of the call wall, put wall, C1, P1 or zero gamma, when it is over 0.04 *em* and the new
  price is within 0.6 *em* of price (or the old one within 0.3); else wide. A close shot lasts 4 minutes or more, unless its
  level moves away.
- **The picture:** candles of 1 or 5 minutes, as the reader chose (the small pictures: as many minutes as can be seen). It spans the last 32 minutes
  at a level and 46 at a move, with 5-minute candles four times that; between levels the whole scene, or as much of it as fits with 2.4 px for a candle.
  Since 29 Dec 2026 two candles are never more than 11 px apart between levels, or 18 close: a scene of a few minutes has the candles before it, paler, left
  of a dotted line, with their own times. The futures' hour of rest and weekends are left out. Those candles count for no visit. After a jump
  of over 0.8 *em* (a contract roll) there are none (`drLead`).
- **Levels in it:** between levels the picture makes room for C1 to C3, P1 to P3, the walls, zero gamma and the flip, the nearest first, up to 1.3 *em* or
  while the candles keep two fifths of its height. Every other level is named with its price at the upper or lower edge (`drEdge`), as TradingView names those off the screen.
  C3 to C7 and P3 to P7 (section 8, "Levels drawn") count in the sentence, but cut no shot and have no visits. A line is as thick as its level's
  share of the modeled gamma (section 8, "By weight").
- **Words on it:** "was ..." and the live price stand where they cover no candle and no name (`drSpot`), and no name is blurred.
- **VWAP:** the heatmap's, up to the live price (section 11). "Above since 10:12 AM" counts from the first close across it that
  no close has undone.

The limits (0.13 *em*, 14 minutes and the others) were picked by eye on two days in December: they choose pictures, not levels.
`tests/test_browser_day.py` counts the pictures and the sentence again from the app's own answers.

### Price at the heavy lines (`gexpro/visits.py`, `gexsys/heavy.py`, 28 Dec 2026, this PC only)

The heavy lines are the ten of section 8's "Ranked tags" that rank all expirations of the next 45 days together, five a side. C1 to C7 and
P1 to P7 on the pages rank the first expiration alone, so they are often other strikes. Nothing here changes a level. *em* is the futures
day's one held expected move (section 8), in futures points.

- **What a line is made of.** The calls and puts of one strike and expiration are taken together first. *Own* is the sum of those with the line's
  sign, *against* the sum of the others; own − against is the line's value, or else nothing is said about it. Named are the three strikes and
  expirations that make most of its own side, as they are listed (an ETF's in its own strike), each with its part, and the settlement at which most
  of its own side ends. The lines are ranked once more as if the next settlement were over: that is what is left after it.
- **Two that cancel.** Where a call line and a put line stand less than a band apart and the smaller has at least half of the other's share, they
  take each other away: neither is a line for what follows. A day has one band, that of its first calculation's reference price.
- **The heaviest line** keeps its name until another one, a band or more away, has had 1.10 times its share for 10 minutes and in two calculations
  in a row. The newest calculation alone would pass the name on 30 times a day, because the first two often weigh about the same. When the
  options that made it a line have expired it loses the name at once. A line needs 2% of the modeled gamma to get it.
- **What price did there.** A *visit* begins in the first minute that comes within 0.01 *em* of a line, or jumps over it, after a whole minute
  lay 0.10 *em* or more from it; the line's price and *em* stay as they are then until it is decided. *Through*: a minute goes more than 0.05 *em* past the line.
  *Turned*: a later minute gets back by 0.25 *em*, to the side price came from. Both in one minute counts as through. *Cut*: more than 15
  minutes without a price. A line that comes to price is no visit. Lines less than a band apart are one place.
- **Which calculation counts:** the newest one, from a minute after its own time, or from when it was saved if that was later, for 40 minutes at
  most. One whose futures price is only the carry model's estimate never does. With none, no visit begins. With this PC off there is none for NQ from the evening until 9:20 AM ET.
- **Where a minute comes from:** the free one-minute candle, which comes about 10 minutes late; until then the live feed's (section 11), if it heard
  all of that minute in the levels' contract. An estimated price never decides.
- **When a contract's open interest came** (`gexsys/arrivals.py`): from OCC's public file of each evening against the one before. A rise of 100
  contracts or more counts as far as it has not been closed since; when it is six tenths of what is open now, its session is named. If that much
  was open before the first saved session (1 Dec 2026, for QQQ and SPY 7 Dec), that is said instead; else it came over several sessions. Strikes of
  the same expiration that rose by the same number, within 1%, in that session are named too: probably one spread. Whose the options are, or
  whether they are one trade, is not in these files.
- **Who sold it** (`feeds/holdings.py`, `gexpro/holders.py`, since 29 Dec 2026). Six funds publish each day which options they hold: QQQI, SPYI, QQQH and
  CSHI (NEOS), QYLD and XYLD (Global X). A line gets a fund's name when two things are so: its largest contract makes at least half of the line's own
  side, and the fund holds at least half of the open contracts and not more than all of them. Root, settlement day, strike and call or put must be the
  same. A list counts when it is at most two trading days old and no later than the next trading day's (NEOS dates its list for the day ahead). Of
  several funds the one with the most is named. *Its part of the line* = the contract's part × its contracts / the open interest. *Fits the model*: it
  sold the calls or bought the puts, which goes with the side the levels assume for dealers (who took the other side is not published); the other way
  round is said too. QYLD's prospectus has it buy the old call back on the day before it settles, and that is said beside its name. A name changes no
  level, share or sign. Recount: `tools/verify_holders.py`.

`/api/level-watch` counts all this from the day's saved calculations and minutes each time it is asked, and remembers nothing: a restart or a
second window gives the same answer. The levels with a name are counted by the same rule beside the heavy lines.

**The trial** (`gexpro/heavy_trial.py`, definition `studies/heavy_lines/v2.json`). From Mon 4 Jan 2027 on, the first visit of a day to each heavy
line is compared with the first visits to ordinary prices between the lines, by the same rule in the same minutes. At 300 visits that were
decided, NQ and ES together, one test runs once: does price turn there more often, and does a trade at the line pay after its costs? Until
then only the number of visits is told. INTRAQ gives no signal at a heavy line unless both answers are yes. A look back at 26 past days
found no difference; the definition says where its inputs were others than the trial's. A calculation counts from when it was saved, not from when
its chain was asked for; one that does not say when it was saved is not used. A day is counted once, after its close, from the archive's minutes. `tools/verify_heavy.py` counts it
again with code of its own, and `lookahead_audit.py` L20 takes away what came later and expects the same visits. Version 1 ended after its first day, 30 Dec 2026: since that evening the futures'
ratio is measured also when Yahoo has bars only in longer answers, another mapping on such a day, and its own rule asks for a new start then.
