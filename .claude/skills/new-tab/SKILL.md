---
name: new-tab
description: Add a new page (tab) to the INTRAQ website the house way - source proof first, then data in the Python engine, the page in dashboard/, a Data health row, tests, the size map, and a sweep. Use whenever the user asks for a new tab, page or section built on new data.
---

# /new-tab <what it shows>

Stop after step 1 and wait for the user's OK. Everything else follows CLAUDE.md.

1. Proposal (no code yet):
   - The source: URL, what it costs (must be free, no key or account), its terms, and how often it updates.
   - A raw response sample fetched now from this PC. Only if the hosted site or a cloud job needs the source: from
     GitHub too (`.github/workflows/probe.yml`; add it to `tools/probe_sources.py` on the branch and run the workflow).
     A source that refuses GitHub can still feed the local site: say so.
   - The exact math from raw fields to every number shown, with units and the "as of" time of each.
   - A wireframe (ASCII) at 1366px and 900px: the key number first, help text behind "?".
   - What a trader would do with it. If the answer is "nothing", propose dropping it.
2. A worktree on its own branch (`git worktree add -b tab-<name> <folder> origin/main`), never a switch in the main
   checkout.
3. Engine: a feed module that returns data with its "as of" time, and `sources()` rows for Data health (status
   down / failing / late / partial / waiting / ok, with the reason in words). Missing data is "unavailable" and why,
   never stale numbers shown as current.
4. Page: a `button[data-p]` in `dashboard/index.html` and its view; rendering in its own file in `dashboard/js/`; add the
   new view's card heights to `DEFAULT_H` (wide and narrow) so nothing jumps while loading. NQ and ES, dark and light.
5. Hosted build, only when the page belongs there too: the data file is written by `build-site`. Tradier and LSE data
   never do.
6. Tests: a unit test for every number (fixtures from the raw sample), a parse test for a bad or empty response,
   and the health row. Ask the `verifier` subagent to recompute the numbers from the raw sample.
7. Run the new tests (`python tools/run_tests.py <names>`) and look at the new page at 1920, 1366 and 900 px, NQ and ES,
   dark and light. `/check` only when the owner asks.
8. `/code-review` the diff, then push, open a PR whose body says what was verified and what was not, and merge it as in
   CLAUDE.md.
