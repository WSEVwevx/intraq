# Tests

About 2,800 tests in one file per feature. They need no account and never touch the network.

```bash
python tools/run_tests.py
```

runs all of them, side by side, in a few minutes. `python tools/run_tests.py --for` runs only those that cover what you
changed and says why each, `python tools/run_tests.py engine cockpit` only those you name. GitHub runs everything on each pull request, and nothing merges without it.

## Which kind to write

| You changed | Write | Look at |
|---|---|---|
| a formula or a number | a unit test on a small chain you can work out by hand | `tests/test_engine.py`, helpers in `tests/util.py` |
| how a source is read | its answer as a file or a string, a broken one and an empty one | `tests/test_feeds_macro.py`, `tests/fixtures/macro/` |
| times, holidays, roll weeks | the odd days: early close, daylight saving, a holiday evening | `tests/test_marketcal_mapping.py` |
| what a page says | the page's own code run in Node on a made-up answer | `tests/test_alerts_page.py` |
| what a page looks like or does | the page in a real browser on a made-up day | `tests/test_browser_cards.py`, `tests/browser_day.py` |
| a bug, anywhere | the case that went wrong, with the date, failing before the fix | any file named after the feature |

## What checks the checks

- **The golden case** (`tests/fixtures/golden/`): one chain with the expected result worked out by separate code that
  never saw the engine. `tests/test_golden.py` holds the engine to it.
- **Broken on purpose** (`tests/test_browser_broken.py`): cards are broken one by one to prove that the page tests notice.
- **Recounts** (`tools/verify_*.py`): the same numbers worked out again from the raw data, run by the app after every
  close and by `python tools/check.py`.

A test that needs Node, a browser or numpy skips, and says so, when it is missing. GitHub's runner has no numpy: a test that
needs it must skip there, and `.github/workflows/tests.yml` runs it once more with numpy when its file is named there
(the version and the hash in `tests/requirements.txt`).
