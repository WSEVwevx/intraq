# Architecture

INTRAQ is four independent feature packages, one app shell that joins them, and one web page. New here? Start with
[Follow one number](CONTRIBUTING.md#follow-one-number); every file is in [MAP.md](MAP.md).

| Package | Owns | May import |
|---|---|---|
| `gexsys/` | options data, the math, the levels, the TradingView paste, the indicator script | nothing else in the project |
| `feeds/` | news, the calendar, quotes, the stocks that move the index | nothing else in the project |
| `briefings/` | the morning and Asia briefings, the weekly recap | nothing else in the project |
| `trackrecord/` | plans frozen before the open, graded after the close; the expected-move backtest | nothing else in the project |
| `gexpro/` | the shell: the local server, the hosted build, studies, archive, Data health, everything that needs two of the above | the four above |

`tests/test_architecture.py` fails the build if a feature package imports another one or the shell.

**Data between packages.** Briefings use levels, the calendar and posts, but may not import them. The shell builds a plain
snapshot (`gexpro/context.py`) and hands it in as `context()`, with anything else that is needed (`is_trading_day`,
`notify`). The package that receives it documents its shape (`briefings/compose.py`, `trackrecord/score.py`), so it can be
tested with hand-made data.

## Components

A component is one part of the app: its addresses, its background work, its files on the hosted copy, its rows on Data
health. `gexpro/components.py` `default_components()` lists them; the shell runs whatever is in that list.

```python
class SomethingComponent:
    name = "something"
    def routes(self) -> dict:              # {"/api/something": handler}; handler(query) -> (status, body)
    def start(self) -> None:               # begin background work (threads); called by serve
    def stop(self) -> None:
    def build_static(self, data, state) -> dict:   # write data/something.json for the hosted site
    def sources(self) -> list:             # optional: its outside sources, one Data health row each
    def actions(self) -> dict:             # optional: what a button may ask for (POST), this PC only
    def lines(self) -> dict:               # optional: {"/api/something": what runs while a page keeps that address open}, this PC only
```

- **Handlers** get the query string as a dict of lists (`parse_qs`) and return `(status, body)`. A dict or list is sent as
  JSON, a str as text.
- **An address** belongs to exactly one component; a clash stops the app at its start.
- **Who is answered** (`gexpro/server.py` `from_elsewhere`): INTRAQ's own pages, and who is no page at all: a typed address,
  curl, a recount. A page of another site gets no answer, a link on one leads to the app itself and not to `/dev`, and only
  INTRAQ shows its pages in a frame.
- **`build_static`** writes the same data as the routes, as files under `_site/data/`. The page reads `data/x.json` on the
  hosted copy and `/api/x` here (`API` in `dashboard/js/core.js`).
- **`state`** is a folder the GitHub workflow keeps between hosted builds (caches, history).

In the order they are listed (`tests/test_docs.py` keeps this table complete):

| Component | Addresses | Runs |
|---|---|---|
| `gexsys.component.GexComponent` | `/health`, `/api/all`, `/api/markets`, `/api/levels`, `/api/levels-at`, `/api/levels-day`, `/api/pine`, `/api/pine/all`, `/api/indicator`, `/api/heatmap`, `/api/bias-history`, `/api/hedging` | everywhere |
| `feeds.component.FeedsComponent` | `/api/news`, `/api/posts`, `/api/quotes`, `/api/macro`, `/api/screener`, `/api/screener/chart` | everywhere |
| `gexpro.catchup.CatchUpComponent` | none: rebuilds a morning this PC missed from what was saved before it | this PC |
| `trackrecord.component.TrackRecordComponent` | `/api/trackrecord`, `/api/pastes` | everywhere; on GitHub it writes the `track-record` branch |
| `gexpro.archive.ArchiveComponent` | `/api/archive` | everywhere |
| `gexpro.studies.StudiesComponent` | `/api/studies` | everywhere |
| `trackrecord.smile_series.SmileTrackRecord` | `/api/trackrecord-smile` | this PC, with an LSE key |
| `trackrecord.occ_series.OccPublicRecord` | `/api/trackrecord-occ` | GitHub: writes the free estimate's record |
| `trackrecord.occ_series.OccMirror` | `/api/trackrecord-occ` | this PC: a read-only copy of it |
| `briefings.component.BriefingsComponent` | `/api/briefings` | everywhere |
| `gexpro.tradier_archive.TradierArchive` | none: every answer, uploaded each night to the private repository | this PC, with Tradier |
| `gexpro.tradier_tape.TradierTape` | none: every trade of the day, each night | this PC, with Tradier |
| `gexpro.cloud_capture.CloudCapture` | none: brings back what the private repository captured while this PC was off | this PC, with Tradier |
| `gexpro.far_chain.FarChain` | none: expiries past 45 days, saved hourly | this PC, with Tradier |
| `gexpro.zero_causes.ZeroCauses` | `/api/zero-causes` | this PC, with Tradier: zero gamma with one assumption changed at a time, at most every half hour |
| `gexpro.trade_stream.TradeStream` | none: each near trade with its bid and ask, live | this PC, with Tradier |
| `gexpro.live_price.LivePrice` | `/api/live-price`, `/api/live` (a line that stays open) | this PC, with Tradier |
| `gexpro.level_watch.LevelWatch` | `/api/level-watch` | this PC, with Tradier |
| `gexpro.holders.Holders` | none: which fund sold a heavy line, for the level watch | this PC, with Tradier |
| `gexpro.order_book.OrderBook` | `/api/order-book`, `/api/order-book/signed-in`, POST `/api/order-book/connect` and `/api/order-book/off` | this PC, with Tradier; asks nothing before the owner has signed in to moomoo |
| `gexpro.level_bubbles.LevelBubbles` | `/api/level-bubbles` | this PC, with Tradier and the LSE feed: what traded at each level price came to, and the orders that waited there |
| `gexpro.auction.Auction` | `/api/auction` | this PC, with Tradier and the LSE feed: the session's value, first hour and heavy trading, for the Cockpit's Auction view |
| `gexpro.order_flow.OrderFlow` | `/api/order-flow` | this PC, with Tradier: option contracts bought and sold a minute, by the quote each trade met; so far only looks of `/dev` read it |
| `gexpro.page_errors.PageErrors` | `/api/page-error` (POST): script errors of the page, into the log folder | this PC |
| `trackrecord.tradier_series.TradierTrackRecord` | `/api/trackrecord-tradier` | this PC, with Tradier |
| `gexpro.record_backup.RecordBackup` | none: that record's files and the levels ledger's, copied to the private repository | this PC, with Tradier |
| `trackrecord.joined.AlphaLedger` | `/api/alpha-ledger`, `/api/alpha-pastes` | everywhere: the records above read as one |
| `gexpro.ghosts.Ghosts` | `/api/ghosts` | this PC: the sessions before today, each in the move its own plan had priced |
| `gexpro.level_days.LevelDays` | `/api/level-days` | this PC: the record of a level and a day, put together from the records above and the Edge tests at each request; keeps nothing |
| `gexpro.ledger.Ledger`, here as `gexpro.components.LocalLedger` | `/api/ledger` | everywhere: the levels at every half-hour, kept for good; the second keeps the counts of finished days for the next start |
| `gexpro.flow_study.FlowStudy` | `/api/flow` | this PC, with Tradier |
| `gexpro.vixspx.VixSpxComponent` | none: writes the chart of the VIX against the S&P 500 | GitHub |
| `gexpro.quant.QuantComponent` | `/api/quant` | this PC |
| `gexpro.mathcheck.MathCheckComponent` | `/api/mathcheck`, `/api/mathcheck/run` (POST) | this PC: every recount after each close |
| `gexpro.passcheck.PassCheck` | `/api/passcheck` | this PC, with Tradier: the newest calculation recounted every 5 minutes |
| `gexpro.dev.DevComponent` | `/api/dev/…` and the page `/dev` | this PC: the developer dashboard |
| `gexpro.about.AboutComponent` | `/api/about`, `/api/about/open-folder` (POST) | everywhere |
| `gexpro.health.HealthComponent` | `/api/sources`: every component's `sources()` | everywhere, last |

## How it starts

`python -m gexpro serve` takes the address first, so a window can open at once and a second copy stops there. Then it starts
in two steps (`gexpro/server.py` `serve`):

1. what the first screen asks for (`START_FIRST`: levels, feeds, about, the recount, the live price, the level watch, the page's errors, the dashboard). It shows
   the last saved levels, with their time, until the first calculation is through;
2. everything else, in the order above: the catch-up first, so a morning it rebuilds is there when the records look for it.

An address waits for its own component, up to 20 seconds, then says that this part is not ready yet.

**The window.** `gexpro/window.py` opens INTRAQ's own window, without browser add-ons and without the browser's sync.

**Two processes.** Python computes one thing at a time, so the hours of band draws, edge tests and pin counts run in a
second, low-priority process (`gexsys/helper.py`): same functions, same numbers, and no page waits for them.

**What is kept between starts.** Reading weeks of saved calculations took seconds. `gexsys/kept.py` writes down what the
chart and the session readers took from them, one file per day in the data folder's `kept`; each entry is checked against
its snapshot, and each file against the version of the code that wrote it.

## What is kept on this PC

Everything lies in one folder, `%LOCALAPPDATA%\gexsys`. Each store has the writer named here; `gexpro/cloud_capture.py` alone adds
to those of others, what the private repository captured while this PC was off (`snapshots/`, `ledger/`, `trackrecord-tradier/`).
Whoever needs the data reads it there or asks that writer. A new store needs a row here and, a folder, a line in `HOLDS` (`gexpro/dev.py`, the Data tab of `/dev`):
`tests/test_data_map.py` fails without them, but it does not see a new folder inside a store or a file that fits a
row's pattern (`studies-{series}.json`): those are added by hand. `{M}` is NQ or ES, `{day}` the trading day.

**Written again?** "never": a file, once whole, stays as it is; "grows": lines are only added. **Backup** is
`python -m gexpro backup` (`BACKED_UP` in `gexpro/about.py`): what cannot be made again. A zip is made to be taken to another
drive, so what may not leave this PC is not in it: LSE's own prices (`lse/`, and `live_price/`, whose rows have been the price of
LSE's feed since 28 Dec 2026) and the funds' own lists. What is worked out from LSE's data, the estimate's levels, bands and
record, is in it. An older zip restores as before; a file that is there is never replaced.

### Folders

| Folder, and one file of it | Holds | Written by | Read by | Written again? | Backup |
|---|---|---|---|---|---|
| `snapshots/{M}-{SOURCE}/{UTC day}/{time}.json` | one calculation, whole; Tradier's and the OCC + LSE estimate's for good, the others 12 days. Beside them the newest result (`last_good_…`), the newest paste (`published_…`) and the 12-day touch counts (`stats-…`) of each source | `gexsys/storage.py`, `gexsys/service.py` | charts, Bias, Cockpit, every record: see the last table | never; the three kinds beside them each time | yes |
| `ledger/{M}-{SOURCE}/{day}.jsonl` | a line for each half-hour: the levels then | `gexpro/ledger.py` | the paste's history, Quant, Edge tests | grows | yes; Tradier's also in the private repository |
| `ledger/pastes/{M}/{day}.jsonl` | each paste as published | `gexpro/ledger.py` | the paste's history | grows | yes |
| `trackrecord-tradier/` | this PC's record. `sessions/{day}_{M}.json` the plan and its grade, `pastes/` the plan's paste, `minutes/` the session's 1-minute prices, `history.csv` all grades as a table | `trackrecord/tradier_series.py` | Alpha Ledger, Edge tests, Quant, the briefs | the plan never, its grade once; the table each time | yes; also in the private repository |
| `trackrecord/` | the same of the first, public record, which ended 20 Nov 2026; `backtest.json` and `reach.json` are made again | `trackrecord/component.py` | Alpha Ledger, the briefs | as above; a grade once more when the official close was another | yes; also in the public repository |
| `trackrecord-occ-public/` | the same of the free estimate, a copy of what GitHub writes | `trackrecord/occ_series.py` | Alpha Ledger; the Tradier record sets itself beside it | as GitHub has it | no: copied again |
| `trackrecord-smile/` | the same of the OCC + LSE estimate | `trackrecord/smile_series.py` | Alpha Ledger (comparison), Quant where the Ledger has no plan | as above | yes |
| `trackrecord-occ/` | the free estimate's record as this PC wrote it until 4 Dec 2026 | nobody now | Quant where the others have no plan | never | yes |
| `registered/` | the closed days of a running trial, `heavy_lines_v2/{day}.json`; a study's one saved result; `close_odds_v17/{M}.jsonl`, the two chances of a close past each level, kept on the hour for their test | `gexpro/heavy_trial.py`, `gexpro/registered.py`, `gexpro/quant.py` | Edge tests, Pro strategies | never; the last one grows | yes |
| `bands/{M}-{chain}/{day}.jsonl` | a line for each calculation: how far each level moves when open interest changes more or less than usual, and other quotes and ratios are drawn. `resid-{M}.json`: the last days' difference between the two chains | `gexsys/bands.py` | Quant and the band study count its days | grows; `resid` each time | yes |
| `briefings/` | `{day}-{asia or nyam}.json`, the last 40; `{day}-weekly.json` and the grades, `scores.jsonl`, for good | `briefings/component.py` | Briefings | never; the grades grow | yes |
| `tradier_raw/{index}/{day}/{time}.gz` | every Tradier answer byte for byte | `gexsys/providers/tradier_raw.py` | the nightly trades, who bought, Quant, every recount | never | no: in the private repository each night |
| `tradier_raw_far/` | the same of the expiries past 45 days, about hourly | `gexpro/far_chain.py` | only the archive | never | no: private repository |
| `tradier_raw_stream/` | each near option trade with its bid and ask, a file a minute; QQQ's and SPY's trades | `gexpro/trade_stream.py` | the count of who bought and the live price, after a start | never | no: private repository |
| `tradier_raw_cloud/`, `tradier_raw_cloud_far/` | what the private repository captured while this PC was off | `gexpro/cloud_capture.py` | the first: the nightly trades; the second: nobody yet | never | no: they came from there |
| `tradier_compact/` | the archived days of `tradier_raw/`, `tradier_raw_far/` and `tradier_raw_stream/`, packed small | `gexpro/tradier_archive.py` | nobody in the app: kept for studies | never | no: private repository |
| `tradier_archive_staging/` | a day on its way there, empty in between | `gexpro/tradier_archive.py` | the same | each time | no |
| `flow/` | who bought, who sold: `v2/` and `pass/` a session of the test (its first version's beside them), `today/` the page's count, `stream/` its trades counted | `gexpro/flow_study.py`, `gexpro/trade_stream.py` | Quant | `v2/` never, the others each time | no: counted again from the answers |
| `order_flow/{day}-{M}.json` | option contracts bought and sold, a row a minute, of a finished day a page asked for | `gexpro/order_flow.py` | looks of `/dev` | never | no: counted again from `tradier_raw_stream/` |
| `lse/` | LSE's answers: `chains/`, `stream/{day}/` its option trades and `futures/{day}/` its NQ and ES trades by minute, for good; `calls-…`, `landing.json` and `stream-…` count what was asked | `gexsys/providers/lse.py`, `gexsys/providers/lse_stream.py` | the estimate, Quant's options panel, the live price after a start, the Cockpit's Auction view | the trades never | no: may not leave this PC |
| `live_price/{day}.jsonl` | the live futures price, a row a minute, for its daily miss | `gexpro/live_price.py` | Data health | grows | no: LSE's prices |
| `fund_lists/{fund}/{UTC time}.csv` | the six funds' daily lists; `state.json` when each was asked | `feeds/holdings.py` | the level watch (who sold a line) | never; the state each time | no: this PC only |
| `occ_cache/raw/{UTC day}/` | each distinct open-interest and vol file, gzipped; beside `raw/` the newest | `gexsys/providers/occ.py` | the estimate, the bands, when open interest came | never; the newest each time | no: the public repository has its own |
| `quant/` | 5-minute futures bars a contract (`contract-bars-{M}.json`), those made of the live feed because Yahoo was late (`own-bars-{M}.json`), daily history, today's range so far | `gexpro/quant.py`, `gexsys/counted.py`, `gexsys/quant/history.py` | Quant, the 12-day touch counts | each time | no: loaded again |
| `kept/` | what the readers took from a day of calculations, the Alpha Ledger's two answers and the ledger's counts of finished days, so that a start need not wait | `gexsys/kept.py`, `trackrecord/joined.py`, `trackrecord/files.py`, `gexpro/components.py` | the same | each time | no: made again |
| `logs/` | `gexpro.log`, `window.log`, `page-errors.jsonl` | `gexpro/about.py`, `gexpro/window.py`, `gexpro/page_errors.py` | the Log tab of `/dev` | grows | no |
| `window/` | the app window's browser profile | `gexpro/window.py` | Edge | each time | no |
| `sessionlog/{day}.jsonl` | what the running app said through a session, when the recorder was on | `tools/session_watch.py` | the same tool | grows | no: a check, not data |
| `verify_smile/`, `studies/` | what a recount and an older study of the estimate were run on, LSE's prices among it; only there once the tool was run | `tools/verify_smile.py`, `tools/stress/occ_lse_accuracy.py` | the same tools | never | no: may not leave this PC |
| `backups/` | the zips, when no other folder is given | `gexpro/about.py` | `python -m gexpro restore` | never | no |

### Single files

All are written again each time. The first two hold checks that cannot be made again and are in no backup; without any of the others
the app fetches, counts or starts afresh.

| File | Holds | Written by |
|---|---|---|
| `mathcheck.json` | the last math check and up to 400 earlier ones | `gexpro/mathcheck.py` |
| `passcheck.json` | the last recount of a calculation and the 2,000 before it | `gexpro/passcheck.py` |
| `studies-{series}.json`, `studies.json` | the Edge tests' answer; Quant and the level badge read `studies-joined.json`. `studies-joined-levels.json` holds the same run's rows, one per level and session, for `gexpro/level_days.py` and Quant. `studies.json` and `studies-tradier.json` are left from before 22 Dec 2026 | `gexpro/studies.py` |
| `arrivals.json` | when the open interest of each contract came, from `occ_cache/raw/` | `gexsys/arrivals.py` |
| `tradier_tape.json`, `tradier_archive.json`, `trade_stream.json`, `far_chain.json`, `cloud_capture.json` | how far each of these is: days fetched, uploaded, checked | the module of that name in `gexpro/` |
| `record_backup.json`, `ledger_backup.json` | what of the record and of the ledger is in the private repository | `gexpro/record_backup.py` |
| `last_backup.json` | when and where the last zip was made | `gexpro/about.py` |
| `macro-{part}.json` | the newest answer of each source of Macro | `feeds/macro.py` |
| `drivers.json`, `positioning.json` | the Screener's page, the weekly positioning | `feeds/drivers.py`, `feeds/positioning.py` |
| `ff_calendar.json`, `truth_posts.json` | the calendar, the posts | `feeds/forexfactory.py`, `feeds/truthsocial.py` |
| `gexpro.ico` | the desktop shortcut's picture | `tools/make_shortcut.py` |

### Only in the hosted build

GitHub's build keeps the same stores in its `state` folder, and besides them these.

| Store | Holds | Written by |
|---|---|---|
| `calendar/` | the calendar as fetched, for the archive | `feeds/forexfactory.py` |
| `archive-index.json`, `archive-manifests.json`, `archive-ledger.json` | what the public `archive` branch holds | `gexpro/archive.py`, `gexpro/ledger.py` |
| `trackrecord-cache/`, `trackrecord-occ-cache/` | the records' backtests | `trackrecord/component.py`, `trackrecord/occ_series.py` |

### Who walks the saved calculations itself

New code reads `snapshots/` through `gexsys/session.py` `saved` with a `gexsys/kept.py` `Reader`: it opens a file only when its name is in
the window, skips what is no calculation, and reads each one once. These have their own walk, for a reason:

| Walk | Why |
|---|---|
| `gexsys/storage.py` `latest` | the engine's own: the newest usable calculation, from the back, stops at the first |
| `gexsys/session.py` `_session_snapshot` | the plan and the close: from the back, stops at the first that fits |
| `gexsys/session_move.py` `_newest_first` | the day's expected move, from the back; part of the levels, guarded by tests that are running |
| `gexsys/heatmap.py` `_day_columns` | whole days for the chart, each kept as one file in `kept/` |
| `gexsys/bands.py` `_snapshots` | names first, opens only the ones it draws from; input of band_width v4 |
| `gexpro/context.py` `_saved` | stops at the first; reading all kept the Alpha Ledger waiting 35 s |
| `gexpro/ledger.py` `calcs` | names only, its callers open one; input of level_overshoot v1 |
| `gexpro/flow_study.py` `saved_between` | the calculations of a few minutes, Tradier's only; input of positioning_v2 |
| `gexpro/registered.py` `labels_of` | the regime on screen at set minutes; input of the regime studies |
| `gexpro/passcheck.py` `newest` | only the newest name, every 30 seconds |
| `gexsys/component.py` `_last_saved` | when a source last answered: the newest day only, for Data health in the first minute after a start |
| `gexpro/cloud_capture.py` `own_within` | names only: whether this PC has its own calculation of that minute |
| `gexpro/archive.py` `candidates` | the hosted build's archive |

## The website

| File | Holds |
|---|---|
| `dashboard/index.html` | the markup of every page |
| `dashboard/assets/*.css` | the look in seven files, loaded in this order: `terminal` (tokens for colour, type and spacing, the frame), `cards`, `levels`, `tables`, `adapt` (narrow windows, notes, each look), `cockpit`, `desk` (Settings, Quant, Pro strategies, Sandbox). Of two rules as strong, the later one wins |
| `dashboard/js/*.js` | the behaviour: one file per page (the Cockpit's in parts, `cockpit-*.js`), plus the shared ones (`core.js`, `price.js`, `clock.js`, `shell.js`, `help.js`, `alerts.js`, `chart.js`, `chart-axis.js`), loaded in order as plain scripts, `main.js` last |
| `dashboard/assets/library.js` | the Library's lessons and the Glossary: content only (`forHelp` ties each "?" to its lesson) |
| `dashboard/dev/` | the developer dashboard |

No framework and no build step. The server hands the files out as they are; the hosted build copies them and adds a content
hash to their links, so a browser never keeps an old one. Every module with `data-help="key"` gets a "?"; its text is in
`HELP` in `dashboard/js/help.js`.

## Adding a feature

1. A new package beside the others, say `flows/`. It imports the standard library and its own modules only.
2. In it `component.py`, with a component as above, and a Data health row for each outside source.
3. Add it to `default_components()`, to `ALLOWED` in `tests/test_architecture.py`, to `pyproject.toml` (`"flows*"`), to
   the table above and to `docs/MAP.md`.
4. Its page: a button and a view in `dashboard/index.html`, a file in `dashboard/js/` with its load and draw functions, a row in
   `PAGES` (`shell.js`), an entry in `API` and `DEFAULT_H` (`core.js`), a `HELP` text. The Live table (`live-table.js`) is a good one
   to copy.
5. `tests/test_flows_*.py`, with the network replaced by saved answers.

## Commands

| Command | Does |
|---|---|
| `python -m gexpro serve --auto` | the local site and all background work (what `START.bat` runs) |
| `python -m gexpro build-site --out _site --state .state` | the hosted copy (the GitHub workflow) |
| `python -m gexpro backup`, `restore <zip>` | the data folder, to and from a zip |
| `python -m gexpro.day_replay --day 2026-12-21` | one saved day through the real app, in its own process |
| `python tools/demo.py` | the same with a made-up day |
| `python -m gexsys demo`, `snapshot`, `audit`, `replay`, `sensitivity` | the engine alone: made-up levels, one live calculation, a check end to end, how stable the levels were, and under other guesses about the dealers |
