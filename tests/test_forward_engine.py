"""The engine on each expiry's parity forward (EngineConfig.forward_math; notes/prompts/tradier.md step 2). A synthetic
chain priced with known forwards, discounts and vols: the engine must recover them. Tolerances fixed before running."""
import math
import unittest
from datetime import date, datetime, timezone

from gexsys import engine, marketcal, parity, pricing, strike_vol
from gexsys.models import ChainSnapshot, OptionContract, OptionType, Quality, SourceKind

ASOF = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)            # Mon 10:00 ET
S, R, Q = 21000.0, 0.04, 0.007
EXPS = [("NDXP", date(2026, 12, 7)), ("NDXP", date(2026, 12, 9)), ("NDX", date(2026, 12, 18)), ("NDXP", date(2027, 1, 22))]


def vol(k):
    return 0.17 - 0.5 * math.log(k / S) + 1.5 * math.log(k / S) ** 2


PAID = {date(2026, 12, 7): 0, date(2026, 12, 9): 2, date(2026, 12, 18): 13, date(2027, 1, 22): 48}     # days between the two payment days


def chain(strike_step=25, n=40, etf=False, wide=(), paid=False, uneven=0.0):
    """paid: the forwards carry interest between the settlement days, as the market's do (T+1), not over the time left.
    uneven: today's calls and puts are off by this much, up and down by turns (quotes a moment apart)."""
    out = []
    for root, d in EXPS:
        e = marketcal.option_expiry_time(d, root)
        t = (e - ASOF).total_seconds() / engine.YEAR_SECONDS
        f, df = S * math.exp(R * PAID[d] / 365 - Q * t if paid else (R - Q) * t), math.exp(-R * t)
        for i in range(-n, n + 1):
            k = S + strike_step * i
            for ot in (OptionType.CALL, OptionType.PUT):
                p = parity.black_price(f, k, t, df, vol(k), ot == OptionType.CALL)
                h = 0.5 * parity.tick(root, p) if (root, d, k) not in wide else 0.8 * p + 1
                p += uneven * (-1) ** i * (d == ASOF.date() and ot == OptionType.CALL)
                if p - h <= 0.05:
                    continue
                out.append(OptionContract(f"{root}{d}{ot.value}{k}", root, "NDX", ot, k, e, 100.0, open_interest=100 + i,
                                          bid=p - h, ask=p + h, vendor_iv=0.33, exercise_style="european"))
    if etf:
        e = marketcal.option_expiry_time(date(2026, 12, 9), "QQQ")
        out.append(OptionContract("QQQx", "QQQ", "NDX", OptionType.CALL, S, e, 100.0, open_interest=50, iv=0.2,
                                  exercise_style="american", div_yield=0.006, group_strike=S))
    return ChainSnapshot("NDX", SourceKind.INDEX, S + 40.0, ASOF, Quality.REALTIME, out, "synthetic", ASOF, rate=R, div_yield=Q)


CFG = engine.EngineConfig(forward_math=True, max_dte=60)


class ForwardEngine(unittest.TestCase):
    def setUp(self):
        self.res = engine.compute(chain(), CFG, ASOF)

    def test_the_reference_is_the_same_day_forward_not_the_quoted_price(self):
        e = marketcal.option_expiry_time(date(2026, 12, 7), "NDXP")
        want = S * math.exp((R - Q) * (e - ASOF).total_seconds() / engine.YEAR_SECONDS)
        self.assertLess(abs(self.res.spot - want), 0.01)                   # the quoted S + 40 is ignored
        self.assertIn("parity forward", self.res.forward["reference_source"])
        self.assertTrue(all(f["ok"] for f in self.res.forward["fits"]), self.res.forward["fits"])

    def test_ivs_and_gammas_are_recovered(self):
        for r in self.res.rows:
            c = r.contract
            if r.iv_source != "quote":
                # only where the strike's option out of the money has no quote, or one half its spread more than five vol points wide
                f = r.carry[0] * self.res.spot
                vega = strike_vol.vega(f, c.strike, r.t_years, r.carry[1], vol(c.strike))
                p = parity.black_price(f, c.strike, r.t_years, r.carry[1], vol(c.strike), c.strike >= f)
                h = 0.5 * parity.tick(c.root, p)
                self.assertTrue(p - h <= 0.05 or h > strike_vol.MAX_ERR * vega * 0.99, c.symbol)
                self.assertIn(r.iv_source, ("between", "beyond"))
                self.assertLess(abs(r.iv - vol(c.strike)), 0.02, c.symbol)
                continue
            self.assertLess(abs(r.iv - vol(c.strike)), 1e-4, c.symbol)   # mids are exact
            f, df = S * math.exp((R - Q) * r.t_years), math.exp(-R * r.t_years)
            want = pricing.bsm_gamma(S, c.strike, r.t_years, R, Q, r.iv) * (S / self.res.spot) ** 2  # per reference point
            self.assertLess(abs(r.gamma / want - 1), 1e-6, c.symbol)
            self.assertLess(abs(r.carry[1] / df - 1), 1e-6 if r.t_years * 365 >= 30 else 1e-12)
            self.assertLess(abs(r.carry[0] * self.res.spot / f - 1), 1e-6)
        self.assertEqual(self.res.forward["old_path"], 0)
        src = self.res.forward["iv_source"]
        self.assertGreater(src["quote"] / sum(src.values()), 0.85)
        self.assertLessEqual(set(src), {"quote", "between", "beyond"})

    def test_the_profile_at_the_reference_equals_the_net(self):
        mid = self.res.profile[len(self.res.profile) // 2]
        self.assertLess(abs(mid[0] / self.res.spot - 1), 1e-12)
        self.assertLess(abs(mid[1] - self.res.totals["net"]), 1e-9 * self.res.totals["gross"])

    def test_the_profile_is_the_bsm_profile_when_the_carry_is_true(self):
        # the same rows priced by BSM with the true r, q around the true spot: identical profile shape
        res = self.res
        for p, v in res.profile[::20]:
            sp = p * S / res.spot
            want = sum(r.sign * r.contract.open_interest * r.contract.multiplier
                       * pricing.bsm_gamma(sp, r.contract.strike, r.t_years, R, Q, r.iv) for r in res.rows)
            want *= engine.unit_scale(CFG.unit, p) * (S / res.spot) ** 2
            self.assertLess(abs(v - want), 2e-3 * max(abs(want), 1e-9) + 1e-9 * res.totals["gross"])

    def test_expiries_without_a_forward_are_priced_with_the_set_rate_and_say_so(self):
        res = engine.compute(chain(etf=True, n=1), CFG, ASOF)              # 3 strikes per expiry: no fit
        self.assertEqual(res.forward["old_path"], 1)                       # the QQQ option that came without a forward
        self.assertTrue(any("without a parity forward" in w for w in res.warnings), res.warnings)
        self.assertIn("quoted price", res.forward["reference_source"])
        self.assertEqual(res.spot, S + 40.0)

    def test_a_strike_whose_quotes_say_nothing_lies_between_its_neighbours(self):
        e = (EXPS[1][0], EXPS[1][1], S + 25 * 3)
        res = engine.compute(chain(wide={e}), CFG, ASOF)
        rows = [r for r in res.rows if r.contract.root == e[0] and r.contract.expiration.date() == e[1]]
        iv = {r.contract.strike: r.iv for r in rows}
        own = [r for r in rows if r.contract.strike == e[2]]
        self.assertEqual([r.iv_source for r in own], ["between"] * 2)
        self.assertAlmostEqual(own[0].iv, 0.5 * (iv[e[2] - 25] + iv[e[2] + 25]), places=12)
        self.assertEqual(own[0].iv, own[1].iv)
        self.assertNotIn("vendor", res.forward["iv_source"])

    def test_without_a_same_day_expiry_the_nearest_forward_is_carried_back(self):
        no_today = chain(paid=True)
        no_today.contracts = [c for c in no_today.contracts if c.expiration.date() != date(2026, 12, 7)]
        res = engine.compute(no_today, CFG, ASOF)
        self.assertIn("NDXP 2026-12-09 parity forward carried back 2 settlement days (r 4.00%", res.forward["reference_source"])
        self.assertLess(abs(res.spot - S), 0.01)                           # the true spot, not the quoted S + 40

    def test_an_expiry_that_stopped_trading_the_evening_before_is_no_reference(self):
        # 18 Dec 2026, 9:20 AM ET: ES's levels were read at 7,183.3, Thursday 5:00 PM's quotes of the AM-settled SPX; the weekly
        # of the same day and the future both said 7,193
        at, fri = datetime(2026, 12, 18, 9, 20, tzinfo=marketcal.NY), date(2026, 12, 18)
        out = []
        for root, s in (("SPX", 6990.0), ("SPXW", 7000.0)):
            e = marketcal.option_expiry_time(fri, root)
            t = (e - at).total_seconds() / engine.YEAR_SECONDS
            for i in range(-30, 31):
                for ot in (OptionType.CALL, OptionType.PUT):
                    k = 7000.0 + 5 * i
                    p = parity.black_price(s, k, t, 1.0, 0.2, ot == OptionType.CALL)
                    h = 0.5 * parity.tick(root, p)
                    if p - h > 0.05:
                        out.append(OptionContract(f"{root}{ot.value}{k}", root, "SPX", ot, k, e, 100.0, open_interest=100, bid=p - h, ask=p + h,
                                                  exercise_style="european"))
        snap = ChainSnapshot("SPX", SourceKind.INDEX, 6980.0, at, Quality.REALTIME, out, "synthetic", at, rate=0.0, div_yield=0.0)
        res = engine.compute(snap, CFG, at)
        self.assertEqual(res.forward["reference_source"], "SPXW 2026-12-18 parity forward")
        self.assertLess(abs(res.spot - 7000.0), 0.5)
        self.assertTrue(any(f["root"] == "SPX" for f in res.forward["fits"]))        # its options still count: they settle at the bell

    def test_from_6_to_815_pm_et_the_close_stands(self):
        # until 24 Dec 2026 ES showed the 5:00 PM quotes as the price now for those two hours, up to 20 points off the future
        for h, m, live in ((18, 30, False), (20, 10, False), (20, 20, True)):
            at, e = datetime(2026, 12, 7, h, m, tzinfo=marketcal.NY), marketcal.option_expiry_time(date(2026, 12, 8), "SPXW")
            t, out = (e - at).total_seconds() / engine.YEAR_SECONDS, []
            for i in range(-30, 31):
                for ot in (OptionType.CALL, OptionType.PUT):
                    k = 7000.0 + 5 * i
                    p = parity.black_price(7000.0, k, t, 1.0, 0.2, ot == OptionType.CALL)
                    h_ = 0.5 * parity.tick("SPXW", p)
                    if p - h_ > 0.05:
                        out.append(OptionContract(f"W{ot.value}{k}", "SPXW", "SPX", ot, k, e, 100.0, open_interest=100, bid=p - h_, ask=p + h_,
                                                  exercise_style="european"))
            snap = ChainSnapshot("SPX", SourceKind.INDEX, 6980.0, at, Quality.REALTIME, out, "synthetic", at, rate=0.0, div_yield=0.0)
            res = engine.compute(snap, CFG, at)
            self.assertAlmostEqual(res.spot, 7000.0 if live else 6980.0, delta=0.5, msg=f"{h}:{m} {res.forward['reference_source']}")

    def test_todays_own_forward_stands_when_its_quotes_are_only_uneven(self):
        # 23 Dec 2026, 13 of 259 ES passes: 58 strikes, a residual a few cents over the limit, and the next day's forward
        # was used instead, 2.9 points high
        few = chain(paid=True, uneven=1.0)
        res = engine.compute(few, CFG, ASOF)
        today = [c for c in few.contracts if c.expiration.date() == ASOF.date()]
        fit = parity.fit_expiry("NDXP", today[0].expiration, (today[0].expiration - ASOF).total_seconds() / parity.YEAR_S,
                                parity.legs(today), few.spot, short_rate=R)
        self.assertEqual((fit.ok, parity.close_enough(fit)), (False, True))   # V6 refuses it, and it is good enough to be the price
        self.assertEqual(res.forward["reference_source"], "NDXP 2026-12-07 parity forward")
        self.assertLess(abs(res.spot - S), 1.5)
        res = engine.compute(chain(paid=True, uneven=60.0), CFG, ASOF)    # too uneven to say: the next expiry's
        self.assertIn("carried back", res.forward["reference_source"])
        self.assertLess(abs(res.spot - S), 0.01)

    def test_switched_off_nothing_changes(self):
        off = engine.compute(chain(), engine.EngineConfig(max_dte=60), ASOF)
        self.assertIsNone(off.forward)
        self.assertEqual(off.spot, S + 40.0)
        self.assertTrue(all(r.carry is None for r in off.rows))




class EtfOnTheReference(unittest.TestCase):
    """Converted ETF options follow the reference (verifier, 7 Dec 2026: the QQQ ratio was taken against Tradier's
    derived NDX, 0.16% above the parity forward, which put every QQQ strike ~40 NDX points high). Tolerances fixed
    before running: 1e-9 relative."""

    def test_rebase_keeps_moneyness_and_dollar_gamma_and_regroups(self):
        from gexsys.providers.common import rebase_etf
        e = marketcal.option_expiry_time(date(2026, 12, 9), "QQQ")
        idx = [OptionContract(f"N{k}", "NDXP", "NDX", OptionType.CALL, k, e, 100.0, open_interest=1)
               for k in (20900.0, 20950.0, 21000.0, 21050.0)]
        etf = OptionContract("QQQx@NDX", "QQQ", "NDX", OptionType.CALL, 21040.0, e, 100.0, open_interest=50.0,
                             volume=10.0, iv=0.2, div_yield=0.006, group_strike=21050.0)
        out = rebase_etf(idx + [etf], 0.998)
        self.assertEqual(out[:4], idx)                                           # index contracts untouched
        q = out[4]
        self.assertLess(abs(q.strike / (21040.0 * 0.998) - 1), 1e-12)
        self.assertLess(abs(q.open_interest * 0.998 / 50.0 - 1), 1e-12)
        self.assertLess(abs(q.volume * 0.998 / 10.0 - 1), 1e-12)
        self.assertEqual(q.group_strike, 21000.0)                                # 20997.9 now groups at 21000
        self.assertIs(rebase_etf(idx + [etf], 1.0)[4], etf)

    def test_the_etf_row_is_the_same_dollar_gamma_on_the_reference(self):
        snap = chain(etf=True)
        fwd = engine.compute(snap, CFG, ASOF)
        old = engine.compute(snap, engine.EngineConfig(max_dte=60), ASOF)
        a = next(r for r in fwd.rows if r.contract.root == "QQQ")
        b = next(r for r in old.rows if r.contract.root == "QQQ")
        self.assertLess(abs(fwd.forward["etf_rebase"] - fwd.spot / (S + 40.0)), 1e-15)
        self.assertLess(abs(a.contract.strike / fwd.spot - b.contract.strike / old.spot), 1e-12)   # same moneyness
        self.assertLess(abs(a.exposure / b.exposure - 1), 1e-9)                                     # same $ gamma


    def test_one_expiry_still_fits_on_the_whole_chain(self):
        # the first-expiry tags (extras.nearest_expiry_levels) run the engine on one expiry: its discount and the
        # reference must still come from the whole chain, not fall back to the quoted price
        full = engine.compute(chain(etf=True), CFG, ASOF)
        one = engine.compute(chain(etf=True), engine.EngineConfig(**{**CFG.__dict__, "expirations": ["2026-12-09"]}), ASOF)
        self.assertEqual(one.spot, full.spot)
        self.assertIn("parity forward", one.forward["reference_source"])
        self.assertEqual(one.forward["old_path"], 1)                              # the QQQ contract only
        self.assertEqual(one.forward["etf_rebase"], full.forward["etf_rebase"])

    def test_extras_share_the_reference_and_rebase_once(self):
        import dataclasses
        from gexsys import extras
        e = marketcal.option_expiry_time(date(2026, 12, 7), "QQQ")            # the ETF option in the first expiry
        snap = chain(etf=True)
        snap = dataclasses.replace(snap, contracts=[dataclasses.replace(c, expiration=e) if c.root == "QQQ" else c
                                                    for c in snap.contracts])
        res = engine.compute(snap, CFG, ASOF)
        ex = extras.compute_extras(snap, CFG, res)
        self.assertEqual(ex["expected_move"]["anchor"], res.spot)               # no previous close: the reference
        # the first-expiry ETF tag sits at S x factor: moved once, not twice
        self.assertEqual([x["price"] for x in ex["nearest"]["ranked_etf"]["call"]], [round(S * res.forward["etf_rebase"], 2)])

    def test_off_hours_a_root_that_does_not_trade_keeps_the_close(self):
        # 7 Dec 2026, 05:00 UTC: NDXP's forward from Friday's last quotes read 26,859.7 against the official close
        # 26,895.39; the provider's quoted price off hours is that close
        after = datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc)                 # Mon 21:00 ET, futures trading
        res = engine.compute(chain(etf=True), CFG, after)
        self.assertEqual(res.spot, S + 40.0)
        self.assertIn("do not trade now", res.forward["reference_source"])
        self.assertEqual(res.forward["etf_rebase"], 1.0)

    def test_overnight_spxw_uses_its_live_forward_and_the_bands_stay_on_the_close(self):
        import dataclasses
        from gexsys import extras
        after = datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc)                 # Mon 21:00 ET: Cboe GTH open
        snap = chain(etf=True)
        snap = dataclasses.replace(snap, contracts=[dataclasses.replace(c, root="SPXW") if c.root == "NDXP" else c
                                                    for c in snap.contracts])
        res = engine.compute(snap, CFG, after)
        self.assertNotEqual(res.spot, snap.spot)
        self.assertIn("SPXW", res.forward["reference_source"])
        em = extras.compute_extras(snap, CFG, res)["expected_move"]
        self.assertEqual((em["anchor"], em["anchor_label"]), (snap.spot, "last close"))
        # but its options trade now: at the money is the strike at their own price, 21,000, not 21,050 at the close (24 Dec 2026,
        # 8:00 AM ET, 18 points above the close: the day's move read 26.5 points where the quotes said 24.6)
        iv = lambda k: sum(r.iv for r in res.rows if (r.contract.root, r.contract.strike, r.contract.expiration.date().isoformat()) == ("SPXW", k, em["daily_iv_expiry"])) / 2
        self.assertEqual((round(res.spot, -1), snap.spot), (S, S + 40))
        self.assertAlmostEqual(em["daily_iv"], iv(S), 12)
        self.assertGreater(iv(S) - iv(S + 50), 5e-4)
        # the ETF's ratio is close / close: its strikes stand still while the reference moves (22 Dec 2026, ES: SPY
        # strikes 28 points low before the open)
        self.assertEqual(res.forward["etf_rebase"], 1.0)
        row = next(r for r in res.rows if r.contract.root == "QQQ")
        self.assertEqual((row.contract.strike, row.contract.open_interest), (S, 50))

    def test_a_quote_is_solved_at_its_own_time(self):
        # outside cash hours the provider stamps each quote with its time (greeks_time); solved at now instead,
        # Friday's NDXP quotes squeezed into Monday's hours read a 53% daily IV (7 Dec 2026 replay, 09:00 UTC)
        import dataclasses
        from datetime import timedelta
        later = ASOF + timedelta(hours=3)
        snap = chain()
        snap = dataclasses.replace(snap, contracts=[dataclasses.replace(c, greeks_time=ASOF) for c in snap.contracts])
        res = engine.compute(snap, CFG, later)
        quoted = [r for r in res.rows if r.iv_source == "quote"]
        self.assertGreater(len(quoted), 100)
        for r in quoted:
            self.assertLess(abs(r.iv - vol(r.contract.strike)), 2e-3, r.contract.symbol)


if __name__ == "__main__":
    unittest.main()
