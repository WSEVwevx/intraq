# Project map: to change X, open Y

Read this before searching. `tests/test_map.py` keeps it true: every path written here exists, every Python module in the
five packages and every file of the page's code is listed, and so is every `/api/` route. Names, not line numbers: grep the
name, then read with an offset. The developer dashboard (`/dev`, Code) searches it too.

The product is INTRAQ (called GEX PRO until 18 Dec 2026). The package `gexpro`, the data folder `gexsys` and the `GEXPRO_*`
settings keep their names (the repositories are `intraq` and `intraq-data`, were `gex-pro` and `gex-pro-data`); history files (journal, decisions, study definitions) keep the old one.

## Packages (who may import whom: `tests/test_architecture.py`)
| Package | Owns | Imports |
|---|---|---|
| `gexsys/` | options data, the GEX math, levels, mapping, the TradingView paste, Bias replay, heatmap | nothing else here |
| `feeds/` | news, posts, ticker quotes, Screener, CFTC positioning | nothing else here |
| `briefings/` | the NY AM / Asia briefs and the weekly recap | nothing else here |
| `trackrecord/` | plans frozen before 09:30, graded after the close; the expected-move backtest | nothing else here |
| `gexpro/` | the app shell: local server, hosted build, archive, studies, Data health | the four above |

## Modules
### gexsys (the GEX engine)
| File | Owns |
|---|---|
| `gexsys/__main__.py` | engine-only command line (`python -m gexsys`); the app is `python -m gexpro` |
| `gexsys/alerts.py` | service-side alerts Pine cannot see (recalc shifts, regime change, staleness) |
| `gexsys/audit.py` | live data audit, `python -m gexsys audit` |
| `gexsys/basis.py` | index -> futures: the contract the levels are in (NQ1!'s, `marketcal.chart_contract`: the next one from the roll date), its measured basis on Yahoo's bars of that contract (NQH27.CME / ^NDX; NQ=F only when it matches), else its carry model; the overnight futures-implied price |
| `gexsys/bias.py` | the daily bias: rule-based reading of positioning |
| `gexsys/helper.py` | long calculations (the level bands, the edge tests, the pin counts) in a second, low-priority Python process, so they never hold up a page or a levels pass; same numbers, and done in the app's own process when it cannot run |
| `gexsys/kept.py` | what the readers of saved snapshots took from them (`session.py`, `heatmap.py`), written to the data folder's `kept` for the next start: one file per day and reader, read again when the snapshot or the reader's code changed |
| `gexsys/component.py` | the GEX component: market workers, its routes `/api/all` `/api/levels` `/api/markets` `/api/pine` `/api/indicator` `/api/bias-history` `/api/heatmap` `/api/levels-at` (the Cockpit replay's levels at a past time, from the newest snapshot saved by then: `gexsys/session.py` `levels_at`) `/api/levels-day` (a whole futures day of them in one answer, every 5 minutes to the cash close, with the day's moves: `levels_day`) `/api/hedging` (the News page's hedging dates, from `marketcal`), its Data health rows, and `build_static` (hosted `all.json`, `indicator.json`, `hedging.json`, `heatmap-{M}-{tf}.json`, `bias-history-{M}.json`, `levels-day-{M}.json`, the pine paste files) |
| `gexsys/config.py` | market config loading and validation (`configs/*.json`) |
| `gexsys/engine.py` | the GEX calculation (`compute`): every option's gamma, added up by strike and by expiry; the gamma profile and zero gamma (`gamma_profile`, `find_crossings`) |
| `gexsys/export.py` | the TradingView payload text |
| `gexsys/extras.py` | extra levels beyond the core set: the first expiry's C1, P1, Ab1 and flip (`nearest_expiry_levels`), max pain; the expected moves, what options charge for each coming session (`priced_days`, shown on News) |
| `gexsys/regime.py` | the regime's label: a side only when five guesses about the dealers' side agree (`studies/regime_vote/v1.json`) |
| `gexsys/session_move.py` | the session's one expected move, read at the last close and held to this one |
| `gexsys/quant/stats.py` | Quant tab: plain-Python statistics (realized and Parkinson variance, moments, coverage, Wilson, histogram) |
| `gexsys/quant/garch.py` | Quant tab: GARCH(1,1) with Student-t errors, maximum likelihood (Nelder-Mead), no numpy |
| `gexsys/quant/history.py` | Quant tab: Tradier daily NDX/SPX/VIX history cache (this PC only; only new days fetched) |
| `gexsys/quant/desk.py` | Quant tab: the Vol desk and the session's move from plain inputs (`studies/quant/v16.json`) |
| `gexsys/quant/edge.py` | Quant tab: the Edge lab's system-signal rows (bias, walls, band width, pin): verdicts at the Sidak level over every registered try; the band and pin session counters (also used by `tools/band_studies.py`) |
| `gexsys/quant/options.py` | Quant tab: Options: the at-the-money smile (ours, Tradier's, LSE's trades), the straddle's Greeks, a one-day Taylor P&L and the parity gap, from the newest saved Tradier chain pass; local only |
| `gexsys/quant/regime.py` | Quant tab: Regime: a 2-state HMM (calm/stormy) on 5-minute futures returns, fitted on earlier sessions, filtered probabilities only, and the Bayes switch chance after a big print |
| `gexsys/quant/strategies.py` | Edge lab strategies: four hypothetical rules (`studies/rules/*_v1.json`) run by the rule tester's runner, their statistics (Newey-West, Deflated Sharpe, half-Kelly) and the NDX-SPX Engle-Granger test |
| `gexsys/quant/odds.py` | Quant tab: Level odds: the frozen plan's levels as first-passage touch chances, beside the graded record's touch and hold rates |
| `gexsys/quant/day.py` | Quant tab: Levels through the day: how far each level moves from one half-hour to the next, and the touch odds at each half-hour against what happened (the levels ledger and the archive's index 1-minute bars) |
| `gexsys/bands.py` | level bands: each level's 80% range when open interest, IV and the ETF ratio move; the background runner (docs/METHODOLOGY.md 4f) |
| `gexsys/clock.py` | the charm clock: today's chain repriced at later times in the session (time decay only; docs/METHODOLOGY.md 4e) |
| `gexsys/freshness.py` | how old each number may be before the site says it is behind, by session state (levels, candles, stock prices); the levels ledger's age limits; sent to the page as `freshness` |
| `gexsys/heatmap.py` | Heatmap data: candles (minutes Yahoo leaves out from this PC's live feed, `with_feed`) + GEX history; local folders + the hosted build's columns |
| `gexsys/hosted.py` | local app only: reads the hosted build's public files (archive index, Bias replay) |
| `gexsys/indicator.py` | the Pine source as shown on the Indicator page |
| `gexsys/ladder.py` | the Live table: exposure by strike and expiry |
| `gexsys/levels.py` | the levels picked from the calculation: call wall, put wall, abs gamma (`summarize`), and the ranked C1, P1, Ab1 and on (`ranked_levels`) |
| `gexsys/steady.py` | holds a wall where it was until another strike is clearly bigger or price crosses it (`studies/wall_hold/v2.json`) |
| `gexsys/heavy.py` | the heavy lines (the ten ranked over all expirations of 45 days, `summary["ranked"]`): what each is made of and what is left after the next settlement (`made_of`, saved with each calculation as `heavy`), the lines of a futures day's calculations (`day`), which one has the name "the heaviest" (`heaviest`) |
| `gexsys/arrivals.py` | when a contract's open interest came: OCC's public files of the evenings saved here, one session against the one before (`table`, kept in one file by `kept`) |
| `gexsys/mapping.py` | index price → futures price (frozen at 09:30 for the plan) |
| `gexsys/marketcal.py` | the only source of sessions, holidays, early closes, DST, rolls, expiry times; the hedging calendar (`hedging_dates`: monthly expiry, quad witching, VIX expiry, the roll, the quarter-end collar reset) |
| `gexsys/models.py` | the typed data model |
| `gexsys/normalize.py` | chain validation and normalisation |
| `gexsys/pipeline.py` | one cycle: fetch → normalize → GEX → levels → mapping → payload → store → alerts |
| `gexsys/pricing.py` | option prices, Greeks, the IV solver |
| `gexsys/strike_vol.py` | one volatility per strike and expiration of a quoted chain, from its option out of the money; strikes without a quote from the ones beside them (docs/METHODOLOGY.md 4b); the engine, the bands and the ETF options use it |
| `gexsys/parity.py` | quoted chains: the V5 quote filter, forward and discount per (root, expiry) from put-call parity (V6, V7), Black-76 on each expiry's own forward, gamma with respect to spot, the carry between two settlement days; used by the engine when `engine.forward_math` is on (on in configs/free_*.json since 7 Dec 2026; `gexsys/pipeline.py` runs it on the Tradier chain only) |
| `gexsys/providers/base.py` | provider interface, HTTP retries, rate limits |
| `gexsys/providers/common.py` | shared chain helpers: series, index/ETF pairs, rates, ETF options on their own forwards, ETF merge |
| `gexsys/providers/csvfile.py` | CSV chain adapter (CME futures options exports) |
| `gexsys/providers/lse.py` | London Strategic Edge client: local only, keyed (`~/.lse_key`), never on GitHub |
| `gexsys/providers/lse_stream.py` | LSE's live WebSocket, one per app: NQ and ES at each trade whenever the futures trade (`futures`: minutes and the last price, read back after a start), the option chains in the session only, newest trade per contract; saved minutes kept for good, bytes capped at 80% of 50 GiB a month; local only |
| `gexsys/providers/tradier.py` | the owner's Tradier chain: full quotes, local only (`~/.tradier_key`, `GEX_TRADIER=1`), read-only, OCC fallback; tiers: 0-7 DTE every refresh (60 s in the session), later expiries every 5 min, expirations once a day |
| `gexsys/providers/tradier_replay.py` | saved Tradier responses served back to the provider with their own Date header (no network): the loader `tools/replay_recount.py` and the flow test share |
| `gexsys/providers/tradier_raw.py` | every Tradier response kept byte for byte, for good (`%LOCALAPPDATA%/gexsys/tradier_raw/`), durable writes, never deletes |
| `gexsys/datachecks.py` | data checks V1-V4 on the Tradier chain (OI vs OCC, complete chain, quote age by the server's clock, spot vs Yahoo) |
| `gexsys/providers/occ.py` | the chain: OCC open interest + VIX-family vol per expiry + Yahoo prices; each distinct raw file kept gzipped in `%LOCALAPPDATA%/gexsys/occ_cache/raw/<UTC day>/` (never rewritten) |
| `gexsys/providers/synthetic.py` | deterministic chains for tests and demos |
| `gexsys/publish.py` | scheduled TradingView payload publishing |
| `gexsys/replay.py` | historical replay of the calculations |
| `gexsys/service.py` | market workers: background refresh, keep-last-good, the 30-minute paste |
| `gexsys/session.py` | session context: what changed today, levels at the open, the 9:30 plans of the sessions before (`prior_plans`, the paste's `HO`), reactions, the weaker ranks that get a line (`weaker_ranks`), each rank's share of the modeled gamma at a past time (`level_shares`) |
| `gexsys/why.py` | why a level moved: each change split into open interest, price, ETF conversion, contracts in or out, IV and time against the pass before (saved as `summary["why"]`, shown under "What changed today" and on the Cockpit's change tooltips) |
| `gexsys/smile.py` | per-strike IV smiles from the previous session (LSE), local only |
| `gexsys/livevol.py` | today's smiles from the live stream (0DTE included), with a cross-check of LSE's IVs against the trade prices; local only |
| `gexsys/atomic.py` | whole-or-nothing file writes, one temporary file per writer (the 1 Dec ES failure) |
| `gexsys/logfmt.py` | the one log line format, stamped in UTC with its zone |
| `gexsys/storage.py` | snapshot storage, one JSON per calculation (`%LOCALAPPDATA%/gexsys/snapshots/{M}-{SOURCE}`) |
| `gexsys/timeline.py` | the Bias replay: levels minute by minute, no hindsight |

### feeds
| File | Owns |
|---|---|
| `feeds/component.py` | routes `/api/news` `/api/posts` `/api/quotes` `/api/screener` `/api/macro`; hosted `news.json` `posts.json` `quotes.json` `screener.json` `screener-charts.json` `macro.json` |
| `feeds/auctions.py` | Treasury coupon auctions: next ones, last result against its 6-auction average |
| `feeds/drivers.py` | Screener: the stocks that move NQ and ES; earnings dates from Robinhood and Nasdaq.com merged by `merge_earnings` ("est." until the company confirms); `HONEST`, the User-Agent every api.nasdaq.com request sends |
| `feeds/fed.py` | FOMC meetings, blackout, last speech and release, this week's speakers |
| `feeds/forexfactory.py` | the economic calendar |
| `feeds/holdings.py` | what six funds say they hold (NEOS: QQQI, SPYI, QQQH, CSHI; Global X: QYLD, XYLD): reads their own daily lists (`parse`), asks for each once a trading day and keeps every answer byte for byte in `<state>/fund_lists/` (`FundLists`); this PC only, nothing of them on the hosted site |
| `feeds/hostswitch.py` | `GEX_OFF_HOSTS`: keep this PC off named hosts (`install()` refuses them at name lookup for every fetch once the app serves) |
| `feeds/kept.py` | one source's last good copy, its time and its last error: what `macro.py` is made of |
| `feeds/liquidity.py` | Fed assets less Treasury cash and reverse repo |
| `feeds/macro.py` | the News page's backdrop: one payload from the parts, large names about to report; what this PC copies from the hosted build |
| `feeds/positioning.py` | CFTC Traders in Financial Futures |
| `feeds/quotes.py` | ticker quotes (Yahoo) |
| `feeds/results.py` | a release's actual figure from Nasdaq.com's calendar, by an exact match or not at all |
| `feeds/truthsocial.py` | Truth Social posts (refuses GitHub; see Data health) |
| `feeds/vixcurve.py` | VIX9D / VIX / VIX3M ratios and VVIX |
| `feeds/weekinfo.py` | what the weekly recap reads |

### briefings
| File | Owns |
|---|---|
| `briefings/backdrop.py` | what a brief says beside its levels: results, auctions, the Fed, large reports, positioning |
| `briefings/component.py` | route `/api/briefings`; hosted `briefings.json` |
| `briefings/compose.py` | brief text from a data snapshot |
| `briefings/morning.py` | the five-block brief (Asia 19:00 ET the evening before, NY AM before the open) |
| `briefings/schedule.py` | when each brief is due |
| `briefings/weekly.py` | the weekly recap |

### trackrecord
| File | Owns |
|---|---|
| `trackrecord/component.py` | routes `/api/trackrecord` `/api/pastes`; hosted `trackrecord.json` `pastes.json`; plans and grades on branch `track-record` |
| `trackrecord/backtest.py` | expected-move backtest from vol indexes |
| `trackrecord/reach.py` | how often past sessions went as far as a level (the NY AM brief's odds); history in `reach.json`, recounted by `tools/verify_track.py` |
| `trackrecord/prices.py` | daily bars and vol closes for grading (Yahoo) |
| `trackrecord/reactions.py` | first-touch reactions vs random strikes; `trackrecord/corrected_minutes/` replaces, on reading, the bars of 5 sessions saved on another contract |
| `trackrecord/score.py` | the plan and its grade |
| `trackrecord/wall_slip.py` | the walls read a second way: held when price never went further through than 5% of the expected move (`studies/wall_slip/v1.json`); reads graded files, writes none |
| `trackrecord/smile_series.py` | the smile estimate's own record, route `/api/trackrecord-smile`, local only; a plan frozen over an hour after its 10:00 freeze is rebuilt (`late`, shared with the OCC record and the look-ahead audit) |
| `trackrecord/occ_series.py` | the OCC estimate's own record: written on GitHub (`OccPublicRecord`, in the folder occ of branch `track-record`, hosted `trackrecord-occ.json` `pastes-occ.json`, from 25 Nov, backfilled from the archive); this PC's read-only copy from git (`OccMirror`, route `/api/trackrecord-occ`); late freezes are rebuilt |
| `trackrecord/tradier_series.py` | the Tradier levels' own record (fix 1, 12 Dec 2026), route `/api/trackrecord-tradier`, local only: frozen from this PC or the 9:20 AM cloud capture (live when GitHub's upload time `cloud_seal` is within the live window), waits for the cloud pull (`defer`), rebuilt/backfilled apart, paired with the OCC record (`studies/tradier_vs_occ_v1.json`) |
| `trackrecord/weeks.py` | a week of 09:30 pastes as one paste |
| `trackrecord/files.py` | a record's folders of small files: each file is opened once per version (its time and size come with the folder listing) |
| `trackrecord/joined.py` | the Alpha Ledger: the records above read as one, a plan per session and market (live before rebuilt, then Cboe, Tradier, OCC), never rewritten; routes `/api/alpha-ledger` `/api/alpha-pastes`, hosted `alpha-ledger.json` `alpha-pastes.json` (public records only); on this PC an answer is kept until a file behind it changes; recounted by `tools/verify_alpha.py` |

### gexpro (the app shell)
| File | Owns |
|---|---|
| `gexpro/__main__.py` | the command line: `serve` (START.bat; `--window` adds the idle stop), `build-site` (hosted site), `archive`, `rawsave` |
| `gexpro/components.py` | the component contract and the list of components (`default_components`) |
| `gexpro/context.py` | what components read from each other (brief snapshot, pre-open levels) |
| `gexpro/server.py` | the local website, http://127.0.0.1:8765: takes its address, starts what the first screen asks for, then the rest behind it (each address waits for its own part); `/api/heartbeat` (the page, every 15 s) and the idle stop for the app window (never from 05:00 ET to 30 min after the close, nor when the next session opens within 20 h: weeknights and Sunday evening) |
| `gexpro/awake.py` | keeps the PC and its screen from idle sleep (Modern Standby) from 05:00 ET to 30 min after the close on trading days and through the night before a session (owner, 6 Dec; Windows `SetThreadExecutionState`); state in `/api/about` `awake` |
| `gexpro/dev.py` | the developer dashboard, this PC only: its answers (`/api/dev/run`, `/api/dev/log`, `/api/dev/files`, `/api/dev/notes`, `/api/dev/since`, `/api/dev/works`, `/api/dev/replay`, `/api/dev/versions`, `/api/dev/tests`, and `POST /api/dev/mark`, `/api/dev/idea`, `/api/dev/skin`, `/api/dev/replay`, `/api/dev/tests`), the pages under `/dev`, what a log message means (`MEANS`), each file's tests and changes (`count_code`) and the branches still being built (`works`); `Versions` reads INTRAQ's pages as they were at any commit from git and serves them at `/dev/was/<commit>/`; `Replays` plays a saved day beside the app in a process that ends with it; `TestRuns` runs a file's tests by a click, never around a session; the ideas, the new looks, the owner's marks and the owner's own (`mine.json`) live in `notes/ideas/` and `notes/looks/`, what waits for the owner in `notes/todo.json` |
| `gexpro/about.py` | the version (`gexpro/__init__.py` `__version__`, pyproject matches), the About card (`/api/about`, `POST /api/about/open-folder`, hosted `about.json`), the data folder `%LOCALAPPDATA%\gexsys`, the rotating log, and `python -m gexpro backup` / `restore` |
| `gexpro/passcheck.py` | the Levels page's "Recounted" chip and its Data health row (local only, when Tradier is on): the newest Tradier pass of each market recounted by `tools/verify_tradier.py` in its own process, every 5 minutes at most, day and night, below normal priority; route `/api/passcheck` (each market's last verdict and the pass it names); kept in `passcheck.json` beside the snapshots |
| `gexpro/mathcheck.py` | the Math check card and its Data health row (local only): every recount step of `tools/check.py` (`--local --only=<step>`; the list is `CHECKS`), run by the app after each cash close and by `POST /api/mathcheck/run`; `/api/mathcheck` answers the last run and the schedule (needs the `X-GEX-Action: 1` header); the last run and a history kept in `mathcheck.json` beside the snapshots |
| `gexpro/window.py` | the desktop app: `pythonw -m gexpro.window` starts the service hidden (or reuses it) and opens an Edge app window as soon as the address is taken; outside the session hold (05:00 ET to 30 min after the close, or the next open within 20 h) the service stops 3 minutes after the last window closes, never mid-write. The shortcut: `python tools/make_shortcut.py` |
| `gexpro/site.py` | the hosted build: every component's files into `data/`, plus `stamp.txt` |
| `gexpro/health.py` | Data health: route `/api/sources`, hosted `sources.json` |
| `gexpro/archive.py` | the history archive (branch `archive`), route `/api/archive`, hosted `archive.json`; also adds the hosted levels ledger's finished days (`ledger/{M}-OCC/{day}.jsonl.gz`, once each) |
| `gexpro/rawsave.py` | the morning save of raw OCC/Yahoo inputs (branch `raw`) |
| `gexpro/occ_seed.py` | the OCC record's backfill from the `archive` branch (plans, 09:30 pastes, 1-minute bars from 25 Nov), what counts as the occ+vix series, and the git copy for this PC |
| `gexpro/tradier_archive.py` | the Tradier archive (local only, when Tradier is on): each night packs every complete ET day of the saved responses (verbatim tar + compact `.jsonl.xz`), checks V20, uploads to the PRIVATE repo intraq-data (release `YYYY-MM`, manifest in git), downloads back (V19); disk report V21; never deletes |
| `gexpro/far_chain.py` | the expiries past the levels' 45 days (local only, when Tradier is on): every one of NDX, QQQ, SPX and SPY saved about hourly in the session (`slots`: 10 minutes after the open to 15 before the close), byte for byte in `%LOCALAPPDATA%/gexsys/tradier_raw_far/`, archived nightly as `NDX_FAR` and `SPX_FAR`; no level, page or study reads them yet; state `far_chain.json`, a Data health row |
| `gexpro/trade_stream.py` | every option trade near the money with the bid and ask it met, live from Tradier's stream (local only, when Tradier is on; one stream per account, so never in the cloud): up to 400 contracts of NDX + QQQ and of SPX + SPY, chosen again every 5 minutes from the newest saved chains; saved a file a minute in `%LOCALAPPDATA%/gexsys/tradier_raw_stream/`, archived nightly as `NDX_STREAM` and `SPX_STREAM`; no level, page or study reads them yet; the ETFs' own newest prices for the live price (`recent_mids`), outside the session with their bid and ask once a second while a page shows it (`look`); state `trade_stream.json`, a Data health row |
| `gexpro/live_line.py` | a line that stays open between the app and a page (a WebSocket, standard library only): who may open one (only a page of this very server), its first answer, its messages, when the page is gone; `gexpro/server.py` opens it for the address a component names in `lines()` |
| `gexpro/live_price.py` | the live futures price (local only, whenever the futures trade): the futures' own feed from `lse_stream.py` in the levels' contract (`fit`, `fed`), else an estimate, QQQ (NQ) or SPY (ES) now, from `trade_stream.py`'s `recent_mids`, on the scale of the futures' newest free minutes (`basis.futures_points`), else the newest calculation's own futures price moved by that ETF; and the live candles after the last free one (`joined`, `candles`, drawn by the Cockpit's Director and price chart, `ckEst`, and by the Heatmap page, `estBars`; `grow` moves the last one); sent to the page at each trade on the open line `/api/live` (`line`, `ticks`; one thread, `_speak`, tells all open pages, so the feed never waits for them; the page's side `lineOpen`, `lineTake`, `lineJoin`), or asked once a second when there is none (`/api/live-price`, `loadLivePx`; `?since=` the last free candle), for the bar on top (`ckLive`, `ckTick`), those charts and the level alerts; one row a minute in `%LOCALAPPDATA%/gexsys/live_price/{day}.jsonl`, set against the futures' minute bars after the close (the day's miss, on its Data health row); recounted by `tools/verify_live_price.py` |
| `gexpro/visits.py` | the one rule for what price did at a line: came to it, turned, went through (no clock, no file, no memory); the level watch, Director's finish lines and the heavy lines' trial all use it |
| `gexpro/level_watch.py` | the level watch (local only, when Tradier is on), route `/api/level-watch`: today's visits to the ten heavy lines and to the levels with a name, the heaviest line, what each line is made of, the trial's count; counted again at each ask from the saved calculations and minutes; closes the trial's days; a Data health row |
| `gexpro/heavy_trial.py` | the trial of the heavy lines (`studies/heavy_lines/v1.json`): each day's first visits, heavy and ordinary, written once after its close in `<state>/registered/heavy_lines_v1/`, and the one test at 300 visits (run by `gexpro/registered.py`); recount `tools/verify_heavy.py` |
| `gexpro/holders.py` | who sold a heavy line, where a fund's own list says so (`named`, the rule), and from when a day's lists are out (`day_out`); the level watch puts the name into its answer; this PC only; two Data health rows; recount `tools/verify_holders.py` |
| `gexpro/day_replay.py` | replay mode, `python -m gexpro.day_replay --day 2026-12-21`: a saved Tradier day played through the real engine, server and page on its own port (8770) with its own clock and temporary folder; no request, program or paste leaves it, and every page is marked REPLAY. Routes of its own: `/api/replay`, POST `/api/replay/next` (`--speed 0`: one pass at a time) and `/api/replay/stop`; what the day did not save answers "not part of a replay" |
| `gexpro/page_errors.py` | script errors in the page, recorded on this PC (`%LOCALAPPDATA%/gexsys/logs/page-errors.jsonl`, sent by POST to `/api/page-error`): a script at the top of `index.html` sends uncaught errors, scripts that did not load and what a card's own catch hid (`offline(e)`); a Data health row; the hosted page never sends |
| `gexpro/cloud_capture.py` | Tradier while this PC is off: the capture times (10 min before the open, every 15 min, 20 min after the close; marketcal), the PC's `PC_ACTIVE_UNTIL` heartbeat that makes the cloud skip (its last good pass + its cadence + 3 min, never the 9:20 seal, which runs every trading day), the capture's pace (both markets at once on one limiter: at most 115 calls in any 60 s, `WindowLimiter`; 90 a minute at the seal), every expiry past 45 days once with the session's last capture (`later_expiries`, brought back to `%LOCALAPPDATA%/gexsys/tradier_raw_cloud_far/`), overnight ES every 30 minutes, 6 PM to 9 AM ET (`night_slots`; passed over when the month's free minutes are needed for the day captures left in it, `night_affordable`), the Tradier record graded an hour after the close from the day's seal (`grade`; the pull keeps it where this PC has no file for the session, never over one), the levels-ledger rows each capture writes for the slots since its previous one (writer `cloud`, inside its tar.gz; the pull adds them where this PC has no row, with GitHub's upload time as `proof`), the capture run in the PRIVATE repo intraq-data (`capture.yml` there, its own `TRADIER_KEY` secret), and the PC's pull every 10 min back to the day before its last good pull (SHA-256 checked, never overwrites, snapshots marked `capture: cloud` and sealed with GitHub's upload time `cloud_seal`, raw responses copied to `%LOCALAPPDATA%/gexsys/tradier_raw_cloud/` for the tape, never re-archived); `ready(d)` for the Tradier record; Data health row with the month's Actions minutes and failed runs in a row |
| `gexpro/ghosts.py` | the Cockpit's "Today against the sessions before" (local only, route `/api/ghosts`): up to 21 finished sessions, each with its saved 1-minute futures bars and the move its own 9:30 plan had priced (the Alpha Ledger's order, `join`); one without them is left out with the reason. The page counts and words them (`dashboard/js/ghosts.js`) |
| `gexpro/flow_study.py` | who bought, who sold (`studies/positioning_v2.json`, local only, route `/api/flow`): today's count from the live stream and the dealer gamma it adds, beside the assumed one; the dealer-sign test: the 11:00 AM ET pass rebuilt and checked the same day (`%LOCALAPPDATA%/gexsys/flow/pass/`), the morning's trades added once the tape is final |
| `gexpro/record_backup.py` | the Tradier record's copy in the PRIVATE repo's branch `track-record-tradier` (contents API through `Gh`); pending to graded allowed, any other change to a written file refused and shown; also the levels ledger's copy (branch `ledger`, nothing replaced) |
| `gexpro/ledger.py` | the levels ledger (14 Dec 2026): one row per market, source and paste slot (`gexsys/publish.py` `slots_between`; a ledger day is the Globex day): the newest calculation at or before the slot within its age limit, every level in index and futures points, the mapping in force, the paste frozen for that slot; `%LOCALAPPDATA%/gexsys/ledger/{M}-{SOURCE}/{day}.jsonl`, append-only (OS file lock), a row or a reason for every slot from 15 Dec, backfilled before; each paste kept as published in `ledger/pastes/{M}/{day}.jsonl` (rows can wait for the cloud pull); finished Tradier days copied as `.jsonl.gz` to the PRIVATE repo's branch `ledger`; a Data health row per source; audit L13, L14. The hosted build (writer `hosted`, the OCC estimate) writes the same rows into its state on every build; the archive step adds each finished day to the public `archive` branch and prunes the state copy after 8 days; audit L15. The readers: `view` (the shown source's last 5 ledger days, the calculation only, no slot after now) at `/api/ledger` on this PC and `data/ledger-{M}.json` on the hosted site, for the Bias page's Regime by half-hour card; recounted by `tools/verify_ledger.py` |
| `gexpro/tradier_tape.py` | Tradier's trade tape (local only, when Tradier is on): each night, one timesales tick call per contract that traded on each of the last 5 trading days (contracts from the chains saved between that day's open and the next), saved byte for byte; ticks from Cboe's overnight open (20:15 ET the evening before, `marketcal.option_trade_window`) to the end of the day; tick sizes checked against the chain's volume; each day's contracts read again once after the next open (`settles`), when its chain window is complete; quiet 08:30 ET to close + 15 |
| `gexpro/catchup.py` | the catch-up: rebuilds a morning this PC slept through from the `raw` branch (labelled `rebuilt`; LSE may correct its history, so a rebuilt day can differ from what was knowable live) |
| `gexpro/studies.py` | Alpha Ledger, Edge tests: route `/api/studies` over the joined record (`trackrecord/joined.py`), kept in `studies-joined.json` on this PC (a page gets the saved one at once, `StudiesComponent.answer`) and `studies-joined-public.json` in the build, hosted `studies.json` (public records only); Edge lab "first verdict around" dates |
| `gexpro/quant.py` | the Quant tab: route `/api/quant`, a pass a minute, local app only (Tradier data); 5-minute bars kept on this PC |
| `gexpro/vixspx.py` | VIX vs S&P 500, 5 years: hosted `vix-spx.json` only (never the local app; Cboe + Yahoo, fetched on GitHub) |
| `gexpro/reaction_lab.py` | study level_reaction v2 |
| `gexpro/slot_study.py` | study level_reaction_slots v1 (`studies/level_reaction/slots_v1.json`): v2 started at each later half-hour from the levels ledger; Tradier series on this PC only |
| `gexpro/rules.py` | walk-forward rule tester (hypothetical trades) |
| `gexpro/splits.py` | study splits v1 |
| `gexpro/registered.py` | the registered studies (regime_range v2, regime_half_hour v1, first_expiry_levels v2, level_overshoot v1: how far past a level price runs, heavy_lines v1), this PC only: counts until each minimum, then one saved result per market, or for both together, in `<state>/registered` (also the clean test of all levels, `studies.clean_pooled`); recount `tools/verify_registered.py` |
| `gexpro/bias_study.py` | study bias v1 (`studies/bias/v1.json`): the Bias and each factor replayed from the archive's 9:30 AM ET snapshots, graded on the session's direction |
| `gexpro/uncertainty.py` | intervals for the Edge tests rates |

`__init__.py` files hold only the package docstring.

## Website (`dashboard/`)
One page and no build step. `dashboard/index.html` is the markup, `dashboard/assets/terminal.css` the look (tokens at the top),
`dashboard/js/` the code, one file per page, `dashboard/assets/library.js` the course text, `dashboard/sw.js` the offline cache.
index.html loads the code in a fixed order: the shared files, the pages, then `main.js`, which starts everything.

| Shared file | Holds |
|---|---|
| `dashboard/js/core.js` | text and numbers for the page (`esc`, `num`, `money`), where data comes from (`const API`: `data/*.json` on the hosted copy when `STATIC`, else `/api/*`), the last good copy of each answer, card heights with no layout jump (`DEFAULT_H`), motion, toasts, copying |
| `dashboard/js/clock.js` | New York time, the session's phase (`sessionPhase`), when a number is too old (`overAge`), and the words for its source (`srcText`) |
| `dashboard/js/shell.js` | the list of pages (`PAGES`) and how one opens (`setPage`), the ticker, the market tape, the copy button, the look and theme (`setUi`, `setTheme`), the command line (`COMMANDS`), the keyboard |
| `dashboard/js/help.js` | the Explain drawer: the text behind every "?" (`HELP`) |
| `dashboard/js/alerts.js` | sound and pop-up alerts (saved in this browser, `intraq.alerts`): what holds now (`alertEvents`, and `lwAlerts` of watch.js for the heaviest line), what is told of it (`alSay`) |
| `dashboard/js/watch.js` | the level watch in the page: every sentence about price at the heavy lines and at the levels with a name (`lwRow`, `lwStory`, `lwMade`, `lwAlerts`), and the one place that asks `/api/level-watch` (`lwLoad`, `lwDue`; this PC only) |
| `dashboard/dev/index.html`, `dashboard/dev/dev.css`, `dashboard/dev/dev.js`, `dashboard/dev/find.js`, `dashboard/dev/plans.js`, `dashboard/dev/strategy.js`, `dashboard/dev/pages.js`, `dashboard/dev/was.js`, `dashboard/dev/fence.js`, `dashboard/dev/ask.js`, `dashboard/dev/maker.js`, `dashboard/dev/answers.js` | the developer dashboard at `/dev` (command `DEV`): a page of its own beside the app, one function per tab; the search box in find.js, Decide, ideas, new looks and the check that each still draws in plans.js, a strategy to review with its questions in strategy.js, all pages at once and their faults in pages.js, a page before and after a change in was.js (fence.js runs first in each earlier version, so that it changes and sends nothing), and what INTRAQ draws elsewhere, the TradingView indicator (its two pictures are named in `notes/looks/pairs.json`), pointing at a card and every "Copy for Claude" in ask.js, "Make your own" look in maker.js, every address with its answer as a tree and what changed in it in answers.js |
| `dashboard/js/main.js` | the main load of `/api/all` (`load`), what it draws (`render`), the first page and every timer |

| Page | View id | File | Data |
|---|---|---|---|
| Cockpit | `cockpitView` | `dashboard/js/cockpit.js`; `dashboard/js/director.js`: Director, which stands in the price chart's place (`ckSetView`, V): the day cut into shots (`drScene`), what the picture frames (`drFrame`), its painter (`drShoot`) and its words (`drSay`); `dashboard/js/telescope.js`: Telescope, the third view there: how many candles of each size fit (`teLens`), the minutes cut into the three (`teCut`), their places (`tePlace`), the prices they span (`teSpan`) and its painter (`tePaint`); the candle sizes of Director and the chart (`ckSetTf`), the time left in a candle (`ckLeft`) and the weaker ranks both draw (`ckRanks`, `drMore`); the one list that chart, ladder, map and next levels share (`ckRows`, joined and weighed by `ckWeight` as in the indicator's By weight view); the small curve beside the regime, if price goes there (`ckGo`, its sentence `ckGoSay`); `dashboard/js/ghosts.js`: Today against the sessions before, its numbers (`ghoPath`, `ghoState`), its words (`ghoSays`, `ghoNote`) and its drawing (`ghoPlot`) | `/api/all`, `/api/heatmap?tf=1m` (shares `heatChart()` with Heatmap; `ckField` the gamma strip, `ckRibbon` the timeline, `ckChanges` the moves with their reasons), `/api/news`, `/api/levels-at` (replay, local only), `/api/levels-day` (Director, Telescope), `/api/ghosts` (local only) |
| Sandbox | `sandboxView` | `dashboard/js/sandbox.js` | none of its own: each tile is this page in embed mode (`?embed=<page>.<card>&m=NQ`); the tiles' requests go through the page, one per address per 10 s (`sbxFetch`), and they hear its open line (`lineEars`). Layouts in this browser (`intraq.sandbox.v1`); every card's name is its `data-card` in index.html |
| Levels | `levelsView` | `dashboard/js/levels.js` | `/api/all` (gexsys) |
| Live table | `ladderView` | `dashboard/js/live-table.js` | `/api/all` |
| Heatmap | `heatmapView` | `dashboard/js/heatmap.js`: the chart it shares with the Cockpit (`heatChart`), its VWAP (`hmVwap`), 1-minute candles put together into bigger ones (`hmGroup`), the running candle on its way to the last trade (`onWay`, in Director too), the names and prices at its right edge (`AxisTags`, `tagLayout`), the Cockpit's By weight column (`WeightRows`, `wtPlaces`; Telescope draws with both) | `/api/heatmap` (gexsys/heatmap.py) |
| Screener | `screenerView` | `dashboard/js/screener.js` | `/api/screener` (feeds) |
| Bias | `biasView` | `dashboard/js/bias.js` | `/api/all`, `/api/bias-history` (gexsys/timeline.py), `/api/ledger` (the regime by half-hour) |
| Alpha Ledger: Live record | `trackView` | `dashboard/js/ledger.js` (the parts: `LEDGER_PARTS` in shell.js) | `/api/alpha-ledger` |
| Alpha Ledger: Edge tests, Past levels | `backtestView` | `dashboard/js/ledger.js` | `/api/studies`, `/api/archive`, `/api/alpha-pastes` |
| Quant | `quantView` | `dashboard/js/quant.js` | `/api/quant` (gexpro/quant.py; local only), `/api/flow` (the "Who bought, who sold" card) |
| Pro strategies | `strategiesView` | `dashboard/js/strategies.js`: the heaviest line, the trial's count, the ten lines, the day's visits and what a line is made of; its words are in `dashboard/js/watch.js` | `/api/level-watch` (gexpro/level_watch.py; this PC only) |
| Briefings | `briefingsView` | `dashboard/js/briefings.js` | `/api/briefings` |
| News | `newsView` | `dashboard/js/news.js` | `/api/news`, `/api/macro`, `/api/posts`, `/api/all` (what options charge per session) |
| Indicator | `indicatorView` | `dashboard/js/indicator.js` | `/api/indicator`, `/api/pine` |
| Library, Glossary | `libraryView`, `glossaryView` | `dashboard/js/library.js` | `dashboard/assets/library.js` |
| Data health | `healthView` | `dashboard/js/health.js` | `/api/sources` (gexpro/health.py), `/api/mathcheck`, `/api/about` |
| Settings | `settingsView` | `dashboard/js/shell.js` (`setUi`), `dashboard/js/alerts.js` | none: saved in this browser |

## TradingView
`pine/nq_es_gex_levels.pine`: the indicator (changes need no owner OK since 7 Dec 2026, but are compiled in
TradingView's Pine Editor before anyone calls them done; `tests/test_pine_static.py` checks what it can without it). Payload format:
`gexsys/export.py`. Setup: `docs/TRADINGVIEW_SETUP.md`.

## GitHub (`.github/`, protected)
| Workflow | Runs |
|---|---|
| `.github/workflows/tests.yml` | the `tests` check on every PR and push |
| `.github/workflows/website.yml` | the hosted build: each run starts the next while futures trade (about every 3-6 min), the cron restarts the chain, hourly otherwise; `-f lane=<n>` for a fresh lane |
| `.github/workflows/watchdog.yml` | every 15 min: restarts the website build if it stalled (`tools/watchdog.py`) |
| `.github/workflows/cloud.yml` | GitHub as the database after the site stops (A4): five builds a trading day (open, freeze, midday, close, grade) picked by marketcal; pushes nothing until the repository variable `CLOUD_WRITES=1` (the overlap) |
| (morning.yml, removed 1 Dec 2026) | the morning save runs in every `cloud.yml` run instead (`gexpro rawsave`) |
| `.github/workflows/capture-trigger.yml` | dispatch only (no key, no data): waits for each Tradier capture time and starts the PRIVATE repo's `capture.yml` (`CAPTURE_DISPATCH_TOKEN`), then its own next run; hourly cron restarts the chain |
| `.github/workflows/probe.yml` | Sundays 23:00 UTC: does every source answer from GitHub (`tools/probe_sources.py`) |
| `.github/scripts/tested_commit.py` | the newest commit whose tests passed, the only one the website builds |

Branches besides `main`: `track-record` (plans, grades), `archive` (daily history), `raw` (morning save).
All append-only: never rewrite them.

## Tools
| File | Does |
|---|---|
| `tools/check.py` | every check in one run (`--quick`, `--local`); the live recount on the newest saved stream day, SKIP when there is none |
| `tools/verify_livevol.py` | independent recount of the live smile path from the stream's saved minutes (`--at HH:MM:SS`, `--every N`) |
| `tools/session_watch.py` | records a live session from the local app every 5 min (`record`), then summarises gaps, Data health changes and levels (`report`); log in `%LOCALAPPDATA%\gexsys\sessionlog` |
| `tools/tradier_archive.py` | the Tradier archive by hand: `status`, `run`, `restore SYM YYYYMMDD DEST` |
| `tools/tradier_day.py` | one session's Tradier proof from the saved files: calls per clock minute, smallest X-Ratelimit-Available, non-200s and quota violations, V1-V4 tallies, V3 at 10:00 / 12:00 / 15:30 ET, disk per day; fetches nothing |
| `tools/import_occ_raw.py` | copy OCC open-interest days from the `raw` branch into the local cache (never overwrites), for the level bands' OI draws |
| `tools/band_studies.py` | the level-band studies (band_width v3 on bands-v3 rows, pin_forecast): sessions so far, "too few (n)" until each definition's minimum |
| `tools/verify_golden.py` | the golden case recounted from docs/METHODOLOGY.md alone (no app code): writes `tests/fixtures/golden/expected.json`, which `tests/test_golden.py` holds the engine to (1e-9) |
| `tools/verify_tradier.py` | independent recount of a live Tradier pass from the saved raw responses (old math or the forward path) |
| `tools/verify_greeks.py` | independent recount of vanna, charm and the charm clock from the saved raw responses, and of the reaction counts from the saved candles and levels (`tools/check.py` step greeks) |
| `tools/replay_recount.py` | a saved Tradier session replayed through today's pipeline and recounted by `verify_tradier.py` (`--check greeks`: `verify_greeks.py`), pass by pass (`check.py`'s fallback when the newest live pass predates the current rules) |
| `tools/demo.py` | the app on a made-up day, for a first look: writes the browser tests' day (`tests/replay_fixture.py`) and plays it with `gexpro/day_replay.py --made-up` |
| `tools/make_shortcut.py` | the desktop shortcut and its icon (the Startup shortcut was copied from it, 1 Dec 2026) |
| `tools/run_tests.py` | the whole suite with its files side by side (GitHub's `tests` check), or only the files named: `python tools/run_tests.py cockpit level_map` |
| `tools/merge_deploy.py` | merge a PR, wait for main's tests, deploy in a fresh lane, confirm |
| `tools/verify_math.py` | independent GEX re-derivation from raw OCC/Yahoo responses |
| `tools/verify_smile.py` | independent re-derivation of the smile path (occ+lse): synthetic, captured or saved bundles |
| `tools/verify_track.py` | independent track-record re-check |
| `tools/verify_quant.py` | independent recount of the Quant tab from this PC's saved Quant files (`tools/check.py` step quant) |
| `tools/verify_basis.py` | independent recount of the futures mapping: the contract, Yahoo symbol, expiry and carry model every 15 minutes Sep 2026 - Dec 2027, and the measured basis and futures-implied price from the same raw Yahoo bars (`tools/check.py` step basis) |
| `tools/verify_holders.py` | independent recount of `feeds/holdings.py` and `gexpro/holders.py` (check.py step holders): both lists' forms and the naming rule on made-up cases, each line's largest contract again from the raw chain, and the names from the lists this PC keeps; no request |
| `tools/verify_live_price.py` | independent recount of `gexpro/live_price.py` (check.py step liveprice): each recorded minute's price both ways, from Tradier's saved trades and the snapshot or the futures' saved minutes, and the day's miss against the futures' saved 1-minute closes; tolerances fixed before the first session |
| `tools/verify_edge.py` | independent recount of the Edge tests' tables (`gexpro/reaction_lab.py`, `splits.py`, `slot_study.py`, `studies.py`, `trackrecord/tradier_series.py`): every real and random level judged again from the raw records, the intervals and p-values within what their draws allow, first on made-up sessions with enough touches (`tools/check.py` step edge) |
| `tools/verify_registered.py` | independent recount of `gexpro/registered.py` (written from the definition files): samples, statistics, p-values and intervals on made-up sessions (`tools/check.py` step registered) |
| `tools/verify_heatmap.py` | every Heatmap column this PC made against the snapshot it comes from, exact (`tools/check.py` step heatmap) |
| `tools/verify_agree.py` | every page, paste and brief shows the Cockpit's levels, compared value by value on the running app's answers (`tools/check.py` step agree) |
| `tools/verify_em.py` | independent recount of the session's expected move: the median of the last close's 15 minutes, its middle pass priced again from Tradier's raw answers, and the week's and the month's in the newest pass (`tools/check.py` step em) |
| `tools/verify_bias.py` | independent recount of the Daily Bias (its own code, the exchange calendar only): the live Bias in `/api/all` and every snapshot of the last 3 days, every field after its rounding; a rounding tie is reported, never matched (`tools/check.py` step bias) |
| `tools/verify_gauges.py` | the Cockpit gauges and the banner's zero gamma recounted from the live answer with their own formulas, against the page's own `ckGauges` and `ckZgText` run in node (`tools/check.py` step gauges) |
| `tools/verify_ghosts.py` | the sessions before today counted again from the saved plans and minutes: `/api/ghosts`, and the page's own numbers at ten moments of every session (`tools/check.py` step ghosts) |
| `tools/bands_recount.py` | the bands recount itself, written by the verifier from docs/METHODOLOGY.md 4f alone (numpy, the standard library and the calendar; never `gexsys/bands.py`): `recount(inputs)`, `compare(claim, mine)` |
| `tools/verify_bands.py` | the level bands recounted (the verifier's own code from docs/METHODOLOGY.md 4f): the newest bands-v3 row per market, its calculation rebuilt from the saved Tradier answers; `--replay newest --at last` a saved session's pass on today's code (`tools/check.py` step bands) |
| `tools/verify_ledger.py` | independent recount of every levels-ledger row this PC wrote from the snapshot it names: values, futures points, the newest usable calculation at or before the slot, the mapping frozen before 9:30 (`tools/check.py` step ledger) |
| `tools/parity.py` | engine replay at frozen clocks, network blocked |
| `tools/pricing_stress.py` | pricing vs finite differences |
| `tools/probe_sources.py` | does each source answer from here |
| `tools/probe_vix.py` | the VIX / S&P 500 history candidates, from GitHub only (in `probe.yml`) |
| `tools/backfill_bars.py` | 1-minute bars before the archive began |
| `tools/watchdog.py` | the watchdog workflow's script |
| `tools/stress/` | one stress test or study runner per file, each stating its tolerance first (`lookahead_audit.py`, `site_parity.py`, ...) |

## Configs and Claude's setup
| Path | Holds |
|---|---|
| `configs/free_nq.json`, `configs/free_es.json` | the live markets: sources, expirations, refresh, `forward_math` |
| `configs/es_fop_csv.json` | ES futures options from a CSV file (it points at the hand-made sample in `tests/data/`) |
| `.claude/agents/` | the `verifier` and `ui-auditor` subagents |
| `.claude/skills/` | `/check`, `backtest-study`, `new-tab` |
| `.claude/launch.json` | the local preview (`gexpro`, http://127.0.0.1:8765) |

## Tests (`tests/`)
`python tools/run_tests.py`, or `python -m unittest discover -s tests` for one process. One file per feature, `test_<feature>.py`. Helpers: `tests/util.py`
(`contract`, `chain`), `tests/browser.py` (a real Chrome or Edge), `tests/replay_fixture.py` (a made-up day for replay mode) and
`tests/page_look.py` (what each page must show; `python -m tests.page_look` writes its list again). Fixtures: `tests/fixtures/`, `tests/data/`. Tests never touch the network: hosted fetches
raise under unittest (`gexsys/hosted.py` `offline_in_tests`).

## Studies (`studies/`)
One folder per study, with a versioned definition file (`v1.json`, ...) written before any result. The runner is in
`tools/stress/` or `gexpro/`. Process: the `backtest-study` skill. Inputs to a session must be knowable before its
09:30 (`tools/stress/lookahead_audit.py`).

## Local only (this PC, never GitHub)
- Tradier data (the owner's account, read-only, local only): `GEX_TRADIER=1` (START.bat), `~/.tradier_key`; `gexsys/providers/tradier.py`. Never in the main record, the archive or the hosted site.
- LSE data: `GEX_LSE=1` (START.bat); `gexsys/providers/lse.py`, `gexsys/providers/lse_stream.py`, `gexsys/smile.py`, `gexsys/livevol.py`, `trackrecord/smile_series.py`.
- The hosted copy fill: `gexsys/hosted.py`, and `gexsys/heatmap.py` for the Heatmap.
- `GEX_OFF_HOSTS=api.nasdaq.com`: `feeds/hostswitch.py`.

## Docs
`docs/README.md` lists every document in one line each: to use it, to understand it, to work on it, decisions, history.
First time in the code: `docs/CONTRIBUTING.md`. `tests/README.md`, `tools/README.md` and `studies/README.md` explain their
folders. Private notes and prompts: `notes/` (gitignored, never committed).
