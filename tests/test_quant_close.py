"""Level odds' "Closes beyond" (gexsys/quant/close_odds.py) and the two registered tests (gexsys/quant/trials.py), both written in
studies/quant/v17.json. Every chain here is made up: a price from a volatility, a bid and an ask around it."""
import json
import math
import random
import shutil
import subprocess
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from gexpro import quant
from gexpro.quant import QuantComponent
from gexsys import marketcal, parity, why as levels_why
from gexsys.models import OptionContract, OptionType
from gexsys.quant import close_odds as co, day, odds, stats, trials

ROOT = Path(__file__).resolve().parent.parent
D = date(2026, 12, 16)                                   # a Wednesday, a full session
OPEN, CLOSE = marketcal.rth_open_dt(D), marketcal.rth_close_dt(D)
F = 20000.0


def quotes(vol, t, f=F, half=0.02, step=10, reach=800, strikes=None):
    """A put below the forward and a call from it up at every strike: Black-76 at vol(strike), `half` a point each side."""
    out = []
    for k in strikes or [f - reach + i * step for i in range(int(2 * reach / step) + 1)]:
        px = parity.black_price(f, k, t, 1.0, vol(k), k >= f)
        out.append((k, k >= f, px - half, px + half, t))
    return out


def made(vol, move=0.01, base=0.2, **kw):
    """(curve, years left) with a one-sigma move of `move` at the volatility `base`."""
    t = (move / base) ** 2
    return co.curve(quotes(vol, t, **kw), F, 1.0, t), t


class Formula(unittest.TestCase):
    def test_a_flat_smile_gives_the_one_volatilitys_chance(self):
        c, _ = made(lambda k: 0.2)
        s = 0.01
        for z in (-1, 0, 1):                              # K where d2 = -z: 84.13%, 50%, 15.87% by the normal table
            k = F * math.exp(z * s - s * s / 2)
            p, why = co.above(c, k)
            self.assertIsNone(why)
            self.assertAlmostEqual(p, {-1: 0.8413447, 0: 0.5, 1: 0.1586553}[z], places=4)
            self.assertAlmostEqual(p, co.flat(F, k, s), places=4)

    def test_a_straight_skew_gives_the_closed_form(self):
        """At K = F with F sqrt(T) sigma' = -0.05: N(-0.005) + 0.05 n(0.005) = 0.498005 + 0.019947 = 0.517952."""
        t = (0.01 / 0.2) ** 2
        b = -0.05 / (F * math.sqrt(t))                    # a point of index lower, 0.005 volatility points more
        c, _ = made(lambda k: 0.2 + b * (k - F))
        self.assertAlmostEqual(co.above(c, F)[0], 0.517952, places=4)
        for k in (F - 200, F - 105, F + 95, F + 200):
            v = 0.2 + b * (k - F)
            d2 = math.log(F / k) / (v * math.sqrt(t)) - v * math.sqrt(t) / 2
            want = stats.ncdf(d2) - F * stats.npdf(d2 + v * math.sqrt(t)) * math.sqrt(t) * b
            self.assertAlmostEqual(co.above(c, k)[0], want, places=4)
        # the usual skew: a close half a move below is priced under the one volatility's chance
        k = F - 100
        self.assertLess(1 - co.above(c, k)[0], 1 - co.flat(F, k, 0.01))

    def test_the_chance_is_the_fall_of_the_call_price(self):
        """On a curved smile, against the same volatilities' own call prices 1 point apart (the window averages the curve a little)."""
        def vol(k):
            z = math.log(k / F) / 0.01
            return 0.2 * (1 - 0.05 * z + 0.02 * z * z)
        c, t = made(vol)
        for k in (F - 150, F - 80, F, F + 80, F + 150):
            call = [parity.black_price(F, x, t, 1.0, vol(x), True) for x in (k - 0.5, k + 0.5)]
            self.assertAlmostEqual(co.above(c, k)[0], call[0] - call[1], delta=0.003)

    def test_noise_in_the_quotes_moves_a_chance_little_and_never_lets_it_rise(self):
        rng = random.Random(4)
        t = (0.01 / 0.2) ** 2
        for _ in range(20):
            q = [(k, call, b + e, a + e, tq) for k, call, b, a, tq in quotes(lambda k: 0.2, t, half=0.3) for e in [rng.uniform(-0.3, 0.3)]]
            c = co.curve(q, F, 1.0, t)
            got = [co.above(c, F * math.exp(z * 0.01))[0] for z in (-1, -0.5, 0, 0.5, 1)]
            self.assertTrue(all(g is not None and abs(g - co.flat(F, F * math.exp(z * 0.01), 0.01)) < 0.03
                                for g, z in zip(got, (-1, -0.5, 0, 0.5, 1))), got)
            self.assertEqual(got, sorted(got, reverse=True))


class NoNumber(unittest.TestCase):
    def test_past_the_last_quoted_strike(self):
        c, _ = made(lambda k: 0.2, reach=300)
        self.assertEqual(co.above(c, F + 400), (None, co.PAST))
        self.assertEqual(co.above(c, F - 300), (None, co.PAST))

    def test_strikes_too_far_apart_for_the_move_left(self):
        """Strikes 50 points apart: the second one from a level midway is 75 off, which is 1.5 moves of 50 points and no less."""
        for move, ok in ((0.00252, True), (0.00248, False)):
            c, _ = made(lambda k: 0.2, move=move, step=50, half=0.0005)
            self.assertEqual(co.above(c, F + 25)[1], None if ok else co.APART)

    def test_wide_quotes(self):
        """Strikes 25 and 75 off on each side: their slope takes the price's error x 1 / sqrt(2 x 25^2 + 2 x 75^2) = 0.0089. Half a
        spread of 6 points, uniform, is 3.46: two standard errors are 6.2 points of chance; of 4 points, 4.1 and a little more (an option 75
        points off says less about its volatility)."""
        for half, why in ((6.0, co.WIDE), (4.0, None)):
            c, _ = made(lambda k: 0.2, half=half, step=50)
            self.assertEqual(co.above(c, F + 25)[1], why)
        self.assertAlmostEqual(co._above(c, F + 25)[1], 0.043, delta=0.002)

    def test_quotes_that_contradict_each_other(self):
        """Volatility that climbs as steeply as this makes a higher call dearer than a lower one: no chance can say that."""
        t = (0.01 / 0.2) ** 2
        c, _ = made(lambda k: max(0.02, 0.2 + 1.6 * (k - F) / (F * math.sqrt(t))), reach=100)
        p, why = co.above(c, F + 50)
        self.assertEqual((p, why), (None, co.CLASH))

    def test_the_chance_is_held_against_both_neighbours(self):
        """No higher than a window lower, no lower than a window higher, but for what bid and ask leave open at both places (0.01 each)."""
        for lower, upper, why in ((.55, .45, None), (.485, .515, None), (.475, .45, co.CLASH), (.55, .525, co.CLASH), (None, .45, None), (.55, None, None)):
            at = {90.0: (lower, .01, 10.0, None), 100.0: (.5, .01, 10.0, None), 110.0: (upper, .01, 10.0, None)}
            with mock.patch.object(co, "_above", lambda c, k: at[k]):
                self.assertEqual(co.above(None, 100.0), (None if why else .5, why), (lower, upper))

    def test_a_step_of_the_price_grid_is_no_contradiction(self):
        """Far out, quotes in 10-cent steps let the chance rise a little from one strike to a higher one. That is inside what bid and ask
        leave open: the chance stands. In a chain bent so far that it says more than 100 percent, by more than they leave, it does not."""
        f, move = 7000.0, 0.006
        t = (move / 0.2) ** 2

        def chain(skew, tick):
            vol = lambda k: max(0.05, 0.2 * (1 + skew * math.log(k / f) / move + 0.03 * (math.log(k / f) / move) ** 2))
            at = lambda px: round(math.floor(px / tick + 1e-9) * tick, 2)
            return co.curve([(k, call, at(b), at(b) + tick, tq) for k, call, b, _, tq in quotes(vol, t, f=f, half=0.0, step=5, reach=250) if at(b) > 0], f, 1.0, t)
        c = chain(-0.05, 0.1)
        p, left, w, _ = co._above(c, 6835.0)
        higher, room, *_ = co._above(c, 6835.0 + w)
        self.assertTrue(p < higher < p + left + room)
        self.assertGreaterEqual(co.most(c, 6835.0), co.CAP)                       # no bound to fall back on
        self.assertEqual(co.above(c, 6835.0), (p, None))
        c = chain(-0.15, 0.05)
        p, left, *_ = co._above(c, 6760.0)
        self.assertGreater(p, 1 + left)
        self.assertEqual(co.above(c, 6760.0), (None, co.CLASH))

    def test_an_excess_within_the_quotes_room_is_cut_off_at_a_chance(self):
        real = co._above
        co._above = lambda c, k: (1.002, 0.004, 5.0, None) if k == F else (None, None, None, co.PAST)
        try:
            self.assertEqual(co.above(None, F), (1.0, None))
        finally:
            co._above = real

    def test_far_out_the_asks_alone_say_under_1_percent(self):
        """A 5-cent ask 100 points nearer pays 100 on a close beyond the level: at most 0.05 / 100."""
        t = (0.01 / 0.2) ** 2
        q = [x for x in quotes(lambda k: 0.2, t, reach=500) if x[0] < F + 500] + [(F + 500, True, 0.01, 0.05, t)]
        self.assertAlmostEqual(co.most(co.curve(q, F, 1.0, t), F + 600), 0.0005)
        at = OPEN + timedelta(hours=2)
        got = {x["key"]: x["close"] for x in co.add(live(at, cw=21500.0, pw=18000.0, ref=17000.0), pass_of(at), at)["levels"]}
        self.assertEqual([got["CW"][k] for k in ("p", "under", "why", "side")], [None, 0.01, None, "above"])
        self.assertEqual([got["PW"][k] for k in ("p", "under", "over", "why", "side")], [None, None, 0.99, None, "above"])     # long passed

    def test_no_quotes_on_both_sides(self):
        t = (0.01 / 0.2) ** 2
        self.assertIsNone(co.curve(quotes(lambda k: 0.2, t, strikes=[F + 10 * i for i in range(1, 20)]), F, 1.0, t))
        self.assertIsNone(co.curve([(F, True, None, None, t)], F, 1.0, t))


def pass_of(at, vol=lambda k: 0.2, move=0.01, end=CLOSE, root="NDXP"):
    """A pass of the levels as gexsys/why.py holds it: one index expiry ending at `end`, its forward F at a price of 19990."""
    t = (end - at).total_seconds() / parity.YEAR_S
    k_ = move / 0.2 / math.sqrt(t)                        # the quotes' volatility for that move in the time left
    cs = [OptionContract(f"{root}{int(k)}{'C' if call else 'P'}", root, "NDX", OptionType.CALL if call else OptionType.PUT, k, end, 100.0, bid=b, ask=a)
          for k, call, b, a, _ in quotes(lambda k: vol(k) * k_, t)]
    etf = OptionContract("QQQ1", "QQQ", "QQQ", OptionType.CALL, 20000.0, end, 100.0, bid=1.0, ask=900.0, div_yield=0.006)
    rows = [SimpleNamespace(contract=etf, carry=(1.5, 1.0)), SimpleNamespace(contract=cs[0], carry=(F / 19990.0, 1.0))]
    return SimpleNamespace(asof=at.isoformat(), spot=19990.0, rows=rows, snap=SimpleNamespace(contracts=[etf] + cs))


def live(at, ref=20010.0, seen=None, **lv):
    p = {"session": D.isoformat(), "asof": (OPEN - timedelta(minutes=10)).isoformat(), "ref": ref, "em": 300.0,
         "zg": 20100.0, "cw": 20200.0, "pw": 19900.0, "ag": 19900.0, "regime": "NEGATIVE", **lv}
    now = {"price": F, "asof": at.isoformat()}
    return odds.level_odds([{"session": D.isoformat(), "plan": p, "outcome": None}], at, now, seen, {"points": 200.0, "price": F, "asof": at.isoformat()})


class Beside(unittest.TestCase):
    AT = OPEN + timedelta(hours=2)

    def test_each_level_gets_its_far_side_and_nothing_else_changes(self):
        o = live(self.AT)
        got = co.add(o, pass_of(self.AT), self.AT)
        for a, b in zip(o["levels"], got["levels"]):
            self.assertEqual(a, {k: v for k, v in b.items() if k != "close"})
        self.assertEqual({k: v for k, v in o.items() if k != "levels"}, {k: v for k, v in got.items() if k not in ("levels", "close")})
        by = {x["key"]: x["close"] for x in got["levels"]}
        self.assertEqual({k: v["side"] for k, v in by.items()}, {"ZG": "above", "CW": "above", "PW": "below", "Ab1": "below"})
        self.assertAlmostEqual(by["CW"]["p"], stats.ncdf(math.log(F / 20200) / 0.01 - 0.005), places=4)
        self.assertAlmostEqual(by["PW"]["p"], 1 - stats.ncdf(math.log(F / 19900) / 0.01 - 0.005), places=4)
        self.assertEqual(by["PW"], by["Ab1"])
        for x in by.values():
            self.assertAlmostEqual(x["p"], x["flat"], places=4)                 # a flat smile: both the same
        self.assertAlmostEqual(got["close"]["forward"], F, places=6)
        json.dumps(got, allow_nan=False)

    def test_only_quotes_of_the_cash_session(self):
        self.assertEqual([co.of_pass(pass_of(OPEN + timedelta(minutes=m)), CLOSE) is not None for m in (-60, -1, 0, 120)], [False, False, True, True])

    def test_a_touched_level_keeps_its_chance_of_a_close_beyond(self):
        seen = {"session": D.isoformat(), "low": 19880.0, "high": 20020.0, "since": OPEN.isoformat()}
        x = next(x for x in co.add(live(self.AT, seen=seen), pass_of(self.AT), self.AT)["levels"] if x["key"] == "PW")
        self.assertTrue(x["touched"])
        self.assertIsNone(x["p"])
        self.assertAlmostEqual(x["close"]["p"], 0.31, delta=0.005)

    def test_only_with_live_quotes_of_todays_expiry(self):
        o = live(self.AT)
        old, tomorrow = pass_of(self.AT - timedelta(minutes=16)), pass_of(self.AT, end=CLOSE + timedelta(days=1))
        for p in (None, old, tomorrow, SimpleNamespace(asof=self.AT.isoformat(), spot=F, rows=[], snap=None)):
            got = co.add(o, p, self.AT)
            self.assertEqual(got["close"]["why"], co.NO_QUOTES)
            self.assertEqual({x["close"]["p"] for x in got["levels"]}, {None})
        before = odds.level_odds([{"session": D.isoformat(), "plan": {"session": D.isoformat(), "asof": OPEN.isoformat(), "ref": F, "em": 300.0, "cw": 20200.0}}],
                                 OPEN - timedelta(hours=1), None, None)
        self.assertNotIn("close", co.add(before, pass_of(self.AT), OPEN - timedelta(hours=1)))

    def test_two_levels_the_wrong_way_round_are_both_unavailable(self):
        """Never a higher level whose chance of a close above it is larger by more than the quotes leave open."""
        real = co.above
        co.above = lambda c, k: ({19900.0: 0.6, 20100.0: 0.3, 20200.0: 0.31}[k], None)
        try:
            got = {x["key"]: x["close"] for x in co.add(live(self.AT), pass_of(self.AT), self.AT)["levels"]}
        finally:
            co.above = real
        self.assertEqual([(got[k]["p"], got[k]["why"]) for k in ("ZG", "CW")], [(None, co.CLASH)] * 2)
        self.assertAlmostEqual(got["PW"]["p"], 0.4)

    def test_a_rise_within_the_quotes_own_room_is_a_step_of_the_price_not_a_contradiction(self):
        """v17's words, odds.close. Until 29 Dec 2026 any rise between two levels took both chances away and blamed the quotes."""
        c, o, real = co.of_pass(pass_of(self.AT), CLOSE), live(self.AT), co.above
        a, b = sorted(x["price"] for x in o["levels"])[-2:]
        room = co._above(c, a)[1] + co._above(c, b)[1]
        self.assertGreater(room, 0)
        for part, stands in ((0.5, True), (0.99, True), (1.01, False)):
            with self.subTest(part), mock.patch.object(co, "above", lambda c_, k: (0.3 + part * room, None) if k == b else (0.3, None) if k == a else real(c_, k)):
                got = {x["price"]: x["close"] for x in co.add(o, pass_of(self.AT), self.AT)["levels"]}
                self.assertEqual([got[k]["why"] for k in (a, b)], [None if stands else co.CLASH] * 2)
                self.assertEqual([got[k]["p"] is not None for k in (a, b)], [stands] * 2)


class OwnMarket(unittest.TestCase):
    def test_each_market_reads_its_own_pass(self):
        """The two passes differ in price only: each card's forward is its own market's, whichever worker comes first."""
        at = OPEN + timedelta(hours=2)
        nq, es = pass_of(at), pass_of(at)
        es.spot += 100
        plan = {"session": D.isoformat(), "asof": (OPEN - timedelta(minutes=10)).isoformat(), "ref": 20010.0, "em": 300.0, "cw": 20200.0}
        rows = [{"session": D.isoformat(), "market": m, "source": "tradier", "rebuilt": False, "plan": plan} for m in ("NQ", "ES")]
        w = {f"{m}-TRADIER": SimpleNamespace(cfg=SimpleNamespace(market=m), result={"summary": {"ref_price": F, "asof": at.isoformat()}}) for m in ("ES", "NQ")}
        kept = dict(levels_why._PREV)
        levels_why._PREV.update({"NQ-TRADIER": nq, "ES-TRADIER": es})
        try:
            with tempfile.TemporaryDirectory() as tmp:
                c = QuantComponent(workers=lambda: w, root=Path(tmp), record_dirs=[], tradier=lambda: None, quiet=lambda n: True, local=True, fetch=lambda *a: [])
                got = {m: c.compute(m, w[f"{m}-TRADIER"], at, rows)["odds"]["close"]["forward"] for m in ("NQ", "ES")}
        finally:
            levels_why._PREV.clear()
            levels_why._PREV.update(kept)
        self.assertAlmostEqual(got["NQ"], F, places=6)
        self.assertAlmostEqual(got["ES"], F * 20090 / 19990, places=6)


class Kept(unittest.TestCase):
    def test_a_row_names_its_formula_and_never_holds_a_price_from_before_the_hour(self):
        hour = OPEN + timedelta(minutes=30)
        at = hour + timedelta(seconds=30)
        o = co.add(live(at), pass_of(at), at)
        r = co.row(o, hour)
        self.assertEqual((r["formula"], r["price_asof"]), (co.FORMULA, at.isoformat()))
        self.assertIsNone(co.row(dict(o, price_asof=(hour - timedelta(seconds=1)).isoformat()), hour))      # the quotes are new, the index price is not
        self.assertIsNone(co.row(dict(o, price_asof=None), hour))

    def test_a_changed_formula_needs_a_new_number(self):
        """The kept chances of formula 1 on one made-up chain, to the ninth digit. If this fails because `above` or `flat` was changed on
        purpose, FORMULA goes up by one, and so does the 1 in tools/verify_quant.py close_scores: the registered test then starts again."""
        z = lambda k: math.log(k / F) / 0.01
        c, _ = made(lambda k: 0.2 * (1 - 0.05 * z(k) + 0.02 * z(k) ** 2), half=0.1)
        self.assertEqual(co.FORMULA, 1)
        for got, want in zip([co.above(c, F + x)[0] for x in (-233, -50, 7, 120)] + [co.flat(F, F + 120, 0.0101)],
                             [0.8803061971244731, 0.6188117598208486, 0.5035749510624421, 0.2772172874529282, 0.2751420960832036]):
            self.assertAlmostEqual(got, want, places=9)

    def test_a_file_that_cannot_be_written_stops_nothing_and_is_said(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = QuantComponent(workers=dict, root=Path(tmp), record_dirs=[], tradier=lambda: None, quiet=lambda n: True, local=True, fetch=lambda *a: [])
            note = lambda: next(x for x in c.sources() if x["name"] == "Quant: calculation pass")["note"]
            at = OPEN + timedelta(minutes=30, seconds=20)
            o = co.add(live(at), pass_of(at), at)
            (Path(tmp) / "registered").write_text("a file where the folder should be")
            c.keep_close("NQ", o, at)
            self.assertIn("NQ's chances of 10:00 AM ET could not be saved for the test", note())
            (Path(tmp) / "registered").unlink()
            c.keep_close("NQ", o, at + timedelta(minutes=1))                          # the next pass of the hour
            self.assertIsNone(note())
            self.assertEqual(len((Path(tmp) / "registered" / "close_odds_v17" / "NQ.jsonl").read_text().splitlines()), 1)

    def test_the_hours(self):
        at = lambda h, m: datetime(2026, 12, 16, h, m, 5, tzinfo=marketcal.NY)
        self.assertEqual([co.slot(at(*x)) is not None for x in ((9, 45), (10, 0), (10, 9), (10, 10), (15, 3), (16, 0))],
                         [False, True, True, False, True, False])
        self.assertIsNone(co.slot(datetime(2026, 12, 25, 11, 0, 5, tzinfo=marketcal.NY)))

    def test_one_row_an_hour_from_prices_of_the_hour_or_later(self):
        with tempfile.TemporaryDirectory() as tmp:
            made_ = lambda: QuantComponent(workers=dict, root=Path(tmp), record_dirs=[], tradier=lambda: None, quiet=lambda n: True, local=True, fetch=lambda *a: [])
            c, hour = made_(), OPEN + timedelta(minutes=30)
            for k in (-1, 0, 1, 2):
                at = hour + timedelta(minutes=k, seconds=20)
                p = pass_of(at - timedelta(seconds=40))
                if k == 2:
                    c = made_()                                                  # restarted within the hour
                c.keep_close("NQ", co.add(live(at), p, at), at)
            rows = [json.loads(x) for x in (Path(tmp) / "registered" / "close_odds_v17" / "NQ.jsonl").read_text().splitlines()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["slot"], hour.isoformat())
            self.assertEqual(rows[0]["asof"], (hour + timedelta(seconds=40)).isoformat())      # the 10:00:20 pass had prices of 9:59:40
            self.assertEqual({x["key"] for x in rows[0]["levels"]}, {"ZG", "CW", "PW", "Ab1"})


class Trials(unittest.TestCase):
    @staticmethod
    def bars(moves, d=D):
        """A full session's 1-minute bars whose i-th 5-minute slot moves by moves[i % len] in logs, in its last minute."""
        op, px, out = int(marketcal.rth_open_dt(d).timestamp()), 100.0, []
        for m in range(390):
            o = px
            if m % 5 == 4:
                px *= math.exp(moves[(m // 5) % len(moves)])
            out.append([op + 60 * m, o, max(o, px), min(o, px), px, 0])
        return out

    def test_the_clock_is_the_mean_share_of_earlier_sessions(self):
        """Every other slot moves twice as far: it takes 4 of 5 parts of the variance, whatever the day's size."""
        days = [date(2026, 12, 1) + timedelta(days=i) for i in range(16)]
        days = [d for d in days if marketcal.is_trading_day(d)][:11]
        sh = {d.isoformat(): trials.shape(self.bars([0.002 * (i + 1), -0.001 * (i + 1)], d), d) for i, d in enumerate(days)}
        self.assertIsNone(trials.clock(sh, days[9].isoformat()))                 # nine earlier sessions: too few
        w = trials.clock(sh, days[10].isoformat())
        self.assertAlmostEqual(w[1], 1 - 0.8 / 39)
        self.assertAlmostEqual(w[2], 1 - 1 / 39)
        self.assertAlmostEqual(w[78], 0.0)
        sh[days[10].isoformat()] = None                                          # its own day never enters
        self.assertEqual(trials.clock(sh, days[10].isoformat()), w)
        flat = [1.0] * 78
        many = {f"2027-{1 + i // 28:02d}-{1 + i % 28:02d}": (None, [1.0] + [0.0] * 77 if i < 10 else flat) for i in range(70)}
        self.assertAlmostEqual(trials.clock(many, "2028-01-01")[1], 1 - 1 / 78)                    # the newest 60: the ten before them count no more

    def test_a_missing_price_spreads_and_too_many_leave_the_session_out(self):
        b = self.bars([0.002])
        # boundaries 3 and 4 have no bar that ended in the 5 minutes to them; boundary 2 has the one before its move
        gap = [x for x in b if not OPEN.timestamp() + 540 <= x[0] < OPEN.timestamp() + 1200]
        px, sq = trials.shape(gap, D)
        self.assertEqual([i for i, p in enumerate(px) if p is None], [3, 4])
        self.assertAlmostEqual(sq[1], 0.0)
        for i in (2, 3, 4):
            self.assertAlmostEqual(sq[i], 0.008 ** 2 / 3, places=12)              # one return of four moves, over three slots
        self.assertIsNone(trials.shape([x for x in b if not 540 <= x[0] - OPEN.timestamp() < 2400], D))
        self.assertIsNone(trials.shape(b[:-10], D))                               # no close
        self.assertIsNone(trials.shape(b, date(2026, 12, 24)))                    # a half day

    def test_the_clocks_score_by_hand(self):
        """An even day: with the even clock as the measured one both differences are nothing; a clock that says less is left scores
        ln of its smaller move against the larger misses."""
        d, b = D.isoformat(), self.bars([0.001, -0.001])
        own = trials.shape(b, D)
        rows = [{"slot": (OPEN + timedelta(hours=2)).isoformat(),
                 "calc": {"ref": 100.0, "em": {"daily_points": 1.0}, "levels": [{"name": "call_wall", "index": 101.0}]}}]
        prior = {f"2026-12-{i:02d}": own for i in range(1, 11)}
        x, y = trials.clock_session(d, {**prior, d: own}, rows, b)
        self.assertAlmostEqual(x, 0.0)
        self.assertAlmostEqual(y, 0.0)
        early = trials.shape(self.bars([0.003] * 39 + [0.001] * 39), D)           # 90% of its variance in the first half
        x, y = trials.clock_session(d, {**{k: early for k in prior}, d: own}, rows, b)
        w = trials.clock({**{k: early for k in prior}, d: own}, d)
        self.assertAlmostEqual(w[39], 0.1)
        p = [odds.touch(own[0][24], 101.0, 0.78 * 0.01 * math.sqrt(q)) for q in (w[24], 1 - 24 / 78)]
        self.assertAlmostEqual(y, p[0] ** 2 - p[1] ** 2)                          # not touched
        self.assertIsNone(trials.clock_session(d, {**prior, d: own}, [], b))      # no scored chance: the session does not count

    def test_the_two_chances_by_hand(self):
        lv = lambda price, side, p, one: {"key": "X", "price": price, "side": side, "p": p, "flat": one, "why": None}
        r = {"formula": co.FORMULA, "levels": [lv(100.0, "above", 0.2, 0.3), lv(90.0, "below", 0.4, 0.5), lv(90.0, "below", 0.4, 0.5), lv(80.0, "below", None, 0.1)]}
        # closed at 89: not above 100 (0.04 - 0.09), below 90 (0.36 - 0.25); a shared price once, one without a chance not at all
        self.assertAlmostEqual(trials.close_session([r] * 4, 89.0), (-0.05 + 0.11) / 2)
        self.assertAlmostEqual(trials.close_session([r] * 4, 90.0), (-0.05 + 0.16 - 0.25) / 2)      # on the level is not beyond it
        self.assertIsNone(trials.close_session([r] * 3 + [dict(r, levels=[lv(80.0, "below", None, 0.1)])], 89.0))
        other = dict(r, formula=co.FORMULA + 1, levels=[lv(100.0, "above", 0.9, 0.3)])                # never mixed with another formula's
        self.assertAlmostEqual(trials.close_session([r] * 4 + [other], 89.0), (-0.05 + 0.11) / 2)
        self.assertIsNone(trials.close_session([r] * 3 + [other] * 3, 89.0))
        self.assertIsNone(trials.close_session([{k: v for k, v in r.items() if k != "formula"}] * 4, 89.0))

    def test_a_count_until_the_look_and_the_first_sessions_at_it(self):
        self.assertEqual(trials.answer("t", [0.1] * 39, trials.CLOSE), "t: 39 of 40 sessions")
        rng = random.Random(1)
        xs = [rng.gauss(0, 1) for _ in range(40)]
        at40 = trials.answer("t", xs, trials.CLOSE).split("; ")[1]
        self.assertEqual(trials.answer("t", xs + [9.0] * 5, trials.CLOSE).split("; ")[1], at40)
        self.assertIn("at 40: +1.00000 [+1.00000, +1.00000], touch odds -0.50000", trials.answer("t", [1.0] * 80, trials.CLOCK, [-0.5] * 80))
        self.assertNotIn("at 80", trials.answer("t", [1.0] * 80, trials.CLOCK, [-0.5] * 80))      # decided at 40

    def test_the_definition_says_what_the_code_does(self):
        v16, v17 = (json.loads((ROOT / "studies" / "quant" / f"v{n}.json").read_text(encoding="utf-8")) for n in (16, 17))
        self.assertEqual({k for k in v17 if v17[k] != v16.get(k)}, {"version", "written", "changes", "odds", "day"})
        self.assertEqual({k for k in v17["odds"] if v17["odds"][k] != v16["odds"].get(k)}, {"close", "close_test"})
        self.assertEqual({k for k in v17["day"] if v17["day"][k] != v16["day"].get(k)}, {"clock", "clock_test"})
        self.assertEqual(v17["written"], trials.WRITTEN)
        now = json.loads(quant.DEF_PATH.read_text(encoding="utf-8"))          # a later version carries both tests on: not a word changed,
        self.assertEqual((now["written"], {**now["odds"], "first_hit": v17["odds"]["first_hit"]}, now["day"]), (v17["written"], v17["odds"], v17["day"]))       # the same first session
        self.assertEqual(co.FORMULA, 1)                                        # and the count of its kept chances not begun again
        # v18 points the band-width row at band_width v4 (bands-v4 rows), ends first_hit at the close and charges the running session's row for its time
        v18 = json.loads((ROOT / "studies" / "quant" / "v18.json").read_text(encoding="utf-8"))
        self.assertEqual({k for k in {**v17, **v18} if v18.get(k) != v17.get(k)}, {"version", "changes", "edge", "odds", "vol"})
        self.assertEqual({k for k in v18["odds"] if v18["odds"][k] != v17["odds"].get(k)}, {"first_hit"})
        self.assertEqual({k for k in v18["vol"] if v18["vol"][k] != v17["vol"].get(k)}, {"gamma_pnl"})
        self.assertEqual({k for k in v18["edge"] if v18["edge"][k] != v17["edge"].get(k)}, {"band_width"})
        self.assertEqual(v18["edge"]["band_width"], {"file": "studies/band_width/v4.json", "min_n": 40})
        o, d = v17["odds"], v17["day"]
        for t, text in ((trials.CLOCK, d["clock_test"]), (trials.CLOSE, o["close_test"])):
            self.assertIn("seed %d" % t["seed"], text)
            self.assertIn("sorted draws at indexes %d and %d" % t["at"], text)
            self.assertTrue(all(str(n) in text for n in t["looks"]))
        self.assertIn("Judged at 40, 120 and 250 sessions", o["close_test"])
        self.assertIn("at least %d of the %d hours" % (trials.HOURS, len(co.SLOTS)), o["close_test"])
        self.assertIn("over %d points" % (100 * co.OPEN), o["close"])
        self.assertIn("w over %.1f moves" % co.WIDEST, o["close"])
        self.assertIn("the newest %d, one vote each, at least %d" % (trials.NEWEST, trials.LEAST), d["clock"])
        self.assertIn("over %d missing" % trials.MISSING, d["clock"])
        self.assertEqual((co.WINDOW, co.SIDE, day.PRICE_MAX_S), (0.5, 2, 300))


class Recount(unittest.TestCase):
    """tools/verify_quant.py works the same chance out from the prices of spreads, without a volatility: right on a chain whose chances
    are known, and able to tell a wrong card."""
    def test_spreads_find_the_chance_and_refuse_a_wrong_one(self):
        from tools import verify_quant as vq
        t, s = (0.01 / 0.2) ** 2, 0.01
        skew = lambda k: 0.2 * (1 - 0.08 * math.log(k / F) / s)
        raw = {"call": {}, "put": {}}
        for k in range(19200, 20801, 10):
            for name, call in (("call", True), ("put", False)):
                px = parity.black_price(F, k, t, 1.0, skew(k), call)
                raw[name][float(k)] = (max(0.0, px - 0.3), px + 0.3)
        mid, move = vq.middle(raw)
        self.assertAlmostEqual(mid, F, delta=1)
        self.assertAlmostEqual(move, 200, delta=3)
        wrong = 0
        for z in (-2, -1, -0.5, 0.03, 0.5, 1, 2):
            k = F + z * 200 + 3
            c = [parity.black_price(F, x, t, 1.0, skew(x), True) for x in (k - 0.5, k + 0.5)]
            true, (p, room, parts) = c[0] - c[1], vq.by_spreads(raw, k, move)
            call = lambda x: parity.black_price(F, x, t, 1.0, skew(x), True)
            mean = sum(q * (call(a) - call(b)) / (b - a) for q, a, b in parts)         # the same stretch, exactly
            self.assertLess(abs(p - mean), room - vq.LIMITS)
            step = vq.over_stretch(lambda x: (call(x - 0.5) - call(x + 0.5)), parts)
            self.assertAlmostEqual(step, mean, places=5)
            self.assertLess(room, 0.025)
            lo, hi = vq.limits(raw, k)
            self.assertTrue(lo <= true <= hi)
            wrong += abs(p - vq.over_stretch(lambda x: co.flat(F, x, s), parts)) > room      # one volatility in its place is refused near the price
        self.assertGreaterEqual(wrong, 2)

    def test_one_volatility_added_up_is_the_closed_form(self):
        from tools import verify_quant as vq
        for k in (F * 0.97, F, F * 1.004, F * 1.03):
            self.assertAlmostEqual(vq.by_adding_up(F, k, 0.011), co.flat(F, k, 0.011), places=8)


class Page(unittest.TestCase):
    def test_the_card_names_it_and_says_what_it_is_not(self):
        js = (ROOT / "dashboard" / "js" / "quant.js").read_text(encoding="utf-8")
        for text in ('<th class="qt-past">Chance to close past it</th>', '<th class="qt-atplan">Record: model said</th>', "priced by today's options at", "not a forecast", "with one volatility for every strike", '"&lt;1%"',
                     '<span class="qt-dim nw">close ${c.side}</span>'):                # "30% close below": never a bare "30% below", which reads as a distance
            self.assertIn(text, js)
        h = (ROOT / "dashboard" / "js" / "help.js").read_text(encoding="utf-8")
        for text in ("<b>Chance to close past it</b> (in the cash session)", "it will probably end undecided"):
            self.assertIn(text, h)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_touch_is_never_shown_below_the_close_past_the_same_level(self):
        js = (ROOT / "dashboard" / "js" / "quant.js").read_text(encoding="utf-8")
        line = lambda s: next(x for x in js.splitlines() if x.startswith(s))
        cases = [{"p": 0.002, "close": {"p": 0.012}}, {"p": 0.001, "close": {"p": 0.008}}, {"p": 0.3, "close": {"p": 0.12}},
                 {"p": 0.3, "close": {"p": None}}, {"p": 0.3}, {"p": None, "touched": True, "close": {"p": 0.4}}]
        src = "const num = (v, d) => v.toFixed(d);\n" + line("const qtPc") + "\n" + line("const qtLt1") + "\n" + line("const qtTouch") + f"\nconsole.log(JSON.stringify({json.dumps(cases)}.map(qtTouch)))"
        got = json.loads(subprocess.run(["node"], input=src, capture_output=True, encoding="utf-8", check=True).stdout)
        self.assertRegex(got[0], ">at least 1%</span>$")
        self.assertEqual(got[1:], ["&lt;1%", "30%", "30%", "30%", "-"])                      # a model never says never: no "0%" beside a "<1%" to close there
        self.assertIn("qtK(\"odds\", `Nearest level · ${esc(qtKey(nl.key))}`, qtTouch(nl)", js)      # the tile on top says the same as the row


if __name__ == "__main__":
    unittest.main()
