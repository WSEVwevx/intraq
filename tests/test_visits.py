"""gexpro/visits.py: what price did at a line. Made-up minutes; one em is 100 points and the line stands at 1,000, so far is 10 points,
at 1, back 25 and past 5."""
import random
import unittest

from gexpro import visits as V

EM, P, T0 = 100.0, 1000.0, 1_800_000_000 - 1_800_000_000 % 60


def bar(i, lo, hi):
    return [T0 + 60 * i, (lo + hi) / 2, hi, lo, (lo + hi) / 2]


def run(ranges, calcs, band=0.0):
    """ranges: (low, high) a minute; calcs: (seconds from the first minute, em, strikes that are lines at their own price)."""
    return V.through_day([bar(i, *r) for i, r in enumerate(ranges)], V.in_force([(T0 + t, em, [(k, k) for k in ks]) for t, em, ks in calcs]), band)


def day(ranges, *strikes, band=0.0):
    return run(ranges, [(-120, EM, strikes or (P,))], band)


def told(w):
    return [((v["at"] - T0) // 60, v["side"], v["ended"], None if v["end"] is None else (v["end"] - T0) // 60, v["n"]) for v in w.visits]


class OneVisit(unittest.TestCase):
    def test_from_above_it_turns(self):
        w = day([(1012, 1015), (1002, 1008), (1000.5, 1004), (1003, 1020), (1015, 1025)])
        self.assertEqual(told(w), [(2, 1, "turned", 4, 1)])                    # 1002 is not at it (within 1), 1025 is a quarter back
        self.assertEqual((w.visits[0]["price"], w.visits[0]["em"], w.visits[0]["far"]), (P, EM, P))

    def test_from_below_it_goes_through(self):
        self.assertEqual(told(day([(980, 990), (992, 999), (999, 1005), (1001, 1005.5)])), [(1, -1, "through", 3, 1)])   # 1005 is not past 5

    def test_through_in_the_minute_it_arrives(self):
        self.assertEqual(told(day([(1010, 1012), (994, 1011)])), [(1, 1, "through", 1, 1)])

    def test_the_minute_of_the_visit_does_not_turn_it(self):
        # its high can be from before price came down to the line
        w = day([(1030, 1040), (1000, 1031), (1001, 1024.9)])
        self.assertEqual(told(w), [(1, 1, None, None, 1)])
        self.assertEqual(told(day([(1030, 1040), (1000, 1031), (1001, 1025)])), [(1, 1, "turned", 2, 1)])

    def test_both_in_one_minute_is_through(self):
        self.assertEqual(told(day([(1010, 1012), (1000, 1008), (994, 1030)])), [(1, 1, "through", 2, 1)])

    def test_a_price_that_never_was_far_is_no_visit(self):
        self.assertEqual(told(day([(1000, 1009), (995, 1004), (990.1, 1003)])), [])

    def test_a_minute_that_is_partly_far_is_not_far(self):
        self.assertEqual(told(day([(1009, 1020), (1000, 1008)])), [])

    def test_a_second_visit_needs_price_to_be_far_again(self):
        w = day([(1012, 1015), (1000, 1004), (1003, 1026), (1000, 1008), (1011, 1014), (1000, 1004), (994, 1001)])
        self.assertEqual(told(w), [(1, 1, "turned", 2, 1), (5, 1, "through", 6, 2)])

    def test_no_second_visit_while_the_first_is_under_way(self):
        w = day([(1012, 1015), (1000, 1004), (1011, 1014), (1000, 1004), (1003, 1026)])
        self.assertEqual(told(w), [(1, 1, "turned", 4, 1)])

    def test_nor_in_the_minute_it_ends(self):
        # far again, then back at the line and past it in one minute: that ends the first visit and is no second one
        w = day([(1012, 1015), (1000, 1004), (1011, 1014), (994, 1004), (995, 1003)])
        self.assertEqual(told(w), [(1, 1, "through", 3, 1)])

    def test_a_jump_over_the_line(self):
        # far on the other side at once: an order that rested there was filled and stopped, so leaving it out would flatter the trade
        self.assertEqual(told(day([(1012, 1015), (980, 989), (985, 999)])), [(1, 1, "through", 1, 1), (2, -1, None, None, 2)])
        self.assertEqual(told(day([(1012, 1015), (992, 996)])), [(1, 1, "through", 1, 1)])                   # near it on the other side: it came by


class TheCalculation(unittest.TestCase):
    def test_it_counts_a_minute_after_its_time_until_it_is_forty_minutes_old(self):
        def at(t, *calcs):
            force = V.in_force(calcs)
            return V.counting(force, [f[0] for f in force], T0 + t)
        c, late = (T0, EM, [(P, P)]), (T0 + 600, EM, [(P, P)])
        self.assertEqual([at(t, c) for t in (59, 60, 40 * 60, 40 * 60 + 1)], [None, c, c, None])
        self.assertIs(at(659, late, c), c)
        self.assertIs(at(660, late, c), late)

    def test_one_saved_late_counts_from_then_and_never_after_a_newer_one(self):
        first, slow = (T0, EM, [(P, P)], T0 + 20), (T0 + 300, EM, [(P, P)], T0 + 900.5)
        newer = (T0 + 600, EM, [(P, P)], T0 + 610)
        self.assertEqual(V.in_force([slow, first]), [(T0 + 60, first), (T0 + 900.5, slow)])
        self.assertEqual(V.in_force([slow, first, newer]), [(T0 + 60, first), (T0 + 660, newer)])

    def test_price_and_em_are_those_of_the_visit(self):
        # em doubles in the minute after: a quarter back is still 25 points
        w = run([(1012, 1015), (1000, 1004), (1003, 1026)], [(-120, EM, [P]), (60, 2 * EM, [P])])
        self.assertEqual(told(w), [(1, 1, "turned", 2, 1)])

    def test_without_a_calculation_none_begins_but_one_under_way_is_decided(self):
        w = run([(1012, 1015), (1000, 1004), (1003, 1020), (1024, 1039.5), (1003, 1004)], [(-39 * 60, EM, [P, 1040.0])])      # it ends with the second minute
        self.assertEqual(told(w), [(1, 1, "turned", 3, 1)])

    def test_only_the_minute_of_the_visit_asks_whether_it_is_a_line(self):
        way = [(1012, 1015), (1002, 1008), (1000, 1004)]
        self.assertEqual(told(run(way, [(-120, EM, [900.0]), (60, EM, [P])])), [(2, 1, None, None, 1)])       # it became one while price was on its way
        self.assertEqual(told(run(way, [(-120, EM, [P]), (60, EM, [900.0])])), [])                              # it was none any more
        self.assertEqual(told(run(way + [(999, 1003)], [(-120, EM, [900.0]), (120, EM, [P])])), [])             # it came to price, not price to it

    def test_a_strike_that_the_etf_ratio_moves_is_the_same(self):
        w = run([(1012, 1015), (1000, 1004), (1003, 1026), (1012, 1015), (1000.2, 1004)], [(-120, EM, [P]), (60, EM, [P + .2])])
        self.assertEqual([(v["n"], v["strike"]) for v in w.visits], [(1, P), (2, P + .2)])

    def test_strikes_less_than_a_band_apart_are_one_place(self):
        way = [(980, 985), (993, 999), (1001, 1004), (1005, 1009), (1016, 1019)]
        self.assertEqual([(v["strike"], v["n"]) for v in day(way, P, 1008.0).visits], [(P, 1), (1008.0, 1)])
        self.assertEqual([(v["strike"], v["n"], v["ended"]) for v in day(way, P, 1008.0, band=8.5).visits], [(P, 1, "through")])     # still under way when 1,008 is reached
        w = day(way + [(1019, 1022), (1008, 1010)], P, 1008.0, band=8.5)
        self.assertEqual([(v["strike"], v["side"], v["n"]) for v in w.visits], [(P, -1, 1), (1008.0, 1, 2)])


class AHoleInThePrices(unittest.TestCase):
    def go(self, missing):
        """On the way to 1,000 and at 1,040 in the second minute; then so many minutes without a price."""
        bars = [bar(0, 1012, 1025), bar(1, 1012, 1039.5)] + [bar(2 + missing + i, *r) for i, r in enumerate([(1000, 1004), (1003, 1026)])]
        return V.through_day(bars, V.in_force([(T0 + t, EM, [(P, P), (1040.0, 1040.0)]) for t in (-120, 600)]))

    def test_fifteen_missing_minutes_change_nothing(self):
        self.assertEqual([(v["strike"], v["ended"]) for v in self.go(15).visits], [(1040.0, "turned"), (P, "turned")])

    def test_after_sixteen_the_visit_is_cut_and_the_way_begins_anew(self):
        w = self.go(16)
        self.assertEqual([(v["strike"], v["ended"], (v["end"] - T0) // 60) for v in w.visits], [(1040.0, "cut", 1)])
        self.assertEqual((w.open, len(w.path)), ([], 2))


class WhatAPageAsks(unittest.TestCase):
    def test_the_prices_that_change_something(self):
        w = day([(1012, 1015)], P, 1200.0, 1013.0)                                              # above the first, below the second, at the third
        self.assertEqual(V.changes_at(w), [1001.0, 1199.0])
        w = day([(1012, 1015), (1000, 1004)])
        self.assertEqual(V.changes_at(w), [995.0, 1025.0])                                       # through past one, turned from the other on
        self.assertEqual(V.ends(w.visits[0]), (1025.0, 995.0))
        w = day([(1012, 1015), (1000, 1004), (1003, 1026)])
        self.assertEqual(V.changes_at(w), [])

    def test_an_exact_touch_does_not_hang_on_rounding(self):
        p, em = 100.1 * 3, 0.7 * 3                                                                      # neither is a round number in a computer
        minute = lambda low, high: [0, low, high, low, high]
        self.assertEqual([V.far(minute(p + .1 * em * k, p + 9), p, em) for k in (1, .999)], [1, 0])
        self.assertEqual([V.reaches(minute(p + .01 * em * k, p + 9), p, em, 1) for k in (1, 1.001)], [True, False])
        self.assertEqual([V.decided(minute(p - .05 * em * k, p), p, em, 1, False) for k in (1, 1.001)], [None, "through"])
        self.assertEqual([V.decided(minute(p, p + .25 * em * k), p, em, 1, False) for k in (1, .999)], ["turned", None])
        for i in range(200):
            q, e = p + i * .37, em + i * .013
            self.assertEqual((V.far(minute(q + .1 * e, q + 99), q, e), V.decided(minute(q - .05 * e, q), q, e, 1, False), V.decided(minute(q, q + .25 * e), q, e, 1, False)), (1, None, "turned"))

    def test_where_it_changes_as_a_price_that_can_trade(self):
        self.assertEqual([V._tick(p, up, .25, past) for p, up, past in ((10.1, True, False), (10.1, False, False), (10.25, True, False), (10.25, False, False),
                                                                         (10.25, True, True), (10.25, False, True), (10.1, True, True), (10.1, False, True))],
                         [10.25, 10.0, 10.25, 10.25, 10.5, 10.0, 10.25, 10.0])
        self.assertEqual(V._tick(10.1, True, 0.0), 10.1)

    def test_a_visit_is_found_by_its_place(self):
        w = day([(1012, 1015), (1000, 1004), (1003, 1026)])
        self.assertIs(V.newest_at(w.visits, P + .2), w.visits[0])
        self.assertIsNone(V.newest_at(w.visits, 1010.0, 10))
        self.assertIs(V.newest_at(w.visits, 1009.0, 10), w.visits[0])

    def test_a_running_minute_is_forgotten_with_the_copy(self):
        w = day([(1012, 1015), (1000, 1004)])
        c = w.copy()
        c.minute(bar(2, 994, 1003), w.calc)
        self.assertEqual((told(c), told(w)), ([(1, 1, "through", 2, 1)], [(1, 1, None, None, 1)]))
        self.assertEqual((len(c.path), len(w.path), len(w.open)), (3, 2, 1))


def plain(bars, calcs, band):
    """The same rule once more, the long way from its words: every minute, every line of the calculation that counts, the whole way before it."""
    t, hi, lo = [b[0] for b in bars], [b[2] for b in bars], [b[3] for b in bars]
    begins = [0] * len(bars)                                                   # where the way that a minute belongs to begins
    for i in range(1, len(bars)):
        begins[i] = i if t[i] - t[i - 1] > 960 else begins[i - 1]
    place = lambda a, b: abs(a - b) < band or abs(a - b) <= .00022 * b
    out = []                                                                   # [at, strike, side, how, end, n]
    for i in range(len(bars)):
        known = [c for c in calcs if c[0] <= t[i] - 60 and c[3] <= t[i]]
        if not known or t[i] - known[-1][0] > 2400:
            continue
        for k, p, *_ in known[-1][2]:
            em = known[-1][1]
            was_far = [j for j in range(begins[i], i) if lo[j] - p >= em / 10 or p - hi[j] >= em / 10]
            if not was_far or lo[i] - p >= em / 10 or p - hi[i] >= em / 10:
                continue
            j = was_far[-1]
            above = lo[j] > p
            at = [x for x in range(j + 1, i + 1) if (lo[x] - p <= em / 100 if above else p - hi[x] <= em / 100)]
            if at != [i] or any(place(v[1], k) and v[0] <= t[i] and (v[4] is None or v[4] >= t[i]) for v in out):
                continue
            how = end = None
            for x in range(i, len(bars)):
                if begins[x] > i:
                    how, end = "cut", t[x - 1]
                    break
                past, back = (p - lo[x], hi[x] - p) if above else (hi[x] - p, p - lo[x])
                if past > em / 20 or x > i and back >= em / 4:
                    how, end = "through" if past > em / 20 else "turned", t[x]
                    break
            out.append([t[i], k, 1 if above else -1, how, end, 1 + sum(place(v[1], k) for v in out)])
    return out


class SecondCount(unittest.TestCase):
    def test_random_days(self):
        rnd, visits = random.Random(20261228), 0
        for n in range(120):
            x, bars, at = 1000.0, [], 0
            for i in range(200):
                at += 1 if rnd.random() > .02 else rnd.randint(2, 30)          # some minutes have no price
                a, b = x + rnd.gauss(0, 5), x + rnd.gauss(0, 5)
                bars.append(bar(at, round(min(a, b, x), 2) + .003, round(max(a, b, x), 2) + .003))       # never exactly on a border
                x = b
            strikes = sorted(rnd.sample(range(180, 221), 12))                  # some of them less than a band apart
            calcs = []
            for t in range(-600, 350 * 60, 900):
                if rnd.random() < .12:
                    continue                                                   # a calculation that did not come
                lines = [(5.0 * s, 5.0 * s) for s in rnd.sample(strikes, len(strikes)) if rnd.random() < .7] or [(1000.0, 1000.0)]
                calcs.append((T0 + t, rnd.choice((90.0, 100.0, 120.0)), lines, T0 + t + rnd.choice((20, 45, 70, 200))))
            band = rnd.choice((0.0, 11.0))
            w = V.through_day(bars, V.in_force(calcs), band)
            self.assertEqual([[v["at"], v["strike"], v["side"], v["ended"], v["end"], v["n"]] for v in w.visits], plain(bars, calcs, band), n)
            visits += len(w.visits)
        self.assertGreater(visits, 1000)


if __name__ == "__main__":
    unittest.main()
