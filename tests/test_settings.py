"""Settings (owner, 9 Dec 2026): the look of the whole site on <html data-ui>, saved in this browser."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()
HTML = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
CSS = (ROOT / "dashboard" / "assets" / "terminal.css").read_text(encoding="utf-8")
LOOKS = ["holo", "classic", "field", "space", "rose", "quiet", "blueprint", "salmon"]


class Settings(unittest.TestCase):
    def test_page_wired_in(self):
        self.assertIn('"health", "settings", "sandbox"];', JS)
        self.assertIn('["settings", "Settings", "SET"], ["strategies", "Pro strategies", "PRO"], ["sandbox", "Sandbox", "SBX"]];', JS)
        self.assertIn('<button role="tab" data-p="settings"', HTML)
        self.assertIn('<div id="settingsView" hidden>', HTML)
        self.assertIn("settings: {title:", JS)

    def test_one_option_per_look_and_holo_is_the_default(self):
        self.assertEqual(re.findall(r'class="ui-opt" role="radio" data-ui="(\w+)"', HTML), LOOKS)
        self.assertIn(f"const UI_LOOKS = {json.dumps(LOOKS)};", JS)
        self.assertIn('if(!UI_LOOKS.includes(u)) u = "holo";', JS)
        # set before the first paint, from a fixed list only, so a stored value cannot inject anything
        self.assertIn(f'/^({"|".join(LOOKS)})$/.test(u || "") ? u : "holo"', HTML)

    def test_each_drawn_look_has_rules(self):
        for u in ("holo", "field", "space", "quiet", "blueprint", "salmon"):
            self.assertIn(f':root[data-ui="{u}"] main :is(.card,.sbx-tile){{', CSS)   # a Sandbox tile wears the look's frame
        self.assertNotIn('data-ui="classic"]', CSS)                  # Classic is the look before Holo: no rules
        for sel in re.findall(r'(?m)^[^{\n]*data-ui="rose"[^{\n]*\{', CSS):      # Rose is Classic in its own tokens: no rules either
            self.assertRegex(sel, r'^(:root\S* )?\.ui-sw\.rose,:root\[data-ui="rose"\]\S*\{$')

    def test_each_preview_keeps_its_own_look(self):
        # under Rose the four others' previews would show Rose's colours and letters, and Rose's own needs hers under any look
        for sel in ('.ui-sw,:root{', ':root[data-theme="light"] .ui-sw,:root[data-theme="light"]{',
                    '.ui-sw.rose,:root[data-ui="rose"]{', '.ui-sw.quiet,:root[data-ui="quiet"]{', '.ui-sw.blueprint,:root[data-ui="blueprint"]{', '.ui-sw.salmon,:root[data-ui="salmon"]{',
                    ':root:not([data-theme="light"]) .ui-sw.rose,:root[data-ui="rose"]:not([data-theme="light"]){',
                    ':root[data-theme="light"] .ui-sw.rose,:root[data-ui="rose"][data-theme="light"]{'):
            self.assertIn("\n" + sel, CSS)
        for u in LOOKS:
            self.assertIn(f'<span class="ui-sw {u}" aria-hidden="true"></span>', HTML)
        self.assertIn(':root[data-ui="quiet"] :not(.ui-sw *){', CSS)      # Quiet has no capitals; Holo's preview under it keeps its own

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_a_look_with_its_own_letters_has_its_own_heights(self):
        # Rose's cards are shorter, Quiet's taller: with one memory for all looks, every switch would leave holes or make the page jump
        code = JS[JS.index("const OWN_H = "):JS.index("\nconst PER_MARKET")] + "\n" + re.search(r"const PUT_HUE = .*", JS).group(0)
        run = """
            const saved = {"gex.h4.34": '{"a": 100}', "gex.h4.34.rose": '{"a": 80}'}, innerWidth = 1366;
            const document = {documentElement: {dataset: {ui: "holo"}}}, store = {get: (k, d) => saved[k] || d};
            %s
            const out = [HKEY, cardH.a, hueWord("blue or orange, Orange")];
            document.documentElement.dataset.ui = "space"; out.push(heights(), HKEY);
            document.documentElement.dataset.ui = "rose"; out.push(heights(), HKEY, cardH.a, hueWord("blue or orange, Orange"), hueWord("oranges"));
            document.documentElement.dataset.ui = "quiet"; out.push(heights(), HKEY, hueWord("orange"));
            document.documentElement.dataset.ui = "salmon"; out.push(hueWord("blue or orange, Orange"));
            console.log(JSON.stringify(out));""" % code
        got = subprocess.run(["node", "-e", run], capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(got.stdout.strip(), '["gex.h4.34",100,"blue or orange, Orange",false,"gex.h4.34",true,"gex.h4.34.rose",80,"blue or pink, Pink","oranges",true,"gex.h4.34.quiet","orange","blue or red, Red"]', got.stderr)

    def test_radio_state_follows_the_choice(self):
        self.assertIn('b.setAttribute("aria-checked", String(b.dataset.ui === u))', JS)
        self.assertIn('store.set("gex.ui", u)', JS)


if __name__ == "__main__":
    unittest.main()
