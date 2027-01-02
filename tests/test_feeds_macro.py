"""The News page's backdrop (feeds/macro.py and its parts), on trimmed copies of the real answers of 18-20 Dec 2026
(tests/fixtures/macro; GitHub probe run 50685825897). Expected numbers are worked out by hand in the comments."""
import json
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from feeds import auctions, fed, forexfactory, liquidity, results, vixcurve
from feeds.component import FeedsComponent
from feeds.drivers import Drivers
from feeds.kept import RETRY_S, Kept
from feeds.macro import Macro, big_reports
from gexsys import marketcal

F = Path(__file__).with_name("fixtures") / "macro"
raw = lambda name: (F / name).read_bytes()
NOW = datetime(2026, 12, 21, 23, 0, tzinfo=timezone.utc)                       # Mon 21 Dec, 6:00 PM ET


def yahoo(value, t):
    return json.dumps({"chart": {"result": [{"meta": {"regularMarketPrice": value, "regularMarketTime": t}}]}}).encode()


VIX = {"%5EVIX9D": (14.29, 1797628501), "%5EVIX": (17.39, 1797628501), "%5EVIX3M": (20.29, 1797628501), "%5EVVIX": (87.58, 1797628501)}


def vix_read(values, broken=()):
    def read(url, *_):
        sym = url.split("/chart/")[1].split("?")[0]
        if sym in broken:
            raise OSError("no answer")
        return yahoo(*values[sym])
    return read


class KeptCopies(unittest.TestCase):
    def test_a_failure_keeps_the_copy_and_its_time_and_waits_before_the_next_try(self):
        t, calls = [1000.0], []

        def fetch(prev):
            calls.append(t[0])
            if len(calls) == 2:
                raise ValueError("bad body")
            return {"n": len(calls)}
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "x.json"
            k = Kept("x", fetch, lambda data, age: age >= 60, f, lambda: t[0])
            k.refresh()
            self.assertEqual((k.data, k.at, k.error), ({"n": 1}, 1000.0, None))
            t[0] = 1030
            k.refresh()
            self.assertEqual(len(calls), 1)                                    # not due yet
            t[0] = 1061
            k.refresh()
            self.assertEqual((k.data, k.at), ({"n": 1}, 1000.0))               # the good copy, with its own time
            self.assertIn("bad body", k.error)
            t[0] = 1061 + RETRY_S - 1
            k.refresh()
            self.assertEqual(len(calls), 2)
            t[0] = 1061 + RETRY_S
            k.refresh()
            self.assertEqual((k.data, k.error), ({"n": 3}, None))
            again = Kept("x", fetch, lambda data, age: age >= 60, f, lambda: t[0])       # a new process: the saved copy, no fetch
            again.refresh()
            self.assertEqual((again.data, len(calls)), ({"n": 3}, 3))


class VixCurve(unittest.TestCase):
    def test_ratios_and_labels(self):
        c = vixcurve.curve(vixcurve.fetch(vix_read(VIX), None))
        self.assertEqual((c["r_9d_30d"], c["r_30d_3m"]), ({"ratio": 0.8217, "state": "normal"}, {"ratio": 0.8571, "state": "normal"}))
        self.assertEqual(c["asof"], "2026-12-18T21:15:01+00:00")               # Friday 4:15 PM ET, Yahoo's own time
        self.assertTrue(c["same_minute"])
        up = dict(VIX, **{"%5EVIX9D": (17.40, 1797628501)})                    # 17.40 / 17.39 = 1.0006
        self.assertEqual(vixcurve.curve(vixcurve.fetch(vix_read(up), None))["r_9d_30d"]["state"], "inverted")
        even = dict(VIX, **{"%5EVIX9D": (17.39, 1797628501)})
        self.assertEqual(vixcurve.curve(vixcurve.fetch(vix_read(even), None))["r_9d_30d"]["state"], "normal")

    def test_values_of_different_times_are_not_one_moment(self):
        late = dict(VIX, **{"%5EVVIX": (87.58, 1797628501 - 901)})
        self.assertFalse(vixcurve.curve(vixcurve.fetch(vix_read(late), None))["same_minute"])

    def test_one_index_missing_keeps_its_last_value_and_is_named(self):
        first = vixcurve.fetch(vix_read(VIX), None)
        got = vixcurve.fetch(vix_read(dict(VIX, **{"%5EVIX": (18.0, 1797700000)}), broken=("%5EVIX3M",)), first)
        self.assertEqual((got["failed"], got["values"]["3M"]), (["3M"], first["values"]["3M"]))
        none = vixcurve.curve(vixcurve.fetch(vix_read(VIX, broken=("%5EVIX3M",)), None))
        self.assertIsNone(none["r_30d_3m"])
        self.assertIsNone(none["values"]["3M"])
        with self.assertRaises(ValueError):
            vixcurve.fetch(vix_read(VIX, broken=tuple(VIX)), None)


class Auctions(unittest.TestCase):
    def setUp(self):
        self.up, self.done = auctions.parse(raw("td_upcoming.json")), auctions.results(None, auctions.parse(raw("td_auctioned.json")))

    def test_the_coming_ones(self):
        v = auctions.view(self.up, self.done, NOW)
        self.assertEqual([(r["date"], r["time"], r["term"], r["type"], r["amount"], r["reopening"], r["closed"]) for r in v["next"]],
                         [("2026-12-22", "13:00", "20-Year", "Bond", 13e9, True, False), ("2026-12-23", "11:30", "2-Year", "FRN", 28e9, True, False),
                          ("2026-12-23", "13:00", "5-Year", "TIPS", 24e9, True, False)])
        self.assertEqual(v["more"], 3)                                         # the 2-, 5- and 7-year notes of 28-29 Dec
        # the last six 20-years: 2.63 2.73 2.57 2.53 2.64 2.75 = 15.85 / 6
        self.assertEqual((v["next"][0]["avg"], v["next"][0]["n"]), (2.6417, 6))
        self.assertFalse(any(r["type"] == "Bill" for r in self.up))

    def test_the_last_result_against_the_six_before_it(self):
        last, = auctions.view(self.up, self.done, NOW)["last"]
        self.assertEqual((last["date"], last["term"], last["yield"], last["cover"], last["at_high"]), ("2026-12-10", "30-Year", 5.3, 2.57, 56.65))
        # 2.36 2.54 2.61 2.39 2.44 2.33 = 14.67 / 6; the 30-year TIPS of 20 Aug (2.82) is another group
        self.assertEqual((last["avg"], last["n"]), (2.445, 6))

    def test_closed_without_a_result_yet_then_the_result(self):
        t = datetime(2026, 12, 22, 18, 2, tzinfo=timezone.utc)                 # 1:02 PM ET
        self.assertTrue(auctions.waiting(self.up, self.done, t))
        self.assertTrue(auctions.view(self.up, self.done, t)["next"][0]["closed"])
        self.assertFalse(auctions.waiting(self.up, self.done, t - timedelta(minutes=3)))
        got = dict(self.up[0], cover=2.7, **{"yield": 5.1})
        done = auctions.results([got], self.done)
        self.assertFalse(auctions.waiting(self.up, done, t))
        v = auctions.view(self.up, done, t)
        self.assertEqual((v["last"][0]["cover"], v["last"][0]["avg"], v["next"][0]["type"]), (2.7, 2.6417, "FRN"))

    def test_a_body_that_is_not_the_list_is_refused(self):
        for bad in (b'{"error": 1}', b'["x"]', b"<html>"):
            with self.assertRaises(ValueError):
                auctions.parse(bad)


class Fed(unittest.TestCase):
    def setUp(self):
        self.meetings = fed.parse_meetings(raw("fomccalendars.htm"))

    def test_the_2027_meetings_as_the_fed_lists_them(self):
        got = [(m["start"][5:], m["end"][5:], m["projections"]) for m in self.meetings if m["start"] >= "2027"]
        self.assertEqual(got, [("01-26", "01-27", False), ("03-16", "03-17", True), ("04-27", "04-28", False), ("06-08", "06-09", True),
                               ("07-27", "07-28", False), ("09-14", "09-15", True), ("10-26", "10-27", False), ("11-16", "11-17", True)])
        self.assertIn({"start": "2023-01-31", "end": "2023-02-01", "projections": False}, self.meetings)      # "Jan/Feb 31-1"

    def test_blackout(self):
        self.assertEqual(fed.blackout(date(2027, 1, 26), date(2027, 1, 27)), (date(2027, 1, 16), date(2027, 1, 28)))
        self.assertEqual(fed.blackout(date(2027, 5, 1), date(2027, 5, 2))[0], date(2027, 4, 17))       # a meeting that starts on a Saturday
        m = fed.next_meeting(self.meetings, NOW)
        self.assertEqual((m["start"], m["blackout_start"], m["blackout_end"], m["in_blackout"]), ("2027-01-26", "2027-01-16", "2027-01-28", False))
        et = lambda *a: datetime(*a, tzinfo=fed.NY)
        self.assertFalse(fed.next_meeting(self.meetings, et(2027, 1, 15, 23, 59))["in_blackout"])
        self.assertTrue(fed.next_meeting(self.meetings, et(2027, 1, 16, 0, 0))["in_blackout"])
        on = fed.next_meeting(self.meetings, et(2027, 1, 27, 15, 0))
        self.assertEqual((on["start"], on["blackout_until"]), ("2027-01-26", "2027-01-28"))
        after = fed.next_meeting(self.meetings, et(2027, 1, 28, 12, 0))        # the day after: still silent, the next one is March
        self.assertEqual((after["start"], after["in_blackout"], after["blackout_until"]), ("2027-03-16", True, "2027-01-28"))
        self.assertFalse(fed.next_meeting(self.meetings, et(2027, 1, 29, 0, 0))["in_blackout"])

    def test_a_changed_page_is_an_error_not_old_dates(self):
        with self.assertRaises(ValueError):
            fed.parse_meetings(b"<html><h4>2027 FOMC Meetings</h4>January 26-27</html>")
        self.assertIsNone(fed.next_meeting(self.meetings, datetime(2028, 1, 1, tzinfo=timezone.utc)))

    def test_the_feeds(self):
        x = fed.parse_feed(raw("speeches.xml"))[0]
        self.assertEqual(x, {"title": "Bowman, Opening Remarks", "time": "2026-12-18T16:00:00+00:00",
                             "url": "https://www.federalreserve.gov/newsevents/speech/bowman20261218a.htm"})
        with self.assertRaises(ValueError):
            fed.parse_feed(b"<html>down</html>")
        other = b'<rss><item><title>A &amp; B</title><link>javascript:x</link><pubDate>Fri, 18 Dec 2026 16:00:00 GMT</pubDate></item></rss>'
        self.assertEqual(fed.parse_feed(other)[0]["url"], None)                # only the Fed's own pages are linked
        self.assertEqual(fed.parse_feed(other)[0]["title"], "A & B")

    def test_a_page_without_ends_is_read_at_once(self):
        """One search of a pattern holds every thread of the app while it runs."""
        month, head = b"fomc-meeting__month", b"<h4>2027 FOMC Meetings</h4>"
        for read, text in ((fed.parse_feed, b"<rss>" + b"<item>" * 30_000), (fed.parse_feed, b"<rss><item>" + b"<title>" * 30_000 + b"</item>"),
                           (fed.parse_meetings, head + month * 15_000), (fed.parse_meetings, head + (month + b"><strong>May</strong>") * 9_000),
                           (fed.parse_meetings, head + month + b"><strong>May</strong>" + b"fomc-meeting__date" * 15_000),
                           (fed.parse_meetings, head + month + b"><strong>May</strong>" + b"fomc-meeting__date>" * 15_000)):
            began = time.thread_time()
            with self.assertRaises(ValueError):
                read(text)
            self.assertLess(time.thread_time() - began, 1, text[:60])

    def test_speakers(self):
        ev = [{"title": t, "country": c, "time": x} for t, c, x in (
            ("FOMC Member Waller Speaks", "USD", "2026-12-22T15:00:00+00:00"), ("Fed Chair Powell Testifies", "USD", "2026-12-23T15:00:00+00:00"),
            ("FOMC Member Bowman Speaks", "USD", "2026-12-21T15:00:00+00:00"), ("ECB President Lagarde Speaks", "EUR", "2026-12-22T15:00:00+00:00"),
            ("FOMC Statement", "USD", "2026-12-22T19:00:00+00:00"))]
        self.assertEqual([s["title"] for s in fed.speakers(ev, NOW)], ["FOMC Member Waller Speaks", "Fed Chair Powell Testifies"])
        self.assertIsNone(fed.speakers(None, NOW))                             # no calendar: never "no speakers"


class Liquidity(unittest.TestCase):
    def test_net_and_the_week(self):
        n = liquidity.net(liquidity.parse_walcl(raw("walcl.csv")), liquidity.parse_tga(raw("tga.json")), liquidity.parse_rrp(raw("rrp.json")))
        T = n["terms"]
        self.assertEqual([(T[k]["value"], T[k]["date"], T[k]["prev"], T[k]["prev_date"]) for k in ("walcl", "tga", "rrp")],
                         [(6749.679, "2026-12-16", 6743.107, "2026-12-09"), (902.930, "2026-12-17", 805.541, "2026-12-10"),
                          (0.468, "2026-12-18", 0.376, "2026-12-11")])
        # 6749.679 - 902.930 - 0.468 = 5846.281; a week before 6743.107 - 805.541 - 0.376 = 5937.190; change -90.909
        self.assertEqual((n["net"], n["change"]), (5846.281, -90.909))

    def test_a_missing_term_or_week_leaves_a_blank(self):
        w = [["2026-12-09", 1.0], ["2026-12-16", 2.0]]
        self.assertEqual(liquidity.net(w, None, w)["net"], None)
        n = liquidity.net(w, [["2026-12-17", 1.0]], w)
        self.assertEqual((n["net"], n["change"]), (-1.0, None))
        holiday = [["2026-12-24", 5.0], ["2026-12-31", 6.0], ["2027-01-01", 7.0]]      # 25 Dec has none: the 24th is used
        self.assertEqual(liquidity._week_ago(holiday), ["2026-12-24", 5.0])
        self.assertIsNone(liquidity._week_ago([["2026-12-18", 5.0], ["2027-01-01", 7.0]]))
        for f, bad in ((liquidity.parse_tga, b'{"data": []}'), (liquidity.parse_walcl, b"<html>403</html>"), (liquidity.parse_rrp, b'{"repo": {"operations": []}}')):
            with self.assertRaises(ValueError):
                f(bad)


def ff(title, t, previous, forecast="", impact="High", country="USD"):
    return {"title": title, "time": t, "previous": previous, "forecast": forecast, "impact": impact, "country": country}


CPI_T = "2026-12-10T13:30:00+00:00"                                            # Thu 10 Dec 8:30 AM ET, filed under the 11th


class Results(unittest.TestCase):
    def setUp(self):
        self.files = json.loads(raw("nasdaq_events.json"))
        self.rows = results.parse(json.dumps({"data": {"rows": self.files["2026-12-11"]}}).encode())

    def test_numbers(self):
        for s, want in (("-1.690M", (Decimal("-1.690"), "M")), ("1,661K", (Decimal("1661"), "K")), ("3.7%", (Decimal("3.7"), "%")), ("336.04", (Decimal("336.04"), "")),
                        ("−0.5%", (Decimal("-0.5"), "%")), ("&nbsp;", None), (" ", None), ("5.25-5.50%", None), ("n/a", None), ("", None)):
            self.assertEqual(results.number(s), want, s)
        self.assertEqual(results.number("2.50%"), results.number("2.5%"))

    def test_the_monthly_and_yearly_cpi_share_a_name_and_are_told_apart_by_previous(self):
        m = results.match(ff("CPI m/m", CPI_T, "0.4%", "-0.1%"), self.rows)
        y = results.match(ff("CPI y/y", CPI_T, "3.7%", "3.6%"), self.rows)
        self.assertEqual((m["status"], m["actual"], m["surprise"], m["unit"]), ("matched", "-0.1%", 0.0, "%"))
        self.assertEqual((y["status"], y["actual"], y["surprise"]), ("matched", "3.7%", 0.1))
        claims = results.match(ff("Unemployment Claims", CPI_T, "181K", "192K"), self.rows)
        self.assertEqual((claims["actual"], claims["surprise"], claims["unit"]), ("193K", 1.0, "K"))

    def test_no_guess(self):
        why = lambda e, rows=None: (lambda r: (r["status"], r["why"], r["actual"], r["surprise"]))(results.match(e, self.rows if rows is None else rows))
        self.assertEqual(why(ff("CPI m/m", CPI_T, "0.9%"))[:2], ("unmatched", "neither the previous figure nor the forecast is the same"))
        self.assertEqual(why(ff("CPI m/m", "2026-12-10T15:00:00+00:00", "0.4%"))[:2], ("unmatched", "no row with this name and time"))
        self.assertEqual(why(ff("Beige Book", CPI_T, "1"))[:2], ("unmatched", "this release is not on the matching list"))
        self.assertEqual(why(ff("CPI m/m", CPI_T, ""))[:2], ("unmatched", "the calendar gives no previous figure to match on"))
        two = [{"time": "08:30", "name": "cpi", "actual": "0.2%", "previous": "0.4%"}, {"time": "08:30", "name": "cpi", "actual": "", "previous": "0.40%"}]
        self.assertEqual(why(ff("CPI m/m", CPI_T, "0.4%"), two), ("unmatched", "2 rows fit", None, None))      # even when only one is filled
        self.assertEqual(why(ff("CPI m/m", CPI_T, "0.4%"), two[1:])[:2], ("pending", "no result published yet"))
        self.assertEqual(results.match(ff("CPI m/m", CPI_T, "0.4%"), None)["status"], "pending")
        other = results.match(ff("CPI m/m", CPI_T, "0.4%", "0.2"), self.rows)
        self.assertEqual((other["actual"], other["surprise"]), ("-0.1%", None))                                # another unit: no surprise

    def test_this_weeks_calendar_against_nasdaqs_unfilled_file(self):
        week = forexfactory.normalize_events(json.loads(raw("ff_week.json")))
        rows = results.parse(json.dumps({"data": {"rows": self.files["2026-12-24"]}}).encode())
        t = datetime(2026, 12, 23, 13, 31, tzinfo=timezone.utc)
        got = {e["title"]: results.match(e, rows)["why"] for e in results.tracked(week, t) if e["time"].startswith("2026-12-23")}
        self.assertEqual(got, {"Core PCE Price Index m/m": "no result published yet", "Final GDP q/q": "no result published yet",
                               "Final GDP Price Index q/q": "neither the previous figure nor the forecast is the same"})      # 1.9% there, 1.8% at Nasdaq

    def test_a_revised_previous_figure_does_not_hide_the_result(self):
        """Nasdaq.com's own rows (read 24 Dec 2026): it shows the revised previous figure, the calendar the first one."""
        row = lambda time, name, actual, consensus, previous: {"time": time, "name": name, "actual": actual, "consensus": consensus, "previous": previous}
        jobs = [row("08:30", "nonfarm payrolls", "-6K", "92K", "144K"), row("08:30", "average hourly earnings", "0.2%", "0.3%", "0.4%"),
                row("08:30", "average hourly earnings", "3.0%", "3.0%", "3.2%"), row("10:00", "michigan consumer sentiment", "55.7", "53.4", "51.5"),
                row("10:00", "michigan 1-year inflation expectations", "3.5%", "", "3.7%")]
        ppi = [row("08:30", "ppi", "5.7%", "5.9%", "6.3%"), row("08:30", "ppi", "-0.1%", "-0.1%", "0.1%"),
               row("08:30", "core ppi", "0.4%", "0.2%", "0.0%"), row("08:30", "core ppi", "4.9%", "5.1%", "4.7%")]
        fri, tue = "2026-12-04T13:30:00+00:00", "2026-12-15T13:30:00+00:00"
        for rows, e, actual, surprise in ((jobs, ff("Non-Farm Employment Change", fri, "165K", "92K"), "-6K", -98.0),
                                          (jobs, ff("Average Hourly Earnings m/m", fri, "0.4%", "0.3%"), "0.2%", -0.1),
                                          (ppi, ff("PPI m/m", tue, "0.3%", "-0.1%"), "-0.1%", 0.0), (ppi, ff("Core PPI m/m", tue, "0.3%", "0.2%"), "0.4%", 0.2),
                                          (jobs, ff("Prelim UoM Inflation Expectations", "2026-12-04T15:00:00+00:00", "4.3%"), "3.5%", None)):
            r = results.match(e, rows)
            self.assertEqual((r["status"], r["actual"]), ("matched", actual), e["title"])
            self.assertAlmostEqual(r["surprise"], surprise) if surprise is not None else self.assertIsNone(r["surprise"])
        why = lambda e, rows: (lambda r: (r["status"], r["why"]))(results.match(e, rows))
        self.assertEqual(why(ff("PPI m/m", tue, "0.3%", "0.5%"), ppi)[0], "unmatched")                          # neither figure
        self.assertEqual(why(ff("PPI m/m", tue, "0.3%"), ppi[:1])[0], "unmatched")                              # one row, but it could be the yearly figure
        self.assertEqual(why(ff("PPI m/m", tue, "6.3%", "-0.1%"), ppi), ("unmatched", "2 rows fit"))            # previous says one row, forecast the other
        self.assertEqual(why(ff("PPI m/m", tue, "0.3%", "-0.1%"), ppi + [dict(ppi[1], actual="")]), ("unmatched", "2 rows fit"))
        self.assertEqual(why(ff("Prelim UoM Consumer Sentiment", "2026-12-04T15:00:00+00:00", "51.0"), jobs + [jobs[3]]), ("unmatched", "2 rows fit"))
        old = {k: v for k, v in jobs[0].items() if k != "consensus"}                                            # rows kept from before 24 Dec
        self.assertEqual(why(ff("Non-Farm Employment Change", fri, "165K", "92K"), [old])[0], "unmatched")

    def test_which_days_are_asked_for_and_the_day_after_rule(self):
        t0 = datetime(2026, 12, 10, 13, 31, tzinfo=timezone.utc)
        ev = [ff("CPI m/m", CPI_T, "0.4%", "-0.1%"), ff("Core PCE Price Index m/m", "2026-12-11T13:30:00+00:00", "0.3%"),
              ff("Unemployment Claims", CPI_T, "181K", impact="Low"), ff("CPI m/m", CPI_T, "0.4%", country="CAD")]
        self.assertEqual([e["title"] for e in results.tracked(ev, t0)], ["CPI m/m"])                           # out already, USD, High or Medium
        self.assertEqual(results.wanted(ev, {}, t0), ["2026-12-10"])
        asked = []

        def read(url):
            asked.append(url)
            return json.dumps({"data": {"rows": self.files["2026-12-11"]}}).encode()
        data = results.fetch(read, ev, None, t0)
        self.assertEqual(asked, ["https://api.nasdaq.com/api/calendar/economicevents?date=2026-12-11"])
        self.assertEqual(results.wanted(ev, data["days"], t0 + timedelta(hours=1)), [])                        # its results are in
        self.assertEqual(results.view(ev, data, t0)[0]["actual"], "-0.1%")
        # a file read before a release says nothing about it
        early = {"days": {"2026-12-10": dict(data["days"]["2026-12-10"], read="2026-12-10T12:00:00+00:00")}}
        self.assertEqual(results.view(ev, early, t0)[0]["status"], "pending")
        empty = {"2026-12-10": {"read": t0.isoformat(), "rows": [{"time": "08:30", "name": "cpi", "actual": "", "previous": "0.4%"}]}}
        self.assertEqual(results.wanted(ev, empty, t0 + timedelta(minutes=1)), [])
        self.assertEqual(results.wanted(ev, empty, t0 + timedelta(minutes=2)), ["2026-12-10"])
        self.assertEqual(results.wanted(ev, empty, t0 + timedelta(hours=13)), ["2026-12-10"])
        both = datetime(2026, 12, 11, 13, 31, tzinfo=timezone.utc)

        def half(url):                                                         # one day that fails does not hold up the other
            if url.endswith("2026-12-11"):
                raise OSError("HTTP 500")
            return json.dumps({"data": {"rows": []}}).encode()
        self.assertEqual(list(results.fetch(half, ev, None, both)["days"]), ["2026-12-11"])
        with self.assertRaises(OSError):
            results.fetch(half, ev, None, t0)
        bad = {"2026-12-10": {"read": t0.isoformat(), "rows": []}}
        self.assertEqual(results.wanted(ev, bad, t0 + timedelta(minutes=29)), [])
        self.assertEqual(results.wanted(ev, bad, t0 + timedelta(minutes=30)), ["2026-12-10"])


def stock(sym, nq, es, day, **kw):
    return dict({"symbol": sym, "name": sym, "w_nq": nq, "w_es": es, "earn_known": True,
                 "earnings": {"date": day, "when": "after close", "status": "estimated"} if day else None}, **kw)


class Reports(unittest.TestCase):
    scr = {"earnings_asof": "2026-12-21T21:05:00+00:00", "weights_asof": "2026-12-21T18:35:00+00:00", "earnings_through": "2027-02-20",
           "totals": {"NQ": {"futures": {"price": 28118.25, "time": "t"}}, "ES": {"futures": {"price": 7372.0, "time": "t"}}},
           "stocks": [stock("MSFT", 8.62, 5.05, "2027-01-27"), stock("AAPL", 12.6, 7.38, "2027-01-28"), stock("SMALL", 0.99, 0.4, "2026-12-22")],
           "more": [stock("JPM", 0.0, 1.21, "2027-01-14")]}

    def test_the_next_one_when_none_is_near(self):
        r = big_reports(self.scr, [date(2026, 12, 21), date(2026, 12, 22)], date(2026, 12, 21))
        self.assertEqual((r["soon"], r["next"]["symbol"], r["through"]), ([], "JPM", "2026-12-22"))
        self.assertEqual((r["next"]["pts_nq"], r["next"]["pts_es"]), (None, 0.89))                            # 1.21% x 7372 x 1% = 0.892

    def test_points_per_one_percent(self):
        r = big_reports(self.scr, [date(2027, 1, 27), date(2027, 1, 28)], date(2027, 1, 27))
        self.assertEqual([x["symbol"] for x in r["soon"]], ["MSFT", "AAPL"])
        # 8.62% x 28118.25 x 1% = 24.24; 12.6% x 28118.25 x 1% = 35.43; 7.38% x 7372 x 1% = 5.44
        self.assertEqual((r["soon"][0]["pts_nq"], r["soon"][1]["pts_nq"], r["soon"][1]["pts_es"]), (24.24, 35.43, 5.44))

    def test_unknown_dates_and_missing_inputs_are_said(self):
        scr = dict(self.scr, more=[stock("INTC", 1.1, 0.5, None, earn_known=False), stock("COST", 1.1, 0.5, None)])
        self.assertEqual(big_reports(scr, [date(2026, 12, 21)], date(2026, 12, 21))["unknown"], ["INTC"])
        self.assertIn("first load", big_reports(None, [date(2026, 12, 21)], date(2026, 12, 21))["error"])
        self.assertEqual(big_reports(dict(self.scr, earnings_asof=None), [date(2026, 12, 21)], date(2026, 12, 21))["error"], "no earnings dates")
        two = [date(2026, 12, 21), date(2026, 12, 22)]
        self.assertIn("ends 2026-12-21", big_reports(dict(self.scr, earnings_through="2026-12-21"), two, two[0])["error"])
        self.assertIsNone(big_reports(dict(self.scr, earnings_through="2026-12-22"), two, two[0])["error"])
        self.assertEqual(big_reports(dict(self.scr, stocks=[], more=[]), two, two[0])["error"], "no index weights")

    def test_a_large_name_without_a_price_is_still_in_the_list(self):
        d = Drivers(top=1, opener=lambda *a, **k: (_ for _ in ()).throw(OSError("down")), clock=lambda: 1797800000.0)
        d._slow.update(weights={"asof": "x", "NQ": [("AAPL", "Apple", 12.0), ("COST", "Costco", 1.1), ("LOW", "Lowe", 0.9)], "ES": [("AAPL", "Apple", 7.0)]},
                       weights_at=1797800000.0)
        out = d.get()
        self.assertEqual((out["stocks"], [(m["symbol"], m["w_nq"], m["w_es"]) for m in out["more"]]), ([], [("AAPL", 12.0, 7.0), ("COST", 1.1, 0.0)]))

    def test_the_two_sessions_come_from_the_market_calendar(self):
        s = lambda d: marketcal.sessions_ahead(d, 3)[1:]                       # as gexpro/components.py hands it in
        self.assertEqual(s(date(2026, 12, 24)), [date(2026, 12, 24), date(2026, 12, 28)])                      # Christmas and a weekend


def answers(url, *_):
    """Every source, from the fixtures."""
    for part, body in ((auctions.UPCOMING, "td_upcoming.json"), (auctions.RECENT, "td_auctioned.json"), (auctions.HISTORY, "td_auctioned.json"),
                       (fed.PRESS, "speeches.xml"), (fed.SPEECHES, "speeches.xml"), (fed.MEETINGS, "fomccalendars.htm"),
                       (liquidity.RRP, "rrp.json"), (liquidity.WALCL, "walcl.csv")):
        if url == part:
            return raw(body)
    if "operating_cash_balance" in url:
        return raw("tga.json")
    if "yahoo" in url:
        return vix_read(VIX)(url)
    raise AssertionError(url)


class Page(unittest.TestCase):
    def macro(self, github, read=answers, state=None, events=(), now=NOW):
        return Macro(state, events=lambda: list(events), screener=lambda: Reports.scr, sessions=lambda d: marketcal.sessions_ahead(d, 3)[1:],
                     github=github, read=read, clock=lambda: now.timestamp())

    def test_the_hosted_build_reads_everything_and_the_pc_copies_two_parts(self):
        ev = [ff("CPI m/m", CPI_T, "0.4%", "-0.1%")]
        files = json.loads(raw("nasdaq_events.json"))
        g = self.macro(True, lambda u, *a: json.dumps({"data": {"rows": files["2026-12-11"]}}).encode() if "nasdaq.com" in u else answers(u), events=ev)
        page = json.loads(json.dumps(g.get(wait=True)))
        self.assertEqual((page["liquidity"]["net"], page["results"]["items"][0]["actual"], page["fed"]["meeting"]["start"]), (5846.281, "-0.1%", "2027-01-26"))
        self.assertTrue(all(r["error"] is None for r in g.sources()), [r for r in g.sources() if r["error"]])
        asked = []

        def pc(url, *a):
            asked.append(url)
            return json.dumps(page).encode() if "wsevwevx.github.io" in url else answers(url)
        got = self.macro(False, pc, events=ev).get(wait=True)
        self.assertFalse([u for u in asked if "nasdaq.com" in u or "stlouisfed" in u])                         # never from this PC
        self.assertEqual((got["liquidity"]["net"], got["results"]["items"], got["results"]["hosted"]), (5846.281, page["results"]["items"], True))
        self.assertEqual(got["liquidity"]["read"]["walcl"], page["liquidity"]["read"]["walcl"])                # the time GitHub read it
        self.assertNotIn("github", got)

    def test_a_hosted_copy_without_the_parts_is_an_error_not_a_blank(self):
        m = self.macro(False, lambda u, *a: b'{"now": 1}' if "github.io" in u else answers(u))
        p = m.get(wait=True)
        self.assertIsNone(p["liquidity"]["net"])
        self.assertIn("hosted site's copy could not be read", p["liquidity"]["error"])
        rows = {r["name"]: r for r in m.sources()}
        self.assertTrue(rows["Release results"]["error"] and rows["Fed balance sheet"]["error"])
        self.assertIsNone(rows["Treasury auctions"]["error"])
        self.assertIn("via the hosted site", rows["Fed balance sheet"]["provider"])

    def test_a_hosted_part_the_page_cannot_read_is_not_kept_and_the_last_good_copy_stays(self):
        result = {"title": "CPI m/m", "time": CPI_T, "status": "matched"}
        whole = {"walcl": {"data": [["2026-12-09", 6700.0], ["2026-12-16", 6710.0]], "fetched_at": "2026-12-22T12:00:00+00:00", "error": None},
                 "results": {"data": [result], "fetched_at": "2026-12-22T12:00:00+00:00", "error": None}}
        says, now = [whole], [NOW]
        m = Macro(None, github=False, clock=lambda: now[0].timestamp(), read=lambda u, *a: json.dumps({"github": says[0]}).encode() if "github.io" in u else answers(u))
        m.refresh()
        good = m.page()
        self.assertEqual((good["results"]["items"], good["liquidity"]["terms"]["walcl"]["value"], good["results"]["error"]), ([result], 6710.0, None))
        for part, field, odd in (("walcl", "data", 5), ("walcl", "data", [["2026-12-16", "x"]]), ("walcl", "data", [[5, 1.0]]), ("walcl", "fetched_at", 5), ("walcl", "error", [1]),
                                 ("results", "data", 5), ("results", "data", [5]), ("results", "data", [{"title": "CPI m/m"}]), ("results", "fetched_at", {"a": 1})):
            says[0], now[0] = {**whole, part: {**whole[part], field: odd}}, now[0] + timedelta(minutes=6)
            m.refresh()
            page, rows = m.page(), {r["name"]: r for r in m.sources()}
            self.assertEqual((page["results"]["items"], page["liquidity"]["terms"]["walcl"]), ([result], good["liquidity"]["terms"]["walcl"]), (part, field, odd))
            self.assertIn("could not be read", rows["Release results"]["error"])

    def test_every_source_down_says_so_and_invents_nothing(self):
        def down(url, *a):
            raise OSError("no route")
        p = self.macro(True, down).get(wait=True)
        self.assertEqual((p["vix"]["curve"], p["auctions"]["next"], p["auctions"]["last"], p["fed"]["meeting"], p["liquidity"]["net"]), (None, [], [], None, None))
        for k in ("vix", "auctions", "fed", "liquidity"):
            self.assertIn("no route", p[k]["error"])
        self.assertIn("no route", p["fed"]["meeting_error"])

    def test_the_saved_copies_spare_the_next_build_the_requests(self):
        n = []
        with tempfile.TemporaryDirectory() as d:
            count = lambda u, *a: n.append(u) or answers(u)
            self.macro(True, count, Path(d)).get(wait=True)
            first = len(n)
            self.macro(True, count, Path(d), now=NOW + timedelta(minutes=3)).get(wait=True)
            self.assertEqual(len(n), first)
            self.macro(True, count, Path(d), now=NOW + timedelta(minutes=5)).get(wait=True)
            self.assertEqual({u.split("/chart/")[-1].split("?")[0] for u in n[first:]}, set(VIX))              # only the VIX curve is due

    def test_a_calendar_that_was_not_read_is_no_calendar(self):
        now = datetime.now(timezone.utc)
        ev = lambda **cal: FeedsComponent(calendar=SimpleNamespace(peek=lambda: cal or None))._events()
        self.assertIsNone(ev())
        self.assertIsNone(ev(events=[], fetched_at=None, error="429"))
        self.assertIsNone(ev(events=[{}], fetched_at=(now - timedelta(hours=25)).isoformat()))
        self.assertEqual(ev(events=[{}], fetched_at=(now - timedelta(hours=1)).isoformat()), [{}])

    def test_the_component_serves_it(self):
        c = FeedsComponent(macro=self.macro(True))
        self.assertIn("/api/macro", c.routes())
        code, body = c.routes()["/api/macro"](None)
        self.assertEqual((code, "vix" in body), (200, True))


if __name__ == "__main__":
    unittest.main()
