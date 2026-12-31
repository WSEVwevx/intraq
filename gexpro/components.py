"""The component contract, and the list of components INTRAQ runs.

A component is any object with:
  name                         short id, e.g. "gex"
  routes() -> {path: handler}  website endpoints it owns; handler(query) -> (status, body), where query
                               is urllib's parse_qs dict and body is a dict/list (sent as JSON) or a str
                               (sent as text). Two components may never claim the same path.
  start() / stop()             begin / end any background work (called by `serve`)
  build_static(data, state)    write its files for the hosted site into `data`; `state` is a folder
                               kept between hosted builds. Returns a dict of status rows (may be empty).

To add a feature: make a new package (independent of the others), give it a component with these
four parts, add it to `default_components` below, and give the website a page that reads its
endpoints (or data/*.json files on the hosted site).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol

from briefings.component import BriefingsComponent
from feeds.component import FeedsComponent
from gexsys import atomic, basis, kept, marketcal, publish
from gexsys.component import GexComponent
from gexsys.helper import once
from gexsys.providers import lse, lse_stream
from trackrecord import files as record_files
from trackrecord.component import TrackRecordComponent
from trackrecord.joined import AlphaLedger
from trackrecord.occ_series import OccMirror, OccPublicRecord
from trackrecord.smile_series import SmileTrackRecord
from trackrecord.tradier_series import HOLD, OCC_GRADE_URL, TradierTrackRecord, rebuilt as tradier_rebuilt

from .about import AboutComponent, data_dir
from .archive import ArchiveComponent
from .auction import Auction
from .catchup import CatchUpComponent
from . import occ_seed
from .context import estimates_only, pre_open, snapshot, snapshot_before_open, week_data
from .dev import DevComponent
from .health import HealthComponent
from .quant import QuantComponent
from .server import DASHBOARD
from .mathcheck import MathCheckComponent
from .passcheck import PassCheck
from .studies import StudiesComponent
from .cloud_capture import CloudCapture, when_et
from .far_chain import FarChain
from .level_bubbles import LevelBubbles
from .level_watch import WITH_FEED_S, LevelWatch
from .live_price import LivePrice
from .order_book import OrderBook
from .order_flow import OrderFlow
from .trade_stream import TradeStream
from .page_errors import PageErrors
from .flow_study import FlowStudy
from .ghosts import Ghosts
from .holders import Holders
from . import ledger as ledger_code
from .ledger import Ledger
from .level_days import LevelDays
from .record_backup import RecordBackup
from .tradier_archive import TradierArchive, root as tradier_root
from .tradier_tape import TradierTape, refused
from .vixspx import VixSpxComponent
from .zero_causes import ZeroCauses


class Component(Protocol):
    name: str

    def routes(self) -> dict: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def build_static(self, data, state) -> dict: ...


def default_components(gex_configs) -> list:
    """Order matters for the hosted build: the track record and the briefings read what gex just built, the
    briefings read the lead record (the brief's history and grades, brief_record: on the hosted site the OCC estimate's,
    from the folder its build points it at, so they come after it), and the Data health check runs last so it sees
    every source as this build left it."""
    gex = GexComponent(gex_configs)
    feeds = FeedsComponent(sessions=lambda d: marketcal.sessions_ahead(d, 3)[1:],      # the trading days from d on
                           contract=lambda m: basis.yahoo_contract(m, datetime.now(timezone.utc)) if m in basis.FUTURES else None)
    close = lambda d: datetime.combine(d, marketcal.rth_close(d), marketcal.NY)       # early closes included
    briefings = BriefingsComponent(context=lambda: snapshot(gex, feeds, dte=tape.zero_dte if tradier_series_on() else None),
                                   is_trading_day=marketcal.is_trading_day,
                                   session_close=close,
                                   notify=publish.notify_desktop, week_data=lambda end: week_data(feeds, end),
                                   # the lead record's graded sessions: the brief's history and its grades (brief_record)
                                   record=lambda: brief_sessions(brief_record(trad, occ, track)[0], trad),
                                   record_name=lambda: brief_record(trad, occ, track)[1],
                                   # a close the main record corrected still regrades the older briefs graded on it
                                   corrections=lambda: track.sessions(),
                                   reach=lambda *a: track.reach.odds(*a),
                                   # after the open, a late NY AM brief reads only what was saved before it
                                   before_open=lambda d: snapshot_before_open(gex, feeds, d))
    track = TrackRecordComponent(pre_open=lambda d: pre_open(gex, d), is_trading_day=marketcal.is_trading_day,
                                 session_close=close,
                                 proof_url=PROOF_URL,   # the local copy mirrors the hosted record: same proof
                                 missed_why=lambda d, m: estimates_only(gex, d, m),
                                 # it grades full quoted chains from public sources only (owner, STOP 1, 14 Dec 2026)
                                 stopped={"after": "2026-11-20",          # its newest graded session
                                          "why": "Cboe blocked the free chain on 19 Nov 2026 (docs/history/JOURNAL.md)"}).use_reach()
    arc = ArchiveComponent()
    st = StudiesComponent(tradier=tradier_series_on(), call=once)
    smile = [SmileTrackRecord(pre_open=lambda d: pre_open(gex, d, chain="occ+lse"), is_trading_day=marketcal.is_trading_day,
                              session_close=track.session_close)] if smile_series_on() else []
    # the OCC estimate the site shows since 19 Nov: its own record, written on GitHub by the hosted build (the owner,
    # 4 Dec 2026), backfilled from the archive first; this PC keeps a read-only copy from git (trackrecord/occ_series.py)
    occ = [OccPublicRecord(pre_open=lambda d: pre_open(gex, d, chain="occ+vix"), is_trading_day=marketcal.is_trading_day,
                           session_close=track.session_close,
                           seed=lambda have: occ_seed.entries(gex.configs, have))] if occ_public_on() else []
    occ += [OccMirror(copy=occ_seed.copy_branch)] if occ_series_on() else []
    # the catch-up starts before the track record, so a morning it rebuilds is there when the record first looks
    catch = CatchUpComponent(workers=lambda: gex.workers)
    # every Tradier response, uploaded each night to the private repo and checked (local only, when Tradier is on)
    tarc = TradierArchive(base=tradier_root(gex.configs))
    # every trade, from Tradier's timesales, each night; after a start it waits for the first cloud pull (see below)
    tape = TradierTape(base=tradier_root(gex.configs), wait=lambda: not cloud.caught_up())
    # the private repo's Tradier captures while this PC is off, pulled back here; its heartbeat keeps them quiet meanwhile
    cloud = CloudCapture(base=tradier_root(gex.configs), workers=lambda: gex.workers)
    # the Tradier levels' own record (fix 1, 12 Dec 2026): this PC or the 9:20 AM cloud capture, copied to the private repo
    trad = tradier_record(gex, cloud, track) if tradier_series_on() else []
    # the Alpha Ledger (21 Dec 2026): the records above read as one, a plan per session and market, never rewritten
    # (trackrecord/joined.py); hosted, the public ones only. After them, so its build finds what theirs just wrote
    alpha = AlphaLedger([("cboe", track), *([("tradier", trad[0])] if trad else []), *([("occ", occ[-1])] if occ else [])],
                        close, compare=[("smile", s) for s in smile],
                        keep=record_files.keep, code=[Path(marketcal.__file__)])       # its two answers wait for the next start of the app
    # the levels ledger (14 Dec 2026): one row per market, source and paste slot, kept for good; this PC only here
    led = [ledger_component(gex, cloud)] if occ_series_on() else []
    # the hosted build's OCC estimate: its rows in the build's state, finished days added to the public archive branch
    led += [Ledger(None, None, lambda: sorted((w.cfg.market, k, "primary") for k, w in dict(gex.workers).items()),
                   writer="hosted")] if occ_public_on() else []
    # who bought, who sold (fix 2, 12 Dec 2026): the dealer-sign test from the saved quotes and the nightly tape
    flowst = [FlowStudy(tradier_root(gex.configs), tradier_root(gex.configs) / "snapshots", lambda: tape.state)] \
        if tradier_series_on() else []
    # the VIX vs S&P 500 chart: the hosted site only (owner, 8 Dec 2026); the local app never has it (gexpro/vixspx.py)
    vix = [VixSpxComponent()] if os.environ.get("GITHUB_ACTIONS") == "true" else []
    quant = quant_component(gex, st.state, lambda: alpha.rows(today=True))            # the Quant tab: local app only (it reads Tradier data, which stays here)
    # the math check: every independent recount after each cash close (owner, 18 Dec 2026: at least once a week)
    math = MathCheckComponent(base=tradier_root(gex.configs))
    # the Levels chip: the newest Tradier pass of each market recounted by independent code every 5 minutes in the session
    pc = [PassCheck(base=tradier_root(gex.configs))] if tradier_series_on() else []
    # every expiry past the levels' 45 days, saved about hourly in the session; no level reads them (owner, 22 Dec 2026)
    far = [FarChain(tradier_root(gex.configs), {c.source: c.engine.max_dte for c in gex.configs})] if tradier_series_on() else []
    # every option trade near the money with its own bid and ask, live; no level reads them yet (owner, 22 Dec 2026)
    if tradier_series_on():
        # what zero gamma hangs on: the newest calculation counted again with one assumption changed at a time (29 Dec 2026)
        far.append(ZeroCauses(tradier_root(gex.configs), lambda chain=far[0]: chain.state))
        stream = TradeStream(tradier_root(gex.configs))
        far.append(stream)
        # the futures price between two calculations, from the same stream's SPY and QQQ trades (24 Dec 2026)
        far.append(LivePrice(tradier_root(gex.configs), lambda: gex.workers, far[-1].recent_mids, asked=far[-1].asked, lse=lse_stream.shared() if lse.enabled() else None))
        gex.heat.feed, gex.heat.saved = far[-1].minutes, far[-1].saved   # the charts: the minutes the free candles leave out (29 Dec 2026)
        # what price does at the heavy lines and at the levels with a name, by one rule for every page, and that rule's trial (owner, 28 Dec 2026)
        # and which fund says in its own daily list that it sold a line (owner, 29 Dec 2026)
        funds = Holders(tradier_root(gex.configs))
        # and level 2: the orders waiting in QQQ and SPY at that price, once the owner has connected moomoo in Settings (owner, 29 Dec 2026)
        now = lambda m, live=far[-1]: live.payload({"since": [time.time()]})["markets"].get(m, {}).get("price")
        watch, book = LevelWatch(tradier_root(gex.configs), lambda: gex.workers, gex.heat, far[-1], pulled=cloud.pulled, holder=funds.of), OrderBook(now)
        far += [watch, funds, book]
        # the session as an auction: value, the first hour, heavy trading at new lows and highs, from the futures' own trades (owner, 29 Dec 2026)
        trades = lambda: lse.default_cache_dir() / "futures" if lse.enabled() else None
        far.append(Auction(lambda: gex.workers, gex.heat, trades))
        # what traded at each level while price was there, and what became of the orders that waited there (owner, 30 Dec 2026)
        candles = lambda m: (w := dict(gex.workers).get(f"{m}-TRADIER")) and gex.heat.last(w, "1m", WITH_FEED_S)
        far.append(LevelBubbles(watch.answer, candles, trades, login=book.api.connected))
        stream.tap, stream.cut, book.tell = far[-1].trade, far[-1].cut, far[-1].look
        # who bought and who sold, by the option trades the stream saved: each has the bid and ask it met (owner, 31 Dec 2026)
        far.append(OrderFlow(tradier_root(gex.configs)))
    # script errors in the page, recorded in the app's own log folder; the hosted page never sends any
    far += [] if os.environ.get("GITHUB_ACTIONS") else [PageErrors(lambda: data_dir() / "logs")]
    # every result of a level on a day in one row: why Alpha Ledger, Quant and the Edge tests count a wall apart (29 Dec 2026)
    days = [] if os.environ.get("GITHUB_ACTIONS") else [LevelDays(alpha.rows, lambda: alpha.routes()["/api/alpha-pastes"]({}), st.state, st.series)]
    # the developer dashboard (owner, 26 Dec 2026): how this copy runs, and the ideas and new looks to mark
    dev = [] if os.environ.get("GITHUB_ACTIONS") else [DevComponent(lambda: gex.workers, data_dir, DASHBOARD / "dev", call=once)]
    return [gex, feeds, catch, track, arc, st, *smile, *occ, briefings, tarc, tape, cloud, *far, *trad, alpha, Ghosts(alpha.records), *days, *led, *flowst, *vix, quant, math, *pc,
            *dev, AboutComponent(), HealthComponent([gex, feeds, briefings, alpha, arc, st, catch, *occ, tarc, tape, cloud, *far, *trad[:1], *led, *flowst, *vix, quant, math, *pc])]


class LocalLedger(Ledger):
    """The ledger, with what it counted of finished days kept for the app's next start: reading 20 of its files again held up the
    first Data health by 0.7 s (29 Dec 2026). A day is counted again when its file or the code that counts is another. A file that could
    not be opened for a moment gives a day without any levels: such a day is never kept, and counted again at the next look."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._one = threading.Lock()
        self._counted: dict = {}                   # key -> {finished day: [its file's time and size when it was counted, the count]}
        self._code = hashlib.sha1(b"".join(Path(m.__file__).read_bytes() for m in (ledger_code, publish, marketcal))).hexdigest()

    def _files(self, key: str) -> dict:
        return {name[:10]: [at, size] for name, at, size in record_files.listing(self.base / key, ".jsonl")}

    def earlier_gaps(self, key: str, now: datetime, n: int = 5) -> list:
        with self._one:
            return super().earlier_gaps(key, now, n) if kept.FOLDER is None else self._with_kept(key, now, n)

    def _with_kept(self, key: str, now: datetime, n: int) -> list:
        had, f = self.__dict__.setdefault("_gaps", {}), kept.FOLDER / f"ledger-gaps-{key}.json"
        if key not in self._counted:
            try:
                old, files = json.loads(f.read_text(encoding="utf-8")), self._files(key)
                self._counted[key] = {d: [at, int(k)] for d, (at, k) in old["days"].items() if old["code"] == self._code and files.get(d) == at}
            except (OSError, ValueError, KeyError, TypeError, AttributeError):       # none, or damaged: counted again
                self._counted[key] = {}
            had.update({(key, date.fromisoformat(d)): k for d, (_, k) in self._counted[key].items()})
        before, began = set(had), time.time_ns()
        out = super().earlier_gaps(key, now, n)
        new = [x for x in set(had) - before if x[0] == key]
        if new:
            files = self._files(key)
            sure = {str(d): [files[str(d)], had[key, d]] for _, d in new
                    if files.get(str(d), [began])[0] < began and had[key, d] < len(ledger_code.slots(d, self.cfg))}
            for _, d in new:
                if str(d) in files and str(d) not in sure:
                    del had[key, d]
            if not sure:
                return out
            self._counted[key].update(sure)
            try:
                atomic.write_text(f, json.dumps({"code": self._code, "days": self._counted[key]}))
            except OSError:
                pass
        return out


def ledger_component(gex, cloud: CloudCapture) -> Ledger:
    """The levels ledger on this PC (gexpro/ledger.py): every worker's folder, the shown ones marked; Tradier rows wait
    for a cloud pull after their slot (a capture made while the PC was off belongs in them); finished Tradier days
    are copied to the private repo's branch ledger (never OCC + LSE: LSE stays on this PC)."""
    base = tradier_root(gex.configs)

    def keys():
        return sorted({(w.cfg.market, k, "comparison" if getattr(w, "silent", False) else "primary")
                       for k, w in dict(gex.workers).items()})

    def ready(key: str, slot: datetime) -> bool:
        last = cloud.state.get("last_ok")
        # a pull after the slot, and after this start (the first one brings in the captures made while the PC was off)
        return not key.endswith("-TRADIER") or not cloud.started or bool(last) and \
            datetime.fromisoformat(last) >= max(slot, cloud.started_at or slot)

    led = LocalLedger(base / "snapshots", base / "ledger", keys, ready=ready)
    if tradier_series_on():
        led.backup = RecordBackup(base / "ledger", state_path=base / "ledger_backup.json", branch="ledger",
                                  readme=LEDGER_README, select=led.closed, replace=lambda *a: False,
                                  label="Levels ledger", first="The levels ledger's copy")
    return led


LEDGER_README = ("# The levels ledger (private)\n\nWritten by this PC's INTRAQ app (gexpro/ledger.py): one row per market "
                 "and paste slot from the Tradier chain, one file per finished day, written once. Never rewrite a file.\n")


def tradier_record(gex, cloud: CloudCapture, track) -> list:
    """[the Tradier record, its copy in the private repo]. After `cloud` in the start order, so the record's first
    freeze already waits for the cloud pull (CloudCapture.ready)."""
    from trackrecord.occ_series import _public_copy_dir
    from trackrecord.tradier_series import _default_dir
    raw = tradier_root(gex.configs) / "tradier_raw"
    backup = RecordBackup(_default_dir())
    rec = TradierTrackRecord(
        pre_open=lambda d: pre_open(gex, d, chain="tradier"), is_trading_day=marketcal.is_trading_day,
        session_close=track.session_close, occ_dir=_public_copy_dir(), roll_week=marketcal.roll_week,
        readiness=lambda: tradier_readiness(cloud), backup=backup,
        missed_why=lambda d, m: tradier_missed(raw, d, m),
        defer=lambda d: tradier_defer(cloud, d))
    return [rec, backup]


def brief_record(trad: list, occ: list, track):
    """(record, its name) the briefs read: the lead record (owner, STOP 1, 14 Dec 2026), as the Track record page leads:
    this PC's Tradier record where it runs, else the OCC estimate's public record (the hosted site, or this PC's copy),
    else the main record. The main record stopped on 20 Nov 2026, so the briefs' history and their grades stood still
    with it (18 Dec 2026: "4 briefs graded" since 20 Nov, the last session graded shown as Fri Nov 20)."""
    if trad:
        return trad[0], "this PC's Tradier record"
    if occ:
        return occ[0], "the OCC estimate's record"
    return track, "the main record"


def brief_sessions(rec, trad: list) -> list:
    """The lead record's sessions for the briefs, each plan the Tradier record grades apart marked "rebuilt" by that
    record's own rule (tradier_series.rebuilt: labelled, or frozen late without a timely cloud seal)."""
    rows = rec.sessions()
    if trad and rec is trad[0]:
        rows = [dict(s, rebuilt=True) if s.get("plan") and tradier_rebuilt(s) else s for s in rows]
    return rows


def tradier_defer(cloud: CloudCapture, d: date, now: datetime | None = None) -> bool:
    """Whether the Tradier record waits before it freezes session d or calls it missed: until this app's first cloud
    pull since it started (CloudCapture.caught_up: a PC started at noon, or the next day, would else call the morning
    missed a minute before its sealed 9:20 AM capture came in), and while d's morning captures may still be coming,
    up to the open + HOLD."""
    now = now or datetime.now(timezone.utc)
    return not cloud.caught_up(now) or (not cloud.ready(d) and now < marketcal.rth_open_dt(d) + HOLD)


def tradier_missed(raw, d: date, m: str) -> str:
    why = "no Tradier calculation from before the open was saved, on this PC or by the 9:20 AM cloud capture"
    if refused(raw, d):
        why += " (Tradier refused the key that day)"
    return why + f"; the OCC estimate's grade of that day: {OCC_GRADE_URL.format(session=d.isoformat(), market=m)}"


def tradier_readiness(cloud: CloudCapture, now: datetime | None = None) -> str:
    """Where the next Tradier plan will come from, as things stand (Data health and the Track record page)."""
    now = now or datetime.now(timezone.utc)
    d = now.astimezone(marketcal.NY).date()
    while not (marketcal.is_trading_day(d) and now < marketcal.rth_open_dt(d) + timedelta(minutes=30)):
        d += timedelta(days=1)
    ok = cloud.tradier_ok_at()
    err = getattr(cloud, "tradier_error", lambda: None)()
    last = when_et(ok.isoformat()) if ok else None
    # "not working" only when a pass failed: outside the session a pass runs about hourly, so an hour-old pass is
    # normal there (12 Dec 2026: the page said "not working" most evenings and after every restart)
    pc = (f"this PC's Tradier pass is failing now ({err[:80]})" + (f"; last worked {last}" if ok else "") if err
          else f"this PC's Tradier pass works (last {marketcal.clock(ok)} ET)" if ok and now - ok < timedelta(minutes=10)
          else f"this PC's Tradier pass last worked {last}" if ok else "this PC has run no Tradier pass yet")
    runs = cloud.state.get("runs") or {}
    k = runs.get("failed_in_a_row") or 0
    cl = (f"the last {k} cloud capture{'' if k == 1 else 's'} failed" if k else
          "no cloud capture has run yet" if not runs.get("newest") else "the cloud captures are not failing")
    return (f"next plan, {d:%a}, {d:%b} {d.day}: from this PC's last Tradier calculation before 9:30 AM ET, else the 9:20 AM cloud "
            f"capture; {pc}; {cl}")


def quant_component(gex, state=None, ledger=None) -> QuantComponent:
    """Plans from the Alpha Ledger (`ledger`), else the smile record, else the OCC record; daily history through the Tradier client (its raw store keeps
    every response, archived with the rest); quiet in the same hours as the other Tradier background work."""
    from gexsys.providers import tradier, tradier_raw
    from trackrecord.occ_series import _default_dir as occ_dir
    from trackrecord.smile_series import _default_dir as smile_dir
    from trackrecord.tradier_series import _default_dir as tradier_dir
    from .tradier_archive import quiet_hours
    base = tradier_root(gex.configs)
    made: dict = {}

    def provider():
        why = tradier.why_not_here() or (None if tradier.enabled() else "Tradier is off (GEX_TRADIER=1 turns it on)")
        if why:
            raise RuntimeError(why)
        if "p" not in made:
            made["p"] = tradier.TradierProvider(raw=tradier_raw.RawStore(base / "tradier_raw"))
        return made["p"]
    return QuantComponent(workers=lambda: gex.workers, root=base, record_dirs=[smile_dir(), occ_dir()], tradier=provider, move_dir=tradier_dir(),
                          quiet=quiet_hours, local=os.environ.get("GITHUB_ACTIONS") != "true", state=state, ledger=ledger, call=once)


record_files.keep = lambda: kept.FOLDER        # beside what the readers of the snapshots keep: None but in the running app

PROOF_URL = "https://github.com/WSEVwevx/intraq/commits/track-record"   # every plan and grade, committed as it happens


def occ_series_on() -> bool:
    """The OCC estimate's own record runs in the local app only: never on GitHub or in the hosted build (GEX_NO_LSE is
    set there by build-site and archive), where its folder would be thrown away with the runner."""
    import os
    return not os.environ.get("GITHUB_ACTIONS") and os.environ.get("GEX_NO_LSE") != "1"


def occ_public_on() -> bool:
    """The public OCC record is written where the track-record branch is checked out: the hosted build on GitHub
    ($GEXPRO_TRACK_DIR, .github/workflows/website.yml). Never in the local app, which only copies it (OccMirror)."""
    import os
    return bool(os.environ.get("GEXPRO_TRACK_DIR"))


def tradier_series_on() -> bool:
    """The Tradier record runs where Tradier does: this PC with GEX_TRADIER=1, never on GitHub or in the hosted build
    (Tradier data stays private)."""
    from gexsys.providers import tradier
    return not os.environ.get("GITHUB_ACTIONS") and os.environ.get("GEX_NO_LSE") != "1" and tradier.enabled() \
        and tradier.why_not_here() is None


def smile_series_on() -> bool:
    """The smile estimate's own track record runs where the smile does: GEX_LSE=1 (START.bat) and never on GitHub or in
    the hosted build (gexsys/providers/lse.py why_not_here). Never part of the hosted site."""
    import os
    from gexsys.providers import lse
    return os.environ.get("GEX_LSE") == "1" and lse.why_not_here() is None
