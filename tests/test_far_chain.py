"""Every expiry past the levels' 45 days, saved about hourly (gexpro/far_chain.py). Tradier is faked: no network, no key."""
import io
import json
import tempfile
import unittest
import urllib.error
import urllib.parse
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from gexpro import far_chain, health, tradier_archive, tradier_tape
from gexsys import config as gconfig, marketcal
from gexsys.providers import tradier, tradier_raw

ET = marketcal.NY
DAY = date(2026, 12, 22)                                            # a Tuesday, a full session
LISTED = ["2026-12-22", "2027-01-29", "2027-02-05", "2027-02-06", "2027-06-17", "2032-12-17"]      # 45 days on: 5 Feb
FAR = LISTED[3:]
ROOTS = Path(__file__).resolve().parent.parent


class _Resp(io.BytesIO):
    status, headers = 200, {"Date": "Tue, 22 Dec 2026 14:40:00 GMT"}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeTradier:
    """Answers the three market-data calls; `down` {(symbol, expiry): how many more times it fails}."""
    def __init__(self, down=None, code=503):
        self.asked, self.down, self.code = [], dict(down or {}), code

    def __call__(self, req, timeout=None):
        u = urllib.parse.urlsplit(req.full_url)
        q = dict(urllib.parse.parse_qsl(u.query))
        self.asked.append((u.path, q.get("symbol") or q.get("symbols"), q.get("expiration")))
        if u.path.endswith("/quotes"):
            body = {"quotes": {"quote": [{"symbol": s, "last": 100.0} for s in q["symbols"].split(",")]}}
        elif u.path.endswith("/expirations"):
            body = {"expirations": {"date": LISTED}}
        else:
            k = (q["symbol"], q["expiration"])
            if self.down.get(k, 0) > 0:
                self.down[k] -= 1
                raise urllib.error.HTTPError(req.full_url, self.code, "x", {}, io.BytesIO(b"no"))
            body = {"options": {"option": [{"symbol": f"{q['symbol']}{i}", "strike": i} for i in (1, 2)]}}
        return _Resp(json.dumps(body).encode())

    def chains(self):
        return [(s, e) for p, s, e in self.asked if p.endswith("/chains")]


class _NoWait:
    def wait(self):
        pass


def at(hm, d=DAY):
    return datetime.combine(d, datetime.strptime(hm, "%H:%M").time(), ET)


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base = Path(t.name)
        for p in (mock.patch.object(tradier, "why_not_here", lambda: None),):
            p.start()
            self.addCleanup(p.stop)

    def make(self, fake, now="09:40", raw=None):
        p = tradier.TradierProvider(token="t", opener=fake, limiter=_NoWait(),
                                    raw=raw or tradier_raw.RawStore(self.base / far_chain.FOLDER),
                                    clock=lambda: at(now).timestamp())
        p.retry_wait_s = ()
        return far_chain.FarChain(self.base, {"NDX": 45, "SPX": 45}, provider=p, clock=lambda: at(now).timestamp())


class When(Base):
    def test_slots_come_from_the_calendar(self):
        hm = lambda d: [f"{t:%H:%M}" for t in far_chain.slots(d)]
        self.assertEqual(hm(DAY), ["09:40", "10:40", "11:40", "12:40", "13:40", "14:40", "15:40"])
        self.assertEqual(hm(date(2026, 12, 24)), ["09:40", "10:40", "11:40", "12:40"])       # closes 1 PM ET
        self.assertEqual(hm(date(2026, 12, 25)), [])                                         # Christmas
        self.assertEqual(hm(date(2026, 12, 26)), [])                                         # a Saturday

    def test_due_takes_the_newest_missed_slot_once_and_only_in_the_session(self):
        c = self.make(FakeTradier())
        self.assertIsNone(c.due(at("09:39")))
        self.assertEqual(c.due(at("09:40")), at("09:40"))
        self.assertEqual(c.due(at("14:05")), at("13:40"))                  # the app started late: not 9:40, 10:40, ...
        c.sweep(at("13:40"))
        self.assertIsNone(c.due(at("14:39")))
        self.assertEqual(c.due(at("14:40")), at("14:40"))
        self.assertIsNone(c.due(at("16:00")))                              # the session is over
        self.assertIsNone(c.due(at("10:00", date(2026, 12, 25))))

    def test_a_restart_does_not_repeat_a_slot(self):
        self.make(FakeTradier()).sweep(at("09:40"))
        self.assertIsNone(self.make(FakeTradier()).due(at("10:00")))

    def test_an_unfinished_sweep_is_started_again_a_few_times(self):
        down = {(s, e): 99 for s in ("NDX", "QQQ", "SPX", "SPY") for e in FAR}
        for now, n in (("09:40", 1), ("09:46", 2), ("09:52", 3)):
            c = self.make(FakeTradier(down), now=now)              # each time a new process: a restart counts too
            self.assertEqual(c.due(at(now)), at("09:40"))
            self.assertEqual(c.sweep(at("09:40"))["tries"], n)
            self.assertIsNone(c.due(at(now) + timedelta(minutes=4)))
        self.assertIsNone(c.due(at("10:39")))
        self.assertEqual(c.due(at("10:40")), at("10:40"))


class Sweep(Base):
    def test_saves_exactly_what_the_levels_leave_out(self):
        fake = FakeTradier()
        rec = self.make(fake).sweep(at("09:40"))
        want = [(s, e) for s in ("NDX", "QQQ", "SPX", "SPY") for e in FAR]
        self.assertEqual(fake.chains(), want)
        self.assertEqual((rec["want"], rec["saved"], rec["contracts"], rec["missing"]), (12, 12, 24, {}))
        near = FakeTradier()                                               # the levels' own call asks for all the others
        p = tradier.TradierProvider(token="t", opener=near, limiter=_NoWait(), clock=lambda: at("09:40").timestamp())
        p._chain("NDX", 100, at("09:40"), 45, True, 100.0)
        self.assertEqual([e for _, e in near.chains()] + FAR, LISTED)      # nothing twice, nothing lost
        got = sorted(tradier_raw.read(f)[0]["params"]["expiration"]
                     for f in (self.base / far_chain.FOLDER / "SPX").rglob("*.gz")
                     if tradier_raw.read(f)[0]["path"].endswith("/chains"))
        self.assertEqual(got, sorted(FAR * 2))                             # SPX and SPY, on disk

    def test_nothing_lands_in_the_levels_own_folder(self):
        self.make(FakeTradier()).sweep(at("09:40"))
        self.assertFalse((self.base / "tradier_raw").exists())             # the tape and the replays read that one
        self.assertEqual(tradier_tape.traded(self.base / "tradier_raw", DAY), {})

    def test_one_that_does_not_answer_is_asked_again_at_the_end(self):
        fake = FakeTradier({("QQQ", FAR[0]): 1})
        rec = self.make(fake).sweep(at("09:40"))
        self.assertEqual(fake.chains()[-1], ("QQQ", FAR[0]))
        self.assertEqual((rec["saved"], rec["missing"]), (12, {}))

    def test_still_missing_is_named(self):
        c = self.make(FakeTradier({("QQQ", FAR[0]): 9}))
        rec = c.sweep(at("09:40"))
        self.assertEqual((rec["want"], rec["saved"], list(rec["missing"])), (12, 11, [f"QQQ {FAR[0]}"]))
        row = c.row(at("09:55"))
        self.assertEqual(health.status(row, at("09:55")), "partial")
        self.assertIn(f"QQQ {FAR[0]}", row["note"])

    def test_no_network_ends_the_sweep_and_shows(self):
        fake = FakeTradier({(s, e): 9 for s in ("NDX", "QQQ", "SPX", "SPY") for e in FAR})
        c = self.make(fake)
        rec = c.sweep(at("09:40"))
        self.assertEqual(len(fake.chains()), far_chain.FAILS_IN_A_ROW)
        self.assertIsNone(rec["finished"])
        self.assertIn("the Dec 22, 9:40 AM ET sweep stopped after 0 of 12", c.row(at("09:50"))["error"])

    def test_expiries_that_never_answer_do_not_stop_the_rest(self):
        down = {(s, FAR[i]): 99 for i in (0, 2) for s in ("NDX", "QQQ", "SPX", "SPY")}      # 8 of 12, never 5 in a row
        rec = self.make(FakeTradier(down)).sweep(at("09:40"))
        self.assertTrue(rec["finished"])
        self.assertEqual((rec["saved"], len(rec["missing"])), (4, 8))

    def test_a_failed_price_still_saves_the_chains(self):
        fake = FakeTradier()

        def opener(req, timeout=None):
            if "/quotes" in req.full_url and "SPX" in req.full_url:
                raise urllib.error.HTTPError(req.full_url, 503, "x", {}, io.BytesIO(b"no"))
            return fake(req, timeout)
        rec = self.make(opener).sweep(at("09:40"))
        self.assertEqual((rec["saved"], list(rec["missing"])), (12, ["SPX price"]))

    def _list_down(self, times):
        fake, left = FakeTradier(), [times]

        def opener(req, timeout=None):
            if "/expirations" in req.full_url and "symbol=SPX" in req.full_url and left[0]:
                left[0] -= 1
                raise urllib.error.HTTPError(req.full_url, 503, "x", {}, io.BytesIO(b"no"))
            return fake(req, timeout)
        return fake, self.make(opener).sweep(at("09:40"))

    def test_a_failed_list_is_asked_again_at_the_end(self):
        fake, rec = self._list_down(1)
        self.assertEqual((rec["want"], rec["saved"], rec["missing"]), (12, 12, {}))
        self.assertEqual(fake.chains()[-3:], [("SPX", e) for e in FAR])

    def test_a_list_that_never_comes_is_named(self):
        _, rec = self._list_down(9)
        self.assertEqual((rec["want"], rec["saved"], list(rec["missing"])), (9, 9, ["SPX list of expirations"]))

    def test_a_sweep_the_pc_slept_through_ends(self):
        fake, t = FakeTradier(), [at("15:40").timestamp()]
        c = self.make(fake)
        c.clock = lambda: t[0]

        def opener(req, timeout=None):
            if len(fake.chains()) == 3:
                t[0] += 13 * 3600                                  # asleep until 4:40 AM
            return fake(req, timeout)
        c.provider.opener = opener
        rec = c.sweep(at("15:40"))
        self.assertIsNone(rec["finished"])
        self.assertIn("took too long", rec["error"])
        self.assertEqual(rec["saved"], 4)                          # the one in flight, none after it

    def test_a_refused_key_ends_it_at_once(self):
        fake = FakeTradier({("NDX", FAR[0]): 9}, code=401)
        rec = self.make(fake).sweep(at("09:40"))
        self.assertEqual(len(fake.chains()), 1)
        self.assertIn("refused the key", rec["error"])

    def test_an_answer_that_could_not_be_written_is_missing(self):
        raw = tradier_raw.RawStore(self.base / "x")
        real = raw.save

        def save(under, path, params, *a, **kw):
            if params.get("expiration") == FAR[1] and params.get("symbol") == "SPY":
                raw.failed += 1
                raw.last_error = "disk full"
                return None
            return real(under, path, params, *a, **kw)
        raw.save = save
        rec = self.make(FakeTradier(), raw=raw).sweep(at("09:40"))
        self.assertEqual((rec["saved"], list(rec["missing"])), (11, [f"SPY {FAR[1]}"]))


class Row(Base):
    def test_counts_against_the_calendar_and_says_when_late(self):
        c = self.make(FakeTradier())
        self.assertEqual(health.status(c.row(at("08:00")), at("08:00")), "waiting")
        c.sweep(at("09:40"))
        row = c.row(at("10:45"))
        self.assertIsNone(row["error"])
        self.assertIn("today 1 of 2 sweeps so far", row["detail"])
        self.assertIn("last sweep Dec 22, 9:40 AM ET: 12 of 12 expiries, 24 contracts", row["detail"])
        self.assertIn("10:40 AM ET sweep has not finished", c.row(at("11:11"))["error"])

    def test_a_sweep_cut_off_by_a_crash_is_shown(self):
        c = self.make(FakeTradier())
        c.state["days"][DAY.isoformat()] = {"09:40": {"started": at("09:40").isoformat(), "finished": None, "want": 12, "saved": 3, "missing": {}}}
        self.assertIn("cut off after 3 of 12", c.row(at("09:50"))["note"])


class Archive(Base):
    def test_the_nightly_archive_takes_the_later_expiries_too(self):
        for folder in ("tradier_raw", far_chain.FOLDER):
            (self.base / folder / "NDX" / "20261221").mkdir(parents=True)
        a = tradier_archive.TradierArchive(base=self.base, commit=lambda: "x")
        self.assertEqual([(s, d) for s, d, _ in a.pending(at("02:00"))], [("NDX", "20261221"), ("NDX_FAR", "20261221")])
        self.assertEqual(tradier_archive.RAW_FOLDERS[far_chain.FOLDER], "_FAR")
        for folder in tradier_archive.RAW_FOLDERS:
            with self.assertRaises(RuntimeError):
                with mock.patch.object(a.gh, "get_file", lambda p: (json.dumps({"assets": {"NDX-20261221-verbatim.tar": {}}}), "s")):
                    a.restore("NDX", "20261221", self.base / folder / "NDX")


class Cut(unittest.TestCase):
    def test_the_cut_is_the_levels_own_setting(self):
        for f in ("free_nq.json", "free_es.json"):
            c = gconfig.load(ROOTS / "configs" / f)
            self.assertEqual(c.engine.max_dte, 45)
        self.assertEqual(far_chain.later(LISTED, DAY, 45), FAR)
        self.assertEqual((date.fromisoformat(LISTED[2]) - DAY), timedelta(days=45))


if __name__ == "__main__":
    unittest.main()
