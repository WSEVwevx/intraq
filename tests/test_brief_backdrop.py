"""What a session brief says beside its levels (upgrade C2, C3, C4): the results already out, the day's auctions, the Fed, large
reports, the CFTC groups and the 0DTE share of the last session's volume. Context only, never newer than the brief."""
import unittest
from datetime import date, datetime, timezone
from types import SimpleNamespace

from briefings import backdrop
from briefings.compose import compose
from gexpro import context
from gexpro.tradier_tape import day_volume, too_early, zero_dte
from gexsys.marketcal import NY

TUE = date(2026, 12, 22)
NOW = datetime(2026, 12, 22, 9, 0, tzinfo=NY)


def macro(**over):
    m = {"results": {"items": [], "error": None},
         "auctions": {"ready": True, "error": None, "more": 1, "next": [
             {"date": "2026-12-22", "time": "13:00", "term": "20-Year", "word": "bond", "reopening": True, "amount": 13e9, "avg": 2.6417, "n": 6},
             {"date": "2026-12-23", "time": "11:30", "term": "2-Year", "word": "FRN", "reopening": True, "amount": 28e9, "avg": None, "n": 0}]},
         "fed": {"meeting": {"start": "2027-01-26", "end": "2027-01-27", "blackout_start": "2027-01-16", "blackout_end": "2027-01-28"},
                 "meeting_error": None, "speakers": [{"title": "FOMC Member Waller Speaks", "time": "2026-12-22T18:00:00+00:00"},
                                                     {"title": "Fed Chair Powell Speaks", "time": "2026-12-23T18:00:00+00:00"}]},
         "earnings": {"error": None, "through": "2026-12-23", "soon": [], "unknown": [],
                      "next": {"symbol": "JPM", "date": "2027-01-14", "when": "before open", "status": "confirmed", "w_nq": 0.0, "w_es": 1.2,
                               "pts_nq": None, "pts_es": 0.89}}}
    m.update(over)
    return m


class Lines(unittest.TestCase):
    def test_todays_auctions_only(self):
        self.assertEqual(backdrop.auctions_line(macro(), TUE),
                         "20-year bond (reopening), $13B at 1:00 PM ET; its last 6 drew 2.64 bids per dollar sold.")
        self.assertEqual(backdrop.auctions_line(macro(), date(2026, 12, 24)), "No note, bond, TIPS or floating-rate auction.")
        self.assertEqual(backdrop.auctions_line(macro(auctions={"ready": False, "error": "HTTP 503"}), TUE), "Unavailable: HTTP 503.")

    def test_a_day_that_fills_the_list_says_more_may_follow(self):
        a = macro()["auctions"]
        a["next"] = a["next"][:1]
        self.assertTrue(backdrop.auctions_line(macro(auctions=a), TUE).endswith("More may follow: see News."))

    def test_a_list_read_over_a_day_ago_says_nothing_about_today(self):
        old = dict(macro()["auctions"], next=[], read="2026-12-14T14:00:00+00:00", error="HTTP 503")
        self.assertEqual(backdrop.auctions_line(macro(auctions=old, now="2026-12-22T14:00:00+00:00"), TUE), "Unavailable: last read Mon Dec 14, HTTP 503.")
        kept = dict(old, read="2026-12-22T09:00:00+00:00")
        self.assertEqual(backdrop.auctions_line(macro(auctions=kept, now="2026-12-22T14:00:00+00:00"), TUE), "No note, bond, TIPS or floating-rate auction.")

    def test_the_fed_before_in_and_after_the_blackout(self):
        say = lambda d: backdrop.fed_line(macro(), d)
        self.assertEqual(say(TUE), "Next FOMC Tue-Wed Jan 26-27, in 35 days; blackout from Sat Jan 16. Speaking: Waller 1:00 PM ET.")
        self.assertEqual(say(date(2027, 1, 25)), "Next FOMC Tue-Wed Jan 26-27, tomorrow; blackout through Thu Jan 28.")
        self.assertEqual(say(date(2027, 1, 26)), "FOMC meeting in session, decision Wed Jan 27; blackout through Thu Jan 28.")
        self.assertEqual(say(date(2027, 1, 27)), "FOMC decision day; blackout through Thu Jan 28.")
        self.assertEqual(say(date(2027, 1, 28)), "The FOMC meeting ended Wed Jan 27; blackout through Thu Jan 28.")     # the Asia brief that evening
        off = backdrop.fed_line(macro(fed={"meeting": None, "meeting_error": "HTTP 500", "speakers": None}), TUE)
        self.assertEqual(off, "Next FOMC unavailable: HTTP 500. Speakers unavailable: the calendar has not loaded.")

    def test_large_reports(self):
        self.assertEqual(backdrop.reports_line(macro(), TUE), "No name of 1% or more of either index through Wed Dec 23. Next: JPM Thu Jan 14 "
                         "before open, 1.2% of SPX: each 1% it moves = 0.9 ES pts.")
        nv = {"symbol": "NVDA", "date": "2026-12-22", "when": "after close", "status": "estimated", "w_nq": 8.9, "w_es": 7.2, "pts_nq": 25.12, "pts_es": 5.34}
        e = dict(macro()["earnings"], soon=[dict(nv, date="2026-12-21"), nv], unknown=["XYZ"])
        self.assertEqual(backdrop.reports_line(macro(earnings=e), TUE), "NVDA Tue Dec 22 after close (estimated date), 8.9% of NDX, 7.2% of SPX: "
                         "each 1% it moves = 25.1 NQ / 5.3 ES pts. No date read for XYZ.")            # Monday's report is not ahead of Tuesday
        self.assertEqual(backdrop.reports_line(macro(earnings={"error": "no index weights"}), TUE), "Unavailable: no index weights.")

    def test_no_backdrop_and_a_failed_one(self):
        self.assertEqual(backdrop.also(None, TUE), [])
        self.assertEqual(backdrop.also({"off": "it could not be read (OSError)"}, TUE), [{"label": "Backdrop", "text": "Unavailable: it could not be read (OSError)."}])
        self.assertEqual([x["label"] for x in backdrop.also(macro(), TUE)], ["Auctions", "Fed", "Big reports"])


class Results(unittest.TestCase):
    def run_one(self, item, hour=8, error=None, forecast="0.2%"):
        e = {"time": datetime(2026, 12, 22, hour, 30, tzinfo=NY).isoformat(), "country": "USD", "title": "Core PCE Price Index m/m", "detail": "F 0.2%",
             "forecast": forecast}
        rows = [dict(item, title=e["title"], time="2026-12-22T13:30:00+00:00")] if item else []
        backdrop.add_results([e], macro(results={"items": rows, "error": error}), NOW)
        return e.get("result")

    def test_only_what_was_out_when_the_brief_was_written(self):
        hit = {"status": "matched", "actual": "0.3%", "surprise": 0.1, "unit": "%", "forecast": "0.2%", "why": None}
        self.assertEqual(self.run_one(hit), {"actual": "0.3%", "surprise": 0.1, "unit": "%", "forecast": "0.2%"})
        self.assertIsNone(self.run_one(hit, forecast="0.1%")["surprise"])               # the calendar's forecast has changed since: no difference
        self.assertIsNone(self.run_one(hit, hour=10))                                    # 10:30 is after the 9:00 brief: no result, no "pending"

    def test_a_missing_result_says_why(self):
        self.assertEqual(self.run_one({"status": "pending", "why": "no result published yet"}), {"why": "no result published yet", "unmatched": False})
        self.assertEqual(self.run_one({"status": "unmatched", "why": "2 rows fit"}), {"why": "2 rows fit", "unmatched": True})
        self.assertEqual(self.run_one(None, error="HTTP 403")["why"], "HTTP 403")


class ZeroDte(unittest.TestCase):
    D = date(2026, 12, 21)

    def day(self, d=D, same="2026-12-21T21:16:00+00:00", later="2026-12-21T21:16:00+00:00"):          # 4:16 PM ET
        vol = {"SPXW261221C07400000": 60, "SPXW261222P07400000": 30, "SPX270115C07000000": 10,
               "SPY261221P00740000": 3, "SPY270201C00740000": 1, "NDXP261221C28000000": 5}
        return {"odte": day_volume({"vol": vol, "at": {(p, s): same if s else later for p in ("SPX", "SPY", "NDX", "QQQ") for s in (True, False)}}, d)}

    def test_the_share_of_contracts_that_expired_that_day(self):
        self.assertEqual(zero_dte(self.day(), self.D), {"day": "2026-12-21", "through": "2027-02-01", "roots": {
            "NDX": {"volume": 5, "share": 1.0}, "SPX": {"volume": 100, "share": 0.6}, "SPY": {"volume": 4, "share": 0.75}}})

    def test_volumes_from_before_the_close_are_not_a_day(self):
        before = "2026-12-21T21:14:00+00:00"                             # 4:14 PM ET: these options trade to 4:15
        # 18 Dec 2026: the chains expiring that day were last read at 4:00 PM on this PC, the later ones until midnight
        for st in (self.day(same=before), self.day(later=before), self.day(same="")):
            early = zero_dte(st, self.D)
            self.assertNotIn("roots", early)
            self.assertIn("after that day's close", early["why"])
        day = self.day()
        day["odte"]["SPX"]["at"] = before
        self.assertEqual(sorted(zero_dte(day, self.D)["roots"]), ["NDX", "SPY"])
        self.assertEqual(len(too_early({}, self.D)), 4)

    def test_an_early_close_has_its_own_time(self):
        d, at = date(2026, 11, 27), "2026-11-27T18:16:00+00:00"                          # closes at 1:00 PM ET
        st = {"odte": day_volume({"vol": {"SPY261127C00700000": 2}, "at": {("SPY", True): at, ("SPY", False): at}}, d)}
        self.assertEqual(zero_dte(st, d)["roots"], {"SPY": {"volume": 2, "share": 1.0}})

    def test_no_volumes_says_why(self):
        self.assertEqual(zero_dte(None, self.D)["why"], "that day's option volumes have not been read yet")
        self.assertEqual(zero_dte({"want": {}, "odte": day_volume({"vol": {}, "at": {}}, self.D), "why": "no Tradier chain was saved on this PC that day"}, self.D)["why"],
                         "no Tradier chain was saved on this PC that day")


class Context(unittest.TestCase):
    def feeds(self, **over):
        boom = lambda *a, **k: (_ for _ in ()).throw(OSError("down"))
        base = dict(calendar=SimpleNamespace(get=lambda: {"events": [], "fetched_at": "x"}), posts=SimpleNamespace(get=lambda: {"posts": []}),
                    macro=SimpleNamespace(get=lambda wait: {"wait": wait}), positioning=SimpleNamespace(get=lambda: {"markets": {}}))
        base.update({k: SimpleNamespace(get=boom) for k, v in over.items() if v == "down"})
        return SimpleNamespace(**base)

    gex = SimpleNamespace(workers={})

    def test_the_live_snapshot_has_the_backdrop(self):
        days = []
        ctx = context.snapshot(self.gex, self.feeds(), dte=lambda d: days.append(d) or {"day": d.isoformat(), "why": "x"})
        self.assertEqual((ctx["macro"], ctx["positioning"]), ({"wait": True}, {"markets": {}}))
        self.assertEqual(days, [context.last_closed(datetime.now(timezone.utc))])
        self.assertNotIn("zero_dte", context.snapshot(self.gex, self.feeds()))              # the hosted site has no Tradier volumes

    def test_each_part_fails_alone(self):
        with self.assertLogs("gexpro.context", "WARNING"):
            ctx = context.snapshot(self.gex, self.feeds(macro="down", positioning="down"))
        self.assertEqual(ctx["macro"], {"off": "it could not be read (OSError)"})
        self.assertEqual(ctx["positioning"]["error"], "the CFTC report could not be read (OSError)")

    def test_a_brief_rebuilt_after_the_open_gets_none_of_it(self):
        ctx = context.snapshot_before_open(self.gex, self.feeds(), TUE, now=datetime(2026, 12, 22, 16, 0, tzinfo=timezone.utc))
        self.assertFalse({"macro", "positioning", "zero_dte"} & set(ctx))

    def test_the_last_closed_session(self):
        at = lambda *a: context.last_closed(datetime(*a, tzinfo=NY))
        self.assertEqual(at(2026, 12, 21, 19, 0), date(2026, 12, 21))           # the Asia brief: Monday's own session
        self.assertEqual(at(2026, 12, 22, 9, 0), date(2026, 12, 21))
        self.assertEqual(at(2026, 12, 20, 19, 0), date(2026, 12, 18))           # Sunday evening: Friday
        self.assertEqual(at(2026, 11, 27, 13, 0), date(2026, 11, 27))           # an early close


class Brief(unittest.TestCase):
    def brief(self, **extra):
        ev = [{"title": "CPI m/m", "country": "USD", "time": "2026-12-22T13:30:00+00:00", "impact": "High", "forecast": "0.2%", "previous": "0.3%"}]
        ctx = {"now": NOW.isoformat(), "events": ev, "markets": [{"market": m, "price": p, "em": {}, "nearest": {}} for m, p in (("NQ", 28000.0), ("ES", 7400.0))], **extra}
        return compose("nyam", ctx, NOW, TUE)

    def test_it_all_arrives_in_the_brief(self):
        g = [{"name": "Leveraged funds", "net": 6566, "change": 9739, "rank": 96, "pct_oi": 2.0, "key": "lev_money", "label": "x"}]
        hit = {"title": "CPI m/m", "time": "2026-12-22T13:30:00+00:00", "status": "matched", "actual": "0.4%", "surprise": 0.2, "unit": "%", "forecast": "0.2%"}
        b = self.brief(macro=macro(results={"items": [hit], "error": None}), positioning={"markets": {"NQ": {"asof": "2026-12-15", "weeks": 156, "groups": g}}, "error": "ES: HTTP 500"},
                       zero_dte={"day": "2026-12-21", "through": "2027-02-01", "roots": {"NDX": {"volume": 5, "share": .5}}})
        self.assertEqual(b["calendar"][0]["items"][0]["result"]["actual"], "0.4%")
        self.assertEqual(len(b["also"]), 3)
        nq, es = (m["positioning"] for m in b["markets"])
        self.assertEqual(nq["cftc"], {"asof": "2026-12-15", "weeks": 156, "groups": [{"name": "Leveraged funds", "net": 6566, "change": 9739, "rank": 96}]})
        self.assertEqual(nq["zero_dte"]["rows"], [{"root": "NDX", "volume": 5, "share": .5}])
        self.assertEqual(es["cftc"], {"why": "ES: HTTP 500"})
        self.assertEqual(es["zero_dte"], {"day": "2026-12-21", "why": "no SPX or SPY volume was saved"})

    def test_without_the_backdrop_the_brief_is_as_before(self):
        b = self.brief()
        self.assertEqual((b["also"], [m["positioning"] for m in b["markets"]]), ([], [None, None]))
        self.assertNotIn("result", b["calendar"][0]["items"][0])


if __name__ == "__main__":
    unittest.main()
