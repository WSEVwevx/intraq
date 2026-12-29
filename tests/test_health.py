"""Data health (gexpro/health.py): what makes a source ok, late, failing or down, and the rows of the engine and the feeds."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from gexpro.health import HealthComponent, collect, status

NOW = datetime(2026, 11, 4, 15, 0, tzinfo=timezone.utc)
ago = lambda h: (NOW - timedelta(hours=h)).isoformat()


class Fake:
    def __init__(self, name, rows=None, boom=False):
        self.name, self.rows, self.boom = name, rows or [], boom

    def sources(self):
        if self.boom:
            raise RuntimeError("cache unreadable")
        return self.rows


class TestStatus(unittest.TestCase):
    def test_rules(self):
        self.assertEqual(status({"last_ok": ago(0.1), "fresh_h": 1}, NOW), "ok")
        self.assertEqual(status({"last_ok": ago(3), "fresh_h": 1}, NOW), "late")
        self.assertEqual(status({"last_ok": ago(0.1), "note": "backup in use"}, NOW), "partial")
        self.assertEqual(status({"last_ok": ago(0.1), "error": "HTTP 429"}, NOW), "failing")   # older copy still shown
        self.assertEqual(status({"last_ok": None, "error": "HTTP 429"}, NOW), "down")
        self.assertEqual(status({"last_ok": None}, NOW), "waiting")
        # a weekly report fetched just now is late when the report itself is old, and on time otherwise
        self.assertEqual(status({"last_ok": ago(1), "data_asof": "2026-10-20", "fresh_h": 11 * 24}, NOW), "late")
        self.assertEqual(status({"last_ok": ago(1), "data_asof": "2026-11-03", "fresh_h": 11 * 24}, NOW), "ok")

    def test_weekly_report_date(self):
        # the CFTC report is a bare date; 8 days old is normal for a weekly report
        self.assertEqual(status({"last_ok": "2026-10-27", "fresh_h": 11 * 24}, NOW), "ok")
        self.assertEqual(status({"last_ok": "2026-10-20", "fresh_h": 11 * 24}, NOW), "late")


class TestCollect(unittest.TestCase):
    def test_worst_and_broken_check(self):
        out = collect([Fake("a", [{"name": "Quotes", "last_ok": ago(0.1)}]), Fake("b", boom=True), object()], now=NOW)
        self.assertEqual([r["name"] for r in out["sources"]], ["Quotes", "b"])     # components without sources() skipped
        self.assertEqual(out["sources"][0]["age_h"], 0.1)
        self.assertIn("cache unreadable", out["sources"][1]["error"])
        self.assertEqual(out["worst"], "down")

    def test_hosted_file(self):
        with tempfile.TemporaryDirectory() as d:
            got = HealthComponent([Fake("a", [{"name": "Quotes", "last_ok": datetime.now(timezone.utc).isoformat()}])]).build_static(Path(d), Path(d))
            self.assertEqual(got, {"sources": "ok"})
            self.assertEqual(json.loads((Path(d) / "sources.json").read_text())["sources"][0]["status"], "ok")

    def test_every_component_reports(self):
        from gexpro.components import default_components
        comps = default_components([])
        self.assertIn("/api/sources", comps[-1].routes())
        for c in comps[:-1]:
            self.assertTrue(callable(getattr(c, "sources", None)), f"{c.name} has no sources()")


class Peek:
    def __init__(self, out):
        self.out = out

    def peek(self):
        return self.out

    def get(self):
        raise AssertionError("the health check must not fetch")


class TestFeedRows(unittest.TestCase):
    def rows(self, **kw):
        from feeds.component import FeedsComponent
        parts = dict(calendar=Peek(None), posts=Peek(None), quotes=Peek(None), screener=Peek(None), positioning=Peek(None))
        parts.update({k: Peek(v) for k, v in kw.items()})
        return {r["name"]: r for r in FeedsComponent(**parts).sources()}

    def test_never_fetches_and_waits_before_first_load(self):
        r = self.rows()
        self.assertEqual(status(r["Economic calendar"], NOW), "waiting")
        self.assertEqual(status(r["Big trader positioning"], NOW), "waiting")

    def test_quotes_that_never_arrived_are_down(self):
        r = self.rows(quotes={"fetched": ago(0), "ok_at": None, "quotes": []})
        self.assertEqual(status(r["Ticker quotes"], NOW), "down")

    def test_oldest_positioning_report_counts(self):
        r = self.rows(positioning={"markets": {"ES": {"asof": "2026-10-27"}, "NQ": {"asof": "2026-10-13"}}, "fetched_at": ago(1)})
        self.assertEqual(status(r["Big trader positioning"], NOW), "late")

    def test_positioning_worked_is_the_fetch_time_not_the_report_date(self):
        r = self.rows(positioning={"markets": {"ES": {"asof": "2026-11-03"}, "NQ": {"asof": "2026-11-03"}}, "fetched_at": ago(2)})
        row = r["Big trader positioning"]
        self.assertEqual((row["last_ok"], row["data_asof"], status(row, NOW)), (ago(2), "2026-11-03", "ok"))
        self.assertTrue(row["detail"].endswith("latest positions Nov 3"))
        old = self.rows(positioning={"markets": {"ES": {"asof": "2026-11-03"}, "NQ": {"asof": "2026-11-03"}}})
        self.assertEqual(status(old["Big trader positioning"], NOW), "waiting")       # a copy saved before fetch times

    def test_bundled_weights_are_a_backup_not_late(self):
        scr = {"fetched": ago(0), "stocks": [{"stale": False}], "weights_asof": "2026-10-25", "weights_source": "slickcharts.com (bundled fallback)"}
        self.assertEqual(status(self.rows(screener=scr)["Index weights"], NOW), "partial")


class TestGexRow(unittest.TestCase):
    def test_failing_chain_stays_red_after_stale(self):
        import time
        from types import SimpleNamespace
        from gexsys.component import GexComponent
        w = SimpleNamespace(cfg=SimpleNamespace(market="NQ", source="NDX"), label="OCC", last_success=time.time() - 3600,
                            failures=4, last_error="URLError: timed out", health=lambda: {"status": "stale", "calc_status": "OK"}, published=None)
        g = GexComponent([])
        g.workers = {"NQ-OCC": w}
        row = g.sources()[0]
        self.assertEqual(row["error"], "URLError: timed out")
        self.assertEqual(status(row, datetime.now(timezone.utc)), "failing")


    def test_calculations_that_give_nothing_turn_the_row_red(self):
        """24 Dec 2026: with every new calculation unusable the row stayed green for two hours; only the levels' age told."""
        import tempfile
        from dataclasses import replace
        from types import SimpleNamespace
        from unittest import mock
        from gexsys import config, service
        from gexsys.component import GexComponent
        now = datetime.now(timezone.utc)
        res = lambda status: {"summary": {"status": status, "asof": now.isoformat(), "warnings": ["no quotes"]}, "mapped": None, "pine": None}
        with tempfile.TemporaryDirectory() as tmp:
            cfg = config.load("configs/free_nq.json")
            w = service.MarketWorker(replace(cfg, storage=dict(cfg.storage, root=tmp)), provider=SimpleNamespace(label="TRADIER"))
            g = GexComponent([])
            g.workers = {w.key: w}
            def step(status):
                with mock.patch.object(service, "run_once", lambda *a, **k: res(status)), mock.patch.object(w, "_add_session"), mock.patch.object(w, "_maybe_publish"):
                    w.step()
                return next(r for r in g.sources() if r["name"] == "NQ options chain")["error"]
            self.assertIsNone(step("OK"))
            with self.assertLogs("gexsys", "WARNING") as said:
                for _ in range(3):
                    self.assertIn("latest data unusable (no quotes)", step("UNAVAILABLE"))
            self.assertEqual(len(said.output), 1)                                      # one line, not one a minute
            with mock.patch.object(service, "holds_latest", lambda *a: True):          # shut, and the close's own numbers shown
                self.assertIsNone(step("UNAVAILABLE"))
            self.assertIsNone(step("OK"))


    def test_right_after_a_start_the_last_saved_levels_count_by_their_age(self):
        """26 Dec 2026: the row stood amber for the first minute of every start, with levels that were minutes old."""
        from types import SimpleNamespace
        from gexsys.component import GexComponent
        g = GexComponent([])
        now = datetime.now(timezone.utc)
        for hours, want in ((0.2, "ok"), (9, "late"), (None, "waiting")):
            saved = None if hours is None else {"asof": (now - timedelta(hours=hours)).isoformat()}
            g.workers = {"NQ-TRADIER": SimpleNamespace(cfg=SimpleNamespace(market="NQ", source="NDX"), key="NQ-TRADIER", label="TRADIER", last_success=None, failures=0,
                                                       last_error=None, health=lambda: {}, published=None, result=None, store=SimpleNamespace(latest=lambda k, usable: saved))}
            row = next(r for r in g.sources() if r["name"] == "NQ options chain")
            self.assertEqual((status(row, now), row["note"]), (want, None if saved else "first refresh in progress"))
            self.assertEqual("the first calculation since the start is running" in (row["detail"] or ""), bool(saved))

    def test_the_saved_levels_are_looked_for_once_until_a_file_comes(self):
        """29 Dec 2026: until the first levels after a start each look at Data health went through four histories anew, half a second
        each beside the calculations. A new file, a new day and a day that goes are all seen at the next look."""
        import json
        import shutil
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest import mock
        from gexsys import component
        from gexsys.storage import SnapshotStore
        with tempfile.TemporaryDirectory() as tmp:
            store, looks = SnapshotStore(tmp), []
            real = component.json.loads
            w = SimpleNamespace(key="NQ-TEST", store=store)

            def save(day, at, status="OK"):
                asof = f"2026-11-{day:02d}T{at}:00+00:00"
                d = Path(tmp) / "NQ-TEST" / f"202611{day:02d}"
                d.mkdir(parents=True, exist_ok=True)
                (d / f"{at.replace(':', '')}00_000000.json").write_text(json.dumps({"asof": asof, "status": status}), encoding="utf-8")
                return asof

            def see(want, n):
                looks.clear()
                with mock.patch.object(json, "loads", lambda *a, **k: looks.append(a) or real(*a, **k)):
                    for _ in range(3):
                        self.assertEqual(component._last_saved(w), want)
                self.assertEqual(len(looks), n)
                self.assertEqual((store.latest("NQ-TEST", usable=True) or {}).get("asof"), want)     # as the store itself finds it
            see(None, 0)
            first = save(3, "14:00")
            see(first, 1)
            see(save(3, "14:05"), 1)
            newest = save(4, "10:00")
            see(newest, 1)
            save(4, "10:05", "UNAVAILABLE")                         # looked at, and passed over
            see(newest, 2)
            save(5, "10:00", "UNAVAILABLE")                         # nothing usable that day: the day before counts
            see(newest, 12)
            shutil.rmtree(Path(tmp) / "NQ-TEST" / "20261105")
            shutil.rmtree(Path(tmp) / "NQ-TEST" / "20261104")
            see("2026-11-03T14:05:00+00:00", 1)
            newer, text = save(3, "14:10"), Path.read_text                 # the newest file held by another program for a moment
            with mock.patch.object(Path, "read_text", lambda f, *a, **k: text(f, *a, **k) if not f.name.startswith("1410") else (_ for _ in ()).throw(PermissionError())):
                self.assertEqual(component._last_saved(w), "2026-11-03T14:05:00+00:00")
            see(newer, 1)


class TestBasisRow(unittest.TestCase):
    def test_carry_fallback_shows_as_partial(self):
        # Yahoo's minute bars failing used to switch the website to the carry model (~20 NQ points off) silently
        import time
        from types import SimpleNamespace
        from gexsys.component import GexComponent
        g = GexComponent([])
        for mode, want in (("measured NQ=F / ^NDX basis (15-minute median to 11-17 16:00 ET)", "ok"),
                           ("carry-model fair value for NQZ6 (r 4.00%, dividend 0.70%) - measured basis unavailable", "partial"),
                           ("kept from an earlier calculation, no usable minute bars now: measured NQH27.CME / ^NDX basis (15-minute median to Dec 24, 1:00 PM ET)", "partial")):
            w = SimpleNamespace(cfg=SimpleNamespace(market="NQ", source="NDX"), label="OCC", last_success=time.time(), failures=0,
                                last_error=None, health=lambda: {"status": "ok", "calc_status": "OK"}, published=None,
                                result={"mapped": {"mapping": {"futures_ref_mode": mode}}})
            g.workers = {"NQ-OCC": w}
            row = next(r for r in g.sources() if r["name"] == "NQ futures basis")
            self.assertEqual(status(row, datetime.now(timezone.utc)), want)
            self.assertEqual(row["detail"], mode)


class TestPasteRow(unittest.TestCase):
    def test_old_paste_is_late_while_the_futures_trade(self):
        import time
        from types import SimpleNamespace
        from unittest import mock
        from gexsys.component import GexComponent
        old = (datetime.now(timezone.utc) - timedelta(hours=44)).isoformat()      # 2026-11-08: Friday's paste on Sunday night
        w = SimpleNamespace(cfg=SimpleNamespace(market="NQ", source="NDX"), label="OCC", last_success=time.time(), failures=0,
                            last_error=None, health=lambda: {"status": "ok", "calc_status": "OK"},
                            published={"slot_et": "2026-11-06 23:00", "published_at": old})
        g = GexComponent([])
        g.workers = {"NQ-OCC": w}
        for state, want in (("ETH", "late"), ("CLOSED", "ok")):
            with mock.patch("gexsys.marketcal.session_state", return_value=state):
                row = next(r for r in g.sources() if r["name"] == "NQ TradingView paste")
            self.assertEqual(status(row, datetime.now(timezone.utc)), want, state)


    def test_the_paste_on_hold_while_the_levels_are_an_estimate_is_not_working(self):
        """20 Nov 2026: the site still offered Thursday's 16:30 paste while estimates were not pasted, and the row said
        "Working"."""
        import time
        from types import SimpleNamespace
        from unittest import mock
        from gexsys.component import GexComponent
        w = SimpleNamespace(cfg=SimpleNamespace(market="NQ", source="NDX"), label="OCC", last_success=time.time(), failures=0,
                            last_error=None, health=lambda: {"status": "ok", "calc_status": "OK"},
                            result={"summary": {"backup": "OCC open interest + VIX-family vols: an estimate"}},
                            published={"slot_et": "2026-11-19 16:30", "payload": "GEX1;fv=6;prov=OCC;mkt=NQ",
                                       "published_at": (datetime.now(timezone.utc) - timedelta(hours=29)).isoformat()})
        g = GexComponent([])
        g.workers = {"NQ-OCC": w}
        for state in ("CLOSED",):                         # outside trading an old paste is not late
            with mock.patch("gexsys.marketcal.session_state", return_value=state):
                rows = {r["name"]: r for r in g.sources()}
            paste = rows["NQ TradingView paste"]
            self.assertEqual(status(paste, datetime.now(timezone.utc)), "ok", state)
        self.assertIsNone(paste["note"])
        self.assertEqual(paste["detail"], "the paste on the site is the Nov 19, 4:30 PM ET one; from the OCC estimate (the paste marks it)")
        with mock.patch("gexsys.marketcal.session_state", return_value="ETH"):   # trading: 29 h old is late, estimate or not
            paste = {r["name"]: r for r in g.sources()}["NQ TradingView paste"]
        self.assertEqual(status(paste, datetime.now(timezone.utc)), "late")
        self.assertIn("Heatmap", rows["NQ options chain"]["pages"])                   # every snapshot is saved, so drawn there
        self.assertIn("Heatmap", rows["NQ options chain"]["pages"])


if __name__ == "__main__":
    unittest.main()
