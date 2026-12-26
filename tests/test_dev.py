"""The developer dashboard's own answers (gexpro/dev.py): times, the log, the folders, the owner's marks, and who may ask.
The pages themselves open in a real browser in tests/test_browser.py (DeveloperDashboard)."""
import json
import logging
import os
import re
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from gexpro import dev, server
from gexsys.logfmt import UtcFormatter

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 26, 9, 0, tzinfo=timezone.utc)


class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / "notes/ideas").mkdir(parents=True)
        (self.dir / "notes/looks").mkdir()
        (self.dir / "notes/ideas/ideas.json").write_text('[{"id": "steady"}]', encoding="utf-8")
        (self.dir / "notes/looks/looks.json").write_text('[{"id": "quiet"}]', encoding="utf-8")
        self.dev = dev.DevComponent(lambda: {}, lambda: self.dir / "data", ROOT / "dashboard/dev", notes=self.dir / "notes")
        self.marks = self.dir / "notes/ideas/marks.json"


class Times(unittest.TestCase):
    def test_the_typical_answer_is_the_middle_one_and_the_slowest_is_never_forgotten(self):
        a = dev.Answers()
        a.add("/api/all", 9.0, 10)
        for _ in range(dev.KEPT):
            a.add("/api/all", 0.002, 2048)
        a.add("/api/news", 0.05, 1024)
        a.add("/api/news", 0.01, 512)
        a.add("/api/news", 0.02, 512)
        news, all_ = a.rows()                                # the slowest typical answer first
        self.assertEqual((news["path"], news["n"], news["typical"], news["worst"], news["last"], news["kb"]), ("/api/news", 3, 20.0, 50.0, 20.0, 0.5))
        self.assertEqual((all_["n"], all_["typical"], all_["worst"], len(all_["times"])), (dev.KEPT + 1, 2.0, 9000.0, dev.KEPT))

    def test_this_process(self):
        p = dev.process()
        self.assertGreater(p["cpu_s"], 0)
        if os.name == "nt":
            self.assertLess(p["started"], datetime.now().timestamp())
            self.assertGreater(p["started"], datetime.now().timestamp() - 86400)
            self.assertGreater(p["memory_mb"], 5)
            self.assertIn("MainThread", [t["name"] for t in p["threads"]])


class Log(Folder):
    def write(self, name, *lines):
        out = []
        for days, level, msg, trace in lines:                # through the app's own formatter: a changed format fails here
            r = logging.LogRecord("gexsys.service", getattr(logging, level), "", 0, msg, (), None)
            r.created = (NOW - timedelta(days=days)).timestamp()
            text = UtcFormatter().format(r)
            out.append(text if trace is None else json.dumps({**json.loads(text), "exc": trace}))
        (self.dir / name).write_text("\n".join(out) + '\n{"t": "2026-12-2', encoding="utf-8")       # and one a power loss cut off

    def test_the_same_message_is_one_row_with_its_newest_text(self):
        self.write("gexpro.log.1", (20, "WARNING", "refresh failed for NDX after 1 s", None), (3, "WARNING", "refresh failed for NDX after 2 s", "Trace A"))
        self.write("gexpro.log", (1, "WARNING", "refresh failed for NDX after 31 s", None), (2, "ERROR", "the ledger is on fire", None),
                   (0.5, "INFO", "ALERT {\"what\": \"regime\"}", None))
        rows = dev.read_log(self.dir, 14, NOW)
        self.assertEqual([(r["msg"].split(" ")[0], r["n"], r["is"]) for r in rows], [("ALERT", 1, "fine"), ("refresh", 2, "watched"), ("the", 1, "look")])
        self.assertEqual((rows[1]["msg"], rows[1]["trace"]), ("refresh failed for NDX after 31 s", "Trace A"))      # an older trace is kept
        self.assertLess(rows[1]["first"], rows[1]["last"])
        self.assertIsNone(rows[2]["means"])                  # nobody has explained this one: it asks for a look
        self.assertEqual(sum(r["n"] for r in dev.read_log(self.dir, 60, NOW)), 5)
        self.assertEqual(dev.read_log(self.dir / "nowhere", 14, NOW), [])

    def test_every_explained_message_is_still_one_the_app_writes(self):
        said = "\n".join(f.read_text(encoding="utf-8") for d in ("gexsys", "feeds", "briefings", "trackrecord", "gexpro")
                         for f in (ROOT / d).rglob("*.py") if f.name != "dev.py")
        others = {"Too Many Requests", "Service Unavailable", "Service Temporarily Unavailable", "timed out", "WinError 100"}      # a site's or Windows' own words
        written = {"ALERT {": "ALERT %s", "using trumpstruth.org archive": "using %s"}
        gone = [p for p, _, _ in dev.MEANS if p not in others and written.get(p, p) not in said]
        self.assertEqual(gone, [], "reworded in the code: change it in gexpro/dev.py MEANS too")
        self.assertEqual({what for _, _, what in dev.MEANS}, {"fine", "watched", "look"})


class Count(Folder):
    def test_folders_files_and_the_map(self):
        (self.dir / "data/bands/NQ").mkdir(parents=True)
        (self.dir / "data/bands/NQ/a.json").write_bytes(b"x" * 100)
        (self.dir / "data/logs").mkdir()
        code = self.dir / "code"
        (code / "gexsys").mkdir(parents=True)
        (code / "docs").mkdir()
        (code / "gexsys/levels.py").write_text("a\nb\n", encoding="utf-8")
        (code / "gexsys/icon.png").write_bytes(b"\x89PNG\0\n\n")
        (code / "docs/MAP.md").write_text("| File | Owns |\n|---|---|\n| `gexsys/levels.py` | the call wall | \n"
                                          "| Heatmap | `heatmapView` | `dashboard/js/heatmap.js` | `/api/heatmap` |\nwords with `code`\n", encoding="utf-8")
        got = dev.count_files(str(self.dir / "data"), str(code))                       # no git in there: the folders as they are
        self.assertEqual({r["name"]: (r["files"], r["bytes"]) for r in got["data"]}, {"bands": (1, 100), "logs": (0, 0)})
        self.assertEqual({r["path"]: r["lines"] for r in got["code"]}, {"gexsys/levels.py": 2, "gexsys/icon.png": 0, "docs/MAP.md": 5})
        self.assertEqual(got["map"], [{"where": "`gexsys/levels.py`", "what": "the call wall"},
                                      {"where": "`dashboard/js/heatmap.js`", "what": "Heatmap; `heatmapView`; `/api/heatmap`"}])

    def test_the_first_answer_waits_for_nothing_and_the_next_one_has_the_count(self):
        go, made = threading.Event(), []
        self.dev.call = lambda name, *args: (go.wait(5), made.append((name, args)), {"code": [], "data": []})[-1]
        self.assertTrue(self.dev.counts()["counting"])
        self.dev.counts()                                    # a second question starts no second count
        go.set()
        for t in threading.enumerate():
            if t.name == "dev-count":
                t.join(5)
        self.assertEqual((self.dev.counts()["counting"], self.dev.counts()["code"], len(made)), (False, [], 1))
        self.assertEqual(made[0], ("gexpro.dev:count_files", (str(self.dir / "data"), str(ROOT))))

    def test_every_folder_of_the_repository_is_described(self):
        try:
            tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("not a git checkout")
        self.assertEqual({f.split("/")[0] for f in tracked if "/" in f} - set(dev.CODE), {".claude"})
        self.assertEqual([k for k in dev.CODE if not (ROOT / k).is_dir()], [])


class Marks(Folder):
    def mark(self, **form):
        return self.dev.mark({k: [v] for k, v in form.items()})

    def test_a_mark_and_its_note_are_kept_and_can_be_taken_back(self):
        code, body = self.mark(id="steady", mark="yes", note="only NQ ")
        self.assertEqual((code, body["marks"]["steady"]["mark"], body["marks"]["steady"]["note"]), (200, "yes", "only NQ"))
        self.mark(id="quiet", mark="", note="x" * 3000)
        kept = json.loads(self.marks.read_text(encoding="utf-8"))
        self.assertEqual((kept["steady"]["note"], len(kept["quiet"]["note"])), ("only NQ", 2000))
        self.mark(id="quiet", mark="", note="")
        self.assertEqual(list(self.dev.notes_answer()["marks"]), ["steady"])

    def test_an_unknown_idea_or_mark_is_refused(self):
        self.assertEqual((self.mark(id="other", mark="yes")[0], self.mark(id="steady", mark="maybe")[0], self.mark()[0]), (400, 400, 400))
        self.assertFalse(self.marks.exists())

    def test_marks_that_cannot_be_read_are_never_written_over(self):
        self.marks.write_text('{"steady": {"mark": "y', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.mark(id="steady", mark="no")
        self.assertEqual(self.marks.read_text(encoding="utf-8"), '{"steady": {"mark": "y')

    def test_a_pc_without_notes_has_none(self):
        self.dev.notes = self.dir / "none"
        got = self.dev.notes_answer()
        self.assertEqual((got["ideas"], got["looks"], got["marks"]), ([], [], {}))
        self.assertEqual(self.mark(id="steady", mark="yes")[0], 400)


class Served(Folder):
    def setUp(self):
        super().setUp()
        (self.dir / "notes/looks/one.html").write_text("<p>one</p>", encoding="utf-8")

        class Other:
            name = "other"
            routes = staticmethod(lambda: {"/api/other": lambda q: (200, {"a": 1})})
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler([Other(), self.dev]))
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def ask(self, path, form=None, action=True):
        r = urllib.request.Request(f"http://127.0.0.1:{self.httpd.server_port}{path}", data=None if form is None else urllib.parse.urlencode(form).encode(),
                                   headers={"X-GEX-Action": "1"} if action and form is not None else {})
        try:
            with urllib.request.urlopen(r, timeout=10) as a:
                return a.status, a.headers["Content-Type"], a.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, e.headers["Content-Type"], e.read().decode("utf-8")

    def test_its_pages_and_the_looks_but_no_other_file(self):
        for path in ("/dev", "/dev/"):
            code, kind, body = self.ask(path)
            self.assertEqual((code, kind), (200, "text/html; charset=utf-8"))
            self.assertIn("developer dashboard", body)
        self.assertEqual(self.ask("/dev/dev.css")[0], 200)
        self.assertEqual(self.ask("/dev/looks/one.html")[2], "<p>one</p>")
        for path in ("/dev/looks/looks.json", "/dev/looks/../ideas/ideas.json", "/dev/looks/..%2fideas%2fideas.json", "/dev/looks", "/dev/ideas/ideas.json",
                     "/dev/nothing.js", "/notes/ideas/ideas.json"):
            self.assertEqual(self.ask(path)[0], 404, path)

    def test_a_mark_comes_as_a_form_from_the_page_only(self):
        self.assertEqual(self.ask("/api/dev/mark", {"id": "steady", "mark": "yes"}, action=False)[0], 403)
        self.assertFalse(self.marks.exists())
        code, _, body = self.ask("/api/dev/mark", {"id": "steady", "mark": "later", "note": "after the roll & more"})
        self.assertEqual((code, json.loads(body)["marks"]["steady"]["note"]), (200, "after the roll & more"))
        self.assertEqual(self.ask("/api/dev/mark", {"id": "steady", "note": "x" * server.FORM_MOST})[0], 400)        # too long: not read at all
        self.assertEqual(json.loads(self.ask("/api/dev/notes")[2])["marks"]["steady"]["mark"], "later")

    def test_the_answers_of_the_pages_are_timed_and_its_own_are_not(self):
        for path in ("/api/other", "/api/other", "/api/dev/notes", "/api/none"):
            self.ask(path)
        self.dev.started("gex", 100.5, 0.25)
        run = json.loads(self.ask("/api/dev/run")[2])
        self.assertEqual([(r["path"], r["n"]) for r in run["answers"]], [("/api/other", 2)])
        self.assertEqual([(s["name"], s["took_ms"]) for s in run["start"]], [("gex", 250)])
        self.assertEqual(json.loads(self.ask("/api/dev/log?days=9999")[2])["days"], 60)


class OnThisPCOnly(unittest.TestCase):
    def parts(self, **env):
        from gexsys import config
        from gexpro.components import default_components
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp, "GEX_NO_LSE": "1", **env}):
            return {c.name for c in default_components([config.load(ROOT / "configs/free_nq.json")])}

    def test_the_hosted_build_has_no_dashboard(self):
        self.assertNotIn("dev", self.parts(GITHUB_ACTIONS="true"))
        self.assertIn("dev", self.parts(GITHUB_ACTIONS=""))
        d = dev.DevComponent(lambda: {}, Path, Path("."))
        self.assertEqual((d.build_static(Path("."), Path(".")), d.sources()), ({}, []))
        build = (ROOT / "gexpro/site.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"dashboard/dev|\"dev\"", build))


class Took(unittest.TestCase):
    def test_a_calculation_says_how_long_its_parts_took_beside_its_result(self):
        """26 Dec 2026: the seconds were in the result first, and the same data no longer gave the same bytes twice."""
        from tests import golden
        took: dict = {}
        r = golden.run(took=took)
        self.assertEqual(list(took), ["chain", "levels", "saved"])
        self.assertTrue(all(v >= 0 for v in took.values()))
        self.assertNotIn("took", r)

    def test_the_worker_keeps_them(self):
        from dataclasses import replace
        from types import SimpleNamespace
        from gexsys import config, service

        def calc(*a, took, **k):
            took.update(chain=1.5, levels=0.4, saved=0.1)
            return {"summary": {"status": "OK", "asof": datetime.now(timezone.utc).isoformat(), "warnings": []}, "mapped": None, "pine": None}
        with tempfile.TemporaryDirectory() as tmp:
            cfg = config.load(ROOT / "configs/free_nq.json")
            w = service.MarketWorker(replace(cfg, storage=dict(cfg.storage, root=tmp)), provider=SimpleNamespace(label="TRADIER"))
            with mock.patch.object(service, "run_once", calc), mock.patch.object(w, "_add_session"), mock.patch.object(w, "_maybe_publish"):
                w.step()
            self.assertEqual([(t["chain"], t["levels"], t["saved"]) for t in w.took], [(1.5, 0.4, 0.1)])


if __name__ == "__main__":
    unittest.main()
