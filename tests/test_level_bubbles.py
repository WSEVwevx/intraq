"""gexpro/level_bubbles.py with made-up trades, books and visits: every rule, each of the four fates of the orders, and the recount (tools/verify_level_bubbles.py)."""
import gzip
import json
import random
import tempfile
import unittest
import unittest.mock
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from gexpro import level_bubbles as B
from gexpro.level_bubbles import Feed, LevelBubbles, Look, Tape
from tools import verify_level_bubbles as recount

D = date(2027, 1, 12)                             # a Tuesday
LO, OPEN, CLOSE = B.hours(D)
V = 20000.0                                       # the made-up level; the ETF stands at a fortieth
CENT = 0.01


def visit(at=OPEN + 7200, end=None, price=V, above=True, ended=None, em=200.0):
    return {"price": price, "from": "above" if above else "below", "at": at, "end": end, "ended": ended, "n": 1, "em": em}


def look(t, fut, buy=1000, sell=1000, reach=0.6, size=None):
    """A book with a price every cent; size: {ETF price: shares} for some of them."""
    mid = fut / 40
    rows = [[1 if i < 0 else -1, round(round(mid, 2) + i * CENT, 2), buy if i < 0 else sell] for i in range(-round(reach * 100), round(reach * 100) + 1) if i]
    rows = [[s, p, (size or {}).get(p, n)] for s, p, n in rows]
    return {"t": t, "mid": mid, "fut": fut, "reach": [round(round(mid, 2) - reach, 2), round(round(mid, 2) + reach, 2)], "rows": rows}


class Traded(unittest.TestCase):
    def feed(self, minutes):
        """minutes: {minute: {price: contracts}}"""
        f = Feed(Path("nowhere"), D)
        for k, count in minutes.items():
            f.by["NQ"][k], f.total["NQ"][k], f.close["NQ"][k] = B.pack({round(p / .25): n for p, n in count.items()}), sum(count.values()), list(count)[-1]
        return f

    def flat(self, first, z=0, n=10, away=100.0):
        """An hour with n contracts a minute at the ordinary price, then the visit with 3n at the level."""
        out = {k: {V + away: n} for k in range(first - 3700 // 60 * 60, first, 60)}
        out.update({k: {V: 3 * n} for k in range(first, first + 60 * (z + 5), 60)})
        return out

    def days(self, n=3, then=100, before=100):
        """n earlier days with `then` contracts a minute from 11:30 AM on and `before` until then."""
        out = []
        for i in (1, 4, 5)[:n]:
            h = B.hours(D - timedelta(days=i))
            out.append((h, {k: then if k >= h[1] + 7200 else before for k in range(h[0], h[2], 60)}))
        return out

    def test_contracts_within_the_band_its_edges_included(self):
        x = B.pack({round(p / .25): n for p, n in {V - 5.25: 1, V - 5: 2, V: 4, V + 5: 8, V + 5.25: 16}.items()})
        self.assertEqual((B.near(x, V, 5), B.near(x, V + .13, 5), B.near(x, V, 1), B.near(None, V, 5)), (14, 12, 4, 0))

    def test_the_busiest_five_minutes(self):
        by = {60 * i: B.pack({80000: n}) for i, n in enumerate([1, 1, 9, 9, 1, 1, 9, 50])}
        self.assertEqual(B.best5(by, V, 0, 60, 420, 5), (21, 0))          # of two as busy the first: minutes 1 to 5 hold as much
        self.assertEqual(B.best5(by, V, 0, 180, 420, 5), (70, 180))      # it may run past the visit's end
        self.assertEqual(B.best5(by, V, 0, 180, 360, 5), (29, 120))      # but not past the newest whole minute
        self.assertEqual(B.best5(by, V, 0, 180, 420, 5, {420}), (29, 120))
        self.assertEqual(B.best5(by, V, 120, 180, 60, 5), (0, None))

    def test_times_the_usual(self):
        first = OPEN + 7200
        f, v = self.feed(self.flat(first)), visit(end=first + 240, ended="turned")
        got = B.traded(f, "NQ", v, first + 600, self.days(), {})
        self.assertEqual(got, {"t": first + 150, "size": 150, "usual": 50, "shape": 1.0, "times": 3.0, "why": None})
        self.assertEqual(B.traded(f, "NQ", v, first + 600, self.days(then=150), {})["times"], 2.0)      # a clock time that is always half as busy again
        few = B.traded(f, "NQ", v, first + 600, self.days(2), {})
        self.assertEqual((few["size"], few["times"], "3 earlier days" in few["why"]), (150, None, True))

    def test_nothing_later_changes_it(self):
        first, rng = OPEN + 7200, random.Random(5)
        minutes = {k: {V + rng.randrange(-60, 60) / 4: rng.randrange(1, 40) for _ in range(9)} for k in range(first - 4000 // 60 * 60, first + 3600, 60)}
        for until, end in ((first + 300, None), (first + 900, first + 600)):
            v = visit(at=first, end=end)
            early = B.traded(self.feed({k: x for k, x in minutes.items() if k <= until}), "NQ", v, until, self.days(), {})
            self.assertEqual(B.traded(self.feed(minutes), "NQ", v, until, self.days(), {}), early)
        done = visit(at=first, end=first + 600)      # decided, and its five minutes over: it stays
        self.assertEqual(B.traded(self.feed(minutes), "NQ", done, first + 840, self.days(), {}), B.traded(self.feed(minutes), "NQ", done, first + 3000, self.days(), {}))
        whole = {k: n for k, n in minutes.items() if k < first}
        self.assertEqual(B.usual(self.feed(whole).by["NQ"], self.feed(whole).close["NQ"], first, 5, LO, 5), B.usual(self.feed(minutes).by["NQ"], self.feed(minutes).close["NQ"], first, 5, LO, 5))

    def test_why_there_is_none(self):
        first = OPEN + 7200
        f, v = self.feed(self.flat(first)), visit(end=first + 240)
        why = lambda f, v=v, to=first + 600, ex={}: B.traded(f, "NQ", v, to, self.days(), ex)
        for k, none in ((first - 60, False), (first, True), (first + 120, True), (first + 480, True), (first + 540, False)):      # a hole in the visit or its last five minutes
            f.cut = {k}
            self.assertEqual(why(f)["times"] is None, none, k - first)
        f.cut = {first - 1800}
        f.by["NQ"][first - 1800] = B.pack({})                             # a minute not heard is not a quiet one: the prices watched then are left out
        self.assertEqual(why(f)["times"], 3.0)
        f.cut = {first - 60 * k for k in (8, 18, 28, 38, 48)}
        self.assertEqual(why(f)["why"], "the live feed was away in the hour before")
        self.assertIn("away", why(self.cut(f, first))["why"])
        f.cut = set()
        self.assertIn("not over yet", why(f, to=first - 60)["why"])
        half = {k: 100 for k in range(first - 3600, first + 600, 60)}
        self.assertIn("heard only", why(f, ex=half)["why"])
        self.assertIsNone(why(f, ex={k: 12 for k in half})["why"])
        self.assertIsNone(why(f, ex={k: 100 for k in range(first - 3600, first - 3600 + 540, 60)})["why"])      # nine minutes known say nothing
        other = why(f, visit(end=first + 240, price=V + 200))
        self.assertEqual((other["size"], "another futures contract" in other["why"]), (0, True))
        short = self.feed({k: x for k, x in self.flat(first).items() if k >= first - 60 * 18})
        self.assertIn("too little", why(short)["why"])                    # 13 prices to start from

    @staticmethod
    def cut(f, k):
        f.cut = {k}
        return f

    def test_the_session_s_first_and_last_minute_never_count(self):
        f = self.feed({**self.flat(OPEN), OPEN: {V: 5000}})
        self.assertEqual(B.traded(f, "NQ", visit(at=OPEN, end=OPEN), OPEN + 600, self.days(), {})["size"], 120)
        self.assertEqual(B.rush((LO, OPEN, CLOSE)), {OPEN, CLOSE - 60})
        days = self.days()
        want = B.shape(OPEN, B.hours(D), days)
        for h, vol in days:
            vol[h[1]] = 1e6
        self.assertEqual(B.shape(OPEN, B.hours(D), days), want)

    def test_a_level_reached_soon_after_the_reopen(self):
        first = LO + 60 * 25
        f = self.feed({**{k: {V + 100: 10} for k in range(LO, first, 60)}, **{k: {V: 30} for k in range(first, first + 600, 60)}})
        got = B.traded(f, "NQ", visit(at=first, end=first), first + 600, self.days(), {})
        self.assertEqual((got["usual"], got["times"]), (50, 3.0))

    def test_one_place_at_one_time_is_one_bubble(self):
        a = lambda at, price, **k: {"price": price, "from": "above", "at": at, "end": None, "ended": None, "n": 1, "turned": price + 50, **k}
        got = B.places([a(1000, V, names=["P1"]), a(5000, V, names=["C1"])], [a(1180, V + 6), a(1181, V), a(1000, V + 6.01), a(5000, V, n=4)])
        self.assertEqual([(x["at"], x["price"], x["names"], x["heavy"], x["em"], x["n"]) for x in got],
                         [(1000, V, ["P1"], True, 200, 1), (1000, V + 6.01, [], True, 200, 1), (1181, V, [], True, 200, 1), (5000, V, ["C1"], True, 200, 1)])


class Orders(unittest.TestCase):
    """The level is 20,000, the ETF there 500.00, the band 5 points or 12.5 cents: bids at 499.88 to 500.12."""

    def way(self, futs, sizes, start=OPEN + 7200):
        return [Look(look(start + 2 * i, f, buy=n)) for i, (f, n) in enumerate(zip(futs, sizes))]

    def fate(self, sizes, trades, futs=(20010, 20008, 20001, 20001, 20001, 20001, 20001, 20008), v=None):
        looks, tape = self.way(futs, sizes), Tape()
        for t, p, n in trades:
            tape.add(OPEN + 7200 + t, p, n)
        v = v or visit(end=OPEN + 7200)
        return B.orders(looks, tape.inside, v, 5.0), looks, tape, v

    def test_the_four_fates(self):
        stood, gone = [1000] * 8, [1000, 1000, 1000, 1000, 800, 500, 200, 200]
        for word, sizes, n in (("stood", stood, 3000), ("refilled", stood, 30000), ("eaten", gone, 24000), ("pulled", gone, 3000)):
            got, looks, tape, v = self.fate(sizes, [(5, 500.0, n)])
            self.assertEqual((got["told"], got["before"], got["traded"], got["to"]), (word, 25000, n, OPEN + 7214), word)
            self.assertEqual((got["after"], got["left"]), (25000, 1.0) if sizes is stood else (5000, .2))
            self.assertEqual(got["pulled"], 17000 if word == "pulled" else 0)
            raw = {"em": 200.0, "looks": [x.raw() for x in looks], "heard": [[looks[0].t, looks[7].t]], "trades": tape.between(looks[0].t, looks[7].t)}
            again = recount.fate(raw, v, 5.0)
            self.assertEqual({k: got[k] for k in again}, again)
        self.assertEqual(B.told(100, 70, 0)["told"], "stood")
        self.assertEqual(B.told(100, 69, 31), {"told": "eaten", "pulled": 0})
        self.assertEqual(B.told(100, 69, 30), {"told": "pulled", "pulled": 1})

    def test_only_what_traded_at_the_level_between_the_two_looks(self):
        got = self.fate([1000] * 8, [(2, 500, 1), (3.9, 500, 256), (4, 500, 2), (4.5, 500.12, 4), (5, 500.13, 8), (6, 499.88, 16), (7, 499.87, 32), (14, 500, 64), (14.1, 500, 128)])[0]
        self.assertEqual(got["traded"], 256 + 2 + 4 + 16 + 64)          # after the look from before price came, up to the last look, within the band

    def both(self, looks, tape, v, z=None):
        """orders() with what the stream heard, and the recount's word on the same."""
        got = B.orders(looks, tape.inside, v, 5.0, tape.heard)
        raw = {"em": v["em"], "looks": [x.raw() for x in looks], "heard": tape.on, "trades": tape.between(looks[0].t, looks[-1].t)}
        again = recount.fate(raw, v, 5.0)
        self.assertEqual({k: (got or {}).get(k) for k in again}, again)
        self.assertEqual(bool(got), bool(again))
        return got

    def heard(self, *trades):
        """A tape with these trades; None between them: the stream was cut."""
        tape = Tape()
        for x in trades:
            if x is None:
                tape.away = True
            else:
                tape.add(OPEN + 7200 + x[0], *x[1:])
                tape.mark(OPEN + 7200 + x[0])
        return tape

    def test_what_trades_as_price_jumps_onto_the_level_is_not_called_pulled(self):
        """The whole wall trades between the last look before price came and the first one with price there."""
        looks = self.way([20010, 20008, 20001, 19990, 19990, 19990, 19990], [1000, 1000, 0, 0, 0, 0, 0])
        tape = self.heard((0, 499, 1), *((2.5 + i / 10, 500.0, 2500) for i in range(10)), (13, 499, 1))
        got = self.both(looks, tape, visit(end=OPEN + 7200))
        self.assertEqual((got["before"], got["after"], got["traded"], got["told"], got["pulled"]), (25000, 0, 25000, "eaten", 0))

    def test_trades_that_were_not_heard_are_not_orders_pulled(self):
        looks, v = self.way([20010, 20008, 20001, 20001, 20001, 20001, 20001, 20001], [1000, 1000, 1000, 800, 500, 200, 200, 200]), visit(end=OPEN + 7200)
        a, b, z = (0, 499, 1), (7, 499, 1), (14, 499, 1)
        self.assertEqual(self.both(looks, self.heard(a, b, z), v)["told"], "pulled")            # heard all through, and nothing traded
        for name, tape in (("never on", self.heard()), ("a hole in the visit", self.heard(a, b, None, (9, 499, 1), z)), ("on again too late", self.heard((3, 499, 1), z)),
                           ("cut and not back", self.heard(a, b, None)), ("back with an old trade only", self.heard(a, b, None, (6, 499, 1)))):
            self.assertIsNone(B.orders(looks, tape.inside, v, 5.0, tape.heard), name)
        self.assertIsNotNone(self.both(looks, self.heard((-9, 499, 1), None, a, z, None, (20, 499, 1)), v))      # holes before and after it do not matter

    def test_a_look_whose_trades_are_still_on_their_way_waits(self):
        looks, v = self.way([20010, 20008, 20001, 20001, 20001, 20001, 20001, 20001], [1000] * 2 + [2000] * 5 + [100]), visit()
        got = self.both(looks, self.heard((0, 499, 1), (13.5, 499, 1)), v)
        self.assertEqual((got["to"], got["told"]), (OPEN + 7212, "stood"))
        looks[-1].t += 20                                         # no trade for over 15 seconds: the stream hangs
        tape = self.heard((0, 499, 1), (13.5, 499, 1))
        self.assertIsNone(B.orders(looks, tape.inside, v, 5.0, tape.heard))

    def test_a_start_or_a_pause_in_mid_visit(self):
        """Price was there before the first look, left and came again: what waited before is not known."""
        futs, v, none = [20012, 20010, 20001, 20001, 20001, 20001, 20001], visit(at=OPEN + 7200), lambda *a: 0
        self.assertIsNone(B.orders(self.way(futs, [1000] * 7, start=OPEN + 7400), none, v, 5.0))
        old = Look(look(OPEN + 7198, 20012))
        self.assertIsNone(B.orders([old, *self.way(futs, [1000] * 7, start=OPEN + 7220)], none, v, 5.0))
        self.assertIsNotNone(B.orders([old, *self.way(futs, [1000] * 7, start=OPEN + 7206)], none, v, 5.0))
        raw = {"em": 200.0, "looks": [x.raw() for x in [old, *self.way(futs, [1000] * 7, start=OPEN + 7220)]], "heard": [[0, 1e12]], "trades": []}
        self.assertEqual(recount.fate(raw, v, 5.0), {})

    def test_a_tape_cut_short_forgets_what_it_heard(self):
        with unittest.mock.patch.object(B, "MOST_TRADES", 10):
            tape = self.heard(*((i, 500, 1) for i in range(11)))
        self.assertEqual((tape.heard(OPEN + 7200, OPEN + 7205), tape.heard(OPEN + 7201, OPEN + 7205)), (None, OPEN + 7205))

    def test_the_zone_moves_with_the_ratio_of_the_two_markets(self):
        looks = [Look(look(100 + 2 * i, 20001)) for i in range(3)]
        x = look(106, 20001)
        x["fut"] = 20041.0                                     # the futures ran ahead of the ETF by 40 points
        looks += [Look(x), Look(look(108, 20001)), Look(look(110, 20001)), Look(look(112, 20001))]
        v = visit(at=102)
        tape = Tape()
        for t, p, n in ((105, 500.1, 1), (107, 500.1, 2), (107, 499.0, 4)):
            tape.add(t, p, n)
        self.assertEqual(B.orders(looks, tape.inside, v, 5.0)["traded"], 1 + 4)

    def test_a_reach_that_cuts_the_zone(self):
        looks = self.way([20010, 20008, 20001, 20001, 20001, 20001, 20001, 20008], [1000] * 8)
        looks[7] = Look(look(OPEN + 7214, 20030, reach=.5))      # 500.25 to 501.25: the level is out of the book's sight
        got = B.orders(looks, lambda *a: 0, visit(end=OPEN + 7200), 5.0)
        self.assertEqual(got["to"], OPEN + 7212)                  # the last one that shows all of it
        looks[1] = Look(look(OPEN + 7202, 20030, reach=.8))      # 499.95 up: half of it
        self.assertIsNone(B.orders(looks, lambda *a: 0, visit(end=OPEN + 7200), 5.0))
        self.assertIsNone(looks[1].shares(1, *looks[1].zone(V, 5.0)))

    def test_looks_that_came_too_late_or_too_few(self):
        looks = self.way([20010, 20008, 20001, 20001, 20001, 20001, 20001], [1000] * 7)
        v, none = visit(end=OPEN + 7200), lambda *a: 0
        self.assertIsNotNone(B.orders(looks, none, v, 5.0))
        self.assertIsNone(B.orders(looks[:-1], none, v, 5.0))      # four looks with price there
        self.assertIsNone(B.orders(looks[2:], none, v, 5.0))       # none from before
        late = [Look(look(OPEN + 7191.9, 20010)), *looks[2:]]
        self.assertIsNone(B.orders(late, none, v, 5.0))            # 12 seconds before
        self.assertIsNone(B.orders([], none, v, 5.0))

    def test_from_below_the_offers_and_up_to_the_decision(self):
        futs = [19990, 19992, 19999, 19999, 19999, 19999, 19999, 19999]
        looks = [Look(look(OPEN + 7200 + 10 * i, f, buy=9, sell=100 * (i + 1))) for i, f in enumerate(futs)]
        got = B.orders(looks, lambda *a: 0, visit(end=OPEN + 7200, above=False), 5.0)      # that minute ends at the seventh look
        self.assertEqual((got, B.orders(looks[:6], lambda *a: 0, visit(end=OPEN + 7200, above=False), 5.0)), (None, None))
        got = B.orders(looks, lambda *a: 0, visit(above=False), 5.0)
        self.assertEqual((got["before"], got["to"]), (25 * 200, OPEN + 7270))

    def test_which_trades_count(self):
        self.assertTrue(all(B.counts(500, 1, x, f) for x in "QP" for f in ("@", "@F I", "", "@ TI", "E", "Y")))
        self.assertFalse(any(B.counts(500, 1, "Q", f) for f in ("@O", "6", "M", "W", "@Z", "4", "U", "C")))
        self.assertFalse(any(B.counts(500, 1, x, "@") for x in ("D", "K", "", "QP")))
        self.assertFalse(B.counts(0, 1, "Q", "@") or B.counts(500, 0, "Q", "@"))

    def test_waiting_against_the_last_hour(self):
        hour = [look(1000 + 10 * i, V + 100 + i, buy=400, sell=100) for i in range(60)]
        pairs = [(x, x.sides()) for x in map(Look, hour)]
        now = look(1700, V + 10, buy=1000, sell=50)
        got = B.waits([Look(now)], pairs, [V, V + 20, V - 500], 5.0)
        self.assertEqual([(x["price"], x["side"], x["times"]) for x in got], [(V, 1, 2.5), (V + 20, -1, .5)])
        self.assertIsNone(B.waits([Look(now)], pairs[1:], [V], 5.0)[0]["times"])      # 59 looks
        self.assertEqual(B.waits([Look(look(1690 + i, V + 10, buy=b, sell=50)) for i, b in enumerate((1000, 9000, 1000, 40, 1000))], pairs, [V], 5.0)[0]["times"], 2.5)      # one large order for a second, one gap
        for x in got:
            side, n, times = recount.waiting({"now": [Look(now).raw()], "looks": [Look(y).raw() for y in hour]}, x["price"], 5.0)
            self.assertEqual((side, n, round(times, 1)), (x["side"], x["shares"], x["times"]))

    def test_one_order_is_not_hundreds_of_times_the_usual_because_price_moved_away(self):
        """Seen at night on 30 Dec 2026: the same order, a few points farther from the price, read as hundreds of times the usual. Sizes made up."""
        def night(t, fut, wall=0):                          # 60 shares a cent up to 7 points from the middle, one farther out
            got = look(t, fut, buy=1, sell=1, reach=1.5)
            near = lambda p: abs(p - got["mid"]) * got["fut"] / got["mid"] < 7
            rows = [[s, p, 60 if near(p) else 1] for s, p, _ in got["rows"]]
            if wall:
                p = min((r[1] for r in rows if r[0] < 0), key=lambda p: abs(p * got["fut"] / got["mid"] - V))
                rows = [[s, q, n + (wall if s < 0 and q == p else 0)] for s, q, n in rows]
            return dict(got, rows=rows)
        hour = [night(1000 + 10 * i, V - 40) for i in range(60)]
        pairs, seen = [(x, x.sides()) for x in map(Look, hour)], []
        for away in (4, 12, 40):
            now = night(1700, V - away, wall=6000)
            x, = B.waits([Look(now)], pairs, [V], 5.0)
            seen.append(x["times"])
            _, n, times = recount.waiting({"now": [Look(now).raw()], "looks": [Look(y).raw() for y in hour]}, V, 5.0)
            self.assertEqual((n, round(times, 1)), (x["shares"], x["times"]))
        self.assertLess(max(seen) / min(seen), 8, seen)
        self.assertLess(max(seen), 60, seen)

    def test_a_look_is_kept_whole(self):
        got = look(5, V, size={499.9: 7})
        back = Look(got).raw()
        self.assertEqual((sorted(back["rows"]), back["reach"], back["mid"]), (sorted([s, p, n] for s, p, n in got["rows"]), got["reach"], got["mid"]))
        self.assertLess(len(Look(look(5, V, reach=.6))._rows), 1000)

    def test_trades_in_the_order_of_their_time(self):
        t = Tape()
        for x in (3, 1, 2, 2, 9):
            t.add(x, 500 + x, x)
        self.assertEqual(t.between(1, 9), [(2, 502, 2), (2, 502, 2), (3, 503, 3), (9, 509, 9)])


class Component(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root, self.first, self.now, self.on = Path(self.tmp.name), OPEN + 7200, OPEN + 7200 + 3600.0, True
        self.watching = {"tests": [dict(visit(self.first, self.first + 300, ended="turned"), names=["P1"], turned=V + 50)], "visits": [], "stopped": None}
        self.asked = []
        self.part = LevelBubbles(lambda m, d: (200, self.watching), lambda m: None, lambda: self.root, lambda: self.on, lambda: self.now, self.archive)

    def tearDown(self):
        self.tmp.cleanup()

    def archive(self, days):
        self.asked.append(sorted(days))
        return {(m, d): {k: 40 for k in range(B.hours(d)[0], B.hours(d)[2], 60)} for m in B.BAND for d in days}

    def save(self, a, z, since=None, ahead=0.0, n=10, skip=lambda t: False):
        """The files of the feed from a to z, one a minute, as this PC would write them with its clock ahead."""
        since = (LO - 100 if since is None else since) + ahead
        for k in range(int(a), int(z), 60):
            at = datetime.fromtimestamp(k + 60 + ahead, timezone.utc)
            folder = self.root / at.astimezone(B.marketcal.NY).date().isoformat()
            folder.mkdir(exist_ok=True)
            price = V if k >= self.first else V + 100
            rows = [[(k + s) * 1000, price, 3 * n if k >= self.first else n, None, None] for s in (0, 30, 59) if not skip(k + s)]
            f = folder / f"{at.astimezone(B.marketcal.NY):%H%M%S}.json.gz"
            f.write_bytes(gzip.compress(json.dumps({"saved_at": at.isoformat(), "since": datetime.fromtimestamp(since, timezone.utc).isoformat(), "NQ": rows, "ES": []}).encode()))

    def read(self):
        self.part.feed(self.part.today()).read()
        self.part.fill(self.part.today())

    def one(self, d=None, **k):
        code, a = self.part.answer("NQ", d, **k)
        self.assertEqual(code, 200)
        return a

    def test_the_whole_answer(self):
        self.assertEqual(self.one()["why"], "the day's futures trades are being read")      # no page waits for the first reading
        self.save(self.first - 4200, self.first + 1200)
        self.read()
        a = self.one()
        self.assertEqual((a["live"], a["asof"], a["symbol"], a["login"], a["waiting"], a["why"]), (True, self.first + 1140, "QQQ", True, None, None))
        self.assertEqual(a["bubbles"], [{"price": V, "from": "above", "at": self.first, "end": self.first + 300, "ended": "turned", "n": 1, "names": ["P1"], "heavy": False,
                                         "t": self.first + 150, "size": 450, "usual": 150, "shape": 1.0, "times": 3.0, "why": None, "orders": None}])
        self.assertEqual(self.one(D + timedelta(days=9))["day"], D.isoformat())      # never a day that has not come
        self.assertEqual(len(self.asked[0]), 5)
        self.watching["tests"][0].update(end=None, ended=None)
        size = self.one()["bubbles"][0]["size"]
        self.save(self.first + 1200, self.first + 1500, n=20)
        self.read()
        self.assertGreater(self.one()["bubbles"][0]["size"], size)                    # an open visit's numbers move

    def test_a_clock_four_seconds_ahead_changes_nothing(self):
        got = []
        for ahead in (0.0, 4.0):
            for f in self.root.rglob("*.gz"):
                f.unlink()
            self.part._feeds.clear()
            self.save(self.first - 4200, self.first + 1200, ahead=ahead)
            self.now = self.first + 1200 + ahead
            self.read()
            got.append(self.one())
        self.assertEqual(got[0], got[1])

    def test_a_hole_in_the_feed(self):
        gone = self.first - 1800
        self.save(self.first - 4200, gone)
        self.save(gone + 120, self.first + 1200, since=gone + 100, ahead=4)
        self.read()
        f = self.part.feed(D)
        self.assertEqual(sorted(k - gone for k in f.cut), [-60, 0, 60])              # from the last trade known to the new connection
        self.assertEqual(self.one()["bubbles"][0]["times"], 3.0)                      # the prices watched meanwhile are left out
        self.watching["tests"][0].update(at=gone - 120, end=gone)
        self.assertIn("away", self.one()["bubbles"][0]["why"])

    def test_a_file_that_cannot_be_read_is_a_hole(self):
        self.save(self.first - 4200, self.first + 1200)
        f = sorted((self.root / D.isoformat()).glob("*.gz"))[-60]
        f.write_bytes(b"no gzip")
        with self.assertLogs("gexpro.level_bubbles", "WARNING"):
            self.read()
        self.assertTrue(self.part.feed(D).cut)

    def test_a_page_that_asks_while_files_are_read_takes_no_uncounted_minute_for_whole(self):
        self.save(self.first - 4200, self.first + 120)
        self.read()
        f, had, pack, seen = self.part.feed(D), self.part.feed(D).newest(), B.pack, []
        self.save(self.first + 120, self.first + 1200)
        with unittest.mock.patch.object(B, "pack", lambda count: (seen.append(f.newest()), pack(count))[1]):
            f.read()
        self.assertEqual((set(seen), f.newest()), ({had}, self.first + 1080))

    def test_a_clock_that_is_behind_ends_a_hole_too_early(self):
        gone = self.first - 1800
        self.save(self.first - 4200, gone)
        self.save(gone + 60, self.first + 1200, since=gone + 61, ahead=-2)          # back a second into the minute, written down as before it
        self.read()
        self.assertIn(gone + 60, self.part.feed(D).cut)

    def test_late_trades_find_their_minute(self):
        self.save(self.first - 4200, self.first + 1200)
        self.read()
        f = self.part.feed(D)
        had, k = f.total["NQ"][self.first], self.first
        f._file({"NQ": [[(k + 10) * 1000, V, 5, None, None]]}, f._heard + 60, LO)
        f.read()
        self.assertEqual((f.total["NQ"][k], f.close["NQ"][k]), (had + 5, V))

    def feed_looks(self, t0, futs, every=2.0):
        for i, f in enumerate(futs):
            self.part.look("NQ", look(t0 + every * i, f))

    def test_orders_and_waiting_and_the_recount(self):
        self.save(self.first - 4200, self.first + 1200)
        self.read()
        self.now = self.first + 1200
        self.feed_looks(self.first - 900, [V + 10] * 89, 10)
        self.feed_looks(self.first - 4, [V + 10, V + 8] + [V + 1] * 30 + [V + 9])
        for i in range(-10, 61):
            self.part.trade("SPY", self.first + i, 600.0, 100, "P", "@")                 # the stream is heard all through
        for i in range(50):
            self.part.trade("QQQ", self.first + i, 500.0, 100, "Q", "@")
            self.part.trade("QQQ", self.first + i, 500.0, 100, "D", "@")
        a = self.one(at=[V, V - 9000], raw=self.first)
        o = a["bubbles"][0]["orders"]
        self.assertEqual((o["before"], o["after"], o["traded"], o["told"]), (25000, 25000, 5000, "stood"))
        self.assertEqual([(x["price"], x["side"], x["times"]) for x in a["waiting"]["list"]], [(V, 1, 1.0)])
        self.assertEqual({k: o[k] for k in ("before", "after", "traded", "told", "pulled", "to")}, recount.fate(a["raw"][0], a["bubbles"][0], 5.0))
        self.assertEqual(a["raw"][0]["looks"][0]["t"], self.first - 2)                        # the look from before the visit
        self.assertNotIn("raw", self.one())
        self.on = False
        self.assertEqual((self.one()["waiting"], self.one()["login"]), (None, False))      # no login: nothing waits
        self.on, self.now = True, self.now + B.FRESH_S + 1
        self.assertIsNone(self.one()["waiting"])                                             # nor after the last look got old
        self.part.look("NQ", look(self.first - 5, V))                                        # older than the newest: says nothing
        self.part.look("NQ", {"t": self.first + 99, "rows": [], "why": "shut"})
        self.assertEqual(self.part.looks["NQ"][-1].fut, V + 9)

    def test_a_stream_that_was_cut_in_the_visit(self):
        for cut in (False, True):
            self.part._new_day()
            self.feed_looks(self.first - 4, [V + 10, V + 8] + [V + 1] * 9)
            self.save(self.first - 4200, self.first + 1200)
            for i in range(-5, 20):
                if cut and i == 6:
                    self.part.cut()
                self.part.trade("QQQ", self.first + i, 500.0, 100, "Q", "@")
            self.read()
            self.assertEqual(self.one()["bubbles"][0]["orders"] is None, cut)

    def test_a_look_counts_by_the_moment_all_of_it_stood(self):
        """One exchange has not changed for a while: its own time stands, what moomoo sent goes on."""
        for i in range(3):
            self.part.look("NQ", dict(look(self.first - 20, V), at=self.first + i))
        self.part.look("NQ", dict(look(self.first + 9, V), at=self.first + 2))
        self.assertEqual([x.t for x in self.part.looks["NQ"]], [self.first, self.first + 1, self.first + 2])

    def test_a_new_day_and_a_past_one(self):
        self.feed_looks(self.first - 4, [V + 10, V + 8] + [V + 1] * 9)
        for i in (-5, 1, 20):
            self.part.trade("QQQ", self.first + i, 500.0, 100, "Q", "@")
        self.save(self.first - 4200, self.first + 1200)
        self.now = B.hours(D + timedelta(days=1))[0] - 60                                    # the halt: still this day
        self.read()
        self.assertTrue(self.one()["bubbles"][0]["orders"])
        self.now += 120
        a = self.one(D)
        self.assertEqual((a["live"], a["waiting"], a["bubbles"][0]["orders"], a["bubbles"][0]["times"]), (False, None, None, 3.0))
        self.part.trade("SPY", self.now, 600.0, 100, "P", "@")
        self.assertEqual((len(self.part.looks["NQ"]), len(self.part.tapes["QQQ"].t), len(self.part.tapes["SPY"].t)), (0, 0, 1))

    def test_a_past_day_is_read_once_and_few_are_kept(self):
        self.save(self.first - 4200, self.first + 1200)
        self.now += 5 * 86400
        self.assertEqual(self.one(D)["bubbles"][0]["times"], 3.0)
        f = self.part.feed(D)
        self.one(D)
        self.assertIs(self.part.feed(D), f)
        for i in range(2, 9):
            self.part.feed(D - timedelta(days=i))
        self.assertLessEqual(len(self.part._feeds), B.DAYS)

    def test_no_feed_no_levels_and_a_wrong_question(self):
        self.part.saved = lambda: None
        a = self.one()
        self.assertEqual((a["why"], a["bubbles"][0]["times"], a["bubbles"][0]["size"]), ("the live feed of the futures is not switched on", None, None))
        self.part.watch = lambda m, d: (503, {"why": "not ready"})
        self.assertEqual((self.one()["why"], self.one()["bubbles"]), ("not ready", []))
        for q in ({"market": ["CL"]}, {"market": ["NQ"], "day": ["x"]}, {"at": ["1,b"]}, {"at": ["nan"]}, {"at": ["-1"]}):
            self.assertEqual(self.part.page(q)[0], 400, q)
        self.assertEqual(self.part.page({"market": ["ES"], "at": ["1,2"]})[0], 200)
        self.assertEqual((self.part.build_static(self.root, self.root), self.part.sources()), ({}, []))

    def test_an_archive_that_fails_is_asked_again_later_and_nothing_is_written(self):
        def fails(days):
            raise OSError("no git")
        self.save(self.first - 4200, self.first + 1200)
        had, self.part.archived = sorted(self.root.rglob("*")), fails
        with self.assertLogs("gexpro.level_bubbles", "WARNING"):
            self.read()
        self.assertIn("3 earlier days", self.one()["bubbles"][0]["why"])
        self.part.archived = self.archive
        self.part._again.clear()
        self.read()
        self.assertEqual(self.one()["bubbles"][0]["times"], 3.0)
        self.feed_looks(self.first, [V] * 9)
        self.assertEqual(sorted(self.root.rglob("*")), had)

    def test_the_recount_finds_a_wrong_number(self):
        rng = random.Random(3)
        self.save(self.first - 4200, self.first + 1200, n=7, skip=lambda t: rng.random() < .2)
        self.read()
        a, f = self.one(), self.part.feed(D)
        by = {k: [(k + i, p * .25, cum[i + 1] - cum[i]) for i, p in enumerate(ps)] for k, (ps, cum) in f.by["NQ"].items()}
        vol = [((D - timedelta(days=i)).isoformat(), {k: 100 for k in range(LO - OPEN, CLOSE - OPEN, 60)}) for i in range(1, 6)]
        c = recount.Count("NQ", LO, D.isoformat(), by, [], vol)
        self.assertEqual(recount.differences(a, self.watching, c, {}), [])
        for k, x in (("size", 9), ("times", 9.9), ("usual", 9), ("heavy", True), ("why", "x")):
            bad = json.loads(json.dumps(a))
            bad["bubbles"][0][k] = x
            self.assertTrue(recount.differences(bad, self.watching, c, {}), k)


if __name__ == "__main__":
    unittest.main()
