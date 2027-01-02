"""The owner's Tradier chain (owner, 5 Dec 2026: "Yes, local only"): read-only market data, this PC only, OCC when it
fails, never in the main record or the archive. Synthetic responses only: no Tradier data or key in the repo."""
import http.client
import io
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from gexpro import archive
from gexpro.context import pre_open
from gexsys import marketcal, parity, pricing, strike_vol
from gexsys.models import ChainSnapshot, OptionType, Quality, SourceKind
from gexsys.providers import tradier
from gexsys.providers.base import AuthError, ProviderError, ProviderUnavailable, RateLimitError

NOW = datetime(2026, 12, 7, 16, 0, tzinfo=timezone.utc)          # Monday 11:00 ET, in the session
MS = lambda t: int(t.timestamp() * 1000)
EXP = "2026-12-07"


def opt(sym, root, kind, k, bid, ask, oi=100, iv=0.2, age_s=5):
    return {"symbol": f"{root}261207{kind[0].upper()}{int(k * 1000):08d}", "root_symbol": root, "option_type": kind,
            "strike": k, "expiration_date": EXP, "contract_size": 100, "bid": bid, "ask": ask, "last": bid,
            "volume": 1, "open_interest": oi, "bid_date": MS(NOW - timedelta(seconds=age_s)),
            "trade_date": MS(NOW - timedelta(seconds=age_s)),
            "greeks": {"delta": 0.5, "gamma": 0.001, "mid_iv": iv, "smv_vol": iv, "updated_at": "2026-12-07 15:15:00"}}


class Fake:
    """A urlopen stand-in: answers by path, records every URL and header it was asked for."""
    def __init__(self, age_s=5, qqq=True, fail=None):
        self.urls, self.headers, self.age_s, self.qqq, self.fail = [], [], age_s, qqq, fail

    def __call__(self, req, timeout=None):
        url = req.full_url
        self.urls.append(url)
        self.headers.append(dict(req.header_items()))
        if self.fail:
            code, body = self.fail
            raise urllib.error.HTTPError(url, code, "x", {}, io.BytesIO(body.encode()))
        if "/markets/quotes" in url:
            q = [{"symbol": "NDX", "last": 26000.0, "prevclose": 25900.0, "trade_date": 0},
                 {"symbol": "QQQ", "last": 640.0, "prevclose": 637.0, "trade_date": MS(NOW)}]
            body = {"quotes": {"quote": q if self.qqq else q[:1]}}
        elif "/expirations" in url:
            body = {"expirations": {"date": [EXP, "2027-06-18"]}}          # the second is past max_dte
        else:
            sym = "QQQ" if "symbol=QQQ" in url else "NDX"
            if sym == "QQQ":
                rows = [opt("QQQ", "QQQ", "call", 640.0, 5.0, 5.2, age_s=self.age_s)]
            else:
                rows = [opt("NDX", "NDXP", "call", 26000.0, 150.0, 152.0, age_s=self.age_s),
                        opt("NDX", "NDXP", "put", 26000.0, 0.0, 3.0, iv=0.31, age_s=self.age_s),   # one-sided
                        opt("NDX", "NDXX", "call", 26000.0, 1.0, 2.0)]                            # not a standard root
            body = {"options": {"option": rows}}
        return io.BytesIO(json.dumps(body).encode())


def provider(fake):
    lim = SimpleNamespace(wait=lambda: None)
    return tradier.TradierProvider(token="test-token-not-real", opener=fake, clock=NOW.timestamp, limiter=lim)


CLEAN = {k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", "GEX_NO_LSE", "GEX_TRADIER", "TRADIER_KEY")}


class Snapshot(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, CLEAN, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_a_full_chain_with_iv_left_to_the_engine_where_there_is_a_quote(self):
        f = Fake()
        s = provider(f).fetch_snapshot("NDX", 45, True)
        self.assertEqual((s.source, s.spot, s.prev_close), ("tradier", 26000.0, 25900.0))
        own = [c for c in s.contracts if c.root == "NDXP"]
        self.assertEqual(len(own), 2)                                         # NDXX dropped: not a standard series
        call = next(c for c in own if c.option_type == OptionType.CALL)
        put = next(c for c in own if c.option_type == OptionType.PUT)
        self.assertIsNone(call.iv)                                            # two-sided: solved from the live mid
        self.assertAlmostEqual(put.iv, 0.31)                                  # one-sided: ORATS' hourly IV
        self.assertTrue(all(c.gamma is None for c in s.contracts))            # vendor gamma never used
        self.assertEqual(call.oi_quality, Quality.EOD)
        self.assertEqual(s.spot_quality, Quality.REALTIME)                    # quotes 5 s old in the session
        self.assertTrue(any("QQQ options in NDX terms" in w for w in s.warnings))
        self.assertTrue(any(c.symbol.endswith("@NDX") for c in s.contracts))  # QQQ merged as the OCC chain does
        self.assertFalse(any("2027-06-18" in u for u in f.urls))             # past max_dte: not fetched

    def test_old_quotes_are_not_called_real_time(self):
        s = provider(Fake(age_s=900)).fetch_snapshot("NDX", 45, True)
        self.assertEqual(s.spot_quality, Quality.DELAYED)
        self.assertTrue(any("not shown to be real-time" in w for w in s.warnings))

    def test_quote_age_is_the_near_the_money_median(self):
        c = lambda k: SimpleNamespace(strike=k)
        rows = [(c(100.0), NOW - timedelta(seconds=10)), (c(101.0), NOW - timedelta(seconds=30)),
                (c(150.0), NOW - timedelta(seconds=999))]                     # far from the money: ignored
        self.assertEqual(tradier.TradierProvider.quote_age(rows, 100.0, NOW), 20.0)

    def test_outside_cash_hours_a_derived_index_uses_the_last_close(self):
        lim = SimpleNamespace(wait=lambda: None)
        def at(t, close=None):
            f = Fake()
            orig = f.__call__
            def call(req, timeout=None):
                r = orig(req, timeout)
                if "/markets/quotes" in req.full_url and close is not None:
                    body = json.loads(r.read())
                    body["quotes"]["quote"][0]["close"] = close
                    r = io.BytesIO(json.dumps(body).encode())
                return r
            p = tradier.TradierProvider(token="test-token-not-real", opener=call, clock=t.timestamp, limiter=lim)
            return p.fetch_snapshot("NDX")
        sun = datetime(2026, 12, 7, 3, 30, tzinfo=timezone.utc)               # Sunday 22:30 ET
        s = at(sun)
        self.assertEqual(s.spot, 25900.0)                                     # Friday's close, not the derived 26000
        self.assertTrue(any("derived value 26,000.00 not used" in w for w in s.warnings))
        self.assertEqual(at(NOW).spot, 26000.0)                               # in the session: the live value
        mon_eve = datetime(2026, 12, 7, 22, 0, tzinfo=timezone.utc)           # Monday 17:00 ET, after the close
        self.assertEqual(at(mon_eve, close=26050.0).spot, 26050.0)            # today's close
        self.assertEqual(at(mon_eve).spot, 26000.0)                           # no close yet: never Friday's

    def test_an_empty_index_quote_at_night_is_the_last_close(self):
        # Sunday 27 Dec 2026, from 8:23 PM ET on: every NDX quote came back without any price (made-up prices here)
        bell, sun = datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc), datetime(2026, 12, 28, 1, 30, tzinfo=timezone.utc)
        ref = lambda y, now=sun, **q: tradier.index_reference(
            "NDX", {"price": None, "prev": None, "close": None, "time": None, **q}, now, lambda s: y)
        spot, at, note = ref((27897.92, bell + timedelta(minutes=76)))
        self.assertEqual((spot, at), (27897.92, bell))
        self.assertEqual(note, "NDX outside cash hours: Yahoo's close 27,897.92 (Tradier's quote is empty)")
        self.assertEqual(ref((1.0, bell), prev=27700.0)[:2], (27700.0, bell))                  # Tradier's own previous close comes first
        for y in (None, (27897.92, bell - timedelta(days=1)), (27897.92, sun)):                # none, or not that day's: the backup takes over
            self.assertEqual(ref(y), (None, None, None), y)
        eve = datetime(2026, 12, 21, 23, 0, tzinfo=timezone.utc)                               # a session's evening: never the day before's
        self.assertEqual(ref(None, now=eve, prev=27700.0)[0], None)
        self.assertIsNone(ref((27897.92, bell), now=datetime(2026, 12, 28, 15, 0, tzinfo=timezone.utc))[0])    # in the session an old close is no price

    def test_an_empty_index_quote_in_the_session_is_yahoos_live_price(self):
        empty, read = {"price": None, "prev": None, "close": None, "time": None}, NOW - timedelta(seconds=40)
        ref = lambda y, q=empty: tradier.index_reference("NDX", q, NOW, lambda s: y)
        self.assertEqual(ref((26010.0, read, 25900.0)), (26010.0, read, "NDX price is Yahoo's 26,010.00: Tradier's quote is empty"))
        for y in (None, (26010.0, NOW - timedelta(minutes=5), 25900.0)):                      # none, or old: the backup takes over
            self.assertEqual(ref(y), (None, None, None), y)
        self.assertEqual(ref((26010.0, read, 25900.0), dict(empty, price=26000.0))[0], 26000.0)   # Tradier's own price comes first

        class Empty(Fake):
            def __call__(self, req, timeout=None):
                r = super().__call__(req, timeout)
                if "/markets/quotes" not in req.full_url:
                    return r
                body = json.loads(r.read())
                body["quotes"]["quote"][0].update(last=None, prevclose=None)
                return io.BytesIO(json.dumps(body).encode())
        asked = []
        p = tradier.TradierProvider(token="test-token-not-real", opener=Empty(), clock=NOW.timestamp,
                                    limiter=SimpleNamespace(wait=lambda: None),
                                    yahoo=lambda s: asked.append(s) or (26010.0, read, 25900.0))
        s = p.fetch_snapshot("NDX", 45, True)
        self.assertEqual((s.source, s.spot, s.spot_time, s.prev_close), ("tradier", 26010.0, read, 25900.0))
        self.assertIn("NDX price is Yahoo's 26,010.00: Tradier's quote is empty", s.warnings)
        v4 = next(r for r in p.checks["NDX"] if r["id"] == "V4")                                # never Yahoo's price against itself
        self.assertEqual((v4["status"], asked), ("not comparable", ["NDX"]))

    def test_until_tradier_posts_the_close_the_index_is_yahoos(self):
        # 21 Dec 2026: Tradier's derived NDX was well off the close at 5:01 PM ET (made-up price here), and the NQ levels
        # and the evening brief's "since the close" were off by the difference
        bell = datetime(2026, 12, 21, 21, 0, tzinfo=timezone.utc)
        eve = bell + timedelta(hours=1, minutes=1)
        q = {"price": 27600.06, "prev": 27700.0, "close": None, "time": None}
        asked = []
        def ref(y, now=eve, q=q):
            return tradier.index_reference("NDX", q, now, lambda s: asked.append(s) or y)
        spot, at, note = ref((27897.92, bell + timedelta(minutes=45)))         # Yahoo's stamp runs past the bell
        self.assertEqual((spot, at), (27897.92, bell))
        self.assertIn("Yahoo's close 27,897.92 until Tradier posts its own", note)
        self.assertEqual(asked, ["NDX"])
        for y in (None, (27892.34, bell - timedelta(minutes=5)),               # none; read before the bell;
                  (27897.92, bell - timedelta(days=1)), (30000.0, bell),       # yesterday's; a bad print;
                  (27897.92, bell + timedelta(days=1))):                       # another day's
            spot, at, note = ref(y)
            self.assertEqual((spot, at), (27600.06, None), y)
            self.assertIn("not posted yet", note)
        self.assertEqual(ref((27897.92, eve + timedelta(minutes=15)))[0], 27897.92)     # the Quant tab reads a 5:01 pass at 5:20
        def cut(sym):
            raise http.client.IncompleteRead(b"{")
        self.assertEqual(tradier.index_reference("NDX", q, eve, cut)[:2], (27600.06, None))  # a cut-off reply: no answer
        self.assertEqual(tradier.index_reference("NDX", q, eve)[0], 27600.06)  # a replay has no Yahoo
        asked.clear()
        self.assertEqual(ref((1.0, bell), q=dict(q, close=27897.9163))[0], 27897.9163)      # posted: Tradier's own
        self.assertEqual(ref((1.0, bell), now=bell - timedelta(hours=1))[0], 27600.06)      # in the session: live
        self.assertEqual(ref((1.0, bell), now=bell + timedelta(hours=10))[0], 27700.0)      # after midnight: the close before
        self.assertEqual(asked, [])

    def test_an_early_close_uses_its_own_bell(self):
        bell = datetime(2026, 12, 24, 18, 0, tzinfo=timezone.utc)              # Christmas Eve, 1:00 PM ET
        q = {"price": 27600.0, "prev": 27500.0, "close": None, "time": None}
        got = tradier.index_reference("NDX", q, bell + timedelta(minutes=30), lambda s: (27650.0, bell))
        self.assertEqual(got[:2], (27650.0, bell))

    def test_the_quant_tab_asks_yahoo_once_in_five_minutes(self):
        with mock.patch.object(tradier, "_recent", {}), mock.patch.object(tradier, "monotonic", side_effect=[0, 60, 400, 400]), \
                mock.patch.object(tradier, "yahoo_price", side_effect=[(1.0, NOW), (2.0, NOW)]) as y:
            self.assertEqual([tradier.yahoo_recent("NDX")[0] for _ in range(3)], [1.0, 1.0, 2.0])
        self.assertEqual(y.call_count, 2)

    def test_outside_cash_hours_each_quote_is_solved_at_its_own_time(self):
        lim = SimpleNamespace(wait=lambda: None)
        eve = datetime(2026, 12, 7, 22, 0, tzinfo=timezone.utc)               # Monday 17:00 ET, after the close
        s = tradier.TradierProvider(token="test-token-not-real", opener=Fake(), clock=eve.timestamp, limiter=lim).fetch_snapshot("NDX")
        two = [c for c in s.contracts if c.root == "NDXP" and c.option_type == OptionType.CALL][0]
        self.assertEqual(two.greeks_time, datetime(2026, 12, 7, 21, 0, tzinfo=timezone.utc))   # the bid (10:59:55) stood at the close
        one = [c for c in s.contracts if c.root == "NDXP" and c.option_type == OptionType.PUT][0]
        self.assertEqual(one.greeks_time, two.greeks_time)                     # one without a bid too: its ask caps a far strike
        live = provider(Fake()).fetch_snapshot("NDX")                          # in the session: solved now, as before
        self.assertEqual({c.greeks_time for c in live.contracts}, {None})

    def test_the_age_of_the_vendors_greeks_changes_no_level(self):
        # 27 Dec 2026, found by the independent recount: an option without a bid took the time of greeks.updated_at, so its ask, which
        # caps the volatility of a strike past the last quoted one, was solved with up to an hour too long to go. Same quotes, only
        # the stamp fresh, 55 minutes old or missing: the same volatility at every strike, and the cap at the ask costs the ask
        close, f, vol = marketcal.option_expiry_time(date(2026, 12, 7), "NDXP"), 26000.0, 0.16
        t = (close - NOW).total_seconds() / parity.YEAR_S
        def chain(stamp):
            rows = []
            for k in range(25000, 27001, 50):
                for kind in ("call", "put"):
                    p = pricing.black76_price(f, k, t, 1.0, vol, kind == "call")
                    far = abs(k - f) > 500                                 # past the last quoted strike: an ask and no bid
                    rows.append(opt("NDX", "NDXP", kind, float(k), 0.0 if far else max(0.05, p - 0.2), 0.05 if far else p + 0.2))
                    rows[-1]["greeks"]["updated_at"] = stamp
            return rows
        got = {}
        for stamp in ("2026-12-07 16:00:00", "2026-12-07 15:05:00", ""):
            fake, rows = Fake(qqq=False), chain(stamp)
            def answer(req, timeout=None, rows=rows, fake=fake):
                return io.BytesIO(json.dumps({"options": {"option": rows}}).encode()) if "/chains" in req.full_url else fake(req, timeout)
            s = provider(answer).fetch_snapshot("NDX", 45, True)
            cs = [c for c in s.contracts if c.root == "NDXP"]
            sm = strike_vol.smile(strike_vol.quotes_of(cs, t), f, 1.0, t, f)
            got[stamp] = sm.vols
            self.assertAlmostEqual(pricing.black76_price(f, 26900, t, 1.0, sm.caps[26900.0], True), 0.05, delta=1e-4)
        self.assertEqual({v[1] for v in got[""].values()}, {"quote", "beyond"})
        self.assertEqual(got["2026-12-07 16:00:00"], got["2026-12-07 15:05:00"])
        self.assertEqual(got["2026-12-07 16:00:00"], got[""])

    def test_a_placeholder_volatility_of_the_vendor_leaves_its_other_one(self):
        # ORATS writes 1000% for an option it cannot solve: then its smoothed volatility stands, and with neither none does
        put = lambda s: next(c for c in s.contracts if c.root == "NDXP" and c.option_type == OptionType.PUT)
        for mid, smooth, want in ((10.0, 0.27, 0.27), (0.0, 0.27, 0.27), (0.31, 0.27, 0.31), (10.0, 10.0, None), (None, 5.0, 5.0)):
            rows = [opt("NDX", "NDXP", "call", 26000.0, 150.0, 152.0), opt("NDX", "NDXP", "put", 26000.0, 0.0, 3.0)]
            rows[1]["greeks"].update(mid_iv=mid, smv_vol=smooth)
            fake = Fake(qqq=False)
            got = put(provider(lambda req, timeout=None: io.BytesIO(json.dumps({"options": {"option": rows}}).encode())
                               if "/chains" in req.full_url else fake(req, timeout)).fetch_snapshot("NDX", 45, True))
            self.assertEqual((got.iv, got.vendor_iv), (want, want), (mid, smooth))

    def test_a_quote_restamped_overnight_counts_only_where_the_root_trades_then(self):
        # Mon 7 Dec 2026 08:00 UTC: Tradier restamped Friday's NDXP quotes (unchanged) to 03:00 ET; solved there, the
        # NQ daily IV more than doubled. NDX/NDXP/QQQ/SPY trade until the close + 15 min; SPX/SPXW also in GTH.
        fri_close = datetime(2026, 12, 4, 21, 0, tzinfo=timezone.utc)
        mon_3am = datetime(2026, 12, 7, 8, 0, tzinfo=timezone.utc)
        now = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
        q = tradier.quote_clock
        for root in ("NDX", "NDXP", "QQQ", "SPY"):
            self.assertEqual(q(root, mon_3am, fri_close, now), fri_close + timedelta(minutes=15), root)
            self.assertEqual(q(root, fri_close + timedelta(minutes=10), fri_close, now), fri_close + timedelta(minutes=10))
            self.assertEqual(q(root, None, fri_close, now), fri_close)
        for root in ("SPX", "SPXW"):
            self.assertEqual(q(root, mon_3am, fri_close, now), mon_3am, root)
            self.assertEqual(q(root, now + timedelta(hours=1), fri_close, now), now)          # never after now
        self.assertEqual(q("NDXP", fri_close - timedelta(hours=3), fri_close, now), fri_close)  # at least the close
        # an option that stopped trading has no newer quote, whatever its stamp says: SPX's AM-settled one on its last night
        self.assertEqual(q("SPX", mon_3am, fri_close, now, fri_close + timedelta(hours=5)), fri_close + timedelta(hours=5))
        self.assertEqual(q("SPX", mon_3am, fri_close, now, fri_close - timedelta(hours=1)), fri_close)

    def test_the_etf_quotes_count_from_the_options_close_not_its_last_evening_trade(self):
        # 23 Dec 2026: overnight QQQ's own trade_date is 8:00 PM ET, its options stopped at 4:15 PM, whatever their stamps say
        lim = SimpleNamespace(wait=lambda: None)
        close = datetime(2026, 12, 7, 21, 0, tzinfo=timezone.utc)
        night = datetime(2026, 12, 8, 3, 0, tzinfo=timezone.utc)
        for now, exp, want in ((night, "2026-12-08", close + timedelta(minutes=15)), (night, EXP, close), (NOW, EXP, None)):
            f = Fake()                                 # an expiry that ended at 4:00 PM had its last quote then
            with mock.patch.object(tradier, "_ms", lambda v: v and (datetime(2026, 12, 8, 1, 0, tzinfo=timezone.utc)
                                                                      if now != NOW else NOW)), \
                 mock.patch.dict(globals(), EXP=exp), mock.patch.object(tradier, "on_own_forwards", side_effect=tradier.on_own_forwards) as m:
                tradier.TradierProvider(token="test-token-not-real", opener=f, clock=now.timestamp, limiter=lim).fetch_snapshot("NDX")
            self.assertEqual({c.greeks_time for c in m.call_args.args[0]}, {want})     # none of its own in the session: now
            self.assertEqual(m.call_args.args[4], date(2026, 12, 7))                   # the session whose price they were made at

    def morning(self, now, stamp, price=644.0, vol=0.22, n=12):
        """QQQ calls and puts around `price`, 7 Dec's expiry, quoted at `stamp`: the provider's rows (contract, stamp)."""
        from gexsys import marketcal, pricing
        from gexsys.models import OptionContract
        e = marketcal.option_expiry_time(date(2026, 12, 7), "QQQ")
        t, out = (e - now).total_seconds() / (365.0 * 86400), []
        for i in range(-n, n + 1):
            for ot in (OptionType.CALL, OptionType.PUT):
                k = round(price) + float(i)
                p = pricing.bsm_price(price, k, t, tradier.risk_free_rate(), 0.0, vol, ot == OptionType.CALL)
                if p > 0.02:
                    out.append((OptionContract(f"Q{ot.value}{k}", "QQQ", "QQQ", ot, k, e, 100.0, open_interest=10, bid=p - 0.01, ask=p + 0.01,
                                               exercise_style="american"), stamp))
        return out

    def test_before_the_open_the_etf_options_are_read_at_the_price_they_are_quoted_for(self):
        """24 Dec 2026, 9:20 AM ET: QQQ's last price was the evening's while its options, quoted anew since 7:30, all said a higher
        one: its calls read far too low a volatility and its puts none."""
        from gexsys import marketcal
        from gexsys.providers.common import on_own_forwards
        now = datetime(2026, 12, 7, 9, 20, tzinfo=marketcal.NY)
        rows = self.morning(now, now - timedelta(minutes=1))
        new = tradier.morning_quotes([r[0] for r in rows], rows, now)
        self.assertEqual(new, {r[0].symbol for r in rows})
        read = lambda cs: next(iter(on_own_forwards(cs, "QQQ", 640.0, now, date(2026, 12, 7), tradier.risk_free_rate(), 0.0)[1].values()))
        s = read([r[0] for r in rows])
        self.assertAlmostEqual(s.made_at, 644.0, delta=0.02)
        self.assertEqual(s.made_on, date(2026, 12, 7))
        self.assertAlmostEqual(s.vols[644.0][0], 0.22, delta=0.004)
        # what was not quoted anew comes without a quote: no say in the price nor in a volatility, and one between its neighbours'
        old = [r[0].but(symbol="old" + r[0].symbol, strike=r[0].strike + 0.5, bid=None, ask=None) for r in rows]
        t = read([r[0] for r in rows] + old)
        self.assertEqual((t.made_at, t.quotes), (s.made_at, s.quotes))
        self.assertEqual(t.vols[644.5][1], "between")

    def test_the_evenings_quotes_stamped_anew_at_3_and_630_are_not_this_mornings(self):
        from gexsys import marketcal
        at = lambda h, m, d=7: datetime(2026, 12, d, h, m, tzinfo=marketcal.NY)
        ask = lambda rows, now: tradier.morning_quotes([r[0] for r in rows], rows, now)
        self.assertIsNone(ask(self.morning(at(9, 20), at(6, 30)), at(9, 20)))      # not requoted since 7:30
        self.assertIsNone(ask(self.morning(at(7, 10), at(7, 0)), at(7, 10)))        # before 7:30
        self.assertIsNone(ask(self.morning(at(9, 45), at(9, 44)), at(9, 45)))       # in the session QQQ's own price is live
        self.assertIsNone(ask(self.morning(at(9, 20), at(9, 19), n=1), at(9, 20)))  # three strikes: too few to say
        some = self.morning(at(9, 20), at(9, 19)) + [(r[0].but(symbol="old" + r[0].symbol, strike=r[0].strike + 0.5), at(3, 0))
                                                     for r in self.morning(at(9, 20), at(3, 0), price=600.0)]
        symbols = ask(some, at(9, 20))
        self.assertTrue(symbols and not any(x.startswith("old") for x in symbols))    # the old ones keep the evening's price

    def test_an_index_price_stamped_after_its_close_counts_from_the_close(self):
        lim = SimpleNamespace(wait=lambda: None)
        class Late(Fake):          # QQQ's quote stamped late Sunday, as SPX's was on 6 Dec; NDX is a fixed SPX stand-in here
            def __call__(self, req, timeout=None):
                r = Fake.__call__(self, req, timeout)
                if "/markets/quotes" in req.full_url:
                    body = json.loads(r.read())
                    body["quotes"]["quote"][0].update(trade_date=MS(datetime(2026, 12, 7, 4, 44, tzinfo=timezone.utc)))
                    r = io.BytesIO(json.dumps(body).encode())
                return r
        sun = datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc)               # Monday 01:00 ET
        s = tradier.TradierProvider(token="test-token-not-real", opener=Late(), clock=sun.timestamp, limiter=lim).fetch_snapshot("NDX")
        self.assertEqual(s.spot_time, datetime(2026, 12, 4, 21, 0, tzinfo=timezone.utc))       # Friday's 16:00 ET close
        self.assertEqual(s.spot, 26000.0)                                     # a timed quote is used as it is

    def test_no_etf_price_means_index_options_only(self):
        s = provider(Fake(qqq=False)).fetch_snapshot("NDX", 45, True)
        self.assertFalse(any(c.symbol.endswith("@NDX") for c in s.contracts))
        self.assertTrue(any("QQQ options not used" in w for w in s.warnings))


class Safety(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, CLEAN, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_only_market_data_endpoints_are_ever_called(self):
        f = Fake()
        p = provider(f)
        p.fetch_snapshot("NDX", 45, True)
        self.assertTrue(f.urls and all(u.startswith("https://api.tradier.com/v1/markets/") for u in f.urls))
        for path in ("/accounts/1/orders", "/user/profile", "/watchlists"):
            with self.assertRaises(ProviderError):
                p._get(path)

    def test_the_key_goes_in_a_header_never_the_url_or_an_error(self):
        f = Fake(fail=(401, "Invalid Access Token"))
        with self.assertRaises(AuthError) as e:
            provider(f).fetch_snapshot("NDX", 45, True)
        self.assertNotIn("test-token-not-real", str(e.exception))
        self.assertFalse(any("test-token-not-real" in u for u in f.urls))
        self.assertEqual(f.headers[0].get("Authorization"), "Bearer test-token-not-real")

    def test_a_refusal_names_tradiers_reason(self):
        # 8 Dec 2026: a valid key whose market-data approval was withdrawn; the bare "401" hid that
        body = '{"fault":{"faultstring":"Access Token not approved","detail":{"errorcode":"keymanagement.service.access_token_not_approved"}}}'
        with self.assertRaises(AuthError) as e:
            provider(Fake(fail=(401, body))).fetch_snapshot("NDX", 45, True)
        self.assertEqual(str(e.exception), "HTTP 401: Tradier refused the key (Access Token not approved)")
        with self.assertRaises(AuthError) as e:
            provider(Fake(fail=(401, "Invalid Access Token"))).fetch_snapshot("NDX", 45, True)   # not JSON
        self.assertEqual(str(e.exception), "HTTP 401: Tradier refused the key")

    def test_quota_violation_is_a_rate_limit(self):
        with self.assertRaises(RateLimitError):
            provider(Fake(fail=(400, "Quota Violation"))).fetch_snapshot("NDX", 45, True)
        with self.assertRaises(ProviderUnavailable):
            provider(Fake(fail=(500, "oops"))).fetch_snapshot("NDX", 45, True)

    def test_never_on_github_or_in_the_hosted_build(self):
        for var in ("GITHUB_ACTIONS", "GEX_NO_LSE"):
            with mock.patch.dict(os.environ, {var: "1", "GEX_TRADIER": "1", "TRADIER_KEY": "x"}):
                self.assertIsNotNone(tradier.why_not_here())
                self.assertFalse(tradier.enabled())
                f = Fake()
                with self.assertRaises(AuthError):
                    provider(f).fetch_snapshot("NDX", 45, True)
                self.assertEqual(f.urls, [])                                  # refused before any request

    def test_off_unless_switched_on_with_a_key(self):
        with mock.patch.object(tradier, "read_key", return_value="x"):
            self.assertFalse(tradier.enabled())
            with mock.patch.dict(os.environ, {"GEX_TRADIER": "1"}):
                self.assertTrue(tradier.enabled())
        with mock.patch.dict(os.environ, {"GEX_TRADIER": "1"}), mock.patch.object(tradier, "read_key", return_value=None):
            self.assertFalse(tradier.enabled())


class Fallback(unittest.TestCase):
    def test_the_occ_estimate_when_tradier_fails(self):
        occ_snap = ChainSnapshot(underlying="NDX", source_kind=SourceKind.INDEX, spot=1.0, spot_time=None,
                                 spot_quality=Quality.DELAYED, contracts=[], source="occ+vix")
        bad = SimpleNamespace(fetch_snapshot=mock.Mock(side_effect=AuthError("no key")))
        occ = SimpleNamespace(fetch_snapshot=mock.Mock(return_value=occ_snap), label="OCC", vol_date="d")
        w = tradier.WithFallback(bad, occ)
        s = w.fetch_snapshot("NDX", 45, True)
        self.assertEqual((s.source, w.last_label, w.label), ("occ+vix", "OCC", "TRADIER"))
        self.assertIn("Tradier unavailable", s.warnings[0])
        self.assertEqual(w.vol_date, "d")                                     # other attributes from the OCC provider

    def test_tradier_when_it_works(self):
        good_snap = SimpleNamespace(source="tradier", warnings=[], spot=1.0, contracts=[])
        good = SimpleNamespace(fetch_snapshot=mock.Mock(return_value=good_snap))
        occ = SimpleNamespace(fetch_snapshot=mock.Mock(), label="OCC")
        w = tradier.WithFallback(good, occ)
        self.assertIs(w.fetch_snapshot("NDX", 45, True), good_snap)
        self.assertEqual(w.last_label, "TRADIER")
        occ.fetch_snapshot.assert_not_called()


def summary(asof, chain=None, backup=None):
    return {"asof": asof, "status": "OK", "backup": backup, "chain": chain, "ref_price": 26000.0, "underlying": "NDX",
            "regime": "POSITIVE", "net": 1e9, "zero_gamma": {"price": 25800.0}, "call_wall": {"price": 26500.0},
            "put_wall": {"price": 25500.0}, "abs_gamma": {"price": 26000.0},
            "extras": {"expected_move": {"daily_points": 300.0, "daily_iv": 0.2}}}


class StaysLocal(unittest.TestCase):
    def test_the_main_record_never_takes_a_tradier_plan(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch("gexpro.context.bias.compute", return_value={"bias": "Bullish", "confidence": "low"}):
            day = Path(tmp) / "NQ-TRADIER" / "20261207"
            day.mkdir(parents=True)
            (day / "130000_000000.json").write_text(json.dumps(summary("2026-12-07T13:00:00+00:00", "tradier")))
            w = SimpleNamespace(cfg=SimpleNamespace(market="NQ"), store=SimpleNamespace(root=Path(tmp)), key="NQ-TRADIER")
            self.assertEqual(pre_open(SimpleNamespace(workers={"NQ-TRADIER": w}), date(2026, 12, 7)), {"NQ": None})

    def test_the_archive_never_lists_a_tradier_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            day = Path(tmp) / "NQ-TRADIER" / "20261207"
            day.mkdir(parents=True)
            (day / "200000_000000.json").write_text(json.dumps(summary("2026-12-07T20:00:00+00:00", "tradier")))
            got = archive.candidates(Path(tmp) / "NQ-TRADIER", date(2026, 12, 7))
            self.assertEqual(len(got), 1)
            self.assertFalse(any(c["usable"] or c["estimate"] for c in got))


class Resp(io.BytesIO):
    """A response with headers, as urllib gives (the Fake above has none)."""
    def __init__(self, body: bytes, date: str, status: int = 200):
        super().__init__(body)
        self.headers, self.status = {"Date": date, "X-Ratelimit-Used": "3"}, status


class KeepEveryByte(unittest.TestCase):
    """notes/prompts/tradier.md "Keep every byte" (owner, 6 Dec 2026): every response saved, byte for byte."""
    def setUp(self):
        self.env = mock.patch.dict(os.environ, CLEAN, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_every_response_is_saved_byte_for_byte_without_the_key(self):
        from gexsys.providers import tradier_raw
        f = Fake()
        date_hdr = "Mon, 07 Dec 2026 16:00:00 GMT"
        opener = lambda req, timeout=None: Resp(f(req).read(), date_hdr)
        with tempfile.TemporaryDirectory() as tmp:
            store = tradier_raw.RawStore(Path(tmp))
            p = tradier.TradierProvider(token="test-token-not-real", opener=opener, clock=NOW.timestamp,
                                        limiter=SimpleNamespace(wait=lambda: None), raw=store)
            p.fetch_snapshot("NDX", 45, True)
            files = sorted(Path(tmp).rglob("*.gz"))
            self.assertEqual(len(files), len(f.urls))                       # one file per response
            self.assertTrue(all(fl.parent.parent.name == "NDX" for fl in files))
            for fl in files:
                head, body = tradier_raw.read(fl)
                self.assertNotIn("test-token-not-real", json.dumps(head))
                self.assertEqual((head["status"], head["date"]), (200, date_hdr))
                self.assertEqual(head["ratelimit"], {"X-Ratelimit-Used": "3"})
                if body is not None:
                    json.loads(body)                                       # the body exactly as sent
            self.assertNotIn(b"test-token-not-real", b"".join(fl.read_bytes() for fl in files))
            self.assertEqual(store.failed, 0)

    def test_an_identical_response_is_a_reference_not_a_copy(self):
        from gexsys.providers import tradier_raw
        with tempfile.TemporaryDirectory() as tmp:
            st = tradier_raw.RawStore(Path(tmp))
            a = st.save("SPX", "/markets/quotes", {"symbols": "SPX"}, 200, {}, b'{"x":1}', now=NOW)
            b = st.save("SPX", "/markets/quotes", {"symbols": "SPX"}, 200, {}, b'{"x":1}', now=NOW + timedelta(seconds=60))
            c = st.save("SPX", "/markets/quotes", {"symbols": "SPX"}, 200, {}, b'{"x":2}', now=NOW + timedelta(seconds=120))
            self.assertEqual(tradier_raw.read(a)[1], b'{"x":1}')
            hb, bb = tradier_raw.read(b)
            self.assertEqual((hb["same_as"], bb), (a.name, None))
            self.assertEqual(tradier_raw.read(c)[1], b'{"x":2}')

    def test_a_refused_response_is_saved_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            from gexsys.providers import tradier_raw
            p = tradier.TradierProvider(token="test-token-not-real", opener=Fake(fail=(400, "Quota Violation")),
                                        clock=NOW.timestamp, limiter=SimpleNamespace(wait=lambda: None),
                                        raw=tradier_raw.RawStore(Path(tmp)))
            with self.assertRaises(RateLimitError):
                p.fetch_snapshot("NDX", 45, True)
            (fl,) = Path(tmp).rglob("*.gz")
            head, body = tradier_raw.read(fl)
            self.assertEqual((head["status"], body), (400, b"Quota Violation"))

    def test_a_corrupt_file_is_caught_on_read(self):
        import gzip
        from gexsys.providers import tradier_raw
        with tempfile.TemporaryDirectory() as tmp:
            fl = tradier_raw.RawStore(Path(tmp)).save("SPX", "/markets/quotes", {}, 200, {}, b'{"x":1}', now=NOW)
            head, _, body = gzip.decompress(fl.read_bytes()).partition(b"\n")
            fl.write_bytes(gzip.compress(head + b"\n" + b'{"x":9}'))
            with self.assertRaises(ValueError):
                tradier_raw.read(fl)

    def test_a_save_that_fails_never_breaks_the_fetch(self):
        from gexsys.providers import tradier_raw
        st = tradier_raw.RawStore(Path("Z:/no/such/drive/really"))
        with mock.patch("gexsys.atomic.write_bytes", side_effect=OSError("disk full")):
            self.assertIsNone(st.save("SPX", "/markets/quotes", {}, 200, {}, b"{}", now=NOW))
        self.assertEqual((st.failed, st.saved), (1, 0))

    def test_quote_age_uses_the_servers_clock(self):
        """V3: a PC clock 10 minutes fast must not make live quotes look stale."""
        f = Fake(age_s=5)
        srv = "Mon, 07 Dec 2026 16:00:00 GMT"                               # NOW, the time the quotes were served
        opener = lambda req, timeout=None: Resp(f(req).read(), srv)
        pc_fast = (NOW + timedelta(minutes=10)).timestamp
        p = tradier.TradierProvider(token="test-token-not-real", opener=opener, clock=pc_fast,
                                    limiter=SimpleNamespace(wait=lambda: None))
        s = p.fetch_snapshot("NDX", 45, True)
        self.assertEqual(s.spot_quality, Quality.REALTIME)
        self.assertAlmostEqual(p.clock_offset_s, -600.0)


FAR = "2026-12-21"                                                    # 14 days out: the far tier


class TierFake(Fake):
    """Fake with a near (0 DTE) and a far expiry; each chain row carries the expiration it was asked for."""
    def __call__(self, req, timeout=None):
        url = req.full_url
        if "/expirations" in url:
            self.urls.append(url)
            return Resp(json.dumps({"expirations": {"date": [EXP, FAR]}}).encode(), "Mon, 07 Dec 2026 16:00:00 GMT")
        body = json.loads(super().__call__(req, timeout).read())
        if "/chains" in url and f"expiration={FAR}" in url:
            for o in body["options"]["option"]:
                o["expiration_date"] = FAR
        r = Resp(json.dumps(body).encode(), "Mon, 07 Dec 2026 16:00:00 GMT")
        r.headers.update({"X-Ratelimit-Allowed": "120", "X-Ratelimit-Available": "101"})
        return r


class Tiers(unittest.TestCase):
    """notes/prompts/tradier.md step 3: 0-7 DTE every refresh, later expiries every 5 min, expirations once a day."""
    def setUp(self):
        self.env = mock.patch.dict(os.environ, CLEAN, clear=True)
        self.env.start()
        self.t = [NOW.timestamp()]
        self.f = TierFake()
        self.p = tradier.TradierProvider(token="test-token-not-real", opener=self.f, clock=lambda: self.t[0],
                                         limiter=SimpleNamespace(wait=lambda: None))

    def tearDown(self):
        self.env.stop()

    def count(self, part):
        return sum(part in u for u in self.f.urls)

    def test_far_expiries_are_reused_for_five_minutes_and_near_ones_never(self):
        self.p.fetch_snapshot("NDX", 45, True)
        self.assertEqual((self.count(f"symbol=NDX&expiration={EXP}"), self.count(f"symbol=NDX&expiration={FAR}")), (1, 1))
        self.t[0] += 60
        s = self.p.fetch_snapshot("NDX", 45, True)
        self.assertEqual((self.count(f"symbol=NDX&expiration={EXP}"), self.count(f"symbol=NDX&expiration={FAR}")), (2, 1))
        self.assertEqual(self.count("/expirations?symbol=NDX"), 1)          # once a day
        self.assertTrue(any(c.expiration.date().isoformat() == FAR for c in s.contracts if c.root == "NDXP"))
        self.assertTrue(any("later expiries as of 11:00:00 AM ET" in w for w in s.warnings))
        self.t[0] += tradier.FAR_S - 60                                     # 5 min after the far batch: refetched
        s = self.p.fetch_snapshot("NDX", 45, True)
        self.assertEqual(self.count(f"symbol=NDX&expiration={FAR}"), 2)
        self.assertFalse(any("later expiries as of" in w for w in s.warnings))

    def test_many_later_expiries_come_round_a_few_on_each_pass(self):
        # 14 of them, a pass a minute: 3 a pass, none ever 5 minutes old, never all at once again (23 Dec 2026: 28 chains
        # on every fifth pass made it 30-50 s long)
        first = datetime.fromtimestamp(self.t[0], timezone.utc).date() + timedelta(days=tradier.NEAR_DTE + 1)
        days = [(first + timedelta(days=n)).isoformat() for n in range(14)]
        self.p.expirations = lambda sym, now=None: [EXP] + days if sym == "NDX" else [EXP]
        asked = []
        for i in range(12):
            n = len(self.f.urls)
            self.p.fetch_snapshot("NDX", 45, True)
            asked.append(sum("symbol=NDX&expiration=" in u and EXP not in u for u in self.f.urls[n:]))
            oldest = min(at for at, _ in self.p._far.values())
            self.assertLess(self.t[0] - oldest.timestamp(), tradier.FAR_S)
            self.t[0] += 60
        self.assertEqual(asked[0], 14)
        self.assertEqual(asked[1:], [3] * 11)
        self.t[0] += 1800                                                   # after a gap every one is asked again
        n = len(self.f.urls)
        self.p.fetch_snapshot("NDX", 45, True)
        self.assertEqual(sum("symbol=NDX&expiration=" in u and EXP not in u for u in self.f.urls[n:]), 14)

    def test_new_open_interest_is_followed_by_whole_passes_until_none_changes(self):
        """24 Dec 2026, 6:30:01 AM ET: many expiries came with the new day's open interest, some with the old, and that
        mix would have stood until 7:00."""
        self.t[0] = datetime(2026, 12, 7, 11, 0, 1, tzinfo=timezone.utc).timestamp()                   # 6:00:01 AM ET
        oi = {EXP: 100, FAR: 100}
        real = self.p._contract
        self.p._contract = lambda o, sym, mult: (c := real(o, sym, mult)) and c.but(open_interest=float(oi[o["expiration_date"]]))
        far = lambda: self.count(f"symbol=NDX&expiration={FAR}")
        def go(s):
            self.t[0] += s
            snap = self.p.fetch_snapshot("NDX", 45, True)
            now = datetime.fromtimestamp(self.t[0], timezone.utc)
            return self.p.oi_coming, self.p.refresh_s(now), any("open interest changed" in w for w in snap.warnings), far()
        self.assertEqual(go(0), (False, None, False, 1))                       # nothing to compare with yet
        oi[EXP] = 140                                                          # 6:30: the near expiry is new, the later one is not
        self.assertEqual(go(1800), (True, tradier.OI_AGAIN_S, True, 2))
        oi[FAR] = 150
        self.assertEqual(go(60), (True, tradier.OI_AGAIN_S, True, 3))          # the later one too, though its batch is a minute old
        self.assertEqual(go(60), (False, None, False, 4))                      # all whole now: back to the usual cadence
        self.assertEqual(go(60), (False, None, False, 4))
        self.assertTrue(tradier.WithFallback(SimpleNamespace(oi_coming=True), SimpleNamespace()).oi_coming)

    def test_open_interest_never_changes_the_cadence_of_the_session(self):
        self.p.fetch_snapshot("NDX", 45, True)
        self.p._oi = {k: {s: 1.0 for s in v} for k, v in self.p._oi.items()}
        self.t[0] += 60
        self.p.fetch_snapshot("NDX", 45, True)
        self.assertFalse(self.p.oi_coming)
        self.assertEqual(self.p.refresh_s(NOW), tradier.TIER_RTH_S)

    def test_the_expirations_list_is_asked_again_the_next_day(self):
        self.p.fetch_snapshot("NDX", 45, True)
        self.t[0] += 86400
        self.p.fetch_snapshot("NDX", 45, True)
        self.assertEqual(self.count("/expirations?symbol=NDX"), 2)

    def test_health_shows_each_tiers_time_and_the_rate_limit_headroom(self):
        self.p.fetch_snapshot("NDX", 45, True)
        self.t[0] += 60
        self.p.fetch_snapshot("NDX", 45, True)
        row = self.p.health_row()
        t = row["tiers"]["NDX"]
        self.assertEqual((t["near_at"], t["far_at"], t["near_n"], t["far_n"]), ("11:01:00 AM", "11:00:00 AM", 1, 1))
        self.assertEqual(t["age_s"]["near"], 5.0)                           # quotes 5 s old at the server's clock
        self.assertEqual(row["ratelimit"], {"allowed": "120", "available": "101", "used": "3"})
        self.assertIn("101 of 120 a minute left", row["detail"])

    def test_the_worker_refreshes_every_minute_in_the_session_only_while_tradier_answers(self):
        self.assertEqual(self.p.refresh_s(NOW), tradier.TIER_RTH_S)
        self.assertIsNone(self.p.refresh_s(datetime(2026, 12, 6, 16, 0, tzinfo=timezone.utc)))   # Sunday
        both = tradier.WithFallback(self.p, SimpleNamespace())
        self.assertEqual(both.refresh_s(NOW), 60)
        self.p.last_error = "HTTP 502 from Tradier"
        self.assertEqual(both.refresh_s(NOW), tradier.RETRY_S)              # failing: asked again in a minute, not five
        self.p.refused = True
        self.assertIsNone(both.refresh_s(NOW))                              # a refused key: the config's cadence

    def test_a_retry_every_minute_never_asks_the_backup_more_than_every_five(self):
        """22 Dec 2026: one failure left the estimate up for 5 minutes; a retry a minute must not fetch it 5 times."""
        t, asked, down = [1000.0], [], [True]

        def snap(warnings):
            return ChainSnapshot(underlying="NDX", source_kind=None, spot=1.0, spot_time=None, spot_quality=None, contracts=[],
                                 source="x", fetched_at=NOW, warnings=warnings)

        def primary(*a):
            if down[0]:
                raise ProviderError("HTTP 502 from Tradier")
            return snap([])

        def backup(*a):
            asked.append(t[0])
            return snap(["its own warning"])
        both = tradier.WithFallback(SimpleNamespace(fetch_snapshot=primary),
                                    SimpleNamespace(fetch_snapshot=backup, label="OCC"), clock=lambda: t[0])
        for i in range(11):
            t[0] = 1000.0 + 61 * i
            s = both.fetch_snapshot("NDX")
            self.assertEqual(s.warnings, ["Tradier unavailable (HTTP 502 from Tradier): the OCC estimate is used for this "
                                          "calculation", "its own warning"])          # never piled up
            self.assertEqual(both.last_label, "OCC")
        self.assertEqual(asked, [1000.0, 1305.0, 1610.0])
        down[0] = False
        self.assertEqual((both.fetch_snapshot("NDX").warnings, both.last_label), ([], "TRADIER"))
        down[0] = True
        t[0] += 61
        both.fetch_snapshot("NDX")
        self.assertEqual(asked[3:], [t[0]])                                 # not the backup from before Tradier's pass

    def test_the_worker_takes_the_providers_cadence(self):
        from tests.test_integration import synth_cfg
        from gexsys.service import MarketWorker
        import time
        with tempfile.TemporaryDirectory() as tmp:
            w = MarketWorker(synth_cfg(tmp, refresh={"rth_seconds": 300, "eth_seconds": 900, "closed_seconds": 3600}))
            sat = datetime(2026, 11, 21, 17, 0, tzinfo=timezone.utc)        # Saturday: no paste slot nearby
            w.provider.refresh_s = lambda now: 45
            t0 = time.time()
            w.step(sat)
            self.assertAlmostEqual(w.next_run - t0, 45, delta=5)
            w.provider.refresh_s = lambda now: None
            t0 = time.time()
            w.step(sat)
            self.assertAlmostEqual(w.next_run - t0, 3600, delta=5)
            # counted from the start of the pass: a slow answer does not push the next one back
            whole = w.provider.fetch_snapshot
            w.provider.fetch_snapshot = lambda *a: (time.sleep(2), whole(*a))[1]
            w.provider.refresh_s = lambda now: 45
            t0 = time.time()
            w.step(sat)
            self.assertGreater(time.time() - t0, 2)
            self.assertAlmostEqual(w.next_run - t0, 45, delta=1)
            # a paste's own calculation starts at its time; the open's 40 s later, when NDX options have opened
            w.provider.fetch_snapshot, w.provider.refresh_s = whole, lambda now: None
            for at, wait in ((datetime(2026, 11, 23, 14, 25, tzinfo=timezone.utc), 5 * 60 + 40),
                             (datetime(2026, 11, 23, 14, 56, tzinfo=timezone.utc), 4 * 60 + 1)):
                t0 = time.time()
                w.step(at)
                self.assertAlmostEqual(w.next_run - t0, wait, delta=1)
            # 28 Dec 2026: the pass of 9:00:01 with the night's pace of 30 minutes was back at 9:30:01, on quotes from before the bell
            w.cfg.refresh.eth_seconds = 1800
            utc = lambda d, h, m, s: datetime(2026, 12, d, h, m, s, tzinfo=timezone.utc)
            for at, wait in ((utc(28, 14, 0, 1), 30 * 60 + 39),              # 9:00:01 ET: at 9:30:40
                             (utc(28, 13, 30, 1), 30 * 60),                  # 8:30:01: as ever
                             (utc(28, 14, 30, 10), 30),                      # started in those 40 seconds: again when they are over
                             (utc(28, 14, 30, 40), 300),                     # the first one of the session: from here on its own pace
                             (utc(25, 14, 0, 1), 3600)):                     # a holiday has no bell
                t0 = time.time()
                w.step(at)
                self.assertAlmostEqual(w.next_run - t0, wait, delta=1, msg=at.isoformat())


class LateFake(Fake):
    """The 3:59:57 PM ET pass of 7 Dec 2026: QQQ's 0DTE chain answered at 4:00:19 PM ET, after its 4:00 PM expiry."""
    def __call__(self, req, timeout=None):
        body = super().__call__(req, timeout).read()
        late = "/chains" in req.full_url and "symbol=QQQ" in req.full_url
        return Resp(body, "Mon, 07 Dec 2026 21:00:19 GMT" if late else "Mon, 07 Dec 2026 20:59:58 GMT")


class ExpiredChain(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, CLEAN, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_a_chain_that_arrives_after_its_expiry_is_never_priced(self):
        at = datetime(2026, 12, 7, 20, 59, 57, tzinfo=timezone.utc)
        p = tradier.TradierProvider(token="test-token-not-real", opener=LateFake(), clock=at.timestamp,
                                    limiter=SimpleNamespace(wait=lambda: None))
        s = p.fetch_snapshot("NDX", 45, True)
        self.assertEqual(sorted(c.root for c in s.contracts), ["NDXP", "NDXP"])   # NDX's chain came at 3:59:58 PM
        self.assertIn("1 QQQ contract left out: the chain arrived after the expiry", s.warnings)
        self.assertFalse(any("NDX contracts left out" in w for w in s.warnings))


class OneRateBudget(unittest.TestCase):
    def test_every_provider_shares_one_limiter_under_the_keys_limit(self):
        a, b = tradier.TradierProvider(token="x"), tradier.TradierProvider(token="y")
        self.assertIs(a.limiter, b.limiter)
        from gexsys.providers.base import RateLimiter
        t, sent = [0.0], []
        lim = RateLimiter(tradier.RATE_PER_MIN, clock=lambda: t[0], sleep=lambda d: t.__setitem__(0, t[0] + d), burst=tradier.BURST)
        for _ in range(400):
            lim.wait()
            sent.append(t[0])
        worst = max(sum(1 for x in sent if s <= x < s + 60) for s in sent)
        self.assertLessEqual(worst, 115)                                    # 80 a minute + the burst, under 120
        self.assertGreaterEqual(sum(x == 0.0 for x in sent), 35)            # a pass of both markets hardly waits


class Dropped(unittest.TestCase):
    """13 Dec 2026: one connection reset right after the PC woke left QQQ and SPY out of a pass; a call with no answer
    is now tried again after 1 s and 3 s (tradier.RETRY_WAIT_S). An HTTP error is an answer and is not, except a gateway
    error (502/503/504: on 7 Dec 2026 two 504s cost QQQ in one pass and ES its levels in another)."""
    def flaky(self, fails, match="symbol=QQQ"):
        fake, left = Fake(), {"n": fails}
        def opener(req, timeout=None):
            if match in req.full_url and left["n"] > 0:
                left["n"] -= 1
                fake.urls.append(req.full_url)
                raise urllib.error.URLError(ConnectionResetError(10054, "An existing connection was forcibly closed"))
            return fake(req, timeout)
        p = provider(opener)
        waits = []
        p.sleep = waits.append
        return p, fake, waits

    def test_one_dropped_connection_is_tried_again_and_the_etf_stays(self):
        with mock.patch.dict(os.environ, CLEAN, clear=True):
            p, fake, waits = self.flaky(1)
            s = p.fetch_snapshot("NDX", 45, True)
        self.assertFalse(any("options not used" in w for w in s.warnings), s.warnings)
        self.assertTrue(any(c.root == "QQQ" for c in s.contracts))
        self.assertEqual(waits, [1.0])

    def test_three_dropped_tries_give_up_with_the_cause(self):
        with mock.patch.dict(os.environ, CLEAN, clear=True):
            p, fake, waits = self.flaky(3)
            s = p.fetch_snapshot("NDX", 45, True)
        w = next(w for w in s.warnings if "QQQ options not used" in w)
        self.assertIn("forcibly closed", w)
        self.assertIn("tried 3 times", w)
        self.assertEqual(waits, [1.0, 3.0])

    def test_a_gateway_error_is_tried_again(self):
        fake, left = Fake(), {"n": 1}
        def opener(req, timeout=None):
            if "symbol=NDX" in req.full_url and "/chains" in req.full_url and left["n"] > 0:
                left["n"] -= 1
                raise urllib.error.HTTPError(req.full_url, 504, "Gateway Time-out", {}, io.BytesIO(b"<!DOCTYPE html>"))
            return fake(req, timeout)
        with mock.patch.dict(os.environ, CLEAN, clear=True):
            p = provider(opener)
            waits = []
            p.sleep = waits.append
            s = p.fetch_snapshot("NDX", 45, True)
        self.assertTrue(any(c.root.startswith("NDX") for c in s.contracts))
        self.assertEqual(waits, [1.0])

    def test_a_gateway_error_every_time_gives_up_and_says_so(self):
        def opener(req, timeout=None):
            if "/chains" in req.full_url:
                raise urllib.error.HTTPError(req.full_url, 504, "Gateway Time-out", {}, io.BytesIO(b"<!DOCTYPE html>"))
            return Fake()(req, timeout)
        with mock.patch.dict(os.environ, CLEAN, clear=True):
            p = provider(opener)
            p.sleep = lambda s: None
            with self.assertRaises(tradier.ProviderUnavailable) as e:
                p.fetch_snapshot("NDX", 45, True)
        self.assertIn("HTTP 504 from Tradier (tried 3 times)", str(e.exception))

    def test_a_caller_that_counts_its_own_tries_gets_one_call(self):
        # the trade tape (gexpro/tradier_tape.py) tries a contract 3 times itself: 3 x 3 calls was 9 (CI, 13 Dec 2026)
        calls = []
        def opener(req, timeout=None):
            calls.append(req.full_url)
            raise urllib.error.HTTPError(req.full_url, 502, "Bad Gateway", {}, io.BytesIO(b"bad gateway"))
        with mock.patch.dict(os.environ, CLEAN, clear=True):
            p = provider(opener)
            p.retry_wait_s = ()
            p.sleep = lambda s: self.fail("no wait without a retry")
            with self.assertRaises(tradier.ProviderUnavailable) as e:
                p._get("/markets/quotes", symbols="NDX")
        self.assertEqual(len(calls), 1)
        self.assertEqual(str(e.exception), "HTTP 502 from Tradier")

    def test_a_question_that_took_a_minute_is_not_asked_again(self):
        # each try with the seconds it takes; after five minutes the PC slept, and its connection was dead when it woke up
        for takes, tries in (((.1, .1, .1), 3), ((20, 20, 20), 3), ((30.5, 30.5, 1), 2), ((120, 1, 1), 1), ((3 * 3600, .1, .1), 3)):
            now, asked = [5000.0], []
            def opener(req, timeout=None):
                now[0] += takes[len(asked)]
                asked.append(req.full_url)
                raise TimeoutError("the answer was not complete")
            with self.subTest(takes), mock.patch.dict(os.environ, CLEAN, clear=True), mock.patch.object(tradier, "monotonic", lambda: now[0]):
                p = provider(opener)
                p.sleep = lambda s: None
                with self.assertRaisesRegex(tradier.ProviderUnavailable, "was not complete"):
                    p._get("/markets/quotes", symbols="NDX")
                self.assertEqual(len(asked), tries)

    def test_an_http_error_is_not_tried_again(self):
        with mock.patch.dict(os.environ, CLEAN, clear=True):
            p = provider(Fake(fail=(401, '{"fault": {"faultstring": "Invalid Access Token"}}')))
            p.sleep = lambda s: self.fail("an HTTP error must not be tried again")
            with self.assertRaises(tradier.AuthError):
                p.fetch_snapshot("NDX", 45, True)
        self.assertEqual(p.calls, 1)


class StrongKey(unittest.TestCase):
    """21 Dec 2026 (owner: "make sure tradier api key/code is strong"): the key file as Windows editors write it, a key
    that can never reach a message, one more try after a one-off refusal, and a rate limit waited out."""
    KEY = "test-token-not-real"

    def setUp(self):
        self.env = mock.patch.dict(os.environ, CLEAN, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_the_file_is_read_however_windows_saved_it(self):
        from gexsys.providers import base
        for raw in (self.KEY, f"\ufeff{self.KEY}\r\n", f"\n  {self.KEY}  \nsecond line", f'"{self.KEY}"', f"Bearer {self.KEY}\n",
                    self.KEY.encode("utf-8-sig"), self.KEY.encode("utf-16"), b"\xef\xbb\xbf" + self.KEY.encode() + b"\r\n"):
            self.assertEqual(base.clean_key(raw), self.KEY, repr(raw))
        for raw in ("", b"", "two words", "caf\u00e9", b"\x00\x01", "a\x00b", b"\xff\xfe"):
            self.assertIsNone(base.clean_key(raw), repr(raw))

    def test_the_file_and_the_variable(self):
        from pathlib import Path
        from gexsys.providers import tradier
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(Path, "home", return_value=Path(tmp)):
            self.assertIsNone(tradier.read_key())
            (Path(tmp) / ".tradier_key").write_bytes(self.KEY.encode("utf-16"))         # PowerShell 5: "key" > .tradier_key
            self.assertEqual(tradier.read_key(), self.KEY)
            with mock.patch.dict(os.environ, {"TRADIER_KEY": "from-the-env "}):
                self.assertEqual(tradier.read_key(), "from-the-env")

    def test_no_error_can_quote_the_key(self):
        def op(req, timeout=None):
            raise ValueError(f"Invalid header value {req.get_header('Authorization')!r}")
        with self.assertRaises(ProviderError) as e:
            provider(op)._get("/markets/quotes", symbols="NDX")
        self.assertNotIn(self.KEY, str(e.exception))
        self.assertIn("[key]", str(e.exception))

    def answers(self, *errors):
        """A provider whose next calls fail as given, then answer; (provider, the waits it took)."""
        f, left, slept = Fake(), list(errors), []

        def op(req, timeout=None):
            x = left.pop(0) if left else None
            if x is not None:
                raise x
            return f(req, timeout)
        p = provider(op)
        p.sleep = slept.append
        return p, left, slept

    @staticmethod
    def http(code, body="", headers=None):
        return urllib.error.HTTPError("https://api.tradier.com/v1/markets/quotes", code, "x", headers or {}, io.BytesIO(body.encode()))

    def test_a_refusal_right_after_an_accepted_call_is_asked_once_more(self):
        p, left, slept = self.answers(None, self.http(401))
        p._get("/markets/quotes", symbols="NDX")
        p._get("/markets/quotes", symbols="NDX")
        self.assertEqual(slept, [3.0])
        left += [self.http(401), self.http(401)]                                  # it stands: refused, and said
        with self.assertRaises(AuthError):
            p._get("/markets/quotes", symbols="NDX")
        p, _, slept = self.answers(self.http(401))                                # the first answer ever is final
        with self.assertRaises(AuthError):
            p._get("/markets/quotes", symbols="NDX")
        self.assertEqual(slept, [])

    def test_a_rate_limit_that_says_when_it_ends_is_waited_out_once(self):
        from gexsys.providers.base import RateLimitError
        end = {"X-Ratelimit-Expiry": str(MS(NOW + timedelta(seconds=20)))}
        p, _, slept = self.answers(self.http(400, "Quota Violation", end))
        p._get("/markets/quotes", symbols="NDX")
        self.assertEqual(slept, [21.0])
        for heads in ({}, {"X-Ratelimit-Expiry": str(MS(NOW + timedelta(hours=1)))}, {"X-Ratelimit-Expiry": "soon"}):
            p, _, slept = self.answers(self.http(429, "", heads))
            with self.assertRaises(RateLimitError):
                p._get("/markets/quotes", symbols="NDX")
            self.assertEqual(slept, [], heads)

    def test_an_answer_cut_off_part_way_is_tried_again(self):
        import http.client
        p, _, slept = self.answers(http.client.IncompleteRead(b"{"))
        p._get("/markets/quotes", symbols="NDX")
        self.assertEqual(slept, [1.0])
        p = provider(lambda req, timeout=None: io.BytesIO(b"<html>bad gateway</html>"))
        p.sleep = lambda s: None
        with self.assertRaisesRegex(ProviderError, r"the answer is not JSON \(tried 3 times\)"):
            p._get("/markets/quotes", symbols="NDX")


class AskedTogether(unittest.TestCase):
    """24 Dec 2026: a market's chains were asked for one after another, 14 to 18 s of the 22 between a price and its levels."""
    DAYS = [f"2026-12-{d:02d}" for d in range(7, 15)]

    def run_with(self, at_once, fail=None):
        import threading
        import time
        lock, st = threading.Lock(), {"now": 0, "most": 0, "asked": []}

        class Answer(io.BytesIO):
            status = 200

        def opener(req, timeout=None):
            d = req.full_url.split("expiration=")[1][:10]
            with lock:
                st["now"] += 1
                st["most"] = max(st["most"], st["now"])
                st["asked"].append(d)
            time.sleep(0.004 * (15 - int(d[-2:])))                          # the first asked for answers last
            with lock:
                st["now"] -= 1
            if d == fail:
                raise urllib.error.HTTPError(req.full_url, 500, "x", {}, io.BytesIO(b""))
            a = Answer(json.dumps({"options": {"option": [dict(opt("NDX", "NDXP", "call", 26000.0, 150.0, 152.0), expiration_date=d,
                                                               symbol=d)]}}).encode())
            a.headers = {"Date": f"Mon, 07 Dec 2026 16:00:{int(d[-2:]):02d} GMT"}
            return a
        p = provider(opener)
        p.at_once, p.expirations = at_once, lambda sym, at=None: self.DAYS
        with mock.patch.dict(os.environ, CLEAN, clear=True):
            return p, st, p._chain("NDX", 100, NOW, 45, True, 26000.0)

    def test_the_same_rows_in_the_same_order_each_with_its_own_server_time(self):
        _, one, want = self.run_with(1)
        p, st, got = self.run_with(3)
        self.assertEqual((one["most"], st["most"], sorted(st["asked"])), (1, 3, self.DAYS))
        self.assertEqual([c.symbol for c, _, _ in got], self.DAYS)
        self.assertEqual([(c, bid, at) for c, bid, at in got], want)
        self.assertEqual([at.second for _, _, at in got], list(range(7, 15)))
        self.assertEqual(p.tiers["NDX"]["near_n"], 8)

    def test_one_that_fails_ends_the_pass_as_before(self):
        for n in (1, 3):
            with self.subTest(at_once=n), self.assertRaises(ProviderUnavailable):
                self.run_with(n, fail="2026-12-08")

    def test_only_the_real_connection_asks_together(self):
        self.assertEqual((tradier.TradierProvider(token="x").at_once, provider(Fake()).at_once), (tradier.AT_ONCE, 1))


class OneLaterExpiryUnanswered(unittest.TestCase):
    def test_its_last_batch_stands_for_ten_minutes_then_the_chain_is_unavailable(self):
        from gexsys.providers import tradier
        now, down = [NOW], [False]
        p = provider(Fake())
        p.expirations = lambda sym, at=None: ["2026-12-07", "2026-12-30"]
        row = lambda d: (SimpleNamespace(expiration=datetime(2026, 12, 30, 21, tzinfo=timezone.utc)), None, now[0])

        def rows(sym, d, mult, at, asked=None):
            if down[0] and d == "2026-12-30":
                raise tradier.ProviderUnavailable("HTTP 502 from Tradier")
            return [row(d)]
        p._chain_rows = rows
        ask = lambda: p._chain("NDX", 100, now[0], 45, True, 26000.0)
        ask()
        down[0] = True
        now[0] = NOW + timedelta(seconds=400)
        self.assertEqual(len(ask()), 2)
        self.assertEqual(p.tiers["NDX"]["far_at"], NOW)                           # its own time, never the pass's
        now[0] = NOW + timedelta(seconds=601)
        with self.assertRaises(tradier.ProviderUnavailable):
            ask()
