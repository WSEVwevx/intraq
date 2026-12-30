# Changelog until 20 Dec 2026

What stood at the end of [CHANGELOG.md](../../CHANGELOG.md) until 30 Dec 2026, unchanged: versions 1.0.0rc1 to 1.0.0 and the days after them,
newest first.

### 20 Dec 2026

#### Added
- Library: a course path under the title, one step per chapter with its count read ("Volatility 2/4"; a step opens
  that chapter's next lesson), a Continue button that opens the first lesson not read yet, and the quick checks
  answered right kept in this browser beside the lessons read ("12 of 26 read · 9 of 26 quick checks right"). (#312)
- Screener, "Earnings ahead": the card says where its dates come from and when they were read. On this PC they are
  the hosted site's copy ("hosted copy, 9:45 AM ET"), because this computer never asks Nasdaq.com; the public site
  says "dates read" with its own time. (#311)
- Data health, "Check the math": the level bands are recounted too, thirteen recounts in all. Independent code
  draws the newest band row of each market again from the same saved answers and must match it. (#310)
- News: the next hedging dates above the calendar (monthly expiry, quad witching with the index rebalances, VIX
  expiry, the futures roll, the quarter-end JPMorgan collar reset), from exchange rules and the holiday calendar; point
  at one for its rule. (#307)
- Levels: why each level moved. Under every change in "What changed today" (and on the Cockpit, when you point at a
  change) a muted line splits it against the pass before into open interest, price, the ETF conversion, contracts
  in or out, and IV and time, largest first: "28,000 call gamma $0M → $2B: ETF conversion +$2B ...". The parts add up to the whole
  change; the order is fixed and stated in the help. (#306)
- Levels: each level's own record beside it in "Levels near price": "held 1 of 2" is how many of that level's first
  touches after 9:30 AM ET held, from the same study as Backtesting's Levels vs random (this PC: the Tradier record;
  the public site: the main track record, with the last session it includes). The share shows from 15 touches;
  below that, the counts only. (#305)
- Data health, "Check the math": two more independent recounts, twelve in all. The Daily Bias (live, and every
  snapshot of the last three days) and the four Cockpit gauges are each recomputed by their own code and must match
  what the page shows. (#304)

#### Changed
- Levels: the 80% bands are now version 2. The open-interest draws pair one OCC file per pair of consecutive
  sessions; weekend copies no longer count as days. QQQ and SPY options are drawn from their own quotes, which
  are most of NQ's nearest-expiry exposure. The ETF ratio range comes from the session's saved snapshots, so a
  restart no longer resets it. The band tooltip says how much of the exposure kept its IV. Older band rows stay
  as they are, and the band-width study starts again on version 2 rows (definition v2). (#310)

#### Fixed
- Roll weeks: the levels stand in prices of the contract NQ1! and ES1! show, measured on that contract's own prices. From 14 Dec to the open of 18 Dec
  they had stood about 279 NQ and 63 ES points too low on the site. (#309)

### 19 Dec 2026

#### Added
- Quant: a "Levels through the day" card. From the half-hour levels this PC saved, how often each level (zero
  gamma, the walls, the largest gamma strike) stayed within 25 NQ or 5 ES points from one half-hour to the next,
  and its median move. Beside it, at each half-hour from 9:45 AM, the model's chance that a level is reached by the
  close, against how often it was. With sample sizes; every row before 19 Dec is rebuilt from saved snapshots.
  On this PC only. The Quant definition is now v8. (#302)
- Backtesting: "Start at" half-hours on the Levels vs random card (Tradier record). The same test from 10:00 AM to
  3:00 PM ET, with that half-hour's levels and the price just before it; a level already traded that day is set
  aside. Every count has a sample size. On this PC only. (#303)
- Screener: earnings dates from two sources. Robinhood says whether the company has confirmed the date; Nasdaq.com's
  calendar is the other. A date not yet confirmed reads "est.", and when the two disagree the other date is shown
  beside it. Data health has a row for the second source. The hosted earnings were stuck since 17 Dec because
  Nasdaq.com did not answer GitHub when asked with a browser's User-Agent; it is now asked with INTRAQ's own. (#300)
- Levels: a "Recounted 10:30 AM ET: match" chip beside the as-of time when the levels come from Tradier. Every
  5 minutes in the cash session, independent code recounts the newest pass from the same raw responses; a
  difference shows "mismatch, see Data health", where a new row has the lines. On this PC only. (#298)
- Sandbox: a page where you build your own screen from the cards of the other pages. Pick any card for NQ, ES or
  both, drag tiles to swap them, drag a corner to size them (or use the keyboard), and keep up to 20 named layouts
  in this browser. Three templates are always there: NQ, ES and NQ + ES side by side. Each tile is the real card
  with its live data, help, Explain and links; tiles share one request per address, so a full screen costs no
  more than one page. Layouts export and import as text. (#297)
- Data health, "Check the math": every recount runs by itself after each cash close. (#294)

#### Changed
- Bias: charm flow is listed as context only from the 21 Dec 2026 session and no longer moves the score. It pointed
  up on 17 of 17 NQ and 16 of 17 ES sessions, so it acted as a standing Bullish tilt. The record line under the call
  now shows its 95% range and reads "No proven edge yet" until a study shows one: study bias v1 replayed every
  session from 25 Nov to 18 Dec from its 9:30 AM ET snapshot and found no factor that calls the direction better
  than chance (17 sessions a market, too few to prove anything but a large edge). (#301)

#### Fixed
- Cockpit: the replay slider stays under the pointer, and with the market closed it ends at the last bar. (#295, #296)

### 18 Dec 2026

#### Added
- With this PC off, the private repository also writes the ledger's rows and grades the session. (#288)
- Bias shows the regime by half-hour, from the levels ledger. Separate code recounts every row of the ledger and every column of the heatmap. (#287,
  #289)

#### Changed
- The product is now called INTRAQ (it was GEX PRO): the window, the website, the indicator, the Library, the
  docs and the messages. Old records keep the old name; the internal package and folder names are unchanged. (#291)
- The GitHub repositories are renamed `intraq` and `intraq-data` (were `gex-pro` and `gex-pro-data`). The public site moved
  to https://wsevwevx.github.io/intraq/; the old address no longer answers. (#293)
- Explain: one line, what it is not, one paragraph, and the rest behind More. (#282)
- Captures with this PC off read both markets at once. (#283)
- An implied vol is taken only from a quote with both sides. (#285)

#### Fixed
- Briefings read the record that is still growing, not the one that stopped on 20 Nov. A morning slept through is rebuilt from what was saved before
  the open. (#284)
- The nightly download of trades stopped at contracts that had expired; they are now counted as gone. (#281)
- Cockpit: the plan's outer zones start where the Levels page's do. (#286)

### 15 Dec 2026

#### Added
- The levels ledger on GitHub too, for the free estimate: each finished day is added once. (#276)

#### Changed
- One table says how old each number may be in each part of the day; past that, the page says it is behind. (#279)
- Live table: put/call counts every strike of the chosen expirations. (#278)

#### Fixed
- Heatmap and Cockpit: each column's levels stand at the futures ratio of their own time, never a later one. (#280)

### 14 Dec 2026

#### Added
- The levels ledger: one row for every half-hour of every day, kept for good. (#275)

#### Fixed
- Cockpit's replay: nothing after the slider's time is drawn or used, and every level is the one saved by then. (#277)
- Tradier: a dropped call is asked again instead of losing the calculation. (#269)
- Prices carry their own time, and every dash says its reason. (#271, #273)

### 13 Dec 2026

#### Changed
- Level history shows every session, each from the fullest record that has it. (#258)
- Shorter, plainer texts on Data health, Quant and the Track record. (#259, #260, #261, #262, #263)

#### Fixed
- The paste and the site put every level on the same tick; some were a quarter point apart. (#268)
- Cockpit's chart: one label per level, not a pile of tags. (#264)

### 12 Dec 2026

#### Added
- Quant, this PC only: implied against realized moves, the distribution, the odds of reaching each level, an edge lab, risk, regime and options.
  (#237, #238, #239, #240, #241, #242, #243)
- The levels from Tradier have a graded record of their own, compared with the free estimate's, and the Edge tests read it. (#250, #251)
- A test of the assumption under every level: who bought and who sold, from the morning's real trades. (#252, #254, #256)

#### Changed
- What was captured while this PC was off carries GitHub's own upload time, so a morning caught that way counts as frozen before the open. (#249,
  #253, #255)
- Settings: the chart's colours can be chosen. (#235)

#### Fixed
- Data health names its gaps, and levels that went stale in the session say so. (#236)

### 11 Dec 2026

#### Added
- Charm clock: today's options priced again at later times of the session, with nothing changing but time. (#230, #231)
- An 80% band around each level: how far it moves when open interest, implied vol and the ETF ratio move the way they have before. (#233)

#### Changed
- Cockpit: the replay slider can be dragged. (#232, #234)

### 9 Dec 2026

#### Added
- Cockpit, now the start page: the session on one screen, with the regime, the ladder of levels, the chart, what changed, gauges and a slider that
  replays the day. (#224, #225, #229)
- Settings: four looks (Holo terminal, Gamma field, σ-space, Classic), dark or light. A look changes how things are drawn, never a number. (#226,
  #227)

### 8 Dec 2026

#### Added
- The hosted copy shows the VIX against the S&P 500 over five years. (#222, #223)
- Heatmap: VWAP, with a switch. Hours in which this PC slept are filled with the hosted estimate and marked. (#206, #220, #221)

#### Changed
- NQ's levels move with the futures overnight: the close's options, priced at the futures' price. When they are held at the close instead, the page
  says why. (#208, #210)
- A contract whose own quote is unusable takes the implied vol of the other option at the same strike before the vendor's figure. (#216)

#### Fixed
- A chain that was answered after its expiry is never priced. (#201)
- Old futures prices kept from before a restart no longer hold NQ's levels at the close. (#212)

### 7 Dec 2026

#### Added
- With this PC off, the private repository reads Tradier in its place, every 15 minutes of the session, and this PC collects what it missed. (#200)
- `tools/verify_tradier.py`: the levels from Tradier's chain, recounted by separate code. (#190, #199)

#### Changed
- Each expiry is priced on its own forward price and discount rate, taken from the options themselves (put-call parity), and the ETF options are moved
  onto the same base. Tradier's chain only: the free sources have no quotes for it. (#168, #170, #192)
- Times are 12-hour everywhere a trader reads them. (#195)
- The documents are in `docs/`, with a map of every file. (#196)

#### Fixed
- Indicator: old levels never alert as current, a new paste that moves a level past the price is not a cross, and hiding a line no longer switches its
  alert off. (#191)
- Outside cash hours: NQ uses the Nasdaq-100's last close with its own time, and each implied vol is solved at the time of its quote. (#179, #180,
  #182, #186, #194)
- ES: the 0DTE levels stand in futures prices like the others. (#181)

### 6 Dec 2026

#### Added
- Levels from Tradier's full option chain, on this PC: every strike with its quotes, open interest and implied vol. When Tradier does not answer, the
  free estimate takes over and says so. Every answer is kept byte for byte. (#166)
- Each night the day's Tradier answers go to the owner's private repository and are checked there, and every option trade of the day is saved. (#167,
  #172)

#### Changed
- Expiries up to a week away are read every minute in the session, later ones every five. (#174)
- INTRAQ stays up, and this PC awake, through the night before a session. (#173, #175, #176)

### 5 Dec 2026

#### Changed
- Track record: the OCC estimate's own record is now graded on GitHub and shown on the public site too. It starts on 25 Nov 2026, from the archive's
  pre-open snapshots (labelled rebuilt, counted apart from plans frozen live), keeps each session's 09:30 paste and flags early closes. Your PC keeps a copy. (#165)

#### Fixed
- Backtesting: a study whose track record has stopped growing says "paused since <date>" (with the reason behind
  its ?) instead of a "~date" it could never reach; the Rule tester's "Have" counts the sessions it can use. (#164)

### 3 Dec 2026

#### Changed
- Indicator panel: "Day vs ±1σ" (how much of today's expected move the day's high and low have used, up and
  down) and, in the Data row, when the next paste comes ("next 12m"), or NEW PASTE READY once it is out. The
  paste carries the next slot from the market calendar (nx; paste format 6). (#162)
- Indicator: a "Next levels" row in the info panel (Compact and Full): the nearest level above and below price and how far. (#161)
- The Data chip says "OCC + LSE" on your own PC (the public site, which has no LSE data, keeps "OCC"). (#159)
- No yellow estimate banner: the tag under the price names the source and now also whether 0DTE is in. (#158)
- Today's plan lists the three levels nearest above and below the price, with their distance. (#158)
- News: a "Next up" card (the next high-impact US release, countdown, forecast and previous, today's priced-in
  move for NQ and ES) and the week's US releases at a glance. (#158)
- Data health checks the Heatmap's sources seconds after the first levels, not minutes later. (#158)

#### Fixed
- Indicator: alert cooldowns now hold on a live bar (they were reset between ticks, so a touch alert could
  repeat every bar); no "-$NaN" in the hover text when a paste has no net GEX. (#161)
- News: the week strip's release dots were invisible (zero size); they show now. (#160)
- After midnight the first expiry (today's) has no vols in the previous session's smile; the next expiry now stands
  in, so the plan and the paste keep C1-C7, P1-P7 and Ab before the open. (#158)

### 2 Dec 2026

#### Fixed
- The full ladder is back on the OCC + LSE smile chain: C1-C7, P1-P7, Ab1-Ab3, the 0DTE flip and the largest -GEX
  are in the TradingView paste and on the site again (1.0.0 still trimmed them to C1 and P1). The VIX-family fallback
  keeps only the levels that matched a full chain. (#155)
- NQ keeps its smile (and so its full ladder) in the evening: until Yahoo posts the day's VXN close, hours after
  the VIX family's, the NDX smile is moved by the VIX family's change instead of falling back to the one-vol curve.
  Data health says so. (#156)
- After a restart the app replaces the current slot's TradingView paste with its first new calculation, so an update
  never leaves the older paste on the Copy button until the next slot. (#157)

## [1.0.0] - 2026-12-02

### Changed
- The pages are back in a sidebar on the left, grouped (Market, Insight, Resources) with their icons and keys, and
  the ticker strip with both markets is back under the top bar (owner, 2 Dec 2026). (#153)
- The TradingView paste is published again: the OCC estimate (with the live smile on this PC) is pasted every 30
  minutes and at 09:45 ET like any calculation. Cboe is gone for good, so holding estimates back left the
  indicator on 16 Nov levels. The paste marks its provider and that zero gamma is an estimate. (#153)
- Data health: a row that works now is "Working" even when it has history (past days saved with gaps, past
  mornings without a GitHub save, the live stream outside the session); that history moves to the row's details.
  Real errors still show. `tools/check.py` no longer excuses an old paste. (#153)
- The zero gamma help says that today's expiring options count when the live smile is in, and how far they moved
  it on the one day measured. (#152)

## [1.0.0rc2] - 2026-12-02

### Added
- Live implied vol (this PC only): in session each strike's vol comes from today's option trades on LSE's stream,
  0DTE included. The Levels page shows "Vol live HH:MM:SS ET" and whether 0DTE is in; Data health has a stream row.
  (#133)
- Each minute's traded contracts are saved on this PC for 10 days and can be replayed; a restart in session reloads
  them. (#135, #142)
- The app keeps the PC and its screen awake from 05:00 ET to 30 minutes after the close on trading days. (#143)
- A separate track record for the OCC estimate. (#129)
- Tools: `tools/verify_livevol.py` recounts the live path independently; `tools/session_watch.py` records a session.
  (#135, #143)

### Changed
- The app keeps running from 05:00 ET to 30 minutes after the close on trading days, even with no window open; any
  stop is logged. (#140, #146)
- The morning save runs in the cloud chain, which starts its own next run; `morning.yml` is gone. (#131, #137)
- Smile rules v2: LSE's `volume_today` is no longer a filter or a weight. (#132)
- Logs are stamped in UTC. (#141)
- Local Data health keeps every row current without its page open. (#134)

### Fixed
- The Levels vol chip reads "Vol from HH:MM ET (stream quiet)" once the newest trade is 5 minutes older than the
  calculation, instead of still saying "live". (#150)
- A missed track-record day says why: the app started after the open, was not running that day, or ran without a
  usable calculation. On the main record, a day with only estimates saved says that it grades full quoted chains
  only. (#150)
- The daily expected range names its vol source and expiry behind its "?". (#150)
- `GEX_OFF_HOSTS` now keeps the app off a host for every fetch, not only the few that checked it. (#150)
- A crash inside the market worker, the live stream, keep-awake or the idle check no longer ends that thread for
  good; it is logged and retried. (#150)
- The studies and archive state files are written whole, so two requests at once cannot leave half a file. (#150)
- `tools/check.py` asks the market calendar whether futures trade (holidays included). (#150)
- On an early close (13:00) a missed NY AM briefing is no longer written after the close; the window ends at the
  session's close from the market calendar, not 16:00. (#149)
- The Live table's expiry strip keeps a week's expiry that moved to Thursday because Friday is a holiday, and marks
  the monthly that moved with it (Juneteenth, 19 Jun 2026). (#149)
- QQQ / SPY strikes now group with the nearest listed NDX / SPX strike, as documented, even one with no open
  interest. Before, only strikes with open interest counted, so a near-tie "largest +GEX" could land on another
  strike than the independent recount. (#147)
- `tools/check.py` no longer fails the site while the TradingView paste is on hold because the levels are an
  estimate. (#147)
- "ES options chain failing" from two writers sharing one temporary file. (#136, #138)
- NQ losing its smile after the close while Yahoo had not posted VXN's close. (#139)
- An old TradingView paste is labelled with its date; tabs fit a 900 px window. (#127)
- Accessibility: dialogs keep the focus; the heatmap names itself. (#122)
- A first-run crash on a clean install; the desktop shortcut finds the Desktop. (#123, #125)

### Removed
- The v2 preview. (#120)

## [1.0.0rc1] - 2026-11-29

The release candidate. 1.0.0 ships after three live sessions on this version with no open defect above "polish"
(docs/decisions/005-gex-pro-1.0.md).

### Added
- A desktop app window: `pythonw -m gexpro.window` opens GEX PRO in its own window, reuses a running copy, and stops
  the service 3 minutes after the last window closes, never mid-write. `python tools/make_shortcut.py` makes the
  desktop shortcut. START.bat still works as before. (#116)
- The morning catch-up: a morning this PC slept through is rebuilt from GitHub's save made before the open, labelled
  "rebuilt", and graded apart from live mornings. (#115)
- Math check on Data health (this PC only): one button re-derives today's levels and the smile path with code that
  shares nothing with the engine, and says "all match" or names each difference. (#117)
- About on Data health: the version and its commit, whether GitHub has a newer one, where the data lives on this PC
  (with a button to open the folder), and "Not investment advice. Levels are estimates."
- `python -m gexpro backup` and `restore`: the snapshots, both track records and the studies in one dated zip.
  A restore never overwrites a file. The local log rotates at 10 MB x 5.
- One source badge under the key price: "Estimate · OCC OI (end of day) + VIX-family vols", or "+ LSE smile (Nov 27)",
  and "Rebuilt 2:02 PM ET" on a rebuilt morning. (#118)
- On this PC only: each strike's implied vol from the previous session's smile (LSE), with its own track record.
  Study occ_lse_accuracy v3 found it closer to Cboe's closing IVs than the VIX curve (n = 13). (#99, #105, #113)
- The morning save: the OCC estimate's raw inputs are kept on GitHub before every open. (#106)
- Studies with versioned definitions and independent recounts, shown on Backtesting. (#6-#11, #76, #100-#113)
- The command bar (Ctrl+K or /), density modes, the measuring tape and the gamma field on Levels. (#49-#55)
- The history archive: daily snapshots and 1-minute bars, append-only. (#4, #5, #95)

### Changed
- The chain is OCC open interest with Yahoo's VIX-family closes (Cboe removed). Levels from it are labelled an
  estimate, and the TradingView paste stays on hold while they are. (#31, #91, #104)
- The banner names the smile when the smile made the numbers; it used to say "no skew" either way. (#118)
- The window title shows the version and the market: "GEX PRO 1.0 rc1 · NQ".
- The Meridian design: OKLCH colour tokens, 8 font sizes, a 4 px spacing scale, borderless cards, and a phone layout
  with a bottom bar and 44 px touch targets. (#32, #38-#41, #48, #60, #66, #118)
- An earlier session's reading names its day and is never shown as current. (#92, #94, #98)
- The TradingView paste every 30 minutes, plus 09:45 ET. (#23)

### Removed
- Cboe as a source (it refused automated requests from GitHub). (#91)

### Fixed
- A plan could be built from the previous morning's snapshot when this PC was off on the morning itself (the 30-hour
  window reached back a day). No published plan was affected. (#115)
- The status chip said "Data OCCLSE", an internal name. (#118)
- A newline inside a JavaScript string could blank every page; a test now checks that every script parses. (#117)
- The heatmap's blank chart, layout jumps on first load, and dozens of wording and contrast fixes from the site
  sweeps. (#12, #43-#45, #56, #59, #63, #67-#69, #73)

### Known issues
- The level colours (call wall, put wall, zero gamma), used as text, reach 3.8 to 4.4:1 contrast on raised surfaces:
  below WCAG AA's 4.5:1 for small text. They meet it on the page and cards.
- About 260 spacing values are still off the 4 px grid. A test stops the number from growing.
- The smile needs LSE's Greeks for the previous session. Without them the levels fall back to the VIX curve, and Data
  health says why.
- No real per-strike quotes: every level is an estimate from end-of-day open interest (docs/LIMITATIONS.md).
