"""OccProvider's error paths, each with its named outcome (the v1 plan's D3: lines coverage found untested). No network:
every URL is answered here (tests/test_verify_smile.py's synthetic market)."""
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import verify_smile as V  # noqa: E402

from gexsys.providers.base import AuthError, ProviderError, ProviderUnavailable  # noqa: E402
from gexsys.providers.occ import OccProvider, parse_series  # noqa: E402
from tests.test_verify_smile import NOW, synthetic_raw  # noqa: E402

RAW = synthetic_raw()


def prov(opener=None, cache_dir=None, raw=RAW):
    p = OccProvider(cache_dir=cache_dir, opener=opener or V.VM.opener_for(raw), clock=lambda: NOW.timestamp())
    p.sleep = lambda s: None                   # the waits between tries
    return p


def failing(code=None, exc=None):
    def op(req, timeout=None):
        if code:
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(b""))
        raise exc
    return op


class Get(unittest.TestCase):
    def test_http_and_network_errors_are_named(self):
        url = "https://marketdata.theocc.com/series-search?symbolType=U&symbol=SPX"
        with self.assertRaisesRegex(AuthError, "HTTP 403: marketdata.theocc.com refused"):
            prov(failing(403))._get(url, "k")
        with self.assertRaisesRegex(ProviderUnavailable, "HTTP 500 from marketdata.theocc.com"):
            prov(failing(500))._get(url, "k")
        with self.assertRaisesRegex(ProviderUnavailable, "marketdata.theocc.com: .*down"):
            prov(failing(exc=urllib.error.URLError("down")))._get(url, "k")

    def test_a_fresh_cache_is_read_and_a_failed_cache_write_is_harmless(self):
        url = "https://marketdata.theocc.com/series-search?symbolType=U&symbol=SPX"
        with tempfile.TemporaryDirectory() as tmp:
            p = prov(cache_dir=tmp)
            first = p._get(url, "k")
            p.clock = lambda: os.path.getmtime(Path(tmp) / "k.txt") + 10          # ten seconds later
            p.opener = failing(500)
            self.assertEqual(p._get(url, "k"), first)                          # within the hour: from disk
            p.clock = lambda: os.path.getmtime(Path(tmp) / "k.txt") + 3601     # an hour later: asked again
            p._settled_at = lambda: os.path.getmtime(Path(tmp) / "k.txt") - 1  # the same settled day: its file stands in
            self.assertEqual(p._get(url, "k"), first)
            self.assertRegex(p.kept["k"], r"^HTTP 500 from marketdata.theocc.com: its file of .* ET is used$")
            p.opener = V.VM.opener_for(RAW)
            p._get(url, "k")
            self.assertEqual(p.kept, {})                                       # answered again: nothing stands in
            p.opener = failing(500)
            p.clock = lambda: os.path.getmtime(Path(tmp) / "k.txt") + 3601
            p._settled_at = lambda: os.path.getmtime(Path(tmp) / "k.txt") + 1  # a day has settled since: never yesterday's
            with self.assertRaises(ProviderUnavailable):
                p._get(url, "k")

    def test_a_server_error_or_a_cut_answer_is_tried_again_a_refusal_is_not(self):
        import http.client
        url, good = "https://marketdata.theocc.com/series-search?symbolType=U&symbol=SPX", V.VM.opener_for(RAW)
        for first, waits in ((urllib.error.HTTPError(url, 520, "", {}, None), [1.0]), (http.client.IncompleteRead(b"x"), [1.0])):
            n, slept = [0], []

            def op(req, timeout=None):
                n[0] += 1
                if n[0] == 1:
                    raise first
                return good(req, timeout=timeout)
            p = prov(op)
            p.sleep = slept.append
            self.assertTrue(p._get(url, "k").startswith("Series Search Results"))
            self.assertEqual((n[0], slept), (2, waits))
        with tempfile.TemporaryDirectory() as tmp, mock.patch("os.replace", side_effect=OSError("disk full")):
            self.assertTrue(prov(cache_dir=tmp)._get(url, "k2").startswith("Series Search Results for SPX"))


    def test_a_file_that_took_a_minute_is_not_asked_for_again(self):
        from types import SimpleNamespace
        from gexsys.providers import occ
        url = "https://marketdata.theocc.com/series-search?symbolType=U&symbol=SPX"
        for takes, tries in (((.1, .1, .1), 3), ((20, 20, 20), 3), ((120, 1, 1), 1), ((3 * 3600, .1, .1), 3)):      # the last: the PC slept
            now, n = [5000.0], [0]

            def op(req, timeout=None):
                now[0] += takes[n[0]]
                n[0] += 1
                raise TimeoutError("the answer was not complete")
            p = prov(op)
            with self.subTest(takes), mock.patch.object(occ, "time", SimpleNamespace(monotonic=lambda: now[0])):
                with self.assertRaisesRegex(ProviderUnavailable, "was not complete"):
                    p._get(url, "k")
                self.assertEqual(n[0], tries)


class Price(unittest.TestCase):
    def meta_opener(self, meta):
        base = V.VM.opener_for(RAW)

        def op(req, timeout=None):
            if "range=1d" in req.full_url:
                return V.VM._Resp(json.dumps({"chart": {"result": [{"meta": meta}]}}).encode())
            return base(req, timeout)
        return op

    def test_a_missing_or_bad_price_is_refused(self):
        for meta in ({}, {"regularMarketPrice": "x", "chartPreviousClose": 1}, {"regularMarketPrice": float("nan"),
                     "chartPreviousClose": 7000}, {"regularMarketPrice": 0, "chartPreviousClose": 7000},
                     {"regularMarketPrice": 7, "chartPreviousClose": 7000}, {"regularMarketPrice": 7000, "chartPreviousClose": 1e300},
                     {"regularMarketPrice": 7000, "chartPreviousClose": 7000, "regularMarketTime": 1e300},
                     {"regularMarketPrice": 10 ** 400, "chartPreviousClose": 7000}, [1]):
            with self.subTest(meta=str(meta)[:60]), self.assertRaisesRegex(ProviderUnavailable, r"no Yahoo price for \^GSPC"):
                prov(self.meta_opener(meta))._price("SPX")


    def test_a_price_cut_off_part_way_is_none(self):
        import http.client
        with self.assertRaisesRegex(ProviderUnavailable, r"no Yahoo price for \^GSPC"):
            prov(failing(exc=http.client.IncompleteRead(b"{")))._price("SPX")

    def test_a_days_move_passes(self):
        for price in (5600, 7000, 8700):
            self.assertEqual(prov(self.meta_opener({"regularMarketPrice": price, "chartPreviousClose": 7000}))._price("SPX")["price"], price)


class Snapshot(unittest.TestCase):
    def test_only_ndx_and_spx(self):
        with self.assertRaisesRegex(ProviderError, "covers NDX and SPX, not RUT"):
            prov().fetch_snapshot("RUT")

    def test_no_series_within_the_window_is_refused(self):
        raw = dict(RAW, occ_SPX=b"Series Search Results for SPX\n")
        with self.assertRaisesRegex(ProviderUnavailable, "OCC returned no usable SPX series within 45 days"):
            prov(raw=raw).fetch_snapshot("SPX", 45, True)

    def test_a_bad_date_line_is_skipped(self):
        rows = parse_series("SPXW\t\t2026\t02\t30\t7000\t000\tC P\t5\t6\t0\nSPXW\t\t2026\t12\t04\t7000\t500\tC P\t5\t6\t0\n")
        self.assertEqual(rows, [("SPXW", date(2026, 12, 4), 7000.5, 5.0, 6.0)])

    def test_a_row_no_series_can_have_is_left_out(self):
        line = "SPXW\t\t{}\t12\t04\t{}\t500\tC P\t{}\t{}\t0\n"
        odd = [("9" * 30, 7000, 5, 6), (2026, "7" * 400, 5, 6), (2026, 7000, "1e300", 6), (2026, 7000, 5, "inf"), (2026, 7000, 5, "9" * 400)]
        rows = parse_series("".join(line.format(*x) for x in odd) + line.format(2026, 7000, 5, 6))
        self.assertEqual(rows, [("SPXW", date(2026, 12, 4), 7000.5, 5.0, 6.0)])


if __name__ == "__main__":
    unittest.main()
