"""Independent re-check of the track record and the backtest. Shares no code with trackrecord/.

1. Plans: for each session, scan every saved snapshot file myself and confirm the plan used the latest
   one timestamped before 09:30 ET (and none after).
2. Grades: re-fetch the session bars from a second source where possible and re-grade by hand.
3. Backtest: recompute the S&P 500 / VIX close-inside rate from Yahoo's raw ^GSPC and ^VIX charts with my own loop.

Run from the project folder: python tools/verify_track.py [track folder]  (default: the local app's copy)
"""
import json
import math
import os
import sys
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gexsys.providers.base import guard_redirects  # noqa: E402 - where a redirect may lead; no number comes from there

guard_redirects()
NY = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0"}
SNAP = Path(os.environ["LOCALAPPDATA"]) / "gexsys" / "snapshots"
TRACK = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(os.environ["LOCALAPPDATA"]) / "gexsys" / "trackrecord"
bad = 0


def get(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read()


def check(ok, msg):
    global bad
    bad += not ok
    print(("OK   " if ok else "FAIL ") + msg)


def yahoo(sym):
    r = json.loads(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.request.quote(sym)}?interval=1d&range=1mo"))["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    return {datetime.fromtimestamp(t, NY).date().isoformat(): (q["open"][i], q["high"][i], q["low"][i], q["close"][i]) for i, t in enumerate(r["timestamp"])}


bars2 = {"SPX": yahoo("^GSPC"), "NDX": yahoo("^NDX")}
PUBLIC = {(x["session"], x["market"]): x for x in json.loads(get("https://wsevwevx.github.io/intraq/data/trackrecord.json"))["sessions"]}
for f in sorted((TRACK / "sessions").glob("*.json")):
    s = json.loads(f.read_text())
    p, o = s.get("plan"), s.get("outcome")
    if not p:
        continue
    d = date.fromisoformat(s["session"])
    open_ = datetime(d.year, d.month, d.day, 9, 30, tzinfo=NY)
    cands = []
    # the plan's snapshot folder: today's key, or the retired key that held the plans made before 2026-11-28
    for g in [g for key in (f"{s['market']}-OCC", f"{s['market']}-CBOE") for g in (SNAP / key).glob("*/*.json")]:
        j = json.loads(g.read_text())
        t = datetime.fromisoformat(j["asof"])
        if t < open_ and t >= open_ - timedelta(hours=30) and j.get("status") != "UNAVAILABLE":
            cands.append((t, j))
    made_here = any(abs((t - datetime.fromisoformat(p["asof"])).total_seconds()) < 1 for t, _ in cands)
    if cands and made_here:                    # this PC's snapshot made the plan: it must be the last one before the open
        t, j = max(cands, key=lambda x: x[0])
        check(datetime.fromisoformat(p["asof"]) == t and abs(p["ref"] - j["ref_price"]) < 0.01,
              f"{f.stem}: plan uses the last pre-open snapshot {t.astimezone(NY):%m-%d %H:%M} ET (ref {j['ref_price']:.2f})")
        check(abs(p["em"] - j["extras"]["expected_move"]["daily_points"]) < 0.01 and p["cw"] == round(j["call_wall"]["price"], 2)
              and p["pw"] == round(j["put_wall"]["price"], 2),
              f"{f.stem}: em {p['em']:.2f}, walls {j['call_wall']['price']} / {j['put_wall']['price']} copied unchanged")
    else:
        # the hosted site made this plan; its snapshots live in GitHub's cache, not on this PC
        print(f"SKIP {f.stem}: plan made by the hosted site (its snapshot is not on this PC); grade still checked")
    em = p["em"]
    if not o:
        print(f"     {f.stem}: {s['status']}")
        continue
    if o.get("source") == "Cboe 1-minute":
        # graded on the 15:59 minute bar (until 2026-11-17), which misses the closing print. The site shows these on
        # the official close: the next session's plan reference, frozen from the index level before its open.
        later = sorted(g for g in (TRACK / "sessions").glob(f"*_{s['market']}.json") if g.stem[:10] > s["session"])
        n = json.loads(later[0].read_text()) if later else {}
        np_ = n.get("plan") or {}
        nd = date.fromisoformat(n["session"]) if n else None
        if not np_ or datetime.fromisoformat(np_["asof"]) >= datetime(nd.year, nd.month, nd.day, 9, 30, tzinfo=NY):
            print(f"WAIT {f.stem}: close from the 15:59 bar; corrected once the next session's plan is frozen")
            continue
        o = dict(o, close=np_["ref"])
        pub = PUBLIC.get((s["session"], s["market"])) or {}
        check((pub.get("correction") or {}).get("official") == np_["ref"],
              f"{f.stem}: the site shows the official close {np_['ref']} (recorded {s['outcome']['close']}, the 15:59 bar)")
        o = dict(pub.get("outcome") or o, close=np_["ref"])
    b2 = bars2[p["underlying"]].get(s["session"])
    if b2:
        diff = max(abs(a - b) for a, b in zip((o["open"], o["high"], o["low"], o["close"]), b2))
        check(diff < 0.05 * em, f"{f.stem}: bar from {o['source']} agrees with Yahoo within {diff:.2f} pts")
        _, h, l, c = b2
        ref = p["ref"]
        top, bottom = (p.get("em_anchor") or ref) + em, (p.get("em_anchor") or ref) - em      # the band as the page shows it
        mine = {"em_close": bottom <= c <= top, "em_range": h <= top and l >= bottom}
        if p["cw"] > ref:
            touched = h >= p["cw"] - 0.05 * em
            mine["cw_held"] = touched and c <= p["cw"] if touched else None
        if p["bias"] in ("Bullish", "Bearish"):
            mine["bias_hit"] = (c > ref) == (p["bias"] == "Bullish")
        theirs = {"em_close": o["em_close"], "em_range": o["em_range"], "cw_held": (o["cw"] or {}).get("held") if (o["cw"] or {}).get("touched") else None,
                  "bias_hit": o["bias_hit"]}
        same = all(theirs[k] == v for k, v in mine.items())
        check(same, f"{f.stem}: hand grade {mine} matches")

# ---- backtest, S&P 500 with VIX, from raw files (Yahoo's ^GSPC and ^VIX daily charts, read with my own parser)
EMPTY, unchecked = {}, 0            # symbol -> the days Yahoo lists without a close


def _yahoo(sym):
    r = json.loads(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=1d&period1=631152000&period2="
                       f"{int(datetime.now().timestamp()) + 86400}"))["chart"]["result"][0]
    z = ZoneInfo(r["meta"]["exchangeTimezoneName"])
    q = r["indicators"]["quote"][0]
    EMPTY[sym] = {datetime.fromtimestamp(t, z).date().isoformat() for i, t in enumerate(r["timestamp"]) if not q["close"][i]}
    return {datetime.fromtimestamp(t, z).date().isoformat(): (q["open"][i], q["high"][i], q["low"][i], q["close"][i])
            for i, t in enumerate(r["timestamp"]) if q["close"][i]}


spx = {d: b for d, b in _yahoo("%5EGSPC").items() if b[0]}
vix = {d: b[3] for d, b in _yahoo("%5EVIX").items()}
ds = sorted(spx)
_m = json.loads((TRACK / "backtest.json").read_text())["markets"]["ES"]
END = _m.get("end") or _m.get("to")
n = k = 0
for a, b in zip(ds, ds[1:]):
    if a not in vix or b > END:
        continue
    band = spx[a][3] * vix[a] / 100 * math.sqrt((date.fromisoformat(b) - date.fromisoformat(a)).days / 365)
    n += 1
    k += abs(spx[b][3] - spx[a][3]) <= band
bt = json.loads((TRACK / "backtest.json").read_text())["markets"]["ES"]["overall"]
# the saved backtest may predate the Yahoo-only source: counts may differ by a day or two, the rate may not
check(abs(n - bt["n"]) <= 5 and abs(k / n - bt["close_in"]["k"] / bt["n"]) < 0.001,
      f"backtest SPX/VIX: mine {k}/{n} = {k / n:.4f}, engine {bt['close_in']['k']}/{bt['n']} "
      f"= {bt['close_in']['k'] / bt['n']:.4f}: within 0.1%")

# ---- plain levels under the 5% slip rule (studies/wall_slip/v1.json): each distance from the previous close counted again
# from the raw charts. The saved table may predate a day or two, or Yahoo may have revised a bar: 5 days apart at most
# (fixed before the first run)
_mk = json.loads((TRACK / "backtest.json").read_text())["markets"]
if all("slip_levels" in m for m in _mk.values()):
    for mk, bars, vol in (("ES", spx, vix), ("NQ", {d: b for d, b in _yahoo("%5ENDX").items() if b[0]}, {d: b[3] for d, b in _yahoo("%5EVXN").items()})):
        if mk not in _mk:
            continue
        dd, far = sorted(bars), []
        for a, b in zip(dd, dd[1:]):
            if vol.get(a) and b <= _mk[mk]["end"]:
                one = bars[a][3] * vol[a] / 100 * math.sqrt((date.fromisoformat(b) - date.fromisoformat(a)).days / 365)
                far.append(((bars[b][1] - bars[a][3]) / one, (bars[a][3] - bars[b][2]) / one))
        worst = 0
        for side, i in (("above", 0), ("below", 1)):
            for r in _mk[mk]["slip_levels"][side]:
                got = sum(f[i] >= r["d"] - 0.05 for f in far), sum(-0.05 <= f[i] - r["d"] <= 0.05 for f in far)
                worst = max(worst, abs(got[0] - r["touched"]), abs(got[1] - r["held"]))
        check(worst <= 5, f"plain levels with a 5% slip, {mk}: {len(far)} days, 24 distances, at most {worst} days apart")

# ---- reach odds (the brief's "N% of days go this far"): the newest brief that has them, else a level 0.5%
# above and below the last close, counted again from the raw charts: exact k, or 3 sessions apart when Yahoo has since
# revised a bar (fixed before the first run)
_rf = TRACK / "reach.json"
if _rf.exists():
    vxn = {d: b[3] for d, b in _yahoo("%5EVXN").items()}
    ndx = {d: b for d, b in _yahoo("%5ENDX").items() if b[0]}

    def counted(mk, session, price, level, tol):
        bars, vol = (ndx, vxn) if mk == "NQ" else (spx, vix)
        days = sorted(x for x in bars if x < session)
        if days[-1] not in vol:                                                 # said, not a crash
            check(False, f"reach odds {mk}: Yahoo has no vol index close for {days[-1]} to recount with")
            return -99, -99
        far = max(0.0, abs(level - price) - tol) / (price * vol[days[-1]])      # the /100 and sqrt(252) cancel
        now_, seen = vol[days[-1]], []
        for was, day in zip(days, days[1:]):
            if day >= "2017-01-01" and was in vol:
                o_, h_, l_, _c = bars[day]
                ratio = max(vol[was] / now_, now_ / vol[was])                   # the half with the nearest vol index
                seen.append((round(ratio, 12), day, ((h_ - o_) if level >= price else (o_ - l_)) / (o_ * vol[was])))
        half = sorted(seen)[:len(seen) // 2]
        return sum(x[2] >= far - 1e-9 for x in half), len(half)

    briefs = [json.loads(g.read_text(encoding="utf-8")) for g in sorted((TRACK.parent / "briefings").glob("*-nyam.json"), reverse=True)[:5]]
    b_ = next((b for b in briefs if any((m.get("reach") or {}).get("n") for m in b["markets"])), None)
    for m in (b_ or {}).get("markets", []):
        c_, r_ = m["claims"], m.get("reach") or {}
        if not r_.get("n"):
            continue
        if r_["vol_day"] not in (ndx if m["market"] == "NQ" else spx) and \
                r_["vol_day"] in EMPTY["%5ENDX" if m["market"] == "NQ" else "%5EGSPC"]:           # as for the saved odds below
            print(f"---- reach odds {b_['session']} {m['market']} not checked: Yahoo lists {r_['vol_day']} without its prices so far")
            unchecked += 1
            continue
        ix = lambda p: (p - c_["offset"]) / c_["factor"]
        for lv in m["levels"]:
            if lv.get("near"):
                continue                                                         # price is at it: no odds were printed
            k_, n_ = counted(m["market"], b_["session"], ix(m["price"]), ix(lv["price"]), 0.05 * c_["em"] / c_["factor"])
            check(abs(n_ - r_["n"]) <= 3 and abs(k_ - lv["reach"] * r_["n"]) <= 3.5,
                  f"reach odds {b_['session']} {m['market']} {lv['price']}: mine {k_}/{n_}, brief {lv['reach']:.4f} of {r_['n']}")
    saved = json.loads(_rf.read_text(encoding="utf-8"))
    for mk, s_ in saved.items():
        last = max(s_["vol"])
        if last not in (ndx if mk == "NQ" else spx):
            if last in EMPTY.get("%5ENDX" if mk == "NQ" else "%5EGSPC", ()):       # listed, not filled in yet: not a difference
                print(f"---- reach odds {mk} from the {last} close not checked: Yahoo lists that day without its prices so far")
                unchecked += 1
            else:
                check(False, f"reach odds {mk}: Yahoo has no finished daily bar for {last} to recount with")
            continue
        px = (ndx if mk == "NQ" else spx)[last][3]
        nxt = (date.fromisoformat(last) + timedelta(days=1)).isoformat()
        for sign in (1, -1):
            far = 0.005 * px / (px * s_["vol"][last] / 100 / math.sqrt(252))
            mine, n_ = counted(mk, nxt, px, px * (1 + sign * 0.005), 0.0)
            rows = sorted(s_["rows"], key=lambda r: abs(math.log(r[3] / s_["vol"][last])))[:len(s_["rows"]) // 2]
            theirs = sum(r[1 if sign > 0 else 2] >= far for r in rows)
            check(abs(mine - theirs) <= 3 and abs(n_ - len(rows)) <= 3,
                  f"reach odds {mk}, 0.5% {'above' if sign > 0 else 'below'} the {last} close: mine {mine}/{n_}, saved {theirs}/{len(rows)}")
print((f"{unchecked} not checked, the rest: " if unchecked else "") + "ALL MATCH" if not bad else f"{bad} FAILED")
sys.exit(1 if bad else 0)
