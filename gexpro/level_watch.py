"""The level watch, on this PC only: what price did today at the heavy lines and at the levels with a name, told in one place for every page
(/api/level-watch). The Cockpit's row and its alert, Director's finish lines, the page Pro strategies and the trial all go by one rule
(gexpro/visits.py), so no two of them can say different things about one minute.

  lines     the ten heavy lines of the newest calculation (gexsys/heavy.py), what each is made of, and which one has the name
  visits    each time price came to one of them that day, and how it ended
  tests     the same for the levels with a name (session.key_levels: C1, P1, the walls, the flip, zero gamma)
  trial     how far the trial of the heavy lines is (gexpro/heavy_trial.py). It closes its days here, once each

Nothing is remembered: every answer is counted from the day's saved calculations and its minutes, some 60 ms a market once a minute, so a
restart, a second window or another day gives the same. A minute is the free candle where there is one (they come about 10 minutes
late), else the live feed's if that heard all of it in the levels' contract, else it is missing. An estimated price never decides.
A free minute takes the live one's place when it comes: at the ten lines both said the same in 10 of 10 visits (28 Dec 2026)."""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Optional, Sequence

from gexsys import arrivals, heatmap, heavy, kept, marketcal, session, session_move

from . import heavy_trial as T
from . import visits as V
from .catchup import read_branch

log = logging.getLogger("gexpro.level_watch")
FREE_S = 660                             # the newest free candle is whole this long after its minute began
WITH_FEED_S = 300                        # how old the free candles may get while the feed has the newest minutes: making them costs 100 ms a market
LATE_S = 5                               # a trade reaches this PC within this long, so a minute can change until then
QUIET_S, SLOW_S = 180, 900               # without a finished minute for this long nothing is watched: with the feed, on free candles alone
FIRST_S, LOOK_S = 20, 600                # how soon after the start and how often it looks for a day of the trial that can be closed, and for new open interest
DAYS = 6                                 # past days kept in memory
TICK = 0.25                              # NQ's and ES's
WHOLE = 0.9                              # the visits to a line are numbered when the day was watched from its start on, and for this part of its minutes at least
MOSTLY, LEFT = 0.5, 3                    # one contract makes a line: so much of its own side, with so many sessions still to come
PARTS = kept.Reader("heavy-parts", lambda f: json.loads(f.read_text(encoding="utf-8")).get("heavy"), most=200)


def minutes(free: Sequence, built: float, feed: Sequence, now: float, lo: float, hi: float) -> tuple[list, list, bool]:
    """(the finished minutes from lo to hi, oldest first; those that can still change; whether the newest is the feed's). free: candles as of
    `built`; feed: [[minute, open, high, low, close, whole]]."""
    out = {c[0]: list(c[:5]) for c in free if lo <= c[0] < hi and (c[0] != free[-1][0] or built >= c[0] + FREE_S)}
    live = [b for b in feed if lo <= b[0] < hi and b[5] and b[0] not in out]
    open_ = [list(b[:5]) for b in live if b[0] + 60 + LATE_S > now]
    out.update((b[0], list(b[:5])) for b in live if b[0] + 60 + LATE_S <= now)
    done = [out[t] for t in sorted(out)]
    return done, open_, bool(open_) or bool(live) and bool(done) and live[-1][0] == done[-1][0]


def tests_of(force: Sequence) -> list:
    """`force` with the levels that have a name for lines: (index price, futures price, [names])."""
    return [(t, [c[0], c[1], c[4]["named"], *c[3:]]) for t, c in force]


def _two(x: float) -> float:
    return round(x, 2)


def _visit(v: dict) -> dict:
    turned, through = V.ends(v)
    return {"strike": v["strike"], "price": _two(v["price"]), "from": "above" if v["side"] > 0 else "below", "at": v["at"], "n": v["n"], "ended": v["ended"],
            "end": v["end"], "far": _two(v["far"]), "turned": _two(turned), "through": _two(through)}


class Day:
    """One market's futures day, counted up to its last finished minute."""

    def __init__(self, market: str, d: date, calcs: Sequence, done: Sequence, now: float, parts: Optional[dict] = None):
        self.market, self.d, self.parts, self.done = market, d, parts or {}, done
        self.force = heavy.named(V.in_force(calcs), now)
        self.starts, self.band = [t for t, _ in self.force], calcs[0][4]["band"] if calcs else 0.0
        self.lines = V.through_day(done, self.force, self.band)
        self.named = tests_of(self.force)
        self.tests = V.through_day(done, self.named)
        self.covered = sum(V.counting(self.force, self.starts, b[0]) is not None for b in done)

    def told(self, open_: Sequence, live: bool, now: float, came: Optional[dict] = None, holder: Optional[Callable] = None) -> dict:
        """What the page is told. open_: the minutes that can still change, on a copy: they leave nothing behind. came: arrivals.table. holder:
        holders.Holders.of."""
        w, x = self.lines.copy(), self.tests.copy()
        for b in open_:
            w.minute(b, V.counting(self.force, self.starts, b[0]))
            x.minute(b, V.counting(self.named, self.starts, b[0]))
        lo, hi = marketcal.globex_open(self.d).timestamp(), marketcal.globex_day(self.d)[1].timestamp()
        last, new = (open_ or self.done or [None])[-1], self.force[-1][1] if self.force else None
        whole = bool(self.done) and self.done[0][0] - lo <= 60 * V.HOLE and self.covered >= WHOLE * len(self.done)
        visit = lambda v: _visit(v) if whole else dict(_visit(v), n=None)
        out = {"market": self.market, "day": self.d.isoformat(), "from": lo, "to": hi, "asof": min(now, last[0] + 60) if last else None, "live": live,
               "levels_at": new and new[0], "stopped": self._stopped(last, live, now, hi), "watched": [self.covered, len(self.done)],
               "band": self.band, "next": sorted({_two(p) for p in V.changes_at(w, TICK) + V.changes_at(x, TICK)}),
               "visits": [dict(visit(v), side=v["line"][3], share=v["line"][2], title=self._title(v["at"]) == v["strike"]) for v in w.visits],
               "tests": [dict(visit(v), names=v["line"][2]) for v in x.visits], "names": self._names(), "heaviest": None, "lines": [], "after": None}
        if new:
            title, mine = new[4]["title"], self._mine(new[4])
            head = mine or title and next((y for y in new[4]["own"] if abs(y[0] - title) < self.band), None)      # cancelled now, it still has the name
            out["lines"] = [self._line(y, own, new[4], own is head, came or {}, holder) for y, own in zip(new[4]["ten"], new[4]["own"])]
            v = title and V.newest_at(w.visits, title, self.band)
            out["heaviest"] = title and {"strike": title, "price": _two(title * new[4]["f"] + new[4]["o"]), "since": new[4]["since"],
                                         "side": mine and mine[3], "share": mine and mine[2], "after": mine and mine[6], "visit": w.visits.index(v) if v else None}
            left = new[4]["after"]
            out["after"] = {"at": new[4]["next"], "heaviest": left and next(({"strike": k, "price": _two(k * new[4]["f"] + new[4]["o"]), "share": s, "side": side}
                                                                           for k, s, side in left if s >= heavy.LEAST), None)} if new[4]["next"] else None
        return out

    def _title(self, t: float) -> Optional[float]:
        c = V.counting(self.force, self.starts, t)
        return c and c[4]["title"]

    def _mine(self, x: dict) -> Optional[Sequence]:
        """The line at the name's place, as its calculation has it."""
        return x["title"] and heavy.pile(x["title"], x["own"], self.band)

    def _names(self) -> list:
        """Each line that had the name "the heaviest" that day, from when on and why. path: its price from each time on that it changed: the futures
        ratio moves it a little; None once no line has the name."""
        out: list = []
        for t, c in self.force:
            x = c[4]
            price = _two(x["title"] * x["f"] + x["o"]) if x["title"] else None
            if x["title"] and (not out or out[-1]["since"] != x["since"]):
                mine = self._mine(x)
                out.append({"since": x["since"], "strike": x["title"], "price": price, "side": mine and mine[3],
                            "share": mine and mine[2], "why": x["why"], "path": []})
            if out and (not out[-1]["path"] or out[-1]["path"][-1][1] != price):
                out[-1]["path"].append([t, price])
        return out

    def _line(self, y: Sequence, own: Sequence, x: dict, title: bool, came: dict, holder: Optional[Callable]) -> dict:
        """One of the ten. own: the same at its own strike. The named line stands at the strike of the name, up to a band from its own; whether another
        takes it away goes by their own strikes, here as in the rule."""
        k, p, share, side, rank, _, after = y
        made, across = ((self.parts.get(side) or [])[rank - 1:rank] or [None])[0], heavy.opposite(own, x["own"], self.band)
        return {"strike": k, "price": _two(p), "share": share, "side": side, "rank": rank, "after": after, "title": title,
                "across": across and {"strike": next(z[0] for z, o in zip(x["ten"], x["own"]) if o is across), "share": across[2],
                                      "cancels": heavy.cancelled(own, x["own"], self.band)},
                "made": made and self._made(made, side, came, holder)}

    def _made(self, made: dict, side: str, came: dict, holder: Optional[Callable]) -> dict:
        """What a line is made of, whether one contract is most of it ("mostly"), which fund says that it holds that one, and when the open interest
        of its largest ones came."""
        day = lambda t: datetime.fromisoformat(t).astimezone(marketcal.NY).date()
        _, settles, _, _, _, part = made["top"][0]
        return {**{x: made[x] for x in ("strikes", "own", "against", "ends")}, "mostly": part >= MOSTLY and day(settles) >= marketcal.sessions_ahead(self.d, LEFT + 1)[-1],
                "holder": holder and holder(made["top"][0], side, self.d),
                "top": [[root, t, k, calls, puts, p, self._came(came, root, day(t), "C" if side == "call" else "P", k)] for root, t, k, calls, puts, p in made["top"]]}

    def _came(self, came: dict, root: str, expires: date, right: str, strike: float) -> Optional[dict]:
        """How a contract's open interest came (arrivals.came), in the words' own terms; None when it is not known: it is in no saved file, or the
        newest of them is more than two sessions old."""
        t = next((x for sym, x in came.items() if root in arrivals.STANDARD_ROOTS[sym]), None)
        old = marketcal.previous_trading_day(marketcal.previous_trading_day(self.d))
        x = t["came"].get(arrivals.name(root, expires.isoformat(), right, strike)) if t and date.fromisoformat(t["to"]) >= old else None
        return x and ({"kind": "one", "n": x[5], "on": x[3], "like": x[4]} if len(x) > 2 else {"kind": "old", "n": x[1], "since": t["from"]} if len(x) == 2 else {"kind": "several"})

    def _stopped(self, last: Optional[Sequence], live: bool, now: float, hi: float) -> Optional[dict]:
        """Why nothing is watched now, and since when; None while it is."""
        if now >= hi:
            return {"why": "over", "since": hi} if self.done else {"why": "price", "since": None}
        if marketcal.session_state(datetime.fromtimestamp(now, timezone.utc)) not in ("RTH", "ETH"):        # an early close or a holiday
            return {"why": "closed", "since": last and last[0] + 60}
        if not self.force or V.counting(self.force, self.starts, now) is None:       # one saved a moment ago counts from the next minute on: it ended nothing
            return {"why": "levels", "since": next((c[0] + V.OLD_S for _, c in reversed(self.force) if c[0] + V.OLD_S <= now), None)}
        if last is None or now - last[0] - 60 > (QUIET_S if live else SLOW_S):
            return {"why": "price", "since": last and last[0] + 60}
        return None


class LevelWatch:
    name = "level_watch"

    def __init__(self, base: Path, workers: Callable[[], dict], heat, live=None, pulled: Callable[[], Optional[datetime]] = lambda: None,
                 clock: Callable[[], float] = time.time, archived: Callable[[date], dict] = lambda d: T.archived(d, read_branch), holder: Optional[Callable] = None):
        """workers: the levels' workers by key; heat: gexsys/heatmap.HeatmapCache (free 1-minute candles); live: LivePrice, or None; pulled(): when
        the last fetch of the cloud's captures that ended well began; archived(day): the trial's minutes; holder: holders.Holders.of."""
        self.base, self.workers, self.heat, self.live, self.pulled, self.clock, self.archived = Path(base), workers, heat, live, pulled, clock, archived
        self.holder = holder
        self._days: dict = {}                    # (market, day): (what it was counted from, its Day)
        self._calcs: dict = {}                   # (market, day): (when they were read, the calculations)
        self._one: dict = {m: threading.Lock() for m in T.MARKETS}
        self._good: dict = {}                    # {market: the newest candles of the levels' own contract}
        self._trial: tuple = (None, None)
        self._trial_at = 0.0                     # the minute it was read in
        self._came: dict = {}                    # when the open interest came (arrivals.table)
        self.error: Optional[str] = None
        self._stop = threading.Event()

    def _now(self) -> datetime:
        return datetime.fromtimestamp(self.clock(), timezone.utc)

    # ------------------------------------------------------------------------------------------- the answer
    def answer(self, m: str, d: Optional[date] = None) -> tuple[int, dict]:
        w, now = dict(self.workers()).get(f"{m}-TRADIER"), self._now()
        if m not in T.MARKETS or w is None:
            return 404, {"error": "the heavy lines are made from Tradier's full option chain, on this PC only"}
        today = marketcal.shown_day(now)
        d = min(d or today, today)
        lo, hi = (t.timestamp() for t in marketcal.globex_day(d))
        feed = self.live.minutes(m, lo) if self.live else []
        got = self.heat.last(w, "1m", WITH_FEED_S if feed else None)
        if got is None:                          # the first seconds after a start: without the day's earlier minutes its third visit would be told as the first
            return 503, {"why": "INTRAQ has just started and this part is not ready yet"}
        if heatmap.STOOD_IN.get(m) and marketcal.roll_week(d):      # Yahoo's continuous series stands in, in another contract than the levels
            got = self._good.get(m) or {}
        else:
            self._good[m] = got
        free, built = got.get("candles") or [], datetime.fromisoformat(got["built"]).timestamp() if got.get("built") else 0.0
        done, open_, live = minutes(free, built, feed, now.timestamp(), lo, hi)
        with self._one[m]:
            calcs = self._read(w, m, d, now)
            key = (len(done), done[-1] if done else None, built, len(calcs), calcs[-1][0] if calcs else None)
            had = self._days.get((m, d))
            if had is None or had[0] != key:
                had = self._days[m, d] = (key, Day(m, d, calcs, done, now.timestamp(), self._parts(w, calcs)))
                for old in sorted(self._days, key=lambda k: k[1])[:-DAYS] if len(self._days) > 2 * DAYS else []:      # the other market's too: it may do the same now
                    self._days.pop(old, None)
        return 200, dict(had[1].told(open_, live, now.timestamp(), self._came, self.holder), trial=self.trial(now))

    def _read(self, w, m: str, d: date, now: datetime) -> list:
        """The day's calculations, looked for again once a minute and as soon as the worker has a newer one."""
        key = (int(now.timestamp() // 60), ((w.result or {}).get("summary") or {}).get("asof"))
        had = self._calcs.get((m, d))
        if had is None or had[0] != key:
            had = self._calcs[m, d] = (key, heavy.day(Path(w.store.root) / w.key, d, now, session_move.held)[0])
            self._calcs = {k: x for k, x in list(self._calcs.items()) if x[0][0] >= key[0] - 60}
        return had[1]

    def _parts(self, w, calcs: Sequence) -> Optional[dict]:
        """What the newest calculation's lines are made of."""
        if not calcs:
            return None
        at = lambda s: datetime.fromtimestamp(calcs[-1][0] + s, timezone.utc)
        return next((x for x in session.saved(Path(w.store.root) / w.key, at(-0.01), at(0.01), reader=PARTS) if x), None)

    # ------------------------------------------------------------------------------------------- the trial
    def trial(self, now: Optional[datetime] = None) -> dict:
        """heavy_trial.state_of, its result once there is one, and the look back this PC keeps (never in the public repo)."""
        read = lambda f: json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
        folder = self.base / "registered"
        key = sorted(p.name for p in folder.glob("heavy_lines*/*.json")) + sorted(f"{p.name} {p.stat().st_mtime_ns}" for p in folder.glob("heavy_lines*.json"))
        if self._trial[0] != key or self._trial[1]["error"] and self._trial_at != self.clock() // 60:      # a file another program held for a moment: looked at again
            self._trial_at = self.clock() // 60
            try:
                got, result = T.state_of(self.base), read(folder / f"heavy_lines_{T.DEFINITION.stem}_NQ+ES.json")
                got = dict(got, version=T.DEFINITION.stem, result=result, says=T.says(result) if result else None, look_back=read(folder / "heavy_lines_lookback.json"), error=None)
            except Exception as e:                       # noqa: BLE001 - a damaged file of the trial must not take the watch with it
                log.exception("the trial of the heavy lines could not be read")
                got = {"error": f"{type(e).__name__}: {e}"[:300], "have": 0, "need": T.NEED, "days": 0, "last": None, "result": None, "says": None, "look_back": None}
            self._trial = key, got
        return self._trial[1]

    def close_days(self) -> list:
        """Closes the days of the trial that are over and complete; a failure is kept for the Data health page and tried again."""
        try:
            done = T.close(self.base, self.base / "snapshots", self.archived, self.pulled(), self._now()) if T.due(self.base, self._now()) else []
            self.error = None
            return done
        except Exception as e:                           # noqa: BLE001
            log.exception("a day of the heavy lines' trial could not be closed")
            self.error = f"{type(e).__name__}: {e}"[:300]
            return []

    def arrived(self) -> None:
        """The table of when open interest came, made again by a second process when the evening's file is there; the one before stays when that fails."""
        try:
            self._came = arrivals.kept(self.base / "occ_cache" / "raw", self.base / "arrivals.json")
        except Exception:                                # noqa: BLE001
            log.exception("when the open interest came could not be worked out")

    # ------------------------------------------------------------------------------------------- the component
    def route(self, q: dict) -> tuple[int, dict]:
        one = lambda k: (q.get(k) or [None])[0]
        try:
            d = date.fromisoformat(one("day")) if one("day") else None
        except ValueError:
            return 400, {"error": "day is a date, like 2026-12-28"}
        return self.answer((one("market") or "NQ").upper(), d)

    def routes(self) -> dict:
        return {"/api/level-watch": self.route}

    def start(self) -> None:
        def loop() -> None:
            wait = FIRST_S
            while not self._stop.wait(wait):
                self.arrived()
                self.close_days()
                wait = LOOK_S
        threading.Thread(target=loop, daemon=True, name="level-watch").start()

    def stop(self) -> None:
        self._stop.set()

    def build_static(self, data: Path, state: Path) -> dict:
        return {}                                        # the hosted copy has no full chain: it shows no finish lines and no heavy lines

    def sources(self) -> list:
        """One Data health row: the trial's days, each of which has to be closed within a week."""
        x, now = self.trial(), self._now()
        row = {"name": "Heavy lines: the trial's days", "provider": "INTRAQ (this PC's saved calculations, the archive's 1-minute futures)", "pages": ["Pro strategies"],
               "fresh_h": 24 * 6, "detail": "each futures day is counted once, after its close, when both markets' minutes and the cloud's captures are in"}
        if x["error"]:
            return [dict(row, last_ok=None, error=x["error"], note="one of its files cannot be read")]
        due, last = T.due(self.base, now), (T.closed(self.base) or [None])[-1] if x["last"] else None
        if now < marketcal.globex_day(T.START)[1]:
            return [dict(row, last_ok=None, error=None, note=f"the first day is {T.START:%a} {T.START.day} {T.START:%b %Y}")]
        wait = f"; {due} waits for its minutes or the cloud's captures" if due else ""
        return [dict(row, last_ok=last and last["closed_at"], error=self.error, note=f"{x['have']} of {x['need']} visits on {x['days']} days{wait}")]
