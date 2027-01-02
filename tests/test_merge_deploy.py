"""tools/merge_deploy.py (decision 001, C4): the quiet window, what is merged and how, the next lane and the built commit. GitHub is
a stand-in here: no call leaves this computer."""
import contextlib
import io
import json
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import merge_deploy as md  # noqa: E402
from gexsys.marketcal import NY  # noqa: E402


def et(s):
    return datetime.fromisoformat(s).replace(tzinfo=NY).astimezone(timezone.utc)


class QuietWindow(unittest.TestCase):
    def test_a_normal_session(self):
        self.assertFalse(md.in_quiet_window(et("2026-11-23T08:29")))
        self.assertTrue(md.in_quiet_window(et("2026-11-23T08:30")))
        self.assertTrue(md.in_quiet_window(et("2026-11-23T16:14")))
        self.assertFalse(md.in_quiet_window(et("2026-11-23T16:15")))   # 15 min after the close

    def test_an_early_close_ends_earlier(self):
        # Fri 27 Nov 2026, the day after Thanksgiving: the cash close is 13:00
        self.assertTrue(md.in_quiet_window(et("2026-11-27T13:14")))
        self.assertFalse(md.in_quiet_window(et("2026-11-27T13:15")))

    def test_no_window_on_closed_days(self):
        self.assertFalse(md.in_quiet_window(et("2026-11-26T11:00")))   # Thanksgiving
        self.assertFalse(md.in_quiet_window(et("2026-11-28T11:00")))   # Saturday


class Waiting(unittest.TestCase):
    def test_a_failed_github_call_is_tried_again(self):
        answers = [subprocess.CalledProcessError(1, "gh", stderr="HTTP 502"), None, "success"]

        def check():
            got = answers.pop(0)
            if isinstance(got, Exception):
                raise got
            return got
        self.assertEqual(md.wait("x", check, 60, 0), "success")
        self.assertEqual(answers, [])

    def test_a_failure_that_lasts_is_named(self):
        def check():
            raise subprocess.CalledProcessError(1, "gh", stderr="HTTP 502")
        with self.assertRaisesRegex(SystemExit, "waiting for x; the last GitHub call failed: HTTP 502"):
            md.wait("x", check, 0.05, 0)


def check(conclusion="SUCCESS", at="2027-01-02T03:02:32Z", **more):
    return {"__typename": "CheckRun", "name": "tests", "workflowName": "Tests", "status": "COMPLETED" if conclusion else "IN_PROGRESS",
            "conclusion": conclusion, "startedAt": at, **more}


class Clock:
    t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds


class GitHub:
    """Pull request 12, main's tests and the deploy, as gh and git would tell them. `asked` keeps every call; `fails` gives the
    error text of a call that GitHub refuses, "" for one it takes; `address` is the merge commit's author's."""
    HEAD, MERGE = "a" * 40, "c" * 40

    def __init__(self, fails=lambda args: "", address=md.AUTHOR, **pr):
        self.fails, self.address, self.asked = fails, address, []
        self.pr = {"state": "OPEN", "author": {"login": md.OWNER}, "isCrossRepository": False, "headRefOid": self.HEAD,
                   "statusCheckRollup": [check()], "mergeCommit": None, **pr}

    def gh(self, *args):
        self.asked.append(list(args))
        if self.fails(args):
            raise subprocess.CalledProcessError(1, ["gh", *args], stderr=self.fails(args))
        what = " ".join(args[:2])
        if what == "pr view":
            return json.dumps({k: self.pr[k] for k in args[args.index("--json") + 1].split(",")})
        if what == "pr merge":
            self.pr.update(state="MERGED", mergeCommit={"oid": self.MERGE})
        elif args[0] == "api":
            return {f"repos/{md.REPO}/git/commits/{self.MERGE}": self.address + "\n"}[args[1]]
        elif what == "run list":
            return json.dumps([{"headSha": self.MERGE, "status": "completed", "conclusion": "success", "event": "push", "databaseId": 7,
                                "displayTitle": "Website (lane 9)", "createdAt": "2027-01-01T00:00:00Z"}]
                              + [{"displayTitle": "Website (lane 10)", "databaseId": 8, "createdAt": datetime.now(timezone.utc).isoformat()}]
                              * (["workflow", "run"] in [a[:2] for a in self.asked]))
        elif what == "run view":
            return json.dumps({"jobs": [{"name": n, "status": "completed", "conclusion": "success", "databaseId": 1} for n in ("build", "deploy")]})
        return ""

    def run(self, *argv):
        """(the exit code or what the tool stopped with, everything it printed)"""
        out = io.StringIO()
        with mock.patch.multiple(md, gh=self.gh, git=lambda *a: SimpleNamespace(returncode=0), time=Clock(), in_quiet_window=lambda now: False), \
                mock.patch.object(md.subprocess, "run", return_value=SimpleNamespace(stdout=f"building {self.MERGE}")), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                code = md.main(["12", *argv])
            except SystemExit as e:
                code = str(e)
        return code, out.getvalue()

    def called(self, *what):
        return [a for a in self.asked if a[:len(what)] == list(what)]


class Merging(unittest.TestCase):
    HOW = ["pr", "merge", "12", "--merge", "-R", md.REPO, "--match-head-commit", GitHub.HEAD, "--author-email", md.AUTHOR]

    def refuses(self, why, **pr):
        for argv in ([], ["--dry-run"]):
            g = GitHub(**pr)
            code, out = g.run(*argv)
            self.assertEqual(code, 1, out)
            self.assertIn(why, out)
            self.assertEqual(g.called("pr", "merge") + g.called("workflow", "run"), [])

    def test_only_an_open_pull_request_of_the_owner_from_this_repository(self):
        self.refuses("it is not open", state="CLOSED")
        self.refuses("it comes from a fork", isCrossRepository=True)
        self.refuses("it comes from a fork", isCrossRepository=None)
        for who in ({"login": "someone"}, {"login": f"{md.OWNER}x"}, {"login": ""}, None):
            self.refuses("it is not", author=who)

    def test_only_with_the_workflow_tests_passed_on_its_newest_commit(self):
        for rollup in (None, [], [check("FAILURE")], [check("CANCELLED")], [check("")],
                       [check("FAILURE", "2027-01-02T04:00:00Z"), check()], [check(), check("FAILURE", "2027-01-02T04:00:00Z")],      # the newer one counts
                       [check(workflowName="")], [check(workflowName="Another")], [check(name="tests of something else")],
                       [{"__typename": "StatusContext", "context": "tests", "state": "SUCCESS", "startedAt": "2027-01-02T04:00:00Z"}],
                       [check("FAILURE"), check(at="2027-01-02T04:00:00Z", workflowName="")]):
            self.refuses("the tests check has not passed", statusCheckRollup=rollup)
        g = GitHub(statusCheckRollup=[check(at="2027-01-02T04:00:00Z"), check("FAILURE")])
        self.assertEqual((g.run()[0], len(g.called("pr", "merge"))), (0, 1))

    def test_it_merges_the_commit_that_was_tested_under_the_noreply_address(self):
        g = GitHub()
        code, out = g.run()
        self.assertEqual((code, g.called("pr", "merge")), (0, [self.HOW]), out)
        self.assertRegex(md.AUTHOR, rf"^\d+\+{md.OWNER}@users\.noreply\.github\.com$")
        self.assertIn("it carries the noreply address: yes", out)
        self.assertEqual(len(g.called("workflow", "run", "website.yml")), 1)
        asked = [a for a in g.asked if a[:2] == ["pr", "view"]][0]                   # one answer names the commit and its checks
        self.assertLessEqual({"headRefOid", "statusCheckRollup", "author", "isCrossRepository", "state"}, set(asked[-1].split(",")))

    def test_without_the_noreply_address_nothing_is_merged(self):
        for refusal in ("unknown flag: --author-email", "HTTP 502", "GraphQL: someone@example.com cannot be used here (mergePullRequest)"):
            g = GitHub(lambda args: refusal if args[:2] == ("pr", "merge") else "")
            code, out = g.run()
            self.assertIn("PR 12 was not merged: ", code)
            self.assertEqual((g.called("pr", "merge"), g.called("workflow", "run"), "@" in code + out), ([self.HOW, self.HOW], [], False))

    def test_a_call_that_fails_once_is_made_again(self):
        failed = iter(["HTTP 502"])
        g = GitHub(lambda args: next(failed, "") if args[:2] == ("pr", "merge") else "")
        code, out = g.run()
        self.assertEqual((code, g.called("pr", "merge"), len(g.called("workflow", "run"))), (0, [self.HOW, self.HOW], 1), out)

    def test_a_merge_that_is_refused_says_why_and_deploys_nothing(self):
        g = GitHub(lambda args: "GraphQL: Head branch was modified. Ask someone@example.com (mergePullRequest)" if args[:2] == ("pr", "merge") else "")
        code, out = g.run()
        self.assertIn("PR 12 was not merged: GraphQL: Head branch was modified.", code)
        self.assertNotIn("@", code + out)
        self.assertTrue(all("--match-head-commit" in a for a in g.called("pr", "merge")))
        self.assertEqual(g.called("workflow", "run"), [])

    def test_a_number_that_is_merged_already_only_deploys(self):
        for more in ({}, {"author": {"login": "someone"}, "isCrossRepository": True, "statusCheckRollup": None}):
            g = GitHub(state="MERGED", mergeCommit={"oid": GitHub.MERGE}, **more)
            code, out = g.run()
            self.assertEqual((code, g.called("pr", "merge"), len(g.called("workflow", "run"))), (0, [], 1), out)

    def test_it_says_whether_the_merge_commit_carries_the_noreply_address(self):
        for address, answer in ((md.AUTHOR, "yes"), ("someone@example.com", "no"), ("users.noreply.github.com@example.com", "no"), ("", "no")):
            code, out = GitHub(address=address).run()
            self.assertEqual((code, out.count(f"it carries the noreply address: {answer}\n"), "@" in out), (0, 1, False), out)
        code, out = GitHub(lambda args: "HTTP 502 for someone@example.com" if "git/commits" in args[1] else "").run()
        self.assertEqual((code, "could not be read" in out, "@" in out), (0, True, False))           # and it still deploys


class Lanes(unittest.TestCase):
    def test_next_lane_is_the_highest_plus_one(self):
        self.assertEqual(md.next_lane(["Website", "Website (lane 85)", "Website (lane 87)", "Website (lane 9)"]), 88)

    def test_no_lanes_yet(self):
        self.assertEqual(md.next_lane(["Website", ""]), 3)              # the workflow's default group is lane 2


class BuiltCommit(unittest.TestCase):
    def test_reads_the_building_line(self):
        log = "2026-11-24T00:35:19.1239306Z building 95b587c\n2026-11-24T00:35:20Z done"
        self.assertEqual(md.built_sha(log), "95b587c")

    def test_missing_line(self):
        self.assertIsNone(md.built_sha("rebuilding nothing\n"))


class TestsVerdict(unittest.TestCase):
    def run_(self, sha, conclusion="success", status="completed"):
        return {"headSha": sha, "status": status, "conclusion": conclusion, "event": "push"}

    def test_its_own_run_decides(self):
        self.assertEqual(md.tests_verdict([self.run_("m")], "m", lambda s: False), "success")
        self.assertEqual(md.tests_verdict([self.run_("m", "failure")], "m", lambda s: True), "failure")
        self.assertIsNone(md.tests_verdict([self.run_("m", None, "in_progress")], "m", lambda s: True))

    def test_a_cancelled_or_missing_run_is_covered_by_a_later_passing_one(self):
        # 7 Dec 2026: PR 192's merge got no completed run (a newer push cancelled it)
        later = self.run_("n")
        self.assertEqual(md.tests_verdict([later, self.run_("m", "cancelled")], "m", lambda s: s == "n"), "success")
        self.assertEqual(md.tests_verdict([later], "m", lambda s: s == "n"), "success")

    def test_only_a_later_commit_that_contains_it_counts(self):
        self.assertIsNone(md.tests_verdict([self.run_("other")], "m", lambda s: False))       # not a descendant
        self.assertIsNone(md.tests_verdict([self.run_("n", "failure")], "m", lambda s: True))   # a failure is not a pass


if __name__ == "__main__":
    unittest.main()
