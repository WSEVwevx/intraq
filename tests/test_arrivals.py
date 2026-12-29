"""gexsys/arrivals.py: in which session a large block of open interest came. Made-up files in OCC's own form."""
import gzip
import os
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from gexsys import arrivals as A
from gexsys import marketcal

HEAD = "Series Search Results for NDX\r\n\r\nProductSymbol\tyear\tMonth\tDay\tInteger\tDec\tC/P\tCall\tPut\tPosition Limit\t\r\n"


def text(rows):
    return HEAD + "".join(f"{r}  \t\t{e.year}\t{e.month:02d}\t{e.day:02d}\t{int(k)}\t{round(1000 * (k % 1)):03d}\tC P \t{c}\t{p}\t0\r\n" for r, e, k, c, p in rows)


def day(n):
    return date(2026, 12, n)


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raw = Path(tmp.name)

    def save(self, folder, name, rows, at):
        f = self.raw / folder / f"occ_NDX-{name}.txt.gz"
        f.parent.mkdir(exist_ok=True)
        f.write_bytes(gzip.compress(text(rows).encode()))
        t = datetime(2026, 12, *at, tzinfo=marketcal.NY).timestamp()
        os.utime(f, (t, t))

    def rows(self, n, calls):
        """A session's file: one option that expired in it, and the call that is asked about."""
        return [("NDXP", day(n), 100, 7, 0), ("NDX", date(2027, 1, 15), 21000, calls, 3), ("2NDX", day(1), 5, 9, 9)]

    def test_a_file_is_for_the_session_of_its_earliest_listed_expiration(self):
        self.assertEqual(A.read(text(self.rows(17, 83)), "NDX"),
                         (day(17), {"NDXP 2026-12-17 C 100": 7, "NDX 2027-01-15 C 21000": 83, "NDX 2027-01-15 P 21000": 3}))
        self.assertEqual(A.read(text(self.rows(19, 83)), "NDX"), (None, {}))                              # a Saturday
        self.assertEqual(A.read("nothing", "NDX"), (None, {}))

    def test_the_block_came_in_the_session_not_on_the_day_it_was_read(self):
        self.save("20261218", "aa", self.rows(17, 83), (17, 23, 41))
        self.save("20261219", "aa", self.rows(17, 83), (18, 20, 7))           # Friday evening, still Thursday's
        self.save("20261219", "bb", self.rows(18, 5200), (18, 23, 55))
        self.save("20261220", "bb", self.rows(18, 5200), (20, 13, 18))
        self.save("20261222", "cc", self.rows(21, 5196), (21, 22, 32))
        self.assertEqual([d for d, _ in A.sessions(self.raw, "NDX")], [day(17), day(18), day(21)])
        got = A.table(self.raw, ("NDX", "SPX"))
        self.assertEqual(got, {"NDX": {"from": "2026-12-17", "to": "2026-12-21", "sessions": 3,
                                       "came": {"NDX 2027-01-15 C 21000": [5196, 5117, "2026-12-17", "2026-12-18", [], 5117]}}})
        self.assertEqual(A.table(self.raw, ("NDX",), until=datetime(2026, 12, 18, 21, 0, tzinfo=marketcal.NY))["NDX"]["to"], "2026-12-17")      # what was here by then

    def test_a_missing_session_leaves_two_days_open_for_it(self):
        self.save("20261217", "aa", self.rows(16, 83), (16, 23, 0))
        self.save("20261219", "bb", self.rows(18, 5200), (18, 23, 55))
        self.assertEqual(A.table(self.raw, ("NDX",))["NDX"]["came"]["NDX 2027-01-15 C 21000"][2:4], ["2026-12-16", "2026-12-18"])

    def test_the_sessions_copied_from_the_archive_share_a_name(self):
        self.save("20261203", "raw", self.rows(2, 10), (11, 17, 40))
        self.save("20261204", "raw", self.rows(3, 900), (11, 17, 40))
        self.assertEqual([d for d, _ in A.sessions(self.raw, "NDX")], [day(2), day(3)])
        self.assertEqual([d for d, _ in A.sessions(self.raw, "NDX", most=1)], [day(3)])

    def test_a_broken_file_and_one_from_the_future_are_left_out(self):
        self.save("20261218", "aa", self.rows(17, 83), (17, 23, 41))
        self.save("20261219", "bb", self.rows(21, 5200), (18, 23, 55))        # a session that had not closed when it was fetched
        (self.raw / "20261219" / "occ_NDX-cc.txt.gz").write_bytes(b"no gzip")
        self.assertEqual([d for d, _ in A.sessions(self.raw, "NDX")], [day(17)])


class Came(unittest.TestCase):
    X = "NDX 2027-01-15 C 21000"

    def of(self, *open_interest, **others):
        """The table's row for one contract with so much open in one session after the other."""
        days = [(day(7 + i), {k: n[i] for k, n in {self.X: open_interest, **others}.items() if n[i]}) for i in range(len(open_interest))]
        return A.came(days).get(self.X)

    def test_what_came_in_one_session(self):
        self.assertEqual(self.of(100, 100, 1100, 1090), [1090, 1000, "2026-12-08", "2026-12-09", [], 1000])
        self.assertEqual(self.of(0, 500), [500, 500, "2026-12-07", "2026-12-08", [], 500])              # a new contract
        self.assertEqual(self.of(0, 600, 1000), [1000, 600, "2026-12-07", "2026-12-08", [], 600])       # six tenths
        self.assertEqual(self.of(0, 599, 1000), [1000])                      # over several sessions
        self.assertEqual(self.of(1000, 1500, 2000, 2500), [2500])            # it grew
        self.assertIsNone(self.of(0, 99))                                    # too few contracts
        self.assertIsNone(self.of(0, 500, 0))                                # gone again

    def test_what_has_been_closed_since_does_not_count(self):
        self.assertEqual(self.of(0, 3000, 200, 1200, 2000), [2000])          # 200 of the 3,000 at most are left, the rest is newer
        self.assertEqual(self.of(0, 3000, 200, 2200), [2200, 2000, "2026-12-09", "2026-12-10", [], 2000])
        self.assertEqual(self.of(0, 3000, 900), [900, 900, "2026-12-07", "2026-12-08", [], 3000])       # 900 are left of a rise of 3,000

    def test_what_was_open_before_the_record_begins(self):
        self.assertEqual(self.of(5000, 5000, 5010), [5010, 5000])
        self.assertEqual(self.of(5000, 3000, 5000), [5000, 3000])            # so much of it at most has stood all along
        self.assertEqual(self.of(5000, 2100, 3000, 5000), [5000])            # neither six tenths old nor from one session
        self.assertEqual(self.of(5000, 2000, 5000)[1:4], [3000, "2026-12-08", "2026-12-09"])
        self.assertIsNone(self.of(50, 50))

    def test_the_same_number_at_another_strike_is_probably_one_spread(self):
        at = lambda strike, right="P", e="2027-01-15": f"NDX {e} {right} {strike}"
        got = self.of(0, 1500, 1500, **{at(26000): (10, 1512, 1512), at(25000): (0, 1530, 1530), at(24000, e="2027-01-08"): (0, 1500, 1500), at(23000): (0, 0, 1500)})
        self.assertEqual(got[4], [["P", 26000.0]])                           # within 1%, the same expiration, the same session
        many = {at(20000 + i): (0, 1500, 1500) for i in range(4)}
        self.assertEqual(self.of(0, 1500, 1500, **many)[4], [])              # four others: a number that common says nothing

    def test_an_expiration_the_levels_cannot_hold_is_left_out(self):
        far = "NDX 2027-02-19 C 21000"
        self.assertEqual(A.came([(day(7), {}), (day(8), {far: 900})]), {})
        self.assertEqual(list(A.came([(date(2027, 1, 7), {}), (date(2027, 1, 8), {far: 900})])), [far])


class Kept(Files):
    def test_it_is_made_again_when_another_file_is_there(self):
        self.save("20261218", "aa", self.rows(17, 83), (17, 23, 41))
        self.save("20261219", "bb", self.rows(18, 5200), (18, 23, 55))
        keep, made = self.raw.parent / f"{self.raw.name}-kept" / "came.json", []
        self.addCleanup(lambda: (keep.unlink(), keep.parent.rmdir()))
        go = lambda: A.kept(self.raw, keep, lambda name, *a: made.append(name) or A.table(*a))
        first = go()
        self.assertEqual(first["NDX"]["came"]["NDX 2027-01-15 C 21000"][:2], [5200, 5117])
        self.assertEqual((go(), made), (first, ["gexsys.arrivals:table"]))
        self.save("20261222", "cc", self.rows(21, 5196), (21, 22, 32))
        self.assertEqual((go()["NDX"]["to"], len(made)), ("2026-12-21", 2))
        keep.write_text("half a file", encoding="utf-8")
        self.assertEqual((go()["NDX"]["to"], len(made)), ("2026-12-21", 3))

    def test_a_pc_without_the_files_has_no_table_and_starts_nothing(self):
        keep = self.raw / "came.json"
        self.assertEqual(A.kept(self.raw / "nowhere", keep, self.fail), {})


if __name__ == "__main__":
    unittest.main()
