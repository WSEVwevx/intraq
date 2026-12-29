# Contributing: read, run and change the code

For whoever opens this project for the first time. Half an hour, in this order.

1. [Run it](#run-it) without any account.
2. [Follow one number](#follow-one-number) from the options chain to the screen.
3. [Find what you need](#find-what-you-need).
4. [Change something](#change-something), then prove it.

## Run it

Python 3.11 or newer. The app itself needs one package, the time-zone data that Windows lacks.

```bash
pip install -r requirements.txt
```

```bash
python tools/demo.py
```

Open http://127.0.0.1:8770. It plays the first hour and a half of a made-up day through the real app and says so on every
page. The app itself is `python -m gexpro serve --auto`, on http://127.0.0.1:8765. It reads the free public sources
([which ones](DATA_PROVIDERS.md)); with a key on this PC, also Tradier and LSE.

The checks use a few more things: three packages, [Node](https://nodejs.org) for the tests that run the page's code, and
Chrome or Edge for the tests that open the page. A test skips, and says so, when its tool is missing.

```bash
pip install pyflakes vulture numpy
```

## Follow one number

The call wall you see on the Cockpit, in the order it is made. Open the files side by side once and the rest of the
project explains itself.

| Step | Where | What happens |
|---|---|---|
| 1 | `gexsys/providers/tradier.py` `fetch_snapshot` (or `occ.py`, `synthetic.py`) | the chain: every contract with its quote and open interest, as one `ChainSnapshot` (`gexsys/models.py`) |
| 2 | `gexsys/normalize.py` `normalize` | broken rows dropped or repaired, each with a count |
| 3 | `gexsys/engine.py` `compute` | implied vol, gamma and dollar exposure per contract, added up by strike |
| 4 | `gexsys/levels.py` `summarize` | the levels picked from the strikes: call wall, put wall, zero gamma, C1 and on |
| 5 | `gexsys/mapping.py` `map_summary` | index prices turned into futures prices |
| 6 | `gexsys/pipeline.py` `run_once` | steps 1 to 5 in one go, and the result saved (`gexsys/storage.py`) |
| 7 | `gexsys/service.py` `MarketWorker.step` | does that every minute, keeps the last good result, publishes the paste |
| 8 | `gexsys/component.py` `/api/all` | answers the page |
| 9 | `dashboard/js/main.js` `load`, then `cockpit.js` | draws it |
| 10 | `tools/verify_tradier.py` | works the same number out again from the raw answer, with its own code |

The math of each step is in [METHODOLOGY](METHODOLOGY.md); how the parts are joined, in [ARCHITECTURE](ARCHITECTURE.md).

**Watch it live.** While the app runs, http://127.0.0.1:8765/dev is the developer dashboard: the same journey with
today's numbers and times, how fast every answer is, the log in plain words, and a search for which file does what.
*Point at it* opens the app inside the page; a click on any card names the lines that draw it. It answers only on this PC.

## Find what you need

- **[MAP.md](MAP.md) first.** Every file, page and address with one line on what it owns. Search it for your word. A
  test keeps it complete.
- One page of the site is one file in `dashboard/js/`. One part of the app is one component
  ([the list](ARCHITECTURE.md#components)).
- Why something is the way it is: [decisions/](decisions/), then [history/](README.md#history), then `git log -S "words"`.
- A comment that names `notes/…` points at the owner's private plans, which are not in the repository. What you need to
  know stands in the comment, in the methodology or in the history.

Words the code uses:

| Word | Means |
|---|---|
| pass | one calculation of one market, from the chain to the levels |
| snapshot | a pass saved to disk, one JSON file (`ChainSnapshot` is the chain before the calculation) |
| plan | the last pass before 9:30 ET, frozen, then graded after the close |
| slot | a time at which something is due: a paste, a capture, a row of the levels ledger |
| paste, payload | the text the TradingView indicator reads |
| component | one part of the app, with its own addresses and background work |
| recount | the same number worked out again by separate code |
| hosted | the copy GitHub builds; `STATIC` in the page's code |

## Change something

`python tools/where.py zero gamma` (or a card's title, or `/api/quant`) says where a thing lives: code, page, address, docs, tests.

1. **Branch.** Work in a worktree, never in the folder the running app is served from:
   `git worktree add -b my-change ../my-change origin/main`.
2. **Change it, with a test.** A bug gets a test that fails without the fix. A number gets a unit test; a formula also
   gets an independent recount ([how](../tests/README.md)).
3. **Run what covers it.** `python tools/run_tests.py cockpit level_map` runs `tests/test_cockpit.py` and
   `tests/test_level_map.py`; without names it runs everything, side by side. `python -m pyflakes <files>` for Python.
   `python tools/run_tests.py --for` finds and runs the tests that cover what you changed (`--for <files>`: those files).
4. **Look at it** in a browser, if a page changed: NQ and ES; dark and light at 1920, 1366 and 900 px if the layout did.
5. **Write it down.** A line in `CHANGELOG.md` under the day's date, the row in `docs/MAP.md` for a new file, the
   document that describes it.
6. **Pull request.** GitHub runs the whole suite. The text says what was checked and what was not.
7. **Merge.** `python tools/merge_deploy.py <number>` merges, waits for the tests on `main`, deploys the hosted copy and
   confirms the commit. Nobody pushes to `main` directly.
8. **On the PC that runs it:** `git fetch origin`, `git merge --ff-only origin/main`, then restart the app. It keeps its
   old code until then.

On trading days between 9:30 AM and 4:15 PM ET: no restart, no pull into the running copy, and no merge that touches the
capture, the hosted build or the cloud jobs.

### Rules that surprise people

- **The four feature packages never import each other.** `gexpro` hands one's data to another as plain dicts.
  `tests/test_architecture.py` fails otherwise.
- **Times come from `gexsys/marketcal.py` only.** Never write 9:30, 16:00 or a date into code: early closes, holidays,
  daylight saving and roll weeks are its job. Store UTC, show ET.
- **No look-ahead.** Whatever goes into a session's result must have been known before its 9:30.
- **Graded files and archives are never rewritten.** A better rule starts a new series beside the old one.
- **Missing data says so.** `None` and a reason, never a stale number that looks current.
- **Keys stay on this PC.** Tradier and LSE data never reach the public repository, the hosted site or a log.
- **Line endings are mixed** (`* -text` in `.gitattributes`). Keep each file's own; never rewrite a whole file.
- **No runtime packages.** The app runs on the standard library alone. numpy is optional: with it the calculation is
  faster and the levels get their 80% bands; without it Data health says the bands are off.

### Bigger changes

| You want to add | Follow |
|---|---|
| a page | `.claude/skills/new-tab/SKILL.md`: source, math and sketch first, then the code |
| a study ("does X work?") | [studies/README.md](../studies/README.md): written down before any result |
| a part with its own data | [ARCHITECTURE, Adding a feature](ARCHITECTURE.md#adding-a-feature) |
| an outside source | [DATA_PROVIDERS](DATA_PROVIDERS.md), a Data health row, and a replaced network in its tests |

A new outside source, a whole new page, or a change to what a level means is the owner's decision: ask first.

## Play a day again

A saved day runs through the real app in its own process, with its own clock, address and folder. It makes no outside
request.

```bash
python -m gexpro.day_replay --day 2026-12-21
```

It needs the day's saved Tradier answers, so it works on the PC that saved them. The browser tests use a made-up day
instead (`tests/replay_fixture.py`), which runs anywhere. The developer dashboard has a button for it.

## Check everything

```bash
python tools/check.py
```

runs the tests, the linters and every independent recount, one after the other; `--quick` leaves out the parts that need
live or saved data, `--only=math,bands` runs the ones you name, `--help` lists them. What each tool does:
[tools/README.md](../tools/README.md).

GitHub's own jobs are in `.github/workflows/`; each file starts with what it does and when.
