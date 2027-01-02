"""What GitHub's jobs and START.bat install is exactly what was chosen: each package stands in a requirements file with its version and the
SHA-256 of its file, and pip takes that file or none. A new version: requirements.txt says how."""
import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ("requirements.txt", "tests/requirements.txt")
PINNED = re.compile(r"[a-z][\w.-]*==\d[\w.]*( --hash=sha256:[0-9a-f]{64})+")


def lines(name: str) -> list:
    """What pip reads of a requirements file: its lines without the comments."""
    return [x for x in (ROOT / name).read_text(encoding="utf-8").splitlines() if x and not x.startswith("#")]


def pips(text: str) -> list:
    """Every command of pip in a workflow or a .bat file, up to where the next command begins; comments say nothing."""
    return [x.strip() for x in re.findall(r"\bpip[\d.]*\b[^\n;&|]*", re.sub(r"(?m)(^|\s)#.*$", "", text))]


class Packages(unittest.TestCase):
    def test_every_package_has_its_version_and_the_hash_of_its_file(self):
        for f in FILES:
            option, *packages = lines(f)
            self.assertEqual(option, "--only-binary :all:", f)
            self.assertTrue(packages, f)
            self.assertEqual([p for p in packages if not PINNED.fullmatch(p)], [], f"{f}: name==version --hash=sha256:<64 digits>, and no other option")

    def test_githubs_jobs_install_from_these_files_only(self):
        allowed = {f"pip install {q}-r {f}" for q in ("", "-q ") for f in FILES}
        found = [(w.name, p) for w in sorted((ROOT / ".github/workflows").glob("*.y*ml")) for p in pips(w.read_text(encoding="utf-8"))]
        self.assertGreater(len(found), 5)
        self.assertEqual([x for x in found if x[1] not in allowed], [], "a package gets a line with its hash in one of the two files")

    def test_start_bat_installs_from_the_same_file(self):
        self.assertEqual(pips((ROOT / "START.bat").read_text(encoding="utf-8")), ["pip install --disable-pip-version-check -q --user -r requirements.txt"])

    def test_what_a_person_types_names_its_version_too(self):
        texts = [*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md"), *(ROOT / "tools").rglob("*.py")]
        typed = [(f.name, p.strip()) for f in texts for p in re.findall(r"pip install ([^`\n]+)", f.read_text(encoding="utf-8"))]
        self.assertGreater(len(typed), 3)
        self.assertEqual([x for x in typed if not re.fullmatch(r"-r [\w/.]+|[a-z]\w*==\d[\w.]*( [a-z]\w*==\d[\w.]*)*", x[1])], [])

    def test_pyproject_names_the_same_versions(self):
        named = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
        self.assertEqual(named, [x.split(" ")[0] for x in lines("requirements.txt") if "==" in x])

    def test_a_command_is_read_as_it_will_run(self):
        self.assertEqual(pips("  # pip install a\n  - run: pip install -q b==1 && python x.py   # pip install c\n  - run: |\n      pip3 install d\n    pip-install: e\n  - run: set -o pipefail\n"),
                         ["pip install -q b==1", "pip3 install d", "pip-install: e"])


if __name__ == "__main__":
    unittest.main()
