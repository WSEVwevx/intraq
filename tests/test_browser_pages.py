"""The whole of every page: each card draws for both markets, no page wider than its window or wordier than it was, and a replay says it is one.
In a real browser on the made-up day (tests/browser_day.py)."""
import json
import unittest

from tests import browser_day
from tests.browser_day import open_page
from tests.page_look import PAGES, WORDS, go, look, problems, shut_folds

MAIN = BROWSER = DAY = None                              # browser_day.start fills them


def setUpModule():
    browser_day.start(globals())


class EveryPage(unittest.TestCase):
    def test_every_card_of_every_page_draws_for_both_markets(self):
        b, bad = open_page(MAIN), []
        for m in ("NQ", "ES"):
            b.js(f"setMarket('{m}'), true")
            for p in PAGES:
                bad += [f"{m} {x}" for x in problems(b, p)]
        self.assertEqual(bad, [])
        self.assertEqual(b.errors, [])
        row = next(r for r in MAIN.get("/api/sources")["sources"] if r["name"] == "Page errors (this PC)")
        self.assertEqual((row["status"], row["detail"]), ("ok", "no script error today"))

    def test_no_page_grows_wordy(self):
        """Words on each page as it opens on the made-up day (folds shut, notes off, the wordier market), as cut on 23 Dec
        2026, plus a tenth. Over the limit: cut a sentence, or give it the .note class if it explains a method. A sample
        size, an "as of" time or the reason a number is missing is never the thing to cut: quant went up by nine on 26 Dec,
        when "Who bought, who sold" began to give its reason, and the Cockpit by 35 on 27 Dec, when Director's headline and sentence
        took the place of the price chart, and by 200 the same day for "Today against the sessions before": over half of its words are the
        numbers on its axes and its list of 21 days. The Indicator page has no limit (the owner, 27 Dec 2026). On 28 Dec the heaviest line took a
        row of the ladder (Cockpit, 5), a card of its own (Quant, 18) and an alert with two switches (Settings, 20).
        The Cockpit's by one word the same day: Director's button Record; and by 24 on 29 Dec, when What changed went under the bigger chart and its
        newest line, with up to five moves of one reading, into the regime card. Settings by 20 on 29 Dec too, for its card Level 2."""
        cut = {"cockpit": 755, "levels": 925, "ladder": 398, "heatmap": 84, "screener": 381, "bias": 421, "track": 895,
               "backtest": 428, "quant": 138, "strategies": 296, "briefings": 677, "news": 370, "health": 546, "settings": 240,
               "past levels": 179}
        b, words = open_page(MAIN), {}
        shut_folds(b)
        for m in ("NQ", "ES"):
            b.js(f"setMarket('{m}'), true")
            for p in (*cut, "indicator"):
                look(b, p)
                words[p] = max(words.get(p, 0), b.js(WORDS))
        self.assertEqual({p: (n, "limit", round(cut[p] * 1.1)) for p, n in words.items() if p in cut and n > cut[p] * 1.1}, {})
        self.assertEqual([p for p, n in words.items() if n < 40], [])       # an empty page is not a short one

    def test_no_page_is_wider_than_the_window_in_dark_or_light(self):
        b, bad = open_page(MAIN), []
        for theme, width in (("dark", 1920), ("light", 1366), ("dark", 900)):
            b.size(width)
            b.js(f"setTheme('{theme}'), true")
            bad += [f"{theme} {width}: {x}" for p in PAGES for x in problems(b, p) if "wider than" in x]
        self.assertEqual(bad, [])


class MarkedAsReplay(unittest.TestCase):
    def test_every_page_says_replay_and_no_paste_exists(self):
        b = open_page(MAIN)
        for p in PAGES:
            go(b, p)
            strip = b.js("(() => { const s = document.querySelector('#replayStrip'), r = s.getBoundingClientRect(); "
                         "return document.elementFromPoint(innerWidth / 2, 12) === s && r.width >= innerWidth - 20 && s.textContent; })()")
            self.assertRegex(strip or "", r"^REPLAY . Tue, Dec 22, 2026, 9:41:\d\d AM ET . saved data of Tue, Dec 22, not live$", p)
        self.assertRegex(b.wait("document.title.startsWith('REPLAY') && document.title"), "INTRAQ")
        self.assertTrue(b.js("copyAll.disabled"))
        self.assertNotIn("GEX1;", json.dumps(MAIN.get("/api/all")))
        self.assertEqual(b.js("fetch('/api/pine/all?which=published').then(r => r.status)"), 503)
        self.assertEqual(b.js("navigator.serviceWorker.getRegistrations().then(r => r.length)"), 0)


if __name__ == "__main__":
    unittest.main()
