# Tools

Commands for people, run from the project folder. The app itself needs none of them, except the recounts, which it runs
after every close. [docs/MAP.md](../docs/MAP.md#tools) has one line on every file.

## Every day

| Command | Does |
|---|---|
| `python tools/where.py zero gamma` | where a thing lives: the code, the page that draws it, its address, its section in docs/, its tests |
| `python tools/run_tests.py --for` | runs the tests that cover what you changed, and says why each; `--for <files>` those files', `--near` only the nearest, for a first look |
| `python tools/run_tests.py cockpit engine` | runs those test files; without names, all of them side by side |
| `python tools/merge_deploy.py 123` | merges pull request 123 if it is the owner's own, exactly the commit whose tests passed; waits for the tests on `main`, deploys the hosted copy, confirms the commit |
| `python tools/check.py` | everything: tests, linters, every recount. `--help` lists the steps, `--only=math,bands` runs some, `--quick` leaves out the live ones |
| `python tools/make_shortcut.py` | makes the desktop shortcut |
| `python tools/demo.py` | the app on a made-up day, for a first look: no key, no request to anyone |

## The recounts: is this number right?

Each `verify_*.py` works numbers out again from the raw data with its own code, and ends with ALL MATCH or names the
number and both values. They read only.

| File | Recounts |
|---|---|
| `verify_tradier.py` (with `levels_recount.py`), `replay_recount.py` | the levels, from Tradier's raw answers |
| `verify_greeks.py` | vanna, charm, the charm clock and the reaction counts, from the raw answers and the saved candles and levels |
| `verify_math.py`, `verify_smile.py`, `verify_livevol.py` | the levels on the free path, from OCC, Yahoo and LSE |
| `verify_agree.py` | that every page, paste and brief shows the same levels, and that pages counting the same thing agree or say why not |
| `verify_basis.py`, `verify_live_price.py` | index prices turned into futures prices, and the live futures price |
| `verify_order_book.py` | level 2, the orders beside the price, from moomoo's answer as it came |
| `verify_level_bubbles.py` | the level bubbles: what traded at each level against the usual, from the saved trades, and what became of the orders, from the looks the app kept |
| `verify_auction.py` | the Cockpit's Auction view, from the futures' minutes and saved trades |
| `verify_tandem.py` | the Cockpit's Tandem view: CVD, the SMT marks and the shares of the expected move, on every saved day and as the app has them now |
| `verify_order_flow.py` | who bought and who sold a minute, from the saved option trades |
| `verify_em.py`, `verify_bands.py` (with `bands_recount.py`), `verify_gauges.py`, `verify_bias.py`, `verify_heatmap.py`, `verify_quant.py` (with `first_walk.py`) | what its name says |
| `verify_zero_causes.py` | the Levels page's line on what zero gamma hangs on, from Tradier's saved answers and the written formula |
| `verify_ghosts.py` | the Cockpit's "Today against the sessions before" |
| `verify_track.py`, `verify_alpha.py`, `verify_edge.py`, `verify_ledger.py`, `verify_registered.py`, `verify_heavy.py`, `verify_holders.py` | the record: plans, grades, the joined Alpha Ledger, the Edge tests' tables, the half-hour ledger, the registered studies, the heavy lines' trial, who sold a heavy line |
| `verify_golden.py` | the golden case the engine's tests are held to |

## Now and then

- `session_watch.py` records a live session and sums it up; `tradier_day.py` does the same from saved files.
- `probe_sources.py` asks every outside source once whether it still answers.
- `tradier_archive.py`, `import_occ_raw.py`, `backfill_bars.py` move saved data around. They add, never overwrite.
- `band_studies.py` shows how many sessions the two band studies have; `pricing_stress.py` tries every pricing formula
  over a wide grid.
- `parity.py` runs saved inputs through the engine again, to compare two versions of the code.
- `watchdog.py` and `probe_vix.py` are GitHub's: the first restarts the hosted build when it gets stuck.
- `stress/` holds one longer experiment per file, each with its tolerance written down first.
