"""tools/verify_bias.py: its own Bias agrees with the engine over a grid of cases, and it catches a changed rule."""
import itertools
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from gexsys import bias as engine
from gexsys.marketcal import NY

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import verify_bias as V  # noqa: E402


def levels(ref=20000.0, zg=19800.0, cw=20300.0, pw=19700.0, ag=20100.0, charm=5e8, vanna=1e8, em=200.0, near="0DTE",
           mp=20050.0):
    return {"status": "OK", "regime": "POSITIVE", "futures_equiv_of_ref": ref,
            "zero_gamma": {"price": zg} if zg is not None else None, "call_wall": {"price": cw}, "put_wall": {"price": pw},
            "abs_gamma": {"price": ag}, "max_positive": {"price": ag},
            "extras": {"expected_move": {"daily_points_fut": em},
                       "greeks": {"charm_flow_usd_per_day": charm, "vanna_usd_per_vol_pt": vanna},
                       "nearest": {"label": near}, "max_pain": [{"expiration": "2026-12-18", "price": mp}]}}


def grid():
    """Every day type (zero gamma 19945 is sigma 0.275: just inside the pivot band), both charm weights (before and
    from 21 Dec), walls near and far, live and before the open."""
    times = [datetime(2026, 12, 18, 11, 0, tzinfo=NY), datetime(2026, 12, 18, 8, 0, tzinfo=NY),
             datetime(2026, 12, 21, 14, 30, tzinfo=NY), datetime(2026, 12, 19, 12, 0, tzinfo=NY)]
    for t, zg, cw, pw, ag, charm, near in itertools.product(
            times, (19800.0, 19945.0, 20000.0, 20150.0, None), (20030.0, 20300.0), (19960.0, 19700.0), (20100.0, 19950.0, 21000.0),
            (5e8, -5e8), ("0DTE", "1DTE")):
        yield f"{t:%d %H:%M} zg {zg} cw {cw} pw {pw} ag {ag} charm {charm} {near}", \
            levels(zg=zg, cw=cw, pw=pw, ag=ag, charm=charm, near=near), t


class AgainstTheEngine(unittest.TestCase):
    def test_every_case_matches(self):
        items = [(n, L, t, engine.compute(L, t)) for n, L, t in grid()]
        n, bad, ties = V.check(items)
        self.assertEqual((n, bad, ties), (960, [], []))           # 4 times x 5 zero gammas x 2 x 2 x 3 x 2 x 2

    def test_charm_to_the_close_and_its_side(self):
        t, items = datetime(2026, 12, 28, 14, 43, tzinfo=NY), []
        for x in (3e7, -3e7, None):
            L = levels()
            L["extras"]["greeks"]["charm_to_close_usd"] = x
            items.append((str(x), L, t, engine.compute(L, t)))
        self.assertEqual(V.check(items), (3, [], []))
        old = [(n, L, t, engine.compute(levels(), t)) for n, L, t, _ in items]           # the day's rate: buying, whatever the trade to the close
        self.assertEqual(len(V.check(old)[1]), 2)

    def test_no_result_when_the_engine_has_none(self):
        for L in ({"status": "UNAVAILABLE"}, levels(em=0.0), {}):
            self.assertIsNone(V.bias(L, datetime(2026, 12, 18, 11, 0, tzinfo=NY)))

    def test_a_changed_rule_is_caught(self):
        items = [(n, L, t, engine.compute(L, t)) for n, L, t in grid()]
        with mock.patch.dict(V.CFG, {"side_cut": 0.25}):
            self.assertTrue(V.check(items)[1])
        with mock.patch.dict(V.CFG, {"charm_weight": 0.5}):
            self.assertTrue(V.check(items)[1])
        wrong = [(n, L, t, dict(c, target=round(c["target"] + 0.01, 2))) for n, L, t, c in items[:3]]
        self.assertEqual(len(V.check(wrong)[1]), 3)

    def test_the_shown_bias_is_checked_without_the_clock(self):
        L, t = levels(), datetime(2026, 12, 18, 9, 29, 59, tzinfo=NY)
        shown, later = engine.compute(L, t), engine.compute(L, t + timedelta(seconds=2))   # either side of the open
        self.assertNotEqual(shown["session"], later["session"])
        self.assertEqual(V.shown_vs_engine("live NQ", shown, later), [])
        self.assertEqual(len(V.shown_vs_engine("live NQ", dict(shown, target=shown["target"] + 1), later)), 1)
        self.assertEqual(len(V.shown_vs_engine("live NQ", None, later)), 1)
        self.assertEqual(V.shown_vs_engine("live NQ", None, None), [])

    def test_a_tie_is_reported_never_matched(self):
        self.assertTrue(V.is_tie(1.005000000000))
        self.assertFalse(V.is_tie(1.004))

    def test_old_snapshots_are_left_out(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for day in ("20261201", "20261218"):
                (root / "snapshots" / "NQ-TRADIER" / day).mkdir(parents=True)
                (root / "snapshots" / "NQ-TRADIER" / day / "100000_1.json").write_text(json.dumps(dict(levels(), asof="x")))
            (root / "snapshots" / "last_good_NQ-TRADIER.json").write_text("{}")
            got = [n for n, _ in V.snapshots(root, 3, datetime(2026, 12, 19, 12, 0, tzinfo=NY) + timedelta(0))]
            self.assertEqual(got, ["NQ-TRADIER/20261218/100000_1.json"])

    def test_the_direction_in_force_is_recounted_a_step_at_a_time(self):
        import random
        rnd, t, rows, shown = random.Random(24), datetime(2026, 12, 21, 9, 20, tzinfo=NY), [], []
        ags = [ag for _ in range(80) for ag in [rnd.choice((20050.0, 20100.0))] * rnd.choice((1, 1, 2, 3, 8, 20))]
        for i in range(330):                                       # each side of the line for 1 to 20 minutes, a gap, the close
            t += timedelta(minutes=1 if i != 200 else 150)
            s = dict(levels(ag=ags[i], vanna=0, near="1DTE"), asof=t.isoformat())
            if kept := engine.lean(s, t, rows[-1][1] if rows else None):
                s["lean"] = kept
            rows.append((str(i), s))
            shown.append(engine.compute(s, t))
        turns = [sum(a[k] != b[k] for a, b in zip(shown, shown[1:])) for k in ("says", "bias")]
        self.assertTrue(turns[0] > 2 * turns[1] > 0, turns)
        n, bad = V.steps(rows)
        self.assertEqual((n, bad), (sum("lean" in s for _, s in rows), []))
        self.assertEqual(V.check([(n, s, datetime.fromisoformat(s["asof"]), b) for (n, s), b in zip(rows, shown)]), (330, [], []))
        with mock.patch.object(engine, "SETTLE", timedelta(minutes=5)):
            again = []
            for name, s in rows:
                x = {k: v for k, v in s.items() if k != "lean"}
                if kept := engine.lean(x, datetime.fromisoformat(x["asof"]), again[-1][1] if again else None):
                    x["lean"] = kept
                again.append((name, x))
        self.assertTrue(V.steps(again)[1])                         # a rule of 5 minutes is caught


if __name__ == "__main__":
    unittest.main()
