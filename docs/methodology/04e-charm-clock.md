# Methodology: The charm clock

Part of [METHODOLOGY.md](../METHODOLOGY.md), which has every heading.

### 4e. The charm clock (`gexsys/clock.py`, clock-v1, 9 Dec 2026)

Today's chain repriced at later times in the cash session. **Only time changes:** each contract keeps its IV, open
interest, positioning sign and the price it was priced at (sticky strike, as `gamma_profile`).

* **Horizons** (`clock.horizons`, from `marketcal`, so early closes work): now + 30 min, each full hour after it, the
  close - 15 min, the close - 1 min. Before the open they start from the open; from the close - 1 min, none ("the
  session is over").
* **At a horizon h:**
  * T = (expiry - h) / `YEAR_SECONDS`, floored at `pricing.MIN_T`.
  * A contract whose expiry (its own settlement time; AM-settled roots go at the open) is at or before h drops out.
  * A contract on its own forward keeps its carry rates: c_T(h) = c_T^(T_h/T), DF(h) = DF^(T_h/T).
* **Outputs per horizon:**
  * zero gamma (the engine's crossing rule, without its 80% coverage test: a row without an IV is left out here);
  * the walls (the largest call / put exposure at or above / below the price; another strike needs over 5% more, section 8).
    Price through a wall that still waits: the clock starts from the largest strike on its side;
  * each named level's strength change: CW, PW, C1, C2, P1, P2 and Ab1, as total |exposure| of the strikes within
    half a band width, `ladder.band_width`. Sign is ignored, so a percentage stays meaningful.
* **Pin candidate:** the strike with the largest |net exposure| within 0.5 sigma of the price at the close - 15 min.
* **Charm flow:** sum of sign x OI x multiplier x S x charm x 3600 / `YEAR_SECONDS`, the modeled dealers' delta change
  per hour from time passing alone. charm is `pricing.bsm_charm` (per year, time passing). The Cockpit shows its
  negative, the hedge trade (+ = dealers buy), the sign of `charm_flow_usd_per_day`, and none in a column less than 15 minutes
  before the close, where one strike at the price decides it. Levels and Bias show the whole trade to the close (`charm_to_close_usd`),
  which can have the other side.
  * Black-76 futures options use q = r.
  * On the forward path the rates the carry implies are used: r = -ln DF / T, q = r - ln c_T / T. DF x c_T = e^(-qT) is
    then exactly the delta factor of an option on F = c_T x S.
* **Futures:** prices map with the same mapping as the other live levels.
* **Proof:** `tests/test_clock.py`; recounted from the raw answers by `tools/verify_greeks.py` (check.py step greeks).
  * At h = now every row's gamma and exposure equal the engine's, bit for bit, and zero gamma and the net equal the
    calculation's.
  * Charm matches a finite difference of delta in time (relative 1e-4) for BSM, Black-76 and the forward path.
  * At-the-money 0DTE gamma rises into expiry while off-strike gamma falls.
* **Labelled "model":** "time decay only; price, IV and open interest held". A pin candidate is not a prediction.
