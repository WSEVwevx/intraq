"""The data map in docs/ARCHITECTURE.md ("What is kept on this PC") is whole: every store the code names in the app's data folder that this test can see has
its row there and, a folder, its line in HOLDS (gexpro/dev.py); what the backup takes is said there as it is; and every module that
walks the saved calculations itself is in the second table with its reason.

The code is read, not run: `stores` takes each path that is joined onto something (base / "x", with a constant, an f-string or a loop over
names too, base.joinpath, os.path.join, f"{base}/x", str(base) + "/x", f.with_name("x"); also after `d = base`). What it is joined onto
counts as the data folder unless ELSEWHERE says it is not, for every module or for the ones named there.

It does not see a new folder inside a store that has its row (ledger/new), a new file whose name fits a row's pattern (studies-new.json
fits studies-{series}.json), and a store joined onto a name that ELSEWHERE lists for that very module. Those rows are written by hand."""
import ast
import re
import unittest
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Optional

from gexpro.about import BACKED_UP
from gexpro.dev import HOLDS

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = ("gexsys", "feeds", "briefings", "trackrecord", "gexpro")
DOC = ROOT / "docs" / "ARCHITECTURE.md"
FILE = re.compile(r"\.\w{1,5}$")                 # a store with an ending is one file, else a folder

# what is the data folder under any other name (d = state)
HOME = re.compile(r"^(Path\()?[\w.]*\b(base|state|data_dir\(\)|state_dir\(\)|local_dir\(\))\)?$")
# what is not the data folder: the code's own folders, the hosted build's pages, a scratch folder, and a folder in a store
ELSEWHERE = {
    "ROOT", "L.ROOT", "DASHBOARD", "eng", "here", "py.parent", "self.notes", "Path.home()",
    "data", "out", "Path(out)", "Path(a.out)", "Path(a.pack)", "tmp", "Path(tmp)", "DEFINITION",
    "FOLDER", "folder(state)", "r.dir", "self.cache_dir or self.dir", "self.occ_cache", "self.occ_dir", "Path(r.occ_dir)",
    "self.raw.root", "self.store.root", "store.root", "snap_root", "snaps", "snapshots", "to", "Path(track)", "CORRECTED",
}
# ... and what one module calls by a name that is the data folder in the others
ELSEWHERE_IN = {("gexpro/components.py", "self.base"), ("gexpro/components.py", "kept.FOLDER"), ("gexsys/component.py", "base"),
                ("gexpro/context.py", "base"), ("gexpro/cloud_capture.py", "root"), ("gexpro/dev.py", "at"), ("gexpro/dev.py", "here_"),
                ("gexpro/dev.py", "self.root"), ("gexpro/ledger.py", "base"), ("gexpro/ledger.py", "self.base"), ("gexpro/ledger.py", "pastes_file(base, market, d)"),
                ("gexpro/slot_study.py", "base"), ("gexsys/providers/moomoo.py", "self.host"), ("gexpro/components.py", "lse.default_cache_dir()"), ("gexpro/window.py", "url"), ("gexsys/service.py", "root")}
# names that any module could give the data folder: a folder in a store, or a target elsewhere, only in these
ELSEWHERE_IN |= {(f"{f}.py", at) for at, files in {
    "folder": "gexsys/providers/lse_stream gexsys/providers/tradier_raw gexsys/providers/tradier_replay gexsys/session gexsys/session_move "
              "feeds/forexfactory trackrecord/files trackrecord/joined gexpro/about gexpro/archive gexpro/cloud_capture gexpro/day_replay gexpro/dev "
              "gexpro/flow_study gexpro/ledger gexpro/level_watch gexpro/passcheck gexpro/rawsave gexpro/registered gexpro/trade_stream gexpro/tradier_tape",
    "dest": "gexpro/about gexpro/cloud_capture gexpro/occ_seed gexpro/tradier_archive",
    "d": "gexsys/storage", "Path(d)": "gexpro/quant", "to": "trackrecord/files", "logs": "gexpro/window", "day_dir": "gexpro/tradier_archive",
    "raw": "gexpro/day_replay gexpro/quant", "cache": "gexsys/providers/lse_stream", "Path(cache)": "gexsys/providers/lse_stream",
    "self.cache": "gexsys/providers/lse gexsys/providers/lse_stream gexsys/providers/occ", "self.results": "gexpro/flow_study",
    "self.dir": "gexsys/quant/history briefings/component trackrecord/component trackrecord/occ_series trackrecord/tradier_series gexpro/flow_study",
    "self.folder": "gexsys/providers/lse feeds/holdings gexpro/day_replay", "self.folder()": "trackrecord/reach gexpro/page_errors"}.items() for f in files.split()}


def sources() -> dict:
    got = {f.relative_to(ROOT).as_posix(): f.read_text(encoding="utf-8") for p in (*PROGRAM, "tools") for f in sorted((ROOT / p).rglob("*.py"))}
    return {p: t for p, t in got.items() if not p.startswith("tools/") or "LOCALAPPDATA" in t}


def strings(node, env: dict) -> list:
    """What this expression can be as text, "*" for what only the run knows; [] when it is no text."""
    if isinstance(node, ast.Constant):
        return [node.value] if isinstance(node.value, str) else []
    if isinstance(node, ast.JoinedStr):
        out = [""]
        for v in node.values:
            more = strings(v, env) if isinstance(v, ast.Constant) else strings(v.value, env) or ["*"]
            out = [a + b for a in out for b in more]
        return out
    if isinstance(node, ast.IfExp):
        return strings(node.body, env) + strings(node.orelse, env)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = strings(node.left, env), strings(node.right, env)
        return [x + y for x in a or ["*"] for y in b or ["*"]] if a or b else []
    if isinstance(node, (ast.Name, ast.Attribute)):
        return env.get(ast.unparse(node), [])
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return [s for e in node.elts for s in strings(e, env)]
    if isinstance(node, ast.Dict):
        return [s for k in node.keys if k for s in strings(k, env)]
    return []


def bound(names, value, env: dict) -> dict:
    """env and what these names are now: only a name whose value can be read as text, or ("= d") that is the data folder."""
    got, home = strings(value, env), ast.unparse(value)
    mine = [t.id for t in names if isinstance(t, ast.Name)]
    env = {**{k: v for k, v in env.items() if k not in [f"= {n}" for n in mine]}, **{f"= {n}": home for n in mine if HOME.search(home)}}
    return {**env, **{n: got for n in mine}} if got else env


def assigned(nodes, env: dict) -> dict:
    for n in nodes:
        if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value:
            env = bound(n.targets if isinstance(n, ast.Assign) else [n.target], n.value, env)
    return env


def constants(trees: dict) -> dict:
    """{path: {name: what it can be}}: a module's own names, and those it imports from the others."""
    own = {p: assigned(t.body, {}) for p, t in trees.items()}
    modules = {re.sub(r"(/__init__)?\.py$", "", p).replace("/", "."): p for p in trees}
    out = {}
    for path, tree in trees.items():
        env, here = dict(own[path]), re.sub(r"\.py$", "", path).split("/")
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom):
                parent = ".".join([*here[:len(here) - n.level if n.level else 0], *([n.module] if n.module else [])])
                for a in n.names:
                    whole = modules.get(f"{parent}.{a.name}")
                    if whole:
                        env.update({f"{a.asname or a.name}.{k}": v for k, v in own[whole].items()})
                    elif parent in modules and a.name in own[modules[parent]]:
                        env[a.asname or a.name] = own[modules[parent]][a.name]
        out[path] = env
    return out


def looped(target, over, env: dict) -> dict:
    if isinstance(over, ast.Call) and isinstance(over.func, ast.Attribute) and over.func.attr in ("items", "keys"):
        over = over.func.value                                             # a dictionary's names
    return bound([target.elts[0] if isinstance(target, ast.Tuple) else target], over, env)


def joins(tree, env: dict):
    """(what is joined onto, its first part, what the names are there) of every path put together. A name is what it was last set to in
    its function, or what its loop runs over."""
    todo = [(tree, env)]
    while todo:
        node, env = todo.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            env = assigned(ast.walk(node), env)
        elif isinstance(node, ast.For):
            env = looped(node.target, node.iter, env)
        elif isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            for g in node.generators:
                env = looped(g.target, g.iter, env)
        found = joined(node, env)
        if found:
            yield *found, env
        todo += [(c, env) for c in ast.iter_child_nodes(node) if not isinstance(c, (ast.Name, ast.Constant, ast.expr_context, ast.operator))]


def joined(node, env: dict):
    """(what is joined onto, its first part) when this puts a path together, however it is written; else None."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return node.left, node.right
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "joinpath" and node.args:
        return node.func.value, node.args[0]
    if isinstance(node, ast.Call) and len(node.args) > 1 and ast.unparse(node.func) in ("os.path.join", "Path"):
        return node.args[0], node.args[1]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "with_name" and node.args:
        own = any(isinstance(n, ast.Attribute) and n.attr == "name" for n in ast.walk(node.args[0]))
        return None if own else (node.func.value, node.args[0])              # f.name + ".tmp" is the same store
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add) and isinstance(node.left, ast.Call) and ast.unparse(node.left.func) == "str" and node.left.args:
        rest = (strings(node.right, env) or [""])[0]
        return (node.left.args[0], ast.Constant(rest[1:])) if rest.startswith("/") else None
    if isinstance(node, ast.JoinedStr) and len(node.values) > 1 and isinstance(node.values[0], ast.FormattedValue):
        rest = strings(ast.JoinedStr(node.values[1:]), env)[0]
        if rest.startswith("/"):
            return node.values[0].value, ast.Constant(rest[1:])
    return None


GEXSYS = re.compile(r"^(?!(L\.)?ROOT\b).*/ 'gexsys'$")        # %LOCALAPPDATA%/gexsys, however it is written; not the code's own folder


def stores(files: dict) -> dict:
    """{store: {the modules that name it}} in the data folder: its first folder, or the file itself."""
    trees = {p: ast.parse(t) for p, t in files.items()}
    env, out = constants(trees), {}
    for path, tree in trees.items():
        for base, part, known in joins(tree, env[path]):
            if isinstance(part, ast.Constant) and not isinstance(part.value, str):
                continue                                          # a division
            at = ast.unparse(base)
            at = known.get(f"= {at}", at)
            if not GEXSYS.search(at) and (
                    path.startswith("tools/")                     # most tools work in scratch folders: only what spells the data folder out
                    or isinstance(base, ast.BinOp)                # a folder in a store
                    or "LOCALAPPDATA" in at or "__file__" in at or at in ELSEWHERE or (path, at) in ELSEWHERE_IN):
                continue
            names = strings(part, known)
            for s in names:
                if re.fullmatch(r"[a-z*][\w*.-]*", name := s.split("/")[0]) and name.strip("*") and name != "gexsys":
                    out.setdefault(name, set()).add(path)
            if not names and HOME.search(at):
                out.setdefault("? " + ast.unparse(part), set()).add(path)
    return out


# ---------------------------------------------------------------- the map itself
def section(title: str, text: str) -> list:
    """The rows of the table under this heading, each its cells."""
    m = re.search(rf"^### {re.escape(title)}$(.*?)(?=^##)", text, re.M | re.S)
    return [[c.strip() for c in r.strip("| ").split(" | ")] for r in m.group(1).splitlines() if r.startswith("| `")] if m else []


def named(row: list) -> list:
    """The stores of a row, as patterns: `ledger/{M}-{SOURCE}/{day}.jsonl` is ledger, `macro-{part}.json` is macro-*.json."""
    return [re.sub(r"\{[^}]*\}", "*", s).split("/")[0] for s in re.findall(r"`([^`]+)`", row[0])]


def missing(files: dict, text: str, holds: dict, got: Optional[dict] = None) -> list:
    """What is wrong with the map, in words. got: these files' stores, when they are known already."""
    folders, single, hosted, walks = (section(t, text) for t in ("Folders", "Single files", "Only in the hosted build", "Who walks the saved calculations itself"))
    here = [p for r in folders + single for p in named(r)]
    far = [p for r in hosted for p in named(r)]
    out = []
    for name, at in sorted((stores(files) if got is None else got).items()):
        who = f"{name} ({', '.join(sorted(at))})"
        if name.startswith("?"):
            out.append(f"{who}: write the store's name where it is joined on, or say in ELSEWHERE that this is not the data folder")
        elif not any(fnmatchcase(name, p) for p in here + far):
            out.append(f"{who}: no row in docs/ARCHITECTURE.md")
        elif not FILE.search(name) and name not in holds and name not in far:
            out.append(f"{who}: no line in HOLDS")
    known = {re.search(r"`([^`]+)`", r[0]).group(1) for r in walks}
    return out + [f"{p}: walks the saved calculations and is not in the last table" for p, t in sorted(files.items())
                  if not p.startswith("tools/") and ".chain.json" in t and p not in known]


class Map(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files, cls.doc = sources(), DOC.read_text(encoding="utf-8")
        cls.got = stores(cls.files)
        cls.folders = section("Folders", cls.doc)

    def test_every_store_is_in_the_map(self):
        self.assertEqual(missing(self.files, self.doc, HOLDS, self.got), [])

    def test_the_code_is_read(self):
        """The three ways a store is named, and one only a tool writes."""
        for name, by in (("snapshots", "gexsys/quant/edge.py"), ("live_price", "gexpro/live_price.py"), ("macro-history.json", "feeds/macro.py"),
                         ("lse", "gexsys/providers/lse.py"), ("tradier_raw_cloud", "gexpro/tradier_tape.py"), ("sessionlog", "tools/session_watch.py"),
                         ("trackrecord-occ", "gexpro/about.py"), ("studies-joined-public.json", "gexpro/quant.py")):
            self.assertIn(by, self.got.get(name, ()), name)

    def test_a_row_is_about_something(self):
        """A store that left the code leaves the map: each name still stands in the code, and each folder's line in HOLDS has a row."""
        text = "\n".join(self.files.values())
        rows = self.folders + section("Single files", self.doc) + section("Only in the hosted build", self.doc)
        self.assertEqual([p for r in rows for p in named(r) if max(p.split("*"), key=len) not in text], [])
        self.assertEqual(sorted(set(HOLDS) ^ {p for r in self.folders for p in (q.replace("*", "") for q in named(r))}), [])

    def test_a_planted_store_is_found(self):
        head = "from pathlib import Path\n"
        for plant in ('def f(base): return base / "planted" / "x.json"\n',
                      'FOLDER = "planted"\nclass A:\n    def f(self): return self.base / FOLDER / "x.json"\n',
                      'def f(state, m): return state / f"planted-{m}.json"\n',
                      'def f(home): return home / "planted"\n',                                # a name for the data folder nobody used before
                      'def f(self):\n    for x in ("ledger", "planted"):\n        (self.base / x).mkdir()\n',
                      'import os\ndef f(base): return os.path.join(base, "planted")\n',
                      'def f(base): return base.joinpath("planted")\n',
                      'def f(base): return Path(f"{base}/planted/x.json")\n',
                      'def f(state):\n    d = state\n    (d / "planted").mkdir()\n',
                      'def f(state):\n    data = Path(state)\n    return data / "planted.json"\n',          # a name that is elsewhere in every module
                      'class A:\n    def f(self): return self.dir / "planted"\n',                        # and one that is in the modules named only
                      'def f(f): return f.with_name("planted.json")\n',
                      'def f(state): return open(str(state) + "/planted.json")\n'):
            got = missing({"gexpro/new.py": head + plant}, self.doc, HOLDS)
            self.assertEqual(len(got), 1, plant)
            self.assertRegex(got[0], r"^planted[-*.\w]* \(gexpro/new\.py\): no row", plant)
        got = missing({"gexpro/new.py": head + 'def f(f): return f.with_name(f"{f.stem}-planted.json")\n'}, self.doc, HOLDS)
        self.assertEqual([g.split(" ")[0] for g in got], ["*-planted.json"])
        self.assertEqual(missing({"gexpro/new.py": head + 'def f(f): return f.with_name(f.name + ".tmp")\n'}, self.doc, HOLDS), [])
        got = missing({"gexpro/new.py": "def f(base, x): return base / x\n"}, self.doc, HOLDS)      # a name only the run knows
        self.assertEqual([g[:4] for g in got], ["? x "])
        got = missing({"tools/new.py": 'P = Path(os.environ["LOCALAPPDATA"]) / "gexsys" / "planted"\n'}, self.doc, HOLDS)
        self.assertEqual(len(got), 1)
        self.assertEqual([g.split(": ")[1] for g in missing(self.files, self.doc, {k: v for k, v in HOLDS.items() if k != "bands"}, self.got)], ["no line in HOLDS"])

    def test_a_planted_walk_is_found(self):
        got = missing({"gexpro/new.py": 'def f(d): return [x for x in d.glob("*.json") if not x.name.endswith(".chain.json")]\n'}, self.doc, HOLDS)
        self.assertEqual(got, ["gexpro/new.py: walks the saved calculations and is not in the last table"])

    def test_the_walks_named_exist(self):
        walks = section("Who walks the saved calculations itself", self.doc)
        self.assertGreater(len(walks), 9)
        for path, fn in (re.findall(r"`([^`]+)`", r[0]) for r in walks):
            self.assertRegex(self.files[path], rf"(?m)^ *def {fn}\(", path)


class Backup(unittest.TestCase):
    """What the map and /dev say of the backup is what it does."""

    def test_it_takes_folders_that_are_known(self):
        self.assertEqual([x for x in BACKED_UP if x not in HOLDS], [])

    def test_the_map_says_yes_where_it_takes_it(self):
        yes = {p for r in section("Folders", DOC.read_text(encoding="utf-8")) if r[5].startswith("yes") for p in named(r)}
        self.assertEqual(yes, set(BACKED_UP))

    def test_the_data_tab_says_what_only_the_backup_saves(self):
        for name, (_, copy) in HOLDS.items():
            if copy.startswith("only here"):
                self.assertEqual("until you run the backup" in copy, name in BACKED_UP, name)

    def test_what_may_not_leave_this_pc_is_not_in_it(self):
        self.assertEqual({"lse", "live_price", "fund_lists", "verify_smile", "studies"} & set(BACKED_UP), set())


if __name__ == "__main__":
    unittest.main()
