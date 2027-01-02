---
name: change
description: Change INTRAQ, from a task to live - one command finds the place, one runs its tests, then ship and look. Use for every change to code, pages or documents, before the first file is opened.
---

# /change <what>

Less than 30 KB read before the first edit. The rules are in `CLAUDE.md`, the steps here. In Git Bash, set in each call:
`M="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")"; T="$M/notes/tools"`. `$M` is the main checkout, from inside a worktree too. **(PC)** marks a helper in `$T`, which only the owner's PC has (`$T/README.md`: every command in full); "else" is the way without it.

1. **Find.** `python tools/where.py "words on the page"`, or a thing (`zero gamma`), or an address (`/api/quant`): the code with its lines, the page, the document, the tests. Read those lines, not the files. It can guess wrong, and of the places that say a text it names four: `git grep -nF "<words>" -- dashboard '*.py' | cut -c1-140` shows all.
2. **What does it touch?**
   | It touches | Then |
   |---|---|
   | a new outside source, a whole new page, what a level or the regime means | the owner's yes first (`CLAUDE.md` says what to show). A page goes by `/new-tab`, "does X work?" by `/backtest-study` |
   | a source that the hosted site or a cloud job reads | it must answer from GitHub's servers too (how to try it: `/new-tab`, step 1) |
   | a fact that another page shows too | take it from its one source ("What is kept on this PC" in `docs/ARCHITECTURE.md`), never count it a second time |
   | touched, held, broken, stalled | `grep -n -e '"words"' -e '"fn"' gexpro/level_rules.py`: every rule and the one function that decides it; who calls it stands below. A new rule goes in there |
   | what makes the levels, the expected move or the futures prices, or counts a visit (`RULE_FILES` in `tools/verify_tradier.py`, `rules()` in `gexpro/heavy_trial.py`) | a recount. If the same chain or the same saved minutes then give other ones, the running trial ends (`studies/heavy_lines/v1.json`): the owner's yes first |
   | a graded or registered number | a new version beside the old one, never a rewrite |
   | the TradingView script in `pine/` | compiled in the Pine Editor before it is done; say that the owner has to copy it again |
3. **Place.** `git -C "$M" fetch -q origin main && git -C "$M" worktree add -q -b <branch> .claude/worktrees/<branch> origin/main`, and work only in there: the running app is served from `$M`.
4. **Edit.** Line endings are mixed, CRLF and LF: exact edits, each file's own endings kept (**(PC)** `bp.py`, in a `python - <<'EOF'`: `python -c "..."` loses every `${...}`), never a whole file rewritten. A bug leaves a test that fails without the fix, a number a unit test (which kind: `tests/README.md`; one that needs numpy skips without it, GitHub has none), a formula also a recount: a `tools/verify_*.py` step in `tools/check.py`, or the `verifier` subagent.
   On a page: colours and spacing come from the tokens (`docs/style.md`), a new card gets its height in `DEFAULT_H` (`dashboard/js/core.js`) for wide and narrow windows, what is filled in later reserves its space, a new action gets a row in `COMMANDS` (`dashboard/js/shell.js`).
5. **Prove**, with no more than the change needs:
   | Changed | Check |
   |---|---|
   | code or a page | `python tools/run_tests.py --for`: the tests that cover what differs from main; in the background, a page takes 2 to 3 minutes. `python -m pyflakes <files>` for Python. GitHub runs the whole suite on the pull request, the gate before a merge: don't also run it here |
   | a page | also one look at it: **(PC)** `preview.sh` and `pic.py`, with the running app's answers; else, or when Python changed too, `python tools/demo.py`, a made-up day; never a second copy of the app. NQ and ES, dark and light, 1920, 1366 and 900 px only when layout or colours change |
   | a number, formula, source, capture, grading or shared engine code | also, and only then: `python tools/check.py --only=<part>` (`--help` lists them), `/code-review`, the `verifier` subagent, the whole suite here |
   | only words, documents, notes | nothing here: GitHub's tests do |
6. **Write down.** What a user notices: a line in `CHANGELOG.md` under today, with its `(#<pr>)`: one more than `gh pr list --state all -L 1 --json number` shows. A new file, address or tool gets its row in `docs/MAP.md` (a tool also in `tools/README.md`), a document in `docs/README.md`, a component or store in `docs/ARCHITECTURE.md`; the tests `map`, `docs` and `data_map` name what is missing. Then the document that describes what changed.
7. **Ship.** What is ready together goes in one pull request: a merge takes 10 minutes. Before a branch's first push, in its own step, read what it makes public: **(PC)** `python "$T/leaks.py" <branch> <file with the pull request's text>`, else `git log -p origin/main..`: no login, no name, no private reading. Then `git push -q -u origin <branch>`, `gh pr create` with what was and was not verified. Merge only your own, once its `tests` check passed: in the background **(PC)** `bash "$T/ship.sh" <pr> <branch>`, which waits for it; else `python tools/merge_deploy.py <pr>`. Both merge, wait for main's tests, deploy and name the built commit. Nothing that touches the capture, the hosted build or the cloud jobs in the hours of step 8. `CHANGELOG.md` conflicts whenever two pull requests are open: rebase, keep both entries.
8. **Live**, on trading days never from 8:30 AM to 3:15 PM CT: what has to wait goes in the state file (step 9). `git -C "$M" fetch -q origin main && git -C "$M" merge -q --ff-only origin/main`, not `git pull`: page files are live with that. Python only after a restart: **(PC)** `restart.ps1`, then `after_restart.py`; else close the app and open `START.bat`. Look at it in the running app; after a changed number also `python tools/verify_agree.py`.
9. **Leave it clean.** Preview stopped; `git -C "$M" worktree remove .claude/worktrees/<branch>` and `git -C "$M" branch -d <branch>`; **(PC)** the state file in `notes/prompts/` overwritten: one page, never added to.
