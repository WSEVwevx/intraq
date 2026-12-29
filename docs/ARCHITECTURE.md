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
| `gexpro.trade_stream.TradeStream` | none: each near trade with its bid and ask, live | this PC, with Tradier |
| `gexpro.live_price.LivePrice` | `/api/live-price`, `/api/live` (a line that stays open) | this PC, with Tradier |
| `gexpro.level_watch.LevelWatch` | `/api/level-watch` | this PC, with Tradier |
| `gexpro.holders.Holders` | none: which fund sold a heavy line, for the level watch | this PC, with Tradier |
| `gexpro.page_errors.PageErrors` | `/api/page-error` (POST): script errors of the page, into the log folder | this PC |
| `trackrecord.tradier_series.TradierTrackRecord` | `/api/trackrecord-tradier` | this PC, with Tradier |
| `gexpro.record_backup.RecordBackup` | none: that record's files and the levels ledger's, copied to the private repository | this PC, with Tradier |
| `trackrecord.joined.AlphaLedger` | `/api/alpha-ledger`, `/api/alpha-pastes` | everywhere: the records above read as one |
| `gexpro.ghosts.Ghosts` | `/api/ghosts` | this PC: the sessions before today, each in the move its own plan had priced |
| `gexpro.ledger.Ledger` | `/api/ledger` | everywhere: the levels at every half-hour, kept for good |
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

**Two processes.** Python computes one thing at a time, so the hours of band draws, edge tests and pin counts run in a
second, low-priority process (`gexsys/helper.py`): same functions, same numbers, and no page waits for them.

**What is kept between starts.** Reading weeks of saved calculations took seconds. `gexsys/kept.py` writes down what the
chart and the session readers took from them, one file per day in the data folder's `kept`; each entry is checked against
its snapshot, and each file against the version of the code that wrote it.

## What is kept on this PC

The folders that matter in `%LOCALAPPDATA%\gexsys`; `HOLDS` in `gexpro/dev.py` says which have a copy elsewhere. `{M}`
is NQ or ES. Raw answers, graded files and the ledger are never rewritten; "for good" means never deleted either.

| Folder | Holds | Written by |
|---|---|---|
| `snapshots/{M}-{SOURCE}/` | every calculation, one JSON each; Tradier's and the OCC + LSE estimate's for good, the others 12 days | `gexsys/storage.py` |
| `tradier_raw/`, `tradier_compact/` | every Tradier answer byte for byte, and its small copy, for good | `gexsys/providers/tradier_raw.py`, `gexpro/tradier_archive.py` |
| `tradier_raw_far/` | the expiries past 45 days, about hourly | `gexpro/far_chain.py` |
| `tradier_raw_stream/` | each near option trade with its bid and ask, a file a minute; QQQ's and SPY's trades | `gexpro/trade_stream.py` |
| `tradier_raw_cloud/`, `tradier_raw_cloud_far/` | what the private repository captured while this PC was off; not archived again | `gexpro/cloud_capture.py` |
| `lse/stream/`, `lse/futures/` | LSE's option trades and its NQ and ES trades, by minute, for good | `gexsys/providers/lse_stream.py` |
| `occ_cache/raw/<UTC day>/` | each distinct open-interest and vol file, gzipped | `gexsys/providers/occ.py` |
| `fund_lists/` | the six funds' daily lists | `feeds/holdings.py` |
| `ledger/{M}-{SOURCE}/{day}.jsonl`, `ledger/pastes/` | the levels at every half-hour, and each paste as published | `gexpro/ledger.py` |
| `trackrecord*/` | plans, grades, saved minutes: a folder for each record | `trackrecord/` |
| `registered/`, `flow/`, `bands/`, `quant/` | what the registered studies, the flow study, the level bands and the Quant page saved | their modules |
| `live_price/{day}.jsonl` | the live price, a row a minute, and its miss | `gexpro/live_price.py` |
| `briefings/` | the last 40 daily briefings, and the weekly recaps for good; no copy elsewhere | `briefings/component.py` |
| `mathcheck.json`, `passcheck.json` | the last check and the history of earlier ones, which cannot be made again | `gexpro/mathcheck.py`, `gexpro/passcheck.py` |
| `sessionlog/` | what the running app said through a session, when the recorder was on; no copy elsewhere | `tools/session_watch.py` |
| `kept/`, `studies-joined.json` | answers written down so that a start or a page need not wait: can be made again | their modules |
| `logs/` | `gexpro.log`, `window.log`, `page-errors.jsonl` | `gexpro/about.py`, `gexpro/window.py`, `gexpro/page_errors.py` |

## The website

| File | Holds |
|---|---|
| `dashboard/index.html` | the markup of every page |
| `dashboard/assets/terminal.css` | the look: tokens for colour, type and spacing first |
| `dashboard/js/*.js` | the behaviour: one file per page, plus the shared ones (`core.js`, `clock.js`, `shell.js`, `help.js`, `alerts.js`), loaded in order as plain scripts, `main.js` last |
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
