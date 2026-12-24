"""cloud.yml (1.0 A4): GitHub as the database once the public site stops. Its slot gate is run here at chosen times
(EST, EDT, an early close, a holiday), and the overlap guard is held: nothing is pushed until CLOUD_WRITES=1."""
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
YML = (ROOT / ".github" / "workflows" / "cloud.yml").read_text(encoding="utf-8")


def py_block(n: int) -> str:
    block = YML.split("<<'PY'\n")[n].split("\n          PY\n", 1)[0]
    return "\n".join(l[10:] for l in block.splitlines())


def gate_source() -> str:
    return py_block(1)


def wait_at(et_iso: str) -> int:
    """Seconds the "next" job sleeps before it starts the next run, at a chosen ET time."""
    src = py_block(2).replace("datetime.now(mc.NY)", f"datetime.fromisoformat({et_iso!r}).replace(tzinfo=mc.NY)")
    assert src.count("fromisoformat") == 1
    r = subprocess.run([sys.executable, "-c", src], cwd=ROOT, capture_output=True, encoding="utf-8", check=True)
    return int(r.stdout.strip())


def slot_at(et_iso: str, force: str = "0") -> str:
    src = gate_source().replace("datetime.now(mc.NY)", f"datetime.fromisoformat({et_iso!r}).replace(tzinfo=mc.NY)")
    assert src.count("fromisoformat") == 1
    r = subprocess.run([sys.executable, "-c", src, force], cwd=ROOT, capture_output=True, encoding="utf-8", check=True)
    return r.stdout.strip()


def site_wait_at(et_iso: str, ran_s: int = 180) -> int:
    """The same for the hosted build (website.yml), whose run began ran_s seconds before."""
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo
    yml = (ROOT / ".github" / "workflows" / "website.yml").read_text(encoding="utf-8")
    src = "\n".join(l[10:] for l in yml.split('- "$started" <<\'PY\'\n')[1].split("\n          PY\n", 1)[0].splitlines())
    src = src.replace("datetime.now(mc.NY)", f"datetime.fromisoformat({et_iso!r}).replace(tzinfo=mc.NY)")
    assert src.count("fromisoformat") == 2
    began = datetime.fromisoformat(et_iso).replace(tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc) - timedelta(seconds=ran_s)
    r = subprocess.run([sys.executable, "-c", src, began.strftime("%Y-%m-%dT%H:%M:%SZ")], cwd=ROOT, capture_output=True, encoding="utf-8", check=True)
    return int(r.stdout.strip())


class HostedPace(unittest.TestCase):
    def test_every_few_minutes_while_futures_trade_hourly_on_holidays_half_days_and_weekends(self):
        """24 Dec 2026: by weekday and hour the hosted copy was built every 3 minutes after the 1:00 PM ET close, and would have been
        all through Christmas Day; each build asks Yahoo some 45 times."""
        got = {t: site_wait_at(t) for t in ("2026-12-23T11:00", "2026-12-23T09:20", "2026-12-23T03:00", "2026-12-23T17:30", "2026-12-24T12:00",
                                            "2026-12-24T15:50", "2026-12-25T11:00", "2026-12-26T11:00", "2026-12-27T17:10", "2026-12-27T18:30",
                                            "2026-12-27T16:30", "2026-07-08T15:59")}
        self.assertEqual(got, {"2026-12-23T11:00": 0, "2026-12-23T09:20": 0, "2026-12-23T03:00": 180, "2026-12-23T17:30": 180, "2026-12-24T12:00": 0,
                               "2026-12-24T15:50": 3420, "2026-12-25T11:00": 3420, "2026-12-26T11:00": 3420, "2026-12-27T17:10": 180, "2026-12-27T18:30": 180,
                               "2026-12-27T16:30": 3420, "2026-07-08T15:59": 0})


class Gate(unittest.TestCase):
    def test_a_winter_day(self):
        got = {t: slot_at(f"2026-11-30T{t}") for t in ("08:59", "09:00", "09:29", "09:30", "10:00", "10:44", "10:45",
                                                         "11:45", "12:14", "12:15", "16:05", "16:44", "16:45",
                                                         "17:15", "18:29", "18:30")}
        self.assertEqual(got, {"08:59": "", "09:00": "open", "09:29": "open", "09:30": "", "10:00": "freeze",
                               "10:44": "freeze", "10:45": "", "11:45": "midday", "12:14": "midday", "12:15": "",
                               "16:05": "close", "16:44": "close", "16:45": "", "17:15": "grade", "18:29": "grade",
                               "18:30": ""})

    def test_a_summer_day_has_the_same_et_slots(self):
        self.assertEqual([slot_at(f"2026-07-06T{t}") for t in ("09:15", "12:00", "16:30", "17:30")],
                         ["open", "midday", "close", "grade"])

    def test_the_early_close_moves_the_close_slot(self):
        self.assertEqual(slot_at("2026-11-27T13:15"), "close")
        self.assertEqual(slot_at("2026-11-27T16:15"), "")

    def test_nothing_on_a_holiday_or_weekend(self):
        self.assertEqual([slot_at(f"{d}T12:00") for d in ("2026-11-26", "2026-11-28")], ["", ""])

    def test_force_builds_any_time(self):
        self.assertEqual(slot_at("2026-11-28T03:00", "1"), "forced")


class Chain(unittest.TestCase):
    """The "next" job waits until the next slot opens (or its retry 15 minutes in), never longer than 55 minutes."""
    def test_it_wakes_for_each_slot_and_its_retry(self):
        self.assertEqual(wait_at("2026-11-30T08:30"), 30 * 60 + 30)      # the open slot at 09:00
        self.assertEqual(wait_at("2026-11-30T09:10"), 5 * 60 + 30)       # its retry at 09:15
        self.assertEqual(wait_at("2026-11-30T16:10"), 10 * 60 + 30)      # the close retry at 16:20

    def test_it_wakes_for_the_morning_save(self):
        # morning.yml's cron hardly ran, so the chain wakes inside rawsave's window (05:00 ET to the open) itself
        self.assertEqual(wait_at("2026-11-30T04:30"), 30 * 60 + 30)      # 05:00, the window opens
        self.assertEqual(wait_at("2026-11-30T05:10"), 5 * 60 + 30)       # its retry at 05:15
        self.assertEqual(wait_at("2026-11-30T07:00"), 15 * 60 + 30)      # 07:15, halfway to the open
        self.assertEqual(wait_at("2026-07-06T04:30"), 30 * 60 + 30)      # the same ET times in summer
        self.assertEqual(wait_at("2026-11-26T04:30"), 55 * 60)           # not on a holiday

    def test_an_early_close_moves_the_wake(self):
        self.assertEqual(wait_at("2026-11-27T13:00"), 5 * 60 + 30)       # 13:00 close: slot at 13:05

    def test_long_gaps_are_bridged_in_55_minute_steps(self):
        for t in ("2026-11-30T12:30", "2026-11-30T18:40", "2026-11-28T12:00", "2026-11-26T12:00"):
            self.assertEqual(wait_at(t), 55 * 60, t)

    def test_its_times_come_from_their_owners(self):
        src = py_block(2)
        for name in ("mc.rth_open_dt", "mc.rth_close_dt", "mc.is_trading_day", "archive.MIDDAY", "archive.WRITE_AFTER",
                     "FREEZE_AFTER", "rawsave.WINDOW"):
            self.assertIn(name, src)
        self.assertFalse(re.search(r"time\(\d", src))


class Workflow(unittest.TestCase):
    def test_every_run_makes_the_morning_save_without_lse(self):
        step = YML[YML.index("- name: Morning save"):YML.index("# Is a slot due?")]
        self.assertIn("python -m gexpro --log-level WARNING rawsave", step)
        self.assertIn('GEX_NO_LSE: "1"', step)
        self.assertIn("continue-on-error: true", step)                    # never stops the slot's build
        self.assertNotIn("if:", step)                                      # every run: rawsave picks its own window
        self.assertLess(YML.index("- name: Morning save"), YML.index("- name: Which slot is due"))

    def test_morning_yml_is_gone(self):
        self.assertFalse((ROOT / ".github" / "workflows" / "morning.yml").exists())

    def test_nothing_is_pushed_during_the_overlap(self):
        self.assertEqual(YML.count("git push"), 1)
        push = YML.index("git push")
        guard = YML.rindex('if [ "${{ vars.CLOUD_WRITES }}" != "1" ]; then', 0, push)
        between = YML[guard:push].splitlines()[1:-1]                      # the guard exits first; only the commit
        self.assertEqual(len(between), 1)
        self.assertIn("commit -q", between[0])
        self.assertIn("steps.due.outputs.slot == 'grade' && vars.CLOUD_WRITES == '1'", YML)    # the archive step too

    def test_no_pages(self):
        for word in ("pages", "id-token", "deploy-pages"):
            self.assertNotIn(word, YML)

    def test_the_chain_starts_only_this_workflow_from_main(self):
        # GitHub drops most scheduled runs here (30 Nov - 1 Dec 2026: 1 of about 70), so each run starts the next.
        self.assertEqual(YML.count("workflow run"), 1)
        self.assertIn('gh workflow run cloud.yml --ref main -R "${{ github.repository }}"', YML)
        self.assertIn("if: ${{ !cancelled() && github.ref == 'refs/heads/main' }}", YML)
        self.assertIn("actions: write                    # only to start the next run", YML)

    def test_only_tested_commits_are_built(self):
        self.assertIn(".github/scripts/tested_commit.py", YML)

    def test_times_come_from_their_owners(self):
        src = gate_source()
        for name in ("mc.rth_open_dt", "mc.rth_close_dt", "mc.is_trading_day", "archive.MIDDAY", "archive.WRITE_AFTER",
                     "FREEZE_AFTER"):
            self.assertIn(name, src)
        self.assertFalse(re.search(r"time\(\d", src))


class TwoSitesAtOnce(unittest.TestCase):
    """website.yml's "Save the track record", run for real in git: 24 Dec 2026, two builds saved at once and the refused one lost its deploy."""

    def setUp(self):
        self.bash = shutil.which("bash")
        if not self.bash or "system32" in self.bash.lower():         # Windows' own bash.exe is WSL's
            self.skipTest("no bash")
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name)
        self.git("init", "-q", "--bare", "-b", "track-record", "origin.git")
        self.git("clone", "-q", "origin.git", "seed")
        self.git("switch", "-q", "-c", "track-record", at="seed")
        self.commit("seed", "a.json")
        self.git("push", "-q", "origin", "track-record", at="seed")
        self.git("clone", "-q", "origin.git", "run/.track")

    def git(self, *a, at="."):
        return subprocess.run(["git", *a], cwd=self.top / at, capture_output=True, text=True, check=True).stdout.strip()

    def commit(self, at, name):
        (self.top / at / name).write_text(at, encoding="utf-8")
        self.git("add", "-A", at=at)
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", name, at=at)

    def save(self):
        yml = (ROOT / ".github" / "workflows" / "website.yml").read_text(encoding="utf-8")
        step = yml.split("- name: Save the track record", 1)[1].split("run: |\n", 1)[1].split("\n      - ", 1)[0]
        (self.top / "run" / ".track" / "today.json").write_text("this build", encoding="utf-8")
        script = "\n".join(l[10:] for l in step.splitlines())
        return subprocess.run([self.bash, "-e", "-c", script], cwd=self.top / "run", capture_output=True, text=True)

    def test_alone_it_saves(self):
        r = self.save()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("today.json", self.git("ls-tree", "--name-only", "track-record", at="origin.git"))

    def test_behind_another_build_it_goes_on_and_changes_nothing(self):
        self.commit("seed", "other.json")
        self.git("push", "-q", "origin", "track-record", at="seed")
        tip = self.git("rev-parse", "track-record", at="origin.git")
        r = self.save()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("another build saved", r.stdout)
        self.assertEqual(self.git("rev-parse", "track-record", at="origin.git"), tip)

    def test_any_other_refusal_stops_the_build(self):
        hook = self.top / "origin.git" / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8", newline="\n")
        hook.chmod(0o755)
        r = self.save()
        self.assertEqual(r.returncode, 1)
        self.assertIn("not saved", r.stdout)


if __name__ == "__main__":
    unittest.main()
