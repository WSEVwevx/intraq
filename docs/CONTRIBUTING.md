# Contributing: read, run and change the code

For whoever opens this project for the first time. Half an hour, in this order.

1. [Run it](#run-it) without any account.
2. [Follow one number](#follow-one-number) from the options chain to the screen.
3. [Find what you need](#find-what-you-need).
4. [Change something](#change-something), then prove it.

## Run it

[Start it](../README.md#start-it) has the two commands of the demo: the first hour and a half of a made-up day, played
through the real app. The app itself is `python -m gexpro serve --auto`, on http://127.0.0.1:8765. It reads the free public
sources ([which ones](DATA_PROVIDERS.md)); with a key on this PC, also Tradier and LSE.

It runs on Python's standard library and one package, the time-zone data that Windows lacks. numpy is optional: with it the
calculation is faster and the levels get their 80% bands; without it Data health says the bands are off.

The checks use a few more things: three packages (this numpy needs Python 3.12 or newer), [Node](https://nodejs.org) for
the tests that run the page's code, and Chrome or Edge for the tests that open the page.

```bash
pip install pyflakes==4.0.3 vulture==2.16 numpy==2.5.4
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

```bash
python tools/where.py zero gamma
```

says where a thing lives: the code with its lines, the page that draws it, its address, its section in the documents, its
tests. Ask for a thing, for the words on a card (`What changed`) or for an address (`/api/quant`).

- [MAP.md](MAP.md) has every file, page and address with one line on what it owns. A test keeps it complete.
- One page of the site is one file in `dashboard/js/`, the Cockpit's in parts (`cockpit-*.js`). One part of the app is one
  component ([the list](ARCHITECTURE.md#components)).
- What is saved on this PC, who writes it and who reads it: [the data map](ARCHITECTURE.md#what-is-kept-on-this-pc).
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

[The change skill](../.claude/skills/change/SKILL.md) is the way from a task to the running app, step by step. It is written
for Claude and holds for people too: where it names a helper of the owner's PC, the way without it stands beside it. The
rules it follows are in [CLAUDE.md](../CLAUDE.md), which package may import which in [ARCHITECTURE](ARCHITECTURE.md).

### Bigger changes

| You want to add | Follow |
|---|---|
| a page | `.claude/skills/new-tab/SKILL.md`: source, math and sketch first, then the code |
| a study ("does X work?") | [studies/README.md](../studies/README.md): written down before any result |
| a part with its own data | [ARCHITECTURE, Adding a feature](ARCHITECTURE.md#adding-a-feature) |
| an outside source | [DATA_PROVIDERS](DATA_PROVIDERS.md), a Data health row, and a replaced network in its tests |

## Play a day again

A saved day runs through the real app in its own process, with its own clock, address and folder. It makes no outside
request.

```bash
python -m gexpro.day_replay --day 2026-12-21
```

It needs the day's saved Tradier answers, so it works on the PC that saved them. The browser tests use a made-up day
instead (`tests/replay_fixture.py`), which runs anywhere. The developer dashboard has a button for it.

## Check everything

`python tools/check.py` runs the tests, the linters and every independent recount. A part of it, and what each tool does:
[tools/README.md](../tools/README.md).

GitHub's own jobs are in `.github/workflows/`; each file starts with what it does and when.
