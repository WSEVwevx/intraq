"""INTRAQ 1.0 R1 to R3 (gexpro/about.py): one version, the About payload, the logs, and backup and restore on a scratch
folder. No network: git is stubbed."""
import json
import logging
import re
import tempfile
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import gexpro
from gexpro import about as A
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]


class Version(unittest.TestCase):
    def test_one_version(self):
        py = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertEqual(re.search(r'^version = "([^"]+)"', py, re.M).group(1), gexpro.__version__)
        self.assertRegex(gexpro.__version__, r"^\d+\.\d+\.\d+(rc\d+)?$")

    def test_the_title_label(self):
        self.assertEqual(A.label("1.0.0rc1"), "1.0 rc1")
        self.assertEqual(A.label("1.0.0"), "1.0")
        self.assertEqual(A.label("1.2.3"), "1.2.3")

    def test_the_window_title_carries_version_and_market(self):
        js = page_js()
        self.assertIn('document.title = `INTRAQ${about && about.label ? " " + about.label : ""} · ${market}`;', js)


class Payload(unittest.TestCase):
    def comp(self, behind="3", since="176", pulled="0"):
        calls = []

        def git(*a):
            calls.append(a)
            return {"rev-parse": "abc1234", "rev-list": since if "--first-parent" in a else pulled if "abc1234..HEAD" in a else behind}.get(a[0], "")
        c = A.AboutComponent(git_fn=git, opener=lambda p: calls.append(("open", p)))
        return c, calls

    def test_local(self):
        c, calls = self.comp()
        p = c.payload(local=True)
        self.assertEqual((p["version"], p["commit"], p["behind"]), ("1.0.176", "abc1234", 3))
        self.assertEqual(p["label"], "1.0.176")
        self.assertIn(("rev-list", "--count", "--first-parent", "v1.0.0..HEAD"), calls)
        self.assertEqual(p["disclaimer"], "Not investment advice. Levels are estimates.")
        self.assertTrue(p["data_dir"].endswith("gexsys"))

    def test_the_version_is_the_code_that_started_not_the_folders_newest(self):
        c, _ = self.comp()
        c.git = lambda *a: "200"                         # a git pull while the app runs
        self.assertEqual(c.payload(local=True)["version"], "1.0.176")

    def test_a_pull_without_a_restart_is_told(self):
        """The folder had PR 413's code and the app still ran PR 412's: the card said "up to date with GitHub" (26 Dec 2026)."""
        c, calls = self.comp(behind="0", pulled="7")
        p = c.payload(local=True)
        self.assertEqual((p["behind"], p["restart"]), (0, 7))
        self.assertIn(("rev-list", "--count", "abc1234..HEAD", "--", "gexsys", "feeds", "briefings", "trackrecord", "gexpro"), calls)
        page = page_js()
        note = page[page.index("about.behind == null ?"):page.index('''"up to date with GitHub"]];''')]
        self.assertLess(note.index("about.behind ?"), note.index("about.restart ?"))        # both: pull first, it covers the start
        self.assertIn("(about.behind || about.restart)", page)                               # and the dot is not green

    def test_no_git_no_tag_or_the_release_itself_reads_the_release(self):
        for since in ("", "0"):
            p = self.comp(since=since)[0].payload(local=True)
            self.assertEqual((p["version"], p["label"]), (gexpro.__version__, A.label(gexpro.__version__)))

    def test_behind_unknown(self):
        c, _ = self.comp(behind="")
        self.assertIsNone(c.payload(local=True)["behind"])
        c, _ = self.comp()
        c.commit = None                                  # a copy without git
        self.assertIsNone(c.payload(local=True)["restart"])

    def test_the_hosted_copy_has_no_local_paths(self):
        c, _ = self.comp()
        with tempfile.TemporaryDirectory() as d:
            c.build_static(Path(d), Path(d))
            p = json.loads((Path(d) / "about.json").read_text(encoding="utf-8"))
        self.assertEqual(set(p), {"version", "label", "commit", "disclaimer"})

    def test_open_folder_is_an_action(self):
        c, calls = self.comp()
        self.assertNotIn("/api/about/open-folder", c.routes())
        with tempfile.TemporaryDirectory() as d, mock.patch.dict("os.environ", {"LOCALAPPDATA": d}):
            self.assertEqual(c.actions()["/api/about/open-folder"]({})[0], 200)
        self.assertEqual(calls[-1], ("open", str(Path(d) / "gexsys")))


class Backup(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.src = self.tmp / "src"
        (self.src / "snapshots/NQ-OCC/20261127").mkdir(parents=True)
        (self.src / "snapshots/NQ-OCC/20261127/a.json").write_text('{"x": 1}', encoding="utf-8")
        (self.src / "trackrecord").mkdir()
        (self.src / "trackrecord/history.csv").write_text("session\n2026-11-27\n", encoding="utf-8")
        (self.src / "trackrecord-tradier/sessions").mkdir(parents=True)          # the plans of every session since 7 Dec
        (self.src / "trackrecord-tradier/sessions/a.json").write_text("{}", encoding="utf-8")
        (self.src / "registered/heavy_lines_v1").mkdir(parents=True)             # the closed days of a trial, written once
        (self.src / "registered/heavy_lines_v1/2026-12-30.json").write_text("{}", encoding="utf-8")
        for name in ("bands/NQ-tradier/20261230.jsonl", "bands/resid-NQ.json", "briefings/2026-12-28-nyam.json", "briefings/scores.jsonl"):
            (self.src / name).parent.mkdir(parents=True, exist_ok=True)          # only here, and never made again
            (self.src / name).write_text("{}\n", encoding="utf-8")
        (self.src / "live_price").mkdir()
        (self.src / "live_price/2026-12-28.jsonl").write_text("{}\n", encoding="utf-8")   # LSE's own prices: never in a backup
        (self.src / "lse").mkdir()
        (self.src / "lse/key-cache.json").write_text("secret-ish", encoding="utf-8")   # never in a backup

    def test_backup_takes_only_the_kept_parts(self):
        z = A.backup(self.tmp / "out", self.src, now=datetime(2026, 11, 29, 2, 0, tzinfo=timezone.utc))
        self.assertEqual(z.name, "gexpro-backup-20261129-020000Z.zip")
        names = sorted(zipfile.ZipFile(z).namelist())
        self.assertEqual(names, ["bands/NQ-tradier/20261230.jsonl", "bands/resid-NQ.json", "briefings/2026-12-28-nyam.json", "briefings/scores.jsonl",
                                 "registered/heavy_lines_v1/2026-12-30.json", "snapshots/NQ-OCC/20261127/a.json", "trackrecord-tradier/sessions/a.json",
                                 "trackrecord/history.csv"])

    def test_a_backup_beside_the_running_app(self):
        """It writes a file under another name first, and deletes old estimates and briefings: either ended the backup half way."""
        (self.src / "snapshots/NQ-OCC/20261127/b.json.12.34.tmp").write_text("{", encoding="utf-8")
        gone, write = "2026-12-28-nyam.json", zipfile.ZipFile.write

        def pruned(z, f, *a):
            if f.name == gone:
                f.unlink()                                                         # between the listing and its turn
            return write(z, f, *a)
        with mock.patch.object(zipfile.ZipFile, "write", pruned):
            z = zipfile.ZipFile(A.backup(self.tmp / "out", self.src))
        self.addCleanup(z.close)
        self.assertIsNone(z.testzip())
        self.assertEqual(len(z.namelist()), 7)
        self.assertFalse([n for n in z.namelist() if n.endswith((".tmp", gone))])

    def test_a_file_replaced_at_the_moment_it_is_opened(self):
        """Windows refuses it then. The zip that was left opened like a whole backup, with files missing (found 29 Dec 2026)."""
        write, tries = zipfile.ZipFile.write, []

        def refused(z, f, *a):
            if f.name == "history.csv":
                tries.append(1)
                if len(tries) < stands:
                    raise PermissionError(13, "in use")
            return write(z, f, *a)
        with mock.patch.object(zipfile.ZipFile, "write", refused), mock.patch.object(A.time, "sleep"):
            stands = 4
            with zipfile.ZipFile(A.backup(self.tmp / "out", self.src)) as z:
                self.assertEqual(len(z.namelist()), 8)
            tries, stands = [], 99
            with self.assertRaises(PermissionError):
                A.backup(self.tmp / "none", self.src)
        self.assertEqual(list((self.tmp / "none").iterdir()), [])

    def test_the_about_card_knows_the_last_backup(self):
        self.assertIsNone(A.last_backup(self.src))                                 # never made: the card says so
        z = A.backup(self.tmp / "out", self.src, now=datetime(2026, 11, 29, 2, 0, tzinfo=timezone.utc))
        self.assertEqual(A.last_backup(self.src), {"at": "2026-11-29T02:00:00+00:00", "file": str(z.resolve()), "here": True})
        z.unlink()
        self.assertFalse(A.last_backup(self.src)["here"])

    def test_an_older_backup_still_restores(self):
        old = self.tmp / "old.zip"
        names = ["studies.json", "studies/a.json",                                 # until 22 Dec 2026; the others until 29 Dec, before bands and briefings
                 *(f"{x}/a.json" for x in ("snapshots", "trackrecord", "trackrecord-smile", "trackrecord-tradier", "trackrecord-occ", "ledger", "registered"))]
        with zipfile.ZipFile(old, "w") as z:
            for n in names:
                z.writestr(n, "{}")
        self.assertEqual(A.restore(old, self.tmp / "dest3"), {"restored": 9, "kept": 0})
        self.assertEqual(sorted(f.relative_to(self.tmp / "dest3").as_posix() for f in (self.tmp / "dest3").rglob("*") if f.is_file()), sorted(names))

    def test_restore_fills_gaps_and_never_overwrites(self):
        z = A.backup(self.tmp / "out", self.src)
        dest = self.tmp / "dest"
        (dest / "trackrecord").mkdir(parents=True)
        (dest / "trackrecord/history.csv").write_text("graded, keep me\n", encoding="utf-8")
        self.assertEqual(A.restore(z, dest), {"restored": 7, "kept": 1})
        self.assertEqual((dest / "trackrecord/history.csv").read_text(encoding="utf-8"), "graded, keep me\n")
        self.assertEqual((dest / "snapshots/NQ-OCC/20261127/a.json").read_text(encoding="utf-8"), '{"x": 1}')
        self.assertEqual(A.restore(z, dest), {"restored": 0, "kept": 8})

    def test_the_commands_reach_them(self):
        # `backup --out` and `restore` crashed before they got here: another command of the same function imported Path
        # for itself, which made the name local to all of them (26 Dec 2026)
        from gexpro.__main__ import main
        for data, args in ((self.src, ["backup", "--out", str(self.tmp / "other drive")]), (self.tmp / "new pc", ["restore", ""])):
            args[-1] = args[-1] or str(next((self.tmp / "other drive").glob("*.zip")))
            with mock.patch.object(A, "data_dir", return_value=data), mock.patch("gexsys.logfmt.basic"), mock.patch("builtins.print"):
                self.assertEqual(main(["--env-file", str(self.tmp / "none"), *args]), 0)
        self.assertEqual((self.tmp / "new pc/snapshots/NQ-OCC/20261127/a.json").read_text(encoding="utf-8"), '{"x": 1}')

    def test_restore_refuses_a_foreign_or_escaping_zip(self):
        for name in ("../evil.txt", "lse/key.json", "live_price/2026-12-28.jsonl", "snapshots/../../evil.txt"):
            bad = self.tmp / "bad.zip"
            with zipfile.ZipFile(bad, "w") as z:
                z.writestr(name, "x")
            with self.assertRaises(ValueError, msg=name):
                A.restore(bad, self.tmp / "dest2")
        self.assertFalse((self.tmp / "evil.txt").exists())


class Logs(unittest.TestCase):
    def test_rotating_10mb_x5(self):
        with tempfile.TemporaryDirectory() as d:
            root = logging.getLogger()
            before = list(root.handlers)
            path = A.setup_logs(Path(d))
            h = [x for x in root.handlers if x not in before][0]
            try:
                self.assertEqual((h.maxBytes, h.backupCount), (10 * 1024 * 1024, 5))
                logging.getLogger("gexpro.test").warning("hello")
                h.flush()
                self.assertIn('"msg":"hello"', path.read_text(encoding="utf-8"))
            finally:
                root.removeHandler(h)
                h.close()


if __name__ == "__main__":
    unittest.main()
