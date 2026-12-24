"""The "Recounted" chip on the Levels page (gexpro/passcheck.py; Phase 5 item 1, the owner's yes at STOP 2, 19 Dec 2026):
the newest Tradier pass of each market recounted by tools/verify_tradier.py in its own process, every 5 minutes at
most, day and night, the result kept beside the snapshots, a Data health row, and a chip that names the pass it checked."""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from gexpro import passcheck as pc
from gexsys import marketcal

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "dashboard" / "assets" / "app.js").read_text(encoding="utf-8")
DAY = date(2026, 12, 18)                                   # a full trading day (a Friday)
OPEN, CLOSE = marketcal.rth_open_dt(DAY), marketcal.rth_close_dt(DAY)
PASS = "2026-12-18T20:59:37.956041+00:00"


def report(market="NQ", fail=None, checks=5, skip=False, end=None):
    """verify_tradier.py's own report for one market, in its exact line formats."""
    if skip:
        return f"SKIP {market}: the newest session pass, {PASS}, was saved before the rules of ...; the next pass is checked\nNOTHING TO CHECK\n"
    names = ["reference", "call_wall", "put_wall", "net", "zero_gamma"][:checks]
    lines = [f"{market} pass {PASS} (3100 contracts, 12 borrowed IVs)"]
    lines += [f"  {'FAIL' if n == fail else 'OK  '} {n}: app 1 recount {2 if n == fail else 1}" for n in names]
    lines.append(end or ("1 MISMATCH(ES)" if fail else "ALL MATCH"))
    return "\n".join(lines) + "\n"


class Parse(unittest.TestCase):
    def test_a_match_names_its_pass(self):
        r = pc.parse("NQ", 0, report())
        self.assertEqual((r["verdict"], r["pass"], len(r["checks"])), ("match", PASS, 5))

    def test_a_sixth_check_is_still_a_match(self):
        # 23 Dec 2026: the regime line made it six of exactly five, so every recount would have said "did not finish"
        out = report().replace("ALL MATCH", "  OK   regime: app POSITIVE at 48.0% recount POSITIVE at 48.0%\nALL MATCH")
        r = pc.parse("NQ", 0, out)
        self.assertEqual((r["verdict"], len(r["checks"]), r["summary"]), ("match", 6, "6 of 6 within tolerance"))
        self.assertEqual(pc.parse("NQ", 0, out.replace("  OK   net: app 1 recount 1\n", ""))["verdict"], "did not finish")

    def test_a_failed_check_is_a_mismatch_with_its_line(self):
        r = pc.parse("ES", 1, report("ES", fail="zero_gamma"))
        self.assertEqual(r["verdict"], "mismatch")
        self.assertIn("FAIL zero_gamma", r["summary"])

    def test_a_skip_is_never_a_match(self):
        r = pc.parse("NQ", 0, report(skip=True))
        self.assertEqual((r["verdict"], r["pass"]), ("skipped", None))

    def test_an_error_or_a_short_report_did_not_finish(self):
        self.assertEqual(pc.parse("NQ", 1, f"FAIL NQ {PASS}: LookupError: no quotes call\n1 MISMATCH(ES)\n")["verdict"], "did not finish")
        self.assertEqual(pc.parse("NQ", 0, report(checks=3, end="ALL MATCH"))["verdict"], "did not finish")
        self.assertEqual(pc.parse("NQ", -1, "stopped after 180 s\n")["summary"], "stopped after 180 s")
        self.assertEqual(pc.parse("NQ", 0, "")["verdict"], "did not finish")
        self.assertEqual(pc.parse("NQ", 1, report())["verdict"], "did not finish")       # all OK but a failing exit

    def test_the_other_markets_lines_are_not_read(self):
        self.assertEqual(pc.parse("NQ", 0, report("ES"))["verdict"], "did not finish")


class Newest(unittest.TestCase):
    def test_the_newest_saved_file_marks_a_new_pass(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t)
            for day, names in (("20261217", ["155930_1.json"]), ("20261218", ["093040_1.json", "155937_1.json", "155937_1.chain.json"])):
                (f / day).mkdir()
                for n in names:
                    (f / day / n).write_text("{}")
            (f / "notes").mkdir()                        # not a day folder
            self.assertEqual(pc.newest(f), "20261218/155937_1.json")
            self.assertIsNone(pc.newest(f / "missing"))


class Runner(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.now = OPEN + timedelta(hours=1)
        self.calls = []
        self.out = {"NQ": (0, report("NQ")), "ES": (1, report("ES", fail="net"))}
        for m in ("NQ", "ES"):
            self.save(m, "103000_1.json")

    def tearDown(self):
        self.tmp.cleanup()

    def save(self, m, name, day="20261218"):
        d = self.base / "snapshots" / f"{m}-TRADIER" / day
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text("{}")

    def make(self):
        def run(m):
            self.calls.append(m)
            return self.out[m]
        return pc.PassCheck(self.base, run=run, clock=lambda: self.now)

    def test_each_market_once_then_only_for_a_new_pass_and_five_minutes_on(self):
        p = self.make()
        self.assertEqual(p.tick(), ["NQ", "ES"])
        self.assertEqual((p.last["NQ"]["verdict"], p.last["ES"]["verdict"]), ("match", "mismatch"))
        self.now += timedelta(minutes=10)
        self.assertEqual(p.tick(), [])                                # nothing new saved
        self.save("NQ", "103100_1.json")
        self.now += timedelta(seconds=30)
        self.assertEqual(p.tick(), ["NQ"])
        self.save("NQ", "103200_1.json")
        self.now += timedelta(minutes=4)
        self.assertEqual(p.tick(), [])                                # within EVERY of the last NQ recount
        self.now += timedelta(minutes=1)
        self.assertEqual(p.tick(), ["NQ"])
        self.assertEqual(self.calls, ["NQ", "ES", "NQ", "NQ"])

    def test_kept_across_a_restart(self):
        p = self.make()
        p.tick()
        q = self.make()
        self.assertEqual(q.last["NQ"]["pass"], PASS)
        self.assertEqual(q.last["ES"]["verdict"], "mismatch")
        self.assertEqual([h["m"] for h in q.history], ["NQ", "ES"])
        self.assertEqual(q.tick(), [])                                # the same passes are not recounted again

    def test_a_recount_that_cannot_start_is_a_result(self):
        p = pc.PassCheck(self.base, run=lambda m: (_ for _ in ()).throw(OSError("no python")), clock=lambda: self.now)
        p.tick()
        self.assertEqual(p.last["NQ"]["verdict"], "did not finish")
        self.assertIn("no python", p.last["NQ"]["summary"])
        self.assertIsNone(p.running)

    def test_an_evening_pass_is_recounted_too(self):
        # ES's overnight net gamma was often 5% off, at times by more than half, until 23 Dec 2026 while only the cash session was recounted
        p = self.make()
        p.tick()
        self.now = CLOSE + timedelta(hours=5)
        self.save("ES", "210000_1.json")
        self.assertEqual(p.tick(), ["ES"])
        self.now += timedelta(days=1)                                 # Saturday: nothing new, nothing run
        self.assertEqual(p.tick(), [])

    def test_the_history_is_capped(self):
        p = self.make()
        p.history = [{"m": "NQ", "pass": PASS, "verdict": "match", "ran": self.now.isoformat()}] * pc.KEEP
        p.tick()
        self.assertEqual(len(p.history), pc.KEEP)

    def test_the_route_and_the_data_health_row(self):
        p = self.make()
        self.assertEqual(p.sources()[0]["last_ok"], None)
        p.tick()
        code, body = p.routes()["/api/passcheck"]({})
        self.assertEqual((code, body["every_min"], sorted(body["markets"])), (200, 5, ["ES", "NQ"]))
        row = p.sources()[0]
        self.assertIn("ES pass of Fri 18 Dec 3:59:37 PM ET: FAIL net", row["error"])
        self.assertEqual(row["last_ok"], p.last["NQ"]["ran"])
        self.assertIn("every 5 minutes at most, day and night", row["detail"])
        self.assertIsNone(row["note"])
        self.assertEqual(p.build_static(None, None), {})

    def test_a_skip_keeps_the_last_match_and_is_noted(self):
        p = self.make()
        p.tick()
        first = p.last["NQ"]["ran"]
        self.out["NQ"] = (0, report("NQ", skip=True))
        self.save("NQ", "103100_1.json")
        self.now += timedelta(minutes=6)
        p.tick()
        row = p.sources()[0]
        self.assertEqual(row["last_ok"], first)
        self.assertIn("NQ skipped", row["note"])


class Process(unittest.TestCase):
    def test_the_independent_tool_in_its_own_process_below_normal_priority(self):
        seen = {}

        class P:
            returncode = 0

            def __init__(self, args, **kw):
                seen.update(args=args, **kw)

            def communicate(self, timeout=None):
                seen["timeout"] = timeout
                return report().encode(), None

        with mock.patch.object(pc.subprocess, "Popen", P):
            code, out = pc.PassCheck(Path("C:/data"))._subprocess("NQ")
        self.assertEqual(code, 0)
        self.assertEqual(Path(seen["args"][1]).relative_to(ROOT).as_posix(), "tools/verify_tradier.py")
        self.assertEqual(seen["args"][2:], ["--market", "NQ", "--night", "--base", str(Path("C:/data"))])
        self.assertEqual(seen["env"]["GEX_TRADIER"], "0")
        self.assertEqual(seen["timeout"], pc.TIMEOUT)
        self.assertTrue(seen["creationflags"] & pc.LOW == pc.LOW)

    def test_wired_only_where_tradier_runs_and_on_data_health(self):
        src = (ROOT / "gexpro" / "components.py").read_text(encoding="utf-8")
        self.assertIn("pc = [PassCheck(base=tradier_root(gex.configs))] if tradier_series_on() else []", src)
        self.assertRegex(src, r"quant, math, \*pc,\s+AboutComponent\(\), HealthComponent\(\[.*quant, math, \*pc\]\)\]")


def chips(cases, static=False):
    """pcChip(m, s) run in node on (pc, market, summary) cases, with the page's own helpers."""
    fn = re.search(r"^function pcChip\(m, s\)\{.*?^\}$", JS, re.M | re.S).group(0)
    tm = re.search(r"^const tmET = ms => \{.*?^\};$", JS, re.M | re.S).group(0)
    helpers = [re.search(r"^const %s = .*$" % n, JS, re.M).group(0) for n in ("esc", "ET", "etDay")]
    src = "\n".join([*helpers, tm, f"const STATIC = {json.dumps(static)}; let pc = null;", fn,
                     f"console.log(JSON.stringify({json.dumps(cases)}.map(([p, m, s]) => {{ pc = p; return pcChip(m, s); }})))"])
    return json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Chip(unittest.TestCase):
    S = {"chain": "tradier", "asof": PASS}

    def res(self, verdict="match", when=PASS, summary=""):
        return {"markets": {"NQ": {"verdict": verdict, "pass": when, "summary": summary}}, "every_min": 5}

    def test_a_match_and_a_mismatch_name_the_pass(self):
        ok, bad = chips([[self.res(), "NQ", self.S], [self.res("mismatch", summary="FAIL net"), "NQ", self.S]])
        self.assertRegex(ok, r'Recounted <b class="c-good">.*3:59 PM ET: match</b>')     # the OK dot's colour
        self.assertIn("3:59:37 PM ET", ok)                            # the tip names the pass to the second
        self.assertRegex(bad, r'Recount <b class="c-warn">.*3:59 PM ET: mismatch, see Data health</b>')
        self.assertIn("Differences: FAIL net", bad)

    def test_nothing_unless_it_is_this_sessions_pass_at_or_before_the_levels(self):
        later = "2026-12-18T21:00:37+00:00"
        out = chips([
            [self.res(), "ES", self.S],                                       # no result for this market
            [self.res(), "NQ", {"chain": "occ+vix", "asof": PASS}],           # the levels are not Tradier's
            [self.res(), "NQ", dict(self.S, rebuilt={"built_at": PASS})],     # a rebuilt plan
            [self.res("skipped"), "NQ", self.S],
            [self.res("did not finish"), "NQ", self.S],
            [self.res(when=later), "NQ", self.S],                             # newer than the levels shown
            [self.res(), "NQ", dict(self.S, asof="2026-12-21T15:00:00+00:00")],   # another day
            [None, "NQ", self.S],
            [self.res(), "NQ", None],
        ])
        self.assertEqual(out, [""] * 9)

    def test_never_on_the_hosted_site(self):
        self.assertEqual(chips([[self.res(), "NQ", self.S]], static=True), [""])


class Loop(unittest.TestCase):
    def test_a_fault_in_the_loop_is_written_down_once(self):
        """Both loops passed over every fault in silence (24 Dec 2026)."""
        from gexpro import mathcheck, passcheck
        with tempfile.TemporaryDirectory() as tmp:
            for mod, c in ((passcheck, passcheck.PassCheck(Path(tmp))), (mathcheck, mathcheck.MathCheckComponent())):
                n = []
                def tick():
                    n.append(1)
                    if len(n) == 3:
                        c._stop.set()
                    raise RuntimeError("boom")
                c.tick = tick
                with unittest.mock.patch.object(mod, "TICK_S", 0.001), self.assertLogs(mod.log.name, "ERROR") as said:
                    c._loop()
                self.assertEqual((len(n), len(said.output)), (3, 1), mod.__name__)


class Page(unittest.TestCase):
    def test_asked_beside_the_page_data_and_shown_beside_the_as_of_time(self):
        self.assertIn("const pcp = pcLoad();", JS)
        self.assertRegex(JS, r"if\(pcp\) await pcp;\s+down = \"\"; render\(\);")
        self.assertIn("ago(s.asof)}</span>`) : \"\"}${pcChip(market, s)}", JS)
        self.assertIn("if(STATIC || EMBED || Date.now() - pcAt < 30e3) return null;", JS)


if __name__ == "__main__":
    unittest.main()
