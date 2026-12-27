# INTRAQ

Modeled gamma-exposure levels for NQ and ES futures day traders: where price may react, what regime the day is in, and
what just changed. INTRAQ reads the options chains (SPX and SPY for ES, NDX and QQQ for NQ), works out the levels, shows
them on its own site and hands them to TradingView as one paste. It never places an order and does not predict.

![The Cockpit on a made-up day: regime, zero gamma, expected range, a map of today's levels, the ladder, and Director between them and what changed](docs/img/cockpit.png)

*The Cockpit, playing a made-up day from the project's own tests. No real quote is in the picture.*

What sets it apart:
- every number can be recounted from the raw data by separate code;
- it says why a level moved, not only that it moved;
- it keeps an honest record of how its own levels did, misses included.

## I want to…

| | Open |
|---|---|
| use INTRAQ: start it, read the pages, copy the paste | [User guide](docs/USER_GUIDE.md) |
| put the levels on my TradingView chart | [TradingView setup](docs/TRADINGVIEW_SETUP.md) |
| know what the levels are not | [Limitations](docs/LIMITATIONS.md) |
| check the math | [Methodology](docs/METHODOLOGY.md) |
| fix something that looks wrong | [Troubleshooting](docs/TROUBLESHOOTING.md) |
| read or change the code | [Contributing](docs/CONTRIBUTING.md), then [the project map](docs/MAP.md) |
| see everything that is written down | [All documents](docs/README.md) |

## Start it

**Windows, to use it.** Install Python 3.11 or newer, then double-click `START.bat`. It opens http://127.0.0.1:8765.
`python tools/make_shortcut.py` makes a desktop shortcut that opens INTRAQ in its own window.

**Any system, to look around.** The demo plays a made-up trading day through the real app. It needs no key and asks no
server for anything; every page says that its numbers are invented. It opens on http://127.0.0.1:8770:

```bash
pip install -r requirements.txt
```

```bash
python tools/demo.py
```

**Without installing anything.** A copy built by GitHub, on free data: https://wsevwevx.github.io/intraq/. It is rebuilt
every few minutes while the futures trade ([how](docs/HOSTING.md)).

## How it works

```
options chain ─► checked ─► gamma of every contract ─► levels ─► in futures prices ─► the site, the paste, the record
 providers/    normalize.py        engine.py          levels.py      mapping.py         gexpro/, export.py, trackrecord/
```

| Folder | What it is |
|---|---|
| `gexsys/` | the engine: options data, the math, the levels, the TradingView paste |
| `feeds/` | news, the economic calendar, quotes, the stocks that move the index |
| `briefings/` | the morning and Asia briefings and the weekly recap |
| `trackrecord/` | each session's plan, frozen before the open and graded after the close |
| `gexpro/` | the app that joins the four above: the local site, the hosted build, studies, data health |
| `dashboard/` | the site itself: plain HTML, CSS and JavaScript, no framework, no build step |
| `pine/` | the TradingView indicator (Pine v6) |
| `tests/`, `tools/`, `studies/` | the tests, the independent recounts, the registered studies |
| `docs/` | the documents |

The first four never import each other, and a test makes sure of it. Python 3.11 or newer; at run time the standard
library is enough, plus the time-zone data Windows lacks.

## What to know before you trust it

- The levels are a model: public open interest times an assumed dealer side. That side is a guess nobody can check, and
  it is the largest source of error.
- Open interest is counted once a day, after the close. Positions opened today show tomorrow.
- So far INTRAQ's own record shows no edge: its walls did not hold better than ordinary prices. The page says so, with
  the sample size.

INTRAQ was called GEX PRO until 18 Dec 2026. The packages `gexpro` and `gexsys`, the data folder `%LOCALAPPDATA%\gexsys`
and the `GEXPRO_*` settings keep their names. What changed and when: [CHANGELOG.md](CHANGELOG.md).

*Not investment advice. Levels are estimates; alerts can be late, missed or repeated.*
