"""The hosted site is made of public data only.

The hosted build runs here as the workflow starts it (`python -m gexpro build-site`), on a made-up chain, without network and git, for a
made-up user who has all that this PC has: the three logins, START.bat's two switches and a file with a marker in every store of the app's
data folder. Neither the site nor the state that the workflow keeps for its next run may hold a marker or a login. Started as on GitHub,
it may not even open one."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from gexpro.dev import HOLDS

ROOT = Path(__file__).resolve().parents[1]
MARK = "MADE-UP-MARKER"
PRICE = 24681.35                                # a level of the made-up private records: no other number of the build is like it
PUBLIC = {"trackrecord", "trackrecord-occ-public", "occ_cache"}         # stores whose data is public; a new one counts as private until it is named here
STATES = ("tradier_tape", "tradier_archive", "trade_stream", "far_chain", "cloud_capture", "record_backup", "ledger_backup", "passcheck", "mathcheck",
          "studies-tradier", "studies-joined", "studies-joined-levels")
# how far the nightly copies are: their components are made everywhere, write nothing into the site, and no login or price is in these files
ASKED_EVERYWHERE = {"gexsys/tradier_tape.json", "gexsys/tradier_archive.json", "gexsys/cloud_capture.json"}

PROGRAM = """
import json, os, subprocess, sys
env, home, args = json.loads(sys.argv[1])
for k in ("GITHUB_ACTIONS", "GEX_NO_LSE", "GEXPRO_TRACK_DIR"):
    os.environ.pop(k, None)
os.environ.update(env)                          # not before Python has started: it finds its packages by the same folders
import tests                                    # the network is off
subprocess.run = lambda cmd, *a, **k: subprocess.CompletedProcess(cmd, 1, "", "")          # and so is git: nothing of the real records comes in
home, seen = os.path.normcase(home) + os.sep, set()
def note(event, a):
    if event in ("open", "os.listdir", "os.scandir") and isinstance(a[0], (str, os.PathLike)):
        p = os.path.normcase(os.path.abspath(a[0]))
        if p.startswith(home):
            seen.add(p[len(home):].replace(os.sep, "/"))
sys.addaudithook(note)
from gexpro.__main__ import main
code = main(["--log-level", "CRITICAL", "--env-file", "", *args])
print(json.dumps({"code": code, "seen": sorted(seen)}))
"""


def session(day: str) -> dict:
    """A plan as the private records keep it, with the marker and the made-up price in it."""
    return {"session": day, "market": "NQ", "status": "missed", "outcome": None, "why": MARK,
            "plan": {"session": day, "market": "NQ", "underlying": "NDX", "asof": f"{day}T14:00:00+00:00", "frozen_at": f"{day}T14:05:00+00:00", "ref": PRICE - 100,
                     "em": 300.0, "regime": "POSITIVE", "zg": PRICE - 200, "cw": PRICE, "pw": PRICE - 400, "ag": PRICE, "bias": MARK}}


class Build:
    """One hosted build: `made` its files and the state beside them, `seen` what it opened in the made-up user's folder."""

    def __init__(self, folder: Path, **switches):
        self.home, self.folder = folder / "home", folder
        gexsys = self.home / "local" / "gexsys"
        for name in sorted(set(HOLDS) - PUBLIC):
            self.put(gexsys / name / f"{MARK}.json", {"note": MARK, "price": PRICE})
            if name.startswith("trackrecord-"):
                self.put(gexsys / name / "sessions" / "2026-12-08_NQ.json", session("2026-12-08"))
                self.put(gexsys / name / "pastes" / "2026-12-08_NQ.txt", f"GEX1;fv=6;mkt=NQ;prov={MARK};cw={PRICE}")
        for name in STATES:
            self.put(gexsys / f"{name}.json", {"note": MARK, "why": MARK, "price": PRICE})
        for name in (".tradier_key", ".lse_key"):
            self.put(self.home / name, f"{MARK}{name}")
        self.put(self.home / ".moomoo_login", {"client": MARK, "renew": f"{MARK}-renew", "since": 1})
        config = self.put(folder / "config.json", {"market": "NQ", "source": "NDX", "provider": {"name": "synthetic", "live_clock": False},
                                                   "futures_ref": {"mode": "synthetic_basis", "factor": 1.01}, "storage": {"root": str(gexsys / "snapshots")}})
        env = {"USERPROFILE": str(self.home), "HOME": str(self.home), "LOCALAPPDATA": str(self.home / "local"), "APPDATA": str(self.home / "roaming"),
               "GEX_TRADIER": "1", "GEX_LSE": "1", **switches}
        args = ["build-site", "--config", str(config), "--out", str(folder / "made" / "site"), "--state", str(folder / "made" / "state")]
        self.run = subprocess.Popen([sys.executable, "-c", PROGRAM, json.dumps([env, str(self.home), args])], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    def put(self, path: Path, what) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(what if isinstance(what, str) else json.dumps(what), encoding="utf-8")
        return path

    def done(self) -> "Build":
        said, err = self.run.communicate(timeout=150)
        if self.run.returncode:
            raise AssertionError(err[-3000:])
        got = json.loads(said.splitlines()[-1])
        self.code, self.seen = got["code"], {p.removeprefix("local/") for p in got["seen"]}
        self.made = {p.relative_to(self.folder / "made").as_posix(): p.read_bytes() for p in (self.folder / "made").rglob("*") if p.is_file()}
        return self

    def private(self) -> list:
        """The files of the build that hold something of the made-up user's."""
        marks = [MARK.encode(), f"{PRICE}".encode()]
        return [name for name, text in self.made.items() if MARK in name or any(m in text for m in marks)]


class Hosted(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(tmp.cleanup)
        (Path(tmp.name) / "track").mkdir()
        both = [Build(Path(tmp.name) / "github", GITHUB_ACTIONS="true", GEXPRO_TRACK_DIR=str(Path(tmp.name) / "track")), Build(Path(tmp.name) / "pc")]
        cls.github, cls.pc = [b.done() for b in both]

    def test_the_build_is_a_whole_one(self):
        for b in (self.github, self.pc):
            self.assertEqual(b.code, 0)
            self.assertIn(b'"static": true', b.made["site/data/all.json"])
            self.assertTrue({"site/data/alpha-ledger.json", "site/data/sources.json", "site/data/studies.json", "site/index.html"} <= set(b.made))

    def test_nothing_of_this_pc_reaches_the_site_or_the_state_kept_for_the_next_build(self):
        self.assertEqual(self.github.private(), [])
        self.assertEqual(self.pc.private(), [], "a build by hand on the owner's PC")

    def test_as_on_github_no_login_and_no_private_store_is_opened(self):
        self.assertEqual(self.github.seen - ASKED_EVERYWHERE, set())

    def test_a_marker_would_be_found(self):
        self.pc.made["site/data/x.json"] = json.dumps({"cw": PRICE}).encode()
        self.addCleanup(self.pc.made.pop, "site/data/x.json")
        self.assertIn("site/data/x.json", self.pc.private())


if __name__ == "__main__":
    unittest.main()
