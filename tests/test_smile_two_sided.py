"""The smile's own IV is solved only from a two-sided quote (bid above zero), as the Tradier provider and
tools/verify_tradier.py define it (docs/METHODOLOGY.md, "IV order"). NQ 14 Dec 2026 9:30:40 AM ET: far NDX calls with no
bid, an ask of a few dollars and an ORATS placeholder for an IV were solved from the middle of bid and ask, and net GEX
came out off the independent recount; with this rule the replay of that pass matches it."""
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from gexsys import engine, pricing
from gexsys.models import OptionContract, OptionType

NOW = datetime(2026, 12, 14, 14, 30, 40, tzinfo=timezone.utc)
EXP = datetime(2026, 12, 18, 21, 0, tzinfo=timezone.utc)
SNAP = SimpleNamespace(rate=0.04, div_yield=0.007, source="NDX", underlying="NDX", source_kind="index")


def call(k, bid, ask):
    return OptionContract(symbol=f"NDX261218C{int(k)}", root="NDX", underlying="NDX", option_type=OptionType.CALL,
                          strike=k, expiration=EXP, multiplier=100, bid=bid, ask=ask)


class TwoSided(unittest.TestCase):
    T = (EXP - NOW).total_seconds() / engine.YEAR_SECONDS

    def test_a_zero_bid_is_not_solved(self):
        # made-up quotes: the middle, 2.50, could be solved (an IV of 78%), so it is the rule that says no
        self.assertIsNone(engine._solve_iv(call(25000, 0.0, 5.0), 20000.0, self.T, SNAP))
        self.assertIsNone(engine._solve_iv(call(25000, None, 5.0), 20000.0, self.T, SNAP))

    def test_a_bid_above_zero_is_solved_as_before(self):
        s, k, t = 20000.0, 20050.0, self.T
        price = pricing.bsm_price(s, k, t, 0.04, 0.007, 0.25, True)
        iv = engine._solve_iv(call(k, round(price - 0.5, 2), round(price + 0.5, 2)), s, t, SNAP)
        self.assertAlmostEqual(iv, 0.25, delta=0.005)

    def test_the_zero_bid_contract_borrows_from_its_neighbours(self):
        # the smile is built from own IVs; a 0.00 bid call with a vendor placeholder (mid_iv 10.0, not usable) has
        # none, so a contract at its strike borrows linearly from the strikes around it
        pairs = [(SimpleNamespace(root="NDX", strike=30000.0, expiration=EXP), 0.25),
                 (SimpleNamespace(root="NDX", strike=31000.0, expiration=EXP), 0.27)]
        s = engine.iv_smiles(pairs)
        self.assertAlmostEqual(engine.borrow_iv(s, "NDX", EXP, 30500.0), 0.26)


if __name__ == "__main__":
    unittest.main()
