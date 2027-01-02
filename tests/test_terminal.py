"""Website plumbing: asset serving and versioned asset links in the hosted build."""
import json
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from gexpro import server
from gexsys.service import MarketWorker
from tests.test_integration import _Empty, app, synth_cfg
from gexpro.site import page_files, page_js


class TestAssets(unittest.TestCase):
    def test_served_with_types_and_no_path_tricks(self):
        from gexpro.server import make_handler
        with tempfile.TemporaryDirectory() as tmp:
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app({"NQ": MarketWorker(synth_cfg(tmp))})))
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{httpd.server_address[1]}"
            try:
                with urllib.request.urlopen(base + "/js/shell.js") as r:
                    self.assertIn("javascript", r.headers["Content-Type"])
                    self.assertIn(b"function setPage", r.read())
                with urllib.request.urlopen(base + "/assets/terminal.css") as r:
                    self.assertIn("text/css", r.headers["Content-Type"])
                for bad in ("/assets/../gexpro/server.py", "/assets/%2e%2e/README.md", "/assets/nope.exe", "/assets/",
                            "/js/../index.html", "/js/%2e%2e/index.html", "/js/nope.js", "/js/"):
                    with self.assertRaises(urllib.error.HTTPError) as cm:
                        urllib.request.urlopen(base + bad)
                    self.assertEqual(cm.exception.code, 404, bad)
                with urllib.request.urlopen(base + "/") as r:
                    page = r.read().decode()
                for src in ("js/main.js", "assets/terminal.css", "assets/library.js"):
                    self.assertIn(src, page)
                # a browser keeps a file only under the mark of its own content: never a bare link, never another version
                marked = re.search(r'"(js/main\.js\?v=[0-9a-f]{10})"', page).group(1)
                for path, cache in ((marked, server.KEEP), ("js/main.js", "no-store"), ("js/main.js?v=0123456789", "no-store"), ("", "no-store")):
                    with urllib.request.urlopen(f"{base}/{path}") as r:
                        self.assertEqual(r.headers["Cache-Control"], cache, path)
                with urllib.request.urlopen(base + "/api/all") as r:
                    self.assertEqual(r.headers["Cache-Control"], "no-store")
                    self.assertIn("workers", json.loads(r.read()))
                # the installable app: manifest and service worker at the root, icons in assets
                with urllib.request.urlopen(base + "/manifest.webmanifest") as r:
                    man = json.loads(r.read())
                    self.assertIn("manifest", r.headers["Content-Type"])
                for icon in man["icons"]:
                    with urllib.request.urlopen(base + "/" + icon["src"]) as r:
                        self.assertEqual(r.read()[1:4], b"PNG")
                with urllib.request.urlopen(base + "/sw.js") as r:
                    self.assertIn(b"addEventListener", r.read())
                self.assertIn('rel="manifest"', page)
            finally:
                httpd.shutdown()
                httpd.server_close()

    def test_an_edited_file_gets_a_new_address(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(server, "DASHBOARD", Path(tmp)):
            (Path(tmp) / "js").mkdir()
            (Path(tmp) / "index.html").write_text('<script src="js/a.js"></script><script src="js/gone.js"></script>', encoding="utf-8")
            seen = []
            for text in ("const a = 1;", "const a = 2;"):                  # the same length: the content decides, not the size
                (Path(tmp) / "js/a.js").write_text(text, encoding="utf-8")
                seen.append(server.page_html())
                self.assertIn(f'"js/a.js?v={server.content_mark(text.encode())}"', seen[-1])
            self.assertNotEqual(*seen)
            self.assertIn('src="js/gone.js"', seen[-1])                    # no such file: the link stays bare

    def test_hosted_build_versions_and_copies_assets(self):
        from gexpro import site
        from gexsys.component import GexComponent
        from feeds.component import FeedsComponent
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "site"
            site.build([GexComponent([synth_cfg(tmp)]), FeedsComponent(*[_Empty() for _ in range(6)])], out, Path(tmp) / "state")
            html = (out / "index.html").read_text(encoding="utf-8")
            for f in page_files():                                  # every file of the page's code, versioned by its content
                self.assertRegex(html, rf'"js/{f.name}\?v=[0-9a-f]{{10}}"')
                self.assertEqual((out / "js" / f.name).read_bytes(), f.read_bytes())
            self.assertRegex(html, r'"assets/terminal\.css\?v=[0-9a-f]{10}"')
            self.assertRegex(html, r'"assets/library\.js\?v=[0-9a-f]{10}"')            # the Library's lessons
            self.assertLess(html.index("window.GEX_STATIC = true"), html.index("js/core.js"))   # flag first
            self.assertTrue((out / "data" / "all.json").exists())
            self.assertTrue((out / "manifest.webmanifest").exists() and (out / "sw.js").exists() and (out / "assets" / "app-512.png").exists())
            # the build stamp the open pages poll before downloading all.json again
            self.assertRegex((out / "data" / "stamp.txt").read_text(encoding="utf-8"), r"^\d{4}-\d\d-\d\dT")



class TestOfflineCopy(unittest.TestCase):
    def test_one_offline_copy_per_file_not_per_deploy(self):
        """Every deploy changes each asset's ?v= hash. Stored under the full URL, each deploy added another copy of
        every file and none was ever removed (2026-11-17 audit: three versions of terminal.css fetched through the
        live service worker left three entries). Stored by path, a new version replaces the old one; the offline
        lookup already ignores the query."""
        sw = (Path(__file__).resolve().parent.parent / "dashboard" / "sw.js").read_text(encoding="utf-8")
        self.assertIn("c.put(url.origin + url.pathname, copy)", sw)
        self.assertIn("caches.match(req, {ignoreSearch: true})", sw)
        self.assertIn('const CACHE = "gexpro-v4";', sw)                       # renamed: clears the copies older versions left

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_live_data_goes_past_the_worker_so_a_question_the_page_has_ended_is_over(self):
        sw = (Path(__file__).resolve().parent.parent / "dashboard" / "sw.js").read_text(encoding="utf-8")
        js = "(function(self, location, fetch, caches){" + sw + "})({addEventListener: (n, f) => on[n] = f}, {origin: 'http://a'}, () => new Promise(() => 0), {});"
        ask = "[['/'], ['/js/core.js?v=1'], ['/api/all?x=1'], ['/intraq/data/all.json'], ['/dev/looks/a.js'], ['/api/x', 'POST'], ['//b/a.js']].filter(([p, method = 'GET']) => { " \
              "let took = false; on.fetch({request: {url: new URL(p, 'http://a').href, method}, respondWith: () => took = true}); return took; }).map(([p]) => p)"
        got = subprocess.run(["node"], input=f"const on = {{}};\n{js}\nconsole.log(JSON.stringify({ask}))", capture_output=True, encoding="utf-8", check=True)
        self.assertEqual(json.loads(got.stdout), ["/", "/js/core.js?v=1"])


class TestScriptNames(unittest.TestCase):
    def test_no_two_functions_share_a_name(self):
        """A second `function x()` silently replaces the first in the browser (it blanked the Levels list once);
        a top-level const / let / function reusing a name stops the whole script from loading."""
        import re
        js = page_js()
        names = re.findall(r"(?:^|\n)\s*(?:async\s+)?function\s+(\w+)\s*\(", js)
        self.assertEqual(sorted({n for n in names if names.count(n) > 1}), [])
        top = [a or b for a, b in re.findall(r"^(?:async\s+)?function\s+(\w+)|^(?:const|let)\s+(\w+)", js, re.M)]
        self.assertEqual(sorted({n for n in top if top.count(n) > 1}), [], "top-level names declared twice")


if __name__ == "__main__":
    unittest.main()
