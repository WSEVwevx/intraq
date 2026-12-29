"""Which tests cover which file, read from the code itself at the moment of the question: there is no list to keep up.
`python tools/run_tests.py --for <files>`, `python tools/where.py` and the Code tab of the developer dashboard (gexpro/dev.py) all ask here.

A test covers a file when it
  names it      imports it, reads it by its path, says its path, or looks through its folder for files of its kind;
  asserts it    for the page's code and looks, which most tests read as one text (gexpro/site.py page_js, page_css): it says a function, an id or a text that is
                in this file and in few others, it says a text that the change adds or takes out (a test that forbids "cboe" says a word that no
                page file has), or it looks at the page's code as a whole;
  reaches it    Python only: code the test uses uses the changed function, any number of steps away (Reach).
"""
from __future__ import annotations

import ast
import contextlib
import fnmatch
import functools
import gc
import re
import subprocess
from collections import Counter, deque
from pathlib import Path
from typing import Callable, Iterable, NamedTuple, Optional

ROOT = Path(__file__).resolve().parents[1]
QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TEST = re.compile(r"tests/(test_\w+)\.py")
PAGE = re.compile(r"dashboard/((js|dev)/.+\.(js|css|html)|index\.html|assets/(\w+\.css|library\.js))")
DEV = "dashboard/dev/"                                       # the developer dashboard: a page of its own, at /dev
WORD = re.compile(r"[A-Za-z_$][\w$]*(?:-[\w$]+)*")
FEW = 3                                                      # a word in more page files than this says nothing about any one of them
FOLDER, EVERY = WIDE = ("looks through its folder", "goes through every page file")
LOOKS = {"glob", "rglob", "iterdir"}
SEEKS = {"assertRegex": 1, "assertNotRegex": 1, "search": 0, "findall": 0, "finditer": 0, "compile": 0}                 # which argument is the pattern
OWN = re.compile(r"[a-z][A-Z]|[-_$\d]")                      # a name somebody made up (hmSnap, ck-hm), not a word of the language
READERS = {"cockpit_js": ("price", "cockpit"), "chart_js": ("chart", "heatmap")}     # tests/util.py: a test's reader of the page's code, and the files it reads, their cuts too


def git(root: Path, *args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              creationflags=QUIET).stdout
    except OSError:
        return ""


def files(root: Path = ROOT) -> list[str]:
    """Every file of the project, new ones too, as "folder/name"."""
    got = git(root, "ls-files", "--cached", "--others", "--exclude-standard").splitlines()
    return sorted(n for n in set(got) if (root / n).is_file()) or \
        sorted(f.relative_to(root).as_posix() for f in root.rglob("*") if f.is_file() and "__pycache__" not in f.parts and ".git" not in f.parts)


def read(root: Path, name: str) -> str:
    try:
        return (root / name).read_bytes().decode("utf-8", "replace").replace("\r\n", "\n")
    except OSError:
        return ""


KEPT = {ast.Attribute, ast.Name, ast.Constant, ast.BinOp, ast.Import, ast.ImportFrom, ast.Call, ast.Assign}


class Facts:
    """What one Python file says, read once: its syntax tree, each top-level statement with the parts of it that say something, and which
    texts are docstrings (words about the code, not code)."""

    def __init__(self, text: str):
        try:
            self.tree = ast.parse(text)
        except (SyntaxError, ValueError):
            self.tree = ast.Module(body=[], type_ignores=[])
        self.notes: set[int] = set()                         # filled by the walk

    @functools.cached_property
    def tops(self) -> list[tuple[ast.stmt, list[ast.AST]]]:
        return [(x, self._parts(x)) for x in self._noted(self.tree).body]

    @functools.cached_property
    def parts(self) -> list[ast.AST]:
        return [y for _, ys in self.tops for y in ys]

    def _noted(self, x: ast.AST) -> ast.AST:
        if x.body and isinstance(x.body[0], ast.Expr) and isinstance(x.body[0].value, ast.Constant):
            self.notes.add(id(x.body[0].value))
        return x

    def _parts(self, top: ast.AST) -> list[ast.AST]:
        out, todo = [], [top]
        while todo:
            x = todo.pop()
            kind = type(x)
            if kind in KEPT:
                out.append(x)
                if kind is ast.Name or kind is ast.Constant:
                    continue                                 # nothing inside
            elif kind is ast.FunctionDef or kind is ast.ClassDef or kind is ast.AsyncFunctionDef:
                self._noted(x)
            for v in x.__dict__.values():
                if type(v) is list:
                    todo += [y for y in v if isinstance(y, ast.AST)]
                elif isinstance(v, ast.AST) and not isinstance(v, ast.expr_context):
                    todo.append(v)
        return out


facts = functools.lru_cache(None)(Facts)


def _path(x: ast.AST) -> tuple[str, bool]:
    """(ROOT / "docs" / "x.md" as "docs/x.md", whether it starts at the project's own folder)."""
    parts = []
    while isinstance(x, ast.BinOp) and isinstance(x.op, ast.Div):
        parts.append(x.right.value if isinstance(x.right, ast.Constant) and isinstance(x.right.value, str) else "*")
        x = x.left
    home = isinstance(x, ast.Name) and x.id.isupper() or any(isinstance(y, ast.Name) and y.id == "__file__" for y in ast.walk(x))
    return "/".join(reversed(parts)), home


class Names:
    """What the words of a file can mean: its modules, paths and folders."""

    def __init__(self, names: Iterable[str]):
        self.files = set(names)
        self.modules = {n[:-3].replace("/", ".").removesuffix(".__init__"): n for n in self.files if n.endswith(".py")}
        for n in self.files:                                 # tools put their own folder on the path: `import verify_smile`
            if n.endswith(".py") and re.match(r"(tools|\.github)/", n):
                for at in range(1, n.count("/") + 1):
                    self.modules.setdefault(n[:-3].split("/", at)[at].replace("/", "."), n)
        self.short: dict[str, list[str]] = {}                # "news.js" alone is enough, unless many files are called that
        self.folders: dict[str, list[str]] = {}
        for n in self.files:
            if not n.endswith(".py"):
                self.short.setdefault(n.rsplit("/", 1)[-1], []).append(n)
                self.folders.setdefault(n.rpartition("/")[0], []).append(n)

    def of(self, word: str) -> list[str]:
        """The files a word means: a module, a path, a file's own name."""
        if f := self.modules.get(word) or (word if word in self.files else None):
            return [f]
        got = self.short.get(word.rsplit("/", 1)[-1], [])
        return got if len(got) <= FEW else []

    def under(self, path: str) -> list[str]:
        """The files "configs/*" can mean: a path the code puts together from a folder and something it works out."""
        folder, _, name = path.rpartition("/")
        return fnmatch.filter(self.folders.get(folder, []), path) if folder and "*" in name else []

    def inside(self, dotted: str) -> tuple[Optional[str], str]:
        """"gexsys.levels.walls.x" as (gexsys/levels.py, "walls")."""
        parts = dotted.replace(":", ".").split(".")
        for n in range(len(parts), 0, -1):
            if f := self.modules.get(".".join(parts[:n])):
                return f, parts[n] if n < len(parts) else ""
        return None, ""


def _imports(parts: Iterable[ast.AST], name: str, known: Names) -> dict[str, tuple[str, str]]:
    """{the word used in this file: (the file, the name in it, or "" for the module)}."""
    out, home = {}, name.removesuffix(".py").split("/")[:-1]
    for x in parts:
        if isinstance(x, ast.Import):
            for a in x.names:
                if a.name in known.modules and (a.asname or "." not in a.name):
                    out[a.asname or a.name] = (known.modules[a.name], "")
        elif isinstance(x, ast.ImportFrom):
            at = ".".join([*home[:len(home) - x.level + 1], *filter(None, [x.module])]) if x.level else x.module or ""
            for a in x.names:
                f, inner = known.inside(f"{at}.{a.name}")
                if f:
                    out[a.asname or a.name] = (f, inner)
    return out


class Change(NamedTuple):
    """What a change does to a file, in small letters: its text before and after, and only the lines that differ."""
    was: str
    now: str
    out: str
    new: str

    @classmethod
    def of(cls, was: str, now: str) -> Change:
        was, now = was.lower(), now.lower()
        a, b = Counter(was.split("\n")), Counter(now.split("\n"))
        return cls(was, now, "\n".join((a - b).elements()), "\n".join((b - a).elements()))

    def moved(self, texts: list[str], patterns: list[str]) -> Optional[str]:
        """The first of these texts that the file has more often or less often than before, in any case of its letters, or the first pattern a changed line fits."""
        for x in map(str.lower, texts):
            a, b = (self.was, self.now) if "\n" in x else (self.out, self.new)
            if a.count(x) != b.count(x):
                return x
        return next((p for p in patterns if _finds(p, self.out) or _finds(p, self.new)), None)


def tests_of(names: Iterable[str], tests: dict[str, str], pages: Optional[dict[str, str]] = None, only: Optional[set[str]] = None,
             changes: Optional[dict[str, Change]] = None) -> dict[str, dict[str, str]]:
    """{file: {test: why}}: the tests that name the file, look through its folder or, with the page's code (`pages`, {file: text}), assert it."""
    known, out = Names(names), {}

    def add(file: str, test: str, why: str) -> None:
        if file != test and file in known.files:
            of, name = out.setdefault(file, {}), TEST.fullmatch(test)[1][5:]
            if name not in of or of[name] in WIDE:           # the nearest reason is the one to show
                of[name] = why
    for test, text in tests.items():
        said, parts = set(re.findall(r"[\w./-]*\w", text)), facts(text).parts
        for f, _ in _imports(parts, test, known).values():
            add(f, test, "loads it")
        for x in parts:
            if isinstance(x, ast.Import):
                said |= {a.name for a in x.names}
            elif isinstance(x, ast.BinOp) and isinstance(x.op, ast.Div):
                said.add(_path(x)[0])
                for f in known.under(_path(x)[0]):
                    add(f, test, FOLDER)
            elif isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr in LOOKS:
                folder, home = _path(x.func.value)
                like = x.args[0].value if x.args and isinstance(x.args[0], ast.Constant) else "*"
                if home and isinstance(like, str):
                    for f in fnmatch.filter(known.files, f"{folder or '*'}/{'*' if x.func.attr == 'rglob' else ''}{like}"):
                        add(f, test, FOLDER)
        for f in (f for w in said for f in known.of(w)):
            add(f, test, "names it")
        for part in (p for r in READERS if r in said for p in READERS[r]):
            for f in fnmatch.filter(known.files, f"dashboard/js/{part}.js") + fnmatch.filter(known.files, f"dashboard/js/{part}-*.js"):
                add(f, test, "reads it")
        if "ls-files" in text:
            for f in known.files:
                add(f, test, FOLDER)
    for file, why in (page_tests(tests, pages, only, changes) if pages else {}).items():
        for test, how in why.items():
            add(file, f"tests/test_{test}.py", how)
    return out


# ---- the page's code ----

def made(text: str) -> set[str]:
    """The functions and values a page file makes at its top level."""
    out = set(re.findall(r"^(?:async )?(?:function\*?|class) ([\w$]+)", text, re.M))
    for line in re.findall(r"^(?:const|let|var) (.*)", text, re.M):
        deep, flat = 0, []                                   # `const a = f(b, c), d = 1` makes a and d
        for c in line:
            deep += (c in "([{") - (c in ")]}")
            flat.append(c if deep < 1 else " ")
        out |= set(re.findall(r"(?:^|, )([\w$]+)(?= ?[=,;]|$)", "".join(flat)))
    return out


@functools.lru_cache(None)
def _asked(text: str) -> tuple[set[str], set[str], bool]:
    """(the texts in a test's code, the patterns it looks for, whether it goes through every page file or every page)."""
    said, seeks, whole = set(), set(), False
    for x in facts(text).parts:
        if isinstance(x, ast.Constant) and isinstance(x.value, str) and id(x) not in facts(text).notes:
            said.add(x.value)
        elif isinstance(x, ast.Constant) and isinstance(x.value, bytes):     # b"<title>" in what the server sent
            said.add(x.value.decode("utf-8", "replace"))
        elif isinstance(x, ast.Name) and x.id in ("page_files", "PAGES"):
            whole = True
        elif isinstance(x, ast.Call):
            f = x.func.attr if isinstance(x.func, ast.Attribute) else ""
            at = x.args[SEEKS[f]] if f in SEEKS and len(x.args) > SEEKS[f] else None
            if isinstance(at, ast.Constant) and isinstance(at.value, str):
                dots = any(isinstance(y, ast.Attribute) and y.attr in ("S", "DOTALL") for a in [*x.args, *(k.value for k in x.keywords)] for y in ast.walk(a))
                seeks.add("(?s)" * dots + at.value)
    return said, seeks, whole


CUTS = {"split", "rsplit", "partition", "rpartition", "index", "find", "rindex", "rfind", "count", "search", "match", "findall", "finditer", "group"}     # what is left of the text is no longer all of it
PLAIN = (ast.BinOp, ast.Tuple, ast.List, ast.Set, ast.Dict, ast.IfExp, ast.Starred, ast.JoinedStr, ast.FormattedValue)


class _Whole:
    """The texts and the patterns that a test looks for in the page's whole code, under whatever name it holds that (JS = page_js(),
    APP = HTML + JS, `for text in (JS, CSS)`). A part of the code (JS.split("function x(")[1]) is found by the names that cut it out."""

    def __init__(self, tree: ast.AST):
        nodes = list(ast.walk(tree))
        self.given: dict[str, list[ast.AST]] = {}            # {name: what it is given: a value, what a loop goes through, a call's arguments}
        self.names, self.texts, self.patterns = {"page_js", "page_css"}, set(), set()
        calls: dict[str, list[ast.AST]] = {}
        for x in nodes:
            if isinstance(x, ast.Call):
                calls.setdefault(_last(x.func), []).extend([*x.args, *(k.value for k in x.keywords)])
        for x in nodes:
            if isinstance(x, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.NamedExpr, ast.For, ast.comprehension)):
                for y in (y for t in getattr(x, "targets", None) or [x.target] for y in ast.walk(t)):
                    if _last(y) not in ("", "self", "cls"):
                        self.given.setdefault(_last(y), []).append(x.iter if isinstance(x, (ast.For, ast.comprehension)) else x.value)
            elif isinstance(x, ast.FunctionDef):
                self.given.setdefault(x.name, []).extend(y.value for y in ast.walk(x) if isinstance(y, ast.Return))
                for a in x.args.args:
                    self.given.setdefault(a.arg, []).extend(calls.get(x.name, []))
        while more := {n for n, xs in self.given.items() if n not in self.names and any(map(self.has, xs))}:
            self.names |= more
        for f in (x for x in nodes if isinstance(x, (ast.FunctionDef, ast.Module))):
            for x in ast.walk(f):
                for want, into in self._looks(x):
                    got = self._said(want, set())
                    into |= got if got or isinstance(f, ast.Module) else {y.value for y in ast.walk(f) if _text(y)}      # not known what it is: anything said near it

    def has(self, x: Optional[ast.AST]) -> bool:
        """Whether this is the whole code, or more."""
        if _last(x) in self.names:
            return True
        if isinstance(x, ast.Call):
            return _last(x.func) in self.names or _last(x.func) not in CUTS and any(map(self.has, [*x.args, *([x.func.value] if isinstance(x.func, ast.Attribute) else [])]))
        return isinstance(x, PLAIN) and any(map(self.has, ast.iter_child_nodes(x)))

    def _said(self, x: Optional[ast.AST], seen: set[str]) -> set[str]:
        """The texts this can be: itself, or what its names are given."""
        out = set()
        for y in ast.walk(x) if x else ():
            if _text(y):
                out.add(y.value)
            elif _last(y) in self.given and _last(y) not in seen and _last(y) not in self.names:
                seen.add(_last(y))
                for v in self.given[_last(y)]:
                    out |= self._said(v, seen)
        return out

    def _looks(self, x: ast.AST) -> list[tuple[ast.AST, set[str]]]:
        """What this part of the test looks for in the whole code."""
        if isinstance(x, ast.Compare) and isinstance(x.ops[0], (ast.In, ast.NotIn)) and self.has(x.comparators[0]):
            return [(x.left, self.texts)]
        if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.args:
            f, second = x.func.attr, x.args[1] if len(x.args) > 1 else None
            if f in ("assertIn", "assertNotIn") and self.has(second):
                return [(x.args[0], self.texts)]
            if f in ("assertRegex", "assertNotRegex") and self.has(x.args[0]) and second:
                return [(second, self.patterns)]
            if f in ("search", "match", "findall", "finditer", "split", "sub") and self.has(x.args[-1]):
                return [(x.args[0] if _last(x.func.value) == "re" else x.func.value, self.patterns)]
            if f in CUTS | {"replace"} and self.has(x.func.value):
                return [(x.args[0], self.texts)]
        return []


def _last(x: Optional[ast.AST]) -> str:
    return x.id if isinstance(x, ast.Name) else x.attr if isinstance(x, ast.Attribute) else ""


def _text(x: ast.AST) -> bool:
    return isinstance(x, ast.Constant) and isinstance(x.value, str) and 0 < len(x.value) < 400


@functools.lru_cache(None)
def _wants(text: str) -> tuple[list[str], list[str]]:
    """(the texts, of any length, that a test looks for in the page's whole code: asks for, counts or forbids; the patterns)."""
    its = _Whole(facts(text).tree)
    return sorted((w for w in its.texts if len(w.strip()) > 3 or re.search(r"[^\W_]|[^\x00-\x7f]", w)), key=lambda w: (-len(w), w)), sorted(w for w in its.patterns if re.search(r"\w{3}", w))


def _finds(pattern: str, text: str) -> bool:
    try:
        return bool(re.search(pattern, text, re.M | re.I))
    except re.error:
        return False


def page_tests(tests: dict[str, str], pages: dict[str, str], only: Optional[set[str]] = None, changes: Optional[dict[str, Change]] = None) -> dict[str, dict[str, str]]:
    """{page file: {test: why}}, from what each test that reads the page's code, or drives it in a browser, really says. A page file that no
    test says anything about gets every one of them. `only`: the page files asked for; `changes`: what was done to them."""
    readers = {TEST.fullmatch(t)[1][5:]: x for t, x in tests.items() if re.search(r"page_js|page_css|page_files|tests import browser_day", x)}
    has: dict[str, set[str]] = {}                            # {id of an element: the page files that name it}
    makes: dict[str, set[str]] = {}
    for f, t in pages.items():
        for m in re.finditer(r"""\bid=\\?["']([\w-]+)|\$\(["']([\w-]+)["']\)|["'`]#([\w-]+)""", t):
            has.setdefault(m[m.lastindex], set()).add(f)
        for w in made(t):
            makes.setdefault(w, set()).add(f)
    out: dict[str, dict[str, str]] = {f: {} for f in pages if only is None or f in only}
    if not out:
        return out
    of_dev = {t for t, x in readers.items() if re.search(r"/dev\b", x)}
    for test, text in readers.items():
        said, seeks, whole = _asked(text)
        hits: dict[str, str] = {}
        for lit in sorted(said):
            alone = lit.strip()
            for w in set(WORD.findall(lit)):
                asks = len(w) > 1 and w == alone or len(w) > 2 and (OWN.search(w) or f"{w}(" in lit) or re.search(rf"\b(?:function|const|let|var|class) {re.escape(w)}\b", lit)
                for f in makes.get(w, ()) if asks else ():
                    hits.setdefault(f, w)
                if len(has.get(w, ())) <= FEW:
                    for f in has.get(w, ()):
                        hits.setdefault(f, w)
            if len(alone) > 6 and any(lit in pages[f] for f in out):
                here = [f for f, t in pages.items() if lit in t]
                for f in here if len(here) <= FEW else ():
                    hits.setdefault(f, lit)
        for f in (f for f in out if not f.startswith(DEV) or test in of_dev):
            seen = hits.get(f) or next((p for p in sorted(seeks) if _finds(p, pages[f])), None)
            moved = changes[f].moved(*_wants(text)) if not seen and changes and f in changes else None      # a text it looks for comes or goes with the change
            if seen:
                out[f][test] = "says " + " ".join(seen.split())[:40]
            elif moved:
                out[f][test] = "seeks " + " ".join(moved.split())[:40]
            elif whole:
                out[f][test] = EVERY
    for t, text in tests.items():                            # a test that takes something from another one falls with it
        for other in re.findall(r"\btests(?:\.| import )test_(\w+)", text):
            for f in out:
                if other in out[f]:
                    out[f].setdefault(TEST.fullmatch(t)[1][5:], out[f][other])
    for f in out:
        if not any(why.startswith("says ") for why in out[f].values()):
            out[f] = {t: "no test says anything only it has" for t in (of_dev if f.startswith(DEV) else readers)} | {t: why for t, why in out[f].items() if why not in WIDE}
    return out


# ---- Python: who uses the changed function, any number of steps away ----

def symbols(text: str) -> dict[str, str]:
    """{top-level name: its code without comments and docstrings}; "" is what runs when the file is loaded."""
    out: dict[str, str] = {}
    its = Facts(text)                                        # its own copy: the docstrings are blanked in it
    tops = its.tops
    for x in ast.walk(its.tree):
        if id(x) in its.notes:
            x.value = ""
    for x, _ in tops:
        for name in _tops(x):
            out[name] = out.get(name, "") + ast.dump(x)
    return out


def _tops(x: ast.stmt) -> list[str]:
    if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [x.name]
    if isinstance(x, (ast.Assign, ast.AnnAssign)):
        got = [y.id for t in (x.targets if isinstance(x, ast.Assign) else [x.target]) for y in ast.walk(t) if isinstance(y, ast.Name)]
        return got or [""]
    if isinstance(x, (ast.Import, ast.ImportFrom)):
        return [(a.asname or a.name).split(".")[0] for a in x.names]
    return [""]


class Reach:
    """Who uses what across the project's Python: each top-level name of each file, and the names it uses. A class is one name with everything in it."""

    def __init__(self, names: Iterable[str], text: Callable[[str], str]):
        self.known, self.used = Names(names), {}             # used: {(file, name): {the (file, name) that use it}}
        self.brought: dict = {}                              # {(file, word): the module it is there}, for heavy.session_move.held()
        self.later: list = []
        for f in sorted(self.known.files):
            if f.endswith(".py"):
                self._file(f, facts(text(f)))
            elif f.endswith(".yml"):                         # a cloud job runs the code it names
                for w in set(re.findall(r"[\w./-]*\w", text(f))):
                    for g in self.known.of(w):
                        self.used.setdefault((g, "*"), set()).add((f, "*"))
        for by, through, name in self.later:
            if through in self.brought:
                self.used.setdefault((self.brought[through], name), set()).add(by)

    def _file(self, file: str, its: Facts) -> None:
        known, brought, notes = self.known, _imports(its.parts, file, self.known), its.notes
        own = {n for x, _ in its.tops for n in _tops(x)}
        for x, parts in its.tops:
            uses = set()
            inner = {id(y.value) for y in parts if isinstance(y, ast.Attribute)}
            for y in parts:
                if isinstance(y, ast.Attribute):
                    dotted, at = [y.attr], y.value
                    while isinstance(at, ast.Attribute):
                        dotted.append(at.attr)
                        at = at.value
                    if isinstance(at, ast.Name):
                        if at.id in brought:
                            f, n = brought[at.id]
                            uses |= {(f, n or dotted[-1]), (file, at.id)}
                            if n or len(dotted) > 1:
                                self.later += [((file, t), (f, n or dotted[-1]), dotted[-1 if n else -2]) for t in _tops(x)]
                        elif at.id not in own:
                            uses.add(known.inside(".".join([at.id, *reversed(dotted)])))
                elif isinstance(y, ast.Name):
                    if y.id in own:
                        uses.add((file, y.id))
                    if y.id in brought:
                        f, n = brought[y.id]
                        if n or id(y) not in inner:          # the module itself, handed on: anything in it
                            uses.add((f, n or "*"))
                elif isinstance(y, ast.BinOp) and isinstance(y.op, ast.Div):
                    path = _path(y)[0]
                    uses |= {(f, "*") for f in known.under(path) or [path] if f in known.files}
                elif isinstance(y, ast.Constant) and isinstance(y.value, str) and id(y) not in notes and len(y.value) < 200:
                    if re.fullmatch(r"[\w./-]+\.\w+", y.value) and (y.value in known.files or y.value in known.short):
                        uses |= {(f, "*") for f in known.of(y.value)}
                    elif re.fullmatch(r"\w+(\.\w+)+(:\w+)?", y.value):
                        f, n = known.inside(y.value)
                        uses.add((f, n or "*"))
                elif isinstance(y, (ast.Import, ast.ImportFrom)):
                    for word, (f, n) in _imports([y], file, known).items():
                        uses.add((f, ""))
                        if y is x and n:                     # and whoever takes it from here
                            self.used.setdefault((f, n), set()).add((file, word))
                        elif y is x:
                            self.brought[(file, word)] = f
            for n in _tops(x):
                for use in uses:
                    if use[0] and use != (file, n):
                        self.used.setdefault(use, set()).add((file, n))
        for n in own:                                        # what runs when the file is loaded can change every name in it
            self.used.setdefault((file, ""), set()).add((file, n))

    def tests(self, changed: dict[str, Optional[set[str]]]) -> dict[str, tuple[int, str]]:
        """{test: (steps away, how it gets there)} for the changed names of each file, None = all of them."""
        todo: deque = deque()
        seen: dict[tuple[str, str], tuple[int, str]] = {}
        for f, ns in changed.items():
            for use in [u for u in self.used if u[0] == f and (ns is None or u[1] in ns or u[1] == "*")]:
                seen[use] = (0, use[1] if use[1] not in ("", "*") else f)
                todo.append(use)
        out: dict[str, tuple[int, str]] = {}
        while todo:
            at = todo.popleft()
            steps, how = seen[at]
            for by in self.used.get(at, ()):
                if m := TEST.fullmatch(by[0]):
                    out.setdefault(m[1][5:], (steps + 1, how if steps == 0 else f"{at[0]} {at[1]}".strip()))
                for one in (by, (by[0], "*")):
                    if one not in seen:
                        seen[one] = (steps + 1, how)
                        todo.append(one)
        return out


# ---- the question of run_tests.py --for ----

def changed(root: Path = ROOT, base: str = "origin/main") -> tuple[str, list[str]]:
    """(the commit this work started from, the files that differ from it, new ones too)."""
    start = git(root, "merge-base", base, "HEAD").strip()
    if not start:
        return "", []
    got = git(root, "diff", "--name-only", "--no-renames", start).splitlines()
    return start, sorted({*got, *git(root, "ls-files", "--others", "--exclude-standard").splitlines()})


NEAR = 2                                                     # steps: measured on 29 Dec 2026, a test that really runs a function is among these for 99.6% of the functions


def steps(why: str) -> int:
    """How far a test of pick() is from the file: 0 when it loads it, names it or says something of it, 1 when it goes through every file."""
    far = re.search(r", (\d+) steps away$", why)
    return int(far[1]) if far else int(why in WIDE or why.startswith("uses "))


@contextlib.contextmanager
def kept():
    """Without the search for garbage: a few hundred syntax trees and nothing to throw away."""
    on = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if on:
            gc.enable()


@kept()
def pick(asked: Iterable[str], root: Path = ROOT, start: str = "") -> dict[str, dict[str, str]]:
    """{file: {test: why}} for each asked file. With `start`, the text there counts too: what a change took out is what a test may still ask for,
    and in Python only the names whose code differs count as changed."""
    names = files(root)
    have, asked = set(names), list(asked)
    text = {n: read(root, n) for n in names if n.endswith(".py")}
    tests = {n: t for n, t in text.items() if TEST.fullmatch(n)}
    old = {n: git(root, "show", f"{start}:{n}").replace("\r\n", "\n") if start else "" for n in asked}
    pages = {n: read(root, n) + "\n" + old.get(n, "") for n in have | set(asked) if PAGE.fullmatch(n)}
    changes = {n: Change.of(old[n], read(root, n)) for n in asked if n in pages and start}
    direct = tests_of(have | set(asked), tests, pages, set(asked), changes)
    code = [f for f in asked if not (TEST.fullmatch(f) or PAGE.fullmatch(f) or f.endswith(".md"))]
    reach = Reach(have | set(asked), lambda n: text.get(n) or read(root, n)) if code else None
    out = {}
    for f in asked:
        got = {TEST.fullmatch(f)[1][5:]: "is it"} if TEST.fullmatch(f) and f in have else {}
        got |= direct.get(f, {})
        names_changed = None
        if f.endswith(".py") and old[f] and f in have:
            was, now = symbols(old[f]), symbols(text[f])
            if old[f] != text[f]:                            # else it was asked for as it stands: all of it
                names_changed = {n for n in {*was, *now} if was.get(n) != now.get(n)}
        if f in code:
            for t, (steps, how) in sorted(reach.tests({f: names_changed}).items(), key=lambda x: x[1][0]):
                got.setdefault(t, f"uses {how}" + (f", {steps} steps away" if steps > 1 else ""))
        out[f] = got
    return out
