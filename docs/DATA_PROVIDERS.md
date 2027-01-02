# Data providers

Everything on the hosted site runs on **free** data with no account, key or payment. Option levels are an
estimate: end-of-day open interest from OCC, with implied vols that are not per-strike quotes.

| Market | Options used | Hosted site and this PC | This PC only, with a London Strategic Edge key |
|---|---|---|---|
| ES / MES | **SPX + SPY** | OCC open interest + one vol per expiry from the VIX-family closes | the same OI + each strike's vol from today's live option trades in session (LSE stream, 0DTE included), else from the previous session's smile |
| NQ / MNQ | **NDX + QQQ** | the same, scaled by VXN / VIX | the same |

On this PC with a Tradier token, both markets run on Tradier's full quoted chain instead (next section).

## Tradier full quoted chain (`gexsys/providers/tradier.py`, this PC only, since 5 Dec 2026)

On this PC, with the owner's Tradier brokerage token (`%USERPROFILE%\.tradier_key`), the levels come from Tradier's full
quoted chain; the OCC estimate above runs beside it as a comparison and the backup. Read-only `GET /v1/markets/...`
calls only; never an order or account endpoint; the token is never logged, printed, committed or put in a URL.
Tradier data never reaches the public site, the archive or git (raw responses go only to the private repo
`intraq-data`, `gexpro/tradier_archive.py`).

| Endpoint | Used for | How often |
|---|---|---|
| `/markets/quotes?symbols=NDX,QQQ` (SPX,SPY) | index and ETF price, `prevclose`, `close` | every refresh |
| `/markets/options/expirations?includeAllRoots=true` | the expiry list (SPX + SPXW, NDX + NDXP) | once per ET day |
| `/markets/options/chains?greeks=true` | bid, ask, `bid_date`, volume, open interest, ORATS `mid_iv` | 0-7 days: every refresh; later: every 5 min |
| `/markets/timesales` (`gexpro/tradier_tape.py`) | every trade of every contract fetched; a contract over about 88,000 trades in parts, because Tradier refuses a larger answer (HTTP 502) | nightly, after the session |
| `/markets/options/chains`, expiries past 45 days (`gexpro/far_chain.py`) | saved only: no level uses them | about hourly in the session, at most 8 a minute |
| `POST /markets/events/session`, then `wss://ws.tradier.com/v1/markets/events`, `timesale` (`gexpro/trade_stream.py`) | each trade of up to 800 near contracts with its own bid and ask: saved, and counted as bought or sold for Quant's "Who bought, who sold" (no level uses it) | one connection, 6 PM ET the evening before to an hour after the close |
| `/markets/quotes?symbols=SPY,QQQ` (`look` in `gexpro/trade_stream.py`) | their bid and ask, for the live futures price outside the session (no level uses it) | once a second while a page shows that price, only while 20 calls are free at once and 40 of Tradier's 120 are left in the minute |

**Timing.** In the session a refresh runs every 60 s (about 41 calls for NDX+QQQ and 44 for SPX+SPY, three at a time for each market; 80 a minute
allowed of Tradier's 120). Outside it, every 30 minutes.

**What each number is built from.**
- IV: solved from each contract's live bid/ask mid. ORATS' `mid_iv` (hourly) is used only without a two-sided quote. Else the borrowed IV (METHODOLOGY, "IV order").
- Outside cash hours, a quote's IV is solved at its own quote time, then gamma is priced now. Only SPX/SPXW trade overnight (Cboe GTH); every other root's quote time is capped at the close + 15 minutes.
- Open interest: the OCC's from the previous close (end of day), as with every source. Tradier's chains take it between 6:30:00 and 6:31 AM ET on the
  next trading day, one expiry after another (14, 22, 23, 24 Dec 2026; Friday's on Monday). Until then the levels are made from the close before, and the
  notes and briefs name that day. A refresh that sees it change is followed by a whole one every minute until none changes.
- NDX: Tradier's own derived value. Its quote has no time, and it keeps moving after the close, so outside cash hours the last close is used.
  Tradier posts that close between 5 and 6 PM ET. From 4 PM until then the close is Yahoo's ^NDX, used only when it was read within 2 minutes of the bell or
  later and sits within 3% of Tradier's value. Without it the derived value stays and the page says so.

**Checks, every refresh** (raw folder `checks.jsonl`, tallied by `tools/tradier_day.py`):

| ID | Check | 7 Dec 2026, first session |
|---|---|---|
| V1 | Tradier open interest = OCC's, same contracts, same as-of date (OCC's file from before 8 PM ET: it posts the next day's that evening; Tradier's chain from 6:31 AM ET, when its new counts are in) | pass: equal for practically every NDX and SPX contract |
| V2 | every expiry the previous session listed that has not expired is still there, none over 10% smaller | rule of 21 Dec 2026: comparing totals failed whole chains after a big expiry; in the sessions saved to that day no surviving expiry ever shrank. Since 24 Dec 2026 for the SPY and QQQ chains too (whole in every session saved by then): SPY's cut in half moved ES's zero gamma without a word |
| V3 | near-the-money quote age by the server's clock ≤ 120 s | pass: median 1 s (NDX and SPX); the PC clock offset allows for the header's whole seconds (21 Dec) |
| V4 | Tradier's index against Yahoo and the same-day parity forward F0 | 7 Dec, 17 RTH passes: Tradier's NDX sat above Yahoo's ^NDX 1-minute bar every time, while F0 sat inside the bar; SPX: Tradier, F0 and Yahoo within the bar. So the forward path uses F0 (PR 192) |
| V17-V20 | every response kept byte for byte; uploaded nightly, downloaded back and rebuilt | pass (Data health, "Tradier archive"); an answer this PC could not save is counted in amber on the chain's own row |

**What we learned the hard way.**
- 6 Dec: off hours, Tradier's derived NDX kept moving, far from Friday's close.
- 14-21 Dec, 4 PM to about 6 PM ET: with no close posted, the derived NDX could be well off it, and the NQ levels with it. Yahoo's close now fills that gap.
- 7 Dec, 08:00 UTC: Tradier restamped Friday's NDXP quotes to Monday 03:00 ET with unchanged prices. Solved at that time, the NQ daily IV read more than twice too high (PR 186).
- Measured 7 Dec in the session: Tradier calls per minute median 44, the highest 82 over 2 minutes, never fewer than 109 of 120 left.

**Streaming (measured 7 Dec 2026, 17:05-17:07 UTC; no level uses it).** One `POST /v1/markets/events/session` call (a market-data
session, no REST budget after it), then `wss://ws.tradier.com/v1/markets/events` with `filter: quote, trade`. A 120 s sample
of SPX, NDX and the 40 0DTE SPXW/NDXP contracts nearest the money:
- Thousands of quotes and trades. Each contract's quote was updated more than once a second; option quotes
  arrived about a second after their bid/ask time, at worst several seconds; SPX's sooner.
- **NDX is not streamed** (no message in 120 s): it is a derived value, and REST is the only source of it. Under the
  forward path the reference is the parity forward F0 anyway.
- Against REST: the near tier's quotes are 4 s old at the fetch (median, session_watch), but levels are recomputed
  every 60 s, so the refresh, not the quote age, bounds freshness. Open interest is fixed for the day, and IVs move
  slowly within a minute, so a streamed chain would change the levels very little.
- **Decision:** not used for the levels. The stream's real use is the trades: every print with price and size, live,
  with the bid and ask it met, which the nightly tape (timesales) does not have. Since 22 Dec 2026 they are saved
  (`gexpro/trade_stream.py`, the table above). A live flow panel would need its own study first.

## OCC chain (`gexsys/providers/occ.py`)

| What | Where it comes from |
|---|---|
| Open interest | `marketdata.theocc.com/series-search?symbolType=U&symbol={NDX,SPX,QQQ,SPY}`: end of day, all exchanges |
| Vols | Yahoo daily closes of ^VIX1D, ^VIX9D, ^VIX, ^VIX3M (SPX curve) and ^VXN (NDX scale); no skew |
| Prices | Yahoo chart meta for ^NDX, ^GSPC, QQQ, SPY |
| Source label | `occ+vix`, snapshots under `NQ-OCC` / `ES-OCC` |
| Cost | free, no key, no signup; proven from GitHub's servers by the Source probe |

## Previous session's smile (`gexsys/smile.py`, this PC only)

With `GEX_LSE=1` (START.bat sets it) and a key in `%USERPROFILE%\.lse_key` or `LSE_KEY`, each contract instead gets
an implied vol read off the previous session's per-strike smile, fitted from London Strategic Edge's option rows
(roots NDX + NDXP, SPX + SPXW, QQQ, SPY; strikes within 25% of the price; 1 to 46 days). The method is in
METHODOLOGY section 4d. Source label `occ+lse`, snapshots under `NQ-OCCLSE` / `ES-OCCLSE`; the chain's Data health row
and the site's footnote name the credit ("Data: London Strategic Edge").

* Never on GitHub, the hosted build, the archive branch or the repo: `gexsys/config.py` gives the provider no LSE
  client when `GITHUB_ACTIONS` or `GEX_NO_LSE` is set, and tests use synthetic rows only.
* One session's chain is fetched once, after a 1-row probe shows its Greeks have landed, and kept in
  `%LOCALAPPDATA%\gexsys\lse\chains`. When nothing usable has landed for two sessions, or LSE refuses, the VIX-family
  curve is used and the snapshot's warnings say why.
* 0DTE contracts get no vol from it (the engine leaves them out): yesterday's smile is not today's one-day smile.
* The main track record and the TradingView paste stay off this source. Plans from it are frozen before the open
  and graded in their own series (`%LOCALAPPDATA%\gexsys\trackrecord-smile`).

## Today's live smile (`gexsys/livevol.py`, `gexsys/providers/lse_stream.py`, this PC only, since 1 Dec 2026)

In session the same key opens LSE's WebSocket (`wss://data-ws.londonstrategicedge.com`, one connection per key, 16
symbols, 50 GiB a month on the free plan). The app subscribes to the option trades of NDXP, NDX, QQQ, SPXW, SPX and
SPY from 5 minutes before the open to 5 minutes after the close. Each trade carries its price, the underlying price
and LSE's IV.

* Each strike's vol comes from today's trades, 0DTE included (METHODOLOGY section 4d-2). When the stream is down or a
  fit is stale, the previous session's smile is used, then the VIX-family curve.
* Each minute's changed contracts are saved, gzipped, in `%LOCALAPPDATA%\gexsys\lse\stream\<date>`, for good;
  a restart in session reloads them, and `tools/verify_livevol.py` recounts any saved minute independently.
* The stream makes no HTTP calls. Its bytes are counted per month and it stops at 80% of the quota.
* Like the rest of LSE's data it never leaves this PC: no hosted build, archive, repo or GitHub run.
* Graded plans never use it: they freeze from snapshots taken before 09:30.

## The live futures price (`gexsys/providers/lse_stream.py`, `gexpro/live_price.py`, this PC only, since 28 Dec 2026)

On the same connection come NQ and ES (`NASDAQ100.F`, `SP500.F`): a price at each trade, whenever the futures trade, so it now stands
from the evening's open to the next day's close and the option chains join and leave on it. It feeds the price on top, the running
tape and the newest candles; no level uses it.

* Not the exchange's own print: a tick high or low at random, and with most of the volume in the session, not all of it. Accuracy, and what
  happens in a roll week: METHODOLOGY section 11.
* Each minute's trades are saved, gzipped, in `%LOCALAPPDATA%\gexsys\lse\futures\<date>`; a start reads the last two hours back, and
  `tools/verify_live_price.py` recounts every recorded minute from them.
* When it stops, an estimate from Tradier's QQQ and SPY trades stands in and says so. Data health: "Live futures price".
* The page gets each trade as it comes in, over a line that stays open (`/api/live`, `gexpro/live_line.py`). A browser holds such a line back from no website,
  so only a page whose Origin is this very server gets one: LSE's data stays on this PC.

## Funds' daily lists (`feeds/holdings.py`, this PC only, since 29 Dec 2026)

Six funds that trade index options in size publish what they hold: QQQI, SPYI, QQQH and CSHI (NEOS), QYLD and XYLD (Global X). For the few heavy lines
that one of them made, the seller has a name (METHODOLOGY, "Price at the heavy lines").

* Each list is asked for once a trading day, on the morning after it from 6:00 AM ET, ten seconds apart. Any answer counts as that day's, a refusal or one that
  breaks off too: it is written down and not tried another way. A site that hangs up without an answer is tried three times that day. After five such days in a
  row that fund is not asked any more.
* Every answer is kept byte for byte in `%LOCALAPPDATA%\gexsys\fund_lists\<fund>`. Nothing of the lists leaves this PC: no hosted build, archive, repo or
  GitHub run.
* A list says what a fund held at one time of one day. What it traded since is not in it. Data health: "Fund lists".

## The order books of QQQ and SPY (`gexsys/providers/moomoo.py`, `gexsys/providers/moomoo_push.py`, `gexpro/order_book.py`, this PC only, since 29 Dec 2026)

Level 2: the orders waiting in QQQ (for NQ) and SPY (for ES) on Nasdaq and NYSE Arca, up to 60 prices a side, as bars beside the price in the Cockpit's views,
and what waits at a level in its bubble, in the ladder and in a level's alert. Off until the owner connects their own free moomoo login (Settings, Level 2). No level, grade
or study reads it, and it decides nothing about when an alert rings.

| Address at `https://webapi.moomoo.com` | Used for | How often |
|---|---|---|
| `/oauth2/register`, `/oauth2/token` | the sign-in, on moomoo's own page (OAuth with PKCE) | when Connect is pressed; renewed every two hours while it is used |
| `/api/v1.0/quote/permissions` | what this login may read, for Data health | once after a start |
| `wss://webapi-quote.moomoo.com/ws` | the books, sent by moomoo as they change (one line, `order_book` of QQQ and SPY and nothing else) | open from 30 minutes before the cash open to the cash close while the app runs, at other times while a view of the Cockpit shows a live picture and two minutes after; a look a second is taken from it |
| `/api/v1.0/quote/order-book` | the book, asked for | every 5 minutes for each market, to check the line; while the line is shut or does not fit, at most 30 requests a minute in all, and more slowly after each refusal: the limit is far under the 100 a minute of moomoo's documents, and its number is not published |

* Reading quotes only (`quote:read`). A sign-in that allows anything else, however it is written, is thrown away, and no other address is ever asked.
* `%USERPROFILE%\.moomoo_login` holds what renews the sign-in for about two weeks, never a password. Disconnect deletes it on this PC; how the login itself ends: [SECURITY.md](SECURITY.md).
* Nothing of the book is stored: the looks of the day are in memory until the app closes, and it never leaves this PC: moomoo gives it for personal, non-commercial use, and free "during the promotion period".
* Its answers were known from moomoo's documents (read 29 Dec 2026); the first with a login, on 30 Dec 2026, look the same. Data health: "Level 2 order book", which also says whether the line or the asking gives the book. Recount:
  `tools/verify_order_book.py`. The math: [Level 2 beside the price](methodology/11-live-price.md#level-2-beside-the-price-gexproorder_bookpy-29-dec-2026-this-pc-only) and
  [Level bubbles](methodology/11-live-price.md#level-bubbles-gexprolevel_bubblespy-30-dec-2026-this-pc-only).

## Logins and outside requests (`gexsys/providers/base.py`)

* A login goes to the address it was made for and nowhere else: it does not go along with a redirect and stands in no URL. The watchdog's GitHub token
  goes along inside `api.github.com` only.
* A server may repeat a login in its answer: `[key]` stands in its place in every error, log line and kept refusal (`without_logins`).
* A redirect is followed only by https and to a name on the internet: bare numbers, names without a dot (this PC's own, for example) and names with an ending of a
  private network (`.local`, `.lan`) are refused. The app, the jobs on GitHub and the recounts that read from outside set this rule when they start
  (`guard_redirects`). The funds' lists stay at their own two sites besides.
* Every answer to a web request has an end: one that is not complete after one to two minutes, or is larger than 64 MB, counts as a request that failed. So has a
  message on a live line (LSE, Tradier's trades, moomoo), after a minute: the line is closed and made anew. A refusal is told by its number and the standard phrase
  for it, not by the words that come beside the number; Tradier's reason for a refused key and the error codes of LSE and moomoo are shown with it.
* By plain http the app asks only itself (`http://127.0.0.1:8765`), and a webhook if the owner's own address for it says so.

## Why SPY and QQQ are included

A lot of the S&P and Nasdaq-100 options positioning sits in the ETFs, not only the indexes. QQQ in
particular is much larger than NDX options, so NDX alone missed most of the Nasdaq hedging flows. On
2026-10-23, adding QQQ moved NQ's net gamma from -$1.7B to -$10.0B per 1% move, and adding SPY moved
ES from -$56B to -$69B.

How an ETF option joins the index chain (`provider.include_etf`, on in both free configs):

* ratio r = index price / ETF price, from the same price snapshot (about 10 for SPY, 41 for QQQ);
* strike × r, kept exact for the math and grouped with the nearest listed index strike (within 0.75 of
  the usual strike spacing) for levels, walls and max pain;
* open interest and volume ÷ r, so 10 SPY contracts count as 1 SPX contract;
* the ETF's own IV is kept; gamma is recomputed at the index price.

Because option gamma scales as 1/r when price and strike both scale by r, the converted contract has
**exactly** the ETF option's own dollar gamma (checked on live data and in
`tests/test_free_sources.py`). Walls, max pain and put/call ratios are then all in index-contract
units. If the ETF chain fails to load, the levels come from the index alone, with a warning.

## Free sources considered (2026-10-23)

| Source | Why not used |
|---|---|
| CME's website (futures-options OI, settlements, quotes) | blocks scripts, and CME's terms forbid scraping |
| Yahoo Finance | removed: SPX open interest missing near the money, all OI blanked overnight |
| tastytrade API (free brokerage account) | needs an account; real-time status and futures-options OI for API users not confirmed |
| Paid feeds (Databento, ThetaData, Massive, IBKR data) | not free. Tradier, Schwab and Databento adapters were built earlier and removed |
| Cboe delayed quotes | refused GitHub's servers (HTTP 403); removed from the project in November 2026 |
| NQ's and ES's own order book (looked for on 29 Dec 2026) | nothing free carries it. It comes with some funded futures accounts, whose programs can also place orders; QQQ's and SPY's books stand in |

## CSV adapter (any other source)

Required columns: `root,type,strike,expiration,multiplier,open_interest`.
Optional columns: `symbol, expiration_time (ISO with offset), bid, ask, last, quote_time, iv, gamma, delta, volume, underlying_price, underlying_time`.
Multipliers: 50 for ES options, 20 for NQ, 5 and 2 for the micros. Timestamps need a timezone offset.
`tests/data/es_fop_sample.csv` is **hand-made test data**, not market data.

## Licensing

* `storage.store_raw` defaults to `false`, so only derived numbers are written to disk.
* London Strategic Edge values stay on this PC (see above) and are shown with their credit.
* moomoo's order books are for the owner's own use on this PC: never stored, published or passed on.

## Other free feeds (not used for option levels)

| Source | Used for | Where |
|---|---|---|
| Yahoo Finance futures candles | the charts, the levels' futures ratio, the touches in the Alpha Ledger. On a day with an early close it has none from midnight ET to 9:30 AM (NQ and ES on 27 Nov 2026, six contracts on 24 Dec), on a cash holiday none at all (26 Nov), and they do not come later; its last trade, 10 minutes old, goes on. The chart names the missing hours (`gexsys/heatmap.py` `holes`), and a VWAP that starts after them says from when. Its 5- and 15-minute answers can lack bars its 1-minute answer has the trades of (27 Dec 2026, 11:45 PM ET to midnight): those are made from the minutes (`fill_from_minutes`). Its 1-minute answer lacks minutes too (29 Dec 2026, 11:59 PM to 12:08 AM ET, NQ and ES): on the owner's PC the live feed has them (`with_feed`), on the hosted site the hole stays | `gexsys/heatmap.py`, `gexsys/basis.py` |
| Yahoo Finance | index, sector and stock closes for the weekly recap; Screener prices | `feeds/weekinfo.py`, `feeds/drivers.py`, `trackrecord/prices.py` |
| Nasdaq.com calendars | past earnings with the surprise, economic data with actual vs consensus (this PC's weekly recap: the releases the hosted build matched, below; no past earnings); the Screener's next 30 days of report dates | `feeds/weekinfo.py`, `feeds/drivers.py` |
| Robinhood earnings list (public, no key) | each Screener stock's next report date and whether the company confirmed it | `feeds/drivers.py` |
| Google News RSS | headlines from the week's biggest days, shown with their source | `feeds/weekinfo.py` |
| Nasdaq.com economic calendar | the actual figure beside a High- or Medium-impact US release; read on GitHub only, this PC copies the hosted build's matches | `feeds/results.py` |
| Yahoo Finance `^VIX9D` `^VIX` `^VIX3M` `^VVIX` | the VIX curve on the News page, delayed | `feeds/vixcurve.py` |
| TreasuryDirect | coupon auctions: coming ones and results | `feeds/auctions.py` |
| federalreserve.gov | FOMC dates, monetary policy releases, speeches | `feeds/fed.py` |
| FRED `WALCL`, Treasury Fiscal Data (TGA), NY Fed (reverse repo) | net liquidity; FRED refuses this PC (HTTP 403), so it copies the hosted build's value | `feeds/liquidity.py` |
| CFTC Traders in Financial Futures | E-mini positioning, two reports a week since 16 Dec 2026 (Monday's data out on Wednesday, Wednesday's on Friday; before, Tuesday's on Friday) | `feeds/positioning.py` |

Each one is optional: if a source fails, its sentence or card is left out and the rest still works.
