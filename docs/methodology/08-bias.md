# Methodology: The daily bias

Part of [METHODOLOGY.md](../METHODOLOGY.md), which has every heading.

### Daily bias (`gexsys/bias.py`, website Bias tab)

A transparent, rule-based reading of positioning. It is **not a forecast**: every factor, score and
reason is shown.

| Factor | Score |
|---|---|
| Gamma side | σ = (price − zero gamma) ÷ daily expected move. Above +0.3 is a range day, below −0.3 a trend day, otherwise a pivot day. Without a zero gamma the regime names the type of day. Sets the day **type**, not direction. |
| Magnet | Range days: +1/−1 × min(1, distance to the magnet ÷ 0.5σ). Other days: half weight. The magnet is the absolute gamma strike when it is within 1σ, else the largest +GEX strike when that is, else there is none. |
| Charm | The modeled trade from now to the close (`charm_to_close_usd`, as on Levels): its side is the factor's lean; none in the last 15 minutes. A snapshot from before 27 Dec 2026 has only the rate per day (`charm_flow_usd_per_day`). Context only from the 21 Dec 2026 session: listed, scored 0. For index options this flow is a dealer buy almost every day: at ±1 it made nearly every read Bullish (5 of 14 graded calls right, 2026-10-21 to 11-06), and study bias v1 found it pointing up on 17 of 17 NQ and 16 of 17 ES sessions. Sessions before 21 Dec keep ±0.25 (`bias.charm_weight`), so a replay of a graded plan gives the recorded bias. |
| Walls | −0.5 within 0.25σ under the call wall; +0.5 within 0.25σ over the put wall. A wall that price went through and that still waits (section 8) gives its place to the largest strike on its side |
| Vanna | ±0.5: hedge flow if IV eases (range day) or rises (trend day); not counted on a pivot day |
| 0DTE max pain | ±0.5 × min(1, distance ÷ 0.5σ) toward today's max pain, only within 1σ |

**Reading the score:**
- Score ≥ +0.75 is bullish, ≤ −0.75 bearish, otherwise neutral.
- Confidence is from |score|: below 1.25 low, below 2 medium, otherwise high. Pivot days are always
  low.
- In the cash session a new direction counts once it has lasted 15 minutes (`bias.lean`, the walls' SETTLE; 24 Dec 2026). The
  score is live and the page says what it points to meanwhile, with low confidence. Before this, NQ's direction (this PC's
  own calculations) changed many times a session from 18 to 24 Dec, most of them undone within minutes; with it, about
  once a session in both markets. A last calculation over 2 hours old holds nothing. The state
  is saved with each calculation (`lean`), so a restart keeps it. The plan taken before the open is the score's own
  direction, as always: no graded call changes.

**Base case and range by day type:**
- **Range day:** the magnet, within ±0.7σ capped by the walls. Without a magnet: price + (score ÷ 3, at most ±1) × 0.4σ.
- **Trend day:** ±0.8σ in the bias direction, range up to 1.2σ on that side and 0.8σ on the other. With a neutral bias the
  base case is the price, range ±1.2σ.
- **Pivot day:** zero gamma, range ±0.9σ.
- **Override:** the base case always moves in the bias direction; otherwise it is price + lean ×
  min(|score|/3, 1) × 0.4σ.

**The chart:**
- An eased path from now (or the 09:30 open) to the base case. In the session the base case is kept inside the 1σ that
  today's own options price for the time left (23 Dec 2026).
- Before the open, a ±1σ·√(elapsed/session) cone of the daily expected move, either side of the last close: at the bell it is
  the Cockpit's expected range (until 24 Dec 2026 it was centred on the price). In the session, the cone starts at the price
  now and ends at ± S·IV·√T of today's own expiration (section 8, Expected move: at-the-money IV, time left), growing with
  √(elapsed/time left). A clock share of the day's expected move is not used: that move counts from the last close, not
  from now. Without a quoted chain expiring today (the OCC backup), the clock share stays.
  The graded plan is frozen before the open, so no record changes. Early closes shorten the session.

Tested in `tests/test_bias.py`; recounted with independent code by `tools/verify_bias.py` (the live Bias and every
snapshot of the last 3 days; first run 19 Dec 2026: 630 readings, 2 live, all match), the direction in force a calculation at
a time.

**Study bias v1** (`studies/bias/v1.json`, `gexpro/bias_study.py`, 19 Dec 2026). Every graded session of the OCC
estimate's record, 25 Nov to 18 Dec 2026 (17 a market), replayed from its archived 9:30 AM ET snapshot with the call
its plan was made with; every replay matched the recorded bias. Each factor's sign is graded on the session after the
open (close − open) against its own calls shuffled across sessions (10,000, seed 20261219) and an exact binomial test,
at the Sidak level over 16 tries (0.003201). Result: no edge found for any rule; 17 sessions can prove only a large
edge (15 of 17 right). Charm met the standing-tilt rule (same sign on at least 80% of sessions in both markets) and
became context. The day-type test had too few positive-gamma sessions (NQ 3, ES 1). From the open, the close was
within one expected move on 14 of 17 NQ and 13 of 17 ES sessions; the move is a whole-day figure (overnight and
session), so more than 68% is expected for the session alone, and 17 sessions cannot tell whether it is a little wide.
The base case was not closer to the close than the open was (NQ +0.26 expected moves, 95% 0.03 to 0.48; ES +0.11,
−0.12 to 0.31). An independent recount (verifier, own code) matched all 92 numbers. Limits: the archive branch
started on 11 Dec, so the snapshots before it prove their pre-open time by their own asof field only; on 27 Nov the
NQ expected move (879 points, VIX1D of the day before Thanksgiving) was about 1.5 times usual. Its sessions end on 18 Dec (`python -m gexpro.bias_study`); more sessions need a v2 that grades each factor's `lean`
(its direction before its weight), since charm counts 0 from 21 Dec. The look-ahead audit
checks it (L16).
