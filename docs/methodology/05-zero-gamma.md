# Methodology: Adding up, which expirations count, zero gamma

Part of [METHODOLOGY.md](../METHODOLOGY.md), which has every heading.

## 5. Aggregation

Exposure is kept per contract and aggregated by strike (call/put/net/abs plus OI), by expiration,
and by DTE bucket (0DTE, 1DTE, 2–7D, 8–30D, 31D+). Totals: net, call, put, gross, and the sums of
positive-net and negative-net strikes.

The buckets count whole 24-hour days left, not dates: after the close "0DTE" here is the next day's expiration, and on a
Friday evening Monday's is still in 2–7D. The first expiry's levels (section 8) are called 0DTE only when it expires today.

NDX and QQQ options are added up together, and so are SPX and SPY, once each ETF option is in index terms (section 4a).
NQ and ES are never mixed.

## 6. Expiration basket

Expirations with T ≤ 0 are always excluded. On the Tradier chain, a chain whose response came at or after an
expiry that the pass still prices (T > 0 at the pass's own time) is left out too, with a warning: it holds no live
quote (the 3:59:57 PM ET pass of 7 Dec 2026 priced QQQ's 0DTE chain answered at 4:00:19 PM). By default the basket is every expiration that
settles by 9:30 AM ET of the date `max_dte` (45) days after the session's, including 0DTE: one that settles at the close is in up to 44
days out, an AM-settled one up to 45. The session is the one under way or next, from 5:00 PM ET the next trading day's, so a session has
one set of expirations, from the evening before to its own 5:00 PM. Until 27 Dec 2026 the days counted from now: the AM-settled monthly,
the largest block of open interest, then came in at the opening bell itself, on a Tuesday 45 days before it ends, and the levels jumped
off the plan frozen before it. `include_0dte=false` removes the same-day expiry. An explicit
`expirations: ["YYYY-MM-DD", …]` list overrides both, among the expirations fetched with these two settings.

## 7. Zero gamma (estimate)

The method is sticky-strike re-pricing over a price grid:

1. Grid: Pᵢ = S(1−g) + 2gS · i/(n−1) for i = 0 … n−1, with g = `grid_pct` (default 5%) and n = `grid_steps`
   (default 201).
2. At each P, every contract keeps its IV, T, OI and sign. **Gamma is recomputed** with BSM/Black-76
   at P, and the unit scale uses P. Time does not decay across the grid.
3. Net(P) = Σ sᵢ · OIᵢ · Γᵢ(P) · Mᵢ · scale(P).
4. Crossings are sign changes between adjacent grid points, located by linear interpolation; a grid point where
   Net(P) is exactly 0 is itself a crossing.
5. **Selection rule:** the crossing nearest the reference price. All crossings are exported as
   alternatives.
6. Zero gamma is **not** returned in these cases:
   - there is no crossing in range (status `NO CROSSING`);
   - contracts with IV make up less than `min_profile_coverage` (80%) of gross exposure (status
     `UNAVAILABLE`), because contracts without IV can't be re-priced.

With the settings in use the second case cannot happen (`recompute_greeks: "always"`): a contract without any IV is left
out altogether. The whole calculation is refused (`UNAVAILABLE`, no levels) when more than half of its gross exposure sits
at strikes over 10% from the price (`max_far_share`): the source has then lost open interest or vols near the money.

The current sign of net GEX is never used as a zero-gamma level.

### What zero gamma hangs on (`gexpro/zero_causes.py`, 29 Dec 2026, this PC only)

One line under the Levels page's key levels: the same pass counted again with one assumption changed at a time. What a trader
does with it: a break of zero gamma at its exact price is no switch. Beyond all of these prices each of these counts gives the same
side; two assumptions wrong at once can move the crossing further. It is no band: each price has its own cause, and no level, regime,
alert or paste reads it. The line shows calls or puts a quarter less, and another cause only when it goes past those two prices or
finds no crossing; all of them stand behind its "?", the later expiries with the time of their own quotes.

With S₀ the price now, σ₀(K) the smile of one root and expiry now, and h = 0.5% of S₀ at every grid price. The smile is the volatility the
levels price each contract with (a borrowed one or one read off a sister included), averaged where a strike has several, of the
contracts with open interest only (4b's borrowed IV also reads the others); an ETF's strikes are in index terms (4a). Between two strikes it is the straight line, beyond the ends flat, as 4b's borrowed IV:

| Cause | What changes in Net(P) |
|---|---|
| calls or puts count a quarter less | their sum × 0.75, one after the other: two of the regime's five guesses (section 9) |
| volatility falls as price rises | σ(K, P) = σ₀(K) + σ₀(P) − σ₀(S₀), first-order local volatility |
| the smile goes with price | σ(K, P) = σ₀(K) + σ₀(K·S₀/P) − σ₀(K) |
| expiries past 45 days | plus the contracts of the newest complete sweep of `gexpro/far_chain.py` that expire after the last expiry the pass counts, each strike's volatility fixed (below) |

When volatility moves with price, the trade that keeps a dealer hedged is the whole change of the delta, not gamma alone:

    G(P) = Σ sᵢ · OIᵢ · Mᵢ · [ Γᵢ(P, σᵢ(P)) + Vannaᵢ(P, σᵢ(P)) · (σᵢ(P+h) − σᵢ(P−h)) / 2h ]

Everything is Black-76 on the forward F = c · P of the contract's own expiry (4a): Γ = DF · c · n(d₁) / (P σ √T), and vanna is
∂Δ/∂σ = −DF · c · n(d₁) · d₂ / σ, both in index terms and the same for a call and a put. Net(P) = G(P) · P² / 100, in dollars per 1% as
above. A volatility never goes under 0.01%, and one held there has no slope. The slope is taken over a 1% move so that one strike's quote does not decide it. Gamma
alone at the moved volatility leaves out the hedge for the volatility itself: the crossing then hardly moves, on some passes to the wrong side.
So the net at today's price differs between these assumptions too, and with it, near zero gamma, the side.

Grid, line between two grid prices and the choice of the crossing nearest price are those above; the search goes outward from the
price and stops at the first. With nothing changed this path must give the pass's own zero gamma within 0.01 index points, or no
answer is shown.

The later expiries come from one sweep, which takes about 11 minutes. A complete one has saved at least 95% of its expiries and is at most
5 calendar days old. Its forwards, the price they were made at (hence c), its volatilities and the ETF's ratio are worked out by 4a and 4b from
the sweep's own quotes, as of its start, and stay as they are at the pass; only T counts from the pass.

The line is worked out on a question, at most once per half hour and market, in a process of its own (2 to 4 s a
market without numpy, 5 to 13 s more once per sweep), and shows the time of its pass. No pass of the last 15 minutes before options
expire is counted (`LAST`): same-day smiles then make the curve of a moved volatility change sign several times, and the crossing
nearest price jumps; the last answer stays, with its time. `tools/verify_zero_causes.py` counts it
again from Tradier's saved answers and the formula as it stands here, at every grid price, the later expiries' forwards and smiles
included; its smiles also read the contracts without open interest, which its tolerance covers. A test sets the formula against the hedge
itself on made-up chains.

Limits. The profile is itself a model: public open interest times an assumed sign. The causes are changed one at a time. The regime
(section 9) keeps a side it has named until 15% less would turn it, so it can name one while price is between these prices. The two
volatility rules are the usual ends, not a measurement of how volatility moves today (index options have mostly behaved like the first), and they assume dealers hedge the Black-Scholes delta at the volatility of the moment. The later expiries are quoted up to an hour
before the pass in the session; at night, and until the first sweep ends (about 9:51 AM ET), in the session before.
