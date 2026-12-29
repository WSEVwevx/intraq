"""The documents hold together (the owner, 26 Dec 2026: "super organized", also for people who open this project for the first time):
every link in them leads somewhere, every file they name exists, every document is in the index, and every part the app can
run has its row in docs/ARCHITECTURE.md. The skills count as documents: a session follows their commands word for word."""
import inspect
import re
import unittest
from pathlib import Path

from gexpro import components

ROOT = Path(__file__).resolve().parents[1]
NOW = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")), *sorted((ROOT / "docs/methodology").glob("*.md")), *(ROOT / d / "README.md" for d in ("tests", "tools", "studies")),
       *sorted((ROOT / ".claude/skills").glob("*/SKILL.md"))]
PAST = [*sorted((ROOT / "docs/decisions").glob("*.md")), *sorted((ROOT / "docs/history").glob("*.md")), ROOT / "CHANGELOG.md"]


def text(f: Path) -> str:
    return f.read_text(encoding="utf-8")


def slug(heading: str) -> str:
    """The name GitHub gives a heading in a link."""
    plain = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    return re.sub(r"[^\w\- ]", "", plain.strip().lower()).replace(" ", "-")


def anchors(f: Path) -> set:
    body, out = re.sub(r"^```.*?^```", "", text(f), flags=re.M | re.S), {}
    names = set()
    for h in re.findall(r"^#{1,6} (.+)$", body, re.M):
        s = slug(h)
        names.add(s if s not in out else f"{s}-{out[s]}")
        out[s] = out.get(s, 0) + 1
    return names


def links(f: Path) -> list:
    """[(file, anchor)] of the links to other places in the project."""
    body = re.sub(r"^```.*?^```", "", text(f), flags=re.M | re.S)
    out = []
    for target in re.findall(r"\]\(([^)\s]+)\)", re.sub(r"`[^`\n]*`", "", body)):
        if re.match(r"[a-z]+:", target):
            continue
        path, _, anchor = target.partition("#")
        out.append(((f.parent / path).resolve() if path else f, anchor))
    return out


class Links(unittest.TestCase):
    def test_every_link_leads_somewhere(self):
        found = [(f, *x) for f in NOW + PAST for x in links(f)]
        self.assertGreater(len(found), 60)
        gone = [f"{f.relative_to(ROOT).as_posix()}: {to.name}" for f, to, _ in found if not to.exists()]
        self.assertEqual(gone, [])
        lost = [f"{f.relative_to(ROOT).as_posix()}: {to.name}#{a}" for f, to, a in found if a and to.suffix == ".md" and a not in anchors(to)]
        self.assertEqual(lost, [], "no such heading")

    def test_the_heading_names_are_githubs(self):
        self.assertEqual(slug("4a. The forward, per expiry (Tradier's chain)"), "4a-the-forward-per-expiry-tradiers-chain")
        self.assertEqual(slug("A trading day, by the clock"), "a-trading-day-by-the-clock")


class Files(unittest.TestCase):
    def test_every_file_a_living_document_names_exists(self):
        gone = []
        for f in NOW:
            for p in re.findall(r"`((?:[\w.-]+/)+[\w.-]+\.(?:py|js|css|html|json|md|yml|pine|bat))`", text(f)):
                if p.startswith(("data/", "notes/", "_site/")):         # made by the build, or never in the repository
                    continue
                if not (ROOT / p).exists() and not (f.parent / p).exists():
                    gone.append(f"{f.relative_to(ROOT).as_posix()}: {p}")
        self.assertEqual(gone, [])

    def test_every_command_names_a_tool_that_exists(self):
        named = {t for f in NOW for t in re.findall(r"python (tools/[\w/]+\.py)", text(f))}
        self.assertGreater(len(named), 3)
        self.assertEqual(sorted(t for t in named if not (ROOT / t).exists()), [])


class TheWayOfWorking(unittest.TestCase):
    def test_the_change_skill_stays_short(self):
        # it is read before every change: a new line takes the place of an old one (the owner, 29 Dec 2026: "no bloat"). Its lines are
        # long, so their number alone holds nothing
        skill = text(ROOT / ".claude/skills/change/SKILL.md")
        self.assertLessEqual(len(skill.splitlines()), 40)
        self.assertLessEqual(len(skill.encode("utf-8")), 6 * 1024)


class Index(unittest.TestCase):
    def test_every_document_is_in_the_index(self):
        index = ROOT / "docs/README.md"
        listed = {to for to, _ in links(index)}
        missing = [f.relative_to(ROOT).as_posix() for f in (ROOT / "docs").rglob("*.md") if f != index and f.resolve() not in listed]
        self.assertEqual(sorted(missing), [], "add a line for each to docs/README.md")

    def test_every_tool_is_in_the_tools_guide(self):
        guide = text(ROOT / "tools/README.md")
        self.assertEqual([f.name for f in sorted((ROOT / "tools").glob("*.py")) if f.name not in guide], [])


class Components(unittest.TestCase):
    def test_every_component_has_its_row(self):
        page = text(ROOT / "docs/ARCHITECTURE.md")
        parts = {f"{c.__module__}.{c.__name__}" for c in vars(components).values()
                 if inspect.isclass(c) and all(hasattr(c, m) for m in ("routes", "start", "name"))}
        self.assertGreater(len(parts), 20)
        self.assertEqual(sorted(p for p in parts if f"`{p}`" not in page), [], "add a row for each to docs/ARCHITECTURE.md")


if __name__ == "__main__":
    unittest.main()
