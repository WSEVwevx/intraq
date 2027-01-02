"""Every INTRAQ check in one run: python tools/check.py  (from the project folder; several minutes)

  tests      the unit and integration tests
  pyflakes   unused names, undefined names
  vulture    dead code
  pricing    every pricing formula against finite differences and identities
  math       live levels re-derived from the raw OCC + Yahoo data with independent code
  basis      the futures contract, its carry model and the measured basis recounted with independent code from the
             same raw Yahoo bars (tools/verify_basis.py)
  smile      the smile path (occ+lse) re-derived with independent code: live OCC + Yahoo, LSE rows from a known smile
  audit      live data, levels and the TradingView paste end to end, NQ and ES
  smile-saved  the same recount on the newest session's own LSE trades as this PC saved them (local; SKIP without them)
  track      every track-record plan and grade re-derived by hand; the backtest recounted from raw files
  alpha      the joined Alpha Ledger recounted from the records' own files (tools/verify_alpha.py)
  edge       the Edge tests' tables judged again from the raw records, every real and random level, and first on made-up
             sessions with enough touches (tools/verify_edge.py; without a record on this PC those only)
  livevol    the live path recounted from the option trades the app's stream saved, newest day (tools/verify_livevol.py)
  tradier    the newest Tradier session pass recounted with independent code (tools/verify_tradier.py); when it is
             older than the current rules, the newest saved session replayed on today's code and recounted
             (tools/replay_recount.py, its first and last pass)
  greeks     vanna, charm, the charm clock and the reaction counts, from Tradier's saved answers and the saved candles and
             levels (tools/verify_greeks.py); without a pass on today's rules, the newest saved session replayed
  em         the session's expected move: the median recounted, its middle pass priced again (tools/verify_em.py)
  quant      the Quant tab's panels re-derived from this PC's saved Quant files (tools/verify_quant.py)
  heatmap    every Heatmap column this PC made checked against the snapshot it comes from (tools/verify_heatmap.py)
  agree      every page, paste and brief shows the Cockpit's levels, and every touch, hold and bias count is the one the Alpha Ledger's
             sessions give (tools/verify_agree.py)
  ledger     every levels-ledger row this PC wrote re-counted from the snapshot it names (tools/verify_ledger.py)
  bias       the Daily Bias, live and every snapshot of the last 3 days, recounted with independent code
             (tools/verify_bias.py)
  gauges     the Cockpit gauges recounted from the live answer, against the page's own code run in node
             (tools/verify_gauges.py)
  ghosts     the Cockpit's "Today against the sessions before" counted again from the saved plans and minutes, against the
             server's answer and the page's own code run in node (tools/verify_ghosts.py; SKIP without saved sessions)
  zerocauses what zero gamma hangs on, counted again from Tradier's saved answers and the written formula (tools/verify_zero_causes.py);
             SKIP without the app
  bands      the newest level-band row per market redrawn with independent code (tools/verify_bands.py); with no
             bands-v2 row the app made on today's code, the newest saved session's last pass, replayed and recounted
  registered the registered studies' rules against the verifier's own code, on made-up sessions
             (tools/verify_registered.py)
  heavy      the trial of the heavy lines: the rule on made-up days, every closed day on this PC, the test's draws
             (tools/verify_heavy.py)
  holders    who sold a heavy line: the six funds' own lists and the naming rule, on made-up cases and on this PC's own
             (tools/verify_holders.py)
  orderbook  level 2 in Director recounted from moomoo's answer as it came; SKIP without a login (tools/verify_order_book.py)
  auction    the Cockpit's Auction view recounted from the futures' minutes and saved trades (tools/verify_auction.py)
  tandem     the Cockpit's Tandem view: CVD, SMT marks and the shares of the expected move, on every saved day and as the app has them now
             (tools/verify_tandem.py)
  orderflow  who bought and who sold recounted from the saved option trades (tools/verify_order_flow.py)
  bubbles    what traded at each level and what became of the orders there, recounted from the saved trades and the looks the app kept
             (tools/verify_level_bubbles.py)
  liveprice  the live futures price of the newest recorded session, recounted from Tradier's saved trades and the
             snapshots, and its miss against the futures' own bars (tools/verify_live_price.py)
  site       the hosted website's data files: present, filled in, and recent

--quick skips the live checks (math, basis, smile, audit, track, heatmap, bias, gauges, ghosts, bands, site). Exits 1 if anything failed.
--only=a,b runs only the named steps (the app's math check runs each recount step this way: gexpro/mathcheck.py).
--local keeps every part off the hosts this computer never asks (LOCAL_OFF, added to GEX_OFF_HOSTS: feeds/hostswitch.py),
as START.bat does; the hosted site and GitHub still ask them.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))      # the project's packages, for the market calendar
from gexsys import marketcal  # noqa: E402

LOCAL_OFF = ("api.nasdaq.com", "cboe.com")          # as START.bat: this PC never asks Cboe (any subdomain)


def local_env(env: dict) -> dict:
    """env with LOCAL_OFF added to GEX_OFF_HOSTS (the parts run as child processes and inherit it)."""
    have = [h for h in env.get("GEX_OFF_HOSTS", "").split(",") if h.strip()]
    return dict(env, GEX_OFF_HOSTS=",".join(have + [h for h in LOCAL_OFF if h not in have]))

ROOT = Path(__file__).resolve().parent.parent
PACKAGES = ["gexsys", "feeds", "briefings", "trackrecord", "gexpro"]
SITE = "https://wsevwevx.github.io/intraq/data/"


def run(args: list[str], ok_text: str | None = None) -> tuple[bool, str]:
    p = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (p.stdout + p.stderr).strip()
    ok = p.returncode == 0 and (ok_text is None or ok_text in out)
    return ok, out


def futures_open(now: datetime) -> bool:
    """Futures trading now (Globex, holidays and early closes included), from the market calendar. Defect 26: this
    step had its own weekday rule, which called Thanksgiving and other holidays open."""
    return marketcal.session_state(now) in ("RTH", "ETH")


def paste_line(w: dict, now: datetime) -> tuple[bool, str]:
    """One market's TradingView paste while the futures trade: a new one within the hour. Since 2 Dec 2026 the OCC
    estimate is pasted like any calculation (gexsys/service.py _maybe_publish), so there is no hold to excuse."""
    pub = w.get("published") or {}
    at = pub.get("published_at")
    p_h = (now - datetime.fromisoformat(at)).total_seconds() / 3600 if at else 99
    good = p_h < 1
    return good, f"{'OK  ' if good else 'FAIL'} paste {w['market']}: slot {pub.get('slot_et')} ET, published {p_h:.1f} h ago"


def site() -> tuple[bool, str]:
    lines, ok = [], True

    def get(name):
        with urllib.request.urlopen(urllib.request.Request(f"{SITE}{name}?t={int(time.time())}", headers={"User-Agent": "Mozilla/5.0 (INTRAQ check)"}), timeout=30) as r:
            return json.loads(r.read())

    try:
        all_ = get("all.json")
        # the build chain runs every 3-6 min while futures trade (Sun 18:00 - Fri 17:00 ET), hourly otherwise
        open_ = futures_open(datetime.now(timezone.utc))
        built_min = (datetime.now(timezone.utc) - datetime.fromisoformat(all_["now"])).total_seconds() / 60
        good = built_min < (30 if open_ else 120)
        ok &= good
        lines.append(f"{'OK  ' if good else 'FAIL'} site rebuilt {built_min:.0f} min ago (futures {'open' if open_ else 'closed'})")
        # TradingView's input holds 40,960 characters (4,096 until August 2025), and the NQ + ES paste is one input
        with urllib.request.urlopen(urllib.request.Request(f"{SITE}pine-published.txt?t={int(time.time())}", headers={"User-Agent": "Mozilla/5.0 (INTRAQ check)"}), timeout=30) as r:
            paste = r.read().decode("utf-8")
        good = 0 < len(paste) <= 8000
        ok &= good
        lines.append(f"{'OK  ' if good else 'FAIL'} TradingView paste {len(paste)} characters (its input holds 40,960)")
        for w in all_["workers"]:
            asof = datetime.fromisoformat(w["result"]["summary"]["asof"])
            age_h = (datetime.now(timezone.utc) - asof).total_seconds() / 3600
            good = age_h < 3
            ok &= good
            lines.append(f"{'OK  ' if good else 'FAIL'} levels {w['market']}: {age_h:.1f} h old")
            # the paste people copy: a new one every 30 minutes (plus 09:45) while the futures trade
            if marketcal.session_state(datetime.now(timezone.utc)) in ("RTH", "ETH"):
                good, line = paste_line(w, datetime.now(timezone.utc))
                ok &= good
                lines.append(line)
        checks = {"quotes.json": lambda d: len(d["quotes"]), "screener.json": lambda d: len(d["stocks"]),
                  "news.json": lambda d: len(d.get("events") or d.get("items") or d) if d else 0,
                  "trackrecord.json": lambda d: 1 if d else 0, "alpha-ledger.json": lambda d: len(d["sessions"]),
                  "alpha-pastes.json": lambda d: len(d["pastes"]), "sources.json": lambda d: len(d["sources"])}
        for m in ("NQ", "ES"):
            checks[f"heatmap-{m}-5m.json"] = lambda d: len(d["candles"]) and len(d["columns"])
        for name, count in checks.items():
            n = count(get(name))
            ok &= n > 0
            lines.append(f"{'OK  ' if n > 0 else 'FAIL'} {name}: {n}")
        for r in get("sources.json")["sources"]:             # the Data health page: any source the last build saw failing
            if r["status"] in ("down", "failing"):
                ok = False
                lines.append(f"FAIL source {r['name']}: {r.get('error')}")
    except Exception as e:
        return False, f"FAIL could not read the hosted site: {e}"
    return ok, "\n".join(lines)


def livevol():
    """The live recount on the newest day the app's stream saved, one minute in 30 plus the last (notes: v1 prompt
    section 2). No saved day yet is a SKIP (None), never a pass."""
    sys.path.insert(0, str(ROOT))
    from gexsys.providers import lse
    days = sorted(p for p in (lse.default_cache_dir() / "stream").glob("????-??-??") if any(p.glob("*.json.gz")))
    if not days:
        return None, f"SKIP no saved stream minutes in {lse.default_cache_dir() / 'stream'}"
    return run(["tools/verify_livevol.py", days[-1].name, "--every", "30"], "ALL MATCH at every one")


def tradier():
    """The independent recount of the newest Tradier session pass on this PC (tools/verify_tradier.py), else of the
    newest saved session replayed on the current code (tools/replay_recount.py). No Tradier data here (GitHub, a PC
    without the key) is a SKIP, never a pass."""
    base = Path("//localhost/C$/Users/justf/AppData/Local/gexsys")
    if os.environ.get("GITHUB_ACTIONS") or not (base / "tradier_raw").is_dir():
        return None, "SKIP no Tradier responses saved on this PC"
    ok, out = run(["tools/verify_tradier.py", "--base", str(base)], "ALL MATCH")
    if not ok and "NOTHING TO CHECK" in out and "MISMATCH" not in out:      # every market skipped: a SKIP, never a pass
        # the newest live pass predates the current rules (or there is none): the newest saved session day, its first
        # and last pass, made by the current code from the saved responses and recounted (owner, 13 Dec 2026: the
        # recount had not run for 5 days, after the key was refused for 3 sessions)
        skipped = " | ".join(l for l in out.splitlines() if l.startswith("SKIP"))
        rok, rout = run(["tools/replay_recount.py", "--every", "1000", "--base", str(base)], "ALL MATCH")
        if "NOTHING TO CHECK" in rout and "MISMATCH" not in rout:
            return None, "SKIP " + skipped
        ok, out = rok, f"live pass: {skipped}\nreplayed on the current code:\n{rout}"
    # SPXW trades overnight, so ES's levels are new ones all night: the newest saved day's first and last night pass
    # too (23 Dec 2026: only session passes had been recounted, and SPY's strikes were misplaced before the open)
    nok, nout = run(["tools/replay_recount.py", "--market", "ES", "--night", "--every", "1000", "--base", str(base)], "ALL MATCH")
    if not nok and "NOTHING TO CHECK" in nout and "MISMATCH" not in nout:
        nok = True
    return ok and nok, f"{out}\novernight, replayed on the current code:\n{nout}"


def greeks():
    """Vanna, charm, the charm clock and the reaction counts recounted (tools/verify_greeks.py), on this PC's data. Without a pass made
    on the current rules the newest saved session's first and last pass, replayed on today's code. No Tradier data here is a SKIP."""
    base = Path("//localhost/C$/Users/justf/AppData/Local/gexsys")
    if os.environ.get("GITHUB_ACTIONS") or not (base / "tradier_raw").is_dir():
        return None, "SKIP no Tradier responses saved on this PC"
    ok, out = run(["tools/verify_greeks.py", "--base", str(base)], "ALL MATCH")
    if not ok and "NOTHING TO CHECK" in out and "MISMATCH" not in out:
        rok, rout = run(["tools/replay_recount.py", "--check", "greeks", "--every", "1000", "--base", str(base)], "ALL MATCH")
        if "NOTHING TO CHECK" in rout and "MISMATCH" not in rout:
            return None, "SKIP " + " | ".join(l for l in out.splitlines() if l.startswith("SKIP"))
        ok, out = rok, f"{out}\nreplayed on the current code:\n{rout}"
    return ok, out


def quant():
    """The Quant tab re-derived from this PC's saved Quant files with independent code (tools/verify_quant.py). No
    saved files (GitHub, a fresh install) is a SKIP, never a pass."""
    ok, out = run(["tools/verify_quant.py"], "ALL MATCH")
    if out.strip().splitlines()[-1:] and out.strip().splitlines()[-1].startswith("SKIP"):
        return None, out.strip().splitlines()[-1]
    return ok, out


def heatmap():
    """The Heatmap's columns against this PC's snapshots (tools/verify_heatmap.py). The app not running (GitHub, this
    PC before START.bat) is a SKIP, never a pass."""
    ok, out = run(["tools/verify_heatmap.py"], "ALL MATCH")
    if out.strip().splitlines()[-1:] and out.strip().splitlines()[-1].startswith("SKIP"):
        return None, out.strip().splitlines()[-1]
    return ok, out


def ledger():
    """The levels ledger re-counted from the snapshots its rows name (tools/verify_ledger.py), on this PC's data folder
    (the UNC path, as for tradier: this app's own folder). No ledger here (GitHub, a fresh install) is a SKIP."""
    base = Path("//localhost/C$/Users/justf/AppData/Local/gexsys")
    if os.environ.get("GITHUB_ACTIONS") or not (base / "ledger").is_dir():
        return None, "SKIP no levels ledger on this PC yet"
    return run(["tools/verify_ledger.py", "--root", str(base)], "ALL MATCH")


def smile_saved():
    """The estimate's vols from the LSE trades this PC saved, for a session LSE never published (21 Dec 2026)."""
    base = Path("//localhost/C$/Users/justf/AppData/Local/gexsys")
    if os.environ.get("GITHUB_ACTIONS") or not (base / "lse" / "stream").is_dir():
        return None, "SKIP no saved LSE trades on this PC"
    return skippable(["tools/verify_smile.py", "saved", "--base", str(base)], "ALL MATCH")


def em():
    """The session's expected move recounted from the previous session's saved Tradier answers (tools/verify_em.py)."""
    base = Path("//localhost/C$/Users/justf/AppData/Local/gexsys")
    if os.environ.get("GITHUB_ACTIONS") or not (base / "tradier_raw").is_dir():
        return None, "SKIP no Tradier responses saved on this PC"
    ok, out = run(["tools/verify_em.py", "--base", str(base)], "ALL MATCH")
    return (None, "SKIP " + out) if not ok and "NOTHING TO CHECK" in out else (ok, out)


def zerocauses():
    """What zero gamma hangs on, recounted (tools/verify_zero_causes.py). The answers name their pass; its raw data is in this app's own
    folder (the UNC path, as for the ledger)."""
    base = Path("//localhost/C$/Users/justf/AppData/Local/gexsys")
    where = ["--base", str(base)] if not os.environ.get("GITHUB_ACTIONS") and base.is_dir() else []
    return skippable(["tools/verify_zero_causes.py", *where], "ALL MATCH")


def bands():
    """The level bands recounted (tools/verify_bands.py): the newest bands-v4 row of each market, rebuilt from the saved
    Tradier answers; when no row can be (none yet, or made by older code), the newest saved session's last pass,
    replayed on today's code with its first pass before it (the ETF ratios). No Tradier data here is a SKIP."""
    base = Path("//localhost/C$/Users/justf/AppData/Local/gexsys")
    if os.environ.get("GITHUB_ACTIONS") or not (base / "tradier_raw").is_dir():
        return None, "SKIP no Tradier responses saved on this PC"
    ok, out = run(["tools/verify_bands.py", "--root", str(base)], "ALL MATCH")
    if out.strip().splitlines()[-1:] and out.strip().splitlines()[-1].startswith("SKIP"):
        skipped = " | ".join(l for l in out.splitlines() if l.startswith("SKIP"))
        rok, rout = run(["tools/verify_bands.py", "--root", str(base), "--replay", "newest", "--at", "last",
                         "--every", "1000"], "ALL MATCH")
        if rout.strip().splitlines()[-1:] and rout.strip().splitlines()[-1].startswith("SKIP"):
            return None, "SKIP " + skipped
        return rok, f"live rows: {skipped}\nreplayed on the current code:\n{rout}"
    return ok, out


def skippable(args: list, want: str):
    """A recount whose last line starts with SKIP (no app, no saved data, no node) is a SKIP, never a pass."""
    ok, out = run(args, want)
    if out.strip().splitlines()[-1:] and out.strip().splitlines()[-1].startswith("SKIP"):
        return None, out.strip().splitlines()[-1]
    return ok, out


def main() -> int:
    sys.stdout.reconfigure(errors="replace")          # a failure message with an unusual character must still print
    if {"-h", "--help"} & set(sys.argv[1:]):
        print(__doc__)
        return 0
    odd = [a for a in sys.argv[1:] if a not in ("--quick", "--local") and not a.startswith("--only=")]
    if odd:                                           # a slip of the pen must not start the whole run
        print("FAILED: no such option: " + ", ".join(odd) + " (--help lists them)")
        return 1
    quick = "--quick" in sys.argv
    if "--local" in sys.argv:
        os.environ.update(local_env(dict(os.environ)))
    steps = [("tests", lambda: run(["tools/run_tests.py"])),
             ("pyflakes", lambda: run(["-m", "pyflakes", *PACKAGES, "tests", "tools"])),
             ("vulture", lambda: run(["-m", "vulture", *PACKAGES, "--min-confidence", "80"])),
             ("pricing", lambda: run(["tools/pricing_stress.py"], "ALL PRICING CHECKS PASS"))]
    if not quick:
        steps += [("math", lambda: run(["tools/verify_math.py"], "ALL MATCH")),
                  ("basis", lambda: run(["tools/verify_basis.py"], "ALL MATCH")),
                  ("smile", lambda: run(["tools/verify_smile.py", "synthetic"], "ALL MATCH")),
                  ("smile-saved", smile_saved),
                  ("audit", lambda: run(["-m", "gexsys", "audit"], "0 failed")),
                  ("track", lambda: run(["tools/verify_track.py"], "ALL MATCH")),
                  ("alpha", lambda: skippable(["tools/verify_alpha.py"], "ALL MATCH")),
                  ("edge", lambda: run(["tools/verify_edge.py"], "ALL MATCH")),
                  ("livevol", livevol),
                  ("tradier", tradier),
                  ("greeks", greeks),
                  ("em", em),
                  ("quant", quant),
                  ("heatmap", heatmap),
                  ("agree", lambda: skippable(["tools/verify_agree.py"], "ALL MATCH")),
                  ("ledger", ledger),
                  ("bias", lambda: skippable(["tools/verify_bias.py"], "ALL MATCH")),
                  ("gauges", lambda: skippable(["tools/verify_gauges.py"], "ALL MATCH")),
                  ("ghosts", lambda: skippable(["tools/verify_ghosts.py"], "ALL MATCH")),
                  ("zerocauses", zerocauses),
                  ("bands", bands),
                  ("registered", lambda: run(["tools/verify_registered.py"], "ALL MATCH")),
                  ("heavy", lambda: run(["tools/verify_heavy.py"], "ALL MATCH")),
                  ("holders", lambda: run(["tools/verify_holders.py"], "ALL MATCH")),
                  ("orderbook", lambda: skippable(["tools/verify_order_book.py"], "ALL MATCH")),
                  ("auction", lambda: skippable(["tools/verify_auction.py"], "ALL MATCH")),
                  ("tandem", lambda: skippable(["tools/verify_tandem.py"], "ALL MATCH")),
                  ("orderflow", lambda: skippable(["tools/verify_order_flow.py"], "ALL MATCH")),
                  ("bubbles", lambda: skippable(["tools/verify_level_bubbles.py"], "ALL MATCH")),
                  ("liveprice", lambda: skippable(["tools/verify_live_price.py"], "ALL MATCH")),
                  ("site", site)]
    only = next((a.split("=", 1)[1].split(",") for a in sys.argv if a.startswith("--only=")), None)
    if only:
        unknown = [n for n in only if n not in {name for name, _ in steps}]
        if unknown:
            print("FAILED: no such step: " + ", ".join(unknown) + (" (--quick drops the live steps)" if quick else ""))
            return 1
        steps = [s for s in steps if s[0] in only]
    failed, skipped = [], []
    for name, fn in steps:
        t = time.time()
        ok, out = fn()
        tail = "\n".join(out.splitlines()[-4 if ok else -40:])
        print(f"\n=== {name}: {'SKIP' if ok is None else 'PASS' if ok else 'FAIL'} ({time.time() - t:.0f}s)\n{tail}")
        if ok is None:
            skipped.append(name)
        elif not ok:
            failed.append(name)
        if name == "audit" and ok and "[FAIL]" in out:
            failed.append(name)
    print("\n" + ("ALL CHECKS PASS" if not failed else "FAILED: " + ", ".join(failed))
          + (f" (skipped, not passed: {', '.join(skipped)})" if skipped else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
