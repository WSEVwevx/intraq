"""The local heatmap (notes/prompts/done/heatmap-local.md, private): every snapshot folder of the market on this PC, plus the hosted
build's columns for the times this PC was off; the hosted build itself is unchanged. Synthetic data, no network."""
import json
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from gexsys import heatmap as H
from gexpro.site import page_js

UTC = timezone.utc
T0 = datetime(2026, 11, 27, 15, 0, tzinfo=UTC)


def snap(root, folder, t, base=26000.0):
    d = root / folder / t.strftime("%Y%m%d")
    d.mkdir(parents=True, exist_ok=True)
    s = {"asof": t.isoformat(), "status": "OK", "heat": {"base": base, "w": 25.0, "v": [1.0, -2.0]},
         "zero_gamma": {"price": 26100.0}, "call_wall": {"price": 26500.0}, "put_wall": {"price": 25500.0}}
    (d / f"{t:%H%M%S}_000000.json").write_text(json.dumps(s), encoding="utf-8")


def worker(root, key="NQ-OCCLSE"):
    return SimpleNamespace(cfg=SimpleNamespace(market="NQ"), result={}, store=SimpleNamespace(root=root), key=key)


def hosted_file(cols, market="NQ"):
    return json.dumps({"market": market, "tf": "5m", "columns": cols}).encode()


def hcol(t, base=25000.0):
    return {"t": int(t.timestamp()), "base": base, "w": 25.0, "v": [3.0], "zg": 1.0, "cw": 2.0, "pw": 0.5}


CANDLES = [[int((T0 - timedelta(days=2)).timestamp()), 1, 1, 1, 1], [int((T0 + timedelta(hours=5)).timestamp()), 1, 1, 1, 1]]


class Merge(unittest.TestCase):
    def test_every_source_folder_and_the_one_in_use_wins_a_tie(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap(root, "NQ-CBOE", T0 - timedelta(days=1))
            snap(root, "NQ-OCC", T0, base=1.0)                         # same minute as the smile one: dropped
            snap(root, "NQ-OCCLSE", T0 + timedelta(seconds=30), base=2.0)
            snap(root, "ES-OCC", T0)                                   # another market: never
            cols = H.market_columns(root, "NQ", "NQ-OCCLSE", T0 - timedelta(days=3))
        self.assertEqual([(c["src"], c["base"]) for c in cols],
                         [("this PC: full delayed chain", 26000.0), ("this PC: OCC + previous session's smile", 2.0)])

    def test_hosted_columns_only_where_this_pc_saved_nothing(self):
        # T0 is 10:00 AM ET, in the cash session: this PC saves every 5 minutes, so 10 minutes without one means it was off
        local = [{"t": int(T0.timestamp()), "base": 1.0, "w": 1.0, "v": [1.0], "src": "this PC: OCC estimate"}]
        hosted = [hcol(T0 + timedelta(minutes=5)),                     # within 10 min of a local one: not added
                  hcol(T0 + timedelta(minutes=20)),                    # the PC saved nothing: added
                  hcol(T0 - timedelta(days=9))]                        # before the chart starts: not added
        cols = H.fill_from_hosted(local, hosted, T0 - timedelta(days=1))
        self.assertEqual([(c["t"] - int(T0.timestamp()), c["src"]) for c in cols],
                         [(0, "this PC: OCC estimate"), (1200, "hosted build")])

    def test_no_hosted_column_between_two_overnight_passes(self):
        # 14 Dec 2026: Tradier passes at 2:00 and 2:30 AM ET, the hosted OCC estimate at 2:11 (its zero gamma
        # far lower) drew between them and the chart jumped and back
        t0 = datetime(2026, 12, 14, 7, 0, tzinfo=UTC)
        local = [{"t": int((t0 + timedelta(minutes=m)).timestamp()), "base": 1.0, "w": 1.0, "v": [1.0], "src": "this PC: Tradier full chain"}
                 for m in (0, 30)]
        cols = H.fill_from_hosted(local, [hcol(t0 + timedelta(minutes=11))], t0 - timedelta(days=1))
        self.assertEqual([c["src"] for c in cols], ["this PC: Tradier full chain"] * 2)
        # overnight the PC saves every 30 minutes: an hour after its last pass it is still running, 95 minutes is a gap
        more = [hcol(t0 + timedelta(minutes=m)) for m in (90, 125)]
        cols = H.fill_from_hosted(local, more, t0 - timedelta(days=1))
        self.assertEqual([(c["t"] - int(t0.timestamp())) // 60 for c in cols if c["src"] == "hosted build"], [125])

    def test_the_hosted_file_must_be_the_same_market(self):
        with self.assertRaisesRegex(ValueError, "not NQ"):
            H.hosted_columns("NQ", "5m", get=lambda url: hosted_file([], market="ES"))
        urls = []
        H.hosted_columns("ES", "15m", get=lambda url: urls.append(url) or hosted_file([], market="ES"))
        self.assertEqual(urls, ["https://wsevwevx.github.io/intraq/data/heatmap-ES-15m.json"])

    def test_a_hosted_column_the_heatmap_cannot_calculate_with_is_left_out(self):
        good, bare = dict(hcol(T0 + timedelta(hours=2)), f=1.01, o=0.0), dict(hcol(T0 + timedelta(hours=3)), zg=None)
        odd = [dict(good, **{k: v}) for k, v in (("t", "x"), ("t", None), ("t", float("inf")), ("t", 10 ** 18), ("t", 1.5), ("t", -5), ("base", "x"), ("base", None), ("v", 5),
                                                 ("w", [1]), ("zg", "x"), ("zg", 10 ** 400), ("zg", float("nan")), ("f", "x"), ("f", None), ("o", "x"))]
        cols = H.hosted_columns("NQ", "5m", get=lambda url: hosted_file([*odd, good, bare]))
        self.assertEqual(cols, [good, bare])
        with tempfile.TemporaryDirectory() as tmp:
            snap(Path(tmp), "NQ-OCCLSE", T0)
            self.assertEqual(H.build(worker(Path(tmp)), "5m", candles=CANDLES, hosted=cols)["counts"]["hosted"], 2)


class Build(unittest.TestCase):
    def test_the_local_payload_counts_and_names_its_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap(root, "NQ-OCCLSE", T0)
            out = H.build(worker(root), "5m", candles=CANDLES, hosted=[hcol(T0 + timedelta(hours=2))])
        self.assertEqual(out["counts"], {"local": 1, "hosted": 1, "hosted_error": None})
        self.assertIn("and the hosted build's for the times this PC was off", out["source"])

    def test_a_hosted_failure_is_named_and_the_local_columns_stay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap(root, "NQ-OCCLSE", T0)
            cache = H.HeatmapCache(get_hosted=lambda url: (_ for _ in ()).throw(OSError("offline")))
            cols, err = cache.hosted("NQ", "5m")
            out = H.build(worker(root), "5m", candles=CANDLES, hosted=cols, hosted_error=err)
        self.assertEqual((cols, out["counts"]["local"], out["counts"]["hosted"]), ([], 1, 0))
        self.assertIn("hosted copy unavailable: OSError: offline", out["source"])

    def test_a_failed_refresh_keeps_the_last_good_hosted_copy(self):
        calls = []

        def get(url):
            calls.append(url)
            if len(calls) > 1:
                raise OSError("offline")
            return hosted_file([hcol(T0)])
        cache = H.HeatmapCache(get_hosted=get)
        self.assertEqual(len(cache.hosted("NQ", "5m")[0]), 1)
        cache._hosted[("NQ", "5m")] = (0.0,) + cache._hosted[("NQ", "5m")][1:]      # expired
        ok_at = cache.hosted_status["NQ"]["ok"]
        cols, err = cache.hosted("NQ", "5m")
        self.assertEqual((len(cols), err), (1, "OSError: offline"))
        self.assertEqual(cache.hosted_status["NQ"], {"ok": ok_at, "error": "OSError: offline"})     # Data health: red
        src = (Path(__file__).resolve().parents[1] / "gexsys/component.py").read_text(encoding="utf-8")
        self.assertIn('"name": f"{m} heatmap history (hosted copy)"', src)
        self.assertIn('if not os.environ.get("GITHUB_ACTIONS"):', src)

    def test_two_asks_at_once_build_it_once(self):
        built, go = [], threading.Event()

        def build(w, tf, **k):
            built.append(tf)
            go.wait(5)
            return {"candles": []}
        cache, w = H.HeatmapCache(get_hosted=lambda url: b"{}"), SimpleNamespace(key="NQ-TRADIER", cfg=SimpleNamespace(market="NQ"))
        with mock.patch.object(H, "build", build), ThreadPoolExecutor(3) as pool:
            asks = [pool.submit(cache.get, w, "5m") for _ in range(3)]
            while not built:
                time.sleep(0.01)
            go.set()
            self.assertEqual([a.result(5) for a in asks], [{"candles": []}] * 3)
        self.assertEqual(built, ["5m"])

    def test_this_pcs_feed_fills_every_timeframe_and_says_so(self):
        t0 = int(datetime(2026, 12, 29, 4, 30, tzinfo=UTC).timestamp())                              # 11:30 PM ET, a Monday
        ones = [[t0 + 60 * i, 100, 101 + (i == 33), 99 - (i == 33), 100, 5] for i in range(80)]      # the night's high and low in one of the minutes left out
        yahoo = [b for i, b in enumerate(ones) if not 29 <= i < 39]
        def fetch(market, tf):
            step, out = 60 * int(tf[:-1]), {}
            for t, o, h, low, c, v in yahoo:
                b = out.setdefault(t - t % step, [o, h, low, c, 0])
                b[1:] = [max(b[1], h), min(b[2], low), c, b[4] + v]
            return [[t, *b] for t, b in out.items()]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(H, "fetch_candles", fetch):
            snap(Path(tmp), "NQ-TRADIER", T0)
            cache, w = H.HeatmapCache(get_hosted=lambda url: b"{}"), worker(Path(tmp), "NQ-TRADIER")
            before = {tf: cache.get(w, tf) for tf in H.RANGE}                                        # the hosted build and a day replay have no feed
            cache._data.clear()
            cache.feed = lambda market, since: [[*b[:5], True] for b in ones if market == "NQ" and b[0] >= since]
            after = {tf: cache.get(w, tf) for tf in H.RANGE}
        top = lambda got: (max(c[2] for c in got["candles"]), min(c[3] for c in got["candles"]))
        self.assertEqual({(top(before[tf]), len(before[tf]["own"]), "live feed" in before[tf]["source"]) for tf in H.RANGE}, {((101, 99), 0, False)})
        self.assertEqual({(top(after[tf]), len(after[tf]["own"]), "10 minutes it left out from this PC's live feed" in after[tf]["source"]) for tf in H.RANGE},
                         {((102, 98), 10, True)})
        self.assertEqual([len(after[tf]["candles"]) for tf in H.RANGE], [80, 16, 6])

    def test_an_empty_answer_never_takes_the_place_of_the_candles(self):
        """30 Dec 2026: Yahoo answered without a single futures candle, and the charts were empty for hours, Data health said ok."""
        now = datetime(2026, 12, 30, 18, 0, 30, tzinfo=UTC).timestamp()                                          # 1 PM ET
        t0, n = int(now) - 30 - 4 * 3600, 240
        ones = [[t0 + 60 * i, 100, 101, 99, 100, 5] for i in range(n)]
        old = [[t0 - 7200 + 300 * i, 100, 101, 99, 100, 5] for i in range(48)]                                   # the 5-minute ones kept on disk, two hours of them the feed's too
        answers = {"1m": ones[:n - 11], "5m": old}
        clock = SimpleNamespace(time=lambda: now, sleep=time.sleep)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(H, "fetch_candles", lambda market, tf: answers[tf]), mock.patch.object(H, "time", clock):
            state = Path(tmp)
            (state / "snapshots").mkdir()
            (state / "quant").mkdir()
            H.kept_bars(state, "NQ").write_text(json.dumps(old), encoding="utf-8")
            snap(state / "snapshots", "NQ-TRADIER", T0)
            w = worker(state / "snapshots", "NQ-TRADIER")
            feed = lambda market, since: [[*b[:5], True] for b in ones if b[0] >= since]
            running, started = H.HeatmapCache(get_hosted=lambda url: b"{}"), H.HeatmapCache(get_hosted=lambda url: b"{}")
            running.feed = started.feed = feed
            self.assertEqual([running.get(w, "1m")[k] for k in ("feed_from", "candles")], [None, ones[:n - 11]])
            answers.update({"1m": [], "5m": []})
            running._data.clear()
            after = running.get(w, "1m")
            self.assertEqual((after["feed_from"], after["candles"]), (None, ones[:n - 11]))                      # the last good ones: they are 11 minutes old, as ever
            fresh = {tf: started.get(w, tf) for tf in H.RANGE}
        self.assertIn("Yahoo sent no candles; the charts go on with this PC's live feed", running.status["NQ"]["error"])
        self.assertEqual((fresh["1m"]["feed_from"], len(fresh["1m"]["candles"])), (t0, n))
        self.assertEqual([c[0] for c in fresh["5m"]["candles"]], [t0 - 7200 + 300 * i for i in range(24 + n // 5)])
        self.assertEqual(len(fresh["15m"]["candles"]), n // 15)
        self.assertIn("ET on it sent none: this PC's live feed", fresh["5m"]["source"])

    def test_right_after_a_start_an_empty_chart_is_made_again_soon(self):
        t0 = int(time.time()) // 60 * 60 - 1200
        ones, heard = [[t0 + 60 * i, 100, 101, 99, 100, True] for i in range(15)], []                            # the feed has not read its files yet
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(H, "fetch_candles", lambda market, tf: []):
            cache, w = H.HeatmapCache(get_hosted=lambda url: b"{}"), worker(Path(tmp), "NQ-TRADIER")
            cache.feed = lambda market, since: [b for b in heard if b[0] >= since]
            self.assertEqual(cache.get(w, "1m")["candles"], [])
            heard += ones
            age = lambda: time.time() - cache._data[w.key, "1m"][0]
            self.assertGreaterEqual(age(), cache.ttl_s - H.LATE_S - .01)                                         # it counts as nearly old
            cache._data.clear()
            self.assertEqual(len(cache.get(w, "1m")["candles"]), 15)
            self.assertLess(age(), 30)                                                                           # a full one lasts its minute
            heard.clear()
            cache._data.clear()
            cache._born -= H.FEED_START_S
            cache.get(w, "1m")
            self.assertLess(age(), 30)                                                                           # later on nobody is asked every five seconds

    def test_a_chart_begun_before_a_sleep_is_not_a_new_one(self):
        """1 Jan 2027: a browser test found candles of ten minutes ago on GitHub. The made-up day's clock had jumped while they were fetched, and they
        passed for new ones; after a sleep of this PC they would have stood for a minute as well."""
        t0, clock = int(datetime(2026, 12, 29, 15, 0, tzinfo=UTC).timestamp()), [0.0]
        def fetch(market, tf):
            bars = [[t0 + 60 * i, 100, 101, 99, 100, 5] for i in range(int(clock[0] - t0) // 60)]
            clock[0] += jumps.pop(0) if jumps else 2                                                            # what passes while they are on their way
            return bars
        for jump, asked_again in ((600, 30), (2, 20)):
            clock[0], jumps = t0 + 1200.0, [jump]
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(H, "fetch_candles", fetch), mock.patch.object(H.time, "time", lambda: clock[0]):
                cache, w = H.HeatmapCache(get_hosted=lambda url: b"{}"), worker(Path(tmp), "NQ-TRADIER")
                self.assertEqual(len(cache.get(w, "1m")["candles"]), 20)
                self.assertEqual(len(cache.get(w, "1m")["candles"]), asked_again, jump)                          # of before the jump: made again; two seconds old: kept

    def test_a_slow_minute_answer_holds_up_no_bigger_candles(self):
        t0, go = int(datetime(2026, 12, 29, 1, 0, tzinfo=UTC).timestamp()), threading.Event()
        def fetch(market, tf):
            if tf == "1m" and asked.append(tf) is None and len(asked) > 1:
                go.wait(10)
            return [[t0 + 60 * int(tf[:-1]) * i, 100, 101, 99, 100, 5] for i in range(8)]
        asked = []
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(H, "fetch_candles", fetch):
            cache, w = H.HeatmapCache(get_hosted=lambda url: b"{}"), worker(Path(tmp), "NQ-TRADIER")
            cache.feed = lambda market, since: []
            cache.get(w, "5m")                                                                       # the first one waits for it: there is none yet
            self.assertEqual(asked, ["1m"])
            for k in list(cache._data):
                cache._data[k] = (time.time() - 100, cache._data[k][1])                              # both are old now, and the source hangs
            with ThreadPoolExecutor(1) as pool:
                got = pool.submit(cache.get, w, "5m")
                try:
                    self.assertEqual(len(got.result(5)["candles"]), 8)
                finally:
                    go.set()
            for t in threading.enumerate():
                if t.name.startswith("candles-"):
                    t.join(5)
        self.assertEqual(asked, ["1m", "1m"])                                                        # it was asked for all the same, for the next time

    def test_a_source_that_fails_is_not_asked_again_by_everybody_who_waited(self):
        asked, w = [], SimpleNamespace(key="NQ-TRADIER", cfg=SimpleNamespace(market="NQ"))

        def build(*a, **k):
            asked.append(1)
            raise OSError("no answer")
        cache = H.HeatmapCache(get_hosted=lambda url: b"{}")
        cache._data[("NQ-TRADIER", "1m")] = (time.time() - 100, {"candles": [1]})                    # an older answer, 40 s too old
        with mock.patch.object(H, "build", build):
            self.assertEqual([cache.get(w, "1m") for _ in range(4)], [{"candles": [1]}] * 4)
            self.assertEqual(len(asked), 1)                                                          # and again in half a minute
            at, x = cache._data[("NQ-TRADIER", "1m")]
            cache._data[("NQ-TRADIER", "1m")] = (at - H.AGAIN_S, x)
            cache.get(w, "1m")
        self.assertEqual(len(asked), 2)

    def test_the_newest_answer_without_a_wait(self):
        go, w = threading.Event(), SimpleNamespace(key="NQ-TRADIER", cfg=SimpleNamespace(market="NQ"))

        def build(*a, **k):
            go.wait(5)
            return {"candles": [2]}
        cache = H.HeatmapCache(get_hosted=lambda url: b"{}")
        with mock.patch.object(H, "build", build):
            self.assertIsNone(cache.last(w, "1m"))                                                   # it is being made
            self.assertIsNone(cache.last(w, "1m"))
            go.set()
            end = time.time() + 5
            while cache.last(w, "1m") is None and time.time() < end:
                time.sleep(0.01)
            self.assertEqual(cache.last(w, "1m"), {"candles": [2]})

    def test_the_hosted_build_is_unchanged(self):
        """build_static calls build() without `hosted`: its own folder only, no src, no counts (as before)."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap(root, "NQ-OCC", T0)
            snap(root, "NQ-CBOE", T0 - timedelta(hours=3))
            out = H.build(worker(root, key="NQ-OCC"), "5m", candles=CANDLES)
        self.assertEqual(len(out["columns"]), 1)
        self.assertNotIn("src", out["columns"][0])
        self.assertNotIn("counts", out)


class Page(unittest.TestCase):
    def test_the_tooltip_shows_the_source(self):
        js = page_js()
        self.assertIn("const from = col.src ? ` · ${esc(col.src)}` : \"\";", js)


if __name__ == "__main__":
    unittest.main()
