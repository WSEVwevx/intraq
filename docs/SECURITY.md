# Security

INTRAQ runs on one PC, for one person. This page says what is protected, what guards it, and what to do when a login gets out.

## What is protected
- **The logins** for Tradier, LSE and moomoo, and the two secrets of the cloud jobs. Nobody but the owner reads one, and none stands in a log, an
  answer of the app, an address, a file of the project or in git.
- **Data that may not be passed on:** option chains, trades and order books from those three, the funds' daily lists, and every number counted from them.
  It stays on the PC; Tradier's also goes to the private repository. The hosted site is built from public sources only.
- **The app itself:** its numbers, its code and its record are changed by nobody else, and a web page cannot stop it or slow it in the session.

## What guards it
| Guard | Where | Held by `tests/` |
|---|---|---|
| The server listens on this PC only, and answers only requests that name this PC | `gexpro/server.py` | `test_local_only.py` |
| Its answers are for INTRAQ's own pages: a page of another site gets none, and a link there opens the app, nothing else | `gexpro/server.py` | `test_local_only.py`, `test_day_replay.py` |
| INTRAQ's pages open in frames of INTRAQ only | `gexpro/server.py` | `test_local_only.py`, `test_dev.py` |
| What changes something is a POST with the page's own header | `gexpro/server.py` | `test_mathcheck.py`, `test_dev.py` |
| `/dev` shows an earlier version when its commit belongs to this copy, and that page loads nothing from another host | `gexpro/versions.py` | `test_versions.py` |
| INTRAQ's own window runs without browser add-ons and without the browser's sync | `gexpro/window.py` | `test_window.py` |
| A login goes to its own host, not along with a redirect, and `[key]` stands in its place in every error and log line | `gexsys/providers/base.py` | `test_outside_requests.py` |
| A redirect is followed by https only, and never to this PC or a private network | `gexsys/providers/base.py` | `test_outside_requests.py` |
| Every outside answer has an end, in time and in size, and a refusal is told by its number | `gexsys/providers/base.py` | `test_outside_requests.py` |
| A broken or odd answer is a source that failed: the next one is asked, or the last good copy stays | `gexsys/providers/tradier.py`, `feeds/` | `test_odd_answers.py`, `test_feeds_truthsocial.py`, `test_feeds_forexfactory.py` |
| A price that cannot be true is not graded | `trackrecord/` | `test_trackrecord.py`, `test_reactions.py`, `test_occ_public.py` |
| A copy from the hosted site or from the public record is kept under a known name only, and when INTRAQ can read it | `trackrecord/component.py`, `briefings/component.py`, `gexpro/occ_seed.py` | `test_trackrecord.py`, `test_briefings.py`, `test_occ_public.py` |
| Words from outside are text on a page, and stand between « and » in what `/dev` copies for Claude | `dashboard/dev/ask.js` | `test_dev.py`, `test_library_live.py` |
| moomoo's sign-in counts only when it was started here and allows reading quotes, nothing more | `gexsys/providers/moomoo.py` | `test_order_book.py` |
| Python packages are installed by version and hash | `requirements.txt` | `test_packages.py` |
| Only the owner's own pull request is merged, and exactly the commit that was tested | `tools/merge_deploy.py` | `test_merge_deploy.py` |
| The hosted site is built from public data only | `gexpro/__main__.py`, `build-site` | `test_hosted_private.py` |
| No tracked file holds the shape of a key, a token or a password | every file git holds | `test_tracked_files.py` |

## How a login is handled
Each stands in one file in the user's folder, outside the project: `.tradier_key`, `.lse_key`, `.moomoo_login`. The app reads it when it needs it and sends it
in a header, a form or the first message of a live line, never in an address. It writes it down nowhere else. A chat, a command line, a log, an issue and a
commit are no place for it. GitHub keeps the secrets of the cloud jobs; only the owner changes them.

## When a login gets out
1. **Make it useless first.** Tradier: sign in at web.tradier.com, open the page for API access, make a new token: the old one ends. LSE: a new key on the
   account's page. moomoo: Settings, Level 2, Disconnect, then sign out on moomoo's own page and connect again. GitHub: Settings, Developer settings, delete it.
2. **Put the new one in its place:** the file in the user's folder, and for Tradier also the secret `TRADIER_KEY` of the private repository, both at once.
3. **Look at the account** for orders or sign-ins that are not yours.
4. **Then clean up** where it stood. Taking it out of a file or a page does not help before step 1: somebody may have copied it.

## Found a hole?
Open an issue that says only "security", without details. The owner answers there and says where to send them.
