# Project map: to change X, open Y

Search this for the word you need; don't read it through. `tests/test_map.py` keeps it true: every path written here exists,
every Python module in the five packages, every file of the page's code and every `/api/` route is listed, and no line is over
160 characters. A row says who owns a thing; how it works stands in the file's first lines, [ARCHITECTURE](ARCHITECTURE.md) or
[METHODOLOGY](METHODOLOGY.md). Names, not line numbers: grep the name, then read with an offset. `/dev`, Code, searches it too.

INTRAQ was called GEX PRO until 18 Dec 2026: the package `gexpro`, the data folder `gexsys`, the `GEXPRO_*` settings and the
history files keep the old name. The repositories are `intraq` and `intraq-data`.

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
| `gexsys/basis.py` | index → futures: the contract (`marketcal.chart_contract`), its measured basis, else its carry; the overnight futures-implied price |
| `gexsys/bias.py` | the daily bias: rule-based reading of positioning |
| `gexsys/helper.py` | long calculations (level bands, edge tests, pin counts) in a second, low-priority process |
| `gexsys/counted.py` | the touch counts' 5-minute candles: Yahoo's or this PC's feed's |
| `gexsys/kept.py` | what readers took from saved snapshots, for the next start (`kept`) |
| `gexsys/component.py` | the market workers and their Data health rows; hosted `all.json` `indicator.json` `hedging.json`, the paste files |
| `gexsys/component.py` | routes `/api/all` `/api/levels` `/api/markets` `/api/pine` `/api/indicator` `/api/bias-history` `/api/heatmap` |
| `gexsys/component.py` | routes `/api/levels-at` (replay: a past time), `/api/levels-day` (a whole futures day), `/api/hedging` (hedging dates) |
| `gexsys/component.py` | hosted `heatmap-{M}-{tf}.json` `bias-history-{M}.json` `levels-day-{M}.json` |
| `gexsys/config.py` | market config loading and validation (`configs/*.json`) |
| `gexsys/engine.py` | the GEX calculation (`compute`): gamma by strike and expiry, the gamma profile, zero gamma (`find_crossings`) |
| `gexsys/export.py` | the TradingView payload text |
| `gexsys/extras.py` | the first expiry's C1, P1, Ab1, flip (`nearest_expiry_levels`), max pain, each session's expected move (`priced_days`) |
| `gexsys/regime.py` | the regime's label: a side only when five guesses about the dealers' side agree (`studies/regime_vote/v1.json`) |
| `gexsys/session_move.py` | the session's one expected move, read at the last close and held to this one |
| `gexsys/quant/stats.py` | Quant tab: plain-Python statistics (realized and Parkinson variance, moments, coverage, Wilson, histogram) |
| `gexsys/quant/garch.py` | Quant tab: GARCH(1,1) with Student-t errors, maximum likelihood (Nelder-Mead), no numpy |
| `gexsys/quant/history.py` | Quant tab: Tradier daily NDX/SPX/VIX history cache (this PC only; only new days fetched) |
| `gexsys/quant/desk.py` | Quant tab: the Vol desk and the session's move from plain inputs (`studies/quant/v18.json`) |
| `gexsys/quant/edge.py` | Quant tab: the Edge lab's system-signal rows (bias, walls, band width, pin), Sidak level; the band and pin session counters |
| `gexsys/quant/options.py` | Quant tab: Options: the at-the-money smile, the straddle's Greeks, a one-day Taylor P&L, the parity gap; local |
| `gexsys/quant/regime.py` | Quant tab: Regime: a 2-state HMM (calm/stormy) on 5-minute returns, the Bayes switch chance after a big print |
| `gexsys/quant/strategies.py` | Edge lab strategies: four hypothetical rules (`studies/rules/*_v1.json`), their statistics, the NDX-SPX Engle-Granger test |
| `gexsys/quant/odds.py` | Quant tab: Level odds: the frozen plan's levels as first-passage touch chances, beside the graded record's touch and hold rates |
| `gexsys/quant/close_odds.py` | Quant tab: Level odds' "Closes beyond": the options' own chance of a close past a level |
| `gexsys/quant/trials.py` | Quant tab: the arithmetic of its two registered tests: the day's clock, closes beyond |
| `gexsys/quant/day.py` | Quant tab: Levels through the day: how far levels move each half-hour, touch odds against what happened |
| `gexsys/bands.py` | level bands: how far each level moves with other open interest, quotes and ETF ratios; the background runner (METHODOLOGY 4f) |
| `gexsys/clock.py` | the charm clock: today's chain repriced at later times in the session (METHODOLOGY 4e) |
| `gexsys/freshness.py` | how old each number may be before the site says it is behind, by session state; sent to the page as `freshness` |
| `gexsys/heatmap.py` | candles, GEX history, columns |
| `gexsys/own_minutes.py` | minutes and volume Yahoo lacks: this PC's feed |
| `gexsys/hosted.py` | local app only: reads the hosted build's public files (archive index, Bias replay) |
| `gexsys/indicator.py` | the Pine source as shown on the Indicator page |
| `gexsys/ladder.py` | the Live table: exposure by strike and expiry |
| `gexsys/levels.py` | the levels picked: call wall, put wall, abs gamma (`summarize`); the ranked C1, P1, Ab1 and on (`ranked_levels`) |
| `gexsys/steady.py` | holds a wall where it was until another strike is clearly bigger or price crosses it (`studies/wall_hold/v2.json`) |
| `gexsys/heavy.py` | the heavy lines: what each is made of (`made_of`), a futures day's lines (`day`), "the heaviest" (`heaviest`) |
| `gexsys/arrivals.py` | when a contract's open interest came, from OCC's public files, one session against the one before (`table`) |
| `gexsys/mapping.py` | index price → futures price (frozen at 09:30 for the plan) |
| `gexsys/marketcal.py` | the only source of sessions, holidays, early closes, DST, rolls, expiry times; the hedging calendar (`hedging_dates`) |
| `gexsys/models.py` | the typed data model |
| `gexsys/normalize.py` | chain validation and normalisation |
| `gexsys/pipeline.py` | one cycle: fetch → normalize → GEX → levels → mapping → payload → store → alerts |
| `gexsys/pricing.py` | option prices, Greeks, the IV solver |
| `gexsys/strike_vol.py` | one volatility per strike and expiration of a quoted chain (docs/METHODOLOGY.md 4b) |
| `gexsys/parity.py` | quoted chains: the quote filter (V5), forward and discount from put-call parity (V6, V7), Black-76 (`engine.forward_math`) |
| `gexsys/providers/base.py` | provider interface, HTTP retries, rate limits |
| `gexsys/providers/common.py` | shared chain helpers: series, index/ETF pairs, rates, ETF options on their own forwards, ETF merge |
| `gexsys/providers/csvfile.py` | CSV chain adapter (CME futures options exports) |
| `gexsys/providers/lse.py` | London Strategic Edge client: local only, keyed (`~/.lse_key`), never on GitHub |
| `gexsys/providers/lse_stream.py` | LSE's live WebSocket: NQ and ES at each trade (`futures`), the option chains in the session; local |
| `gexsys/providers/tradier.py` | the owner's Tradier chain: full quotes, refresh tiers, OCC fallback; read-only, local (`~/.tradier_key`) |
| `gexsys/providers/moomoo.py` | QQQ's and SPY's order books by the owner's moomoo login (`~/.moomoo_login`); read-only, local |
| `gexsys/providers/moomoo_push.py` | the same books over moomoo's live line; local |
| `gexsys/providers/tradier_replay.py` | saved Tradier responses served back to the provider, no network (`tools/replay_recount.py`, the flow test) |
| `gexsys/providers/tradier_raw.py` | every Tradier response kept byte for byte, for good (`%LOCALAPPDATA%/gexsys/tradier_raw/`) |
| `gexsys/datachecks.py` | data checks V1-V4 on the Tradier chain (OI vs OCC, complete chain, quote age by the server's clock, spot vs Yahoo) |
| `gexsys/providers/occ.py` | the free chain: OCC open interest + VIX-family vol + Yahoo prices; files kept in `%LOCALAPPDATA%/gexsys/occ_cache/raw/` |
| `gexsys/providers/synthetic.py` | deterministic chains for tests and demos |
| `gexsys/publish.py` | scheduled TradingView payload publishing |
| `gexsys/replay.py` | historical replay of the calculations |
| `gexsys/service.py` | market workers: background refresh, keep-last-good, the 30-minute paste |
| `gexsys/session.py` | what changed today, levels at the open, the plans before (`prior_plans`), reactions, `weaker_ranks`, `level_shares` |
| `gexsys/why.py` | why a level moved: open interest, price, ETF conversion, contracts in or out, IV and time (`summary["why"]`) |
| `gexsys/smile.py` | per-strike IV smiles from the previous session (LSE), local only |
| `gexsys/livevol.py` | today's smiles from the live stream (0DTE included), with a cross-check of LSE's IVs against the trade prices; local |
| `gexsys/atomic.py` | whole-or-nothing file writes, one temporary file per writer (the 1 Dec ES failure) |
| `gexsys/logfmt.py` | the one log line format, stamped in UTC with its zone |
| `gexsys/storage.py` | snapshot storage, one JSON per calculation (`%LOCALAPPDATA%/gexsys/snapshots/{M}-{SOURCE}`) |
| `gexsys/timeline.py` | the Bias replay: levels minute by minute, no hindsight |

### feeds
| File | Owns |
|---|---|
| `feeds/component.py` | routes `/api/news` `/api/posts` `/api/quotes` `/api/screener` `/api/macro` |
| `feeds/component.py` | hosted `news.json` `posts.json` `quotes.json` `screener.json` `screener-charts.json` `macro.json` |
| `feeds/auctions.py` | Treasury coupon auctions: next ones, last result against its 6-auction average |
| `feeds/drivers.py` | Screener: the stocks that move NQ and ES; earnings dates (`merge_earnings`); the User-Agent for api.nasdaq.com (`HONEST`) |
| `feeds/fed.py` | FOMC meetings, blackout, last speech and release, this week's speakers |
| `feeds/forexfactory.py` | the economic calendar |
| `feeds/holdings.py` | what six funds say they hold (NEOS: QQQI, SPYI, QQQH, CSHI; Global X: QYLD, XYLD), once a trading day; this PC only |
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
| `trackrecord/reach.py` | how often past sessions went as far as a level (the NY AM brief's odds); history in `reach.json` |
| `trackrecord/prices.py` | daily bars and vol closes for grading (Yahoo) |
| `trackrecord/reactions.py` | first-touch reactions vs random strikes; bars of 5 sessions replaced by `trackrecord/corrected_minutes/` |
| `trackrecord/score.py` | the plan and its grade |
| `trackrecord/wall_slip.py` | the walls read a second way: held within 5% of the expected move (`studies/wall_slip/v1.json`); writes no file |
| `trackrecord/smile_series.py` | the smile estimate's own record, route `/api/trackrecord-smile`, local only; a late plan is rebuilt (`late`) |
| `trackrecord/occ_series.py` | the OCC estimate's own record, written on GitHub (`OccPublicRecord`), hosted `trackrecord-occ.json` `pastes-occ.json` |
| `trackrecord/occ_series.py` | this PC's read-only copy of it (`OccMirror`), route `/api/trackrecord-occ` |
| `trackrecord/tradier_series.py` | the Tradier levels' own record, route `/api/trackrecord-tradier`, local only (`cloud_seal`, `defer`) |
| `trackrecord/tradier_series.py` | that record paired with the OCC one (`studies/tradier_vs_occ_v1.json`) |
| `trackrecord/weeks.py` | a week of 09:30 pastes as one paste |
| `trackrecord/files.py` | a record's folders of small files: each file is opened once per version (its time and size come with the folder listing) |
| `trackrecord/joined.py` | the Alpha Ledger: the records above read as one, a plan per session and market; never rewritten |
| `trackrecord/joined.py` | routes `/api/alpha-ledger` `/api/alpha-pastes`, hosted `alpha-ledger.json` `alpha-pastes.json` (public records only) |

### gexpro (the app shell)
| File | Owns |
|---|---|
| `gexpro/__main__.py` | the command line: `serve` (START.bat; `--window` adds the idle stop), `build-site` (hosted site), `archive`, `rawsave` |
| `gexpro/components.py` | the component contract and the list of components (`default_components`) |
| `gexpro/context.py` | what components read from each other (brief snapshot, pre-open levels) |
| `gexpro/server.py` | the local website, http://127.0.0.1:8765: the start in two steps, every address, the page's files |
| `gexpro/server.py` | `/api/heartbeat` (the page, every 15 s), the app window's idle stop (`watch_idle`, `stay_up`) |
| `gexpro/awake.py` | keeps the PC and its screen from idle sleep around a session; state in `/api/about` `awake` |
| `gexpro/dev.py` | the developer dashboard's server, this PC only: the pages under `/dev`, what a log message means (`MEANS`) |
| `gexpro/dev.py` | its answers `/api/dev/run` `/api/dev/log` `/api/dev/files` `/api/dev/notes` `/api/dev/since` `/api/dev/works` |
| `gexpro/dev.py` | `/api/dev/versions`, the pages at any commit at `/dev/was/<commit>/` (`Versions`) |
| `gexpro/dev.py` | `/api/dev/replay` (`Replays`: a saved day beside the app), `/api/dev/tests` (`TestRuns`: a file's tests by a click) |
| `gexpro/dev.py` | POST `/api/dev/mark` `/api/dev/idea` `/api/dev/skin`: the owner's marks, ideas and looks in `notes/` |
| `gexpro/covers.py` | which tests cover which file, read from the code: for `run_tests.py --for`, `tools/where.py`, the Code tab of `/dev` |
| `gexpro/about.py` | the version (`gexpro/__init__.py`), `/api/about`, POST `/api/about/open-folder`, hosted `about.json`, data folder, `backup`, `restore` |
| `gexpro/passcheck.py` | the "Recounted" chip: the newest Tradier pass recounted every 5 minutes, route `/api/passcheck`; local |
| `gexpro/mathcheck.py` | the Math check card: every recount step after each close, `/api/mathcheck`, POST `/api/mathcheck/run`; local |
| `gexpro/window.py` | the desktop app (`pythonw -m gexpro.window`): starts the service hidden, opens an Edge app window |
| `gexpro/site.py` | the hosted build: every component's files into `data/`, plus `stamp.txt` |
| `gexpro/health.py` | Data health: route `/api/sources`, hosted `sources.json` |
| `gexpro/archive.py` | the history archive (branch `archive`, the hosted ledger's days too), route `/api/archive`, hosted `archive.json` |
| `gexpro/rawsave.py` | the morning save of raw OCC/Yahoo inputs (branch `raw`) |
| `gexpro/occ_seed.py` | the OCC record's backfill from the `archive` branch, what counts as occ+vix, the git copy for this PC |
| `gexpro/tradier_archive.py` | the Tradier archive: each day packed at night, uploaded to the PRIVATE repo intraq-data, checked back; local |
| `gexpro/far_chain.py` | the expiries past the levels' 45 days, saved about hourly, archived as `NDX_FAR` `SPX_FAR`; no level reads them |
| `gexpro/trade_stream.py` | every option trade near the money with its bid and ask, Tradier's stream; archived as `NDX_STREAM` `SPX_STREAM`; local |
| `gexpro/trade_stream.py` | QQQ's and SPY's newest prices (`recent_mids`, `look`) |
| `gexpro/live_line.py` | a line that stays open between the app and a page (a WebSocket), for the addresses a component names in `lines()` |
| `gexpro/live_price.py` | the live futures price: the futures' own feed (`fit`, `fed`), else an estimate from QQQ or SPY; live candles (`candles`) |
| `gexpro/live_price.py` | routes `/api/live` (the open line, `ticks`) and `/api/live-price` (asked once a second); its daily miss; local |
| `gexpro/visits.py` | the one rule for what price did at a line: came to it, turned, went through |
| `gexpro/level_rules.py` | the register: every rule for what price did at a level, its numbers, who uses it |
| `gexpro/level_days.py` | every result of a level on a day in one row, `/api/level-days`; why two pages count apart (`counts`); local |
| `gexpro/level_watch.py` | the level watch, route `/api/level-watch`: today's visits to the heavy lines and the named levels; local |
| `gexpro/heavy_trial.py` | the trial of the heavy lines (`studies/heavy_lines/v2.json`), a test at 300 visits |
| `gexpro/order_book.py` | level 2: `/api/order-book`, the sign-in; local |
| `gexpro/level_bubbles.py` | level bubbles, `/api/level-bubbles`: trades and waiting orders at a level; local |
| `gexpro/auction.py` | value area, absorption: `/api/auction` (`value`, `heavy`) |
| `gexpro/order_flow.py` | who bought, who sold a minute, by the option trades: `/api/order-flow`; local |
| `gexpro/holders.py` | which fund sold a heavy line, by its own list (`named`, `day_out`); local |
| `gexpro/day_replay.py` | `--day 2026-12-21`: a saved day through the real app, port 8770; `/api/replay`, POST `/next`, `/stop` |
| `gexpro/page_errors.py` | script errors in the page, POST `/api/page-error`, kept in `%LOCALAPPDATA%/gexsys/logs/page-errors.jsonl` |
| `gexpro/cloud_capture.py` | Tradier while this PC is off: the capture times (`slots`, `night_slots`), the capture run in the PRIVATE repo intraq-data |
| `gexpro/cloud_capture.py` | the `PC_ACTIVE_UNTIL` heartbeat that makes the cloud skip, this PC's pull (`pull`, `cloud_seal`), the Actions minutes |
| `gexpro/zero_causes.py` | what zero gamma hangs on, route `/api/zero-causes`: one assumption changed at a time (Levels page `zcSay`); local |
| `gexpro/ghosts.py` | "Today against the sessions before", route `/api/ghosts`: up to 21 sessions, each with its priced move; local |
| `gexpro/flow_study.py` | who bought, who sold (`studies/positioning_v2.json`), route `/api/flow`; the dealer-sign test; local |
| `gexpro/record_backup.py` | copies the Tradier record and the levels ledger to the PRIVATE repo (branches `track-record-tradier`, `ledger`) |
| `gexpro/ledger.py` | the levels ledger: every level at each half-hour, one row per slot, append-only, each paste kept as published |
| `gexpro/ledger.py` | its readers (`view`): route `/api/ledger`, hosted `data/ledger-{M}.json`, the Bias page's Regime by half-hour |
| `gexpro/tradier_tape.py` | Tradier's trade tape: each night every trade of each contract that traded, checked against the chain's volume; local |
| `gexpro/catchup.py` | the catch-up of a morning slept through (`rebuilt`); `run_git`, `fetch`, `read_branch`: the app's git, apart from `git pull` |
| `gexpro/studies.py` | Alpha Ledger, Edge tests: route `/api/studies`, hosted `studies.json`; Edge lab "first verdict around" dates |
| `gexpro/quant.py` | the Quant tab: route `/api/quant`, a pass a minute, local app only (Tradier data); 5-minute bars kept on this PC |
| `gexpro/vixspx.py` | VIX vs S&P 500, 5 years: hosted `vix-spx.json` only (never the local app; Cboe + Yahoo, fetched on GitHub) |
| `gexpro/reaction_lab.py` | study level_reaction v2 |
| `gexpro/slot_study.py` | study level_reaction_slots v1 (`studies/level_reaction/slots_v1.json`): v2 started at each later half-hour |
| `gexpro/rules.py` | walk-forward rule tester (hypothetical trades) |
| `gexpro/splits.py` | study splits v1 |
| `gexpro/registered.py` | the registered studies: counts until each minimum, then one saved result (`<state>/registered`); this PC only |
| `gexpro/registered.py` | which: regime_range v2, regime_half_hour v1, first_expiry_levels v2, level_overshoot v1, heavy_lines v1 |
| `gexpro/bias_study.py` | study bias v1 (`studies/bias/v1.json`): the Bias and each factor, graded on the session's direction |
| `gexpro/uncertainty.py` | intervals for the Edge tests rates |

`__init__.py` files hold only the package docstring.

## Website (`dashboard/`)
One page and no build step. `dashboard/index.html` is the markup, `dashboard/assets/*.css` the look (tokens: `terminal.css`; its parts: ARCHITECTURE),
`dashboard/js/` the code, one file per page (the Cockpit's in parts), `dashboard/assets/library.js` the course text, `dashboard/sw.js` the offline cache.
index.html loads the code in a fixed order: the shared files, the pages, then `main.js`, which starts everything.

| Shared file | Holds |
|---|---|
| `dashboard/js/core.js` | text and numbers (`esc`, `num`), where data comes from (`const API`, `STATIC`), card heights (`DEFAULT_H`), toasts, copying |
| `dashboard/js/price.js` | the price now and its text (`ckNowPx`, `pxRef`, `pxTxt`), the live price and its open line, `tmET`, time left (`ckLeft`) |
| `dashboard/js/clock.js` | New York time, the session's phase (`sessionPhase`), too old (`overAge`), the words for a source (`srcText`) |
| `dashboard/js/shell.js` | the pages (`PAGES`, `setPage`), ticker, market tape, look and theme (`setUi`, `setTheme`), command line (`COMMANDS`), keyboard |
| `dashboard/js/help.js` | the Explain drawer: the text behind every "?" (`HELP`) |
| `dashboard/js/alerts.js` | sound and pop-up alerts: what holds now (`alertEvents`), what is told of it (`alSay`) |
| `dashboard/js/watch.js` | the level watch's words (`lwRow`, `lwStory`, `lwAlerts`); the one place that asks `/api/level-watch` (`lwLoad`) |
| `dashboard/js/chart.js` | the candle chart of Heatmap and Cockpit (`heatChart`), its library (`needCharts`), theme colours (`cssVar`), `tipAt` |
| `dashboard/js/chart-axis.js` | a chart's axes: New York time, names and prices at the right edge, the By weight column |
| `dashboard/js/cockpit-ladder.js` | the Cockpit's levels: rows, weight, bands, first touches, mission control |
| `dashboard/js/cockpit-chart.js` | the Cockpit's price chart: candle size, its line, the views' switch |
| `dashboard/js/cockpit-replay.js` | the Cockpit's timeline and the day's replay |
| `dashboard/js/cockpit-regime.js` | the Cockpit's gauges, expected range, charm clock, the curve if price goes there |
| `dashboard/js/cockpit-changes.js` | What changed, for Cockpit and Levels |
| `dashboard/js/cockpit-map.js` | the Cockpit's price map of today with the gamma field |
| `dashboard/js/director.js` | Director, in the Cockpit's chart place (V): shots (`drScene`), painter (`drShoot`), words (`drSay`) |
| `dashboard/js/order-book.js` | level 2: the bars (`obDraw`), its card in Settings (`obCard`) |
| `dashboard/js/level-bubbles.js` | level bubbles: `lbPaint`, `lbWords`, `lbOrders` |
| `dashboard/js/director-frame.js` | Director's camera: `drLead`, `drFrame`, levels outside the picture (`drEdge`) |
| `dashboard/js/telescope.js` | Telescope, the third view there: three candle sizes (`teLens`, `tePaint`) |
| `dashboard/js/auction.js` | Auction, the fourth: value, volume by price, bubbles (`auPaint`, `auSay`) |
| `dashboard/js/ghosts.js` | Today against the sessions before (`ghoPath`, `ghoSays`, `ghoPlot`) |
| `dashboard/dev/index.html` | `/dev`: the developer dashboard's page (command `DEV`) |
| `dashboard/dev/dev.css` | `/dev`: its look |
| `dashboard/dev/dev.js` | `/dev`: its tabs, one function each |
| `dashboard/dev/find.js` | `/dev`: the search box |
| `dashboard/dev/plans.js` | `/dev`: Decide, ideas and new looks |
| `dashboard/dev/strategy.js` | `/dev`: a strategy to review, with its questions |
| `dashboard/dev/pages.js` | `/dev`: all pages at once and their faults |
| `dashboard/dev/was.js` | `/dev`: a page before and after a change |
| `dashboard/dev/fence.js` | `/dev`: runs first in an earlier version, so that it changes and sends nothing |
| `dashboard/dev/ask.js` | `/dev`: Point at it, every "Copy for Claude", the TradingView pictures (`notes/looks/pairs.json`) |
| `dashboard/dev/maker.js` | `/dev`: "Make your own" look |
| `dashboard/dev/answers.js` | `/dev`: every address with its answer as a tree, and what changed in it |
| `dashboard/js/main.js` | the main load of `/api/all` (`load`), what it draws (`render`), the first page and every timer |

| Page | View id | File | Data |
|---|---|---|---|
| Cockpit | `cockpitView` | `dashboard/js/cockpit.js` | `/api/all`, `/api/heatmap?tf=1m`, `/api/news`, `/api/levels-at`, `/api/levels-day`, `/api/ghosts` |
| Sandbox | `sandboxView` | `dashboard/js/sandbox.js` | none of its own: each tile is this page in embed mode (`?embed=<page>.<card>&m=NQ`) |
| Levels | `levelsView` | `dashboard/js/levels.js` | `/api/all` (gexsys) |
| Live table | `ladderView` | `dashboard/js/live-table.js` | `/api/all` |
| Heatmap | `heatmapView` | `dashboard/js/heatmap.js` | `/api/heatmap` (gexsys/heatmap.py) |
| Screener | `screenerView` | `dashboard/js/screener.js` | `/api/screener` (feeds) |
| Bias | `biasView` | `dashboard/js/bias.js` | `/api/all`, `/api/bias-history` (gexsys/timeline.py), `/api/ledger` (the regime by half-hour) |
| Alpha Ledger: Live record | `trackView` | `dashboard/js/ledger.js` (the parts: `LEDGER_PARTS` in shell.js) | `/api/alpha-ledger` |
| Alpha Ledger: Edge tests, Past levels | `backtestView` | `dashboard/js/ledger.js` | `/api/studies`, `/api/archive`, `/api/alpha-pastes`, `/api/level-days` |
| Quant | `quantView` | `dashboard/js/quant.js` | `/api/quant` (gexpro/quant.py; local only), `/api/flow` (the "Who bought, who sold" card) |
| Pro strategies | `strategiesView` | `dashboard/js/strategies.js`, words in `dashboard/js/watch.js` | `/api/level-watch` (this PC only) |
| Briefings | `briefingsView` | `dashboard/js/briefings.js` | `/api/briefings` |
| News | `newsView` | `dashboard/js/news.js` | `/api/news`, `/api/macro`, `/api/posts`, `/api/all` (what options charge per session) |
| Indicator | `indicatorView` | `dashboard/js/indicator.js` | `/api/indicator`, `/api/pine` |
| Library, Glossary | `libraryView`, `glossaryView` | `dashboard/js/library.js` | `dashboard/assets/library.js` |
| Data health | `healthView` | `dashboard/js/health.js` | `/api/sources` (gexpro/health.py), `/api/mathcheck`, `/api/about` |
| Settings | `settingsView` | `dashboard/js/shell.js` (`setUi`), `dashboard/js/alerts.js` | none: saved in this browser |

| Part of a page | Where |
|---|---|
| the list that chart, ladder, map and next levels share | `dashboard/js/cockpit-ladder.js`: `ckRows`, `ckWeight` (By weight) |
| the gamma strip | `dashboard/js/cockpit-map.js`: `ckField` |
| the timeline, the moves with their reasons | `dashboard/js/cockpit-replay.js`: `ckRibbon`; `dashboard/js/cockpit-changes.js`: `ckChanges` |
| the curve beside the regime, if price goes there | `dashboard/js/cockpit-regime.js`: `ckGo`, `ckGoSay` |
| the chart's four views; candle size | `dashboard/js/cockpit-chart.js`: `ckSetView`, `ckSetTf` |
| the weaker ranks | `dashboard/js/cockpit-ladder.js`: `ckRanks` |
| the live price on the page: the bar on top, the last candle | `dashboard/js/price.js`: `ckLive`, `ckEst`, `estBars`; `dashboard/js/cockpit.js`: `ckTick` |
| the open line to `/api/live` | `dashboard/js/price.js`: `lineOpen`, `lineTake`, `lineJoin`, else `loadLivePx` |
| the chart Cockpit and Heatmap share, VWAP, bigger candles | `dashboard/js/chart.js`: `heatChart`, `hmVwap`, `hmGroup`, `onWay` |
| the names and prices at a chart's right edge | `dashboard/js/chart-axis.js`: `AxisTags`, `tagLayout`, `WeightRows`, `wtPlaces` |
| the Sandbox's requests, its share of the open line | `dashboard/js/sandbox.js`: `sbxFetch`; `dashboard/js/price.js`: `lineEars` |

## TradingView
`pine/nq_es_gex_levels.pine`: the indicator (changes need no owner OK since 7 Dec 2026, but are compiled in
TradingView's Pine Editor before anyone calls them done; `tests/test_pine_static.py` checks what it can without it). Payload format:
`gexsys/export.py`. Setup: `docs/TRADINGVIEW_SETUP.md`.

## GitHub (`.github/`, protected)
| Workflow | Runs |
|---|---|
| `.github/workflows/tests.yml` | the `tests` check on every PR and push |
| `.github/workflows/website.yml` | the hosted build: each run starts the next while futures trade; `-f lane=<n>` for a fresh lane |
| `.github/workflows/watchdog.yml` | every 15 min: restarts the website build if it stalled (`tools/watchdog.py`) |
| `.github/workflows/cloud.yml` | GitHub as the database (A4): five builds a trading day; pushes nothing until the variable `CLOUD_WRITES=1` |
| (morning.yml, removed 1 Dec 2026) | the morning save runs in every `cloud.yml` run instead (`gexpro rawsave`) |
| `.github/workflows/capture-trigger.yml` | starts the PRIVATE repo's `capture.yml` at each Tradier capture time; no key, no data (`CAPTURE_DISPATCH_TOKEN`) |
| `.github/workflows/probe.yml` | Sundays 23:00 UTC: does every source answer from GitHub (`tools/probe_sources.py`) |
| `.github/scripts/tested_commit.py` | the newest commit whose tests passed, the only one the website builds |

Branches besides `main`: `track-record` (plans, grades), `archive` (daily history), `raw` (morning save).
All append-only: never rewrite them.

## Tools
| File | Does |
|---|---|
| `tools/check.py` | every check in one run (`--quick`, `--local`); the live recount on the newest saved stream day, SKIP when there is none |
| `tools/verify_livevol.py` | recount of the live smile path from the stream's saved minutes (`--at HH:MM:SS`, `--every N`) |
| `tools/session_watch.py` | records a live session every 5 min (`record`), then sums it up (`report`); `%LOCALAPPDATA%\gexsys\sessionlog` |
| `tools/tradier_archive.py` | the Tradier archive by hand: `status`, `run`, `restore SYM YYYYMMDD DEST` |
| `tools/tradier_day.py` | one session's Tradier proof from the saved files: calls per minute, quota, V1-V4, disk; fetches nothing |
| `tools/import_occ_raw.py` | copy OCC open-interest days from the `raw` branch into the local cache (never overwrites), for the level bands' OI draws |
| `tools/band_studies.py` | the level-band studies (band_width v4, pin_forecast): sessions so far against each minimum |
| `tools/verify_golden.py` | the golden case from docs/METHODOLOGY.md alone; writes `tests/fixtures/golden/expected.json` (`tests/test_golden.py`) |
| `tools/verify_tradier.py` | recount of a live Tradier pass from the saved raw responses (old math or the forward path) |
| `tools/verify_greeks.py` | recount of vanna, charm, the charm clock and the reaction counts, from the saved answers and candles (step greeks) |
| `tools/replay_recount.py` | a saved Tradier session replayed through today's pipeline and recounted pass by pass (`verify_tradier.py`, `verify_greeks.py`) |
| `tools/demo.py` | the app on a made-up day, for a first look (`tests/replay_fixture.py`) |
| `tools/make_shortcut.py` | the desktop shortcut and its icon (the Startup shortcut was copied from it, 1 Dec 2026) |
| `tools/run_tests.py` | the suite side by side (GitHub's `tests` check), the files named, or `--for <files>`: only the tests that cover them |
| `tools/where.py` | where a thing lives (a word, a card's title, a label a script writes, an address): code, page, route, docs, tests |
| `tools/merge_deploy.py` | merge a PR, wait for main's tests, deploy in a fresh lane, confirm |
| `tools/verify_math.py` | independent GEX re-derivation from raw OCC/Yahoo responses |
| `tools/verify_smile.py` | recount of the smile path (occ+lse): synthetic, captured or saved bundles |
| `tools/verify_track.py` | independent track-record re-check |
| `tools/verify_quant.py` | recount of the Quant tab from this PC's saved Quant files (step quant) |
| `tools/first_walk.py` | its recount of which of two levels is reached first, by a walk on a grid |
| `tools/verify_basis.py` | recount of the futures mapping: contract, expiry, carry, basis (step basis) |
| `tools/verify_holders.py` | recount of the fund lists and who sold a heavy line (step holders) |
| `tools/verify_order_book.py` | recount of level 2 (step orderbook) |
| `tools/verify_level_bubbles.py` | recount of level bubbles (step bubbles) |
| `tools/verify_auction.py` | recount of Auction (step auction) |
| `tools/verify_order_flow.py` | recount of the order flow (step orderflow) |
| `tools/verify_live_price.py` | recount of the live futures price and its daily miss (step liveprice) |
| `tools/verify_edge.py` | recount of the Edge tests' tables (step edge) |
| `tools/verify_registered.py` | recount of the registered studies, on made-up sessions (step registered) |
| `tools/verify_alpha.py` | recount of the Alpha Ledger: plans, grades, walls, past pastes |
| `tools/verify_heavy.py` | recount of the heavy lines and their trial |
| `tools/verify_heatmap.py` | every Heatmap column of this PC against its snapshot, exact (step heatmap) |
| `tools/verify_agree.py` | every page shows the Cockpit's levels, and every touch, hold and bias count its sessions give (step agree) |
| `tools/verify_em.py` | recount of the session's, the week's and the month's expected move (step em) |
| `tools/verify_bias.py` | recount of the Daily Bias, live and the last 3 days' snapshots (step bias) |
| `tools/verify_gauges.py` | recount of the Cockpit gauges and the banner's zero gamma, against the page's own code (step gauges) |
| `tools/verify_zero_causes.py` | recount of `/api/zero-causes` from Tradier's saved answers and METHODOLOGY's section 7 (step zerocauses) |
| `tools/verify_ghosts.py` | recount of `/api/ghosts` and the page's own numbers beside it (step ghosts) |
| `tools/bands_recount.py` | the bands recount itself, from docs/METHODOLOGY.md 4f alone, never `gexsys/bands.py` (`recount`, `compare`) |
| `tools/verify_bands.py` | the newest level bands recounted; `--replay newest --at last` for a saved session (step bands) |
| `tools/verify_ledger.py` | recount of every levels-ledger row from the snapshot it names (step ledger) |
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
| `.claude/skills/` | `/change` (a task to live), `/check`, `/new-tab`, `/backtest-study` |
| `.claude/launch.json` | the local preview (`gexpro`, http://127.0.0.1:8765) |

## Tests (`tests/`)
One file per feature, `test_<feature>.py`. Helpers: `tests/util.py`
(`contract`, `chain`), `tests/browser.py` (a real Chrome or Edge), `tests/replay_fixture.py` (a made-up day for replay mode),
`tests/browser_day.py` (both, for every `test_browser_*.py`) and
`tests/page_look.py` (what each page must show; `python -m tests.page_look` writes its list again). Fixtures: `tests/fixtures/`,
`tests/data/`. Tests never touch the network: hosted fetches
raise under unittest (`gexsys/hosted.py` `offline_in_tests`).

## Studies (`studies/`)
One folder per study, with a versioned definition file (`v1.json`, ...) written before any result. The runner is in
`tools/stress/` or `gexpro/`. Process: the `backtest-study` skill. Inputs to a session must be knowable before its
09:30 (`tools/stress/lookahead_audit.py`).

## Local only (this PC, never GitHub)
- Tradier data: `GEX_TRADIER=1` (START.bat), `~/.tradier_key`; `gexsys/providers/tradier.py`. Never in the main record, the
  archive or the hosted site.
- LSE data: `GEX_LSE=1` (START.bat); `gexsys/providers/lse.py`, `gexsys/providers/lse_stream.py`, `gexsys/smile.py`,
  `gexsys/livevol.py`, `trackrecord/smile_series.py`.
- The hosted copy fill: `gexsys/hosted.py`, and `gexsys/heatmap.py` for the Heatmap.
- `GEX_OFF_HOSTS=api.nasdaq.com`: `feeds/hostswitch.py`.

## Docs
`docs/README.md` lists every document in one line each: to use it, to understand it, to work on it, decisions, history.
First time in the code: `docs/CONTRIBUTING.md`; a change: `/change`. `tests/README.md`, `tools/README.md` and
`studies/README.md` explain their folders. Private notes and prompts: `notes/` (gitignored, never committed).
