"""Phase 6 lows from the 2026-11-21 sweep: no "Today's" on a day without a session, thousands separators on the
Heatmap price axis, and the Screener chart says when its price is from."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path
from gexpro.site import page_js

ROOT = Path(__file__).resolve().parents[1]
JS = page_js()


def piece(head):
    return head + JS.split(head, 1)[1].split("\n}\n", 1)[0] + "\n}"


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class BiasDay(unittest.TestCase):
    def label(self, now_utc, sessions):
        line = next(l for l in JS.splitlines() if l.startswith("const biasDay = "))
        src = "\n".join(['const ET = {timeZone: "America/New_York"};', 'const etDay = d => d.toLocaleDateString("en-CA", ET);',
                         piece("function sessionPhase(d, cal){"), f"const data = {{calendar: {{sessions: {json.dumps(sessions)}}}}};",
                         "const _D = Date; Date = class extends _D { constructor(...a){ super(...(a.length ? a : [" + json.dumps(now_utc) + "])); } };",
                         line, "console.log(JSON.stringify(biasDay()))"])
        return json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)

    MON = {"date": "2026-11-23", "open": "2026-11-23T14:30:00Z", "close": "2026-11-23T21:00:00Z"}

    def test_a_saturday_says_latest(self):
        self.assertEqual(self.label("2026-11-21T15:00:00Z", [self.MON]), "Latest bias, no session today")

    def test_a_session_day_says_today(self):
        self.assertEqual(self.label("2026-11-23T15:00:00Z", [self.MON]), "Today's bias")

    def test_after_the_close_says_latest(self):
        # hosted sweep 2026-11-27 23:28 ET: "Today's bias" above a card that said "Plan for the Monday, Nov 30 session"
        self.assertEqual(self.label("2026-11-23T23:00:00Z", [self.MON]), "Latest bias, after the close")

    def test_no_card_title_hard_codes_today(self):
        self.assertNotIn('<div class="eyebrow">Today\'s bias', JS)


class Charts(unittest.TestCase):
    def test_the_heatmap_axis_groups_thousands(self):
        self.assertIn('priceFormatter: p => num(p, 2)}', JS)

    def test_the_stock_chart_has_an_as_of_time(self):
        fn = piece("function renderStockChart(c){")
        self.assertIn('$("scInfo").insertAdjacentHTML("beforeend", `<span class="dim">as of ', fn)
        self.assertLess(fn.index("as of "), fn.index("if(!scChart){"))      # after the empty-bars return, before drawing
        self.assertIn('tDay + ", " + etTime(tl) + " ET"', fn)                 # with its day: on a Saturday it is Friday's
        self.assertNotIn('"Today · 5m"', fn)


class Sweep2(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_heatmap_day_marks_stand_at_new_yorks_midnight(self):
        """The chart library marks days at midnight UTC: "Dec 24" stood over 7 PM ET of the 23rd (26 Dec 2026). hmAxis gives each
        bar the weight the library itself gives a clock that reads New York's time, in winter, in summer and as the clocks change."""
        cut = lambda a, b: a + JS.split(a, 1)[1].split(b, 1)[0] + b
        src = "\n".join(["globalThis.window = globalThis; globalThis.document = {}; const fs = require('fs');",
                         f"(0, eval)(fs.readFileSync({json.dumps(str(ROOT / 'dashboard' / 'assets' / 'lightweight-charts-4.2.0.js'))}, 'utf8'));",
                         'const ET = {timeZone: "America/New_York"};', cut("const hmFmt = {", "\n};"), cut("const HM_TICK = ", "\n})();"), """
const LC = window.LightweightCharts, weigh = (b, T, from) => { const p = T.map(t => ({timeWeight: 0, time: b.convertHorzItemToInternal(t), originalTime: t})); b.fillWeightsForPoints(p, from); return p.map(x => x.timeWeight); };
const wall = t => { const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", {...ET, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit"}).formatToParts(new Date(t * 1000)).map(x => [x.type, x.value]));
  return Date.UTC(+p.year, p.month - 1, +p.day, +p.hour, +p.minute, +p.second) / 1000; };
const out = {}; for(const [name, iso, n, step] of [["winter", "2026-12-30T20:00:00Z", 3000, 60], ["summer", "2026-07-06T20:00:00Z", 3000, 60], ["clocks", "2027-03-13T20:00:00Z", 900, 300]]){
  const T = [...Array(n).keys()].map(i => Date.parse(iso) / 1000 + i * step), a = weigh(hmAxis(LC), T, 0), b = weigh(new (LC.defaultHorzScaleBehavior())(), T.map(wall), 0);
  out[name] = [a.filter((w, i) => w !== b[i]).length, T.filter((t, i) => i && a[i] >= 50).map(t => hmFmt.full.format(new Date(t * 1000)) + " / " + hmFmt.day.format(new Date(t * 1000)))]; }
console.log(JSON.stringify(out));"""])
        got = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertEqual({k: v[0] for k, v in got.items()}, {"winter": 0, "summer": 0, "clocks": 0})
        self.assertEqual(got["winter"][1], ["Thu, Dec 31, 12:00 AM / Dec 31", "Fri, Jan 1, 12:00 AM / Jan 1"])
        self.assertEqual(got["summer"][1], ["Tue, Jul 7, 12:00 AM / Jul 7", "Wed, Jul 8, 12:00 AM / Jul 8"])
        self.assertIn("hmChart = LC.createChartEx(el, hmAxis(LC), ", JS)

    def test_the_heatmap_reframes_after_a_resize(self):
        self.assertIn("if(w >= 100 && Math.abs(w - hmW) > 40){ hmW = w; clearTimeout(hmRT); hmRT = setTimeout(() => { hmReset = true; cfg.redraw(); }, 200); }", JS)
        self.assertIn('redraw: () => renderHeatmap()', JS)        # the Heatmap tab's chart redraws the whole tab

    def test_the_first_view_keeps_its_span(self):
        # the first load showed the library's default zoom (~155 bars) instead of "2 days"; in a browser: tests/test_browser_cards.py, a chart stands still
        self.assertIn("hmRaf = requestAnimationFrame(() => { if(hmSpanAt && !hmUser && !hmReset && hmAgain++ < 5) frame(); }); });", JS)

    def test_backup_volume_is_unavailable_not_zero(self):
        self.assertIn('${s.backup ? "no volume (OCC open interest only)" : `volume calls', JS)


if __name__ == "__main__":
    unittest.main()
