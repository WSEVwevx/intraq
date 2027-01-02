# Security

INTRAQ runs on one PC, for one person. This page says what is protected, what guards it, and what to do when a login gets out.

## What is protected
- **The logins** for Tradier, LSE and moomoo, GitHub's sign-in on this PC, and the two secrets of the cloud jobs. Nobody but the owner may read one, and none
  belongs in a log, an answer of the app, an address, a file of the project or in git.
- **Data that may not be passed on:** option chains, trades and order books from those three, the funds' daily lists, and what is counted from them. Its
  place is this PC; Tradier's also goes to the private repository. The hosted site is built from public sources only.
- **The app itself:** its numbers, its code, its record, and that it runs all session.

## What guards it
| Guard | Where | Held by `tests/` |
|---|---|---|
| The server listens on this PC only, and refuses a request that names another computer | `gexpro/server.py` | `test_local_only.py` |
| Its answers are for INTRAQ's own pages: a page of another site gets none, and a link there leads to the app or to moomoo's way back from its sign-in, nowhere else | `gexpro/server.py` | `test_local_only.py`, `test_day_replay.py` |
| INTRAQ's pages open in frames of INTRAQ only, and no page of another site keeps hold of its window | `gexpro/server.py` | `test_local_only.py`, `test_dev.py` |
| What changes something is a POST with the page's own header; moomoo's way back from its sign-in counts by the number INTRAQ gave it | `gexpro/server.py`, `gexsys/providers/moomoo.py` | `test_mathcheck.py`, `test_dev.py`, `test_order_book.py` |
| `/dev` shows an earlier version when its commit belongs to this copy, and that page's code comes from this PC only | `gexpro/versions.py` | `test_versions.py` |
| INTRAQ's own window runs without browser add-ons and without the browser's sync | `gexpro/window.py` | `test_window.py` |
| A login goes to its own host, not along with a redirect, and `[key]` stands in its place in every error and log line | `gexsys/providers/base.py`, `gexpro/server.py` | `test_outside_requests.py`, `test_local_only.py` |
| A redirect is followed by https only, and only to a name on the internet | `gexsys/providers/base.py` | `test_outside_requests.py` |
| Every answer to a web request has an end, in time and in size, and a refusal is told by its number; so has every message of a live line | `gexsys/providers/base.py`, `gexsys/providers/lse_stream.py` | `test_outside_requests.py`, `test_lse_stream.py` |
| A broken or odd answer is a source that failed: the next one is asked, or the last good copy stays | `gexsys/providers/tradier.py`, `feeds/` | `test_odd_answers.py`, `test_feeds_truthsocial.py`, `test_feeds_forexfactory.py` |
| A price that cannot be true is not graded | `trackrecord/` | `test_trackrecord.py`, `test_reactions.py`, `test_occ_public.py` |
| A session, its minutes, a briefing and a day of OCC's record copied from the hosted site or the public record are kept under a known name only, and when INTRAQ can read them | `trackrecord/`, `briefings/component.py`, `gexpro/occ_seed.py` | `test_trackrecord.py`, `test_briefings.py`, `test_occ_public.py` |
| Words from outside are text on a page, and stand between « and » in what `/dev` copies for Claude | `dashboard/dev/ask.js` | `test_dev.py`, `test_library_live.py` |
| moomoo's sign-in counts only when it was started here and allows reading quotes, nothing more | `gexsys/providers/moomoo.py` | `test_order_book.py` |
| The packages in `requirements.txt` are installed by version and hash | `requirements.txt` | `test_packages.py` |
| Only the owner's own pull request is merged, and exactly the commit that was tested | `tools/merge_deploy.py` | `test_merge_deploy.py` |
| The hosted site is built from public data only | `gexpro/__main__.py`, `build-site` | `test_hosted_private.py` |
| No tracked file holds the shape of a key, a token or a password | every file git holds | `test_tracked_files.py` |

## How a login is handled
Those for Tradier, LSE and moomoo each stand in one file of their own in the user's folder, outside the project ([DATA_PROVIDERS.md](DATA_PROVIDERS.md)). The
app reads them there and sends them in a header, a form or the first message of a live line, never in an address. It writes them down nowhere else. A chat, a
command line, a log, an issue and a commit are no place for them. GitHub keeps the secrets of the cloud jobs; only the owner changes them.

## When a login gets out
1. **Make it useless first.**
   - Tradier: sign in at web.tradier.com, open the page for API access and make the token of the real account anew, not the one of the sandbox. By Tradier's
     documents that ends the old one, and nothing else does: a personal token has no last day.
   - LSE: make a new key on the account's page and delete the old one. If the page cannot do that, write to LSE.
   - moomoo: Disconnect (Settings, Level 2) deletes only the copy on this PC. End the login at moomoo too: by its documents that is done in its console,
     and it runs out about two weeks after the sign-in. If you do not find the place, ask moomoo's support. Then connect again.
   - GitHub, the token that starts the captures: Settings, Developer settings, Personal access tokens, Fine-grained tokens, delete it.
   - GitHub's sign-in on this PC: Settings, Applications, Authorized OAuth Apps, GitHub CLI and Git Credential Manager, Revoke. Then sign in again.
2. **Put the new one in its place:** the file in the user's folder, and for Tradier also the secret `TRADIER_KEY` of the private repository, both at once. No
   Windows variable may be named `TRADIER_KEY` or `LSE_KEY`: it would be read before the file. A new token that starts the captures goes into the secret
   `CAPTURE_DISPATCH_TOKEN` of this repository. After the close, restart the PC and open INTRAQ (on some evenings it runs on without its window). Then look
   at Data health, and again ten minutes after the next open: the rows "Tradier options chain", "Live option vol (LSE stream)" and "Level 2 order book" must be
   there, and no row may say "Last try failed" or "Not working". In the evening these three may still say "Not checked yet".
3. **Look at the account** for orders or sign-ins that are not yours.
4. **Then clean up** where it stood. Taking it out of a file or a page does not help before step 1: somebody may have copied it.

## Found a hole?
[Open an issue](https://github.com/WSEVwevx/intraq/issues/new) that says only "security", without details. The owner then opens a private draft on GitHub
(a security advisory) and adds you to it: the details go there, never into the issue.
