"""The developer dashboard's own answers (gexpro/dev.py): times, the log, the folders, the owner's marks, and who may ask.
The pages themselves open in a real browser in tests/test_browser_dev.py and tests/test_browser_dev_looks.py."""
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from gexpro import covers, dev, server
from gexpro.site import page_files
from gexsys.logfmt import UtcFormatter
from tests.util import chart_js, cockpit_js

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
        (self.dir / "notes/todo.json").write_text('[{"id": "sounds", "what": "Hear them"}]', encoding="utf-8")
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
            self.assertAlmostEqual(p["up_s"], datetime.now().timestamp() - p["started"], delta=2)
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
        self.assertEqual(rows[1]["days"], {"2026-12-23": 1, "2026-12-25": 1})      # New York days: 4 AM there
        self.assertIsNone(rows[2]["means"])                  # nobody has explained this one: it asks for a look
        self.assertEqual(sum(r["n"] for r in dev.read_log(self.dir, 60, NOW)), 5)
        self.assertEqual(dev.read_log(self.dir / "nowhere", 14, NOW), [])

    def test_a_full_memory_explains_whatever_failed(self):
        full = "Traceback (most recent call last):\n  File \"x.py\"\nnumpy._core._exceptions._ArrayMemoryError: Unable to allocate 6.28 MiB\n"      # 29 Dec 2026, 6:30 AM ET
        self.write("gexpro.log", (1, "ERROR", "charm clock failed", full), (2, "ERROR", "the ledger is on fire", "MemoryError in a comment\nValueError: no"), (3, "WARNING", "trade stream: Closed: connection closed", None))
        self.assertEqual([(r["msg"][:5], r["is"], (r["means"] or "")[:30]) for r in dev.read_log(self.dir, 14, NOW)],
                         [("charm", "watched", "The PC had no memory left for "), ("the l", "look", ""), ("trade", "watched", "The line of the live option tr")])

    def test_every_explained_message_is_still_one_the_app_writes(self):
        said = "\n".join(f.read_text(encoding="utf-8") for d in ("gexsys", "feeds", "briefings", "trackrecord", "gexpro")
                         for f in (ROOT / d).rglob("*.py") if f.name != "dev.py")
        others = {"Too Many Requests", "Service Unavailable", "Service Temporarily Unavailable", "timed out", "WinError 100", "MemoryError", "being used by another process"}      # a site's, Windows' or Python's own words
        written = {"ALERT {": "ALERT %s", "using trumpstruth.org archive": "using %s", "trade stream: Closed": "trade stream: %s"}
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
        self.assertEqual({r["name"]: (r["files"], r["bytes"]) for r in dev.count_data(str(self.dir / "data"))["data"]}, {"bands": (1, 100), "logs": (0, 0)})
        got = dev.count_code(str(code))                      # no git in there: the folders as they are
        self.assertEqual({r["path"]: r["lines"] for r in got["code"]}, {"gexsys/levels.py": 2, "gexsys/icon.png": 0, "docs/MAP.md": 5})
        self.assertEqual((got["commits"], got["built"], got["repo"]), ([], [], ""))
        self.assertEqual(got["map"], [{"where": "`gexsys/levels.py`", "what": "the call wall"},
                                      {"where": "`dashboard/js/heatmap.js`", "what": "Heatmap; `heatmapView`; `/api/heatmap`"}])

    def test_the_first_answer_waits_for_nothing_and_the_next_one_has_the_count(self):
        go, made = threading.Event(), []
        self.dev.call = lambda name, *args: (go.wait(5), made.append((name, args)), {"code": []} if "code" in name else {"data": []})[-1]
        self.assertTrue(self.dev.counts()["counting"])
        self.dev.counts()                                    # a second question starts no second count
        go.set()
        for t in threading.enumerate():
            if t.name == "dev-count":
                t.join(5)
        got = self.dev.counts()
        self.assertEqual((got["counting"], got["code"], got["data"]), (False, [], []))
        self.assertEqual(made, [("gexpro.dev:count_code", (str(ROOT), False)), ("gexpro.dev:count_code", (str(ROOT),)), ("gexpro.dev:count_data", (str(self.dir / "data"),))])       # the quick one first

    def test_a_test_that_reads_a_page_in_parts_belongs_to_each_part(self):
        names = [f"dashboard/js/{f.name}" for f in page_files()]
        for reader, text in {"cockpit_js": cockpit_js(), "chart_js": chart_js()}.items():
            got = covers.tests_of(names, {"tests/test_a.py": f"from tests.util import {reader}\n"})
            self.assertEqual("".join((ROOT / n).read_text(encoding="utf-8") for n in names if n in got), text)

    def test_the_changelog_as_rows(self):
        self.assertEqual(dev.changelog("# Changelog\n\n## [Unreleased]\n\n### 26 Dec 2026\n\n#### Fixed\n- One thing,\n  over two lines. (#4)\n- Another. (#5)\n\n## [1.0] - 2026-11-29\n\n### Added\n- The first.\n"),
                         [{"day": "26 Dec 2026", "kind": "Fixed", "text": "One thing, over two lines. (#4)"}, {"day": "26 Dec 2026", "kind": "Fixed", "text": "Another. (#5)"},
                          {"day": "[1.0] - 2026-11-29", "kind": "Added", "text": "The first."}])
        rows = dev.changelog((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))                # and the real one: every row has its day, kind and words
        self.assertEqual([r for r in rows if not all(r.values())], [])
        self.assertGreater(len(rows), 300)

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
        self.assertEqual(self.mark(id="sounds", mark="yes")[0], 200)                               # what waits for the owner is ticked the same way
        self.assertEqual(self.dev.notes_answer()["todo"], [{"id": "sounds", "what": "Hear them"}])

    def test_what_is_built_is_said_beside_the_plans_and_the_owners_files_stay_as_they_are(self):
        # 27 Dec 2026: Rose, the owner's own look, was in Settings and still stood under "To build"
        own = '[{"id": "mine-1", "name": "Rose", "tokens": {}}]'
        (self.dir / "notes/looks").mkdir(parents=True, exist_ok=True)
        (self.dir / "notes/looks/mine.json").write_text(own, encoding="utf-8")
        self.assertNotIn("built", self.dev.notes_answer()["looks"][-1])
        (self.dir / "notes/built.json").write_text('{"mine-1": "Built on 27 Dec."}', encoding="utf-8")
        got = self.dev.notes_answer()
        self.assertEqual([(x["id"], x["built"]) for x in got["looks"] + got["ideas"] if "built" in x], [("mine-1", "Built on 27 Dec.")])
        self.assertTrue(got["looks"][-1]["mine"])
        self.assertEqual((self.dir / "notes/looks/mine.json").read_text(encoding="utf-8"), own)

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
        self.assertEqual((got["ideas"], got["looks"], got["marks"], got["pairs"]), ([], [], {}, []))
        self.assertEqual(self.mark(id="steady", mark="yes")[0], 400)


class Own(Folder):
    """What the owner writes or makes in the dashboard: kept beside the ideas and looks that Claude writes, never over them."""
    def own(self, at):
        return json.loads((self.dir / f"notes/{at}/mine.json").read_text(encoding="utf-8"))

    def test_an_idea_is_kept_changed_and_taken_away(self):
        code, got = self.dev.idea({"title": [" Bigger names "], "see": ["On the map"], "where": ["Levels: Level map"], "code": ["Drawn by: x"]})
        what = got["id"]
        self.assertEqual((code, [(i["id"], i.get("mine")) for i in got["ideas"]]), (200, [("steady", None), (what, True)]))
        self.assertEqual({k: self.own("ideas")[0][k] for k in ("title", "see", "where", "code", "size")},
                         {"title": "Bigger names", "see": "On the map", "where": "Levels: Level map", "code": "Drawn by: x", "size": "Yours"})
        self.assertEqual(self.dev.mark({"id": [what], "mark": ["yes"]})[0], 200)                # and can be marked like any other
        made = self.own("ideas")[0]["made"]
        self.dev.idea({"id": [what], "title": ["Bigger names"], "see": ["On the ladder too"]})
        self.assertEqual([(i["see"], i["made"]) for i in self.own("ideas")], [("On the ladder too", made)])
        gone = self.dev.idea({"id": [what], "gone": ["1"]})[1]
        self.assertEqual(([i["id"] for i in gone["ideas"]], gone["marks"]), (["steady"], {}))        # its mark goes with it
        self.assertEqual((self.dev.idea({"title": ["  "]})[0], self.dev.idea({"id": ["steady"], "title": ["mine now"]})[0],
                          self.dev.idea({"id": ["steady"], "gone": ["1"]})[0], self.dev.idea({"gone": ["1"]})[0]), (400, 400, 400, 400))
        self.assertEqual(json.loads((self.dir / "notes/ideas/ideas.json").read_text(encoding="utf-8")), [{"id": "steady"}])

    def test_a_list_that_cannot_be_read_is_never_written_over(self):
        (self.dir / "notes/ideas/mine.json").write_text('[{"id": "mi', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.dev.idea({"title": ["another"]})
        self.assertEqual((self.dir / "notes/ideas/mine.json").read_text(encoding="utf-8"), '[{"id": "mi')

    def test_a_look_becomes_a_style_sheet_of_plain_tokens(self):
        tokens = {"all": {"--fs-md": "14.85px", "--mono": '"Cascadia Mono",monospace', "--holo": "transparent"}, "dark": {"--page": "#10231c"}, "light": {}}
        code, got = self.dev.skin({"name": ["Felt"], "tokens": [json.dumps(tokens)]})
        look = got["looks"][-1]
        self.assertEqual((code, look["name"], look["skin"], look["file"], look["mine"]), (200, "Felt", True, look["id"] + ".css", True))
        self.assertEqual((self.dir / "notes/looks" / look["file"]).read_text(encoding="utf-8"),
                         ':root{--fs-md:14.85px!important;--mono:"Cascadia Mono",monospace!important;--holo:transparent!important}\n'
                         ':root:not([data-theme="light"]){--page:#10231c!important}\n')
        self.dev.skin({"id": [look["id"]], "gone": ["1"]})
        self.assertEqual((self.own("looks"), (self.dir / "notes/looks" / look["file"]).exists()), ([], True))

    def test_nothing_else_gets_into_a_style_sheet(self):
        for tokens in ({"dark": {"--page": "url(https://example.com/x)"}}, {"dark": {"--page": "#fff;}body{display:none"}}, {"dark": {"color": "#ffffff"}},
                       {"dark": {"--page": "#10231c}"}}, {"dark": {"--page;x": "#10231c"}}, {"other": {"--page": "#10231c"}}, {"dark": {}}, {}, [], 7):
            self.assertEqual(self.dev.skin({"tokens": [json.dumps(tokens)]})[0], 400, tokens)
        self.assertEqual(self.dev.skin({"tokens": ["{"]})[0], 400)
        self.assertEqual([f.name for f in (self.dir / "notes/looks").iterdir()], ["looks.json"])


class Since(Folder):
    def repository(self):
        code, now = self.dir / "code", time.time()
        code.mkdir()

        def git(*args, ago=0.0, written=0.0):
            at = {"GIT_COMMITTER_DATE": f"{int(now - ago * 86400)} +0000", "GIT_AUTHOR_DATE": f"{int(now - written * 86400)} +0000"}
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=code, env={**os.environ, **at}, check=True, capture_output=True)
        try:
            git("init", "-q", "-b", "main", ago=3)
        except OSError:
            self.skipTest("no git")
        return code, now, git

    def test_what_other_sessions_build_and_what_changed_in_a_file(self):
        code, now, git = self.repository()
        for n in range(10):                                  # ten changes of one file
            (code / "gexsys").mkdir(exist_ok=True)
            (code / "gexsys/levels.py").write_text(f"n = {n}\n", encoding="utf-8")
            git("add", "gexsys/levels.py")
            git("commit", "-q", "-m", f"change {n}", ago=20 - n, written=20 - n)
        git("branch", "in-it-already")
        for name, ago in (("old", 9), ("new", 1)):
            git("checkout", "-q", "-b", name, "main")
            git("commit", "-q", "--allow-empty", "-m", f"work on {name}", ago=ago, written=ago)
        git("checkout", "-q", "main")
        git("worktree", "add", "-q", "-b", "just-begun", str(self.dir / "copy"), "main")
        (self.dir / "copy/one.py").write_text("1", encoding="utf-8")
        with mock.patch.object(dev, "ROOT", code):
            got = self.dev.works()
        rows = {r["branch"]: r for r in got["works"]}
        self.assertEqual(({b: (r["commits"], r["files"], r["subject"]) for b, r in rows.items()}, got["older"]),
                         ({"just-begun": (0, 1, ""), "new": (1, 0, "work on new")}, 1))
        self.assertEqual([r["branch"] for r in got["works"]], ["just-begun", "new"])                # the last touched first
        self.assertFalse(rows["just-begun"]["here"])
        f = dev.count_code(str(code))
        self.assertEqual([(c["path"], c["changed"], [f["commits"][i]["subject"] for i in c["last"]]) for c in f["code"]],
                         [("gexsys/levels.py", 10, [f"change {n}" for n in range(9, 1, -1)])])
        with mock.patch.object(dev, "ROOT", self.dir / "data"):                                   # a copy without git
            self.dev._works = None
            self.assertEqual(self.dev.works(), {"works": [], "older": 0})

    def test_what_reached_this_pc_counts_not_when_it_was_written(self):
        code, now, git = self.repository()
        git("commit", "-q", "--allow-empty", "-m", "old", ago=3, written=3)
        git("commit", "-q", "--allow-empty", "-m", "pulled today, written last week", ago=0.1, written=7)
        with mock.patch.object(dev, "ROOT", code):
            ask = lambda days: [c["subject"] for c in self.dev.since({"t": [str(now - days * 86400)]})["changes"]]
            self.assertEqual((ask(1), ask(0)), (["pulled today, written last week"], []))
        with mock.patch.object(dev, "ROOT", self.dir / "data"):                                 # a copy without git: nothing, no error
            self.assertEqual(self.dev.since({})["changes"], [])

    def test_every_change_of_the_pages_with_the_pages_before_and_after_it(self):
        code, now, git = self.repository()

        def write(name, text):
            (code / name).parent.mkdir(parents=True, exist_ok=True)
            (code / name).write_text(text, encoding="utf-8")
            git("add", name)
        write("dashboard/index.html", "<html><head><title>1</title></head>one")
        git("commit", "-q", "-m", "first", ago=9)
        write("dashboard/assets/terminal.css", "a{}")
        write("gexsys/levels.py", "n = 1")
        git("commit", "-q", "-m", "Colours", ago=8)
        git("checkout", "-q", "-b", "work")
        write("dashboard/index.html", "<html><head><title>2</title></head>two")
        git("commit", "-q", "-m", "wip", ago=7)
        git("checkout", "-q", "main")
        git("commit", "-q", "--allow-empty", "-m", "no page", ago=6)
        git("merge", "-q", "--no-ff", "-m", "Merge pull request #12 from x/work", "-m", "A second page", "work", ago=5)
        write("dashboard/dev/dev.js", "x")
        git("commit", "-q", "-m", "the dashboard's own page", ago=4)
        git("checkout", "-q", "-b", "soon")
        write("dashboard/assets/terminal.css", "b{}")
        git("commit", "-q", "-m", "Other colours", ago=1)
        git("checkout", "-q", "main")
        v = dev.Versions()
        with mock.patch.object(dev, "ROOT", code):
            got = v.rows()
            self.assertEqual([(r["title"], r["pr"], r["files"]) for r in got["rows"]], [("A second page", 12, ["index.html"]), ("Colours", None, ["assets/terminal.css"])])        # the newest first
            self.assertEqual([(r["title"], r["branch"], r["files"]) for r in got["coming"]], [("Other colours", "soon", ["assets/terminal.css"])])
            merged, colours, soon = *got["rows"], got["coming"][0]
            text = lambda commit, name="": v.file(f"{commit}/{name}")[0].decode()
            self.assertEqual([text(merged[k])[-3:] for k in ("before", "commit")] + [text("now")[-3:]], ["one", "two", "two"])
            self.assertEqual([text(soon[k], "assets/terminal.css") for k in ("before", "commit")], ["a{}", "b{}"])
            self.assertRegex(text(merged["commit"]), "^<html><head><script src=\"/dev/fence.js\"></script><title>2")      # before any script of the page itself
            self.assertEqual([v.file(p)[1:] for p in (f"{colours['commit']}/assets/terminal.css", f"{colours['commit']}/", "now/assets/terminal.css")],
                             [("assets/terminal.css", True), ("index.html", False), ("assets/terminal.css", False)])        # a file of a commit never changes; the folder does
            for path in ("now/../gexsys/levels.py", f"{merged['commit']}/../gexsys/levels.py", f"{merged['commit']}/gexsys/levels.py", f"{merged['commit']}/dev/dev.js", "now/dev/dev.js", "now/..", "now/assets/..",
                         "main/", "HEAD/", "--output=x/", "0000000/", "now/nothing.js", f"{colours['before']}/assets/terminal.css", "now", ""):
                self.assertIsNone(v.file(path), path)
            with mock.patch.object(v, "KEPT", 1):
                self.assertEqual((text(colours["commit"])[-3:], list(v._at)), ("one", [colours["commit"]]))       # the others are read again when asked for
        with mock.patch.object(dev, "ROOT", self.dir / "data"):                                 # a copy without git
            self.assertEqual((dev.Versions().rows(), dev.Versions().file("0000000/")), ({"rows": [], "coming": [], "repo": ""}, None))


class Playing(Folder):
    """A saved day beside the app: which days, when not, and that its process ends with the app."""
    class Process:
        def __init__(self, *said):
            self.stdin, self.stdout, self.killed = mock.Mock(), iter(said), False

        def wait(self, timeout=None):
            return 0

    def replays(self, now=datetime(2026, 12, 26, 9, 0, tzinfo=timezone.utc), *said):
        raw = self.dir / "tradier_raw"
        for root, days in (("NDX", ("20261223", "20261224", "20261225", "20261228")), ("SPX", ("20261222", "20261223", "20261224", "20261225", "20261228"))):
            for d in days:
                (raw / root / d).mkdir(parents=True, exist_ok=True)
        self.asked = []
        return dev.Replays(lambda: raw, lambda: now, lambda args, **kw: (self.asked.append((args, kw)), self.Process(*said))[1])

    def heard(self):
        for t in threading.enumerate():
            if t.name == "dev-replay":
                t.join(5)

    def test_the_sessions_saved_for_both_markets_that_are_over(self):
        self.assertEqual(self.replays().days(), ["2026-12-24", "2026-12-23"])                    # no holiday, no day to come, none of one market
        self.assertEqual(dev.Replays(lambda: self.dir / "none").days(), [])

    def test_never_around_a_session(self):
        at = lambda d, h, m: datetime(2026, 12, d, h, m, tzinfo=timezone.utc)
        for now, free in ((at(28, 13, 29), True), (at(28, 13, 30), False), (at(28, 21, 14), False), (at(28, 21, 15), True), (at(26, 15, 0), True)):
            r = self.replays(now)
            self.assertEqual(r.not_now() is None, free, now)
            self.assertEqual(r.play("2026-12-23", "09:25") is None, free)
            self.assertEqual(len(self.asked), int(free))

    def test_it_says_where_it_plays_and_stops_with_the_app(self):
        r = self.replays(NOW, "loading\n", "REPLAY of 2026-12-23: 98 passes, http://127.0.0.1:8770  (Ctrl+C to stop)\n")
        self.assertIn("not saved", r.play("2026-12-22", "09:25"))
        self.assertIn("not saved", r.play("2026-12-23", "09:25 --port 1"))
        self.assertEqual(self.asked, [])
        with mock.patch.object(self.Process, "wait", lambda p, timeout=None: threading.Event().wait(0.3)):
            self.assertIsNone(r.play("2026-12-23", "11:00"))
            for _ in range(100):
                if r.state()["url"]:
                    break
                time.sleep(0.01)
            got, p = r.state(), r._p
            self.assertEqual((got["on"], got["day"], got["url"]), (True, "2026-12-23", "http://127.0.0.1:8770"))
            r.stop()
            self.heard()
        p.stdin.close.assert_called_once()
        self.assertEqual({k: r.state()[k] for k in ("on", "day", "url", "why")}, {"on": False, "day": None, "url": None, "why": None})
        self.assertIn("--while-asked", self.asked[0][0])

    def test_one_that_ends_by_itself_says_why(self):
        r = self.replays(NOW, "Traceback\n", "OSError: port 8770 is taken\n")
        r.play("2026-12-23", "09:25")
        self.heard()
        self.assertEqual((r.state()["on"], r.state()["why"]), (False, "OSError: port 8770 is taken"))


class TestRuns(Folder):
    """The tests of a file by a click: only tests there are, one run at a time, none around a session, and what a failure said."""
    def runs(self, now=datetime(2026, 12, 26, 15, 0, tzinfo=timezone.utc), code="print('3 tests in 1 files'); print('OK')"):
        (self.dir / "tests").mkdir(exist_ok=True)
        for n in ("test_levels.py", "test_bands.py", "helper.py"):
            (self.dir / "tests" / n).write_text("", encoding="utf-8")
        self.asked = []
        return dev.TestRuns(self.dir, lambda: now, lambda args, **kw: (self.asked.append(args), subprocess.Popen([sys.executable, "-c", code], **kw))[1])

    def heard(self):
        for t in threading.enumerate():
            if t.name == "dev-tests":
                t.join(20)

    def test_it_runs_the_tests_it_is_given_and_says_how_they_went(self):
        r = self.runs()
        self.assertIsNone(r.start(["levels", "bands"]))
        self.heard()
        got = r.state()
        self.assertEqual((got["on"], got["ok"], got["names"]), (False, True, ["levels", "bands"]))
        self.assertIn("OK", got["said"])
        self.assertGreater(got["took"], 0)
        self.assertEqual(self.asked[0][1:], ["tools/run_tests.py", "levels", "bands"])
        self.assertIsNone(r.start([]))                                                              # no names: all of them
        self.heard()
        self.assertEqual(self.asked[1][1:], ["tools/run_tests.py"])

    def test_a_failure_is_one_and_brings_its_words(self):
        r = self.runs(code="import sys; print('AssertionError: 2 != 3'); sys.exit(1)")
        r.start(["levels"])
        self.heard()
        self.assertEqual((r.state()["ok"], r.state()["said"].strip()), (False, "AssertionError: 2 != 3"))

    def test_nothing_but_a_test_is_started(self):
        r = self.runs()
        for names in (["helper"], ["levels", "../tools/check"], ["-j"], ["test_levels"]):
            self.assertIn("no such test", r.start(names))
        self.assertEqual(self.asked, [])

    def test_one_run_at_a_time_and_it_ends_with_the_app(self):
        r = self.runs(code="import time; time.sleep(60)")
        self.assertIsNone(r.start(["levels"]))
        self.assertIn("already", r.start(["bands"]))
        r.stop()
        self.heard()
        self.assertEqual((r.state()["on"], r.state()["ok"], len(self.asked)), (False, False, 1))

    def test_a_run_that_hangs_is_ended_and_one_that_cannot_start_says_why(self):
        r = self.runs(code="import time; time.sleep(60)")
        r.LONGEST_S = 0.5
        r.start(["levels"])
        self.heard()
        self.assertEqual((r.state()["on"], r.state()["ok"]), (False, False))
        with mock.patch.object(dev.subprocess, "Popen", side_effect=OSError("replay: no other program is started")):        # as a replay shuts it
            self.assertIn("no other program", dev.TestRuns(self.dir, lambda: datetime(2026, 12, 26, 15, 0, tzinfo=timezone.utc)).start(["levels"]))

    def test_never_around_a_session(self):
        for h, m, free in ((13, 29, True), (13, 30, False), (21, 14, False), (21, 15, True)):
            r = self.runs(datetime(2026, 12, 28, h, m, tzinfo=timezone.utc))
            self.assertEqual(r.start(["levels"]) is None, free, (h, m))
            self.heard()
            self.assertEqual(len(self.asked), int(free))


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
                     "/dev/nothing.js", "/notes/ideas/ideas.json", "/dev/was/now/../../gexpro/dev.py", "/dev/was/now/sw.py", "/dev/was/", "/dev/was/../dev.js"):
            self.assertEqual(self.ask(path)[0], 404, path)
        code, kind, body = self.ask("/dev/was/now/")
        self.assertEqual((code, kind, "/dev/fence.js" in body), (200, "text/html; charset=utf-8", True))
        self.assertEqual(self.ask("/dev/was/now/js/shell.js")[1:], ("text/javascript; charset=utf-8", (ROOT / "dashboard/js/shell.js").read_bytes().decode("utf-8")))

    def test_a_mark_comes_as_a_form_from_the_page_only(self):
        self.assertEqual(self.ask("/api/dev/mark", {"id": "steady", "mark": "yes"}, action=False)[0], 403)
        self.assertFalse(self.marks.exists())
        code, _, body = self.ask("/api/dev/mark", {"id": "steady", "mark": "later", "note": "after the roll & more"})
        self.assertEqual((code, json.loads(body)["marks"]["steady"]["note"]), (200, "after the roll & more"))
        self.assertEqual(self.ask("/api/dev/mark", {"id": "steady", "note": "x" * server.FORM_MOST})[0], 400)        # too long: left out
        self.assertEqual(json.loads(self.ask("/api/dev/notes")[2])["marks"]["steady"]["mark"], "later")

    def test_a_refusal_reaches_who_sent_a_form(self):
        """28 Dec 2026: the app answered before it had read what was sent, and now and then Windows then dropped the answer."""
        for head, code, note in (("", b"403", b"x"), ("X-GEX-Action: 1\r\n", b"400", b"x" * server.FORM_MOST)):
            form = b"id=steady&note=" + note
            with socket.create_connection(("127.0.0.1", self.httpd.server_port), timeout=.3) as s:
                s.sendall(b"POST /api/dev/mark HTTP/1.0\r\nHost: 127.0.0.1\r\n%sContent-Length: %d\r\n\r\n" % (head.encode(), len(form)))
                with self.assertRaises(TimeoutError):            # nothing is said before the form is in
                    s.recv(99)
                s.settimeout(10)
                s.sendall(form)
                self.assertIn(code, s.recv(99))

    def test_the_answers_of_the_pages_are_timed_and_its_own_are_not(self):
        for path in ("/api/other", "/api/other", "/api/dev/notes", "/api/none"):
            self.ask(path)
        self.dev.started("gex", 100.5, 0.25)
        for _ in range(250):                                # an answer is noted once it is sent: whoever asked can be back a moment earlier (28 Dec 2026)
            run = json.loads(self.ask("/api/dev/run")[2])
            if sum(r["n"] for r in run["answers"]) > 1:
                break
            time.sleep(.02)
        self.assertEqual([(r["path"], r["n"]) for r in run["answers"]], [("/api/other", 2)])
        self.assertEqual([(s["name"], s["took_ms"]) for s in run["start"]], [("gex", 250)])
        self.assertEqual((run["made"]["/api/other"].endswith("test_dev.py"), run["made"]["/api/dev/run"]), (True, "gexpro/dev.py"))
        self.assertEqual(self.ask("/api/dev/tests", {"names": "levels"}, action=False)[0], 403)                 # a run only from the page
        self.assertEqual(self.ask("/api/dev/tests", {"names": "no/such"})[0], 409)
        self.assertFalse(json.loads(self.ask("/api/dev/tests")[2])["on"])
        self.assertEqual(json.loads(self.ask("/api/dev/log?days=9999")[2])["days"], 60)


class Covered(unittest.TestCase):
    def test_every_row_that_says_the_next_session_is_saved_is_one_data_health_still_has(self):
        js = (ROOT / "dashboard/dev/dev.js").read_text(encoding="utf-8")
        names = re.findall(r'\["([^"]+)", "[^"]+", "[^"]+"\]', js[js.index("const COVER = "):js.index("function covered()")])
        self.assertEqual(len(names), 5)
        rows = "".join(p.read_text(encoding="utf-8") for d in ("gexpro", "gexsys", "trackrecord") for p in (ROOT / d).rglob("*.py"))
        for n in names:
            self.assertIn(f'"name": "{n}"', rows)


class OnePage(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_its_scripts_share_one_page_so_no_name_is_declared_twice(self):      # the second script to declare a name does not run at all
        page = (ROOT / "dashboard/dev/index.html").read_text(encoding="utf-8")
        files = re.findall(r'<script src="/dev/([a-z]+\.js)"', page)
        self.assertGreater(len(files), 5)
        with tempfile.TemporaryDirectory() as d:
            one = Path(d) / "all.js"
            one.write_text("\n".join((ROOT / "dashboard/dev" / f).read_text(encoding="utf-8") for f in files), encoding="utf-8")
            r = subprocess.run(["node", "--check", str(one)], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr[-400:])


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
