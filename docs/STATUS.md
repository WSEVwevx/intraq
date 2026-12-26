# Status: what works, what is proven, what is not

As of 26 Dec 2026. Version 1.0.0 came out on 2 Dec; everything since is listed in [CHANGELOG.md](../CHANGELOG.md) under
Unreleased. Older tables, with the six claims version 1.0 was measured by: [history](history/status-until-2026-12-23.md).

## Working

| Part | State | Proof |
|---|---|---|
| **Levels** from Tradier's full chain, on this PC | ran in each of the 9 sessions from 14 to 24 Dec | the newest calculation is recounted every 5 minutes by separate code; on 24 Dec after the close, all 19 recounts matched |
| **The backup**, from free open interest | runs beside it all day, and takes over when Tradier fails | recounted after every close; its own record is graded on GitHub |
| **Sessions with this PC off** | the private repository captures the chain at 9:20 AM ET, through the session and after the close | 24 Dec's 9:20 AM capture was used for that morning's plan |
| **Why a level moved** | each move split into open interest, price, vol and time, the ETF's ratio, contracts in or out | recounted from saved calculations |
| **80% bands** around each level | shown | recounted (`tools/verify_bands.py`). Whether 80% is right is not graded yet: the study waits for its sessions |
| **The Alpha Ledger** | for each market 33 sessions graded live since 21 Oct 2026, and 11 rebuilt from data saved before the open, counted apart | plans, grades, walls and past pastes recounted (`tools/verify_alpha.py`, `tools/verify_track.py`), and since 26 Dec the Edge tests' tables too (`tools/verify_edge.py`): levels against random ones, alone and together, by kind of day, by half-hour, Tradier against the estimate |
| **Bias, Quant, Heatmap, Live table, News, Briefings, Screener** | shown, each with its time | recounted where it is math; every page opened in a real browser by the tests |
| **The hosted copy** | rebuilt about every 3 minutes in cash hours, watched every 15 minutes | `tools/check.py` step site |
| **The TradingView script** of 24 Dec | no error in TradingView's Pine Editor | see below: not tried on a chart by a test |

## Not proven

- **An edge.** No study so far shows that the levels, the regime or the bias beat chance. In the public record, both
  markets together, a wall that was touched held 18 times in 48 (38%); plain prices as far from the last close held 48% of
  the time in the index's own history. The close stayed inside the expected move 46 times in 66 (70%, a fair one: 68%).
  Anyone can check it: Alpha Ledger on the [hosted copy](https://wsevwevx.github.io/intraq/). Five more studies count from
  28 Dec 2026; the first answers can come in late February 2027.
- **The dealers' side.** Nobody publishes it. The levels assume it, and the regime names a side only when five guesses
  agree.
- **The script on a live chart.** It was looked at by hand in November; no test can run it there.

## Not seen live yet

The work of 24 to 26 Dec (one expected move held through the session, the futures ratio frozen with the plan in the
Alpha Ledger, the faster start, the second process for long calculations) has passed its tests and recounts on saved
sessions. Its first live session is Monday 28 Dec 2026.
