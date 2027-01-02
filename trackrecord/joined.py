"""The Alpha Ledger: every record INTRAQ keeps, read as one (the owner, 21 Dec 2026: "they need to be together now").

Three records grade the same thing, the 9:30 plan, on different option chains: the main record (Cboe's full chain, until
Cboe blocked it on 19 Nov 2026), the Tradier record (this PC, since 7 Dec 2026) and the OCC estimate's public record
(since 25 Nov 2026). Their files are never rewritten, copied or merged. This module only reads them, and picks ONE plan
per session and market, so no session is ever counted twice.

The pick is fixed here, by data quality and never by result:
  1. a live plan before a rebuilt one. Live: frozen within the freeze window (tradier_series.rebuilt, one rule for all
     three records; a cloud capture GitHub sealed in time is live). Rebuilt: frozen later, from data saved before the open;
  2. then the source: Cboe full chain, Tradier chain, OCC estimate (ORDER).
A session no record has a plan for is kept as a gap, with its reason.

Headline figures count live plans only; rebuilt ones have their own statistics. Every row names its source. The hosted
site joins the two public records only: Tradier data never leaves this PC and the private repo."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, Optional

from . import backtest, files, reactions, tradier_series, wall_slip, weeks
from .component import NY
from .score import MIN_SAMPLE, summarize
from .smile_series import CREDIT
from .tradier_series import rebuilt

log = logging.getLogger("trackrecord.joined")

ORDER = ("cboe", "tradier", "occ")
NAMES = {"cboe": "Cboe full chain", "tradier": "Tradier chain", "occ": "OCC estimate", "smile": "OCC + LSE vols"}
TICK = 0.25                                     # NQ and ES futures
WARM_EVERY_S = 300
LOOK_S = 0.5                                    # how long a page waits for the records' own check, which may ask a price source


def choose(records: dict[str, Iterable[dict]]) -> list[dict]:
    """One row per (session, market), newest first: the picked session dict plus "source" and "rebuilt"; a gap has
    source None, status "missed" and its why. records: {source id: its sessions}."""
    by: dict = {}
    for src in ORDER:
        for s in records.get(src) or []:
            by.setdefault((s["session"], s["market"]), {})[src] = s
    out = []
    for (d, m), have in by.items():
        plans = [(rebuilt(s), ORDER.index(src), src) for src, s in have.items() if s.get("plan")]
        if plans:
            late, _, src = min(plans)
            out.append(dict(have[src], source=src, rebuilt=late))
        else:                                   # the newest source's reason: it is the one that should have had a plan
            s = have[max(have, key=ORDER.index)]
            out.append({"session": d, "market": m, "status": "missed", "plan": None, "outcome": None,
                        "why": s.get("why") or "no plan was saved", "source": None, "rebuilt": False})
    return sorted(out, key=lambda s: (s["session"], s["market"]), reverse=True)


def join_files(records: dict[str, dict[str, bytes]]) -> tuple[dict[str, bytes], dict]:
    """The same pick over record folders read as {path: bytes} (what the studies load): (the joined folder, with only the
    picked source's session, minutes and paste of each session, and its history.csv; {(session, market): source})."""
    rows = choose({src: [json.loads(b) for p, b in files.items() if p.startswith("sessions/")] for src, files in records.items()})
    out, picked, hist = {}, {}, ["session,market,status,note"]
    for r in sorted(rows, key=lambda s: (s["session"], s["market"])):
        name = f"{r['session']}_{r['market']}"
        hist.append(f"{r['session']},{r['market']},{r['status']},")
        if not r["source"]:
            continue
        picked[(r["session"], r["market"])] = r["source"]
        for p in (f"sessions/{name}.json", f"minutes/{name}.json", f"pastes/{name}.txt"):
            if p in records[r["source"]]:
                out[p] = records[r["source"]][p]
    out["history.csv"] = ("\n".join(hist) + "\n").encode()
    return out, picked


def day_levels(plan: dict, paste: str) -> list[tuple[str, float]]:
    """The levels a day's paste shows first, in index points: zero gamma, the walls, abs gamma, C1-C3 and P1-P3 (the first
    expiry's ranking, as the indicator draws them and a week's paste carries them: weeks.day_entry)."""
    t = reactions.paste_tokens(paste)
    rows = [("ZG", t.get("zg")), ("CW", t.get("cw")), ("PW", t.get("pw")), ("AG", t.get("ag"))]       # AG, as on Levels: every expiry (Ab1 is the first expiry's)
    for side in "CP":
        ranked = [x for x in (t.get("R0") or t.get("R") or "").split(",") if x[:1] == side][:3]
        rows += [(f"{side}{i + 1}", x[1:].split(":")[0]) for i, x in enumerate(ranked)]
    return [(n, p) for n, p in ((n, reactions._num(v)) for n, v in rows) if p]


def on_tick(x: float) -> float:
    return int(x / TICK + 0.5) * TICK


class AlphaLedger:
    """/api/alpha-ledger (the graded record) and /api/alpha-pastes (each session's 9:30 levels), over the other records'
    folders. It writes nothing on this PC; the hosted build gets data/alpha-ledger.json and data/alpha-pastes.json."""
    name = "alpha_ledger"

    def __init__(self, records: list, session_close: Callable[[date], datetime], compare: Iterable = (),
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 keep: Optional[Callable[[], Optional[Path]]] = None, code: Iterable[Path] = ()):
        self.records = dict(records)                 # {source id: its record component}, any of ORDER
        self.compare = dict(compare)                 # shown beside them, never joined: the smile estimate (LSE, this PC)
        self.session_close, self.clock = session_close, clock
        self._rx: Optional[tuple] = None
        self._kept: dict = {}                        # answer -> (the files it was made from, its JSON text without "now")
        self._making = {name: threading.Lock() for name in ("ledger", "pastes")}      # a second ask waits for the answer under way
        self._memory = threading.Lock()              # never held while an answer is made
        self._short: set = set()                     # the answers a file was missing from: the next warm-up makes them again
        self._look: Optional[threading.Thread] = None
        self._rows: tuple = (None, [])               # the session files `sources` last read, and what it takes from them
        # keep(): the folder for the two answers, for the app's next start, or None; code: files outside this folder that they are made by
        self.keep = keep
        self._mark = self._code([Path(f) for f in code]) if keep else ""
        self._stop, self._wake, self._warming = threading.Event(), threading.Event(), False

    # ---------------------------------------------------------------- the pick
    def rows(self, today: bool = False) -> list[dict]:
        """today: with the running session's plans that the Tradier record has not written down yet, picked as they will be then. Quant showed the session
        before until about 10:10 AM ET, in the busiest half hour (29 Dec 2026)."""
        rec = self.records.get("tradier")
        coming = rec.coming() if today and rec else []               # asked first: a plan written down between the two reads is there twice, never missing
        have = {src: [*(coming if src == "tradier" else []), *r.sessions()] for src, r in self.records.items()}
        return [r for r in choose(have) if r["source"] or not self._awaited(r)]

    def _awaited(self, gap: dict) -> bool:
        """Whether today's gap may still be filled: a record that waits for its inputs (`defer`: the Tradier record for the morning's cloud captures) has
        said nothing of today yet. The others have by 10:00 AM ET, and the page called every day "no plan" until about 10:10."""
        d = date.fromisoformat(gap["session"])
        return d == self.clock().astimezone(NY).date() and any(getattr(r, "defer", None) and not r._path(d, gap["market"]).exists() for r in self.records.values())

    def _file(self, row: dict, kind: str) -> Path:
        rec, d = self.records[row["source"]], date.fromisoformat(row["session"])
        return rec._minutes_path(d, row["market"]) if kind == "minutes" else rec._paste_path(d, row["market"])

    def _minutes(self, row: dict) -> Optional[dict]:
        return reactions.at_plan_ratio(reactions.corrected(self.records[row["source"]]._read(self._file(row, "minutes"))), row.get("plan"))

    def _paste(self, row: dict) -> Optional[str]:
        try:
            return self._file(row, "pastes").read_text(encoding="utf-8").strip() or None
        except FileNotFoundError:
            return None
        except OSError:
            files.missed()
            return None

    # ---------------------------------------------------------------- the graded record
    def reaction_stats(self, rows: list[dict]) -> Optional[dict]:
        """trackrecord/reactions.py over the picked sessions (its own rules and tests), cached until one is added."""
        use = [r for r in rows if r["source"] and r.get("plan") and self._file(r, "minutes").exists()]
        sig = [(r["session"], r["market"], r["source"], self._file(r, "pastes").exists()) for r in use]
        if self._rx and self._rx[0] == sig:
            return self._rx[1]
        recs, levels, full, unread = [], {}, [], files.unread
        for r in use:
            rec, paste = self._minutes(r), self._paste(r)
            if rec:
                recs.append(rec)
                levels[(r["session"], r["market"])] = reactions.session_levels(r["plan"], paste)
                full += [r["session"]] if paste else []
        out = reactions.summarize(reactions.observations(recs, levels)) if recs else None
        if out:
            out.update(since=min(r["session"] for r in recs), full_since=min(full, default=None))
        if files.unread == unread:                   # else it lacks a day: counted again at the next ask
            self._rx = (sig, out)
        return out

    def by_source(self, rows: list[dict], markets: list[str]) -> list[dict]:
        """Each source: its sessions in the ledger, and its whole own record (every live plan it graded, also those of
        sessions the ledger reads from another source)."""
        out = []
        for src, rec in [*self.records.items(), *self.compare.items()]:
            ss = rec.sessions()
            graded = [s for s in ss if s.get("status") == "graded"]
            live = [s for s in graded if not rebuilt(s)]
            mine = [r for r in rows if r["source"] == src and r["status"] == "graded"]
            stopped = rec._stopped(graded) if hasattr(rec, "_stopped") else None
            out.append({"id": src, "name": NAMES[src], "joined": src in self.records,
                        "ledger": {m: {"live": sum(not r["rebuilt"] for r in mine if m in ("ALL", r["market"])),
                                       "rebuilt": sum(r["rebuilt"] for r in mine if m in ("ALL", r["market"]))}
                                   for m in [*markets, "ALL"]},
                        "own": dict({m: summarize([s for s in live if s["market"] == m]) for m in markets}, ALL=summarize(live)),
                        "own_rebuilt": len(graded) - len(live),
                        "from": min((s["session"] for s in graded), default=None),
                        "through": max((s["session"] for s in graded), default=None),
                        "stopped": (stopped or {}).get("why"), **({"credit": CREDIT} if src == "smile" else {})})
        return out

    def payload(self) -> dict:
        rows = self.rows()
        for r in rows:                                  # how far each touched wall was passed, beside the closing rule's grade
            if r.get("plan") and r.get("outcome"):
                r["past_wall"] = {k: None if (x := wall_slip.through(r["plan"], r["outcome"], k)) is None else round(x, 3) for k in ("cw", "pw")}
        graded = [r for r in rows if r["status"] == "graded"]
        live, late = [r for r in graded if not r["rebuilt"]], [r for r in graded if r["rebuilt"]]
        markets = sorted({r["market"] for r in rows})
        main, trad = self.records.get("cboe"), self.records.get("tradier")
        bt = main.backtest() if main else {}
        paired = trad.paired(trad.sessions()) if trad else None
        if (paired or {}).get("status") == "unavailable":
            files.missed()                              # its definition could not be read

        def stats(ss):
            out = {m: summarize([s for s in ss if m in ("ALL", s["market"])]) for m in [*markets, "ALL"]}
            for m, st in out.items():               # what plain price levels hold at the walls' distances
                st["walls_held"]["baseline"] = backtest.wall_baseline([s for s in ss if m in ("ALL", s["market"])], bt.get("markets") or {})
                st["walls_slip"] = wall_slip.summarize([s for s in ss if m in ("ALL", s["market"])], bt.get("markets") or {})
            return out
        return {"now": self.clock().isoformat(), "series": "joined",
                "started": min((r["session"] for r in graded), default=None),
                "proof_url": getattr(main, "proof_url", None),
                "rules": {"touch_em": 0.05, "min_sample": MIN_SAMPLE, "order": [s for s in ORDER if s in self.records],
                          "freeze": "levels from the last calculation timestamped before 9:30 AM ET"},
                "names": {s: NAMES[s] for s in [*self.records, *self.compare]},
                "slip_rule": wall_slip.definition(), "stats": stats(live), "stats_rebuilt": stats(late), "sources": self.by_source(rows, markets),
                "paired": paired,
                "sessions": rows, "backtest": bt, "reactions": self.reaction_stats(rows)}

    # ---------------------------------------------------------------- the 9:30 pastes
    def pastes_payload(self) -> dict:
        """{"pastes": [...], "weeks": [...]}, newest first. A paste entry has the text, its source, the day's levels in
        futures and each level's first touch (once the session's minutes are saved). The futures prices are the Cockpit's:
        at the ratio frozen with the plan (ratio_of "plan"). A plan without one, before 28 Dec 2026, has the minutes' own
        ("first prints", None until they are saved)."""
        out = []
        for r in self.rows():
            text = self._paste(r) if r["source"] else None
            if not text:
                continue
            rec, o = self._minutes(r), r.get("outcome") or {}
            ratio, lv, seen = (rec or r["plan"]).get("ratio"), [], reactions.scan(rec) if rec else None
            for name, p in day_levels(r["plan"], text):
                x = reactions.react(rec, p, seen) if rec else None
                lv.append({"name": name, "index": p, "price": on_tick(p * ratio) if ratio else None,
                           "touch": None if not rec else {"at": "open"} if x is None else
                           {"at": x["minute"], "out": {str(h): v for h, v in x["out"].items()}}})
            out.append({"session": r["session"], "market": r["market"], "paste": text, "source": r["source"],
                        "rebuilt": r["rebuilt"], "status": r["status"], "asof": r["plan"].get("asof"), "ratio": ratio,
                        "ratio_of": None if not ratio else "plan" if r["plan"].get("ratio") else "first prints",
                        "open_index": round(rec["index_open"], 2) if rec else None, "open": on_tick(rec["index_open"] * ratio) if rec else None,
                        "regime": r["plan"].get("regime"), "em": r["plan"].get("em"), "levels": lv,
                        "move_em": o.get("move_em"), "em_close": o.get("em_close")})
        return {"now": self.clock().isoformat(), "names": {s: NAMES[s] for s in self.records}, "pastes": out,
                "weeks": weeks.weeks(out)}

    # ---------------------------------------------------------------- component contract
    def _code(self, more: list[Path]) -> str:
        """Of all the answers are made by and with, besides the records' files (_files): any change in it gives another."""
        here = Path(__file__).resolve().parent
        h = hashlib.sha1(repr((sys.version, list(self.records), list(self.compare),
                               [(getattr(r, "proof_url", None), getattr(r, "stopped", None)) for r in self.records.values()])).encode())
        for f in [*sorted(here.glob("*.py")), *sorted(reactions.CORRECTED.glob("*")), tradier_series.DEFINITION, wall_slip.DEFINITION, *more]:
            h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
        return h.hexdigest()

    def _files(self) -> tuple:
        """Every file the two answers are made from, by name, time and size (one listing per folder, nothing opened), and
        whether the historical backtest is due for its daily rebuild."""
        recs = [*self.records.values(), *self.compare.values()]
        look = [(r.dir / k, e) for r in recs for k, e in (("sessions", ".json"), ("pastes", ".txt"), ("minutes", ".json"))]
        look += [(Path(r.cache_dir or r.dir), "backtest.json") for r in recs]
        look += [(Path(r.occ_dir) / "sessions", ".json") for r in recs if getattr(r, "occ_dir", None)]
        main = self.records.get("cboe")
        return *(files.listing(folder, ending) for folder, ending in look), main.backtest_due() if main else 0

    def _name(self, have: tuple) -> str:
        return hashlib.sha1(repr((self._mark, have[:-1])).encode()).hexdigest()

    def _saved(self, name: str, have: tuple) -> Optional[tuple]:
        """The answer the app's last run left on disk, if it was made from these very files by this very code and is whole."""
        folder = self.keep() if self.keep else None
        if folder is None:
            return None
        try:
            mark, due, body = (folder / f"alpha-{name}.json").read_text(encoding="utf-8").split("\n", 2)
            return ((*have[:-1], int(due)), body) if mark == f"{self._name(have)} {self._sum(due, body)}" else None
        except (OSError, ValueError):
            return None

    @staticmethod
    def _sum(due, body: str) -> str:
        """What a file cut short by a power loss no longer matches: it was shown, broken, at every start until a record changed."""
        return hashlib.sha1(f"{due}\n{body}".encode()).hexdigest()

    def _save(self, name: str, have: tuple, body: str) -> None:
        folder = self.keep() if self.keep else None
        if folder is None:
            return
        f = folder / f"alpha-{name}.json"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f"{f.name}.{os.getpid()}.tmp")
            tmp.write_text(f"{self._name(have)} {self._sum(have[-1], body)}\n{have[-1]}\n{body}", encoding="utf-8")
            tmp.replace(f)
        except OSError as e:                         # it is made again at the next start
            log.info("%s could not be written: %s", f.name, e)

    def _good(self, hit: Optional[tuple], have: tuple, fresh: bool) -> bool:
        """Whether an answer still stands. Where only the historical backtest is due, a page gets the answer with the backtest as it is,
        which carries its own time: a new one asks sources that can take long. The warm-up (fresh) makes it at once."""
        if hit is None or hit[0][:-1] != have[:-1]:
            return False
        if hit[0] == have:
            return True
        if fresh or not self._warming:
            return False
        self._wake.set()
        return True

    def _hit(self, name: str, have: tuple) -> Optional[tuple]:
        """The answer in memory; at a start the one on disk, also while the warm-up is making the next (a morning's backtest is due then)."""
        with self._memory:
            if name not in self._kept and (hit := self._saved(name, have)):
                self._kept[name] = hit
            return self._kept.get(name)

    def _answer(self, name: str, make: Callable[[], dict], fresh: bool = False) -> bytes:
        """The answer as JSON text, made again only when a file behind it changed; "now" is the time it was asked for."""
        def stands(hit, have) -> bool:
            return not (fresh and name in self._short) and self._good(hit, have, fresh)
        have = self._files()
        hit = self._hit(name, have)
        if not stands(hit, have):
            with self._making[name]:                 # right after a start two pages and the warm-up each made it, beside each other: 8 s
                unread, have = files.unread, self._files()
                hit = self._hit(name, have)
                if not stands(hit, have):
                    body = make()
                    body.pop("now")
                    hit = (have, json.dumps(body, default=str))
                    whole = files.unread == unread   # a day whose file could not be opened just now is missing: shown, never kept
                    with self._memory:
                        self._kept[name] = hit
                        (self._short.discard if whole else self._short.add)(name)
                    if whole:
                        self._save(name, *hit)
        return f'{{"now": {json.dumps(self.clock().isoformat())}, {hit[1][1:]}'.encode("utf-8")

    def _check(self) -> None:
        for src, rec in self.records.items():
            try:
                rec.tick()                           # freeze and grade what is due first, so the page is current
            except Exception:                        # noqa: BLE001 - one record's failure never hides the others
                log.exception("the %s record's check failed", src)

    def routes(self) -> dict:
        def get(q):
            t = self._look
            if t is None or not t.is_alive():
                t = self._look = threading.Thread(target=self._check, daemon=True, name="alpha-ledger-check")
                t.start()
            t.join(LOOK_S)                           # what it finds later is in the next answer
            return 200, self._answer("ledger", self.payload)
        return {"/api/alpha-ledger": get, "/api/alpha-pastes": lambda q: (200, self._answer("pastes", self.pastes_payload))}

    def warm(self) -> None:
        """Both answers, made here (the reaction counts take seconds from cold, the backtest's daily rebuild too), so the
        first look after a start, a new grade or a new day never waits."""
        try:
            for _ in range(2):                       # a rebuilt backtest is a new file behind both: made again here, not by the next page
                self._answer("ledger", self.payload, fresh=True)
                self._answer("pastes", self.pastes_payload, fresh=True)
        except Exception:                            # noqa: BLE001 - the page builds them itself, and shows the failure
            log.exception("the ledger's warm-up failed")

    def start(self) -> None:
        def loop():                                  # the records run their own loops
            wait = 3
            while not self._stop.is_set():
                self._wake.wait(wait)                # at once where a page found the backtest due
                self._wake.clear()
                if not self._stop.is_set():
                    self.warm()
                wait = WARM_EVERY_S
        self._warming = True
        threading.Thread(target=loop, daemon=True, name="alpha-ledger-warm").start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def build_static(self, data: Path, state: Path) -> dict:
        """After the records' own builds: they point their folders at the track-record branch."""
        (data / "alpha-ledger.json").write_text(json.dumps(self.payload()), encoding="utf-8")
        (data / "alpha-pastes.json").write_text(json.dumps(self.pastes_payload()), encoding="utf-8")
        return {}

    def sources(self) -> list:
        """The Data health row: sessions past the close still waiting for a final price after 3 hours, given up on in the
        last 10 days, or without any plan since the last graded one; and a bar that cannot be true, as soon as it is there."""
        now, have = self.clock(), tuple(files.listing(r.dir / "sessions", ".json") for r in self.records.values())
        if self._rows[0] != have:
            self._rows = have, [{k: r.get(k) for k in ("status", "session", "source", "graded_at")} for r in self.rows()]
        rows = self._rows[1]
        waiting = [r for r in rows if r["status"] == "pending"
                   and now > self.session_close(date.fromisoformat(r["session"])) + timedelta(hours=3)]
        recent = (now - timedelta(days=10)).date().isoformat()
        lost = [r for r in rows if r["status"] == "no_prices" and r["session"] >= recent]
        graded = [r for r in rows if r["status"] == "graded"]
        last = max((r["session"] for r in graded), default="")
        gaps = sorted({r["session"] for r in rows if r["status"] == "missed" and r["session"] > last}) if last else []
        why = ([f"{len(waiting)} session(s) past the close still waiting for a final price"] if waiting else []) + \
              ([f"{len(lost)} session(s) could not be graded: no final price was found"] if lost else []) + \
              sorted({f"{d} {m} is not graded yet, {odd}" for r in self.records.values() for (d, m), odd in r.odd.items()})
        note = f"nothing to grade since {last}: {len(gaps)} session(s) after it have no plan ({gaps[0]} to {gaps[-1]})" if gaps else None
        n = {s: sum(r["source"] == s for r in graded) for s in self.records}
        return [{"name": "Closing prices for grading", "provider": "Yahoo Finance (daily)", "pages": ["Alpha Ledger"],
                 "last_ok": max((r["graded_at"] for r in graded if r.get("graded_at")), default=None),
                 "error": "; ".join(why) or None, "note": note,
                 "detail": note or (f"{len(graded)} graded through {last}: " + ", ".join(f"{c} {NAMES[s]}" for s, c in n.items() if c)
                                    if graded else None)}]
