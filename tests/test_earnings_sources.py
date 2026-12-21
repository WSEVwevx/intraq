"""Earnings dates from two sources (owner, 19 Dec 2026; notes/prompts/earnings-source.md): Nasdaq.com's calendar and
Robinhood's earnings list, merged by feeds.drivers.merge_earnings; Nasdaq.com asked with an honest User-Agent."""
import io
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from feeds import component, drivers as D, weekinfo

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "dashboard" / "assets" / "app.js").read_text(encoding="utf-8")
NOW = 1797714000.0                                     # Sat 19 Dec 2026, 4:00 PM ET (Nasdaq.com read through 18 Jan)
SINCE = "2026-12-18"


def rh_body(*reports):
    """Robinhood's list for one stock: (date, timing, verified) per report, oldest first, as the API sends it."""
    return json.dumps({"results": [{"symbol": "X", "year": 2026, "quarter": i, "eps": {"estimate": "1.0", "actual": None},
                                    "report": {"date": d, "time": f"{d}T21:00:00Z", "timing": t, "verified": v}, "call": None}
                                   for i, (d, t, v) in enumerate(reports)]}).encode()


def nd(date, when=""):
    return {"date": date, "when": when}


def rh(date, timing, verified):
    return {"date": date, "when": D.RH_WHEN.get(timing, ""), "verified": verified}


class ParseRobinhood(unittest.TestCase):
    def test_the_first_report_from_yesterday_on(self):
        raw = rh_body(("2026-10-30", "pm", True), ("2026-12-18", "am", True), ("2027-01-28", "pm", False), ("2027-04-30", "pm", False))
        self.assertEqual(D.parse_robinhood(raw, SINCE), {"date": "2026-12-18", "when": "before open", "verified": True})
        self.assertEqual(D.parse_robinhood(raw, "2026-12-19"), {"date": "2027-01-28", "when": "after close", "verified": False})

    def test_order_and_odd_fields(self):
        raw = rh_body(("2027-04-30", None, False), ("2027-01-28", "noon", "yes"), ("Jan 9", "am", True))
        self.assertEqual(D.parse_robinhood(raw, SINCE), {"date": "2027-01-28", "when": "", "verified": False})   # only True is verified

    def test_none_ahead_and_not_a_list(self):
        self.assertIsNone(D.parse_robinhood(rh_body(("2026-10-30", "pm", True)), SINCE))
        self.assertIsNone(D.parse_robinhood(b'{"results": []}', SINCE))
        for bad in (b"<html>", b'{"detail": "Not found."}', b'{"results": 3}'):
            with self.assertRaises(ValueError):
                D.parse_robinhood(bad, SINCE)


class MergeRule(unittest.TestCase):
    # the 20 stocks GitHub read on 19 Dec 2026 (probe run 50523684592), each merged by hand from the rule in
    # notes/prompts/earnings-source.md: (Nasdaq.com, Robinhood) -> (date, when, status, sources, other)
    BOTH, RH, NQ = ["Robinhood", "Nasdaq.com"], ["Robinhood"], ["Nasdaq.com"]
    TABLE = {
        "AAPL": (nd("2027-02-04"), rh("2027-01-28", "pm", False), ("2027-01-28", "after close", "estimated", RH, ("2027-02-04", "Nasdaq.com"))),
        "AMD": (nd("2027-02-02"), rh("2027-02-02", "pm", False), ("2027-02-02", "after close", "estimated", BOTH, None)),
        "AMZN": (nd("2027-02-04"), rh("2027-02-04", "pm", False), ("2027-02-04", "after close", "estimated", BOTH, None)),
        "ASML": (nd("2027-01-27"), rh("2027-01-27", "am", True), ("2027-01-27", "before open", "confirmed", BOTH, None)),
        "AVGO": (None, rh("2027-03-03", "pm", True), ("2027-03-03", "after close", "confirmed", RH, None)),
        "BRK.B": (None, rh("2027-03-01", "am", False), ("2027-03-01", "before open", "estimated", RH, None)),
        "CSCO": (nd("2027-02-10"), rh("2027-02-10", "pm", True), ("2027-02-10", "after close", "confirmed", BOTH, None)),
        "GOOG": (nd("2027-02-03"), rh("2027-02-03", "pm", False), ("2027-02-03", "after close", "estimated", BOTH, None)),
        "JPM": (nd("2027-01-14", "before open"), rh("2027-01-14", "am", True), ("2027-01-14", "before open", "confirmed", BOTH, None)),
        "LLY": (nd("2027-02-03"), rh("2027-02-03", "am", False), ("2027-02-03", "before open", "estimated", BOTH, None)),
        "META": (nd("2027-01-27"), rh("2027-01-27", "pm", False), ("2027-01-27", "after close", "estimated", BOTH, None)),
        "MU": (None, rh("2027-03-17", "pm", False), ("2027-03-17", "after close", "estimated", RH, None)),
        "NVDA": (None, rh("2027-02-24", "pm", False), ("2027-02-24", "after close", "estimated", RH, None)),
        "SPCX": (nd("2027-01-19"), rh("2027-02-17", "pm", False), ("2027-01-19", "", "estimated", NQ, ("2027-02-17", "Robinhood"))),
        "WMT": (None, rh("2027-02-18", "am", True), ("2027-02-18", "before open", "confirmed", RH, None)),
        "NFLX": (nd("2027-01-21", "after close"), rh("2027-01-21", "pm", True), ("2027-01-21", "after close", "confirmed", BOTH, None)),
        "COST": (None, rh("2027-03-04", "pm", True), ("2027-03-04", "after close", "confirmed", RH, None)),
        # beyond the sample: a confirmed later date wins, two timings that disagree give none, Nasdaq.com alone
        "late": (nd("2027-02-03"), rh("2027-02-10", "am", True), ("2027-02-10", "before open", "confirmed", RH, ("2027-02-03", "Nasdaq.com"))),
        "clash": (nd("2027-02-03", "before open"), rh("2027-02-03", "pm", False), ("2027-02-03", "", "estimated", BOTH, None)),
        "quiet": (nd("2027-02-03", "after close"), rh("2027-02-03", None, False), ("2027-02-03", "after close", "estimated", BOTH, None)),
        "alone": (nd("2027-01-12", "after close"), None, ("2027-01-12", "after close", None, NQ, None)),
    }

    def test_each_stock_as_merged_by_hand(self):
        for sym, (a, b, (date, when, status, sources, other)) in self.TABLE.items():
            want = {"date": date, "when": when, "status": status, "sources": sources,
                    "other": {"date": other[0], "source": other[1]} if other else None}
            self.assertEqual(D.merge_earnings(a, b), want, sym)

    def test_nothing_from_either(self):
        self.assertIsNone(D.merge_earnings(None, None))

    def test_a_merged_entry_survives_the_page_check(self):
        for a, b, _ in self.TABLE.values():
            e = D.merge_earnings(a, b)
            self.assertEqual(D._entry(e), e)


class Net:
    """Fake internet: URL substring -> bytes or an exception; it keeps each request's URL and headers."""
    def __init__(self, table):
        self.table, self.calls = table, []

    def __call__(self, req, timeout=None):
        self.calls.append((req.full_url, dict(req.header_items())))
        for k, v in self.table.items():
            if k in req.full_url:
                if isinstance(v, Exception):
                    raise v
                return io.BytesIO(v)
        raise OSError("down")


def world(**over):
    rows = lambda syms: "".join(f'<tr><td>{i}</td><td><a href="/symbol/{s}">{s}</a></td><td><a href="/symbol/{s}">{s}</a></td><td>{w}%</td></tr>'
                                for i, (s, w) in enumerate(syms, 1))
    quote = json.dumps({"chart": {"result": [{"meta": {"regularMarketPrice": 100, "chartPreviousClose": 100},
                                              "timestamp": [1], "indicators": {"quote": [{"close": [100]}]}}]}}).encode()
    t = {"nasdaq100": rows([("AAPL", 10.0), ("WMT", 2.0)] + [(f"Q{i}", 0.1) for i in range(60)]).encode(),
         "sp500": rows([("AAPL", 6.0), ("BRK.B", 1.5)] + [(f"S{i}", 0.1) for i in range(60)]).encode(),
         "range=1d": quote,
         "earnings?date=2027-01-15": json.dumps({"data": {"rows": [{"symbol": "AAPL", "time": "time-not-supplied"}]}}).encode(),
         "earnings?date=": b'{"data": {"rows": []}}',
         "earnings/?symbol=AAPL": rh_body(("2027-01-28", "pm", False)),
         "earnings/?symbol=WMT": rh_body(("2027-02-18", "am", True)),
         "earnings/?symbol=BRK.B": rh_body(("2027-03-01", "am", False))}
    t.update(over)
    return t


class OnTheHostedBuild(unittest.TestCase):
    """GitHub's servers: no host switched off, both sources read, merged on the page."""

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"GEX_OFF_HOSTS": ""})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def page(self, net, clock=NOW, d=None):
        d = d or D.Drivers(top=2, opener=net, clock=lambda: clock)
        return d, {r["symbol"]: r for r in d.get()["stocks"]}

    def test_both_sources_merged_and_asked_honestly(self):
        net = Net(world())
        d, rows = self.page(net)
        self.assertEqual(rows["AAPL"]["earnings"], {"date": "2027-01-15", "when": "", "status": "estimated",   # the earlier
                                                    "sources": ["Nasdaq.com"], "other": {"date": "2027-01-28", "source": "Robinhood"}})
        self.assertEqual(rows["WMT"]["earnings"]["status"], "confirmed")                 # beyond Nasdaq's 30 days: Robinhood alone
        self.assertEqual(rows["BRK-B"]["earnings"]["date"], "2027-03-01")                # asked as BRK.B, Robinhood's spelling
        asked = {u: h for u, h in net.calls}
        for u, h in asked.items():
            if "nasdaq.com" in u or "robinhood.com" in u:
                self.assertEqual(h.get("User-agent"), D.HONEST["User-Agent"], u)
                self.assertEqual(h.get("Accept"), "application/json", u)
        self.assertTrue(any("symbol=BRK.B" in u for u in asked))
        out = d.get()
        self.assertEqual(out["earnings_rh_asof"], "2026-12-19T21:00:00+00:00")
        self.assertIsNone(out["earnings_rh_error"])
        self.assertEqual(out["earnings_source"], "Robinhood and Nasdaq.com")

    def test_every_six_hours_a_new_stock_at_once_and_an_hour_after_a_total_failure(self):
        net = Net(world())
        d, _ = self.page(net)
        rh_calls = lambda: [u for u, _ in net.calls if "robinhood.com" in u]
        n = len(rh_calls())
        self.assertEqual(n, 3)
        d.ttl_s = 0
        self.page(net, d=d, clock=NOW + 3600)
        self.assertEqual(len(rh_calls()), n)                                              # not due yet, nothing new
        d._slow["rh"].pop("WMT")
        d.clock = lambda: NOW + 7200
        d.get()
        self.assertEqual(rh_calls()[n:], ["https://api.robinhood.com/marketdata/earnings/?symbol=WMT"])   # new to the page
        net.table = world(**{f"earnings/?symbol={s}": OSError("refused") for s in ("AAPL", "WMT", "BRK.B")})
        d.clock = lambda: NOW + 6 * 3600
        out = d.get()
        self.assertIn("Robinhood did not answer", out["earnings_rh_error"])
        self.assertEqual(out["earnings_rh_asof"], "2026-12-19T21:00:00+00:00")             # the last good read keeps its time
        self.assertEqual({r["symbol"]: r for r in out["stocks"]}["WMT"]["earnings"]["date"], "2027-02-18")   # the last answer stays
        k = len(rh_calls())
        d.clock = lambda: NOW + 6 * 3600 + 1800
        d.get()
        self.assertEqual(len(rh_calls()), k)                                              # the retry waits an hour
        d.clock = lambda: NOW + 7 * 3600 + 1
        d.get()
        self.assertGreater(len(rh_calls()), k)

    def test_some_stocks_failing_is_a_note_and_the_rest_update(self):
        net = Net(world(**{"earnings/?symbol=WMT": b"<html>blocked</html>"}))
        d, rows = self.page(net)
        out = d.get()
        self.assertIn("1 of 3 stocks did not answer (first: WMT", out["earnings_rh_error"])
        self.assertEqual(out["earnings_rh_asof"], "2026-12-19T21:00:00+00:00")
        self.assertIsNone(rows["WMT"]["earnings"])                                        # Nasdaq.com has none in 30 days either


class OnThisPC(unittest.TestCase):
    """api.nasdaq.com switched off: the hosted build's merged dates are copied, and Robinhood is not asked from here."""

    def test_the_hosted_merge_is_copied_with_its_times(self):
        merged = D.merge_earnings(nd("2027-02-04"), rh("2027-01-28", "pm", False))
        page = json.dumps({"earnings_asof": "2026-12-19T20:00:00+00:00", "earnings_through": "2027-01-18", "earnings_via": None,
                           "earnings_rh_asof": "2026-12-19T20:00:05+00:00", "earnings_rh_error": None,
                           "stocks": [{"symbol": "AAPL", "earnings": merged},
                                      {"symbol": "WMT", "earnings": dict(merged, status="sure", sources=["Me"], other={"date": 5}, when="<b>")}]}).encode()
        net = Net(world(**{"intraq/data/screener.json": page}))
        with mock.patch.dict(os.environ, {"GEX_OFF_HOSTS": "api.nasdaq.com"}):
            out = D.Drivers(top=2, opener=net, clock=lambda: NOW).get()
        self.assertFalse([u for u, _ in net.calls if "nasdaq.com" in u or "robinhood.com" in u])
        rows = {r["symbol"]: r for r in out["stocks"]}
        self.assertEqual(rows["AAPL"]["earnings"], merged)
        self.assertEqual(rows["WMT"]["earnings"], {"date": "2027-01-28", "when": "", "status": None, "sources": ["Nasdaq.com"], "other": None})
        self.assertEqual((out["earnings_rh_asof"], out["earnings_rh_error"]), ("2026-12-19T20:00:05+00:00", None))
        self.assertEqual(out["earnings_source"], "Robinhood and Nasdaq.com, read by the hosted site's build")


class Health(unittest.TestCase):
    def test_the_second_source_row(self):
        row = component._robinhood_row({"earnings_rh_asof": "2026-12-19T20:00:05+00:00", "earnings_via": "hosted"})
        self.assertEqual((row["name"], row["provider"], row["last_ok"], row["fresh_h"], row["error"], row["note"]),
                         ("Earnings dates (second source)", "Robinhood via the hosted site", "2026-12-19T20:00:05+00:00", 30, None, None))
        row = component._robinhood_row({"earnings_rh_asof": "2026-12-19T20:00:05+00:00", "earnings_rh_error": "1 of 22 stocks did not answer"})
        self.assertEqual((row["error"], row["note"]), (None, "1 of 22 stocks did not answer"))
        row = component._robinhood_row({"earnings_rh_error": "Robinhood did not answer (OSError: refused)"})
        self.assertEqual((row["last_ok"], row["error"]), (None, "Robinhood did not answer (OSError: refused)"))

    def test_listed_beside_the_calendar(self):
        src = (ROOT / "feeds" / "component.py").read_text(encoding="utf-8")
        self.assertRegex(src, r"rows\.append\(_earnings_row\(scr\)\)\s+rows\.append\(_robinhood_row\(scr\)\)")


class Headers(unittest.TestCase):
    def test_the_week_feed_asks_nasdaq_honestly_and_yahoo_as_before(self):
        seen = []

        def fake(req, timeout=None):
            seen.append((req.full_url, req.get_header("User-agent")))
            return io.BytesIO(b"{}")

        with mock.patch.dict(os.environ, {"GEX_OFF_HOSTS": ""}), mock.patch.object(weekinfo.urllib.request, "urlopen", fake):
            weekinfo._get(weekinfo.EARNINGS.format(d="2026-12-18"))
            weekinfo._get(weekinfo.ECONOMY.format(d="2026-12-18"))
            weekinfo._get(weekinfo.SPARK.format(syms="NQ%3DF"))
        self.assertEqual([h for _, h in seen], [D.HONEST["User-Agent"], D.HONEST["User-Agent"], weekinfo.UA["User-Agent"]])

    def test_the_probe_asks_as_the_app_does(self):
        src = (ROOT / "tools" / "probe_sources.py").read_text(encoding="utf-8")
        for name in ("Nasdaq earnings calendar", "Nasdaq economic calendar", "Robinhood earnings dates"):
            self.assertRegex(src, re.escape(f'("{name}"') + r"[^\n]*\n?[^\n]*drivers\.HONEST")


def cells(rows, today="2026-12-19"):
    start, end = "const earnTxt = e =>", "\nfunction renderScreener("
    src = ("const esc = x => String(x);\n" + start + JS.split(start, 1)[1].split(end, 1)[0]
           + f"\nconst scr = {json.dumps({'earnings_through': '2027-01-18'})};"
           + f"\nconsole.log(JSON.stringify({json.dumps(rows)}.map(r => earnCell(r, {json.dumps(today)}))))")
    return json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    def test_an_estimate_says_so_and_names_the_other_date(self):
        aapl = D.merge_earnings(nd("2027-02-04"), rh("2027-01-28", "pm", False))
        jpm = D.merge_earnings(nd("2027-01-14", "before open"), rh("2027-01-14", "am", True))
        alone = D.merge_earnings(nd("2027-01-12"), None)
        a, j, n = cells([{"earnings": aapl}, {"earnings": jpm}, {"earnings": alone}])
        strip = lambda h: re.sub(r"<[^>]+>", "", h)
        self.assertEqual(strip(a), "Thu, Jan 28 · AMC · est. · Nasdaq Feb 4")
        self.assertIn("an estimate: the company has not confirmed it yet (Robinhood). Robinhood only; Nasdaq.com says Thu, Feb 4.", a)
        self.assertEqual(strip(j), "Thu, Jan 14 · BMO")
        self.assertIn("confirmed by the company (Robinhood). Robinhood and Nasdaq.com agree.", j)
        self.assertEqual(strip(n), "Tue, Jan 12")
        self.assertIn("from Nasdaq.com&#39;s calendar" if "&#39;" in n else "from Nasdaq.com's calendar", n)

    def test_the_card_names_the_hosted_copy_and_its_time(self):
        """F16 (owner, 19 Dec 2026): on this PC the dates are the hosted build's copy, labelled so, with that copy's time."""
        start, end = "const earnSub = (s, at) =>", "\nfunction renderScreener("
        fn = start + JS.split(start, 1)[1].split(end, 1)[0]
        at = "ms => new Date(ms).toISOString().slice(11, 16)"          # a fixed formatter: the test needs no time zone
        asof = "2026-12-20T14:45:06+00:00"
        cases = [{"earnings_via": "hosted", "earnings_asof": asof}, {"earnings_via": None, "earnings_asof": asof},
                 {"earnings_via": "hosted", "earnings_asof": None}, {"earnings_via": None}, None]
        src = fn + f"\nconsole.log(JSON.stringify({json.dumps(cases)}.map(s => earnSub(s, {at}))))"
        out = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        base = "BMO before the open \u00b7 AMC after the close"
        self.assertEqual(out, [base + " \u00b7 hosted copy, 14:45 ET", base + " \u00b7 dates read 14:45 ET",
                               base + " \u00b7 hosted copy, time unknown", base, base])
        self.assertIn('$("drvEarnSub").textContent = earnSub(scr, tmET);', JS)       # the page uses the ET formatter
        html = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<span class="sub" id="drvEarnSub">BMO before the open \u00b7 AMC after the close</span>', html)

    def test_the_help_line_names_both_sources(self):
        html = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
        self.assertIn("earnings dates from Robinhood and Nasdaq.com (\"est.\": the company has not confirmed the date yet)", html)


if __name__ == "__main__":
    unittest.main()
