"""Where a thing lives, read from the code at the moment of the question: `python tools/where.py zero gamma`.

    python tools/where.py "held call walls"      a thing of the model
    python tools/where.py "What changed"         words a trader sees on a page
    python tools/where.py /api/quant             an address

The first lines answer: the code that owns it, the page that draws it, the address that serves it, the section of docs/ and the tests.
Below them, what else comes close. It keeps no list of its own: Python is read by its syntax tree, the page's code and texts by a plain scan,
addresses from the parts' routes(), names from the headings of docs/ and the labels of dashboard/index.html."""
from __future__ import annotations

import argparse
import ast
import functools
import re
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gexpro import covers  # noqa: E402

JUDGED = "touched held broke broken stalled bounced turned reached"      # what price did at a level: gexpro/level_rules.py has the rules
MOST = 40                                                    # lines of an answer
SMALL = set("a an and are at by does do for from how in is it of on or that the this to was where which who why with".split())
KIND = set("table card column row chart label button tile line number count".split())      # what a thing on a page is, seldom a part of its name
AIDE = ("tools/", "studies/", "gexsys/__main__.py", "gexpro/dev.py", "gexpro/day_replay.py", "gexpro/occ_seed.py")      # beside the app: after what it runs
OLD = re.compile(r"docs/(history|decisions)/|docs/(README|MAP|CONTRIBUTING|METHODOLOGY)\.md")
SELF = ("tools/where.py", "tests/test_where.py", "gexpro/covers.py", "tests/test_covers.py")      # they hold examples of every question


class Hit(NamedTuple):
    score: float
    file: str
    line: int
    name: str
    says: str = ""


@functools.lru_cache(None)
def words(text: str) -> tuple[str, ...]:
    """hmSnap, held_call_walls and "Held call walls" as their words, without their endings: changes, changed and change are one."""
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return tuple(re.sub(r"(?:ing|ed|es|e|(?<!s)s)$", "", w) if len(w) > 3 and w.isalpha() else w for w in re.findall(r"[a-z\d]+", text.lower()))


def squeeze(text: str) -> str:
    return re.sub(r"[^a-z\d]", "", text.lower())


class Question:
    def __init__(self, text: str):
        self.text = re.sub(r"^(?:(?:GET|POST) +)?(?:[A-Za-z]:/.*?)?(?=/(?:api|dev|health)\b)", "", text.strip())       # Git Bash makes C:/Program Files/Git/api/quant of /api/quant
        self.all = words(self.text)
        self.ws = [w for w in self.all if w not in SMALL] or self.all
        self.phrase, self.run = " ".join(self.all), squeeze(self.text)
        # the same words with anything small between them: zero gamma, zero_gamma, zeroGamma, zero-gamma
        self.near = re.compile(r"(?<![A-Za-z])" + r"s?[\W_]{0,3}".join(re.findall(r"[a-z\d]+?(?=s?(?:[^a-z\d]|$))", self.text.lower()) or ["$^"]) + r"s?(?![a-z])", re.I)

        name = r"_?".join(map(re.escape, re.findall(r"[a-z\d]+", self.text.lower()))) or "$^"
        self.key = re.compile(rf'"{name}": (?!\w+(?:\.get\(|\[)")')

    def fits(self, name: str, says: str = "") -> float:
        """How well a name answers, 0 to 100: itself, inside a longer one, all its words, then with the words said about it."""
        got = words(name)
        if got == self.all or squeeze(name) == self.run:     # tradingview is TradingView
            return 100
        have = set(got)
        if f" {self.phrase} " in f" {' '.join(got)} ":
            return 85 - min(20, 3 * (len(got) - len(self.all)))
        if have >= set(self.ws):
            return 65 - min(20, 3 * (len(got) - len(self.ws)))
        about = words(says)
        if f" {self.phrase} " in f" {' '.join(about)} ":
            return 45
        n = len(set(self.ws) & (have | set(about))) / len(set(self.ws))
        return 35 if n == 1 else 20 * n if n >= 0.5 and have & set(self.ws) else 0


def about(text: str) -> str:
    """The first sentence or two a Python file says about itself."""
    m = re.match(r'(?:#[^\n]*\n|\s)*[rR]?"""(.*?)(?:"""|\n\n)', text, re.S)
    return " ".join(m[1].split()) if m else ""


def docstring(q: Question, text: str) -> float:
    """How much a module says about it in its own first words: a line that begins with it is about it, one that only mentions it is not."""
    m = re.match(r'(?:#[^\n]*\n|\s)*[rR]?"""(.*?)"""', text, re.S)
    if not m or not all(w in m[1].lower() for w in q.ws):
        return 0
    lines = [words(x) for x in m[1].split("\n")]
    return (22 if q.near.search(m[1]) else 8) + 30 * any(x[:min(2, len(q.all))] == q.all[:2] for x in lines)


def inside(text: str, at: int) -> str:
    """The Python function or class that this place is in."""
    got = re.findall(r"^\s*(?:async )?(?:def|class) (\w+)", text[:at], re.M)
    return got[-1] if got else ""


NAMED = re.compile(r'\b(?:def|class) (\w+)|"""([^\n"]+)|^[ \t]*(\w+)(?=: | = )', re.M)


def python_things(q: Question, name: str, text: str) -> list[Hit]:
    """Every function, class, method and value of a file that fits, with its line and the first words said about it."""
    out = []
    if key := q.key.search(text):                            # a value every calculation carries under this name: {"call_wall": ...}
        out.append(Hit(50, name, line_of(text, key.start()), key[0].strip('": ')))
    said = {m[m.lastindex] for m in NAMED.finditer(text)}
    if not any(len(set(words(x)) & set(q.ws)) * 2 >= len(q.ws) for x in said):
        return out                                           # no name and no first line of words has half of them: not worth its syntax tree

    def look(body: list, inside: str) -> None:
        for x in body:
            if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                says = (ast.get_docstring(x) or "").split("\n")[0]
                if s := q.fits(x.name, says):
                    out.append(Hit(s - (4 if inside else 0) - (15 if x.name.startswith("_") else 0), name, x.lineno, inside + x.name + ("" if isinstance(x, ast.ClassDef) else "()"), says))
                if isinstance(x, ast.ClassDef):
                    look(x.body, x.name + ".")
            elif isinstance(x, (ast.Assign, ast.AnnAssign)):
                for n in covers._tops(x):
                    if n and (s := q.fits(n)) > 10:
                        out.append(Hit(s - (15 if inside else 10), name, x.lineno, inside + n))
    look(covers.facts(text).tree.body, "")
    return out


# ---- the page ----

STARTS = re.compile(r"^(?:async )?function\*? ([\w$]+)|^(?:const|let|var) ([\w$]+)", re.M)


def line_of(text: str, at: int) -> int:
    return text.count("\n", 0, at) + 1


def script_things(q: Question, name: str, text: str) -> list[Hit]:
    out = []
    for m in STARTS.finditer(text):
        what, end = m[1] or m[2], text.find("\n", m.start())
        says = text[m.end():end].partition("//")[2].strip()
        if s := q.fits(what, says):
            out.append(Hit(s - (0 if m[1] else 10), name, line_of(text, m.start()), what + ("()" if m[1] else ""), says))
    return out


def around(text: str, at: int) -> tuple[str, int]:
    """(the function or value of a script that this place is in, its line)."""
    best = None
    for m in STARTS.finditer(text, 0, at + 1):
        best = m
    return (best[1] or best[2], line_of(text, best.start())) if best else ("", 1)


class Card(NamedTuple):
    id: str
    title: str
    line: int
    ids: list
    topic: str


def cards(html: str) -> list[Card]:
    """Every page and card of dashboard/index.html: its title as a person reads it, and the ids inside it."""
    at = [m.start() for m in re.finditer(r'<[a-z]+[^>]*\sdata-card="', html)]
    out = []
    for a, b in zip(at, at[1:] + [len(html)]):
        t = html[a:b]
        head = t[:t.find(">")]
        title = re.search(r'data-card-title="([^"]+)"', head) or re.search(r"<h2[^>]*>([^<]+)", t)
        out.append(Card(re.search(r'data-card="([^"]+)"', head)[1], title[1] if title else "", line_of(html, a),
                        re.findall(r'\sid="([^"]+)"', t), (re.search(r'data-help="([^"]+)"', head) or [0, ""])[1]))
    for m in re.finditer(r'data-p="(\w+)"[^\n]*?<span>([^<]+)</span>', html):
        out.append(Card(m[1], m[2] + " page", line_of(html, m.start()), [], m[1]))
    for m in re.finditer(r'<(?:button|div|input|span|nav)[^>]*\sid="(\w+)"[^>]*>([^<\n]{3,40})?', html):         # a button, a strip: by its words, its label or its id
        label = (m[2] or "").strip() or (re.search(r'(?:aria-label|title)="([^"]{3,40})"', m[0]) or [0, ""])[1]
        if not m[1].endswith("View"):
            out.append(Card(m[1], label, line_of(html, m.start()), [m[1]], ""))
    return out


def topics(help_js: str) -> dict[str, str]:
    """What the "?" of each card says first: {topic: title and one line}."""
    return {m[1]: f"{m[2]}. {m[3] or ''}" for m in re.finditer(r'^  (\w+): \{title: "([^"]*)"(?:, tldr: "([^"]*)")?', help_js, re.M)}


def drawn_by(card: Card, js: dict[str, str]) -> list[Hit]:
    """The functions that fill a card: those that name one of its ids, a render function first."""
    found = {}
    for f, t in js.items():
        for i in card.ids:
            for m in re.finditer(rf"[\"'#`]{re.escape(i)}[\"'`\s\]]", t):
                fn, line = around(t, m.start())
                n = 3 * bool(re.match(r"render|draw", fn)) + ("innerHTML" in t[m.end():m.end() + 60]) + 1
                was = found.get((f, fn), (0, line))
                found[(f, fn)] = (was[0] + n, line)
    if not card.ids:                                         # a page: its own render function
        for f, t in js.items():
            for m in re.finditer(rf"^(?:async )?function (render{re.escape(card.id)}\w*)\(", t, re.M | re.I):
                found[(f, m[1])] = (3, line_of(t, m.start()))
    return sorted((Hit(s, f, line, fn + "()") for (f, fn), (s, line) in found.items()), key=lambda h: -h.score)


class Label(NamedTuple):
    score: float
    text: str
    file: str
    line: int
    at: int
    where: str


def written(q: Question, js: dict[str, str]) -> list[Label]:
    """Where a script of the page writes these words: as a label (">Expected stay<"), in a longer text, or about its code in a comment."""
    def seek(near: re.Pattern, less: int) -> list[Label]:
        out = []
        for f, t in js.items():
            for m in near.finditer(t):
                before, after = t[t.rfind("\n", 0, m.start()) + 1:m.start()], t[m.end():m.end() + 1]
                label = before[-1:] in tuple(">\"'`") and before and after in tuple("<\"'`:?")
                if re.search(r"[^\w\s.,'&/()-]", m[0]) or " " not in m[0] and not (label and (before[-1] == ">" or m[0][0].isupper())):
                    continue                                 # one word, or a name in the code
                s = 30 if re.search(r"(?:^|\s)//|^\s*/?\*", before) else 90 if label else 70
                s += 3 * (m[0] in q.text or m[0][0].isupper()) - 15 * f.endswith("/help.js") - 25 * f.startswith((covers.DEV, "dashboard/assets/")) - less      # help and the glossary explain it, they do not show it
                above = STARTS.search(t, m.end()) if before.startswith("//") else None      # words above a function are about that one
                fn, line = (above[1] or above[2], line_of(t, above.start())) if above else around(t, m.start())
                out.append(Label(s, m[0], f, line_of(t, m.start()), m.start(), f"in {fn}:{line}" if fn else ""))
        return out
    got = seek(q.near, 0)
    if len({x.file for x in got if x.score > 60}) > covers.FEW:        # "Zero gamma" stands everywhere: no one place is the answer
        got = [x._replace(score=x.score - 64) for x in got]
    ws = q.text.split()
    for n in range(len(ws) - 1, 2, -1) if not got else ():   # "Dealer gamma from today's trades": the script works out one of the words
        for i in range(len(ws) - n + 1):
            part = " ".join(ws[i:i + n]).lower()
            if any(part in t.lower() for t in js.values()):
                got += seek(re.compile(re.escape(part), re.I), 25)
        if got:
            break
    return sorted(got, key=lambda x: (-x.score, x.file, x.line))


def on_card(label: Label, js: dict[str, str], every: list[Card]) -> str:
    """The card this text is put on: `$("x").innerHTML = ` before it in the same statement, or the next one in the same function."""
    t, puts = js[label.file], re.compile(r"""\$\(["']([\w-]+)["']\)\.innerHTML = """)
    before = list(puts.finditer(t, max(0, t.rfind(";\n", 0, label.at)), label.at))
    end = STARTS.search(t, label.at)
    put = before[-1] if before else puts.search(t, label.at, end.start() if end else len(t))
    return next((f', on "{c.title}" ({c.id})' for c in every if put and "." in c.id and put[1] in c.ids and c.title), "")


# ---- addresses ----

def routes(py: dict[str, str]) -> dict[str, list[tuple[str, int, str]]]:
    """{address: [(file, line, what answers it)]}: from every routes(), actions() and lines(), and what gexpro/server.py answers itself."""
    out: dict[str, list] = {}
    for f, t in py.items():
        if '"/api/' not in t and '"/health"' not in t or f.startswith("tools/"):
            continue
        for x in (y for c in covers.facts(t).tree.body if isinstance(c, ast.ClassDef) for y in c.body):
            if isinstance(x, ast.FunctionDef) and x.name in ("routes", "actions", "lines"):
                local = {y.name: y.lineno for y in ast.walk(x) if isinstance(y, ast.FunctionDef)}
                for d in (y for y in ast.walk(x) if isinstance(y, ast.Dict)):
                    for k, v in zip(d.keys, d.values):
                        if isinstance(k, ast.Constant) and isinstance(k.value, str) and k.value.startswith("/"):
                            v = v.body.elts[1] if isinstance(v, ast.Lambda) and isinstance(v.body, ast.Tuple) and len(v.body.elts) == 2 else v.body if isinstance(v, ast.Lambda) else v
                            name = ast.unparse(v).removeprefix("self.").split("(")[0] if isinstance(v, (ast.Call, ast.Name, ast.Attribute)) else ""
                            here = name and re.search(rf"^\s*(?:async )?def {re.escape(name.split('.')[-1])}\(", t, re.M)
                            out.setdefault(k.value, []).append((f, local.get(name) or (line_of(t, here.start()) + here[0].count("\n") if here else k.lineno), name))
        if f == "gexpro/server.py":
            for m in re.finditer(r'"(/(?:api/|dev|health)[\w/-]*)"', t):
                out.setdefault(m[1], []).append((f, line_of(t, m.start()), "answered by the server itself"))
    return out


def asks(js: dict[str, str]) -> dict[str, list[Hit]]:
    """{address: who on the page asks for it}, by itself or by its short name in core.js (API.quant)."""
    short = {m[1]: m[2] for t in js.values() for m in re.finditer(r'(\w+): "(/api/[\w/-]+)"', t)}
    out: dict[str, list] = {}
    for f, t in js.items():
        for m in re.finditer(r"/api/[\w/-]+|\bAPI\.(\w+)", t):
            address = short.get(m[1]) if m[1] else m[0]
            if address and not re.search(r'\w: "$', t[max(0, m.start() - 4):m.start()]):
                fn, line = around(t, m.start())
                if not any((h.file, h.line) == (f, line) for h in out.setdefault(address.rstrip("/"), [])):
                    out[address.rstrip("/")].append(Hit(1, f, line, fn + "()"))
    return out


# ---- docs and tests ----

def sections(q: Question, name: str, text: str) -> list[Hit]:
    """The headings that fit, then the sections that say it most."""
    out, at = [], [(m.start(), m[2]) for m in re.finditer(r"^(#+) (.+)$", text, re.M)]
    for (a, head), b in zip(at, [x[0] for x in at[1:]] + [len(text)]):
        n = len(q.near.findall(text, a, b))
        s = max(q.fits(re.sub(r"\(.*|^[\d.]+[\w-]*\.? ", "", head)), 0.6 * q.fits(head)) + min(20, 2 * n)
        if s:
            out.append(Hit(s * (0.1 if OLD.match(name) else 1.4 if name.startswith("docs/methodology/") else 1), name, line_of(text, a), head.strip()))
    return out


def tests_for(q: Question, owners: list[str], tests: dict[str, str]) -> list[Hit]:
    """The tests that say it in their name, in the name of one of their tests, or in their text; better when they load the owner."""
    mods = [re.compile(rf"\b{re.escape(Path(o).stem)}\b") for o in owners]
    out = []
    for f, t in tests.items():
        s, best = q.fits(Path(f).stem[5:]), None
        n = len(q.near.findall(t))
        for m in re.finditer(r"^\s*def (test_\w+)", t, re.M) if n or all(w in t.lower() for w in q.ws) else ():
            fit = 0.7 * q.fits(m[1][5:])
            if fit > (best.score if best else 0):
                best = Hit(fit, f, line_of(t, m.start(1)), m[1])
        own = sum(15 - 5 * i for i, m in enumerate(mods[:3]) if m.search(t))
        s = max(s, best.score if best else 0) + min(20, 2 * n) + (own if s or best or n else own / 3)
        if s >= 5:
            out.append(Hit(s, f, best.line if best else 1, best.name if best else ""))
    return sorted(out, key=lambda h: (-h.score, h.file))


# ---- the answer ----

def ask(text: str, root: Path = ROOT) -> list[str]:
    q = Question(text)
    if not q.all:
        return ["Ask for a word: python tools/where.py zero gamma"]
    names = [n for n in covers.files(root) if n not in SELF]
    get = lambda keep: {n: covers.read(root, n) for n in names if keep(n)}
    py = get(lambda n: n.endswith(".py") and not n.startswith("tests/"))
    js = get(lambda n: re.match(r"dashboard/(js|dev)/.*\.js$|dashboard/assets/library\.js$", n))
    html = covers.read(root, "dashboard/index.html")
    docs = get(lambda n: n.endswith(".md") and n.startswith("docs/"))
    tests = get(lambda n: covers.TEST.fullmatch(n))
    served = routes(py)
    if len(q.all) > 2 and q.all[-1] in {words(k)[0] for k in KIND} and not any(q.near.search(t) for t in (html, *js.values(), *py.values(), *docs.values())):
        q = Question(q.text.rsplit(None, 1)[0])              # "first-touch table" stands nowhere, "first touch" does
    is_address = q.text.startswith("/")

    # the page: the card whose title, topic or id fits, then who draws it
    said = topics(js.get("dashboard/js/help.js", ""))
    shown = []
    every_card = cards(html)
    for c in every_card:
        s = max(q.fits(c.title.removesuffix(" page")), q.fits(c.id.split(".")[-1]) - 5, 0.8 * q.fits(c.topic), 0.65 * q.fits("", said.get(c.topic, "")) if c.topic else 0)
        if s >= 10 and not is_address:
            shown.append((s + (2 if c.title.endswith(" page") else 0), c))
    shown.sort(key=lambda x: -x[0])
    shown = [x for x in shown if x[0] >= 30] or shown[:1]    # nothing is called that: what shares a word with it
    drawn = {c.id: drawn_by(c, js) for _, c in shown[:4]}
    asking, address = asks(js), q.text.split("?")[0].rstrip("/")
    askers = [h for h in asking.get(address, []) if "/dev/" in address or not h.file.startswith("dashboard/dev/")] if is_address else []
    labels = [] if is_address else written(q, js)
    label = labels[0] if labels and labels[0].score > (shown[0][0] if shown else 0) else None      # a script writes it, and no card is called that
    first = shown[0][1] if shown and shown[0][0] >= 60 else None

    # the code
    files: dict[str, list] = {}                              # {file: [score, its things]}
    weigh = lambda f: files.setdefault(f, [0.0, []])
    for f, t in py.items():
        n = len(q.near.findall(t))
        low = t.lower()
        here = [w for w in q.ws if w in low]
        if not n and len(here) * 2 < len(q.ws) or is_address:
            continue
        stem = Path(f).stem if Path(f).stem != "__init__" else Path(f).parent.name
        if not n and len(here) < len(q.ws) and not set(words(stem)) & set(q.ws):
            continue
        things = sorted(python_things(q, f, t), key=lambda h: (-h.score, h.line))
        told = docstring(q, t)
        if len(q.all) > 1 and not things and (at := q.near.search(t, len(about(t)))) and inside(t, at.start()):      # nothing is called that, but it is said there
            things = [Hit(25, f, line_of(t, at.start()), "in " + inside(t, at.start()))]
        s = max([things[0].score if things else 0, told, q.fits(stem, about(t)), 42 if set(words(stem)) & set(q.ws) and len(here) == len(q.ws) else 0])
        s += (15 if things and q.fits(stem) else 0) + (15 if about(t).lower().startswith(("the " + q.text.lower(), q.text.lower())) else 0) + min(25, n)
        if first and stem in (first.id.split(".")[0], first.id.split(".")[-1], first.topic):       # health.py and the page called health
            s += 25
        weigh(f)[0] += s * (0.4 if f.startswith(AIDE) else 1)
        weigh(f)[1] = things
    found = [h for f, t in docs.items() for h in sections(q, f, t)]
    found.sort(key=lambda h: (-h.score, h.file, h.line))
    for h in found[:3]:                                      # a heading of the method names the file it is about
        for f in re.findall(r"`((?:gex|feeds|brief|track)[\w/]+\.py)`", h.name):
            if f in py:
                weigh(f)[0] += 25 if q.fits(h.name) >= 30 else 8
    for row in re.findall(r"^\| `([\w/.]+\.py)`[^|\n]*\|([^\n]*)", docs.get("docs/MAP.md", ""), re.M):
        if row[0] in py and q.near.search(row[1][:400]):
            weigh(row[0])[0] += 15
    if is_address:
        files.clear()
        for f, line, who in served.get(address, []):
            weigh(f)[0] = 200
            files[f][1].append(Hit(100, f, line, who if " " in who else who + "()", about(py[f])))
        found = [h._replace(score=80) for f, t in docs.items() if not OLD.match(f) for h in sections(q, f, t) if any(o in h.name for o in files)] + found
    for f, t in js.items():
        things = sorted(script_things(q, f, t), key=lambda h: (-h.score, h.line))
        if things and not is_address:
            weigh(f)[0] += things[0].score - 20 + min(8, len(q.near.findall(t)))
            files[f][1] = things
    floor = 12 if any(s > 12 for s, _ in files.values()) else 1
    ranked = sorted(((s, f, hs) for f, (s, hs) in files.items() if s > floor), key=lambda x: (-x[0], x[1]))
    top = [i for i, x in enumerate(ranked) if x[1].endswith(".py")][:2]
    if len(top) == 2 and ranked[top[1]][0] > 0.9 * ranked[top[0]][0]:      # as good as equal, and the first one loads the second: it is made there and used here
        user, maker = (ranked[i][1] for i in top)
        if maker in {f for f, _ in covers._imports(covers.facts(py[user]).parts, user, covers.Names(names)).values()}:
            ranked[top[0]], ranked[top[1]] = ranked[top[1]], ranked[top[0]]

    own = [f for _, f, _ in ranked if f.endswith(".py")][:3]
    # the address: asked for, answered by the owner, or asked by the file that draws the card
    if is_address:
        ways = [address]
    else:
        page = {first.id.split(".")[0], first.id.split(".")[-1], first.topic} if first else set()
        ways = [a for a in served if a.startswith("/api/") and (q.fits(a[5:]) >= 60 or a[5:] in page and a in asking)]
        ways += [a for a, at in served.items() for f, _, _ in at if own and f == own[0] and not a.startswith("/api/dev") and "/" not in a[5:]]
        if label and label.score >= 60:                      # what the script that writes it asks for, by its name: bias.js asks for /api/bias-history
            ways = [a for a, hs in asking.items() if a in served and set(words(a[5:])) & set(words(Path(label.file).stem)) and any(h.file == label.file for h in hs)][:2] + ways
        if not ways and (shown or own and own[0].startswith("gexsys/")):      # what the pages get with every calculation, or what Quant's page asks for
            ways = [a for a in ("/api/quant" if own and own[0].startswith("gexsys/quant/") else "/api/all",) if a in served]
    ways = list(dict.fromkeys(ways))

    def code(f: str, hs: list[Hit], n: int) -> str:
        top = "  ".join(f"{h.name}:{h.line}" for h in hs[:n]) or "(" + about(py.get(f, ""))[:100] + ")"
        return f"{f}  {top}" + (f"  {hs[0].says[:90]}" if hs and hs[0].says and n < 4 else "")

    def card(c: Card) -> str:
        by = ", ".join(f"{h.name} {h.file}:{h.line}" for h in drawn.get(c.id, [])[:2])
        return f'"{c.title or c.id}" ({c.id}) dashboard/index.html:{c.line}' + (f", drawn by {by}" if by else "")

    def way(a: str) -> str:
        return a + "  " + "; ".join(f"{f}:{line} {who}".strip() for f, line, who in served.get(a, [("nothing serves it", 0, "")])[:2])

    tested = [h for h in tests_for(q, own, tests) if not label or q.near.search(tests[h.file])]        # the page says it: only tests that say it too
    out, rest = [], []
    say = lambda head, line: out.append(f"{head:<6} {line}"[:240])
    also = lambda head, line: rest.append(f"  {head:<6} {line}"[:200])
    mine = [x for x in ranked if x[1].endswith(".py")]
    draws = [x for x in ranked if x[1].endswith(".js")]
    ranked = mine + draws
    guess = label and mine and mine[0][0] < 45 and not q.near.search(py[mine[0][1]])      # code that only shares a word with it: not first then
    if mine and not guess:
        say("code", code(mine[0][1], mine[0][2], 3))
    if set(q.ws) & set(words(JUDGED)) and not is_address:
        say("rule", "gexpro/level_rules.py  what price did at a level: each rule, the one function that decides it, who shows it")
    if label:
        say("page", f'"{label.text}" {label.file}:{label.line} {label.where}{on_card(label, js, every_card)}')
    elif shown:
        say("page", card(shown[0][1]))
    elif askers:
        say("page", ", ".join(f"{h.name} {h.file}:{h.line}" for h in askers[:3]))
    elif draws:
        say("page", code(draws[0][1], draws[0][2], 3))
    if len(out) == 2 and mine and not guess and max(label.score if label else 0, shown[0][0] if shown else 0) > 80 > mine[0][0]:
        out.reverse()                                        # the card is called that, and no code is
    if ways and (is_address or ranked or label):
        say("route", way(ways[0]) + (f"  (also {', '.join(ways[1:5])})" if ways[1:] else ""))
    if found and (found[0].score >= 5 or not out):
        say("docs", f"{found[0].file}:{found[0].line} {found[0].name}")
    if tested:
        say("tests", ", ".join(Path(h.file).stem[5:] for h in tested[:8]) + "   (python tools/run_tests.py <names>)")
    elif label:
        say("tests", f"none says it; those of the file: python tools/run_tests.py --for {label.file}")
    if not out:
        return [f'Nothing in the code is called "{q.text}". Try one word of it, or what the page says.']
    for _, f, hs in mine[0 if guess else 1:3 if guess else 6] + draws[0 if shown or askers or label else 1:4]:
        also("code", code(f, hs, 4))
    for h in (mine[0][2][3:7] if mine and not guess else ()):
        also("code", f"{h.file}:{h.line} {h.name}  {h.says[:90]}")
    for x in labels[1 if label else 0:4]:
        also("page", f'"{x.text}" {x.file}:{x.line} {x.where}')
    if labels[4:]:
        also("page", f"{len(labels) - 4} more: " + ", ".join(f"{x.file}:{x.line}" for x in labels[4:8]))
    for _, c in shown[0 if label else 1:4]:
        also("page", card(c))
    for h in askers[3:6]:
        also("page", f"{h.name} {h.file}:{h.line}")
    for h in found[1:5]:
        if h.score >= 8:
            also("docs", f"{h.file}:{h.line} {h.name}")
    for h in [h for h in tested if h.name][:4]:
        also("test", f"{h.file}:{h.line} {h.name}")
    return (out + (["also"] + rest if rest else []))[:MOST]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("words", nargs="+", help="what you look for: a word of the model, of a page, or an address")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print("\n".join(ask(" ".join(a.words))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
