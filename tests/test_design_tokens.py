"""The design system (docs/style.md): every colour, space and radius on the site comes from a token in terminal.css."""
import math
import re
import unittest
from pathlib import Path
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "dashboard" / "assets" / "terminal.css").read_text(encoding="utf-8")
TOKEN_BLOCKS = re.compile(r':root(\[data-ui="\w+"\])?(\[data-theme="light"\]|:not\(\[data-theme="light"\]\))?\{[^}]*\}')
RULES = TOKEN_BLOCKS.sub("", CSS)                     # everything but the token blocks: the site's two and those of the looks
BLOCK = {m.group(0).split("{")[0]: m.group(0) for m in reversed(list(TOKEN_BLOCKS.finditer(CSS)))}      # by selector; the first of each
ROSE = ':root[data-ui="rose"]'
RAW_SPACING_LEFT = 261                                # off-grid px spacing still in RULES: may only go down


def colour(v):
    """(r, g, b, alpha), 0..1 sRGB, for hex, rgb()/rgba() or oklch(); None for anything else."""
    v = v.strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", v):
        return tuple(int(v[i:i + 2], 16) / 255 for i in (1, 3, 5)) + (1.0,)
    m = re.fullmatch(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+)\s*)?\)", v)
    if m:
        return tuple(int(m.group(i)) / 255 for i in (1, 2, 3)) + (float(m.group(4) or 1),)
    m = re.fullmatch(r"oklch\(\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*(?:/\s*([\d.]+)\s*)?\)", v)
    if not m:
        return None
    L, C, h = (float(m.group(i)) for i in (1, 2, 3))
    a, b = C * math.cos(math.radians(h)), C * math.sin(math.radians(h))      # OKLab, then linear sRGB (Ottosson 2020)
    l_, m_, s_ = (L + .3963377774 * a + .2158037573 * b, L - .1055613458 * a - .0638541728 * b,
                  L - .0894841775 * a - 1.2914855480 * b)
    l, mm, s = l_ ** 3, m_ ** 3, s_ ** 3
    lin = (4.0767416621 * l - 3.3077115913 * mm + .2309699292 * s, -1.2684380046 * l + 2.6097574011 * mm - .3413193965 * s,
           -.0041960863 * l - .7034186147 * mm + 1.7076147010 * s)
    enc = lambda x: 12.92 * x if x <= .0031308 else 1.055 * x ** (1 / 2.4) - .055
    return tuple(min(1.0, max(0.0, enc(max(0.0, x)))) for x in lin) + (float(m.group(4) or 1),)


def sheets():
    """(name, every token as the page has it, the least contrast a level's colour may have) of dark, light and each look with colours of its own."""
    tok = lambda *sel: {k: v for s in sel for k, v in re.findall(r"(--[a-z0-9-]+):([^;]+);", BLOCK[s])}
    day = ':root[data-theme="light"]'
    own = lambda ui, least: ((ui + " dark", tok(":root", f':root[data-ui="{ui}"]', f':root[data-ui="{ui}"]:not([data-theme="light"])'), least),
                             (ui + " light", tok(":root", day, f':root[data-ui="{ui}"]', f':root[data-ui="{ui}"][data-theme="light"]'), 4.5))
    return (("dark", tok(":root"), 3.8), ("light", tok(":root", day), 3.8), *own("rose", 3.8), *own("blueprint", 4.5), *own("salmon", 4.5))


def lab(c):
    """OKLab (Ottosson 2020) of an sRGB colour: the plain distance between two is how different they look."""
    r, g, b = (x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c[:3])
    l = (.4122214708 * r + .5363325363 * g + .0514459929 * b) ** (1 / 3)
    m = (.2119034982 * r + .6806995451 * g + .1073969566 * b) ** (1 / 3)
    s = (.0883024619 * r + .2817188376 * g + .6299787005 * b) ** (1 / 3)
    return (.2104542553 * l + .7936177850 * m - .0040720468 * s, 1.9779984951 * l - 2.4285922050 * m + .4505937099 * s,
            .0259040371 * l + .7827717662 * m - .8086757660 * s)


def lum(c):
    lin = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c[:3]]
    return .2126 * lin[0] + .7152 * lin[1] + .0722 * lin[2]


class DesignTokens(unittest.TestCase):
    def test_a_4px_spacing_scale(self):
        got = dict(re.findall(r"--sp-(\d):(\d+)px", BLOCK[":root"]))
        self.assertEqual(sorted(got), [str(i) for i in range(1, 9)])
        self.assertTrue(all(int(v) % 4 == 0 for v in got.values()), got)
        self.assertEqual([int(got[str(i)]) for i in range(1, 9)], sorted(int(v) for v in got.values()))

    def test_rose_keeps_its_own_letters_and_space(self):
        # the owner made it small and close on purpose (26 Dec 2026): a new scale for the other looks must not move it
        steps = lambda s: {k: float(v) for k, v in re.findall(r"--((?:fs|sp)-\w+):([\d.]+)px", BLOCK[s])}
        own, usual = steps(ROSE), steps(":root")
        self.assertEqual(set(own), set(usual))
        self.assertEqual([k for k in own if own[k] >= usual[k]], [])

    def test_spacing_comes_from_the_scale(self):
        # on-grid values are tokens (2026-11-29: 187 swapped, same computed values). The off-grid rest (10px, 6px...)
        # is pinned and may only shrink: snapping it changes the layout, so it waits for a sweep with the owner.
        props = r"(?:margin|padding|gap|row-gap|column-gap|(?:margin|padding)-(?:top|bottom|left|right|inline|block))"
        vals = [m.group(1) for m in re.finditer(r"(?<![-\w])" + props + r"\s*:\s*([^;}]+)", RULES)]
        px = [int(v) for x in vals for v in re.findall(r"(?<![\w.(-])(\d+)px", x)]
        self.assertEqual([v for v in px if v in (4, 8, 12, 16, 20, 24, 32, 40)], [], "use var(--sp-N)")
        self.assertLessEqual(len(px), RAW_SPACING_LEFT)

    def test_three_radii_and_nothing_else(self):
        self.assertEqual(sorted(set(re.findall(r"--r-(\d):", CSS))), ["1", "2", "3"])
        for decl in re.findall(r"border-radius:([^;}]+)", RULES):
            for part in decl.split():
                self.assertRegex(part, r"^(var\(--r-[123]\)|0|50%|999px)(!important)?$", decl)   # circles and pills are shapes, not radii

    def test_no_colour_outside_the_tokens(self):
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", RULES), [])
        self.assertEqual(re.findall(r"rgba?\((?!var\()[^)]*\)", RULES), [])
        self.assertEqual(re.findall(r"\b(?:oklch|oklab|lch|lab|hsla?|hwb|color)\([^)]*\)", RULES), [])

    def test_every_colour_token_exists_in_both_themes(self):
        blocks = [m.group(0) for m in TOKEN_BLOCKS.finditer(CSS)]
        dark, light = blocks[0], next(b for b in blocks if b.startswith(':root[data-theme="light"]'))
        names = lambda block: set(re.findall(r"(--[a-z0-9-]+):", block))
        themed = {"--page", "--panel", "--panel2", "--raise", "--ink", "--ink2", "--ink3", "--ink4", "--pos", "--neg", "--zg", "--warn", "--card-shadow"}
        self.assertLessEqual(themed, names(dark))
        self.assertLessEqual(themed, names(light))

    def test_every_text_tier_reads_on_every_surface(self):
        ratio = lambda a, b: (max(lum(a), lum(b)) + .05) / (min(lum(a), lum(b)) + .05)
        for sheet, tokens, least in sheets():
            tok = {k: colour(v) for k, v in tokens.items()}
            for ink in ("--ink", "--ink2", "--ink3", "--ink4", "--good", "--warn", "--bad", "--prompt", "--bad-fg", "--high-fg"):
                for surface in ("--page", "--panel", "--panel2", "--raise"):
                    self.assertIsNotNone(tok[ink], ink)
                    self.assertEqual(tok[ink][3], 1.0, ink)           # text is opaque: translucency would hide a failure
                    self.assertGreaterEqual(ratio(tok[ink], tok[surface]), 4.5, (ink, surface, sheet))
            # the level colours (call wall, put wall, zero gamma) are drawn as text too. On 2026-11-29 they met AA (4.5)
            # on the page and panel but only the large-text bar (3:1) on panel2 and raise (worst 3.82): a palette
            # change for the owner. Pinned here so they cannot get worse; Rose's light ones were made to pass 4.5 (27 Dec 2026).
            for ink in ("--pos", "--neg", "--zg"):
                for surface in ("--page", "--panel", "--panel2", "--raise"):
                    self.assertGreaterEqual(ratio(tok[ink], tok[surface]), least, (ink, surface, sheet))

    def test_the_colours_that_mean_something_are_told_apart(self):
        # calls, puts, zero gamma, good, bad and late: no two may look alike in any look or theme. Puts and "bad" in the first dark
        # sheet are the closest pair there is (7); a new sheet has to do better
        far = lambda t, a, b: 100 * math.dist(lab(colour(t[a])), lab(colour(t[b])))
        names = ("--pos", "--neg", "--zg", "--good", "--bad", "--warn")
        for sheet, tokens, _ in sheets():
            near = min((far(tokens, a, b), a, b) for i, a in enumerate(names) for b in names[i + 1:])
            self.assertGreaterEqual(near[0], 6 if sheet in ("dark", "light") else 10, (sheet, near))

    def test_the_oklch_reader_matches_known_colours(self):
        # white, black, and the published OKLCH of pure red and pure blue (CSS Color 4), each within 1/255 per channel
        for v, rgb in (("oklch(1 0 0)", (1, 1, 1)), ("oklch(0 0 0)", (0, 0, 0)),
                       ("oklch(0.62796 0.25768 29.2339)", (1, 0, 0)), ("oklch(0.45201 0.31321 264.052)", (0, 0, 1))):
            for g, e in zip(colour(v)[:3], rgb):
                self.assertAlmostEqual(g, e, delta=1 / 255, msg=v)

    def test_every_colour_token_parses(self):
        # a colour token is hex, rgb()/rgba() or oklch(), or built from other tokens: nothing the contrast test can't read
        skip = ("--fs-", "--sp-", "--r-", "--t-", "--ease", "--sans", "--mono", "--num", "--head", "--top", "--nav", "--mq", "--side", "--tick", "--sbx-gap", "--row", "--stack", "--ck-", "--card-shadow", "--fg-rgb")
        for block in (m.group(0) for m in TOKEN_BLOCKS.finditer(CSS)):
            for name, v in re.findall(r"(--[a-z0-9-]+):([^;]+);", block):
                if not name.startswith(skip):
                    self.assertTrue(colour(v) is not None or v.strip().startswith(("var(", "rgba(var(", "color-mix(")), (name, v))

    def test_surfaces_ink_and_states_are_oklch(self):
        blocks = [m.group(0) for m in TOKEN_BLOCKS.finditer(CSS)]
        for block in (blocks[0], next(b for b in blocks if b.startswith(':root[data-theme="light"]'))):
            tok = dict(re.findall(r"(--[a-z0-9-]+):([^;]+);", block))
            for name in ("--page", "--panel", "--panel2", "--raise", "--ink", "--ink2", "--ink3", "--ink4", "--good", "--warn", "--bad"):
                self.assertTrue(tok[name].strip().startswith("oklch("), (name, tok[name]))

    def test_no_inline_styles_in_the_page(self):
        html = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'<[^>]*\sstyle="[^"]*"', html), [])

    def test_phone_tables_keep_numbers_on_one_line(self):
        phone = CSS[CSS.index("@media(max-width:820px){"):]
        self.assertIn(".trk-table td.m,.trk-table td:first-child,.trk-table th,.tm{white-space:nowrap}", phone)
        self.assertIn(":has(>table.trk-table){overflow-x:auto}", phone)       # a wide table scrolls in its own box, not the page

    def test_past_news_events_stay_readable(self):
        self.assertNotRegex(CSS, r"\.ev\.past\{[^}]*opacity")                # a fade drops text below 4.5:1
        self.assertIn(".ev.past,.ev.past :is(.tm,.cur,.fp,.fp b,.imp){color:var(--ink3)}", CSS)   # ink3 is in the contrast test

    def test_phone_level_history_tags_sit_under_their_number(self):
        phone = CSS[CSS.index("@media(max-width:820px){"):]
        self.assertIn("#lhTable td.m>.trk-tag,#lhTable td.m>.dim{display:block;width:fit-content;margin:2px 0 0 auto}", phone)
        self.assertIn('class="trk-log" id="lhTable"', (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8"))

    def test_phone_post_list_is_shorter_than_the_screen(self):
        phone = CSS[CSS.index("@media(max-width:820px){"):]
        self.assertIn(".posts{max-height:60vh}", phone)

    def test_level_history_date_labels_start_inside_the_chart(self):
        js = page_js()
        self.assertIn('g += `<text x="${Math.max(cx, pl + 16)}" y="${H - 8}" text-anchor="middle"', js)

    def test_cards_have_no_border(self):
        card = re.search(r"\n\.card\{[^}]*\}", CSS).group(0)
        self.assertIn("border:0", card)
        self.assertIn("box-shadow:var(--card-shadow)", card)



class NarrowTables(unittest.TestCase):
    def test_the_logs_and_the_screener_fit_their_card_from_821_to_1180_px(self):
        # 7 Dec 2026: at 900 px Level history, Every session, the Screener table and the expiry strip scrolled sideways
        css = (ROOT / "dashboard" / "assets" / "terminal.css").read_text(encoding="utf-8")
        rule = next(l for l in css.splitlines() if l.startswith("@media(min-width:821px) and (max-width:1180px){.trk-log table"))
        for part in (".trk-log table,.scr-wrap table{min-width:0}", "white-space:normal", ".ld-strip{flex-wrap:wrap}"):
            self.assertIn(part, rule)

if __name__ == "__main__":
    unittest.main()
