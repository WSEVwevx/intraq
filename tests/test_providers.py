"""What every source shares (gexsys/providers/base.py: the rate limit, refusals) and the CSV adapter."""
import unittest
from pathlib import Path

from gexsys.providers.base import ProviderError, RateLimiter
from gexsys.providers.csvfile import CsvProvider

DATA = Path(__file__).parent / "data"


class TestLimiter(unittest.TestCase):
    def test_rate_limiter_spacing(self):
        t = [0.0]
        slept = []
        rl = RateLimiter(120, clock=lambda: t[0], sleep=slept.append)
        rl.wait()
        rl.wait()
        rl.wait()
        self.assertEqual(slept, [0.5, 1.0])

    def test_rate_limiter_says_what_is_free(self):
        t = [100.0]
        rl = RateLimiter(60, clock=lambda: t[0], sleep=lambda d: t.__setitem__(0, t[0] + d), burst=3)
        said = [rl.free()]
        for _ in range(4):
            rl.wait()
            said.append(rl.free())
        self.assertEqual(said, [3.0, 2.0, 1.0, 0.0, 0.0])        # the fourth waited for its turn
        t[0] += 1.5
        self.assertEqual(rl.free(), 1.5)
        t[0] += 60
        self.assertEqual(rl.free(), 3.0)

    def test_rate_limiter_burst_keeps_the_average_rate(self):
        t = [0.0]
        slept = []
        rl = RateLimiter(6, clock=lambda: t[0], sleep=lambda d: (slept.append(d), t.__setitem__(0, t[0] + d)), burst=2)
        for _ in range(8):
            rl.wait()
        self.assertEqual(slept[:1], [10.0])                     # the first two go together, the third waits
        self.assertLessEqual(t[0], 60.0)
        self.assertGreaterEqual(t[0], 60.0)                     # 8 requests still take 60 s: 6 per minute after the burst
        t[0] += 600                                             # idle: the bucket refills to 2, never more
        slept.clear()
        for _ in range(3):
            rl.wait()
        self.assertEqual(slept, [10.0])


class TestCsv(unittest.TestCase):
    def test_csv_fixture(self):
        s = CsvProvider(str(DATA / "es_fop_sample.csv")).fetch_snapshot("ES_FOP")
        self.assertEqual(len(s.contracts), 9)
        self.assertEqual(s.spot, 5860.25)
        self.assertEqual(s.source_kind.value, "FUT")
        self.assertTrue(any("unparseable" in w for w in s.warnings))
        q = [c for c in s.contracts if c.root == "ES"][0]
        self.assertEqual(q.expiration.hour, 9)                # quarterly ES options: 09:30 ET SOQ

    def test_missing_file(self):
        with self.assertRaises(ProviderError):
            CsvProvider("nope.csv").fetch_snapshot("ES_FOP")


if __name__ == "__main__":
    unittest.main()
