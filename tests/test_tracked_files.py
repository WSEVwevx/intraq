"""Everybody can read a file that git holds. So none has anything in it that only its owner should have: no key, token or password, by its
shape, and no folder of one user's PC (the tools take that from the PC they run on)."""
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# what a secret looks like where it is used. Beside a word such as key or token it has no shape of its own: there it is a long run of small
# letters, capitals and digits
SHAPES = {
    "GitHub token": r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}",
    "private key": r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----",
    "login in a header": r"[Bb]earer\s+(?=[A-Za-z._~+/-]*[0-9])[A-Za-z0-9._~+/-]{16,}",
    "name and password in an address": r"://[^\s/:@\"'<>\\{]{1,64}:[^\s/:@\"'<>\\{]{6,}@",
    "secret in an address": r"(?i)[?&](?:access_|refresh_|id_)?(?:token|api_?key|client_secret|secret|password)=[A-Za-z0-9._~+/%-]{12,}",
    "key of a known service": r"AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|xox[abprs]-[A-Za-z0-9-]{10,}|sk-[A-Za-z0-9_-]{20,}",
    "signed token": r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}",
    "secret beside its word": r"(?i:key|token|secret|passw(?:or)?d|login)s?[\"'`]?\s?(?:[:=]|=>)\s?[\"'`]?(?=[A-Za-z_-]*[0-9])(?=[0-9a-z_-]*[A-Z])(?=[0-9A-Z_-]*[a-z])[A-Za-z0-9_-]{24,}(?![A-Za-z0-9_.(-])",
    "folder of one user": r"Users[\\/]+[A-Za-z0-9]",
}
SHAPES = {kind: re.compile(shape) for kind, shape in SHAPES.items()}


def found(text: str) -> list:
    """The kinds a text has in it, each with its line, never the value."""
    return [f"line {text.count(chr(10), 0, m.start()) + 1}: {kind}" for kind, shape in SHAPES.items() for m in shape.finditer(text)]


class TrackedFiles(unittest.TestCase):
    def test_no_file_that_git_holds_has_a_secret_or_a_users_folder_in_it(self):
        try:
            names = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, encoding="utf-8", check=True).stdout.split("\0")
        except (OSError, subprocess.CalledProcessError):
            raise unittest.SkipTest("not a git checkout")
        files = [ROOT / n for n in names if n and (ROOT / n).is_file()]
        self.assertGreater(len(files), 400)
        got = {f.relative_to(ROOT).as_posix(): found(f.read_bytes().decode("latin-1")) for f in files}
        self.assertEqual({name: what for name, what in got.items() if what}, {},
                         "never push this: a secret that stood in a commit counts as public, so a new one is made (docs/SECURITY.md)")

    def test_every_kind_is_known_by_its_shape(self):
        run = "aB3" * 14                                       # made up, and put together here: this file is one that git holds
        for kind, text in {"GitHub token": "ghp_" + run, "private key": "-----BEGIN RSA " + "PRIVATE KEY-----",
                           "login in a header": "Authorization: Bearer " + run, "name and password in an address": "https://me:" + run + "@host",
                           "secret in an address": "https://host/?token=" + run, "key of a known service": "AKIA" + "AB12" * 4,
                           "signed token": ".".join(("eyJ" + run, "eyJ" + run, run)), "secret beside its word": 'api_key = "' + run + '"',
                           "folder of one user": r"C:\Users" + r"\someone"}.items():
            self.assertIn(f"line 2: {kind}", found("\n" + text), kind)
        self.assertEqual(found(r"Path.home(), C:\Users\<you>, {Path.home().name}, key = stored_key(name), token=None, sha256 = " + "0a1b" * 16), [])

    def test_a_careless_add_takes_nothing_private(self):
        """.gitignore knows the names of logins, keys, logs, data and notes, and hides no file that git holds: a later change to that one would be lost without a word."""
        ask = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, encoding="utf-8").stdout.split()
        private = [".env", ".env.local", "my.env", ".tradier_key", ".lse_key", ".moomoo_login", ".moomoo_login.tmp", "docs/server.pem", "id_rsa", "id_ed25519.pub", "gexpro/app.log",
                   "trades.db", "trades.sqlite3", "backup-2026-12-31.zip", "notes/a.md", "notes.bak/a.md", "notes-old/a.md", "data/a.json", "data.copy/a.json", "scratch/a.py",
                   "snapshots/NQ/a.json", ".state/a.json", "_site/data/all.json", ".claude/settings.local.json", ".claude/worktrees/one/README.md"]
        if not ask("rev-parse", "--git-dir"):
            raise unittest.SkipTest("not a git checkout")
        self.assertEqual(ask("check-ignore", "--no-index", *private, ".env.example", "tests/test_data_map.py", "docs/DATA_PROVIDERS.md"), private)
        self.assertEqual(ask("ls-files", "-i", "-c", "--exclude-standard"), [])


if __name__ == "__main__":
    unittest.main()
