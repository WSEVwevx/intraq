"""Independent recount of the Alpha Ledger (trackrecord/joined.py) from the records' own files on this PC.

It shares only the raw files: the pick, the counts, the levels and the first touches below are this file's own code,
written from the rules in docs/METHODOLOGY.md. The app's code is asked only for the answer being checked.

1. Every session and market: which record's plan is used, and whether it is a rebuilt one.
2. The live and the rebuilt headline: sessions, closes inside the expected move, walls touched and held, bias calls
   right, each worked out again from the plan's numbers and the session's high, low and close. A session graded on the
   3:59 PM minute bar (source "Cboe 1-minute", until 17 Nov 2026) counts on the official close: the reference of the next
   session's plan in the same record, when that plan was made before that session's open.
3. Every 9:30 paste: the ten levels (the strikes of the first expiry's ranking, R0, as the chart draws them; R in a paste
   without one), their futures price (nearest 0.25) at the ratio frozen with the plan, or at the minutes' own for a plan without
   one (before 28 Dec 2026), the 9:30 open, the minute of the first touch and what price had done 15 minutes later.

Tolerances, fixed before the first run: none. Every count, price and minute must be equal. The two readings of the rules
corrected after that run (the official close above; a first touch is within 1% of the expected move, not the grades' 5%)
are the published ones, trackrecord/reactions.py's header and trackrecord/component.py's, not the app's answer.

Run: python tools/verify_alpha.py [--base <gexsys folder>]"""
import json
import math
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
FOLDERS = {"cboe": "trackrecord", "tradier": "trackrecord-tradier", "occ": "trackrecord-occ-public"}
RANK = ["cboe", "tradier", "occ"]
NY = ZoneInfo("America/New_York")


def raw_sessions(base):
    """{(day, market): {record: its session file}}"""
    got = {}
    for rec, folder in FOLDERS.items():
        for f in (base / folder / "sessions").glob("*.json"):
            s = json.loads(f.read_text(encoding="utf-8"))
            got.setdefault((s["session"], s["market"]), {})[rec] = s
    return got


def late(s):
    """True for a plan frozen after 11:00 AM ET of its own day, unless GitHub had its capture by then."""
    p, cut = s["plan"], datetime.fromisoformat(s["session"] + "T11:00:00").replace(tzinfo=NY)
    if p.get("rebuilt"):
        return True
    in_time = lambda t: datetime.fromisoformat(t) <= cut
    if not p.get("frozen_at") or in_time(p["frozen_at"]):
        return False
    up = (p.get("cloud_seal") or {}).get("uploaded_at")
    return not (up and in_time(up))


def my_pick(raw):
    """{(day, market): (record, rebuilt)}, record None when no record has a plan."""
    out = {}
    for k, have in raw.items():
        best = None
        for wanted in (False, True):                       # a live plan in any record first, then a rebuilt one
            for rec in RANK:
                if best is None and rec in have and have[rec].get("plan") and late(have[rec]) == wanted:
                    best = (rec, wanted)
        out[k] = best or (None, False)
    return out


def official(raw, day, m, rec):
    """The session's (high, low, close), on the official close where the first grade used the 3:59 PM bar."""
    s = raw[(day, m)][rec]
    o = s["outcome"]
    hi, lo, c = o["high"], o["low"], o["close"]
    if o.get("source") == "Cboe 1-minute":
        later = sorted(d for d, mk in raw if mk == m and d > day and rec in raw[(d, mk)])
        n = raw[(later[0], m)][rec].get("plan") if later else None
        gap = (datetime.fromisoformat(later[0]) - datetime.fromisoformat(day)).days if later else 99
        if n and gap <= 4 and n.get("underlying") == s["plan"].get("underlying"):
            made = datetime.fromisoformat(n["asof"]).astimezone(NY)
            if made.isoformat()[:16] < later[0] + "T09:30" and made.isoformat()[:16] > day + "T16:00":
                c = n["ref"]
                hi, lo = max(hi, c), min(lo, c)
    return hi, lo, c


def my_counts(raw, picks, market, rebuilt):
    c = {"sessions": 0, "in": 0, "touched": 0, "held": 0, "calls": 0, "right": 0}
    for (day, m), (rec, rb) in picks.items():
        s = raw[(day, m)].get(rec) if rec else None
        if not s or rb != rebuilt or market not in ("ALL", m) or s["status"] != "graded":
            continue
        p = s["plan"]
        hi, lo, end = official(raw, day, m, rec)
        near = 0.05 * p["em"]
        c["sessions"] += 1
        c["in"] += abs(end - (p.get("em_anchor") or p["ref"])) <= p["em"]      # the range lies around the last close since 27 Dec 2026, as the page draws it
        if p.get("cw") and p["cw"] > p["ref"] and hi >= p["cw"] - near:
            c["touched"] += 1
            c["held"] += end <= p["cw"]
        if p.get("pw") and p["pw"] < p["ref"] and lo <= p["pw"] + near:
            c["touched"] += 1
            c["held"] += end >= p["pw"]
        if p.get("bias") in ("Bullish", "Bearish") and end != p["ref"]:
            c["calls"] += 1
            c["right"] += (end > p["ref"]) == (p["bias"] == "Bullish")
    return c


def my_slips(raw, picks, market, rebuilt):
    """(held, touched) with a slip of up to 5% of the expected move allowed (studies/wall_slip/v1.json), from the plan's
    wall and the session's extreme alone; and how far each wall was passed, in expected moves."""
    held = touched = 0
    past = {}
    for (day, m), (rec, rb) in picks.items():
        s = raw[(day, m)].get(rec) if rec else None
        if not s or rb != rebuilt or market not in ("ALL", m) or s["status"] != "graded":
            continue
        p = s["plan"]
        hi, lo, _ = official(raw, day, m, rec)
        unit = p["em"] / 100
        for k, sign, far in (("cw", 1, hi), ("pw", -1, lo)):
            lv = p.get(k)
            if not lv or sign * (lv - p["ref"]) <= 0:
                continue
            over = sign * (far - lv) / unit                 # percent of the expected move; below zero: stopped short
            if over >= -5:
                touched += 1
                held += over <= 5 + 1e-7
                past[(day, m, k)] = max(over, 0.0) / 100
    return held, touched, past


def my_levels(text):
    one = lambda k: re.search(r"(?:^|;)%s=([-\d.]+)" % k, text)
    got = [(n, float(one(k).group(1))) for n, k in (("ZG", "zg"), ("CW", "cw"), ("PW", "pw"), ("AG", "ag")) if one(k)]
    ranked = re.search(r"(?:^|;)R0=([^;]+)", text) or re.search(r"(?:^|;)R=([^;]*)", text)
    for side in "CP":
        hits = re.findall(r"(?:^|,)%s([\d.]+):" % side, ranked.group(1) if ranked else "")
        got += [(f"{side}{i}", float(x)) for i, x in enumerate(hits[:3], 1)]
    return [(n, x) for n, x in got if x]


def my_scale(rec, plan):
    """The saved minutes on the plan's own futures scale, when the plan froze one: levels x that ratio, and the futures' first
    trade (the saved pair multiplied, to the tick) as the open. An older plan keeps the pair as saved."""
    k = plan.get("ratio")
    if not k:
        return rec
    first = math.floor(rec["index_open"] * rec["ratio"] * 4 + 0.5) / 4
    return dict(rec, ratio=k, index_open=first / k)


def my_touch(rec, level):
    """"open" (the level is where the session opened), None (never reached), or (minute, bounce | break | stall | None)."""
    k, day_em = rec["ratio"], rec["em"] * rec["ratio"]
    lv, start, near = level * k, rec["index_open"] * k, 0.01 * day_em
    if abs(lv - start) <= near:
        return "open"
    above = lv > start
    for minute, high, low, _ in rec["bars"]:
        if (above and high >= lv - near) or (not above and low <= lv + near):
            break
    else:
        return None
    end, last = minute + 15, None
    if end >= rec.get("close_min", 390):
        return minute, None
    for t, _, _, close in rec["bars"]:
        if t <= end:
            last = close
    past = (last - lv) if above else (lv - last)
    need = 0.25 * day_em * math.sqrt(15 / rec.get("close_min", 390))
    return minute, "break" if past >= need else "bounce" if past <= -need else "stall"


def app_answer(base):
    """The app's own payloads over the same folders."""
    sys.path.insert(0, str(ROOT))
    from gexsys import marketcal
    from trackrecord.component import TrackRecordComponent
    from trackrecord.joined import AlphaLedger
    from trackrecord.occ_series import OccMirror
    from trackrecord.tradier_series import TradierTrackRecord

    def close(d):
        return datetime.combine(d, marketcal.rth_close(d), marketcal.NY)
    kw = {"is_trading_day": marketcal.is_trading_day, "session_close": close}
    recs = [("cboe", TrackRecordComponent(lambda d: {}, store_dir=base / FOLDERS["cboe"], **kw)),
            ("tradier", TradierTrackRecord(lambda d: {}, store_dir=base / FOLDERS["tradier"], occ_dir=base / FOLDERS["occ"], **kw)),
            ("occ", OccMirror(copy=None, store_dir=base / FOLDERS["occ"]))]
    recs[0][1].backtest = lambda: {}                       # the long history is tools/verify_track.py's
    a = AlphaLedger(recs, close)
    return a.payload(), a.pastes_payload()


def compare(raw, base, ledger, pastes):
    bad = []
    picks = my_pick(raw)
    theirs = {(s["session"], s["market"]): (s["source"], s["rebuilt"]) for s in ledger["sessions"]}
    bad += [f"{k}: mine {picks.get(k)}, app {theirs.get(k)}" for k in sorted(set(picks) | set(theirs)) if picks.get(k) != theirs.get(k)]
    print(f"plans picked: {len(picks)} session-markets, {sum(1 for p in picks.values() if p[0] is None)} with none")
    for key, rebuilt in (("stats", False), ("stats_rebuilt", True)):
        for m, st in ledger[key].items():
            c = my_counts(raw, picks, m, rebuilt)
            app = {"sessions": st["sessions"], "in": st["em_close"]["k"], "touched": st["walls_held"]["n"],
                   "held": st["walls_held"]["k"], "calls": st["bias"]["n"], "right": st["bias"]["k"]}
            app = {k: v or 0 for k, v in app.items()}
            if c != app:
                bad.append(f"{key} {m}: mine {c}, app {app}")
            held, touched, past = my_slips(raw, picks, m, rebuilt)
            app = (st["walls_slip"]["k"], st["walls_slip"]["n"])
            if (held, touched) != app:
                bad.append(f"{key} {m}: with a 5% slip mine {held} of {touched}, app {app[0]} of {app[1]}")
            for s in ledger["sessions"] if m == "ALL" else []:
                for k, x in (s.get("past_wall") or {}).items() if s["status"] == "graded" and s["rebuilt"] == rebuilt else []:
                    mine = past.get((s["session"], s["market"], k))
                    if (x is None) != (mine is None) or (x is not None and abs(x - mine) > 0.0011):
                        bad.append(f"{s['session']} {s['market']} {k}: past the wall by {mine} of the expected move, app {x}")
            print(f"{key} {m}: {c['in']} of {c['sessions']} closed inside, walls held {c['held']} of {c['touched']} "
                  f"({held} with a 5% slip), bias {c['right']} of {c['calls']}")
    seen, levels = set(), 0
    for p in pastes["pastes"]:
        k = (p["session"], p["market"])
        seen.add(k)
        folder, name = base / FOLDERS[picks[k][0]], f"{k[0]}_{k[1]}"
        text = (folder / "pastes" / f"{name}.txt").read_text(encoding="utf-8").strip()
        f = folder / "minutes" / f"{name}.json"
        rec = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
        swap = ROOT / "trackrecord" / "corrected_minutes" / f"{name}.json"       # sessions saved on another contract
        if rec and swap.exists():
            new = json.loads(swap.read_text(encoding="utf-8"))
            rec["bars"], rec["ratio"] = [b[:1] + b[2:] for b in new["bars"]], round(new["bars"][0][1] / rec["index_open"], 6)
        plan = json.loads((folder / "sessions" / f"{name}.json").read_text(encoding="utf-8"))["plan"]
        rec = my_scale(rec, plan) if rec else None
        ratio = rec["ratio"] if rec else plan.get("ratio")
        opened = (round(rec["index_open"], 2), math.floor(rec["index_open"] * ratio * 4 + 0.5) / 4) if rec else (None, None)
        if (p["open_index"], p["open"]) != opened:
            bad.append(f"{k}: the open, mine {opened}, app {(p['open_index'], p['open'])}")
        if p["paste"] != text or p["source"] != picks[k][0]:
            bad.append(f"{k}: another paste than the picked record's")
        mine = []
        for n, x in my_levels(text):
            t = my_touch(rec, x) if rec else None
            mine.append((n, x, math.floor(x * ratio * 4 + 0.5) / 4 if ratio else None, t))
        app = []
        for lv in p["levels"]:
            t = lv["touch"]
            app.append((lv["name"], lv["index"], lv["price"], None if t is None or t["at"] is None else "open" if t["at"] == "open"
                        else (t["at"], t["out"].get("15"))))
        levels += len(mine)
        bad += [f"{k}: mine {a}, app {b}" for a, b in zip(mine, app) if a != b]
        if len(mine) != len(app):
            bad.append(f"{k}: {len(mine)} levels, app {len(app)}")
    want = {k for k, (rec, _) in picks.items() if rec and (base / FOLDERS[rec] / "pastes" / f"{k[0]}_{k[1]}.txt").exists()}
    bad += [f"{k}: a saved paste is missing from the list" for k in sorted(want - seen)]
    print(f"pastes: {len(seen)}, {levels} levels with their futures price and first touch")
    return bad


def main():
    i = sys.argv.index("--base") + 1 if "--base" in sys.argv else 0
    base = Path(sys.argv[i]) if i else Path(os.environ.get("LOCALAPPDATA", ".")) / "gexsys"
    raw = raw_sessions(base)
    if not raw:
        print("SKIP no saved records on this PC")
        return 0
    # a session on its way through the grade while this runs would differ: read again once, then it is a real difference
    for attempt in (1, 2):
        bad = compare(raw, base, *app_answer(base))
        if not bad or attempt == 2 or datetime.now(NY) - max(newest(base)) > timedelta(minutes=2):
            break
        raw = raw_sessions(base)
    for b in bad[:20]:
        print("FAIL", b)
    print("ALL MATCH" if not bad else f"{len(bad)} DIFFERENCES")
    return bool(bad)


def newest(base):
    return [datetime.fromtimestamp(f.stat().st_mtime, NY) for d in FOLDERS.values() for f in (base / d / "sessions").glob("*.json")]


if __name__ == "__main__":
    sys.exit(main())
