# Methodology: The Quant tab

Part of [METHODOLOGY.md](../METHODOLOGY.md), which has every heading.

## 13. Quant tab (`gexpro/quant.py`, `gexsys/quant/`, definition `studies/quant/v18.json`)

"Session move" is measured against the one expected move the Cockpit shows (`gexsys/session_move.py`), from the Tradier plan of
the same session, and counts from the last cash close saved with it (`em_anchor`), overnight included. Without that plan it uses the record's own and names it. The Vol desk and the Level odds read the Alpha Ledger's plans
(v13, 24 Dec 2026), one a session as on every other page: the live ones, and a rebuilt one only while its session is the
newest. The Edge lab's bias test keeps the OCC + LSE record it was registered on.

Local app only: its inputs include Tradier data, which never leaves this PC. Every number names its window, unit,
sample size and time; the definition file's SHA-256 is shown under the cards.

* **Implied vs realized, one window.** Implied = a frozen pre-open plan's `em` (index points, the record's own
  method, e.g. one session at VIX1D, `em_iv / sqrt(252)`): the move from the last cash close to this one's. Realized =
  `ref * sqrt(sum r^2)` of 5-minute futures log returns over that same session, the previous cash close to this one's:
  the steps over the daily halt and a weekend are in it, the step across a futures roll (a price gap between two
  contracts) is not; at least 80% of the 5-minute steps futures traded. Until v10 the realized side began at the plan's
  as-of time (mostly 7 to 9 AM ET) and left the night out, so it read too small. The bars are the levels' contract's own,
  as the newest fetch has them, never Yahoo's continuous series (it changes contract inside a session). The engine's IVs are annualized on calendar time, so
  annualized vols on a 252-session clock would differ by up to sqrt(8760 / 5796) = 1.23x, so both sides must cover the
  same hours. Since v16 (27 Dec 2026) a plan counts only when they do: the held move does, any other from 20 hours on
  (`(em / (ref em_iv))^2` years; the shortest session, close to close, has 21). Most of ES's Tradier plans to 24 Dec 2026 priced
  only about 9:20 AM ET to the close: they are left out, and the card says how many. Parkinson inside the same bars
  (not the jumps between them): `sum (ln H/L)^2 / (4 ln 2)`.
* **Dealer gamma P&L (a model).** The engine's net exposure is `G = sum s * OI * M * Gamma * S^2 * 0.01`, so
  `1/2 Gamma S^2 = 50 G` and the P&L over the window is `50 G ((realized/ref)^2 - (em/ref)^2)`; in the row of a session
  still running, `(em/ref)^2` times the share of the window's 5-minute steps behind. It assumes one vol for
  every strike. Checked against a Black-76 repricing of a delta-hedged book, the up and down moves averaged
  (`tests/test_quant.py`).
* **GARCH(1,1), Student-t.** Daily index log returns (Tradier `/markets/history`, the last 1,000), mean fixed at the
  sample mean, `h_0` = the sample variance, `omega` estimated (no variance targeting); maximum likelihood by
  Nelder-Mead, restarted at most 8 times until a restart gains less than 1e-9; a fit whose gradient is still above 1e-3 is
  not shown. Forecast `h_{T+1} = omega + alpha eps_T^2 + beta h_T`;
  long-run `omega / (1 - alpha - beta)`, annualized over 252 sessions.
* **VIX premium.** VIX at a close against `100 sqrt(252 mean r^2)` of the S&P 500's next 21 daily log returns, the
  last 504 completed windows (overlapping: about 24 independent). Tradier has no VXN, so NQ shows the S&P 500's.
* **Level odds.** The frozen plan's ZG, CW, PW and Ab1 as the chance of being reached before the close (from the open until the record
  writes that plan down, about 10:00 AM ET, the same plan through the same functions: `trackrecord/tradier_series.py` `coming`; the session before only while the
  9:20 AM capture is still on its way): first
  passage of a martingale price whose log has total standard deviation `s = em / ref` over the plan's window (times
  0.78 for a plan marked `em_def` close_v1, from 28 Dec 2026 on; older plans keep their whole move, though NQ's already
  counted from the last close: by 9:20 AM ET the night's part of the move is behind; the open-to-close move's 68.27% point
  over the close-to-close one's, 2,006 sessions of 2019-2026, is 0.787 for SPX and 0.767 for NDX; v14),
  `Phi((m - b)/s) + (S/H) Phi((-b - m)/s)` above (mirrored below), `b = ln(H/S)`, `m = -s^2/2`; in cash hours from the
  index now with `s` = the at-the-money IV of the options expiring at this close x sqrt(time left), from the newest quoted
  calculation (at most 15 minutes old), carried to now by the square root of the time left; without one, the plan's `s` by
  the square root of the share of the session left. For the nearest level not yet reached above and below, three
  chances that add to 1: the lower first, the upper first, neither by the close, the same price between two barriers with the same `s`
  (`first_hit`; `w = ln(U/L)`, `d` = the log distance to the level, a factor `e^(d/2)` for the lower and `e^(-d/2)` for the upper): for
  `s <= w/2` the images `G(d) + sum over k of G(2kw + d) - G(2kw - d)`, `G(c) = e^(c/2) Phi((-c - s^2/2)/s) + e^(-c/2) Phi((-c + s^2/2)/s)`;
  for a longer window the chance without an end, `(S - L)/(U - L)` for the upper, less the sine series of what is still to come. Each part is at
  most its touch chance. Until 29 Dec 2026 the card gave the chance without an end alone: minutes before the close two levels out of reach read
  about even chances. Beside it, over graded sessions before the plan: touched (the level between the plan's price
  and the cash high/low), held (the close on the plan's side), with Wilson intervals, the model's mean chance and its
  Brier score. Checked by a seeded Monte Carlo (the discrete-step paths against the Broadie-Glasserman-shifted barrier,
  within 3 standard errors). The index is seen only in cash hours (overnight it shows up as the opening gap), so a path
  that touches a level overnight and returns is not graded as a touch. A plan from before 28 Dec 2026 still holds the
  night's move in `s` (most of ES's Tradier plans excepted): for those the model's chance runs above the record, which is
  why the two are shown side by side.
* **Closes beyond** ("Chance to close past it" on the card; `gexsys/quant/close_odds.py`, v17 "odds.close"; cash session only). The options' own chance that the index
  ends the day on a level's far side from the plan's price. Touch uses one volatility for every level; the prices do not. With `C(K)` the
  undiscounted Black-76 call of today's expiry (SPXW, NDXP; from the levels' newest pass) at each strike's own volatility,
  `P(close above K) = -dC/dK = N(d2) - F n(d1) sqrt(T) sigma'(K)`, `F` that expiry's parity forward. `sigma(K)` is the levels' (4b: the
  out-of-the-money mid, a line between quotes); `sigma'(K)` the least-squares slope over the quoted strikes within half a move of `K`
  (a move = `F sigma(F) sqrt(T)`), widened to the second quoted strike on either side. Between two neighbours the slope would be mostly
  spread: 10 points apart, half a point of price is about 5 points of chance; over the window only a small part of that is left.
  Only `sigma sqrt(T)` enters: no clock is assumed and no 0.78. A flat smile gives touch's own one-volatility chance of that close
  (`flat`, on hover: P(close above K) = N((ln(S/K) - s^2/2)/s), `S` the index now, `s` touch's move). With the usual skew a close half a move below comes out a few points under it, one two and a half moves below
  over it, where it can even pass the touch chance: one volatility is too low that far out. A close beyond needs a touch, so the card
  then shows touch as "at least" that chance; the stored touch chance and its record stay the model's.
  No number but the reason: no quotes of today's expiry in the last 15 minutes; past the last quoted strike; a window over 1.5 moves
  (the last minutes); the bids and asks leave more than 5 points open (two standard errors); or the quotes contradict each other (a chance
  outside 0 to 1, or one that rises with the price, by more than the bids and asks leave open at the two prices together; less is a 5-cent step, not a contradiction). Far out the asks alone often settle it: an option at `K0` nearer the money pays
  at least `|K0 - K|` on a close beyond `K`, so the chance is at most `ask / |K0 - K|`; under 1% the card says so (over 99% for a level the price is as far past). It assumes the mids are fair and the volatility a straight line within the
  window. It is a price of risk, with what buyers pay for protection in it, not a forecast. Where the volatilities
  turn sharply at a level and the move left is only a few strikes wide, the straight line can miss by a few points, and the card does not say so.
  Recounted by `tools/verify_quant.py` in two ways: its own volatilities and a small step in the strike; and with no volatility, the undiscounted
  price of a call spread (or 1 less a put spread, parity) from about 0.35 of a move under the strike to as far over it, divided by its width: the average
  chance over that stretch. The card's chance is averaged over the same stretch first. They may then differ by the room the spread's own bids and asks leave, plus half a point for the card's straight line;
  where that is over 5 points nothing is concluded. No pair of out-of-the-money strikes may be tradable against the number either.
* **Two tests written down before their first session** (v17, 29 Dec 2026, carried over unchanged in v18; `gexsys/quant/trials.py`; `verify_quant.py` prints their
  count, and no result before a look). *Closes beyond against one volatility* (`odds.close_test`): Brier scores of the chances kept
  each hour from 10 AM to 3 PM ET, both markets as one answer, whole sessions resampled, judged at 40, 120 and 250 sessions. The two lie
  close together, so even a right one seldom wins by then: the test is there to catch a number that is badly wrong. Each kept row
  names its formula (`FORMULA`); a changed formula starts the count again from zero. *A measured
  clock against the even one* (`day.clock_test`) in Levels through the day: the share of a session's variance left at each half-hour
  from up to 60 earlier sessions, judged at 40 and 80. Noon ET had about 60% of the move left over 25 sessions, where the even clock has 78%.
* **Levels through the day** (`gexsys/quant/day.py`, v8 "day"). Finished sessions only, from this PC's levels ledger
  (the shown source's calculation at each half-hour, `calc` only) and the public archive's index 1-minute bars.
  *Persistence*: over consecutive half-hours of the cash session (the open, every 30 minutes, the close) the move
  `|L(t + 30 min) - L(t)|` of ZG, CW, PW and Ab1 in index points; stayed = at most 25 (NQ) or 5 (ES) points, with a
  95% range and n steps, the median move, and the sessions whose level stayed within that distance of its 9:30
  value at every half-hour. *Touch odds by half-hour*: at 9:45 and each half-hour before the close, `S` = the index's
  close in the newest minute that ended by the slot (at most 300 s old), `s = 0.78 (em / ref) sqrt(share of the cash
  session left)` from that half-hour's row (the cash hours' part of its close-to-close move, spread evenly), the Level odds
  first passage from `S`; touched = the level between `S` and the index's high and low from the slot to the close.
  Pooled per slot over the four levels, a shared price counted once and a level at `S` left out: n, the touched rate
  with its 95% range, the model's mean chance and the Brier score. The same level is scored at many half-hours of a
  session, so every range is a session bootstrap (whole sessions drawn with replacement, 2,000 draws, seed 20261219,
  the 2.5th and 97.5th percentiles), and the sessions are the sample size. Rows the backfill wrote are counted as
  rebuilt, and sessions missing half-hours are named. A description, not a tested edge. Recounted by
  `tools/verify_quant.py` (day) and covered by the look-ahead audit (L17).
* **Edge lab, system signals.** One pre-registered study per row. Below the study's minimum sample: "too few (n)".
  Otherwise "edge" only when the hit rate's Wilson interval at the Sidak level `1 - 0.95^(1/N)` clears the baseline,
  where N is every try in `studies/rules/tries.json` (the bias test is registered there as `bias_direction` v1);
  else "no edge found". Rows: the plan's bias call against 50% (minimum 30); CW and PW from the level-reaction study
  with its own verdict; band width and pin as sessions collected against 40, graded once each reaches its own minimum (pin: 40
  sessions; band width: 40 graded touches in each width group).
  The ring is what is collected against what is needed: the minimum, or the 80%-power sample for the effect named (a wall: its
  touches against 20, then its own sessions; until 29 Dec 2026 both walls showed those of the level type nearest to done)
  (bias: 60% against 50% needs 323 at N = 9, 398 at today's N = 33, at the verdict's Sidak level). The chance at least one
  result is luck is `1 - 0.95^N` (an upper-bound style figure: the tries are correlated).
* **Edge lab strategies (hypothetical).** Four rules, each written in `studies/rules/<name>_v1.json` before its
  first run and registered with one try (N = 14 then; 30 since study bias v1's 16 tries, 19 Dec 2026; 33 since the heavy lines' 3, 28 Dec 2026): gamma-regime reversion (positive gamma: fade a 1-sigma stretch from
  the running average price), opening-range trend (a first 30 minutes at least half the expected move wide: follow its direction
  from 10:00 AM ET to the close, stop at its other end), variance
  premium (a call: rich implied move, range day; 50% by the model's own median) and expiry-day pin drift (the last
  hour toward the largest gamma strike). They run in the rule tester's runner on the rule tester's sessions (one trade
  a session, next-bar entries, 1 tick each way, $4 fees). A trade row's verdict needs 30 trades, a Sidak-level hit
  rate above 50% and a Deflated Sharpe above 0.95; means carry Newey-West errors; half-Kelly comes from the lower end
  of the hit-rate interval. The wall-touch rule shows its own walk-forward result. The NDX-SPX pair is an
  Engle-Granger test (one-lag ADF on the residuals, MacKinnon 2010 critical value): no pair rule while it fails.
  Look-ahead: audit L11.
* **Options (hypothetical, local only).** From the newest Tradier chain pass the app saved (no extra call): the
  nearest PM expiry (NDXP, SPXW) settling at least a day after the quotes. The forward and discount factor come from
  the levels' parity method (`gexsys/parity.fit_chain`, section 4a) over that root's expiries of the pass; each of the 11
  strikes nearest F shows its parity gap (C_mid - P_mid) - DF (F - K) against half the call's plus half the put's
  spread. The smile: our Black-76 IV from each out-of-the-money mid, Tradier's mid IV and the IV of LSE's last trade
  at or before the quotes (never a later one). One at-the-money straddle, x100: delta and gamma against the forward
  (the index quote can be stale out of hours; one more than 0.3% from F is flagged), theta over one calendar day,
  vega per vol point. The one-day Taylor P&L delta dF + gamma dF^2/2 + theta for dF = +/- F sigma sqrt(1/365) is shown
  beside a full repricing (DF held); the gap is the Taylor error. The quotes' time is the newest sized bid/ask; Tradier's
  end-of-day rows (size 0) count as the 4:15 pm option close.
* **Regime.** A 2-state Gaussian hidden Markov model (calm, stormy: ordered by variance) on 5-minute futures log
  returns. Baum-Welch in logs (log-sum-exp) on up to 20 sessions before the one shown, never that one; runs split at
  every gap, each starting from pi0; a fixed start, so no random draws. The ribbon is the filtered probability
  P(stormy_t | returns up to t), never smoothed; across a gap of k bars the filter applies A^k (across a futures
  roll with no observation). After a big print
  (more than 3 calm sd), the prior of a switch is P(calm_{t-1}) a_01, written down before the print; the posterior
  is P(calm_{t-1}, stormy_t | up to t).
* **Checks.** Unit tests for every number; a seeded GARCH parameter recovery; `tools/verify_quant.py` (the
  `quant` step of `tools/check.py`) recounts the panels from the saved files with independent code, GARCH and the regime
  model at the app's own fitted parameters. The strategies' trades have unit tests and the look-ahead audit, no recount.

Changelog: v1 (12 Dec 2026) Vol desk and Distribution. v2 (12 Dec 2026) adds Level odds; v1's definitions unchanged. v3 (12 Dec 2026) adds the Edge lab's system signals. v4 (12 Dec 2026) adds Risk. v5 (12 Dec 2026) adds Regime. v6 (12 Dec 2026) adds the Edge lab strategies. v7 (12 Dec 2026) adds Options. v8 (19 Dec 2026) adds Levels through the day. v9 (20 Dec 2026) counts the band-width row from its v2 study. v10 (23 Dec 2026) corrects the Vol desk's window and the 5-minute bars. v11 (23 Dec 2026) takes the live odds' move from today's own options, not a clock share of the plan's. v12 (23 Dec 2026) removes Risk and Distribution. v13 (24 Dec 2026) reads the Vol desk's and the Level odds' plans from the Alpha Ledger, one a session as on every other page, instead of the OCC + LSE record; no formula changed. v14 (24 Dec 2026) gives the Level odds 0.78 of a plan's move when that move counts from the last cash close, the part still ahead at the open, and Levels through the day 0.78 of each half-hour's move; plans made before keep their own number.
