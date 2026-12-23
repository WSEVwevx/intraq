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

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
JS = (ROOT / "dashboard" / "assets" / "app.js").read_text(encoding="utf-8")


def q(m="x is not defined", at="app.js:10:5", page="cockpit"):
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
        self.p.record(q(at="app.js:11:5"))
        self.assertEqual([(x["message"], x["where"], x["page"]) for x in self.lines()],
                         [("x is not defined", "app.js:10:5", "cockpit"), ("x is not defined", "app.js:11:5", "cockpit")])
        self.assertIn("2 different today, 3 in all", self.p.sources()[0]["detail"])

    def test_red_for_an_hour_then_a_note_then_a_new_day(self):
        self.assertEqual((self.p.sources()[0]["error"], self.p.sources()[0]["note"]), (None, None))
        self.p.record(q())
        self.assertEqual(self.p.sources()[0]["error"], "10:00 AM ET on cockpit: x is not defined (app.js:10:5)")
        self.now += timedelta(hours=1)
        r = self.p.sources()[0]
        self.assertIsNone(r["error"])
        self.assertIn("x is not defined", r["note"])
        self.now += timedelta(days=1)
        self.assertEqual(self.p.sources()[0]["detail"], "no script error today")

    def test_a_restart_reads_the_day_back(self):
        self.p.record(q())
        self.now += timedelta(minutes=5)
        again = self.make()
        self.assertIn("x is not defined", again.sources()[0]["error"])
        again.record(q())
        self.assertEqual(len(self.lines()), 1)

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
    def test_the_handler_comes_before_every_other_script(self):
        self.assertLess(HTML.index("window.pageError"), HTML.index("theme before first paint"))
        self.assertLess(HTML.index("window.pageError"), HTML.index('src="assets/app.js"'))

    def test_every_card_that_catches_a_failure_reports_it(self):
        bad = [x.strip()[:90] for x in JS.splitlines() if re.search(r"catch\(e\).*\boffline\(\)", x)]
        self.assertEqual(bad, [])
        self.assertIn("pageError(e)", JS[JS.index("const offline ="):][:200])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_what_is_sent_and_what_is_not(self):
        script = re.search(r"<script>(/\* a script error is recorded.*?)</script>", HTML, re.S).group(1)
        run = """
const on = {}, sent = []; let host = process.argv[1];
globalThis.window = globalThis; globalThis.location = {hostname: host}; globalThis.page = "levels";
globalThis.addEventListener = (k, f) => { on[k] = f; };
globalThis.fetch = (u, o) => { sent.push([decodeURIComponent(u), o.method, o.headers["X-GEX-Action"]]); return Promise.resolve(); };
""" + script + """
on.error({message: "x is not defined", filename: "http://127.0.0.1:8765/assets/app.js", lineno: 7, colno: 3, target: window});
on.error({target: {tagName: "SCRIPT", getAttribute: k => k === "src" ? "assets/app.js" : null}});
on.unhandledrejection({reason: new TypeError("Failed to fetch")});
on.unhandledrejection({reason: Object.assign(new Error("stopped"), {name: "AbortError"})});
on.error({message: "ResizeObserver loop completed with undelivered notifications.", target: window});
const e = new TypeError("d is null"); e.stack = "TypeError: d is null\\n at f (http://127.0.0.1:8765/assets/app.js:99:12)"; pageError(e);
const said = [pageError(new TypeError("Failed to fetch")), pageError(null), host === "127.0.0.1" || pageError(e)];
if(said.join() !== "false,false,true") throw new Error("said " + said);
console.log(JSON.stringify(sent));
for(let i = 0; i < 100; i++) pageError(new Error("loop" + i)); console.log(sent.length);
"""
        out = lambda host: subprocess.run(["node", "-e", run, host], capture_output=True, text=True, check=True).stdout.split("\n")
        got = out("127.0.0.1")
        self.assertEqual(json.loads(got[0]), [
            ["/api/page-error?m=x is not defined&at=app.js:7:3&page=levels", "POST", "1"],
            ["/api/page-error?m=could not load assets/app.js&at=&page=levels", "POST", "1"],
            ["/api/page-error?m=d is null&at=app.js:99:12&page=levels", "POST", "1"]])
        self.assertEqual(got[1], "50")                                       # a page in a loop stops sending
        self.assertEqual(out("wsevwevx.github.io")[:2], ["[]", "0"])          # the hosted page never sends


if __name__ == "__main__":
    unittest.main()
