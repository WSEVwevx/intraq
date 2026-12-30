# INTRAQ

The goal: the best gamma-exposure terminal an NQ/ES futures day trader can use. They open it before the bell, keep it
on screen all session, and trust it enough to stop checking it. One wrong, stale or invented number ends that trust.

They bring three questions: **where will price react, what regime are we in, what just changed?** Every card answers
one of them faster than the trader could without it, or it goes.

What sets INTRAQ apart, so protect and extend it:
- every number can be recounted from raw data by independent code;
- it says why a level moved, not only that it moved;
- it keeps an honest record of how its own levels did.

When goals pull against each other: correct, then current, then clear, then fast, then new.

## Finding your way
- `docs/MAP.md` says which file owns what: search it first, for the word you need. `docs/METHODOLOGY.md` has the math.
  Both are long: read the part you need, never the whole file. `docs/LIMITATIONS.md` says what the levels are not,
  `docs/style.md` the look, `docs/VISION.md` the product; `docs/README.md` lists every document.
- `notes/` (gitignored, never commit) holds the owner's plans and hand-overs. For work in progress, read the newest
  state file in `notes/prompts/` first.
- Python 3.11+, standard library only at runtime. The site is plain JS and CSS: no framework, no build step.
- `gexsys`, `feeds`, `briefings` and `trackrecord` never import each other; `gexpro` joins them.
- The local site (START.bat, http://127.0.0.1:8765) is the product. The hosted one
  (https://wsevwevx.github.io/intraq/) is the free backup, built by GitHub.

## Think like the desk
- Levels are a model: public open interest times an assumed dealer sign. The sign is the largest error. Write
  "modeled", never "dealers are doing X".
- Open interest is end of day. An intraday change in a level is price, IV, time or ETF conversion, not new positions;
  0DTE positions opened today are invisible until tomorrow.
- Levels are computed in index prices. On futures, use the mapping frozen with the plan at 09:30, never a later ratio.
  Roll weeks (from 8 days before the quarterly expiry) are flagged in every study.
- Before building a feature, ask what the trader does differently because of it. "Nothing" means don't build it: say
  so and propose something better.
- An edge is a claim. It needs a pre-registered study, its sample size and a null to beat. "No edge found" is a result
  worth showing.

## Data
- Free only: no paid tiers, new keys or accounts, no getting around bot checks or CAPTCHAs.
- A source for the local site only has to work from this PC. One that the hosted site or a cloud job needs must also
  answer from GitHub's servers (`.github/workflows/probe.yml`).
- **Ask first only for a new outside source, a whole new page, or a change to what a level or the regime means:** show
  the source, a raw sample, the exact math and a wireframe, and wait for a yes. Ask in the chat, several at once; a
  proposal left in a file is not asking. What the owner asked for, and any improvement to something already there from
  data already approved, needs no yes: build it and show it working.
- Approved exceptions:
  - The LSE key (`~/.lse_key`): this PC only, and its data never leaves it.
  - Tradier (`~/.tradier_key`, read-only `/markets/` calls): this PC and the PRIVATE repo `WSEVwevx/intraq-data`,
    which archives it nightly and captures it while this PC is off with its own `TRADIER_KEY` secret.
  - The daily lists of NEOS (QQQI, SPYI, QQQH, CSHI) and Global X (QYLD, XYLD): this PC only, each once a trading day. A refusal is
    written down, never tried another way.
  - moomoo (`~/.moomoo_login`, made by the owner's own sign-in, reading quotes only): QQQ's and SPY's order books, this PC only, never stored.
  - None of these ever reaches the public repo, the hosted site or a log. Public workflows may start the private capture but
    never hold its key or data.
- This PC never requests cboe.com or api.nasdaq.com; it uses the hosted copy, labelled with its time.
- Store UTC, display ET. Sessions, holidays, early closes, DST and rolls come only from `gexsys/marketcal.py`: never
  hard-code a date, 09:30 or 16:00.

## Honesty
- Every number shows its "as of" time; every statistic its sample size; every estimate says it is one.
- Missing data says "unavailable" and why. Old data never looks current.
- Every outside source has a Data health row (`sources()` on its component, `gexpro/health.py`).
- Report what was not verified, in the PR and to the owner. Never claim a check, or a TradingView compile, that was
  not done.

## Proof
- Every number has a unit test. Every formula also gets an independent recount that shares only the raw input (the
  `verifier` subagent, or a `tools/verify_*.py` step in `tools/check.py`), with tolerances fixed before it runs.
- No look-ahead: an input to a session's result must be knowable before its 09:30. Studies pass
  `tools/stress/lookahead_audit.py`, use fixed seeds, and show the hash of their versioned definition.
- Never rewrite graded track-record files or archive files. Add new files or a new series.

## The terminal
- The key number first, readable in a second from across the desk. Explanations go behind "?".
- The futures price here can be minutes old: lead with a level's own price and its side. Never points or σ away from it.
- Dense but calm: one colour per meaning, numbers aligned, nothing that moves without a reason. No hype, no "signals".
- Keyboard first: a new page or action gets a command-bar entry.
- NQ and ES, dark and light, at 1920, 1366 and 900 px (check them all only when layout changes): no horizontal scroll,
  no layout jump. New cards go in `DEFAULT_H` (`dashboard/js/core.js`); anything filled in later reserves its space.
  Desktop only, no phone work.
- Colours and spacing come from the tokens in `terminal.css`. Look at the page in a browser before calling it done.

## Safety
- No orders, ever. Simulated trades are labelled hypothetical. No investment advice.
- Never print, paste, log or commit a token or secret. Never read or change a repository secret; the owner adds them.
- Never send the owner's name or email to an outside service.
- No hooks, scheduled tasks or anything else that starts work on its own. `/check` runs only when the owner asks.
- TradingView: Pine Editor, toolbars, menus, settings, object tree and keyboard only. Never click the chart; restore
  its state afterwards.

## How to work
- Own the outcome. Within approved work, decide, build, prove, merge and deploy without asking at each step. Ask only
  for what is the owner's: a new outside source or page, what a level means, money, anything that can't be undone.
- Find the cause before the fix, and leave a test that would have caught it. Fix small bugs you meet on the way too;
  report what is big or the owner's to decide.
- Work in a worktree on its own branch. Never switch branches or stash in the main checkout: the running app serves the
  dashboard from it, and other sessions share it. Put changes that are ready together in one PR: each merge costs
  about 10 minutes, and while GitHub works, do the next thing instead of waiting.
- **Spend time and usage only where the change needs it.** Pick the smallest check that would catch the mistake, run it
  once, and don't repeat a check that passed unless that code changed since.
  - Every change: the test files that cover it (`python tools/run_tests.py cockpit level_map`) and pyflakes on changed
    Python. GitHub runs the whole suite on the PR and that is the gate before a merge, so don't also run it here.
  - The whole suite here, `/code-review`, `python tools/check.py` (or `--only=` the parts touched) and the `verifier`:
    only when a number, formula, data source, capture, grading or shared engine code changes.
  - Page changes: one look at the changed page. All sizes, both markets and both themes only when layout or colours
    change.
  - Words, docs, notes: no tests beyond GitHub's.
  - Subagents, sweeps, stress runs and long studies: only when the owner asks or nothing smaller can answer.
- The PR body says what was and was not verified.
- Merge your own PR once its `tests` check passes: `python tools/merge_deploy.py <n>` (merges, waits for main's tests,
  deploys, confirms the commit). Never push to `main` or merge a failed check.
- Trading days, 8:30 AM to 3:15 PM CT: no app restart, no `git pull` in the main checkout, no merge that touches the
  capture, the hosted build or the cloud jobs. Page, wording and docs PRs may merge any time. The running app keeps its
  old code until a restart after the cash close.
- Done means the checks this change needs passed, it is deployed, and you have seen it work.
- Tell the owner in short plain words, times as 12-hour CT: what changed, what it means for a trader, what is left.

## Traps
- Line endings are mixed (CRLF and LF, `* -text`). Make exact edits, keep each file's own style, never rewrite a
  whole file.
- GitHub's test runner has no numpy: tests that need it must skip there.
- `CHANGELOG.md` conflicts whenever two PRs are open. Rebase and keep both entries.
- `tests/test_map.py` fails when a new module or route is missing from `docs/MAP.md`; `tests/test_docs.py` when a link is
  broken, a document is missing from `docs/README.md` or a component from `docs/ARCHITECTURE.md`.
