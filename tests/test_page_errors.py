"""Script errors in the page are recorded on this PC (gexpro/page_errors.py) and the page sends them."""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from gexpro.page_errors import MAX_A_DAY, PageErrors
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
JS = page_js()


def q(m="x is not defined", at="cockpit.js:10:5", page="cockpit"):
    return {"m": [m], "at": [at], "page": [page]}


class Recorder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "logs"
        self.now = datetime(2026, 12, 22, 15, 0, tzinfo=timezone.utc)       # 10:00 AM ET
        self.p = self.make()

    def make(self):
        return PageErrors(lambda: self.dir, clock=lambda: self.now)

    def lines(self):
        return [json.loads(x) for x in (self.dir / "page-errors.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_a_new_error_is_written_once_and_repeats_are_counted(self):
        self.assertEqual(self.p.record(q()), (200, {"seen": 1}))
        self.assertEqual(self.p.record(q()), (200, {"seen": 2}))
        self.p.record(q(at="cockpit.js:11:5"))
        self.assertEqual([(x["message"], x["where"], x["page"]) for x in self.lines()],
                         [("x is not defined", "cockpit.js:10:5", "cockpit"), ("x is not defined", "cockpit.js:11:5", "cockpit")])
        self.assertIn("2 different today, 3 in all", self.p.sources()[0]["detail"])

    def test_red_for_an_hour_then_a_note_then_a_new_day(self):
        self.assertEqual((self.p.sources()[0]["error"], self.p.sources()[0]["note"]), (None, None))
        self.p.record(q())
        self.assertEqual(self.p.sources()[0]["error"], "10:00 AM ET on cockpit: x is not defined (cockpit.js:10:5)")
        self.now += timedelta(hours=1)
        r = self.p.sources()[0]
        self.assertIsNone(r["error"])
        self.assertIn("x is not defined", r["note"])
        self.now += timedelta(days=1)
        self.assertEqual(self.p.sources()[0]["detail"], "no script error today")

    def test_of_errors_that_came_together_the_first_is_named(self):
        # 26 Dec 2026: one broken file makes the files that use it fail too, and the row named the last of them, not the cause
        for m, at, n in (("num is not defined", "clock.js:9:1", 2), ("Unexpected token", "core.js:1:5", 1), ("load is not defined", "main.js:3:1", 3)):
            self.p.record({**q(m, at, "start"), "n": [f"17.{n}"]})
        for p in (self.p, self.make()):                                     # and after a restart
            r = p.sources()[0]
            self.assertEqual(r["error"], "10:00 AM ET on start: Unexpected token (core.js:1:5)")
            self.assertTrue(r["detail"].endswith("(core.js:1:5), with 2 more in the same 5 seconds"), r["detail"])
        self.now += timedelta(minutes=10)
        self.p.record({**q("d is null", "news.js:2:2", "news"), "n": ["17.7"]})
        r = self.p.sources()[0]
        self.assertEqual(r["error"], "10:10 AM ET on news: d is null (news.js:2:2)")
        self.assertNotIn("more in the same", r["detail"])
        self.p.record({**q("x is null", "bias.js:3:3", "bias"), "n": ["18.1"]})         # another page load: a fault of its own
        self.assertIn("x is null (bias.js:3:3)", self.p.sources()[0]["error"])

    def test_a_restart_reads_the_day_back(self):
        self.p.record(q())
        self.now += timedelta(minutes=5)
        again = self.make()
        self.assertIn("x is not defined", again.sources()[0]["error"])
        again.record(q())
        self.assertEqual(len(self.lines()), 1)

    def test_a_line_cut_off_by_a_power_loss_hides_no_other(self):
        self.p.record(q("one"))
        with open(self.dir / "page-errors.jsonl", "a", encoding="utf-8") as f:
            f.write('[1]\n{"day": "2026-12-2')
        self.p.record(q("two"))
        got = self.make().sources()[0]["detail"]
        self.assertIn("2 different today", got)
        self.assertIn("two", got)

    def test_a_loop_cannot_fill_the_disk_and_a_long_text_is_cut(self):
        for i in range(MAX_A_DAY + 20):
            self.p.record(q(m=f"e{i}\n" + "y" * 5000))
        got = self.lines()
        self.assertEqual(len(got), MAX_A_DAY)
        self.assertLessEqual(max(len(x["message"]) for x in got), 300)

    def test_nothing_to_say_and_a_folder_that_cannot_be_written(self):
        self.assertEqual(self.p.record({})[0], 400)
        self.dir.parent.joinpath("logs").write_text("a file, not a folder")
        self.assertEqual(self.p.record(q())[0], 200)
        self.assertIn("not written to disk", self.p.sources()[0]["detail"])


class Page(unittest.TestCase):
    def test_the_handler_comes_before_every_file_that_can_fail(self):
        self.assertLess(HTML.index("window.pageError"), min(m.start() for m in re.finditer(r"<script src=|rel=.stylesheet", HTML)))

    def test_every_card_that_catches_a_failure_reports_it(self):
        bad = [x.strip()[:90] for x in JS.splitlines() if re.search(r"catch\(e\).*\boffline\(\)", x)]
        self.assertEqual(bad, [])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_a_fault_never_claims_a_time_for_the_screen(self):
        at = JS.index("const offline =")
        run = "const STATIC = false, lastGood = () => '2:15 PM'; globalThis.window = globalThis;" \
              "globalThis.pageError = e => e.message !== 'Failed to fetch';" + JS[at:JS.index('Retrying by itself.";', at) + 21] + \
              "console.log(offline(new Error('d is null'))); console.log(offline(new Error('Failed to fetch'), true)); console.log(offline(null, true)); console.log(offline(new Error('Failed to fetch')));"
        got = subprocess.run(["node", "-e", run], capture_output=True, text=True, check=True).stdout.splitlines()
        self.assertIn("(d is null). What is on screen may be old.", got[0])
        self.assertNotIn("2:15", got[0])
        self.assertIn("Showing the 2:15 PM ET numbers.", got[1])
        self.assertEqual(got[1], got[2])
        self.assertNotIn("2:15", got[3])                    # one card failed: the levels' time says nothing about it

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_an_answer_that_does_not_come_ends_as_a_lost_connection(self):
        """After a minute, its text included; a card then says that the app cannot be reached, not that drawing failed."""
        own, usual = JS[JS.index("const fetchOwn ="):JS.index("// a tile asks the Sandbox page")], re.search(r"function usual\(e\)\{[^\n]*?; \}", HTML)[0]
        run = usual + """
let end; const STATIC = false; globalThis.setTimeout = (f, ms) => { end = [f, ms]; };
globalThis.fetch = (url, how) => new Promise((_, no) => how.signal.addEventListener("abort", () => no(how.signal.reason)));
""" + own + """
fetchOwn("/api/x").catch(e => console.log(end[1], e.name, usual(e))); end[0]();"""
        self.assertEqual(subprocess.run(["node", "-e", run], capture_output=True, text=True, check=True).stdout.split(), ["60000", "AbortError", "true"])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_what_is_sent_and_what_is_not(self):
        script = re.search(r"<script>(/\* a script error is recorded.*?)</script>", HTML, re.S).group(1)
        run = """
const on = {}, sent = []; let host = process.argv[1];
globalThis.window = globalThis; globalThis.location = {hostname: host}; globalThis.page = "levels";
globalThis.addEventListener = (k, f) => { on[k] = f; };
globalThis.fetch = (u, o) => { sent.push([decodeURIComponent(u), o.method, o.headers["X-GEX-Action"]]); return Promise.resolve(); };
""" + script + """
on.error({message: "x is not defined", filename: "http://127.0.0.1:8765/js/cockpit.js", lineno: 7, colno: 3, target: window});
on.error({target: {tagName: "SCRIPT", getAttribute: k => k === "src" ? "js/cockpit.js" : null}});
on.unhandledrejection({reason: new TypeError("Failed to fetch")});
on.unhandledrejection({reason: new TypeError("network error")});
on.unhandledrejection({reason: Object.assign(new Error("stopped"), {name: "AbortError"})});
on.error({message: "ResizeObserver loop completed with undelivered notifications.", target: window});
const e = new TypeError("d is null"); e.stack = "TypeError: d is null\\n at f (http://127.0.0.1:8765/js/cockpit.js:99:12)"; pageError(e);
const said = [pageError(new TypeError("Failed to fetch")), pageError(null)];
if(said.join() !== "false,false") throw new Error("said " + said);
console.log(JSON.stringify(sent));
const t0 = Date.now(); let t = Math.ceil(t0 / 60000) * 60000; Date.now = () => t; sent.length = 0;
for(let i = 0; i < 100; i++) pageError(new Error("loop" + i));
t += 60000; pageError(new Error("still broken")); console.log(sent.length);
"""
        out = lambda host: subprocess.run(["node", "-e", run, host], capture_output=True, text=True, check=True).stdout.split("\n")
        got = out("127.0.0.1")
        self.assertEqual(json.loads(re.sub(r"&n=[a-z0-9]+\.", "&n=", got[0])), [
            ["/api/page-error?m=x is not defined&at=cockpit.js:7:3&page=levels&n=1", "POST", "1"],
            ["/api/page-error?m=could not load js/cockpit.js&at=&page=levels&n=2", "POST", "1"],
            ["/api/page-error?m=d is null&at=cockpit.js:99:12&page=levels&n=3", "POST", "1"]])
        self.assertEqual(got[1], "21")                    # a loop sends 20 a minute; one that lasts is sent again
        self.assertEqual(out("wsevwevx.github.io")[:2], ["[]", "0"])          # the hosted page never sends


if __name__ == "__main__":
    unittest.main()
