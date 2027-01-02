"""What a person would see wrong on a page, asked of a real browser (tests/test_browser_*.py).

tests/fixtures/replay/parts.json names, for each page, every part of index.html that had something drawn in it on the
made-up day. A part that is empty now, a card still loading, a card that says its drawing failed, a script error and a
page wider than its window are each one problem. After adding or removing a part on purpose:

    python -m tests.page_look            writes the list again; read its diff before committing it
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARTS = ROOT / "tests" / "fixtures" / "replay" / "parts.json"
PAGES = ("cockpit", "the price chart", "sandbox", "levels", "ladder", "heatmap", "screener", "bias", "track", "backtest", "quant", "strategies", "briefings", "news",
         "indicator", "library", "glossary", "health", "settings",
         "past levels", "a lesson", "a stock's chart")
# what a click further in opens, by the page's own functions
OPEN = {"cockpit": "ckSetView('director')", "the price chart": "ckSetView('chart')", "telescope": "ckSetView('telescope')", "auction": "ckSetView('auction')", "tandem": "ckSetView('tandem')", "past levels": "showPastes()", "a lesson": "openLesson('walls')", "a stock's chart": "setPage('screener'), openStockChart('NVDA')"}

LOOK = """(() => {
  const v = document.querySelector("#scChart:not([hidden])") || document.querySelector("[id$=View]:not([hidden])"), seen = e => !!e.getClientRects().length;
  const shapes = "svg path, svg rect, svg line, svg circle, svg text, canvas";
  // (a card's "?" button is not something drawn: it alone made an empty row of key levels look filled)
  const help = e => [...e.querySelectorAll(".ex")], bare = (n, s) => help(n).reduce((a, x) => a - x.textContent.trim().length, s);
  const full = e => bare(e, e.textContent.trim().length) > 0 || e.matches("svg, canvas") && e.children.length > 0 || [...e.querySelectorAll(shapes)].some(x => !x.closest(".ex"));
  const say = e => (e.closest("[data-card]") || {dataset: {}}).dataset.card || (e.closest("[id]") || {}).id || "?";
  const cards = [...v.querySelectorAll("[data-card], [data-reserve]")].filter(seen);
  return {
    view: v.id, busy: !!loading[page],
    loading: [...new Set([...v.querySelectorAll(".skeleton")].filter(seen).map(say))],
    failed: cards.filter(c => /Drawing this failed|Can't reach/.test(c.textContent)).map(c => c.dataset.card || c.id),
    parts: [...document.querySelectorAll("#ticker, #mqTrack, #status, #pageTitle"), ...v.querySelectorAll("[id]")].filter(e => seen(e) && full(e)).map(e => e.id),
    wide: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth) - innerWidth,
    across: cards.filter(c => { const r = c.getBoundingClientRect(); return r.right > innerWidth + 1 || r.left < -1; }).map(say)
  }; })()"""


def go(b, page: str) -> None:
    """Open a page the way its own menu does; Edge tests has no menu entry of its own."""
    b.js(f"""closeStockChart(), {OPEN.get(page) or f'setPage("{page}")'}, true""")


# the words on the page as it opens: folded cards shut, the notes off (tests/test_browser_pages.py, no page grows wordy); the looks' previews in Settings are pictures
WORDS = """(() => { const m = document.querySelector("main.area"), w = document.createTreeWalker(m, NodeFilter.SHOW_TEXT); let n, t = 0;
  while(n = w.nextNode()){ const e = n.parentElement; if(e.checkVisibility() && !e.closest(".ui-sw") && e.getClientRects().length && getComputedStyle(e).visibility !== "hidden") t += (n.textContent.match(/\\S+/g) || []).length; }
  return t; })()"""


def shut_folds(b) -> None:
    b.js("document.querySelectorAll('.card.fold.open .foldbtn').forEach(x => x.click()), setNotes(false), true")


def open_folds(b) -> None:
    """Every folded card open, so a card that draws nothing when it is opened is found too."""
    b.js("document.querySelectorAll('.card.fold:not(.open) .foldbtn').forEach(x => x.click()), true")


def look(b, page: str, seconds: float = 6.0, parts: list = ()) -> dict:
    """The page once it has settled: nothing loading any more and every one of `parts` there, or `seconds` later as it stands."""
    import time
    go(b, page)
    end, last = time.monotonic() + seconds, None
    while True:
        got = b.js(LOOK)
        calm = not got["busy"] and not got["loading"] and set(parts) <= set(got["parts"])      # an answer still under way shows no sign of it
        if calm and got == last or time.monotonic() > end:
            return got
        last = got
        time.sleep(0.12)


def problems(b, page: str, parts: dict | None = None, seconds: float = 6.0) -> list[str]:
    parts = parts if parts is not None else json.loads(PARTS.read_text(encoding="utf-8"))
    before = len(b.errors)
    open_folds(b)
    try:
        got = look(b, page, seconds, parts.get(page, []))
    except AssertionError as e:                          # the page's own code would not even switch to it
        return [f"{page}: {str(e).splitlines()[0]}"]
    out = [f"{page}: script error: {str(e).splitlines()[0]}" for e in b.errors[before:]]
    out += [f"{page}: {c} is still loading" for c in got["loading"]]
    out += [f"{page}: {c} says it failed" for c in got["failed"]]
    out += [f"{page}: #{i} is empty or gone" for i in parts.get(page, []) if i not in got["parts"]]
    if got["wide"] > 0 or got["across"]:
        out.append(f"{page}: {max(got['wide'], 0)} px wider than the window {got['across']}")
    return out


def static_ids() -> set:
    return set(re.findall(r'\sid="([^"]+)"', (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8"))) | {"libLive"}      # (a lesson's own figure)


def main() -> None:
    import tempfile

    from tests import replay_fixture
    from tests.browser import Browser, find
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        replay_fixture.write_day(Path(tmp))
        s, b = replay_fixture.Server(Path(tmp)), None
        try:
            s.next(replay_fixture.READY)
            b = Browser(find())
            b.open(s.url)
            b.wait("typeof data !== 'undefined' && data && !document.documentElement.classList.contains('booting')")
            known, out = static_ids(), {}
            open_folds(b)
            for p in PAGES:
                nq = look(b, p)["parts"]
                b.js('setMarket("ES"), true')
                es = look(b, p)["parts"]
                b.js('setMarket("NQ"), true')
                out[p] = sorted(set(nq) & set(es) & known)
            PARTS.write_text(json.dumps(out, indent=0) + "\n", encoding="utf-8", newline="\n")
            print({p: len(v) for p, v in out.items()})
        finally:
            if b:
                b.close()
            s.close()


if __name__ == "__main__":
    main()
