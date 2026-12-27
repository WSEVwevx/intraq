"""tools/replay_recount.py and the replay it stands on (owner, 13 Dec 2026: "make sure that tradier recount passes").

The replay used to answer every saved call with no headers, so the provider could not see when Tradier answered: a
chain answered after its own expiry (QQQ's 0DTE at 4:00:19 PM on 7 Dec) was priced in a replay while the live app had
left it out, and the recount of that pass differed by about 1.0B. It also passed over failed answers: on 7 Dec Tradier's
gateway answered 504 for QQQ's chain at 11:59:59 AM ET (the live app left QQQ out) and for SPX's 0DTE chain at 2:30:09 PM
(the live app made no ES levels), so the replay priced chains the live app never had and the recount crashed on the
error page. The recount's replay now serves them as the errors they were.
"""
import io
import json
import os
import urllib.error
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from gexsys import marketcal
from gexsys.providers import tradier, tradier_raw
from gexsys.providers.tradier_replay import Opener, key, load
from tests.test_tradier import CLEAN, NOW, Fake
from tests.test_verify_tradier import quotes, when
from tools import replay_recount

UTC = timezone.utc


def served(fake):
    """The fake server with 1,000 times its open interest, the calls' 1.5 times the puts': the app saves a strike's exposure to
    $0.1M, too coarse for a few contracts, and a call and a put at one strike share one volatility, so equal ones net nothing."""
    def opener(req, timeout=None):
        answer = json.loads(fake(req, timeout).read())
        for o in (answer.get("options") or {}).get("option") or []:
            o["open_interest"] = (o["open_interest"] or 0) * (1500 if o["option_type"] == "call" else 1000)
        return io.BytesIO(json.dumps(answer).encode())
    return opener


def record(root: Path) -> None:
    """One fake Tradier pass at 11:00 AM ET on 7 Dec 2026, saved as the app saves it."""
    store = tradier_raw.RawStore(root / "tradier_raw")
    real_save = store.save
    store.save = lambda *a, **k: real_save(*a, **{**k, "now": NOW})
    p = tradier.TradierProvider(token="test-token-not-real", opener=served(Fake()), clock=NOW.timestamp,
                                limiter=SimpleNamespace(wait=lambda: None), raw=store)
    p.fetch_snapshot("NDX", 45, True)


class ReplayHeaders(unittest.TestCase):
    def test_each_saved_response_comes_back_with_its_own_date(self):
        t = datetime(2026, 12, 7, 20, 59, 57, tzinfo=UTC)
        path, params = "/markets/options/chains", {"symbol": "QQQ", "expiration": "2026-12-07", "greeks": "true"}
        calls = {key(path, params): [(t + timedelta(seconds=22), b"{}", "Mon, 07 Dec 2026 21:00:19 GMT")]}
        req = SimpleNamespace(full_url="https://api.tradier.com/v1" + path + "?" + "&".join(f"{k}={v}" for k, v in params.items()))
        resp = Opener(calls, t, t + timedelta(minutes=1))(req)
        self.assertEqual(resp.headers.get("Date"), "Mon, 07 Dec 2026 21:00:19 GMT")
        self.assertEqual(resp.read(), b"{}")

    def test_a_record_without_a_date_still_answers(self):
        t = datetime(2026, 12, 7, 16, 0, tzinfo=UTC)
        calls = {key("/markets/quotes", {"symbols": "NDX"}): [(t, b"{}", None)]}
        req = SimpleNamespace(full_url="https://api.tradier.com/v1/markets/quotes?symbols=NDX")
        self.assertEqual(Opener(calls, t, t + timedelta(minutes=1))(req).headers, {})

    def test_load_keeps_the_date_the_server_sent(self):
        with mock.patch.dict(os.environ, CLEAN, clear=True), tempfile.TemporaryDirectory() as tmp:
            record(Path(tmp))
            calls, starts = load(Path(tmp) / "tradier_raw" / "NDX" / "20261207")
            self.assertTrue(starts)
            self.assertTrue(all(len(x) == 4 and x[3] == 200 for v in calls.values() for x in v))


class OnlyWhatThePassNeeds(unittest.TestCase):
    def test_of_the_answers_before_the_pass_only_the_newest_good_one_is_kept(self):
        """24 Dec 2026: the flow study held a whole morning of answers, 1 GB, to rebuild one pass."""
        t0, call = datetime(2026, 12, 7, 15, 45, tzinfo=UTC), ("/markets/options/chains", {"symbol": "NDX", "expiration": "2027-01-15"})
        answers = [(-40, b"a", 200), (-30, b"b", 200), (-20, b"down", 504), (1, b"c", 200), (2, b"d", 504)]
        with mock.patch.dict(os.environ, CLEAN, clear=True), tempfile.TemporaryDirectory() as tmp:
            store = tradier_raw.RawStore(Path(tmp))
            for m, body, status in answers:
                store.save("NDX", *call, status, {}, body, now=t0 + timedelta(minutes=m))
            folder = Path(tmp) / "NDX" / "20261207"
            every, some = load(folder)[0][key(*call)], load(folder, since=t0)[0][key(*call)]
        self.assertEqual([x[1] for x in every], [b"a", b"b", b"down", b"c", b"d"])
        self.assertEqual([x[1] for x in some], [b"b", b"c", b"d"])
        req = SimpleNamespace(full_url="https://api.tradier.com/v1" + call[0] + "?symbol=NDX&expiration=2027-01-15")
        for a, b in ((0, 5), (5, 9)):                 # one inside the pass, one only before it: the same answers either way
            span = (t0 + timedelta(minutes=a), t0 + timedelta(minutes=b))
            self.assertEqual(Opener({key(*call): some}, *span)(req).read(), Opener({key(*call): every}, *span)(req).read())
        self.assertEqual(Opener({key(*call): some}, t0, t0 + timedelta(seconds=30))(req).read(), b"b")


class FailedAnswers(unittest.TestCase):
    PATH, PARAMS = "/markets/options/chains", {"symbol": "QQQ", "expiration": "2026-12-14", "greeks": "true"}
    T = datetime(2026, 12, 7, 16, 59, 59, tzinfo=UTC)

    def opener(self, faithful):
        page = b"<!DOCTYPE html><html><title>Error</title></html>"
        calls = {key(self.PATH, self.PARAMS): [(self.T + timedelta(seconds=13), page, None, 504),
                                               (self.T + timedelta(seconds=15), b'{"options": null}', None, 200)]}
        return Opener(calls, self.T, self.T + timedelta(minutes=1), faithful=faithful)

    def req(self):
        return SimpleNamespace(full_url="https://api.tradier.com/v1" + self.PATH + "?"
                               + "&".join(f"{k}={v}" for k, v in self.PARAMS.items()))

    def test_the_recount_s_replay_serves_a_failed_answer_as_the_error_it_was_then_the_retry(self):
        op = self.opener(True)
        with self.assertRaises(urllib.error.HTTPError) as e:
            op(self.req())
        self.assertEqual(e.exception.code, 504)
        self.assertEqual(op(self.req()).read(), b'{"options": null}')          # the next call: the retry's answer

    def test_by_default_a_failed_answer_is_passed_over(self):
        self.assertEqual(self.opener(False)(self.req()).read(), b'{"options": null}')   # flow study, forward replay


def record_with_a_504(root: Path, symbol: str) -> None:
    """The pass of record(), but Tradier's gateway answers 504 for `symbol`'s chain calls."""
    store = tradier_raw.RawStore(root / "tradier_raw")
    real_save = store.save
    store.save = lambda *a, **k: real_save(*a, **{**k, "now": NOW})
    fake = served(Fake())

    def opener(req, timeout=None):
        if "/options/chains" in req.full_url and f"symbol={symbol}" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 504, "Gateway Time-out", {}, io.BytesIO(b"<!DOCTYPE html>"))
        return fake(req, timeout)
    p = tradier.TradierProvider(token="test-token-not-real", opener=opener, clock=NOW.timestamp,
                                limiter=SimpleNamespace(wait=lambda: None), raw=store)
    p.sleep = lambda s: None
    try:
        p.fetch_snapshot("NDX", 45, True)
    except tradier.ProviderError:
        pass                                                   # the index chain failed: no levels, as live


class Choosing(unittest.TestCase):
    def test_every_nth_session_pass_and_the_last(self):
        day = datetime(2026, 12, 7, 14, 0, tzinfo=UTC)                     # 9:00 AM ET, before the open
        starts = [day + timedelta(minutes=10 * i) for i in range(50)]      # to 5:10 PM ET
        rth = [t for t in starts if marketcal.session_state(t) == "RTH"]
        got = replay_recount.passes(starts, 10)
        self.assertEqual(got[0], rth[0])
        self.assertEqual(got[-1], rth[-1])
        self.assertTrue(all(marketcal.session_state(t) == "RTH" for t in got))
        self.assertEqual(len(got), len(rth[::10]) + (rth[-1] not in rth[::10]))

    def test_the_newest_day_with_a_session_pass(self):
        with mock.patch.dict(os.environ, CLEAN, clear=True), tempfile.TemporaryDirectory() as tmp:
            record(Path(tmp))
            later = Path(tmp) / "tradier_raw" / "NDX" / "20261212"            # a weekend day: nothing in the session
            later.mkdir(parents=True)
            (later / "010000_000000_1.gz").write_bytes(b"")
            day, saved = replay_recount.session_day(Path(tmp) / "tradier_raw", "NDX")
            self.assertEqual((day, len(saved.starts)), ("20261207", 1))
            self.assertIsNone(replay_recount.session_day(Path(tmp) / "nothing", "NDX"))

    def test_the_first_pass_at_or_after_each_time(self):
        starts = [when(2026, 12, 7, h, m) for h, m in ((9, 0), (9, 30), (9, 32), (16, 0), (22, 1))]
        self.assertEqual(replay_recount.at_times(starts, "20261207", ["0900", "0931", "2200"]), [starts[0], starts[2], starts[4]])
        self.assertEqual(replay_recount.at_times(starts, "20261207", ["0931", "0932", "2300"]), [starts[2]])      # once each; none that late


class EndToEnd(unittest.TestCase):
    def test_a_saved_pass_rebuilt_by_the_app_matches_the_recount(self):
        with mock.patch.dict(os.environ, CLEAN, clear=True), tempfile.TemporaryDirectory() as tmp:
            record(Path(tmp))
            raw = Path(tmp) / "tradier_raw"
            _, saved = replay_recount.session_day(raw, "NDX")
            t0 = [t for t, s in saved.starts if s.split(",")[0] == "NDX"][0]
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network in a replay")):
                ok, text = replay_recount.one("NQ", saved, t0, t0 + timedelta(minutes=5))
            self.assertTrue(ok, text)
            self.assertIn("ALL MATCH", text)

    def replay(self, symbol):
        with mock.patch.dict(os.environ, CLEAN, clear=True), tempfile.TemporaryDirectory() as tmp:
            record_with_a_504(Path(tmp), symbol)
            raw = Path(tmp) / "tradier_raw"
            saved = replay_recount.Day(raw / "NDX" / "20261207")
            t0 = [t for t, s in saved.starts if s.split(",")[0] == "NDX"][0]
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network in a replay")):
                return replay_recount.one("NQ", saved, t0, t0 + timedelta(minutes=5))

    def test_a_failed_etf_call_leaves_the_etf_out_on_both_sides(self):
        ok, text = self.replay("QQQ")
        self.assertTrue(ok, text)
        self.assertIn("ALL MATCH", text)

    def test_a_recount_that_breaks_says_why(self):
        """It leaves with exit code 1, as a mismatch does: a bare first line said nothing."""
        broken = SimpleNamespace(returncode=1, stdout="NQ pass (2 contracts)\n", stderr="Traceback ...\nKeyError: 'bid'\n")
        with mock.patch.object(replay_recount.subprocess, "run", return_value=broken):
            ok, text = self.replay("QQQ")
        self.assertFalse(ok)
        self.assertIn("could not recount: KeyError: 'bid'", text)

    def test_a_pass_that_lacks_an_answer_is_left_out_only_if_it_is_older_than_the_rules(self):
        with mock.patch.dict(os.environ, CLEAN, clear=True), tempfile.TemporaryDirectory() as tmp:
            record(Path(tmp))
            folder = Path(tmp) / "tradier_raw" / "NDX" / "20261207"
            chains = {f: h["params"]["expiration"] for f in folder.glob("*.gz") if (h := tradier_raw.read(f)[0])["path"].endswith("/chains") and h["params"]["symbol"] == "NDX"}
            for f in [f for f, day in chains.items() if day == max(chains.values())]:
                f.unlink()                                      # the app had not asked for this expiry
            saved = replay_recount.Day(folder)
            t0 = [t for t, s in saved.starts if s.split(",")[0] == "NDX"][0]
            for since, good, said in ((t0 + timedelta(seconds=1), None, "SKIP made by earlier rules"), (t0, False, "could not rebuild")):
                with mock.patch.object(replay_recount, "RULES_SINCE", since), mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network in a replay")):
                    ok, text = replay_recount.one("NQ", saved, t0, t0 + timedelta(minutes=5))
                self.assertIs(ok, good, text)
                self.assertIn(said, text)
                self.assertIn(max(chains.values()), text)

    def test_a_failed_index_call_is_no_levels_as_live_not_a_mismatch(self):
        ok, text = self.replay("NDX")
        self.assertIsNone(ok, text)
        self.assertIn("no levels", text)


class ADaysAnswers(unittest.TestCase):
    """Only the headers of a day are read; a pass gets the answers of its own time and the newest good one before."""
    def test_a_pass_is_served_as_from_the_whole_day(self):
        t0, call = datetime(2026, 12, 7, 15, 45, tzinfo=UTC), ("/markets/options/chains", {"symbol": "NDX", "expiration": "2027-01-15"})
        with tempfile.TemporaryDirectory() as tmp:
            store = tradier_raw.RawStore(Path(tmp))
            for m, body, status in ((-40, b"a", 200), (-30, b"b", 200), (-20, b"down", 504), (1, b"c", 200), (2, b"d", 504), (3, b"b", 200), (9, b"e", 200)):
                store.save("NDX", *call, status, {"Date": f"at {m}"}, body, now=t0 + timedelta(minutes=m))
            day = replay_recount.Day(Path(tmp) / "NDX" / "20261207")
            got = day.answers(t0, t0 + timedelta(minutes=5))[key(*call)]
        self.assertEqual([(x[1], x[2], x[3]) for x in got], [(b"b", "at -30", 200), (b"c", "at 1", 200), (b"d", "at 2", 504), (b"b", "at 3", 200)])

    def test_the_replays_answers_are_kept_at_the_passes_time(self):
        t0 = datetime(2026, 12, 7, 15, 45, tzinfo=UTC)
        with tempfile.TemporaryDirectory() as tmp:
            kept = replay_recount.Kept(Path(tmp))
            kept.at = t0
            for path in ("/markets/quotes", "/markets/options/chains"):
                kept.save("NDX", path, {"symbols": "NDX"}, 200, {"Date": "Mon, 07 Dec 2026 15:40:00 GMT"}, b"{}")
            heads = [tradier_raw.read(f)[0] for f in sorted((Path(tmp) / "NDX" / "20261207").glob("*.gz"))]
        self.assertEqual([datetime.fromisoformat(h["fetched_at"]) - t0 for h in heads], [timedelta(0), timedelta(milliseconds=1)])
        self.assertEqual({h["date"] for h in heads}, {"Mon, 07 Dec 2026 15:40:00 GMT"})               # when the server really answered


class AMadeUpDay(unittest.TestCase):
    """The app's own provider, engine and pipeline against the recount on invented chains: Wednesday 9 Dec 2026, a pass every 70
    seconds from 10:55 AM ET. The index climbs from 27,000 to 27,060; the far expiries are asked for over several passes."""
    DAYS = [(date(2026, 12, 9), 1.0), (date(2026, 12, 11), 1.0005), (date(2026, 12, 21), 1.0013), (date(2027, 1, 15), 1.004)]
    TIMES = [when(2026, 12, 9, 10, 55) + timedelta(seconds=70 * i) for i in range(4)]
    PRICES = (27000.0, 27020.0, 27035.0, 27060.0)

    def saved(self, root: Path, change=lambda o: None) -> replay_recount.Day:
        store = tradier_raw.RawStore(root)
        for t, price in zip(self.TIMES, self.PRICES):
            n = iter(range(99))

            def save(path, params, content):
                at = t + timedelta(milliseconds=next(n))
                store.save("NDX", path, params, 200, {"Date": f"{at:%a, %d %b %Y %H:%M:%S} GMT"}, json.dumps(content).encode(), now=at)
            etf = price / 41.5
            save("/markets/quotes", {"symbols": "NDX,QQQ"}, {"quotes": {"quote": [
                {"symbol": "NDX", "last": price - 12.0, "prevclose": 26900.0}, {"symbol": "QQQ", "last": etf - 0.1, "prevclose": 648.0, "trade_date": int(t.timestamp() * 1000)}]}})
            for sym in ("NDX", "QQQ"):
                save("/markets/options/expirations", {"symbol": sym, "includeAllRoots": "true"}, {"expirations": {"date": [d.isoformat() for d, _ in self.DAYS]}})
            for d, c in self.DAYS:
                chains = {"NDX": quotes("NDXP", d, t, price * c, range(26500, 27601, 50), 0.044), "QQQ": quotes("QQQ", d, t, etf * c, range(638, 667))}
                for sym, opts in chains.items():
                    for o in opts:
                        o["symbol"] = f"{o['root_symbol']}{d:%y%m%d}{o['option_type'][0].upper()}{int(o['strike'] * 1000):08d}"
                        change(o)
                    save("/markets/options/chains", {"symbol": sym, "expiration": d.isoformat(), "greeks": "true"}, {"options": {"option": opts}})
        return replay_recount.Day(root / "NDX" / "20261209")

    def test_a_held_far_expiry_is_recounted_with_the_pass_that_asked_for_it(self):
        asked, real = [], replay_recount.Kept.save

        def spy(kept, underlying, path, params, *a, **k):
            asked.append((kept.at, params.get("symbol"), params.get("expiration")))
            return real(kept, underlying, path, params, *a, **k)
        with mock.patch.dict(os.environ, CLEAN, clear=True), tempfile.TemporaryDirectory() as tmp, mock.patch.object(replay_recount.Kept, "save", spy):
            day, ends = self.saved(Path(tmp)), [*self.TIMES[1:], self.TIMES[-1] + timedelta(minutes=5)]
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network in a replay")):
                ok, text = replay_recount.one("NQ", day, self.TIMES[-1], ends[-1], list(zip(self.TIMES, ends))[:-1])
        self.assertTrue(ok, text)
        self.assertIn("forwards: 8 expiries", text)
        self.assertIn("reference: app 27060.00 recount 27060.00", text)
        first, last = ({x[1:] for x in asked if lo <= x[0] < hi} for lo, hi in ((self.TIMES[0], ends[0]), (self.TIMES[-1], ends[-1])))
        far = {(s, d.isoformat()) for s in ("NDX", "QQQ") for d, _ in self.DAYS[2:]}
        self.assertLessEqual(far, first)
        self.assertTrue(far - last, "the last pass asked for every expiry: none was held, so this test proves nothing")


if __name__ == "__main__":
    unittest.main()
